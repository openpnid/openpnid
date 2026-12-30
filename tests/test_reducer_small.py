"""0.16.43 (point 95 and issue #27): a reducer is drawn like a tee — a point of the line: small (14 x 14, the eccentric 14 x 10, times the
factor of its kind), without tag nor name on the P&ID (the tag stays in its tooltip), with at most a small text of its two sizes ('100x80',
layer Reducer sizes). Its large end goes on the nozzle whose line has the larger DN: the shape is mirrored for it (p15_dnflip), the
nozzles stay where their lines are, and the mirror is not taken for a flip by hand at the next Generate. A drawing made with the reducer at
30 x 30 takes the new size on its centre. Built from nothing, so it runs in the public tree too."""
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

TANK = [{"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]
RED = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]
PUMP = [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "discharge", "direction": "out"}]


class SmallReducer(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-red-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Reducer", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        self.t = {n: self.ok("item_add", {"equipment": eq, "class": c, "name": n})["data"]["tag"] for c, n in (("TK", "Tank"), ("RED", "Reducer"), ("PU", "Pump"))}
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        comps = {"TK": TANK, "RED": RED, "PU": PUMP}
        for s in pfd["equipment"][0]["sub"]:
            s["components"] = json.loads(json.dumps(comps[s["class"]]))
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        self.ok("connect", {"from": f"{self.t['Tank']}:N2", "to": f"{self.t['Reducer']}:N1"})
        self.ok("connect", {"from": f"{self.t['Reducer']}:N2", "to": f"{self.t['Pump']}:N1"})
        self.cmd("load", "03_schematics/pid/piping_model.json")
        self.dn(80, 100)                                     # an expander: the small side upstream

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

    def dn(self, before, after):
        lines = json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))["lines"]
        num = {ln["to"]: ln["number"] for ln in lines}
        self.ok("line_set", {"line": str(num[f"{self.t['Reducer']}:N1"]), "dn": before})
        self.ok("line_set", {"line": str(num[f"{self.t['Pump']}:N1"]), "dn": after})

    def drawing(self):
        return next((self.root / "03_schematics" / "pid").glob("*-PID-001.drawio"))

    def generate(self):
        self.cmd("pid", "--no-export")
        root = ET.parse(self.drawing()).getroot()
        objs = {o.get("id"): o for d in root.iter("diagram") for o in d.iter("object")}
        cid = next(i for i, o in objs.items() if o.get("pid_class") == "RED" and o.get("p15_type") == "sub_equipment")
        return cid, objs

    @staticmethod
    def geo(o):
        g = o.find("mxCell/mxGeometry")
        return tuple(float(g.get(k)) for k in ("x", "y", "width", "height"))

    def nozzle_x(self, objs, cid, name):
        return next(self.geo(o)[0] for i, o in objs.items() if o.get("p15_type") == "nozzle" and i.startswith(cid + ":") and o.get("p15_ref") == name)

    def test_small_without_tag_with_its_sizes(self):
        cid, objs = self.generate()
        w, h = self.geo(objs[cid])[2:]
        f = float(objs[cid].get("p15_scale") or 1)
        self.assertEqual((14 * f, 14 * f), (w, h))
        self.assertNotIn("tg:" + cid, objs)
        self.assertNotIn("nm:" + cid, objs)
        self.assertIn(self.t["Reducer"], objs[cid].get("tooltip"))
        rs = objs.get("rs:" + cid)
        self.assertIsNotNone(rs)
        self.assertEqual("100x80", rs.get("label"))
        self.assertEqual("reducer_sizes", rs.find("mxCell").get("parent"))

    def test_the_large_end_on_the_larger_dn(self):
        cid, objs = self.generate()
        self.assertEqual("1", objs[cid].get("p15_dnflip"))
        self.assertIn("flipH=1", objs[cid].find("mxCell").get("style"))
        self.assertLess(self.nozzle_x(objs, cid, "N1"), self.nozzle_x(objs, cid, "N2"))       # the nozzles stay on their lines
        cid, objs = self.generate()                                                              # not a flip by hand the second time
        self.assertEqual("1", objs[cid].get("p15_dnflip"))
        self.assertLess(self.nozzle_x(objs, cid, "N1"), self.nozzle_x(objs, cid, "N2"))
        self.dn(100, 80)                                                                         # a plain reducer: as before
        cid, objs = self.generate()
        self.assertIsNone(objs[cid].get("p15_dnflip"))
        self.assertNotIn("flipH=1", objs[cid].find("mxCell").get("style"))
        self.assertLess(self.nozzle_x(objs, cid, "N1"), self.nozzle_x(objs, cid, "N2"))

    def test_without_two_sizes_no_text_and_no_mirror(self):
        self.dn(80, 80)
        cid, objs = self.generate()
        self.assertNotIn("rs:" + cid, objs)
        self.assertIsNone(objs[cid].get("p15_dnflip"))

    def test_a_drawing_of_before_takes_the_new_size_on_its_centre(self):
        cid, objs = self.generate()
        x, y, w, h = self.geo(objs[cid])
        f = self.drawing()
        text = f.read_text(encoding="utf-8")
        old = re.search(r'(<object id="%s"[^>]*>\s*<mxCell[^>]*>\s*<mxGeometry )x="[^"]*" y="[^"]*" width="[^"]*" height="[^"]*"' % re.escape(cid), text)
        self.assertIsNotNone(old)
        text = text.replace(old[0], f'{old[1]}x="{x + w / 2 - 15:.1f}" y="{y + h / 2 - 15:.1f}" width="30.0" height="30.0"')
        f.write_text(text, encoding="utf-8")
        cid, objs = self.generate()
        x2, y2, w2, h2 = self.geo(objs[cid])
        self.assertEqual((w, h), (w2, h2))
        self.assertAlmostEqual(x + w / 2, x2 + w2 / 2, delta=0.2)
        self.assertAlmostEqual(y + h / 2, y2 + h2 / 2, delta=0.2)


if __name__ == "__main__":
    unittest.main()
