"""Read a poker client's own labels for its buttons (Windows UI Automation) and
press them. Used only by the opt-in helpers in helpers.py.

Clients built with Qt (FanDuel, many iPoker skins) give every button an internal
name such as "playButton". Matching on those names instead of pixels means a new
theme or colour scheme doesn't break anything. Presses go to the button itself
(UI Automation "invoke"), or as a click message to the window, so your mouse
pointer never moves.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as W
from dataclasses import dataclass

from . import gg, win32
from .win32 import Rect, user32

_U = None          # comtypes.gen.UIAutomationClient, loaded on first use
_uia = None
_cache = None

UIA_InvokePatternId = 10000
UIA_RangeValuePatternId = 10003
UIA_BoundingRectanglePropertyId = 30001
UIA_NamePropertyId = 30005
UIA_AutomationIdPropertyId = 30011
UIA_ClassNamePropertyId = 30012
UIA_IsOffscreenPropertyId = 30022
UIA_IsEnabledPropertyId = 30010

WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP, MK_LBUTTON = 0x0200, 0x0201, 0x0202, 0x0001
user32.PostMessageW.restype = W.BOOL
user32.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
user32.ScreenToClient.restype = W.BOOL
user32.ScreenToClient.argtypes = [W.HWND, ctypes.POINTER(W.POINT)]


def init() -> None:
    """Call once on the thread that will use UI Automation (it's a COM object)."""
    global _U, _uia, _cache
    import comtypes
    import comtypes.client
    try:
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    except OSError:
        pass   # this thread already has COM set up (e.g. the main thread): that works too
    try:
        from comtypes.gen import UIAutomationClient as U
    except ImportError:
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as U
    _U = U
    _uia = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
    _cache = _uia.CreateCacheRequest()
    for pid in (UIA_AutomationIdPropertyId, UIA_ClassNamePropertyId, UIA_NamePropertyId,
                UIA_BoundingRectanglePropertyId, UIA_IsOffscreenPropertyId, UIA_IsEnabledPropertyId):
        _cache.AddProperty(pid)


@dataclass
class El:
    aid: str
    cls: str
    name: str
    rect: Rect
    offscreen: bool
    enabled: bool
    ptr: object

    @property
    def visible(self) -> bool:
        return not self.offscreen and self.rect.w > 0 and self.rect.h > 0


def _input_allowed(hwnd: int) -> bool:
    return not gg.input_locked() and win32.may_act(hwnd)


def snapshot(hwnd: int) -> list[El]:
    """Every element inside a window, with the properties we match on (one round trip)."""
    if not _input_allowed(hwnd):
        return []
    root = _uia.ElementFromHandle(hwnd)
    arr = root.FindAllBuildCache(_U.TreeScope_Descendants, _uia.CreateTrueCondition(), _cache)
    out: list[El] = []
    for i in range(arr.Length if arr else 0):
        e = arr.GetElement(i)
        r = e.CachedBoundingRectangle
        out.append(El(e.CachedAutomationId or "", e.CachedClassName or "", e.CachedName or "",
                      Rect(r.left, r.top, r.right - r.left, r.bottom - r.top),
                      bool(e.CachedIsOffscreen), bool(e.CachedIsEnabled), e))
    return out


def invoke(el: El, hwnd: int) -> bool:
    """Press a button: UI Automation invoke if the client supports it, else a click message."""
    if not _input_allowed(hwnd):
        return False
    try:
        p = el.ptr.GetCurrentPattern(UIA_InvokePatternId)
        if p:
            p.QueryInterface(_U.IUIAutomationInvokePattern).Invoke()
            return True
    except Exception:
        pass
    cx, cy = el.rect.center
    return post_click(hwnd, int(cx), int(cy))


def post_click(hwnd: int, sx: int, sy: int) -> bool:
    """Left click at a screen point, delivered to the window directly (the real pointer stays put)."""
    if not _input_allowed(hwnd):
        return False
    pt = W.POINT(sx, sy)
    user32.ScreenToClient(hwnd, ctypes.byref(pt))
    lp = (pt.y & 0xFFFF) << 16 | (pt.x & 0xFFFF)
    ok = user32.PostMessageW(hwnd, WM_MOUSEMOVE, 0, lp)
    ok &= user32.PostMessageW(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lp)
    ok &= user32.PostMessageW(hwnd, WM_LBUTTONUP, 0, lp)
    return bool(ok)


def post_drag(hwnd: int, x0: int, y0: int, x1: int, y1: int, steps: int = 10) -> bool:
    """Press at (x0, y0), move to (x1, y1) with the button held, release: as messages to
    the window, so the real pointer stays put."""
    if not _input_allowed(hwnd):
        return False
    import time

    def lp(x: int, y: int) -> int:
        pt = W.POINT(int(x), int(y))
        user32.ScreenToClient(hwnd, ctypes.byref(pt))
        return (pt.y & 0xFFFF) << 16 | (pt.x & 0xFFFF)

    ok = user32.PostMessageW(hwnd, WM_MOUSEMOVE, 0, lp(x0, y0))
    ok &= user32.PostMessageW(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lp(x0, y0))
    for i in range(1, steps + 1):
        time.sleep(0.015)
        x = x0 + (x1 - x0) * i // steps
        y = y0 + (y1 - y0) * i // steps
        ok &= user32.PostMessageW(hwnd, WM_MOUSEMOVE, MK_LBUTTON, lp(x, y))
    time.sleep(0.03)
    ok &= user32.PostMessageW(hwnd, WM_LBUTTONUP, 0, lp(x1, y1))
    return bool(ok)


def range_value(el: El) -> tuple[float, float] | None:
    """(current, maximum) of a slider, if the client reports it."""
    try:
        p = el.ptr.GetCurrentPattern(UIA_RangeValuePatternId)
        if p:
            rv = p.QueryInterface(_U.IUIAutomationRangeValuePattern)
            return float(rv.CurrentValue), float(rv.CurrentMaximum)
    except Exception:
        pass
    return None


def set_max(el: El, hwnd: int) -> bool:
    """Move a slider to its maximum: RangeValue if supported, else click its right end."""
    if not _input_allowed(hwnd):
        return False
    try:
        p = el.ptr.GetCurrentPattern(UIA_RangeValuePatternId)
        if p:
            rv = p.QueryInterface(_U.IUIAutomationRangeValuePattern)
            rv.SetValue(rv.CurrentMaximum)
            return True
    except Exception:
        pass
    r = el.rect
    return post_click(hwnd, r.right - 2, int(r.center[1]))
