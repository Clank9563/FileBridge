"""13 種文件格式的描述資訊（顯示名稱、副檔名、分類）。"""
from __future__ import annotations

from dataclasses import dataclass

from universal_converter.models.enums import DocFormat


@dataclass(frozen=True)
class FormatInfo:
    format: DocFormat
    display_name: str
    extensions: tuple[str, ...]  # 小寫、含點，第一個為預設輸出副檔名
    category: str                # document / spreadsheet / presentation / text / image


FORMATS: dict[DocFormat, FormatInfo] = {f.format: f for f in [
    FormatInfo(DocFormat.PDF, "PDF 文件", (".pdf",), "document"),
    FormatInfo(DocFormat.DOCX, "Word 文件", (".docx",), "document"),
    FormatInfo(DocFormat.DOC, "Word 97-2003 文件", (".doc",), "document"),
    FormatInfo(DocFormat.XLSX, "Excel 活頁簿", (".xlsx",), "spreadsheet"),
    FormatInfo(DocFormat.CSV, "CSV 逗號分隔值", (".csv",), "spreadsheet"),
    FormatInfo(DocFormat.PPTX, "PowerPoint 簡報", (".pptx",), "presentation"),
    FormatInfo(DocFormat.PPT, "PowerPoint 97-2003 簡報", (".ppt",), "presentation"),
    FormatInfo(DocFormat.MD, "Markdown", (".md", ".markdown"), "text"),
    FormatInfo(DocFormat.TXT, "純文字", (".txt",), "text"),
    FormatInfo(DocFormat.HTML, "HTML 網頁", (".html", ".htm"), "text"),
    FormatInfo(DocFormat.PNG, "PNG 圖片", (".png",), "image"),
    FormatInfo(DocFormat.JPG, "JPG 圖片", (".jpg", ".jpeg"), "image"),
    FormatInfo(DocFormat.WEBP, "WEBP 圖片", (".webp",), "image"),
]}


def format_from_extension(ext: str) -> DocFormat | None:
    """副檔名僅作為初步提示；實際格式必須由輸入驗證（Phase 3）以檔案內容確認。"""
    ext = ext.lower() if ext.startswith(".") else f".{ext.lower()}"
    for info in FORMATS.values():
        if ext in info.extensions:
            return info.format
    return None


def output_extension(fmt: DocFormat) -> str:
    return FORMATS[fmt].extensions[0]
