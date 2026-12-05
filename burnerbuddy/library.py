"""Firmware library page: device categories, firmware grid and detail drawer."""
from __future__ import annotations

import hashlib
import time

from PySide6.QtCore import (QAbstractListModel, QEvent, QModelIndex, QObject, QRectF, QSize,
                            QSortFilterProxyModel, Qt, QThreadPool, QTimer, QUrl, Signal)
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QFontMetrics, QImage,
                           QLinearGradient, QPainter, QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem,
                               QPushButton, QScrollArea, QSizePolicy, QStyle,
                               QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget)

from . import catalog, devices, theme
from .catalog import Firmware, FirmwareVersion
from .theme import G
from .widgets import Drawer, Spinner, Task, badge, h_line

FW_ROLE = Qt.UserRole + 1
CARD_W, CARD_H, COVER_H, MARGIN = 236, 246, 132, 6


# ----------------------------------------------------------------------------
# model / filter
# ----------------------------------------------------------------------------
class FirmwareModel(QAbstractListModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.items: list[Firmware] = []
        self._blob: dict[str, str] = {}

    def set_items(self, items: list[Firmware]):
        self.beginResetModel()
        self.items = items
        self._blob = {f.fid: f.search_blob() for f in items}
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.items)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        fw = self.items[index.row()]
        if role == FW_ROLE:
            return fw
        if role == Qt.DisplayRole:
            return fw.name
        if role == Qt.ToolTipRole:
            return fw.description[:300] or fw.name
        return None

    def blob(self, fw: Firmware) -> str:
        return self._blob.get(fw.fid, "")

    def refresh_row(self, fid: str):
        for i, f in enumerate(self.items):
            if f.fid == fid:
                ix = self.index(i)
                self.dataChanged.emit(ix, ix)


