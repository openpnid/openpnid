"""Decisions of 30/12/2026, each with its test. Built from nothing (public tree).

0.17.1: the codes of the Check given to pieces of a message (the "where" of a finding) are retired — the finding gets its own code;
a safety valve mounted by role on a tank goes on its safety valve nozzle (psv), and a tank may have more than one; a group of steps
of an AI may remove something — then it is a request for a person, never accepted in the chat; service, pipe class, DN, design
conditions and insulation of a line written by an AI are proposed until a person confirms them."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO, Web, form_fields   # noqa: E402
from openpnid import ops   # noqa: E402


class CheckCodes(unittest.TestCase):
    """0.17.1: component.typical, component.finding, port.line, typical.input, control.states were pieces of messages: retired, never
    given again; the finding of a component of an object of a typical has the code of the same finding on a plain object."""

    def test_fragments_retired(self):
        table = json.loads((REPO / "openpnid" / "check_codes.json").read_text(encoding="utf-8"))
        for code in ("component.typical", "component.finding", "port.line", "typical.input", "control.states"):
            self.assertNotIn(code, table["codes"])
            self.assertIn(code, table["retired"])
            self.assertIn(table["retired"][code], table["fragments"])

    def test_typical_component_finding(self):
        from openpnid.ops.read import code_of
        plain = "30010TK001: component N9: role 'lt' is not a role of TK"
        typ = "typical EVAP_STAGE (e.g. 30020TK001): component N9: role 'lt' is not a role of TK"
        self.assertEqual(code_of(plain), code_of(typ))
        self.assertTrue(code_of(typ).startswith("component."), code_of(typ))
        self.assertNotEqual("component.typical", code_of(typ))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-decisions-test-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Decisions", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        self.eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed"})["data"]["id"]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cmd(self, *args, cwd=None, ok=True):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True, encoding="utf-8")
        if ok:
            assert r.returncode == 0, (args, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def ok(self, name, params, actor="engineer", **kw):
        r = ops.run(self.root, name, params, actor=actor, **kw)
        assert r["ok"], (name, params, r)
        return r

    def model(self, key):
        return json.loads((self.root / "03_schematics" / key / f"{key}_model.json").read_text(encoding="utf-8"))

    def write(self, key, data):
        (self.root / "03_schematics" / key / f"{key}_model.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


class SafetyValveOnATank(Base):
    """0.17.1 (decision of 30/12, point 72 of the tester's report): a PSV mounted by role on a tank goes on its safety valve nozzle (psv),
    not on a pressure tap; a second PSV gets a second psv nozzle."""

    def test_two_psv_on_a_tank(self):
        tank = self.ok("item_add", {"equipment": self.eq, "class": "TK", "name": "Tank"})["data"]["tag"]
        tags = [self.ok("item_add", {"equipment": self.eq, "class": "PSV", "name": f"Safety valve {n}"})["data"]["tag"] for n in (1, 2)]
        for t in tags:
            self.ok("mount_by_role", {"item": t, "host": tank})
        comps = next(s for s in self.model("pfd")["equipment"][0]["sub"] if s.get("tag") == tank)["components"]
        self.assertEqual(2, sum(1 for c in comps if c.get("role") == "psv"), comps)
        self.assertFalse(any(c.get("role") == "pressure_tap" for c in comps), comps)


TWO = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]


class GroupWithRemovals(Base):
    """0.17.1 (decision of 30/12): propose_group takes removals as steps; the preview names them; an AI's group that removes something
    waits as a request for a person (not a proposal accepted in the chat); approved, everything runs in order, one Undo."""

    def setUp(self):
        super().setUp()
        self.a = self.ok("item_add", {"equipment": self.eq, "class": "TK", "name": "Tank A"})["data"]["tag"]
        self.b = self.ok("item_add", {"equipment": self.eq, "class": "TK", "name": "Tank B"})["data"]["tag"]
        self.c = self.ok("item_add", {"equipment": self.eq, "class": "TK", "name": "Tank C"})["data"]["tag"]
        pfd = self.model("pfd")
        for x in pfd["equipment"][0]["sub"]:
            x["components"] = json.loads(json.dumps(TWO))
        self.write("pfd", pfd)
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        self.ok("connect", {"from": f"{self.a}:N2", "to": f"{self.b}:N1"})
        self.line = str(json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))["lines"][0]["number"])
        self.steps = [{"op": "delete", "params": {"target": f"line:{self.line}"}},
                      {"op": "connect", "params": {"from": f"{self.a}:N2", "to": f"{self.c}:N1"}}]

    def lines(self):
        return [(ln["from"], ln["to"]) for ln in json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))["lines"]]

    def test_ai_group_is_a_request_approved_by_a_person(self):
        from openpnid.ops import assistant
        from openpnid.ops import requests as rq
        r = self.ok("propose_group", {"title": "Feed tank C instead of B", "steps": self.steps}, actor="ai:test")
        self.assertTrue(r.get("needs_approval"), r)
        self.assertFalse(r.get("proposal"), "a removal: a request, not a proposal")
        self.assertTrue(any("it removes something" in c for c in r["changes"]), r["changes"])
        self.assertEqual([(f"{self.a}:N2", f"{self.b}:N1")], self.lines())
        with self.assertRaises(ValueError):
            assistant.accept(self.root, r["request"], "chat", in_app=True)
        res = rq.approve(self.root, r["request"], "engineer")
        self.assertTrue(res["ok"], res)
        self.assertEqual([(f"{self.a}:N2", f"{self.c}:N1")], self.lines())

    def test_person_runs_it(self):
        self.ok("propose_group", {"title": "Feed tank C instead of B", "steps": self.steps})
        self.assertEqual([(f"{self.a}:N2", f"{self.c}:N1")], self.lines())



TWO = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]


class LineFieldsOfAnAI(Base):
    """0.17.1 (decision of 30/12): the fields of a line an AI writes (service, pipe class, DN, design pressure and temperature, insulation)
    are proposed — the list proposed of the line, a warning of the Check — until a person confirms them: in the form of the line (the
    box, or changing the field), writing them again, or line_set with confirm. The other fields (note, rank…) are not."""

    def setUp(self):
        super().setUp()
        a = self.ok("item_add", {"equipment": self.eq, "class": "TK", "name": "Tank"})["data"]["tag"]
        b = self.ok("item_add", {"equipment": self.eq, "class": "TK", "name": "Second tank"})["data"]["tag"]
        pfd = self.model("pfd")
        for s in pfd["equipment"][0]["sub"]:
            s["components"] = json.loads(json.dumps(TWO))
        self.write("pfd", pfd)
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        self.ok("connect", {"from": f"{a}:N2", "to": f"{b}:N1"})
        self.number = str(self.line()["number"])

    def line(self):
        return json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))["lines"][0]

    def ai_writes(self, **fields):
        return self.ok("line_set", {"line": self.number, **fields}, actor="ai:test", approved_by="engineer")

    def test_proposed_until_a_person_writes_or_confirms(self):
        r = self.ai_writes(service="PROD", dn=50, design_pressure=6, note="from the datasheet")
        self.assertIn("proposed: service, dn, design_pressure", r["changes"][0])
        self.assertEqual(self.line()["proposed"], ["service", "dn", "design_pressure"])       # the note is not a proposed field
        out = self.cmd("check", ok=False)
        self.assertIn("1 line(s) with fields proposed by an AI", out)
        self.assertIn("service/dn/design_pressure", out)
        self.ok("line_set", {"line": self.number, "dn": 65})                    # a person writes the DN: it is theirs
        self.assertEqual(self.line()["proposed"], ["service", "design_pressure"])
        r = ops.run(self.root, "line_set", {"line": self.number, "confirm": True}, actor="ai:test", approved_by="engineer")
        self.assertFalse(r["ok"])
        self.assertEqual(r["error"]["code"], "ai_cannot_confirm")
        self.ok("line_set", {"line": self.number, "confirm": True})            # a person confirms the rest
        self.assertNotIn("proposed", self.line())
        self.assertNotIn("proposed by an AI", self.cmd("check", ok=False))

    def test_the_form_of_the_line(self):
        self.ai_writes(service="PROD", dn=50, design_pressure=6)
        web = Web(type("P", (), {"root": self.root})())
        try:
            url = "/model/piping/lines/0/edit"
            body = web.get(url)[2]
            self.assertIn("proposed by an AI", body)
            self.assertIn("name='lf_confirm'", body)
            fields = dict(form_fields(body, url))
            self.assertEqual(fields.get("design_pressure"), "6")
            status, _h, _b = web.post(url, dict(fields, dn="65"))              # saved as it is, the DN changed: only the DN is the person's
            self.assertEqual(status, 303, _b[:400])
            self.assertEqual(self.line()["proposed"], ["service", "design_pressure"])
            body = web.get(url)[2]
            status, _h, _b = web.post(url, dict(form_fields(body, url), lf_confirm="on"))
            self.assertEqual(status, 303, _b[:400])
            self.assertNotIn("proposed", self.line())
            self.assertEqual((self.line()["service"], self.line()["dn"]), ("PROD", 65))
        finally:
            web.close()


class ValuesToConfirm(Base):
    """0.17.2 (#44, version 1): the rows of the control model an AI proposed, confirmed by a person from one table — by row (a value
    corrected on the way), by group, all shown; safety first; an AI cannot confirm; the Check says how many are left beside OK; ODS."""

    def setUp(self):
        super().setUp()
        for cls_, name in (("PU", "Feed pump"), ("TT", "Tank temperature")):
            self.ok("item_add", {"equipment": self.eq, "class": cls_, "name": name})
        self.ok("states_add", {"states": [{"code": "OFF", "name": "Off"}, {"code": "RUN", "name": "Running"}]})
        ai = dict(actor="ai:test", approved_by="engineer")
        self.ok("setpoint_set", {"tag": "30010PU001", "state": "RUN", "value": 1, "uom": "ONOFF"}, **ai)
        self.ok("alarm_set", {"tag": "30010TT001", "state": "*", "type": "HH", "value": 80, "uom": "°C"}, **ai)
        self.ok("alarm_set", {"tag": "30010TT001", "state": "*", "type": "H", "value": 70, "uom": "°C"}, **ai)

    def ctrl(self):
        return self.model("ctrl")

    def waiting(self):
        return [r for sec in ("setpoints", "alarms") for r in self.ctrl().get(sec, []) if r.get("status") == "proposed"]

    def test_the_operation(self):
        from openpnid.ops.confirm import proposed
        from openpnid.db import ProjectDB
        db = ProjectDB(self.root)
        try:
            rows = proposed(db, self.ctrl())
        finally:
            db.con.close()
        self.assertEqual(3, len(rows))
        self.assertEqual(("alarms", ["30010TT001", "*", "HH"]), (rows[0]["section"], rows[0]["key"]))        # safety first
        r = ops.run(self.root, "control_confirm", {"all": True}, actor="ai:test", approved_by="engineer")
        self.assertEqual("ai_cannot_confirm", r["error"]["code"])
        self.assertIn("3 value(s) to confirm", self.cmd("check", ok=False))
        r = self.ok("control_confirm", {"rows": [{"section": "alarms", "key": ["30010TT001", "*", "HH"], "value": 85}]})
        self.assertEqual((1, 2), (r["data"]["confirmed"], r["data"]["left"]))
        hh = next(a for a in self.ctrl()["alarms"] if a["type"] == "HH")
        self.assertEqual((85, None), (hh["value"], hh.get("status")))                                  # corrected, confirmed
        self.ok("control_confirm", {"equipment": self.eq})                                              # the group
        self.assertEqual([], self.waiting())
        self.assertNotIn("to confirm", self.cmd("check", ok=False))

    def test_the_page(self):
        web = Web(type("P", (), {"root": self.root})())
        try:
            body = web.get("/confirm-values")[2]
            self.assertIn("3 value(s) to confirm", body)
            self.assertIn("Confirm the group", body)
            body = web.get("/confirm-values?safety=1")[2]
            self.assertIn("1 shown", body)
            import http.client
            con = http.client.HTTPConnection("127.0.0.1", web.port, timeout=60)
            con.request("GET", f"/p/{web.code}/confirm-values.ods")
            resp = con.getresponse()
            self.assertEqual((200, b"PK"), (resp.status, resp.read()[:2]))
            body = web.get("/confirm-values")[2]
            import re
            k = dict(re.findall(r"name='k_(\d+)' value='([^']*)'", body))
            i = next(i for i, v in k.items() if v.startswith("setpoints|"))
            status, _h, _b = web.post("/confirm-values", [("sel", i), (f"k_{i}", k[i]), (f"v_{i}", "1"), (f"o_{i}", "1"), ("go", "selected")])
            self.assertEqual(303, status)
            self.assertIn("1 row(s) confirmed; 2 still to confirm.", web.get("/confirm-values")[2])
            self.assertEqual(2, len(self.waiting()))
            self.assertIn("Values to confirm", web.get("/model/ctrl")[2])
        finally:
            web.close()


class Replay(Base):
    """0.17.2 (#45): a change accepted in one project proposed in its copy (save-as) — matched by the identity at the copy, previewed
    there first: applicable, already there, not applicable with the reason; a proposal there; remembered here; only for this project."""

    def setUp(self):
        super().setUp()
        self.pump = self.ok("item_add", {"equipment": self.eq, "class": "PU", "name": "Feed pump"})["data"]["tag"]
        from openpnid.project_copy import save_as
        self.copy = self.tmp / "copy"
        save_as(self.root, self.copy, code="15P-DRZ", name="Decisions, client")
        self.assertTrue((self.copy / "00_management" / "identity_map.json").is_file())

    def accepted(self, op, params):
        from openpnid.ops import requests as rq
        r = ops.run(self.root, op, params, actor="ai:test")
        assert r.get("needs_approval"), r
        res = rq.approve(self.root, r["request"], "engineer")
        assert res.get("ok"), res
        return r["request"]

    def test_replay(self):
        from openpnid.ops import requests as rq
        a = self.accepted("item_set", {"tag": self.pump, "name": "Feed pump, sanitary"})
        new = self.ok("item_add", {"equipment": self.eq, "class": "TT", "name": "Temperature"})["data"]["tag"]     # made after the copy
        b = self.accepted("item_set", {"tag": new, "name": "Outlet temperature"})
        c = self.accepted("item_set", {"tag": self.pump, "name": "Feed pump, sanitary"})       # the same again: already there after a
        r = self.ok("requests_replay", {"target": str(self.copy), "requests": [a, b]}, preview=True)
        states = {x["id"]: x["state"] for x in r["data"]["requests"]}
        self.assertEqual({a: "applicable", b: "not_applicable"}, states)
        self.assertIn("made after the copy", next(x["why"] for x in r["data"]["requests"] if x["id"] == b))
        r = self.ok("requests_replay", {"target": str(self.copy), "requests": [a, b]})
        prop = next(x for x in r["data"]["requests"] if x["id"] == a)["proposal"]
        waiting = [x for x in rq.pending(self.copy)]
        self.assertEqual([prop], [x["id"] for x in waiting])                                   # a proposal there, nothing carried out
        self.assertEqual("15P-DRZ", next(x for x in rq.all_requests(self.root) if x["id"] == a)["replayed"][0]["project"])
        self.assertTrue(rq.approve(self.copy, prop, "client engineer").get("ok"))
        r = self.ok("requests_replay", {"target": str(self.copy), "requests": [c]}, preview=True)
        self.assertEqual("already", r["data"]["requests"][0]["state"])
        self.ok("request_only_here", {"requests": [c]})
        r = self.ok("requests_replay", {"target": str(self.copy), "requests": [c]}, preview=True)
        self.assertEqual(("not_applicable", "marked only for this project"), (r["data"]["requests"][0]["state"], r["data"]["requests"][0]["why"]))


if __name__ == "__main__":
    unittest.main()
