"""OOXML（ZIP 容器）安全檢查：壓縮炸彈、路徑穿越、加密項目、CRC 損壞。"""
from __future__ import annotations

import zipfile
from pathlib import Path, PurePosixPath

from universal_converter.config.limits import Limits
from universal_converter.models.enums import ErrorCode
from universal_converter.models.errors import ConverterError


def _unsafe_name(name: str) -> bool:
    p = PurePosixPath(name.replace("\\", "/"))
    return p.is_absolute() or ".." in p.parts or (len(name) > 1 and name[1] == ":")


def check_zip(path: Path, limits: Limits) -> None:
    try:
        zf = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ConverterError(ErrorCode.CORRUPTED_FILE, "壓縮容器已損壞，無法開啟。", str(exc)) from exc
    with zf:
        infos = zf.infolist()
        if len(infos) > limits.max_zip_entries:
            raise ConverterError(ErrorCode.INVALID_FILE, f"文件內部項目過多（{len(infos)} 個），超出安全處理上限。")
        total = 0
        for info in infos:
            if _unsafe_name(info.filename):
                raise ConverterError(ErrorCode.INVALID_FILE, "文件內含不安全的路徑，基於安全考量拒絕處理。", info.filename)
            if info.flag_bits & 0x1:
                raise ConverterError(ErrorCode.PASSWORD_PROTECTED, "文件內容已加密，無法處理。")
            total += info.file_size
            if (info.file_size > limits.zip_ratio_min_bytes
                    and info.file_size / max(info.compress_size, 1) > limits.max_zip_ratio):
                raise ConverterError(ErrorCode.INVALID_FILE, "文件壓縮比異常（疑似壓縮炸彈），基於安全考量拒絕處理。",
                                     info.filename)
        if total > limits.max_zip_uncompressed:
            raise ConverterError(ErrorCode.INVALID_FILE, "文件解壓縮後過大，超出安全處理上限。")
        # 宣告大小已通過上限檢查；testzip 讀取時不會超過宣告大小，並驗證 CRC
        try:
            bad = zf.testzip()
        except (zipfile.BadZipFile, OSError, EOFError, ValueError) as exc:
            raise ConverterError(ErrorCode.CORRUPTED_FILE, "文件內容已損壞。", str(exc)) from exc
        if bad is not None:
            raise ConverterError(ErrorCode.CORRUPTED_FILE, "文件內容已損壞（資料校驗失敗）。", bad)