class FirmwareFilter(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.category: str | None = None
        self.terms: list[str] = []
        self.official_only = False
        self.mode = "popular"

    def set(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        self.invalidate()
        self.sort(0)

    def filterAcceptsRow(self, row, parent):
        m: FirmwareModel = self.sourceModel()
        fw = m.items[row]
        if self.category and fw.category != self.category:
            return False
        if self.official_only and not fw.is_official:
            return False
        if self.terms:
            blob = m.blob(fw)
            return all(t in blob for t in self.terms)
        return True

    def lessThan(self, left, right):
        m: FirmwareModel = self.sourceModel()
        a, b = m.items[left.row()], m.items[right.row()]
        if self.mode == "name":
            return a.name.casefold() < b.name.casefold()
        if self.mode == "newest":
            return a.updated > b.updated
        return a.downloads > b.downloads


# ----------------------------------------------------------------------------
# cover cache (threaded, with fade-in timestamps)
# ----------------------------------------------------------------------------
def _load_cover_image(cover: str, w: int, h: int) -> QImage | None:
    path = catalog.fetch_cover(cover)
    if not path:
        return None
    img = QImage(str(path))
    if img.isNull():
        return None
    img = img.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    x = max(0, (img.width() - w) // 2)
    y = max(0, (img.height() - h) // 2)
    return img.copy(x, y, w, h)


class CoverCache(QObject):
    loaded = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(6)
        self.pixmaps: dict[str, QPixmap] = {}
        self.loaded_at: dict[str, float] = {}
        self.pending: set[str] = set()
        self.failed: set[str] = set()

    def get(self, cover: str) -> QPixmap | None:
        if not cover or cover in self.failed:
            return None
        px = self.pixmaps.get(cover)
        if px is None and cover not in self.pending:
            self.pending.add(cover)
            t = Task(_load_cover_image, cover, (CARD_W - 2) * 2, COVER_H * 2)
            t.signals.result.connect(lambda img, c=cover: self._done(c, img))
            t.signals.error.connect(lambda _e, c=cover: self._done(c, None))
            t.start(self.pool)
        return px

    def _done(self, cover: str, img):
        self.pending.discard(cover)
        if img is None:
            self.failed.add(cover)
            return
        px = QPixmap.fromImage(img)
        px.setDevicePixelRatio(2.0)
        self.pixmaps[cover] = px
        self.loaded_at[cover] = time.monotonic()
        self.loaded.emit(cover)

    def fade(self, cover: str) -> float:
        t = self.loaded_at.get(cover)
        if t is None:
            return 1.0
        return min(1.0, (time.monotonic() - t) / 0.35)


def placeholder_colors(key: str) -> tuple[QColor, QColor]:
    h = int(hashlib.md5(key.encode()).hexdigest()[:6], 16)
    hue = h % 360
    c1 = QColor.fromHsl(hue, 120, 64)
    c2 = QColor.fromHsl((hue + 40) % 360, 110, 38)
    return c1, c2


# ----------------------------------------------------------------------------
# card delegate with animated hover
# ----------------------------------------------------------------------------
class CardDelegate(QStyledItemDelegate):
    def __init__(self, view: QListView, covers: CoverCache):
        super().__init__(view)
        self.view = view
        self.covers = covers
        self.hovered: str | None = None
        self.hover: dict[str, float] = {}
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._tick)
        view.viewport().installEventFilter(self)
        view.viewport().setMouseTracking(True)
        covers.loaded.connect(lambda _c: self._kick())
        self.f_title = QFont(theme.ui_font_family())
        self.f_title.setPointSizeF(10.5)
        self.f_title.setWeight(QFont.DemiBold)
        self.f_small = QFont(theme.ui_font_family())
        self.f_small.setPointSizeF(8.8)
        self.f_icon = QFont(theme.icon_font_family())
        self.f_icon.setPixelSize(11)

    # hover tracking ----------------------------------------------------------
    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.MouseMove:
            idx = self.view.indexAt(ev.position().toPoint())
            fw = idx.data(FW_ROLE) if idx.isValid() else None
            fid = fw.fid if fw else None
            if fid != self.hovered:
                self.hovered = fid
                self._kick()
        elif t in (QEvent.Leave, QEvent.Hide):
            if self.hovered is not None:
                self.hovered = None
                self._kick()
        return False

    def _kick(self):
        if not self.timer.isActive():
            self.timer.start()

    def _tick(self):
        active = False
        if self.hovered and self.hovered not in self.hover:
            self.hover[self.hovered] = 0.0
        for fid in list(self.hover):
            target = 1.0 if fid == self.hovered else 0.0
            v = self.hover[fid]
            nv = v + (target - v) * 0.28
            if abs(nv - target) < 0.02:
                nv = target
            if nv == 0.0 and target == 0.0:
                del self.hover[fid]
            else:
                self.hover[fid] = nv
            if nv != target:
                active = True
        now = time.monotonic()
        if any(now - t < 0.4 for t in self.covers.loaded_at.values()):
            active = True
        self.view.viewport().update()
        if not active:
            self.timer.stop()

    # painting ----------------------------------------------------------------
    cell_w = CARD_W + MARGIN * 2

    def sizeHint(self, option, index):
        return QSize(self.cell_w, CARD_H + MARGIN * 2)

    def paint(self, p: QPainter, option, index):
        fw: Firmware = index.data(FW_ROLE)
        if fw is None:
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        h = self.hover.get(fw.fid, 0.0)
        selected = bool(option.state & QStyle.State_Selected)
        lift = 3.0 * h
        r = QRectF(option.rect).adjusted(MARGIN, MARGIN - lift, -MARGIN, -MARGIN - lift)

        # shadow
        if h > 0.01:
            for i in range(1, 9):
                sp = QPainterPath()
                sp.addRoundedRect(r.adjusted(-i * 0.6, -i * 0.2 + 2, i * 0.6, i * 0.9 + 2), 12 + i, 12 + i)
                p.fillPath(sp, QColor(0, 0, 0, int(9 * h)))

        card = QPainterPath()
        card.addRoundedRect(r, 12, 12)
        base, hov = QColor(theme.CARD), QColor(theme.CARD_HOVER)
        p.fillPath(card, _mix(base, hov, h))

        # cover
        cover_r = QRectF(r.left(), r.top(), r.width(), COVER_H)
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(r, 12, 12)
        p.setClipPath(clip)
        p.setClipRect(cover_r, Qt.IntersectClip)
        c1, c2 = placeholder_colors(fw.category + fw.name)
        g = QLinearGradient(cover_r.topLeft(), cover_r.bottomRight())
        g.setColorAt(0, c1.darker(170))
        g.setColorAt(1, c2.darker(200))
        p.fillRect(cover_r, g)
        p.setPen(QColor(255, 255, 255, 60))
        f = QFont(self.f_title)
        f.setPointSize(26)
        p.setFont(f)
        p.drawText(cover_r, Qt.AlignCenter, (fw.name[:1] or "?").upper())
        px = self.covers.get(fw.cover)
        if px is not None:
            p.setOpacity(self.covers.fade(fw.cover))
            p.drawPixmap(cover_r, px, crop_to(QRectF(px.rect()), cover_r.width() / cover_r.height()))
            p.setOpacity(1.0)
        # subtle bottom fade into card body
        fade = QLinearGradient(0, cover_r.bottom() - 28, 0, cover_r.bottom())
        fade.setColorAt(0, QColor(0, 0, 0, 0))
        fade.setColorAt(1, QColor(0, 0, 0, 70))
        p.fillRect(cover_r, fade)
        p.restore()

        # text
        x = r.left() + 14
        w = r.width() - 28
        y = cover_r.bottom() + 12
        p.setFont(self.f_title)
        p.setPen(QColor(theme.TEXT))
        fm = QFontMetrics(self.f_title)
        p.drawText(QRectF(x, y, w, fm.height()), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(fw.name, Qt.ElideRight, int(w)))
        y += fm.height() + 3

        p.setFont(self.f_small)
        fs = QFontMetrics(self.f_small)
        author_w = w
        if fw.is_official:
            label = "Official"
            bw = fs.horizontalAdvance(label) + 14
            br = QRectF(x + w - bw, y + 1, bw, fs.height() + 2)
            bp = QPainterPath()
            bp.addRoundedRect(br, 5, 5)
            p.fillPath(bp, QColor("#1E2A42"))
            p.setPen(QColor("#9DBBFF"))
            p.drawText(br, Qt.AlignCenter, label)
            author_w -= bw + 8
        p.setPen(QColor(theme.TEXT_MUTED))
        p.drawText(QRectF(x, y, author_w, fs.height() + 4), Qt.AlignLeft | Qt.AlignVCenter,
                   fs.elidedText(f"by {fw.author}", Qt.ElideRight, int(author_w)))
        y += fs.height() + 8

        desc = fw.description.replace("\n", " ").strip() or devices.category_label(fw.category)
        p.setPen(QColor(theme.TEXT_FAINT))
        p.drawText(QRectF(x, y, w, fs.height() + 2), Qt.AlignLeft | Qt.AlignVCenter,
                   fs.elidedText(desc, Qt.ElideRight, int(w)))

        # footer
        fy = r.bottom() - 14 - fs.height()
        p.setFont(self.f_icon)
        p.setPen(QColor(theme.TEXT_FAINT))
        p.drawText(QRectF(x, fy, 14, fs.height()), Qt.AlignLeft | Qt.AlignVCenter, G.DOWNLOAD)
        p.setFont(self.f_small)
        p.setPen(QColor(theme.TEXT_MUTED))
        p.drawText(QRectF(x + 17, fy, w / 2, fs.height()), Qt.AlignLeft | Qt.AlignVCenter,
                   catalog.human_count(fw.downloads))
        latest = fw.latest
        if latest:
            txt = latest.version
            if latest.is_downloaded:
                txt = "✓  " + txt
            p.drawText(QRectF(x + w / 2, fy, w / 2, fs.height()), Qt.AlignRight | Qt.AlignVCenter,
                       fs.elidedText(txt, Qt.ElideLeft, int(w / 2)))

        # border
        if selected:
            pen = QPen(QColor(theme.ACCENT), 1.6)
        else:
            pen = QPen(_mix(QColor(theme.BORDER), QColor("#3E4A63"), h), 1)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(card)
        p.restore()


def crop_to(src: QRectF, ratio: float) -> QRectF:
    """Center-crop src to the given width/height ratio."""
    if src.height() <= 0 or ratio <= 0:
        return src
    sr = src.width() / src.height()
    if sr > ratio:
        nw = src.height() * ratio
        return QRectF(src.x() + (src.width() - nw) / 2, src.y(), nw, src.height())
    nh = src.width() / ratio
    return QRectF(src.x(), src.y() + (src.height() - nh) / 2, src.width(), nh)


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(int(a.red() + (b.red() - a.red()) * t),
                  int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t))


# ----------------------------------------------------------------------------
# category list with counts
# ----------------------------------------------------------------------------
class CountDelegate(QStyledItemDelegate):
    def paint(self, p, option, index):
        super().paint(p, option, index)
        count = index.data(Qt.UserRole + 2)
        if count is None:
            return
        p.save()
        f = QFont(theme.ui_font_family())
        f.setPointSizeF(8.5)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT_FAINT))
        p.drawText(option.rect.adjusted(0, 0, -10, 0), Qt.AlignRight | Qt.AlignVCenter, str(count))
        p.restore()

    def sizeHint(self, option, index):
        s = super().sizeHint(option, index)
        return QSize(s.width(), max(s.height(), 34))


