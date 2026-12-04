"""Auto layout end-to-end, off-screen (your real tables are untouched).

    python tests/manual/auto_check.py

Opens fake tables one by one and closes them again, checking the grid steps
2x2 -> 3x2 -> 4x2 -> back to 2x2, that tables keep their row/column when the grid
grows, and that a closed table leaves a gap while the grid shape stays the same.
Set CT_APP_EXE to the packaged exe to test the build instead of the source.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from calibrated_tables import layout, sites, win32  # noqa: E402
from calibrated_tables.win32 import Rect  # noqa: E402

WORK = Rect(-20000, 3000, 5120, 1392)
failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("PASS " if ok else "FAIL ") + what, flush=True)
    if not ok:
        failures.append(what)


def main() -> int:
    cfg_dir = Path(tempfile.mkdtemp(prefix="ct-auto-"))
    fake = subprocess.Popen([sys.executable, str(ROOT / "tests/manual/fake_tables.py"), str(WORK.x - 3000), str(WORK.y)],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    hwnds: dict[int, int] = {}

    def send(cmd: str, expect_open: int = 0) -> None:
        fake.stdin.write(cmd + "\n")
        fake.stdin.flush()
        for _ in range(expect_open):
            _, i, h = fake.stdout.readline().split()
            hwnds[int(i)] = int(h)

    send("open 5", 5)
    exe = win32.exe_of_pid(win32.pid_of(hwnds[1]))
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

    def cells(cols: int, rows: int) -> dict[int, tuple[int, int] | None]:
        """Each open fake table -> (row, col) in a cols x rows grid, or None if not on one."""
        slots = layout.grid_slots(WORK, cols, rows, aspect=1.385, fit=True)
        out = {}
        for i, h in hwnds.items():
            if not win32.is_window(h):
                continue
            vr = win32.visible_rect(h)
            hit = next((k for k, s in enumerate(slots) if abs(vr.x - s.x) <= 2 and abs(vr.y - s.y) <= 2), None)
            out[i] = None if hit is None else divmod(hit, cols)
        return out

    try:
        time.sleep(3.0)
        c = cells(3, 2)
        check(all(v is not None for v in c.values()) and len(set(c.values())) == 5, f"5 tables -> 3x2 {c}")
        before = dict(c)

        send("open 1", 1)
        time.sleep(1.2)
        c = cells(3, 2)
        check(all(v is not None for v in c.values()) and len(set(c.values())) == 6, f"6 tables -> still 3x2 {c}")
        six = dict(c)

        send("open 1", 1)
        time.sleep(1.5)
        c = cells(4, 2)
        check(all(v is not None for v in c.values()) and len(set(c.values())) == 7, f"7th table -> 4x2 {c}")
        check(all(c[i] == six[i] for i in six), "growing to 4x2 kept every table in its row/column")

        # close one: 6 left, grid shrinks to 3x2
        gone = next(i for i, rc in c.items() if rc == (0, 1))
        send(f"close {gone}")
        hwnds.pop(gone)
        time.sleep(1.5)
        c = cells(3, 2)
        check(all(v is not None for v in c.values()) and len(set(c.values())) == 6, f"back to 6 -> 3x2 {c}")

        # close one more: 5 left, still 3x2, gap stays
        gone = next(i for i, rc in c.items() if rc == (0, 0))
        send(f"close {gone}")
        hwnds.pop(gone)
        time.sleep(1.2)
        c2 = cells(3, 2)
        check(c2 == {i: c[i] for i in c2}, f"5 left in 3x2: nobody moved, gap left open {c2}")

        # close one more: 4 left -> 2x2
        gone = next(iter(c2))
        send(f"close {gone}")
        hwnds.pop(gone)
        time.sleep(1.5)
        c = cells(2, 2)
        check(all(v is not None for v in c.values()) and len(set(c.values())) == 4, f"4 left -> 2x2 {c}")
        check(app.poll() is None, "app still running")
    finally:
        app.terminate()
        send("quit")
        try:
            _, err = app.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            app.kill()
            err = ""
        fake.wait(timeout=5)
    tb = [l for l in (err or "").splitlines() if "Traceback" in l or "Error" in l]
    check(not tb, "no Python errors from the app")
    if tb:
        print(err[-3000:])
    print(f"\n{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
