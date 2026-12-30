"""0.16.28: an assistant mounts an object inside a typical (plan of the night of 28/12, §0ter, with the rest of point 6 of §0quater).
Up to 0.16.27 connect, mount, mount_by_role and mount_move refused an object of a typical (typical_instance: "Mount… in the form of
CODE.role, dashboard"): only a person could mount it, from the dashboard. Now they write what the dashboard writes — 'mounted_on' of the
object in the typical for a nozzle of another object of the typical (CODE.role:N), a tap of the line of the typical for CODE:L1 — and
every instance follows at the Load. The barriers are those of a plain line. Built from nothing, so it runs in the public tree too."""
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
from openpnid import piping_order as po   # noqa: E402
from openpnid.db import ProjectDB   # noqa: E402

PC = {"name": "N1", "kind": "nozzle", "role": "process_connection", "direction": "bidir"}
VALVE = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]
TYPICAL = {"code": "SEP_STAGE", "name": "Separation stage", "sub": [
    {"class": "TK", "role": "vessel", "name": "Vessel {n}", "components": [
        {"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"},
        {"name": "N3", "kind": "nozzle", "role": "vent", "direction": "out"}, {"name": "N4", "kind": "nozzle", "role": "temperature_probe", "direction": "bidir"},
        {"name": "N5", "kind": "nozzle", "role": "drain", "direction": "out"}]},
    {"class": "PU", "role": "pump", "name": "Pump {n}", "components": [
        {"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "discharge", "direction": "out"}]},
    {"class": "TT", "role": "t_out", "name": "Temperature {n}", "components": [PC]},
    {"class": "TT", "role": "t_in", "name": "Inlet temperature {n}"},                      # no process connection yet: it is added
    {"class": "TT", "role": "t_top", "name": "Top temperature {n}", "components": [PC]},
    {"class": "PT", "role": "p_line", "name": "Line pressure {n}", "components": [PC]},
    {"class": "HV", "role": "drain_valve", "name": "Drain valve {n}", "components": VALVE},
    {"class": "CV", "role": "check", "name": "Check valve {n}", "components": VALVE},
    {"class": "CAP", "role": "cap", "name": "Cap {n}"}]}
CODE = "SEP_STAGE"


class MountInTheTypical(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-typmount-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Mount in a typical", cwd=self.tmp)
        self.cmd("init")
        ai_writes_directly(self.root)
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        for c, name in (("TK", "Tank"), ("TT", "Temperature")):
            self.ok("item_add", {"equipment": eq, "class": c, "name": name})
        pfd = self.model("pfd")
        tank = next(s for e in pfd["equipment"] for s in e["sub"] if s["class"] == "TK")
        tank["components"] = [{"name": "N7", "kind": "nozzle", "role": "temperature_probe", "direction": "bidir"}]
        pfd["typicals"] = [json.loads(json.dumps(TYPICAL))]
        pfd["equipment"] += [{"unit": "30010", "name": f"Stage {n}", "typical": CODE, "n": n} for n in (1, 2, 3)]
        self.path("pfd").write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        self.ok("connect", {"from": f"{CODE}.vessel:N2", "to": f"{CODE}.pump:N1"})          # the line of the typical, L1 after the Load
        self.inst = [e for e in self.model("pfd")["equipment"] if e.get("typical") == CODE]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ------------------------------------------------------------------ helpers
    def cmd(self, *args, cwd=None):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, (args, r.stdout + r.stderr)
        return r.stdout

    def ok(self, name, params, preview=False, actor="ai:test"):
        r = ops.run(self.root, name, params, actor=actor, preview=preview)
        self.assertTrue(r["ok"], (name, params, r))
        return r

    def refused(self, name, params, code, *words):
        before = self.texts()
        r = ops.run(self.root, name, params, actor="ai:test")
        self.assertFalse(r["ok"], (name, params, r))
        self.assertEqual(code, r["error"]["code"], r)
        for w in words:
            self.assertIn(w, r["error"]["message"])
        self.assertEqual(before, self.texts(), "a refusal writes nothing")
        return r

    def path(self, key):
        return self.root / "03_schematics" / {"pfd": "pfd/pfd_model.json", "piping": "pid/piping_model.json"}[key]

    def model(self, key):
        return json.loads(self.path(key).read_text(encoding="utf-8"))

    def texts(self):
        return {k: self.path(k).read_text(encoding="utf-8") if self.path(k).exists() else "" for k in ("pfd", "piping")}

    def rec(self, role):
        t = next(t for t in self.model("pfd")["typicals"] if t["code"] == CODE)
        return next(s for s in t["sub"] if s["role"] == role)

    def typ_line(self):
        return next(ln for ln in self.model("piping")["lines"] if ln.get("typical") == CODE)

    def tags(self, role):
        return [e["tags"][role] for e in self.model("pfd")["equipment"] if e.get("typical") == CODE]

    def mounted(self):
        db = ProjectDB(self.root)
        try:
            return {r["item"]: (r["host_kind"], r["host"], r["line"]) for r in db.rows("SELECT item, host_kind, host, line FROM v_mounted")}
        finally:
            db.con.close()

    # ------------------------------------------------------------------ the tests
    def test_a_instrument_on_a_nozzle_of_the_typical(self):
        r = self.ok("connect", {"from": f"{CODE}.t_out", "to": f"{CODE}.vessel:N4"})
        self.assertEqual("mount", r["data"]["action"])
        self.assertEqual("vessel:N4", self.rec("t_out")["mounted_on"])
        got = self.mounted()
        for tt, tk in zip(self.tags("t_out"), self.tags("vessel")):
            self.assertEqual(("nozzle", f"{tk}:N4", None), got[tt])
        self.assertEqual(3, len(self.tags("t_out")))

    def test_b_written_the_other_way_round_and_by_the_role_of_the_nozzle(self):
        self.ok("connect", {"from": f"{CODE}.vessel:temperature_probe", "to": f"{CODE}.t_out:N1"})
        self.assertEqual("vessel:N4", self.rec("t_out")["mounted_on"])

    def test_c_the_preview_lists_the_instances_and_writes_nothing(self):
        before = self.texts()
        r = self.ok("mount", {"item": f"{CODE}.t_out", "on": f"{CODE}.vessel:N4"}, preview=True)
        self.assertEqual(before, self.texts())
        text = " ".join(r["changes"])
        for tag in self.tags("t_out"):
            self.assertIn(tag, text)

    def test_d_drain_valve_cap_and_pressure_on_the_taps_of_the_typical_line(self):
        self.ok("mount", {"item": f"{CODE}.drain_valve", "on": f"{CODE}:L1"})
        self.ok("connect", {"from": f"{CODE}.cap", "to": f"{CODE}:L1"})
        taps = self.typ_line()["taps"]
        self.assertEqual([f"{CODE}.drain_valve", f"{CODE}.cap"], [t["item"] for t in taps])
        self.assertEqual(["T1", "T2"], [t.get("name") for t in taps])                             # named by the Load
        self.ok("mount", {"item": f"{CODE}.p_line", "on": f"{CODE}:L1", "after": "T1"})
        seq = [e["ref"].get("item") for e in po.sequence(self.typ_line()) if e["kind"] == "tap"]
        self.assertEqual([f"{CODE}.drain_valve", f"{CODE}.p_line", f"{CODE}.cap"], seq)
        got = self.mounted()
        for role in ("drain_valve", "cap", "p_line"):
            tags = self.tags(role)
            self.assertEqual(3, len(tags))
            self.assertEqual({"tap"}, {got[t][0] for t in tags}, role)
            self.assertEqual(3, len({got[t][2] for t in tags}), role)                         # three lines, one per instance
        self.cmd("load", "03_schematics/pid/piping_model.json")                                # and again: nothing is doubled
        self.assertEqual(9, sum(1 for v in self.mounted().values() if v[0] == "tap"))

    def test_e_an_open_tap_of_the_typical_line(self):
        self.ok("mount", {"item": f"{CODE}.cap", "on": f"{CODE}:L1"})
        self.ok("mount_move", {"item": f"{CODE}.cap", "on": f"{CODE}.vessel:N5"})
        self.assertEqual({"name": "T1"}, {k: v for k, v in self.typ_line()["taps"][0].items() if k != "role"})
        self.ok("mount", {"item": f"{CODE}.drain_valve", "on": f"{CODE}:L1:T1"})
        self.assertEqual(f"{CODE}.drain_valve", self.typ_line()["taps"][0]["item"])

    def test_f_the_barriers_of_a_plain_line(self):
        self.refused("mount", {"item": f"{CODE}.check", "on": f"{CODE}:L1"}, "not_a_mount", "tap")                         # not on a tap
        self.refused("mount", {"item": f"{CODE}.t_out", "on": f"{CODE}.vessel:N2"}, "taken", "L1", "not both")             # the end of a line
        self.refused("mount", {"item": f"{CODE}.t_out", "on": f"{CODE}.t_top:N1"}, "not_a_mount", "both")
        self.refused("mount", {"item": f"{CODE}.t_out", "on": f"{CODE}.vessel:N9"}, "not_a_nozzle", "N9")
        self.refused("mount", {"item": f"{CODE}.t_out", "on": f"{CODE}:L9"}, "unknown_line", "L9")
        self.refused("mount", {"item": f"{CODE}.t_out", "on": "30010TK001:N7"}, "not_a_mount", f"{CODE}.vessel:N")        # inside its typical
        self.refused("connect", {"from": f"{CODE}.t_out:N1", "to": "port:VENT"}, "not_a_mount", f"{CODE}:L")
        self.ok("mount", {"item": f"{CODE}.t_out", "on": f"{CODE}.vessel:N4"})
        self.refused("mount", {"item": f"{CODE}.t_top", "on": f"{CODE}.vessel:N4"}, "taken", f"{CODE}.t_out")             # one object per nozzle
        self.refused("mount", {"item": f"{CODE}.t_out", "on": f"{CODE}:L1"}, "mounted", "mount_move")                      # mounted elsewhere
        self.ok("connect", {"from": f"{CODE}.t_out", "to": f"{CODE}.vessel:N4"})                                          # the same place: nothing to move
        self.ok("inline_add", {"tag": f"{CODE}.drain_valve", "line": f"{CODE}:L1"})
        self.refused("mount", {"item": f"{CODE}.drain_valve", "on": f"{CODE}.vessel:N5"}, "already_in_line", "L1")       # an in-line object

    def test_g_an_object_of_an_instance_says_what_to_write(self):
        tt, tk = self.tags("t_top")[0], self.tags("vessel")[0]
        r = self.refused("connect", {"from": tt, "to": f"{tk}:N4"}, "typical_instance", f"{CODE}.t_top", f"{CODE}.vessel:N4")
        self.assertNotIn("dashboard", r["error"]["message"])
        self.refused("mount", {"item": tt, "on": f"{tk}:N4"}, "typical_instance", f"{CODE}.t_top")
        self.refused("mount_move", {"item": tt, "on": f"{tk}:N4"}, "instance", f"{CODE}.t_top")

    def test_h_its_process_connection_is_added(self):
        self.ok("mount", {"item": f"{CODE}.t_in", "on": f"{CODE}.vessel:N4"})
        self.assertIn("process_connection", [c.get("role") for c in self.rec("t_in").get("components") or []])

    def test_i_mount_move_inside_the_typical(self):
        self.ok("mount", {"item": f"{CODE}.t_out", "on": f"{CODE}.vessel:N4"})
        r = self.ok("mount_move", {"item": f"{CODE}.t_out", "on": f"{CODE}:L1"})
        self.assertNotIn("mounted_on", self.rec("t_out"))
        self.assertEqual(f"{CODE}.t_out", self.typ_line()["taps"][0]["item"])
        self.assertIn("vessel:N4", " ".join(r["changes"]))
        got = self.mounted()
        self.assertEqual({"tap"}, {got[t][0] for t in self.tags("t_out")})
        self.refused("mount_move", {"item": f"{CODE}.t_top", "on": f"{CODE}.vessel:N4"}, "not_mounted")

    def test_j_mount_by_role_inside_the_typical(self):
        r = self.ok("mount_by_role", {"item": f"{CODE}.t_out", "host": f"{CODE}.vessel"})
        self.assertEqual("vessel:N4", self.rec("t_out")["mounted_on"])
        r = self.ok("mount_by_role", {"item": f"{CODE}.t_top", "host": f"{CODE}.vessel"})          # N4 is taken: a nozzle is added
        vessel = self.rec("vessel")
        new = next(c for c in vessel["components"] if c["name"] not in ("N1", "N2", "N3", "N4", "N5"))
        self.assertEqual("temperature_probe", new["role"])
        self.assertEqual(f"vessel:{new['name']}", self.rec("t_top")["mounted_on"])
        self.assertIn(new["name"], " ".join(r["changes"]))
        got = self.mounted()
        for tt, tk in zip(self.tags("t_top"), self.tags("vessel")):
            self.assertEqual(("nozzle", f"{tk}:{new['name']}", None), got[tt])

    def test_k_generate(self):
        self.ok("mount", {"item": f"{CODE}.t_out", "on": f"{CODE}.vessel:N4"})
        self.ok("mount", {"item": f"{CODE}.drain_valve", "on": f"{CODE}:L1"})
        self.ok("generate", {"what": "pid"}, actor="engineer")
        text = "".join(f.read_text(encoding="utf-8") for f in (self.root / "03_schematics" / "pid").glob("*.drawio"))
        for tag in self.tags("t_out") + self.tags("drain_valve"):
            self.assertIn(tag, text)


if __name__ == "__main__":
    unittest.main()
