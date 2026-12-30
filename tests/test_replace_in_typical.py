"""0.16.50 (issue #22): replace_item on an object of a typical — CODE.role, or the tag of one of its instances. Up to 0.16.49 the tag of
an instance was refused ("replace CODE.role in the typical") and CODE.role too (unknown tag): an AI needed delete, item_add and
inline_add in two rounds of approval. Now the object of the typical takes the new class in its place, every instance gets a new object
with a new tag at the Load, the old tags retired. Built from nothing, so it runs in the public tree too."""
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
from openpnid.db import ProjectDB   # noqa: E402

VALVE = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]
CODE = "EVAP_STAGE"
TYPICAL = {"code": CODE, "name": "Stage", "sub": [
    {"class": "TK", "role": "vessel", "name": "Vessel {n}", "components": [{"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]},
    {"class": "PU", "role": "pump", "name": "Pump {n}", "components": [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}]},
    {"class": "XV", "role": "feed_valve", "name": "Feed valve {n}", "components": VALVE, "attrs": {"fail_position": "FC (fail close)"}}]}


class ReplaceInTypical(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-reptyp-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Replace in a typical", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        self.ok("equipment_add", {"unit": "30010", "name": "Feed"})
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        pfd["typicals"] = [json.loads(json.dumps(TYPICAL))]
        pfd["equipment"] += [{"unit": "30010", "name": f"Stage {n}", "typical": CODE, "n": n} for n in (1, 2)]
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        self.ok("connect", {"from": f"{CODE}.vessel:N2", "to": f"{CODE}.pump:N1"})          # the line of the typical, the valve in it
        piping = self.model("piping")
        next(ln for ln in piping["lines"] if ln.get("typical") == CODE)["inline"] = [f"{CODE}.feed_valve"]
        (self.root / "03_schematics" / "pid" / "piping_model.json").write_text(json.dumps(piping, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pid/piping_model.json")
        self.old = self.tags()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cmd(self, *args, cwd=None):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, (args, r.stdout + r.stderr)
        return r.stdout

    def ok(self, name, params, preview=False):
        r = ops.run(self.root, name, params, actor="engineer", preview=preview)
        assert r["ok"], (name, params, r)
        return r

    def model(self, key):
        path = {"pfd": "03_schematics/pfd/pfd_model.json", "piping": "03_schematics/pid/piping_model.json"}[key]
        return json.loads((self.root / path).read_text(encoding="utf-8"))

    def tags(self):
        return [(e.get("tags") or {}).get("feed_valve") for e in self.model("pfd")["equipment"] if e.get("typical") == CODE]

    def status(self, tag):
        db = ProjectDB(self.root)
        try:
            return db.scalar("SELECT se.status FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE t.tag15p = ?", (tag,))
        finally:
            db.con.close()

    def check_replaced(self, r):
        typ = next(t for t in self.model("pfd")["typicals"] if t["code"] == CODE)
        rec = next(s for s in typ["sub"] if s["role"] == "feed_valve")
        self.assertEqual("HV", rec["class"])
        self.assertNotIn("attrs", rec)
        new = self.tags()
        self.assertEqual(2, len(new))
        for old, now in zip(self.old, new):
            self.assertNotEqual(old, now)
            self.assertIn("HV", now)
            self.assertEqual("active", self.status(now))
            self.assertNotEqual("active", self.status(old))
        line = next(ln for ln in self.model("piping")["lines"] if ln.get("typical") == CODE and f"{CODE}.feed_valve" in [str(x) for x in ln.get("inline") or []])
        self.assertTrue(line)
        self.assertEqual(new, r["data"]["new_tags"])

    def test_by_role_of_the_typical(self):
        pre = self.ok("replace_item", {"tag": f"{CODE}.feed_valve", "class": "HV"}, preview=True)
        self.assertIn("every instance gets a new object", " ".join(pre["changes"]))
        self.assertIn("fail_position", " ".join(pre["changes"]))
        self.check_replaced(self.ok("replace_item", {"tag": f"{CODE}.feed_valve", "class": "HV"}))

    def test_by_the_tag_of_an_instance(self):
        self.check_replaced(self.ok("replace_item", {"tag": self.old[0], "class": "HV"}))

    def test_the_same_class_is_refused(self):
        r = ops.run(self.root, "replace_item", {"tag": f"{CODE}.feed_valve", "class": "XV"}, actor="engineer")
        self.assertFalse(r["ok"])
        self.assertEqual("same_class", r["error"]["code"])


if __name__ == "__main__":
    unittest.main()
