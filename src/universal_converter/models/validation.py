"""輸入驗證結果模型。"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from universal_converter.models.enums import DocFormat, ErrorCode, ValidationStatus


@dataclass(frozen=True)
class FileFingerprint:
    """用於轉換前確認來源檔自驗證後未被修改。"""
    size: int
    mtime_ns: int

    @classmethod
    def of(cls, path: Path) -> FileFingerprint:
        st = path.stat()
        return cls(st.st_size, st.st_mtime_ns)


@dataclass
class InputValidationResult:
    path: Path
    status: ValidationStatus
    detected_format: DocFormat | None = None
    error_code: ErrorCode | None = None
    message: str = ""                              # 使用者可理解的摘要
    warnings: list[str] = field(default_factory=list)
    details: dict = field(default_factory=dict)    # 頁數、工作表、編碼等
    fingerprint: FileFingerprint | None = None

    @property
    def is_usable(self) -> bool:
        return self.status in (ValidationStatus.VALID, ValidationStatus.VALID_WITH_WARNING)

    def has_changed(self) -> bool:
        """來源檔是否已被刪除或修改（需重新驗證）。"""
        if self.fingerprint is None:
            return True
        try:
            return FileFingerprint.of(self.path) != self.fingerprint
        except OSError:
            return True
