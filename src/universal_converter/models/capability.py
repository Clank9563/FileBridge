"""轉換能力相關資料模型。"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from universal_converter.models.enums import CapabilityStatus, DocFormat


class Engine(str, Enum):
    LIBREOFFICE = "LibreOffice"
    PDFIUM = "pypdfium2"
    PYPDF = "pypdf"
    PILLOW = "Pillow"
    PYTHON_DOCX = "python-docx"
    OPENPYXL = "openpyxl"
    PYTHON_PPTX = "python-pptx"
    MARKDOWN = "Markdown"
    BS4 = "beautifulsoup4"


@dataclass(frozen=True)
class PolicyEntry:
    """政策層：某個轉換組合經評估後的開放決定。

    ENABLED / ENABLED_WITH_WARNING 必須附上 evidence（pytest 測試 ID），由 meta-test 強制檢查。
    """
    status: CapabilityStatus
    reason: str = ""                       # DISABLED 時顯示給使用者的原因
    warnings: tuple[str, ...] = ()         # ENABLED_WITH_WARNING 時的已知限制
    evidence: tuple[str, ...] = ()         # 測試依據：tests/... 中的測試 ID
    planned: bool = False                  # 是否在開發計畫內（尚未完成驗證）


@dataclass(frozen=True)
class Capability:
    """執行期計算後的實際轉換能力（政策 ∧ 實作 ∧ 引擎可用）。"""
    source: DocFormat
    target: DocFormat
    status: CapabilityStatus
    reason: str = ""
    warnings: tuple[str, ...] = ()
    engines: tuple[Engine, ...] = ()

    @property
    def selectable(self) -> bool:
        return self.status != CapabilityStatus.DISABLED

    @property
    def requires_confirmation(self) -> bool:
        return self.status == CapabilityStatus.ENABLED_WITH_WARNING


@dataclass(frozen=True)
class TargetOption:
    """批次（多個來源格式）情境下，某個目標格式的整體可用性。"""
    target: DocFormat
    status: CapabilityStatus
    reasons: tuple[str, ...] = ()          # DISABLED 原因（可能來自不同來源格式）
    warnings: tuple[str, ...] = ()

    @property
    def selectable(self) -> bool:
        return self.status != CapabilityStatus.DISABLED


@dataclass
class BatchOptions:
    options: list[TargetOption] = field(default_factory=list)
    message: str = ""                      # 例如「無共同輸出格式，請分批轉換」

    @property
    def selectable_targets(self) -> list[DocFormat]:
        return [o.target for o in self.options if o.selectable]
