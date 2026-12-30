"""0.16.53 (rest of issue #3, I-051): the places tried for a new object around what carries it keep clear of the texts and the lines
already drawn, not only of the symbols; when no place is clear of them, the rule before (symbols only) — never the parking for that.
Built from nothing, so it runs in the public tree too."""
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

TANK = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"},
        {"name": "N3", "kind": "nozzle", "role": "outlet", "direction": "out"}]          # a second bottom outlet, free
PUMP = [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "discharge", "direction": "out"}]
VALVE = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]


def overlap(a, b) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


from openpnid.pid.newplace import _seg_hits   # noqa: E402


class ClearOfMarks(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-marks-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "No overlap", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        self.eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed"})["data"]["id"]
        self.t = {n: self.add(c, n, comps) for c, n, comps in (("TK", "Tank", TANK), ("PU", "Pump", PUMP))}
        self.ok("connect", {"from": f"{self.t['Tank']}:N2", "to": f"{self.t['Pump']}:N1"})
        self.cmd("load", "03_schematics/pid/piping_model.json")
        self.cmd("pid", "--no-export")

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

    def pfd(self):
        return json.loads((self.root / "03_schematics" / "pfd" / "pfd_model.json").read_text(encoding="utf-8"))

    def save_pfd(self, pfd):
        (self.root / "03_schematics" / "pfd" / "pfd_model.json").write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")

    def add(self, cls, name, comps, **extra):
        tag = self.ok("item_add", {"equipment": self.eq, "class": cls, "name": name})["data"]["tag"]
        pfd = self.pfd()
        s = next(s for e in pfd["equipment"] for s in e["sub"] if s.get("tag") == tag)
        s["components"] = json.loads(json.dumps(comps))
        s.update(extra)
        self.save_pfd(pfd)
        return tag

    def drawing(self):
        return next((self.root / "03_schematics" / "pid").glob("*-PID-001.drawio"))

    def rects(self):
        root = ET.parse(self.drawing()).getroot()
        out = {}
        for d in root.iter("diagram"):
            for o in d.iter("object"):
                if o.get("p15_type") == "sub_equipment":
                    g = o.find("mxCell/mxGeometry")
                    out[o.get("p15_ref")] = tuple(float(g.get(k)) for k in ("x", "y", "width", "height"))
        return out

    def move(self, tag, x, y):
        f = self.drawing()
        text = f.read_text(encoding="utf-8")
        m = re.search(r'(<object id="o:%s"[^>]*>\s*<mxCell [^>]*>\s*<mxGeometry )x="[^"]*" y="[^"]*"' % re.escape(tag), text)
        self.assertIsNotNone(m, tag)
        f.write_text(text.replace(m[0], f'{m[1]}x="{x:.1f}" y="{y:.1f}"'), encoding="utf-8")

    def put_hand(self, xml):
        f = self.drawing()
        text = f.read_text(encoding="utf-8")
        i = text.index("</root>")
        f.write_text(text[:i] + xml + text[i:], encoding="utf-8")

    def mount_valve(self):
        hv = self.add("HV", "Outlet valve", VALVE)
        pfd = self.pfd()
        next(s for e in pfd["equipment"] for s in e["sub"] if s.get("tag") == hv)["mounted_on"] = f"{self.t['Tank']}:N3"
        self.save_pfd(pfd)
        self.cmd("pid", "--no-export")
        return hv

    def parked(self, tag):
        root = ET.parse(self.drawing()).getroot()
        o = next(o for o in root.iter("object") if o.get("id") == f"o:{tag}")
        return o.get("p15_parked") == "1"

    def test_a_text_under_the_tank_is_kept_clear(self):
        tank = self.rects()[self.t["Tank"]]
        note = (tank[0] - 160, tank[1] + tank[3] + 2, tank[2] + 320, 170.0)
        self.put_hand('<mxCell id="hand-note-1" value="A note of the engineer" style="text;html=1;align=left;" vertex="1" parent="notes">'
                      f'<mxGeometry x="{note[0]}" y="{note[1]}" width="{note[2]}" height="{note[3]}" as="geometry"/></mxCell>')
        hv = self.mount_valve()
        r = self.rects()
        self.assertFalse(overlap(r[hv], note), (r[hv], note))
        self.assertFalse(overlap(r[hv], r[self.t["Tank"]]))
        self.assertFalse(self.parked(hv))
        self.assertIn("hand-note-1", self.drawing().read_text(encoding="utf-8"), "the note of the engineer stays")

    def test_a_line_under_the_tank_is_kept_clear(self):
        tank = self.rects()[self.t["Tank"]]
        y0 = tank[1] + tank[3] + 6
        for i, y in enumerate((y0, y0 + 25, y0 + 50, y0 + 75, y0 + 100, y0 + 125)):
            self.put_hand(f'<mxCell id="hand-line-{i}" style="endArrow=none;html=1;" edge="1" parent="lines"><mxGeometry relative="1" as="geometry">'
                          f'<mxPoint x="{tank[0] - 200}" y="{y}" as="sourcePoint"/><mxPoint x="{tank[0] + tank[2] + 200}" y="{y}" as="targetPoint"/>'
                          '</mxGeometry></mxCell>')
        hv = self.mount_valve()
        v = self.rects()[hv]
        for y in (y0, y0 + 25, y0 + 50, y0 + 75, y0 + 100, y0 + 125):
            self.assertFalse(_seg_hits((tank[0] - 200, y), (tank[0] + tank[2] + 200, y), v), (v, y))
        self.assertFalse(self.parked(hv))

    def test_no_clear_place_is_the_rule_before_not_the_parking(self):
        self.put_hand('<mxCell id="hand-note-2" value="Everywhere" style="text;html=1;" vertex="1" parent="notes">'
                      '<mxGeometry x="0" y="0" width="5000" height="4000" as="geometry"/></mxCell>')
        hv = self.mount_valve()
        r = self.rects()
        tank, valve = r[self.t["Tank"]], r[hv]
        self.assertFalse(self.parked(hv))
        self.assertGreater(valve[1] + valve[3] / 2, tank[1] + 0.78 * tank[3], "beside its nozzle, under the tank, as before 0.16.53")

    def test_segment_against_a_box(self):
        box = (10, 10, 20, 20)
        self.assertTrue(_seg_hits((0, 15), (40, 15), box))
        self.assertTrue(_seg_hits((15, 15), (16, 16), box))
        self.assertFalse(_seg_hits((0, 0), (40, 0), box))
        self.assertFalse(_seg_hits((35, 0), (35, 40), box))
        self.assertTrue(_seg_hits((0, 0), (40, 40), box))


if __name__ == "__main__":
    unittest.main()
