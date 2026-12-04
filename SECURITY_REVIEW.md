# Calibrated Tables — security review

Version 1.6.0. Written for GGPoker Network Security. The program is a Windows
desktop app (Python 3.13, PySide6) that tiles poker-table windows and draws a
random number on them. This file describes what the current source does. It is
shipped next to the exe in the release zip.

## Plain English

**What it does.** It looks through the list of top-level windows for poker
tables belonging to sites the user has switched on (PokerStars, BetMGM,
FanDuel, and others listed in `calibrated_tables/sites.py`). It moves and
resizes those windows into a grid on one monitor. It draws a small number on
top of each table. The number comes from the operating system's cryptographic
random generator (`secrets`). Optionally, on BetMGM and FanDuel only, and only
while GGPoker is not running, a mouse-wheel turn anywhere on the table is
forwarded to the bet box, and two FanDuel pop-up buttons can be pressed.

**What it does not do.** It does not read, move, resize, restack, click, or
sample a GGPoker window. It can stay open while GGPoker is running, and it
keeps tiling other sites. It does not read cards, bets, chat, or hand
histories. It does not OCR the screen. It does not read or write another
program's memory. It does not inject a DLL. It does not send network traffic,
phone home, auto-update, or check a licence. It does not install a service,
write the registry, add a startup entry, or ask for administrator rights.

**While GGPoker is open.** The header shows "GG restricted" and the tray
shows a short notice. Global hotkeys, the low-level mouse hook, raw-input
wheel watching, posted clicks and wheel messages, and screen-brightness
sampling all turn off, including for other sites. Only moving, resizing, and
z-order of windows that are positively not GG remain. When GGPoker closes,
the disabled features come back. If the process list cannot be read, the same
features stay off and no window is moved. The program does not turn those
features on at startup until a snapshot has succeeded and found no GG process.
There is no command-line flag, setting, or environment variable that disables
this.

## The GG guard and the filter

Policy text and the name lists are in `calibrated_tables/gg.py` (module
docstring at the top of the file, `input_locked` at line 70,
`is_client_exe` at line 85, `launcher_label` at line 109,
`allow_window_action` at line 124, `detect` at line 140). Saved settings that
name a GG executable are dropped on load (`strip_settings`, line 171), called
from `calibrated_tables/config.py`.

**Which processes count.**

| What | How it is recognised |
| --- | --- |
| GG client | Process file name `ggnet.exe`. Also any exe whose name starts with `ggnet` or `ggpoker` (so `ggpoker.exe` and `ggpokerontario.exe` count). |
| PokerOK and Natural8 | Public crash dumps and process listings show these skins running `GGnet.exe` (under `%AppData%\POKEROK`, `%AppData%\NATURAL8`, and `%AppData%\GGPCOM`). Seeing that process enters restricted mode. `pokerok.exe` and `natural8.exe` are refused as well, in case a build uses the skin's name. |
| Ontario / GGPoker.ca | Same client executable. The launcher previously observed with this program is `launcher.exe` under `%AppData%\GGPOKERCA\bin`. The folder name starts with `ggpoker`, which is how the launcher is recognised. |
| Launcher | File name `launcher.exe`, and one of the three folders above it starts with `ggpoker`, `ggpcom`, `ggnet`, `natural8`, `pokerok`, or `clubgg`. Another product's `launcher.exe` (for example under `Rockstar Games`) does not match. |
| ClubGG | `clubgg.exe`. This is a separate NSUS app, not the GGPoker client. It is refused so this program cannot manage it. |

A process named `graphics.exe` or `ggml.exe` does **not** match. The old
"anything starting with gg" rule was narrowed on purpose.

**Startup.** `calibrated_tables/app.py` calls `_gg_reason` (line 86) before
the engine starts (line 131). `engine.set_gg_restricted` (line 224) runs
before `engine.start()`, so hotkeys and the mouse hook are not registered
unless that snapshot succeeded and found no GG process.

**While running.** A 500 ms timer calls `gg_guard` (line 211, started at line
227). A GG process, or a detection error, calls `engine.set_gg_restricted`
(defined at line 227 in `engine.py`). That sets `gg.input_locked`,
unregisters hotkeys, stops the wheel hook and raw-input watch, and suspends
screen sampling (`_apply_input_features`, line 926). The header pill switches
to "GG restricted" (or "GG check failed") and the tray shows one notice. The
scan keeps moving windows that `may_act` allows. When the next check is
clear, the same function turns the features back on.

