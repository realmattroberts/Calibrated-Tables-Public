"""One running copy: launches at the same moment leave exactly one, and a killed copy leaves no lock.

    python tests/manual/instance_check.py

Throwaway config, every poker app off, no hotkeys, so no real table is touched and it
doesn't clash with a copy you have open. Set CT_APP_EXE to the packaged exe to test the build.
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
from calibrated_tables import sites  # noqa: E402

COPIES = 4
failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("PASS " if ok else "FAIL ") + what, flush=True)
    if not ok:
        failures.append(what)


def main() -> int:
    cfg_dir = Path(tempfile.mkdtemp(prefix="ct-instance-"))
    (cfg_dir / "settings.json").write_text(json.dumps({
        "apps": {exe: {"enabled": False} for exe in sites.KNOWN_APPS}, "wheel": {"enabled": False},
        "helpers": {"fd_stay_logged_in": False, "fd_auto_buyin": False},
        "hotkeys": {"tile": "", "reroll": "", "pause": ""}, "ui": {"start_minimized": True, "seen_tray_tip": True}}))
    env = dict(os.environ, CT_CONFIG_DIR=str(cfg_dir))
    exe = os.environ.get("CT_APP_EXE")
    cmd = ([exe] if exe else [sys.executable, "-m", "calibrated_tables"]) + ["--minimized"]
    log = cfg_dir / "log.txt"

    def starts() -> int:
        return log.read_text(encoding="utf-8").count(" start ") if log.exists() else 0

    procs = []
    try:
        procs = [subprocess.Popen(cmd, cwd=ROOT, env=env) for _ in range(COPIES)]
        time.sleep(10)
        alive = [p for p in procs if p.poll() is None]
        check(len(alive) == 1, f"{COPIES} launches at once leave one copy ({len(alive)} running)")
        check(starts() == 1, f"only one copy got as far as starting ({starts()} in the log)")

        late = subprocess.Popen(cmd, cwd=ROOT, env=env)
        procs.append(late)
        try:
            late.wait(15)
        except subprocess.TimeoutExpired:
            pass
        check(late.poll() is not None, "a later launch leaves too")

        for p in procs:
            if p.poll() is None:
                p.kill()
                p.wait(5)
        before = starts()
        after_kill = subprocess.Popen(cmd, cwd=ROOT, env=env)
        procs.append(after_kill)
        time.sleep(6)
        check(after_kill.poll() is None and starts() == before + 1, "it starts again after the running copy is killed")
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()
    print("ALL PASS" if not failures else f"{len(failures)} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
