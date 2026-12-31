"""介面主題：漸層背景、半透明白色卡片、圓角；固定淺色，不跟隨 Windows 深色模式（漸層配色在深色下會走樣）。"""
from __future__ import annotations

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QPainter, QPalette, QRadialGradient
from PySide6.QtWidgets import QApplication, QWidget

from universal_converter.models.enums import DocFormat as F

ACCENT_1, ACCENT_2 = "#4f7cff", "#8b5cf6"
GRADIENT = f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {ACCENT_1}, stop:1 {ACCENT_2})"
TEXT, MUTED = "#0f172a", "#64748b"

# 狀態色（文字 + 底色）：成功綠、失敗紅、限制藍紫、其他灰
TONES = {
    "ok": ("#15803d", "#dcfce7"),
    "err": ("#b91c1c", "#fee2e2"),
    "warn": ("#a16207", "#fef9c3"),
    "lim": ("#4338ca", "#e0e7ff"),
    "mut": ("#64748b", "#f1f5f9"),
}

# 格式徽章顏色
FORMAT_COLORS = {
    F.PDF: "#dc2626", F.DOCX: "#2563eb", F.DOC: "#2563eb", F.XLSX: "#16a34a", F.CSV: "#0d9488",
    F.PPTX: "#ea580c", F.PPT: "#ea580c", F.HTML: "#f97316", F.MD: "#334155", F.TXT: "#475569",
    F.PNG: "#7c3aed", F.JPG: "#7c3aed", F.WEBP: "#7c3aed",
}
UNKNOWN_COLOR = "#94a3b8"


def _tone_rules() -> str:
    return "\n".join(
        f'QLabel[tone="{k}"] {{ color: {fg}; background: {bg}; border-radius: 10px; padding: 2px 10px; }}'
        for k, (fg, bg) in TONES.items())


