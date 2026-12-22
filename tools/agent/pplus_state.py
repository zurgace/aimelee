"""Project+ game state, read live from Brawl Online's Dolphin: what each fighter is doing, the
stage, whether a match is running. This module owns the decoding of P+'s memory.

Reading: Dolphin's MemoryWatcher. Dolphin reads the words listed in User/MemoryWatcher/
Locations.txt at the end of every frame, on its own CPU thread, and sends the changed ones as one
datagram to the Unix socket User/MemoryWatcher/MemoryWatcher, which we bind. Each line is a
pointer chain (hex offsets: read u32 at the first, add the next, read again, ...), so pointers are
followed fresh every frame and nothing goes stale when a fighter respawns or a match starts.
A harness read_mem stalls the emulator about 16 ms (Dolphin waits for its GPU thread), so it is
for setup and the menus, never per frame. MemoryWatcher is built on Linux and macOS only.

Addresses (NTSC-U Brawl, P+ v3.2.1; PPLUS.md "1. Live link" says what was checked live):
  ftEntryManager  u32 [0x80624780] = entries, entry i at +0x244*i: +0x04 id (-1 once freed: a
                  finished match's entries keep their player number and pointers), +0x08 word with the active
                  instance in byte +0x0A, +0x28 ftOwner* (-> data: damage f32 +0x24, stocks
                  s32 +0x34), +0x34 + 8*instance Fighter*, +0x58 player number (port),
                  +0x5C gmCharacterKind
  Fighter         +0x110 ftKind; +0x60 accesser -> +0xD8 module enumeration:
                  +0x08 motion (kind +0x58, frame f32 +0x40), +0x0C posture (x, y +0x0C/+0x10,
                  previous +0x18/+0x1C, facing f32 +0x40), +0x14 situation (+0x2C: 0 ground,
                  2 air, 5 dead; 1 on the ledge, seen live: jumps used back to 0 there), +0x20 collision hit (+0x60:
                  0 normal, 2 intangible in a dodge, 3 dead and on the respawn platform; +0x1C is the
                  collision attack module, whose +0x6A0 only happened to reach it for Fox), +0x64 work manage (+0x20 instance work: ints* +0x0C, floats* +0x14;
                  int [1] jumps used, float [3] shield), +0x70 status (kind +0x34);
                  +0x60 accesser -> +0xD0 -> +0x3B0 total jumps (2 for Marth and Falco, checked live)
  scene           [[[0x805A0060]+4]+0]: the scene's name ("scMelee" in a match)
  match           stOperatorRuleMelee = [scMelee+0x54]: started u8 +0xDF, game set u8 +0x74,
                  frames elapsed +0xE4
  stage           gmGlobalModeMelee [[0x805A00E0]+8]: stage kind u16 +0x1A
  main menu       muMenuMain's buttons [[[0x805A0060]+4]+0x7BC]: hovered button +0x40, open sub-menu +0x54
"""

import os
import socket
import struct
import threading
from collections import namedtuple
from pathlib import Path

ENTRIES = 0x80624780
ENTRY_SIZE = 0x244
PORTS = 4
SCENE_MANAGER = 0x805A0060
GAME_GLOBAL = 0x805A00E0
GAME_FRAME = 0x901812B4  # g_GameFrame.persistentFrameCounter: +1 a game frame
P1_BUTTONS = 0x805BAD00  # gfPadSystem's first pad: the buttons down, as GameCube bits (Brawl Online's docs)

# Scenes by the first 8 bytes of their name (two watched words).
SCENE_CSS, SCENE_SSS, SCENE_MATCH = "scSelctC", "scSelSta", "scMelee"  # scSelctCharacter, scSelStage
SITUATION_GROUND, SITUATION_CLIFF, SITUATION_AIR = 0, 1, 2
SHIELD_MAX = 60.0  # P+'s full shield (Melee's)

# Fighter fields, as chains from the module enumeration (Fighter+0x60 -> +0xD8).
ENUM = ("60", "d8")
FIGHTER_FIELDS = {
    "ft_kind": ("110",),
    "x": ENUM + ("c", "c"), "y": ENUM + ("c", "10"),
    "prev_x": ENUM + ("c", "18"), "prev_y": ENUM + ("c", "1c"),
    "facing": ENUM + ("c", "40"),
    "action": ENUM + ("70", "34"),
    "motion": ENUM + ("8", "58"), "motion_frame": ENUM + ("8", "40"),
    "situation": ENUM + ("14", "2c"),
    "hit_status": ENUM + ("20", "60"),  # the whole body's (PPLUS.md "6."); replays keep it too
    "jumps_used": ENUM + ("64", "20", "c", "4"),
    # The fighter's jumps, the ground one included: P+'s Grab.asm reads [accesser+0xD0]+0x3B0.
    "total_jumps": ("60", "d0", "3b0"),
    "shield": ENUM + ("64", "20", "14", "c"),
}
FLOATS = {"x", "y", "prev_x", "prev_y", "facing", "motion_frame", "shield", "damage"}
SIGNED = {"action", "motion", "stocks"}