# ----------------------------------------------------------------------------
# detail drawer
# ----------------------------------------------------------------------------
class DetailPanel(QWidget):
    burnRequested = Signal(object, object)       # Firmware, FirmwareVersion
    downloadRequested = Signal(object, object)
    closeRequested = Signal()

    def __init__(self, covers: CoverCache, parent=None):
        super().__init__(parent)
        self.covers = covers
        self.fw: Firmware | None = None
        self._busy = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        top = QHBoxLayout()
        top.setContentsMargins(20, 14, 12, 6)
        lbl = QLabel("Firmware details")
        lbl.setObjectName("Muted")
        top.addWidget(lbl)
        top.addStretch(1)
        close = QToolButton()
        close.setIcon(theme.glyph_icon(G.CLOSE, theme.TEXT_MUTED, 12))
        close.setToolTip("Close (Esc)")
        close.setCursor(Qt.PointingHandCursor)
        close.clicked.connect(self.closeRequested)
        top.addWidget(close)
        outer.addLayout(top)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea{background:transparent;} QScrollArea > QWidget > QWidget{background:transparent;}")
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(20, 4, 20, 16)
        lay.setSpacing(10)

        self.cover = QLabel()
        self.cover.setFixedHeight(196)
        self.cover.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.cover)

        self.title = QLabel()
        self.title.setWordWrap(True)
        self.title.setStyleSheet("font-size:15pt; font-weight:600;")
        lay.addWidget(self.title)

        meta = QHBoxLayout()
        meta.setSpacing(6)
        self.b_official = badge("Official")
        self.b_cat = badge("", "BadgeGreen")
        self.b_noesp = badge("Not ESP32", "BadgeWarn")
        meta.addWidget(self.b_official)
        meta.addWidget(self.b_cat)
        meta.addWidget(self.b_noesp)
        meta.addStretch(1)
        lay.addLayout(meta)

        self.author = QLabel()
        self.author.setObjectName("Muted")
        lay.addWidget(self.author)

        self.desc = QLabel()
        self.desc.setWordWrap(True)
        self.desc.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.desc.setStyleSheet(f"color:{theme.TEXT}; line-height:140%;")
        lay.addWidget(self.desc)

        lay.addWidget(h_line())

        vlabel = QLabel("Version")
        vlabel.setObjectName("SectionTitle")
        lay.addWidget(vlabel)
        self.version = QComboBox()
        self.version.currentIndexChanged.connect(self._version_changed)
        lay.addWidget(self.version)
        self.vmeta = QLabel()
        self.vmeta.setObjectName("Faint")
        lay.addWidget(self.vmeta)
        self.changelog = QLabel()
        self.changelog.setWordWrap(True)
        self.changelog.setObjectName("Muted")
        self.changelog.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.changelog)

        self.github = QPushButton("  View source on GitHub")
        self.github.setObjectName("Ghost")
        self.github.setIcon(theme.glyph_icon(G.LINK, theme.TEXT_MUTED, 14))
        self.github.setCursor(Qt.PointingHandCursor)
        self.github.clicked.connect(lambda: self.fw and QDesktopServices.openUrl(QUrl(self.fw.github)))
        lay.addWidget(self.github, 0, Qt.AlignLeft)
        lay.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        foot = QFrame()
        foot.setStyleSheet(f"QFrame{{border-top:1px solid {theme.BORDER};}}")
        fl = QVBoxLayout(foot)
        fl.setContentsMargins(20, 14, 20, 18)
        fl.setSpacing(8)
        self.status = QLabel()
        self.status.setObjectName("Faint")
        self.status.setWordWrap(True)
        fl.addWidget(self.status)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.burn = QPushButton("  Burn to device")
        self.burn.setObjectName("Primary")
        self.burn.setIcon(theme.glyph_icon(G.FLASH, "#FFFFFF", 14))
        self.burn.setMinimumHeight(38)
        self.burn.setCursor(Qt.PointingHandCursor)
        self.burn.clicked.connect(self._burn)
        self.dl = QPushButton()
        self.dl.setToolTip("Download only")
        self.dl.setIcon(theme.glyph_icon(G.DOWNLOAD, theme.TEXT, 15))
        self.dl.setFixedSize(42, 38)
        self.dl.setCursor(Qt.PointingHandCursor)
        self.dl.clicked.connect(self._download)
        self.folder = QPushButton()
        self.folder.setToolTip("Show the downloaded file in Explorer")
        self.folder.setIcon(theme.glyph_icon(G.FOLDER, theme.TEXT, 15))
        self.folder.setFixedSize(42, 38)
        self.folder.setCursor(Qt.PointingHandCursor)
        self.folder.clicked.connect(self._reveal)
        row.addWidget(self.burn, 1)
        row.addWidget(self.dl)
        row.addWidget(self.folder)
        fl.addLayout(row)
        outer.addWidget(foot)

        covers.loaded.connect(self._cover_loaded)

    # --------------------------------------------------------------------------
    def current_version(self) -> FirmwareVersion | None:
        if not self.fw:
            return None
        i = self.version.currentIndex()
        return self.fw.versions[i] if 0 <= i < len(self.fw.versions) else None

    def show_firmware(self, fw: Firmware):
        self.fw = fw
        self.title.setText(fw.name)
        self.b_official.setVisible(fw.is_official)
        self.b_cat.setText(devices.category_label(fw.category))
        self.b_noesp.setVisible(fw.category in devices.NON_ESP_CATEGORIES)
        self.author.setText(f"by {fw.author}   •   {catalog.human_count(fw.downloads)} downloads")
        self.desc.setText(fw.description or "No description provided.")
        self.version.blockSignals(True)
        self.version.clear()
        for i, v in enumerate(fw.versions):
            self.version.addItem(f"{v.version}" + ("   (latest)" if i == 0 else ""))
        self.version.blockSignals(False)
        self.version.setCurrentIndex(0)
        self._version_changed()
        self.github.setVisible(fw.github.startswith("http"))
        self._set_cover()

    def _set_cover(self):
        if not self.fw:
            return
        w = max(200, self.width() - 40)
        h = self.cover.height()
        px = self.covers.get(self.fw.cover)
        canvas = QPixmap(int(w * 2), int(h * 2))
        canvas.setDevicePixelRatio(2.0)
        canvas.fill(Qt.transparent)
        p = QPainter(canvas)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, w, h), 12, 12)
        p.setClipPath(path)
        c1, c2 = placeholder_colors(self.fw.category + self.fw.name)
        g = QLinearGradient(0, 0, w, h)
        g.setColorAt(0, c1.darker(170))
        g.setColorAt(1, c2.darker(200))
        p.fillRect(QRectF(0, 0, w, h), g)
        if px is not None:
            p.drawPixmap(QRectF(0, 0, w, h), px, crop_to(QRectF(px.rect()), w / h))
        else:
            p.setPen(QColor(255, 255, 255, 70))
            f = QFont(theme.ui_font_family())
            f.setPointSize(40)
            f.setWeight(QFont.DemiBold)
            p.setFont(f)
            p.drawText(QRectF(0, 0, w, h), Qt.AlignCenter, (self.fw.name[:1] or "?").upper())
        p.setClipping(False)
        p.setPen(QPen(QColor(255, 255, 255, 22), 1))
        p.drawPath(path)
        p.end()
        self.cover.setPixmap(canvas)

    def _cover_loaded(self, cover):
        if self.fw and self.fw.cover == cover:
            self._set_cover()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._set_cover()

    def _version_changed(self, *_):
        v = self.current_version()
        if not v:
            return
        self.vmeta.setText(f"Published {v.published_at or 'unknown'}")
        self.changelog.setText(v.change_log.strip())
        self.changelog.setVisible(bool(v.change_log.strip()))
        self.refresh_status()

    def refresh_status(self):
        v = self.current_version()
        if not v or not self.fw:
            return
        non_esp = self.fw.category in devices.NON_ESP_CATEGORIES
        if v.is_downloaded:
            size = catalog.human_size(v.local_path.stat().st_size)
            self.status.setText(f"✓  Downloaded  •  {size}  •  ready to burn")
            self.status.setStyleSheet(f"color:{theme.SUCCESS}; font-size:9pt;")
        else:
            self.status.setText("Not downloaded yet. It will be downloaded automatically when you burn.")
            self.status.setStyleSheet(f"color:{theme.TEXT_FAINT}; font-size:9pt;")
        if non_esp:
            self.status.setText("This firmware targets a K210 board and cannot be written with esptool.")
            self.status.setStyleSheet(f"color:{theme.WARNING}; font-size:9pt;")
        self.burn.setEnabled(not self._busy and not non_esp)
        self.dl.setEnabled(not self._busy and not v.is_downloaded)
        self.folder.setEnabled(v.is_downloaded)

    def set_busy(self, busy: bool):
        self._busy = busy
        self.refresh_status()

    def _burn(self):
        if self.fw and self.current_version():
            self.burnRequested.emit(self.fw, self.current_version())

    def _download(self):
        if self.fw and self.current_version():
            self.downloadRequested.emit(self.fw, self.current_version())

    def _reveal(self):
        v = self.current_version()
        if v and v.is_downloaded:
            import subprocess
            subprocess.Popen(["explorer", "/select,", str(v.local_path)])


