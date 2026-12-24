"""0.15.129 (point 81, step 2): pages of the dashboard and exports offered by an active plugin — /plugin/<name>/<path> with a link
in the menu, a page that fails said in its place, an export that writes only in plugins/<name>/ of the project (right data), a file
named outside refused, the command openpnid plugins export."""
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
from openpnid import ops, plugins, project as prj   # noqa: E402

LIST = "fake_plugins:pager,fake_plugins:exports_without_data"


class PagesAndExports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-plugpages-"))
        env = {k: v for k, v in os.environ.items() if k not in ("OPENPNID_ACTOR", "P15_ACTOR")}
        env.update(PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8", XDG_CONFIG_HOME=str(cls.tmp / "xdg"), XDG_DATA_HOME=str(cls.tmp / "xdgdata"))
        cls.env = env
        for args, cwd in ((("new", "demo", "--code", "15P-DRY", "--name", "Drying demo"), cls.tmp), (("init",), cls.tmp / "demo")):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=300)
            assert r.returncode == 0, r.stderr
        cls.root = cls.tmp / "demo"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        cfg = self.tmp / "config"
        self.patches = [mock.patch.dict(os.environ, {"OPENPNID_PLUGINS": LIST, "XDG_CONFIG_HOME": str(self.tmp / "xdg"),
                                                     "XDG_DATA_HOME": str(self.tmp / "xdgdata")}),
                        mock.patch.object(prj, "CONFIG_DIR", cfg), mock.patch.object(prj, "CONFIG_FILE", cfg / "config.json")]
        for p in self.patches:
            p.start()
        prj.CONFIG_FILE.unlink(missing_ok=True)                       # nothing active at the start of a test
        plugins.reset()
        if not ops.run(self.root, "equipment", {}).get("data", {}).get("equipment"):
            self.assertTrue(ops.run(self.root, "units_add", {"cells": [{"code": "30", "name": "Process"}],
                                                             "units": [{"cell": "30", "code": "010", "name": "Drying"}]}, actor="tester")["ok"])
            self.assertTrue(ops.run(self.root, "equipment_add", {"unit": "30010", "name": "Feed tank"}, actor="tester")["ok"])

    def tearDown(self):
        for p in self.patches:
            p.stop()
        plugins.reset()

    def test_manifest_exports_need_the_right_data(self):
        by = {p.name: p for p in plugins.discover()}
        self.assertTrue(by["pager"].ok)
        self.assertIn("without asking for the right data", by["nodata"].error)

    def test_installed_is_not_active(self):
        self.assertEqual(plugins.pages(), {})
        self.assertEqual(plugins.exports(), {})
        with self.assertRaises(ValueError):
            plugins.run_export(self.root, "pager", "equipment_list")

    def test_export_writes_only_in_its_folder(self):
        plugins.set_active("pager", True)
        r = plugins.run_export(self.root, "pager", "equipment_list", "tester")
        self.assertEqual(r["folder"], "plugins/pager")
        self.assertEqual(r["files"], ["plugins/pager/equipment.txt"])
        self.assertIn("Feed tank", (self.root / "plugins/pager/equipment.txt").read_text(encoding="utf-8"))
        with self.assertRaises(ValueError) as e:
            plugins.run_export(self.root, "pager", "escape")
        self.assertIn("outside its folder plugins/pager/", str(e.exception))
        audit = (self.root / "00_management/audit.jsonl").read_text(encoding="utf-8")
        self.assertIn("export equipment_list of the plugin pager", audit)
        self.assertTrue(any("Bad Path" in n for n in plugins.find("pager").notes) or plugins.pages())

    def test_pages_in_the_dashboard(self):
        from http.server import ThreadingHTTPServer
        from openpnid.webui import server
        plugins.set_active("pager", True)
        server.Handler.apps = {}
        app = server.open_app(server.Handler.apps, root=self.root)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()

        def req(method, path, body=None):
            con = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=120)
            con.request(method, f"/p/{app.code}{path}", body=body, headers={"Content-Type": "application/x-www-form-urlencoded"} if body is not None else {})
            r = con.getresponse()
            out = (r.status, dict(r.getheaders()), r.read().decode("utf-8"))
            con.close()
            return out
        try:
            st, _h, body = req("GET", "/tree")
            self.assertTrue(f"href='/p/{app.code}/plugin/pager'" in body)                 # the link in the menu
            st, _h, body = req("GET", "/plugin/pager")
            self.assertEqual(st, 200)
            self.assertTrue("[pager] Summary" in body)
            self.assertTrue("Equipment in the project: <b>1</b>" in body)
            self.assertTrue("/plugin/pager/export" in body)                               # the exports, on the first page
            st, _h, body = req("GET", "/plugin/pager/broken")
            self.assertEqual(st, 200)
            self.assertTrue("the page of the plugin pager failed: RuntimeError: a page that breaks" in body)
            self.assertEqual(req("GET", "/plugin/pager/nothing")[0], 404)
            self.assertEqual(req("GET", "/plugin/other")[0], 404)
            (self.root / "plugins/pager/equipment.txt").unlink(missing_ok=True)
            st, h, _b = req("POST", "/plugin/pager/export", "export=equipment_list")
            self.assertEqual(st, 303)
            self.assertTrue((self.root / "plugins/pager/equipment.txt").is_file())
        finally:
            httpd.shutdown()
            httpd.server_close()
            server.Handler.apps = {}

    def test_the_command(self):
        plugins.set_active("pager", True)
        env = dict(self.env, PYTHONPATH=os.pathsep.join([str(REPO), str(REPO / "tests")]), OPENPNID_PLUGINS=LIST,
                   XDG_CONFIG_HOME=str(self.tmp / "config"))      # 0.16.10: no replace — it made /tmp-plugpages-…, refused to a normal user
        cfgdir = Path(env["XDG_CONFIG_HOME"]) / "openpnid"
        cfgdir.mkdir(parents=True, exist_ok=True)
        (cfgdir / "config.json").write_text(json.dumps({"plugins": ["pager"]}), encoding="utf-8")
        run = lambda *a: subprocess.run([sys.executable, "-m", "openpnid", "plugins", *a], cwd=self.root, env=env, capture_output=True,   # noqa: E731
                                        text=True, encoding="utf-8", timeout=120)
        r = run("export", "pager")
        self.assertIn("equipment_list", r.stdout)
        r = run("export", "pager", "equipment_list")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("plugins/pager/equipment.txt", r.stdout)


if __name__ == "__main__":
    unittest.main()
