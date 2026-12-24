"""Duplicate (0.11.2) — copies of a tagged item, of an equipment, or of an object of a typical, made in the model files.

Decisions of 8/11/2026: the attributes of a copy go back to 'proposed' (a value confirmed for an object is not confirmed
for its copy); the control rows of the original (setpoints, alarms, thresholds; for an equipment also its plant states)
are copied onto the copy. Interlocks are NOT copied (codes, logic and safety meaning are per object).
A plain item / equipment gets its tag(s) only at the PFD Load: the server saves the copy, runs the Load, then copies the
control rows onto the new tags. An object of a typical is copied with a new role; its rows TYPICAL.role are copied at once.
"""

import copy as _copy
import re

CTRL_ROWS = ("setpoints", "alarms", "thresholds")


def proposed_attrs(attrs: dict | None) -> dict | None:
    """Every attribute of a copy becomes 'proposed' (value, uom and source kept)."""
    if not attrs:
        return attrs
    out = {}
    for k, spec in attrs.items():
        if isinstance(spec, dict):
            out[k] = dict(spec, status="proposed")
        elif isinstance(spec, list):
            s = list(spec) + [None] * (4 - len(spec))
            out[k] = [s[0], s[1], s[2], "proposed"]
        else:
            out[k] = [spec, None, None, "proposed"]
    return out


def copy_item(item: dict, name_suffix: str = " (copy)", role: str | None = None) -> dict:
    """A tagged item without its identity (seq, tag), attributes and component attributes proposed, name marked."""
    new = _copy.deepcopy(item)
    for k in ("seq", "tag", "tag_client", "id"):
        new.pop(k, None)
    if name_suffix:
        new["name"] = f"{item.get('name', '')}{name_suffix}"
        new.pop("drives", None)                   # a single copy cannot drive the original's machine (one driver per machine)
        new.pop("mounted_on", None)               # 0.13.0: nor sit on the original's nozzle (one object on a nozzle)
        new.pop("mounted_side", None)
    if role is not None:
        new["role"] = role
    if "attrs" in new:
        new["attrs"] = proposed_attrs(new["attrs"])
    for c in new.get("components", []) or []:
        if c.get("attrs"):
            c["attrs"] = proposed_attrs(c["attrs"])
    return new


def copy_equipment(eq: dict, tags: dict[int, str]) -> dict:
    """An equipment without id, its items copied (names unchanged: they live in another equipment). References of loops,
    drive trains and same_as to the tags of the original's own objects become the object's name, so they point inside the
    copy (the Load resolves the name within the equipment and writes the new tag back).
    tags: index of the item in eq['sub'] -> its current 15P tag (from the database), for that rewriting."""
    new = _copy.deepcopy(eq)
    new.pop("id", None)
    new.pop("tags", None)                        # 0.12.5: the tags of an instance are its own — the copy gets new ones
    new["name"] = f"{eq.get('name', '')} (copy)"
    if new.get("typical"):                       # an instance: the copy is the next instance of the same typical
        return new
    by_tag = {t: eq["sub"][i].get("name") for i, t in tags.items() if t}
    subs = []
    for s in eq.get("sub", []) or []:
        c = copy_item(s, name_suffix="")
        for key in ("pv", "drives", "same_as"):        # 0.11.9: same_as too — a copy follows the copied master, not the original's
            if isinstance(c.get(key), str) and c[key] in by_tag:
                c[key] = by_tag[c[key]]
        for o in c.get("outputs", []) or []:
            if isinstance(o, dict) and o.get("tag") in by_tag:
                o["tag"] = by_tag[o["tag"]]
        if isinstance(c.get("mounted_on"), str) and ":" in c["mounted_on"]:      # 0.13.0: the copy sits on the copy of the host (by name:
            host, noz = c["mounted_on"].rsplit(":", 1)                           # the copies have no tag yet); a host outside the equipment
            if host.strip() in by_tag:                                           # keeps its one object — the copy is on nothing
                c["mounted_on"] = f"{by_tag[host.strip()]}:{noz}"
            elif host.strip() not in {x.get("name") for x in eq.get("sub", []) or []}:
                c.pop("mounted_on")
        subs.append(c)
    new["sub"] = subs
    return new


def free_role(roles: set[str], role: str) -> str:
    base = re.sub(r"_\d+$", "", role or "obj")
    n = 2
    while f"{base}_{n}" in roles:
        n += 1
    return f"{base}_{n}"


def copy_ctrl_rows(ctrl: dict, mapping: dict[str, str]) -> int:
    """Append to the control model a copy of every setpoint / alarm / threshold whose tag is a key of mapping, with the new tag.
    Returns the number of rows added. Rows already present for the new tag (same state and type/code) are not doubled."""
    n = 0
    for sec in CTRL_ROWS:
        rows = ctrl.setdefault(sec, [])
        have = {(r.get("tag"), r.get("state"), r.get("type"), r.get("code")) for r in rows}
        for r in list(rows):
            new_tag = mapping.get(r.get("tag"))
            if not new_tag:
                continue
            c = dict(r, tag=new_tag)
            key = (new_tag, c.get("state"), c.get("type"), c.get("code"))
            if key in have:
                continue
            rows.append(c)
            have.add(key)
            n += 1
    return n


