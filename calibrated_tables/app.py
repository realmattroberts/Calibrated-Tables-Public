"""Start-up: one instance, fonts and theme, the engine, the window and the tray icon.

GGPoker policy (see ``gg.py``): this process keeps tiling other sites while GG
is open. It never acts on a GG window. While GG is running, or while the
process list cannot be read, hotkeys, the mouse hook, posted input, and
screen sampling are off. The app does not start those features until the
first process snapshot has succeeded and found no GG process.
"""
from __future__ import annotations

import hashlib
import logging
import os
import sys
import time
from ctypes import wintypes
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from . import __version__, brand, config, gg, win32
from .engine import Engine
from .helpers import Helpers
from .ui import MainWindow

# One running copy per settings folder (test runs with CT_CONFIG_DIR don't poke the real one).
SERVER_NAME = "CalibratedPoker.Tables" + ("." + hashlib.sha1(str(config.CONFIG_DIR).encode()).hexdigest()[:10]
                                          if os.environ.get("CT_CONFIG_DIR") else "")


class _ShowListener(QWidget):
    """Hidden window that hears another copy asking this one to show itself.

    The signal is a registered Win32 window message posted to every top-level
    window, not a socket. Qt's network module is not used.
    """

    def __init__(self, msg_id: int, on_show) -> None:
        super().__init__(None, Qt.WindowType.Tool)
        self._msg_id = msg_id
        self._on_show = on_show
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.winId()

    def nativeEvent(self, event_type, message):
        if bytes(event_type) == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == self._msg_id:
                self._on_show()
                return True, 0
        return False, 0


def _setup_logging() -> None:
    config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    h = RotatingFileHandler(config.CONFIG_DIR / "log.txt", maxBytes=512_000, backupCount=1, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    level = logging.DEBUG if os.environ.get("CT_DEBUG") else logging.INFO
    logging.basicConfig(level=level, handlers=[h])


def _ask_other_to_show() -> None:
    try:
        mid = win32.register_message(SERVER_NAME)
    except OSError:
        return
    for _ in range(25):                  # the other copy may still be loading: try for 5 seconds
        win32.broadcast(mid)
        time.sleep(0.2)


def _already_running() -> bool:
    """If another copy is running, ask it to show its window and say so.

    A mutex decides it, not a socket: that only listens once the app has loaded,
    so copies started within a couple of seconds of each other would all find nobody there.
    """
    if win32.claim_mutex("Local\\" + SERVER_NAME):
        return False
    _ask_other_to_show()
    return True


def _gg_reason() -> str:
    """Why restricted mode is required, or "" when GGPoker is not running.

    Fail closed: an error while reading the process list is a reason to
    restrict, not permission to run normally. There is no switch that turns
    this off.
    """
    try:
        procs = win32.snapshot_processes()
    except OSError as e:
        return f"detection failed ({e})"
    if not procs:
        return "detection failed (empty process list)"
    try:
        return gg.detect(procs, win32.process_image_path)
    except gg.DetectionError as e:
        return f"detection failed ({e})"


def _gg_tray_text(reason: str) -> tuple[str, str]:
    if reason.startswith("detection failed"):
        return ("Couldn't check for GGPoker",
                "Input features are off, and windows are not being moved, until the check works.")
    return ("GGPoker detected",
            "Tiling other sites only. Hotkeys, the mouse hook, and button helpers are off.")


def main() -> int:
    sys.setswitchinterval(0.001)   # the wheel hook thread gets its turn within ~1 ms
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CalibratedPoker.Tables")
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setApplicationName("Calibrated Tables")
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)
    if _already_running():
        return 0
    _setup_logging()
    brand.load_fonts()
    app.setStyleSheet(brand.QSS)
    app.setWindowIcon(QIcon(str(brand.ASSETS / "app.ico")))
    # Snapshot before any hotkey, hook, or sampler starts. A failure stays restricted.
    reason = _gg_reason()
    logging.info("start %s", __version__)

    show_box = {"fn": lambda: None}
    try:
        listener = _ShowListener(win32.register_message(SERVER_NAME), lambda: show_box["fn"]())
    except OSError:
        logging.exception("single-instance listener failed")
        listener = None
    app._show_listener = listener  # type: ignore[attr-defined]

    cfg = config.load()
    engine = Engine(cfg)
    win = MainWindow(engine)
    helpers = Helpers(cfg)       # does nothing until a helper is switched on

    def show_window() -> None:
        win.show()
        win.setWindowState((win.windowState() & ~Qt.WindowState.WindowMinimized) | Qt.WindowState.WindowActive)
        win.raise_()
        win.activateWindow()

    show_box["fn"] = show_window

    tray = QSystemTrayIcon(QIcon(str(brand.ASSETS / "app.ico")))
    menu = QMenu()
    menu.addAction("Open Calibrated Tables", show_window)
    menu.addAction("Tile tables now", engine.tile_now)
    menu.addAction("New number on every table", engine.reroll_all)
    pause_action = QAction("Pause", menu)
    pause_action.triggered.connect(engine.toggle_pause)
    menu.addAction(pause_action)
    menu.addSeparator()

    def quit_app() -> None:
        win.quitting = True
        helpers.stop()
        engine.shutdown()
        tray.hide()
        app.quit()

    menu.addAction("Quit", quit_app)
    win.quit_requested.connect(quit_app)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda reason: show_window() if reason in (
        QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick) else None)

    def refresh_tray() -> None:
        n = len(engine.tables)
        if engine.gg_restricted:
            state = "GG restricted"
        elif engine.paused:
            state = "paused"
        else:
            state = f"{n} table{'s' if n != 1 else ''}"
        tray.setToolTip(f"Calibrated Tables · {state}")
        pause_action.setText("Resume" if engine.paused else "Pause")

    engine.tables_changed.connect(refresh_tray)
    engine.state_changed.connect(refresh_tray)
    tray.show()

    def on_hide_first_time() -> None:
        if not cfg["ui"].get("seen_tray_tip"):
            tray.showMessage("Still running", "Calibrated Tables keeps working from the tray. To close it "
                             "completely, right-click this icon and choose Quit.",
                             QIcon(str(brand.ASSETS / "app.ico")), 5000)
            cfg["ui"]["seen_tray_tip"] = True
            engine.save()

    orig_close = win.closeEvent

    def close_event(e) -> None:
        orig_close(e)
        if not win.quitting and cfg["ui"].get("close_to_tray", True):
            on_hide_first_time()

    win.closeEvent = close_event
    app.aboutToQuit.connect(engine.shutdown)

    def gg_guard() -> None:
        # Keep tiling non-GG windows. Turn input features off while GG is
        # present, and also when the check itself fails.
        found = _gg_reason()
        helpers.set_restricted(bool(found))
        if engine.set_gg_restricted(found) and found:
            title, body = _gg_tray_text(found)
            tray.showMessage(title, body, QSystemTrayIcon.MessageIcon.Information, 4000)
        refresh_tray()

    # Restricted before start(), so the first apply_settings does not register
    # hotkeys or a hook when this snapshot already requires it.
    helpers.set_restricted(bool(reason))
    engine.set_gg_restricted(reason)

    guard = QTimer(interval=500, timeout=gg_guard)
    guard.start()

    engine.start()
    helpers.start()
    refresh_tray()
    if reason:
        title, body = _gg_tray_text(reason)
        tray.showMessage(title, body, QSystemTrayIcon.MessageIcon.Information, 4000)
    if not ("--minimized" in sys.argv or cfg["ui"].get("start_minimized")):
        show_window()
    return app.exec()
