"""pplus_state.py: the MemoryWatcher lines, the socket's receiving end and the decoding, on
synthetic values. No Dolphin needed."""

import json
import socket
import struct
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import pplus_dump  # noqa: E402
import pplus_state as S  # noqa: E402


def f32(x):
    return struct.unpack(">I", struct.pack(">f", x))[0]


def scene_words(name):
    raw = name.encode().ljust(8, b"\0")[:8]
    return struct.unpack(">II", raw)


def match_values(**fighters):
    """Watched values for a match with entries {index: dict(port=, x=, ...)}; others unused."""
    v = dict.fromkeys(S.locations(), 0)
    v["scene0"], v["scene1"] = scene_words("scMelee")
    v.update(started=0x01, game_set=0, match_frame=120, stage=0x00000001, frame=5000)
    for i in range(S.PORTS):
        v[f"p{i}.port"] = 0xCCCCCCCC
    for key, f in fighters.items():
        i, k = int(key[1:]), f.get("instance", 0)
        v[f"p{i}.port"], v[f"p{i}.char_kind"] = f["port"], f.get("char_kind", 7)
        v[f"p{i}.active"], v[f"p{i}.id"] = k << 8, f.get("id", 0x10001 * i)
        v[f"p{i}.damage"], v[f"p{i}.stocks"] = f32(f.get("damage", 0.0)), f.get("stocks", 4)
        for name, val in dict(ft_kind=6, x=f32(f.get("x", 0.0)), y=f32(f.get("y", 0.0)),
                              prev_x=f32(f.get("prev_x", 0.0)), prev_y=f32(f.get("prev_y", 0.0)),
                              facing=f32(f.get("facing", 1.0)), action=f.get("action", 0),
                              motion=0, motion_frame=f32(3.0), situation=f.get("situation", 0),
                              hit_status=f.get("hit_status", 0), jumps_used=f.get("jumps", 0),
                              shield=f32(60.0)).items():
            v[f"p{i}.{k}.{name}"] = val
    return v


class LocationsTest(unittest.TestCase):
    def test_every_line_is_hex_and_unique(self):
        lines = S.locations()
        self.assertEqual(len(set(lines.values())), len(lines))  # the Watcher maps lines back to names
        for line in lines.values():
            for tok in line.split():
                int(tok, 16)

    def test_fighter_chains_start_at_the_entry(self):
        lines = S.locations()
        self.assertEqual(lines["p1.1.x"], "80624780 280 60 d8 c c")  # entry 1, instance 1: 0x244 + 0x34 + 8
        self.assertEqual(lines["p0.stocks"], "80624780 28 0 34")

    def test_write_locations(self):
        with tempfile.TemporaryDirectory() as d:
            sock = S.write_locations(d)
            text = (Path(d) / "MemoryWatcher" / "Locations.txt").read_text()
        self.assertEqual(sock.name, "MemoryWatcher")
        self.assertEqual(text.splitlines(), list(S.locations().values()))


class DecodeTest(unittest.TestCase):
    def test_a_match_with_two_fighters(self):
        v = match_values(p0=dict(port=0, x=10.0, prev_x=9.0, y=5.0, prev_y=5.5, situation=2, jumps=1, damage=12.5),
                         p1=dict(port=1, instance=1, x=-38.8, prev_x=-38.8, y=27.21, prev_y=27.21, facing=-1.0,
                                 action=30, hit_status=2, stocks=3))
        st = S.decode(v)
        self.assertEqual((st.scene, st.in_match, st.started, st.game_set, st.match_frame, st.stage),
                         ("scMelee", True, True, False, 120, 1))
        a, b = st.fighters
        self.assertEqual((a.port, a.instance, a.on_ground, a.situation, a.jumps_used, a.damage), (0, 0, False, 2, 1, 12.5))
        self.assertAlmostEqual(a.speed_x, 1.0, places=5)
        self.assertAlmostEqual(a.speed_y, -0.5, places=5)
        self.assertEqual((b.port, b.instance, b.facing, b.action, b.invulnerable, b.stocks, b.on_ground),
                         (1, 1, -1.0, 30, True, 3, True))
        self.assertAlmostEqual(b.x, -38.8, places=4)

    def test_signed_fields_and_unused_entries(self):
        v = match_values(p2=dict(port=1, action=0xFFFFFFFF, stocks=0xFFFFFFFF))
        (f,) = S.decode(v).fighters
        self.assertEqual((f.port, f.action, f.stocks), (1, -1, -1))

    def test_the_last_matchs_freed_entries_are_not_fighters(self):
        # Brawl frees a finished match's entries (id -1) but leaves their player number.
        v = match_values(p0=dict(port=0), p1=dict(port=1, id=0xFFFFFFFF))
        self.assertEqual([f.port for f in S.decode(v).fighters], [0])

    def test_outside_a_match(self):
        v = match_values(p0=dict(port=0))
        v["scene0"], v["scene1"] = scene_words("scSelctC")
        st = S.decode(v)
        self.assertEqual((st.scene, st.in_match, st.started, st.match_frame, st.fighters), ("scSelctC", False, False, 0, []))
        v["scene0"], v["scene1"] = 0xCCCCCCCC, 0x00000000
        self.assertEqual(S.decode(v).scene, "")

    def test_game_set_is_the_high_byte(self):
        v = match_values(p0=dict(port=0))
        v["game_set"] = 0x01000000
        self.assertTrue(S.decode(v).game_set)

    def test_dump_prints_and_serializes_it(self):
        st = S.decode(match_values(p0=dict(port=0, situation=5)))
        lines = pplus_dump.state_lines(st)
        self.assertIn("scMelee", lines[0])
        self.assertIn("[dead]", lines[1])
        self.assertEqual(json.loads(json.dumps(pplus_dump.state_json(st)))["fighters"][0]["port"], 0)


@unittest.skipIf(sys.platform == "win32", "MemoryWatcher and its AF_UNIX datagrams are Linux and macOS only")
class WatcherTest(unittest.TestCase):
    def test_datagrams_update_values_and_count_frames(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            w = S.Watcher(Path(d) / "mw")
            self.addCleanup(w.close)
            lines = S.locations()
            tx = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            self.addCleanup(tx.close)
            a, b = scene_words("scMelee")
            tx.sendto(f"{lines['scene0']}\n{a:x}\n{lines['scene1']}\n{b:x}\n\0".encode(), w.path)
            self.assertEqual(w.poll(2.0), 1)
            tx.sendto(f"{lines['frame']}\n2a\nnot a watched line\n1\n\0".encode(), w.path)
            tx.sendto(f"{lines['frame']}\n2b\n\0".encode(), w.path)
            for _ in range(20):
                if w.frames == 3:
                    break
                w.poll(0.1)
            snap = w.snapshot()
            self.assertEqual((w.frames, snap["frame"], S.scene_name(snap)), (3, 0x2B, "scMelee"))
            w.poll(0.05)
            self.assertEqual(w.poll(0.05), 0)  # nothing new since the last poll

    def test_a_socket_path_too_long_is_refused(self):
        with self.assertRaisesRegex(OSError, "too long"):
            S.Watcher("/tmp/" + "x" * 120)


if __name__ == "__main__":
    unittest.main()
