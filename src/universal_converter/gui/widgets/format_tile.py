"""輸出格式卡片：可選（可用／有轉換限制）、已選、不可用（直接寫出原因）。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout

from universal_converter.gui.theme import repolish, set_tone
from universal_converter.gui.widgets.common import badge, label
from universal_converter.models.enums import CapabilityStatus
from universal_converter.models.formats import FORMATS

PILL_TEXT = {
    CapabilityStatus.ENABLED: ("可用", "ok"),
    CapabilityStatus.ENABLED_WITH_WARNING: ("有轉換限制", "lim"),
}


def short_reason(reasons) -> str:
    """卡片上的簡短原因：去掉「XLSX → DOCX：」前綴，過長時截斷；完整原因在 tooltip 與說明區。"""
    if not reasons:
        return "不可用"
    text = reasons[0]
    if "→" in text and "：" in text:
        text = text.split("：", 1)[1]
    return text if len(text) <= 24 else text[:23] + "…"


class FormatTile(QFrame):
    clicked = Signal(object)   # BatchOption
    hovered = Signal(object)

    def __init__(self, option, detail: str, parent=None):
        super().__init__(parent)
        self.setObjectName("tile")
        self.option = option
        fmt = option.target
        self.setFixedHeight(136)
        self.setMinimumWidth(150)
        self.setToolTip(detail)
        if self.selectable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 12)
        lay.setSpacing(4)
        top = QHBoxLayout()
        top.addWidget(badge(fmt, fmt.value.upper(), (44, 44), "tileBadge"))
        top.addStretch(1)
        self.check = label("✓", "tileCheck")
        self.check.setFixedSize(22, 22)
        self.check.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.check.hide()
        top.addWidget(self.check, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top)
        lay.addSpacing(4)
        self.name_label = label(fmt.value.upper(), "tileName")
        lay.addWidget(self.name_label)
        if self.selectable:
            desc = FORMATS[fmt].display_name
        else:
            desc = short_reason(option.reasons)
        self.desc_label = label(desc, "tileDesc", wrap=True)
        lay.addWidget(self.desc_label, 1, Qt.AlignmentFlag.AlignTop)
        self.pill = label("", "tilePill")
        if option.status in PILL_TEXT:
            text, tone = PILL_TEXT[option.status]
            self.pill.setText(text)
            set_tone(self.pill, tone)
            lay.addWidget(self.pill, 0, Qt.AlignmentFlag.AlignLeft)
        else:
            self.pill.hide()
        self.set_selected(False)

    @property
    def selectable(self) -> bool:
        return self.option.selectable

    @property
    def selected(self) -> bool:
        return self.property("state") == "sel"

    def set_selected(self, on: bool) -> None:
        on = on and self.selectable
        state = "sel" if on else ("" if self.selectable else "dis")
        if self.property("state") == state:   # 狀態沒變就不重新套用樣式
            return
        self.setProperty("state", state)
        self.check.setVisible(on)
        repolish(self)
        for w in self.findChildren(QFrame) + [self.name_label, self.desc_label, self.pill]:
            repolish(w)

    def click(self) -> None:
        self.clicked.emit(self.option)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self.click()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.hovered.emit(self.option)
        super().enterEvent(event)
