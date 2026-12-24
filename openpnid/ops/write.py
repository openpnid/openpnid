"""0.14.0 — operations that change the project: equipment and tagged items, attributes, connections, mounts, deleting and
restoring. Each one does what the matching page of the dashboard does, with the same functions, and loads the models it saved."""

from __future__ import annotations

import copy
import time

from ..db import ATTR_STATUS, variant_text, with_attr_defaults
from ..i18n import _
from . import connections as cn
from .core import OpError, op
from .guided import TYP_REF_RE, ConnectGuide
from .read import _attr_specs, option_choices, option_match
from .removal import Removal, Trash

ATTR_SOURCES = ("design", "vendor", "calc", "assumption", "blueprint")      # the sources the database accepts for an attribute


# ---------------------------------------------------------------------------------------------------------- equipment
def _unit(ws, text: str) -> str:
    """The unit as the PFD model writes it (cell + unit), from 'cell + unit' or from a unit code that only one cell has."""
    text = str(text or "").strip()
    rows = ws.db.rows("SELECT c.code || u.code AS full, u.code FROM unit u JOIN cell c ON c.id = u.cell_id")
    full = [r["full"] for r in rows if r["full"] == text] or [r["full"] for r in rows if r["code"] == text]
    if len(full) != 1:
        known = ", ".join(sorted(r["full"] for r in rows))
        raise OpError("unknown_unit", _("'{unit}' is not a unit of this project — units: {known} (they are made in the BFD model)").format(unit=text, known=known))
    return full[0]


@op("equipment_add", "write", "A new equipment (a block of the PFD: a tank with what belongs to it, a pump group…) in a unit. Its id comes back; "
                              "its tagged items are added with item_add.", group="build",
    params={"unit": {"type": "string", "description": "cell + unit, e.g. 30010 (operation units)"}, "name": {"type": "string"},
            "description": {"type": "string"}}, required=("unit", "name"))
def equipment_add(ws, p, preview):
    unit, name = _unit(ws, p["unit"]), p["name"].strip()
    pfd = ws.data("pfd")
    for e in pfd.get("equipment", []):
        if e.get("name") == name and str(e.get("unit")) in (unit, unit[-3:]):
            raise OpError("duplicate", _("an equipment named '{name}' already exists in unit {unit}").format(name=name, unit=unit))
    rec = {"unit": unit, "name": name}
    if p.get("description"):
        rec["description"] = p["description"]
    changes = [_("new equipment '{name}' in unit {unit}").format(name=name, unit=unit)]
    if preview:
        return {"changes": changes}
    pfd.setdefault("equipment", []).append(rec)
    ws.save("pfd", _("new equipment {name}").format(name=name))
    ws.load("pfd")
    new = next((e for e in ws.data("pfd").get("equipment", []) if e.get("name") == name and str(e.get("unit")) == unit), {})
    return {"changes": changes, "data": {"id": new.get("id"), "unit": unit, "name": name}}


# ---------------------------------------------------------------------------------------------------------- attributes
def _status_of(spec) -> str:
    if isinstance(spec, dict):
        return spec.get("status") or "wip"
    if isinstance(spec, list) and len(spec) > 3 and spec[3]:
        return spec[3]
    return "wip"


def _source_of(spec):
    if isinstance(spec, dict):
        return spec.get("source")
    if isinstance(spec, list) and len(spec) > 2:
        return spec[2]
    return None


def _uom_of(spec):
    if isinstance(spec, dict):
        return spec.get("uom")
    if isinstance(spec, list) and len(spec) > 1:
        return spec[1]
    return None


def merge_attrs(ws, class_code: str, old: dict | None, new: dict, source: str | None, status: str | None, specs: dict | None = None) -> tuple[dict, list[str]]:
    """The attributes of an item with `new` written in: {key: value | [value, uom] | {value|design, min, max, target, uom}}.
    Keys and options are those of the catalog; an AI writes 'proposed' and never over a confirmed value."""
    actor = ws.actor
    if status and status not in ATTR_STATUS:
        raise OpError("bad_status", _("status '{status}' is not one of {allowed}").format(status=status, allowed=", ".join(ATTR_STATUS)))
    if actor.restricted and status == "confirmed":
        raise OpError("ai_cannot_confirm", _("an AI never confirms a value: it proposes, a person confirms in the dashboard"))
    if source and source not in ATTR_SOURCES:
        raise OpError("bad_source", _("source '{source}' is not one of {allowed}").format(source=source, allowed=", ".join(ATTR_SOURCES)))
    specs = specs if specs is not None else {r["key"]: r for r in _attr_specs(ws.db, class_code)}      # 0.16.1: a nozzle gives its own
    out, changes = dict(old or {}), []
    unknown = sorted(k for k in new if k not in specs)
    if unknown:
        raise OpError("unknown_attribute", _("{cls} has no attribute(s) {names} in the catalog — operation class_info lists its attributes")
                      .format(cls=class_code, names=", ".join(unknown)))
    locked = sorted(k for k in new if actor.restricted and _status_of(out.get(k)) == "confirmed")
    if locked:
        raise OpError("confirmed_value", _("{names}: confirmed by a person — an AI does not change a confirmed value. Tell the user what you would change and why.")
                      .format(names=", ".join(locked)))
    for key, val in new.items():
        spec, prev = specs[key], out.get(key)
        st = "proposed" if actor.restricted else (status or ("proposed" if actor.is_ai else "wip"))
        src = source or ("assumption" if actor.is_ai else _source_of(prev))      # what an AI proposes without a document is an assumption
        ranged = isinstance(val, dict)
        if isinstance(val, list):
            value, uom = (list(val) + [None])[:2]
        elif ranged:
            value, uom = val.get("design", val.get("value")), val.get("uom")
        else:
            value, uom = val, None
        if value in (None, "") and not (ranged and any(val.get(k) is not None for k in ("min", "max", "target"))):
            raise OpError("empty_value", _("attribute {key}: no value").format(key=key))
        opts = spec.get("options")
        if opts and value is not None:
            hit = option_match(value, opts)            # 0.15.98: 'FC' or 'fail close' stand for 'FC (fail close)', which is stored
            if hit is None:
                ch = option_choices(opts)
                shown = " | ".join(f"{c['code']} ({c['label']})" for c in ch) if ch else " | ".join(str(o) for o in opts)
                hint = _(" — the short code alone is accepted too") if ch else ""
                raise OpError("bad_option", _("attribute {key}: '{value}' is not one of: {options}").format(key=key, value=value, options=shown) + hint)
            value = hit
        uom = uom or _uom_of(prev) or spec.get("uom") or None
        if ranged or isinstance(prev, dict):
            rec = dict(prev) if isinstance(prev, dict) else {}
            if value is not None:
                rec["design"] = value
                rec.pop("value", None)
            if ranged:
                for k in ("min", "max", "target"):
                    if val.get(k) is not None:
                        rec[k] = val[k]
            if uom:
                rec["uom"] = uom
            if src:
                rec["source"] = src
            rec["status"] = st
            out[key] = rec
        else:
            out[key] = [value, uom, src, st]
        shown = value if value is not None else "…"
        changes.append(_("{key} = {value} {uom} ({status})").format(key=key, value=shown, uom=uom or "", status=st).replace("  ", " "))
    return out, changes


@op("attrs_set", "write", "Writes attribute values on a tagged item (design pressure, material, type…). Keys and options are those of the catalog "
                          "(class_info); an option written 'CODE (label)' may be given by its code alone (fail_position FC) — the whole option is stored. An AI's values are 'proposed' until a person confirms them; a confirmed value is never changed by an AI.", group="build",
    params={"tag": {"type": "string"},
            "attrs": {"type": "object", "description": "{key: value} or {key: [value, uom]} or {key: {design, min, max, target, uom}}"},
            "source": {"type": "string", "description": "where the value comes from: design | vendor | calc | assumption | blueprint (default for an AI: assumption)"},
            "status": {"type": "string", "description": "proposed | wip | confirmed — a person only; an AI always writes proposed"},
            "safety_reason": {"type": "string", "description": "a person changing a safety parameter (a marked value, a set pressure): why — it goes "
                                                               "into the log of the mark and the audit; an AI never changes one"}},
    required=("tag", "attrs"))
