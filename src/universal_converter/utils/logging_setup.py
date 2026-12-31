"""日誌設定：完整 Traceback 寫入檔案，GUI 只顯示使用者可理解的訊息。"""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FORMAT = "%(asctime)s %(levelname)s [%(name)s] %(message)s"


def setup_logging(log_dir: Path, level: int = logging.INFO) -> Path:
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "converter.log"
    root = logging.getLogger("universal_converter")
    root.setLevel(level)
    # 避免重複呼叫時加入多個 handler
    if not any(isinstance(h, RotatingFileHandler) and Path(h.baseFilename) == log_file.resolve()
               for h in root.handlers):
        handler = RotatingFileHandler(log_file, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        root.addHandler(handler)
    return log_file
