"""Tables with a minimum size, off-screen (real tables are untouched).

    python tests/manual/min_size_check.py

Uses a 3200x1904 work area. Fake tables that won't go below ~1120x780 fit the
2x2 spots (1318x951) but not the 3x2 ones (1066x769). Going from 4 tables to 6
makes the 3x2 spots big enough, overlapping evenly and staying on the screen,
and going back to 4 fills the 2x2 spots again.

Then, back at 4: one table that stays oversized once is asked again and fills
its spot; one that keeps staying at 1700x1180, which its tables have already
gone below, is left alone, and every other table keeps its normal 2x2 spot.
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

# Physical px, like the app: else on a 200 % screen Windows scales our moves.
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from calibrated_tables import layout, sites, win32  # noqa: E402
from calibrated_tables.win32 import Rect  # noqa: E402

WORK = Rect(-20000, 3000, 3200, 1904)
MIN = (1120, 780)            # client area; the title bar comes on top of that
failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("PASS " if ok else "FAIL ") + what, flush=True)
    if not ok:
        failures.append(what)


def main() -> int:
    cfg_dir = Path(tempfile.mkdtemp(prefix="ct-min-"))
    fake = subprocess.Popen([sys.executable, str(ROOT / "tests/manual/fake_tables.py"), str(WORK.x - 3000), str(WORK.y),
                             "--min", str(MIN[0]), str(MIN[1])],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    hwnds: dict[int, int] = {}

    def send(cmd: str, expect_open: int = 0) -> None:
        fake.stdin.write(cmd + "\n")
        fake.stdin.flush()
        for _ in range(expect_open):
            _, i, h = fake.stdout.readline().split()
            hwnds[int(i)] = int(h)

    send("open 4", 4)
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

    def rects() -> dict[int, Rect]:
        return {i: win32.visible_rect(h) for i, h in hwnds.items() if win32.is_window(h)}

    def fills_2x2(rs: dict[int, Rect]) -> bool:
        slots = layout.grid_slots(WORK, 2, 2, aspect=1.385, fit=True)
        hits = set()
        for r in rs.values():
            k = next((k for k, s in enumerate(slots) if abs(r.x - s.x) <= 2 and abs(r.y - s.y) <= 2
                      and r.w >= s.w - 2 and r.h >= s.h - 2), None)
            if k is None:
                return False
            hits.add(k)
        return len(hits) == len(rs)

    def tidy(rs: dict[int, Rect], cols: int, rows: int) -> list[str]:
        """What's wrong with these tables as an evenly spread cols x rows grid on WORK."""
        bad = []
        for i, r in rs.items():
            if r.x < WORK.x - 1 or r.y < WORK.y - 1 or r.right > WORK.right + 1 or r.bottom > WORK.bottom + 1:
                bad.append(f"table {i} {r} off the screen")
        ws, hs = {r.w for r in rs.values()}, {r.h for r in rs.values()}
        if max(ws) - min(ws) > 3 or max(hs) - min(hs) > 3:
            bad.append(f"sizes differ {sorted(ws)} x {sorted(hs)}")
        xs = sorted({r.x for r in rs.values()})
        ys = sorted({r.y for r in rs.values()})
        if len(xs) != cols or len(ys) != rows:
            bad.append(f"not {cols}x{rows}: x {xs} y {ys}")
        else:
            steps = [b - a for a, b in zip(xs, xs[1:])]
            if steps and max(steps) - min(steps) > 2:
                bad.append(f"uneven columns {xs}")
        return bad

    try:
        time.sleep(3.0)
        rs = rects()
        check(fills_2x2(rs), f"4 tables fill the 2x2 spots {list(rs.values())}")

        send("open 2", 2)
        time.sleep(4.5)
        rs = rects()
        bad = tidy(rs, 3, 2)
        check(not bad, f"6 tables at their minimum: 3x2, even, on screen {bad or list(rs.values())}")
        w = next(iter(rs.values())).w
        check(w < 1200, f"no bigger than they need to be (width {w})")

        for i in list(hwnds)[-2:]:
            send(f"close {i}")
            hwnds.pop(i)
        time.sleep(2.5)
        rs = rects()
        check(fills_2x2(rs), f"back to 4: they fill the 2x2 spots again {list(rs.values())}")

        send("open 1", 1)
        time.sleep(2.5)
        rs = rects()
        bad = tidy(rs, 3, 2)
        check(not bad, f"5th table: straight to the bigger 3x2 spots {bad or list(rs.values())}")

        gone = list(hwnds)[-1]
        send(f"close {gone}")
        hwnds.pop(gone)
        time.sleep(2.5)
        check(fills_2x2(rects()), "4 again: 2x2")

        def log_text() -> str:
            p = cfg_dir / "log.txt"
            return p.read_text(errors="replace") if p.exists() else ""

        def nudge(k: int, refusals: int) -> None:
            """Resize table k a bit (as if by hand); it goes back to 1700x1180 the next
            `refusals` times it's resized after that (the first is this nudge)."""
            send(f"stubborn {k} 1700 1180 {refusals + 1}")
            time.sleep(0.3)
            r = win32.visible_rect(hwnds[k])
            win32.move_visible(hwnds[k], Rect(r.x + 40, r.y + 30, 1200, 880))

        k = next(iter(hwnds))
        nudge(k, 1)                       # stays oversized once, then does as it's told
        time.sleep(4.5)
        rs = rects()
        check(fills_2x2(rs), f"oversized once: asked again, back in its spot {list(rs.values())}")
        check("won't go below 17" not in log_text(), "oversized once: not taken as a minimum")

        nudge(k, 99)                      # keeps staying at 1700x1180
        time.sleep(5.0)
        rs = rects()
        others = {i: r for i, r in rs.items() if i != k}
        check(rs[k].w > 1600, f"the stubborn table did stay big ({rs[k]})")
        check(fills_2x2(others), f"the other 3 keep their 2x2 spots {list(others.values())}")
        check("won't go below 17" not in log_text() and "spots stay as they are" in log_text(),
              "a size its tables already went below isn't taken as a minimum")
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
    print((cfg_dir / "log.txt").read_text(errors="replace")[-1500:] if (cfg_dir / "log.txt").exists() else "")
    print(f"\n{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
