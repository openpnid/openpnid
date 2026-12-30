"""0.16.37 (issue #1, I-049): a machine with free process nozzles is reported by the Check. Up to 0.16.36 two line_reconnect could
leave a pump with suction and discharge free and the Check said "OK — warnings only" without naming it (only a tee with a free side
and a line with an open end had a warning). Now every object with a process nozzle (suction, discharge, inlet, outlet) that has no
line, no mounted object and no cap gets one warning with its free nozzles; an object of a typical once per typical. Built from
nothing, so it runs in the public tree too."""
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

TANK = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"},
        {"name": "N3", "kind": "nozzle", "role": "drain", "direction": "out"}]
PUMP = [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "discharge", "direction": "out"}]
VALVE = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]
CODE = "EVAP_STAGE"
TYPICAL = {"code": CODE, "name": "Evaporation stage", "sub": [
    {"class": "TK", "role": "vessel", "name": "Vessel {n}", "components": TANK},
    {"class": "PU", "role": "pump", "name": "Pump {n}", "components": PUMP}]}


class FreeProcessNozzles(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-freenoz-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Free nozzles", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        self.t = {n: self.ok("item_add", {"equipment": eq, "class": c, "name": n})["data"]["tag"]
                  for c, n in (("TK", "Tank"), ("PU", "Pump"), ("TK", "Receiver"), ("HV", "Drain valve"))}
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        comps = {"Tank": TANK, "Pump": PUMP, "Receiver": TANK, "Drain valve": VALVE}
        for s in pfd["equipment"][0]["sub"]:
            s["components"] = json.loads(json.dumps(comps[s["name"]]))
        pfd["typicals"] = [json.loads(json.dumps(TYPICAL))]
        pfd["equipment"] += [{"unit": "30010", "name": f"Stage {n}", "typical": CODE, "n": n} for n in (1, 2)]
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        # Tank → pump → receiver; the drain valve on the drain of the tank; the receiver's outlet to the tank's inlet: all closed
        self.ok("connect", {"from": f"{self.t['Tank']}:N2", "to": f"{self.t['Pump']}:N1"})
        self.ok("connect", {"from": f"{self.t['Pump']}:N2", "to": f"{self.t['Receiver']}:N1"})
        self.ok("connect", {"from": f"{self.t['Receiver']}:N2", "to": f"{self.t['Tank']}:N1"})
        self.ok("connect", {"from": f"{CODE}.vessel:N2", "to": f"{CODE}.pump:N1"})          # the pump of the typical: discharge free
        self.cmd("load", "03_schematics/pid/piping_model.json")
        self.ok("mount", {"item": self.t["Drain valve"], "on": f"L{self.pump_lines()[0]:04d}", "tap_role": "drain"})   # its outlet empties to the open
        self.cmd("load", "03_schematics/pid/piping_model.json")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cmd(self, *args, cwd=None):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode in (0, 1), (args, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def ok(self, name, params):
        r = ops.run(self.root, name, params, actor="engineer")
        assert r["ok"], (name, params, r)
        return r

    def free(self, text):
        return [ln for ln in text.splitlines() if "with no line, no mounted object and no cap" in ln]

    def test_closed_objects_have_no_warning(self):
        warn = self.free(self.cmd("check"))
        for name in ("Tank", "Pump", "Receiver", "Drain valve"):
            self.assertFalse([w for w in warn if self.t[name] in w], (name, warn))

    def pump_lines(self):
        lines = json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))["lines"]
        n = {(ln["from"], ln["to"]): ln["number"] for ln in lines if "number" in ln}
        return n[(f"{self.t['Tank']}:N2", f"{self.t['Pump']}:N1")], n[(f"{self.t['Pump']}:N2", f"{self.t['Receiver']}:N1")]

    def test_a_pump_left_free_is_named_with_its_nozzles(self):
        suction, discharge = self.pump_lines()            # both lines leave the pump (on the pilot: two line_reconnect to tees)
        self.ok("line_disconnect", {"line": suction, "end": "to"})
        self.ok("line_disconnect", {"line": discharge, "end": "from"})
        self.cmd("load", "03_schematics/pid/piping_model.json")
        warn = self.free(self.cmd("check"))
        pump = [w for w in warn if self.t["Pump"] in w]
        self.assertEqual(1, len(pump), warn)
        self.assertIn("warn", pump[0])
        self.assertIn("N1 (suction)", pump[0])
        self.assertIn("N2 (discharge)", pump[0])

    def test_a_cap_closes_a_free_nozzle(self):
        _, discharge = self.pump_lines()
        self.ok("line_disconnect", {"line": discharge, "end": "from"})
        cap = self.ok("item_add", {"equipment": self.ok("equipment_add", {"unit": "30010", "name": "Caps"})["data"]["id"], "class": "CAP", "name": "Cap"})["data"]["tag"]
        self.ok("mount", {"item": cap, "on": f"{self.t['Pump']}:N2"})
        self.cmd("load", "03_schematics/pid/piping_model.json")
        warn = self.free(self.cmd("check"))
        self.assertFalse([w for w in warn if self.t["Pump"] in w], warn)

    def test_an_object_of_a_typical_is_told_once(self):
        warn = [w for w in self.free(self.cmd("check")) if CODE in w]
        pump = [w for w in warn if f"{CODE}.pump" in w]
        self.assertEqual(1, len(pump), warn)                     # two instances, one warning
        self.assertIn(f"typical {CODE}: {CODE}.pump (PU)", pump[0])
        self.assertIn("N2 (discharge)", pump[0])
        self.assertNotIn("N1 (suction)", pump[0])                # on the line of the typical
        self.assertEqual(1, len([w for w in warn if f"{CODE}.vessel" in w and "N1 (inlet)" in w]), warn)

if __name__ == "__main__":
    unittest.main()
