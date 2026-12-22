"""pplus_menu.py's geometry and stick helpers, on a synthetic roster and stage table, and to_css
against a simulated main menu (watched values only)."""

import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pplus_menu as M  # noqa: E402
import pplus_state as S  # noqa: E402

# Where each stick press moves the hover, as seen live on Brawl Online 0.2.44 (unlisted: no move).
MOVES = {
    (0, "left"): 1, (0, "right"): 1, (0, "up"): 2, (1, "down"): 4, (1, "left"): 0, (1, "right"): 0,
    (1, "up"): 4, (2, "down"): 0, (2, "left"): 5, (2, "right"): 3, (2, "up"): 0, (3, "right"): 4, (3, "up"): 0,
    (4, "down"): 1, (4, "right"): 5, (4, "up"): 1, (5, "right"): 2, (5, "up"): 1,
    (6, "down"): 9, (6, "left"): 10, (6, "right"): 10, (6, "up"): 9, (7, "down"): 8, (7, "left"): 6,
    (7, "right"): 6, (7, "up"): 10, (8, "down"): 10, (8, "left"): 9, (8, "up"): 7, (9, "down"): 6,
    (9, "left"): 11, (9, "up"): 6, (10, "down"): 7, (10, "left"): 6, (10, "right"): 6, (11, "down"): 10,
    (11, "up"): 7, (0x12, "right"): 0x13, (0x13, "left"): 0x12,
}
# A on a button: the sub-menu it opens and the button hovered there (Solo's is made up).
OPENS = {0: (M.SUB_VERSUS, M.FIGHT), 1: (2, 0x0C), 2: (M.SUB_ONLINE, 0x12)}
# B from a sub-menu: back to the main menu, hovering the button that opened it.
BACK = {M.SUB_VERSUS: M.VERSUS, 2: 1, M.SUB_ONLINE: 2}


class MenuSim:
    """Brawl Online's boot menus, one frame a poll: presses (a button or the stick leaving neutral)
    act on the frame they start. Records what it acted on."""

    def __init__(self, scene, sub=0, hovered=0, deaf=False):
        self.values = dict.fromkeys(S.locations(), 0)
        self.scene, self.sub, self.hovered, self.deaf = scene, sub, hovered, deaf
        self.pad, self.held, self.acted, self.frames = {}, set(), [], 0
        self.show()

    def show(self):
        raw = self.scene.encode().ljust(8, b"\0")
        self.values["scene0"], self.values["scene1"] = struct.unpack(">II", raw)
        self.values["menu.sub"], self.values["menu.hovered"] = self.sub, self.hovered

    def call(self, cmd, **kw):  # the harness
        if cmd == "pad_set" and kw["port"] == 0:
            self.pad = kw

    def poll(self, timeout=1.0):
        self.frames += 1
        x, y = self.pad.get("main", (128, 128))
        stick = {"up"} if y > 192 else {"down"} if y < 64 else {"right"} if x > 192 else {"left"} if x < 64 else set()
        now = set(self.pad.get("buttons", ())) | stick
        for press in sorted(now - self.held):
            if not self.deaf:
                self.act(press)
        self.held = now
        self.show()
        return 1

    def act(self, press):
        self.acted.append(press)
        if self.scene == M.TITLE and press == "START":
            self.scene, self.sub, self.hovered = M.MAIN_MENU, M.SUB_MAIN, M.VERSUS
        elif self.scene != M.MAIN_MENU:
            return
        elif press == "A" and self.hovered == M.FIGHT:
            self.scene = S.SCENE_CSS
        elif press == "A" and self.sub == M.SUB_MAIN and self.hovered in OPENS:
            self.sub, self.hovered = OPENS[self.hovered]
        elif press == "B" and self.sub == M.SUB_MAIN:
            self.scene = M.TITLE
        elif press == "B":
            self.sub, self.hovered = M.SUB_MAIN, BACK[self.sub]
        else:
            self.hovered = MOVES.get((self.hovered, press), self.hovered)


def to_css(sim):
    M.Menu(sim, sim).to_css()
    return sim.acted


