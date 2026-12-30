"""Shared helpers of the regression suite (0.10.15). Run from the toolchain root:  python3 -m unittest discover tests

Every test works on a COPY of a project in a temporary folder:
  * tests/fixtures/reference/  the model files of the reference project (frozen at 0.10.14), no database; it stays in the
                                private repository: the public one is exported without it (gen/make_public.py);
  * P15_SKID=/path/to/project  optional: the real project folder instead of the fixture (copied, never touched).
The registry of known projects and the blueprint library go to a temporary XDG folder: the user's own
~/.config/openpnid and ~/.local/share/openpnid are never read nor written by the tests.
"""

import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlencode

REPO = Path(__file__).resolve().parent.parent
FIXTURES = REPO / "tests" / "fixtures"
FIXTURE = FIXTURES / "reference"

_XDG = Path(tempfile.mkdtemp(prefix="openpnid-tests-xdg-"))
os.environ["XDG_CONFIG_HOME"] = str(_XDG / "config")       # before importing OpenPnID: project.py reads it at import
os.environ["XDG_DATA_HOME"] = str(_XDG / "data")
os.environ["P15_USER"] = "test"
if os.environ.get("OPENPNID_TEST_DRAWIO") != "1":            # 0.16.39 (issue #9): never the draw.io of this computer, unless asked
    os.environ["OPENPNID_DRAWIO_FIND"] = "0"                   # (a snap that cannot read /tmp made every export wait ~5 s and fail)
os.environ["OPENPNID_ALLOW_RENUMBER"] = "1"                    # the fixture is a project of before 0.12.5 (no tags in the files)
os.environ.pop("P15_PROJECT", None)
sys.path.insert(0, str(REPO))

MODEL_ORDER = ("bfd", "pfd", "bal", "ctrl", "team", "piping")   # the load order of the chain


class Project:
    """A throw-away copy of a project. cli() runs the real command line, like the dashboard does."""

    def __init__(self, source: Path | None = None, with_db: bool = False):
        source = Path(source or os.environ.get("P15_SKID") or FIXTURE)
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-test-"))
        self.root = self.tmp / "project"
        shutil.copytree(source, self.root, ignore=shutil.ignore_patterns("__pycache__", "*.bak", ".$*"))
        self.config = json.loads((self.root / "project.json").read_text(encoding="utf-8"))
        if not with_db:
            db = self.root / self.config["toolchain"]["db"]
            for p in (db, db.with_name(db.name + "-wal"), db.with_name(db.name + "-shm")):
                p.unlink(missing_ok=True)

    # --------------------------------------------------------------- files
    def path(self, key: str) -> Path:
        self.config = json.loads((self.root / "project.json").read_text(encoding="utf-8"))     # init may add model paths
        from openpnid.db import ProjectDB
        return self.root / self.config["toolchain"]["models"].get(key, ProjectDB.DEFAULT_MODELS[key])

    def model(self, key: str) -> dict:
        return json.loads(self.path(key).read_text(encoding="utf-8"))

    def write_model(self, key: str, data: dict) -> None:
        self.path(key).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # ----------------------------------------------------------------- CLI
    def cli(self, *args, ok: bool = True) -> subprocess.CompletedProcess:
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=self.root, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        if ok and r.returncode != 0:
            raise AssertionError(f"OpenPnID {' '.join(args)} failed ({r.returncode}):\n{r.stdout}\n{r.stderr}")
        return r

    def move_drawn(self, cid: str, x: float, y: float) -> None:
        """A symbol of the P&ID moved by hand in draw.io (page coordinates of its geometry)."""
        import xml.etree.ElementTree as ET
        f = next((self.root / "03_schematics/pid").glob("*.drawio"))
        tree = ET.parse(f)
        g = next(o for o in tree.getroot().iter("object") if o.get("id") == cid).find("mxCell/mxGeometry")
        g.set("x", str(x))
        g.set("y", str(y))
        tree.write(f, encoding="utf-8", xml_declaration=True)

    def load(self, key: str, prune: bool = True, ok: bool = True) -> subprocess.CompletedProcess:
        return self.cli("load", str(self.path(key).relative_to(self.root).as_posix()), *(["--prune"] if prune else []), ok=ok)

    def load_all(self) -> None:
        self.cli("init")
        for k in MODEL_ORDER:
            if self.path(k).exists():
                self.load(k)

    def db(self):
        from openpnid.db import ProjectDB
        return ProjectDB(self.root)

    def query(self, sql: str, args=()) -> list:
        db = self.db()
        try:
            return [tuple(r) for r in db.con.execute(sql, args).fetchall()]
        finally:
            db.con.close()

    def grid_layout(self) -> None:
        """0.15.83: the first drawing of a page in rows (the layout of before 0.15.83), for the tests built on it."""
        cfg = json.loads((self.root / "project.json").read_text(encoding="utf-8"))
        cfg.setdefault("drawings", {})["first_layout"] = "grid"
        (self.root / "project.json").write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def cleanup(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)


