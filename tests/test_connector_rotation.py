"""0.16.54: a battery limit, an off-page connector or a port of a typical turned in draw.io (style rotation=…) keeps its turn at the
next Generate, as a symbol does since 0.16.45; a port turned on the TYP page is turned on every instance, as its flip. Up to 0.16.53 only
the flip was read back on them. Built from nothing, so it runs in the public tree too."""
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
from openpnid import ops   # noqa: E402

PUMP = [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "discharge", "direction": "out"}]
CODE = "EVAP_STAGE"


class ConnectorRotation(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-rotc-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Rotation of connectors", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed"})["data"]["id"]
        self.pump = self.ok("item_add", {"equipment": eq, "class": "PU", "name": "Pump"})["data"]["tag"]
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        pfd["equipment"][0]["sub"][0]["components"] = json.loads(json.dumps(PUMP))
        pfd["typicals"] = [{"code": CODE, "name": "Stage", "ports": [{"code": "FEED", "name": "Feed", "kind": "process", "direction": "in"}], "sub": [{"class": "PU", "role": "pump", "name": "Pump {n}", "components": json.loads(json.dumps(PUMP))}]}]
        pfd["equipment"] += [{"unit": "30010", "name": f"Stage {n}", "typical": CODE, "n": n} for n in (1, 2)]
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        b = self.root / "03_schematics" / "bfd" / "bfd_model.json"
        bfd = json.loads(b.read_text(encoding="utf-8"))
        bfd.setdefault("terminals", []).append({"code": "BL-OUT", "name": "Product out", "kind": "process", "direction": "out"})
        b.write_text(json.dumps(bfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/bfd/bfd_model.json")
        self.ok("connect", {"from": f"{self.pump}:N2", "to": "BL-OUT"})
        self.cmd("load", "03_schematics/pid/piping_model.json")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cmd(self, *args, cwd=None):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, (args, r.stdout + r.stderr)
        return r.stdout

    def ok(self, name, params):
        r = ops.run(self.root, name, params, actor="engineer")
        assert r["ok"], (name, params, r)
        return r

    def drawing(self):
        return next((self.root / "03_schematics" / "pid").glob("*-PID-001.drawio"))

    def generate(self):
        self.cmd("pid", "--no-export")
        root = ET.parse(self.drawing()).getroot()
        return {o.get("id"): o for d in root.iter("diagram") for o in d.iter("object")}

    @staticmethod
    def geo(o):
        g = o.find("mxCell/mxGeometry")
        return tuple(float(g.get(k)) for k in ("x", "y", "width", "height"))

    def turn_by_hand(self, cid, deg=90):
        f = self.drawing()
        text = f.read_text(encoding="utf-8")
        m = re.search(r'(<object id="%s"[^>]*>\s*<mxCell style=")([^"]*)"' % re.escape(cid), text)
        self.assertIsNotNone(m, cid)
        text = text.replace(m[0], f'{m[1]}{re.sub(r"rotation=[^;]*;", "", m[2])}rotation={deg};"')     # draw.io writes one rotation
        f.write_text(text, encoding="utf-8")

    def style(self, objs, cid):
        return objs[cid].find("mxCell").get("style")

    def test_a_turned_battery_limit_stays_turned(self):
        objs = self.generate()
        bl = next(i for i, o in objs.items() if o.get("p15_type") == "terminal")
        self.assertNotIn("rotation=", self.style(objs, bl))
        self.turn_by_hand(bl, 90)
        for _ in range(2):
            objs = self.generate()
            self.assertIn("rotation=90;", self.style(objs, bl))
            self.assertEqual(1, self.style(objs, bl).count("rotation="))
        self.turn_by_hand(bl, 0)                              # turned back: no turn any more
        objs = self.generate()
        self.assertNotIn("rotation=9", self.style(objs, bl))

    def test_a_port_turned_on_the_typ_page_is_turned_on_every_instance(self):
        objs = self.generate()
        port = next(i for i, o in objs.items() if o.get("p15_type") == "port" and i.startswith("t:"))
        self.turn_by_hand(port, 270)
        objs = self.generate()
        ports = [i for i, o in objs.items() if o.get("p15_type") == "port" and i.endswith(":port:FEED")]
        self.assertEqual(3, len(ports), ports)                # the TYP page and the two instances
        for i in ports:
            self.assertIn("rotation=270;", self.style(objs, i), i)

    def test_the_turn_is_read_back_by_the_generator(self):
        from openpnid.pid.pid_drawio import ROTATION_RE
        self.assertEqual("45", ROTATION_RE.search("shape=step;rotation=45;")[1])


if __name__ == "__main__":
    unittest.main()
