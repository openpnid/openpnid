"""0.14.0 — `openpnid mcp`: the operations as tools for an AI, over the Model Context Protocol (JSON-RPC 2.0 on standard input
and output, one message per line). No logic of its own: every tool is an operation of the registry, run as 'ai:<client name>'
— so the limits of an AI (never confirms, never deletes without the approval of a person) hold whatever the AI is told.

Two parameters are added to the tools that change the project: preview (true: say what would happen, change nothing).
Standard library only. Nothing but protocol messages goes to standard output; what the server has to say goes to standard error."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import __version__
from . import core, mcp_apps

PROTOCOL = "2024-11-05"
SUPPORTED = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")   # 0.17.4 (point 98): what the clients ask; another one gets the newest
INSTRUCTIONS = (
    "OpenPnID keeps a plant as model files (BFD, PFD, balance, control, piping) and builds P&IDs, lists and datasheets from them. "
    "Work only through these tools: never edit the model files or the database yourself. Start with status. Before more than a couple "
    "of changes open a session (session_begin) and close it with session_end, telling the user what changed. Ask a preview first when "
    "you are not sure what an operation does. Class codes, attribute keys and options come from the catalog (classes, class_info): "
    "never invent one. Tags are given by the database and never chosen or changed. Your attribute values are 'proposed': a person "
    "confirms them; so are the control rows, line values and nozzle attributes you write, and the logic of an interlock is "
    "written as structured groups. Balance values without a document keep the source 'assumption'. What removes something waits for the approval of a person: say so, and what the request does. "
    "The review gives observations for the user: present them, do not act on them unasked. "
    "When a change needs steps that depend on each other (free a nozzle, then connect it; take a line away, then make it again; add a "
    "tap, then mount on it), send them as one propose_group, not as separate proposals. For a large piece of work use batch: many steps in "
    "one call, far faster than one call per step, all or nothing. "
    "The hierarchy cell > unit > equipment > item is fixed: fill it, never add, remove or change a level, never change the structure "
    "of the model files or the tag format; if the plant does not seem to fit, tell the user (the guide, section 2)."
)
APPS_INSTRUCTIONS = (
    " This chat shows the views of OpenPnID: call a change with preview true first — the user sees it as a card with Accept and Reject "
    "and accepts it there (you are told through the model context); describe shows the object, sheets the P&ID, status the project."
)


def protocol_for(asked) -> str:
    """0.17.4 (point 98): the version of the protocol answered — the one asked when it is known, or newer than those known (the tools and
    their answers are the same; as before); an older or unreadable one gets the newest known; nothing asked, the first one."""
    import re
    if not asked:
        return PROTOCOL
    asked = str(asked)
    if asked in SUPPORTED or (re.fullmatch(r"\d{4}-\d{2}-\d{2}", asked) and asked > SUPPORTED[-1]):
        return asked
    return SUPPORTED[-1]


def tools(apps: bool = False) -> list[dict]:
    """The operations as tools; apps (0.15.93): the client shows MCP Apps — the links to the views and the tools of the views."""
    out = []
    for o in core.describe_ops(with_plugins=True):
        schema = json.loads(json.dumps(o["input_schema"]))
        if o["kind"] != "read":
            schema["properties"]["preview"] = {"type": "boolean", "description": "true: say what would happen and change nothing"}
        tool = {"name": o["name"], "description": "[{kind}] {summary}".format(kind=o["kind"], summary=o["summary"]), "inputSchema": schema}      # i18n: skip
        out.append(mcp_apps.decorate(tool) if apps else tool)
    if apps:
        out += mcp_apps.app_tools()
    return out


class Server:
    def __init__(self, root, actor: str | None = None, stdin=None, stdout=None, follow: bool = False):
        self.root = root
        self.follow = follow          # 0.16.60 (LISTA 86): no fixed folder — the project open in the dashboard, at every call
        self.actor = actor
        self.stdin = stdin or sys.stdin
        self.stdout = stdout or sys.stdout
        self.apps = False             # 0.15.93: the client shows MCP Apps (ops/mcp_apps.py)

    def project_root(self):
        """0.16.60 (LISTA 86): the project of this call. Fixed (--root, the folder) or, with --follow, the project of the last page the
        dashboard showed on this computer — except while a session of the AI is open on the project it was working on: it stays there
        until the session is ended (self.stayed says so)."""
        self.stayed = None
        if not self.follow:
            return self.root
        from .. import connect_ai as ca
        from . import session as ses
        cur = ca.current()
        if self.root and cur and Path(cur).resolve() != Path(self.root).resolve() and (Path(self.root) / "project.json").exists():
            if any(r.get("state") == "open" for r in ses._index_at(self.root)):
                self.stayed = cur
                return self.root
        if cur:
            if self.root is None or Path(cur).resolve() != Path(self.root).resolve():
                from .cli import _prepare
                _prepare(Path(cur))
            self.root = cur
        return self.root

    def _send(self, msg: dict) -> None:
        self.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
        self.stdout.flush()

    def handle(self, msg: dict) -> dict | None:
        """The answer to one message (None for a notification)."""
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
        if method is None or mid is None:                     # a response, or a notification: nothing to answer
            return None

        def ok(result):
            return {"jsonrpc": "2.0", "id": mid, "result": result}

        if method == "initialize":
            client = (params.get("clientInfo") or {}).get("name") or "assistant"
            if not self.actor:                    # 0.17.4: any client, one plain name (Visual Studio Code -> ai:visual-studio-code)
                import re
                self.actor = "ai:" + (re.sub(r"[^a-z0-9._-]+", "-", str(client).strip().lower()).strip("-")[:40] or "assistant")
            asked = params.get("protocolVersion")
            self.apps = mcp_apps.client_supports(params)
            caps = {"tools": {}, **({"resources": {}} if self.apps else {})}
            return ok({"protocolVersion": protocol_for(asked), "capabilities": caps,
                       "serverInfo": {"name": "openpnid", "version": __version__},
                       "instructions": INSTRUCTIONS + (APPS_INSTRUCTIONS if self.apps else "")})
        if method == "ping":
            return ok({})
        if method == "tools/list":
            return ok({"tools": tools(self.apps)})
        if method == "resources/list":
            return ok({"resources": mcp_apps.resources() if self.apps else []})
        if method == "resources/read":
            got = mcp_apps.read(params.get("uri"))
            if got is None:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32002, "message": "resource not found: {u}".format(u=params.get("uri"))}}      # i18n: skip
            return ok(got)
        if method == "tools/call":
            name, args = params.get("name"), dict(params.get("arguments") or {})
            actor = self.actor or "ai:assistant"
            if not actor.lower().startswith("ai:"):
                actor = "ai:" + actor
            root = self.project_root()
            if root is None:                          # 0.16.60: --follow and no project shown in the dashboard yet
                res = {"ok": False, "error": {"code": "no_project", "message": "no project is open in the dashboard of this computer: ask the user to open "
                                                                                 "it (openpnid web), then call again"}}      # i18n: skip
                return ok({"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=1)}], "isError": True})
            if self.apps and name in mcp_apps.APP_NAMES:
                return ok(mcp_apps.call(root, actor, name, args))
            preview = bool(args.pop("preview", False))
            res = core.run(root, name, args, actor=actor, preview=preview)
            if self.follow:                           # 0.16.60: every answer says on which project it worked
                from .. import connect_ai as ca
                res["project"] = ca.project_label(root)
                if self.stayed:
                    res.setdefault("warnings", []).append("the dashboard shows another project now ({other}); this session stays on {here} until "
                                                          "session_end".format(other=self.stayed, here=root))      # i18n: skip
            out = {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=1)}], "isError": not res.get("ok")}
            img = (res.get("data") or {}).get("image") if res.get("ok") and name == "sheet_image" else None
            if img:                                   # 0.16.63 (issue #36): the picture itself, for an AI that can look at it
                import base64
                try:
                    out["content"].append({"type": "image", "mimeType": "image/png", "data": base64.b64encode(Path(img).read_bytes()).decode("ascii")})
                except OSError:
                    pass
            if self.apps:
                sc = mcp_apps.structured(root, name, res)
                if sc:
                    out["structuredContent"] = sc
            return ok(out)
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found: {m}".format(m=method)}}      # i18n: skip

    def serve(self) -> None:
        for line in self.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                self._send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})      # i18n: skip
                continue
            for one in (msg if isinstance(msg, list) else [msg]):
                try:
                    ans = self.handle(one)
                except Exception as e:        # noqa: BLE001 — the server must answer and stay up
                    ans = {"jsonrpc": "2.0", "id": one.get("id") if isinstance(one, dict) else None, "error": {"code": -32603, "message": str(e)}}
                if ans is not None:
                    self._send(ans)
