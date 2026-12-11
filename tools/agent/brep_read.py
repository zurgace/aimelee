"""Reader for Brawl Online's replays (.brep): the container, each frame's pads, raw fighter memory.

Format facts from Brawl Online's docs/design/replays.md and the files themselves (our own code):

- Header, 32 bytes: magic, u16 major (1), u16 minor, u32 header size, 16-byte game uid.
- Chunks: FourCC, u32 flags (1 deflate, 2 critical), u32 stored length, u32 raw length, u32 CRC-32
  of the stored bytes, then the stored bytes. Container integers are little-endian; guest memory
  (pads, fighter blocks) keeps the console's big-endian bytes.
- Trailer, once the game ended: "BRPT", u32 offset of the ENDG chunk, u32 last frame, u32 CRC-32
  of those 12 bytes.
- INFO, SETP, FTSP, EVNT, AFTR and ENDG are JSON. FRMS: u32 first frame, u16 count, u8 port mask,
  u8 0; per port in the mask, `count` 0x40-byte gfPadStatus slots, each XORed with the slot before
  it in the chunk; `count` u32 checksums; u16 n and n 20-byte checksum parts. FTRM: u32 first frame,
  u32 count, u8 port mask, 3 bytes, u32 block size; per port in the mask, `count` blocks, each
  XORed with the one before it in the chunk. FTSP says where each named piece sits in a block.

A replay is a file anyone can share, so sizes are bounded and every chunk's CRC is checked.

    python3 brep_read.py FILE_OR_FOLDER...   # checks each replay, one summary line per file
"""

import json
import struct
import sys
import zlib
from dataclasses import dataclass, field
from pathlib import Path

MAGIC = b"\x89BRP\r\n\x1a\n"
TRAILER = b"BRPT"
FLAG_DEFLATE, FLAG_CRITICAL = 1, 2
PAD_SIZE = 0x40
MAX_FILE = 64 << 20
MAX_RAW = 16 << 20
JSON_CHUNKS = {"INFO", "SETP", "FTSP", "EVNT", "AFTR", "ENDG"}

# Pad slot (gfPadStatus, BrawlHeaders gf/gf_pad_status.h): buttons u32 at 0, sticks and triggers
# as bytes at 0x30-0x35, error at 0x38 (0xFF: no controller). Raw values: the stick calibration
# into slippi-ai's units is measured live (PPLUS.md, session 1).
BUTTONS = {"A": 0x100, "B": 0x200, "X": 0x400, "Y": 0x800, "START": 0x1000, "L": 0x40, "R": 0x20,
           "Z": 0x10, "D_UP": 0x8, "D_DOWN": 0x4, "D_LEFT": 0x2, "D_RIGHT": 0x1}

# shortcut: only the fighter fields the P+ -> Melee tables need, at offsets inside FTSP's blocks
# from Brawl Online's docs/brawl-memory-map.md and BrawlHeaders; pplus_state.py (the live link)
# owns the full decoding. pplus_dataset.fields() reads its chains through FTSP instead, and
# tests/test_pplus_dataset.py holds these offsets to them; use that when more fields are needed.
FIELDS = {
    "character": ("entry", 0x5C, ">I"),  # gmCharacterKind (the CSS's id, INFO's characterId)
    "ft_kind": ("fighter", 0x110, ">I"),  # ftKind of the active instance (Sheik, Charizard...)
    "damage": ("owner", 0x24, ">f"),
    "stocks": ("owner", 0x34, ">i"),
    "x": ("posture", 0x0C, ">f"),
    "y": ("posture", 0x10, ">f"),
    "facing": ("posture", 0x40, ">f"),  # +1 right, -1 left
    "motion": ("motion", 0x58, ">i"),
    "status": ("status", 0x34, ">i"),  # status kind (Brawl's action state)
    "situation": ("situation", 0x2C, ">i"),  # 0 ground, 1 cliff, 2 air (SituationKind)
}
GROUND, CLIFF, AIR = 0, 1, 2


class BrepError(ValueError):
    pass


