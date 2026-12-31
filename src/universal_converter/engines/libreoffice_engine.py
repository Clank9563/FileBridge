"""LibreOffice headless 引擎。

已驗證的行為（見 tests/integration/test_libreoffice_engine.py）：
- 無法載入來源時，soffice 仍回傳 0，只在 stderr 印出訊息 → 必須以輸出檔是否存在判定成功。
- 部分操作可能卡住 → 逾時後以 taskkill /T 結束整個程序樹（soffice.exe 會再啟動 soffice.bin）。
- 多個 soffice 共用同一個使用者設定檔會互相衝突 → 使用設定檔池，每個設定檔同時只給一個程序使用。
- 使用者取消時同樣結束整個程序樹，不必等待轉換完成。
- 安全（Phase 11 實測）：預設設定下，DOCX / PPTX 中「連結」（非內嵌）的圖片在轉換時會被下載，
  file:/// 指向的本機圖片會被嵌入輸出（惡意文件可藉此竊取本機檔案）。每個設定檔在首次使用前寫入
  SECURE_SETTINGS：封鎖文件中不受信任的連結，並完全停用巨集。
"""
from __future__ import annotations

import logging
import os
import queue
import shutil
import subprocess
import tempfile
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from universal_converter.core.cancellation import MSG_CANCELLED, is_cancelled
from universal_converter.models.enums import ErrorCode
from universal_converter.models.errors import ConverterError

log = logging.getLogger(__name__)

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_POLL_SECONDS = 0.25   # 檢查取消的間隔

