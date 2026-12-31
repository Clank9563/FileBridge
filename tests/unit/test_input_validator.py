"""輸入驗證：以真實檔案測試三層檢查（不需 LibreOffice 的格式）。"""
from pathlib import Path

import pytest

import factory
from universal_converter.config.limits import Limits
from universal_converter.models.enums import DocFormat as F, ErrorCode as E, ValidationStatus as V
from universal_converter.validators.input_validator import InputValidator

FORMATS = ["pdf", "docx", "xlsx", "pptx", "png", "jpg", "webp", "md", "txt", "html", "csv"]
TEXT = {"md", "txt", "html", "csv"}


@pytest.fixture(scope="module")
def validator():
    return InputValidator()


# ── 各格式 × 各樣本 ──

@pytest.mark.parametrize("ext", FORMATS)
@pytest.mark.parametrize("kind", ["normal", "rich", "special"])
def test_good_files_are_valid(validator, samples, ext, kind):
    r = validator.validate(samples[(ext, kind)])
    assert r.status == V.VALID, (r.message, r.warnings)
    assert r.detected_format == F(ext)
    assert r.is_usable and r.fingerprint is not None


@pytest.mark.parametrize("ext", FORMATS)
def test_empty_files_are_invalid(validator, samples, ext):
    r = validator.validate(samples[(ext, "empty")])
    assert r.status == V.INVALID and r.error_code == E.INVALID_FILE
    assert "空" in r.message


@pytest.mark.parametrize("ext", FORMATS)
def test_blank_content(validator, samples, ext):
    r = validator.validate(samples[(ext, "blank")])
    if ext in TEXT:
        assert r.status == V.INVALID and "沒有任何文字內容" in r.message
    elif ext in ("png", "jpg", "webp"):
        assert r.status == V.VALID  # 空白圖片仍是合法圖片
    else:
        assert r.status == V.VALID_WITH_WARNING, r.message
        assert r.warnings


@pytest.mark.parametrize("ext", FORMATS)
def test_corrupted_files_never_valid(validator, samples, ext):
    r = validator.validate(samples[(ext, "corrupted")])
    assert r.status == V.INVALID, (r.status, r.message)
    assert r.error_code in (E.CORRUPTED_FILE, E.INVALID_FILE, E.UNSUPPORTED_FORMAT)


@pytest.mark.parametrize("keep, expected", [(0.3, "遺失"), (0.5, "遺失"), (0.7, "遺失"), (0.9, "無法開啟")])
def test_truncated_pdf_with_lost_pages_is_corrupted(validator, samples, tmp_path, keep, expected):
    """PDF 程式庫常會把截斷的 PDF 修復成可開啟但缺頁的文件，必須判為損壞而非「有警告」。

    截斷位置不同會走到不同的判斷：頁面內容被切掉但仍能開啟時回報「遺失」；
    最後一頁內容與檔案結尾都被切掉、PDFium 無法開啟時回報「無法開啟」。兩者都必須判為損壞。"""
    data = samples[("pdf", "rich")].read_bytes()
    src = tmp_path / "truncated.pdf"
    src.write_bytes(data[: int(len(data) * keep)])
    r = validator.validate(src)
    assert r.status == V.INVALID and r.error_code == E.CORRUPTED_FILE
    assert expected in r.message


def test_repaired_pdf_with_intact_pages_is_warning(validator, samples, tmp_path):
    data = samples[("pdf", "rich")].read_bytes()
    src = tmp_path / "badxref.pdf"
    src.write_bytes(data[: data.rindex(b"startxref")])
    r = validator.validate(src)
    assert r.status == V.VALID_WITH_WARNING
    assert any("修復" in w for w in r.warnings)


@pytest.mark.parametrize("ext, actual", [
    ("docx", F.PDF), ("xlsx", F.DOCX), ("pptx", F.PNG), ("png", F.JPG), ("jpg", F.PNG),
    ("webp", F.PNG), ("md", F.PDF), ("txt", F.PNG), ("html", F.DOCX), ("csv", F.XLSX),
])
def test_wrong_extension_uses_actual_format_with_warning(validator, samples, ext, actual):
    r = validator.validate(samples[(ext, "wrong_ext")])
    assert r.status == V.VALID_WITH_WARNING
    assert r.detected_format == actual
    assert any("副檔名" in w for w in r.warnings)


