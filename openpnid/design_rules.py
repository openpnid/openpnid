"""Point 71 of the list — the design rules on three levels, indexed by class (design_rules.json):

    standard   openpnid/design_rules.json, with the program
    library    <folder>/catalog/design_rules.json — the folder of the roles library chosen in the Settings (project.json › toolchain ›
               roles_library): the user's own rules, or a company's
    project    00_management/design_rules.json in the project folder — the exceptions of this project

A level writes only its differences, never a copy, and wins field by field:

    {"classes": {"PU": {"pump-check-valve": {"severity": "info"},                  # a field of a rule that exists
                        "pump-pressure-gauge": {"type": "needs_mounted", ...}}},  # a new rule (with its type and title)
     "disable": ["tank-level-measurement"], "enable": ["..."]}

The old project file 00_management/review_rules.json ({disable, rules: [...]}: a rule with the id of another replaces it whole) is read
after the levels, as before. load() gives the list of the rules — each with 'class' (the class codes of its key), 'origin' (the level
that wrote it), 'fields' {field: level} for the fields a level changed, 'enabled' — and the problems of the levels (said, never fatal,
except a broken old file: as before, the review refuses)."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from .i18n import _

STANDARD_FILE = Path(__file__).resolve().parent / "design_rules.json"
PROJECT_FILE = Path("00_management") / "design_rules.json"
LIBRARY_FILE = Path("catalog") / "design_rules.json"
LEGACY_FILE = Path("00_management") / "review_rules.json"
LEVELS = ("standard", "library", "project")
TYPES = ("along_line", "component_role", "needs_role", "needs_alarm", "needs_attr", "needs_mounted", "line_spec", "role_on_line",
         "relief_before_closing", "relief_setting", "needs_instrument", "forbids", "attr_limit", "confirm", "text_only", "safety_changed")
SEVERITIES = ("info", "warning", "error")
FIELDS = ("type", "severity", "title", "why", "variant", "where", "where_filled", "unless", "fix", "draft", "asks", "covers", "class",
          "direction", "expect", "through", "roles", "types", "attrs", "check", "relief", "closing", "attr", "side", "alarm_types",
          "classes", "max", "min", "limit_attr", "missing", "exceptions", "see", "confidence", "source", "withdrawn",
          "unless_line")   # 0.16.38 (issue #8): needs_attr met when the nozzle of one of these roles has a line
TEXTS = ("title", "why", "asks", "exceptions")
CONFIDENCE = ("high", "medium", "low")         # 0.15.105: medium = the practice changes from company to company


class RulesError(ValueError):
    pass


def _read(path: Path | None):
    if path is None or not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise RulesError(_("{file} is not valid JSON: {error}").format(file=path.as_posix(), error=e)) from None
    if not isinstance(data, dict):
        raise RulesError(_("{file}: a record is expected").format(file=path.as_posix()))
    return data


def standard() -> dict:
    return json.loads(STANDARD_FILE.read_text(encoding="utf-8"))


def library_dir(config: dict | None) -> Path | None:
    v = str(((config or {}).get("toolchain") or {}).get("roles_library") or "").strip()
    return Path(v).expanduser() if v else None


def level_files(root, config: dict | None) -> dict:
    lib = library_dir(config)
    return {"library": (lib / LIBRARY_FILE) if lib else None, "project": (Path(root) / PROJECT_FILE) if root else None}


def _config(root) -> dict:
    try:
        return json.loads((Path(root) / "project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _flatten(data: dict) -> list[tuple[str, list[str], dict]]:
    """(id, classes, fields) of every rule of a level, from its index by class."""
    out = []
    for key, rules in (data.get("classes") or {}).items():
        if not isinstance(rules, dict):
            continue
        classes = [c for c in str(key).split() if c]
        for rid, spec in rules.items():
            if isinstance(spec, dict):
                out.append((str(rid), classes, spec))
    return out


def apply_level(rules: dict, data: dict, level: str, problems: list) -> None:
    """Writes the differences of one level into `rules` {id: rule}."""
    for rid, classes, spec in _flatten(data):
        if rid in rules:
            rec = rules[rid]
            for k, v in spec.items():
                if k in FIELDS:
                    rec[k] = copy.deepcopy(v)
                    rec.setdefault("fields", {})[k] = level
            if classes and "class" not in spec:
                extra = [c for c in classes if c not in rec["class"]]
                if extra:
                    rec["class"] = rec["class"] + extra
                    rec.setdefault("fields", {})["class"] = level
            continue
        if spec.get("type") not in TYPES or not spec.get("title"):
            problems.append(_("{level}: rule {id} — a new rule needs a title and a type among {types}").format(level=level, id=rid, types=", ".join(TYPES)))
            continue
        rec = {k: copy.deepcopy(v) for k, v in spec.items() if k in FIELDS}
        rec.update(id=rid, origin=level)
        rec["class"] = list(spec.get("class") or classes)
        rules[rid] = rec
    for rid in data.get("disable") or []:
        if rid in rules:
            rules[rid]["enabled"] = False
            rules[rid].setdefault("fields", {})["enabled"] = level
        else:
            problems.append(_("{level}: rule {id} to switch off is not a rule").format(level=level, id=rid))
    for rid in data.get("enable") or []:
        if rid in rules:
            rules[rid]["enabled"] = True
            rules[rid].setdefault("fields", {})["enabled"] = level


def _plugin_rules(rules: dict, problems: list) -> None:
    """0.15.126 (point 81, step 2): rules an active plugin offers (review_rules: a level as in design_rules.json, {classes: {…}}).
    Every id starts with the name of the plugin and a dot; a plugin only adds — it never changes, switches off or replaces a rule of
    OpenPnID or of another level (disable / enable of its data are ignored). Your library and your project can then switch them off."""
    try:
        from . import plugins
        for p in plugins.active_plugins():
            data = plugins.rules_of(p)
            if not isinstance(data, dict):
                continue
            mine = {}
            for key, body in (data.get("classes") or {}).items():
                if not isinstance(body, dict):
                    continue
                for rid, spec in body.items():
                    if not str(rid).startswith(p.name + ".") or rid in rules:
                        problems.append(_("plugin {name}: rule {id} left out — the rules of a plugin are named '{name}.…' and only add").format(name=p.name, id=rid))
                        continue
                    mine.setdefault(key, {})[rid] = spec
            if mine:
                apply_level(rules, {"classes": mine}, f"plugin:{p.name}", problems)
    except Exception as exc:             # noqa: BLE001 — the review never fails because of a plugin
        problems.append(_("the rules of a plugin could not be read: {error}").format(error=f"{type(exc).__name__}: {exc}"))


def load(root=None, config: dict | None = None, with_problems: bool = False, replace: dict | None = None):
    """The rules of the three levels (and of the old project file), merged. A broken file of a level is left out and said in the problems;
    a broken old project file raises RulesError (as the review always did). replace {level: data}: that level as given (a preview)."""
    if config is None and root:
        config = _config(root)
    rules: dict = {}
    for rid, classes, spec in _flatten(standard()):
        rec = copy.deepcopy(spec)
        rec.update(id=rid, origin="standard", **{"class": list(spec.get("class") or classes)})
        rules[rid] = rec
    problems: list = []
    _plugin_rules(rules, problems)                       # 0.15.126: the rules of the active plugins, between the standard and your levels
    for level, path in level_files(root, config).items():
        try:
            data = (replace or {}).get(level) if level in (replace or {}) else _read(path)
        except RulesError as e:
            problems.append(str(e))
            continue
        if data:
            apply_level(rules, data, level, problems)
    if root:
        legacy = _read(Path(root) / LEGACY_FILE)          # raises on a broken file, as before
        for r in legacy.get("rules", []) or []:
            if not isinstance(r, dict) or not r.get("id") or r.get("type") not in TYPES:
                raise RulesError(_("{file}: a rule needs an id and a type among {types}").format(file=LEGACY_FILE.as_posix(), types=", ".join(TYPES)))
            rules[r["id"]] = dict(copy.deepcopy(r), origin="project", **({"class": list(r.get("class") or [])}))
        for rid in legacy.get("disable", []) or []:
            if rid in rules:
                rules[rid]["enabled"] = False
    for r in rules.values():
        if r.get("severity", "warning") not in SEVERITIES:
            raise RulesError(_("rule {id}: severity must be one of {list}").format(id=r["id"], list=", ".join(SEVERITIES)))
        if r.get("confidence") not in (None, "", *CONFIDENCE):
            problems.append(_("rule {id}: confidence must be one of {list}").format(id=r["id"], list=", ".join(CONFIDENCE)))
            r.pop("confidence")
        r.setdefault("enabled", True)
        if r.get("withdrawn"):                   # 0.15.105: a rule withdrawn keeps its id and never runs again
            r["enabled"] = False
    out = list(rules.values())
    return (out, problems) if with_problems else out


def refs(rule: dict) -> str:
    """0.15.105: the small print of a rule — the standards it points to (by number only) and where it comes from:
    'see API 610, API 686 · adapted from AI-PID-Generator PMP-01 (Scott Duncan, MIT)'. '' when it has neither."""
    out = []
    see = rule.get("see")
    if see:
        out.append(_("see {refs}").format(refs=", ".join(see) if isinstance(see, list) else str(see)))
    src = rule.get("source")
    if isinstance(src, dict) and src.get("name"):
        who = ", ".join(str(src[k]) for k in ("author", "license") if src.get(k))
        out.append(_("adapted from {name} {rule}").format(name=src["name"], rule=src.get("rule", "")).strip() + (f" ({who})" if who else ""))
    if rule.get("confidence") == "medium":
        out.append(_("practice varies between companies"))
    elif rule.get("confidence") == "low":
        out.append(_("to be confirmed against your own standard"))
    return " · ".join(out)


_SLOT = re.compile(r"\{(\w+)\}")


def readable(rule: dict, text: str | None = None) -> str:
    """0.15.118: the text of a rule with no finding to fill it ('no {role} nozzle' is filled by the review with the role it misses):
    the slots the rule itself can answer take its own words (roles, attributes, classes, the checks, the side), the others a neutral
    word or '…'; a bracket left with nothing in it goes. For the box Design rules that apply here on the form of an object, where a rule
    met has no finding to give its words."""
    text = str(text if text is not None else (rule.get("asks") or rule.get("title") or ""))

    def words(key):
        v = rule.get(key)
        if isinstance(v, list):
            return " / ".join(str(x) for x in v if x)
        return str(v or "")

    def slot(m):
        name = m.group(1)
        if name == "role":
            return words("roles") or "…"
        if name == "attr":
            return words("attrs") or words("attr") or "…"
        if name == "found":
            return words("classes") or words("expect") or "…"
        if name == "finding":
            return words("check") or "…"
        if name == "where":
            return words("side") or "…"
        if name == "closing":
            return _("the first closing valve")
        if name == "device":
            return _("the relief device")
        return "…"
    out = _SLOT.sub(slot, text)
    out = re.sub(r"\s*\((?:[\s…:,;→/-]|\.\.\.)*\)", "", out)      # '(… → …: …)' says nothing
    return out


def for_class(rules: list[dict], cls: str) -> list[dict]:
    return [r for r in rules if cls in (r.get("class") or []) or "*" in (r.get("class") or [])]


# ------------------------------------------------------------------------------------------------ writing a level
def read_level(root, config: dict | None, level: str) -> tuple[dict, Path]:
    if level not in ("library", "project"):
        raise ValueError(_("level: library or project"))
    path = level_files(root, config if config is not None else _config(root))[level]
    if path is None:
        raise ValueError(_("no folder of the roles library is set: Settings › Program › roles library"))
    return _read(path), path


def write_level(path: Path, data: dict) -> None:
    clean = {k: v for k, v in data.items() if v}
    if "classes" in clean:
        clean["classes"] = {k: v for k, v in clean["classes"].items() if v}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(clean, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def set_enabled(data: dict, rid: str, on: bool, standard_on: bool = True) -> dict:
    """A level that switches a rule on or off: the id goes into 'disable' or 'enable' (or out of both when the level below says the same)."""
    dis = [x for x in data.get("disable") or [] if x != rid]
    en = [x for x in data.get("enable") or [] if x != rid]
    if not on:
        dis.append(rid)
    elif not standard_on:
        en.append(rid)
    data["disable"], data["enable"] = dis, en
    return data
