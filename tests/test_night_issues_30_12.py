"""Issues of the night of 30/12/2026 (private repository, label night-ok), each reproduced on a project built from nothing
(15P-DRY), so that the file runs in the public tree too.

#51 (0.16.62): Load kept the diagrams whose code is no longer in the model, and `openpnid bfd` drew them again.
#50 (0.16.62): mount_move left an empty tap on the old line, and no operation removed a tap.
#47.1 (0.16.62): beyond 100 requests the oldest waiting ones were dropped in silence.
#49 (0.16.62): two accepts at the same moment — a proposal carried out twice, the one accepted in between lost.
#33 (0.16.62): no operation removed a battery limit (nor a BFD stream).
#38 (0.16.62): Load of the balance kept values removed from the file without a word; one command for the lists.
#46 (0.16.62): no start command for a motor without a VSD; the power of a motor fed by its VSD 'not connected'; a valve commanded by a
loop without a control signal gave no warning.
#47.2–3 (0.16.62): connect wrote a signal without its type; a page did not say that another open project has proposals waiting.
#34 (0.16.62): connect could not join a branch into an inlet or a line already in use.
#35 (0.16.62): a tee inserted in a drawn line went to the parking, and the lines it cut were not drawn.
#30 (0.16.62): a new object of a typical, not mounted yet, moved the instance blocks of a sheet and dropped the routes at their ports.
#48 (0.16.62): no three-way control valve; the second inlet of a mixing valve was 'unknown_role' without a hint.
#36 (0.16.63): an AI could not see a sheet of the P&ID — sheet_image.
#32 (0.16.63): every project looked the same in the dashboard — a colour for each."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
from openpnid import ops   # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-night-test-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Night", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})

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

    def model_file(self, key):
        return self.root / "03_schematics" / key / f"{key}_model.json"

    def model(self, key):
        return json.loads(self.model_file(key).read_text(encoding="utf-8"))

    def write(self, key, data):
        self.model_file(key).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def sql(self, query, args=()):
        from openpnid.db import ProjectDB
        db = ProjectDB(self.root)
        try:
            return [tuple(r) for r in db.rows(query, args)]
        finally:
            db.con.close()


class DiagramCodeChanged(Base):
    """#51: the code of the BFD changed in the model (a forked project): the old one leaves the database, its drawing stays,
    the new drawing starts from the old layout; a model without 'diagrams' removes nothing."""

    def setUp(self):
        super().setUp()
        bfd = self.model("bfd")
        bfd["diagrams"] = [{"code": "15P-DRY-BFD-001", "type": "BFD", "title": "Block flow diagram"}]
        self.write("bfd", bfd)
        self.cmd("load", "03_schematics/bfd/bfd_model.json", "--prune")
        self.cmd("bfd")
        self.folder = self.root / "03_schematics" / "bfd"
        self.assertTrue((self.folder / "15P-DRY-BFD-001.drawio").is_file())

    def test_old_code_withdrawn_drawing_kept_and_copied(self):
        bfd = self.model("bfd")
        bfd["diagrams"][0]["code"] = "15P-DRY_T-BFD-001"
        self.write("bfd", bfd)
        out = self.cmd("load", "03_schematics/bfd/bfd_model.json")
        self.assertEqual([("15P-DRY_T-BFD-001",)], self.sql("SELECT code FROM diagram WHERE type = 'BFD'"))
        self.assertIn("15P-DRY-BFD-001", out)
        self.assertIn("no longer in the model", out)
        self.assertTrue((self.folder / "15P-DRY-BFD-001.drawio").is_file(), "the old drawing is never deleted")
        self.assertTrue((self.folder / "15P-DRY_T-BFD-001.drawio").is_file(), "the layout goes to the new code")
        before = sorted(p.name for p in self.folder.glob("*.drawio"))
        self.cmd("bfd")
        self.assertEqual(before, sorted(p.name for p in self.folder.glob("*.drawio")), "only the new code is drawn")

    def test_model_without_diagrams_removes_nothing(self):
        bfd = self.model("bfd")
        bfd.pop("diagrams")
        self.write("bfd", bfd)
        self.cmd("load", "03_schematics/bfd/bfd_model.json")
        self.assertEqual([("15P-DRY-BFD-001",)], self.sql("SELECT code FROM diagram WHERE type = 'BFD'"))


TWO = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]
PUMP = [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "discharge", "direction": "out"}]


class Plant(Base):
    """A tank, a pump and a filter on two lines (L1 tank → pump, L2 pump → filter)."""

    def setUp(self):
        super().setUp()
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed"})["data"]["id"]
        self.eq = eq
        self.tank = self.ok("item_add", {"equipment": eq, "class": "TK", "name": "Tank"})["data"]["tag"]
        self.pump = self.ok("item_add", {"equipment": eq, "class": "PU", "name": "Pump"})["data"]["tag"]
        self.filt = self.ok("item_add", {"equipment": eq, "class": "FLT", "name": "Filter"})["data"]["tag"]
        pfd = self.model("pfd")
        for s in pfd["equipment"][0]["sub"]:
            s["components"] = json.loads(json.dumps(PUMP if s["class"] == "PU" else TWO))
        self.write("pfd", pfd)
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        self.ok("connect", {"from": f"{self.tank}:N2", "to": f"{self.pump}:N1"})
        self.ok("connect", {"from": f"{self.pump}:N2", "to": f"{self.filt}:N1"})
        self.l1, self.l2 = [str(ln["number"]) for ln in self.lines()]

    def lines(self):
        return json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))["lines"]

    def line(self, number):
        return next(ln for ln in self.lines() if str(ln["number"]) == number)


class TapLeftEmpty(Plant):
    """#50: a pressure transmitter mounted on L1 (a new tap) moved to L2: the tap of L1 goes; keep_tap keeps it; a tap with a
    role stays; tap_delete removes an empty tap and refuses one that carries an object."""

    def setUp(self):
        super().setUp()
        self.pt = self.ok("item_add", {"equipment": self.eq, "class": "PT", "name": "Suction pressure"})["data"]["tag"]
        self.ok("mount", {"item": self.pt, "on": f"L{self.l1}"})
        self.tap = self.line(self.l1)["taps"][0]["name"]

    def test_the_empty_tap_is_removed(self):
        r = self.ok("mount_move", {"item": self.pt, "on": f"L{self.l2}"})
        self.assertTrue(any("left empty, is removed" in c for c in r["changes"]), r["changes"])
        self.assertFalse(self.line(self.l1).get("taps"), self.line(self.l1))
        self.assertEqual(self.pt, self.line(self.l2)["taps"][0]["item"])
        out = self.cmd("check", ok=False)
        self.assertNotIn("open tap", out)

    def test_keep_tap(self):
        self.ok("mount_move", {"item": self.pt, "on": f"L{self.l2}", "keep_tap": True})
        self.assertEqual([self.tap], [t["name"] for t in self.line(self.l1)["taps"]])

    def test_a_tap_with_a_role_stays(self):
        pip = json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))
        next(ln for ln in pip["lines"] if str(ln["number"]) == self.l1)["taps"][0]["role"] = "drain"
        (self.root / "03_schematics" / "pid" / "piping_model.json").write_text(json.dumps(pip, indent=2) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pid/piping_model.json")
        r = self.ok("mount_move", {"item": self.pt, "on": f"L{self.l2}"})
        self.assertEqual([self.tap], [t["name"] for t in self.line(self.l1)["taps"]], r["changes"])

    def test_tap_delete(self):
        r = ops.run(self.root, "tap_delete", {"line": f"L{self.l1}", "tap": self.tap}, actor="engineer")
        self.assertFalse(r["ok"])
        self.assertEqual("tap_in_use", r["error"]["code"], r)
        self.ok("mount_move", {"item": self.pt, "on": f"L{self.l2}", "keep_tap": True})
        self.ok("tap_delete", {"line": f"L{self.l1}", "tap": self.tap})
        self.assertFalse(self.line(self.l1).get("taps"))
        r = ops.run(self.root, "tap_delete", {"line": f"L{self.l1}", "tap": self.tap}, actor="engineer")
        self.assertEqual("unknown_tap", r["error"]["code"], r)


class ManyRequests(Base):
    """#47.1: every waiting (and failed) request is kept, whatever their number; the closed ones beyond 100 go."""

    def test_waiting_ones_are_never_dropped(self):
        from openpnid.ops import requests as rq
        for n in range(130):
            rq.add(self.root, "item_add", {"equipment": 1, "class": "HV", "name": f"Valve {n}"}, "ai:test", [f"valve {n}"], kind="proposal")
        reqs = rq.all_requests(self.root)
        self.assertEqual(130, len(reqs))
        self.assertEqual(list(range(1, 131)), [int(r["id"]) for r in reqs])
        for n in range(1, 121):
            rq.reject(self.root, n, "engineer")
        ids = [int(r["id"]) for r in rq.all_requests(self.root)]
        self.assertEqual(100 + 10, len(ids), "100 closed kept, the 10 waiting ones all there")
        self.assertEqual(list(range(121, 131)), [int(r["id"]) for r in rq.pending(self.root)])