class Web:
    """The dashboard on a free port, in a thread, on a Project. get()/post() return (status, headers, body)."""

    def __init__(self, project: Project):
        from openpnid.webui import server
        from http.server import ThreadingHTTPServer
        self.server_mod = server
        server.Handler.apps = {}
        app = server.open_app(server.Handler.apps, root=project.root)
        server.Handler.default_code = app.code
        self.code = app.code
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.cookies: dict[str, str] = {}      # 0.11.8: one Web = one browser session (cookie p15_sid and p15_user kept)

    def new_session(self) -> None:
        """Forget the cookies: the next request is another browser (another session state)."""
        self.cookies = {}

    def _req(self, method: str, path: str, body: str | None = None):
        con = http.client.HTTPConnection("127.0.0.1", self.port, timeout=300)
        headers = {"Content-Type": "application/x-www-form-urlencoded"} if body is not None else {}
        if self.cookies:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        con.request(method, path[1:] if path.startswith("!") else f"/p/{self.code}{path}", body=body, headers=headers)     # '!/login': no project prefix
        r = con.getresponse()
        for h, v in r.getheaders():
            if h.lower() == "set-cookie":
                k, _sep, rest = v.partition("=")
                val = rest.split(";")[0]
                if "Max-Age=0" in rest or not val:
                    self.cookies.pop(k.strip(), None)
                else:
                    self.cookies[k.strip()] = val
        out = (r.status, dict(r.getheaders()), r.read().decode("utf-8", "replace"))
        con.close()
        return out

    def get(self, path: str):
        return self._req("GET", path)

    def post(self, path: str, fields: dict | list):
        return self._req("POST", path, urlencode(fields, doseq=True))

    def wait_job(self, timeout: float = 180) -> dict:
        """0.13.10: the commands of the dashboard that are not a Load run in the background: waits until the job has ended and
        returns its state (GET /job)."""
        import json
        import time
        end = time.time() + timeout
        while True:
            _s, _h, body = self.get("/job")
            state = json.loads(body)
            if not state.get("running"):
                return state
            if time.time() > end:
                raise TimeoutError("the background job did not end")
            time.sleep(0.1)

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


class ProjectCase(unittest.TestCase):
    """A loaded copy of the fixture for each test class (setUpClass); tests that change files make their own copy."""
    loaded = True

    @classmethod
    def setUpClass(cls):
        cls.p = Project()
        if cls.loaded:
            cls.p.load_all()

    @classmethod
    def tearDownClass(cls):
        cls.p.cleanup()


# ----------------------------------------------------------------- forms of the dashboard pages (0.15.116: moved here from
# test_guided and test_removal, so that test_worked_example needs only this module and goes to the public repository)
def forms(body: str, action: str) -> list[dict]:
    """The hidden fields of every form of the page that posts to `action`."""
    out = []
    for f in re.findall(r"<form[^>]*action='[^']*%s'[^>]*>(.*?)</form>" % re.escape(action), body, re.S):
        d = dict(re.findall(r"<input type='hidden' name='([^']+)' value='([^']*)'", f))
        b = re.search(r"<button[^>]*name='([^']+)' value='([^']*)'", f)
        if b:
            d[b[1]] = b[2]
        out.append(d)
    return out


def form_fields(body: str, action_ends: str) -> list:
    """The fields of the form of a page as a browser would post them: [(name, value)]."""
    from html.parser import HTMLParser

    class P(HTMLParser):
        def __init__(self):
            super().__init__()
            self.on, self.out, self.sel, self.ta, self.opt = False, [], None, None, None

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if tag == "form":
                self.on = (a.get("action") or "").endswith(action_ends)
            if not self.on:
                return
            if tag == "input" and a.get("name") and a.get("type") not in ("submit", "button"):
                if a.get("type") in ("checkbox", "radio") and "checked" not in a:
                    return
                self.out.append([a["name"], a.get("value") or ""])
            elif tag == "select" and a.get("name"):
                self.sel = [a["name"], None, None]
            elif tag == "option" and self.sel is not None:
                self._close_option()
                self.opt = [a.get("value"), "selected" in a, ""]            # an option without a value: its text is the value
            elif tag == "textarea" and a.get("name"):
                self.ta = [a["name"], ""]

        def handle_data(self, data):
            if self.ta is not None:
                self.ta[1] += data
            if self.opt is not None:
                self.opt[2] += data

        def _close_option(self):
            if self.opt is not None and self.sel is not None:
                val = self.opt[0] if self.opt[0] is not None else self.opt[2]
                if self.sel[2] is None:
                    self.sel[2] = val
                if self.opt[1]:
                    self.sel[1] = val
            self.opt = None

        def handle_endtag(self, tag):
            if tag in ("option", "select"):
                self._close_option()
            if tag == "form":
                self.on = False
            elif tag == "select" and self.sel is not None:
                self.out.append([self.sel[0], self.sel[1] if self.sel[1] is not None else (self.sel[2] or "")])
                self.sel = None
            elif tag == "textarea" and self.ta is not None:
                self.out.append(self.ta)
                self.ta = None
    ps = P()
    ps.feed(body)
    return [tuple(x) for x in ps.out]


def ai_writes_directly(root) -> None:
    """0.16.60 (LISTA 86): a new project has "The AI proposes, I accept" on. A test of what an AI writes by itself turns it off."""
    f = Path(root) / "00_management" / "assistant.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text('{"propose": false}\n', encoding="utf-8")
