"""0.17.3: accept a whole job of an AI. With "The AI proposes, I accept" on, every write of an AI waits for the person; a large job stops at
each one. A **person** may authorise the job instead: the writes of one AI, in one working session of this project, until an hour or until
the session is closed, are carried out as they come.

- Only a person gives it, in the strip of the dashboard or on a terminal (openpnid authorise). It is no operation: an AI cannot ask for it
  through the server nor give it to itself.
- It holds for one project, one session (the one that is open, else the next one an AI opens) and the AI that works in it; it ends at its
  hour, when the session is closed or undone, or when it is withdrawn — whichever comes first.
- It replaces the Accept of the proposals and nothing else: what removes something, a safety parameter and a confirmation still wait for a
  person, the values an AI writes stay `proposed`, and the operations of KEPT_OUT (settings, users, roles, design rules) are proposals as
  before.
- What was written is kept, one line for each operation, and shown at the end.

The files are on this computer, next to the journal of the strip, never in the project folder."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from .. import project as prj
from ..i18n import _
from . import assistant

HOURS = (0.25, 12.0)               # the shortest and the longest
KEEP = 20                          # authorisations kept with their summary
KEEP_LINES = 3000                  # lines kept of one job
# they are not the work on the plant: they stay proposals, one by one
KEPT_OUT = frozenset({"settings_set", "users_add", "role_set", "role_reset", "design_rule_set", "review_decide", "requests_replay", "request_only_here",
                      "project_fork", "project_open", "file_import", "dexpi_import", "cfihos_import", "items_import"})


def _file(root) -> Path:
    return assistant.local_dir(root) / "authorisations.json"


def _log(root, rec: dict) -> Path:
    return assistant.local_dir(root) / "authorisation-{n}.json".format(n=rec["id"])      # i18n: skip


def _rows(root) -> list[dict]:
    try:
        rows = assistant._read_json(_file(root), [])
    except (OSError, ValueError, KeyError):
        return []
    return rows if isinstance(rows, list) else []


def _write(root, rows: list[dict]) -> None:
    for old in rows[:-KEEP]:
        _log(root, old).unlink(missing_ok=True)
    assistant._write_json(_file(root), rows[-KEEP:])


def _open_session(root) -> dict | None:
    from .session import _index_at
    return next((r for r in reversed(_index_at(root)) if r.get("state") == "open"), None)


def grant(root, user: str, hours: float = 4.0, note: str = "") -> dict:
    """A person authorises the job. ValueError with a sentence when it cannot be."""
    who = (user or "").strip()
    if who.lower().startswith(("ai:", "plugin:")) or (prj.env("ACTOR") or "").lower().startswith(("ai:", "plugin:")):
        raise ValueError(_("only a person authorises a job: in the strip of the dashboard, or on a terminal"))
    try:
        hours = float(hours)
    except (TypeError, ValueError):
        raise ValueError(_("hours: a number")) from None
    if not HOURS[0] <= hours <= HOURS[1]:
        raise ValueError(_("an authorisation lasts from {lo:g} to {hi:g} hours").format(lo=HOURS[0], hi=HOURS[1]))
    if current(root):
        raise ValueError(_("a job is authorised already: withdraw it first"))
    rows = _rows(root)
    s = _open_session(root)
    now = datetime.now()
    rec = {"id": max([int(r.get("id", 0)) for r in rows] + [0]) + 1, "by": who or "user", "from": now.isoformat(timespec="seconds"),
           "until": (now + timedelta(hours=hours)).isoformat(timespec="seconds"), "note": (note or "").strip()[:300], "state": "active",
           "session": int(s["id"]) if s else None, "actor": None, "writes": 0}
    _write(root, rows + [rec])
    return rec


def close(root, state: str, by: str = "") -> dict | None:
    """Ends the authorisation that is active: withdrawn, expired, session (closed or undone)."""
    rows = _rows(root)
    rec = next((r for r in reversed(rows) if r.get("state") == "active"), None)
    if rec is None:
        return None
    rec.update(state=state, ended=assistant._now(), **({"ended_by": by} if by else {}))
    _write(root, rows)
    return rec


def current(root) -> dict | None:
    """The authorisation that is active now — past its hour, or with its session closed, it ends here."""
    rec = next((r for r in reversed(_rows(root)) if r.get("state") == "active"), None)
    if rec is None:
        return None
    try:
        if datetime.now() >= datetime.fromisoformat(rec["until"]):
            close(root, "expired")
            return None
    except (KeyError, ValueError):
        close(root, "expired")
        return None
    if rec.get("session") is not None:
        s = _open_session(root)
        if s is None or int(s["id"]) != int(rec["session"]):
            close(root, "session")
            return None
    return rec


def covers(root, name: str, actor: str) -> dict | None:
    """The authorisation under which this AI may carry out this operation now; None: the operation waits for the person as before."""
    if name in KEPT_OUT or name == "propose_group" or not actor.lower().startswith("ai:"):
        return None
    rec = current(root)
    if rec is None:
        return None
    if rec.get("session") is None or rec.get("actor") is None:       # the first write: the session it is for, and the AI that works in it
        s = _open_session(root)
        if s is None:
            return None
        if rec.get("actor") not in (None, actor):
            return None
        rows = _rows(root)
        for r in rows:
            if r["id"] == rec["id"]:
                r.update(session=int(s["id"]), actor=actor)
                rec = r
        _write(root, rows)
    return rec if rec.get("actor") == actor else None


def hint(root, actor: str) -> str:
    """What to tell an AI whose write became a proposal although a job is authorised."""
    rec = current(root)
    if rec is None:
        return ""
    if _open_session(root) is None:
        return _("A job is authorised until {until}, inside a working session: open one (session_begin) and the writes are carried out as they "
                 "come.").format(until=rec["until"][11:16])
    return ""


def written(root, rec_id: int, res: dict) -> None:
    """One line of the job: an operation that was carried out under the authorisation. Never in the way of the operation."""
    try:
        rows = _rows(root)
        rec = next((r for r in rows if r.get("id") == rec_id), None)
        if rec is None:
            return
        rec["writes"] = int(rec.get("writes", 0)) + 1
        _write(root, rows)
        f = _log(root, rec)
        lines = assistant._read_json(f, [])
        lines.append({"ts": assistant._now(), "op": res.get("op"), "changes": [str(c) for c in res.get("changes") or []][:200]})
        assistant._write_json(f, lines[-KEEP_LINES:])
    except Exception:          # noqa: BLE001 — the summary never stops an operation
        pass


def summary(root, rec: dict) -> dict:
    """What was written in a job: {operations: {name: times}, lines: [what changed], writes}."""
    ops, lines = {}, []
    for row in assistant._read_json(_log(root, rec), []):
        ops[row.get("op")] = ops.get(row.get("op"), 0) + 1
        lines += row.get("changes") or []
    return {"writes": int(rec.get("writes", 0)), "operations": ops, "lines": lines}


def last(root) -> dict | None:
    """The last job, active or ended."""
    rows = _rows(root)
    if rows and rows[-1].get("state") == "active":
        current(root)
        rows = _rows(root)
    return rows[-1] if rows else None


def sentence(rec: dict) -> str:
    """The state of a job in words."""
    until, n = str(rec.get("until") or "")[11:16], int(rec.get("writes", 0))
    if rec.get("state") == "active":
        where = _("session {n}").format(n=rec["session"]) if rec.get("session") else _("the next working session an AI opens")
        return _("Job authorised by {by} until {until}, for {where}: {n} operation(s) carried out so far").format(by=rec.get("by"), until=until, where=where, n=n)
    why = {"withdrawn": _("withdrawn by {by}").format(by=rec.get("ended_by") or "?"), "expired": _("its time is over"),
           "session": _("its session was closed")}.get(rec.get("state"), str(rec.get("state")))
    return _("Authorised job {n} ended ({why}): {writes} operation(s) carried out").format(n=rec.get("id"), why=why, writes=n)
