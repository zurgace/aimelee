"""pplus_dataset.py on synthetic .brep files built here (never a real replay)."""

import importlib.util
import json
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import numpy as np
except ImportError:
    raise unittest.SkipTest("needs numpy") from None

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import brep_read  # noqa: E402
import pplus_dataset as D  # noqa: E402
import pplus_tables as T  # noqa: E402
from pplus_link import melee_stick, melee_trigger  # noqa: E402
from test_brep_read import chunk, jchunk, xor_chain  # noqa: E402

# The real FTSP's shape (bases and chains), fewer blocks.
BLOCKS = [("entry", "entry", [0], 128), ("owner", "entry", [40, 0, 0], 256), ("fighter", "fighter", [0], 384),
          ("motion", "fighter", [96, 216, 8, 0], 368), ("posture", "fighter", [96, 216, 12, 0], 120),
          ("situation", "fighter", [96, 216, 20, 0], 60), ("collisionHit", "fighter", [96, 216, 32, 0], 128),
          ("status", "fighter", [96, 216, 112, 0], 164)]
LAYOUT, _off = {"blocks": [], "v": 1}, 0
for _name, _base, _chain, _size in BLOCKS:
    LAYOUT["blocks"].append({"name": _name, "base": _base, "chain": _chain, "offset": _off, "size": _size})
    _off += _size
LAYOUT["bytes"] = BLOCK = _off
AT = {b["name"]: b["offset"] for b in LAYOUT["blocks"]}
FT = (0x13, 0x2C)       # Falco (playable), Wolf (Fox's stand-in, not playable)


def fighter(i, port, ft=FT):
    b = bytearray(BLOCK)
    struct.pack_into(">I", b, AT["fighter"] + 0x110, ft[port - 1])
    struct.pack_into(">f", b, AT["owner"] + 0x24, 0.5 * i * port)
    struct.pack_into(">ff", b, AT["posture"] + 0x0C, 10.0 * port, 0.0)
    struct.pack_into(">f", b, AT["posture"] + 0x40, 1.0 if port == 1 else -1.0)
    struct.pack_into(">i", b, AT["status"] + 0x34, 0x1B if port == 2 and i < 10 else 0)  # P2 guards first
    struct.pack_into(">I", b, AT["collisionHit"] + 0x60, 2 if port == 1 and 3 <= i <= 5 else 0)  # P1 intangible
    return bytes(b)


def pad(i, port):
    p = bytearray(brep_read.PAD_SIZE)
    struct.pack_into(">I", p, 0, 0x100 | 0x20 if port == 1 else 0)  # P1 holds A and R
    struct.pack_into(">bbbb", p, 0x30, 127 if port == 1 else 0, 0, 0, -60 if port == 2 else 0)
    p[0x34], p[0x35] = (0, 255) if port == 1 else (44, 0)
    return bytes(p)


def replay(n=24, stage=1, ft=FT):
    body = struct.pack("<8sHHI", brep_read.MAGIC, 1, 0, 32) + bytes(16)
    info = {"v": 1, "stageId": stage, "rules": {"timeMinutes": 8},
            "players": [{"port": 1, "characterId": 0x15, "connectCode": "OWNR#1", "displayName": "one"},
                        {"port": 2, "characterId": 0x2D, "connectCode": "OTHR#2", "displayName": "two"}]}
    body += jchunk(b"INFO", info) + jchunk(b"FTSP", LAYOUT)
    raw = struct.pack("<IHBB", 0, n, 3, 0)
    for port in (1, 2):
        raw += xor_chain([pad(i, port) for i in range(n)])
    body += chunk(b"FRMS", raw + struct.pack(f"<{n}I", *range(n)) + struct.pack("<H", 0), deflate=True)
    raw = struct.pack("<IIB3xI", 0, n, 3, BLOCK)
    for port in (1, 2):
        raw += xor_chain([fighter(i, port, ft) for i in range(n)])
    body += chunk(b"FTRM", raw, deflate=True)
    end = {"firstFrame": 0, "lastFrame": n - 1, "players": [{"port": 1, "isWinner": True}, {"port": 2}]}
    return body + jchunk(b"ENDG", end)