@dataclass
class Replay:
    uid: bytes
    minor: int
    info: dict
    setup: dict = field(default_factory=dict)
    layout: dict = field(default_factory=dict)  # FTSP
    end: dict | None = None  # ENDG; None for a game cut short (crash)
    events: list = field(default_factory=list)
    after: dict | None = None
    first_frame: int = 0
    checksums: list = field(default_factory=list)
    pads: dict = field(default_factory=dict)  # port 1-4 -> bytes, PAD_SIZE per frame
    fighters: dict = field(default_factory=dict)  # port 1-4 -> bytes, block size per frame
    block_size: int = 0
    fighter_frames: int = 0
    complete: bool = False  # trailer there and pointing at ENDG
    chunks: dict = field(default_factory=dict)  # FourCC -> count

    @property
    def frames(self):
        return len(self.checksums)

    def pad(self, port, i):
        """Frame i's (0-based, from first_frame) raw 0x40-byte pad slot of a port."""
        return self.pads[port][i * PAD_SIZE:(i + 1) * PAD_SIZE]

    def fighter(self, port, i):
        """Frame i's decoded FIELDS for a port, after the frame ran."""
        blob, base = self.fighters[port], i * self.block_size
        offs = self._offsets()
        return {k: struct.unpack_from(fmt, blob, base + offs[k])[0] for k, (_, _, fmt) in FIELDS.items()}

    def block(self, port, i, name):
        """Frame i's raw bytes of a named FTSP block."""
        b = next(b for b in self.layout["blocks"] if b["name"] == name)
        base = i * self.block_size + b["offset"]
        return self.fighters[port][base:base + b["size"]]

    def _offsets(self):
        if not hasattr(self, "_offs"):
            where = {b["name"]: b for b in self.layout["blocks"]}
            self._offs = {}
            for k, (blk, off, fmt) in FIELDS.items():
                b = where[blk]
                if off + struct.calcsize(fmt) > b["size"]:
                    raise BrepError(f"FTSP block {blk} too small for {k}")
                self._offs[k] = b["offset"] + off
        return self._offs


def pad_fields(slot):
    """A raw pad slot's buttons and analog bytes, unconverted: sticks signed, triggers 0-255."""
    stick = struct.unpack_from(">4b", slot, 0x30)
    return {"buttons": struct.unpack_from(">I", slot, 0)[0], "main": stick[:2], "c": stick[2:],
            "l": slot[0x34], "r": slot[0x35], "error": struct.unpack_from(">b", slot, 0x38)[0]}


def _ports(mask):
    return [p + 1 for p in range(4) if mask >> p & 1]


def _unxor(raw, off, count, size):
    """count records of size bytes from off, each XORed with the one before; joined."""
    out, prev = [], 0
    for i in range(count):
        prev ^= int.from_bytes(raw[off + i * size:off + (i + 1) * size], "big")
        out.append(prev.to_bytes(size, "big"))
    return b"".join(out)


def _inflate(stored, raw_len):
    d = zlib.decompressobj()
    raw = d.decompress(stored, raw_len + 1)
    if len(raw) != raw_len or not d.eof:
        raise BrepError("chunk inflates to the wrong size")
    return raw


def read(path):
    data = Path(path).read_bytes()
    if len(data) > MAX_FILE:
        raise BrepError("too large for a replay")
    return parse(data)


def parse(data):
    if data[:8] != MAGIC or len(data) < 32:
        raise BrepError("not a Brawl Online replay")
    major, minor, header = struct.unpack_from("<HHI", data, 8)
    if major != 1 or not 32 <= header <= 4096:
        raise BrepError(f"replay format {major}, header {header}")
    end, endg_at = len(data), None
    if len(data) >= header + 16 and data[-16:-12] == TRAILER:
        endg_at, last = struct.unpack_from("<II", data, len(data) - 12)
        if struct.unpack_from("<I", data, len(data) - 4)[0] != zlib.crc32(data[-16:-4]):
            raise BrepError("trailer CRC")
        end = len(data) - 16
    rep = Replay(uid=data[16:32], minor=minor, info={})
    pads, figs = {}, {}
    off = header
    while off < end:
        if end - off < 20:
            raise BrepError(f"torn chunk header at {off}")
        typ, flags, stored_len, raw_len, crc = struct.unpack_from("<4sIIII", data, off)
        at, off = off, off + 20
        stored = data[off:off + stored_len]
        off += stored_len
        name = typ.decode("latin-1")
        if len(stored) != stored_len:
            raise BrepError(f"{name} at {at} cut short")
        if zlib.crc32(stored) != crc:
            raise BrepError(f"{name} at {at}: CRC")
        if raw_len > MAX_RAW or flags & ~(FLAG_DEFLATE | FLAG_CRITICAL):
            raise BrepError(f"{name} at {at}: bad header")
        raw = _inflate(stored, raw_len) if flags & FLAG_DEFLATE else stored
        if len(raw) != raw_len:
            raise BrepError(f"{name} at {at}: raw length")
        rep.chunks[name] = rep.chunks.get(name, 0) + 1
        if name == "INFO" and at != header:
            raise BrepError("INFO is not the first chunk")
        if name in JSON_CHUNKS:
            obj = json.loads(raw)
            if name == "INFO":
                rep.info = obj
            elif name == "SETP":
                rep.setup = obj
            elif name == "FTSP":
                rep.layout = obj
            elif name == "EVNT":
                rep.events += obj.get("events", [])
            elif name == "AFTR":
                rep.after = obj
            else:
                rep.end = obj
                if endg_at is not None:
                    rep.complete = at == endg_at and off == end
        elif name == "FRMS":
            _frames(rep, raw, pads)
        elif name == "FTRM":
            _fighters(rep, raw, figs)
        elif flags & FLAG_CRITICAL:
            raise BrepError(f"unknown critical chunk {name}")
    if not rep.info:
        raise BrepError("no INFO")
    rep.pads = {p: b"".join(v) for p, v in pads.items()}
    rep.fighters = {p: b"".join(v) for p, v in figs.items()}
    if rep.fighters and rep.layout.get("bytes") != rep.block_size:
        raise BrepError(f"FTSP says {rep.layout.get('bytes')} bytes, FTRM has {rep.block_size}")
    return rep