Fighter = namedtuple("Fighter", "port char_kind ft_kind instance x y speed_x speed_y facing damage stocks "
                                "action motion motion_frame on_ground situation jumps_used total_jumps shield "
                                "invulnerable hit_status")
State = namedtuple("State", "frame scene in_match started game_set match_frame stage fighters")


def _line(*offsets):
    return " ".join(f"{o:x}" if isinstance(o, int) else o for o in offsets)


def locations(ports=PORTS):
    """{name: Locations.txt line}. Both fighter instances of each entry are watched (Zelda and
    Sheik swap them), and the entry says which is active."""
    lines = {
        "frame": _line(GAME_FRAME), "p1_buttons": _line(P1_BUTTONS),
        "scene0": _line(SCENE_MANAGER, 4, 0, 0), "scene1": _line(SCENE_MANAGER, 4, 0, 4),
        "started": _line(SCENE_MANAGER, 4, 0x54, 0xDC),   # u8 +0xDF is the word's low byte
        "game_set": _line(SCENE_MANAGER, 4, 0x54, 0x74),  # u8 +0x74 is the word's high byte
        "match_frame": _line(SCENE_MANAGER, 4, 0x54, 0xE4),
        "stage": _line(GAME_GLOBAL, 8, 0x18),             # u16 +0x1A is the word's low half
        # Stage select (scSelStage): the task at scene+0x3AC, its cursor at +0x200.
        "sss.x": _line(SCENE_MANAGER, 4, 0x3AC, 0x200, 0x3C), "sss.y": _line(SCENE_MANAGER, 4, 0x3AC, 0x200, 0x40),
        "sss.item": _line(SCENE_MANAGER, 4, 0x3AC, 0x244), "sss.taken": _line(SCENE_MANAGER, 4, 0x3AC, 0x224),
        # Main menu (muMenuMain): its buttons at scene+0x7BC.
        "menu.hovered": _line(SCENE_MANAGER, 4, 0x7BC, 0x40), "menu.sub": _line(SCENE_MANAGER, 4, 0x7BC, 0x54),
    }
    for p in range(ports):  # character select (scSelctCharacter): player areas at scene+0x400 -> +0x44
        area = (SCENE_MANAGER, 4, 0x400, 0x44 + 4 * p)
        lines[f"css{p}.kind"] = _line(*area, 0x1B4)
        lines[f"css{p}.under"] = _line(*area, 0x1B8)
        lines[f"css{p}.token"] = _line(*area, 0x1F8)  # bytes: in hand, flying
        lines[f"css{p}.x"] = _line(*area, 0x1A8, 0x90)
        lines[f"css{p}.y"] = _line(*area, 0x1A8, 0x94)
        lines[f"css{p}.target"] = _line(*area, 0x1A8, 0x80)
    for i in range(ports):
        e = ENTRY_SIZE * i
        lines[f"p{i}.id"] = _line(ENTRIES, e + 0x04)
        lines[f"p{i}.active"] = _line(ENTRIES, e + 0x08)
        lines[f"p{i}.port"] = _line(ENTRIES, e + 0x58)
        lines[f"p{i}.char_kind"] = _line(ENTRIES, e + 0x5C)
        lines[f"p{i}.damage"] = _line(ENTRIES, e + 0x28, 0, 0x24)
        lines[f"p{i}.stocks"] = _line(ENTRIES, e + 0x28, 0, 0x34)
        for k in (0, 1):
            for name, chain in FIGHTER_FIELDS.items():
                lines[f"p{i}.{k}.{name}"] = _line(ENTRIES, e + 0x34 + 8 * k, *chain)
    return lines


def write_locations(user, ports=PORTS):
    """User/MemoryWatcher/Locations.txt for a run's user folder (read when emulation starts)."""
    d = Path(user) / "MemoryWatcher"
    d.mkdir(parents=True, exist_ok=True)
    (d / "Locations.txt").write_text("\n".join(locations(ports).values()) + "\n")
    return d / "MemoryWatcher"


def _f32(v):
    return struct.unpack(">f", struct.pack(">I", v & 0xFFFFFFFF))[0]


