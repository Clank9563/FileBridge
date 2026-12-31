"""第 3 步：轉換與結果。統計、進度、結果卡片。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QProgressBar, QPushButton, QVBoxLayout, QWidget

from universal_converter.gui.widgets.common import ScrollList, card, label


class ResultPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        top = QHBoxLayout()
        title = QVBoxLayout()
        title.setSpacing(4)
        self.title = label("轉換中…", "h1")
        self.lead = label("", "lead")
        title.addWidget(self.title)
        title.addWidget(self.lead)
        top.addLayout(title)
        top.addStretch(1)
        self.stats = {}
        for key, name in [("total", "文件"), ("ok", "成功"), ("failed", "失敗"), ("elapsed", "總耗時")]:
            box = card("stat")
            box.setMinimumWidth(92)
            b = QVBoxLayout(box)
            b.setContentsMargins(16, 8, 16, 8)
            b.setSpacing(0)
            value = label("0", "statValue")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            if key in ("ok", "failed"):
                value.setProperty("tone2", "ok" if key == "ok" else "err")
            b.addWidget(value)
            n = label(name, "statName")
            n.setAlignment(Qt.AlignmentFlag.AlignCenter)
            b.addWidget(n)
            self.stats[key] = value
            top.addWidget(box)
        lay.addLayout(top)

        prog = card()
        p = QHBoxLayout(prog)
        p.setContentsMargins(20, 14, 20, 14)
        p.setSpacing(16)
        p.addWidget(label("進度", "cardTitle"))
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        p.addWidget(self.progress, 1)
        self.progress_text = label("", "muted")
        p.addWidget(self.progress_text)
        lay.addWidget(prog)

        box = card()
        b = QVBoxLayout(box)
        b.setContentsMargins(16, 14, 16, 14)
        b.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(label("轉換結果", "cardTitle"))
        head.addStretch(1)
        self.summary_label = label("", "muted")
        head.addWidget(self.summary_label)
        b.addLayout(head)
        self.result_list = ScrollList(spacing=8)
        b.addWidget(self.result_list, 1)
        lay.addWidget(box, 1)

        foot = QHBoxLayout()
        foot.setSpacing(12)
        self.again_btn = QPushButton("← 換個格式再轉一次")
        foot.addWidget(self.again_btn)
        foot.addStretch(1)
        self.cancel_btn = QPushButton("取消任務")
        foot.addWidget(self.cancel_btn)
        self.new_batch_btn = QPushButton("轉換新的一批文件")
        self.new_batch_btn.setObjectName("primary")
        foot.addWidget(self.new_batch_btn)
        lay.addLayout(foot)
