"""pplus_agent.py: the AI's pad as pad_set arguments, P+ state as slippi-ai's GameState, and one
match's loop against a scripted watcher and harness. The GameState and loop tests need libmelee
(slippi-ai's environment) and are skipped elsewhere. No Dolphin or model needed."""

import struct
import sys
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import bridge  # noqa: E402
import pplus_agent as A  # noqa: E402
import pplus_menu as M  # noqa: E402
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
        return character is not melee.Character.YOSHI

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
        self.assertIn("stands still until the next match", logs[-1])
        session.match()
        self.assertEqual(brain.frames, [-123], "no more steps")
        session.w.states = [state(n, f) for n in range(200, 203)]
        session.match()
        self.assertEqual(brain.frames, [-123, -123, -122, -121], "the next match starts afresh")

    def test_a_refusal_holds_only_until_the_fighters_change(self):
        loading = [fighter(0, 0x00), fighter(1, 0x00)]  # no fighter behind the entry yet: it reads as Mario
        brain, calls, stats, logs, _ = self.run_match([state(n, loading) for n in (1, 2)] + [
            state(n, [fighter(0, 0x06), fighter(1, 0x13)]) for n in (3, 4)])
        self.assertEqual(brain.frames, [-123, -122])
        self.assertIn("no AI plays P+ fighter 0x00", logs[0])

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
        brain, calls, stats, logs, _ = self.run_match([state(n, f, stage=0x99) for n in (1, 2)])
        self.assertEqual(len(brain.frames), 2)
        self.assertIn("P+ stage 0x99 is not measured", logs[0])


ROSTER = bytes([M.FOX, M.FALCO, M.MARTH, 0x00, M.YOSHI, *range(0x30, 0x4F)])  # made up, but for the AI's
CODE_MENU = struct.pack(">HBxxHxI4xI4xI4x", 0x34, 0, 0x20, 1, 1, 0x804E0100) + b"Autosave Replays: %s" + bytes(0x40)


class Game:
    """P+ as the session sees it: watched values, one frame a poll, and the harness. `play` is a generator
    that plays the owner's part and the game's own; the window closes when it ends. Entries and frames are
    Brawl's: fighters created at frames 2 and 92 of a match, GO at 214, freed (id -1) after it."""

    def __init__(self, play):
        self.values = dict.fromkeys(S.locations(), 0)
        for i in range(S.PORTS):
            self.values[f"p{i}.port"] = 0xCCCCCCCC
        self.pads, self.held, self.hand = {}, {0: set(), 1: set()}, {0: [0.0, -5.0], 1: [5.0, -5.0]}
        self.token = {}  # where each placed token lies
        self.written, self.closed, self.play = [], False, play(self)
        self.scene("scSelctC")
        self.values["css0.kind"], self.values["css0.token"] = M.CSS_HUMAN, 1 << 24

    def scene(self, name):
        self.values["scene0"], self.values["scene1"] = struct.unpack(">II", name.encode().ljust(8, b"\0"))

    # The harness.
    def call(self, cmd, **kw):
        if cmd == "pad_set":
            self.pads[kw["port"]] = kw
        elif cmd == "write_mem":
            self.written.append((kw["addr"], kw["hex"]))

    def read_mem(self, addr, length):
        return {M.ROSTER: ROSTER + b"\xff" * 8, M.CODE_MENU: CODE_MENU}[addr]

    # The MemoryWatcher.
    def poll(self, timeout=1.0):
        try:
            if next(self.play, "closed") == "paused":
                return 0
        except StopIteration:
            pass
        self.closed = self.play.gi_frame is None
        if self.closed:
            return 0
        self.values["frame"] += 1
        if S.scene_name(self.values) == S.SCENE_CSS:
            for port in (0, 1):
                self.css(port)
        return 1

    def state(self):
        return S.decode(self.values)

    def css(self, port):
        v, pad, hand = self.values, self.pads.get(port, {}), self.hand[port]
        now = set(pad.get("buttons", ()))
        pressed, self.held[port] = now - self.held[port], now
        for k in (0, 1):
            hand[k] += (pad.get("main", (128, 128))[k] - 128) / 127
        holding = v[f"css{port}.token"] >> 24
        icon = next((c for c in ROSTER if abs(hand[0] - M.css_icon(ROSTER, c)[0]) < 3
                     and abs(hand[1] - M.css_icon(ROSTER, c)[1]) < 1.6), M.NO_CHAR)
        if v[f"css{port}.kind"] != M.CSS_HUMAN:
            if "A" in pressed:
                v[f"css{port}.kind"], holding = M.CSS_HUMAN, 1
        elif holding and "A" in pressed and icon != M.NO_CHAR:
            holding, self.token[port] = 0, list(hand)
        elif not holding and ("B" in pressed or "A" in pressed and self.on_token(port)):
            holding = 1
        if holding:
            v[f"css{port}.under"] = icon
        v[f"css{port}.token"] = holding << 24
        # Over its own token (3) reads a frame late, the worst case for telling whose token an A is for.
        v[f"css{port}.target"] = 7 if holding else 3 if self.on_token(port) and "A" not in pressed else 2
        if port == 0:
            v["p1_buttons"] = 0x100 * ("A" in now)
        v[f"css{port}.x"], v[f"css{port}.y"] = (struct.unpack(">I", struct.pack(">f", c))[0] for c in hand)

    def on_token(self, port):
        return all(abs(a - b) < 1 for a, b in zip(self.hand[port], self.token.get(port, (99, 99))))

    # The game's own part, a frame a yield.
    def match(self, *kinds, frames=300):
        v = self.values
        self.scene("scMelee")
        v["started"] = v["game_set"] = 0
        for n in range(-20, frames):  # loading first: the last match's entries are still there
            for i, born in enumerate((2, 92)):
                if n == born:
                    v[f"p{i}.port"], v[f"p{i}.id"], v[f"p{i}.0.ft_kind"] = i, 0x10001 * i, kinds[i]
                    v[f"p{i}.0.total_jumps"], v[f"p{i}.stocks"] = 2, 4
            v["started"] = int(n >= 214)
            yield
        v["game_set"] = 1 << 24
        for _ in range(5):
            yield
        for i in (0, 1):  # freed, the player number left behind
            v[f"p{i}.id"], v[f"p{i}.0.ft_kind"] = 0xFFFFFFFF, 0
        self.scene("scSelctC")

    def p1(self, css_id, button="A"):
        """The owner's hand goes to a character's icon and presses a button there."""
        self.hand[0] = [c + 0.5 for c in M.css_icon(ROSTER, css_id)]
        yield
        for buttons in ([button], [button], [], []):
            self.pads[0] = {"buttons": buttons}
            yield

    def until(self, ok, frames=900):
        for _ in range(frames):
            if ok():
                return
            yield
        raise AssertionError("the AI never got there")


