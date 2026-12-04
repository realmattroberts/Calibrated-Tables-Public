"""Thin ctypes layer over the Win32 calls Calibrated Tables needs.

Everything here is local window management: list windows, read their rects,
move them, and sample a few screen pixels for action detection. No network,
no code injected into other processes, no reading of another process's memory.

``may_act`` is the GGPoker gate. ``move_visible``, ``place``, ``put_behind``,
``set_owner``, ``add_exstyle``, and ``dark_title_bar`` return without doing
anything when it is false. See ``gg.py`` for the policy. Our own windows are
always allowed.

All coordinates are physical pixels. The app runs per-monitor DPI aware (Qt's
default), so these match what Windows reports for other processes' windows.
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes as W
from dataclasses import dataclass

from . import gg

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

LONG_PTR = ctypes.c_ssize_t
WNDENUMPROC = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
MONITORENUMPROC = ctypes.WINFUNCTYPE(W.BOOL, W.HMONITOR, W.HDC, ctypes.POINTER(W.RECT), W.LPARAM)


def _proto(fn, restype, *argtypes):
    fn.restype = restype
    fn.argtypes = argtypes


_proto(user32.EnumWindows, W.BOOL, WNDENUMPROC, W.LPARAM)
_proto(user32.IsWindow, W.BOOL, W.HWND)
_proto(user32.IsWindowVisible, W.BOOL, W.HWND)
_proto(user32.IsIconic, W.BOOL, W.HWND)
_proto(user32.IsZoomed, W.BOOL, W.HWND)
_proto(user32.GetWindowTextW, ctypes.c_int, W.HWND, W.LPWSTR, ctypes.c_int)
_proto(user32.GetClassNameW, ctypes.c_int, W.HWND, W.LPWSTR, ctypes.c_int)
_proto(user32.GetWindowThreadProcessId, W.DWORD, W.HWND, ctypes.POINTER(W.DWORD))
_proto(user32.GetWindowRect, W.BOOL, W.HWND, ctypes.POINTER(W.RECT))
_proto(user32.GetClientRect, W.BOOL, W.HWND, ctypes.POINTER(W.RECT))
_proto(user32.ClientToScreen, W.BOOL, W.HWND, ctypes.POINTER(W.POINT))
_proto(user32.GetWindow, W.HWND, W.HWND, W.UINT)
_proto(user32.GetWindowLongPtrW, LONG_PTR, W.HWND, ctypes.c_int)
_proto(user32.SetWindowLongPtrW, LONG_PTR, W.HWND, ctypes.c_int, LONG_PTR)
_proto(user32.SetWindowPos, W.BOOL, W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT)
_proto(user32.ShowWindow, W.BOOL, W.HWND, ctypes.c_int)
_proto(user32.GetForegroundWindow, W.HWND)
_proto(user32.GetCursorPos, W.BOOL, ctypes.POINTER(W.POINT))
_proto(user32.GetAsyncKeyState, ctypes.c_short, ctypes.c_int)
_proto(user32.EnumDisplayMonitors, W.BOOL, W.HDC, ctypes.POINTER(W.RECT), MONITORENUMPROC, W.LPARAM)
_proto(user32.GetDC, W.HDC, W.HWND)
_proto(user32.ReleaseDC, ctypes.c_int, W.HWND, W.HDC)
_proto(user32.RegisterHotKey, W.BOOL, W.HWND, ctypes.c_int, W.UINT, W.UINT)
_proto(user32.UnregisterHotKey, W.BOOL, W.HWND, ctypes.c_int)
_proto(user32.WindowFromPoint, W.HWND, W.POINT)
_proto(user32.GetAncestor, W.HWND, W.HWND, W.UINT)
_proto(kernel32.CloseHandle, W.BOOL, W.HANDLE)
_proto(kernel32.GetCurrentProcessId, W.DWORD)
_proto(dwmapi.DwmGetWindowAttribute, ctypes.c_long, W.HWND, W.DWORD, ctypes.c_void_p, W.DWORD)
_proto(dwmapi.DwmSetWindowAttribute, ctypes.c_long, W.HWND, W.DWORD, ctypes.c_void_p, W.DWORD)
_proto(gdi32.CreateCompatibleDC, W.HDC, W.HDC)
_proto(gdi32.CreateCompatibleBitmap, W.HBITMAP, W.HDC, ctypes.c_int, ctypes.c_int)
_proto(gdi32.SelectObject, W.HGDIOBJ, W.HDC, W.HGDIOBJ)
_proto(gdi32.DeleteObject, W.BOOL, W.HGDIOBJ)
_proto(gdi32.DeleteDC, W.BOOL, W.HDC)
_proto(gdi32.SetStretchBltMode, ctypes.c_int, W.HDC, ctypes.c_int)
_proto(gdi32.SetBrushOrgEx, W.BOOL, W.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)
_proto(gdi32.StretchBlt, W.BOOL, W.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
       W.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.DWORD)
_proto(gdi32.GetDIBits, ctypes.c_int, W.HDC, W.HBITMAP, W.UINT, W.UINT, ctypes.c_void_p, ctypes.c_void_p, W.UINT)


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("rcMonitor", W.RECT), ("rcWork", W.RECT),
                ("dwFlags", W.DWORD), ("szDevice", W.WCHAR * 32)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG), ("biPlanes", W.WORD),
                ("biBitCount", W.WORD), ("biCompression", W.DWORD), ("biSizeImage", W.DWORD),
                ("biXPelsPerMeter", W.LONG), ("biYPelsPerMeter", W.LONG), ("biClrUsed", W.DWORD),
                ("biClrImportant", W.DWORD)]


_proto(user32.GetMonitorInfoW, W.BOOL, W.HMONITOR, ctypes.POINTER(MONITORINFOEXW))

GW_OWNER = 4
GWL_STYLE = -16
GWL_EXSTYLE = -20
GWLP_HWNDPARENT = -8
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOPMOST = 0x00000008
WS_EX_LAYERED = 0x00080000
SW_RESTORE = 9
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_NOOWNERZORDER = 0x0200
SWP_ASYNCWINDOWPOS = 0x4000
DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14
VK_LBUTTON = 0x01
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY = 0x0312


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int

    @property
    def right(self) -> int:
        return self.x + self.w

    @property
    def bottom(self) -> int:
        return self.y + self.h

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.w / 2, self.y + self.h / 2)

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px < self.right and self.y <= py < self.bottom

    def intersects(self, o: "Rect") -> bool:
        return self.x < o.right and o.x < self.right and self.y < o.bottom and o.y < self.bottom

    def moved_from(self, o: "Rect", tol: int) -> bool:
        return abs(self.x - o.x) > tol or abs(self.y - o.y) > tol

    @staticmethod
    def of(r: W.RECT) -> "Rect":
        return Rect(r.left, r.top, r.right - r.left, r.bottom - r.top)


@dataclass(frozen=True)
class Monitor:
    name: str
    bounds: Rect
    work: Rect
    primary: bool

    @property
    def label(self) -> str:
        n = "".join(ch for ch in self.name if ch.isdigit()) or "?"
        tag = " (main)" if self.primary else ""
        return f"Screen {n} - {self.bounds.w}x{self.bounds.h}{tag}"


OWN_PID = kernel32.GetCurrentProcessId()
_names: dict[int, str] = {}
_names_at = 0.0
_NAMES_MAX_AGE = 0.4   # one scan shares a snapshot; the GG guard always reads a fresh one


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", W.DWORD), ("cntUsage", W.DWORD), ("th32ProcessID", W.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", W.DWORD), ("cntThreads", W.DWORD),
                ("th32ParentProcessID", W.DWORD), ("pcPriClassBase", W.LONG), ("dwFlags", W.DWORD),
                ("szExeFile", W.WCHAR * 260)]


_proto(kernel32.CreateToolhelp32Snapshot, W.HANDLE, W.DWORD, W.DWORD)
_proto(kernel32.Process32FirstW, W.BOOL, W.HANDLE, ctypes.POINTER(PROCESSENTRY32W))
_proto(kernel32.Process32NextW, W.BOOL, W.HANDLE, ctypes.POINTER(PROCESSENTRY32W))
_INVALID_HANDLE = W.HANDLE(-1).value


def enum_windows() -> list[int]:
    out: list[int] = []

    def cb(h, _l):
        out.append(h)
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def is_window(h: int) -> bool:
    return bool(user32.IsWindow(h))


def is_visible(h: int) -> bool:
    return bool(user32.IsWindowVisible(h))


def is_iconic(h: int) -> bool:
    return bool(user32.IsIconic(h))


def is_cloaked(h: int) -> bool:
    v = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(h, DWMWA_CLOAKED, ctypes.byref(v), ctypes.sizeof(v))
    return v.value != 0


def title(h: int) -> str:
    b = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(h, b, 512)
    return b.value


def class_name(h: int) -> str:
    b = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(h, b, 256)
    return b.value


def owner(h: int) -> int:
    return user32.GetWindow(h, GW_OWNER) or 0


def exstyle(h: int) -> int:
    return user32.GetWindowLongPtrW(h, GWL_EXSTYLE) & 0xFFFFFFFF


def pid_of(h: int) -> int:
    pid = W.DWORD()
    user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    return pid.value


def snapshot_processes() -> dict[int, str]:
    """pid -> lower-case exe name for every process, from one fresh system snapshot.

    Reads the process list the way Task Manager does (Toolhelp). No poker client's
    process is opened. Raises ``OSError`` if the snapshot cannot be taken or comes
    back empty: the GG guard treats that as "exit", not as "GG is not running".
    """
    global _names, _names_at
    out: dict[int, str] = {}
    snap = kernel32.CreateToolhelp32Snapshot(0x2, 0)   # TH32CS_SNAPPROCESS
    if not snap or snap == _INVALID_HANDLE:
        _names, _names_at = {}, 0.0
        raise OSError("CreateToolhelp32Snapshot failed")
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(e))
        if not ok:
            _names, _names_at = {}, 0.0
            raise OSError(f"Process32FirstW failed ({ctypes.get_last_error()})")
        while ok:
            out[e.th32ProcessID] = e.szExeFile.lower()
            ok = kernel32.Process32NextW(snap, ctypes.byref(e))
    finally:
        kernel32.CloseHandle(snap)
    if not out:
        _names, _names_at = {}, 0.0
        raise OSError("process snapshot was empty")
    _names, _names_at = out, time.monotonic()
    return dict(out)


def process_names() -> dict[int, str]:
    """The process list, reused for a fraction of a second so one scan shares a snapshot.

    Raises ``OSError`` when a fresh snapshot is required and cannot be read.
    """
    if _names and (time.monotonic() - _names_at) < _NAMES_MAX_AGE:
        return dict(_names)
    return snapshot_processes()


class _UNICODE_STRING(ctypes.Structure):
    _fields_ = [("Length", W.USHORT), ("MaximumLength", W.USHORT), ("Buffer", ctypes.c_void_p)]


class _SYSTEM_PROCESS_ID_INFORMATION(ctypes.Structure):
    _fields_ = [("ProcessId", ctypes.c_void_p), ("ImageName", _UNICODE_STRING)]


ntdll = ctypes.WinDLL("ntdll")
_proto(ntdll.NtQuerySystemInformation, ctypes.c_long, ctypes.c_int, ctypes.c_void_p, W.ULONG, ctypes.POINTER(W.ULONG))
_SystemProcessIdInformation = 88


def process_image_path(pid: int) -> str:
    """Full path of a process's exe, or "" (e.g. it has gone).

    Asks the kernel by pid (SystemProcessIdInformation) instead of opening the process,
    so this is as hands-off as process_names(). The path is in kernel form
    (\\Device\\HarddiskVolume3\\Users\\...), fine for looking at folder names.
    """
    buf = ctypes.create_unicode_buffer(1024)
    info = _SYSTEM_PROCESS_ID_INFORMATION(pid, _UNICODE_STRING(0, ctypes.sizeof(buf), ctypes.cast(buf, ctypes.c_void_p)))
    if ntdll.NtQuerySystemInformation(_SystemProcessIdInformation, ctypes.byref(info), ctypes.sizeof(info), None) != 0:
        return ""
    return buf.value[:info.ImageName.Length // 2]


def exe_of_pid(pid: int) -> str:
    """Lower-case exe file name, or "" if that pid is not in the process list.

    Raises ``OSError`` when the process list itself cannot be read.
    """
    return process_names().get(pid, "")


def may_act(hwnd: int) -> bool:
    """False if this window must not be moved, resized, restacked, or written.

    Our own windows are allowed. Every other window is refused when its process
    is a GG client, when it is ``launcher.exe`` in a GG folder (or with an
    unreadable path), or when the process list cannot be read. See ``gg.py``.
    """
    if not hwnd:
        return False
    pid = pid_of(hwnd)
    if pid == OWN_PID:
        return True
    if not pid:
        return False
    try:
        exe = exe_of_pid(pid)
    except OSError:
        return False
    path = None
    if exe in gg.LAUNCHER_EXES:
        path = process_image_path(pid)
    return gg.allow_window_action(exe, path)


def window_rect(h: int) -> Rect:
    r = W.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    return Rect.of(r)


def visible_rect(h: int) -> Rect:
    """The rect you can see (Windows 10/11 windows have invisible resize borders)."""
    r = W.RECT()
    if dwmapi.DwmGetWindowAttribute(h, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)) == 0:
        rr = Rect.of(r)
        if rr.w > 0 and rr.h > 0:
            return rr
    return window_rect(h)


def client_rect(h: int) -> Rect:
    """Client area in screen coordinates."""
    r = W.RECT()
    user32.GetClientRect(h, ctypes.byref(r))
    p = W.POINT(0, 0)
    user32.ClientToScreen(h, ctypes.byref(p))
    return Rect(p.x, p.y, r.right, r.bottom)


def move_visible(h: int, target: Rect) -> None:
    """Move/resize so the *visible* frame lands exactly on target."""
    if not may_act(h):
        return
    if user32.IsZoomed(h):
        user32.ShowWindow(h, SW_RESTORE)
    wr, vr = window_rect(h), visible_rect(h)
    left, top = vr.x - wr.x, vr.y - wr.y
    right, bottom = wr.right - vr.right, wr.bottom - vr.bottom
    user32.SetWindowPos(h, None, target.x - left, target.y - top,
                        target.w + left + right, target.h + top + bottom,
                        SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER | SWP_ASYNCWINDOWPOS)


def place(h: int, x: int, y: int, w: int | None = None, hgt: int | None = None) -> None:
    if not may_act(h):
        return
    flags = SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER
    if w is None:
        flags |= SWP_NOSIZE
    user32.SetWindowPos(h, None, x, y, w or 0, hgt or 0, flags)


def put_behind(h: int, above: int) -> None:
    """Move window h to just behind `above` in z-order, without activating anything."""
    if not may_act(h):
        return
    user32.SetWindowPos(h, above, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)


def set_owner(h: int, owner_hwnd: int) -> bool:
    """Make `h` an owned window of `owner_hwnd`: it then floats just above the
    table in z-order and hides with it, instead of being always-on-top.

    Refuses when the owner window belongs to a GG process, so an overlay is
    never attached to one.
    """
    if owner_hwnd and not may_act(owner_hwnd):
        return False
    user32.SetWindowLongPtrW(h, GWLP_HWNDPARENT, owner_hwnd)
    return owner(h) == owner_hwnd


def add_exstyle(h: int, bits: int) -> None:
    if not may_act(h):
        return
    user32.SetWindowLongPtrW(h, GWL_EXSTYLE, exstyle(h) | bits)


def foreground() -> int:
    return user32.GetForegroundWindow() or 0


def cursor_pos() -> tuple[int, int]:
    p = W.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def root_at(x: int, y: int) -> int:
    """Top-level window under a screen point."""
    h = user32.WindowFromPoint(W.POINT(int(x), int(y)))
    return (user32.GetAncestor(h, 2) or 0) if h else 0  # GA_ROOT


def lbutton_down() -> bool:
    return bool(user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000)


def monitors() -> list[Monitor]:
    out: list[Monitor] = []

    def cb(hmon, _hdc, _rect, _l):
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(mi)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            out.append(Monitor(mi.szDevice, Rect.of(mi.rcMonitor), Rect.of(mi.rcWork), bool(mi.dwFlags & 1)))
        return True

    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(cb), 0)
    out.sort(key=lambda m: (not m.primary, m.bounds.x, m.bounds.y))
    return out


def sample_luma(r: Rect, cols: int, rows: int) -> list[int]:
    """Screen region shrunk by GDI (HALFTONE averaging) to cols x rows, as luminance 0-255."""
    if r.w <= 0 or r.h <= 0:
        return []
    screen = user32.GetDC(None)
    mem = gdi32.CreateCompatibleDC(screen)
    bmp = gdi32.CreateCompatibleBitmap(screen, cols, rows)
    old = gdi32.SelectObject(mem, bmp)
    try:
        gdi32.SetStretchBltMode(mem, 4)  # HALFTONE
        gdi32.SetBrushOrgEx(mem, 0, 0, None)
        gdi32.StretchBlt(mem, 0, 0, cols, rows, screen, r.x, r.y, r.w, r.h, 0x00CC0020)
        gdi32.SelectObject(mem, old)
        bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), cols, -rows, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = (ctypes.c_ubyte * (cols * rows * 4))()
        gdi32.GetDIBits(mem, bmp, 0, rows, buf, ctypes.byref(bmi), 0)
    finally:
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(None, screen)
    b = bytes(buf)
    return [(b[i + 2] * 299 + b[i + 1] * 587 + b[i] * 114) // 1000 for i in range(0, len(b), 4)]


def sample_rgb(x: int, y: int, size: int = 6) -> tuple[int, int, int]:
    """Average colour of a small square of the screen centred on (x, y)."""
    r = Rect(int(x) - size // 2, int(y) - size // 2, size, size)
    screen = user32.GetDC(None)
    mem = gdi32.CreateCompatibleDC(screen)
    bmp = gdi32.CreateCompatibleBitmap(screen, 1, 1)
    old = gdi32.SelectObject(mem, bmp)
    try:
        gdi32.SetStretchBltMode(mem, 4)
        gdi32.SetBrushOrgEx(mem, 0, 0, None)
        gdi32.StretchBlt(mem, 0, 0, 1, 1, screen, r.x, r.y, r.w, r.h, 0x00CC0020)
        gdi32.SelectObject(mem, old)
        bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), 1, -1, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = (ctypes.c_ubyte * 4)()
        gdi32.GetDIBits(mem, bmp, 0, 1, buf, ctypes.byref(bmi), 0)
    finally:
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(None, screen)
    return buf[2], buf[1], buf[0]


def dark_title_bar(h: int) -> None:
    """Windows 11: Ink caption bar to match the window. Ignored elsewhere."""
    if not may_act(h):
        return
    on = ctypes.c_int(1)
    ink = ctypes.c_int(0x1F1814)  # COLORREF 0x00BBGGRR for #14181F
    dwmapi.DwmSetWindowAttribute(h, 20, ctypes.byref(on), ctypes.sizeof(on))
    dwmapi.DwmSetWindowAttribute(h, 35, ctypes.byref(ink), ctypes.sizeof(ink))


def register_hotkey(h: int, hk_id: int, mods: int, vk: int) -> bool:
    if not may_act(h):
        return False
    return bool(user32.RegisterHotKey(h, hk_id, mods | MOD_NOREPEAT, vk))


def unregister_hotkey(h: int, hk_id: int) -> None:
    user32.UnregisterHotKey(h, hk_id)


_proto(kernel32.CreateMutexW, W.HANDLE, ctypes.c_void_p, W.BOOL, W.LPCWSTR)
ERROR_ALREADY_EXISTS = 183


def claim_mutex(name: str) -> bool:
    """True if this process is the first to hold this name. Windows frees it when the process ends, even if killed."""
    ctypes.set_last_error(0)
    kernel32.CreateMutexW(None, False, name)   # the handle is left open on purpose: it's held for the process's life
    return ctypes.get_last_error() != ERROR_ALREADY_EXISTS


_proto(user32.RegisterWindowMessageW, W.UINT, W.LPCWSTR)
_proto(user32.PostMessageW, W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
HWND_BROADCAST = 0xFFFF


def register_message(name: str) -> int:
    """A system-wide message id for `name` (0xC000-0xFFFF). Local, not network."""
    mid = user32.RegisterWindowMessageW(name)
    if not mid:
        raise OSError("RegisterWindowMessageW failed")
    return mid


def broadcast(msg: int) -> None:
    """Post `msg` to every top-level window. Used so a second copy can ask this one to show."""
    user32.PostMessageW(HWND_BROADCAST, msg, 0, 0)
