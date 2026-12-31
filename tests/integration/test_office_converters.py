"""Office 轉換整合測試（LibreOffice）：實際轉換真實文件，重新以目標格式解析並比對內容。

這些測試是 conversion_matrix.VERIFIED 中 Office 相關組合的測試依據。
DOC / PPT 樣本由 LibreOffice 從對應的 DOCX / PPTX 樣本轉出，因此以原始 DOCX / PPTX 內容作為比對基準。
"""
import csv
import datetime
import io

import docx
import openpyxl
import pptx
import pytest
from bs4 import BeautifulSoup

import factory
from convert_helpers import pdf_text, run, same_chars, squash
from pdf_tools import image_count, open_pdf, page_text, page_texts, stacked_text
from universal_converter.converters.office_converter import MSG_ALL_SHEETS_EMPTY
from universal_converter.models.enums import DocFormat as F, ErrorCode
from universal_converter.models.errors import ConverterError

pytestmark = pytest.mark.requires_libreoffice

# docx rich 樣本的全部文字（段落 + 表格），DOC 樣本由它轉出
DOCX_RICH_TEXT = ["Rich Document 標題", "第一段文字，包含粗體。", "項目一", "項目二", "第二頁內容。",
                  *[f"R{r}C{c}" for r in range(3) for c in range(3)]]
SPECIAL_FRAGMENTS = ["中文繁體", "简体", "日本語", "한국어", "<>&\"'%$#@!"]


def _docx_with_east_asian_font(path):
    """在 CJK 語系的 Word 中輸入文字時，Word 會為文字設定東亞字型；python-docx 預設不會。"""
    from docx.oxml.ns import qn
    d = docx.Document()
    run_ = d.add_paragraph().add_run(factory.SPECIAL)
    run_._r.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "Microsoft JhengHei")
    d.save(path)
    return path


def _xlsx_wrapped(path):
    """長文字設定自動換行，是讓文字完整列印的一般做法。"""
    from openpyxl.styles import Alignment
    wb = openpyxl.Workbook()
    wb.active["A1"] = factory.SPECIAL
    wb.active["A1"].alignment = Alignment(wrap_text=True)
    wb.active.column_dimensions["A"].width = 40
    wb.save(path)
    return path


@pytest.fixture(scope="module")
def sources(samples, lo_samples, tmp_path_factory):
    return {
        "docx_ea": _docx_with_east_asian_font(tmp_path_factory.mktemp("ea") / "special_ea.docx"),
        "xlsx_wrapped": _xlsx_wrapped(tmp_path_factory.mktemp("wrap") / "special_wrap.xlsx"),
        "docx": samples[("docx", "rich")], "doc": lo_samples["doc_rich"],
        "xlsx": samples[("xlsx", "rich")], "pptx": samples[("pptx", "rich")], "ppt": lo_samples["ppt_rich"],
        "docx_special": samples[("docx", "special")], "xlsx_special": samples[("xlsx", "special")],
        "pptx_special": samples[("pptx", "special")],
    }


@pytest.fixture(scope="module")
def convert(sources, tmp_path_factory):
    """同一組轉換在本模組只執行一次（LibreOffice 每次啟動需數秒）。"""
    cache = {}
    root = tmp_path_factory.mktemp("office_out")

    def _convert(key: str, target: F) -> list:
        if (key, target) not in cache:
            source = F(key.split("_")[0])
            cache[(key, target)] = run(sources[key], root / f"{key}_{target.value}", source, target, stem="out")
        return cache[(key, target)]
    return _convert


# ── → PDF ──

