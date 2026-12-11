"""controller.py: melee --pad-monitor's lines, Melee's stick math, the notch targets and advice, following a
PhobGCC calibration, and (with Tk, under Xvfb or on Windows) the window fed by a fake monitor."""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
AGENT = HERE.parent
sys.path.insert(0, str(AGENT))

import controller as c  # noqa: E402
import play  # noqa: E402

AXYL, AXYR = c.A | c.X | c.Y | c.L, c.A | c.X | c.Y | c.R


def pad(buttons=0, stick=(0, 0), cstick=(0, 0), origin=128):
    """A Pad as the monitor reports it, with the sticks given as the game reads them."""
    game = (*stick, *cstick, 0, 0)
    raw = tuple(origin + v for v in game[:4]) + (30, 30)
    return c.Pad(False, buttons, raw, game)


class ParseTest(unittest.TestCase):
    def test_lines(self):
        self.assertEqual(c.parse("adapter open"), ("adapter", True))
        self.assertEqual(c.parse("adapter none"), ("adapter", False))
        self.assertEqual(c.parse("pad 3 none"), ("pad", 3, None))
        got = c.parse("pad 1 wireless 0d40 127 228 128 128 30 31 -1 100 0 0 0 1")
        self.assertEqual(got, ("pad", 1, c.Pad(True, 0x0d40, (127, 228, 128, 128, 30, 31), (-1, 100, 0, 0, 0, 1))))
        self.assertEqual(c.origin(got[2]), (128, 128, 128, 128))

    def test_the_rest_is_ignored(self):
        for line in ("[    0.000] GC adapter: WUP-028 opened", "[info] [aurora::os] Allocated MEM1", "",
                     "pad x none", "pad 1 wired zz 1 2 3 4 5 6 7 8 9 10 11 12", "adapter"):
            self.assertIsNone(c.parse(line), line)


class MeleeTest(unittest.TestCase):
    def test_the_circle(self):
        """HSD_PadClampCheck3 with gmmain.c's max 80: past the circle, pulled back onto it and truncated."""
        cases = {(0, 100): (0, 80), (71, 71): (56, 56), (57, 57): (56, 56), (56, 56): (56, 56),
                 (127, 127): (56, 56), (72, 70): (57, 55), (-71, -71): (-56, -56), (100, 2): (79, 1),
                 (-128, 0): (-80, 0), (30, -20): (30, -20), (0, 0): (0, 0)}
        for raw, want in cases.items():
            self.assertEqual(c.melee(*raw), want, raw)

    def test_units(self):
        self.assertEqual([c.units(v) for v in (56, -80, 0, 1, 23)], ["0.7000", "-1.0000", "0.0000", "0.0125", "0.2875"])

    def test_targets_are_what_melee_reads_at_full_press(self):
        for d, (tx, ty) in enumerate(c.TARGETS):
            angle = c.math.radians(45 * d)
            x, y = round(100 * c.math.sin(angle)), round(100 * c.math.cos(angle))
            self.assertEqual(c.melee(x, y), (tx, ty), c.NAMES[d])
            self.assertEqual(c.direction(x, y), 2 * d)

    def test_directions(self):
        self.assertEqual(c.direction(92, 38), 3)
        self.assertEqual(c.notch_name(3), "up-right/right")
        self.assertEqual(c.notch_name(15), "up-left/up")
        self.assertIsNone(c.direction(20, 20), "near the center")


class AdviceTest(unittest.TestCase):
    def test_on_target(self):
        self.assertEqual(c.advice(71, 71, 2), "It reads 0.7000, 0.7000, on target. Press A for the next notch.")
        self.assertIn("on target", c.advice(72, 71, 2), "close enough that Melee reads it as 45 degrees")
        self.assertNotIn("on target", c.advice(73, 69, 2), "but not this: 0.7250, 0.6750")

    def test_which_way(self):
        """X turns a notch clockwise, Y counterclockwise (PhobGCC 0.31)."""
        self.assertEqual(c.advice(66, 75, 2), "It reads 0.6500, 0.7500; the target is 0.7000, 0.7000. Press X "
                                              "(clockwise).")
        self.assertTrue(c.advice(75, 66, 2).endswith("Press Y (counterclockwise)."))
        self.assertTrue(c.advice(2, 100, 0).endswith("Press Y (counterclockwise)."), "up, a hair to the right")
        self.assertTrue(c.advice(-2, 100, 0).endswith("Press X (clockwise)."))
        self.assertTrue(c.advice(-75, -66, 10).endswith("Press Y (counterclockwise)."), "down-left, too low")

    def test_short_of_the_rim_and_in_between(self):
        self.assertEqual(c.advice(40, 40, 2), "It reads 0.5000, 0.5000: push the stick all the way into the notch.")
        self.assertEqual(c.advice(92, 38, 3), "It reads 0.9125, 0.3750. Put it where you want it, then press A.")


