"""0.15.93 (point 70, A) — OpenPnID inside the chat of the AI: the views of the MCP Apps extension on the server `openpnid mcp`.

MCP Apps (extension "io.modelcontextprotocol/ui", specification 2026-01-26): a client that can show them says so at `initialize`
(capabilities.extensions["io.modelcontextprotocol/ui"].mimeTypes contains "text/html;profile=mcp-app"). Only then the server
- lists its views as resources `ui://openpnid/<view>` (HTML documents, MIME type "text/html;profile=mcp-app", read with resources/read);
- links tools to a view in their metadata (`_meta.ui.resourceUri`): every write → *proposal* (the preview as a card with Accept /
  Reject), `describe` → *object*, `sheets` → *sheet* (the exported SVG of the P&ID, objects clickable), `status` → *status*;
- adds `structuredContent` to the result of those tools (the result as data, and the address of the dashboard);
- lists the tools only the views call (`_meta.ui.visibility: ["app"]`, never shown to the model): app_accept, app_reject, app_undo,
  app_object, app_drawing.

The views are one self-contained page (webui/static/mcp_app.html: no library, nothing from the internet; every text escaped) that
talks to the host with the JSON-RPC messages of the extension (ui/initialize, ui/notifications/tool-input and tool-result, tools/call,
ui/update-model-context, ui/message, ui/open-link, ui/notifications/size-changed).

Accept in a view is the user's choice, but it does not give the AI a person's rights: what it carries out keeps every limit of an AI
(core.run in_app: never confirms, a removal still waits for a person in the dashboard); it is only not turned into a proposal again."""

from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import quote

from .. import __version__
from ..i18n import _
from . import core

EXT = "io.modelcontextprotocol/ui"
MIME = "text/html;profile=mcp-app"
VERSION = "2026-01-26"
HTML = Path(__file__).resolve().parent.parent / "webui" / "static" / "mcp_app.html"
MAX_SVG = 6_000_000

VIEWS = {
    "proposal": ("OpenPnID — proposal", "What a change of the AI does, with Accept and Reject"),
    "object": ("OpenPnID — object", "One tagged item: attributes, nozzles and what they join, lines, findings of the Check"),
    "sheet": ("OpenPnID — P&ID sheet", "The exported sheets of the P&ID; a click on an object puts it into the conversation"),
    "status": ("OpenPnID — status", "Where the project stands and the next step"),
}
READ_VIEWS = {"describe": "object", "sheets": "sheet", "status": "status"}


def client_supports(params: dict) -> bool:
    """The client of `initialize` shows MCP Apps."""
    ext = ((params or {}).get("capabilities") or {}).get("extensions") or {}
    ui = ext.get(EXT) if isinstance(ext, dict) else None
    return isinstance(ui, dict) and MIME in (ui.get("mimeTypes") or [])


def view_of(op_name: str) -> str | None:
    o = core.REGISTRY.get(op_name)
    if o is None:
        return None
    if op_name in READ_VIEWS:
        return READ_VIEWS[op_name]
    return "proposal" if o.kind in ("write", "destructive") else None


def uri(view: str) -> str:
    return "ui://openpnid/" + view


def resources() -> list[dict]:
    return [{"uri": uri(v), "name": t, "description": d, "mimeType": MIME} for v, (t, d) in VIEWS.items()]


def page(view: str) -> str:
    html = HTML.read_text(encoding="utf-8")
    return html.replace("__VIEW__", view).replace("__VERSION__", __version__)


def read(u: str) -> dict | None:
    """resources/read of a view: {contents: [{uri, mimeType, text, _meta}]}; None for an address that is not one of ours."""
    view = u[len("ui://openpnid/"):] if isinstance(u, str) and u.startswith("ui://openpnid/") else ""
    if view not in VIEWS:
        return None
    return {"contents": [{"uri": u, "mimeType": MIME, "text": page(view), "_meta": {"ui": {"prefersBorder": True}}}]}


def dashboard_url(root) -> str:
    """The address of the dashboard on this computer (port OPENPNID_PORT, else 8015) for the project."""
    try:
        code = json.loads((Path(root) / "project.json").read_text(encoding="utf-8")).get("project", {}).get("code") or ""
    except (OSError, ValueError):
        code = ""
    port = os.environ.get("OPENPNID_PORT", "8015")
    return "http://127.0.0.1:{port}/p/{code}/".format(port=port, code=quote(str(code), safe=""))      # i18n: skip


APP_TOOLS = [
    {"name": "app_accept", "description": "[app] The user accepted a change in the view: a waiting proposal (request) or an operation previewed (op, arguments).",
     "inputSchema": {"type": "object", "properties": {"request": {"type": "integer"}, "op": {"type": "string"}, "arguments": {"type": "object"}}, "additionalProperties": False}},
    {"name": "app_reject", "description": "[app] The user rejected a change in the view (a waiting proposal is closed).",
     "inputSchema": {"type": "object", "properties": {"request": {"type": "integer"}}, "additionalProperties": False}},
    {"name": "app_undo", "description": "[app] The user asked to take back the session of a change accepted in the view (it waits for a person in the dashboard).",
     "inputSchema": {"type": "object", "properties": {"session": {"type": "integer"}}, "required": ["session"], "additionalProperties": False}},
    {"name": "app_object", "description": "[app] One tagged item for the view: describe, the findings of the last Check, the address in the dashboard.",
     "inputSchema": {"type": "object", "properties": {"tag": {"type": "string"}}, "required": ["tag"], "additionalProperties": False}},
    {"name": "app_drawing", "description": "[app] The drawings of the project that have an exported SVG; with rel, the SVG of one.",
     "inputSchema": {"type": "object", "properties": {"rel": {"type": "string"}}, "additionalProperties": False}},
]
APP_NAMES = {t["name"] for t in APP_TOOLS}


