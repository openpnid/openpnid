"""0.16.59 (LISTA 92): Report a problem — a row in ISSUES.md with what the program knows (version, system, page, object), an open row
that says the same is not written twice; the operation issue_report of an AI writes it too (never a proposal) and sends nothing; the
link to the form of a new issue on GitHub carries no project code, name or tag unless asked; sending directly needs the setting and gh.
Built from nothing, so it runs in the public tree too."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
from openpnid import ops, issue_report as ir   # noqa: E402


class ReportProblem(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-report-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        self.root = self.tmp / "c"
        self.cmd("new", "c", "--code", "15P-DRY", "--name", "Secret client plant", cwd=self.tmp)
        self.cmd("init")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cmd(self, *args, cwd=None):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, (args, r.stdout + r.stderr)
        return r.stdout

    def test_command_writes_a_row_once(self):
        out = self.cmd("issue", "The line list leaves out line 12 after a reconnect", "--expected", "line 12 in the list", "--area", "lists")
        self.assertIn("ISSUES.md, row 1", out)
        self.assertIn("https://github.com/openpnid/openpnid/issues/new?", out)
        rows = ir.rows(self.root)
        self.assertEqual(1, len(rows))
        self.assertEqual("lists", rows[0]["area"])
        self.assertIn("expected: line 12 in the list", rows[0]["description"])
        self.assertIn("open", rows[0]["status"])
        out = self.cmd("issue", "The line list leaves out line 12 after a reconnect again")
        self.assertIn("already says it", out)
        self.assertEqual(1, len(ir.rows(self.root)))
        ir.mark(self.root, 1, "reported #7")
        self.assertEqual("reported #7", ir.rows(self.root)[0]["status"])

    def test_an_ai_reports_and_nothing_is_sent_nor_proposed(self):
        from openpnid.ops import assistant as asst
        asst.set_proposals(self.root, True, "engineer")
        r = ops.run(self.root, "issue_report", {"text": "connect refuses a free nozzle", "area": "AI", "object": "30010PU001"}, actor="ai:test")
        self.assertTrue(r["ok"], r)
        self.assertFalse(r.get("proposal"))
        self.assertIn("github_url", r["data"])
        self.assertIn("ai:test", ir.rows(self.root)[0]["description"])
        r = ops.run(self.root, "issue_report", {"text": "x", "area": "nowhere"}, actor="ai:test")
        self.assertEqual("bad_option", r["error"]["code"])

    def test_github_text_without_project_data(self):
        r = ir.report(self.root, "Generate stops", "a drawing", "P&ID", page="/p/15P-DRY/model/pfd", obj="30010PU001")
        q = parse_qs(urlparse(r["url"]).query)
        body = q["body"][0]
        self.assertNotIn("15P-DRY", body + q["title"][0])
        self.assertNotIn("Secret client plant", body)
        self.assertNotIn("30010PU001", body, "the object only when asked")
        self.assertIn("/model/pfd", body)
        _t, with_obj = ir.github_text("Generate stops", "", r["context"], with_object=True)
        self.assertIn("30010PU001", with_obj)

    def test_sending_needs_the_setting(self):
        with self.assertRaises(ValueError):
            ir.send("", "t", "b")
        self.assertFalse(ir.gh_ready("not a repo"))

    def test_the_page(self):
        from openpnid.webui.server import App
        from openpnid.db import ProjectDB
        app = App(self.root)
        db = ProjectDB(self.root)
        try:
            html = app.report_page(db, "/model/pfd", "")
        finally:
            db.con.close()
        self.assertIn("name='text'", html)
        self.assertIn("/model/pfd", html)
        self.assertIn("ISSUES.md", html)


if __name__ == "__main__":
    unittest.main()
