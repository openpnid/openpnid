"""0.16.58 (issue #6, I-054): steps that depend on each other as ONE proposal (propose_group). The case of the pilot in small: a line
moved off a pump nozzle (line_reconnect) and the freed nozzle connected again (connect) — as two proposals the second is refused while
the first waits; as a group the preview runs both on a copy, the acceptance runs both, one Undo takes both back; a step that fails takes
back the ones before; at most 30 steps; an AI's group is always a proposal. Built from nothing, so it runs in the public tree too."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
from openpnid import ops   # noqa: E402

TWO = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]
PUMP = [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "discharge", "direction": "out"}]


class ProposeGroup(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-group-test-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Group", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed"})["data"]["id"]
        self.tank = self.ok("item_add", {"equipment": eq, "class": "TK", "name": "Tank"})["data"]["tag"]
        self.pump = self.ok("item_add", {"equipment": eq, "class": "PU", "name": "Pump"})["data"]["tag"]
        self.filt = self.ok("item_add", {"equipment": eq, "class": "FLT", "name": "Filter"})["data"]["tag"]
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        for s in pfd["equipment"][0]["sub"]:
            s["components"] = json.loads(json.dumps(PUMP if s["class"] == "PU" else TWO))
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        self.ok("connect", {"from": f"{self.tank}:N2", "to": f"{self.pump}:N1"})
        self.line = str(self.lines()[0]["number"])
        self.steps = [{"op": "line_reconnect", "params": {"line": self.line, "end": "to", "to": f"{self.filt}:N1"}},
                      {"op": "connect", "params": {"from": f"{self.filt}:N2", "to": f"{self.pump}:N1"}}]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cmd(self, *args, cwd=None):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, (args, r.stdout + r.stderr)
        return r.stdout

    def ok(self, name, params, actor="engineer", **kw):
        r = ops.run(self.root, name, params, actor=actor, **kw)
        assert r["ok"], (name, params, r)
        return r

    def lines(self):
        return json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))["lines"]

    def piping_bytes(self):
        return (self.root / "03_schematics" / "pid" / "piping_model.json").read_bytes()

    def test_separately_the_second_is_refused(self):
        r = ops.run(self.root, "connect", self.steps[1]["params"], actor="engineer", preview=True)
        self.assertFalse(r["ok"], "the nozzle is still on the old line")

    def test_an_ai_group_is_one_proposal_accepted_in_one_go_and_undone_in_one(self):
        from openpnid.ops import assistant as asst
        from openpnid.ops import requests as rq
        before = self.piping_bytes()
        r = self.ok("propose_group", {"title": "Filter on the suction", "steps": self.steps}, actor="ai:test")
        self.assertTrue(r.get("proposal"), r)
        self.assertEqual(before, self.piping_bytes(), "a proposal changes nothing")
        self.assertTrue(any("step 1 (line_reconnect)" in c for c in r["changes"]), r["changes"])
        self.assertTrue(any("step 2 (connect)" in c for c in r["changes"]), r["changes"])
        self.assertEqual(1, len(rq.pending(self.root)))
        res = asst.accept(self.root, r["request"], "engineer")
        self.assertTrue(res.get("ok") and not res.get("failed"), res)
        lines = self.lines()
        self.assertEqual(2, len(lines))
        ends = {(l["from"], l["to"]) for l in lines}
        self.assertIn((f"{self.filt}:N2", f"{self.pump}:N1"), ends)
        self.assertEqual("done", rq.all_requests(self.root)[-1]["status"])
        sid = res["data"]["session"]
        self.ok("session_undo", {"session": sid})
        self.assertEqual(1, len(self.lines()))
        self.assertEqual(self.lines()[0]["to"], f"{self.pump}:N1")

    def test_a_step_that_fails_takes_back_the_ones_before(self):
        before = self.piping_bytes()
        bad = self.steps + [{"op": "connect", "params": {"from": f"{self.filt}:N2", "to": f"{self.tank}:N9"}}]
        r = ops.run(self.root, "propose_group", {"title": "Wrong", "steps": bad}, actor="engineer", preview=True)
        self.assertFalse(r["ok"])
        self.assertEqual("group_step_failed", r["error"]["code"])
        self.assertIn("step 3 (connect)", r["error"]["message"])
        r = ops.run(self.root, "propose_group", {"title": "Wrong", "steps": bad}, actor="engineer")
        self.assertFalse(r["ok"])
        self.assertEqual(json.loads(before)["lines"], self.lines(), "nothing changed")

    def test_limits(self):
        r = ops.run(self.root, "propose_group", {"title": "Long", "steps": [self.steps[1]] * 31}, actor="engineer", preview=True)
        self.assertEqual("too_many_steps", r["error"]["code"])
        r = ops.run(self.root, "propose_group", {"title": "Draw", "steps": [{"op": "generate", "params": {}}]}, actor="engineer", preview=True)
        self.assertEqual("not_in_a_group", r["error"]["code"])
        r = ops.run(self.root, "propose_group", {"title": "Delete", "steps": [{"op": "delete", "params": {}}]}, actor="engineer", preview=True)
        self.assertEqual("missing_parameter", r["error"]["code"], r)        # 0.17.1: a removal may be a step; its target is still needed
        r = ops.run(self.root, "propose_group", {"title": "", "steps": self.steps}, actor="engineer", preview=True)
        self.assertIn(r["error"]["code"], ("empty_value", "missing_parameter"))


if __name__ == "__main__":
    unittest.main()
