"""Conversion Manager：以真實文件走完整流程（再檢查 → 暫存轉換 → 輸出驗證 → 安全放置 → 清理）。

只有「轉換器拋出非預期例外」與「轉換器交出無效輸出」兩項使用測試用轉換器，
因為測試的是 Manager 的錯誤處理，而不是任何引擎的轉換能力。
"""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest
from PIL import Image

from pdf_tools import page_count
from universal_converter.core.base_converter import BaseConverter
from universal_converter.core.conversion_manager import (
    SUGGESTIONS, ConversionManager, ConversionTask, NamingMode, new_task_id,
)
from universal_converter.core.conversion_registry import ConversionRegistry
from universal_converter.core.temp_manager import TempManager
from universal_converter.gui.app import create_manager
from universal_converter.models.capability import Engine, PolicyEntry
from universal_converter.models.enums import CapabilityStatus, DocFormat as F, ErrorCode, TaskStatus, ValidationStatus
from universal_converter.models.errors import ConverterError, IncompleteOutputError
from universal_converter.utils.environment import collect_environment
from universal_converter.validators.input_validator import InputValidator


@pytest.fixture(scope="module")
def env_no_lo():
    return collect_environment(include_libreoffice=False)


@pytest.fixture
def manager(env_no_lo, tmp_path) -> ConversionManager:
    return create_manager(env_no_lo, tmp_path / "converter.log", tmp_path / "temp", tmp_path / "data")


@pytest.fixture
def out_dir(tmp_path) -> Path:
    d = tmp_path / "out"
    d.mkdir()
    return d


def _copy(src: Path, dest_dir: Path, name: str | None = None) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    return Path(shutil.copy2(src, dest_dir / (name or src.name)))


def _task(manager, path: Path, target: F, out_dir: Path, naming=NamingMode.NUMBERED) -> ConversionTask:
    v = manager.validate(path)
    assert v.is_usable, v.message
    return ConversionTask(new_task_id(), v, target, out_dir, naming)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _temp_is_empty(manager) -> bool:
    return not any(manager.temp.root.iterdir())


# ── 成功流程 ──
def test_single_file_success_is_placed_and_temp_cleaned(manager, samples, out_dir, tmp_path):
    src = _copy(samples[("png", "rich")], tmp_path / "src")
    before = _sha(src)
    r = manager.run(_task(manager, src, F.WEBP, out_dir))
    assert r.status == TaskStatus.COMPLETED and r.validation_status == ValidationStatus.VALID
    assert r.output_path == out_dir / "rich.webp" and r.outputs == [r.output_path]
    with Image.open(r.output_path) as im:
        assert im.format == "WEBP"
    assert _sha(src) == before            # 不修改來源
    assert _temp_is_empty(manager)


def test_warning_pair_reports_warnings(manager, samples, out_dir):
    r = manager.run(_task(manager, samples[("png", "normal")], F.JPG, out_dir))
    assert r.status == TaskStatus.COMPLETED_WITH_WARNING
    assert r.validation_status == ValidationStatus.VALID_WITH_WARNING and r.warnings


def test_multi_page_output_goes_to_new_folder_without_overwriting(manager, samples, out_dir):
    src = samples[("pdf", "rich")]
    pages = page_count(src)
    assert pages > 1
    existing = out_dir / "rich"
    existing.mkdir()
    (existing / "rich_p001.png").write_bytes(b"user's own file")
    r = manager.run(_task(manager, src, F.PNG, out_dir))
    assert r.succeeded
    assert r.output_path == out_dir / "rich (2)" and len(r.outputs) == pages
    assert all(p.parent == r.output_path for p in r.outputs)
    assert (existing / "rich_p001.png").read_bytes() == b"user's own file"
    assert _temp_is_empty(manager)


def test_existing_output_file_is_never_overwritten(manager, samples, out_dir):
    (out_dir / "normal.webp").write_bytes(b"keep")
    (out_dir / "normal (2).webp").write_bytes(b"keep2")
    r = manager.run(_task(manager, samples[("png", "normal")], F.WEBP, out_dir))
    assert r.output_path == out_dir / "normal (3).webp"
    assert (out_dir / "normal.webp").read_bytes() == b"keep"
    assert (out_dir / "normal (2).webp").read_bytes() == b"keep2"


