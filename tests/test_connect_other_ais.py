"""0.17.4 (point 98 of the list, first part): Connect your AI for Copilot, ChatGPT (Codex), Grok and DeepSeek (OpenCode) — the texts to copy are
valid JSON / TOML / command lines with the path of this computer, also with spaces and on Windows; the server answers any client the same
way: its name becomes the actor ai:<name>, a version of the protocol it knows (or the newest), and with The AI proposes, I accept on no
client writes directly. Built from nothing, so it runs in the public tree too."""
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
from openpnid import connect_ai as ca   # noqa: E402
from openpnid.ops import assistant as asst   # noqa: E402
from openpnid.ops import requests as rq   # noqa: E402

LINUX = {"command": "/home/me/my tools/venv/bin/python3", "args": ["-m", "openpnid", "mcp", "--follow"], "env": {"PYTHONPATH": "/home/me/dev/open pnid"}}
WINDOWS = {"command": "C:\\Program Files\\Python 3.13\\python.exe", "args": ["-m", "openpnid", "mcp", "--follow"], "env": {"PYTHONPATH": "C:\\Users\\me\\dev\\open pnid"}}
INSTALLED = {"command": "/usr/bin/python3", "args": ["-m", "openpnid", "mcp", "--follow"]}


class Texts(unittest.TestCase):
    def test_every_client_has_the_facts(self):
        ids = [c["id"] for c in ca.clients()]
        self.assertEqual(ids, ["claude_code", "copilot_vscode", "copilot_cli", "chatgpt", "grok", "deepseek"])
        for c in ca.clients():
            self.assertIn(c["status"], ("tested", "documented"))
            self.assertRegex(c["checked"], r"^\d{4}-\d{2}-\d{2}$")
            self.assertTrue(c["guide"].startswith("https://"))
        self.assertIn("API key", next(c for c in ca.clients() if c["id"] == "deepseek")["note"])

    def entry_of(self, text, kind, entry):
        if kind == "json":
            data = json.loads(text)
            srv = (data.get("servers") or data.get("mcpServers") or data.get("mcp"))["openpnid"]
        else:
            srv = tomllib.loads(text)["mcp_servers"]["openpnid"]
        cmd = srv["command"] if isinstance(srv["command"], list) else [srv["command"], *srv["args"]]
        self.assertEqual(cmd, [entry["command"], *entry["args"]])
        self.assertEqual(srv.get("env") or srv.get("environment") or {}, entry.get("env", {}))
        return srv

    def test_json_and_toml_are_valid_with_spaces_and_windows_paths(self):
        for entry, windows in ((LINUX, False), (WINDOWS, True), (INSTALLED, False)):
            for c in ca.clients():
                t = ca.client_text(c, entry, windows=windows)
                if t["kind"] in ("json", "toml"):
                    self.entry_of(t["text"], t["kind"], entry)
        vs = ca.client_text(next(c for c in ca.clients() if c["id"] == "copilot_vscode"), WINDOWS, windows=True)
        self.assertEqual(self.entry_of(vs["text"], "json", WINDOWS)["type"], "stdio")
        oc = ca.client_text(next(c for c in ca.clients() if c["id"] == "deepseek"), LINUX, windows=False)
        self.assertEqual(self.entry_of(oc["text"], "json", LINUX)["type"], "local")

    def test_command_lines(self):
        grok = next(c for c in ca.clients() if c["id"] == "grok")
        t = ca.client_text(grok, LINUX, windows=False)
        self.assertEqual(shlex.split(t["text"]), ["grok", "mcp", "add", "openpnid", "--", "env", "PYTHONPATH=/home/me/dev/open pnid", LINUX["command"], *LINUX["args"]])
        self.assertEqual(ca.client_text(grok, WINDOWS, windows=True)["text"], "", "no env on Windows: the page says what to do")
        self.assertEqual(shlex.split(ca.client_text(grok, INSTALLED, windows=False)["text"])[-5:], [INSTALLED["command"], *INSTALLED["args"]])
        code = ca.client_text(next(c for c in ca.clients() if c["id"] == "claude_code"), WINDOWS, windows=True)["text"]
        self.assertIn('-e "PYTHONPATH=C:\\Users\\me\\dev\\open pnid"', code)
        self.assertIn('"C:\\Program Files\\Python 3.13\\python.exe" -m openpnid mcp --follow', code)
        codex = ca.client_text(next(c for c in ca.clients() if c["id"] == "chatgpt"), INSTALLED, windows=False)
        self.assertEqual(codex["cli"], "codex mcp add openpnid -- /usr/bin/python3 -m openpnid mcp --follow")


class AnyClient(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-clients-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        for args, cwd in ((("new", "a", "--code", "15P-DRY", "--name", "Project a"), self.tmp), (("init",), self.tmp / "a")):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, r.stdout + r.stderr
        self.a = self.tmp / "a"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def server(self, name, version):
        from openpnid.ops.mcp import Server
        s = Server(self.a, None, stdin=io.StringIO(), stdout=io.StringIO())
        ans = s.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": version, "clientInfo": {"name": name, "version": "1"}, "capabilities": {}}})
        return s, ans["result"]

    def call(self, s, name, args):
        ans = s.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": name, "arguments": args}})
        return json.loads(ans["result"]["content"][0]["text"])

    def test_names_versions_and_proposals(self):
        self.assertTrue(asst.proposals_on(self.a), "a new project: the AI proposes")
        for name, version, actor, answered in (("Visual Studio Code", "2025-06-18", "ai:visual-studio-code", "2025-06-18"),
                                               ("codex-mcp-client", "2025-03-26", "ai:codex-mcp-client", "2025-03-26"),
                                               ("Grok Build", "2024-11-05", "ai:grok-build", "2024-11-05"),
                                               ("opencode", "1.0", "ai:opencode", "2025-11-25"),
                                               ("", "2025-11-25", "ai:assistant", "2025-11-25")):
            s, init = self.server(name, version)
            self.assertEqual(s.actor, actor)
            self.assertEqual(init["protocolVersion"], answered)
            self.assertNotIn("resources", init["capabilities"], "no MCP Apps without the extension: text only")
            tools = s.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}})["result"]["tools"]
            self.assertGreater(len(tools), 100)
            r = self.call(s, "utility_add", {"code": f"CW{len(actor)}", "name": "Cooling water", "uom": "kW"})
            self.assertTrue(r["ok"] and r.get("needs_approval") and r.get("proposal"), r)
        actors = {x.get("actor") for x in rq.pending(self.a)}
        self.assertTrue({"ai:visual-studio-code", "ai:codex-mcp-client", "ai:grok-build", "ai:opencode"} <= actors, actors)
        pfd = json.loads(next(self.a.rglob("pfd_model.json")).read_text(encoding="utf-8")) if list(self.a.rglob("pfd_model.json")) else {}
        self.assertFalse(pfd.get("utilities"), "nothing written")

    def test_the_page_has_every_client(self):
        from openpnid.webui.server import App
        from openpnid.db import ProjectDB
        app = App(self.a)
        db = ProjectDB(self.a)
        try:
            html = app.connect_ai_page(db)
        finally:
            db.con.close()
        for c in ca.clients():
            self.assertIn(c["name"].replace("&", "&amp;"), html)
        self.assertIn("from the vendor&#x27;s documentation, not tested yet", html)
        self.assertIn("[mcp_servers.openpnid]", html)
        self.assertIn("mcpServers", html)


if __name__ == "__main__":
    unittest.main()
