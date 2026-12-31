"""PDF 引擎：以 pypdfium2（Google PDFium；BSD-3-Clause / Apache-2.0）開啟、渲染、擷取文字與建立 PDF，
並以 pypdf（BSD-3-Clause）檢查檔案結構。

PDFium 不能由多個執行緒同時呼叫：GUI 的檔案驗證與轉換在不同執行緒執行，因此所有 PDFium 操作都必須
在 LOCK 內進行，文件也必須在 LOCK 內關閉（不可交給垃圾回收在其他執行緒釋放）。一律經由
open_document / new_document 取得文件。
"""
from __future__ import annotations

import ctypes
import logging
import re
import threading
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as raw

LOCK = threading.RLock()

PdfiumError = pdfium.PdfiumError


def is_password_error(exc: Exception) -> bool:
    return isinstance(exc, PdfiumError) and getattr(exc, "err_code", None) == raw.FPDF_ERR_PASSWORD


@contextmanager
def open_document(path: Path) -> Iterator[pdfium.PdfDocument]:
    """開啟 PDF；無法開啟時拋出 PdfiumError（密碼保護時 is_password_error 為 True）。"""
    with LOCK:
        doc = pdfium.PdfDocument(str(path))
        try:
            yield doc
        finally:
            doc.close()


@contextmanager
def new_document() -> Iterator[pdfium.PdfDocument]:
    with LOCK:
        doc = pdfium.PdfDocument.new()
        try:
            yield doc
        finally:
            doc.close()


def has_permission_restrictions(doc: pdfium.PdfDocument) -> bool:
    """文件有加密設定（不需密碼即可開啟，但設有列印、複製等權限限制）。"""
    return raw.FPDF_GetSecurityHandlerRevision(doc) != -1


def page_size(page: pdfium.PdfPage) -> tuple[float, float]:
    return page.get_width(), page.get_height()


def render(page: pdfium.PdfPage, scale: float):
    """把頁面渲染成白底 RGB 的 PIL 圖片。"""
    img = page.render(scale=scale, may_draw_forms=True).to_pil()
    return img if img.mode == "RGB" else img.convert("RGB")


def render_to_size(page: pdfium.PdfPage, size: tuple[int, int]):
    """渲染成指定大小（縮圖用）。"""
    w, h = page_size(page)
    img = render(page, max(size[0] / max(w, 1), size[1] / max(h, 1)))
    return img if img.size == size else img.resize(size)


# ── 文字 ──

@dataclass
class TextLine:
    text: str
    left: float
    bottom: float
    right: float
    top: float


def _chars(tp: pdfium.PdfTextPage) -> Iterator[tuple[int, str]]:
    """逐字回傳 (索引, 字元)；補充平面字元（例如 emoji）可能以 UTF-16 代理對分兩個索引回傳，在此合併。"""
    n = tp.count_chars()
    i = 0
    while i < n:
        c = raw.FPDFText_GetUnicode(tp, i)
        if 0xD800 <= c < 0xDC00 and i + 1 < n:
            low = raw.FPDFText_GetUnicode(tp, i + 1)
            if 0xDC00 <= low < 0xE000:
                yield i, chr(0x10000 + ((c - 0xD800) << 10) + (low - 0xDC00))
                i += 2
                continue
        if c and not 0xD800 <= c < 0xE000:
            yield i, chr(c)
        i += 1


class _Visibility:
    """判斷字是否實際可見：字框中心必須在頁面範圍內，也在所屬文字物件的裁切範圍（clip path）內。

    已實測：LibreOffice 把超出頁寬的儲存格文字以裁切隱藏，PDFium 擷取文字時仍會回傳這些字；
    不排除的話，被截斷的內容會被誤認為完整輸出。
    """

    def __init__(self, page: pdfium.PdfPage, tp: pdfium.PdfTextPage):
        self.tp = tp
        self.width, self.height = page_size(page)
        self._clips: dict[int, list[tuple[float, float, float, float]]] = {}

    def _clip_boxes(self, obj) -> list[tuple[float, float, float, float]]:
        key = ctypes.cast(obj, ctypes.c_void_p).value or 0
        if key not in self._clips:
            boxes = []
            clip = raw.FPDFPageObj_GetClipPath(obj) if key else None
            if clip:
                x, y = ctypes.c_float(), ctypes.c_float()
                for i in range(raw.FPDFClipPath_CountPaths(clip)):
                    xs, ys = [], []
                    for j in range(raw.FPDFClipPath_CountPathSegments(clip, i)):
                        raw.FPDFPathSegment_GetPoint(raw.FPDFClipPath_GetPathSegment(clip, i, j), x, y)
                        xs.append(x.value)
                        ys.append(y.value)
                    if xs:
                        boxes.append((min(xs), min(ys), max(xs), max(ys)))
            self._clips[key] = boxes
        return self._clips[key]

    def object_key(self, index: int) -> int:
        return ctypes.cast(raw.FPDFText_GetTextObject(self.tp, index), ctypes.c_void_p).value or 0

    def visible(self, index: int, box: tuple[float, float, float, float]) -> bool:
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        if not (0 <= cx <= self.width and 0 <= cy <= self.height):
            return False
        boxes = self._clip_boxes(raw.FPDFText_GetTextObject(self.tp, index))
        return all(x0 - 0.5 <= cx <= x1 + 0.5 and y0 - 0.5 <= cy <= y1 + 0.5 for x0, y0, x1, y1 in boxes)


