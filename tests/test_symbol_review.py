"""0.13.19: the symbol review sheet goes round, and a position by role decides where a nozzle starts."""
import importlib.util
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from openpnid.pid.pid_drawio import place_nozzles

spec = importlib.util.spec_from_file_location("symbol_review", Path(__file__).resolve().parent.parent / "gen" / "symbol_review.py")
sr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sr)


class Sheet(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "review.drawio"
            self.assertEqual(sr.make(f), 0)
            self.assertEqual(sr.moved(f), {})                       # untouched: nothing to write
            pos, notes = sr.read(f)
            self.assertIn(("EW", ""), pos)
            self.assertEqual(pos[("EW", "")]["heating_in"][0], 0.0)   # left, opposite to the outlet
            self.assertEqual(notes, {})
            tree = ET.parse(f)
            dot = next(o for o in tree.iter("object") if o.get("id") == "sym:PU:suction")
            g = dot.find("mxCell/mxGeometry")
            g.set("x", str(float(g.get("x")) + 23))
            note = next(o for o in tree.iter("object") if o.get("sr_note") == "PU")
            note.set("label", "suction lower")
            tree.write(f, encoding="utf-8")
            ch = sr.moved(f)
            self.assertEqual(list(ch), [("PU", "")])
            self.assertGreater(ch[("PU", "")]["suction"][0], 0.05)
            self.assertEqual(sr.read(f)[1], {"PU": "suction lower"})


    def test_grouped_in_drawio_and_a_dot_deleted(self):
        """draw.io 'group' puts symbol and dots side by side in a group: the place is still read from the corner of the symbol."""
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "review.drawio"
            sr.make(f)
            tree = ET.parse(f)
            root = next(dg for dg in tree.iter("diagram") if dg.find(".//object[@id='sym:PU']") is not None).find(".//root")
            ET.SubElement(ET.SubElement(root, "mxCell", id="grp1", vertex="1", parent="1", style="group"), "mxGeometry", x="25", y="600", width="240", height="240")
            sym = root.find("object[@id='sym:PU']/mxCell")
            sym.set("parent", "grp1")
            sym.find("mxGeometry").set("x", "5"); sym.find("mxGeometry").set("y", "7")
            for role, x, y in (("suction", 0, 122 - 5 + 7), ("discharge", 230, 30)):
                c = root.find(f"object[@id='sym:PU:{role}']/mxCell")
                c.set("parent", "grp1")
                c.find("mxGeometry").set("x", str(x)); c.find("mxGeometry").set("y", str(y))
            for o in root.findall("object"):                       # 0.15.1: the optional dots of the pump go into the group too
                if (o.get("id") or "").startswith("sym:PU:") and o.find("mxCell").get("parent") == "1":
                    o.find("mxCell").set("parent", "grp1")
            ev = next(dg for dg in tree.iter("diagram") if dg.find(".//object[@id='sym:CF']") is not None).find(".//root")
            ev.remove(ev.find("object[@id='sym:CF:drain']"))
            tree.write(f, encoding="utf-8")
            pos, _n = sr.read(f)
            self.assertEqual(pos[("PU", "")]["suction"][0], 0.0)
            self.assertAlmostEqual(pos[("PU", "")]["suction"][1], 0.53, places=2)
            self.assertAlmostEqual(pos[("PU", "")]["discharge"][1], 0.122, places=2)
            self.assertEqual(sr.deleted(f), {("CF", ""): ["drain"]})


class AllLevels(unittest.TestCase):
    """0.15.1: the optional nozzles on the sheet too, free dots (not children of the symbol), the level in the label."""

    def test_optional_free_and_levels(self):
        import json
        import shutil
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "review.drawio"
            sr.make(f)
            tree = ET.parse(f)
            objs = {o.get("id"): o for o in tree.iter("object")}
            self.assertEqual(objs["sym:TK:nitrogen"].get("sr_level"), "O")
            self.assertTrue(objs["sym:TK:nitrogen"].get("label").endswith("[O]"))
            self.assertEqual(objs["sym:TK:drain"].find("mxCell").get("parent"), "1")      # free: dragged without ungrouping
            self.assertNotIn("sym:TK:manway", objs)                                    # 0.15.6: not a connection, no dot
            self.assertNotIn("sym:TV:exhaust", objs)
            self.assertNotIn("sym:TK:level_switch", objs)                              # one high switch nozzle, not two
            self.assertIn("sym:TK:level_switch_high", objs)
            self.assertNotIn("sym:TK:jacket_in", objs)                                 # the plain tank has no jacket
            self.assertIn("sym:TK.jacketed:jacket_in", objs)
            self.assertNotIn("sym:TK.jacketed:coil_in", objs)
            self.assertNotIn("sym:TK.agitated:coil_in", objs)
            self.assertNotIn("sym:TK.agitated:jacket_in", objs)
            self.assertNotIn("sym:TK.separator:agitator", objs)                        # the separator has no agitator nozzle
            self.assertEqual(sr.moved(f), {})
            objs["sym:TK:drain"].set("label", "N5 Drain nozzle [R]")
            objs["sym:TK:nitrogen"].set("label", "Nitrogen [ d ]")
            tree.write(f, encoding="utf-8")
            self.assertEqual(sr.levels(f), {("TK", ""): {"drain": ("D", "R"), "nitrogen": ("O", "D")}})
            cat = Path(d) / "component_catalog.json"
            shutil.copy(sr.CATALOG, cat)
            old, sr.CATALOG = sr.CATALOG, cat
            try:
                self.assertEqual(sr.apply_levels(f), 2)
            finally:
                sr.CATALOG = old
            rules = {r["role"]: r["level"] for r in json.loads(cat.read_text(encoding="utf-8"))["classes"]["TK"]}
            self.assertEqual((rules["drain"], rules["nitrogen"]), ("R", "D"))


class Variants(unittest.TestCase):
    """0.13.20: the component list of a variant of a class, named by the attributes of the object."""

    def setUp(self):
        import json
        from openpnid.db import PKG_DIR
        self.cat = json.loads((PKG_DIR / "component_catalog.json").read_text(encoding="utf-8"))

    def roles(self, cls, attrs, levels="RD"):
        from openpnid.db import catalog_rules, variant_text
        return [r["role"] for r in catalog_rules(self.cat, cls, variant_text(attrs)) if r["level"] in levels]

    def test_lists(self):
        self.assertEqual(self.roles("HV", {}), ["inlet", "outlet"])
        self.assertEqual(self.roles("HV", {"valve_type": ["three-way", None, "design", "wip"]}), ["port_1", "port_2", "port_3"])
        self.assertNotIn("actuator_air", self.roles("XV", {"actuator_type": "Motor"}))
        self.assertIn("actuator_air", self.roles("XV", {"valve_type": "ball"}, "RDO"))        # 0.15.27: optional
        self.assertNotIn("actuator_air", self.roles("XV", {"valve_type": "ball"}))
        sep = self.roles("TK", {"type": {"design": "separator"}})
        self.assertIn("light_out", sep); self.assertIn("heavy_out", sep)
        self.assertNotIn("vent", sep); self.assertNotIn("overflow", sep)
        self.assertIn("ring_liquid", self.roles("PU", {"type": "liquid ring"}, "R"))
        self.assertNotIn("ring_liquid", self.roles("PU", {"type": "gear"}))
        self.assertEqual(self.roles("HE", {}, "R"), ["tube_in", "tube_out", "shell_in", "shell_out"])
        self.assertEqual(self.roles("HE", {"type": "plate"}, "R"), ["hot_in", "hot_out", "cold_in", "cold_out"])
        self.assertIn("viscosity_signal", self.roles("FE", {"type": "coriolis"}))           # FE is an alias of FT
        self.assertNotIn("density_signal", self.roles("FE", {"type": "magnetic"}))
        self.assertNotIn("vent", self.roles("EV", {})); self.assertNotIn("drain", self.roles("EW", {}))
        self.assertEqual(self.roles("HT", {}, "R"), ["power"])
        tw = self.roles("XV", {"valve_type": "three-way globe"}, "RDO")                     # 0.13.21: pneumatic three-way
        self.assertEqual(tw[:4], ["port_1", "port_2", "port_3", "actuator_air"])

    def test_every_role_is_known_and_placed(self):
        import json
        from openpnid.db import PKG_DIR
        sym = json.loads((PKG_DIR / "pid" / "symbols.json").read_text(encoding="utf-8"))["classes"]
        for cls, vs in self.cat["variants"].items():
            for name, rules in vs.items():
                for r in rules:
                    self.assertIn(r["role"], self.cat["roles"], (cls, name))
        for cls, e in sym.items():
            for spec in [e] + list(e.get("variants", {}).values()):
                for role, (fx, fy) in (spec.get("roles") or {}).items():
                    self.assertIn(role, self.cat["roles"], cls)
                    self.assertTrue(0 <= fx <= 1 and 0 <= fy <= 1, (cls, role))
        self.assertEqual(sym["TK"]["variants"]["separator"]["roles"]["light_out"], [0.401, 0.0])       # from the review of 29/11
        self.assertEqual(list(sym["TK"]["variants"])[0], "jacketed agitated")               # before 'jacketed' and 'agitated': the first match wins


class ByRole(unittest.TestCase):
    def test_a_nozzle_never_moved_follows_the_symbol(self):
        from openpnid.pid.pid_drawio import nozzle_xy
        self.assertEqual(nozzle_xy(None, (10, 20), (0, 15)), (10, 20))                    # a new drawing
        self.assertEqual(nozzle_xy((0.4, 15.0, 6, 6), (10, 20), (0, 15)), (10, 20))        # still where the program had put it
        self.assertEqual(nozzle_xy((33.0, 2.0, 6, 6), (10, 20), (0, 15)), (33.0, 2.0))     # dragged by hand: it stays
        self.assertEqual(nozzle_xy((10.0, 20.0, 6, 6), (10, 20), (10, 20)), (10, 20))      # no reviewed position: nothing changes

    def test_role_first(self):
        sym = {"role_service": {"inlet": "IN", "outlet": "OUT"}}
        comps = [{"name": "N1", "role": "inlet", "direction": "in"}, {"name": "N2", "role": "outlet", "direction": "out"},
                 {"name": "N3", "role": "inlet", "direction": "in"}]
        got = place_nozzles(sym, {"roles": {"inlet": [0, 0.7], "outlet": [1, 0.7]}}, comps)
        self.assertEqual([p for _c, p in got][:2], [(0, 0.7), (1, 0.7)])
        self.assertEqual(got[2][1][0], 0)                           # a second inlet: spread on the inlet side
        old = place_nozzles(sym, {"nozzles": [["IN", 0, 0.5], ["OUT", 1, 0.5]]}, comps[:2])
        self.assertEqual([p for _c, p in old], [(0, 0.5), (1, 0.5)])


if __name__ == "__main__":
    unittest.main()
