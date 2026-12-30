"""0.16.47 (issue #3, I-051): a new object is not put on top of another. (a) A new in-line object goes at the middle of the longest
stretch of its line unless a symbol is drawn there — then at another free place along the route; (b) an object mounted on a nozzle goes
next to that nozzle, on the side it faces (a valve on the bottom outlet of a tank: under the tank), not above its host. Built from
nothing, so it runs in the public tree too."""
import json
import os
import re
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

TANK = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"},
        {"name": "N3", "kind": "nozzle", "role": "outlet", "direction": "out"}]          # a second bottom outlet, free
PUMP = [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "discharge", "direction": "out"}]
VALVE = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]


def overlap(a, b) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


class NoOverlap(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-overlap-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "No overlap", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        self.eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed"})["data"]["id"]
        self.t = {n: self.add(c, n, comps) for c, n, comps in (("TK", "Tank", TANK), ("PU", "Pump", PUMP))}
        self.ok("connect", {"from": f"{self.t['Tank']}:N2", "to": f"{self.t['Pump']}:N1"})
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

    def pfd(self):
        return json.loads((self.root / "03_schematics" / "pfd" / "pfd_model.json").read_text(encoding="utf-8"))

    def save_pfd(self, pfd):
        (self.root / "03_schematics" / "pfd" / "pfd_model.json").write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")

    def add(self, cls, name, comps, **extra):
        tag = self.ok("item_add", {"equipment": self.eq, "class": cls, "name": name})["data"]["tag"]
        pfd = self.pfd()
        s = next(s for e in pfd["equipment"] for s in e["sub"] if s.get("tag") == tag)
        s["components"] = json.loads(json.dumps(comps))
        s.update(extra)
        self.save_pfd(pfd)
        return tag

    def drawing(self):
        return next((self.root / "03_schematics" / "pid").glob("*-PID-001.drawio"))

    def rects(self):
        root = ET.parse(self.drawing()).getroot()
        out = {}
        for d in root.iter("diagram"):
            for o in d.iter("object"):
                if o.get("p15_type") == "sub_equipment":
                    g = o.find("mxCell/mxGeometry")
                    out[o.get("p15_ref")] = tuple(float(g.get(k)) for k in ("x", "y", "width", "height"))
        return out

    def move(self, tag, x, y):
        f = self.drawing()
        text = f.read_text(encoding="utf-8")
        m = re.search(r'(<object id="o:%s"[^>]*>\s*<mxCell [^>]*>\s*<mxGeometry )x="[^"]*" y="[^"]*"' % re.escape(tag), text)
        self.assertIsNotNone(m, tag)
        f.write_text(text.replace(m[0], f'{m[1]}x="{x:.1f}" y="{y:.1f}"'), encoding="utf-8")

    def test_a_mounted_valve_goes_beside_its_nozzle(self):
        hv = self.add("HV", "Outlet valve", VALVE)
        pfd = self.pfd()
        next(s for e in pfd["equipment"] for s in e["sub"] if s.get("tag") == hv)["mounted_on"] = f"{self.t['Tank']}:N3"
        self.save_pfd(pfd)
        self.cmd("pid", "--no-export")
        r = self.rects()
        tank, valve = r[self.t["Tank"]], r[hv]
        self.assertFalse(overlap(tank, valve), (tank, valve))
        self.assertGreater(valve[1] + valve[3] / 2, tank[1] + 0.78 * tank[3], "the outlet is at the bottom: the valve under it, not above the tank")

    def test_a_new_inline_valve_is_not_put_on_another_symbol(self):
        r = self.rects()
        tank, pump = r[self.t["Tank"]], r[self.t["Pump"]]
        other = self.add("TK", "Other tank", TANK)               # an object of the plant, dragged onto the middle of the line
        self.cmd("pid", "--no-export")
        mx, my = (tank[0] + tank[2] / 2 + pump[0] + pump[2] / 2) / 2, (tank[1] + tank[3] * 0.78 + pump[1] + pump[3] / 2) / 2
        o = self.rects()[other]
        self.move(other, mx - o[2] / 2, my - o[3] / 2)
        xv = self.add("XV", "Feed valve", VALVE)
        lines = json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))["lines"]
        self.ok("inline_add", {"tag": xv, "line": str(lines[0]["number"])})
        self.cmd("pid", "--no-export")
        r = self.rects()
        for tag in (self.t["Tank"], self.t["Pump"], other):
            self.assertFalse(overlap(r[xv], r[tag]), (tag, r[xv], r[tag]))


if __name__ == "__main__":
    unittest.main()
