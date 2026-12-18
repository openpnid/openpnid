"""0.15.67 (point 60) — from a project to the parts catalog: an object of the project becomes a part (*Add to catalog*), or the
whole project is proposed at once — objects grouped when they are the same thing to buy, each group with the group of the catalog
where it fits, a series that differs only by size proposed as a group with what it shares and one part per size.

An object is named by its tag (a plain equipment) or by its place in the PFD model: `equipment/<i>/sub/<j>`,
`typicals/<i>/tsub/<j>` (an object of a typical: once for every instance). What goes into the part: class, the attributes that
are not of the plant (no fluid, operating point, hazards, I/O channel), components, behaviour, maker and model. Tag, name, service
and process values stay in the project.
"""

from __future__ import annotations

import re

from .. import parts as pt
from ..i18n import _
from .core import OpError, op
from .parts import _ask, _cat, _cfg, _do

REF_RE = re.compile(r"^(?:/model/pfd/)?(equipment|typicals)/(\d+)/(sub|tsub)/(\d+)(?:/edit)?$")


def items_of(pfd: dict):
    """Every object of the PFD model that is bought: (ref, record, parent, typical?) — plain equipment and masters of the typicals;
    a copy (same_as) follows its master and is not listed."""
    for i, e in enumerate(pfd.get("equipment", []) or []):
        if e.get("typical"):
            continue
        for j, s in enumerate(e.get("sub", []) or []):
            yield f"equipment/{i}/sub/{j}", s, e, False
    for i, t in enumerate(pfd.get("typicals", []) or []):
        for j, s in enumerate(t.get("sub", []) or []):
            yield f"typicals/{i}/tsub/{j}", s, t, True


def find_item(ws, what: str) -> tuple[str, dict, dict, bool]:
    """(ref, record, parent, typical?) of an object named by tag or by ref."""
    pfd = ws.data("pfd")
    what = str(what or "").strip()
    m = REF_RE.match(what)
    if m:
        sec = "equipment" if m[1] == "equipment" else "typicals"
        try:
            parent = pfd.get(sec, [])[int(m[2])]
            rec = (parent.get("sub") or [])[int(m[4])]
        except (IndexError, TypeError):
            raise OpError("unknown_item", _("there is no object at {ref} in the PFD model").format(ref=what)) from None
        return f"{sec}/{m[2]}/{'sub' if sec == 'equipment' else 'tsub'}/{m[4]}", rec, parent, sec == "typicals"
    for ref, rec, parent, typ in items_of(pfd):
        if str(rec.get("tag") or "") == what:
            return ref, rec, parent, typ
    rec, parent, typ = ws.item_record(what)                  # an object of an instance: its master in the typical
    for ref, r2, p2, t2 in items_of(pfd):
        if r2 is rec:
            return ref, rec, parent, typ
    raise OpError("unknown_item", _("'{tag}' is not the tag of an object of the PFD model").format(tag=what))


def label_of(rec: dict, parent: dict, typ: bool) -> str:
    if typ:
        return f"{parent.get('code', '')}.{rec.get('role') or rec.get('name', '')}"
    return str(rec.get("tag") or rec.get("name") or "")


def default_name(data: dict) -> str:
    """A name for a new part from what it is: class name, type and size (Ball valve DN 25 → 'HV ball 25')."""
    a = data.get("attrs") or {}
    bits = [data.get("class", "")]
    for k in ("valve_type", "pump_type", "sensor_type", "measurement_type", "principle", "type"):
        if a.get(k):
            bits.append(pt.attr_text(a[k]))
            break
    for k in ("size", "power", "volume_total", "capacity"):
        if a.get(k):
            bits.append(pt.attr_text(a[k]))
            break
    if data.get("model"):
        bits.append(str(data["model"]))
    return " ".join(b for b in bits if b).strip()


