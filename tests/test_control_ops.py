"""0.15.139 (V1 of the AI operations): the rows of the control model written through the operations — setpoint_set, alarm_set,
threshold_set, equipment_states_set, control_row_delete, control. Decision D1 (24/12): a row an AI writes is proposed
until a person confirms it; the Check says how many. Built from nothing, so it runs in the public tree too."""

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


class ControlOps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-ctrl-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        for args, cwd in ((["new", "c", "--code", "15P-DRY", "--name", "Control demo"], cls.tmp), (["init"], cls.tmp / "c")):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr
        ai_writes_directly(cls.tmp / "c")
        cls.root = cls.tmp / "c"
        cls.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = cls.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})
        cls.eq = eq["data"].get("id") or eq["data"].get("equipment")
        for cls_, name in (("TK", "Feed tank"), ("PU", "Feed pump"), ("TT", "Tank temperature")):
            cls.ok("item_add", {"equipment": cls.eq, "class": cls_, "name": name})
        cls.ok("states_add", {"states": [{"code": "OFF", "name": "Off"}, {"code": "RUN", "name": "Running"}]})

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

    def ctrl(self):
        import json
        return json.loads((self.root / "03_schematics" / "ctrl" / "ctrl_model.json").read_text(encoding="utf-8"))

    def test_1_an_ai_writes_proposed_rows(self):
        r = self.run_op("equipment_states_set", {"equipment": self.eq, "states": ["OFF", "RUN"]})
        self.assertTrue(r["ok"], r)
        r = self.run_op("setpoint_set", {"tag": "30010PU001", "state": "RUN", "value": 1, "uom": "ONOFF"})
        self.assertTrue(r["ok"], r)
        self.assertEqual("added", r["data"]["result"])
        r = self.run_op("alarm_set", {"tag": "30010TT001", "state": "*", "type": "HH", "value": 80, "uom": "°C"})
        self.assertTrue(r["ok"], r)
        c = self.ctrl()
        self.assertEqual("proposed", c["setpoints"][0]["status"])
        self.assertEqual("proposed", c["alarms"][0]["status"])
        self.assertEqual("proposed", c["equipment_states"][0]["status"])
        chk = ops.run(self.root, "check", {}, actor=ME)
        warn = [i["message"] for i in chk["data"]["issues"] if "proposed by an AI" in i["message"]]
        self.assertTrue(warn and warn[0].startswith("3 control row(s) proposed by an AI"), chk["data"]["issues"])
        seen = ops.run(self.root, "control", {}, actor=AI)
        self.assertEqual(1, len(seen["data"]["setpoints"]))

    def test_2_the_limits(self):
        cases = (("setpoint_set", {"tag": "30010TT001", "state": "RUN", "value": 1}, "refused"),           # a probe has no setpoint
                 ("setpoint_set", {"tag": "30010PU001", "state": "NIGHT", "value": 1}, "unknown_state"),
                 ("setpoint_set", {"tag": "30010PU001", "state": "*", "value": 1}, "unknown_state"),       # * only for alarms and thresholds
                 ("setpoint_set", {"tag": "30010XX999", "state": "RUN", "value": 1}, "unknown_tag"),
                 ("alarm_set", {"tag": "30010TT001", "state": "RUN", "type": "HHH"}, "bad_option"),
                 ("setpoint_set", {"tag": "30010PU001", "state": "RUN", "value": 1, "status": "confirmed"}, "ai_cannot_confirm"),
                 ("equipment_states_set", {"states": ["RUN"]}, "missing_parameter"))
        for name, params, code in cases:
            r = self.run_op(name, params)
            self.assertFalse(r["ok"], (name, params, r))
            self.assertEqual(code, r["error"]["code"], (name, params, r["error"]))

    def test_3_a_person_confirms(self):
        r = self.run_op("setpoint_set", {"tag": "30010PU001", "state": "RUN", "value": 1, "uom": "ONOFF", "status": "confirmed"}, actor=ME)
        self.assertTrue(r["ok"], r)
        self.assertNotIn("status", self.ctrl()["setpoints"][0])
        r = self.run_op("setpoint_set", {"tag": "30010PU001", "state": "OFF", "value": 0, "uom": "ONOFF"}, actor=ME)
        self.assertTrue(r["ok"], r)
        self.assertEqual(2, len(self.ctrl()["setpoints"]))

    def test_4_preview_writes_nothing_and_delete_waits_for_a_person(self):
        before = self.ctrl()
        r = self.run_op("threshold_set", {"tag": "30010TT001", "state": "RUN", "code": "HOT", "condition": ">", "value": 75, "action": "stop the pump"}, preview=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual(before, self.ctrl())
        r = self.run_op("control_row_delete", {"section": "setpoints", "tag": "30010PU001", "state": "OFF"})
        self.assertTrue(r.get("needs_approval"), r)
        self.assertEqual(before, self.ctrl())
        r = self.run_op("control_row_delete", {"section": "setpoints", "tag": "30010PU001", "state": "OFF"}, actor=ME)
        self.assertTrue(r["ok"], r)
        self.assertEqual(["RUN"], [x["state"] for x in self.ctrl()["setpoints"]])
        r = self.run_op("control_row_delete", {"section": "setpoints", "tag": "30010PU001", "state": "OFF"}, actor=ME)
        self.assertEqual("unknown_row", r["error"]["code"])

    def test_5_states_and_what_stays_outside(self):
        r = self.run_op("equipment_states_set", {"equipment": self.eq, "states": ["OFF"]}, actor=ME)
        self.assertTrue(r["ok"], r)
        self.assertIn({"tag": "30010PU001", "kind": "setpoint", "state": "RUN"}, r["data"]["outside"])
        self.run_op("equipment_states_set", {"equipment": self.eq, "states": ["OFF", "RUN"]}, actor=ME)
        mine = self.run_op("control", {"tag": "30010PU001"})
        self.assertEqual(1, len(mine["data"]["setpoints"]))
        self.assertEqual(1, len(self.run_op("control", {"equipment": self.eq})["data"]["equipment_states"]))


    def test_6_an_interlock_with_structured_logic(self):
        """0.15.142 (D2): the logic as groups (ANDed) of terms (ORed); the file keeps the canonical text; proposed when an AI writes."""
        groups = [[{"ref": "30010TT001.HH", "not": True}], [{"object": "30010TT001", "kind": "alarm", "code": "H", "not": True}, {"ref": "state:OFF"}]]
        r = self.run_op("interlock_set", {"code": "IL-PU-HOT", "target": "30010PU001", "kind": "trip", "groups": groups,
                                          "description": "Stop the pump on high temperature"})
        self.assertTrue(r["ok"], r)
        self.assertEqual("NOT 30010TT001.HH AND (NOT 30010TT001.H OR state:OFF)", r["data"]["logic"])
        self.assertEqual(["g1t1", "g2t1", "g2t2"], [x["id"] for g in r["data"]["groups"] for x in g["terms"]])
        il = self.ctrl()["interlocks"][0]
        self.assertEqual(("NOT 30010TT001.HH AND (NOT 30010TT001.H OR state:OFF)", "proposed"), (il["logic"], il["status"]))
        seen = self.run_op("control", {"tag": "30010PU001"})["data"]["interlocks"]
        self.assertEqual("alarm", seen[0]["groups"][0]["terms"][0]["kind"])
        from openpnid import reliability
        self.assertEqual([], reliability.problems())
        self.assertEqual(["30010TT001.HH", "30010TT001.H", "state:OFF"], [e["ref"] for e in reliability.basic_events(seen[0]["groups"])])
        val = self.run_op("control_validate", {"equipment": self.eq})
        self.assertTrue(any("proposed by an AI" in i["message"] for i in val["data"]["issues"]), val)

    def test_7_interlock_refusals(self):
        bad = (({"groups": [[{"ref": "30010TT001.HH"}], [{"ref": "30010TT001.HH"}]]}, "bad_logic"),          # a term twice
               ({"groups": [[{"ref": "pump on"}]]}, "bad_logic"),
               ({"groups": []}, "bad_logic"),
               ({"groups": [[{"ref": "30010TT001.HH"}]], "kind": "maybe"}, "bad_option"),
               ({"groups": [[{"ref": "30010TT001.HH"}]], "target": "30010TT001"}, "refused"))                 # a probe is not interlocked
        for extra, code in bad:
            params = dict({"code": "IL-X", "target": "30010PU001", "kind": "trip"}, **extra)
            r = self.run_op("interlock_set", params)
            self.assertFalse(r["ok"], (params, r))
            self.assertEqual(code, r["error"]["code"], (params, r["error"]))

    def test_8_a_loop(self):
        self.ok("item_add", {"equipment": self.eq, "class": "LOOP", "name": "Temperature loop"})
        loop = next(s for e in self.pfd()["equipment"] for s in e.get("sub", []) if s["class"] == "LOOP")["tag"]
        r = self.run_op("loop_set", {"loop": loop, "pv": "30010TT001", "outputs": [{"tag": "30010PU001"}]}, actor=ME)
        self.assertTrue(r["ok"], r)
        rec = next(s for e in self.pfd()["equipment"] for s in e.get("sub", []) if s["class"] == "LOOP")
        self.assertEqual(("30010TT001", [{"tag": "30010PU001"}]), (rec["pv"], rec["outputs"]))
        r = self.run_op("loop_set", {"loop": "30010TT001", "pv": "30010TT001"})
        self.assertEqual("unknown_loop", r["error"]["code"])
        self.assertEqual("30010TIC001", rec["tag"])                                     # the letters come from the pv: a new tag
        r = self.run_op("loop_set", {"loop": rec["tag"], "outputs": [{"tag": "30010PU001", "range_low": 60, "range_high": 40}]})
        self.assertEqual("refused", r["error"]["code"])

    def pfd(self):
        import json
        return json.loads((self.root / "03_schematics" / "pfd" / "pfd_model.json").read_text(encoding="utf-8"))


class UtilityMadeInside(ControlOps):
    """0.15.141 (D7 = b, BUG-07): a utility made inside the plant — a vacuum line on a nozzle of a compressor leads back to its
    source; between two tanks it does not."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ok("item_add", {"equipment": cls.eq, "class": "CP", "name": "Vacuum pump"})
        cls.ok("item_add", {"equipment": cls.eq, "class": "TK", "name": "Receiver"})
        cls.ok("piping_setup", {"pipe_classes": ["A1"]})

    def lead_back(self):
        chk = ops.run(self.root, "check", {}, actor=ME)
        return [i["message"] for i in chk["data"]["issues"] if "do not lead back" in i["message"]]

    def test_1_vacuum_between_two_tanks(self):
        self.ok("connect", {"from": "30010TK002:outlet", "to": "30010TK001:inlet", "service": "VAC"})
        self.assertEqual(1, len(self.lead_back()))

    def test_2_the_compressor_makes_it(self):
        self.ok("component_add", {"item": "30010TK002", "role": "vent"})
        self.ok("connect", {"from": "30010TK002:vent", "to": "30010CP001:suction", "service": "VAC"})
        warns = self.lead_back()
        self.assertEqual(1, len(warns))                       # only the line between the tanks (a network of its own)
        self.assertIn("utility line(s) 0001 ", warns[0])

    test_1_an_ai_writes_proposed_rows = test_2_the_limits = test_3_a_person_confirms = None
    test_4_preview_writes_nothing_and_delete_waits_for_a_person = test_5_states_and_what_stays_outside = None
    test_6_an_interlock_with_structured_logic = test_7_interlock_refusals = test_8_a_loop = None


if __name__ == "__main__":
    unittest.main()
