"""外部程序異常：以假的 soffice 模擬 LibreOffice 當掉、無輸出、輸出垃圾、卡住（含子程序），
確認一律回報為明確的錯誤、不產生輸出、不留下程序或工作目錄。"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

from universal_converter.config.limits import Limits
from universal_converter.converters.office_converter import LibreOfficeConverter
from universal_converter.engines.libreoffice_engine import LibreOfficeEngine
from universal_converter.models.enums import DocFormat as F, ErrorCode
from universal_converter.models.errors import ConverterError

FAKE = Path(__file__).parents[1] / "fixtures" / "fake_soffice.py"


def _fake_engine(tmp_path: Path, mode: str) -> LibreOfficeEngine:
    bat = tmp_path / f"soffice_{mode}.bat"
    bat.write_text(f'@"{sys.executable}" "{FAKE}" {mode} %*\r\n', encoding="utf-8")
    (tmp_path / "work").mkdir(exist_ok=True)
    return LibreOfficeEngine(bat, pool_size=1, work_root=tmp_path / "work")


def _processes_running(marker: str) -> list[str]:
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
         "Get-CimInstance Win32_Process | ForEach-Object { $_.CommandLine }"],
        capture_output=True, encoding="utf-8", errors="replace").stdout
    return [ln for ln in out.splitlines() if marker in ln and "Get-CimInstance" not in ln]


def _convert(engine, samples, tmp_path, timeout=30.0):
    conv = LibreOfficeConverter(engine, Limits(libreoffice_timeout=timeout))
    src = samples[("docx", "normal")]
    out = tmp_path / "out" / "result.pdf"
    outputs = conv.convert(src, out, F.DOCX, F.PDF)
    conv.validate_output(outputs, F.PDF)
    return outputs


@pytest.mark.parametrize("mode, code", [
    ("crash", ErrorCode.CONVERSION_FAILED),
    ("empty", ErrorCode.CONVERSION_FAILED),
    ("garbage", ErrorCode.VALIDATION_FAILED),
])
def test_abnormal_libreoffice_output_is_reported(samples, tmp_path, mode, code):
    engine = _fake_engine(tmp_path, mode)
    try:
        with pytest.raises(ConverterError) as exc:
            _convert(engine, samples, tmp_path)
        assert exc.value.code == code
        assert not list(engine._root.glob("job_*"))          # 引擎工作目錄已清理
        # 垃圾輸出會被搬到（Manager 的暫存）輸出位置後由輸出驗證擋下；其他情況根本沒有輸出
        assert (tmp_path / "out" / "result.pdf").exists() == (mode == "garbage")
    finally:
        engine.close()


@pytest.mark.parametrize("mode", ["hang", "spawn_hang"])
def test_hanging_libreoffice_is_killed_with_children(samples, tmp_path, mode):
    engine = _fake_engine(tmp_path, mode)
    try:
        start = time.monotonic()
        with pytest.raises(ConverterError) as exc:
            _convert(engine, samples, tmp_path, timeout=3)
        assert exc.value.code == ErrorCode.TIMEOUT
        assert time.monotonic() - start < 15
        time.sleep(0.5)
        assert _processes_running(str(FAKE)) == []                    # 假 soffice 本身
        assert _processes_running("time.sleep(600)") == []            # 它啟動的子程序
        assert not list(engine._root.glob("job_*"))
    finally:
        engine.close()


def test_missing_soffice_binary_is_reported(samples, tmp_path):
    engine = LibreOfficeEngine(tmp_path / "not_here" / "soffice.exe", pool_size=1, work_root=tmp_path)
    try:
        with pytest.raises(ConverterError) as exc:
            _convert(engine, samples, tmp_path)
        assert exc.value.code == ErrorCode.ENGINE_NOT_AVAILABLE
        assert not list(engine._root.glob("job_*"))
    finally:
        engine.close()