def attrs_set(ws, p, preview):
    from .. import safety as sf
    tag = p["tag"].strip()
    rec, parent, in_typ = ws.item_record(tag)
    old = rec.get("attrs") if isinstance(rec.get("attrs"), dict) else {}
    attrs, changes = merge_attrs(ws, str(rec.get("class")), old, p["attrs"], p.get("source"), p.get("status"))
    changes = [f"{tag}: {c}" for c in changes]
    touched = sf.changed(str(rec.get("class")), old, {k: attrs[k] for k in p["attrs"] if k in attrs})      # point 71: safety parameters
    if touched:
        reason = str(p.get("safety_reason") or "").strip()
        if ws.actor.restricted and not preview:
            from . import requests as rq
            req = rq.add(ws.root, "attrs_set", p, ws.actor.name, changes)
            return {"changes": [], "data": {"needs_approval": True, "request": req["id"], "would": changes},
                    "warnings": [_("Nothing was changed. {keys} of {tag}: a safety parameter — an AI does not change it. Request {n} waits for a "
                                   "person (the page Requests of the dashboard, or: openpnid approve {n}), who gives the reason. Tell the user what "
                                   "you would change and why.").format(keys=", ".join(touched), tag=tag, n=req["id"])]}
        if not reason and not ws.actor.restricted:
            raise OpError("safety_reason_needed", _("{keys} of {tag} is a safety parameter: changing it needs the reason (safety_reason) — it goes into "
                                                    "the log of the value and the audit").format(keys=", ".join(touched), tag=tag))
        who = ws.actor.approved_by or ws.actor.name
        for k in touched:
            attrs[k] = sf.log_change(old.get(k), attrs[k], who, reason or _("approved request"))
            changes.append(_("{tag}: {key} is a safety parameter — reason: {reason}").format(tag=tag, key=k, reason=reason or _("approved request")))
    warnings = []
    if in_typ:
        warnings.append(_("{tag} is an object of the typical {code}: the values are written in the typical and are the same in every instance")
                        .format(tag=tag, code=parent.get("code")))
    if preview:
        return {"changes": changes, "warnings": warnings}
    rec["attrs"] = attrs
    ws.save("pfd", _("attributes of {tag}").format(tag=tag))
    ws.load("pfd")
    for k in touched:
        sf.audit(ws.root, ws.actor.label, tag, _("safety value {key} changed: {reason}").format(key=k, reason=p.get("safety_reason") or _("approved request")))
    return {"changes": changes, "warnings": warnings, "data": {"tag": tag, "written": sorted(p["attrs"])}}


@op("safety_mark", "write", "A person marks a value as a safety requirement with its reference (\"HAZOP 2027-03, node 4, rec. 12\"), or removes the "
                            "mark with a reason. The mark lives on the value; the value stays in evidence and in the list of the safety parameters, and "
                            "changing it asks for a reason. An AI never marks nor removes: its call waits for a person (a request).", group="build",
    params={"tag": {"type": "string"}, "key": {"type": "string", "description": "the attribute (it must have a value)"},
            "ref": {"type": "string", "description": "the reference of the requirement: study, node, recommendation"},
            "remove": {"type": "boolean", "description": "remove the mark (needs reason)"},
            "reason": {"type": "string", "description": "why the mark is removed"}},
    required=("tag", "key"))
def safety_mark(ws, p, preview):
    from datetime import datetime
    from .. import safety as sf
    tag, key = p["tag"].strip(), p["key"].strip()
    rec, parent, in_typ = ws.item_record(tag)
    attrs = rec.get("attrs") if isinstance(rec.get("attrs"), dict) else {}
    if attrs.get(key) in (None, "") or sf.value_of(attrs.get(key)) in (None, ""):
        raise OpError("empty_value", _("{tag} has no value for {key}: write the value first, then mark it").format(tag=tag, key=key))
    old = sf.mark_of(attrs[key])
    who = ws.actor.approved_by or ws.actor.name
    if p.get("remove"):
        if not old:
            raise OpError("not_marked", _("{key} of {tag} has no safety mark").format(key=key, tag=tag))
        reason = str(p.get("reason") or "").strip()
        if not reason:
            raise OpError("safety_reason_needed", _("removing a safety mark needs the reason (reason): it goes into the audit"))
        change = _("{tag}: {key} — safety mark ({ref}) removed: {reason}").format(tag=tag, key=key, ref=old.get("ref"), reason=reason)
        new = sf.with_mark(attrs[key], None)
    else:
        ref = str(p.get("ref") or "").strip()
        if not ref:
            raise OpError("missing_parameter", _("ref: the reference of the safety requirement (study, node, recommendation)"))
        mark = dict(old or {}, ref=ref, by=who, on=datetime.now().isoformat(timespec="minutes"))
        change = _("{tag}: {key} = {value} marked as a safety requirement — {ref}").format(tag=tag, key=key, value=sf.value_of(attrs[key]), ref=ref)
        new = sf.with_mark(attrs[key], mark)
    if preview:
        return {"changes": [change]}
    if ws.actor.restricted:
        from . import requests as rq
        req = rq.add(ws.root, "safety_mark", p, ws.actor.name, [change])
        return {"changes": [], "data": {"needs_approval": True, "request": req["id"], "would": [change]},
                "warnings": [_("Nothing was changed. A safety mark is put or removed by a person: request {n} waits (the page Requests of the "
                               "dashboard, or: openpnid approve {n}). Tell the user what you propose and why.").format(n=req["id"])]}
    attrs[key] = new
    rec["attrs"] = attrs
    ws.save("pfd", _("safety mark on {tag}").format(tag=tag))
    ws.load("pfd")
    sf.audit(ws.root, ws.actor.label, tag, change)
    return {"changes": [change], "data": {"tag": tag, "key": key}}


# -------------------------------------------------------------------------------------------------------- tagged items
@op("item_add", "write", "A new tagged item in an equipment: the database gives it its tag (never chosen, never changed). It gets the required "
                         "components of its class (nozzles, shaft, signals) and the default values of its class (a new XV: fail_position FC, FL with "
                         "actuator_type electric or symbol motor — give FO in attrs when it must open). Motors and drives are items too (class MO, VSD), joined with 'drives'.", group="build",
    params={"equipment": {"type": "integer", "description": "id of the equipment (operation equipment)"},
            "class": {"type": "string", "description": "class code of the catalog, e.g. PU (operation classes)"},
            "name": {"type": "string", "description": "a name that says what it is, unique in the equipment"},
            "service": {"type": "string"},
            "attrs": {"type": "object", "description": "as in attrs_set"},
            "components": {"type": "string", "description": "required (default) | defaults (required + usual ones) | none"},
            "drives": {"type": "string", "description": "for a motor or a drive: the tag of what it drives"},
            "loop": {"type": "string", "description": "0.15.49: an instrument of an existing loop: the tag of the loop (30010TIC003); its number is proposed "
                                                      "as the number of the new tag when it is free (an instrument takes the number of its loop)"},
            "part": {"type": "string", "description": "0.15.67: a part of a parts catalog (CATALOG:CODE, operation parts_search): the item is born with its "
                                                      "class, attributes, components and behaviour; class may then be left out"}},
    required=("equipment", "name"))
