"""圖片轉換器：PNG / JPG / WEBP 互轉，以及圖片轉 PDF（每張圖片一頁）。"""
from __future__ import annotations

import warnings
from pathlib import Path

from PIL import Image, ImageOps

from universal_converter.config.limits import DEFAULT_LIMITS, Limits
from universal_converter.core.base_converter import BaseConverter
from universal_converter.models.capability import Engine
from universal_converter.models.enums import DocFormat as F, ErrorCode
from universal_converter.models.errors import ConverterError

IMAGES = (F.PNG, F.JPG, F.WEBP)
JPEG_QUALITY = 95
DEFAULT_DPI = 96
MAX_PDF_PAGE_PT = 14400         # PDF 規範建議的頁面單邊上限（200 英吋）

MSG_ANIMATED = "這是含有多個影格的動畫圖片，轉換後只會留下第一格，因此不執行轉換。"
_EXIF_ORIENTATION = 0x0112
_HIGH_BIT_MODES = ("I", "I;16", "I;16L", "I;16B", "I;16N")


def open_image(path: Path, limits: Limits) -> tuple[Image.Image, str, bool]:
    """開啟並解碼圖片，套用 EXIF 方向。回傳（圖片、原始格式、是否因 EXIF 方向而旋轉）。"""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            img = Image.open(path)
            if img.width * img.height > limits.max_image_pixels:
                raise ConverterError(ErrorCode.INVALID_FILE, "圖片尺寸超過上限，無法轉換。",
                                     f"{img.width}x{img.height}")
            if getattr(img, "n_frames", 1) > 1:
                raise ConverterError(ErrorCode.CONVERSION_FAILED, MSG_ANIMATED)
            fmt = img.format
            img.load()
    except ConverterError:
        raise
    except Exception as exc:
        raise ConverterError(ErrorCode.CORRUPTED_FILE, "圖片無法解碼，檔案可能已損壞。", repr(exc)) from exc
    rotated = img.getexif().get(_EXIF_ORIENTATION, 1) != 1
    if rotated:
        img = ImageOps.exif_transpose(img)
    return img, fmt, rotated


def has_alpha(img: Image.Image) -> bool:
    return img.mode in ("RGBA", "LA", "PA", "RGBa", "La") or (img.mode == "P" and "transparency" in img.info)


def _to_8bit(img: Image.Image) -> Image.Image:
    """16 位元灰階直接轉換會被截斷成全白，必須先等比例縮放到 0–255。"""
    if img.mode in _HIGH_BIT_MODES:
        return img.convert("I").point(lambda v: v * (1 / 256)).convert("L")
    return img


def flatten_on_white(img: Image.Image) -> Image.Image:
    rgba = img.convert("RGBA")
    bg = Image.new("RGB", img.size, "white")
    bg.paste(rgba, mask=rgba.getchannel("A"))
    return bg


def prepare_for(img: Image.Image, target: F) -> Image.Image:
    """轉為目標格式可保存的色彩模式，盡量保留灰階與透明度。"""
    img = _to_8bit(img)
    if target == F.JPG:
        if has_alpha(img):
            return flatten_on_white(img)
        if img.mode == "1":
            return img.convert("L")
        return img if img.mode in ("L", "RGB") else img.convert("RGB")
    if target == F.PNG:
        return img if img.mode in ("1", "L", "LA", "P", "RGB", "RGBA") else img.convert("RGBA" if has_alpha(img) else "RGB")
    # WEBP 只能保存 RGB / RGBA
    return img.convert("RGBA" if has_alpha(img) else "RGB") if img.mode not in ("RGB", "RGBA") else img


def _for_pdf(img: Image.Image) -> Image.Image:
    """PDF 引擎可直接嵌入的色彩模式（灰階、RGB、RGBA）；其他模式無損轉換，保留透明度。"""
    if img.mode in ("L", "RGB", "RGBA"):
        return img
    return img.convert("RGBA" if has_alpha(img) else ("L" if img.mode == "1" else "RGB"))


class ImageConverter(BaseConverter):
    name = "image"
    engines = (Engine.PILLOW,)

    def __init__(self, limits: Limits = DEFAULT_LIMITS):
        self.limits = limits

    def get_capabilities(self):
        return {(s, t) for s in IMAGES for t in IMAGES if s != t}

    def validate_input(self, source_path, source):
        open_image(source_path, self.limits)[0].close()

    def convert(self, source_path, output_path, source, target):
        img, _, _ = open_image(source_path, self.limits)
        info = img.info
        out = prepare_for(img, target)
        params: dict = {}
        if info.get("exif"):
            params["exif"] = info["exif"]
        if info.get("icc_profile") and out.mode == img.mode:  # 色彩模式改變時原 ICC 描述檔不再適用
            params["icc_profile"] = info["icc_profile"]
        if info.get("dpi") and target != F.WEBP:
            params["dpi"] = info["dpi"]
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if target == F.PNG:
            out.save(output_path, "PNG", **params)
        elif target == F.JPG:
            # subsampling=0（4:4:4）：避免色彩邊緣與文字因色度抽樣而模糊
            out.save(output_path, "JPEG", quality=JPEG_QUALITY, subsampling=0, **params)
        else:
            # exact=True：連完全透明像素下的 RGB 也保留，達到真正無損
            out.save(output_path, "WEBP", lossless=True, exact=True, **params)
        return [output_path]


class ImageToPdfConverter(BaseConverter):
    name = "image-to-pdf"
    engines = (Engine.PILLOW, Engine.PDFIUM)

    def __init__(self, limits: Limits = DEFAULT_LIMITS):
        self.limits = limits

    def get_capabilities(self):
        return {(s, F.PDF) for s in IMAGES}

    def validate_input(self, source_path, source):
        open_image(source_path, self.limits)[0].close()

    @staticmethod
    def page_size(img: Image.Image) -> tuple[float, float]:
        """依圖片 DPI 計算頁面大小（點）；沒有合理 DPI 時以 96 計算，並限制在 PDF 頁面上限內。"""
        dpi = img.info.get("dpi", (DEFAULT_DPI, DEFAULT_DPI))
        try:
            dx, dy = (float(dpi[0]), float(dpi[1]))
        except (TypeError, ValueError, IndexError):
            dx = dy = DEFAULT_DPI
        if not (50 <= dx <= 1200 and 50 <= dy <= 1200):
            dx = dy = DEFAULT_DPI
        w, h = img.width * 72 / dx, img.height * 72 / dy
        scale = min(1.0, MAX_PDF_PAGE_PT / max(w, h))
        return w * scale, h * scale

    def convert(self, source_path, output_path, source, target):
        from universal_converter.engines import pdf_engine

        img, fmt, rotated = open_image(source_path, self.limits)
        w, h = self.page_size(img)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with pdf_engine.new_document() as doc:
            if fmt == "JPEG" and not rotated and img.mode in ("L", "RGB"):
                pdf_engine.add_image_page(doc, w, h, jpeg_path=source_path)  # 直接嵌入原始 JPEG，不重新壓縮
            else:
                pdf_engine.add_image_page(doc, w, h, image=_for_pdf(prepare_for(img, F.PNG)))
            doc.save(str(output_path))
        return [output_path]
