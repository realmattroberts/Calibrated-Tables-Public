"""The engine: finds tables, keeps them in their grid slots, and runs the RNG.

Everything runs on Qt timers on the UI thread:
  scan    250 ms  find new/closed tables, notice tables you dragged
  follow   40 ms  keep each RNG badge glued to its table
  detect  150 ms  watch each table's action-button area for "your turn"
"""
from __future__ import annotations

import ctypes
import logging
import math
import threading
import time
from collections import Counter
from ctypes import wintypes
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import QWidget

from . import config, gg, layout, rng, sites, wheel, win32
from .overlay import BASE_H, BASE_W, BetMarker, RngBadge, ZoneFrame
from .win32 import Rect

log = logging.getLogger(__name__)

SETTLE_S = 0.8        # after we move a table, let the client finish resizing
DROP_DELAY_S = 0.25   # mouse released this long ago = the drag is over
MOVE_TOL = 6          # px of movement that counts as "you moved it"
NOT_APPS = {"explorer.exe", "textinputhost.exe", "applicationframehost.exe", "systemsettings.exe",
            "shellexperiencehost.exe", "searchhost.exe", "startmenuexperiencehost.exe", "clicktodo.exe",
            "lockapp.exe", "widgets.exe", "nvidia overlay.exe"}


_SHELL = {"Progman": "the desktop", "WorkerW": "the desktop", "Shell_TrayWnd": "the taskbar",
          "Shell_SecondaryTrayWnd": "the taskbar"}


def _apps(hwnds) -> str:
    """'chrome.exe, explorer.exe x2'. Program names only: other windows' titles can be private."""
    n = Counter(win32.exe_of_pid(win32.pid_of(h)) or "?" for h in hwnds)
    return ", ".join(f"{e} x{k}" if k > 1 else e for e, k in sorted(n.items())) or "nothing"


@dataclass(eq=False)
class Table:
    hwnd: int
    exe: str
    title: str
    aspect: float
    slot: int | None = None        # None = not in the grid (you dragged it away)
    expected: Rect | None = None   # where it should be; anything else is a user move
    settle_until: float = 0.0
    moved_since: float = 0.0
    was_iconic: bool = False
    keep_shape: bool = False       # client wouldn't stretch to fill its slot: keep its own shape
    tuck: int = 0                  # px of the client's own title bar tucked up under the table above
    hang: bool = False             # top row under another screen: those px hang down instead
    target: Rect | None = None     # where we last asked it to go
    fit_check: bool = False        # check, once it settles, whether it accepted that size
    refused: tuple[int, int] | None = None   # size it stayed at last time, bigger than asked both ways
    number: int | None = None
    rng_hidden: bool = False
    badge: RngBadge | None = None
    zone_frame: ZoneFrame | None = None
    bet_marker: BetMarker | None = None
    detector: rng.ActionDetector = field(default_factory=rng.ActionDetector)
    mask_key: tuple | None = None
    mask: list[bool] | None = None


_VK_NAMES = {"space": 0x20, "pgup": 0x21, "pageup": 0x21, "pgdown": 0x22, "pagedown": 0x22, "end": 0x23,
             "home": 0x24, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "ins": 0x2D,
             "insert": 0x2D, "del": 0x2E, "delete": 0x2E, "`": 0xC0, "-": 0xBD, "=": 0xBB,
             "[": 0xDB, "]": 0xDD, ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF, "\\": 0xDC}


def parse_hotkey(spec: str) -> tuple[int, int] | None:
    """'Ctrl+Alt+T' -> (modifiers, virtual key). None if it can't be used."""
    if not spec:
        return None
    mods, vk = 0, 0
    for part in [p.strip() for p in spec.replace(" ", "").split("+") if p.strip()] or []:
        low = part.lower()
        if low in ("ctrl", "control"):
            mods |= win32.MOD_CONTROL
        elif low == "alt":
            mods |= win32.MOD_ALT
        elif low == "shift":
            mods |= win32.MOD_SHIFT
        elif low in ("win", "meta"):
            mods |= win32.MOD_WIN
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        elif low.startswith("f") and low[1:].isdigit() and 1 <= int(low[1:]) <= 24:
            vk = 0x6F + int(low[1:])
        elif low in _VK_NAMES:
            vk = _VK_NAMES[low]
        else:
            return None
    return (mods, vk) if vk else None


class _HotkeySink(QWidget):
    """Hidden native window that receives WM_HOTKEY and the wheel watcher's WM_INPUT."""

    def __init__(self, on_hotkey, on_wheel=None, on_hook_wheel=None) -> None:
        super().__init__(None, Qt.WindowType.Tool)
        self._on_hotkey = on_hotkey
        self._on_wheel = on_wheel
        self._on_hook_wheel = on_hook_wheel
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.winId()

    def nativeEvent(self, event_type, message):
        if bytes(event_type) == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == win32.WM_HOTKEY:
                self._on_hotkey(int(msg.wParam))
                return True, 0
            if msg.message == wheel.WM_APP_WHEEL and self._on_hook_wheel is not None:
                lp = int(msg.lParam) & 0xFFFFFFFF
                x, y = ctypes.c_int16(lp & 0xFFFF).value, ctypes.c_int16(lp >> 16).value
                self._on_hook_wheel(x, y, ctypes.c_int16(int(msg.wParam) & 0xFFFF).value)
                return True, 0
            if msg.message == wheel.WM_INPUT and self._on_wheel is not None:
                delta = wheel.WheelWatcher.wheel_delta(msg.lParam)
                if delta:
                    self._on_wheel(delta)
        return False, 0


