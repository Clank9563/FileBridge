"""來源與輸出的內容比對（Content Integrity Checker）。

依格式組合選擇比對方式（不使用單一通用比對）：
- 文字：分別以來源與輸出格式的解析器擷取使用者會看到的文字，正規化後以字元數量比對遺失量；
  少量遺失為品質警告，大量遺失判定輸出無效。
- 數量：PDF 轉圖片的張數須等於頁數、PPTX 轉 PDF 的頁數須等於顯示中的投影片數，不符即為輸出不完整。
- 圖片：尺寸須一致，縮圖後的像素差異不得過大，且不得意外變成空白。
- 結構：表格數量、DOCX 轉 HTML 的圖片數量減少時提出警告。
- XLSX / CSV → PDF：由轉換器逐格比對（xlsx_text_missing_in_pdf），被截斷即停止轉換。
- DOC / PPT 來源：沒有獨立於 LibreOffice 的解析器可擷取來源內容，只做輸出格式本身的檢查。
"""
from __future__ import annotations

import unicodedata
from collections import Counter
from pathlib import Path

from universal_converter.models.enums import DocFormat as F, ErrorCode
from universal_converter.models.errors import ConverterError, IncompleteOutputError

MSG_XLSX_CLIPPED = ("部分儲存格的文字在 PDF 中被截斷或遺失（例如「{sample}」），通常是文字超出欄寬或頁面寬度。"
                    "請在 Excel 中調整欄寬或設定自動換行，或改為輸出 HTML / CSV。")


def _squash(text: str) -> str:
    """比對用正規化：NFKC（阿拉伯文等呈現形式還原為基本字母），移除空白與不可見的格式字元（例如零寬空格）。"""
    text = unicodedata.normalize("NFKC", text)
    return "".join(c for c in text if not c.isspace() and unicodedata.category(c) != "Cf")


def _present(fragment: str, text: str, chars: Counter) -> bool:
    """先比對連續字串；混用多種字型的文字在 PDF 中擷取順序可能不同，再以字元數量比對。"""
    return fragment in text or not (Counter(fragment) - chars)


def xlsx_text_missing_in_pdf(xlsx: Path, pdf: Path, limit: int = 5) -> list[str]:
    """回傳在 PDF 中找不到的可見文字儲存格內容（最多 limit 筆）。

    只比對一般文字儲存格：公式結果由 LibreOffice 計算（openpyxl 無法取得），數字的顯示格式會改變文字。
    隱藏的工作表、列、欄與設定了列印範圍的工作表依列印邏輯不輸出，因此不比對。
    """
    import openpyxl
    from openpyxl.utils import get_column_letter

    text = _squash(_pdf_text(pdf))
    chars = Counter(text)
    missing: list[str] = []
    with xlsx.open("rb") as fh:
        wb = openpyxl.load_workbook(fh)
    try:
        for ws in wb.worksheets:
            if ws.sheet_state != "visible" or ws.print_area:
                continue
            hidden_cols = {get_column_letter(c) for dim in ws.column_dimensions.values() if dim.hidden
                           for c in range(dim.min or 1, (dim.max or dim.min or 1) + 1)}
            for row in ws.iter_rows():
                for cell in row:
                    if cell.data_type != "s" or not isinstance(cell.value, str):
                        continue
                    if ws.row_dimensions[cell.row].hidden or cell.column_letter in hidden_cols:
                        continue
                    frag = _squash(cell.value)
                    if frag and not _present(frag, text, chars):
                        missing.append(cell.value)
                        if len(missing) >= limit:
                            return missing
    finally:
        wb.close()
    return missing


# ── 文字比對 ──

#: 遺失字元比例超過此值視為「大幅減少」，判定輸出無效
MAX_TEXT_LOSS = 0.05
MSG_TEXT_LOST = ("轉換結果缺少大量來源內容（約 {pct:.0%} 的文字找不到，例如「{sample}」），"
                 "輸出不完整，因此不保存。")
