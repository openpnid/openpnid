"""0.16.19: the master case of the lines through piping_setup — the case the line list and the sizing refer to. The operation that sets up the
piping took only pipe classes and services, so an AI that built a project left 'no master case' in the Check and a line list without
process values. Built from nothing, so it runs in the public tree too."""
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
from openpnid.db import ProjectDB   # noqa: E402


class MasterCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-master-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        for args, cwd in ((["new", "c", "--code", "15P-DRY", "--name", "Master case demo"], cls.tmp), (["init"], cls.tmp / "c")):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr
        cls.root = cls.tmp / "c"
        ai_writes_directly(cls.root)
        cls.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = cls.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        for c, name in (("TK", "Tank"), ("PU", "Pump")):
            cls.ok("item_add", {"equipment": eq, "class": c, "name": name})

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def ok(cls, name, params, actor="engineer", preview=False):
        r = ops.run(cls.root, name, params, actor=actor, preview=preview)
        assert r["ok"], (name, r)
        return r

    def refused(self, params, *words):
        for preview in (True, False):
            r = ops.run(self.root, "piping_setup", params, actor="ai:test", preview=preview)
            self.assertFalse(r["ok"], r)
            self.assertEqual("refused", r["error"]["code"])
            for w in words:
                self.assertIn(w, r["error"]["message"])

    def piping(self):
        f = self.root / "03_schematics" / "pid" / "piping_model.json"
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}

    def no_master(self):
        return [i for i in self.ok("check", {})["data"]["issues"] if "no master case" in i["message"]]

    def list_row(self):
        db = ProjectDB(self.root)
        try:
            return dict(db.rows("SELECT * FROM v_line_list")[0])
        finally:
            db.con.close()

    def test_the_master_case(self):
        self.refused({"master_case": "DES"}, "'DES'", "cases_add")                        # no case at all yet
        self.ok("cases_add", {"cases": [{"code": "DES", "name": "Design"}, {"code": "NOM", "name": "Nominal"}]})
        self.ok("connect", {"from": "30010TK001:outlet", "to": "30010PU001:suction"})
        self.ok("line_values_set", {"line": "1", "case": "NOM", "values": {"mass_flow": 500}})
        self.assertTrue(self.no_master())
        self.assertIsNone(self.list_row()["mass_flow"])
        before = self.piping()
        self.refused({"master_case": "CIP"}, "'CIP'", "DES, NOM")
        self.refused({"master_case": "CIP", "pipe_classes": ["A1"]}, "'CIP'")             # nothing half done
        self.assertEqual(before, self.piping())
        r = self.ok("piping_setup", {"master_case": "NOM"}, actor="ai:test", preview=True)
        self.assertIn("NOM", r["changes"][0])
        self.assertEqual(before, self.piping())
        self.ok("piping_setup", {"master_case": "NOM"}, actor="ai:test")
        self.assertEqual("NOM", self.piping()["master_case"])
        self.assertEqual([], self.no_master())
        self.assertEqual(500, float(self.list_row()["mass_flow"]))
        r = self.ok("piping_setup", {"master_case": "NOM"})
        self.assertIn("nothing to change", r["changes"][0])
        r = self.ok("piping_setup", {"master_case": "des", "pipe_classes": ["A1"]})       # with a class, and in small letters
        self.assertEqual("DES", self.piping()["master_case"])
        self.assertIn("NOM", " ".join(r["changes"]))                                      # the case it had is said


if __name__ == "__main__":
    unittest.main()
