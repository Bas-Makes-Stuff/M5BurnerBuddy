"""Colors, stylesheet and icon helpers."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QIcon, QLinearGradient, QPainter,
                           QPainterPath, QPixmap)

BG = "#0E1014"
SURFACE = "#14171D"
SURFACE_2 = "#1A1E26"
CARD = "#1A1E26"
CARD_HOVER = "#20252F"
BORDER = "#262B35"
BORDER_STRONG = "#323846"
TEXT = "#E7EAF0"
TEXT_MUTED = "#8B93A3"
TEXT_FAINT = "#5D6575"
ACCENT = "#4F8CFF"
ACCENT_HOVER = "#6A9EFF"
ACCENT_PRESSED = "#3D76E0"
SUCCESS = "#2FBF71"
WARNING = "#F5A524"
DANGER = "#E5484D"

UI_FONT = "Segoe UI Variable Text"


def icon_font_family() -> str:
    fams = set(QFontDatabase.families())
    for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets"):
        if f in fams:
            return f
    return "Segoe UI Symbol"


def ui_font_family() -> str:
    fams = set(QFontDatabase.families())
    for f in ("Segoe UI Variable Text", "Segoe UI", "Arial"):
        if f in fams:
            return f
    return "Sans Serif"


# Segoe Fluent / MDL2 glyph code points
class G:
    LIBRARY = ""
    FLASH = ""
    DEVICES = ""
    TOOLS = ""
    REFRESH = ""
    SEARCH = ""
    DOWNLOAD = ""
    FOLDER = ""
    DELETE = ""
    ADD = ""
    INFO = ""
    CLOSE = ""
    CHECK = ""
    WARNING = ""
    USB = ""
    CONSOLE = ""
    CHIP = ""
    SAVE = ""
    ERASE = ""
    OPEN = ""
    STAR = ""
    CHEVRON_UP = ""
    CHEVRON_DOWN = ""
    COPY = ""
    LINK = ""
    FILE = ""


G.SEND = ""
G.MONITOR = ""
G.UPDATE = ""


@lru_cache(maxsize=256)
def glyph_pixmap(glyph: str, color: str = TEXT, size: int = 16, dpr: float = 2.0) -> QPixmap:
    px = QPixmap(int(size * dpr), int(size * dpr))
    px.setDevicePixelRatio(dpr)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    f = QFont(icon_font_family())
    f.setPixelSize(int(size * 0.92))
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, glyph)
    p.end()
    return px


def glyph_icon(glyph: str, color: str = TEXT, size: int = 16, disabled: str = TEXT_FAINT) -> QIcon:
    icon = QIcon()
    icon.addPixmap(glyph_pixmap(glyph, color, size), QIcon.Normal)
    icon.addPixmap(glyph_pixmap(glyph, disabled, size), QIcon.Disabled)
    return icon


def app_icon_pixmap(size: int = 256) -> QPixmap:
    """The M5BurnerBuddy mark: a microchip with a lightning bolt on a blue tile."""
    px = QPixmap(size, size)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    s = size / 256.0

    # tile
    tile = QRectF(8 * s, 8 * s, 240 * s, 240 * s)
    bg = QPainterPath()
    bg.addRoundedRect(tile, 58 * s, 58 * s)
    g = QLinearGradient(tile.topLeft(), tile.bottomRight())
    g.setColorAt(0, QColor("#3D86FF"))
    g.setColorAt(1, QColor("#1747D6"))
    p.fillPath(bg, g)
    # soft top highlight
    hl = QLinearGradient(QPointF(0, tile.top()), QPointF(0, tile.center().y()))
    hl.setColorAt(0, QColor(255, 255, 255, 46))
    hl.setColorAt(1, QColor(255, 255, 255, 0))
    p.fillPath(bg, hl)

    # chip pins
    white = QColor("#FFFFFF")
    body = QRectF(70 * s, 70 * s, 116 * s, 116 * s)
    pin_len, pin_w = 22 * s, 14 * s
    for i in range(3):
        c = (98 + i * 30) * s
        for r in (QRectF(c - pin_w / 2, body.top() - pin_len, pin_w, pin_len + 4 * s),
                  QRectF(c - pin_w / 2, body.bottom() - 4 * s, pin_w, pin_len + 4 * s),
                  QRectF(body.left() - pin_len, c - pin_w / 2, pin_len + 4 * s, pin_w),
                  QRectF(body.right() - 4 * s, c - pin_w / 2, pin_len + 4 * s, pin_w)):
            pin = QPainterPath()
            pin.addRoundedRect(r, 5 * s, 5 * s)
            p.fillPath(pin, white)

    # chip body
    chip = QPainterPath()
    chip.addRoundedRect(body, 24 * s, 24 * s)
    p.fillPath(chip, white)

    # bolt
    pts = [(138, 88), (104, 134), (126, 134), (116, 170), (154, 120), (131, 120), (141, 88)]
    bolt = QPainterPath()
    bolt.moveTo(pts[0][0] * s, pts[0][1] * s)
    for x, y in pts[1:]:
        bolt.lineTo(x * s, y * s)
    bolt.closeSubpath()
    bg2 = QLinearGradient(QPointF(0, 88 * s), QPointF(0, 170 * s))
    bg2.setColorAt(0, QColor("#FFC23D"))
    bg2.setColorAt(1, QColor("#FF8A1F"))
    p.fillPath(bolt, bg2)
    p.end()
    return px


def app_icon() -> QIcon:
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(app_icon_pixmap(sz))
    return icon


def stylesheet(check_png: str = "", combo_arrow_png: str = "") -> str:
    check_png = check_png.replace("\\", "/")
    combo_arrow_png = combo_arrow_png.replace("\\", "/")
    return f"""
