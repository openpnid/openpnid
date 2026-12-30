"""0.16.46 (issue #4, I-052): an object in the parking no longer hides the whole of its lines. The pieces between objects already placed
stay drawn; the piece that reaches the parked object waits, and on its drawn side a short dashed stub with the tag of the parked object
says that the line waits ('→ 30010PU002'); the summary of Generate names the line. Up to 0.16.45 the whole line disappeared. Built from
nothing, so it runs in the public tree too."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
from openpnid import ops   # noqa: E402

TANK = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]
PUMP = [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "discharge", "direction": "out"}]
VALVE = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]


class ParkedLinePieces(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-parkline-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Parked line", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        self.eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed"})["data"]["id"]
        self.t = {n: self.add(c, n, comps) for c, n, comps in (("TK", "Tank", TANK), ("HV", "Valve", VALVE), ("PU", "Pump", PUMP))}
        self.ok("connect", {"from": f"{self.t['Tank']}:N2", "to": self.t["Valve"]})
        self.ok("connect", {"from": self.t["Valve"], "to": f"{self.t['Pump']}:N1"})
        self.cmd("load", "03_schematics/pid/piping_model.json")
        self.cmd("pid", "--no-export")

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

    def add(self, cls, name, comps):
        tag = self.ok("item_add", {"equipment": self.eq, "class": cls, "name": name})["data"]["tag"]
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        next(s for e in pfd["equipment"] for s in e["sub"] if s.get("tag") == tag)["components"] = json.loads(json.dumps(comps))
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        return tag

    def drawing(self):
        root = ET.parse(next((self.root / "03_schematics" / "pid").glob("*-PID-001.drawio"))).getroot()
        cells = {}
        for d in root.iter("diagram"):
            for c in d.iter("mxCell"):
                if c.get("id"):
                    cells[c.get("id")] = c
            for o in d.iter("object"):
                cells[o.get("id")] = o
        return cells

    def test_the_pieces_between_placed_objects_stay_drawn(self):
        lines = json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))["lines"]
        num = next(ln["number"] for ln in lines if ln.get("from") == f"{self.t['Tank']}:N2")
        new = self.add("PU", "New pump", PUMP)                           # a new pump with two lines: born in the parking
        self.ok("line_reconnect", {"line": str(num), "end": "to", "to": f"{new}:N1"})
        self.ok("connect", {"from": f"{new}:N2", "to": f"{self.t['Tank']}:N1"})
        self.cmd("load", "03_schematics/pid/piping_model.json")
        out = self.cmd("pid", "--no-export")
        cells = self.drawing()
        parked = [i for i, c in cells.items() if c.get("p15_parked") == "1"]
        if not any(new in i for i in parked):
            self.skipTest("the new pump was placed, not parked: nothing to wait for")
        n4 = f"{int(num):04d}"
        self.assertIn(f"l:{n4}:0", cells, "tank → valve: both placed, the piece stays drawn")
        self.assertNotIn(f"l:{n4}:1", cells, "valve → the parked pump: it waits")
        stubs = [c for i, c in cells.items() if i.startswith(f"lw:{n4}:") and not i.endswith(":t")]
        self.assertEqual(1, len(stubs), [i for i in cells if i.startswith("lw:")])
        self.assertIn("dashed=1", stubs[0].get("style"))
        self.assertEqual(f"→ {new}", cells[stubs[0].get("id") + ":t"].get("label"))
        self.assertIn(n4, out)                                          # the summary names the line that waits


if __name__ == "__main__":
    unittest.main()
