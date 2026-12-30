"""0.17.3: what an assistant did not find in the catalogs while it built a project — the electric power meter and the gas detector (QT,
quantity_type), carbon steel for tanks, the ATEX markings of the instruments and any other as the certificate writes it, the nitrogen
nozzle of evaporators and separators, the hazards of a flow meter, the power output of a drive with the lists that follow it, the
carbon steel pipe classes up to DN400. Built from nothing."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_night_issues_30_12 import Base   # noqa: E402
from openpnid import ops, piping, safety   # noqa: E402
from openpnid.db import ProjectDB   # noqa: E402

PKG = Path(ops.__file__).resolve().parents[1]
AI = "ai:test"


class Catalogs(Base):
    def setUp(self):
        super().setUp()
        self.eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed"})["data"]["id"]

    def item(self, cls, name, **kw):
        return self.ok("item_add", {"equipment": self.eq, "class": cls, "name": name, **kw})["data"]["tag"]

    def set(self, tag, attrs, actor="engineer"):
        return ops.run(self.root, "attrs_set", {"tag": tag, "attrs": attrs}, actor=actor, approved_by="engineer")

    def stored(self, tag, key):
        return self.sql("SELECT value, uom FROM v_attr WHERE owner = ? AND key = ?", (tag, key))

    def test_power_meter_and_gas_detector(self):
        gas = self.item("QT", "Gas in the room")
        r = self.set(gas, {"quantity_type": "gas detector", "measured_gas": "hexane", "detection_principle": "infrared point",
                           "detection_range": {"min": 0, "max": 100, "uom": "% LEL"}, "alarm_level_1": [10, "% LEL"], "alarm_level_2": [20, "% LEL"]})
        self.assertTrue(r["ok"], r)
        self.assertTrue(safety.is_catalog_safety("QT", "alarm_level_2"))
        kwh = self.item("QT", "Energy of the skid")
        self.assertTrue(self.set(kwh, {"quantity_type": "electric power meter", "measured": "active energy", "unit": "kWh", "network": "three-phase 4 wires",
                                       "current_transformer": "100/5 A, cl. 0.5", "accuracy_class": "0.5S"})["ok"])
        self.assertEqual([("gas detector", None)], self.stored(gas, "quantity_type"))
        db = ProjectDB(self.root)
        try:
            self.assertEqual({"sensor_signal": "R", "power": "D"}, {r["role"]: r["level"] for r in db.component_rules("QT", "gas detector")})
            self.assertEqual({"sensor_signal": "O"}, {r["role"]: r["level"] for r in db.component_rules("QT")})          # a counter: as before
            self.assertFalse([i for i in db.check() if "% LEL" in str(i)])                                              # units of the table
        finally:
            db.con.close()

    def test_no_new_required_value_for_what_there_is(self):
        """Existing projects: what these classes ask for stays what it was."""
        cat = json.loads((PKG / "attr_catalog.json").read_text(encoding="utf-8"))["classes"]
        self.assertEqual(["measured", "output_signal", "atex_marking"], [a["key"] for a in cat["QT"]["attrs"] if a["level"] == "R"])
        ft = {a["key"]: a["level"] for a in cat["FT"]["attrs"]}
        for key in ("flammable", "toxic", "abrasive", "caustic_corrosive", "food_contact"):
            self.assertEqual("D", ft[key], key)

    def test_material_and_atex(self):
        tank, level = self.item("TK", "Tank"), self.item("LT", "Level")
        self.assertTrue(self.set(tank, {"shell_material": "carbon steel"})["ok"])
        for text in ("Ex db IIC T6 Gb", "II 1/2 G Ex db ia IIC T6...T1 Ga/Gb"):                 # of the list; as the certificate writes it
            r = self.set(level, {"atex_marking": text}, actor=AI)
            self.assertTrue(r["ok"], r)
            self.assertEqual([(text, None)], self.stored(level, "atex_marking"))
        r = self.set(tank, {"shell_material": "something else"})                                # a closed list stays closed
        self.assertEqual("bad_option", r["error"]["code"])

    def test_nitrogen_nozzle(self):
        symbols = json.loads((PKG / "pid" / "symbols.json").read_text(encoding="utf-8"))["classes"]
        for cls in ("EV", "SEP", "EW"):
            tag = self.item(cls, f"Vessel {cls}")
            r = self.ok("component_add", {"item": tag, "role": "nitrogen"})
            self.assertTrue(self.sql("SELECT 1 FROM v_nozzle WHERE tag15p = ? AND role = 'nitrogen' AND direction = 'in'", (tag,)), r)
            self.assertIn("nitrogen", symbols[cls]["roles"])


class DrivePower(Base):
    def setUp(self):
        super().setUp()
        self.ok("battery_limit_add", {"code": "MCC-01", "name": "MCC", "kind": "electrical", "direction": "bidir"})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Pump"})["data"]["id"]
        add = lambda cls, name, **kw: self.ok("item_add", {"equipment": eq, "class": cls, "name": name, "components": "defaults", **kw})["data"]["tag"]     # noqa: E731
        self.pump = add("PU", "Pump")
        self.motor = add("MO", "Motor", drives=self.pump)
        self.drive = add("VSD", "Drive", drives=self.motor)
        self.ok("attrs_set", {"tag": self.motor, "attrs": {"power_rated": 7.5}})

    def comp(self, tag, role):
        return f"{tag}:" + self.sql("SELECT component FROM v_component_unconnected WHERE tag15p = ? AND role = ?", (tag, role))[0][0]

    def lists(self):
        from openpnid.ods_export import IOListODS, MotorListODS
        db = ProjectDB(self.root)
        try:
            text = lambda sh: [[str(c[0]) for c in row] for row in sh.rows]      # noqa: E731
            motors, drives = MotorListODS(db).build()[:2]
            _io, power, cables = IOListODS(db).build()
            return {"motors": text(motors), "drives": text(drives), "power": text(power), "cables": text(cables), "feeds": db.power_feeds(),
                    "check": [str(i) for i in db.check()]}
        finally:
            db.con.close()

    def row(self, rows, tag):
        return next(r for r in rows if r and r[0] == tag)

    def test_the_motor_is_fed_by_the_drive(self):
        out, inp = self.comp(self.drive, "power_out"), self.comp(self.motor, "power")
        ls = self.lists()                                                    # nothing wired yet: the lists say it all the same
        self.assertEqual({self.motor: out}, ls["feeds"])
        row = self.row(ls["power"], self.motor)
        self.assertIn(out, row)
        self.assertIn("7.5", row)
        self.ok("connect", {"from": "MCC-01:F01", "to": self.comp(self.drive, "power")})
        self.ok("connect", {"from": out, "to": inp})
        ls = self.lists()
        self.assertEqual({self.motor: out, self.drive: "MCC-01:F01"}, ls["feeds"])
        self.assertIn(out, self.row(ls["motors"], self.motor))
        self.assertIn("MCC-01:F01", self.row(ls["drives"], self.drive))
        self.assertNotIn("MCC-01", self.row(ls["power"], self.motor))
        self.assertEqual(1, sum(1 for r in ls["power"] if r and r[0] == self.motor))
        self.assertTrue(any(out in r and inp in r for r in ls["cables"]))                       # a cable to number
        self.assertFalse([i for i in ls["check"] if "too — connect the power output" in i])

    def test_the_motor_on_the_board_too(self):
        self.ok("connect", {"from": "MCC-01:F01", "to": self.comp(self.motor, "power")})
        self.assertTrue([i for i in self.lists()["check"] if f"{self.motor} is fed by its drive {self.drive}" in i])

    def test_a_drive_of_before_has_no_new_finding(self):
        pfd = self.model("pfd")
        vsd = next(s for e in pfd["equipment"] for s in e["sub"] if s["class"] == "VSD")
        vsd["components"] = [c for c in vsd["components"] if c.get("role") != "power_out"]      # a project made before 0.17.3
        self.write("pfd", pfd)
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        self.ok("connect", {"from": "MCC-01:F01", "to": self.comp(self.motor, "power")})
        check = self.lists()["check"]
        self.assertFalse([i for i in check if "is fed by its drive" in i or "power_out" in i], check)


class PipeClasses(unittest.TestCase):
    def test_carbon_steel_to_dn400(self):
        lib = {c["code"]: c for c in piping.library()}
        for code, services in (("B2", {"ACE", "ETH", "VAC", "N2"}), ("B3", {"CWS", "CWR", "HWS", "HWR"})):
            c = lib[code]
            self.assertTrue(services <= set(c["services"]))
            self.assertIn("400", c["dn"])
            self.assertIn("to be verified by an engineer", c["note"])
            for text in ("EN 10220", "DIN 2448", "EN 13480-3"):
                self.assertIn(text, c["note"])
            for dn, d in c["dn"].items():                     # EN 13480-3, 6.1: p = 16 bar at 20 °C; f = 150 MPa (Rm 360 / 2.4), z = 0.85
                need = 1.6 * d["od_mm"] / (2 * 150 * 0.85 + 1.6)
                self.assertGreater(d["wall_mm"] * 0.875 - 1.0 if int(dn) >= 25 else d["wall_mm"] * 0.875, need, (code, dn))
            sizes = [c["dn"][k] for k in sorted(c["dn"], key=int)]
            self.assertEqual(sorted(s["od_mm"] for s in sizes), [s["od_mm"] for s in sizes])
        for dn in ("15", "50", "100", "200"):                  # the same tubes as the steam class
            self.assertEqual(lib["B1"]["dn"][dn], lib["B2"]["dn"][dn])


del Base
if __name__ == "__main__":
    unittest.main()
