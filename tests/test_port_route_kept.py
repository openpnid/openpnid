"""0.16.30 (issue #26): the route drawn by hand of a line between a port of an instance of a typical and an object of the sheet outside
the block is kept at every Generate. Up to 0.16.29 _kept_edge compared the shifts of the two ends exactly: the port moved by the rounding
of the block offset (written with one decimal in the drawing, a few hundredths of a pixel), the tee by nothing, and the waypoints were
dropped. Now shifts within SHIFT_TOLERANCE are the same shift, and a shift below it is no shift. Built from nothing (public tree)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
from openpnid import ops   # noqa: E402

NZ = (("inlet", "in"), ("outlet", "out"))
PU = (("suction", "in"), ("discharge", "out"))


def nozzles(roles):
    return [{"name": f"N{i + 1}", "kind": "nozzle", "role": r, "direction": d} for i, (r, d) in enumerate(roles)]


class PortRouteKept(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-portroute-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Port route", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        for c, n in (("TK", "Tank"), ("PU", "Pump")):
            self.ok("item_add", {"equipment": eq, "class": c, "name": n})
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        for s in pfd["equipment"][0]["sub"]:
            s["components"] = nozzles(NZ if s["class"] == "TK" else PU)
        pfd["typicals"] = [{"code": "EVAP_STAGE", "name": "Stage", "ports": [{"code": "FEED", "name": "Feed", "kind": "process", "direction": "in"}],
                            "sub": [{"class": "TK", "role": "vessel", "name": "Vessel {n}", "components": nozzles(NZ)},
                                    {"class": "PU", "role": "pump", "name": "Pump {n}", "components": nozzles(PU)}]}]
        pfd["equipment"].append({"unit": "30010", "name": "Stage 1", "typical": "EVAP_STAGE", "n": 1})
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        self.inst = next(e for e in json.loads(f.read_text(encoding="utf-8"))["equipment"] if e.get("typical"))["id"]
        self.ok("connect", {"from": "EVAP_STAGE.vessel:N2", "to": "EVAP_STAGE.pump:N1"})          # inside the typical
        self.ok("connect", {"from": "30010TK001:N2", "to": "30010PU001:N1"})
        self.ok("connect", {"from": "30010TK001:N2", "to": f"{self.inst}:FEED"})                  # a tee, its branch to the port
        self.ok("sheets_edit", {"moves": [{"equipment": eq, "to": f"inst-{self.inst}"}]})         # the tank on the sheet of the stage
        self.generate()
        self.drawing = next((self.root / "03_schematics" / "pid").glob("*.drawio"))
        # the typical page as draw.io may save it: positions with decimals, so the offset of the block has more than one decimal
        # (it is written in the drawing with one): the port of the instance then moves by a few hundredths at every Generate
        tree = ET.parse(self.drawing)
        typ = next(d for d in tree.getroot().iter("diagram") if d.get("id") == "typ-EVAP_STAGE")
        for o in typ.iter("object"):
            g = o.find("mxCell/mxGeometry")
            if (o.get("id") or "").startswith("t:EVAP_STAGE:") and g is not None and o.find("mxCell").get("vertex") == "1":
                g.set("x", f"{float(g.get('x', 0)) + 0.37:.2f}")
                g.set("y", f"{float(g.get('y', 0)) + 0.21:.2f}")
        tree.write(self.drawing, encoding="utf-8", xml_declaration=True)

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

    def generate(self):
        self.ok("generate", {"what": "pid"})

    def edge(self, page_id, end):
        """(tree, edge cell) of the edge of the page that has `end` as source or target."""
        from openpnid.pid.pid_drawio import diagram_root
        tree = ET.parse(self.drawing)
        page = next(d for d in tree.getroot().iter("diagram") if d.get("id") == page_id)
        diagram_root(page)
        return tree, next(c for c in page.iter("mxCell") if c.get("edge") == "1" and end in (c.get("source"), c.get("target")))

    def points(self, page_id, end):
        g = self.edge(page_id, end)[1].find("mxGeometry")
        return [(float(p.get("x")), float(p.get("y"))) for p in g.findall("./Array[@as='points']/mxPoint")] if g is not None else []

    def add_point(self, page_id, end, x, y):
        tree, cell = self.edge(page_id, end)
        g = cell.find("mxGeometry")
        for old in g.findall("./Array[@as='points']"):                  # 0.17.3: the way the first layout gave it
            g.remove(old)
        ET.SubElement(ET.SubElement(g, "Array", **{"as": "points"}), "mxPoint", x=str(x), y=str(y))
        tree.write(self.drawing, encoding="utf-8", xml_declaration=True)

    def blocks(self, text):
        tree = ET.parse(self.drawing)
        page = next(d for d in tree.getroot().iter("diagram") if d.get("id") == f"inst-{self.inst}")
        from openpnid.pid.pid_drawio import diagram_root
        diagram_root(page)
        cell0 = page.find("./mxGraphModel/root/object[@id='0']")
        old = cell0.get("p15_blocks")
        if text is not None:
            cell0.set("p15_blocks", text)
            tree.write(self.drawing, encoding="utf-8", xml_declaration=True)
        return old

    def test_1_the_route_at_the_port_stays_after_two_generates(self):
        port = f"i:{self.inst}:port:FEED"
        self.add_point(f"inst-{self.inst}", port, 400, 300)
        for _ in range(2):
            self.generate()
            self.assertEqual([(400.0, 300.0)], self.points(f"inst-{self.inst}", port))

    def test_2_one_end_really_moved_drops_the_route(self):
        port = f"i:{self.inst}:port:FEED"
        self.generate()                                                 # the drawing with the decimals of the block offset
        self.add_point(f"inst-{self.inst}", port, 400, 300)
        old = self.blocks(None)
        eid, xy = old.split(":")
        dx, dy = (float(v) for v in xy.split(","))
        self.blocks(f"{eid}:{dx + 50:.1f},{dy:.1f}")                    # the block was 50 px away: the port moves 50 px, the tee does not
        self.generate()
        self.assertEqual([], self.points(f"inst-{self.inst}", port))

    def test_3_both_ends_moved_alike_carry_the_route(self):
        inside = "t:EVAP_STAGE:pump:N1"
        self.add_point("typ-EVAP_STAGE", inside, 500, 200)
        self.generate()
        dx, dy = (float(v) for v in self.blocks(None).split(":")[1].split(","))
        got = self.points(f"inst-{self.inst}", f"i:{self.inst}:pump:N1")
        self.assertEqual(1, len(got))
        self.assertAlmostEqual(500 + dx, got[0][0], delta=0.5)          # the line inside the block follows it, with its waypoint
        self.assertAlmostEqual(200 + dy, got[0][1], delta=0.5)


if __name__ == "__main__":
    unittest.main()
