"""0.16.49 (issue #29): a utility in series through two consumers (supply terminal → exchanger A → exchanger B → return terminal) is no
longer reported on the line between the two ("do not lead back to a utility terminal"): the check follows the utility through an object
whose other utility nozzle of the same family leads on. A utility line that really leads nowhere keeps the warning. Built from nothing."""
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

HE = [{"name": "N1", "kind": "nozzle", "role": "tube_in", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "tube_out", "direction": "out"},
      {"name": "N3", "kind": "nozzle", "role": "shell_in", "direction": "in"}, {"name": "N4", "kind": "nozzle", "role": "shell_out", "direction": "out"}]
TANK = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}]
MSG = "do not lead back to a utility terminal"


class UtilityInSeries(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-utilser-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Utility in series", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Coolers"})["data"]["id"]
        self.t = {n: self.ok("item_add", {"equipment": eq, "class": c, "name": n})["data"]["tag"] for c, n in (("HE", "Cooler A"), ("HE", "Cooler B"), ("HE", "Cooler C"), ("TK", "Tank"))}
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        for s in pfd["equipment"][0]["sub"]:
            s["components"] = json.loads(json.dumps(TANK if s["class"] == "TK" else HE))
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        self.ok("battery_limit_add", {"code": "BL-CHS", "name": "Chilled water supply", "kind": "utility", "direction": "in", "service": "CHS"})
        self.ok("battery_limit_add", {"code": "BL-CHR", "name": "Chilled water return", "kind": "utility", "direction": "out", "service": "CHR"})
        a, b = self.t["Cooler A"], self.t["Cooler B"]
        self.line("BL-CHS", f"{a}:N3", "CHS")
        self.middle = self.line(f"{a}:N4", f"{b}:N3", "CHS")
        self.line(f"{b}:N4", "BL-CHR", "CHR")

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

    def line(self, frm, to, service):
        self.ok("connect", {"from": frm, "to": to})
        self.cmd("load", "03_schematics/pid/piping_model.json")
        lines = json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))["lines"]
        num = next(ln["number"] for ln in lines if ln.get("from") == frm and ln.get("to") == to)
        self.ok("line_set", {"line": str(num), "service": service})
        return f"{int(num):04d}"

    def warnings(self):
        return [ln for ln in self.cmd("check").splitlines() if MSG in ln]

    def test_no_warning_through_two_exchangers(self):
        self.assertEqual([], self.warnings())

    def test_a_line_that_leads_nowhere_keeps_it(self):
        dead = self.line(f"{self.t['Cooler C']}:N4", f"{self.t['Tank']}:N1", "CHR")     # cooler C: its supply never connected
        got = self.warnings()
        self.assertEqual(1, len(got), got)
        self.assertIn(dead, got[0])
        self.assertNotIn(self.middle, got[0])


if __name__ == "__main__":
    unittest.main()
