#!/usr/bin/env python3
"""P+ replays as slippi-ai training data: what slippi_db makes of a .slp, made from a .brep.

Each Brawl Online replay (brep_read) becomes, as for gomi_train's .slp files, a parquet file of
slippi-ai's Game (per frame: both players and their controllers, the stage, Randall, Fountain's
platforms, items) named by the file's md5, and a metadata row; slippi-ai's learner takes them
unchanged. PPLUS.md "4. Fine-tune and Gomi's Falco" has the choices and what was checked.

- Fields: read by pplus_state's chains (the live link's decoding) through the replay's FTSP layout,
  so the replay and the live game are read the same way.
- Players: pplus_tables.melee_player, the one P+ -> Melee mapping live play uses too.
- Controllers: the raw pad, inverted through pplus_link.melee_stick / melee_trigger (live play's
  Melee -> P+ calibration), into slippi-ai's units.
- Shield and jumps used: not in the replay's blocks, so derived from the status sequence; intangibility is
  read (the collision hit module's whole-body status).
- Randall: from the frame on Yoshi's Story, as live play's parser computes it.
- Items, Fountain's platforms, Nana: neutral (zeros).

    python3 pplus_dataset.py ~/"Brawl Online"                  # every replay builds? a summary
    slippi-env/bin/python pplus_dataset.py ~/"Brawl Online" --out DIR   # writes DIR/Parsed, DIR/rows.json
"""

import argparse
import hashlib
import json
import math
import struct
import sys
import zlib
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import brep_read  # noqa: E402
import controller  # noqa: E402
import pplus_state  # noqa: E402
import pplus_tables  # noqa: E402
from pplus_link import MELEE_STICK_DEADZONE, PPLUS_STICK_UNIT, PPLUS_TRIGGER_ON, melee_stick  # noqa: E402

RAW = "pplus"           # the rows' "raw" (slippi_db: the archive a replay came from)
MIN_FRAMES = 60 * 60    # slippi_db's: a game shorter than a minute isn't a training replay

# --- Fields: pplus_state's chains, found in the replay's blocks ---------------------------------------

def _chains():
    """{name: [offsets from the ftEntry]} for one fighter, from pplus_state's Locations lines (entry 0,
    instance 0: the replay keeps the active instance, as pplus_state.decode picks it)."""
    out = {}
    for name, line in pplus_state.locations(1).items():
        if name.startswith("p0.") and not name.startswith("p0.1."):
            steps = [int(s, 16) for s in line.split()]
            assert steps[0] == pplus_state.ENTRIES
            out[name.split(".")[-1]] = steps[1:]
    return out


def fields(layout):
    """{pplus_state field: (offset in a frame's FTRM bytes, numpy dtype)} for the fields the replay's
    blocks hold. A Locations chain reads a pointer at every step and the value at the last; an FTSP
    block's chain reads at every step but its last, which only adds."""
    blocks = []
    for b in layout["blocks"]:
        chain = list(b["chain"]) if b["base"] == "entry" else [0x34] + list(b["chain"])  # Fighter* at +0x34
        blocks.append((chain[:-1], chain[-1], b))
    out = {}
    for name, chain in _chains().items():
        for prefix, start, b in blocks:
            if chain[:-1] == prefix and start <= chain[-1] and chain[-1] - start + 4 <= b["size"]:
                kind = ">f4" if name in pplus_state.FLOATS else ">i4" if name in pplus_state.SIGNED else ">u4"
                out[name] = (b["offset"] + chain[-1] - start, kind)
    return out


NEEDED = ("ft_kind", "x", "y", "facing", "damage", "action", "motion", "motion_frame", "situation", "hit_status")


def track(rep, port, where):
    """A port's NEEDED fields, one numpy array each, every frame."""
    blob = np.frombuffer(rep.fighters[port], np.uint8).reshape(rep.fighter_frames, rep.block_size)
    return {k: blob[:, where[k][0]:where[k][0] + 4].copy().view(where[k][1]).ravel() for k in NEEDED}


# --- What the blocks lack: shield and jumps used ------------------------------------------------------

