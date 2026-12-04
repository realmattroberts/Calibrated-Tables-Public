"""The per-site RNG switch, end to end with fake tables, entirely off-screen.

    python tests/manual/site_rng_check.py [screenshot.png]

Runs the real window and engine in this process against a throwaway config, unticks the RNG
box on the Poker apps page, and checks what happens to the badges, the tiling and the saved
setting. Then starts the app fresh from that saved file, as after a restart. Set CT_APP_EXE
to the packaged exe to run that last part against the build.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CFG_DIR = Path(tempfile.mkdtemp(prefix="ct-site-rng-"))
os.environ["CT_CONFIG_DIR"] = str(CFG_DIR)   # before calibrated_tables reads it

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from calibrated_tables import brand, config, sites, win32  # noqa: E402
from calibrated_tables.engine import Engine  # noqa: E402
from calibrated_tables.ui import MainWindow  # noqa: E402
from calibrated_tables.win32 import Rect  # noqa: E402

WORK = Rect(-20000, 3000, 5120, 1392)
RNG_COL = 4
failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("PASS " if ok else "FAIL ") + what, flush=True)
    if not ok:
        failures.append(what)


def main() -> int:
    shot = sys.argv[1] if len(sys.argv) > 1 else ""
    fake = subprocess.Popen([sys.executable, str(ROOT / "tests/manual/fake_tables.py"), str(WORK.x - 3000), str(WORK.y)],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    hwnds: dict[int, int] = {}

    def send(cmd: str, expect_open: int = 0) -> None:
        fake.stdin.write(cmd + "\n")
        fake.stdin.flush()
        for _ in range(expect_open):
            _, i, h = fake.stdout.readline().split()
            hwnds[int(i)] = int(h)

    send("open 3", 3)
    fake_exe = win32.exe_of_pid(win32.pid_of(hwnds[1]))
    apps = {exe: {"enabled": False} for exe in sites.KNOWN_APPS}
    apps[fake_exe] = {"enabled": True, "name": "Fake tables"}
    config.save(config._merge(config.DEFAULTS, {
        "layout": {"mode": "grid", "cols": 2, "rows": 2, "fit": False, "table_width": 965,
                   "work_area": list(WORK.__dict__.values())},
        "rng": {"trigger": "manual"},
        "apps": apps,
        "hotkeys": {"tile": "", "reroll": "", "pause": ""},
        "wheel": {"enabled": False},
        "ui": {"start_minimized": True, "seen_tray_tip": True},
    }))

    def badge_windows() -> list[int]:
        """Overlay windows really on the tables, whoever owns them."""
        fake_pid = win32.pid_of(hwnds[1])
        return [h for h in win32.enum_windows()
                if win32.owner(h) in hwnds.values() and win32.pid_of(h) != fake_pid]

    def in_grid(h: int) -> bool:
        return WORK.contains(*win32.visible_rect(h).center)

    qapp = QApplication(sys.argv[:1])
    brand.load_fonts()
    qapp.setStyleSheet(brand.QSS)
    engine = Engine(config.load())
    win = MainWindow(engine)    # never shown: nothing of this appears on your screens

    def pump(secs: float) -> None:
        end = time.monotonic() + secs
        while time.monotonic() < end:
            qapp.processEvents()
            time.sleep(0.01)

    def row() -> object:
        win._refresh_apps(force=True)
        for i in range(win.apps_tree.topLevelItemCount()):
            it = win.apps_tree.topLevelItem(i)
            if it.data(0, Qt.ItemDataRole.UserRole) == fake_exe:
                return it
        raise AssertionError(f"{fake_exe} isn't on the Poker apps page")

    def saved() -> dict:
        return json.loads(config.CONFIG_FILE.read_text(encoding="utf-8"))

    app = None
    try:
        engine.start()
        pump(3.0)
        check(len(engine.tables) == 3 and all(in_grid(h) for h in hwnds.values()), "3 fake tables tiled")
        check(len(badge_windows()) == 3, f"RNG on by default: one badge per table ({len(badge_windows())})")
        check(row().checkState(RNG_COL) == Qt.CheckState.Checked, "RNG box starts ticked")
        real = {win.apps_tree.topLevelItem(i).text(1): win.apps_tree.topLevelItem(i).data(RNG_COL, Qt.ItemDataRole.CheckStateRole)
                for i in range(win.apps_tree.topLevelItemCount())}
        check(all(v is None for e, v in real.items() if not sites.app_enabled(e, engine.cfg["apps"])),
              "apps that aren't poker clients have no RNG box")

        # untick it, the way a click on the box does
        row().setCheckState(RNG_COL, Qt.CheckState.Unchecked)
        pump(0.5)
        check(not badge_windows() and all(t.badge is None for t in engine.tables.values()), "unticked: badges gone")
        check(all(in_grid(h) for h in hwnds.values()) and all(t.slot is not None for t in engine.tables.values()),
              "unticked: tables still tiled")
        it = row()
        check(it.checkState(RNG_COL) == Qt.CheckState.Unchecked and it.checkState(0) == Qt.CheckState.Checked,
              "box stays unticked after a refresh; the app stays ticked as a poker client")
        check(saved()["sites"].get(fake_exe, {}).get("rng") is False, "saved to settings.json")

        send("open 1", 1)
        pump(1.5)
        check(in_grid(hwnds[4]) and not badge_windows(), "a new table on that site tiles with no badge")

        engine.reroll_all()
        engine.set_edit_mode(True)
        pump(0.3)
        check(not badge_windows(), "Adjust positions doesn't bring it back")
        engine.set_edit_mode(False)
        pump(0.3)

        # other sites keep theirs: pretend one table belongs to another app
        other = engine.tables[hwnds[1]]
        other.exe = "another-site.exe"
        engine._sync_overlays()
        pump(0.3)
        check(other.badge is not None and sum(t.badge is not None for t in engine.tables.values()) == 1,
              "a table on another site keeps its badge")
        other.exe = fake_exe
        engine._sync_overlays()
        pump(0.3)

        # the main switch still rules, and doesn't undo the site's choice
        engine.cfg["rng"]["enabled"] = False
        engine._sync_overlays()
        engine.cfg["rng"]["enabled"] = True
        engine._sync_overlays()
        pump(0.3)
        check(not badge_windows(), "main RNG switch off and on leaves this site off")

        if shot:
            win.stack.setCurrentIndex(2)
            win._refresh_apps(force=True)
            pump(0.2)
            win.grab().save(shot)
            print("screenshot:", shot)

        # tick it again
        row().setCheckState(RNG_COL, Qt.CheckState.Checked)
        pump(0.5)
        check(len(badge_windows()) == len(engine.tables) == 4, f"ticked again: badges back ({len(badge_windows())})")
        row().setCheckState(RNG_COL, Qt.CheckState.Unchecked)
        pump(0.3)

        # a fresh start reads the saved choice
        engine.shutdown()
        pump(0.3)
        exe = os.environ.get("CT_APP_EXE")
        cmd = [exe, "--minimized"] if exe else [sys.executable, "-m", "calibrated_tables", "--minimized"]
        app = subprocess.Popen(cmd, cwd=ROOT, stderr=subprocess.PIPE, text=True,
                               env=dict(os.environ))
        time.sleep(3.0)
        send("open 1", 1)
        time.sleep(2.0)
        check(app.poll() is None, f"app restarted ({'packaged exe' if exe else 'source'})")
        check(in_grid(hwnds[5]) and not badge_windows(), "after a restart: still tiling, still no RNG on this site")
    finally:
        if app is not None:
            app.terminate()
            try:
                app.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                app.kill()
        send("quit")
        fake.wait(timeout=5)
    print(f"\n{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
