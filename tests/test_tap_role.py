"""0.16.34 (issue #5, I-053): a drain or flush valve mounted on a tap is not "perhaps in the line". The Check skipped the taps with role
drain / vent / sample, but mount made a tap without a role and had no way to give one, and flush was not a role the Check knew. Now mount
takes tap_role (drain, vent, sample, flush), on a plain line and on a line of a typical, and the Check accepts flush. Built from nothing."""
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

VALVE = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]


class TapRole(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-taprole-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Tap roles", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        self.t = {n: self.ok("item_add", {"equipment": eq, "class": c, "name": n})["data"]["tag"]
                  for c, n in (("TK", "Tank"), ("PU", "Pump"), ("HV", "Flush valve"), ("HV", "Drain valve"))}
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        for s in pfd["equipment"][0]["sub"]:
            if s["class"] == "TK":
                s["components"] = [dict(VALVE[1], name="N2")]
            elif s["class"] == "PU":
                s["components"] = [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}]
        pfd["typicals"] = [{"code": "EVAP_STAGE", "name": "Stage", "sub": [
            {"class": "TK", "role": "vessel", "name": "Vessel {n}", "components": [dict(VALVE[1], name="N2")]},
            {"class": "PU", "role": "pump", "name": "Pump {n}", "components": [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}]},
            {"class": "HV", "role": "flush_inlet", "name": "Flush {n}", "components": VALVE}]}]
        pfd["equipment"].append({"unit": "30010", "name": "Stage 1", "typical": "EVAP_STAGE", "n": 1})
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        self.ok("connect", {"from": f"{self.t['Tank']}:N2", "to": f"{self.t['Pump']}:N1"})
        self.ok("connect", {"from": "EVAP_STAGE.vessel:N2", "to": "EVAP_STAGE.pump:N1"})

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

    def check(self):
        return " ".join(i["message"] for i in self.ok("check", {})["data"]["issues"])

    def taps(self, typical=None):
        lines = json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))["lines"]
        return next(ln for ln in lines if (ln.get("typical") or None) == typical).get("taps") or []

    def test_flush_and_drain_on_a_plain_line(self):
        self.ok("mount", {"item": self.t["Flush valve"], "on": "L0001", "tap_role": "flush"})
        self.ok("mount", {"item": self.t["Drain valve"], "on": "L0001", "tap_role": "drain"})
        self.assertEqual(["flush", "drain"], [t.get("role") for t in self.taps()])
        self.assertNotIn("perhaps it belongs in the line", self.check())

    def test_without_a_role_the_check_still_asks(self):
        self.ok("mount", {"item": self.t["Flush valve"], "on": "L0001"})
        self.assertIn("perhaps it belongs in the line", self.check())

    def test_on_a_line_of_the_typical(self):
        self.ok("mount", {"item": "EVAP_STAGE.flush_inlet", "on": "EVAP_STAGE:L1", "tap_role": "flush"})
        self.assertEqual("flush", self.taps("EVAP_STAGE")[0].get("role"))
        self.assertNotIn("perhaps it belongs in the line", self.check())

    def test_a_role_that_is_not_one_is_refused(self):
        r = ops.run(self.root, "mount", {"item": self.t["Flush valve"], "on": "L0001", "tap_role": "bypass"}, actor="engineer")
        self.assertEqual("bad_option", r["error"]["code"], r)
        self.assertIn("flush", r["error"]["message"])


if __name__ == "__main__":
    unittest.main()
