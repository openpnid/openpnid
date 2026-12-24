"""0.15.127 (point 83): updates for the users — asked, never automatic. A GitHub of our own (no network in the tests): the check, the
choice of this computer, Update of an unpacked folder (archive checked against its SHA-256, the version of before kept, Back) and of
a clone (git pull, Back), the question and the strip in the dashboard, the safety copy of a project before the upgrade of its
database."""
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
from openpnid import __version__, project as prj, updates as up   # noqa: E402


def release(version: str, data: bytes | None = None, digest: str | None = None, name: str | None = None, sums: bool = False) -> dict:
    """What api.github.com answers for the latest release."""
    name = name or f"openpnid-{version}.zip"
    assets = []
    if data is not None:
        a = {"name": name, "browser_download_url": f"https://example.invalid/{name}"}
        if digest is not False:
            a["digest"] = digest or ("sha256:" + hashlib.sha256(data).hexdigest())
        assets.append(a)
    if sums:
        assets.append({"name": "SHA256SUMS", "browser_download_url": "https://example.invalid/SHA256SUMS"})
    return {"tag_name": f"v{version}", "html_url": f"https://github.com/openpnid/openpnid/releases/tag/v{version}",
            "body": f"## {version}\n\n- **Something new** for the user.", "published_at": "2026-12-24T10:00:00Z", "assets": assets}


def program(folder: Path, version: str, extra: str = "") -> Path:
    """A folder of the program as an unpacked archive: pyproject.toml, openpnid/__init__.py, a file of the package."""
    (folder / "openpnid").mkdir(parents=True, exist_ok=True)
    (folder / "pyproject.toml").write_text(f'[project]\nname = "openpnid"\nversion = "{version}"\n{extra}', encoding="utf-8")
    (folder / "openpnid" / "__init__.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
    (folder / "openpnid" / "code.py").write_text(f"WHO = '{version}'\n", encoding="utf-8")
    return folder


def archive(version: str, top: str | None = None, extra: str = "", evil: bool = False) -> bytes:
    with tempfile.TemporaryDirectory() as t:
        src = program(Path(t) / (top or f"openpnid-{version}"), version, extra)
        (src / "openpnid" / f"new_in_{version.replace('.', '_')}.py").write_text("X = 1\n", encoding="utf-8")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for f in sorted(src.rglob("*")):
                if f.is_file():
                    zf.write(f, f.relative_to(Path(t)).as_posix())
            if evil:
                zf.writestr("../outside.txt", "no")
        return buf.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-updates-"))
        cfg = self.tmp / "config"
        self.patches = [mock.patch.object(prj, "CONFIG_DIR", cfg), mock.patch.object(prj, "CONFIG_FILE", cfg / "config.json"),
                        mock.patch.object(prj, "DATA_DIR", self.tmp / "data")]
        for p in self.patches:
            p.start()
        self.runs = []

    def tearDown(self):
        for p in self.patches:
            p.stop()
        up.STATE.reset()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def runner(self, cmd, cwd):
        self.runs.append((list(cmd), cwd))
        if cmd[:1] == ["git"]:
            p = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True)
            return p.returncode, p.stdout + p.stderr
        return 0, "pip: ok"


