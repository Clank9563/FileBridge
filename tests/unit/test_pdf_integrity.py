"""PDF 文字重疊偵測：抓出排版錯誤，且不誤判浮水印、加粗重複繪製與緊密行距。

測試頁面以 reportlab（僅測試使用）繪製，再交給產品使用的 PDF 引擎（PDFium）開啟檢查。
"""
import pytest

from pdf_tools import PdfBuilder
from universal_converter.engines import pdf_engine
from universal_converter.validators.pdf_integrity import overlapping_text


def _overlaps(draw, limit: int = 1):
    doc = PdfBuilder()
    draw(doc.new_page())
    data = doc.tobytes()
    with pdf_engine.LOCK:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(data)
        try:
            return overlapping_text(pdf[0], limit)
        finally:
            pdf.close()


def test_text_drawn_over_other_text_detected():
    def draw(p):
        p.text(72, 72, "ABCDEF", size=12)
        p.text(72, 72, "XYZ", size=12)  # 與 ABC 疊在同一位置
    assert _overlaps(draw)


@pytest.mark.parametrize("name, draw", [
    ("normal_text", lambda p: p.text(72, 72, "Normal text 一般文字", size=12)),
    ("fake_bold_double_print", lambda p: (p.text(72, 72, "Bold", size=12),
                                          p.text(72.3, 72, "Bold", size=12))),
    ("watermark_behind_text", lambda p: (p.text(72, 200, "DRAFT", size=120),
                                         p.text(80, 160, "body text over watermark", size=11))),
    ("tight_leading", lambda p: p.text(72, 72, "Line one text\nLine two text\nLine three",
                                       size=40, lineheight=0.8)),
    ("adjacent_words", lambda p: (p.text(72, 72, "left", size=12),
                                  p.text(95, 72, "right", size=12))),
])
def test_no_false_positive(name, draw):
    assert _overlaps(draw) == []
