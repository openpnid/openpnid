"""What an operation says and what it does, from a project an AI built whole: a new tap goes at the end of its line and the answer says
where; the drawings of a new project; the alarm of a switch; messages with the way out; the findings that only wait for a confirmation
apart. Built from nothing: it runs in the public tree too."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_night_issues_30_12 import Plant   # noqa: E402
from openpnid import drawio_export as dx   # noqa: E402
from openpnid import ops   # noqa: E402
from openpnid import piping_order as po   # noqa: E402
from openpnid.ops.read import option_match   # noqa: E402

del_me = Plant


class Said(Plant):
    def add(self, cls, name, **attrs):
        return self.ok("item_add", {"equipment": self.eq, "class": cls, "name": name, **({"attrs": attrs} if attrs else {})})["data"]["tag"]

    def one(self, number):
        return next(ln for ln in self.lines() if str(ln["number"]) == number)

    # ---------------------------------------------------------------------------------------------------------- the new tap
    def test_a_tap_without_after_goes_at_the_end(self):
        hv, pt, pt2 = self.add("HV", "Valve"), self.add("PT", "Pressure"), self.add("PT", "Pressure 2")
        self.ok("inline_add", {"tag": hv, "line": self.l2})
        r = self.ok("mount", {"item": pt, "on": f"L{self.l2}"}, preview=True)
        self.assertIn(f"between {hv} and {self.filt}:N1", r["changes"][0])
        self.ok("mount", {"item": pt, "on": f"L{self.l2}"})
        self.assertEqual(hv, self.one(self.l2)["taps"][0]["after"])
        r = self.ok("mount", {"item": pt2, "on": f"L{self.l2}"})
        self.assertIn(f"between T1 {pt} and {self.filt}:N1", r["changes"][0])
        self.assertEqual([hv, pt, pt2], [e["ref"] if e["kind"] == "inline" else e["ref"]["item"] for e in po.sequence(self.one(self.l2))])

    def test_a_tap_already_saved_without_after_stays_at_the_start(self):
        hv, pt, pt2 = self.add("HV", "Valve"), self.add("PT", "Pressure"), self.add("PT", "Pressure 2")
        self.ok("inline_add", {"tag": hv, "line": self.l2})
        m = self.model_file("pid").parent / "piping_model.json"
        import json
        data = json.loads(m.read_text(encoding="utf-8"))
        next(ln for ln in data["lines"] if str(ln["number"]) == self.l2)["taps"] = [{"role": "instrument", "item": pt}]
        m.write_text(json.dumps(data), encoding="utf-8")
        self.cmd("load", "03_schematics/pid/piping_model.json", "--prune")
        self.ok("mount", {"item": pt2, "on": f"L{self.l2}"})
        self.assertEqual([pt, hv, pt2], [e["ref"] if e["kind"] == "inline" else e["ref"]["item"] for e in po.sequence(self.one(self.l2))])

    # ------------------------------------------------------------------------------------------------- the drawings of a new project
    def test_update_all_draws_the_bfd_and_the_pfd_of_a_new_project(self):
        from openpnid.db import ProjectDB
        from openpnid import update_all as ua
        r = self.cmd("bfd")
        self.assertIn("BFD diagram 15P-DRY-BFD-001 added to the BFD model", r)
        self.assertTrue((self.root / "03_schematics/bfd/15P-DRY-BFD-001.drawio").is_file())
        db = ProjectDB(self.root)
        lines = []
        with mock.patch.object(ua, "LISTS", ()):
            _code, results = ua.run(db, say=lines.append)
        db.con.close()
        self.assertTrue((self.root / "03_schematics/pfd/15P-DRY-PFD-001.drawio").is_file(), "\n".join(lines))
        self.assertEqual({0}, {rc for _l, cmd, rc in results if cmd[0] in ("bfd", "pfd")})
        self.assertEqual(1, len(self.model("bfd")["diagrams"]))
        self.cmd("bfd")
        self.assertEqual(1, len(self.model("bfd")["diagrams"]), "added once")

    def test_the_operation_draws_the_bfd_too(self):
        r = self.ok("generate", {"what": "bfd"}, preview=True)
        self.assertIn("BFD diagram 15P-DRY-BFD-001 added to the BFD model (a new project has none yet)", r["changes"])
        self.assertNotIn("diagrams", self.model("bfd"))
        self.ok("generate", {"what": "all"})
        for kind in ("bfd", "pfd", "pid"):
            self.assertTrue(list((self.root / "03_schematics" / kind).glob("*.drawio")), kind)

    def test_a_step_that_drew_nothing_is_not_done(self):
        from openpnid import update_all as ua
        from openpnid.diagrams import NOTHING_DRAWN
        out = ua.summary([("Load", ["load"], 0), ("BFD", ["bfd"], NOTHING_DRAWN), ("PFD", ["pfd"], 0)])
        self.assertEqual(["Update all: 2 of 3 steps done", "nothing to draw: BFD"], out)

    # ------------------------------------------------------------------------------------------------------ the alarm of a switch
    def test_the_alarm_of_a_switch_has_its_type(self):
        ls = self.add("LS", "High-high level", switch_function="high-high")
        self.ok("states_add", {"states": [{"code": "RUN", "name": "Running"}]})
        r = self.ok("alarm_set", {"tag": ls, "state": "*", "used": False})
        self.assertEqual("HH", r["data"]["row"]["type"])
        r = ops.run(self.root, "alarm_set", {"tag": ls, "state": "*", "type": "H", "used": False}, actor="engineer")
        self.assertEqual("bad_option", r["error"]["code"])
        self.assertIn("its alarm is HH, not H", r["error"]["message"])
        r = ops.run(self.root, "alarm_set", {"tag": self.add("PT", "Pressure"), "state": "*", "value": 3}, actor="engineer")
        self.assertEqual("missing_parameter", r["error"]["code"])

    # --------------------------------------------------------------------------------------------------- messages with the way out
    def test_a_drain_valve_on_a_vessel_nozzle_gets_the_call_to_make(self):
        hv, free = self.add("HV", "Drain valve"), self.ok("component_add", {"item": self.tank, "role": "drain"})
        nozzle = next(c["name"] for c in self.ok("describe", {"tag": self.tank})["data"]["components"] if c["role"] == "drain")
        r = ops.run(self.root, "mount", {"item": hv, "on": f"{self.tank}:{nozzle}"}, actor="engineer")
        self.assertEqual("not_a_mount", r["error"]["code"], free)
        self.assertIn(f"run connect with from={self.tank}:{nozzle} to={hv}", r["error"]["message"])
        self.ok("connect", {"from": f"{self.tank}:{nozzle}", "to": hv})                              # and it works as written

    def test_the_database_of_a_folder_copied_by_hand(self):
        import shutil
        copy = self.tmp / "by_hand"
        shutil.copytree(self.root, copy)
        r = ops.run(copy, "status", {}, actor="engineer")
        self.assertEqual("no_database", r["error"]["code"])
        for word in ("outside the project folder", "openpnid init", "openpnid save-as"):
            self.assertIn(word, r["error"]["message"])
        self.assertIn("openpnid save-as", self.cmd("check", cwd=copy, ok=False))

    def test_a_draw_io_installed_as_a_snap(self):
        self.assertTrue(dx.snap_cannot_see("/snap/bin/drawio", Path("/tmp/x/a.drawio")))
        self.assertTrue(dx.snap_cannot_see("/snap/bin/drawio", Path("/home/me/.hidden/a.drawio")))
        self.assertFalse(dx.snap_cannot_see("/snap/bin/drawio", Path("/home/me/plant/a.drawio")))
        self.assertFalse(dx.snap_cannot_see("/opt/drawio/drawio", Path("/tmp/x/a.drawio")))
        f = self.tmp / "a.drawio"
        f.write_text("<mxfile><diagram id='a'/></mxfile>", encoding="utf-8")
        res = mock.Mock(returncode=1, stdout="", stderr="Error: input file/directory not found")
        with mock.patch.object(dx.subprocess, "run", return_value=res), mock.patch.object(dx, "snap_cannot_see", return_value=True):
            _code, text = dx.export("/snap/bin/drawio", f)
        self.assertIn("installed as a snap", text)

    def test_the_short_form_of_an_option(self):
        self.assertEqual("yes (flash point)", option_match("yes", ["no", "yes (flash point)"]))
        self.assertEqual("cast iron grey (GG25)", option_match("Cast iron grey", ["cast iron grey (GG25)", "other"]))
        self.assertIsNone(option_match("cast iron grey", ["cast iron grey (GG25)", "cast iron grey (GG40)"]), "not clear which")

    # --------------------------------------------------------------------------------------------- what only waits for a confirmation
    def test_proposed_apart(self):
        ops.run(self.root, "attrs_set", {"tag": self.pump, "attrs": {"flow": 5}}, actor="engineer")
        for i in range(7):
            self.add("PT", f"P{i}")
        import json
        m = self.model("pfd")
        for s in m["equipment"][0]["sub"]:
            if s["class"] == "PT":
                s["attrs"] = {"design_pressure": [6, "bar(g)", "assumption", "proposed"]}
        self.write("pfd", m)
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        d = self.ok("check", {})["data"]
        self.assertEqual(7, d["counts"]["to_confirm"])
        self.assertEqual("proposed", d["issues"][-1]["group"])
        self.assertEqual(d["counts"]["to_confirm"], self.ok("status", {})["data"]["check"]["to_confirm"])
        text = self.cmd("check", ok=False)
        self.assertIn("Proposed, not confirmed yet (7 finding(s)):", text)
        self.assertIn("7 object(s) with proposed attributes not validated", text)
        self.assertNotIn("proposed attribute(s) not validated: design_pressure", text)
        self.assertIn("proposed attribute(s) not validated: design_pressure", self.cmd("check", "--proposed", ok=False))
        self.assertIn("counts", json.dumps(d))


del Plant, del_me


if __name__ == "__main__":
    unittest.main()