class FollowTest(unittest.TestCase):
    def run_through(self, f, pads):
        hints = []
        for p in pads:
            f.update(p)
            hints.append(c.hint(f, p))
        return hints

    def test_stick_calibration(self):
        f = c.Follow()
        self.assertIn("Not calibrating", c.hint(f, pad()))
        up, upright, right = (0, 100), (71, 71), (100, 0)
        hints = self.run_through(f, [
            pad(AXYL),                                   # starts
            pad(),                                       # the guide (C-stick) at the center
            pad(c.A),                                    # measured
            pad(cstick=up), pad(c.A, stick=up, cstick=up),
            pad(c.A),                                    # the center again
            pad(cstick=(92, 38)),                        # an in-between notch
            pad(cstick=upright),                         # then a second notch in a row: adjusting
            pad(stick=(66, 75), cstick=upright),
            pad(stick=(71, 71), cstick=upright),
            pad(c.A, stick=right, cstick=right),
            pad(),                                       # back to the center: saved
        ])
        self.assertEqual(hints[1], "Measuring. The C-stick is centered: let go of the stick and press A.")
        self.assertEqual(hints[3], "Measuring. The C-stick points up: hold the stick in that notch and press A.")
        self.assertIn("points up-right/right, an in-between notch", hints[6])
        self.assertEqual(hints[7], "Adjusting the up-right notch: hold the stick in it. It reads 0.0000, 0.0000: "
                                   "push the stick all the way into the notch.")
        self.assertTrue(hints[8].endswith("Press X (clockwise)."))
        self.assertTrue(hints[9].endswith("on target. Press A for the next notch."))
        self.assertIn("Adjusting the right notch", hints[10])
        self.assertTrue(hints[11].startswith("Saved"))
        self.assertTrue(f.saved and f.stick is None)

    def test_c_stick_calibration_swaps_the_roles(self):
        f = c.Follow()
        hints = self.run_through(f, [pad(AXYR), pad(), pad(stick=(0, -100)), pad(stick=(-71, -71)),
                                     pad(stick=(-71, -71), cstick=(-71, -71))])
        self.assertEqual(hints[1], "Measuring. The stick is centered: let go of the C-stick and press A.")
        self.assertEqual(hints[2], "Measuring. The stick points down: hold the C-stick in that notch and press A.")
        self.assertTrue(hints[4].startswith("Adjusting the down-left notch: hold the C-stick in it. It reads "
                                            "-0.7000, -0.7000, on target"))

    def test_start_skips_to_adjusting(self):
        f = c.Follow()
        self.run_through(f, [pad(AXYL), pad(), pad(c.START)])
        self.assertTrue(f.adjusting)
        self.assertFalse(f.saved, "the guide hasn't left the center yet")
        self.run_through(f, [pad(cstick=(71, 71))])
        self.assertIn("Adjusting the up-right notch", c.hint(f, pad(cstick=(71, 71))))

    def test_unplugging_gives_up(self):
        f = c.Follow()
        self.run_through(f, [pad(AXYL), pad(cstick=(0, 100))])
        f.update(None)
        self.assertIsNone(f.stick)
        self.assertIn("Not calibrating", c.hint(f, pad()))

    def test_still_in_safe_mode(self):
        f = c.Follow()
        hints = self.run_through(f, [pad(AXYL), pad(), pad(c.A), pad(), pad(c.A), pad()])
        self.assertIn("Safe Mode", hints[-1], "two presses and the guide never moved")


class StatusTest(unittest.TestCase):
    def test_lines(self):
        self.assertEqual(c.status_text(None, {}, None), "Looking for the GameCube adapter...")
        self.assertTrue(c.status_text(False, {}, None).startswith("No GameCube adapter found."))
        busy = c.status_text(False, {}, None, "GC adapter: WUP-028 attached but could not be opened: busy")
        self.assertIn("If Dolphin or the game is open, close it", busy)
        self.assertIn("\nGC adapter: WUP-028 attached but could not be opened: busy", busy)
        self.assertEqual(c.status_text(True, {1: None}, None), "Adapter found. Plug a controller into any of its ports.")
        pads = {1: None, 2: pad(), 3: pad()}
        self.assertEqual(c.status_text(True, pads, 2), "Port 2: wired controller. Also on port 3: press a button on "
                                                      "one to show it.")
        self.assertIn("origin looks off", c.status_text(True, {1: pad(origin=200)}, 1))
        self.assertEqual(c.status_text(None, {}, None, ended="the game (melee) was not found"),
                         "Can't read the adapter: the game (melee) was not found.")


