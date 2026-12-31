"""內容比對（Content Integrity Checker）：以真實轉換的輸出為基礎，刻意破壞輸出後確認能被偵測。

正常樣本「不得有任何比對警告」由 convert_helpers.run 在所有整合測試中檢查；
本檔測試另一面：內容遺失、數量不足、圖片損壞時，結果必須是警告、INVALID 或 INCOMPLETE。
"""
from __future__ import annotations

import pptx
import pytest
from convert_helpers import run
from pdf_tools import PdfBuilder, open_pdf, page_size, text_pages
from PIL import Image, ImageOps

from universal_converter.converters.image_converter import flatten_on_white
from universal_converter.models.enums import DocFormat as F, ErrorCode
from universal_converter.models.errors import ConverterError, IncompleteOutputError
from universal_converter.validators.content_integrity import check_integrity, missing_text


def _invalid(src, source, outputs, target) -> ConverterError:
    with pytest.raises(ConverterError) as e:
        check_integrity(src, source, outputs, target)
    assert e.value.code == ErrorCode.VALIDATION_FAILED
    return e.value


# ── 文字 ──
UNIQUE_LINES = "".join(f"第 {i} 行：獨特內容 item-{i:03d} 的說明文字。\n" for i in range(40))


def test_missing_text_ignores_order_space_case_and_invisible_chars():
    assert missing_text("Hello  World\n你好", "你好\nhello​world")[0] == 0
    count, total, sample = missing_text("第一行\n第二行遺失", "第一行")
    assert count == 5 and total == 8 and sample == "第二行遺失"


def test_large_text_loss_is_invalid(samples, tmp_path):
    src = tmp_path / "lines.txt"
    src.write_text(UNIQUE_LINES, encoding="utf-8")
    out = run(src, tmp_path, F.TXT, F.HTML)[0]
    html = out.read_text(encoding="utf-8")
    tail = "".join(UNIQUE_LINES.splitlines(True)[20:]).rstrip("\n")
    assert tail in html
    out.write_text(html.replace(tail, ""), encoding="utf-8")
    err = _invalid(src, F.TXT, [out], F.HTML)
    assert not isinstance(err, IncompleteOutputError)
    assert "缺少大量來源內容" in err.user_message and "第 20 行" in err.user_message


def test_small_text_loss_is_a_warning_with_sample(tmp_path):
    src = tmp_path / "lines.txt"
    src.write_text(UNIQUE_LINES, encoding="utf-8")
    out = run(src, tmp_path, F.TXT, F.MD)[0]
    md = out.read_text(encoding="utf-8")
    out.write_text(md.replace("item\\-007", "").replace("item-007", ""), encoding="utf-8")
    warnings = check_integrity(src, F.TXT, [out], F.MD)
    assert len(warnings) == 1 and "找不到部分來源文字" in warnings[0] and "item-007" in warnings[0]


def test_docx_paragraph_loss_is_invalid(samples, tmp_path):
    src = samples[("docx", "rich")]
    out = run(src, tmp_path, F.DOCX, F.MD)[0]
    md = out.read_text(encoding="utf-8")
    assert "第二頁內容" in md
    out.write_text(md.replace("第二頁內容。", "").replace("第一段文字，包含粗體。", ""), encoding="utf-8")
    assert "第一段文字" in _invalid(src, F.DOCX, [out], F.MD).user_message


def test_hidden_docx_text_is_not_required(tmp_path):
    import docx
    d = docx.Document()
    p = d.add_paragraph("看得到的文字 visible text")
    p.add_run("隱藏的文字").font.hidden = True
    src = tmp_path / "hidden.docx"
    d.save(src)
    out = tmp_path / "hidden.txt"
    out.write_text("看得到的文字 visible text\n", encoding="utf-8")
    assert check_integrity(src, F.DOCX, [out], F.TXT) == []


def test_table_turned_into_text_is_a_warning(samples, tmp_path):
    src = samples[("md", "rich")]
    out = run(src, tmp_path, F.MD, F.HTML)[0]
    html = out.read_text(encoding="utf-8")
    start, end = html.index("<table"), html.index("</table>") + len("</table>")
    out.write_text(html[:start] + "<p>A B 1 2</p>" + html[end:], encoding="utf-8")
    warnings = check_integrity(src, F.MD, [out], F.HTML)
    assert warnings == ["來源有 1 個表格，轉換結果只有 0 個表格，部分表格可能已變成一般文字或遺失。"]


