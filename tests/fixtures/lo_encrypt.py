"""以 LibreOffice UNO API 產生加密（密碼保護）的 Office 測試檔。

必須以 LibreOffice 內建的 Python 執行：
    <LibreOffice>/program/python.exe lo_encrypt.py <soffice> <profile_dir> <password> <src> <dst> <filter> [<src> <dst> <filter> ...]
"""
import subprocess
import sys
import time
import uuid
from pathlib import Path

import uno
from com.sun.star.beans import PropertyValue


def prop(name, value):
    p = PropertyValue()
    p.Name, p.Value = name, value
    return p


def main(argv):
    soffice, profile, password, *jobs = argv
    pipe = f"udc_{uuid.uuid4().hex}"
    proc = subprocess.Popen([soffice, f"-env:UserInstallation={Path(profile).as_uri()}", "--headless",
                             "--norestore", "--invisible", f"--accept=pipe,name={pipe};urp;"])
    try:
        local = uno.getComponentContext()
        resolver = local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local)
        ctx = None
        for _ in range(120):
            try:
                ctx = resolver.resolve(f"uno:pipe,name={pipe};urp;StarOffice.ComponentContext")
                break
            except Exception:
                time.sleep(0.5)
        if ctx is None:
            raise SystemExit("無法連線 LibreOffice")
        desktop = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
        for i in range(0, len(jobs), 3):
            src, dst, flt = jobs[i:i + 3]
            doc = desktop.loadComponentFromURL(Path(src).as_uri(), "_blank", 0, (prop("Hidden", True),))
            doc.storeToURL(Path(dst).as_uri(), (prop("FilterName", flt), prop("Password", password)))
            doc.close(True)
        try:
            desktop.terminate()
        except Exception:
            pass  # terminate 會中斷橋接連線，屬正常現象
    finally:
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)


if __name__ == "__main__":
    main(sys.argv[1:])
