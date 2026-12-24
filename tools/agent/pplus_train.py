#!/usr/bin/env python3
"""Train slippi-ai on P+ replays (PPLUS.md phase 2): a P+ base, then Gomi's Falco for P+.

gomi_train's recipe and code, on pplus_dataset's rows instead of slippi_db's:

1. Build: each .brep not built before becomes slippi-ai's training data, kept in <gomi>/pplus/train.
2. The P+ base (default): medium-v2 fine-tuned on every side whose fighter slippi-ai can play
   (pplus_tables.playable), both players'; saved as <gomi>/pplus/model.
3. --falco, Gomi's Falco for P+: the replays' owner's Falco games only (the owner is the player in
   the most files, as in gomi_train), from the P+ base; saved as <gomi>/falco-pplus/model, which
   slippi_agent.SlippiBrain loads.

Both hold out one game in five by its hash (the same games), measure the error on those as they go
and keep the best model; pause, pick up and --minutes work as in gomi_train. Runs in slippi-env, on
this machine: the replays never leave it. It runs at the lowest priority (nice 19, where there is
one), so a game played during a long run stays smooth.

    slippi-env/bin/python pplus_train.py                      # the P+ base, from ~/"Brawl Online"
    slippi-env/bin/python pplus_train.py --falco              # then Gomi's Falco for P+

The launcher's "Train on my replays" button, with Project+ chosen, runs both in that order.
"""

import argparse
import os
import signal
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import gomi_train as gt  # noqa: E402  (sets slippi-ai's quiet environment first)
import pplus_dataset  # noqa: E402
import pplus_tables  # noqa: E402

MEDIUM_V2 = HERE / "weights" / "slippi" / "medium-v2"


def base_game(row):
    """This built replay can teach the P+ base: slippi-ai's checks passed, something happened, and
    a side is a fighter slippi-ai plays."""
    if not (row.get("is_training") and row.get("data_ok")):
        return False
    if sum(p["damage_taken"] for p in row["players"]) < gt.MIN_DAMAGE:
        return False
    return any(row["pplus"]["playable"])


def playable_sides(games):
    """{(game, side)} of playable fighters, side 0 for the first player (slippi-ai's swap=False)."""
    return {(r["slp_md5"], side) for r in games for side, ok in enumerate(r["pplus"]["playable"]) if ok}


def character_names():
    """slippi-ai's character filter, also saved as what the model plays: medium-v2's 12, as the P+ base
    still plays them all (those in no replay as medium-v2 did)."""
    import melee

    return ",".join(sorted(melee.Character(c).name.lower() for c in pplus_tables.MEDIUM_V2))


def run(replays, gomi_dir, falco=False, base=None, minutes=None, falco_next=False):
    """Build the replays not built before, then train the P+ base, or with falco Gomi's Falco for P+.
    falco_next: the base is only wanted for her Falco. Returns False when there was nothing to learn from."""
    data = gt.paths(gomi_dir, "pplus")
    data["train"].mkdir(parents=True, exist_ok=True)
    rows = pplus_dataset.build(replays, data["parsed"], data["rows"], log=gt.log)
    for line in pplus_dataset.summary(rows):
        gt.log(line)
    owner = gt.owner_of(rows)
    hers = [r for r in rows.values() if gt.falco_game(r, owner) is None]
    if (falco or falco_next) and not hers:      # said before the hours of training the base, not after
        gt.log("no P+ Falco games of yours in these replays, and her P+ Falco learns from those: play some "
               "as Falco in Brawl Online, then train again")
        return False
    if falco:
        p = gt.paths(gomi_dir, "falco-pplus")
        p.update(parsed=data["parsed"], rows=data["rows"])
        p["train"].mkdir(parents=True, exist_ok=True)
        base = Path(base) if base else data["model"] if data["model"].is_file() else MEDIUM_V2
        gt.log(f"{len(hers)} P+ Falco games of the player in the most replays")
        gt.train(p, rows, owner, base, minutes, games=hers, who="her P+ Falco", what="your P+ Falco games")
        return True
    games = [r for r in rows.values() if base_game(r)]
    if not games:
        gt.log("no P+ games to learn from")
        return False
    sides = playable_sides(games)
    gt.train(data, rows, None, Path(base) if base else MEDIUM_V2, minutes, games=games,
             characters=character_names(), keep=lambda r: (r.meta.slp_md5, int(r.swap)) in sides,
             who="the P+ base", what="the P+ games")
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--replays", default=str(Path.home() / "Brawl Online"),
                    help="a folder of .brep replays, searched recursively (default: ~/Brawl Online)")
    ap.add_argument("--gomi-dir", default=os.environ.get("GOMI_DIR") or str(HERE / "gomi"))
    ap.add_argument("--falco", action="store_true", help="Gomi's Falco for P+, from the P+ base")
    ap.add_argument("--falco-next", action="store_true",
                    help="the P+ base for --falco: stop before training it if there are no Falco games of yours")
    ap.add_argument("--base", help="the slippi-ai network to start from (default: see above)")
    ap.add_argument("--minutes", type=float, help="stop after this long (the best model so far is kept)")
    args = ap.parse_args()
    if hasattr(os, "nice"):     # shortcut: no priority change on Windows; add one if it matters there
        os.nice(19 - os.nice(0))    # the lowest: a game played meanwhile comes first
    signal.signal(signal.SIGTERM, lambda *_: gt.PAUSE.set())
    if not run(args.replays, args.gomi_dir, args.falco, args.base, args.minutes, args.falco_next):
        sys.exit(2)
    os._exit(0)      # slippi-ai's data workers can hold the process open


if __name__ == "__main__":
    main()
