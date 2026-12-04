"""Scroll anywhere on a table to change the bet.

BetMGM only reacts to the mouse wheel while the pointer is over its bet box.
This copies the turn to that box from anywhere on the table.

FanDuel grabs wheel turns over its tables with its own mouse hook, so the
raw-input copy never arrives. For it there's a low-level mouse hook of our own
(a newer hook runs before older ones), run as a separate tiny process that does
nothing else, so the mouse isn't slowed down however busy the app is.
Either way the turn is delivered as a plain wheel message. This program does
not call SendInput, mouse_event, or keybd_event. A GG window is refused
(``win32.may_act``) before any message is posted.

Windows tells this program about each wheel turn ("raw input": a copy, not a hook, so
the mouse itself is never slowed down). If the turn happened over a table of one of
those apps and the pointer isn't on the bet box, a copy of the turn is sent to the bet
box as if the pointer were there; the real pointer doesn't move.
"""
from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes as W

from . import gg, win32
from .win32 import user32

log = logging.getLogger(__name__)

WM_MOUSEWHEEL = 0x020A
CWP_SKIPINVISIBLE, CWP_SKIPTRANSPARENT = 0x1, 0x4

user32.ChildWindowFromPointEx.restype = W.HWND
user32.ChildWindowFromPointEx.argtypes = [W.HWND, W.POINT, W.UINT]
user32.PostMessageW.restype = W.BOOL
user32.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
user32.ScreenToClient.restype = W.BOOL
user32.ScreenToClient.argtypes = [W.HWND, ctypes.POINTER(W.POINT)]


def deepest_child(top: int, sx: int, sy: int) -> int:
    """The innermost visible child window of `top` at a screen point (or `top` itself)."""
    h = top
    for _ in range(8):
        pt = W.POINT(sx, sy)
        user32.ScreenToClient(h, ctypes.byref(pt))
        c = user32.ChildWindowFromPointEx(h, pt, CWP_SKIPINVISIBLE | CWP_SKIPTRANSPARENT)
        if not c or c == h:
            break
        h = c
    return h


def _client_lparam(h: int, sx: int, sy: int) -> int:
    pt = W.POINT(sx, sy)
    user32.ScreenToClient(h, ctypes.byref(pt))
    return (pt.y & 0xFFFF) << 16 | (pt.x & 0xFFFF)


def send_wheel(top: int, bx: int, by: int, delta_word: int, back_x: int, back_y: int) -> None:
    """Deliver one wheel turn to whatever sits at (bx, by) in window `top`, the way Windows
    would if the pointer were there: hover it, turn the wheel, hover back."""
    if gg.input_locked() or not win32.may_act(top):
        return
    target = deepest_child(top, bx, by)
    user32.PostMessageW(target, 0x0200, 0, _client_lparam(target, bx, by))           # WM_MOUSEMOVE
    user32.PostMessageW(target, WM_MOUSEWHEEL, delta_word & 0xFFFF0000,
                        (by & 0xFFFF) << 16 | (bx & 0xFFFF))                          # screen coords
    user32.PostMessageW(target, 0x0200, 0, _client_lparam(target, back_x, back_y))


def send_wheel_plain(top: int, bx: int, by: int, delta_word: int) -> None:
    """One WM_MOUSEWHEEL to the table window, aimed at (bx, by) on screen.
    No pointer moves, nothing simulated, never waits on the client. Refuses a GG window."""
    if gg.input_locked() or not win32.may_act(top):
        return
    user32.PostMessageW(top, WM_MOUSEWHEEL, delta_word & 0xFFFF0000, (by & 0xFFFF) << 16 | (bx & 0xFFFF))


# --- low-level mouse hook in its own process (FanDuel) ----------------------------------
from pathlib import Path  # noqa: E402

