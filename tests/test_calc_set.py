"""0.16.51 (issue #20): an operation writes the formula, the inputs and the output of a calculated variable (CALC) — calc_set, by tag or
by CODE.role of a typical — checked before it is written, as the form does. Up to 0.16.50 only the form of the object could, so an AI
could not propose a formula. Built from nothing, so it runs in the public tree too."""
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

CODE = "EVAP_STAGE"


class CalcSet(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-calcset-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        for args, cwd in ((("new", "c", "--code", "15P-DRY", "--name", "Calc set"), self.tmp), (("init",), self.root)):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr
        ai_writes_directly(self.root)
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Dryer"})["data"]["id"]
        self.t = {c: self.ok("item_add", {"equipment": eq, "class": c, "name": n})["data"]["tag"] for c, n in (("TT", "Outlet temperature"), ("CALC", "Moisture"))}
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        pfd["typicals"] = [{"code": CODE, "name": "Stage", "sub": [{"class": "TT", "role": "t_out", "name": "Temperature {n}"},
                                                                    {"class": "CALC", "role": "moisture", "name": "Moisture {n}"}]}]
        pfd["equipment"].append({"unit": "30010", "name": "Stage 1", "typical": CODE, "n": 1})
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        r = subprocess.run([sys.executable, "-m", "openpnid", "load", "03_schematics/pfd/pfd_model.json", "--prune"], cwd=self.root, env=env,
                           capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, r.stdout + r.stderr

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ok(self, name, params, preview=False, actor="engineer"):
        r = ops.run(self.root, name, params, actor=actor, preview=preview)
        assert r["ok"], (name, params, r)
        return r

    def calc(self, tag):
        db = ProjectDB(self.root)
        try:
            row = db.rows("SELECT c.output_alias, c.output_uom, c.formula FROM calc c JOIN v_tag t ON t.sub_equipment_id = c.sub_equipment_id WHERE t.tag15p = ?", (tag,))
            ins = db.rows("SELECT ci.alias, ci.kind, ci.uom FROM calc_input ci JOIN v_tag t ON t.sub_equipment_id = ci.calc_id WHERE t.tag15p = ? ORDER BY ci.sort", (tag,))
            return (tuple(row[0]) if row else None), [tuple(r) for r in ins]
        finally:
            db.con.close()

    def params(self, tag):
        return {"tag": tag, "formula": "MO = (T - DB) * 2", "output": {"alias": "MO", "uom": "%"},
                "inputs": [{"alias": "T", "kind": "signal", "source": self.t["TT"], "uom": "°C"}, {"alias": "DB", "kind": "parameter", "uom": "°C"}]}

    def test_written_and_loaded(self):
        pre = self.ok("calc_set", self.params(self.t["CALC"]), preview=True, actor="ai:test")
        self.assertIn("formula '—' → 'MO = (T - DB) * 2'", " ".join(pre["changes"]))
        self.ok("calc_set", self.params(self.t["CALC"]), actor="ai:test")
        row, ins = self.calc(self.t["CALC"])
        self.assertEqual(("MO", "%", "MO = (T - DB) * 2"), row)
        self.assertEqual([("T", "signal", "°C"), ("DB", "parameter", "°C")], ins)

    def test_a_wrong_formula_is_refused_and_nothing_written(self):
        p = self.params(self.t["CALC"])
        p["formula"] = "MO = (T - X) * 2"
        r = ops.run(self.root, "calc_set", p, actor="ai:test")
        self.assertFalse(r["ok"])
        self.assertEqual("bad_formula", r["error"]["code"])
        self.assertIn("X", r["error"]["message"])
        self.assertIsNone(self.calc(self.t["CALC"])[0] and self.calc(self.t["CALC"])[0][2])

    def test_only_on_a_calc(self):
        r = ops.run(self.root, "calc_set", {"tag": self.t["TT"], "formula": "A = 1"}, actor="engineer")
        self.assertEqual("wrong_class", r["error"]["code"])

    def test_in_a_typical_by_role(self):
        p = self.params(f"{CODE}.moisture")
        p["inputs"][0]["source"] = "t_out"
        self.ok("calc_set", p)
        pfd = json.loads((self.root / "03_schematics" / "pfd" / "pfd_model.json").read_text(encoding="utf-8"))
        rec = next(s for s in pfd["typicals"][0]["sub"] if s["role"] == "moisture")
        self.assertEqual("MO = (T - DB) * 2", rec["formula"])
        inst = next(e for e in pfd["equipment"] if e.get("typical") == CODE)["tags"]["moisture"]
        self.assertEqual("MO = (T - DB) * 2", self.calc(inst)[0][2])


if __name__ == "__main__":
    unittest.main()
