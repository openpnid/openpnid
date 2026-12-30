"""0.16.35 (issue #23): a line left open by connect (nozzle → in-line object, the downstream end still to connect) is a normal step, not
an error of the Load. Up to 0.16.34 the next Load of the piping model said "SKIPPED — 1 record(s) with errors … ERROR: line 3 to: missing"
and the button Load looked failed; the message named the record by its position only. Now the Load says it as a warning with its ends
and in-line objects, and an error in a record of a plain line names the line by its number or its ends. Built from nothing."""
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


class OpenLineLoad(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-openline-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Open line", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        self.t = {c: self.ok("item_add", {"equipment": eq, "class": c, "name": n})["data"]["tag"] for c, n in (("TK", "Tank"), ("PU", "Pump"), ("XV", "Valve"))}
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        for s in pfd["equipment"][0]["sub"]:
            if s["class"] == "TK":
                s["components"] = [{"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]
            elif s["class"] == "PU":
                s["components"] = [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}]
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cmd(self, *args, cwd=None, ok=True):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True, encoding="utf-8")
        if ok:
            assert r.returncode == 0, (args, r.stdout + r.stderr)
        return r

    def ok(self, name, params):
        r = ops.run(self.root, name, params, actor="engineer")
        assert r["ok"], (name, params, r)
        return r

    def test_an_open_line_is_a_warning_of_the_load(self):
        r = self.ok("connect", {"from": f"{self.t['TK']}:N2", "to": self.t["XV"]})
        self.assertEqual("draft", r["data"]["action"])
        out = self.cmd("load", "03_schematics/pid/piping_model.json")
        text = out.stdout + out.stderr
        self.assertNotIn("SKIPPED", text)
        self.assertNotIn("to: missing", text)
        self.assertIn(f"open line from {self.t['TK']}:N2 through {self.t['XV']}", text)
        self.ok("connect", {"from": self.t["XV"], "to": f"{self.t['PU']}:N1"})                 # closed: a line with its number
        out = self.cmd("load", "03_schematics/pid/piping_model.json")
        self.assertNotIn("open line", out.stdout + out.stderr)

    def test_an_error_names_the_line_by_its_ends(self):
        f = self.root / "03_schematics" / "pid" / "piping_model.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"level": "PIPING", "lines": [{"from": f"{self.t['TK']}:N9", "to": f"{self.t['PU']}:N1", "service": "PROD"}]}, indent=2) + "\n",
                     encoding="utf-8")
        out = self.cmd("load", "03_schematics/pid/piping_model.json", ok=False)
        self.assertIn(f"line 1 ({self.t['TK']}:N9 → {self.t['PU']}:N1)", out.stdout + out.stderr)


if __name__ == "__main__":
    unittest.main()
