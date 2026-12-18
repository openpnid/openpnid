"""0.15.89 (point 52 of the list) — the roles of the components on three levels (standard, the user's library, the project): read
them with their origin, write a difference in the library or in the project, take it back (back to the level below). See
role_catalog.py. A role is never renamed: a synonym is added instead."""

from __future__ import annotations

import json

from .. import role_catalog as rc
from ..db import catalog_rules, norm_role
from ..i18n import _
from .core import OpError, op

KINDS = ("nozzle", "shaft", "signal", "electrical", "internal", "spare_part", "other")


def _cfg(ws) -> dict:
    try:
        return json.loads((ws.root / "project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _base(cat: dict, cls: str) -> str:
    return (cat.get("alias") or {}).get(cls, cls)


def class_rows(cat: dict, cls: str, variant: str = "") -> list[dict]:
    """The roles a class (or one of its variants) offers, with their level R/D/O, multiple and the level they come from."""
    rules = (cat.get("variants", {}).get(_base(cat, cls)) or {}).get(variant) if variant else catalog_rules(cat, cls)
    roles = cat.get("roles") or {}
    out = []
    for r in rules or []:
        code = r.get("role")
        spec = roles.get(code) or {}
        out.append({"role": code, "name": spec.get("name", code), "kind": spec.get("kind", ""), "direction": spec.get("direction", ""),
                    "level": r.get("level", "O"), "multiple": bool(r.get("multiple")), "description": spec.get("description", ""),
                    "synonyms": list(spec.get("synonyms") or []), "origin": rc.origin_of_rule(cat, cls, variant or None, code),
                    "role_origin": rc.origin_of_role(cat, code)})
    return out


def switched_off(cat: dict, cls: str, variant: str = "") -> list[dict]:
    key = f"{_base(cat, cls)}|{variant or ''}"
    return [{"role": r, "origin": o.split(":")[0]} for r, o in sorted(((cat.get("_origins") or {}).get("rules", {}).get(key) or {}).items())
            if str(o).endswith(":off")]


@op("roles", "read", "0.15.89: the roles of the components on three levels — standard (the program), the user's library (a folder of the Settings) "
                     "and the project: with a class, the roles it offers (level R required / D default / O optional, multiple) and where each one "
                     "comes from; without, every role. Also the files of the levels and what they write that cannot be applied.", group="read",
    params={"class": {"type": "string", "description": "a class code (TK); optional"},
            "variant": {"type": "string", "description": "a variant of the class (jacketed); optional"}})
def roles(ws, p, preview):
    cat = ws.db.ccat or {}
    files = rc.level_files(ws.root, _cfg(ws))
    out = {"levels": {k: (v.as_posix() if v else None) for k, v in files.items()}, "problems": list(cat.get("_problems") or [])}
    cls = (p.get("class") or "").strip().upper()
    if cls:
        if not ws.db.class_known(cls):
            raise OpError("unknown_class", _("'{code}' is not a class of the catalog (operation classes lists them)").format(code=cls))
        variant = (p.get("variant") or "").strip()
        out.update({"class": cls, "variant": variant, "variants": sorted((cat.get("variants") or {}).get(_base(cat, cls), {}).keys()),
                    "roles": class_rows(cat, cls, variant), "switched_off": switched_off(cat, cls, variant)})
    else:
        out["roles"] = [{"role": k, "name": v.get("name", k), "kind": v.get("kind", ""), "direction": v.get("direction", ""),
                         "origin": rc.origin_of_role(cat, k)} for k, v in sorted((cat.get("roles") or {}).items())]
    return {"data": out}


def _ask(ws, name: str, p: dict, preview: bool, level: str, changes: list[str]) -> dict | None:
    """An AI working alone writes nothing in the library of roles: it is shared between projects — its write becomes a request."""
    if preview or level != "library" or not ws.actor.restricted:
        return None
    from . import requests as rq
    req = rq.add(ws.root, name, p, ws.actor.name, changes)
    return {"changes": [], "data": {"needs_approval": True, "request": req["id"], "would": changes},
            "warnings": [_("Nothing was changed. The library of roles is shared between projects, so a person has to approve this: request {n} "
                           "is waiting (the page Requests of the dashboard, or: openpnid approve {n}). Tell the user what it does and why.").format(n=req["id"])]}


def _level(p) -> str:
    level = (p.get("level") or "project").strip().lower()
    if level not in ("library", "project"):
        raise OpError("bad_option", _("level: library or project"))
    return level


def _synonyms(v) -> list[str]:
    items = v.split(",") if isinstance(v, str) else list(v or [])
    return [str(x).strip() for x in items if str(x).strip()]


def _merged(ws, level: str, data: dict) -> tuple[dict, list[str]]:
    """The catalog with `data` as the level `level` (the other level as it is), and what that level cannot apply."""
    import copy
    cat = copy.deepcopy(rc.standard())
    origins, problems = {"roles": {}, "rules": {}}, []
    files = rc.level_files(ws.root, _cfg(ws))
    for lv in ("library", "project"):
        try:
            d = data if lv == level else (rc._read(files[lv])[0] if files[lv] else {})
        except ValueError:
            d = {}
        if d:
            rc._apply(cat, d, lv, origins, problems)
    cat["_origins"] = origins
    return cat, [x for x in problems if x.startswith(level + ":")]


def _check_written(ws, level: str, data: dict, path) -> list[str]:
    return _merged(ws, level, data)[1]


@op("role_set", "write", "0.15.89: writes a difference of the roles in the project (default) or in the user's library: a new role (code, name, kind, "
                         "direction, description, synonyms), new fields of a role that exists (never its code: a synonym instead), a role for a "
                         "class or a variant (rule_level R / D / O, multiple), or a role a class no longer offers (disable). The standard is "
                         "never changed. An AI writing in the library makes a request a person approves.", group="build",
    params={"role": {"type": "string", "description": "the code of the role, lowercase with _ (electric_heater)"},
            "level": {"type": "string", "enum": ["project", "library"], "description": "default project"},
            "name": {"type": "string"}, "description": {"type": "string"},
            "kind": {"type": "string", "enum": list(KINDS), "description": "needed for a new role"},
            "direction": {"type": "string", "enum": ["in", "out", "bidir"]},
            "synonyms": {"type": "string", "description": "comma separated: the words that mean this role"},
            "class": {"type": "string", "description": "a class code: the role is offered by that class (or changed, or switched off)"},
            "variant": {"type": "string", "description": "with class: a variant of it (jacketed)"},
            "rule_level": {"type": "string", "enum": list(rc.RULE_LEVELS), "description": "with class: R required, D default, O optional (default O)"},
            "multiple": {"type": "boolean", "description": "with class: the class may have more than one"},
            "disable": {"type": "boolean", "description": "with class: the class no longer offers this role"}},
    required=("role",))
def role_set(ws, p, preview):
    level = _level(p)
    raw = str(p["role"]).strip()
    role = norm_role(raw)
    if not role or role != raw:
        raise OpError("bad_role", _("a role is written in lowercase letters, digits and _: {role}").format(role=role or "?"))
    try:
        data, path = rc.read_level(ws.root, _cfg(ws), level)
    except ValueError as e:
        raise OpError("no_library", str(e.args[0])) from None
    cat = ws.db.ccat or {}
    known = role in (cat.get("roles") or {})
    changes = []
    fields = {}
    for k in ("name", "description", "kind", "direction"):
        if str(p.get(k) or "").strip():
            fields[k] = str(p[k]).strip()
    if p.get("synonyms") not in (None, ""):
        fields["synonyms"] = _synonyms(p["synonyms"])
    if fields.get("kind") and fields["kind"] not in KINDS:
        raise OpError("bad_option", _("kind: {list}").format(list=", ".join(KINDS)))
    if fields.get("direction") and fields["direction"] not in ("in", "out", "bidir"):
        raise OpError("bad_option", _("direction: in, out or bidir"))
    if not known and not fields.get("kind") and role not in (data.get("roles") or {}):
        raise OpError("unknown_role", _("{role} is a new role: give its kind (nozzle, shaft, signal, electrical…) and a name").format(role=role))
    if fields:
        rec = data.setdefault("roles", {}).setdefault(role, {})
        rec.update(fields)
        changes.append(_("{level}: role {role} — {fields}").format(level=level, role=role, fields=", ".join(f"{k} = {v}" for k, v in fields.items())))
    cls = (p.get("class") or "").strip().upper()
    if cls:
        if not ws.db.class_known(cls):
            raise OpError("unknown_class", _("'{code}' is not a class of the catalog (operation classes lists them)").format(code=cls))
        variant = (p.get("variant") or "").strip()
        if variant:
            if variant not in ((cat.get("variants") or {}).get(_base(cat, cls)) or {}):
                raise OpError("unknown_variant", _("{cls} has no variant '{variant}' — variants: {list}").format(
                    cls=cls, variant=variant, list=", ".join(sorted(((cat.get("variants") or {}).get(_base(cat, cls)) or {}).keys())) or "-"))
            spec = data.setdefault("variants", {}).setdefault(cls, {}).setdefault(variant, {})
        else:
            spec = data.setdefault("classes", {}).setdefault(cls, {})
        where = f"{cls} {variant}".strip()
        offered = {r["role"] for r in class_rows(cat, cls, variant)}
        if p.get("disable"):
            spec["add"] = [a for a in spec.get("add") or [] if a.get("role") != role]
            (spec.get("change") or {}).pop(role, None)
            if role not in offered:
                raise OpError("refused", _("{where} does not offer {role}: nothing to switch off").format(where=where, role=role))
            still = {r["role"] for r in class_rows(_merged(ws, level, data)[0], cls, variant)}
            if role in still and role not in (spec.get("disable") or []):
                spec.setdefault("disable", []).append(role)
            changes.append(_("{level}: {where} no longer offers {role}").format(level=level, where=where, role=role))
        else:
            lvl = (p.get("rule_level") or "").strip().upper()
            if lvl and lvl not in rc.RULE_LEVELS:
                raise OpError("bad_option", _("rule_level: R, D or O"))
            spec["disable"] = [x for x in spec.get("disable") or [] if x != role]
            in_add = next((a for a in spec.get("add") or [] if a.get("role") == role), None)
            if role in offered and in_add is None:
                ch = {}
                if lvl:
                    ch["level"] = lvl
                if p.get("multiple") is not None:
                    ch["multiple"] = bool(p["multiple"])
                if ch:
                    spec.setdefault("change", {}).setdefault(role, {}).update(ch)
                    changes.append(_("{level}: {where} — {role}: {fields}").format(level=level, where=where, role=role, fields=", ".join(f"{k} = {v}" for k, v in ch.items())))
            else:
                rec = in_add or {"role": role}
                rec["level"] = lvl or rec.get("level") or "O"
                if p.get("multiple") is not None:
                    rec["multiple"] = bool(p["multiple"])
                if in_add is None:
                    spec.setdefault("add", []).append(rec)
                changes.append(_("{level}: {where} offers {role} ({rule})").format(level=level, where=where, role=role, rule=rec["level"]))
        for k in ("add", "change", "disable"):
            if not spec.get(k):
                spec.pop(k, None)
    if not changes:
        raise OpError("nothing_to_do", _("nothing to write: give fields of the role, or a class"))
    bad = _check_written(ws, level, data, path)
    if bad:
        raise OpError("refused", "; ".join(bad))
    asked = _ask(ws, "role_set", p, preview, level, changes)
    if asked:
        return asked
    if preview:
        return {"changes": changes}
    rc.write_level(path, data)
    return {"changes": changes + [_("written: {file}").format(file=path.as_posix())], "data": {"file": path.as_posix()}}


@op("role_reset", "write", "0.15.89: takes back what the project (default) or the library writes for a role — for one class (or variant) when class "
                           "is given, else the role itself and every class of that level: the level below holds again ('back to the standard').",
    group="build",
    params={"role": {"type": "string"}, "level": {"type": "string", "enum": ["project", "library"]},
            "class": {"type": "string"}, "variant": {"type": "string"}},
    required=("role",))
def role_reset(ws, p, preview):
    level = _level(p)
    role = str(p["role"]).strip()
    try:
        data, path = rc.read_level(ws.root, _cfg(ws), level)
    except ValueError as e:
        raise OpError("no_library", str(e.args[0])) from None
    cls, variant = (p.get("class") or "").strip().upper(), (p.get("variant") or "").strip()
    changes = []

    def clean(spec: dict, where: str):
        hit = False
        if any(a.get("role") == role for a in spec.get("add") or []):
            spec["add"] = [a for a in spec["add"] if a.get("role") != role]; hit = True
        if role in (spec.get("change") or {}):
            spec["change"].pop(role); hit = True
        if role in (spec.get("disable") or []):
            spec["disable"] = [x for x in spec["disable"] if x != role]; hit = True
        for k in ("add", "change", "disable"):
            if not spec.get(k):
                spec.pop(k, None)
        if hit:
            changes.append(_("{level}: {where} — {role} as the level below").format(level=level, where=where, role=role))

    targets = []
    for c, spec in list((data.get("classes") or {}).items()):
        if not cls or (c == cls and not variant):
            targets.append((spec, c))
    for c, vs in list((data.get("variants") or {}).items()):
        for v, spec in list((vs or {}).items()):
            if not cls or (c == cls and v == variant):
                targets.append((spec, f"{c} {v}"))
    for spec, where in targets:
        clean(spec, where)
    if not cls and role in (data.get("roles") or {}):
        data["roles"].pop(role)
        changes.append(_("{level}: role {role} taken back").format(level=level, role=role))
    for k in ("classes",):
        data[k] = {c: s for c, s in (data.get(k) or {}).items() if s}
    data["variants"] = {c: {v: s for v, s in vs.items() if s} for c, vs in (data.get("variants") or {}).items()}
    data["variants"] = {c: vs for c, vs in data["variants"].items() if vs}
    if not changes:
        raise OpError("nothing_to_do", _("the {level} writes nothing for {role}").format(level=level, role=role))
    bad = _check_written(ws, level, data, path)
    if bad:
        raise OpError("refused", "; ".join(bad))
    asked = _ask(ws, "role_reset", p, preview, level, changes)
    if asked:
        return asked
    if preview:
        return {"changes": changes}
    rc.write_level(path, data)
    return {"changes": changes + [_("written: {file}").format(file=path.as_posix())], "data": {"file": path.as_posix()}}
