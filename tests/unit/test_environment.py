import logging
import sys
from pathlib import Path

from universal_converter.models.enums import CapabilityStatus, DocFormat, ErrorCode, ValidationStatus
from universal_converter.utils import environment
from universal_converter.utils.logging_setup import setup_logging


def test_python_version_meets_minimum():
    assert sys.version_info[:2] >= environment.MIN_PYTHON


def test_all_required_packages_importable():
    report = environment.collect_environment(include_libreoffice=False)
    assert report.missing_packages == [], environment.format_report(report)
    assert report.core_ok


def test_missing_package_reported_not_raised():
    status = environment.check_package("definitely_not_a_real_module_xyz", "fake-dist")
    assert status.available is False
    assert "ModuleNotFoundError" in status.error


def test_libreoffice_absent_is_reported_as_unavailable(monkeypatch):
    monkeypatch.setattr(environment, "find_libreoffice", lambda: None)
    status = environment.check_libreoffice()
    assert status.available is False
    assert status.error


def test_libreoffice_env_override_must_point_to_existing_file(monkeypatch, tmp_path):
    monkeypatch.setenv("UDC_SOFFICE", str(tmp_path / "missing.exe"))
    monkeypatch.setattr(environment, "bundled_libreoffice", lambda: tmp_path / "none.exe")
    monkeypatch.setattr(environment.shutil, "which", lambda name: None)
    monkeypatch.setattr(environment, "_LIBREOFFICE_CANDIDATES", [])
    assert environment.find_libreoffice() is None


def test_bundled_libreoffice_takes_priority_over_path(monkeypatch, tmp_path):
    bundled = tmp_path / "LibreOffice" / "program" / "soffice.exe"
    bundled.parent.mkdir(parents=True)
    bundled.write_bytes(b"")
    monkeypatch.delenv("UDC_SOFFICE", raising=False)
    monkeypatch.setattr(environment, "bundled_libreoffice", lambda: bundled)
    monkeypatch.setattr(environment.shutil, "which", lambda name: r"C:\other\soffice.exe")
    assert environment.find_libreoffice() == bundled


def test_bundled_path_layout_in_dev_mode():
    path = environment.bundled_libreoffice()
    assert path.parts[-4:] == ("vendor", "LibreOffice", "program", "soffice.exe")


def test_libreoffice_version_read_without_launching_process():
    status = environment.check_libreoffice()
    if not status.available:
        import pytest
        pytest.skip("LibreOffice 不可用")
    assert status.version and status.version.count(".") == 3


def test_format_enum_has_exactly_13_formats():
    assert len(DocFormat) == 13


def test_status_enums_match_spec():
    assert {s.value for s in CapabilityStatus} == {"ENABLED", "ENABLED_WITH_WARNING", "DISABLED"}
    assert {"VALID", "VALID_WITH_WARNING", "INVALID", "INCOMPLETE"} <= {s.value for s in ValidationStatus}
    assert len(ErrorCode) == 12


def test_logging_writes_file_and_is_idempotent(tmp_path: Path):
    log_file = setup_logging(tmp_path)
    setup_logging(tmp_path)
    logger = logging.getLogger("universal_converter.test")
    logger.info("hello 中文")
    for h in logging.getLogger("universal_converter").handlers:
        h.flush()
    handlers = [h for h in logging.getLogger("universal_converter").handlers
                if getattr(h, "baseFilename", None) == str(log_file.resolve())]
    assert len(handlers) == 1
    assert "hello 中文" in log_file.read_text(encoding="utf-8")
    for h in handlers:
        logging.getLogger("universal_converter").removeHandler(h)
        h.close()
