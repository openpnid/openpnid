"""0.14.0 — the commands of the operations: ops, do, status, describe, review, requests, approve, reject, mcp, ai-guide.
What they print for a program is JSON, in English whatever the language of the user."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .. import i18n
from .. import project as prj
from ..i18n import _

COMMANDS = ("ops", "do", "status", "describe", "review", "requests", "approve", "reject", "mcp", "ai-guide", "parts")


PARTS_ACTIONS = {"catalogs": "parts_catalogs", "tree": "parts_tree", "search": "parts_search", "show": "part_show", "suppliers": "parts_suppliers",
                 "fields": "parts_fields", "new-catalog": "catalog_add", "group": "node_add", "add": "part_add", "edit": "part_edit",
                 "duplicate": "part_duplicate", "obsolete": "part_obsolete", "delete": "part_delete", "restore": "part_restore",
                 "supplier": "supplier_add", "supplier-row": "part_supplier_set", "spare": "spare_link", "field": "field_add",
                 "match-keys": "match_keys_set", "start-class": "parts_start_class"}


def add_parsers(sub) -> None:
    o = sub.add_parser("ops", help=_("0.14: the operations of the project (what the dashboard, a script or an AI can ask), with their parameters"))
    o.add_argument("--json", action="store_true", help=_("as data"))
    d = sub.add_parser("do", help=_("0.14: run one operation — openpnid do item_add equipment=3 class=PU name='Feed pump'; the result is JSON"))
    d.add_argument("operation")
    d.add_argument("params", nargs="*", help=_("key=value (a value that is JSON is read as JSON)"))
    d.add_argument("--json", dest="json_params", help=_("the parameters as one JSON object"))
    d.add_argument("--preview", action="store_true", help=_("say what would happen, change nothing"))
    d.add_argument("--actor", help=_("who asks: a user code, or ai:<name> for an AI (default: OPENPNID_ACTOR, else the current user)"))
    sub.add_parser("status", help=_("0.14: where the project stands, as JSON (counts, what is missing, requests waiting)"))
    ds = sub.add_parser("describe", help=_("0.14: everything about one tagged item, as JSON"))
    ds.add_argument("tag")
    rv = sub.add_parser("review", help=_("the review of the P&ID against the design rules (design_rules.json, three levels): observations, nothing is changed"))
    rv.add_argument("--json", action="store_true", help=_("as data"))
    rv.add_argument("--rule", help=_("only this rule"))
    rv.add_argument("--unit", help=_("only this unit (cell + unit)"))
    rv.add_argument("--rules", action="store_true", help=_("list the rules"))
    sub.add_parser("requests", help=_("0.14: what an AI asked and a person has to approve"))
    ap = sub.add_parser("approve", help=_("0.14: approve a request of an AI — it is carried out (asks for confirmation on the terminal)"))
    ap.add_argument("request", type=int)
    rj = sub.add_parser("reject", help=_("0.14: reject a request of an AI"))
    rj.add_argument("request", type=int)
    mc = sub.add_parser("mcp", help=_("0.14: the operations as tools for an AI (Model Context Protocol on standard input / output)"))
    mc.add_argument("--actor", help=_("name of the AI in the audit trail (default: ai:<name of the client>)"))
    pa = sub.add_parser("parts", help=_("0.15.66: the parts catalogs (library): openpnid parts tree, search text=ball, show code=XV-0001, add …; "
                                        "the actions are the operations of the group parts, the result is JSON"))
    pa.add_argument("action", help=_("catalogs, tree, search, show, suppliers, fields, new-catalog, group, add, edit, duplicate, obsolete, delete, "
                                     "restore, supplier, supplier-row, spare, field, match-keys, start-class"))
    pa.add_argument("params", nargs="*", help=_("key=value (a value that is JSON is read as JSON)"))
    pa.add_argument("--json", dest="json_params", help=_("the parameters as one JSON object"))
    pa.add_argument("--preview", action="store_true", help=_("say what would happen, change nothing"))
    pa.add_argument("--actor", help=_("who asks: a user code, or ai:<name> for an AI"))
    ag = sub.add_parser("ai-guide", help=_("0.14: the guide to give to an AI so that it can use this OpenPnID (generated from the operations)"))
    ag.add_argument("--out", help=_("write it to this file"))


def _english() -> None:
    """What a program reads: English, and UTF-8 whatever the console (a Windows pipe is cp1252 by default: JSON is UTF-8)."""
    i18n.set_ui_lang("en")
    os.environ["OPENPNID_LANG"] = "en"          # the Loads an operation runs answer in the same language
    for stream in (sys.stdin, sys.stdout):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


def _print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def _prepare(root: Path) -> None:
    """A database of an older program is upgraded first, as every other command does."""
    from ..db import ProjectDB
    db = ProjectDB(root)
    try:
        if db.needs_upgrade():
            db.create()
    finally:
        db.con.close()


def _params(a) -> dict:
    out = {}
    if a.json_params:
        data = json.loads(a.json_params)
        if not isinstance(data, dict):
            raise ValueError(_("--json takes one JSON object"))
        out.update(data)
    for item in a.params:
        key, sep, val = item.partition("=")
        if not sep:
            raise ValueError(_("'{item}': parameters are written key=value").format(item=item))
        try:
            out[key] = json.loads(val)
        except ValueError:
            out[key] = val
    return out


def handle(a) -> int | None:
    """Runs the command when it is one of these. Returns the exit code, or None when the command is not ours."""
    if a.cmd not in COMMANDS:
        return None
    from . import core
    from . import requests as rq
    if a.cmd == "ops":
        rows = core.describe_ops()
        if a.json:
            _english()
            _print(rows)
            return 0
        for r in rows:
            pars = ", ".join((k if k in r["input_schema"]["required"] else "[" + k + "]") for k in r["input_schema"]["properties"])
            print("{name:<16} {kind:<12} {pars}".format(name=r["name"], kind=r["kind"], pars=pars))      # i18n: skip
            print("    " + r["summary"])
        return 0
    if a.cmd == "ai-guide":
        from .guide import guide_text
        _english()
        text = guide_text()
        if a.out:
            Path(a.out).write_text(text, encoding="utf-8")
            print(_("Written: {file}").format(file=a.out))
        else:
            print(text)
        return 0
    root = prj.find_root(a.root)
    _prepare(root)
    if a.cmd == "mcp":
        from .mcp import Server
        _english()
        Server(root, a.actor).serve()
        return 0
    if a.cmd in ("do", "status", "describe", "parts"):
        _english()
        if a.cmd == "parts":
            name = PARTS_ACTIONS.get(a.action)
            if name is None:
                _print({"ok": False, "error": {"code": "unknown_action", "message": _("parts: unknown action '{action}' — one of: {list}")
                                               .format(action=a.action, list=", ".join(PARTS_ACTIONS))}})
                return 1
            res = core.run(root, name, _params(a), actor=a.actor, preview=a.preview)
        elif a.cmd == "do":
            res = core.run(root, a.operation, _params(a), actor=a.actor, preview=a.preview)
        elif a.cmd == "status":
            res = core.run(root, "status")
        else:
            res = core.run(root, "describe", {"tag": a.tag})
        _print(res)
        return 0 if res.get("ok") else 1
    if a.cmd == "review":
        if a.json:
            _english()
        res = core.run(root, "review_rules" if a.rules else "review", {} if a.rules else {k: v for k, v in (("rule", a.rule), ("unit", a.unit)) if v})
        if a.json or not res.get("ok"):
            _print(res)
            return 0 if res.get("ok") else 1
        if a.rules:
            for r in res["data"]["rules"]:
                state = "" if r.get("enabled", True) else "  [" + _("off") + "]"
                print("{id:<30} {severity:<8} {classes:<16} {title}{state}".format(id=r["id"], severity=r.get("severity", ""), classes=",".join(r.get("class") or []),      # i18n: skip
                                                                                 title=r.get("title", ""), state=state))
            return 0
        data = res["data"]
        marks = {"decided": " [" + _("decided") + "]", "reopened": " [" + _("reopened") + "]", "to_confirm": " [" + _("to confirm") + "]"}
        for f in data["findings"]:
            note = " — " + f["note"] if f.get("note") else ""
            mark = marks.get(f.get("state"), "")
            print("  {severity:<8} {tag}  {name}: {message}{mark}{note}".format(severity=f["severity"], tag=f["tag"], name=f["name"], message=f["message"], note=note, mark=mark))      # i18n: skip
        print(_("{n} observation(s) from {rules} rule(s) on {items} item(s) — nothing was changed").format(n=len(data["findings"]), rules=data["rules"], items=data["items"]))
        return 0
    if a.cmd == "requests":
        rows = rq.all_requests(root)
        if not rows:
            print(_("No requests."))
        for r in rows:
            print("{id:>3}  {status:<9} {asked}  {actor}: {op} {params}".format(id=r["id"], status=r["status"], asked=r.get("asked", ""), actor=r.get("actor", ""),      # i18n: skip
                                                                              op=r["op"], params=json.dumps(r.get("params", {}), ensure_ascii=False)))
            for line in r.get("summary", []) if r["status"] == "pending" else []:
                print("       " + line)
            if r["status"] == "failed":                  # 0.15.99
                print("       " + _("could not be carried out: {error} (openpnid reject {n} dismisses it)").format(error=(r.get("error") or {}).get("message") or "?", n=r["id"]))
        return 0
    user = prj.current_user() or "user"
    if a.cmd == "reject":
        r = rq.reject(root, a.request, user)
        print(_("Request {n} rejected.").format(n=r["id"]))
        return 0
    if a.cmd == "approve":
        req = next((r for r in rq.pending(root) if int(r["id"]) == a.request), None)
        if req is None:
            raise ValueError(_("there is no waiting request {n} (openpnid requests lists them)").format(n=a.request))
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise ValueError(_("approve asks a person for confirmation: run it on a terminal (or use the page Requests of the dashboard)"))
        print(_("Request {n} of {actor}: {op} {params}").format(n=req["id"], actor=req["actor"], op=req["op"], params=json.dumps(req["params"], ensure_ascii=False)))
        for line in req.get("summary", []):
            print("  " + line)
        word = _("yes")
        if input(_("Type '{word}' to carry it out: ").format(word=word)).strip().lower() != word:
            print(_("Not approved: nothing was changed."))
            return 1
        res = rq.approve(root, a.request, user)
        if res.get("refreshed"):                         # 0.15.99: checked first, as in the dashboard
            print(_("The project changed since it was asked and it would now do something else — nothing was changed. Its new changes:"))
            for line in res.get("changes", []):
                print("  " + line)
            print(_("Run openpnid approve {n} again if they are right.").format(n=a.request))
            return 1
        if not res.get("ok"):
            print(_("ERROR: {message}").format(message=res["error"]["message"]))
            if res.get("failed"):
                print(_("Request {n} could not be carried out: it is no longer waiting (openpnid reject {n} dismisses it).").format(n=a.request))
            return 1
        for line in res.get("changes", []):
            print("  " + line)
        print(_("Request {n} carried out.").format(n=a.request))
        return 0
    return None
