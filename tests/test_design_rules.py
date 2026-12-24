"""Point 71 of the list — the design rules: one file indexed by class (design_rules.json) on three levels like the roles (standard,
library, project), the kinds of check the program does by itself (relief before the first valve that closes, the set pressure of that
relief, an instrument on the equipment that feeds, what must not be there, a limit only when it is given, "checked?" for a person), and
"not verifiable" when a datum is missing — never a pass. The rules that were there keep their ids and their behaviour."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from openpnid import design_rules as drc   # noqa: E402
from openpnid.ops.review import Plant, run_review   # noqa: E402

OLD_IDS = {"pump-check-valve", "pump-suction-isolation", "pump-discharge-isolation", "tank-vent-drain", "tank-jacket-nozzles",
           "exchanger-vent-drain", "level-high-alarm", "pressure-high-alarm", "actuated-valve-fail-position", "tank-level-measurement",
           "inline-line-spec"}


def rule(rid, cls, **kw):
    return dict({"id": rid, "class": [cls], "severity": "warning", "enabled": True, "title": kw.pop("title", rid)}, **kw)


class TheFile(unittest.TestCase):
    def test_indexed_by_class_with_the_old_ids(self):
        data = drc.standard()
        self.assertIn("classes", data)
        rules = drc.load()
        self.assertTrue(OLD_IDS <= {r["id"] for r in rules})
        pu = {r["id"] for r in drc.for_class(rules, "PU")}
        self.assertTrue({"pump-check-valve", "pump-suction-isolation"} <= pu)
        xv = next(r for r in rules if r["id"] == "actuated-valve-fail-position")
        self.assertEqual(xv["class"], ["XV", "TV", "PV", "LV", "FV"])
        for r in rules:
            self.assertIn(r["type"], drc.TYPES, r["id"])
            self.assertIn(r.get("severity", "warning"), drc.SEVERITIES, r["id"])
            self.assertTrue(r.get("title") and r.get("why"), r["id"])
            self.assertEqual(r["origin"], "standard")


    def test_the_first_draft_rules(self):
        rules = {r["id"]: r for r in drc.load()}
        for rid in ("pd-pump-relief", "pd-pump-relief-setting", "pd-pump-no-throttling", "centrifugal-dry-run", "centrifugal-min-flow",
                    "liquid-ring-supply", "falling-film-viscosity", "falling-film-wetting", "steam-trap-evaporator", "steam-trap-jacket",
                    "vacuum-vessel-design", "exchanger-thermal-relief", "steam-trap-exchanger", "agitator-low-level"):
            self.assertTrue(rules[rid].get("draft"), rid)
        self.assertEqual(rules["pd-pump-relief"]["unless"], {"relief_valve": ["integrated"]}, "the key that was there, not a new one")
        for r in rules.values():                       # no number of ours in the standard: a limit only from the user (limit_attr)
            self.assertNotIn("max", r, r["id"])
            self.assertNotIn("min", r, r["id"])
            if r["type"] == "confirm":
                self.assertTrue(r.get("asks"), r["id"])


class ThreeLevels(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "prj"
        (self.root / "00_management").mkdir(parents=True)
        self.lib = self.tmp / "lib"
        (self.root / "project.json").write_text(json.dumps({"toolchain": {"roles_library": str(self.lib)}}), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_each_level_writes_its_differences_and_the_highest_wins_field_by_field(self):
        self.write(self.lib / drc.LIBRARY_FILE, {"classes": {"PU": {"pump-check-valve": {"severity": "info", "why": "company text"},
                                                                    "pump-gauge": {"type": "needs_mounted", "title": "no gauge", "expect": ["PI"]}}},
                                                "disable": ["tank-level-measurement"]})
        self.write(self.root / drc.PROJECT_FILE, {"classes": {"PU": {"pump-check-valve": {"severity": "error"}}}, "enable": ["tank-level-measurement"]})
        rules = {r["id"]: r for r in drc.load(self.root)}
        cv = rules["pump-check-valve"]
        self.assertEqual((cv["severity"], cv["why"], cv["origin"]), ("error", "company text", "standard"))
        self.assertEqual(cv["fields"], {"severity": "project", "why": "library"})
        self.assertEqual((rules["pump-gauge"]["origin"], rules["pump-gauge"]["class"]), ("library", ["PU"]))
        self.assertTrue(rules["tank-level-measurement"]["enabled"], "the project switches back on what the library switched off")

    def test_a_broken_level_is_said_not_fatal_and_a_new_rule_needs_its_type(self):
        (self.root / drc.PROJECT_FILE).write_text("{oops", encoding="utf-8")
        self.write(self.lib / drc.LIBRARY_FILE, {"classes": {"TK": {"no-type": {"title": "x"}}}, "disable": ["nothing-like-this"]})
        rules, problems = drc.load(self.root, with_problems=True)
        self.assertTrue(OLD_IDS <= {r["id"] for r in rules})
        self.assertEqual(len(problems), 3, problems)

    def test_the_old_project_file_is_still_read(self):
        self.write(self.root / drc.LEGACY_FILE, {"disable": ["tank-vent-drain"], "rules": [
            {"id": "pump-check-valve", "type": "along_line", "class": ["PU"], "title": "house rule", "expect": ["CV", "TEE"]}]})
        rules = {r["id"]: r for r in drc.load(self.root)}
        self.assertFalse(rules["tank-vent-drain"]["enabled"])
        self.assertEqual((rules["pump-check-valve"]["title"], rules["pump-check-valve"]["origin"]), ("house rule", "project"))
        self.assertNotIn("where", rules["pump-check-valve"], "the old file replaces a rule whole, as before")

    def test_writing_a_level(self):
        data, path = drc.read_level(self.root, None, "project")
        drc.write_level(path, drc.set_enabled(data, "tank-vent-drain", False))
        self.assertFalse({r["id"]: r for r in drc.load(self.root)}["tank-vent-drain"]["enabled"])
        data, path = drc.read_level(self.root, None, "project")
        drc.write_level(path, drc.set_enabled(data, "tank-vent-drain", True))
        self.assertTrue({r["id"]: r for r in drc.load(self.root)}["tank-vent-drain"]["enabled"])


class Checks(unittest.TestCase):
    """The kinds of check on a small plant of plain data: TK1 → PU1 → (line 2: XV1) → TK2."""

    def plant(self, inline=("XV1",), attrs=None, mounted=None, items=None, lines=None, alarms=None, uoms=None):
        it = {"10010TK001": "TK", "10010PU001": "PU", "10010XV001": "XV", "10010TK002": "TK", "10010PSV01": "PSV", "10010TEE01": "TEE",
              "10010LT001": "LT", "10010FV001": "FV"}
        it.update(items or {})
        ln = lines or [("0001", "10010TK001", "10010PU001", []), ("0002", "10010PU001", "10010TK002", ["10010" + x[:2] + "00" + x[2:] for x in inline])]
        return Plant.of(it, ln, attrs=attrs, mounted=mounted, alarms=alarms, uoms=uoms)

    def run_one(self, plant, r):
        return [f for f in run_review(None, None, rules=[r], plant=plant)["findings"]]

    def test_relief_before_the_first_valve_that_closes(self):
        r = rule("pd-relief", "PU", type="relief_before_closing", title="no relief before {closing}", unless={"relief_valve": ["integrated"]})
        got = self.run_one(self.plant(), r)
        self.assertEqual([f["message"] for f in got], ["no relief before 10010XV001"])
        self.assertEqual(got[0]["state"], "open")
        # a PSV on a tee before the valve protects the stretch
        lines = [("0002", "10010PU001", "10010TEE01", []), ("0003", "10010TEE01", "10010TK002", ["10010XV001"]), ("0004", "10010TEE01", "10010PSV01", [])]
        self.assertEqual(self.run_one(self.plant(lines=lines), r), [])
        # a PSV after the valve does not
        lines = [("0002", "10010PU001", "10010TK002", ["10010XV001", "10010PSV01"])]
        self.assertEqual(len(self.run_one(self.plant(lines=lines), r)), 1)
        # the pump says it has its own relief valve
        self.assertEqual(self.run_one(self.plant(attrs={"10010PU001": {"relief_valve": "integrated"}}), r), [])
        # nothing that can close before the next tank: nothing to say
        self.assertEqual(self.run_one(self.plant(inline=()), r), [])
        # no line from the outlet yet: not verifiable, never a pass
        got = self.run_one(self.plant(lines=[("0001", "10010TK001", "10010PU001", [])]), r)
        self.assertEqual(got[0]["state"], "not_verifiable")
        self.assertIn("not verifiable", got[0]["message"])

    def test_the_set_pressure_of_the_relief_against_the_pump(self):
        r = rule("pd-relief-setting", "PU", type="relief_setting", title="{device} set at {value}, the pump wants {mine}")
        lines = [("0002", "10010PU001", "10010TK002", ["10010PSV01", "10010XV001"])]
        attrs = {"10010PU001": {"relief_set_pressure": "8"}, "10010PSV01": {"set_pressure": "10"}}
        uoms = {"10010PU001": {"relief_set_pressure": "bar(g)"}, "10010PSV01": {"set_pressure": "bar(g)"}}
        got = self.run_one(self.plant(lines=lines, attrs=attrs, uoms=uoms), r)
        self.assertEqual([f["message"] for f in got], ["10010PSV01 set at 10 bar(g), the pump wants 8 bar(g)"])
        attrs["10010PSV01"]["set_pressure"] = "8"
        self.assertEqual(self.run_one(self.plant(lines=lines, attrs=attrs, uoms=uoms), r), [])
        del attrs["10010PSV01"]["set_pressure"]
        got = self.run_one(self.plant(lines=lines, attrs=attrs, uoms=uoms), r)
        self.assertEqual((got[0]["state"], got[0]["missing"]), ("not_verifiable", ["10010PSV01.set_pressure"]))
        self.assertEqual(self.run_one(self.plant(attrs=attrs), r), [], "no relief device on the stretch: nothing to compare")

    def test_an_instrument_on_the_equipment_that_feeds(self):
        r = rule("dry-run", "PU", type="needs_instrument", side="upstream", expect=["LS", "LT"], alarm_types=["L", "LL"], title="nothing stops it dry on {where}")
        self.assertEqual([f["message"] for f in self.run_one(self.plant(), r)], ["nothing stops it dry on 10010TK001"])
        self.assertEqual(len(self.run_one(self.plant(mounted={"10010TK001": ["10010LT001"]}), r)), 1, "an LT without a low alarm")
        self.assertEqual(self.run_one(self.plant(mounted={"10010TK001": ["10010LT001"]}, alarms={"10010LT001": {"LL"}}), r), [])

    def test_what_must_not_be_there(self):
        r = rule("pd-no-throttle", "PU", type="forbids", classes=["FV"], title="{found} throttles a positive displacement pump")
        self.assertEqual([f["message"] for f in self.run_one(self.plant(inline=("FV1",)), r)], ["10010FV001 throttles a positive displacement pump"])
        self.assertEqual(self.run_one(self.plant(), r), [])

    def test_a_limit_only_when_it_is_given_else_checked(self):
        r = rule("visc", "PU", type="attr_limit", attr="viscosity", limit_attr="viscosity_max", title="viscosity {value} over {max}",
                 asks="Viscosity checked against the supplier's limit?")
        got = self.run_one(self.plant(attrs={"10010PU001": {"viscosity": "500"}}), r)
        self.assertEqual((got[0]["state"], got[0]["message"]), ("to_confirm", "Viscosity checked against the supplier's limit?"))
        got = self.run_one(self.plant(attrs={"10010PU001": {"viscosity": "500", "viscosity_max": "300"}}), r)
        self.assertEqual((got[0]["state"], got[0]["message"]), ("open", "viscosity 500 over 300"))
        self.assertEqual(self.run_one(self.plant(attrs={"10010PU001": {"viscosity": "200", "viscosity_max": "300"}}), r), [])
        got = self.run_one(self.plant(attrs={"10010PU001": {"viscosity_max": "300"}}), r)
        self.assertEqual(got[0]["state"], "not_verifiable")

    def test_confirm_text_only_variant_and_unless(self):
        c = rule("checked", "PU", type="confirm", asks="Minimum flow checked?", covers=["flow"], where={"pump_type": ["centrifugal"]}, where_filled=True)
        got = self.run_one(self.plant(attrs={"10010PU001": {"pump_type": "centrifugal", "flow": "1000"}}), c)
        self.assertEqual((got[0]["state"], got[0]["covers"]), ("to_confirm", {"class": "PU", "flow": "1000"}))
        self.assertEqual(self.run_one(self.plant(attrs={"10010PU001": {"pump_type": "lobe"}}), c), [])
        self.assertEqual(self.run_one(self.plant(), c), [], "where_filled: a pump without its type is left out")
        self.assertEqual(self.run_one(self.plant(), rule("judgement", "PU", type="text_only")), [])
        v = rule("ring", "PU", type="needs_role", roles=["seal_liquid_in"], variant=["liquid ring"], title="no {role}")
        self.assertEqual(self.run_one(self.plant(), v), [])
        got = self.run_one(self.plant(attrs={"10010PU001": {"symbol": "liquid ring"}}), v)
        self.assertEqual([f["key"] for f in got], ["ring|10010PU001|seal_liquid_in"])


class ReviewSheet(unittest.TestCase):
    """gen/design_rules_sheet.py: design_rules.json -> .ods -> back, identical when nothing is reviewed; S approves (draft goes), N removes."""

    def test_round_trip(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from gen import design_rules_sheet as ds
        from openpnid.sheet_read import read
        tmp = Path(tempfile.mkdtemp())
        try:
            out = ds.export(tmp / "rules.ods")
            rows = read(out, "Rules")
            data = json.loads(ds.RULES.read_text(encoding="utf-8"))
            new, notes = ds.merge(data, rows)
            self.assertEqual(new, data)
            self.assertEqual(notes, [])
            head = [str(c).lower() for c in rows[0]]
            i_keep, i_id = head.index("keep"), head.index("id")
            for r in rows[1:]:
                if r[i_id:i_id + 1] == ["pd-pump-relief"]:
                    r[i_keep] = "S"
                if r[i_id:i_id + 1] == ["agitator-low-level"]:
                    r[i_keep] = "N"
                if r[i_id:i_id + 1] == ["pump-suction-strainer"]:
                    r[i_keep] = "S"
            new, notes = ds.merge(data, rows)
            flat = {rid: r for rules in new["classes"].values() for rid, r in rules.items()}
            old = {rid: r for rules in data["classes"].values() for rid, r in rules.items()}
            self.assertEqual({k: v for k, v in flat["pump-suction-strainer"].items() if k != "draft"},       # 0.15.105: the new columns
                             {k: v for k, v in old["pump-suction-strainer"].items() if k != "draft"})
            self.assertNotIn("draft", flat["pd-pump-relief"])
            self.assertEqual(flat["pd-pump-relief"]["unless"], {"relief_valve": ["integrated"]})
            self.assertNotIn("agitator-low-level", flat)
            self.assertIn("pd-pump-relief: approved", notes)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

class FormatAndAlignment(unittest.TestCase):
    """0.15.105: why, exceptions, see, confidence, source, withdrawn; the rules adapted from AI-PID-Generator; each type that is checked
    has its check, an id is one rule."""

    def test_ids_are_unique_and_every_checked_type_has_its_check(self):
        data = drc.standard()
        ids = [rid for rules in data["classes"].values() for rid in rules]
        self.assertEqual(len(ids), len(set(ids)), "an id is one rule, under one class key")
        code = (Path(drc.__file__).parent / "ops" / "review.py").read_text(encoding="utf-8")
        for t in drc.TYPES:
            if t != "text_only":
                self.assertIn(f'"{t}"', code, f"type {t} has no check in ops/review.py")
        for r in drc.load():
            self.assertIn(r["type"], drc.TYPES, r["id"])

    def test_the_rules_from_ai_pid_generator(self):
        rules = drc.load()
        from_duncan = [r for r in rules if (r.get("source") or {}).get("name") == "AI-PID-Generator"]
        ids = {x.strip() for r in from_duncan for x in r["source"]["rule"].split(",")}
        self.assertEqual(len(ids), 101, "every rule of AI-PID-Generator taken, none left out")
        for r in from_duncan:
            src = r["source"]
            self.assertEqual((src["author"], src["license"], src["commit"]), ("Scott Duncan", "MIT", "758c26c"), r["id"])
            self.assertTrue(r.get("why"), r["id"])
            if r.get("see") is not None:
                self.assertIsInstance(r["see"], list, r["id"])
            self.assertIn(r.get("confidence"), (None, *drc.CONFIDENCE), r["id"])
        new = [r for r in from_duncan if "," not in r["source"]["rule"] and r["id"] not in OLD_IDS]
        self.assertTrue(all(r.get("draft") for r in new if r["source"]["rule"] not in ("TR-01", "SYS-01", "VD-01", "CV-01", "PMP-01", "PMP-02")))
        third = (Path(drc.__file__).resolve().parents[1] / "THIRD_PARTY.md").read_text(encoding="utf-8")
        self.assertIn("Copyright (c) 2026 Scott Duncan", third)
        self.assertIn("AI-PID-Generator", (Path(drc.__file__).parent / "help" / "en" / "26-design-rules.md").read_text(encoding="utf-8"))
        r = next(x for x in rules if x["id"] == "pump-suction-strainer")
        self.assertEqual(drc.refs(r), "adapted from AI-PID-Generator PMP-03 (Scott Duncan, MIT)")
        r = next(x for x in rules if x["id"] == "pump-suction-isolation")
        self.assertTrue(drc.refs(r).startswith("see API 610, API 686 · adapted from AI-PID-Generator PMP-01"))

    def test_a_withdrawn_rule_keeps_its_id_and_never_runs(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            root = tmp / "prj"
            (root / "00_management").mkdir(parents=True)
            (root / "00_management" / "design_rules.json").write_text(json.dumps(
                {"classes": {"PU": {"pump-check-valve": {"withdrawn": True}, "pump-x": {"type": "confirm", "title": "x", "asks": "x?", "confidence": "sure"}}}}),
                encoding="utf-8")
            rules, problems = drc.load(root, {}, with_problems=True)
            by = {r["id"]: r for r in rules}
            self.assertFalse(by["pump-check-valve"]["enabled"])
            self.assertNotIn("confidence", by["pump-x"])
            self.assertTrue(any("confidence must be one of" in p for p in problems), problems)
            plant = Plant.of({"10010PU001": {"class_code": "PU"}}, [])
            got = run_review(None, root, rules=[r for r in rules if r["id"] == "pump-check-valve"], plant=plant)["findings"]
            self.assertEqual(got, [])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)



class TextWithoutAFinding(unittest.TestCase):
    """0.15.118: the box Design rules that apply here shows every rule of the class, met or not; a rule met has no finding to fill
    'no {role} nozzle', so the text takes the rule's own words, never a bare slot."""

    def test_no_slot_is_left(self):
        for r in drc.load():
            self.assertNotRegex(drc.readable(r), r"\{\w+\}", r["id"])

    def test_the_rule_answers_its_own_slots(self):
        rules = {r["id"]: r for r in drc.load()}
        self.assertEqual(drc.readable(rules["tank-vent-drain"]), "no vent / drain nozzle")
        self.assertEqual(drc.readable(rules["actuated-valve-fail-position"]), "no fail_position")
        self.assertEqual(drc.readable(rules["inline-line-spec"]), "not as the line: dn / rating / connection / material")
        self.assertEqual(drc.readable(rule("x", "PU", title="nothing stops it running dry ({where})", side="upstream")),
                         "nothing stops it running dry (upstream)")
        self.assertEqual(drc.readable(rule("y", "PU", title="no relief device before {closing}")), "no relief device before the first closing valve")

    def test_the_question_first_and_an_empty_bracket_goes(self):
        r = rule("z", "*", title="safety value {key} changed after {ref}",
                 asks="Safety value {key} changed after {ref} ({from} → {to}: {reason}) — checked against the requirement?")
        self.assertEqual(drc.readable(r), "Safety value … changed after … — checked against the requirement?")
        self.assertEqual(drc.readable(r, r["title"]), "safety value … changed after …")

if __name__ == "__main__":
    unittest.main()
