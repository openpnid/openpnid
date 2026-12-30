"""0.16.21: item_set — the name and the service of an object that is already there. No operation could change them (attrs_set writes the
attributes only), so a wrong word stayed until a person opened the form. The tag never changes; an object of a typical is written in the
typical, for every instance; what names the object by its old name in the same equipment follows. Built from nothing (public tree)."""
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
from openpnid.db import ProjectDB   # noqa: E402

AI = "ai:test"
TYPICAL = {"code": "SEP_STAGE", "name": "Separation stage", "sub": [
    {"class": "TK", "role": "vessel", "name": "Vessel {n}", "service": "separtes the vapour",
     "components": [{"name": "N1", "kind": "nozzle", "role": "temperature_probe", "direction": "bidir"}]},
    {"class": "TT", "role": "t_out", "name": "Temperature {n}", "mounted_on": "vessel:N1",
     "components": [{"name": "N1", "kind": "nozzle", "role": "process_connection", "direction": "bidir"}]}]}


class ItemSet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-itemset-"))
        cls.root = cls.tmp / "c"
        cls.cmd("new", "c", "--code", "15P-DRY", "--name", "Names demo", cwd=cls.tmp)
        cls.cmd("init")
        ai_writes_directly(cls.root)
        cls.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = cls.ok("equipment_add", {"unit": "30010", "name": "Feed group"})["data"]["id"]
        for c, name in (("TK", "Tnak"), ("PU", "Feed pump"), ("PU", "Spare pump"), ("MO", "Motor"), ("TT", "Temperature"), ("LOOP", "Temperature loop")):
            cls.ok("item_add", {"equipment": eq, "class": c, "name": name, **({"service": "checks VL separator is empty"} if c == "TT" else {})})
        pfd = cls.pfd()
        sub = {s["name"]: s for e in pfd["equipment"] for s in e["sub"]}
        sub["Tnak"]["components"] = [{"name": "N7", "kind": "nozzle", "role": "temperature_probe", "direction": "bidir"}]
        sub["Motor"]["drives"] = "Feed pump"                                       # written by name, as the form and the files allow
        sub["Temperature"]["mounted_on"] = "Tnak:N7"
        sub["Temperature loop"].update(pv="Temperature", outputs=[{"tag": "Feed pump"}])
        pfd["typicals"] = [TYPICAL]
        pfd["equipment"] += [{"unit": "30010", "name": f"Stage {n}", "typical": "SEP_STAGE", "n": n} for n in (1, 2, 3)]
        cls.file().write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        cls.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def file(cls):
        return cls.root / "03_schematics" / "pfd" / "pfd_model.json"

    @classmethod
    def pfd(cls):
        return json.loads(cls.file().read_text(encoding="utf-8"))

    @classmethod
    def cmd(cls, *args, cwd=None):
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or cls.root, env=env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, (args, r.stdout + r.stderr)

    @classmethod
    def ok(cls, name, params, actor="engineer", preview=False):
        r = ops.run(cls.root, name, params, actor=actor, preview=preview)
        assert r["ok"], (name, params, r)
        return r

    def rows(self, sql, args=()):
        db = ProjectDB(self.root)
        try:
            return [tuple(r) for r in db.rows(sql, args)]
        finally:
            db.con.close()

    def in_db(self, tag):
        return self.rows("SELECT se.name, se.service FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE t.tag15p = ? AND se.status = 'active'", (tag,))[0]

    def tags(self):
        return self.rows("SELECT tag15p, status FROM v_tag ORDER BY tag15p, status")

    def rec(self, tag):
        return next(s for e in self.pfd()["equipment"] for s in e.get("sub") or [] if s.get("tag") == tag)

    def test_a_service_and_preview(self):
        before, tags = self.file().read_text(encoding="utf-8"), self.tags()
        r = self.ok("item_set", {"tag": "30010TT001", "service": "checks that the VL separator is empty"}, actor=AI, preview=True)
        self.assertIn("checks VL separator is empty", r["changes"][0])
        self.assertEqual(before, self.file().read_text(encoding="utf-8"))
        r = self.ok("item_set", {"tag": "30010TT001", "service": "checks that the VL separator is empty"}, actor=AI)
        self.assertFalse(r.get("needs_approval"), r)
        self.assertEqual(("Temperature", "checks that the VL separator is empty"), self.in_db("30010TT001"))
        r = self.ok("item_set", {"tag": "30010TT001", "service": "checks that the VL separator is empty"})
        self.assertIn("nothing to change", r["changes"][0])
        self.ok("item_set", {"tag": "30010TT001", "service": ""})
        self.assertNotIn("service", self.rec("30010TT001"))
        self.assertEqual(tags, self.tags())

    def test_b_a_new_name_and_what_names_the_object(self):
        tags = self.tags()
        self.ok("item_set", {"tag": "30010TK001", "name": "Tank"}, actor=AI)
        r = self.ok("item_set", {"tag": "30010PU001", "name": "Feed  pump A"}, actor=AI)
        self.assertIn("30010MO001", " ".join(r["changes"]))
        self.assertEqual("Feed pump A", self.in_db("30010PU001")[0])
        self.assertEqual("30010TK001:N7", self.rec("30010TT001")["mounted_on"])
        self.assertEqual("30010PU001", self.rec("30010MO001")["drives"])
        loop = next(s for e in self.pfd()["equipment"] for s in e.get("sub") or [] if s["class"] == "LOOP")
        self.assertEqual("30010PU001", loop["outputs"][0]["tag"])
        self.assertEqual(1, len(self.rows("SELECT 1 FROM sub_equipment WHERE mounted_on_id IS NOT NULL AND role IS NULL AND status = 'active'")))
        self.assertEqual(tags, self.tags())

    def test_c_an_object_of_a_typical(self):
        tags = self.tags()
        one = next(e for e in self.pfd()["equipment"] if e.get("n") == 2)["tags"]["vessel"]
        r = self.ok("item_set", {"tag": "SEP_STAGE.vessel", "service": "separates the vapour"}, actor=AI, preview=True)
        self.assertIn(one, " ".join(r["changes"]))
        self.ok("item_set", {"tag": "SEP_STAGE.vessel", "service": "separates the vapour"}, actor=AI)
        r = self.ok("item_set", {"tag": one, "name": "Separator {n}"}, actor=AI)                 # by the tag of one instance: the same place
        self.assertTrue(any("every instance" in w for w in r["warnings"]), r)
        master = self.pfd()["typicals"][0]["sub"][0]
        self.assertEqual(("Separator {n}", "separates the vapour", "vessel"), (master["name"], master["service"], master["role"]))
        self.assertEqual([(f"Separator {n}", "separates the vapour") for n in (1, 2, 3)],
                         sorted(self.rows("SELECT name, service FROM sub_equipment WHERE role = 'vessel' AND status = 'active'")))
        self.assertEqual(3, len(self.rows("SELECT 1 FROM sub_equipment WHERE role = 't_out' AND mounted_on_id IS NOT NULL AND status = 'active'")))
        r = self.ok("item_set", {"tag": "SEP_STAGE.vessel", "name": "Separator"}, preview=True)
        self.assertTrue(any("{n}" in w for w in r["warnings"]), r)
        self.assertEqual(tags, self.tags())

    def test_d_refusals(self):
        before = self.file().read_text(encoding="utf-8")
        for params, code in (({"tag": "30010PU001"}, "missing_parameter"), ({"tag": "30010PU001", "name": "  "}, "empty_value"),
                             ({"tag": "30010PU001", "name": "Spare pump"}, "duplicate"), ({"tag": "30010PU999", "name": "x"}, "unknown_tag"),
                             ({"tag": "NO_SUCH.vessel", "name": "x {n}"}, "unknown_typical"), ({"tag": "SEP_STAGE.nobody", "name": "x {n}"}, "unknown_role")):
            r = ops.run(self.root, "item_set", params, actor=AI)
            self.assertFalse(r["ok"], (params, r))
            self.assertEqual(code, r["error"]["code"], (params, r["error"]))
        self.assertEqual(before, self.file().read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
