# -*- mode: python ; coding: utf-8 -*-
# PyInstaller 設定。使用 onedir：PySide6 體積大，onefile 每次啟動都要解壓縮，啟動慢且易被防毒誤判。
# 建置：.venv\Scripts\pyinstaller.exe udc.spec --noconfirm

# environment.py 以字串動態匯入套件，PyInstaller 靜態分析偵測不到，必須明確列出
hiddenimports = [
    "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets",
    "pypdfium2", "pypdfium2_raw", "pypdf", "docx", "openpyxl", "pptx",
    "PIL.Image", "markdown", "bs4",
]

# 不需要的大型模組，避免打包體積膨脹
excludes = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia",
    "onnxruntime", "numpy", "tkinter",
    # 只供測試使用的套件
    "reportlab", "pytest", "pytestqt",
]

from PyInstaller.utils.hooks import copy_metadata

# 保留套件 metadata，讓執行期能取得引擎版本（白名單需記錄版本）
datas = []
for dist in ["PySide6", "pypdfium2", "pypdf", "python-docx", "openpyxl",
             "python-pptx", "Pillow", "Markdown", "beautifulsoup4"]:
    datas += copy_metadata(dist)
datas += [("resources/app.ico", ".")]   # 執行期視窗圖示（scripts/make_icon.py 產生）

# exe 的版本資訊（檔案內容 → 詳細資料）。SignPath 要求每個簽署的檔案都帶有產品名稱與版本，
# 版本號取自 config/paths.py 的 APP_VERSION，避免多處維護
import re
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

APP_VERSION = re.search(r'APP_VERSION = "([0-9.]+)"',
                        open("src/universal_converter/config/paths.py", encoding="utf-8").read()).group(1)
_numbers = tuple(int(x) for x in APP_VERSION.split("."))
_numbers += (0,) * (4 - len(_numbers))
version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=_numbers, prodvers=_numbers),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("FileDescription", "FileBridge"),
            StringStruct("FileVersion", APP_VERSION),
            StringStruct("InternalName", "FileBridge"),
            StringStruct("LegalCopyright", "Copyright 2026 Clank9563. Licensed under the Apache License 2.0."),
            StringStruct("OriginalFilename", "FileBridge.exe"),
            StringStruct("ProductName", "FileBridge"),
            StringStruct("ProductVersion", APP_VERSION),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
    ],
)

a = Analysis(
    ["main.py"],
    pathex=["src"],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FileBridge",
    console=False,  # 視窗程式；自我測試以 --report 寫入檔案
    upx=False,
    icon="resources/app.ico",   # exe 檔案圖示
    version=version_info,
)
coll = COLLECT(exe, a.binaries, a.datas, name="FileBridge", upx=False)
