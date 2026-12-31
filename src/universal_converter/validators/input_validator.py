"""File Validation Pipeline（輸入端）。

第一層：基本檢查（存在、一般檔案、可讀、大小、副檔名、空檔）
第二層：實際格式檢查（簽章、容器結構；不信任副檔名）
第三層：內容檢查（以對應解析器實際開啟、加密、損壞、大小上限）

任何解析器例外都轉為 INVALID 結果，不會讓例外傳出影響其他檔案。
"""
from __future__ import annotations

import csv
import io
import logging
import warnings
from contextlib import ExitStack
from pathlib import Path

from universal_converter.config.limits import DEFAULT_LIMITS, Limits
from universal_converter.engines.libreoffice_engine import LibreOfficeEngine
from universal_converter.models.enums import DocFormat as F
from universal_converter.models.enums import ErrorCode, ValidationStatus
from universal_converter.models.errors import ConverterError
from universal_converter.models.formats import FORMATS, format_from_extension
from universal_converter.models.validation import FileFingerprint, InputValidationResult
from universal_converter.utils.text_encoding import decode_text
from universal_converter.validators.format_detector import TEXT_FORMATS, detect_format
from universal_converter.validators.pdf_integrity import MSG_DAMAGED
from universal_converter.validators.zip_safety import check_zip

log = logging.getLogger(__name__)

MSG_CORRUPTED = "檔案已損壞或格式異常，無法解析。"


def _fail(code: ErrorCode, msg: str, detail: str = "") -> ConverterError:
    return ConverterError(code, msg, detail)


