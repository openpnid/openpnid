"""Point 71 of the list — safety parameters. A value that a safety study asks for (a PSV set at 10 bar(g) because the HAZOP says so)
must be found again and stay in evidence:

* the catalog of the attributes says which keys are safety parameters by default ('safety': true: the set pressure of a PSV, the burst
  pressure of a rupture disc, the relief set pressure of a positive displacement pump);
* a person marks a single value as a **safety requirement** with its reference (free text: "HAZOP 2027-03, node 4, rec. 12"), who and
  when. The mark lives ON the value, in the model file, next to its source and status — {"design": 10, "uom": "bar(g)", "safety": {"ref":
  "...", "by": "...", "on": "...", "log": [...]}} — and in the database (attr.safety_*), never in a file of its own;
* changing a value that is a safety parameter asks for a reason, which goes into the log of the mark and into the audit of the
  project; the review shows "safety value changed after <ref>" until a person confirms it; an AI never changes a safety value nor
  removes a mark: its call waits for a person (a request).
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .i18n import _

ACAT_FILE = Path(__file__).resolve().parent / "attr_catalog.json"


def catalog_keys(acat: dict | None = None) -> set[tuple[str, str]]:
    """(class, key) of every attribute the catalog calls a safety parameter, aliases included."""
    acat = acat if acat is not None else json.loads(ACAT_FILE.read_text(encoding="utf-8"))
    out = set()
    for a in acat.get("common", []):
        if a.get("safety"):
            out.add(("*", a["key"]))
    for cls, body in (acat.get("classes") or {}).items():
        for a in (body or {}).get("attrs", []):
            if a.get("safety"):
                out.add((cls, a["key"]))
    for alias, base in (acat.get("alias") or {}).items():
        out |= {(alias, k) for c, k in list(out) if c == base}
    return out


def is_catalog_safety(cls: str, key: str, keys: set | None = None) -> bool:
    keys = keys if keys is not None else catalog_keys()
    return (cls, key) in keys or ("*", key) in keys


def mark_of(spec) -> dict | None:
    """The safety requirement of an attribute of a model file, or None."""
    if isinstance(spec, dict) and isinstance(spec.get("safety"), dict) and spec["safety"].get("ref"):
        return spec["safety"]
    return None


def value_of(spec):
    if isinstance(spec, dict):
        return spec.get("design", spec.get("value"))
    if isinstance(spec, list):
        return spec[0] if spec else None
    return spec


def changed(cls: str, old: dict, new: dict, keys: set | None = None) -> list[str]:
    """The keys of `new` whose value differs from `old` and that are safety parameters (marked, or of the catalog with a value
    already there): changing them asks for a reason."""
    out = []
    for k, spec in (new or {}).items():
        before = (old or {}).get(k)
        if before is None:
            continue
        if str(value_of(before)) != str(value_of(spec)) and (mark_of(before) or is_catalog_safety(cls, k, keys)):
            out.append(k)
    return out


def with_mark(spec, mark: dict | None):
    """The attribute in the dict form with the mark (or without it when mark is None)."""
    if isinstance(spec, dict):
        rec = dict(spec)
    elif isinstance(spec, list):
        sp = list(spec) + [None] * (4 - len(spec))
        rec = {k: v for k, v in (("design", sp[0]), ("uom", sp[1]), ("source", sp[2]), ("status", sp[3])) if v is not None}
    else:
        rec = {"design": spec}
    if mark:
        rec["safety"] = mark
    else:
        rec.pop("safety", None)
        if set(rec) <= {"design", "uom", "source", "status"}:            # back to the plain form
            out = [rec.get("design"), rec.get("uom"), rec.get("source"), rec.get("status")]
            while len(out) > 1 and out[-1] is None:
                out.pop()
            return out if len(out) > 1 else out[0]
    return rec


def log_change(spec, new_spec, who: str, reason: str):
    """The new attribute with the change written in the log of its mark (when it has one)."""
    mark = mark_of(spec)
    if not mark:
        return new_spec
    mark = dict(mark)
    mark["log"] = list(mark.get("log") or []) + [{"from": value_of(spec), "to": value_of(new_spec), "by": who,
                                                 "on": datetime.now().isoformat(timespec="minutes"), "reason": reason}]
    return with_mark(new_spec, mark)


def audit(root, user: str, tag: str, what: str) -> None:
    """One line in 00_management/audit.jsonl (as the saves of the dashboard): a safety value changed or a mark added / removed."""
    try:
        f = Path(root) / "00_management" / "audit.jsonl"
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"at": datetime.now().isoformat(timespec="seconds"), "user": user, "file": "safety", "tag": tag, "what": what},
                                ensure_ascii=False) + "\n")
    except OSError:
        pass


def rows(db) -> list[dict]:
    """The safety parameters of the plant: every marked value, and every value of a safety key of the catalog (not marked yet)."""
    keys = catalog_keys()
    out = []
    for r in db.rows("SELECT * FROM v_safety ORDER BY unit, tag, key"):
        marked = bool(r["safety_ref"])
        if not marked and not is_catalog_safety(r["class"], r["key"], keys):
            continue
        log = []
        if r["safety_log"]:
            try:
                log = json.loads(r["safety_log"])
            except ValueError:
                log = []
        out.append({"tag": r["tag"], "unit": r["unit"], "class": r["class"], "item": r["item"], "key": r["key"], "value": r["value"],
                    "uom": r["uom"] or "", "status": r["status"], "ref": r["safety_ref"] or "", "by": r["safety_by"] or "", "on": r["safety_on"] or "",
                    "why": _("marked") if marked else _("catalog"), "catalog": is_catalog_safety(r["class"], r["key"], keys), "log": log})
    return out
