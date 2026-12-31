from pathlib import Path

from universal_converter.core.base_converter import BaseConverter
from universal_converter.core.conversion_matrix import get_policy
from universal_converter.core.conversion_registry import (
    MSG_BATCH_INCOMPATIBLE, MSG_NO_EVIDENCE, MSG_NO_FILES, MSG_NO_TARGETS, MSG_NOT_IMPLEMENTED,
    ConversionRegistry, engines_from_environment,
)
from universal_converter.models.capability import Engine, PolicyEntry
from universal_converter.models.enums import CapabilityStatus as S, DocFormat as F
from universal_converter.utils.environment import EngineStatus, EnvironmentReport, PackageStatus

ALL_ENGINES = set(Engine)
EVIDENCE = ("tests/unit/test_conversion_registry.py::test_dummy_evidence",)


def test_dummy_evidence():
    """供假政策引用的測試依據。"""


class FakeConverter(BaseConverter):
    def __init__(self, pairs, engines=(Engine.PDFIUM,), warnings=(), name="fake"):
        self.pairs = set(pairs)
        self.engines = tuple(engines)
        self.warnings = list(warnings)
        self.name = name

    def get_capabilities(self):
        return self.pairs

    def get_warnings(self, source, target):
        return self.warnings

    def validate_input(self, source_path: Path, source):
        raise NotImplementedError

    def convert(self, source_path, output_path, source, target):
        raise NotImplementedError

    def validate_output(self, output_path, target):
        raise NotImplementedError


def make_policy(table):
    """table: {(src, tgt): PolicyEntry}，其餘組合 DISABLED。"""
    return lambda s, t: table.get((s, t), PolicyEntry(S.DISABLED, "未開放"))


OK = PolicyEntry(S.ENABLED, evidence=EVIDENCE)
WARN = PolicyEntry(S.ENABLED_WITH_WARNING, warnings=("可能遺失排版",), evidence=EVIDENCE)


# ── 單一組合 ──

def test_real_policy_without_converters_disables_everything():
    reg = ConversionRegistry(ALL_ENGINES)
    summary = reg.summary()
    assert summary[S.ENABLED] == 0 and summary[S.ENABLED_WITH_WARNING] == 0
    assert summary[S.DISABLED] == 13 * 12


def test_real_policy_rejected_pair_stays_disabled_even_with_converter():
    conv = FakeConverter({(F.PDF, F.PPTX)})
    cap = ConversionRegistry(ALL_ENGINES, [conv]).get_capability(F.PDF, F.PPTX)
    assert cap.status == S.DISABLED
    assert cap.reason == get_policy(F.PDF, F.PPTX).reason


def test_enabled_when_policy_converter_and_engine_all_ok():
    reg = ConversionRegistry({Engine.PDFIUM}, [FakeConverter({(F.PDF, F.PNG)})],
                             make_policy({(F.PDF, F.PNG): OK}))
    cap = reg.get_capability(F.PDF, F.PNG)
    assert cap.status == S.ENABLED and cap.selectable and not cap.requires_confirmation


def test_policy_enabled_without_evidence_is_disabled():
    reg = ConversionRegistry(ALL_ENGINES, [FakeConverter({(F.PDF, F.PNG)})],
                             make_policy({(F.PDF, F.PNG): PolicyEntry(S.ENABLED)}))
    cap = reg.get_capability(F.PDF, F.PNG)
    assert cap.status == S.DISABLED and cap.reason == MSG_NO_EVIDENCE


def test_no_converter_is_disabled():
    reg = ConversionRegistry(ALL_ENGINES, [], make_policy({(F.PDF, F.PNG): OK}))
    cap = reg.get_capability(F.PDF, F.PNG)
    assert cap.status == S.DISABLED and cap.reason == MSG_NOT_IMPLEMENTED


def test_missing_engine_is_disabled_with_engine_name():
    conv = FakeConverter({(F.DOCX, F.PDF)}, engines=(Engine.LIBREOFFICE,))
    reg = ConversionRegistry(ALL_ENGINES - {Engine.LIBREOFFICE}, [conv], make_policy({(F.DOCX, F.PDF): OK}))
    cap = reg.get_capability(F.DOCX, F.PDF)
    assert cap.status == S.DISABLED and "LibreOffice" in cap.reason


