"""文件新增區：拖放文件，或點擊選擇文件（可多選）。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFileDialog, QFrame, QGridLayout, QPushButton, QVBoxLayout

from universal_converter.gui.theme import repolish
from universal_converter.gui.widgets.common import label
from universal_converter.models.formats import FORMATS

DROP_TEXT = "將文件拖放到這裡"


def file_dialog_filter() -> str:
    exts = " ".join(f"*{e}" for info in FORMATS.values() for e in info.extensions)
    return f"支援的文件 ({exts});;所有檔案 (*)"


class DropZone(QFrame):
    files_dropped = Signal(list)   # list[Path]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        lay.addStretch(1)
        icon = label("⤓", "dropIcon")
        icon.setFixedSize(72, 72)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(icon, 0, Qt.AlignmentFlag.AlignHCenter)
        self.title = label(DROP_TEXT, "dropTitle")
        lay.addWidget(self.title, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(label("或", "muted"), 0, Qt.AlignmentFlag.AlignHCenter)
        self.browse_btn = QPushButton("瀏覽電腦…")
        self.browse_btn.clicked.connect(self.browse)
        lay.addWidget(self.browse_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        chips = QGridLayout()
        chips.setSpacing(6)
        for i, fmt in enumerate(FORMATS):
            chip = label(fmt.value.upper(), "extChip")
            chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chips.addWidget(chip, i // 7, i % 7)
        lay.addSpacing(6)
        lay.addLayout(chips)
        lay.addStretch(1)
        lay.setAlignment(chips, Qt.AlignmentFlag.AlignHCenter)

    def text(self) -> str:
        return self.title.text()

    def _set_highlight(self, on: bool) -> None:
        self.setProperty("highlight", on)
        repolish(self)

    def setEnabled(self, enabled: bool) -> None:  # noqa: N802（Qt 命名）
        super().setEnabled(enabled)
        self.setAcceptDrops(enabled)

    def browse(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(self, "選擇文件", "", file_dialog_filter())
        if names:
            self.files_dropped.emit([Path(n) for n in names])

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.browse()

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self._set_highlight(True)

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._set_highlight(False)

    def dropEvent(self, event) -> None:  # noqa: N802
        self._set_highlight(False)
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()
