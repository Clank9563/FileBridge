"""Temp Manager：每個轉換任務使用獨立暫存目錄，結束後清理。

暫存根目錄位於 %LOCALAPPDATA%（打包後程式目錄不可寫入）。程式異常結束留下的目錄，
會在下次啟動時由 purge_stale() 清除。
"""
from __future__ import annotations

import logging
import shutil
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

log = logging.getLogger(__name__)

_PREFIX = "task_"


class TempManager:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def task_dir(self, task_id: str):
        """建立此任務專用的暫存目錄（名稱含任務 ID 與隨機字串，不會與其他任務共用）。"""
        path = Path(tempfile.mkdtemp(prefix=f"{_PREFIX}{task_id}_", dir=self.root))
        try:
            yield path
        finally:
            self._remove(path)

    def purge_stale(self, older_than_seconds: float = 3600) -> int:
        """刪除超過指定時間的殘留任務目錄；回傳刪除數量。"""
        cutoff = time.time() - older_than_seconds
        removed = 0
        for p in self.root.glob(f"{_PREFIX}*"):
            try:
                if p.is_dir() and p.stat().st_mtime < cutoff:
                    self._remove(p)
                    removed += 1
            except OSError:
                log.warning("無法檢查暫存目錄 %s", p, exc_info=True)
        return removed

    @staticmethod
    def _remove(path: Path) -> None:
        shutil.rmtree(path, ignore_errors=True)
        if path.exists():
            log.warning("暫存目錄未能完全清除：%s", path)
