"""Phase 6：MD、TXT、HTML、CSV 作為來源的 16 組轉換（真實文件、重新解析輸出比對內容）。

需要 LibreOffice 的測試以 soffice fixture 標示；找不到 LibreOffice 時跳過。
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import unicodedata
from collections import Counter
from pathlib import Path

import docx
import markdown
import openpyxl
import pytest
from bs4 import BeautifulSoup

from factory import SPECIAL
from convert_helpers import MD_EXTENSIONS, converter_for, pdf_text, run
from pdf_tools import image_count, link_uris, open_pdf, page_size
from universal_converter.models.enums import DocFormat as F, ErrorCode
from universal_converter.models.errors import ConverterError

# ── 測試文件 ──
MD_RICH = """# 主標題

## 第二層標題

一般段落，含 **粗體**、*斜體*、`行內程式碼` 與 [連結](https://example.com/a)。

- 項目甲
- 項目乙

1. 第一步
2. 第二步

| 名稱 | 數量 |
|---|---|
| 蘋果 | 3 |
| 香蕉 | 5 |

```python
def f():
    return "縮排保留"
```

> 引言文字

逸出字元：\\*不是斜體\\*
"""

HTML_RICH = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>網頁標題</title></head><body>
<h1>網頁主標題</h1><h2>小節</h2>
<p>段落含 <strong>粗體</strong> 與 <em>斜體</em>，以及 <a href="https://example.com/b">外部連結</a>。</p>
<ul><li>清單一</li><li>清單二</li></ul>
<ol><li>步驟一</li><li>步驟二</li></ol>
<table><tr><th>欄位</th><th>值</th></tr><tr><td>甲</td><td>100</td></tr><tr><td>乙</td><td>200</td></tr></table>
<p><img alt="紅點" src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAoAAAAKCAIAAAACUFjqAAAAEklEQVR4nGP4z8CAB+GTG8HSALfKY52fTcuYAAAAAElFTkSuQmCC"></p>
</body></html>
"""

TXT_RICH = ("第一行文字\n"
            "    縮排四格的行\n"
            "\tTab 開頭的行\n"
            "\n"
            "# 這不是標題\n"
            "- 這不是清單\n"
            "1. 這不是編號\n"
            "<b>這不是標籤</b> & *星號* _底線_ [方括號](x)\n"
            "連續    空白\n")

CSV_RICH = ('代碼,名稱,金額,備註\n'
            '00123,"含逗號, 與 ""引號""",1.50,=1+2\n'
            '1234567890123456789,蘋果,42,+SUM(A1)\n'
            '-0,香蕉,-7,@cmd\n'
            '2024-01-02,"多行\n內容",3.14,50%\n'
            '|管線|,*星號*,0,\n')

LO_PAIRS = [(F.MD, F.PDF), (F.MD, F.DOCX), (F.MD, F.TXT), (F.HTML, F.PDF), (F.HTML, F.DOCX),
            (F.HTML, F.TXT), (F.HTML, F.MD), (F.TXT, F.PDF), (F.TXT, F.DOCX), (F.CSV, F.PDF)]


def _pair_id(pair) -> str:
    return f"{pair[0].value}-{pair[1].value}"


def chars(text: str) -> Counter:
    """字元多重集合：忽略空白、格式字元（零寬字元等）與 NFKC 差異。"""
    text = unicodedata.normalize("NFKC", text)
    return Counter(c for c in text if not c.isspace() and unicodedata.category(c) != "Cf")


def contains_chars(haystack: str, needle: str) -> bool:
    need, have = chars(needle), chars(haystack)
    return all(have[c] >= n for c, n in need.items())


def csv_rows(text: str) -> list[list[str]]:
    return [r for r in csv.reader(io.StringIO(text)) if r]


def md_html(path: Path) -> BeautifulSoup:
    return BeautifulSoup(markdown.markdown(path.read_text(encoding="utf-8"), extensions=MD_EXTENSIONS),
                         "html.parser")


def table_cells(soup: BeautifulSoup) -> list[list[str]]:
    return [[c.get_text() for c in tr.find_all(["th", "td"])] for tr in soup.find("table").find_all("tr")]


@pytest.fixture(scope="module")
def docs(tmp_path_factory, samples) -> dict[str, Path]:
    d = tmp_path_factory.mktemp("text_sources")
    files = {"md": MD_RICH, "html": HTML_RICH, "txt": TXT_RICH, "csv": CSV_RICH}
    out = {}
    for ext, text in files.items():
        p = d / f"rich_{ext}.{ext}"
        p.write_bytes(text.encode("utf-8"))   # 以位元組寫入，避免 Windows 換行轉換
        out[ext] = p
    semi = d / "semi.csv"
    semi.write_bytes("品名;單價\n茶;30\n咖啡;\"4;5\"\n".encode("utf-8"))
    out["csv_semi"] = semi
    wide = d / "wide.csv"
    header = [f"欄位{i:02d}" for i in range(25)]
    rows = [[f"第{r}列第{c}欄的較長內容文字" for c in range(25)] for r in range(30)]
    wide.write_bytes("\n".join(",".join(x) for x in [header, *rows]).encode("utf-8"))
    out["csv_wide"] = wide
    long_cell = d / "long_cell.csv"
    long_cell.write_bytes(("標題,說明\n項目," + "很長的說明文字" * 200 + "\n").encode("utf-8"))
    out["csv_long"] = long_cell
    big5 = d / "big5.txt"
    big5.write_bytes("繁體中文 Big5 編碼文字\n第二行\n".encode("cp950"))
    out["txt_big5"] = big5
    for fmt in ("md", "html", "txt", "csv"):
        out[f"{fmt}_special"] = samples[(fmt, "special")]
    return out


@pytest.fixture(scope="module")
def convert(docs, tmp_path_factory):
    cache: dict[tuple[str, F], list[Path]] = {}
    out_root = tmp_path_factory.mktemp("text_out")

    def _convert(key: str, target: F) -> list[Path]:
        if (key, target) not in cache:
            src = docs[key]
            source = F(src.suffix[1:])
            cache[(key, target)] = run(src, out_root / f"{key}_{target.value}", source, target)
        return cache[(key, target)]
    return _convert


# ══ 不經 LibreOffice ══
class TestTxtSource:
    def test_txt_to_html_preserves_text_exactly(self, convert):
        soup = BeautifulSoup(convert("txt", F.HTML)[0].read_text(encoding="utf-8"), "html.parser")
        assert soup.find("pre").get_text() == TXT_RICH.rstrip()
        assert soup.find("b") is None   # 原文中的標籤必須被逸出，不能變成真正的標籤

    def test_txt_to_markdown_renders_as_plain_text(self, convert):
        soup = md_html(convert("txt", F.MD)[0])
        assert {t.name for t in soup.find_all(True)} <= {"p", "br"}   # 沒有被誤判成標題、清單、連結
        rendered = [re.sub(r"\s+", " ", ln).strip() for ln in soup.get_text().split("\n") if ln.strip()]
        expected = [re.sub(r"\s+", " ", ln).strip() for ln in TXT_RICH.split("\n") if ln.strip()]
        assert rendered == expected

    def test_big5_txt_is_decoded(self, convert):
        soup = BeautifulSoup(convert("txt_big5", F.HTML)[0].read_text(encoding="utf-8"), "html.parser")
        assert "繁體中文 Big5 編碼文字" in soup.get_text()


class TestMdToHtml:
    def test_structure(self, convert):
        soup = BeautifulSoup(convert("md", F.HTML)[0].read_text(encoding="utf-8"), "html.parser")
        assert soup.title.text == "主標題"
        assert soup.h1.text == "主標題" and soup.h2.text == "第二層標題"
        assert [li.text for li in soup.ul.find_all("li")] == ["項目甲", "項目乙"]
        assert [li.text for li in soup.ol.find_all("li")] == ["第一步", "第二步"]
        assert table_cells(soup) == [["名稱", "數量"], ["蘋果", "3"], ["香蕉", "5"]]
        assert soup.strong.text == "粗體" and soup.em.text == "斜體"
        assert soup.find("a")["href"] == "https://example.com/a"
        assert '    return "縮排保留"' in soup.find("pre").get_text()
        assert "*不是斜體*" in soup.get_text()

    def test_raw_html_is_sanitized(self, tmp_path):
        src = tmp_path / "x.md"
        src.write_text('# 標題\n\n<script>alert(1)</script>\n\n<img src="http://127.0.0.1:9/x.png" onerror="y()">\n\n'
                       '<a href="javascript:alert(1)">壞</a> <span onclick="z()">文字</span>\n', encoding="utf-8")
        html = run(src, tmp_path, F.MD, F.HTML)[0].read_text(encoding="utf-8")
        for bad in ("<script", "alert", "http://127.0.0.1", "onerror", "onclick", "javascript:"):
            assert bad not in html
        assert "文字" in html and "壞" in html


class TestCsvToHtmlMd:
    def test_csv_to_html_table(self, convert):
        soup = BeautifulSoup(convert("csv", F.HTML)[0].read_text(encoding="utf-8"), "html.parser")
        cells = [[c.get_text("\n") for c in tr.find_all(["th", "td"])] for tr in soup.find_all("tr")]
        assert cells == csv_rows(CSV_RICH)
        assert soup.find("th").text == "代碼"
        assert '含逗號, 與 "引號"' in soup.get_text()   # 標準 CSV 的 "" 引號正確還原

    def test_csv_to_markdown_table(self, convert):
        soup = md_html(convert("csv", F.MD)[0])
        got = [[c.get_text("\n") for c in tr.find_all(["th", "td"])] for tr in soup.find_all("tr")]
        assert got == [[c.strip() for c in r] for r in csv_rows(CSV_RICH)]

    def test_semicolon_delimiter(self, convert):
        soup = BeautifulSoup(convert("csv_semi", F.HTML)[0].read_text(encoding="utf-8"), "html.parser")
        assert table_cells(soup) == [["品名", "單價"], ["茶", "30"], ["咖啡", "4;5"]]


@pytest.mark.parametrize("pair", [(F.TXT, F.HTML), (F.TXT, F.MD), (F.MD, F.HTML), (F.CSV, F.HTML), (F.CSV, F.MD)],
                         ids=_pair_id)
def test_special_characters_without_libreoffice(convert, pair):
    source, target = pair
    out = convert(f"{source.value}_special", target)[0].read_text(encoding="utf-8")
    if target == F.MD:
        text = BeautifulSoup(markdown.markdown(out, extensions=MD_EXTENSIONS), "html.parser").get_text()
    else:
        text = BeautifulSoup(out, "html.parser").body.get_text()
    assert contains_chars(text, SPECIAL)


# ══ CSV → XLSX ══
class TestCsvToXlsx:
    @pytest.fixture(scope="class")
    @classmethod
    def sheet(cls, convert):
        with convert("csv", F.XLSX)[0].open("rb") as fh:
            wb = openpyxl.load_workbook(fh)
        return wb.active

    def test_values_and_types(self, sheet):
        rows = [[c.value for c in r] for r in sheet.iter_rows()]
        assert rows[0] == ["代碼", "名稱", "金額", "備註"]
        assert rows[1][0] == "00123"                    # 前導零保留為文字
        assert rows[2][0] == "1234567890123456789"      # 超過 15 位數保留為文字（避免精度遺失）
        assert rows[3][0] == "-0" and rows[3][2] == -7
        assert rows[4][0] == "2024-01-02"               # 日期不自動轉換
        assert rows[1][2] == "1.50"                     # 尾數 0 會遺失，保留為文字
        assert rows[2][2] == 42 and rows[4][2] == 3.14 and rows[5][2] == 0
        assert rows[4][1] == "多行\n內容" and rows[4][3] == "50%"
        assert rows[1][1] == '含逗號, 與 "引號"'

    def test_formula_like_text_is_not_a_formula(self, sheet):
        for ref, text in (("D2", "=1+2"), ("D3", "+SUM(A1)"), ("D4", "@cmd")):
            assert sheet[ref].value == text and sheet[ref].data_type == "s"

    def test_libreoffice_does_not_evaluate_formula_text(self, soffice, convert, tmp_path):
        # 以已驗證的 XLSX → CSV（LibreOffice 會重新計算公式）讀回：必須是原文字，不是 3
        warnings: list[str] = []
        out = run(convert("csv", F.XLSX)[0], tmp_path, F.XLSX, F.CSV, integrity_warnings=warnings)
        rows = csv_rows(out[0].read_bytes().decode("utf-8-sig"))
        assert rows[1][3] == "=1+2" and rows[2][3] == "+SUM(A1)"
        # 這些文字在 Excel 直接開啟 CSV 時會被當成公式：照原樣輸出，並提出 CSV 公式注入警告（Phase 11）
        assert len(warnings) == 1 and "可能被當成公式執行" in warnings[0]

    def test_special_characters(self, convert):
        with convert("csv_special", F.XLSX)[0].open("rb") as fh:
            ws = openpyxl.load_workbook(fh).active
        assert ws["A1"].value == SPECIAL and ws["B1"].value == 1


@pytest.mark.parametrize("target", [F.XLSX, F.PDF], ids=lambda t: t.value)
def test_control_characters_are_refused(tmp_path, target, request):
    if target == F.PDF:
        request.getfixturevalue("soffice")
    src = tmp_path / "ctrl.csv"
    src.write_bytes("a,b\n1,x\x01y\n".encode("utf-8"))
    with pytest.raises(ConverterError) as exc:
        run(src, tmp_path / "out", F.CSV, target)
    assert exc.value.code == ErrorCode.CONVERSION_FAILED and "控制字元" in exc.value.user_message


@pytest.mark.parametrize("pair", [(F.MD, F.HTML), (F.TXT, F.MD), (F.CSV, F.XLSX)], ids=_pair_id)
def test_blank_source_is_refused(samples, pair):
    source, target = pair
    with pytest.raises(ConverterError) as exc:
        converter_for(source, target).validate_input(samples[(source.value, "blank")], source)
    assert exc.value.code == ErrorCode.CONVERSION_FAILED


# ══ 經 LibreOffice ══
@pytest.mark.requires_libreoffice
class TestMarkupViaLibreOffice:
    @pytest.fixture(autouse=True)
    def _lo(self, soffice):
        pass

    def test_md_to_docx(self, convert):
        d = docx.Document(str(convert("md", F.DOCX)[0]))
        styles = {p.text.strip(): p.style.name for p in d.paragraphs if p.text.strip()}
        assert styles["主標題"] == "Heading 1" and styles["第二層標題"] == "Heading 2"
        assert [[c.text for c in r.cells] for r in d.tables[0].rows] == [["名稱", "數量"], ["蘋果", "3"], ["香蕉", "5"]]
        text = "\n".join(p.text for p in d.paragraphs)
        for s in ("項目甲", "第二步", '    return "縮排保留"', "引言文字", "*不是斜體*"):
            assert s in text

    def test_md_to_pdf(self, convert):
        text = pdf_text(convert("md", F.PDF)[0])
        for s in ("主標題", "粗體", "項目乙", "第一步", "蘋果", "縮排保留", "引言文字", "*不是斜體*"):
            assert s in text

    def test_md_to_txt(self, convert):
        text = convert("md", F.TXT)[0].read_text(encoding="utf-8-sig")
        assert "名稱\t數量" in text and "蘋果\t3" in text
        for s in ("主標題", "項目甲", "第二步", '    return "縮排保留"', "*不是斜體*"):
            assert s in text

    def test_html_to_docx_keeps_structure_and_embedded_image(self, convert):
        d = docx.Document(str(convert("html", F.DOCX)[0]))
        styles = {p.text.strip(): p.style.name for p in d.paragraphs if p.text.strip()}
        assert styles["網頁主標題"] == "Heading 1"
        assert [[c.text for c in r.cells] for r in d.tables[0].rows] == [["欄位", "值"], ["甲", "100"], ["乙", "200"]]
        assert len(d.inline_shapes) == 1

    def test_html_to_pdf(self, convert):
        pdf = convert("html", F.PDF)[0]
        text = pdf_text(pdf)
        for s in ("網頁主標題", "粗體", "外部連結", "清單二", "步驟二", "甲", "200"):
            assert s in text
        pages = open_pdf(pdf).pages
        assert sum(image_count(p) for p in pages) == 1
        links = [uri for p in pages for uri in link_uris(p)]
        assert "https://example.com/b" in links

    def test_html_to_txt(self, convert):
        text = convert("html", F.TXT)[0].read_text(encoding="utf-8-sig")
        for s in ("網頁主標題", "清單一", "步驟二", "欄位\t值", "甲\t100"):
            assert s in text

    def test_html_to_markdown(self, convert):
        md = convert("html", F.MD)[0].read_text(encoding="utf-8")
        assert "# 網頁主標題" in md and "## 小節" in md
        soup = md_html(convert("html", F.MD)[0])
        assert table_cells(soup) == [["欄位", "值"], ["甲", "100"], ["乙", "200"]]
        assert [li.get_text().strip() for li in soup.find("ul").find_all("li")] == ["清單一", "清單二"]
        assert [li.get_text().strip() for li in soup.find("ol").find_all("li")] == ["步驟一", "步驟二"]
        assert soup.find("strong").text == "粗體"
        assert soup.find("a")["href"] == "https://example.com/b"

    def test_txt_to_docx_keeps_every_line(self, convert):
        d = docx.Document(str(convert("txt", F.DOCX)[0]))
        assert [p.text for p in d.paragraphs] == TXT_RICH.rstrip("\n").split("\n")

    def test_txt_to_pdf_keeps_indentation_and_literal_syntax(self, convert):
        lines = pdf_text(convert("txt", F.PDF)[0]).split("\n")
        assert "    縮排四格的行" in lines and "# 這不是標題" in lines and "- 這不是清單" in lines
        assert contains_chars("".join(lines), TXT_RICH)

    def test_csv_to_pdf_contains_every_cell(self, convert):
        text = pdf_text(convert("csv", F.PDF)[0])
        for row in csv_rows(CSV_RICH):
            for cell in row:
                assert contains_chars(text, cell), cell
        assert "=1+2" in text   # 公式文字原樣輸出

    def test_wide_csv_fits_page_without_clipping(self, convert):
        pdf = convert("csv_wide", F.PDF)[0]
        text = pdf_text(pdf)
        assert "第29列第24欄的較長內容文字" in re.sub(r"\s+", "", text)
        w, h = page_size(open_pdf(pdf).pages[0])
        assert w > h   # 欄位多時改為橫向

    def test_long_cell_is_wrapped_not_clipped(self, convert):
        assert contains_chars(pdf_text(convert("csv_long", F.PDF)[0]), "很長的說明文字" * 200)

    @pytest.mark.parametrize("pair", LO_PAIRS, ids=_pair_id)
    def test_special_characters(self, convert, pair):
        source, target = pair
        out = convert(f"{source.value}_special", target)
        if target == F.PDF:
            text = pdf_text(out[0])
        elif target == F.DOCX:
            text = "\n".join(p.text for p in docx.Document(str(out[0])).paragraphs)
        elif target == F.MD:
            text = md_html(out[0]).get_text()
        else:
            text = out[0].read_text(encoding="utf-8-sig")
        assert contains_chars(text, SPECIAL)

    def test_source_files_untouched(self, docs, convert):
        before = {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in docs.items()}
        convert("md", F.PDF)
        convert("html", F.MD)
        assert before == {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in docs.items()}
        assert not list(docs["md"].parent.glob(".~lock*"))


def test_decimal_with_trailing_zero_stays_text():
    """Phase 10 端對端測試發現：CSV 的 3.0 存成數值後在 Excel 會變成 3，必須保留為文字。"""
    from universal_converter.converters.text_converter import typed_value
    assert typed_value("3.0") == "3.0" and typed_value("0.0") == "0.0" and typed_value("-2.50") == "-2.50"
    assert typed_value("1.5") == 1.5 and typed_value("12") == 12
