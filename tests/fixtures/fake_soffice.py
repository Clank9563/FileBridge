"""假的 soffice：模擬 LibreOffice 異常行為，用於資安測試「外部程序異常」。

用法：fake_soffice.py <模式> <soffice 參數...>
模式：crash（無輸出、非零結束碼）、empty（0 位元組輸出）、garbage（非目標格式的輸出）、
      hang（卡住不結束）、spawn_hang（再啟動一個卡住的子程序後自己也卡住，模擬 soffice.exe → soffice.bin）。
"""
import subprocess
import sys
import time
from pathlib import Path


def main() -> int:
    mode, args = sys.argv[1], sys.argv[2:]
    out_dir = Path(args[args.index("--outdir") + 1])
    ext = args[args.index("--convert-to") + 1].split(":")[0]
    out = out_dir / f"{Path(args[-1]).stem}.{ext}"
    if mode == "crash":
        sys.stderr.write("Fatal exception: Signal 11\n")
        return 3
    if mode == "empty":
        out.write_bytes(b"")
        return 0
    if mode == "garbage":
        out.write_bytes(b"this is not a real document " * 10)
        return 0
    if mode == "spawn_hang":
        subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
    time.sleep(600)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
