"""0.16.41 (point 94 of the list): the project as tables of CFIHOS 2.0, by name only — the tag register, the line list, the property
values and a report of what has no CFIHOS name. No code, definition or picklist of the CFIHOS reference data library may be in the
repository (it is All Rights Reserved): a test reads every text file for a code. Built from nothing, so it runs in the public tree too."""
import csv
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
from openpnid import cfihos_export as cfx   # noqa: E402
from openpnid import ops   # noqa: E402

PUMP = [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "discharge", "direction": "out"}]
TANK = [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in"}, {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out"}]


class CfihosExport(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-cfihos-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "CFIHOS", cwd=self.tmp)
        self.cmd("init")
        self.ok("units_add", {"cells": [{"code": "30", "name": "Drying"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]})
        eq = self.ok("equipment_add", {"unit": "30010", "name": "Feed tank"})["data"]["id"]
        self.t = {n: self.ok("item_add", {"equipment": eq, "class": c, "name": n})["data"]["tag"]
                  for c, n in (("TK", "Tank"), ("PU", "Pump"), ("MO", "Motor"), ("SEP", "Separator"))}
        f = self.root / "03_schematics" / "pfd" / "pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8"))
        for s in pfd["equipment"][0]["sub"]:
            if s["class"] == "TK":
                s["components"], s["attrs"] = json.loads(json.dumps(TANK)), {"design_pressure": [3, "bar(g)"], "volume_total": [5, "m3"],
                                                                            "maker": "Acme Tanks", "head": [12, "m"]}
                s["tag_client"] = "T-101"
            elif s["class"] == "PU":
                s["components"], s["attrs"] = json.loads(json.dumps(PUMP)), {"pump_type": "centrifugal", "design_temperature": [90, "°C"]}
            elif s["class"] == "MO":
                s["drives"] = self.t["Pump"]
                s["attrs"] = {"power": [5.5, "kW"]}
        f.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pfd/pfd_model.json", "--prune")
        self.ok("connect", {"from": f"{self.t['Tank']}:N2", "to": f"{self.t['Pump']}:N1"})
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

    def table(self, name):
        with (self.root / "04_lists" / "cfihos" / name).open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    def test_the_four_files_with_the_columns_of_the_specification(self):
        r = self.ok("cfihos_export", {})["data"]
        self.assertEqual(sorted(cfx.FILES.values()), sorted(Path(f).name for f in r["files"]))
        with (self.root / "04_lists" / "cfihos" / cfx.FILES["register"]).open(encoding="utf-8") as f:
            self.assertEqual(list(cfx.REGISTER), next(csv.reader(f)))
        self.assertEqual(4, r["tags"])
        self.assertEqual(1, r["lines"])

    def test_the_register(self):
        self.ok("cfihos_export", {})
        reg = {row["tag name"]: row for row in self.table(cfx.FILES["register"])}
        tank, pump, motor, sep = (reg[self.t[n]] for n in ("Tank", "Pump", "Motor", "Separator"))
        self.assertEqual(("15P-DRY", "30", "30010"), (tank["plant code"], tank["area code"], tank["process unit code"]))
        self.assertEqual("tank", tank["tag class name"])
        self.assertEqual("Acme Tanks", tank["manufacturer company name"])
        self.assertEqual("centrifugal pump", pump["tag class name"])
        self.assertEqual("electric motor", motor["tag class name"])
        self.assertEqual(self.t["Pump"], motor["parent tag name"])          # a driver belongs to what it drives
        self.assertEqual("", sep["tag class name"])                         # no safe CFIHOS name: left empty, never invented

    def test_the_values_with_a_cfihos_name_only(self):
        self.ok("cfihos_export", {})
        vals = {(v["tag name"], v["property name"]): (v["property value"], v["unit of measure"]) for v in self.table(cfx.FILES["values"])}
        self.assertEqual(("3", "bar(g)"), vals[(self.t["Tank"], "upper limit design pressure")])
        self.assertEqual(("5", "m3"), vals[(self.t["Tank"], "nominal tank capacity")])
        self.assertEqual(("90", "°C"), vals[(self.t["Pump"], "upper limit design temperature")])
        self.assertEqual(("5.5", "kW"), vals[(self.t["Motor"], "rated output power")])
        self.assertFalse([k for k in vals if k[1] in ("head", "pump_type", "maker")])

    def test_the_line_list(self):
        self.ok("cfihos_export", {})
        (line,) = self.table(cfx.FILES["lines"])
        self.assertEqual((self.t["Tank"], self.t["Pump"], "pipe"), (line["from tag name"], line["to tag name"], line["tag class name"]))
        self.assertTrue(line["tag name"])

    def test_the_report_counts_what_has_no_name(self):
        out = self.cmd("cfihos")
        self.assertIn("04_lists/cfihos/master_tag_equipment_register.csv", out)
        rep = (self.root / "04_lists" / "cfihos" / cfx.FILES["report"]).read_text(encoding="utf-8")
        self.assertIn("SEP: 1", rep)
        self.assertIn("head: 1", rep)
        self.assertNotIn("pump_type", rep)                                  # it gave the class
        self.assertIn("not confirmed", rep)
        self.assertNotIn("compliant", rep.lower())

    def test_the_client_tags(self):
        piping = json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))
        piping["lines"][0]["line_client"] = "2\"-PROD-001"
        (self.root / "03_schematics" / "pid" / "piping_model.json").write_text(json.dumps(piping, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.cmd("load", "03_schematics/pid/piping_model.json")
        r = self.ok("cfihos_export", {})["data"]
        self.assertEqual(2, r["aliases"])
        rows = self.table(cfx.FILES["aliases"])
        self.assertEqual(list(cfx.ALIASES), list(rows[0]))
        got = {row["client tag name"]: row["tag name"] for row in rows}
        self.assertEqual(self.t["Tank"], got["T-101"])
        self.assertIn('2"-PROD-001', got)
        self.assertIn("2 client tag(s)", (self.root / "04_lists" / "cfihos" / cfx.FILES["report"]).read_text(encoding="utf-8"))

    def test_another_folder(self):
        out = self.tmp / "out"
        self.cmd("cfihos", "--out", str(out))
        self.assertTrue((out / cfx.FILES["register"]).is_file())


class NoLibraryCodes(unittest.TestCase):
    def test_no_cfihos_code_in_the_repository(self):
        pat = re.compile(r"CFIHOS-\d{4,}")
        bad = []
        for base in ("openpnid", "docs", "tests", "gen"):
            for f in (REPO / base).rglob("*"):
                if f.is_file() and f.suffix in (".py", ".json", ".md", ".csv", ".txt", ".po", ".pot") and pat.search(f.read_text(encoding="utf-8", errors="ignore")):
                    bad.append(f.relative_to(REPO).as_posix())
        self.assertEqual([], bad)


if __name__ == "__main__":
    unittest.main()
