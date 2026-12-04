"""Which windows are poker tables.

A window is a table when it belongs to an app you marked as a poker app and
it looks like a table (title or shape). Nothing here reads a site's pixels
or theme, so client updates don't break detection.

GGPoker is not a supported site. ``gg.blocked_exe`` makes every GG client
and launcher fail ``is_table`` / ``app_enabled``, whatever the settings say.
See ``gg.py``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import gg

# exe name -> display name. Anything else can be added from the Poker apps page.
# GGPoker and its skins are intentionally absent: this program does not tile them.
KNOWN_APPS: dict[str, str] = {
    "pokerstars.exe": "PokerStars",
    "pokerstarsuk.exe": "PokerStars",
    "pokerclient.exe": "FanDuel / PokerClient",
    "betmgmon.exe": "BetMGM Poker",
    "betmgmpoker.exe": "BetMGM Poker",
    "partypoker.exe": "partypoker",
    "partygaming.exe": "partypoker",
    "borgatapoker.exe": "Borgata Poker",
    "coinpoker.exe": "CoinPoker",
    "americascardroom.exe": "ACR Poker",
    "acrpoker.exe": "ACR Poker",
    "blackchippoker.exe": "BlackChip Poker",
    "888poker.exe": "888poker",
    "winamax.exe": "Winamax",
    "wptglobal.exe": "WPT Global",
    "clubwpt gold.exe": "ClubWPT Gold",   # the real exe name has a space
    "clubwptgold.exe": "ClubWPT Gold",
    "pppoker.exe": "PPPoker",
    "pokerbros.exe": "PokerBros",
}

# Where the RNG sits by default (centre, as a fraction of the table's client area).
# Drag the number to change it; the new spot is saved for that site.
DEFAULT_RNG_POS: dict[str, tuple[float, float]] = {
    "pokerclient.exe": (0.365, 0.808),
    "pokerstars.exe": (0.336, 0.733),
    "betmgmon.exe": (0.299, 0.844),
    "partypoker.exe": (0.299, 0.844),
    "coinpoker.exe": (0.337, 0.838),
}
FALLBACK_RNG_POS = (0.35, 0.82)

# Where the action buttons appear (x, y, w, h as fractions). Bottom-right on
# nearly every client. A site with no saved zone uses this.
FALLBACK_ZONE = (0.55, 0.84, 0.44, 0.15)

_TABLE_WORDS = re.compile(
    r"hold'?em|holdem|\bnlh?e?\b|\bplo\d?\b|omaha|\btable\b|tourn|\bspin|rush|zoom|fast ?fold|bounty"
    r"|\bsng\b|sit ?& ?go|short ?deck|6-max|heads[- ]?up|blinds|\blevel \d|[$€£]\s?\d|\d\s*/\s*[$€£]?\s?\d",
    re.IGNORECASE,
)
_NOT_TABLE_WORDS = re.compile(
    r"lobby|cashier|settings|log ?in|sign ?in|update|news|promotion|hand history|replay|notes|preferences"
    r"|^\s*HH\b|hand ?#"    # hand replayers titled "HH NL Hold'em ..."
    r"|^fanduel\w* poker$"   # FanDuel's lobby "FanduelCA Poker" can be table-shaped (1231x957)
    # A tournament lobby is just the name and buy-in, "Sunday Fifty Stack $55". Its tables add
    # " : Buy-in $55 - Blinds 20,000 | 40,000 - Table 26/..."; cash tables have stakes "$2 / $5".
    r"|^(?!.* - )[^/|:]*\s[$€£]\s?[\d.,]+[km]?(\s*[\[(][^\])]*[\])])*$"
    r"|^clubwpt gold\b",     # ClubWPT's lobby "ClubWPT Gold | Poker Training"; tables start "Ring Game (NLHE)"
    re.IGNORECASE,
)


@dataclass(frozen=True)
class WindowFacts:
    hwnd: int
    exe: str
    title: str
    w: int
    h: int


def app_name(exe: str, apps_cfg: dict) -> str:
    entry = apps_cfg.get(exe) or {}
    return entry.get("name") or KNOWN_APPS.get(exe) or exe.removesuffix(".exe")


def app_enabled(exe: str, apps_cfg: dict) -> bool:
    if gg.blocked_exe(exe):
        return False
    entry = apps_cfg.get(exe)
    if entry is not None and "enabled" in entry:
        return bool(entry["enabled"])
    return exe in KNOWN_APPS


def not_a_table_title(title: str) -> bool:
    """Titles that are never tables: lobbies, cashiers, hand replayers...

    Hand replayers reuse the table's title plus trailing spaces (for example
    "HH ... $2 / $5  " or "Montreal 165 - NL Hold'em - C$5/C$10 "); real table
    titles never end in one.
    """
    return title != title.rstrip() or bool(_NOT_TABLE_WORDS.search(title.strip()))


# Clients whose table titles always name the game or stakes, so a window titled without
# any is never a table, whatever its shape. Their tournament lobbies are table-shaped and
# titled with just the name: FanDuel "Sunday Mini Cooldown" (table "Sunday Mini Cooldown
# 48589456 | NL Hold'em | Level 15 | 225/450 | ...").
TITLE_ONLY_APPS = {"pokerclient.exe"}


def still_a_table(exe: str, title: str) -> bool:
    """Re-check for a window already taken as a table: only its title can say otherwise."""
    if gg.blocked_exe(exe) or not_a_table_title(title):
        return False
    return exe not in TITLE_ONLY_APPS or bool(_TABLE_WORDS.search(title))


def is_table(f: WindowFacts, site_cfg: dict | None = None) -> bool:
    if gg.blocked_exe(f.exe):
        return False
    site_cfg = site_cfg or {}
    t = f.title.strip()
    if not t or f.w < 280 or f.h < 200:
        return False
    low = t.lower()
    if any(s and s.lower() in low for s in site_cfg.get("ignore", [])):
        return False
    if not_a_table_title(f.title):
        return False
    aspect = f.w / f.h
    if _TABLE_WORDS.search(t):
        return 0.9 <= aspect <= 2.2
    return f.exe not in TITLE_ONLY_APPS and 1.25 <= aspect <= 1.55


# Where the bet amount box is (centre, fraction of the client area), for "scroll anywhere
# to change the bet". BetMGM and FanDuel were measured on a live table (FanDuel: the
# "BB 3" box left of PokerActionSlider). Drag the marker in Adjust positions if a
# client update moves them.
DEFAULT_BET_POS: dict[str, tuple[float, float]] = {
    "betmgmon.exe": (0.920, 0.858),
    "betmgmpoker.exe": (0.920, 0.858),
    "partypoker.exe": (0.920, 0.858),
    "pokerclient.exe": (0.689, 0.891),
}
FALLBACK_BET_POS = (0.92, 0.86)
WHEEL_APPS_DEFAULT = ["betmgmon.exe", "pokerclient.exe"]


# Split mode (layout.split_zones): the site whose tables get the box, unless you pick another.
SPLIT_APPS_DEFAULT = ["clubwpt gold.exe", "clubwptgold.exe"]


def bet_pos(exe: str, sites_cfg: dict) -> tuple[float, float]:
    p = (sites_cfg.get(exe) or {}).get("bet_pos")
    if p and len(p) == 2:
        return float(p[0]), float(p[1])
    return DEFAULT_BET_POS.get(exe, FALLBACK_BET_POS)


def rng_on(exe: str, sites_cfg: dict) -> bool:
    """Whether this site's tables get an RNG (on unless you've switched it off for the site)."""
    return bool((sites_cfg.get(exe) or {}).get("rng", True))


def rng_pos(exe: str, sites_cfg: dict) -> tuple[float, float]:
    p = (sites_cfg.get(exe) or {}).get("rng_pos")
    if p and len(p) == 2:
        return float(p[0]), float(p[1])
    return DEFAULT_RNG_POS.get(exe, FALLBACK_RNG_POS)


def zone(exe: str, sites_cfg: dict) -> tuple[float, float, float, float]:
    z = (sites_cfg.get(exe) or {}).get("zone")
    if z and len(z) == 4:
        return tuple(float(v) for v in z)  # type: ignore[return-value]
    return FALLBACK_ZONE
