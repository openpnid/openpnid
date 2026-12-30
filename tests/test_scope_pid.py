"""0.16.57 (issue #31, P&ID and dashboard): objects and lines marked existing are drawn in the colour of the existing objects
(grey by default), an existing equipment object has the text EXISTING above it, the LEGEND has an entry; marking moves nothing (same
positions and routes before and after); the page New or existing marks several rows at once. Built from nothing, so it runs in the public tree too."""
import json
import re
from xml.etree import ElementTree as ET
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

PUMP = [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "discharge", "direction": "out"}]
TANK = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]
CODE = "EVAP_STAGE"


class ScopePid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-scopep-"))
        cls.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        cls.root = cls.tmp / "c"
        cls.cmd("new", "c", "--code", "15P-DRY", "--name", "Existing", cwd=cls.tmp)
        cls.cmd("init")
        cls.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        cls.old = cls.ok("equipment_add", {"unit": "30010", "name": "Old tank"})["data"]["id"]
        cls.new = cls.ok("equipment_add", {"unit": "30010", "name": "New pumps"})["data"]["id"]
        cls.tank = cls.ok("item_add", {"equipment": cls.old, "class": "TK", "name": "Tank"})["data"]["tag"]
        cls.lt = cls.ok("item_add", {"equipment": cls.old, "class": "LT", "name": "Level"})["data"]["tag"]
        cls.pump = cls.ok("item_add", {"equipment": cls.new, "class": "PU", "name": "Pump"})["data"]["tag"]
        f = cls.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        for e in pfd["equipment"]:
            for s in e.get("sub", []):
                if s["class"] == "TK":
                    s["components"] = json.loads(json.dumps(TANK))
                if s["class"] == "PU":
                    s["components"] = json.loads(json.dumps(PUMP))
        pfd["typicals"] = [{"code": CODE, "name": "Stage", "sub": [{"class": "PU", "role": "pump", "name": "Pump {n}", "components": json.loads(json.dumps(PUMP))},
                                                                    {"class": "TK", "role": "tank", "name": "Tank {n}", "components": json.loads(json.dumps(TANK))}]}]
        pfd["equipment"] += [{"unit": "30010", "name": f"Stage {n}", "typical": CODE, "n": n} for n in (1, 2)]
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        cls.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        cls.ok("connect", {"from": f"{cls.tank}:N2", "to": f"{cls.pump}:N1"})
        p = cls.root / "03_schematics" / "pid" / "piping_model.json"
        pm = json.loads(p.read_text(encoding="utf-8"))
        pm["lines"].append({"typical": CODE, "local": "L1", "from": f"{CODE}.tank:N2", "to": f"{CODE}.pump:N1"})
        p.write_text(json.dumps(pm, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        cls.cmd("load", "03_schematics/pid/piping_model.json")
        cls.cmd("pid", "--no-export")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def cmd(cls, *args, cwd=None):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or cls.root, env=cls.env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, (args, r.stdout + r.stderr)
        return r.stdout

    @classmethod
    def ok(cls, name, params, preview=False):
        r = ops.run(cls.root, name, params, actor="engineer", preview=preview)
        assert r["ok"], (name, params, r)
        return r

    @classmethod
    def run_op(cls, name, params):
        return ops.run(cls.root, name, params, actor="engineer")

    @classmethod
    def db(cls):
        from openpnid.db import ProjectDB
        return ProjectDB(cls.root)

    @classmethod
    def fingerprints(cls):
        from openpnid import fingerprint as fpm
        db = cls.db()
        try:
            return fpm.of(db, list(fpm.DATASETS))
        finally:
            db.con.close()

    def scopes(self):
        db = self.db()
        try:
            return {r["ref"]: (r["scope"], r["scope_from"]) for r in db.rows("SELECT ref, scope, scope_from FROM v_scope")}
        finally:
            db.con.close()

    def instances(self):
        db = self.db()
        try:
            return {r["n"]: r["id"] for r in db.rows("SELECT id, n FROM equipment WHERE typical_code = ? AND status = 'active'", (CODE,))}
        finally:
            db.con.close()

    def lines(self):
        db = self.db()
        try:
            return {r["number"]: r["typical_code"] for r in db.rows("SELECT number, typical_code FROM line WHERE status = 'active'")}
        finally:
            db.con.close()

    def drawing(self):
        f = next((self.root / "03_schematics" / "pid").glob("*-PID-001.drawio"))
        root = ET.parse(f).getroot()
        cells = {}
        for d in root.iter("diagram"):
            for o in d.find("./mxGraphModel/root"):
                cells[o.get("id")] = o
        return cells

    @staticmethod
    def style(o):
        c = o if o.tag == "mxCell" else o.find("mxCell")
        return c.get("style") or ""

    @staticmethod
    def geo(o):
        c = o if o.tag == "mxCell" else o.find("mxCell")
        g = c.find("mxGeometry")
        pts = [(p.get("x"), p.get("y")) for p in g.iter("mxPoint")]
        return (g.get("x"), g.get("y"), g.get("width"), g.get("height"), tuple(pts))

    def test_grey_and_nothing_moves(self):
        self.cmd("pid", "--no-export")                               # whatever the other tests left
        before = self.drawing()
        self.assertFalse(any(k.startswith("ex:") for k in before))
        num = next(n for n, t in self.lines().items() if not t)
        self.ok("scope_set", {"targets": [f"equipment:{self.old}", f"line:{num}"], "scope": "existing"})
        self.cmd("pid", "--no-export")
        after = self.drawing()
        self.assertIn("strokeColor=#9aa0a6", self.style(after[f"o:{self.tank}"]))
        self.assertNotIn("strokeColor=#9aa0a6", self.style(after[f"o:{self.pump}"]))
        self.assertIn("fontColor=#9aa0a6", self.style(after[f"tg:o:{self.tank}"]))
        edges = [k for k in after if k.startswith(f"l:{num:04d}:")]
        self.assertTrue(edges and all("strokeColor=#9aa0a6" in self.style(after[k]) for k in edges), edges)
        self.assertIn(f"ex:o:{self.tank}", after)
        self.assertNotIn(f"ex:o:{self.lt}", after, "an instrument: no EXISTING text")
        self.assertIn("g:leg:exist", after)
        for k, o in before.items():                                  # nothing moved
            if k in after and (k.startswith(("o:", "i:", "tg:", "nm:")) or k.startswith("l:")):
                self.assertEqual(self.geo(o), self.geo(after[k]), k)
        self.ok("scope_set", {"targets": [f"equipment:{self.old}", f"line:{num}"], "scope": "new"})
        self.cmd("pid", "--no-export")
        back = self.drawing()
        self.assertNotIn("9aa0a6", self.style(back[f"o:{self.tank}"]))
        self.assertFalse(any(k.startswith("ex:") for k in back))
        self.assertNotIn("g:leg:exist", back)

    def test_colour_from_the_settings(self):
        cfg = json.loads((self.root / "project.json").read_text(encoding="utf-8"))
        cfg.setdefault("drawings", {}).setdefault("pid", {}).setdefault("color", {})["existing"] = "#aa5500"
        (self.root / "project.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        try:
            self.ok("scope_set", {"targets": [self.pump], "scope": "existing"})
            self.cmd("pid", "--no-export")
            self.assertIn("strokeColor=#aa5500", self.style(self.drawing()[f"o:{self.pump}"]))
        finally:
            del cfg["drawings"]["pid"]["color"]["existing"]
            (self.root / "project.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
            self.ok("scope_set", {"targets": [self.pump], "scope": "new"})

    def test_the_page_new_or_existing(self):
        from openpnid.webui.server import App
        app = App(self.root)
        db = self.db()
        try:
            html = app.scope_page(db)
            inst = self.instances()
            self.assertIn(f"value='equipment:{inst[2]}'", html)
            self.assertIn(f"value='{self.pump}'", html)
            typ_tag = db.scalar("SELECT t.tag15p FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id WHERE se.equipment_id = ?", (inst[2],))
            self.assertNotIn(f"value='{typ_tag}'", html, "an object of an instance has no box")
            self.assertNotIn(self.tank, app.scope_page(db, "existing"))
        finally:
            db.con.close()


if __name__ == "__main__":
    unittest.main()