STYLE = f"""
* {{ font-family: "Microsoft JhengHei UI", "Segoe UI"; font-size: 10pt; color: {TEXT}; }}
QToolTip {{ background: #ffffff; color: {TEXT}; border: 1px solid #cbd5e1; padding: 6px; }}
QStatusBar {{ background: transparent; color: {MUTED}; }}
QScrollArea, QScrollArea > QWidget > QWidget#scrollBody {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px 0; }}
QScrollBar::handle:vertical {{ background: #cbd5e1; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}

QFrame#card {{ background: rgba(255,255,255,190); border: 1px solid rgba(255,255,255,245); border-radius: 18px; }}
QLabel#h1 {{ font-size: 18pt; font-weight: 700; }}
QLabel#lead, QLabel#muted {{ color: {MUTED}; }}
QLabel#cardTitle {{ font-size: 11pt; font-weight: 600; }}
QLabel#brandName {{ font-size: 12pt; font-weight: 700; }}
QLabel#brandSub {{ color: {MUTED}; font-size: 8.5pt; }}
QLabel#safe {{ background: rgba(255,255,255,160); border: 1px solid rgba(255,255,255,240); border-radius: 14px;
              padding: 5px 12px; color: #475569; font-size: 9pt; }}
QPushButton#pill {{ background: rgba(255,255,255,160); border: 1px solid rgba(255,255,255,240); border-radius: 14px;
                   padding: 5px 12px; color: #475569; font-size: 9pt; }}
QPushButton#pill:hover {{ border-color: #a5b4fc; color: #4338ca; }}
QLabel#batchMessage {{ color: #b91c1c; font-weight: 600; }}
QLabel#hint {{ color: #b91c1c; }}
QLabel#hint[ready="true"] {{ color: #15803d; }}
QLabel#info {{ background: #f5f7ff; border-radius: 12px; padding: 10px 14px; color: #334155; }}
{_tone_rules()}

QPushButton {{ background: rgba(255,255,255,220); border: 1px solid #e2e8f0; border-radius: 11px;
              padding: 9px 18px; color: #334155; }}
QPushButton:hover {{ border-color: #a5b4fc; }}
QPushButton:disabled {{ color: #94a3b8; background: rgba(255,255,255,120); }}
QPushButton#primary {{ background: {GRADIENT}; color: white; border: none; font-weight: 600;
                      font-size: 11pt; padding: 11px 28px; }}
QPushButton#primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #3f6df5, stop:1 #7c4dee); }}
QPushButton#primary:disabled {{ background: #cbd5e1; color: white; }}
QPushButton#link {{ background: transparent; border: none; color: #4f46e5; padding: 2px 4px; }}
QPushButton#link:disabled {{ color: #94a3b8; }}
QPushButton#remove {{ background: transparent; border: none; color: #94a3b8; font-size: 13pt; padding: 0 6px; }}
QPushButton#remove:hover {{ color: #b91c1c; }}
QPushButton#small {{ padding: 6px 12px; border-radius: 9px; font-size: 9pt; }}
QPushButton#smallPrimary {{ padding: 6px 12px; border-radius: 9px; font-size: 9pt; background: #eef2ff;
                           border: 1px solid #c7d2fe; color: #4338ca; }}

QRadioButton#seg {{ background: transparent; border-radius: 8px; padding: 6px 12px; color: #475569; }}
QRadioButton#seg:checked {{ background: white; color: {TEXT}; }}
QRadioButton#seg {{ spacing: 0; }}
QRadioButton#seg::indicator {{ width: 0px; height: 0px; border: none; image: none; }}
QFrame#segBox {{ background: #eef2f7; border-radius: 10px; }}
QLineEdit, QComboBox {{ background: white; border: 1px solid #e2e8f0; border-radius: 9px; padding: 6px 10px; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: white; selection-background-color: #e0e7ff; selection-color: {TEXT}; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid #cbd5e1; border-radius: 4px; background: white; }}
QCheckBox::indicator:checked {{ background: {ACCENT_1}; border-color: {ACCENT_1}; }}

QProgressBar {{ background: #e2e8f0; border: none; border-radius: 5px; max-height: 10px; color: transparent; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT_1}, stop:1 {ACCENT_2});
                      border-radius: 5px; }}

/* 拖放區 */
QFrame#dropZone {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(238,243,255,230), stop:1 rgba(244,239,255,230));
                  border: 2px dashed #a5b4fc; border-radius: 18px; }}
QFrame#dropZone[highlight="true"] {{ border-color: {ACCENT_1}; background: rgba(224,231,255,240); }}
QFrame#dropZone:disabled {{ border-color: #cbd5e1; }}
QLabel#dropIcon {{ background: {GRADIENT}; color: white; border-radius: 20px; font-size: 26pt; }}
QLabel#dropTitle {{ font-size: 13pt; font-weight: 700; }}
QLabel#extChip {{ background: rgba(255,255,255,200); border-radius: 6px; padding: 1px 7px; color: {MUTED}; font-size: 8.5pt; }}

/* 步驟列 */
QLabel#stepDot {{ background: rgba(255,255,255,180); border: 1px solid #e2e8f0; border-radius: 14px; color: #94a3b8; }}
QLabel#stepDot[state="done"] {{ background: #22c55e; border-color: #22c55e; color: white; }}
QLabel#stepDot[state="cur"] {{ background: {GRADIENT}; border: none; color: white; }}
QLabel#stepName {{ color: #94a3b8; font-weight: 500; }}
QLabel#stepName[state="done"] {{ color: #334155; }}
QLabel#stepName[state="cur"] {{ color: {TEXT}; font-weight: 600; }}
QFrame#stepLine {{ background: #d7deea; border: none; }}
QFrame#stepLine[state="done"] {{ background: #22c55e; }}

/* 文件列、文件標籤 */
QFrame#fileRow {{ background: transparent; border-radius: 12px; }}
QFrame#fileRow[bad="true"] {{ background: #fff5f5; }}
QLabel#fileDetail {{ color: {MUTED}; font-size: 9pt; }}
QFrame#fileRow[bad="true"] QLabel#fileDetail {{ color: #b91c1c; }}
QLabel#badge {{ color: white; border-radius: 9px; font-size: 7.5pt; font-weight: 700; }}
QLabel#chip {{ background: rgba(255,255,255,190); border: 1px solid rgba(255,255,255,245); border-radius: 13px;
              padding: 4px 12px; font-size: 9pt; }}

/* 格式卡片 */
QFrame#tile {{ background: rgba(255,255,255,190); border: 1px solid rgba(255,255,255,245); border-radius: 16px; }}
QFrame#tile:hover {{ border: 1px solid #a5b4fc; }}
QFrame#tile[state="sel"] {{ background: {GRADIENT}; border: none; }}
QFrame#tile[state="sel"] QLabel {{ color: white; background: transparent; }}
QFrame#tile[state="sel"] QLabel#tileBadge {{ background: rgba(255,255,255,70); }}
QFrame#tile[state="sel"] QLabel#tilePill {{ background: rgba(255,255,255,60); }}
QFrame#tile[state="dis"] {{ background: rgba(255,255,255,100); }}
QFrame#tile[state="dis"] QLabel {{ color: #94a3b8; }}
QLabel#tileName {{ font-size: 11.5pt; font-weight: 700; }}
QLabel#tileDesc {{ color: {MUTED}; font-size: 9pt; }}
QLabel#tileBadge {{ color: white; border-radius: 8px; font-size: 8pt; font-weight: 700; }}
QLabel#tileCheck {{ background: white; color: #6d5cf6; border-radius: 11px; font-weight: 700; }}

/* 統計、結果卡片 */
QFrame#stat {{ background: rgba(255,255,255,190); border: 1px solid rgba(255,255,255,245); border-radius: 14px; }}
QLabel#statValue {{ font-size: 17pt; font-weight: 700; }}
QLabel#statValue[tone2="ok"] {{ color: #15803d; }}
QLabel#statValue[tone2="err"] {{ color: #b91c1c; }}
QLabel#statName {{ color: {MUTED}; font-size: 8.5pt; }}
QFrame#resultCard {{ background: rgba(255,255,255,200); border: 1px solid rgba(255,255,255,245); border-radius: 14px; }}
QFrame#resultCard[tone="err"] {{ background: #fff7f7; border: 1px solid #fde2e2; }}
QLabel#resultIcon {{ border-radius: 15px; color: white; font-weight: 700; background: #cbd5e1; }}
QLabel#resultIcon[tone="ok"] {{ background: #22c55e; }}
QLabel#resultIcon[tone="err"] {{ background: #ef4444; }}
QLabel#resultTitle {{ font-weight: 600; }}
QLabel#resultMeta {{ color: {MUTED}; font-size: 9pt; }}
QLabel#resultDetail {{ color: #334155; font-size: 9pt; }}
"""


