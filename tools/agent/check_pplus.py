#!/usr/bin/env python3
"""P+ live link check, on your machine with Brawl Online installed (PPLUS.md, "1. Live link").

Boots Project+ offline in Brawl Online's Dolphin, drives the menus to Fox (P1) vs Falco (P2) on
Battlefield, gives P1 back to your controller and plays P2 from a script, reading the state every
frame (closed loop: each step waits for what the game shows). Then it checks:

  - the menus: the character select by itself, both tokens placed, the stage, GO;
  - the match: Battlefield, Fox and Falco on ports 1 and 2, 4 stocks, 0%;
  - P2: down through its platform; a dash or run moving x; jump squat then a jump (in the air,
    one jump used, y rising), a double jump (two used), the landing; a wavedash
    (Landing_Fall_Special); a shield that drains; a spot dodge, intangible; a jab;
  - P1 left alone by the script (unless you play it);
  - every frame read (none skipped), the input latency in frames and the per-frame round trip
    (state decoded + pad_set answered) as p50/p99.

    python3 tools/agent/check_pplus.py [--iso brawl.iso] [--dolphin ...] [--keep]
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import harness  # noqa: E402
import pplus_link  # noqa: E402
import pplus_menu  # noqa: E402
import pplus_state  # noqa: E402

FT_FOX, FT_FALCO = 0x06, 0x13  # ftKind
# Action (status) ids seen live on P+ v3.2.1.
WAIT, DASH, RUN, JUMP_SQUAT, JUMP, JUMP_AERIAL = 0, 3, 4, 10, 11, 12
GUARD_ON, GUARD, SPOT_DODGE, JAB, LANDING_FALL_SPECIAL = 26, 27, 30, 36, 25
P2 = 1


def fighter(s, port):
    return next((f for f in s.fighters if f.port == port), None)


def percentile(values, q):
    v = sorted(values)
    return v[min(len(v) - 1, int(q * len(v)))] if v else float("nan")


class Driver:
    """P2's pad, set once a frame right after that frame's state arrives."""

    def __init__(self, h, watch):
        self.h, self.w = h, watch
        self.times, self.skipped, self.s = [], 0, None

    def hold(self, frames, until=None, **pad):
        """Send `pad` each frame for up to `frames` frames, stopping (before sending) on the first
        state where until(state) holds. Returns the states seen, the stopping one last."""
        seen = []
        for _ in range(frames):
            n = self.w.poll(2.0)
            if not n:
                raise RuntimeError("no frames from Dolphin's MemoryWatcher")
            self.skipped += n - 1
            t0 = time.perf_counter()
            self.s = self.w.state()
            seen.append(self.s)
            if until and until(self.s):
                break
            self.h.call("pad_set", **pplus_link.pad_args(P2, **pad))
            self.times.append(time.perf_counter() - t0)
        return seen


def latency(seen, ok):
    """Frames from the first press (sent after seen[0]) to the first state where ok() holds."""
    hit = next((s for s in seen if ok(fighter(s, P2))), None)
    return None if hit is None else hit.frame - seen[0].frame


def play_p2(d, report):
    me = lambda s: fighter(s, P2)  # noqa: E731
    acts = lambda seen: [me(s).action for s in seen]  # noqa: E731
    stick = pplus_link.melee_stick
    lat = {}

    d.hold(3, main=(128, stick(-80)))
    seen = d.hold(180, until=lambda s: me(s).on_ground and me(s).y < 5)
    report.check("P2 drops through its platform onto the stage", me(seen[-1]).y < 5,
                 f"y {me(seen[0]).y:.2f} -> {me(seen[-1]).y:.2f}")
    d.hold(20)

    x0 = me(d.s).x
    way = 1 if x0 < 0 else -1
    seen = d.hold(20, main=(stick(80 * way), 128))
    lat["dash"] = latency(seen, lambda f: f.action == DASH)
    dx = me(seen[-1]).x - x0
    report.check("P2 dashes toward the middle", {DASH, RUN} & set(acts(seen)) and dx * way > 10,
                 f"actions {sorted(set(acts(seen)))}, x {x0:.1f} -> {me(seen[-1]).x:.1f}")
    d.hold(90, until=lambda s: me(s).action == WAIT)

    seen = d.hold(4, buttons=["X"])
    lat["jump"] = latency(seen, lambda f: f.action == JUMP_SQUAT)
    seen += d.hold(40, until=lambda s: me(s).action == JUMP and me(s).speed_y <= 0)
    a = acts(seen)
    up = [me(s) for s in seen if me(s).action == JUMP]
    report.check("P2 jumps: jump squat, then in the air with one jump used and y rising",
                 JUMP_SQUAT in a and JUMP in a and a.index(JUMP_SQUAT) < a.index(JUMP) and up
                 and up[0].situation == pplus_state.SITUATION_AIR and up[0].jumps_used == 1
                 and up[0].speed_y > 0, f"actions {sorted(set(a))}")
    seen = d.hold(3, buttons=["X"]) + d.hold(10)
    report.check("P2 double-jumps: two jumps used", JUMP_AERIAL in acts(seen)
                 and max(me(s).jumps_used for s in seen) == 2, f"actions {sorted(set(acts(seen)))}")
    seen = d.hold(200, until=lambda s: me(s).on_ground)
    report.check("P2 lands with its jumps back", me(seen[-1]).on_ground and me(seen[-1]).jumps_used == 0,
                 f"y {me(seen[-1]).y:.2f}")
    d.hold(90, until=lambda s: me(s).action == WAIT)

    way = 1 if me(d.s).x < 0 else -1
    x0 = me(d.s).x
    d.hold(5, until=lambda s: me(s).action == JUMP_SQUAT, buttons=["X"])
    d.hold(20, until=lambda s: me(s).action != JUMP_SQUAT)
    seen = d.hold(4, buttons=["R"], main=(stick(56 * way), stick(-56)))
    seen += d.hold(60, until=lambda s: me(s).on_ground and me(s).action != LANDING_FALL_SPECIAL)
    report.check("P2 wavedashes (Landing_Fall_Special, sliding)", LANDING_FALL_SPECIAL in acts(seen)
                 and (me(seen[-1]).x - x0) * way > 3, f"actions {sorted(set(acts(seen)))}, "
                 f"x {x0:.1f} -> {me(seen[-1]).x:.1f}")
    d.hold(90, until=lambda s: me(s).action == WAIT)

    seen = d.hold(30, buttons=["R"])
    lat["shield"] = latency(seen, lambda f: f.action == GUARD_ON)
    report.check("P2 shields and the shield drains", {GUARD_ON, GUARD} <= set(acts(seen))
                 and me(seen[-1]).shield < pplus_state.SHIELD_MAX - 5, f"shield {me(seen[-1]).shield:.1f}")
    seen = d.hold(3, buttons=["R"], main=(128, stick(-80))) + d.hold(30)
    report.check("P2 spot-dodges, intangible", SPOT_DODGE in acts(seen)
                 and any(me(s).invulnerable for s in seen if me(s).action == SPOT_DODGE),
                 f"hit status {sorted({me(s).hit_status for s in seen})}")
    d.hold(90, until=lambda s: me(s).action == WAIT)

    seen = d.hold(2, buttons=["A"]) + d.hold(20)
    lat["jab"] = latency(seen, lambda f: f.action == JAB)
    report.check("P2 jabs", JAB in acts(seen), f"actions {sorted(set(acts(seen)))}")
    d.hold(60, until=lambda s: me(s).action == WAIT)
    return lat


def run(args):
    report = harness.Report("P+ live link")
    inst = pplus_link.resolve(args)
    report.info("install", f"P+ {inst.pplus_version or '?'}, Dolphin {inst.dolphin}")
    with pplus_link.Link(inst, keep=args.keep) as link:
        st = link.h.status()
        report.check("harness protocol 1", True, f"state {st.get('state')}, game {st.get('game_id') or '-'}")
        menu = pplus_menu.Menu(link.h, link.watch)
        t0 = time.monotonic()
        try:
            menu.start_match({0: pplus_menu.FOX, 1: pplus_menu.FALCO}, pplus_menu.BATTLEFIELD)
        except (pplus_menu.MenuError, pplus_link.HarnessError) as e:
            report.check("menus to a match", False, str(e))
            return report.print()
        report.check("menus to a match", True, f"character select to GO in {time.monotonic() - t0:.1f} s")
        link.h.call("pad_clear", port=0)  # P1 back to your controller
        s = link.watch.state()
        p1, p2 = fighter(s, 0), fighter(s, 1)
        report.check("Battlefield, Fox (P1) vs Falco (P2), 4 stocks, 0%",
                     s.stage == pplus_menu.BATTLEFIELD and p1 and p2 and p1.ft_kind == FT_FOX
                     and p2.ft_kind == FT_FALCO and p1.stocks == p2.stocks == 4 and p1.damage == p2.damage == 0,
                     f"stage {s.stage:#x}, fighters {[(f.port, f.ft_kind, f.stocks, f.damage) for f in s.fighters]}")
        report.info("spawns", ", ".join(f"P{f.port + 1} ({f.x:.2f}, {f.y:.2f})" for f in s.fighters))

        d = Driver(link.h, link.watch)
        d.hold(30)
        p1_before = fighter(d.s, 0)
        lat = play_p2(d, report)
        link.h.call("pad_clear", port=P2)
        p1_after = fighter(d.s, 0)
        if abs(p1_after.x - p1_before.x) < 0.5 and abs(p1_after.y - p1_before.y) < 0.5:
            report.check("P1 left alone while P2 played", True, f"P1 at ({p1_after.x:.2f}, {p1_after.y:.2f})")
        else:
            report.info("P1 moved while P2 played", "fine if you were playing P1")
        report.check("every frame read", d.skipped == 0, f"{len(d.times)} frames, {d.skipped} skipped")
        shown = {k: v for k, v in lat.items() if v is not None}
        report.check("input latency", shown and max(shown.values()) <= 3,
                     ", ".join(f"{k} {v} frames" for k, v in shown.items()))
        ms = [t * 1000 for t in d.times]
        report.check("per-frame round trip (decode + pad_set)", percentile(ms, 0.99) < 8,
                     f"p50 {percentile(ms, 0.5):.3f} ms, p99 {percentile(ms, 0.99):.3f} ms, max {max(ms):.3f} ms")
    return report.print()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    pplus_link.add_args(ap)
    args = ap.parse_args(argv)
    if pplus_link.WINDOWS:
        pplus_link.fail("this check reads Dolphin's MemoryWatcher, which Windows builds of Dolphin lack")
    sys.exit(0 if run(args) else 1)


if __name__ == "__main__":
    main()