class GeometryTest(unittest.TestCase):
    def test_css_rows_alternate_nine_and_eight(self):
        roster = list(range(100, 143))
        self.assertEqual(M.css_icon(roster, 100), (-25.2, 13.0))   # row 0, first of 9
        x, y = M.css_icon(roster, 109)                              # row 1, first of 8
        self.assertAlmostEqual(x, -22.05)
        self.assertEqual(y, 9.75)
        self.assertEqual(M.css_icon(roster, 117), (-25.2, 6.5))     # row 2, first of 9
        with self.assertRaises(ValueError):
            M.css_icon(roster, 7)

    def test_css_under_is_the_icon_at_a_point(self):
        roster = list(range(100, 143))
        for css_id in (100, 109, 142):
            x, y = M.css_icon(roster, css_id)
            self.assertEqual(M.css_under(roster, x + 3, y - 1.5), css_id)
        self.assertIsNone(M.css_under(roster, 0.0, -20.0), "below the grid")

    def test_sss_icons(self):
        self.assertEqual(M.sss_icon(0), (-18.8, -5.0))
        x, y = M.sss_icon(17)
        self.assertAlmostEqual(x, 0.4)
        self.assertAlmostEqual(y, -15.1)
        x, y = M.sss_icon(14, 19)  # page 2: 19 stages, its last row of 5 centred
        self.assertAlmostEqual(x, -12.4)
        self.assertAlmostEqual(y, -15.1)
        self.assertAlmostEqual(M.sss_icon(13, 19)[0], 19.6)  # full rows unchanged

    def test_stage_position_reads_every_page(self):
        pages = bytes([3, 4, 0, 2]) + bytes(36) + bytes([2, 1, 3]) + bytes(37)
        kinds = bytearray(16)
        kinds[2 * 0], kinds[2 * 1], kinds[2 * 2], kinds[2 * 3], kinds[2 * 4] = 0x0A, 0x2F, 0x01, 0x07, 0x02
        self.assertEqual(M.stage_position(pages, kinds, 0x01), (0, 2))
        self.assertEqual(M.stage_position(pages, kinds, 0x02), (0, 0))
        self.assertEqual(M.stage_position(pages, kinds, 0x07), (1, 1))
        self.assertEqual(M.stage_position(pages[:0x28], kinds, 0x02), (0, 0))  # page 0 only, as read
        with self.assertRaises(M.MenuError):
            M.stage_position(pages[:0x28], kinds, 0x2F)
        with self.assertRaises(M.MenuError):
            M.stage_position(pages, kinds, 0x05)

    def test_code_menu_value(self):
        def line(kind, text, value):  # as P+ lays them out: size, type, text offset, value, default, options
            text = text.ljust(20, b"\0")
            return struct.pack(">HBxxHxI4xI4xI4x", 0x20 + len(text), kind, 0x20, value, value, 0x804E0100) + text

        menu = (bytes(0x40) + line(3, b"Autosave Replays", 0) + line(0, b"Debug Mode:  %s", 0)
                + line(0, b"Autosave Replays: %s", 1) + bytes(0x40))
        at = M.code_menu_value(menu, b"Autosave Replays")
        self.assertEqual(at, 0x40 + 2 * 0x34 + 8, "the selection, not the title with the same text")
        self.assertEqual(menu[at:at + 4], bytes([0, 0, 0, 1]))
        self.assertIsNone(M.code_menu_value(menu, b"Autoskip"))

    def test_stick_toward(self):
        self.assertEqual(M.stick_toward(0.2, 3.0, 0.4), 128)
        self.assertEqual(M.stick_toward(0.5, 3.0, 0.4), 158)    # at least 30 off neutral
        self.assertEqual(M.stick_toward(-10, 3.0, 0.4), 1)     # full tilt
        self.assertEqual(M.stick_toward(1.5, 3.0, 0.4), 192)   # proportional nearer


class ToCssTest(unittest.TestCase):
    def test_from_brawl_online_0_2_44s_online_menu(self):
        sim = MenuSim(M.MAIN_MENU, M.SUB_ONLINE, 0x13)
        self.assertEqual(to_css(sim), ["B", "up", "A", "A"])
        self.assertEqual(sim.scene, S.SCENE_CSS)

    def test_from_anywhere_on_the_main_menu(self):
        for hovered, path in ((0, ["A"]), (1, ["left", "A"]), (3, ["up", "A"]), (5, ["up", "left", "A"])):
            self.assertEqual(to_css(MenuSim(M.MAIN_MENU, M.SUB_MAIN, hovered)), path + ["A"], hovered)

    def test_from_anywhere_on_the_versus_menu(self):
        for hovered in range(7, 12):
            acted = to_css(MenuSim(M.MAIN_MENU, M.SUB_VERSUS, hovered))
            self.assertEqual(acted[-1], "A")
            self.assertLessEqual(len(acted), 3, hovered)

    def test_another_sub_menu_backs_out(self):
        self.assertEqual(to_css(MenuSim(M.MAIN_MENU, 2, 0x0C)), ["B", "left", "A", "A"])

    def test_from_the_title_screen(self):
        self.assertEqual(to_css(MenuSim(M.TITLE)), ["START", "A", "A"])

    def test_already_on_the_character_select(self):
        sim = MenuSim(S.SCENE_CSS)
        self.assertEqual(to_css(sim), [])
        self.assertLess(sim.frames, 30)

    def test_a_menu_that_never_answers_gives_up(self):
        sim = MenuSim(M.MAIN_MENU, M.SUB_ONLINE, 0x12, deaf=True)
        with self.assertRaises(M.MenuError):
            to_css(sim)
        self.assertLess(sim.frames, 20 * 200)


if __name__ == "__main__":
    unittest.main()
