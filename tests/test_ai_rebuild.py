"""0.16.6: the test bench of the plan of the missing AI operations — the tutorial of the help (15P-DRY, chapter Worked example) built
again from an empty project ONLY through the operations, as an AI (ai:test), the way an assistant would: units, battery limits,
BFD and PFD streams, utilities, equipment, items and nozzles, mounts, the balance, the control model, an interlock with its logic
structured, the loop, the lines with their data, the signals. At the end the project has the tags, the lines and the interlock the
chapter has, and its Check has no error. Built from nothing, so it runs in the public tree too."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO, ai_writes_directly   # noqa: E402
from openpnid import ops   # noqa: E402

AI = "ai:test"


class AIRebuildsTheTutorial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-ai-rebuild-"))
        cls.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        for args, cwd in ((["new", "dry", "--code", "15P-DRY", "--name", "Drying demo", "--client", "Demo client"], cls.tmp), (["init"], cls.tmp / "dry")):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=cls.env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr
        ai_writes_directly(cls.tmp / "dry")
        cls.root = cls.tmp / "dry"
        cls.build()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def do(cls, name, params):
        r = ops.run(cls.root, name, params, actor=AI)
        assert r["ok"] and not r.get("needs_approval"), (name, params, r)
        return r

    @classmethod
    def build(cls):
        do = cls.do
        # 2. the units, the battery limits, the BFD streams
        do("units_add", {"cells": [{"code": "30", "name": "Drying"}],
                         "units": [{"cell": "30", "code": "010", "name": "Feed"}, {"cell": "30", "code": "020", "name": "Evaporation"}]})
        for code, name, direction in (("BL-RAW", "Raw material", "in"), ("BL-PROD", "Product", "out"), ("BL-VAP", "Vapour", "out")):
            do("battery_limit_add", {"code": code, "name": name, "kind": "process", "direction": direction})
        for number, name, frm, to in (("1", "Raw material", "BL-RAW", "010"), ("2", "Feed to evaporation", "010", "020"),
                                      ("3", "Product", "020", "BL-PROD"), ("4", "Vapour", "020", "BL-VAP")):
            do("stream_set", {"level": "BFD", "number": number, "name": name, "kind": "process", "from": frm, "to": to})
        # 3. the equipment and the tagged items
        do("utility_add", {"code": "STEAM", "name": "Steam 6 bar", "uom": "kg/h"})
        cls.eq1 = do("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        cls.eq2 = do("equipment_add", {"unit": "30020", "name": "Evaporator"})["data"]["id"]
        do("item_add", {"equipment": cls.eq1, "class": "TK", "name": "Feed tank"})
        for role in ("level_switch_high", "temperature_probe"):
            do("component_add", {"item": "30010TK001", "role": role})
        do("component_add", {"item": "30010TK001", "role": "inlet", "description": "Heating steam"})
        for cls_code, name, extra in (("PU", "Feed pump", {}), ("MO", "Feed pump motor", {"drives": "30010PU001"}), ("XV", "Feed valve", {}),
                                      ("TV", "Heating valve", {}), ("LS", "High level feed tank", {"attrs": {"switch_function": "high"}}),
                                      ("TT", "Feed tank temperature", {}), ("LOOP", "Feed tank temperature control", {})):
            do("item_add", dict(extra, equipment=cls.eq1, **{"class": cls_code, "name": name}))
        do("item_add", {"equipment": cls.eq2, "class": "EV", "name": "Evaporator"})
        do("loop_set", {"loop": "30010LOOP001", "pv": "30010TT001", "outputs": [{"tag": "30010TV001"}]})
        do("mount", {"item": "30010LS001", "on": "30010TK001:level_switch_high"})
        do("mount", {"item": "30010TT001", "on": "30010TK001:temperature_probe"})
        # 4. the PFD streams, 5. the balance
        for number, name, fluid, frm, to in (("11", "Raw material to feed tank", "Raw material", "BL-RAW", cls.eq1),
                                             ("12", "Feed to evaporator", "Raw material", cls.eq1, cls.eq2),
                                             ("13", "Product", "Product", cls.eq2, "BL-PROD"), ("14", "Vapour", "Water vapour", cls.eq2, "BL-VAP")):
            do("stream_set", {"level": "PFD", "number": number, "name": name, "fluid": fluid, "from": str(frm), "to": str(to)})
        do("cases_add", {"cases": [{"code": "NOM", "name": "Nominal"}]})
        do("substances_add", {"substances": [{"code": "WATER", "name": "Water"}, {"code": "SOLIDS", "name": "Solids"}]})
        for k, (flow, temp, water, solids, source) in {"11": (100, 20, .6, .4, "BOD"), "12": (100, 60, .6, .4, "assumption"),
                                                       "13": (50, 70, .2, .8, "assumption"), "14": (50, 70, 1, 0, "assumption")}.items():
            do("balance_set", {"stream": k, "case": "NOM", "values": {"mass_flow": flow, "temperature": temp},
                               "composition": {"WATER": water, "SOLIDS": solids}, "source": source})
        do("consumption_set", {"equipment": cls.eq1, "case": "NOM", "values": {"STEAM": 6}})
        do("consumption_set", {"equipment": cls.eq2, "case": "NOM", "values": {"STEAM": 60}})
        # 6. control, 7. the interlock
        do("states_add", {"states": [{"code": "RUN", "name": "Running"}]})
        for eq in (cls.eq1, cls.eq2):
            do("equipment_states_set", {"equipment": eq, "states": ["RUN"]})
        for tag, value, uom in (("30010PU001", 1, "ONOFF"), ("30010XV001", 1, "ONOFF"), ("30010TIC001", 60, "°C")):
            do("setpoint_set", {"tag": tag, "state": "RUN", "value": value, "uom": uom})
        for tag, kind, value, uom in (("30010TT001", "H", 70, "°C"), ("30010TT001", "HH", 80, "°C"), ("30010LS001", "H", None, None)):
            do("alarm_set", {"tag": tag, "state": "RUN", "type": kind, "value": value, "uom": uom})
        cls.il = do("interlock_set", {"code": "IL-XV-FEED", "target": "30010XV001", "kind": "interlock",
                                      "groups": [[{"ref": "30010LS001", "not": True}], [{"object": "30010TT001", "kind": "alarm", "code": "HH", "not": True}]],
                                      "description": "Close the feed valve on high level or very high temperature"})
        # 8. the lines
        do("settings_set", {"values": {"lines": {"master_case": "NOM"}}})
        do("piping_setup", {"pipe_classes": ["A1", "B1"]})
        do("battery_limit_add", {"code": "BL-STM", "name": "Steam header", "kind": "utility", "direction": "in", "utility": "STEAM", "service": "LS"})
        for frm, to, data, inline in (("BL-RAW", "30010TK001:N1", {"service": "PROD", "pipe_class": "A1", "dn": 50, "stream": "11"}, "30010XV001"),
                                      ("30010TK001:N2", "30010PU001:N1", {"service": "PROD", "pipe_class": "A1", "dn": 50, "stream": "12"}, None),
                                      ("30010PU001:N2", "30020EV001:N1", {"service": "PROD", "pipe_class": "A1", "dn": 40, "stream": "12"}, None),
                                      ("30020EV001:N2", "BL-PROD", {"pipe_class": "A1", "dn": 40, "stream": "13"}, None),
                                      ("30020EV001:N3", "BL-VAP", {"pipe_class": "A1", "dn": 100, "stream": "14"}, None)):
            r = do("connect", {"from": frm, "to": to, **({"service": data["service"]} if data.get("service") else {})})
            number = cls.line_number(frm, to)
            if inline:
                do("inline_add", {"tag": inline, "line": number})
            do("line_set", {"line": number, **{k: v for k, v in data.items() if k != "service"}})
        do("connect", {"from": "BL-STM", "to": "30010TK001:N5"})
        n = next(str(ln["number"]) for ln in cls.piping()["lines"] if ln.get("to") == "30010TK001:N5")
        do("inline_add", {"tag": "30010TV001", "line": n})
        do("line_set", {"line": n, "pipe_class": "B1", "dn": 25})
        do("connect", {"from": "BL-STM", "to": "30020EV001:N4"})
        # 9. signals
        do("battery_limit_add", {"code": "PLC-01", "name": "Skid PLC", "kind": "control", "direction": "bidir"})
        do("connect", {"from": "30010TT001:SG1", "to": "PLC-01:AI01", "service": "4-20mA"})

    @classmethod
    def piping(cls):
        return json.loads((cls.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))

    @classmethod
    def line_number(cls, frm, to):
        for ln in cls.piping()["lines"]:
            if ln.get("from") == frm and (to is None or ln.get("to") == to or ln.get("to", "").startswith("30010TEE")):
                return str(ln["number"])
        for ln in cls.piping()["lines"]:                     # a tee placed by connect: the line that ends where it was asked
            if ln.get("to") == frm or ln.get("from") == frm:
                return str(ln["number"])
        raise AssertionError(f"no line {frm} → {to}: {cls.piping()['lines']}")

    def cli(self, *args):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=self.root, env=self.env, capture_output=True, text=True, encoding="utf-8")
        return r.stdout + r.stderr

    def test_the_tags_of_the_chapter(self):
        tags = set(re.findall(r"\b3\d{4}[A-Z]{2,6}\d{3}\b", self.cli("tags")))
        self.assertTrue({"30010TK001", "30010PU001", "30010MO001", "30010XV001", "30010TV001", "30010LS001", "30010TT001", "30010TIC001",
                         "30020EV001"} <= tags, tags)

    def test_the_lines(self):
        lines = [x for x in self.cli("lines").splitlines() if re.match(r"^\d{4}\s", x)]
        self.assertEqual(8, len(lines), lines)                     # as the chapter: 8 lines (the steam header through a tee)
        self.assertTrue(any(re.search(r"PROD +50 A1 +30010TK001:N2 +30010PU001:N1", x) for x in lines), lines)

    def test_the_interlock(self):
        self.assertEqual("NOT 30010LS001 AND NOT 30010TT001.HH", self.il["data"]["logic"])
        self.assertIn("NOT 30010LS001 AND NOT 30010TT001.HH", self.cli("interlocks"))

    def test_the_check_has_no_error_and_says_what_waits_for_a_person(self):
        chk = ops.run(self.root, "check", {}, actor=AI)["data"]["issues"]
        self.assertEqual([], [i["message"] for i in chk if i["severity"] == "error"])
        msgs = " ".join(i["message"] for i in chk)
        self.assertIn("control row(s) proposed by an AI", msgs)
        self.assertIn("balance value(s) are assumptions", msgs)
        self.assertEqual("66.0", re.search(r"STEAM +kg/h +([\d.]+)", self.cli("utilities"))[1])


if __name__ == "__main__":
    unittest.main()