# ----------------------------------------------------------------------------
# page
# ----------------------------------------------------------------------------
class LibraryPage(QWidget):
    burnRequested = Signal(object, object)
    downloadRequested = Signal(object, object)
    categoryChanged = Signal(str)
    status = Signal(str, str)   # text, kind

    def __init__(self, parent=None):
        super().__init__(parent)
        self.covers = CoverCache(self)
        self.model = FirmwareModel(self)
        self.proxy = FirmwareFilter(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setDynamicSortFilter(False)
        self._loading_task: Task | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 0)
        root.setSpacing(16)

        # header
        head = QHBoxLayout()
        head.setSpacing(10)
        tl = QVBoxLayout()
        tl.setSpacing(2)
        t = QLabel("Firmware Library")
        t.setObjectName("PageTitle")
        self.subtitle = QLabel("Loading the official M5Stack firmware catalog…")
        self.subtitle.setObjectName("PageSubtitle")
        tl.addWidget(t)
        tl.addWidget(self.subtitle)
        head.addLayout(tl, 1)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search firmware, authors, descriptions…")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(theme.glyph_icon(G.SEARCH, theme.TEXT_MUTED, 14), QLineEdit.LeadingPosition)
        self.search.setMinimumWidth(300)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(160)
        self._search_timer.timeout.connect(self._apply_search)
        self.search.textChanged.connect(lambda _t: self._search_timer.start())
        head.addWidget(self.search, 0, Qt.AlignBottom)

        self.sort = QComboBox()
        self.sort.addItem("Most popular", "popular")
        self.sort.addItem("Recently updated", "newest")
        self.sort.addItem("Name (A–Z)", "name")
        self.sort.setMinimumWidth(170)
        self.sort.currentIndexChanged.connect(lambda _i: self.proxy.set(mode=self.sort.currentData()))
        head.addWidget(self.sort, 0, Qt.AlignBottom)

        self.official = QCheckBox("Official only")
        self.official.toggled.connect(lambda v: (self.proxy.set(official_only=v), self._update_counts()))
        head.addWidget(self.official, 0, Qt.AlignBottom)

        self.refresh_btn = QPushButton()
        self.refresh_btn.setIcon(theme.glyph_icon(G.REFRESH, theme.TEXT, 14))
        self.refresh_btn.setToolTip("Reload catalog")
        self.refresh_btn.setFixedSize(38, 36)
        self.refresh_btn.setCursor(Qt.PointingHandCursor)
        self.refresh_btn.clicked.connect(self.load)
        head.addWidget(self.refresh_btn, 0, Qt.AlignBottom)
        root.addLayout(head)

        # body
        body = QHBoxLayout()
        body.setSpacing(18)
        side = QVBoxLayout()
        side.setSpacing(8)
        cl = QLabel("DEVICES")
        cl.setStyleSheet(f"color:{theme.TEXT_FAINT}; font-size:8pt; font-weight:600; letter-spacing:1px;")
        side.addWidget(cl)
        self.cats = QListWidget()
        self.cats.setObjectName("CategoryList")
        self.cats.setItemDelegate(CountDelegate(self.cats))
        self.cats.setFixedWidth(220)
        self.cats.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.cats.currentItemChanged.connect(self._category_changed)
        side.addWidget(self.cats, 1)
        body.addLayout(side)

        self.grid_host = QWidget()
        gh = QVBoxLayout(self.grid_host)
        gh.setContentsMargins(0, 0, 0, 0)
        self.grid = QListView()
        self.grid.setObjectName("Grid")
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setMovement(QListView.Static)
        self.grid.setUniformItemSizes(True)
        self.grid.setSelectionMode(QAbstractItemView.SingleSelection)
        self.grid.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.grid.verticalScrollBar().setSingleStep(24)
        self.grid.setSpacing(0)
        self.grid.setModel(self.proxy)
        self.grid.setCursor(Qt.PointingHandCursor)
        self.grid.viewport().installEventFilter(self)
        self.delegate = CardDelegate(self.grid, self.covers)
        self.grid.setItemDelegate(self.delegate)
        self.grid.selectionModel().currentChanged.connect(self._selected)
        self.grid.clicked.connect(lambda ix: self._selected(ix, None))
        gh.addWidget(self.grid)

        # overlay states
        self.overlay = QWidget(self.grid_host)
        ol = QVBoxLayout(self.overlay)
        ol.setAlignment(Qt.AlignCenter)
        self.spinner = Spinner(30)
        ol.addWidget(self.spinner, 0, Qt.AlignCenter)
        self.overlay_text = QLabel("Loading catalog…")
        self.overlay_text.setObjectName("Muted")
        self.overlay_text.setAlignment(Qt.AlignCenter)
        ol.addWidget(self.overlay_text)
        self.retry = QPushButton("Try again")
        self.retry.clicked.connect(self.load)
        ol.addWidget(self.retry, 0, Qt.AlignCenter)
        self.retry.hide()
        self.grid_host.installEventFilter(self)
        body.addWidget(self.grid_host, 1)
        root.addLayout(body, 1)

        # drawer
        self.drawer = Drawer(self, 400)
        dl = QVBoxLayout(self.drawer)
        dl.setContentsMargins(0, 0, 0, 0)
        self.detail = DetailPanel(self.covers)
        dl.addWidget(self.detail)
        self.detail.closeRequested.connect(self.close_drawer)
        self.detail.burnRequested.connect(self.burnRequested)
        self.detail.downloadRequested.connect(self.downloadRequested)

    # ------------------------------------------------------------------------
    def eventFilter(self, obj, ev):
        if obj is self.grid_host and ev.type() == QEvent.Resize:
            self.overlay.setGeometry(self.grid_host.rect())
        elif obj is self.grid.viewport() and ev.type() == QEvent.Resize:
            avail = self.grid.viewport().width() - 2
            base = CARD_W + MARGIN * 2
            cols = max(1, avail // base)
            cell = max(base, avail // cols)
            if cell != self.delegate.cell_w:
                self.delegate.cell_w = cell
                QTimer.singleShot(0, self.grid.doItemsLayout)
        return False

    def _show_overlay(self, text: str, spinning: bool, retry: bool = False):
        self.overlay_text.setText(text)
        self.spinner.setVisible(spinning)
        self.retry.setVisible(retry)
        self.overlay.setGeometry(self.grid_host.rect())
        self.overlay.show()
        self.overlay.raise_()

    def load(self):
        if self._loading_task:
            return
        self.refresh_btn.setEnabled(False)
        if not self.model.items:
            self._show_overlay("Loading the firmware catalog…", True)
        t = Task(catalog.fetch_catalog)
        t.signals.result.connect(self._loaded)
        t.signals.error.connect(self._load_failed)
        t.signals.done.connect(self._load_done)
        self._loading_task = t.start()

    def _load_done(self):
        self._loading_task = None
        self.refresh_btn.setEnabled(True)

    def _loaded(self, result):
        items, from_cache = result
        cur = self.grid.currentIndex().data(FW_ROLE)
        self.model.set_items(items)
        self.proxy.sort(0)
        self._build_categories()
        self.overlay.hide()
        if from_cache:
            self.subtitle.setText(f"{len(items):,} firmwares  •  offline, using the cached catalog "
                                  f"from {catalog.cache_age_text()}")
            self.status.emit("Offline: showing the cached firmware catalog.", "warning")
        else:
            self.subtitle.setText(f"{len(items):,} firmwares from the official M5Stack catalog")
        self._update_empty()
        if cur:
            self.select_fid(cur.fid)

    def _load_failed(self, msg: str):
        self._show_overlay(f"Could not load the firmware catalog.\n{msg}", False, retry=True)
        self.subtitle.setText("Catalog unavailable. Check your internet connection.")
        self.status.emit("Could not load the firmware catalog.", "error")

    def _build_categories(self):
        current = self.proxy.category
        counts: dict[str, int] = {}
        for f in self.model.items:
            counts[f.category] = counts.get(f.category, 0) + 1
        self.cats.blockSignals(True)
        self.cats.clear()
        all_it = QListWidgetItem("All devices")
        all_it.setData(Qt.UserRole, None)
        all_it.setData(Qt.UserRole + 1, "")
        self.cats.addItem(all_it)
        order = list(devices.CATEGORY_LABELS)
        cats = sorted(counts, key=lambda c: (order.index(c) if c in order else 999, c))
        sel = all_it
        for c in cats:
            it = QListWidgetItem(devices.category_label(c))
            it.setData(Qt.UserRole, c)
            self.cats.addItem(it)
            if c == current:
                sel = it
        self.cats.setCurrentItem(sel)
        self.cats.blockSignals(False)
        self._update_counts()

    def _update_counts(self):
        counts: dict[str | None, int] = {None: 0}
        for f in self.model.items:
            if self.proxy.official_only and not f.is_official:
                continue
            counts[f.category] = counts.get(f.category, 0) + 1
            counts[None] += 1
        for i in range(self.cats.count()):
            it = self.cats.item(i)
            it.setData(Qt.UserRole + 2, f"{counts.get(it.data(Qt.UserRole), 0):,}")
        self._update_empty()

    def _category_changed(self, cur, _prev):
        if cur is None:
            return
        cat = cur.data(Qt.UserRole)
        self.proxy.set(category=cat)
        self.grid.scrollToTop()
        self._update_empty()
        self.categoryChanged.emit(cat or "")

    def set_category(self, cat: str | None):
        for i in range(self.cats.count()):
            if self.cats.item(i).data(Qt.UserRole) == cat:
                self.cats.setCurrentRow(i)
                return

    def _apply_search(self):
        terms = [t for t in self.search.text().lower().split() if t]
        self.proxy.set(terms=terms)
        self._update_empty()

    def _update_empty(self):
        if not self.model.items:
            return
        if self.proxy.rowCount() == 0:
            self._show_overlay("No firmware matches your filters.", False)
        else:
            self.overlay.hide()

    def _selected(self, idx, _prev):
        fw = idx.data(FW_ROLE) if idx and idx.isValid() else None
        if fw is None:
            return
        self.detail.show_firmware(fw)
        self.drawer.open()

    def select_fid(self, fid: str):
        for r in range(self.proxy.rowCount()):
            ix = self.proxy.index(r, 0)
            if ix.data(FW_ROLE).fid == fid:
                self.grid.setCurrentIndex(ix)
                return

    def close_drawer(self):
        self.drawer.close_()
        self.grid.clearSelection()
        self.grid.setCurrentIndex(QModelIndex())

    def firmware_changed(self, fw: Firmware):
        self.model.refresh_row(fw.fid)
        if self.detail.fw and self.detail.fw.fid == fw.fid:
            self.detail.refresh_status()

    def set_busy(self, busy: bool):
        self.detail.set_busy(busy)

    def focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self.drawer.isOpen():
            self.close_drawer()
            return
        super().keyPressEvent(e)

    def category_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for f in self.model.items:
            counts[f.category] = counts.get(f.category, 0) + 1
        return counts