**Fail closed.** `win32.snapshot_processes` (line 238) raises if the Toolhelp
snapshot fails or is empty. `_gg_reason` turns that into restricted mode, and
the scan moves nothing while the snapshot is failing. `gg.detect` raises
`DetectionError` if it sees `launcher.exe` and cannot read its path. An
unidentified launcher is not treated as "not GG".

**Per-window filter.** `win32.may_act` (line 315) returns false for a GG
client, for `launcher.exe` in a GG folder, for `launcher.exe` with an
unreadable path, when the exe name is empty, and when the process list cannot
be read. These functions return immediately in that case: `move_visible`
(line 364), `place`, `put_behind`, `set_owner`, `add_exstyle`,
`dark_title_bar`, `register_hotkey`. Wheel messages (`wheel.send_wheel_plain`,
line 72) and helper clicks (`uia.post_click`, line 111, and the other
functions in `uia.py`) also return when `gg.input_locked()` is set, so they
do not run for any window during restricted mode. The table scan
(`engine._find_tables`, line 445) skips a blocked window before it reads the
title or the rectangle. The screen sampler skips a blocked window and skips
every window while restricted (`engine.py` lines 154 and 169). `sites.is_table`
(line 121) and `app_enabled` return false for a blocked exe even if a
settings file says it is enabled, so a user cannot tick GG on from the Poker
apps page.

`EnumWindows` still walks every top-level window, because that is how tables
on other sites are found. A GG hwnd is in that list and is then skipped.
The process snapshot includes every process name, including GG's. That read
is the guard. No handle is opened on a GG process.

## Win32 and related APIs

All of these are in `calibrated_tables/win32.py` unless noted. Coordinates
are physical pixels.

