"""play.py's discovery of the game, Phillip and the disc, in both layouts.

The Windows download is a folder with melee.exe at the top, the agent tools
in ai-melee/ and Phillip extracted next to them (GitHub's "Download ZIP"
names it phillip-master). A checkout has build/melee and ../phillip. Runs
play.py's helpers from a copy of the tools placed in each layout.
"""

import argparse
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
AGENT = HERE.parent

PROBE = r"""
import json, os, sys
sys.path.insert(0, sys.argv[1])
import play
out = {"melee": str(play.find_melee(None)),
       "phillip": str(play.find_phillip(None, "FalconFalconBF")),
       "disc": str(play.find_disc(None, play.load_settings()))}
print(json.dumps(out))
"""


def copy_tools(dst):
    dst.mkdir(parents=True)
    for f in AGENT.glob("*.py"):
        shutil.copy(f, dst / f.name)


def make_phillip(d):
    (d / "agents" / "FalconFalconBF").mkdir(parents=True)
    (d / "agents" / "FalconFalconBF" / "params").write_text('{"char": "falcon"}')


class PlayDiscoveryTest(unittest.TestCase):
    def assertSamePath(self, got, want):
        """The same file (Windows' temp folder has two spellings: RUNNER~1 and runneradmin)."""
        self.assertEqual(Path(got).resolve(), Path(want).resolve())

    def probe(self, tools, env_disc=None):
        env = {k: v for k, v in os.environ.items() if k != "MELEE_DISC"}
        if env_disc:
            env["MELEE_DISC"] = env_disc
        r = subprocess.run([sys.executable, "-c", PROBE, str(tools)], capture_output=True, text=True,
                           env=env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_windows_bundle_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "AI-Melee"
            copy_tools(bundle / "ai-melee")
            (bundle / "game").mkdir()
            (bundle / "game" / "melee.exe").write_bytes(b"MZ")
            (bundle / "melee.exe").write_bytes(b"MZ")  # left over from an older zip: game\ wins
            make_phillip(bundle / "phillip-master")
            disc = Path(tmp) / "Melee.iso"
            disc.write_bytes(b"\0")
            (bundle / "ai-melee" / "settings.json").write_text(json.dumps({"disc": str(disc)}))
            got = self.probe(bundle / "ai-melee")
            self.assertSamePath(got["melee"], bundle / "game" / "melee.exe")
            self.assertSamePath(got["phillip"], bundle / "phillip-master")
            self.assertSamePath(got["disc"], disc)  # remembered from last time

    def test_phillip_extracted_with_extract_all(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "AI-Melee"
            copy_tools(bundle / "ai-melee")
            (bundle / "melee.exe").write_bytes(b"MZ")
            make_phillip(bundle / "phillip-master" / "phillip-master")
            disc = Path(tmp) / "Melee.iso"
            disc.write_bytes(b"\0")
            got = self.probe(bundle / "ai-melee", env_disc=str(disc))
            self.assertSamePath(got["phillip"], bundle / "phillip-master" / "phillip-master")

    def test_checkout_layout_and_disc_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "ai-melee"
            copy_tools(repo / "tools" / "agent")
            (repo / "build").mkdir()
            (repo / "build" / "melee").write_bytes(b"\x7fELF")
            make_phillip(Path(tmp) / "phillip")
            saved = Path(tmp) / "saved.iso"
            saved.write_bytes(b"\0")
            env = Path(tmp) / "env.iso"
            env.write_bytes(b"\0")
            (repo / "tools" / "agent" / "settings.json").write_text(json.dumps({"disc": str(saved)}))
            got = self.probe(repo / "tools" / "agent", env_disc=str(env))
            self.assertSamePath(got["melee"], repo / "build" / "melee")
            self.assertSamePath(got["phillip"], Path(tmp) / "phillip")
            self.assertSamePath(got["disc"], env)  # MELEE_DISC beats the remembered one

    def test_missing_phillip_says_where_to_get_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "AI-Melee"
            copy_tools(bundle / "ai-melee")
            (bundle / "melee.exe").write_bytes(b"MZ")
            r = subprocess.run([sys.executable, "-c",
                                "import sys; sys.path.insert(0, sys.argv[1]); import play; "
                                "play.find_phillip(None, 'FalconFalconBF')", str(bundle / "ai-melee")],
                               capture_output=True, text=True, timeout=30)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("github.com/vladfi1/phillip", r.stderr)
            self.assertIn("Download ZIP", r.stderr)


class PhillipDownloadTest(unittest.TestCase):
    def test_downloads_phillip_once_when_missing(self):
        """No Phillip anywhere: play.py extracts GitHub's zip of it into ai-melee/phillip, once."""
        sys.path.insert(0, str(AGENT))
        import play

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("phillip-114aea4/agents/FalconFalconBF/params", '{"char": "falcon"}')
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp) / "AI-Melee" / "ai-melee"
            here.mkdir(parents=True)
            with mock.patch.object(play, "HERE", here), mock.patch.object(play, "BUNDLE", here.parent), \
                    mock.patch.object(play, "ROOT", Path(tmp) / "repo"), \
                    mock.patch("urllib.request.urlopen", return_value=io.BytesIO(buf.getvalue())) as get, \
                    contextlib.redirect_stdout(io.StringIO()):
                for _ in range(2):
                    self.assertEqual(play.find_phillip(None, "FalconFalconBF", download=True), here / "phillip")
            get.assert_called_once()
            self.assertEqual([p.name for p in here.iterdir()], ["phillip"])  # nothing half-done left


class SuperviseTest(unittest.TestCase):
    """play.supervise with stand-in processes: the game and the agent are python one-liners."""

    def setUp(self):
        sys.path.insert(0, str(AGENT))
        import play
        self.play = play
        self.logs = []
        self.started = 0

    def proc(self, seconds, code=0):
        return subprocess.Popen([sys.executable, "-c", f"import sys, time; time.sleep({seconds}); sys.exit({code})"])

    def agents(self, *specs):
        """start_agent for supervise: each call starts the next (seconds, code) stand-in."""
        def start():
            self.started += 1
            return self.proc(*specs[min(self.started - 1, len(specs) - 1)])
        return start

    def supervise(self, game, start, **kw):
        t = time.monotonic()
        code = self.play.supervise(game, start, log=self.logs.append, restart_delay=0.05, **kw)
        return code, time.monotonic() - t

    def test_her_agent_leaving_first_means_the_game_is_closing(self):
        code, took = self.supervise(self.proc(1.5), self.agents((0.3, 0)), gomi=True)
        self.assertEqual((code, self.started), (0, 1), "never restarted")
        self.assertLess(took, 4)
        self.assertFalse(any("restarting" in m or "finishing her thoughts" in m for m in self.logs), self.logs)

    def test_a_crash_is_restarted(self):
        code, _ = self.supervise(self.proc(1.5), self.agents((0.2, 1), (5, 0)), gomi=True)
        self.assertEqual(self.started, 2)
        self.assertIn("play: agent exited (1); restarting it", self.logs)

    def test_without_gomi_any_exit_is_restarted_until_it_gives_up(self):
        self.supervise(self.proc(4), self.agents((0.05, 0)))
        self.assertEqual(self.started, 6, "the first and 5 restarts")
        self.assertIn("play: the agent keeps dying; the game carries on without it", self.logs)

    def test_waits_for_her_to_finish_her_thoughts(self):
        code, took = self.supervise(self.proc(0.3), self.agents((1.5, 0)), gomi=True)
        self.assertIn("play: Gomihyu is finishing her thoughts about the session...", self.logs)
        self.assertGreater(took, 1.2, "waited for her")
        self.assertLess(took, 4)

    def test_but_not_forever(self):
        code, took = self.supervise(self.proc(0.3), self.agents((60, 0)), gomi=True, wrap_up=0.5)
        self.assertLess(took, 5, "stopped after the wrap-up time")


class ProjectPlusTest(unittest.TestCase):
    def test_the_agent_runs_in_slippi_ais_python(self):
        sys.path.insert(0, str(AGENT))
        import play
        import pplus_agent

        cmd = play.pplus_command("/env/bin/python", "/w/medium-v2", "fox")
        self.assertEqual(cmd[0], "/env/bin/python")
        self.assertEqual(Path(cmd[2]).name, "pplus_agent.py")
        self.assertEqual(cmd[3:], ["--model", "/w/medium-v2", "--character", "fox"])
        self.assertEqual(set(play.PPLUS_CHARACTERS), {*pplus_agent.AI_CHARACTERS, "random"})


    def test_the_trained_p_plus_models_play_first(self):
        sys.path.insert(0, str(AGENT))
        import play

        def args(**kw):
            return argparse.Namespace(**{"slippi_model": None, "gomi": False, "character": None, **kw})

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(play, "ensure_slippi_model",
                                                                     lambda m: Path(m or "medium-v2")):
            env, gomi = {"GOMI_DIR": tmp}, Path(tmp)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(play.pplus_model(args(gomi=True), env), (Path("medium-v2"), "random"))
                (gomi / "pplus").mkdir()
                (gomi / "pplus" / "model").write_bytes(b"x")
                self.assertEqual(play.pplus_model(args(character="fox"), env), (gomi / "pplus" / "model", "fox"))
                self.assertEqual(play.pplus_model(args(gomi=True), env), (gomi / "pplus" / "model", "random"))
                (gomi / "falco-pplus").mkdir()
                (gomi / "falco-pplus" / "model").write_bytes(b"x")
                self.assertEqual(play.pplus_model(args(gomi=True, character="fox"), env),
                                 (gomi / "falco-pplus" / "model", "falco"))
                self.assertEqual(play.pplus_model(args(gomi=True, slippi_model="/m/x"), env), (Path("/m/x"), "random"))

class SlippiRequirementsTest(unittest.TestCase):
    def test_nothing_that_needs_git(self):
        """A git+ requirement needs Git installed, which Windows doesn't come with: uv fails ("Git
        executable not found") and the newer Phillip is never set up there. GitHub's zip of the
        commit installs the same files without it."""
        lines = [ln.strip() for ln in (AGENT / "slippi-requirements.txt").read_text().splitlines()]
        reqs = [ln for ln in lines if ln and not ln.startswith("#")]
        self.assertFalse([ln for ln in reqs if "git+" in ln])
        slippi = next(ln for ln in reqs if ln.startswith("slippi-ai"))
        self.assertRegex(slippi, r"^slippi-ai @ https://github\.com/vladfi1/slippi-ai/archive/[0-9a-f]{40}\.zip$")


class SlippiModelTest(unittest.TestCase):
    def test_only_the_real_medium_v2(self):
        """A dead link served a 200 HTML page, which was saved as the model and never fetched
        again. A saved page is fetched again, and only the pinned file is kept."""
        sys.path.insert(0, str(AGENT))
        import play
        good, page = b"\x80\x04model", b"<!DOCTYPE html>"
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(play, "HERE", Path(tmp)), \
                mock.patch.object(play, "MEDIUM_V2_SHA256", hashlib.sha256(good).hexdigest()), \
                mock.patch("urllib.request.urlopen") as urlopen, \
                contextlib.redirect_stdout(io.StringIO()):
            path = Path(tmp) / "weights" / "slippi" / "medium-v2"
            path.parent.mkdir(parents=True)
            path.write_bytes(page)
            urlopen.return_value = io.BytesIO(page)
            self.assertIsNone(play.ensure_slippi_model(None), "the page is refused")
            self.assertFalse(path.with_suffix(".part").exists())
            urlopen.return_value = io.BytesIO(good)
            self.assertEqual(play.ensure_slippi_model(None), path)
            self.assertEqual(path.read_bytes(), good)


class CssCharsTest(unittest.TestCase):
    """MELEE_AGENT_CSS_CHARS: the characters the AI's door opens with."""

    def setUp(self):
        sys.path.insert(0, str(AGENT))
        import play
        import roster
        self.play, self.roster = play, roster

    # medium-v2's probe: Falcon, Fox, Luigi, Marth, Peach, Pikachu, Popo,
    # Jigglypuff, Samus, Yoshi, Sheik, Falco.
    MEDIUM_V2 = "model: medium-v2\ntype: rl, delay 21 frames, 12 characters: ...\n" \
                "ckinds: 0,2,7,9,12,13,14,15,16,17,19,20\nload: 3.0 s; ...\n"

    def test_model_and_roster_minus_sheik(self):
        with tempfile.TemporaryDirectory() as tmp:
            model = Path(tmp) / "medium-v2"
            model.write_bytes(b"")
            model.with_name("medium-v2.probe.txt").write_text(self.MEDIUM_V2)
            ckinds = self.play.probe_slippi(None, model)  # cached: nothing is run
            for a in ("FalconFalconBF", "delay0/FoxFD", "delay0/FalcoFD", "MarthFD0", "PeachFD", "SheikFD"):
                d = Path(tmp) / "phillip" / "agents" / a
                d.mkdir(parents=True)
                (d / "params").write_text("{}")
                (d / "snapshot").write_bytes(b"\0")
            chosen, _ = self.roster.choose(Path(tmp) / "phillip")
            classic = self.roster.entries(chosen)
        names = lambda css: sorted(self.roster.display(int(c)) for c in css.split(","))  # noqa: E731
        self.assertEqual(names(self.play.css_chars(ckinds, classic)), sorted([
            "Fox", "Falco", "Peach", "Jigglypuff", "Ice Climbers", "Captain Falcon", "Ganondorf",
            "Marth", "Roy", "Pikachu", "Luigi", "Samus", "Yoshi"]))
        self.assertEqual(names(self.play.css_chars(roster_ckinds=classic)), sorted([
            "Fox", "Falco", "Peach", "Captain Falcon", "Ganondorf", "Marth", "Roy"]))
        self.assertEqual(self.play.css_chars([0x13]), "")

    def test_gomi_status_without_ollama(self):
        with mock.patch.dict(os.environ, {"GOMI_OLLAMA_URL": "http://127.0.0.1:9/api/chat"}):
            self.assertIn("on her rules", self.play.gomi_status())
        self.assertEqual(sorted(self.play.GOMI_CKINDS), [0x02, 0x08, 0x14])  # Fox, Mario, Falco

    def test_old_probe_without_ckinds_is_redone(self):
        if os.name == "nt":
            self.skipTest("a shell script stands in for the slippi-env python")
        with tempfile.TemporaryDirectory() as tmp:
            model = Path(tmp) / "m"
            model.write_bytes(b"")
            model.with_name("m.probe.txt").write_text("model: m\ntype: rl\nload: 1 s\n")
            fake = Path(tmp) / "python"
            fake.write_text("#!/bin/sh\necho 'ckinds: 2'\n")
            fake.chmod(0o755)
            self.assertEqual(self.play.probe_slippi(fake, model), [2])

    def test_a_new_model_is_timed_again_and_old_timings_stay_quiet(self):
        with tempfile.TemporaryDirectory() as tmp:
            model, probed = Path(tmp) / "m", Path(tmp) / "m.probe.txt"
            model.write_bytes(b"")
            result = mock.Mock(returncode=0, stdout="type: rl\nckinds: 2\nload: 1 s; p99 9 ms\n")
            out = io.StringIO()
            with mock.patch.object(self.play.subprocess, "run", return_value=result) as run, \
                    contextlib.redirect_stdout(out):
                self.play.probe_slippi("python", model)
                self.play.probe_slippi("python", model)
                self.assertEqual(run.call_count, 1, "kept")
                self.assertEqual(out.getvalue().count("load:"), 1, "said when timed, not on later starts")
                self.assertEqual(out.getvalue().count("type:"), 2, "the launcher's line, every start")
                os.utime(probed, (1, 1))       # older than the model: another one is there now
                self.play.probe_slippi("python", model)
                self.assertEqual(run.call_count, 2)

    def test_quick_seats_a_character_the_ai_plays(self):
        def quick(**kw):
            return self.play.quick_env(argparse.Namespace(**{"gomi": True, "port": 2, "opponent": None, **kw}))
        self.assertEqual(quick(), {"MELEE_BOOT_SCENE": "vs", "MELEE_DEBUG_VS_CHARS": f"{0x14},{0x14}"})
        self.assertEqual(quick(opponent="fox", port=1)["MELEE_DEBUG_VS_CHARS"], f"{0x14},{0x02}")


if __name__ == "__main__":
    unittest.main()
