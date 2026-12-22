#!/usr/bin/env python3
"""The newer Phillip (slippi-ai) plays Project+ in Brawl Online's Dolphin (PPLUS.md, phase 1).

    slippi-env/bin/python pplus_agent.py --model weights/slippi/medium-v2 [--character falco]
    slippi-env/bin/python pplus_agent.py --model weights/slippi/medium-v2 --smoke [--stage fd]

Runs in slippi-ai's own Python (play.py --game pplus sets it up and starts this). Boots P+ offline
(pplus_link), seats the AI on port 2 with its character (pplus_menu), and you play port 1 with
your controller: pick your character and the stage, and play. After a match, Start through the results
screen takes you back to the character select, for as many matches as you like. To change the AI's
character there, as with a token in Melee: place your own token, press A on the AI's, and press A
again on the fighter you want.

Each frame, P+'s state (pplus_state, from Dolphin's MemoryWatcher) goes through
pplus_tables.melee_player into the melee.GameState slippi-ai's agent reads, slippi_agent.SlippiBrain
steps on it, unchanged, and its pad goes to the game through pad_set (pplus_link.melee_stick and
melee_trigger). What P+ cannot tell it is left neutral: no items or projectiles, no Randall or
Fountain platforms, no Nana, and the controllers it was trained without.

--smoke plays it alone: the harness drives both ports through the menus, P1 stands still, the AI
plays until game set (or --seconds). Then the results, the character select, where P1 moves the AI's
token to another fighter, and a second match, read from its loading on as in real play. It prints a
PASS/FAIL report with the step latency and frames missed. Linux and macOS only (MemoryWatcher).
"""

import argparse
import functools
import json
import os
import random
import signal
import sys
import time
import traceback
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bridge  # noqa: E402
import harness  # noqa: E402
import pplus_link  # noqa: E402
import pplus_menu  # noqa: E402
import pplus_state  # noqa: E402
import pplus_tables as T  # noqa: E402

FIRST_FRAME = -123  # Melee's first frame: slippi-ai's agent resets on it
RESULTS = "scVsResu"
# The AI's characters: CSS id and ftKind, each checked live (the token placed, then the match's
# fighter). medium-v2's Ice Climbers are left out: Nana isn't read from P+.
M = pplus_menu
AI_CHARACTERS = {"falco": (M.FALCO, 0x13), "fox": (M.FOX, 0x06), "marth": (M.MARTH, 0x11),
                 "falcon": (M.CAPTAIN_FALCON, 0x09), "luigi": (M.LUIGI, 0x08), "peach": (M.PEACH, 0x0C),
                 "samus": (M.SAMUS, 0x03), "sheik": (M.SHEIK, 0x0E), "puff": (M.JIGGLYPUFF, 0x25),
                 "pikachu": (M.PIKACHU, 0x07), "yoshi": (M.YOSHI, 0x04)}
STAGES = {"bf": pplus_menu.BATTLEFIELD, "fd": pplus_menu.FINAL_DESTINATION}
# slippi-ai's buttons as pad_set names (it never presses Start).
BUTTONS = ((bridge.BUTTON_A, "A"), (bridge.BUTTON_B, "B"), (bridge.BUTTON_X, "X"), (bridge.BUTTON_Y, "Y"),
           (bridge.BUTTON_Z, "Z"), (bridge.BUTTON_L, "L"), (bridge.BUTTON_R, "R"), (bridge.BUTTON_UP, "DUP"))
CLIFF = (0x73, 0x7B)  # Brawl's Cliff_Catch_Move .. Cliff_Jump3
UNMEASURED_STAGE = (T.BATTLEFIELD, False, (1.0, 0.0, 1.0, 0.0))
# A pad_set after frame F's state shows in frame F+2 in P+, F+1 in Melee (PPLUS.md "1. Live link").
CONSOLE_DELAY = 1
MAX_RESTARTS = 5  # crashes the AI comes back from in one match


def say(msg):
    print(f"pplus: {msg}", flush=True)


def pad_set_args(port, pad):
    """A bridge.Pad (slippi_agent's controller: Melee units) as pad_set's arguments for P+."""
    stick = pplus_link.melee_stick
    return pplus_link.pad_args(port, [name for bit, name in BUTTONS if pad.button & bit],
                               main=(stick(pad.stick_x), stick(pad.stick_y)),
                               c=(stick(pad.cstick_x), stick(pad.cstick_y)),
                               l=pplus_link.melee_trigger(pad.trigger_l), r=pplus_link.melee_trigger(pad.trigger_r))