def proposals(ws, cat: pt.Catalog) -> list[dict]:
    """The objects of the project not yet from the catalog, grouped by what is bought: [{key, class, data, refs, labels, count,
    groups (candidates), series (key of the series when only the size differs from others of the class)}]"""
    pfd = ws.data("pfd")
    groups: dict[str, dict] = {}
    for ref, rec, parent, typ in items_of(pfd):
        if rec.get("part") or rec.get("same_as") or not rec.get("class"):
            continue
        data = pt.item_part_data(rec, pfd)
        key = pt.equality_key(data)
        g = groups.setdefault(key, {"key": key, "class": data["class"], "data": data, "refs": [], "labels": []})
        g["refs"].append(ref)
        g["labels"].append(label_of(rec, parent, typ))
    out = list(groups.values())
    series: dict[str, list] = {}
    for g in out:
        g["count"] = len(g["refs"])
        g["name"] = default_name(g["data"])
        if (g["data"].get("attrs") or {}).get("size") is not None:
            series.setdefault(pt.equality_key(g["data"], ("size",)), []).append(g)
    for skey, members in series.items():
        if len(members) > 1:
            for g in members:
                g["series"] = skey
    cands = {}
    for g in out:
        if g["class"] not in cands:
            cands[g["class"]] = None
        g["groups"] = pt.group_candidates(cat, g["class"], g["data"])[:12]
    out.sort(key=lambda g: (g["class"], g.get("series", ""), g["name"]))
    return out


def add_part(cat: pt.Catalog, data: dict, parent: str, name: str) -> dict:
    nodes = cat.nodes()
    if parent and (parent not in nodes or nodes[parent].get("kind") != "group"):
        raise OpError("unknown_entry", _("{catalog} has no group {id}").format(catalog=cat.code, id=parent))
    above = cat.resolve(parent, nodes) if parent else {}
    rec = {"kind": "part", "name": name or default_name(data), **pt.own_of(data, above)}
    if parent:
        rec["parent"] = parent
    return _do(cat, cat.write, rec)


@op("part_from_item", "write", "Add to catalog: an object of the project becomes a part of the catalog, under a group you choose (parts_tree, or the "
                               "candidates of parts_from_project). What the group already gives is not written again; tag, name, service and process "
                               "values stay in the project.", group="parts",
    params={"catalog": {"type": "string"}, "item": {"type": "string", "description": "tag, or equipment/<i>/sub/<j> or typicals/<i>/tsub/<j>"},
            "parent": {"type": "string", "description": "the group it goes under"}, "name": {"type": "string", "description": "name of the part (default: class, type, size)"}},
    required=("item",))
def part_from_item(ws, p, preview):
    cat = _cat(ws, p, write=True)
    ref, rec, parent, typ = find_item(ws, p["item"])
    data = pt.item_part_data(rec, ws.data("pfd"))
    above = cat.resolve(p["parent"]) if p.get("parent") and cat.has(p["parent"]) else {}
    name = p.get("name") or default_name(data)
    changes = [_("{what} → new part '{name}' in {catalog}").format(what=label_of(rec, parent, typ), name=name, catalog=cat.code)]
    over = pt.conflicts(data, above)
    warn = [_("the part overrides what its group says: {list}").format(list="; ".join(over))] if over else []
    asked = _ask(ws, "part_from_item", p, preview, changes)
    if asked:
        return asked
    if preview:
        errs = cat.validate({"kind": "part", "name": name, **({"parent": p["parent"]} if p.get("parent") else {}), **pt.own_of(data, above)})
        if errs:
            raise OpError("invalid", "; ".join(errs))
        return {"changes": changes, "warnings": warn, "data": {"own": pt.own_of(data, above)}}
    out = add_part(cat, data, p.get("parent") or "", name)
    return {"changes": [changes[0] + f" ({out['id']})"], "warnings": warn, "data": {"code": out["id"], "catalog": cat.code, "item": ref}}


@op("parts_from_project", "read", "Proposals to build a catalog from this project: its objects not yet from a catalog, grouped when they are the same "
                                  "thing to buy (class, attributes, components, maker, model), with how many, their tags, a name and the groups of the "
                                  "catalog where each fits best; a series that differs only by size is marked.", group="parts",
    params={"catalog": {"type": "string"}})
