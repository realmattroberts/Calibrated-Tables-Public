# Calibrated Tables

Table tiling and an RNG overlay for poker clients on Windows. It keeps tables in a
grid and draws a random number on each one.

It has no internet access, no licence server, no auto-updater, no background service,
no admin rights, and no registry or startup entry. It moves table windows and draws
a number on top of them. It does not inject into a poker client or read its memory.
The source in this repository is what the packaged exe is built from.
`SECURITY_REVIEW.md` is the longer description written for a security review.

## GGPoker

Calibrated Tables can stay open while you play GGPoker. It keeps tiling other
sites. It does not read, move, resize, click, or sample a GGPoker window.

While the GG client or its launcher is running, the header shows **GG restricted**
and a tray notice appears. Global hotkeys, the FanDuel mouse hook, wheel messages,
button helpers, and screen sampling are all off, including on other sites. Only
moving and resizing non-GG tables remains. Those features come back when GG closes.

If the process list cannot be read, the same features stay off and no window is
moved. The program does not start in normal mode until a snapshot has succeeded
and found no GG process. There is no setting that turns this off.

The client executable is `GGnet.exe`. That is the process used by GGPoker, the
Ontario / .ca client, and the PokerOK and Natural8 skins. The launcher is
`launcher.exe` in an install folder such as `GGPOKERCA`, `GGPCOM`, `POKEROK`, or
`NATURAL8`. Details and file references are in `SECURITY_REVIEW.md`.

## Run it

Double-click **Calibrated Tables** on the desktop (made by `build.ps1`), or run a
build from a [GitHub release](https://github.com/realmattroberts/Calibrated-Tables/releases).
Closing the window keeps it running in the tray (switch that off under Hotkeys &
startup). To close it completely, use **Quit** at the top of the window or
right-click the tray icon → Quit. **Pause** (Ctrl+Alt+P) stops tiling and hides
the numbers without quitting.

**Quit any other table tiler first.** Two tilers fighting over the same windows
makes both of them look broken.

From source (Python 3.13 + PySide6):

    python -m venv %USERPROFILE%\.venvs\calibrated-tables
    %USERPROFILE%\.venvs\calibrated-tables\Scripts\pip install -r requirements.txt
    %USERPROFILE%\.venvs\calibrated-tables\Scripts\python -m calibrated_tables

## Using it

| Page | What it's for |
| --- | --- |
| Tables | Pick a grid (1, 2, 3, 2×2 … 6×2, **Auto** or **Split**), the screen, the table size and alignment. The preview shows which spot each table is in. |
| RNG | Number range, two-digit display, size, and when a new number is rolled. |
| Poker apps | Tick which apps are poker clients. Untick an app's **RNG** box to play that site with no number (its tables still tile). **Pick a table…** adds any site you don't see. Optional **helpers** (off by default) press specific pop-ups for you, e.g. FanDuel's "Stay Logged In". |
| Hotkeys & startup | Global hotkeys and Start with Windows. |
| Safety | What it does and doesn't do, and where settings live. |

**Tiling.** New tables drop into the next free spot. Drag a table onto another one to
swap them. Drag a table to a different screen to take it out of the grid; **Tile
tables now** (Ctrl+Alt+T) puts everything back. With more tables than spots, extras
stack on the first spots. Some clients will not shrink a table below a fixed size.
When a table refuses its spot that way twice in a row, every spot grows to that size
and the tables overlap evenly, still on the screen. The spots go back to normal when
those tables close or the grid gets bigger spots again. A table that stays bigger
than a size its site's tables have already taken on that screen is left as it is,
and no spot changes.

**Auto** picks the grid from how many tables are open: 2×2 for up to 4, 3×2 for up to 6,
4×2 for up to 8, and so on up to 8×2 (the smallest grid can be 1, 2 or 2×2). It steps back
down as tables close. When the grid changes shape, tables keep their row and column where
that spot still exists. While the shape stays the same, a closed table just leaves its
spot empty, unless "slide the others up" is switched on.

**Split** is for playing several sites while recording one of them. The 2×2 box against
the right edge of the screen is only for that site's tables (ClubWPT Gold unless you pick
another) and never moves or changes size, so a recording of that area shows nothing else.
Every other site's tables go in the rest of the screen, centred in it, filling from next to
the box outward. That side grows like Auto: a 2×2 of full-size tables up to 4 tables, 3×2 up
to 6, then 4×2 (the most columns is a setting), and back down as tables close. Switch
"Grow the other side" off for a fixed number of columns. The two sides are sized separately:
more columns makes the other sites' tables smaller and leaves the box exactly as it was.
Extras stack on their own side, and a table dragged onto the other side goes back. The
Tables page shows the box's size and position on the screen for the recorder. The box can
be on the left instead, and the other sites can have 1 to 6 columns.

**RNG.** Click a number for a new one (in every mode). Ctrl+Alt+R rerolls every table.
Drag a number with either mouse button to move it; right-click without moving for its
menu. Its position is saved per site as a share of the table, so it follows the table at
any size. *When it's my turn* watches the area where your action buttons
appear and rolls when that area changes a lot (buttons appear or vanish). It ignores
small changes such as timers and button hover glow, and it pauses on a table that's
covered by another window. Use **Adjust positions** to drag the dashed box over the
Fold / Call / Raise buttons if a site puts them somewhere else.