def fighter(st, port):
    return next((f for f in st.fighters if f.port == port), None)


def melee_fields(f, transform):
    return T.melee_player(f.ft_kind, f.action, f.motion, f.situation, f.x, f.y, f.facing, f.damage, f.shield,
                          f.invulnerable, f.jumps_used, f.total_jumps, transform)


def game_state(st, frame, stage, transform):
    """A melee.GameState for slippi-ai's agent (what slippi_db.parse_libmelee reads) from a
    pplus_state.State: libmelee ports are P+'s plus one."""
    import melee

    gs = melee.GameState(frame=frame, stage=melee.Stage(stage))
    for f in st.fighters:
        p = melee_fields(f, transform)
        ps = melee.PlayerState(character=melee.Character(p["character"]), action=melee.Action(p["action"]),
                               percent=p["percent"], shield_strength=p["shield_strength"], stock=f.stocks,
                               facing=p["facing"], invulnerable=p["invulnerable"], jumps_left=p["jumps_left"],
                               on_ground=p["on_ground"])
        ps.position.x, ps.position.y = p["x"], p["y"]
        gs.players[f.port + 1] = ps
    return gs


def percentile(values, q):
    v = sorted(values)
    return v[min(len(v) - 1, int(q * len(v)))] if v else float("nan")


class Stats:
    """One match as the AI saw it."""

    def __init__(self):
        self.steps = []        # ms from the frame's state to pad_set answered
        self.missed = 0        # game frames with no step (the state came late or merged)
        self.actions = Counter()
        self.unmapped = Counter()   # P+ statuses melee_action has no entry for, per port
        self.cliff = Counter()      # (status, situation) on the ledge: Brawl's Cliff_* statuses
        self.first = self.last = None

    def line(self):
        ms = self.steps
        return (f"{len(ms)} steps, {self.missed} frames missed, step p50 {percentile(ms, 0.5):.2f} ms, "
                f"p99 {percentile(ms, 0.99):.2f} ms, max {max(ms, default=float('nan')):.2f} ms")