class ParallelAccepts(Base):
    """#49: proposals accepted at the same moment (the same one twice, and another one): each change is in the file once, none lost."""

    def setUp(self):
        super().setUp()
        from openpnid.ops import assistant
        self.eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed"})["data"]["id"]
        assistant.set_proposals(self.root, True, "engineer")
        self.ids = [self.ok("item_add", {"equipment": self.eq, "class": "HV", "name": f"Valve {n}"}, actor="ai:test")["request"] for n in range(4)]

    def names(self):
        return [s["name"] for s in self.model("pfd")["equipment"][0].get("sub", [])]

    def test_parallel(self):
        import threading
        from openpnid.ops import assistant
        from openpnid.ops import requests as rq
        order = [self.ids[0], self.ids[0], self.ids[1], self.ids[2], self.ids[1]]
        gate = threading.Barrier(len(order))
        out = []

        def go(n):
            gate.wait()
            try:
                out.append(assistant.accept(self.root, n, "engineer"))
            except ValueError as e:
                out.append({"ok": False, "refused": str(e)})
        threads = [threading.Thread(target=go, args=(n,)) for n in order]
        for t in threads:
            t.start()
        for t in threads:
            t.join(120)
        names = self.names()
        for n in range(3):
            self.assertEqual(1, names.count(f"Valve {n}"), (names, out))
        self.assertNotIn("Valve 3", names)
        status = {int(r["id"]): r["status"] for r in rq.all_requests(self.root)}
        self.assertEqual(["done", "done", "done", "pending"], [status[n] for n in self.ids], out)


class BatteryLimitDelete(Plant):
    """#33: battery_limit_delete removes unused battery limits in one request (an AI: a request for a person), refuses one still named by a
    line; bfd_stream_delete removes a BFD stream."""

    def setUp(self):
        super().setUp()
        for code in ("BL-TEST", "BL-OLD", "BL-FEED"):
            self.ok("battery_limit_add", {"code": code, "name": code, "kind": "process", "direction": "in"})
        self.ok("connect", {"from": "BL-FEED", "to": f"{self.tank}:N1"})

    def codes(self):
        return [t["code"] for t in self.model("bfd").get("terminals", [])]

    def test_unused_ones_go_a_used_one_is_refused(self):
        r = ops.run(self.root, "battery_limit_delete", {"codes": ["BL-TEST", "BL-FEED"]}, actor="engineer")
        self.assertEqual("in_use", r["error"]["code"], r)
        self.assertIn("line", r["error"]["message"])
        self.assertEqual(3, len(self.codes()))
        r = ops.run(self.root, "battery_limit_delete", {"codes": ["BL-TEST", "BL-OLD"]}, actor="ai:test")
        self.assertTrue(r.get("needs_approval"), r)
        self.assertEqual(3, len(self.codes()))
        self.ok("battery_limit_delete", {"codes": ["BL-TEST", "BL-OLD"]})
        self.assertEqual(["BL-FEED"], self.codes())
        self.assertEqual([("BL-FEED",)], self.sql("SELECT code FROM terminal"))

    def test_bfd_stream_delete(self):
        bfd = self.model("bfd")
        bfd["streams"] = [{"number": "001", "name": "Feed", "kind": "process", "from": "BL-OLD", "to": "010"}]
        self.write("bfd", bfd)
        self.cmd("load", "03_schematics/bfd/bfd_model.json", "--prune")
        r = ops.run(self.root, "battery_limit_delete", {"codes": ["BL-OLD"]}, actor="engineer")
        self.assertIn("BFD stream 001", r["error"]["message"])
        self.ok("bfd_stream_delete", {"numbers": ["1"]})
        self.assertEqual([], self.model("bfd")["streams"])
        self.ok("battery_limit_delete", {"codes": ["BL-OLD"]})