def parts_from_project(ws, p, preview):
    cat = _cat(ws, p, write=True)
    rows = []
    for g in proposals(ws, cat):
        rows.append({"key": g["key"], "class": g["class"], "name": g["name"], "count": g["count"], "objects": g["labels"], "series": bool(g.get("series")),
                     "attrs": {k: pt.attr_text(v) for k, v in (g["data"].get("attrs") or {}).items()},
                     "groups": [{"id": c["id"], "path": c["path"], "common": c["common"], "differ": c["differ"]} for c in g["groups"][:5]]})
    return {"data": {"catalog": cat.code, "proposals": rows}}


@op("parts_from_project_add", "write", "Adds the proposals of parts_from_project that you choose: [{key, parent, name}] — one part each under its group; "
                                       "series=true with a list of keys of one series: a new group under parent with what they share and one part per size.",
    group="parts", params={"catalog": {"type": "string"}, "add": {"type": "array", "description": "[{key, parent, name}]"},
                           "series": {"type": "array", "description": "[{keys: [...], parent, name}] — name of the new group"}})
def parts_from_project_add(ws, p, preview):
    cat = _cat(ws, p, write=True)
    by_key = {g["key"]: g for g in proposals(ws, cat)}
    changes = []
    for a in p.get("add") or []:
        g = by_key.get(a.get("key"))
        if g is None:
            raise OpError("unknown_proposal", _("that proposal is not there any more (the project changed): read parts_from_project again"))
        changes.append(_("new part '{name}' ({n} object(s))").format(name=a.get("name") or g["name"], n=g["count"]))
    for s in p.get("series") or []:
        changes.append(_("new group '{name}' with {n} part(s), one per size").format(name=s.get("name", ""), n=len(s.get("keys") or [])))
    asked = _ask(ws, "parts_from_project_add", p, preview, changes)
    if asked or preview:
        return asked or {"changes": changes}
    made = []
    for a in p.get("add") or []:
        g = by_key[a["key"]]
        made.append(add_part(cat, g["data"], a.get("parent") or "", a.get("name") or g["name"])["id"])
    for s in p.get("series") or []:
        members = [by_key[k] for k in s.get("keys") or [] if k in by_key]
        if not members:
            continue
        made += add_series(cat, members, s.get("parent") or "", s.get("name") or "")
    return {"changes": changes, "data": {"codes": made}}


def add_series(cat: pt.Catalog, members: list[dict], parent: str, name: str) -> list[str]:
    """A group with what the members share (class, attributes equal in all, maker, components) and one part per member (its size)."""
    first = members[0]["data"]
    common = {"class": first["class"], "attrs": {}}
    for k, v in (first.get("attrs") or {}).items():
        if all(pt._same(pt.attr_value((m["data"].get("attrs") or {}).get(k)), pt.attr_value(v)) for m in members):
            common["attrs"][k] = v
    for k in ("maker", "behaviour", "components"):
        if first.get(k) is not None and all(pt._same(m["data"].get(k), first[k]) for m in members):
            common[k] = first[k]
    above = cat.resolve(parent) if parent else {}
    grp = pt.own_of(common, above)
    g = _do(cat, cat.write, {"kind": "group", "name": name or default_name({"class": first["class"], "attrs": {k: v for k, v in common["attrs"].items() if k != "size"}}),
                             **({"parent": parent} if parent else {}), **grp})
    out = [g["id"]]
    for m in members:
        out.append(add_part(cat, m["data"], g["id"], m["name"])["id"])
    return out


# ------------------------------------------------------------------------------------------------ 0.15.67: catalog → project
def part_copy(ws, ref: str) -> dict:
    """The copy of a part to keep in the project: from the catalog when it is reachable, else the copy the project has already."""
    cat_code, code = pt.split_ref(ref)
    if not cat_code or not code:
        raise OpError("bad_part", _("a part is written CATALOG:CODE, e.g. ACME:HV-0001 (operation parts_search)"))
    try:
        cat = pt.get_catalog(_cfg(ws), cat_code)
        copy = pt.project_copy(cat, code)
    except pt.PartsError:
        copy = next((x for x in ws.data("pfd").get("parts", []) or [] if x.get("catalog") == cat_code and x.get("code") == code), None)
        if copy is None:
            raise OpError("unknown_part", _("the part {ref} is not in a catalog this project can reach").format(ref=ref)) from None
    if copy.get("kind") != "part":
        raise OpError("not_a_part", _("{ref} is a {kind}: only a part becomes an object of the project").format(ref=ref, kind=copy.get("kind")))
    if copy.get("status") == "obsolete":
        ws.warnings.append(_("the part {ref} is obsolete in its catalog").format(ref=ref))
    return copy


