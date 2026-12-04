"""On-screen check of "new number when it's my turn" with one fake table.

    python tests/manual/detect_check.py

The fake table pokes out of the left edge of the top-left screen for a few
seconds (tiling is off in this throwaway config, so nothing else moves).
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
from calibrated_tables import sites, win32  # noqa: E402


def main() -> int:
    mons = win32.monitors()
    left = min(mons, key=lambda m: (m.bounds.x, m.bounds.y))
    x = left.work.x - 965 + 430
    y = left.work.bottom - 760
    cfg_dir = Path(tempfile.mkdtemp(prefix="ct-detect-"))
    fake = subprocess.Popen([sys.executable, str(ROOT / "tests/manual/fake_tables.py"), str(x - 40), str(y - 30), "--on-top"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    fake.stdin.write("open 1\n")
    fake.stdin.flush()
    _, _, h = fake.stdout.readline().split()
    exe = win32.exe_of_pid(win32.pid_of(int(h)))
    apps = {e: {"enabled": False} for e in sites.KNOWN_APPS}
    apps[exe] = {"enabled": True}
    cfg = {"tiling": {"enabled": False}, "rng": {"trigger": "action"}, "apps": apps,
           "sites": {exe: {"zone": [0.6, 0.86, 0.39, 0.12]}},
           "hotkeys": {"tile": "", "reroll": "", "pause": ""}, "ui": {"start_minimized": True, "seen_tray_tip": True}}
    (cfg_dir / "settings.json").write_text(json.dumps(cfg))
    app = subprocess.Popen([sys.executable, "-m", "calibrated_tables", "--minimized"], cwd=ROOT,
                           env=dict(os.environ, CT_CONFIG_DIR=str(cfg_dir), CT_DEBUG="1"))
    log = cfg_dir / "log.txt"

    def rolls() -> int:
        return log.read_text(encoding="utf-8").count("auto roll") if log.exists() else 0

    try:
        time.sleep(2.5)
        base = rolls()
        fake.stdin.write("buttons 1 on\n")
        fake.stdin.flush()
        time.sleep(1.2)
        on = rolls()
        time.sleep(1.0)
        held = rolls()
        fake.stdin.write("buttons 1 off\n")
        fake.stdin.flush()
        time.sleep(1.2)
        off = rolls()
    finally:
        app.terminate()
        fake.stdin.write("quit\n")
        fake.stdin.flush()
        app.wait(5)
        fake.wait(5)
    print(f"rolls: idle={base} buttons-on={on} still-on={held} buttons-off={off}")
    ok = base == 0 and on == 1 and held == 1 and off == 2
    print("PASS" if ok else "FAIL", "auto roll fires once per change and never while idle")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