def item_add(ws, p, preview):
    db, pfd = ws.db, ws.data("pfd")
    copy = None
    if p.get("part"):                                       # 0.15.67 (point 60): from the catalog
        from .parts_project import part_copy
        copy = part_copy(ws, p["part"])
        if p.get("class") and p["class"].strip().upper() != copy.get("class"):
            raise OpError("class_differs", _("the part {ref} is a {cls}, not a {other}").format(ref=p["part"], cls=copy.get("class"), other=p["class"]))
        p = {**p, "class": copy.get("class", "")}
    if not p.get("class"):
        raise OpError("missing_parameter", _("{op}: parameter(s) missing: {names}").format(op="item_add", names="class"))
    cls, name = p["class"].strip().upper(), p["name"].strip()
    if not db.class_known(cls):
        raise OpError("unknown_class", _("'{code}' is not a class of the catalog (operation classes lists them)").format(code=cls))
    eq = next((e for e in pfd.get("equipment", []) if str(e.get("id")) == str(p["equipment"])), None)
    if eq is None:
        raise OpError("unknown_equipment", _("there is no equipment with id {id} (operation equipment lists them)").format(id=p["equipment"]))
    if eq.get("typical"):
        raise OpError("typical_instance", _("equipment {id} is an instance of the typical {code}: its items belong to the typical, change it in the dashboard")
                      .format(id=p["equipment"], code=eq.get("typical")))
    if any(s.get("class") == cls and s.get("name") == name for s in eq.get("sub", []) or []):
        raise OpError("duplicate", _("{equipment} already has a {cls} named '{name}'").format(equipment=eq.get("name"), cls=cls, name=name))
    rec = {"class": cls, "name": name}
    if p.get("service"):
        rec["service"] = p["service"]
    changes = [_("new {cls} '{name}' in equipment {equipment}").format(cls=cls, name=name, equipment=eq.get("name"))]
    if copy is not None:
        from .parts_project import link_record
        changes += link_record(ws, rec, copy, new=True)
    if p.get("attrs"):
        rec["attrs"], ch = merge_attrs(ws, cls, {}, p["attrs"], None, None)
        changes += ch
    for key in with_attr_defaults(rec):                    # 0.15.58 (point 55): a new XV is born FC (fail close)
        changes.append(_("{key} = {value} (default of the class)").format(key=key, value=rec["attrs"][key]))
    mode = (p.get("components") or "required").strip().lower()
    if mode not in ("required", "defaults", "none"):
        raise OpError("bad_option", _("components: required, defaults or none"))
    if mode != "none" and not rec.get("components"):
        comps = db.standard_components(cls, [], ("R", "D") if mode == "defaults" else ("R",), variant=variant_text(rec.get("attrs") or {}))
        comps += attr_components(db, cls, rec.get("attrs") or {}, comps)
        if comps:
            rec["components"] = comps
            changes.append(_("components: {list}").format(list=", ".join(_part(c) for c in comps)))
    warn = []
    if p.get("loop"):                                       # 0.15.49 (point 39): the number of the loop, proposed — never a renumbering
        lt = ws.tag_row(p["loop"].strip())
        if lt is None or lt["class_code"] != "LOOP":
            raise OpError("unknown_loop", _("'{tag}' is not the tag of a loop").format(tag=p["loop"]))
        num = int(p["loop"].strip()[-3:])
        unit_id = db.scalar("SELECT unit_id FROM equipment WHERE id = ?", (p["equipment"],))
        other = db.rows("SELECT t.tag15p, se.status FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.unit_id = ? AND se.class_code = ? "
                        "AND se.seq = ?", (unit_id, cls, num))
        if other:
            warn.append(_("the number {n:03d} of the loop {loop} is taken by {tag}{retired}: the next free number of the counter is given — "
                          "no suffix A/B; decide whether that is right").format(n=num, loop=p["loop"].strip(), tag=other[0]["tag15p"],
                                                                                retired=_(" (retired)") if other[0]["status"] != "active" else ""))
        else:
            rec["seq"] = num
            changes.append(_("tag number {n:03d}: the number of the loop {loop}").format(n=num, loop=p["loop"].strip()))
    if p.get("drives"):
        if ws.tag_row(p["drives"].strip()) is None:
            raise OpError("unknown_tag", _("'{tag}' is not the tag of a loaded item").format(tag=p["drives"]))
        rec["drives"] = p["drives"].strip()
        changes.append(_("drives {tag}").format(tag=rec["drives"]))
    if preview:
        return {"changes": changes, "warnings": warn}
    eq.setdefault("sub", []).append(rec)
    ws.save("pfd", _("new {cls} {name}").format(cls=cls, name=name))
    ws.load("pfd")
    eq2 = next((e for e in ws.data("pfd").get("equipment", []) if str(e.get("id")) == str(p["equipment"])), {})
    new = next((s for s in eq2.get("sub", []) or [] if s.get("class") == cls and s.get("name") == name), {})
    tag = new.get("tag") or ws.db.scalar("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.equipment_id = ? "
                                         "AND se.class_code = ? AND se.name = ? AND se.status = 'active'", (p["equipment"], cls, name))
    if not tag:
        raise OpError("no_tag", _("the item was written but the Load gave it no tag"))
    return {"changes": changes + [_("tag {tag}").format(tag=tag)], "data": {"tag": tag, "components": [c["name"] for c in new.get("components", [])]}, "warnings": warn}


from ..db import ATTR_ROLES, attr_on as _attr_on    # noqa: E402  (0.15.98: one rule for item_add and the Check)


def attr_components(db, cls: str, attrs: dict, existing: list[dict]) -> list[dict]:
    """0.15.86 (point 69): the nozzles an attribute asks for — a tank with a jacket (jacket other than 'none') gets the inlet and the
    outlet of the jacket fluid — when the catalog gives the class those roles and the item has none yet. Names continue after `existing`."""
    from ..db import class_roles
    allowed = class_roles(db.ccat, cls) or set()
    have = {c.get("role") for c in existing}
    names = {c.get("name") for c in existing}
    pre = (db.ccat or {}).get("name_prefix", {})
    out = []
    for key, roles in ATTR_ROLES.items():
        if not _attr_on((attrs or {}).get(key)):
            continue
        for role in roles:
            if role not in allowed or role in have:
                continue
            spec = (db.ccat or {}).get("roles", {}).get(role, {})
            kind = spec.get("kind", "nozzle")
            n = 1
            while f"{pre.get(kind, 'C')}{n}" in names:
                n += 1
            comp = {"name": f"{pre.get(kind, 'C')}{n}", "kind": kind, "role": role}
            if spec.get("direction"):
                comp["direction"] = spec["direction"]
            comp["description"] = spec.get("name", role)
            names.add(comp["name"]); have.add(role); out.append(comp)
    return out


def _part(c: dict) -> str:
    return "{name} {role}".format(name=c.get("name"), role=c.get("role") or "")      # i18n: skip (a name and a role)


# ---------------------------------------------------------------------------------------------------------- connections
def _line_number(ws, index):
    try:
        ln = ws.data("piping").get("lines", [])[index]
    except (IndexError, TypeError):
        return None
    n = ln.get("number")
    return f"{int(n):04d}" if str(n or "").isdigit() else None


@op("connect", "write", "Joins two ends, as the page Connections does: nozzle to nozzle (a line is born), battery limit to nozzle, through an in-line "
                        "object (tank:N2 -> valve, then valve -> pump:N1), a signal or power component to a PLC / MCC channel. An outlet that already "
                        "feeds a line gets a tee by itself. An instrument given a nozzle or a line as its target is mounted there (no line).", group="build",
    params={"from": {"type": "string", "description": "TAG:nozzle | BL-code | TAG of an in-line object | TYPICAL.role:nozzle | <equipment id>:PORT"},
            "to": {"type": "string", "description": "the same forms; for a mount: HOST:nozzle, L0012 (a new tap on that line) or L0012:T1"},
            "service": {"type": "string", "description": "service code of the line (default: from the nozzle or the battery limit)"}},
    required=("from", "to"))
def connect(ws, p, preview):
    db = ws.db
    frm, to = p["from"].strip(), p["to"].strip()
    from .read import service_problem
    bad = service_problem(db, p.get("service")) if not any(x.partition(":")[0].upper().startswith(("PLC", "MCC")) for x in (frm, to)) else None
    if bad:                                                    # 0.15.86 (point 69): before the Load refuses it, with the codes
        raise OpError("unknown_service", bad)
    typ = any(TYP_REF_RE.match(x) for x in (frm, to)) and not any(cn.TAG_RE.match(x.partition(":")[0]) for x in (frm, to))
    if typ:                                                    # a line of a typical: one per instance at the Load
        r = ConnectGuide(db, ws.data("pfd"), ws.data("piping")).connect_typical(frm, to)
        if preview:
            return {"changes": [r["message"]]}
        ws.save("piping", _("connect {frm} -> {to}").format(frm=frm, to=to))
        ws.load("piping")
        return {"changes": [r["message"]], "data": {"action": "typical_line"}}
    m = cn.parse_mount(db, frm, to)
    if m:
        return _mount(ws, m, preview)
    a, b = cn.parse_end(db, frm), cn.parse_end(db, to)
    if a["kind"] in ("signal", "electrical") or b["kind"] in ("signal", "electrical"):
        r = cn.connect_signal(db, ws.data("ctrl"), a, b, p.get("service"))
        if preview:
            return {"changes": [r["message"]]}
        ws.save("ctrl", _("connect {frm} -> {to}").format(frm=a["ref"], to=b["ref"]))
        ws.load("ctrl")
        return {"changes": [r["message"]], "data": {"action": "signal"}}
    piping = ws.data("piping")
    tee_tag, changes = None, []
    if a["kind"] != "inline" and cn._taken(piping, a["ref"]) is not None:
        tee = cn.prepare_tee(db, ws.data("pfd"), piping, a)
        if tee is None:
            raise OpError("no_tee", _("{ref} already feeds a line and no tee can be placed").format(ref=a["ref"]))
        changes.append(_("{ref} already feeds a line: a tee '{name}' is placed on it and the new line leaves from its branch").format(ref=a["ref"], name=tee["name"]))
        if preview:
            return {"changes": changes}
        ws.save("pfd", _("tee {name}").format(name=tee["name"]))
        ws.load("pfd")
        tee_tag = cn.tee_tag(ws.db, tee)
        if not tee_tag:
            raise OpError("no_tag", _("the tee was written but the Load gave it no tag"))
        piping = ws.data("piping")
    r = cn.connect(ws.db, piping, a, b, p.get("service"), tee_tag)
    changes.append(r["message"])
    if preview:
        return {"changes": changes}
    ws.save("piping", _("connect {frm} -> {to}").format(frm=a["ref"], to=b["ref"]))
    ws.load("piping", partial_ok=r["action"] in ("draft", "extend"))      # 0.15.103: a line open at an in-line object waits for its other end
    data = {"action": r["action"], "tee": tee_tag}
    if r["action"] in ("line", "tee", "close"):
        data["line"] = _line_number(ws, r["index"])
    return {"changes": changes, "data": data}


