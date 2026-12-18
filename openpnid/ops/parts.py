"""0.15.66 (point 60) — the operations of the parts catalog (group 'parts'): read it, build it, keep its suppliers and fields.

A catalog is shared between projects: what an AI writes in it is never carried out at once, it becomes a request that a person
approves (page Requests, or openpnid approve <n>) — like a deletion in a project. A preview is always allowed. An AI never invents
prices, supplier codes, minimum order quantities or stock codes: it writes them only when the user gives them or a document the user
named says them (the guide repeats it).
"""

from __future__ import annotations

import json

from .. import parts as pt
from ..i18n import _
from .core import OpError, op

CATALOG = {"type": "string", "description": "code of the catalog (operation parts_catalogs); default: the one to write to"}
ENTRY = {"type": "string", "description": "code of a group, part or spare of the catalog (G-0003, XV-0012, SP-0001)"}
ATTRS = {"type": "object", "description": "{key: value | [value, uom]} — the keys of the class (operation class_info)"}
FIELDS = {"type": "object", "description": "{key: value} — the fields of the user of the catalog (operation parts_fields)"}
SUPPLIERS = {"type": "array", "description": "[{supplier, supplier_code, moq, lead_time_weeks, preferred}] — supplier = a code of the register (parts_suppliers)"}
SPARES = {"type": "array", "description": "[{spare: SP-0001, qty: 1, kind: commissioning | 2 years | capital, recommended: true}]"}
COMMON = {"name": {"type": "string"}, "description": {"type": "string"}, "attrs": ATTRS, "fields": FIELDS, "suppliers": SUPPLIERS,
          "maker": {"type": "string"}, "model": {"type": "string"}, "purchase_description": {"type": "string"},
          "unit": {"type": "string", "description": "unit of purchase: pc (default), m, kg, set…"}, "notes": {"type": "string"},
          "behaviour": {"type": "string"}, "components": {"type": "array", "description": "as in the PFD model: [{name, kind, role, …}]"},
          "price": {"type": "number", "description": "only when the user gave it or a document says it"}, "currency": {"type": "string"},
          "price_date": {"type": "string", "description": "YYYY-MM-DD"}, "price_supplier": {"type": "string"},
          "stock_code": {"type": "string", "description": "the code of the customer's warehouse, only when given"}}


