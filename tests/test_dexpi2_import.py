"""0.15.106: the import of DEXPI 2.0.1 files (root <Model>, the classes of data.dexpi.org/models/2.0.1) into the same proposal as a
DEXPI 1.3 Proteus file — read, applied to a new 15P-DRY project, loaded. The small file tests/dexpi2/drying_demo.dexpi.xml is ours,
so this runs in the public tree too. OPENPNID_DEXPI2_CASES=<folder> reads every *.dexpi.xml under it (for example the example
outputs of AI-PID-Generator) and, where a model.json sits next to their folder, measures what was found against it;
OPENPNID_DEXPI2_XSD=<DEXPI_XML_Schema.xsd> validates the files first (needs lxml)."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402

from openpnid import dexpi_import as di   # noqa: E402
from openpnid import dexpi2_import as d2   # noqa: E402
from openpnid import ops   # noqa: E402

SMALL = Path(__file__).resolve().parent / "dexpi2" / "drying_demo.dexpi.xml"
CATALOG = json.loads((REPO / "openpnid" / "equipment_catalog.json").read_text(encoding="utf-8"))


class ReadDexpi2(unittest.TestCase):
    def test_the_small_file(self):
        p = di.read(SMALL, CATALOG)
        self.assertEqual(p.dexpi_version, "2.0.1")
        self.assertEqual({e["tag"]: e["class"] for e in p.equipment}, {"TK-001": "TK", "P-001": "PU", "DY-001": "DY"})
        self.assertEqual(next(e for e in p.equipment if e["tag"] == "TK-001")["name"], "Feed tank")      # the description to its first ';'
        pump = next(e for e in p.equipment if e["tag"] == "P-001")
        self.assertEqual([(n["name"], n["dn"], n["direction"]) for n in pump["nozzles"]], [("suction", 50, "in"), ("discharge", 40, "out")])
        by_cls = {i["class"]: i for i in p.inline}
        self.assertEqual(sorted(by_cls), ["CV", "FV", "HV", "RED", "TEE"])          # the flange is passed through, not an object
        self.assertEqual((by_cls["FV"]["tag"], by_cls["FV"]["attrs"]["fail_position"][0], by_cls["FV"]["attrs"]["valve_type"][0]),
                         ("FV-101", "FC (fail close)", "globe"))
        self.assertEqual(by_cls["HV"]["attrs"]["valve_type"][0], "ball")
        self.assertEqual(sorted(i["tag"] for i in p.instruments), ["FIC-101", "FT-101", "LSLL-102"])
        self.assertEqual(next(i for i in p.instruments if i["tag"] == "FIC-101")["class"], "LOOP")
        self.assertEqual(sorted(t["direction"] for t in p.terminals), ["in", "out"])             # the pair between the sheets is gone
        self.assertEqual(len(p.lines), 6)
        through = next(ln for ln in p.lines if ln["comps"] == ["SwingCheckValve_003_1", "GlobeValve_FV_101"])
        self.assertEqual((through["from"][0], through["dn"], through["pipe_class"], through["number"]),
                         ("ProcessNozzle_P_001_discharge", 40, "A1", '1-1/2"-PROD-003-A1'))
        self.assertTrue(any(ln["from"][0] == "PipeTee_003_3" and ln["to"][0] == "ProcessNozzle_DY_001_N1" for ln in p.lines),
                        "the line goes on through the pair of off-page connectors to the second sheet")
        text = " ".join(p.notes)
        self.assertIn("1 pair(s) of off-page connectors", text)
        self.assertIn("loop F-101: FT-101, FIC-101 → FV-101", text)
        self.assertIn("interlock I-101: LSLL-102", text)

    def test_sizes(self):
        self.assertEqual([d2.dn_of(x) for x in ('3"', "DN50", "50", '1-1/2"', "1 1/2 in", '0.75"', "", "abc")], [80, 50, 50, 40, 40, 20, None, None])

    def test_not_dexpi(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            f = tmp / "x.xml"
            f.write_text("<Model><Import source='https://example.org/other.xml'/></Model>", encoding="utf-8")
            with self.assertRaises(ValueError) as e:
                di.read(f, CATALOG)
            self.assertIn("DEXPI 2.0", str(e.exception))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @unittest.skipUnless(os.environ.get("OPENPNID_DEXPI2_XSD"), "set OPENPNID_DEXPI2_XSD to the DEXPI 2.0.1 XML schema to validate the files")
    def test_valid_against_the_schema(self):
        from lxml import etree
        xsd = etree.XMLSchema(etree.parse(os.environ["OPENPNID_DEXPI2_XSD"]))
        files = [SMALL] + (sorted(Path(os.environ["OPENPNID_DEXPI2_CASES"]).rglob("*.dexpi.xml")) if os.environ.get("OPENPNID_DEXPI2_CASES") else [])
        for f in files:
            self.assertTrue(xsd.validate(etree.parse(str(f))), f"{f.name}: {xsd.error_log}")

    @unittest.skipUnless(os.environ.get("OPENPNID_DEXPI2_CASES"), "set OPENPNID_DEXPI2_CASES to a folder of DEXPI 2.0.1 files to read them all")
    def test_reference_cases(self):
        files = sorted(Path(os.environ["OPENPNID_DEXPI2_CASES"]).rglob("*.dexpi.xml"))
        self.assertTrue(files)
        print("", file=sys.stderr)
        for f in files:
            p = di.read(f, CATALOG)
            self.assertTrue(p.equipment and p.lines, f.name)
            key = next((m for m in (f.parent / "model.json", f.parent.parent / "model.json") if m.exists()), None)
            row = f"{f.name}: {p.summary()}"
            if key:
                m = json.loads(key.read_text(encoding="utf-8"))
                eq = {e["tag"] for e in m.get("equipment", [])}
                found = {e["tag"] for e in p.equipment}
                ins = {i["tag"] for i in m.get("instruments", [])}
                got = {i["tag"] for i in p.instruments}
                seqs = {str(ln.get("seq")) for ln in m.get("lines", [])}
                numbers = {re.search(r"-(\d{3,5})-", str(ln.get("number") or "") + "-") for ln in p.lines}
                numbers = {x[1] for x in numbers if x}
                loops = {lp["id"] for lp in m.get("loops", [])}
                said = {lp for lp in loops if f"loop {lp}:" in " ".join(p.notes)}
                row += (f" — equipment {len(eq & found)}/{len(eq)}, instruments {len(ins & got)}/{len(ins)}, line numbers {len(seqs & numbers)}/{len(seqs)}, "
                        f"loops said {len(said)}/{len(loops)}")
                self.assertEqual(eq - found, set(), f.name)
            print(row, file=sys.stderr)


class ApplyDexpi2(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-dexpi2-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cli(self, *args, cwd=None):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def test_into_a_new_project(self):
        self.cli("new", "imp", "--code", "15P-DRY", "--name", "Drying demo", cwd=self.tmp)
        self.root = self.tmp / "imp"
        self.cli("init")
        r = ops.run(self.root, "units_add", {"cells": [{"code": "30", "name": "Process"}], "units": [{"cell": "30", "code": "010", "name": "Drying"}]}, actor="engineer")
        self.assertTrue(r["ok"], r)
        ops.run(self.root, "piping_setup", {"pipe_classes": ["A1"]}, actor="engineer")
        out = self.cli("dexpi", "--import", str(SMALL), "--apply", "--unit", "30010")
        self.assertIn("6 line(s) written", out)
        self.cli("load", "03_schematics/pid/piping_model.json")
        pfd = json.loads((self.root / "03_schematics/pfd/pfd_model.json").read_text(encoding="utf-8"))
        subs = [s for e in pfd["equipment"] for s in e.get("sub", [])]
        self.assertEqual(next(s for s in subs if s.get("tag_client") == "P-001")["class"], "PU")
        fv = next(s for s in subs if s.get("tag_client") == "FV-101")
        self.assertEqual((fv["class"], fv["attrs"]["fail_position"]), ("FV", "FC (fail close)"))
        piping = json.loads((self.root / "03_schematics/pid/piping_model.json").read_text(encoding="utf-8"))
        tags = {s.get("tag_client"): s.get("tag") for s in subs}
        line = next(ln for ln in piping["lines"] if ln["from"] == f"{tags['P-001']}:discharge")
        self.assertEqual(len(line["inline"]), 2)
        self.assertEqual((line["dn"], line["pipe_class"], line["service"], line["line_client"]), (40, "A1", "PROD", '1-1/2"-PROD-003-A1'))
        self.assertIn(f"{tags['DY-001']}:N1", [ln["to"] for ln in piping["lines"]])
        lines = self.cli("lines")
        self.assertEqual(len([x for x in lines.splitlines() if re.match(r"^\d{4}\s", x)]), 6)
        # 0.15.135: written back as DEXPI 2.0.1 and read again — the same plant
        out = self.cli("dexpi", "--format", "2.0", "--plant")
        self.assertIn("15P-DRY-PLANT.dexpi2.xml", out)
        self.assertNotIn("structural problem", out)
        f = self.root / "03_schematics" / "dexpi" / "15P-DRY-PLANT.dexpi2.xml"
        from openpnid import dexpi2_export as dx2
        from xml.etree import ElementTree as ET
        self.assertEqual([], dx2.check(ET.parse(f).getroot()))
        back = di.read(f, CATALOG)
        self.assertEqual(back.dexpi_version, "2.0.1")
        self.assertEqual({e["tag"]: e["class"] for e in back.equipment}, {tags["TK-001"]: "TK", tags["P-001"]: "PU", tags["DY-001"]: "DY"})
        by_cls = {i["class"]: i for i in back.inline}
        self.assertEqual(sorted(by_cls), ["CV", "FV", "HV", "RED", "TEE"])
        self.assertEqual((by_cls["FV"]["tag"], by_cls["FV"]["attrs"]["fail_position"][0], by_cls["FV"]["attrs"]["valve_type"][0]),
                         (tags["FV-101"], "FC (fail close)", "globe"))
        self.assertEqual(by_cls["HV"]["attrs"]["valve_type"][0], "ball")
        self.assertEqual(len(back.lines), 6)
        pump_out = next(ln for ln in back.lines if ln["from"][0].endswith(f"{tags['P-001']}-discharge"))
        self.assertEqual((len(pump_out["comps"]), pump_out["dn"], pump_out["pipe_class"]), (2, 40, "A1"))
        self.assertEqual(sorted(t["direction"] for t in back.terminals), ["in", "out"])
        self.assertEqual(sorted(i["tag"] for i in back.instruments), sorted(s["tag"] for s in subs if s["class"] in CATALOG["instrument_codes"]))


if __name__ == "__main__":
    unittest.main()
