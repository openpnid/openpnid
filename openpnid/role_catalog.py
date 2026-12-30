"""0.15.89 (point 52 of the list) — the catalog of the components and their roles on three levels:

    standard   openpnid/component_catalog.json, with the program
    library    <folder>/catalog/roles.json — the folder chosen in the Settings (project.json › toolchain › roles_library): the
               user's own roles, or a company's, synchronised like a blueprint library
    project    00_management/roles.json in the project folder — the exceptions of this project, travelling with it

A level above writes only its differences, never a copy, and wins field by field:

    {"roles":    {"electric_heater": {"name": "Electric heater", "kind": "electrical", "direction": "in", "description": "…",
                                      "synonyms": ["heating element"]},
                  "vent": {"description": "a better text"}},                 # a new role, or fields of one that exists
     "classes":  {"TK": {"add": [{"role": "electric_heater", "level": "O"}],  # a role for the class (R | D | O, multiple)
                         "change": {"vent": {"level": "R"}},                  # level / multiple of a role the class has
                         "disable": ["overflow"]}},                           # a role the class no longer offers
     "variants": {"TK": {"jacketed": {"add": [...], "change": {...}, "disable": [...]}}}}

A role is never renamed in a level (a synonym is added instead). load() gives the merged catalog — the same keys as the standard
one, so every reader goes on reading it as before — with '_origins' {"roles": {code: level}, "rules": {"TK|": {role: level},
"TK|jacketed": {...}}, "shadowed": {code: level}} (a role a level wrote as new — with its kind — that the standard has too: the
level wins, the page Roles says so) and '_problems' (what a level writes that cannot be applied: said in the Settings, never fatal). Without
levels the result is the standard catalog itself: the fingerprints of the completed documents do not move."""

from __future__ import annotations

import copy
import json
import pickle
from pathlib import Path

from .i18n import _

STANDARD_FILE = Path(__file__).resolve().parent / "component_catalog.json"
PROJECT_FILE = Path("00_management") / "roles.json"
LIBRARY_FILE = Path("catalog") / "roles.json"
LEVELS = ("standard", "library", "project")
ROLE_FIELDS = ("name", "description", "kind", "direction", "rank", "service", "synonyms")
RULE_FIELDS = ("level", "multiple")
RULE_LEVELS = ("R", "D", "O")

_cache: dict = {}


def _read(path: Path | None):
    """(data, mtime) of a JSON file; ({}, None) when it is not there; ValueError with the file name when it is broken."""
    if path is None or not path.is_file():
        return {}, None
    try:
        return json.loads(path.read_text(encoding="utf-8")), path.stat().st_mtime
    except ValueError as e:
        raise ValueError(_("{file} is not valid JSON: {error}").format(file=path.as_posix(), error=e)) from None


def standard() -> dict:
    data, mt = _cache.get("standard", (None, None))
    now = STANDARD_FILE.stat().st_mtime if STANDARD_FILE.exists() else None
    if data is None or mt != now:
        data = json.loads(STANDARD_FILE.read_text(encoding="utf-8")) if STANDARD_FILE.exists() else {}
        _cache["standard"] = (data, now)
    return data


def library_dir(config: dict | None) -> Path | None:
    v = str(((config or {}).get("toolchain") or {}).get("roles_library") or "").strip()
    return Path(v).expanduser() if v else None


def level_files(root, config: dict | None) -> dict:
    """{level: path of its file (or None)} for the library and the project."""
    lib = library_dir(config)
    return {"library": (lib / LIBRARY_FILE) if lib else None, "project": (Path(root) / PROJECT_FILE) if root else None}