def page_lines(page: pdfium.PdfPage) -> list[TextLine]:
    """頁面上可見的文字行（依 PDF 內容順序，PDFium 判斷換行）；每行附外框（PDF 座標，y 向上）。"""
    tp = page.get_textpage()
    try:
        vis = _Visibility(page, tp)
        lines: list[TextLine] = []
        buf: list[str] = []
        box: list[float] | None = None

        def flush():
            nonlocal buf, box
            if box is not None and "".join(buf).strip():
                lines.append(TextLine("".join(buf), *box))
            buf, box = [], None

        for i, ch in _chars(tp):
            if ch in "\r\n":
                flush()
                continue
            if ch.isspace():
                buf.append(ch)
                continue
            left, bottom, right, top = tp.get_charbox(i)
            if not vis.visible(i, (left, bottom, right, top)):
                continue
            buf.append(ch)
            if box is None:
                box = [left, bottom, right, top]
            else:
                box = [min(box[0], left), min(box[1], bottom), max(box[2], right), max(box[3], top)]
        flush()
        return lines
    finally:
        tp.close()


def page_text(page: pdfium.PdfPage) -> str:
    return "\n".join(line.text for line in page_lines(page))


def page_blocks(page: pdfium.PdfPage) -> list[list[str]]:
    """把文字行分成段落區塊：行距明顯變大、回到上方（換欄）或水平位置不重疊時開始新區塊。"""
    blocks: list[list[str]] = []
    prev: TextLine | None = None
    for line in page_lines(page):
        height = max(prev.top - prev.bottom, 1.0) if prev else 0
        new_block = (prev is None
                     or prev.bottom - line.top > 0.6 * height          # 行距明顯變大（空一行）
                     or line.top > prev.top + 0.5 * height             # 位置往上：換欄或另一個區域
                     or line.left > prev.right or line.right < prev.left)
        if new_block:
            blocks.append([])
        blocks[-1].append(line.text)
        prev = line
    return blocks


@dataclass
class Glyph:
    char: str
    origin_x: float
    origin_y: float
    width: float
    size: float


def page_glyphs(page: pdfium.PdfPage) -> list[Glyph]:
    """頁面上實際繪製且可見的每個非空白字（不含 PDFium 自動補上的空白與換行）。

    連字（例如「ti」「fi」畫成一個字形）會被 PDFium 拆成多個字，但回報相同的起點與字框；
    同一文字物件中起點與字框完全相同的字視為同一個字形，只保留第一個，否則會被誤判為文字重疊。
    """
    tp = page.get_textpage()
    try:
        vis = _Visibility(page, tp)
        glyphs = []
        last = None
        x, y = ctypes.c_double(), ctypes.c_double()
        for i, ch in _chars(tp):
            if ch.isspace() or raw.FPDFText_IsGenerated(tp, i) == 1:
                continue
            box = tp.get_charbox(i)
            if not vis.visible(i, box):
                continue
            raw.FPDFText_GetCharOrigin(tp, i, x, y)
            key = (vis.object_key(i), x.value, y.value, *box)
            if key == last:
                continue
            last = key
            glyphs.append(Glyph(ch, x.value, y.value, box[2] - box[0], raw.FPDFText_GetFontSize(tp, i)))
        return glyphs
    finally:
        tp.close()


# ── 建立 PDF ──

