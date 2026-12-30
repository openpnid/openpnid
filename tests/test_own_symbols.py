"""Our P&ID symbols: stencils drawn from the norms, same size and same nozzles as the draw.io shapes they replaced. 0.15.17: beside
them, for review ('own'); 0.15.18: what the program draws ('style'), the draw.io shape kept as a record ('drawio')."""
import importlib.util
import io
import json
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stdout
from pathlib import Path

from openpnid.pid import own_symbols as osy
from openpnid.pid.pid_drawio import symbol_spec

GEN = Path(__file__).resolve().parent.parent / "gen"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, GEN / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sr = _load("symbol_review")
ms = _load("make_stencils")

ELEMENTS = {"shape", "foreground", "background", "path", "move", "line", "quad", "curve", "arc", "close", "rect", "roundrect",
            "ellipse", "fill", "stroke", "fillstroke", "fillcolor", "strokecolor", "strokewidth", "dashed", "dashpattern",
            "save", "restore"}
# service places ('nozzles') that are off the drawing — as they are off the draw.io shape of today: the old places of
# symbols that have places by role ('roles'), kept for the fallback of place_nozzles
SERVICES_OFF = {("CAP.blind", "IN"), ("EV.thin film", "CONDENSATE"), ("EV.wiped film", "CONDENSATE"), ("HE.condenser", "VAPOUR_IN"),
                ("HE.condenser", "CONDENSATE"), ("HE.condenser", "CW_IN"), ("HE.condenser", "CW_OUT"), ("TK.agitated", "FEED"),
                ("TK.agitated", "VENT"), ("RX.agitated", "FEED"), ("RX.agitated", "VENT")}      # 0.15.121: RX draws the symbols of TK


def _sym():
    return json.loads(osy.SYMBOLS.read_text(encoding="utf-8"))


