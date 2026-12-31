"""PDF 轉換整合測試：實際轉換真實 PDF，重新以目標格式解析並比對內容。

這些測試是 conversion_matrix.VERIFIED 中 PDF 相關組合的測試依據。
"""
import re
import unicodedata
import zipfile

import markdown
import pypdf
import pytest
from bs4 import BeautifulSoup
from PIL import Image

import factory
from convert_helpers import (
    MD_EXTENSIONS, is_uniform, output_text, pdf_text, run, same_chars, squash,
)
from pdf_tools import PdfBuilder, open_pdf, page_size
from universal_converter.converters.pdf_converter import MAX_IMAGE_SIDE, MSG_NO_TEXT, RENDER_DPI
from universal_converter.models.enums import DocFormat as F, ErrorCode
from universal_converter.models.errors import ConverterError

IMAGE_TARGETS = [F.PNG, F.JPG, F.WEBP]
TEXT_TARGETS = [F.TXT, F.MD, F.HTML, F.DOCX]
PIL_NAME = {F.PNG: "PNG", F.JPG: "JPEG", F.WEBP: "WEBP"}

MARKUP_LINES = [
    "# Not a heading",
    "<script>alert(1)</script> <b>not bold</b>",
    "*not em* _x_ [link](http://example.com) `code` ![img](a.png)",
    "| a | b |",
    "|---|---|",
    "1. not a list",
    "- not a list",
    "+ plus",
    "> not a quote",
    "---",
    "===",
    "&amp; \\ backslash ~~strike~~ &lt;",
    "```",
]


@pytest.fixture(scope="module")
def markup_pdf(tmp_path_factory):
    path = tmp_path_factory.mktemp("markup") / "markup.pdf"
    page = PdfBuilder().new_page()
    for i, line in enumerate(MARKUP_LINES):
        page.text(72, 72 + i * 30, line)  # 每行獨立，間距大，各自成為區塊
    page.save(path)
    return path


@pytest.fixture(scope="module")
def image_only_pdf(tmp_path_factory):
    path = tmp_path_factory.mktemp("imgpdf") / "scan.pdf"
    img = tmp_path_factory.mktemp("imgsrc") / "a.png"
    factory.make_image(img, "rich", "PNG")
    PdfBuilder().new_page().image((0, 0, 595, 842), img).save(path)
    return path


# ── PDF → 圖片 ──