def test_text_content_with_binary_extension_is_invalid(validator, samples):
    r = validator.validate(samples[("pdf", "wrong_ext")])  # .pdf 但內容為純文字
    assert r.status == V.INVALID and "純文字" in r.message


# ── 第一層 ──

def test_missing_file(validator, tmp_path):
    r = validator.validate(tmp_path / "nope.pdf")
    assert r.status == V.INVALID and r.error_code == E.INVALID_FILE and "找不到" in r.message


def test_directory_rejected(validator, tmp_path):
    d = tmp_path / "folder.pdf"
    d.mkdir()
    assert validator.validate(d).error_code == E.INVALID_FILE


@pytest.mark.parametrize("name", ["a.exe", "a.zip", "a.xls", "noext", "a.docm"])
def test_unsupported_extension(validator, tmp_path, name):
    p = tmp_path / name
    p.write_bytes(b"data")
    r = validator.validate(p)
    assert r.error_code == E.UNSUPPORTED_FORMAT


def test_file_size_limit(samples):
    r = InputValidator(Limits(max_file_bytes=100)).validate(samples[("pdf", "rich")])
    assert r.error_code == E.INVALID_FILE and "過大" in r.message


# ── 第二層：格式辨識 ──

def test_plain_zip_renamed_docx_is_unsupported(validator, tmp_path):
    p = tmp_path / "fake.docx"
    factory.make_plain_zip_as_docx(p)
    r = validator.validate(p)
    assert r.error_code == E.UNSUPPORTED_FORMAT and "ZIP" in r.message


def test_macro_enabled_document_rejected(validator, tmp_path):
    p = tmp_path / "macro.docx"
    factory.make_macro_docm_as_docx(p)
    r = validator.validate(p)
    assert r.error_code == E.UNSUPPORTED_FORMAT and "巨集" in r.message


# ── 第三層：內容 ──

def test_encrypted_pdf(validator, tmp_path):
    p = tmp_path / "enc.pdf"
    factory.make_encrypted_pdf(p)
    r = validator.validate(p)
    assert r.error_code == E.PASSWORD_PROTECTED


def test_pdf_page_limit(samples):
    r = InputValidator(Limits(max_pdf_pages=2)).validate(samples[("pdf", "rich")])
    assert r.error_code == E.INVALID_FILE and "頁數" in r.message


def test_pdf_details(validator, samples):
    r = validator.validate(samples[("pdf", "rich")])
    assert r.details["page_count"] == 3 and r.details["has_text"]


def test_docx_details(validator, samples):
    d = validator.validate(samples[("docx", "rich")]).details
    assert d["tables"] == 1 and d["images"] == 1 and d["paragraphs"] >= 4


def test_xlsx_details(validator, samples):
    d = validator.validate(samples[("xlsx", "rich")]).details
    assert d["sheet_names"] == ["銷售", "摘要"]


def test_pptx_details(validator, samples):
    assert validator.validate(samples[("pptx", "rich")]).details["slide_count"] == 3


def test_huge_image_dimensions_rejected(validator, tmp_path):
    p = tmp_path / "huge.png"
    factory.make_huge_dimension_png(p)
    assert p.stat().st_size < 5 * 1024 * 1024
    r = validator.validate(p)
    assert r.error_code == E.INVALID_FILE and "尺寸過大" in r.message


def test_animated_webp_warns_first_frame_only(validator, tmp_path):
    p = tmp_path / "anim.webp"
    factory.make_animated_webp(p)
    r = validator.validate(p)
    assert r.status == V.VALID_WITH_WARNING and r.details["frames"] == 3


def test_png_alpha_detected(validator, samples):
    assert validator.validate(samples[("png", "normal")]).details["has_alpha"] is True
    assert validator.validate(samples[("jpg", "normal")]).details["has_alpha"] is False


