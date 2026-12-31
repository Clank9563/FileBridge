"""測試用 PDF 工具：以 reportlab 產生、以 pypdf 讀取（皆為 BSD 授權）。

產品擷取文字與渲染用的是 PDFium（pypdfium2）；測試改用 pypdf 讀回，
讓「產生」、「轉換」與「檢查」不是同一套程式，避免同一個錯誤被自己驗證通過。
"""
from __future__ import annotations

import io
from pathlib import Path

import pypdf
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics, ttfonts
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

A4 = (595, 842)
FONTS = "C:/Windows/Fonts/"
_registered: set[str] = set()
_original_cmap = ttfonts.makeToUnicodeCMap


def _utf16_cmap(fontname, subset):
    """reportlab 把 U+FFFF 以上的字元（例如 emoji）寫成 5 位十六進位，不符合 PDF 規範，
    讀取端會讀不出這些字；改寫成 UTF-16BE（代理對），其餘內容不變。"""
    cmap = _original_cmap(fontname, subset)
    for v in subset:
        if v > 0xFFFF:
            cmap = cmap.replace("<%04X>\n" % v, "<%s>\n" % chr(v).encode("utf-16-be").hex().upper(), 1)
    return cmap


ttfonts.makeToUnicodeCMap = _utf16_cmap


def _font(name: str, file: str) -> str:
    if name not in _registered:
        pdfmetrics.registerFont(TTFont(name, FONTS + file, subfontIndex=0))
        _registered.add(name)
    return name


def _font_for(ch: str) -> str:
    """依字元挑選涵蓋它的字型：拉丁字母用內建 Helvetica，其餘用 Windows 內建字型。"""
    o = ord(ch)
    if o < 0x100:
        return "Helvetica"
    if 0xAC00 <= o <= 0xD7AF or 0x1100 <= o <= 0x11FF or 0x3130 <= o <= 0x318F:
        return _font("Malgun", "malgun.ttf")
    if o >= 0x1F000 or 0x2600 <= o <= 0x27BF:
        return _font("SegoeEmoji", "seguiemj.ttf")
    if 0x0590 <= o <= 0x08FF or 0x200B <= o <= 0x200F:
        return _font("Arial", "arial.ttf")
    return _font("YaHei", "msyh.ttc")


def _runs(text: str):
    run, font = "", None
    for ch in text:
        f = _font_for(ch)
        if run and f != font:
            yield font, run
            run = ""
        run, font = run + ch, f
    if run:
        yield font, run


def text_width(text: str, size: float) -> float:
    return sum(pdfmetrics.stringWidth(r, f, size) for f, r in _runs(text))


class PdfBuilder:
    """座標與一般 PDF 檢視相同：原點在頁面左上角、y 向下；文字的 (x, y) 是基線起點。"""

    def __init__(self):
        self._buf = io.BytesIO()
        self._c = canvas.Canvas(self._buf, pageCompression=1)
        self._started = False
        self.width, self.height = A4

    def new_page(self, width: float = A4[0], height: float = A4[1]) -> "PdfBuilder":
        if self._started:
            self._c.showPage()
        self._c.setPageSize((width, height))
        self.width, self.height, self._started = width, height, True
        return self

    def text(self, x: float, y: float, text: str, size: float = 11, lineheight: float = 1.2) -> "PdfBuilder":
        """可含換行；不同文字系統自動換用對應字型。"""
        for i, line in enumerate(text.split("\n")):
            cx = x
            for font, run in _runs(line):
                self._c.setFont(font, size)
                self._c.drawString(cx, self.height - (y + i * size * lineheight), run)
                cx += pdfmetrics.stringWidth(run, font, size)
        return self

    def wrapped(self, x: float, y: float, text: str, width: float, size: float = 11) -> "PdfBuilder":
        """在空白或「、」後換行，讓檢查用的詞組不會被拆開。"""
        tokens, cur = [], ""
        for ch in text:
            cur += ch
            if ch in " 、":
                tokens.append(cur)
                cur = ""
        tokens.append(cur)
        lines, line = [], ""
        for t in tokens:
            if line and text_width(line + t, size) > width:
                lines.append(line.rstrip())
                line = ""
            line += t
        lines.append(line)
        return self.text(x, y, "\n".join(lines), size, 1.4)

    def image(self, rect: tuple[float, float, float, float], source: bytes | str | Path) -> "PdfBuilder":
        x0, y0, x1, y1 = rect
        data = source if isinstance(source, bytes) else Path(source).read_bytes()
        self._c.drawImage(ImageReader(io.BytesIO(data)), x0, self.height - y1, x1 - x0, y1 - y0)
        return self

    def rect(self, rect: tuple[float, float, float, float], stroke=(0, 0, 0), fill=None) -> "PdfBuilder":
        x0, y0, x1, y1 = rect
        self._c.setStrokeColorRGB(*stroke)
        if fill is not None:
            self._c.setFillColorRGB(*fill)
        self._c.rect(x0, self.height - y1, x1 - x0, y1 - y0, stroke=1, fill=int(fill is not None))
        self._c.setFillColorRGB(0, 0, 0)
        return self

    def tobytes(self) -> bytes:
        if not self._started:
            self.new_page()
        self._c.showPage()       # reportlab 會略過沒有內容的頁面；明確結束最後一頁，空白頁才會保留
        self._c.save()
        return self._buf.getvalue()

    def save(self, path: Path | str, password: str | None = None) -> Path:
        data = self.tobytes()
        if password is not None:
            writer = pypdf.PdfWriter(clone_from=io.BytesIO(data))
            writer.encrypt(user_password=password, owner_password=password + "-owner", algorithm="RC4-128")
            buf = io.BytesIO()
            writer.write(buf)
            data = buf.getvalue()
        Path(path).write_bytes(data)
        return Path(path)


