"""Reusable widgets, animations and background workers."""
from __future__ import annotations

import traceback

from PySide6.QtCore import (QEasingCurve, QObject, QParallelAnimationGroup, QPoint,
                            QPropertyAnimation, QRect, QRunnable, QSize, Qt, QThreadPool,
                            QTimer, QVariantAnimation, Signal, Property)
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QFrame, QGraphicsDropShadowEffect,
                               QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLayout,
                               QProgressBar, QPushButton, QSizePolicy, QStackedWidget,
                               QVBoxLayout, QWidget, QWidgetItem)

from . import theme
from .theme import G

EASE = QEasingCurve.OutCubic


# --------------------------------------------------------------------------
# background tasks
# --------------------------------------------------------------------------
class _Signals(QObject):
    result = Signal(object)
    error = Signal(str)
    progress = Signal(object)
    done = Signal()


class Task(QRunnable):
    """Run fn(*args, **kwargs) on a thread pool. If fn accepts a ``progress``
    keyword, a callback emitting the ``progress`` signal is passed."""

    _alive: set["Task"] = set()

    def __init__(self, fn, *args, with_progress=False, **kwargs):
        super().__init__()
        self.setAutoDelete(False)
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.signals = _Signals()
        self.cancelled = False
        if with_progress:
            self.kwargs["progress"] = lambda *v: self.signals.progress.emit(v)
            self.kwargs["cancelled"] = lambda: self.cancelled

    def run(self):
        try:
            r = self.fn(*self.args, **self.kwargs)
        except Exception as e:  # noqa: BLE001
            msg = str(e) or e.__class__.__name__
            if not isinstance(e, (OSError, InterruptedError, ValueError)):
                traceback.print_exc()
            self.signals.error.emit(msg)
        else:
            self.signals.result.emit(r)
        finally:
            self.signals.done.emit()

    def start(self, pool: QThreadPool | None = None):
        Task._alive.add(self)
        self.signals.done.connect(lambda: Task._alive.discard(self))
        (pool or QThreadPool.globalInstance()).start(self)
        return self


# --------------------------------------------------------------------------
# animations
# --------------------------------------------------------------------------
def fade_in(widget: QWidget, duration: int = 220, dy: int = 10, on_done=None):
    """Fade + small upward slide. The effect is removed afterwards."""
    eff = QGraphicsOpacityEffect(widget)
    eff.setOpacity(0.0)
    widget.setGraphicsEffect(eff)
    grp = QParallelAnimationGroup(widget)
    a = QPropertyAnimation(eff, b"opacity", grp)
    a.setDuration(duration)
    a.setStartValue(0.0)
    a.setEndValue(1.0)
    a.setEasingCurve(EASE)
    grp.addAnimation(a)
    if dy and widget.parentWidget() is not None and not _in_layout(widget):
        end = widget.pos()
        b = QPropertyAnimation(widget, b"pos", grp)
        b.setDuration(duration)
        b.setStartValue(end + QPoint(0, dy))
        b.setEndValue(end)
        b.setEasingCurve(EASE)
        grp.addAnimation(b)

    def finish():
        widget.setGraphicsEffect(None)
        if on_done:
            on_done()

    grp.finished.connect(finish)
    grp.start(QParallelAnimationGroup.DeleteWhenStopped)
    return grp


def _in_layout(w: QWidget) -> bool:
    p = w.parentWidget()
    return bool(p and p.layout() and p.layout().indexOf(w) >= 0)


class AnimatedStack(QStackedWidget):
    """QStackedWidget that fades and slides in the new page."""

    def setCurrentIndexAnimated(self, idx: int):
        if idx == self.currentIndex():
            return
        forward = idx > self.currentIndex()
        self.setCurrentIndex(idx)
        w = self.currentWidget()
        eff = QGraphicsOpacityEffect(w)
        w.setGraphicsEffect(eff)
        grp = QParallelAnimationGroup(self)
        a = QPropertyAnimation(eff, b"opacity", grp)
        a.setDuration(240)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.setEasingCurve(EASE)
        b = QPropertyAnimation(w, b"pos", grp)
        b.setDuration(260)
        b.setStartValue(QPoint(0, 14 if forward else -14))
        b.setEndValue(QPoint(0, 0))
        b.setEasingCurve(EASE)
        grp.addAnimation(a)
        grp.addAnimation(b)
        grp.finished.connect(lambda: w.setGraphicsEffect(None))
        grp.start(QParallelAnimationGroup.DeleteWhenStopped)


