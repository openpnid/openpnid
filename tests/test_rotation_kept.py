"""0.16.45 (issue #2, I-050): a symbol turned in draw.io (style rotation=90) keeps its turn at the next Generate, like a flip — on a
plain sheet, and on the TYP page of a typical with all its instances; its nozzles turn with it, unless dragged by hand. Up to 0.16.44 only
flipH / flipV were read back: an HV turned by 90° came back horizontal. Built from nothing, so it runs in the public tree too."""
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

PUMP = [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "discharge", "direction": "out"}]
CODE = "EVAP_STAGE"


class RotationKept(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-rot-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Rotation", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed"})["data"]["id"]
        self.pump = self.ok("item_add", {"equipment": eq, "class": "PU", "name": "Pump"})["data"]["tag"]
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        pfd["equipment"][0]["sub"][0]["components"] = json.loads(json.dumps(PUMP))
        pfd["typicals"] = [{"code": CODE, "name": "Stage", "sub": [{"class": "PU", "role": "pump", "name": "Pump {n}", "components": json.loads(json.dumps(PUMP))}]}]
        pfd["equipment"] += [{"unit": "30010", "name": f"Stage {n}", "typical": CODE, "n": n} for n in (1, 2)]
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

    def drawing(self):
        return next((self.root / "03_schematics" / "pid").glob("*-PID-001.drawio"))

    def generate(self):
        self.cmd("pid", "--no-export")
        root = ET.parse(self.drawing()).getroot()
        return {o.get("id"): o for d in root.iter("diagram") for o in d.iter("object")}

    @staticmethod
    def geo(o):
        g = o.find("mxCell/mxGeometry")
        return tuple(float(g.get(k)) for k in ("x", "y", "width", "height"))

    def turn_by_hand(self, cid, deg=90):
        f = self.drawing()
        text = f.read_text(encoding="utf-8")
        m = re.search(r'(<object id="%s"[^>]*>\s*<mxCell style=")([^"]*)"' % re.escape(cid), text)
        self.assertIsNotNone(m, cid)
        text = text.replace(m[0], f'{m[1]}{m[2]}rotation={deg};"')
        f.write_text(text, encoding="utf-8")

    def symbol(self, objs, ref):
        return next(i for i, o in objs.items() if o.get("p15_type") == "sub_equipment" and o.get("p15_ref") == ref)

    def nozzle(self, objs, cid, name):
        return self.geo(objs[f"{cid}:{name}"])

    def test_a_turned_symbol_stays_turned_and_its_nozzles_turn(self):
        objs = self.generate()
        cid = self.symbol(objs, self.pump)
        x, y, w, h = self.geo(objs[cid])
        before = self.nozzle(objs, cid, "N1")
        self.turn_by_hand(cid)
        objs = self.generate()
        self.assertIn("rotation=90", objs[cid].find("mxCell").get("style"))
        after = self.nozzle(objs, cid, "N1")
        self.assertNotEqual(before[:2], after[:2])
        ns = after[2]
        # the suction on the left side (0, 0.5) turned by 90° clockwise about the centre: the top of the turned symbol
        self.assertAlmostEqual(w / 2 - ns / 2, after[0], delta=0.6)
        self.assertAlmostEqual(h / 2 - w / 2 - ns / 2, after[1], delta=0.6)
        objs = self.generate()                                       # a third Generate: the same
        self.assertIn("rotation=90", objs[cid].find("mxCell").get("style"))
        self.assertEqual(after[:2], self.nozzle(objs, cid, "N1")[:2])

    def test_a_dragged_nozzle_stays_where_it_was_put(self):
        objs = self.generate()
        cid = self.symbol(objs, self.pump)
        f = self.drawing()
        text = f.read_text(encoding="utf-8")
        m = re.search(r'(<object id="%s"[^>]*>\s*<mxCell [^>]*>\s*<mxGeometry )x="[^"]*" y="[^"]*"' % re.escape(cid + ":N2"), text)
        text = text.replace(m[0], f'{m[1]}x="3.0" y="40.0"')
        f.write_text(text, encoding="utf-8")
        self.turn_by_hand(cid)
        objs = self.generate()
        self.assertEqual((3.0, 40.0), self.nozzle(objs, cid, "N2")[:2])

    def test_the_turn_of_the_typ_page_goes_to_every_instance(self):
        objs = self.generate()
        typ = next(i for i, o in objs.items() if i.startswith("t:") and o.get("p15_type") == "sub_equipment")
        self.turn_by_hand(typ)
        objs = self.generate()
        self.assertIn("rotation=90", objs[typ].find("mxCell").get("style"))
        inst = [i for i, o in objs.items() if o.get("p15_type") == "sub_equipment" and o.get("p15_role") == "pump" and not i.startswith("t:")]
        self.assertEqual(2, len(inst), inst)
        for i in inst:
            self.assertIn("rotation=90", objs[i].find("mxCell").get("style"), i)


if __name__ == "__main__":
    unittest.main()