class FieldsTest(unittest.TestCase):
    def test_pplus_state_chains_through_the_layout(self):
        """The live link's chains, found in the replay's blocks; brep_read's own offsets agree."""
        where = D.fields(LAYOUT)
        self.assertEqual(where["x"], (AT["posture"] + 0x0C, ">f4"))
        self.assertEqual(where["damage"], (AT["owner"] + 0x24, ">f4"))
        self.assertEqual(where["action"], (AT["status"] + 0x34, ">i4"))
        self.assertEqual(where["ft_kind"], (AT["fighter"] + 0x110, ">u4"))
        self.assertEqual(where["hit_status"], (AT["collisionHit"] + 0x60, ">u4"))
        for gone in ("jumps_used", "shield"):     # past the blocks: derived instead
            self.assertNotIn(gone, where)
        rep = brep_read.parse(replay())
        same = {"x": "x", "y": "y", "facing": "facing", "damage": "damage", "stocks": "stocks", "action": "status",
                "motion": "motion", "situation": "situation", "ft_kind": "ft_kind", "char_kind": "character"}
        for ours, theirs in same.items():
            self.assertEqual(where[ours][0], rep._offsets()[theirs], ours)


class ControllerTest(unittest.TestCase):
    def test_stick_axis_inverts_melee_stick(self):
        for m in range(-80, 81):
            self.assertEqual(D.melee_axis(melee_stick(m) - 128), m if abs(m) >= 23 else 0)
        self.assertEqual(D.melee_axis(27), 0)                   # P+'s deadzone
        self.assertEqual(D.melee_axis(127), 80)

    def test_pads_in_slippi_units(self):
        def slot(buttons=0, main=(0, 0), c=(0, 0), l=0, r=0):  # noqa: E741
            p = bytearray(brep_read.PAD_SIZE)
            struct.pack_into(">I", p, 0, buttons)
            struct.pack_into(">bbbb", p, 0x30, *main, *c)
            p[0x34], p[0x35] = l, r
            return bytes(p)

        c = D.controllers(slot() + slot(0x100 | 0x10 | 0x40, (127, 0), (0, -127), 44, 0)
                          + slot(0x800, (127, 127), (melee_stick(40) - 128, 0), melee_trigger(43), 255))
        edge = np.float32(0.5 + 56 / 160)    # as stored: numpy 1 (Ubuntu's, in the release) compares as float64
        self.assertEqual(list(c["main"][0]), [0.5, 1.0, edge])     # full diagonal: Melee's circle
        self.assertEqual(c["main"][1][2], edge)
        self.assertEqual(list(c["c"][1]), [0.5, 0.0, 0.5])
        self.assertEqual(c["c"][0][2], 0.5 + 40 / 160)
        self.assertEqual(list(c["shoulder"]), [0.0, 0.0, 1.0])                # 44 doesn't shield in P+
        self.assertEqual(list(c["buttons"]["A"]), [False, True, False])
        self.assertEqual(list(c["buttons"]["Z"]), [False, True, False])
        self.assertEqual(list(c["buttons"]["L"]), [False, True, False])
        self.assertEqual(list(c["buttons"]["Y"]), [False, False, True])
        one = D.controllers(slot(l=melee_trigger(43)))
        self.assertAlmostEqual(float(one["shoulder"][0]), 45 / 140, places=6)


