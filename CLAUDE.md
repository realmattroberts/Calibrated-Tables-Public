# Calibrated Tables

Windows table tiling and an RNG overlay (Python, PySide6). It may run while
GGPoker is open. It never acts on a GGPoker window, and hooks, hotkeys, and
posted input stay off until GGPoker closes. Read `README.md` and
`SECURITY_REVIEW.md`.

## Rules

- **No network code.** No sockets, HTTP, update checks, telemetry, or licence
  calls. Single-instance signalling is a Win32 registered window message
  (`win32.register_message`), not `QLocalServer`.
- **GGPoker.** Detection, restricted mode, and the window filter live in
  `calibrated_tables/gg.py`. Do not add a switch that disables them, do not
  exit the app merely because GG is running, and do not add GG executables to
  `sites.KNOWN_APPS` or to any tiling path.
- **Tests.** `python -m unittest discover -s tests`. Manual checks under
  `tests/manual/` use a throwaway `CT_CONFIG_DIR`, off-screen fake tables, and
  hotkeys turned off. Do not point a test at a real poker client's windows.
- **Build.** `powershell -File build.ps1`. It refuses to build while
  `*-desktop.*` sync-conflict copies are in the tree.

## Git

Private repo `realmattroberts/Calibrated-Tables` until it is made public for
review. `.gitignore` keeps out `build/`, `dist/`, executables, and virtualenvs.