GUARD = {0x1A, 0x1B}                        # Guard_On, Guard: the shield is up and drains
GUARD_DAMAGE = 0x1D                         # shield stun: held, but for each hit's cost
SHIELD_BREAK = set(range(0x56, 0x5C))       # Shield_Break_Fly .. FuraFura_End
REBIRTH = 0xBE                              # the shield is full again from here (live)
JUMP_AERIAL, FLY = 0x0C, 0x0D               # FLY: Meta Knight's and Pit's further jumps (seen in the replays)
FALL_SPECIAL = 0x10
# Specials that spend every jump, by ftKind: live, on the status's first frame, from the ground too
# (Brawl's numbering: 0x112-0x115 are each fighter's SpecialN, S, Hi, Lw; 0x117 and 0x118 the up-B's
# travel and fall). The AI's 11 fighters were traced; their other specials keep Melee's rule (all
# spent once in Fall_Special). shortcut: other fighters keep it too; trace one before adding it.
SPEND = {0x06: {0x113, 0x114, 0x117, 0x118}, 0x13: {0x113, 0x114, 0x117, 0x118},  # Fox, Falco: side-B, up-B
         0x07: {0x114, 0x117},              # Pikachu: Quick Attack (its 0x118 can be the ground ending)
         0x11: {0x114}, 0x0E: {0x114}}          # Marth: Dolphin Slash (his side-B spends none); Sheik: Vanish
# The shield, live (PPLUS.md "6."): it drains while guarding and on the frame after (P+ updates it a
# frame late), holds through shield stun but for each hit's cost, regenerates otherwise but not on
# a frozen frame (hitlag: status and motion frame unchanged), reads 30 from a break's first frame to
# its end, keeps regenerating while dead and is full again at Rebirth.
SHIELD_DRAIN = 0.28         # a frame while guarding, measured live (308 frames of a traced match)
SHIELD_REGEN = 0.07         # a frame otherwise: Melee's, and P+'s live (1,294 frames of a traced match)
SHIELD_BROKEN = 30.0
# A hit's cost follows its damage, which the replay lacks, but the stun it causes is there: cost =
# 0.878 * n - 3.45, n the hit's Guard_Damage frames (to the next hit or the stun's end). Fit to 17 hits
# by Fox, Marth and Falco traced live: off by 0.33 on average, 0.65 at most (a flat mean: 2.62).
SHIELD_HIT = (0.878, -3.449)
ALL_JUMPS = 99              # jumps used once helpless: none left, whatever the fighter's total
FIRST_FRAME = -123  # a replay's frame 0 as live play numbers it (pplus_agent.FIRST_FRAME)
# Total jumps per ftKind, the ground one included, read live (pplus_state's total_jumps) for every
# fighter on P+ v3.2.1's character select: Kirby, Jigglypuff, Meta Knight, Pit, King Dedede,
# Charizard; 2 for the rest.
TOTAL_JUMPS = {0x05: 6, 0x25: 6, 0x16: 4, 0x17: 4, 0x20: 4, 0x1D: 3}


def shield_hits(status, motion_frame):
    """{frame index: the shield's cost} for each hit on the shield (Guard_Damage starting or restarting)."""
    s, f = status.tolist(), motion_frame.tolist()
    starts = [i for i in range(len(s)) if s[i] == GUARD_DAMAGE and (i == 0 or s[i - 1] != s[i] or f[i] < f[i - 1])]
    out = {}
    for a, b in zip(starts, starts[1:] + [len(s)]):
        n = next((i for i in range(a + 1, b) if s[i] != GUARD_DAMAGE), b) - a
        out[a] = max(0.0, SHIELD_HIT[0] * n + SHIELD_HIT[1])
    return out


def derive(status, situation, motion_frame, ft_kind=None):
    """(shield, jumps used) per frame from the status sequence, by the rules traced live (PPLUS.md
    "6."): see SHIELD_* above; jumps used are 0 on landing, on the ledge or dead, 1 on leaving the
    ground (a jump or not), one more per aerial jump, all once helpless or from the first frame of a
    special in SPEND (by `ft_kind`'s per-frame fighter)."""
    shield, used = [], []
    hp, jumps = pplus_tables.PPLUS_SHIELD_MAX, 0
    prev_s, prev_sit, prev_f = None, pplus_tables.GROUND, 0.0
    hits = shield_hits(status, motion_frame)
    kinds = ft_kind.tolist() if ft_kind is not None else [None] * len(status)
    for i, (s, sit, f, k) in enumerate(zip(status.tolist(), situation.tolist(), motion_frame.tolist(), kinds)):
        if s == REBIRTH:
            hp = pplus_tables.PPLUS_SHIELD_MAX
        elif s in SHIELD_BREAK:
            hp = SHIELD_BROKEN
        else:
            if s in GUARD or prev_s in GUARD:
                hp -= SHIELD_DRAIN
            elif s != GUARD_DAMAGE and (s != prev_s or f != prev_f):
                hp += SHIELD_REGEN
            hp -= hits.get(i, 0.0)
            hp = max(0.0, min(pplus_tables.PPLUS_SHIELD_MAX, hp))
        if sit == pplus_tables.GROUND:
            if prev_sit != pplus_tables.GROUND:
                jumps = 0                   # on landing: P+ doesn't reset them every ground frame
        elif sit != pplus_tables.AIR:
            jumps = 0                       # the ledge, or dead: P+ reads 0 there (live)
        elif s == FALL_SPECIAL:
            jumps = ALL_JUMPS
        else:
            if prev_sit != pplus_tables.AIR:
                jumps = 1                   # off the ground, the ledge or a respawn, whatever was spent
            if s in (JUMP_AERIAL, FLY) and (s != prev_s or f < prev_f):
                jumps += 1
        if s != prev_s and s in SPEND.get(k, ()):
            jumps = ALL_JUMPS
        shield.append(hp)
        used.append(jumps)
        prev_s, prev_sit, prev_f = s, sit, f
    return shield, used