# ── 數量 ──
def test_missing_page_image_is_incomplete(samples, tmp_path):
    src = samples[("pdf", "rich")]
    outputs = run(src, tmp_path, F.PDF, F.PNG)
    assert len(outputs) == 3
    with pytest.raises(IncompleteOutputError, match="只產生了 2 張圖片"):
        check_integrity(src, F.PDF, outputs[:2], F.PNG)


def _slides(path, titles, hidden=()):
    prs = pptx.Presentation()
    for i, t in enumerate(titles):
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = t
        if i in hidden:
            s._element.set("show", "0")
    prs.save(path)


def _pdf_pages(path, texts):
    text_pages(texts, path)


def test_pptx_pdf_with_fewer_pages_is_incomplete(tmp_path):
    src, out = tmp_path / "s.pptx", tmp_path / "s.pdf"
    _slides(src, ["Slide one", "Slide two", "Slide three"])
    _pdf_pages(out, ["Slide one", "Slide two"])
    with pytest.raises(IncompleteOutputError, match="只有 2 頁，來源應有 3 頁"):
        check_integrity(src, F.PPTX, [out], F.PDF)


def test_hidden_slides_are_not_expected_in_pdf(tmp_path):
    src, out = tmp_path / "s.pptx", tmp_path / "s.pdf"
    _slides(src, ["Slide one", "Hidden slide", "Slide three"], hidden={1})
    _pdf_pages(out, ["Slide one", "Slide three"])
    assert check_integrity(src, F.PPTX, [out], F.PDF) == []


# ── 圖片 ──
def _replace(path, img):
    fmt = Image.open(path).format
    img.save(path, fmt, **({"lossless": True, "exact": True} if fmt == "WEBP" else {}))


def test_blank_page_image_is_invalid(samples, tmp_path):
    src = samples[("pdf", "rich")]
    outputs = run(src, tmp_path, F.PDF, F.PNG)
    size = Image.open(outputs[1]).size
    Image.new("RGB", size, "white").save(outputs[1])
    assert "第 2 頁：" in _invalid(src, F.PDF, outputs, F.PNG).user_message


def test_dense_line_drawing_page_is_not_flagged(tmp_path):
    """實際案例：架構圖投影片（密集細框與小字）轉 JPG 被誤判為「差異過大」。
    參考圖若直接畫成縮圖，PDFium 會把細線與文字畫得較粗較黑（此頁舊方法差異約 41）；
    改為以輸出解析度繪製後再縮小，差異只剩 JPG 壓縮損失。"""
    src = tmp_path / "dense.pdf"
    b = PdfBuilder().new_page(960, 540)
    for i in range(0, 900, 60):
        for j in range(0, 480, 40):
            b.rect((30 + i, 30 + j, 80 + i, 62 + j))
            b.text(34 + i, 36 + j, "EC2 t3\nAZ-1a", size=6)
    b.save(src)
    assert len(run(src, tmp_path / "out", F.PDF, F.JPG)) == 1   # run 內含內容比對，誤判會拋出例外


def test_damaged_page_image_is_invalid(samples, tmp_path):
    src = samples[("pdf", "rich")]
    outputs = run(src, tmp_path, F.PDF, F.JPG)
    with Image.open(outputs[0]) as im:
        ImageOps.invert(im.convert("RGB")).save(outputs[0], "JPEG")
    assert "差異過大" in _invalid(src, F.PDF, outputs, F.JPG).user_message


@pytest.mark.parametrize("damage, message", [
    ("resize", "尺寸"), ("blank", "空白"), ("invert", "差異過大"), ("drop_alpha", "透明"),
])
def test_damaged_image_conversion_is_invalid(samples, tmp_path, damage, message):
    src = samples[("png", "rich")]
    out = run(src, tmp_path, F.PNG, F.WEBP)[0]
    with Image.open(src) as im:
        im.load()
        bad = {"resize": lambda: im.resize((320, 240)),
               "blank": lambda: Image.new("RGBA", im.size, (255, 255, 255, 0)),
               "invert": lambda: ImageOps.invert(flatten_on_white(im)),
               # 攤平後的顏色相同，但透明度遺失
               "drop_alpha": lambda: flatten_on_white(im).convert("RGBA")}[damage]()
    _replace(out, bad)
    assert message in _invalid(src, F.PNG, [out], F.WEBP).user_message


