"""0.15.99: what an AI met building a new project through the operations — option values written with their short code
(fail_position FC), the jacket nozzles reported by the Check, a sample point on a tap reported as perhaps belonging in the line,
the inlet of a mounted relief valve listed as unconnected, two operations with two rules on a second nozzle of the same role,
and the message of an init that cannot open its database."""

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


class NewProjectFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-fixes-"))
        cls.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        r = subprocess.run([sys.executable, "-m", "openpnid", "new", "demo", "--code", "15P-DRY", "--name", "Drying demo"],
                           cwd=cls.tmp, env=cls.env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, r.stdout + r.stderr
        cls.root = cls.tmp / "demo"
        r = subprocess.run([sys.executable, "-m", "openpnid", "init"], cwd=cls.root, env=cls.env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, r.stdout + r.stderr
        ai_writes_directly(cls.root)
        cls.do("units_add", {"cells": [{"code": "30", "name": "Process"}], "units": [{"cell": "30", "code": "010", "name": "Drying"}]})
        cls.do("equipment_add", {"unit": "30010", "name": "Feed tank"})
        for cls_, name, attrs in (("TK", "Feed tank", {"jacket": "full jacket"}), ("TK", "Buffer tank", {}), ("XV", "Outlet valve", {}),
                                  ("PSV", "Relief", {}), ("SMP", "Sample", {}), ("PU", "Pump", {}), ("TT", "Temp 1", {}), ("TT", "Temp 2", {})):
            cls.do("item_add", {"equipment": 1, "class": cls_, "name": name, "attrs": attrs})

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def do(cls, name, params=None, ok=True, preview=False):
        r = ops.run(cls.root, name, params or {}, actor="ai:test", preview=preview)
        assert r["ok"] == ok, json.dumps(r, ensure_ascii=False)[:1500]
        return r

    def messages(self):
        return [i["message"] for i in self.do("check")["data"]["issues"]]

    def test_option_short_code(self):
        self.do("attrs_set", {"tag": "30010XV001", "attrs": {"fail_position": "FO"}})
        d = self.do("describe", {"tag": "30010XV001"})["data"]
        self.assertIn("FO (fail open)", json.dumps(d, ensure_ascii=False))
        self.do("attrs_set", {"tag": "30010XV001", "attrs": {"fail_position": "fail last"}})
        self.assertIn("FL (fail last)", json.dumps(self.do("describe", {"tag": "30010XV001"})["data"], ensure_ascii=False))
        bad = self.do("attrs_set", {"tag": "30010XV001", "attrs": {"fail_position": "FX"}}, ok=False)
        self.assertEqual(bad["error"]["code"], "bad_option")
        self.assertIn("FC (fail close)", bad["error"]["message"])
        self.assertIn("short code", bad["error"]["message"])
        spec = next(a for a in self.do("class_info", {"class": "XV"})["data"]["attributes"] if a["key"] == "fail_position")
        self.assertIn({"value": "FC (fail close)", "code": "FC", "label": "fail close"}, spec["choices"])

    def test_jacket_nozzles_are_expected(self):
        msgs = self.messages()
        self.assertFalse([m for m in msgs if "30010TK001" in m and "not expected" in m], msgs)
        self.do("component_add", {"item": "30010TK002", "role": "jacket_in"})        # no jacket on this one: still reported
        self.assertTrue([m for m in self.messages() if "30010TK002" in m and "jacket_in" in m and "not expected" in m])

    def test_sample_point_on_a_tap(self):
        self.do("connect", {"from": "30010TK001:N2", "to": "30010PU001:N1", "service": "PROD"})
        self.do("mount", {"item": "30010SMP001", "on": "L1"})
        self.assertFalse([m for m in self.messages() if "30010SMP001" in m and "belongs in the line" in m])

    def test_mounted_relief_valve_and_second_probe(self):
        self.do("mount_by_role", {"item": "30010PSV001", "host": "30010TK002"})
        refs = {o["ref"] for o in self.do("orphans")["data"]["orphans"]}
        self.assertNotIn("30010PSV001:N1", refs)             # its inlet mates with the tank
        self.assertIn("30010PSV001:N2", refs)                # the outlet still needs its line
        progress = {p["label"]: p for p in self.do("status")["data"].get("progress", [])}
        noz = progress.get("nozzles joined to a line")
        if noz:
            self.assertLessEqual(noz["done"], noz["total"])
        # two temperature probes: mount_by_role and component_add follow the same rule
        a = self.do("mount_by_role", {"item": "30010TT001", "host": "30010TK002"})["changes"]
        b = self.do("mount_by_role", {"item": "30010TT002", "host": "30010TK002"})["changes"]
        self.assertTrue(any("temperature_probe" in x for x in a) and any("temperature_probe" in x for x in b))
        self.do("component_add", {"item": "30010TK002", "role": "temperature_probe"})
        self.do("component_add", {"item": "30010TK002", "role": "sample"})
        again = self.do("component_add", {"item": "30010TK002", "role": "sample"}, ok=False)
        self.assertEqual(again["error"]["code"], "duplicate")

    def test_init_says_where_the_database_is(self):
        blocker = self.tmp / "a-file"
        blocker.write_text("x", encoding="utf-8")
        env = dict(self.env, OPENPNID_DB_DIR=str(blocker / "db"))
        r = subprocess.run([sys.executable, "-m", "openpnid", "init"], cwd=self.root, env=env, capture_output=True, text=True, encoding="utf-8")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("cannot open the database", r.stderr)
        self.assertIn(str(blocker / "db"), r.stderr)
        self.assertIn("XDG_DATA_HOME", r.stderr)
        self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
