"""brep_read.py on a small synthetic .brep built here (never a real replay)."""

import json
import struct
import sys
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import brep_read  # noqa: E402

BLOCKS = [("entry", 0x80), ("owner", 0x100), ("fighter", 0x180), ("posture", 120),
          ("motion", 368), ("situation", 60), ("status", 164)]
LAYOUT, _off = {"blocks": [], "v": 1}, 0
for _name, _size in BLOCKS:
    LAYOUT["blocks"].append({"name": _name, "offset": _off, "size": _size})
    _off += _size
LAYOUT["bytes"] = BLOCK = _off
WHERE = {b["name"]: b["offset"] for b in LAYOUT["blocks"]}


def chunk(typ, raw, deflate=False, critical=False):
    stored = zlib.compress(raw) if deflate else raw
    flags = deflate | critical << 1
    return struct.pack("<4sIIII", typ, flags, len(stored), len(raw), zlib.crc32(stored)) + stored


def xor_chain(records):
    out, prev = [], bytes(len(records[0]))
    for r in records:
        out.append(bytes(a ^ b for a, b in zip(r, prev)))
        prev = r
    return b"".join(out)


def pad(frame, port):
    p = bytearray(brep_read.PAD_SIZE)
    struct.pack_into(">I", p, 0, 0x100 if frame % 2 else 0)  # A on odd frames
    struct.pack_into(">bb", p, 0x30, frame - 3, -port)
    p[0x34] = 40 * port
    return bytes(p)


def fighter(frame, port):
    b = bytearray(BLOCK)
    struct.pack_into(">I", b, WHERE["entry"] + 0x5C, 0x15)  # Falco's gmCharacterKind
    struct.pack_into(">I", b, WHERE["fighter"] + 0x110, 0x13)  # Falco's ftKind
    struct.pack_into(">f", b, WHERE["owner"] + 0x24, 1.5 * frame)
    struct.pack_into(">i", b, WHERE["owner"] + 0x34, 4 - port)
    struct.pack_into(">fff", b, WHERE["posture"] + 0x0C, 10.0 * port, 2.0 * frame, 0.0)
    struct.pack_into(">f", b, WHERE["posture"] + 0x40, -1.0)
    struct.pack_into(">i", b, WHERE["motion"] + 0x58, 0x20 + frame)
    struct.pack_into(">i", b, WHERE["status"] + 0x34, frame)
    struct.pack_into(">i", b, WHERE["situation"] + 0x2C, frame % 3)
    return bytes(b)


def frms(first, count, ports=(1, 2)):
    mask = sum(1 << (p - 1) for p in ports)
    raw = struct.pack("<IHBB", first, count, mask, 0)
    for p in ports:
        raw += xor_chain([pad(first + i, p) for i in range(count)])
    raw += struct.pack(f"<{count}I", *[0xC0DE0000 + first + i for i in range(count)])
    return chunk(b"FRMS", raw + struct.pack("<H", 0), deflate=True, critical=True)


def ftrm(first, count, ports=(1, 2)):
    raw = struct.pack("<IIB3xI", first, count, sum(1 << (p - 1) for p in ports), BLOCK)
    for p in ports:
        raw += xor_chain([fighter(first + i, p) for i in range(count)])
    return chunk(b"FTRM", raw, deflate=True)


def jchunk(typ, obj, critical=False):
    return chunk(typ, json.dumps(obj).encode(), critical=critical)


INFO = {"v": 1, "stageId": 1, "players": [{"port": 1, "characterId": 0x15},
                                          {"port": 2, "characterId": 0x15}]}


