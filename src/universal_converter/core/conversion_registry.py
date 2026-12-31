"""Conversion Capability Registry：決定每個轉換組合在目前環境下是否開放。

實際狀態 = 政策（含測試依據） ∧ 已有轉換器實作 ∧ 所需引擎可用。任何一項不成立即為 DISABLED。
"""
from __future__ import annotations

from collections.abc import Callable, Iterable

from universal_converter.core.base_converter import BaseConverter
from universal_converter.core.conversion_matrix import get_policy
from universal_converter.models.capability import (
    BatchOptions, Capability, Engine, PolicyEntry, TargetOption,
)
from universal_converter.models.enums import CapabilityStatus, DocFormat
from universal_converter.utils.environment import EnvironmentReport

D = CapabilityStatus.DISABLED
W = CapabilityStatus.ENABLED_WITH_WARNING
E = CapabilityStatus.ENABLED

MSG_NO_EVIDENCE = "此轉換缺少測試依據，暫不開放。"
MSG_NOT_IMPLEMENTED = "此轉換尚未實作，暫不開放。"
MSG_BATCH_INCOMPATIBLE = "目前選取的文件無法使用相同輸出格式，請分批轉換。"
MSG_NO_TARGETS = "此格式目前沒有可用的輸出格式。"
MSG_NO_FILES = "請先新增文件。"

# Python 套件發佈名稱 → 引擎
_PACKAGE_ENGINES = {
    "pypdfium2": Engine.PDFIUM, "pypdf": Engine.PYPDF, "Pillow": Engine.PILLOW,
    "python-docx": Engine.PYTHON_DOCX, "openpyxl": Engine.OPENPYXL,
    "python-pptx": Engine.PYTHON_PPTX, "Markdown": Engine.MARKDOWN, "beautifulsoup4": Engine.BS4,
}


def engines_from_environment(report: EnvironmentReport) -> set[Engine]:
    engines = {_PACKAGE_ENGINES[p.name] for p in report.packages
               if p.available and p.name in _PACKAGE_ENGINES}
    if report.libreoffice is not None and report.libreoffice.available:
        engines.add(Engine.LIBREOFFICE)
    return engines


def _label(source: DocFormat, target: DocFormat) -> str:
    return f"{source.value.upper()} → {target.value.upper()}"


class ConversionRegistry:
    def __init__(self, available_engines: set[Engine],
                 converters: Iterable[BaseConverter] = (),
                 policy: Callable[[DocFormat, DocFormat], PolicyEntry] = get_policy):
        self._engines = set(available_engines)
        self._converters: list[BaseConverter] = list(converters)
        self._policy = policy

    @property
    def available_engines(self) -> set[Engine]:
        return set(self._engines)

    def register(self, converter: BaseConverter) -> None:
        self._converters.append(converter)

    def find_converter(self, source: DocFormat, target: DocFormat) -> BaseConverter | None:
        """依註冊順序回傳第一個實作此組合且引擎齊全的轉換器。"""
        for conv in self._converters:
            if conv.can_convert(source, target) and set(conv.engines) <= self._engines:
                return conv
        return None

    def get_capability(self, source: DocFormat, target: DocFormat) -> Capability:
        policy = self._policy(source, target)
        if policy.status == D:
            return Capability(source, target, D, policy.reason)
        # 縱深防禦：即使政策誤設為開放，缺少測試依據仍不開放
        if not policy.evidence:
            return Capability(source, target, D, MSG_NO_EVIDENCE)

        implementers = [c for c in self._converters if c.can_convert(source, target)]
        if not implementers:
            return Capability(source, target, D, MSG_NOT_IMPLEMENTED)
        conv = self.find_converter(source, target)
        if conv is None:
            missing = sorted({e.value for c in implementers for e in c.engines} - {e.value for e in self._engines})
            return Capability(source, target, D,
                              f"此轉換需要 {', '.join(missing)}，但目前環境中無法使用。")

        warnings = tuple(dict.fromkeys([*policy.warnings, *conv.get_warnings(source, target)]))
        status = W if (policy.status == W or warnings) else E
        return Capability(source, target, status, "", warnings, conv.engines)

    def targets_for(self, source: DocFormat) -> list[Capability]:
        """來源格式對其他 12 種格式的能力（含 DISABLED 及原因，供 GUI 顯示）。"""
        return [self.get_capability(source, t) for t in DocFormat if t != source]

    def batch_options(self, sources: Iterable[DocFormat]) -> BatchOptions:
        """多個來源格式共同支援的輸出格式：每個來源都必須可轉換，目標才可選。"""
        srcs = list(dict.fromkeys(sources))
        if not srcs:
            return BatchOptions([], MSG_NO_FILES)

        options: list[TargetOption] = []
        for target in DocFormat:
            if srcs == [target]:
                continue  # 單一來源時不列出相同格式
            caps = [self.get_capability(s, target) for s in srcs]
            disabled = [c for c in caps if not c.selectable]
            if disabled:
                reasons = tuple(dict.fromkeys(f"{_label(c.source, target)}：{c.reason}" for c in disabled))
                options.append(TargetOption(target, D, reasons=reasons))
                continue
            warnings = tuple(dict.fromkeys(
                f"{_label(c.source, target)}：{w}" for c in caps for w in c.warnings))
            options.append(TargetOption(target, W if warnings else E, warnings=warnings))

        message = ""
        if not any(o.selectable for o in options):
            message = MSG_BATCH_INCOMPATIBLE if len(srcs) > 1 else MSG_NO_TARGETS
        return BatchOptions(options, message)

    def summary(self) -> dict[CapabilityStatus, int]:
        """目前環境下各狀態的組合數（不含相同格式）。"""
        counts = {s: 0 for s in CapabilityStatus}
        for s in DocFormat:
            for c in self.targets_for(s):
                counts[c.status] += 1
        return counts
