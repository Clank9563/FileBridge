"""端對端整合測試：與 GUI 相同的入口（ConversionManager）、真實環境（含隨附的 LibreOffice）、真實文件。

- 47 組開放的轉換 × 正常／豐富／特殊字元樣本：成功、輸出可重新開啟、來源不變、暫存清空、留下轉換紀錄。
- 每組開放轉換 × 空白文件：成功或明確拒絕，絕不發生內部錯誤或留下輸出。
- 損壞、0 位元組的文件：即使繞過 GUI 直接交給 Manager 也不會轉換。
- 副檔名錯誤的文件：以實際格式轉換。
- 未開放的組合：一律拒絕。
- 特殊檔名：中文、空白、emoji、符號、超長檔名都能完整轉換並保留原檔名。
"""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest

from pdf_tools import stacked_text
from universal_converter.core.conversion_manager import ConversionTask, new_task_id
from universal_converter.core.conversion_matrix import VERIFIED
from universal_converter.gui.app import create_manager
from universal_converter.models.enums import DocFormat as F, ErrorCode, TaskStatus, ValidationStatus
from universal_converter.utils.environment import collect_environment
from universal_converter.validators.format_detector import TEXT_FORMATS, detect_format
from universal_converter.validators.output_validator import check_output

pytestmark = pytest.mark.requires_libreoffice

LEGACY = {F.DOC: "doc", F.PPT: "ppt"}
KINDS = ("normal", "rich", "special")


@pytest.fixture(scope="module")
def manager(soffice, tmp_path_factory):
    root = tmp_path_factory.mktemp("e2e_manager")
    return create_manager(collect_environment(), root / "converter.log", root / "temp", root / "data")


def _sample(samples, lo_samples, fmt: F, kind: str) -> Path | None:
    if fmt in LEGACY:
        return lo_samples.get(f"{LEGACY[fmt]}_{kind}")
    return samples.get((fmt.value, kind))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _stage(src: Path, dest_dir: Path, name: str | None = None) -> Path:
    """複製到獨立資料夾，同時用來確認轉換不會在來源資料夾留下任何檔案（例如 .~lock）。"""
    dest_dir.mkdir(parents=True, exist_ok=True)
    return Path(shutil.copy2(src, dest_dir / (name or src.name)))


def _run(manager, path: Path, target: F, out_dir: Path, validation=None):
    v = validation or manager.validate(path)
    out_dir.mkdir(parents=True, exist_ok=True)
    return v, manager.run(ConversionTask(new_task_id(), v, target, out_dir))


def _assert_clean(manager, src_dir: Path, src: Path, before: str) -> None:
    assert _sha(src) == before, "來源文件不可被修改"
    assert sorted(p.name for p in src_dir.iterdir()) == [src.name], "來源資料夾不應出現其他檔案"
    assert not any(manager.temp.root.iterdir()), "暫存目錄應已清空"


def _assert_success(manager, r, source: F, target: F, out_dir: Path) -> None:
    assert r.succeeded, f"{r.error_code}: {r.message}"
    cap = manager.registry.get_capability(source, target)
    assert set(cap.warnings) <= set(r.warnings), "轉換前提示的品質警告也要出現在結果中"
    assert (r.status == TaskStatus.COMPLETED) == (not r.warnings)
    assert r.validation_status == (ValidationStatus.VALID_WITH_WARNING if r.warnings else ValidationStatus.VALID)
    assert r.outputs and all(p.is_file() and out_dir in p.parents for p in r.outputs)
    for p in r.outputs:          # 由測試獨立重新開啟，不只依賴 Manager 的結果
        det = detect_format(p)
        assert det.is_text if target in TEXT_FORMATS else det.format == target, (p, det)
        check_output(p, target)
    assert manager.history.read()[-1]["task_id"] == r.task_id


# ── 47 組開放轉換 ──
VERIFIED_CASES = [
    pytest.param(s, t, k, id=f"{s.value}-{t.value}-{k}")
    for (s, t) in sorted(VERIFIED, key=lambda p: (p[0].value, p[1].value))
    for k in KINDS
    if not (s in LEGACY and k == "special")   # DOC / PPT 由 LibreOffice 從 DOCX / PPTX 產生，只有正常與豐富樣本
]