def _frames(rep, raw, pads):
    first, count, mask, _ = struct.unpack_from("<IHBB", raw, 0)
    ports = _ports(mask)
    if rep.checksums and (first != rep.first_frame + rep.frames or set(ports) != set(pads)):
        raise BrepError(f"FRMS at frame {first} does not follow")
    if not rep.checksums:
        rep.first_frame = first
    off = 8
    for p in ports:
        pads.setdefault(p, []).append(_unxor(raw, off, count, PAD_SIZE))
        off += count * PAD_SIZE
    rep.checksums += struct.unpack_from(f"<{count}I", raw, off)
    off += 4 * count
    (n,) = struct.unpack_from("<H", raw, off)
    if off + 2 + 20 * n != len(raw):
        raise BrepError(f"FRMS at frame {first}: size")


def _fighters(rep, raw, figs):
    first, count, mask = struct.unpack_from("<IIB", raw, 0)
    (size,) = struct.unpack_from("<I", raw, 12)
    ports = _ports(mask)
    if figs and (size != rep.block_size or set(ports) != set(figs)):
        raise BrepError(f"FTRM at frame {first}: layout changed")
    if first != rep.first_frame + rep.fighter_frames:
        raise BrepError(f"FTRM at frame {first} does not follow")
    if 16 + len(ports) * count * size != len(raw):
        raise BrepError(f"FTRM at frame {first}: size")
    rep.block_size = size
    for i, p in enumerate(ports):
        figs.setdefault(p, []).append(_unxor(raw, 16 + i * count * size, count, size))
    rep.fighter_frames += count


def check(rep):
    """Problems with a parsed replay's frame counts, against FRMS, FTRM and ENDG ([] if none)."""
    bad = []
    if rep.fighters and rep.fighter_frames != rep.frames:
        bad.append(f"FTRM has {rep.fighter_frames} frames, FRMS {rep.frames}")
    for p in rep.fighters:
        if len(rep.fighters[p]) != rep.fighter_frames * rep.block_size:
            bad.append(f"port {p} fighter bytes")
    if rep.end is not None:
        first, last = rep.end.get("firstFrame"), rep.end.get("lastFrame")
        if (first, last) != (rep.first_frame, rep.first_frame + rep.frames - 1):
            bad.append(f"ENDG frames {first}-{last}, FRMS {rep.first_frame}+{rep.frames}")
    present = {pl["port"] for pl in rep.info.get("players", [])}
    if set(rep.fighters) and set(rep.fighters) != present:
        bad.append(f"FTRM ports {sorted(rep.fighters)}, INFO {sorted(present)}")
    return bad


def replay_files(args):
    for a in map(Path, args):
        yield from sorted(a.rglob("*.brep")) if a.is_dir() else [a]


def main(argv):
    if not argv:
        print(__doc__.strip().splitlines()[-1])
        return 2
    failed = 0
    for n, f in enumerate(replay_files(argv), 1):
        try:
            rep = read(f)
            bad = check(rep)
        except (BrepError, ValueError, KeyError, struct.error, zlib.error) as e:
            bad = [f"{type(e).__name__}: {e}"]
            rep = None
        failed += bool(bad)
        # File names carry player names: print the index, never the name.
        status = "; ".join(bad) or "ok"
        if rep:
            status += f" ({rep.frames} frames, {'complete' if rep.complete else 'no trailer'})"
        print(f"replay {n}: {status}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
