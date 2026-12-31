"""以實際偵測到的環境建立白名單，確認目前狀態與報告產生器正常。"""
import importlib.util
from pathlib import Path

from universal_converter.converters import all_converters, build_registry
from universal_converter.core.conversion_matrix import VERIFIED
from universal_converter.models.enums import CapabilityStatus as S
from universal_converter.utils.environment import collect_environment

ROOT = Path(__file__).resolve().parents[2]


def test_real_registry_only_opens_verified_pairs():
    reg = build_registry(collect_environment())
    summary = reg.summary()
    assert sum(summary.values()) == 156
    opened = summary[S.ENABLED] + summary[S.ENABLED_WITH_WARNING]
    # 開放數量不可能超過已驗證政策數
    assert opened <= len(VERIFIED)
    if not all_converters():
        assert opened == 0


def test_capability_report_renders_full_matrix():
    spec = importlib.util.spec_from_file_location("capability_report", ROOT / "scripts" / "capability_report.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    text = mod.render()
    assert text.count("| **") == 13
    assert "PDF → PPTX" in text and "投影片結構還原" in text


def test_all_verified_pairs_open_in_full_environment():
    """套件與 LibreOffice 齊全時，每個已驗證組合都必須實際開放，且狀態與政策一致。"""
    report = collect_environment()
    if not report.core_ok:
        import pytest
        pytest.skip("核心套件不齊全")
    reg = build_registry(report)
    for (s, t), policy in VERIFIED.items():
        cap = reg.get_capability(s, t)
        assert cap.status == policy.status, (s, t, cap.reason)
        assert set(policy.warnings) <= set(cap.warnings)


def test_evidence_ids_are_collectable_exactly():
    """meta-test 只檢查測試函式存在；這裡讓 pytest 逐一收集完整 ID（含參數），確保沒有拼錯。"""
    import subprocess
    import sys
    ids = sorted({e for p in VERIFIED.values() for e in p.evidence})
    r = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", *ids],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
