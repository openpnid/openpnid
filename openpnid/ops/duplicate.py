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
