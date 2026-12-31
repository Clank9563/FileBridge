"""任務取消：ConversionManager 在執行任務的執行緒中設定取消檢查函式，耗時的步驟（LibreOffice 程序、
逐頁渲染）定期呼叫 check_cancelled()，使用者按下取消後能在數秒內停止目前的文件，而不必等它轉換完成。

使用 contextvars：每個執行緒有各自的值，不同任務之間不會互相影響。
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from universal_converter.models.enums import ErrorCode
from universal_converter.models.errors import ConverterError

MSG_CANCELLED = "任務已取消，輸出未保存。"

_cancelled: ContextVar[Callable[[], bool]] = ContextVar("udc_cancelled", default=lambda: False)


@contextmanager
def cancel_scope(cancelled: Callable[[], bool]) -> Iterator[None]:
    token = _cancelled.set(cancelled)
    try:
        yield
    finally:
        _cancelled.reset(token)


def is_cancelled() -> bool:
    return _cancelled.get()()


def check_cancelled() -> None:
    if is_cancelled():
        raise ConverterError(ErrorCode.CANCELLED, MSG_CANCELLED)
