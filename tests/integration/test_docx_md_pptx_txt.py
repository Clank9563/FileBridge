"""DOCX → MD 與 PPTX → TXT 整合測試（python-docx / python-pptx，不需 LibreOffice）。

這些測試是 conversion_matrix.VERIFIED 中這兩個組合的測試依據。
"""
import io

import docx
import markdown
import pptx
import pytest
from bs4 import BeautifulSoup
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pptx.util import Inches

import factory
from convert_helpers import MD_EXTENSIONS, run
from universal_converter.models.enums import DocFormat as F, ErrorCode
from universal_converter.models.errors import ConverterError

MARKUP = "# 不是標題 *不是強調* <script>alert(1)</script> | 管線 | [連結](http://x) `碼`"
URL = "https://example.com/路徑?q=1&r=(2)"


def _add_hyperlink(paragraph, url: str, text: str) -> None:
    r_id = paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), r_id)
    run_el = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = text
    run_el.append(t)
    link.append(run_el)
    paragraph._p.append(link)


def _numbered_by_numpr(d, text: str) -> None:
    """不使用清單樣式、直接以 numPr 編號（LibreOffice 等工具輸出的 DOCX 常見此形式）。"""
    num_id = d.styles["List Number"].element.pPr.numPr.numId.val
    p = d.add_paragraph(text)
    num_pr = p._p.get_or_add_pPr().get_or_add_numPr()
    num_pr.get_or_add_ilvl().val = 0
    num_pr.get_or_add_numId().val = num_id


@pytest.fixture(scope="module")
def rich_docx(tmp_path_factory):
    path = tmp_path_factory.mktemp("md") / "rich.docx"
    d = docx.Document()
    d.add_paragraph("文件標題", style="Title")
    d.add_heading("第一章", level=1)
    d.add_heading("1.1 小節", level=2)
    d.add_heading("深層標題", level=3)
    p = d.add_paragraph("一般 ")
    p.add_run("粗體").bold = True
    p.add_run(" 與 ")
    p.add_run("斜體").italic = True
    p.add_run(" 與 ")
    r = p.add_run("粗斜體")
    r.bold = r.italic = True
    p.add_run("。")
    p = d.add_paragraph()
    p.add_run("第一行").add_break()
    p.add_run("第二行")
    d.add_paragraph(MARKUP)
    d.add_paragraph("1. 不是清單")
    d.add_paragraph("- 也不是清單")
    d.add_paragraph("項目甲", style="List Bullet")
    d.add_paragraph("項目乙", style="List Bullet")
    d.add_paragraph("步驟一", style="List Number")
    d.add_paragraph("步驟二", style="List Number")
    _numbered_by_numpr(d, "編號三")
    p = d.add_paragraph("請見 ")
    _add_hyperlink(p, URL, "範例網站")
    d.add_paragraph("")
    t = d.add_table(rows=3, cols=3)
    for i, row in enumerate([["欄A", "欄B", "欄C"], ["a|b", "1", "2"], ["多行", "", "x"]]):
        for j, v in enumerate(row):
            t.cell(i, j).text = v
    t.cell(2, 1).paragraphs[0].add_run("行1")
    t.cell(2, 1).add_paragraph("行2")
    d.add_picture(io.BytesIO(factory._png_bytes((40, 30), mode="RGB", color=(1, 2, 3))))
    d.add_paragraph(factory.SPECIAL)
    d.save(path)
    return path


def _md_soup(path):
    return BeautifulSoup(markdown.markdown(path.read_text(encoding="utf-8"), extensions=MD_EXTENSIONS),
                         "html.parser")


def _norm(text: str) -> str:
    return " ".join(text.split())


@pytest.fixture(scope="module")
def soup(rich_docx, tmp_path_factory):
    [out] = run(rich_docx, tmp_path_factory.mktemp("md_out"), F.DOCX, F.MD)
    return _md_soup(out)


class TestDocxToMarkdown:
    def test_headings(self, soup):
        assert [h.get_text() for h in soup.find_all("h1")] == ["文件標題", "第一章"]
        assert [h.get_text() for h in soup.find_all("h2")] == ["1.1 小節"]
        assert [h.get_text() for h in soup.find_all("h3")] == ["深層標題"]

    def test_bold_italic(self, soup):
        assert "粗體" in [s.get_text() for s in soup.find_all("strong")]
        assert "斜體" in [e.get_text() for e in soup.find_all("em")]
        both = [e for e in soup.find_all("em") if e.find_parent("strong") or e.find("strong")]
        assert both and both[0].get_text() == "粗斜體"
        assert "一般 粗體 與 斜體 與 粗斜體。" in _norm(soup.get_text())

    def test_line_break(self, soup):
        p = next(p for p in soup.find_all("p") if "第一行" in p.get_text())
        assert p.find("br") is not None and "第二行" in p.get_text()

    def test_markup_like_text_stays_literal(self, soup):
        assert _norm(MARKUP) in _norm(soup.get_text())
        assert "1. 不是清單" in soup.get_text() and "- 也不是清單" in soup.get_text()
        assert soup.find_all(["script", "code"]) == []
        assert [a["href"] for a in soup.find_all("a")] == [URL.replace("(", "%28").replace(")", "%29")]

    def test_lists(self, soup):
        assert [li.get_text().strip() for li in soup.select("ul li")] == ["項目甲", "項目乙"]
        assert [li.get_text().strip() for li in soup.select("ol li")] == ["步驟一", "步驟二", "編號三"]

    def test_hyperlink(self, soup):
        a = soup.find("a")
        assert a.get_text() == "範例網站"

    def test_table(self, soup):
        table = soup.find("table")
        rows = [[c.get_text(" ") for c in tr.find_all(["th", "td"])] for tr in table.find_all("tr")]
        assert rows == [["欄A", "欄B", "欄C"], ["a|b", "1", "2"], ["多行", "行1 行2", "x"]]

    def test_all_paragraph_text_present(self, soup, rich_docx):
        text = _norm(soup.get_text())
        for p in docx.Document(str(rich_docx)).paragraphs:
            if p.text.strip():
                assert _norm(p.text) in text, p.text

    def test_special_characters(self, soup):
        assert factory.SPECIAL in soup.get_text()

    def test_blank_document_refused(self, samples, tmp_path):
        with pytest.raises(ConverterError) as exc:
            run(samples[("docx", "blank")], tmp_path / "out", F.DOCX, F.MD)
        assert exc.value.code == ErrorCode.CONVERSION_FAILED
        assert not (tmp_path / "out").exists()


