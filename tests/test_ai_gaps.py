"""0.15.86 (point 69): what an AI could not do on a new project through the operations — a nozzle added to an existing item
(component_add), a battery limit (battery_limit_add), the line services (services, and the list in the error), the nozzles of a
jacketed tank, a PFD diagram for the first Generate, one request for a delete asked twice, an empty title block in a new project."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO, ai_writes_directly   # noqa: E402

from openpnid import ops   # noqa: E402
from openpnid.settings import title_block   # noqa: E402


class NewProjectByAnAI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-aigaps-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        r = subprocess.run([sys.executable, "-m", "openpnid", "new", "demo", "--code", "15P-DRY", "--name", "Drying demo"],
                           cwd=cls.tmp, env=env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, r.stdout + r.stderr
        cls.root = cls.tmp / "demo"
        r = subprocess.run([sys.executable, "-m", "openpnid", "init"], cwd=cls.root, env=env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, r.stdout + r.stderr
        ai_writes_directly(cls.root)
        cls.do("units_add", {"cells": [{"code": "30", "name": "Process"}], "units": [{"cell": "30", "code": "010", "name": "Drying"}]})
        cls.do("equipment_add", {"unit": "30010", "name": "Feed tank"})
        cls.tank = cls.do("item_add", {"equipment": 1, "class": "TK", "name": "Feed tank", "attrs": {"jacket": "full jacket"}})

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def do(cls, name, params=None, ok=True, preview=False):
        r = ops.run(cls.root, name, params or {}, actor="ai:test", preview=preview)
        assert r["ok"] == ok, json.dumps(r, ensure_ascii=False)[:1500]
        return r

    def test_jacketed_tank_gets_the_nozzles_of_its_jacket(self):
        self.assertEqual(self.tank["data"]["components"], ["N1", "N2", "N3", "N4"])
        d = self.do("describe", {"tag": "30010TK001"})["data"]
        roles = {c.get("role") for c in d.get("components", d.get("nozzles", []))}
        self.assertTrue({"jacket_in", "jacket_out"} <= roles, roles)
        self.assertIn("jacket_in", self.do("class_info", {"class": "TK"})["data"]["other_roles"])

    def test_component_add_and_its_barriers(self):
        r = self.do("component_add", {"item": "30010TK001", "role": "drain"})
        self.assertEqual(r["data"]["role"], "drain")
        self.assertTrue(r["data"]["component"].startswith("N"))
        again = self.do("component_add", {"item": "30010TK001", "role": "drain"}, ok=False)
        self.assertEqual(again["error"]["code"], "duplicate")
        bad = self.do("component_add", {"item": "30010TK001", "role": "chimney"}, ok=False)
        self.assertEqual(bad["error"]["code"], "unknown_role")
        self.assertIn("vent", bad["error"]["message"])                    # the roles it has
        multi = self.do("component_add", {"item": "30010TK001", "role": "inlet", "name": "N9"})       # inlet: more than one is fine
        self.assertEqual(multi["data"]["component"], "N9")
        prev = self.do("component_add", {"item": "30010TK001", "role": "vent"}, preview=True)
        self.assertIn("vent", prev["changes"][0])
        review = self.do("review", {"rule": "tank-vent-drain"})["data"]["findings"]
        self.assertEqual([f["message"] for f in review], ["no vent nozzle"])          # the drain is there now
        self.assertEqual(review[0]["fix"], "component_add item=30010TK001 role=vent")

    def test_battery_limit_services_and_connect(self):
        svc = self.do("services")["data"]["services"]
        self.assertIn("PROD", [s["code"] for s in svc])
        self.do("battery_limit_add", {"code": "BL-FEED", "name": "Raw product", "kind": "process", "direction": "in"})
        dup = self.do("battery_limit_add", {"code": "BL-FEED", "name": "Raw product", "kind": "process", "direction": "in"}, ok=False)
        self.assertEqual(dup["error"]["code"], "duplicate")
        wrong = self.do("battery_limit_add", {"code": "BL-X", "name": "x", "kind": "process", "direction": "in", "service": "product"}, ok=False)
        self.assertEqual(wrong["error"]["code"], "unknown_service")
        bad = self.do("connect", {"from": "BL-FEED", "to": "30010TK001:N1", "service": "product"}, ok=False)
        self.assertEqual(bad["error"]["code"], "unknown_service")
        self.assertIn("PROD", bad["error"]["message"])
        r = self.do("connect", {"from": "BL-FEED", "to": "30010TK001:N1", "service": "PROD"})
        self.assertEqual(r["data"]["action"], "line")

    def test_delete_asked_twice_is_one_request(self):
        self.do("equipment_add", {"unit": "30010", "name": "Spare tank"})
        eq = next(e for e in self.do("equipment")["data"]["equipment"] if e["name"] == "Spare tank")
        one = self.do("delete", {"target": f"equipment:{eq['id']}"})
        two = self.do("delete", {"target": f" equipment:{eq['id']} "})
        self.assertTrue(one["needs_approval"] and two["needs_approval"])
        self.assertEqual(one["request"], two["request"])
        self.assertTrue(two.get("already_waiting"))
        self.assertIn("already waiting", two["message"])

    def test_title_block_of_a_new_project_is_empty(self):
        cfg = json.loads((self.root / "project.json").read_text(encoding="utf-8"))
        tb = title_block(cfg)
        self.assertEqual((tb["company"], tb["company_2"], tb["contacts"]), ("", "", ["", "", ""]))

    def test_help_for_the_assistant(self):
        chapters = {c["chapter"] for c in self.do("help")["data"]["chapters"]}
        self.assertIn("how-it-behaves", chapters)
        hits = self.do("help", {"query": "parking lines not drawn"})["data"]["hits"]
        self.assertTrue(hits)
        text = self.do("help", {"chapter": hits[0]["chapter"], "section": hits[0]["section"]})["data"]["text"]
        self.assertIn("parking", text.lower())
        self.assertEqual(self.do("help", {"chapter": "nope"}, ok=False)["error"]["code"], "unknown_chapter")

    def test_the_guide_carries_the_behaviour_chapter(self):
        from openpnid.ops.guide import guide_text
        text = guide_text()
        self.assertIn("## 7. How the program behaves", text)
        self.assertIn("When something goes wrong", text)
        self.assertNotIn("](help:", text)                                   # links written as the name of the chapter
        self.assertNotIn("is not made yet", text)

    def test_the_guide_says_the_hierarchy_is_fixed(self):
        """0.15.118 (point 79.1): the rule of the fixed hierarchy is in the guide and in the instructions of the MCP server."""
        from openpnid.ops.guide import guide_text
        from openpnid.ops.mcp import INSTRUCTIONS
        text = guide_text()
        self.assertIn("**The hierarchy is fixed. Do not touch it.**", text)
        self.assertIn("cell → unit → equipment → item", text)
        for words in ("Never add, remove, rename, merge, skip or reorder a level", "never invent a default cell, unit or equipment",
                      "the database schema or the tag format", "A skid, a supply package or a construction lot is not a level"):
            self.assertIn(words, text)
        self.assertLess(text.index("The hierarchy is fixed"), text.index("## 3. What you cannot do"))
        self.assertIn("hierarchy cell > unit > equipment > item is fixed", INSTRUCTIONS)

    def test_the_guide_says_finished_means_complete(self):
        """0.15.120 (point 80.5, a test with a local model: a closed loop with no feed nor product, reported as done with the
        Check alone): the rule of the complete plant, word for word, in point 6 of section 4, and a sentence in the help."""
        import re
        from openpnid.ops.guide import guide_text
        rule = ("Before you say that a plant, or a part of it, is finished, check that it is complete: every material that comes in and "
                "every product, by-product and waste that goes out has its battery limit; every utility side is connected; the purpose the "
                "user gave is really served by what is drawn. Then run `review` and report its findings together with those of `check`. "
                "No errors in the Check means the data are consistent, not that the plant is complete.")
        text = re.sub(r"\s+", " ", guide_text())
        self.assertIn(rule, text)
        sec4 = text[text.index("## 4. How to work"):text.index("## 5. The operations")]
        self.assertIn("6. **Finish with** `check`", sec4)
        self.assertLess(sec4.index("6. **Finish with**"), sec4.index(rule[:40]))
        self.assertLess(sec4.index(rule[:40]), sec4.index("7. **Say what you assumed"))
        help_ai = (REPO / "openpnid/help/en/23-ai.md").read_text(encoding="utf-8")
        self.assertIn("No errors in the Check means the data are consistent, not that the plant is complete.", help_ai)

    def test_through_an_inline_object(self):
        """0.15.103: tank:N2 -> valve, then valve -> pump:N1 (as the description of connect says) — the open line waits for its
        other end instead of taking the operation back."""
        self.do("equipment_add", {"unit": "30010", "name": "Transfer"})
        eq = next(e for e in self.do("equipment")["data"]["equipment"] if e["name"] == "Transfer")["id"]
        tank = self.do("item_add", {"equipment": eq, "class": "TK", "name": "Day tank"})["data"]["tag"]
        valve = self.do("item_add", {"equipment": eq, "class": "HV", "name": "Day tank outlet valve"})["data"]["tag"]
        pump = self.do("item_add", {"equipment": eq, "class": "PU", "name": "Day pump"})["data"]["tag"]
        first = self.do("connect", {"from": f"{tank}:N2", "to": valve, "service": "PROD"})
        self.assertEqual(first["data"]["action"], "draft")
        self.assertIn("connect its downstream end", first["changes"][-1])
        second = self.do("connect", {"from": valve, "to": f"{pump}:N1"})
        self.assertEqual(second["data"]["action"], "close")
        piping = json.loads((self.root / "03_schematics/pid/piping_model.json").read_text(encoding="utf-8"))
        line = next(ln for ln in piping["lines"] if ln.get("from") == f"{tank}:N2")
        self.assertEqual((line["inline"], line["to"]), ([valve], f"{pump}:N1"))

    def test_zz_generate_adds_the_pfd_diagram(self):
        r = self.do("generate", {"what": "pfd"})
        self.assertIn("15P-DRY-PFD-001", r["changes"][0])
        pfd = json.loads((self.root / "03_schematics/pfd/pfd_model.json").read_text(encoding="utf-8"))
        self.assertEqual([d["code"] for d in pfd["diagrams"]], ["15P-DRY-PFD-001"])
        drawing = (self.root / "03_schematics/pfd/15P-DRY-PFD-001.drawio").read_text(encoding="utf-8")
        self.assertIn("title-block", drawing)
        self.assertNotIn("15P solutions", drawing)          # 0.15.120 (point 80.4): a new project's title block is neutral


if __name__ == "__main__":
    unittest.main()
