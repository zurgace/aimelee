#!/usr/bin/env python3
"""Boot Project+ offline and print its live state, as dump_state.py does for AI-Melee's game.

    python3 tools/agent/pplus_dump.py            # pick the characters and stage yourself (port 1)
    python3 tools/agent/pplus_dump.py --match    # Fox (P1) vs Falco (P2) on Battlefield first

P1 is your controller as Brawl Online's Dolphin has it; ports 2-4 belong to the harness and stay
idle here. With --match the harness drives P1 and P2 through the menus, then gives P1 back.
Linux and macOS only: the state comes from Dolphin's MemoryWatcher (pplus_state).
Options:

    --every N    print one frame in N (default 30, twice a second)
    --json       one JSON object per printed frame instead of the table
    --frames N   stop after N frames (default: until the game window closes)
    --iso, --dolphin, --keep   as pplus_link.py
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pplus_link  # noqa: E402
import pplus_menu  # noqa: E402

SITUATIONS = {0: "ground", 1: "cliff", 2: "air", 5: "dead"}


def fighter_line(f):
    flags = SITUATIONS.get(f.situation, f"situation {f.situation}") + (" inv" if f.invulnerable else "")
    return (f"  P{f.port + 1} char {f.char_kind:#04x} ft {f.ft_kind:#04x} stk {f.stocks} {f.damage:5.1f}% "
            f"act {f.action:3d} mot {f.motion:#05x} fr {f.motion_frame:5.1f} "
            f"pos ({f.x:8.3f},{f.y:8.3f}) v ({f.speed_x:+.3f},{f.speed_y:+.3f}) face {f.facing:+.0f} "
            f"jumps {f.jumps_used} shield {f.shield:5.2f} [{flags}]")


def state_lines(st):
    head = f"frame {st.frame} {st.scene or '?'}"
    if st.in_match:
        head += (f" stage {st.stage:#04x} match frame {st.match_frame}"
                 + (" GO" if st.started else "") + (" GAME" if st.game_set else ""))
    return [head] + [fighter_line(f) for f in st.fighters]


def state_json(st):
    return dict(st._asdict(), fighters=[f._asdict() for f in st.fighters])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    pplus_link.add_args(ap)
    ap.add_argument("--every", type=int, default=30)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--frames", type=int, default=0)
    ap.add_argument("--match", action="store_true", help="Fox vs Falco on Battlefield through the menus")
    args = ap.parse_args(argv)
    if pplus_link.WINDOWS:
        pplus_link.fail("live state needs Dolphin's MemoryWatcher, which Windows builds of Dolphin lack")
    inst = pplus_link.resolve(args)
    with pplus_link.Link(inst, keep=args.keep) as link:
        if args.match:
            pplus_menu.Menu(link.h, link.watch).start_match({0: pplus_menu.FOX, 1: pplus_menu.FALCO},
                                                            pplus_menu.BATTLEFIELD)
            link.h.call("pad_clear", port=0)  # P1 back to your controller
        n = 0
        while link.proc.poll() is None and (not args.frames or n < args.frames):
            if not link.watch.poll(1.0):
                continue
            n += 1
            if n % max(1, args.every) == 0:
                st = link.watch.state()
                print(json.dumps(state_json(st)) if args.json else "\n".join(state_lines(st)), flush=True)


if __name__ == "__main__":
    main()