def test_output_into_source_folder_keeps_source(manager, samples, tmp_path):
    src = _copy(samples[("png", "normal")], tmp_path / "same", "pic.png")
    (tmp_path / "same" / "pic.jpg").write_bytes(b"other")
    r = manager.run(_task(manager, src, F.JPG, src.parent))
    assert r.output_path == src.parent / "pic (2).jpg"
    assert (src.parent / "pic.jpg").read_bytes() == b"other"
    assert src.is_file()


def test_timestamp_naming(manager, samples, out_dir):
    r = manager.run(_task(manager, samples[("png", "normal")], F.WEBP, out_dir, NamingMode.TIMESTAMP))
    assert r.output_path.name.startswith("normal_") and r.output_path.suffix == ".webp"
    assert len(r.output_path.stem) == len("normal_20261228-101010")


# ── 轉換前再檢查 ──
def test_source_deleted_after_validation(manager, samples, tmp_path, out_dir):
    src = _copy(samples[("png", "normal")], tmp_path / "src")
    task = _task(manager, src, F.WEBP, out_dir)
    src.unlink()
    r = manager.run(task)
    assert r.status == TaskStatus.FAILED and r.error_code == ErrorCode.INVALID_FILE
    assert "不存在" in r.message and r.suggestion == SUGGESTIONS[ErrorCode.INVALID_FILE]
    assert not any(out_dir.iterdir())


def test_source_corrupted_after_validation_is_revalidated(manager, samples, tmp_path, out_dir):
    src = _copy(samples[("png", "normal")], tmp_path / "src")
    task = _task(manager, src, F.WEBP, out_dir)
    src.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 50)
    r = manager.run(task)
    assert r.status == TaskStatus.FAILED and "已變更" in r.message
    assert not any(out_dir.iterdir())


def test_source_modified_but_still_valid_is_converted(manager, samples, tmp_path, out_dir):
    src = _copy(samples[("png", "normal")], tmp_path / "src", "pic.png")
    task = _task(manager, src, F.WEBP, out_dir)
    shutil.copy2(samples[("png", "rich")], src)
    r = manager.run(task)
    assert r.succeeded
    with Image.open(samples[("png", "rich")]) as a, Image.open(r.output_path) as b:
        assert a.size == b.size     # 轉換的是修改後的內容


def test_source_changed_to_other_format_is_rejected(manager, samples, tmp_path, out_dir):
    src = _copy(samples[("png", "normal")], tmp_path / "src", "pic.png")
    task = _task(manager, src, F.WEBP, out_dir)
    with Image.open(samples[("png", "normal")]) as im:
        im.convert("RGB").save(src, "JPEG")     # 副檔名仍為 .png，內容改成 JPG
    r = manager.run(task)
    assert r.status == TaskStatus.FAILED and "已變更" in r.message
    assert not any(out_dir.iterdir())


def test_disabled_pair_is_refused(manager, samples, out_dir):
    v = manager.validate(samples[("png", "normal")])
    r = manager.run(ConversionTask(new_task_id(), v, F.DOCX, out_dir))   # 需要 OCR，政策不開放
    assert r.status == TaskStatus.FAILED and r.error_code == ErrorCode.UNSUPPORTED_FORMAT
    assert "OCR" in r.message


def test_missing_engine_is_reported(manager, samples, out_dir):
    # manager 以不含 LibreOffice 的環境建立
    v = manager.validate(samples[("txt", "normal")])
    r = manager.run(ConversionTask(new_task_id(), v, F.PDF, out_dir))
    assert r.status == TaskStatus.FAILED and r.error_code == ErrorCode.ENGINE_NOT_AVAILABLE
    assert "LibreOffice" in r.message and not any(out_dir.iterdir())


def test_missing_output_dir(manager, samples, tmp_path):
    r = manager.run(_task(manager, samples[("png", "normal")], F.WEBP, tmp_path / "nope"))
    assert r.error_code == ErrorCode.OUTPUT_PERMISSION_DENIED