* {{
    font-family: "{ui_font_family()}";
    font-size: 10pt;
    color: {TEXT};
    outline: none;
}}
QMainWindow, #Root {{ background: {BG}; }}
QToolTip {{
    background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER_STRONG};
    padding: 6px 8px; border-radius: 6px;
}}
#NavRail {{ background: {SURFACE}; border-right: 1px solid {BORDER}; }}
#BrandTitle {{ font-size: 13pt; font-weight: 600; }}
#BrandSub {{ color: {TEXT_MUTED}; font-size: 8.5pt; }}
#NavButton {{
    text-align: left; padding: 9px 14px; border: none; border-radius: 8px;
    background: transparent; color: {TEXT_MUTED}; font-size: 10pt;
}}
#NavButton:hover {{ background: {SURFACE_2}; color: {TEXT}; }}
#NavButton:checked {{ color: {TEXT}; background: {SURFACE_2}; font-weight: 600; }}
#NavIndicator {{ background: {ACCENT}; border-radius: 2px; }}
#NavFooter {{ color: {TEXT_FAINT}; font-size: 8.5pt; }}

#PageTitle {{ font-size: 18pt; font-weight: 600; }}
#PageSubtitle {{ color: {TEXT_MUTED}; }}
#SectionTitle {{ font-size: 11pt; font-weight: 600; }}
#Muted {{ color: {TEXT_MUTED}; }}
#Faint {{ color: {TEXT_FAINT}; font-size: 9pt; }}

QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextBrowser {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 7px 10px; selection-background-color: {ACCENT};
}}
QLineEdit:hover, QComboBox:hover {{ border-color: {BORDER_STRONG}; }}
QLineEdit:focus, QComboBox:focus, QComboBox:on {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url("{combo_arrow_png}"); width: 10px; height: 10px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE_2}; border: 1px solid {BORDER_STRONG}; border-radius: 8px;
    padding: 4px; selection-background-color: {ACCENT};
}}
QComboBox:disabled, QLineEdit:disabled {{ color: {TEXT_FAINT}; }}

