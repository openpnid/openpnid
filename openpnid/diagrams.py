"""The entry `diagrams` of the BFD and the PFD: the code (the name of the .drawio file), the type and the title of the drawing.

A new project has none, and without it nothing is drawn. One place writes it for every way of drawing: the commands `openpnid bfd` and
`openpnid pfd` (the buttons Generate and Update all, `update-all`) and the operation `generate`."""

from __future__ import annotations

from .i18n import _

NOTHING_DRAWN = 3          # exit code of `openpnid bfd` / `pfd`: there is nothing to draw — not an error, not done either


def has(data: dict, kind: str) -> bool:
    return any(str(d.get("type", "")).upper() == kind for d in data.get("diagrams", []) or [] if isinstance(d, dict))


def missing(db, data: dict, kind: str) -> str | None:
    """The code of the entry to add to the model, or None: it is there, or there is nothing to draw yet (no unit in the BFD, no
    equipment in the PFD)."""
    if has(data, kind):
        return None
    some = "SELECT 1 FROM unit WHERE in_bfd = 1 LIMIT 1" if kind == "BFD" else "SELECT 1 FROM equipment WHERE status = 'active' LIMIT 1"
    if db.scalar(some) is None:
        return None
    return "{p}-{kind}-001".format(p=(db.config.get("project") or {}).get("code") or "PRJ", kind=kind)


def add(data: dict, kind: str, code: str) -> str:
    """Writes the entry into the model (in memory) and says so."""
    title = _("Block flow diagram") if kind == "BFD" else _("Process flow diagram")
    data.setdefault("diagrams", []).append({"code": code, "type": kind, "title": title})
    return _("{kind} diagram {code} added to the {kind} model (a new project has none yet)").format(kind=kind, code=code)


def ensure(db, kind: str, user: str) -> str | None:
    """For the commands: adds the missing entry to the model file. Returns what was done (the caller loads the model), or None. A model
    changed since its last Load is left alone: loading it is not this command's business."""
    from .webui.models import Models
    mf = Models(db).files[kind.lower()]
    if not mf.path.exists() or db.changed_since_load(kind, mf.path):
        return None
    code = missing(db, mf.data, kind)
    if code is None:
        return None
    said = add(mf.data, kind, code)
    mf.save(user, said)
    return said