# --- Controllers: P+'s raw pad in slippi-ai's units ---------------------------------------------------

PPLUS_STICK_RADIUS = 99     # P+ clamps the stick's offset vector to this length (session 1, live)
MELEE_TRIGGER_MAX = 140     # melee_trigger's range: Melee's analog trigger, 0..140


def melee_axis(offset):
    """A P+ stick offset (raw - 128) as the Melee axis (-80..80) melee_stick turns back into it."""
    first = melee_stick(MELEE_STICK_DEADZONE) - 128         # P+'s first offset that moves the stick
    if abs(offset) < first:
        return 0
    return max(-80, min(80, round(offset * PPLUS_STICK_UNIT * 80)))


def _stick_table():
    """Melee (x, y), Melee's circle applied (controller.melee), for every signed P+ offset pair."""
    table = np.zeros((256, 256, 2), np.int16)
    for ox in range(-128, 128):
        for oy in range(-128, 128):
            r = math.hypot(ox, oy)
            x, y = (ox * PPLUS_STICK_RADIUS / r, oy * PPLUS_STICK_RADIUS / r) if r > PPLUS_STICK_RADIUS else (ox, oy)
            table[ox + 128, oy + 128] = controller.melee(melee_axis(x), melee_axis(y))
    return table


_STICKS = None


def controllers(pads):
    """A port's raw pad slots (n x 0x40 bytes) as slippi-ai's controller: sticks 0..1 (0.5 centred,
    libmelee's units: Melee's value / 2 + 0.5), the shoulder 0..1, the buttons it reads."""
    global _STICKS
    if _STICKS is None:
        _STICKS = _stick_table()
    slots = np.frombuffer(pads, np.uint8).reshape(-1, brep_read.PAD_SIZE)
    buttons = slots[:, 0:4].copy().view(">u4").ravel()
    sticks = slots[:, 0x30:0x34].view(np.int8).astype(np.int32) + 128

    def stick(i):
        m = _STICKS[sticks[:, i], sticks[:, i + 1]].astype(np.float32)
        return m[:, 0] / 160 + 0.5, m[:, 1] / 160 + 0.5

    trig = slots[:, 0x34:0x36].astype(np.int32)
    trig = np.where(trig < PPLUS_TRIGGER_ON, 0, np.minimum(trig, MELEE_TRIGGER_MAX))  # melee_trigger, inverted
    return {"main": stick(0), "c": stick(2),
            "shoulder": (trig.max(axis=1) / MELEE_TRIGGER_MAX).astype(np.float32),
            "buttons": {name: (buttons & brep_read.BUTTONS[key]) != 0 for name, key in
                        (("A", "A"), ("B", "B"), ("X", "X"), ("Y", "Y"), ("Z", "Z"), ("L", "L"), ("R", "R"),
                         ("D_UP", "D_UP"))}}


# --- A replay -----------------------------------------------------------------------------------------

DTYPES = {"percent": np.uint16, "facing": bool, "x": np.float32, "y": np.float32, "action": np.uint16,
          "invulnerable": bool, "character": np.uint8, "jumps_left": np.uint8, "shield_strength": np.float32,
          "on_ground": bool}


class NotTraining(ValueError):
    """A replay slippi-ai can't learn from (the reason is the message)."""


