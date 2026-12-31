"""測試樣本產生器：以實際函式庫產生真實文件（非 Mock）。

每種格式產生：normal、empty（0 位元組）、blank（合法但無內容）、rich、special（特殊字元）、
corrupted（損壞）、wrong_ext（內容為其他格式）。
DOC / PPT 與加密 Office 檔需要 LibreOffice，由 build_libreoffice_samples 另外產生。
"""
from __future__ import annotations

import io
import subprocess
import zipfile
from pathlib import Path

import docx
import openpyxl
import pptx
from docx.shared import Inches
from PIL import Image

from pdf_tools import PdfBuilder

SPECIAL = "特殊字元：中文繁體、简体、日本語、한국어、emoji 😀🎉、符號 <>&\"'%$#@!、阿拉伯文 مرحبا、零寬​字元"
KINDS = ("normal", "empty", "blank", "rich", "special", "corrupted", "wrong_ext")


def _png_bytes(size=(64, 48), color=(200, 30, 30, 255), mode="RGBA") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, "PNG")
    return buf.getvalue()


def _truncate(src: Path, dst: Path, keep: float = 0.5) -> Path:
    data = src.read_bytes()
    dst.write_bytes(data[: max(16, int(len(data) * keep))])
    return dst


# ── 各格式 ──

def make_pdf(path: Path, kind: str) -> None:
    doc = PdfBuilder()
    if kind == "blank":
        doc.new_page()
    elif kind == "rich":
        for i in range(3):
            page = doc.new_page()
            page.text(72, 72, f"Rich PDF page {i + 1}", size=20)
            page.text(72, 110, "Lorem ipsum dolor sit amet, consectetur adipiscing elit.")
            page.image((72, 150, 272, 300), _png_bytes((200, 150)))
    elif kind == "special":
        doc.new_page().wrapped(50, 70, SPECIAL, width=500)
    else:
        doc.new_page().text(72, 72, "Normal PDF document 123")
    doc.save(path)


def make_docx(path: Path, kind: str) -> None:
    d = docx.Document()
    if kind == "rich":
        d.add_heading("Rich Document 標題", level=1)
        d.add_paragraph("第一段文字，包含粗體。").runs[0].bold = True
        d.add_paragraph("項目一", style="List Bullet")
        d.add_paragraph("項目二", style="List Bullet")
        t = d.add_table(rows=3, cols=3)
        for r in range(3):
            for c in range(3):
                t.cell(r, c).text = f"R{r}C{c}"
        d.add_picture(io.BytesIO(_png_bytes((120, 80), mode="RGB", color=(30, 90, 200))), width=Inches(1.5))
        d.add_page_break()
        d.add_paragraph("第二頁內容。")
    elif kind == "special":
        d.add_paragraph(SPECIAL)
    elif kind != "blank":
        d.add_paragraph("Normal Word document 一般文件")
    d.save(path)


def make_xlsx(path: Path, kind: str) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    if kind == "rich":
        ws.title = "銷售"
        ws.append(["品項", "數量", "單價", "小計"])
        for i in range(1, 11):
            ws.append([f"商品{i}", i, 10.5 * i, f"=B{i + 1}*C{i + 1}"])
        ws2 = wb.create_sheet("摘要")
        ws2["A1"], ws2["B1"] = "總計", "=SUM(銷售!D2:D11)"
    elif kind == "special":
        ws["A1"] = SPECIAL
    elif kind != "blank":
        ws["A1"], ws["B1"] = "名稱", "數值"
        ws["A2"], ws["B2"] = "測試", 42
    wb.save(path)


def make_pptx(path: Path, kind: str) -> None:
    prs = pptx.Presentation()
    if kind == "rich":
        for i in range(3):
            s = prs.slides.add_slide(prs.slide_layouts[1])
            s.shapes.title.text = f"投影片 {i + 1}"
            s.placeholders[1].text = f"內容重點 {i + 1}"
        prs.slides[0].shapes.add_picture(io.BytesIO(_png_bytes((100, 100))), pptx.util.Inches(5), pptx.util.Inches(4))
    elif kind == "special":
        prs.slides.add_slide(prs.slide_layouts[0]).shapes.title.text = SPECIAL
    elif kind != "blank":
        prs.slides.add_slide(prs.slide_layouts[0]).shapes.title.text = "Normal presentation"
    prs.save(path)


