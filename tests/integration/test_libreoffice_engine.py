"""LibreOffice 引擎行為：失敗判定、逾時終止、不修改來源、不留鎖定檔。"""
import subprocess

import pytest

from pdf_tools import page_count, page_texts
from universal_converter.engines.libreoffice_engine import LibreOfficeEngine
from universal_converter.models.enums import ErrorCode as E
from universal_converter.models.errors import ConverterError

pytestmark = pytest.mark.requires_libreoffice


def _soffice_processes_using(root) -> list[str]:
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
         "Get-CimInstance Win32_Process -Filter \"Name like 'soffice%'\" | ForEach-Object { $_.CommandLine }"],
        capture_output=True, encoding="utf-8", errors="replace").stdout
    return [line for line in out.splitlines() if str(root) in line or root.as_uri() in line]


def test_convert_success_and_source_untouched(lo_engine, samples):
    src = samples[("docx", "rich")]
    before = (src.read_bytes(), src.stat().st_mtime_ns)
    out = lo_engine.convert(src, "pdf", "pdf", 120)
    try:
        assert "Rich Document" in page_texts(out)[0]
    finally:
        lo_engine.discard(out)
    assert not out.exists()
    assert (src.read_bytes(), src.stat().st_mtime_ns) == before
    assert not list(src.parent.glob(".~lock*")), "不應在來源資料夾留下鎖定檔"


def test_unloadable_source_is_failure_not_success(lo_engine, tmp_path):
    bad = tmp_path / "bad.docx"
    bad.write_bytes(b"PK\x03\x04 not really a docx")
    with pytest.raises(ConverterError) as exc:
        lo_engine.convert(bad, "pdf", "pdf", 120)
    assert exc.value.code in (E.CORRUPTED_FILE, E.CONVERSION_FAILED)


def test_timeout_kills_process_tree(soffice, samples, tmp_path):
    eng = LibreOfficeEngine(soffice, pool_size=1, work_root=tmp_path)
    try:
        with pytest.raises(ConverterError) as exc:
            eng.convert(samples[("docx", "rich")], "pdf", "pdf", timeout=0.5)
        assert exc.value.code == E.TIMEOUT
        assert _soffice_processes_using(eng._root) == []
        # 同一個設定檔之後仍可正常使用
        out = eng.convert(samples[("docx", "normal")], "pdf", "pdf", 120)
        assert out.is_file()
    finally:
        eng.close()



def test_cancel_kills_process_tree_quickly(soffice, samples, tmp_path):
    """轉換進行中取消：程序樹在數秒內結束、不留工作目錄，設定檔之後仍可使用。"""
    import threading
    import time

    from universal_converter.core.cancellation import cancel_scope

    eng = LibreOfficeEngine(soffice, pool_size=1, work_root=tmp_path)
    flag = threading.Event()
    threading.Timer(0.8, flag.set).start()          # 轉換開始 0.8 秒後使用者按下取消
    try:
        start = time.monotonic()
        with cancel_scope(flag.is_set), pytest.raises(ConverterError) as exc:
            eng.convert(samples[("docx", "rich")], "pdf", "pdf", timeout=120)
        assert exc.value.code == E.CANCELLED
        assert time.monotonic() - start < 5
        assert _soffice_processes_using(eng._root) == []
        assert not list(eng._root.glob("job_*"))
        out = eng.convert(samples[("docx", "normal")], "pdf", "pdf", 120)
        assert out.is_file()
    finally:
        eng.close()

def test_concurrent_conversions_do_not_conflict(lo_engine, samples):
    from concurrent.futures import ThreadPoolExecutor
    srcs = [samples[("docx", k)] for k in ("normal", "rich", "special")] + [samples[("xlsx", "rich")]]
    with ThreadPoolExecutor(max_workers=4) as pool:
        outs = list(pool.map(lambda s: lo_engine.convert(s, "pdf", "pdf", 180), srcs))
    try:
        assert len({o for o in outs}) == 4
        for o in outs:
            assert page_count(o) >= 1
    finally:
        for o in outs:
            lo_engine.discard(o)
