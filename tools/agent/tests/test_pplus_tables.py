"""pplus_tables.py: characters, stages, action states and units; names checked against libmelee
when it is installed (skipped otherwise)."""

import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import pplus_coverage  # noqa: E402
import pplus_tables as t  # noqa: E402

try:
    import melee
except ImportError:
    melee = None

FALCO, FOX, MARTH, WOLF = 0x13, 0x06, 0x11, 0x2C
G, A = t.GROUND, t.AIR


class ActionTest(unittest.TestCase):
    def test_common(self):
        self.assertEqual(t.melee_action(FALCO, 0x00, 0x00, G), 14)  # Wait -> STANDING
        self.assertEqual(t.melee_action(WOLF, 0x33, 0x63, A), 66)  # Attack_Air, fair motion -> FAIR
        self.assertEqual(t.melee_action(FALCO, 0x33, 0x9999, A), 65)  # unknown motion: NAIR
        self.assertEqual(t.melee_action(MARTH, 0x4D, 0xB4, G), 192)  # Down_Wait face down
        self.assertIsNone(t.melee_action(FALCO, 0x7F, 0, A))  # Air_Lasso: not in the tables

    def test_specials(self):
        self.assertEqual(t.melee_action(FALCO, 0x112, 0x1D1, A), 344)  # SpecialAirNStart
        self.assertEqual(t.melee_action(FOX, 0x117, 0x1DC, G), 355)  # SpecialHi on the ground
        self.assertEqual(t.melee_action(FOX, 0x117, 0x1DC, A), 356)  # SpecialAirHi
        self.assertEqual(t.melee_action(FALCO, 0x115, 0x39, G), 360)  # P+ Falco's SpecialLwStart
        self.assertEqual(t.melee_action(FOX, 0x115, 0x1E0, G), 360)  # Fox's
        self.assertEqual(t.melee_action(MARTH, 0x115, 0x1EA, G), 369)  # SpecialLw (counter)
        self.assertIsNone(t.melee_action(WOLF, 0x112, 0x1CE, G))  # Wolf's specials: unmapped
        self.assertIsNone(t.melee_action(FALCO, 0x112, 0x40, G))

    def test_every_action_is_melee_sized(self):
        def flat(e):
            if isinstance(e, dict):
                return [a for v in e.values() for a in flat(v)]
            return list(e) if isinstance(e, tuple) else [e]
        actions = [a for e in t.COMMON.values() for a in flat(e)]
        actions += [a for s in t.SPECIALS.values() for e in s.values() for a in flat(e)]
        self.assertTrue(all(0 <= a < 0x18F for a in actions))  # slippi-ai's one-hot
        self.assertTrue(all(a < 341 for e in t.COMMON.values() for a in flat(e)))


class CharacterTest(unittest.TestCase):
    def test_playable(self):
        self.assertTrue(t.playable(FALCO) and t.playable(FOX) and t.playable(MARTH))
        self.assertEqual(t.CHARACTERS[WOLF], (t.FOX, False))
        self.assertFalse(t.playable(WOLF))  # approximate, so not offered as slippi-ai's
        self.assertFalse(t.playable(0x00))  # Mario: exact, but medium-v2 has no Mario
        self.assertEqual(len(t.MEDIUM_V2), 12)