def _apply(cat: dict, layer: dict, level: str, origins: dict, problems: list) -> None:
    roles = cat.setdefault("roles", {})
    for code, spec in (layer.get("roles") or {}).items():
        if not isinstance(spec, dict) or not str(code).strip():
            problems.append(_("{level}: role {role} — a record of fields is expected").format(level=level, role=code))
            continue
        new = code not in roles
        if not new and spec.get("kind") and code in (standard().get("roles") or {}):      # written as a new role, the standard has one too
            origins.setdefault("shadowed", {})[code] = level
        if new and not spec.get("kind"):
            problems.append(_("{level}: the new role {role} needs its kind (nozzle, shaft, signal, electrical…)").format(level=level, role=code))
            continue
        rec = roles.setdefault(code, {})
        for k in ROLE_FIELDS:
            if k in spec:
                rec[k] = copy.deepcopy(spec[k])
        if new:
            rec.setdefault("name", code.replace("_", " ").capitalize())
        origins["roles"][code] = level

    def rules_of(cls: str, variant: str | None):
        base = cat.get("alias", {}).get(cls, cls)
        if variant:
            return (cat.get("variants", {}).get(base) or {}).get(variant), f"{base}|{variant}"
        return cat.get("classes", {}).get(base), f"{base}|"

    def apply_rules(cls: str, variant: str | None, spec: dict):
        rules, key = rules_of(cls, variant)
        where = f"{cls} {variant}" if variant else cls
        if rules is None:
            if not variant and spec.get("add"):                      # a class the standard has no list for: its list starts here
                rules = cat.setdefault("classes", {}).setdefault(cat.get("alias", {}).get(cls, cls), [])
            else:
                problems.append(_("{level}: {where} has no list of roles in the catalog").format(level=level, where=where))
                return
        orig = origins["rules"].setdefault(key, {})
        for r in spec.get("disable") or []:
            before = len(rules)
            rules[:] = [x for x in rules if x.get("role") != r]
            if len(rules) == before:
                problems.append(_("{level}: {where} — {role} to switch off is not one of its roles").format(level=level, where=where, role=r))
            else:
                orig[r] = level + ":off"
        for r, ch in (spec.get("change") or {}).items():
            hit = next((x for x in rules if x.get("role") == r), None)
            if hit is None or not isinstance(ch, dict):
                problems.append(_("{level}: {where} — {role} to change is not one of its roles").format(level=level, where=where, role=r))
                continue
            for k in RULE_FIELDS:
                if k in ch:
                    hit[k] = ch[k]
            orig[r] = level
        for a in spec.get("add") or []:
            r = (a or {}).get("role") if isinstance(a, dict) else None
            if not r or r not in roles:
                problems.append(_("{level}: {where} — the role {role} is not in the catalog (write it under roles first)").format(level=level, where=where, role=r))
                continue
            if (a.get("level") or "O") not in RULE_LEVELS:
                problems.append(_("{level}: {where} — {role}: level R, D or O").format(level=level, where=where, role=r))
                continue
            rec = {"role": r, "level": a.get("level") or "O"}
            if a.get("multiple"):
                rec["multiple"] = True
            hit = next((x for x in rules if x.get("role") == r), None)
            if hit is not None:
                hit.update(rec)
            else:
                rules.append(rec)
            orig[r] = level

    for cls, spec in (layer.get("classes") or {}).items():
        if isinstance(spec, dict):
            apply_rules(cls, None, spec)
    for cls, vs in (layer.get("variants") or {}).items():
        for vname, spec in (vs or {}).items():
            if isinstance(spec, dict):
                apply_rules(cls, vname, spec)


def load(root=None, config: dict | None = None) -> dict:
    """The catalog of the components with the levels of the user's library and of the project applied. Cached by the dates of
    the files; a broken file of a level is left out and said in '_problems'."""
    files = level_files(root, config)
    layers, stamp, problems = [], [STANDARD_FILE.stat().st_mtime if STANDARD_FILE.exists() else None], []
    for level in ("library", "project"):
        try:
            data, mt = _read(files[level])
        except ValueError as e:
            problems.append(str(e))
            data, mt = {}, None
        stamp.append((str(files[level]), mt))
        if data:
            layers.append((level, data))
    key = ("load", str(root), str(files["library"]))
    hit = _cache.get(key)
    if hit and hit[0] == stamp:
        return pickle.loads(hit[1])                   # a copy of its own for each caller (our own bytes, made below): faster than deepcopy
    if not layers and not problems:
        out = pickle.dumps(standard())
        _cache[key] = (stamp, out)
        return pickle.loads(out)
    cat = copy.deepcopy(standard())
    origins = {"roles": {}, "rules": {}}
    for level, data in layers:
        if not isinstance(data, dict):
            problems.append(_("{file}: a record is expected").format(file=files[level].as_posix()))
            continue
        _apply(cat, data, level, origins, problems)
    cat["_origins"], cat["_problems"] = origins, problems
    _cache[key] = (stamp, pickle.dumps(cat))
    return cat


