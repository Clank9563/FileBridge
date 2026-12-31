"""GUI 端對端：真實環境（含隨附的 LibreOffice）的主視窗，12 種格式一次批次轉為 PDF。

同時量測主執行緒事件迴圈的最長停頓，作為「轉換時 GUI 不會凍結」的實測依據。
"""
from __future__ import annotations

import hashlib
import shutil
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QTimer

from pdf_tools import page_count
from universal_converter.gui.app import create_manager
from universal_converter.gui.main_window import MainWindow
from universal_converter.models.enums import DocFormat as F, TaskStatus
from universal_converter.utils.environment import collect_environment

pytestmark = pytest.mark.requires_libreoffice

#: 主執行緒停頓上限（秒）；轉換全部在背景執行緒與 LibreOffice 子程序進行
MAX_UI_STALL = 0.5


@pytest.fixture
def full_window(qtbot, soffice, tmp_path):
    w = MainWindow(create_manager(collect_environment(), tmp_path / "converter.log", tmp_path / "temp",
                                  tmp_path / "data"))
    qtbot.addWidget(w)
    w.show()
    w.notes, w.opened = [], []
    w.notify = lambda title, text, warning=False: w.notes.append((title, text, warning))
    w.open_path = lambda p: w.opened.append(p)
    yield w
    if w.worker is not None:
        w.worker.cancel()
        w.worker.wait()


class StallMeter:
    """每 20 毫秒觸發一次的計時器；記錄兩次觸發之間的最長間隔（主執行緒被佔用的時間）。"""

    def __init__(self):
        self.max_gap = 0.0
        self._last = time.monotonic()
        self.timer = QTimer()
        self.timer.setInterval(20)
        self.timer.timeout.connect(self._tick)

    def _tick(self):
        now = time.monotonic()
        self.max_gap = max(self.max_gap, now - self._last)
        self._last = now

    def start(self):
        self._last = time.monotonic()
        self.timer.start()

    def stop(self):
        self.timer.stop()


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _sources(samples, lo_samples, d: Path) -> list[Path]:
    d.mkdir()
    picks = {f: samples[(f.value, "rich")] for f in
             (F.DOCX, F.XLSX, F.PPTX, F.MD, F.HTML, F.TXT, F.CSV, F.PNG, F.JPG, F.WEBP)}
    picks[F.DOC], picks[F.PPT] = lo_samples["doc_rich"], lo_samples["ppt_rich"]
    return [Path(shutil.copy2(p, d / f"{f.value}_來源.{f.value}")) for f, p in picks.items()]


def test_mixed_batch_to_pdf_without_freezing(qtbot, full_window, samples, lo_samples, tmp_path):
    w = full_window
    files = _sources(samples, lo_samples, tmp_path / "src")
    hashes = {p: _sha(p) for p in files}
    out = tmp_path / "out"
    out.mkdir()
    meter = StallMeter()
    meter.start()

    w.add_files(files)                          # 驗證（含 DOC / PPT 交給 LibreOffice）在背景執行
    qtbot.waitUntil(lambda: not w._jobs and all(e.validation for e in w.entries.values()), timeout=120000)
    selectable = {f for f, t in w.format_tiles.items() if t.selectable}
    assert selectable == {F.PDF}              # 12 種格式唯一的共同格式；其餘格式顯示但不可選
    w.go_to(1)
    w.select_target(F.PDF)
    w.custom_dir_radio.setChecked(True)
    w.out_dir_edit.setText(str(out))
    assert w.start_btn.isEnabled(), w.start_block_reason()

    assert "按下「開始轉換」即表示已了解以上限制" in w.format_detail.text()   # 有轉換限制：開始前顯示說明
    w.start_conversion()
    qtbot.waitUntil(lambda: w.worker is None, timeout=600000)
    meter.stop()

    assert len(w.results) == 12
    failed = {r.source_path.name: r.message for r in w.results.values() if not r.succeeded}
    assert not failed, failed
    for r in w.results.values():
        assert page_count(r.output_path) >= 1
    assert len(list(out.glob("*.pdf"))) == 12
    assert all(_sha(p) == h for p, h in hashes.items())       # 來源不變
    assert sorted(p.name for p in (tmp_path / "src").iterdir()) == sorted(p.name for p in files)
    assert "總任務數 12" in w.summary_label.text() and "成功 12" in w.summary_label.text()
    assert w.notes == []
    assert len(w.manager.history.read()) == 12
    print(f"\n主執行緒最長停頓：{meter.max_gap * 1000:.0f} 毫秒")
    assert meter.max_gap < MAX_UI_STALL, f"主執行緒停頓 {meter.max_gap:.2f} 秒"


def test_cancel_during_libreoffice_conversion_from_gui(qtbot, full_window, samples, tmp_path):
    """LibreOffice 轉換進行中按下「取消任務」：數秒內停止，未完成的文件不留下輸出。"""
    w = full_window
    src = tmp_path / "src"
    src.mkdir()
    files = [Path(shutil.copy2(samples[("pptx", "rich")], src / f"簡報{i}.pptx")) for i in range(3)]
    out = tmp_path / "out"
    out.mkdir()
    w.add_files(files)
    qtbot.waitUntil(lambda: not w._jobs and all(e.validation for e in w.entries.values()), timeout=60000)
    w.go_to(1)
    w.select_target(F.PDF)
    w.custom_dir_radio.setChecked(True)
    w.out_dir_edit.setText(str(out))
    w.start_conversion()
    qtbot.waitUntil(lambda: w.worker is not None and w.worker.isRunning(), timeout=10000)
    qtbot.wait(800)                             # 第一個文件的 LibreOffice 轉換進行中
    clicked = time.monotonic()
    w.cancel_btn.click()
    assert not w.cancel_btn.isEnabled()
    qtbot.waitUntil(lambda: w.worker is None, timeout=30000)
    assert time.monotonic() - clicked < 5
    statuses = [w.results[i].status for i in range(3)]
    assert statuses[1:] == [TaskStatus.CANCELLED, TaskStatus.CANCELLED]
    assert statuses[0] in (TaskStatus.CANCELLED, TaskStatus.COMPLETED_WITH_WARNING)
    done = [w.results[i].output_path.name for i in range(3) if w.results[i].succeeded]
    assert sorted(p.name for p in out.iterdir()) == sorted(done)      # 沒有不完整的輸出
    assert not any(w.manager.temp.root.iterdir())
    assert w.notes and "取消" in w.notes[-1][1]