def test_blank_image_pdf_is_invalid(samples, tmp_path):
    src = samples[("jpg", "rich")]
    out = run(src, tmp_path, F.JPG, F.PDF)[0]
    w, h = page_size(open_pdf(out).pages[0])
    PdfBuilder().new_page(w, h).save(out)
    assert "空白" in _invalid(src, F.JPG, [out], F.PDF).user_message


def test_blank_source_image_is_not_a_false_positive(samples, tmp_path):
    src = samples[("png", "blank")]
    out = run(src, tmp_path, F.PNG, F.JPG)[0]
    assert check_integrity(src, F.PNG, [out], F.JPG) == []


# ── 實測發現：文字方塊內容在 DOCX → TXT（LibreOffice）與 DOCX → MD 會被靜默丟棄 ──
_TEXTBOX = (
    '<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    ' xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
    ' xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"'
    ' xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"'
    ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:v="urn:schemas-microsoft-com:vml">'
    '<mc:AlternateContent><mc:Choice Requires="wps"><w:drawing><wp:anchor distT="0" distB="0" distL="0" distR="0"'
    ' simplePos="0" relativeHeight="1" behindDoc="0" locked="0" layoutInCell="1" allowOverlap="1">'
    '<wp:simplePos x="0" y="0"/><wp:positionH relativeFrom="column"><wp:posOffset>0</wp:posOffset></wp:positionH>'
    '<wp:positionV relativeFrom="paragraph"><wp:posOffset>0</wp:posOffset></wp:positionV>'
    '<wp:extent cx="2000000" cy="600000"/><wp:wrapSquare wrapText="bothSides"/><wp:docPr id="10" name="TB"/>'
    '<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp>'
    '<wps:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="2000000" cy="600000"/></a:xfrm>'
    '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></wps:spPr><wps:txbx><w:txbxContent><w:p><w:r>'
    '<w:t>TEXTBOX 文字方塊內容 unique</w:t></w:r></w:p></w:txbxContent></wps:txbx><wps:bodyPr/></wps:wsp>'
    '</a:graphicData></a:graphic></wp:anchor></w:drawing></mc:Choice><mc:Fallback><w:pict>'
    '<v:rect style="width:150pt;height:45pt"><v:textbox><w:txbxContent><w:p><w:r>'
    '<w:t>TEXTBOX 文字方塊內容 unique</w:t></w:r></w:p></w:txbxContent></v:textbox></v:rect></w:pict>'
    '</mc:Fallback></mc:AlternateContent></w:r>'
)


@pytest.fixture
def textbox_docx(tmp_path):
    import docx
    from lxml import etree
    d = docx.Document()
    d.add_paragraph("small caps text ALL CAPS test").runs[0].font.all_caps = True   # PDF 中顯示為大寫
    d.add_paragraph("一般段落 normal paragraph " * 5)
    d.add_paragraph()._p.append(etree.fromstring(_TEXTBOX))
    path = tmp_path / "textbox.docx"
    d.save(path)
    return path


def test_textbox_lost_in_markdown_is_refused(textbox_docx, tmp_path):
    with pytest.raises(ConverterError, match="TEXTBOX 文字方塊內容 unique"):
        run(textbox_docx, tmp_path, F.DOCX, F.MD)


@pytest.mark.requires_libreoffice
def test_textbox_lost_in_txt_is_refused(soffice, textbox_docx, tmp_path):
    with pytest.raises(ConverterError, match="TEXTBOX 文字方塊內容 unique"):
        run(textbox_docx, tmp_path, F.DOCX, F.TXT)


@pytest.mark.requires_libreoffice
@pytest.mark.parametrize("target", [F.PDF, F.HTML])
def test_textbox_and_all_caps_kept_without_warning(soffice, textbox_docx, tmp_path, target):
    run(textbox_docx, tmp_path, F.DOCX, target)   # run 會檢查內容比對沒有警告（替換用的備援內容不重複計算）