def find_game():
    try:
        return play.find_melee(None)
    except SystemExit:
        return None


@unittest.skipIf(find_game() is None, "needs the built game")
class MonitorTest(unittest.TestCase):
    def test_the_game_reports_the_adapter(self):
        """The real melee --pad-monitor: with or without an adapter, an adapter line and all four ports."""
        p = subprocess.Popen([str(find_game()), "--pad-monitor"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             text=True)
        try:
            time.sleep(1.5)
        finally:
            p.terminate()
        out = p.communicate(timeout=10)[0]
        got = [c.parse(line) for line in out.splitlines()]
        self.assertIn("adapter", [g[0] for g in got if g], out[-2000:])
        self.assertEqual({g[1] for g in got if g and g[0] == "pad"}, {1, 2, 3, 4}, out[-2000:])


FAKE_MONITOR = textwrap.dedent("""
    import sys, time
    def say(*lines):
        for line in lines:
            print(line, flush=True)
        time.sleep(0.4)
    say("[    0.000] GC adapter: WUP-028 opened, raw 1000 Hz path active", "adapter open",
        "pad 1 none", "pad 2 wired 0000 128 128 128 128 30 30 0 0 0 0 0 0", "pad 3 none", "pad 4 none")
    say("pad 2 wired 0d40 128 128 128 128 30 30 0 0 0 0 0 0")             # A+X+Y+L
    say("pad 2 wired 0000 128 128 128 128 30 30 0 0 0 0 0 0")
    say("pad 2 wired 0000 128 128 128 228 30 30 0 0 0 100 0 0")           # the C-stick asks for up
    say("pad 2 wired 0000 128 128 199 199 30 30 0 0 71 71 0 0")           # then up-right: adjusting
    say("pad 2 wired 0000 194 203 199 199 30 30 66 75 71 71 0 0")
    say("pad 2 wired 0000 128 128 128 128 30 30 0 0 0 0 0 0")             # saved
""")

WINDOW_RUN = textwrap.dedent("""
    import sys, tkinter as tk
    from tkinter import ttk
    sys.path.insert(0, sys.argv[1])
    import controller
    w = controller.Window(tk, ttk, cmd=[sys.executable, sys.argv[2]])
    seen = []
    def look():
        for text in (w.status.cget("text"), w.hint.cget("text"), w.sticks[0][2].cget("text")):
            if text not in seen:
                seen.append(text)
                print("SEEN", text.replace(chr(10), " | "), flush=True)
        if w.ended:
            print("ENDED", w.proc.poll(), flush=True)
            w.close()
        else:
            w.top.after(20, look)
    look()
    w.top.after(15000, w.close)
    w.top.mainloop()
""")


@unittest.skipIf(importlib.util.find_spec("tkinter") is None or not (shutil.which("xvfb-run") or os.name == "nt"),
                 "needs tkinter, and xvfb-run off Windows")
class WindowTest(unittest.TestCase):
    def test_a_calibration_from_a_fake_monitor(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake_monitor.py"
            fake.write_text(FAKE_MONITOR)
            cmd = [sys.executable, "-c", WINDOW_RUN, str(AGENT), str(fake)]
            r = subprocess.run((["xvfb-run", "-a"] if os.name != "nt" else []) + cmd, capture_output=True,
                               text=True, timeout=60)
        out = r.stdout
        self.assertIn("SEEN Port 2: wired controller.", out, r.stderr[-2000:])
        self.assertIn("SEEN Measuring. The C-stick points up: hold the stick in that notch and press A.", out)
        self.assertIn("SEEN Adjusting the up-right notch: hold the stick in it. It reads 0.6500, 0.7500; the target "
                      "is 0.7000, 0.7000. Press X (clockwise).", out)
        self.assertIn("SEEN 0.6500, 0.7500 | raw 194, 203  origin 128, 128", out)
        self.assertIn("SEEN Saved: the controller uses its new calibration now.", out)
        self.assertIn("SEEN Can't read the adapter: it stopped (exit code 0).", out)
        self.assertIn("ENDED 0", out)


if __name__ == "__main__":
    unittest.main()
