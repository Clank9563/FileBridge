"""政策矩陣的完整性檢查，包含「開放必須有測試依據」的強制規則。"""
import ast
from itertools import product
from pathlib import Path

import pytest

from universal_converter.core import conversion_matrix as m
from universal_converter.models.enums import CapabilityStatus, DocFormat as F

ROOT = Path(__file__).resolve().parents[2]
D = CapabilityStatus.DISABLED


def evidence_exists(node_id: str) -> bool:
    """檢查 'tests/x.py::test_name' 或 'tests/x.py::TestClass::test_name' 是否實際存在。"""
    path, _, rest = node_id.partition("::")
    file = ROOT / path
    if not rest or not file.is_file():
        return False
    names = rest.split("::")
    nodes = ast.parse(file.read_text(encoding="utf-8")).body
    for name in names:
        name = name.split("[")[0]  # 參數化測試
        match = next((n for n in nodes if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name == name), None)
        if match is None:
            return False
        nodes = getattr(match, "body", [])
    return True


def test_matrix_covers_all_169_pairs():
    assert len(m.all_policies()) == 13 * 13


def test_every_pair_has_explicit_decision():
    """除相同格式外，每個組合都必須屬於 PLANNED、REJECTED 或 VERIFIED，不留未評估組合。"""
    unevaluated = [(s, t) for s, t in product(F, F)
                   if s != t and (s, t) not in m.PLANNED and (s, t) not in m.REJECTED and (s, t) not in m.VERIFIED]
    assert unevaluated == []


def test_planned_rejected_verified_are_disjoint():
    assert not (m.PLANNED & set(m.REJECTED))
    assert not (set(m.VERIFIED) & set(m.REJECTED))


def test_same_format_disabled():
    for f in F:
        assert m.get_policy(f, f).status == D
        assert m.get_policy(f, f).reason == m.MSG_SAME_FORMAT


def test_every_disabled_pair_has_user_facing_reason():
    for key, p in m.all_policies().items():
        if p.status == D:
            assert p.reason.strip(), key


def test_enabled_pairs_must_have_existing_test_evidence():
    for key, p in m.all_policies().items():
        if p.status != D:
            assert p.evidence, f"{key} 已開放但沒有測試依據"
            for node in p.evidence:
                assert evidence_exists(node), f"{key} 的測試依據不存在：{node}"


def test_warning_pairs_must_list_warnings():
    for key, p in m.all_policies().items():
        if p.status == CapabilityStatus.ENABLED_WITH_WARNING:
            assert p.warnings, key


@pytest.mark.parametrize("node_id, expected", [
    ("tests/unit/test_conversion_matrix.py::test_same_format_disabled", True),
    ("tests/unit/test_conversion_matrix.py::test_does_not_exist", False),
    ("tests/unit/nope.py::test_x", False),
    ("tests/unit/test_conversion_matrix.py", False),
])
def test_evidence_checker_detects_missing_tests(node_id, expected):
    assert evidence_exists(node_id) is expected


def test_legacy_formats_are_source_only():
    for s in F:
        for t in (F.DOC, F.PPT):
            if s != t:
                assert m.get_policy(s, t).status == D
                assert "DOCX 或 PPTX" in m.get_policy(s, t).reason


def test_images_to_text_formats_rejected_for_ocr():
    for img in (F.PNG, F.JPG, F.WEBP):
        for t in (F.DOCX, F.TXT, F.MD, F.HTML, F.CSV, F.XLSX, F.PPTX):
            assert "OCR" in m.get_policy(img, t).reason


def test_pdf_to_pptx_reason_matches_spec():
    assert "投影片結構還原" in m.get_policy(F.PDF, F.PPTX).reason


def test_planned_pairs_are_disabled_until_verified():
    for key in m.PLANNED - set(m.VERIFIED):
        p = m.get_policy(*key)
        assert p.status == D and p.planned
