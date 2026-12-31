"""0.17.6: the issues night-ok of 31/12 that a test reproduces on a project built from nothing (15P-DRY), so that the file runs in the
public tree too. #54: a motor started direct on line, fed from a board, whose machine has ON/OFF setpoints, without a start command. #58 (does
not come back since 0.17.3): the joined title of three equipments on one sheet and a battery limit with a long name stay inside their boxes."""
import html
import re
import sys
import xml.etree.ElementTree as ET
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_night_issues_30_12 import Base, Plant   # noqa: E402
from openpnid.pid import textsize   # noqa: E402


class DirectOnLineMotor(Plant):
    """#54."""

    def setUp(self):
        super().setUp()
        self.mo = self.ok("item_add", {"equipment": self.eq, "class": "MO", "name": "Pump motor", "drives": self.pump})["data"]["tag"]
        self.ok("battery_limit_add", {"code": "MCC-01", "name": "Motor control centre", "kind": "electrical", "direction": "bidir"})
        self.ok("connect", {"from": "MCC-01:F01", "to": f"{self.mo}:power"})
        self.ok("states_add", {"states": [{"code": "RUN", "name": "Running"}]})
        self.ok("equipment_states_set", {"equipment": self.eq, "states": ["RUN"]})

    def warned(self):
        out = self.cmd("check", ok=False)
        return next((ln for ln in out.splitlines() if "start command" in ln), "")

    def test_named_with_an_on_off_setpoint(self):
        self.assertEqual("", self.warned(), "no setpoint yet: nothing asks for a start")
        self.ok("setpoint_set", {"tag": self.pump, "state": "RUN", "value": 1, "uom": "ONOFF"})
        line = self.warned()
        self.assertIn(self.mo, line)
        self.ok("component_add", {"item": self.mo, "role": "control_signal"})
        self.assertIn(self.mo, self.warned(), "a control signal not connected is still no start command")
        self.ok("battery_limit_add", {"code": "PLC-01", "name": "PLC", "kind": "control", "direction": "bidir"})
        self.ok("connect", {"from": "PLC-01:DO001", "to": f"{self.mo}:control_signal"})
        self.assertEqual("", self.warned())

    def test_not_with_a_drive(self):
        self.ok("setpoint_set", {"tag": self.pump, "state": "RUN", "value": 1, "uom": "ONOFF"})
        self.ok("item_add", {"equipment": self.eq, "class": "VSD", "name": "Pump drive", "drives": self.mo})
        self.assertEqual("", self.warned())



class TextsInTheirBoxes(Base):
    """#58."""

    def test_joined_title_and_long_battery_limit(self):
        names = ["Feed buffer tank with agitation", "Feed transfer pump skid number one", "Product cooler and final filter"]
        eqs = [self.ok("equipment_add", {"unit": "30010", "name": n})["data"]["id"] for n in names]
        tk = self.ok("item_add", {"equipment": eqs[0], "class": "TK", "name": "Tank"})["data"]["tag"]
        pu = self.ok("item_add", {"equipment": eqs[1], "class": "PU", "name": "Pump"})["data"]["tag"]
        self.ok("item_add", {"equipment": eqs[2], "class": "HE", "name": "Cooler"})
        self.ok("connect", {"from": f"{tk}:N2", "to": f"{pu}:N1"})
        self.ok("battery_limit_add", {"code": "BL-01", "name": "Product to the storage tanks of the warehouse no 2", "kind": "process", "direction": "out"})
        self.ok("connect", {"from": f"{pu}:N2", "to": "BL-01"})
        self.ok("sheets_edit", {"moves": [{"equipment": eqs[1], "to": "pid-30010"}, {"equipment": eqs[2], "to": "pid-30010"}]})
        self.cmd("pid", "--no-export")
        page = next(d for d in ET.parse(next(self.root.glob("03_schematics/pid/*PID*.drawio"))).getroot().iter("diagram") if d.get("id") == "pid-30010")
        title = page.find(".//object[@id='0']").get("title")
        self.assertEqual(title.count(" + "), 2)
        box = next(u for u in page.iter("UserObject") if u.get("label") == "%title%").find("mxCell")
        size, g = float(re.search(r"fontSize=([0-9.]+)", box.get("style"))[1]), box.find("mxGeometry")
        lines = textsize.wrapped(title, size, float(g.get("width")), "fontStyle=1" in box.get("style"))
        self.assertIsNotNone(lines)
        self.assertLessEqual(len(lines) * size * 1.15, float(g.get("height")))
        bl = next(o for o in page.iter("object") if o.get("p15_type") == "terminal")
        c = bl.find("mxCell")
        st, g = c.get("style"), c.find("mxGeometry")
        size, left, right = (float(re.search(rf"{k}=([0-9.]+)", st)[1]) for k in ("fontSize", "spacingLeft", "spacingRight"))
        n = 0
        for part in bl.get("label").split("<br>"):
            got = textsize.wrapped(html.unescape(re.sub("<[^>]+>", "", part)).strip(), size, float(g.get("width")) - left - right + 1, "<b>" in part)
            self.assertIsNotNone(got, part)
            n += len(got)
        self.assertLessEqual(n * size * 1.2, float(g.get("height")), bl.get("label"))



class ExistingWord(Plant):
    """#52: the word EXISTING once per drive train, never on a text, a symbol or a line already drawn."""

    def boxes(self, page):
        out = {}
        for el in page.iter():
            c = el if el.tag == "mxCell" else el.find("mxCell")
            if c is None or c.get("vertex") != "1" or not el.get("id"):
                continue
            g = c.find("mxGeometry")
            if g is None or g.get("relative") == "1":
                continue
            out[el.get("id")] = (c.get("parent"), tuple(float(g.get(a, 0)) for a in ("x", "y", "width", "height")))
        return out

    def test_once_per_train_and_clear(self):
        self.ok("item_add", {"equipment": self.eq, "class": "MO", "name": "Pump motor", "drives": self.pump})
        self.ok("scope_set", {"targets": [f"equipment:{self.eq}"], "scope": "existing"})
        self.cmd("pid", "--no-export")
        page = next(d for d in ET.parse(next(self.root.glob("03_schematics/pid/*PID*.drawio"))).getroot().iter("diagram") if d.get("id") == "pid-30010")
        boxes = self.boxes(page)
        words = {k: b for k, (parent, b) in boxes.items() if k.startswith("ex:")}
        self.assertEqual(sorted(k.split(":")[2] for k in words), sorted([self.tank, self.pump, self.filt]), "the motor goes with its pump")
        for k, w in words.items():
            for other, (parent, b) in boxes.items():
                if other == k or other.startswith("ex:") or parent in ("0", None) or b[2] <= 0 or b[3] <= 0:
                    continue
                inside = parent in ("tags", "names") or other.startswith(("o:", "t:", "i:"))
                if inside:
                    hit = w[0] < b[0] + b[2] and b[0] < w[0] + w[2] and w[1] < b[1] + b[3] and b[1] < w[1] + w[3]
                    self.assertFalse(hit, (k, w, other, b))


if __name__ == "__main__":
    unittest.main()
