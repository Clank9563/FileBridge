"""Conversion Manager：GUI 與轉換器之間唯一的入口。

一個任務的流程：
1. 轉換前再檢查：來源存在、未被修改（被修改則重新驗證）、白名單與引擎、輸出資料夾可寫入、磁碟空間。
2. 在任務專用暫存目錄中轉換。
3. 以目標格式解析器驗證輸出。
4. 驗證通過才放到正式輸出位置；一律以「獨佔建立」寫入，絕不覆蓋既有檔案。
   驗證不通過時，不合格的輸出複製到診斷隔離區（DiagnosticStore），不放進使用者的輸出資料夾。
5. 清理暫存目錄。
6. 寫入轉換紀錄（TaskHistory）。

取消：任務執行期間設定 cancel_scope，LibreOffice 程序與逐頁渲染會定期檢查，取消後數秒內停止。

任何錯誤都轉成 TaskResult（含使用者可理解的原因、建議、任務識別碼）；完整 traceback 只寫入日誌。
"""
from __future__ import annotations

import errno
import logging
import secrets
import shutil
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path

from universal_converter.core.cancellation import MSG_CANCELLED, cancel_scope
from universal_converter.core.conversion_registry import ConversionRegistry
from universal_converter.core.diagnostics import DiagnosticStore
from universal_converter.core.task_history import TaskHistory
from universal_converter.core.temp_manager import TempManager
from universal_converter.models.enums import DocFormat, ErrorCode, TaskStatus, ValidationStatus
from universal_converter.models.errors import ConverterError, IncompleteOutputError
from universal_converter.models.formats import output_extension
from universal_converter.models.validation import InputValidationResult
from universal_converter.validators.input_validator import InputValidator

log = logging.getLogger(__name__)

MB = 1024 * 1024
MIN_FREE_BYTES = 50 * MB
SPACE_FACTOR = 3          # 預估輸出與暫存最多佔來源大小的倍數
MAX_NAME_ATTEMPTS = 1000

SUGGESTIONS: dict[ErrorCode, str] = {
    ErrorCode.UNSUPPORTED_FORMAT: "請改選其他輸出格式，或先將文件另存為支援的格式。",
    ErrorCode.INVALID_FILE: "請確認檔案完整、副檔名正確，再重新加入文件。",
    ErrorCode.CORRUPTED_FILE: "請用原本的程式開啟並重新存檔後再試。",
    ErrorCode.PASSWORD_PROTECTED: "請先在原本的程式中移除密碼保護後再試。",
    ErrorCode.ENGINE_NOT_AVAILABLE: "請重新安裝本程式，並確認程式資料夾中的 LibreOffice 完整。",
    ErrorCode.CONVERSION_FAILED: "請確認文件可以正常開啟；若持續失敗，請查看詳細紀錄。",
    ErrorCode.VALIDATION_FAILED: "輸出未通過檢查，已停止交付。請依訊息調整原始文件後再試。",
    ErrorCode.OUTPUT_PERMISSION_DENIED: "請改選其他輸出資料夾，或確認資料夾沒有被設為唯讀。",
    ErrorCode.INSUFFICIENT_DISK_SPACE: "請清出磁碟空間，或改選其他磁碟上的輸出資料夾。",
    ErrorCode.TIMEOUT: "文件可能過大或過於複雜，請分割後再試。",
    ErrorCode.CANCELLED: "已依您的要求取消，沒有產生輸出檔案。",
    ErrorCode.INTERNAL_ERROR: "程式發生非預期錯誤，請將任務識別碼與詳細紀錄提供給維護人員。",
}


class NamingMode(str, Enum):
    NUMBERED = "numbered"      # 保留原檔名，重複時加上「 (2)」
    TIMESTAMP = "timestamp"    # 原檔名加上轉換時間


@dataclass
class ConversionTask:
    task_id: str
    validation: InputValidationResult
    target: DocFormat
    output_dir: Path
    naming: NamingMode = NamingMode.NUMBERED

    @property
    def source_path(self) -> Path:
        return self.validation.path


@dataclass
class TaskResult:
    task_id: str
    source_path: Path
    target: DocFormat
    status: TaskStatus
    validation_status: ValidationStatus
    elapsed: float = 0.0
    output_path: Path | None = None            # 單一檔案，或多檔輸出的資料夾
    outputs: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error_code: ErrorCode | None = None
    message: str = ""
    suggestion: str = ""
    diagnostic_path: Path | None = None        # 驗證不通過時，隔離保存的診斷資料夾

    @property
    def succeeded(self) -> bool:
        return self.status in (TaskStatus.COMPLETED, TaskStatus.COMPLETED_WITH_WARNING)


def new_task_id() -> str:
    return f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"


def _oserror_to_converter_error(exc: OSError, where: Path) -> ConverterError:
    if exc.errno == errno.ENOSPC:
        return ConverterError(ErrorCode.INSUFFICIENT_DISK_SPACE, "寫入輸出檔時磁碟空間不足。", str(exc))
    return ConverterError(ErrorCode.OUTPUT_PERMISSION_DENIED, f"無法寫入輸出位置：{where}", str(exc))


