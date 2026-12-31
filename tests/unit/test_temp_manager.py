"""Temp Manager：每個任務獨立暫存目錄、結束後清理（含例外）、清除殘留目錄。"""
import os
import time

import pytest

from universal_converter.core.temp_manager import TempManager


def test_each_task_gets_its_own_dir_and_it_is_removed(tmp_path):
    tm = TempManager(tmp_path / "temp")
    with tm.task_dir("t1") as a, tm.task_dir("t1") as b:
        assert a != b and a.is_dir() and b.is_dir()
        assert a.parent == tm.root and "t1" in a.name
        (a / "x.bin").write_bytes(b"1")
        (a / "sub").mkdir()
        (a / "sub" / "y.bin").write_bytes(b"2")
    assert not a.exists() and not b.exists()


def test_dir_removed_even_when_task_raises(tmp_path):
    tm = TempManager(tmp_path)
    with pytest.raises(RuntimeError), tm.task_dir("t2") as d:
        (d / "partial.pdf").write_bytes(b"%PDF-")
        raise RuntimeError("轉換中斷")
    assert not d.exists()


def test_purge_stale_removes_only_old_task_dirs(tmp_path):
    tm = TempManager(tmp_path)
    old = tm.root / "task_old_abc"
    old.mkdir()
    (old / "f").write_bytes(b"x")
    past = time.time() - 7200
    os.utime(old, (past, past))
    fresh = tm.root / "task_new_abc"
    fresh.mkdir()
    unrelated = tm.root / "keep_me"
    unrelated.mkdir()
    os.utime(unrelated, (past, past))
    assert tm.purge_stale(3600) == 1
    assert not old.exists() and fresh.exists() and unrelated.exists()