# 寫入設定檔的 registrymodifications.xcu（LibreOffice 首次啟動時會沿用並合併）
SECURE_SETTINGS = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" \
xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting">\
<prop oor:name="BlockUntrustedRefererLinks" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting">\
<prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting">\
<prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>
</oor:items>
"""


def kill_process_tree(pid: int) -> None:
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True,
                   creationflags=_NO_WINDOW)


class LibreOfficeEngine:
    def __init__(self, soffice: Path, pool_size: int = 2, work_root: Path | None = None):
        self.soffice = Path(soffice)
        self._root = Path(tempfile.mkdtemp(prefix="udc_lo_", dir=work_root))
        self._profiles: queue.Queue[Path] = queue.Queue()
        for i in range(pool_size):
            profile = self._root / f"profile_{i}"
            user = profile / "user"
            user.mkdir(parents=True)
            (user / "registrymodifications.xcu").write_text(SECURE_SETTINGS, encoding="utf-8")
            self._profiles.put(profile)

    @contextmanager
    def _profile(self):
        profile = self._profiles.get()
        try:
            yield profile
        finally:
            self._profiles.put(profile)

    def convert(self, source: Path, convert_to: str, out_ext: str, timeout: float,
                infilter: str | None = None, source_ext: str | None = None) -> Path:
        """將 source 轉換後回傳輸出檔路徑（位於引擎私有工作目錄，呼叫端須自行移走並呼叫 discard）。

        convert_to：soffice --convert-to 參數，例如 "pdf"、"txt:Text"。
        out_ext：預期輸出副檔名（不含點）。
        infilter：指定輸入篩選器，例如 "Text (encoded):UTF8"（不指定時由 LibreOffice 自行判斷）。
        source_ext：來源的實際格式副檔名（例如 ".xlsx"）。副檔名錯誤的檔案（例如內容為 XLSX 的 .csv）
            若沿用原副檔名，LibreOffice 會依副檔名當成文字匯入而失敗（已實測）。
        """
        job, out_dir, err_text = self._run(source, convert_to, timeout, infilter, source_ext)
        out = out_dir / f"input.{out_ext}"
        if not out.is_file() or out.stat().st_size == 0:
            self._no_output(job, err_text)
        return out

    def convert_multi(self, source: Path, convert_to: str, timeout: float,
                      source_ext: str | None = None) -> list[Path]:
        """會產生多個檔案的轉換（例如每個工作表一個 CSV）：回傳輸出目錄中所有檔案（依檔名排序）。

        回傳的檔案同樣位於引擎工作目錄，呼叫端用完須呼叫 discard。
        """
        job, out_dir, err_text = self._run(source, convert_to, timeout, source_ext=source_ext)
        files = sorted(p for p in out_dir.iterdir() if p.is_file())
        if not files:
            self._no_output(job, err_text)
        return files

    def _run(self, source: Path, convert_to: str, timeout: float,
             infilter: str | None = None, source_ext: str | None = None) -> tuple[Path, Path, str]:
        job = self._root / f"job_{uuid.uuid4().hex}"
        in_dir, out_dir = job / "in", job / "out"
        in_dir.mkdir(parents=True)
        out_dir.mkdir()
        # 複製來源：避免在使用者資料夾產生 .~lock 檔，也確保來源檔不被修改；以固定 ASCII 檔名避免路徑問題
        src_copy = in_dir / f"input{(source_ext or source.suffix).lower()}"
        shutil.copyfile(source, src_copy)

        with self._profile() as profile:
            cmd = [str(self.soffice), f"-env:UserInstallation={profile.as_uri()}",
                   "--headless", "--norestore", "--nolockcheck", "--nodefault"]
            if infilter:
                cmd.append(f"--infilter={infilter}")
            cmd += ["--convert-to", convert_to, "--outdir", str(out_dir), str(src_copy)]
            # LibreOffice 內建的 Python 會把用到的模組編譯成 .pyc 寫進程式資料夾（例如英文系統的 cp1252 編碼），
            # 違反「不寫入程式資料夾」；一律不寫快取
            env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
            try:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        creationflags=_NO_WINDOW, env=env)
            except OSError as exc:   # 例如 LibreOffice 在程式啟動後被移除或被防毒軟體隔離
                self.discard(job)
                raise ConverterError(ErrorCode.ENGINE_NOT_AVAILABLE, "無法啟動 LibreOffice，程式元件可能已損壞或被移除。",
                                     repr(exc)) from exc
            deadline = time.monotonic() + timeout
            while True:   # 分段等待，期間檢查逾時與使用者取消
                try:
                    _, stderr = proc.communicate(timeout=_POLL_SECONDS)
                    break
                except subprocess.TimeoutExpired:
                    if is_cancelled():
                        error = ConverterError(ErrorCode.CANCELLED, MSG_CANCELLED)
                    elif time.monotonic() >= deadline:
                        error = ConverterError(ErrorCode.TIMEOUT,
                                               f"LibreOffice 處理超過 {timeout:.0f} 秒未完成，已中止。")
                    else:
                        continue
                    kill_process_tree(proc.pid)
                    proc.communicate()
                    self.discard(job)
                    raise error from None
        err_text = stderr.decode("utf-8", "replace").strip()
        if proc.returncode:
            log.warning("LibreOffice rc=%s stderr=%s", proc.returncode, err_text)
        return job, out_dir, err_text

    def _no_output(self, job: Path, err_text: str):
        log.warning("LibreOffice 無輸出 stderr=%s", err_text)
        self.discard(job)
        if "could not be loaded" in err_text:
            raise ConverterError(ErrorCode.CORRUPTED_FILE, "LibreOffice 無法開啟此檔案（可能已損壞或受密碼保護）。",
                                 err_text)
        raise ConverterError(ErrorCode.CONVERSION_FAILED, "LibreOffice 未產生輸出檔案。", err_text)

    @staticmethod
    def discard(path: Path) -> None:
        """刪除某次 convert 的工作目錄（傳入輸出檔或工作目錄皆可）。"""
        job = path
        while job.parent != job and not job.name.startswith("job_"):
            job = job.parent
        if job.name.startswith("job_"):
            shutil.rmtree(job, ignore_errors=True)

    def close(self) -> None:
        shutil.rmtree(self._root, ignore_errors=True)
