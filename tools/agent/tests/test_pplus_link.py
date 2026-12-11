"""pplus_link.py: finding Brawl Online's files, the throwaway user folder, the Dolphin command line
and the harness client (against a fake harness server). No Dolphin needed."""

import configparser
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import pplus_link as L  # noqa: E402
from fake_harness import FakeHarness  # noqa: E402


def touch(p, text="x"):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


class FindInstallTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp))

    def settings(self, bo, data):
        touch(bo / "Settings", json.dumps(data))

    def test_linux_defaults_from_the_launcher(self):
        bo = self.tmp / "cfg" / "Brawl Online"
        self.settings(bo, {"settings": {"isoPath": "/discs/brawl.iso"}, "modBuilds": [
            {"name": "Super Smash Bros. Brawl (USA)", "sdPath": None},
            {"name": "Project+ v3.2.1", "sdPath": "/cards/sd.raw", "launcherPath": "/boot/PP.dol",
             "discPath": "/other.iso"}]})
        touch(bo / "netplay" / "pplus" / "pplus.json", json.dumps({"version": "v3.2.1"}))
        inst = L.find_install({}, environ={"XDG_CONFIG_HOME": str(self.tmp / "cfg")}, windows=False)
        self.assertEqual(inst.dolphin, bo / "netplay" / "usr" / "bin" / "project-plus-dolphin")
        self.assertEqual(inst.card, Path("/cards/sd.raw"))
        self.assertEqual(inst.boot, Path("/boot/PP.dol"))
        self.assertEqual(inst.disc, Path("/discs/brawl.iso"))  # the launcher's disc setting first
        self.assertEqual(inst.user, bo / "netplay" / "User")
        self.assertEqual(inst.pplus_version, "v3.2.1")

    def test_windows_layout_moved_game_files_and_overrides(self):
        appdata = self.tmp / "Roaming"
        self.settings(appdata / "Brawl Online", {"settings": {"gameFilesFolder": str(self.tmp / "D")}})
        inst = L.find_install({}, environ={"APPDATA": str(appdata)}, windows=True)
        self.assertEqual(inst.dolphin, self.tmp / "D" / "Dolphin.exe")
        self.assertEqual(inst.card, self.tmp / "D" / "User" / "Wii" / "sd.raw")
        self.assertEqual(inst.boot, self.tmp / "D" / "User" / "Launcher" / "Project+ Netplay Launcher.dol")
        self.assertIsNone(inst.disc)
        env = {"APPDATA": str(appdata), "PPO_DOLPHIN_PATH": "C:/dev/Dolphin.exe"}
        self.assertEqual(L.find_install({}, environ=env, windows=True).dolphin, Path("C:/dev/Dolphin.exe"))
        saved = {"dolphin": "/mine/dolphin", "iso": "/mine/brawl.iso"}
        inst = L.find_install(saved, environ=env, windows=True)
        self.assertEqual((inst.dolphin, inst.disc), (Path("/mine/dolphin"), Path("/mine/brawl.iso")))

    def test_no_launcher_settings_still_gives_default_paths(self):
        inst = L.find_install({}, environ={}, home=self.tmp, windows=False)
        self.assertEqual(inst.dolphin, self.tmp / ".config" / "Brawl Online" / "netplay" / "usr" / "bin"
                         / "project-plus-dolphin")
        self.assertIn("Brawl Online's Dolphin", L.check_install(inst))

    def test_check_install_names_the_first_missing_file(self):
        files = {k: touch(self.tmp / k) for k in ("dolphin", "card", "boot", "disc")}
        inst = L.Install(files["dolphin"], self.tmp, files["card"], files["boot"], files["disc"], None)
        self.assertIsNone(L.check_install(inst))
        self.assertIn("--iso", L.check_install(inst._replace(disc=None)))
        self.assertIn("P+'s SD card", L.check_install(inst._replace(card=self.tmp / "nope")))


class UserFolderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp))
        src = self.tmp / "User"
        touch(src / "Config" / "Dolphin.ini", "[Core]\n")
        touch(src / "Config" / "GCPadNew.ini",
              "[GCPad1]\nDevice = XInput2/0/Virtual core pointer\nButtons/A = `X`\n"
              "[GCPad2]\nDevice = XInput2/0/Virtual core pointer\nButtons/A = `Y`\n")
        touch(src / "Wii" / "title" / "00010000" / "52534245" / "data" / "save.bin")
        touch(src / "Wii" / "sd.raw", "the original card")
        touch(src / "Online" / "user.json", '{"secret": 1}')
        self.card = touch(self.tmp / "card.raw", "P+ card")
        self.inst = L.Install(self.tmp / "dolphin", src, self.card, self.tmp / "boot.dol",
                              self.tmp / "brawl.iso", None)

    def test_copies_config_and_nand_never_online_and_clones_the_card(self):
        run, user, how = L.make_user(self.inst, self.tmp / "runs")
        self.assertTrue((user / "Wii" / "title" / "00010000" / "52534245" / "data" / "save.bin").is_file())
        self.assertFalse((user / "Online").exists())
        self.assertEqual((user / "Wii" / "sd.raw").read_text(), "P+ card")  # the launcher's P+ card
        self.assertIn(how, ("reflink", "copy"))
        (user / "Wii" / "sd.raw").write_text("written by the game")
        self.assertEqual(self.card.read_text(), "P+ card")  # the original is untouched
        ini = configparser.ConfigParser(interpolation=None)
        ini.optionxform = str
        ini.read(user / "Config" / "GCPadNew.ini")
        self.assertEqual(ini["GCPad1"]["Buttons/A"], "`X`")  # the player's own pad stays
        self.assertEqual(dict(ini["GCPad2"]), {"Device": "Harness/0/None"})
        self.assertEqual(dict(ini["GCPad4"]), {"Device": "Harness/0/None"})
        self.assertEqual(run.parent, self.tmp / "runs")

    def test_stale_runs_are_removed(self):
        root = self.tmp / "runs"
        dead = root / "pplus-dead"
        touch(dead / "dolphin.pid", "999999999")
        live = root / "pplus-live"
        touch(live / "dolphin.pid", str(os.getpid()))
        L.make_user(self.inst, root)
        self.assertFalse(dead.exists())
        self.assertTrue(live.exists())

    def test_dolphin_command(self):
        user = self.tmp / "u"
        cmd = L.dolphin_command(self.inst, user, 4242)
        self.assertEqual(cmd[:4], [str(self.inst.dolphin), "-u", str(user), "-b"])
        self.assertEqual(cmd[cmd.index("-e") + 1], str(self.inst.boot))
        self.assertEqual(cmd[-2:], ["--harness-port", "4242"])
        cfg = [cmd[i + 1] for i, a in enumerate(cmd) if a == "-C"]
        self.assertIn(f"Dolphin.Core.DefaultISO={self.inst.disc}", cfg)
        self.assertIn(f"Dolphin.General.WiiSDCardPath={user / 'Wii' / 'sd.raw'}", cfg)
        self.assertIn("Dolphin.Core.SIDevice1=6", cfg)
        self.assertIn("Dolphin.Online.SaveReplays=False", cfg)
        self.assertNotIn("Dolphin.Core.SIDevice0=6", cfg)  # P1 stays the player's own
        self.assertNotIn("-b", L.dolphin_command(self.inst, user, 1, batch=False))
        with self.assertRaises(ValueError):
            L.dolphin_command(self.inst._replace(disc=Path("/a=b/brawl.iso")), user, 1)


