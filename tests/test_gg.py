"""GGPoker guard, the window-management filter, and the settings strip.

The pure checks run anywhere. The ones that call Win32 or Qt run on Windows,
which is where the GitHub workflow runs this suite.
"""
import ast
import sys
import unittest
from pathlib import Path
from unittest import mock

from calibrated_tables import gg, sites

WINDOWS = sys.platform == "win32"

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "calibrated_tables"

ONTARIO = r"\Device\HarddiskVolume6\Users\example\AppData\Roaming\GGPOKERCA\bin\launcher.exe"
POKEROK = r"C:\Users\example\AppData\Roaming\POKEROK\bin\launcher.exe"
NATURAL8 = r"C:\Users\example\AppData\Roaming\NATURAL8\bin\launcher.exe"
GGPCOM = r"C:\Users\example\AppData\Roaming\GGPCOM\bin\Loader\launcher.exe"
ROCKSTAR = r"C:\Program Files\Rockstar Games\Launcher\Launcher.exe"
GRAPHICS = r"C:\Program Files\Graphics\bin\launcher.exe"
CAPTIVE = r"C:\Users\example\AppData\Roaming\GGPOKERCA\bin\Loader\Adobe AIR\CaptiveAppEntry.exe"


class ClientNames(unittest.TestCase):
    def test_known_clients_and_skins(self):
        for exe in ("ggnet.exe", "GGnet.EXE", "ggpoker.exe", "ggpokerontario.exe", "ggnet64.exe",
                    "natural8.exe", "pokerok.exe", "clubgg.exe"):
            self.assertTrue(gg.is_client_exe(exe), exe)
            self.assertTrue(gg.blocked_exe(exe), exe)
            self.assertFalse(gg.allow_window_action(exe), exe)

    def test_unrelated_names_are_not_clients(self):
        for exe in ("pokerclient.exe", "betmgmon.exe", "pokerstars.exe", "aggregatorhost.exe",
                    "graphics.exe", "ggml.exe", "python.exe", "launcher.exe"):
            self.assertFalse(gg.is_client_exe(exe), exe)

    def test_launcher_needs_a_gg_folder(self):
        self.assertEqual(gg.launcher_label(ONTARIO), r"ggpokerca\bin\launcher.exe")
        self.assertTrue(gg.launcher_label(r"C:\Users\example\AppData\Roaming\GGPoker\bin\Launcher.exe"))
        self.assertTrue(gg.launcher_label(POKEROK))
        self.assertTrue(gg.launcher_label(NATURAL8))
        self.assertTrue(gg.launcher_label(GGPCOM))
        for other in (ROCKSTAR, GRAPHICS, CAPTIVE, r"C:\Games\launcher.exe", ""):
            self.assertEqual(gg.launcher_label(other), "", other)

    def test_no_environment_bypass(self):
        text = (PKG / "gg.py").read_text(encoding="utf-8")
        self.assertNotIn("os.environ", text)
        self.assertNotIn("getenv", text)
        self.assertNotIn("CT_GG", text)
        for path in PKG.glob("*.py"):
            self.assertNotIn("CT_GG", path.read_text(encoding="utf-8"), path.name)


class Detect(unittest.TestCase):
    def test_client_in_the_process_list(self):
        self.assertEqual(gg.detect({4: "explorer.exe", 9: "ggnet.exe"}, lambda p: ""), "ggnet.exe")
        self.assertEqual(gg.detect(["explorer.exe", "launcher.exe", "GGnet.exe"], lambda p: "x"), "ggnet.exe")
        self.assertEqual(gg.detect({4: "pokerclient.exe"}, lambda p: ""), "")

    def test_launcher_by_folder(self):
        paths = {7: ROCKSTAR, 9: ONTARIO}
        self.assertEqual(gg.detect({7: "launcher.exe"}, paths.get), "")
        self.assertEqual(gg.detect({7: "launcher.exe", 9: "launcher.exe"}, paths.get),
                         r"ggpokerca\bin\launcher.exe")
        self.assertEqual(gg.detect({3: "launcher.exe"}, {3: POKEROK}.get), r"pokerok\bin\launcher.exe")

    def test_unreadable_launcher_path_fails_closed(self):
        with self.assertRaises(gg.DetectionError):
            gg.detect({9: "launcher.exe"}, lambda pid: "")
        with self.assertRaises(gg.DetectionError):
            gg.detect({9: "launcher.exe"}, None)

        def boom(pid):
            raise OSError("denied")

        with self.assertRaises(gg.DetectionError):
            gg.detect({9: "launcher.exe"}, boom)

    def test_empty_list_is_not_an_error_here(self):
        # An empty dict is a successful read of nobody. The caller (app._gg_reason)
        # treats a failed or empty snapshot as detection failed before it gets here.
        self.assertEqual(gg.detect({}, lambda p: ""), "")


