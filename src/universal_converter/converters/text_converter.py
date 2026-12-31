"""文字類轉換器：MD、TXT、HTML、CSV 作為來源。

- TextMarkupConverter：TXT → HTML / MD、MD → HTML、CSV → HTML / MD（不經 LibreOffice）。
- MarkupViaLibreOfficeConverter：MD / HTML → PDF / DOCX / TXT、TXT → PDF / DOCX、HTML → MD。
- CsvToXlsxConverter：CSV → XLSX（openpyxl）。
- CsvToPdfConverter：CSV → 暫存 XLSX → PDF（LibreOffice，並比對內容是否被截斷）。

安全：已實測 LibreOffice 轉換 HTML 時會自動連網下載 CSS、背景圖與圖片，並會嵌入 file:/// 指向的本機
圖片。因此所有 HTML（含 Markdown 內嵌的 HTML）一律先經 sanitize_html 白名單清理：只保留文件結構標籤，
圖片只保留內嵌的 data: 圖片，移除指令碼、樣式、框架、表單與所有其他可能載入資源的內容。
"""
from __future__ import annotations

import csv
import html as html_lib
import io
import re
import shutil
import tempfile
import unicodedata
from pathlib import Path

from universal_converter.config.limits import DEFAULT_LIMITS, Limits
from universal_converter.core.base_converter import BaseConverter
from universal_converter.models.capability import Engine
from universal_converter.models.enums import DocFormat as F, ErrorCode
from universal_converter.models.errors import ConverterError
from universal_converter.utils.markdown_escape import escape_inline, escape_line
from universal_converter.utils.text_encoding import decode_text
from universal_converter.validators.content_integrity import MSG_XLSX_CLIPPED, xlsx_text_missing_in_pdf
from universal_converter.validators.format_detector import detect_format

# sane_lists：清單類型改變（- 與 1.）時分成不同清單，與 CommonMark / GitHub 行為一致
MD_EXTENSIONS = ["tables", "fenced_code", "sane_lists"]
MSG_EMPTY = "文件沒有任何可轉換的文字內容，轉換結果會是空白檔案，因此不執行轉換。"


# ── 讀取 ──

def read_text(path: Path) -> str:
    text, _ = decode_text(path.read_bytes())
    return text.replace("\r\n", "\n").replace("\r", "\n")


def check_text_source(path: Path, source: F) -> None:
    det = detect_format(path)
    if not det.is_text:
        raise ConverterError(ErrorCode.INVALID_FILE, "檔案內容不是文字檔。", str(det))
    if not read_text(path).strip():
        raise ConverterError(ErrorCode.CONVERSION_FAILED, MSG_EMPTY)


def parse_csv(text: str) -> list[list[str]]:
    """與輸入驗證相同的分隔符號判斷；略過完全空白的行。

    已實測：csv.Sniffer 常把 doublequote 判為 False，使標準 CSV 中以 "" 表示的引號被讀成多餘引號。
    因此只採用它判斷的分隔符號，其餘一律依標準 CSV（RFC 4180）規則解析。
    """
    try:
        delimiter = csv.Sniffer().sniff(text[:65536], delimiters=",;\t|").delimiter
    except csv.Error:
        delimiter = ","
    try:
        rows = [r for r in csv.reader(io.StringIO(text), delimiter=delimiter) if r]
    except csv.Error as exc:
        raise ConverterError(ErrorCode.CORRUPTED_FILE, "CSV 格式錯誤，無法解析。", str(exc)) from exc
    if not any(c.strip() for r in rows for c in r):
        raise ConverterError(ErrorCode.CONVERSION_FAILED, MSG_EMPTY)
    width = max(len(r) for r in rows)
    return [r + [""] * (width - len(r)) for r in rows]


# ── HTML 白名單清理 ──

_REMOVE_WITH_CONTENT = {
    "script", "style", "iframe", "frame", "frameset", "object", "embed", "applet", "noscript", "template",
    "svg", "math", "canvas", "video", "audio", "source", "track", "map", "area", "input", "select",
    "textarea", "link", "meta", "base", "head", "title", "param", "portal",
}
_ALLOWED = {
    "h1", "h2", "h3", "h4", "h5", "h6", "p", "br", "hr", "div", "span", "section", "article", "header",
    "footer", "main", "nav", "aside", "blockquote", "pre", "code", "kbd", "samp", "var", "b", "strong",
    "i", "em", "u", "s", "strike", "del", "ins", "sub", "sup", "small", "mark", "ul", "ol", "li", "dl",
    "dt", "dd", "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption", "colgroup", "col", "a",
    "img", "figure", "figcaption", "abbr", "cite", "q", "time", "address",
}
_ALLOWED_ATTRS = {
    "a": {"href", "title"}, "img": {"src", "alt", "width", "height"},
    "td": {"colspan", "rowspan"}, "th": {"colspan", "rowspan"}, "ol": {"start", "type"}, "li": {"value"},
    "table": {"border"}, "col": {"span"}, "colgroup": {"span"},
}
_SAFE_HREF = re.compile(r"^\s*(https?:|mailto:|#)", re.IGNORECASE)
_DATA_IMAGE = re.compile(r"^data:image/(png|jpeg|jpg|gif|webp|bmp);base64,", re.IGNORECASE)


