"""0.16.16 (point 88): the complete example of examples/evaporator — a forced-recirculation evaporator built from nothing through the
operations — still builds with this OpenPnID, and its project is what the README of the example says: two units, the tags, the
lines with their data, the loops, an interlock, the balance, the signals, the P&ID on two process sheets, the lists, datasheets and
requests for quotation, two decisions of the review, and a Check without errors."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402

SCRIPT = REPO / "examples" / "evaporator" / "build_evaporator.py"


class Evaporator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-evap-"))
        cls.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8", XDG_DATA_HOME=str(cls.tmp / "data"),
                       XDG_CONFIG_HOME=str(cls.tmp / "config"))
        r = subprocess.run([sys.executable, str(SCRIPT), str(cls.tmp / "work")], env=cls.env, capture_output=True, text=True, encoding="utf-8", timeout=900)
        assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
        cls.root = cls.tmp / "work" / "evaporator"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def cli(self, *args):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=self.root, env=self.env, capture_output=True, text=True, encoding="utf-8")
        return r.stdout + r.stderr

    def op(self, name, params=None):
        out = self.cli("do", name, "--json", json.dumps(params or {}))
        return json.loads(out[out.index("{"):])

    def test_the_check_has_no_error(self):
        issues = self.op("check")["data"]["issues"]
        self.assertEqual([], [i["message"] for i in issues if i["severity"] == "error"])

    def test_tags_loops_and_interlocks(self):
        tags = set(re.findall(r"\b20[0-9]{3}[A-Z]{2,6}\d{3}\b", self.cli("tags")))
        for t in ("20010TK001", "20010PU001", "20010SEP001", "20010HE001", "20010PU002", "20010PU003", "20010TV001", "20010LV001",
                  "20020HE001", "20020TK001", "20020PU001", "20020PU002", "20020PV001"):
            self.assertIn(t, tags)
        self.assertTrue(any(t.startswith("20010FIC") for t in tags) and any(t.startswith("20010TIC") for t in tags)
                        and any(t.startswith("20010LIC") for t in tags) and any(t.startswith("20020PIC") for t in tags), tags)
        il = self.cli("interlocks")
        self.assertIn("IL-PU-RECIRC", il)
        self.assertIn("NOT 20010LT002.LL", il)

    def test_lines_balance_and_signals(self):
        lines = [x for x in self.cli("lines").splitlines() if re.match(r"^\d{4}\s", x)]
        self.assertEqual(18, len(lines), lines)
        self.assertTrue(any(re.search(r"PV +150 A1 +20010SEP001:N\d+ +20020HE001:N\d+ +1495", x) for x in lines), lines)
        self.assertRegex(self.cli("utilities"), r"STEAM +kg/h +1[ ,.]?650")
        io = self.cli("io")
        self.assertEqual(7, len(re.findall(r"\bAI\d\d\b", io)), io)
        motors = self.cli("motors")
        for t in ("20010MO001", "20010MO002", "20010MO003", "20020MO001", "20020MO002"):
            self.assertIn(t, motors)

    def test_documents(self):
        pid = self.root / "03_schematics" / "pid" / "15P-EVAP-PID-001.drawio"
        self.assertTrue(pid.is_file())
        pages = re.findall(r'<diagram [^>]*name="([^"]*)"', pid.read_text(encoding="utf-8"))
        self.assertEqual(2, len([p for p in pages if p.startswith("20")]), pages)              # two process sheets, then legend and line list
        for folder in ("equipment_list", "line_list", "io_list", "motor_list", "datasheets"):
            self.assertTrue(any((self.root / "04_lists" / folder).iterdir()), folder)
        self.assertTrue((self.root / "05_procurement" / "rfq" / "15P-EVAP-RFQ-20010PU002").is_dir())

    def test_the_cooling_water_crosses_nothing_on_sheet_2(self):
        """0.16.26: supply and return are one straight run through the condenser (each battery limit at the height of its nozzle);
        every other line, measure and signal of the sheet stays on one side of it, and no other object stands on it."""
        pid = self.root / "03_schematics" / "pid" / "15P-EVAP-PID-001.drawio"
        page = next(d for d in ET.parse(pid).getroot().iter("diagram") if (d.get("name") or "").startswith("20020"))
        box, edges = {}, {}
        for e in page.iter():                                   # a parent comes before its children in the file
            c = e.find("mxCell") if e.tag in ("object", "UserObject") else e if e.tag == "mxCell" else None
            if c is None or not e.get("id"):
                continue
            g = c.find("mxGeometry")
            if c.get("edge") == "1" and c.get("source") and c.get("target"):
                edges[e.get("id")] = (c.get("source"), c.get("target"))
            elif c.get("vertex") == "1" and g is not None and re.match(r"(o|dg:o|b|x):", e.get("id")):
                px, py = box.get(c.get("parent"), (0, 0))[:2]
                box[e.get("id")] = (px + float(g.get("x", 0)), py + float(g.get("y", 0)), float(g.get("width", 0)), float(g.get("height", 0)))

        def mid(cell):
            x, y, w, h = box[cell]
            return x + w / 2, y + h / 2
        water = {k: v for k, v in edges.items() if "b:pid-20020:BL-CWS" in v or "b:pid-20020:BL-CWR" in v}
        self.assertEqual(2, len(water), edges)
        (x1, y), (x2, y2), (x3, y3), (x4, y4) = sorted(mid(c) for ends in water.values() for c in ends)
        for other in (y2, y3, y4):
            self.assertAlmostEqual(y, other, delta=1)           # straight, from the left to the right
        for k, ends in edges.items():
            if k not in water:
                self.assertEqual(1, len({mid(c)[1] < y for c in ends}), f"{k} {ends} crosses the cooling water")
        for cell, (bx, by, w, h) in box.items():
            if not cell.startswith("o:20020HE001") and not cell.startswith("b:pid-20020:BL-CW"):
                self.assertFalse(by <= y <= by + h and bx < x4 and bx + w > x1, f"{cell} stands on the cooling water")

    def test_the_pfd_puts_each_battery_limit_at_the_height_of_its_equipment(self):
        """0.16.29: on the PFD drawing the battery limits on the right were stacked in the order of their codes (BL-CONC, BL-COND,
        BL-VENT): the concentrate of the evaporator (lower) went up to the first, the condensate and the vent of the condenser (higher)
        down, and stream 13 ran over stream 16. Now a new battery limit goes in the order of the height of the equipment it joins."""
        pfd = next((self.root / "03_schematics" / "pfd").glob("*.drawio"))
        geo = {}                                                            # id -> (parent, top, height)
        for o in ET.parse(pfd).getroot().iter():
            c = o.find("mxCell") if o.tag in ("object", "UserObject") else o if o.tag == "mxCell" else None
            g = c.find("mxGeometry") if c is not None else None
            if g is not None and o.get("id"):
                geo[o.get("id")] = (c.get("parent"), float(g.get("y", 0)), float(g.get("height", 0)))

        def top(cid):
            parent, t, _h = geo[cid]
            return t + (top(parent) if parent in geo else 0)

        def absy(cid):
            return top(cid) + geo[cid][2] / 2
        evap, vac = absy("e-2"), absy("e-3")
        self.assertGreater(evap, vac)                                       # the evaporator is drawn lower than the condenser
        self.assertGreater(absy("t-BL-CONC"), absy("t-BL-COND"))
        self.assertGreater(absy("t-BL-CONC"), absy("t-BL-VENT"))

    def test_two_decisions_of_the_review(self):
        rv = self.op("review")["data"]
        decided = rv["decided"] if isinstance(rv["decided"], int) else len(rv["decided"])
        self.assertEqual(2, decided)


if __name__ == "__main__":
    unittest.main()
