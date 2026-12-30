"""0.14.0 — what an AI asked and a person has to approve: 00_management/ai_requests.json in the project folder.

A destructive operation asked by an AI is not carried out: it is written here with what it would do. A person approves it
(openpnid approve N on a terminal, or the page Requests of the dashboard) and only then it runs — as the AI, approved by that
person — or rejects it. The file travels with the project, so the request can be approved on another computer."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from ..i18n import _

FILE = Path("00_management") / "ai_requests.json"
KEEP = 100


def _read(root: Path) -> list[dict]:
    f = Path(root) / FILE
    if not f.exists():
        return []
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return data.get("requests", []) if isinstance(data, dict) else []


def _kept(reqs: list[dict]) -> list[dict]:
    """0.16.62 (#47): the requests kept in the file — every waiting or failed one, whatever their number; of the closed ones (done,
    rejected) the last KEEP. Before, the last KEEP of all were kept, and the oldest waiting ones went in silence."""
    closed = [i for i, r in enumerate(reqs) if r.get("status") not in ("pending", "failed")]
    drop = set(closed[:-KEEP]) if len(closed) > KEEP else set()
    return [r for i, r in enumerate(reqs) if i not in drop]


def _write(root: Path, reqs: list[dict]) -> None:
    f = Path(root) / FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps({"requests": _kept(reqs)}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(f)                                   # 0.16.62 (#49): never a half-written file for a reader at the same moment


def all_requests(root: Path) -> list[dict]:
    return _read(root)


def pending(root: Path) -> list[dict]:
    return [r for r in _read(root) if r.get("status") == "pending"]


def _same(params: dict) -> dict:
    """0.15.86: the parameters as they are compared — texts without spaces around, empty ones left out."""
    return {k: (v.strip() if isinstance(v, str) else v) for k, v in (params or {}).items() if v not in (None, "") and not (isinstance(v, str) and not v.strip())}


def add(root: Path, op: str, params: dict, actor: str, summary: list[str], kind: str = "request", stamp: str = "") -> dict:
    """A new waiting request; the same thing asked again while it waits is that request (returned with already = True, not written).
    0.15.92 (point 70): kind 'proposal' = a write of an AI while "the AI proposes, I accept" is on; stamp = the fingerprint of the model
    files when it was made (ops/assistant.files_stamp: the Accept previews it again when they changed)."""
    reqs = _read(root)
    for r in reqs:                                   # the same thing asked twice is one request
        if r.get("status") == "pending" and r.get("op") == op and _same(r.get("params")) == _same(params):
            return {**r, "already": True}
    req = {"id": max([int(r.get("id", 0)) for r in reqs] + [0]) + 1, "op": op, "params": params, "actor": actor,
           "asked": datetime.now().isoformat(timespec="seconds"), "summary": summary, "status": "pending"}
    if kind != "request":
        req["kind"] = kind
    if stamp:
        req["stamp"] = stamp
    reqs.append(req)
    _write(root, reqs)
    return req


def _close(root: Path, rid: int, status: str, user: str, note: str = "", allowed: tuple = ("pending",)) -> dict:
    reqs = _read(root)
    for r in reqs:
        if int(r.get("id", 0)) == int(rid):
            if r.get("status") not in allowed:
                raise ValueError(_("request {n} is not waiting any more (it is {status})").format(n=rid, status=r.get("status")))
            r.update(status=status, closed=datetime.now().isoformat(timespec="seconds"), closed_by=user)
            if note:
                r["note"] = note
            _write(root, reqs)
            return r
    raise ValueError(_("there is no request {n}").format(n=rid))


def refresh(root: Path, rid: int, summary: list[str], stamp: str) -> dict:
    """0.15.92: a proposal previewed again on files that changed — its new changes, to be accepted again."""
    reqs = _read(root)
    for r in reqs:
        if int(r.get("id", 0)) == int(rid):
            r.update(summary=summary, stamp=stamp, refreshed=datetime.now().isoformat(timespec="seconds"))
            _write(root, reqs)
            return r
    raise ValueError(_("there is no request {n}").format(n=rid))


def failed(root: Path) -> list[dict]:
    """0.15.99: the proposals and requests that could not be carried out when they were accepted, and that nobody dismissed yet."""
    return [r for r in _read(root) if r.get("status") == "failed"]


def fail(root: Path, rid: int, user: str, error: dict) -> dict:
    """0.15.99: accepted or approved, its check (or its run) answered with an error — the project changed after it was asked. It leaves
    the waiting ones (no banner, not counted in the strip) and stays visible, greyed, with the error, until someone dismisses it."""
    reqs = _read(root)
    for r in reqs:
        if int(r.get("id", 0)) == int(rid):
            if r.get("status") != "pending":
                raise ValueError(_("request {n} is not waiting any more (it is {status})").format(n=rid, status=r.get("status")))
            r.update(status="failed", failed_at=datetime.now().isoformat(timespec="seconds"), failed_by=user,
                     error={"code": str((error or {}).get("code") or "refused"), "message": str((error or {}).get("message") or "")})
            _write(root, reqs)
            return r
    raise ValueError(_("there is no request {n}").format(n=rid))


def reject(root: Path, rid: int, user: str) -> dict:
    """Rejects a waiting request; 0.15.99: also dismisses one that could not be carried out (it is closed as rejected, its error kept)."""
    reqs = {int(r.get("id", 0)): r for r in _read(Path(root))}
    note = _("dismissed: it could not be carried out") if (reqs.get(int(rid)) or {}).get("status") == "failed" else ""
    return _close(Path(root), rid, "rejected", user, note, allowed=("pending", "failed"))


def approve(root: Path, rid: int, user: str) -> dict:
    """Carries out a waiting request with the approval of `user` — 0.15.99: the same way as the Accept of the strip (ops/assistant.accept):
    checked first; when the check or the run answers with an error, the request is closed as 'failed' (the reason is in the result and in
    the request); when the project changed and it would now do something else, nothing is carried out and its new changes are shown
    ({refreshed: true}); else it runs as the AI, approved by that person, and is closed as 'done'."""
    from . import assistant
    return assistant.accept(Path(root), rid, user or "user")


# 0.15.99: a line of the changes that only says a waiting proposal names what is removed — not a change: two previews that differ only
# in these lines do the same thing.
def refers_text(kind: str, n, what: str) -> str:
    if kind == "proposal":
        return _("waiting proposal {n} names {what} and may no longer apply").format(n=n, what=what)
    return _("waiting request {n} names {what} and may no longer apply").format(n=n, what=what)


def _refers_patterns() -> list:
    import re
    out = []
    for kind in ("proposal", "request"):
        t = re.escape(refers_text(kind, "QQNQQ", "QQWQQ"))
        out.append(re.compile("^" + t.replace("QQNQQ", ".+").replace("QQWQQ", ".+") + "$"))
    return out


def comparable(changes) -> list[str]:
    """The changes of a preview without the lines of refers_text: what is compared to decide whether it does something else now."""
    pats = _refers_patterns()
    return [str(c) for c in (changes or []) if not any(p.match(str(c)) for p in pats)]


def naming(root: Path, names: set, skip: tuple | None = None) -> list[str]:
    """0.15.99: the waiting proposals and requests whose parameters name one of `names` (a tag, 'L0051', '0051', 'line:51', or
    'parameter=value' such as 'equipment=12') — as lines of refers_text. skip = (op, params) of the operation asking (it is not counted)."""
    low = {str(n).strip().lower() for n in names if str(n).strip()}
    out = []
    for r in pending(Path(root)):
        if skip and r.get("op") == skip[0] and _same(r.get("params")) == _same(skip[1]):
            continue
        hit = None
        for k, v in (r.get("params") or {}).items():
            vals = v if isinstance(v, list) else [v]
            for x in vals:
                if isinstance(x, (str, int)) and not isinstance(x, bool):
                    t = str(x).strip().lower()
                    for cand in (t, t.split(":", 1)[0], f"{k}={t}".lower()):
                        if cand in low:
                            hit = str(x).strip() if "=" not in cand else f"{k} {x}"
                            break
                if hit:
                    break
            if hit:
                break
        if hit:
            out.append(refers_text(r.get("kind") or "request", r.get("id"), hit))
    return out
