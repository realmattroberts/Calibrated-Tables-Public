"""Small windows drawn on top of a table: the RNG number and (while adjusting)
the action-zone frame.

Each one is an *owned* window of its table, so it sits just above that table
in z-order and hides when the table is minimised, rather than floating over
everything. They never take keyboard focus away from the table.
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QMenu, QWidget

from . import brand, win32

BASE_W, BASE_H = 52, 44     # badge size on a 965 px wide table at 100 %
_FLAGS = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowDoesNotAcceptFocus
          | Qt.WindowType.NoDropShadowWindowHint)


def paint_badge(p: QPainter, w: int, h: int, text: str, show_label: bool, editing: bool = False,
                flash: bool = False) -> None:
    """The RNG badge: Ink tile, small RNG eyebrow, Paper number."""
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = h / BASE_H
    bg = QColor(brand.INK)
    bg.setAlpha(238)
    p.setBrush(bg)
    if editing:
        pen = QPen(QColor(brand.PAPER), 1.4, Qt.PenStyle.DashLine)
    elif flash:
        pen = QPen(QColor(brand.PAPER), 1.6)
    else:
        pen = QPen(QColor(246, 245, 242, 46), 1)
    p.setPen(pen)
    p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 6 * s, 6 * s)

    f = QFont(brand.FONT)
    if show_label:
        f.setPixelSize(max(6, round(8 * s)))
        f.setWeight(QFont.Weight.DemiBold)
        f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 112)
        p.setFont(f)
        p.setPen(QColor(brand.MUTED))
        p.drawText(QRectF(0, 3 * s, w, 11 * s), Qt.AlignmentFlag.AlignCenter, "RNG")
        num_rect = QRectF(0, 12 * s, w, h - 14 * s)
        size = 22 if len(text) <= 2 else 18
    else:
        num_rect = QRectF(0, 0, w, h)
        size = 26 if len(text) <= 2 else 21
    f = QFont(brand.FONT)
    f.setPixelSize(max(8, round(size * s)))
    f.setWeight(QFont.Weight.Bold)
    p.setFont(f)
    p.setPen(QColor(brand.PAPER))
    p.drawText(num_rect, Qt.AlignmentFlag.AlignCenter, text)


class _OwnedOverlay(QWidget):
    def __init__(self, table_hwnd: int) -> None:
        super().__init__(None, _FLAGS)
        self.table_hwnd = table_hwnd
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._owned = False
        self._geom: tuple[int, int, int, int] | None = None
        self._press: tuple[int, int] | None = None
        self._start: tuple[int, int, int, int] | None = None
        self._dragging = False

    def hwnd(self) -> int:
        return int(self.winId())

    def attach(self) -> None:
        """Show, then hand ownership to the table window."""
        self.show()
        h = self.hwnd()
        win32.add_exstyle(h, win32.WS_EX_NOACTIVATE | win32.WS_EX_TOOLWINDOW)
        self._owned = win32.set_owner(h, self.table_hwnd)
        if not self._owned:  # e.g. the client runs as admin and we don't
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
            self.show()

    def set_geom(self, x: int, y: int, w: int, h: int) -> None:
        g = (x, y, w, h)
        if g != self._geom and not self._dragging:
            self._geom = g
            win32.place(self.hwnd(), x, y, w, h)

    def phys_rect(self) -> win32.Rect:
        return win32.window_rect(self.hwnd())


class RngBadge(_OwnedOverlay):
    clicked = Signal(int)                 # table hwnd
    dropped = Signal(int, int, int)       # table hwnd, centre x, centre y (physical)
    reset_requested = Signal(int)
    hide_requested = Signal(int)

    def __init__(self, table_hwnd: int) -> None:
        super().__init__(table_hwnd)
        self.text = "--"
        self.show_label = True
        self.editing = False
        self._flash = False
        self._flash_timer = QTimer(self, singleShot=True, interval=260, timeout=self._end_flash)
        self._button = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.setToolTip("Click: new number · Drag with either button: move · Right-click: options")

    def set_text(self, text: str, flash: bool = True) -> None:
        self.text = text
        if flash:
            self._flash = True
            self._flash_timer.start()
        self.update()

    def _end_flash(self) -> None:
        self._flash = False
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        paint_badge(p, self.width(), self.height(), self.text, self.show_label, self.editing, self._flash)

    def mousePressEvent(self, e) -> None:
        if e.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            self._button = e.button()
            self._press = win32.cursor_pos()
            r = self.phys_rect()
            self._start = (r.x, r.y, r.w, r.h)
            self._dragging = False

    def mouseMoveEvent(self, e) -> None:
        if not self._press or not self._start:
            return
        cx, cy = win32.cursor_pos()
        dx, dy = cx - self._press[0], cy - self._press[1]
        if not self._dragging and abs(dx) + abs(dy) > 4:
            self._dragging = True
        if self._dragging:
            x, y, w, h = self._start
            win32.place(self.hwnd(), x + dx, y + dy)

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != self._button or not self._press:
            return
        was_drag = self._dragging
        self._press = None
        self._dragging = False
        self._button = None
        if was_drag:
            r = self.phys_rect()
            self._geom = None
            self.dropped.emit(self.table_hwnd, int(r.center[0]), int(r.center[1]))
        elif e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.table_hwnd)
        else:
            self._menu(e.globalPosition().toPoint())

    def _menu(self, pos) -> None:
        m = QMenu(self)
        m.addAction("New number", lambda: self.clicked.emit(self.table_hwnd))
        m.addAction("Reset position for this site", lambda: self.reset_requested.emit(self.table_hwnd))
        m.addSeparator()
        m.addAction("Hide RNG on this table", lambda: self.hide_requested.emit(self.table_hwnd))
        m.exec(pos)


class BetMarker(_OwnedOverlay):
    """Where wheel turns are sent ("scroll anywhere to change the bet"). Shown only while
    adjusting positions; drag it onto the bet amount box."""

    dropped = Signal(int, int, int)       # table hwnd, centre x, centre y (physical)
    SIZE = 30

    def __init__(self, table_hwnd: int) -> None:
        super().__init__(table_hwnd)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setToolTip("Scroll target: drag onto the bet amount box.\n"
                        "Scrolling anywhere on the table changes the bet as if you scrolled here.")

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setBrush(QColor(20, 24, 31, 210))
        p.setPen(QPen(QColor(brand.PAPER), 1.6, Qt.PenStyle.DashLine))
        p.drawEllipse(QRectF(1.5, 1.5, w - 3, h - 3))
        p.setPen(QPen(QColor(brand.PAPER), 1.6))
        cx, cy = w / 2, h / 2
        for d in (-1, 1):                  # up / down chevrons: "scroll"
            y = cy + d * h * 0.16
            p.drawLine(int(cx - w * 0.16), int(y), int(cx), int(y + d * h * 0.14))
            p.drawLine(int(cx), int(y + d * h * 0.14), int(cx + w * 0.16), int(y))

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._press = win32.cursor_pos()
            r = self.phys_rect()
            self._start = (r.x, r.y, r.w, r.h)
            self._dragging = True

    def mouseMoveEvent(self, e) -> None:
        if self._press and self._start:
            cx, cy = win32.cursor_pos()
            x, y, w, h = self._start
            win32.place(self.hwnd(), x + cx - self._press[0], y + cy - self._press[1])

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton or not self._press:
            return
        self._press = None
        self._dragging = False
        self._geom = None
        r = self.phys_rect()
        self.dropped.emit(self.table_hwnd, int(r.center[0]), int(r.center[1]))


class ZoneFrame(_OwnedOverlay):
    """Dashed box over the action buttons. Shown only while adjusting positions."""

    changed = Signal(int, int, int, int, int)   # table hwnd, x, y, w, h (physical)
    GRIP = 14

    def __init__(self, table_hwnd: int) -> None:
        super().__init__(table_hwnd)
        self._resizing = False
        self.setToolTip("Put this box over the action buttons (Fold / Call / Raise).\n"
                        "Drag to move, drag the corner to resize.")

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setBrush(QColor(246, 245, 242, 26))
        p.setPen(QPen(QColor(brand.PAPER), 1.5, Qt.PenStyle.DashLine))
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 6, 6)
        f = QFont(brand.FONT)
        f.setPixelSize(12)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor(brand.PAPER))
        p.drawText(QRectF(8, 4, w - 16, 18), Qt.AlignmentFlag.AlignLeft, "Action buttons")
        p.setBrush(QColor(brand.PAPER))
        p.setPen(Qt.PenStyle.NoPen)
        g = self.GRIP
        p.drawRect(QRectF(w - g + 4, h - g + 4, g - 6, g - 6))

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        self._press = win32.cursor_pos()
        r = self.phys_rect()
        self._start = (r.x, r.y, r.w, r.h)
        pos: QPoint = e.position().toPoint()
        self._resizing = pos.x() > self.width() - self.GRIP * 1.5 and pos.y() > self.height() - self.GRIP * 1.5
        self._dragging = True

    def mouseMoveEvent(self, e) -> None:
        if not self._press or not self._start:
            return
        cx, cy = win32.cursor_pos()
        dx, dy = cx - self._press[0], cy - self._press[1]
        x, y, w, h = self._start
        if self._resizing:
            win32.place(self.hwnd(), x, y, max(40, w + dx), max(24, h + dy))
        else:
            win32.place(self.hwnd(), x + dx, y + dy)

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton or not self._press:
            return
        self._press = None
        self._dragging = False
        self._geom = None
        r = self.phys_rect()
        self.changed.emit(self.table_hwnd, r.x, r.y, r.w, r.h)
