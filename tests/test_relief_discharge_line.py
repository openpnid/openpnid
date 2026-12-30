"""0.16.38 (issue #8, I-056): the rule relief-discharge-safe asked "no discharge_to" of a relief valve whose outlet is on a line (on the
pilot, a PSV discharging through a line to a tee at the pump suction). The line says where the valve discharges: the attribute is asked
only while the outlet is free (rule field unless_line). Built from nothing, so it runs in the public tree too."""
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
from openpnid import design_rules as drc   # noqa: E402
from openpnid import ops   # noqa: E402

RULE = "relief-discharge-safe"
VALVE = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]
TANK = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]


class ReliefDischargeLine(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-relief-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Relief", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        self.t = {n: self.ok("item_add", {"equipment": eq, "class": c, "name": n})["data"]["tag"] for c, n in (("TK", "Tank"), ("PSV", "Relief valve"))}
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        for s in pfd["equipment"][0]["sub"]:
            s["components"] = json.loads(json.dumps(TANK if s["class"] == "TK" else VALVE))
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cmd(self, *args, cwd=None):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, (args, r.stdout + r.stderr)
        return r.stdout

    def ok(self, name, params):
        r = ops.run(self.root, name, params, actor="engineer")
        assert r["ok"], (name, params, r)
        return r

    def findings(self):
        return [f for f in self.ok("review", {"rule": RULE})["data"]["findings"] if f["tag"] == self.t["Relief valve"]]

    def test_the_standard_rule_reads_the_outlet_line(self):
        rule = {r["id"]: r for r in drc.load()}[RULE]
        self.assertEqual(["outlet"], rule.get("unless_line"))

    def test_asked_while_the_outlet_is_free(self):
        got = self.findings()
        self.assertEqual(1, len(got), got)
        self.assertIn("discharge_to", got[0]["message"])

    def test_not_asked_when_the_outlet_has_a_line(self):
        self.ok("connect", {"from": f"{self.t['Relief valve']}:N2", "to": f"{self.t['Tank']}:N1"})
        self.cmd("load", "03_schematics/pid/piping_model.json")
        self.assertEqual([], self.findings())

    def test_a_line_on_the_inlet_only_does_not_count(self):
        self.ok("connect", {"from": f"{self.t['Tank']}:N2", "to": f"{self.t['Relief valve']}:N1"})
        self.cmd("load", "03_schematics/pid/piping_model.json")
        self.assertEqual(1, len(self.findings()))


if __name__ == "__main__":
    unittest.main()