MSG_TEXT_PARTIAL = "轉換結果中找不到部分來源文字（約 {count} 個字元，例如「{sample}」），請檢查輸出內容。"
MSG_TABLES = "來源有 {src} 個表格，轉換結果只有 {out} 個表格，部分表格可能已變成一般文字或遺失。"
MSG_IMAGES = "來源有 {src} 張圖片，轉換結果只有 {out} 張圖片。"
MSG_PAGES = "轉換結果只有 {out} 頁，來源應有 {src} 頁，輸出不完整，因此不保存。"
MSG_IMAGE_COUNT = "來源 PDF 有 {src} 頁，只產生了 {out} 張圖片，輸出不完整，因此不保存。"
MSG_IMAGE_SIZE = "轉換結果圖片的尺寸（{out}）與預期（{src}）不符。"
MSG_IMAGE_BLANK = "轉換結果圖片變成空白，但來源有內容。"
MSG_IMAGE_DIFF = "轉換結果圖片與來源的差異過大（平均差異 {diff:.1f}），內容可能已損壞。"
MSG_ALPHA = "來源圖片的透明區域在轉換結果中沒有保留。"

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_NS = {"w": _W[1:-1], "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
       "a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
# 顯示的文字：排除相容性備援（與主要內容重複）及設為隱藏的文字
_DOCX_TEXT = ".//w:t[not(ancestor::mc:Fallback)][not(../w:rPr/w:vanish[not(@w:val='0' or @w:val='false')])]"
_IMAGES = (F.PNG, F.JPG, F.WEBP)
_TABLE_FORMATS = (F.DOCX, F.MD, F.HTML)


def _norm(text: str) -> str:
    """文字比對用：在 _squash 之外，不分大小寫（Word 的「全部大寫」格式在 PDF 中會變成大寫字母），並移除控制字元。"""
    return "".join(c for c in _squash(text).casefold() if unicodedata.category(c) != "Cc")


def _docx_body(path: Path):
    import docx
    return docx.Document(str(path)).element.body


def _docx_text(path: Path) -> str:
    from lxml import etree
    return "\n".join(t.text or "" for t in etree._Element.xpath(_docx_body(path), _DOCX_TEXT, namespaces=_NS))


def _pptx_text(path: Path, visible_only: bool) -> str:
    import pptx
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    def shape_text(shape):
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            return [t for s in shape.shapes for t in shape_text(s)]
        if getattr(shape, "has_table", False) and shape.has_table:
            return [c.text for row in shape.table.rows for c in row.cells]
        return [shape.text_frame.text] if shape.has_text_frame else []

    return "\n".join(t for slide in pptx.Presentation(str(path)).slides
                     if not (visible_only and slide._element.get("show") == "0")
                     for shape in slide.shapes for t in shape_text(shape))


def _xlsx_text(path: Path) -> str:
    """顯示中的工作表、列、欄裡的文字儲存格（數字與公式的顯示文字依格式而定，不比對）。"""
    import openpyxl
    from openpyxl.utils import get_column_letter
    with path.open("rb") as fh:
        wb = openpyxl.load_workbook(fh)
    try:
        parts = []
        for ws in wb.worksheets:
            if ws.sheet_state != "visible":
                continue
            hidden_cols = {get_column_letter(c) for dim in ws.column_dimensions.values() if dim.hidden
                           for c in range(dim.min or 1, (dim.max or dim.min or 1) + 1)}
            parts += [c.value for row in ws.iter_rows() for c in row
                      if c.data_type == "s" and isinstance(c.value, str)
                      and not ws.row_dimensions[c.row].hidden and c.column_letter not in hidden_cols]
        return "\n".join(parts)
    finally:
        wb.close()


def _html_soup(markup: str):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(markup, "html.parser")
    for tag in soup(["script", "style", "head", "title"]):
        tag.decompose()
    return soup


def _md_html(text: str) -> str:
    import markdown
    from universal_converter.converters.text_converter import MD_EXTENSIONS
    return markdown.markdown(text, extensions=MD_EXTENSIONS)


def _csv_text(path: Path) -> str:
    import csv
    import io
    text = path.read_bytes().decode("utf-8-sig")
    return "\n".join(c for r in csv.reader(io.StringIO(text, newline="")) for c in r)


def source_text(path: Path, source: F) -> str | None:
    """來源中使用者看得到的文字；無法獨立擷取的格式（DOC / PPT / 圖片）回傳 None。"""
    if source == F.PDF:
        return _pdf_text(path)
    if source == F.DOCX:
        return _docx_text(path)
    if source == F.PPTX:
        return _pptx_text(path, visible_only=True)
    if source == F.XLSX:
        return _xlsx_text(path)
    if source in (F.MD, F.HTML, F.TXT, F.CSV):
        # 與轉換器相同的讀取與白名單清理，指令碼、樣式等本來就不會顯示的內容不列入比對
        from universal_converter.converters.text_converter import source_to_html
        return _html_soup(source_to_html(path, source)[0]).get_text("\n")
    return None


def output_text(path: Path, target: F) -> str:
    """以目標格式的解析器讀回輸出中使用者會看到的文字。"""
    if target == F.PDF:
        return source_text(path, F.PDF)
    if target == F.DOCX:
        return _docx_text(path)
    if target == F.PPTX:
        return _pptx_text(path, visible_only=False)
    if target == F.XLSX:
        import openpyxl
        with path.open("rb") as fh:
            wb = openpyxl.load_workbook(fh, read_only=True)
            try:
                return "\n".join(str(v) for ws in wb.worksheets for row in ws.iter_rows(values_only=True)
                                 for v in row if v is not None)
            finally:
                wb.close()
    if target == F.CSV:
        return _csv_text(path)
    text = path.read_bytes().decode("utf-8-sig")
    if target == F.TXT:
        return text
    soup = _html_soup(_md_html(text) if target == F.MD else text)
    return soup.get_text("\n")


def missing_text(reference: str, output: str) -> tuple[int, int, str]:
    """回傳（遺失字元數、來源字元數、遺失內容範例）。

    以字元數量比對而非連續字串：PDF 的擷取順序（多欄、從右至左文字、混用字型）可能與來源不同。
    範例優先取「在輸出中找不到連續文字、且含有遺失字元」的第一行（只是順序不同的行不含遺失字元）；
    都沒有時，依序從輸出剩餘的字元中扣除每一行，取第一個扣不出來的行。
    """
    src, out = _norm(reference), _norm(output)
    lost = Counter(src) - Counter(out)
    count = sum(lost.values())
    sample = ""
    if count:
        lines = [(ln.strip(), _norm(ln)) for ln in reference.splitlines()]
        sample = next((ln for ln, frag in lines if frag and frag not in out and set(frag) & lost.keys()), "")
        remaining = Counter(out)
        for ln, frag in lines if not sample else ():
            need = Counter(frag)
            if need - remaining:
                sample = ln
                break
            remaining -= need
    return count, len(src), sample[:40]


def _table_count(path: Path, fmt: F, is_source: bool) -> int:
    if fmt == F.DOCX:
        return len(_docx_body(path).findall(f".//{_W}tbl"))
    if is_source:
        from universal_converter.converters.text_converter import source_to_html
        markup = source_to_html(path, fmt)[0]
    else:
        text = path.read_bytes().decode("utf-8-sig")
        markup = _md_html(text) if fmt == F.MD else text
    return len(_html_soup(markup).find_all("table"))


def _docx_image_count(path: Path) -> int:
    from lxml import etree
    return len(etree._Element.xpath(_docx_body(path), ".//a:blip[not(ancestor::mc:Fallback)]", namespaces=_NS))


def _structure_warnings(src: Path, source: F, out: Path, target: F) -> list[str]:
    warnings = []
    if source in _TABLE_FORMATS and target in _TABLE_FORMATS:
        s, o = _table_count(src, source, True), _table_count(out, target, False)
        if o < s:
            warnings.append(MSG_TABLES.format(src=s, out=o))
    if (source, target) == (F.DOCX, F.HTML):
        s = _docx_image_count(src)
        o = len(_html_soup(out.read_bytes().decode("utf-8-sig")).find_all("img"))
        if o < s:
            warnings.append(MSG_IMAGES.format(src=s, out=o))
    return warnings


# ── 圖片比對 ──

#: 縮圖後每個色版的平均差異上限（0–255）；失真壓縮（JPG / WEBP 品質 90）實測遠低於此值
MAX_IMAGE_DIFF = 8.0
_THUMB = 256


def _thumb(img, size):
    from PIL import Image
    return img.resize(size, Image.Resampling.BOX)


def _thumb_size(w: int, h: int) -> tuple[int, int]:
    scale = min(1.0, _THUMB / max(w, h))
    return max(1, round(w * scale)), max(1, round(h * scale))


def _is_uniform(img) -> bool:
    return all(lo == hi for lo, hi in img.convert("RGB").getextrema())


def _mean_diff(a, b) -> float:
    from PIL import ImageChops, ImageStat
    diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
    return sum(ImageStat.Stat(diff).mean) / 3


def _compare_pictures(expected, actual, label: str = "") -> None:
    """expected、actual 為已攤平在白底上的 RGB 圖片；先檢查空白，再比對縮圖差異。"""
    size = _thumb_size(*expected.size)
    e, a = _thumb(expected, size), _thumb(actual, size)
    if _is_uniform(actual) and not _is_uniform(expected):
        raise ConverterError(ErrorCode.VALIDATION_FAILED, label + MSG_IMAGE_BLANK)
    diff = _mean_diff(e, a)
    if diff > MAX_IMAGE_DIFF:
        raise ConverterError(ErrorCode.VALIDATION_FAILED, label + MSG_IMAGE_DIFF.format(diff=diff))


def _load_rgb(path: Path):
    from PIL import Image
    from universal_converter.converters.image_converter import flatten_on_white
    with Image.open(path) as img:
        img.load()
        return flatten_on_white(img)


def _check_image_to_image(src: Path, out: Path, target: F) -> None:
    from PIL import Image
    from universal_converter.config.limits import DEFAULT_LIMITS
    from universal_converter.converters.image_converter import _to_8bit, flatten_on_white, has_alpha, open_image

    img, _, _ = open_image(src, DEFAULT_LIMITS)
    img = _to_8bit(img)
    with Image.open(out) as o:
        o.load()
        if o.size != img.size:
            raise ConverterError(ErrorCode.VALIDATION_FAILED, MSG_IMAGE_SIZE.format(
                out=f"{o.width}x{o.height}", src=f"{img.width}x{img.height}"))
        _compare_pictures(flatten_on_white(img), flatten_on_white(o))
        if target != F.JPG and has_alpha(img):
            src_alpha = img.convert("RGBA").getchannel("A")
            if src_alpha.getextrema()[0] < 255:
                out_alpha = o.convert("RGBA").getchannel("A")
                size = _thumb_size(*img.size)
                from PIL import ImageChops, ImageStat
                diff = ImageStat.Stat(ImageChops.difference(_thumb(src_alpha, size), _thumb(out_alpha, size))).mean[0]
                if diff > MAX_IMAGE_DIFF:
                    raise ConverterError(ErrorCode.VALIDATION_FAILED, MSG_ALPHA)


def _pdf_text(path: Path) -> str:
    from universal_converter.engines import pdf_engine
    with pdf_engine.open_document(path) as doc:
        return "\n".join(pdf_engine.page_text(doc[i]) for i in range(len(doc)))


def _pdf_page_count(path: Path) -> int:
    from universal_converter.engines import pdf_engine
    with pdf_engine.open_document(path) as doc:
        return len(doc)


def _check_pdf_to_images(src: Path, outputs: list[Path]) -> None:
    from universal_converter.engines import pdf_engine
    with pdf_engine.open_document(src) as doc:
        if len(outputs) != len(doc):
            raise IncompleteOutputError(MSG_IMAGE_COUNT.format(src=len(doc), out=len(outputs)))
        for n, out in enumerate(outputs):
            actual = _load_rgb(out)
            page = doc[n]
            # 參考圖以與輸出相同的解析度繪製，兩者再用同一方式縮小比對。
            # 不可直接畫成縮圖：PDFium 在極小尺寸下會把細線與文字畫得較粗較黑，
            # 線條密集的頁面（例如架構圖）平均差異可達 10，造成誤判。
            _compare_pictures(pdf_engine.render_to_size(page, actual.size), actual, f"第 {n + 1} 頁：")
            page.close()


def _check_image_to_pdf(src: Path, out: Path) -> None:
    from universal_converter.config.limits import DEFAULT_LIMITS
    from universal_converter.converters.image_converter import _to_8bit, flatten_on_white, open_image
    from universal_converter.engines import pdf_engine

    img, _, _ = open_image(src, DEFAULT_LIMITS)
    expected = flatten_on_white(_to_8bit(img))
    with pdf_engine.open_document(out) as doc:
        if len(doc) != 1:
            raise ConverterError(ErrorCode.VALIDATION_FAILED, f"轉換結果 PDF 應為 1 頁，實際為 {len(doc)} 頁。")
        _compare_pictures(expected, pdf_engine.render_to_size(doc[0], _thumb_size(*expected.size)))


# Excel 開啟 CSV 時會把這些字元開頭的文字當成公式（CSV 公式注入）
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
MSG_CSV_FORMULA = ("CSV 中有 {count} 個儲存格以 =、+、-、@ 開頭（例如「{sample}」），用 Excel 直接開啟 CSV 時"
                   "可能被當成公式執行。內容已照原樣輸出；若來源不可信，請勿用 Excel 直接開啟，或改用 XLSX。")


def _csv_formula_warning(outputs: list[Path]) -> list[str]:
    import csv
    import io
    found = []
    for p in outputs:
        for row in csv.reader(io.StringIO(p.read_bytes().decode("utf-8-sig"), newline="")):
            for cell in row:
                if cell.startswith(_FORMULA_START):
                    try:
                        float(cell)       # 負數等一般數值不是公式
                    except ValueError:
                        found.append(cell)
    return [MSG_CSV_FORMULA.format(count=len(found), sample=found[0][:30])] if found else []


def _visible_slide_count(path: Path) -> int:
    import pptx
    return sum(1 for s in pptx.Presentation(str(path)).slides if s._element.get("show") != "0")


# ── 進入點 ──

def check_integrity(src: Path, source: F, outputs: list[Path], target: F) -> list[str]:
    """比對來源與輸出內容；回傳品質警告。

    輸出大量遺失內容或已損壞時拋出 ConverterError（INVALID），數量不足時拋出 IncompleteOutputError（INCOMPLETE）。
    """
    if source == F.PDF and target in _IMAGES:
        _check_pdf_to_images(src, outputs)
        return []
    if source in _IMAGES:
        if target == F.PDF:
            _check_image_to_pdf(src, outputs[0])
        else:
            _check_image_to_image(src, outputs[0], target)
        return []
    if (source, target) == (F.PPTX, F.PDF):
        expected = _visible_slide_count(src)
        pages = _pdf_page_count(outputs[0])
        if pages < expected:
            raise IncompleteOutputError(MSG_PAGES.format(src=expected, out=pages))
    if (source, target) in ((F.XLSX, F.PDF), (F.CSV, F.PDF)):
        return []   # 轉換器已逐格比對（含列印範圍等 PDF 特有規則）

    reference = source_text(src, source)
    if reference is None:
        return []
    output = "\n".join(output_text(p, target) for p in outputs)
    count, total, sample = missing_text(reference, output)
    warnings = []
    if count:
        if count > total * MAX_TEXT_LOSS:
            raise ConverterError(ErrorCode.VALIDATION_FAILED, MSG_TEXT_LOST.format(pct=count / total, sample=sample),
                                 f"missing={count}/{total}")
        warnings.append(MSG_TEXT_PARTIAL.format(count=count, sample=sample))
    if len(outputs) == 1:
        warnings += _structure_warnings(src, source, outputs[0], target)
    if target == F.CSV:
        warnings += _csv_formula_warning(outputs)
    return warnings
