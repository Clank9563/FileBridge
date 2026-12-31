"""頂部步驟列：新增文件 → 選擇格式 → 轉換與結果。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QWidget

from universal_converter.gui.theme import repolish
from universal_converter.gui.widgets.common import label

STEP_NAMES = ["新增文件", "選擇格式", "轉換與結果"]


class StepBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self._dots, self._names, self._lines = [], [], []
        for i, name in enumerate(STEP_NAMES):
            if i:
                line = QFrame()
                line.setObjectName("stepLine")
                line.setFixedSize(64, 2)
                self._lines.append(line)
                lay.addWidget(line, 0, Qt.AlignmentFlag.AlignVCenter)
            dot = label(str(i + 1), "stepDot")
            dot.setFixedSize(28, 28)
            dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._dots.append(dot)
            self._names.append(label(name, "stepName"))
            lay.addWidget(dot)
            lay.addWidget(self._names[-1])
        self.current = -1
        self.set_current(0)

    def set_current(self, step: int) -> None:
        self.current = step
        for i, (dot, name) in enumerate(zip(self._dots, self._names)):
            state = "done" if i < step else "cur" if i == step else ""
            dot.setText("✓" if i < step else str(i + 1))
            for w in (dot, name):
                w.setProperty("state", state)
                repolish(w)
        for i, line in enumerate(self._lines):
            line.setProperty("state", "done" if i < step else "")
            repolish(line)
