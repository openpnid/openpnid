"""0.16.14 (point 89, steps 1-2): the example plugin of examples/plugin_example — the model a developer copies (docs/PLUGINS.md).
It must keep working with this OpenPnID: found through its entry point, its manifest accepted, installed is not active, and once
active its operation, check, review rule, help chapter, page and export do what the guide says. The guide names what the example
offers."""
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
from openpnid import ops, plugins, project as prj   # noqa: E402

EXAMPLE = REPO / "examples" / "plugin_example"
SPEC = "openpnid_example_summary:plugin"


class ExamplePlugin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-plugexample-"))
        env = {k: v for k, v in os.environ.items() if k not in ("OPENPNID_ACTOR", "P15_ACTOR")}
        env.update(PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8", XDG_CONFIG_HOME=str(cls.tmp / "xdg"), XDG_DATA_HOME=str(cls.tmp / "xdgdata"))
        cls.env = env
        for args, cwd in ((("new", "demo", "--code", "15P-DRY", "--name", "Drying demo"), cls.tmp), (("init",), cls.tmp / "demo")):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=300)
            assert r.returncode == 0, r.stderr
        cls.root = cls.tmp / "demo"
        sys.path.insert(0, str(EXAMPLE))

    @classmethod
    def tearDownClass(cls):
        if str(EXAMPLE) in sys.path:
            sys.path.remove(str(EXAMPLE))
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        cfg = self.tmp / "config"
        self.patches = [mock.patch.dict(os.environ, {"OPENPNID_PLUGINS": SPEC, "XDG_CONFIG_HOME": str(self.tmp / "xdg"),
                                                     "XDG_DATA_HOME": str(self.tmp / "xdgdata")}),
                        mock.patch.object(prj, "CONFIG_DIR", cfg), mock.patch.object(prj, "CONFIG_FILE", cfg / "config.json")]
        for p in self.patches:
            p.start()
        prj.CONFIG_FILE.unlink(missing_ok=True)
        plugins.reset()
        if not ops.run(self.root, "equipment", {}).get("data", {}).get("equipment"):
            for name, params in (("units_add", {"cells": [{"code": "30", "name": "Process"}], "units": [{"cell": "30", "code": "010", "name": "Feed"}]}),
                                 ("equipment_add", {"unit": "30010", "name": "Feed tank"}),
                                 ("item_add", {"equipment": 1, "class": "TK", "name": "Feed tank"}),
                                 ("item_add", {"equipment": 1, "class": "PU", "name": "Feed pump"}),
                                 ("item_add", {"equipment": 1, "class": "PU", "name": "Spare feed pump"})):
                r = ops.run(self.root, name, params, actor="tester")
                self.assertTrue(r["ok"], r)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        plugins.reset()

    def test_the_package_declares_its_entry_point(self):
        meta = tomllib.loads((EXAMPLE / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(meta["project"]["entry-points"]["openpnid.plugins"], {"example_summary": SPEC})
        self.assertEqual(meta["project"]["license"]["text"], "AGPL-3.0-or-later")
        self.assertTrue((EXAMPLE / "openpnid_example_summary" / "help" / "90-example_summary-guide.md").is_file())

    def test_found_accepted_and_not_active(self):
        p = plugins.find("example_summary")
        self.assertIsNotNone(p)
        self.assertTrue(p.ok, p.error)
        self.assertFalse(p.active)
        self.assertEqual(plugins.pages(), {})
        self.assertEqual(sorted(p.rights), ["data", "extend", "read"])

    def test_everything_it_offers(self):
        plugins.set_active("example_summary", True)
        r = ops.run(self.root, "example_summary.class_count", {}, actor="tester")
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["data"]["total"], 3)
        self.assertEqual(r["data"]["classes"][0], {"class": "PU", "items": 2})
        self.assertEqual(ops.run(self.root, "example_summary.class_count", {"unit": "99999"}, actor="tester")["data"]["total"], 0)
        self.assertIn("[example_summary] equipment 30010 Feed tank: no description", plugins.check_findings(self.root))
        from openpnid import design_rules as drc
        by = {x["id"]: x for x in drc.load(self.root)}
        self.assertEqual(by["example_summary.pump-spare"]["origin"], "plugin:example_summary")
        from openpnid.webui import help as hp
        self.assertIn("example_summary-guide", [c["slug"] for c in hp.chapters("en")])
        title, body = plugins.render_page(self.root, "example_summary", "")
        self.assertEqual(title, "[example_summary] Items per class")
        self.assertIn("<td><b>PU</b></td><td>2</td>", body)
        out = plugins.run_export(self.root, "example_summary", "class_count", "tester")
        self.assertEqual(out["files"], ["plugins/example_summary/class_count.csv"])
        self.assertEqual((self.root / "plugins/example_summary/class_count.csv").read_text(encoding="utf-8").splitlines()[:2], ["class,items", "PU,2"])

    def test_the_guide_walks_through_the_example(self):
        guide = (REPO / "docs" / "PLUGINS.md").read_text(encoding="utf-8")
        for text in ("examples/plugin_example", "openpnid.plugins", "OPENPNID_PLUGINS", "plugin_api", "example_summary.class_count",
                     "context.read", "context.run", "proposed", "AGPL", "pip install -e"):
            self.assertIn(text, guide)
        for offer in plugins.OFFERS:
            self.assertIn(f"`{offer}`", guide, offer)
        for right in plugins.RIGHTS:
            self.assertIn(f"`{right}`", guide, right)


if __name__ == "__main__":
    unittest.main()