class Stencils(unittest.TestCase):
    def test_every_stencil_is_a_valid_shape_of_the_size_of_its_symbols(self):
        sym, idx = _sym(), osy.index()
        entries = dict(osy._entries(sym))
        sizes = {}
        for key, name in idx["symbols"].items():
            size = entries[key].get("size") or entries[key.split(".")[0]]["size"]
            sizes.setdefault(name, set()).add(tuple(size))
        for key, name in idx["bubbles"].items():
            sizes.setdefault(name, set()).add(tuple(sym["bubble"]["size"]))
        for key, name in idx.get("born", {}).items():          # 0.15.121: the symbols born ours (no draw.io shape before them)
            cls, _sep, var = key.partition(".")
            size = (entries[key].get("size") if var else None) or entries[key].get("size") or entries[cls]["size"]
            sizes.setdefault(name, set()).add(tuple(size))
        self.assertEqual(set(sizes), set(osy.names()))
        self.assertGreaterEqual(len(sizes), 48)
        for name in osy.names():
            with self.subTest(name=name):
                el = osy.root(name)
                self.assertEqual(el.tag, "shape")
                self.assertEqual(el.get("name"), name)
                self.assertEqual(el.get("aspect"), "variable")       # fractions of the box land on the drawing at any size
                self.assertEqual(len(sizes[name]), 1, "a stencil drawn at two sizes")
                self.assertEqual((float(el.get("w")), float(el.get("h"))), tuple(map(float, next(iter(sizes[name])))))
                self.assertIsNotNone(el.find("foreground"))
                self.assertEqual({e.tag for e in el.iter()} - ELEMENTS, set())   # no text: letters are drawn as lines
                self.assertTrue(osy.outline(name))
                for x1, y1, x2, y2 in osy.outline(name):          # inside its box (half a stroke of slack)
                    for x, y in ((x1, y1), (x2, y2)):
                        self.assertTrue(-0.6 <= x <= float(el.get("w")) + 0.6 and -0.6 <= y <= float(el.get("h")) + 0.6, (name, x, y))

    def test_instrument_symbols_take_the_colour_of_the_instrumentation(self):
        """No fixed colour in a flow element or a bubble: they are drawn in the colour of the instrumentation."""
        for name in osy.names():
            if name.startswith(("flow_", "instrument_")):
                tags = {e.tag for e in osy.root(name).iter()}
                self.assertFalse(tags & {"fillcolor", "strokecolor"}, name)

    def test_every_symbol_is_ours_and_up_to_date(self):
        sym = _sym()
        self.assertEqual(osy.problems(sym), [])
        replaced = [k for k, e in osy._entries(sym) if "drawio" in e]
        self.assertEqual(sorted(replaced), sorted(osy.index()["symbols"]))
        self.assertEqual(len(replaced), 67)                       # 50 mxgraph.pid.* + 15 pid2valves + 0.15.34 the bag and leaf filters
        self.assertFalse([st for st in osy.drawn_styles(sym) if "mxgraph." in st])     # nothing drawn by a draw.io shape
        for key, entry in osy._entries(sym):
            self.assertNotIn("own", entry)
            if key in osy.index()["symbols"]:
                self.assertTrue(entry["style"].startswith("shape=stencil("), key)
                self.assertNotRegex(entry["style"], r"(valveType|actuator|mounting)=")
                self.assertIn("mxgraph.", entry["drawio"])
        for key, old in (("style", "drawio"), ("style_plc", "drawio_plc"), ("style_loop", "drawio_loop")):
            self.assertTrue(sym["bubble"][key].startswith("shape=stencil("))
            self.assertIn("strokeColor=@instrument", sym["bubble"][key])
            self.assertIn("mxgraph.pid2inst", sym["bubble"][old])

    def test_the_stencils_the_dashboard_registers(self):
        """/static/symbol-stencils.js: every stencil symbols.json draws, under the name of its style, the XML mxGraph reads."""
        sym = _sym()
        m = osy.stencil_map(sym)
        self.assertEqual(len(m), 131)                             # 67 of ours + the 7 written straight into their style before + 56 born ours (0.15.121–123) + TV three-way (0.16.62)
        self.assertIn(re.search(r"shape=(stencil\([^)]*\))", sym["classes"]["PU"]["style"])[1], m)
        self.assertTrue(all(x.startswith("<shape") for x in m.values()))
        js = osy.stencils_js(sym)
        self.assertTrue(js.startswith("window.OPENPNID_STENCILS = {") and js.endswith(";\n"))
        self.assertEqual(json.loads(js[len("window.OPENPNID_STENCILS = "):-2]), m)

    def test_compiling_moves_a_draw_io_style_aside(self):
        """The compilation of 0.15.18 on a symbols.json of 0.15.17: 'own' goes, the draw.io style becomes 'drawio'."""
        sym = _sym()
        pu = sym["classes"]["PU"]
        pu["own"], pu["style"] = pu["style"], pu.pop("drawio")
        b = sym["bubble"]
        b["own"], b["style"] = b["style"], b.pop("drawio")
        self.assertTrue(osy.problems(sym))
        osy.compile_into(sym)
        self.assertEqual(osy.problems(sym), [])
        self.assertEqual(sym, _sym())

    def test_the_other_parameters_of_the_style_are_kept(self):
        style = "shape=mxgraph.pid2valves.valve;valveType=globe;actuator=diaph;dashed=1;fontSize=5;"
        own = osy.own_style(style, "valve_globe_diaphragm")
        self.assertEqual(own.split(";")[1:], ["dashed=1", "fontSize=5", ""])

    def test_compiling_is_stable(self):
        xml = osy.canonical("pump_centrifugal")
        self.assertNotIn("<!--", xml)
        self.assertNotIn("\n", xml)
        self.assertEqual(osy.decode(osy.encode(xml)), xml)
        self.assertEqual(osy.encode(xml), osy.encode(xml))
        once = json.dumps(osy.compile_into(_sym()), sort_keys=True)
        self.assertEqual(once, json.dumps(osy.compile_into(json.loads(once)), sort_keys=True))
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(ms.main(["make_stencils.py", "--check"]), 0)
        self.assertIn("up to date", out.getvalue())

    def test_check_finds_a_style_out_of_date(self):
        sym = _sym()
        sym["classes"]["PU"]["style"] = osy.own_style(sym["classes"]["PU"]["drawio"], "pump_gear")
        sym["classes"]["HV"]["variants"]["gate"]["style"] = sym["classes"]["HV"]["variants"]["gate"].pop("drawio")
        bad = osy.problems(sym)
        self.assertTrue(any(b.startswith("PU:") for b in bad), bad)
        self.assertTrue(any(b.startswith("HV.gate:") for b in bad), bad)

    def test_the_same_xml_a_draw_io_decompress_reads(self):
        """What draw.io's Graph.decompress does: base64 → inflateRaw → decodeURIComponent."""
        import base64
        import urllib.parse
        import zlib
        own = _sym()["classes"]["HV"]["style"]
        data = re.search(r"shape=stencil\(([^)]*)\)", own).group(1)
        xml = urllib.parse.unquote(zlib.decompress(base64.b64decode(data), -15).decode("ascii"))
        self.assertTrue(xml.startswith('<shape name="valve_ball"'))