**Finding and describing windows (other sites' tables, and our own UI).**

| API | Why |
| --- | --- |
| `EnumWindows` | List top-level windows to find tables. |
| `IsWindow`, `IsWindowVisible`, `IsIconic`, `IsZoomed` | Skip windows that are gone, hidden, or minimized. A zoomed table is restored before a move. |
| `GetWindowTextW`, `GetClassNameW` | Title and class, to tell a table from a lobby. Not called on a window `may_act` rejects. |
| `GetWindowThreadProcessId` | Which process owns a window, so the exe name can be checked. |
| `GetWindowRect`, `GetClientRect`, `ClientToScreen`, `DwmGetWindowAttribute` (`DWMWA_EXTENDED_FRAME_BOUNDS`, `DWMWA_CLOAKED`) | Where the window is, so it can be placed in a slot or so an overlay can follow it. |
| `GetWindow`, `GetAncestor`, `WindowFromPoint`, `GetForegroundWindow`, `GetCursorPos` | Owner/root window, the window under the pointer (wheel routing), and whether the user is dragging. |
| `GetWindowLongPtrW` | Read extended style (skip tool windows). |

**Changing windows.**

| API | Why |
| --- | --- |
| `SetWindowPos` | Move and resize a table into its slot, or place our own overlay. `SWP_NOACTIVATE` so the table does not take focus. Refused for GG. |
| `ShowWindow(SW_RESTORE)` | Un-maximize a table before moving it. Only reached from `move_visible`, which checks `may_act` first. |
| `SetWindowLongPtrW` (`GWLP_HWNDPARENT`, `GWL_EXSTYLE`) | Our overlay becomes an owned window of its table so it stacks with that table and does not take focus. Refused if the owner is a GG window. |
| `DwmSetWindowAttribute` (caption colour) | Dark title bar on **this program's** settings window only. |

**Process list (the GG guard). No process is opened.**

| API | Why |
| --- | --- |
| `CreateToolhelp32Snapshot`, `Process32FirstW`, `Process32NextW` | Pid and exe file name for every process. Same information Task Manager shows. Used to recognise GG and to know which exe owns a table. |
| `NtQuerySystemInformation` (`SystemProcessIdInformation`, class 88) | Full image path of one pid, without `OpenProcess`. Used only to tell GG's `launcher.exe` from another product's `launcher.exe`. |
| `CloseHandle` | Close the Toolhelp snapshot. |

**Screen pixels. Not OCR, and not used on GG windows.**

| API | Why |
| --- | --- |
| `GetDC(NULL)`, `CreateCompatibleDC`, `CreateCompatibleBitmap`, `StretchBlt`, `GetDIBits`, `ReleaseDC`, `DeleteDC`, `DeleteObject` | `sample_luma` (line 448) shrinks one rectangle to a  grid of brightness values. That grid is the action-button area of a table this program is already managing. A large change means the buttons appeared or disappeared ("your turn"), which rolls a new number. `sample_rgb` (line 472) averages a 6×6 patch to see whether a FanDuel checkbox is ticked, and only for the opt-in buy-in helper. Nothing is saved to disk. No OCR library is linked. The sampler checks `may_act` before calling `sample_luma`. |

**Input. No `SendInput`, `SendInput`-style `mouse_event`, or `keybd_event`.**

| API | Why |
| --- | --- |
| `GetAsyncKeyState(VK_LBUTTON)` | Know when the user has released a table they are dragging. |
| `RegisterHotKey` / `UnregisterHotKey` | Three optional global hotkeys (tile, reroll, pause), on this program's hidden window. Not a keyboard hook. Unregistered for the whole time GG is open or the process list cannot be read. |
| `RegisterRawInputDevices` / `GetRawInputData` (`wheel.py`) | A copy of mouse-wheel turns for BetMGM. Raw input does not sit in the mouse path. Injected input (no device) is ignored. Unregistered while GG is open. |
| `SetWindowsHookExW(WH_MOUSE_LL)` (`wheel.py` line 145) | Only while "scroll anywhere" is on, a FanDuel table is being managed, and GG is not running. FanDuel's own hook hides wheel turns from raw input. The hook runs in a tiny child process, passes every event to the next hook, and posts this program a private message for real wheel turns. It is removed when GG starts and when that process exits. |
| `PostMessageW` (`WM_MOUSEWHEEL`, and for the FanDuel helpers `WM_MOUSEMOVE` / `WM_LBUTTONDOWN` / `WM_LBUTTONUP`) | Deliver a wheel turn to a BetMGM or FanDuel bet box, or press one FanDuel pop-up. The real pointer does not move. Refused when `input_locked` is set or `may_act` is false. |
| `ChildWindowFromPointEx`, `ScreenToClient` | Find the child window at the bet box before posting the wheel message. |

**UI Automation (`uia.py`, `comtypes`, `UIAutomationCore.dll`).** Used only by the two opt-in FanDuel helpers (stay-logged-in reminder, and the buy-in pop-up). It reads button names the client exposes (`AutomationId`, name, bounding rectangle) and invokes a button or sets a slider. `snapshot` returns nothing when restricted mode is on or when `may_act` rejects the window. Helpers are off unless the user turns them on, and they do not run while GG is open. They only consider `pokerclient.exe`.

**Our own process only.**

| API | Why |
| --- | --- |
| `GetCurrentProcessId` | Ignore our own windows when scanning for tables. |
| `CreateMutexW` | One running copy. The mutex is released when the process exits. |
| `RegisterWindowMessageW` + `PostMessageW(HWND_BROADCAST)` | A second copy asks the running one to show its window. This replaced a local Qt socket. It is not network I/O. |
| `OpenProcess(SYNCHRONIZE)` (`wheel.py` line 139) | The wheel-hook process waits until **this** program's pid exits, so the hook cannot outlive it. It is not opened on a poker client. |
| `SetCurrentProcessExplicitAppUserModelID` | Taskbar identity for our window. |
| `GetModuleHandleW`, `GetCurrentThreadId`, `GetMessageW`, `PostThreadMessageW`, `CallNextHookEx`, `UnhookWindowsHookEx` | Run and tear down the low-level mouse hook. |

**Not present.** No `ReadProcessMemory`, `WriteProcessMemory`, `OpenProcess` on another application, `VirtualAllocEx`, `CreateRemoteThread`, `SetWindowsHookEx` for anything except the wheel hook above, `BitBlt`/`PrintWindow` of a whole table, OCR, `WinHttp`, `WinINet`, sockets, or a service control manager API.

## Registry, startup, admin, services

There are no registry reads or writes. "Start with Windows" used to create a
per-user Run key; that toggle was removed so a review build has no startup
entry and no registry use. Settings are a JSON file under
`%AppData%\Calibrated Tables\` (or `CT_CONFIG_DIR` in tests).

The packaged exe is built with PyInstaller's `uac_admin=False`
(`Calibrated Tables.spec` line 75), which embeds an `asInvoker` manifest.
`scripts/check_dist.py` fails the build if the exe contains
`requireAdministrator` or is missing `asInvoker`. Nothing installs a Windows
service.

## Network

The application source does not import `socket`, `ssl`, `http`, `urllib`,
`requests`, or `PySide6.QtNetwork`. `tests/test_security.py` fails if it
does. The PyInstaller spec excludes those modules and, after analysis, drops
collected files whose names contain `Qt6Network`, `Qt6WebSockets`,
`Qt6WebEngine`, `_socket`, `_ssl`, `libssl`, or `libcrypto`. CI runs
`scripts/check_dist.py` on the built folder.

Single-instance signalling is the registered window message described above,
not a TCP port and not a named pipe from Qt.

## Dependencies

Runtime (`requirements.txt`), pinned:

- `PySide6-Essentials==6.12.0` — the settings window, tray icon, and overlay widgets.
- `comtypes==1.4.17` — UI Automation for the opt-in FanDuel helpers.

Build only (`requirements-dev.txt`), not imported by the app:

- `pyinstaller==6.22.3`
- `fonttools==4.60.2`, `brotli==1.1.0`, `pillow==12.2.0` — regenerate fonts and icons in `assets/`. The exe ships the files already in `assets/`.

Python 3.13. No other third-party packages.

## Tests that lock this in

`python -m unittest discover -s tests` includes:

- `tests/test_gg.py` — client and launcher names, fail-closed path errors, settings cannot re-enable a GG exe, GG windows are never tables, mutating Win32 calls do nothing when the filter says no, posted input does nothing while restricted mode is on, restricted mode drops and restores hotkeys, the wheel hook, and sampling, and the table scan does not read a blocked window's title.
- `tests/test_security.py` — no network or `winreg` imports; the spec excludes the network modules and sets `uac_admin=False`; GG executable names appear only in `gg.py`.
- `tests/manual/gg_guard_check.py` — stand-in processes named `ggnet.exe` and `launcher.exe` under a `GGPOKERCA` folder. There is no environment variable that makes this ignore a real GG process.

## How to verify a binary against this source

1. Use a tag `vX.Y.Z` that matches `__version__` in `calibrated_tables/__init__.py`. The release workflow refuses a tag that does not match.
2. Read this commit. The behaviour above is the behaviour of that commit.
3. Either build it yourself (`powershell -File build.ps1`, or the PyInstaller command in the workflow) or download the release zip and `SHA256SUMS.txt`.
4. Check the hashes:

       Get-FileHash -Algorithm SHA256 ".\Calibrated Tables.exe"
       Get-FileHash -Algorithm SHA256 .\CalibratedTables-X.Y.Z-windows.zip

   The sums file lists the exe hash and the zip hash, lowercase SHA-256.
5. Confirm the folder contains no `Qt6Network.dll`, `_socket.pyd`, or `_ssl.pyd` (`python scripts/check_dist.py` does this on CI).
6. Confirm the exe manifest says `asInvoker` and not `requireAdministrator` (the same script).

A local build and a CI build can differ by a few timestamp bytes inside the exe, so the published checksum is the CI build attached to the tag, not a build from another machine. Building the same commit yourself is how you confirm the source matches the behaviour; the checksum is how you confirm the zip you downloaded is the one CI produced from that tag.

## Notes for a reviewer

- Window management of **other** sites is the product. The APIs in the tables above are that feature. They are gated so they do not run on GG.
- The wheel hook and the FanDuel helpers are the two places that observe or post input beyond moving a window. Both are limited to BetMGM and FanDuel, both are off or opt-in as described, both are suspended for every window while GG is open, and both call `may_act` before posting.
- Brightness sampling of the action-button area is the only screen read. It is not a capture of the table, it is not stored, and it does not run while GG is open.
- This document was written from the source at this version. It is not a claim about older commits. See the repository history if you need those.
