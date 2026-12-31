"""第 2 步：選擇格式。格式卡片、轉換限制說明、輸出設定。"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLineEdit, QPushButton,
    QRadioButton, QVBoxLayout, QWidget,
)

from universal_converter.core.conversion_manager import NamingMode
from universal_converter.gui.widgets.common import card, label

TILE_COLUMNS = 6


class FormatPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(label("要轉換成什麼格式？", "h1"))
        self.lead = label("", "lead")
        lay.addWidget(self.lead)

        self.chips = QHBoxLayout()
        self.chips.setSpacing(8)
        lay.addLayout(self.chips)
        self.edit_files_btn = QPushButton("編輯文件清單")
        self.edit_files_btn.setObjectName("link")

        self.batch_message = label("", "batchMessage", wrap=True)
        lay.addWidget(self.batch_message)
        self.tile_grid = QGridLayout()
        self.tile_grid.setSpacing(14)
        lay.addLayout(self.tile_grid)

        bottom = QHBoxLayout()
        bottom.setSpacing(16)
        limits = card()
        lim_lay = QVBoxLayout(limits)
        lim_lay.setContentsMargins(22, 18, 22, 18)
        self.detail_title = label("", "cardTitle")
        lim_lay.addWidget(self.detail_title)
        self.format_detail = label("", "", wrap=True)
        lim_lay.addWidget(self.format_detail)
        lim_lay.addStretch(1)
        bottom.addWidget(limits, 13)

        settings = card()
        form = QVBoxLayout(settings)
        form.setContentsMargins(22, 18, 22, 18)
        form.setSpacing(12)
        form.addWidget(label("輸出設定", "cardTitle"))
        self.same_dir_radio = QRadioButton("與來源相同")
        self.custom_dir_radio = QRadioButton("指定資料夾…")
        for r in (self.same_dir_radio, self.custom_dir_radio):
            r.setObjectName("seg")
        self.same_dir_radio.setChecked(True)
        self.dir_group = QButtonGroup(self)
        self.dir_group.addButton(self.same_dir_radio)
        self.dir_group.addButton(self.custom_dir_radio)
        seg = QFrame()
        seg.setObjectName("segBox")
        seg_lay = QHBoxLayout(seg)
        seg_lay.setContentsMargins(3, 3, 3, 3)
        seg_lay.setSpacing(2)
        seg_lay.addWidget(self.same_dir_radio)
        seg_lay.addWidget(self.custom_dir_radio)
        form.addLayout(self._row("輸出位置", seg))
        self.dir_row = QWidget()
        dir_lay = QHBoxLayout(self.dir_row)
        dir_lay.setContentsMargins(0, 0, 0, 0)
        self.out_dir_edit = QLineEdit()
        self.out_dir_edit.setPlaceholderText("請選擇輸出資料夾")
        self.browse_btn = QPushButton("瀏覽…")
        self.browse_btn.setObjectName("small")
        dir_lay.addWidget(self.out_dir_edit, 1)
        dir_lay.addWidget(self.browse_btn)
        form.addWidget(self.dir_row)
        self.naming_combo = QComboBox()
        self.naming_combo.addItem("自動加上編號", NamingMode.NUMBERED)
        self.naming_combo.addItem("加上轉換時間", NamingMode.TIMESTAMP)
        self.naming_combo.setToolTip("輸出檔名與現有檔案重複時的處理方式；不會覆蓋任何檔案。")
        self.naming_combo.setMinimumWidth(200)
        form.addLayout(self._row("同名檔案", self.naming_combo))
        self.open_after_check = QCheckBox("完成後開啟輸出資料夾")
        form.addWidget(self.open_after_check)
        form.addStretch(1)
        bottom.addWidget(settings, 10)
        lay.addLayout(bottom, 1)

        foot = QHBoxLayout()
        foot.setSpacing(12)
        self.back_btn = QPushButton("← 上一步")
        foot.addWidget(self.back_btn)
        self.summary = label("", "muted")
        foot.addWidget(self.summary)
        foot.addStretch(1)
        self.start_hint = label("", "hint")
        foot.addWidget(self.start_hint)
        self.start_btn = QPushButton("開始轉換 →")
        self.start_btn.setObjectName("primary")
        foot.addWidget(self.start_btn)
        lay.addLayout(foot)

    @staticmethod
    def _row(name: str, widget: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(label(name, "lead"))
        row.addStretch(1)
        row.addWidget(widget)
        return row
