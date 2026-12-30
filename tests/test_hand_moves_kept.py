"""0.17.3: Generate keeps what was moved by hand. A nozzle put on purpose on an older place of the program, or on the mirror image of
one, stays there (the drawing says it was moved); a line and a signal end on the edge of their connector, on the side they come from,
also at the second Generate, and an end put by hand on another point stays; the two sizes of a reducer follow it when it is moved
alone, by a script or together with its text. Built from nothing."""

import json
import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_connector_zones as zones   # noqa: E402
import test_reducer_small as red       # noqa: E402
from openpnid.pid.pid_drawio import PROGRAM_ENDS, line_end, nozzle_moved   # noqa: E402


def geo(e):
    return e.find("mxCell/mxGeometry") if e.tag == "object" else e.find("mxGeometry")


def at(e):
    return tuple(float(geo(e).get(k)) for k in ("x", "y"))


def put(e, x, y):
    geo(e).set("x", f"{x:.1f}")
    geo(e).set("y", f"{y:.1f}")


class OnTheSheets(unittest.TestCase):
    cli = classmethod(zones.ConnectorZones.cli.__func__)
    do = classmethod(zones.ConnectorZones.do.__func__)
    path = classmethod(zones.ConnectorZones.path.__func__)
    drawing = zones.ConnectorZones.drawing
    setUpClass = classmethod(zones.ConnectorZones.setUpClass.__func__)
    tearDownClass = classmethod(zones.ConnectorZones.tearDownClass.__func__)

    def setUp(self):
        for f in self.root.glob("03_schematics/pid/*PID*.drawio"):
            f.unlink()
        self.cli("pid", "--no-export", "--from-scratch")
        self.tree = ET.parse(self.drawing())

    def again(self):
        self.tree.write(self.drawing(), encoding="utf-8")
        self.cli("pid", "--no-export")
        self.tree = ET.parse(self.drawing())

    def by_id(self, cid):
        return next(e for e in self.tree.getroot().iter() if e.get("id") == cid)

    def cell(self, cid):
        e = self.by_id(cid)
        return e if e.tag == "mxCell" else e.find("mxCell")

    def test_nozzles_moved_to_the_mirror_image_stay(self):
        ids = [f"o:{self.pump}:{n}" for n in ("N1", "N2")]
        old = {i: at(self.by_id(i)) for i in ids}
        self.assertNotAlmostEqual(old[ids[0]][0], old[ids[1]][0], delta=5)
        for i, j in (ids, ids[::-1]):                            # the suction and the discharge change side, on purpose
            put(self.by_id(i), *old[j])
        for _n in range(2):
            self.again()
            for i, j in (ids, ids[::-1]):
                self.assertEqual(at(self.by_id(i)), old[j])
                self.assertEqual("1", self.by_id(i).get("p15_moved"))

    def test_a_nozzle_never_moved_has_no_mark_and_follows(self):
        nid = f"o:{self.pump}:N1"
        here = at(self.by_id(nid))
        self.assertIsNone(self.by_id(nid).get("p15_moved"))
        put(self.by_id(nid), here[0] + 9, here[1])                # the program put it there last time: a new rule moves it
        self.by_id(nid).set("p15_auto", f"{here[0] + 9:.1f},{here[1]:.1f}")
        self.again()
        self.assertEqual(at(self.by_id(nid)), here)
        self.assertIsNone(self.by_id(nid).get("p15_moved"))

    def test_the_rule(self):
        self.assertFalse(nozzle_moved((1, 1), (1, 1), (9, 9), False))
        self.assertFalse(nozzle_moved((9, 9), (1, 1), (9, 9), False))      # draw.io mirrored it with its symbol
        self.assertTrue(nozzle_moved((5, 5), (1, 1), (9, 9), False))
        self.assertTrue(nozzle_moved((1, 1), (1, 1), (9, 9), True))        # moved before, and now the place of the program

    def ends(self):
        """{(edge, connector): (which, point)} of the lines and signals that end on a connector."""
        out = {}
        for d in self.tree.getroot().iter("diagram"):
            if d.get("id", "").startswith("typ-"):
                continue
            conn = {o.get("id"): o for o in d.iter("object") if o.get("p15_type") in ("offpage", "offpage_signal", "terminal")}
            for c in d.iter("mxCell"):
                if c.get("edge") == "1" and (c.get("id") or "").startswith(("l:", "s:")):
                    for which, side in (("exit", "source"), ("entry", "target")):
                        if c.get(side) in conn:
                            out[d.get("id"), c.get("id"), c.get(side)] = (line_end(c.get("style"), which), conn[c.get(side)])
        return out

    def test_the_lines_stop_at_the_edge_of_their_connector(self):
        for t in (self.tank, self.pump):                            # in the middle of their sheet, the connectors at the borders
            put(self.by_id(f"o:{t}"), 650, 300)
        self.again()
        for _n in range(3):
            ends = self.ends()
            self.assertTrue(any(k[1].startswith("s:") for k in ends) and any(k[1].startswith("l:") for k in ends), list(ends))
            for k, (pt, o) in ends.items():
                self.assertIn(pt, PROGRAM_ENDS, k)
                if k[1].startswith("l:"):                          # the tank and the pump are beside their connector
                    self.assertEqual(pt, (1.0, 0.5) if at(o)[0] < 700 else (0.0, 0.5), k)
            self.again()

    def test_an_end_put_by_hand_stays_and_a_connector_moved_turns_its_end(self):
        k = next(k for k in self.ends() if k[1].startswith("l:"))
        c = self.cell(k[1])
        which = "exit" if c.get("source") == k[2] else "entry"
        page = next(d for d in self.tree.getroot().iter("diagram") if d.get("id") == k[0])
        conn = next(o for o in page.iter("object") if o.get("id") == k[2])
        c = next(c for c in page.iter("mxCell") if c.get("id") == k[1])
        x, y = at(conn)
        put(conn, 2 if x > 700 else 1400, y)                       # to the other border: the end changes side
        was = self.ends()[k][0]
        self.again()
        self.assertEqual(self.ends()[k][0], (1.0 - was[0], 0.5))
        page = next(d for d in self.tree.getroot().iter("diagram") if d.get("id") == k[0])
        c = next(c for c in page.iter("mxCell") if c.get("id") == k[1])
        c.set("style", c.get("style").replace(f"{which}Y=0.5", f"{which}Y=0.2"))
        self.again()
        self.assertEqual(self.ends()[k][0][1], 0.2)