class AnimatedProgressBar(QProgressBar):
    """Progress bar that glides to new values (range 0..1000 internally)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRange(0, 1000)
        self.setTextVisible(False)
        self.setFixedHeight(6)
        self._anim = QPropertyAnimation(self, b"value", self)
        self._anim.setDuration(280)
        self._anim.setEasingCurve(EASE)

    def setPercent(self, pct: float, animate: bool = True):
        target = int(max(0, min(100, pct)) * 10)
        if not animate or target < self.value():
            self._anim.stop()
            self.setValue(target)
            return
        self._anim.stop()
        self._anim.setStartValue(self.value())
        self._anim.setEndValue(target)
        self._anim.start()

    def setState(self, state: str):
        self.setProperty("state", state)
        self.style().unpolish(self)
        self.style().polish(self)


class Collapsible(QWidget):
    """Wraps a widget and animates its height open/closed."""

    toggled = Signal(bool)

    def __init__(self, child: QWidget, open_height: int = 200, parent=None):
        super().__init__(parent)
        self.child = child
        self.open_height = open_height
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(child)
        self._open = False
        self.setMaximumHeight(0)
        self._anim = QPropertyAnimation(self, b"maximumHeight", self)
        self._anim.setDuration(240)
        self._anim.setEasingCurve(EASE)

    def isOpen(self) -> bool:
        return self._open

    def setOpen(self, open_: bool):
        if open_ == self._open:
            return
        self._open = open_
        self._anim.stop()
        self._anim.setStartValue(self.maximumHeight())
        self._anim.setEndValue(self.open_height if open_ else 0)
        self._anim.start()
        self.toggled.emit(open_)

    def toggle(self):
        self.setOpen(not self._open)


# --------------------------------------------------------------------------
# navigation rail with sliding indicator
# --------------------------------------------------------------------------
class NavRail(QFrame):
    currentChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("NavRail")
        self.setFixedWidth(224)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(14, 18, 14, 14)
        self._lay.setSpacing(4)
        self.buttons: list[QPushButton] = []
        self._indicator = QFrame(self)
        self._indicator.setObjectName("NavIndicator")
        self._indicator.setFixedWidth(3)
        self._indicator.hide()
        self._ind_anim = QPropertyAnimation(self._indicator, b"geometry", self)
        self._ind_anim.setDuration(260)
        self._ind_anim.setEasingCurve(EASE)
        self._current = -1

    def addHeader(self, w: QWidget):
        self._lay.addWidget(w)

    def addSpacing(self, n: int):
        self._lay.addSpacing(n)

    def addStretch(self):
        self._lay.addStretch(1)

    def addWidget(self, w: QWidget):
        self._lay.addWidget(w)

    def addItem(self, glyph: str, text: str) -> int:
        b = QPushButton(f"   {text}")
        b.setObjectName("NavButton")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        b.setIcon(theme.glyph_icon(glyph, theme.TEXT_MUTED, 16))
        b.setIconSize(QSize(16, 16))
        idx = len(self.buttons)
        b.clicked.connect(lambda _=False, i=idx: self.setCurrent(i))
        self.buttons.append(b)
        self._lay.addWidget(b)
        return idx

    def setCurrent(self, idx: int, animate: bool = True):
        for i, b in enumerate(self.buttons):
            b.setChecked(i == idx)
        changed = idx != self._current
        self._current = idx
        self._move_indicator(animate)
        if changed:
            self.currentChanged.emit(idx)

    def _target_rect(self) -> QRect:
        b = self.buttons[self._current]
        g = b.geometry()
        return QRect(g.left() - 8, g.top() + 8, 3, g.height() - 16)

    def _move_indicator(self, animate: bool):
        if self._current < 0:
            return
        target = self._target_rect()
        if not self._indicator.isVisible() or not animate:
            self._indicator.setGeometry(target)
            self._indicator.show()
            self._indicator.raise_()
            return
        self._ind_anim.stop()
        self._ind_anim.setStartValue(self._indicator.geometry())
        self._ind_anim.setEndValue(target)
        self._ind_anim.start()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, lambda: self._move_indicator(False))

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, lambda: self._move_indicator(False))


# --------------------------------------------------------------------------
# toasts
# --------------------------------------------------------------------------
class Toast(QFrame):
    KINDS = {
        "info": (G.INFO, theme.ACCENT),
        "success": (G.CHECK, theme.SUCCESS),
        "warning": (G.WARNING, theme.WARNING),
        "error": (G.WARNING, theme.DANGER),
    }

    def __init__(self, parent: QWidget, text: str, kind: str = "info", timeout: int = 3800):
        super().__init__(parent)
        glyph, color = self.KINDS.get(kind, self.KINDS["info"])
        self._color = QColor(color)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            f"QFrame{{background:{theme.SURFACE_2}; border:1px solid {theme.BORDER_STRONG};"
            f"border-radius:10px;}} QLabel{{background:transparent;border:none;}}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 16, 10)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(theme.glyph_pixmap(glyph, color, 16))
        lay.addWidget(ic, 0, Qt.AlignTop)
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setMinimumWidth(min(340, lbl.fontMetrics().horizontalAdvance(text) + 6))
        lbl.setMaximumWidth(340)
        lay.addWidget(lbl, 1)
        self.effect = QGraphicsOpacityEffect(self)
        self.effect.setOpacity(0.0)
        self.setGraphicsEffect(self.effect)
        self.adjustSize()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(1, 8, 3, self.height() - 16, 1.5, 1.5)
        p.fillPath(path, self._color)


class ToastHost(QObject):
    """Stacks toasts in the top-right corner of a widget."""

    def __init__(self, host: QWidget):
        super().__init__(host)
        self.host = host
        self.toasts: list[Toast] = []
        host.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if obj is self.host and ev.type() == ev.Type.Resize:
            self._relayout(animate=False)
        return False

    def show(self, text: str, kind: str = "info", timeout: int = 3800):
        t = Toast(self.host, text, kind, timeout)
        self.toasts.insert(0, t)
        t.show()
        t.raise_()
        self._relayout(animate=True, new=t)
        QTimer.singleShot(timeout, lambda: self._dismiss(t))

    def _positions(self):
        y = 16
        for t in self.toasts:
            x = self.host.width() - t.width() - 20
            yield t, QPoint(x, y)
            y += t.height() + 10

    def _relayout(self, animate: bool, new: Toast | None = None):
        for t, pos in self._positions():
            if t is new:
                t.move(pos + QPoint(0, -12))
                grp = QParallelAnimationGroup(t)
                a = QPropertyAnimation(t, b"pos", grp)
                a.setDuration(260)
                a.setEndValue(pos)
                a.setEasingCurve(EASE)
                grp.addAnimation(a)
                f = QPropertyAnimation(t.effect, b"opacity", grp)
                f.setDuration(220)
                f.setStartValue(0.0)
                f.setEndValue(1.0)
                grp.addAnimation(f)
                grp.start(QParallelAnimationGroup.DeleteWhenStopped)
            elif animate:
                a = QPropertyAnimation(t, b"pos", t)
                a.setDuration(220)
                a.setEndValue(pos)
                a.setEasingCurve(EASE)
                a.start(QPropertyAnimation.DeleteWhenStopped)
            else:
                t.move(pos)

    def _dismiss(self, t: Toast):
        if t not in self.toasts:
            return
        a = QPropertyAnimation(t, b"pos", t)
        a.setDuration(200)
        a.setEndValue(t.pos() + QPoint(24, 0))
        a.setEasingCurve(QEasingCurve.InCubic)

        def gone():
            if t in self.toasts:
                self.toasts.remove(t)
            t.deleteLater()
            self._relayout(animate=True)

        a.finished.connect(gone)
        b = QPropertyAnimation(t.effect, b"opacity", t)
        b.setDuration(200)
        b.setStartValue(1.0)
        b.setEndValue(0.0)
        b.start(QPropertyAnimation.DeleteWhenStopped)
        a.start(QPropertyAnimation.DeleteWhenStopped)


# --------------------------------------------------------------------------
# side drawer that slides over its parent
# --------------------------------------------------------------------------
class Drawer(QFrame):
    closed = Signal()

    def __init__(self, parent: QWidget, width: int = 400):
        super().__init__(parent)
        self.setObjectName("Drawer")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._w = width
        self._open = False
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(40)
        shadow.setOffset(-6, 0)
        shadow.setColor(QColor(0, 0, 0, 150))
        self.setGraphicsEffect(shadow)
        self._anim = QPropertyAnimation(self, b"pos", self)
        self._anim.setDuration(300)
        self._anim.setEasingCurve(EASE)
        self._anim.finished.connect(self._after)
        parent.installEventFilter(self)
        self.hide()

    def isOpen(self):
        return self._open

    def _geom(self, open_: bool) -> QRect:
        p = self.parentWidget()
        x = p.width() - self._w if open_ else p.width() + 30
        return QRect(x, 0, self._w, p.height())

    def eventFilter(self, obj, ev):
        if obj is self.parentWidget() and ev.type() == ev.Type.Resize:
            if self._anim.state() != QPropertyAnimation.Running:
                self.setGeometry(self._geom(self._open))
        return False

    def open(self):
        if self._open:
            return
        self._open = True
        start = self._geom(False)
        end = self._geom(True)
        self.setGeometry(start)
        self.show()
        self.raise_()
        self._anim.stop()
        self._anim.setStartValue(start.topLeft())
        self._anim.setEndValue(end.topLeft())
        self._anim.start()

    def close_(self):
        if not self._open:
            return
        self._open = False
        self._anim.stop()
        self._anim.setStartValue(self.pos())
        self._anim.setEndValue(self._geom(False).topLeft())
        self._anim.start()

    def _after(self):
        if not self._open:
            self.hide()
            self.closed.emit()


# --------------------------------------------------------------------------
# drop zone for .bin files
# --------------------------------------------------------------------------
class DropZone(QFrame):
    filesDropped = Signal(list)
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setMinimumHeight(130)
        self.setCursor(Qt.PointingHandCursor)
        self._hover = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(EASE)
        self._anim.valueChanged.connect(self._set_hover)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        ic = QLabel()
        ic.setPixmap(theme.glyph_pixmap(G.DOWNLOAD, theme.ACCENT, 28))
        ic.setAlignment(Qt.AlignCenter)
        t = QLabel("Drop .bin files here, or click to browse")
        t.setObjectName("SectionTitle")
        t.setAlignment(Qt.AlignCenter)
        s = QLabel("Merged images go at 0x0. Add several files to write a bootloader, partition table and app.")
        s.setObjectName("Muted")
        s.setAlignment(Qt.AlignCenter)
        for w in (ic, t, s):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            lay.addWidget(w)

    def _set_hover(self, v):
        self._hover = float(v)
        self.update()

    def _animate(self, to: float):
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(to)
        self._anim.start()

    def enterEvent(self, e):
        self._animate(0.5)

    def leaveEvent(self, e):
        self._animate(0.0)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._animate(1.0)

    def dragLeaveEvent(self, e):
        self._animate(0.0)

    def dropEvent(self, e):
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        self._animate(0.0)
        if files:
            self.filesDropped.emit(files)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        base = QColor(theme.SURFACE)
        acc = QColor(theme.ACCENT)
        h = self._hover
        fill = QColor(
            int(base.red() + (0x1A - base.red()) * h),
            int(base.green() + (0x24 - base.green()) * h),
            int(base.blue() + (0x3A - base.blue()) * h))
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.fillPath(path, fill)
        border = QColor(theme.BORDER_STRONG)
        col = QColor(
            int(border.red() + (acc.red() - border.red()) * h),
            int(border.green() + (acc.green() - border.green()) * h),
            int(border.blue() + (acc.blue() - border.blue()) * h))
        pen = QPen(col, 1.5, Qt.DashLine)
        pen.setDashPattern([5, 4])
        p.setPen(pen)
        p.drawPath(path)


# --------------------------------------------------------------------------
# card frame with animated hover border
# --------------------------------------------------------------------------
class HoverCard(QFrame):
    clicked = Signal()

    def __init__(self, parent=None, clickable: bool = False):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, False)
        self._h = 0.0
        self._clickable = clickable
        if clickable:
            self.setCursor(Qt.PointingHandCursor)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(EASE)
        self._anim.valueChanged.connect(self._set)

    def _set(self, v):
        self._h = float(v)
        self.update()

    def enterEvent(self, e):
        self._anim.stop()
        self._anim.setStartValue(self._h)
        self._anim.setEndValue(1.0)
        self._anim.start()

    def leaveEvent(self, e):
        self._anim.stop()
        self._anim.setStartValue(self._h)
        self._anim.setEndValue(0.0)
        self._anim.start()

    def mouseReleaseEvent(self, e):
        if self._clickable and e.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        a, b = QColor(theme.CARD), QColor(theme.CARD_HOVER)
        h = self._h
        p.fillPath(path, QColor(int(a.red() + (b.red() - a.red()) * h),
                                int(a.green() + (b.green() - a.green()) * h),
                                int(a.blue() + (b.blue() - a.blue()) * h)))
        c1, c2 = QColor(theme.BORDER), QColor("#3E4A63")
        p.setPen(QPen(QColor(int(c1.red() + (c2.red() - c1.red()) * h),
                             int(c1.green() + (c2.green() - c1.green()) * h),
                             int(c1.blue() + (c2.blue() - c1.blue()) * h)), 1))
        p.drawPath(path)


# --------------------------------------------------------------------------
# flow layout (wrapping grid of cards)
# --------------------------------------------------------------------------
class FlowLayout(QLayout):
    def __init__(self, parent=None, spacing: int = 14, item_width: int = 260):
        super().__init__(parent)
        self._items: list = []
        self._spacing = spacing
        self._item_w = item_width

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do(rect, False)

    def sizeHint(self):
        return QSize(self._item_w, 200)

    def minimumSize(self):
        return QSize(self._item_w, 100)

    def _do(self, rect: QRect, test: bool) -> int:
        m = self.contentsMargins()
        r = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        visible = [it for it in self._items if not it.widget() or not it.widget().isHidden()]
        cols = max(1, (r.width() + self._spacing) // (self._item_w + self._spacing))
        w = (r.width() - (cols - 1) * self._spacing) // cols
        y = r.y()
        # equal heights within each row
        for start in range(0, len(visible), cols):
            row = visible[start:start + cols]
            row_h = max(it.widget().heightForWidth(w) if it.widget() and it.widget().hasHeightForWidth()
                        else it.sizeHint().height() for it in row)
            if not test:
                for i, it in enumerate(row):
                    it.setGeometry(QRect(r.x() + i * (w + self._spacing), y, w, row_h))
            y += row_h + self._spacing
        if visible:
            y -= self._spacing
        return y - rect.y() + m.bottom()


class Spinner(QWidget):
    """Small rotating arc used for loading states."""

    def __init__(self, size: int = 28, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._angle = 0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0)
        self._anim.setEndValue(360)
        self._anim.setDuration(900)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._tick)

    def _tick(self, v):
        self._angle = int(v)
        self.update()

    def showEvent(self, e):
        self._anim.start()

    def hideEvent(self, e):
        self._anim.stop()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(3, 3, -3, -3)
        p.setPen(QPen(QColor(theme.BORDER_STRONG), 2.5))
        p.drawEllipse(r)
        pen = QPen(QColor(theme.ACCENT), 2.5)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawArc(r, -self._angle * 16, 100 * 16)


def h_line() -> QFrame:
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background:{theme.BORDER};")
    return f


def badge(text: str, kind: str = "Badge") -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName(kind)
    lbl.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    return lbl
