"""0.16.18: connect never makes a line where the object goes on its nozzle. An instrument (or a cap) hangs on a host: its process connection
is 'never the end of a line' (component catalog). Found on 28/12 with an instrument of an instance of a typical: written the other way
round (host -> instrument), or inside the typical (CODE.role), connect proposed a line; an instrument already mounted was moved
without a word. Built from nothing, so it runs in the public tree too."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO, Project, Web   # noqa: E402
from openpnid import ops   # noqa: E402

PC = {"name": "N1", "kind": "nozzle", "role": "process_connection", "direction": "bidir"}
TYPICAL = {"code": "SEP_STAGE", "name": "Separation stage", "ports": [{"code": "VENT", "name": "Vent", "kind": "process", "direction": "out"}], "sub": [
    {"class": "TK", "role": "vessel", "name": "Vessel {n}", "components": [
        {"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"},
        {"name": "N3", "kind": "nozzle", "role": "vent", "direction": "out"}, {"name": "N4", "kind": "nozzle", "role": "temperature_probe", "direction": "bidir"}]},
    {"class": "TT", "role": "t_out", "name": "Temperature {n}", "components": [PC]}]}


class NeverALine(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-noline-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Mount demo", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        for c, name in (("TK", "Tank"), ("PU", "Pump"), ("TT", "Temperature"), ("TT", "Second temperature"), ("CAP", "Cap")):
            self.ok("item_add", {"equipment": eq, "class": c, "name": name})
        pfd = self.model("pfd")
        tank = next(s for e in pfd["equipment"] for s in e["sub"] if s["class"] == "TK")
        tank["components"] = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"},
                              {"name": "N3", "kind": "nozzle", "role": "vent", "direction": "out"}, {"name": "N7", "kind": "nozzle", "role": "temperature_probe", "direction": "bidir"},
                              {"name": "N8", "kind": "nozzle", "role": "temperature_probe", "direction": "bidir"}]
        for s in (s for e in pfd["equipment"] for s in e["sub"] if s["class"] == "TT"):
            s["components"] = [dict(PC)]
        pfd["typicals"] = [TYPICAL]
        pfd["equipment"] += [{"unit": "30010", "name": f"Stage {n}", "typical": "SEP_STAGE", "n": n} for n in (1, 2)]
        self.path("pfd").write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        inst = next(e for e in self.model("pfd")["equipment"] if e.get("n") == 1)
        self.inst, self.tt_i, self.tk_i = inst["id"], inst["tags"]["t_out"], inst["tags"]["vessel"]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def texts(self):
        return {k: self.path(k).read_text(encoding="utf-8") if self.path(k).exists() else "" for k in ("pfd", "piping")}

    def path(self, key):
        return self.root / "03_schematics" / {"pfd": "pfd/pfd_model.json", "piping": "pid/piping_model.json"}[key]

    def model(self, key):
        return json.loads(self.path(key).read_text(encoding="utf-8"))

    def cmd(self, *args, cwd=None):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, (args, r.stdout + r.stderr)

    def ok(self, name, params, **kw):
        r = ops.run(self.root, name, params, actor="engineer", **kw)
        assert r["ok"], (name, params, r)
        return r

    def refused(self, frm, to, code, *words, op="connect"):
        before = self.texts()
        params = {"from": frm, "to": to} if op == "connect" else {"item": frm, "on": to}
        for preview in (True, False):
            r = ops.run(self.root, op, params, actor="ai:test", preview=preview)
            self.assertFalse(r["ok"], (frm, to, r))
            self.assertEqual(code, r["error"]["code"], (frm, to, r["error"]))
            for w in words:
                self.assertIn(w, r["error"]["message"])
        self.assertEqual(before, self.texts())

    def mounted_on(self, tag):
        return next(s.get("mounted_on") for e in self.model("pfd")["equipment"] for s in e.get("sub") or [] if s.get("tag") == tag)

    def test_a_from_the_host_to_the_instrument_is_the_same_mount(self):
        for tag, end in (("30010TT001", "30010TT001:N1"), ("30010TT002", "30010TT002")):
            host = "30010TK001:N7" if tag == "30010TT001" else "30010TK001:N8"
            r = self.ok("connect", {"from": host, "to": end}, preview=True)
            self.assertIn(f"{tag} mounted on {host}", r["changes"][0])
            r = self.ok("connect", {"from": host, "to": end})
            self.assertEqual("mount", r["data"]["action"])
            self.assertEqual(host, self.mounted_on(tag))
        self.assertNotIn('"from"', self.texts()["piping"])

    def test_b_a_process_connection_is_never_the_end_of_a_line(self):
        self.refused("30010TT001:N1", f"{self.inst}:VENT", "not_a_mount", "never the end of a line")
        self.refused(f"{self.inst}:VENT", "30010TT001:N1", "not_a_mount")
        self.refused("30010TT001:N1", "30010TT002:N1", "not_a_mount")
        self.refused("30010TT001", "30010TK001", "not_a_mount", "mount_by_role")

        self.ok("battery_limit_add", {"code": "PLC-01", "name": "PLC", "kind": "control", "direction": "bidir"})
        r = ops.run(self.root, "connect", {"from": "30010TT001", "to": "PLC-01:AI01"}, actor="ai:test", preview=True)
        self.assertNotIn("end of a line", r["error"]["message"])                                  # a signal: not a matter of mounting

    def test_c_already_mounted_elsewhere(self):
        self.ok("connect", {"from": "30010TT001", "to": "30010TK001:N7"})
        self.refused("30010TT001", "30010TK001:N8", "mounted", "30010TK001:N7", "mount_move")
        self.refused("30010TK001:N8", "30010TT001:N1", "mounted", "mount_move")
        self.refused("30010TT001", f"{self.tk_i}:N4", "mounted", "mount_move")
        self.refused("30010TT001", "30010TK001:N8", "mounted", "mount_move", op="mount")
        r = ops.run(self.root, "mount_by_role", {"item": "30010TT001", "host": self.tk_i}, actor="ai:test")
        self.assertEqual("mounted", r["error"]["code"], r)
        self.ok("connect", {"from": "30010TT001", "to": "30010TK001:N7"})              # the same place: nothing to move
        self.ok("mount_move", {"item": "30010TT001", "on": "30010TK001:N8"})
        self.assertEqual("30010TK001:N8", self.mounted_on("30010TT001"))

    def test_d_on_a_tap_already(self):
        self.ok("connect", {"from": "30010TK001:N2", "to": "30010PU001:N1"})
        self.ok("connect", {"from": "30010CAP001", "to": "L0001"})
        self.refused("30010CAP001", "30010TK001:N3", "mounted", "mount_move")

    def test_e_an_object_of_a_typical(self):
        """0.16.28: CODE.role is mounted inside the typical (up to 0.16.27 refused, with Mount… of the dashboard); an object of an instance is
        still refused, with the call to write (tests/test_mount_in_typical.py has the rest)."""
        role, noz = "SEP_STAGE.t_out", "SEP_STAGE.vessel:N4"
        self.refused(f"{role}:N1", "port:VENT", "not_a_mount", role)
        for target in (noz, "SEP_STAGE.vessel:temperature_probe", f"{self.tk_i}:N4", "30010TK001:N7"):
            self.refused(self.tt_i, target, "typical_instance", role)
            self.refused(f"{self.tt_i}:N1", target, "typical_instance", role)
        self.refused(self.tt_i, f"{self.tk_i}:N4", "typical_instance", f"item={role} on={noz}", op="mount")
        r = self.ok("connect", {"from": f"{role}:N1", "to": noz})                     # it was a line of the typical, then a refusal
        self.assertEqual("mount", r["data"]["action"])
        typ = next(t for t in self.model("pfd")["typicals"] if t["code"] == "SEP_STAGE")
        self.assertEqual("vessel:N4", next(s for s in typ["sub"] if s["role"] == "t_out")["mounted_on"])
        self.assertFalse(self.texts()["piping"] and self.model("piping").get("lines"))

    def test_f_an_object_of_the_plant_on_a_nozzle_of_the_typical(self):
        self.refused("30010TT001", "SEP_STAGE.vessel:N4", "not_a_mount", "one instance")
        self.refused("30010TT001:N1", "SEP_STAGE.vessel:N4", "not_a_mount", "one instance")
        r = self.ok("connect", {"from": "30010TT001", "to": f"{self.tk_i}:N4"})                    # what the message says to write
        self.assertEqual("mount", r["data"]["action"])

    def test_g_the_lines_stay_lines(self):
        r = self.ok("connect", {"from": "30010TK001:N2", "to": "30010PU001:N1"})
        self.assertEqual("line", r["data"]["action"])
        r = self.ok("connect", {"from": "SEP_STAGE.vessel:N3", "to": "port:VENT"}, preview=True)
        self.assertIn("typical line", r["changes"][0])

    def test_h_the_page_connections(self):
        p = Project(self.root)
        p.load_all()
        w = Web(p)
        try:
            for frm, to, what in (("30010TT001:N1", f"{self.inst}:VENT", "end of a line"),):
                st, head, _b = w.post("/connections/connect", [("from", frm), ("to", to)])
                self.assertEqual(303, st)
                self.assertIn("error=", head["Location"])
                self.assertIn(what, unquote(head["Location"]))
            w.post("/connections/connect", [("from", "30010TK001:N7"), ("to", "30010TT001:N1")])
            tt = next(s for e in p.model("pfd")["equipment"] for s in e.get("sub") or [] if s.get("tag") == "30010TT001")
            self.assertEqual("30010TK001:N7", tt.get("mounted_on"))
            self.assertFalse(p.path("piping").exists() and p.model("piping").get("lines"))
            w.post("/connections/connect", [("from", "SEP_STAGE.t_out:N1"), ("to", "SEP_STAGE.vessel:N4")])     # 0.16.28: inside the typical
            typ = next(t for t in p.model("pfd")["typicals"] if t["code"] == "SEP_STAGE")
            self.assertEqual("vessel:N4", next(s for s in typ["sub"] if s["role"] == "t_out")["mounted_on"])
        finally:
            w.close()
            p.cleanup()


if __name__ == "__main__":
    unittest.main()