def origin_of_role(cat: dict, role: str) -> str:
    return ((cat or {}).get("_origins") or {}).get("roles", {}).get(role, "standard")


def origin_of_rule(cat: dict, cls: str, variant: str | None, role: str) -> str:
    base = (cat or {}).get("alias", {}).get(cls, cls)
    return ((cat or {}).get("_origins") or {}).get("rules", {}).get(f"{base}|{variant or ''}", {}).get(role, "standard")


# ------------------------------------------------------------------------------------------------ writing a level
def read_level(root, config: dict | None, level: str) -> tuple[dict, Path]:
    if level not in ("library", "project"):
        raise ValueError(_("level: library or project"))
    path = level_files(root, config)[level]
    if path is None:
        raise ValueError(_("no folder of the roles library is set: Settings › Program › roles library"))
    data, _mt = _read(path)
    return (data if isinstance(data, dict) else {}), path


def write_level(path: Path, data: dict) -> None:
    clean = {k: v for k, v in data.items() if v}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(clean, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    _cache.clear()


# ------------------------------------------------------------------------------------------------ blueprints (travelling roles)
def used_layer(cat: dict, subs: list) -> dict:
    """The roles of the user's library or of the project that the objects `subs` use (their components), as a level: {roles: {...},
    classes: {CLS: {add: [...]}}} — what a blueprint carries so that the project that imports it knows them. Empty when every role used
    is a standard one."""
    out_roles, out_classes = {}, {}
    for it in subs or []:
        if not isinstance(it, dict):
            continue
        cls = str(it.get("class") or "")
        for c in it.get("components") or []:
            role = (c or {}).get("role") if isinstance(c, dict) else None
            if not role:
                continue
            if origin_of_role(cat, role) != "standard" and role in (cat.get("roles") or {}):
                out_roles[role] = {k: copy.deepcopy(v) for k, v in cat["roles"][role].items() if k in ROLE_FIELDS}
            base = (cat.get("alias") or {}).get(cls, cls)
            if cls and origin_of_rule(cat, cls, None, role) not in ("standard",) and not origin_of_rule(cat, cls, None, role).endswith(":off"):
                rule = next((r for r in (cat.get("classes") or {}).get(base) or [] if r.get("role") == role), None)
                if rule is not None and not any(a["role"] == role for a in out_classes.get(base, {}).get("add", [])):
                    out_classes.setdefault(base, {}).setdefault("add", []).append({k: v for k, v in rule.items() if k in ("role", "level", "multiple")})
    out = {}
    if out_roles:
        out["roles"] = out_roles
    if out_classes:
        out["classes"] = out_classes
    return out


def merge_into_project(root, config: dict | None, cat: dict, layer: dict) -> list[str]:
    """The roles a blueprint carries, written into the level of the project where the catalog of this project does not have them yet
    (what it has already is never overwritten). Returns what was written."""
    if not layer:
        return []
    data, path = read_level(root, config, "project")
    have = cat.get("roles") or {}
    notes = []
    for code, spec in (layer.get("roles") or {}).items():
        if code in have or code in (data.get("roles") or {}):
            continue
        data.setdefault("roles", {})[code] = spec
        notes.append(_("role {role} of the blueprint written in the roles of the project").format(role=code))
    for cls, spec in (layer.get("classes") or {}).items():
        offered = {r.get("role") for r in (cat.get("classes") or {}).get((cat.get("alias") or {}).get(cls, cls)) or []}
        for a in spec.get("add") or []:
            mine = data.setdefault("classes", {}).setdefault(cls, {})
            if a.get("role") in offered or any(x.get("role") == a.get("role") for x in mine.get("add") or []):
                continue
            mine.setdefault("add", []).append(a)
            notes.append(_("{cls} offers {role} (from the blueprint) in the roles of the project").format(cls=cls, role=a.get("role")))
    if notes:
        data["classes"] = {c: v for c, v in (data.get("classes") or {}).items() if v}
        write_level(path, data)
    return notes