class Filter(unittest.TestCase):
    def test_allow_window_action(self):
        self.assertFalse(gg.allow_window_action(""))
        self.assertFalse(gg.allow_window_action("ggnet.exe"))
        self.assertFalse(gg.allow_window_action("launcher.exe", None))
        self.assertFalse(gg.allow_window_action("launcher.exe", ""))
        self.assertFalse(gg.allow_window_action("launcher.exe", ONTARIO))
        self.assertTrue(gg.allow_window_action("launcher.exe", ROCKSTAR))
        self.assertTrue(gg.allow_window_action("betmgmon.exe"))

    def test_settings_cannot_turn_gg_back_on(self):
        cfg = {
            "apps": {"ggnet.exe": {"enabled": True}, "pokerstars.exe": {"enabled": True}},
            "sites": {"ggpoker.exe": {"rng_pos": [0.1, 0.2]}, "betmgmon.exe": {"rng": False}},
            "layout": {"split": {"apps": ["ggnet.exe", "clubwpt gold.exe"]}},
            "wheel": {"apps": ["ggnet.exe", "betmgmon.exe"], "hook_apps": ["pokerclient.exe", "natural8.exe"]},
        }
        gg.strip_settings(cfg)
        self.assertEqual(list(cfg["apps"]), ["pokerstars.exe"])
        self.assertEqual(list(cfg["sites"]), ["betmgmon.exe"])
        self.assertEqual(cfg["layout"]["split"]["apps"], ["clubwpt gold.exe"])
        self.assertEqual(cfg["wheel"]["apps"], ["betmgmon.exe"])
        self.assertEqual(cfg["wheel"]["hook_apps"], ["pokerclient.exe"])

    def test_detection_never_treats_gg_as_a_table(self):
        self.assertFalse(sites.app_enabled("ggnet.exe", {"ggnet.exe": {"enabled": True}}))
        self.assertFalse(sites.app_enabled("launcher.exe", {"launcher.exe": {"enabled": True}}))
        self.assertFalse(sites.is_table(sites.WindowFacts(1, "ggnet.exe", "NLH Platinum 01 - $2 / $5", 965, 697)))
        self.assertFalse(sites.still_a_table("ggpoker.exe", "NLH Platinum 01 - $2 / $5"))
        self.assertNotIn("ggnet.exe", sites.KNOWN_APPS)
        self.assertNotIn("ggpoker.exe", sites.DEFAULT_RNG_POS)
        for exe in sites.KNOWN_APPS:
            self.assertFalse(gg.blocked_exe(exe), exe)


