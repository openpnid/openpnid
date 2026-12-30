"""0.16.48 (issue #28): a hand switch (HS) is a digital contact like a level switch: default behaviour 'switch', its signal to the PLC
an output (sensor_signal), usable as an interlock term with its tag alone (operator consent, local/remote selector, emergency stop). Up
to 0.16.47 it was 'passive' with a control signal (an input) and interlock_set refused it. item_set takes 'behaviour' for an object
whose class default is not right. Built from nothing, so it runs in the public tree too."""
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
from openpnid.db import ProjectDB   # noqa: E402


class HandSwitch(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-hs-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        for args, cwd in ((("new", "c", "--code", "15P-DRY", "--name", "Hand switch"), self.tmp), (("init",), self.root)):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        self.t = {c: self.ok("item_add", {"equipment": eq, "class": c, "name": n})["data"]["tag"] for c, n in (("HS", "Operator consent"), ("XV", "Outlet valve"))}

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ok(self, name, params, actor="engineer"):
        r = ops.run(self.root, name, params, actor=actor)
        assert r["ok"], (name, params, r)
        return r

    def db(self, sql, args=()):
        db = ProjectDB(self.root)
        try:
            return [tuple(r) for r in db.rows(sql, args)]
        finally:
            db.con.close()

    def interlock(self, actor="ai:test"):
        return ops.run(self.root, "interlock_set", {"code": "IL-CONSENT", "target": self.t["XV"], "kind": "interlock",
                                                    "groups": [[{"ref": self.t["HS"]}]]}, actor=actor)

    def test_a_hand_switch_is_a_switch_with_a_contact_to_the_plc(self):
        hs = self.t["HS"]
        self.assertEqual([("switch",)], self.db("SELECT se.behaviour FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE t.tag15p = ?", (hs,)))
        comps = self.db("SELECT co.role, co.direction FROM component co JOIN v_tag t ON t.sub_equipment_id = co.sub_equipment_id WHERE t.tag15p = ?", (hs,))
        self.assertIn(("sensor_signal", "out"), comps)

    def test_usable_as_an_interlock_term_with_its_tag_alone(self):
        r = self.interlock()
        self.assertTrue(r["ok"], r)

    def test_item_set_changes_the_behaviour(self):
        hs = self.t["HS"]
        self.ok("item_set", {"tag": hs, "behaviour": "passive"})
        self.assertEqual([("passive",)], self.db("SELECT se.behaviour FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE t.tag15p = ?", (hs,)))
        r = self.interlock()
        self.assertFalse(r["ok"])
        self.assertEqual("bad_logic", r["error"]["code"])
        self.ok("item_set", {"tag": hs, "behaviour": ""})                       # back to the default of the class
        self.assertTrue(self.interlock()["ok"])
        r = ops.run(self.root, "item_set", {"tag": hs, "behaviour": "magic"}, actor="engineer")
        self.assertFalse(r["ok"])
        self.assertEqual("bad_option", r["error"]["code"])


if __name__ == "__main__":
    unittest.main()
