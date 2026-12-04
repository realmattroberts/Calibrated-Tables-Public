"""The RNG itself, and the logic that decides when to roll a fresh number.

Numbers come from `secrets` (the operating system's cryptographic generator),
so they can't be predicted or nudged.
"""
from __future__ import annotations

import secrets

GRID_COLS, GRID_ROWS = 32, 8   # the action zone is shrunk to this many cells
CELL_DELTA = 28                # luminance change that counts as "this cell changed"
BIG_CHANGE = 0.30              # fraction of cells: buttons appeared or vanished
BIG_CHANGE_HOVER = 0.60        # stricter while the mouse is in the zone (button hover glow)
DRIFT_ABSORB = 0.12            # small changes (timers, animations) fold into the baseline


def roll(lo: int, hi: int) -> int:
    if hi < lo:
        lo, hi = hi, lo
    return lo + secrets.randbelow(hi - lo + 1)


def fmt(n: int, hi: int, leading_zero: bool) -> str:
    if not leading_zero:
        return str(n)
    width = max(2, len(str(hi)) - (1 if hi == 10 ** (len(str(hi)) - 1) else 0))
    return str(n).zfill(width)


class ActionDetector:
    """Watches the action-button area of one table.

    It doesn't know what buttons look like (so theme changes don't matter); it
    only notices when a big part of that area changes and stays changed, which
    is what happens when your action buttons appear.
    """

    def __init__(self) -> None:
        self.baseline: list[int] | None = None
        self.pending = 0

    def reset(self) -> None:
        self.baseline = None
        self.pending = 0

    def feed(self, frame: list[int], mask: list[bool] | None = None, cursor_inside: bool = False) -> bool:
        if not frame:
            return False
        if self.baseline is None or len(self.baseline) != len(frame):
            self.baseline = frame
            self.pending = 0
            return False
        total = changed = 0
        for i, (a, b) in enumerate(zip(frame, self.baseline)):
            if mask is not None and mask[i]:
                continue
            total += 1
            if abs(a - b) > CELL_DELTA:
                changed += 1
        if total == 0:
            return False
        frac = changed / total
        if frac >= (BIG_CHANGE_HOVER if cursor_inside else BIG_CHANGE):
            self.pending += 1
            if self.pending >= 2:          # held for two samples: not a flicker
                self.baseline = frame
                self.pending = 0
                return True
            return False
        self.pending = 0
        if frac < DRIFT_ABSORB:
            self.baseline = frame
        return False
