"""0.17.2 (issue #45, decided on 30/12) — a change accepted in one project, proposed in another project made from it
(`save-as`): `requests_replay`. Objects are matched by the identity they had when the project was copied (00_management/
identity_map.json, written by save-as in the copy), not by the tag alone: after the copy the same tag can be given to two different
objects. Each step is previewed in the other project first; the answer says applicable, already there, or not applicable with the
reason. What is applicable becomes a proposal there, accepted by a person in that project like any other. In the first project the
request remembers where it was proposed; `request_only_here` marks a request that is not offered."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from ..i18n import _
from . import requests as rq
from .core import OpError, op

TAG_LIKE = re.compile(r"^\d{5}[A-Z]{1,4}\d{3}[A-Z]?$")


def _target_root(ws, target: str) -> Path:
    from .. import project as prj
    t = str(target or "").strip()
    reg = prj.registry()
    if t in reg:
        t = reg[t].get("path", "")
    root = Path(t).expanduser()
    if not (root / prj.PROJECT_FILE).is_file():
        raise OpError("unknown_project", _("'{target}' is not a project on this computer — a folder or a code of the Projects page").format(target=target))
    if root.resolve() == Path(ws.root).resolve():
        raise OpError("refused", _("the other project is this one"))
    return root.resolve()


def identity_map(a: Path, b: Path) -> dict | None:
    """The map of the copy, from whichever of the two projects is the copy of the other (or both copies of one origin: the map of
    the target first)."""
    for root in (b, a):
        try:
            m = json.loads((root / "00_management" / "identity_map.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(m, dict) and isinstance(m.get("items"), dict):
            return m
    return None


def _names(params) -> list[str]:
    """The tags a request names in its parameters (also inside lists and in 'TAG:N1')."""
    out = []

    def walk(v):
        if isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, str):
            head = v.split(":", 1)[0].strip()
            if TAG_LIKE.match(head):
                out.append(head)
    walk(params)
    return sorted(set(out))


def _tag_in(root: Path, tag: str) -> dict | None:
    from ..db import ProjectDB
    db = ProjectDB(root)
    try:
        r = db.rows("SELECT se.class_code, se.name FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id WHERE t.tag15p = ? AND se.status = 'active'", (tag,))
        return dict(r[0]) if r else None
    finally:
        db.con.close()


def check_one(src: Path, dst: Path, req: dict, imap: dict | None) -> dict:
    """{id, op, state: applicable | already | not_applicable, why, changes}."""
    from . import run as ops_run
    out = {"id": req.get("id"), "op": req.get("op")}
    if req.get("only_here"):
        return {**out, "state": "not_applicable", "why": _("marked only for this project")}
    items = (imap or {}).get("items") or {}
    for tag in _names(req.get("params")):
        was = items.get(tag)
        if was is None:
            return {**out, "state": "not_applicable", "why": _("{tag} was made after the copy: in the other project the same tag may be another object — "
                                                               "say which object it is there").format(tag=tag)}
        there = _tag_in(dst, tag)
        if there is None:
            return {**out, "state": "not_applicable", "why": _("{tag} is no longer there").format(tag=tag)}
        if there["class_code"] != was.get("class"):
            return {**out, "state": "not_applicable", "why": _("{tag} is a {cls} there, a {was} at the copy: not the same object").format(
                tag=tag, cls=there["class_code"], was=was.get("class"))}
    pv = ops_run(dst, req["op"], req.get("params") or {}, actor="ai:replay", approved_by="replay-preview", preview=True, journal=False)
    if not pv.get("ok"):
        return {**out, "state": "not_applicable", "why": (pv.get("error") or {}).get("message") or "?"}
    ch = [str(c) for c in pv.get("changes") or []]
    if not ch or all(re.search(r"\bunchanged\b|nothing to|already", c) for c in ch):
        return {**out, "state": "already", "why": _("it is there already"), "changes": ch}
    return {**out, "state": "applicable", "changes": ch}


@op("requests_replay", "write", "0.17.2 (issue #45): proposes in another project made from this one (save-as), or the one this was made from, the "
                                "requests and proposals accepted here (ids; status done). Objects are matched by who they were when the project was "
                                "copied, not by the tag alone. Each step is previewed there first; the answer lists applicable, already there, not "
                                "applicable with the reason. The applicable ones become proposals there: a person accepts them in that project. "
                                "Here each request remembers where it was proposed. With preview: only the list.", group="build",
    params={"target": {"type": "string", "description": "the other project: its folder or its code on the Projects page"},
            "requests": {"type": "array", "items": {"type": "integer"}, "description": "ids of requests accepted here"}},
    required=("target", "requests"))
def requests_replay(ws, p, preview):
    dst = _target_root(ws, p["target"])
    src = Path(ws.root).resolve()
    imap = identity_map(src, dst)
    if imap is None:
        raise OpError("refused", _("the two projects have no map of the copy (00_management/identity_map.json, written by save-as since 0.17.2): "
                                   "nothing can be matched safely"))
    byid = {int(r.get("id", 0)): r for r in rq.all_requests(src)}
    rows = []
    for n in p["requests"]:
        r = byid.get(int(n))
        if r is None:
            raise OpError("not_found", _("there is no request {n} here").format(n=n))
        if r.get("status") != "done":
            rows.append({"id": int(n), "op": r.get("op"), "state": "not_applicable", "why": _("it was not carried out here ({status})").format(status=r.get("status"))})
            continue
        rows.append(check_one(src, dst, r, imap))
    changes = [_("request {n} ({op}): {state}{why}").format(n=x["id"], op=x["op"], state={"applicable": _("applicable"), "already": _("already there"),
                                                                                         "not_applicable": _("not applicable")}[x["state"]],
                                                            why=(" — " + x["why"]) if x.get("why") and x["state"] != "applicable" else "") for x in rows]
    if preview:
        return {"changes": changes, "data": {"target": str(dst), "requests": rows}}
    from . import run as ops_run
    src_code = str(ws.db.config.get("project", {}).get("code") or src.name)
    for x in rows:
        if x["state"] != "applicable":
            continue
        r = byid[int(x["id"])]
        res = ops_run(dst, r["op"], r.get("params") or {}, actor=f"ai:replay from {src_code}")
        x["proposal"] = res.get("request")
        if not res.get("ok"):
            x.update(state="not_applicable", why=(res.get("error") or {}).get("message") or "?")
    reqs = rq.all_requests(src)
    dst_code = json.loads((dst / "project.json").read_text(encoding="utf-8")).get("project", {}).get("code") or dst.name
    now = datetime.now().isoformat(timespec="seconds")
    for r in reqs:
        hit = next((x for x in rows if int(x["id"]) == int(r.get("id", 0)) and x.get("proposal")), None)
        if hit:
            r.setdefault("replayed", []).append({"project": dst_code, "path": str(dst), "request": hit["proposal"], "when": now})
    rq._write(src, reqs)
    done = [x for x in rows if x.get("proposal")]
    changes.append(_("{n} proposed in {project}: a person accepts them there").format(n=len(done), project=dst_code))
    return {"changes": changes, "data": {"target": str(dst), "requests": rows}}


@op("request_only_here", "write", "0.17.2 (issue #45): marks requests of this project as valid only here (a datum of the client, a choice of this "
                                  "project): requests_replay does not offer them. on: false takes the mark away.", group="build",
    params={"requests": {"type": "array", "items": {"type": "integer"}}, "on": {"type": "boolean", "description": "default true"}},
    required=("requests",))
def request_only_here(ws, p, preview):
    on = p.get("on") not in (False, "false", 0)
    reqs = rq.all_requests(ws.root)
    ids = {int(n) for n in p["requests"]}
    hit = [r for r in reqs if int(r.get("id", 0)) in ids]
    missing = sorted(ids - {int(r.get("id", 0)) for r in hit})
    if missing:
        raise OpError("not_found", _("there is no request {n} here").format(n=", ".join(map(str, missing))))
    if not preview:
        for r in hit:
            if on:
                r["only_here"] = True
            else:
                r.pop("only_here", None)
        rq._write(ws.root, reqs)
    word = _("only for this project") if on else _("offered to the projects made from it again")
    return {"changes": [_("request {n}: {what}").format(n=r["id"], what=word) for r in hit]}
