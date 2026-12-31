"""0.13.22: the tutorial of the help (help/en/18-worked-example.md) is built here from an empty project, through the dashboard
forms and buttons, in the order of the chapter. The outputs the chapter quotes are asserted: when one of them changes, this test
fails and the chapter is corrected with it — a tutorial that no longer matches the program is worse than none."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO, Project, Web, forms   # noqa: E402
from support import form_fields as _form_fields   # noqa: E402


def form_fields(body: str, action: str) -> list:
    """As test_removal.form_fields, with what a browser posts for a ticked checkbox that has no value: 'on'."""
    ticked = set(re.findall(r"<input type='checkbox'[^>]*name='([^']+)'[^>]*checked", body))
    return [[k, "on" if k in ticked and v == "" else v] for k, v in _form_fields(body, action)]


class WorkedExample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-worked-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        r = subprocess.run([sys.executable, "-m", "openpnid", "new", "dry", "--code", "15P-DRY", "--name", "Drying demo", "--client", "Demo client"],
                           cwd=cls.tmp, env=env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, r.stdout + r.stderr
        cls.p = Project(cls.tmp / "dry", with_db=True)
        cls.p.cli("init")
        cls.web = Web(cls.p)
        cls.said: dict[str, str] = {}            # what the dashboard answered at each step
        cls.build()

    @classmethod
    def tearDownClass(cls):
        cls.web.close()
        cls.p.cleanup()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # ------------------------------------------------------------------------------------------------ a browser
    @classmethod
    def page(cls, path: str) -> str:
        status, _h, body = cls.web.get(path)
        assert status == 200, (path, status)
        return body

    @classmethod
    def text(cls, path: str) -> str:
        body = cls.page(path)
        body = re.sub(r"<[^>]+>", " ", body[body.find("<main>"):])
        return re.sub(r"\s+", " ", body.replace("&#x27;", "'").replace("&amp;", "&").replace("&gt;", ">"))

    @classmethod
    def save(cls, path: str, values: dict, load: bool = False) -> str:
        """Open the form, fill the fields named in `values`, press Save (or Save and Load). Returns the page that follows."""
        action = path.split("?")[0]
        fields = form_fields(cls.page(path), action)
        names = {k for k, _v in fields}
        out = [(k, values.get(k, v)) for k, v in fields] + [(k, v) for k, v in values.items() if k not in names]
        status, headers, body = cls.web.post(action, out + ([("_load", "1")] if load else []))
        assert status == 303, (path, status, re.sub(r"<[^>]+>", " ", body[body.find("<main>"):])[:400])
        return unquote(headers.get("Location", "")).replace(f"/p/{cls.web.code}", "")

    @classmethod
    def load(cls, key: str, back: str) -> str:
        cls.web.post(f"/run/load_{key}", {"back": back})
        return cls.text(back)

    @classmethod
    def connect(cls, start: str, other: str, values: dict, inline: str = "") -> None:
        """Connect on a nozzle, the click on the other end, the form of the line, Save and Load, then '+ in-line object…'."""
        ends = forms(cls.page(f"/connect?from={start}"), "/connections/connect")
        _s, headers, _b = cls.web.post("/connections/connect", next(e for e in ends if other in (e["from"], e["to"])))
        line = unquote(headers.get("Location", "")).replace(f"/p/{cls.web.code}", "")
        cls.said[f"line {start}"] = cls.text(line)
        cls.save(line, values, load=True)
        if inline:
            cands = forms(cls.page(line), "/connections/inline")
            cls.web.post("/connections/inline", next(c for c in cands if c["tag"] == inline))

    # ------------------------------------------------------------------------------------------- the chapter
    @classmethod
    def build(cls):
        s = cls.said
        # 2. the units
        cls.save("/model/bfd/cells/new", {"code": "30", "name": "Drying"})
        for code, name in (("010", "Feed"), ("020", "Evaporation")):
            cls.save("/model/bfd/units/new", {"cell": "30", "code": code, "name": name})
        for code, name, direction in (("BL-RAW", "Raw material", "in"), ("BL-PROD", "Product", "out"), ("BL-VAP", "Vapour", "out")):
            cls.save("/model/bfd/terminals/new", {"code": code, "name": name, "kind": "process", "direction": direction})
        for number, name, frm, to in (("1", "Raw material", "BL-RAW", "010"), ("2", "Feed to evaporation", "010", "020"),
                                      ("3", "Product", "020", "BL-PROD"), ("4", "Vapour", "020", "BL-VAP")):
            cls.save("/model/bfd/streams/new", {"number": number, "name": name, "kind": "process", "from": frm, "to": to})
        s["bfd"] = cls.load("bfd", "/model/bfd/streams")
        # 3. the equipment and the tagged items
        cls.save("/model/pfd/utilities/new", {"code": "STEAM", "name": "Steam 6 bar", "uom": "kg/h"})
        s["eq1"] = cls.text(cls.save("/model/pfd/equipment/new", {"unit": "30010", "name": "Feed tank"}, load=True))
        s["eq2"] = cls.text(cls.save("/model/pfd/equipment/new", {"unit": "30020", "name": "Evaporator"}, load=True))
        nozzles = {}
        for i, (name, role, direction, description) in enumerate((("N3", "level_switch_high", "", ""), ("N4", "temperature_probe", "", ""),
                                                                   ("N5", "inlet", "in", "Heating steam")), start=2):
            nozzles.update({f"c.{i}.name": name, f"c.{i}.kind": "nozzle", f"c.{i}.role": role, f"c.{i}.direction": direction, f"c.{i}.description": description})
        s["tank"] = cls.text(cls.save("/model/pfd/equipment/0/sub/new?class=TK", dict(nozzles, name="Feed tank"), load=True))
        for cls_code, name, extra in (("PU", "Feed pump", {}), ("MO", "Feed pump motor", {"drives": "Feed pump"}), ("XV", "Feed valve", {}),
                                      ("TV", "Heating valve", {}), ("LS", "High level feed tank", {"a.0.value": "high"}),
                                      ("TT", "Feed tank temperature", {}),
                                      ("LOOP", "Feed tank temperature control", {"pv": "Feed tank temperature", "outputs": '"Heating valve"'})):
            cls.save(f"/model/pfd/equipment/0/sub/new?class={cls_code}", dict(extra, name=name))
        cls.save("/model/pfd/equipment/1/sub/new?class=EV", {"name": "Evaporator"})
        s["pfd"] = cls.load("pfd", "/model/pfd/equipment/0/sub")
        tank = "/model/pfd/equipment/0/sub/0/edit"
        for nozzle, tag in (("N3", "30010LS001"), ("N4", "30010TT001")):
            cands = forms(cls.page(f"/connect?from=30010TK001:{nozzle}&mount=1&back={tank}"), "/connections/mount")
            cls.web.post("/connections/mount", next(c for c in cands if c["item"] == tag))
        s["mounted"] = cls.text(tank)
        # 4. the PFD streams
        for number, name, fluid, frm, to in (("11", "Raw material to feed tank", "Raw material", "BL-RAW", "1"), ("12", "Feed to evaporator", "Raw material", "1", "2"),
                                             ("13", "Product", "Product", "2", "BL-PROD"), ("14", "Vapour", "Water vapour", "2", "BL-VAP")):
            cls.save("/model/pfd/streams/new", {"number": number, "name": name, "fluid": fluid, "from": frm, "to": to})
        s["streams"] = cls.load("pfd", "/model/pfd/streams")
        # 5. the balance
        cls.save("/model/bal/cases/new", {"code": "NOM", "name": "Nominal"})
        for code, name in (("WATER", "Water"), ("SOLIDS", "Solids")):
            cls.save("/model/bal/substances/new", {"code": code, "name": name})
        fields = dict(form_fields(cls.page("/balance"), "/balance"))
        for k, (flow, temp, water, solids, source) in {"11": (100, 20, .6, .4, "BOD"), "12": (100, 60, .6, .4, "assumption"),
                                                       "13": (50, 70, .2, .8, "assumption"), "14": (50, 70, 1, 0, "assumption")}.items():
            fields.update({f"v.{k}.mass_flow": str(flow), f"v.{k}.temperature": str(temp), f"src.{k}": source,
                           f"x.{k}.WATER": str(water), f"x.{k}.SOLIDS": str(solids), f"xsrc.{k}": source})
        fields.update({"u.1.STEAM": "6", "usrc.1": "assumption", "u.2.STEAM": "60", "usrc.2": "assumption"})
        cls.web.post("/balance", fields)
        s["bal"] = cls.load("bal", "/balance")
        # 6. control, 7. the interlock
        cls.save("/model/ctrl/states/new", {"code": "RUN", "name": "Running"})
        for eq in ("1", "2"):
            cls.save("/model/ctrl/equipment_states/new", {"equipment": eq, "states": "RUN"})
        for tag, value, uom in (("30010PU001", "1", "ONOFF"), ("30010XV001", "1", "ONOFF"), ("30010TIC001", "60", "°C")):
            cls.save("/model/ctrl/setpoints/new", {"tag": tag, "state": "RUN", "value": value, "uom": uom})
        for tag, kind, value, uom in (("30010TT001", "H", "70", "°C"), ("30010TT001", "HH", "80", "°C"), ("30010LS001", "H", "", "")):
            cls.save("/model/ctrl/alarms/new", {"tag": tag, "state": "RUN", "type": kind, "value": value, "uom": uom})
        cls.save("/model/ctrl/interlocks/new", {"code": "IL-XV-FEED", "target": "30010XV001", "kind": "interlock",
                                                "logic": "NOT 30010LS001 AND NOT 30010TT001.HH",
                                                "description": "Close the feed valve on high level or very high temperature"})
        s["ctrl"] = cls.load("ctrl", "/model/ctrl")
        # 8. the lines
        settings = dict(form_fields(cls.page("/settings"), "/settings/save"))          # 0.14.3: the tab Settings of the dashboard
        settings["lines.master_case"] = "NOM"
        cls.web.post("/settings/save", settings)
        cls.web.post("/model/piping/import-classes", [("codes", "A1"), ("codes", "B1")])
        s["classes"] = cls.load("piping", "/model/piping")
        cls.connect("30010TK001:N1", "BL-RAW", {"service": "PROD", "pipe_class": "A1", "dn": "50", "stream": "11"}, inline="30010XV001")
        cls.connect("30010TK001:N2", "30010PU001:N1", {"service": "PROD", "pipe_class": "A1", "dn": "50", "stream": "12"})
        cls.connect("30010PU001:N2", "30020EV001:N1", {"service": "PROD", "pipe_class": "A1", "dn": "40", "stream": "12"})
        cls.connect("30020EV001:N2", "BL-PROD", {"pipe_class": "A1", "dn": "40", "stream": "13"})
        cls.connect("30020EV001:N3", "BL-VAP", {"pipe_class": "A1", "dn": "100", "stream": "14"})
        cls.save("/model/bfd/terminals/new", {"code": "BL-STM", "name": "Steam header", "kind": "utility", "direction": "in", "utility": "STEAM", "service": "LS"}, load=True)
        cls.connect("30010TK001:N5", "BL-STM", {"pipe_class": "B1", "dn": "25"}, inline="30010TV001")
        cls.connect("30020EV001:N4", "BL-STM", {"dn": "25"})
        s["lines"] = cls.text("/model/piping/lines")
        # 9. signals and power
        cls.save("/model/bfd/terminals/new", {"code": "PLC-01", "name": "Skid PLC", "kind": "control", "direction": "bidir"})
        cls.save("/model/bfd/terminals/new", {"code": "MCC-01", "name": "Motor control centre", "kind": "electrical", "direction": "out"}, load=True)
        for frm, to, kind in (("30010TT001:SG1", "PLC-01:AI01", "4-20mA"), ("30010LS001:SG1", "PLC-01:DI01", "24 VDC"), ("30010MO001:EL1", "MCC-01:F01", "400V 3ph")):
            cls.web.post("/connections/connect", {"from": frm, "to": to, "service": kind})
        s["signals"] = cls.load("ctrl", "/connections")
        # 10. the team
        for code, name, initials in (("fm", "Filippo Marcuzzi", "FM"), ("ab", "Anna Bianchi", "AB")):
            cls.save("/model/team/users/new", {"code": code, "name": name, "initials": initials})
        cls.save("/model/team/rasci/new", {"deliverable": "pid", "R": "fm", "A": "fm", "C": "ab"})
        s["team"] = cls.load("team", "/model/team")

    # ------------------------------------------------------------------------------------------------- what it says
    def test_the_loads_say_what_the_chapter_quotes(self):
        s = self.said
        self.assertIn("Load BFD model: OK Loaded BFD: 1 cells, 2 units, 3 terminals, 4 streams", s["bfd"])
        self.assertIn("Loaded PFD: 1 utilities, 1 equipment New equipment ids (written back to the model file): 1 Feed tank", s["eq1"])
        self.assertIn("New equipment ids (written back to the model file): 2 Evaporator", s["eq2"])
        self.assertIn("New tags assigned: 30010TK001", s["tank"])
        self.assertIn("Loaded PFD: 1 utilities, 2 equipment, 9 sub_equipment, 1 loops New tags assigned: 30010PU001, 30010MO001, 30010XV001, "
                      "30010TV001, 30010LS001, 30010TT001, 30010TIC001, 30020EV001", s["pfd"])
        self.assertIn("Carries: 30010LS001 High level feed tank on N3", s["mounted"])
        self.assertIn("Loaded PFD: 1 utilities, 2 equipment, 9 sub_equipment, 1 loops, 2 mounted, 4 streams", s["streams"])
        self.assertIn("Loaded BAL: 1 cases, 2 substances, 8 stream_values, 8 compositions, 2 consumptions", s["bal"])
        self.assertIn("Loaded CTRL: 1 states, 2 equipment_states, 3 setpoints, 3 alarms, 1 interlocks", s["ctrl"])
        self.assertIn("Loaded PIPING: 2 pipe_classes", s["classes"])
        self.assertIn("line BL-RAW → 30010TK001:N1 created", s["line 30010TK001:N1"])
        self.assertIn("New line numbers (written back to the model file): 0001", s["line 30010TK001:N1"])
        self.assertIn("line 30020EV001:N2 → BL-PROD created (PROD)", s["line 30020EV001:N2"])           # the service of the role is proposed
        self.assertIn("tee 30010TEE001 inserted on line 0006; line 30010TEE001:N3 → 30020EV001:N4 created (LS)", s["line 30020EV001:N4"])
        self.assertIn("Loaded CTRL: 1 states, 2 equipment_states, 3 setpoints, 3 alarms, 1 interlocks, 3 connections", s["signals"])
        self.assertIn("Loaded TEAM: 2 users, 3 rasci", s["team"])

    def test_the_lines(self):
        lines = [(ln["number"], ln["from"], ln["to"], ln.get("service"), ln.get("pipe_class"), ln.get("inline")) for ln in self.p.model("piping")["lines"]]
        self.assertEqual(sorted(lines), [
            (1, "BL-RAW", "30010TK001:N1", "PROD", "A1", ["30010XV001"]), (2, "30010TK001:N2", "30010PU001:N1", "PROD", "A1", None),
            (3, "30010PU001:N2", "30020EV001:N1", "PROD", "A1", None), (4, "30020EV001:N2", "BL-PROD", "PROD", "A1", None),
            (5, "30020EV001:N3", "BL-VAP", "PV", "A1", None), (6, "30010TEE001:N2", "30010TK001:N5", "LS", "B1", ["30010TV001"]),
            (7, "BL-STM", "30010TEE001:N1", "LS", "B1", None), (8, "30010TEE001:N3", "30020EV001:N4", "LS", "B1", None)])

    def test_check_and_the_outputs(self):
        check = self.p.cli("check").stdout
        warns = [w.strip() for w in check.splitlines() if "warn:" in w]
        expected = ["! warn: terminal BL-STM is not connected",
                    "! warn: 2 object(s) commanded by a loop or an interlock without a control signal (they miss from the I/O list): 30010TV001, 30010XV001",
                    "! warn: 1 motor(s) started direct on line without a start command (their machine has ON/OFF setpoints; it misses from the I/O list): 30010MO001",
                    "! warn: 8 balance value(s) are assumptions",
                    "! warn: 3 interlockable object(s) without any interlock (30010PU001, 30010TIC001, 30010TV001)", "! warn: 8 line(s) with missing data (0001: design_pressure"]
        self.assertEqual(len(warns), len(expected), check)
        for warn, start in zip(warns, expected):
            self.assertTrue(warn.startswith(start), check)
        self.assertIn("OK — warnings only", check)
        out = self.p.cli("pid", "--no-export").stdout
        self.assertIn("15P-DRY-PID-001.drawio — 4 page(s), layout kept for 0 objects, 10 placed automatically", out)
        self.assertIn("2 mounted object(s) joined to what carries them", out)
        self.assertIn("layout kept for 10 objects, 0 placed automatically", self.p.cli("pid", "--no-export").stdout)
        self.assertIn("STEAM      kg/h          66.0      66.0  NOM", self.p.cli("utilities", "--detail").stdout)
        lines = self.p.cli("lines").stdout
        self.assertRegex(lines, r"0002 +0002 +PROD +50 A1 +30010TK001:N2 +30010PU001:N1 +100 +60")
        self.assertRegex(lines, r"0008 +0006 +LS +25 B1 +30010TEE001:N3 +30020EV001:N4")
        io = self.p.cli("io").stdout
        self.assertRegex(io, r"30010TT001 +SG1 +AI +4-20mA +PLC-01:AI01 +Feed tank temperature +\[2 alarms\]")
        self.assertRegex(io, r"30010MO001 +EL1 +400V 3ph +MCC-01:F01 +Feed pump motor")
        self.assertIn("NOT 30010LS001 AND NOT 30010TT001.HH", self.p.cli("interlocks").stdout)
        self.assertIn("143 tasks", self.p.cli("gantt").stdout)
        self.assertIn("verify: OK — a database rebuilt from the model files has the same 10 tags, 2 equipment ids and 8 line numbers",
                      self.p.cli("verify").stdout)


    # 0.15.134 (prerequisite S5 of the AI operations): the examples of the guide for the AI and of the help are run on this project
    CALL_IS_WRONG = {"unknown_operation", "unknown_parameter", "missing_parameter", "wrong_type", "unknown_tag", "unknown_equipment",
                     "unknown_unit", "unknown_class", "unknown_attribute", "bad_option", "unknown_role", "unknown_line"}

    def test_the_examples_of_the_guide_and_the_help_run(self):
        """Every `openpnid do …` with real values written in the guide for the AI, the help and TOUR_AI.md is run here with --preview
        as an AI: it answers ok, or a refusal that says something of the project (the line is there already…), never one that
        says the example is written wrong (an operation, a parameter, a tag, an attribute that does not exist)."""
        import json
        import shlex
        sources = [REPO / "docs" / "AI_GUIDE.md", REPO / "TOUR_AI.md"] + sorted((REPO / "openpnid" / "help" / "en").glob("*.md"))
        found = {}
        for f in sources:
            for m in re.finditer(r"openpnid do ([a-z_]+(?:[^`\n|;]*))", f.read_text(encoding="utf-8")):
                text = m[1].strip().replace("ai:<your name>", "ai:test")
                if "…" in text or "<" in text or "[" in text or "$(" in text:
                    continue                      # a pattern, not an example
                found.setdefault(text, f.name)
        self.assertGreaterEqual(len(found), 4, found)
        for text, where in sorted(found.items()):
            args = [a for a in shlex.split(text) if a != "--preview"]
            if "--actor" in args:
                i = args.index("--actor")
                del args[i:i + 2]
            r = self.p.cli("do", *args, "--preview", "--actor", "ai:test", ok=False)
            try:
                res = json.loads(r.stdout)
            except ValueError:
                self.fail(f"{where}: openpnid do {text} → {r.stdout[-300:]} {r.stderr[-300:]}")
            code = (res.get("error") or {}).get("code")
            self.assertNotIn(code, self.CALL_IS_WRONG, f"{where}: openpnid do {text} → {res.get('error')}")


    def test_what_a_row_of_the_control_model_can_name(self):
        """0.15.134 (prerequisite S2): ops.read.control_targets — the lists of the control forms, by flag of the behaviour."""
        from openpnid.db import ProjectDB
        from openpnid.ops.read import control_targets
        db = ProjectDB(self.p.root)
        try:
            every = [r["target"] for r in control_targets(db)]
            setpoint = [r["target"] for r in control_targets(db, "has_setpoint")]
            alarm = [r["target"] for r in control_targets(db, "has_alarm")]
            self.assertEqual(every, [r["target"] for r in control_targets(db, "no_such_flag")])
        finally:
            db.con.close()
        self.assertIn("30010PU001", every)
        self.assertIn("30010TT001", every)
        self.assertLess(set(setpoint), set(every))
        self.assertIn("30010TIC001", setpoint)
        self.assertNotIn("30010TT001", setpoint)
        self.assertIn("30010TT001", alarm)

    def test_dexpi_2_export(self):
        """0.15.135: the tutorial written as DEXPI 2.0.1 (whole plant) and read again by the DEXPI import."""
        import json
        from xml.etree import ElementTree as ET
        from openpnid import dexpi2_export as dx2
        from openpnid import dexpi_import as di
        out = self.p.cli("dexpi", "--format", "2.0", "--plant").stdout
        self.assertNotIn("structural problem", out)
        f = self.p.root / "03_schematics" / "dexpi" / "15P-DRY-PLANT.dexpi2.xml"
        self.assertEqual([], dx2.check(ET.parse(f).getroot()))
        cat = json.loads((REPO / "openpnid" / "equipment_catalog.json").read_text(encoding="utf-8"))
        back = di.read(f, cat)
        self.assertEqual({"30010TK001": "TK", "30010PU001": "PU", "30020EV001": "EV"}, {e["tag"]: e["class"] for e in back.equipment if e["tag"] != "30010MO001"})
        self.assertEqual({"30010XV001": "XV", "30010TV001": "TV"}, {i["tag"]: i["class"] for i in back.inline if i["class"] in ("XV", "TV")})
        self.assertTrue({"30010TT001", "30010TIC001", "30010LS001"} <= {i["tag"] for i in back.instruments})
        self.assertIn("loop 30010TIC001: 30010TT001, 30010TIC001 → 30010TV001", " ".join(back.notes))
        self.assertEqual(8, len(back.lines))


    def test_the_model_files_fit_their_schemas(self):
        """0.15.134 (prerequisite S7): the files of the tutorial, written by the dashboard, fit docs/schemas (made from the forms)."""
        import json
        from openpnid.db import ProjectDB
        from openpnid.model_schemas import FILES, schemas, validate
        db = ProjectDB(self.p.root)
        try:
            paths = {key: db.model_path(key) for key in FILES}
        finally:
            db.con.close()
        sch = schemas()
        seen = 0
        for key, path in paths.items():
            if not path.exists():
                continue
            seen += 1
            self.assertEqual([], validate(json.loads(path.read_text(encoding="utf-8")), sch[FILES[key]]), path.name)
        self.assertGreaterEqual(seen, 5)


    def test_every_finding_has_its_code(self):
        """0.16.5 (D11): the findings of the Check carry a stable code 'area.what' (openpnid/check_codes.json)."""
        from openpnid import ops
        chk = ops.run(self.p.root, "check", {}, actor="engineer")
        found = chk["data"]["issues"]
        self.assertTrue(found)
        self.assertEqual([], [i["message"] for i in found if not i["code"]])
        self.assertTrue(all(i["code"].split(".")[0] and i["code"] == i["code"].lower() for i in found))


if __name__ == "__main__":
    unittest.main()
