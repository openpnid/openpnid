"""0.16.15 (point 89, steps 1 and 3): a P&ID read from a file enters through the operations, every value proposed — the operation
dexpi_import (a DEXPI file of the project folder; an AI reads nothing outside it), the importer door of the plugins (importers,
file_import: the example plugin of examples/plugin_example takes a DEXPI file as it is) and the page Import from a file."""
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
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO, ai_writes_directly   # noqa: E402
from openpnid import ops, plugins, project as prj   # noqa: E402

SMALL = Path(__file__).resolve().parent / "dexpi2" / "drying_demo.dexpi.xml"
EXAMPLE = REPO / "examples" / "plugin_example"
AI = "ai:test"


class FileImport(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-fileimport-"))
        env = {k: v for k, v in os.environ.items() if k not in ("OPENPNID_ACTOR", "P15_ACTOR")}
        env.update(PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8", XDG_CONFIG_HOME=str(self.tmp / "xdg"), XDG_DATA_HOME=str(self.tmp / "xdgdata"))
        for args, cwd in ((("new", "imp", "--code", "15P-DRY", "--name", "Drying demo"), self.tmp), (("init",), self.tmp / "imp")):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=300)
            self.assertEqual(r.returncode, 0, r.stderr)
        ai_writes_directly(self.tmp / "imp")
        self.root = self.tmp / "imp"
        cfg = self.tmp / "config"
        sys.path.insert(0, str(EXAMPLE))
        self.patches = [mock.patch.dict(os.environ, {"OPENPNID_PLUGINS": "openpnid_example_summary:plugin", "XDG_CONFIG_HOME": str(self.tmp / "xdg"),
                                                     "XDG_DATA_HOME": str(self.tmp / "xdgdata")}),
                        mock.patch.object(prj, "CONFIG_DIR", cfg), mock.patch.object(prj, "CONFIG_FILE", cfg / "config.json")]
        for p in self.patches:
            p.start()
        plugins.reset()
        r = ops.run(self.root, "units_add", {"cells": [{"code": "30", "name": "Process"}], "units": [{"cell": "30", "code": "010", "name": "Drying"}]}, actor="engineer")
        self.assertTrue(r["ok"], r)
        ops.run(self.root, "piping_setup", {"pipe_classes": ["A1"]}, actor="engineer")
        (self.root / "00_incoming").mkdir()
        shutil.copy(SMALL, self.root / "00_incoming" / "drying_demo.dexpi.xml")

    def tearDown(self):
        for p in self.patches:
            p.stop()
        plugins.reset()
        if str(EXAMPLE) in sys.path:
            sys.path.remove(str(EXAMPLE))
        shutil.rmtree(self.tmp, ignore_errors=True)

    def pfd_subs(self):
        f = self.root / "03_schematics/pfd/pfd_model.json"
        pfd = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        return [s for e in pfd.get("equipment", []) for s in e.get("sub", [])]

    def test_dexpi_import_by_an_ai(self):
        r = ops.run(self.root, "dexpi_import", {"file": str(SMALL), "unit": "30010"}, actor=AI, preview=True)
        self.assertFalse(r["ok"])
        self.assertEqual(r["error"]["code"], "outside_project")                     # an AI reads only inside the project folder
        r = ops.run(self.root, "dexpi_import", {"file": "00_incoming/drying_demo.dexpi.xml", "unit": "30099"}, actor=AI, preview=True)
        self.assertEqual(r["error"]["code"], "unknown_unit")
        r = ops.run(self.root, "dexpi_import", {"file": "00_incoming/drying_demo.dexpi.xml", "unit": "30010"}, actor=AI, preview=True)
        self.assertTrue(r["ok"], r)
        self.assertIn("3 equipment", r["changes"][0])
        self.assertEqual(self.pfd_subs(), [])                                       # a preview writes nothing
        r = ops.run(self.root, "dexpi_import", {"file": "00_incoming/drying_demo.dexpi.xml", "unit": "30010"}, actor=AI)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["data"]["lines"], 6)
        fv = next(s for s in self.pfd_subs() if s.get("tag_client") == "FV-101")
        self.assertEqual(fv["class"], "FV")
        self.assertEqual(fv["attrs"]["fail_position"], ["FC (fail close)", None, "assumption", "proposed"])     # [value, uom, source, status]
        self.assertTrue(fv.get("tag"))                                              # loaded: the tag given by the program
        piping = json.loads((self.root / "03_schematics/pid/piping_model.json").read_text(encoding="utf-8"))
        self.assertEqual(len(piping["lines"]), 6)
        self.assertTrue(r["saved"])
        self.assertIn("ai:test", json.dumps(r))

    def test_a_person_imports_proposed_too(self):
        r = ops.run(self.root, "dexpi_import", {"file": str(SMALL), "unit": "30010"}, actor="engineer")
        self.assertTrue(r["ok"], r)
        fv = next(s for s in self.pfd_subs() if s.get("tag_client") == "FV-101")
        self.assertEqual(fv["attrs"]["fail_position"][3], "proposed")               # a reading is never confirmed, whoever imports it

    def test_not_dexpi(self):
        (self.root / "00_incoming" / "x.xml").write_text("<a/>", encoding="utf-8")
        r = ops.run(self.root, "dexpi_import", {"file": "00_incoming/x.xml", "unit": "30010"}, actor=AI, preview=True)
        self.assertEqual(r["error"]["code"], "not_dexpi")

    def test_the_importer_of_a_plugin(self):
        self.assertEqual(ops.run(self.root, "importers", {}, actor=AI)["data"]["importers"], [])      # installed is not active
        plugins.set_active("example_summary", True)
        rows = ops.run(self.root, "importers", {}, actor=AI)["data"]["importers"]
        self.assertEqual(rows, [{"plugin": "example_summary", "importer": "dexpi_file", "title": "A DEXPI file, as it is", "extensions": [".xml"]}])
        params = {"plugin": "example_summary", "importer": "dexpi_file", "file": "00_incoming/drying_demo.dexpi.xml", "unit": "30010"}
        r = ops.run(self.root, "file_import", params, actor=AI, preview=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["data"]["reading"], "plugins/example_summary/drying_demo.dexpi.reading.dexpi.xml")
        self.assertEqual(self.pfd_subs(), [])
        r = ops.run(self.root, "file_import", dict(params, importer="pdf_reader"), actor=AI, preview=True)
        self.assertEqual(r["error"]["code"], "importer_failed")
        r = ops.run(self.root, "file_import", params, actor=AI)
        self.assertTrue(r["ok"], r)
        self.assertEqual({s.get("tag_client") for s in self.pfd_subs()} >= {"TK-001", "P-001", "DY-001", "FV-101"}, True)

    def test_the_page(self):
        from http.server import ThreadingHTTPServer
        from openpnid.webui import server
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
            st, _h, body = req("GET", "/import-file")
            self.assertEqual(st, 200)
            self.assertTrue("No active plugin offers an importer" in body)
            st, _h, body = req("GET", "/dexpi")
            self.assertTrue("/import-file" in body)                                  # reached from the page DEXPI
            plugins.set_active("example_summary", True)
            st, _h, body = req("GET", "/import-file")
            self.assertTrue("[example_summary] A DEXPI file, as it is" in body)
            form = {"importer": "example_summary:dexpi_file", "file": str(self.root / "00_incoming" / "drying_demo.dexpi.xml"), "unit": "30010"}
            st, _h, body = req("POST", "/import-file", urlencode(dict(form, go="read")))
            self.assertEqual(st, 200)
            self.assertTrue("What it would add" in body)
            self.assertEqual(self.pfd_subs(), [])
            st, h, _b = req("POST", "/import-file", urlencode(dict(form, go="import")))
            self.assertEqual(st, 303)
            fv = next(s for s in self.pfd_subs() if s.get("tag_client") == "FV-101")
            self.assertEqual(fv["attrs"]["fail_position"][3], "proposed")
        finally:
            httpd.shutdown()
            httpd.server_close()
            server.Handler.apps = {}

    def test_the_page_with_an_upload(self):
        """0.17.1 (decision of 30/12): the file chosen in the browser is uploaded, kept in 01_documents/imports and read from there."""
        from http.server import ThreadingHTTPServer
        from openpnid.webui import server
        plugins.set_active("example_summary", True)
        server.Handler.apps = {}
        app = server.open_app(server.Handler.apps, root=self.root)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        data = (self.root / "00_incoming" / "drying_demo.dexpi.xml").read_bytes()
        bound = "----openpnidtest"
        parts = []
        for k, v in (("importer", "example_summary:dexpi_file"), ("file", ""), ("unit", "30010"), ("go", "read")):
            parts.append(f'--{bound}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        parts.append(f'--{bound}\r\nContent-Disposition: form-data; name="upload"; filename="drawing from the client.dexpi.xml"\r\n'
                     f"Content-Type: application/xml\r\n\r\n".encode() + data + b"\r\n")
        body = b"".join(parts) + f"--{bound}--\r\n".encode()
        try:
            con = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=120)
            con.request("POST", f"/p/{app.code}/import-file", body=body, headers={"Content-Type": f"multipart/form-data; boundary={bound}"})
            r = con.getresponse()
            page = r.read().decode("utf-8")
            con.close()
            self.assertEqual(200, r.status)
            self.assertIn("What it would add", page)
            kept = list((self.root / "01_documents" / "imports").glob("*_drawing from the client.dexpi.xml"))
            self.assertEqual(1, len(kept))
            self.assertEqual(data, kept[0].read_bytes())
            self.assertEqual(self.pfd_subs(), [])
        finally:
            httpd.shutdown()
            httpd.server_close()
            server.Handler.apps = {}


if __name__ == "__main__":
    unittest.main()
