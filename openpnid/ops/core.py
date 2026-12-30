"""0.14.0 — the operations: one door for the dashboard, the command line and an AI.

An operation has a name, declared parameters and a kind:
    read          changes nothing;
    write         changes the model files, then loads them into the database in the order of the chain;
    destructive   a write that removes something: asked by an AI it is not carried out, it becomes a request that a person
                  approves (openpnid approve, or the page Requests of the dashboard).
Every write can be asked as a preview: the same code runs on the models in memory and nothing is saved.

The rules an AI cannot get around are here, not in a guide: the actor of a call is 'ai:<name>' or a person; an AI never writes
the status 'confirmed', never changes a confirmed value, never deletes without the approval of a person, never touches a tag.

What an operation does to the models is the same code the dashboard runs (removal, connections, guided, duplicate — moved here
from webui/), the files are saved by the same ModelFile (backup .bak, audit line, version) and loaded by the same commands.
A write whose Load fails is taken back: the files return as they were and are loaded again.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path

from .. import project as prj
from ..db import ProjectDB
from ..i18n import _

LOAD_ORDER = ("bfd", "pfd", "bal", "ctrl", "team", "piping")
KINDS = ("read", "write", "destructive")
LOCK_STALE = 900          # seconds: a lock older than this was left behind by a process that died
LOCK_WAIT = 60


class OpError(ValueError):
    """An operation refused: a stable code (for a program) and a sentence (for a person)."""

    def __init__(self, code: str, message: str, data: dict | None = None):
        super().__init__(message)
        self.code, self.message, self.data = code, message, data or {}


@dataclass
class Actor:
    name: str
    approved_by: str | None = None
    in_app: bool = False          # 0.15.93: the user pressed Accept in the app of OpenPnID inside the AI's chat (ops/mcp_apps.py)

    @property
    def is_ai(self) -> bool:
        """An AI — or a plugin (0.15.124, rule P1): plugin:<name> has the limits of an AI, the same checks, not new ones."""
        return self.name.lower().startswith(("ai:", "plugin:"))

    @property
    def restricted(self) -> bool:
        """An AI working on its own: what a person approved is carried out with that person's rights."""
        return self.is_ai and not self.approved_by

    @property
    def label(self) -> str:
        if self.approved_by:
            return _("{actor} (approved by {user})").format(actor=self.name, user=self.approved_by)
        if self.in_app:
            return _("{actor} (accepted by the user in the chat)").format(actor=self.name)
        return self.name


@dataclass
class Op:
    name: str
    kind: str
    summary: str
    params: dict
    required: tuple
    fn: object
    group: str = ""


REGISTRY: dict[str, Op] = {}


def op(name: str, kind: str, summary: str, params: dict | None = None, required: tuple = (), group: str = ""):
    """Registers an operation. params: {name: {type, description, …}} in the words of JSON Schema."""
    if kind not in KINDS:
        raise ValueError(kind)

    def deco(fn):
        REGISTRY[name] = Op(name, kind, summary, params or {}, tuple(required), fn, group)
        return fn
    return deco


def describe_ops(with_plugins: bool = False) -> list[dict]:
    """The registry as data: what the command line, the MCP server and the guide for an AI are generated from. with_plugins
    (0.15.125): also the operations of the active plugins (the command line and the MCP server; the guide stays the core's)."""
    out = []
    extra = {}
    if with_plugins:
        from .. import plugins
        extra = plugins.operations()
    for o in list(REGISTRY.values()) + list(extra.values()):
        out.append({"name": o.name, "kind": o.kind, "group": o.group, "summary": o.summary,
                    "input_schema": {"type": "object", "properties": o.params, "required": list(o.required), "additionalProperties": False}})
    return out