class Session:
    """The AI on one P+ port, through the menus and the matches."""

    def __init__(self, brain, link, port, css_id, log=say, trace=None):
        self.brain, self.link, self.port, self.css_id, self.log = brain, link, port, css_id, log
        self.trace = trace  # a text file: one JSON line a step (P+ fighters, the Melee view, the pad)
        self.h, self.w = link.h, link.watch
        self.menu = pplus_menu.Menu(link.h, link.watch)
        self.restarts = 0  # crashes in this match
        self.p1 = (False, False)  # P1 on the last look: A down, hand empty over the grid

    def pad(self, **kw):
        self.h.call("pad_set", **pplus_link.pad_args(self.port, **kw))

    def alive(self):
        return self.link.proc is not None and self.link.proc.poll() is None

    # ---- menus

    @functools.cached_property
    def roster(self):
        return [b for b in self.h.read_mem(pplus_menu.ROSTER, 48) if b != 0xFF]

    def seated(self):
        css = self.menu.css
        return (css(self.port, "kind") == pplus_menu.CSS_HUMAN and css(self.port, "token") >> 16 == 0
                and css(self.port, "under") == self.css_id)

    def seat(self):
        """Join the character select on the AI's port and place its token (it stays placed after a match)."""
        for _ in range(30):  # just back on it, the panels take a moment to read right
            if self.seated():
                return True
            self.menu.frame()
        try:
            self.menu.join(self.port)
            self.menu.pick_character(self.port, self.css_id, self.roster)
        except pplus_menu.MenuError as e:
            self.log(f"could not seat the AI yet ({e}); trying again")
            self.pad()
            return False
        self.pad()
        return True

    def p1_presses(self):
        """The character P1's hand just pressed A on, or None. Look every frame. The hand was empty before the
        press too: the A that puts their own token down on the AI's character isn't one."""
        css = self.menu.css
        empty = css(0, "token") >> 16 == 0 and css(0, "target") == pplus_menu.HAND_EMPTY_OVER_GRID
        (was_down, was_empty), self.p1 = self.p1, (bool(self.menu.v["p1_buttons"] & bridge.BUTTON_A), empty)
        if was_down or not self.p1[0] or not (was_empty and empty):
            return None
        return pplus_menu.css_under(self.roster, css(0, "x"), css(0, "y"))

    def carry(self):
        """P1 pressed A on the AI's token: the AI's hand lifts it and goes along with theirs until they
        put it down; seat() then places it."""
        self.menu.tap(self.port, "B", frames=1)
        while self.carrying():
            self.menu.frame()
        self.pad()

    def carrying(self):
        """A frame of carry(). False once P1 pressed A on a fighter the model plays, which is the AI's from
        now on, or called it off: their own token back in their hand, or off the character select."""
        css = self.menu.css
        if self.menu.scene() != pplus_state.SCENE_CSS or css(0, "token") >> 16:
            return False
        icon = self.p1_presses()
        playable = {css_id: name.title() for name, (css_id, ft) in AI_CHARACTERS.items() if self.plays(ft)}
        if icon in playable:
            self.css_id = icon
            self.log(f"the AI now plays {playable[icon]} on P{self.port + 1}")
            return False
        if icon is not None:
            self.log(f"no AI plays that fighter; put its token on {', '.join(playable.values())}")
        self.menu.pad(self.port, main=[pplus_menu.stick_toward(css(0, k) - css(self.port, k), 3.0, 0.4)
                                       for k in ("x", "y")])
        return True

    def leave_results(self, also=(), every=60):
        """Start on the AI's port (and `also`'s) now and then: the results screen goes on once every
        player pressed it, a press it saw begin (a Start held from before doesn't count)."""
        n = 0
        while self.menu.scene() == RESULTS:
            if n % every == 0:
                for port in (self.port, *also):
                    self.menu.pad(port, buttons=["START"])
                self.menu.frame(3)
                for port in (self.port, *also):
                    self.menu.pad(port)
            self.menu.frame()
            n += 1

    def autosave_off(self):
        """P+'s "Autosave Replays" off (on in the netplay Code Menu we boot): it holds the end of every match
        about 7 s writing to the card, and on a full card forever. Our card is a throwaway copy, so those
        replays were lost anyway. Set once: the player's own Code Menu changes hold."""
        try:
            at = pplus_menu.code_menu_value(self.h.read_mem(pplus_menu.CODE_MENU, pplus_menu.CODE_MENU_SIZE),
                                            b"Autosave Replays")
            if at is not None:
                self.h.call("write_mem", addr=pplus_menu.CODE_MENU + at, hex="00000000")
                return True
            why = "not in the Code Menu"
        except pplus_link.HarnessError as e:
            why = e
        self.log(f"P+'s replay autosave stays as it is ({why}): the end of a match may take longer")
        return False

    # ---- a match

    def plays(self, ft_kind):
        """Whether the loaded model plays this P+ fighter."""
        import melee

        return T.playable(ft_kind) and self.brain.supports(melee.Character(T.CHARACTERS[ft_kind][0]))

    def choose(self, st):
        """slippi-ai's setup for this match, or None when it can't play it (the port stands still)."""
        import melee
        import slippi_agent

        if self.restarts > MAX_RESTARTS:
            return None
        me = fighter(st, self.port)
        them = [f for f in st.fighters if f.port != self.port]
        if len(them) != 1:
            self.log(f"slippi-ai plays one-on-one only ({len(st.fighters)} fighters here)")
            return None
        them = them[0]
        if not self.plays(me.ft_kind):
            self.log(f"no AI plays P+ fighter {me.ft_kind:#04x}; P{self.port + 1} stands still this match")
            return None
        if them.ft_kind not in T.CHARACTERS:
            self.log(f"P+ fighter {them.ft_kind:#04x} has no Melee stand-in; P{self.port + 1} stands still")
            return None
        stage = T.stage_transform(st.stage) or UNMEASURED_STAGE
        if stage is UNMEASURED_STAGE:
            self.log(f"P+ stage {st.stage:#04x} is not measured: the AI reads it as Battlefield, unscaled")
        self.brain.start_match(self.port + 1, them.port + 1)
        (char, _), (opp, opp_exact) = T.CHARACTERS[me.ft_kind], T.CHARACTERS[them.ft_kind]
        self.log(f"{slippi_agent.display(melee.Character(char))}: slippi-ai plays P{self.port + 1} vs "
                 f"{slippi_agent.display(melee.Character(opp))}{'' if opp_exact else ' (a stand-in)'} on "
                 f"{melee.Stage(stage[0]).name.replace('_', ' ').title()}")
        return stage

    def play_match(self, until=None):
        """One brain step a game frame, from the match's first frame with both fighters to game set
        (or until(state)). Returns (Stats, last state)."""
        stats, setup, chosen, start, last = Stats(), None, None, None, None
        st = None
        while True:
            if not self.w.poll(2.0):
                if not self.alive():
                    break
                continue
            t0 = time.perf_counter()
            st = self.w.state()
            if not st.in_match or st.game_set or (until and until(st)):
                break
            me = fighter(st, self.port)
            if me is None or len(st.fighters) < 2:
                continue
            kinds = [(f.port, f.ft_kind) for f in st.fighters]
            if not setup and kinds != chosen:  # a refusal holds only until the fighters change: they may be loading
                chosen, start, setup, stats.first = kinds, st.frame, self.choose(st), st
            if not setup or st.frame == last:
                continue  # stands still; or paused: hold the pad
            if last is not None:
                stats.missed += st.frame - last - 1
            last = st.frame
            gs = game_state(st, FIRST_FRAME + st.frame - start, setup[0], setup[2])
            pad = self.brain.step(gs)
            self.h.call("pad_set", **pad_set_args(self.port, pad))
            if self.trace is not None:
                self.trace.write(json.dumps({
                    "frame": gs.frame, "ms": round((time.perf_counter() - t0) * 1e3, 2), "pad": pad_set_args(self.port, pad),
                    "pplus": [f._asdict() for f in st.fighters],
                    "melee": {p: melee_fields(f, setup[2]) for p, f in ((f.port + 1, f) for f in st.fighters)}}) + "\n")
            stats.steps.append((time.perf_counter() - t0) * 1e3)
            stats.actions[melee_fields(me, setup[2])["action"]] += 1
            for f in st.fighters:
                if CLIFF[0] <= f.action <= CLIFF[1]:
                    stats.cliff[(f.action, f.situation)] += 1
                if T.melee_action(f.ft_kind, f.action, f.motion, f.situation) is None:
                    stats.unmapped[(f.port, f.ft_kind, f.action, f.motion)] += 1
            stats.last = st
        if self.alive():
            self.pad()
        return stats, st

    def match(self):
        """play_match; when the AI crashes, Dolphin and the match go on: it comes back with a fresh
        agent from slippi-ai's first frame, or after MAX_RESTARTS stands still until the next match.
        shortcut: a crash in slippi-ai's inference thread hangs its step rather than raising, and a
        hard crash (the process dies) still closes Dolphin; a watchdog would catch both."""
        try:
            self.match_over(*self.play_match())
            self.restarts = 0
        except (pplus_menu.MenuError, pplus_link.HarnessError):
            raise
        except Exception:
            self.log(f"the AI crashed:\n{traceback.format_exc()}")
            if self.alive():
                self.pad()
            self.restarts += 1
            took = self.brain.rebuild(self.port + 1)
            self.log("the AI keeps crashing: it stands still until the next match" if self.restarts > MAX_RESTARTS
                     else f"the AI restarted ({took:.1f} s); it plays on in this match")

    def match_over(self, stats, st):
        last = stats.last
        if last is None:
            return
        me = fighter(last, self.port)
        others = [f for f in last.fighters if f.port != self.port]
        score = ", ".join(f"P{f.port + 1} {max(0, f.stocks)} stocks {f.damage:.0f}%" for f in [me] + others)
        self.log(f"match over: {score}; {stats.line()}")

    def serve(self):
        """Until the game window closes: seat the AI, play each match, leave the results."""
        self.menu.to_css()
        self.autosave_off()
        self.h.call("pad_clear", port=0)  # P1 back to your controller (to_css drove it)
        self.log("AI ready: pick your character on P1 and a stage, then play. To change the AI's character, "
                 "press A on its token, then on another fighter")
        while self.alive():
            try:
                scene = self.menu.scene()
                if scene == pplus_state.SCENE_CSS:
                    if not self.seat():
                        self.menu.frame(120)
                    elif self.p1_presses() == self.css_id:
                        self.carry()
                    self.menu.frame()
                elif scene == pplus_state.SCENE_MATCH:
                    self.match()
                elif scene == RESULTS:
                    self.leave_results()
                else:
                    self.menu.frame()
            except pplus_menu.MenuError:
                pass  # no frames for a while: paused, or the window closed (which ends the loop)


