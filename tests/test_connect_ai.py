"""0.16.60 (LISTA 86, first part): Connect your AI — the entry of OpenPnID in the configuration of Claude Desktop (the other servers stay,
a copy of the file first); the MCP server with --follow works on the project of the last page the dashboard showed, and a session stays
on its project; every answer says the project; a new project has "The AI proposes, I accept" on, a project of before asks once.
Built from nothing, so it runs in the public tree too."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
from openpnid import connect_ai as ca   # noqa: E402
from openpnid.ops import assistant as asst   # noqa: E402


class ConnectAI(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-connect-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        for name in ("a", "b"):
            self.cmd("new", name, "--code", "15P-DRY", "--name", f"Project {name}", cwd=self.tmp)
            self.cmd("init", cwd=self.tmp / name)
        self.a, self.b = self.tmp / "a", self.tmp / "b"
        ca._LAST.clear()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ca.current_file().unlink(missing_ok=True)
        ca._LAST.clear()

    def cmd(self, *args, cwd=None):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=self.env, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, (args, r.stdout + r.stderr)
        return r.stdout

    def test_claude_desktop_entry_keeps_the_others_and_a_copy(self):
        f = self.tmp / "Claude" / "claude_desktop_config.json"
        f.parent.mkdir()
        f.write_text(json.dumps({"mcpServers": {"files": {"command": "x"}}, "theme": "dark"}), encoding="utf-8")
        p = ca.plan(f)
        self.assertEqual(["files"], p["others"])
        self.assertFalse(p["same"])
        w = ca.write(f)
        data = json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual({"command": "x"}, data["mcpServers"]["files"])
        self.assertEqual("dark", data["theme"])
        self.assertEqual(["-m", "openpnid", "mcp", "--follow"], data["mcpServers"]["openpnid"]["args"])
        self.assertTrue(w["backup"].exists())
        self.assertTrue(ca.plan(f)["same"])
        bad = self.tmp / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        with self.assertRaises(ValueError):
            ca.plan(bad)
        self.assertIn("claude mcp add openpnid", ca.claude_code_command())

    def call(self, server, name, args=None):
        ans = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args or {}}})
        return json.loads(ans["result"]["content"][0]["text"])

    def test_the_server_follows_the_dashboard_and_a_session_stays(self):
        from openpnid.ops.mcp import Server
        s = Server(None, "ai:test", stdin=io.StringIO(), stdout=io.StringIO(), follow=True)
        r = self.call(s, "status")
        self.assertEqual("no_project", r["error"]["code"])
        ca.set_current(self.a, "15P-DRY", "Project a")
        r = self.call(s, "status")
        self.assertTrue(r["ok"], r)
        self.assertEqual("Project a", r["project"]["name"])
        r = self.call(s, "session_begin", {"note": "work on a"})
        self.assertTrue(r["ok"], r)
        ca.set_current(self.b, "15P-DRY", "Project b")
        r = self.call(s, "status")
        self.assertEqual("Project a", r["project"]["name"], "the open session stays on its project")
        self.assertTrue(any("session stays" in w for w in r.get("warnings", [])), r)
        self.call(s, "session_end")
        r = self.call(s, "status")
        self.assertEqual("Project b", r["project"]["name"])

    def test_proposals_on_in_a_new_project_and_asked_in_one_of_before(self):
        self.assertTrue(asst.proposals_on(self.a))
        (self.a / "00_management" / "assistant.json").unlink()
        self.assertFalse(asst.proposals_on(self.a))
        from openpnid.webui import assistant_strip
        self.assertNotIn("Should its changes wait", assistant_strip.fragment(self.a), "no AI came yet: nothing to ask")
        from openpnid import ops
        ops.run(self.a, "status", actor="ai:test")
        self.assertIn("Should its changes wait", assistant_strip.fragment(self.a))
        asst.set_proposals(self.a, False, "engineer")
        self.assertNotIn("Should its changes wait", assistant_strip.fragment(self.a), "asked once")

    def test_the_page(self):
        from openpnid.webui.server import App
        from openpnid.db import ProjectDB
        app = App(self.a)
        db = ProjectDB(self.a)
        try:
            html = app.connect_ai_page(db)
        finally:
            db.con.close()
        self.assertIn("mcpServers", html)
        self.assertIn("claude mcp add", html)


if __name__ == "__main__":
    unittest.main()
