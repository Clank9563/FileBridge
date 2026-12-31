"""打包後自我測試：確認各函式庫的原生元件在 exe 中能實際運作，而非只能 import。

每項都實際寫出並重新讀取檔案；任何一項失敗即回傳非零。
"""
from __future__ import annotations

import os
import tempfile
import traceback
from pathlib import Path
from typing import Callable


def _pdf(d: Path) -> str:
    from universal_converter.engines import pdf_engine
    p = d / "t.pdf"
    with pdf_engine.new_document() as doc:
        pdf_engine.add_text_page(doc, "selftest 123")
        doc.save(str(p))
    with pdf_engine.open_document(p) as doc:
        assert "selftest 123" in pdf_engine.page_text(doc[0])
        assert pdf_engine.render(doc[0], 0.5).width > 0
    from pypdf import PdfReader
    assert len(PdfReader(p).pages) == 1
    assert pdf_engine.structure_check(p) == (False, [])
    return pdf_engine.library_version()


def _images(d: Path) -> str:
    from PIL import Image
    img = Image.new("RGBA", (8, 8), (255, 0, 0, 128))
    for ext in ("png", "webp"):
        img.save(d / f"t.{ext}")
    img.convert("RGB").save(d / "t.jpg")
    for ext in ("png", "webp", "jpg"):
        with Image.open(d / f"t.{ext}") as im:
            im.load()
            assert im.size == (8, 8)
    return "png/jpg/webp"


def _office(d: Path) -> str:
    import docx
    import openpyxl
    import pptx
    doc = docx.Document()
    doc.add_paragraph("中文段落")
    doc.save(d / "t.docx")
    assert docx.Document(d / "t.docx").paragraphs[0].text == "中文段落"
    wb = openpyxl.Workbook()
    wb.active["A1"] = "=1+1"
    wb.save(d / "t.xlsx")
    assert openpyxl.load_workbook(d / "t.xlsx").active["A1"].value == "=1+1"
    prs = pptx.Presentation()
    prs.slides.add_slide(prs.slide_layouts[0]).shapes.title.text = "標題"
    prs.save(d / "t.pptx")
    assert len(pptx.Presentation(d / "t.pptx").slides) == 1
    return "docx/xlsx/pptx"


def _text(d: Path) -> str:
    import markdown
    from bs4 import BeautifulSoup
    html = markdown.markdown("# 標題\n\n| a | b |\n|---|---|\n| 1 | 2 |", extensions=["tables"])
    soup = BeautifulSoup(html, "html.parser")
    assert soup.find("h1").text == "標題" and soup.find("table")
    return "markdown/bs4"


def _qt(d: Path) -> str:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QLabel
    app = QApplication.instance() or QApplication([])
    label = QLabel("selftest")
    label.show()
    app.processEvents()
    assert label.isVisible()
    label.close()
    from PySide6 import __version__
    return f"PySide6 {__version__}"


def _libreoffice(d: Path) -> str:
    """隨附 LibreOffice 是發佈內容的一部分，找不到即視為打包失敗。"""
    import docx

    from universal_converter.engines import pdf_engine
    from universal_converter.engines.libreoffice_engine import LibreOfficeEngine
    from universal_converter.models.enums import DocFormat, ValidationStatus
    from universal_converter.utils.environment import check_libreoffice
    from universal_converter.validators.input_validator import InputValidator
    status = check_libreoffice()
    assert status.available, status.error
    src = d / "lo.docx"
    doc = docx.Document()
    doc.add_paragraph("LibreOffice 自我測試")
    doc.save(src)
    engine = LibreOfficeEngine(Path(status.path), pool_size=1, work_root=d)
    try:
        pdf_path = engine.convert(src, "pdf", "pdf", 180)
        with pdf_engine.open_document(pdf_path) as pdf:
            assert "LibreOffice 自我測試" in pdf_engine.page_text(pdf[0])
        engine.discard(pdf_path)
        # DOC 驗證會用到 olefile 與 LibreOffice 實際開啟
        tmp_doc = engine.convert(src, "doc:MS Word 97", "doc", 180)
        doc_path = d / "lo.doc"
        doc_path.write_bytes(tmp_doc.read_bytes())
        engine.discard(tmp_doc)
        r = InputValidator(libreoffice=engine).validate(doc_path)
        assert r.status == ValidationStatus.VALID and r.detected_format == DocFormat.DOC, r.message
    finally:
        engine.close()
    return f"LibreOffice {status.version} @ {status.path}"


