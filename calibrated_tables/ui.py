"""The settings window. Five pages, plain words, everything applies instantly."""
from __future__ import annotations

import logging
import os

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QKeySequence, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout,
                               QHBoxLayout, QHeaderView, QKeySequenceEdit, QLabel, QMainWindow, QPushButton,
                               QRadioButton, QScrollArea, QSlider, QSpinBox, QStackedWidget, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from . import __version__, brand, config, gg, layout, rng, sites, win32
from .engine import Engine
from .overlay import BASE_H, BASE_W, paint_badge


# --- small building blocks ----------------------------------------------------------
class Toggle(QCheckBox):
    """On/off switch with its label on the right."""

    def __init__(self, text: str, parent=None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(28)

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        return QSize(46 + fm.horizontalAdvance(self.text()), 28)

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        y = (self.height() - 18) / 2
        on = self.isChecked()
        enabled = self.isEnabled()
        p.setPen(Qt.PenStyle.NoPen)
        track = QColor(brand.PAPER if on else brand.SLATE)
        if not enabled:
            track.setAlpha(90)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0, y, 32, 18), 9, 9)
        p.setBrush(QColor(brand.INK if on else brand.MUTED))
        p.drawEllipse(QRectF(17 if on else 3, y + 3, 12, 12))
        p.setPen(QColor(brand.PAPER if enabled else brand.MUTED2))
        p.setFont(self.font())
        p.drawText(QRectF(44, 0, self.width() - 44, self.height()), Qt.AlignmentFlag.AlignVCenter, self.text())


def label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    if wrap:
        lb.setWordWrap(True)
    if name == "eyebrow":
        f = lb.font()
        f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 107)
        lb.setFont(f)
    return lb