class CheckAndChoice(Base):
    def test_versions(self):
        self.assertTrue(up.is_newer("v0.15.200", "0.15.127"))
        self.assertTrue(up.is_newer("0.16", "0.15.999"))
        self.assertFalse(up.is_newer("0.15.127", "0.15.127"))
        self.assertFalse(up.is_newer("0.15.9", "0.15.10"))
        self.assertEqual(up.version_key("0.16.0"), up.version_key("0.16"))

    def test_check_reads_the_latest_release_and_sends_nothing(self):
        seen = []

        def fetch(url):
            seen.append(url)
            return release("99.0.0", b"zip")
        r = up.check(fetch)
        self.assertEqual(seen, [up.RELEASES_API])                    # one address, nothing of the projects in it
        self.assertTrue(r["newer"])
        self.assertEqual(r["latest"], "99.0.0")
        self.assertIn("Something new", r["notes"])
        self.assertEqual(r["zip"]["name"], "openpnid-99.0.0.zip")
        self.assertFalse(up.check(lambda url: release(__version__))["newer"])
        with self.assertRaises(up.UpdateError):
            up.check(lambda url: {"message": "Not Found"})

    def test_user_agent_only_name_and_version(self):
        self.assertEqual(up._user_agent(), f"OpenPnID/{__version__} (update check)")

    def test_choice_of_this_computer(self):
        self.assertEqual(up.choice(), "ask")                          # default: the question at every start
        up.set_choice("never")
        self.assertEqual(json.loads(prj.CONFIG_FILE.read_text())["update_check"], "never")
        up.set_choice("ask")
        self.assertNotIn("update_check", json.loads(prj.CONFIG_FILE.read_text()))
        with self.assertRaises(ValueError):
            up.set_choice("daily")                                    # nothing automatic exists
        self.assertEqual(up.choice({"update_check": "weird"}), "ask")

    def test_start_of_the_dashboard(self):
        calls = []
        st = up.State()
        st.start({}, fetch=lambda u: calls.append(u) or release("99.0.0"), background=False)
        self.assertTrue(st.asking)                                    # ask: the question, no check
        self.assertEqual(calls, [])
        st.start({"update_check": "never"}, fetch=lambda u: calls.append(u) or release("99.0.0"), background=False)
        self.assertFalse(st.asking)
        self.assertEqual(calls, [])
        st.start({"update_check": "at_start"}, fetch=lambda u: calls.append(u) or release("99.0.0"), background=False)
        self.assertFalse(st.asking)
        self.assertEqual(len(calls), 1)                               # once, at the start
        self.assertTrue(st.result["newer"])

    def test_version_seen_and_the_notes_since(self):
        from openpnid.webui import updates_page as upg
        self.assertIsNone(up.note_version_seen({}))                   # the first time: nothing to say
        self.assertIsNone(up.note_version_seen({"seen_version": __version__}))
        self.assertEqual(up.note_version_seen({"seen_version": "0.1.0"}), "0.1.0")
        self.assertIsNone(up.note_version_seen({"seen_version": "999.0.0"}))
        self.assertIsNone(up.note_version_seen())                     # written in config.json the first time
        self.assertEqual(json.loads(prj.CONFIG_FILE.read_text())["seen_version"], __version__)
        text = "# Changelog\n\n## 0.3.0\n\n- three\n\n## 0.2.5 — Public\n\n- two and a half\n\n## 0.2.0\n\n- two\n\n## 0.1.0\n\n- one\n"
        self.assertEqual([v for v, _n in upg.notes_between("0.2.0", "0.3.0", text)], ["0.3.0", "0.2.5"])
        self.assertEqual(upg.notes_between(None, "0.2.5", text), [("0.2.5", "- two and a half")])
        self.assertTrue(upg.local_whats_new(__version__))             # this version has its notes in the changelog for the user

    def test_settings_of_this_computer(self):
        from openpnid import settings as stt
        self.assertEqual(stt.computer({})["update_check"], "ask")
        self.assertEqual(stt.computer({"update_check": "at_start"})["update_check"], "at_start")


class UpdateFolder(Base):
    def test_archive_checked_copied_over_and_back(self):
        folder = program(self.tmp / "app", "0.15.1")
        (folder / "openpnid" / "mine.txt").write_text("a file of the package", encoding="utf-8")
        (folder / "notes.txt").write_text("a file of the user next to the program", encoding="utf-8")
        data = archive("0.15.2")
        rel = up.check(lambda u: release("0.15.2", data), current="0.15.1")
        res = up.apply(rel, folder=folder, runner=self.runner, fetch_b=lambda url: data, base=self.tmp / "upd")
        self.assertEqual(res["version"], "0.15.2")
        self.assertIn('"0.15.2"', (folder / "openpnid" / "__init__.py").read_text())
        self.assertTrue((folder / "openpnid" / "new_in_0_15_2.py").is_file())
        self.assertTrue((folder / "notes.txt").is_file())             # what the archive has not is left alone
        prev = up.previous(self.tmp / "upd")
        self.assertEqual(prev["version"], "0.15.1")
        self.assertTrue((Path(prev["copy"]) / "openpnid" / "mine.txt").is_file())     # the version of before, whole
        self.assertTrue(any(c[0][1:4] == ["-m", "pip", "install"] for c in self.runs))  # pyproject changed: reinstalled
        back = up.go_back(folder=folder, runner=self.runner, base=self.tmp / "upd")
        self.assertEqual(back["version"], "0.15.1")
        self.assertIn('"0.15.1"', (folder / "openpnid" / "__init__.py").read_text())
        self.assertTrue((folder / "openpnid" / "mine.txt").is_file())
        self.assertIsNone(up.previous(self.tmp / "upd"))

    def test_checksum_from_sha256sums(self):
        folder = program(self.tmp / "app", "0.15.1")
        data = archive("0.15.2")
        sums = f"{hashlib.sha256(data).hexdigest()}  openpnid-0.15.2.zip\n".encode()
        rel = up.check(lambda u: release("0.15.2", data, digest=False, sums=True), current="0.15.1")
        res = up.apply(rel, folder=folder, runner=self.runner, fetch_b=lambda url: sums if url.endswith("SUMS") else data, base=self.tmp / "upd")
        self.assertEqual(res["version"], "0.15.2")

    def test_nothing_changed_when_the_archive_is_wrong(self):
        folder = program(self.tmp / "app", "0.15.1")
        data = archive("0.15.2")
        cases = [
            (release("0.15.2", data, digest="sha256:" + "0" * 64), data, "checksum"),       # tampered or broken download
            (release("0.15.2", data, digest=False), data, "no checksum"),                 # no checksum published
            (release("0.15.3", archive("0.15.2")), None, "version"),                      # another version inside
            (release("0.15.2"), data, "no archive"),                                      # no asset at all
            (release("0.15.2", archive("0.15.2", evil=True)), None, "outside"),          # a path outside the folder
        ]
        for rel_raw, payload, why in cases:
            with self.subTest(why):
                rel = up.check(lambda u, r=rel_raw: r, current="0.15.1")
                body = payload
                if body is None:
                    body = archive("0.15.2", evil=(why == "outside"))
                    if rel["zip"]:
                        rel["zip"]["digest"] = "sha256:" + hashlib.sha256(body).hexdigest()
                with self.assertRaises(up.UpdateError):
                    up.apply(rel, folder=folder, runner=self.runner, fetch_b=lambda url, b=body: b, base=self.tmp / "upd")
                self.assertIn('"0.15.1"', (folder / "openpnid" / "__init__.py").read_text())
                self.assertFalse((self.tmp / "outside.txt").exists())
        self.assertIsNone(up.previous(self.tmp / "upd"))

    def test_a_package_installed_by_pip_is_not_touched(self):
        folder = self.tmp / "site-packages"
        (folder / "openpnid").mkdir(parents=True)
        self.assertEqual(up.install_kind(folder), "package")
        with self.assertRaises(up.UpdateError) as e:
            up.apply(release("99.0.0", b"x"), folder=folder, runner=self.runner, fetch_b=lambda u: b"x", base=self.tmp / "upd")
        self.assertIn("pip install .", str(e.exception))


