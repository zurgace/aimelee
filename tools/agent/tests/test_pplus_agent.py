"""pplus_agent.py: the AI's pad as pad_set arguments, P+ state as slippi-ai's GameState, and one
match's loop against a scripted watcher and harness. The GameState and loop tests need libmelee
(slippi-ai's environment) and are skipped elsewhere. No Dolphin or model needed."""

import sys
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import bridge  # noqa: E402
import pplus_agent as A  # noqa: E402
import pplus_state as S  # noqa: E402

try:
    import melee
except ImportError:
    melee = None

FD = 0x02


def fighter(port, ft_kind, **kw):
    f = dict(port=port, char_kind=0, ft_kind=ft_kind, instance=0, x=0.0, y=0.0, speed_x=0.0, speed_y=0.0,
             facing=1.0, damage=0.0, stocks=4, action=0, motion=0, motion_frame=0.0, on_ground=True, situation=0,
             jumps_used=0, total_jumps=2, shield=60.0, invulnerable=False, hit_status=0)
    f.update(kw)
    return S.Fighter(**f)


def state(frame, fighters, game_set=False, stage=FD):
    return S.State(frame=frame, scene=S.SCENE_MATCH, in_match=True, started=True, game_set=game_set,
                   match_frame=frame, stage=stage, fighters=fighters)


class PadTest(unittest.TestCase):
    def test_melee_pad_to_pad_set(self):
        pad = bridge.Pad(button=bridge.BUTTON_A | bridge.BUTTON_R | bridge.BUTTON_START, stick_x=80, stick_y=-80,
                         cstick_x=0, cstick_y=22, trigger_l=43, trigger_r=140)
        args = A.pad_set_args(1, pad)
        self.assertEqual(args["port"], 1)
        self.assertEqual(sorted(args["buttons"]), ["A", "R"], "slippi-ai never pauses the game")
        self.assertEqual(args["main"], [128 + 97, 128 - 97])
        self.assertEqual(args["c"], [128, 128], "22 is inside Melee's deadzone")
        self.assertEqual((args["l"], args["r"]), (45, 140), "a shield press reaches P+'s 45")
        self.assertEqual(A.pad_set_args(1, bridge.Pad.neutral()),
                         {"port": 1, "buttons": [], "main": [128, 128], "c": [128, 128], "l": 0, "r": 0})


class CharactersTest(unittest.TestCase):
    def test_every_offered_fighter_is_one_medium_v2_plays(self):
        import pplus_tables as T

        kinds = [ft for _, ft in A.AI_CHARACTERS.values()]
        self.assertTrue(all(T.playable(ft) for ft in kinds))
        self.assertEqual(len({css for css, _ in A.AI_CHARACTERS.values()}), len(kinds))
        self.assertNotIn(0x0F, kinds, "Ice Climbers: Nana isn't read from P+")


@unittest.skipIf(melee is None, "needs libmelee (slippi-ai's environment)")
class GameStateTest(unittest.TestCase):
    def test_what_slippi_ai_reads(self):
        from slippi_db.parse_libmelee import Parser

        st = state(10, [fighter(0, 0x06, x=-30.0, y=10.0, damage=12.7, situation=2, on_ground=False, jumps_used=1,
                                action=0x0C, motion=0x1A, facing=-1.0, shield=42.5),
                        fighter(1, 0x13, x=30.0, action=0x10E)])
        gs = A.game_state(st, -123, 25, (1.5, 2.0, 1.0, 0.0))
        self.assertEqual(sorted(gs.players), [1, 2], "libmelee ports are P+'s plus one")
        fox, falco = gs.players[1], gs.players[2]
        self.assertEqual((fox.character, falco.character), (melee.Character.FOX, melee.Character.FALCO))
        self.assertEqual(fox.action, melee.Action.JUMPING_ARIAL_BACKWARD)
        self.assertEqual(falco.action, melee.Action.ENTRY)
        self.assertEqual((fox.position.x, fox.position.y), (-43.0, 10.0))
        self.assertEqual((fox.on_ground, fox.facing, fox.jumps_left, fox.shield_strength), (False, False, 1, 42.5))
        game = Parser(ports=[2, 1]).get_game(gs)
        self.assertEqual((int(game.stage), int(game.p0.character), int(game.p1.percent)), (25, 22, 12))
        self.assertEqual((float(game.randall.x), bool(game.items.item_0.exists)), (0.0, False))


