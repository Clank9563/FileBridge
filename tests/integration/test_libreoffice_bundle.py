"""驗證隨附（且經精簡）的 LibreOffice 能實際執行 headless 轉換。

這不是轉換器測試（Phase 5 才實作引擎），而是確認打包策略可行的依據：
精簡後的 LibreOffice 仍能讀寫 DOCX、DOC、PDF，且中文內容保留。
"""
import subprocess
from pathlib import Path

import docx
import pytest

from pdf_tools import page_texts
from universal_converter.utils.environment import find_libreoffice

SOFFICE = find_libreoffice()
pytestmark = [
    pytest.mark.requires_libreoffice,
    pytest.mark.skipif(SOFFICE is None, reason="LibreOffice 不可用"),
]

TEXT_EN = "Bundled LibreOffice smoke test"
TEXT_ZH = "繁體中文轉換測試"


def _convert(src: Path, fmt: str, out_dir: Path, profile: Path) -> Path:
    # 每次使用獨立 UserInstallation，避免多個 soffice 程序共用設定檔而衝突
    proc = subprocess.run(
        [str(SOFFICE), f"-env:UserInstallation={profile.as_uri()}",
         "--headless", "--norestore", "--convert-to", fmt, "--outdir", str(out_dir), str(src)],
        capture_output=True, text=True, timeout=180,
    )
    out = out_dir / f"{src.stem}.{fmt.split(':')[0]}"
    assert proc.returncode == 0, proc.stderr
    assert out.is_file(), f"沒有輸出檔案\nstdout={proc.stdout}\nstderr={proc.stderr}"
    return out


@pytest.fixture
def sample_docx(tmp_path: Path) -> Path:
    d = docx.Document()
    d.add_heading(TEXT_EN, level=1)
    d.add_paragraph(TEXT_ZH)
    table = d.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "A1"
    table.cell(1, 1).text = "B2"
    p = tmp_path / "sample.docx"
    d.save(p)
    return p


def test_docx_to_pdf_preserves_text(sample_docx: Path, tmp_path: Path):
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    pdf = _convert(sample_docx, "pdf", out_dir, tmp_path / "profile")
    texts = page_texts(pdf)
    text = "".join(texts)
    assert len(texts) >= 1
    assert TEXT_EN in text
    assert TEXT_ZH in text
    assert "B2" in text


def test_docx_to_doc_and_doc_back_to_docx(sample_docx: Path, tmp_path: Path):
    profile = tmp_path / "profile"
    mid = tmp_path / "mid"
    mid.mkdir()
    doc_file = _convert(sample_docx, "doc", mid, profile)
    # 舊版 Word 二進位格式（OLE2）簽章
    assert doc_file.read_bytes()[:8] == bytes.fromhex("D0CF11E0A1B11AE1")
    back = tmp_path / "back"
    back.mkdir()
    docx_file = _convert(doc_file, "docx", back, profile)
    text = "\n".join(p.text for p in docx.Document(docx_file).paragraphs)
    assert TEXT_EN in text and TEXT_ZH in text