class InputValidator:
    def __init__(self, limits: Limits = DEFAULT_LIMITS, libreoffice: LibreOfficeEngine | None = None):
        self.limits = limits
        self.libreoffice = libreoffice

    # ── 入口 ──
    def validate(self, path: Path) -> InputValidationResult:
        path = Path(path)
        result = InputValidationResult(path, ValidationStatus.INVALID)
        try:
            ext_format = self._basic_checks(path)
            result.fingerprint = FileFingerprint.of(path)
            fmt = self._resolve_format(path, ext_format, result)
            result.detected_format = fmt
            self._content_check(path, fmt, result)
        except ConverterError as exc:
            result.status = ValidationStatus.INVALID
            result.error_code = exc.code
            result.message = exc.user_message
            log.info("輸入驗證失敗 %s：%s %s", path, exc.code.value, exc.detail)
            return result
        except Exception:  # 解析器的非預期例外：記錄完整 traceback，回報為損壞
            log.exception("輸入驗證發生非預期例外：%s", path)
            result.status = ValidationStatus.INVALID
            result.error_code = ErrorCode.CORRUPTED_FILE
            result.message = MSG_CORRUPTED
            return result

        result.status = ValidationStatus.VALID_WITH_WARNING if result.warnings else ValidationStatus.VALID
        result.message = "檢查通過" if not result.warnings else "檢查通過，但有需要注意的事項"
        return result

    # ── 第一層 ──
    def _basic_checks(self, path: Path) -> F:
        if not path.exists():
            raise _fail(ErrorCode.INVALID_FILE, "找不到檔案，可能已被移動或刪除。")
        if not path.is_file():
            raise _fail(ErrorCode.INVALID_FILE, "這不是一般檔案（可能是資料夾或裝置）。")
        ext_format = format_from_extension(path.suffix)
        if ext_format is None:
            raise _fail(ErrorCode.UNSUPPORTED_FORMAT, f"不支援的檔案類型「{path.suffix or '（無副檔名）'}」。")
        size = path.stat().st_size
        if size == 0:
            raise _fail(ErrorCode.INVALID_FILE, "檔案是空的（0 位元組）。")
        if size > self.limits.max_file_bytes:
            raise _fail(ErrorCode.INVALID_FILE,
                        f"檔案過大（{size / 1024 / 1024:,.0f} MB），上限為 {self.limits.max_file_bytes // 1024 // 1024} MB。")
        try:
            with path.open("rb") as f:
                f.read(1)
        except OSError as exc:
            raise _fail(ErrorCode.INVALID_FILE, "無法讀取檔案，可能被其他程式開啟或權限不足。", str(exc)) from exc
        return ext_format

    # ── 第二層 ──
    def _resolve_format(self, path: Path, ext_format: F, result: InputValidationResult) -> F:
        det = detect_format(path)
        if det.encrypted_ooxml:
            raise _fail(ErrorCode.PASSWORD_PROTECTED, "文件受密碼保護，請先移除密碼後再轉換。")
        if det.is_text:
            if ext_format in TEXT_FORMATS:
                return ext_format
            raise _fail(ErrorCode.INVALID_FILE,
                        f"副檔名為 {path.suffix}，但內容是純文字，與 {FORMATS[ext_format].display_name} 不符。")
        if det.format != ext_format:
            result.warnings.append(
                f"副檔名（{path.suffix}）與實際內容不符，將以實際格式「{FORMATS[det.format].display_name}」處理。")
        return det.format

    # ── 第三層 ──
    def _content_check(self, path: Path, fmt: F, result: InputValidationResult) -> None:
        checker = {
            F.PDF: self._check_pdf,
            F.DOCX: self._check_docx, F.XLSX: self._check_xlsx, F.PPTX: self._check_pptx,
            F.DOC: self._check_doc, F.PPT: self._check_ppt,
            F.PNG: self._check_image, F.JPG: self._check_image, F.WEBP: self._check_image,
            F.TXT: self._check_text, F.MD: self._check_text, F.HTML: self._check_text, F.CSV: self._check_text,
        }[fmt]
        checker(path, fmt, result)

    def _check_pdf(self, path: Path, fmt: F, result: InputValidationResult) -> None:
        from universal_converter.engines import pdf_engine
        repaired, damaged = pdf_engine.structure_check(path)
        if damaged:
            raise _fail(ErrorCode.CORRUPTED_FILE, MSG_DAMAGED, f"missing objects: {damaged[:20]}")
        with ExitStack() as stack:
            try:
                doc = stack.enter_context(pdf_engine.open_document(path))
            except Exception as exc:
                if pdf_engine.is_password_error(exc):
                    raise _fail(ErrorCode.PASSWORD_PROTECTED, "PDF 受密碼保護，請先移除密碼後再轉換。") from exc
                raise _fail(ErrorCode.CORRUPTED_FILE, "PDF 已損壞，無法開啟。", str(exc)) from exc
            pages = len(doc)
            if pages == 0:
                raise _fail(ErrorCode.CORRUPTED_FILE, "PDF 沒有任何頁面。")
            if pages > self.limits.max_pdf_pages:
                raise _fail(ErrorCode.INVALID_FILE, f"PDF 頁數過多（{pages} 頁），上限為 {self.limits.max_pdf_pages} 頁。")
            text_chars = 0
            for i in range(pages):
                try:
                    page = doc[i]
                    if text_chars == 0 or i < 50:
                        text_chars += len(pdf_engine.page_text(page).strip())
                    page.close()
                except Exception as exc:
                    raise _fail(ErrorCode.CORRUPTED_FILE, f"PDF 第 {i + 1} 頁已損壞。", str(exc)) from exc
            if repaired:
                result.warnings.append("PDF 結構有損壞，已自動修復；轉換結果可能不完整。")
            if text_chars == 0:
                result.warnings.append("PDF 沒有可擷取的文字（可能是掃描影像），轉為文字類格式時將沒有內容。")
            if pdf_engine.has_permission_restrictions(doc):
                result.warnings.append("PDF 設有權限限制。")
            result.details.update(page_count=pages, has_text=text_chars > 0)

    def _check_docx(self, path: Path, fmt: F, result: InputValidationResult) -> None:
        import docx
        check_zip(path, self.limits)
        try:
            d = docx.Document(str(path))
        except Exception as exc:
            raise _fail(ErrorCode.CORRUPTED_FILE, "Word 文件已損壞，無法開啟。", str(exc)) from exc
        paragraphs = [p for p in d.paragraphs if p.text.strip()]
        tables, images = len(d.tables), len(d.inline_shapes)
        if not paragraphs and not tables and not images:
            result.warnings.append("文件沒有文字、表格或圖片內容。")
        result.details.update(paragraphs=len(paragraphs), tables=tables, images=images)

    def _check_xlsx(self, path: Path, fmt: F, result: InputValidationResult) -> None:
        import openpyxl
        check_zip(path, self.limits)
        # 以檔案物件開啟：openpyxl 會依路徑副檔名拒絕檔案，但格式應以內容為準
        fh = path.open("rb")
        try:
            wb = openpyxl.load_workbook(fh, read_only=True, data_only=False)
        except Exception as exc:
            fh.close()
            raise _fail(ErrorCode.CORRUPTED_FILE, "Excel 活頁簿已損壞，無法開啟。", str(exc)) from exc
        try:
            names = wb.sheetnames
            if not names:
                raise _fail(ErrorCode.CORRUPTED_FILE, "活頁簿沒有任何工作表。")
            has_data = False
            for ws in wb.worksheets:
                for row in ws.iter_rows(values_only=True):
                    if any(v is not None and str(v).strip() for v in row):
                        has_data = True
                        break
                if has_data:
                    break
        finally:
            wb.close()  # read_only 模式會保持檔案開啟，Windows 上必須關閉
            fh.close()
        if not has_data:
            result.warnings.append("活頁簿沒有任何資料。")
        result.details.update(sheet_names=names, sheet_count=len(names))

    def _check_pptx(self, path: Path, fmt: F, result: InputValidationResult) -> None:
        import pptx
        check_zip(path, self.limits)
        try:
            prs = pptx.Presentation(str(path))
        except Exception as exc:
            raise _fail(ErrorCode.CORRUPTED_FILE, "PowerPoint 簡報已損壞，無法開啟。", str(exc)) from exc
        slides = len(prs.slides)
        if slides == 0:
            result.warnings.append("簡報沒有任何投影片。")
        result.details.update(slide_count=slides)

    def _check_doc(self, path: Path, fmt: F, result: InputValidationResult) -> None:
        import olefile
        with olefile.OleFileIO(str(path)) as ole:
            fib = ole.openstream("WordDocument").read(12)
            if len(fib) < 12:
                raise _fail(ErrorCode.CORRUPTED_FILE, "Word 97-2003 文件結構已損壞。")
            if int.from_bytes(fib[10:12], "little") & 0x0100:  # FIB.fEncrypted
                raise _fail(ErrorCode.PASSWORD_PROTECTED, "文件受密碼保護，請先移除密碼後再轉換。")
            if not (ole.exists("1Table") or ole.exists("0Table")):
                raise _fail(ErrorCode.CORRUPTED_FILE, "Word 97-2003 文件結構不完整。")
        self._probe_with_libreoffice(path, "txt:Text", "txt", result)

    def _check_ppt(self, path: Path, fmt: F, result: InputValidationResult) -> None:
        import olefile
        with olefile.OleFileIO(str(path)) as ole:
            if ole.exists("EncryptedSummary"):
                raise _fail(ErrorCode.PASSWORD_PROTECTED, "簡報受密碼保護，請先移除密碼後再轉換。")
            if not ole.exists("Current User"):
                raise _fail(ErrorCode.CORRUPTED_FILE, "PowerPoint 97-2003 簡報結構不完整。")
        self._probe_with_libreoffice(path, "pdf", "pdf", result)

    def _probe_with_libreoffice(self, path: Path, convert_to: str, ext: str, result: InputValidationResult) -> None:
        """舊版格式結構複雜，以 LibreOffice 實際開啟確認內容可讀。"""
        if self.libreoffice is None:
            raise _fail(ErrorCode.ENGINE_NOT_AVAILABLE, "檢查此格式需要 LibreOffice，但目前無法使用。")
        fmt = result.detected_format
        out = self.libreoffice.convert(path, convert_to, ext, self.limits.libreoffice_timeout,
                                       source_ext=f".{fmt.value}" if fmt else None)
        LibreOfficeEngine.discard(out)
        result.details["libreoffice_probe"] = "ok"

    def _check_image(self, path: Path, fmt: F, result: InputValidationResult) -> None:
        from PIL import Image
        expected = {F.PNG: "PNG", F.JPG: "JPEG", F.WEBP: "WEBP"}[fmt]
        try:
            with warnings.catch_warnings():
                # 以自訂上限（max_image_pixels）在解碼前判斷；Pillow 內建門檻較低，僅忽略其警告
                warnings.simplefilter("ignore", Image.DecompressionBombWarning)
                with Image.open(path) as img:
                    w, h = img.size
                    if w <= 0 or h <= 0:
                        raise _fail(ErrorCode.CORRUPTED_FILE, "圖片尺寸異常。")
                    if w * h > self.limits.max_image_pixels:
                        raise _fail(ErrorCode.INVALID_FILE, f"圖片尺寸過大（{w} × {h}），超出安全處理上限。")
                    if img.format != expected:
                        raise _fail(ErrorCode.INVALID_FILE, f"圖片實際格式為 {img.format}，與預期不符。")
                    frames = getattr(img, "n_frames", 1)
                    mode = img.mode
                    has_alpha = mode in ("RGBA", "LA", "PA") or "transparency" in img.info
                    img.load()  # 實際解碼，截斷或損壞會在此拋出
        except ConverterError:
            raise
        except Image.DecompressionBombError as exc:
            raise _fail(ErrorCode.INVALID_FILE, "圖片尺寸過大，超出安全處理上限。", str(exc)) from exc
        except Exception as exc:
            raise _fail(ErrorCode.CORRUPTED_FILE, "圖片已損壞，無法解碼。", str(exc)) from exc
        if frames > 1:
            result.warnings.append(f"這是動態圖片（{frames} 個影格），轉換時只會使用第一個影格。")
        result.details.update(width=w, height=h, mode=mode, has_alpha=has_alpha, frames=frames)

    def _check_text(self, path: Path, fmt: F, result: InputValidationResult) -> None:
        size = path.stat().st_size
        if size > self.limits.max_text_bytes:
            raise _fail(ErrorCode.INVALID_FILE,
                        f"文字檔過大（{size / 1024 / 1024:,.1f} MB），上限為 {self.limits.max_text_bytes // 1024 // 1024} MB。")
        text, encoding = decode_text(path.read_bytes())
        if "\x00" in text:
            raise _fail(ErrorCode.INVALID_FILE, "文字檔中含有二進位資料，無法處理。")
        if not text.strip():
            raise _fail(ErrorCode.INVALID_FILE, "文件沒有任何文字內容。")
        if encoding == "cp950":
            result.warnings.append("文字編碼為 Big5（非 UTF-8），已依 Big5 讀取；若有亂碼請先轉存為 UTF-8。")
        result.details.update(encoding=encoding, chars=len(text),
                              newline="CRLF" if "\r\n" in text else ("LF" if "\n" in text else "none"))
        if fmt == F.HTML:
            self._check_html(text, result)
        elif fmt == F.CSV:
            self._check_csv(text, result)
        elif fmt == F.MD:
            import markdown
            markdown.markdown(text, extensions=["tables", "fenced_code"])

    @staticmethod
    def _check_html(text: str, result: InputValidationResult) -> None:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(text, "html.parser")
        if soup.find() is None:
            result.warnings.append("內容不含任何 HTML 標籤，將以純文字處理。")
            return
        if not soup.get_text().strip() and not soup.find("img"):
            result.warnings.append("網頁沒有可見的文字內容。")
        external = [t for t in soup.find_all(["img", "script", "link", "iframe", "video", "audio", "source"])
                    if str(t.get("src") or t.get("href") or "").lower().startswith(("http://", "https://", "//"))]
        if external:
            result.warnings.append(f"網頁引用了 {len(external)} 個外部資源，轉換時基於安全考量不會載入。")
        if soup.find("script"):
            result.warnings.append("網頁含有指令碼（script），轉換時不會執行。")

    @staticmethod
    def _check_csv(text: str, result: InputValidationResult) -> None:
        sample = text[:65536]
        # 只採用 Sniffer 判斷的分隔符號：它常把 doublequote 誤判為 False，導致 "" 引號解析錯誤
        try:
            delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except csv.Error:
            delimiter = ","
        try:
            rows = [r for r in csv.reader(io.StringIO(text), delimiter=delimiter) if any(c.strip() for c in r)]
        except csv.Error as exc:
            raise _fail(ErrorCode.CORRUPTED_FILE, "CSV 格式錯誤，無法解析。", str(exc)) from exc
        if not rows:
            raise _fail(ErrorCode.INVALID_FILE, "CSV 沒有任何資料列。")
        widths = {len(r) for r in rows}
        if len(widths) > 1:
            result.warnings.append(f"各列欄位數不一致（{min(widths)}～{max(widths)} 欄）。")
        result.details.update(rows=len(rows), columns=max(widths), delimiter=delimiter)