def _copy_exclusive(src: Path, dest: Path) -> bool:
    """以獨佔建立方式複製；目標已存在時回傳 False（不覆蓋）。"""
    try:
        with open(src, "rb") as fin, open(dest, "xb") as fout:
            shutil.copyfileobj(fin, fout)
    except FileExistsError:
        return False
    except OSError:
        dest.unlink(missing_ok=True)
        raise
    return True


def _candidates(dest_dir: Path, stem: str, ext: str):
    yield dest_dir / f"{stem}{ext}"
    for i in range(2, MAX_NAME_ATTEMPTS):
        yield dest_dir / f"{stem} ({i}){ext}"


# Windows 保留的裝置名稱：Windows 10 上「CON.pdf」等同主控台裝置，寫入的資料會消失、檔案也無法正常開啟或複製
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
                   *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def safe_stem(stem: str) -> str:
    """輸出主檔名：第一個「.」之前是保留裝置名稱時加上「_」（例如 CON → CON_）。"""
    head, dot, rest = stem.partition(".")
    if head.rstrip(" ").upper() in _RESERVED_NAMES:
        return f"{head}_{dot}{rest}"
    return stem


def place_outputs(outputs: list[Path], work_dir: Path, dest_dir: Path, stem: str, ext: str
                  ) -> tuple[Path, list[Path]]:
    """將暫存目錄中的輸出放到 dest_dir，回傳（顯示用路徑, 所有正式檔案）。

    單一檔案直接放入；多檔輸出（位於暫存目錄的子資料夾）建立新的同名資料夾。名稱已被佔用時
    自動加上編號，絕不覆蓋既有檔案或資料夾。
    """
    if len(outputs) == 1 and outputs[0].parent == work_dir:
        for cand in _candidates(dest_dir, stem, ext):
            try:
                if _copy_exclusive(outputs[0], cand):
                    return cand, [cand]
            except OSError as exc:
                raise _oserror_to_converter_error(exc, cand) from exc
    else:
        src_dir = outputs[0].parent
        if any(p.parent != src_dir for p in outputs) or src_dir.parent != work_dir:
            raise ConverterError(ErrorCode.INTERNAL_ERROR, "轉換器輸出的位置不符合預期。", str(outputs))
        for cand in _candidates(dest_dir, stem, ""):
            try:
                cand.mkdir()
            except FileExistsError:
                continue
            except OSError as exc:
                raise _oserror_to_converter_error(exc, cand) from exc
            placed = []
            try:
                for p in outputs:
                    target = cand / p.name
                    if not _copy_exclusive(p, target):   # 新建的資料夾內不應有同名檔
                        raise ConverterError(ErrorCode.INTERNAL_ERROR, "輸出檔名重複。", str(target))
                    placed.append(target)
            except OSError as exc:
                shutil.rmtree(cand, ignore_errors=True)   # 只刪除本任務剛建立的資料夾
                raise _oserror_to_converter_error(exc, cand) from exc
            except ConverterError:
                shutil.rmtree(cand, ignore_errors=True)
                raise
            return cand, placed
    raise ConverterError(ErrorCode.OUTPUT_PERMISSION_DENIED, "找不到可用的輸出檔名，請清理輸出資料夾後再試。")


