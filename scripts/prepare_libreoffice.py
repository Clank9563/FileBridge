"""準備隨附的 LibreOffice 可攜版：下載官方 MSI → 驗證 SHA-256 → msiexec 管理員解壓 → 整理結構。

輸出：vendor/LibreOffice/program/soffice.exe
不會安裝到系統，也不會寫入登錄檔。

用法：
    python scripts/prepare_libreoffice.py                 # 下載並準備
    python scripts/prepare_libreoffice.py --msi <path>    # 使用已下載的 MSI（仍會驗證雜湊）
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

LO_VERSION = "25.8.7"
MSI_NAME = f"LibreOffice_{LO_VERSION}_Win_x86-64.msi"
MSI_URL = f"https://download.documentfoundation.org/libreoffice/stable/{LO_VERSION}/win/x86_64/{MSI_NAME}"
# 來源：官方 .mirrorlist 頁面公布的 SHA-256
MSI_SHA256 = "ecdb65e76f5e91dc198b8c8dce5b5d6e1eb12fea6023553e52b591afd10b619d"

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "vendor" / "LibreOffice"

# 管理員映像中要保留的項目（help 為離線說明，headless 轉換不需要）
KEEP = ["program", "share", "presets", "readmes", "LICENSE.html", "license.txt", "NOTICE", "CREDITS.fodt"]
TRIM_EXTENSIONS = {"nlpsolver", "wiki-publisher"}  # Java 擴充，轉換不使用
KEEP_UI_LANGS = {"zh-TW", "zh-CN"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(dest: Path) -> None:
    print(f"下載 {MSI_URL}")
    with urllib.request.urlopen(MSI_URL) as resp, dest.open("wb") as f:
        shutil.copyfileobj(resp, f)


def admin_extract(msi: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True)
    proc = subprocess.run(["msiexec.exe", "/a", str(msi), "/qn", f"TARGETDIR={out_dir}"])
    if proc.returncode != 0:
        raise SystemExit(f"msiexec 管理員解壓失敗，exit={proc.returncode}")


def trim(root: Path) -> None:
    """移除 headless 轉換用不到的大型元件以縮小發佈體積。精簡後必須以實際轉換測試驗證。"""
    ext = root / "share" / "extensions"
    for d in ext.iterdir():
        # 保留英文字典：英文自動連字號會影響 DOCX→PDF 的換行；其餘為拼字檢查用途
        if d.is_dir() and (d.name.startswith("dict-") and d.name != "dict-en"
                           or d.name in TRIM_EXTENSIONS):
            shutil.rmtree(d)
    res = root / "program" / "resource"
    for d in res.iterdir():
        # en-US 為內建預設，不在 resource 內
        if d.is_dir() and d.name not in KEEP_UI_LANGS:
            shutil.rmtree(d)


def assemble(admin_dir: Path, target: Path) -> None:
    staging = target.with_name(target.name + ".staging")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    for name in KEEP:
        src = admin_dir / name
        if src.is_dir():
            shutil.copytree(src, staging / name)
        elif src.is_file():
            shutil.copy2(src, staging / name)
    # app-local VC++ runtime：讓未安裝 VC++ 可轉散發套件的電腦也能執行
    for dll in (admin_dir / "System64").glob("*.dll"):
        shutil.copy2(dll, staging / "program" / dll.name)
    # 隨附字型放入 LibreOffice 私有字型目錄，確保各電腦排版一致
    fonts_dst = staging / "share" / "fonts" / "truetype"
    fonts_dst.mkdir(parents=True, exist_ok=True)
    for font in (admin_dir / "Fonts").rglob("*"):
        if font.is_file():
            shutil.copy2(font, fonts_dst / font.name)
    trim(staging)
    # 不隨附 Python 快取檔：內容會隨建置電腦的系統語言而不同（例如中文系統才有 cp950 的快取）
    for cache in list(staging.rglob("__pycache__")):
        shutil.rmtree(cache)
    if not (staging / "program" / "soffice.exe").is_file():
        raise SystemExit("整理後找不到 program/soffice.exe")
    if target.exists():
        shutil.rmtree(target)
    staging.rename(target)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--msi", type=Path, help="已下載的 MSI 路徑")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="udc_lo_") as tmp:
        tmp_dir = Path(tmp)
        msi = args.msi
        if msi is None:
            msi = tmp_dir / MSI_NAME
            download(msi)
        actual = sha256(msi)
        if actual != MSI_SHA256:
            raise SystemExit(f"SHA-256 不符，拒絕使用：{actual}")
        print("SHA-256 驗證通過")
        admin_dir = tmp_dir / "admin"
        admin_extract(msi, admin_dir)
        assemble(admin_dir, TARGET)

    size = sum(f.stat().st_size for f in TARGET.rglob("*") if f.is_file())
    print(f"完成：{TARGET / 'program' / 'soffice.exe'}（{size / 1024 / 1024:,.0f} MB）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
