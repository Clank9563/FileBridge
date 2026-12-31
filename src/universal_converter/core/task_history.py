"""轉換紀錄：每個任務結束（成功、失敗、取消）時附加一行 JSON 到 history.jsonl。

紀錄寫入失敗只記入日誌，不影響轉換結果。檔案超過上限時改名為 history.jsonl.1（保留一份舊紀錄）。
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

MAX_BYTES = 5 * 1024 * 1024


class TaskHistory:
    def __init__(self, path: Path, max_bytes: int = MAX_BYTES):
        self.path = Path(path)
        self.max_bytes = max_bytes
        self._lock = threading.Lock()

    def record(self, result) -> None:
        entry = {
            "time": datetime.now().isoformat(timespec="seconds"),
            "task_id": result.task_id,
            "source": str(result.source_path),
            "target": result.target.value,
            "status": result.status.value,
            "validation_status": result.validation_status.value,
            "elapsed_seconds": round(result.elapsed, 2),
            "output": str(result.output_path) if result.output_path else None,
            "output_count": len(result.outputs),
            "error_code": result.error_code.value if result.error_code else None,
            "message": result.message,
            "warnings": result.warnings,
            "diagnostic_path": str(result.diagnostic_path) if result.diagnostic_path else None,
        }
        line = json.dumps(entry, ensure_ascii=False) + "\n"
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self.path.is_file() and self.path.stat().st_size + len(line.encode("utf-8")) > self.max_bytes:
                    self.path.replace(self.path.with_name(self.path.name + ".1"))
                with self.path.open("a", encoding="utf-8", newline="\n") as f:
                    f.write(line)
            except OSError:
                log.warning("無法寫入轉換紀錄 %s", self.path, exc_info=True)

    def read(self) -> list[dict]:
        """讀取目前的紀錄（不含已輪替的舊檔）；損壞的行略過。"""
        if not self.path.is_file():
            return []
        entries = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return entries
