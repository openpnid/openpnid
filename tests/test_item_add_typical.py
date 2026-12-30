"""0.16.24: item_add with typical and role — a new object of a typical, for every instance. The operations could change the objects of a
typical and not add one ("change it in the dashboard"). The rules and the approvals are those of a plain equipment. Built from
nothing, so it runs in the public tree too."""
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


def typical(code):
    return {"code": code, "name": code.title(), "sub": [
        {"class": "TK", "role": "vessel", "name": "Vessel {n}", "components": [
            {"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]},
        {"class": "PU", "role": "pump", "name": "Pump {n}", "components": [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}]},
        {"class": "TT", "role": "t_out", "name": "Temperature {n}"},
        {"class": "XV", "role": "feed_valve", "name": "Feed valve {n}"}]}


class AddToATypical(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-typadd-"))
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Typical demo", cwd=self.tmp)
        self.cmd("init")
        ai_writes_directly(self.root)
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "A"}, {"cell": "30", "code": "020", "name": "B"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Plain"})["data"]["id"]
        self.ok("item_add", {"equipment": eq, "class": "HV", "name": "A valve"})                        # 30010HV001 is taken
        pfd = self.pfd()
        pfd["typicals"] = [typical("THREE"), typical("ONE"), typical("NONE")]
        pfd["equipment"] += [{"unit": u, "name": f"Three {n}", "typical": "THREE", "n": n} for n, u in ((1, "30010"), (2, "30010"), (3, "30020"))]
        pfd["equipment"] += [{"unit": "30020", "name": "One 1", "typical": "ONE", "n": 1}]
        self.file.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    @property
    def file(self):
        return self.root / "03_schematics" / "pfd" / "pfd_model.json"

    def pfd(self):
        return json.loads(self.file.read_text(encoding="utf-8"))

    def cmd(self, *args, cwd=None):
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or self.root, env=env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, (args, r.stdout + r.stderr)

    def ok(self, name, params, actor="engineer", preview=False):
        r = ops.run(self.root, name, params, actor=actor, preview=preview)
        assert r["ok"] and not r.get("needs_approval"), (name, params, r)
        return r

    def add(self, code, cls, role, **more):
        """The preview says the tags the Load then gives; nothing is written by the preview; an AI needs no approval."""
        params = {"typical": code, "class": cls, "role": role, "name": role.replace("_", " ").title() + " {n}", **more}
        before = self.file.read_text(encoding="utf-8")
        said = self.ok("item_add", params, actor=AI, preview=True)["changes"]
        self.assertEqual(before, self.file.read_text(encoding="utf-8"))
        r = self.ok("item_add", params, actor=AI)
        tags = list(r["data"]["tags"].values())
        text = "\n".join(said)
        for t in tags:
            self.assertIn(f"tag {t}", text)
        self.assertEqual(len(tags), text.count(": tag "))
        return tags, r

    def errors(self):
        return [i["message"] for i in self.ok("check", {})["data"]["issues"] if i["severity"] == "error"]

    def rec(self, code, role):
        return next(s for t in self.pfd()["typicals"] if t["code"] == code for s in t["sub"] if s["role"] == role)

    def test_three_instances_in_two_units(self):
        before = self.errors()
        tags, _r = self.add("THREE", "HV", "drain_valve")
        self.assertEqual(["30010HV002", "30010HV003", "30020HV001"], tags)
        for cls, role in (("PSV", "relief"), ("CAP", "drain_cap"), ("TEE", "branch")):
            self.assertEqual(3, len(self.add("THREE", cls, role)[0]))
        self.assertTrue(self.rec("THREE", "relief").get("components"))
        db = ProjectDB(self.root)
        try:
            names = sorted(r["name"] for r in db.rows("SELECT name FROM sub_equipment WHERE role = 'drain_valve' AND status = 'active'"))
        finally:
            db.con.close()
        self.assertEqual(["Drain Valve 1", "Drain Valve 2", "Drain Valve 3"], names)
        self.assertEqual([], [e for e in self.errors() if e not in before])

    def test_one_and_no_instance(self):
        self.assertEqual(["30020HV001"], self.add("ONE", "HV", "drain_valve")[0])
        tags, r = self.add("NONE", "HV", "drain_valve")
        self.assertEqual([], tags)
        self.assertIn("no instance yet", " ".join(r["changes"]))
        self.assertEqual("HV", self.rec("NONE", "drain_valve")["class"])

    def test_values_of_an_ai_are_proposed(self):
        self.add("ONE", "HV", "drain_valve", attrs={"valve_type": "ball"})
        spec = self.rec("ONE", "drain_valve")["attrs"]["valve_type"]
        self.assertIn("proposed", spec if isinstance(spec, list) else spec.values())

    def test_a_motor_and_a_loop_are_born_wired(self):
        self.add("THREE", "MO", "pump_motor", drives="THREE.pump")
        self.assertEqual("pump", self.rec("THREE", "pump_motor")["drives"])
        tags, _r = self.add("THREE", "LOOP", "t_loop", pv="t_out", outputs=[{"tag": "THREE.feed_valve"}])
        self.assertEqual(["30010TIC001", "30010TIC002", "30020TIC001"], tags)
        rec = self.rec("THREE", "t_loop")
        self.assertEqual(("t_out", [{"tag": "feed_valve"}]), (rec["pv"], rec["outputs"]))
        db = ProjectDB(self.root)
        try:
            self.assertEqual(3, db.scalar("SELECT COUNT(*) FROM loop_output"))
            self.assertEqual(3, db.scalar("SELECT COUNT(*) FROM sub_equipment WHERE class_code = 'MO' AND drives_id IS NOT NULL AND status = 'active'"))
        finally:
            db.con.close()

    def test_a_role_that_comes_back_has_its_tags_again(self):
        tags, _r = self.add("THREE", "HV", "drain_valve")
        self.ok("delete", {"target": "THREE.drain_valve"})
        self.assertEqual(tags, self.add("THREE", "HV", "drain_valve")[0])

    def test_refusals(self):
        inst = next(e["id"] for e in self.pfd()["equipment"] if e.get("typical") == "THREE")
        before = self.file.read_text(encoding="utf-8")
        base = {"typical": "THREE", "class": "HV", "role": "drain_valve", "name": "Drain {n}"}
        for change, code, words in (({"role": "Pump"}, "duplicate", "pump"), ({"role": None}, "missing_parameter", "role"),
                                    ({"typical": "NOPE"}, "unknown_typical", "NOPE"), ({"typical": None}, "missing_parameter", "typical"),
                                    ({"equipment": inst}, "missing_parameter", "equipment"), ({"class": "ZZZ"}, "unknown_class", "ZZZ"),
                                    ({"class": "MO", "drives": "agitator"}, "unknown_role", "vessel"), ({"class": "LOOP", "pv": "nobody"}, "unknown_role", "t_out"),
                                    ({"pv": "t_out"}, "refused", "LOOP"), ({"loop": "30010TIC001"}, "refused", "loop="), ({"name": "Pump {n}", "class": "PU"}, "duplicate", "Pump"),
                                    ({"typical": None, "role": None, "equipment": inst}, "typical_instance", "typical=THREE")):
            params = {k: v for k, v in {**base, **change}.items() if v is not None}
            r = ops.run(self.root, "item_add", params, actor=AI)
            self.assertFalse(r["ok"], (params, r))
            self.assertEqual(code, r["error"]["code"], (params, r["error"]))
            self.assertIn(words, r["error"]["message"])
        self.assertEqual(before, self.file.read_text(encoding="utf-8"))

    def test_a_plain_loop_is_born_wired_too(self):
        eq = self.ok("equipment_add", {"unit": "30020", "name": "Other"})["data"]["id"]
        tt = self.ok("item_add", {"equipment": eq, "class": "TT", "name": "T"})["data"]["tag"]
        r = self.ok("item_add", {"equipment": eq, "class": "LOOP", "name": "T loop", "pv": tt})
        self.assertRegex(r["data"]["tag"], r"^30020TIC\d{3}$")


if __name__ == "__main__":
    unittest.main()
