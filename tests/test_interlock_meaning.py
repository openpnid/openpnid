"""The meaning of the logic of the interlocks: the condition that lets the target run, written as such (groups) or as the causes that
stop it (trips_if); what the Check says of a logic written backwards, of a type and a reset that contradict each other, of a state
where the target cannot run, of a start-up that waits for itself; the acceptance of a finding with a reason. A made-up feed tank,
built from nothing: it runs in the public tree too."""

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
from openpnid import interlock_logic as L   # noqa: E402
from openpnid import ops   # noqa: E402

ME = "engineer"


class Logic(unittest.TestCase):
    def test_from_trips_is_de_morgan(self):
        t = L.Term
        groups = L.from_trips([[t(False, "30010LS002")], [t(False, "30010TT001.HH"), t(True, "30010XV001.on")]])
        self.assertEqual("NOT 30010LS002 AND (NOT 30010TT001.HH OR 30010XV001.on)", L.text(groups))
        for low in (False, True):
            for hot in (False, True):
                for on in (False, True):
                    v = {"30010LS002": low, "30010TT001.HH": hot, "30010XV001.on": on}
                    self.assertEqual(not (low or (hot and not on)), L.evaluate(groups, v))


class Tank(unittest.TestCase):
    """BL-IN → XV → tank → pump → BL-OUT; the tank carries a low-low level switch and a temperature transmitter."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-ilmean-"))
        cls.root = cls.tmp / "c"
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        for args, cwd in ((["new", "c", "--code", "15P-DRY", "--name", "Interlocks"], cls.tmp), (["init"], cls.root)):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr
        cls.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        for code, way in (("BL-IN", "in"), ("BL-OUT", "out")):
            cls.ok("battery_limit_add", {"code": code, "name": code, "kind": "process", "direction": way})
        eq = cls.eq = cls.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        for c, name, attrs in (("TK", "Tank", None), ("XV", "Inlet valve", None), ("PU", "Pump", None), ("LS", "Low-low level", {"switch_function": "low-low"}),
                               ("TT", "Tank temperature", None), ("HS", "Emergency stop", {"function": "emergency stop"})):
            cls.ok("item_add", {"equipment": eq, "class": c, "name": name, **({"attrs": attrs} if attrs else {})})
        cls.ok("connect", {"from": "BL-IN", "to": "30010XV001"})
        cls.ok("connect", {"from": "30010XV001", "to": "30010TK001:" + cls.free("30010TK001", "inlet")})
        cls.ok("connect", {"from": "30010TK001:" + cls.free("30010TK001", "outlet"), "to": "30010PU001:" + cls.free("30010PU001", "suction")})
        cls.ok("connect", {"from": "30010PU001:" + cls.free("30010PU001", "discharge"), "to": "BL-OUT"})
        cls.ok("mount_by_role", {"item": "30010LS001", "host": "30010TK001"})
        cls.ok("mount_by_role", {"item": "30010TT001", "host": "30010TK001"})
        cls.ok("states_add", {"states": [{"code": "OFF", "name": "Off", "sort": 1}, {"code": "RUN", "name": "Running", "sort": 2}]})
        cls.ok("equipment_states_set", {"equipment": eq, "states": ["OFF", "RUN"]})
        for tag in ("30010XV001", "30010PU001"):
            for state, on in (("OFF", 0), ("RUN", 1)):
                cls.ok("setpoint_set", {"tag": tag, "state": state, "value": on, "uom": "ONOFF"})
        cls.ok("alarm_set", {"tag": "30010TT001", "state": "*", "type": "HH", "value": 80, "uom": "°C"})
        cls.ok("alarm_set", {"tag": "30010TT001", "state": "*", "type": "LL", "value": 30, "uom": "°C"})

    @classmethod
    def free(cls, tag, role):
        comps = ops.run(cls.root, "describe", {"tag": tag}, actor=ME)["data"]["components"]
        return next(c["name"] for c in comps if c["role"] == role)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def ok(cls, name, params, actor=ME, preview=False):
        r = ops.run(cls.root, name, params, actor=actor, preview=preview)
        assert r["ok"], (name, params, r)
        return r

    def tearDown(self):
        rows = json.loads((self.root / "03_schematics/ctrl/ctrl_model.json").read_text(encoding="utf-8")).get("interlocks", [])
        for r in rows:
            self.ok("control_row_delete", {"section": "interlocks", "code": r["code"]})
        (self.root / "00_management/review_decisions.json").unlink(missing_ok=True)

    def il(self, code="IL-PU", target="30010PU001", kind="interlock", actor=ME, preview=False, **kw):
        return ops.run(self.root, "interlock_set", {"code": code, "target": target, "kind": kind, **kw}, actor=actor, preview=preview)

    def found(self, part):
        r = self.ok("check", {})
        return [i for i in r["data"]["issues"] if part in i["code"]]

    # -------------------------------------------------------------------------------------------------- A1: two ways to write it
    def test_causes_become_the_condition(self):
        r = self.il(trips_if=[{"ref": "30010LS001"}, {"ref": "30010HS001"}, [{"ref": "30010TT001.HH"}, {"ref": "30010XV001.on", "not": True}]], preview=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual("NOT 30010LS001 AND NOT 30010HS001 AND (NOT 30010TT001.HH OR 30010XV001.on)", r["data"]["logic"])
        text = "\n".join(r["changes"])
        self.assertIn("30010PU001 may run only while: NOT 30010LS001; NOT 30010HS001; NOT 30010TT001.HH OR 30010XV001.on", text)
        self.assertIn("30010PU001 stops if any of: 30010LS001; 30010HS001; 30010TT001.HH AND NOT 30010XV001.on", text)
        self.assertIn("safe state: stopped", text)

    def test_the_answer_speaks_of_a_valve_as_a_valve(self):
        r = self.il(code="IL-XV", target="30010XV001", trips_if=[{"ref": "30010HS001"}])
        self.assertIn("30010XV001 may open only while: NOT 30010HS001", r["changes"])
        self.assertIn("30010XV001 closes if any of: 30010HS001", r["changes"])
        r = self.il(code="IL-XV", target="30010XV001", trips_if=[{"ref": "30010HS001"}], safe_state="on")
        self.assertIn("safe state: open", r["changes"])

    def test_groups_or_causes_not_both_and_not_neither(self):
        term = {"ref": "30010LS001", "not": True}
        self.assertEqual("bad_logic", self.il(groups=[[term]], trips_if=[term])["error"]["code"])
        self.assertEqual("missing_parameter", self.il()["error"]["code"])
        r = self.il(trips_if=[[[{"ref": "30010LS001"}], [{"ref": "30010HS001"}]]])                # an OR inside a cause
        self.assertEqual("bad_logic", r["error"]["code"])
        self.assertIn("two causes", r["error"]["message"])

    def test_a_running_state_without_on_or_off_is_told(self):
        r = self.il(groups=[[{"object": "30010XV001", "kind": "onoff"}]])
        self.assertEqual("bad_logic", r["error"]["code"])
        self.assertIn("the code is missing — on or off", r["error"]["message"])

    # --------------------------------------------------------------------------------------------- A2: a logic written backwards
    def test_dangers_without_not_are_told_and_the_right_logic_is_clean(self):
        self.il(groups=[[{"ref": "30010LS001"}, {"ref": "30010HS001"}, {"ref": "30010TT001.HH"}]])
        hits = self.found("written_without")
        self.assertEqual(1, len(hits), hits)
        for word in ("IL-PU", "30010LS001 (a low-low switch)", "30010HS001 (the emergency stop)", "30010TT001.HH (the HH alarm)", "write NOT", "trips_if"):
            self.assertIn(word, hits[0]["message"])
        self.il(trips_if=[{"ref": "30010LS001"}, {"ref": "30010HS001"}, {"ref": "30010TT001.HH"}])
        self.assertEqual([], [i for i in self.ok("check", {})["data"]["issues"] if i.get("key")])

    def test_a_trip_with_an_or_round_a_danger(self):
        groups = [[{"ref": "30010TT001.HH", "not": True}, {"ref": "state:RUN"}]]
        self.il(kind="trip", groups=groups)
        hits = [i for i in self.ok("check", {})["data"]["issues"] if (i.get("key") or "").startswith("check:interlock_or")]
        self.assertEqual(1, len(hits))
        self.assertIn("when state:RUN", hits[0]["message"])
        self.il(kind="interlock", groups=groups)                                                   # not latched, not absolute: no claim
        self.assertEqual([], [i for i in self.ok("check", {})["data"]["issues"] if (i.get("key") or "").startswith("check:interlock_or")])

    def test_accepted_with_a_reason_and_back_when_the_logic_changes(self):
        self.il(kind="permission", groups=[[{"ref": "30010LS001"}]])
        key = self.found("written_without")[0]["key"]
        r = ops.run(self.root, "review_decide", {"key": key, "what": "accept"}, actor=ME)
        self.assertEqual("reason_needed", r["error"]["code"])
        r = ops.run(self.root, "review_decide", {"key": key, "what": "accept", "text": "refill only when empty"}, actor="ai:test")
        self.assertTrue(r.get("needs_approval"), r)                                            # an AI proposes, a person decides
        self.assertEqual(1, len(self.found("written_without")))
        self.ok("review_decide", {"key": key, "what": "accept", "text": "refill only when empty"})
        r = self.ok("check", {})
        self.assertNotIn(key, [i.get("key") for i in r["data"]["issues"]])
        self.assertEqual("refill only when empty", next(i for i in r["data"]["accepted"] if i["key"] == key)["decision"]["text"])
        from openpnid.webui.status_tab import judge_section
        grey = judge_section({"to_judge": [], "accepted": r["data"]["accepted"]})                  # the tab Status: never hidden
        self.assertIn("refill only when empty", grey)
        self.assertIn("value='remove'", grey)
        self.il(kind="permission", groups=[[{"ref": "30010LS001"}], [{"ref": "30010HS001"}]])
        self.assertEqual(["logic"], self.found("written_without")[0]["changed"])

    # ---------------------------------------------------------------------------------------------------- A3: state by state
    def test_a_state_where_the_target_cannot_run(self):
        self.il(groups=[[{"ref": "state:OFF"}]])
        hits = self.found("state_table")
        self.assertEqual(1, len(hits))
        self.assertIn("commands 30010PU001 on in RUN", hits[0]["message"])
        self.assertIn("state:OFF", hits[0]["message"])

    def test_start_up_that_waits_for_itself(self):
        """The inlet valve needs the pump running, the pump needs a level, the level comes only through the valve."""
        self.il(trips_if=[{"ref": "30010LS001"}])
        self.assertEqual([], self.found("circular"))
        self.il(code="IL-XV", target="30010XV001", trips_if=[{"ref": "30010PU001.on", "not": True}])
        hits = self.found("circular")
        self.assertEqual(1, len(hits), hits)
        self.assertTrue(hits[0]["message"].startswith("possible circular wait"), hits)              # the level is a value of the process
        for word in ("30010XV001 waits for 30010PU001", "30010PU001 waits for a level in 30010TK001", "only through 30010XV001"):
            self.assertIn(word, hits[0]["message"])
        self.il(code="IL-XV", target="30010XV001", groups=[[{"ref": "30010PU001.on"}, {"ref": "state:RUN", "not": True}]])
        self.assertEqual([], self.found("circular"))

    def test_two_that_wait_for_each_other_are_proven(self):
        self.il(groups=[[{"ref": "30010XV001.on"}]])
        self.il(code="IL-XV", target="30010XV001", groups=[[{"ref": "30010PU001.on"}]])
        hits = self.found("circular")
        self.assertEqual(1, len(hits), hits)
        self.assertTrue(hits[0]["message"].startswith("circular wait"), hits)

    def test_a_low_temperature_active_at_rest(self):
        self.il(kind="trip", trips_if=[{"ref": "30010TT001.LL"}])
        hits = self.found("possible_block")
        self.assertEqual(1, len(hits), hits)
        self.assertIn("30010TT001.LL is active below 30 °C", hits[0]["message"])
        self.ok("alarm_set", {"tag": "30010TT001", "state": "RUN", "type": "LL", "used": False})
        try:
            self.assertEqual([], self.found("possible_block"))
        finally:
            self.ok("control_row_delete", {"section": "alarms", "tag": "30010TT001", "state": "RUN", "type": "LL"})

    # ------------------------------------------------------------------------------------------------------ A4: type and reset
    def test_type_and_reset(self):
        for kind, reset, n in (("trip", "auto", 1), ("trip", "manual", 0), ("interlock", "manual", 1), ("interlock", "auto", 0), ("absolute", "manual", 0), ("absolute", "auto", 0)):
            self.il(kind=kind, reset=reset, trips_if=[{"ref": "30010HS001"}])
            hits = [i for i in self.ok("check", {})["data"]["issues"] if (i.get("key") or "").startswith("check:interlock_reset")]
            self.assertEqual(n, len(hits), (kind, reset, hits))


if __name__ == "__main__":
    unittest.main()