def _s32(v):
    return v - (1 << 32) if v & 0x80000000 else v


class Watcher:
    """The MemoryWatcher socket's receiving end. Dolphin sends one datagram a frame with the values
    that changed, and blocks once the socket's queue is full, so a thread drains it all the time.
    Bind it before Dolphin starts: a value sent while nobody listens is not sent again until it
    changes. `values` holds every watched line's latest u32 (0 until first sent)."""

    def __init__(self, socket_path, ports=PORTS):
        self.path = str(socket_path)
        if len(self.path.encode()) >= 108:
            raise OSError(f"the MemoryWatcher socket path is too long for a Unix socket: {self.path}")
        self.names = {line: name for name, line in locations(ports).items()}
        self.values = dict.fromkeys(self.names.values(), 0)
        self.ports = ports
        self.frames = self.seen = 0
        self.cond = threading.Condition()
        try:
            os.unlink(self.path)
        except FileNotFoundError:
            pass
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.sock.bind(self.path)
        self.sock.settimeout(0.2)
        self.running = True
        self.thread = threading.Thread(target=self._drain, daemon=True)
        self.thread.start()

    def close(self):
        self.running = False
        self.thread.join(1)
        self.sock.close()
        try:
            os.unlink(self.path)
        except OSError:
            pass

    def _drain(self):
        while self.running:
            try:
                msg = self.sock.recv(1 << 16)
            except socket.timeout:
                continue
            except OSError:
                return
            with self.cond:
                self.feed(msg)
                self.frames += 1
                self.cond.notify_all()

    def feed(self, msg):
        """Apply one datagram ("line\nvalue\n" pairs, hex, NUL-terminated)."""
        parts = msg.rstrip(b"\0").decode("ascii", "replace").split("\n")
        for line, value in zip(parts[0::2], parts[1::2]):
            name = self.names.get(line)
            if name is not None:
                self.values[name] = int(value, 16)

    def poll(self, timeout=1.0):
        """Wait until a frame newer than the last poll has arrived. Returns how many frames came
        since then (0 on timeout)."""
        with self.cond:
            self.cond.wait_for(lambda: self.frames > self.seen, timeout)
            n, self.seen = self.frames - self.seen, self.frames
            return n

    def snapshot(self):
        with self.cond:
            return dict(self.values)

    def state(self):
        return decode(self.snapshot(), self.ports)


def scene_name(v):
    raw = struct.pack(">II", v.get("scene0", 0), v.get("scene1", 0))
    name = raw.split(b"\0")[0]
    return name.decode("latin1") if name.isascii() and name[:2] in (b"sc", b"mu") else ""


def decode(v, ports=PORTS):
    """A State from watched values (a Watcher's `values`, or any {name: u32})."""
    scene = scene_name(v)
    in_match = scene == SCENE_MATCH
    fighters = []
    if in_match:
        for i in range(ports):
            if v[f"p{i}.port"] >= PORTS or v[f"p{i}.id"] == 0xFFFFFFFF:
                continue  # an unused entry (0xCCCCCCCC: never written), or the last match's (freed)
            k = (v[f"p{i}.active"] >> 8) & 0xFF
            k = k if k in (0, 1) else 0
            f = {name: v[f"p{i}.{k}.{name}"] for name in FIGHTER_FIELDS}
            x, y = _f32(f["x"]), _f32(f["y"])
            situation = f["situation"]
            fighters.append(Fighter(
                port=v[f"p{i}.port"], char_kind=v[f"p{i}.char_kind"], ft_kind=f["ft_kind"], instance=k,
                x=x, y=y, speed_x=x - _f32(f["prev_x"]), speed_y=y - _f32(f["prev_y"]),
                facing=_f32(f["facing"]), damage=_f32(v[f"p{i}.damage"]), stocks=_s32(v[f"p{i}.stocks"]),
                action=_s32(f["action"]), motion=_s32(f["motion"]), motion_frame=_f32(f["motion_frame"]),
                on_ground=situation == SITUATION_GROUND, situation=situation, jumps_used=f["jumps_used"],
                total_jumps=f["total_jumps"], shield=_f32(f["shield"]), invulnerable=f["hit_status"] != 0,
                hit_status=f["hit_status"]))
    started = in_match and bool(v["started"] & 0xFF)
    game_set = in_match and bool(v["game_set"] >> 24)
    return State(frame=v["frame"], scene=scene, in_match=in_match, started=started, game_set=game_set,
                 match_frame=v["match_frame"] if in_match else 0, stage=v["stage"] & 0xFFFF,
                 fighters=fighters)
