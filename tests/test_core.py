"""Tests for the pure parts: grid maths, table detection, RNG. Run:

    python -m unittest discover -s tests
"""
import os
import random
import unittest
from collections import Counter

from calibrated_tables import layout, rng, sites
from calibrated_tables.engine import parse_hotkey
from calibrated_tables.win32 import MOD_ALT, MOD_CONTROL, MOD_SHIFT, Rect

ULTRAWIDE = Rect(0, 0, 5120, 1392)   # the 5120x1440 screen minus the taskbar


class Layout(unittest.TestCase):
    def test_2x2_fit_matches_intuitivetables(self):
        s = layout.grid_slots(ULTRAWIDE, 2, 2, aspect=1.385)
        self.assertEqual(len(s), 4)
        self.assertEqual((s[0].w, s[0].h), (963, 695))
        # centred horizontally, row-major order
        self.assertEqual(s[0].x, (5120 - 2 * 963) // 2)
        self.assertEqual(s[1].x, s[0].right)
        self.assertEqual(s[2].y, s[0].bottom)

    def test_fixed_width_overlaps_when_too_tall(self):
        s = layout.grid_slots(ULTRAWIDE, 2, 2, aspect=965 / 697, fit=False, table_width=965)
        self.assertEqual((s[0].w, s[0].h), (965, 697))
        self.assertEqual(s[0].y, 0)
        self.assertEqual(s[2].bottom, 1392)        # bottom row pinned to the screen edge
        self.assertLess(s[2].y, s[0].bottom)       # rows overlap by a couple of px

    def test_align_left_right(self):
        l = layout.grid_slots(ULTRAWIDE, 2, 1, fit=False, table_width=1000, align="left")
        r = layout.grid_slots(ULTRAWIDE, 2, 1, fit=False, table_width=1000, align="right")
        self.assertEqual(l[0].x, 0)
        self.assertEqual(r[-1].right, 5120)

    def test_gap(self):
        s = layout.grid_slots(ULTRAWIDE, 3, 1, fit=False, table_width=900, gap=10)
        self.assertEqual(s[1].x - s[0].right, 10)

    def test_slots_stay_on_screen(self):
        for cols, rows in [(1, 1), (4, 2), (6, 2), (8, 3)]:
            for fit in (True, False):
                for r in layout.grid_slots(ULTRAWIDE, cols, rows, fit=fit, table_width=1200):
                    self.assertTrue(r.x >= 0 and r.y >= 0 and r.right <= 5120 and r.bottom <= 1392, (cols, rows, fit, r))

    def test_auto_ladder(self):
        expect = {0: (2, 2), 1: (2, 2), 4: (2, 2), 5: (3, 2), 6: (3, 2), 7: (4, 2), 8: (4, 2), 9: (5, 2),
                  16: (8, 2), 20: (8, 2)}
        for n, grid in expect.items():
            self.assertEqual(layout.auto_grid(n), grid, n)
        self.assertEqual(layout.auto_grid(1, start=0), (1, 1))
        self.assertEqual(layout.auto_grid(2, start=0), (2, 1))
        self.assertEqual(layout.auto_grid(3, start=0), (2, 2))

    def test_split_keeps_a_box_for_one_site(self):
        # 5x2 on the ultrawide: the right 2x2 is the box, the 3x2 beside it is for the rest
        box, other = layout.split_zones(3, 2, 2)
        self.assertEqual(box, [3, 4, 8, 9])                 # row by row
        self.assertEqual(other, [2, 7, 1, 6, 0, 5])         # from beside the box outward
        self.assertEqual(sorted(box + other), list(range(10)))
        box, other = layout.split_zones(3, 2, 2, "left")
        self.assertEqual(box, [0, 1, 5, 6])
        self.assertEqual(other, [2, 7, 3, 8, 4, 9])

    def test_split_box_keeps_its_size_and_place(self):
        s = layout.split_slots(ULTRAWIDE, 3, 2, 2)
        box = [s[i] for i in (3, 4, 8, 9)]
        self.assertEqual([(r.x, r.y, r.w, r.h) for r in box],
                         [(3194, 0, 963, 695), (4157, 0, 963, 695), (3194, 695, 963, 695), (4157, 695, 963, 695)])
        self.assertEqual((s[0].w, s[0].h), (963, 695))      # 3 columns: room for full-size tables
        self.assertEqual((s[0].x, s[2].right), (152, 3041))  # centred in what's left of the screen
        s2 = layout.split_slots(ULTRAWIDE, 2, 2, 2)
        self.assertEqual((s2[0].x, s2[1].right, s2[0].w), (634, 2560, 963))
        self.assertEqual([s2[i] for i in layout.split_zones(2, 2, 2)[0]], box)
        # 4 columns beside it: those tables shrink, the box is exactly where it was
        s4 = layout.split_slots(ULTRAWIDE, 4, 2, 2)
        self.assertEqual(len(s4), 12)
        self.assertEqual([s4[i] for i in layout.split_zones(4, 2, 2)[0]], box)
        self.assertEqual((s4[0].w, s4[0].h), (798, 576))
        self.assertEqual((s4[0].x, s4[3].right), (1, 3193))
        self.assertEqual((s4[0].y, s4[6].y, s4[6].bottom), (120, 696, 1272))   # centred top to bottom
        for n in (1, 2, 5, 6):
            sn = layout.split_slots(ULTRAWIDE, n, 2, 2)
            self.assertEqual([sn[i] for i in layout.split_zones(n, 2, 2)[0]], box, n)
            self.assertTrue(all(r.x >= 0 and r.right <= 3194 for i, r in enumerate(sn) if r not in box), n)

    def test_split_box_on_the_left(self):
        s = layout.split_slots(ULTRAWIDE, 4, 2, 2, "left")
        self.assertEqual((s[0].x, s[1].right), (0, 1926))
        self.assertEqual((s[2].x, s[2].w, s[5].right), (1927, 798, 5119))
        # a fixed table width: the box uses it, the other side is never wider than fits
        s = layout.split_slots(ULTRAWIDE, 4, 2, 2, fit=False, table_width=900)
        self.assertEqual((s[4].w, s[5].right, s[0].w), (900, 5120, 830))

    def test_split_extras_stack_on_their_own_side(self):
        box, other = layout.split_zones(3, 2, 2)
        taken: list[int] = []
        for _ in range(6):                                  # 6 tables for a 4-spot box
            taken.append(layout.zone_spot(box, taken))
        self.assertEqual(taken, [3, 4, 8, 9, 3, 4])
        self.assertEqual(layout.zone_spot(other, taken), 2)  # the box being full changes nothing here
        self.assertEqual(layout.zone_spot(other, [2, 1, 6]), 7)   # first gap in fill order

    def test_split_defaults(self):
        from calibrated_tables import config
        S = config.DEFAULTS["layout"]["split"]
        self.assertIn("clubwpt gold.exe", S["apps"])
        self.assertEqual((S["box_cols"], S["other_cols"], S["rows"], S["side"], S["other_auto"]), (2, 4, 2, "right", True))
        self.assertEqual([layout.split_auto_cols(n, 2, 4) for n in (0, 1, 4, 5, 6, 7, 8, 9)], [2, 2, 2, 3, 3, 4, 4, 4])
        self.assertEqual(layout.split_auto_cols(9, 2, 6), 5)
        merged = config._merge(config.DEFAULTS, {"layout": {"mode": "grid"}})   # an old settings file
        self.assertEqual(merged["layout"]["split"], S)

    def test_nearest_slot(self):
        s = layout.grid_slots(ULTRAWIDE, 2, 2)
        self.assertEqual(layout.nearest_slot(s, *s[3].center), 3)
        self.assertEqual(layout.nearest_slot(s, s[1].x + 5, s[1].y + 5), 1)

    def test_fit_in_slot_keeps_aspect(self):
        r = layout.fit_in_slot(Rect(0, 0, 1000, 600), 1.5)
        self.assertEqual((r.w, r.h), (900, 600))

    def test_fit_in_slot_fills_when_shape_is_close(self):
        # 962x694 (1.3862) for a 963x695 slot: fill it, no 1 px sliver
        r = layout.fit_in_slot(Rect(1597, 1, 963, 695), 962 / 694)
        self.assertEqual((r.w, r.h), (963, 695))

    def test_fit_in_slot_shrinks_when_shape_is_a_few_percent_off(self):
        # ClubWPT Gold takes 993x697 when asked for 965x697 (2.7 % off the slot's shape):
        # asking for the slot's height again would overlap the next table by 30 px
        r = layout.fit_in_slot(Rect(1597, 0, 963, 695), 993 / 697, layout.SEAM_BLEED, ULTRAWIDE)
        self.assertEqual((r.w, r.h), (965, 677))

    def test_fill_takes_whole_slot(self):
        # BetMGM tables (title bar, 1.317) stretch to the slot like IntuitiveTables did
        r = layout.fit_in_slot(Rect(1597, 695, 963, 695), 919 / 698, fill=True)
        self.assertEqual((r.w, r.h), (963, 695))

    def test_hang_down_keeps_full_size_on_this_screen(self):
        # BetMGM wants 965x731 for a 965x697 slot (34 px bar); top row under another screen
        r = layout.hang_down(Rect(1597, 0, 965, 697), 34, 1392)
        self.assertEqual((r.x, r.y, r.w, r.h), (1597, 0, 965, 731))
        r = layout.hang_down(Rect(1597, 0, 965, 1380), 34, 1392)   # one row: stops at the screen's edge
        self.assertEqual(r.bottom, 1392)

    def test_narrow_table_slides_toward_the_middle(self):
        s = layout.grid_slots(ULTRAWIDE, 3, 2)
        narrow = Rect(0, 0, s[0].w - 46, s[0].h)
        left = layout.toward_centre(Rect(s[3].x, s[3].y, narrow.w, narrow.h), s[3], 0, 3, 1, 2)
        self.assertEqual(left.right, s[3].right)                 # gap on the outer (left) edge
        mid = layout.toward_centre(Rect(s[4].x, s[4].y, narrow.w, narrow.h), s[4], 1, 3, 1, 2)
        self.assertEqual(mid.x - s[4].x, 23)                     # split both sides
        right = layout.toward_centre(Rect(s[5].x, s[5].y, narrow.w, narrow.h), s[5], 2, 3, 1, 2)
        self.assertEqual(right.x, s[5].x)                        # hugs its left neighbour

    def test_min_size_spots_overlap_evenly_on_screen(self):
        # A client that won't go below 1120x831 on a 3200x2000 screen (200 %); 3x2 spots are 1066x769
        laptop = Rect(0, 0, 3200, 1904)
        s = layout.grid_slots(laptop, 3, 2)
        self.assertEqual((s[0].w, s[0].h), (1066, 769))
        s = layout.grid_slots(laptop, 3, 2, min_size=(1120, 831))
        self.assertTrue(all((r.w, r.h) == (1120, 831) for r in s), s)
        self.assertEqual((s[0].x, s[2].right), (0, 3200))            # on screen, edge to edge
        self.assertEqual(s[1].x - s[0].x, s[2].x - s[1].x)           # evenly overlapped
        self.assertLessEqual(s[3].y - s[0].y, 831)
        self.assertTrue(all(r.y >= 0 and r.bottom <= 1904 for r in s), s)
        # spots already big enough are left as they are
        self.assertEqual(layout.grid_slots(laptop, 2, 2, min_size=(1120, 831)), layout.grid_slots(laptop, 2, 2))

    def test_bleed_closes_seams_but_stays_on_screen(self):
        s = layout.grid_slots(ULTRAWIDE, 2, 2)
        a = layout.fit_in_slot(s[0], 1.385, layout.SEAM_BLEED, ULTRAWIDE)
        self.assertGreater(a.right, s[1].x)           # reaches under the neighbour
        self.assertGreater(a.bottom, s[2].y)
        full = layout.grid_slots(ULTRAWIDE, 1, 1, aspect=5120 / 1392)[0]
        b = layout.fit_in_slot(full, 5120 / 1392, layout.SEAM_BLEED, ULTRAWIDE)
        self.assertLessEqual(b.right, ULTRAWIDE.right)
        self.assertLessEqual(b.bottom, ULTRAWIDE.bottom)


class SplitEngine(unittest.TestCase):
    """The engine's spot bookkeeping in split mode (no windows are moved)."""

    WPT, OTHER, FD = "clubwpt gold.exe", "coinpoker.exe", "pokerclient.exe"

    def engine(self, exes, cols=3, rows=2):
        import copy
        from PySide6.QtWidgets import QApplication
        from calibrated_tables import config
        from calibrated_tables.engine import Engine, Table
        self.app = QApplication.instance() or QApplication([])
        cfg = copy.deepcopy(config.DEFAULTS)
        cfg["layout"].update(mode="grid", cols=cols, rows=rows, work_area=[0, 0, 5120, 1392])
        cfg["layout"]["split"].update(other_cols=3, other_auto=False)
        e = Engine(cfg)
        e._place = lambda t: None
        e.grid = (cols, rows)
        for i, exe in enumerate(exes):
            e.tables[100 + i] = Table(100 + i, exe, f"t{i}", 1.385, slot=i)
        e._update_slots()
        self.Table = Table
        return e

    def spots(self, e):
        return {h - 100: t.slot for h, t in e.tables.items()}

    def test_switching_split_on_sends_each_table_to_its_side(self):
        e = self.engine([self.OTHER, self.WPT, self.FD, self.WPT, self.OTHER, self.WPT])
        e.cfg["layout"]["mode"] = "split"
        self.assertTrue(e._update_slots())
        self.assertEqual(e.grid, (5, 2))
        s = self.spots(e)
        self.assertEqual([s[1], s[3], s[5]], [3, 4, 8])          # WPT tables: the box, in order
        self.assertEqual([s[0], s[2], s[4]], [2, 7, 1])          # the rest: beside it, building left
        self.assertFalse(e._update_slots())                      # nothing moves on the next scan

    def test_new_tables_and_extras_stay_on_their_side(self):
        e = self.engine([])
        e.cfg["layout"]["mode"] = "split"
        e._update_slots()
        for i, exe in enumerate([self.WPT] * 5 + [self.OTHER] * 7):
            t = self.Table(100 + i, exe, f"t{i}", 1.385)
            e.tables[t.hwnd] = t
            t.slot = e._pick_slot(t, nearest=False)
        s = self.spots(e)
        self.assertEqual([s[i] for i in range(5)], [3, 4, 8, 9, 3])
        self.assertEqual([s[i] for i in range(5, 12)], [2, 7, 1, 6, 0, 5, 2])

    def test_closing_gaps_and_leaving_split(self):
        e = self.engine([self.WPT, self.OTHER, self.WPT, self.OTHER, self.WPT])
        e.cfg["layout"]["mode"] = "split"
        e._update_slots()                                        # WPT 3, 4, 8; the other site 2, 7
        del e.tables[100], e.tables[101]                         # first WPT and first other-site table close
        e.relayout(compact=True)
        s = self.spots(e)
        self.assertEqual((s[2], s[4], s[3]), (3, 4, 2))
        e.cfg["layout"].update(mode="grid", cols=2, rows=2)      # back to a plain 2x2
        self.assertTrue(e._update_slots())
        self.assertEqual(e.box_slots(), [])
        self.assertEqual(sorted(self.spots(e).values()), [0, 1, 2])

    def test_other_side_grows_like_auto_and_the_box_stays_put(self):
        e = self.engine([])
        e.cfg["layout"]["mode"] = "split"
        e.cfg["layout"]["split"].update(other_cols=4, other_auto=True)
        e._update_slots()
        self.assertEqual(e.grid, (4, 2))                         # nothing open: 2x2 beside the box

        def open_table(h, exe):
            t = self.Table(h, exe, f"t{h}", 1.385, slot=-1)      # what scan() does with a new table
            e.tables[h] = t
            e._update_slots()
            t.slot = None
            t.slot = e._pick_slot(t, nearest=False)
            return t

        wpt = [open_table(1 + i, self.WPT) for i in range(3)]
        box_rects = [e.slots[t.slot] for t in wpt]
        side = [open_table(10 + i, self.OTHER) for i in range(4)]
        self.assertEqual(e.grid, (4, 2))
        self.assertEqual([t.slot for t in side], [1, 5, 0, 4])   # from beside the box outward
        self.assertEqual(e.slots[1].w, 963)                      # as big as the box's tables
        side.append(open_table(14, self.OTHER))                  # 5th: a third column appears
        self.assertEqual(e.grid, (5, 2))
        self.assertEqual([t.slot for t in side], [2, 7, 1, 6, 0])  # same rows, same distance from the box
        self.assertEqual([e.slots[t.slot] for t in wpt], box_rects)
        side += [open_table(15 + i, self.OTHER) for i in range(2)]  # 7th: four columns, smaller tables
        self.assertEqual(e.grid, (6, 2))
        self.assertEqual(e.slots[0].w, 798)
        self.assertEqual([e.slots[t.slot] for t in wpt], box_rects)
        side += [open_table(17 + i, self.OTHER) for i in range(2)]  # 9th: no fifth column, it stacks
        self.assertEqual(e.grid, (6, 2))
        self.assertEqual(side[-1].slot, side[0].slot)
        for t in side[2:]:                                       # back down to 2 tables: 2x2 again
            del e.tables[t.hwnd]
        self.assertTrue(e._update_slots())
        self.assertEqual(e.grid, (4, 2))
        self.assertEqual([t.slot for t in side[:2]], [1, 5])
        self.assertEqual([e.slots[t.slot] for t in wpt], box_rects)

    def test_box_on_the_left_with_another_site(self):
        e = self.engine([self.OTHER, self.WPT, self.FD])
        e.cfg["layout"]["mode"] = "split"
        e.cfg["layout"]["split"].update(apps=[self.OTHER], side="left", other_cols=2)
        e._update_slots()
        self.assertEqual(e.grid, (4, 2))
        s = self.spots(e)
        self.assertEqual(s[0], 0)
        self.assertEqual([s[1], s[2]], [2, 6])


class Detection(unittest.TestCase):
    def facts(self, title, w=965, h=697, exe="pokerstars.exe"):
        return sites.WindowFacts(1, exe, title, w, h)

    def test_real_titles(self):
        self.assertTrue(sites.is_table(self.facts("NLH Platinum 01 - $2 / $5 [6]")))
        self.assertTrue(sites.is_table(self.facts("Achird IX 47286973 | NL Hold'em | $2.50/$5     v.26.5.1.17")))
        self.assertFalse(sites.is_table(self.facts("NLH Platinum 01 - $2 / $5 [6]", exe="ggnet.exe")))
        self.assertFalse(sites.still_a_table("ggnet.exe", "NLH Platinum 01 - $2 / $5 [6]"))
        self.assertFalse(sites.is_table(self.facts("Sunday Fifty Stack $55", 1200, 720)))   # tournament lobby: name and buy-in only
        self.assertTrue(sites.not_a_table_title("Sunday Fifty Stack $55"))
        self.assertTrue(sites.not_a_table_title("Bounty Hunters Special $10.80 [6-Max]"))
        self.assertTrue(sites.is_table(self.facts(
            "Sunday Fifty Stack $55 : Buy-in $55 - Blinds 20,000 | 40,000 - Table 26/!)@(#*$&%^|122852484")))
        self.assertTrue(sites.is_table(self.facts(
            "Sunday Special $125 : Buy-in $125 - Blinds 1,000 | 2,000 - Table 3/!)@(#*$&%^|122861470")))
        self.assertTrue(sites.is_table(self.facts("NLH Platinum 05 - $2 / $5")))
        fd = "pokerclient.exe"   # FanDuel's tournament lobby is titled with just the name
        self.assertFalse(sites.is_table(self.facts("Sunday Mini Cooldown", 965, 697, fd)))
        self.assertFalse(sites.still_a_table(fd, "Sunday Mini Cooldown"))   # dropped if already caught
        mtt = "Sunday Mini Cooldown 48589456 | NL Hold'em | Level 15 | 225/450 | Ante 55     v.26.5.1.17"
        self.assertTrue(sites.is_table(self.facts(mtt, 965, 697, fd)))
        self.assertTrue(sites.still_a_table(fd, mtt))
        self.assertFalse(sites.still_a_table("ggnet.exe", "NLH Platinum 05 - $2 / $5"))
        self.assertTrue(sites.still_a_table("someclient.exe", "Table name we have never seen"))
        self.assertFalse(sites.is_table(self.facts("FanduelCA Poker", 1232, 768)))
        self.assertFalse(sites.is_table(self.facts("FanduelCA Poker", 1231, 957, "pokerclient.exe")))
        self.assertFalse(sites.is_table(self.facts("BetMGM ON Poker: Poker Lobby - Good luck", 1210, 727)))
        self.assertFalse(sites.is_table(self.facts("ClubWPT Gold | Poker Training", 1588, 1114)))
        self.assertTrue(sites.is_table(self.facts("Ring Game (NLHE) | 2/4 (1) CHIPS | HL9416", 1588, 1114)))
        self.assertFalse(sites.is_table(self.facts("HH NL Hold'em $2 / $5  ", 898, 700)))   # hand replayer
        self.assertFalse(sites.is_table(self.facts("Hand #123456 - Replayer", 900, 650)))
        self.assertFalse(sites.is_table(self.facts("Montreal 165 - NL Hold'em - C$5/C$10 ", 965, 697, "betmgmon.exe")))
        self.assertFalse(sites.is_table(self.facts("PokerStars Hand Replayer", 900, 650, "pokerstars.exe")))
        self.assertTrue(sites.is_table(self.facts("Montreal 165 - NL Hold'em - C$5/C$10", 919, 698, "betmgmon.exe")))

    def test_shape_fallback(self):
        self.assertTrue(sites.is_table(self.facts("Table name we have never seen")))
        self.assertFalse(sites.is_table(self.facts("Some window", 1600, 800)))
        self.assertFalse(sites.is_table(self.facts("tiny", 200, 150)))

    def test_ignore_list(self):
        f = self.facts("NLH Platinum 01 - $2 / $5")
        self.assertFalse(sites.is_table(f, {"ignore": ["platinum 01"]}))

    def test_apps(self):
        self.assertFalse(sites.app_enabled("ggnet.exe", {}))
        self.assertFalse(sites.app_enabled("ggnet.exe", {"ggnet.exe": {"enabled": True}}))
        self.assertNotIn("ggnet.exe", sites.KNOWN_APPS)
        self.assertTrue(sites.app_enabled("clubwpt gold.exe", {}))   # the real exe name has a space
        self.assertFalse(sites.app_enabled("notepad.exe", {}))
        self.assertTrue(sites.app_enabled("notepad.exe", {"notepad.exe": {"enabled": True}}))
        self.assertEqual(sites.app_name("pokerstars.exe", {}), "PokerStars")

    def test_rng_can_be_off_for_one_site(self):
        off = {"clubwpt gold.exe": {"rng": False}}
        self.assertTrue(sites.rng_on("clubwpt gold.exe", {}))                   # on until you say otherwise
        self.assertTrue(sites.rng_on("clubwpt gold.exe", {"clubwpt gold.exe": {"rng_pos": [0.5, 0.5]}}))
        self.assertFalse(sites.rng_on("clubwpt gold.exe", off))
        self.assertTrue(sites.rng_on("pokerstars.exe", off))                    # other sites keep theirs

    def test_positions_are_relative(self):
        x, y = sites.rng_pos("pokerstars.exe", {})
        self.assertTrue(0 < x < 1 and 0 < y < 1)
        self.assertEqual(sites.rng_pos("pokerstars.exe", {"pokerstars.exe": {"rng_pos": [0.5, 0.25]}}), (0.5, 0.25))


class ProcessList(unittest.TestCase):
    def test_image_path_without_opening_processes(self):
        from calibrated_tables import win32
        self.assertTrue(win32.process_image_path(os.getpid()).lower().endswith(".exe"))
        self.assertEqual(win32.process_image_path(0x7FFFFFF0), "")

    def test_exe_names_without_opening_processes(self):
        import os
        from calibrated_tables import win32
        self.assertTrue(win32.exe_of_pid(os.getpid()).startswith("python"))
        self.assertEqual(win32.exe_of_pid(4_000_000_000), "")


class OneCopy(unittest.TestCase):
    def test_only_the_first_claim_wins(self):
        import os
        from calibrated_tables import win32
        name = f"Local\\CalibratedPoker.Tables.test.{os.getpid()}"
        self.assertTrue(win32.claim_mutex(name))
        self.assertFalse(win32.claim_mutex(name))
        self.assertTrue(win32.claim_mutex(name + ".other"))


class Rng(unittest.TestCase):
    def test_roll_range_and_uniformity(self):
        c = Counter(rng.roll(1, 100) for _ in range(100_000))
        self.assertEqual(min(c), 1)
        self.assertEqual(max(c), 100)
        self.assertLess(max(c.values()) - min(c.values()), 400)   # ~1000 each

    def test_fmt(self):
        self.assertEqual(rng.fmt(8, 100, True), "08")
        self.assertEqual(rng.fmt(100, 100, True), "100")
        self.assertEqual(rng.fmt(8, 100, False), "8")
        self.assertEqual(rng.fmt(7, 999, True), "007")

    def frame(self, value, n=rng.GRID_COLS * rng.GRID_ROWS):
        return [value] * n

    def test_buttons_appearing_roll_once(self):
        d = rng.ActionDetector()
        idle, buttons = self.frame(20), self.frame(20)
        for i in range(rng.GRID_COLS * 3, rng.GRID_COLS * 8):   # bottom 5 rows light up
            buttons[i] = 160
        self.assertFalse(d.feed(idle))
        self.assertFalse(d.feed(idle))
        self.assertFalse(d.feed(buttons))     # first sample: could be a flicker
        self.assertTrue(d.feed(buttons))      # held: roll
        self.assertFalse(d.feed(buttons))     # stays rolled while buttons are up

    def test_flicker_and_small_changes_ignored(self):
        d = rng.ActionDetector()
        idle = self.frame(20)
        busy = self.frame(20)
        for i in range(0, 200):
            busy[i] = 200
        d.feed(idle)
        self.assertFalse(d.feed(busy))
        self.assertFalse(d.feed(idle))        # one-sample flicker
        timer = list(idle)
        for i in range(10):
            timer[i] = 90                     # a countdown bar ticking
        for _ in range(5):
            self.assertFalse(d.feed(timer))

    def test_hover_needs_bigger_change(self):
        d = rng.ActionDetector()
        idle = self.frame(60)
        hover = list(idle)
        for i in range(len(hover) * 4 // 10):  # 40 % of cells brighten (button glow)
            hover[i] = 120
        d.feed(idle)
        self.assertFalse(d.feed(hover, cursor_inside=True))
        self.assertFalse(d.feed(hover, cursor_inside=True))

    def test_mask_excludes_badge(self):
        d = rng.ActionDetector()
        n = rng.GRID_COLS * rng.GRID_ROWS
        mask = [i < n // 2 for i in range(n)]
        idle = self.frame(20)
        changed = list(idle)
        for i in range(n // 2):
            changed[i] = 250                  # only the masked half changes
        d.feed(idle, mask)
        self.assertFalse(d.feed(changed, mask))
        self.assertFalse(d.feed(changed, mask))


class Helpers(unittest.TestCase):
    def test_fanduel_tick_colours(self):
        from calibrated_tables.helpers import _ticked
        self.assertTrue(_ticked((16, 84, 78)))      # real ticked box (captured 2026-10-14)
        self.assertFalse(_ticked((40, 40, 40)))     # panel behind the boxes
        self.assertFalse(_ticked((99, 97, 98)))     # label text
        self.assertFalse(_ticked((152, 146, 141)))  # Cashier button


class Hotkeys(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_hotkey("Ctrl+Alt+T"), (MOD_CONTROL | MOD_ALT, ord("T")))
        self.assertEqual(parse_hotkey("Shift+F5"), (MOD_SHIFT, 0x74))
        self.assertIsNone(parse_hotkey(""))
        self.assertIsNone(parse_hotkey("Ctrl+Alt"))
        self.assertIsNone(parse_hotkey("Ctrl+Banana"))


if __name__ == "__main__":
    random.seed(0)
    unittest.main()
