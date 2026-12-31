"""輸出安全：輸出注入（HTML / Markdown / CSV）、資料覆蓋、保留檔名、暫存目錄安全、檔名穿越。"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path

import docx
import markdown
import openpyxl
import pytest
from bs4 import BeautifulSoup
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from pdf_tools import PdfBuilder
from universal_converter.converters.text_converter import MD_EXTENSIONS
from universal_converter.core import conversion_manager as cm
from universal_converter.core.conversion_manager import ConversionTask, new_task_id, safe_stem
from universal_converter.core.temp_manager import TempManager
from universal_converter.gui.app import create_manager
from universal_converter.models.enums import DocFormat as F, TaskStatus
from universal_converter.utils.environment import collect_environment

PAYLOADS = ['<script>alert(1)</script>', '<img src=x onerror=alert(2)>', '[點我](javascript:alert(3))',
            '<a href="javascript:alert(4)">連結</a>', '<svg onload=alert(6)>', '"><iframe src=x>']


@pytest.fixture(scope="module")
def manager(tmp_path_factory):
    root = tmp_path_factory.mktemp("out_safety")
    return create_manager(collect_environment(), root / "log.txt", root / "temp", root / "data")


def _run(manager, src: Path, target: F, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    return manager.run(ConversionTask(new_task_id(), manager.validate(src), target, out))


def dangerous_parts(html: str) -> list[str]:
    """瀏覽器中可執行的內容：危險標籤、on* 事件屬性、javascript: 等網址。"""
    found = []
    for tag in BeautifulSoup(html, "html.parser").find_all(True):
        if tag.name in ("script", "iframe", "svg", "object", "embed"):
            found.append(f"<{tag.name}>")
        for attr, value in tag.attrs.items():
            if attr.lower().startswith("on"):
                found.append(f"{tag.name}@{attr}")
            if attr.lower() in ("href", "src") and isinstance(value, str) and \
                    value.strip().lower().startswith(("javascript:", "vbscript:", "file:", "data:text")):
                found.append(f"{tag.name}@{attr}={value[:30]}")
    return found


def _rendered(path: Path, target: F) -> str:
    raw = path.read_text(encoding="utf-8-sig")
    return markdown.markdown(raw, extensions=MD_EXTENSIONS) if target == F.MD else raw


def _hyperlink(par, url: str, label: str) -> None:
    rid = par.part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
                             is_external=True)
    h, r, t = OxmlElement("w:hyperlink"), OxmlElement("w:r"), OxmlElement("w:t")
    h.set(qn("r:id"), rid)
    t.text = label
    r.append(t)
    h.append(r)
    par._p.append(h)


def _injection_sources(d: Path) -> dict[str, tuple[Path, F, list[F]]]:
    text = "\n".join(f"第{i}行 {p}" for i, p in enumerate(PAYLOADS))
    (d / "inj.txt").write_text(text + "\n", encoding="utf-8")
    (d / "inj.md").write_text(text + "\n\n[壞](javascript:alert(7)) [好](https://example.com)\n", encoding="utf-8")
    (d / "inj.csv").write_text("a,b\n" + "\n".join(f'{i},"{p.replace(chr(34), chr(34) * 2)}"'
                                                   for i, p in enumerate(PAYLOADS)) + "\n", encoding="utf-8")
    esc = [p.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;") for p in PAYLOADS]
    (d / "inj.html").write_text("<p>" + "</p><p>".join(esc) + '</p><p><a href="JaVaScRiPt:alert(8)">壞</a></p>',
                                encoding="utf-8")
    doc = docx.Document()
    for p in PAYLOADS:
        doc.add_paragraph(p)
    par = doc.add_paragraph("連結：")
    _hyperlink(par, "javascript:alert(11)", "JS連結")
    _hyperlink(par, "https://example.com/", "正常連結")
    doc.save(d / "inj.docx")
    wb = openpyxl.Workbook()
    for i, p in enumerate(PAYLOADS, 1):
        wb.active.cell(i, 1, p)
    wb.active.cell(len(PAYLOADS) + 1, 1, '=HYPERLINK("javascript:alert(12)","XL連結")')
    wb.save(d / "inj.xlsx")
    page = PdfBuilder().new_page()
    for i, p in enumerate(PAYLOADS):
        page.text(50, 60 + i * 20, p)
    page.save(d / "inj.pdf")
    return {"txt": (d / "inj.txt", F.TXT, [F.HTML, F.MD]), "md": (d / "inj.md", F.MD, [F.HTML]),
            "csv": (d / "inj.csv", F.CSV, [F.HTML, F.MD]), "html": (d / "inj.html", F.HTML, [F.MD]),
            "docx": (d / "inj.docx", F.DOCX, [F.HTML, F.MD]), "xlsx": (d / "inj.xlsx", F.XLSX, [F.HTML]),
            "pdf": (d / "inj.pdf", F.PDF, [F.HTML, F.MD])}


# ── 輸出注入 ──
@pytest.mark.requires_libreoffice
@pytest.mark.parametrize("kind", ["txt", "md", "csv", "html", "docx", "xlsx", "pdf"])
def test_html_and_markdown_outputs_contain_nothing_executable(soffice, manager, tmp_path, kind):
    src, fmt, targets = _injection_sources(tmp_path)[kind]
    for t in targets:
        r = _run(manager, src, t, tmp_path / "out" / t.value)
        assert r.succeeded, (t, r.message)
        html = _rendered(r.outputs[0], t)
        assert dangerous_parts(html) == [], (t, dangerous_parts(html))
        if fmt != F.MD:     # Markdown 中的 <script> 是內嵌 HTML（不是文字），依設計經安全清理移除
            visible = BeautifulSoup(html, "html.parser").get_text()
            assert "alert(1)" in visible        # 惡意字串以「文字」保留，沒有被刪除也沒有被執行


@pytest.mark.requires_libreoffice
def test_libreoffice_html_keeps_safe_links_and_link_text(soffice, manager, tmp_path):
    src, _, _ = _injection_sources(tmp_path)["docx"]
    r = _run(manager, src, F.HTML, tmp_path / "out")
    soup = BeautifulSoup(r.outputs[0].read_text(encoding="utf-8"), "html.parser")
    hrefs = [a.get("href") for a in soup.find_all("a") if a.get("href")]
    assert "https://example.com/" in hrefs
    assert "JS連結" in soup.get_text() and "正常連結" in soup.get_text()


@pytest.mark.requires_libreoffice
def test_csv_formula_injection_is_warned_and_data_kept(soffice, manager, tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["名稱", "內容"])
    ws.append(["攻擊", "=cmd|' /C calc'!A0"])
    ws.cell(2, 2).data_type = "s"            # 以文字儲存（不是公式）
    ws.append(["負數", -5])
    src = tmp_path / "formula.xlsx"
    wb.save(src)
    r = _run(manager, src, F.CSV, tmp_path / "out")
    assert r.succeeded
    text = r.outputs[0].read_bytes().decode("utf-8-sig")
    assert "=cmd|' /C calc'!A0" in text      # 資料照原樣輸出
    warn = [w for w in r.warnings if "可能被當成公式執行" in w]
    assert len(warn) == 1 and "1 個儲存格" in warn[0]   # 負數不計入


# ── 保留檔名 ──
@pytest.mark.parametrize("stem, expected", [
    ("CON", "CON_"), ("nul", "nul_"), ("Aux", "Aux_"), ("COM1", "COM1_"), ("lpt9", "lpt9_"),
    ("CONIN$", "CONIN$_"), ("con.v2", "con_.v2"), ("CON ", "CON _"),
    ("CONTRACT", "CONTRACT"), ("COM10", "COM10"), ("報告", "報告"), ("my.con", "my.con"),
])
def test_reserved_device_names_are_made_safe(stem, expected):
    assert safe_stem(stem) == expected


def test_reserved_name_source_end_to_end(manager, samples, tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    src = Path(shutil.copy2(samples[("png", "rich")], src_dir / "CON.png"))
    r = _run(manager, src, F.JPG, tmp_path / "out")
    assert r.succeeded and r.output_path.name == "CON_.jpg" and r.output_path.is_file()


# ── 資料覆蓋 ──
def test_file_created_during_placement_is_never_overwritten(manager, samples, tmp_path, monkeypatch):
    """模擬競爭：選定輸出檔名後、寫入前，另一個程式剛好建立了同名檔案。"""
    out = tmp_path / "out"
    out.mkdir()
    original = cm._copy_exclusive
    intruder = out / "rich.webp"

    def racing(src, dest):
        if dest == intruder and not intruder.exists():
            intruder.write_bytes(b"other program's data")
        return original(src, dest)

    monkeypatch.setattr(cm, "_copy_exclusive", racing)
    r = _run(manager, samples[("png", "rich")], F.WEBP, out)
    assert r.succeeded and r.output_path.name == "rich (2).webp"
    assert intruder.read_bytes() == b"other program's data"


def test_existing_files_and_folders_with_output_names_are_untouched(manager, samples, tmp_path):
    out = tmp_path / "out"
    (out / "rich").mkdir(parents=True)                    # 多頁輸出資料夾同名
    (out / "rich" / "keep.txt").write_text("保留", encoding="utf-8")
    (out / "rich.png").write_bytes(b"existing")
    r = _run(manager, samples[("pdf", "rich")], F.PNG, out)
    assert r.succeeded and r.output_path.name == "rich (2)" and len(r.outputs) == 3
    assert (out / "rich" / "keep.txt").read_text(encoding="utf-8") == "保留"
    assert sorted(p.name for p in (out / "rich").iterdir()) == ["keep.txt"]
    assert (out / "rich.png").read_bytes() == b"existing"


# ── 暫存目錄安全 ──
def _junction(link: Path, target: Path) -> None:
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)


def test_task_temp_dirs_are_unique_and_unpredictable(tmp_path):
    temp = TempManager(tmp_path / "temp")
    with temp.task_dir("same-id") as a, temp.task_dir("same-id") as b:
        assert a != b and a.parent == b.parent == temp.root
        assert a.name.startswith("task_same-id_") and len(a.name) > len("task_same-id_") + 5
    assert not any(temp.root.iterdir())


def test_stale_purge_does_not_follow_junctions(tmp_path):
    victim = tmp_path / "user_documents"
    victim.mkdir()
    (victim / "important.docx").write_bytes(b"precious")
    temp = TempManager(tmp_path / "temp")
    link = temp.root / "task_evil_link"
    _junction(link, victim)
    temp.purge_stale(older_than_seconds=-1)    # 所有項目都視為過期（Windows 無法單獨設定 junction 的時間）
    assert (victim / "important.docx").read_bytes() == b"precious"


def test_task_cleanup_does_not_follow_junctions(tmp_path):
    victim = tmp_path / "user_documents"
    victim.mkdir()
    (victim / "important.docx").write_bytes(b"precious")
    temp = TempManager(tmp_path / "temp")
    with temp.task_dir("t1") as work:
        _junction(work / "link", victim)     # 例如轉換器或惡意文件在暫存目錄中產生連結
    assert (victim / "important.docx").read_bytes() == b"precious"
    assert not any(temp.root.iterdir())


# ── 檔名穿越：工作表名稱會成為 CSV 檔名 ──
@pytest.mark.requires_libreoffice
def test_sheet_names_cannot_escape_output_folder(soffice, manager, tmp_path):
    wb = openpyxl.Workbook()
    wb.active.title = ".."
    wb.active["A1"] = "上層"
    for name in ("CON", "a..b", "  空白  "):
        wb.create_sheet(name)["A1"] = name
    src = tmp_path / "sheets.xlsx"
    wb.save(src)
    out = tmp_path / "out"
    r = _run(manager, src, F.CSV, out)
    assert r.succeeded, r.message
    folder = r.output_path
    assert folder.parent == out and len(r.outputs) == 4
    for p in r.outputs:
        assert p.parent == folder and p.is_file()
        assert p.resolve().is_relative_to(folder.resolve())
    assert sorted(p.name for p in out.iterdir()) == [folder.name]       # 沒有檔案寫到資料夾外


def test_source_is_byte_identical_after_every_kind_of_failure(manager, samples, tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    src = Path(shutil.copy2(samples[("pdf", "blank")], src_dir / "blank.pdf"))
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    r = _run(manager, src, F.TXT, tmp_path / "out")       # 沒有文字：拒絕
    assert r.status == TaskStatus.FAILED
    assert hashlib.sha256(src.read_bytes()).hexdigest() == digest
    assert sorted(p.name for p in src_dir.iterdir()) == ["blank.pdf"]