class DeriveTest(unittest.TestCase):
    def run_(self, seq, ft_kind=None):
        status = np.array([s for s, _, _ in seq])
        situation = np.array([sit for _, sit, _ in seq])
        frame = np.array([f for _, _, f in seq], np.float32)
        return D.derive(status, situation, frame, None if ft_kind is None else np.full(len(seq), ft_kind))

    def test_shield(self):
        g, a = T.GROUND, T.AIR
        seq = [(0, g, 0)] + [(0x1B, g, i) for i in range(10)] + [(0, g, 0), (0, g, 1)] + [(0x58, g, 0), (0, g, 0)] \
            + [(0xBD, a, 0), (0xBE, a, 0)]
        shield, _ = self.run_(seq)
        self.assertEqual(shield[0], 60.0)
        self.assertAlmostEqual(shield[10], 60 - 10 * D.SHIELD_DRAIN, places=5)
        self.assertAlmostEqual(shield[11], 60 - 11 * D.SHIELD_DRAIN, places=5)     # a frame late: drains once more
        self.assertAlmostEqual(shield[12], 60 - 11 * D.SHIELD_DRAIN + 0.07, places=5)
        self.assertEqual(shield[13], 30.0)                                          # broken: 30 at once
        self.assertAlmostEqual(shield[14], 30.07, places=5)
        self.assertAlmostEqual(shield[15], 30.14, places=5)                          # still regenerating while dead
        self.assertEqual(shield[16], 60.0)                                          # full at Rebirth

    def test_a_hit_costs_by_its_stun_and_the_stun_holds(self):
        g = T.GROUND
        hit1 = [(0x1D, g, f) for f in (0, 0, 0, 0, 4, 8)]           # hitlag, then the stun: 6 frames
        hit2 = [(0x1D, g, f) for f in (0, 0, 0, 0, 4, 8, 12)]       # a second hit restarts it: 7 frames
        shield, _ = self.run_([(0x1B, g, 0)] * 3 + hit1 + hit2 + [(0x1B, g, 0)])
        cost = lambda n: D.SHIELD_HIT[0] * n + D.SHIELD_HIT[1]  # noqa: E731
        up = 60 - 3 * D.SHIELD_DRAIN
        self.assertAlmostEqual(shield[3], up - D.SHIELD_DRAIN - cost(6), places=5)
        self.assertEqual(len(set(shield[3:9])), 1)                                  # held through the stun
        self.assertAlmostEqual(shield[9], shield[8] - cost(7), places=5)
        self.assertAlmostEqual(shield[16], shield[15] - D.SHIELD_DRAIN, places=5)
        self.assertEqual(D.shield_hits(np.array([0x1D] * 3), np.zeros(3)), {0: 0.0})  # never below 0

    def test_no_regeneration_on_frozen_frames(self):
        g, a = T.GROUND, T.AIR
        shield, _ = self.run_([(0x1B, g, 0)] * 10 + [(0x45, a, f) for f in (0, 0, 0, 0, 1, 2)])
        base = shield[10]                       # the first Damage_Fly frame: the late drain
        self.assertEqual(shield[11:14], [base] * 3)                                 # hitlag: frozen
        self.assertAlmostEqual(shield[15], base + 2 * 0.07, places=5)

    def test_jumps_used(self):
        g, a, ledge = T.GROUND, T.AIR, 1
        seq = [(0, g, 0), (0x0A, g, 0), (0x0B, a, 0), (0x0B, a, 1), (0x0C, a, 0), (0x0C, a, 1), (0x16, g, 0),
               (0x0E, a, 0), (0x75, ledge, 0), (0x10, a, 0), (0x0D, a, 0), (0x0D, a, 3), (0x0D, a, 0)]
        _, used = self.run_(seq)
        self.assertEqual(used[:9], [0, 0, 1, 1, 2, 2, 0, 1, 0])   # jump, aerial, land, walk off, ledge (0: live)
        self.assertEqual(used[9], D.ALL_JUMPS)                    # helpless
        self.assertEqual(T.jumps_left(used[9], 2), 0)
        _, used = self.run_([(0, g, 0), (0x0B, a, 0), (0x0D, a, 0), (0x0D, a, 5), (0x0D, a, 0)])
        self.assertEqual(used, [0, 1, 2, 2, 3])                   # Meta Knight's and Pit's FLY jumps
        # Jigglypuff as traced live: a jump, then Fly restarted five times uses all six of hers.
        _, used = self.run_([(0, g, 0), (0x0B, a, 0)] + [(0x0D, a, f) for _ in range(5) for f in (0, 4)])
        self.assertEqual([T.jumps_left(u, D.TOTAL_JUMPS[0x25]) for u in used[1::2]], [5, 4, 3, 2, 1, 0])

    def test_an_up_b_spends_every_jump_from_its_first_frame(self):
        g, a = T.GROUND, T.AIR
        seq = [(0, g, 0), (0x0E, a, 0), (0x114, a, 0), (0x117, a, 0), (0x118, a, 0), (0x19, g, 0)]
        _, used = self.run_(seq, ft_kind=0x06)                   # Fox walks off, then Fire Fox
        self.assertEqual(used, [0, 1, D.ALL_JUMPS, D.ALL_JUMPS, D.ALL_JUMPS, 0])
        _, used = self.run_(seq, ft_kind=0x13)                   # Falco: the same
        self.assertEqual(used[2:5], [D.ALL_JUMPS] * 3)
        _, used = self.run_([(0, g, 0), (0x0E, a, 0), (0x114, a, 0), (0x10, a, 0)], ft_kind=0x11)   # Marth
        self.assertEqual(used[2], D.ALL_JUMPS)
        _, used = self.run_(seq, ft_kind=0x07)                   # Pikachu's Quick Attack: from its first frame
        self.assertEqual(used[2:5], [D.ALL_JUMPS] * 3)
        _, used = self.run_([(0, g, 0), (0x114, g, 0), (0x117, a, 0), (0x117, g, 0), (0x118, g, 0), (0x118, a, 0)],
                            ft_kind=0x07)                         # off the ground: spent; lands mid-zip: 0, kept
        self.assertEqual(used, [0, D.ALL_JUMPS, D.ALL_JUMPS, 0, 0, 1])
        _, used = self.run_(seq, ft_kind=0x2C)                   # not traced (Wolf): Melee's rule, from Fall_Special
        self.assertEqual(used[2], 1)

    def test_a_side_b_on_the_ground_spends_them_until_the_next_takeoff(self):
        g, a = T.GROUND, T.AIR
        seq = [(0, g, 0), (0x113, g, 0), (0x113, g, 1), (0, g, 0), (0x0A, g, 0), (0x0B, a, 0), (0x16, g, 0)]
        _, used = self.run_(seq, ft_kind=0x13)                   # Falco's Phantasm, live
        self.assertEqual(used, [0] + [D.ALL_JUMPS] * 4 + [1, 0])  # kept on the ground; a jump sets 1; landing 0
        _, used = self.run_([(0, g, 0), (0x113, g, 0), (0x113, a, 1), (0x10, a, 0)], ft_kind=0x13)
        self.assertEqual(used, [0, D.ALL_JUMPS, 1, D.ALL_JUMPS])   # off the edge mid-Phantasm: 1, then helpless