def _mount(ws, m: dict, preview: bool):
    work_pfd, work_piping = (copy.deepcopy(ws.data("pfd")), copy.deepcopy(ws.data("piping"))) if preview else (ws.data("pfd"), ws.data("piping"))
    r = cn.mount(ws.db, work_pfd, work_piping, m)
    if preview:
        return {"changes": [r["message"]]}
    if r.get("pfd_changed"):                       # 0.15.15: the components the mounted object was missing
        ws.save("pfd", _("components of {tag} for the mount").format(tag=m["item"]["tag"]))
    ws.save(r["model"], _("mount {tag}").format(tag=m["item"]["tag"]))
    ws.load(*(("pfd", "piping") if r.get("pfd_changed") else (r["model"],)))
    return {"changes": [r["message"]], "data": {"action": "mount", "item": m["item"]["tag"]}}


@op("mount", "write", "Puts an object on a nozzle of an equipment or on a line (an instrument on its nozzle, a drain valve or a cap on a tap). "
                      "No line is made: the object sits on its host. Refused for an object in a line (already_in_line) or whose nozzles all "
                      "carry lines (nozzles_on_lines).", group="build",
    params={"item": {"type": "string", "description": "tag of the object to mount"},
            "on": {"type": "string", "description": "HOST:nozzle | L0012 (a new tap on line 0012) | L0012:T1 (that open tap)"}},
    required=("item", "on"))
def mount(ws, p, preview):
    m = cn.parse_mount(ws.db, p["item"], p["on"])
    if not m:
        raise OpError("not_a_mount", _("{item} on {on} is not a mount: the object is not made to be mounted there (use connect for a line)")
                      .format(item=p["item"], on=p["on"]))
    return _mount(ws, m, preview)


# --------------------------------------------------------------------------------------------------- by role (0.14.9)
@op("connect_by_role", "write", "0.14.9: joins two items without naming their nozzles: the free outlet of `from` and the free inlet of `to` "
                                "(an in-line object is its own end). One candidate on each side: the line is made, as connect does. More than "
                                "one: refused with the candidates (code choose) — ask the user which, then connect with the nozzles. None: refused.",
    group="build",
    params={"from": {"type": "string", "description": "tag of the item the line leaves"}, "to": {"type": "string", "description": "tag of the item it reaches"},
            "service": {"type": "string", "description": "service code of the line (default: from the nozzle)"}},
    required=("from", "to"))
def connect_by_role(ws, p, preview):
    from . import by_role
    try:
        outs, ins = by_role.connect_candidates(ws.db, p["from"].strip(), p["to"].strip())
    except ValueError as e:
        raise OpError("refused", str(e)) from None
    if not outs or not ins:
        raise OpError("refused", _("no free {side} on {tag}: every nozzle of that side is on a line already").format(
            side=_("outlet") if not outs else _("inlet"), tag=p["from"] if not outs else p["to"]))
    if len(outs) > 1 or len(ins) > 1:
        raise OpError("choose", _("more than one way: from {outs} to {ins} — choose the nozzles (connect)").format(outs=", ".join(outs), ins=", ".join(ins)))
    return connect(ws, {"from": outs[0], "to": ins[0], **({"service": p["service"]} if p.get("service") else {})}, preview)


@op("mount_by_role", "write", "0.14.9: mounts an instrument on the item that carries it without naming the nozzle: the free nozzle of the host "
                              "with the role the instrument needs (TT: temperature_probe, LT: level_probe, LS: level_switch_high or level_switch_low by its switch_function, PT: pressure_tap). "
                              "One: mounted. More than one: refused with the candidates (code choose). None: a nozzle with that role is added to "
                              "the host (its data to detail later) and the instrument is mounted on it.", group="build",
    params={"item": {"type": "string", "description": "tag of the instrument"}, "host": {"type": "string", "description": "tag of the item that carries it"}},
    required=("item", "host"))
def mount_by_role(ws, p, preview):
    from . import by_role
    item, host = p["item"].strip(), p["host"].strip()
    try:
        cands, roles = by_role.mount_candidates(ws.db, item, host)
    except ValueError as e:
        raise OpError("refused", str(e)) from None
    if len(cands) > 1:
        raise OpError("choose", _("more than one nozzle of {host} can carry {item}: {list} — choose (mount)").format(host=host, item=item, list=", ".join(cands)))
    changes = []
    if not cands:
        from ..db import class_roles
        hrow = ws.tag_row(host)
        hcls = hrow["class_code"] if hrow is not None else ""
        of_host = class_roles(ws.db.ccat, hcls) if hcls else None
        role = next((r for r in roles if of_host is None or r in of_host), roles[0])      # 0.15.98: a role the host's class has
        have = [r["nozzle"] for r in ws.db.rows("SELECT nozzle FROM v_nozzle_list WHERE tag15p = ? AND role = ?", (host, role))]
        if hcls and have and not role_multiple(ws.db, hcls, role):      # 0.15.98: the same rule as component_add
            raise OpError("duplicate", _("{host} already has its {role} ({name}), busy, and the catalog gives a {cls} only one: free it, or mount {item} "
                                         "on another nozzle you choose (mount)").format(host=host, role=role, name=", ".join(have), cls=hcls, item=item))
        work = copy.deepcopy(ws.data("pfd")) if preview else ws.data("pfd")
        try:
            name = by_role.add_nozzle(work, host, role, item)
        except ValueError as e:
            raise OpError("refused", str(e)) from None
        changes.append(_("{host}: nozzle {name} added ({role}) for {item} — its data to detail").format(host=host, name=name, role=role, item=item))
        if preview:
            return {"changes": changes + [_("{item} mounted on {host}:{name}").format(item=item, host=host, name=name)]}
        ws.save("pfd", _("nozzle {name} of {host} for {item}").format(name=name, host=host, item=item))
        ws.load("pfd")
        cands = [f"{host}:{name}"]
    m = cn.parse_mount(ws.db, item, cands[0])
    if not m:
        raise OpError("not_a_mount", _("{item} on {on} is not a mount: the object is not made to be mounted there (use connect for a line)").format(item=item, on=cands[0]))
    res = _mount(ws, m, preview)
    res["changes"] = changes + list(res.get("changes", []))
    return res


# --------------------------------------------------------------------------------------------------- nozzles and battery limits (0.15.86)
def _role_rule(db, cls: str, role: str) -> dict | None:
    """The rule of `role` in the lists of the class (its own and its variants'): {role, level, multiple?} or None."""
    from ..db import catalog_rules
    base = (db.ccat or {}).get("alias", {}).get(cls, cls)
    lists = [catalog_rules(db.ccat, cls)] + list(((db.ccat or {}).get("variants", {}).get(base) or {}).values())
    return next((r for x in lists if x for r in x if isinstance(r, dict) and r.get("role") == role), None)


