"""0.16.4 (V6 of the AI operations): blueprints and typicals through the operations — typical_from_equipment, blueprint_export (a
request when an AI asks: the library is shared), blueprints, blueprint_show, blueprint_import (attributes proposed). Decision D10
(24/12). Built from nothing; the library is the temporary one of the tests (support.py)."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO, ai_writes_directly   # noqa: E402
from openpnid import ops   # noqa: E402

AI, ME = "ai:test", "engineer"


class BlueprintOps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-bp-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        for args, cwd in ((["new", "p", "--code", "15P-DRY", "--name", "Blueprint demo"], cls.tmp), (["init"], cls.tmp / "p")):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr
        ai_writes_directly(cls.tmp / "p")
        cls.root = cls.tmp / "p"
        cls.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}],
                             "units": [{"cell": "30", "code": "010", "name": "Feed"}, {"cell": "30", "code": "020", "name": "Transfer"}]})
        cls.eq = cls.ok("equipment_add", {"unit": "30010", "name": "Pump group"})["data"]["id"]
        cls.ok("item_add", {"equipment": cls.eq, "class": "PU", "name": "Pump", "attrs": {"flow": [5, "m3/h"]}})
        cls.ok("item_add", {"equipment": cls.eq, "class": "MO", "name": "Pump motor", "drives": "30010PU001"})

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def ok(cls, name, params, actor=ME, preview=False):
        r = ops.run(cls.root, name, params, actor=actor, preview=preview)
        assert r["ok"], (name, r)
        return r

    def run_op(self, name, params, actor=AI, preview=False):
        return ops.run(self.root, name, params, actor=actor, preview=preview)

    def pfd(self):
        return json.loads((self.root / "03_schematics" / "pfd" / "pfd_model.json").read_text(encoding="utf-8"))

    def test_1_a_typical_from_the_equipment(self):
        r = self.run_op("typical_from_equipment", {"equipment": self.eq, "code": "PUMP_GROUP", "name": "Pump group"})
        self.assertTrue(r["ok"], r)
        typ = next(t for t in self.pfd()["typicals"] if t["code"] == "PUMP_GROUP")
        self.assertEqual({"PU", "MO"}, {s["class"] for s in typ["sub"]})
        self.assertEqual("refused", self.run_op("typical_from_equipment", {"equipment": self.eq, "code": "PUMP_GROUP"})["error"]["code"])

    def test_2_export_waits_for_a_person(self):
        r = self.run_op("blueprint_export", {"code": "PUMP_GROUP", "typical": "PUMP_GROUP"})
        self.assertTrue(r["ok"] and r["data"].get("needs_approval"), r)
        self.assertEqual([], [b for b in self.run_op("blueprints", {})["data"]["blueprints"] if b["code"] == "PUMP_GROUP"])
        r = self.run_op("blueprint_export", {"code": "PUMP_GROUP", "typical": "PUMP_GROUP"}, actor=ME)
        self.assertTrue(r["ok"], r)
        self.assertEqual(1, len([b for b in self.run_op("blueprints", {})["data"]["blueprints"] if b["code"] == "PUMP_GROUP"]))
        shown = self.run_op("blueprint_show", {"what": "PUMP_GROUP"})
        self.assertEqual({"PU", "MO"}, {s["class"] for s in shown["data"]["blueprint"]["sub"]})
        self.assertEqual("exists", self.run_op("blueprint_export", {"code": "PUMP_GROUP", "typical": "PUMP_GROUP"}, actor=ME)["error"]["code"])

    def test_3_import_as_equipment(self):
        r = self.run_op("blueprint_import", {"what": "PUMP_GROUP", "as_equipment": True, "unit": "30020", "name": "Transfer pumps"})
        self.assertTrue(r["ok"], r)
        eq = next(e for e in self.pfd()["equipment"] if e.get("name") == "Transfer pumps")
        pump = next(s for s in eq["sub"] if s["class"] == "PU")
        self.assertTrue(pump["tag"].startswith("30020PU"))
        self.assertEqual("proposed", pump["attrs"]["flow"][3] if isinstance(pump["attrs"]["flow"], list) else pump["attrs"]["flow"]["status"])
        self.assertEqual("unknown_entry", self.run_op("blueprint_import", {"what": "NOTHING_HERE"})["error"]["code"])
        self.assertEqual("missing_parameter", self.run_op("blueprint_import", {"what": "PUMP_GROUP", "as_equipment": True})["error"]["code"])


if __name__ == "__main__":
    unittest.main()
