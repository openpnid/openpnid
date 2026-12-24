"""0.15.120 (point 80.1, a test with a local model): an AI that runs `openpnid do` in a terminal without saying who it is counted as
the person — its values were not proposed, its deletes were carried out without approval. Now an operation that removes something,
asked by a program (no terminal of a person) with neither --actor nor OPENPNID_ACTOR, is refused and changes nothing; with
OPENPNID_ACTOR=ai:<name> it becomes a request; --actor of a person and --preview are as before. The install guides, the guide for an
AI and the help say how to set it, PowerShell too."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
from openpnid import ops   # noqa: E402
from openpnid.ops.guide import guide_text   # noqa: E402


class DestructiveWithoutActor(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-actor-"))
        self.cli("new", "demo", "--code", "15P-DRY", "--name", "Drying demo", cwd=self.tmp)
        self.root = self.tmp / "demo"
        self.cli("init")
        for name, params in (("units_add", {"cells": [{"code": "30", "name": "Process"}], "units": [{"cell": "30", "code": "010", "name": "Drying"}]}),
                             ("equipment_add", {"unit": "30010", "name": "Feed tank"}),
                             ("item_add", {"equipment": 1, "class": "TK", "name": "Feed tank"})):
            r = ops.run(self.root, name, params, actor="tester")
            self.assertTrue(r["ok"], r)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cli(self, *args, cwd=None, env_actor=None):
        env = {k: v for k, v in os.environ.items() if k not in ("OPENPNID_ACTOR", "P15_ACTOR")}
        env.update(PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        if env_actor:
            env["OPENPNID_ACTOR"] = env_actor
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or self.root, env=env, capture_output=True, text=True,
                           encoding="utf-8", stdin=subprocess.DEVNULL, timeout=300)
        return r

    def model(self) -> str:
        return (self.root / "03_schematics/pfd/pfd_model.json").read_text(encoding="utf-8")

    def test_refused_without_actor_and_nothing_changes(self):
        before = self.model()
        r = self.cli("do", "delete", "target=equipment:1")
        self.assertEqual(r.returncode, 1)
        res = json.loads(r.stdout)
        self.assertFalse(res["ok"])
        self.assertEqual(res["error"]["code"], "actor_missing")
        self.assertIn("OPENPNID_ACTOR=ai:", res["error"]["message"])
        self.assertIn("Nothing was changed", res["error"]["message"])
        self.assertEqual(self.model(), before)

    def test_preview_and_writing_operations_are_as_before(self):
        prev = json.loads(self.cli("do", "delete", "target=equipment:1", "--preview").stdout)
        self.assertTrue(prev["ok"], prev)
        add = json.loads(self.cli("do", "equipment_add", "unit=30010", "name=Second tank").stdout)
        self.assertTrue(add["ok"], add)

    def test_an_ai_named_in_the_environment_makes_a_request(self):
        res = json.loads(self.cli("do", "delete", "target=equipment:1", env_actor="ai:local").stdout)
        self.assertTrue(res.get("needs_approval"), res)
        self.assertIn("Feed tank", self.model())

    def test_a_person_named_with_actor_deletes(self):
        res = json.loads(self.cli("do", "delete", "target=equipment:1", "--actor", "tester").stdout)
        self.assertTrue(res["ok"], res)
        self.assertFalse(res.get("needs_approval"))


class TheGuidesSayIt(unittest.TestCase):
    def test_install_guides_guide_and_help(self):
        sh, ps = 'export OPENPNID_ACTOR="ai:<your name>"', '$env:OPENPNID_ACTOR = "ai:<your name>"'
        for f in ("INSTALL_AI.md", "INSTALL_AI_short.md", "openpnid/help/en/005-installation.md"):
            text = (REPO / f).read_text(encoding="utf-8")
            self.assertIn(sh, text, f)
            self.assertIn(ps, text, f)
        g = guide_text()
        self.assertIn(sh, g)
        self.assertIn(ps, g)
        self.assertIn("actor_missing", g)
        self.assertIn("actor_missing", (REPO / "openpnid/help/en/23-ai.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
