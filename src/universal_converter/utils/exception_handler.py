"""統一例外處理：攔截所有未被處理的例外（例如 GUI 事件處理中的程式錯誤）。

完整 Traceback 寫入日誌；使用者只看到可理解的說明、建議、錯誤識別碼與日誌位置，程式不會直接結束。
轉換任務本身的例外已由 ConversionManager 轉成 TaskResult，不會到這裡。
"""
from __future__ import annotations

import logging
import secrets
import sys
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

log = logging.getLogger("universal_converter.unhandled")

SUGGESTION = "請重新操作一次；若持續發生，請將錯誤識別碼與詳細紀錄提供給維護人員。"


def user_message(error_id: str, log_file: Path | None) -> str:
    lines = ["程式發生非預期的錯誤，已記錄詳細資訊；目前的操作可能沒有完成。",
             f"建議：{SUGGESTION}", f"錯誤識別碼：{error_id}"]
    if log_file is not None:
        lines.append(f"詳細紀錄：{log_file}")
    return "\n".join(lines)


def make_hook(notify: Callable[[str], None] | None, log_file: Path | None):
    """回傳 sys.excepthook 相容的函式。notify 只在主執行緒呼叫（Qt 視窗只能在主執行緒顯示）。"""
    def hook(exc_type, exc, tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        error_id = f"E{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
        log.critical("未處理的例外（錯誤識別碼 %s）", error_id, exc_info=(exc_type, exc, tb))
        if notify is not None and threading.current_thread() is threading.main_thread():
            try:
                notify(user_message(error_id, log_file))
            except Exception:  # 顯示錯誤視窗本身失敗時，不能再引發新的例外
                log.exception("無法顯示錯誤視窗")
    return hook


def install(notify: Callable[[str], None] | None, log_file: Path | None) -> None:
    hook = make_hook(notify, log_file)
    sys.excepthook = hook
    threading.excepthook = lambda args: hook(args.exc_type, args.exc_value, args.exc_traceback)
