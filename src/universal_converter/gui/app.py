"""GUI 啟動：建立轉換能力白名單、ConversionManager 與主視窗。"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from universal_converter.config.paths import app_data_dir
from universal_converter.converters import build_registry
from universal_converter.core.conversion_manager import ConversionManager
from universal_converter.core.diagnostics import DiagnosticStore
from universal_converter.core.task_history import TaskHistory
from universal_converter.core.temp_manager import TempManager
from universal_converter.models.errors import ConverterError
from universal_converter.utils.environment import EnvironmentReport, collect_environment
from universal_converter.utils.exception_handler import install as install_exception_handler
from universal_converter.validators.input_validator import InputValidator

log = logging.getLogger(__name__)


def create_manager(report: EnvironmentReport, log_file: Path | None, temp_root: Path | None = None,
                   data_root: Path | None = None) -> ConversionManager:
    """data_root：轉換紀錄與診斷隔離區的位置，預設為使用者資料目錄。"""
    lo = None
    if report.libreoffice is not None and report.libreoffice.available:
        from universal_converter.converters.office_converter import shared_engine
        try:
            lo = shared_engine()   # DOC / PPT 的輸入驗證需要 LibreOffice
        except ConverterError:
            log.warning("LibreOffice 無法啟用", exc_info=True)
    temp = TempManager(temp_root or app_data_dir() / "temp")
    temp.purge_stale()
    data = data_root or app_data_dir()
    diagnostics = DiagnosticStore(data / "diagnostics")
    diagnostics.purge_stale()
    return ConversionManager(build_registry(report), InputValidator(libreoffice=lo), temp, log_file,
                             history=TaskHistory(data / "logs" / "history.jsonl"), diagnostics=diagnostics)


def run_gui(log_file: Path | None) -> int:
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QMessageBox

    from universal_converter.config.paths import APP_NAME, resource_dir

    from universal_converter.gui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(QIcon(str(resource_dir() / "app.ico")))   # 視窗與工作列圖示
    from universal_converter.gui.theme import apply_app_theme
    apply_app_theme(app)   # 固定淺色主題
    report = collect_environment()
    if not report.core_ok:
        QMessageBox.critical(None, "無法啟動", "程式元件不完整，缺少：" + "、".join(report.missing_packages)
                             + "\n請重新安裝本程式。")
        return 1
    window = MainWindow(create_manager(report, log_file))
    install_exception_handler(lambda text: QMessageBox.critical(window, "發生錯誤", text), log_file)
    window.show()
    return app.exec()