QPushButton {{
    background: {SURFACE_2}; border: 1px solid {BORDER_STRONG}; border-radius: 8px;
    padding: 7px 14px; font-weight: 500;
}}
QPushButton:hover {{ background: {CARD_HOVER}; border-color: #3B4253; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: {TEXT_FAINT}; background: {SURFACE}; border-color: {BORDER}; }}
QPushButton#Primary {{ background: {ACCENT}; border: 1px solid {ACCENT}; color: white; font-weight: 600; }}
QPushButton#Primary:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#Primary:pressed {{ background: {ACCENT_PRESSED}; }}
QPushButton#Primary:disabled {{ background: #26324A; border-color: #26324A; color: #7D8AA5; }}
QPushButton#Danger {{ background: transparent; border: 1px solid #5A2A2D; color: #FF8A8E; }}
QPushButton#Danger:hover {{ background: #2A1618; border-color: {DANGER}; }}
QPushButton#Ghost, QToolButton#Ghost {{ background: transparent; border: 1px solid transparent; }}
QPushButton#Ghost:hover, QToolButton#Ghost:hover {{ background: {SURFACE_2}; border-color: {BORDER}; }}
QToolButton {{ background: transparent; border: none; border-radius: 6px; padding: 4px; }}
QToolButton:hover {{ background: {SURFACE_2}; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{
    width: 16px; height: 16px; border-radius: 4px; border: 1px solid {BORDER_STRONG};
    background: {SURFACE_2};
}}
QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url("{check_png}"); }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #2C323D; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #3A4150; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #2C323D; border-radius: 3px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QListView#CategoryList {{
    background: transparent; border: none; padding: 0;
}}
QListView#CategoryList::item {{
    padding: 7px 10px; border-radius: 7px; color: {TEXT_MUTED}; margin: 1px 0;
}}
QListView#CategoryList::item:hover {{ background: {SURFACE_2}; color: {TEXT}; }}
QListView#CategoryList::item:selected {{ background: #1E2A42; color: {TEXT}; }}
QListView#Grid {{ background: transparent; border: none; }}

QTableWidget {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px;
    gridline-color: transparent; alternate-background-color: {SURFACE_2};
}}
QTableWidget::item {{ padding: 6px; }}
QTableWidget::item:selected {{ background: #1E2A42; }}
QHeaderView::section {{
    background: {SURFACE}; color: {TEXT_MUTED}; border: none;
    border-bottom: 1px solid {BORDER}; padding: 8px 6px; font-weight: 600;
}}

#Card {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 12px; }}
#Drawer {{ background: {SURFACE}; border-left: 1px solid {BORDER_STRONG}; }}
#StatusBar {{ background: {SURFACE}; border-top: 1px solid {BORDER}; }}
#Console {{
    background: #0B0D11; border: none; border-top: 1px solid {BORDER};
    font-family: "Cascadia Mono", "Consolas"; font-size: 9pt; color: #B7C0D0;
    border-radius: 0; padding: 8px 12px;
}}
#Badge {{
    background: #1E2A42; color: #9DBBFF; border-radius: 6px; padding: 2px 8px;
    font-size: 8.5pt; font-weight: 600;
}}
#BadgeGreen {{
    background: #15301F; color: #6FDB9C; border-radius: 6px; padding: 2px 8px;
    font-size: 8.5pt; font-weight: 600;
}}
#BadgeWarn {{
    background: #33260F; color: #F7C068; border-radius: 6px; padding: 2px 8px;
    font-size: 8.5pt; font-weight: 600;
}}
#StageLabel {{ color: {TEXT_MUTED}; font-size: 9pt; }}

QProgressBar {{
    background: {SURFACE_2}; border: none; border-radius: 3px; height: 6px;
    text-align: center; color: transparent;
}}
QProgressBar::chunk {{
    border-radius: 3px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 #8A6BFF);
}}
QProgressBar[state="ok"]::chunk {{ background: {SUCCESS}; }}
QProgressBar[state="error"]::chunk {{ background: {DANGER}; }}

QDialog {{ background: {SURFACE}; }}
QMessageBox {{ background: {SURFACE}; }}
QMenu {{ background: {SURFACE_2}; border: 1px solid {BORDER_STRONG}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 5px; }}
QMenu::item:selected {{ background: {ACCENT}; }}
QSplitter::handle {{ background: {BORDER}; }}
"""
