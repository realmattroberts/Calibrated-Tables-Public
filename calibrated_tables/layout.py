"""Grid geometry. Pure functions, so they are easy to test.

Slots are the *visible* table rects (the engine compensates for Windows'
invisible borders when it moves a window). Slot order is row by row, left to
right, top to bottom.
"""
from __future__ import annotations

from .win32 import Rect

PRESETS: list[tuple[str, int, int]] = [
    ("1", 1, 1), ("2", 2, 1), ("3", 3, 1), ("2×2", 2, 2),
    ("3×2", 3, 2), ("4×2", 4, 2), ("5×2", 5, 2), ("6×2", 6, 2),
]


def _axis(total: int, size: int, n: int, gap: int, align: str) -> list[int]:
    """Start offsets along one axis. Overlaps evenly when the tables don't fit."""
    if n <= 1:
        free = total - size
        return [max(0, {"left": 0, "right": free}.get(align, free // 2))]
    span = n * size + (n - 1) * gap
    if span <= total:
        free = total - span
        start = {"left": 0, "right": free}.get(align, free // 2)
        return [start + i * (size + gap) for i in range(n)]
    step = (total - size) / (n - 1)
    return [round(i * step) for i in range(n)]


def table_size(work: Rect, cols: int, rows: int, aspect: float, fit: bool, table_width: int, gap: int) -> tuple[int, int]:
    if fit:
        w = min((work.w - (cols - 1) * gap) / cols, ((work.h - (rows - 1) * gap) / rows) * aspect)
    else:
        w = min(table_width, work.w, work.h * aspect)
    w = max(200, int(w))
    return w, int(w / aspect)


def grid_slots(work: Rect, cols: int, rows: int, aspect: float = 1.385, fit: bool = True,
               table_width: int = 965, align: str = "center", gap: int = 0,
               min_size: tuple[int, int] | None = None) -> list[Rect]:
    """`min_size`: the smallest a table in the grid will go. Spots are at least that
    big, overlapping evenly if they don't all fit."""
    cols, rows = max(1, cols), max(1, rows)
    w, h = table_size(work, cols, rows, aspect, fit, table_width, gap)
    if min_size:
        w, h = max(w, min_size[0]), max(h, min_size[1])
    xs = _axis(work.w, w, cols, gap, align)
    # Centre vertically, but a few spare px go at the bottom (else a 1 px line of desktop shows on top).
    spare = work.h - (rows * h + (rows - 1) * gap)
    ys = _axis(work.h, h, rows, gap, "center" if spare > 8 else "left")
    return [Rect(work.x + x, work.y + y, w, h) for y in ys for x in xs]


# Auto mode climbs this ladder as tables open and steps back down as they close.
AUTO_LADDER: list[tuple[int, int]] = [(1, 1), (2, 1), (2, 2), (3, 2), (4, 2), (5, 2), (6, 2), (7, 2), (8, 2)]
AUTO_START_NAMES = ["1", "2", "2×2"]   # where the ladder may start (index into AUTO_LADDER)


def auto_grid(n: int, start: int = 2) -> tuple[int, int]:
    """Smallest grid on the ladder (from `start` up) that holds n tables.
    Past the top of the ladder, extra tables stack."""
    ladder = AUTO_LADDER[max(0, min(start, len(AUTO_LADDER) - 1)):]
    for cols, rows in ladder:
        if cols * rows >= n:
            return cols, rows
    return ladder[-1]


def split_zones(other_cols: int, box_cols: int, rows: int, side: str = "right") -> tuple[list[int], list[int]]:
    """Split mode: one grid of (other_cols + box_cols) x rows where a box of box_cols x rows
    spots at one side is kept for one site (so a recording of that area never shows another
    site's table) and the rest is for everyone else.

    Returns (box spots, other spots) as slot indices in the order they fill: the box row by
    row; the others from the column beside the box outward, top then bottom."""
    cols = other_cols + box_cols
    if side == "left":
        box_c, other_c = range(box_cols), range(box_cols, cols)
    else:
        box_c, other_c = range(other_cols, cols), range(other_cols - 1, -1, -1)
    box = [r * cols + c for r in range(rows) for c in box_c]
    other = [r * cols + c for c in other_c for r in range(rows)]
    return box, other


def split_slots(work: Rect, other_cols: int, box_cols: int, rows: int, side: str = "right",
                aspect: float = 1.385, fit: bool = True, table_width: int = 965, gap: int = 0,
                min_box: tuple[int, int] | None = None,
                min_other: tuple[int, int] | None = None) -> list[Rect]:
    """The spots for split mode, in the same row-by-row order split_zones() indexes.

    The box is sized on its own (as big as box_cols x rows allows) and sits against the
    screen's edge on its side, so it is the same size in the same place however many columns
    the other sites get. Those columns share what's left of the screen, centred in it:
    more of them means smaller tables there, never a smaller box."""
    side = "left" if side == "left" else "right"
    other_cols, box_cols, rows = max(1, other_cols), max(1, box_cols), max(1, rows)
    box = grid_slots(work, box_cols, rows, aspect, fit, table_width, side, gap, min_box)
    taken = box[-1].right - box[0].x + gap
    rest = Rect(work.x + (taken if side == "left" else 0), work.y, max(1, work.w - taken), work.h)
    w, _ = table_size(rest, other_cols, rows, aspect, True, table_width, gap)
    other = grid_slots(rest, other_cols, rows, aspect, False, w if fit else min(w, table_width), "center", gap, min_other)
    out: list[Rect] = []
    for r in range(rows):
        o, b = other[r * other_cols:(r + 1) * other_cols], box[r * box_cols:(r + 1) * box_cols]
        out += b + o if side == "left" else o + b
    return out


def split_auto_cols(n: int, rows: int, most: int) -> int:
    """Split mode's other side growing with its tables, like Auto: 2 columns (2x2) until
    they're full, then 3, 4... up to `most`. Past that, extra tables stack."""
    return max(1, min(most, max(2, -(-n // max(1, rows)))))


def zone_spot(order: list[int], taken: list[int]) -> int:
    """Next spot for a table in its zone: the first free one in fill order; when the zone is
    full, it stacks on the spot holding the fewest tables. Never a spot outside the zone."""
    return min(order, key=lambda i: (taken.count(i), order.index(i)))


def toward_centre(r: Rect, slot: Rect, col: int, cols: int, row: int, rows: int, bleed: int = 0) -> Rect:
    """A table smaller than its slot (it insists on its own shape) slides toward the middle
    of the grid, so the leftover space is on the grid's outer edge, not between tables."""
    def shift(free: int, i: int, n: int) -> int:
        if free <= 0 or n <= 1:
            return 0
        if i == 0:
            return free            # first column/row: hug the next one
        if i == n - 1:
            return 0               # last: hug the previous one
        return free // 2
    dx = shift(slot.w + bleed - r.w, col, cols)
    dy = shift(slot.h + bleed - r.h, row, rows)
    return Rect(r.x + dx, r.y + dy, r.w, r.h)


def hang_down(target: Rect, bar: int, bottom: int) -> Rect:
    """A table with its own `bar` px title bar that can't tuck it upward: same place and full
    width, with the extra height hanging down past its slot (never below `bottom`)."""
    return Rect(target.x, target.y, target.w, min(target.h + bar, bottom - target.y))


def nearest_slot(slots: list[Rect], px: float, py: float) -> int:
    def d2(i):
        cx, cy = slots[i].center
        return (cx - px) ** 2 + (cy - py) ** 2
    return min(range(len(slots)), key=d2)


SEAM_BLEED = 2   # px each table reaches under its right/bottom neighbour, so no desktop shows between


def fit_in_slot(slot: Rect, aspect: float, bleed: int = 0, bounds: Rect | None = None,
                fill: bool = False) -> Rect:
    """Where a table goes inside its slot.

    `fill`: the table takes the whole slot and the client draws itself to fit (what
    IntuitiveTables does; e.g. BetMGM tables have a title bar and a different shape).
    Otherwise, if the table's shape is within 1 % of the slot's it still fills it exactly
    (clients round their sizes by a pixel or two, which left 1 px slivers of desktop),
    and if not it keeps its shape, top-left aligned. Keep that tolerance tight: a client
    further off won't take the slot's size, and grows over its neighbour instead.
    `bleed` grows it right/down so neighbours overlap slightly, never past `bounds`.
    """
    if fill or abs(slot.w / max(1, slot.h) - aspect) / aspect <= 0.01:
        w, h = slot.w, slot.h
    else:
        w = min(slot.w, int(slot.h * aspect))
        h = int(w / aspect)
    if bleed:
        right = bounds.right if bounds else slot.x + w + bleed
        bottom = bounds.bottom if bounds else slot.y + h + bleed
        w = min(w + bleed, right - slot.x)
        h = min(h + bleed, bottom - slot.y)
    return Rect(slot.x, slot.y, w, h)
