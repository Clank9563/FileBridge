"""輸入端資安測試：壓縮炸彈、路徑穿越、特殊檔名。"""
import pytest

import factory
from universal_converter.config.limits import Limits
from universal_converter.models.enums import ErrorCode as E, ValidationStatus as V
from universal_converter.validators.input_validator import InputValidator


def test_zip_bomb_rejected_before_full_parse(tmp_path):
    p = tmp_path / "bomb.docx"
    factory.make_zip_bomb(p, uncompressed_mb=50)
    assert p.stat().st_size < 2 * 1024 * 1024  # 檔案本身很小
    r = InputValidator().validate(p)
    assert r.error_code == E.INVALID_FILE and "壓縮炸彈" in r.message


def test_zip_total_uncompressed_limit(tmp_path):
    p = tmp_path / "big.docx"
    factory.make_zip_bomb(p, uncompressed_mb=12)
    r = InputValidator(Limits(max_zip_uncompressed=5 * 1024 * 1024, max_zip_ratio=1e9)).validate(p)
    assert r.error_code == E.INVALID_FILE and "解壓縮後過大" in r.message


def test_zip_entry_count_limit(samples):
    r = InputValidator(Limits(max_zip_entries=3)).validate(samples[("docx", "normal")])
    assert r.error_code == E.INVALID_FILE and "項目過多" in r.message


def test_path_traversal_entry_rejected(tmp_path):
    p = tmp_path / "trav.docx"
    factory.make_path_traversal_docx(p)
    r = InputValidator().validate(p)
    assert r.error_code == E.INVALID_FILE and "不安全的路徑" in r.message


@pytest.mark.parametrize("name", [
    "空 白 檔名.txt", "中文檔名（括號）.txt", "emoji😀.txt", "a#b%c&d.txt", "..leading.txt",
    # 長檔名：pytest 暫存路徑約 100 字元，整體須低於 Windows MAX_PATH（260）
    "very_long_" + "x" * 120 + ".txt", "CON_not_reserved.txt",
])
def test_special_filenames(tmp_path, name):
    p = tmp_path / name
    p.write_text("內容", encoding="utf-8")
    r = InputValidator().validate(p)
    assert r.status == V.VALID, r.message


def test_double_extension_uses_last_suffix(tmp_path):
    p = tmp_path / "invoice.pdf.exe"
    p.write_bytes(b"%PDF-1.4 fake")
    assert InputValidator().validate(p).error_code == E.UNSUPPORTED_FORMAT
