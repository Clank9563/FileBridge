import pytest

from universal_converter.models.enums import DocFormat as F
from universal_converter.models.formats import FORMATS, format_from_extension, output_extension


def test_every_format_has_info():
    assert set(FORMATS) == set(F)


def test_extensions_unique_across_formats():
    exts = [e for info in FORMATS.values() for e in info.extensions]
    assert len(exts) == len(set(exts))


@pytest.mark.parametrize("ext, fmt", [
    (".PDF", F.PDF), ("docx", F.DOCX), (".jpeg", F.JPG), (".JPG", F.JPG),
    (".htm", F.HTML), (".markdown", F.MD), (".webp", F.WEBP),
])
def test_format_from_extension(ext, fmt):
    assert format_from_extension(ext) == fmt


@pytest.mark.parametrize("ext", [".exe", ".zip", ".docm", ".xls", "", ".pdf.exe"])
def test_unknown_extensions_rejected(ext):
    assert format_from_extension(ext) is None


def test_output_extension_defaults():
    assert output_extension(F.JPG) == ".jpg"
    assert output_extension(F.HTML) == ".html"
    assert output_extension(F.MD) == ".md"
