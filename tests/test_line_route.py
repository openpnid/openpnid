"""0.17.3: line_route gives a line its corners or looks for a way round what is in the way; sheet_place also moves a nozzle on its symbol
and the texts of a symbol; sheet_image says where everything is. Built from nothing."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_night_issues_30_12 import DrawnPlant   # noqa: E402
from openpnid import ops                          # noqa: E402

SHEET = {"sheet": "pid-30010", "closed_in_drawio": True}


class Route(DrawnPlant):
    def run_ai(self, name, **kw):
        return ops.run(self.root, name, {**SHEET, **kw}, actor="ai:test", approved_by="engineer")

    def good(self, name, **kw):
        r = self.run_ai(name, **kw)
        self.assertTrue(r["ok"], r)
        return r

    def image(self):
        return self.ok("sheet_image", {"sheet": "pid-30010"})["data"]

    def routes(self):
        return {r["id"]: r for r in self.ok("sheet_geometry", {"sheet": "pid-30010"})["data"]["routes"]}

    def in_the_way(self):
        """The pump far on the right of the tank, the filter on the line between them."""
        self.good("sheet_place", items=[{"tag": self.tank, "x": 300, "y": 300}, {"tag": self.pump, "x": 1000, "y": 340}])
        r = self.good("line_route", routes=[{"line": self.l1, "again": True}])
        pts = self.routes()[next(iter(r["data"]["routes"]))]["points"]
        y = max(zip(pts, pts[1:]), key=lambda s: abs(s[0][0] - s[1][0]))[0][1]                # its longest level stretch
        self.good("sheet_place", items=[{"tag": self.filt, "x": 650, "y": y - 25}])

    def through(self):
        return [o for o in self.image()["overlaps"] if o["kind"] == "line through a box" and o["ids"][0].startswith("l:")]

    def test_the_image_says_where_everything_is(self):
        o = next(o for o in self.image()["objects"] if o["ref"] == self.pump)
        self.assertEqual({"id", "ref", "class", "x", "y", "w", "h", "nozzles"}, set(o))
        x, y = o["nozzles"]["N1"]
        self.assertTrue(o["x"] - 1 <= x <= o["x"] + o["w"] + 1 and o["y"] - 1 <= y <= o["y"] + o["h"] + 1)

    def test_again_goes_round_what_is_in_the_way(self):
        self.in_the_way()
        self.assertTrue(self.through())
        r = self.good("line_route", routes=[{"line": self.l1, "again": True}])
        self.assertEqual([], self.through())
        self.assertGreater(r["data"]["overlaps_before"], r["data"]["overlaps_after"])
        self.assertEqual([], r["data"]["failed"])
        eid = next(iter(r["data"]["routes"]))
        self.assertEqual("ai", self.routes()[eid]["placed"])
        way = self.routes()[eid]["points"]
        self.ok("generate", {"what": "pid"})
        self.ok("generate", {"what": "pid"})
        self.assertEqual(way, self.routes()[eid]["points"])                # Generate keeps it

    def test_a_preview_writes_nothing_and_a_persons_route_stays(self):
        self.in_the_way()
        was = self.drawing.read_bytes()
        r = ops.run(self.root, "line_route", {**SHEET, "routes": [{"line": self.l1, "again": True}]}, actor="ai:test", preview=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual(was, self.drawing.read_bytes())
        eid = next(iter(r["data"]["routes"]))
        r = ops.run(self.root, "line_route", {**SHEET, "routes": [{"id": eid, "points": [[500, 900], [900, 900]]}]}, actor="engineer")
        self.assertTrue(r["ok"], r)
        r = self.good("line_route", all=True)
        self.assertIn(eid, r["data"]["placed_by_person"])
        self.assertEqual([[500, 900], [900, 900]], self.routes()[eid]["points"])
        self.good("line_route", all=True, also_placed=True)
        self.assertNotEqual([[500, 900], [900, 900]], self.routes()[eid]["points"])

    def test_the_errors(self):
        self.assertEqual("missing_parameter", self.run_ai("line_route")["error"]["code"])
        self.assertEqual("missing_parameter", self.run_ai("line_route", routes=[{"line": self.l1}])["error"]["code"])
        self.assertEqual("not_found", self.run_ai("line_route", routes=[{"line": "L9999", "again": True}])["error"]["code"])
        r = ops.run(self.root, "line_route", {"sheet": "pid-30010", "all": True}, actor="ai:test", approved_by="engineer")
        self.assertIn("draw.io", r["error"]["message"])

    def nozzle(self, tag, name):
        return next(o for o in self.image()["objects"] if o["ref"] == tag)["nozzles"][name]

    def test_a_nozzle_and_a_text(self):
        nid = f"{self.pump}:N1"
        self.good("sheet_place", items=[{"nozzle": nid, "side": "right", "at": 0.25}])
        o = next(o for o in self.image()["objects"] if o["ref"] == self.pump)
        want = [o["x"] + o["w"], o["y"] + 0.25 * o["h"]]
        for a, b in zip(want, o["nozzles"]["N1"]):
            self.assertAlmostEqual(a, b, delta=0.2)
        self.ok("generate", {"what": "pid"})
        for a, b in zip(want, self.nozzle(self.pump, "N1")):
            self.assertAlmostEqual(a, b, delta=0.2)
        self.assertEqual("bad_place", self.run_ai("sheet_place", items=[{"nozzle": nid, "x": 5, "y": 5}])["error"]["code"])
        self.assertEqual("not_found", self.run_ai("sheet_place", items=[{"nozzle": f"{self.pump}:N99", "side": "left"}])["error"]["code"])
        self.assertEqual([], self.good("sheet_place", items=[{"nozzle": nid, "side": "left"}])["data"]["placed_by_person"])       # its own
        r = ops.run(self.root, "sheet_place", {**SHEET, "items": [{"nozzle": nid, "side": "top"}]}, actor="engineer")
        self.assertTrue(r["ok"], r)
        self.assertEqual([f"o:{nid}"], self.good("sheet_place", items=[{"nozzle": nid, "side": "left"}])["data"]["placed_by_person"])
        r = self.good("sheet_place", items=[{"tag": self.pump, "text": "tag", "x": 700, "y": 650}])
        self.assertEqual([f"tg:o:{self.pump}"], r["data"]["parts"])
        self.assertEqual("bad_option", self.run_ai("sheet_place", items=[{"tag": self.pump, "text": "colour", "x": 1, "y": 1}])["error"]["code"])

    def test_mirrored_with_its_nozzles(self):
        self.good("sheet_place", items=[{"nozzle": f"{self.pump}:N1", "side": "left", "at": 0.3}, {"tag": self.pump, "right_of": self.tank, "mirror": True}])
        o = next(o for o in self.image()["objects"] if o["ref"] == self.pump)
        self.assertAlmostEqual(o["x"] + o["w"], o["nozzles"]["N1"][0], delta=0.2)
        self.ok("generate", {"what": "pid"})
        o = next(o for o in self.image()["objects"] if o["ref"] == self.pump)
        self.assertAlmostEqual(o["x"] + o["w"], o["nozzles"]["N1"][0], delta=0.2)


del DrawnPlant                                                               # its own tests run in their file

if __name__ == "__main__":
    unittest.main()