class BalanceLeftovers(Plant):
    """#38: a consumption removed from the balance file — Load without prune warns (and the Check), with prune the report names it."""

    def setUp(self):
        super().setUp()
        pfd = self.model("pfd")
        pfd["utilities"] = [{"code": "EL", "name": "Electricity", "kind": "electric", "uom": "kW"}]
        self.write("pfd", pfd)
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        self.balf = self.root / "02_calculations" / "balances" / "balance_model.json"
        self.balf.parent.mkdir(parents=True, exist_ok=True)
        bal = {"level": "BAL", "cases": [{"code": "N", "name": "Normal"}], "streams": {}, "consumptions": {str(self.eq): {"N": {"EL": 5.5}}}}
        self.balf.write_text(json.dumps(bal, indent=2) + "\n", encoding="utf-8")
        self.cmd("load", self.balf.relative_to(self.root).as_posix(), "--prune")
        bal["consumptions"] = {}
        self.balf.write_text(json.dumps(bal, indent=2) + "\n", encoding="utf-8")

    def test_without_prune_a_warning_and_the_check(self):
        out = self.cmd("load", self.balf.relative_to(self.root).as_posix())
        self.assertIn("in the database and not in the file", out)
        self.assertIn("N/EL", out)
        self.assertIn("in the database and not in the file", self.cmd("check", ok=False))
        out = self.cmd("load", self.balf.relative_to(self.root).as_posix(), "--prune")
        self.assertIn("Pruned:", out)
        self.assertIn("N/EL", out)
        self.assertEqual([], self.sql("SELECT * FROM utility_consumption"))
        self.assertNotIn("in the database and not in the file", self.cmd("check", ok=False))

    def test_lists_command(self):
        out = self.cmd("lists", "--all")
        self.assertIn("Lists:", out)
        out = self.cmd("lists")
        self.assertIn("up to date", out)
        r = self.ok("lists_update", {}, preview=True)
        self.assertEqual(["All the lists are up to date."], r["changes"])


class Commanded(Plant):
    """#46."""

    def setUp(self):
        super().setUp()
        add = lambda cls, name, **kw: self.ok("item_add", dict(kw, equipment=self.eq, **{"class": cls, "name": name}))["data"]["tag"]   # noqa: E731
        self.mo = add("MO", "Pump motor", drives=self.pump)
        self.tt = add("TT", "Feed temperature")
        self.tv = add("TV", "Heating valve")
        self.loop = add("LOOP", "Feed temperature control")
        self.ok("loop_set", {"loop": self.loop, "pv": self.tt, "outputs": [{"tag": self.tv}]})
        self.loop = self.sql("SELECT t.tag15p FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id WHERE se.class_code = 'LOOP' "
                             "AND se.status = 'active'")[0][0]           # the letters of the loop come with its pv (TIC)
        pfd = self.model("pfd")
        for x in pfd["equipment"][0]["sub"]:
            if x.get("tag") == self.tv:
                x["components"] = [c for c in x.get("components", []) if c.get("role") != "control_signal"]
        self.write("pfd", pfd)
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")

    def test_valve_of_a_loop_without_a_control_signal(self):
        out = self.cmd("check", ok=False)
        self.assertIn("without a control signal", out)
        self.assertIn(self.tv, out)
        self.ok("component_add", {"item": self.tv, "role": "control_signal"})
        self.assertNotIn("without a control signal", self.cmd("check", ok=False))

    def test_motor_without_vsd_start_command(self):
        self.ok("component_add", {"item": self.tv, "role": "control_signal"})
        self.ok("loop_set", {"loop": self.loop, "outputs": [{"tag": self.pump}]})
        out = self.cmd("check", ok=False)
        self.assertIn("without a control signal", out)
        self.assertIn(self.pump, out)
        self.ok("component_add", {"item": self.mo, "role": "control_signal"})
        self.assertNotIn("without a control signal", self.cmd("check", ok=False))

    def test_motor_fed_by_its_vsd(self):
        self.ok("item_add", {"equipment": self.eq, "class": "VSD", "name": "Pump drive", "drives": self.mo})
        out = self.cmd("check", ok=False)
        req = next((ln for ln in out.splitlines() if "required signal / power" in ln), "")
        self.assertNotIn(f"{self.mo}:", req)


class SignalTypeAndOtherProjects(Plant):
    """#47.2: connect takes type, cable, note, and proposes the type from the channel; #47.3: another project open on the same server
    with proposals waiting is named on every page; the tab starts with the code."""

    def test_type_from_the_channel_and_given(self):
        self.ok("battery_limit_add", {"code": "PLC-01", "name": "PLC", "kind": "control", "direction": "bidir"})
        tt = self.ok("item_add", {"equipment": self.eq, "class": "TT", "name": "Feed temperature"})["data"]["tag"]
        xv = self.ok("item_add", {"equipment": self.eq, "class": "XV", "name": "Feed valve"})["data"]["tag"]
        self.ok("component_add", {"item": xv, "role": "control_signal"})
        self.ok("connect", {"from": f"{tt}:sensor_signal", "to": "PLC-01:AI001"})
        self.ok("connect", {"from": "PLC-01:DO001", "to": f"{xv}:control_signal", "type": "24 VDC solenoid", "cable": "W-101", "note": "via JB-1"})
        ctrl = self.model("ctrl")
        rows = {(r["from"], r["to"]): r for r in ctrl["connections"]}
        a = next(r for k, r in rows.items() if "AI001" in k[1])
        b = next(r for k, r in rows.items() if "DO001" in k[0])
        self.assertEqual("4-20mA", a.get("type"))
        self.assertEqual(("24 VDC solenoid", "W-101", "via JB-1"), (b.get("type"), b.get("cable"), b.get("note")))
        io = {r[0]: r[1] for r in self.sql("SELECT tag15p, io_type FROM v_io")}
        self.assertEqual({tt: "AI", xv: "DO"}, io)

    def test_waiting_in_another_project(self):
        from openpnid.ops import requests as rq
        from openpnid.webui import server
        other = self.tmp / "o"
        self.cmd("new", "o", "--code", "15P-DRY_T", "--name", "Night", cwd=self.tmp)
        rq.add(other, "item_add", {"equipment": 1, "class": "HV", "name": "Valve"}, "ai:test", ["valve"], kind="proposal")
        apps = {}
        here, there = server.open_app(apps, root=self.root), server.open_app(apps, root=other)
        old = getattr(server.Handler, "apps", None)
        server.Handler.apps = apps
        try:
            text = here.waiting_elsewhere()
            self.assertIn("15P-DRY_T", text)
            self.assertIn(f"/p/{there.code}/requests", text)
            self.assertEqual("", there.waiting_elsewhere())
        finally:
            server.Handler.apps = old