# ── PPTX → TXT ──

@pytest.fixture(scope="module")
def rich_pptx(tmp_path_factory):
    path = tmp_path_factory.mktemp("ppt") / "rich.pptx"
    prs = pptx.Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "第一張標題"
    body = s1.placeholders[1].text_frame
    body.text = "重點一"
    para = body.add_paragraph()
    para.text = "重點二"
    para.add_line_break()
    para.add_run().text = "重點二之二"
    top = s1.shapes.add_textbox(Inches(1), Inches(0.05), Inches(4), Inches(0.4))  # 位置最上方，最後才加入
    top.text_frame.text = "頁首說明"
    table = s1.shapes.add_table(2, 2, Inches(1), Inches(5.5), Inches(4), Inches(1)).table
    for (r, c), v in {(0, 0): "A1", (0, 1): "B1", (1, 0): "A2", (1, 1): "B2"}.items():
        table.cell(r, c).text = v
    group = s1.shapes.add_group_shape()
    tb = group.shapes.add_textbox(Inches(6), Inches(6.5), Inches(2), Inches(0.5))
    tb.text_frame.text = "群組內文字"
    s1.notes_slide.notes_text_frame.text = "這是備忘稿"
    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = factory.SPECIAL
    s2._element.set("show", "0")
    prs.slides.add_slide(prs.slide_layouts[6])  # 空白投影片
    prs.save(path)
    return path


@pytest.fixture(scope="module")
def text(rich_pptx, tmp_path_factory):
    [out] = run(rich_pptx, tmp_path_factory.mktemp("ppt_out"), F.PPTX, F.TXT)
    return out.read_text(encoding="utf-8")


class TestPptxToText:
    def test_slide_sections(self, text):
        assert "===== 第 1 張投影片 =====" in text
        assert "===== 第 2 張投影片（隱藏投影片） =====" in text
        assert "===== 第 3 張投影片 =====" in text

    def test_reading_order_top_to_bottom(self, text):
        first = text.split("===== 第 2 張")[0]
        order = ["頁首說明", "第一張標題", "重點一", "重點二", "A1\tB1", "A2\tB2", "群組內文字", "[備忘稿]", "這是備忘稿"]
        positions = [first.index(t) for t in order]
        assert positions == sorted(positions), list(zip(order, positions))

    def test_line_break_and_notes(self, text):
        assert "重點二\n重點二之二" in text

    def test_all_shape_text_present(self, text, rich_pptx):
        def walk(shapes):
            for s in shapes:
                if s.shape_type == 6:  # GROUP
                    yield from walk(s.shapes)
                elif s.has_text_frame:
                    yield s.text_frame.text
        for slide in pptx.Presentation(str(rich_pptx)).slides:
            for t in walk(slide.shapes):
                for line in t.replace("\v", "\n").splitlines():
                    assert line in text, line

    def test_special_characters(self, text):
        assert factory.SPECIAL in text

    def test_presentation_without_text_refused(self, samples, tmp_path):
        with pytest.raises(ConverterError) as exc:
            run(samples[("pptx", "blank")], tmp_path / "out", F.PPTX, F.TXT)
        assert exc.value.code == ErrorCode.CONVERSION_FAILED


def test_bold_and_italic_from_character_styles(tmp_path):
    """以字元樣式（Strong / Emphasis）設定的粗斜體也要保留，而不只是直接格式。"""
    src = tmp_path / "styled.docx"
    d = docx.Document()
    p = d.add_paragraph("前文 ")
    p.add_run("樣式粗體", style="Strong")
    p.add_run(" 與 ")
    p.add_run("樣式斜體", style="Emphasis")
    r = p.add_run(" 取消粗體", style="Strong")
    r.bold = False          # 直接格式優先於樣式
    d.save(src)
    md = run(src, tmp_path, F.DOCX, F.MD)[0].read_text(encoding="utf-8")
    soup = BeautifulSoup(markdown.markdown(md), "html.parser")
    assert [s.text for s in soup.find_all("strong")] == ["樣式粗體"]
    assert [e.text for e in soup.find_all("em")] == ["樣式斜體"]