@unittest.skipIf(melee is None, "needs libmelee (slippi-ai's environment)")
class ServeTest(unittest.TestCase):
    def serve(self, play):
        self.brain, self.logs, self.game = FakeBrain(), [], Game(play)
        link = types.SimpleNamespace(h=self.game, watch=self.game, proc=types.SimpleNamespace(
            poll=lambda: 0 if self.game.closed else None))
        A.Session(self.brain, link, 1, M.FALCO, log=self.logs.append).serve()

    def seated(self, css_id):
        v = self.game.values
        return v["css1.kind"] == M.CSS_HUMAN and v["css1.token"] == 0 and v["css1.under"] == css_id

    def test_match_after_match_without_a_restart(self):
        steps = [0]

        def play(game):
            for _ in range(3):
                yield from game.until(lambda: self.seated(M.FALCO))
                yield from game.match(0x06, 0x13)
                steps.append(len(self.brain.frames))
                yield "paused"  # no frames for a while: the player paused the game

        self.serve(play)
        self.assertEqual([b - a for a, b in zip(steps, steps[1:])], [208] * 3,
                         "each match from both fighters' creation, in the countdown, to game set")
        self.assertEqual(sum("match over" in line for line in self.logs), 3)
        self.assertNotIn("no AI plays", "".join(self.logs))
        self.assertEqual(self.game.written, [(M.CODE_MENU + 8, "00000000")], "P+'s replay autosave off, once")

    def test_a_token_placed_on_the_wrong_fighter_is_picked_back_up(self):
        def play(game):
            yield from game.until(lambda: self.seated(M.FALCO))
            game.values["css1.under"] = M.FOX
            yield from game.until(lambda: self.seated(M.FALCO))

        self.serve(play)

    def test_the_player_moves_the_ais_token_to_another_fighter(self):
        def play(game):
            v = game.values
            yield from game.until(lambda: self.seated(M.FALCO))
            for _ in range(40):  # until the AI is done with its own hand
                yield
            for button in "AAAB":  # their own token on Falco too: down, up, down, up
                yield from game.p1(M.FALCO, button)
                self.assertTrue(self.seated(M.FALCO), "those presses are for their own token")
            yield from game.p1(M.FOX)
            yield from game.p1(M.FALCO)
            yield from game.until(lambda: v["css1.token"])
            for unplayable in (0x00, M.YOSHI):  # nobody's, and one this model doesn't know
                yield from game.p1(unplayable)
                yield from game.until(lambda: abs(game.hand[1][0] - game.hand[0][0]) < 1)
                self.assertTrue(v["css1.token"], "still in the AI's hand, which goes along")
            yield from game.p1(M.MARTH)
            yield from game.until(lambda: self.seated(M.MARTH))
            yield from game.match(0x06, 0x11)
            yield from game.until(lambda: self.seated(M.MARTH))
            yield from game.p1(M.MARTH)
            yield from game.until(lambda: v["css1.token"])
            yield from game.p1(M.FOX, "B")      # their own token back up: called off
            yield from game.until(lambda: self.seated(M.MARTH))

        self.serve(play)
        self.assertEqual([line for line in self.logs if "that fighter" in line],
                         ["no AI plays that fighter; put its token on Falco, Fox, Marth, Falcon, Luigi, Peach, "
                          "Samus, Sheik, Puff, Pikachu"] * 2)
        self.assertEqual(self.logs.count("the AI now plays Marth on P2"), 1)
        self.assertTrue(any(line.startswith("Marth: slippi-ai plays P2 vs Fox") for line in self.logs), self.logs)


if __name__ == "__main__":
    unittest.main()
