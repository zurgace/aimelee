#!/usr/bin/env python3
"""The Controller window: check and calibrate a GameCube controller without Dolphin or a test disc.

    python3 tools/agent/controller.py    open it on its own (the launcher's Controller button opens it too)

The game reads the adapter itself (melee --pad-monitor: the raw path it plays with, src/pc/gcadapter.c),
so both sticks show in Melee's own units, exactly as a match reads them. Beside them: a PhobGCC's
calibration steps (firmware 0.31, https://phobgcc.com), each main notch's target, and a line that follows
the calibration along: which notch the controller wants, what it reads, which button nudges it on target.
"""

import collections
import math
import os
import queue
import struct
import subprocess
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000
sys.path.insert(0, str(HERE))

import play  # noqa: E402

UNIT = 80  # Melee's stick circle: gmmain.c's clamp_stickMax and scale_stick
A, B, X, Y, Z, L, R, START = 0x0100, 0x0200, 0x0400, 0x0800, 0x0010, 0x0040, 0x0020, 0x1000  # dolphin/pad.h
BUTTONS = [("A", A), ("B", B), ("X", X), ("Y", Y), ("Z", Z), ("L", L), ("R", R), ("Start", START),
           ("D-up", 0x0008), ("D-down", 0x0004), ("D-left", 0x0001), ("D-right", 0x0002)]
NAMES = ["up", "up-right", "right", "down-right", "down", "down-left", "left", "up-left"]
# Each main notch's target, in Melee's units of 1/80, clockwise from up. Melee pulls a stick that goes past
# its circle back onto it and drops the remainder (melee()), so a straight cardinal reads exactly 0, 80 and
# a true 45-degree diagonal 56, 56: 0.7000, 0.7000.
TARGETS = [(0, 80), (56, 56), (80, 0), (56, -56), (0, -80), (-56, -56), (-80, 0), (-56, 56)]

# One controller as melee --pad-monitor reports it: raw = stick x y, C-stick x y, L, R from the adapter;
# game = the same six as the game reads them (origin-relative).
Pad = collections.namedtuple("Pad", "wireless buttons raw game")


# ---------------------------------------------------------------- pure parts

def parse(line):
    """One line from melee --pad-monitor: ("adapter", open), ("pad", port, Pad or None), or None (the game's
    log lines)."""
    f = line.split()
    try:
        if len(f) == 2 and f[0] == "adapter":
            return "adapter", f[1] == "open"
        if len(f) == 3 and f[0] == "pad" and f[2] == "none":
            return "pad", int(f[1]), None
        if len(f) == 16 and f[0] == "pad":
            n = [int(v) for v in f[4:]]
            return "pad", int(f[1]), Pad(f[2] == "wireless", int(f[3], 16), tuple(n[:6]), tuple(n[6:]))
    except ValueError:
        pass
    return None


def _f32(v):
    return struct.unpack("f", struct.pack("f", v))[0]


def melee(x, y):
    """A stick as Melee reads it, in units of 1/80 (HSD_PadClampCheck3 with gmmain.c's settings): past the
    circle it is pulled back onto it and truncated, in single precision like the game. No deadzone here."""
    r = _f32(math.sqrt(x * x + y * y))
    if r > UNIT:
        return int(_f32(x * UNIT / r)), int(_f32(y * UNIT / r))
    return x, y


def units(v):
    """Melee's way of writing a stick value: 56 -> 0.7000."""
    return f"{v / UNIT:.4f}"


def direction(x, y):
    """Which of a PhobGCC's 16 notch directions a stick points at (0 up, 2 up-right, clockwise; the odd ones
    are the in-between notches), or None near the center."""
    if x * x + y * y < 40 * 40:
        return None
    return round(math.degrees(math.atan2(x, y)) / 22.5) % 16


