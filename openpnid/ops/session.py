"""0.14.0 — a working session that can be taken back as a whole.

Before an AI (or a script) starts a piece of work it opens a session: the model files are copied aside, on this computer, next
to the database. At the end the session says what changed, object by object, and is kept — or undone: the files go back as they
were and are loaded again. Tags given during an undone session are retired, never given again (a hole in the numbering, as
when an object is deleted). Undoing also throws away what a person changed in the dashboard meanwhile: asked by an AI it waits
for the approval of a person."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .. import project as prj
from ..i18n import _
from .core import LOAD_ORDER, OpError, op


def _dir(ws) -> Path:
    dbf = prj.db_file(ws.root, ws.db.config)
    return dbf.parent.parent / "sessions" / dbf.stem


def _dir_at(root) -> Path:
    """0.15.92: the same folder from the project folder alone (the assistant strip of the dashboard)."""
    root = Path(root).resolve()
    dbf = prj.db_file(root, json.loads((root / "project.json").read_text(encoding="utf-8")))
    return dbf.parent.parent / "sessions" / dbf.stem


def _index_at(root) -> list[dict]:
    try:
        f = _dir_at(root) / "sessions.json"
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
    except (OSError, ValueError):
        return []


def _index(ws) -> list[dict]:
    f = _dir(ws) / "sessions.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
    except (OSError, ValueError):
        return []


def _write_index(ws, rows: list[dict]) -> None:
    d = _dir(ws)
    d.mkdir(parents=True, exist_ok=True)
    (d / "sessions.json").write_text(json.dumps(rows[-50:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _open_session(ws, sid=None) -> dict:
    rows = _index(ws)
    if sid is not None:
        row = next((r for r in rows if r["id"] == sid), None)
        if row is None:
            raise OpError("unknown_session", _("there is no session {n}").format(n=sid))
        return row
    row = next((r for r in reversed(rows) if r["state"] == "open"), None)
    if row is None:
        raise OpError("no_session", _("no session is open: session_begin opens one"))
    return row


def _then(ws, row: dict) -> dict:
    out = {}
    for key in LOAD_ORDER:
        f = _dir(ws) / str(row["id"]) / (key + ".json")
        out[key] = f.read_bytes() if f.exists() else None
    return out


def _json(raw) -> dict:
    try:
        return json.loads(raw.decode("utf-8")) if raw else {}
    except ValueError:
        return {}


def _items(pfd: dict) -> dict:
    out = {}
    for e in pfd.get("equipment", []) or []:
        for s in e.get("sub", []) or []:
            key = s.get("tag") or "{eq}/{cls}/{name}".format(eq=e.get("name"), cls=s.get("class"), name=s.get("name"))      # i18n: skip
            out[key] = s
    for t in pfd.get("typicals", []) or []:
        for s in t.get("sub", []) or []:
            out["{code}.{role}".format(code=t.get("code"), role=s.get("role"))] = s      # i18n: skip
    return out


def changes_since(ws, row: dict) -> dict:
    """What is different from the start of the session, object by object."""
    then = _then(ws, row)
    old = {k: _json(v) for k, v in then.items()}
    new = {k: (ws.data(k) if k in ws.models.files else {}) for k in LOAD_ORDER}
    files = [k for k in LOAD_ORDER if k in ws.models.files and
             (ws.models.files[k].path.read_bytes() if ws.models.files[k].path.exists() else None) != then[k]]
    eq_old = {str(e.get("id") or e.get("name")): e.get("name") for e in old["pfd"].get("equipment", []) or []}
    eq_new = {str(e.get("id") or e.get("name")): e.get("name") for e in new["pfd"].get("equipment", []) or []}
    it_old, it_new = _items(old["pfd"]), _items(new["pfd"])
    attrs = {}
    for key in sorted(set(it_old) & set(it_new)):
        a, b = it_old[key].get("attrs") or {}, it_new[key].get("attrs") or {}
        diff = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
        if diff:
            attrs[key] = diff
    ln = lambda m: {str(x.get("number") or "{f}>{t}".format(f=x.get("from"), t=x.get("to"))): x for x in m.get("lines", []) or []}      # noqa: E731  # i18n: skip
    l_old, l_new = ln(old["piping"]), ln(new["piping"])
    ctrl = {}
    for sec in ("setpoints", "alarms", "thresholds", "loops", "interlocks", "connections"):
        d = len(new["ctrl"].get(sec, []) or []) - len(old["ctrl"].get(sec, []) or [])
        if d:
            ctrl[sec] = d
    return {"files_changed": files,
            "equipment_added": [eq_new[k] for k in eq_new if k not in eq_old], "equipment_removed": [eq_old[k] for k in eq_old if k not in eq_new],
            "items_added": sorted(k for k in it_new if k not in it_old), "items_removed": sorted(k for k in it_old if k not in it_new),
            "attributes_changed": attrs,
            "lines_added": sorted(k for k in l_new if k not in l_old), "lines_removed": sorted(k for k in l_old if k not in l_new),
            "lines_changed": sorted(k for k in set(l_old) & set(l_new) if l_old[k] != l_new[k]),
            "control_rows": ctrl}


@op("session_begin", "write", "Opens a working session: the model files are copied aside so that everything done from now on can be undone "
                              "together. Open one before a piece of work of more than a couple of operations.", group="session",
    params={"note": {"type": "string", "description": "what the session is for, in a few words"}})
def session_begin(ws, p, preview):
    rows = _index(ws)
    if any(r["state"] == "open" for r in rows):
        r = next(r for r in rows if r["state"] == "open")
        raise OpError("session_open", _("session {n} ('{note}') is still open: end it (session_end) or undo it (session_undo) first").format(n=r["id"], note=r.get("note", "")))
    if preview:
        return {"changes": [_("a session is opened")]}
    sid = max([r["id"] for r in rows] + [0]) + 1
    d = _dir(ws) / str(sid)
    d.mkdir(parents=True, exist_ok=True)
    for key, mf in ws.models.files.items():
        if mf.path.exists():
            (d / (key + ".json")).write_bytes(mf.path.read_bytes())
    from .sheet_image import drawings                  # 0.17.2 (issue #37): the drawings of the P&ID too (sheet_place, placed_reset)
    for dw in drawings(ws.root, ws.db.config):
        (d / "drawings").mkdir(exist_ok=True)
        (d / "drawings" / dw.name).write_bytes(dw.read_bytes())
    rows.append({"id": sid, "state": "open", "note": p.get("note") or "", "actor": ws.actor.label, "started": datetime.now().isoformat(timespec="seconds")})
    _write_index(ws, rows)
    return {"changes": [_("session {n} opened").format(n=sid)], "data": {"session": sid}}


@op("session_changes", "read", "What changed since the open session started, object by object: equipment, tagged items, attributes, lines, control rows.",
    group="session", params={"session": {"type": "integer", "description": "default: the open one"}})
def session_changes(ws, p, preview):
    row = _open_session(ws, p.get("session"))
    from .read import _not_carried_out
    return {"data": {"session": row["id"], "note": row.get("note", ""), "state": row["state"], **changes_since(ws, row), **_not_carried_out(ws)}}


@op("session_end", "write", "Closes the open session and keeps what was done. Returns what changed, object by object: tell it to the user.",
    group="session", params={})
def session_end(ws, p, preview):
    row = _open_session(ws)
    summary = changes_since(ws, row)
    if preview:
        return {"changes": [_("session {n} is closed and kept").format(n=row["id"])], "data": summary}
    rows = _index(ws)
    for r in rows:
        if r["id"] == row["id"]:
            r.update(state="kept", ended=datetime.now().isoformat(timespec="seconds"))
    _write_index(ws, rows)
    return {"changes": [_("session {n} closed and kept").format(n=row["id"])], "data": summary}


@op("session_undo", "destructive", "Takes back everything done since the session started: the model files return as they were and are loaded "
                                   "again. Tags given meanwhile are retired. What a person changed in the dashboard meanwhile is lost too: asked "
                                   "by an AI it waits for the approval of a person.", group="session",
    params={"session": {"type": "integer", "description": "default: the open one"}})
def session_undo(ws, p, preview):
    row = _open_session(ws, p.get("session"))
    if row["state"] == "undone":
        raise OpError("already_undone", _("session {n} was already undone").format(n=row["id"]))
    summary = changes_since(ws, row)
    files = summary["files_changed"]
    changes = [_("session {n}: the {models} model(s) go back as they were at {when}").format(n=row["id"], models=", ".join(files) or "-", when=row["started"])]
    from .sheet_image import drawings                  # 0.17.2 (issue #37): a drawing changed by an operation goes back too
    saved_dir = _dir(ws) / str(row["id"]) / "drawings"
    pid_dir = drawings(ws.root, ws.db.config)[0].parent if drawings(ws.root, ws.db.config) else None
    back = [q for q in sorted(saved_dir.glob("*.drawio")) if pid_dir is not None and (pid_dir / q.name).exists()
            and (pid_dir / q.name).read_bytes() != q.read_bytes()] if saved_dir.is_dir() else []
    if back:
        changes.append(_("the drawing(s) {files} go back as they were (the version now goes into their history)").format(files=", ".join(q.name for q in back)))
    if preview or not (files or back):
        return {"changes": changes, "data": summary}
    if back:
        from ..drawing_history import before_write
        for q in back:
            before_write(ws.db, pid_dir / q.name, _("before session_undo"))
            (pid_dir / q.name).write_bytes(q.read_bytes())
    if not files:
        rows = _index(ws)
        for r in rows:
            if r["id"] == row["id"]:
                r.update(state="undone", ended=datetime.now().isoformat(timespec="seconds"), undone_by=ws.actor.label)
        _write_index(ws, rows)
        return {"changes": changes, "data": summary}
    then = _then(ws, row)
    for key in files:
        path = ws.models.files[key].path
        ws._before[key] = path.read_bytes() if path.exists() else None
        if then[key] is None:                       # the model did not exist: an empty one, so that its Load empties the database too
            path.write_text(json.dumps({"level": key.upper()}) + "\n", encoding="utf-8")
        else:
            path.write_bytes(then[key])
        ws.saved.append(key)
    ws.reopen()
    # 0.15.47: the files as they were, with the errors they had then (a Load that skips records is no reason to keep the session)
    ws.load(*[k for k in files if ws.models.files[k].path.exists()], partial_ok=True)
    rows = _index(ws)
    for r in rows:
        if r["id"] == row["id"]:
            r.update(state="undone", ended=datetime.now().isoformat(timespec="seconds"), undone_by=ws.actor.label)
    _write_index(ws, rows)
    return {"changes": changes, "data": summary}
