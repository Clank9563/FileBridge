"""Office 文件轉換器。

- LibreOfficeConverter：DOCX / DOC / XLSX / PPTX / PPT → PDF、DOC → DOCX、PPT → PPTX、
  DOCX / DOC → HTML / TXT、XLSX → HTML。
- XlsxToCsvConverter：XLSX → CSV（LibreOffice 重新計算公式，每個工作表一個檔案）。
- DocxToMarkdownConverter：DOCX → MD（python-docx，保留標題、清單、表格、粗斜體、連結）。
- PptxToTextConverter：PPTX → TXT（python-pptx，依投影片輸出文字與備忘稿）。
"""
from __future__ import annotations

import atexit
import re
import shutil
import threading
from pathlib import Path

from universal_converter.config.limits import DEFAULT_LIMITS, Limits
from universal_converter.core.base_converter import BaseConverter
from universal_converter.engines.libreoffice_engine import LibreOfficeEngine
from universal_converter.models.capability import Engine
from universal_converter.models.enums import DocFormat as F, ErrorCode
from universal_converter.models.errors import ConverterError
from universal_converter.utils.markdown_escape import escape_inline, escape_line_start
from universal_converter.validators.content_integrity import MSG_XLSX_CLIPPED, xlsx_text_missing_in_pdf
from universal_converter.validators.format_detector import detect_format

# ── 共用 LibreOffice 引擎（第一次轉換時才啟動，程式結束時清理） ──

_shared_engine: LibreOfficeEngine | None = None
_shared_lock = threading.Lock()


def shared_engine() -> LibreOfficeEngine:
    global _shared_engine
    with _shared_lock:
        if _shared_engine is None:
            from universal_converter.utils.environment import find_libreoffice
            soffice = find_libreoffice()
            if soffice is None:
                raise ConverterError(ErrorCode.ENGINE_NOT_AVAILABLE, "找不到 LibreOffice，無法執行此轉換。")
            _shared_engine = LibreOfficeEngine(soffice, pool_size=2)
            atexit.register(_shared_engine.close)
        return _shared_engine


def check_source(path: Path, source: F) -> None:
    """轉換前再次確認實際格式；加密的 OOXML 不交給 LibreOffice（避免無法預期的行為）。"""
    det = detect_format(path)
    if det.encrypted_ooxml:
        raise ConverterError(ErrorCode.PASSWORD_PROTECTED, "文件受密碼保護，請先移除密碼後再轉換。")
    if det.format != source:
        raise ConverterError(ErrorCode.INVALID_FILE, f"檔案內容不是 {source.value.upper()} 格式。", str(det))


class _LibreOfficeBase(BaseConverter):
    engines = (Engine.LIBREOFFICE,)

    def __init__(self, engine: LibreOfficeEngine | None = None, limits: Limits = DEFAULT_LIMITS):
        self._engine = engine
        self.limits = limits

    @property
    def engine(self) -> LibreOfficeEngine:
        return self._engine or shared_engine()

    def validate_input(self, source_path, source):
        check_source(source_path, source)


# --convert-to 參數；HTML 以 EmbedImages 將圖片內嵌為 data URI，輸出為單一檔案
_WRITER_HTML = "html:HTML (StarWriter):EmbedImages"
_WRITER_TXT = "txt:Text (encoded):UTF8"
LIBREOFFICE_FILTERS: dict[tuple[F, F], str] = {
    **{(s, F.PDF): "pdf" for s in (F.DOCX, F.DOC, F.XLSX, F.PPTX, F.PPT)},
    (F.DOC, F.DOCX): 'docx:MS Word 2007 XML',
    (F.PPT, F.PPTX): 'pptx:Impress MS PowerPoint 2007 XML',
    (F.DOCX, F.HTML): _WRITER_HTML, (F.DOC, F.HTML): _WRITER_HTML,
    (F.DOCX, F.TXT): _WRITER_TXT, (F.DOC, F.TXT): _WRITER_TXT,
    (F.XLSX, F.HTML): "html:HTML (StarCalc):EmbedImages",
}


_UNSAFE_URL = re.compile(r"^\s*(javascript|vbscript|file|data:text)", re.IGNORECASE)


