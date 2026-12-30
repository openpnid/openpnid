"""0.16.52 (issue #19): the value and the delay of a threshold and the starting output of a setpoint can name a parameter or a setpoint,
with a simple sum or difference ('SP - MOIST_DB', '30010TIC001.SP + 2', 'DELAY') instead of repeating its number; the number is worked
out at every Load, so a parameter changed at start-up moves every number that names it. A reference that names nothing is said by the
Load and by the Check. Built from nothing, so it runs in the public tree too."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
from openpnid import ctrl_refs   # noqa: E402
from openpnid import ops   # noqa: E402
from openpnid.db import ProjectDB   # noqa: E402


class ControlReferences(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-ctrlref-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        for args, cwd in ((("new", "c", "--code", "15P-DRY", "--name", "References"), self.tmp), (("init",), self.root)):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Dryer"})["data"]["id"]
        self.t = {c: self.ok("item_add", {"equipment": eq, "class": c, "name": n})["data"]["tag"] for c, n in (("CALC", "Moisture"), ("TT", "Temperature"))}
        self.ok("states_add", {"states": [{"code": "OFF", "name": "Off"}, {"code": "RUN", "name": "Running"}]})
        calc = self.t["CALC"]
        self.ok("threshold_set", {"tag": calc, "state": "*", "code": "MOIST_DB", "kind": "parameter", "value": 0.05})
        self.ok("threshold_set", {"tag": calc, "state": "*", "code": "DELAY", "kind": "parameter", "value": 60})
        self.ok("threshold_set", {"tag": calc, "state": "*", "code": "SETP", "kind": "parameter", "value": 0.5})
        self.ok("threshold_set", {"tag": calc, "state": "RUN", "code": "DRY_DONE", "condition": "<", "value": "SETP - MOIST_DB", "delay_s": "DELAY",
                                  "action": "stop the dryer"})

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ok(self, name, params, actor="engineer"):
        r = ops.run(self.root, name, params, actor=actor)
        assert r["ok"], (name, params, r)
        return r

    def row(self, code="DRY_DONE"):
        db = ProjectDB(self.root)
        try:
            return tuple(db.rows("SELECT th.value, th.value_ref, th.delay_s, th.delay_ref FROM threshold th JOIN v_tag t ON t.sub_equipment_id = th.sub_equipment_id "
                                 "WHERE t.tag15p = ? AND th.code = ?", (self.t["CALC"], code))[0])
        finally:
            db.con.close()

    def test_the_number_comes_from_the_references(self):
        value, vref, delay, dref = self.row()
        self.assertAlmostEqual(0.45, value)
        self.assertEqual("SETP - MOIST_DB", vref)
        self.assertEqual(60, delay)
        self.assertEqual("DELAY", dref)

    def test_a_parameter_changed_moves_the_threshold(self):
        self.ok("threshold_set", {"tag": self.t["CALC"], "state": "*", "code": "MOIST_DB", "kind": "parameter", "value": 0.1})
        self.assertAlmostEqual(0.4, self.row()[0])

    def test_a_reference_to_nothing_is_said(self):
        r = self.ok("threshold_set", {"tag": self.t["CALC"], "state": "RUN", "code": "WRONG", "condition": ">", "value": "NOPE + 1"})
        said = " ".join(str(x) for x in (r.get("warnings") or [])) + " ".join(str(ld.get("output") or "") for ld in r.get("loads") or [])
        self.assertIn("NOPE is not a parameter", said)
        chk = ops.run(self.root, "check", {}, actor="engineer")["data"]["issues"]
        self.assertTrue([i for i in chk if "NOPE is not a parameter" in i["message"]], chk)

    def test_a_reference_that_does_not_read_is_refused(self):
        r = ops.run(self.root, "threshold_set", {"tag": self.t["CALC"], "state": "RUN", "code": "BAD", "condition": ">", "value": "SETP * 2"},
                    actor="engineer")
        self.assertFalse(r["ok"])
        self.assertEqual("bad_reference", r["error"]["code"])

    def test_the_grammar(self):
        self.assertFalse(ctrl_refs.is_ref(3))
        self.assertFalse(ctrl_refs.is_ref("0,5"))
        self.assertTrue(ctrl_refs.is_ref("SP - DB"))
        self.assertEqual([(1, "30010TIC001.SP"), (1, "2")], ctrl_refs.parse("30010TIC001.SP + 2"))
        with self.assertRaises(ctrl_refs.RefError):
            ctrl_refs.parse("SP DB")


if __name__ == "__main__":
    unittest.main()
