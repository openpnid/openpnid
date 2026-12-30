"""0.17.3: reducer_add — a smaller meter in a line: a reducer on each side in one step, three lines each with its DN, the in-line objects, the
taps and the values on their part, the number on the first part; and one reducer at one place. Built from nothing."""

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO, ai_writes_directly   # noqa: E402
sys.path.insert(0, str(REPO / "gen"))
import bench_build as bb   # noqa: E402
from openpnid import ops   # noqa: E402

AI = "ai:test"


class Reducers(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-red-"))
        self.root = self.tmp / "c"
        self.patch = mock.patch.dict(os.environ, {"PYTHONPATH": str(REPO)})
        self.patch.start()
        bb.new_project(self.root)
        ai_writes_directly(self.root)
        do = self.ok
        do("units_add", {"cells": [{"code": "30", "name": "Process"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        do("cases_add", {"cases": [{"code": "DES", "name": "Design"}]})
        self.eq = do("equipment_add", {"unit": "30010", "name": "Feed"})["id"]
        self.t = {n: do("item_add", {"equipment": self.eq, "class": c, "name": n})["tag"] for c, n in (
            ("TK", "Tank"), ("PU", "Pump"), ("HV", "First"), ("FT", "Meter"), ("FV", "Control"), ("HV", "Last"), ("PT", "Before"), ("TT", "After"))}
        self.line = do("connect", {"from": f"{self.t['Tank']}:N2", "to": f"{self.t['Pump']}:N1"})["line"]
        for n in ("First", "Meter", "Control", "Last"):
            do("inline_add", {"line": self.line, "tag": self.t[n]})
        do("mount", {"item": self.t["Before"], "on": f"L{self.line}", "after": self.t["First"]})
        do("mount", {"item": self.t["After"], "on": f"L{self.line}", "after": self.t["Last"]})
        do("line_set", {"line": self.line, "dn": 80, "insulation": "HC"})
        do("line_values_set", {"line": self.line, "case": "DES", "values": {"mass_flow": 4000}, "status": "confirmed"})

    def tearDown(self):
        self.patch.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ok(self, name, params, actor="engineer", **kw):
        r = ops.run(self.root, name, params, actor=actor, **kw)
        self.assertTrue(r["ok"], (name, r))
        return r["data"]

    def lines(self):
        return json.loads(next((self.root / "03_schematics").rglob("piping_model.json")).read_text(encoding="utf-8"))["lines"]

    def test_around_a_smaller_part(self):
        was = self.lines()
        number = was[0]["number"]
        p = {"line": self.line, "around": [self.t["Meter"], self.t["Control"]], "dn": 50}
        r = ops.run(self.root, "reducer_add", p, actor=AI, preview=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual(was, self.lines())
        self.assertIn("3 lines with 2 reducer(s)", r["changes"][0])
        self.assertTrue(r["warnings"])                                              # the confirmed value: to confirm on the new parts
        d = self.ok("reducer_add", p, actor=AI)
        a, b, c = self.lines()
        r1, r2 = d["reducers"]
        self.assertEqual([80, 50, 80], [x["dn"] for x in (a, b, c)])
        self.assertEqual([number, number + 1, number + 2], [x["number"] for x in (a, b, c)])
        self.assertEqual([(a["from"], a["to"]), (b["from"], b["to"]), (c["from"], c["to"])],
                         [(f"{self.t['Tank']}:N2", f"{r1}:N1"), (f"{r1}:N2", f"{r2}:N1"), (f"{r2}:N2", f"{self.t['Pump']}:N1")])
        self.assertEqual([[self.t["First"]], [self.t["Meter"], self.t["Control"]], [self.t["Last"]]], [x["inline"] for x in (a, b, c)])
        self.assertEqual([self.t["Before"]], [t["item"] for t in a["taps"]])
        self.assertNotIn("taps", b)
        self.assertEqual([self.t["After"]], [t["item"] for t in c["taps"]])
        self.assertEqual(["HC"] * 3, [x["insulation"] for x in (a, b, c)])
        flow = [x["values"]["DES"]["mass_flow"] for x in (a, b, c)]
        self.assertEqual([4000] * 3, [f[0] for f in flow])
        self.assertEqual(["confirmed", "proposed", "proposed"], [f[2] for f in flow])     # nobody confirmed the new parts
        att = self.ok("describe", {"tag": r1})["attributes"]
        self.assertEqual(("80", "50", "proposed"), (str(att["dn_large"]["value"]), str(att["dn_small"]["value"]), att["dn_large"]["status"]))
        self.assertEqual([], [i["text"] for i in self.ok("check", {}).get("issues", []) if i.get("severity") == "error"])
        self.ok("generate", {"what": "pid"})
        drawing = next((self.root / "03_schematics" / "pid").glob("*.drawio")).read_text(encoding="utf-8")
        self.assertIn("80x50", drawing)

    def test_one_reducer(self):
        d = self.ok("reducer_add", {"line": self.line, "before": self.t["Last"], "dn_after": 100, "reducer_type": "eccentric"})
        a, b = self.lines()
        self.assertEqual((80, 100), (a["dn"], b["dn"]))
        self.assertEqual([self.t[n] for n in ("First", "Meter", "Control")], a["inline"])
        self.assertEqual([{"line": f"{a['number']:04d}", "dn": 80}, {"line": f"{b['number']:04d}", "dn": 100}], d["lines"])
        self.assertEqual("eccentric", self.ok("describe", {"tag": d["reducers"][0]})["attributes"]["reducer_type"]["value"])

    def test_refused(self):
        for p, code in (({"around": [self.t["Meter"]]}, "missing_parameter"), ({}, "missing_parameter"), ({"after": self.t["Meter"]}, "missing_parameter"),
                        ({"around": [self.t["Meter"]], "dn": 80}, "same"), ({"after": self.t["Pump"], "dn_after": 50}, "not_same_line"),
                        ({"around": [self.t["Meter"]], "dn": 50, "after": self.t["First"]}, "bad_request")):
            r = ops.run(self.root, "reducer_add", {"line": self.line, **p}, actor=AI)
            self.assertEqual(code, (r.get("error") or {}).get("code"), (p, r))
        self.ok("line_set", {"line": self.line, "dn": None})
        if self.lines()[0].get("dn") is None:
            r = ops.run(self.root, "reducer_add", {"line": self.line, "around": [self.t["Meter"]], "dn": 50}, actor=AI)
            self.assertEqual("no_dn", r["error"]["code"])
        self.assertEqual(1, len(self.lines()))

    def test_the_box_of_the_line(self):
        from openpnid.webui import manoeuvres_page as mp
        box = mp.line_box([self.t["First"]], [self.t["First"], self.t["Meter"]], 0, "L0001", "/x")
        self.assertIn("value='reducer_add'", box)
        name, p = mp.params({"op": "reducer_add", "line": "#0", "around": "A", "to_last": "B", "dn": "50"})
        self.assertEqual(("reducer_add", {"line": "#0", "around": ["A", "B"], "dn": 50}), (name, p))
        self.assertEqual(p, mp.params({"op": "reducer_add", "line": "#0", "around": "A,B", "dn": "50"})[1])       # Apply of the preview


if __name__ == "__main__":
    unittest.main()