def neutralize_html(path: Path) -> None:
    """LibreOffice 匯出的 HTML 會保留來源的 javascript: 超連結（Phase 11 實測）：移除可執行內容，連結文字保留。

    移除 <script>、on* 事件屬性，以及 href / src 為 javascript: / vbscript: / file: / data:text 的網址；
    內嵌的 data:image 圖片不受影響。
    """
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    for tag in soup.find_all("script"):
        tag.decompose()
    for tag in soup.find_all(True):
        for attr in list(tag.attrs):
            value = tag.attrs[attr]
            if attr.lower().startswith("on") or (
                    attr.lower() in ("href", "src", "action", "formaction")
                    and isinstance(value, str) and _UNSAFE_URL.match(value)):
                del tag.attrs[attr]
    path.write_text(str(soup), encoding="utf-8")


class LibreOfficeConverter(_LibreOfficeBase):
    name = "libreoffice"
    # openpyxl 用於 XLSX → PDF 的內容比對；BeautifulSoup 用於清除 HTML 輸出中的可執行內容
    engines = (Engine.LIBREOFFICE, Engine.OPENPYXL, Engine.BS4)

    def get_capabilities(self):
        return set(LIBREOFFICE_FILTERS)

    def convert(self, source_path, output_path, source, target):
        tmp = self.engine.convert(source_path, LIBREOFFICE_FILTERS[(source, target)], target.value,
                                  self.limits.libreoffice_timeout, source_ext=f".{source.value}")
        try:
            if (source, target) == (F.XLSX, F.PDF):
                # 已實測：超出頁面寬度的儲存格文字會被直接截斷，LibreOffice 不會回報
                missing = xlsx_text_missing_in_pdf(source_path, tmp)
                if missing:
                    raise ConverterError(ErrorCode.VALIDATION_FAILED,
                                         MSG_XLSX_CLIPPED.format(sample=missing[0][:40]), repr(missing))
            if target == F.HTML:
                neutralize_html(tmp)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(tmp, output_path)
        finally:
            self.engine.discard(tmp)
        return [output_path]


# ── XLSX → CSV ──

# Excel 允許、但 Windows 檔名不允許的字元；LibreOffice 以工作表名稱命名 CSV，遇到時會整批靜默失敗
_BAD_SHEET_CHARS = re.compile(r'[<>"|]')
_BAD_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# 欄位分隔 44(,)、文字引號 34(")、字元集 76(UTF-8)、從第 1 列開始、…、匯出全部工作表(-1)、加上 BOM(true)
_CSV_FILTER = "csv:Text - txt - csv (StarCalc):44,34,76,1,,0,false,true,false,false,false,-1,false,true"
MSG_ALL_SHEETS_EMPTY = "所有工作表都沒有資料，轉換結果會是空白檔案，因此不執行轉換。"


def sheet_names(path: Path) -> list[str]:
    import openpyxl
    with path.open("rb") as fh:  # openpyxl 會依副檔名拒檔，傳檔案物件可避開
        wb = openpyxl.load_workbook(fh, read_only=True)
        try:
            return list(wb.sheetnames)
        finally:
            wb.close()


def safe_filename_part(name: str) -> str:
    cleaned = _BAD_FILENAME_CHARS.sub("_", name).strip().rstrip(".")
    return cleaned or "sheet"


class XlsxToCsvConverter(_LibreOfficeBase):
    name = "xlsx-to-csv"
    engines = (Engine.LIBREOFFICE, Engine.OPENPYXL)

    def get_capabilities(self):
        return {(F.XLSX, F.CSV)}

    def validate_input(self, source_path, source):
        check_source(source_path, source)
        bad = [n for n in sheet_names(source_path) if _BAD_SHEET_CHARS.search(n)]
        if bad:
            raise ConverterError(
                ErrorCode.CONVERSION_FAILED,
                f"工作表名稱「{bad[0]}」含有 Windows 檔名不允許的字元（< > \" |），"
                "請先在 Excel 中重新命名此工作表後再轉換。")

    def convert(self, source_path, output_path, source, target):
        self.validate_input(source_path, source)
        names = sheet_names(source_path)
        files = self.engine.convert_multi(source_path, _CSV_FILTER, self.limits.libreoffice_timeout,
                                          source_ext=f".{source.value}")
        try:
            by_sheet = {f.stem.removeprefix("input-"): f for f in files}
            missing = [n for n in names if n not in by_sheet]
            if missing or len(files) != len(names):
                raise ConverterError(ErrorCode.CONVERSION_FAILED, "部分工作表沒有成功轉出，已中止轉換。",
                                     f"sheets={names} files={[f.name for f in files]}")
            non_empty = [n for n in names if by_sheet[n].read_bytes().decode("utf-8-sig").strip()]
            if not non_empty:
                raise ConverterError(ErrorCode.CONVERSION_FAILED, MSG_ALL_SHEETS_EMPTY)
            if len(non_empty) == 1:
                targets = [output_path]
            else:
                folder = output_path.parent / output_path.stem
                used: set[str] = set()
                targets = []
                for n in non_empty:
                    base = f"{output_path.stem}_{safe_filename_part(n)}"
                    name, i = base, 2
                    while name.lower() in used:  # 清理後可能撞名
                        name, i = f"{base}_{i}", i + 1
                    used.add(name.lower())
                    targets.append(folder / f"{name}.csv")
            targets[0].parent.mkdir(parents=True, exist_ok=True)
            for n, dst in zip(non_empty, targets):
                shutil.move(by_sheet[n], dst)
        finally:
            self.engine.discard(files[0])
        return targets


