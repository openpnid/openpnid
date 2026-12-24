"""0.15.130 (point 82): the proposal of a new class — the closest classes first, everything a class carries in one file
(00_management/class_proposals/), the same file from the page Propose a new class and from the operation class_propose, the draft of
the catalogs for the maintainers (gen/class_proposal.py, the code decided by them)."""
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
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
from openpnid import class_proposal as cp, ops   # noqa: E402

VALUES = {"name": "Lamella clarifier", "description": "settles the solids out of water on inclined plates; clear water over the top, sludge from the hopper",
          "kind": "equipment", "placement": "standalone", "family": "separation", "code_proposed": "LMC", "field": "water treatment",
          "standards": ["EN 12255"], "closest_seen": ["SEP"], "why": "SEP clarifier is a basin with a rake: no plates, no hopper",
          "attributes": ["plate_area; m2; ; required", "sludge_removal; ; scraper/hopper/pump", "overflow_level_trip; m; ; safety"],
          "nozzles": ["inlet; in; 1; raw water", "overflow; out; 1; clarified water", "sludge_out; out; 1"], "symbol_standard": "ISO 10628-2",
          "symbol_size": "20 x 30 mm", "nozzle_places": ["inlet left middle", "overflow right top"], "rules": ["a sludge outlet needs a valve"],
          "example": "after the flocculation tank of a municipal plant"}


class Proposal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-classprop-"))
        env = {k: v for k, v in os.environ.items() if k not in ("OPENPNID_ACTOR", "P15_ACTOR")}
        env.update(PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        for args, cwd in ((("new", "demo", "--code", "15P-DRY", "--name", "Drying demo"), cls.tmp), (("init",), cls.tmp / "demo")):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=300)
            assert r.returncode == 0, r.stderr
        cls.root = cls.tmp / "demo"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_closest_first(self):
        rows = cp.closest("Lamella clarifier", "settles solids from water", "separation")
        self.assertEqual(rows[0]["code"], "SEP")
        self.assertIn("clarifier", rows[0]["why"])
        r = ops.run(self.root, "class_closest", {"name": "rotary drum vacuum filter"}, actor="ai:test")
        self.assertTrue(r["ok"], r)
        self.assertIn("FLT", [x["code"] for x in r["data"]["closest"]])

    def test_problems(self):
        err, warn = cp.problems(cp.build({"name": "x"}))
        self.assertTrue(any("what it does" in e for e in err))
        self.assertTrue(any("your field" in e for e in err))
        err, warn = cp.problems(cp.build(dict(VALUES, code_proposed="PU")))
        self.assertEqual(err, [])
        self.assertTrue(any("already a class of the catalog" in w for w in warn))

    def test_the_operation_writes_a_file_and_nothing_else(self):
        def files():
            return {f: f.stat().st_mtime_ns for f in self.root.rglob("*") if f.is_file() and cp.FOLDER not in f.as_posix()
                    and f.name != "audit.jsonl"}
        before = files()
        r = ops.run(self.root, "class_propose", {"name": "x"}, actor="ai:test")
        self.assertEqual(r["error"]["code"], "missing_parameter")
        r = ops.run(self.root, "class_propose", {"name": "x", "description": "y", "kind": "a machine", "field": "food"}, actor="ai:test")
        self.assertEqual(r["error"]["code"], "incomplete")
        r = ops.run(self.root, "class_propose", VALUES, actor="ai:test", preview=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual(cp.listed(self.root), [])
        r1 = ops.run(self.root, "class_propose", VALUES, actor="ai:test")
        r2 = ops.run(self.root, "class_propose", VALUES, actor="ai:test")
        self.assertTrue(r1["ok"] and r2["ok"], (r1, r2))
        self.assertNotEqual(r1["data"]["file"], r2["data"]["file"])                  # never over another one
        data = json.loads((self.root / r1["data"]["file"]).read_text(encoding="utf-8"))
        self.assertEqual(data["openpnid_class_proposal"], 1)
        self.assertEqual(data["identity"]["code_proposed"], "LMC")
        self.assertEqual(data["attributes"][0], {"key": "plate_area", "unit": "m2", "required": True})
        self.assertEqual(data["attributes"][2]["safety"], True)
        self.assertEqual(data["nozzles"][1], {"role": "overflow", "direction": "out", "count": 1, "description": "clarified water"})
        self.assertEqual(files(), before)                                            # the project is not touched
        for f in cp.listed(self.root):
            f.unlink()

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
            st, _h, body = req("GET", "/propose-class?" + urlencode({"name": "lamella clarifier", "description": "settles solids"}))
            self.assertEqual(st, 200)
            self.assertTrue("The closest classes there are" in body)
            self.assertTrue("<td><b>SEP</b></td>" in body)
            self.assertTrue("What it is" in body and "Nozzles and components" in body)
            st, _h, body = req("POST", "/propose-class", urlencode({"name": "only a name"}))
            self.assertTrue("the proposal is not complete" in body)
            form = {k: ("\n".join(v) if isinstance(v, list) else v) for k, v in VALUES.items()}
            st, _h, body = req("POST", "/propose-class", urlencode(form))
            self.assertEqual(st, 200)
            self.assertTrue("Proposal of the class Lamella clarifier written: 00_management/class_proposals/lamella_clarifier.json" in body)
            self.assertTrue("issues/new?template=new_class.yml" in body)
            st, h, data = req("GET", "/propose-class/file?name=lamella_clarifier.json")
            self.assertEqual(st, 200)
            self.assertEqual(json.loads(data)["identity"]["name"], "Lamella clarifier")
            self.assertEqual(req("GET", "/propose-class/file?name=../project.json")[0], 404)
            self.assertTrue("/propose-class" in req("GET", "/settings")[2])
        finally:
            httpd.shutdown()
            httpd.server_close()
            server.Handler.apps = {}
            for f in cp.listed(self.root):
                f.unlink()

    def test_the_draft_for_the_maintainers(self):
        src = self.tmp / "p.json"
        src.write_text(json.dumps(cp.build(VALUES)), encoding="utf-8")
        run = lambda *a: subprocess.run([sys.executable, str(REPO / "gen" / "class_proposal.py"), *a], capture_output=True, text=True, timeout=120)  # noqa: E731
        self.assertEqual(run(str(src)).returncode, 2)                             # no code: the maintainers decide it
        self.assertEqual(run(str(src), "--code", "PU", "--out", str(self.tmp / "d0")).returncode, 1)     # a code there is
        r = run(str(src), "--code", "LMC", "--out", str(self.tmp / "d"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        d = self.tmp / "d"
        self.assertEqual(json.loads((d / "equipment_catalog.draft.json").read_text())["codes"], {"LMC": "Lamella clarifier"})
        attrs = json.loads((d / "attr_catalog.draft.json").read_text())["classes"]["LMC"]["attrs"]
        self.assertEqual([a["key"] for a in attrs], ["plate_area", "sludge_removal", "overflow_level_trip"])
        comp = json.loads((d / "component_catalog.draft.json").read_text())
        self.assertIn("sludge_out", comp["roles (new, to review)"])
        self.assertIn("<shape name=\"lmc\"", (d / "stencil_lmc.xml").read_text())
        self.assertIn("SEP", (d / "README.md").read_text())


if __name__ == "__main__":
    unittest.main()
