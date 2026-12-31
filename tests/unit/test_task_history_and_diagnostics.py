"""轉換紀錄（TaskHistory）、診斷隔離區（DiagnosticStore）、統一例外處理。"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path

from universal_converter.core.conversion_manager import TaskResult
from universal_converter.core.diagnostics import REASON_FILE, DiagnosticStore
from universal_converter.core.task_history import TaskHistory
from universal_converter.models.enums import DocFormat as F, ErrorCode, TaskStatus, ValidationStatus
from universal_converter.utils.exception_handler import make_hook


def _result(i: int = 1, **kw) -> TaskResult:
    base = dict(task_id=f"t{i}", source_path=Path(f"C:/docs/檔案{i}.docx"), target=F.PDF,
                status=TaskStatus.COMPLETED, validation_status=ValidationStatus.VALID, elapsed=1.234)
    return TaskResult(**{**base, **kw})


# ── TaskHistory ──
def test_history_records_one_json_line_per_task(tmp_path):
    h = TaskHistory(tmp_path / "logs" / "history.jsonl")
    h.record(_result(1, output_path=Path("C:/out/檔案1.pdf"), outputs=[Path("C:/out/檔案1.pdf")]))
    h.record(_result(2, status=TaskStatus.FAILED, validation_status=ValidationStatus.INVALID,
                     error_code=ErrorCode.VALIDATION_FAILED, message="輸出缺少內容",
                     diagnostic_path=Path("C:/diag/t2")))
    lines = h.path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    first, second = (json.loads(ln) for ln in lines)
    assert first["task_id"] == "t1" and first["status"] == "COMPLETED" and first["output_count"] == 1
    assert first["source"].endswith("檔案1.docx") and first["elapsed_seconds"] == 1.23
    assert second["error_code"] == "VALIDATION_FAILED" and second["validation_status"] == "INVALID"
    assert second["message"] == "輸出缺少內容" and second["diagnostic_path"].endswith("t2")
    assert [e["task_id"] for e in h.read()] == ["t1", "t2"]


def test_history_rotates_when_too_large(tmp_path):
    h = TaskHistory(tmp_path / "history.jsonl", max_bytes=600)
    for i in range(6):
        h.record(_result(i))
    old = tmp_path / "history.jsonl.1"
    assert old.is_file() and h.path.stat().st_size <= 600
    ids = [json.loads(ln)["task_id"] for f in (old, h.path) for ln in f.read_text(encoding="utf-8").splitlines()]
    assert ids[-1] == "t5" and len(set(ids)) == len(ids)


def test_history_skips_damaged_lines(tmp_path):
    h = TaskHistory(tmp_path / "history.jsonl")
    h.record(_result(1))
    with h.path.open("a", encoding="utf-8") as f:
        f.write("{損壞的一行\n")
    h.record(_result(2))
    assert [e["task_id"] for e in h.read()] == ["t1", "t2"]


def test_history_write_failure_does_not_raise(tmp_path, caplog):
    blocker = tmp_path / "not_a_dir"
    blocker.write_text("x")
    h = TaskHistory(blocker / "history.jsonl")     # 上層是檔案，無法建立
    with caplog.at_level(logging.WARNING):
        h.record(_result(1))
    assert "無法寫入轉換紀錄" in caplog.text


# ── DiagnosticStore ──
def _outputs(tmp_path, sizes=(10,)) -> list[Path]:
    files = []
    for i, n in enumerate(sizes):
        p = tmp_path / "work" / f"out{i}.pdf"
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(b"x" * n)
        files.append(p)
    return files


def test_diagnostics_copies_outputs_with_reason(tmp_path):
    store = DiagnosticStore(tmp_path / "diag")
    outs = _outputs(tmp_path, (10, 20))
    folder = store.save("task1", Path("C:/docs/a.docx"), "pdf", outs, "輸出缺少內容", "missing=5/10")
    assert folder == tmp_path / "diag" / "task1"
    assert (folder / "out0.pdf").read_bytes() == b"x" * 10 and (folder / "out1.pdf").is_file()
    reason = (folder / REASON_FILE).read_text(encoding="utf-8")
    assert "task1" in reason and "a.docx" in reason and "輸出缺少內容" in reason and "missing=5/10" in reason
    assert all(p.is_file() for p in outs)          # 複製而非移動，暫存區由 TempManager 清理


def test_diagnostics_skips_files_over_size_limit(tmp_path):
    store = DiagnosticStore(tmp_path / "diag", max_task_bytes=15)
    folder = store.save("big", Path("a.docx"), "pdf", _outputs(tmp_path, (10, 10)), "原因")
    assert [p.name for p in folder.iterdir()] == [REASON_FILE]
    assert "超過上限，未保存" in (folder / REASON_FILE).read_text(encoding="utf-8")


def test_diagnostics_keeps_only_latest_tasks(tmp_path):
    store = DiagnosticStore(tmp_path / "diag", max_tasks=3)
    for i in range(4):
        folder = store.save(f"task{i}", Path("a.docx"), "pdf", _outputs(tmp_path), "原因")
        os.utime(folder, (time.time() - 100 + i, time.time() - 100 + i))   # 確保建立時間可區分
    # 剛建立的資料夾即使修改時間較舊也必須保留
    newest = store.save("task4", Path("a.docx"), "pdf", _outputs(tmp_path), "原因")
    os.utime(newest, (time.time() - 1000, time.time() - 1000))
    assert newest.is_dir()
    assert sorted(d.name for d in (tmp_path / "diag").iterdir()) == ["task2", "task3", "task4"]


def test_diagnostics_purges_old_entries(tmp_path):
    store = DiagnosticStore(tmp_path / "diag")
    old = store.save("old", Path("a.docx"), "pdf", _outputs(tmp_path), "原因")
    new = store.save("new", Path("a.docx"), "pdf", _outputs(tmp_path), "原因")
    week_ago = time.time() - 8 * 86400
    os.utime(old, (week_ago, week_ago))
    store.purge_stale()
    assert not old.exists() and new.is_dir()


def test_diagnostics_failure_returns_none(tmp_path):
    blocker = tmp_path / "diag"
    blocker.write_text("x")
    assert DiagnosticStore(blocker).save("t", Path("a.docx"), "pdf", _outputs(tmp_path), "原因") is None


# ── 統一例外處理 ──
def _raise_and_hook(hook, exc=ValueError("內部細節")):
    try:
        raise exc
    except Exception as e:
        hook(type(e), e, e.__traceback__)


def test_unhandled_exception_logged_with_traceback_and_user_sees_friendly_text(tmp_path, caplog):
    shown: list[str] = []
    hook = make_hook(shown.append, tmp_path / "converter.log")
    with caplog.at_level(logging.CRITICAL, logger="universal_converter.unhandled"):
        _raise_and_hook(hook)
    assert "Traceback" in caplog.text and "內部細節" in caplog.text
    assert len(shown) == 1
    text = shown[0]
    assert "非預期的錯誤" in text and "建議：" in text and "錯誤識別碼：E" in text
    assert str(tmp_path / "converter.log") in text
    assert "Traceback" not in text and "ValueError" not in text and "內部細節" not in text
    error_id = text.split("錯誤識別碼：")[1].splitlines()[0]
    assert error_id in caplog.text                 # 使用者回報的識別碼可在日誌中找到


def test_exception_in_background_thread_is_logged_without_dialog(caplog):
    shown: list[str] = []
    hook = make_hook(shown.append, None)
    with caplog.at_level(logging.CRITICAL, logger="universal_converter.unhandled"):
        t = threading.Thread(target=_raise_and_hook, args=(hook,))
        t.start()
        t.join()
    assert "內部細節" in caplog.text and shown == []


def test_failing_dialog_does_not_raise(caplog):
    def broken(_text):
        raise RuntimeError("視窗失敗")
    with caplog.at_level(logging.ERROR, logger="universal_converter.unhandled"):
        _raise_and_hook(make_hook(broken, None))
    assert "無法顯示錯誤視窗" in caplog.text
