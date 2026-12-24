"""pplus_train.py: which P+ games and sides teach, and (with slippi-ai) the whole run on a synthetic .brep."""

import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_pplus_dataset import replay  # noqa: E402  (first: it skips both without numpy)
import gomi_train as gt  # noqa: E402
import pplus_dataset  # noqa: E402
import pplus_train  # noqa: E402


def row(md5, playable, damage=(80.0, 80.0), ok=True):
    return {"slp_md5": md5, "is_training": True, "data_ok": ok, "pplus": {"playable": list(playable)},
            "players": [{"character": 22, "damage_taken": d} for d in damage]}


class PickTest(unittest.TestCase):
    def test_games_and_sides(self):
        games = [row("a", (True, False)), row("b", (False, True)), row("c", (False, False)),
                 row("d", (True, True), damage=(10.0, 20.0)), row("e", (True, True), ok=False)]
        self.assertEqual([r["slp_md5"] for r in games if pplus_train.base_game(r)], ["a", "b"])
        self.assertEqual(pplus_train.playable_sides(games[:2]), {("a", 0), ("b", 1)})

    def test_no_falco_games_is_said_before_the_base_trains(self):
        """The launcher's first part is hours long, and only for her Falco."""
        def rows(char):
            owner = {"character": char, "damage_taken": 80.0, "netplay": {"code": "OWNR#1"}}
            return {"a": dict(row("a", (True, True)), valid=True, players=[owner, dict(owner, netplay={})])}
        for char, trained in ((1, False), (gt.FALCO, True)):
            with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out, \
                    mock.patch.object(pplus_dataset, "build", return_value=rows(char)), \
                    mock.patch.object(pplus_dataset, "summary", return_value=[]), \
                    mock.patch.object(pplus_train, "character_names", return_value="falco"), \
                    mock.patch.object(gt, "train") as train:
                self.assertEqual(pplus_train.run(tmp, tmp, falco_next=True), trained)
                self.assertEqual(train.called, trained)
                self.assertEqual("no P+ Falco games of yours" in out.getvalue(), not trained)


@unittest.skipUnless(os.environ.get("SLIPPI_BASE_MODEL") and importlib.util.find_spec("slippi_ai"),
                     "needs slippi-ai's environment and SLIPPI_BASE_MODEL (a slippi-ai network, e.g. medium-v2)")
class TrainTest(unittest.TestCase):
    """Synthetic P+ games, Falco vs Wolf and Fox vs Wolf: the P+ base learns Falco's and Fox's sides but
    not Wolf's (Fox's stand-in, not playable), then Gomi's Falco for P+ starts from it, and the saved
    model loads and steps in slippi_agent."""

    def test_base_then_falco(self):
        import slippi_agent

        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "replays").mkdir()
        (tmp / "replays" / "one.brep").write_bytes(replay(n=400))
        (tmp / "replays" / "two.brep").write_bytes(replay(n=400, ft=(0x06, 0x2C)))
        small = dict(MIN_STEPS=6, EPOCHS=0, EVAL_EVERY=3, EVAL_BATCHES=2, PROGRESS_EVERY_S=0)
        kept = []
        real = gt.train

        def train(*a, **kw):
            keep = kw["keep"]
            kw["keep"] = keep and (lambda r: kept.append((r.meta.p0.character, keep(r))) or keep(r))
            return real(*a, **kw)

        out = io.StringIO()
        with mock.patch.multiple(gt, **small), mock.patch.object(pplus_dataset, "MIN_FRAMES", 10), \
                contextlib.redirect_stdout(out):
            with mock.patch.object(gt, "train", train):
                self.assertTrue(pplus_train.run(tmp / "replays", tmp / "gomi", base=os.environ["SLIPPI_BASE_MODEL"]))
            self.assertTrue(pplus_train.run(tmp / "replays", tmp / "gomi", falco=True))
        said = out.getvalue()
        sys.stdout.write(said)
        self.assertEqual(sorted(kept), [(1, False), (1, False), (1, True), (22, True)], "not Wolf's sides")
        base = json.loads((tmp / "gomi" / "pplus" / "model.json").read_text())
        self.assertLess(base["loss"], base["base_loss"])
        self.assertIn("gomi-train: 1 P+ Falco games of the player in the most replays", said)
        info = json.loads((tmp / "gomi" / "falco-pplus" / "model.json").read_text())
        self.assertEqual((info["player"], info["base"]), ("OWNR#1", "model"))     # from the P+ base
        model = tmp / "gomi" / "falco-pplus" / "model"
        self.assertLess(slippi_agent.probe(model, 60, False), 1000.0)    # loads, plays Falco, steps


if __name__ == "__main__":
    unittest.main()