def sanitize_html(markup: str) -> tuple[str, str]:
    """回傳（清理後的 body 內容, 標題）。"""
    from bs4 import BeautifulSoup, Comment, Declaration, Doctype, ProcessingInstruction
    from bs4.element import CData

    soup = BeautifulSoup(markup, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    root = soup.body or soup
    for node in root.find_all(string=lambda s: isinstance(s, (Comment, CData, Declaration, Doctype,
                                                              ProcessingInstruction))):
        node.extract()   # 含 IE 條件註解中可能夾帶的資源
    for tag in list(root.find_all(True)):
        if tag.decomposed:
            continue
        name = tag.name.lower()
        if name in _REMOVE_WITH_CONTENT:
            tag.decompose()
            continue
        if name not in _ALLOWED:
            tag.unwrap()
            continue
        allowed = _ALLOWED_ATTRS.get(name, set())
        tag.attrs = {k: v for k, v in tag.attrs.items() if k.lower() in allowed}
        if name == "a" and not _SAFE_HREF.match(str(tag.get("href", ""))):
            tag.attrs.pop("href", None)
        if name == "img" and not _DATA_IMAGE.match(str(tag.get("src", ""))):
            tag.decompose()
    body = "".join(str(c) for c in root.contents) if root is not soup else str(root)
    return body, title


_CSS = ("body{font-family:'Microsoft JhengHei','Noto Sans CJK TC',sans-serif;line-height:1.6;margin:2em;}"
        "table{border-collapse:collapse;}th,td{border:1px solid #999;padding:4px 8px;vertical-align:top;}"
        "pre{white-space:pre-wrap;}pre.txt{font-family:inherit;}")


def html_document(body: str, title: str, css: bool = True) -> str:
    style = f"<style>{_CSS}</style>" if css else ""
    return (f'<!DOCTYPE html>\n<html><head><meta charset="utf-8"><title>{html_lib.escape(title)}</title>'
            f"{style}</head>\n<body>\n{body}\n</body></html>\n")


def _bordered(body: str) -> str:
    """LibreOffice 匯入 HTML 不套用 CSS 框線；中介檔中自行產生的表格加上 border 屬性。"""
    return body.replace("<table>", '<table border="1" cellpadding="4">')


# ── 各來源 → HTML（body, 標題） ──

def markdown_body(text: str) -> str:
    import markdown
    body, _ = sanitize_html(markdown.markdown(text, extensions=MD_EXTENSIONS))
    return body


def txt_body(text: str) -> str:
    return f'<pre class="txt">{html_lib.escape(text.rstrip())}</pre>'


def csv_body(rows: list[list[str]]) -> str:
    def cells(row, tag):
        return "".join(f"<{tag}>{html_lib.escape(c).replace(chr(10), '<br>')}</{tag}>" for c in row)
    head = f"<thead><tr>{cells(rows[0], 'th')}</tr></thead>"
    body = "".join(f"<tr>{cells(r, 'td')}</tr>" for r in rows[1:])
    return f"<table>{head}<tbody>{body}</tbody></table>"


def _first_heading(body: str) -> str:
    m = re.search(r"<h1[^>]*>(.*?)</h1>", body, re.DOTALL)
    return html_lib.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip() if m else ""


def source_to_html(path: Path, source: F) -> tuple[str, str]:
    """回傳（body, 標題）；body 已經過白名單清理或由本程式產生。"""
    text = read_text(path)
    if source == F.MD:
        body = markdown_body(text)
        return body, _first_heading(body) or path.stem
    if source == F.HTML:
        body, title = sanitize_html(text)
        return body, title or path.stem
    if source == F.TXT:
        return txt_body(text), path.stem
    if source == F.CSV:
        return csv_body(parse_csv(text)), path.stem
    raise ConverterError(ErrorCode.INTERNAL_ERROR, f"不支援的來源 {source}")


def _has_visible_content(body: str) -> bool:
    return bool(re.sub(r"<[^>]+>|&nbsp;|\s", "", body)) or "<img" in body


# ── 不經 LibreOffice 的轉換 ──

def txt_to_markdown(text: str) -> str:
    """每行逸出 Markdown 語法；行內換行改為硬換行，空行分段。"""
    paragraphs = [p for p in re.split(r"\n\s*\n", text.strip("\n")) if p.strip()]
    out = []
    for para in paragraphs:
        lines = [escape_line(line) for line in para.split("\n") if line.strip()]
        out.append("  \n".join(lines))
    return "\n\n".join(out) + "\n"


def csv_to_markdown(rows: list[list[str]]) -> str:
    def row(cells):
        return "| " + " | ".join(escape_inline(c.strip()).replace("\n", "<br>") for c in cells) + " |"
    lines = [row(rows[0]), "| " + " | ".join("---" for _ in rows[0]) + " |"]
    lines += [row(r) for r in rows[1:]]
    return "\n".join(lines) + "\n"


class TextMarkupConverter(BaseConverter):
    name = "text-markup"
    engines = (Engine.MARKDOWN, Engine.BS4)

    def get_capabilities(self):
        return {(F.TXT, F.HTML), (F.TXT, F.MD), (F.MD, F.HTML), (F.CSV, F.HTML), (F.CSV, F.MD)}

    def validate_input(self, source_path, source):
        check_text_source(source_path, source)

    def convert(self, source_path, output_path, source, target):
        if target == F.HTML:
            body, title = source_to_html(source_path, source)
            if not _has_visible_content(body):
                raise ConverterError(ErrorCode.CONVERSION_FAILED, MSG_EMPTY)
            content = html_document(body, title)
        elif source == F.TXT:
            content = txt_to_markdown(read_text(source_path))
        else:
            content = csv_to_markdown(parse_csv(read_text(source_path)))
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(content, encoding="utf-8", newline="\n")
        return [output_path]


# ── 經 LibreOffice 的轉換 ──

_LO_TARGETS = {
    F.PDF: ("pdf:writer_pdf_Export", "pdf"),
    F.DOCX: ("docx:MS Word 2007 XML", "docx"),
    F.TXT: ("txt:Text (encoded):UTF8", "txt"),
}
_TXT_INFILTER = "Text (encoded):UTF8"


class _LibreOfficeTextBase(BaseConverter):
    def __init__(self, engine=None, limits: Limits = DEFAULT_LIMITS):
        self._engine = engine
        self.limits = limits

    @property
    def engine(self):
        from universal_converter.converters.office_converter import shared_engine
        return self._engine or shared_engine()

    def validate_input(self, source_path, source):
        check_text_source(source_path, source)

    def _lo_convert(self, src: Path, convert_to: str, ext: str, dest: Path, infilter: str | None = None) -> Path:
        tmp = self.engine.convert(src, convert_to, ext, self.limits.libreoffice_timeout, infilter)
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(tmp, dest)
        finally:
            self.engine.discard(tmp)
        return dest


class MarkupViaLibreOfficeConverter(_LibreOfficeTextBase):
    name = "markup-via-libreoffice"
    engines = (Engine.LIBREOFFICE, Engine.MARKDOWN, Engine.BS4, Engine.PYTHON_DOCX)

    def get_capabilities(self):
        return {(F.MD, F.PDF), (F.MD, F.DOCX), (F.MD, F.TXT),
                (F.HTML, F.PDF), (F.HTML, F.DOCX), (F.HTML, F.TXT), (F.HTML, F.MD),
                (F.TXT, F.PDF), (F.TXT, F.DOCX)}

    def convert(self, source_path, output_path, source, target):
        # 中介檔放在任務暫存目錄內的獨立子資料夾，不與輸出檔混在一起
        output_path.parent.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="_mid_", dir=output_path.parent))
        try:
            if source == F.TXT:
                mid = work / "source.txt"
                # 已實測：LF 換行會被當成段落內換行（整份變成一個段落），必須用 CRLF
                mid.write_text(read_text(source_path), encoding="utf-8", newline="\r\n")
                infilter = _TXT_INFILTER    # 已實測：保留縮排、Tab 與連續空白
            else:
                body, title = source_to_html(source_path, source)
                if not _has_visible_content(body):
                    raise ConverterError(ErrorCode.CONVERSION_FAILED, MSG_EMPTY)
                mid = work / "source.html"
                mid.write_text(html_document(_bordered(body), title, css=False), encoding="utf-8")
                infilter = None
            if target == F.MD:   # HTML → DOCX → 既有且已驗證的 DOCX → MD
                from universal_converter.converters.office_converter import DocxToMarkdownConverter
                docx_path = self._lo_convert(mid, *_LO_TARGETS[F.DOCX], work / "mid.docx", infilter)
                return DocxToMarkdownConverter().convert(docx_path, output_path, F.DOCX, F.MD)
            return [self._lo_convert(mid, *_LO_TARGETS[target], output_path, infilter)]
        finally:
            shutil.rmtree(work, ignore_errors=True)