WH_MOUSE_LL = 14
LLMHF_INJECTED = 0x1
WM_QUIT = 0x0012
LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, W.WPARAM, W.LPARAM)


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", W.POINT), ("mouseData", W.DWORD), ("flags", W.DWORD),
                ("time", W.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


user32.SetWindowsHookExW.restype = W.HHOOK
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, W.HINSTANCE, W.DWORD]
user32.UnhookWindowsHookEx.restype = W.BOOL
user32.UnhookWindowsHookEx.argtypes = [W.HHOOK]
user32.CallNextHookEx.restype = LRESULT
user32.CallNextHookEx.argtypes = [W.HHOOK, ctypes.c_int, W.WPARAM, W.LPARAM]
user32.GetMessageW.restype = W.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT]
user32.PostThreadMessageW.restype = W.BOOL
user32.PostThreadMessageW.argtypes = [W.DWORD, W.UINT, W.WPARAM, W.LPARAM]
ctypes.windll.kernel32.GetModuleHandleW.restype = W.HMODULE
ctypes.windll.kernel32.GetModuleHandleW.argtypes = [W.LPCWSTR]
ctypes.windll.kernel32.GetCurrentThreadId.restype = W.DWORD


WM_APP_WHEEL = 0x8000 + 0x57          # hook process -> app: wParam = delta, lParam = x, y
SYNCHRONIZE = 0x00100000
ctypes.windll.kernel32.OpenProcess.restype = W.HANDLE
ctypes.windll.kernel32.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
ctypes.windll.kernel32.WaitForSingleObject.restype = W.DWORD
ctypes.windll.kernel32.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]


def hook_process(target_hwnd: int, parent_pid: int) -> int:
    """Runs as its own small process (`--wheel-hook HWND PID`): a low-level mouse hook
    and nothing else, so it answers every mouse event at once and can't make the mouse
    lag however busy the app is. Every event passes through unchanged; for each real
    wheel turn it posts the app a WM_APP_WHEEL. Quits when the app quits."""
    import threading

    k32 = ctypes.windll.kernel32

    @HOOKPROC
    def proc(n, wparam, lparam):
        if n == 0 and wparam == WM_MOUSEWHEEL:
            info = MSLLHOOKSTRUCT.from_address(lparam)
            if not info.flags & LLMHF_INJECTED:
                user32.PostMessageW(target_hwnd, WM_APP_WHEEL, (info.mouseData >> 16) & 0xFFFF,
                                    (info.pt.y & 0xFFFF) << 16 | (info.pt.x & 0xFFFF))
        return user32.CallNextHookEx(None, n, wparam, lparam)

    tid = k32.GetCurrentThreadId()

    def watch_parent():
        h = k32.OpenProcess(SYNCHRONIZE, False, parent_pid)
        if h:
            k32.WaitForSingleObject(h, 0xFFFFFFFF)       # until the app exits (GIL released meanwhile)
        user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)

    threading.Thread(target=watch_parent, daemon=True).start()
    hook = user32.SetWindowsHookExW(WH_MOUSE_LL, proc, k32.GetModuleHandleW(None), 0)
    if not hook:
        return 1
    msg = W.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        pass
    user32.UnhookWindowsHookEx(hook)
    return 0


def hook_main(argv: list[str]) -> int:
    i = argv.index("--wheel-hook")
    return hook_process(int(argv[i + 1]), int(argv[i + 2]))


class HookProcess:
    """The app's handle on the hook process: start (again, so it's the newest hook and
    runs before FanDuel's), stop."""

    def __init__(self) -> None:
        self._p = None

    @property
    def running(self) -> bool:
        return self._p is not None and self._p.poll() is None

    def start(self, target_hwnd: int) -> None:
        import os
        import subprocess
        import sys
        self.stop()
        args = ["--wheel-hook", str(target_hwnd), str(os.getpid())]
        if getattr(sys, "frozen", False):
            cmd, cwd = [sys.executable, *args], None
        else:
            cmd, cwd = [sys.executable, "-m", "calibrated_tables", *args], str(Path(__file__).resolve().parents[1])
        self._p = subprocess.Popen(cmd, cwd=cwd, creationflags=0x08000000)    # CREATE_NO_WINDOW
        log.info("wheel hook process started (pid %s)", self._p.pid)

    def stop(self) -> None:
        if self.running:
            self._p.terminate()                  # Windows removes its hook with it
            try:
                self._p.wait(2)
            except Exception:
                pass
            log.info("wheel hook process stopped")
        self._p = None