def _cfg(ws) -> dict:
    try:
        return json.loads((ws.root / "project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _cat(ws, p, write: bool = False) -> pt.Catalog:
    try:
        return pt.get_catalog(_cfg(ws), p.get("catalog") or None, write=write)
    except pt.PartsError as e:
        raise OpError(e.code, e.message) from None


def _ask(ws, name: str, p: dict, preview: bool, changes: list[str]) -> dict | None:
    """An AI working alone writes nothing in a catalog: its write becomes a request a person approves (the catalog is shared)."""
    if preview or not ws.actor.restricted:
        return None
    from . import requests as rq
    req = rq.add(ws.root, name, p, ws.actor.name, changes)
    return {"changes": [], "data": {"needs_approval": True, "request": req["id"], "would": changes},
            "warnings": [_("Nothing was changed. The parts catalog is shared between projects, so a person has to approve this: request {n} is "
                           "waiting (the page Requests of the dashboard, or: openpnid approve {n}). Tell the user what it does and why.").format(n=req["id"])]}


def _do(cat: pt.Catalog, fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except pt.PartsError as e:
        raise OpError(e.code, e.message) from None


def _brief(r: dict) -> dict:
    sup = r.get("suppliers") or []
    pref = next((s for s in sup if s.get("preferred")), sup[0] if sup else None)
    return {"code": r["id"], "kind": r.get("kind"), "name": r.get("name", ""), "description": r.get("description", ""), "class": r.get("class", ""),
            "path": " › ".join(r.get("path", [])), "maker": r.get("maker", ""), "model": r.get("model", ""), "stock_code": r.get("stock_code", ""),
            "supplier": (pref or {}).get("supplier", ""), "price": r.get("price"), "currency": r.get("currency", ""), "price_date": r.get("price_date", ""),
            "status": r.get("status", "active"), "attrs": {k: pt.attr_text(v) for k, v in (r.get("attrs") or {}).items()}}


def _record(p: dict, keys) -> dict:
    return {k: p[k] for k in keys if k in p and p[k] is not None}


def _write(ws, name, p, preview, cat: pt.Catalog, rec: dict, what: str) -> dict:
    """Validate, ask (an AI), write; the same sentences in the three cases."""
    nodes = cat.nodes()
    errs = cat.validate(rec, nodes) if not rec.get("id") else cat.validate({**nodes.get(rec["id"], {}), **rec}, nodes)
    if errs:
        raise OpError("invalid", "; ".join(errs))
    changes = [what]
    asked = _ask(ws, name, p, preview, changes)
    if asked:
        return asked
    if preview:
        return {"changes": changes, "data": {"preview": True}}
    out = _do(cat, cat.write, rec)
    return {"changes": [what.replace("…", out["id"])], "data": {"code": out["id"], "catalog": cat.code}}


# ------------------------------------------------------------------------------------------------------------- reading
@op("parts_catalogs", "read", "The parts catalogs found (the library folders of Settings › parts catalogs), which ones this project uses and the one "
                              "it writes to. A catalog is shared between projects: a skid builder's own valves, motors, instruments with their codes, "
                              "suppliers and prices.", group="parts")
def parts_catalogs(ws, p, preview):
    cfg = _cfg(ws)
    sett = pt.project_settings(cfg)
    act = {c.code for c in pt.active_catalogs(cfg)}
    rows = []
    for c in pt.catalogs(cfg):
        nodes = c.nodes()
        rows.append({"code": c.code, "name": c.name, "folder": c.folder.as_posix(), "currency": c.currency, "active": c.code in act,
                     "write_to": c.code == sett["write_to"], "groups": sum(1 for n in nodes.values() if n.get("kind") == "group"),
                     "parts": sum(1 for n in nodes.values() if n.get("kind") == "part"), "spares": sum(1 for n in nodes.values() if n.get("kind") == "spare"),
                     "problems": list(c.problems)})
    return {"data": {"catalogs": rows, "roots": [r.as_posix() for r in pt.catalog_roots(cfg)]}}


@op("parts_tree", "read", "The tree of a parts catalog: groups (what parts have in common: class, attributes, suppliers) and, under them, the parts "
                          "(the codes that are bought) and spares, with the number of parts under every group.", group="parts",
    params={"catalog": CATALOG, "show_obsolete": {"type": "boolean"}})
def parts_tree(ws, p, preview):
    cat = _cat(ws, p)
    return {"data": {"catalog": cat.code, "tree": cat.tree(show_obsolete=p.get("show_obsolete", True))}}


@op("parts_search", "read", "Find parts in the catalogs this project uses: words in code, name, description, maker, model, stock code, supplier "
                            "codes and attribute values; filters by class, category, supplier, status, group. Search before creating a part.", group="parts",
    params={"text": {"type": "string"}, "catalog": {"type": "string", "description": "only this catalog"}, "class": {"type": "string"},
            "category": {"type": "string", "description": "valves, machines, instruments… (the class tree)"}, "supplier": {"type": "string"},
            "status": {"type": "string", "description": "active | obsolete"}, "under": {"type": "string", "description": "only under this group"},
            "spares": {"type": "boolean", "description": "spares too (default: parts only)"}, "limit": {"type": "integer"}})
def parts_search(ws, p, preview):
    cfg = _cfg(ws)
    cats = [_cat(ws, p)] if p.get("catalog") else pt.active_catalogs(cfg)
    kinds = ("part", "spare") if p.get("spares") else ("part",)
    out = []
    for c in cats:
        for r in c.search(p.get("text", ""), p.get("class", ""), p.get("category", ""), p.get("status", ""), p.get("supplier", ""), p.get("under", ""), kinds):
            out.append({"catalog": c.code, **_brief(r)})
    lim = int(p.get("limit") or 200)
    return {"data": {"found": len(out), "parts": out[:lim]}}


@op("part_show", "read", "One entry of a catalog resolved: every field with what it inherits from the groups above, and `origin` = which level wrote "
                         "each field (attrs.dn: XV-0012 written here; attrs.material: G-0004 inherited). Its hash changes when the part or a "
                         "group above changes.", group="parts", params={"catalog": CATALOG, "code": ENTRY}, required=("code",))
def part_show(ws, p, preview):
    cat = _cat(ws, p)
    r = _do(cat, cat.resolve, p["code"].strip())
    r["children"] = [c["id"] for c in cat.children(r["id"])] if r.get("kind") == "group" else []
    r["parts_affected"] = cat.affected(r["id"])
    if r.get("price") is not None:
        r["price_old"] = pt.price_is_old(r.get("price_date", ""), pt.project_settings(_cfg(ws))["price_max_age_months"])
    return {"data": r}


@op("parts_suppliers", "read", "The register of the suppliers of a catalog, and for one supplier the parts it sells (its code, minimum order quantity, "
                               "lead time).", group="parts", params={"catalog": CATALOG, "supplier": {"type": "string"}})
def parts_suppliers(ws, p, preview):
    cat = _cat(ws, p)
    if p.get("supplier"):
        s = cat.supplier(p["supplier"])
        if s is None:
            raise OpError("unknown_supplier", _("{catalog} has no supplier {code}").format(catalog=cat.code, code=p["supplier"]))
        rows = [{**_brief(x["part"]), "row": x["row"]} for x in cat.supplier_parts(p["supplier"])]
        return {"data": {"supplier": s, "parts": rows}}
    return {"data": {"suppliers": cat.suppliers()}}


@op("parts_fields", "read", "The fields the user added to a catalog (warranty, stock place…: key, label, type, level, technical or commercial) and the "
                            "matching keys of the classes.", group="parts", params={"catalog": CATALOG})
def parts_fields(ws, p, preview):
    cat = _cat(ws, p)
    return {"data": {"fields": cat.fields(), "match_keys": cat.meta.get("match_keys") or {}}}


# ------------------------------------------------------------------------------------------------------------- writing
@op("catalog_add", "write", "A new, empty parts catalog in a folder (a folder of the library: Settings › parts catalogs, or the default one).", group="parts",
    params={"code": {"type": "string", "description": "short code, e.g. ACME"}, "name": {"type": "string"}, "currency": {"type": "string"},
            "folder": {"type": "string", "description": "default: <data folder>/parts/<code>"}}, required=("code",))
def catalog_add(ws, p, preview):
    from pathlib import Path
    cfg = _cfg(ws)
    code = p["code"].strip()
    if any(c.code == code for c in pt.catalogs(cfg)):
        raise OpError("exists", _("there is a parts catalog {code} already").format(code=code))
    folder = Path(p["folder"]).expanduser() if p.get("folder") else pt.catalog_roots(cfg)[0] / code
    changes = [_("new parts catalog {code} in {folder}").format(code=code, folder=folder.as_posix())]
    asked = _ask(ws, "catalog_add", p, preview, changes)
    if asked or preview:
        return asked or {"changes": changes}
    c = _do(None, pt.create_catalog, folder, code, p.get("name", ""), p.get("currency") or "EUR", ws.actor.name)
    return {"changes": changes, "data": {"catalog": c.code, "folder": c.folder.as_posix()}}


@op("node_add", "write", "A group of a catalog: what the parts under it have in common (class, attributes, suppliers, fields). The class is fixed "
                         "by the first group that writes it. Write a value common to a whole series on its group, not on every part.", group="parts",
    params={"catalog": CATALOG, "parent": {"type": "string", "description": "the group above (none: a top group)"},
            "class": {"type": "string"}, **COMMON}, required=("name",))
def node_add(ws, p, preview):
    cat = _cat(ws, p, write=True)
    rec = {"kind": "group", **_record(p, ("parent", "class", *COMMON))}
    return _write(ws, "node_add", p, preview, cat, rec, _("new group '{name}' in {catalog}").format(name=p["name"], catalog=cat.code))


@op("part_add", "write", "A part (a code that is bought) or a spare under a group of a catalog: it inherits what the group says and writes only what "
                         "is its own (DN, order code, weight…). The catalog gives the code (<CLASS>-<NNNN>, SP-<NNNN>). Search first (parts_search): "
                         "never the same part twice.", group="parts",
    params={"catalog": CATALOG, "parent": {"type": "string", "description": "the group it goes under"}, "kind": {"type": "string", "description": "part (default) | spare"},
            "class": {"type": "string", "description": "when no group above fixes it"},
            "spares": SPARES, **COMMON})
def part_add(ws, p, preview):
    cat = _cat(ws, p, write=True)
    kind = (p.get("kind") or "part").strip().lower()
    if kind not in ("part", "spare"):
        raise OpError("bad_option", _("kind: part or spare"))
    rec = {"kind": kind, **_record(p, ("parent", "class", "spares", *COMMON))}
    label = p.get("name") or p.get("description") or "…"
    return _write(ws, "part_add", p, preview, cat, rec, _("new {kind} '{name}' in {catalog} (code …)").format(kind=kind, name=label, catalog=cat.code))


@op("part_edit", "write", "Change an entry of a catalog (group, part or spare). Attributes and fields are written key by key (null takes the key away: "
                          "the value is inherited again); suppliers and spares replace the rows written on this entry. Changing a group changes every "
                          "part under it: part_show says how many (parts_affected).", group="parts",
    params={"catalog": CATALOG, "code": ENTRY, "parent": {"type": "string"}, "class": {"type": "string"}, "spares": SPARES,
            "status": {"type": "string", "description": "active | obsolete"}, **COMMON}, required=("code",))
def part_edit(ws, p, preview):
    cat = _cat(ws, p, write=True)
    cur = dict(_do(cat, cat.node, p["code"].strip()))
    for k in ("attrs", "fields"):
        if k in p:
            d = dict(cur.get(k) or {})
            for key, val in (p[k] or {}).items():
                if val is None:
                    d.pop(key, None)
                else:
                    d[key] = val
            cur[k] = d
    for k in ("parent", "class", "spares", "status", *COMMON):
        if k in p and k not in ("attrs", "fields"):
            if p[k] in (None, ""):
                cur.pop(k, None)
            else:
                cur[k] = p[k]
    n = cat.affected(cur["id"])
    what = _("{code} changed").format(code=cur["id"])
    if cur.get("kind") == "group" and n:
        what = _("{code} changed — {n} part(s) under it change with it").format(code=cur["id"], n=n)
    return _write(ws, "part_edit", p, preview, cat, cur, what)


@op("part_duplicate", "write", "Duplicate as…: a sister of a part in the same group with a new code, its own fields copied and `changes` written over "
                               "them — the next size of a series in one call (changes={attrs: {dn: 50}, name: '…'}). The stock code is not copied.",
    group="parts", params={"catalog": CATALOG, "code": ENTRY, "changes": {"type": "object"}}, required=("code",))
def part_duplicate(ws, p, preview):
    cat = _cat(ws, p, write=True)
    src = _do(cat, cat.node, p["code"].strip())
    changes = [_("copy of {code} in the same group").format(code=src["id"])]
    asked = _ask(ws, "part_duplicate", p, preview, changes)
    if asked:
        return asked
    if preview:
        rec = {k: v for k, v in src.items() if k not in ("id", "stock_code", "updated")}
        rec.update(p.get("changes") or {})
        errs = cat.validate(rec)
        if errs:
            raise OpError("invalid", "; ".join(errs))
        return {"changes": changes}
    out = _do(cat, cat.duplicate, src["id"], p.get("changes") or {})
    return {"changes": [_("{new}: copy of {code}").format(new=out["id"], code=src["id"])], "data": {"code": out["id"]}}


@op("part_obsolete", "write", "Mark an entry obsolete (a whole branch when it is a group): it stays in the catalog and in the projects that use it, "
                              "it is not proposed any more. active=true makes it active again.", group="parts",
    params={"catalog": CATALOG, "code": ENTRY, "active": {"type": "boolean"}}, required=("code",))
def part_obsolete(ws, p, preview):
    cat = _cat(ws, p, write=True)
    n = dict(_do(cat, cat.node, p["code"].strip()))
    st = "active" if p.get("active") else "obsolete"
    n["status"] = st
    return _write(ws, "part_obsolete", p, preview, cat, n, _("{code}: {status}").format(code=n["id"], status=st))


@op("part_delete", "destructive", "An entry of a catalog to its trash (restorable with part_restore). A group with entries under it is not deleted "
                                  "(obsolete the branch instead); a spare listed by a part neither.", group="parts",
    params={"catalog": CATALOG, "code": ENTRY}, required=("code",))
def part_delete(ws, p, preview):
    cat = _cat(ws, p, write=True)
    code = p["code"].strip()
    n = _do(cat, cat.node, code)
    if cat.children(code):
        raise OpError("has_children", _("{id} has entries under it: delete them first, or make the whole branch obsolete").format(id=code))
    changes = [_("{code} '{name}' to the trash of {catalog}").format(code=code, name=n.get("name", ""), catalog=cat.code)]
    if preview:
        return {"changes": changes}
    _do(cat, cat.delete, code)
    return {"changes": changes}


@op("part_restore", "write", "Back from the trash of a catalog.", group="parts", params={"catalog": CATALOG, "code": ENTRY}, required=("code",))
def part_restore(ws, p, preview):
    cat = _cat(ws, p, write=True)
    code = p["code"].strip()
    if code not in cat.trashed():
        raise OpError("not_in_trash", _("{id} is not in the trash of {catalog}").format(id=code, catalog=cat.code))
    changes = [_("{code} restored").format(code=code)]
    asked = _ask(ws, "part_restore", p, preview, changes)
    if asked or preview:
        return asked or {"changes": changes}
    _do(cat, cat.restore, code)
    return {"changes": changes}


@op("supplier_add", "write", "A supplier in the register of a catalog (or its data changed: the code is the key).", group="parts",
    params={"catalog": CATALOG, "code": {"type": "string"}, "name": {"type": "string"}, "contact": {"type": "string"}, "email": {"type": "string"},
            "phone": {"type": "string"}, "website": {"type": "string"}, "currency": {"type": "string"}, "notes": {"type": "string"}}, required=("code", "name"))
def supplier_add(ws, p, preview):
    cat = _cat(ws, p, write=True)
    changes = [_("supplier {code} '{name}' in {catalog}").format(code=p["code"], name=p["name"], catalog=cat.code)]
    asked = _ask(ws, "supplier_add", p, preview, changes)
    if asked or preview:
        return asked or {"changes": changes}
    s = _do(cat, cat.supplier_save, {k: v for k, v in p.items() if k != "catalog"})
    return {"changes": changes, "data": s}


@op("part_supplier_set", "write", "One supplier row of an entry (a group: for every part under it): the supplier's own code, minimum order quantity, "
                                  "lead time, preferred. remove=true takes the row away.", group="parts",
    params={"catalog": CATALOG, "code": ENTRY, "supplier": {"type": "string"}, "supplier_code": {"type": "string"}, "moq": {"type": "number"},
            "lead_time_weeks": {"type": "number"}, "preferred": {"type": "boolean"}, "remove": {"type": "boolean"}}, required=("code", "supplier"))
def part_supplier_set(ws, p, preview):
    cat = _cat(ws, p, write=True)
    n = dict(_do(cat, cat.node, p["code"].strip()))
    rows = [r for r in n.get("suppliers") or [] if r.get("supplier") != p["supplier"]]
    if not p.get("remove"):
        row = dict(next((r for r in n.get("suppliers") or [] if r.get("supplier") == p["supplier"]), {}))
        row["supplier"] = p["supplier"]
        for k in ("supplier_code", "moq", "lead_time_weeks", "preferred"):
            if k in p:
                row[k] = p[k]
        if row.get("preferred"):
            for r in rows:
                r.pop("preferred", None)
        rows.append(row)
    n["suppliers"] = rows
    what = (_("{code}: supplier {supplier} taken away") if p.get("remove") else _("{code}: supplier {supplier}")).format(code=n["id"], supplier=p["supplier"])
    return _write(ws, "part_supplier_set", p, preview, cat, n, what)


@op("spare_link", "write", "A spare of a part (or of a group: every part under it): quantity per installed piece and kind (commissioning, 2 years, "
                           "capital). remove=true takes it away.", group="parts",
    params={"catalog": CATALOG, "code": ENTRY, "spare": {"type": "string"}, "qty": {"type": "number"}, "kind": {"type": "string"},
            "recommended": {"type": "boolean"}, "remove": {"type": "boolean"}}, required=("code", "spare"))
def spare_link(ws, p, preview):
    cat = _cat(ws, p, write=True)
    n = dict(_do(cat, cat.node, p["code"].strip()))
    rows = [r for r in n.get("spares") or [] if r.get("spare") != p["spare"]]
    if not p.get("remove"):
        rows.append({"spare": p["spare"], "qty": p.get("qty", 1), **({"kind": p["kind"]} if p.get("kind") else {}),
                     **({"recommended": bool(p["recommended"])} if "recommended" in p else {})})
    n["spares"] = rows
    what = _("{code}: spare {spare}").format(code=n["id"], spare=p["spare"])
    return _write(ws, "spare_link", p, preview, cat, n, what)


@op("field_add", "write", "A field of the user in a catalog (warranty_years, storage_place…): type text | number | uom | choice | date | bool, level any "
                          "| part, technical (goes in the datasheet) or commercial.", group="parts",
    params={"catalog": CATALOG, "key": {"type": "string"}, "label": {"type": "string"}, "type": {"type": "string"}, "level": {"type": "string"},
            "group": {"type": "string", "description": "technical | commercial"}, "options": {"type": "string", "description": "choice: a | b | c"},
            "quantity": {"type": "string", "description": "uom: the quantity (pressure, length…)"}}, required=("key",))
def field_add(ws, p, preview):
    cat = _cat(ws, p, write=True)
    changes = [_("field {key} in {catalog}").format(key=p["key"], catalog=cat.code)]
    asked = _ask(ws, "field_add", p, preview, changes)
    if asked or preview:
        return asked or {"changes": changes}
    f = _do(cat, cat.field_save, {k: v for k, v in p.items() if k != "catalog"})
    return {"changes": changes, "data": f}


@op("match_keys_set", "write", "The attributes that say an object of a class is the same thing as a part of the catalog (used to match a project to "
                               "the catalog). An empty list goes back to the keys of the program.", group="parts",
    params={"catalog": CATALOG, "class": {"type": "string"}, "keys": {"type": "array"}}, required=("class",))
def match_keys_set(ws, p, preview):
    cat = _cat(ws, p, write=True)
    cls = p["class"].strip().upper()
    changes = [_("matching keys of {cls}: {keys}").format(cls=cls, keys=", ".join(p.get("keys") or []) or _("those of the program"))]
    asked = _ask(ws, "match_keys_set", p, preview, changes)
    if asked or preview:
        return asked or {"changes": changes}
    _do(cat, cat.match_keys_save, cls, list(p.get("keys") or []))
    return {"changes": changes}


@op("parts_start_class", "write", "Start from the class tree: the groups category › family › class of a class (made when missing), so a series of "
                                  "parts has its place.", group="parts", params={"catalog": CATALOG, "class": {"type": "string"}}, required=("class",))
def parts_start_class(ws, p, preview):
    cat = _cat(ws, p, write=True)
    cls = p["class"].strip().upper()
    changes = [_("groups of the class {cls} in {catalog}").format(cls=cls, catalog=cat.code)]
    asked = _ask(ws, "parts_start_class", p, preview, changes)
    if asked or preview:
        return asked or {"changes": changes}
    g = _do(cat, cat.start_from_class, cls)
    return {"changes": changes, "data": {"code": g["id"]}}


# ------------------------------------------------------------------------------------------------------------- 0.15.69: ODS
def export_path(ws_root, cat: pt.Catalog, cfg: dict):
    from pathlib import Path
    lists = (cfg.get("paths") or {}).get("lists", "04_lists")
    return Path(ws_root) / lists / "parts" / f"{cat.code}_parts.ods"


@op("parts_export", "read", "The catalog as a spreadsheet (ODS) in the project folder 04_lists/parts: an index, a sheet per top group, the supplier rows; "
                            "grey = inherited. It changes nothing in the catalog.", group="parts", params={"catalog": CATALOG})
def parts_export(ws, p, preview):
    from .. import parts_ods
    cat = _cat(ws, p)
    path = export_path(ws.root, cat, _cfg(ws))
    parts_ods.export(cat, path)                 # a read operation (preview is always on): the file is an output, the catalog is not touched
    return {"data": {"file": path.relative_to(ws.root).as_posix()}}


@op("parts_import", "write", "The changes of a spreadsheet exported by parts_export back into the catalog: description, purchase description, unit, notes, "
                             "stock code, price, currency, price date, price from, the fields of the user, the supplier rows; a new part only from a "
                             "row with create = yes and a parent group. preview=true lists every difference first.", group="parts",
    params={"catalog": CATALOG, "file": {"type": "string", "description": "path of the .ods (relative to the project, or absolute)"}}, required=("file",))
def parts_import(ws, p, preview):
    from pathlib import Path
    from .. import parts_ods
    cat = _cat(ws, p, write=True)
    f = Path(p["file"]).expanduser()
    f = f if f.is_absolute() else ws.root / f
    if not f.is_file():
        raise OpError("no_file", _("there is no file {path}").format(path=f))
    found = parts_ods.read_changes(cat, f)
    changes = [f"{c['code']} {c['field']}: {c['before'] if c['before'] not in (None, '') else '—'} → {c['after'] if c['after'] not in (None, '') else '—'}" for c in found["changes"]]
    changes += [_("new {kind} '{name}' under {parent}").format(kind=r.get("kind", "part"), name=r["name"], parent=r["parent"]) for r in found["new"]]
    if found["problems"]:
        raise OpError("invalid", "; ".join(found["problems"]), {"changes": changes})
    if not changes:
        return {"changes": [], "warnings": [_("the file says nothing different from the catalog")]}
    asked = _ask(ws, "parts_import", p, preview, changes)
    if asked or preview:
        return asked or {"changes": changes}
    done = _do(cat, parts_ods.apply_changes, cat, found)
    return {"changes": changes, "data": {"codes": done}}
