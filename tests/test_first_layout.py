"""0.17.3: the first layout of a sheet of the P&ID — valves, meters, reducers, taps and tees of a line on one row at a pitch, nothing on
top of anything, no line through a symbol, everything inside the frame; the connectors at the borders at the height of their line; the
next Generate changes nothing; a sheet laid out by hand is not touched; Reposition counts what overlaps before and after; a sheet too
small gets the proposal of a format. Built from nothing."""

import os
import re
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
sys.path.insert(0, str(REPO / "gen"))
import bench_build as bb   # noqa: E402
from openpnid import ops   # noqa: E402
from openpnid.ops.sheet_image import geometry, overlaps   # noqa: E402
from openpnid.pid import firstlayout, router              # noqa: E402
from openpnid.pid.pid_drawio import diagram_root          # noqa: E402

VALVES = 12


class FirstLayout(unittest.TestCase):
    """A tank, its outlet line with a dozen in-line objects and four instruments to a pump, the discharge to a battery limit with a
    recirculation back to the tank, a level loop, a drain, a safety valve."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-layout-"))
        cls.root = cls.tmp / "c"
        cls.patch = mock.patch.dict(os.environ, {"PYTHONPATH": str(REPO)})
        cls.patch.start()
        bb.new_project(cls.root)
        do = cls.do
        do("units_add", {"cells": [{"code": "30", "name": "Process"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = do("equipment_add", {"unit": "30010", "name": "Feed"})["id"]

        def item(c, name, **attrs):
            return do("item_add", {"equipment": eq, "class": c, "name": name, **({"attrs": attrs} if attrs else {})})["tag"]
        cls.tank, cls.pump, cls.motor = item("TK", "Feed tank"), item("PU", "Feed pump"), None
        cls.motor = do("item_add", {"equipment": eq, "class": "MO", "name": "Feed pump motor", "drives": cls.pump})["tag"]
        do("battery_limit_add", {"code": "BL-IN", "name": "Feed", "kind": "process", "direction": "in"})
        do("battery_limit_add", {"code": "BL-OUT", "name": "Product to the next step", "kind": "process", "direction": "out"})
        do("connect", {"from": "BL-IN", "to": f"{cls.tank}:N1"})
        cls.suction = do("connect", {"from": f"{cls.tank}:N2", "to": f"{cls.pump}:N1"})["line"]
        cls.out = do("connect", {"from": f"{cls.pump}:N2", "to": "BL-OUT"})["line"]
        cls.inline = []
        for n in range(VALVES):
            t = item("HV" if n % 3 else "CV", f"Suction valve number {n + 1}")
            do("inline_add", {"line": str(cls.suction), "tag": t})
            cls.inline.append(t)
        for c in ("PT", "TT", "PI"):
            do("mount", {"item": item(c, f"Suction {c}"), "on": f"L{cls.suction}"})
        for name in ("Discharge valve", "Outlet valve"):
            do("inline_add", {"line": str(cls.out), "tag": item("HV", name)})
        do("component_add", {"item": cls.tank, "role": "recycle"})
        do("connect", {"from": f"L{cls.out}", "to": f"{cls.tank}:N3"})
        do("generate", {"what": "pid"})
        cls.file = next((cls.root / "03_schematics" / "pid").glob("*.drawio"))
        cls.first = cls.file.read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.patch.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def do(cls, name, params, **kw):
        r = ops.run(cls.root, name, params, actor="engineer", **kw)
        assert r["ok"], (name, params, r)
        return r["data"]

    def setUp(self):
        self.file.write_bytes(self.first)

    def diagram(self):
        return next(d for d in ET.parse(self.file).getroot().iter("diagram") if d.get("id") == "pid-30010")

    def page(self):
        return router.PageGeometry(diagram_root(self.diagram()))

    def test_nothing_overlaps_and_everything_is_inside(self):
        d = self.diagram()
        root = diagram_root(d)
        frame, corner = router.area_of(d, {})
        self.assertEqual([], overlaps(geometry(root)))
        self.assertEqual({"overlaps": 0, "outside": 0}, firstlayout.measure(root, frame, corner))

    def test_the_line_runs_on_rows_at_a_pitch(self):
        p = self.page()
        nozzle = [p.centre(f"o:{t}:N1") for t in self.inline]
        rows = {}
        for x, y in nozzle:
            rows.setdefault(round(y), []).append(x)
        self.assertLessEqual(len(rows), 3, rows)                                    # a line longer than the sheet goes on in another row
        for xs in rows.values():
            self.assertEqual(xs, sorted(xs))                                        # the flow from left to right
            for a, b in zip(xs, xs[1:]):
                self.assertGreaterEqual(b - a, 70)

    def test_the_instruments_are_over_their_tap_and_the_connectors_on_the_borders(self):
        p = self.page()
        frame, _corner = router.area_of(self.diagram(), {})
        for e in p.edges:
            if router.kind_of(e) == router.MOUNT and p.cell[e].get("target") in p.taps:
                a, b = p.centre(p.cell[e].get("source")), p.centre(p.cell[e].get("target"))
                self.assertAlmostEqual(a[0], b[0], delta=1)
                self.assertLess(a[1], b[1])
        for i in p.connectors:
            x, _y, w, _h = p.box(i)
            left = i.endswith(":BL-IN")
            self.assertLess((x - frame[0]) if left else (frame[2] - x - w), 30, i)
        e = next(e for e in p.edges if p.cell[e].get("target", "").endswith(":BL-OUT"))
        self.assertAlmostEqual(p.path(e)[0][1], p.path(e)[-1][1], delta=1)          # at the height of its line

    def test_the_next_generate_changes_nothing(self):
        self.do("generate", {"what": "pid"})
        self.assertEqual(self.first, self.file.read_bytes())

    def test_a_sheet_laid_out_by_hand_is_not_touched(self):
        tree = ET.parse(self.file)
        o = next(o for o in tree.getroot().iter("object") if o.get("id") == f"o:{self.inline[0]}")
        g = o.find("mxCell/mxGeometry")
        g.set("x", "700.0")
        g.set("y", "900.0")
        tree.write(self.file, encoding="utf-8")
        others = {i: b for i, b in self.places().items() if i != f"o:{self.inline[0]}"}
        self.do("generate", {"what": "pid"})
        now = self.places()
        self.assertEqual((700.0, 900.0), now.pop(f"o:{self.inline[0]}"))
        self.assertEqual(others, now)

    def places(self):
        p = self.page()
        return {i: p.box(i)[:2] for i in p.symbols + p.taps + p.connectors}

    def test_reposition_counts_what_overlaps(self):
        tree = ET.parse(self.file)
        for o in tree.getroot().iter("object"):                                     # everything in a corner, as a first drawing was
            if o.get("p15_type") == "sub_equipment":
                g = o.find("mxCell/mxGeometry")
                g.set("x", f"{100 + float(g.get('x')) * 0.15:.1f}")
                g.set("y", f"{100 + float(g.get('y')) * 0.15:.1f}")
        tree.write(self.file, encoding="utf-8")
        was = self.file.read_bytes()
        d = self.do("sheet_relayout", {"sheet": "pid-30010"}, preview=True)
        self.assertEqual(was, self.file.read_bytes())
        self.assertGreater(d["overlaps_before"], 20)
        self.assertEqual(0, d["overlaps_after"])
        self.assertGreater(d["moved"], VALVES)
        self.do("sheet_relayout", {"sheet": "pid-30010"})
        self.assertEqual([], overlaps(geometry(diagram_root(self.diagram()))))

    def test_z_a_sheet_too_small_gets_a_proposal(self):                             # the last one: it adds to the plant
        eq = self.do("equipment", {})["equipment"][0]["id"]
        self.do("batch", {"steps": [q for n in range(30) for q in (
            {"id": f"v{n}", "op": "item_add", "params": {"equipment": eq, "class": "HV", "name": f"One more valve {n}"}},
            {"op": "inline_add", "params": {"line": str(self.suction), "tag": f"$v{n}.tag"}})]})
        self.do("sheets_edit", {"sheets": [{"sheet": "pid-30010", "format": "A4"}]})
        r = ops.run(self.root, "sheet_relayout", {"sheet": "pid-30010"}, actor="engineer", preview=True)
        self.assertTrue(r["ok"], r)
        self.assertFalse(r["data"]["fits"])
        self.assertIn(r["data"]["needs"], ("A3", "A2", "A1"))
        self.assertIn(f"{r['data']['needs']} would do", r["changes"][0])
        sheet = next(s for s in self.do("sheets", {})["sheets"] if s["id"] == "pid-30010")
        self.assertEqual("A4", sheet["format"])                                      # proposed, not done


class TheRouter(unittest.TestCase):
    def page(self, cells):
        root = ET.Element("root")
        ET.SubElement(root, "object", id="0")
        for i, kind, x, y, w, h in cells:
            o = ET.SubElement(root, "object", id=i, p15_type=kind)
            c = ET.SubElement(o, "mxCell", vertex="1", parent="equipment", style="")
            ET.SubElement(c, "mxGeometry", x=str(x), y=str(y), width=str(w), height=str(h))
        e = ET.SubElement(root, "mxCell", id="l:0001:0", edge="1", source="o:A", target="o:B", value="0001", style="")
        ET.SubElement(e, "mxGeometry", relative="1")
        return router.PageGeometry(root)

    def test_straight_round_and_closed(self):
        a, b = ("o:A", "sub_equipment", 100, 100, 40, 40), ("o:B", "sub_equipment", 500, 100, 40, 40)
        p = self.page([a, b])
        self.assertEqual([], router.Router(p, (0, 0, 800, 600)).run(["l:0001:0"]))
        self.assertEqual([], p.points("l:0001:0"))
        p = self.page([a, b, ("o:C", "sub_equipment", 280, 60, 60, 120)])
        self.assertEqual([], router.Router(p, (0, 0, 800, 600)).run(["l:0001:0"]))
        self.assertTrue(p.points("l:0001:0"))
        self.assertFalse(any(router.overlap((min(q[0], r[0]), min(q[1], r[1]), abs(q[0] - r[0]) or 1, abs(q[1] - r[1]) or 1), p.box("o:C"))
                             for q, r in zip(p.path("l:0001:0"), p.path("l:0001:0")[1:])))
        walls = [("o:W1", "sub_equipment", 440, 40, 20, 160), ("o:W2", "sub_equipment", 440, 40, 160, 20), ("o:W3", "sub_equipment", 580, 40, 20, 160),
                 ("o:W4", "sub_equipment", 440, 180, 160, 20)]
        p = self.page([a, b] + walls)
        self.assertEqual(["l:0001:0"], router.Router(p, (0, 0, 800, 600)).run(["l:0001:0"]))


if __name__ == "__main__":
    unittest.main()
