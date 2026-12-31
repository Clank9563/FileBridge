"""發佈驗證：在接近使用者實際環境的條件下測試建置好的 exe。

1. 複製發佈資料夾到含中文與空白的路徑。
2. 極簡環境變數（PATH 不含 Python / uv、全新的 LOCALAPPDATA）執行 --selftest。
3. 程式資料夾設為唯讀（模擬安裝於 Program Files）再執行 --selftest。
4. 確認程式資料夾沒有任何檔案被新增或修改；日誌與轉換紀錄寫在 LOCALAPPDATA。
5. 不加參數啟動 GUI，確認主視窗出現後關閉。
6. exe 帶有正確的產品名稱與版本資訊（SignPath 程式碼簽章的要求）。

用法：.venv\\Scripts\\python.exe scripts\\verify_release.py
"""
from __future__ import annotations

import getpass
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist" / "FileBridge"
EXE_NAME = "FileBridge.exe"
WINDOW_TITLE = "FileBridge"


def snapshot(folder: Path) -> dict[str, str]:
    """程式資料夾中每個檔案的大小與修改時間（不讀內容，避免 1 GB 的雜湊時間）。"""
    return {str(p.relative_to(folder)): f"{p.stat().st_size}:{p.stat().st_mtime_ns}"
            for p in folder.rglob("*") if p.is_file()}


def clean_env(local_app_data: Path) -> dict[str, str]:
    # Windows 本身一定存在的系統變數；不含 Python、uv、開發工具相關設定
    keep = ("SystemRoot", "SystemDrive", "windir", "TEMP", "TMP", "USERPROFILE", "USERNAME", "USERDOMAIN",
            "COMPUTERNAME", "COMSPEC", "PATHEXT", "OS", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
            "PROCESSOR_IDENTIFIER", "HOMEDRIVE", "HOMEPATH", "APPDATA", "ProgramData", "ALLUSERSPROFILE",
            "PUBLIC", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "CommonProgramFiles",
            "CommonProgramFiles(x86)", "CommonProgramW6432")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    system = os.environ.get("SystemRoot", r"C:\Windows")
    env["PATH"] = f"{system}\\System32;{system};{system}\\System32\\WindowsPowerShell\\v1.0"
    env["LOCALAPPDATA"] = str(local_app_data)
    return env


def run_selftest(exe: Path, env: dict, report: Path, label: str) -> bool:
    report.unlink(missing_ok=True)
    start = time.monotonic()
    rc = subprocess.run([str(exe), "--selftest", "--report", str(report)], env=env, timeout=900).returncode
    text = report.read_text(encoding="utf-8") if report.is_file() else "（沒有產生報告）"
    ok = rc == 0 and "SELFTEST PASSED" in text
    print(f"[{'OK' if ok else 'FAIL'}] {label}：自我測試 rc={rc}，{time.monotonic() - start:.0f} 秒")
    if not ok:
        print(text)
    return ok


def gui_starts(exe: Path, env: dict) -> bool:
    proc = subprocess.Popen([str(exe)], env=env)
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
                 f"(Get-Process -Id {proc.pid} -ErrorAction SilentlyContinue).MainWindowTitle"],
                capture_output=True, encoding="utf-8", errors="replace").stdout.strip()
            if WINDOW_TITLE in out:
                print(f"[OK] GUI 啟動：視窗標題「{out}」")
                return True
            if proc.poll() is not None:
                break
            time.sleep(1)
        print(f"[FAIL] GUI 未在 60 秒內顯示主視窗（結束碼 {proc.poll()}）")
        return False
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)


def version_metadata_ok(exe: Path) -> bool:
    """exe 的版本資訊：產品名稱為 FileBridge、產品版本等於 config/paths.py 的 APP_VERSION。"""
    expected = re.search(r'APP_VERSION = "([0-9.]+)"',
                         (ROOT / "src/universal_converter/config/paths.py").read_text(encoding="utf-8")).group(1)
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         f"$v = (Get-Item -LiteralPath '{exe}').VersionInfo; $v.ProductName; $v.ProductVersion"],
        capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.split()
    ok = out == ["FileBridge", expected]
    print(f"[{'OK' if ok else 'FAIL'}] 版本資訊：{' '.join(out) or '（沒有）'}（預期 FileBridge {expected}）")
    return ok


def main() -> int:
    if not (DIST / EXE_NAME).is_file():
        print("找不到建置結果，請先執行 scripts/build_exe.py")
        return 1
    work = Path(tempfile.mkdtemp(prefix="udc_release_"))
    install = work / "安裝 測試" / "FileBridge"
    user_data = work / "使用者資料"
    report = work / "selftest_report.txt"
    print(f"複製發佈資料夾到 {install}…")
    shutil.copytree(DIST, install)
    exe = install / EXE_NAME
    env = clean_env(user_data)
    before = snapshot(install)
    results = []
    user = getpass.getuser()
    try:
        results.append(version_metadata_ok(exe))
        results.append(run_selftest(exe, env, report, "中文與空白路徑、極簡環境、全新使用者資料"))
        # 拒絕規則只讓資料夾繼承（CI）：任何位置都不能新增檔案或子資料夾；
        # 不套用到檔案（套用到檔案會連 exe 都無法執行）。既有檔案被修改則由前後快照比對偵測。
        subprocess.run(["icacls", str(install), "/deny", f"{user}:(CI)(WD,AD,DC)", "/Q"],
                       check=True, capture_output=True)
        try:
            probe = install / "write_probe.tmp"
            try:
                probe.write_text("x")
                print("[FAIL] 無法將程式資料夾設為唯讀，跳過此項")
                probe.unlink()
                results.append(False)
            except PermissionError:
                results.append(run_selftest(exe, env, report, "程式資料夾唯讀（模擬 Program Files）"))
                results.append(gui_starts(exe, env))
        finally:
            subprocess.run(["icacls", str(install), "/remove:d", user, "/Q"], capture_output=True)
        after = snapshot(install)
        changed = sorted(set(after.items()) ^ set(before.items()))
        if changed:
            print(f"[FAIL] 程式資料夾有檔案被新增或修改：{changed[:5]}")
        else:
            print("[OK] 程式資料夾沒有任何檔案被新增或修改")
        results.append(not changed)
        logs = user_data / "FileBridge" / "logs"
        has_log = (logs / "converter.log").is_file()
        print(f"[{'OK' if has_log else 'FAIL'}] 日誌寫在使用者資料夾：{logs}")
        results.append(has_log)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    passed = all(results)
    print("發佈驗證：" + ("全部通過" if passed else "有項目未通過"))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
