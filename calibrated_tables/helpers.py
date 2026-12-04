"""Opt-in helpers that press specific pop-up buttons in a poker client for you.

Every helper is OFF until you switch it on (Poker apps page). Each one only acts on
one exactly-described pop-up, never on anything at a table you play from, and logs
every press to log.txt.

They run on their own thread: reading a client's buttons takes a few ms per window
and must never slow down tiling or the RNG.
"""
from __future__ import annotations

import logging
import os
import time

from PySide6.QtCore import QThread, Signal

from . import gg, uia, win32

log = logging.getLogger(__name__)

FANDUEL_APPS = {"pokerclient.exe"}
if os.environ.get("CT_TEST_FD_EXE"):          # tests/manual/helper_check.py: treat the fake pop-up's exe as FanDuel
    FANDUEL_APPS = FANDUEL_APPS | {os.environ["CT_TEST_FD_EXE"].lower()}


def find_stay_logged_in(exes: set[str]) -> list[tuple[int, "uia.El"]]:
    """FanDuel's 30-minute "Stay Logged In" reminder: its own small window
    (about 500 x 222, a plain Qt window rather than a table or the lobby) holding
    exactly one button. Returns (window, button) pairs."""
    found = []
    for h in win32.enum_windows():
        if not win32.is_visible(h) or win32.owner(h) or win32.is_iconic(h):
            continue
        if win32.exe_of_pid(win32.pid_of(h)) not in exes or not win32.may_act(h):
            continue
        cls, title = win32.class_name(h), win32.title(h)
        if not cls.startswith("Qt") or "|" in title:
            continue   # tables have "|" in the title; the lobby is ruled out by its size below
        r = win32.visible_rect(h)
        if not (380 <= r.w <= 700 and 150 <= r.h <= 340):
            continue
        els = uia.snapshot(h)
        buttons = [e for e in els if e.aid.split(".")[-1] == "buttonLoader" and e.visible and e.enabled]
        if len(buttons) == 1 and len(els) <= 6:
            found.append((h, buttons[0]))
    return found


# FanDuel's buy-in box (No Limit Hold'em / balance / Buy-in slider / Advanced options /
# Cashier, Play): a ~500 x 590 window owned by the table. Its slider and buttons are
# readable; the two tick boxes aren't, so they're found by position (fractions of the
# box, measured on a captured box) and their state is read from their colour.
BUYIN_SLIDER_Y = 0.474                     # the slider track
BUYIN_TICKS = ((0.080, 0.707),             # Remember my buy-in for this table
               (0.080, 0.767))             # Auto Top-up is enabled for this table
BUYIN_PLAY = (0.609, 0.939)                # where Play should be (sanity check)
BUYIN_EXPANDED_H = 590                     # box height with "Advanced options" open (captured)


def find_buyin(exes: set[str]) -> list[tuple[int, "uia.El", "uia.El"]]:
    """Open buy-in boxes: (window, slider, Play button)."""
    found = []
    for h in win32.enum_windows():
        own = win32.owner(h)
        if not own or not win32.is_visible(h) or win32.is_iconic(h):
            continue
        if win32.exe_of_pid(win32.pid_of(h)) not in exes or not win32.may_act(h) or not win32.may_act(own):
            continue
        owner_title = win32.title(own)
        if "|" not in owner_title and owner_title.strip().lower() != "pokerclient":
            continue   # must belong to a table: "Ginan VI 47307835 | NL Hold'em | $1/$2", or
                       # "PokerClient" while a just-opened table hasn't set its title yet
        r = win32.visible_rect(h)
        if not (440 <= r.w <= 580 and 500 <= r.h <= 680):
            continue
        els = uia.snapshot(h)
        sliders = [e for e in els if e.cls.startswith("DialogPokerSlider") and e.visible]
        buttons = [e for e in els if e.aid.split(".")[-1] == "buttonLoader" and e.visible and e.enabled]
        if len(sliders) != 1 or not buttons:
            continue
        play = max(buttons, key=lambda e: e.rect.x)          # Play is right of Cashier
        px, py = play.rect.center
        if abs((px - r.x) / r.w - BUYIN_PLAY[0]) > 0.12 or abs((py - r.y) / r.h - BUYIN_PLAY[1]) > 0.08:
            continue   # not laid out like the buy-in box: leave it alone
        found.append((h, sliders[0], play))
    return found


def _ticked(rgb: tuple[int, int, int]) -> bool:
    """FanDuel's ticked box averages a dark teal (16, 84, 78 measured on a real box);
    an empty box and the panel behind it are neutral greys (about 40, 40, 40)."""
    r, g, b = rgb
    return g >= 60 and g - r >= 35 and b - r >= 25


def _num(s: str) -> float:
    try:
        return float(str(s).replace("$", "").replace(",", "").strip())
    except ValueError:
        return -1.0


def _amount(h: int) -> str:
    """The buy-in amount shown in the box ("400"), if it can be read."""
    for e in uia.snapshot(h):
        if e.cls.startswith("PokerTextField"):
            try:
                p = e.ptr.GetCurrentPattern(10002)   # Value
                if p:
                    return str(p.QueryInterface(uia._U.IUIAutomationValuePattern).CurrentValue)
            except Exception:
                pass
    return "?"