def role_multiple(db, cls: str, role: str) -> bool:
    """0.15.98: may an object of `cls` have `role` more than once? Yes when its rule says multiple, when the role is one of the catalog's
    multiple_roles (measuring points, relief), or when the class does not list it at all. The same rule for component_add and
    mount_by_role."""
    rule = _role_rule(db, cls, role)
    return rule is None or bool(rule.get("multiple")) or role in set((db.ccat or {}).get("multiple_roles", []))


@op("component_add", "write", "0.15.86: adds a nozzle (or another component: shaft, signal…) to an existing tagged item by its role — the vent and the "
                              "drain of a tank, the jacket inlet and outlet, the shell vent of an exchanger. The name is proposed as the dashboard "
                              "does (N3, N4…), direction and description come from the role. A role outside the catalog of the class is refused "
                              "with the roles it has. On an object of a typical the component goes into the typical: every instance gets it.",
    group="build",
    params={"item": {"type": "string", "description": "tag of the item"},
            "role": {"type": "string", "description": "role of the catalog, e.g. vent, drain, jacket_in (operation class_info lists the roles of a class)"},
            "name": {"type": "string", "description": "optional: the name of the component (default: the next free N…)"},
            "direction": {"type": "string", "enum": ["in", "out", "bidir"], "description": "optional: default from the role"},
            "description": {"type": "string", "description": "optional: default the name of the role"}},
    required=("item", "role"))
def component_add(ws, p, preview):
    from ..db import class_roles, norm_role, role_problem
    db = ws.db
    tag, role = p["item"].strip(), norm_role(p["role"])
    row = ws.tag_row(tag)
    if row is None or row["status"] != "active":
        raise OpError("unknown_tag", _("'{tag}' is not the tag of a loaded item").format(tag=tag))
    cls = row["class_code"]
    bad = role_problem(db.ccat, cls, role)
    if bad:
        allowed = ", ".join(sorted(class_roles(db.ccat, cls) or []))
        raise OpError("unknown_role", bad + " — " + _("roles of {cls}: {list}").format(cls=cls, list=allowed))
    rec, parent, in_typ = ws.item_record(tag)
    comps = list(rec.get("components") or [])
    if any(c.get("role") == role for c in comps if isinstance(c, dict)) and not role_multiple(db, cls, role):
        have = next(c.get("name") for c in comps if isinstance(c, dict) and c.get("role") == role)
        raise OpError("duplicate", _("{tag} already has its {role} ({name}): the catalog gives a {cls} only one").format(tag=tag, role=role, name=have, cls=cls))
    spec = (db.ccat or {}).get("roles", {}).get(role, {})
    kind = spec.get("kind", "nozzle")
    names = {c.get("name") for c in comps if isinstance(c, dict)}
    name = (p.get("name") or "").strip()
    if name and name in names:
        raise OpError("duplicate", _("{tag} already has a component named {name}").format(tag=tag, name=name))
    if not name:
        pre = (db.ccat or {}).get("name_prefix", {}).get(kind, "C")
        n = 1
        while f"{pre}{n}" in names:
            n += 1
        name = f"{pre}{n}"
    direction = (p.get("direction") or spec.get("direction") or "").strip()
    if direction and direction not in ("in", "out", "bidir"):
        raise OpError("bad_option", _("direction: in, out or bidir"))
    comp = {"name": name, "kind": kind, "role": role}
    if direction:
        comp["direction"] = direction
    comp["description"] = (p.get("description") or "").strip() or spec.get("name", role)
    where = _(" in the typical {code}: every instance gets it").format(code=parent.get("code")) if in_typ else ""
    changes = [_("{tag}: {kind} {name} added ({role}){where}").format(tag=tag, kind=kind, name=name, role=role, where=where)]
    if preview:
        return {"changes": changes}
    rec.setdefault("components", []).append(comp)
    ws.save("pfd", _("{name} ({role}) of {tag}").format(name=name, role=role, tag=tag))
    ws.load("pfd")
    return {"changes": changes, "data": {"item": tag, "component": name, "role": role}}


TERMINAL_KINDS = ("process", "utility", "control", "electrical")


@op("battery_limit_add", "write", "0.15.86: a new battery limit (a terminal of the BFD: where a fluid enters or leaves the plant, a utility header, a "
                                  "PLC or an MCC), as the form BFD › Battery limits does. Then connect can use it (BL-FEED -> TAG:nozzle). Code, "
                                  "kind and direction are needed; a utility terminal names its utility and the service of its lines.", group="build",
    params={"code": {"type": "string", "description": "the code, BL-… for the fluids (BL-FEED, BL-HWS), PLC-01 / MCC-01 for control / power"},
            "name": {"type": "string", "description": "what it is: 'Raw product from storage'"},
            "kind": {"type": "string", "enum": list(TERMINAL_KINDS)},
            "direction": {"type": "string", "enum": ["in", "out", "bidir"], "description": "in / out for the fluids; bidir for a PLC or an MCC"},
            "utility": {"type": "string", "description": "a utility terminal: the utility of the PFD model it carries (optional)"},
            "service": {"type": "string", "description": "the service of the lines from / to it (operation services), optional"}},
    required=("code", "name", "kind", "direction"))
def battery_limit_add(ws, p, preview):
    from .read import service_problem
    code, name = p["code"].strip(), p["name"].strip()
    kind, direction = p["kind"].strip().lower(), p["direction"].strip().lower()
    if not code or not name:
        raise OpError("missing_parameter", _("{op}: parameter(s) missing: {names}").format(op="battery_limit_add", names="code, name"))
    if kind not in TERMINAL_KINDS:
        raise OpError("bad_option", _("kind: {list}").format(list=", ".join(TERMINAL_KINDS)))
    if direction not in ("in", "out", "bidir"):
        raise OpError("bad_option", _("direction: in, out or bidir"))
    bfd = copy.deepcopy(ws.data("bfd")) if preview else ws.data("bfd")
    if any(t.get("code") == code for t in bfd.get("terminals", []) or []) or ws.db.scalar("SELECT code FROM terminal WHERE code = ?", (code,)):
        raise OpError("duplicate", _("there is a battery limit {code} already").format(code=code))
    rec = {"code": code, "name": name, "kind": kind, "direction": direction}
    util = (p.get("utility") or "").strip()
    if util:
        known = [u.get("code") for u in ws.data("pfd").get("utilities", []) or [] if isinstance(u, dict)]
        if util not in known:
            raise OpError("unknown_utility", _("'{code}' is not a utility of the PFD model — utilities: {list}").format(code=util, list=", ".join(k for k in known if k) or "-"))
        rec["utility"] = util
    svc = (p.get("service") or "").strip()
    bad = service_problem(ws.db, svc)
    if bad:
        raise OpError("unknown_service", bad)
    if svc:
        rec["service"] = svc
    changes = [_("battery limit {code} '{name}' ({kind}, {direction})").format(code=code, name=name, kind=kind, direction=direction)]
    if preview:
        return {"changes": changes}
    bfd.setdefault("terminals", []).append(rec)
    ws.save("bfd", _("battery limit {code}").format(code=code))
    ws.load("bfd")
    return {"changes": changes, "data": {"code": code}}


# --------------------------------------------------------------------------------------------------- ports of a typical (0.15.38)
PORT_PARAMS = {"typical": {"type": "string", "description": "the code of the typical, e.g. EVAP_STAGE"},
               "code": {"type": "string", "description": "the code of the port, capitals: FEED, HWS, VENT"},
               "direction": {"type": "string", "enum": ["in", "out", "bidir"], "description": "in: enters the typical; out: leaves it; bidir: both ways (a vent)"},
               "name": {"type": "string"},
               "kind": {"type": "string", "enum": ["process", "utility", "signal", "power"], "description": "process / utility: a line; signal / power: a connection"},
               "service": {"type": "string", "description": "proposed: the line service (PROD, LS…) or the signal type; may stay empty"},
               "size": {"type": "number", "description": "proposed DN of a process / utility port; may stay empty"},
               "description": {"type": "string"},
               "uom": {"type": "string", "description": "0.15.76: the unit of a signal port (from the table of the units), optional"}}


def _typical(ws, code: str) -> dict:
    t = next((t for t in ws.data("pfd").get("typicals", []) or [] if isinstance(t, dict) and t.get("code") == code), None)
    if t is None:
        raise OpError("unknown_typical", _("there is no typical '{code}'").format(code=code))
    return t


