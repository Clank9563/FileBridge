"""轉換結果卡片：狀態圖示、來源 → 輸出、狀態與耗時、注意事項或失敗原因與建議、操作按鈕。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QVBoxLayout

from universal_converter.gui.theme import repolish, set_tone
from universal_converter.gui.widgets.common import label

ICONS = {"ok": "✓", "err": "!", "mut": "…"}


class ResultCard(QFrame):
    def __init__(self, source_name: str, source_tip: str, parent=None):
        super().__init__(parent)
        self.setObjectName("resultCard")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(14)
        self.icon = label("…", "resultIcon")
        self.icon.setFixedSize(30, 30)
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(3)
        head = QHBoxLayout()
        head.setSpacing(8)
        self.title_label = label(source_name, "resultTitle")
        self.title_label.setToolTip(source_tip)
        head.addWidget(self.title_label)
        self.status_label = label("")
        head.addWidget(self.status_label)
        head.addStretch(1)
        text.addLayout(head)
        self.meta_label = label("", "resultMeta", wrap=True)
        text.addWidget(self.meta_label)
        self.detail_label = label("", "resultDetail", wrap=True)
        self.detail_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.detail_label.hide()
        text.addWidget(self.detail_label)
        lay.addLayout(text, 1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(6)
        lay.addLayout(self.actions)
        self.buttons: list[QPushButton] = []
        self.set_state("等待中", "mut", "")

    def set_state(self, status: str, tone: str, meta: str) -> None:
        self.status_label.setText(status)
        set_tone(self.status_label, tone)
        self.icon.setText(ICONS.get(tone, "…"))
        for w in (self, self.icon):
            w.setProperty("tone", tone)
            repolish(w)
        self.meta_label.setText(meta)

    def set_detail(self, text: str) -> None:
        self.detail_label.setText(text)
        self.detail_label.setVisible(bool(text))

    def add_button(self, text: str, primary: bool, slot) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("smallPrimary" if primary else "small")
        b.clicked.connect(slot)
        self.actions.addWidget(b, 0, Qt.AlignmentFlag.AlignTop)
        self.buttons.append(b)
        return b
