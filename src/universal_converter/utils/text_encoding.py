"""文字檔編碼判斷。只接受能嚴格解碼的編碼，避免以錯誤編碼產生亂碼輸出。"""
from __future__ import annotations

from universal_converter.models.enums import ErrorCode
from universal_converter.models.errors import ConverterError

_BOMS = [
    (b"\xef\xbb\xbf", "utf-8-sig"),
    (b"\xff\xfe", "utf-16-le"),
    (b"\xfe\xff", "utf-16-be"),
]


def decode_text(data: bytes) -> tuple[str, str]:
    """回傳 (文字, 編碼)。依序：BOM → UTF-8 → cp950（Big5）。皆失敗則拋出 INVALID_FILE。"""
    for bom, enc in _BOMS:
        if data.startswith(bom):
            try:
                return data[len(bom):].decode(enc.replace("-sig", "")), enc
            except UnicodeDecodeError as exc:
                raise ConverterError(ErrorCode.INVALID_FILE, "文字編碼與檔頭標記不符，無法正確讀取。", str(exc)) from exc
    for enc in ("utf-8", "cp950"):
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    raise ConverterError(ErrorCode.INVALID_FILE, "無法辨識文字編碼（僅支援 UTF-8、UTF-16 與 Big5）。")