# ---------------------------------------------------------------- the smoke check


def p1_moves_the_token(session, css_id):
    """P1's part, as the player does it: A on the AI's token, then A on another fighter."""
    menu = session.menu

    def p1(goal):  # a frame of P1's pad: toward the character's icon, A once on it
        x, y = pplus_menu.css_icon(session.roster, goal)
        dx, dy = x - menu.css(0, "x"), y - menu.css(0, "y")
        if abs(dx) < 1 and abs(dy) < 1:
            menu.pad(0, buttons=["A"])
        else:
            menu.pad(0, main=(pplus_menu.stick_toward(dx, 3.0, 0.4), pplus_menu.stick_toward(dy, 3.0, 0.4)))
        menu.frame()

    for _ in range(600):
        p1(session.css_id)
        if session.p1_presses() == session.css_id:
            break
    menu.pad(0)
    menu.tap(session.port, "B", frames=1)
    for _ in range(600):
        if not session.carrying():
            break
        p1(css_id)
    menu.pad(0)
    session.pad()


def smoke(session, args, report):
    menu, h = session.menu, session.h
    opponent = AI_CHARACTERS[args.opponent][0]
    stage = STAGES[args.stage]
    menu.to_css()
    report.check("P+'s replay autosave off", session.autosave_off())
    t0 = time.monotonic()
    menu.start_match({0: opponent, session.port: session.css_id}, stage)
    report.check("menus to a match", True, f"character select to GO in {time.monotonic() - t0:.1f} s")
    if hasattr(os, "getloadavg"):  # the steps share the CPU: a busy machine shows in their times
        report.info("load average (1 min) at GO", f"{os.getloadavg()[0]:.1f} on {os.cpu_count()} CPUs")
    menu.pad(0)  # P1 stands still
    deadline = time.monotonic() + args.seconds
    stats, st = session.play_match(until=lambda s: time.monotonic() > deadline)
    session.match_over(stats, st)
    first, last = stats.first, stats.last
    me0, me1 = fighter(first, session.port), fighter(last, session.port)
    p1_0, p1_1 = fighter(first, 0), fighter(last, 0)
    report.check("the AI's fighter", T.playable(me0.ft_kind) and me0.ft_kind == AI_CHARACTERS[args.character][1],
                 f"ftKind {me0.ft_kind:#04x}, total jumps {me0.total_jumps}")
    import pplus_dataset  # the live totals; numpy, which slippi-ai's Python has

    want = [pplus_dataset.TOTAL_JUMPS.get(f.ft_kind, 2) for f in (me0, p1_0)]
    report.check("total jumps read", [me0.total_jumps, p1_0.total_jumps] == want,
                 f"AI {me0.total_jumps}, P1 {p1_0.total_jumps} (expected {want[0]}, {want[1]})")
    report.check("one step a game frame", stats.steps and stats.missed <= len(stats.steps) // 100, stats.line())
    report.check("step under a frame (state to pad_set answered)", percentile(stats.steps, 0.99) < 8,
                 f"p50 {percentile(stats.steps, 0.5):.2f} ms, p99 {percentile(stats.steps, 0.99):.2f} ms")
    distinct = len(stats.actions)
    report.check("the AI acts (Melee actions it was in)", distinct >= 10,
                 f"{distinct} actions; most: " + ", ".join(f"{a} x{n}" for a, n in stats.actions.most_common(8)))
    hurt = (p1_0.stocks - p1_1.stocks, p1_1.damage)
    report.check("the AI hits the idle P1", hurt != (0, 0.0), f"P1 lost {hurt[0]} stocks, at {hurt[1]:.0f}%")
    report.info("the AI took", f"{me0.stocks - me1.stocks} stocks, at {me1.damage:.0f}% "
                f"(self-destructs count: P1 never attacks)")
    unmapped = sum(stats.unmapped.values())
    report.info("frames with an unmapped P+ status", f"{unmapped} (both fighters); "
                + ", ".join(f"P{p + 1} ft {k:#x} status {a:#x} motion {m:#x} x{n}"
                            for (p, k, a, m), n in stats.unmapped.most_common(5)))
    report.info("on the ledge (status, situation): frames", ", ".join(
        f"({a:#x}, {s}): {n}" for (a, s), n in sorted(stats.cliff.items())) or "never")
    if st is None or not st.game_set:
        report.info("restart", f"skipped: no game set within {args.seconds} s")
        return
    menu.wait(lambda: menu.scene() == RESULTS, 900, "the results screen")
    session.leave_results(also=(0,))  # P1's Start, as the player presses it
    menu.wait(lambda: menu.scene() == pplus_state.SCENE_CSS, 600, "the character select")
    menu.frame(30)
    report.check("results, then the character select, the AI still seated", session.seated(),
                 f"css kind {menu.css(session.port, 'kind')}, under {menu.css(session.port, 'under'):#x}")
    plays = args.character
    if args.opponent != plays:  # else both tokens are on one icon, and A picks up P1's own
        plays = next(n for n, (_, ft) in AI_CHARACTERS.items() if session.plays(ft) and n not in (plays, args.opponent))
        p1_moves_the_token(session, AI_CHARACTERS[plays][0])
        report.check("P1 moves the AI's token", session.css_id == AI_CHARACTERS[plays][0] and session.seat(),
                     f"to {plays}: under the token {menu.css(session.port, 'under'):#x}, "
                     f"P1's hand target {menu.css(0, 'target')}")
    pages = h.read_mem(pplus_menu.STAGE_PAGES, 0x28)
    kinds = h.read_mem(pplus_menu.STAGE_SLOT_KINDS, 0x100)
    menu.start(0)
    menu.pick_stage(stage, pages, kinds, 0)
    menu.pad(0)
    menu.wait(lambda: menu.scene() == pplus_state.SCENE_MATCH and not session.w.state().game_set, 1200,
              "the second match")
    start = [None]

    def ten_seconds(s):  # the loading and the countdown count
        start[0] = start[0] or s.frame
        return s.frame - start[0] > 600
    again, last = session.play_match(until=ten_seconds)
    session.match_over(again, last)
    report.check("a second match: the AI steps again", len(again.steps) > 200, again.line())
    now = again.first and fighter(again.first, session.port).ft_kind
    report.check(f"the AI's fighter there is {plays.title()}", now == AI_CHARACTERS[plays][1], f"ftKind {now}")


def stop(*_):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)  # a second TERM (the process group's) mustn't cut the cleanup short
    sys.exit(0)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    pplus_link.add_args(ap)
    ap.add_argument("--model", type=Path, required=True, help="a slippi-ai model file (e.g. medium-v2)")
    ap.add_argument("--character", choices=[*AI_CHARACTERS, "random"], default="random",
                    help="the AI's character (default: one of them at random)")
    ap.add_argument("--port", type=int, default=2, choices=[2, 3, 4], help="the AI's port (default 2)")
    ap.add_argument("--smoke", action="store_true", help="the AI against an idle P1, then a PASS/FAIL report")
    ap.add_argument("--opponent", choices=list(AI_CHARACTERS), default="fox", help="--smoke: P1's character")
    ap.add_argument("--stage", choices=list(STAGES), default="fd", help="--smoke: the stage")
    ap.add_argument("--seconds", type=float, default=240, help="--smoke: the longest the first match runs")
    ap.add_argument("--trace", type=Path, help="write each step (P+ state, what the AI saw, its pad) as JSON lines")
    args = ap.parse_args(argv)
    if pplus_link.WINDOWS:
        pplus_link.fail("P+ play reads Dolphin's MemoryWatcher, which Windows builds of Dolphin lack (PPLUS.md)")
    if args.character == "random":
        args.character = random.choice(sorted(AI_CHARACTERS))
    inst = pplus_link.resolve(args)

    import slippi_agent

    signal.signal(signal.SIGTERM, stop)  # play.py's stop: close Dolphin on the way out
    # Each socket call hands the GIL back and forth with the model's worker thread; at Python's
    # default 5 ms switch interval that wait alone was most of a step (p50 5.7 ms, profiled).
    sys.setswitchinterval(0.0005)
    brain = slippi_agent.SlippiBrain(args.model, async_inference=True, console_delay=CONSOLE_DELAY)
    took = brain.prepare(args.port)
    say(f"model {args.model.name} ready (warm-up {took:.1f} s); the AI plays {args.character.title()} on P{args.port}")
    report = harness.Report("P+: slippi-ai plays") if args.smoke else None
    try:
        with pplus_link.Link(inst, keep=args.keep, audio=not args.smoke) as link:
            trace = open(args.trace, "w", encoding="utf-8") if args.trace else None
            session = Session(brain, link, args.port - 1, AI_CHARACTERS[args.character][0], trace=trace)
            if args.smoke:
                try:
                    smoke(session, args, report)
                except (pplus_menu.MenuError, pplus_link.HarnessError) as e:
                    report.check("ran to the end", False, str(e))
            else:
                session.serve()
    except pplus_link.HarnessError as e:
        if report is None:
            say(f"the game closed ({e})")
    except KeyboardInterrupt:
        pass
    finally:
        brain.stop()
        ok = report.print() if report is not None else True
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