# ── CSV → XLSX / PDF ──

EXCEL_MAX_ROWS, EXCEL_MAX_COLS, EXCEL_MAX_CELL = 1_048_576, 16_384, 32_767
_INT = re.compile(r"^-?(0|[1-9]\d{0,14})$")
_DEC = re.compile(r"^-?(0|[1-9]\d*)\.\d+$")


def typed_value(s: str):
    """只在能精確保留原字面時轉為數值；其餘（前導零、過長數字、日期、百分比…）一律保留為文字。"""
    if s == "-0":
        return s
    if _INT.match(s):
        return int(s)
    # 小數末位為 0（例如 3.0）存入 Excel 後會變成 3，不再是原字面，因此保留為文字（Phase 10 端對端測試發現）
    if (_DEC.match(s) and not s.endswith("0") and len(s.replace("-", "").replace(".", "")) <= 15
            and repr(float(s)) == s):
        return float(s)
    return s


def _display_width(s: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in s)


def build_workbook(rows: list[list[str]], dest: Path, sheet_title: str, as_text: bool, for_print: bool) -> None:
    import openpyxl
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.utils import get_column_letter

    if len(rows) > EXCEL_MAX_ROWS or len(rows[0]) > EXCEL_MAX_COLS:
        raise ConverterError(ErrorCode.CONVERSION_FAILED,
                             f"CSV 有 {len(rows):,} 列、{len(rows[0]):,} 欄，超過 Excel 上限"
                             f"（{EXCEL_MAX_ROWS:,} 列、{EXCEL_MAX_COLS:,} 欄）。")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = re.sub(r"[\[\]:*?/\\]", "_", sheet_title)[:31].strip("'") or "Sheet1"
    widths = [0] * len(rows[0])
    for r, row in enumerate(rows, start=1):
        for c, s in enumerate(row, start=1):
            if ILLEGAL_CHARACTERS_RE.search(s):
                raise ConverterError(ErrorCode.CONVERSION_FAILED,
                                     f"第 {r} 列第 {c} 欄含有 Excel 不允許的控制字元，請先移除後再轉換。")
            if len(s) > EXCEL_MAX_CELL:
                raise ConverterError(ErrorCode.CONVERSION_FAILED,
                                     f"第 {r} 列第 {c} 欄超過 Excel 單一儲存格 {EXCEL_MAX_CELL:,} 字元上限。")
            if s == "":
                continue
            cell = ws.cell(r, c, s if as_text else typed_value(s))
            if isinstance(cell.value, str):
                cell.data_type = "s"   # 以 = 開頭的內容保留為文字，不當作公式（避免 CSV 公式注入）
            widths[c - 1] = max(widths[c - 1], max(_display_width(x) for x in s.split("\n")))
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = min(max(w, 4) + 2, 60)
    if for_print:
        from openpyxl.styles import Alignment
        for row in ws.iter_rows():
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        if sum(min(max(w, 4) + 2, 60) for w in widths) > 90:
            ws.page_setup.orientation = "landscape"
        ws.print_options.gridLines = True
        ws.print_title_rows = "1:1"
    dest.parent.mkdir(parents=True, exist_ok=True)
    wb.save(dest)


