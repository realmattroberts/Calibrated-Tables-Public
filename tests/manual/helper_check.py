"""Checks the "Stay Logged In" helper finds and presses a FanDuel-style pop-up.

    python tests/manual/helper_check.py

Uses tests/manual/fake_fd_popup.py (off-screen); nothing real is touched.
Set CT_APP_EXE to the packaged exe to also check the app presses it by itself.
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
from calibrated_tables import helpers, sites, uia, win32  # noqa: E402


def main() -> int:
    p = subprocess.Popen([sys.executable, str(ROOT / "tests/manual/fake_fd_popup.py")],
                         stdout=subprocess.PIPE, text=True)
    line = p.stdout.readline().strip()
    if not line.startswith("hwnd"):
        print("FAIL fake pop-up didn't start:", line, p.stdout.read()[-800:])
        return 1
    hwnd = int(line.split()[1])
    exe = win32.exe_of_pid(win32.pid_of(hwnd))
    time.sleep(1.0)
    uia.init()
    found = helpers.find_stay_logged_in({exe})
    ok_find = [h for h, _ in found] == [hwnd]
    print(("PASS" if ok_find else "FAIL") + f" finds the pop-up and its one button: {found}")
    if found:
        h, btn = found[0]
        cx, cy = btn.rect.center
        uia.post_click(h, int(cx), int(cy))
    time.sleep(1.0)
    pressed = win32.title(hwnd) == "CLICKED"      # the fake retitles itself when its button is clicked
    win32.user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
    p.wait(timeout=5)
    print(("PASS" if pressed else "FAIL") + " the button received the press (pointer never moved)")
    ok_app = app_check() if os.environ.get("CT_APP_EXE") else True
    return 0 if ok_find and pressed and ok_app else 1


def app_check() -> bool:
    """The packaged app, with the helper switched on, presses a new fake pop-up by itself."""
    p = subprocess.Popen([sys.executable, str(ROOT / "tests/manual/fake_fd_popup.py")], stdout=subprocess.PIPE, text=True)
    hwnd = int(p.stdout.readline().split()[1])
    exe = win32.exe_of_pid(win32.pid_of(hwnd))
    cfg_dir = Path(tempfile.mkdtemp(prefix="ct-helper-"))
    apps = {e: {"enabled": False} for e in sites.KNOWN_APPS}
    (cfg_dir / "settings.json").write_text(json.dumps({
        "apps": apps, "helpers": {"fd_stay_logged_in": True},
        "hotkeys": {"tile": "", "reroll": "", "pause": ""}, "ui": {"start_minimized": True, "seen_tray_tip": True}}))
    app = subprocess.Popen([os.environ["CT_APP_EXE"], "--minimized"],
                           env=dict(os.environ, CT_CONFIG_DIR=str(cfg_dir), CT_TEST_FD_EXE=exe))
    time.sleep(5)
    pressed = win32.title(hwnd) == "CLICKED"
    app.terminate()
    win32.user32.PostMessageW(hwnd, 0x0010, 0, 0)
    p.wait(timeout=5)
    log = (cfg_dir / "log.txt").read_text(encoding="utf-8") if (cfg_dir / "log.txt").exists() else ""
    logged = "Stay Logged In" in log
    print(("PASS" if pressed and logged else "FAIL") + f" packaged app pressed it on its own (pressed={pressed}, logged={logged})")
    if not (pressed and logged):
        print(log[-1500:])
    return pressed and logged


if __name__ == "__main__":
    sys.exit(main())