@op("port_set", "write", "0.15.38: adds a port to a typical, or changes one (the connection points of the typical towards the outside: what enters, "
                         "what leaves, what goes both ways). Service and DN are proposals and may stay empty; a signal or power port is optional.",
    group="build", params=PORT_PARAMS, required=("typical", "code", "direction"))
def port_set(ws, p, preview):
    from ..db import check_ports
    t = _typical(ws, p["typical"].strip())
    code = p["code"].strip()
    ports = [dict(x) for x in t.get("ports", []) or [] if isinstance(x, dict)]
    rec = next((x for x in ports if x.get("code") == code), None)
    new = rec is None
    rec = rec if rec is not None else {"code": code}
    for k in ("direction", "name", "kind", "service", "size", "description", "uom"):
        if p.get(k) not in (None, ""):
            rec[k] = p[k]
    rec.setdefault("name", code)
    if new:
        ports.append(rec)
    try:
        check_ports(t["code"], ports)
    except ValueError as e:
        raise OpError("bad_port", str(e.args[0])) from None
    what = (_("port {port} added to typical {code}") if new else _("port {port} of typical {code} changed")).format(port=code, code=t["code"])
    if preview:
        return {"changes": [what]}
    t["ports"] = ports
    ws.save("pfd", what)
    ws.load("pfd")
    return {"changes": [what], "data": {"port": rec}}


@op("port_rule_set", "write", "0.15.78: the rule of a port of a typical outside, for every instance, the future ones too. mode same_source (a signal or "
                             "power port): one source for every instance — the Load joins <instance id>:PORT to `source` (TAG:signal, the signal of a "
                             "transmitter of the plant) on every instance where no connection is written by hand. preview lists what each instance gets.",
    group="build", params={"typical": {"type": "string"}, "port": {"type": "string"},
                           "mode": {"type": "string", "enum": ["same_source", "nozzle_each", "header"],
                                    "description": "same_source (signal / power): one source for every instance; nozzle_each (process / utility): a nozzle "
                                                   "on `host` for every instance and its line; header (process / utility, 0.15.86): a tee in the header "
                                                   "line `line` for every instance and the branch to it"},
                           "source": {"type": "string", "description": "same_source: TAG:signal — the signal component of the object of the plant that feeds every instance"},
                           "type": {"type": "string", "description": "optional: the type of the signal (4-20 mA)"},
                           "host": {"type": "string", "description": "nozzle_each: the tag of the object of the plant (a tank) that gets a nozzle per instance"},
                           "role": {"type": "string", "description": "nozzle_each: the role of those nozzles, from the catalog of the class of the host (outlet, inlet…)"},
                           "line": {"type": "string", "description": "header: the number of the header line of the plant (0012)"},
                           "equipment": {"type": "integer", "description": "header: the equipment of the plant that holds the tees (default: the "
                                                                           "equipment of the object at an end of the header)"}},
    required=("typical", "port", "mode"))
def port_rule_set(ws, p, preview):
    from ..db import check_ports
    t = _typical(ws, p["typical"].strip())
    code = p["port"].strip()
    ports = [dict(x) for x in t.get("ports", []) or [] if isinstance(x, dict)]
    rec = next((x for x in ports if x.get("code") == code), None)
    if rec is None:
        raise OpError("unknown_port", _("the typical {code} has no port '{port}'").format(code=t["code"], port=code))
    if p["mode"] in ("nozzle_each", "header"):                  # 0.15.79, 0.15.86: the process and utility rules
        return _port_rule_process(ws, p, t, ports, rec, preview)
    src = (p.get("source") or "").strip()
    try:
        end = ws.db.connection_end(src)
    except (KeyError, ValueError) as e:
        raise OpError("bad_source", str(e.args[0] if e.args else e)) from None
    if end.get("port") or end.get("typical") or end.get("terminal_id"):
        raise OpError("bad_source", _("{source}: the source of a rule is a signal or power component of an object of the plant (TAG:signal)").format(source=src))
    want = "signal" if (rec.get("kind") or "process") == "signal" else "electrical"
    if end.get("kind") != want:
        raise OpError("bad_source", _("{source} is a {kind} component: the port {port} is a {pkind} port").format(
            source=src, kind=end.get("kind"), port=code, pkind=rec.get("kind") or "process"))
    rule = {"mode": p["mode"], "source": end["ref"]}
    if (p.get("type") or "").strip():
        rule["type"] = p["type"].strip()
    rec["rule"] = rule
    try:
        check_ports(t["code"], ports)
    except ValueError as e:
        raise OpError("bad_port", str(e.args[0])) from None
    insts = []
    for e in ws.db.rows("SELECT id, name FROM equipment WHERE typical_code = ? AND status = 'active' ORDER BY n, id", (t["code"],)):
        ref = f"{e['id']}:{code}"
        hand = ws.db.rows("SELECT from_ref, to_ref FROM connection WHERE rule IS NULL AND from_typical = 0 AND (from_ref = ? OR to_ref = ?)", (ref, ref))
        other = (hand[0]["to_ref"] if hand[0]["from_ref"] == ref else hand[0]["from_ref"]) if hand else None
        insts.append(_("#{id} {name}: by hand, {other} (kept)").format(id=e["id"], name=e["name"], other=other) if hand else
                     _("#{id} {name}: {source} → {port}").format(id=e["id"], name=e["name"], source=end["ref"], port=ref))
    what = _("typical {code}, port {port}: one source for every instance, {source}").format(code=t["code"], port=code, source=end["ref"])
    if preview:
        return {"changes": [what] + insts, "data": {"instances": insts}}
    t["ports"] = ports
    ws.save("pfd", what)
    ws.load("pfd")
    return {"changes": [what] + insts, "data": {"rule": rule, "instances": insts}}


def _port_rule_process(ws, p, t, ports, rec, preview):
    """0.15.79 (point 65, decision 2): nozzle_each — the rule saved, then what it makes on every instance written (port_rules.sync)."""
    import copy
    from ..db import check_ports, role_problem
    from .. import port_rules as pr
    code, mode = rec["code"], p["mode"]
    if (rec.get("kind") or "process") not in ("process", "utility"):
        raise OpError("bad_port", _("the port {port} is a {kind} port: the rule {mode} makes lines, for a process or utility port").format(
            port=code, kind=rec.get("kind"), mode=mode))
    if mode == "nozzle_each":
        host = (p.get("host") or "").strip()
        r = ws.db.rows("SELECT se.class_code FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id JOIN equipment e ON e.id = se.equipment_id "
                       "WHERE t.tag15p = ? AND se.status = 'active' AND e.typical_code IS NULL", (host,))
        if not r:
            raise OpError("bad_source", _("{host}: the host is the tag of an object of the plant, outside the typicals (a tank)").format(host=host))
        role = (p.get("role") or "").strip()
        problem = role_problem(ws.db.ccat or {}, r[0]["class_code"], role) if role else _("the role of the nozzles is missing (outlet, inlet…)")
        if problem:
            raise OpError("bad_source", _("{host}: {problem}").format(host=host, problem=problem))
        rule = {"mode": mode, "host": host, "role": role}
    else:                                                        # 0.15.86: header — a tee in the header line for every instance
        head = pr.header_line(ws.data("piping"), p.get("line"))
        if head is None:
            raise OpError("bad_source", _("'{line}' is not the number of a line of the plant (the header): the line list gives them").format(line=p.get("line") or ""))
        rule = {"mode": mode, "line": f"{int(str(head.get('number'))):04d}"}
        if p.get("equipment") not in (None, ""):
            rule["equipment"] = int(p["equipment"])
        if pr.header_holder(ws.data("pfd"), ws.data("piping"), rule) is None:
            raise OpError("bad_source", _("the header {line} joins no object of the plant: give the equipment that holds its tees (equipment)").format(line=rule["line"]))
    rec["rule"] = rule
    try:
        check_ports(t["code"], ports)
    except ValueError as e:
        raise OpError("bad_port", str(e.args[0])) from None
    saved = {k: copy.deepcopy(ws.data(k)) for k in ("pfd", "piping")}
    t["ports"] = ports
    what = _("typical {code}, port {port}: rule {mode}").format(code=t["code"], port=code, mode=mode)
    if preview:
        try:
            changes, _keys = pr.run_sync(ws, True)
        except ValueError as e:
            raise OpError("bad_source", str(e.args[0])) from None
        finally:
            for k, v in saved.items():
                ws.models.files[k].data = v
        return {"changes": [what] + changes, "data": {"instances": changes}}
    changes = apply_port_rules(ws, what, also=("pfd",))
    return {"changes": [what] + changes, "data": {"rule": rule, "instances": changes}}


