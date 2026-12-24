"""0.15.134: prerequisites of the AI operations still to come (plan of the missing operations, S1 and S3) — rules that lived only
in the dashboard now live where an operation can call them, with the same behaviour."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import support   # noqa: E402,F401  (the path of the repository)
from openpnid.db import Issue, tag_areas   # noqa: E402
from openpnid.piping import set_line_values   # noqa: E402


class LineValues(unittest.TestCase):
    """S1: the values of a line written by a person (form of the line → piping.set_line_values)."""

    OLD = {"NOM": {"flow": [500, "kg/h", "suggested", "stream 12"], "temperature": [60, "°C", "suggested", "stream 12"]}}

    def test_a_value_written_is_manual_with_the_unit_it_replaces(self):
        rec = {}
        set_line_values(rec, self.OLD, {("NOM", "flow"): "650"})
        self.assertEqual([650, "kg/h", "manual", ""], rec["values"]["NOM"]["flow"])
        self.assertEqual("suggested", rec["values"]["NOM"]["temperature"][2])

    def test_the_same_value_keeps_its_status(self):
        rec = {}
        set_line_values(rec, self.OLD, {("NOM", "flow"): "500", ("NOM", "temperature"): " 60.0 "})
        self.assertEqual(self.OLD, rec["values"])

    def test_an_empty_text_takes_the_value_away(self):
        rec = {}
        set_line_values(rec, self.OLD, {("NOM", "flow"): "", ("NOM", "temperature"): ""})
        self.assertNotIn("values", rec)

    def test_a_new_case_and_a_text_value(self):
        rec = {}
        set_line_values(rec, {}, {("MAX", "phase"): "liquid", ("MAX", "pressure"): "2.5"})
        self.assertEqual({"MAX": {"phase": ["liquid", "", "manual", ""], "pressure": [2.5, "", "manual", ""]}}, rec["values"])

    def test_the_old_values_are_not_changed(self):
        import copy
        old = copy.deepcopy(self.OLD)
        set_line_values({}, old, {("NOM", "flow"): "1"})
        self.assertEqual(self.OLD, old)


class IssueCode(unittest.TestCase):
    """S3: a finding of the Check can carry a stable code; it is '' until one is given, and it survives tag_areas."""

    def test_no_code_by_default(self):
        self.assertEqual("", Issue("warn: something").code)

    def test_the_code_stays_through_tag_areas(self):
        i = Issue("an error", (), "pfd.unit_mismatch")
        out = tag_areas([i, "plain text"], "pfd")
        self.assertEqual("pfd.unit_mismatch", out[0].code)
        self.assertEqual(("pfd",), out[0].areas)
        self.assertEqual("", out[1].code)
        self.assertEqual("an error", out[0])


class SameAsControlRows(unittest.TestCase):
    """S6: the control rows of a copy (same_as) by mode — ops.duplicate.same_as_ctrl_rows (the dashboard calls it)."""

    def ctrl(self):
        return {"setpoints": [{"tag": "M", "state": "RUN", "value": 1}, {"tag": "C", "state": "RUN", "value": 9},
                              {"tag": "EVAP_STAGE.pump", "state": "OFF", "value": 0}],
                "alarms": [{"tag": "M", "state": "*", "type": "H", "value": 80}]}

    def test_copy_replaces_the_own_rows(self):
        from openpnid.ops.duplicate import same_as_ctrl_rows
        c = self.ctrl()
        self.assertEqual((1, 2), same_as_ctrl_rows(c, "C", "M", "copy"))
        self.assertEqual([("C", 1)], [(r["tag"], r["value"]) for r in c["setpoints"] if r["tag"] == "C"])
        self.assertEqual(["M", "C"], [r["tag"] for r in c["alarms"]])

    def test_linked_only_removes(self):
        from openpnid.ops.duplicate import same_as_ctrl_rows
        c = self.ctrl()
        self.assertEqual((1, 0), same_as_ctrl_rows(c, "C", "M", "linked"))
        self.assertNotIn("C", [r["tag"] for r in c["setpoints"]])

    def test_detach_copies_the_rows_written_by_role_too(self):
        from openpnid.ops.duplicate import same_as_ctrl_rows
        c = self.ctrl()
        self.assertEqual((0, 2), same_as_ctrl_rows(c, "C", "M", "detach_linked", "EVAP_STAGE.pump"))
        self.assertEqual({("C", "RUN"), ("C", "OFF")}, {(r["tag"], r["state"]) for r in c["setpoints"] if r["tag"] == "C"})

    def test_unknown_mode(self):
        from openpnid.ops.duplicate import same_as_ctrl_rows
        with self.assertRaises(ValueError):
            same_as_ctrl_rows(self.ctrl(), "C", "M", "other")

    def test_master_of_a_typical(self):
        from openpnid.ops.duplicate import master_typical_ref

        class DB:
            def __init__(self, rows):
                self._rows = rows

            def rows(self, _sql, _args=()):
                return self._rows
        self.assertEqual("EVAP_STAGE.pump", master_typical_ref(DB([{"typical_code": "EVAP_STAGE", "role": "pump"}]), "x"))
        self.assertIsNone(master_typical_ref(DB([{"typical_code": None, "role": None}]), "x"))
        self.assertIsNone(master_typical_ref(DB([]), "x"))



class ControlUpsert(unittest.TestCase):
    """S8: one row of the control model written by its key (ops.control.ctrl_upsert — not an operation)."""

    def test_add_change_unchanged_remove(self):
        from openpnid.ops.control import ctrl_upsert
        c = {}
        self.assertEqual("added", ctrl_upsert(c, "setpoints", {"tag": "30010TIC001", "state": "RUN", "value": 60, "uom": "°C"})[0])
        self.assertEqual("changed", ctrl_upsert(c, "setpoints", {"tag": "30010TIC001", "state": "RUN", "value": 65})[0])
        self.assertEqual([{"tag": "30010TIC001", "state": "RUN", "value": 65, "uom": "°C"}], c["setpoints"])
        self.assertEqual("unchanged", ctrl_upsert(c, "setpoints", {"tag": "30010TIC001", "state": "RUN", "value": 65})[0])
        self.assertEqual("added", ctrl_upsert(c, "setpoints", {"tag": "30010TIC001", "state": "OFF", "value": 0})[0])
        what, row = ctrl_upsert(c, "setpoints", {"tag": "30010TIC001", "state": "RUN", "uom": None})
        self.assertEqual(("changed", {"tag": "30010TIC001", "state": "RUN", "value": 65}), (what, row))
        self.assertEqual(("removed", None), ctrl_upsert(c, "setpoints", {"tag": "30010TIC001", "state": "OFF"}, remove=True))
        self.assertEqual(("absent", None), ctrl_upsert(c, "setpoints", {"tag": "30010TIC001", "state": "OFF"}, remove=True))
        self.assertEqual(1, len(c["setpoints"]))

    def test_the_key_of_each_section(self):
        from openpnid.ops.control import ctrl_upsert
        c = {}
        ctrl_upsert(c, "alarms", {"tag": "30010TT001", "state": "*", "type": "H", "value": 70})
        ctrl_upsert(c, "alarms", {"tag": "30010TT001", "state": "*", "type": "HH", "value": 80})
        self.assertEqual(2, len(c["alarms"]))
        ctrl_upsert(c, "interlocks", {"code": "IL-XV-FEED", "logic": "NOT 30010LS001"})
        self.assertEqual("changed", ctrl_upsert(c, "interlocks", {"code": "IL-XV-FEED", "kind": "interlock"})[0])
        ctrl_upsert(c, "equipment_states", {"typical": "EVAP_STAGE", "states": ["RUN"]})
        self.assertEqual("added", ctrl_upsert(c, "equipment_states", {"equipment": 1, "states": ["RUN"]})[0])
        self.assertEqual("changed", ctrl_upsert(c, "equipment_states", {"equipment": "1", "states": ["RUN", "OFF"]})[0])

    def test_refusals(self):
        from openpnid.ops.control import ctrl_upsert
        from openpnid.ops.core import OpError
        for section, row, code in (("nothing", {"tag": "x"}, "unknown_parameter"),
                                   ("setpoints", {"tag": "x", "state": "RUN", "colour": "red"}, "unknown_parameter"),
                                   ("setpoints", {"tag": "x", "value": 1}, "missing_parameter"),
                                   ("interlocks", {"logic": "x"}, "missing_parameter")):
            with self.assertRaises(OpError) as e:
                ctrl_upsert({}, section, row)
            self.assertEqual(code, e.exception.code)



class MoveItem(unittest.TestCase):
    """S9: an object to another equipment of the same unit, with its drivers and what is mounted on it (ops.duplicate.move_item)."""

    def pfd(self):
        return {"equipment": [
            {"id": 1, "unit": "010", "name": "Feed tank", "sub": [
                {"class": "TK", "name": "Feed tank", "tag": "30010TK001"},
                {"class": "PU", "name": "Feed pump", "tag": "30010PU001"},
                {"class": "MO", "name": "Feed pump motor", "tag": "30010MO001", "drives": "Feed pump"},
                {"class": "VSD", "name": "Feed pump drive", "tag": "30010VSD001", "drives": "30010MO001"},
                {"class": "PI", "name": "Discharge pressure", "tag": "30010PI001", "mounted_on": "30010PU001:discharge"},
                {"class": "TT", "name": "Tank temperature", "tag": "30010TT001", "mounted_on": "Feed tank:N7"}]},
            {"id": 3, "unit": "010", "name": "Transfer", "sub": [{"class": "HE", "name": "Cooler", "tag": "30010HE001"}]},
            {"id": 2, "unit": "020", "name": "Evaporator", "sub": []},
            {"id": 4, "unit": "010", "name": "Stage 1", "typical": "EVAP_STAGE", "n": 1}]}

    def test_the_pump_goes_with_its_chain_and_its_gauge(self):
        from openpnid.ops.duplicate import move_item
        pfd = self.pfd()
        out = move_item(pfd, "30010PU001", 3)
        self.assertEqual({"30010PU001", "30010MO001", "30010VSD001", "30010PI001"}, set(out["moved"]))
        self.assertEqual((1, 3), (out["from"], out["to"]))
        self.assertEqual(["30010TK001", "30010TT001"], [s["tag"] for s in pfd["equipment"][0]["sub"]])
        moved = pfd["equipment"][1]["sub"]
        self.assertEqual(5, len(moved))
        self.assertEqual("Feed pump", next(s for s in moved if s["tag"] == "30010MO001")["drives"])     # references unchanged

    def test_refusals(self):
        from openpnid.ops.core import OpError
        from openpnid.ops.duplicate import move_item
        cases = (("30010PU001", 4, "typical_instance"), ("30010PU001", 9, "unknown_equipment"),
                 ("30010PU001", 1, "same"), ("30010XX009", 3, "unknown_tag"), ("30010MO001", 3, "goes_with"),
                 ("30010PI001", 3, "goes_with"))
        for tag, to, code in cases:
            pfd = self.pfd()
            with self.assertRaises(OpError, msg=(tag, to)) as e:
                move_item(pfd, tag, to)
            self.assertEqual(code, e.exception.code, (tag, to, e.exception.message))
            self.assertEqual(self.pfd(), pfd)                                     # nothing changed

    def test_what_is_mounted_by_the_name_of_the_host_goes_too(self):
        from openpnid.ops.duplicate import move_item
        pfd = self.pfd()
        self.assertEqual({"30010TK001", "30010TT001"}, set(move_item(pfd, "30010TK001", 3)["moved"]))

    def test_an_object_that_stays_and_names_one_that_goes(self):
        from openpnid.ops.core import OpError
        from openpnid.ops.duplicate import move_item
        pfd = self.pfd()
        pfd["equipment"][0]["sub"].append({"class": "LOOP", "name": "Pressure loop", "tag": "30010PIC001", "pv": "Discharge pressure"})
        with self.assertRaises(OpError) as e:
            move_item(pfd, "30010PU001", 3)
        self.assertEqual("goes_with", e.exception.code)
        pfd["equipment"][0]["sub"][-1]["pv"] = "30010PI001"                       # by its tag: it can stay
        self.assertIn("30010PI001", move_item(pfd, "30010PU001", 3)["moved"])

    def test_to_another_unit_the_tags_change(self):
        """D8 (24/12): in another unit the objects go with all their data; the Load gives them new tags. References inside the
        group by name; what stays and names them by tag is said."""
        from openpnid.ops.duplicate import move_item
        pfd = self.pfd()
        pfd["equipment"][0]["sub"].append({"class": "LOOP", "name": "Pressure loop", "tag": "30010PIC001", "pv": "30010PI001"})
        out = move_item(pfd, "30010PU001", 2)
        self.assertTrue(out["new_tags"])
        self.assertEqual({"30010PU001", "30010MO001", "30010VSD001", "30010PI001"}, set(out["moved"]))
        moved = {s["class"]: s for s in pfd["equipment"][2]["sub"]}
        self.assertEqual("Feed pump motor", moved["VSD"]["drives"])                   # was the tag of the motor
        self.assertEqual("Feed pump:discharge", moved["PI"]["mounted_on"])
        self.assertEqual("30010PU001", moved["PU"]["tag"])                            # the Load gives the new one and retires this
        self.assertEqual([{"name": "30010PIC001", "field": "pv", "tag": "30010PI001"}], out["named_by_tag"])

    def test_a_name_used_there(self):
        from openpnid.ops.core import OpError
        from openpnid.ops.duplicate import move_item
        pfd = self.pfd()
        pfd["equipment"][1]["sub"].append({"class": "PU", "name": "Feed pump", "tag": "30010PU002"})
        with self.assertRaises(OpError) as e:
            move_item(pfd, "30010PU001", 3)
        self.assertEqual("duplicate", e.exception.code)



class BalanceValues(unittest.TestCase):
    """S10: the values of the recorded balance written into the file (balance_values — the page Balance goes through it)."""

    def test_a_stream_case(self):
        from openpnid.balance_values import set_stream_case
        data = {"streams": {"12": {"MAX": {"mass_flow": 900}}}}
        errs = set_stream_case(data, "12", "NOM", {"mass_flow": (500, "calc"), "temperature": (60, "BOD"), "pressure": (None, "calc")},
                               {"water": (0.6, "assumption"), "solids": (0.4, "calc"), "oil": (1.5, "calc")})
        self.assertEqual(["stream 12: fraction of oil must be a number between 0 and 1"], errs)
        self.assertEqual({"mass_flow": 500, "temperature": [60, "BOD"], "composition": {"water": [0.6, "assumption"], "solids": 0.4}},
                         data["streams"]["12"]["NOM"])
        self.assertEqual({"mass_flow": 900}, data["streams"]["12"]["MAX"])
        set_stream_case(data, 12, "NOM", {})
        set_stream_case(data, "12", "MAX", {"mass_flow": (None, "calc")})
        self.assertEqual({}, data["streams"])                                   # nothing left: the stream goes

    def test_a_consumption_case(self):
        from openpnid.balance_values import set_consumption_case
        data = {}
        errs = set_consumption_case(data, 1, "NOM", {"STEAM": (66, "vendor"), "POWER": ("lots", "calc"), "N2": (3, "nonsense")})
        self.assertEqual(["equipment #1: consumption of POWER must be a number"], errs)
        self.assertEqual({"1": {"NOM": {"STEAM": [66, "vendor"], "N2": 3}}}, data["consumptions"])



class ModelSchemas(unittest.TestCase):
    """S7: JSON Schema of the model files from the forms (docs/schemas, gen/make_model_schemas.py)."""

    def test_written_and_up_to_date(self):
        from openpnid.model_schemas import schemas, text_of
        for name, s in schemas().items():
            f = support.REPO / "docs" / "schemas" / (name[:-5] + ".schema.json")
            self.assertEqual(text_of(s), f.read_text(encoding="utf-8"), f"{f.name}: run python3 gen/make_model_schemas.py")

    def test_valid_json_schema_where_a_checker_is_installed(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema not installed")
        from openpnid.model_schemas import schemas
        for s in schemas().values():
            jsonschema.Draft202012Validator.check_schema(s)

    def test_the_checker(self):
        from openpnid.model_schemas import schemas, validate
        s = schemas()["ctrl_model.json"]
        self.assertEqual([], validate({"level": "CTRL", "setpoints": [{"tag": "30010TIC001", "state": "RUN", "value": 60}]}, s))
        probs = validate({"setpoints": [{"state": "RUN"}], "interlocks": [{"code": "IL-1", "kind": "maybe"}], "alarms": "no"}, s)
        self.assertTrue(any("'tag' is missing" in p for p in probs), probs)
        self.assertTrue(any("'maybe' is not one of" in p for p in probs), probs)
        self.assertTrue(any("$.alarms: str" in p for p in probs), probs)
        self.assertEqual(["$: bool where integer is expected"], validate(True, {"type": "integer"}))


if __name__ == "__main__":
    unittest.main()
