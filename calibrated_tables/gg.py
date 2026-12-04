"""GGPoker non-interaction policy.

Calibrated Tables must never tile, move, resize, minimize, restack, click,
capture, read the UI of, or otherwise act on a GGPoker window or process.
That includes the Ontario / .ca client and the PokerOK and Natural8 skins,
which run the same client executable.

The program may keep running while GG is open, so other sites can still be
tiled. It never acts on a GG window. While a GG process is running, or while
the process list cannot be read, it is in restricted mode: no mouse hook, no
global hotkeys, no posted clicks or wheel messages, and no screen sampling.
Only move, resize, and z-order of windows that are positively not GG remain.
If a window's process cannot be identified, it is refused. There is no
setting, command-line switch, or environment variable that disables this.

``win32.may_act`` is that per-window refusal. ``input_locked`` is the
restricted-mode latch the wheel and helper code check before posting input.

Names below were checked against public process listings and crash dumps,
not guessed:

* ``GGnet.exe`` is the client. Published paths include
  ``%AppData%\\GGPCOM``, ``%AppData%\\NATURAL8``, ``%AppData%\\POKEROK``,
  and ``Program Files\\GGPoker``. A Natural8 crash dump names
  ``GGPCOM\\bin\\Loader\\GGnet.exe``. This repo previously observed the
  Ontario launcher at ``%AppData%\\GGPOKERCA\\bin\\launcher.exe``.
* ``launcher.exe`` is the launcher only when a parent folder is one of
  those install folders. Another product's ``launcher.exe`` is ignored.
* ``ggpoker.exe``, ``ggpokerontario.exe``, and similar ``ggnet*`` /
  ``ggpoker*`` file names are treated as the client so a renamed build
  is not managed. ``natural8.exe``, ``pokerok.exe``, and ``clubgg.exe``
  are blocked as well. Public dumps show Natural8 and PokerOK running
  ``GGnet.exe``; the extra names are here so a skin-named process is
  still refused. ClubGG is a separate NSUS app, not the GGPoker client,
  and is refused so this program cannot manage it either.
"""
from __future__ import annotations

# File names that are the GG client, or that must never be managed.
# Comparison is case-insensitive and includes the ".exe".
_EXPLICIT_CLIENTS = frozenset({
    "ggnet.exe",
    "ggpoker.exe",
    "natural8.exe",
    "pokerok.exe",
    "clubgg.exe",
})

# Stems (no ".exe") that are GG client builds. "ggpokerontario.exe" matches
# "ggpoker". "graphics.exe" and "ggml.exe" do not.
_CLIENT_STEM_PREFIXES = ("ggnet", "ggpoker")

# launcher.exe is only GG's when a folder just above it matches these.
# Checked against the three directories above the file, so a user-name
# folder further up the path cannot decide it.
_LAUNCHER_DIR_PREFIXES = ("ggpoker", "ggpcom", "ggnet", "natural8", "pokerok", "clubgg")

LAUNCHER_EXES = frozenset({"launcher.exe"})


class DetectionError(Exception):
    """The GG check could not be finished. Callers must enter restricted mode."""


# Restricted mode: system-wide input features must not run. Set from the UI
# thread when GG is present or detection fails; read from the helper thread.
_input_locked = False


def input_locked() -> bool:
    """True while hooks, hotkeys, posted input, and screen sampling must stay off."""
    return _input_locked


def set_input_locked(on: bool) -> None:
    global _input_locked
    _input_locked = bool(on)


def _stem(exe: str) -> str:
    e = (exe or "").strip().lower()
    return e[:-4] if e.endswith(".exe") else e


def is_client_exe(exe: str) -> bool:
    """True if this process file name is a GG client (or a blocked skin name)."""
    e = (exe or "").strip().lower()
    if e in _EXPLICIT_CLIENTS:
        return True
    stem = _stem(e)
    return any(stem.startswith(p) for p in _CLIENT_STEM_PREFIXES)


def blocked_exe(exe: str) -> bool:
    """True if this program must never treat windows of this exe as tables.

    ``launcher.exe`` is included so a saved setting cannot opt it in. Whether
    a particular ``launcher.exe`` is GG's is decided from its path
    (``launcher_label`` / ``allow_window_action``).
    """
    e = (exe or "").strip().lower()
    return is_client_exe(e) or e in LAUNCHER_EXES


def _gg_dir(name: str) -> bool:
    return any(name.startswith(p) for p in _LAUNCHER_DIR_PREFIXES)


def launcher_label(path: str) -> str:
    """Short path if this is GG's launcher, else ``""``.

    The file name must be ``launcher.exe``. A folder in the three directories
    above it must be a known GG install folder (``GGPOKERCA``, ``GGPCOM``,
    ``POKEROK``, ``NATURAL8``, and the same prefixes).
    """
    parts = (path or "").lower().replace("/", "\\").split("\\")
    if not parts or parts[-1] not in LAUNCHER_EXES:
        return ""
    if any(_gg_dir(d) for d in parts[-4:-1]):
        return "\\".join(parts[-3:])
    return ""


def allow_window_action(exe: str, path: str | None = None) -> bool:
    """Whether window management may act on a window from this process.

    Fail closed: an empty exe, a GG client, or ``launcher.exe`` with a GG
    path or no path, is refused. ``path`` is only needed for ``launcher.exe``.
    Our own process is not passed here; ``win32.may_act`` allows it first.
    """
    e = (exe or "").strip().lower()
    if not e or is_client_exe(e):
        return False
    if e in LAUNCHER_EXES:
        if not path or launcher_label(path):
            return False
    return True


def detect(procs: dict, path_of) -> str:
    """Return the GG client or launcher found in ``procs``, or ``""``.

    ``procs`` maps pid to exe file name (or is a list of names). ``path_of(pid)``
    returns that process's image path. Raises ``DetectionError`` if a
    ``launcher.exe`` is seen and its path cannot be read: an unidentified
    launcher is not treated as "not GG".
    """
    if procs is None:
        raise DetectionError("no process list")
    items = procs.items() if isinstance(procs, dict) else ((0, n) for n in procs)
    for pid, name in items:
        exe = (name or "").strip().lower()
        if is_client_exe(exe):
            return exe
        if exe not in LAUNCHER_EXES:
            continue
        if path_of is None:
            raise DetectionError(f"could not read path of {exe} pid {pid}")
        try:
            path = path_of(pid)
        except Exception as e:
            raise DetectionError(f"could not read path of {exe} pid {pid}") from e
        if not path:
            raise DetectionError(f"could not read path of {exe} pid {pid}")
        label = launcher_label(path)
        if label:
            return label
    return ""


def strip_settings(cfg: dict) -> dict:
    """Remove GG executables from a settings dict so they cannot be turned back on."""
    apps = cfg.get("apps")
    if isinstance(apps, dict):
        for exe in list(apps):
            if blocked_exe(exe):
                del apps[exe]
    sites = cfg.get("sites")
    if isinstance(sites, dict):
        for exe in list(sites):
            if blocked_exe(exe):
                del sites[exe]
    split = (cfg.get("layout") or {}).get("split") or {}
    if isinstance(split.get("apps"), list):
        split["apps"] = [a for a in split["apps"] if not blocked_exe(a)]
    wheel = cfg.get("wheel") or {}
    for key in ("apps", "hook_apps"):
        if isinstance(wheel.get(key), list):
            wheel[key] = [a for a in wheel[key] if not blocked_exe(a)]
    return cfg
