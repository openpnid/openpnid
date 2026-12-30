"""0.15.124 (point 81, step 1): plugins through one door — the entry point group openpnid.plugins (here OPENPNID_PLUGINS with fake
ones): a manifest checked, a broken or too old plugin said and not used, installed is not active, the rights shown before, the
actor plugin:<name> with the limits of an AI, no new classes, the right policy reserved, the Check and the command plugins."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO, ai_writes_directly   # noqa: E402
from openpnid import ops, plugins, project as prj   # noqa: E402

ALL = "fake_plugins:good,fake_plugins:reader,fake_plugins:too_new,fake_plugins:old_core,fake_plugins:classes,fake_plugins:policy,fake_plugins:broken,fake_plugins:twin"


class Plugins(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-plugins-"))
        cfg = self.tmp / "config"
        self.patches = [mock.patch.dict(os.environ, {"OPENPNID_PLUGINS": ALL}), mock.patch.object(prj, "CONFIG_DIR", cfg),
                        mock.patch.object(prj, "CONFIG_FILE", cfg / "config.json")]
        for p in self.patches:
            p.start()
        plugins.reset()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        plugins.reset()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_found_checked_and_said(self):
        found = {}
        for p in plugins.discover():
            found.setdefault(p.name, p)
        self.assertTrue(found["fakeplug"].ok)
        self.assertFalse(found["fakeplug"].active)                       # installed is not active
        self.assertIn("plugin_api 2", found["toonew"].error)
        self.assertIn("OpenPnID 9.0 or newer", found["oldcore"].error)
        self.assertIn("never adds classes", found["classy"].error)
        self.assertIn("reserved to the corporate package", found["acme"].error)
        self.assertIn("could not be loaded", found["fake_plugins"].error)  # the broken one: named after its module, the reason said
        self.assertIn("broken on purpose", found["fake_plugins"].error)
        self.assertEqual([p.error for p in plugins.discover() if p.source.endswith(":twin")], ["another plugin has the same name"])

    def test_activate_and_switch_off(self):
        with self.assertRaises(ValueError):
            plugins.set_active("toonew", True)
        with self.assertRaises(ValueError):
            plugins.set_active("nothere", True)
        plugins.set_active("fakeplug", True)
        self.assertEqual([p.name for p in plugins.active_plugins()], ["fakeplug"])
        self.assertEqual(json.loads(prj.CONFIG_FILE.read_text(encoding="utf-8"))["plugins"], ["fakeplug"])
        self.assertFalse(plugins.offered("parts_costing").available())
        self.assertIsNone(plugins.offered("phase_policy"))
        plugins.set_active("fakeplug", False)
        self.assertEqual(plugins.active_plugins(), [])
        self.assertIn("USE THE INTERNET", plugins.rights_text(plugins.find("readonly")))

    def test_the_rule_P1_a_plugin_has_the_limits_of_an_ai(self):
        env = {k: v for k, v in os.environ.items() if k not in ("OPENPNID_ACTOR", "P15_ACTOR")}
        env.update(PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8", XDG_CONFIG_HOME=str(self.tmp / "xdg"), XDG_DATA_HOME=str(self.tmp / "xdgdata"))
        run = lambda *a, cwd=None: subprocess.run([sys.executable, "-m", "openpnid", *a], cwd=cwd or self.tmp / "demo", env=env,   # noqa: E731
                                                  capture_output=True, text=True, encoding="utf-8", timeout=300)
        self.assertEqual(run("new", "demo", "--code", "15P-DRY", "--name", "Drying demo", cwd=self.tmp).returncode, 0)
        self.assertEqual(run("init").returncode, 0)
        root = self.tmp / "demo"
        ai_writes_directly(root)
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.tmp / "xdg"), "XDG_DATA_HOME": str(self.tmp / "xdgdata")}):
            for name, params in (("units_add", {"cells": [{"code": "30", "name": "Process"}], "units": [{"cell": "30", "code": "010", "name": "Drying"}]}),
                                 ("equipment_add", {"unit": "30010", "name": "Feed tank"}),
                                 ("item_add", {"equipment": 1, "class": "TK", "name": "Feed tank"})):
                self.assertTrue(ops.run(root, name, params, actor="tester")["ok"])
            plugins.set_active("fakeplug", True)
            plugins.set_active("readonly", True)
            ctx = plugins.context(root, "fakeplug")
            self.assertEqual(ctx.actor, "plugin:fakeplug")
            self.assertTrue(ctx.read("describe", {"tag": "30010TK001"})["ok"])
            self.assertEqual(ctx.read("delete", {"target": "equipment:1"})["error"]["code"], "not_a_read")
            r = ctx.run("attrs_set", {"tag": "30010TK001", "attrs": {"volume_total": [2, "m3"]}})
            self.assertTrue(r["ok"], r)
            pfd = json.loads((root / "03_schematics/pfd/pfd_model.json").read_text(encoding="utf-8"))
            self.assertIn("proposed", json.dumps(pfd))
            self.assertFalse(ctx.run("attrs_set", {"tag": "30010TK001", "attrs": {"volume_working": [1, "m3"]}, "status": "confirmed"})["ok"])
            d = ctx.run("delete", {"target": "equipment:1"})
            self.assertTrue(d.get("needs_approval"), d)                    # a removal waits for a person
            self.assertIn("Feed tank", (root / "03_schematics/pfd/pfd_model.json").read_text(encoding="utf-8"))
            self.assertEqual(plugins.context(root, "readonly").run("attrs_set", {"tag": "30010TK001", "attrs": {}})["error"]["code"], "no_right")
            audit = (root / "00_management/audit.jsonl").read_text(encoding="utf-8")
            self.assertIn("plugin:fakeplug", audit)

            # 0.15.125 (step 2): its operations (read only, named after it), its checks (named after it), its help chapters
            names = [o["name"] for o in ops.core.describe_ops(with_plugins=True)]
            self.assertIn("fakeplug.count_equipment", names)
            self.assertNotIn("fakeplug.wipe", names)
            self.assertNotIn("fakeplug.count_equipment", [o["name"] for o in ops.core.describe_ops()])        # the guide stays the core's
            r = ops.run(root, "fakeplug.count_equipment", {}, actor="tester")
            self.assertTrue(r["ok"], r)
            self.assertEqual(r["data"]["equipment"], 1)
            notes = plugins.find("fakeplug").notes
            self.assertTrue(any("wipe" in n and "reads" in n for n in notes), notes)
            self.assertTrue(any("Bad Name" in n for n in notes), notes)
            from openpnid.db import ProjectDB
            from openpnid.ops.read import issues
            db = ProjectDB(root)
            try:
                self.assertIn("[fakeplug] every equipment should have a colour (a check of the fake plugin)", [i["message"] for i in issues(db)])
            finally:
                db.con.close()
            from openpnid.webui import help as hp
            self.assertIn("fakeplug-guide", [c["slug"] for c in hp.chapters("en")])
            from openpnid import design_rules as drc                          # 0.15.126: its review rules — added, never in place of one
            rules, problems = drc.load(root, with_problems=True)
            by = {r["id"]: r for r in rules}
            self.assertEqual(by["fakeplug.tank-colour"]["origin"], "plugin:fakeplug")
            self.assertEqual(by["fakeplug.tank-colour"]["class"], ["TK"])
            self.assertEqual(by["tank-vent-drain"]["severity"], "warning")
            self.assertTrue(by["tank-vent-drain"]["enabled"])
            self.assertTrue(any("rule tank-vent-drain left out" in x for x in problems), problems)

    def test_the_check_says_what_is_missing(self):
        prj.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        prj.CONFIG_FILE.write_text(json.dumps({"plugins": ["toonew"]}), encoding="utf-8")
        plugins.reset()

        class DB:
            config = {"plugins": ["fakeplug", "missing"]}
        from openpnid.ops.read import plugin_warnings
        w = plugin_warnings(DB())
        self.assertTrue(any(x.startswith("plugin toonew: activated on this computer but not used") for x in w), w)
        self.assertTrue(any("the project uses the plugin missing, not active on this computer" in x for x in w), w)
        self.assertTrue(any("the plugin fakeplug, not active" in x for x in w), w)

    def test_the_command(self):
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(REPO), str(REPO / "tests")]), PYTHONIOENCODING="utf-8",
                   XDG_CONFIG_HOME=str(self.tmp / "xdg2"), XDG_DATA_HOME=str(self.tmp / "xdg2data"))
        run = lambda *a: subprocess.run([sys.executable, "-m", "openpnid", "plugins", *a], cwd=self.tmp, env=env, capture_output=True,   # noqa: E731
                                        text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=120)
        data = json.loads(run("--json").stdout)
        self.assertEqual(data["plugin_api"], 1)
        self.assertEqual({p["name"]: p["active"] for p in data["plugins"]}["fakeplug"], False)
        r = run("enable", "fakeplug")
        self.assertNotEqual(r.returncode, 0)                                # asks a person: not on a terminal, no --yes
        r = run("enable", "fakeplug", "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("propose changes through the operations", r.stdout)
        self.assertIn("fakeplug 1.0 — active", run().stdout)
        self.assertIn("NOT USABLE", run().stdout)
        self.assertEqual(run("disable", "fakeplug").returncode, 0)

    def test_the_settings_section(self):
        from openpnid.webui import settings_tab
        html = settings_tab.plugins_section()
        self.assertIn("fakeplug", html)
        self.assertIn("Activate…", html)
        self.assertIn("not usable: it needs plugin_api 2", html)
        self.assertIn("<b style='color:#c0392b'>network</b>", html)              # the internet in red
        ask = settings_tab.plugin_confirm("fakeplug")
        self.assertIn("propose changes through the operations", ask)
        self.assertIn("value='enable'", ask)
        plugins.set_active("fakeplug", True)
        self.assertIn("Switch off", settings_tab.plugins_section())

    def test_the_core_never_imports_a_plugin_by_name(self):
        for f in (REPO / "openpnid").rglob("*.py"):
            self.assertNotIn("fake_plugins", f.read_text(encoding="utf-8"), f)


if __name__ == "__main__":
    unittest.main()
