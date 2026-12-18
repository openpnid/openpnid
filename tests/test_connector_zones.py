"""0.15.104 (plan of 16-17/12, §3): an off-page connector of the P&ID names the zone of the frame where its partner is, on the
sheet it names ('→ 15P-DRY-PID-001 (C4)'); moved in draw.io, the partner gives the new zone at the next Generate. The same for a
signal (the zone of the object at its other end). Built on a new 15P-DRY project, so it runs in the public tree too."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402

from openpnid import ops   # noqa: E402
from openpnid.pid import sheet as sh   # noqa: E402
from openpnid.pid.sheets import FORMATS   # noqa: E402


class ConnectorZones(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-zones-"))
        cls.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        cls.cli("new", "zones", "--code", "15P-DRY", "--name", "Drying demo", cwd=cls.tmp)
        cls.root = cls.tmp / "zones"
        cls.cli("init")
        cls.do("units_add", {"cells": [{"code": "30", "name": "Process"}], "units": [{"cell": "30", "code": "010", "name": "Drying"}]})
        a = cls.do("equipment_add", {"unit": "30010", "name": "Feed buffer"})["data"]["id"]
        b = cls.do("equipment_add", {"unit": "30010", "name": "Feed pump"})["data"]["id"]
        cls.tank = cls.do("item_add", {"equipment": a, "class": "TK", "name": "Feed tank"})["data"]["tag"]
        cls.lt = cls.do("item_add", {"equipment": a, "class": "LT", "name": "Feed tank level"})["data"]["tag"]
        cls.do("mount_by_role", {"item": cls.lt, "host": cls.tank})
        cls.pump = cls.do("item_add", {"equipment": b, "class": "PU", "name": "Feed pump"})["data"]["tag"]
        cls.vsd = cls.do("item_add", {"equipment": b, "class": "MO", "name": "Feed pump motor", "drives": cls.pump})["data"]["tag"]
        cls.do("connect", {"from": f"{cls.tank}:N2", "to": f"{cls.pump}:N1", "service": "PROD"})
        cls.do("sheets_edit", {"moves": [{"equipment": b, "to": "new"}]})
        pfd = json.loads(cls.path("pfd").read_text(encoding="utf-8"))           # a level loop on the sheet of the pump, its PV on the other
        eq = next(e for e in pfd["equipment"] if e["id"] == b)
        eq["sub"].append({"class": "LOOP", "name": "Feed tank level controller", "pv": cls.lt, "outputs": [{"tag": cls.pump}], "behaviour": "loop"})
        cls.path("pfd").write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        cls.cli("load", "03_schematics/pfd/pfd_model.json", "--prune")
        cls.cli("pid", "--no-export")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def cli(cls, *args, cwd=None):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or cls.root, env=cls.env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, " ".join(args) + "\n" + r.stdout + r.stderr
        return r.stdout

    @classmethod
    def do(cls, name, params):
        r = ops.run(cls.root, name, params, actor="engineer")
        assert r["ok"], json.dumps(r, ensure_ascii=False)[:1500]
        return r

    @classmethod
    def path(cls, key):
        return {"pfd": cls.root / "03_schematics/pfd/pfd_model.json", "piping": cls.root / "03_schematics/pid/piping_model.json"}[key]

    def drawing(self):
        return next(self.root.glob("03_schematics/pid/*PID*.drawio"))

    def pages(self):
        root = ET.parse(self.drawing()).getroot()
        return {d.get("id"): d for d in root.iter("diagram")}

    @staticmethod
    def objs(page, kind):
        return [o for o in page.iter("object") if o.get("p15_type") == kind]

    @staticmethod
    def zone(page_fmt, g):
        cfg = sh.config_for(sh.with_project(json.loads(sh.CONFIG_FILE.read_text(encoding="utf-8")), {}), page_fmt)
        k = cfg["sheet"]["px_per_mm"]
        x, y, w, h = (float(g.get(a)) for a in ("x", "y", "width", "height"))
        return sh.SheetBuilder(cfg).zone_of((x + w / 2) / k, (y + h / 2) / k)

    def test_zone_of(self):
        cfg = sh.config_for(sh.with_project(json.loads(sh.CONFIG_FILE.read_text(encoding="utf-8")), {}), "A3")
        b = sh.SheetBuilder(cfg)
        x1, y1, x2, y2 = b.inner
        cols, rows = FORMATS["A3"][2], FORMATS["A3"][3]
        self.assertEqual(b.zone_of(x1 + 0.1, y1 + 0.1), "A1")
        self.assertEqual(b.zone_of(x2 - 0.1, y2 - 0.1), f"{chr(ord('A') + rows - 1)}{cols}")
        self.assertEqual(b.zone_of(x1 - 1, y1), "")

    def test_line_and_signal_connectors_name_the_zone_and_follow_it(self):
        pg = self.pages()
        sheets = [pid for pid in pg if pid.startswith(("pid-", "inst-"))]
        self.assertEqual(len(sheets), 2, sheets)
        conn = {pid: self.objs(pg[pid], "offpage") for pid in sheets}
        self.assertTrue(all(len(v) == 1 for v in conn.values()), {k: [o.get("id") for o in v] for k, v in conn.items()})
        for pid in sheets:
            o = conn[pid][0]
            other = o.get("to_page")
            mate = next(m for m in conn[other])
            fmt = json.loads(self.path("piping").read_text(encoding="utf-8"))["sheets"]
            fmt = next(s.get("format", "A3") for s in fmt if s["id"] == other)
            want = self.zone(fmt, mate.find("mxCell/mxGeometry"))
            self.assertTrue(want)
            self.assertEqual(o.get("zone"), want)
            self.assertTrue(o.get("label").endswith(f"{o.get('drawing_no')} ({want})"), o.get("label"))
        sig = [o for pid in sheets for o in self.objs(pg[pid], "offpage_signal")]
        self.assertTrue(sig)
        self.assertTrue(all(o.get("zone") and o.get("label").endswith(f"({o.get('zone')})") for o in sig), [o.get("label") for o in sig])
        # the partner of the first connector moved in draw.io to the bottom left of its sheet: the zone follows at the next Generate
        first = conn[sheets[0]][0]
        other = first.get("to_page")
        tree = ET.parse(self.drawing())
        d = next(x for x in tree.getroot().iter("diagram") if x.get("id") == other)
        mate = next(o for o in d.iter("object") if o.get("p15_type") == "offpage")
        g = mate.find("mxCell/mxGeometry")
        old = first.get("zone")
        g.set("x", "120")
        g.set("y", str(float(d.find("mxGraphModel").get("pageHeight")) - 160))
        tree.write(self.drawing(), encoding="utf-8")
        self.cli("pid", "--no-export")
        again = self.pages()
        new = next(o for o in self.objs(again[sheets[0]], "offpage"))
        self.assertNotEqual(new.get("zone"), old)
        self.assertTrue(new.get("zone").endswith("1"), new.get("zone"))          # the first column
        self.assertEqual(new.get("label").count("("), 1)                          # the zone written once, not added to the old one
        self.assertNotIn("has no partner", self.cli("check"))


if __name__ == "__main__":
    unittest.main()
