"""第 1 步：新增文件。左邊拖放區，右邊已加入的文件與檢查結果。"""
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from universal_converter.gui.widgets.common import ScrollList, card, label
from universal_converter.gui.widgets.drop_zone import DropZone


class AddPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        lay.addWidget(label("選擇要轉換的文件", "h1"))
        lay.addWidget(label("可以一次加入多個文件；加入後會自動檢查內容是否完整。", "lead"))

        body = QHBoxLayout()
        body.setSpacing(16)
        self.drop_zone = DropZone()
        self.drop_zone.setFixedWidth(420)
        body.addWidget(self.drop_zone)

        box = card()
        box_lay = QVBoxLayout(box)
        box_lay.setContentsMargins(20, 16, 20, 16)
        box_lay.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(label("已加入的文件", "cardTitle"))
        head.addStretch(1)
        self.count_label = label("", "muted")
        head.addWidget(self.count_label)
        self.clear_btn = QPushButton("清除文件清單")
        self.clear_btn.setObjectName("link")
        head.addWidget(self.clear_btn)
        box_lay.addLayout(head)
        self.file_list = ScrollList()
        box_lay.addWidget(self.file_list, 1)
        self.info_label = label("", "info", wrap=True)
        box_lay.addWidget(self.info_label)
        body.addWidget(box, 1)
        lay.addLayout(body, 1)

        foot = QHBoxLayout()
        self.foot_label = label("", "muted")
        foot.addWidget(self.foot_label)
        foot.addStretch(1)
        self.next_btn = QPushButton("下一步：選擇格式 →")
        self.next_btn.setObjectName("primary")
        foot.addWidget(self.next_btn)
        lay.addLayout(foot)
