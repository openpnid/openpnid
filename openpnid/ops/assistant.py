"""0.15.92 (point 70, B) — the assistant strip: what the dashboard knows of the AI that works on the project, and what the AI knows of
the dashboard.

- The **activity** of an AI: every operation an actor 'ai:*' runs is written as one line (time, operation, what changed, the objects
  it named) in a small journal on this computer, next to the database — never in the project folder. The strip of the dashboard
  shows it while the AI works, with the Undo of its session.
- **"The AI proposes, I accept"**: a switch of the project (00_management/assistant.json, off by default). On, a write of an AI is not
  carried out: it becomes a proposal (00_management/ai_requests.json, the same file as the requests of a destructive operation) with
  the changes of its preview; the user accepts or rejects it in the strip. A proposal whose files changed since is previewed again
  before it is carried out: if it would do something else now, the user sees the new changes and accepts again.
- **What the user has in front of them** (operation screen): the dashboard sends the page, its title, the object open and the fields
  changed and not saved; it is kept in the memory of the server and in a file on this computer (never in the project folder).
- **Suggestions** (operation suggest): a short text the AI writes in the strip, with the proposal it refers to; the user closes it or
  accepts it.

Nothing here talks to the internet: the AI talks to the local server (MCP) or to the command line, the dashboard reads the files."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from .. import project as prj
from ..i18n import _
from .core import OpError, op

SETTINGS = Path("00_management") / "assistant.json"
KEEP_ACTIVITY = 200
KEEP_SUGGESTIONS = 50
RECENT_HOURS = 12                  # the strip opens by itself when an AI worked on the project in the last hours
# writes of an AI that stay writes when proposals are on: bookkeeping of the AI itself, not changes to the plant
NOT_PROPOSED = frozenset({"session_begin", "session_end", "suggest", "class_propose", "project_close", "issue_report"})      # 0.15.130: a file of its own, nothing of the project
OBJECT_PARAMS = ("tag", "equipment", "line", "target", "item", "from_ref", "to_ref", "ref", "host", "typical", "code")


# ------------------------------------------------------------------------------------------------------------- where
def local_dir(root) -> Path:
    """The folder of the strip on this computer: next to the sessions, outside the project folder."""
    root = Path(root).resolve()
    cfg = json.loads((root / "project.json").read_text(encoding="utf-8"))
    dbf = prj.db_file(root, cfg)
    return dbf.parent.parent / "assistant" / dbf.stem


def _read_json(f: Path, default):
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else default
    except (OSError, ValueError):
        return default


def _write_json(f: Path, data) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(f)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ------------------------------------------------------------------------------------------------- the switch
def settings(root) -> dict:
    data = _read_json(Path(root) / SETTINGS, {})
    return data if isinstance(data, dict) else {}


def proposals_on(root) -> bool:
    return bool(settings(root).get("propose"))


def set_proposals(root, on: bool, user: str) -> None:
    data = settings(root)
    data.update(propose=bool(on), changed_by=user or "", changed_at=_now())
    f = Path(root) / SETTINGS
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


_STAMPS: dict = {}           # 0.15.99: root -> (what the files say on the disk, stamp): the strip asks it every few seconds
_VIEWS: dict = {}            # 0.15.99: (root, request, stamp) -> how a waiting proposal looks on the files of now


def _stat_key(root: Path) -> tuple | None:
    try:
        cfg_file = root / "project.json"
        cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    from ..webui.models import DEFAULT_MODELS
    models = {**DEFAULT_MODELS, **((cfg.get("toolchain") or {}).get("models") or {})}
    out = []
    for key in sorted(models):
        f = root / str(models[key])
        try:
            st = f.stat()
            out.append((key, str(models[key]), st.st_mtime_ns, st.st_size))
        except OSError:
            out.append((key, str(models[key]), None, None))
    return tuple(out)


def files_stamp(root) -> str:
    """A fingerprint of the model files: a proposal remembers it, the Accept compares it. 0.15.99: computed again only when a file
    changed on the disk (time and size)."""
    root = Path(root)
    key = _stat_key(root)
    if key is None:
        return ""
    kept = _STAMPS.get(str(root))
    if kept and kept[0] == key:
        return kept[1]
    h = hashlib.sha1()
    for name, rel, _t, _s in key:
        h.update(name.encode("utf-8"))
        try:
            h.update((root / rel).read_bytes())
        except OSError:
            h.update(b"-")
    stamp = h.hexdigest()[:16]
    _STAMPS[str(root)] = (key, stamp)
    return stamp


# ---------------------------------------------------------------------------------------------- the activity
def objects_of(params: dict) -> list[str]:
    """The objects an operation names (tags, equipment, lines, references), for the links of the strip."""
    out = []
    for k in OBJECT_PARAMS:
        v = (params or {}).get(k)
        if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
            out.append("{k}={v}".format(k=k, v=str(v).strip()[:60]))      # i18n: skip
    return out[:6]


def record(root, result: dict, params: dict | None, actor: str) -> None:
    """One line of the journal for an operation of an AI. Never in the way of the operation."""
    try:
        d = local_dir(root)
        f = d / "activity.json"
        rows = _read_json(f, [])
        if not isinstance(rows, list):
            rows = []
        err = (result.get("error") or {}) if not result.get("ok") else {}
        row = {"id": max([int(r.get("id", 0)) for r in rows] + [0]) + 1, "ts": _now(), "actor": result.get("actor") or actor,
               "op": result.get("op"), "kind": result.get("kind") or "", "preview": bool(result.get("preview")), "ok": bool(result.get("ok")),
               "changes": [str(c) for c in (result.get("changes") or [])][:8], "objects": objects_of(params or {})}
        if err:
            row["error"] = str(err.get("message") or err.get("code") or "")[:400]
        if result.get("needs_approval"):
            row["request"] = result.get("request")
            row["proposal"] = bool(result.get("proposal"))
        rows.append(row)
        _write_json(f, rows[-KEEP_ACTIVITY:])
    except Exception:          # noqa: BLE001 — the journal never stops an operation
        pass


def activity(root, n: int = 15) -> list[dict]:
    rows = _read_json(local_dir(root) / "activity.json", [])
    return list(reversed(rows if isinstance(rows, list) else []))[:n]


def recent(root) -> bool:
    """An AI worked here in the last hours, or something of an AI waits for the user."""
    from . import requests as rq
    if rq.pending(root) or open_suggestions(root):
        return True
    rows = activity(root, 1)
    if not rows:
        return False
    try:
        return datetime.now() - datetime.fromisoformat(rows[0]["ts"]) < timedelta(hours=RECENT_HOURS)
    except (KeyError, ValueError):
        return False


def ai_sessions(root, n: int = 3) -> list[dict]:
    """The last working sessions (open first), for the Undo of the strip."""
    from .session import _index_at
    rows = [r for r in _index_at(root) if r.get("state") in ("open", "kept")]
    rows.sort(key=lambda r: (r.get("state") != "open", -int(r.get("id", 0))))
    return rows[:n]


# ---------------------------------------------------------------------------------------- what the user sees
SCREEN_KEYS = ("path", "title", "heading", "changed", "selection")


def set_screen(root, data: dict, last: tuple | None = None) -> dict:
    """What the browser sent (assistant.js), cleaned: texts cut, at most 40 changed fields; `last` = the box 'Last action' of the
    session of that browser (label, code, output, seconds). Returns what was kept."""
    clean = {"at": _now()}
    for k in ("path", "title", "heading", "selection"):
        v = data.get(k)
        if isinstance(v, str) and v.strip():
            clean[k] = v.strip()[:300]
    ch = []
    for c in (data.get("changed") or [])[:40]:
        if isinstance(c, dict) and c.get("name"):
            ch.append({k: str(c.get(k) or "")[:200] for k in ("name", "label", "from", "to")})
    if ch:
        clean["changed"] = ch
    clean["object"] = object_of_path(root, clean.get("path", ""))
    if last:
        label, code, text, _secs = last
        clean["last_action"] = {"label": str(label), "outcome": "ok" if code == 0 else ("partial" if code == 2 else "failed"),
                                "output": [ln for ln in str(text or "").splitlines() if ln.strip()][-12:]}
    try:
        _write_json(local_dir(root) / "screen.json", clean)
    except OSError:
        pass
    return clean


def object_of_path(root, path: str) -> dict:
    """The object a page of the dashboard is about, from its address: {kind, tag | equipment | line | typical} or {}."""
    path = re.sub(r"^/p/[^/]+", "", (path or "").split("#")[0])
    q = ""
    if "?" in path:
        path, q = path.split("?", 1)
    m = re.match(r"/goto-tag$", path)
    if m:
        t = re.search(r"(?:^|&)tag=([^&]+)", q)
        return {"kind": "item", "tag": t[1]} if t else {}
    m = re.match(r"/model/pfd/(equipment|typicals)/(\d+)(?:/t?sub/(\d+))?", path)
    if m:
        try:
            from ..webui.models import Models
            from ..db import ProjectDB
            db = ProjectDB(Path(root))
            try:
                pfd = Models(db).files["pfd"].data
            finally:
                db.con.close()
            sec = pfd.get("equipment" if m[1] == "equipment" else "typicals", []) or []
            rec = sec[int(m[2])]
            if m[3] is not None:
                sub = (rec.get("sub") or [])[int(m[3])]
                if m[1] == "typicals":
                    return {"kind": "typical_item", "typical": rec.get("code"), "role": sub.get("role"), "class": sub.get("class")}
                return {"kind": "item", "tag": sub.get("tag") or "", "class": sub.get("class"), "name": sub.get("name")}
            if m[1] == "typicals":
                return {"kind": "typical", "typical": rec.get("code")}
            return {"kind": "equipment", "equipment": rec.get("id"), "name": rec.get("name")}
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            return {}
    m = re.match(r"/model/piping/lines/(\d+)", path)
    if m:
        try:
            from ..webui.models import Models
            from ..db import ProjectDB
            db = ProjectDB(Path(root))
            try:
                rec = (Models(db).files["piping"].data.get("lines") or [])[int(m[1])]
            finally:
                db.con.close()
            return {"kind": "line", "line": rec.get("number"), "from": rec.get("from"), "to": rec.get("to")}
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            return {}
    return {}


def screen(root) -> dict:
    return _read_json(local_dir(root) / "screen.json", {})


# ----------------------------------------------------------------------------------------------- suggestions
def _suggestions(root) -> list[dict]:
    rows = _read_json(local_dir(root) / "suggestions.json", [])
    return rows if isinstance(rows, list) else []


def open_suggestions(root) -> list[dict]:
    return [s for s in _suggestions(root) if s.get("state") == "open"]


def add_suggestion(root, text: str, actor: str, request: int | None = None, obj: str = "") -> dict:
    rows = _suggestions(root)
    s = {"id": max([int(r.get("id", 0)) for r in rows] + [0]) + 1, "ts": _now(), "actor": actor, "text": text.strip()[:1000], "state": "open"}
    if request:
        s["request"] = int(request)
    if obj:
        s["object"] = obj.strip()[:80]
    rows.append(s)
    _write_json(local_dir(root) / "suggestions.json", rows[-KEEP_SUGGESTIONS:])
    return s


def close_suggestion(root, sid: int, state: str, user: str) -> dict:
    rows = _suggestions(root)
    for s in rows:
        if int(s.get("id", 0)) == int(sid):
            if s.get("state") != "open":
                raise ValueError(_("suggestion {n} is not open any more").format(n=sid))
            s.update(state=state, closed=_now(), closed_by=user or "")
            _write_json(local_dir(root) / "suggestions.json", rows)
            return s
    raise ValueError(_("there is no suggestion {n}").format(n=sid))


# ------------------------------------------------------------------------------------------------ proposals
def _journal(root, res: dict, req: dict) -> None:
    if str(req.get("actor") or "").lower().startswith("ai:"):
        record(root, res, req.get("params"), req["actor"])


def accept(root, rid: int, user: str, in_app: bool = False, seen: str = "") -> dict:
    """Accept a waiting proposal (or approve a request: requests.approve comes here too). 0.15.99: always checked first (its preview):
    - the check answers with an error (the project changed: what it names is gone, already done…) → nothing is carried out, it is closed
      as 'failed' with that error, one line in the journal ({ok: false, failed: true, error});
    - it would do something else now than what it said → nothing is carried out and it shows the new changes ({ok: true, refreshed: true}),
      unless `seen` is the stamp of the files of now (the user accepted the new changes, shown in the strip by view());
    - else it is carried out as the AI, approved by the user (or, in_app, with the rights of the AI); a run that fails closes it as 'failed'."""
    from . import core
    root = Path(root)
    with core.Lock(root, "accept"):     # 0.16.62 (#49): two accepts at the same moment (a double click, two tabs) — one after the other,
        return _accept(root, rid, user, in_app, seen)     # and the second reads the status the first left: done, nothing runs twice


def _accept(root: Path, rid: int, user: str, in_app: bool, seen: str) -> dict:
    from . import core
    from . import requests as rq
    req = next((r for r in rq.all_requests(root) if int(r.get("id", 0)) == int(rid)), None)
    if req is None:
        raise ValueError(_("there is no request {n}").format(n=rid))
    if req.get("status") == "failed":
        raise ValueError(_("request {n} could not be carried out ({error}): dismiss it").format(n=rid, error=(req.get("error") or {}).get("message") or "?"))
    if req.get("status") != "pending":
        raise ValueError(_("request {n} is not waiting any more (it is {status})").format(n=rid, status=req.get("status")))
    if in_app and req.get("kind") != "proposal":
        raise ValueError(_("request {n} removes or takes back something: a person approves it in the dashboard (strip or page Requests)").format(n=rid))
    approver = None if in_app else (user or "user")
    pre = core.run(root, req["op"], req["params"], actor=req["actor"], preview=True, approved_by=approver, in_app=in_app, journal=False,
                   deferred_tags=req.get("kind") == "proposal")
    if not pre.get("ok"):
        _journal(root, pre, req)
        rq.fail(root, rid, user or "user", pre.get("error") or {})
        return {**pre, "failed": True, "request": rid}
    now = list(pre.get("changes") or [])
    stamp = files_stamp(root)
    if rq.comparable(now) != rq.comparable(req.get("summary")) and not (seen and seen == stamp):
        rq.refresh(root, rid, now, stamp)
        return {"ok": True, "refreshed": True, "request": rid, "changes": now}
    if now != list(req.get("summary") or []):
        rq.refresh(root, rid, now, stamp)          # what it said when it was carried out
    if in_app:                     # 0.15.93: accepted in the chat — carried out with the rights of the AI, not of a person
        res = core.run(root, req["op"], req["params"], actor=req["actor"], in_app=True)
    else:
        res = core.run(root, req["op"], req["params"], actor=req["actor"], approved_by=user or "user")
    if not res.get("ok"):
        rq.fail(root, rid, user or "user", res.get("error") or {})
        return {**res, "failed": True, "request": rid}
    if not res.get("needs_approval"):
        rq._close(root, rid, "done", user or "user")
    return res


def view(root, req: dict) -> dict:
    """0.15.99: how a waiting proposal or request looks on the files of now, without writing anything: {summary, stamp, changed, error}.
    Previewed again only when the files changed since it was made (once per state of the files: the strip asks every few seconds)."""
    from . import core
    from . import requests as rq
    root = Path(root)
    stamp = files_stamp(root)
    old = list(req.get("summary") or [])
    if req.get("stamp") and req["stamp"] == stamp:
        return {"summary": old, "stamp": stamp, "changed": False, "error": None}
    key = (str(root), int(req.get("id", 0)), stamp)
    if key not in _VIEWS:
        if len(_VIEWS) > 200:
            _VIEWS.clear()
        try:
            pre = core.run(root, req["op"], req.get("params") or {}, actor=req.get("actor"), preview=True, approved_by="user", journal=False,
                           deferred_tags=req.get("kind") == "proposal")
        except Exception as e:          # noqa: BLE001 — the strip shows what it can
            pre = {"ok": False, "error": {"code": "refused", "message": str(e)}}
        if pre.get("ok"):
            now = list(pre.get("changes") or [])
            _VIEWS[key] = {"summary": now, "stamp": stamp, "changed": rq.comparable(now) != rq.comparable(old), "error": None}
        else:
            _VIEWS[key] = {"summary": old, "stamp": stamp, "changed": False, "error": (pre.get("error") or {}).get("message") or "?"}
    return _VIEWS[key]


# --------------------------------------------------------------------------------------------- the operations
@op("screen", "read", "What the user has in front of them in the dashboard: the page, its title, the object open (item, equipment, line, "
                      "typical), the fields changed and not saved, the findings of the last Check on that object, the last action and its "
                      "outcome, the proposals and requests waiting. Call it when the user says 'here', 'this', 'why does it give an error here'.",
    group="assistant")
def screen_op(ws, p, preview):
    from . import requests as rq
    from .read import issues_of, stored_issues
    sc = screen(ws.root)
    out = {"dashboard_open": bool(sc), **sc}
    if sc.get("at"):
        try:
            age = (datetime.now() - datetime.fromisoformat(sc["at"])).total_seconds()
            out["seconds_ago"] = int(age)
        except ValueError:
            pass
    obj = sc.get("object") or {}
    if obj.get("tag"):
        out["check_findings"] = issues_of(stored_issues(ws.db), [obj["tag"]])
    out["waiting"] = [{k: r.get(k) for k in ("id", "kind", "op", "params", "summary", "asked")} for r in rq.pending(ws.root)]
    from .read import _not_carried_out
    out.update(_not_carried_out(ws))           # 0.15.99
    out["suggestions"] = [{k: s.get(k) for k in ("id", "text", "state", "closed_by")} for s in _suggestions(ws.root)[-5:]]
    out["proposals_on"] = proposals_on(ws.root)
    from . import authorisation
    job = authorisation.current(ws.root)       # 0.17.3
    out["authorised_job"] = {k: job.get(k) for k in ("by", "until", "session", "actor", "note", "writes")} if job else None
    if not sc:
        out["note"] = _("the dashboard has not been opened on this computer since the program started, or the strip of the assistant "
                        "could not tell it: ask the user which page and object they mean")
    return {"data": out}


@op("suggest", "write", "Shows a short suggestion to the user in the assistant strip of the dashboard (it changes nothing in the project). "
                        "Link it to a waiting proposal with 'request': the user can accept it from the suggestion.", group="assistant",
    params={"text": {"type": "string", "description": "the suggestion, one or two sentences"},
            "request": {"type": "integer", "description": "the number of a waiting proposal or request it refers to"},
            "object": {"type": "string", "description": "the tag, line or equipment it is about"}}, required=("text",))
def suggest_op(ws, p, preview):
    text = (p.get("text") or "").strip()
    if not text:
        raise OpError("missing_parameter", _("suggest: the text is empty"))
    if p.get("request"):
        from . import requests as rq
        if not any(int(r.get("id", 0)) == int(p["request"]) and r.get("status") == "pending" for r in rq.all_requests(ws.root)):
            raise OpError("unknown_request", _("there is no waiting request {n}: suggest without it, or make the proposal first").format(n=p["request"]))
    if preview:
        return {"changes": [_("a suggestion is shown in the assistant strip")]}
    s = add_suggestion(ws.root, text, ws.actor.label, p.get("request"), p.get("object") or "")
    return {"changes": [_("suggestion {n} shown in the assistant strip").format(n=s["id"])], "data": {"suggestion": s["id"]}}


@op("issue_report", "write", "0.16.59 (LISTA 92): reports a problem of OpenPnID — a wrong result, a refusal that should not be, a message that does not say "
                             "what to do. It becomes a row of ISSUES.md of the project with the version, the system and the object; an open row that "
                             "says the same is not written twice. Nothing is sent anywhere: the result has the link to the form of a new issue on "
                             "GitHub, filled in — give it to the user, who decides. Not for questions about the plant.", group="assistant",
    params={"text": {"type": "string", "description": "what happens, in a few sentences (what was done, what came out)"},
            "expected": {"type": "string", "description": "what should have happened"},
            "area": {"type": "string", "description": "dashboard | model | check | P&ID | lists | AI | install | other"},
            "object": {"type": "string", "description": "the tag, line or page it is about"}}, required=("text",))
def issue_report_op(ws, p, preview):
    from .. import issue_report as ir
    text = (p.get("text") or "").strip()
    if not text:
        raise OpError("missing_parameter", _("{op}: parameter(s) missing: {names}").format(op="issue_report", names="text"))
    area = str(p.get("area") or "other").strip()
    if area not in ir.AREAS:
        raise OpError("bad_option", _("area '{a}': one of {list}").format(a=area, list=", ".join(ir.AREAS)))
    dup = ir.similar(ws.root, text)
    if preview:
        return {"changes": [_("row {n} of ISSUES.md already says it").format(n=dup["n"]) if dup else _("a row in ISSUES.md of the project")]}
    r = ir.report(ws.root, text, p.get("expected") or "", area, obj=p.get("object") or "", by=ws.actor.label)
    msg = (_("row {n} of ISSUES.md already says it: nothing written again").format(n=r["row"]["n"]) if r["duplicate"]
           else _("written in ISSUES.md, row {n}").format(n=r["row"]["n"]))
    return {"changes": [msg], "data": {"row": r["row"]["n"], "duplicate": r["duplicate"], "github_url": r["url"], "context": r["context"],
                                       "note": _("nothing was sent: give the link to the user — on GitHub they can change the text before sending it")}}
