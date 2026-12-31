"""超大文件的實際轉換（不只測試超過上限會被拒絕）：走 ConversionManager 完整流程，
確認在逾時限制內完成、輸出完整（內容比對無警告）、暫存清空。每項印出耗時供效能參考。
"""
from __future__ import annotations

import time
from pathlib import Path

import docx
import openpyxl
import pytest
from PIL import Image

from pdf_tools import PdfBuilder, page_count, page_texts
from universal_converter.core.conversion_manager import ConversionTask, new_task_id
from universal_converter.gui.app import create_manager
from universal_converter.models.enums import DocFormat as F
from universal_converter.utils.environment import collect_environment

PARAGRAPH = "這是一段用來測試大型文件的中文內容，包含 English words 與數字 12345，每段文字都不同：第 {i} 段。"


@pytest.fixture(scope="module")
def manager(tmp_path_factory):
    root = tmp_path_factory.mktemp("large_manager")
    return create_manager(collect_environment(), root / "converter.log", root / "temp", root / "data")


def _convert(manager, src: Path, target: F, out_dir: Path, max_seconds: float):
    out_dir.mkdir(exist_ok=True)
    v = manager.validate(src)
    assert v.is_usable, v.message
    start = time.monotonic()
    r = manager.run(ConversionTask(new_task_id(), v, target, out_dir))
    elapsed = time.monotonic() - start
    print(f"\n{src.name}（{src.stat().st_size / 1024 / 1024:.1f} MB）→ {target.value}：{elapsed:.1f} 秒")
    assert r.succeeded, f"{r.error_code}: {r.message}"
    # 內容比對（Manager 已執行）若有遺失會出現在警告中
    assert not any("找不到" in w for w in r.warnings), r.warnings
    assert elapsed < max_seconds
    assert not any(manager.temp.root.iterdir())
    return r


@pytest.mark.requires_libreoffice
def test_docx_300_pages_to_pdf(soffice, manager, tmp_path):
    d = docx.Document()
    for i in range(3000):
        if i % 100 == 0:
            d.add_heading(f"第 {i // 100 + 1} 章", level=1)
        d.add_paragraph(PARAGRAPH.format(i=i))
        if i % 300 == 0:
            t = d.add_table(rows=5, cols=4)
            for r in range(5):
                for c in range(4):
                    t.cell(r, c).text = f"表{i}-{r}-{c}"
    src = tmp_path / "大型文件.docx"
    d.save(src)
    r = _convert(manager, src, F.PDF, tmp_path / "out", max_seconds=180)
    texts = page_texts(r.output_path)
    assert len(texts) >= 100
    tail = "".join(texts[-3:])
    assert "第2999段" in "".join(tail.split())      # PDF 擷取的文字空白與原文不同，比對前移除空白


def test_pdf_150_pages_to_png(manager, tmp_path):
    src = tmp_path / "大型.pdf"
    doc = PdfBuilder()
    for i in range(150):
        doc.new_page().text(72, 72, f"Page {i + 1} large PDF test", size=18)
        doc.rect((72, 100, 300, 300), stroke=(0, 0, 1), fill=(0.9, 0.9, 1))
    doc.save(src)
    r = _convert(manager, src, F.PNG, tmp_path / "out", max_seconds=300)
    assert len(r.outputs) == 150 and r.output_path.is_dir()
    assert r.outputs[-1].name == "大型_p150.png"


def test_pdf_150_pages_to_docx(manager, tmp_path):
    src = tmp_path / "大型文字.pdf"
    doc = PdfBuilder()
    for i in range(150):
        page = doc.new_page()
        for j in range(30):
            page.text(72, 60 + j * 24, f"Page {i + 1} line {j + 1}: lorem ipsum dolor sit amet {i * 30 + j}")
    doc.save(src)
    r = _convert(manager, src, F.DOCX, tmp_path / "out", max_seconds=180)
    text = "\n".join(p.text for p in docx.Document(str(r.output_path)).paragraphs)
    assert "Page 150 line 30" in text


def test_csv_50000_rows_to_xlsx(manager, tmp_path):
    src = tmp_path / "大型.csv"
    lines = ["編號,名稱,數量,單價,備註,日期,代碼,說明"]
    lines += [f"{i},商品{i},{i % 97},{i * 1.25:.2f},\"含逗號, 第 {i} 列\",2024-01-{i % 28 + 1:02d},{i:08d},說明文字{i}"
              for i in range(50000)]
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")
    r = _convert(manager, src, F.XLSX, tmp_path / "out", max_seconds=180)
    with r.output_path.open("rb") as fh:
        ws = openpyxl.load_workbook(fh, read_only=True).active
        assert ws.max_row == 50001
        last = list(ws.iter_rows(min_row=50001, max_row=50001, values_only=True))[0]
    assert last[0] == 49999 and last[4] == "含逗號, 第 49999 列" and last[6] == "00049999"


@pytest.mark.requires_libreoffice
def test_xlsx_20000_rows_to_csv(soffice, manager, tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["編號", "名稱", "金額", "小計"])
    for i in range(1, 20001):
        ws.append([i, f"項目{i}", i * 2.5, f"=C{i + 1}*2"])
    src = tmp_path / "大型.xlsx"
    wb.save(src)
    r = _convert(manager, src, F.CSV, tmp_path / "out", max_seconds=180)
    rows = r.output_path.read_bytes().decode("utf-8-sig").splitlines()
    assert len(rows) == 20001 and rows[-1] == "20000,項目20000,50000,100000"


def test_large_image_to_jpg_and_webp(manager, tmp_path):
    img = Image.radial_gradient("L").resize((6000, 4000)).convert("RGB")
    src = tmp_path / "大圖.png"
    img.save(src, compress_level=1)
    for target in (F.JPG, F.WEBP):
        r = _convert(manager, src, target, tmp_path / f"out_{target.value}", max_seconds=180)
        with Image.open(r.output_path) as out:
            assert out.size == (6000, 4000)


@pytest.mark.requires_libreoffice
def test_large_text_to_pdf(soffice, manager, tmp_path):
    src = tmp_path / "大型.txt"
    src.write_text("\n".join(PARAGRAPH.format(i=i) for i in range(10000)) + "\n", encoding="utf-8")
    r = _convert(manager, src, F.PDF, tmp_path / "out", max_seconds=180)
    assert page_count(r.output_path) >= 100

