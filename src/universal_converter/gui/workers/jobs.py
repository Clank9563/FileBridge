"""背景工作：輸入驗證與轉換都不在 GUI 執行緒執行，避免介面凍結。"""
from __future__ import annotations

import logging
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThread, Signal

from universal_converter.core.conversion_manager import ConversionManager, ConversionTask, TaskResult

log = logging.getLogger(__name__)


class _ValidationSignals(QObject):
    done = Signal(int, object)   # (項目編號, InputValidationResult)


class ValidationJob(QRunnable):
    def __init__(self, manager: ConversionManager, key: int, path: Path):
        super().__init__()
        self.manager, self.key, self.path = manager, key, path
        self.signals = _ValidationSignals()

    def run(self) -> None:
        # InputValidator 內部已將所有解析例外轉為 INVALID 結果
        self.signals.done.emit(self.key, self.manager.validate(self.path))


class ConversionWorker(QThread):
    """依序執行一批任務；單一任務失敗不影響其他任務。取消會中止目前任務（數秒內），其餘任務不執行。"""
    task_started = Signal(int)            # 任務索引
    task_finished = Signal(int, object)   # (任務索引, TaskResult)

    def __init__(self, manager: ConversionManager, tasks: list[ConversionTask], parent=None):
        super().__init__(parent)
        self.manager, self.tasks = manager, tasks
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def cancel_requested(self) -> bool:
        return self._cancel.is_set()

    def run(self) -> None:
        for i, task in enumerate(self.tasks):
            self.task_started.emit(i)
            result: TaskResult = self.manager.run(task, cancelled=self._cancel.is_set)
            self.task_finished.emit(i, result)