def make_image(path: Path, kind: str, pil_format: str) -> None:
    mode = "RGB" if pil_format == "JPEG" else "RGBA"
    if kind == "blank":
        img = Image.new(mode, (32, 32), "white")
    elif kind == "rich":
        img = Image.new(mode, (640, 480))
        img.putdata([((x * 7) % 256, (y * 3) % 256, (x + y) % 256) + (() if mode == "RGB" else ((x % 256),))
                     for y in range(480) for x in range(640)])
    else:
        img = Image.new(mode, (64, 48), (10, 120, 200) if mode == "RGB" else (10, 120, 200, 128))
    img.save(path, pil_format)


TEXT_CONTENT = {
    "md": {
        "normal": "# 標題\n\n一般 Markdown 文件。\n",
        "rich": "# 標題\n\n## 子標題\n\n- 項目一\n- 項目二\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n```python\nprint('hi')\n```\n",
    },
    "txt": {"normal": "一般純文字文件。\r\n第二行。\r\n", "rich": "第一行\n第二行\n\n段落二\t含 Tab\n" * 50},
    "html": {
        "normal": "<!DOCTYPE html><html><head><meta charset='utf-8'><title>t</title></head><body><p>一般網頁</p></body></html>",
        "rich": "<html><body><h1>標題</h1><table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>"
                "<ul><li>一</li><li>二</li></ul><img src='data:image/png;base64,iVBORw0KGgo='></body></html>",
    },
    "csv": {"normal": "名稱,數值\n測試,42\n", "rich": "id,name,price,note\n" + "".join(
        f'{i},商品{i},{i * 1.5},"含逗號, 與 ""引號"""\n' for i in range(100))},
}


def make_text(path: Path, kind: str, ext: str) -> None:
    if kind == "blank":
        path.write_text("   \n\t\n", encoding="utf-8")
    elif kind == "special":
        body = {"html": f"<p>{SPECIAL.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')}</p>",
                "csv": f'"{SPECIAL.replace(chr(34), chr(34) * 2)}",1\n'}.get(ext, SPECIAL + "\n")
        path.write_text(body, encoding="utf-8")
    else:
        path.write_text(TEXT_CONTENT[ext][kind if kind in TEXT_CONTENT[ext] else "normal"], encoding="utf-8")


BUILDERS = {
    "pdf": make_pdf, "docx": make_docx, "xlsx": make_xlsx, "pptx": make_pptx,
    "png": lambda p, k: make_image(p, k, "PNG"),
    "jpg": lambda p, k: make_image(p, k, "JPEG"),
    "webp": lambda p, k: make_image(p, k, "WEBP"),
    **{e: (lambda ext: lambda p, k: make_text(p, k, ext))(e) for e in ("md", "txt", "html", "csv")},
}


def build_samples(root: Path) -> dict[tuple[str, str], Path]:
    """產生 11 種格式（不含 DOC/PPT）× 7 種樣本。"""
    root.mkdir(parents=True, exist_ok=True)
    out: dict[tuple[str, str], Path] = {}
    for ext, build in BUILDERS.items():
        for kind in ("normal", "blank", "rich", "special"):
            p = root / f"{kind}.{ext}"
            build(p, kind)
            out[(ext, kind)] = p
        empty = root / f"empty.{ext}"
        empty.write_bytes(b"")
        out[(ext, "empty")] = empty
        corrupted = root / f"corrupted.{ext}"
        if ext in ("md", "txt", "html", "csv"):
            corrupted.write_bytes(bytes(range(256)) * 4)  # 二進位資料
        else:
            _truncate(out[(ext, "rich")], corrupted)
        out[(ext, "corrupted")] = corrupted
    # 副檔名錯誤：內容為其他格式
    for ext, other in [("pdf", "txt"), ("docx", "pdf"), ("xlsx", "docx"), ("pptx", "png"), ("png", "jpg"),
                       ("jpg", "png"), ("webp", "png"), ("md", "pdf"), ("txt", "png"), ("html", "docx"), ("csv", "xlsx")]:
        p = root / f"wrong_ext.{ext}"
        p.write_bytes(out[(other, "normal")].read_bytes())
        out[(ext, "wrong_ext")] = p
    return out


# ── 特殊安全樣本 ──

def make_zip_bomb(path: Path, uncompressed_mb: int = 50) -> None:
    """合法 DOCX 外殼，其中一個項目為高壓縮比的大量零值。"""
    make_docx(path, "normal")
    with zipfile.ZipFile(path, "a", zipfile.ZIP_DEFLATED) as zf:
        with zf.open("word/media/bomb.bin", "w") as f:
            chunk = b"\0" * (1024 * 1024)
            for _ in range(uncompressed_mb):
                f.write(chunk)


def make_path_traversal_docx(path: Path) -> None:
    make_docx(path, "normal")
    with zipfile.ZipFile(path, "a") as zf:
        zf.writestr("../../evil.txt", "x")


