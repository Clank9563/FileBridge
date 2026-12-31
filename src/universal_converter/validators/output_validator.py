"""輸出文件基本檢查：存在、非空、實際格式正確、可用目標格式解析器重新開啟且有內容。

與來源的內容比對見 content_integrity.check_integrity。
"""
from __future__ import annotations

import warnings
from pathlib import Path

from universal_converter.models.enums import DocFormat as F, ErrorCode
from universal_converter.models.errors import ConverterError
from universal_converter.validators.format_detector import TEXT_FORMATS, detect_format
from universal_converter.validators.pdf_integrity import MSG_OVERLAP, overlapping_text

_IMAGE_PIL = {F.PNG: "PNG", F.JPG: "JPEG", F.WEBP: "WEBP"}


def _fail(message: str, detail: str = "") -> ConverterError:
    return ConverterError(ErrorCode.VALIDATION_FAILED, message, detail)


def check_output(path: Path, target: F) -> None:
    if not path.is_file() or path.stat().st_size == 0:
        raise _fail("轉換結果檔案不存在或是空檔。", str(path))

    det = detect_format(path)
    expected_text = target in TEXT_FORMATS
    if (expected_text and not det.is_text) or (not expected_text and det.format != target):
        raise _fail(f"轉換結果的實際格式與 {target.value.upper()} 不符。", f"{path}: {det}")

    try:
        _reopen(path, target)
    except ConverterError:
        raise
    except Exception as exc:  # 解析器丟出的任何例外都代表輸出無法正常開啟
        raise _fail(f"轉換結果無法以 {target.value.upper()} 格式重新開啟。", repr(exc)) from exc


def _reopen(path: Path, target: F) -> None:
    if target == F.PDF:
        from universal_converter.engines import pdf_engine
        _, damaged = pdf_engine.structure_check(path)
        if damaged:
            raise _fail("轉換結果 PDF 的結構損壞，部分內容遺失。", f"missing objects: {damaged[:20]}")
        with pdf_engine.open_document(path) as doc:
            if len(doc) == 0:
                raise _fail("轉換結果 PDF 沒有任何頁面。")
            for n in range(len(doc)):  # 逐頁載入並以小尺寸渲染，確認沒有損壞頁面，也沒有文字互相重疊的排版錯誤
                try:
                    page = doc[n]
                    pdf_engine.render(page, 0.1)
                except Exception as exc:
                    raise _fail(f"轉換結果 PDF 第 {n + 1} 頁無法渲染。", repr(exc)) from exc
                if overlapping_text(page):
                    raise _fail(MSG_OVERLAP, f"page {n + 1}: {overlapping_text(page, limit=5)}")
                page.close()
    elif target in _IMAGE_PIL:
        from PIL import Image
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(path) as img:
                if img.format != _IMAGE_PIL[target]:
                    raise _fail(f"轉換結果的圖片格式為 {img.format}，與預期不符。")
                img.load()
                if img.width == 0 or img.height == 0:
                    raise _fail("轉換結果圖片的寬高為 0。")
    elif target == F.DOCX:
        import docx
        d = docx.Document(str(path))
        # 只有表格的文件（例如由 CSV / HTML 表格轉出）文字在表格內
        if not any(p.text.strip() for p in d.paragraphs) and \
                not any(c.text.strip() for t in d.tables for r in t.rows for c in r.cells):
            raise _fail("轉換結果 DOCX 沒有任何文字。")
    elif target == F.XLSX:
        import openpyxl
        with path.open("rb") as fh:   # openpyxl 會依副檔名拒檔，傳檔案物件可避開
            wb = openpyxl.load_workbook(fh, read_only=True)
            try:
                has_value = any(v not in (None, "") for ws in wb.worksheets
                                for row in ws.iter_rows(values_only=True) for v in row)
            finally:
                wb.close()
        if not has_value:
            raise _fail("轉換結果 XLSX 沒有任何儲存格資料。")
    elif target == F.PPTX:
        import pptx
        if len(pptx.Presentation(str(path)).slides) == 0:
            raise _fail("轉換結果 PPTX 沒有任何投影片。")
    elif target == F.CSV:
        import csv
        import io
        text = path.read_bytes().decode("utf-8-sig")
        rows = [r for r in csv.reader(io.StringIO(text, newline="")) if any(c.strip() for c in r)]
        if not rows:
            raise _fail("轉換結果 CSV 沒有任何資料列。")
    elif target in (F.TXT, F.MD, F.HTML):
        text = path.read_bytes().decode("utf-8")  # 本軟體輸出一律為 UTF-8
        if target == F.MD:
            import markdown
            text = markdown.markdown(text)
        if target in (F.MD, F.HTML):
            from bs4 import BeautifulSoup
            text = BeautifulSoup(text, "html.parser").get_text()
        if not text.strip():
            raise _fail("轉換結果沒有任何文字內容。")
    else:
        raise _fail(f"尚未支援 {target.value.upper()} 輸出的驗證。")
