"""0.16.32 (issue #25): interlock_set refuses a term the object cannot have, with the form to write. Up to 0.16.31 a level switch
written `30010LS001.on` was accepted and loaded; only the Check found the error afterwards (behaviour 'switch' has no has_onoff), so a
person approving the proposal of an AI put an error into the project. Built from nothing (public tree)."""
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


class InterlockTerms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-ilterms-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        cls.root = cls.tmp / "c"
        for args, cwd in ((("new", "c", "--code", "15P-DRY", "--name", "Interlock terms"), cls.tmp), (("init",), cls.root)):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr
        cls.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = cls.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        cls.t = {c: cls.ok("item_add", {"equipment": eq, "class": c, "name": n})["data"]["tag"]
                 for c, n in (("TK", "Tank"), ("LS", "Low level"), ("PU", "Feed pump"), ("XV", "Outlet valve"), ("TT", "Temperature"))}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def ok(cls, name, params):
        r = ops.run(cls.root, name, params, actor="engineer")
        assert r["ok"], (name, params, r)
        return r

    def ctrl(self):
        f = self.root / "03_schematics" / "ctrl" / "ctrl_model.json"
        return f.read_text(encoding="utf-8") if f.exists() else ""

    def refused(self, target, ref, *words):
        before = self.ctrl()
        r = ops.run(self.root, "interlock_set", {"code": "IL-TEST", "target": target, "kind": "interlock", "groups": [[{"ref": ref, "not": True}]]},
                    actor="ai:test")
        self.assertFalse(r["ok"], r)
        self.assertEqual("bad_logic", r["error"]["code"], r)
        for w in words:
            self.assertIn(w, r["error"]["message"])
        self.assertEqual(before, self.ctrl(), "a refusal writes nothing")

    def test_a_switch_with_on_is_refused_with_the_form_to_write(self):
        ls = self.t["LS"]
        self.refused(self.t["PU"], f"{ls}.on", f"{ls} is a switch", "write the tag alone")

    def test_an_alarm_on_an_object_that_has_none(self):
        self.refused(self.t["XV"], f"{self.t['PU']}.HH", f"{self.t['PU']}.HH", "has_alarm")

    def test_the_right_forms_pass(self):
        self.ok("interlock_set", {"code": "IL-PU-LOW", "target": self.t["PU"], "kind": "interlock", "groups": [[{"ref": self.t["LS"], "not": True}]]})
        self.ok("interlock_set", {"code": "IL-XV-PU", "target": self.t["XV"], "kind": "interlock", "groups": [[{"ref": f"{self.t['PU']}.on"}]]})
        self.ok("interlock_set", {"code": "IL-PU-HOT", "target": self.t["PU"], "kind": "interlock",
                                  "groups": [[{"ref": f"{self.t['TT']}.HH", "not": True}]]})        # an alarm of a transmitter: its name is checked at the Load


if __name__ == "__main__":
    unittest.main()