class HarnessClientTest(unittest.TestCase):
    def serve(self, **kw):
        fake = FakeHarness(**kw)
        self.addCleanup(fake.close)
        return fake

    def test_ping_batch_and_reads(self):
        fake = self.serve()
        fake.write(0x80001000, bytes(range(16)))
        h = L.Harness(fake.port, timeout=5)
        self.addCleanup(h.close)
        self.assertEqual(h.read_mem(0x80001004, 4), bytes([4, 5, 6, 7]))
        blocks, rest = h.read_many([(0x80001000, 2), (0x8000100E, 2)],
                                   then=[("pad_set", L.pad_args(1, ["A"], main=(300, -5)))])
        self.assertEqual(blocks, [b"\x00\x01", b"\x0e\x0f"])
        self.assertEqual(rest, [{}])
        self.assertEqual(fake.pads[1]["main"], [255, 0])
        self.assertEqual(fake.pads[1]["buttons"], ["A"])
        cmds = [r["cmd"] for r in fake.log]
        self.assertEqual(cmds[0], "ping")
        ids = [r["id"] for r in fake.log]
        self.assertEqual(ids, sorted(set(ids)))

    def test_errors_keep_the_stream_in_step(self):
        fake = self.serve()
        fake.write(0x80000000, b"\x01\x02")
        h = L.Harness(fake.port, timeout=5)
        self.addCleanup(h.close)
        with self.assertRaisesRegex(L.HarnessError, "read_mem: unmapped"):
            h.batch([("read_mem", {"addr": 0x90000000, "len": 4}), ("status", {})])
        self.assertEqual(h.read_mem(0x80000000, 2), b"\x01\x02")

    def test_other_protocol_versions_are_refused(self):
        fake = self.serve(version=2)
        with self.assertRaisesRegex(L.HarnessError, "protocol 2"):
            L.Harness(fake.port, timeout=5)

    def test_a_second_client_is_told_so(self):
        fake = self.serve(refuse=True)
        with self.assertRaisesRegex(L.HarnessError, "already connected"):
            L.Harness(fake.port, timeout=5)

    def test_connect_retries_until_the_server_listens(self):
        port = L.free_port()
        box = {}

        def later():
            time.sleep(0.6)
            box["fake"] = FakeHarness()
        # The fake binds its own port; point the client at it once it exists.
        t = threading.Thread(target=later)
        t.start()
        with self.assertRaisesRegex(L.HarnessError, "no harness"):
            L.Harness(port, timeout=0.3)
        t.join()
        self.addCleanup(box["fake"].close)
        h = L.Harness(box["fake"].port, timeout=5)
        h.close()

    def test_pad_args_validate(self):
        self.assertEqual(L.pad_args(0), {"port": 0, "buttons": [], "main": [128, 128], "c": [128, 128],
                                         "l": 0, "r": 0})
        with self.assertRaises(ValueError):
            L.pad_args(0, ["JUMP"])


class CalibrationTest(unittest.TestCase):
    # The offsets found live for Melee magnitudes 0..80 (closest P+ value to m/80, PPLUS.md).
    MEASURED = [0] * 23 + [28, 29, 30, 31, 33, 34, 35, 36, 38, 39, 40, 41, 42, 44, 45, 46, 47, 48, 50,
                           51, 52, 53, 54, 56, 57, 58, 59, 61, 62, 63, 64, 65, 67, 68, 69, 70, 71, 73,
                           74, 75, 76, 77, 79, 80, 81, 82, 84, 85, 86, 87, 88, 90, 91, 92, 93, 94, 96, 97]

    def test_melee_stick_matches_the_measured_table_both_ways(self):
        for m, offset in enumerate(self.MEASURED):
            self.assertEqual(L.melee_stick(m), 128 + offset, m)
            self.assertEqual(L.melee_stick(-m), 128 - offset, m)
        self.assertEqual(L.melee_stick(200), 225)

    def test_melee_trigger_shields_where_slippi_ai_means_it(self):
        self.assertEqual([L.melee_trigger(m) for m in (0, 42, 43, 44, 45, 100, 140)], [0, 0, 45, 45, 45, 100, 140])


if __name__ == "__main__":
    unittest.main()