def test_insufficient_disk_space(manager, samples, out_dir, monkeypatch):
    import universal_converter.core.conversion_manager as cm
    monkeypatch.setattr(cm.shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(10, 10, 1))
    r = manager.run(_task(manager, samples[("png", "normal")], F.WEBP, out_dir))
    assert r.error_code == ErrorCode.INSUFFICIENT_DISK_SPACE
    assert not any(out_dir.iterdir())


def test_cancelled_before_start(manager, samples, out_dir):
    r = manager.run(_task(manager, samples[("png", "normal")], F.WEBP, out_dir), cancelled=lambda: True)
    assert r.status == TaskStatus.CANCELLED and r.error_code == ErrorCode.CANCELLED
    assert not any(out_dir.iterdir()) and _temp_is_empty(manager)


def test_cancel_during_conversion_discards_output(manager, samples, out_dir):
    calls = iter([False, True])     # 開始前未取消，轉換完成後已取消
    r = manager.run(_task(manager, samples[("png", "normal")], F.WEBP, out_dir), cancelled=lambda: next(calls))
    assert r.status == TaskStatus.CANCELLED
    assert not any(out_dir.iterdir()) and _temp_is_empty(manager)


# ── 轉換器異常（測試用轉換器） ──
class _Boom(BaseConverter):
    name = "boom"
    engines = (Engine.PILLOW,)

    def __init__(self, mode):
        self.mode = mode

    def get_capabilities(self):
        return {(F.PNG, F.WEBP)}

    def validate_input(self, source_path, source):
        pass

    def convert(self, source_path, output_path, source, target):
        if self.mode in ("quality", "incomplete"):
            with Image.open(source_path) as im:
                im.save(output_path, "WEBP", lossless=True, exact=True)
            return [output_path]
        output_path.write_bytes(b"not a webp")
        if self.mode == "raise":
            raise KeyError("內部錯誤")
        if self.mode == "timeout":
            raise ConverterError(ErrorCode.TIMEOUT, "轉換逾時。")
        return [output_path]

    def check_integrity(self, source_path, source, outputs, target):
        if self.mode == "quality":
            return ["測試用品質警告"]
        if self.mode == "incomplete":
            raise IncompleteOutputError("測試用：輸出不完整")
        return super().check_integrity(source_path, source, outputs, target)


def _fake_manager(mode, tmp_path) -> ConversionManager:
    policy = lambda s, t: PolicyEntry(CapabilityStatus.ENABLED, evidence=("test",))  # noqa: E731
    reg = ConversionRegistry({Engine.PILLOW}, [_Boom(mode)], policy)
    return ConversionManager(reg, InputValidator(), TempManager(tmp_path / "temp"), tmp_path / "log.txt")


@pytest.mark.parametrize("mode, code, vstatus", [
    ("raise", ErrorCode.INTERNAL_ERROR, ValidationStatus.NOT_CHECKED),
    ("invalid", ErrorCode.VALIDATION_FAILED, ValidationStatus.INVALID),
    ("incomplete", ErrorCode.VALIDATION_FAILED, ValidationStatus.INCOMPLETE),
    ("timeout", ErrorCode.TIMEOUT, ValidationStatus.INCOMPLETE),
])
def test_converter_failures_leave_no_output(mode, code, vstatus, samples, out_dir, tmp_path):
    m = _fake_manager(mode, tmp_path)
    r = m.run(_task(m, samples[("png", "normal")], F.WEBP, out_dir))
    assert r.status == TaskStatus.FAILED and r.error_code == code
    assert "Traceback" not in r.message and "KeyError" not in r.message
    assert r.validation_status == vstatus
    assert not any(out_dir.iterdir()) and _temp_is_empty(m)


def test_integrity_warning_marks_result_with_warning(samples, out_dir, tmp_path):
    m = _fake_manager("quality", tmp_path)
    r = m.run(_task(m, samples[("png", "normal")], F.WEBP, out_dir))
    assert r.status == TaskStatus.COMPLETED_WITH_WARNING
    assert r.validation_status == ValidationStatus.VALID_WITH_WARNING
    assert r.warnings[0] == "測試用品質警告" and r.output_path.is_file()