# ── DOCX → Markdown ──

class DocxToMarkdownConverter(BaseConverter):
    name = "docx-to-markdown"
    engines = (Engine.PYTHON_DOCX,)

    def get_capabilities(self):
        return {(F.DOCX, F.MD)}

    def validate_input(self, source_path, source):
        check_source(source_path, source)

    def convert(self, source_path, output_path, source, target):
        import docx
        d = docx.Document(str(source_path))
        blocks: list[str] = []
        prev_kind = None
        for item in d.iter_inner_content():
            block = self._block(item, d)
            if not block:
                continue
            kind = _list_kind(block)
            if kind and prev_kind and kind != prev_kind:
                blocks.append("<!-- -->")  # 相鄰的項目清單與編號清單需分隔，否則會被合併成同一個清單
            blocks.append(block)
            prev_kind = kind
        if not blocks:
            raise ConverterError(ErrorCode.CONVERSION_FAILED, "文件沒有任何文字內容，轉換結果會是空白檔案，因此不執行轉換。")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text("\n\n".join(blocks) + "\n", encoding="utf-8", newline="\n")
        return [output_path]

    def _block(self, item, d) -> str:
        from docx.table import Table
        return self._table(item) if isinstance(item, Table) else self._paragraph(item, d)

    # 段落
    def _paragraph(self, p, d) -> str:
        text = self._inline(p)
        if not text.strip():
            return ""
        style = (p.style.name if p.style is not None else "") or ""
        if style == "Title":
            return "# " + text.strip().replace("  \n", " ")
        m = re.fullmatch(r"Heading (\d)", style)
        if m:
            return "#" * min(int(m.group(1)), 6) + " " + text.strip().replace("  \n", " ")
        lst = self._list_marker(p, d, style)
        lines = text.split("  \n")
        lines = [escape_line_start(ln) for ln in lines]
        if lst:
            marker, level = lst
            indent = "    " * level
            return indent + marker + " " + ("  \n" + indent + "    ").join(lines)
        return "  \n".join(lines)

    @staticmethod
    def _list_marker(p, d, style: str) -> tuple[str, int] | None:
        if style.startswith("List Bullet"):
            return "-", 0
        if style.startswith("List Number"):
            return "1.", 0
        ppr = p._p.pPr
        if ppr is None or ppr.numPr is None or ppr.numPr.numId is None:
            return None
        num_id = ppr.numPr.numId.val
        level = ppr.numPr.ilvl.val if ppr.numPr.ilvl is not None else 0
        fmt = "bullet"
        try:
            numbering = d.part.numbering_part.element
            abs_ids = numbering.xpath(f'./w:num[@w:numId="{num_id}"]/w:abstractNumId/@w:val')
            if abs_ids:
                fmts = numbering.xpath(
                    f'./w:abstractNum[@w:abstractNumId="{abs_ids[0]}"]/w:lvl[@w:ilvl="{level}"]/w:numFmt/@w:val')
                fmt = fmts[0] if fmts else fmt
        except (KeyError, NotImplementedError):  # 沒有 numbering part
            pass
        return ("-" if fmt in ("bullet", "none") else "1."), min(level, 8)

    def _inline(self, p) -> str:
        from docx.text.hyperlink import Hyperlink
        parts: list[str] = []
        pending: list[tuple[str, bool, bool]] = []  # 合併相鄰且格式相同的 run

        def flush():
            for txt, bold, italic in pending:
                parts.append(_emphasize(escape_inline(txt), bold, italic))
            pending.clear()

        for item in p.iter_inner_content():
            if isinstance(item, Hyperlink):
                flush()
                label = escape_inline(item.text)
                url = item.url or ""
                if label.strip() and re.match(r"(?i)(https?:|mailto:)", url):
                    url = url.replace(" ", "%20").replace("(", "%28").replace(")", "%29")
                    parts.append(f"[{label}]({url})")
                else:
                    parts.append(label)
                continue
            txt = item.text
            if not txt:
                continue
            key = (_run_format(item, "bold"), _run_format(item, "italic"))
            if pending and (pending[-1][1], pending[-1][2]) == key:
                pending[-1] = (pending[-1][0] + txt, *key)
            else:
                pending.append((txt, *key))
        flush()
        return "".join(parts).replace("\n", "  \n")

    # 表格
    @staticmethod
    def _table(t) -> str:
        rows = []
        for row in t.rows:
            rows.append([escape_inline(c.text.strip()).replace("\n", "<br>") for c in row.cells])
        rows = [r for r in rows if r]
        if not rows or not any(any(c for c in r) for r in rows):
            return ""
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        lines = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * width]
        lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
        return "\n".join(lines)