def replay(frames=(0, 6, 6, 4), endg=None, trailer=True, extra=b""):
    """A replay with FRMS/FTRM chunks of the given sizes after a first frame, then ENDG and the
    trailer. frames: (first frame, chunk sizes...)."""
    first, sizes = frames[0], frames[1:]
    body = struct.pack("<8sHHI", brep_read.MAGIC, 1, 0, 32) + bytes(range(16))
    body += jchunk(b"INFO", INFO) + jchunk(b"SETP", {"v": 1}, critical=True) + jchunk(b"FTSP", LAYOUT)
    body += extra
    f = first
    for n in sizes:
        body += frms(f, n) + ftrm(f, n)
        f += n
    endg = endg or {"endMethod": "game", "firstFrame": first, "lastFrame": f - 1}
    endg_at = len(body)
    body += jchunk(b"ENDG", endg)
    if trailer:
        t = b"BRPT" + struct.pack("<II", endg_at, f - 1)
        body += t + struct.pack("<I", zlib.crc32(t))
    return body


class ReadTest(unittest.TestCase):
    def test_frames_pads_and_fighters(self):
        rep = brep_read.parse(replay())
        self.assertTrue(rep.complete)
        self.assertEqual(brep_read.check(rep), [])
        self.assertEqual((rep.first_frame, rep.frames, rep.fighter_frames), (0, 16, 16))
        self.assertEqual(sorted(rep.pads), [1, 2])
        self.assertEqual(rep.checksums[9], 0xC0DE0009)
        for i in (0, 5, 6, 15):  # first and last of a chunk: the XOR chain restarts per chunk
            self.assertEqual(rep.pad(2, i), pad(i, 2))
            self.assertEqual(rep.block(1, i, "posture"), fighter(i, 1)[WHERE["posture"]:WHERE["motion"]])
        f = rep.fighter(2, 7)
        self.assertEqual((f["character"], f["ft_kind"], f["status"], f["motion"]), (0x15, 0x13, 7, 0x27))
        self.assertEqual((f["x"], f["y"], f["damage"], f["stocks"], f["facing"]), (20.0, 14.0, 10.5, 2, -1.0))
        self.assertEqual(f["situation"], brep_read.CLIFF)
        pf = brep_read.pad_fields(rep.pad(1, 7))
        self.assertEqual((pf["buttons"], pf["main"], pf["c"], pf["l"]), (0x100, (4, -1), (0, 0), 40))

    def test_unknown_chunks(self):
        rep = brep_read.parse(replay(extra=jchunk(b"NEWS", {})))
        self.assertEqual(rep.chunks["NEWS"], 1)
        with self.assertRaisesRegex(brep_read.BrepError, "critical"):
            brep_read.parse(replay(extra=jchunk(b"NEWS", {}, critical=True)))

    def test_damage_is_refused(self):
        data = bytearray(replay())
        data[200] ^= 0xFF  # inside a stored chunk
        with self.assertRaises(brep_read.BrepError):
            brep_read.parse(bytes(data))
        with self.assertRaisesRegex(brep_read.BrepError, "not a Brawl Online replay"):
            brep_read.parse(b"\x89PNG\r\n\x1a\n" + bytes(40))
        cut = replay(trailer=False)
        with self.assertRaises(brep_read.BrepError):
            brep_read.parse(cut[:-5])

    def test_no_trailer_and_bad_counts(self):
        rep = brep_read.parse(replay(trailer=False))
        self.assertFalse(rep.complete)
        self.assertEqual(rep.frames, 16)
        rep = brep_read.parse(replay(endg={"firstFrame": 0, "lastFrame": 99}))
        self.assertIn("ENDG frames", brep_read.check(rep)[0])

    def test_frames_must_follow(self):
        bad = replay(frames=(0, 6))
        gap = frms(10, 2)  # frame 10 after frames 0-5
        at = bad.index(b"ENDG")
        with self.assertRaisesRegex(brep_read.BrepError, "does not follow"):
            brep_read.parse(bad[:at] + gap + bad[at:])

    def test_main_prints_no_file_names(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "Alice (Fox) vs Bob.brep").write_bytes(replay())
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(brep_read.main([tmp]), 0)
        self.assertIn("replay 1: ok (16 frames, complete)", out.getvalue())
        self.assertNotIn("Alice", out.getvalue())


if __name__ == "__main__":
    unittest.main()