class StageTest(unittest.TestCase):
    def test_battlefield_is_melees(self):
        melee_stage, exact, tr = t.stage_transform(0x01)
        self.assertEqual((melee_stage, exact), (t.BATTLEFIELD, True))
        for got, want in zip(tr, (1, 0, 1, 0)):
            self.assertAlmostEqual(got, want, places=3)

    def test_edges_and_platforms_line_up(self):
        _, _, tr = t.stage_transform(0x2E)  # Pokemon Stadium 2
        x, y = t.to_melee_xy(tr, 89.09, 26.30)
        edge, side, _ = t.MELEE_GEOMETRY[t.POKEMON_STADIUM]
        self.assertAlmostEqual(x, edge, places=3)
        self.assertAlmostEqual(y, side, places=3)
        self.assertAlmostEqual(t.to_melee_xy(tr, -89.09, -0.80)[1], 0.0, places=6)
        _, _, tr = t.stage_transform(0x0D)  # Yoshi's Island: off centre
        self.assertAlmostEqual(t.to_melee_xy(tr, -56.81, 11.6)[0], -56.0, places=3)
        self.assertAlmostEqual(t.to_melee_xy(tr, 59.65, 11.6)[0], 56.0, places=3)
        self.assertIsNone(t.stage_transform(0x99))  # not a stage

    def test_every_row_lines_up(self):
        for stage_id, (melee_stage, _, left, right, ground, plat) in t.STAGES.items():
            _, _, tr = t.stage_transform(stage_id)
            edge, side, top = t.MELEE_GEOMETRY[melee_stage]
            for x, want in ((left, -edge), (right, edge)):
                got_x, got_y = t.to_melee_xy(tr, x, ground)
                self.assertAlmostEqual(got_x, want, places=3, msg=hex(stage_id))
                self.assertAlmostEqual(got_y, 0.0, places=6, msg=hex(stage_id))
            if plat:
                want = side if plat[1] == "side" else top
                self.assertAlmostEqual(t.to_melee_xy(tr, 0, plat[0])[1], want, places=3, msg=hex(stage_id))

    def test_live_rows(self):
        melee_stage, exact, tr = t.stage_transform(0x47)  # Golden Temple: its floor at 15.3
        self.assertEqual((melee_stage, exact), (t.BATTLEFIELD, False))
        self.assertAlmostEqual(t.to_melee_xy(tr, 70.2, 15.3)[0], 68.4, places=3)
        self.assertAlmostEqual(t.to_melee_xy(tr, 0, 71.0)[1], 54.4, places=3)
        _, _, tr = t.stage_transform(0x1D)  # Distant Planet: off centre, wider than Pokemon Stadium
        self.assertAlmostEqual(t.to_melee_xy(tr, -89.25, 0.0)[0], -87.75, places=3)
        self.assertAlmostEqual(t.to_melee_xy(tr, 92.41, 26.12)[1], 25.0, places=3)
        melee_stage, _, tr = t.stage_transform(0x48)  # Bell Tower: no platform
        self.assertEqual((melee_stage, tr[2:]), (t.FINAL_DESTINATION, (1.0, 0.0)))
        self.assertIsNone(t.stage_transform(0x22))  # Shadow Moses Island: walls, not measured


class UnitTest(unittest.TestCase):
    def test_units(self):
        self.assertEqual(t.shield_to_melee(60.0), 60.0)
        self.assertEqual(t.jumps_left(0, 2), 2)
        self.assertEqual(t.jumps_left(3, 2), 0)


class CoverageTest(unittest.TestCase):
    def test_report(self):
        class Rep:
            frames, fighters = 3, {1: None}

            def fighter(self, port, i):
                return {"ft_kind": FALCO, "status": [0, 0x7F, 0x112][i], "motion": 0x1CE, "situation": G}

        cov = pplus_coverage.coverage([Rep()])
        self.assertEqual(cov[FALCO][:2], [3, 2])
        out = pplus_coverage.report(cov)
        self.assertIn("| Falco | 3 | 66.67% | 0x7F/0x1CE: 1 |", out)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(pplus_coverage.main([]), 2)


@unittest.skipIf(melee is None, "libmelee is not installed")
class LibmeleeTest(unittest.TestCase):
    def test_names(self):
        for name in ("MARIO", "FOX", "CPTFALCON", "SHEIK", "POPO", "JIGGLYPUFF", "MARTH", "YLINK",
                     "FALCO", "GAMEANDWATCH", "ROY"):
            self.assertEqual(getattr(t, name), melee.Character[name].value, name)
        for name in ("YOSHIS_STORY", "FOUNTAIN_OF_DREAMS", "POKEMON_STADIUM", "BATTLEFIELD",
                     "FINAL_DESTINATION", "DREAMLAND"):
            self.assertEqual(getattr(t, name), melee.Stage[name].value, name)
        for a in (14, 66, 236, 253, 322):
            melee.Action(a)

    def test_geometry(self):
        from melee import stages
        for value, (edge, side, top) in t.MELEE_GEOMETRY.items():
            s = melee.Stage(value)
            self.assertAlmostEqual(edge, stages.EDGE_GROUND_POSITION[s], places=5)
            if side is not None:
                self.assertAlmostEqual(side, stages.left_platform_position(s)[0], places=5)
            self.assertEqual(top, stages.top_platform_position(s)[0])


class PlayerTest(unittest.TestCase):
    def test_mapped_and_rest(self):
        ident = (1.0, 0.0, 1.0, 0.0)
        p = t.melee_player(0x06, 0, 0, t.GROUND, 10.0, 0.0, -1.0, 12.5, 60.0, 0, 1, 2, ident)
        self.assertEqual((p["character"], p["x"], p["facing"], p["on_ground"]), (t.FOX, 10.0, False, True))
        self.assertEqual((p["jumps_left"], p["shield_strength"], p["percent"]), (1, 60.0, 12.5))
        self.assertIsNotNone(t.melee_action(0x06, 0, 0, t.GROUND))
        # A status the tables don't cover reads as the rest pose of its situation.
        p = t.melee_player(0x06, 0xFFFF, 0xFFFF, t.AIR, 0.0, 30.0, 1.0, 0.0, 60.0, 0, 2, 2, (1.0, 0, 1.0, 5.0))
        self.assertEqual((p["action"], p["y"], p["jumps_left"]), (29, 35.0, 0))


if __name__ == "__main__":
    unittest.main()