class TestToPdf:
    @pytest.mark.parametrize("key", ["docx", "doc"])
    def test_word_to_pdf(self, convert, key):
        [out] = convert(key, F.PDF)
        text = squash(pdf_text(out))
        for t in DOCX_RICH_TEXT:
            assert squash(t) in text, t
        pages = open_pdf(out).pages
        assert len(pages) == 2, "樣本含一個分頁符號"
        assert sum(image_count(p) for p in pages) >= 1, "內嵌圖片應保留"

    @pytest.mark.parametrize("key", ["pptx", "ppt"])
    def test_slides_to_pdf_one_page_per_slide(self, convert, key):
        [out] = convert(key, F.PDF)
        pages = open_pdf(out).pages
        assert len(pages) == 3
        for i, page in enumerate(pages, 1):
            text = squash(page_text(page))
            assert f"投影片{i}" in text and f"內容重點{i}" in text
        assert image_count(pages[0]) >= 1

    def test_xlsx_to_pdf_with_computed_formulas(self, convert):
        [out] = convert("xlsx", F.PDF)
        text = squash(pdf_text(out))
        for t in ["品項", "數量", "商品1", "商品10", "總計"]:
            assert t in text, t
        assert "4042.5" in text, "公式應計算出結果（10.5 × 1² + … + 10.5 × 10²）"
        assert "1050" in text  # 商品10 的小計 = 10 × 105

    @pytest.mark.parametrize("key", ["docx_ea", "pptx_special", "xlsx_wrapped"])
    def test_special_characters(self, convert, key):
        """備援字型的文字在 PDF 中擷取順序可能不同，因此比對字元內容是否完整（零寬字元不會繪製）。"""
        [out] = convert(key, F.PDF)
        assert same_chars(pdf_text(out), factory.SPECIAL.replace("\u200b", ""))

    def test_xlsx_text_clipped_at_page_edge_is_rejected(self, samples, tmp_path):
        """已實測：超出頁面寬度的儲存格文字會被截斷且 LibreOffice 不回報，必須判為驗證失敗。"""
        with pytest.raises(ConverterError) as exc:
            run(samples[("xlsx", "special")], tmp_path / "out", F.XLSX, F.PDF)
        assert exc.value.code == ErrorCode.VALIDATION_FAILED
        assert "截斷" in exc.value.user_message
        assert not (tmp_path / "out").exists()

    def test_xlsx_hidden_rows_and_columns_not_required(self, tmp_path):
        src = tmp_path / "hidden_rc.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws["A1"], ws["B1"], ws["A2"] = "shown", "hidden column text", "hidden row text"
        ws.column_dimensions["B"].hidden = True
        ws.row_dimensions[2].hidden = True
        wb.save(src)
        [out] = run(src, tmp_path / "out", F.XLSX, F.PDF)
        text = pdf_text(out)
        assert "shown" in text and "hidden" not in text

    def test_libreoffice_overlapping_text_is_rejected(self, samples, tmp_path):
        """已實測：段落混用中文與韓文且未指定東亞字型時，LibreOffice 會把韓文疊在行首的文字上。
        這種輸出無法閱讀，必須判為驗證失敗，不得交付。

        是否發生取決於電腦上的字型（GitHub 的 Windows 主機就不會發生）。沒有被拒絕時，
        以 pypdf 讀出每段文字的起點獨立確認真的沒有疊印，避免是偵測漏掉。"""
        from universal_converter.validators.pdf_integrity import MSG_OVERLAP
        try:
            [out] = run(samples[("docx", "special")], tmp_path / "out", F.DOCX, F.PDF, integrity_warnings=[])
        except ConverterError as exc:
            assert exc.code == ErrorCode.VALIDATION_FAILED
            assert exc.user_message == MSG_OVERLAP
        else:
            assert stacked_text(out) == [], "輸出有文字疊印，重疊偵測卻沒有拒絕"

    def test_hidden_sheet_not_printed(self, tmp_path):
        """與警告說明一致：PDF 依列印邏輯輸出，隱藏工作表不會出現。"""
        src = tmp_path / "hidden.xlsx"
        wb = openpyxl.Workbook()
        wb.active["A1"] = "visible data"
        h = wb.create_sheet("隱藏")
        h["A1"] = "hidden data"
        h.sheet_state = "hidden"
        wb.save(src)
        [out] = run(src, tmp_path / "out", F.XLSX, F.PDF)
        text = pdf_text(out)
        assert "visible data" in text and "hidden data" not in text