class CsvToXlsxConverter(BaseConverter):
    name = "csv-to-xlsx"
    engines = (Engine.OPENPYXL,)

    def get_capabilities(self):
        return {(F.CSV, F.XLSX)}

    def validate_input(self, source_path, source):
        check_text_source(source_path, source)

    def convert(self, source_path, output_path, source, target):
        rows = parse_csv(read_text(source_path))
        build_workbook(rows, output_path, source_path.stem, as_text=False, for_print=False)
        return [output_path]


class CsvToPdfConverter(_LibreOfficeTextBase):
    name = "csv-to-pdf"
    engines = (Engine.LIBREOFFICE, Engine.OPENPYXL)

    def get_capabilities(self):
        return {(F.CSV, F.PDF)}

    def convert(self, source_path, output_path, source, target):
        output_path.parent.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="_mid_", dir=output_path.parent))
        try:
            rows = parse_csv(read_text(source_path))
            mid = work / "source.xlsx"
            # 全部以文字儲存：避免欄寬不足時數值顯示成 ###，且每個儲存格都能被內容比對檢查
            build_workbook(rows, mid, source_path.stem, as_text=True, for_print=True)
            pdf = self._lo_convert(mid, "pdf", "pdf", work / "out.pdf")
            missing = xlsx_text_missing_in_pdf(mid, pdf)
            if missing:
                raise ConverterError(ErrorCode.VALIDATION_FAILED,
                                     MSG_XLSX_CLIPPED.format(sample=missing[0][:40]), repr(missing))
            output_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(pdf, output_path)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        return [output_path]