class StatusPill(QLabel):
    """Pill with a coloured status dot drawn in front of the text."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("pill")
        self.dot = brand.GOOD_TEXT
        self.setIndent(14)

    def paintEvent(self, e) -> None:
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self.dot))
        p.drawEllipse(QRectF(11, self.height() / 2 - 3.5, 7, 7))


class Card(QFrame):
    def __init__(self, title: str = "", hint: str = "") -> None:
        super().__init__()
        self.setObjectName("card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(18, 16, 18, 16)
        self.body.setSpacing(10)
        if title:
            self.body.addWidget(label(title.upper(), "eyebrow"))
        if hint:
            self.body.addWidget(label(hint, "hint", wrap=True))

    def add(self, w) -> None:
        if isinstance(w, QWidget):
            self.body.addWidget(w)
        else:
            self.body.addLayout(w)


def row(*items, stretch_end: bool = True) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setSpacing(10)
    for it in items:
        if isinstance(it, int):
            h.addSpacing(it)
        elif isinstance(it, QWidget):
            h.addWidget(it)
        else:
            h.addLayout(it)
    if stretch_end:
        h.addStretch(1)
    return h


def seg_buttons(options: list[tuple[str, str]], on_pick) -> tuple[QHBoxLayout, dict[str, QPushButton]]:
    h = QHBoxLayout()
    h.setSpacing(6)
    group = QButtonGroup(h)
    btns: dict[str, QPushButton] = {}
    for key, text in options:
        b = QPushButton(text)
        b.setObjectName("seg")
        b.setCheckable(True)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        group.addButton(b)
        b.clicked.connect(lambda _=False, k=key: on_pick(k))
        h.addWidget(b)
        btns[key] = b
    h.addStretch(1)
    h._group = group  # keep the group alive
    return h, btns


class GridButton(QPushButton):
    """A layout choice drawn as a tiny grid."""

    def __init__(self, text: str, cols: int, rows: int, box: int = 0) -> None:
        super().__init__()
        self.cols, self.rows, self.caption = cols, rows, text
        self.box = box   # split: this many columns on the right are the box, drawn solid
        self.setCheckable(True)
        self.setFixedSize(60, 60)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setObjectName("grid")

    def paintEvent(self, e) -> None:
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fg = QColor(brand.INK if self.isChecked() else brand.PAPER)
        box = QRectF(10, 9, 40, 26)
        if self.cols == 0:   # auto
            p.setPen(QPen(fg, 1.4, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(box, 3, 3)
            f = QFont(brand.FONT)
            f.setPixelSize(12)
            f.setWeight(QFont.Weight.Bold)
            p.setFont(f)
            p.setPen(fg)
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, "A")
        else:
            gap = 2
            cw = (box.width() - gap * (self.cols - 1)) / self.cols
            ch = (box.height() - gap * (self.rows - 1)) / self.rows
            p.setPen(Qt.PenStyle.NoPen)
            faint = QColor(fg)
            faint.setAlpha(90)
            for r in range(self.rows):
                for c in range(self.cols):
                    p.setBrush(faint if self.box and c < self.cols - self.box else fg)
                    p.drawRoundedRect(QRectF(box.x() + c * (cw + gap), box.y() + r * (ch + gap), cw, ch), 1.5, 1.5)
        f = QFont(brand.FONT)
        f.setPixelSize(12)
        f.setWeight(QFont.Weight.DemiBold if self.isChecked() else QFont.Weight.Normal)
        p.setFont(f)
        p.setPen(fg)
        p.drawText(QRectF(0, 38, self.width(), 18), Qt.AlignmentFlag.AlignCenter, self.caption)


class LayoutPreview(QWidget):
    """The chosen screen with its slots; filled slots show which site sits there."""

    def __init__(self, engine: Engine) -> None:
        super().__init__()
        self.engine = engine
        self.setMinimumHeight(190)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        e = self.engine
        mon = e.monitor()
        b = mon.bounds
        work = e.work
        pad = 8
        sc = min((self.width() - 2 * pad) / max(1, b.w), (self.height() - 2 * pad) / max(1, b.h))
        ox = (self.width() - b.w * sc) / 2
        oy = (self.height() - b.h * sc) / 2

        def map_rect(r: win32.Rect) -> QRectF:
            return QRectF(ox + (r.x - b.x) * sc, oy + (r.y - b.y) * sc, r.w * sc, r.h * sc)

        p.setPen(QPen(QColor(246, 245, 242, 50), 1))
        p.setBrush(QColor(brand.INSET))
        p.drawRoundedRect(map_rect(b), 6, 6)
        occupants: dict[int, list[str]] = {}
        for t in e.tables.values():
            if t.slot is not None and e.slots:
                occupants.setdefault(t.slot % len(e.slots), []).append(sites.app_name(t.exe, e.cfg["apps"]))
        f = QFont(brand.FONT)
        f.setPixelSize(11)
        box = [e.slots[i] for i in e.box_slots() if i < len(e.slots)]
        if box:   # split mode: the area kept for one site
            x0, y0 = min(s.x for s in box), min(s.y for s in box)
            area = win32.Rect(x0, y0, max(s.right for s in box) - x0, max(s.bottom for s in box) - y0)
            p.setPen(QPen(QColor(brand.PAPER), 1.5))
            p.setBrush(QColor(246, 245, 242, 40))
            p.drawRoundedRect(map_rect(area).adjusted(-2.5, -2.5, 2.5, 2.5), 6, 6)
        for i, s in enumerate(e.slots):
            r = map_rect(s).adjusted(1.5, 1.5, -1.5, -1.5)
            names = occupants.get(i)
            if names:
                p.setPen(QPen(QColor(brand.PAPER), 1))
                p.setBrush(QColor(brand.SLATE))
            else:
                p.setPen(QPen(QColor(246, 245, 242, 80), 1, Qt.PenStyle.DashLine))
                p.setBrush(QColor(brand.PANEL))
            p.drawRoundedRect(r, 4, 4)
            f.setWeight(QFont.Weight.Bold)
            f.setPixelSize(max(10, min(22, int(r.height() / 4))))
            p.setFont(f)
            p.setPen(QColor(brand.PAPER if names else brand.MUTED2))
            p.drawText(r.adjusted(0, -8 if names else 0, 0, 0), Qt.AlignmentFlag.AlignCenter, str(i + 1))
            if names:
                f.setWeight(QFont.Weight.Normal)
                f.setPixelSize(11)
                p.setFont(f)
                p.setPen(QColor(brand.TEXT2))
                txt = names[0] + (f" +{len(names) - 1}" if len(names) > 1 else "")
                p.drawText(r.adjusted(4, 18, -4, 0), Qt.AlignmentFlag.AlignCenter, txt)
        if not e.slots:
            p.setPen(QColor(brand.MUTED))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No slots")


class BadgePreview(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.text, self.show_label, self.scale = "42", True, 1.0
        self.setFixedSize(130, 90)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        w, h = round(BASE_W * self.scale), round(BASE_H * self.scale)
        p.translate((self.width() - w) / 2, (self.height() - h) / 2)
        paint_badge(p, w, h, self.text, self.show_label)


def svg_pixmap(path, size: int, dpr: float = 1.0) -> QPixmap:
    px = QPixmap(round(size * dpr), round(size * dpr))
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    QSvgRenderer(str(path)).render(p)
    p.end()
    px.setDevicePixelRatio(dpr)
    return px


def scroll_page(inner: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.Shape.NoFrame)
    sa.setWidget(inner)
    return sa


def page_shell(title: str, subtitle: str, right: QWidget | None = None) -> tuple[QWidget, QVBoxLayout]:
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(26, 22, 26, 26)
    v.setSpacing(14)
    head = QHBoxLayout()
    tv = QVBoxLayout()
    tv.setSpacing(2)
    tv.addWidget(label(title, "h1"))
    tv.addWidget(label(subtitle, "muted", wrap=True))
    head.addLayout(tv, 1)
    if right is not None:
        head.addWidget(right, 0, Qt.AlignmentFlag.AlignTop)
    v.addLayout(head)
    return w, v


# --- the window ---------------------------------------------------------------------
class MainWindow(QMainWindow):
    quit_requested = Signal()

    def __init__(self, engine: Engine) -> None:
        super().__init__()
        self.engine = engine
        self.cfg = engine.cfg
        self._loading = False
        self.quitting = False
        self.setWindowTitle("Calibrated Tables")
        self.setWindowIcon(QIcon(str(brand.ASSETS / "app.ico")))
        self.resize(980, 720)
        self.setMinimumSize(880, 560)
        self._relayout_timer = QTimer(self, singleShot=True, interval=250,
                                      timeout=lambda: self.engine.apply_settings(relayout=True))

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self._header())
        body = QHBoxLayout()
        body.setSpacing(0)
        v.addLayout(body, 1)
        self.stack = QStackedWidget()
        body.addWidget(self._nav())
        body.addWidget(self.stack, 1)
        for build in (self._page_tables, self._page_rng, self._page_apps, self._page_hotkeys, self._page_safety):
            self.stack.addWidget(scroll_page(build()))
        self._nav_buttons[0].setChecked(True)

        engine.tables_changed.connect(self._on_tables_changed)
        engine.state_changed.connect(self._on_state_changed)
        engine.pick_done.connect(self._on_pick_done)
        self._apps_timer = QTimer(self, interval=2000, timeout=self._refresh_apps)
        self._apps_timer.start()
        self.load_from_cfg()
        self._on_state_changed()

    # header + nav
    def _header(self) -> QWidget:
        w = QWidget()
        w.setObjectName("header")
        w.setFixedHeight(60)
        h = QHBoxLayout(w)
        h.setContentsMargins(20, 0, 20, 0)
        h.setSpacing(12)
        mark = QLabel()
        mark.setPixmap(svg_pixmap(brand.ASSETS / "mark-c.svg", 32, self.devicePixelRatioF()))
        h.addWidget(mark)
        word = QLabel(f'<span style="font-family:\'{brand.LOGO_FONT}\'; font-size:17px; font-weight:700;">Calibrated</span>'
                      f'<span style="font-family:\'{brand.LOGO_FONT}\'; font-size:17px; font-weight:500;"> Poker</span>'
                      f'<span style="color:{brand.MUTED2}; font-size:17px;">&nbsp;&nbsp;/&nbsp;&nbsp;</span>'
                      f'<span style="font-size:17px; font-weight:600;">Tables</span>')
        h.addWidget(word)
        h.addStretch(1)
        self.status_pill = StatusPill()
        h.addWidget(self.status_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pause_btn.clicked.connect(self.engine.toggle_pause)
        self.pause_btn.setToolTip("Stop tiling and hide the numbers (Ctrl+Alt+P). Your tables stay where they are.")
        h.addWidget(self.pause_btn)
        quit_btn = QPushButton("Quit")
        quit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        quit_btn.setToolTip("Close Calibrated Tables completely")
        quit_btn.clicked.connect(self.quit_requested.emit)
        h.addWidget(quit_btn)
        return w

    def _nav(self) -> QWidget:
        w = QWidget()
        w.setObjectName("nav")
        w.setFixedWidth(180)
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 16, 12, 16)
        v.setSpacing(4)
        group = QButtonGroup(w)
        self._nav_buttons = []
        for i, name in enumerate(["Tables", "RNG", "Poker apps", "Hotkeys && startup", "Safety"]):
            b = QPushButton(name)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=i: self._go(i))
            group.addButton(b)
            v.addWidget(b)
            self._nav_buttons.append(b)
        v.addStretch(1)
        v.addWidget(label(f"Version {__version__}", "hint"))
        v.addWidget(label("No internet · no admin\nOpen source", "hint"))
        return w

    def _go(self, i: int) -> None:
        self.stack.setCurrentIndex(i)
        self._nav_buttons[i].setChecked(True)
        if i == 2:
            self._refresh_apps(force=True)

    # --- Tables page ------------------------------------------------------------
    def _page_tables(self) -> QWidget:
        tile = QPushButton("Tile tables now")
        tile.setObjectName("primary")
        tile.setCursor(Qt.CursorShape.PointingHandCursor)
        tile.clicked.connect(self.engine.tile_now)
        w, v = page_shell("Tables", "Pick a grid. New tables drop into the next free spot. "
                          "Drag a table onto another one to swap them.", tile)

        prev = Card("Preview")
        self.preview = LayoutPreview(self.engine)
        prev.add(self.preview)
        self.preview_caption = label("", "hint")
        prev.add(self.preview_caption)
        v.addWidget(prev)

        grid = Card("Grid")
        gl = QHBoxLayout()
        gl.setSpacing(6)
        self.grid_group = QButtonGroup(grid)
        self.grid_buttons: dict[str, GridButton] = {}
        for text, c, r in layout.PRESETS:
            b = GridButton(text, c, r)
            b.clicked.connect(lambda _=False, c=c, r=r: self._pick_grid(c, r))
            self.grid_group.addButton(b)
            gl.addWidget(b)
            self.grid_buttons[f"{c}x{r}"] = b
        auto = GridButton("Auto", 0, 0)
        auto.setToolTip("2×2 up to 4 tables, 3×2 up to 6, 4×2 up to 8… and back down as tables close")
        auto.clicked.connect(lambda: self._pick_grid(0, 0))
        self.grid_group.addButton(auto)
        gl.addWidget(auto)
        self.grid_buttons["auto"] = auto
        split = GridButton("Split", 5, 2, box=2)
        split.setToolTip("A box kept for one site's tables, always in the same place (to record it), "
                         "with every other site's tables beside it")
        split.clicked.connect(lambda: self._pick_split())
        self.grid_group.addButton(split)
        gl.addWidget(split)
        self.grid_buttons["split"] = split
        gl.addStretch(1)
        grid.add(gl)
        self.cols_spin, self.rows_spin = QSpinBox(), QSpinBox()
        for sp, mx in ((self.cols_spin, 10), (self.rows_spin, 4)):
            sp.setRange(1, mx)
            sp.setFixedWidth(64)
            sp.valueChanged.connect(self._custom_grid)
        self.custom_row = QWidget()
        cr = row(label("Custom", "muted"), self.cols_spin, label("across  ×", "muted"), self.rows_spin, label("down", "muted"))
        cr.setContentsMargins(0, 0, 0, 0)
        self.custom_row.setLayout(cr)
        grid.add(self.custom_row)
        self.auto_box = QWidget()
        ab = QVBoxLayout(self.auto_box)
        ab.setContentsMargins(0, 0, 0, 0)
        ab.setSpacing(8)
        st, self.auto_start_btns = seg_buttons([(str(i), n) for i, n in enumerate(layout.AUTO_START_NAMES)],
                                               lambda k: self._set_layout(auto_start=int(k)))
        ab.addLayout(row(label("Smallest grid", "muted"), st))
        self.auto_hint = label("", "hint", wrap=True)
        ab.addWidget(self.auto_hint)
        grid.add(self.auto_box)
        self.split_box = QWidget()
        sb = QVBoxLayout(self.split_box)
        sb.setContentsMargins(0, 0, 0, 0)
        sb.setSpacing(8)
        self.split_app_combo = QComboBox()
        self.split_app_combo.setMinimumWidth(200)
        self.split_app_combo.currentIndexChanged.connect(self._split_app_changed)
        sd, self.split_side_btns = seg_buttons([("left", "Left"), ("right", "Right")],
                                               lambda k: self._set_split(side=k))
        sb.addLayout(row(label("Keep the box for", "muted"), self.split_app_combo, label("on the", "muted"), sd))
        self.split_cols_spin = QSpinBox()
        self.split_cols_spin.setRange(1, 6)
        self.split_cols_spin.setFixedWidth(64)
        self.split_cols_spin.valueChanged.connect(lambda n: self._set_split(other_cols=int(n)))
        self.split_cols_label = label("Columns for the other sites", "muted")
        sb.addLayout(row(self.split_cols_label, self.split_cols_spin))
        self.split_auto_toggle = Toggle("Grow the other side with its tables: 2×2, then 3×2, 4×2…")
        self.split_auto_toggle.toggled.connect(lambda on: self._set_split(other_auto=bool(on)))
        sb.addWidget(self.split_auto_toggle)
        self.split_hint = label("", "hint", wrap=True)
        sb.addWidget(self.split_hint)
        grid.add(self.split_box)
        v.addWidget(grid)

        size = Card("Screen and size")
        self.monitor_combo = QComboBox()
        self.monitor_combo.setMinimumWidth(280)
        self.monitor_combo.currentIndexChanged.connect(self._monitor_changed)
        size.add(row(label("Screen", "muted"), self.monitor_combo))
        self.fit_toggle = Toggle("Make tables as big as the grid allows")
        self.fit_toggle.toggled.connect(self._fit_changed)
        size.add(self.fit_toggle)
        self.width_slider = QSlider(Qt.Orientation.Horizontal)
        self.width_slider.setRange(500, 2400)
        self.width_slider.setSingleStep(5)
        self.width_slider.setPageStep(50)
        self.width_slider.setMinimumWidth(260)
        self.width_value = label("", "muted")
        self.width_value.setMinimumWidth(80)
        self.width_slider.valueChanged.connect(self._width_changed)
        size.add(row(label("Table width", "muted"), self.width_slider, self.width_value))
        al, self.align_btns = seg_buttons([("left", "Left"), ("center", "Centre"), ("right", "Right")], self._align_changed)
        size.add(row(label("Line up", "muted"), al))
        self.gap_spin = QSpinBox()
        self.gap_spin.setRange(-40, 80)
        self.gap_spin.setSuffix(" px")
        self.gap_spin.setFixedWidth(90)
        self.gap_spin.valueChanged.connect(self._gap_changed)
        size.add(row(label("Space between tables", "muted"), self.gap_spin,
                     label("negative = overlap", "hint")))
        v.addWidget(size)

        beh = Card("Behaviour")
        self.tiling_toggle = Toggle("Tile my tables")
        self.tiling_toggle.toggled.connect(self._tiling_toggled)
        self.autotile_toggle = Toggle("Put new tables into the grid automatically")
        self.autotile_toggle.toggled.connect(lambda on: self._set("tiling", "auto_tile_new", on))
        self.swap_toggle = Toggle("Drag a table onto another to swap them")
        self.swap_toggle.toggled.connect(lambda on: self._set("tiling", "drag_swap", on))
        self.fill_toggle = Toggle("When a table closes, slide the others up to fill its spot")
        self.fill_toggle.toggled.connect(lambda on: self._set("tiling", "fill_gaps", on))
        for t in (self.tiling_toggle, self.autotile_toggle, self.swap_toggle, self.fill_toggle):
            beh.add(t)
        beh.add(label("Drag a table to another screen to take it out of the grid; "
                      "\"Tile tables now\" puts it back. In Auto, tables are re-arranged when the "
                      "grid itself gets bigger or smaller (keeping their row and column where they can).",
                      "hint", wrap=True))
        v.addWidget(beh)
        v.addStretch(1)
        return w

    # --- RNG page ---------------------------------------------------------------
    def _page_rng(self) -> QWidget:
        self.rng_toggle = Toggle("Show on tables")
        self.rng_toggle.toggled.connect(lambda on: self._set("rng", "enabled", on))
        w, v = page_shell("RNG", "A random number on every table. Click a number for a new one. "
                          "To skip one site, untick its RNG box under Poker apps.", self.rng_toggle)

        nums = Card("Numbers")
        self.min_spin, self.max_spin = QSpinBox(), QSpinBox()
        for sp, key in ((self.min_spin, "min"), (self.max_spin, "max")):
            sp.setRange(0, 9999)
            sp.setFixedWidth(84)
            sp.valueChanged.connect(lambda val, k=key: self._set("rng", k, int(val)))
        left = QVBoxLayout()
        left.setSpacing(10)
        left.addLayout(row(label("From", "muted"), self.min_spin, label("to", "muted"), self.max_spin))
        self.zero_toggle = Toggle("Always two digits (08 instead of 8)")
        self.zero_toggle.toggled.connect(lambda on: self._set("rng", "leading_zero", on))
        self.label_toggle = Toggle("Show the small \"RNG\" label")
        self.label_toggle.toggled.connect(lambda on: self._set("rng", "show_label", on))
        left.addWidget(self.zero_toggle)
        left.addWidget(self.label_toggle)
        self.size_slider = QSlider(Qt.Orientation.Horizontal)
        self.size_slider.setRange(60, 220)
        self.size_slider.setMinimumWidth(200)
        self.size_value = label("", "muted")
        self.size_slider.valueChanged.connect(self._rng_size_changed)
        left.addLayout(row(label("Size", "muted"), self.size_slider, self.size_value))
        right = QVBoxLayout()
        self.badge_preview = BadgePreview()
        right.addWidget(self.badge_preview, 0, Qt.AlignmentFlag.AlignHCenter)
        roll_btn = QPushButton("Roll")
        roll_btn.clicked.connect(self._preview_roll)
        right.addWidget(roll_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        right.addStretch(1)
        h = QHBoxLayout()
        h.addLayout(left, 1)
        h.addLayout(right)
        nums.add(h)
        v.addWidget(nums)

        when = Card("When to roll a new number")
        self.trig_action = QRadioButton("When it's my turn (it watches for your action buttons)")
        self.trig_timer = QRadioButton("Every")
        self.trig_manual = QRadioButton("Only when I click it")
        self.timer_spin = QSpinBox()
        self.timer_spin.setRange(2, 600)
        self.timer_spin.setSuffix(" s")
        self.timer_spin.setFixedWidth(84)
        self.timer_spin.valueChanged.connect(lambda val: self._set("rng", "timer_seconds", int(val)))
        self._trig_group = QButtonGroup(when)
        for rb, key in ((self.trig_action, "action"), (self.trig_timer, "timer"), (self.trig_manual, "manual")):
            self._trig_group.addButton(rb)
            rb.toggled.connect(lambda on, k=key: on and self._set("rng", "trigger", k))
        when.add(self.trig_action)
        when.add(row(self.trig_timer, self.timer_spin))
        when.add(self.trig_manual)
        when.add(label("Clicking a number always gives a new one, whichever you pick here, and Ctrl+Alt+R "
                       "rerolls every table. So \"When it's my turn\" already covers both.", "hint", wrap=True))
        v.addWidget(when)

        pos = Card("Where it sits")
        self.adjust_btn = QPushButton("Adjust positions")
        self.adjust_btn.setCheckable(True)
        self.adjust_btn.setObjectName("seg")
        self.adjust_btn.toggled.connect(self._adjust_toggled)
        reset = QPushButton("Reset to defaults")
        reset.clicked.connect(self.engine.reset_positions)
        pos.add(row(self.adjust_btn, reset))
        pos.add(label("While adjusting, BetMGM and FanDuel tables also show a round scroll-target marker: put it "
                      "on the bet amount box.", "hint", wrap=True))
        pos.add(label("Drag a number with the left or right mouse button to move it, any time. Positions are "
                      "saved per poker site, as a share of the table, so they follow the table at any size. While adjusting, a dashed box shows "
                      "where it looks for your action buttons: put it over Fold / Call / Raise. "
                      "If a site update moves things around, this is the only thing to redo.", "hint", wrap=True))
        v.addWidget(pos)
        v.addWidget(label("Numbers come from Windows' cryptographic random generator (Python secrets), "
                          "the same source used for passwords and keys.", "hint", wrap=True))
        v.addStretch(1)
        return w

    # --- Poker apps page --------------------------------------------------------
    def _page_apps(self) -> QWidget:
        self.pick_btn = QPushButton("Pick a table…")
        self.pick_btn.setObjectName("primary")
        self.pick_btn.clicked.connect(self._pick_clicked)
        w, v = page_shell("Poker apps", "Tick the apps that are poker clients. Any site works: if yours isn't "
                          "listed, open a table and use \"Pick a table\".", self.pick_btn)
        self.pick_hint = label("", "pill")
        self.pick_hint.hide()
        v.addWidget(self.pick_hint)

        apps = Card("Apps open right now")
        self.apps_tree = QTreeWidget()
        self.apps_tree.setHeaderLabels(["App", "Program", "Windows", "Tables", "RNG"])
        self.apps_tree.setRootIsDecorated(False)
        self.apps_tree.setMinimumHeight(220)
        self.apps_tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.apps_tree.itemChanged.connect(self._app_item_changed)
        apps.add(self.apps_tree)
        apps.add(label("Untick RNG to play that site with no number on its tables. They still tile, and the "
                       "other sites keep theirs.", "hint", wrap=True))
        v.addWidget(apps)

        wh = Card("Mouse wheel")
        self.wheel_toggle = Toggle("Scroll anywhere on a BetMGM or FanDuel table to change the bet")
        self.wheel_toggle.toggled.connect(lambda on: self._set("wheel", "enabled", on))
        wh.add(self.wheel_toggle)
        wh.add(label("Those clients only react to the wheel over their bet box; this passes your scroll to the "
                     "bet box from anywhere on the table, as a plain wheel message: no pointer moves, nothing "
                     "simulated. If a site moves its bet box, RNG › Adjust positions shows a scroll-target "
                     "marker you can drag onto it.", "hint", wrap=True))
        v.addWidget(wh)

        hp = Card("Helpers", "Optional. Each one presses one specific pop-up button for you, and only "
                  "while it's switched on. They never touch anything at a table you play from.")
        self.fd_stay_toggle = Toggle("FanDuel: press \"Stay Logged In\" on the 30-minute reminder")
        self.fd_stay_toggle.toggled.connect(lambda on: (self._set("helpers", "fd_stay_logged_in", on, apply=False),
                                                    logging.info("helper switch fd_stay_logged_in -> %s", on)))
        hp.add(self.fd_stay_toggle)
        self.fd_buyin_toggle = Toggle("FanDuel: buy in for the maximum, tick Remember + Auto Top-up, press Play")
        self.fd_buyin_toggle.toggled.connect(lambda on: (self._set("helpers", "fd_auto_buyin", on, apply=False),
                                                    logging.info("helper switch fd_auto_buyin -> %s", on)))
        hp.add(self.fd_buyin_toggle)
        hp.add(label("The press goes straight to that pop-up: your mouse pointer doesn't move and the "
                     "table you're on keeps the keyboard. Every press is written to log.txt.", "hint", wrap=True))
        v.addWidget(hp)

        tabs = Card("Tables found")
        self.tables_tree = QTreeWidget()
        self.tables_tree.setHeaderLabels(["Table", "App", "Spot"])
        self.tables_tree.setRootIsDecorated(False)
        self.tables_tree.setMinimumHeight(160)
        self.tables_tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tables_tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        tabs.add(self.tables_tree)
        not_table = QPushButton("That's not a table")
        not_table.setToolTip("Stops treating the selected window (e.g. a lobby) as a table")
        not_table.clicked.connect(self._not_a_table)
        tabs.add(row(not_table, label("Select a window a lobby or pop-up was mistaken for.", "hint")))
        v.addWidget(tabs)
        v.addStretch(1)
        return w

    # --- Hotkeys page -----------------------------------------------------------
    def _page_hotkeys(self) -> QWidget:
        w, v = page_shell("Hotkeys & startup", "Hotkeys work from anywhere, even while a table has focus.")
        hk = Card("Hotkeys", "Click a box and press the keys. Backspace clears it.")
        self.hk_edits: dict[str, QKeySequenceEdit] = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        for i, (key, text) in enumerate((("tile", "Tile tables now"), ("reroll", "New number on every table"),
                                          ("pause", "Pause / resume"))):
            ed = QKeySequenceEdit()
            ed.setMaximumSequenceLength(1)
            ed.setFixedWidth(200)
            ed.editingFinished.connect(lambda k=key: self._hotkey_changed(k))
            grid.addWidget(label(text, "muted"), i, 0)
            grid.addWidget(ed, i, 1)
            self.hk_edits[key] = ed
        grid.setColumnStretch(2, 1)
        hk.add(grid)
        self.hk_error = label("", "hint", wrap=True)
        self.hk_error.hide()
        hk.add(self.hk_error)
        v.addWidget(hk)

        st = Card("Startup")
        self.min_toggle = Toggle("Start hidden in the tray")
        self.min_toggle.toggled.connect(lambda on: self._set("ui", "start_minimized", on, apply=False))
        self.tray_toggle = Toggle("Keep running in the tray when I close this window")
        self.tray_toggle.toggled.connect(lambda on: self._set("ui", "close_to_tray", on, apply=False))
        st.add(self.min_toggle)
        st.add(self.tray_toggle)
        st.add(label("To close it completely: the Quit button at the top of this window, or right-click the "
                     "chip icon in the taskbar tray (it may be under the ^ arrow) and choose Quit. "
                     "To stop it for a while without quitting: Pause (Ctrl+Alt+P).", "hint", wrap=True))
        v.addWidget(st)
        v.addStretch(1)
        return w

    # --- Safety page ------------------------------------------------------------
    def _page_safety(self) -> QWidget:
        w, v = page_shell("Safety", "What this program does and doesn't do.")
        facts = Card()
        for head, body in (
            ("No internet", "There is no network code. Nothing is sent or downloaded, and there is "
                            "no licence server or auto-updater."),
            ("No remote access", "No background service, no remote-control agent, no admin rights, "
                                 "and no registry or startup entry. It runs only while you run it, as you."),
            ("Hands off the clients", "It moves table windows and draws numbers on top of them. It never "
                                      "injects into or reads the memory of a poker client. \"When it's my turn\" "
                                      "only compares the brightness of the action-button area. It does not read "
                                      "cards, chat, or hand histories."),
            ("Mouse wheel", "On BetMGM and FanDuel, a wheel turn anywhere on the table is passed to the bet "
                            "box as a plain message (FanDuel needs a mouse hook on its own thread, because "
                            "that client hides wheel turns otherwise). It does not use simulated input. "
                            "Switch it off on the Poker apps page. The hook and the messages turn off "
                            "while GGPoker is open."),
            ("Helpers are opt-in", "The only clicks it posts are the helpers on the Poker apps page, each "
                                   "limited to one FanDuel pop-up. They're off until you switch them on, "
                                   "and every press is logged. They also stay off while GGPoker is open."),
            ("GGPoker windows are never touched", "Other sites keep tiling while GGPoker or its launcher "
                                                  "is open. No GG window is read, moved, or clicked. "
                                                  "Hotkeys, the mouse hook, posted clicks, and screen "
                                                  "sampling turn off until GGPoker closes. If the process "
                                                  "list cannot be read, those features stay off and windows "
                                                  "are not moved. There is no switch to turn this off."),
            ("Fair numbers", "Random numbers come from the operating system's cryptographic generator."),
            ("Source", "Every line of code is in this repository."),
        ):
            facts.add(label(f"<b>{head}.</b> {body}", wrap=True))
        v.addWidget(facts)
        files = Card("Your settings")
        path = label(str(config.CONFIG_FILE), "muted")
        path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        files.add(path)
        open_btn = QPushButton("Open settings folder")
        open_btn.clicked.connect(lambda: (config.CONFIG_DIR.mkdir(parents=True, exist_ok=True),
                                          os.startfile(config.CONFIG_DIR)))
        files.add(row(open_btn))
        v.addWidget(files)
        v.addStretch(1)
        return w

    # --- loading / saving -------------------------------------------------------
    def load_from_cfg(self) -> None:
        self._loading = True
        try:
            L, T, R = self.cfg["layout"], self.cfg["tiling"], self.cfg["rng"]
            key = L["mode"] if L["mode"] in ("auto", "split") else f"{L['cols']}x{L['rows']}"
            for k, b in self.grid_buttons.items():
                b.setChecked(k == key)
            if key not in self.grid_buttons:
                self.grid_group.setExclusive(False)
                for b in self.grid_buttons.values():
                    b.setChecked(False)
                self.grid_group.setExclusive(True)
            self.cols_spin.setValue(int(L["cols"]))
            self.rows_spin.setValue(int(L["rows"]))
            self.monitor_combo.clear()
            mons = self.engine.monitors()
            for m in mons:
                self.monitor_combo.addItem(m.label, m.name)
            idx = next((i for i, m in enumerate(mons) if m.name == L["monitor"]), 0)
            self.monitor_combo.setCurrentIndex(idx)
            self.fit_toggle.setChecked(bool(L["fit"]))
            self.width_slider.setValue(int(L["table_width"]))
            self.width_slider.setEnabled(not L["fit"])
            self.width_value.setText(f"{int(L['table_width'])} px")
            for k, b in self.align_btns.items():
                b.setChecked(k == L["align"])
            self.gap_spin.setValue(int(L["gap"]))
            self.tiling_toggle.setChecked(bool(T["enabled"]))
            self.autotile_toggle.setChecked(bool(T["auto_tile_new"]))
            self.swap_toggle.setChecked(bool(T["drag_swap"]))
            self.fill_toggle.setChecked(bool(T["fill_gaps"]))

            self.rng_toggle.setChecked(bool(R["enabled"]))
            self.min_spin.setValue(int(R["min"]))
            self.max_spin.setValue(int(R["max"]))
            self.zero_toggle.setChecked(bool(R["leading_zero"]))
            self.label_toggle.setChecked(bool(R["show_label"]))
            self.size_slider.setValue(int(R["size"]))
            self.size_value.setText(f"{int(R['size'])} %")
            {"action": self.trig_action, "timer": self.trig_timer}.get(R["trigger"], self.trig_manual).setChecked(True)
            self.timer_spin.setValue(int(R["timer_seconds"]))
            self._update_badge_preview()

            for k, ed in self.hk_edits.items():
                ed.setKeySequence(QKeySequence(self.cfg["hotkeys"].get(k, "")))
            self.min_toggle.setChecked(bool(self.cfg["ui"].get("start_minimized")))
            self.tray_toggle.setChecked(bool(self.cfg["ui"].get("close_to_tray", True)))
            self.fd_stay_toggle.setChecked(bool(self.cfg.get("helpers", {}).get("fd_stay_logged_in")))
            self.wheel_toggle.setChecked(bool(self.cfg.get("wheel", {}).get("enabled")))
            self.fd_buyin_toggle.setChecked(bool(self.cfg.get("helpers", {}).get("fd_auto_buyin")))
            for k, b in self.auto_start_btns.items():
                b.setChecked(int(k) == int(L.get("auto_start", 2)))
            S = L["split"]
            self.split_app_combo.clear()
            names: dict[str, list[str]] = {}      # display name -> its exe names
            for exe in list(sites.KNOWN_APPS) + list(self.cfg["apps"]) + list(S["apps"]):
                if gg.blocked_exe(exe):
                    continue
                if exe in S["apps"] or sites.app_enabled(exe, self.cfg["apps"]):
                    exes = names.setdefault(sites.app_name(exe, self.cfg["apps"]), [])
                    if exe not in exes:
                        exes.append(exe)
            for name in sorted(names, key=str.lower):
                self.split_app_combo.addItem(name, names[name])
                if set(names[name]) & set(S["apps"]):
                    self.split_app_combo.setCurrentIndex(self.split_app_combo.count() - 1)
            for k, b in self.split_side_btns.items():
                b.setChecked(k == S["side"])
            self.split_cols_spin.setValue(int(S["other_cols"]))
            self.split_auto_toggle.setChecked(bool(S.get("other_auto")))
            self._show_mode_rows()
        finally:
            self._loading = False

    def _set(self, section: str, key: str, value, relayout: bool = False, apply: bool = True) -> None:
        if self._loading:
            return
        self.cfg[section][key] = value
        self.engine.save()
        if section == "rng":
            self._update_badge_preview()
        if apply:
            self.engine.apply_settings(relayout=relayout)

    def _set_layout(self, **kv) -> None:
        if self._loading:
            return
        self.cfg["layout"].update(kv)
        self.engine.save()
        self.engine.apply_settings(relayout=False)   # update the preview now…
        self._relayout_timer.start()                  # …and move tables once you stop fiddling

    def _tiling_toggled(self, on: bool) -> None:
        self._set("tiling", "enabled", on)
        if on and not self._loading:
            self.engine.tile_now()

    def _show_mode_rows(self) -> None:
        mode = self.cfg["layout"]["mode"]
        auto = mode == "auto"
        self.auto_box.setVisible(auto)
        self.split_box.setVisible(mode == "split")
        self.custom_row.setVisible(mode == "grid")
        self._show_split_hint()
        ladder = layout.AUTO_LADDER[int(self.cfg["layout"].get("auto_start", 2)):]
        steps, prev = [], 0
        for c, r in ladder[:4]:
            name = str(c) if r == 1 else f"{c}×{r}"
            n = c * r
            steps.append(f"{name} for {'1 table' if n == 1 else (f'up to {n}' if n > prev + 1 else str(n))}")
            prev = n
        self.auto_hint.setText("Auto: " + ", ".join(steps) + ", and so on. It steps back down as tables close.")

    def _show_split_hint(self) -> None:
        e, S = self.engine, self.cfg["layout"]["split"]
        site = self.split_app_combo.currentText() or "that site"
        bc, oc, rows = int(S["box_cols"]), int(S["other_cols"]), int(S["rows"])
        auto = bool(S.get("other_auto"))
        self.split_cols_label.setText("Columns for the other sites, at most" if auto else "Columns for the other sites")
        box = [e.slots[i] for i in e.box_slots() if i < len(e.slots)]
        rest = [s for i, s in enumerate(e.slots) if i not in e.box_slots()]
        size = f" at {rest[0].w} × {rest[0].h} px" if box and rest and (rest[0].w, rest[0].h) != (box[0].w, box[0].h) else ""
        text = (f"Only {site} tables go in the {bc}×{rows} box on the {S['side']}. The box never moves or changes size, "
                f"whatever happens beside it, so you can record just that area. ")
        if auto:
            now = e.grid[0] - bc if e.box_slots() else 2
            text += (f"The other sites start as a 2×{rows} centred in the rest of the screen and add a column when it's "
                     f"full, up to {max(2, oc)}×{rows}, stepping back as tables close (now {now}×{rows}{size}). ")
        else:
            text += f"Every other site fills the {oc}×{rows} centred in the rest of the screen{size}. "
        text += ("Tables there fill from next to the box outward; more columns make them smaller, not the box. "
                 "With more tables than spots, extras stack on their own side.")
        if box:
            b = e.monitor().bounds
            x0, y0 = min(s.x for s in box), min(s.y for s in box)
            text += (f" The box is {max(s.right for s in box) - x0} × {max(s.bottom for s in box) - y0} px, "
                     f"{x0 - b.x} px from the left of the screen and {y0 - b.y} px from the top.")
        self.split_hint.setText(text)

    def _pick_split(self) -> None:
        self._set_layout(mode="split")
        self._show_mode_rows()

    def _set_split(self, **kv) -> None:
        if self._loading:
            return
        self.cfg["layout"]["split"].update(kv)
        self._set_layout()
        self._show_split_hint()

    def _split_app_changed(self, idx: int) -> None:
        if idx >= 0:
            self._set_split(apps=list(self.split_app_combo.itemData(idx) or []))

    def _pick_grid(self, cols: int, rows: int) -> None:
        if cols == 0:
            self._set_layout(mode="auto")
            self._show_mode_rows()
        else:
            self._loading = True
            self.cols_spin.setValue(cols)
            self.rows_spin.setValue(rows)
            self._loading = False
            self._set_layout(mode="grid", cols=cols, rows=rows)
            self._show_mode_rows()

    def _custom_grid(self) -> None:
        if self._loading:
            return
        c, r = self.cols_spin.value(), self.rows_spin.value()
        key = f"{c}x{r}"
        self.grid_group.setExclusive(False)
        for k, b in self.grid_buttons.items():
            b.setChecked(k == key)
        self.grid_group.setExclusive(True)
        self._set_layout(mode="grid", cols=c, rows=r)

    def _monitor_changed(self, idx: int) -> None:
        if idx >= 0:
            self._set_layout(monitor=self.monitor_combo.itemData(idx) or "")

    def _fit_changed(self, on: bool) -> None:
        self.width_slider.setEnabled(not on)
        self._set_layout(fit=on)

    def _width_changed(self, val: int) -> None:
        self.width_value.setText(f"{val} px")
        self._set_layout(table_width=int(val))

    def _align_changed(self, key: str) -> None:
        self._set_layout(align=key)

    def _gap_changed(self, val: int) -> None:
        self._set_layout(gap=int(val))

    def _rng_size_changed(self, val: int) -> None:
        self.size_value.setText(f"{val} %")
        self._set("rng", "size", int(val))

    def _update_badge_preview(self) -> None:
        R = self.cfg["rng"]
        try:
            n = int(self.badge_preview.text)
        except ValueError:
            n = 42
        self.badge_preview.text = rng.fmt(n, int(R["max"]), bool(R["leading_zero"]))
        self.badge_preview.show_label = bool(R["show_label"])
        self.badge_preview.scale = int(R["size"]) / 100
        self.badge_preview.update()

    def _preview_roll(self) -> None:
        R = self.cfg["rng"]
        self.badge_preview.text = str(rng.roll(int(R["min"]), int(R["max"])))
        self._update_badge_preview()

    def _adjust_toggled(self, on: bool) -> None:
        self.adjust_btn.setText("Done adjusting" if on else "Adjust positions")
        self.engine.set_edit_mode(on)

    # apps page
    def _refresh_apps(self, force: bool = False) -> None:
        if not force and (self.stack.currentIndex() != 2 or not self.isVisible()):
            return
        self._loading = True
        try:
            self.apps_tree.clear()
            for d in self.engine.running_apps():
                it = QTreeWidgetItem([d["name"], d["exe"], str(d["windows"]), str(d["tables"])])
                it.setData(0, Qt.ItemDataRole.UserRole, d["exe"])
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(0, Qt.CheckState.Checked if d["enabled"] else Qt.CheckState.Unchecked)
                if d["enabled"]:   # no box on apps that aren't poker clients: they have no tables
                    it.setCheckState(4, Qt.CheckState.Checked if d["rng"] else Qt.CheckState.Unchecked)
                else:
                    for c in range(4):
                        it.setForeground(c, QColor(brand.MUTED))
                self.apps_tree.addTopLevelItem(it)
            for c in (1, 2, 3, 4):
                self.apps_tree.resizeColumnToContents(c)
            self._refresh_tables_list()
        finally:
            self._loading = False

    def _refresh_tables_list(self) -> None:
        sel = self.tables_tree.currentItem()
        sel_h = sel.data(0, Qt.ItemDataRole.UserRole) if sel else None
        self.tables_tree.clear()
        e = self.engine
        for t in sorted(e.tables.values(), key=lambda t: (t.slot is None, t.slot or 0)):
            spot = "—" if t.slot is None else str((t.slot % max(1, len(e.slots))) + 1)
            it = QTreeWidgetItem([t.title, sites.app_name(t.exe, e.cfg["apps"]), spot])
            it.setData(0, Qt.ItemDataRole.UserRole, t.hwnd)
            self.tables_tree.addTopLevelItem(it)
            if t.hwnd == sel_h:
                self.tables_tree.setCurrentItem(it)
        self.tables_tree.resizeColumnToContents(1)

    def _app_item_changed(self, item: QTreeWidgetItem, col: int) -> None:
        if self._loading or col not in (0, 4):
            return
        exe = item.data(0, Qt.ItemDataRole.UserRole)
        if col == 4:
            self.engine.set_site_rng(exe, item.checkState(4) == Qt.CheckState.Checked)
            return
        self.engine.set_app_enabled(exe, item.checkState(0) == Qt.CheckState.Checked)
        QTimer.singleShot(0, lambda: self._refresh_apps(force=True))

    def _not_a_table(self) -> None:
        it = self.tables_tree.currentItem()
        if it:
            self.engine.ignore_table(it.data(0, Qt.ItemDataRole.UserRole))
            self._refresh_apps(force=True)

    def _pick_clicked(self) -> None:
        if self.engine.picking:
            self.engine.cancel_pick()
            return
        self.engine.start_pick()

    def _on_pick_done(self, exe: str) -> None:
        if exe:
            self.pick_hint.setText(f"Added {sites.app_name(exe, self.cfg['apps'])} ({exe}). Its tables are now tiled.")
        else:
            self.pick_hint.setText("No table was clicked. Try again.")
        self.pick_hint.show()
        self.raise_()
        self.activateWindow()
        self._refresh_apps(force=True)

    # hotkeys
    def _hotkey_changed(self, key: str) -> None:
        seq = self.hk_edits[key].keySequence().toString(QKeySequence.SequenceFormat.PortableText)
        self.cfg["hotkeys"][key] = seq.replace("Meta", "Win")
        self.engine.save()
        self.engine.apply_settings(relayout=False)

    # engine signals
    def _on_tables_changed(self) -> None:
        self.preview.update()
        e = self.engine
        n = len(e.tables)
        in_grid = sum(1 for t in e.tables.values() if t.slot is not None)
        if e.slots:
            s = e.slots[0]
            cols, rows = e.grid
            mode = {"auto": "Auto grid", "split": "Split grid"}.get(e.cfg["layout"]["mode"], "Grid")
            extra = f" · {n - in_grid} outside the grid" if n > in_grid else ""
            spots = len({t.slot % len(e.slots) for t in e.tables.values() if t.slot is not None})
            over = f" · {in_grid - spots} stacked (more tables than spots)" if in_grid > spots else ""
            sizes = f"tables {s.w} × {s.h} px"
            box = [e.slots[i] for i in e.box_slots() if i < len(e.slots)]
            rest = [x for i, x in enumerate(e.slots) if i not in e.box_slots()]
            if box and rest:
                sizes = f"box tables {box[0].w} × {box[0].h} px · others {rest[0].w} × {rest[0].h} px"
            self.preview_caption.setText(f"{mode} {cols} × {rows} on {e.monitor().label} · {sizes} "
                                         f"· {n} table{'s' if n != 1 else ''} open{extra}{over}")
        if e.cfg["layout"]["mode"] == "split":
            self._show_split_hint()       # the box's place on the screen may have changed
        self._on_state_changed()
        if self.stack.currentIndex() == 2:
            self._refresh_tables_list()

    def _on_state_changed(self) -> None:
        e = self.engine
        n = len(e.tables)
        if e.gg_restricted:
            self.status_pill.dot = brand.AMBER
            if e.gg_restricted.startswith("detection failed"):
                self.status_pill.setText("GG check failed")
                self.status_pill.setToolTip("The process list could not be read, so hotkeys, hooks, and "
                                            "window moves are off until the check works.")
            else:
                self.status_pill.setText("GG restricted")
                self.status_pill.setToolTip("GGPoker is open. Other sites still tile. GG windows are not "
                                            "touched, and hotkeys, the mouse hook, and helpers are off.")
        elif e.paused:
            self.status_pill.setText("Paused")
            self.status_pill.setToolTip("")
            self.status_pill.dot = brand.AMBER
        else:
            self.status_pill.dot = brand.GOOD_TEXT
            self.status_pill.setText(f"Running · {n} table{'s' if n != 1 else ''}")
            self.status_pill.setToolTip("")
        if e.paused:
            self.pause_btn.setText("Resume")
        else:
            self.pause_btn.setText("Pause")
        self.pick_btn.setText("Cancel picking" if e.picking else "Pick a table…")
        if e.picking:
            self.pick_hint.setText("Now click on one of your poker tables…")
            self.pick_hint.show()
        if e.edit_mode != self.adjust_btn.isChecked():
            self.adjust_btn.blockSignals(True)
            self.adjust_btn.setChecked(e.edit_mode)
            self.adjust_btn.setText("Done adjusting" if e.edit_mode else "Adjust positions")
            self.adjust_btn.blockSignals(False)
        names = {"tile": "Tile", "reroll": "New number", "pause": "Pause"}
        if e.hotkey_errors:
            self.hk_error.show()
            self.hk_error.setText("Couldn't register: " + ", ".join(names[k] for k in e.hotkey_errors)
                                  + ". Another program is already using that combination.")
        else:
            self.hk_error.hide()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        try:
            win32.dark_title_bar(int(self.winId()))
        except Exception:
            pass

    def closeEvent(self, e) -> None:
        if self.quitting:
            e.accept()
            return
        e.ignore()
        if not self.cfg["ui"].get("close_to_tray", True):
            self.quit_requested.emit()
            return
        self.hide()
        if self.engine.edit_mode:
            self.engine.set_edit_mode(False)