# ── 舊版格式 → 新版格式 ──

def test_doc_to_docx(convert):
    [out] = convert("doc", F.DOCX)
    d = docx.Document(str(out))
    paras = [p.text for p in d.paragraphs if p.text.strip()]
    for t in ["Rich Document 標題", "第一段文字，包含粗體。", "項目一", "項目二", "第二頁內容。"]:
        assert t in paras, t
    assert len(d.tables) == 1
    assert [[c.text for c in row.cells] for row in d.tables[0].rows] == \
        [[f"R{r}C{c}" for c in range(3)] for r in range(3)]
    assert len(d.inline_shapes) == 1
    bold = [r for p in d.paragraphs for r in p.runs if r.text.startswith("第一段")]
    assert bold and bold[0].bold


def test_ppt_to_pptx(convert):
    [out] = convert("ppt", F.PPTX)
    prs = pptx.Presentation(str(out))
    assert len(prs.slides) == 3
    for i, slide in enumerate(prs.slides, 1):
        texts = [s.text_frame.text for s in slide.shapes if s.has_text_frame]
        assert f"投影片 {i}" in texts and f"內容重點 {i}" in texts
    pictures = [s for s in prs.slides[0].shapes if s.shape_type == 13]  # MSO_SHAPE_TYPE.PICTURE
    assert len(pictures) == 1


# ── → HTML ──

class TestToHtml:
    @pytest.mark.parametrize("key", ["docx", "doc"])
    def test_word_to_html_single_file_with_embedded_images(self, convert, key):
        [out] = convert(key, F.HTML)
        assert sorted(p.name for p in out.parent.iterdir()) == ["out.html"], "不得產生外部圖片檔"
        soup = BeautifulSoup(out.read_bytes().decode("utf-8"), "html.parser")
        text = squash(soup.get_text())
        for t in DOCX_RICH_TEXT:
            assert squash(t) in text, t
        imgs = soup.find_all("img")
        assert len(imgs) == 1 and imgs[0]["src"].startswith("data:image/")
        assert len(soup.find_all("table")) == 1
        assert soup.find_all(["script", "iframe", "link"]) == []

    def test_xlsx_to_html_all_sheets(self, convert):
        [out] = convert("xlsx", F.HTML)
        assert sorted(p.name for p in out.parent.iterdir()) == ["out.html"]
        soup = BeautifulSoup(out.read_bytes().decode("utf-8"), "html.parser")
        assert len(soup.find_all("table")) == 2
        text = squash(soup.get_text())
        for t in ["銷售", "摘要", "商品1", "商品10", "4042.5"]:
            assert t in text, t
        assert soup.find_all(["script", "iframe", "link"]) == []

    def test_special_characters(self, convert):
        [out] = convert("docx_special", F.HTML)
        text = BeautifulSoup(out.read_bytes().decode("utf-8"), "html.parser").get_text()
        # LibreOffice 會在原本的空格處換行；瀏覽器顯示時連續空白等同一個空格
        assert " ".join(factory.SPECIAL.split()) in " ".join(text.split())


# ── → TXT ──

@pytest.mark.parametrize("key", ["docx", "doc"])
def test_word_to_txt(convert, key):
    [out] = convert(key, F.TXT)
    text = out.read_bytes().decode("utf-8-sig")
    for t in DOCX_RICH_TEXT:
        assert t in text, t
    assert "R1C0\tR1C1\tR1C2" in text, "表格以 Tab 分隔欄位"


def test_word_to_txt_special_characters(convert):
    [out] = convert("docx_special", F.TXT)
    assert factory.SPECIAL in out.read_bytes().decode("utf-8-sig")


# ── XLSX → CSV ──

def _read_csv(path):
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "需有 UTF-8 BOM，Excel 才能正確顯示中文"
    return list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))