@unittest.skipUnless(shutil.which("git"), "git not installed")
class UpdateClone(Base):
    def git(self, *args, cwd):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                       env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "tester",
                            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "tester"})

    def test_git_pull_and_back(self):
        origin = program(self.tmp / "origin", "0.15.1")
        self.git("init", "-q", "-b", "main", cwd=origin)
        self.git("add", ".", cwd=origin)
        self.git("commit", "-q", "-m", "one", cwd=origin)
        clone = self.tmp / "clone"
        self.git("clone", "-q", str(origin), str(clone), cwd=self.tmp)
        self.assertEqual(up.install_kind(clone), "clone")
        program(origin, "0.15.2")                                     # same pyproject apart from the version
        self.git("commit", "-q", "-am", "two", cwd=origin)
        rel = up.check(lambda u: release("0.15.2"), current="0.15.1")
        res = up.apply(rel, folder=clone, runner=self.runner, base=self.tmp / "upd")
        self.assertEqual(res["version"], "0.15.2")
        self.assertEqual(up.previous(self.tmp / "upd")["kind"], "clone")
        back = up.go_back(folder=clone, runner=self.runner, base=self.tmp / "upd")
        self.assertEqual(back["version"], "0.15.1")

    def test_local_changes_refused_by_git(self):
        origin = program(self.tmp / "origin", "0.15.1")
        self.git("init", "-q", "-b", "main", cwd=origin)
        self.git("add", ".", cwd=origin)
        self.git("commit", "-q", "-m", "one", cwd=origin)
        clone = self.tmp / "clone"
        self.git("clone", "-q", str(origin), str(clone), cwd=self.tmp)
        program(origin, "0.15.2")
        self.git("commit", "-q", "-am", "two", cwd=origin)
        (clone / "openpnid" / "code.py").write_text("WHO = 'mine'\n", encoding="utf-8")       # a change of the user
        with self.assertRaises(up.UpdateError):
            up.apply(up.check(lambda u: release("0.15.2"), current="0.15.1"), folder=clone, runner=self.runner, base=self.tmp / "upd")
        self.assertEqual((clone / "openpnid" / "code.py").read_text(), "WHO = 'mine'\n")        # nothing lost