def add_image_page(doc: pdfium.PdfDocument, width: float, height: float, *,
                   jpeg_path: Path | None = None, image=None) -> None:
    """新增一頁並以整頁放置圖片：JPEG 直接嵌入原始資料（不重新壓縮），其他圖片以無損 Flate 壓縮嵌入。"""
    page = doc.new_page(width, height)
    try:
        obj = pdfium.PdfImage.new(doc)
        if jpeg_path is not None:
            obj.load_jpeg(str(jpeg_path), inline=False)
        else:
            obj.set_bitmap(pdfium.PdfBitmap.from_pil(image))
        obj.set_matrix(pdfium.PdfMatrix().scale(width, height))
        page.insert_obj(obj)
        page.gen_content()
    finally:
        page.close()


def add_text_page(doc: pdfium.PdfDocument, text: str, width: float = 612, height: float = 792) -> None:
    """新增一頁，以標準字型 Helvetica 寫入一行 ASCII 文字（自我測試用）。"""
    page = doc.new_page(width, height)
    try:
        obj = raw.FPDFPageObj_NewTextObj(doc, b"Helvetica", ctypes.c_float(12))
        buf = ctypes.create_string_buffer((text + "\0").encode("utf-16-le"))
        raw.FPDFText_SetText(obj, ctypes.cast(buf, ctypes.POINTER(raw.FPDF_WCHAR)))
        raw.FPDFPageObj_Transform(obj, 1, 0, 0, 1, 72, height - 72)
        raw.FPDFPage_InsertObject(page, obj)
        page.gen_content()
    finally:
        page.close()


# ── 結構檢查 ──

_OBJ = re.compile(rb"(?<![\d.])(\d+)\s+(\d+)\s+obj\b")
_REF = re.compile(rb"(?<![\d./])(\d+)\s+(\d+)\s+R\b")
_STREAM = re.compile(rb"stream\r?\n.*?endstream", re.S)
_OBJSTM = re.compile(rb"(?<![\d.])\d+\s+\d+\s+obj\b(.*?)stream\r?\n(.*?)endstream", re.S)


def _missing_objects(data: bytes) -> list[int]:
    """被引用、但檔案中找不到定義的物件編號（直接掃描原始檔案，不依賴 xref）。

    物件可能壓縮在物件串流（/Type /ObjStm）中，因此會解壓縮物件串流，讀出其中定義與引用的物件。
    """
    defined = {int(m.group(1)) for m in _OBJ.finditer(data)}
    texts = [_STREAM.sub(b"", data)]          # 物件字典與 trailer（不含串流內容，頁面內容不是物件引用）
    for m in _OBJSTM.finditer(data):
        head, body = m.group(1), m.group(2)
        if not re.search(rb"/Type\s*/ObjStm", head):
            continue
        try:
            raw_body = zlib.decompressobj().decompress(body) if b"/FlateDecode" in head else body
            first = int(re.search(rb"/First\s+(\d+)", head).group(1))
        except Exception:
            continue
        nums = raw_body[:first].split()
        defined |= {int(x) for x in nums[0::2] if x.isdigit()}
        texts.append(raw_body[first:])
    referenced = {int(m.group(1)) for t in texts for m in _REF.finditer(t)}
    return sorted(referenced - defined - {0})


def structure_check(path: Path) -> tuple[bool, list[int]]:
    """回傳（檔案結構是否損壞而需要修復, 遺失的物件編號）。

    PDFium 與其他閱讀器會自動修復 xref 損壞的 PDF；修復後可能遺失頁面內容、圖片或字型物件，這類檔案
    能開啟，轉換結果卻會缺頁、空白或顯示錯誤，因此有遺失物件就必須視為損壞。結構完好（pypdf 嚴格模式
    可解析 xref 與 trailer）的 PDF 不做此檢查。加密的 PDF 無法解開物件串流，只標示為經過修復。
    """
    from pypdf import PdfReader
    from pypdf.errors import DependencyError

    pypdf_log = logging.getLogger("pypdf")
    level = pypdf_log.level
    pypdf_log.setLevel(logging.CRITICAL)     # 解析失敗的警告不印到日誌
    try:
        PdfReader(str(path), strict=True)
        return False, []
    except DependencyError:
        return False, []      # AES 加密需要額外套件才能解開，與結構是否完好無關（xref 已讀取成功）
    except Exception:
        pass
    finally:
        pypdf_log.setLevel(level)
    data = path.read_bytes()
    if b"/Encrypt" in data:
        return True, []
    return True, _missing_objects(data)


def library_version() -> str:
    return f"pypdfium2 {pdfium.PYPDFIUM_INFO} / PDFium {pdfium.PDFIUM_INFO.build}"