def keep_copy(pfd: dict, copy: dict) -> None:
    """The copy into the section parts of the PFD model (one per catalog and code: a new copy replaces the old one)."""
    parts = [x for x in pfd.get("parts", []) or [] if not (x.get("catalog") == copy["catalog"] and x.get("code") == copy["code"])]
    parts.append(copy)
    pfd["parts"] = sorted(parts, key=lambda x: (x.get("catalog", ""), x.get("code", "")))


def link_record(ws, rec: dict, copy: dict, new: bool = False) -> list[str]:
    """An object of the PFD model takes the data of a part: its attributes (source vendor; the value it had before kept in part_was),
    the components the part has and the object has not (all of them for a new object), behaviour, maker / model. Tag, name, service,
    process values and connections stay. Returns the sentences of the change."""
    pfd = ws.data("pfd")
    if rec.get("class") and copy.get("class") and rec["class"] != copy["class"]:
        raise OpError("class_differs", _("the part {ref} is a {cls}, the object a {other}: a class does not change").format(
            ref=pt.part_ref(copy["catalog"], copy["code"]), cls=copy["class"], other=rec["class"]))
    keep_copy(pfd, copy)
    data = pt.item_from_part(copy)
    attrs = dict(rec.get("attrs") or {})
    was = dict(rec.get("part_was") or {})
    changed = []
    for k, v in data["attrs"].items():
        old = attrs.get(k)
        if old is not None and not pt._same(pt.attr_value(old), pt.attr_value(v)):
            was.setdefault(k, old)
            changed.append(f"{k}: {pt.attr_text(old)} → {pt.attr_text(v)}")
        attrs[k] = v
    rec["attrs"] = attrs
    if was:
        rec["part_was"] = was
    comps = list(rec.get("components") or [])
    have_roles = {c.get("role") for c in comps}
    names = {c.get("name") for c in comps}
    added = []
    for c in data.get("components") or []:
        if new and not comps:
            pass
        elif c.get("role") in have_roles:
            continue
        cc = dict(c)
        if cc.get("name") in names:
            pre = re.match(r"^[A-Z]+", cc["name"] or "N")
            n = 1
            while f"{pre[0] if pre else 'N'}{n}" in names:
                n += 1
            cc["name"] = f"{pre[0] if pre else 'N'}{n}"
        names.add(cc["name"])
        added.append(cc)
    if added:
        rec["components"] = comps + added
    if data.get("behaviour"):
        rec["behaviour"] = data["behaviour"]
    maker, model = copy.get("maker"), copy.get("model")
    if maker and model and "/" not in str(maker):
        models = pfd.setdefault("models", [])
        if not any(m.get("maker") == maker and m.get("model") == model for m in models):
            models.append({"maker": maker, "model": model, "description": copy.get("description") or copy.get("name") or ""})
        rec["model"] = f"{maker}/{model}"
    ref = pt.part_ref(copy["catalog"], copy["code"])
    rec["part"] = ref
    out = [_("from the catalog: {ref} {name}").format(ref=ref, name=copy.get("name", ""))]
    if changed:
        out.append(_("values taken from the part: {list}").format(list="; ".join(changed)))
    if added and not new:
        out.append(_("components added from the part: {list}").format(list=", ".join(f"{c['name']} {c.get('role', '')}" for c in added)))
    return out


@op("item_link_part", "write", "An object of the project becomes from the catalog: it takes the attributes of the part (what is bought; the values it "
                               "had are kept and shown), its missing components and behaviour; tag, name, service, process values and connections stay. "
                               "An object of a typical: for every instance.", group="parts",
    params={"item": {"type": "string", "description": "tag, or equipment/<i>/sub/<j>, typicals/<i>/tsub/<j>"}, "part": {"type": "string", "description": "CATALOG:CODE"}},
    required=("item", "part"))
