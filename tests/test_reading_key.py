"""0.15.107 (plan of 16-17/12, §7): the answer key of the demo P&ID in the reading format of the P&ID reader of claude-pid-generator
(tools/export_reading_key.py on the drying demo of tools/demo_drying.py, two sheets): it is written, the checks of the format pass,
and its numbers are those of the objects drawn. And the in-line flow transmitter of the demo, a bubble without nozzle cells, has
its line pieces ending on it (they named nozzle cells that are not drawn, so draw.io left the line broken there)."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402

sys.path.insert(0, str(REPO / "tools"))
import demo_drying   # noqa: E402
import export_reading_key as erk   # noqa: E402


class ReadingKey(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-key-"))
        cls.root = demo_drying.build(cls.tmp / "p")
        cls.out = cls.tmp / "key"
        cls.summary = erk.export(cls.root, cls.out, "demo.pdf")
        cls.pages = [json.loads(f.read_text(encoding="utf-8")) for f in sorted((cls.out / "sheets").glob("page_*.json"))]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_written_and_checked(self):
        self.assertEqual(len(self.pages), 2)
        self.assertEqual([s["problems"] for s in self.summary["sheets"]], [[], []])
        man = json.loads((self.out / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual((man["pdf"], man["source"], man["format"]), ("demo.pdf", "demo.pdf", "pid-reading/1.0"))
        for p in self.pages:
            self.assertRegex(p["format"], r"^pid-reading/1\.[0-9]+$")   # the pattern of his schema (v1.8.0)
            self.assertEqual(p["source"]["role"], "answer key")
            self.assertRegex(p["source"]["date"], r"^\d{4}-\d{2}-\d{2}$")
            self.assertTrue(p["sheet"]["number"].startswith("15P-DRY-"))
            for it in p["items"]:
                self.assertEqual(it["confidence"], "sure")
                x0, y0, x1, y1 = it["box"]
                self.assertTrue(0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1, it)

    def test_what_is_drawn_and_nothing_else(self):
        one, two = self.pages
        by = {it["id"]: it for it in one["items"]}
        self.assertEqual(sorted(i["type"] for i in one["items"]).count("instrument"), 4)             # FT, FIC, LT, TT
        self.assertEqual((by["30010FV001"]["kind"], by["30010FV001"]["fail"]), ("control_valve", "FC"))
        self.assertEqual(by["30010HV001"]["kind"], "ball_valve")
        self.assertEqual(by["30010PU001"]["kind"], "centrifugal_pump")
        self.assertEqual((by["LT-001"]["on"], by["FIC-001"]["location"], by["FT-001"]["location"]), ("30010TK001", "dcs", "field"))
        self.assertEqual([(ln["from"], ln["to"], ln["via"]) for ln in one["lines"]],
                         [("BL-FEED", "30010TK001", []), ("30010TK001", "30010PU001", ["30010HV001"]),
                          ("30010PU001", "C1", ["30010CV001", "FT-001", "30010FV001"])])
        self.assertEqual({(s["from"], s["to"], s["purpose"]) for s in one["signals"]}, {("FT-001", "FIC-001", "measure"), ("FIC-001", "30010FV001", "control")})
        conn = next(it for it in one["items"] if it["type"] == "connector")
        self.assertEqual((conn["direction"], conn["drawing"], conn["line"]), ("out", "15P-DRY-PID-001", "0003"))
        self.assertTrue(conn.get("zone"))
        self.assertEqual(sorted(it["id"] for it in two["items"]), ["30010DY001", "BL-PROD", "C1", "PT-001"])     # sheet 2 only
        self.assertEqual([(ln["from"], ln["to"]) for ln in two["lines"]], [("C1", "30010DY001"), ("30010DY001", "BL-PROD")])

    def test_the_numbers_are_those_of_the_database(self):
        from openpnid.db import ProjectDB
        db = ProjectDB(self.root)
        try:
            drawn = {r[0] for r in db.con.execute("SELECT t.tag15p FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id WHERE se.status = 'active'")}
            lines = db.scalar("SELECT COUNT(*) FROM line WHERE status = 'active'")
        finally:
            db.con.close()
        key_tags = {it.get("tag") for p in self.pages for it in p["items"] if it["type"] in ("equipment", "valve")}
        self.assertEqual(key_tags, {t for t in drawn if not any(t.startswith(f"30010{c}") for c in ("FT", "FIC", "LT", "TT", "PT"))})
        self.assertEqual(len({ln.get("number") for p in self.pages for ln in p["lines"]}), lines)

    def test_the_line_ends_on_an_in_line_bubble(self):
        f = next((self.root / "03_schematics/pid").glob("*-PID-001.drawio"))
        page = next(d for d in ET.parse(f).getroot().iter("diagram") if d.get("id") == "pid-30010")
        ids = {e.get("id") for e in page.iter() if e.get("id")}
        ends = [(c.get("source"), c.get("target")) for c in page.iter("mxCell") if (c.get("id") or "").startswith("l:0003:")]
        self.assertTrue(ends)
        for a, b in ends:
            self.assertIn(a, ids)
            self.assertIn(b, ids)
        self.assertIn(("o:30010CV001:N2", "o:30010FT001"), ends)


if __name__ == "__main__":
    unittest.main()
