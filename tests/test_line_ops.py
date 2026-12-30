"""0.16.1 (V3 of the AI operations): the data of the lines and of the nozzles through the operations — line_set, line_values_set,
nozzle_attrs_set. Decision D4 (24/12): a value of a line an AI writes is proposed until a person confirms it. Built from nothing, so
it runs in the public tree too."""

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


class LineOps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-lines-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        for args, cwd in ((["new", "l", "--code", "15P-DRY", "--name", "Lines demo"], cls.tmp), (["init"], cls.tmp / "l")):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr
        ai_writes_directly(cls.tmp / "l")
        cls.root = cls.tmp / "l"
        cls.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = cls.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})
        cls.eq = eq["data"].get("id") or eq["data"].get("equipment")
        for cls_, name in (("TK", "Feed tank"), ("PU", "Feed pump")):
            cls.ok("item_add", {"equipment": cls.eq, "class": cls_, "name": name})
        cls.ok("cases_add", {"cases": [{"code": "NOM", "name": "Nominal"}]})
        cls.ok("piping_setup", {"pipe_classes": ["A1"]})
        cls.ok("connect", {"from": "30010TK001:outlet", "to": "30010PU001:suction", "service": "PROD"})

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

    def line(self):
        return json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))["lines"][0]

    def test_1_fields_of_the_line(self):
        r = self.run_op("line_set", {"line": "1", "pipe_class": "A1", "dn": "50", "design_pressure": "6", "design_temperature": 90})
        self.assertTrue(r["ok"], r)
        ln = self.line()
        self.assertEqual((50, "A1", 6, 90), (ln["dn"], ln["pipe_class"], ln["design_pressure"], ln["design_temperature"]))
        r = self.run_op("line_set", {"line": "L0001", "note": None, "insulation": "H"})
        self.assertTrue(r["ok"], r)
        self.assertEqual("H", self.line()["insulation"])

    def test_2_refusals(self):
        for params, code in (({"line": "1", "pipe_class": "Z9"}, "refused"), ({"line": "77", "dn": 50}, "unknown_line"),
                             ({"line": "1"}, "missing_parameter"), ({"line": "1", "rank": "third"}, "bad_option")):
            r = self.run_op("line_set", params)
            self.assertEqual(code, r["error"]["code"], (params, r))

    def test_3_values_proposed_then_confirmed(self):
        r = self.run_op("line_values_set", {"line": "1", "case": "NOM", "values": {"mass_flow": 500, "temperature": 60}})
        self.assertTrue(r["ok"], r)
        v = self.line()["values"]["NOM"]
        self.assertEqual(([500, "proposed"], [60, "proposed"]), ([v["mass_flow"][0], v["mass_flow"][2]], [v["temperature"][0], v["temperature"][2]]))
        chk = ops.run(self.root, "check", {}, actor=ME)
        self.assertTrue(any(i["message"].startswith("2 line value(s) proposed by an AI") for i in chk["data"]["issues"]), chk["data"]["issues"])
        r = self.run_op("line_values_set", {"line": "1", "case": "NOM", "values": {"mass_flow": 500}, "status": "confirmed"}, actor=ME)
        self.assertTrue(r["ok"], r)
        self.assertEqual("confirmed", self.line()["values"]["NOM"]["mass_flow"][2])
        r = self.run_op("line_values_set", {"line": "1", "case": "NOM", "values": {"mass_flow": 650}})
        self.assertEqual("confirmed_value", r["error"]["code"])
        for params, code in (({"line": "1", "case": "MAX", "values": {"mass_flow": 1}}, "refused"),
                             ({"line": "1", "case": "NOM", "values": {"colour": 1}}, "unknown_attribute"),
                             ({"line": "1", "case": "NOM", "values": {"pressure": 1}, "status": "confirmed"}, "ai_cannot_confirm")):
            r = self.run_op("line_values_set", params)
            self.assertEqual(code, r["error"]["code"], (params, r))

    def test_4_the_form_confirms(self):
        from openpnid.piping import set_line_values
        rec = {}
        set_line_values(rec, {"NOM": {"temperature": [60, "°C", "proposed", ""]}}, {}, confirm_proposed=True)
        self.assertEqual("manual", rec["values"]["NOM"]["temperature"][2])

    def test_5_a_nozzle(self):
        r = self.run_op("nozzle_attrs_set", {"tag": "30010TK001", "nozzle": "outlet", "attrs": {"size": 50, "rating": "PN16"}})
        self.assertTrue(r["ok"], r)
        pfd = json.loads((self.root / "03_schematics" / "pfd" / "pfd_model.json").read_text(encoding="utf-8"))
        tk = next(s for e in pfd["equipment"] for s in e.get("sub", []) if s.get("tag") == "30010TK001")
        out = next(c for c in tk["components"] if c.get("role") == "outlet")
        self.assertEqual(("PN16", "proposed"), (out["attrs"]["rating"][0], out["attrs"]["rating"][3]))
        for params, code in (({"tag": "30010TK001", "nozzle": "N99", "attrs": {"size": 50}}, "not_a_nozzle"),
                             ({"tag": "30010TK001", "nozzle": "outlet", "attrs": {"colour": "red"}}, "unknown_attribute"),
                             ({"tag": "30010TK001", "nozzle": "outlet", "attrs": {"rating": "PN99"}}, "bad_option")):
            r = self.run_op("nozzle_attrs_set", params)
            self.assertEqual(code, r["error"]["code"], (params, r))


if __name__ == "__main__":
    unittest.main()
