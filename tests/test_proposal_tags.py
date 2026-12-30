"""0.16.33 (issue #7, I-055): the tag in a proposal of an AI. Up to 0.16.32 the preview of a proposal predicted the tags (the next number
of the class in the unit): three proposals waiting together all said the same tag, and after acceptance the objects got other numbers.
Now a proposal says "tag given on acceptance"; a person's preview, carried out at once, still lists the tags. Built from nothing."""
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
from openpnid.ops import assistant   # noqa: E402
from openpnid.ops import requests as rq   # noqa: E402

LATER = "tag given on acceptance"


class ProposalTags(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-proptags-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        for args, cwd in ((("new", "c", "--code", "15P-DRY", "--name", "Proposal tags"), self.tmp), (("init",), self.root)):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        self.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})         # the PFD model is born
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        pfd["typicals"] = [{"code": "EVAP_STAGE", "name": "Stage", "sub": [{"class": "TK", "role": "vessel", "name": "Vessel {n}"}]}]
        pfd.setdefault("equipment", []).append({"unit": "30010", "name": "Stage 1", "typical": "EVAP_STAGE", "n": 1})
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        r = subprocess.run([sys.executable, "-m", "openpnid", "load", "03_schematics/pfd/pfd_model.json", "--prune"], cwd=self.root, env=env,
                           capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, r.stdout + r.stderr
        assistant.set_proposals(self.root, True, "engineer")              # "the AI proposes, I accept"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ok(self, name, params, actor="engineer", **kw):
        r = ops.run(self.root, name, params, actor=actor, **kw)
        assert r["ok"], (name, params, r)
        return r

    def test_three_proposals_do_not_promise_the_same_tag(self):
        self.assertTrue(assistant.proposals_on(self.root))
        texts = []
        for role in ("drain_1", "drain_2", "drain_3"):
            r = self.ok("item_add", {"typical": "EVAP_STAGE", "role": role, "class": "HV", "name": f"Drain {role[-1]} {{n}}"}, actor="ai:test")
            self.assertTrue(r.get("proposal"), r)
            texts.append(" ".join(r["changes"]))
        for t in texts:
            self.assertIn(LATER, t)
            self.assertNotIn("30010HV00", t)
        r = self.ok("equipment_add", {"typical": "EVAP_STAGE", "unit": "30010", "name": "Stage 2"}, actor="ai:test")
        self.assertIn(LATER, " ".join(r["changes"]))
        reqs = rq.pending(self.root)
        self.assertEqual(4, len(reqs))
        for x in reqs:                                       # the strip shows them as they are: nothing "changed since it was proposed"
            self.assertFalse(assistant.view(self.root, x)["changed"], x)
        res = assistant.accept(self.root, reqs[0]["id"], "engineer")
        self.assertTrue(res.get("ok"), res)
        self.assertIn("30010HV001", " ".join(res.get("changes") or []))     # the real tag, once it is written

    def test_a_person_still_sees_the_tags(self):
        r = self.ok("item_add", {"typical": "EVAP_STAGE", "role": "drain_1", "class": "HV", "name": "Drain {n}"}, preview=True)
        self.assertIn("30010HV001", " ".join(r["changes"]))


if __name__ == "__main__":
    unittest.main()