class ReducerSizes(red.SmallReducer):
    def place(self, move_symbol, move_text):
        f = self.drawing()
        tree = ET.parse(f)
        objs = {o.get("id"): o for o in tree.getroot().iter("object")}
        cid = next(i for i, o in objs.items() if o.get("pid_class") == "RED" and o.get("p15_type") == "sub_equipment")
        for i, yes in ((cid, move_symbol), ("rs:" + cid, move_text)):
            if yes:
                x, y = at(objs[i])
                put(objs[i], x + 60, y + 40)
        tree.write(f, encoding="utf-8")

    def rel(self):
        cid, objs = self.generate()
        a, b = at(objs[cid]), at(objs["rs:" + cid])
        return round(b[0] - a[0], 1), round(b[1] - a[1], 1)

    def test_the_sizes_follow_their_reducer(self):
        first = self.rel()
        self.place(True, False)                                    # a script moves the symbol alone
        self.assertEqual(self.rel(), first)
        self.place(True, True)                                     # draw.io moves the selection: both
        self.assertEqual(self.rel(), first)
        self.place(False, True)                                    # the text alone, by hand
        self.assertEqual(self.rel(), (first[0] + 60, first[1] + 40))


for _name in [n for n in dir(red.SmallReducer) if n.startswith("test_")]:
    setattr(ReducerSizes, _name, None)                              # its own tests run in their file


if __name__ == "__main__":
    unittest.main()