# 已知且在轉換前提示中說明的拒絕（輸出會是錯誤文件，因此停止轉換）：特殊字元樣本在同一段落／儲存格混用
# 中文、韓文、阿拉伯文、emoji 且未指定東亞字型，PDF 會文字重疊；單一儲存格的長文字超出頁寬會被截斷。
KNOWN_REFUSALS = {
    (F.DOCX, F.PDF, "special"): "文字互相重疊",
    (F.XLSX, F.PDF, "special"): "被截斷",
}
# 文字重疊是否發生取決於電腦上的字型（GitHub 的 Windows 主機就不會發生）。沒有被拒絕時，
# 改為一般成功的檢查，並以 pypdf 讀出每段文字的起點獨立確認真的沒有疊印，避免是偵測漏掉。
FONT_DEPENDENT = {(F.DOCX, F.PDF, "special")}


def test_every_verified_pair_is_covered():
    covered = {(c.values[0], c.values[1]) for c in VERIFIED_CASES}
    assert covered == set(VERIFIED) and len(VERIFIED) == 47


@pytest.mark.parametrize("source, target, kind", VERIFIED_CASES)
def test_verified_pair_end_to_end(manager, samples, lo_samples, tmp_path, source, target, kind):
    src_file = _sample(samples, lo_samples, source, kind)
    assert src_file is not None, "缺少測試樣本"
    src_dir = tmp_path / "src"
    src = _stage(src_file, src_dir)
    before = _sha(src)
    v, r = _run(manager, src, target, tmp_path / "out")
    assert v.is_usable and v.detected_format == source, v.message
    refusal = KNOWN_REFUSALS.get((source, target, kind))
    if refusal and r.succeeded and (source, target, kind) in FONT_DEPENDENT:
        _assert_success(manager, r, source, target, tmp_path / "out")
        assert all(stacked_text(p) == [] for p in r.outputs), "輸出有文字疊印，重疊偵測卻沒有拒絕"
    elif refusal:
        assert r.status == TaskStatus.FAILED and r.error_code == ErrorCode.VALIDATION_FAILED, r.message
        assert r.validation_status == ValidationStatus.INVALID and refusal in r.message
        assert not any((tmp_path / "out").iterdir())
    else:
        _assert_success(manager, r, source, target, tmp_path / "out")
    _assert_clean(manager, src_dir, src, before)


# ── 空白文件 ──
BLANK_CASES = [pytest.param(s, t, id=f"{s.value}-{t.value}") for (s, t) in sorted(
    VERIFIED, key=lambda p: (p[0].value, p[1].value)) if s != F.PPT]   # 沒有空白 PPT 樣本


@pytest.mark.parametrize("source, target", BLANK_CASES)
def test_blank_source_converts_or_is_refused_cleanly(manager, samples, lo_samples, tmp_path, source, target):
    src_file = _sample(samples, lo_samples, source, "blank")
    src_dir = tmp_path / "src"
    src = _stage(src_file, src_dir)
    before = _sha(src)
    v, r = _run(manager, src, target, tmp_path / "out")
    if not v.is_usable:              # 例如空白 CSV：輸入驗證就已判定無效
        assert r.status == TaskStatus.FAILED
    elif r.succeeded:                # 例如空白圖片、空白頁 PDF：忠實轉出
        _assert_success(manager, r, source, target, tmp_path / "out")
    else:                            # 例如空白文件轉文字：明確說明不轉換
        assert r.error_code not in (ErrorCode.INTERNAL_ERROR, None), r.message
        assert r.message and r.suggestion
    if not r.succeeded:
        assert not any((tmp_path / "out").iterdir())
    _assert_clean(manager, src_dir, src, before)


# ── 損壞與 0 位元組 ──
FACTORY_FORMATS = [f for f in F if f not in LEGACY]


@pytest.mark.parametrize("kind", ["empty", "corrupted"])
@pytest.mark.parametrize("source", FACTORY_FORMATS, ids=lambda f: f.value)
def test_unusable_source_is_never_converted(manager, samples, tmp_path, source, kind):
    src_dir = tmp_path / "src"
    src = _stage(samples[(source.value, kind)], src_dir)
    before = _sha(src)
    v = manager.validate(src)
    assert not v.is_usable and v.status == ValidationStatus.INVALID
    targets = [t for (s, t) in VERIFIED if s == source]
    assert targets
    for t in targets:                # 模擬繞過 GUI 防呆直接送出任務
        _, r = _run(manager, src, t, tmp_path / "out", validation=v)
        assert r.status == TaskStatus.FAILED, (t, r.message)
        # 內容為二進位資料的文字檔無法辨識為任何支援格式：UNSUPPORTED_FORMAT
        assert r.error_code in (ErrorCode.INVALID_FILE, ErrorCode.CORRUPTED_FILE, ErrorCode.UNSUPPORTED_FORMAT), \
            (t, r.error_code)
        assert r.suggestion and "Traceback" not in r.message
    assert not any((tmp_path / "out").iterdir())
    _assert_clean(manager, src_dir, src, before)


