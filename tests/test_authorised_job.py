"""0.17.3: a person accepts a whole job of an AI — its writes in one working session are carried out, until an hour or until the session is
closed; never what removes something, a safety parameter, a confirmation or the settings; only a person gives it; it is seen, withdrawn at
once, and leaves what was written. Built from nothing."""

import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
sys.path.insert(0, str(REPO / "gen"))
import bench_build as bb   # noqa: E402
from openpnid import ops                                 # noqa: E402
from openpnid.ops import assistant, authorisation as au  # noqa: E402

AI = "ai:test"


class Job(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-job-"))
        self.root = self.tmp / "c"
        self.patch = mock.patch.dict(os.environ, {"PYTHONPATH": str(REPO)})
        self.patch.start()
        bb.new_project(self.root)
        assistant.set_proposals(self.root, True, "engineer")
        self.me("units_add", {"cells": [{"code": "30", "name": "Process"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        self.eq = self.me("equipment_add", {"unit": "30010", "name": "Feed"})["data"]["id"]

    def tearDown(self):
        self.patch.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def me(self, name, params):
        r = ops.run(self.root, name, params, actor="engineer")
        self.assertTrue(r["ok"], r)
        return r

    def ai(self, name, params, actor=AI):
        return ops.run(self.root, name, params, actor=actor)

    def add(self, name="Valve", actor=AI):
        return self.ai("item_add", {"equipment": self.eq, "class": "HV", "name": name}, actor)

    def done(self, r):
        self.assertTrue(r["ok"], r)
        self.assertNotIn("needs_approval", r)
        return r["data"]

    def waits(self, r):
        self.assertTrue(r["ok"], r)
        self.assertTrue(r.get("needs_approval"), r)

    def start(self, **kw):
        rec = au.grant(self.root, "engineer", **kw)
        self.done(self.ai("session_begin", {"note": "the job"}))
        return rec

    def test_the_writes_of_the_session_are_carried_out(self):
        self.waits(self.add())
        au.grant(self.root, "engineer", hours=2, note="build it")
        r = self.add("Valve A")
        self.waits(r)                                                              # no session yet: the answer says to open one
        self.assertIn("session_begin", r["message"])
        self.done(self.ai("session_begin", {"note": "the job"}))
        tag = self.done(self.add("Valve B"))["tag"]
        self.assertEqual("proposed", self.status_of(tag))                          # its values stay proposed
        self.done(self.ai("batch", {"steps": [{"op": "item_add", "params": {"equipment": self.eq, "class": "HV", "name": f"V{n}"}} for n in range(5)]}))
        self.waits(self.add("Of another assistant", "ai:other"))
        job = self.ai("status", {})["data"]["authorised_job"]
        self.assertEqual((AI, 3, "build it"), (job["actor"], job["writes"], job["note"]))
        self.done(self.ai("session_end", {}))
        self.waits(self.add("Too late"))
        rec = au.last(self.root)
        self.assertEqual("session", rec["state"])
        info = au.summary(self.root, rec)
        self.assertEqual({"item_add": 1, "attrs_set": 1, "batch": 1}, info["operations"])
        self.assertTrue(any("Valve B" in x or tag in x for x in info["lines"]), info["lines"])

    def status_of(self, tag):
        self.done(self.ai("attrs_set", {"tag": tag, "attrs": {"size": "50"}}))
        return self.ai("describe", {"tag": tag})["data"]["attributes"]["size"]["status"]

    def test_what_stays_outside(self):
        self.start(hours=1)
        tag = self.done(self.add())["tag"]
        self.waits(self.ai("delete", {"target": tag}))                                # a removal
        self.assertIn(tag, json.dumps(self.ai("equipment", {})["data"]))
        self.waits(self.ai("settings_set", {"values": {"project": {"client": "X"}}}))
        psv = self.done(self.ai("item_add", {"equipment": self.eq, "class": "PSV", "name": "Relief"}))["tag"]
        self.me("attrs_set", {"tag": psv, "attrs": {"set_pressure": "3"}})
        r = self.ai("attrs_set", {"tag": psv, "attrs": {"set_pressure": "30"}})      # a safety parameter
        self.assertTrue(not r["ok"] or r.get("needs_approval") or r["data"].get("needs_approval"), r)
        self.assertEqual("3", str(self.ai("describe", {"tag": psv})["data"]["attributes"]["set_pressure"]["value"]))
        r = self.ai("control_confirm", {"all": True})
        self.assertFalse(r["ok"], r)

    def test_it_ends(self):
        rec = self.start(hours=1)
        self.done(self.add())
        rows = json.loads(au._file(self.root).read_text(encoding="utf-8"))
        rows[-1]["until"] = (datetime.now() - timedelta(seconds=1)).isoformat(timespec="seconds")
        au._write(self.root, rows)
        self.waits(self.add("After the hour"))
        self.assertEqual("expired", au.last(self.root)["state"])
        rec = au.grant(self.root, "engineer", hours=1)
        self.assertIsNotNone(rec["session"])                                       # the session that is open
        self.done(self.add("Again"))
        self.assertEqual("withdrawn", au.close(self.root, "withdrawn", "engineer")["state"])
        self.waits(self.add("Withdrawn"))

    def test_only_a_person_gives_it(self):
        with self.assertRaises(ValueError):
            au.grant(self.root, AI)
        with mock.patch.dict(os.environ, {"OPENPNID_ACTOR": AI}), self.assertRaises(ValueError):
            au.grant(self.root, "engineer")
        for hours in (0, 13, "x"):
            with self.assertRaises(ValueError):
                au.grant(self.root, "engineer", hours=hours)
        self.assertFalse(any("authoris" in o["name"] for o in ops.describe_ops()))
        au.grant(self.root, "engineer", hours=1)
        with self.assertRaises(ValueError):
            au.grant(self.root, "engineer", hours=1)
        import subprocess
        r = subprocess.run([sys.executable, "-m", "openpnid", "authorise", "--hours", "1"], cwd=self.root, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertNotEqual(0, r.returncode)
        self.assertIn("run it on a terminal", r.stdout + r.stderr)

    def test_the_strip(self):
        from openpnid.webui import assistant_strip as st
        self.assertIn("/assistant/authorise", st.fragment(self.root))
        text, ok = st.post(mock.Mock(root=self.root), "engineer", "/assistant/authorise", {"hours": "2", "note": "the skid"})
        self.assertTrue(ok, text)
        self.assertIn("until", text)
        page = st.strip(self.root)
        self.assertIn("data-job-pill", page)
        self.assertIn("/assistant/withdraw", page)
        self.done(self.ai("session_begin", {}))
        self.done(self.add("Seen in the summary"))
        text, ok = st.post(mock.Mock(root=self.root), "engineer", "/assistant/withdraw", {})
        self.assertIn("withdrawn by engineer", text)
        page = st.strip(self.root)
        self.assertNotIn("data-job-pill", page)
        self.assertIn("what was written", page)
        self.assertIn("Seen in the summary", page)


if __name__ == "__main__":
    unittest.main()