def app_tools() -> list[dict]:
    out = []
    for t in APP_TOOLS:
        out.append({**t, "_meta": {"ui": {"resourceUri": uri("proposal" if t["name"] in ("app_accept", "app_reject", "app_undo") else
                                                           ("object" if t["name"] == "app_object" else "sheet")), "visibility": ["app"]}}})
    return out


def decorate(tool: dict) -> dict:
    v = view_of(tool["name"])
    if v:
        tool["_meta"] = {"ui": {"resourceUri": uri(v), "visibility": ["model", "app"]}}
    return tool


def structured(root, op_name: str, res: dict) -> dict | None:
    v = view_of(op_name)
    if not v:
        return None
    return {"view": v, "op": op_name, "result": res, "dashboard": dashboard_url(root)}


def _result(root, view: str, op_name: str, res: dict) -> dict:
    return {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=1)}], "isError": not res.get("ok"),
            "structuredContent": {"view": view, "op": op_name, "result": res, "dashboard": dashboard_url(root)}}


def call(root, actor: str, name: str, args: dict) -> dict:
    """A tool of the views (visibility app). Returns a CallToolResult."""
    from . import assistant, requests as rq
    args = dict(args or {})
    if name == "app_accept":
        if args.get("request"):
            try:
                res = assistant.accept(root, int(args["request"]), _("{actor}, accepted in the chat").format(actor=actor), in_app=True)
            except ValueError as e:
                res = {"ok": False, "op": "app_accept", "error": {"code": "refused", "message": str(e.args[0] if e.args else e)}}
            return _result(root, "proposal", "app_accept", res)
        op_name = str(args.get("op") or "")
        o = core.REGISTRY.get(op_name)
        if o is None or o.kind == "read" or op_name in APP_NAMES:
            return _result(root, "proposal", "app_accept", {"ok": False, "op": op_name, "error": {"code": "unknown_operation",
                                                                                            "message": _("unknown operation '{name}' — openpnid ops lists them").format(name=op_name)}})
        params = {k: v for k, v in (args.get("arguments") or {}).items() if k != "preview"}
        opened = None
        if op_name not in ("session_begin", "session_end", "session_undo"):
            sb = core.run(root, "session_begin", {"note": _("accepted in the chat: {op}").format(op=op_name)}, actor=actor, in_app=True)
            if sb.get("ok"):
                opened = (sb.get("data") or {}).get("session")
        res = core.run(root, op_name, params, actor=actor, in_app=True)
        if opened:
            core.run(root, "session_end", {}, actor=actor, in_app=True)
            res["session"] = opened
        return _result(root, "proposal", op_name, res)
    if name == "app_reject":
        res = {"ok": True, "op": "app_reject", "changes": [_("nothing was changed")]}
        if args.get("request"):
            req = next((r for r in rq.pending(root) if int(r.get("id", 0)) == int(args["request"])), None)
            if req is not None and req.get("kind") == "proposal":
                rq.reject(root, int(args["request"]), _("{actor}, rejected in the chat").format(actor=actor))
                res["changes"] = [_("proposal {n} rejected: nothing was changed").format(n=args["request"])]
        return _result(root, "proposal", "app_reject", res)
    if name == "app_undo":
        res = core.run(root, "session_undo", {"session": int(args.get("session") or 0)}, actor=actor)
        return _result(root, "proposal", "session_undo", res)
    if name == "app_object":
        tag = str(args.get("tag") or "").strip()
        res = core.run(root, "describe", {"tag": tag}, actor=actor)
        return _result(root, "object", "describe", res)
    if name == "app_drawing":
        return _result(root, "sheet", "app_drawing", drawing(root, str(args.get("rel") or "")))
    return {"content": [{"type": "text", "text": "unknown tool"}], "isError": True}      # i18n: skip


def drawing(root, rel: str) -> dict:
    """The drawings with an exported SVG (P&ID first); with rel, the SVG text of that one."""
    from ..db import ProjectDB
    from ..webui.drawings import Drawings
    try:
        db = ProjectDB(Path(root))
        try:
            dw = Drawings(db)
            items = [d for d in dw.list() if d.get("svg")]
            items.sort(key=lambda d: (d["kind"] != "PID", d["kind"], d["name"]))
            out = {"ok": True, "op": "app_drawing", "drawings": [{"kind": d["kind"], "name": d["name"], "rel": d["rel"], "svg": d["svg"],
                                                                  "stale": bool(d.get("svg_stale"))} for d in items]}
            if not items:
                out["message"] = _("no drawing of this project has an exported SVG yet: press Generate in the dashboard (or Export SVG + PDF "
                                   "on the page Drawings), then open this view again")
            want = rel or (items[0]["svg"] if items else "")
            if want:
                f = dw.resolve(want if want.endswith(".svg") else str(Path(want).with_suffix(".svg").as_posix()))
                if f is not None and f.suffix == ".svg" and f.stat().st_size <= MAX_SVG:
                    out["shown"] = str(f.relative_to(dw.root).as_posix())
                    out["svg_text"] = f.read_text(encoding="utf-8", errors="replace")
                elif f is not None and f.suffix == ".svg":
                    out["message"] = _("the SVG of this drawing is too big to show here: open it in the dashboard")
            return out
        finally:
            db.con.close()
    except Exception as e:          # noqa: BLE001 — the view says why, the server stays up
        return {"ok": False, "op": "app_drawing", "error": {"code": "refused", "message": str(e)}}
