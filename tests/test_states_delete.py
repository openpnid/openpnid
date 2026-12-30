"""0.16.20: states_delete — a plant state taken out of the control model with what names it (setpoints, alarms, thresholds, the states of the
equipment, the thresholds that lead to it). Until now only the page Control could, and it left the rows behind. Destructive: asked by
an AI it waits for a person; from the trash, restore puts everything back. Built from nothing, so it runs in the public tree too."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO, Project, Web   # noqa: E402
from openpnid import ops   # noqa: E402
from openpnid.db import ProjectDB   # noqa: E402
from openpnid.ops import requests as rq   # noqa: E402

AI, ME = "ai:test", "engineer"
PU, TT = "30010PU001", "30010TT001"


class StatesDelete(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-states-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        for args, cwd in ((["new", "c", "--code", "15P-DRY", "--name", "States demo"], self.tmp), (["init"], self.tmp / "c")):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr
        self.root = self.tmp / "c"
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        self.eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        self.eq2 = self.ok("equipment_add", {"unit": "30010", "name": "Cleaning skid"})["data"]["id"]
        for c, name in (("TK", "Tank"), ("PU", "Pump"), ("TT", "Temperature")):
            self.ok("item_add", {"equipment": self.eq, "class": c, "name": name})
        self.ok("states_add", {"states": [{"code": "OFF", "name": "Off"}, {"code": "RUN", "name": "Running"}, {"code": "CIP", "name": "Cleaning"}]})
        self.ok("equipment_states_set", {"equipment": self.eq, "states": ["OFF", "CIP", "RUN"]})
        self.ok("equipment_states_set", {"equipment": self.eq2, "states": ["CIP"]})
        for st, v in (("RUN", 1), ("CIP", 1)):
            self.ok("setpoint_set", {"tag": PU, "state": st, "value": v, "uom": "ONOFF"})
            self.ok("alarm_set", {"tag": TT, "state": st, "type": "HH", "value": 80, "uom": "°C"})
        self.ok("threshold_set", {"tag": TT, "state": "CIP", "code": "HOT", "condition": ">", "value": 70, "uom": "°C"})
        self.ok("threshold_set", {"tag": TT, "state": "RUN", "code": "DIRTY", "condition": ">", "value": 60, "uom": "°C", "next_state": "CIP"})

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ok(self, name, params, actor=ME, preview=False):
        r = ops.run(self.root, name, params, actor=actor, preview=preview)
        self.assertTrue(r["ok"], (name, r))
        return r

    def ctrl(self):
        return json.loads((self.root / "03_schematics" / "ctrl" / "ctrl_model.json").read_text(encoding="utf-8"))

    def in_db(self):
        db = ProjectDB(self.root)
        try:
            return sorted(r["code"] for r in db.rows("SELECT code FROM plant_state WHERE code <> '*'"))
        finally:
            db.con.close()

    def names(self, c):
        return [x["code"] for x in c["states"]], [(x["tag"], x["state"]) for k in ("setpoints", "alarms", "thresholds") for x in c[k]]

    def test_a_the_preview_lists_what_names_it(self):
        before = self.ctrl()
        text = "\n".join(self.ok("states_delete", {"states": ["CIP"]}, preview=True)["changes"])
        for words in ("plant state CIP", f"setpoint {PU} / CIP", f"alarm {TT} / CIP / HH", f"threshold {TT} / CIP / HOT", f"threshold {TT} / RUN / DIRTY",
                      f"#{self.eq}", f"#{self.eq2}", "OFF, RUN"):
            self.assertIn(words, text)
        self.assertEqual(before, self.ctrl())

    def test_b_an_ai_waits_for_a_person_and_restore_puts_it_back(self):
        before = self.ctrl()
        r = ops.run(self.root, "states_delete", {"states": ["CIP"]}, actor=AI)
        self.assertTrue(r.get("needs_approval"), r)
        self.assertEqual(before, self.ctrl())
        done = rq.approve(self.root, r["request"], ME)
        self.assertTrue(done["ok"], done)
        c = self.ctrl()
        states, rows = self.names(c)
        self.assertEqual(["OFF", "RUN"], states)
        self.assertEqual([(PU, "RUN"), (TT, "RUN"), (TT, "RUN")], rows)
        self.assertNotIn("next_state", c["thresholds"][0])
        self.assertEqual([(self.eq, ["OFF", "RUN"])], [(int(x["equipment"]), x["states"]) for x in c["equipment_states"]])
        self.assertEqual(["OFF", "RUN"], self.in_db())
        self.assertEqual("plant state CIP", self.ok("deleted", {})["data"]["deleted"][0]["what"])
        self.ok("restore", {"index": 0})
        c = self.ctrl()
        self.assertEqual(["CIP", "OFF", "RUN"], self.in_db())
        self.assertEqual("CIP", next(x for x in c["thresholds"] if x["code"] == "DIRTY")["next_state"])
        self.assertEqual({self.eq: ["OFF", "CIP", "RUN"], self.eq2: ["CIP"]}, {int(x["equipment"]): x["states"] for x in c["equipment_states"]})
        self.assertEqual(sorted(self.names(before)[1]), sorted(self.names(c)[1]))
        self.assertEqual([], self.ok("deleted", {})["data"]["deleted"])

    def test_c_refusals(self):
        for states, code in ((["NIGHT"], "unknown_state"), (["*"], "unknown_state"), ([], "missing_parameter"), (["CIP", "NIGHT"], "unknown_state")):
            before = self.ctrl()
            r = ops.run(self.root, "states_delete", {"states": states}, actor=ME)
            self.assertFalse(r["ok"], (states, r))
            self.assertEqual(code, r["error"]["code"], (states, r["error"]))
            self.assertEqual(before, self.ctrl())

    def test_d_an_interlock_is_never_rewritten(self):
        self.ok("interlock_set", {"code": "IL-HOT", "target": PU, "kind": "trip", "groups": [[{"ref": f"{TT}.HOT", "not": True}]]})
        text = "\n".join(self.ok("states_delete", {"states": ["CIP"]}, preview=True)["changes"])
        self.assertIn(f"interlock IL-HOT: {TT}.HOT", text)                              # its only row goes: said, the interlock stays
        self.ok("interlock_set", {"code": "IL-CIP", "target": PU, "kind": "permission", "groups": [[{"ref": "state:CIP", "not": True}]]})
        before = self.ctrl()
        for preview in (True, False):
            r = ops.run(self.root, "states_delete", {"states": ["CIP"]}, actor=ME, preview=preview)
            self.assertFalse(r["ok"], r)
            self.assertIn("IL-CIP", r["error"]["message"])
        self.assertEqual(before, self.ctrl())

    def test_e_two_at_once(self):
        self.ok("states_delete", {"states": ["cip", "RUN", "CIP"]})
        states, rows = self.names(self.ctrl())
        self.assertEqual((["OFF"], []), (states, rows))
        self.assertEqual(2, len(self.ok("deleted", {})["data"]["deleted"]))

    def test_f_the_cross_of_the_page(self):
        """0.16.22: the × of a state in the page Control takes its rows too, after a page that lists them."""
        self.ok("states_add", {"states": [{"code": "SPARE", "name": "Never used"}]})
        p = Project(self.root)
        p.load_all()
        w = Web(p)
        try:
            at = {x["code"]: i for i, x in enumerate(p.model("ctrl")["states"])}
            st, _h, body = w.post(f"/model/ctrl/states/{at['CIP']}/delete", {})
            self.assertEqual(200, st)
            for words in (f"setpoint {PU} / CIP", f"alarm {TT} / CIP / HH", f"threshold {TT} / CIP / HOT", "name='confirm'"):
                self.assertTrue(words in body, words)
            self.assertIn("CIP", [x["code"] for x in p.model("ctrl")["states"]])              # nothing yet
            st, _h, _b = w.post(f"/model/ctrl/states/{at['CIP']}/delete", {"confirm": "1"})
            self.assertEqual(303, st)
            states, rows = self.names(p.model("ctrl"))
            self.assertEqual((["OFF", "RUN", "SPARE"], [(PU, "RUN"), (TT, "RUN"), (TT, "RUN")]), (states, rows))
            self.assertEqual("plant state CIP", p.model("pfd")["_trash"][-1]["what"])
            w.post("/model/ctrl/states/2/delete", {})                                         # nothing names it: no page in between
            self.assertEqual(["OFF", "RUN"], [x["code"] for x in p.model("ctrl")["states"]])
            r = ops.run(p.root, "interlock_set", {"code": "IL-RUN", "target": PU, "kind": "permission", "groups": [[{"ref": "state:RUN"}]]}, actor=ME)
            self.assertTrue(r["ok"], r)
            for confirm in ({}, {"confirm": "1"}):
                st, _h, body = w.post("/model/ctrl/states/1/delete", confirm)
                self.assertEqual(409, st)
                self.assertTrue("IL-RUN" in body)
            self.assertEqual(["OFF", "RUN"], [x["code"] for x in p.model("ctrl")["states"]])
        finally:
            w.close()
            p.cleanup()


if __name__ == "__main__":
    unittest.main()