class FakeBrain:
    def __init__(self):
        self.frames, self.ports = [], None
        self.crash_on, self.rebuilt = set(), 0

    def supports(self, character):
        return True

    def start_match(self, port, opponent_port):
        self.ports = (port, opponent_port)

    def step(self, gs):
        self.frames.append(gs.frame)
        if gs.frame in self.crash_on:
            self.crash_on.discard(gs.frame)
            raise ValueError("boom")
        return bridge.Pad(button=bridge.BUTTON_B)

    def rebuild(self, port):
        self.rebuilt += 1
        return 0.5


class FakeWatch:
    def __init__(self, states):
        self.states = list(states)
        self.values = {}
        self.current = None
        self.done = False

    def poll(self, timeout=1.0):
        if not self.states:
            self.done = True
            return 0
        self.current = self.states.pop(0)
        return 1

    def state(self):
        return self.current


@unittest.skipIf(melee is None, "needs libmelee (slippi-ai's environment)")
class MatchLoopTest(unittest.TestCase):
    def session(self, states):
        watch = FakeWatch(states)
        calls = []
        h = types.SimpleNamespace(call=lambda cmd, **kw: calls.append((cmd, kw)))
        # Dolphin "closes" once the script runs out.
        link = types.SimpleNamespace(h=h, watch=watch, proc=types.SimpleNamespace(
            poll=lambda: 0 if watch.done else None))
        brain, logs = FakeBrain(), []
        return A.Session(brain, link, 1, 0x13, log=logs.append), brain, calls, logs

    def run_match(self, states, ft_kind=0x13):
        session, brain, calls, logs = self.session(states)
        stats, last = session.play_match()
        return brain, calls, stats, logs, last

    def test_a_crash_restarts_the_ai_in_the_same_match(self):
        f = [fighter(0, 0x06), fighter(1, 0x13)]
        session, brain, calls, logs = self.session([state(n, f) for n in range(100, 106)]
                                                   + [state(106, f, game_set=True)])
        brain.crash_on = {-122}
        session.match()  # crashes on its second frame
        self.assertEqual((brain.rebuilt, session.restarts), (1, 1))
        self.assertIn("the AI crashed", logs[1])
        self.assertIn("ValueError: boom", logs[1])
        session.match()  # the rest of the match, from a fresh reset
        self.assertEqual(brain.frames, [-123, -122, -123, -122, -121, -120])
        self.assertIn("match over", logs[-1])

    def test_after_too_many_crashes_the_ai_stands_still(self):
        f = [fighter(0, 0x06), fighter(1, 0x13)]
        session, brain, calls, logs = self.session([state(n, f) for n in range(100, 120)])
        session.restarts = A.MAX_RESTARTS
        brain.crash_on = {-123}
        session.match()
        self.assertTrue(session.broken)
        self.assertEqual(brain.rebuilt, 0)
        session.match()
        self.assertEqual(brain.frames, [-123], "no more steps")

    def test_one_step_a_frame_from_minus_123_until_game_set(self):
        f = [fighter(0, 0x06), fighter(1, 0x13)]
        frames = [100, 101, 102, 102, 105, 106]  # a paused frame, two frames missed
        brain, calls, stats, logs, last = self.run_match([state(n, f) for n in frames] + [state(107, f, game_set=True)])
        self.assertEqual(brain.ports, (2, 1))
        self.assertEqual(brain.frames, [-123, -122, -121, -118, -117])
        self.assertEqual(stats.missed, 2)
        sets = [kw for cmd, kw in calls if cmd == "pad_set"]
        self.assertEqual(len(sets), 6, "five steps, then neutral at game set")
        self.assertEqual(sets[0]["buttons"], ["B"])
        self.assertEqual((sets[-1]["port"], sets[-1]["buttons"]), (1, []))
        self.assertTrue(last.game_set)
        self.assertIn("Falco: slippi-ai plays P2 vs Fox on Final Destination", logs[0])

    def test_a_fighter_it_cannot_play_stands_still(self):
        f = [fighter(0, 0x06), fighter(1, 0x2C)]  # Wolf: not a Melee veteran
        brain, calls, stats, logs, _ = self.run_match([state(n, f) for n in (1, 2, 3)])
        self.assertEqual(brain.frames, [])
        self.assertIn("no AI plays P+ fighter 0x2c", logs[0])

    def test_an_unmeasured_stage_reads_as_battlefield(self):
        f = [fighter(0, 0x06), fighter(1, 0x13)]
        brain, calls, stats, logs, _ = self.run_match([state(n, f, stage=0x05) for n in (1, 2)])
        self.assertEqual(len(brain.frames), 2)
        self.assertIn("P+ stage 0x05 is not measured", logs[0])


if __name__ == "__main__":
    unittest.main()
