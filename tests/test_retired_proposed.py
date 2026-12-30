"""0.16.17 (I-045): the Check counts the values written by an AI and not confirmed yet on the ACTIVE objects only. An object that was
deleted stays in the database as a retired tag, with its attributes and (when the file still names it) its control rows: nobody can
confirm them any more, so they are not work to do. Built from nothing, so it runs in the public tree too."""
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


class RetiredProposed(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-retired-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        for args, cwd in ((["new", "c", "--code", "15P-DRY", "--name", "Retired demo"], self.tmp), (["init"], self.tmp / "c")):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr
        ai_writes_directly(self.tmp / "c")
        self.root = self.tmp / "c"
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        self.ok("states_add", {"states": [{"code": "OFF", "name": "Off"}, {"code": "RUN", "name": "Running"}]})
        self.eq = {}
        for name in ("Feed tank", "Old tank"):
            self.eq[name] = self.ok("equipment_add", {"unit": "30010", "name": name})["data"]["id"]
            for cls, what in (("TK", "vessel"), ("PU", "pump"), ("TT", "temperature")):
                self.ok("item_add", {"equipment": self.eq[name], "class": cls, "name": f"{name} {what}"})

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ok(self, name, params, actor=ME):
        r = ops.run(self.root, name, params, actor=actor)
        self.assertTrue(r["ok"], (name, r))
        return r

    def issues(self, words):
        return [i["message"] for i in self.ok("check", {})["data"]["issues"] if words in i["message"]]

    def drop_from_the_file(self, eq_id):
        """The equipment taken out of the PFD model by hand, then the Load: the control rows still name its objects."""
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        d = json.loads(f.read_text(encoding="utf-8"))
        d["equipment"] = [e for e in d["equipment"] if e.get("id") != eq_id]
        f.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        r = subprocess.run([sys.executable, "-m", "openpnid", "load", "03_schematics/pfd/pfd_model.json", "--prune"], cwd=self.root, env=env,
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, r.returncode, r.stdout + r.stderr)

    def test_attributes(self):
        for tag in ("30010TK001", "30010TK002"):
            self.ok("attrs_set", {"tag": tag, "attrs": {"design_temperature": 90}}, actor=AI)
        self.assertEqual(2, len(self.issues("proposed attribute(s)")))
        self.drop_from_the_file(self.eq["Old tank"])
        left = self.issues("proposed attribute(s)")
        self.assertEqual(1, len(left), left)
        self.assertTrue(left[0].startswith("warn: 30010TK001") or left[0].startswith("30010TK001"), left)

    def test_control_rows(self):
        for n, name in ((1, "Feed tank"), (2, "Old tank")):
            self.ok("equipment_states_set", {"equipment": self.eq[name], "states": ["OFF", "RUN"]}, actor=AI)
            self.ok("setpoint_set", {"tag": f"30010PU00{n}", "state": "RUN", "value": 1, "uom": "ONOFF"}, actor=AI)
            self.ok("alarm_set", {"tag": f"30010TT00{n}", "state": "*", "type": "HH", "value": 80, "uom": "°C"}, actor=AI)
            self.ok("threshold_set", {"tag": f"30010TT00{n}", "state": "*", "code": "WARM", "condition": ">", "value": 60, "uom": "°C"}, actor=AI)
            self.ok("interlock_set", {"code": f"IL-{n}", "target": f"30010PU00{n}", "kind": "trip", "groups": [[{"ref": f"30010TT00{n}.HH"}]]}, actor=AI)
        before = self.issues("proposed by an AI")
        self.assertTrue(before and "10 control row(s)" in before[0], before)
        self.drop_from_the_file(self.eq["Old tank"])
        after = self.issues("proposed by an AI")
        self.assertTrue(after and "5 control row(s)" in after[0], after)
        for gone in ("30010PU002", "30010TT002", "Old tank", "IL-2"):
            self.assertNotIn(gone, after[0])
        self.assertTrue(self.issues("still referenced"))          # the rows left in the file are said by their own message


if __name__ == "__main__":
    unittest.main()