def apply_port_rules(ws, what: str, also=()) -> list[str]:
    """0.15.86: what the process rules of the ports still have to make, written and loaded — for a header in two steps (the tees and
    the Load of the PFD model, then the lines and the Load of the piping model). `also`: models changed before (saved and loaded too)."""
    from .. import port_rules as pr
    try:
        changes, keys = pr.sync(ws.db, ws.data("pfd"), ws.data("piping"))
    except ValueError as e:
        raise OpError("bad_source", str(e.args[0])) from None
    keys = set(keys) | set(also)
    if not keys:
        return changes
    for k in ("pfd", "piping"):
        if k in keys:
            ws.save(k, what)
    ws.load(*[k for k in ("pfd", "piping") if k in keys or k == "piping"])
    if pr.pending(ws.data("pfd"), ws.data("piping")):
        try:
            more, keys2 = pr.sync(ws.db, ws.data("pfd"), ws.data("piping"))
        except ValueError as e:
            raise OpError("bad_source", str(e.args[0])) from None
        changes += more
        if "piping" in keys2:
            ws.save("piping", what)
            ws.load("piping")
    return changes


@op("port_rules_sync", "write", "0.15.79: writes what the process and utility rules of the ports still have to make — the nozzle on the host "
                                "and the line, for every instance that has none (an instance added after the rule). preview lists it.",
    group="build", params={})
def port_rules_sync(ws, p, preview):
    from .. import port_rules as pr
    if preview:
        try:
            changes, _keys = pr.run_sync(ws, True)
        except ValueError as e:
            raise OpError("bad_source", str(e.args[0])) from None
        return {"changes": changes}
    return {"changes": apply_port_rules(ws, _("rules of the ports applied"))}


@op("port_rule_delete", "write", "0.15.78: takes the rule of a port of a typical away: its connections go at the next Load; each instance is joined by hand "
                                 "again (connections of the control model).", group="build",
    params={"typical": {"type": "string"}, "port": {"type": "string"}}, required=("typical", "port"))
def port_rule_delete(ws, p, preview):
    t = _typical(ws, p["typical"].strip())
    code = p["port"].strip()
    ports = [dict(x) for x in t.get("ports", []) or [] if isinstance(x, dict)]
    rec = next((x for x in ports if x.get("code") == code), None)
    if rec is None or not rec.get("rule"):
        raise OpError("unknown_port", _("the port {port} of the typical {code} has no rule").format(code=t["code"], port=code))
    rec.pop("rule")
    what = _("typical {code}, port {port}: rule taken away (each instance by hand)").format(code=t["code"], port=code)
    if preview:
        return {"changes": [what]}
    t["ports"] = ports
    ws.save("pfd", what)
    ws.load("pfd")
    return {"changes": [what]}


@op("port_rename", "write", "0.15.38: gives a port of a typical another code (HW -> HWR). The lines of the typical, the lines of the plant at its instances "
                            "and the connections that name it follow; the drawing keeps its places.", group="build",
    params={"typical": {"type": "string"}, "old": {"type": "string"}, "new": {"type": "string"}}, required=("typical", "old", "new"))
def port_rename(ws, p, preview):
    from ..db import check_ports
    from .removal import rename_port, renamed_ports
    t = _typical(ws, p["typical"].strip())
    old, new = p["old"].strip(), p["new"].strip()
    ports = [dict(x) for x in t.get("ports", []) or [] if isinstance(x, dict)]
    rec = next((x for x in ports if x.get("code") == old), None)
    if rec is None:
        raise OpError("unknown_port", _("the typical {code} has no port '{port}'").format(code=t["code"], port=old))
    rec["code"] = new
    try:
        check_ports(t["code"], ports)
    except ValueError as e:
        raise OpError("bad_port", str(e.args[0])) from None
    what = _("port {old} of typical {code} is now {new}").format(old=old, code=t["code"], new=new)
    if preview:
        return {"changes": [what]}
    changed = rename_port(ws.data("pfd"), ws.data("piping"), ws.data("ctrl"), t["code"], old, new)
    t["ports"] = ports
    mp = renamed_ports(t.get("renamed_ports"), {old: new}, {x.get("code") for x in ports})
    if mp:
        t["renamed_ports"] = mp
    ws.save("pfd", what)
    keys = ["pfd"]
    for key in ("ctrl", "piping"):
        if key in changed:
            ws.save(key, what)
            keys.append(key)
    ws.load(*keys)
    return {"changes": [what], "data": {"followed": sorted(changed - {"pfd"})}}


# --------------------------------------------------------------------------------------------------- delete and restore
def _removal_target(ws, target: str):
    """(Removal, what, section, parent, record, parent index, item index) for 'TAG' | 'equipment:<id>' | 'typical:<code>' | 'CODE.role'
    | 'stream:<number>' | 'line:<number>' (0.15.19). A stream or a line is taken out of its list by Removal.apply() itself (parent index None)."""
    pfd = ws.data("pfd")
    rm = Removal(pfd, ws.data("piping"), ws.data("ctrl"), ws.data("bal"))
    kind, _sep, key = target.partition(":")
    if kind == "stream" and key:
        for s in pfd.get("streams", []) or []:
            if str(s.get("number")) == key.strip():
                rm.add_stream(s)
                return rm, _("PFD stream {number}").format(number=s.get("number")), "streams", s, s, None, None
        raise OpError("unknown_stream", _("there is no PFD stream {number}").format(number=key))
    if kind == "line" and key:
        for ln in ws.data("piping").get("lines", []) or []:
            if isinstance(ln, dict) and not ln.get("typical") and _same_number(ln.get("number"), key):
                rm.add_line(ln)
                return rm, _("line {number}").format(number=ln.get("number")), "lines", ln, ln, None, None
        raise OpError("unknown_line", _("there is no line {number}").format(number=key))
    if kind == "equipment" and key:
        for pi, e in enumerate(pfd.get("equipment", [])):
            if str(e.get("id")) == key.strip():
                rm.add_equipment(e)
                return rm, _("equipment {name}").format(name=e.get("name") or ""), "equipment", e, e, pi, None
        raise OpError("unknown_equipment", _("there is no equipment with id {id} (operation equipment lists them)").format(id=key))
    if kind == "port" and key:                                  # 0.15.38: a port of a typical, port:CODE.PORT
        code, _dot, pc = key.strip().partition(".")
        for pi, t in enumerate(pfd.get("typicals", [])):
            if t.get("code") == code:
                for si, pt in enumerate(t.get("ports", []) or []):
                    if isinstance(pt, dict) and pt.get("code") == pc:
                        rm.add_port(t, pc)
                        return rm, _("port {port} of typical {code}").format(port=pc, code=code), "tports", t, pt, pi, si
                raise OpError("unknown_port", _("the typical {code} has no port '{port}'").format(code=code, port=pc))
        raise OpError("unknown_typical", _("there is no typical '{code}'").format(code=code))
    if kind == "typical" and key:
        for pi, t in enumerate(pfd.get("typicals", [])):
            if t.get("code") == key.strip():
                rm.add_typical(t)
                return rm, _("typical {code}").format(code=t.get("code") or ""), "typicals", t, t, pi, None
        raise OpError("unknown_typical", _("there is no typical '{code}'").format(code=key))
    if "." in target and not cn.TAG_RE.match(target):
        code, _dot, role = target.partition(".")
        for pi, t in enumerate(pfd.get("typicals", [])):
            if t.get("code") == code:
                for si, s in enumerate(t.get("sub", []) or []):
                    if s.get("role") == role:
                        rm.add_typical_item(t, s)
                        return rm, target, "tsub", t, s, pi, si
        raise OpError("unknown_role", _("the typical {code} has no object with the role '{role}'").format(code=code, role=role))
    rec, parent, in_typ = ws.item_record(target)
    if in_typ:
        raise OpError("typical_instance", _("{tag} is an object of an instance of the typical {code}: delete the object of the typical, {code}.{role} — "
                                            "it goes from every instance").format(tag=target, code=parent.get("code"), role=rec.get("role")))
    pi = pfd["equipment"].index(parent)
    si = parent["sub"].index(rec)
    rm.add_item(parent, rec)
    return rm, target, "sub", parent, rec, pi, si


