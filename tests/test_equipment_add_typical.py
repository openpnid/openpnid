"""0.16.25: equipment_add with typical — a new instance of a typical by the operations (the second train, the second vessel): its objects,
its lines and its control rows are there at the end of the call, as when it is made in the dashboard. Built from nothing, so it runs
in the public tree too."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_item_add_typical as base   # noqa: E402  (the project with three typicals)
from openpnid import ops   # noqa: E402
from openpnid.db import ProjectDB   # noqa: E402

AI = base.AI


class InstanceAdd(unittest.TestCase):
    setUp, tearDown, file = base.AddToATypical.setUp, base.AddToATypical.tearDown, base.AddToATypical.file
    cmd, ok, pfd, errors = base.AddToATypical.cmd, base.AddToATypical.ok, base.AddToATypical.pfd, base.AddToATypical.errors

    def add(self, **params):
        """The preview says the tags the Load then gives, and writes nothing; an AI needs no approval."""
        before = self.file.read_text(encoding="utf-8")
        said = self.ok("equipment_add", params, actor=AI, preview=True)["changes"]
        self.assertEqual(before, self.file.read_text(encoding="utf-8"))
        r = self.ok("equipment_add", params, actor=AI)
        self.assertEqual(said, r["changes"])
        return r

    def q(self, sql, *args):
        db = ProjectDB(self.root)
        try:
            return db.rows(sql, args)
        finally:
            db.con.close()

    def test_the_next_instance_with_its_objects(self):
        d = self.add(unit="30010", name="Three 4", typical="THREE")["data"]
        self.assertEqual((4, "30010TK003", "30010PU003"), (d["n"], d["tags"]["vessel"], d["tags"]["pump"]))
        eqs = self.pfd()["equipment"]
        self.assertEqual(["Three 1", "Three 2", "Three 3", "Three 4"], [e["name"] for e in eqs if e.get("typical") == "THREE"])
        self.assertEqual("One 1", eqs[[e["name"] for e in eqs].index("Three 4") + 1]["name"])
        self.assertEqual("Pump 4", self.q("SELECT name FROM sub_equipment WHERE equipment_id = ? AND role = 'pump'", d["id"])[0]["name"])

    def test_the_first_instance_and_a_number_by_hand(self):
        self.assertEqual(1, self.add(unit="30020", name="None 1", typical="NONE")["data"]["n"])
        self.assertEqual(7, self.add(unit="30020", name="None 7", typical="NONE", n=7)["data"]["n"])
        self.assertEqual(8, self.add(unit="30020", name="None 8", typical="NONE")["data"]["n"])

    def test_its_lines_and_its_control_rows_are_there(self):
        self.ok("item_add", {"typical": "THREE", "class": "LOOP", "role": "t_loop", "name": "Loop {n}", "pv": "t_out", "outputs": [{"tag": "feed_valve"}]})
        self.ok("connect", {"from": "THREE.vessel:N2", "to": "THREE.pump:N1"})
        self.ok("alarm_set", {"tag": "THREE.t_out", "state": "*", "type": "HH", "value": 80, "uom": "°C"})
        n_alarm = len(self.q("SELECT 1 FROM alarm"))
        d = self.add(unit="30020", name="Three 4", typical="THREE")["data"]
        self.assertRegex(d["tags"]["t_loop"], r"^30020TIC\d{3}$")
        ends = self.q("SELECT 1 FROM line WHERE typical_code = 'THREE' AND status = 'active'")
        self.assertEqual(4, len(ends))
        self.assertEqual(n_alarm + n_alarm // 3, len(self.q("SELECT 1 FROM alarm")))
        self.assertGreater(n_alarm, 0)
        self.assertEqual([], [e for e in self.errors() if "not in the database" in e])

    def test_a_rule_still_to_apply_is_said(self):
        self.ok("port_set", {"typical": "ONE", "code": "FEED", "direction": "in"})
        pfd = self.pfd()
        eq = next(e for e in pfd["equipment"] if e["name"] == "Plain")["id"]
        tag = self.ok("item_add", {"equipment": eq, "class": "TK", "name": "Feed tank"})["data"]["tag"]
        self.ok("port_rule_set", {"typical": "ONE", "port": "FEED", "mode": "nozzle_each", "host": tag, "role": "outlet"})
        r = self.add(unit="30020", name="One 2", typical="ONE")
        self.assertIn("port_rules_sync", " ".join(r["warnings"]))
        self.ok("port_rules_sync", {})

    def test_refusals(self):
        before = self.file.read_text(encoding="utf-8")
        for params, code, words in (({"typical": "NOPE"}, "unknown_typical", "NOPE"), ({"typical": "THREE", "n": 2}, "duplicate", "next free one is 4"),
                                    ({"typical": "THREE", "n": 0}, "invalid", "1, 2, 3"), ({"n": 2}, "missing_parameter", "typical"),
                                    ({"typical": "THREE", "name": "Three 1"}, "duplicate", "Three 1")):
            r = ops.run(self.root, "equipment_add", {"unit": "30010", "name": "New", **params}, actor=AI)
            self.assertFalse(r["ok"], (params, r))
            self.assertEqual(code, r["error"]["code"], (params, r["error"]))
            self.assertIn(words, r["error"]["message"])
        self.assertEqual(before, self.file.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
