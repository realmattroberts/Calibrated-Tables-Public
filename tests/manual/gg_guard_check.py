"""GG restricted mode: the app stays up when GG starts, and logs that input features are off.

    python tests/manual/gg_guard_check.py

Renamed copies of the venv's pythonw, sleeping, stand in for GG: one named ggnet.exe
(the client) and one launcher.exe in a GGPOKERCA folder (the launcher). Another
program's launcher.exe must not enter restricted mode. Run this when the real GG
client is not running: there is no switch that makes the guard ignore a real GG process.
Throwaway config, no tables, no hotkeys. Set CT_APP_EXE to test the packaged exe.
"""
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
from calibrated_tables import sites  # noqa: E402

failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("PASS " if ok else "FAIL ") + what, flush=True)
    if not ok:
        failures.append(what)


def stand_in(folder: Path, name: str) -> Path:
    """A copy of pythonw called `name` in folder; it finds Python through pyvenv.cfg one level up."""
    venv = Path(sys.prefix)
    folder.mkdir(parents=True)
    shutil.copy(venv / "pyvenv.cfg", folder.parent / "pyvenv.cfg")
    exe = folder / name
    shutil.copy(venv / "Scripts" / "pythonw.exe", exe)
    return exe


def round_trip(cmd: list[str], env: dict, log: Path, fake: Path, seen_as: str) -> None:
    """App running -> fake GG starts -> restricted mode, app stays up -> GG exits -> mode clears."""
    app = subprocess.Popen(cmd, cwd=ROOT, env=env)
    gg = None
    try:
        time.sleep(4)
        check(app.poll() is None, f"[{seen_as}] app running while GG is closed")
        gg = subprocess.Popen([str(fake), "-c", "import time; time.sleep(60)"])
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline and f"GG restricted on ({seen_as})" not in log.read_text(encoding="utf-8"):
            time.sleep(0.1)
        check(gg.poll() is None, f"[{seen_as}] stand-in is running")
        check(app.poll() is None, f"[{seen_as}] app stays up while GG is open")
        check(f"GG restricted on ({seen_as})" in log.read_text(encoding="utf-8"), f"[{seen_as}] log enters restricted mode")
        offs = log.read_text(encoding="utf-8").count("GG restricted off")
        gg.kill()
        gg.wait(5)
        gg = None
        deadline = time.monotonic() + 4
        text = ""
        while time.monotonic() < deadline:
            text = log.read_text(encoding="utf-8")
            if text.count("GG restricted off") > offs:
                break
            time.sleep(0.1)
        check(text.count("GG restricted off") > offs, f"[{seen_as}] log leaves restricted mode")
        check(app.poll() is None, f"[{seen_as}] app still running after GG exits")
    finally:
        for p in (app, gg):
            if p is not None and p.poll() is None:
                p.kill()


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="ct-gg-"))
    fake_client = stand_in(tmp / "client" / "Scripts", "ggnet.exe")
    fake_launcher = stand_in(tmp / "GGPOKERCA" / "bin", "launcher.exe")
    other_launcher = stand_in(tmp / "SomeGame" / "bin", "launcher.exe")
    cfg_dir = tmp / "cfg"
    cfg_dir.mkdir()
    (cfg_dir / "settings.json").write_text(json.dumps({
        "apps": {exe: {"enabled": False} for exe in sites.KNOWN_APPS}, "wheel": {"enabled": False},
        "hotkeys": {"tile": "", "reroll": "", "pause": ""}, "ui": {"start_minimized": True, "seen_tray_tip": True}}))
    env = dict(os.environ, CT_CONFIG_DIR=str(cfg_dir))
    exe = os.environ.get("CT_APP_EXE")
    cmd = ([exe] if exe else [sys.executable, "-m", "calibrated_tables"]) + ["--minimized"]
    log = cfg_dir / "log.txt"

    # Another program's launcher.exe must not close it.
    app = subprocess.Popen(cmd, cwd=ROOT, env=env)
    other = None
    try:
        time.sleep(4)
        other = subprocess.Popen([str(other_launcher), "-c", "import time; time.sleep(60)"])
        time.sleep(2)
        check(app.poll() is None, "another program's launcher.exe leaves it running")
        text = log.read_text(encoding="utf-8") if log.exists() else ""
        check("GG restricted on" not in text, "another program's launcher.exe does not restrict it")
    finally:
        for p in (app, other):
            if p is not None and p.poll() is None:
                p.kill()

    round_trip(cmd, env, log, fake_client, "ggnet.exe")
    round_trip(cmd, env, log, fake_launcher, r"ggpokerca\bin\launcher.exe")
    print("ALL PASS" if not failures else f"{len(failures)} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