def item_link_part(ws, p, preview):
    ref, rec, parent, typ = find_item(ws, p["item"])
    if rec.get("same_as"):
        raise OpError("same_as", _("{what} is a copy (same as): link its master, the copies follow it").format(what=label_of(rec, parent, typ)))
    copy = part_copy(ws, p["part"])
    work = rec if not preview else dict(rec)
    changes = [label_of(rec, parent, typ) + ": " + c for c in link_record(ws, work, copy)]
    if preview:
        return {"changes": changes}
    ws.save("pfd", _("{what} from the catalog ({ref})").format(what=label_of(rec, parent, typ), ref=p["part"]))
    ws.load("pfd")
    return {"changes": changes, "data": {"item": ref, "part": rec.get("part")}}


@op("item_unlink_part", "write", "The object is no longer from the catalog (it keeps the data it has). restore=true puts back the values it had before "
                                 "it took those of the part.", group="parts",
    params={"item": {"type": "string"}, "restore": {"type": "boolean"}}, required=("item",))
def item_unlink_part(ws, p, preview):
    ref, rec, parent, typ = find_item(ws, p["item"])
    if not rec.get("part"):
        raise OpError("not_linked", _("{what} is not from a catalog").format(what=label_of(rec, parent, typ)))
    changes = [_("{what}: no longer from {ref}").format(what=label_of(rec, parent, typ), ref=rec["part"])]
    if p.get("restore") and rec.get("part_was"):
        changes.append(_("values put back: {list}").format(list=", ".join(rec["part_was"])))
    if preview:
        return {"changes": changes}
    old = rec.pop("part")
    was = rec.pop("part_was", {}) or {}
    if p.get("restore"):
        attrs = dict(rec.get("attrs") or {})
        attrs.update(was)
        rec["attrs"] = attrs
    drop_unused_copies(ws.data("pfd"))
    ws.save("pfd", changes[0])
    ws.load("pfd")
    return {"changes": changes}


def with_line_data(ws, rec: dict, data: dict) -> dict:
    """An in-line object without size or rating of its own takes them from its line and pipe class (as the review of point 42 reads
    them), to compare with the parts."""
    tag = rec.get("tag")
    attrs = data.get("attrs") or {}
    if not tag or (attrs.get("size") not in (None, "") and attrs.get("rating") not in (None, "")):
        return data
    try:
        from .review import Plant
        sp = Plant(ws.db).spec()
    except Exception:          # noqa: BLE001 — no line data: compare with what the object has
        return data
    for ln in sp["lines"].get(tag, [])[:1]:
        pc = sp["classes"].get(ln.get("pipe_class") or "") or {}
        if attrs.get("size") in (None, "") and ln.get("dn"):
            attrs["size"] = [ln["dn"], "DN"]
        if attrs.get("rating") in (None, "") and pc.get("rating"):
            attrs["rating"] = pc["rating"]
    data["attrs"] = attrs
    return data