class TestXlsxToCsv:
    def test_multi_sheet_one_file_per_sheet_with_computed_values(self, convert):
        outputs = convert("xlsx", F.CSV)
        assert [p.name for p in outputs] == ["out_銷售.csv", "out_摘要.csv"]
        assert all(p.parent.name == "out" for p in outputs)
        sales = _read_csv(outputs[0])
        assert sales[0] == ["品項", "數量", "單價", "小計"]
        assert len(sales) == 11
        for i, row in enumerate(sales[1:], 1):
            assert row[0] == f"商品{i}" and int(row[1]) == i
            assert float(row[2]) == pytest.approx(10.5 * i)
            assert float(row[3]) == pytest.approx(10.5 * i * i), "公式必須輸出計算結果"
        assert _read_csv(outputs[1]) == [["總計", "4042.5"]]

    def test_single_sheet_gives_single_file_and_special_chars(self, convert):
        [out] = convert("xlsx_special", F.CSV)
        assert out.name == "out.csv"
        assert _read_csv(out) == [[factory.SPECIAL]]

    def test_cell_values_edge_cases(self, tmp_path):
        src = tmp_path / "edge.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["日期", "前導零", "換行", "逗號", "錯誤", "小數"])
        ws.append([datetime.date(2026, 1, 2), "00123", "第一行\n第二行", 'a,"b"', "=1/0", 0.1 + 0.2])
        wb.save(src)
        [out] = run(src, tmp_path / "out", F.XLSX, F.CSV)
        rows = _read_csv(out)
        assert rows[1] == ["2026-01-02", "00123", "第一行\n第二行", 'a,"b"', "#DIV/0!", "0.3"]

    def test_empty_sheets_skipped_hidden_sheets_included(self, tmp_path):
        src = tmp_path / "sheets.xlsx"
        wb = openpyxl.Workbook()
        wb.active.title = "資料"
        wb.active["A1"] = "data"
        wb.create_sheet("空白")
        h = wb.create_sheet("隱藏")
        h["A1"] = "hidden"
        h.sheet_state = "hidden"
        wb.save(src)
        outputs = run(src, tmp_path / "out", F.XLSX, F.CSV)
        assert [p.name for p in outputs] == ["sheets_資料.csv", "sheets_隱藏.csv"]
        assert _read_csv(outputs[1]) == [["hidden"]]

    def test_sheet_names_cleaned_and_deduplicated(self, tmp_path):
        src = tmp_path / "names.xlsx"
        wb = openpyxl.Workbook()
        wb.active.title = "報表."
        wb.active["A1"] = 1
        wb.create_sheet("報表")["A1"] = 2
        wb.save(src)
        outputs = run(src, tmp_path / "out", F.XLSX, F.CSV)
        assert [p.name for p in outputs] == ["names_報表.csv", "names_報表_2.csv"]
        assert [_read_csv(p) for p in outputs] == [[["1"]], [["2"]]]

    def test_sheet_name_illegal_in_filenames_refused(self, tmp_path):
        """LibreOffice 遇到這類工作表名稱會整批靜默失敗（已實測），必須事先拒絕並說明。"""
        src = tmp_path / "bad.xlsx"
        wb = openpyxl.Workbook()
        wb.active.title = 'a<b>"c|d'
        wb.active["A1"] = 1
        wb.save(src)
        with pytest.raises(ConverterError) as exc:
            run(src, tmp_path / "out", F.XLSX, F.CSV)
        assert "重新命名" in exc.value.user_message
        assert not (tmp_path / "out").exists()

    def test_all_sheets_empty_refused(self, samples, tmp_path):
        with pytest.raises(ConverterError) as exc:
            run(samples[("xlsx", "blank")], tmp_path / "out", F.XLSX, F.CSV)
        assert exc.value.user_message == MSG_ALL_SHEETS_EMPTY
        assert list(tmp_path.glob("out/**/*.csv")) == []


# ── 錯誤情境與來源保護 ──

@pytest.mark.parametrize("key, source, target", [
    ("enc_docx", F.DOCX, F.PDF), ("enc_xlsx", F.XLSX, F.CSV),
])
def test_encrypted_ooxml_refused_before_libreoffice(lo_samples, tmp_path, key, source, target):
    if lo_samples.get(key) is None:
        pytest.skip(f"無法產生加密樣本 {key}")
    with pytest.raises(ConverterError) as exc:
        run(lo_samples[key], tmp_path / "out", source, target)
    assert exc.value.code == ErrorCode.PASSWORD_PROTECTED


