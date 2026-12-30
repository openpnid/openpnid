"""0.17.3: the texts of the drawings stay in their place — the text of a sheet connector inside its arrow, a long title or project name inside
its box of the title block, the labels of an interlock with many terms off one another; and the BFD and the PFD have the page their
content needs, with the title block in its corner. Built from nothing."""

import html
import json
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_connector_zones as zones                       # noqa: E402
from openpnid.bfd_drawio import PAGES, BFDRenderer         # noqa: E402
from openpnid.interlock_drawio import InterlockRenderer    # noqa: E402
from openpnid.pid import textsize                          # noqa: E402

LONG = "Pre-evaporation of the miscella and recovery of the solvent with a heat pump"


class OnTheSheet(unittest.TestCase):
    cli = classmethod(zones.ConnectorZones.cli.__func__)
    do = classmethod(zones.ConnectorZones.do.__func__)
    path = classmethod(zones.ConnectorZones.path.__func__)
    drawing = zones.ConnectorZones.drawing

    @classmethod
    def setUpClass(cls):
        zones.ConnectorZones.setUpClass.__func__(cls)
        piping = json.loads(cls.path("piping").read_text(encoding="utf-8"))
        for s in piping["sheets"]:
            s["drawing_no"] = f"15P-DRY-very-long-project-code-{s['id']}"
            s["title"] = LONG
        cls.path("piping").write_text(json.dumps(piping), encoding="utf-8")
        cls.cli("load", "03_schematics/pid/piping_model.json", "--prune")
        for f in cls.root.glob("03_schematics/pid/*PID*.drawio"):
            f.unlink()
        cls.cli("pid", "--no-export", "--from-scratch")

    tearDownClass = classmethod(zones.ConnectorZones.tearDownClass.__func__)

    def fits(self, o):
        """The text of a connector, wrapped between its two spacings, inside its box."""
        c = o.find("mxCell")
        g, st = c.find("mxGeometry"), c.get("style")
        size, left, right = (float(re.search(rf"{k}=([0-9.]+)", st)[1]) for k in ("fontSize", "spacingLeft", "spacingRight"))
        w, h = float(g.get("width")), float(g.get("height"))
        n = 0
        for part in o.get("label").split("<br>"):
            got = textsize.wrapped(html.unescape(re.sub("<[^>]+>", "", part)).strip(), size, w - left - right + 1, "<b>" in part)
            self.assertIsNotNone(got, (part, size, w))
            n += len(got)
        self.assertLessEqual(n * size * 1.2, h, o.get("label"))
        self.assertGreaterEqual(left, 0.1 * w)                     # off the notch and the point of the arrow
        return size

    def connectors(self, tree):
        return [o for o in tree.getroot().iter("object") if o.get("p15_type") in ("offpage", "offpage_signal", "terminal")]

    def test_the_text_of_a_connector_is_inside_its_arrow(self):
        tree = ET.parse(self.drawing())
        found = self.connectors(tree)
        self.assertTrue(found)
        for o in found:
            self.assertGreaterEqual(self.fits(o), 5)
        for o in found:                                              # a drawing of before: 72 x 24, it keeps its size
            g = o.find("mxCell/mxGeometry")
            g.set("width", "72")
            g.set("height", "24")
        tree.write(self.drawing(), encoding="utf-8")
        self.cli("pid", "--no-export")
        for o in self.connectors(ET.parse(self.drawing())):
            g = o.find("mxCell/mxGeometry")
            self.assertEqual((72.0, 24.0), (float(g.get("width")), float(g.get("height"))))
            self.fits(o)

    def test_a_long_title_is_not_cut(self):
        d = next(d for d in ET.parse(self.drawing()).getroot().iter("diagram") if d.get("id") == "pid-30010")
        self.assertEqual(LONG.upper(), d.find(".//object[@id='0']").get("title"))
        o = next(o for o in d.iter("UserObject") if o.get("label") == "%title%")
        c = o.find("mxCell")
        size = float(re.search(r"fontSize=([0-9.]+)", c.get("style"))[1])
        g = c.find("mxGeometry")
        lines = textsize.wrapped(LONG.upper(), size, float(g.get("width")), "fontStyle=1" in c.get("style"))
        self.assertIsNotNone(lines)
        self.assertLessEqual(len(lines) * size * 1.15, float(g.get("height")))
        self.assertEqual(len(lines) > 1, "whiteSpace=wrap" in c.get("style"))
        self.assertGreaterEqual(size, 6)


