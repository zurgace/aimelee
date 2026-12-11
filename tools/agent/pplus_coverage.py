"""How much of P+ the translation tables cover, over a folder of Brawl Online replays.

Per fighter: the share of frames whose status maps to a Melee action (pplus_tables.melee_action),
and the unmapped (status, motion) pairs by frequency. Aggregates only: no player names, codes or
file names, so the output can go into PPLUS.md.

    python3 pplus_coverage.py ~/"Brawl Online"
"""

import collections
import sys

import brep_read
import pplus_tables

FIGHTERS = {
    0x00: "Mario", 0x01: "Donkey Kong", 0x02: "Link", 0x03: "Samus", 0x04: "Yoshi", 0x05: "Kirby",
    0x06: "Fox", 0x07: "Pikachu", 0x08: "Luigi", 0x09: "Captain Falcon", 0x0A: "Ness",
    0x0B: "Bowser", 0x0C: "Peach", 0x0D: "Zelda", 0x0E: "Sheik", 0x0F: "Popo", 0x10: "Nana",
    0x11: "Marth", 0x12: "Mr. Game & Watch", 0x13: "Falco", 0x14: "Ganondorf", 0x15: "Wario",
    0x16: "Meta Knight", 0x17: "Pit", 0x18: "Zero Suit Samus", 0x19: "Olimar", 0x1A: "Lucas",
    0x1B: "Diddy Kong", 0x1D: "Charizard", 0x1E: "Squirtle", 0x1F: "Ivysaur", 0x20: "King Dedede",
    0x21: "Lucario", 0x22: "Ike", 0x23: "R.O.B.", 0x25: "Jigglypuff", 0x26: "Mewtwo", 0x27: "Roy",
    0x29: "Toon Link", 0x2C: "Wolf", 0x2D: "Knuckles", 0x2E: "Snake", 0x2F: "Sonic",
    0x30: "Giga Bowser", 0x31: "Wario-Man",
}


def coverage(replays):
    """{ft_kind: [frames, mapped, Counter((status, motion) unmapped)]} over parsed replays."""
    out = collections.defaultdict(lambda: [0, 0, collections.Counter()])
    for rep in replays:
        for port in rep.fighters:
            for i in range(rep.frames):
                f = rep.fighter(port, i)
                row = out[f["ft_kind"]]
                row[0] += 1
                if pplus_tables.melee_action(f["ft_kind"], f["status"], f["motion"], f["situation"]) is None:
                    row[2][(f["status"], f["motion"])] += 1
                else:
                    row[1] += 1
    return out


def report(cov, top=8):
    lines = ["| Fighter | Frames | Mapped | Unmapped (status/motion: frames) |", "|---|---|---|---|"]
    for kind, (frames, mapped, missing) in sorted(cov.items(), key=lambda kv: -kv[1][0]):
        miss = ", ".join(f"0x{s:X}/0x{m & 0xFFFF:X}: {n}" for (s, m), n in missing.most_common(top))
        lines.append(f"| {FIGHTERS.get(kind, hex(kind))} | {frames} | {100 * mapped / frames:.2f}% | {miss} |")
    return "\n".join(lines)


def main(argv):
    if not argv:
        print(__doc__.strip().splitlines()[-1])
        return 2

    def replays():
        for path in brep_read.replay_files(argv):
            yield brep_read.read(path)

    print(report(coverage(replays())))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