# ---------------------------------------------------------------------------------------------------------- the project
class Workspace:
    """A project open for one operation: database, model files, the actor, what was saved."""

    def __init__(self, root, actor: Actor):
        self.root = Path(root).resolve()
        self.actor = actor
        self.saved: list[str] = []
        self.loads: list[dict] = []
        self.warnings: list[str] = []
        self.deferred_tags = False    # 0.16.33 (issue #7): the preview of a proposal does not promise tags (others may wait before it)
        self._before: dict[str, bytes | None] = {}
        self.authorised = False       # 0.17.3: this write runs under a job a person authorised (ops/authorisation.py)
        self.in_batch = False         # a step of a batch (ops/batch.py): what needs a person is refused, not made a request
        self._lazy = False            # the step running now only writes values: its save and its Load wait (lazy_flush)
        self._lazy_saves: dict[str, list[str]] = {}
        self.db = None
        self.models = None
        self.open()

    def _marks(self) -> list:
        """Date and size of the files this workspace was read from (project.json, the database, the models)."""
        files = [self.root / "project.json", self.db.path, *(self.db.model_path(k) for k in ProjectDB.DEFAULT_MODELS)]
        out = []
        for f in files:
            try:
                st = f.stat()
                out.append((str(f), st.st_mtime_ns, st.st_size, st.st_ino))
            except OSError:
                out.append((str(f), None, None, None))
        return out

    def stale(self) -> bool:
        """Was something written since this workspace was opened?"""
        return self._opened != self._marks()

    def open(self) -> None:
        from ..webui.models import Models
        self.db = ProjectDB(self.root)
        self._opened = self._marks()              # before the models are read: a write in between is seen as one
        self.models = Models(self.db)

    def close(self) -> None:
        if self.db is not None:
            try:
                self.db.con.close()
            except Exception:        # noqa: BLE001 — a connection a Load already closed
                pass
            self.db = None

    def reopen(self) -> None:
        self.close()
        self.open()

    def data(self, key: str) -> dict:
        return self.models.files[key].data

    # ---- the save and the Load of a step that only writes values wait for the next one that needs them (ops/batch.py)
    @property
    def lazy_pending(self) -> set:
        return set(self._lazy_saves)

    def lazy_begin(self) -> None:
        self._lazy = True

    def lazy_end(self) -> None:
        self._lazy = False

    def lazy_drop(self) -> None:
        self._lazy_saves.clear()

    def lazy_flush(self, what: str) -> None:
        """Saves the models that wait, each once, and loads them in the order of the chain."""
        self._lazy = False
        waiting, self._lazy_saves = self._lazy_saves, {}
        for key in LOAD_ORDER:
            if key in waiting:
                self.save(key, what if len(waiting[key]) > 1 else waiting[key][0])
        self.load(*waiting)

    def save(self, key: str, what: str) -> None:
        if self._lazy:
            self._lazy_saves.setdefault(key, []).append(what)
            return
        mf = self.models.files[key]
        if key not in self._before:
            self._before[key] = mf.path.read_bytes() if mf.path.exists() else None
        mf.data.setdefault("level", key.upper())
        mf.path.parent.mkdir(parents=True, exist_ok=True)
        mf.save(self.actor.label, what)
        if key not in self.saved:
            self.saved.append(key)

    def _load_one(self, key: str) -> dict:
        from ..webui import actions
        act = next((a for a in self.models.forms["actions"] if a["id"] == "load_" + key), None)
        if act is None:
            raise OpError("no_load", _("no Load is defined for the model '{model}'").format(model=key))
        paths = {k: str(mf.path.relative_to(self.root).as_posix()) for k, mf in self.models.files.items()}
        if act["cmd"] == ["load", "{%s}" % key, "--prune"] and not self.db.needs_upgrade() and not self.db.needs_capture():
            code, out = self._load_here(self.models.files[key].path)
        else:                                          # another command, or a database to upgrade first: the command does it all
            db = self.db
            self.close()
            code, out, _secs = actions.run(db, act["cmd"], paths)
        self.close()
        self.open()
        lines = [ln for ln in (out or "").splitlines() if ln.strip()]
        return {"model": key, "code": code, "output": lines[-12:]}

    def _load_here(self, path: Path) -> tuple[int, str]:
        """`openpnid load FILE --prune` in this process: the same function and the same output as the command, without starting Python
        again (that start was most of the time of an operation). An error leaves the database as it was, as the command does."""
        from ..__main__ import load_command
        from ..webui import actions
        actions.wait_idle(self.root)                   # a drawing is being generated from the same database: after it
        lines: list[str] = []
        try:
            code = load_command(self.db, path, True, say=lambda text="": lines.append(str(text)))
        except (KeyError, ValueError, FileNotFoundError, sqlite3.IntegrityError) as e:
            self.db.con.rollback()
            lines += [_("ERROR: {message}").format(message=e.args[0] if e.args else e), _("Nothing was written to the database.")]
            code = 1
        return code, "\n".join(lines)

    def load(self, *keys: str, partial_ok: bool = False) -> None:
        """Loads the models named, in the order of the chain. A Load that fails takes the whole operation back. partial_ok (0.15.47,
        the corrections): a Load that skipped records the correction did not touch is not a failure — the output says which."""
        if self._lazy:
            return
        for key in LOAD_ORDER:
            if key not in keys:
                continue
            r = self._load_one(key)
            self.loads.append(r)
            if r["code"] == 2 and partial_ok:
                self.warnings.append(_("the Load of the {model} model still skipped records (see its output): the Status says what is left").format(model=key))
                continue
            if r["code"] != 0:
                self.rollback()
                text = "\n".join(r["output"])
                if r["code"] == 2:
                    raise OpError("load_skipped", _("the Load of the {model} model did not take every record, so nothing was changed (the files are as "
                                                    "before). If the record named below is not the one of this operation, the model had an error "
                                                    "already: it has to be corrected first.\n{output}").format(model=key, output=text), {"load": r})
                raise OpError("load_failed", _("the Load of the {model} model failed, so nothing was changed (the files are as before):\n{output}")
                              .format(model=key, output=text), {"load": r})

    def rollback(self) -> None:
        """The files this operation saved go back as they were, and the database follows them."""
        keys = list(self._before)
        for key, raw in self._before.items():
            path = self.models.files[key].path
            if raw is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(raw)
        self._before.clear()
        self.saved.clear()
        self.reopen()
        for key in LOAD_ORDER:
            if key in keys and self.models.files[key].path.exists():
                try:
                    self._load_one(key)
                except (OpError, OSError, ValueError):        # the files are back: the next Load brings the database in line
                    pass

    # ------------------------------------------------------------------------------------------------ finding things
    def tag_row(self, tag: str):
        rows = self.db.rows("SELECT t.tag15p, t.status, se.id AS sid, se.class_code, se.name, se.role, se.equipment_id, e.typical_code, e.name AS equipment "
                            "FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id JOIN equipment e ON e.id = se.equipment_id "
                            "WHERE t.tag15p = ? ORDER BY (t.status = 'active') DESC LIMIT 1", (tag,))
        return rows[0] if rows else None

    def item_record(self, tag: str) -> tuple[dict, dict, bool]:
        """(record of the item in the PFD model, its parent, in a typical?) for a tag. An object of an instance is its master."""
        r = self.tag_row(tag)
        if r is None or r["status"] != "active":
            raise OpError("unknown_tag", _("'{tag}' is not the tag of a loaded item").format(tag=tag))
        pfd = self.data("pfd")
        if r["typical_code"]:
            for t in pfd.get("typicals", []):
                if t.get("code") == r["typical_code"]:
                    for s in t.get("sub", []) or []:
                        if s.get("role") == r["role"]:
                            return s, t, True
        else:
            for e in pfd.get("equipment", []):
                if str(e.get("id")) == str(r["equipment_id"]):
                    for s in e.get("sub", []) or []:
                        if s.get("tag") == tag or (not s.get("tag") and s.get("class") == r["class_code"] and s.get("name") == r["name"]):
                            return s, e, False
        raise OpError("not_in_file", _("{tag} is in the database but not in the PFD model file: Load the PFD model and try again").format(tag=tag))


