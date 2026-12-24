"""0.16.2 — version V4 of the plan of the missing AI operations: the structure of the plant model.

    item_move        an object to another equipment with what drives it and what is mounted on it (ops.duplicate.move_item):
                     in the same unit the tags stay; in another unit (decision D8 of 24/12) the Load gives new tags of that unit
                     and retires the old ones — asked by an AI, that waits for a person (a tag is never given again)
    equipment_split  a new equipment in the same unit, and the objects named moved into it, in one operation
    drives_set       which machine a motor or a variable speed drive drives (an object of the same equipment), or none

The hierarchy cell → unit → equipment → item is never changed: these move items between equipment, they add no level.
"""

from __future__ import annotations

import copy

from ..i18n import _
from .core import OpError, op


def _new_tags(ws, eq_id, names: list) -> dict:
    """{name: tag} of the objects of an equipment after the Load."""
    out = {}
    for n in names:
        r = ws.db.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.equipment_id = ? AND se.name = ? "
                       "AND se.status = 'active'", (int(eq_id), n))
        if r:
            out[n] = r[0]["tag15p"]
    return out


def _ask_person(ws, name: str, p: dict, changes: list) -> dict:
    from . import requests as rq
    req = rq.add(ws.root, name, p, ws.actor.name, changes)
    return {"changes": [], "data": {"needs_approval": True, "request": req["id"], "would": changes},
            "warnings": [_("Nothing was changed. Moving to another unit gives new tags and retires the old ones for good: request {n} waits for a "
                           "person (the page Requests, or: openpnid approve {n}). Tell the user what it does and why.").format(n=req["id"])]}


@op("item_move", "write", "0.16.2: moves a tagged item of a plain equipment to another plain equipment, with the motor and drive that drive it and "
                          "what is mounted on it. In the same unit the tags stay. In another unit the objects are new objects of that unit: the "
                          "Load gives them new tags and retires the old ones (asked by an AI, a person approves first); what still names an old tag "
                          "is listed.", group="build",
    params={"tag": {"type": "string"}, "equipment": {"type": "integer", "description": "the id of the equipment it goes to"}},
    required=("tag", "equipment"))
def item_move(ws, p, preview):
    from .duplicate import move_item
    pfd = copy.deepcopy(ws.data("pfd"))
    out = move_item(pfd, p["tag"], p["equipment"])
    changes = [_("{tags} → equipment #{to}").format(tags=", ".join(map(str, out["moved"])), to=out["to"])]
    if out["new_tags"]:
        changes.append(_("another unit: new tags at the Load, the old ones retired ({tags})").format(tags=", ".join(map(str, out["moved"]))))
    changes += [_("{name} ({field}) names {tag}: write the new tag there after the move").format(**x) for x in out["named_by_tag"]]
    if preview:
        return {"changes": changes, "data": out}
    if out["new_tags"] and ws.actor.restricted:
        return _ask_person(ws, "item_move", p, changes)
    ws.data("pfd").clear()
    ws.data("pfd").update(pfd)
    ws.save("pfd", changes[0])
    ws.load("pfd")
    names = [s.get("name") for e in pfd.get("equipment", []) if str(e.get("id")) == str(out["to"]) for s in e.get("sub", []) or []]
    tags = _new_tags(ws, out["to"], names) if out["new_tags"] else {}
    return {"changes": changes, "data": dict(out, tags=tags)}


@op("equipment_split", "write", "0.16.2: a new equipment in the unit of an equipment, and the objects named moved into it (each with its motor, drive "
                                "and mounted objects) — one operation, one Load; the tags stay (same unit).", group="build",
    params={"equipment": {"type": "integer", "description": "the equipment the objects leave"}, "name": {"type": "string", "description": "the name of the new equipment"},
            "tags": {"type": "array", "items": {"type": "string"}}, "description": {"type": "string"}},
    required=("equipment", "name", "tags"))
def equipment_split(ws, p, preview):
    from .duplicate import move_item
    pfd = copy.deepcopy(ws.data("pfd"))
    src = next((e for e in pfd.get("equipment", []) or [] if str(e.get("id")) == str(p["equipment"])), None)
    if src is None:
        raise OpError("unknown_equipment", _("there is no equipment with id {id} (operation equipment lists them)").format(id=p["equipment"]))
    name = str(p["name"]).strip()
    if any(e.get("name") == name and str(e.get("unit")) == str(src.get("unit")) for e in pfd.get("equipment", []) or []):
        raise OpError("duplicate", _("an equipment named '{name}' already exists in unit {unit}").format(name=name, unit=src.get("unit")))
    if not p["tags"]:
        raise OpError("missing_parameter", _("tags: the objects that go into the new equipment"))
    new = {"unit": src.get("unit"), "name": name, "id": "__new__"}
    if p.get("description"):
        new["description"] = p["description"]
    pfd["equipment"].append(new)
    moved = []
    for tag in p["tags"]:
        if any(tag == m for m in moved):
            continue
        moved += move_item(pfd, tag, "__new__")["moved"]
    changes = [_("new equipment '{name}' in unit {unit}").format(name=name, unit=src.get("unit")),
               _("{tags} → '{name}'").format(tags=", ".join(map(str, moved)), name=name)]
    if preview:
        return {"changes": changes}
    new.pop("id")                                    # the Load gives the id
    ws.data("pfd").clear()
    ws.data("pfd").update(pfd)
    ws.save("pfd", changes[0])
    ws.load("pfd")
    eid = next((e.get("id") for e in ws.data("pfd").get("equipment", []) if e.get("name") == name and str(e.get("unit")) == str(src.get("unit"))), None)
    return {"changes": changes, "data": {"id": eid, "moved": moved}}


@op("drives_set", "write", "0.16.2: which machine a motor (MO) or a variable speed drive (VSD) drives — a tagged item of the same equipment (its tag, "
                           "name or role) — or none (empty), and loads the PFD model.", group="build",
    params={"tag": {"type": "string", "description": "the motor or the drive"}, "drives": {"type": "string", "description": "the machine (or the motor, for a VSD); empty: none"}},
    required=("tag",))
def drives_set(ws, p, preview):
    tag = str(p["tag"]).strip()
    rec, parent, in_typ = ws.item_record(tag)
    if rec.get("class") not in ("MO", "VSD"):
        raise OpError("refused", _("{tag} is a {cls}: only a motor (MO) or a variable speed drive (VSD) drives something").format(tag=tag, cls=rec.get("class")))
    target = str(p.get("drives") or "").strip()
    if target:
        names = {str(s.get(k)) for s in parent.get("sub", []) or [] if s is not rec for k in ("tag", "name", "role") if s.get(k)}
        if target not in names:
            raise OpError("refused", _("{target} is not an object of the same equipment as {tag} (drives is resolved there)").format(target=target, tag=tag))
    change = _("{tag} drives {target}").format(tag=tag, target=target or "—")
    if preview:
        return {"changes": [change]}
    if target:
        rec["drives"] = target
    else:
        rec.pop("drives", None)
    ws.save("pfd", change)
    ws.load("pfd")
    return {"changes": [change]}