def repolish(widget: QWidget) -> None:
    """動態屬性改變後重新套用樣式。"""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def apply_app_theme(app: QApplication) -> None:
    """固定淺色：Fusion 樣式加淺色調色盤，讓對話框、下拉選單在 Windows 深色模式下也維持淺色。"""
    app.setStyle("Fusion")
    pal = QPalette()
    for role, color in [
        (QPalette.ColorRole.Window, "#f5f7fc"), (QPalette.ColorRole.WindowText, TEXT),
        (QPalette.ColorRole.Base, "#ffffff"), (QPalette.ColorRole.AlternateBase, "#f1f5f9"),
        (QPalette.ColorRole.Text, TEXT), (QPalette.ColorRole.Button, "#ffffff"),
        (QPalette.ColorRole.ButtonText, TEXT), (QPalette.ColorRole.Highlight, ACCENT_1),
        (QPalette.ColorRole.HighlightedText, "#ffffff"), (QPalette.ColorRole.ToolTipBase, "#ffffff"),
        (QPalette.ColorRole.ToolTipText, TEXT), (QPalette.ColorRole.PlaceholderText, "#94a3b8"),
    ]:
        pal.setColor(role, QColor(color))
    app.setPalette(pal)


class Backdrop(QWidget):
    """視窗背景：淺藍底加左上、右下兩團柔和漸層。"""

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#eef2fb"))
        w, h = self.width(), self.height()
        for center, radius, color in [(QPointF(w * 0.08, 0), max(w, h) * 0.6, "#c9d8ff"),
                                      (QPointF(w, h), max(w, h) * 0.6, "#ddd0ff")]:
            g = QRadialGradient(center, radius)
            g.setColorAt(0, QColor(color))
            g.setColorAt(1, QColor(238, 242, 251, 0))
            p.fillRect(self.rect(), g)
        p.end()


def set_tone(label, tone: str) -> None:
    label.setProperty("tone", tone)
    repolish(label)