class TestPdfToImage:
    @pytest.mark.parametrize("target", IMAGE_TARGETS)
    def test_single_page_gives_single_file(self, samples, tmp_path, target):
        outputs = run(samples[("pdf", "normal")], tmp_path, F.PDF, target)
        assert outputs == [tmp_path / f"normal.{target.value}"]
        with Image.open(outputs[0]) as img:
            assert img.format == PIL_NAME[target]
            w, h = page_size(open_pdf(samples[("pdf", "normal")]).pages[0])
            expected = (w * RENDER_DPI / 72, h * RENDER_DPI / 72)
            assert all(abs(a - b) <= 1 for a, b in zip(img.size, expected)), (img.size, expected)
            assert not is_uniform(img), "有文字的頁面不應渲染成空白圖片"

    @pytest.mark.parametrize("target", IMAGE_TARGETS)
    def test_multi_page_one_image_per_page_in_folder(self, samples, tmp_path, target):
        outputs = run(samples[("pdf", "rich")], tmp_path, F.PDF, target)
        folder = tmp_path / "rich"
        assert outputs == [folder / f"rich_p{i:03d}.{target.value}" for i in (1, 2, 3)]
        assert sorted(folder.iterdir()) == outputs, "資料夾內不應有其他檔案"
        zoom = RENDER_DPI / 72
        for out in outputs:
            with Image.open(out) as img:
                rgb = img.convert("RGB")
                # 樣本中的紅色圖片位於 (72,150)-(272,300) 點；檢查中心像素顏色
                r, g, b = rgb.getpixel((int(172 * zoom), int(225 * zoom)))
                assert r > 170 and g < 70 and b < 70, (out.name, (r, g, b))
                # 文字區域（標題附近）應有深色像素
                title = rgb.crop((int(72 * zoom), int(55 * zoom), int(300 * zoom), int(78 * zoom)))
                assert min(title.convert("L").getextrema()) < 100

    def test_pages_render_matches_direct_render(self, samples, tmp_path):
        """PNG 為無損格式：輸出應與 PDFium 直接渲染的像素完全一致。
        渲染內容本身是否正確（圖片位置與顏色、文字）由 test_multi_page_one_image_per_page_in_folder 檢查。"""
        import pypdfium2 as pdfium
        outputs = run(samples[("pdf", "rich")], tmp_path, F.PDF, F.PNG)
        zoom = RENDER_DPI / 72
        doc = pdfium.PdfDocument(str(samples[("pdf", "rich")]))
        try:
            for i, out in enumerate(outputs):
                direct = doc[i].render(scale=zoom).to_pil().convert("RGB")
                with Image.open(out) as img:
                    assert img.convert("RGB").tobytes() == direct.tobytes()
        finally:
            doc.close()

    def test_blank_page_stays_blank(self, samples, tmp_path):
        outputs = run(samples[("pdf", "blank")], tmp_path, F.PDF, F.PNG)
        with Image.open(outputs[0]) as img:
            assert is_uniform(img)

    def test_special_filename(self, samples, tmp_path):
        src = tmp_path / "中文 檔名 #1 (副本).pdf"
        src.write_bytes(samples[("pdf", "rich")].read_bytes())
        outputs = run(src, tmp_path / "out", F.PDF, F.PNG)
        assert [p.name for p in outputs] == [f"中文 檔名 #1 (副本)_p00{i}.png" for i in (1, 2, 3)]

    def test_page_number_width_grows(self, tmp_path):
        src = tmp_path / "many.pdf"
        doc = PdfBuilder()
        for i in range(1001):
            doc.new_page(50, 50).text(5, 25, str(i + 1), size=8)
        doc.save(src)
        outputs = run(src, tmp_path, F.PDF, F.PNG)
        assert len(outputs) == 1001
        assert outputs[0].name == "many_p0001.png" and outputs[-1].name == "many_p1001.png"

    @pytest.mark.filterwarnings("ignore::PIL.Image.DecompressionBombWarning")
    def test_huge_page_is_scaled_within_limits(self, tmp_path):
        src = tmp_path / "huge.pdf"
        PdfBuilder().new_page(14400, 14400).text(100, 300, "big", size=200).save(src)
        outputs = run(src, tmp_path, F.PDF, F.WEBP)
        with Image.open(outputs[0]) as img:
            assert max(img.size) <= MAX_IMAGE_SIDE
            assert img.width * img.height <= 100_000_000

    def test_source_unchanged(self, samples, tmp_path):
        src = tmp_path / "src.pdf"
        src.write_bytes(samples[("pdf", "rich")].read_bytes())
        before = src.read_bytes()
        run(src, tmp_path / "out", F.PDF, F.JPG)
        assert src.read_bytes() == before
        assert sorted(p.name for p in tmp_path.iterdir()) == ["out", "src.pdf"]


# ── PDF → TXT / MD / HTML / DOCX ──