def test_big5_text_accepted_with_warning(validator, tmp_path):
    p = tmp_path / "big5.txt"
    p.write_bytes("繁體中文 Big5 編碼".encode("cp950"))
    r = validator.validate(p)
    assert r.status == V.VALID_WITH_WARNING and r.details["encoding"] == "cp950"


def test_utf16_text_accepted(validator, tmp_path):
    p = tmp_path / "u16.txt"
    p.write_bytes("UTF-16 文字".encode("utf-16"))
    r = validator.validate(p)
    assert r.status == V.VALID and r.details["encoding"].startswith("utf-16")


def test_utf8_bom_accepted(validator, tmp_path):
    p = tmp_path / "bom.csv"
    p.write_bytes("﻿a,b\n1,2\n".encode("utf-8"))
    r = validator.validate(p)
    assert r.status == V.VALID and r.details["encoding"] == "utf-8-sig" and r.details["columns"] == 2


def test_undecodable_text_rejected(validator, tmp_path):
    p = tmp_path / "bad.txt"
    p.write_bytes(b"abc \xff\xfe\xfa\xfb\x81 def")  # 非 BOM 開頭，UTF-8 與 Big5 皆無法解碼
    r = validator.validate(p)
    assert r.status == V.INVALID


def test_text_size_limit(samples):
    r = InputValidator(Limits(max_text_bytes=10)).validate(samples[("txt", "rich")])
    assert r.error_code == E.INVALID_FILE and "過大" in r.message


def test_html_external_resources_and_script_warned(validator, tmp_path):
    p = tmp_path / "ext.html"
    p.write_text("<html><body><p>hi</p><img src='https://example.com/a.png'>"
                 "<script src='http://evil.example/x.js'></script></body></html>", encoding="utf-8")
    r = validator.validate(p)
    assert r.status == V.VALID_WITH_WARNING
    assert any("外部資源" in w for w in r.warnings) and any("指令碼" in w for w in r.warnings)


def test_html_without_tags_warned(validator, tmp_path):
    p = tmp_path / "plain.html"
    p.write_text("just text", encoding="utf-8")
    assert any("HTML 標籤" in w for w in validator.validate(p).warnings)


def test_csv_inconsistent_columns_warned(validator, tmp_path):
    p = tmp_path / "ragged.csv"
    p.write_text("a,b,c\n1,2\n3,4,5,6\n", encoding="utf-8")
    r = validator.validate(p)
    assert r.status == V.VALID_WITH_WARNING and any("欄位數不一致" in w for w in r.warnings)


def test_csv_semicolon_delimiter(validator, tmp_path):
    p = tmp_path / "semi.csv"
    p.write_text("a;b;c\n1;2;3\n4;5;6\n", encoding="utf-8")
    d = validator.validate(p).details
    assert d["delimiter"] == ";" and d["columns"] == 3


# ── 變更偵測 ──

def test_fingerprint_detects_modification(validator, tmp_path):
    p = tmp_path / "a.txt"
    p.write_text("first", encoding="utf-8")
    r = validator.validate(p)
    assert not r.has_changed()
    p.write_text("second version", encoding="utf-8")
    assert r.has_changed()


def test_fingerprint_detects_deletion(validator, tmp_path):
    p = tmp_path / "a.txt"
    p.write_text("x", encoding="utf-8")
    r = validator.validate(p)
    p.unlink()
    assert r.has_changed()


def test_validation_never_modifies_source(validator, samples):
    p = samples[("docx", "rich")]
    before = (p.read_bytes(), p.stat().st_mtime_ns)
    validator.validate(p)
    assert (p.read_bytes(), p.stat().st_mtime_ns) == before


def test_unexpected_parser_exception_becomes_invalid(validator, samples, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("parser crashed")
    monkeypatch.setattr(InputValidator, "_check_docx", boom)
    r = validator.validate(samples[("docx", "normal")])
    assert r.status == V.INVALID and r.error_code == E.CORRUPTED_FILE
    assert "Traceback" not in r.message