class Helpers(QThread):
    pressed = Signal(str)          # what was pressed, for the log / UI

    def __init__(self, cfg: dict) -> None:
        super().__init__()
        self.cfg = cfg
        self._stop = False
        self._restricted = False
        self._seen: dict[int, float] = {}    # pop-up window -> when first seen
        self._done: dict[int, float] = {}    # pop-up window -> when we pressed it

    def set_restricted(self, on: bool) -> None:
        """GG is open, or the check failed: do not post clicks to any window."""
        self._restricted = on

    def stop(self, wait_ms: int = 3000) -> None:
        self._stop = True
        if wait_ms:
            self.wait(wait_ms)

    def run(self) -> None:
        try:
            uia.init()
        except Exception:
            log.exception("helpers: UI Automation unavailable")
            return
        H = self.cfg.get("helpers") or {}
        log.info("helpers ready (FanDuel stay logged in=%s, auto buy-in=%s)",
                 bool(H.get("fd_stay_logged_in")), bool(H.get("fd_auto_buyin")))
        while not self._stop:
            try:
                self._tick()
            except Exception:
                log.exception("helpers tick failed")
            time.sleep(1.0)

    def _tick(self) -> None:
        H = self.cfg.get("helpers") or {}
        if self._restricted or gg.input_locked() or self.cfg.get("paused") or not (
                H.get("fd_stay_logged_in") or H.get("fd_auto_buyin")):
            self._seen.clear()
            return
        now = time.monotonic()
        live = set()
        if H.get("fd_auto_buyin"):
            for h, slider, play in find_buyin(FANDUEL_APPS):
                live.add(h)
                first = self._seen.setdefault(h, now)
                if now - first < 0.8 or h in self._done:
                    continue
                self._done[h] = now
                self._buy_in(h, slider, play)
        if not H.get("fd_stay_logged_in"):
            self._forget(live)
            return
        for h, btn in find_stay_logged_in(FANDUEL_APPS):
            live.add(h)
            first = self._seen.setdefault(h, now)
            if now - first < 0.8:              # let it finish drawing before pressing
                continue
            if now - self._done.get(h, -99) < 4:
                continue
            self._done[h] = now
            cx, cy = btn.rect.center
            uia.post_click(h, int(cx), int(cy))   # a click message to that window; the pointer stays put
            log.info("helper: pressed FanDuel 'Stay Logged In' (window %s)", h)
            self.pressed.emit("FanDuel: Stay Logged In")
        self._forget(live)

    def _forget(self, live: set[int]) -> None:
        for h in list(self._seen):
            if h not in live:
                self._seen.pop(h, None)
        for h in list(self._done):
            if h not in live and time.monotonic() - self._done[h] > 30:
                self._done.pop(h, None)

    def _slider_to_max(self, h: int, slider: "uia.El", before: str) -> tuple[bool, str]:
        """Try ways of moving the slider all the way right until the amount really goes up.
        (On 2026-10-14 setting the value directly and clicking the track end both left the
        real box at its minimum, so dragging the handle comes next.)"""
        sr = slider.rect
        y = int(sr.center[1])

        def drag() -> None:
            rv = uia.range_value(slider)
            frac = (rv[0] / rv[1]) if rv and rv[1] > 0 else 0.0
            hx = int(sr.x + 8 + frac * (sr.w - 16))           # where the handle is now
            uia.post_drag(h, hx, y, sr.right + 30, y)

        for name, attempt in (("value", lambda: uia.set_max(slider, h)),
                              ("drag", drag),
                              ("end click", lambda: uia.post_click(h, sr.right - 3, y))):
            attempt()
            time.sleep(0.4)
            after = _amount(h)
            rv = uia.range_value(slider)
            at_max = rv is None or rv[0] >= rv[1] - 0.5
            if _num(after) > _num(before) and at_max:
                log.info("helper: FanDuel slider moved by %s", name)
                return True, after
        return False, _amount(h)

    def _buy_in(self, h: int, slider: "uia.El", play: "uia.El") -> None:
        """Slider all the way right, tick both boxes if they aren't ticked, press Play.
        Play is only pressed once the amount has really gone up to the max."""
        r = win32.visible_rect(h)
        before = _amount(h)
        rv = uia.range_value(slider)
        if rv and rv[1] > 0 and rv[0] >= rv[1] - 0.5:
            ok, after = True, before                         # already at the max
        else:
            ok, after = self._slider_to_max(h, slider, before)
        ticked = []
        expanded = abs(r.h - BUYIN_EXPANDED_H) <= 15         # tick boxes only exist where we expect them then
        for fx, fy in (BUYIN_TICKS if expanded else ()):
            x, ty = int(r.x + fx * r.w), int(r.y + fy * r.h)
            if not _ticked(win32.sample_rgb(x, ty)):
                uia.post_click(h, x, ty)
                time.sleep(0.25)
            ticked.append(_ticked(win32.sample_rgb(x, ty)))
        time.sleep(0.2)
        if not ok:
            log.warning("helper: FanDuel buy-in: couldn't move the slider to the max (%s -> %s); "
                        "left the box for you, Play NOT pressed (window %s)", before, after, h)
            self.pressed.emit("FanDuel buy-in: couldn't reach the max, left it for you")
            return
        cx, cy = play.rect.center
        uia.post_click(h, int(cx), int(cy))
        log.info("helper: FanDuel buy-in %s -> %s (max), boxes ticked=%s, pressed Play (window %s)",
                 before, after, ticked, h)
        self.pressed.emit("FanDuel: bought in for the max")
