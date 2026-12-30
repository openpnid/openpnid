"""0.16.56 (issue #31, lists): objects marked existing leave the purchasing lists — equipment list (Items, Groups and the
quantity of a same-as group), motor list, line list, nozzle list — each with a sheet Existing; a datasheet or an RFQ of an existing tag is
refused unless asked with --existing; the I/O list keeps them with a column Scope. Built from nothing, so it runs in the public tree too."""
import json
import re
import zipfile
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


class ScopeLists(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-scopel-"))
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
        cls.mo = cls.ok("item_add", {"equipment": cls.old, "class": "MO", "name": "Old motor"})["data"]["tag"]
        cls.mo_new = cls.ok("item_add", {"equipment": cls.new, "class": "MO", "name": "New motor"})["data"]["tag"]
        cls.ok("scope_set", {"targets": [f"equipment:{cls.old}"], "scope": "existing"})
        num = next(n for n, t in cls.line_numbers().items() if not t)
        cls.ok("scope_set", {"targets": [f"line:{num}"], "scope": "existing"})
        cls.old_line = f"{num:04d}"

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
    def line_numbers(cls):
        db = cls.db()
        try:
            return {r["number"]: r["typical_code"] for r in db.rows("SELECT number, typical_code FROM line WHERE status = 'active'")}
        finally:
            db.con.close()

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

    def sheets(self, pattern):
        f = next((self.root / "04_lists").rglob(pattern))
        xml = zipfile.ZipFile(f).read("content.xml").decode("utf-8")
        out = {}
        for m in re.finditer(r'<table:table table:name="([^"]*)"(.*?)</table:table>', xml, re.S):
            out[m[1]] = m[2]
        return out

    @staticmethod
    def cell(tag):
        return f">{tag}</text:p>"                       # a cell with the tag alone (not 30010TK001:N2, the other end of a line)

    def test_equipment_list(self):
        self.cmd("tags", "--ods")
        sh = self.sheets("*-EL-001.ods")
        self.assertIn("Existing", sh)
        for tag in (self.tank, self.lt, self.mo):
            self.assertNotIn(self.cell(tag), sh["Items"], tag)
            self.assertNotIn(self.cell(tag), sh["Groups"], tag)
            self.assertIn(self.cell(tag), sh["Existing"], tag)
        self.assertIn(self.cell(self.pump), sh["Items"])
        self.assertNotIn(self.cell(self.pump), sh["Existing"])

    def test_motor_line_nozzle_lists(self):
        self.cmd("motors", "--ods")
        sh = self.sheets("*-ML-001.ods")
        self.assertNotIn(self.cell(self.mo), sh["Motors"])
        self.assertIn(self.cell(self.mo_new), sh["Motors"])
        self.assertIn(self.cell(self.mo), sh["Existing"])
        self.cmd("lines", "--ods")
        sh = self.sheets("*-LL-001.ods")
        self.assertNotIn(self.cell(self.old_line), sh["Lines"])
        self.assertIn(self.cell(self.old_line), sh["Existing"])
        self.cmd("nozzles", "--ods")
        sh = self.sheets("*-NL-001.ods")
        self.assertNotIn(self.cell(self.tank), sh["Nozzles"])
        self.assertIn(self.cell(self.tank), sh["Existing"])
        self.assertIn(self.cell(self.pump), sh["Nozzles"])

    def test_datasheet_and_rfq_refused_unless_asked(self):
        r = subprocess.run([sys.executable, "-m", "openpnid", "datasheets", "--tag", self.tank], cwd=self.root, env=self.env, capture_output=True, text=True, encoding="utf-8")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("existing", r.stderr)
        self.cmd("datasheets", "--tag", self.tank, "--existing")
        r = subprocess.run([sys.executable, "-m", "openpnid", "rfq", "--tag", self.tank, "--no-pdf"], cwd=self.root, env=self.env, capture_output=True, text=True, encoding="utf-8")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("existing", r.stderr)
        self.cmd("rfq", "--all", "--no-pdf")
        names = {p.name for p in (self.root / "05_procurement" / "rfq").iterdir()}
        self.assertTrue(any(self.pump in n for n in names), names)
        self.assertFalse(any(self.tank in n for n in names), names)
        self.cmd("datasheets")
        sh = self.sheets("*-DS-001.ods")
        self.assertFalse(any(self.tank in name for name in sh), list(sh))

    def test_io_list_keeps_them_with_a_column_scope(self):
        self.cmd("io", "--ods")
        sh = self.sheets("*-IO-001.ods")
        self.assertIn("Scope", sh["IO"])

    def test_group_quantity_counts_only_new(self):
        db = self.db()
        try:
            groups = {r["master"] for r in db.rows("SELECT master FROM v_equipment_group")}
        finally:
            db.con.close()
        self.assertIn(self.pump, groups)
        self.assertNotIn(self.tank, groups)


if __name__ == "__main__":
    unittest.main()