def player(rep, port, where, transform):
    """A port's slippi-ai Player fields, every frame (numpy, slippi-ai's dtypes), and its controller."""
    t = track(rep, port, where)
    kinds = set(t["ft_kind"].tolist())
    if not kinds <= set(pplus_tables.CHARACTERS):
        raise NotTraining(f"fighter {sorted(kinds - set(pplus_tables.CHARACTERS))} not in the tables")
    shield, used = derive(t["action"], t["situation"], t["motion_frame"], t["ft_kind"])
    intangible = (t["hit_status"] != 0).tolist()
    rows = [pplus_tables.melee_player(k, s, m, sit, x, y, f, d, sh, inv, ju, TOTAL_JUMPS.get(k, 2), transform)
            for k, s, m, sit, x, y, f, d, sh, inv, ju in zip(
                t["ft_kind"].tolist(), t["action"].tolist(), t["motion"].tolist(), t["situation"].tolist(),
                t["x"].tolist(), t["y"].tolist(), t["facing"].tolist(), t["damage"].tolist(), shield, intangible,
                used)]
    out = {k: np.array([r[k] for r in rows]).astype(dtype) for k, dtype in DTYPES.items()}
    out["controller"] = controllers(rep.pads[port])
    out["ft_kind"] = Counter(t["ft_kind"].tolist()).most_common(1)[0][0]
    return out


def game(rep):
    """(stage, {port: player}) for a replay slippi-ai can learn from, else NotTraining."""
    if len(rep.fighters) != 2 or len(rep.info.get("players", [])) != 2:
        raise NotTraining("not 1v1")
    bad = brep_read.check(rep)
    if bad:
        raise NotTraining("; ".join(bad))
    if rep.frames < MIN_FRAMES:
        raise NotTraining("game length too short")
    stage = pplus_tables.stage_transform(rep.info.get("stageId"))
    if stage is None:
        raise NotTraining("stage not measured")
    where = fields(rep.layout)
    missing = [k for k in NEEDED if k not in where]
    if missing:
        raise NotTraining(f"the replay's blocks lack {missing}")
    players = {port: player(rep, port, where, stage[2]) for port in sorted(rep.fighters)}
    return np.full(rep.frames, stage[0], np.uint8), players


def meta(rep, md5, size, players):
    """The metadata row slippi_db writes for a .slp (what slippi-ai's dataset and gomi_train read)."""
    by_port = {pl["port"]: pl for pl in rep.info["players"]}
    end = {pl["port"]: pl for pl in (rep.end or {}).get("players", [])}
    ports = sorted(players)
    out = []
    for port in ports:
        p, info = players[port], by_port.get(port, {})
        percent = p["percent"].astype(np.float64)
        out.append(dict(port=port, character=int(np.bincount(p["character"]).argmax()), type=0, name_tag="",
                        netplay=dict(code=info.get("connectCode") or "", name=info.get("displayName") or ""),
                        damage_taken=float(np.maximum(percent[1:] - percent[:-1], 0).sum())))
    winner = next((i for i, port in enumerate(ports) if end.get(port, {}).get("isWinner")), None)
    stage = pplus_tables.stage_transform(rep.info["stageId"])[0]
    return dict(name=md5, raw=RAW, slp_md5=md5, slp_size=size, lastFrame=rep.frames - 1, num_players=2,
                players=out, stage=stage, timer=rep.info.get("rules", {}).get("timeMinutes", 8) * 60,
                is_teams=False, winner=winner, valid=True, is_training=True, not_training_reason="",
                pplus=dict(stage=rep.info["stageId"],
                           playable=[pplus_tables.playable(players[port]["ft_kind"]) for port in ports]))


def to_arrow(stage, p0, p1):
    """slippi-ai's Game for the parquet file (needs slippi-ai's environment)."""
    from slippi_ai import types, utils

    n = len(stage)

    def zeros(t):
        return np.zeros(n, dtype=t)

    def one(p):
        c = p["controller"]
        return types.Player(**{k: p[k] for k in DTYPES}, controller=types.Controller(
            main_stick=types.Stick(*c["main"]), c_stick=types.Stick(*c["c"]), shoulder=c["shoulder"],
            buttons=types.Buttons(**c["buttons"])), nana=utils.map_nt(zeros, types.reify_tuple_type(types.Nana)))

    # As live play gives them: Randall from the frame on Yoshi's Story (slippi_db.parse_libmelee's
    # rule, which live play goes through; frames numbered from Melee's -123 as pplus_agent does),
    # Fountain's platforms at 0, no items.
    rx, ry = zeros(np.float32), zeros(np.float32)
    if n and stage[0] == pplus_tables.YOSHIS_STORY:
        import melee

        hlr = np.array([melee.randall_position(f) for f in range(FIRST_FRAME, FIRST_FRAME + n)], np.float32)
        rx, ry = (hlr[:, 1] + hlr[:, 2]) / 2, hlr[:, 0]
    g = types.Game(p0=one(p0), p1=one(p1), stage=stage, randall=types.Randall(x=rx, y=ry),
                   fod_platforms=types.FoDPlatforms(left=zeros(np.float32), right=zeros(np.float32)),
                   items=utils.map_nt(zeros, types.reify_tuple_type(types.Items)))
    arr = types.array_from_nt(g)
    if arr.type != types.GAME_TYPE:
        raise TypeError("the P+ game doesn't match slippi-ai's Game type")
    return arr