class PageOfTheBfd(unittest.TestCase):
    def size(self, boxes, title=(1214, 1000)):
        r = BFDRenderer.__new__(BFDRenderer)
        mxfile = ET.fromstring("<mxfile><diagram><mxGraphModel pageWidth='1654' pageHeight='1169'><root><mxCell id='0'/><mxCell id='1' parent='0'/>"
                               "</root></mxGraphModel></diagram></mxfile>")
        r.root = mxfile.find(".//root")
        for n, (x, y, w, h) in enumerate(boxes):
            r._vertex(f"u-{n}", "", {}, x, y, w, h)
        r._vertex("title-block", "", {}, *title, 400, 140)
        r._page_size(mxfile)
        m, g = mxfile.find(".//mxGraphModel"), r.root.find("object[@id='title-block']/mxCell/mxGeometry")
        return (int(m.get("pageWidth")), int(m.get("pageHeight"))), (float(g.get("x")), float(g.get("y")))

    def test_the_page_follows_the_content(self):
        a3, a2, a1 = (p[1:] for p in PAGES[:3])
        self.assertEqual((a3, (1214, 1000)), self.size([(100, 100, 200, 100)]))
        self.assertEqual((a2, (1899, 1485)), self.size([(100, 100, 200, 100), (1700, 300, 200, 100)]))       # too wide for an A3
        self.assertEqual((a2, (1899, 1485)), self.size([(1300, 950, 200, 100)]))                                # it would cover the title block
        self.assertEqual((a1, (2871, 2170)), self.size([(2900, 300, 200, 100)]))
        self.assertEqual((a3, (1214, 1000)), self.size([(100, 100, 200, 100)], title=(1899, 1485)))            # smaller again
        self.assertEqual((a2, (300, 1400)), self.size([(100, 100, 200, 100)], title=(300, 1400)))              # moved by hand: it stays


class InterlockLabels(unittest.TestCase):
    def page(self, n, placed=None):
        root = ET.Element("root")
        r = InterlockRenderer.__new__(InterlockRenderer)
        r.prev_e = placed or {}
        r._vertex(root, "t", "", {}, 80, 420, 66, 66)
        for i in range(n):
            r._vertex(root, f"c{i}", "", {}, 80 + i % 12 * 100, 80 + i // 12 * 140, 60, 60)
            r._edge(root, f"e{i}", "NEG", {}, f"c{i}", "t", p15_type="il_term")
            if i:
                r._edge(root, f"o{i}", "OR", {}, f"e{i - 1}", f"e{i}", p15_type="il_or")
        r._place_labels(root)
        return root

    def labels(self, root):
        cells = {o.get("id"): o for o in root}
        mid = {}

        def centre(i):
            if i in mid:
                return mid[i]
            g = cells[i].find("mxCell/mxGeometry")
            return float(g.get("x")) + float(g.get("width")) / 2, float(g.get("y")) + float(g.get("height")) / 2
        out = []
        for i, o in cells.items():
            c = o.find("mxCell")
            if c.get("edge") == "1":
                a, b = centre(c.get("source")), centre(c.get("target"))
                mid[i] = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                f = (float(c.find("mxGeometry").get("x") or 0) + 1) / 2
                w = 6 * len(o.get("label"))
                out.append((a[0] + (b[0] - a[0]) * f - w / 2, a[1] + (b[1] - a[1]) * f - 5, w, 10))
        return out

    def test_no_label_on_another(self):
        from openpnid.pid.router import overlap
        q = self.labels(self.page(18))
        self.assertEqual(35, len(q))
        self.assertEqual([], [(a, b) for i, a in enumerate(q) for b in q[i + 1:] if overlap(a, b)])

    def test_a_label_with_a_place_keeps_it(self):
        old = {"e0": {"src": "c0", "tgt": "t", "anchors": {}, "points": [], "label": {"x": "0.900", "y": "0", "dx": None, "dy": None}}}
        g = self.page(6, old).find("object[@id='e0']/mxCell/mxGeometry")
        self.assertEqual("0.900", g.get("x"))


if __name__ == "__main__":
    unittest.main()
