"""0.15.120 (point 80.3, a test with a local model): Check answered 'OK — no issues' on a project whose model files were written but
never loaded (the database was empty). Now a model file never loaded, or changed since its last Load, is a warning of the Check
(text and JSON), with the file to load."""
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


class CheckSaysWhatIsNotLoaded(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-unloaded-"))
        self.env = {k: v for k, v in os.environ.items() if k not in ("OPENPNID_ACTOR", "P15_ACTOR")}
        self.env.update(PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.cli("new", "demo", "--code", "15P-DRY", "--name", "Drying demo", cwd=self.tmp)
        self.root = self.tmp / "demo"
        self.cli("init")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cli(self, *args, cwd=None):
        return subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or self.root, env=self.env, capture_output=True,
                              text=True, encoding="utf-8", timeout=300)

    def test_new_project_is_ok_then_a_file_written_by_hand(self):
        self.assertIn("OK — no issues", self.cli("check").stdout)
        for name, params in (("units_add", {"cells": [{"code": "30", "name": "Process"}], "units": [{"cell": "30", "code": "010", "name": "Drying"}]}),
                             ("equipment_add", {"unit": "30010", "name": "Feed tank"})):
            self.assertTrue(ops.run(self.root, name, params, actor="tester")["ok"])
        out = self.cli("check").stdout
        self.assertNotIn("model", out.split("OK")[0])                    # the operations load what they save

        pfd = self.root / "03_schematics/pfd/pfd_model.json"
        data = json.loads(pfd.read_text(encoding="utf-8"))
        data["equipment"].append({"name": "Product tank", "unit": "30010", "sub": [{"class": "TK", "name": "Product tank"}]})
        pfd.write_text(json.dumps(data, indent=2), encoding="utf-8")          # an AI that edits the file by hand
        ctrl = self.root / "03_schematics/ctrl/ctrl_model.json"
        ctrl.write_text(json.dumps({"alarms": []}), encoding="utf-8")         # a model written and never loaded
        r = self.cli("check")
        self.assertNotIn("OK — no issues", r.stdout)
        self.assertIn("warn: the PFD model changed since its last Load: the Check sees the database, not the file — Load it first "
                      "(03_schematics/pfd/pfd_model.json)", r.stdout)
        self.assertIn("warn: the ctrl model was never loaded: the Check sees only the database — Load it first (03_schematics/ctrl/ctrl_model.json)", r.stdout)
        issues = json.loads(self.cli("check", "--json").stdout)["issues"]
        self.assertTrue(any(i["severity"] == "warning" and "never loaded" in i["message"] for i in issues))
        res = ops.run(self.root, "check", {}, actor="ai:test")
        self.assertTrue(any("changed since its last Load" in (i.get("message") or "") for i in res["data"].get("issues", [])), res)

        self.assertEqual(self.cli("load", "03_schematics/pfd/pfd_model.json").returncode, 0)
        self.assertNotIn("PFD model", self.cli("check").stdout)


if __name__ == "__main__":
    unittest.main()