class Dashboard(Base):
    """The question, the strip, the page and the answers, on the dashboard without a project (the chooser)."""

    def setUp(self):
        super().setUp()
        from http.server import ThreadingHTTPServer
        import threading
        from openpnid.webui import server
        self.server = server
        server.Handler.apps = {}
        server.Handler.default_code = None
        self.restarts = []
        server.Handler.restarter = staticmethod(lambda: self.restarts.append(1))
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.server.Handler.restarter = None
        super().tearDown()

    def req(self, method, path, body=None):
        import http.client
        con = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=60)
        con.request(method, path, body=body, headers={"Content-Type": "application/x-www-form-urlencoded"} if body is not None else {})
        r = con.getresponse()
        out = (r.status, dict(r.getheaders()), r.read().decode("utf-8"))
        con.close()
        return out

    def test_question_at_every_start_and_the_answers(self):
        up.STATE.start({})
        st, _h, body = self.req("GET", "/projects")
        self.assertTrue("Check for updates?" in body)
        self.assertTrue("Tired of answering? Choose once in Settings › This computer." in body)
        st, h, _b = self.req("POST", "/updates/answer", "answer=close&back=/projects")
        self.assertEqual(st, 303)
        self.assertEqual(up.STATE.answer, "no")                       # closed without an answer = no, for this time
        _s, _h, body = self.req("GET", "/projects")
        self.assertFalse("Check for updates?" in body)
        up.STATE.start({"update_check": "never"})
        self.assertFalse("Check for updates?" in self.req("GET", "/projects")[2])

    def test_yes_finds_a_new_version_and_update_restarts(self):
        up.STATE.start({})
        with mock.patch.object(up, "fetch_json", lambda url: release("99.0.0", b"z")):
            self.req("POST", "/updates/answer", "answer=yes&back=/projects")
        body = self.req("GET", "/projects")[2]
        self.assertTrue("Version 99.0.0 is out" in body)
        self.assertTrue("href='/updates'" in body)
        page = self.req("GET", "/updates")[2]
        self.assertTrue("Something new" in page)                          # what's new: the notes of the release
        self.assertTrue("action='/updates/apply'" in page)
        done = {"ok": True, "version": "99.0.0", "previous": __version__, "message": "Updated from A to B.", "output": ""}
        with mock.patch.object(up, "apply", lambda rel: done):
            st, _h, body = self.req("POST", "/updates/apply", "version=99.0.0")
        self.assertEqual(st, 200)
        self.assertTrue("Restarting" in body)
        self.assertEqual(self.restarts, [1])

    def test_up_to_date_and_errors_said_once(self):
        up.STATE.start({"update_check": "never"})
        with mock.patch.object(up, "fetch_json", lambda url: release(__version__)):
            self.req("POST", "/updates/check", "back=/projects")
        self.assertTrue("OpenPnID is up to date" in self.req("GET", "/projects")[2])
        self.assertFalse("OpenPnID is up to date" in self.req("GET", "/projects")[2])

        def down(url):
            raise up.UpdateError("the release page cannot be reached (offline)")
        with mock.patch.object(up, "fetch_json", down):
            self.req("POST", "/updates/check", "back=/projects")
        self.assertTrue("Update check: the release page cannot be reached" in self.req("GET", "/projects")[2])
        st, _h, _b = self.req("POST", "/updates/apply", "version=99")
        self.assertEqual(st, 303)                                     # nothing newer known: back to the page, said there
        self.assertTrue("check for updates first" in self.req("GET", "/updates")[2])
        self.assertEqual(self.restarts, [])

    def test_updated_since_the_last_time(self):
        up.STATE.start({"update_check": "never", "seen_version": "0.1.0"})
        body = self.req("GET", "/projects")[2]
        self.assertTrue(f"OpenPnID was updated from 0.1.0 to {__version__}" in body)
        self.assertTrue("/updates#whats-new" in body)
        self.assertTrue("id='whats-new'" in self.req("GET", "/updates")[2])
        self.req("POST", "/updates/answer", "answer=seen&back=/projects")
        self.assertFalse("OpenPnID was updated from" in self.req("GET", "/projects")[2])

    def test_back_goes_to_another_site_never(self):
        from openpnid.webui import updates_page
        self.assertEqual(updates_page.safe_back("//evil.example/x"), "/")
        self.assertEqual(updates_page.safe_back("http://127.0.0.1:8015/p/X/tree"), "/p/X/tree")


class Texts(unittest.TestCase):
    def test_promise_and_windows(self):
        for name in ("README.md", "SECURITY.md"):
            text = (REPO / name).read_text(encoding="utf-8")
            self.assertTrue("unless you say yes to the update check" in text, name)
        bat = (REPO / "start-windows.bat").read_text(encoding="utf-8")
        self.assertIn('if "%ERRORLEVEL%"=="3"', bat)
        self.assertIn("update --apply", bat)
        self.assertIn("OPENPNID_LAUNCHER=bat", bat)
        self.assertEqual(up.RESTART_EXIT_CODE, 3)


if __name__ == "__main__":
    unittest.main()