class _Sampler(QThread):
    """Reads the action zones off the screen on a background thread.

    Each read waits ~10 ms on the compositor (it uses almost no CPU), so doing
    it here keeps the window and the badges smooth with many tables open.
    """

    sampled = Signal(object)   # [(hwnd, zone rect, frame), ...]

    def __init__(self) -> None:
        super().__init__()
        self._jobs: list[tuple[int, Rect]] = []
        self._lock = threading.Lock()
        self._stop = False
        self._suspended = False

    def set_jobs(self, jobs: list[tuple[int, Rect]]) -> None:
        with self._lock:
            self._jobs = jobs

    def set_suspended(self, on: bool) -> None:
        """Restricted mode: do not read the screen, even for a non-GG table."""
        with self._lock:
            self._suspended = on
            if on:
                self._jobs = []

    def run(self) -> None:
        while not self._stop:
            t0 = time.monotonic()
            with self._lock:
                jobs = [] if self._suspended else list(self._jobs)
            out = []
            for h, zr in jobs:
                try:
                    if gg.input_locked() or not win32.may_act(h):
                        continue   # never sample a GG window, or any window while GG is present
                    out.append((h, zr, win32.sample_luma(zr, rng.GRID_COLS, rng.GRID_ROWS)))
                except OSError:
                    pass
            if out:
                self.sampled.emit(out)
            time.sleep(max(0.03, 0.15 - (time.monotonic() - t0)))

    def stop(self) -> None:
        self._stop = True
        self.wait(1500)


