"""統一例外：攜帶錯誤分類與使用者可理解的訊息；技術細節只寫入日誌。"""
from __future__ import annotations

from universal_converter.models.enums import ErrorCode


class ConverterError(Exception):
    def __init__(self, code: ErrorCode, user_message: str, detail: str = ""):
        super().__init__(f"{code.value}: {user_message} {detail}".strip())
        self.code = code
        self.user_message = user_message
        self.detail = detail


class IncompleteOutputError(ConverterError):
    """輸出不完整（例如產生的頁數或檔案數少於來源）：驗證結果為 INCOMPLETE，輸出不保存。"""

    def __init__(self, user_message: str, detail: str = ""):
        super().__init__(ErrorCode.VALIDATION_FAILED, user_message, detail)
