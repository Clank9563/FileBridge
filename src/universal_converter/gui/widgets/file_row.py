"""文件清單的一列：格式徽章、檔名、說明、檢查狀態、移除按鈕。"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QVBoxLayout

from universal_converter.gui.theme import repolish, set_tone
from universal_converter.gui.widgets.common import badge, label
from universal_converter.models.enums import DocFormat


class FileRow(QFrame):
    remove_clicked = Signal()

    def __init__(self, fmt: DocFormat | None, short: str, name: str, tooltip: str, parent=None):
        super().__init__(parent)
        self.setObjectName("fileRow")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 6, 8)
        lay.setSpacing(12)
        lay.addWidget(badge(fmt, short[:4], (36, 36)))
        text = QVBoxLayout()
        text.setSpacing(2)
        self.name_label = label(name, "fileName")
        self.name_label.setToolTip(tooltip)
        self.detail_label = label("", "fileDetail")
        text.addWidget(self.name_label)
        text.addWidget(self.detail_label)
        lay.addLayout(text, 1)
        self.status_label = label("")
        lay.addWidget(self.status_label)
        self.remove_btn = QPushButton("×")
        self.remove_btn.setObjectName("remove")
        self.remove_btn.setToolTip("移除")
        self.remove_btn.clicked.connect(self.remove_clicked)
        lay.addWidget(self.remove_btn)

    def set_state(self, status: str, tone: str, detail: str, tooltip: str) -> None:
        self.status_label.setText(status)
        self.status_label.setToolTip(tooltip)
        set_tone(self.status_label, tone)
        self.detail_label.setText(detail)
        self.detail_label.setToolTip(detail)
        self.setProperty("bad", tone == "err")
        repolish(self)
        repolish(self.detail_label)