RIDEV_REMOVE, RIDEV_INPUTSINK = 0x00000001, 0x00000100
RID_INPUT = 0x10000003
RIM_TYPEMOUSE = 0
RI_MOUSE_WHEEL = 0x0400
WM_INPUT = 0x00FF


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", W.USHORT), ("usUsage", W.USHORT), ("dwFlags", W.DWORD), ("hwndTarget", W.HWND)]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", W.DWORD), ("dwSize", W.DWORD), ("hDevice", W.HANDLE), ("wParam", W.WPARAM)]


class _BTN(ctypes.Structure):
    _fields_ = [("usButtonFlags", W.USHORT), ("usButtonData", W.USHORT)]


class _BTNU(ctypes.Union):
    _anonymous_ = ("b",)
    _fields_ = [("ulButtons", W.ULONG), ("b", _BTN)]


class RAWMOUSE(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("usFlags", W.USHORT), ("u", _BTNU), ("ulRawButtons", W.ULONG),
                ("lLastX", W.LONG), ("lLastY", W.LONG), ("ulExtraInformation", W.ULONG)]


class RAWINPUT(ctypes.Structure):
    _fields_ = [("header", RAWINPUTHEADER), ("mouse", RAWMOUSE)]


user32.RegisterRawInputDevices.restype = W.BOOL
user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), W.UINT, W.UINT]
user32.GetRawInputData.restype = W.UINT
user32.GetRawInputData.argtypes = [W.HANDLE, W.UINT, ctypes.c_void_p, ctypes.POINTER(W.UINT), W.UINT]


class WheelWatcher:
    """Gets told about wheel turns (Windows "raw input", delivered to a hidden window of
    this program) without sitting in the mouse's path: the mouse goes straight through,
    so this can never make it lag. Over the felt BetMGM/FanDuel ignore the original
    turn anyway; we just pass a copy to the bet box."""

    def __init__(self) -> None:
        self.hwnd = 0

    def register(self, hwnd: int) -> bool:
        dev = RAWINPUTDEVICE(0x01, 0x02, RIDEV_INPUTSINK, hwnd)    # generic desktop / mouse
        ok = bool(user32.RegisterRawInputDevices(ctypes.byref(dev), 1, ctypes.sizeof(dev)))
        if ok and not self.hwnd:
            log.info("wheel watcher on")
        self.hwnd = hwnd if ok else 0
        return ok

    def unregister(self) -> None:
        if self.hwnd:
            dev = RAWINPUTDEVICE(0x01, 0x02, RIDEV_REMOVE, None)
            user32.RegisterRawInputDevices(ctypes.byref(dev), 1, ctypes.sizeof(dev))
            self.hwnd = 0
            log.info("wheel watcher off")

    @staticmethod
    def wheel_delta(lparam: int) -> int:
        """Signed wheel delta (120 per notch) from a WM_INPUT, or 0 if it isn't a real wheel turn."""
        ri = RAWINPUT()
        size = W.UINT(ctypes.sizeof(ri))
        if user32.GetRawInputData(lparam, RID_INPUT, ctypes.byref(ri), ctypes.byref(size),
                                  ctypes.sizeof(RAWINPUTHEADER)) in (0, 0xFFFFFFFF):
            return 0
        if ri.header.dwType != RIM_TYPEMOUSE or not ri.header.hDevice:
            return 0                      # injected (simulated) input has no device
        if not ri.mouse.usButtonFlags & RI_MOUSE_WHEEL:
            return 0
        return ctypes.c_int16(ri.mouse.usButtonData).value
