"""0.16.61 (point 94, second half): the tables of CFIHOS 2.0 back in — exported from one project, imported into a new one: the objects
come with the tag of the file as client tag, their class from the tag class name, their values (proposed) with the unit; imported again,
they are updated, not made twice; a line already there gets its data; an unknown class, a wrong unit, a tag twice are said, never
guessed; units the project has not wait for create_missing. Built from nothing, so it runs in the public tree too."""
import csv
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


class CfihosImport(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-cfihos-in-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        for name in ("a", "b"):
            self.cmd("new", name, "--code", "15P-DRY", "--name", f"Project {name}", cwd=self.tmp)
            self.cmd("init", cwd=self.tmp / name)
        self.a, self.b = self.tmp / "a", self.tmp / "b"
        self.ok(self.a, "units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok(self.a, "equipment_add", {"unit": "30010", "name": "Feed"})["data"]["id"]
        self.tank = self.ok(self.a, "item_add", {"equipment": eq, "class": "TK", "name": "Feed tank",
                                                 "attrs": {"design_pressure": [3, "bar(g)"], "volume_total": [10, "m3"]}})["data"]["tag"]
        self.pump = self.ok(self.a, "item_add", {"equipment": eq, "class": "PU", "name": "Feed pump", "attrs": {"pump_type": "centrifugal"}})["data"]["tag"]
        self.cmd("cfihos", "--out", str(self.tmp / "tables"), cwd=self.a)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cmd(self, *args, cwd=None):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=self.env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, (args, r.stdout + r.stderr)
        return r.stdout

    def ok(self, root, name, params, **kw):
        r = ops.run(root, name, params, actor="engineer", **kw)
        assert r["ok"], (name, params, r)
        return r

    def items_b(self):
        f = self.b / "03_schematics" / "pfd" / "pfd_model.json"
        if not f.exists():
            return []
        pfd = json.loads(f.read_text(encoding="utf-8"))
        return [s for e in pfd.get("equipment", []) for s in e.get("sub", [])]

    def test_round_trip_into_a_new_project(self):
        folder = str(self.tmp / "tables")
        r = ops.run(self.b, "cfihos_import", {"folder": folder}, actor="engineer", preview=True)
        self.assertEqual("confirm_hierarchy", r["error"]["code"], "unit 30010 is not in the new project")
        r = self.ok(self.b, "cfihos_import", {"folder": folder, "create_missing": True}, preview=True)
        self.assertEqual([], self.items_b(), "a preview writes nothing")
        self.ok(self.b, "cfihos_import", {"folder": folder, "create_missing": True})
        items = {s["tag_client"]: s for s in self.items_b()}
        self.assertEqual({self.tank, self.pump}, set(items))
        self.assertEqual("TK", items[self.tank]["class"])
        self.assertEqual("PU", items[self.pump]["class"])
        dp = items[self.tank]["attrs"]["design_pressure"]
        self.assertIn("proposed", json.dumps(dp))
        self.assertIn("bar(g)", json.dumps(dp))
        self.assertIn("centrifugal", json.dumps(items[self.pump]["attrs"]["pump_type"]))
        self.ok(self.b, "cfihos_import", {"folder": folder})                 # again: updated, not made twice
        self.assertEqual(2, len(self.items_b()))

    def test_what_is_not_understood_is_said(self):
        folder = self.tmp / "tables"
        reg = folder / "master_tag_equipment_register.csv"
        with reg.open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        cols = list(rows[0].keys())
        rows.append(dict(rows[0], **{"tag name": "P-999", "tag class name": "spaceship"}))
        rows.append(dict(rows[0]))                                            # the first tag twice
        with reg.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
        val = folder / "tag_property_value.csv"
        with val.open("a", encoding="utf-8", newline="") as f:
            csv.writer(f).writerow([self.tank, "upper limit design pressure", "45", "psi"])
        r = self.ok(self.b, "cfihos_import", {"folder": str(folder), "create_missing": True}, preview=True)
        text = "\n".join(r["warnings"])
        self.assertIn("spaceship", text)
        self.assertIn("twice", text)
        self.assertIn("psi", text)
        r = ops.run(self.b, "cfihos_import", {"folder": str(self.tmp / "nothing")}, actor="engineer", preview=True)
        self.assertEqual("refused", r["error"]["code"])


if __name__ == "__main__":
    unittest.main()