@pytest.mark.parametrize("name", ["corrupted_doc", "corrupted_ppt"])
def test_corrupted_legacy_office_is_never_converted(manager, lo_samples, tmp_path, name):
    fmt = F.DOC if name.endswith("doc") else F.PPT
    good = lo_samples[f"{fmt.value}_rich"]
    src_dir = tmp_path / "src"
    src = src_dir / f"{name}.{fmt.value}"
    src_dir.mkdir()
    src.write_bytes(good.read_bytes()[: len(good.read_bytes()) // 3])
    v = manager.validate(src)
    if v.is_usable:   # 截斷後 LibreOffice 仍能開啟的部分：轉換結果仍須通過輸出驗證
        _, r = _run(manager, src, F.PDF, tmp_path / "out", validation=v)
        assert r.succeeded or r.error_code not in (ErrorCode.INTERNAL_ERROR, None)
    else:
        _, r = _run(manager, src, F.PDF, tmp_path / "out", validation=v)
        assert r.status == TaskStatus.FAILED and not any((tmp_path / "out").iterdir())


# ── 副檔名錯誤 ──
@pytest.mark.parametrize("source", FACTORY_FORMATS, ids=lambda f: f.value)
def test_wrong_extension_converts_by_actual_format(manager, samples, tmp_path, source):
    src_dir = tmp_path / "src"
    src = _stage(samples[(source.value, "wrong_ext")], src_dir)
    before = _sha(src)
    v = manager.validate(src)
    if source == F.PDF:   # 內容為純文字卻命名為 .pdf：依輸入驗證規則判定無效（可能是偽裝檔案），不轉換
        assert not v.is_usable and "不符" in v.message
        _, r = _run(manager, src, F.PNG, tmp_path / "out", validation=v)
        assert r.status == TaskStatus.FAILED and not any((tmp_path / "out").iterdir())
        _assert_clean(manager, src_dir, src, before)
        return
    assert v.is_usable and v.detected_format != source and v.warnings, v.message
    for target in sorted((t for (s, t) in VERIFIED if s == v.detected_format), key=lambda t: t.value):
        _, r = _run(manager, src, target, tmp_path / f"out_{target.value}", validation=v)
        _assert_success(manager, r, v.detected_format, target, tmp_path / f"out_{target.value}")
    _assert_clean(manager, src_dir, src, before)


# ── 未開放的組合 ──
@pytest.mark.parametrize("source", list(F), ids=lambda f: f.value)
def test_every_unverified_pair_is_refused(manager, samples, lo_samples, tmp_path, source):
    src_file = _sample(samples, lo_samples, source, "normal")
    v = manager.validate(src_file)
    assert v.is_usable
    refused = [t for t in F if t != source and (source, t) not in VERIFIED]
    for t in refused:
        _, r = _run(manager, src_file, t, tmp_path / "out", validation=v)
        assert r.status == TaskStatus.FAILED and r.error_code == ErrorCode.UNSUPPORTED_FORMAT, (t, r.message)
        assert r.message                         # 說明不開放的原因
    assert not any((tmp_path / "out").iterdir())


def test_unverified_pair_count():
    total = sum(1 for s in F for t in F if s != t)
    assert total - len(VERIFIED) == 109


# ── 特殊檔名 ──
SPECIAL_NAMES = [
    "年度報告 2024 最終版",
    "emoji 😀 檔案",
    "符號 a#b%c&d+e=f;g'h",
    "多.個.點.v2",
    "長" * 120,
]


@pytest.mark.parametrize("stem", SPECIAL_NAMES, ids=["cjk-space", "emoji", "symbols", "dots", "long"])
@pytest.mark.parametrize("source, target", [(F.DOCX, F.PDF), (F.DOCX, F.MD), (F.PNG, F.JPG), (F.CSV, F.XLSX)],
                         ids=lambda v: v.value if isinstance(v, F) else None)
def test_special_filenames_end_to_end(manager, samples, tmp_path, stem, source, target):
    src_dir = tmp_path / "s"
    src = _stage(samples[(source.value, "rich")], src_dir, f"{stem}.{source.value}")
    before = _sha(src)
    _, r = _run(manager, src, target, tmp_path / "o")
    _assert_success(manager, r, source, target, tmp_path / "o")
    assert r.output_path.name == f"{stem}.{target.value}"
    _assert_clean(manager, src_dir, src, before)
