"""以檔案內容（簽章、容器結構）判斷實際格式，不信任副檔名。"""
from __future__ import annotations

import codecs
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

import olefile

from universal_converter.models.enums import DocFormat as F
from universal_converter.models.enums import ErrorCode
from universal_converter.models.errors import ConverterError

TEXT_FORMATS = (F.MD, F.TXT, F.HTML, F.CSV)

# OOXML 主文件 Content-Type → 格式
_OOXML_MAIN = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml": F.DOCX,
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml": F.XLSX,
    "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml": F.PPTX,
}
_OOXML_UNSUPPORTED = {
    "macroEnabled": "含巨集的 Office 文件（如 DOCM、XLSM、PPTM）基於安全考量不支援。",
    "template": "Office 範本檔（如 DOTX、XLTX、POTX）不支援，請先另存為一般文件。",
    "slideshow": "PowerPoint 放映檔（PPSX）不支援，請先另存為 PPTX。",
}


@dataclass(frozen=True)
class Detection:
    format: F | None           # 實際格式；文字類為 None 時由 is_text 表示
    is_text: bool = False      # 純文字內容（MD/TXT/HTML/CSV 需依副檔名再細分）
    encrypted_ooxml: bool = False


_CT_NS = "{http://schemas.openxmlformats.org/package/2006/content-types}"


def _detect_ooxml(path: Path) -> F:
    try:
        with zipfile.ZipFile(path) as zf:
            try:
                info = zf.getinfo("[Content_Types].xml")
            except KeyError:
                raise ConverterError(ErrorCode.UNSUPPORTED_FORMAT, "這是一般 ZIP 壓縮檔，不是 Office 文件。")
            if info.file_size > 2 * 1024 * 1024:
                raise ConverterError(ErrorCode.INVALID_FILE, "Office 文件結構異常。")
            root = ElementTree.fromstring(zf.read(info))
    except zipfile.BadZipFile as exc:
        raise ConverterError(ErrorCode.CORRUPTED_FILE, "壓縮容器已損壞，無法開啟。", str(exc)) from exc
    except ElementTree.ParseError as exc:
        raise ConverterError(ErrorCode.CORRUPTED_FILE, "Office 文件結構已損壞。", str(exc)) from exc

    content_types = [el.get("ContentType", "") for el in root.iter(f"{_CT_NS}Override")]
    for ct in content_types:
        if ct in _OOXML_MAIN:
            return _OOXML_MAIN[ct]
    for ct in content_types:
        if ct.endswith(".main+xml"):
            for key, msg in _OOXML_UNSUPPORTED.items():
                if key in ct:
                    raise ConverterError(ErrorCode.UNSUPPORTED_FORMAT, msg, ct)
    raise ConverterError(ErrorCode.UNSUPPORTED_FORMAT, "此壓縮檔不是可辨識的 Word、Excel 或 PowerPoint 文件。")


def _detect_ole(path: Path) -> Detection:
    try:
        ole = olefile.OleFileIO(str(path))
    except Exception as exc:  # olefile 對損壞檔可能拋出多種例外
        raise ConverterError(ErrorCode.CORRUPTED_FILE, "舊版 Office 文件結構已損壞。", str(exc)) from exc
    with ole:
        if ole.exists("EncryptionInfo") and ole.exists("EncryptedPackage"):
            return Detection(None, encrypted_ooxml=True)
        if ole.exists("WordDocument"):
            return Detection(F.DOC)
        if ole.exists("PowerPoint Document"):
            return Detection(F.PPT)
        if ole.exists("Workbook") or ole.exists("Book"):
            raise ConverterError(ErrorCode.UNSUPPORTED_FORMAT, "Excel 97-2003（XLS）格式不在支援範圍內，請先另存為 XLSX。")
    raise ConverterError(ErrorCode.UNSUPPORTED_FORMAT, "無法辨識的舊版 Office 或 OLE 文件。")


def looks_like_text(head: bytes) -> bool:
    if head.startswith((b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff")):
        return True
    if b"\x00" in head:
        return False
    for enc in ("utf-8", "cp950"):
        try:
            # 截斷處可能切在多位元組字元中間，容許結尾不完整
            codecs.getincrementaldecoder(enc)("strict").decode(head, final=False)
            return True
        except UnicodeDecodeError:
            continue
    return False


def detect_format(path: Path) -> Detection:
    with path.open("rb") as f:
        head = f.read(65536)
    if head[:1024].find(b"%PDF-") != -1:
        return Detection(F.PDF)
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return Detection(F.PNG)
    if head.startswith(b"\xff\xd8\xff"):
        return Detection(F.JPG)
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return Detection(F.WEBP)
    if head.startswith(b"PK\x03\x04"):
        return Detection(_detect_ooxml(path))
    if head.startswith(bytes.fromhex("D0CF11E0A1B11AE1")):
        return _detect_ole(path)
    if looks_like_text(head):
        return Detection(None, is_text=True)
    raise ConverterError(ErrorCode.UNSUPPORTED_FORMAT, "無法辨識檔案的實際格式。")