# ------------------------------------------------------------------------------------------------- one writer at a time
def _lock_path(root: Path, what: str = "ops") -> Path:
    cfg = json.loads((Path(root) / "project.json").read_text(encoding="utf-8"))
    dbf = prj.db_file(Path(root), cfg)
    return dbf.with_name(dbf.name + f".{what}.lock")


class Lock:
    """One operation that writes at a time on a project (the dashboard has its own guard: a form is refused when its file
    changed since the page was opened)."""

    def __init__(self, root, what: str = "ops"):
        self.path = _lock_path(Path(root), what)      # 0.16.62 (#49): 'accept' — one acceptance of a proposal at a time

    def __enter__(self):
        end = time.time() + LOCK_WAIT
        self.path.parent.mkdir(parents=True, exist_ok=True)
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode("ascii"))
                os.close(fd)
                return self
            except FileExistsError:
                try:
                    if time.time() - self.path.stat().st_mtime > LOCK_STALE:
                        self.path.unlink(missing_ok=True)
                        continue
                except OSError:
                    continue
                if time.time() > end:
                    raise OpError("busy", _("another operation is writing to this project: try again in a moment"))
                time.sleep(0.2)

    def __exit__(self, *exc):
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            pass
        return False


# ------------------------------------------------------------------------------------------------------------- running
def _check_params(o: Op, params: dict | None) -> dict:
    params = dict(params or {})
    unknown = sorted(set(params) - set(o.params))
    if unknown:
        raise OpError("unknown_parameter", _("{op}: unknown parameter(s) {names} — it takes: {known}")
                      .format(op=o.name, names=", ".join(unknown), known=", ".join(o.params) or "-"))
    missing = [k for k in o.required if params.get(k) in (None, "")]
    if missing:
        raise OpError("missing_parameter", _("{op}: parameter(s) missing: {names}").format(op=o.name, names=", ".join(missing)))
    kinds = {"string": str, "integer": int, "boolean": bool, "object": dict, "array": list}
    for k, v in params.items():
        want = o.params[k].get("type")
        if want == "integer" and isinstance(v, str) and v.strip().lstrip("-").isdigit():
            params[k] = v = int(v)
        if want == "string" and isinstance(v, (int, float)) and not isinstance(v, bool):
            params[k] = v = str(v)
        if want in kinds and v is not None and not isinstance(v, kinds[want]):
            raise OpError("wrong_type", _("{op}: parameter '{name}' must be {type}").format(op=o.name, name=k, type=want))
    return params