class BranchIntoALine(Plant):
    """#34: connect to a line (L0002, before / after an element): one tee, the line cut with its objects and taps on their side, the
    branch with the data of the line; an inlet in use names this form."""

    def setUp(self):
        super().setUp()
        self.hv = self.ok("item_add", {"equipment": self.eq, "class": "HV", "name": "Discharge valve"})["data"]["tag"]
        self.ok("inline_add", {"tag": self.hv, "line": f"L{self.l2}"})
        self.pt = self.ok("item_add", {"equipment": self.eq, "class": "PT", "name": "Discharge pressure"})["data"]["tag"]
        self.ok("mount", {"item": self.pt, "on": f"L{self.l2}", "after": self.hv})
        pip = json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))
        for ln in pip["lines"]:
            ln.update({"design_temperature": 120, "dn": 50, "design_pressure": 6})
        (self.root / "03_schematics" / "pid" / "piping_model.json").write_text(json.dumps(pip, indent=2) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pid/piping_model.json")
        for code, d in (("BL-RET", "in"), ("BL-OUT", "out")):
            self.ok("battery_limit_add", {"code": code, "name": code, "kind": "process", "direction": d})

    def test_inlet_in_use_names_the_line_form(self):
        r = ops.run(self.root, "connect", {"from": "BL-RET", "to": f"{self.filt}:N1"}, actor="engineer")
        self.assertFalse(r["ok"])
        self.assertIn(f"to = L{int(self.l2):04d}", r["error"]["message"])

    def test_branch_in_after_the_valve(self):
        before_n = len(self.lines())
        r = self.ok("connect", {"from": "BL-RET", "to": f"L{self.l2}", "after": self.hv})
        tee = r["data"]["tee"]
        lines = self.lines()
        self.assertEqual(before_n + 2, len(lines))
        kept = self.line(self.l2)
        self.assertEqual(f"{tee}:N1", kept["to"])
        self.assertEqual([self.hv], kept.get("inline"))
        self.assertFalse(kept.get("taps"))
        after = next(ln for ln in lines if ln.get("from") == f"{tee}:N2")
        self.assertEqual(f"{self.filt}:N1", after["to"])
        self.assertEqual(self.pt, after["taps"][0]["item"], "the tap after the valve goes with the piece after the tee")
        self.assertEqual((120, 50, 6), (after.get("design_temperature"), after.get("dn"), after.get("design_pressure")))
        branch = next(ln for ln in lines if ln.get("to") == f"{tee}:N3")
        self.assertEqual("BL-RET", branch["from"])
        self.assertEqual(120, branch.get("design_temperature"))

    def test_branch_out_at_the_start(self):
        r = self.ok("connect", {"from": f"L{self.l1}", "to": "BL-OUT"})
        tee = r["data"]["tee"]
        kept = self.line(self.l1)
        self.assertEqual(f"{tee}:N2", kept["from"], "a tee at the start: the number stays after it")
        self.assertTrue(any(ln.get("from") == f"{tee}:N3" and ln.get("to") == "BL-OUT" for ln in self.lines()))

    def test_ai_one_proposal(self):
        from openpnid.ops import assistant
        assistant.set_proposals(self.root, True, "engineer")
        r = self.ok("connect", {"from": "BL-RET", "to": f"L{self.l2}", "before": self.hv}, actor="ai:test")
        self.assertTrue(r.get("proposal"), r)
        self.assertTrue(any("a tee on" in c for c in r["changes"]), r["changes"])


class DrawnPlant(Plant):
    """The plant with its P&ID generated, and a battery limit BL-OUT."""

    def setUp(self):
        super().setUp()
        self.ok("battery_limit_add", {"code": "BL-OUT", "name": "Sample", "kind": "process", "direction": "out"})
        self.ok("generate", {"what": "pid"})
        self.drawing = next((self.root / "03_schematics" / "pid").glob("*.drawio"))


class TeeOnADrawnLine(DrawnPlant):
    """#35: a P&ID drawn, then a tee is born on the line pump → filter (a branch from the outlet of the pump, or into the line): at the next
    Generate the tee sits on the route of the old line, not in the parking, and the pieces of the line are drawn."""

    def parked(self):
        rows = self.sql("SELECT value FROM meta WHERE key = 'pid_parked'")
        return json.loads(rows[0][0]) if rows else []

    def check_tee(self, tee):
        self.ok("generate", {"what": "pid"})
        self.assertNotIn(tee, self.parked())
        import xml.etree.ElementTree as ET
        root = ET.parse(self.drawing).getroot()
        cells = {c.get("id"): c for c in root.iter("object")}
        self.assertIn(f"o:{tee}", cells)
        g = cells[f"o:{tee}"].find("mxCell/mxGeometry")
        x, y = float(g.get("x", 0)), float(g.get("y", 0))
        pump = cells[f"o:{self.pump}"].find("mxCell/mxGeometry")
        filt = cells[f"o:{self.filt}"].find("mxCell/mxGeometry")
        xs = sorted([float(pump.get("x", 0)), float(filt.get("x", 0))])
        ys = sorted([float(pump.get("y", 0)), float(filt.get("y", 0))])
        self.assertTrue(xs[0] - 60 <= x <= xs[1] + 120 and ys[0] - 120 <= y <= ys[1] + 120, (x, y, xs, ys))
        edges = [c for c in root.iter("mxCell") if c.get("edge") == "1" and any(str(c.get(k) or "").startswith(f"o:{tee}:") for k in ("source", "target"))]
        self.assertEqual(3, len(edges), "the two pieces of the cut line and the branch are drawn")

    def test_branch_from_the_outlet(self):
        r = self.ok("connect", {"from": f"{self.pump}:N2", "to": "BL-OUT"})
        self.check_tee(r["data"]["tee"])

    def test_branch_out_of_the_line(self):
        r = self.ok("connect", {"from": f"L{self.l2}", "to": "BL-OUT"})
        self.check_tee(r["data"]["tee"])


class TypicalNewObjectParked(Base):
    """#30: two instances of EVAP_STAGE on one sheet, the lines from a tee of the sheet to their ports with waypoints; an object added
    to the typical and not mounted goes to the parking — the blocks keep their place and the routes their waypoints."""

    def setUp(self):
        super().setUp()
        import xml.etree.ElementTree as ET
        from openpnid.pid.pid_drawio import diagram_root
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed"})["data"]["id"]
        self.ok("item_add", {"equipment": eq, "class": "TK", "name": "Tank"})
        pfd = self.model("pfd")
        pfd["equipment"][0]["sub"][0]["components"] = TWO
        pfd["typicals"] = [{"code": "EVAP_STAGE", "name": "Stage", "ports": [{"code": "FEED", "name": "Feed", "kind": "process", "direction": "in"}],
                            "sub": [{"class": "TK", "role": "vessel", "name": "Vessel {n}", "components": TWO},
                                    {"class": "PU", "role": "pump", "name": "Pump {n}", "components": PUMP}]}]
        pfd["equipment"] += [{"unit": "30010", "name": "Stage 1", "typical": "EVAP_STAGE", "n": 1},
                             {"unit": "30010", "name": "Stage 2", "typical": "EVAP_STAGE", "n": 2}]
        self.write("pfd", pfd)
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        self.i1, self.i2 = [e["id"] for e in self.model("pfd")["equipment"] if e.get("typical")]
        self.ok("connect", {"from": "EVAP_STAGE.vessel:N2", "to": "EVAP_STAGE.pump:N1"})
        self.ok("connect", {"from": "30010TK001:N2", "to": f"{self.i1}:FEED"})
        self.ok("connect", {"from": "30010TK001:N2", "to": f"{self.i2}:FEED"})
        self.ok("sheets_edit", {"moves": [{"equipment": eq, "to": f"inst-{self.i1}"}, {"equipment": self.i2, "to": f"inst-{self.i1}"}]})
        self.ok("generate", {"what": "pid"})
        self.drawing = next((self.root / "03_schematics" / "pid").glob("*.drawio"))
        tree = ET.parse(self.drawing)
        page = next(d for d in tree.getroot().iter("diagram") if d.get("id") == f"inst-{self.i1}")
        diagram_root(page)
        for n, c in enumerate(c for c in page.iter("mxCell") if c.get("edge") == "1" and "port" in str(c.get("target"))):
            ET.SubElement(ET.SubElement(c.find("mxGeometry"), "Array", **{"as": "points"}), "mxPoint", x="300", y=str(400 + 10 * n))
        tree.write(self.drawing, encoding="utf-8", xml_declaration=True)
        self.ok("generate", {"what": "pid"})

    def geometry(self):
        import xml.etree.ElementTree as ET
        from openpnid.pid.pid_drawio import diagram_root
        out = {}
        for d in ET.parse(self.drawing).getroot().iter("diagram"):
            if d.get("id") != f"inst-{self.i1}":
                continue
            diagram_root(d)
            for o in d.iter("object"):
                g = o.find("mxCell/mxGeometry")
                if g is not None and o.find("mxCell").get("vertex") == "1" and str(o.get("id")).startswith("i:"):
                    out[o.get("id")] = (round(float(g.get("x", 0))), round(float(g.get("y", 0))))
            for c in d.iter("mxCell"):
                if c.get("edge") == "1" and "port" in str(c.get("target")):
                    g = c.find("mxGeometry")
                    out[c.get("target")] = [(p.get("x"), p.get("y")) for p in g.findall("./Array/mxPoint")]
        return out

    def test_blocks_and_routes_stay(self):
        before = self.geometry()
        self.assertEqual(2, sum(1 for k, v in before.items() if k.endswith(":port:FEED") and isinstance(v, list) and v))
        self.ok("item_add", {"typical": "EVAP_STAGE", "role": "pvrv", "class": "PVRV", "name": "Breather {n}"})
        self.ok("generate", {"what": "pid"})
        after = self.geometry()
        changed = {k: (v, after.get(k)) for k, v in before.items() if after.get(k) != v}
        self.assertEqual({}, changed)


class ThreeWay(Plant):
    """#48: a three-way control valve (TV, valve_type three-way mixing): inlet, outlet and the third port; two lines enter it (mixing) and
    the Check accepts them; inlet_2 on a thermostatic valve names the third port."""

    def test_mixing_control_valve(self):
        tv = self.ok("item_add", {"equipment": self.eq, "class": "TV", "name": "Mixing valve", "attrs": {"valve_type": "three-way mixing"}})["data"]["tag"]
        roles = {r[0] for r in self.sql("SELECT co.role FROM component co JOIN v_tag t ON t.sub_equipment_id = co.sub_equipment_id WHERE t.tag15p = ?", (tv,))}
        self.assertTrue({"inlet", "outlet", "outlet_2"} <= roles, roles)
        for code in ("BL-HOT", "BL-COLD"):
            self.ok("battery_limit_add", {"code": code, "name": code, "kind": "process", "direction": "in"})
        comps = {r[0]: r[1] for r in self.sql("SELECT co.role, co.name FROM component co JOIN v_tag t ON t.sub_equipment_id = co.sub_equipment_id WHERE t.tag15p = ?", (tv,))}
        self.ok("connect", {"from": "BL-HOT", "to": f"{tv}:{comps['inlet']}"})
        self.ok("connect", {"from": "BL-COLD", "to": f"{tv}:{comps['outlet_2']}"})
        self.ok("connect", {"from": f"{tv}:{comps['outlet']}", "to": f"{self.tank}:N1"})
        out = self.cmd("check", ok=False)
        self.assertNotIn(f"{tv}:{comps['outlet_2']}", "\n".join(ln for ln in out.splitlines() if "direction" in ln))
        r = self.cmd("tags", ok=False)
        self.assertIn(tv, r)

    def test_second_inlet_names_the_third_port(self):
        tcv = self.ok("item_add", {"equipment": self.eq, "class": "TCV", "name": "Thermostatic", "attrs": {"type": "3-way mixing"}})["data"]["tag"]
        r = ops.run(self.root, "component_add", {"item": tcv, "role": "inlet_2"}, actor="engineer")
        self.assertFalse(r["ok"])
        self.assertIn("outlet_2", r["error"]["message"])


class SheetImage(DrawnPlant):
    """#36: sheet_image of the drawn sheet — the overlaps listed with their ids, a PNG when Playwright is here (whole page, and the area
    around a tag), nothing of the project changed; through MCP the image itself."""

    def test_overlaps_and_picture(self):
        before = sorted((p.relative_to(self.root).as_posix(), p.stat().st_mtime) for p in self.root.rglob("*") if p.is_file())
        r = self.ok("sheet_image", {"sheet": "pid-30010"}, actor="ai:test")
        self.assertEqual("pid-30010", r["data"]["sheet"])
        self.assertIsInstance(r["data"]["overlaps"], list)
        r2 = ops.run(self.root, "sheet_image", {"sheet": "nowhere"}, actor="ai:test")
        self.assertEqual("unknown_sheet", r2["error"]["code"])
        try:
            import playwright.sync_api  # noqa: F401
        except ImportError:
            self.assertTrue(any("Playwright" in w for w in r["warnings"]), r)
            return
        if r["data"]["image"] is None:                         # Playwright without its Chromium: the answer says it, the overlaps are there
            self.assertTrue(any("chromium" in w for w in r["warnings"]), r)
            return
        from PIL import Image
        full = Image.open(r["data"]["image"]).size
        self.assertGreater(full[0], 400)
        r = self.ok("sheet_image", {"sheet": "15P-DRY-30010-PID-001", "tag": self.pump, "size": 200}, actor="ai:test")
        self.assertTrue(Path(r["data"]["image"]).is_file())
        after = sorted((p.relative_to(self.root).as_posix(), p.stat().st_mtime) for p in self.root.rglob("*") if p.is_file())
        self.assertEqual([x for x in before if not x[0].startswith("00_management")], [x for x in after if not x[0].startswith("00_management")])

    def test_overlap_found(self):
        import xml.etree.ElementTree as ET
        from openpnid.pid.pid_drawio import diagram_root
        tree = ET.parse(self.drawing)
        page = next(d for d in tree.getroot().iter("diagram") if d.get("id") == "pid-30010")
        root = diagram_root(page)
        g = {o.get("id"): o.find("mxCell/mxGeometry") for o in root.iter("object")}
        gp, gf = g[f"o:{self.pump}"], g[f"o:{self.filt}"]
        gf.set("x", gp.get("x")); gf.set("y", gp.get("y"))
        tree.write(self.drawing, encoding="utf-8", xml_declaration=True)
        found = self.ok("sheet_image", {"sheet": "pid-30010"}, actor="ai:test")["data"]["overlaps"]
        self.assertIn({"kind": "symbol on symbol", "ids": sorted([f"o:{self.pump}", f"o:{self.filt}"])},
                      [{"kind": f["kind"], "ids": sorted(f["ids"])} for f in found])


class ProjectColour(Base):
    """#32: a project and its fork on one dashboard have different colours; the colour survives a restart; the setting is saved and
    'automatic' gives the program's colour back; every colour of the palette is readable."""

    def setUp(self):
        super().setUp()
        from openpnid import project as prj
        self._reg = prj.REGISTRY_FILE
        prj.REGISTRY_FILE = self.tmp / "projects.json"             # a registry of this test only
        prj.touch_registry(self.root, json.loads((self.root / "project.json").read_text(encoding="utf-8")))
        self.cmd("save-as", str(self.tmp / "fork"), "--code", "15P-DRY_T")
        self.fork = self.tmp / "fork"
        prj.touch_registry(self.fork, json.loads((self.fork / "project.json").read_text(encoding="utf-8")))

    def tearDown(self):
        from openpnid import project as prj
        prj.REGISTRY_FILE = self._reg
        super().tearDown()

    def test_fork_differs_and_stays(self):
        from openpnid.webui import project_colour as pc
        from openpnid.webui import server
        a, b = pc.ensure(self.root), pc.ensure(self.fork)
        self.assertEqual("blue", a, "the source keeps the look of before")
        self.assertNotEqual(a, b)
        self.assertEqual(b, pc.ensure(self.fork), "stable")
        self.assertEqual(b, json.loads((self.fork / "project.json").read_text(encoding="utf-8"))["project"]["colour_auto"])
        app = server.open_app({}, root=self.fork)
        from openpnid.db import ProjectDB
        db = ProjectDB(self.fork)
        try:
            page = app.page("Dashboard", "<p>x</p>", db, user="test")
        finally:
            db.con.close()
        self.assertIn(pc.PALETTE[b][0], page)
        self.assertIn("rel='icon'", page)

    def test_setting_and_automatic(self):
        from openpnid import settings as st
        from openpnid.webui import project_colour as pc
        pc.ensure(self.fork)
        st.apply(self.fork, {"project": {"colour": "plum"}}, None, user="test")
        self.assertEqual("plum", pc.of_config(json.loads((self.fork / "project.json").read_text(encoding="utf-8"))))
        st.apply(self.fork, {"project": {"colour": "auto"}}, None, user="test")
        cfg = json.loads((self.fork / "project.json").read_text(encoding="utf-8"))
        self.assertNotIn("colour", cfg["project"])
        self.assertNotEqual("blue", pc.of_config(cfg))
        with self.assertRaises(ValueError):
            st.apply(self.fork, {"project": {"colour": "red"}}, None, user="test")
        self.cmd("save-as", str(self.tmp / "fork2"), cwd=self.fork)
        self.assertNotIn("colour_auto", json.loads((self.tmp / "fork2" / "project.json").read_text(encoding="utf-8"))["project"])

    def test_palette_readable(self):
        from openpnid.webui import project_colour as pc
        for key, (head, tint) in pc.PALETTE.items():
            self.assertGreaterEqual(pc.contrast("#ffffff", head), 4.5, key)
            self.assertGreaterEqual(pc.contrast("#222222", tint), 4.5, key)
            for meaning in ("#a33e03", "#18a303"):                   # the red and the green of the dashboard stay readable on the tint
                self.assertGreaterEqual(pc.contrast(meaning, tint), 3.0, (key, meaning))


class WhoPlacedIt(DrawnPlant):
    """0.17.2 (#39): every symbol and route of a sheet says who placed it — auto (Generate), ai (an operation), person (moved in draw.io);
    a drawing of before has everything person; placed_reset gives a selection back to the program; sheet_geometry reads it."""

    def geo(self, **kw):
        return {o["id"]: o for o in self.ok("sheet_geometry", {"sheet": "pid-30010", **kw}, actor="ai:test")["data"]["objects"]}

    def move(self, cid, dx):
        import xml.etree.ElementTree as ET
        tree = ET.parse(self.drawing)
        for o in tree.getroot().iter("object"):
            if o.get("id") == cid:
                g = o.find("mxCell/mxGeometry")
                g.set("x", str(float(g.get("x")) + dx))
        tree.write(self.drawing, encoding="utf-8")

    def test_auto_person_and_back(self):
        geo = self.geo()
        tank = f"o:{self.tank}"
        self.assertEqual("auto", geo[tank]["placed"])
        self.assertTrue(all(o["placed"] == "auto" for o in geo.values()), geo)
        x0 = geo[tank]["x"]
        self.move(tank, 100)                                         # moved by hand in draw.io
        self.assertEqual("person", self.geo()[tank]["placed"])
        self.assertEqual([tank], list(self.geo(placed="person")))
        self.ok("generate", {"what": "pid"})
        geo = self.geo()
        self.assertEqual(("person", x0 + 100), (geo[tank]["placed"], geo[tank]["x"]))     # kept where the person put it, and said
        r = ops.run(self.root, "placed_reset", {"sheet": "pid-30010", "ids": [self.tank]})
        self.assertEqual("missing_parameter", r["error"]["code"])                       # the drawing must be closed in draw.io
        r = self.ok("placed_reset", {"sheet": "pid-30010", "ids": [self.tank], "closed_in_drawio": True})
        self.assertEqual([tank], r["data"]["ids"])
        geo = self.geo()
        self.assertEqual(("auto", x0 + 100), (geo[tank]["placed"], geo[tank]["x"]))       # nothing moved
        self.ok("generate", {"what": "pid"})
        self.assertEqual("auto", self.geo()[tank]["placed"])

    def test_a_drawing_of_before(self):
        import xml.etree.ElementTree as ET
        tree = ET.parse(self.drawing)
        for o in tree.getroot().iter("object"):
            o.attrib.pop("p15_at", None)
            o.attrib.pop("p15_placed", None)
        tree.write(self.drawing, encoding="utf-8")
        geo = self.geo()
        drawn = [o for o in geo.values() if not o.get("parked")]
        self.assertTrue(drawn and all(o["placed"] == "person" for o in drawn), geo)
        self.ok("generate", {"what": "pid"})
        self.assertEqual("person", self.geo()[f"o:{self.tank}"]["placed"])


class PlaceOnASheet(WhoPlacedIt):
    """0.17.2 (#37, #40): sheet_place moves only what it lists — by coordinates or by relation (left_of / right_of… with gap, between,
    on_line after / before), never onto another symbol; what a person placed only with also_placed; the drawing closed in draw.io; the
    session undoes it; Generate keeps it, placed ai."""

    def place(self, items=None, routes=None, **kw):
        return ops.run(self.root, "sheet_place", {"sheet": "pid-30010", "items": items or [], "routes": routes or [], "closed_in_drawio": True, **kw},
                       actor="ai:test", approved_by="engineer")

    def texts(self):
        import xml.etree.ElementTree as ET
        from openpnid.ops.sheet_image import geometry
        from openpnid.pid.pid_drawio import diagram_root
        d = next(d for d in ET.parse(self.drawing).getroot().iter("diagram") if d.get("id") == "pid-30010")
        return geometry(diagram_root(d))["texts"]

    def test_by_coordinates_with_the_texts(self):
        pump = f"o:{self.pump}"
        before = self.geo()
        texts = {k: v for k, v in self.texts().items() if k.startswith(f"tg:{pump}")}
        self.assertTrue(texts)
        r = ops.run(self.root, "sheet_place", {"sheet": "pid-30010", "items": [{"tag": self.pump, "x": 900, "y": 700}]}, actor="ai:test", approved_by="engineer")
        self.assertEqual("missing_parameter", r["error"]["code"])                      # closed_in_drawio
        r = self.place([{"tag": self.pump, "x": 900, "y": 700}])
        self.assertTrue(r["ok"], r)
        geo = self.geo()
        self.assertEqual((900, 700, "ai"), (geo[pump]["x"], geo[pump]["y"], geo[pump]["placed"]))
        self.assertEqual(before[f"o:{self.tank}"]["x"], geo[f"o:{self.tank}"]["x"])      # nothing else moved
        now = self.texts()
        dx = 900 - before[pump]["x"]
        for k, (x, *_rest) in texts.items():
            self.assertAlmostEqual(x + dx, now[k][0], places=0)                      # its tag went with it
        self.ok("generate", {"what": "pid"})
        geo = self.geo()
        self.assertEqual((900, 700, "ai"), (geo[pump]["x"], geo[pump]["y"], geo[pump]["placed"]))

    def test_what_a_person_placed(self):
        tank = f"o:{self.tank}"
        self.move(tank, 60)
        x = self.geo()[tank]["x"]
        r = self.place([{"tag": self.tank, "x": 1200, "y": 900}])
        self.assertTrue(r["ok"], r)
        self.assertEqual([tank], r["data"]["placed_by_person"])
        self.assertEqual(x, self.geo()[tank]["x"])                                     # left where the person put it
        self.assertTrue(r["ok"] and self.place([{"tag": self.tank, "x": 1200, "y": 900}], also_placed=True)["ok"])
        self.assertEqual(1200, self.geo()[tank]["x"])

    def test_by_relation_never_on_a_symbol(self):
        from openpnid.ops.sheet_image import _overlap
        r = self.place([{"tag": self.filt, "right_of": self.tank, "gap": 80}])
        self.assertTrue(r["ok"], r)
        geo = self.geo()
        rect = lambda k: (geo[k]["x"], geo[k]["y"], geo[k]["w"], geo[k]["h"])           # noqa: E731
        t, f = rect(f"o:{self.tank}"), rect(f"o:{self.filt}")
        self.assertGreaterEqual(f[0], t[0] + t[2])
        others = [rect(k) for k in geo if k != f"o:{self.filt}" and not geo[k].get("parked")]
        self.assertFalse(any(_overlap(f, o, 2.0) for o in others), (f, others))
        r = self.place([{"tag": self.pump, "between": [self.tank, self.filt]}])
        self.assertTrue(r["ok"], r)
        r = self.place([{"tag": self.pump, "on_line": self.l1, "after": self.tank, "gap": 60}])
        self.assertTrue(r["ok"], r)
        self.assertIn("on line", r["changes"][0])
        r = self.place([{"tag": self.pump, "left_of": "nothing-here"}])
        self.assertEqual("not_found", r["error"]["code"])

    def test_the_session_undoes_it(self):
        self.ok("session_begin", {"note": "place"})
        was = self.drawing.read_bytes()
        self.assertTrue(self.place([{"tag": self.pump, "x": 900, "y": 700}])["ok"])
        self.assertNotEqual(was, self.drawing.read_bytes())
        self.ok("session_undo", {})
        self.assertEqual(was, self.drawing.read_bytes())


class HeaderSpace(DrawnPlant):
    """0.17.2 (#41): header_space spreads the tees of a header between its ends and puts the end boxes of the branches under them —
    only when asked; no room: nothing moves; what a person placed is a fixed point."""

    def setUp(self):
        super().setUp()
        for code in ("BL-A", "BL-B", "BL-C"):
            self.ok("battery_limit_add", {"code": code, "name": code, "kind": "process", "direction": "out"})
            self.ok("connect", {"from": f"L{int(self.l2):04d}", "to": code})
        self.ok("generate", {"what": "pid"})
        self.tees = [f"30010TEE00{n}" for n in (1, 2, 3)]

    def geo(self):
        return {o["id"]: o for o in self.ok("sheet_geometry", {"sheet": "pid-30010"})["data"]["objects"]}

    def space(self):
        return self.ok("header_space", {"line": self.l2, "closed_in_drawio": True}, actor="ai:test", approved_by="engineer")

    def test_no_room_then_spaced(self):
        was = self.drawing.read_bytes()
        r = self.space()
        self.assertIn("no room", r["changes"][0])
        self.assertEqual(was, self.drawing.read_bytes())                                 # nothing moved
        self.ok("sheet_place", {"sheet": "pid-30010", "items": [{"tag": self.filt, "x": 1300, "y": 300}], "closed_in_drawio": True})
        r = self.space()
        self.assertEqual([f"o:{t}" for t in self.tees], r["data"]["moved"])
        geo = self.geo()
        xs = [geo[f"o:{t}"]["x"] for t in self.tees]
        self.assertAlmostEqual(xs[1] - xs[0], xs[2] - xs[1], delta=1)                    # evenly
        self.assertEqual({"ai"}, {geo[f"o:{t}"]["placed"] for t in self.tees})
        self.assertEqual(1, len({geo[f"o:{t}"]["y"] for t in self.tees}))               # on one run
        self.ok("generate", {"what": "pid"})
        self.assertEqual([], json.loads(self.sql("SELECT value FROM meta WHERE key = 'pid_parked'")[0][0]))
        r = self.space()                                                                 # the boxes of the branches, under their tees
        geo = self.geo()
        for t, bl in zip(self.tees, ("BL-A", "BL-B", "BL-C")):
            box = geo[f"b:pid-30010:{bl}"]
            self.assertAlmostEqual(box["x"] + box["w"] / 2, geo[f"o:{t}"]["x"] + geo[f"o:{t}"]["w"] / 2, delta=1)
        self.assertEqual([], r["warnings"])

    def test_the_button_of_the_line(self):
        from support import Web
        self.ok("sheet_place", {"sheet": "pid-30010", "items": [{"tag": self.filt, "x": 1300, "y": 300}], "closed_in_drawio": True})
        idx = next(i for i, ln in enumerate(self.lines()) if str(ln.get("number")) == self.l2)
        url = f"/model/piping/lines/{idx}/edit"
        web = Web(type("P", (), {"root": self.root})())
        try:
            body = web.get(url)[2]
            self.assertIn("Space the header", body)
            status, h, _b = web.post("/line/header-space", {"line": self.l2, "back": url})
            self.assertEqual(303, status)
            self.assertIn("tee 30010TEE001", web.get(url)[2])
        finally:
            web.close()
        self.assertEqual("auto", self.geo()["o:30010TEE001"]["placed"])                # asked by a person, placed by the program

    def test_a_tee_of_a_person_stays(self):
        self.ok("sheet_place", {"sheet": "pid-30010", "items": [{"tag": self.filt, "x": 1300, "y": 300}], "closed_in_drawio": True})
        self.ok("sheet_place", {"sheet": "pid-30010", "items": [{"tag": self.tees[1], "x": 1000, "y": 200}], "closed_in_drawio": True})
        self.assertEqual("person", self.geo()[f"o:{self.tees[1]}"]["placed"])          # placed by a person (sheet_place of a person)
        r = self.space()
        self.assertNotIn(f"o:{self.tees[1]}", r["data"]["moved"])
        self.assertEqual(1000, self.geo()[f"o:{self.tees[1]}"]["x"])


class NotesForTheAI(DrawnPlant):
    """0.17.2 (#43): a text that starts with AI: is a note for the AI — Generate keeps it on the layer AI notes (not in the PDF),
    sheet_notes reads it with what is near and what its arrow points to, status counts the open ones, sheet_note_done greys it."""

    def write_note(self):
        import xml.etree.ElementTree as ET
        from openpnid.pid.pid_drawio import diagram_root
        tree = ET.parse(self.drawing)
        d = next(d for d in tree.getroot().iter("diagram") if d.get("id") == "pid-30010")
        root = diagram_root(d)
        g = next(o for o in root.iter("object") if o.get("id") == f"o:{self.filt}").find("mxCell/mxGeometry")
        x, y = float(g.get("x")) + 120, float(g.get("y")) - 60
        c = ET.SubElement(root, "mxCell", id="hand-note-1", value="AI: put the filter <b>closer</b> to the pump",
                          style="text;html=1;", vertex="1", parent="notes")
        ET.SubElement(c, "mxGeometry", x=str(x), y=str(y), width="160", height="30", **{"as": "geometry"})
        a = ET.SubElement(root, "mxCell", id="hand-arrow-1", style="endArrow=classic;html=1;", edge="1", parent="notes",
                          source="hand-note-1", target=f"o:{self.filt}")
        ET.SubElement(a, "mxGeometry", relative="1", **{"as": "geometry"})
        tree.write(self.drawing, encoding="utf-8")

    def test_read_count_done_and_not_printed(self):
        self.write_note()
        self.ok("generate", {"what": "pid"})
        self.assertIn('parent="ai_notes"', self.drawing.read_text(encoding="utf-8"))
        notes = self.ok("sheet_notes", {}, actor="ai:test")["data"]["notes"]
        self.assertEqual(1, len(notes), notes)
        n = notes[0]
        self.assertEqual(("pid-30010", "hand-note-1", "put the filter closer to the pump", None, self.filt),
                         (n["sheet"], n["id"], n["text"], n["done"], n.get("points_to")))
        self.assertIn(self.filt, n["near"])
        self.assertTrue(any("note(s) for the AI" in t for t in self.ok("status", {}, actor="ai:test")["data"]["to_do"]))
        r = ops.run(self.root, "sheet_note_done", {"sheet": "pid-30010", "notes": ["hand-note-1"]})
        self.assertEqual("missing_parameter", r["error"]["code"])
        self.ok("sheet_note_done", {"sheet": "pid-30010", "notes": ["hand-note-1"], "closed_in_drawio": True}, actor="ai:test", approved_by="engineer")
        n = self.ok("sheet_notes", {}, actor="ai:test")["data"]["notes"][0]
        self.assertRegex(n["done"] or "", r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual("put the filter closer to the pump", n["text"])
        self.assertFalse(any("note(s) for the AI" in t for t in self.ok("status", {}, actor="ai:test")["data"]["to_do"]))
        self.ok("generate", {"what": "pid"})                                              # kept, grey, at the next Generate
        self.assertTrue(self.ok("sheet_notes", {}, actor="ai:test")["data"]["notes"][0]["done"])
        import xml.etree.ElementTree as ET
        from openpnid.pid.notes import hide_for_print
        tree = ET.parse(self.drawing)
        self.assertGreaterEqual(hide_for_print(tree), 1)
        layers = [c for c in tree.getroot().iter("mxCell") if c.get("id") == "ai_notes"]
        self.assertTrue(layers and all(c.get("visible") == "0" for c in layers))


class BeforeAfter(DrawnPlant):
    """0.17.2 (#42): Before / after of a waiting proposal — drawn on a copy (the project does not change): the new symbol in green on
    the page after; the button on the page Requests; the layer AI notes once per page however many times Generate runs."""

    def test_on_a_copy(self):
        import re
        from openpnid.ops import requests as rq
        from openpnid.ops.before_after import make
        self.ok("generate", {"what": "pid"})
        text = self.drawing.read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r'<diagram ', text)), len(re.findall(r'id="ai_notes"', text)))
        r = ops.run(self.root, "item_add", {"equipment": self.eq, "class": "PU", "name": "Second pump"}, actor="ai:test")
        self.assertTrue(r.get("needs_approval"), r)
        was = sorted((q.relative_to(self.root).as_posix(), q.stat().st_mtime) for q in self.root.rglob("*") if q.is_file() and "00_management" not in q.parts)
        req = next(x for x in rq.all_requests(self.root) if x["id"] == r["request"])
        res = make(self.root, req)
        now = sorted((q.relative_to(self.root).as_posix(), q.stat().st_mtime) for q in self.root.rglob("*") if q.is_file() and "00_management" not in q.parts)
        self.assertEqual(was, now)                                                       # the project did not change
        try:
            import playwright.sync_api  # noqa: F401
        except ImportError:
            self.assertIn("Playwright", res["error"])
            return
        self.assertEqual(1, len(res["pages"]), res)
        self.assertEqual(["30010PU002"], res["pages"][0]["new"])
        self.assertTrue(Path(res["pages"][0]["after"]).is_file())
        from support import Web
        web = Web(type("P", (), {"root": self.root})())
        try:
            self.assertIn(f"/requests/{r['request']}/before-after", web.get("/requests")[2])
            body = web.get(f"/requests/{r['request']}/before-after")[2]
            self.assertIn("new: 30010PU002", body)
            src = re.search(r"src='[^']*?(/sheet-image/[^']+)'", body)[1]
            self.assertEqual(200, web.get(src)[0])
        finally:
            web.close()


if __name__ == "__main__":
    unittest.main()