def copy_equipment_states(ctrl: dict, old_id, new_id) -> int:
    rows = ctrl.setdefault("equipment_states", [])
    src = next((r for r in rows if str(r.get("equipment")) == str(old_id)), None)
    if not src or any(str(r.get("equipment")) == str(new_id) for r in rows):
        return 0
    rows.append(dict(src, equipment=new_id))
    return 1


# ---------------------------------------------------------------- same as (0.11.5)
COPY_FROM_MASTER = ("attrs", "components", "behaviour", "model")      # what a same_as copy takes from its master


def strip_master_data(rec: dict) -> list[str]:
    """A same_as copy keeps no data of its own: attributes, components, behaviour and model are removed. Returns what was removed."""
    gone = [k for k in COPY_FROM_MASTER if k in rec]
    for k in gone:
        rec.pop(k)
    return gone


def take_master_data(rec: dict, master: dict) -> None:
    """Detach / promote: the item gets a deep copy of the master's data (statuses kept: it IS the same item)."""
    for k in COPY_FROM_MASTER:
        if k in master:
            rec[k] = _copy.deepcopy(master[k])
        else:
            rec.pop(k, None)


def drop_ctrl_rows(ctrl: dict, tag: str) -> int:
    """Remove the setpoints / alarms / thresholds of a tag from the control model. Returns the number removed."""
    n = 0
    for sec in CTRL_ROWS:
        rows = ctrl.get(sec, [])
        keep = [r for r in rows if r.get("tag") != tag]
        n += len(rows) - len(keep)
        if sec in ctrl:
            ctrl[sec] = keep
    return n


SAME_AS_CTRL_MODES = ("copy", "linked", "detach_linked")


def master_typical_ref(db, master: str) -> str | None:
    """TYPICAL.role when the master tag is an object of an instance of a typical (its control rows may be written so), else None."""
    rows = db.rows("SELECT e.typical_code, se.role FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id "
                   "JOIN equipment e ON e.id = se.equipment_id WHERE t.tag15p = ? ORDER BY se.status = 'active' DESC LIMIT 1", (master,))
    if rows and rows[0]["typical_code"] and rows[0]["role"]:
        return f"{rows[0]['typical_code']}.{rows[0]['role']}"
    return None


def same_as_ctrl_rows(ctrl: dict, tag: str, master: str, mode: str, typical_ref: str | None = None) -> tuple[int, int]:
    """0.15.134 (prerequisite S6 of the AI operations, out of the dashboard): the control rows of a copy (same_as) after its mode
    was set — copy = the master's rows replace its own (then they are its own); linked = its own rows removed (the control Load
    gives it the master's); detach_linked = the master's rows become its own. typical_ref: TYPICAL.role of the master, when its
    rows are written so (master_typical_ref). Returns (rows removed, rows added); the caller saves the model when either is > 0."""
    if mode not in SAME_AS_CTRL_MODES:
        raise ValueError(mode)
    mapping = {master: tag}
    if typical_ref:
        mapping[typical_ref] = tag
    dropped = drop_ctrl_rows(ctrl, tag) if mode in ("copy", "linked") else 0
    added = copy_ctrl_rows(ctrl, mapping) if mode in ("copy", "detach_linked") else 0
    return dropped, added


# ---------------------------------------------------------------- an object moved to another equipment (0.15.134, S9)
REF_FIELDS = ("drives", "mounted_on", "pv")          # + outputs[].tag: what names another object of the same equipment


def _refs(rec: dict) -> list[tuple[str, str]]:
    """(field, the object named) of the references of a record: drives, mounted_on (HOST of HOST:nozzle), pv, outputs[].tag."""
    out = []
    for k in REF_FIELDS:
        v = str(rec.get(k) or "").strip()
        if v:
            out.append((k, v.rsplit(":", 1)[0].strip() if k == "mounted_on" else v))
    for o in rec.get("outputs") or []:
        if isinstance(o, dict) and str(o.get("tag") or "").strip():
            out.append(("outputs", str(o["tag"]).strip()))
    return out


def _names(rec: dict) -> set[str]:
    return {str(rec.get(k)).strip() for k in ("tag", "name", "role") if str(rec.get(k) or "").strip()}


