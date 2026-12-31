"""Office 文件中的外部參照：轉換時不得連網，也不得把使用者電腦中的檔案讀入或嵌入輸出。

Phase 11 實測（修正前）：DOCX / PPTX 中「連結」的圖片在 LibreOffice 轉換時會被下載，file:/// 指向的本機
圖片會被嵌入 PDF / HTML —— 惡意文件可藉此竊取使用者的檔案。修正：LibreOffice 設定檔寫入
BlockUntrustedRefererLinks（見 libreoffice_engine.SECURE_SETTINGS）。
其餘項目（INCLUDE 欄位、外部範本、XXE、WEBSERVICE 公式）實測本來就不會連網或外洩，以本檔防止日後退化。
"""
from __future__ import annotations

import http.server
import re
import threading
import time

import malicious_office as mal
import pytest
from PIL import Image

from pdf_tools import page_texts, total_images
from universal_converter.core.conversion_manager import ConversionTask, new_task_id
from universal_converter.engines.libreoffice_engine import LibreOfficeEngine
from universal_converter.gui.app import create_manager
from universal_converter.models.enums import DocFormat as F, ValidationStatus
from universal_converter.utils.environment import collect_environment

pytestmark = pytest.mark.requires_libreoffice

MARK = "SECRET-MARKER-7731"


@pytest.fixture(scope="module")
def server():
    hits: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            hits.append(self.path)
            self.send_response(404)
            self.end_headers()

        do_POST = do_GET

        def log_message(self, *args):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", hits
    srv.shutdown()


@pytest.fixture(scope="module")
def secrets_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("user_files")
    (d / "secret.txt").write_text(MARK, encoding="utf-8")
    Image.new("RGB", (40, 40), (0, 255, 0)).save(d / "secret.png")
    return d


@pytest.fixture(scope="module")
def manager(soffice, tmp_path_factory):
    root = tmp_path_factory.mktemp("sec_manager")
    return create_manager(collect_environment(), root / "log.txt", root / "temp", root / "data")


def _convert_all(manager, src, fmt, targets, out_root):
    v = manager.validate(src)
    results = {}
    for t in targets:
        out = out_root / t.value
        out.mkdir(parents=True)
        results[t] = manager.run(ConversionTask(new_task_id(), v, t, out))
    return v, results


def _assert_no_leak(r, target):
    """輸出中沒有秘密文字、沒有外部圖片、沒有指向本機的參照。"""
    if not r.succeeded:
        return
    for out in r.outputs:
        data = out.read_bytes()
        if target == F.PDF:
            assert MARK not in "".join(page_texts(out))
            assert total_images(out) == 0, "PDF 不應嵌入外部連結的圖片"
        else:
            assert MARK.encode() not in data and MARK.encode("utf-16-le") not in data
            # LibreOffice 會留下空的佔位圖片（data:image/png;base64, 後面沒有內容），只檢查有實際內容的圖片
            assert not re.search(rb"data:image/[a-z]+;base64,[A-Za-z0-9+/=]{16,}", data), "輸出不應嵌入外部連結的圖片"
            assert b"file:" not in data


@pytest.mark.parametrize("kind", ["docx", "pptx"])
def test_linked_images_are_not_fetched_or_embedded(manager, server, secrets_dir, tmp_path, kind):
    base, hits = server
    if kind == "docx":
        src, fmt, targets = mal.docx_linked_images(tmp_path, base, secrets_dir / "secret.png"), F.DOCX, \
            [F.PDF, F.TXT, F.HTML, F.MD]
    else:
        src, fmt, targets = mal.pptx_linked_images(tmp_path, base, secrets_dir / "secret.png"), F.PPTX, \
            [F.PDF, F.TXT]
    before = len(hits)
    v, results = _convert_all(manager, src, fmt, targets, tmp_path / "out")
    assert v.is_usable
    assert hits[before:] == [], "轉換時不得連網"
    for t, r in results.items():
        assert r.succeeded, (t, r.message)
        _assert_no_leak(r, t)


def test_default_libreoffice_profile_would_leak(server, secrets_dir, soffice, tmp_path):
    """對照組：不寫入安全設定時，LibreOffice 確實會連網並嵌入本機圖片（證明上一個測試確實有效）。"""
    base, hits = server
    src = mal.docx_linked_images(tmp_path, base, secrets_dir / "secret.png")
    eng = LibreOfficeEngine(soffice, pool_size=1, work_root=tmp_path)
    (eng._root / "profile_0" / "user" / "registrymodifications.xcu").unlink()   # 移除安全設定
    try:
        before = len(hits)
        out = eng.convert(src, "pdf", "pdf", 120)
        embedded = total_images(out)
        eng.discard(out)
    finally:
        eng.close()
    assert hits[before:], "預期 LibreOffice 預設設定會下載連結的圖片"
    assert embedded >= 1, "預期 LibreOffice 預設設定會嵌入本機圖片"


@pytest.mark.parametrize("builder, targets", [
    ("fields", [F.PDF, F.TXT, F.HTML, F.MD]),
    ("template", [F.PDF, F.TXT, F.HTML, F.MD]),
    ("xxe", [F.PDF, F.TXT, F.HTML, F.MD]),
])
def test_word_external_references_never_fetched(manager, server, secrets_dir, tmp_path, builder, targets):
    base, hits = server
    src = {"fields": lambda: mal.docx_include_fields(tmp_path, base, secrets_dir / "secret.txt"),
           "template": lambda: mal.docx_remote_template(tmp_path, base),
           "xxe": lambda: mal.docx_xxe(tmp_path, base, secrets_dir / "secret.txt")}[builder]()
    before = len(hits)
    _, results = _convert_all(manager, src, F.DOCX, targets, tmp_path / "out")
    assert hits[before:] == []
    for t, r in results.items():
        _assert_no_leak(r, t)   # 成功或被拒絕皆可，但不得外洩


def test_xlsx_webservice_formula_is_not_evaluated(manager, server, tmp_path):
    base, hits = server
    before = len(hits)
    _, results = _convert_all(manager, mal.xlsx_webservice(tmp_path, base), F.XLSX,
                              [F.PDF, F.CSV, F.HTML], tmp_path / "out")
    assert hits[before:] == []
    assert all(r.succeeded for r in results.values())


def test_xlsx_xxe_is_rejected_without_leak(manager, secrets_dir, tmp_path):
    v = manager.validate(mal.xlsx_xxe(tmp_path, secrets_dir / "secret.txt"))
    assert v.status == ValidationStatus.INVALID and MARK not in v.message


def test_billion_laughs_does_not_exhaust_resources(manager, tmp_path):
    src = mal.docx_billion_laughs(tmp_path)
    start = time.monotonic()
    v = manager.validate(src)
    if v.is_usable:
        _, results = _convert_all(manager, src, F.DOCX, [F.MD, F.PDF], tmp_path / "out")
        for r in results.values():
            for out in r.outputs:
                assert out.stat().st_size < 1_000_000, "實體不應被展開"
    assert time.monotonic() - start < 120
