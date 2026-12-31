"""FileBridge 進入點。

  （無參數）            開啟圖形介面
  --check               在命令列印出環境檢查報告
  --selftest [--report 檔案]
                        執行自我測試；exe 為視窗程式沒有主控台，可用 --report 把結果寫入檔案
"""
import contextlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from universal_converter.config.paths import log_dir  # noqa: E402
from universal_converter.utils.logging_setup import setup_logging  # noqa: E402


def _arg_value(name: str) -> str | None:
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return None


def main() -> int:
    # 打包後輸出被重新導向時會使用系統 ANSI 編碼（cp950），統一改為 UTF-8；視窗模式下 stdout 為 None
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.reconfigure(encoding="utf-8")
    if "--selftest" in sys.argv:
        from universal_converter.utils.selftest import run_selftest
        report = _arg_value("--report")
        if report is None:
            return run_selftest()
        with open(report, "w", encoding="utf-8") as f, contextlib.redirect_stdout(f):
            return run_selftest()
    log_file = setup_logging(log_dir())
    if "--check" in sys.argv:
        from universal_converter.converters import build_registry
        from universal_converter.utils.environment import collect_environment, format_report
        report = collect_environment()
        print(format_report(report))
        summary = build_registry(report).summary()
        print("轉換能力：" + "，".join(f"{k.value} {v}" for k, v in summary.items()))
        print(f"日誌位置：{log_file}")
        return 0 if report.core_ok else 1
    from universal_converter.gui.app import run_gui
    return run_gui(log_file)


if __name__ == "__main__":
    raise SystemExit(main())
