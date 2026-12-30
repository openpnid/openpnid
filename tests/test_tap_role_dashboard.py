"""0.16.40 (issue #5, the rest of I-053): the window + tap with an object… of a line has a menu 'role of the tap' — drain, vent, sample,
flush — that gives the tap its role, as tap_role of the operation mount (0.16.34). A flush valve put on a tap from the dashboard with
the role flush is not reported "perhaps it belongs in the line". Plain line and line of a typical. Built from nothing (public tree)."""
import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import Web, forms   # noqa: E402
import test_tap_role as tr   # noqa: E402


class TapRoleFromTheDashboard(unittest.TestCase):
    setUp, cmd, ok, check, taps = tr.TapRole.setUp, tr.TapRole.cmd, tr.TapRole.ok, tr.TapRole.check, tr.TapRole.taps

    def tearDown(self):
        self.web.close()
        tr.TapRole.tearDown(self)

    def url(self, typical=None):
        import json
        lines = json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))["lines"]
        return f"/model/piping/lines/{next(k for k, ln in enumerate(lines) if (ln.get('typical') or None) == typical)}/edit"

    def open(self):
        self.cmd("load", "03_schematics/pid/piping_model.json")
        self.web = Web(SimpleNamespace(root=self.root))

    def test_the_window_has_the_menu_and_every_form_carries_it(self):
        self.open()
        body = self.web.get(self.url())[2]
        dlg = re.search(r"<dialog id='pick-taps'.*?</dialog>", body, re.S)[0]
        self.assertIn("role of the tap", dlg)
        for r in ("drain", "vent", "sample", "flush"):
            self.assertIn(f"<option value='{r}'>", dlg)
        found = forms(dlg, "/connections/tap")
        self.assertGreaterEqual(len(found), 2)                                # each object, and the empty tap
        for f in found:
            self.assertIn("tap_role", f)
        self.assertIn("data-copy='pick-taps-role'", dlg)

    def test_a_flush_valve_on_a_tap_of_a_plain_line(self):
        self.open()
        self.web.post("/connections/tap", {"line": self.url(), "tag": self.t["Flush valve"], "tap_role": "flush"})
        tap = next(t for t in self.taps() if t.get("item") == self.t["Flush valve"])
        self.assertEqual("flush", tap.get("role"))
        self.assertNotIn("perhaps it belongs in the line", self.check())

    def test_a_flush_valve_on_a_tap_of_a_line_of_the_typical(self):
        self.open()
        self.web.post("/connections/tap", {"line": self.url("EVAP_STAGE"), "tag": "EVAP_STAGE.flush_inlet", "tap_role": "flush"})
        tap = next(t for t in self.taps("EVAP_STAGE") if t.get("item") == "EVAP_STAGE.flush_inlet")
        self.assertEqual("flush", tap.get("role"))

    def test_a_wrong_role_changes_nothing(self):
        self.open()
        self.web.post("/connections/tap", {"line": self.url(), "tag": self.t["Flush valve"], "tap_role": "bypass"})
        self.assertFalse([t for t in self.taps() if t.get("item") == self.t["Flush valve"]])


if __name__ == "__main__":
    unittest.main()
