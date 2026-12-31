"""執行環境檢查：Python 版本、必要套件、LibreOffice。

結果供轉換能力白名單使用：引擎不存在時，對應轉換必須為 DISABLED。
"""
from __future__ import annotations

import importlib
import importlib.metadata
import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

from universal_converter.config.paths import app_dir, is_frozen

MIN_PYTHON = (3, 12)

# (import 名稱, 發佈套件名稱)
REQUIRED_PACKAGES: list[tuple[str, str]] = [
    ("PySide6", "PySide6"),
    ("pypdfium2", "pypdfium2"),
    ("pypdf", "pypdf"),
    ("docx", "python-docx"),
    ("openpyxl", "openpyxl"),
    ("pptx", "python-pptx"),
    ("PIL", "Pillow"),
    ("markdown", "Markdown"),
    ("bs4", "beautifulsoup4"),
]

_LIBREOFFICE_CANDIDATES = [
    Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),
    Path(r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"),
]


@dataclass
class PackageStatus:
    name: str
    available: bool
    version: str | None = None
    error: str | None = None


@dataclass
class EngineStatus:
    name: str
    available: bool
    path: str | None = None
    version: str | None = None
    error: str | None = None


@dataclass
class EnvironmentReport:
    python_version: str
    python_ok: bool
    packages: list[PackageStatus] = field(default_factory=list)
    libreoffice: EngineStatus | None = None

    @property
    def missing_packages(self) -> list[str]:
        return [p.name for p in self.packages if not p.available]

    @property
    def core_ok(self) -> bool:
        """核心可執行條件：Python 版本與所有 Python 套件就緒（LibreOffice 為選用引擎）。"""
        return self.python_ok and not self.missing_packages


def check_package(import_name: str, dist_name: str) -> PackageStatus:
    try:
        importlib.import_module(import_name)
    except Exception as exc:  # 匯入失敗的原因可能多樣，統一記錄
        return PackageStatus(dist_name, False, error=f"{type(exc).__name__}: {exc}")
    try:
        version = importlib.metadata.version(dist_name)
    except importlib.metadata.PackageNotFoundError:
        version = None
    return PackageStatus(dist_name, True, version)


def bundled_libreoffice() -> Path:
    """隨附的 LibreOffice 可攜版：打包後位於 exe 旁的 LibreOffice/，開發時位於 vendor/LibreOffice/。"""
    base = app_dir() if is_frozen() else app_dir() / "vendor"
    return base / "LibreOffice" / "program" / "soffice.exe"


def find_libreoffice() -> Path | None:
    """依序檢查環境變數 UDC_SOFFICE、隨附版本、PATH、Windows 預設安裝路徑。

    隨附版本優先於系統安裝版：它是經過整合測試的固定版本。
    """
    env = os.environ.get("UDC_SOFFICE")
    if env and Path(env).is_file():
        return Path(env)
    bundled = bundled_libreoffice()
    if bundled.is_file():
        return bundled
    for name in ("soffice.exe", "soffice"):
        found = shutil.which(name)
        if found:
            return Path(found)
    for candidate in _LIBREOFFICE_CANDIDATES:
        if candidate.is_file():
            return candidate
    return None


def windows_file_version(path: Path) -> str | None:
    """讀取 Windows 執行檔的 FileVersion 資源，不需啟動程序。"""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    ver = ctypes.WinDLL("version")
    size = ver.GetFileVersionInfoSizeW(str(path), None)
    if not size:
        return None
    buf = ctypes.create_string_buffer(size)
    if not ver.GetFileVersionInfoW(str(path), 0, size, buf):
        return None
    ptr = ctypes.c_void_p()
    length = wintypes.UINT()
    if not ver.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(length)):
        return None
    # VS_FIXEDFILEINFO：dwFileVersionMS 位於偏移 8，dwFileVersionLS 位於偏移 12
    ms, ls = ctypes.cast(ptr, ctypes.POINTER(wintypes.DWORD * 4)).contents[2:4]
    return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"


def check_libreoffice() -> EngineStatus:
    # 不執行 soffice --version：Windows 上該指令可能不會結束。
    # 引擎能否實際轉換，由白名單的整合測試證明，而非由此處判定。
    path = find_libreoffice()
    if path is None:
        return EngineStatus("LibreOffice", False, error="找不到 soffice 執行檔")
    try:
        version = windows_file_version(path)
    except OSError as exc:
        return EngineStatus("LibreOffice", False, str(path), error=str(exc))
    return EngineStatus("LibreOffice", True, str(path), version)


def collect_environment(include_libreoffice: bool = True) -> EnvironmentReport:
    report = EnvironmentReport(
        python_version=sys.version.split()[0],
        python_ok=sys.version_info[:2] >= MIN_PYTHON,
        packages=[check_package(i, d) for i, d in REQUIRED_PACKAGES],
    )
    if include_libreoffice:
        report.libreoffice = check_libreoffice()
    return report


def format_report(report: EnvironmentReport) -> str:
    def mark(ok: bool) -> str:
        return "[OK]  " if ok else "[FAIL]"

    lines = [f"{mark(report.python_ok)} Python {report.python_version} (需要 >= {MIN_PYTHON[0]}.{MIN_PYTHON[1]})"]
    for p in report.packages:
        lines.append(f"{mark(p.available)} {p.name} {p.version or ''} {p.error or ''}".rstrip())
    lo = report.libreoffice
    if lo is not None:
        detail = lo.version or lo.error or ""
        lines.append(f"{mark(lo.available)} LibreOffice {lo.path or ''} {detail}".rstrip())
    return "\n".join(lines)


def main() -> int:
    report = collect_environment()
    print(format_report(report))
    return 0 if report.core_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
