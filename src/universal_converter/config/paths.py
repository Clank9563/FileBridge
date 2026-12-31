"""應用程式路徑設定。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "FileBridge"   # 應用程式名稱：視窗標題、使用者資料夾
APP_VERSION = "0.1.0"     # 與 pyproject.toml 的 version 一致（打包後讀不到套件 metadata）


def app_data_dir() -> Path:
    """使用者資料目錄（日誌、設定）。打包後不可寫入程式目錄，因此使用 %LOCALAPPDATA%。"""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / APP_NAME


def log_dir() -> Path:
    return app_data_dir() / "logs"


def is_frozen() -> bool:
    return getattr(sys, "frozen", False)


def app_dir() -> Path:
    """程式所在目錄：打包後為 exe 所在資料夾，開發時為專案根目錄。"""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[3]


def resource_dir() -> Path:
    """唯讀資源目錄：打包後為 PyInstaller 解出的 _MEIPASS（onedir 為 _internal）。"""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", app_dir()))
    return app_dir() / "resources"
