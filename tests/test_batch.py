"""The operation batch: the same steps as one by one give the same models; all or nothing, with the step that failed; the result of an
earlier step in a later one; one undo; never round an approval. And one operation alone loads in its own process. Built from nothing."""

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

ME, AI = "engineer", "ai:test"


class Batch(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-batch-test-"))
        self.root = self.tmp / "c"
        with mock.patch.dict(os.environ, {"PYTHONPATH": str(REPO)}):
            bb.new_project(self.root)
        ai_writes_directly(self.root)
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ok(self, name, params, actor=ME, **kw):
        r = ops.run(self.root, name, params, actor=actor, **kw)
        assert r["ok"], (name, r)
        return r

    def batch(self, steps, actor=ME, **kw):
        return ops.run(self.root, "batch", {"steps": steps, "title": "test"}, actor=actor, **kw)

    TANK = [{"id": "eq", "op": "equipment_add", "params": {"unit": "30010", "name": "Feed"}},
            {"id": "tank", "op": "item_add", "params": {"equipment": "$eq.id", "class": "TK", "name": "Tank"}},
            {"id": "ls", "op": "item_add", "params": {"equipment": "$eq.id", "class": "LS", "name": "Level", "attrs": {"switch_function": "high"}}}]

    def everything(self):
        db = sorted((p.name, p.read_bytes()) for p in (self.root / "03_schematics").rglob("*_model.json"))
        return db

    def tags(self):
        return [i["tag"] for e in self.ok("equipment", {})["data"]["equipment"] for i in e["items"]]

    def test_the_same_models_as_one_by_one(self):
        steps = bb.plan(1)
        with mock.patch.dict(os.environ, {"PYTHONPATH": str(REPO)}):
            a, b = self.tmp / "one", self.tmp / "batch"
            bb.build("one", a, steps)
            bb.build("batch", b, steps, size=60)
        one, many = bb.content(a), bb.content(b)
        self.assertEqual(sorted(one), sorted(many))
        for name in one:
            self.assertEqual(one[name], many[name], name)

    def test_the_result_of_an_earlier_step(self):
        r = self.batch(self.TANK + [{"op": "mount_by_role", "params": {"item": "$ls.tag", "host": "$2.tag"}},
                                    {"op": "connect", "params": {"from": "$tank.tag:outlet", "to": "$tank.tag:inlet"}}][:1])
        self.assertTrue(r["ok"], r)
        self.assertEqual((2, "tank", "30010TK001"), (r["data"]["results"][1]["step"], r["data"]["results"][1]["id"], r["data"]["results"][1]["data"]["tag"]))
        self.assertEqual("30010TK001", self.ok("describe", {"tag": "30010LS001"})["data"]["mounted_on"].split(":")[0])
        r = self.batch([{"op": "attrs_set", "params": {"tag": "$x.tag", "attrs": {}}}])
        self.assertEqual("bad_request", r["error"]["code"])
        r = self.batch([{"id": "t", "op": "item_add", "params": {"equipment": 1, "class": "PU", "name": "P"}}, {"op": "attrs_set", "params": {"tag": "$t.number", "attrs": {}}}])
        self.assertIn("answered no 'number' (it has:", r["error"]["message"])

    def test_all_or_nothing(self):
        self.assertTrue(self.batch(self.TANK)["ok"])
        before = self.everything()
        r = self.batch([{"op": "item_add", "params": {"equipment": 1, "class": "TK", "name": "Second"}},
                        {"op": "attrs_set", "params": {"tag": "30010TK001", "attrs": {"design_pressure": 3}}},
                        {"op": "attrs_set", "params": {"tag": "30010TK001", "attrs": {"colour_of_the_cat": 3}}}])
        self.assertEqual("batch_step_failed", r["error"]["code"])
        self.assertEqual((3, "unknown_attribute"), (r["error"]["data"]["step"], r["error"]["data"]["code"]))
        self.assertIn("step 3 (attrs_set)", r["error"]["message"])
        self.assertEqual(before, self.everything())
        self.assertEqual("30010TK002", self.ok("item_add", {"equipment": 1, "class": "TK", "name": "Second"})["data"]["tag"], "the tag was not used up")

    def test_a_load_that_refuses_is_told_by_its_step(self):
        self.batch(self.TANK + [{"op": "item_add", "params": {"equipment": "$eq.id", "class": "PU", "name": "Pump"}}])
        before = self.everything()
        good = {"op": "interlock_set", "params": {"code": "IL-A", "target": "30010PU001", "kind": "interlock", "trips_if": [{"ref": "30010LS001"}]}}
        bad = {"op": "interlock_set", "params": {"code": "IL-B", "target": "30010PU001", "kind": "interlock", "groups": [[{"ref": "IL-NOBODY"}]]}}
        r = self.batch([good, bad, dict(good, params=dict(good["params"], code="IL-C"))])
        self.assertEqual(2, r["error"]["data"]["step"], r)
        self.assertEqual(before, self.everything())

    def test_values_are_loaded_together(self):
        self.batch(self.TANK)
        r = self.batch([{"op": "attrs_set", "params": {"tag": "30010TK001", "attrs": {k: v}}} for k, v in (("design_pressure", 3), ("design_temperature", 90), ("material", None))][:2])
        self.assertEqual(1, r["data"]["loads"], r)
        self.assertEqual("3", self.ok("describe", {"tag": "30010TK001"})["data"]["attributes"]["design_pressure"]["value"])

    def test_a_value_an_other_step_reads_is_loaded_first(self):
        self.batch(self.TANK + [{"op": "states_add", "params": {"states": [{"code": "RUN", "name": "Run"}]}}])
        r = self.batch([{"op": "attrs_set", "params": {"tag": "30010LS001", "attrs": {"switch_function": "low-low"}}},
                        {"op": "alarm_set", "params": {"tag": "30010LS001", "state": "RUN", "used": False}}])
        self.assertTrue(r["ok"], r)
        self.assertEqual("LL", self.ok("control", {"tag": "30010LS001"})["data"]["alarms"][0]["type"])

    def test_one_undo(self):
        before = bb.content(self.root)
        r = self.batch(self.TANK)
        self.assertEqual(["30010LS001", "30010TK001"], sorted(self.tags()))
        self.ok("session_undo", {"session": r["data"]["session"]})
        self.assertEqual([], self.tags())
        self.assertEqual(before["bfd_model.json"], bb.content(self.root)["bfd_model.json"])

    def test_never_round_an_approval(self):
        self.batch(self.TANK)
        before = self.everything()
        attr = {"op": "attrs_set", "params": {"tag": "30010TK001", "attrs": {"design_pressure": 3}}}
        r = self.batch([attr, {"op": "delete", "params": {"target": "30010LS001"}}], actor=AI)
        self.assertEqual(("needs_person", 2), (r["error"]["code"], r["error"]["data"]["step"]))
        psv = self.ok("item_add", {"equipment": 1, "class": "PSV", "name": "Relief"})["data"]["tag"]
        self.ok("attrs_set", {"tag": psv, "attrs": {"set_pressure": 4}, "safety_reason": "sizing"})
        before = self.everything()
        r = self.batch([attr, {"op": "attrs_set", "params": {"tag": psv, "attrs": {"set_pressure": 5}}}], actor=AI)
        self.assertEqual("batch_step_failed", r["error"]["code"], r)
        self.assertEqual("needs_person", r["error"]["data"]["code"])
        self.assertEqual(before, self.everything())
        self.assertEqual([], self.ok("status", {})["data"]["requests_waiting"], "no request was left behind")
        self.assertEqual("not_in_a_batch", self.batch([{"op": "session_begin", "params": {}}])["error"]["code"])
        r = self.batch([attr], actor=AI)
        self.assertEqual("proposed", self.ok("describe", {"tag": "30010TK001"})["data"]["attributes"]["design_pressure"]["status"], r)

    def test_a_proposal_when_the_ai_proposes(self):
        (self.root / "00_management" / "assistant.json").write_text(json.dumps({"propose": True}), encoding="utf-8")
        before = self.everything()
        r = self.batch(self.TANK, actor=AI)
        self.assertTrue(r["ok"] and r.get("proposal"), r)
        self.assertEqual(before, self.everything())
        r = ops.run(self.root, "batch", {"steps": self.TANK}, actor=AI, approved_by=ME)
        self.assertTrue(r["ok"], r)
        self.assertEqual(2, len(self.tags()))

    def test_the_preview_changes_nothing(self):
        before = self.everything()
        r = self.batch(self.TANK, preview=True)
        self.assertIn("step 2 (item_add)", "\n".join(r["changes"]))
        self.assertEqual(before, self.everything())
        self.assertEqual([], self.tags())


class LoadHere(Batch):
    """One operation alone: its Load runs in this process and says and does what the command `openpnid load` does."""

    def test_a_load_that_fails_takes_the_operation_back(self):
        self.batch(self.TANK)
        before = self.everything()
        r = ops.run(self.root, "interlock_set", {"code": "IL-B", "target": "30010PU001", "kind": "interlock", "groups": [[{"ref": "IL-NOBODY"}]]}, actor=ME)
        self.assertFalse(r["ok"])
        self.assertEqual(before, self.everything())
        self.assertEqual(["Loaded PFD:"], [ln[:11] for ln in self.ok("item_set", {"tag": "30010TK001", "name": "Buffer"})["loads"][0]["output"][:1]])


for _name in [n for n in vars(Batch) if n.startswith("test_")]:
    setattr(LoadHere, _name, None)


if __name__ == "__main__":
    unittest.main()
