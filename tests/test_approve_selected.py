"""0.16.36 (points 90 and 90bis of the list): the proposals of an AI — the oldest on top (so they are accepted one after the
other in the right order), and a box for each with Select all, Approve selected and Discard selected ("if there are 100 you go mad").
Approve selected carries them out in the order of the list, one at a time, each checked as its own Accept: one that fails stays with its
reason and the others go on. Built from nothing (public tree)."""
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
from support import REPO, Project, Web   # noqa: E402
from openpnid import ops   # noqa: E402
from openpnid.ops import assistant   # noqa: E402
from openpnid.ops import requests as rq   # noqa: E402
from openpnid.webui import assistant_strip   # noqa: E402


class ApproveSelected(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-approvesel-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        for args, cwd in ((("new", "c", "--code", "15P-DRY", "--name", "Approve selected"), self.tmp), (("init",), self.root)):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        self.eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        pfd["typicals"] = [{"code": "EVAP_STAGE", "name": "Stage", "sub": [{"class": "TK", "role": "vessel", "name": "Vessel {n}"}]}]
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        r = subprocess.run([sys.executable, "-m", "openpnid", "load", "03_schematics/pfd/pfd_model.json"], cwd=self.root, env=env,
                           capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, r.stdout + r.stderr
        assistant.set_proposals(self.root, True, "engineer")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ok(self, name, params, actor="engineer"):
        r = ops.run(self.root, name, params, actor=actor)
        assert r["ok"], (name, params, r)
        return r

    def propose(self, role, name=""):
        r = self.ok("item_add", {"typical": "EVAP_STAGE", "role": role, "class": "HV", "name": name or f"Valve {role} {{n}}"}, actor="ai:test")
        self.assertTrue(r.get("proposal"), r)
        return r["request"]

    def roles(self):
        pfd = json.loads((self.root / "03_schematics" / "pfd" / "pfd_model.json").read_text(encoding="utf-8"))
        return [s["role"] for s in pfd["typicals"][0]["sub"]]

    def status(self, n):
        return next(r["status"] for r in rq.all_requests(self.root) if int(r["id"]) == n)

    def test_the_oldest_on_top_with_the_boxes(self):
        ids = [self.propose(r) for r in ("drain_a", "drain_b", "drain_c")]
        html = assistant_strip.fragment(self.root)
        order = [int(x) for x in re.findall(r"class='as-card' data-request='(\d+)'", html)]
        self.assertEqual(ids, order)                                            # the oldest first, the next to accept on top
        for n in ids:
            self.assertIn(f"name='sel' value='{n}' form='as-batch'", html)
        for words in ("Select all", "Approve selected", "Discard selected"):
            self.assertIn(words, html)

    def test_no_bar_for_one_proposal(self):
        self.propose("drain_a")
        self.assertNotIn("Approve selected", assistant_strip.fragment(self.root))

    def test_approve_selected_in_order_one_failure_does_not_stop_the_others(self):
        a = self.propose("drain_a")
        b = self.propose("drain_a", "Another valve {n}")                         # the same role again: it fails once the first is in
        c = self.propose("drain_b")
        d = self.propose("drain_c")                                             # not ticked: it stays waiting
        text, good = assistant_strip.batch(self.root, "engineer", "approve", [str(c), str(a), str(b)])
        self.assertFalse(good)
        self.assertIn(f"Approved 2 of 3: {a}, {c}.", text)
        self.assertIn("Not carried out (1)", text)
        self.assertIn(f"{b}: ", text)
        self.assertEqual(["vessel", "drain_a", "drain_b"], self.roles())         # in the order of the list
        self.assertEqual("failed", self.status(b))
        self.assertEqual("pending", self.status(d))

    def test_discard_selected_changes_nothing(self):
        ids = [self.propose(r) for r in ("drain_a", "drain_b")]
        before = self.roles()
        text, good = assistant_strip.batch(self.root, "engineer", "discard", [str(n) for n in ids])
        self.assertTrue(good)
        self.assertIn("2 rejected or dismissed", text)
        self.assertEqual(before, self.roles())
        self.assertEqual({"rejected"}, {self.status(n) for n in ids})

    def test_nothing_selected(self):
        self.propose("drain_a")
        text, good = assistant_strip.batch(self.root, "engineer", "approve", [])
        self.assertFalse(good)
        self.assertIn("Nothing was selected", text)

    def test_the_forms_of_the_dashboard(self):
        ids = [self.propose(r) for r in ("drain_a", "drain_b", "drain_c")]
        p = Project(self.root, with_db=True)
        p.root = self.root                                                       # the project itself, with its proposals
        w = Web(p)
        try:
            status, _h, body = w.get("/requests")
            pos = [body.find(f"Request {n} ") for n in ids]
            self.assertEqual(sorted(pos), pos)                                   # waiting, the oldest on top
            self.assertIn("rq-batch", body)
            w.post("/requests/batch", [("do", "approve"), ("sel", str(ids[0])), ("sel", str(ids[2]))])
            self.assertEqual(["vessel", "drain_a", "drain_c"], self.roles())
            w.post("/assistant/batch", [("do", "discard"), ("sel", str(ids[1]))])
            self.assertEqual("rejected", self.status(ids[1]))
        finally:
            w.close()
            p.cleanup()


if __name__ == "__main__":
    unittest.main()
