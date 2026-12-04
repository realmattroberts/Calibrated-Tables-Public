"""Settings: one JSON file in %APPDATA%\\Calibrated Tables\\settings.json.

Missing keys are filled from DEFAULTS, so old files keep working after updates.
Set CT_CONFIG_DIR to use another folder (the tests do).
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

from . import gg, sites

APP_NAME = "Calibrated Tables"
CONFIG_DIR = Path(os.environ.get("CT_CONFIG_DIR") or Path(os.environ.get("APPDATA", Path.home())) / APP_NAME)
CONFIG_FILE = CONFIG_DIR / "settings.json"

DEFAULTS: dict = {
    "paused": False,
    "layout": {
        "mode": "grid",          # "grid" (fixed cols x rows), "auto" (grows with tables) or "split"
        "split": {               # mode "split": a box of spots kept for one site (to record it), the rest for the others
            "apps": list(sites.SPLIT_APPS_DEFAULT),
            "box_cols": 2,       # the box is box_cols x rows, at `side` of the grid
            "other_cols": 4,     # columns beside it for every other site (the most, when other_auto)
            "other_auto": True,  # start 2 columns wide and add columns as the other sites' tables open
            "rows": 2,
            "side": "right",     # left | right
        },
        "auto_start": 2,         # auto mode's smallest grid: 0 = 1 table, 1 = 2 across, 2 = 2x2
        "cols": 2,
        "rows": 2,
        "monitor": "",           # device name, e.g. \\.\DISPLAY2; "" = main screen
        "fit": True,             # biggest tables that fit, else table_width
        "table_width": 965,
        "align": "center",       # left | center | right
        "gap": 0,                # px between tables; negative overlaps
        "aspect": 1.385,         # width / height of a table slot
        "work_area": None,       # [x, y, w, h] override (testing)
    },
    "tiling": {
        "enabled": True,
        "auto_tile_new": True,
        "drag_swap": True,
        "fill_gaps": False,      # when a table closes, slide later tables forward
    },
    "rng": {
        "enabled": True,
        "min": 1,
        "max": 100,
        "trigger": "action",     # action | timer | manual
        "timer_seconds": 15,
        "leading_zero": True,
        "show_label": True,
        "size": 100,             # percent
    },
    "apps": {},                  # exe -> {"enabled": bool, "name": str}
    "sites": {},                 # exe -> {"rng": bool (default on), "rng_pos": [x, y], "zone": [x, y, w, h], "ignore": [title substrings]}
    "hotkeys": {
        "tile": "Ctrl+Alt+T",
        "reroll": "Ctrl+Alt+R",
        "pause": "Ctrl+Alt+P",
    },
    "wheel": {                   # scroll anywhere on a table to change the bet (wheel.py)
        "enabled": True,
        "apps": ["betmgmon.exe", "pokerclient.exe"],
        "hook_apps": ["pokerclient.exe"],   # these hide wheel turns from raw input; seen via a hook (wheel.py)
    },
    "helpers": {                 # opt-in pop-up clickers (helpers.py); all off by default
        "fd_stay_logged_in": False,
        "fd_auto_buyin": False,
    },
    "ui": {"seen_tray_tip": False, "start_minimized": False, "close_to_tray": True},
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load() -> dict:
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return gg.strip_settings(_merge(DEFAULTS, data))
    except (OSError, ValueError):
        pass
    return gg.strip_settings(copy.deepcopy(DEFAULTS))


def save(cfg: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    os.replace(tmp, CONFIG_FILE)