class Nozzles(unittest.TestCase):
    def test_every_nozzle_falls_on_our_drawing(self):
        """The same places as today (roles and services of symbols.json): each on the lines of our symbol, within 2 px."""
        sym, todo = sr.cells()
        idx = osy.index()
        from openpnid.pid.pid_drawio import place_nozzles
        off_services, checked = set(), 0
        for cls, var, spec, comps in todo:
            key = f"{cls}.{var}" if var else cls
            name = idx["symbols"].get(key) or idx.get("born", {}).get(key)      # 0.15.121: the symbols born ours too
            if not name:
                continue
            w, h = spec["size"]
            segs = osy.outline(name)
            noz = [c for c in comps if c["kind"] == "nozzle"]
            for c, (fx, fy) in place_nozzles(sym, spec, noz):
                self.assertTrue(0 <= fx <= 1 and 0 <= fy <= 1)
                self.assertLessEqual(osy.distance(segs, fx * w, fy * h), sr.OFF, (key, c["role"]))
                checked += 1
            for svc, fx, fy in spec.get("nozzles", []):
                if osy.distance(segs, fx * w, fy * h) > sr.OFF:
                    off_services.add((key, svc))
        self.assertGreater(checked, 300)
        self.assertEqual(off_services, SERVICES_OFF)

    def test_the_generator_draws_ours(self):
        sym = _sym()
        for cls, attrs, name in (("TK", {}, "vessel_legs"), ("PU", {"symbol": "gear"}, "pump_gear"),
                                 ("XV", {"actuator_type": "solenoid"}, "valve_ball_solenoid"), ("PU", {"symbol": "piston"}, "pump_piston")):
            st = symbol_spec(sym, cls, attrs)["style"]
            self.assertEqual(osy.stencil_of(st), osy.canonical(name), (cls, attrs))


class ReviewSheet(unittest.TestCase):
    def test_draw_io_and_ours_side_by_side(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "own.drawio"
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(sr.main(["symbol_review.py", "own", str(f)]), 0)
            self.assertIn("0 nozzle(s) not on our drawing", out.getvalue())
            tree = ET.parse(f)
            cells = {c.get("id"): c for c in tree.iter("mxCell") if c.get("id")}
            _sym_, todo = sr.own_cells()
            self.assertEqual(len(todo), len([i for i in cells if i.startswith("os0:")]))
            left, right = cells["os0:PU.gear"].get("style"), cells["os1:PU.gear"].get("style")
            self.assertIn("mxgraph.pid.pumps_-_iso.pump_(gear)", left)      # the draw.io shape it replaced
            self.assertIn("shape=stencil(", right)
            g0, g1 = cells["os0:PU.gear"].find("mxGeometry"), cells["os1:PU.gear"].find("mxGeometry")
            self.assertEqual((g0.get("width"), g0.get("height")), (g1.get("width"), g1.get("height")))   # the same scale
            self.assertEqual(cells["od1:PU.gear:suction"].get("value"), "suction")
            self.assertIn("os1:bubble.style_plc", cells)
            self.assertIn("os1:EW", cells)                         # already ours: the same on both sides
            self.assertEqual(cells["os0:EW"].get("style"), cells["os1:EW"].get("style"))
            note = next(o for o in tree.iter("object") if o.get("sr_note") == "own:PU.gear")
            note.set("label", "gears smaller")
            tree.write(f, encoding="utf-8")
            self.assertEqual(sr.read(f)[1], {"own:PU.gear": "gears smaller"})
            self.assertEqual(sr.read(f)[0], {})                    # no dot of the other sheet: nothing to apply

    def test_a_nozzle_off_the_drawing_is_flagged(self):
        sym, todo = sr.own_cells()
        bad = sr.OFF
        try:
            sr.OFF = 0.01                                          # every nozzle off
            with tempfile.TemporaryDirectory() as d:
                f = Path(d) / "own.drawio"
                with redirect_stdout(io.StringIO()) as out:
                    sr.make_own(f)
                self.assertNotIn(" 0 nozzle(s)", out.getvalue())
                self.assertIn("not on our drawing: suction", f.read_text(encoding="utf-8"))
        finally:
            sr.OFF = bad



if __name__ == "__main__":
    unittest.main()