@unittest.skipUnless(WINDOWS, "Win32")
class WindowLayer(unittest.TestCase):
    """Mutating Win32 helpers no-op when may_act is false. Needs Windows."""

    def test_moves_are_refused(self):
        from calibrated_tables import win32
        from calibrated_tables.win32 import Rect
        blocked = dict(may_act=mock.Mock(return_value=False))
        with mock.patch.multiple(win32, **blocked), \
                mock.patch.object(win32.user32, "SetWindowPos") as swp, \
                mock.patch.object(win32.user32, "ShowWindow") as show, \
                mock.patch.object(win32.user32, "SetWindowLongPtrW") as style, \
                mock.patch.object(win32.dwmapi, "DwmSetWindowAttribute") as dwm, \
                mock.patch.object(win32.user32, "RegisterHotKey") as hotkey:
            win32.move_visible(123, Rect(0, 0, 10, 10))
            win32.place(123, 0, 0, 10, 10)
            win32.put_behind(123, 1)
            self.assertFalse(win32.set_owner(5, 123))
            win32.add_exstyle(123, 1)
            win32.dark_title_bar(123)
            self.assertFalse(win32.register_hotkey(123, 1, 0, 0x54))
        swp.assert_not_called()
        show.assert_not_called()
        style.assert_not_called()
        dwm.assert_not_called()
        hotkey.assert_not_called()

    def test_wheel_and_clicks_are_refused(self):
        from calibrated_tables import uia, wheel
        with mock.patch.object(wheel.win32, "may_act", return_value=False), \
                mock.patch.object(wheel.user32, "PostMessageW") as post:
            wheel.send_wheel_plain(1, 0, 0, 120 << 16)
            wheel.send_wheel(1, 0, 0, 120 << 16, 1, 1)
        post.assert_not_called()
        with mock.patch.object(uia.win32, "may_act", return_value=False), \
                mock.patch.object(uia.user32, "PostMessageW") as click:
            self.assertFalse(uia.post_click(1, 0, 0))
            self.assertFalse(uia.post_drag(1, 0, 0, 1, 1, steps=1))
            self.assertEqual(uia.snapshot(1), [])
        click.assert_not_called()

    def test_find_tables_does_not_read_a_blocked_window(self):
        from PySide6.QtWidgets import QApplication
        from calibrated_tables.engine import Engine
        from calibrated_tables import config, win32
        QApplication.instance() or QApplication([])
        cfg = __import__("copy").deepcopy(config.DEFAULTS)
        cfg["apps"]["ggnet.exe"] = {"enabled": True, "name": "GG"}
        cfg["layout"]["work_area"] = [0, 0, 1920, 1080]
        engine = Engine(cfg)
        with mock.patch.object(win32, "enum_windows", return_value=[42]), \
                mock.patch.object(win32, "is_visible", return_value=True), \
                mock.patch.object(win32, "owner", return_value=0), \
                mock.patch.object(win32, "pid_of", return_value=99999), \
                mock.patch.object(win32, "may_act", return_value=False), \
                mock.patch.object(win32, "title", side_effect=AssertionError("read a GG title")), \
                mock.patch.object(win32, "visible_rect", side_effect=AssertionError("measured a GG window")):
            self.assertEqual(engine._find_tables(), {})

    def test_find_tables_keeps_a_normal_table(self):
        from PySide6.QtWidgets import QApplication
        from calibrated_tables.engine import Engine
        from calibrated_tables import config, win32
        from calibrated_tables.win32 import Rect
        QApplication.instance() or QApplication([])
        cfg = __import__("copy").deepcopy(config.DEFAULTS)
        cfg["layout"]["work_area"] = [0, 0, 1920, 1080]
        engine = Engine(cfg)
        title = "Montreal 165 - NL Hold'em - C$5/C$10"
        with mock.patch.object(win32, "enum_windows", return_value=[7]), \
                mock.patch.object(win32, "is_visible", return_value=True), \
                mock.patch.object(win32, "owner", return_value=0), \
                mock.patch.object(win32, "pid_of", return_value=99999), \
                mock.patch.object(win32, "may_act", return_value=True), \
                mock.patch.object(win32, "exstyle", return_value=0), \
                mock.patch.object(win32, "exe_of_pid", return_value="betmgmon.exe"), \
                mock.patch.object(win32, "title", return_value=title), \
                mock.patch.object(win32, "is_iconic", return_value=False), \
                mock.patch.object(win32, "is_cloaked", return_value=False), \
                mock.patch.object(win32, "visible_rect", return_value=Rect(0, 0, 919, 698)):
            found = engine._find_tables()
        self.assertEqual(found[7][0], "betmgmon.exe")

    def test_restricted_mode_turns_input_off_and_back_on(self):
        import copy
        from PySide6.QtWidgets import QApplication
        from calibrated_tables import config, gg, win32
        from calibrated_tables.engine import Engine
        from calibrated_tables.helpers import Helpers
        QApplication.instance() or QApplication([])
        cfg = copy.deepcopy(config.DEFAULTS)
        cfg["layout"]["work_area"] = [0, 0, 800, 600]
        cfg["wheel"]["enabled"] = True
        engine = Engine(cfg)
        helpers = Helpers(cfg)
        gg.set_input_locked(False)
        try:
            with mock.patch.object(win32, "register_hotkey", return_value=True) as reg, \
                    mock.patch.object(win32, "unregister_hotkey") as unreg, \
                    mock.patch.object(engine._wheel, "register") as wreg, \
                    mock.patch.object(engine._wheel, "unregister") as wunreg, \
                    mock.patch.object(engine._wheel_hook, "start") as hstart, \
                    mock.patch.object(engine._wheel_hook, "stop") as hstop, \
                    mock.patch.object(win32, "enum_windows", side_effect=AssertionError("helper scanned")):
                self.assertTrue(engine.set_gg_restricted("ggnet.exe"))
                self.assertFalse(engine.set_gg_restricted("ggnet.exe"))
                helpers.set_restricted(True)
                self.assertTrue(gg.input_locked())
                self.assertEqual(engine.gg_restricted, "ggnet.exe")
                unreg.assert_called()
                wunreg.assert_called()
                hstop.assert_called()
                reg.assert_not_called()
                hstart.assert_not_called()
                self.assertFalse(engine.route_wheel(10, 10, 0, via_hook=True))
                engine.detect()
                self.assertEqual(engine._sampler._jobs, [])
                self.assertTrue(engine._sampler._suspended)
                helpers._tick()
                reg.reset_mock()
                hstart.reset_mock()
                self.assertTrue(engine.set_gg_restricted(""))
                helpers.set_restricted(False)
                self.assertFalse(gg.input_locked())
                self.assertEqual(engine.gg_restricted, "")
                self.assertGreaterEqual(reg.call_count, 1)
                wreg.assert_called()
                hstart.assert_called()
                self.assertFalse(engine._sampler._suspended)
        finally:
            gg.set_input_locked(False)
            engine._gg_restricted = ""
            helpers.set_restricted(False)

    def test_locked_input_does_not_post_even_if_the_window_is_allowed(self):
        from calibrated_tables import gg, uia, wheel
        gg.set_input_locked(True)
        try:
            with mock.patch.object(wheel.win32, "may_act", return_value=True), \
                    mock.patch.object(wheel.user32, "PostMessageW") as post:
                wheel.send_wheel_plain(1, 0, 0, 1)
                wheel.send_wheel(1, 0, 0, 1, 2, 2)
            post.assert_not_called()
            with mock.patch.object(uia.win32, "may_act", return_value=True), \
                    mock.patch.object(uia.user32, "PostMessageW") as click:
                self.assertFalse(uia.post_click(1, 0, 0))
                self.assertEqual(uia.snapshot(1), [])
            click.assert_not_called()
        finally:
            gg.set_input_locked(False)

    def test_reason_fails_closed(self):
        from calibrated_tables import app, win32
        with mock.patch.object(win32, "snapshot_processes", side_effect=OSError("boom")):
            self.assertTrue(app._gg_reason().startswith("detection failed"))
        with mock.patch.object(win32, "snapshot_processes", return_value={}):
            self.assertTrue(app._gg_reason().startswith("detection failed"))
        with mock.patch.object(win32, "snapshot_processes", return_value={9: "ggnet.exe"}):
            self.assertEqual(app._gg_reason(), "ggnet.exe")
        with mock.patch.object(win32, "snapshot_processes", return_value={9: "launcher.exe"}), \
                mock.patch.object(win32, "process_image_path", return_value=""):
            self.assertTrue(app._gg_reason().startswith("detection failed"))


class NoTilingCode(unittest.TestCase):
    """GG executable names live only in the guard module."""

    FORBIDDEN = ("ggnet.exe", "ggpoker.exe", "clubgg.exe", "natural8.exe", "pokerok.exe", "ggpcom", "ggpokerca")

    def test_package_source(self):
        for path in PKG.glob("*.py"):
            if path.name == "gg.py":
                continue
            text = path.read_text(encoding="utf-8").lower()
            for token in self.FORBIDDEN:
                self.assertNotIn(token, text, f"{path.name} contains {token}")

    def test_guard_module_parses(self):
        ast.parse((PKG / "gg.py").read_text(encoding="utf-8"))