def notch_name(d):
    return NAMES[d // 2] if d % 2 == 0 else f"{NAMES[d // 2]}/{NAMES[(d // 2 + 1) % 8]}"


def advice(x, y, d):
    """Notch adjustment: what notch d reads with the stick (as the game reads it) at x, y, and what to press.
    X turns a notch clockwise and Y counterclockwise (PhobGCC 0.31)."""
    mx, my = melee(x, y)
    reads = f"It reads {units(mx)}, {units(my)}"
    if d % 2:
        return reads + ". Put it where you want it, then press A."
    tx, ty = TARGETS[d // 2]
    if (mx, my) == (tx, ty):
        return reads + ", on target. Press A for the next notch."
    if x * x + y * y < UNIT * UNIT:
        return reads + ": push the stick all the way into the notch."
    turn = (math.degrees(math.atan2(tx, ty) - math.atan2(x, y)) + 180) % 360 - 180  # clockwise is positive
    return (reads + f"; the target is {units(tx)}, {units(ty)}. Press "
            + ("X (clockwise)." if turn > 0 else "Y (counterclockwise)."))


class Follow:
    """Follows a PhobGCC calibration from what the pad sends. A+X+Y+L calibrates the stick, A+X+Y+R the
    C-stick, and the other stick (the guide) shows what the controller wants: center and a notch in turns
    while it measures, one notch after another while you adjust (two notches in a row tell us; so does
    Start, which skips ahead), and center again once it has saved."""

    def __init__(self):
        self.stick = None       # "stick" or "C-stick" while a calibration runs
        self.adjusting = False
        self.saved = False
        self.guide = None       # the guide's direction at the last update
        self.buttons = 0
        self.idle_presses = 0   # presses while measuring that left the guide at the center

    def update(self, pad):
        if pad is None:  # unplugged, which is also how a calibration is abandoned
            self.__init__()
            return
        new = pad.buttons & ~self.buttons
        self.buttons = pad.buttons
        if pad.buttons & (A | X | Y) == A | X | Y and new & (L | R):
            self.__init__()
            self.buttons = pad.buttons
            self.stick = "stick" if new & L else "C-stick"
            return
        if self.stick is None:
            return
        d = direction(*(pad.game[2:4] if self.stick == "stick" else pad.game[:2]))
        if new & START:
            self.adjusting = True
        if d is not None and self.guide is not None and d != self.guide:
            self.adjusting = True
        elif d is None and self.guide is not None and self.adjusting:
            self.stick, self.adjusting, self.saved = None, False, True
        if d is not None:
            self.idle_presses = 0
        elif new & (A | L | R):
            self.idle_presses += 1
        self.guide = d


def hint(follow, pad):
    """The line under the sticks: what the controller wants now."""
    if follow.saved:
        return "Saved: the controller uses its new calibration now. Check each notch against its target."
    if follow.stick is None:
        return ("Not calibrating. Press A+X+Y+L (or A+X+Y+R for the C-stick) and this line tells you what "
                "the controller wants at each step.")
    me, other = ("stick", "C-stick") if follow.stick == "stick" else ("C-stick", "stick")
    mine, guide = (pad.game[:2], pad.game[2:4]) if follow.stick == "stick" else (pad.game[2:4], pad.game[:2])
    d = direction(*guide)
    if follow.adjusting:
        if d is None:
            return ""
        return f"Adjusting the {notch_name(d)} notch: hold the {me} in it. " + advice(*mine, d)
    if d is None:
        if follow.idle_presses >= 2:
            return "Nothing moves: the controller is probably still in Safe Mode (step 2)."
        return f"Measuring. The {other} is centered: let go of the {me} and press A."
    if d % 2 == 0:
        return f"Measuring. The {other} points {NAMES[d // 2]}: hold the {me} in that notch and press A."
    return (f"Measuring. The {other} points {notch_name(d)}, an in-between notch: hold the {me} there if it "
            "has a notch, or let go; then press A.")


def origin(pad):
    """The stick and C-stick origins the game took (the first report after the controller appeared)."""
    return tuple(pad.raw[i] - pad.game[i] for i in range(4))


def status_text(adapter, pads, port, note="", ended=None):
    """The top line: the adapter, the controller shown, and what is wrong if anything. note is the game's
    last word about the adapter; ended says why the reader is gone."""
    if ended:
        return f"Can't read the adapter: {ended}."
    if adapter is None:
        return "Looking for the GameCube adapter..."
    if not adapter:
        if "could not be opened" in note or "not accessible" in note:  # gcadapter.c's words
            text = ("The GameCube adapter is plugged in but can't be opened. If Dolphin or the game is open, "
                    "close it: one program at a time can use the adapter.")
        else:
            text = ("No GameCube adapter found. Plug in a Wii U / Switch GameCube adapter (a Mayflash one in "
                    "Wii U mode, with both USB plugs in).")
        if WINDOWS:
            text += " Windows may also need the adapter's WinUSB driver (Zadig), as Dolphin does."
        return text + (f"\n{note}" if note else "")
    if port is None:
        return "Adapter found. Plug a controller into any of its ports."
    pad = pads[port]
    text = f"Port {port}: {'wireless' if pad.wireless else 'wired'} controller."
    others = [str(p) for p in sorted(pads) if pads[p] and p != port]
    if others:
        text += f" Also on port {', '.join(others)}: press a button on one to show it."
    if any(abs(v - 128) > 15 for v in origin(pad)):
        text += (" Its origin looks off (a stick was held when it was plugged in): unplug it and plug it back "
                 "in without touching the sticks.")
    return text


STEPS = """\
Calibrating a PhobGCC (firmware 0.31; phobgcc.com has the full guide)

1. Plug the controller in without touching the sticks, then tap B: a PhobGCC holds its sticks centered until then.
2. Leave Safe Mode: hold A+X+Y+Start until both sticks jump to the top right (about a second), then let go at once. Holding X+Y+Start for 3 seconds re-centers the sticks wherever they are.
3. Start: hold A+X+Y and press L for the stick, or R for the C-stick.
4. Measure: the other stick points where the controller wants yours. At a notch, hold yours in it, coming in the way you would in a game, and press A. At the center, or an in-between notch your gate doesn't have, let go and press A. Z steps back; Start skips to step 5. The 8 main notches are a must.
5. Adjust: it points at one notch at a time, diagonals first. Hold your stick in it and press X or Y until the line below says it is on target. B puts the notch back as measured, A moves on, Z goes back.
6. It saves when the guide stick returns to the center. To give up midway, unplug the controller."""


def targets_text():
    rows = [f"{name:<11}{units(x):>7}, {units(y):>7}" for name, (x, y) in zip(NAMES, TARGETS)]
    return "Main notch targets (Melee's units)\n" + "\n".join(rows)


TARGETS_NOTE = ("Melee pulls a stick that goes past its circle back onto it, so a straight cardinal reads 1.0000 "
                "and a true 45° diagonal 0.7000, 0.7000. The in-between notches are yours to place.")


# ---------------------------------------------------------------- the window

SCALE = 1.25        # canvas pixels per Melee unit (1/80)
SIZE = 230


class Window:
    """The Controller window, over the launcher (parent) or on its own. It runs melee --pad-monitor (or cmd)
    while open; close it before the game (or Dolphin) needs the adapter."""

    def __init__(self, tk, ttk, parent=None, cmd=None, on_close=None):
        self.tk, self.on_close = tk, on_close
        self.top = tk.Toplevel(parent) if parent is not None else tk.Tk(className="ai-melee")
        self.top.title("Controller")
        self.q = queue.Queue()
        self.adapter = None
        self.pads = {}
        self.follows = {p: Follow() for p in (1, 2, 3, 4)}
        self.port = None
        self.note = ""          # the game's last word about the adapter, e.g. why it can't open it
        self.ended = None       # why the reader is gone
        self.proc = None
        self.after_id = None

        outer = ttk.Frame(self.top, padding=12)
        outer.pack(fill="both", expand=True)
        self.status = ttk.Label(outer, wraplength=760, justify="left", font=("TkDefaultFont", 10, "bold"))
        self.status.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        left = ttk.Frame(outer)
        left.grid(row=1, column=0, sticky="nw")
        self.sticks = [self.panel(tk, ttk, left, "Control stick", 0), self.panel(tk, ttk, left, "C-stick", 1)]
        self.extra = ttk.Label(left, font="TkFixedFont")
        self.extra.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))
        right = ttk.Frame(outer, padding=(16, 0, 0, 0))
        right.grid(row=1, column=1, sticky="nw")
        ttk.Label(right, text=STEPS, wraplength=360, justify="left").pack(anchor="w")
        ttk.Label(right, text=targets_text(), justify="left", font="TkFixedFont").pack(anchor="w", pady=(10, 0))
        ttk.Label(right, text=TARGETS_NOTE, wraplength=360, justify="left").pack(anchor="w", pady=(6, 0))
        self.hint = ttk.Label(outer, wraplength=760, justify="left", font=("TkDefaultFont", 11, "bold"),
                              foreground="#14532d")
        self.hint.grid(row=2, column=0, columnspan=2, sticky="w", pady=(10, 0))
        self.top.protocol("WM_DELETE_WINDOW", self.close)

        try:
            cmd = cmd or [str(play.find_melee(None)), "--pad-monitor"]
        except SystemExit:  # play.fail(): no game to read the adapter with
            self.ended = "the game (melee) was not found"
        if cmd:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                                         bufsize=1, creationflags=CREATE_NO_WINDOW if WINDOWS else 0)
            threading.Thread(target=self.read, args=(self.proc,), daemon=True).start()
        self.tick()

    def panel(self, tk, ttk, parent, title, col):
        ttk.Label(parent, text=title, font=("TkDefaultFont", 10, "bold")).grid(row=0, column=col, sticky="w")
        c = tk.Canvas(parent, width=SIZE, height=SIZE, background="white", highlightthickness=0)
        c.grid(row=1, column=col, padx=(0, 12))
        m, rim = SIZE / 2, UNIT * SCALE
        c.create_line(m, 6, m, SIZE - 6, fill="#e5e5e5")
        c.create_line(6, m, SIZE - 6, m, fill="#e5e5e5")
        c.create_oval(m - rim, m - rim, m + rim, m + rim, outline="#aaa")
        for tx, ty in TARGETS:
            x, y = m + tx * SCALE, m - ty * SCALE
            c.create_rectangle(x - 4, y - 4, x + 4, y + 4, outline="#15803d", width=2)
        dot = c.create_oval(m - 6, m - 6, m + 6, m + 6, fill="#dc2626", outline="")
        reads = ttk.Label(parent, font="TkFixedFont")
        reads.grid(row=2, column=col, sticky="w")
        return c, dot, reads

    def read(self, proc):
        for line in proc.stdout:
            self.q.put(line.rstrip("\n"))
        self.q.put(proc.wait())

    def tick(self):
        try:
            while True:
                line = self.q.get_nowait()
                got = parse(line) if isinstance(line, str) else None
                if isinstance(line, int):  # the reader's exit code; 2 is the usage error of a game without it
                    self.ended = ("this game build has no adapter monitor: update AI-Melee" if line == 2
                                  else f"it stopped (exit code {line})")
                elif got is None:
                    if "GC adapter:" in line:  # gcadapter.c's log lines, without the timestamp
                        self.note = line[line.index("GC adapter:"):]
                elif got[0] == "adapter":
                    self.adapter = got[1]
                else:
                    _, port, pad = got
                    old = self.pads.get(port)
                    if pad and (pad.buttons & ~(old.buttons if old else 0)):
                        self.port = port  # the controller you last pressed a button on
                    self.pads[port] = pad
                    self.follows[port].update(pad)
        except queue.Empty:
            pass
        self.redraw()
        self.after_id = self.top.after(30, self.tick)

    def redraw(self):
        present = [p for p in (1, 2, 3, 4) if self.pads.get(p)]
        if self.port not in present:
            self.port = present[0] if present else None
        pad = self.pads.get(self.port)
        self.status.configure(text=status_text(self.adapter, self.pads, self.port, self.note, self.ended))
        game, raw = (pad.game, pad.raw) if pad else ((0,) * 6, None)
        o = origin(pad) if pad else None
        for i, (c, dot, reads) in enumerate(self.sticks):
            mx, my = melee(game[2 * i], game[2 * i + 1])
            x, y = SIZE / 2 + mx * SCALE, SIZE / 2 - my * SCALE
            c.coords(dot, x - 6, y - 6, x + 6, y + 6)
            c.itemconfigure(dot, state="normal" if pad else "hidden")
            reads.configure(text=f"{units(mx)}, {units(my)}\nraw {raw[2 * i]}, {raw[2 * i + 1]}  "
                                 f"origin {o[2 * i]}, {o[2 * i + 1]}" if pad else "-\n")
        if pad:
            pressed = " ".join(name for name, bit in BUTTONS if pad.buttons & bit) or "none"
            self.extra.configure(text=f"L {game[4]}  R {game[5]}  pressed: {pressed}")
            self.hint.configure(text=hint(self.follows[self.port], pad))
        else:
            self.extra.configure(text="")
            self.hint.configure(text="")

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        if self.after_id:
            self.top.after_cancel(self.after_id)
        self.top.destroy()
        if self.on_close:
            self.on_close()


def main():
    import tkinter as tk
    from tkinter import ttk
    Window(tk, ttk).top.mainloop()


if __name__ == "__main__":
    main()