class TestPdfToText:
    @pytest.mark.parametrize("target", TEXT_TARGETS)
    @pytest.mark.parametrize("kind", ["normal", "rich"])
    def test_text_identical_in_reading_order(self, samples, tmp_path, target, kind):
        src = samples[("pdf", kind)]
        [out] = run(src, tmp_path, F.PDF, target)
        assert squash(output_text(out, target)) == squash(pdf_text(src))

    @pytest.mark.parametrize("target", TEXT_TARGETS)
    def test_special_characters_preserved(self, samples, tmp_path, target):
        """特殊字元樣本含從右至左文字，閱讀順序可能不同，因此比對字元內容是否完整。

        零寬字元（U+200B 等 Unicode「格式字元」）畫面上看不到，PDFium 擷取文字時會略過，
        比對時不計入；其餘每個看得到的字都必須保留。"""
        src = samples[("pdf", "special")]
        [out] = run(src, tmp_path, F.PDF, target)
        text = output_text(out, target)
        visible = "".join(c for c in pdf_text(src) if unicodedata.category(c) != "Cf")
        assert same_chars(text, visible)
        for fragment in ("中文繁體", "简体", "日本語", "한국어", "<>&\"'%$#@!"):
            assert fragment in text

    @pytest.mark.parametrize("target", TEXT_TARGETS)
    def test_markup_in_pdf_stays_literal_text(self, markup_pdf, tmp_path, target):
        """PDF 中看似 Markdown / HTML 語法的文字，輸出後必須仍是原文字，不得變成格式或可執行內容。"""
        [out] = run(markup_pdf, tmp_path, F.PDF, target)
        text = output_text(out, target)
        assert squash(text) == squash(pdf_text(markup_pdf))
        for line in MARKUP_LINES:
            assert line in text, line
        if target in (F.MD, F.HTML):
            raw = out.read_text(encoding="utf-8")
            html = markdown.markdown(raw, extensions=MD_EXTENSIONS) if target == F.MD else raw
            soup = BeautifulSoup(html, "html.parser")
            forbidden = ["script", "b", "em", "strong", "a", "img", "code", "pre", "table",
                         "ol", "ul", "blockquote", "h1", "h2", "del", "hr"]
            assert [t.name for t in soup.find_all(forbidden)] == []

    def test_pages_separated(self, samples, tmp_path):
        src = samples[("pdf", "rich")]
        [md] = run(src, tmp_path, F.PDF, F.MD)
        soup = BeautifulSoup(markdown.markdown(md.read_text(encoding="utf-8")), "html.parser")
        assert len(soup.find_all("hr")) == 2
        [html] = run(src, tmp_path, F.PDF, F.HTML)
        soup = BeautifulSoup(html.read_text(encoding="utf-8"), "html.parser")
        assert [s["data-page"] for s in soup.find_all("section")] == ["1", "2", "3"]
        assert soup.find("meta", charset="utf-8") is not None
        [dx] = run(src, tmp_path, F.PDF, F.DOCX)
        with zipfile.ZipFile(dx) as zf:
            body = zf.read("word/document.xml").decode("utf-8")
        assert len(re.findall(r'<w:br w:type="page"/>', body)) == 2

    def test_html_has_no_external_resources(self, samples, tmp_path):
        [out] = run(samples[("pdf", "rich")], tmp_path, F.PDF, F.HTML)
        soup = BeautifulSoup(out.read_text(encoding="utf-8"), "html.parser")
        assert soup.find_all(["script", "link", "img", "iframe"]) == []

    def test_output_is_utf8(self, samples, tmp_path):
        [out] = run(samples[("pdf", "special")], tmp_path, F.PDF, F.TXT)
        out.read_bytes().decode("utf-8")
        assert not out.read_bytes().startswith(b"\xef\xbb\xbf")

    @pytest.mark.parametrize("target", TEXT_TARGETS)
    @pytest.mark.parametrize("kind", ["blank", "image_only"])
    def test_pdf_without_text_is_refused(self, samples, image_only_pdf, tmp_path, target, kind):
        src = image_only_pdf if kind == "image_only" else samples[("pdf", "blank")]
        with pytest.raises(ConverterError) as exc:
            run(src, tmp_path, F.PDF, target)
        assert exc.value.code == ErrorCode.CONVERSION_FAILED
        assert exc.value.user_message == MSG_NO_TEXT
        assert list(tmp_path.iterdir()) == []


# ── 錯誤情境 ──

@pytest.mark.parametrize("target", [F.PNG, F.TXT, F.DOCX])
@pytest.mark.parametrize("keep", [0.3, 0.5, 0.9])
def test_truncated_pdf_is_rejected_not_partially_converted(samples, tmp_path, target, keep):
    """截斷的 PDF 常被 PDF 程式庫自動修復成「可開啟但缺頁」，不得產生不完整的輸出。"""
    data = samples[("pdf", "rich")].read_bytes()
    src = tmp_path / "truncated.pdf"
    src.write_bytes(data[: int(len(data) * keep)])
    with pytest.raises(ConverterError) as exc:
        run(src, tmp_path / "out", F.PDF, target)
    assert exc.value.code == ErrorCode.CORRUPTED_FILE
    assert not (tmp_path / "out").exists()


def test_repaired_but_intact_pdf_still_converts(samples, tmp_path):
    """只有 xref 損壞、頁面內容完好的 PDF 修復後可正常轉換，不應誤判為損壞。"""
    data = samples[("pdf", "rich")].read_bytes()
    src = tmp_path / "badxref.pdf"
    src.write_bytes(data[: data.rindex(b"startxref")])  # 移除結尾 xref 位置，內容物件完整
    assert len(pypdf.PdfReader(str(samples[("pdf", "rich")]), strict=True).pages) == 3
    with pytest.raises(pypdf.errors.PdfReadError):
        pypdf.PdfReader(str(src), strict=True)          # 確認檔案結構真的損壞，需要修復才能開啟
    [out] = run(src, tmp_path / "out", F.PDF, F.TXT)
    assert squash(output_text(out, F.TXT)) == squash(pdf_text(samples[("pdf", "rich")]))


@pytest.mark.parametrize("target", [F.PNG, F.TXT])
def test_encrypted_pdf_is_rejected(tmp_path, target):
    src = tmp_path / "enc.pdf"
    factory.make_encrypted_pdf(src)
    with pytest.raises(ConverterError) as exc:
        run(src, tmp_path / "out", F.PDF, target)
    assert exc.value.code == ErrorCode.PASSWORD_PROTECTED

