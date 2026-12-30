"""0.15.131 (IDEA 75): the menu File — New project…, Open project…, Recent projects, Create a fork…, Close project — the panel of the
folders drawn by OpenPnID (folders with project.json marked, New folder, Choose this folder) and the operations project_fork,
project_open, project_close."""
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
from urllib.parse import quote, urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO, ai_writes_directly   # noqa: E402
from openpnid import ops, project as prj   # noqa: E402


class FileMenu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-filemenu-"))
        env = {k: v for k, v in os.environ.items() if k not in ("OPENPNID_ACTOR", "P15_ACTOR")}
        env.update(PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        for args, cwd in ((("new", "demo", "--code", "15P-DRY", "--name", "Drying demo"), cls.tmp), (("init",), cls.tmp / "demo")):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=300)
            assert r.returncode == 0, r.stderr
        cls.root = cls.tmp / "demo"
        ai_writes_directly(cls.root)
        (cls.tmp / "place").mkdir()
        from http.server import ThreadingHTTPServer
        from openpnid.webui import server
        cls.server = server
        server.Handler.apps = {}
        cls.app = server.open_app(server.Handler.apps, root=cls.root)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.server.Handler.apps = {}
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def req(self, method, path, body=None):
        con = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=120)
        con.request(method, path, body=body, headers={"Content-Type": "application/x-www-form-urlencoded"} if body is not None else {})
        r = con.getresponse()
        out = (r.status, dict(r.getheaders()), r.read().decode("utf-8"))
        con.close()
        return out

    def test_the_menu_on_every_page(self):
        body = self.req("GET", f"/p/{self.app.code}/tree")[2]
        self.assertTrue("<details class='filemenu'><summary>File</summary>" in body)
        for item in ("New project…", "Open project…", "Create a fork…", "Close project"):
            self.assertTrue(item in body, item)
        self.assertTrue("href='/folders?for=open'" in body)                  # global: no project prefix
        body = self.req("GET", "/projects")[2]
        self.assertTrue("Open project…" in body and "Create a fork…" not in body)

    def test_the_panel_of_the_folders(self):
        st, _h, body = self.req("GET", "/folders?" + urlencode({"path": str(self.tmp), "for": "open"}))
        self.assertEqual(st, 200)
        self.assertTrue("📁 demo</a><b> ★</b>" in body)                       # a project folder is marked
        self.assertTrue("📁 place</a><b></b>" in body)
        st, h, _b = self.req("POST", "/folders/new", urlencode({"parent": str(self.tmp / "place"), "name": "new one", "for": "new"}))
        self.assertEqual(st, 303)
        self.assertTrue((self.tmp / "place" / "new one").is_dir())
        self.assertTrue("made=" in h["Location"])
        body = self.req("POST", "/folders/new", urlencode({"parent": str(self.tmp / "place"), "name": "../x", "for": "new"}))[2]
        self.assertTrue("folder name &#x27;../x&#x27;" in body)
        body = self.req("GET", "/folders?" + urlencode({"path": str(self.tmp / "place"), "for": "new"}))[2]
        self.assertTrue(f"/projects?path={quote((self.tmp / 'place').resolve().as_posix())}#new" in body)
        body = self.req("GET", "/projects?" + urlencode({"path": "/somewhere/new"}))[2]
        self.assertTrue("value='/somewhere/new'" in body)                    # the folder chosen, in the form of the new project
        body = self.req("GET", "/folders?" + urlencode({"path": str(self.tmp), "for": "fork", "code": self.app.code}))[2]
        self.assertTrue(f"/p/{self.app.code}/save-as?parent=" in body)
        body = self.req("GET", f"/p/{self.app.code}/save-as?parent=" + quote(str(self.tmp / "place")))[2]
        self.assertTrue(f"value='{(self.tmp / 'place' / 'demo_fork').as_posix()}'" in body)

    def test_close_project(self):
        prj.mark_open(self.root, "tester")
        self.assertIsNotNone(prj.read_open(self.root))
        st, h, _b = self.req("POST", "/close-project", urlencode({"code": self.app.code}))
        self.assertEqual(st, 303)
        self.assertEqual(h["Location"], "/projects")
        self.assertIsNone(prj.read_open(self.root))
        self.assertNotIn(self.app.code, self.server.Handler.apps)
        self.server.open_app(self.server.Handler.apps, root=self.root)

    def test_the_operations(self):
        r = ops.run(self.root, "project_open", {"folder": str(self.root / "03_schematics")}, actor="ai:test")
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["data"]["code"], "15P-DRY")
        self.assertFalse(ops.run(self.root, "project_open", {"folder": str(self.tmp / "place")}, actor="ai:test")["ok"])
        r = ops.run(self.root, "project_fork", {"folder": str(self.root / "inside")}, actor="ai:test")
        self.assertFalse(r["ok"])                                             # never inside the project
        dest = self.tmp / "forked"
        r = ops.run(self.root, "project_fork", {"folder": str(dest), "code": "15P-FRK", "name": "Fork demo"}, actor="ai:test", preview=True)
        self.assertTrue(r["ok"], r)
        self.assertFalse(dest.exists())
        r = ops.run(self.root, "project_fork", {"folder": str(dest), "code": "15P-FRK", "name": "Fork demo"}, actor="ai:test")
        self.assertTrue(r["ok"], r)
        self.assertEqual(json.loads((dest / "project.json").read_text(encoding="utf-8"))["project"]["code"], "15P-FRK")
        self.assertEqual(json.loads((self.root / "project.json").read_text(encoding="utf-8"))["project"]["code"], "15P-DRY")
        prj.mark_open(self.root, "tester")
        self.assertTrue(ops.run(self.root, "project_close", {}, actor="ai:test")["ok"])
        self.assertIsNone(prj.read_open(self.root))


if __name__ == "__main__":
    unittest.main()
