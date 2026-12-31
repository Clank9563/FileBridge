"""建置 Windows 發佈資料夾：PyInstaller onedir + 隨附 LibreOffice，並在 exe 上執行自我測試。

前置：先執行 scripts/prepare_libreoffice.py 產生 vendor/LibreOffice。
輸出：dist/FileBridge/
  另將隨附第三方元件的授權文件收集到 licenses/，並產生 THIRD_PARTY_NOTICES.txt 總覽。
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist" / "FileBridge"
EXE = DIST / "FileBridge.exe"
LO_SRC = ROOT / "vendor" / "LibreOffice"

# 隨附的第三方元件：（套件名稱, 授權, 說明）。授權文件取自各套件的 metadata。
COMPONENTS = [
    ("PySide6", "LGPL-3.0-only", "Qt for Python：圖形介面。以動態連結（獨立 DLL）方式隨附，可自行替換。"),
    ("shiboken6", "LGPL-3.0-only", "PySide6 的繫結執行環境。"),
    ("pypdfium2", "BSD-3-Clause / Apache-2.0", "PDF 讀取、渲染、文字擷取與建立（內含 Google PDFium 及其相依元件，授權見 licenses/pypdfium2/）。"),
    ("pypdf", "BSD-3-Clause", "PDF 結構檢查。"),
    ("python-docx", "MIT", "DOCX 讀寫。"),
    ("python-pptx", "MIT", "PPTX 讀取。"),
    ("XlsxWriter", "BSD-2-Clause", "python-pptx 的相依套件。"),
    ("openpyxl", "MIT", "XLSX 讀寫。"),
    ("et_xmlfile", "MIT", "openpyxl 的相依套件。"),
    ("Pillow", "MIT-CMU", "圖片處理。"),
    ("lxml", "BSD-3-Clause", "XML 解析。"),
    ("Markdown", "BSD-3-Clause", "Markdown 解析。"),
    ("beautifulsoup4", "MIT", "HTML 解析與清理。"),
    ("soupsieve", "MIT", "beautifulsoup4 的相依套件。"),
    ("typing_extensions", "PSF-2.0", "相依套件。"),
]
_LICENSE_WORDS = ("LICEN", "COPYING", "NOTICE", "AUTHORS", "GPL")


def _extract_section(text: str, heading: str) -> str:
    """從 LibreOffice 的 license.txt 擷取一段授權全文（到下一個一級標題為止）。"""
    start = text.index(heading)
    end = text.find("\n# ", start + len(heading))
    return text[start:end if end != -1 else None]


def collect_licenses(dist: Path) -> None:
    from importlib.metadata import distribution

    out = dist / "licenses"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    lines = ["FileBridge 隨附的第三方元件", "=" * 40, ""]
    for name, lic, desc in COMPONENTS:
        d = distribution(name)
        target = out / name
        target.mkdir()
        copied = 0
        for f in d.files or []:
            parts = [p.lower() for p in f.parts]
            if "licenses" in parts:        # dist-info/licenses/ 下的所有檔案（保留子資料夾，例如 PDFium 的相依元件授權）
                dest = target.joinpath(*f.parts[parts.index("licenses") + 1:])
            elif any(w in f.name.upper() for w in _LICENSE_WORDS):
                dest = target / f.name
            else:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(d.locate_file(f), dest)
            copied += 1
        lines += [f"{name} {d.version}", f"  授權：{lic}", f"  用途：{desc}", f"  授權文件：licenses/{name}/", ""]
        if name in ("PySide6", "shiboken6") or copied == 0:
            # PySide6 套件只附商業授權說明；LGPL / GPL 全文取自 LibreOffice 隨附的授權文件
            lo_text = (LO_SRC / "license.txt").read_text(encoding="utf-8")
            (target / "LGPL-3.0.txt").write_text(
                _extract_section(lo_text, "# GNU LESSER GENERAL PUBLIC LICENSE\n\nVersion 3"), encoding="utf-8")
            (target / "GPL-3.0.txt").write_text(
                _extract_section(lo_text, "# GNU GENERAL PUBLIC LICENSE\n\nVersion 3"), encoding="utf-8")
    py_license = Path(sys.base_prefix) / "LICENSE.txt"
    (out / "Python").mkdir()
    shutil.copy2(py_license, out / "Python" / "LICENSE.txt")
    lines += [f"Python {sys.version.split()[0]}", "  授權：PSF-2.0", "  授權文件：licenses/Python/", "",
              "LibreOffice（LibreOffice 資料夾）", "  授權：MPL-2.0 等（詳見 LibreOffice/license.txt、LICENSE.html）", ""]
    (dist / "THIRD_PARTY_NOTICES.txt").write_text("\n".join(lines), encoding="utf-8")
    for folder in out.iterdir():   # 每個元件都必須有授權文件
        if not any(folder.iterdir()):
            raise SystemExit(f"缺少授權文件：{folder.name}")


def main() -> int:
    if not (LO_SRC / "program" / "soffice.exe").is_file():
        print("找不到 vendor/LibreOffice，請先執行 scripts/prepare_libreoffice.py")
        return 1
    pyinstaller = Path(sys.executable).with_name("pyinstaller.exe")
    subprocess.run([str(pyinstaller), str(ROOT / "udc.spec"), "--noconfirm", "--log-level", "WARN"],
                   cwd=ROOT, check=True)
    # LibreOffice 放在 exe 旁（不放進 _internal），保持其原本的目錄結構
    shutil.copytree(LO_SRC, DIST / "LibreOffice", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))   # 開發或測試時產生的 Python 快取不隨附
    collect_licenses(DIST)
    print("在 exe 上執行自我測試…")
    # exe 是視窗程式（沒有主控台），自我測試結果寫入檔案後再印出
    report = ROOT / "build" / "selftest_report.txt"
    report.parent.mkdir(exist_ok=True)
    report.unlink(missing_ok=True)
    result = subprocess.run([str(EXE), "--selftest", "--report", str(report)])
    print(report.read_text(encoding="utf-8") if report.is_file() else "（沒有產生自我測試報告）")
    size = sum(f.stat().st_size for f in DIST.rglob("*") if f.is_file())
    print(f"發佈資料夾：{DIST}（{size / 1024 / 1024:,.0f} MB）")
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
