"""End-to-end check with fake tables, entirely off-screen (your real tables are untouched).

    python tests/manual/live_check.py

Starts tests/manual/fake_tables.py and the app with a throwaway config whose grid
lives at x = -20000, then drags/closes/opens tables and checks where they end up.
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

# Physical px, like the app: else on a 200 % screen Windows doubles our "drags" (x -28000 -> -56000).
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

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
    cfg_dir = Path(tempfile.mkdtemp(prefix="ct-live-"))
    apps = {exe: {"enabled": False} for exe in sites.KNOWN_APPS}
    cfg = {
        "layout": {"mode": "grid", "cols": 2, "rows": 2, "fit": False, "table_width": 965, "work_area": list(WORK.__dict__.values())},
        "rng": {"trigger": "manual"},
        "apps": apps,
        "hotkeys": {"tile": "", "reroll": "", "pause": ""},
        "wheel": {"enabled": False},   # no second wheel hook next to a running copy
        "ui": {"start_minimized": True, "seen_tray_tip": True},
    }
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
    fake_exe = win32.exe_of_pid(win32.pid_of(hwnds[1]))   # python.exe or python3.13.exe
    apps[fake_exe] = {"enabled": True, "name": "Fake tables"}
    (cfg_dir / "settings.json").write_text(json.dumps(cfg))
    env = dict(os.environ, CT_CONFIG_DIR=str(cfg_dir))
    exe = os.environ.get("CT_APP_EXE")   # set to dist\...\Calibrated Tables.exe to test the build
    cmd = [exe, "--minimized"] if exe else [sys.executable, "-m", "calibrated_tables", "--minimized"]
    app = subprocess.Popen(cmd, cwd=ROOT, env=env, stderr=subprocess.PIPE, text=True)
    try:
        time.sleep(3.0)
        slots = layout.grid_slots(WORK, 2, 2, aspect=1.385, fit=False, table_width=965)

        def slot_of(h: int) -> int | None:
            vr = win32.visible_rect(h)
            for i, s in enumerate(slots):
                if abs(vr.x - s.x) <= 2 and abs(vr.y - s.y) <= 2:
                    return i
            return None

        def where() -> dict[int, int | None]:
            return {i: slot_of(h) for i, h in hwnds.items() if win32.is_window(h)}

        w = where()
        print("placed:", w, [win32.visible_rect(h) for h in hwnds.values()])
        check(all(v is not None for v in w.values()) and len(set(w.values())) == 3, "3 tables tiled into 3 different slots")
        vr, s0 = win32.visible_rect(hwnds[1]), slots[w[1]]
        fills = abs(vr.w - s0.w) <= 3 or abs(vr.h - s0.h) <= 3
        check(fills and vr.w <= s0.w + 3 and vr.h <= s0.h + 3, f"table resized to fill its slot, shape kept ({vr} in {s0})")

        badges = [h for h in win32.enum_windows()
                  if win32.owner(h) in hwnds.values() and win32.pid_of(h) != win32.pid_of(hwnds[1])]
        check(len(badges) == 3, f"one RNG badge owned by each table ({len(badges)})")
        for b in badges:
            t = win32.owner(b)
            br, cr = win32.window_rect(b), win32.client_rect(t)
            check(cr.contains(*br.center), "badge sits inside its table")

        # drag table in slot 0 onto empty slot 3
        free = ({0, 1, 2, 3} - set(w.values())).pop()
        mover = next(i for i, s in w.items() if s == 0)
        tgt = slots[free]
        win32.place(hwnds[mover], tgt.x + 40, tgt.y + 30)
        time.sleep(1.5)
        check(slot_of(hwnds[mover]) == free, f"dragged table snapped into empty slot {free}")

        # drag another onto it: swap
        w = where()
        other = next(i for i, s in w.items() if s not in (None, free))
        other_slot = w[other]
        win32.place(hwnds[other], tgt.x + 60, tgt.y + 50)
        time.sleep(1.5)
        w = where()
        check(w[other] == free and w[mover] == other_slot, f"swap: {w}")

        # more tables than slots
        send("open 2", 2)
        time.sleep(1.5)
        w = where()
        check(all(v is not None for v in w.values()), f"5 tables all in slots (stacked when full): {w}")

        # close one
        send("close 2")
        time.sleep(1.0)
        check(app.poll() is None, "app still running after a table closed")

        # drag one away from the grid: it stays where you put it
        away = Rect(WORK.x - 8000, WORK.y, 0, 0)
        win32.place(hwnds[3], away.x, away.y)
        time.sleep(1.5)
        vr = win32.visible_rect(hwnds[3])
        check(abs(vr.x - away.x) < 20, f"table dragged off the grid stays put ({vr.x})")

        # badge follows a table that is moved by the grid
        b3 = [h for h in win32.enum_windows() if win32.owner(h) == hwnds[3]]
        if b3:
            check(win32.client_rect(hwnds[3]).contains(*win32.window_rect(b3[0]).center), "badge followed the table")
        check(app.poll() is None, "app still running at the end")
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
    check(not tb, "no Python errors from the app" + (": " + " | ".join(tb[:3]) if tb else ""))
    if err and tb:
        print(err[-3000:])
    log = (cfg_dir / "log.txt").read_text(encoding="utf-8") if (cfg_dir / "log.txt").exists() else ""
    print("log tail:", log[-600:])
    print(f"\n{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
