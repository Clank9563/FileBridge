"""主視窗 GUI 測試：三個步驟的切換、文件新增/移除、格式動態更新、禁用原因、轉換限制說明、開始按鈕狀態、
批次轉換、失敗提示。

轉換一律經由真實的 ConversionManager 與轉換器執行；只把會阻塞的對話框（notify / open_path）
換成記錄呼叫的函式。
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from universal_converter.core.conversion_manager import ConversionTask, TaskResult, new_task_id
from universal_converter.core.conversion_registry import MSG_BATCH_INCOMPATIBLE, MSG_NO_FILES
from universal_converter.gui.app import create_manager
from universal_converter.gui.main_window import STEP_ADD, STEP_FORMAT, STEP_RESULT, MainWindow
from universal_converter.gui.widgets.drop_zone import DROP_TEXT
from universal_converter.gui.workers.jobs import ConversionWorker
from universal_converter.models.enums import DocFormat as F, TaskStatus, ValidationStatus
from universal_converter.utils.environment import collect_environment


@pytest.fixture(scope="module")
def env_no_lo():
    # 不含 LibreOffice：同時驗證「必要引擎不存在」時格式會被禁用並顯示原因
    return collect_environment(include_libreoffice=False)


@pytest.fixture
def window(qtbot, env_no_lo, tmp_path):
    w = MainWindow(create_manager(env_no_lo, tmp_path / "converter.log", tmp_path / "temp", tmp_path / "data"))
    qtbot.addWidget(w)
    w.show()
    w.notes, w.opened, w.urls = [], [], []
    w.notify = lambda title, text, warning=False: w.notes.append((title, text, warning))
    w.open_path = lambda p: w.opened.append(p)
    w.open_url = lambda u: w.urls.append(u)
    yield w
    if w.worker is not None:
        w.worker.wait()


def _copy(src: Path, d: Path, name: str | None = None) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    return Path(shutil.copy2(src, d / (name or src.name)))


def wait_validated(qtbot, w):
    qtbot.waitUntil(lambda: not w._jobs and all(e.validation for e in w.entries.values()), timeout=30000)


def wait_done(qtbot, w):
    qtbot.waitUntil(lambda: w.worker is None, timeout=60000)


def add(qtbot, w, *paths):
    w.add_files(list(paths))
    wait_validated(qtbot, w)


def rows(w) -> list:
    return list(w.file_rows.values())


def selectable(w) -> set[F]:
    return {f for f, t in w.format_tiles.items() if t.selectable}


# ── 初始狀態 ──
def test_initial_state(window):
    w = window
    assert w.current_step == STEP_ADD and w.drop_zone.text() == DROP_TEXT
    assert not w.next_btn.isEnabled() and w.add_block_reason() == MSG_NO_FILES
    assert not w.start_btn.isEnabled() and w.start_block_reason() == MSG_NO_FILES
    assert not w.clear_btn.isEnabled() and not w.cancel_btn.isVisible()
    assert w.format_tiles == {} and w.batch_message.text() == MSG_NO_FILES
    assert w.same_dir_radio.isChecked()
    w.go_to(STEP_FORMAT)                       # 沒有文件不能進到第 2 步
    assert w.current_step == STEP_ADD


def test_feedback_button_opens_prefilled_issue(qtbot, window):
    w = window
    assert w.feedback_btn.text() == "💬 意見回饋" and w.feedback_btn.isVisible()
    qtbot.mouseClick(w.feedback_btn, Qt.MouseButton.LeftButton)
    assert len(w.urls) == 1
    assert w.urls[0].startswith("https://github.com/Clank9563/FileBridge/issues/new?title=")


# ── 文件新增 / 移除 ──
def test_added_files_show_unchecked_then_validated(qtbot, window, samples):
    w = window
    w.add_files([samples[("docx", "normal")], samples[("png", "normal")]])
    assert rows(w)[0].status_label.text() == "檢查中…"   # 驗證在背景執行，結果尚未送回
    assert w.add_block_reason() == "文件檢查中，請稍候。" and not w.next_btn.isEnabled()
    wait_validated(qtbot, w)
    assert w.current_step == STEP_ADD          # 一次加入多個文件，不自動跳到下一步
    assert [r.name_label.text() for r in rows(w)] == ["normal.docx", "normal.png"]
    for r in rows(w):
        assert r.status_label.text() == "檢查通過" and r.status_label.property("tone") == "ok"
        assert "可轉為" in r.detail_label.text()
        assert r.remove_btn.isEnabled()


def test_single_file_goes_straight_to_format_step(qtbot, window, samples):
    w = window
    add(qtbot, w, samples[("png", "normal")])
    assert w.current_step == STEP_FORMAT and w.step_bar.current == STEP_FORMAT
    w.go_to(STEP_ADD)                          # 回到第 1 步後，不會再被自動帶走
    w.refresh()
    assert w.current_step == STEP_ADD


def test_invalid_single_file_stays_on_add_step(qtbot, window, samples):
    w = window
    add(qtbot, w, samples[("docx", "corrupted")])
    assert w.current_step == STEP_ADD and not w.next_btn.isEnabled()


def test_duplicates_and_folders_are_not_added(qtbot, window, samples, tmp_path):
    w = window
    add(qtbot, w, samples[("png", "normal")], samples[("png", "normal")], tmp_path)
    assert len(w.entries) == 1
    add(qtbot, w, samples[("png", "normal")])
    assert len(w.entries) == 1
    assert "已在清單中" in w.statusBar().currentMessage()


def test_invalid_and_unsupported_files_block_next_step(qtbot, window, samples, tmp_path):
    w = window
    odd = tmp_path / "data.xyz"
    odd.write_bytes(b"hello")
    add(qtbot, w, samples[("png", "normal")], samples[("docx", "corrupted")], odd)
    assert [r.status_label.text() for r in rows(w)] == ["檢查通過", "文件無效", "不支援"]
    assert rows(w)[1].status_label.property("tone") == "err" and rows(w)[1].property("bad")
    assert rows(w)[1].detail_label.text().split("・", 1)[1].startswith("無法轉換：")
    assert "無效或不支援" in w.add_block_reason() and not w.next_btn.isEnabled()
    assert "無效或不支援" in w.add_page.info_label.text()
    w.go_to(STEP_FORMAT)
    assert w.current_step == STEP_ADD
    # 移除兩個紅色項目後即可進到下一步
    for _ in range(2):
        qtbot.mouseClick(rows(w)[1].remove_btn, Qt.MouseButton.LeftButton)
    assert len(w.entries) == 1 and w.next_btn.isEnabled()
    qtbot.mouseClick(w.next_btn, Qt.MouseButton.LeftButton)
    assert w.current_step == STEP_FORMAT and "選擇" in w.start_block_reason()


def test_clear_list(qtbot, window, samples):
    w = window
    add(qtbot, w, samples[("png", "normal")], samples[("jpg", "normal")])
    qtbot.mouseClick(w.clear_btn, Qt.MouseButton.LeftButton)
    assert not w.entries and not w.file_rows and w.format_tiles == {}


# ── 輸出格式動態更新與禁用原因 ──
def test_formats_follow_sources_and_show_disable_reasons(qtbot, window, samples):
    w = window
    add(qtbot, w, samples[("docx", "normal")])
    expected = set(w.registry.batch_options([F.DOCX]).selectable_targets)
    assert selectable(w) == expected and F.MD in expected
    # 可選的格式排在前面
    order = [t.selectable for t in w.format_tiles.values()]
    assert order == sorted(order, reverse=True)
    # 沒有 LibreOffice：DOCX → PDF 必須禁用，卡片上直接寫出原因
    pdf = w.format_tiles[F.PDF]
    assert not pdf.selectable and pdf.property("state") == "dis"
    assert "LibreOffice" in pdf.toolTip() and pdf.desc_label.text()
    w.show_format_detail(F.PDF)
    assert "LibreOffice" in w.format_detail.text()
    # 未經驗證的組合（DOCX → PNG）也禁用
    assert not w.format_tiles[F.PNG].selectable
    # 只能作為來源的格式（DOC、PPT）與來源本身不顯示
    assert not {F.DOC, F.PPT, F.DOCX} & set(w.format_tiles)


def test_disabled_format_cannot_be_selected(qtbot, window, samples):
    w = window
    add(qtbot, w, samples[("docx", "normal")])
    qtbot.mouseClick(w.format_tiles[F.PDF], Qt.MouseButton.LeftButton)
    assert w.target is None
    w.select_target(F.PDF)                     # 即使以程式強制選取，也不會成為目標格式
    assert w.target is None and not w.start_btn.isEnabled()


def test_incompatible_batch_message(qtbot, window, samples):
    w = window
    add(qtbot, w, samples[("docx", "normal")], samples[("png", "normal")])
    assert w.add_block_reason() == MSG_BATCH_INCOMPATIBLE and not w.next_btn.isEnabled()
    assert w.add_page.info_label.text() == MSG_BATCH_INCOMPATIBLE
    assert w.batch_message.text() == MSG_BATCH_INCOMPATIBLE
    assert w.start_block_reason() == MSG_BATCH_INCOMPATIBLE
    assert not selectable(w)


def test_target_cleared_when_no_longer_common(qtbot, window, samples):
    w = window
    add(qtbot, w, samples[("png", "normal")])
    w.select_target(F.WEBP)
    assert w.target == F.WEBP and w.format_tiles[F.WEBP].selected
    w.go_to(STEP_ADD)
    add(qtbot, w, samples[("docx", "normal")])
    assert w.target is None


# ── 開始按鈕狀態 ──
def test_start_button_states(qtbot, window, samples, tmp_path):
    w = window
    add(qtbot, w, samples[("png", "normal")])
    assert not w.start_btn.isEnabled()
    w.select_target(F.WEBP)
    assert w.start_btn.isEnabled() and w.start_hint.text() == ""
    assert w.format_page.summary.text() == "1 個文件 → WEBP"
    assert not w.format_page.dir_row.isVisible()
    w.custom_dir_radio.setChecked(True)
    assert w.format_page.dir_row.isVisible()
    assert w.start_block_reason() == "請選擇輸出資料夾。" and not w.start_btn.isEnabled()
    assert w.start_hint.isVisible() and w.start_hint.text() == "請選擇輸出資料夾。"
    w.out_dir_edit.setText(str(tmp_path / "missing"))
    assert "不存在" in w.start_block_reason()
    w.out_dir_edit.setText(str(tmp_path))
    assert w.start_btn.isEnabled()


# ── 有轉換限制的格式：不跳確認視窗，限制說明顯示在「開始轉換」上方（使用者決定） ──
def test_limited_conversion_shows_limits_before_start(qtbot, window, samples, tmp_path):
    w = window
    src = _copy(samples[("png", "normal")], tmp_path / "src")
    add(qtbot, w, src)
    assert w.format_tiles[F.JPG].pill.text() == "有轉換限制"
    w.select_target(F.JPG)
    cap = w.registry.get_capability(F.PNG, F.JPG)
    assert cap.requires_confirmation and cap.warnings
    assert "前請留意" in w.format_page.detail_title.text()
    assert all(x in w.format_detail.text() for x in cap.warnings)
    assert "按下「開始轉換」即表示已了解以上限制" in w.format_detail.text()
    assert w.format_detail.isVisible() and w.start_btn.isEnabled()
    w.start_conversion()
    wait_done(qtbot, w)
    assert w.results[0].status == TaskStatus.COMPLETED_WITH_WARNING
    assert (src.parent / "normal.jpg").is_file()
    # 成功一律綠色；注意事項列在卡片內
    c = w.result_cards[0]
    assert c.status_label.text() == "成功" and c.status_label.property("tone") == "ok"
    assert "• " in c.detail_label.text()


def test_fully_verified_format_detail(qtbot, window, samples, tmp_path):
    w = window
    add(qtbot, w, _copy(samples[("png", "normal")], tmp_path / "src"))
    w.select_target(F.WEBP)
    assert w.format_tiles[F.WEBP].pill.text() == "可用"
    assert "已通過實際文件測試" in w.format_detail.text()
    w.start_conversion()
    wait_done(qtbot, w)
    assert w.results[0].status == TaskStatus.COMPLETED


# ── 批次轉換與結果畫面 ──
def test_batch_conversion_results(qtbot, window, samples, tmp_path):
    w = window
    src = tmp_path / "src"
    files = [_copy(samples[("png", "normal")], src), _copy(samples[("png", "rich")], src),
             _copy(samples[("jpg", "normal")], src)]
    out = tmp_path / "out"
    out.mkdir()
    add(qtbot, w, *files)
    w.go_to(STEP_FORMAT)
    w.select_target(F.WEBP)
    w.custom_dir_radio.setChecked(True)
    w.out_dir_edit.setText(str(out))
    w.open_after_check.setChecked(True)
    w.start_conversion()
    # 執行中：在第 3 步、不可重複提交、不可改清單、不能切換步驟
    assert w.current_step == STEP_RESULT and w.step_bar.current == STEP_RESULT
    assert w.is_running and not w.start_btn.isEnabled()
    assert w.cancel_btn.isVisible() and w.cancel_btn.isEnabled()
    assert not w.result_page.again_btn.isVisible() and not w.result_page.new_batch_btn.isVisible()
    assert not w.clear_btn.isEnabled() and not rows(w)[0].remove_btn.isEnabled()
    w.go_to(STEP_ADD)
    assert w.current_step == STEP_RESULT
    wait_done(qtbot, w)
    assert sorted(p.name for p in out.iterdir()) == ["normal (2).webp", "normal.webp", "rich.webp"]
    assert len(w.result_cards) == 3
    for c in w.result_cards:
        assert c.status_label.text() == "成功" and c.status_label.property("tone") == "ok"
        assert "驗證通過" in c.meta_label.text() and "秒" in c.meta_label.text()
        assert [b.text() for b in c.buttons] == ["開啟文件", "開啟資料夾"]
        assert "→" in c.title_label.text()
    assert not w.cancel_btn.isVisible() and w.result_page.new_batch_btn.isVisible()
    assert w.progress.value() == 3 and w.progress.maximum() == 3
    assert "總任務數 3" in w.summary_label.text() and "成功 3" in w.summary_label.text()
    assert "失敗 0" in w.summary_label.text()
    stats = w.result_page.stats
    assert (stats["total"].text(), stats["ok"].text(), stats["failed"].text()) == ("3", "3", "0")
    assert w.result_page.title.text() == "轉換完成"
    assert w.opened == [out]                      # 完成後開啟輸出資料夾
    qtbot.mouseClick(w.result_cards[0].buttons[0], Qt.MouseButton.LeftButton)
    assert w.opened[-1] == w.results[0].output_path
    assert w.notes == []                          # 全部成功不跳出視窗
    assert all(f.is_file() for f in files)        # 來源保留


def test_again_and_new_batch_buttons(qtbot, window, samples, tmp_path):
    w = window
    add(qtbot, w, _copy(samples[("png", "normal")], tmp_path / "src"))
    w.select_target(F.WEBP)
    w.start_conversion()
    wait_done(qtbot, w)
    qtbot.mouseClick(w.result_page.again_btn, Qt.MouseButton.LeftButton)   # 換個格式再轉一次：保留文件
    assert w.current_step == STEP_FORMAT and len(w.entries) == 1
    w.select_target(F.JPG)
    w.start_conversion()
    wait_done(qtbot, w)
    qtbot.mouseClick(w.result_page.new_batch_btn, Qt.MouseButton.LeftButton)   # 轉換新的一批：清空
    assert w.current_step == STEP_ADD and not w.entries and w.target is None


def test_failure_is_reported_without_stopping_batch(qtbot, window, samples, tmp_path):
    w = window
    src = tmp_path / "src"
    blank = _copy(samples[("pdf", "blank")], src, "blank.pdf")   # 沒有文字，PDF → TXT 會拒絕
    good = _copy(samples[("pdf", "normal")], src, "good.pdf")
    add(qtbot, w, blank, good)
    w.go_to(STEP_FORMAT)
    w.select_target(F.TXT)
    w.start_conversion()
    wait_done(qtbot, w)
    assert w.results[0].status == TaskStatus.FAILED
    assert w.results[1].succeeded and (src / "good.txt").is_file()
    assert not (src / "blank.txt").exists()
    c = w.result_cards[0]
    assert c.status_label.text() == "失敗" and c.status_label.property("tone") == "err"
    assert c.property("tone") == "err" and "沒有產生任何輸出檔" in c.meta_label.text()
    detail = c.detail_label.text()
    assert "原因：" in detail and "建議：" in detail and f"任務識別碼：{w.results[0].task_id}" in detail
    assert "詳細紀錄：" in detail and "Traceback" not in detail
    assert [b.text() for b in c.buttons] == ["查看詳細紀錄", "回報問題"]
    qtbot.mouseClick(c.buttons[1], Qt.MouseButton.LeftButton)
    from urllib.parse import unquote
    url = unquote(w.urls[-1])
    assert "[轉換失敗] PDF → TXT" in url and w.results[0].task_id in url
    assert "blank" not in url and str(src) not in url and w.results[0].message not in url   # 不含檔名、路徑、訊息
    assert w.result_cards[1].buttons and "回報問題" not in [b.text() for b in w.result_cards[1].buttons]
    title, text, warning = w.notes[-1]
    assert warning and "失敗 1 個" in text and "成功 1 個" in text
    assert "失敗 1" in w.summary_label.text() and w.result_page.stats["failed"].text() == "1"


def test_modified_file_is_revalidated_before_start(qtbot, window, samples, tmp_path):
    w = window
    p = _copy(samples[("png", "normal")], tmp_path / "src")
    add(qtbot, w, p)
    w.select_target(F.WEBP)
    p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 40)   # 加入後被改壞
    w.start_conversion()
    assert w.worker is None and w.notes and w.notes[-1][0] == "文件已變更"
    wait_validated(qtbot, w)
    entry = next(iter(w.entries.values()))
    assert entry.validation.status == ValidationStatus.INVALID
    assert not w.start_btn.isEnabled()


def test_unwritable_custom_output_dir_is_rejected_on_start(qtbot, window, samples, tmp_path, monkeypatch):
    w = window
    add(qtbot, w, samples[("png", "normal")])
    w.select_target(F.WEBP)
    w.custom_dir_radio.setChecked(True)
    w.out_dir_edit.setText(str(tmp_path))
    import tempfile as _tf

    def deny(*a, **k):
        raise PermissionError("denied")
    monkeypatch.setattr(_tf, "TemporaryFile", deny)
    w.start_conversion()
    assert w.worker is None and w.notes[-1][0] == "無法使用輸出資料夾"


# ── 取消 ──
class _StubManager:
    """只用來檢驗 ConversionWorker 的取消行為（不涉及任何轉換能力）。"""

    def __init__(self):
        self.worker = None

    def run(self, task, cancelled):
        if cancelled():
            return TaskResult(task.task_id, task.source_path, task.target, TaskStatus.CANCELLED,
                              ValidationStatus.NOT_CHECKED)
        self.worker.cancel()   # 第一個任務執行時使用者按下取消
        return TaskResult(task.task_id, task.source_path, task.target, TaskStatus.COMPLETED,
                          ValidationStatus.VALID)


def test_worker_cancel_skips_remaining_tasks(qtbot, samples, tmp_path):
    from universal_converter.models.validation import InputValidationResult
    v = InputValidationResult(samples[("png", "normal")], ValidationStatus.VALID, F.PNG)
    tasks = [ConversionTask(new_task_id(), v, F.WEBP, tmp_path) for _ in range(3)]
    stub = _StubManager()
    worker = ConversionWorker(stub, tasks)
    stub.worker = worker
    got = []
    worker.task_finished.connect(lambda i, r: got.append(r.status))
    with qtbot.waitSignal(worker.finished, timeout=10000):
        worker.start()
    qtbot.waitUntil(lambda: len(got) == 3)
    assert got == [TaskStatus.COMPLETED, TaskStatus.CANCELLED, TaskStatus.CANCELLED]


def test_every_output_validation_status_has_text_label():
    from universal_converter.gui.main_window import OUTPUT_VALIDATION_LABELS
    assert set(OUTPUT_VALIDATION_LABELS) == set(ValidationStatus)
    assert OUTPUT_VALIDATION_LABELS[ValidationStatus.INCOMPLETE] == "輸出不完整"


def test_failure_detail_shows_diagnostic_folder(window, tmp_path):
    from universal_converter.core.conversion_manager import SUGGESTIONS
    from universal_converter.models.enums import ErrorCode
    r = TaskResult("t1", tmp_path / "a.docx", F.PDF, TaskStatus.FAILED, ValidationStatus.INVALID,
                   error_code=ErrorCode.VALIDATION_FAILED, message="輸出缺少內容",
                   suggestion=SUGGESTIONS[ErrorCode.VALIDATION_FAILED], diagnostic_path=tmp_path / "diag" / "t1")
    detail = window.result_detail(r)
    assert f"診斷檔案（未通過驗證的輸出）：{tmp_path / 'diag' / 't1'}" in detail
    assert "任務識別碼：t1" in detail and "建議：" in detail