class GameTest(unittest.TestCase):
    def test_rows_from_a_replay(self):
        with mock.patch.object(D, "MIN_FRAMES", 10):
            row = D.parse(replay())
        self.assertTrue(row["is_training"], row)
        self.assertEqual(row["stage"], T.BATTLEFIELD)
        self.assertEqual(row["lastFrame"], 23)
        self.assertEqual([p["character"] for p in row["players"]], [T.FALCO, T.FOX])
        self.assertEqual(row["pplus"]["playable"], [True, False])
        self.assertEqual(row["players"][0]["netplay"]["code"], "OWNR#1")
        self.assertEqual(row["winner"], 0)
        self.assertAlmostEqual(row["players"][1]["damage_taken"], 23.0)     # 0.5 * 2 a frame, truncated as Melee's

        with mock.patch.object(D, "MIN_FRAMES", 10):
            stage, players = D.game(brep_read.parse(replay()))
        p1, p2 = players[1], players[2]
        self.assertEqual(list(stage[:2]), [T.BATTLEFIELD] * 2)
        self.assertEqual(p1["percent"][23], 11)
        self.assertEqual(list(p1["character"][:2]), [T.FALCO] * 2)
        self.assertTrue(p1["facing"][0])
        self.assertFalse(p2["facing"][0])
        self.assertEqual(p1["action"][0], 14)                     # Wait -> STANDING
        self.assertEqual(p2["action"][0], 179)                    # Guard -> SHIELD
        self.assertAlmostEqual(float(p2["shield_strength"][9]), 60 - 10 * D.SHIELD_DRAIN, places=4)
        self.assertAlmostEqual(float(p2["shield_strength"][10]), 60 - 11 * D.SHIELD_DRAIN, places=4)
        self.assertEqual([i for i in range(24) if p1["invulnerable"][i]], [3, 4, 5])   # read, not derived
        self.assertFalse(p2["invulnerable"].any())
        self.assertEqual(p1["jumps_left"][0], 2)
        self.assertEqual(p1["controller"]["main"][0][0], 1.0)
        self.assertEqual(p1["controller"]["shoulder"][0], 1.0)
        self.assertTrue(p1["controller"]["buttons"]["R"][0])
        self.assertEqual(p2["controller"]["shoulder"][0], 0.0)
        for k, dtype in D.DTYPES.items():
            self.assertEqual(p1[k].dtype, np.dtype(dtype), k)

    def test_left_out(self):
        self.assertEqual(D.parse(replay())["not_training_reason"], "game length too short")
        with mock.patch.object(D, "MIN_FRAMES", 10):
            self.assertEqual(D.parse(replay(stage=0x7F))["not_training_reason"], "stage not measured")
        self.assertFalse(D.parse(b"not a replay")["valid"])
        damaged = bytearray(replay())
        damaged[32 + 4] ^= 1                                      # INFO's "deflated" flag, which no CRC covers
        self.assertFalse(D.parse(bytes(damaged))["valid"])

    @unittest.skipUnless(importlib.util.find_spec("slippi_ai"), "needs slippi-ai's environment")
    def test_parquet_as_slippi_ai_reads_it(self):
        import pyarrow.parquet as pq
        from slippi_ai import types

        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "replays").mkdir()
        (tmp / "replays" / "one.brep").write_bytes(replay())
        with mock.patch.object(D, "MIN_FRAMES", 10):
            rows = D.build(tmp / "replays", tmp / "Parsed", tmp / "rows.json", log=lambda _: None)
        (row,) = rows.values()
        self.assertTrue(row["data_ok"], row.get("data_error"))
        self.assertEqual(json.loads((tmp / "rows.json").read_text()), rows)
        g = types.game_array_to_nt(pq.read_table(tmp / "Parsed" / row["slp_md5"])["root"].combine_chunks())
        self.assertEqual(g.p0.character[0], T.FALCO)
        self.assertEqual(g.p1.action[0], 179)
        self.assertEqual(g.p0.controller.main_stick.x[0], 1.0)
        self.assertFalse(g.p0.nana.exists.any())
        self.assertFalse(g.items.item_0.exists.any())


    @unittest.skipUnless(importlib.util.find_spec("slippi_ai"), "needs slippi-ai's environment")
    def test_randall_as_live_play_parses_it(self):
        import melee
        from slippi_ai import types

        n = 4
        half = np.full(n, 0.5, np.float32)
        p = {k: np.zeros(n, t) for k, t in D.DTYPES.items()}
        p["controller"] = {"main": (half, half), "c": (half, half), "shoulder": np.zeros(n, np.float32),
                           "buttons": {b: np.zeros(n, bool) for b in ("A", "B", "X", "Y", "Z", "L", "R", "D_UP")}}
        for stage, expect in ((T.YOSHIS_STORY, True), (T.BATTLEFIELD, False)):
            g = types.game_array_to_nt(D.to_arrow(np.full(n, stage, np.uint8), p, p))
            for i in range(n):
                h, xl, xr = melee.randall_position(D.FIRST_FRAME + i) if expect else (0.0, 0.0, 0.0)
                self.assertAlmostEqual(float(g.randall.y[i]), h, places=4)
                self.assertAlmostEqual(float(g.randall.x[i]), (xl + xr) / 2, places=4)

if __name__ == "__main__":
    unittest.main()
