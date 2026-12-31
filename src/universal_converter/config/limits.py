"""處理上限：防止超大檔案、壓縮炸彈及解碼炸彈拖垮程式。"""
from __future__ import annotations

from dataclasses import dataclass

MB = 1024 * 1024


@dataclass(frozen=True)
class Limits:
    max_file_bytes: int = 500 * MB          # 任何輸入檔
    max_text_bytes: int = 50 * MB           # MD / TXT / HTML / CSV
    max_pdf_pages: int = 5000
    max_image_pixels: int = 100_000_000     # 約 1 億像素（例如 10000 × 10000）
    max_zip_entries: int = 20_000
    max_zip_uncompressed: int = 2048 * MB   # OOXML 解壓縮後總大小
    max_zip_ratio: float = 200.0            # 單一項目壓縮比上限
    zip_ratio_min_bytes: int = 10 * MB      # 只對解壓後超過此大小的項目檢查壓縮比
    libreoffice_timeout: float = 120.0      # 單次 LibreOffice 呼叫秒數


DEFAULT_LIMITS = Limits()