def test_encrypted_doc_does_not_produce_output(lo_samples, tmp_path):
    """加密 DOC 由輸入驗證攔截；即使直接交給轉換器，也不得產生輸出或卡住。"""
    if lo_samples.get("enc_doc") is None:
        pytest.skip("無法產生加密樣本 enc_doc")
    with pytest.raises(ConverterError) as exc:
        run(lo_samples["enc_doc"], tmp_path / "out", F.DOC, F.PDF)
    assert exc.value.code in (ErrorCode.CORRUPTED_FILE, ErrorCode.CONVERSION_FAILED, ErrorCode.PASSWORD_PROTECTED)


@pytest.mark.parametrize("ext, source, target", [
    ("docx", F.DOCX, F.PDF), ("xlsx", F.XLSX, F.HTML), ("pptx", F.PPTX, F.PDF),
])
def test_corrupted_office_file_rejected(samples, tmp_path, ext, source, target):
    with pytest.raises(ConverterError) as exc:
        run(samples[(ext, "corrupted")], tmp_path / "out", source, target)
    assert exc.value.code in (ErrorCode.CORRUPTED_FILE, ErrorCode.CONVERSION_FAILED, ErrorCode.INVALID_FILE)


def test_content_not_matching_extension_rejected(samples, tmp_path):
    src = tmp_path / "fake.doc"
    src.write_bytes(samples[("docx", "normal")].read_bytes())
    with pytest.raises(ConverterError) as exc:
        run(src, tmp_path / "out", F.DOC, F.PDF)
    assert exc.value.code == ErrorCode.INVALID_FILE


def test_source_untouched_and_no_lock_files(samples, tmp_path):
    src_dir = tmp_path / "使用者 資料夾 #1"
    src_dir.mkdir()
    src = src_dir / "報告 (最終).docx"
    src.write_bytes(samples[("docx", "rich")].read_bytes())
    before = src.read_bytes()
    [out] = run(src, tmp_path / "out", F.DOCX, F.PDF)
    assert out.name == "報告 (最終).pdf"
    assert src.read_bytes() == before
    assert list(src_dir.iterdir()) == [src]


def test_libreoffice_docx_output_converts_to_markdown(convert, tmp_path):
    """LibreOffice 轉出的 DOCX 以 numPr 編號清單（不使用清單樣式），DOCX → MD 仍須正確辨識。"""
    import markdown
    from convert_helpers import MD_EXTENSIONS
    [docx_out] = convert("doc", F.DOCX)
    [md] = run(docx_out, tmp_path, F.DOCX, F.MD)
    soup = BeautifulSoup(markdown.markdown(md.read_text(encoding="utf-8"), extensions=MD_EXTENSIONS), "html.parser")
    assert [h.get_text() for h in soup.find_all("h1")] == ["Rich Document 標題"]
    assert [li.get_text().strip() for li in soup.select("ul li")] == ["項目一", "項目二"]
    rows = [[c.get_text() for c in tr.find_all(["th", "td"])] for tr in soup.find("table").find_all("tr")]
    assert rows == [[f"R{r}C{c}" for c in range(3)] for r in range(3)]
    assert "第一段文字，包含粗體。" in [s.get_text() for s in soup.find_all("strong")]


def test_hidden_slides_not_exported_to_pdf(tmp_path):
    """與警告說明一致：轉為 PDF 時依放映邏輯略過隱藏投影片。"""
    src = tmp_path / "hidden.pptx"
    prs = pptx.Presentation()
    for i in range(3):
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = f"slide {i + 1}"
    prs.slides[1]._element.set("show", "0")
    prs.save(src)
    [out] = run(src, tmp_path / "out", F.PPTX, F.PDF)
    assert [t.strip() for t in page_texts(out)] == ["slide 1", "slide 3"]
