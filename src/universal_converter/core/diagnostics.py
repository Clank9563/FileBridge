"""診斷檔案隔離：輸出未通過驗證時，把不合格的輸出複製到程式資料夾的隔離區（不放進使用者的輸出資料夾），
並附上原因說明，供日後診斷。

- 單一任務的檔案總大小超過上限時只保存原因說明。
- 只保留最近 max_tasks 筆；啟動時清除超過保存天數的紀錄。
- 隔離區位於使用者自己的 %LOCALAPPDATA%，內容為使用者文件的轉換結果。
"""
from __future__ import annotations

import logging
import shutil
import time
from pathlib import Path

log = logging.getLogger(__name__)

MAX_TASK_BYTES = 100 * 1024 * 1024
MAX_TASKS = 20
KEEP_DAYS = 7
REASON_FILE = "原因說明.txt"


class DiagnosticStore:
    def __init__(self, root: Path, max_tasks: int = MAX_TASKS, max_task_bytes: int = MAX_TASK_BYTES):
        self.root = Path(root)
        self.max_tasks = max_tasks
        self.max_task_bytes = max_task_bytes

    def save(self, task_id: str, source: Path, target: str, outputs: list[Path],
             message: str, detail: str = "") -> Path | None:
        """回傳隔離資料夾；無法保存時回傳 None（只記入日誌，不影響任務結果）。"""
        folder = self.root / task_id
        try:
            folder.mkdir(parents=True, exist_ok=False)
            files = [p for p in outputs if p.is_file()]
            total = sum(p.stat().st_size for p in files)
            kept = total <= self.max_task_bytes
            if kept:
                for p in files:
                    shutil.copy2(p, folder / p.name)
            lines = [f"任務識別碼：{task_id}", f"來源文件：{source}", f"目標格式：{target}",
                     f"原因：{message}", f"技術細節：{detail}" if detail else "",
                     "未通過驗證的輸出檔已複製到此資料夾。" if kept
                     else f"輸出檔總大小 {total / 1024 / 1024:,.0f} MB 超過上限，未保存。"]
            (folder / REASON_FILE).write_text("\n".join(ln for ln in lines if ln) + "\n", encoding="utf-8")
        except OSError:
            log.warning("無法保存診斷檔案 %s", folder, exc_info=True)
            shutil.rmtree(folder, ignore_errors=True)
            return None
        self._prune(keep=folder)
        return folder

    def _task_dirs(self) -> list[Path]:
        if not self.root.is_dir():
            return []
        return sorted((d for d in self.root.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime)

    def _prune(self, keep: Path) -> None:
        """只保留最近的紀錄；剛建立的資料夾一定保留（修改時間可能與其他資料夾相同）。"""
        others = [d for d in self._task_dirs() if d != keep]
        for d in others[:max(0, len(others) - (self.max_tasks - 1))]:
            shutil.rmtree(d, ignore_errors=True)

    def purge_stale(self, older_than_days: float = KEEP_DAYS) -> None:
        limit = time.time() - older_than_days * 86400
        for d in self._task_dirs():
            if d.stat().st_mtime < limit:
                shutil.rmtree(d, ignore_errors=True)
