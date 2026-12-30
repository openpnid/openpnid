"""0.16.3 (V5 of the AI operations): streams, utilities and the recorded balance through the operations — stream_set, utility_add,
substances_add, balance_set, consumption_set. What an AI writes without a document is an assumption. Built from nothing."""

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


class BalanceOps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-bal-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        for args, cwd in ((["new", "b", "--code", "15P-DRY", "--name", "Balance demo"], cls.tmp), (["init"], cls.tmp / "b")):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr
        ai_writes_directly(cls.tmp / "b")
        cls.root = cls.tmp / "b"
        cls.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}],
                             "units": [{"cell": "30", "code": "010", "name": "Feed"}, {"cell": "30", "code": "020", "name": "Evaporation"}]})
        cls.eq1 = cls.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        cls.eq2 = cls.ok("equipment_add", {"unit": "30020", "name": "Evaporator"})["data"]["id"]
        cls.ok("cases_add", {"cases": [{"code": "NOM", "name": "Nominal"}]})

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

    def bal(self):
        return json.loads((self.root / "02_calculations" / "balances" / "balance_model.json").read_text(encoding="utf-8"))

    def test_1_streams(self):
        r = self.run_op("stream_set", {"level": "BFD", "number": "B01", "name": "Feed to evaporation", "kind": "process", "from": "010", "to": "020"})
        self.assertTrue(r["ok"], r)
        r = self.run_op("stream_set", {"level": "PFD", "number": "12", "name": "Feed", "from": str(self.eq1), "to": str(self.eq2)})
        self.assertTrue(r["ok"], r)
        r = self.run_op("stream_set", {"level": "PFD", "number": "12", "fluid": "Raw material"})
        self.assertTrue(r["ok"], r)
        pfd = json.loads((self.root / "03_schematics" / "pfd" / "pfd_model.json").read_text(encoding="utf-8"))
        self.assertEqual([{"number": "12", "name": "Feed", "from": self.eq1, "to": self.eq2, "fluid": "Raw material"}], pfd["streams"])
        self.assertEqual("missing_parameter", self.run_op("stream_set", {"level": "PFD", "number": "13", "name": "x"})["error"]["code"])

    def test_2_the_values_of_a_stream(self):
        self.ok("substances_add", {"substances": [{"code": "water", "name": "Water"}, {"code": "solids"}]})
        r = self.run_op("balance_set", {"stream": "12", "case": "NOM", "values": {"mass_flow": 1000, "temperature": 60}, "composition": {"water": 0.8, "solids": 0.2}})
        self.assertTrue(r["ok"], r)
        r = self.run_op("balance_set", {"stream": "12", "case": "NOM", "values": {"temperature": 65}, "source": "BOD"})
        self.assertTrue(r["ok"], r)
        v = self.bal()["streams"]["12"]["NOM"]
        self.assertEqual([1000, "assumption"], v["mass_flow"])
        self.assertEqual([65, "BOD"], v["temperature"])
        self.assertEqual([0.8, "assumption"], v["composition"]["water"])
        for params, code in (({"stream": "99", "case": "NOM", "values": {"mass_flow": 1}}, "unknown_stream"),
                             ({"stream": "12", "case": "MAX", "values": {"mass_flow": 1}}, "refused"),
                             ({"stream": "12", "case": "NOM", "values": {"colour": 1}}, "unknown_attribute"),
                             ({"stream": "12", "case": "NOM", "composition": {"water": 1.5}}, "refused"),
                             ({"stream": "12", "case": "NOM", "values": {"mass_flow": 1}, "source": "vendor"}, "bad_source")):
            r = self.run_op("balance_set", params)
            self.assertEqual(code, r["error"]["code"], (params, r))

    def test_3_utilities_and_consumptions(self):
        r = self.run_op("utility_add", {"code": "STEAM", "name": "Low pressure steam", "uom": "kg/h"})
        self.assertTrue(r["ok"], r)
        r = self.run_op("consumption_set", {"equipment": self.eq2, "case": "NOM", "values": {"STEAM": 66}, "source": "vendor"})
        self.assertTrue(r["ok"], r)
        self.assertEqual({"NOM": {"STEAM": [66, "vendor"]}}, self.bal()["consumptions"][str(self.eq2)])
        self.assertEqual("unknown_utility", self.run_op("consumption_set", {"equipment": self.eq2, "case": "NOM", "values": {"CW": 1}})["error"]["code"])


if __name__ == "__main__":
    unittest.main()
