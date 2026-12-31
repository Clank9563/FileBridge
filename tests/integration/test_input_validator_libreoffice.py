"""需要 LibreOffice 的輸入驗證：DOC、PPT、加密 Office、XLS。全部使用 LibreOffice 實際產生的檔案。"""
import pytest

from universal_converter.models.enums import DocFormat as F, ErrorCode as E, ValidationStatus as V
from universal_converter.validators.input_validator import InputValidator

pytestmark = pytest.mark.requires_libreoffice


@pytest.fixture(scope="module")
def validator(lo_engine):
    return InputValidator(libreoffice=lo_engine)


@pytest.mark.parametrize("name, fmt", [
    ("doc_normal", F.DOC), ("doc_rich", F.DOC), ("ppt_normal", F.PPT), ("ppt_rich", F.PPT),
])
def test_legacy_office_valid(validator, lo_samples, name, fmt):
    r = validator.validate(lo_samples[name])
    assert r.status == V.VALID, r.message
    assert r.detected_format == fmt
    assert r.details["libreoffice_probe"] == "ok"


def test_blank_doc_is_valid(validator, lo_samples):
    assert validator.validate(lo_samples["doc_blank"]).is_usable


@pytest.mark.parametrize("name", ["enc_docx", "enc_xlsx", "enc_pptx", "enc_doc"])
def test_encrypted_office_detected(validator, lo_samples, name):
    if lo_samples[name] is None:
        pytest.skip(f"LibreOffice 無法產生加密樣本 {name}（UNO 存檔卡住，已重試）")
    r = validator.validate(lo_samples[name])
    assert r.status == V.INVALID and r.error_code == E.PASSWORD_PROTECTED, r.message


def test_xls_reported_unsupported(validator, lo_samples, tmp_path):
    # 以 .doc 副檔名提供 XLS 內容，確認不會把所有 OLE 檔都當成 DOC
    p = tmp_path / "sheet.doc"
    p.write_bytes(lo_samples["xls_normal"].read_bytes())
    r = validator.validate(p)
    assert r.error_code == E.UNSUPPORTED_FORMAT and "XLS" in r.message


def test_doc_renamed_ppt_detected_as_doc(validator, lo_samples, tmp_path):
    p = tmp_path / "x.ppt"
    p.write_bytes(lo_samples["doc_normal"].read_bytes())
    r = validator.validate(p)
    assert r.detected_format == F.DOC and r.status == V.VALID_WITH_WARNING


def test_corrupted_doc_invalid(validator, lo_samples, tmp_path):
    data = lo_samples["doc_rich"].read_bytes()
    p = tmp_path / "broken.doc"
    p.write_bytes(data[: len(data) // 3])
    r = validator.validate(p)
    assert r.status == V.INVALID and r.error_code == E.CORRUPTED_FILE


def test_doc_without_engine_is_not_accepted(lo_samples):
    r = InputValidator(libreoffice=None).validate(lo_samples["doc_normal"])
    assert r.status == V.INVALID and r.error_code == E.ENGINE_NOT_AVAILABLE
