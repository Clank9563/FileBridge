import os

# GUI 測試不在螢幕上開啟視窗；必須在建立 QApplication 之前設定
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
