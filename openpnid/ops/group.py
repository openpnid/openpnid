"""0.16.58 (issue #6, I-054) — a group of steps that depend on each other, proposed, accepted, rejected and undone as one.

An AI that has to free a nozzle and then connect it (line_reconnect, then connect), or remove a line and make it again, cannot send
the steps as separate proposals: each one is checked on the project as it is now, so the second is refused until the first is
accepted. `propose_group` takes the steps in order (at most 30) and becomes ONE proposal:

- its preview runs the steps for real on a copy of the project (model files and database in a temporary folder), each on the result
  of the ones before; what it says is the sum of their changes, step by step. The first step that fails stops it and says which;
- accepted, the steps run in order on the project, in a session of their own (one Undo takes back the whole group); one that fails
  takes back what the steps before did, and the proposal is closed as failed with the step and its error;
- rejected, nothing happens. Approve selected treats it as one row.

Steps are operations that write (kind write), not generate, not the sessions, not another group: those are not changes of the
model, or are their own proposals. 0.17.1 (decision of 30/12): removals (operations of kind destructive: delete, replace_item…) may be
steps too — the preview names them first, and a group that removes something is a request a person approves in the dashboard (never
accepted in the chat with the rights of the AI).
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
from pathlib import Path

from .. import project as prj
from ..i18n import _
from .core import REGISTRY, Actor, OpError, Workspace, _check_params, op

MAX_STEPS = 30
NOT_IN_A_GROUP = frozenset({"propose_group", "generate", "update_all", "lists_update", "session_begin", "session_end", "session_undo", "suggest",
                            "class_propose", "project_close", "project_open", "project_fork", "settings_set", "workflow_mark",
                            "phase_complete", "phase_reopen", "review_decide", "safety_mark"})
COPY_SKIP = ("*.drawio", "*.drawio.bak", "*.svg", "*.pdf", "*.png", "*.jpg", "*.ods", "*.odt", "*.xlsx", "*.zip", "*.mp4",
             ".git", "versions", "__pycache__", "04_lists", "05_procurement", "media")


def _steps(p) -> list[tuple[int, str, dict]]:
    """The steps as (number, operation, parameters checked), or an OpError that says which step is wrong."""
    steps = p.get("steps")
    if isinstance(steps, str):
        try:
            steps = json.loads(steps)
        except ValueError:
            raise OpError("bad_request", _("steps: a list of {{op, params}}, as JSON")) from None
    if not isinstance(steps, list) or not steps:
        raise OpError("missing_parameter", _("{op}: parameter(s) missing: {names}").format(op="propose_group", names="steps"))
    if len(steps) > MAX_STEPS:
        raise OpError("too_many_steps", _("a group has at most {n} steps ({m} given): split the work in two groups").format(n=MAX_STEPS, m=len(steps)))
    out = []
    for k, s in enumerate(steps, start=1):
        if not isinstance(s, dict) or not s.get("op"):
            raise OpError("bad_request", _("step {k}: {{op, params}} expected").format(k=k))
        name = str(s["op"]).strip()
        o = REGISTRY.get(name)
        if o is None:
            raise OpError("unknown_operation", _("step {k}: unknown operation '{name}' — openpnid ops lists them").format(k=k, name=name))
        if o.kind not in ("write", "destructive") or name in NOT_IN_A_GROUP:
            raise OpError("not_in_a_group", _("step {k}: {name} cannot be a step of a group (only operations that change the model; "
                                              "generate comes after the group)").format(k=k, name=name))
        try:
            params = _check_params(o, s.get("params") or {})
        except OpError as e:
            raise OpError(e.code, _("step {k} ({name}): {message}").format(k=k, name=name, message=e.message)) from None
        out.append((k, name, params))
    return out


def removals(steps) -> list[tuple[int, str]]:
    """0.17.1: the steps that remove something (kind destructive): (number, operation)."""
    return [(k, name) for k, name, _q in steps if REGISTRY[name].kind == "destructive"]


def has_removals(params: dict) -> bool:
    """0.17.1: does a group (the parameters of propose_group) remove something? False when the steps do not read."""
    try:
        return bool(removals(_steps(params)))
    except OpError:
        return False


def _run_steps(root: Path, actor: Actor, steps, deferred: bool = False) -> tuple[list[str], list[str], dict]:
    """Runs the steps for real on the project at root, in order. Returns (changes, warnings, {model: bytes before the group}); raises
    OpError('group_step_failed') at the first that fails, with .before = the files as they were before the group, for every model a
    step saved (the one that failed included)."""
    changes, warnings, before = [], [], {}
    for k, name, params in steps:
        wsk = Workspace(root, actor)
        wsk.deferred_tags = deferred
        res = None
        try:
            res = REGISTRY[name].fn(wsk, params, False) or {}
        except (OpError, ValueError, KeyError) as e:
            msg = e.message if isinstance(e, OpError) else (str(e.args[0]) if e.args else str(e))
            err = OpError("group_step_failed", _("step {k} ({name}): {message}").format(k=k, name=name, message=msg), {"step": k, "op": name})
            err.before = before
            raise err from None
        finally:
            for key, raw in wsk._before.items():         # the first step that saved a model has it as it was before the group
                before.setdefault(key, raw)
            warnings += wsk.warnings + (list(res.get("warnings", [])) if isinstance(res, dict) else [])
            wsk.close()
        lines = list(res.get("changes", [])) or [_("nothing to change")]
        changes += [_("step {k} ({name}): {change}").format(k=k, name=name, change=c) for c in lines]
    return changes, warnings, before


def _copy(ws) -> Path:
    """The project as it is now, in a temporary folder with a database of its own (model files, project.json, the small files of the
    project; not the drawings, lists and procurement)."""
    tmp = Path(tempfile.mkdtemp(prefix="openpnid-group-"))
    dst = tmp / ws.root.name
    shutil.copytree(ws.root, dst, ignore=shutil.ignore_patterns(*COPY_SKIP))
    prj.mark_temporary(dst)                                       # 0.17.6 (issue #53): never in the registry, no safety copy
    cfg = json.loads((dst / "project.json").read_text(encoding="utf-8"))
    cfg.setdefault("toolchain", {})["db"] = "project.db"          # never the database of the project itself
    (dst / "project.json").write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    dbf = prj.db_file(dst, cfg)
    dbf.parent.mkdir(parents=True, exist_ok=True)
    target = sqlite3.connect(dbf)
    try:
        ws.db.con.backup(target)
    finally:
        target.close()
    return dst


def _drop(dst: Path) -> None:
    try:
        cfg = json.loads((dst / "project.json").read_text(encoding="utf-8"))
        dbf = prj.db_file(dst, cfg)
        for f in (dbf, dbf.with_name(dbf.name + "-wal"), dbf.with_name(dbf.name + "-shm"), dbf.with_name(dbf.name + ".ops.lock")):
            f.unlink(missing_ok=True)
    except (OSError, ValueError):
        pass
    shutil.rmtree(dst.parent, ignore_errors=True)


@op("propose_group", "write", "0.16.58 (issue #6): steps that depend on each other — free a nozzle and then connect it (line_reconnect, then connect), "
                              "take a line away and make it again, add a tap and mount on it — sent as ONE proposal: its preview runs the steps "
                              "in order on a copy of the project, each on the result of the ones before; accepted, they run in order in a session "
                              "of their own (one Undo takes them all back); one that fails takes back the ones before. At most 30 steps; only "
                              "operations that change the model (not generate). 0.17.1: removals may be steps too — then the group is a "
                              "request a person approves in the dashboard, never accepted in the chat.", group="assistant",
    params={"title": {"type": "string", "description": "what the group does, in a few words (shown above its steps)"},
            "steps": {"type": "array", "items": {"type": "object"}, "description": "[{op, params}] in the order they run"}},
    required=("title", "steps"))
def propose_group(ws, p, preview):
    title = " ".join(str(p.get("title") or "").split())
    if not title:
        raise OpError("empty_value", _("title: say what the group does, in a few words"))
    steps = _steps(p)
    head = _("group '{title}': {n} step(s), accepted or rejected together").format(title=title, n=len(steps))
    gone = removals(steps)
    heads = [head]
    if gone:                                             # 0.17.1: what the group removes, before everything else
        heads.append(_("it removes something — a person approves it in the dashboard: {list}").format(
            list=", ".join(_("step {k} ({name})").format(k=k, name=n) for k, n in gone)))
    if gone and not preview and ws.actor.is_ai and not ws.actor.approved_by:
        raise OpError("needs_person", _("this group removes something ({list}): a person approves it in the dashboard (strip or page Requests), "
                                        "not in the chat").format(list=", ".join(n for _k, n in gone)))
    if preview:
        dst = _copy(ws)
        try:
            ws.close()                                   # the copy works with its own database; the project's is not touched
            changes, warnings, _before = _run_steps(dst, Actor(ws.actor.name, ws.actor.approved_by or "preview", ws.actor.in_app), steps,
                                                    deferred=ws.deferred_tags)
        finally:
            _drop(dst)
            ws.open()
        return {"changes": heads + changes, "warnings": warnings, "data": {"title": title, "steps": [{"op": n, "params": q} for _k, n, q in steps],
                                                                         "removals": [k for k, _n in gone]}}
    from . import session as ses
    opened = None
    if not any(r.get("state") == "open" for r in ses._index(ws)):
        opened = ses.session_begin(ws, {"note": _("group: {title}").format(title=title)}, False)["data"]["session"]
    ws.close()
    try:
        changes, warnings, before = _run_steps(ws.root, ws.actor, steps)
    except OpError as e:
        ws.open()
        for key, raw in getattr(e, "before", {}).items():
            ws._before.setdefault(key, raw)
            if key not in ws.saved:
                ws.saved.append(key)
        if opened is not None:
            _session_state(ws, opened, "undone")
        raise                                            # core takes back what the steps saved (ws.saved, ws._before) and loads again
    ws.open()
    for key, raw in before.items():
        ws._before.setdefault(key, raw)
    ws.warnings += warnings
    if opened is not None:
        _session_state(ws, opened, "kept")
    return {"changes": heads + changes, "data": {"title": title, "steps": len(steps), "session": opened}}


def _session_state(ws, sid: int, state: str) -> None:
    from datetime import datetime
    from . import session as ses
    rows = ses._index(ws)
    for r in rows:
        if r["id"] == sid:
            r.update(state=state, ended=datetime.now().isoformat(timespec="seconds"))
    ses._write_index(ws, rows)