def parse(data, parsed_dir=None):
    """A replay's row; with parsed_dir, its parquet file is written there too (slippi-ai's environment)."""
    md5 = hashlib.md5(data).hexdigest()
    row = dict(name=md5, raw=RAW, slp_md5=md5, slp_size=len(data))
    try:
        rep = brep_read.parse(data)
    except (brep_read.BrepError, ValueError, KeyError, IndexError, struct.error, zlib.error) as e:
        return dict(row, valid=False, reason=f"{type(e).__name__}: {e}")
    try:
        stage, players = game(rep)
    except NotTraining as e:
        return dict(row, valid=True, is_training=False, not_training_reason=str(e))
    row = meta(rep, md5, len(data), players)
    if parsed_dir is not None:
        from slippi_db import parsing_utils, preprocessing

        arr = to_arrow(stage, *(players[port] for port in sorted(players)))
        error = preprocessing.check_game_data(arr)
        data_out = parsing_utils.convert_game(arr)
        Path(parsed_dir).mkdir(parents=True, exist_ok=True)
        tmp = Path(parsed_dir) / f"{md5}.tmp"
        tmp.write_bytes(data_out)
        tmp.replace(Path(parsed_dir) / md5)
        row.update(data_ok=error is None, data_error=error, pq_size=len(data_out), compression="none")
    return row


def build(source, parsed_dir, rows_path, log=print):
    """Rows for every .brep under source (a folder, searched recursively, or files), by md5; replays
    built before are kept as they were. Writes the parquet files and the rows. Returns the rows."""
    try:
        rows = json.loads(Path(rows_path).read_text())
    except (OSError, ValueError):
        rows = {}
    new = 0
    for path in brep_read.replay_files([Path(source).expanduser()]):
        data = path.read_bytes()
        if len(data) > brep_read.MAX_FILE:
            continue
        md5 = hashlib.md5(data).hexdigest()
        if md5 in rows and (not rows[md5].get("is_training") or (Path(parsed_dir) / md5).is_file()):
            continue
        rows[md5] = parse(data, parsed_dir)
        new += 1
        if new % 10 == 0:
            log(f"built {new} new P+ replays")
            Path(rows_path).write_text(json.dumps(rows))
    if new:
        Path(rows_path).parent.mkdir(parents=True, exist_ok=True)
        Path(rows_path).write_text(json.dumps(rows))
        log(f"built {new} new P+ replay{'s' if new != 1 else ''}")
    return rows


def summary(rows):
    """Aggregate lines (no names or codes: they're the players')."""
    good = [r for r in rows.values() if r.get("is_training") and r.get("data_ok", True)]
    reasons = Counter(r.get("not_training_reason") or r.get("data_error") or r.get("reason")
                      for r in rows.values() if r not in good)
    sides = Counter(p["character"] for r in good for p in r["players"])
    playable = sum(sum(r["pplus"]["playable"]) for r in good)
    return [f"{len(good)} of {len(rows)} replays build into training data "
            f"({sum(r['lastFrame'] + 1 for r in good)} frames); {playable} playable sides",
            "Melee characters (sides): " + ", ".join(f"{c}: {n}" for c, n in sides.most_common())] + \
           [f"left out ({n}): {why}" for why, n in reasons.most_common()]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="a folder of .brep replays (searched recursively)")
    ap.add_argument("--out", help="write DIR/Parsed and DIR/rows.json (slippi-ai's environment)")
    args = ap.parse_args(argv)
    if args.out:
        rows = build(args.source, Path(args.out) / "Parsed", Path(args.out) / "rows.json")
    else:
        rows = {}
        for path in brep_read.replay_files([Path(args.source).expanduser()]):
            row = parse(path.read_bytes())
            rows[row["slp_md5"]] = row
    print("\n".join(summary(rows)))
    return 0 if rows else 1


if __name__ == "__main__":
    sys.exit(main())
