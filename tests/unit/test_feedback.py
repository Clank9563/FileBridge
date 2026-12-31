"""意見回饋網址：指向正確的 GitHub 專案、預填版本與環境，且不含檔名、路徑或錯誤訊息。"""
from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from universal_converter.config.paths import APP_VERSION
from universal_converter.models.capability import Engine
from universal_converter.models.enums import DocFormat as F
from universal_converter.utils.feedback import ISSUES_URL, failure_report_url, feedback_url


def _parts(url: str) -> tuple[str, str, str]:
    u = urlsplit(url)
    q = parse_qs(u.query)
    return f"{u.scheme}://{u.netloc}{u.path}", q["title"][0], q["body"][0]


def test_feedback_url_points_to_repository_issue_form():
    base, title, body = _parts(feedback_url({Engine.PDFIUM, Engine.LIBREOFFICE}))
    assert base == ISSUES_URL == "https://github.com/Clank9563/FileBridge/issues/new"
    assert "意見回饋" in title and APP_VERSION in title
    assert f"FileBridge 版本：{APP_VERSION}" in body and "PDF 引擎：pypdfium2" in body
    assert "LibreOffice：可用" in body and "作業系統：" in body
    assert "沒有自動附上檔名" in body


def test_libreoffice_missing_is_reported():
    _, _, body = _parts(feedback_url({Engine.PDFIUM}))
    assert "LibreOffice：不可用" in body


def test_failure_report_contains_codes_but_no_private_data():
    url = failure_report_url({Engine.PDFIUM}, F.XLSX, F.PDF, "20261231-101010-abc123",
                             "VALIDATION_FAILED", "驗證未通過")
    _, title, body = _parts(url)
    assert title == "[轉換失敗] XLSX → PDF：VALIDATION_FAILED"
    for s in ("轉換：XLSX → PDF", "錯誤代碼：VALIDATION_FAILED", "任務識別碼：20261231-101010-abc123",
              "輸出驗證：驗證未通過"):
        assert s in body
    assert "\\" not in body and "Users" not in body   # 不含任何路徑
    assert len(url) < 8000                               # 瀏覽器與 GitHub 可接受的網址長度
