"""Does minimizing another program take the tables down? Plus the minimize log line.

    python tests/manual/minimize_check.py

Off-screen, and nothing is activated, so your real tables and focus are untouched.
Fake tables in one process get RNG numbers from the app (owned by the tables, as on
GG); a stand-in for Chrome lives in another process. Checks that:
  - minimizing the stand-in leaves every table up
  - minimizing one table leaves the other tables up
  - the log names the tables that went down and what went down with them: the
    tables alone, or everything at once (Windows' "show desktop").
Set CT_APP_EXE to the packaged exe to test the build instead of the source.
"""
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from calibrated_tables import sites, win32  # noqa: E402
from calibrated_tables.win32 import Rect  # noqa: E402

WORK = Rect(-20000, 3000, 3200, 1904)
SW_SHOWMINNOACTIVE, SW_SHOWNOACTIVATE = 7, 4
failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("PASS " if ok else "FAIL ") + what, flush=True)
    if not ok:
        failures.append(what)


class Fakes:
    def __init__(self, *args: str) -> None:
        self.p = subprocess.Popen([sys.executable, str(ROOT / "tests/manual/fake_tables.py"), *args],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.hwnds: dict[int, int] = {}

    def send(self, cmd: str, expect_open: int = 0) -> None:
        self.p.stdin.write(cmd + "\n")
        self.p.stdin.flush()
        for _ in range(expect_open):
            _, i, h = self.p.stdout.readline().split()
            self.hwnds[int(i)] = int(h)


def minimize(*hs: int) -> None:
    for h in hs:
        ctypes.windll.user32.ShowWindow(h, SW_SHOWMINNOACTIVE)


def restore(*hs: int) -> None:
    for h in hs:
        ctypes.windll.user32.ShowWindow(h, SW_SHOWNOACTIVATE)


def main() -> int:
    cfg_dir = Path(tempfile.mkdtemp(prefix="ct-min-log-"))
    tables = Fakes(str(WORK.x - 3000), str(WORK.y))
    tables.send("open 3", 3)
    chrome = Fakes(str(WORK.x - 6000), str(WORK.y))
    chrome.send("panel", 1)
    panel = chrome.hwnds[1]
    t1, t2, t3 = tables.hwnds.values()
    exe = win32.exe_of_pid(win32.pid_of(t1))
    apps = {e: {"enabled": False} for e in sites.KNOWN_APPS}
    apps[exe] = {"enabled": True}
    cfg = {"layout": {"mode": "auto", "auto_start": 2, "fit": True, "work_area": [WORK.x, WORK.y, WORK.w, WORK.h]},
           "rng": {"trigger": "manual"}, "apps": apps, "hotkeys": {"tile": "", "reroll": "", "pause": ""},
           "wheel": {"enabled": False},   # no second wheel hook next to a running copy
           "ui": {"start_minimized": True, "seen_tray_tip": True}}
    (cfg_dir / "settings.json").write_text(json.dumps(cfg))
    app_exe = os.environ.get("CT_APP_EXE")
    cmd = [app_exe, "--minimized"] if app_exe else [sys.executable, "-m", "calibrated_tables", "--minimized"]
    app = subprocess.Popen(cmd, cwd=ROOT, env=dict(os.environ, CT_CONFIG_DIR=str(cfg_dir)),
                           stderr=subprocess.PIPE, text=True)

    def log_lines() -> list[str]:
        p = cfg_dir / "log.txt"
        return [l for l in p.read_text(errors="replace").splitlines() if "minimized:" in l] if p.exists() else []

    iconic = lambda: {i for i, h in enumerate((t1, t2, t3), 1) if win32.is_iconic(h)}   # noqa: E731
    try:
        time.sleep(3.0)
        badges = [h for h in win32.enum_windows() if win32.owner(h) in (t1, t2, t3)]
        check(len(badges) == 3, f"each table has its RNG number, owned by the table ({len(badges)})")
        check(not log_lines(), "nothing logged at start")

        minimize(panel)
        time.sleep(1.2)
        check(win32.is_iconic(panel), "stand-in minimized")
        check(not iconic(), f"minimizing another program left every table up (down: {iconic() or 'none'})")
        check(not log_lines(), "and nothing logged")

        minimize(t1)
        time.sleep(1.2)
        check(iconic() == {1}, f"minimizing one table left the others up (down: {iconic()})")
        lines = log_lines()
        check(len(lines) == 1 and "1 table(s) 'NLH Test 01" in lines[-1] and "with them: nothing" in lines[-1],
              f"logged: {lines[-1] if lines else '-'}")

        restore(t1, panel)
        time.sleep(1.5)
        minimize(panel, t1, t2, t3)           # what Win+D / a three-finger swipe down does
        time.sleep(1.2)
        lines = log_lines()[1:]
        check(sum(int(l.split("minimized: ")[1].split()[0]) for l in lines) == 3,
              f"everything at once: all 3 tables logged {lines}")
        check(any(f"with them: {exe}" in l for l in lines), f"and the stand-in went down with them {lines}")
        check(app.poll() is None, "app still running")
    finally:
        restore(t1, t2, t3, panel)
        app.terminate()
        tables.send("quit")
        chrome.send("quit")
        try:
            _, err = app.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            app.kill()
            err = ""
        tables.p.wait(timeout=5)
        chrome.p.wait(timeout=5)
    tb = [l for l in (err or "").splitlines() if "Traceback" in l or "Error" in l]
    check(not tb, "no Python errors from the app")
    if tb:
        print(err[-3000:])
    print(f"\n{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