class Engine(QObject):
    tables_changed = Signal()
    state_changed = Signal()
    pick_done = Signal(str)

    def __init__(self, cfg: dict) -> None:
        super().__init__()
        self.cfg = cfg
        self.tables: dict[int, Table] = {}
        self.slots: list[Rect] = []
        self.grid = (2, 2)
        self._zones: tuple[frozenset, list[int], list[int]] | None = None   # split mode: (box apps, box spots, other spots)
        self.work = Rect(0, 0, 1920, 1080)
        self.edit_mode = False
        self.picking = False
        self._pick_from = 0
        self._pick_deadline = 0.0
        self._first_scan = True
        self._last_fg = 0
        self._shown: set[int] = set()   # app windows up (not minimized) at the last scan
        self._down: set[int] = set()    # tables minimized at the last scan
        self.hotkey_errors: list[str] = []
        self._keep_shape_apps: set[str] = set()   # apps whose tables won't stretch to fill a slot
        self._tuck_apps: dict[str, int] = {}       # apps whose tables need their title bar tucked (px)
        self._min_sizes: dict[str, tuple[int, int]] = {}   # apps whose tables won't go smaller (px)
        self._took: dict[str, tuple[int, int]] = {}        # smallest width, height each app's tables took (px)
        self._min_work: Rect | None = None         # the screen those two were measured on
        self._hk = _HotkeySink(self._on_hotkey, self._on_wheel, self._on_hook_wheel)
        self._scan_timer = QTimer(self, interval=250, timeout=self.scan)
        self._follow_timer = QTimer(self, interval=40, timeout=self.follow)
        self._detect_timer = QTimer(self, interval=150, timeout=self.detect)
        self._roll_timer = QTimer(self, timeout=self.reroll_all)
        self._wheel = wheel.WheelWatcher()
        self._wheel_hook = wheel.HookProcess()
        self._wheel_logged = 0.0
        self._gg_restricted = ""   # non-empty: GG is present, or detection failed
        self._sampler = _Sampler()
        self._sampler.sampled.connect(self._on_sampled)

    @property
    def gg_restricted(self) -> str:
        """Why input features are off, or "" when the last GG check was clear."""
        return self._gg_restricted

    def set_gg_restricted(self, reason: str) -> bool:
        """Enter or leave restricted mode. ``reason`` is "" when GG is not running.

        Restricted mode turns off the mouse hook, raw-input wheel watch, global
        hotkeys, and screen sampling. Move/resize of windows that ``may_act``
        allows is unchanged. Returns True when the mode changed.
        A detection failure is a non-empty reason: the app must not stay in
        normal mode if the snapshot did not succeed.
        """
        reason = reason or ""
        if reason == self._gg_restricted:
            return False
        self._gg_restricted = reason
        gg.set_input_locked(bool(reason))
        if reason:
            log.info("GG restricted on (%s)", reason)
        else:
            log.info("GG restricted off")
        self._apply_input_features()
        self.state_changed.emit()
        return True

    # --- lifecycle -------------------------------------------------------------
    def start(self) -> None:
        self.apply_settings(relayout=False)
        self.scan()
        self._scan_timer.start()
        self._follow_timer.start()
        self._detect_timer.start()
        self._sampler.start()

    def shutdown(self) -> None:
        for tm in (self._scan_timer, self._follow_timer, self._detect_timer, self._roll_timer):
            tm.stop()
        self._sampler.stop()
        self._wheel.unregister()
        self._wheel_hook.stop()
        h = int(self._hk.winId())
        for i in (1, 2, 3):
            win32.unregister_hotkey(h, i)
        for t in self.tables.values():
            self._drop_overlays(t)

    def save(self) -> None:
        config.save(self.cfg)

    @property
    def paused(self) -> bool:
        return bool(self.cfg.get("paused"))

    def apply_settings(self, relayout: bool = True) -> None:
        """Call after changing cfg. Re-tiles if asked, refreshes overlays and hotkeys."""
        self._update_slots()
        if relayout:
            self.relayout()
        R = self.cfg["rng"]
        if R["enabled"] and R["trigger"] == "timer" and not self.paused:
            self._roll_timer.start(max(2, int(R["timer_seconds"])) * 1000)
        else:
            self._roll_timer.stop()
        for t in self.tables.values():
            if t.badge and t.number is not None:
                t.badge.set_text(self._fmt(t.number), flash=False)
        self._sync_overlays()
        self._apply_input_features()
        self.state_changed.emit()
        self.tables_changed.emit()

    def set_paused(self, paused: bool) -> None:
        self.cfg["paused"] = paused
        self.save()
        if paused:
            self.set_edit_mode(False)
        self.apply_settings(relayout=False)
        if not paused:
            self.tile_now()      # includes tables opened while paused

    def toggle_pause(self) -> None:
        self.set_paused(not self.paused)

    # --- geometry --------------------------------------------------------------
    def monitors(self) -> list[win32.Monitor]:
        return win32.monitors()

    def monitor(self) -> win32.Monitor:
        mons = win32.monitors()
        want = self.cfg["layout"].get("monitor") or ""
        for m in mons:
            if m.name == want:
                return m
        return mons[0]

    def _update_slots(self) -> bool:
        """Recompute the grid. Returns True if the spots changed (tables then need placing)."""
        L = self.cfg["layout"]
        ov = L.get("work_area")
        self.work = Rect(*ov) if ov else self.monitor().work
        if self.work != self._min_work:
            self._min_sizes.clear()    # measured on another screen, maybe at another scale
            self._took.clear()
            self._min_work = self.work
        in_grid = [t for t in self.tables.values() if t.slot is not None]
        zones = None
        if L["mode"] == "auto":
            grid = layout.auto_grid(len(in_grid), int(L.get("auto_start", 2)))
        elif L["mode"] == "split":
            S = L["split"]
            oc, bc, rows = (max(1, int(S[k])) for k in ("other_cols", "box_cols", "rows"))
            if S.get("other_auto"):
                oc = layout.split_auto_cols(sum(1 for t in in_grid if t.exe not in S["apps"]), rows, oc)
            grid = (oc + bc, rows)
            zones = (frozenset(S["apps"]), *layout.split_zones(oc, bc, rows, S["side"]))
        else:
            grid = (int(L["cols"]), int(L["rows"]))
        def floor(tables) -> tuple[int, int] | None:
            mins = [self._min_sizes[t.exe] for t in tables if t.exe in self._min_sizes]
            return (max(m[0] for m in mins), max(m[1] for m in mins)) if mins else None

        old, self.grid = self.grid, grid
        old_zones, self._zones = self._zones, zones
        old_slots = self.slots
        if zones:
            # The box and the other side are sized separately: each has its own table size.
            self.slots = layout.split_slots(
                self.work, oc, bc, rows, S["side"], aspect=L["aspect"], fit=L["fit"],
                table_width=L["table_width"], gap=L["gap"],
                min_box=floor(t for t in in_grid if t.exe in zones[0]),
                min_other=floor(t for t in in_grid if t.exe not in zones[0]))
        else:
            self.slots = layout.grid_slots(self.work, *grid, aspect=L["aspect"], fit=L["fit"],
                                           table_width=L["table_width"], align=L["align"], gap=L["gap"],
                                           min_size=floor(in_grid))
        if zones:
            if zones == old_zones:
                return self.slots != old_slots
            self._rezone(old_zones)
            return True
        if grid == old:
            return self.slots != old_slots
        self._remap(old, grid)
        return True

    def _zone(self, t: Table) -> list[int]:
        """Split mode: the spots this table may use, in the order they fill."""
        apps, box, other = self._zones
        return box if t.exe in apps else other

    def _cell(self, idx: int) -> tuple[int, int, int, int]:
        """(col, cols, row, rows) of a spot, counted within its own side in split mode."""
        cols, rows = self.grid
        row, col = divmod(idx, cols)
        if self._zones:
            box_cols = sorted({i % cols for i in self._zones[1]})
            side = box_cols if col in box_cols else [c for c in range(cols) if c not in box_cols]
            return side.index(col), len(side), row, rows
        return col, cols, row, rows

    def box_slots(self) -> list[int]:
        """Split mode: the spots kept for the box's site ([] in the other modes)."""
        return self._zones[1] if self._zones else []

    def _rezone(self, old_zones) -> None:
        """Split mode switched on or changed (the site, the side, the number of columns): every
        table goes to its own side. A table already on its side keeps its place there, the box's
        tables their spot in the box and the others their row and distance from the box, when
        that spot still exists. So columns coming and going beside the box never move the box's
        tables."""
        movers: list[Table] = []
        held: set[int] = set()
        for t in sorted((t for t in self.tables.values() if t.slot is not None and t.slot >= 0), key=lambda t: t.slot):
            new, zone = None, self._zone(t)
            if old_zones:
                is_box = zone is self._zones[1]
                was = old_zones[1] if is_box else old_zones[2]
                if t.slot in was and was.index(t.slot) < len(zone) and (not is_box or len(was) == len(zone)):
                    new = zone[was.index(t.slot)]
            if new is not None and new not in held:
                t.slot = new
                held.add(new)
            else:
                t.slot = -2           # placeholder: not counted as using a spot
                movers.append(t)
        for t in movers:
            t.slot = None
            t.slot = self._free_index(t)

    def _remap(self, old: tuple[int, int], new: tuple[int, int]) -> None:
        """Grid changed shape: keep each table in the same row and column when that spot
        still exists, and move the rest into the first free spots."""
        (oc, orows), (nc, nr) = old, new
        homeless: list[Table] = []
        held: set[int] = set()
        for t in sorted((t for t in self.tables.values() if t.slot is not None and t.slot >= 0), key=lambda t: t.slot):
            r, c = divmod(t.slot, oc)
            if t.slot < oc * orows and r < nr and c < nc and r * nc + c not in held:
                t.slot = r * nc + c
                held.add(t.slot)
            else:
                t.slot = -2           # placeholder: not counted as using a spot
                homeless.append(t)
        for t in homeless:
            t.slot = None
            t.slot = self._free_index(t)

    def _place_all(self) -> None:
        if self.cfg["tiling"]["enabled"] and not self.paused:
            for t in self.tables.values():
                if t.slot is not None:
                    self._place(t)

    # --- table discovery -------------------------------------------------------
    def _find_tables(self) -> dict[int, tuple[str, str, Rect | None]]:
        apps, sites_cfg = self.cfg["apps"], self.cfg["sites"]
        out: dict[int, tuple[str, str, Rect | None]] = {}
        for h in win32.enum_windows():
            if not win32.is_visible(h) or win32.owner(h):
                continue
            pid = win32.pid_of(h)
            if pid == win32.OWN_PID or not win32.may_act(h):
                continue   # GG windows are not read and not adopted, even if settings name them
            exe = win32.exe_of_pid(pid)
            if not exe or not sites.app_enabled(exe, apps):
                continue
            if win32.exstyle(h) & win32.WS_EX_TOOLWINDOW:
                continue
            title = win32.title(h)
            ignore = (sites_cfg.get(exe) or {}).get("ignore", [])
            if any(s and s.lower() in title.lower() for s in ignore):
                continue
            if h in self.tables:
                if sites.still_a_table(exe, title):      # e.g. a table window reused as a replayer
                    out[h] = (exe, title, None)          # known table: keep it even while minimised
                continue
            if win32.is_iconic(h) or win32.is_cloaked(h):
                continue
            vr = win32.visible_rect(h)
            if sites.is_table(sites.WindowFacts(h, exe, title, vr.w, vr.h), sites_cfg.get(exe)):
                out[h] = (exe, title, vr)
        return out

    def scan(self) -> None:
        try:
            win32.process_names()
        except OSError:
            if not self._gg_restricted:
                log.exception("process list unavailable; not moving any window")
            return
        if self.picking:
            self._check_pick()
        fg, fg_before = win32.foreground(), self._last_fg
        if fg != self._last_fg:
            self._last_fg = fg
            self._restack_tucked(fg)
        found = self._find_tables()
        T = self.cfg["tiling"]
        tiling = T["enabled"] and not self.paused
        removed = [h for h in self.tables if h not in found]
        for h in removed:
            self._drop_overlays(self.tables.pop(h))
        new: list[Table] = []
        for h, (exe, title, vr) in found.items():
            t = self.tables.get(h)
            if t:
                t.title = title
                continue
            vr = vr or win32.visible_rect(h)
            t = Table(h, exe, title, aspect=min(2.0, max(1.0, vr.w / max(1, vr.h))))
            t.keep_shape = exe in self._keep_shape_apps
            t.tuck = self._tuck_apps.get(exe, 0)
            t.expected = vr
            self.tables[h] = t
            new.append(t)
            log.info("table found: %s %r", exe, title)
            Wh = self.cfg.get("wheel", {})
            if (not self._gg_restricted and exe in Wh.get("hook_apps", []) and Wh.get("enabled")
                    and not self.paused):
                QTimer.singleShot(1500, self._maybe_start_wheel_hook)

        if new or removed:
            first = self._first_scan
            if tiling:
                adding = new if (T["auto_tile_new"] or first) else []
                for t in adding:
                    t.slot = -1                  # counted while sizing an auto grid
                grid_changed = self._update_slots()
                for t in sorted(adding, key=lambda x: (x.expected.y, x.expected.x) if x.expected else (0, 0)):
                    t.slot = None
                    t.slot = self._pick_slot(t, nearest=first)
                if grid_changed:
                    self._place_all()            # e.g. 3x2 -> 4x2 when the 7th table opens
                elif removed and T["fill_gaps"]:
                    self.relayout(compact=True)
                else:
                    for t in adding:
                        self._place(t)
            self._sync_overlays()
            self.tables_changed.emit()
        self._watch_minimize(fg_before, fg)
        self._first_scan = False
        if tiling:
            self._check_drift()

    def _watch_minimize(self, fg_before: int, fg: int) -> None:
        """Log when tables get minimized, with what else went down at the same moment.
        Everything at once is Windows' "show desktop" (Win+D, Win+M, a three-finger swipe
        down); only the tables, with other windows still up, is something else."""
        shown = {h for h in win32.enum_windows()
                 if win32.is_visible(h) and not win32.owner(h) and not win32.is_iconic(h)}
        down = {h for h in self.tables if win32.is_iconic(h)}
        newly = [self.tables[h] for h in down - self._down]
        if newly and not self._first_scan:
            def app_window(h: int) -> bool:   # an ordinary program window: not a table, ours, GG, or the shell
                if h in self.tables or win32.pid_of(h) == win32.OWN_PID or not win32.may_act(h):
                    return False
                return bool(win32.title(h) and not win32.exstyle(h) & win32.WS_EX_TOOLWINDOW
                            and not win32.is_cloaked(h) and win32.class_name(h) not in _SHELL)
            with_them = [h for h in self._shown - shown if win32.is_window(h) and win32.is_iconic(h) and app_window(h)]
            still_up = [h for h in shown if app_window(h)]
            log.info("minimized: %d table(s) %s | other windows minimized with them: %s | still up: %s | "
                     "in front before: %s, now: %s", len(newly), ", ".join(repr(t.title[:28]) for t in newly),
                     _apps(with_them), _apps(still_up), self._who(fg_before), self._who(fg))
        self._shown, self._down = shown, down

    def _who(self, h: int) -> str:
        if not h:
            return "nothing"
        if win32.pid_of(h) != win32.OWN_PID and not win32.may_act(h):
            return "skipped"
        t = self.tables.get(h)
        if t is not None:
            return f"table {t.title[:28]!r}"
        return _SHELL.get(win32.class_name(h)) or _apps([h])

    def _used(self, exclude: Table | None = None) -> set[int]:
        return {t.slot for t in self.tables.values() if t.slot is not None and t is not exclude and t.slot >= 0}

    def _free_index(self, t: Table) -> int:
        """The next spot for this table: the first free one (past the last spot = stacked).
        In split mode, the next one on its own side."""
        if self._zones:
            taken = [o.slot for o in self.tables.values() if o is not t and o.slot is not None and o.slot >= 0]
            return layout.zone_spot(self._zone(t), taken)
        used, i = self._used(t), 0
        while i in used:
            i += 1
        return i

    def _pick_slot(self, t: Table, nearest: bool) -> int:
        if nearest and self.slots and t.expected:
            idx = layout.nearest_slot(self.slots, *t.expected.center)
            mine = not self._zones or idx in self._zone(t)
            if mine and idx not in self._used(t) and self.work.contains(*t.expected.center):
                return idx
        return self._free_index(t)

    # --- tiling ----------------------------------------------------------------
    def relayout(self, compact: bool = False) -> None:
        self._update_slots()
        if compact:
            grid_tables = sorted((t for t in self.tables.values() if t.slot is not None), key=lambda t: t.slot)
            if self._zones:
                for order in self._zones[1:]:     # each side closes its own gaps
                    for i, t in enumerate(t for t in grid_tables if self._zone(t) is order):
                        t.slot = order[i % len(order)]
            else:
                for i, t in enumerate(grid_tables):
                    t.slot = i
        self._place_all()

    def tile_now(self) -> None:
        """Put every table (including ones you dragged away) back into the grid."""
        if self.paused:
            self.set_paused(False)
        for t in sorted(self.tables.values(), key=lambda x: x.hwnd):
            if t.slot is None:
                t.slot = -1
        for t in self.tables.values():
            if t.slot == -1:
                t.slot = None
                t.slot = self._free_index(t)
        self.relayout(compact=self.cfg["tiling"]["fill_gaps"])
        self.tables_changed.emit()

    def _place(self, t: Table) -> None:
        if not win32.may_act(t.hwnd):
            return
        if not self.slots or t.slot is None or win32.is_iconic(t.hwnd):
            return
        bleed = layout.SEAM_BLEED if int(self.cfg["layout"]["gap"]) <= 0 else 0
        idx = t.slot % len(self.slots)
        slot = self.slots[idx]
        target = layout.fit_in_slot(slot, t.aspect, bleed, self.work, fill=not t.keep_shape)
        bar = Rect(target.x, slot.y - t.tuck, target.w, t.tuck)
        t.hang = bool(t.tuck and bar.y < self.work.y and any(m.bounds.intersects(bar) for m in win32.monitors()))
        if t.hang:
            # Top row under another screen: up there the bar is covered by whatever is on
            # that screen, and it's the only handle for dragging the table. Keep it on this
            # screen, full size, with the extra height down behind the table below.
            target = layout.hang_down(target, t.tuck, self.work.bottom)
        elif t.tuck:
            # Full width; the client's extra height (its own title bar) goes up under the
            # table above, so the playing area fills the slot exactly. (IntuitiveTables does
            # the same with BetMGM/Party tables.)
            top = slot.y - t.tuck
            target = Rect(target.x, top, target.w, min(target.h + t.tuck, self.work.bottom - top))
        elif t.keep_shape:
            col, cols, row, rows = self._cell(idx)
            target = layout.toward_centre(target, slot, col, cols, row, rows, bleed)
        win32.move_visible(t.hwnd, target)
        if t.tuck:
            self._restack_tucked(win32.foreground())
        t.expected = t.target = target
        t.fit_check = not t.keep_shape and not t.tuck
        t.settle_until = time.monotonic() + SETTLE_S
        t.moved_since = 0.0
        t.detector.reset()

    def _restack_tucked(self, fg: int) -> None:
        """A table with a tucked title bar sits behind the table above it, so the bar never
        covers that table's buttons, and a hanging one behind the table below it. Only while
        you're not on that table itself."""
        if not self.slots or self.paused:
            return
        cols = self.grid[0]
        by_slot = {t.slot % len(self.slots): t for t in self.tables.values() if t.slot is not None}
        for t in self.tables.values():
            if not t.tuck or t.slot is None or t.hwnd == fg:
                continue
            idx = t.slot % len(self.slots)
            other = by_slot.get(idx + cols if t.hang else idx - cols)
            if t.hang and other is not None and other.tuck:
                continue   # the table below already goes behind this one: both can't
            if other is not None and not win32.is_iconic(other.hwnd):
                win32.put_behind(t.hwnd, other.hwnd)

    def _check_drift(self) -> None:
        now = time.monotonic()
        mouse_down = win32.lbutton_down()
        for t in list(self.tables.values()):
            h = t.hwnd
            if win32.is_iconic(h):
                t.was_iconic = True
                continue
            vr = win32.visible_rect(h)
            if t.was_iconic:
                t.was_iconic = False
                self._place(t) if t.slot is not None else None
                continue
            if now < t.settle_until or t.expected is None:
                t.expected = vr
                continue
            if t.fit_check:
                t.fit_check = False
                tg = t.target
                if tg and t.slot is not None and vr.w > tg.w + 8 and vr.h > tg.h + 8:
                    # Bigger both ways. Either it won't go that small, or it was busy and kept
                    # its own size this once. Ask again: only the same answer twice counts as a minimum.
                    r = t.refused
                    t.refused = (vr.w, vr.h)
                    if not r or abs(vr.w - r[0]) > 8 or abs(vr.h - r[1]) > 8:
                        self._place(t)
                        continue
                    t.refused = None
                    took = self._took.get(t.exe)
                    if took and (took[0] < vr.w - 8 or took[1] < vr.h - 8):
                        # Its tables have already taken a smaller size here, so this isn't a
                        # minimum. Leave this one be and don't grow every spot to match it.
                        log.info("%s table stays %dx%d for a %dx%d spot; its tables have taken %dx%d, "
                                 "so the spots stay as they are", t.exe, vr.w, vr.h, tg.w, tg.h, *took)
                        continue
                    # Make every spot at least that big, overlapping evenly if they don't all fit,
                    # instead of this table spilling over its neighbour and off the screen.
                    mw, mh = self._min_sizes.get(t.exe, (0, 0))
                    self._min_sizes[t.exe] = (max(mw, vr.w), max(mh, vr.h))
                    log.info("%s tables won't go below %dx%d (asked for %dx%d twice): spots grow to fit",
                             t.exe, vr.w, vr.h, tg.w, tg.h)
                    self._update_slots()
                    self._place_all()
                    continue
                t.refused = None
                if tg and t.slot is not None and abs(vr.w - tg.w) <= 8 and abs(vr.h - tg.h) <= 8:
                    took = self._took.get(t.exe, (vr.w, vr.h))
                    self._took[t.exe] = (min(took[0], vr.w), min(took[1], vr.h))
                if tg and t.slot is not None and abs(vr.w - tg.w) <= 8 and tg.h + 8 < vr.h <= tg.h + 80:
                    # Took the full width but insists on a bit more height (its own title bar,
                    # e.g. BetMGM 965x731 for 965x697): tuck that bar up under the table above.
                    t.tuck = vr.h - tg.h
                    self._tuck_apps[t.exe] = t.tuck
                    log.info("%s tables: tucking a %d px title bar (%dx%d for a %dx%d slot)",
                             t.exe, t.tuck, vr.w, vr.h, tg.w, tg.h)
                    self._place(t)
                    continue
                if tg and t.slot is not None and (vr.w > tg.w + 8 or vr.h > tg.h + 8):
                    # It grew past its slot to keep its own shape: shrink it to fit instead.
                    log.info("%s keeps its own shape (%dx%d for a %dx%d slot)", t.exe, vr.w, vr.h, tg.w, tg.h)
                    t.keep_shape = True
                    self._keep_shape_apps.add(t.exe)
                    t.aspect = min(2.0, max(1.0, vr.w / max(1, vr.h)))
                    self._place(t)
                    continue
            e = t.expected
            moved = vr.moved_from(e, MOVE_TOL) or abs(vr.w - e.w) > 10 or abs(vr.h - e.h) > 10
            if not moved or mouse_down:
                t.moved_since = 0.0
                continue
            if not t.moved_since:
                t.moved_since = now
                continue
            if now - t.moved_since >= DROP_DELAY_S:
                t.moved_since = 0.0
                self._dropped(t, vr)

    def _dropped(self, t: Table, vr: Rect) -> None:
        """You let go of a table you were dragging."""
        cx, cy = vr.center
        was_in = t.slot is not None
        if not self.work.contains(cx, cy) or not self.slots:
            t.slot = None                       # parked elsewhere: leave it alone
            t.expected = vr
            if was_in and self._update_slots():  # auto grid may shrink
                self._place_all()
            self.tables_changed.emit()
            return
        if not self.cfg["tiling"]["drag_swap"]:
            if was_in:
                self._place(t)
            else:
                t.expected = vr
            return
        idx = layout.nearest_slot(self.slots, cx, cy)
        if self._zones and idx not in self._zone(t):
            # Split mode: that spot is on the other side. Back to where it came from.
            if not was_in:
                t.slot = self._free_index(t)
            self._place(t)
            self.tables_changed.emit()
            return
        other = next((o for o in self.tables.values() if o is not t and o.slot == idx), None)
        if other is not None:
            other.slot = t.slot if was_in else None
            if other.slot is None:
                other.slot = self._free_index(other)
        t.slot = idx
        if not was_in and self._update_slots():  # auto grid may grow
            self._place_all()
        else:
            self._place(t)
            if other is not None:
                self._place(other)
        self.tables_changed.emit()

    # --- RNG overlays ----------------------------------------------------------
    def _fmt(self, n: int) -> str:
        R = self.cfg["rng"]
        return rng.fmt(n, int(R["max"]), bool(R["leading_zero"]))

    def _new_number(self) -> int:
        R = self.cfg["rng"]
        return rng.roll(int(R["min"]), int(R["max"]))

    def _drop_overlays(self, t: Table) -> None:
        for w in (t.badge, t.zone_frame, t.bet_marker):
            if w is not None:
                w.close()
                w.deleteLater()
        t.badge = t.zone_frame = t.bet_marker = None

    def _sync_overlays(self) -> None:
        R = self.cfg["rng"]
        on = R["enabled"] and not self.paused
        for t in self.tables.values():
            if not win32.may_act(t.hwnd):
                self._drop_overlays(t)
                continue
            want = on and not t.rng_hidden and sites.rng_on(t.exe, self.cfg["sites"])
            if want and t.badge is None:
                b = RngBadge(t.hwnd)
                b.clicked.connect(self.reroll)
                b.dropped.connect(self._badge_dropped)
                b.reset_requested.connect(self._reset_badge_pos)
                b.hide_requested.connect(self._hide_badge)
                t.number = self._new_number()
                b.set_text(self._fmt(t.number), flash=False)
                t.badge = b
                b.attach()
            elif not want and t.badge is not None:
                t.badge.close()
                t.badge.deleteLater()
                t.badge = None
            if t.badge is not None:
                t.badge.show_label = bool(R["show_label"])
                t.badge.editing = self.edit_mode
                t.badge.update()
            Wh = self.cfg.get("wheel", {})
            want_bet = (self.edit_mode and not self.paused and bool(Wh.get("enabled"))
                        and t.exe in Wh.get("apps", []))
            if want_bet and t.bet_marker is None:
                m = BetMarker(t.hwnd)
                m.dropped.connect(self._bet_marker_dropped)
                t.bet_marker = m
                m.attach()
            elif not want_bet and t.bet_marker is not None:
                t.bet_marker.close()
                t.bet_marker.deleteLater()
                t.bet_marker = None
            want_zone = want and self.edit_mode
            if want_zone and t.zone_frame is None:
                z = ZoneFrame(t.hwnd)
                z.changed.connect(self._zone_changed)
                t.zone_frame = z
                z.attach()
            elif not want_zone and t.zone_frame is not None:
                t.zone_frame.close()
                t.zone_frame.deleteLater()
                t.zone_frame = None
        self.follow()

    def _zone_rect(self, t: Table, cr: Rect) -> Rect:
        zx, zy, zw, zh = sites.zone(t.exe, self.cfg["sites"])
        return Rect(round(cr.x + zx * cr.w), round(cr.y + zy * cr.h), max(8, round(zw * cr.w)), max(4, round(zh * cr.h)))

    def follow(self) -> None:
        size = max(0.4, float(self.cfg["rng"]["size"]) / 100)
        for t in self.tables.values():
            if (t.badge is None and t.zone_frame is None and t.bet_marker is None) or win32.is_iconic(t.hwnd):
                continue
            cr = win32.client_rect(t.hwnd)
            if cr.w < 50 or cr.h < 50:
                continue
            if t.badge is not None:
                s = cr.w / 965 * size
                bw, bh = round(BASE_W * s), round(BASE_H * s)
                px, py = sites.rng_pos(t.exe, self.cfg["sites"])
                t.badge.set_geom(round(cr.x + px * cr.w - bw / 2), round(cr.y + py * cr.h - bh / 2), bw, bh)
            if t.zone_frame is not None:
                zr = self._zone_rect(t, cr)
                t.zone_frame.set_geom(zr.x, zr.y, zr.w, zr.h)
            if t.bet_marker is not None:
                fx, fy = sites.bet_pos(t.exe, self.cfg["sites"])
                s = BetMarker.SIZE
                t.bet_marker.set_geom(round(cr.x + fx * cr.w - s / 2), round(cr.y + fy * cr.h - s / 2), s, s)

    def reroll(self, hwnd: int) -> None:
        t = self.tables.get(hwnd)
        if t is None or t.badge is None:
            return
        t.number = self._new_number()
        t.badge.set_text(self._fmt(t.number))

    def reroll_all(self) -> None:
        for h in list(self.tables):
            self.reroll(h)

    def _site(self, exe: str) -> dict:
        return self.cfg["sites"].setdefault(exe, {})

    def _badge_dropped(self, hwnd: int, cx: int, cy: int) -> None:
        t = self.tables.get(hwnd)
        if t is None:
            return
        cr = win32.client_rect(hwnd)
        rx = min(1.0, max(0.0, (cx - cr.x) / max(1, cr.w)))
        ry = min(1.0, max(0.0, (cy - cr.y) / max(1, cr.h)))
        self._site(t.exe)["rng_pos"] = [round(rx, 4), round(ry, 4)]
        self.save()
        self._refresh_site_overlays(t.exe)

    def _bet_marker_dropped(self, hwnd: int, cx: int, cy: int) -> None:
        t = self.tables.get(hwnd)
        if t is None:
            return
        cr = win32.client_rect(hwnd)
        fx = min(1.0, max(0.0, (cx - cr.x) / max(1, cr.w)))
        fy = min(1.0, max(0.0, (cy - cr.y) / max(1, cr.h)))
        self._site(t.exe)["bet_pos"] = [round(fx, 4), round(fy, 4)]
        self.save()
        self._refresh_site_overlays(t.exe)

    def _on_hook_wheel(self, x: int, y: int, delta: int) -> None:
        try:
            self.route_wheel(x, y, (delta & 0xFFFF) << 16, via_hook=True)
        except Exception:
            log.exception("wheel (hook) routing failed")

    def _on_wheel(self, delta: int) -> None:
        x, y = win32.cursor_pos()
        try:
            self.route_wheel(x, y, (delta & 0xFFFF) << 16)
        except Exception:
            log.exception("wheel routing failed")

    def _maybe_start_wheel_hook(self) -> None:
        """Start the FanDuel hook only if restricted mode has not turned input off."""
        if self._gg_restricted or self.paused or not (self.cfg.get("wheel") or {}).get("enabled"):
            self._wheel_hook.stop()
            return
        if (self.cfg.get("wheel") or {}).get("hook_apps"):
            self._wheel_hook.start(int(self._hk.winId()))

    def _apply_input_features(self) -> None:
        """Hotkeys, the wheel hook, raw input, and screen sampling. All off in restricted mode."""
        self._sampler.set_suspended(bool(self._gg_restricted))
        self._register_hotkeys()
        if self._gg_restricted or self.paused:
            self._wheel.unregister()
            self._wheel_hook.stop()
            return
        Wh = self.cfg.get("wheel", {})
        if Wh.get("enabled"):
            self._wheel.register(int(self._hk.winId()))
            if Wh.get("hook_apps") and not self._wheel_hook.running:
                self._wheel_hook.start(int(self._hk.winId()))
        else:
            self._wheel.unregister()
            self._wheel_hook.stop()

    def route_wheel(self, x: int, y: int, mouse_data: int, via_hook: bool = False) -> bool:
        """For each wheel turn: True = a copy was passed to that table's bet box.
        Apps in hook_apps are handled from the hook (their turns never reach raw input);
        the rest from raw input, so no turn is handled twice."""
        if self._gg_restricted:
            return False
        Wh = self.cfg.get("wheel", {})
        if self.paused or not Wh.get("enabled"):
            return False
        root = win32.root_at(x, y)
        if root and not win32.may_act(root):
            return False   # do not read or message a GG window under the pointer
        t = (self.tables.get(root) or self.tables.get(win32.owner(root))) if root else None
        now = time.monotonic()
        if now - self._wheel_logged > 2.0:      # one line per scroll burst, for troubleshooting
            self._wheel_logged = now
            log.info("wheel at %s,%s over %s %r class=%s owner=%s -> %s", x, y,
                     win32.exe_of_pid(win32.pid_of(root)) if root else "-", win32.title(root)[:30] if root else "",
                     win32.class_name(root) if root else "", win32.owner(root) if root else 0,
                     f"table {t.exe} {t.title[:25]!r}" if t else "not a table")
        if t is None or t.exe not in Wh.get("apps", []) or win32.is_iconic(t.hwnd):
            return False
        if (t.exe in Wh.get("hook_apps", [])) != via_hook:
            return False
        cr = win32.client_rect(t.hwnd)
        fx, fy = sites.bet_pos(t.exe, self.cfg["sites"])
        bx, by = round(cr.x + fx * cr.w), round(cr.y + fy * cr.h)
        if abs(x - bx) <= 0.07 * cr.w and abs(y - by) <= 0.04 * cr.h:
            return False                        # already on the bet box: the client handles it
        if via_hook:
            wheel.send_wheel_plain(t.hwnd, bx, by, mouse_data)
        else:
            wheel.send_wheel(t.hwnd, bx, by, mouse_data, x, y)
        return True

    def _reset_badge_pos(self, hwnd: int) -> None:
        t = self.tables.get(hwnd)
        if t is not None:
            self._site(t.exe).pop("rng_pos", None)
            self.save()
            self._refresh_site_overlays(t.exe)

    def reset_positions(self) -> None:
        for s in self.cfg["sites"].values():
            s.pop("rng_pos", None)
            s.pop("zone", None)
            s.pop("bet_pos", None)
        self.save()
        for t in self.tables.values():
            self._refresh_site_overlays(t.exe)

    def _hide_badge(self, hwnd: int) -> None:
        t = self.tables.get(hwnd)
        if t is not None:
            t.rng_hidden = True
            self._sync_overlays()

    def _zone_changed(self, hwnd: int, x: int, y: int, w: int, h: int) -> None:
        t = self.tables.get(hwnd)
        if t is None:
            return
        cr = win32.client_rect(hwnd)
        cw, ch = max(1, cr.w), max(1, cr.h)
        self._site(t.exe)["zone"] = [round((x - cr.x) / cw, 4), round((y - cr.y) / ch, 4), round(w / cw, 4), round(h / ch, 4)]
        self.save()
        self._refresh_site_overlays(t.exe)

    def _refresh_site_overlays(self, exe: str) -> None:
        for t in self.tables.values():
            if t.exe == exe:
                for w in (t.badge, t.zone_frame, t.bet_marker):
                    if w is not None:
                        w._geom = None
                t.detector.reset()
                t.mask_key = None
        self.follow()

    def set_edit_mode(self, on: bool) -> None:
        self.edit_mode = on
        for t in self.tables.values():
            t.rng_hidden = False if on else t.rng_hidden
            t.detector.reset()
        self._sync_overlays()
        self.state_changed.emit()

    # --- "your turn" detection -------------------------------------------------
    def _zone_visible(self, t: Table, zr: Rect) -> bool:
        """True if nothing else (another table, a browser...) covers the zone."""
        cx, cy = zr.center
        for x, y in ((cx, cy), (zr.x + 3, cy), (zr.right - 3, cy)):
            root = win32.root_at(x, y)
            if root == t.hwnd or not root:
                continue
            if win32.owner(root) == t.hwnd or win32.pid_of(root) == win32.OWN_PID:
                continue  # our badge, or a HUD the table owns
            if win32.exstyle(root) & win32.WS_EX_LAYERED and win32.owner(root):
                continue  # some other HUD overlay
            return False
        return True

    def _mask_for(self, t: Table, zr: Rect) -> list[bool] | None:
        g = t.badge._geom if t.badge is not None else None
        key = (zr, g)
        if key == t.mask_key:
            return t.mask
        mask = None
        if g is not None:
            b = Rect(*g)
            cols, rows = rng.GRID_COLS, rng.GRID_ROWS
            cw, ch = zr.w / cols, zr.h / rows
            mask = [Rect(zr.x + int(c * cw), zr.y + int(r * ch), math.ceil(cw), math.ceil(ch)).intersects(b)
                    for r in range(rows) for c in range(cols)]
            if not any(mask):
                mask = None
        t.mask_key, t.mask = key, mask
        return mask

    def _detecting(self) -> bool:
        R = self.cfg["rng"]
        return (not self._gg_restricted and not self.paused and R["enabled"]
                and R["trigger"] == "action" and not self.edit_mode)

    def detect(self) -> None:
        """Decide which zones the sampler should read next."""
        jobs: list[tuple[int, Rect]] = []
        if self._detecting():
            for t in self.tables.values():
                if t.badge is None or win32.is_iconic(t.hwnd):
                    t.detector.reset()
                    continue
                cr = win32.client_rect(t.hwnd)
                if cr.w < 50:
                    continue
                zr = self._zone_rect(t, cr)
                if self._zone_visible(t, zr):
                    jobs.append((t.hwnd, zr))
                else:
                    t.detector.reset()
        self._sampler.set_jobs(jobs)

    def _on_sampled(self, results) -> None:
        if not self._detecting():
            return
        cur = win32.cursor_pos()
        for h, zr, frame in results:
            t = self.tables.get(h)
            if t is None or t.badge is None:
                continue
            inside = Rect(zr.x - 8, zr.y - 8, zr.w + 16, zr.h + 16).contains(*cur)
            if t.detector.feed(frame, self._mask_for(t, zr), inside):
                log.debug("auto roll: %s", t.title)
                self.reroll(h)

    # --- poker apps ------------------------------------------------------------
    def running_apps(self) -> list[dict]:
        """Apps with normal windows open right now, plus any you've ticked."""
        apps = self.cfg["apps"]
        seen: dict[str, dict] = {}
        for h in win32.enum_windows():
            if not win32.is_visible(h) or win32.owner(h):
                continue
            pid = win32.pid_of(h)
            if pid == win32.OWN_PID or not win32.may_act(h):
                continue   # don't read a GG window's title to list it
            if win32.exstyle(h) & win32.WS_EX_TOOLWINDOW or win32.is_cloaked(h) or not win32.title(h):
                continue
            exe = win32.exe_of_pid(pid)
            if not exe or exe in NOT_APPS or gg.blocked_exe(exe):
                continue
            seen.setdefault(exe, {"exe": exe, "windows": 0})["windows"] += 1
        for exe in apps:
            if gg.blocked_exe(exe):
                continue
            seen.setdefault(exe, {"exe": exe, "windows": 0})
        for exe, d in seen.items():
            d["name"] = sites.app_name(exe, apps)
            d["enabled"] = sites.app_enabled(exe, apps)
            d["rng"] = sites.rng_on(exe, self.cfg["sites"])
            d["known"] = exe in sites.KNOWN_APPS
            d["tables"] = sum(1 for t in self.tables.values() if t.exe == exe)
        return sorted(seen.values(), key=lambda d: (not d["enabled"], not d["known"], d["name"].lower()))

    def set_app_enabled(self, exe: str, on: bool) -> None:
        if gg.blocked_exe(exe):
            log.info("not enabling %s: GG processes are never managed", exe)
            return
        entry = self.cfg["apps"].setdefault(exe, {})
        entry["enabled"] = on
        entry.setdefault("name", sites.app_name(exe, self.cfg["apps"]))
        self.save()
        self.scan()

    def set_site_rng(self, exe: str, on: bool) -> None:
        self._site(exe)["rng"] = on
        self.save()
        self._sync_overlays()

    def ignore_table(self, hwnd: int) -> None:
        t = self.tables.get(hwnd)
        if t is None:
            return
        ign = self._site(t.exe).setdefault("ignore", [])
        if t.title and t.title not in ign:
            ign.append(t.title)
        self.save()
        self.scan()

    def start_pick(self) -> None:
        self.picking = True
        self._pick_from = win32.foreground()
        self._pick_deadline = time.monotonic() + 30
        self.state_changed.emit()

    def cancel_pick(self) -> None:
        self.picking = False
        self.state_changed.emit()

    def _check_pick(self) -> None:
        if time.monotonic() > self._pick_deadline:
            self.cancel_pick()
            self.pick_done.emit("")
            return
        fg = win32.foreground()
        if not fg or fg == self._pick_from or win32.pid_of(fg) == win32.OWN_PID:
            return
        exe = win32.exe_of_pid(win32.pid_of(fg))
        if not exe or exe in NOT_APPS or gg.blocked_exe(exe):
            return
        self.picking = False
        self.set_app_enabled(exe, True)
        self.state_changed.emit()
        self.pick_done.emit(exe)

    # --- hotkeys ---------------------------------------------------------------
    def _register_hotkeys(self) -> None:
        h = int(self._hk.winId())
        self.hotkey_errors = []
        for i, key in ((1, "tile"), (2, "reroll"), (3, "pause")):
            win32.unregister_hotkey(h, i)
            if self._gg_restricted:
                continue
            spec = parse_hotkey(self.cfg["hotkeys"].get(key, ""))
            if spec and not win32.register_hotkey(h, i, *spec):
                self.hotkey_errors.append(key)

    def _on_hotkey(self, hk_id: int) -> None:
        if self._gg_restricted:
            return
        action = {1: self.tile_now, 2: self.reroll_all, 3: self.toggle_pause}.get(hk_id)
        if action:
            action()