def text_pages(texts, path: Path | str, size: float = 11) -> Path:
    """每頁一段文字的簡單 PDF。"""
    b = PdfBuilder()
    for t in texts:
        b.new_page().text(72, 72, t, size)
    return b.save(path)


# ── 讀取 ──

def open_pdf(path: Path | str) -> pypdf.PdfReader:
    return pypdf.PdfReader(str(path))


def page_count(path: Path | str) -> int:
    return len(open_pdf(path).pages)


def page_text(page) -> str:
    return page.extract_text() or ""


def page_texts(path: Path | str) -> list[str]:
    return [page_text(p) for p in open_pdf(path).pages]


def page_size(page) -> tuple[float, float]:
    """畫面上看到的頁面寬高（已套用頁面旋轉）。"""
    w, h = float(page.mediabox.width), float(page.mediabox.height)
    return (h, w) if (page.get("/Rotate", 0) or 0) % 180 else (w, h)


def image_count(page) -> int:
    return len(page.images)


def total_images(path: Path | str) -> int:
    return sum(image_count(p) for p in open_pdf(path).pages)


def link_uris(page) -> list[str]:
    uris = []
    for ref in page.get("/Annots", None) or []:
        annot = ref.get_object()
        action = annot.get("/A")
        if annot.get("/Subtype") == "/Link" and action is not None and "/URI" in action:
            uris.append(str(action["/URI"]))
    return uris


def image_matrices(page) -> list[tuple[float, ...]]:
    """頁面內容中每次繪製圖片（Do）時生效的座標矩陣 [a b c d e f]，依 q / Q 處理堆疊。"""
    from pypdf.generic import ContentStream

    def mul(m, n):
        a, b, c, d, e, f = m
        A, B, C, D, E, F = n
        return (a * A + b * C, a * B + b * D, c * A + d * C, c * B + d * D, e * A + f * C + E, e * B + f * D + F)

    ctm, stack, found = (1, 0, 0, 1, 0, 0), [], []
    for operands, op in ContentStream(page.get_contents(), page.pdf).operations:
        if op == b"q":
            stack.append(ctm)
        elif op == b"Q":
            ctm = stack.pop()
        elif op == b"cm":
            ctm = mul(tuple(float(v) for v in operands), ctm)
        elif op == b"Do":
            found.append(ctm)
    return found


def text_origins(page) -> list[tuple[float, float, str]]:
    """每一段繪製文字（Tj／TJ）的起點座標與內容，以 pypdf 讀取（不經過產品使用的 PDFium）。"""
    origins = []

    def visit(text, cm, tm, font_dict, font_size):
        if text.strip():
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            origins.append((x, y, text))

    page.extract_text(visitor_text=visit)
    return origins


def stacked_text(path: Path | str, tolerance: float = 0.5) -> list[tuple[str, str]]:
    """起點幾乎相同、內容卻不同的文字段落（文字疊印在同一位置）。"""
    found = []
    for page in open_pdf(path).pages:
        seen: dict[tuple[int, int], str] = {}
        for x, y, text in text_origins(page):
            key = (round(x / tolerance), round(y / tolerance))
            if key in seen and seen[key].strip() != text.strip():
                found.append((seen[key], text))
            seen.setdefault(key, text)
    return found