def move_item(pfd: dict, tag: str, to_eq) -> dict:
    """0.15.134 (prerequisite S9 of the AI operations; not an operation yet): an object of a plain equipment goes to another plain
    equipment, taking with it what cannot stay behind:
    the drivers that drive it (a VSD that drives the motor that drives the pump: 'drives' is resolved in the same equipment) and the
    objects mounted on it or on them. Changes `pfd` in memory; the caller saves and runs the Load.
    In the same unit the objects keep their tags (the Load keeps them: tests/test_identities). In ANOTHER unit (0.15.140, decision
    D8 of 24/12: "the tag changes — the old one is deleted and the new one created with the same characteristics, with the mounted
    objects") the records go with all their data and the Load of the PFD gives them new tags of that unit and retires the old ones
    (0.15.119); the references between the objects that move are written by name (their tags will change), and what stays and
    names them by tag is returned (`named_by_tag`: write the new tag there after the Load — the Check lists it too).
    Refused: an object or an equipment of a typical (change the typical), a driver or a mounted object alone (it goes with its
    machine / its host), a name already used in the equipment it goes to, an object that stays and names one that goes by name or
    role (write its tag there first).
    Returns {moved: [tags], from: id, to: id, new_tags: bool, named_by_tag: [{name, field, tag}]}."""
    from ..i18n import _
    from .core import OpError
    tag = str(tag or "").strip()
    eqs = [e for e in pfd.get("equipment", []) or [] if isinstance(e, dict)]
    src = next((e for e in eqs if any(isinstance(s, dict) and s.get("tag") == tag for s in e.get("sub", []) or [])), None)
    if src is None:
        raise OpError("unknown_tag", _("{tag} is not an object of a plain equipment of the PFD model (an object of a typical is changed in the typical)").format(tag=tag))
    dst = next((e for e in eqs if str(e.get("id")) == str(to_eq)), None)
    if dst is None:
        raise OpError("unknown_equipment", _("there is no equipment with id {id} (operation equipment lists them)").format(id=to_eq))
    if dst.get("typical"):
        raise OpError("typical_instance", _("equipment #{id} is an instance of the typical {code}: its objects come from the typical").format(id=to_eq, code=dst["typical"]))
    if dst is src:
        raise OpError("same", _("{tag} is in equipment #{id} already").format(tag=tag, id=to_eq))
    other_unit = str(dst.get("unit") or "") != str(src.get("unit") or "")
    subs = [s for s in src.get("sub", []) or [] if isinstance(s, dict)]
    me = next(s for s in subs if s.get("tag") == tag)
    for field, ref in _refs(me):
        if field in ("drives", "mounted_on"):
            what = _("the machine it drives") if field == "drives" else _("its host")
            raise OpError("goes_with", _("{tag} {field} {ref}: it moves with {what} — move that one").format(tag=tag, field=field, ref=ref, what=what))
    group = [me]
    changed = True
    while changed:                                   # what drives or hangs on a member of the group, in the same equipment
        changed = False
        names = set().union(*(_names(g) for g in group))
        for s in subs:
            if any(s is g for g in group):
                continue
            if any(f in ("drives", "mounted_on") and r in names for f, r in _refs(s)):
                group.append(s)
                changed = True
    names = set().union(*(_names(g) for g in group))
    tags = {g.get("tag") for g in group if g.get("tag")}
    for s in subs:
        if any(s is g for g in group):
            continue
        for field, ref in _refs(s):
            if ref in names and ref not in tags:
                raise OpError("goes_with", _("{name} ({field}) names {ref} by name or role, and {ref} moves: write its tag there first, or move {name} too")
                              .format(name=s.get("tag") or s.get("name"), field=field, ref=ref))
    there = {(str(s.get("class")), str(s.get("name"))) for s in dst.get("sub", []) or [] if isinstance(s, dict)}
    clash = [g.get("name") for g in group if (str(g.get("class")), str(g.get("name"))) in there]
    if clash:
        raise OpError("duplicate", _("equipment #{id} has an object named {names} already").format(id=to_eq, names=", ".join(map(str, clash))))
    named_by_tag = []
    if other_unit:                                   # the tags will change: inside the group by name, outside said
        by_tag = {g.get("tag"): g.get("name") for g in group if g.get("tag")}
        after = [s for s in dst.get("sub", []) or [] if isinstance(s, dict)] + group
        for old, name in by_tag.items():
            if sum(1 for s in after if str(s.get("name")) == str(name)) != 1:
                raise OpError("duplicate", _("{name} is not a name of one object only in equipment #{id}: the references to {tag} could not follow it").format(name=name, id=to_eq, tag=old))
        for g in group:
            for k in ("drives", "pv"):
                if str(g.get(k) or "").strip() in by_tag:
                    g[k] = by_tag[str(g[k]).strip()]
            host, sep, noz = str(g.get("mounted_on") or "").rpartition(":")
            if sep and host.strip() in by_tag:
                g["mounted_on"] = f"{by_tag[host.strip()]}:{noz}"
            for o in g.get("outputs") or []:
                if isinstance(o, dict) and str(o.get("tag") or "").strip() in by_tag:
                    o["tag"] = by_tag[str(o["tag"]).strip()]
        for e in eqs:
            for s in e.get("sub", []) or []:
                if not isinstance(s, dict) or any(s is g for g in group):
                    continue
                for field, ref in _refs(s):
                    if ref in by_tag:
                        named_by_tag.append({"name": s.get("tag") or s.get("name"), "field": field, "tag": ref})
    src["sub"] = [s for s in src.get("sub", []) if not any(s is g for g in group)]
    dst.setdefault("sub", []).extend(group)
    return {"moved": [g.get("tag") or g.get("name") for g in group], "from": src.get("id"), "to": dst.get("id"),
            "new_tags": other_unit, "named_by_tag": named_by_tag}
