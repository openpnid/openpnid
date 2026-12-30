"""Many steps in one operation: one project opened once, a Load only when a step needs it, all or nothing, one undo.

A complete plant is about two thousand operations. Asked one by one, each opens the project, checks, saves and loads the model it
changed: that is where the time goes. `batch` takes the same steps in order and

- keeps the project open from the first to the last step;
- groups the steps that only write values on what is already there (LAZY: attributes, setpoints, alarms, line data, balance…): they are
  written together and loaded once — before a step that needs the database up to date, and at the end. A step that makes something
  (an item, a line, a mount) is loaded at once, because its tag or number comes from the Load;
- a step may use the result of an earlier one: "$tank.tag" is the field `tag` of the answer of the step with id `tank`, "$3.tag" of step 3,
  also inside a text ("$tank.tag:N1");
- all or nothing: the model files and the database are put aside at the start; the first step that fails puts them back as they were (no
  tag is used up) and the answer says which step and why;
- one undo: the batch is a session of its own (or part of the one that is open).

The models that come out are those of the same steps run one by one. A batch never goes round an approval: with *The AI proposes, I
accept* on, the whole batch is one proposal; a step that needs a person (a removal, a safety parameter) stops it before anything is
written.
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path

from ..i18n import _
from . import group
from .core import LOAD_ORDER, REGISTRY, OpError, _check_params, op

MAX_STEPS = 1000
# Steps that only write values on objects already in the database: they read of it what no other of them changes, so their Load can wait.
# The value: the models whose waiting VALUES the step does read — loaded first.
LAZY = {"attrs_set": (), "nozzle_attrs_set": (), "setpoint_set": (), "alarm_set": ("pfd",), "threshold_set": (), "interlock_set": ("pfd",),
        "equipment_states_set": (), "line_set": (), "line_values_set": (), "balance_set": (), "consumption_set": ()}
WRITES = {"attrs_set": "pfd", "nozzle_attrs_set": "pfd", "line_set": "piping", "line_values_set": "piping", "balance_set": "bal", "consumption_set": "bal"}
# Not steps: what is not a change of the models (its files would not go back), or is a decision of a person
NOT_HERE_GROUPS = frozenset({"assistant", "session", "review", "projects", "parts", "classes"})
NOT_HERE = group.NOT_IN_A_GROUP | {"batch", "blueprint_export", "role_set", "role_reset", "control_confirm", "requests_replay", "request_only_here",
                                   "placed_reset", "sheet_place", "line_route", "header_space", "sheet_note_done", "sheet_relayout", "users_add"}
REF_RE = re.compile(r"\$(\w+)\.(\w+(?:\.\w+)*)")


def read_steps(p) -> list[dict]:
    """[{k, id, op, params}] checked as far as they can be before running; OpError says which step is wrong."""
    steps = p.get("steps")
    if isinstance(steps, str):
        try:
            steps = json.loads(steps)
        except ValueError:
            raise OpError("bad_request", _("steps: a list of {{op, params}}, as JSON")) from None
    if not isinstance(steps, list) or not steps:
        raise OpError("missing_parameter", _("{op}: parameter(s) missing: {names}").format(op="batch", names="steps"))
    if len(steps) > MAX_STEPS:
        raise OpError("too_many_steps", _("a batch has at most {n} steps ({m} given): split the work in two").format(n=MAX_STEPS, m=len(steps)))
    out, ids = [], set()
    for k, s in enumerate(steps, start=1):
        if not isinstance(s, dict) or not s.get("op"):
            raise OpError("bad_request", _("step {k}: {{op, params}} expected").format(k=k), {"step": k})
        name = str(s["op"]).strip()
        o = REGISTRY.get(name)
        if o is None:
            raise OpError("unknown_operation", _("step {k}: unknown operation '{name}' — openpnid ops lists them").format(k=k, name=name), {"step": k})
        if o.kind not in ("write", "destructive") or name in NOT_HERE or o.group in NOT_HERE_GROUPS:
            raise OpError("not_in_a_batch", _("step {k}: {name} cannot be a step of a batch (only operations that change the models; generate comes after "
                                              "the batch)").format(k=k, name=name), {"step": k})
        sid = str(s.get("id") or "").strip()
        if sid and (not re.fullmatch(r"[A-Za-z_]\w*", sid) or sid in ids):
            raise OpError("bad_request", _("step {k}: id '{id}' — letters, digits and _, starting with a letter, once in the batch").format(k=k, id=sid), {"step": k})
        params = s.get("params") or {}
        for ref, _field in REF_RE.findall(json.dumps(params, ensure_ascii=False)):
            if not (ref in ids or (ref.isdigit() and 0 < int(ref) < k)):
                raise OpError("bad_request", _("step {k} ({name}): ${ref} is not an earlier step").format(k=k, name=name, ref=ref), {"step": k})
        try:
            if not REF_RE.search(json.dumps(params, ensure_ascii=False)):
                params = _check_params(o, params)
        except OpError as e:
            raise OpError(e.code, _("step {k} ({name}): {message}").format(k=k, name=name, message=e.message), {"step": k}) from None
        ids.add(sid)
        out.append({"k": k, "id": sid, "op": name, "params": params})
    return out


def fill(value, results: dict, k: int):
    """The references to earlier results in the parameters of step k, replaced; a value that is only a reference keeps its type."""
    def one(m):
        got = results[m[1]]
        for part in m[2].split("."):
            got = got.get(part) if isinstance(got, dict) else None
        if got is None:
            have = ", ".join(sorted(x for x, v in results[m[1]].items() if v is not None)) if isinstance(results[m[1]], dict) else ""
            raise OpError("bad_request", _("step {k}: step {ref} answered no '{field}' (it has: {have})").format(k=k, ref=m[1], field=m[2], have=have or "-"))
        return got
    if isinstance(value, str):
        m = REF_RE.fullmatch(value)
        return one(m) if m else REF_RE.sub(lambda x: str(one(x)), value)
    if isinstance(value, dict):
        return {a: fill(b, results, k) for a, b in value.items()}
    if isinstance(value, list):
        return [fill(x, results, k) for x in value]
    return value


class Aside:
    """The model files and the database as they are now, to put back byte by byte."""

    def __init__(self, ws):
        self.dir = Path(tempfile.mkdtemp(prefix="openpnid-batch-"))
        self.db_path = ws.db.path
        self.models = {k: (mf.path, mf.path.read_bytes() if mf.path.exists() else None) for k, mf in ws.models.files.items()}
        self.config = (ws.root / "project.json", (ws.root / "project.json").read_bytes())
        con = sqlite3.connect(self.dir / "db")
        try:
            ws.db.con.backup(con)
        finally:
            con.close()

    def back(self, ws) -> None:
        ws.close()
        src, dst = sqlite3.connect(self.dir / "db"), sqlite3.connect(self.db_path, timeout=10)
        try:
            src.backup(dst)
        finally:
            src.close()
            dst.close()
        for path, raw in self.models.values():
            if raw is None:
                path.unlink(missing_ok=True)
            elif not path.exists() or path.read_bytes() != raw:
                path.write_bytes(raw)
        if self.config[0].read_bytes() != self.config[1]:
            self.config[0].write_bytes(self.config[1])
        ws.saved.clear()
        ws._before.clear()
        ws.open()

    def drop(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)


def _message(e: Exception) -> tuple[str, str]:
    if isinstance(e, OpError):
        return e.code, e.message
    return "refused", str(e.args[0]) if getattr(e, "args", None) else str(e)


ERRORS = (OpError, ValueError, KeyError, FileNotFoundError, PermissionError, sqlite3.Error)


class Runner:
    """Runs the steps on one open project (the Workspace of the batch)."""

    def __init__(self, ws, steps: list[dict]):
        self.ws, self.steps = ws, steps
        self.results: dict = {}
        self.changes: list[str] = []
        self.answers: list[dict] = []
        self.waiting: list[dict] = []              # lazy steps written in memory, not saved nor loaded yet
        self.good: Aside | None = None             # the project at the last Load, while lazy steps wait: to find which one a Load refuses
        self.loads = 0

    def _refuse(self, step: dict, code: str, message: str):
        return OpError("batch_step_failed", _("step {k} ({name}): {message} — nothing was changed").format(k=step["k"], name=step["op"], message=message),
                       {"step": step["k"], "id": step["id"], "op": step["op"], "code": code})

    def _one(self, step: dict) -> dict:
        o = REGISTRY[step["op"]]
        if o.kind == "destructive" and self.ws.actor.restricted:
            raise OpError("needs_person", _("it removes something, so a person approves it: leave it out of the batch, or send it by itself"))
        if getattr(self.ws, "authorised", False):                 # 0.17.3: an authorised job covers what it covers, one by one
            from .authorisation import KEPT_OUT
            if step["op"] in KEPT_OUT:
                raise OpError("needs_person", _("a person approves it: leave it out of the batch, or send it by itself"))
        res = o.fn(self.ws, _check_params(o, fill(step["params"], self.results, step["k"])), False) or {}
        if isinstance(res.get("data"), dict) and res["data"].get("needs_approval"):
            raise OpError("needs_person", _("a person approves it: leave it out of the batch, or send it by itself"))
        return res

    def _must_load(self, step: dict) -> bool:
        """Do the waiting values have to be loaded before this step?"""
        pending = self.ws.lazy_pending
        if not pending:
            return False
        if step["op"] not in LAZY:
            return True
        mine = WRITES.get(step["op"], "ctrl")
        return bool(pending & set(LAZY[step["op"]])) or any(LOAD_ORDER.index(p) > LOAD_ORDER.index(mine) for p in pending)

    def flush(self) -> None:
        """Saves and loads what waits. A Load that refuses it is told step by step: the project goes back to the last Load and the waiting
        steps run one at a time, until the one that does not pass."""
        if not self.ws.lazy_pending:
            return
        try:
            self.ws.lazy_flush(_("batch: {n} change(s)").format(n=len(self.waiting)))
            self.loads += 1
        except ERRORS as e:
            code, message = _message(e)
            waiting, self.waiting = self.waiting, []
            self.ws.lazy_drop()
            self.good.back(self.ws)
            for step in waiting:
                try:
                    self._one(step)
                except ERRORS as why:
                    raise self._refuse(step, *_message(why)) from None
            raise self._refuse(waiting[-1], code, message) from None
        self.waiting = []
        if self.good is not None:
            self.good.drop()
            self.good = None

    def run(self) -> None:
        for step in self.steps:
            try:
                if self._must_load(step):
                    self.flush()
                lazy = step["op"] in LAZY
                if lazy:
                    if self.good is None:
                        self.good = Aside(self.ws)
                    self.ws.lazy_begin()
                    self.waiting.append(step)
                n = len(self.ws.loads)
                try:
                    res = self._one(step)
                finally:
                    self.ws.lazy_end()
                self.loads += len(self.ws.loads) - n
            except ERRORS as e:
                if isinstance(e, OpError) and e.code == "batch_step_failed":
                    raise
                raise self._refuse(step, *_message(e)) from None
            data = res.get("data") if isinstance(res.get("data"), dict) else {}
            self.results[str(step["k"])] = data
            if step["id"]:
                self.results[step["id"]] = data
            self.changes += [_("step {k} ({name}): {change}").format(k=step["k"], name=step["op"], change=c) for c in res.get("changes", [])]
            self.ws.warnings += [_("step {k}: {warning}").format(k=step["k"], warning=w) for w in res.get("warnings", [])]
            small = {a: b for a, b in data.items() if isinstance(b, (str, int, float)) and not isinstance(b, bool)}
            if small or step["id"]:
                self.answers.append({"step": step["k"], **({"id": step["id"]} if step["id"] else {}), "op": step["op"], "data": small})
        self.flush()

    def close(self) -> None:
        if self.good is not None:
            self.good.drop()


@op("batch", "write", "Many steps in one call: the project is opened once, the steps that only write values are loaded together, all or nothing. Use it "
                      "for any piece of work of more than a few operations: it is many times faster than one call per step, and the models are the "
                      "same. steps: [{op, params, id?}] in order, at most 1000; a step uses the result of an earlier one with \"$id.field\" or "
                      "\"$3.field\" (the tag just given: \"$tank.tag\", \"$tank.tag:N1\"). The first step that fails puts everything back as it was "
                      "and the answer says which step and why (batch_step_failed, data.step). One undo (session_undo) takes the whole batch back. A step "
                      "that needs a person — a removal, a safety parameter — stops it before anything is written: send that one by itself. Not "
                      "generate, sheets, parts, sessions, decisions. preview runs the steps on a copy.", group="build",
    params={"steps": {"type": "array", "items": {"type": "object"}, "description": "[{op, params, id?}] in the order they run"},
            "title": {"type": "string", "description": "what the batch does, in a few words"}},
    required=("steps",))
def batch(ws, p, preview):
    from . import session as ses
    steps = read_steps(p)
    if ws.actor.restricted:                                   # said before anything runs
        gone = [s for s in steps if REGISTRY[s["op"]].kind == "destructive"]
        if gone:
            raise OpError("needs_person", _("step {k} ({name}) removes something, so a person approves it: leave it out of the batch, or send it by itself — "
                                            "nothing was changed").format(k=gone[0]["k"], name=gone[0]["op"]), {"step": gone[0]["k"]})
    title = " ".join(str(p.get("title") or "").split()) or _("batch")
    head = _("{title}: {n} step(s)").format(title=title, n=len(steps))
    t0 = time.time()
    if preview:
        dst = group._copy(ws)
        from .core import Workspace
        other = Workspace(dst, ws.actor)
        other.in_batch = True
        run = Runner(other, steps)
        try:
            run.run()
        finally:
            run.close()
            other.close()
            group._drop(dst)
        return {"changes": [head] + run.changes, "warnings": other.warnings, "data": {"steps": len(steps)}}
    aside, opened = Aside(ws), None
    ws.in_batch = True
    run = Runner(ws, steps)
    try:
        if not any(r.get("state") == "open" for r in ses._index(ws)):
            opened = ses.session_begin(ws, {"note": title}, False)["data"]["session"]
        run.run()
    except BaseException:
        ws.lazy_drop()
        aside.back(ws)
        if opened is not None:
            group._session_state(ws, opened, "undone")
        raise
    finally:
        run.close()
        aside.drop()
        ws.in_batch = False
    if opened is not None:
        group._session_state(ws, opened, "kept")
    return {"changes": [head] + run.changes, "data": {"steps": len(steps), "loads": run.loads, "seconds": round(time.time() - t0, 1), "session": opened,
                                                      "results": run.answers}}