def _converters(d: Path) -> str:
    """以已註冊的轉換器實際執行代表性轉換，並確認每個已驗證組合都在此環境開放。"""
    from PIL import Image

    from universal_converter.converters import build_registry
    from universal_converter.engines import pdf_engine
    from universal_converter.core.conversion_matrix import VERIFIED
    from universal_converter.models.enums import DocFormat as F
    from universal_converter.utils.environment import collect_environment

    reg = build_registry(collect_environment())
    closed = [f"{s.value}->{t.value}" for s, t in VERIFIED if not reg.get_capability(s, t).selectable]
    assert not closed, f"已驗證但未開放：{closed}"

    pdf = d / "conv.pdf"
    with pdf_engine.new_document() as doc:
        for i in range(2):
            pdf_engine.add_text_page(doc, f"Selftest page {i + 1}")
        doc.save(str(pdf))
    png = d / "conv.png"
    Image.new("RGBA", (40, 30), (0, 128, 255, 200)).save(png)
    import docx
    import openpyxl
    word = d / "conv.docx"
    w = docx.Document()
    w.add_heading("自我測試", level=1)
    w.add_paragraph("項目", style="List Bullet")
    w.save(word)
    xlsx = d / "conv.xlsx"
    wb = openpyxl.Workbook()
    wb.active.append(["名稱", "數值"])
    wb.active.append(["甲", "=1+2"])
    wb.create_sheet("第二頁")["A1"] = "x"
    wb.save(xlsx)

    md = d / "conv.md"
    md.write_text("# 標題\n\n- 項目\n\n| a | b |\n|---|---|\n| 1 | 2 |\n", encoding="utf-8")
    csv_path = d / "conv.csv"
    csv_path.write_text("代碼,公式\n00123,=1+2\n", encoding="utf-8")
    html = d / "conv.html"
    html.write_text("<h1>網頁</h1><p>內容</p><img src='http://127.0.0.1:9/x.png'>", encoding="utf-8")
    txt = d / "conv.txt"
    txt.write_text("第一行\n    縮排\n", encoding="utf-8")

    cases = [(pdf, F.PDF, F.PNG, 2), (pdf, F.PDF, F.DOCX, 1),
             (png, F.PNG, F.JPG, 1), (png, F.PNG, F.PDF, 1),
             (word, F.DOCX, F.MD, 1), (word, F.DOCX, F.PDF, 1), (xlsx, F.XLSX, F.CSV, 2),
             (md, F.MD, F.HTML, 1), (csv_path, F.CSV, F.XLSX, 1), (html, F.HTML, F.PDF, 1), (txt, F.TXT, F.DOCX, 1)]
    for src, s, t, count in cases:
        conv = reg.find_converter(s, t)
        conv.validate_input(src, s)
        outputs = conv.convert(src, d / "out" / f"{src.stem}_{s.value}.{t.value}", s, t)
        conv.validate_output(outputs, t)
        assert len(outputs) == count, (s, t, outputs)
        quality = conv.check_integrity(src, s, outputs, t)
        assert not quality, (s, t, quality)    # 內容比對：代表性樣本應完整轉出
    csv_text = (d / "out" / "conv_xlsx" / "conv_xlsx_Sheet.csv").read_bytes().decode("utf-8-sig")
    assert "甲,3" in csv_text, "XLSX → CSV 公式應輸出計算結果"
    with (d / "out" / "conv_csv.xlsx").open("rb") as fh:
        ws = openpyxl.load_workbook(fh).active
    assert ws["A2"].value == "00123" and ws["B2"].value == "=1+2" and ws["B2"].data_type == "s"
    return f"{len(VERIFIED)} 組已驗證轉換皆開放；代表性轉換 {len(cases)} 項通過"


def _gui(d: Path) -> str:
    """經由主視窗走完整流程：加入文件 → 背景驗證 → 選格式 → 開始轉換 → 結果；另以 Manager 轉一份 Office 文件。"""
    import time

    import docx
    from PIL import Image
    from PySide6.QtWidgets import QApplication

    from universal_converter.core.conversion_manager import ConversionTask, new_task_id
    from universal_converter.gui.app import create_manager
    from universal_converter.gui.main_window import MainWindow
    from universal_converter.models.enums import DocFormat as F, TaskStatus
    from universal_converter.utils.environment import collect_environment

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    manager = create_manager(collect_environment(), None, d / "gui_temp", d / "gui_data")
    src_dir = d / "gui"
    src_dir.mkdir()
    png = src_dir / "gui.png"
    Image.new("RGB", (32, 24), (200, 50, 50)).save(png)

    def wait(cond, timeout=180):
        end = time.monotonic() + timeout
        while not cond():
            assert time.monotonic() < end, "GUI 等待逾時"
            app.processEvents()
            time.sleep(0.02)

    w = MainWindow(manager)
    w.add_files([png])
    wait(lambda: all(e.validation for e in w.entries.values()))
    w.select_target(F.WEBP)
    assert w.start_btn.isEnabled(), w.start_block_reason()
    w.start_conversion()
    wait(lambda: w.worker is None)
    result = w.results[0]
    assert result.status == TaskStatus.COMPLETED, result.message
    assert (src_dir / "gui.webp").is_file()
    w.close()

    word = src_dir / "gui.docx"
    doc = docx.Document()
    doc.add_paragraph("GUI 自我測試")
    doc.save(word)
    r = manager.run(ConversionTask(new_task_id(), manager.validate(word), F.PDF, src_dir))
    assert r.succeeded, r.message
    history = manager.history.read()
    assert [e["status"] for e in history] == ["COMPLETED", r.status.value], history
    return "主視窗轉換 PNG→WEBP、Manager 轉換 DOCX→PDF、轉換紀錄通過"


CHECKS: list[tuple[str, Callable[[Path], str]]] = [
    ("PDF", _pdf), ("Images", _images), ("Office", _office), ("Text", _text), ("Qt", _qt),
    ("Converters", _converters), ("LibreOffice", _libreoffice), ("GUI", _gui),
]


def run_selftest() -> int:
    failures = 0
    with tempfile.TemporaryDirectory(prefix="udc_selftest_") as tmp:
        for name, check in CHECKS:
            try:
                print(f"[OK]   {name}: {check(Path(tmp))}")
            except Exception:
                failures += 1
                print(f"[FAIL] {name}\n{traceback.format_exc()}")
    print("SELFTEST PASSED" if failures == 0 else f"SELFTEST FAILED ({failures})")
    return 0 if failures == 0 else 1
