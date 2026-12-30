"""0.16.44 (point 96 of the list): Update all — the Load of every model in the order of the chain, every drawing, every list and the
datasheets, then the Check; a Load that fails stops it, a drawing or a list that fails does not stop the others; one summary at the end.
The same steps for the dashboard button (a background job), `openpnid update-all` and the operation update_all. Built from nothing."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO, Web, ai_writes_directly   # noqa: E402
from openpnid import ops   # noqa: E402
from openpnid import update_all as ua   # noqa: E402

TANK = [{"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]
PUMP = [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "discharge", "direction": "out"}]


class UpdateAll(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-updall-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Update all", cwd=self.tmp)
        self.cmd("init")
        ai_writes_directly(self.root)
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        self.t = {n: self.ok("item_add", {"equipment": eq, "class": c, "name": n})["data"]["tag"] for c, n in (("TK", "Tank"), ("PU", "Pump"))}
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        for s in pfd["equipment"][0]["sub"]:
            s["components"] = json.loads(json.dumps(TANK if s["class"] == "TK" else PUMP))
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        self.ok("connect", {"from": f"{self.t['Tank']}:N2", "to": f"{self.t['Pump']}:N1"})

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cmd(self, *args, cwd=None, codes=(0,)):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode in codes, (args, r.returncode, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def ok(self, name, params, preview=False):
        r = ops.run(self.root, name, params, actor="engineer", preview=preview)
        assert r["ok"], (name, params, r)
        return r

    def outputs(self):
        return sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.suffix in (".drawio", ".ods"))

    def test_the_command_loads_draws_and_lists_everything(self):
        out = self.cmd("update-all", codes=(0, 1))
        self.assertLess(out.index("== Load BFD model"), out.index("== Load PFD model"))
        self.assertLess(out.index("== Load PFD model"), out.index("== Load piping model"))
        self.assertLess(out.index("== Load piping model"), out.index("== P&ID"))
        self.assertLess(out.index("== P&ID"), out.index("== Line list"))
        self.assertIn("== Check", out)
        self.assertIn("Update all:", out)
        got = self.outputs()
        self.assertTrue(any(p.startswith("03_schematics/pid/") and p.endswith(".drawio") for p in got), got)
        self.assertTrue(any(p.startswith("04_lists/line_list/") for p in got), got)
        self.assertTrue(any(p.startswith("04_lists/equipment_list/") for p in got), got)
        self.assertFalse([p for p in got if p.startswith("05_procurement/rfq/")], "the RFQ packages are not part of it")

    def test_a_load_that_fails_stops_it(self):
        (self.root / "03_schematics" / "pid" / "piping_model.json").write_text("{ not json", encoding="utf-8")
        before = self.outputs()
        out = self.cmd("update-all", codes=(1,))
        self.assertIn("Load piping model failed: nothing more is written", out)
        self.assertNotIn("== P&ID", out)
        self.assertEqual(before, self.outputs())

    def test_the_operation(self):
        r = self.ok("update_all", {}, preview=True)
        self.assertEqual("Load BFD model", r["changes"][0])
        self.assertIn("Line list + ODS", r["changes"])
        self.assertEqual("Check", r["changes"][-1])
        r = ops.run(self.root, "update_all", {}, actor="ai:test")
        self.assertTrue(r["ok"], r)
        self.assertTrue(r["data"]["summary"][0].startswith("Update all:"))
        self.assertEqual("Load BFD model", r["data"]["steps"][0]["step"])

    def test_the_steps_skip_a_model_without_its_file(self):
        from openpnid.db import ProjectDB
        db = ProjectDB(self.root)
        try:
            labels = [lb for lb, _c in ua.steps(db)]
        finally:
            db.con.close()
        self.assertNotIn("Load balance", labels)                     # no balance model in this project
        self.assertNotIn("RFQ packages", labels)

    def test_the_button_of_the_dashboard(self):
        cfg = json.loads((self.root / "project.json").read_text(encoding="utf-8"))
        cfg["virgil"] = {"open": False}                               # the guide of the first visit would come first
        (self.root / "project.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
        web = Web(SimpleNamespace(root=self.root))
        try:
            body = web.get("/")[2]
            self.assertIn("/run/update_all", body)
            self.assertIn(">Update all<", body)
            st, _h, _b = web.post("/run/update_all", {})
            self.assertEqual(303, st)
            state = web.wait_job(timeout=300)                         # GET /job: the project as the dashboard sees it
            self.assertFalse(state.get("none"), state)
            self.assertEqual("Update all", state["label"])
            text = state["output"]
            self.assertIn("== Load piping model", text)
            self.assertIn("Update all:", text)
        finally:
            web.close()


if __name__ == "__main__":
    unittest.main()
