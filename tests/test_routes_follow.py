"""0.17.3: on a sheet laid out by the program a symbol moved in draw.io takes its lines with it — the corners the program gave them are looked
for again at the next Generate; a route drawn by a person, or a sheet drawn before, is left as it is. Built from nothing."""

import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_night_issues_30_12 import DrawnPlant   # noqa: E402
from openpnid.ops.sheet_image import geometry, overlaps   # noqa: E402
from openpnid.pid import placed   # noqa: E402
from openpnid.pid.pid_drawio import diagram_root   # noqa: E402


class Follow(DrawnPlant):
    def page(self):
        tree = ET.parse(self.drawing)
        d = next(d for d in tree.getroot().iter("diagram") if d.get("id") == "pid-30010")
        return tree, diagram_root(d)

    def edit(self, change):
        tree, root = self.page()
        change(root)
        tree.write(self.drawing, encoding="utf-8", xml_declaration=True)

    def move(self, dx, dy, *tags):
        def change(root):
            for o in root.iter("object"):
                if any(re.fullmatch(rf"((tg|nm):)?o:{t}", o.get("id") or "") for t in tags):
                    g = o.find("mxCell/mxGeometry")
                    g.set("x", str(float(g.get("x")) + dx))
                    g.set("y", str(float(g.get("y")) + dy))
        self.edit(change)

    def generate(self):
        return self.ok("generate", {"what": "pid"})

    def sig(self, eid):
        return placed.route_sig(next(c for c in self.page()[1].iter("mxCell") if c.get("id") == eid))

    def set_route(self, eid, pts):
        def change(root):
            g = next(c for c in root.iter("mxCell") if c.get("id") == eid).find("mxGeometry")
            for a in g.findall("Array"):
                g.remove(a)
            arr = ET.SubElement(g, "Array", **{"as": "points"})
            for x, y in pts:
                ET.SubElement(arr, "mxPoint", x=str(x), y=str(y))
        self.edit(change)

    def lines_through(self):
        return [o for o in overlaps(geometry(self.page()[1])) if o["kind"] == "line through a box"]

    def test_the_corners_follow_a_moved_symbol(self):
        self.assertIsNotNone(placed.ends_of(self.page()[1]))
        self.move(320, 260, self.pump)
        self.generate()
        now = placed.ends_now(self.page()[1])["l:0001:0"]
        corners = [tuple(float(v) for v in p.split(",")) for p in self.sig("l:0001:0").split(";") if p]
        self.assertEqual([], self.lines_through())
        for x, y in corners:                                                    # between its ends, not where the pump was
            self.assertTrue(min(now[0], now[2]) - 120 <= x <= max(now[0], now[2]) + 120 and min(now[1], now[3]) - 120 <= y <= max(now[1], now[3]) + 120,
                            (corners, now))
        was = self.drawing.read_bytes()
        self.generate()
        self.assertEqual(was, self.drawing.read_bytes())                        # and then nothing moves

    def test_a_persons_route_stays(self):
        self.set_route("l:0001:0", [(500, 900), (900, 900)])
        self.move(60, 40, self.pump)
        self.generate()
        self.assertEqual("500,900;900,900", self.sig("l:0001:0"))

    def test_a_sheet_of_before_is_left_as_it_is(self):
        self.set_route("l:0001:0", [(500, 900), (900, 900)])

        def before(root):
            cell0 = root.find("./object[@id='0']")
            cell0.attrib.pop("p15_ends", None)
        self.edit(before)
        self.move(60, 40, self.pump)
        self.generate()
        self.assertEqual("500,900;900,900", self.sig("l:0001:0"))
        self.assertIsNone(placed.ends_of(self.page()[1]))


del DrawnPlant
if __name__ == "__main__":
    unittest.main()