Numbers come from Python's `secrets` module (the OS cryptographic generator).

**When a site updates its client.** Detection doesn't depend on themes or pixels, so
updates normally change nothing. If one moves the action buttons or you want the number
elsewhere, redo **Adjust positions** for that site. If a lobby is ever mistaken for a
table, select it under Poker apps → Tables found → **That's not a table**.

**Mouse wheel.** BetMGM and FanDuel only take the wheel over their bet box. With
"Scroll anywhere" on (Poker apps page, on by default) a wheel turn anywhere on their
tables goes to the bet box as a plain wheel message (pointer stays put, nothing
simulated). BetMGM turns are seen through
Windows raw input (a copy; can't slow the mouse). FanDuel's client hides its turns
from raw input with its own mouse hook, so for FanDuel there's a low-level hook of our
own on a dedicated thread (re-installed when a FanDuel table opens, so it runs first).
The round scroll-target marker in RNG > Adjust positions moves the bet-box spot.

**Helpers (opt-in, Poker apps page).** FanDuel "Stay Logged In": presses the 30-minute
reminder. FanDuel auto buy-in: slider to the max, ticks Remember + Auto Top-up if empty,
presses Play, and only presses Play once the amount has really reached the max.

## Hotkeys

| Keys | Action |
| --- | --- |
| Ctrl+Alt+T | Tile tables now |
| Ctrl+Alt+R | New number on every table |
| Ctrl+Alt+P | Pause / resume |

Change them under Hotkeys & startup.

## Settings

`%APPDATA%\Calibrated Tables\settings.json` (plus `log.txt`). Delete the file to reset.

`log.txt` also gets a `minimized:` line whenever tables are minimized: which tables, which
other programs went down at the same moment, which stayed up, and what was in front
before and after (program names only for other windows, never their titles). Everything
going down at once is Windows' "show desktop" (Win+D, Win+M, a three-finger swipe down).

## Layout

| Path | What |
| --- | --- |
| `calibrated_tables\gg.py` | GGPoker policy: which processes count, fail-closed detection, the window filter |
| `calibrated_tables\win32.py` | ctypes calls: list/move windows, monitors, screen sampling, hotkeys |
| `calibrated_tables\sites.py` | which windows are tables; known poker apps; default RNG positions |
| `calibrated_tables\layout.py` | grid maths (pure) |
| `calibrated_tables\rng.py` | the RNG and the "your turn" detector (pure) |
| `calibrated_tables\engine.py` | finds tables, keeps them in slots, drag-to-swap, overlays, hotkeys |
| `calibrated_tables\overlay.py` | the RNG badge and action-zone frame drawn on each table |
| `calibrated_tables\ui.py` | the settings window |
| `calibrated_tables\brand.py` | Calibrated Poker colours, fonts, stylesheet |
| `assets\` | bundled logo, icon, Geist + Instrument Sans fonts (`scripts\make_brand_assets.py`) |

## Tests

    python -m unittest discover -s tests

`tests\manual\live_check.py` runs the real app against fake tables placed off-screen
(drag-to-swap, overflow, closing, dragging away); `tests\manual\auto_check.py` walks the
Auto grid through 2×2 → 3×2 → 4×2 and back; `tests\manual\min_size_check.py` goes 4 → 6 → 4
with tables that won't go below ~1120×840;
`tests\manual\split_check.py` runs Split with fake tables from two differently named
programs; `tests\manual\minimize_check.py` minimizes a stand-in program, one table, then
everything (without activating anything) and checks the tables and the `minimized:` log
line. Those take `CT_APP_EXE` to test a packaged build.
`tests\manual\gg_guard_check.py` checks restricted mode with stand-in processes
named `ggnet.exe` and `launcher.exe` in a `GGPOKERCA` folder. The app stays
running and logs `GG restricted on`. Run it when the real GG client is not
already open: nothing in the program disables that check.
`tests\manual\detect_check.py` checks "when it's my turn" with one fake table.

## Build

    powershell -File build.ps1

Creates the build venv on first run, runs the tests, builds
`dist\Calibrated Tables\Calibrated Tables.exe`, and points the desktop shortcut at it. If the
app was running it's closed for the build and restarted in the tray afterwards.

GitHub Actions (`.github/workflows/release.yml`) runs the same tests and build on
`windows-latest` for pull requests and for `main`. A tag `v*` whose name matches
`__version__` (for example `v1.6.0`) also publishes a GitHub Release with the zip
and `SHA256SUMS.txt`. How to check that zip against this source is in
`SECURITY_REVIEW.md`.

### On another computer

Needs Git and Python 3.13 (`winget install Git.Git Python.Python.3.13`). Then:

    git clone https://github.com/realmattroberts/Calibrated-Tables.git
    cd Calibrated-Tables
    powershell -ExecutionPolicy Bypass -File build.ps1

That builds the exe there and puts **Calibrated Tables** on that computer's desktop. To
update later: `git pull`, then `build.ps1` again. Settings are per computer.