def test_warning_policy_requires_confirmation():
    reg = ConversionRegistry(ALL_ENGINES, [FakeConverter({(F.PDF, F.DOCX)})], make_policy({(F.PDF, F.DOCX): WARN}))
    cap = reg.get_capability(F.PDF, F.DOCX)
    assert cap.status == S.ENABLED_WITH_WARNING and cap.requires_confirmation
    assert cap.warnings == ("可能遺失排版",)


def test_converter_dynamic_warning_upgrades_to_warning():
    conv = FakeConverter({(F.PDF, F.PNG)}, warnings=["多頁會輸出多個檔案"])
    reg = ConversionRegistry(ALL_ENGINES, [conv], make_policy({(F.PDF, F.PNG): OK}))
    assert reg.get_capability(F.PDF, F.PNG).status == S.ENABLED_WITH_WARNING


def test_falls_back_to_converter_whose_engines_are_available():
    a = FakeConverter({(F.DOCX, F.PDF)}, engines=(Engine.LIBREOFFICE,), name="a")
    b = FakeConverter({(F.DOCX, F.PDF)}, engines=(Engine.PYTHON_DOCX,), name="b")
    reg = ConversionRegistry({Engine.PYTHON_DOCX}, [a, b], make_policy({(F.DOCX, F.PDF): OK}))
    assert reg.find_converter(F.DOCX, F.PDF) is b
    assert reg.get_capability(F.DOCX, F.PDF).status == S.ENABLED


def test_targets_for_lists_12_targets_excluding_self():
    caps = ConversionRegistry(ALL_ENGINES).targets_for(F.DOCX)
    assert len(caps) == 12 and all(c.target != F.DOCX for c in caps)


# ── 批次（共同輸出格式）──

def _batch_registry():
    conv = FakeConverter({(F.DOCX, F.PDF), (F.DOCX, F.TXT), (F.MD, F.PDF), (F.MD, F.HTML)})
    return ConversionRegistry(ALL_ENGINES, [conv], make_policy({
        (F.DOCX, F.PDF): OK, (F.DOCX, F.TXT): OK, (F.MD, F.PDF): WARN, (F.MD, F.HTML): OK,
    }))


def test_batch_only_common_targets_selectable():
    opts = _batch_registry().batch_options([F.DOCX, F.MD, F.DOCX])
    assert opts.selectable_targets == [F.PDF]
    assert opts.message == ""


def test_batch_disabled_target_explains_which_source_blocks_it():
    opts = _batch_registry().batch_options([F.DOCX, F.MD])
    txt = next(o for o in opts.options if o.target == F.TXT)
    assert txt.status == S.DISABLED
    assert any(r.startswith("MD → TXT：") for r in txt.reasons)


def test_batch_warning_from_any_source_propagates():
    opts = _batch_registry().batch_options([F.DOCX, F.MD])
    pdf = next(o for o in opts.options if o.target == F.PDF)
    assert pdf.status == S.ENABLED_WITH_WARNING
    assert pdf.warnings == ("MD → PDF：可能遺失排版",)


def test_batch_with_no_common_target_asks_to_split():
    conv = FakeConverter({(F.DOCX, F.TXT), (F.MD, F.HTML)})
    reg = ConversionRegistry(ALL_ENGINES, [conv], make_policy({(F.DOCX, F.TXT): OK, (F.MD, F.HTML): OK}))
    opts = reg.batch_options([F.DOCX, F.MD])
    assert opts.selectable_targets == []
    assert opts.message == MSG_BATCH_INCOMPATIBLE


def test_single_source_excludes_same_format_and_reports_no_targets():
    opts = ConversionRegistry(ALL_ENGINES).batch_options([F.PDF])
    assert F.PDF not in [o.target for o in opts.options]
    assert len(opts.options) == 12
    assert opts.message == MSG_NO_TARGETS


def test_batch_with_no_files():
    opts = ConversionRegistry(ALL_ENGINES).batch_options([])
    assert opts.options == [] and opts.message == MSG_NO_FILES


# ── 環境 → 引擎 ──

def test_engines_from_environment():
    report = EnvironmentReport("3.12", True, [
        PackageStatus("pypdfium2", True, "5.16.1"), PackageStatus("Pillow", False), PackageStatus("PySide6", True),
    ], EngineStatus("LibreOffice", True, "x"))
    assert engines_from_environment(report) == {Engine.PDFIUM, Engine.LIBREOFFICE}


def test_engines_from_environment_without_libreoffice():
    report = EnvironmentReport("3.12", True, [], EngineStatus("LibreOffice", False))
    assert Engine.LIBREOFFICE not in engines_from_environment(report)