def default_actor() -> str:
    return prj.env("ACTOR") or prj.current_user() or "user"


def run(root, name: str, params: dict | None = None, actor: str | None = None, preview: bool = False, approved_by: str | None = None,
        in_app: bool = False, journal: bool = True, deferred_tags: bool = False) -> dict:
    """Runs one operation (_run); 0.15.92 (point 70): what an AI ran is written in the journal of the assistant strip (ops/assistant).
    in_app (0.15.93): the user accepted it in the app of OpenPnID inside the chat of the AI — it is not made a proposal again, and keeps
    every limit of an AI (it is not a person's approval). journal = False (0.15.99): the check made before a proposal is carried out
    or shown again — not a line of the journal (the caller writes the one line when it fails). deferred_tags (0.16.33): a preview of a
    waiting proposal — the tags it would give are said "given on acceptance", as when the proposal was made."""
    res = _run(root, name, params, actor, preview, approved_by, in_app, deferred_tags)
    who = actor or ""
    if journal and who.lower().startswith("ai:"):
        from . import assistant
        assistant.record(root, res, params, who)
        if res.get("authorised") and res.get("ok"):          # 0.17.3: the summary of an authorised job
            from . import authorisation
            authorisation.written(root, res["authorised"], res)
    return res


def _run(root, name: str, params: dict | None = None, actor: str | None = None, preview: bool = False, approved_by: str | None = None,
         in_app: bool = False, deferred_tags: bool = False) -> dict:
    """Runs one operation and returns its result as data — never raises for something the caller got wrong.
    {ok, op, kind, preview, actor, changes: [sentences], data: {…}, saved: [models], loads: [{model, code, output}], warnings: […]}
    or {ok: false, error: {code, message}}; a destructive operation asked by an AI: {ok: true, needs_approval: true, request: n}."""
    from . import requests as rq
    from . import assistant as assistant_mod
    root = Path(root).resolve()
    act = Actor(actor or default_actor(), approved_by, in_app)
    base = {"op": name, "preview": bool(preview), "actor": act.label}
    o = REGISTRY.get(name)
    if o is None and "." in name:                        # 0.15.125: an operation of an active plugin, '<plugin>.<name>'
        from .. import plugins
        o = plugins.operation(name)
    if o is None:
        return {"ok": False, **base, "error": {"code": "unknown_operation", "message": _("unknown operation '{name}' — openpnid ops lists them").format(name=name)}}
    base["kind"] = o.kind
    ws = None
    try:
        params = _check_params(o, params)
        if o.kind != "read" and not preview:
            other = prj.open_elsewhere(Path(root))
            if other:
                raise OpError("open_elsewhere", _("this project is open on the computer {host}: close the dashboard there first").format(host=other.get("host", "?")))
        ws = Workspace(root, act)
        ws.deferred_tags = bool(deferred_tags and preview)
        if o.kind == "read":
            res = o.fn(ws, params, True) or {}
            return {"ok": True, **base, "preview": False, "data": res.get("data", res), "warnings": ws.warnings + list(res.get("warnings", []))}
        if o.kind == "destructive" and act.restricted and not preview:
            res = o.fn(ws, params, True) or {}
            req = rq.add(Path(root), name, params, act.name, list(res.get("changes", [])), stamp=assistant_mod.files_stamp(root))
            if req.get("already"):                      # 0.15.86 (point 69): asked twice — still the one request
                msg = _("Nothing was changed. The same request {n} is already waiting for a person to approve it (the page Requests of the "
                        "dashboard, or: openpnid approve {n}): it was not asked again.").format(n=req["id"])
            else:
                msg = _("Nothing was changed. This removes something, so a person has to approve it: request {n} is waiting "
                        "(the page Requests of the dashboard, or: openpnid approve {n}). Tell the user what it does and why.").format(n=req["id"])
            return {"ok": True, **base, "needs_approval": True, "request": req["id"], "changes": req["summary"], "message": msg,
                    **({"already_waiting": True} if req.get("already") else {})}
        job = None                                     # 0.17.3: a person authorised the whole job (ops/authorisation.py)
        if o.kind == "write" and act.restricted and not act.in_app and not preview and name not in assistant_mod.NOT_PROPOSED \
                and assistant_mod.proposals_on(root):
            from . import authorisation
            job = authorisation.covers(root, name, act.name)
            if job:
                base["authorised"] = job["id"]
                ws.authorised = True
        if o.kind == "write" and act.restricted and not act.in_app and not preview and name not in assistant_mod.NOT_PROPOSED and not job and (
                assistant_mod.proposals_on(root) or name == "propose_group"):      # 0.16.58 (issue #6): a group of an AI is always a proposal
            ws.deferred_tags = True                    # 0.16.33 (issue #7): other proposals may be accepted first — no tag promised
            res = o.fn(ws, params, True) or {}         # 0.15.92 (point 70): "the AI proposes, I accept" — the preview becomes a proposal
            from .group import has_removals
            if name == "propose_group" and has_removals(params):        # 0.17.1: a group that removes something waits for a person
                req = rq.add(Path(root), name, params, act.name, list(res.get("changes", [])), stamp=assistant_mod.files_stamp(root))
                msg = _("Nothing was changed. This group removes something, so a person has to approve it: request {n} is waiting "
                        "(the page Requests of the dashboard, or: openpnid approve {n}). Tell the user what it does and why.").format(n=req["id"])
                return {"ok": True, **base, "needs_approval": True, "request": req["id"], "changes": req["summary"], "message": msg,
                        **({"already_waiting": True} if req.get("already") else {})}
            req = rq.add(Path(root), name, params, act.name, list(res.get("changes", [])), kind="proposal", stamp=assistant_mod.files_stamp(root))
            msg = _("Nothing was changed yet. The user wants to accept the changes of an AI one by one: proposal {n} waits in the assistant "
                    "strip of the dashboard (Accept / Reject). Tell the user what it does and why; screen says later whether it was accepted.").format(n=req["id"])
            from .authorisation import hint
            msg = " ".join(x for x in (msg, hint(root, act.name)) if x)
            return {"ok": True, **base, "needs_approval": True, "proposal": True, "request": req["id"], "changes": req["summary"], "message": msg,
                    **({"already_waiting": True} if req.get("already") else {})}
        if preview:
            res = o.fn(ws, params, True) or {}
        else:
            with Lock(root):
                if ws.stale():         # 0.16.62 (#49): the models as they are now — another operation may have saved them while this one waited
                    ws.reopen()
                res = o.fn(ws, params, False) or {}
        return {"ok": True, **base, "changes": list(res.get("changes", [])), "data": res.get("data", {}), "saved": list(ws.saved),
                "loads": ws.loads, "warnings": ws.warnings + list(res.get("warnings", []))}
    except OpError as e:
        if ws is not None and ws.saved:
            ws.rollback()
        return {"ok": False, **base, "error": {"code": e.code, "message": e.message, **({"data": e.data} if e.data else {})}}
    except sqlite3.Error as e:
        if ws is not None and ws.saved:
            ws.rollback()
        return {"ok": False, **base, "error": {"code": "no_database", "message": _("the database of this project is missing or cannot be read ({error}). It is outside the project folder, so a "
                                                                                 "folder copied by hand has none: run openpnid init, then openpnid load of each model file (the "
                                                                                 "dashboard does it by itself). To copy a project use openpnid save-as").format(error=e)}}
    except (ValueError, KeyError, FileNotFoundError) as e:
        if ws is not None and ws.saved:
            ws.rollback()
        text = str(e.args[0]) if e.args else str(e)
        return {"ok": False, **base, "error": {"code": "refused", "message": text}}
    finally:
        if ws is not None:
            ws.close()