def test_real_damage_is_caught_through_manager(manager, samples, out_dir, monkeypatch):
    """真實轉換器的輸出在暫存區被破壞（模擬轉換引擎產生錯誤結果）時，Manager 判定 INVALID 且不保存。"""
    from universal_converter.converters.image_converter import ImageConverter
    original = ImageConverter.convert

    def broken(self, source_path, output_path, source, target):
        outputs = original(self, source_path, output_path, source, target)
        with Image.open(outputs[0]) as im:
            size = im.size
        Image.new("RGB", size, "white").save(outputs[0], "WEBP", lossless=True)
        return outputs

    monkeypatch.setattr(ImageConverter, "convert", broken)
    r = manager.run(_task(manager, samples[("png", "rich")], F.WEBP, out_dir))
    assert r.status == TaskStatus.FAILED and r.validation_status == ValidationStatus.INVALID
    assert "空白" in r.message
    assert not any(out_dir.iterdir()) and _temp_is_empty(manager)
    # 不合格的輸出隔離保存在程式資料夾，不在使用者的輸出資料夾
    diag = r.diagnostic_path
    assert diag is not None and diag.parent == manager.diagnostics.root
    assert (diag / "rich.webp").is_file()
    assert "空白" in (diag / "原因說明.txt").read_text(encoding="utf-8")
    assert manager.history.read()[-1]["diagnostic_path"] == str(diag)


def test_every_task_is_recorded_in_history(manager, samples, out_dir):
    ok = manager.run(_task(manager, samples[("png", "normal")], F.WEBP, out_dir))
    bad = manager.run(_task(manager, samples[("pdf", "blank")], F.TXT, out_dir))   # 沒有文字，拒絕轉換
    cancelled = manager.run(_task(manager, samples[("png", "normal")], F.JPG, out_dir), cancelled=lambda: True)
    entries = manager.history.read()
    assert [e["task_id"] for e in entries] == [ok.task_id, bad.task_id, cancelled.task_id]
    assert [e["status"] for e in entries] == ["COMPLETED", "FAILED", "CANCELLED"]
    assert entries[0]["output"] == str(ok.output_path)
    assert entries[1]["error_code"] == bad.error_code.value and entries[1]["message"] == bad.message
    assert bad.diagnostic_path is None and entries[1]["diagnostic_path"] is None   # 非輸出驗證失敗，沒有輸出可診斷


def test_cancel_during_multi_page_rendering(manager, samples, out_dir):
    """PDF 轉圖片逐頁檢查取消：第 2 頁開始前取消，任務立即停止，不產生任何輸出。"""
    calls = []

    def cancelled():
        calls.append(1)
        return len(calls) >= 3      # 開始前（1）、第 1 頁（2）不取消，第 2 頁（3）取消

    r = manager.run(_task(manager, samples[("pdf", "rich")], F.PNG, out_dir), cancelled=cancelled)
    assert r.status == TaskStatus.CANCELLED and r.error_code == ErrorCode.CANCELLED
    assert len(calls) == 3          # 第 3 頁之後沒有再渲染
    assert not any(out_dir.iterdir()) and _temp_is_empty(manager)


# ── LibreOffice 經 Manager 的完整流程 ──
@pytest.mark.requires_libreoffice
def test_office_conversion_through_manager(soffice, samples, tmp_path, out_dir):
    m = create_manager(collect_environment(), tmp_path / "log.txt", tmp_path / "temp", tmp_path / "data")
    src = _copy(samples[("docx", "normal")], tmp_path / "src")
    before = _sha(src)
    r = m.run(_task(m, src, F.PDF, out_dir))
    assert r.status == TaskStatus.COMPLETED_WITH_WARNING, r.message
    assert page_count(r.output_path) >= 1
    assert _sha(src) == before
    assert not list(src.parent.glob(".~lock*"))
    assert _temp_is_empty(m)
