"""0.16.2 (V4 of the AI operations): item_move, equipment_split, drives_set — the structure of the plant model through the operations.
Decision D8 (24/12): an object moved to another unit gets a new tag of that unit, the old one is retired; asked by an AI a person
approves first. Built from nothing, so it runs in the public tree too."""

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


class StructureOps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-struct-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        for args, cwd in ((["new", "s", "--code", "15P-DRY", "--name", "Structure demo"], cls.tmp), (["init"], cls.tmp / "s")):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr
        ai_writes_directly(cls.tmp / "s")
        cls.root = cls.tmp / "s"
        cls.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}],
                             "units": [{"cell": "30", "code": "010", "name": "Feed"}, {"cell": "30", "code": "020", "name": "Evaporation"}]})
        cls.eq1 = cls.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        cls.eq2 = cls.ok("equipment_add", {"unit": "30010", "name": "Transfer"})["data"]["id"]
        cls.eq3 = cls.ok("equipment_add", {"unit": "30020", "name": "Evaporator"})["data"]["id"]
        for cls_, name in (("TK", "Feed tank"), ("PU", "Feed pump"), ("MO", "Feed pump motor"), ("PU", "Spare pump")):
            cls.ok("item_add", {"equipment": cls.eq1, "class": cls_, "name": name})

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

    def eq_of(self, tag):
        pfd = json.loads((self.root / "03_schematics" / "pfd" / "pfd_model.json").read_text(encoding="utf-8"))
        return next((e["id"] for e in pfd["equipment"] for s in e.get("sub", []) if s.get("tag") == tag), None)

    def test_1_drives(self):
        r = self.run_op("drives_set", {"tag": "30010MO001", "drives": "Feed pump"})
        self.assertTrue(r["ok"], r)
        self.assertEqual("refused", self.run_op("drives_set", {"tag": "30010PU001", "drives": "Feed tank"})["error"]["code"])
        self.assertEqual("refused", self.run_op("drives_set", {"tag": "30010MO001", "drives": "Nowhere"})["error"]["code"])

    def test_2_same_unit_keeps_the_tags(self):
        r = self.run_op("item_move", {"tag": "30010PU001", "equipment": self.eq2})
        self.assertTrue(r["ok"], r)
        self.assertEqual({"30010PU001", "30010MO001"}, set(r["data"]["moved"]))
        self.assertEqual((self.eq2, self.eq2), (self.eq_of("30010PU001"), self.eq_of("30010MO001")))

    def test_3_another_unit_waits_for_a_person_then_new_tags(self):
        r = self.run_op("item_move", {"tag": "30010PU001", "equipment": self.eq3})
        self.assertTrue(r["ok"] and r["data"].get("needs_approval"), r)
        self.assertEqual(self.eq2, self.eq_of("30010PU001"))                        # nothing moved yet
        r = self.run_op("item_move", {"tag": "30010PU001", "equipment": self.eq3}, actor=ME)
        self.assertTrue(r["ok"], r)
        self.assertEqual({"Feed pump": "30020PU001", "Feed pump motor": "30020MO001"}, r["data"]["tags"])

    def test_4_split(self):
        r = self.run_op("equipment_split", {"equipment": self.eq1, "name": "Spare", "tags": ["30010PU002"]})
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["data"]["id"], self.eq_of("30010PU002"))
        self.assertEqual("duplicate", self.run_op("equipment_split", {"equipment": self.eq1, "name": "Spare", "tags": ["30010TK001"]})["error"]["code"])


if __name__ == "__main__":
    unittest.main()