def apply_part_fix(ws, f: dict, choice: str) -> tuple[list, set]:
    """0.15.68: the corrections of a part (ops/fixes.py): part_changed update | keep, part_modified restore | unlink."""
    pfd = ws.data("pfd")
    cat_code, code = pt.split_ref(f["ref"])
    copy0 = next((c for c in pfd.get("parts", []) or [] if c.get("catalog") == cat_code and c.get("code") == code), None)
    if copy0 is None:
        raise OpError("unknown_part", _("the part {ref} is not in the section parts of the PFD model").format(ref=f["ref"]))
    if f["kind"] == "part_changed":
        if choice not in ("update", "keep"):
            raise OpError("bad_choice", _("choice: update or keep"))
        fresh = part_copy(ws, f["ref"])
        if choice == "keep":
            copy0["hash_kept"] = fresh["hash"]
            return [_("{ref}: the project keeps its data (the warning comes back when the part changes again)").format(ref=f["ref"])], {"pfd"}
        out = []
        for _r, rec, parent, typ in items_of(pfd):
            if rec.get("part") == f["ref"]:
                out += [label_of(rec, parent, typ) + ": " + c for c in link_record(ws, rec, fresh)]
        keep_copy(pfd, fresh)
        return out or [_("{ref}: the copy of the project updated").format(ref=f["ref"])], {"pfd"}
    if choice not in ("restore", "unlink"):
        raise OpError("bad_choice", _("choice: restore or unlink"))
    for _r, rec, parent, typ in items_of(pfd):
        if label_of(rec, parent, typ) == f["item"] and rec.get("part") == f["ref"]:
            if choice == "unlink":
                rec.pop("part", None)
                rec.pop("part_was", None)
                drop_unused_copies(pfd)
                return [_("{item}: no longer from {ref}").format(item=f["item"], ref=f["ref"])], {"pfd"}
            attrs = dict(rec.get("attrs") or {})
            for k in f.get("keys") or []:
                v = (copy0.get("attrs") or {}).get(k)
                if v is not None:
                    attrs[k] = [pt.attr_value(v), pt.attr_uom(v), "vendor", "confirmed"]
            rec["attrs"] = attrs
            return [_("{item}: {keys} back to the values of {ref}").format(item=f["item"], keys=", ".join(f.get("keys") or []), ref=f["ref"])], {"pfd"}
    raise OpError("unknown_item", _("'{tag}' is not the tag of an object of the PFD model").format(tag=f["item"]))


def drop_unused_copies(pfd: dict) -> None:
    """The copies of the section parts that no object names any more go away (the copies of equipment instances follow their typical)."""
    used = {r.get("part") for _r, r, _p, _t in items_of(pfd) if r.get("part")}
    keep = [x for x in pfd.get("parts", []) or [] if pt.part_ref(x.get("catalog", ""), x.get("code", "")) in used]
    if keep:
        pfd["parts"] = keep
    else:
        pfd.pop("parts", None)


# ------------------------------------------------------------------------------------------------ 0.15.68: Match to catalog
def _rejected(pfd: dict) -> dict:
    return {(r.get("item"), r.get("part")): r.get("hash") for r in pfd.get("parts_rejected", []) or [] if isinstance(r, dict)}


def match_rows(ws, show_rejected: bool = False, limit: int = 0) -> list[dict]:
    """For each object not from a catalog (once per object of a typical, a same_as copy follows its master): the best part of the
    catalogs this project uses and the outcome — sure, probable, conflict, none; the other candidates."""
    pfd = ws.data("pfd")
    cats = pt.active_catalogs(_cfg(ws))
    if not cats:
        return []
    rej = _rejected(pfd)
    out = []
    for ref, rec, parent, typ in items_of(pfd):
        if rec.get("part") or rec.get("same_as") or not rec.get("class"):
            continue
        data = with_line_data(ws, rec, pt.item_part_data(rec, pfd))
        cands = pt.candidates(cats, data, 0)
        label = label_of(rec, parent, typ)
        kept = []
        for c in cands:
            pref = pt.part_ref(c["catalog"], c["part"]["id"])
            h = rej.get((label, pref))
            if h is not None and h == c["part"]["hash"] and not show_rejected:
                continue
            c["rejected"] = h is not None and h == c["part"]["hash"]
            kept.append(c)
        best = kept[0] if kept and kept[0]["match"]["outcome"] != "none" else None
        sure = [c for c in kept if c["match"]["outcome"] == "sure"]
        outcome = best["match"]["outcome"] if best else "none"
        if outcome == "sure" and len(sure) > 1:
            outcome = "probable"                                 # more than one sure: a person chooses
        out.append({"ref": ref, "label": label, "class": data["class"], "typical": typ, "outcome": outcome,
                    "part": pt.part_ref(best["catalog"], best["part"]["id"]) if best else "", "part_name": best["part"].get("name", "") if best else "",
                    "match": best["match"] if best else None, "others": len(kept) - 1 if kept else 0,
                    "rejected": bool(best and best.get("rejected"))})
    order = {"sure": 0, "probable": 1, "conflict": 2, "none": 3}
    out.sort(key=lambda r: (order[r["outcome"]], r["class"], r["label"]))
    return out[:limit] if limit else out


