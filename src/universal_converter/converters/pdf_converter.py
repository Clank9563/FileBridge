"""PDF 轉換器。

- PdfToImageConverter：每頁渲染為一張 PNG / JPG / WEBP。
- PdfTextConverter / PdfToDocxConverter：只擷取文字層，輸出 TXT / MD / HTML / DOCX。
"""
from __future__ import annotations

import html
import re
from abc import abstractmethod
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

from universal_converter.config.limits import DEFAULT_LIMITS, Limits
from universal_converter.core.base_converter import BaseConverter
from universal_converter.models.capability import Engine
from universal_converter.models.enums import DocFormat as F, ErrorCode
from universal_converter.core.cancellation import check_cancelled
from universal_converter.engines import pdf_engine
from universal_converter.models.errors import ConverterError
from universal_converter.utils.markdown_escape import escape_line
from universal_converter.validators.pdf_integrity import MSG_DAMAGED

RENDER_DPI = 150
MAX_IMAGE_SIDE = 16383          # WEBP 的單邊上限，三種圖片格式共用
_PIL_FORMAT = {F.PNG: "PNG", F.JPG: "JPEG", F.WEBP: "WEBP"}
_LOSSY_QUALITY = 90

MSG_NO_TEXT = "此 PDF 沒有可擷取的文字（可能是掃描檔或純圖片 PDF），轉換結果會是空白文件，因此不執行轉換。"

# XML 不允許的控制字元；DOCX / HTML 無法保存，TXT / MD 中也沒有意義
_INVALID_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿\ud800-\udfff]")


@contextmanager
def open_pdf(path: Path) -> Iterator:
    """開啟並檢查來源 PDF；無法安全轉換時拋出 ConverterError。期間持有 PDF 引擎鎖。"""
    _, damaged = pdf_engine.structure_check(path)
    if damaged:
        raise ConverterError(ErrorCode.CORRUPTED_FILE, MSG_DAMAGED, f"missing objects: {damaged[:20]}")
    with ExitStack() as stack:
        try:
            doc = stack.enter_context(pdf_engine.open_document(path))
        except Exception as exc:
            if pdf_engine.is_password_error(exc):
                raise ConverterError(ErrorCode.PASSWORD_PROTECTED, "PDF 受密碼保護，無法轉換。") from exc
            raise ConverterError(ErrorCode.CORRUPTED_FILE, "PDF 無法開啟，檔案可能已損壞。", repr(exc)) from exc
        if len(doc) == 0:
            raise ConverterError(ErrorCode.CORRUPTED_FILE, "PDF 沒有任何頁面。")
        yield doc


def page_blocks(page) -> list[list[str]]:
    """依閱讀順序回傳頁面的文字區塊；每個區塊是一串非空白行。"""
    blocks = []
    for block in pdf_engine.page_blocks(page):
        lines = [_INVALID_XML.sub("", ln).strip() for ln in block]
        lines = [ln for ln in lines if ln]
        if lines:
            blocks.append(lines)
    return blocks


def multi_output_paths(output_path: Path, count: int) -> list[Path]:
    """多檔輸出：<主檔名>/<主檔名>_p001.<副檔名>；頁數超過 999 時自動加寬編號。"""
    width = max(3, len(str(count)))
    folder = output_path.parent / output_path.stem
    return [folder / f"{output_path.stem}_p{i:0{width}d}{output_path.suffix}" for i in range(1, count + 1)]


