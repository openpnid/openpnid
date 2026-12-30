"""0.14.0 — the review of the P&ID: rules of good practice from a catalog (review_rules.json), findings for a person.

The Check says whether the model is consistent; the review says whether the plant is designed as expected: a check valve after a
centrifugal pump, a vessel that can be vented and drained, a level transmitter that warns before the overflow. Nothing is
changed. The rules are data: a company writes its own standard in the project's 00_management/review_rules.json."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .. import design_rules as drc
from ..db import safety_of_row, variant_text
from ..i18n import _, ct
from .core import OpError, op

RULES_FILE = drc.STANDARD_FILE
PROJECT_RULES = drc.LEGACY_FILE                       # the old project file, still read
PROJECT_FILE = drc.PROJECT_FILE                       # point 71: the level of the project
TYPES = drc.TYPES
SEVERITIES = drc.SEVERITIES
MAX_HOPS = 12
WALK_THROUGH = ("TEE", "RED", "FX", "SG", "CV", "FE", "FT", "FQ", "FI", "STR", "SR", "RO", "SMP", "PCV")
RELIEF = ("PSV", "PSE")
CLOSING = ("HV", "XV", "TV", "PV", "LV", "FV")


def load_rules(root: Path, with_problems: bool = False):
    """The design rules of the three levels (design_rules.py); a broken old project file refuses the review, as it always did."""
    try:
        return drc.load(root, with_problems=with_problems)
    except drc.RulesError as e:
        raise OpError("bad_rules", str(e)) from None


class Plant:
    """What the rules look at, read once from the database (Plant.of builds one from plain data, for the tests)."""

    @classmethod
    def of(cls, items: dict, lines: list, attrs=None, uoms=None, roles=None, alarms=None, mounted=None, on_line=None, line_roles=None, safety=None) -> "Plant":
        """items {tag: class}; lines [(number, from, to, [in-line tags])]."""
        self = cls.__new__(cls)
        self.items = {t: {"tag15p": t, "sid": i, "class_code": c, "name": t, "unit": t[:5]} for i, (t, c) in enumerate(items.items())}
        self.attrs, self.uoms = attrs or {}, uoms or {}
        self.roles, self.alarms = roles or {}, alarms or {}
        self.mounted, self.on_line = mounted or {}, on_line or {}
        self.line_roles = line_roles or {}
        self.safety = safety or {}
        self.out, self.into = {}, {}
        for number, a, b, inline in lines:
            line = {"number": number, "from": a, "to": b, "inline": list(inline or [])}
            if a:
                self.out.setdefault(a, []).append(line)
            if b:
                self.into.setdefault(b, []).append(line)
        self.db, self._spec = None, None
        return self

    def __init__(self, db):
        self.items = {r["tag15p"]: dict(r) for r in db.rows(
            "SELECT t.tag15p, se.id AS sid, se.class_code, se.name, c.code || u.code AS unit FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
            "JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id "
            "WHERE se.status = 'active' AND e.status = 'active' AND t.status = 'active'")}
        by_sid = {i["sid"]: t for t, i in self.items.items()}
        self.attrs: dict[str, dict] = {}
        self.uoms: dict[str, dict] = {}
        self.safety: dict[str, dict] = {}           # point 71: tag -> {key: {ref, by, on, log}} of the marked values
        for a in db.rows("SELECT * FROM attr WHERE owner_kind = 'sub_equipment'"):
            if a["owner_id"] in by_sid:
                self.attrs.setdefault(by_sid[a["owner_id"]], {})[a["key"]] = a["value"]
                self.uoms.setdefault(by_sid[a["owner_id"]], {})[a["key"]] = a["uom"] or ""
                mark = safety_of_row(a)
                if mark:
                    self.safety.setdefault(by_sid[a["owner_id"]], {})[a["key"]] = mark
        self.roles: dict[str, set] = {}
        for c in db.rows("SELECT sub_equipment_id, role FROM component"):
            if c["sub_equipment_id"] in by_sid and c["role"]:
                self.roles.setdefault(by_sid[c["sub_equipment_id"]], set()).add(c["role"])
        self.alarms: dict[str, set] = {}
        for a in db.rows("SELECT tag15p, type FROM v_alarm WHERE COALESCE(used, 1) <> 0"):
            self.alarms.setdefault(a["tag15p"], set()).add(a["type"])
        self.mounted: dict[str, list] = {}          # host tag -> the tags it carries
        self.on_line: dict[str, list] = {}          # line number -> the tags mounted on its taps
        for m in db.rows("SELECT item, host_tag, line FROM v_mounted"):
            if m["host_tag"]:
                self.mounted.setdefault(m["host_tag"], []).append(m["item"])
            if m["line"]:
                self.on_line.setdefault(str(m["line"]), []).append(m["item"])
        self.line_roles: dict[str, set] = {}        # point 71: tag -> the roles of its nozzles that have a line
        role_of = {(c["sub_equipment_id"], c["name"]): c["role"] for c in db.rows("SELECT sub_equipment_id, name, role FROM component WHERE role IS NOT NULL")}
        for ln in db.rows("SELECT from_sub_equipment_id AS a, from_nozzle AS an, to_sub_equipment_id AS b, to_nozzle AS bn FROM line WHERE status = 'active'"):
            for sid, noz in ((ln["a"], ln["an"]), (ln["b"], ln["bn"])):
                if sid in by_sid and (sid, noz) in role_of:
                    self.line_roles.setdefault(by_sid[sid], set()).add(role_of[(sid, noz)])
        self.out: dict[str, list] = {}              # tag -> lines that leave it
        self.into: dict[str, list] = {}             # tag -> lines that reach it
        for ln in db.rows("SELECT number4, from_tag, to_tag, inline_items FROM v_line WHERE status = 'active'"):
            line = {"number": ln["number4"], "from": ln["from_tag"], "to": ln["to_tag"],
                    "inline": [x.strip() for x in (ln["inline_items"] or "").replace(";", ",").split(",") if x.strip()]}
            if line["from"]:
                self.out.setdefault(line["from"], []).append(line)
            if line["to"]:
                self.into.setdefault(line["to"], []).append(line)

        self.db = db
        self._spec = None

    def spec(self) -> dict:
        """0.15.49 (point 42): what the line_spec rule compares, read once — tag of an in-line object -> its lines (number, DN,
        pipe class) and its own data (size, rating, connection, material of the item and of its nozzles); pipe class -> its data."""
        if self._spec is None:
            lines, own, classes = {}, {}, {}
            for ln in self.db.rows("SELECT l.id, printf('%04d', l.number) AS number4, l.dn, l.pipe_class FROM line l WHERE l.status = 'active'"):
                for li in self.db.rows("SELECT t.tag15p FROM line_inline x JOIN v_tag t ON t.sub_equipment_id = x.sub_equipment_id WHERE x.line_id = ?", (ln["id"],)):
                    lines.setdefault(li["tag15p"], []).append(dict(ln))
            for tag in lines:
                sid = (self.items.get(tag) or {}).get("sid")
                a = self.attrs.get(tag, {})
                d = {"size": [a.get("size")], "rating": [a.get("rating")], "connection": [], "material": [a.get("body_material"), a.get("material")]}
                for c in self.db.rows("SELECT a.key, a.value FROM attr a JOIN component co ON co.id = a.owner_id WHERE a.owner_kind = 'component' "
                                      "AND co.sub_equipment_id = ? AND co.kind = 'nozzle' AND a.key IN ('size', 'rating', 'connection', 'material')", (sid,)):
                    d[c["key"]].append(c["value"])
                own[tag] = {k: [v for v in vs if v not in (None, "")] for k, vs in d.items()}
            for c in self.db.rows("SELECT code, rating, material, connection, joining FROM pipe_class"):
                classes[c["code"]] = dict(c)
            self._spec = {"lines": lines, "own": own, "classes": classes}
        return self._spec

    def cls(self, tag: str) -> str:
        return (self.items.get(tag) or {}).get("class_code", "")

    def along(self, start: str, downstream: bool, expect: set, through: set) -> tuple[bool, int]:
        """Is an item of `expect` met from `start` before another equipment item? (found, lines walked)."""
        seen, todo, walked = {start}, [start], 0
        while todo and walked < MAX_HOPS * 4:
            tag = todo.pop(0)
            for line in (self.out if downstream else self.into).get(tag, []):
                walked += 1
                on_it = line["inline"] + self.on_line.get(str(line["number"]), [])
                if any(self.cls(t) in expect for t in on_it):
                    return True, walked
                nxt = line["to"] if downstream else line["from"]
                if nxt and nxt not in seen:
                    seen.add(nxt)
                    if self.cls(nxt) in expect:
                        return True, walked
                    if self.cls(nxt) in through:
                        todo.append(nxt)
        return False, walked

    def stretch(self, start: str, downstream: bool, stop: set, through: set) -> dict:
        """Point 71: what the lines from `start` meet up to the first item of `stop` on each path and up to the next equipment item:
        {'items': tags on the way (in line, mounted on the lines, mounted on the tees passed, the ends reached), 'stops': the items of
        `stop` met, 'ends': the equipment items reached, 'lines': lines walked}. A stop on a line ends that path."""
        out = {"items": [], "stops": [], "ends": [], "lines": 0}
        seen, todo = {start}, [start]
        out["items"] += self.mounted.get(start, [])
        while todo and out["lines"] < MAX_HOPS * 4:
            tag = todo.pop(0)
            for line in (self.out if downstream else self.into).get(tag, []):
                out["lines"] += 1
                out["items"] += self.on_line.get(str(line["number"]), [])
                stopped = False
                for t in (line["inline"] if downstream else list(reversed(line["inline"]))):
                    if self.cls(t) in stop:
                        out["stops"].append(t)
                        stopped = True
                        break
                    out["items"].append(t)
                    out["items"] += self.mounted.get(t, [])
                if stopped:
                    continue
                nxt = line["to"] if downstream else line["from"]
                if not nxt or nxt in seen:
                    continue
                seen.add(nxt)
                if self.cls(nxt) in stop:
                    out["stops"].append(nxt)
                elif self.cls(nxt) in through:
                    out["items"].append(nxt)
                    out["items"] += self.mounted.get(nxt, [])
                    todo.append(nxt)
                else:
                    out["items"].append(nxt)
                    out["ends"].append(nxt)
        return out


def _dn(v) -> int | None:
    m = re.search(r"(\d+)", str(v or ""))
    return int(m[1]) if m and '"' not in str(v) else None


def _rating(v) -> str:
    t = re.sub(r"[\s#]", "", str(v or "").upper()).replace("CLASS", "CL")
    m = re.match(r"^(?:CL)?(\d{3,4})(?:LB)?$", t)
    return f"CL{m[1]}" if m else t


CONNECTIONS = (("flange", ("flang", "en 1092", "asme b16.5", "wafer", "lug")), ("clamp", ("clamp", "tri-clamp", "iso 2852", "din 32676")),
               ("thread", ("thread", "bsp", "npt", "gas")), ("weld", ("weld", "butt", "socket weld", "orbital")), ("dairy", ("din 11851", "dairy", "sms")))
GRADES = re.compile(r"\b(304L?|316L?|316Ti|904L|duplex|super ?duplex|carbon steel|PVC|CPVC|PP|PVDF|PTFE|hastelloy|titanium)\b", re.I)


def _connection(v) -> str | None:
    t = str(v or "").lower()
    return next((k for k, words in CONNECTIONS if any(w in t for w in words)), None)


def _grades(v) -> set:
    return {g.lower().replace(" ", "") for g in GRADES.findall(str(v or ""))}


def line_spec_findings(plant: Plant, tag: str) -> list[tuple[str, str]]:
    """0.15.49 (point 42): what an in-line object says against the line it is on and its pipe class — DN, rating / PN, type of connection,
    material; (what, the sentence). Silent where either side has no data: no false alarm."""
    sp = plant.spec()
    own = sp["own"].get(tag) or {}
    out = []
    for ln in sp["lines"].get(tag, []):
        pc = sp["classes"].get(ln["pipe_class"] or "") or {}
        sizes = {x for x in (_dn(v) for v in own.get("size", [])) if x}
        if ln["dn"] and sizes and int(ln["dn"]) not in sizes:
            out.append(("dn", _("DN {value} on line {line} of DN {dn}").format(value="/".join(str(x) for x in sorted(sizes)), line=ln["number4"], dn=ln["dn"])))
        ratings = {_rating(v) for v in own.get("rating", [])}
        if pc.get("rating") and ratings and _rating(pc["rating"]) not in ratings:
            out.append(("rating", _("rating {value} on line {line}, pipe class {cls} {rating}").format(value="/".join(sorted(ratings)), line=ln["number4"], cls=ln["pipe_class"], rating=pc["rating"])))
        conns = {c for c in (_connection(v) for v in own.get("connection", [])) if c}
        want = _connection(pc.get("connection")) or _connection(pc.get("joining"))
        if want and conns and want not in conns:
            out.append(("connection", _("connection {value} on line {line}, pipe class {cls}: {want}").format(value="/".join(sorted(conns)), line=ln["number4"], cls=ln["pipe_class"], want=want)))
        mine = set().union(*[_grades(v) for v in own.get("material", [])]) if own.get("material") else set()
        theirs = _grades(pc.get("material"))
        if mine and theirs and not (mine & theirs) and not any(a.rstrip("l") == b.rstrip("l") for a in mine for b in theirs):
            out.append(("material", _("material {value} on line {line}, pipe class {cls}: {want}").format(value=", ".join(sorted(mine)), line=ln["number4"], cls=ln["pipe_class"], want=pc.get("material"))))
    return out


def _words_in(val, words) -> bool:
    return any(str(w).lower() in str(val).lower() for w in words or [])


def _applies(plant: Plant, tag: str, rule: dict) -> tuple[bool, str]:
    """(does the rule apply to this item, a note when it applies only because an attribute is not filled in)."""
    note = ""
    if rule.get("variant"):                                        # point 71: words of the variant (symbol, type, valve_type…)
        words = rule["variant"] if isinstance(rule["variant"], list) else [rule["variant"]]
        if not _words_in(variant_text(plant.attrs.get(tag, {})), words):
            return False, ""
    for key, words in (rule.get("where") or {}).items():
        val = plant.attrs.get(tag, {}).get(key)
        if val in (None, "") and rule.get("where_filled"):          # 0.15.86: only the items that have the attribute
            return False, ""
        if val in (None, ""):
            note = _("attribute {key} not filled in: checked as if the rule applied").format(key=key)
            continue
        if not _words_in(val, words):
            return False, ""
    return True, note


def _met_by_unless(plant: Plant, tag: str, rule: dict) -> bool:
    """Point 71: 'unless' {attribute: [words]} — the item says itself that the rule is met (e.g. relief_valve: integrated)."""
    for key, words in (rule.get("unless") or {}).items():
        val = plant.attrs.get(tag, {}).get(key)
        if val not in (None, "") and _words_in(val, words):
            return True
    return False


def _number(v) -> float | None:
    m = re.search(r"[-+]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?", str(v or ""))
    return float(m[0].replace(",", ".")) if m else None


def covers_print(plant: Plant, tag: str, rule: dict) -> dict:
    """The values of the attributes a confirmation covers (rule 'covers'), with the class: a change of one of them opens it again."""
    out = {"class": plant.cls(tag)}
    variant = variant_text(plant.attrs.get(tag, {}))
    if variant:
        out["variant"] = variant
    for key in rule.get("covers") or []:
        out[key] = plant.attrs.get(tag, {}).get(key, "")
    return out


DECISIONS_FILE = Path("00_management") / "review_decisions.json"
OPEN_STATES = ("open", "to_confirm", "not_verifiable", "reopened")


def read_decisions(root) -> dict:
    """Point 71: the decisions of the persons on the findings — {decisions: [{key, rule, tag, what: accepted | confirmed, text, by, on,
    covers}], removed: [...the same, with removed_by, removed_on]} (the trash of the decisions)."""
    f = Path(root) / DECISIONS_FILE
    if not f.is_file():
        return {"decisions": [], "removed": []}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except ValueError as e:
        raise OpError("bad_decisions", _("{file} is not valid JSON: {error}").format(file=DECISIONS_FILE.as_posix(), error=e)) from None
    return {"decisions": list(data.get("decisions") or []), "removed": list(data.get("removed") or [])}


def write_decisions(root, data: dict) -> None:
    f = Path(root) / DECISIONS_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({k: data.get(k) or [] for k in ("decisions", "removed")}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def apply_decisions(findings: list, decisions: list) -> None:
    """A finding with a decision of a person is 'decided' (grey, never hidden); 'reopened' when what the decision covered changed since
    (the attributes of the rule's 'covers', the class, the variant): 'changed' names them."""
    by_key = {d.get("key"): d for d in decisions if d.get("key")}
    for f in findings:
        d = by_key.get(f["key"])
        if not d:
            continue
        was, now = d.get("covers") or {}, f.get("covers") or {}
        changed = sorted(k for k in set(was) | set(now) if str(was.get(k, "")) != str(now.get(k, "")))
        f["decision"] = {k: d.get(k) for k in ("what", "text", "by", "on") if d.get(k)}
        if changed:
            f["state"], f["changed"] = "reopened", changed
        else:
            f["state"] = "decided"


def translated(rule: dict) -> dict:
    """The texts of a standard rule in the language of the dashboard (catalog texts, section design_rule); a level's own text as written."""
    out = dict(rule)
    for f in drc.TEXTS:
        if out.get(f) and (rule.get("fields") or {}).get(f) is None and rule.get("origin") == "standard":
            out[f] = ct("design_rule", f"{rule['id']}.{f}", out[f])
    return out


def run_review(db, root: Path, only: str | None = None, unit: str | None = None, rules: list | None = None, plant: Plant | None = None) -> dict:
    rules = [translated(r) for r in (rules if rules is not None else load_rules(root)) if r.get("enabled", True) and (not only or r["id"] == only)]
    plant = plant or Plant(db)
    findings = []

    def add(rule, tag, title, note="", role="", attr="", state="open", missing=None, detail=""):
        item = plant.items[tag]
        fix = str(rule.get("fix") or "").replace("{tag}", tag).replace("{role}", role).replace("{attr}", attr)      # 0.15.86 (point 69)
        key = "|".join(x for x in (rule["id"], tag, role or attr or detail) if x)
        findings.append({"rule": rule["id"], "severity": rule.get("severity", "warning"), "tag": tag, "name": item["name"], "unit": item["unit"],
                         "message": title, "why": rule.get("why", ""), "key": key, "state": state, "origin": rule.get("origin", "standard"),
                         **({"draft": True} if rule.get("draft") else {}), **({"missing": missing} if missing else {}),
                         **({"asks": rule["asks"]} if rule.get("asks") else {}), "covers": covers_print(plant, tag, rule),
                         **({"note": note} if note else {}), **({"fix": fix} if fix else {}),
                         **({"exceptions": rule["exceptions"]} if rule.get("exceptions") else {}),          # 0.15.105: for a person and an AI
                         **({"refs": drc.refs(rule)} if drc.refs(rule) else {})})

    def not_verifiable(rule, tag, missing: list, note=""):
        text = _("{title} — not verifiable: {missing} missing").format(title=rule["title"], missing=", ".join(missing))
        add(rule, tag, text, note, state="not_verifiable", missing=missing)

    for rule in rules:
        kind = rule["type"]
        if kind == "text_only":                                 # point 71: for an AI's review, never a finding of the program
            continue
        classes = set(rule.get("class") or [])
        for tag, item in sorted(plant.items.items()):
            if (item["class_code"] not in classes and "*" not in classes) or (unit and item["unit"] != unit):
                continue
            ok, note = _applies(plant, tag, rule)
            if not ok or _met_by_unless(plant, tag, rule):
                continue
            through = set(rule.get("through") or WALK_THROUGH)
            if kind == "along_line":
                down = rule.get("direction", "downstream") != "upstream"
                found, walked = plant.along(tag, down, set(rule.get("expect") or []), set(rule.get("through") or []))
                if not found:
                    extra = note if walked else _("no line on that side yet")
                    add(rule, tag, rule["title"], extra)
            elif kind in ("component_role", "needs_role"):
                for role in rule.get("roles") or []:
                    if role not in plant.roles.get(tag, set()):
                        add(rule, tag, rule["title"].replace("{role}", role), note, role=role)
            elif kind == "role_on_line":                        # point 71: the nozzle of the role has its line
                for role in rule.get("roles") or []:
                    if role not in plant.line_roles.get(tag, set()):
                        add(rule, tag, rule["title"].replace("{role}", role), note, role=role)
            elif kind == "needs_alarm":
                if not (plant.alarms.get(tag, set()) & set(rule.get("types") or [])):
                    add(rule, tag, rule["title"], note)
            elif kind == "needs_attr":
                if plant.line_roles.get(tag, set()) & set(rule.get("unless_line") or []):
                    continue                                    # 0.16.38 (issue #8): the line says where it goes (a relief valve's outlet)
                for key in rule.get("attrs") or []:
                    if plant.attrs.get(tag, {}).get(key) in (None, ""):
                        add(rule, tag, rule["title"].replace("{attr}", key), note, attr=key)
            elif kind == "line_spec":                           # 0.15.49 (point 42)
                for what, text in line_spec_findings(plant, tag):
                    if what in (rule.get("check") or ("dn", "rating", "connection", "material")):
                        add(rule, tag, rule["title"].replace("{finding}", text), note, detail=what)
            elif kind == "needs_mounted":
                if not any(plant.cls(t) in set(rule.get("expect") or []) for t in plant.mounted.get(tag, [])):
                    add(rule, tag, rule["title"], note)
            elif kind == "relief_before_closing":               # point 71
                relief, closing = set(rule.get("relief") or RELIEF), set(rule.get("closing") or CLOSING)
                st = plant.stretch(tag, True, closing, through)
                if not st["lines"]:
                    not_verifiable(rule, tag, [_("a line from the outlet")], note)
                elif st["stops"] and not any(plant.cls(t) in relief for t in st["items"]):
                    add(rule, tag, rule["title"].replace("{closing}", ", ".join(sorted(set(st["stops"])))), note)
            elif kind == "relief_setting":                      # point 71: the set pressure of the relief device against the item's
                relief = set(rule.get("relief") or RELIEF)
                st = plant.stretch(tag, True, set(rule.get("closing") or CLOSING), through)
                devices = sorted({t for t in st["items"] if plant.cls(t) in relief})
                if not devices:
                    continue
                attr = rule.get("attr") or "relief_set_pressure"
                mine = plant.attrs.get(tag, {}).get(attr)
                for dev in devices:
                    dkey = "burst_pressure" if plant.cls(dev) == "PSE" else "set_pressure"
                    theirs = plant.attrs.get(dev, {}).get(dkey)
                    missing = ([f"{tag}.{attr}"] if mine in (None, "") else []) + ([f"{dev}.{dkey}"] if theirs in (None, "") else [])
                    if missing:
                        not_verifiable(rule, tag, missing, note)
                        continue
                    a, b = _number(mine), _number(theirs)
                    ua, ub = plant.uoms.get(tag, {}).get(attr, ""), plant.uoms.get(dev, {}).get(dkey, "")
                    if a is None or b is None or (ua and ub and ua != ub):
                        not_verifiable(rule, tag, [_("comparable values ({a} {ua}, {b} {ub})").format(a=mine, ua=ua, b=theirs, ub=ub)], note)
                    elif abs(a - b) > 1e-9:
                        add(rule, tag, rule["title"].replace("{device}", dev).replace("{value}", f"{theirs} {ub}".strip()).replace("{mine}", f"{mine} {ua}".strip()),
                            note, detail=dev)
            elif kind == "needs_instrument":                    # point 71: an instrument on the equipment the lines reach
                down = rule.get("side", "upstream") == "downstream"
                expect, alarms = set(rule.get("expect") or []), set(rule.get("alarm_types") or [])
                st = plant.stretch(tag, down, set(), through)
                if not st["lines"]:
                    not_verifiable(rule, tag, [_("a line on that side")], note)
                    continue
                where = [tag] + st["ends"] + [t for t in st["items"]]
                carried = [t for w in where for t in plant.mounted.get(w, [])] + st["items"]
                good = [t for t in carried if plant.cls(t) in expect and (not alarms or plant.cls(t).endswith("S") or plant.alarms.get(t, set()) & alarms)]
                if not good:
                    add(rule, tag, rule["title"].replace("{where}", ", ".join(st["ends"]) or _("the line")), note)
            elif kind == "forbids":                             # point 71
                st = plant.stretch(tag, rule.get("direction", "downstream") != "upstream", set(), through | set(rule.get("classes") or []))
                bad = sorted({t for t in st["items"] if plant.cls(t) in set(rule.get("classes") or [])})
                if bad:
                    add(rule, tag, rule["title"].replace("{found}", ", ".join(bad)), note)
            elif kind == "attr_limit":                          # point 71: only against a limit that is given
                attr = rule.get("attr") or ""
                val = plant.attrs.get(tag, {}).get(attr)
                lim_max = rule.get("max")
                if rule.get("limit_attr"):
                    lim_max = plant.attrs.get(tag, {}).get(rule["limit_attr"]) or lim_max
                lim_min = rule.get("min")
                if lim_max in (None, "") and lim_min in (None, ""):
                    add(rule, tag, rule.get("asks") or rule["title"], note, state="to_confirm")
                    continue
                if val in (None, ""):
                    not_verifiable(rule, tag, [rule.get("missing") or attr], note)
                    continue
                v = _number(val)
                if v is None:
                    not_verifiable(rule, tag, [_("a number in {attr}").format(attr=attr)], note)
                elif (lim_max not in (None, "") and _number(lim_max) is not None and v > _number(lim_max)) or \
                     (lim_min not in (None, "") and _number(lim_min) is not None and v < _number(lim_min)):
                    add(rule, tag, rule["title"].replace("{value}", str(val)).replace("{max}", str(lim_max or "")).replace("{min}", str(lim_min or "")), note)
            elif kind == "safety_changed":                      # point 71: a safety value changed after its reference
                for key, mark in sorted(plant.safety.get(tag, {}).items()):
                    if not mark.get("log"):
                        continue
                    last = mark["log"][-1]
                    text = rule.get("asks") or rule["title"]
                    text = text.replace("{key}", key).replace("{ref}", str(mark.get("ref", ""))).replace("{from}", str(last.get("from", ""))).replace(
                        "{to}", str(last.get("to", ""))).replace("{reason}", str(last.get("reason", "")))
                    add(rule, tag, text, note, attr=key, state="to_confirm")
                    findings[-1]["covers"] = dict(findings[-1]["covers"], **{key: plant.attrs.get(tag, {}).get(key, ""), "ref": mark.get("ref", "")})
            elif kind == "confirm":                             # point 71: "checked?" — open until a person confirms
                add(rule, tag, rule.get("asks") or rule["title"], note, state="to_confirm")
    if root:
        apply_decisions(findings, read_decisions(root).get("decisions", []))
    order = {s: i for i, s in enumerate(reversed(SEVERITIES))}
    findings.sort(key=lambda f: (order[f["severity"]], f["unit"], f["tag"], f["rule"]))
    return {"rules": len(rules), "items": len(plant.items), "findings": findings,
            "open": sum(1 for f in findings if f["state"] not in ("decided",)),
            "decided": sum(1 for f in findings if f["state"] == "decided"),
            "reopened": sum(1 for f in findings if f["state"] == "reopened"),
            "by_rule": {r["id"]: sum(1 for f in findings if f["rule"] == r["id"]) for r in rules},
            "not_verifiable": sum(1 for f in findings if f["state"] == "not_verifiable"),
            "to_confirm": sum(1 for f in findings if f["state"] == "to_confirm")}


@op("review", "read", "The review of the P&ID against the rules of good practice (check valve after a pump, isolation valves, vents and drains, "
                      "alarms, fail positions): observations for a person, nothing is changed. Present them; do not correct them unasked. Each "
                      "finding has why (what breaks without it), exceptions (when it does not apply: a person accepts it with that reason) "
                      "and refs (standards by number, where the rule comes from): explain an observation with them.", group="review",
    params={"rule": {"type": "string", "description": "only this rule (operation review_rules lists them)"},
            "unit": {"type": "string", "description": "only this unit (cell + unit)"}})
def review(ws, p, preview):
    return {"data": run_review(ws.db, ws.root, p.get("rule"), p.get("unit"))}


@op("review_rules", "read", "The rules the review applies: the standard ones and those of this project, switched on or off.", group="review")
def review_rules(ws, p, preview):
    rules, problems = load_rules(ws.root, with_problems=True)
    keys = ("id", "type", "severity", "class", "variant", "where", "unless", "title", "why", "asks", "covers", "draft", "origin", "fields", "enabled",
            "exceptions", "see", "confidence", "source", "withdrawn")
    return {"data": {"rules": [{k: r.get(k) for k in keys if r.get(k) is not None} for r in rules], "project_file": PROJECT_FILE.as_posix(),
                     "library_file": "<roles library>/" + drc.LIBRARY_FILE.as_posix(), "old_project_file": PROJECT_RULES.as_posix(),
                     **({"problems": problems} if problems else {})}}


@op("review_decide", "write", "A person's decision on a finding of the review, or on a finding of the check that has a key: accept it with a reason, confirm a 'checked?' (rule of type confirm), "
                              "remove a decision (it goes to the trash of the decisions) or restore one. An AI never decides: its call becomes a "
                              "proposal the user accepts or rejects in the assistant strip — say what you propose and why.", group="review",
    params={"key": {"type": "string", "description": "the key of the finding (review gives it), or of the decision to remove"},
            "what": {"type": "string", "enum": ["accept", "confirm", "remove", "restore"]},
            "text": {"type": "string", "description": "the reason (needed to accept): e.g. relief integral, see the datasheet"},
            "index": {"type": "integer", "description": "restore: the number of the removed decision (review_decisions lists them)"}},
    required=("what",))
def review_decide(ws, p, preview):
    from datetime import datetime
    what = p.get("what")
    key = str(p.get("key") or "").strip()
    text = str(p.get("text") or "").strip()
    data = read_decisions(ws.root)
    who = ws.actor.approved_by or ws.actor.name
    now = datetime.now().isoformat(timespec="minutes")
    if what in ("accept", "confirm"):
        if not key:
            raise OpError("missing_parameter", _("key: the key of the finding (review gives it)"))
        if key.startswith("check:"):                  # a finding of the Check that has a key (interlock_check.py)
            from .read import _issues
            found = next((dict(i, rule=i["code"], tag=", ".join(i["tags"][:1]), state="open") for i in _issues(ws.db) if i.get("key") == key), None)
        else:
            found = next((f for f in run_review(ws.db, ws.root)["findings"] if f["key"] == key), None)
        if found is None:
            raise OpError("no_finding", _("no finding of the review has the key {key} now — review lists them").format(key=key))
        if what == "accept" and not text:
            raise OpError("reason_needed", _("accepting a finding needs its reason (text): what makes it right as it is"))
        if what == "confirm" and found["state"] not in ("to_confirm", "reopened"):
            raise OpError("not_to_confirm", _("{key} is not a question to confirm (rule of type confirm): accept it with a reason instead").format(key=key))
        rec = {"key": key, "rule": found["rule"], "tag": found["tag"], "what": "accepted" if what == "accept" else "confirmed", "text": text,
               "by": who, "on": now, "covers": found.get("covers") or {}}
        change = (_("{tag}: {message} — accepted: {text}") if what == "accept" else _("{tag}: {message} — confirmed{text}")).format(
            tag=found["tag"], message=found["message"], text=text if what == "accept" else (": " + text if text else ""))
    elif what == "remove":
        rec = next((d for d in data["decisions"] if d.get("key") == key), None)
        if rec is None:
            raise OpError("no_decision", _("no decision has the key {key}").format(key=key))
        change = _("decision on {key} removed (to the trash of the decisions: restore brings it back)").format(key=key)
    else:
        idx = p.get("index")
        if idx is None or not (0 <= int(idx) < len(data["removed"])):
            raise OpError("bad_index", _("index: the number of a removed decision, 0 to {n}").format(n=max(len(data["removed"]) - 1, 0)))
        rec = data["removed"][int(idx)]
        change = _("decision on {key} restored").format(key=rec.get("key"))
    if preview:
        return {"changes": [change]}
    if ws.actor.restricted:                        # an AI never decides: its call becomes a proposal for the user
        from . import requests as rq
        from . import assistant as asst
        req = rq.add(ws.root, "review_decide", p, ws.actor.name, [change], kind="proposal", stamp=asst.files_stamp(ws.root))
        return {"changes": [], "data": {"needs_approval": True, "proposal": True, "request": req["id"], "would": [change]},
                "warnings": [_("Nothing was decided. An AI does not accept or confirm a finding of the review: proposal {n} waits for the user in the "
                               "assistant strip (Accept / Reject). Tell the user what you propose and why.").format(n=req["id"])]}
    if what in ("accept", "confirm"):
        old = [d for d in data["decisions"] if d.get("key") == key]
        data["decisions"] = [d for d in data["decisions"] if d.get("key") != key] + [rec]
        data["removed"] += [dict(d, removed_by=who, removed_on=now) for d in old]
    elif what == "remove":
        data["decisions"] = [d for d in data["decisions"] if d.get("key") != key]
        data["removed"].append(dict(rec, removed_by=who, removed_on=now))
    else:
        data["removed"].pop(int(p["index"]))
        rec = {k: v for k, v in rec.items() if k not in ("removed_by", "removed_on")}
        data["decisions"] = [d for d in data["decisions"] if d.get("key") != rec.get("key")] + [rec]
    write_decisions(ws.root, data)
    return {"changes": [change], "data": {"decision": rec}}


@op("review_decisions", "read", "The decisions of the persons on the findings of the review, and the removed ones (with their number for restore).", group="review")
def review_decisions(ws, p, preview):
    data = read_decisions(ws.root)
    return {"data": {"decisions": data["decisions"], "removed": [dict(d, index=i) for i, d in enumerate(data["removed"])], "file": DECISIONS_FILE.as_posix()}}


@op("design_rule_set", "write", "Writes a difference in a level of the design rules (library or project): switch a rule off or back on, change fields of a "
                                "rule, add a new one (with class, type, title), or take back what the level wrote for a rule (reset). The library is shared "
                                "between projects: what an AI writes there waits for a person (a request). Preview first.", group="review",
    params={"level": {"type": "string", "enum": ["library", "project"], "description": "default project"},
            "id": {"type": "string", "description": "the id of the rule (a new one: lower case words with -)"},
            "class": {"type": "string", "description": "a new rule: the class code(s), separated by spaces"},
            "fields": {"type": "object", "description": "the fields to write: type, severity, title, why, where, unless, expect, roles, asks, covers…"},
            "enabled": {"type": "boolean", "description": "false switches the rule off in this level, true back on"},
            "reset": {"type": "boolean", "description": "take back everything this level wrote for the rule"}},
    required=("id",))
def design_rule_set(ws, p, preview):
    import copy
    level = (p.get("level") or "project").strip().lower()
    if level not in ("library", "project"):
        raise OpError("bad_option", _("level: library or project"))
    rid = str(p.get("id") or "").strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,60}", rid):
        raise OpError("bad_id", _("the id of a rule is lower case letters, digits and -: {id}").format(id=rid))
    try:
        data, path = drc.read_level(ws.root, None, level)
    except (ValueError, drc.RulesError) as e:
        raise OpError("no_library", str(e)) from None
    before = copy.deepcopy(data)
    rules = {r["id"]: r for r in load_rules(ws.root)}
    changes = []
    where_key = next((k for k, v in (data.get("classes") or {}).items() if rid in (v or {})), None)
    if p.get("reset"):
        if where_key:
            del data["classes"][where_key][rid]
        data["disable"] = [x for x in data.get("disable") or [] if x != rid]
        data["enable"] = [x for x in data.get("enable") or [] if x != rid]
        changes.append(_("{level}: what it wrote for {id} taken back").format(level=level, id=rid))
    fields = p.get("fields") or {}
    if not isinstance(fields, dict):
        raise OpError("wrong_type", _("fields: a record {field: value}"))
    bad = sorted(k for k in fields if k not in drc.FIELDS)
    if bad:
        raise OpError("unknown_parameter", _("fields not known in a design rule: {names}").format(names=", ".join(bad)))
    if fields:
        if rid not in rules and not where_key:
            cls = str(p.get("class") or fields.get("class") and " ".join(fields["class"]) or "").strip().upper()
            if not cls or fields.get("type") not in drc.TYPES or not fields.get("title"):
                raise OpError("missing_parameter", _("a new rule needs class, and in fields a type among {types} and a title").format(types=", ".join(drc.TYPES)))
            for c in cls.split():
                if not ws.db.class_known(c):
                    raise OpError("unknown_class", _("'{code}' is not a class of the catalog (operation classes lists them)").format(code=c))
            where_key = cls
            changes.append(_("{level}: new rule {id} for {cls}").format(level=level, id=rid, cls=cls))
        else:
            where_key = where_key or " ".join((rules.get(rid) or {}).get("class") or []) or "*"
            changes.append(_("{level}: {id} — {fields}").format(level=level, id=rid, fields=", ".join(f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in fields.items())))
        data.setdefault("classes", {}).setdefault(where_key, {}).setdefault(rid, {}).update(copy.deepcopy(fields))
    if p.get("enabled") is not None:
        if rid not in rules and not fields:
            raise OpError("unknown_rule", _("no design rule has the id {id} — review_rules lists them").format(id=rid))
        on = bool(p["enabled"])
        data["disable"] = [x for x in data.get("disable") or [] if x != rid] + ([] if on else [rid])
        data["enable"] = [x for x in data.get("enable") or [] if x != rid]
        if on and not {r["id"]: r for r in drc.load(ws.root, replace={level: data})}.get(rid, {}).get("enabled", True):
            data["enable"].append(rid)                  # a level below switched it off: this level switches it back on
        changes.append((_("{level}: {id} switched on") if on else _("{level}: {id} switched off")).format(level=level, id=rid))
    if not changes:
        raise OpError("missing_parameter", _("nothing to write: give fields, enabled or reset"))
    if data == before:
        return {"changes": [_("nothing changes: the level already says so")]}
    problems = drc.load(ws.root, replace={level: data}, with_problems=True)[1]
    problems = [x for x in problems if x.startswith(level + ":") and rid in x]
    if problems:
        raise OpError("bad_rules", "; ".join(problems))
    if preview:
        return {"changes": changes}
    if level == "library" and ws.actor.restricted:      # shared between projects: an AI's write waits for a person
        from . import requests as rq
        req = rq.add(ws.root, "design_rule_set", p, ws.actor.name, changes)
        return {"changes": [], "data": {"needs_approval": True, "request": req["id"], "would": changes},
                "warnings": [_("Nothing was changed. The library of design rules is shared between projects, so a person has to approve this: request {n} "
                               "is waiting (the page Requests of the dashboard, or: openpnid approve {n}). Tell the user what it does and why.").format(n=req["id"])]}
    drc.write_level(path, data)
    return {"changes": changes, "data": {"file": path.as_posix()}}