def _left_unmounted(sec: str, gone) -> list[str]:
    """0.15.99: a line deleted on its own takes its taps with it — the objects mounted on them stay, not mounted (to mount again)."""
    out = []
    if sec != "lines" or not isinstance(gone, dict):
        return out
    for t in gone.get("taps") or []:
        if isinstance(t, dict) and t.get("item"):
            out.append(_("{item} (tap {tap}) will be left not mounted: mount it again").format(item=t["item"], tap=t.get("name") or "?"))
    return out


def _refers_to(ws, p: dict, sec: str, gone) -> list[str]:
    """0.15.99: the waiting proposals and requests that name what is deleted (or what it carries) — they may no longer apply."""
    from . import requests as rq
    names: set = set()
    if not isinstance(gone, dict):
        return []
    if sec == "lines" and str(gone.get("number") or "").isdigit():
        n = int(gone["number"])
        names |= {f"{n:04d}", f"L{n:04d}", f"L{n}", f"line:{n}", f"line:{n:04d}", f"line={n}"}
        names |= {str(t["item"]) for t in gone.get("taps") or [] if isinstance(t, dict) and t.get("item")}
    elif sec == "streams" and gone.get("number") is not None:
        names |= {f"stream:{gone['number']}", f"stream={gone['number']}"}
    elif sec == "equipment":
        names |= {f"equipment:{gone.get('id')}", f"equipment={gone.get('id')}"}
        names |= {str(x.get("tag")) for x in gone.get("sub") or [] if isinstance(x, dict) and x.get("tag")}
    elif sec == "typicals":
        names |= {str(gone.get("code") or ""), f"typical:{gone.get('code')}"}
    elif gone.get("tag"):
        names.add(str(gone["tag"]))
    names.discard("")
    names.discard("None")
    return rq.naming(ws.root, names, skip=("delete", p))


def _same_number(a, b) -> bool:
    """0001 and 1 are the same line number."""
    a, b = str(a if a is not None else "").strip(), str(b or "").strip()
    return a == b or (a.isdigit() and b.isdigit() and int(a) == int(b))


@op("delete", "destructive", "Deletes a tagged item, an equipment, a typical, an object of a typical, a PFD stream or a piping line, and cleans what "
                             "names it everywhere: lines and PFD streams keep their number and get an open end, mounts and drive links are emptied, "
                             "its setpoints, alarms, thresholds and plant states go, its utility consumptions in the balance go, a PFD stream whose "
                             "two ends go is deleted with its balance values. The tag is retired and never given again. Asked by an AI it waits for "
                             "the approval of a person. It can be restored.", group="remove",
    params={"target": {"type": "string", "description": "TAG | equipment:<id> | typical:<CODE> | CODE.role | port:<CODE>.<PORT> | stream:<number> | line:<number>"}}, required=("target",))
def delete(ws, p, preview):
    rm, what, sec, parent, gone, pi, si = _removal_target(ws, p["target"].strip())
    found = rm.find()
    changes = [_("delete {what}").format(what=what)] + [f"{f.where}: {f.action}" + ("" if f.fixed else " — " + _("NOT touched: correct it by hand afterwards")) for f in found]
    changes += _left_unmounted(sec, gone) + _refers_to(ws, p, sec, gone)
    if preview:
        return {"changes": changes, "data": {"references": len(found), "left_by_hand": sum(1 for f in found if not f.fixed)}}
    pfd = ws.data("pfd")
    done = rm.apply()
    if sec in ("streams", "lines"):
        pass                                   # taken out of its list by apply()
    elif si is None:
        del pfd[sec][pi]
    else:
        del parent["ports" if sec == "tports" else "sub"][si]
    Trash(pfd, ws.data("piping"), ws.data("ctrl"), ws.data("bal")).put(what, sec, parent, gone, rm.undo, time.strftime("%Y-%m-%d %H:%M"), ws.actor.label)
    note = _("delete {what}").format(what=what)
    ws.save("pfd", note)
    keys = ["pfd"]
    for key in ("bal", "ctrl", "piping"):
        if key in rm.changed or (key == "piping" and sec == "lines"):
            ws.save(key, note)
            keys.append(key)
    ws.load(*keys)
    left = [f.where for f in done if not f.fixed]
    return {"changes": changes, "data": {"deleted": what, "left_by_hand": left},
            "warnings": [_("The drawings and the lists are now older than the models: generate them again when you have finished.")]}


@op("restore", "write", "Puts back an object deleted from this project (operation deleted lists them): its record, the open ends of its lines and PFD streams, "
                        "its control rows. In-line places and taps are not put back.", group="remove",
    params={"index": {"type": "integer", "description": "index in the list of operation deleted"}}, required=("index",))
def restore(ws, p, preview):
    work = [copy.deepcopy(ws.data(k)) for k in ("pfd", "piping", "ctrl", "bal")] if preview else [ws.data(k) for k in ("pfd", "piping", "ctrl", "bal")]
    tr = Trash(*work)
    entries = tr.entries()
    if not 0 <= p["index"] < len(entries):
        raise OpError("unknown_index", _("there is no deleted object with index {n} (operation deleted lists them)").format(n=p["index"]))
    what = entries[p["index"]].get("what")
    changed, notes = tr.restore(p["index"])
    changes = [_("restore {what}").format(what=what)] + [_("not put back: {note}").format(note=n) for n in notes]
    if preview:
        return {"changes": changes}
    keys = [k for k in ("pfd", "bal", "ctrl", "piping") if k in changed]
    for key in keys:
        ws.save(key, _("restore {what}").format(what=what))
    ws.load(*keys)
    return {"changes": changes, "data": {"restored": what, "not_put_back": notes}}


@op("purge", "destructive", "0.15.42: takes an object out of the trash for good (operation deleted lists them): Restore will no longer be possible. "
                           "The preview says what is lost. Asked by an AI it waits for the approval of a person.", group="remove",
    params={"index": {"type": "integer", "description": "index in the list of operation deleted"}}, required=("index",))
def purge(ws, p, preview):
    tr = Trash(ws.data("pfd"), ws.data("piping"), ws.data("ctrl"), ws.data("bal"))
    entries = tr.entries()
    if not 0 <= p["index"] < len(entries):
        raise OpError("unknown_index", _("there is no deleted object with index {n} (operation deleted lists them)").format(n=p["index"]))
    e = entries[p["index"]]
    changes = [_("delete for good: {what}").format(what=e.get("what"))] + Trash.lost(e)[1:]
    if preview:
        return {"changes": changes}
    tr.purge(p["index"])
    ws.save("pfd", _("deleted for good: {what}").format(what=e.get("what")))
    return {"changes": changes, "data": {"purged": e.get("what")}}


@op("clean_orphans", "destructive", "Takes out of the model files what they still name although it is gone (an equipment, an instance or a stream deleted "
                                    "with an older program, a file changed by hand): balance consumptions and stream values of what is not in the PFD "
                                    "model, PFD streams with both ends open, a line's stream that is gone, plant states and control rows of what no "
                                    "object is. The preview lists them; everything goes into the trash and can be restored. The Check reports them.",
    group="remove")
def clean_orphans(ws, p, preview):
    from .removal import Orphans, live_tags
    work = {k: (copy.deepcopy(ws.data(k)) if preview else ws.data(k)) for k in ("pfd", "piping", "ctrl", "bal")}
    orph = Orphans(work["pfd"], work["piping"], work["ctrl"], work["bal"], live_tags(ws.db))
    found = orph.apply()
    changes = [f"{f.where}: {f.action}" for f in found]
    if not found:
        return {"changes": [], "data": {"orphans": 0}}
    if preview:
        return {"changes": changes, "data": {"orphans": len(found)}}
    what = _("orphans cleaned ({n})").format(n=len(found))
    Trash(work["pfd"], work["piping"], work["ctrl"], work["bal"]).put(what, "orphans", {}, {}, orph.undo, time.strftime("%Y-%m-%d %H:%M"), ws.actor.label)
    keys = ["pfd"] + [k for k in ("bal", "ctrl", "piping") if k in orph.changed]
    for key in keys:
        ws.save(key, what)
    ws.load(*keys)
    return {"changes": changes, "data": {"orphans": len(found)}}