class ConversionManager:
    def __init__(self, registry: ConversionRegistry, validator: InputValidator,
                 temp: TempManager, log_file: Path | None = None,
                 history: TaskHistory | None = None, diagnostics: DiagnosticStore | None = None):
        self.registry = registry
        self.validator = validator
        self.temp = temp
        self.log_file = log_file
        self.history = history
        self.diagnostics = diagnostics

    def validate(self, path: Path) -> InputValidationResult:
        return self.validator.validate(Path(path))

    def run(self, task: ConversionTask, cancelled: Callable[[], bool] = lambda: False) -> TaskResult:
        with cancel_scope(cancelled):
            result = self._run(task, cancelled)
        if self.history is not None:
            self.history.record(result)
        return result

    def _run(self, task: ConversionTask, cancelled: Callable[[], bool]) -> TaskResult:
        start = time.monotonic()
        diagnostic: Path | None = None
        validation = task.validation
        log.info("任務 %s 開始：%s → %s", task.task_id, task.source_path, task.target.value)
        try:
            if cancelled():
                raise ConverterError(ErrorCode.CANCELLED, "任務已取消。")
            validation = self._recheck_source(task)
            cap = self._recheck_capability(validation.detected_format, task.target)
            self._check_output_dir(task.output_dir)
            self._check_space(task.source_path, [task.output_dir, self.temp.root])

            converter = self.registry.find_converter(validation.detected_format, task.target)
            stem = safe_stem(task.source_path.stem)
            if task.naming == NamingMode.TIMESTAMP:
                stem = f"{stem}_{datetime.now():%Y%m%d-%H%M%S}"
            ext = output_extension(task.target)
            with self.temp.task_dir(task.task_id) as work:
                out = work / f"{stem}{ext}"
                converter.validate_input(task.source_path, validation.detected_format)
                outputs = converter.convert(task.source_path, out, validation.detected_format, task.target)
                try:
                    converter.validate_output(outputs, task.target)
                    quality = converter.check_integrity(task.source_path, validation.detected_format,
                                                        outputs, task.target)
                except ConverterError as exc:
                    if exc.code == ErrorCode.VALIDATION_FAILED and self.diagnostics is not None:
                        diagnostic = self.diagnostics.save(task.task_id, task.source_path, task.target.value,
                                                           outputs, exc.user_message, exc.detail)
                    raise
                if cancelled():
                    raise ConverterError(ErrorCode.CANCELLED, MSG_CANCELLED)
                shown, placed = place_outputs(outputs, work, task.output_dir, stem, ext)
        except ConverterError as exc:
            log.info("任務 %s 失敗：%s %s %s", task.task_id, exc.code.value, exc.user_message, exc.detail)
            incomplete = isinstance(exc, IncompleteOutputError) or exc.code == ErrorCode.TIMEOUT
            result = self._failure(task, start, exc.code, exc.user_message, validation, incomplete)
            result.diagnostic_path = diagnostic
            return result
        except Exception:
            log.exception("任務 %s 發生非預期錯誤", task.task_id)
            return self._failure(task, start, ErrorCode.INTERNAL_ERROR, "轉換時發生非預期錯誤。", validation)

        warnings = list(dict.fromkeys([*quality, *cap.warnings, *validation.warnings]))
        status = TaskStatus.COMPLETED_WITH_WARNING if warnings else TaskStatus.COMPLETED
        vstatus = ValidationStatus.VALID_WITH_WARNING if warnings else ValidationStatus.VALID
        log.info("任務 %s 完成：%s（%d 個檔案）", task.task_id, shown, len(placed))
        return TaskResult(task.task_id, task.source_path, task.target, status, vstatus,
                          time.monotonic() - start, shown, placed, warnings,
                          message=f"已輸出 {len(placed)} 個檔案。")

    # ── 轉換前再檢查 ──
    def _recheck_source(self, task: ConversionTask) -> InputValidationResult:
        v = task.validation
        if not task.source_path.is_file():
            raise ConverterError(ErrorCode.INVALID_FILE, "來源文件已不存在，可能已被移動或刪除。")
        if v.has_changed() or not v.is_usable:
            log.info("任務 %s：來源已變更，重新驗證", task.task_id)
            new = self.validate(task.source_path)
            if not new.is_usable:
                raise ConverterError(new.error_code or ErrorCode.INVALID_FILE,
                                     f"文件在加入後已變更，重新檢查未通過：{new.message}")
            if new.detected_format != v.detected_format:
                raise ConverterError(ErrorCode.INVALID_FILE, "文件在加入後已變更為其他格式，請重新加入。")
            task.validation = v = new
        return v

    def _recheck_capability(self, source: DocFormat, target: DocFormat):
        cap = self.registry.get_capability(source, target)
        if not cap.selectable:
            code = ErrorCode.ENGINE_NOT_AVAILABLE if "環境中無法使用" in cap.reason else ErrorCode.UNSUPPORTED_FORMAT
            raise ConverterError(code, cap.reason or "此轉換目前不開放。")
        return cap

    @staticmethod
    def _check_output_dir(out_dir: Path) -> None:
        if not out_dir.is_dir():
            raise ConverterError(ErrorCode.OUTPUT_PERMISSION_DENIED, f"輸出資料夾不存在：{out_dir}")
        try:
            with tempfile.TemporaryFile(dir=out_dir):
                pass
        except OSError as exc:
            raise ConverterError(ErrorCode.OUTPUT_PERMISSION_DENIED,
                                 f"輸出資料夾無法寫入：{out_dir}", str(exc)) from exc

    @staticmethod
    def _check_space(source: Path, dirs: list[Path]) -> None:
        need = max(MIN_FREE_BYTES, source.stat().st_size * SPACE_FACTOR)
        for d in dirs:
            free = shutil.disk_usage(d).free
            if free < need:
                raise ConverterError(ErrorCode.INSUFFICIENT_DISK_SPACE,
                                     f"{d} 所在磁碟剩餘 {free / MB:,.0f} MB，至少需要 {need / MB:,.0f} MB。")

    def _failure(self, task: ConversionTask, start: float, code: ErrorCode, message: str,
                 validation: InputValidationResult, incomplete: bool = False) -> TaskResult:
        if code == ErrorCode.CANCELLED:
            status, vstatus = TaskStatus.CANCELLED, ValidationStatus.NOT_CHECKED
        else:
            status = TaskStatus.FAILED
            if incomplete:      # 轉換中斷或輸出數量不足
                vstatus = ValidationStatus.INCOMPLETE
            elif code == ErrorCode.VALIDATION_FAILED:
                vstatus = ValidationStatus.INVALID
            else:
                vstatus = ValidationStatus.NOT_CHECKED
        return TaskResult(task.task_id, task.source_path, task.target, status, vstatus,
                          time.monotonic() - start, warnings=list(validation.warnings),
                          error_code=code, message=message, suggestion=SUGGESTIONS[code])
