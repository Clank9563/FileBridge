"""確認 PySide6 與 pytest-qt 可在此環境建立視窗（Phase 1 環境驗證用）。"""
from PySide6.QtWidgets import QLabel


def test_qt_widget_can_be_created(qtbot):
    label = QLabel("環境檢查")
    qtbot.addWidget(label)
    label.show()
    assert label.isVisible()
    assert label.text() == "環境檢查"