@op("parts_match", "read", "Match to catalog: for every object of the project not yet from a catalog, the best part of the catalogs it uses and the "
                           "outcome — sure (every matching key equal, or maker and model), probable, conflict (the part is less than the object asks: "
                           "never accepted in bulk), none — with what is equal, different, not said. A rejected proposal does not come back unless the "
                           "part changes.", group="parts",
    params={"outcome": {"type": "string", "description": "only sure | probable | conflict | none"}, "show_rejected": {"type": "boolean"}})
def parts_match(ws, p, preview):
    rows = match_rows(ws, bool(p.get("show_rejected")))
    if p.get("outcome"):
        rows = [r for r in rows if r["outcome"] == p["outcome"]]
    counts = {}
    for r in match_rows(ws):
        counts[r["outcome"]] = counts.get(r["outcome"], 0) + 1
    return {"data": {"counts": counts, "rows": rows}}


@op("parts_match_accept", "write", "Accept proposals of parts_match: each object takes its part (as item_link_part). all_sure=true: every 'sure' one. A "
                                   "conflict only one by one, with force=true and the reason the user gave.", group="parts",
    params={"items": {"type": "array", "description": "[{item, part}] — item as parts_match gives it (ref), part CATALOG:CODE"},
            "all_sure": {"type": "boolean"}, "force": {"type": "boolean"}, "reason": {"type": "string"}})
def parts_match_accept(ws, p, preview):
    rows = {r["ref"]: r for r in match_rows(ws)}
    todo = list(p.get("items") or [])
    if p.get("all_sure"):
        todo += [{"item": r["ref"], "part": r["part"]} for r in rows.values() if r["outcome"] == "sure"]
    if not todo:
        raise OpError("nothing", _("nothing to accept"))
    changes = []
    pfd = ws.data("pfd")
    for t in todo:
        ref, rec, parent, typ = find_item(ws, t.get("item", ""))
        copy = part_copy(ws, t.get("part", ""))
        cat = next((c for c in pt.catalogs(_cfg(ws)) if c.code == copy["catalog"]), None)
        m = pt.match(cat, with_line_data(ws, rec, pt.item_part_data(rec, pfd)), copy)
        if m["outcome"] == "conflict":
            if p.get("all_sure") and not p.get("items"):
                continue
            if not p.get("force") or not str(p.get("reason") or "").strip():
                raise OpError("conflict", _("{what} ← {ref}: the part is less than the object asks ({keys}) — accepted only one by one, with force and the reason")
                              .format(what=label_of(rec, parent, typ), ref=t["part"], keys=", ".join(m["conflicts"])))
            changes.append(_("{what}: accepted although {keys} (reason: {reason})").format(what=label_of(rec, parent, typ), keys=", ".join(m["conflicts"]), reason=p["reason"]))
        changes += [label_of(rec, parent, typ) + ": " + c for c in link_record(ws, rec, copy)]
    if preview:
        return {"changes": changes}
    ws.save("pfd", _("match to catalog: {n} object(s)").format(n=len(todo)))
    ws.load("pfd")
    return {"changes": changes, "data": {"accepted": len(todo)}}


@op("parts_match_reject", "write", "Reject a proposal of parts_match: it does not come back unless the part changes in its catalog.", group="parts",
    params={"item": {"type": "string"}, "part": {"type": "string"}}, required=("item", "part"))
def parts_match_reject(ws, p, preview):
    ref, rec, parent, typ = find_item(ws, p["item"])
    copy = part_copy(ws, p["part"])
    label = label_of(rec, parent, typ)
    changes = [_("{what}: {ref} rejected").format(what=label, ref=p["part"])]
    if preview:
        return {"changes": changes}
    pfd = ws.data("pfd")
    rows = [r for r in pfd.get("parts_rejected", []) or [] if not (r.get("item") == label and r.get("part") == p["part"])]
    rows.append({"item": label, "part": p["part"], "hash": copy.get("hash")})
    pfd["parts_rejected"] = rows
    ws.save("pfd", changes[0])
    ws.load("pfd")
    return {"changes": changes}
