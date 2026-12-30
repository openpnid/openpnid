"""0.16.55 (issue #31): equipment, items and lines marked existing (already on site) with the field scope — default new; an item takes the
scope of its equipment unless it has its own, which wins both ways; one instance of a typical marked existing with its objects and the
lines of the instance; a line of the plant marked by itself; operation scope_set with preview; describe; the Check line; Load and verify
keep it; a project without the field keeps its fingerprints. Built from nothing, so it runs in the public tree too."""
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

PUMP = [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "discharge", "direction": "out"}]
TANK = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]
CODE = "EVAP_STAGE"


class ScopeExisting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-scope-"))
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
        cls.fp_before = cls.fingerprints()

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

    def test_1_default_is_new_and_nothing_changes_the_fingerprints(self):
        sc = self.scopes()
        self.assertTrue(sc and all(v == ("new", "default") for v in sc.values()), sc)
        self.assertEqual(self.fp_before, self.fingerprints())

    def test_2_equipment_existing_items_follow_their_own_wins(self):
        r = self.ok("scope_set", {"targets": [f"equipment:{self.old}"], "scope": "existing"}, preview=True)
        self.assertTrue(any("existing" in c for c in r["changes"]), r)
        self.assertEqual(self.scopes()[self.tank], ("new", "default"), "a preview changes nothing")
        self.ok("scope_set", {"targets": [f"equipment:{self.old}"], "scope": "existing"})
        self.ok("scope_set", {"targets": [self.lt], "scope": "new"})           # a new transmitter on an existing tank
        self.ok("scope_set", {"targets": [self.pump], "scope": "existing"})    # an existing pump in a new equipment
        sc = self.scopes()
        self.assertEqual(sc[self.tank], ("existing", "equipment"))
        self.assertEqual(sc[self.lt], ("new", "own"))
        self.assertEqual(sc[self.pump], ("existing", "own"))
        self.assertEqual(sc[f"equipment:{self.old}"], ("existing", "own"))
        pfd = json.loads((self.root / "03_schematics" / "pfd" / "pfd_model.json").read_text(encoding="utf-8"))
        old = next(e for e in pfd["equipment"] if e.get("id") == self.old)
        self.assertEqual(old.get("scope"), "existing")
        d = self.ok("describe", {"tag": self.tank})["data"]
        self.assertEqual(d["scope"], {"scope": "existing", "from": "equipment"})
        self.assertNotEqual(self.fp_before.get("equipment"), self.fingerprints().get("equipment"), "a mark is a change of the data")
        out = self.cmd("check")
        self.assertIn("for information: existing", out)
        self.cmd("verify")                                                       # the database rebuilt from the files: the same
        self.assertEqual(self.scopes()[self.lt], ("new", "own"))
        self.ok("scope_set", {"targets": [self.pump], "scope": "new"})           # back: the own mark goes away
        pfd = json.loads((self.root / "03_schematics" / "pfd" / "pfd_model.json").read_text(encoding="utf-8"))
        self.assertNotIn("scope", next(s for e in pfd["equipment"] for s in e.get("sub", []) if s.get("tag") == self.pump))

    def test_3_one_instance_of_a_typical(self):
        inst = self.instances()
        self.ok("scope_set", {"targets": [f"equipment:{inst[2]}"], "scope": "existing"})
        db = self.db()
        try:
            rows = db.rows("SELECT s.ref, s.scope, e.n FROM v_scope s JOIN equipment e ON e.id = s.equipment_id WHERE s.kind = 'item' AND e.typical_code = ?", (CODE,))
            typ_lines = {r["ref"]: r["scope"] for r in db.rows("SELECT ref, scope FROM v_scope WHERE kind = 'line' AND line_id IN (SELECT id FROM line WHERE typical_code = ?)", (CODE,))}
            plain = db.rows("SELECT ref, scope FROM v_scope WHERE kind = 'line' AND line_id IN (SELECT id FROM line WHERE typical_code IS NULL)")
        finally:
            db.con.close()
        self.assertEqual({r["n"]: {x["scope"] for x in rows if x["n"] == r["n"]} for r in rows}, {1: {"new"}, 2: {"existing"}})
        self.assertEqual(sorted(typ_lines.values()), ["existing", "new"], typ_lines)
        self.assertTrue(all(r["scope"] == "new" for r in plain), "a line is never marked by itself")
        tag2 = next(r["ref"] for r in rows if r["n"] == 2)
        r = self.run_op("scope_set", {"targets": [tag2], "scope": "new"})
        self.assertFalse(r["ok"])
        self.assertEqual(r["error"]["code"], "instance_item")
        num = next(n for n, t in self.lines().items() if t)
        r = self.run_op("scope_set", {"targets": [f"line:{num}"], "scope": "existing"})
        self.assertEqual(r["error"]["code"], "instance_line")

    def test_4_a_line_of_the_plant(self):
        num = next(n for n, t in self.lines().items() if not t)
        self.ok("scope_set", {"targets": [f"line:{num}"], "scope": "existing"})
        self.assertEqual(self.scopes()[f"{num:04d}"], ("existing", "own"))
        pm = json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))
        self.assertEqual(next(l for l in pm["lines"] if l.get("number") == num).get("scope"), "existing")
        self.ok("scope_set", {"targets": [str(num)], "scope": "new"})
        self.assertEqual(self.scopes()[f"{num:04d}"], ("new", "default"))

    def test_5_wrong_words(self):
        r = self.run_op("scope_set", {"targets": [self.tank], "scope": "old"})
        self.assertEqual(r["error"]["code"], "bad_option")
        r = self.run_op("scope_set", {"targets": ["equipment:999"], "scope": "existing"})
        self.assertEqual(r["error"]["code"], "unknown_equipment")


if __name__ == "__main__":
    unittest.main()