def make_macro_docm_as_docx(path: Path) -> None:
    """將 DOCX 的主文件 Content-Type 改為巨集版本（模擬改名為 .docx 的 DOCM）。"""
    src = io.BytesIO()
    d = docx.Document()
    d.add_paragraph("macro")
    d.save(src)
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item)
            if item.filename == "[Content_Types].xml":
                data = data.replace(b"wordprocessingml.document.main+xml", b"ms-word.document.macroEnabled.main+xml") \
                           .replace(b"application/vnd.openxmlformats-officedocument.ms-word", b"application/vnd.ms-word")
            zout.writestr(item, data)


def make_plain_zip_as_docx(path: Path) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("readme.txt", "not an office file")


def make_encrypted_pdf(path: Path) -> None:
    PdfBuilder().new_page().text(72, 72, "secret").save(path, password="pw")


def make_huge_dimension_png(path: Path) -> None:
    Image.new("1", (12000, 12000)).save(path, "PNG")  # 1.44 億像素，但檔案很小


def make_animated_webp(path: Path) -> None:
    frames = [Image.new("RGB", (32, 32), c) for c in ("red", "green", "blue")]
    frames[0].save(path, "WEBP", save_all=True, append_images=frames[1:], duration=100)


# ── 需要 LibreOffice 的樣本 ──

def build_libreoffice_samples(root: Path, soffice: Path, base: dict[tuple[str, str], Path]) -> dict[str, Path]:
    """以 LibreOffice 轉出 DOC / PPT / XLS，並以 UNO 產生加密檔。"""
    from universal_converter.engines.libreoffice_engine import LibreOfficeEngine
    root.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}
    eng = LibreOfficeEngine(soffice, pool_size=1, work_root=root)
    try:
        for name, src, conv, ext in [
            ("doc_normal", base[("docx", "normal")], "doc:MS Word 97", "doc"),
            ("doc_rich", base[("docx", "rich")], "doc:MS Word 97", "doc"),
            ("doc_blank", base[("docx", "blank")], "doc:MS Word 97", "doc"),
            ("ppt_normal", base[("pptx", "normal")], "ppt:MS PowerPoint 97", "ppt"),
            ("ppt_rich", base[("pptx", "rich")], "ppt:MS PowerPoint 97", "ppt"),
            ("xls_normal", base[("xlsx", "normal")], "xls:MS Excel 97", "xls"),
        ]:
            tmp = eng.convert(src, conv, ext, 180)
            dst = root / f"{name}.{ext}"
            dst.write_bytes(tmp.read_bytes())
            eng.discard(tmp)
            out[name] = dst
    finally:
        eng.close()

    jobs = [("enc_docx", base[("docx", "normal")], "docx", "MS Word 2007 XML"),
            ("enc_doc", base[("docx", "normal")], "doc", "MS Word 97"),
            ("enc_xlsx", base[("xlsx", "normal")], "xlsx", "Calc MS Excel 2007 XML"),
            ("enc_pptx", base[("pptx", "normal")], "pptx", "Impress MS PowerPoint 2007 XML")]
    for name, src, ext, flt in jobs:
        out[name] = None
        for attempt in range(2):
            try:
                out[name] = _encrypt(soffice, root, src, root / f"{name}_{attempt}.{ext}", flt, timeout=60)
                break
            except RuntimeError:
                continue  # Impress 透過 UNO 存加密檔偶發卡住（已觀察到），重試一次；仍失敗則由測試標記為 skip
    return out


def _encrypt(soffice: Path, root: Path, src: Path, dst: Path, flt: str, timeout: float = 120) -> Path:
    """每個檔案獨立一個 LibreOffice 工作階段；不使用管線（避免孫程序持有管線造成等待），逾時則終止整個程序樹。"""
    from universal_converter.engines.libreoffice_engine import kill_process_tree
    # 複製來源：UNO 直接開啟檔案會在其所在資料夾產生 .~lock 檔
    work = root / f"enc_{dst.stem}"
    work.mkdir()
    src_copy = work / f"src{src.suffix}"
    src_copy.write_bytes(src.read_bytes())
    proc = subprocess.Popen([str(soffice.parent / "python.exe"), str(Path(__file__).with_name("lo_encrypt.py")),
                             str(soffice), str(work / "profile"), "pw", str(src_copy), str(dst), flt],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_process_tree(proc.pid)
        raise RuntimeError(f"產生加密樣本逾時：{dst.name}")
    if not dst.is_file():
        raise RuntimeError(f"產生加密樣本失敗：{dst.name}（exit={proc.returncode}）")
    return dst