def _list_kind(block: str) -> str | None:
    """清單區塊的種類：'-' 項目清單、'1.' 編號清單；其他區塊為 None。"""
    m = re.match(r" *(-|1\.) ", block)
    return m.group(1) if m else None


def _run_format(run, attr: str) -> bool:
    """直接格式優先；未設定時沿字元樣式繼承鏈查找（例如 LibreOffice 以「Strong」樣式表示 <strong>）。"""
    value = getattr(run, attr)
    style = run.style
    while value is None and style is not None:
        value = getattr(style.font, attr)
        style = style.base_style
    return bool(value)


def _emphasize(text: str, bold: bool, italic: bool) -> str:
    """加上粗體／斜體標記；空白移到標記外，否則 Markdown 不會辨識。"""
    if not (bold or italic) or not text.strip():
        return text
    mark = ("**" if bold else "") + ("*" if italic else "")
    lead = text[: len(text) - len(text.lstrip())]
    trail = text[len(text.rstrip()):]
    return f"{lead}{mark}{text.strip()}{mark[::-1]}{trail}"


# ── PPTX → TXT ──

class PptxToTextConverter(BaseConverter):
    name = "pptx-to-text"
    engines = (Engine.PYTHON_PPTX,)

    def get_capabilities(self):
        return {(F.PPTX, F.TXT)}

    def validate_input(self, source_path, source):
        check_source(source_path, source)

    def convert(self, source_path, output_path, source, target):
        import pptx
        prs = pptx.Presentation(str(source_path))
        sections, has_text = [], False
        for i, slide in enumerate(prs.slides, 1):
            hidden = "（隱藏投影片）" if slide._element.get("show") == "0" else ""
            lines = [f"===== 第 {i} 張投影片{hidden} ====="]
            body = [t for shape in _reading_order(slide.shapes) for t in _shape_text(shape)]
            notes = ""
            if slide.has_notes_slide:
                notes = (slide.notes_slide.notes_text_frame.text if slide.notes_slide.notes_text_frame else "").strip()
            has_text = has_text or bool(body) or bool(notes)
            lines += body
            if notes:
                lines += ["", "[備忘稿]", notes.replace("\v", "\n")]
            sections.append("\n".join(lines))
        if not has_text:
            raise ConverterError(ErrorCode.CONVERSION_FAILED, "簡報沒有任何文字內容，轉換結果會是空白檔案，因此不執行轉換。")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text("\n\n".join(sections) + "\n", encoding="utf-8", newline="\n")
        return [output_path]


def _reading_order(shapes):
    """由上而下、由左而右；沒有位置資訊的圖形（例如繼承版面配置的佔位符）排在最前。"""
    return sorted(shapes, key=lambda s: (s.top or 0, s.left or 0))


def _shape_text(shape) -> list[str]:
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        return [t for s in _reading_order(shape.shapes) for t in _shape_text(s)]
    if getattr(shape, "has_table", False) and shape.has_table:
        return ["\t".join(c.text.replace("\v", " ").replace("\n", " ") for c in row.cells)
                for row in shape.table.rows]
    if shape.has_text_frame:
        return [p.text.replace("\v", "\n") for p in shape.text_frame.paragraphs if p.text.strip()]
    return []
