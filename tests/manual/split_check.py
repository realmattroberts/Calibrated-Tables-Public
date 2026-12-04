"""Split mode end-to-end, off-screen (your real tables are untouched).

    python tests/manual/split_check.py

Two sets of fake tables from two differently named programs: "box" tables (the site the
box is kept for) and "other" tables. Checks that each set only ever lands on its own side
of the 5x2 grid, that extras stack on their own side, that dragging a table onto the other
side sends it back, and that switching split mode on re-sorts tables already open.
Set CT_APP_EXE to the packaged exe to test the build instead of the source.
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from calibrated_tables import layout, sites, win32  # noqa: E402
from calibrated_tables.win32 import Rect  # noqa: E402

# Physical px, like the app: else on a 200 % screen Windows doubles our "drags".
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

WORK = Rect(-20000, 3000, 5120, 1392)
BOX_EXE = "ct-fake-box.exe"
failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("PASS " if ok else "FAIL ") + what, flush=True)
    if not ok:
        failures.append(what)


class Fakes:
    """One fake_tables.py process; `python` picks the program name its tables belong to."""

    def __init__(self, python: str, env: dict | None = None) -> None:
        self.p = subprocess.Popen([python, str(ROOT / "tests/manual/fake_tables.py"), str(WORK.x - 3000), str(WORK.y)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
        self.hwnds: dict[int, int] = {}

    def send(self, cmd: str, expect_open: int = 0) -> None:
        self.p.stdin.write(cmd + "\n")
        self.p.stdin.flush()
        for _ in range(expect_open):
            _, i, h = self.p.stdout.readline().split()
            self.hwnds[int(i)] = int(h)

    def close(self, i: int) -> None:
        self.send(f"close {i}")
        self.hwnds.pop(i)


def renamed_python(folder: Path) -> tuple[str, dict]:
    """A copy of this Python under another exe name, so its windows count as another app."""
    exe = Path(getattr(sys, "_base_executable", sys.executable))
    if (Path(sys.base_prefix) / "python.exe").is_file():
        exe = Path(sys.base_prefix) / "python.exe"   # the Store Python's is an alias that can't be copied
    base = exe.parent
    shutil.copy2(exe, folder / BOX_EXE)
    for dll in list(base.glob("python3*.dll")) + list(base.glob("vcruntime*.dll")):
        shutil.copy2(dll, folder / dll.name)
    env = dict(os.environ, PYTHONHOME=sys.base_prefix, PYTHONPATH=os.pathsep.join(p for p in sys.path if p))
    return str(folder / BOX_EXE), env


def main() -> int:
    cfg_dir = Path(tempfile.mkdtemp(prefix="ct-split-"))
    box = Fakes(*renamed_python(cfg_dir))
    other = Fakes(sys.executable)
    box.send("open 2", 2)
    other.send("open 3", 3)
    box_exe = win32.exe_of_pid(win32.pid_of(box.hwnds[1]))
    other_exe = win32.exe_of_pid(win32.pid_of(other.hwnds[1]))
    check(box_exe == BOX_EXE and other_exe != box_exe, f"two different programs ({box_exe}, {other_exe})")

    apps = {e: {"enabled": False} for e in sites.KNOWN_APPS}
    apps[box_exe] = {"enabled": True, "name": "Fake box site"}
    apps[other_exe] = {"enabled": True, "name": "Fake other site"}
    split = {"apps": [box_exe], "box_cols": 2, "other_cols": 3, "other_auto": False, "rows": 2, "side": "right"}
    cfg = {"layout": {"mode": "grid", "cols": 3, "rows": 2, "fit": True, "split": split,
                      "work_area": [WORK.x, WORK.y, WORK.w, WORK.h]},
           "rng": {"trigger": "manual"}, "apps": apps, "wheel": {"enabled": False},
           "hotkeys": {"tile": "", "reroll": "", "pause": ""},
           "ui": {"start_minimized": True, "seen_tray_tip": True}}
    cfg_file = cfg_dir / "settings.json"
    env = dict(os.environ, CT_CONFIG_DIR=str(cfg_dir))
    app_exe = os.environ.get("CT_APP_EXE")
    cmd = [app_exe, "--minimized"] if app_exe else [sys.executable, "-m", "calibrated_tables", "--minimized"]
    slots = layout.split_slots(WORK, 3, 2, 2, aspect=1.385, fit=True)
    box_spots, other_spots = layout.split_zones(3, 2, 2)

    def spot(h: int) -> int | None:
        vr = win32.visible_rect(h)
        return next((k for k, s in enumerate(slots) if abs(vr.x - s.x) <= 2 and abs(vr.y - s.y) <= 2), None)

    def where(f: Fakes) -> dict[int, int | None]:
        return {i: spot(h) for i, h in f.hwnds.items()}

    def start(mode: str):
        cfg["layout"]["mode"] = mode
        cfg_file.write_text(json.dumps(cfg))
        return subprocess.Popen(cmd, cwd=ROOT, env=env, stderr=subprocess.PIPE, text=True)

    def stop(app) -> str:
        app.terminate()
        try:
            return app.communicate(timeout=5)[1] or ""
        except subprocess.TimeoutExpired:
            app.kill()
            return ""

    err = ""
    app = start("split")
    try:
        time.sleep(3.0)
        b, o = where(box), where(other)
        check(sorted(b.values(), key=str) == box_spots[:2], f"2 box tables on the box's first spots {b}")
        check(sorted(o.values(), key=str) == sorted(other_spots[:3]), f"3 other tables beside the box {o}")

        box.send("open 2", 2)
        other.send("open 3", 3)
        time.sleep(1.5)
        b, o = where(box), where(other)
        check(sorted(b.values(), key=str) == box_spots, f"4 box tables fill the box {b}")
        check(sorted(o.values(), key=str) == sorted(other_spots), f"6 other tables fill the 3x2 {o}")
        full = {**{("b", i): s for i, s in b.items()}, **{("o", i): s for i, s in o.items()}}

        # more than fit: extras stack on their own side, nobody else moves
        box.send("open 1", 1)
        other.send("open 1", 1)
        time.sleep(1.5)
        b, o = where(box), where(other)
        check(b[5] == box_spots[0], f"5th box table stacks inside the box ({b[5]})")
        check(o[7] == other_spots[0], f"7th other table stacks on the other side ({o[7]})")
        now = {**{("b", i): s for i, s in b.items()}, **{("o", i): s for i, s in o.items()}}
        check(all(now[k] == v for k, v in full.items()), "the tables already open stayed put")
        box.close(5)
        other.close(7)
        time.sleep(1.0)

        # drag an other-site table into the box: it goes back
        tgt = slots[box_spots[0]]
        home = o[1]
        win32.place(other.hwnds[1], tgt.x + 40, tgt.y + 30)
        time.sleep(1.5)
        check(spot(other.hwnds[1]) == home, f"other-site table dragged onto the box went back to spot {home}")
        check(where(box) == {i: s for i, s in b.items() if i != 5}, "box tables untouched by that drag")

        # drag a box table out to the other side: it goes back too
        tgt = slots[other_spots[-1]]
        home = b[2]
        win32.place(box.hwnds[2], tgt.x + 40, tgt.y + 30)
        time.sleep(1.5)
        check(spot(box.hwnds[2]) == home, f"box table dragged onto the other side went back to spot {home}")

        # swapping inside the box still works
        a, c = b[1], b[3]
        tgt = slots[c]
        win32.place(box.hwnds[1], tgt.x + 40, tgt.y + 30)
        time.sleep(1.5)
        check(spot(box.hwnds[1]) == c and spot(box.hwnds[3]) == a, "two box tables swap when one is dragged onto the other")

        # a closed box table leaves its spot for the next box table, not for another site
        gone = spot(box.hwnds[4])
        box.close(4)
        other.close(6)
        time.sleep(1.0)
        other.send("open 1", 1)
        time.sleep(1.5)
        check(spot(other.hwnds[8]) in other_spots, f"new other-site table took a spot on its side ({spot(other.hwnds[8])})")
        box.send("open 1", 1)
        time.sleep(1.5)
        check(spot(box.hwnds[6]) == gone, f"new box table took the free box spot {gone}")
        check(app.poll() is None, "app still running")
        err += stop(app)

        # tables tiled 3x2 by a plain grid, then split mode: everyone moves to their side
        app = start("grid")
        time.sleep(3.0)
        err += stop(app)
        app = start("split")
        time.sleep(3.0)
        b, o = where(box), where(other)
        check(all(s in box_spots for s in b.values()) and len(set(b.values())) == len(b), f"after a plain grid: box tables in the box {b}")
        check(all(s in other_spots for s in o.values()) and len(set(o.values())) == len(o), f"after a plain grid: the rest beside it {o}")
        err += stop(app)

        # 4 columns beside the box: the box's tables don't move or shrink, the others get smaller
        box_rects = {i: win32.visible_rect(h) for i, h in box.hwnds.items()}
        split["other_cols"] = 4
        app = start("split")
        time.sleep(3.0)
        slots4 = layout.split_slots(WORK, 4, 2, 2, aspect=1.385, fit=True)
        box4, other4 = layout.split_zones(4, 2, 2)

        def on(h: int, spots: list[int]) -> bool:
            vr = win32.visible_rect(h)
            return any(abs(vr.x - slots4[k].x) <= 2 and abs(vr.y - slots4[k].y) <= 2 and abs(vr.w - slots4[k].w) <= 4
                       for k in spots)

        same = all(abs(win32.visible_rect(h).x - box_rects[i].x) <= 2 and abs(win32.visible_rect(h).y - box_rects[i].y) <= 2
                   and abs(win32.visible_rect(h).w - box_rects[i].w) <= 2 for i, h in box.hwnds.items())
        check(same and all(on(h, box4) for h in box.hwnds.values()), "4 columns beside it: box tables kept their size and place")
        w = [win32.visible_rect(h).w for h in other.hwnds.values()]
        check(all(on(h, other4) for h in other.hwnds.values()) and max(w) < slots4[box4[0]].w - 100,
              f"4 columns beside it: the other tables are smaller ({sorted(set(w))} vs {slots4[box4[0]].w})")
        err += stop(app)

        # the other side on auto: 6 tables -> 3 columns, 4 -> 2x2 in the middle, 7 -> 4 columns
        split["other_auto"] = True
        app = start("split")
        time.sleep(3.0)

        def others_on(cols: int) -> bool:
            sl = layout.split_slots(WORK, cols, 2, 2, aspect=1.385, fit=True)
            spots = layout.split_zones(cols, 2, 2)[1]
            got = []
            for h in other.hwnds.values():
                vr = win32.visible_rect(h)
                got.append(next((k for k in spots if abs(vr.x - sl[k].x) <= 2 and abs(vr.y - sl[k].y) <= 2
                                 and abs(vr.w - sl[k].w) <= 4), None))
            return None not in got and len(set(got)) == len(got)

        def box_still() -> bool:
            return all(abs(win32.visible_rect(h).x - box_rects[i].x) <= 2 and abs(win32.visible_rect(h).y - box_rects[i].y) <= 2
                       and abs(win32.visible_rect(h).w - box_rects[i].w) <= 2 for i, h in box.hwnds.items())

        check(len(other.hwnds) == 6 and others_on(3), "auto: 6 other tables -> 3 columns beside the box")
        for i in list(other.hwnds)[-2:]:
            other.close(i)
        time.sleep(1.5)
        check(others_on(2), "auto: 4 other tables -> a full-size 2x2 centred in the rest of the screen")
        check(box_still(), "auto: box tables didn't move while the other side shrank")
        other.send("open 3", 3)
        time.sleep(2.0)
        check(others_on(4), "auto: 7 other tables -> 4 columns of smaller tables")
        check(box_still(), "auto: box tables didn't move while the other side grew")
        check(app.poll() is None, "app still running at the end")
    finally:
        err += stop(app)
        for f in (box, other):
            f.send("quit")
            f.p.wait(timeout=5)
    tb = [l for l in err.splitlines() if "Traceback" in l or "Error" in l]
    check(not tb, "no Python errors from the app")
    if tb:
        print(err[-3000:])
    print(f"\n{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