class PdfToImageConverter(BaseConverter):
    name = "pdf-to-image"
    engines = (Engine.PDFIUM, Engine.PILLOW)

    def __init__(self, limits: Limits = DEFAULT_LIMITS):
        self.limits = limits

    def get_capabilities(self):
        return {(F.PDF, t) for t in _PIL_FORMAT}

    def validate_input(self, source_path, source):
        with open_pdf(source_path):
            pass

    def _zoom(self, width: float, height: float) -> float:
        """依預設 DPI 計算縮放比例，並限制單邊長度與總像素數。"""
        zoom = RENDER_DPI / 72
        zoom = min(zoom, MAX_IMAGE_SIDE / max(width, height, 1))
        pixels = width * height * zoom * zoom
        if pixels > self.limits.max_image_pixels:
            zoom *= (self.limits.max_image_pixels / pixels) ** 0.5
        return zoom

    def convert(self, source_path, output_path, source, target):
        with open_pdf(source_path) as doc:
            count = len(doc)
            paths = [output_path] if count == 1 else multi_output_paths(output_path, count)
            paths[0].parent.mkdir(parents=True, exist_ok=True)
            for n, out in enumerate(paths):
                check_cancelled()   # 頁數多時逐頁檢查，取消後不必等全部頁面渲染完
                try:
                    page = doc[n]
                    zoom = self._zoom(*pdf_engine.page_size(page))
                    img = pdf_engine.render(page, zoom)
                except Exception as exc:
                    raise ConverterError(ErrorCode.CONVERSION_FAILED,
                                         f"PDF 第 {n + 1} 頁無法渲染。", repr(exc)) from exc
                dpi = round(72 * zoom)
                if target == F.PNG:
                    img.save(out, "PNG", dpi=(dpi, dpi))
                elif target == F.JPG:
                    img.save(out, "JPEG", quality=_LOSSY_QUALITY, subsampling=0, dpi=(dpi, dpi))
                else:
                    img.save(out, "WEBP", quality=_LOSSY_QUALITY)
        return paths


class _PdfTextBase(BaseConverter):
    def validate_input(self, source_path, source):
        with open_pdf(source_path) as doc:
            if not any(page_blocks(doc[i]) for i in range(len(doc))):
                raise ConverterError(ErrorCode.CONVERSION_FAILED, MSG_NO_TEXT)

    def convert(self, source_path, output_path, source, target):
        with open_pdf(source_path) as doc:
            pages = [page_blocks(doc[i]) for i in range(len(doc))]
        if not any(pages):
            raise ConverterError(ErrorCode.CONVERSION_FAILED, MSG_NO_TEXT)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        self._write(pages, output_path, target)
        return [output_path]

    @abstractmethod
    def _write(self, pages: list[list[list[str]]], out: Path, target: F) -> None:
        """將各頁文字區塊寫成目標格式。"""


class PdfTextConverter(_PdfTextBase):
    name = "pdf-to-text"
    engines = (Engine.PDFIUM,)

    def get_capabilities(self):
        return {(F.PDF, F.TXT), (F.PDF, F.MD), (F.PDF, F.HTML)}

    def _write(self, pages, out, target):
        if target == F.TXT:
            text = "\n\n".join("\n".join(lines) for blocks in pages for lines in blocks) + "\n"
        elif target == F.MD:
            text = "\n\n---\n\n".join(
                "\n\n".join("  \n".join(escape_line(ln) for ln in lines) for lines in blocks)
                for blocks in pages if blocks) + "\n"
        else:
            text = render_html(pages, out.stem)
        out.write_text(text, encoding="utf-8", newline="\n")


class PdfToDocxConverter(_PdfTextBase):
    name = "pdf-to-docx"
    engines = (Engine.PDFIUM, Engine.PYTHON_DOCX)

    def get_capabilities(self):
        return {(F.PDF, F.DOCX)}

    def _write(self, pages, out, target):
        import docx

        d = docx.Document()
        non_empty = [blocks for blocks in pages if blocks]
        for i, blocks in enumerate(non_empty):
            if i:
                d.add_page_break()
            for lines in blocks:
                p = d.add_paragraph()
                for j, line in enumerate(lines):
                    run = p.add_run(line)
                    if j < len(lines) - 1:
                        run.add_break()
        d.save(str(out))


# ── Markdown / HTML 輸出 ──

def render_html(pages: list[list[list[str]]], title: str) -> str:
    esc = html.escape
    sections = []
    for n, blocks in enumerate(pages, 1):
        if not blocks:
            continue
        paras = "\n".join("<p>" + "<br>\n".join(esc(ln) for ln in lines) + "</p>" for lines in blocks)
        sections.append(f'<section class="page" data-page="{n}">\n{paras}\n</section>')
    body = "\n<hr>\n".join(sections)
    return (
        "<!DOCTYPE html>\n<html>\n<head>\n<meta charset=\"utf-8\">\n"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
        f"<title>{esc(title)}</title>\n"
        "<style>body{font-family:sans-serif;max-width:50em;margin:2em auto;padding:0 1em;line-height:1.6}</style>\n"
        f"</head>\n<body>\n{body}\n</body>\n</html>\n"
    )
