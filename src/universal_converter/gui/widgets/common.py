"""共用的小元件：卡片、文字標籤、格式徽章、可捲動清單。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QScrollArea, QVBoxLayout, QWidget

from universal_converter.gui.theme import FORMAT_COLORS, UNKNOWN_COLOR
from universal_converter.models.enums import DocFormat


def label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def discard(widget: QWidget) -> None:
    """立即從畫面移除並稍後刪除（只用 deleteLater 會在事件迴圈處理前短暫重疊顯示）。"""
    widget.hide()
    widget.setParent(None)
    widget.deleteLater()


def card(name: str = "card") -> QFrame:
    f = QFrame()
    f.setObjectName(name)
    return f


def badge(fmt: DocFormat | None, text: str, size: tuple[int, int], name: str = "badge") -> QLabel:
    """以格式顏色填滿的小方塊，內含格式縮寫。"""
    b = QLabel(text)
    b.setObjectName(name)
    b.setAlignment(Qt.AlignmentFlag.AlignCenter)
    b.setFixedSize(*size)
    color = FORMAT_COLORS.get(fmt, UNKNOWN_COLOR) if fmt is not None else UNKNOWN_COLOR
    b.setStyleSheet(f"background: {color};")
    return b


class ScrollList(QScrollArea):
    """透明背景的垂直清單；body_layout 放項目，最後保留一個伸展空間。"""

    def __init__(self, spacing: int = 4, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("scrollBody")
        self.body_layout = QVBoxLayout(body)
        self.body_layout.setContentsMargins(0, 0, 4, 0)
        self.body_layout.setSpacing(spacing)
        self.body_layout.addStretch(1)
        self.setWidget(body)
        self.viewport().setAutoFillBackground(False)

    def clear(self) -> None:
        while self.body_layout.count() > 1:
            w = self.body_layout.takeAt(0).widget()
            if w is not None:
                discard(w)

    def add(self, widget: QWidget) -> None:
        self.body_layout.insertWidget(self.body_layout.count() - 1, widget)
