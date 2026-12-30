"""0.14.0 — operations that only read: the answers an AI (or a script) needs without reading the whole model files."""

from __future__ import annotations

import json
import re

from ..db import PKG_DIR
from ..i18n import _
from . import connections as cn
from .core import OpError, op
from .guided import ConnectGuide

TAG_IN_TEXT = re.compile(r"\b\d{5}[A-Z]{2,4}\d{3}\b")
LINE_IN_TEXT = re.compile(r"\bline (\d{4})\b")


_CODE_MATCHERS: list | None = None


def code_of(message: str) -> str:
    """0.16.5 (decision D11): the stable code of a finding of the Check ('area.what', openpnid/check_codes.json, kept by
    gen/make_check_codes.py) — the template whose text (in the language of the program) the message begins with, the longest
    first; '' for a message no template knows (a plugin's, an older one)."""
    global _CODE_MATCHERS
    if _CODE_MATCHERS is None:
        f = PKG_DIR / "check_codes.json"
        table = json.loads(f.read_text(encoding="utf-8")).get("codes", {}) if f.exists() else {}
        rows = []
        for code, template in table.items():
            text = _(template)
            parts = re.split(r"\{[^{}]*\}", text)
            if len("".join(parts).strip()) < 6:
                continue                                  # too little fixed text to tell it from others
            rx = "(?:.+?)".join(re.escape(x) for x in parts)
            rows.append((len("".join(parts)), code, re.compile(rx, re.S)))
        _CODE_MATCHERS = [(c, rx) for _n, c, rx in sorted(rows, key=lambda r: -r[0])]
    msg = message[5:].strip() if message.startswith("warn:") else message
    for code, rx in _CODE_MATCHERS:
        if rx.match(msg):
            return code
    return ""


# The findings that only say "proposed, no person confirmed it yet": in a project an AI built they are most of the list, and hide the others
PROPOSED_CODES = ("pfd.proposed_attribute_validated", "control.control_row_proposed_ai_confirmed", "piping.line_fields_proposed_ai_confirmed",
                  "piping.line_value_proposed_ai_confirmed")


def split_proposed(found: list) -> tuple[list, list]:
    """(the findings to look at, those that only wait for a confirmation) — counted and shown apart everywhere."""
    return [i for i in found if i.get("group") != "proposed"], [i for i in found if i.get("group") == "proposed"]


def _decide(db, found: list) -> tuple[list, list]:
    """(the findings left, the accepted ones): a finding of the Check with a key that a person accepted with a reason
    (review_decide) is not shown again, unless what it was accepted for has changed — then it is back, and says so."""
    if not any(i.get("key") for i in found):
        return found, []
    from .review import apply_decisions, read_decisions
    try:
        decisions = read_decisions(db.root).get("decisions", [])
    except OpError:                                    # a decisions file that does not read hides nothing
        return found, []
    apply_decisions([i for i in found if i.get("key")], decisions)
    return [i for i in found if i.get("state") != "decided"], [i for i in found if i.get("state") == "decided"]


def accepted_issues(db) -> list[dict]:
    """The findings of the Check a person accepted with a reason: never lost, shown apart."""
    return _decide(db, _issues(db))[1]


def issues(db) -> list[dict]:
    """The Check as data, without the findings a person accepted (accepted_issues has them)."""
    return _decide(db, _issues(db))[0]


def _issues(db) -> list[dict]:
    """The Check as data: [{severity: error | warning, message, code, areas: [phase ids] (0.14.8), tags: [...], lines: [...]}].
    0.15.134: `code` is the stable name of the finding; 0.16.5: given by code_of() from openpnid/check_codes.json."""
    out = [{"severity": "warning", "message": m, "code": getattr(m, "code", "") or "", "areas": [], "tags": [], "lines": []}
           for m in unloaded_models(db) + plugin_warnings(db)]
    for text in db.check():
        warn = text.startswith("warn:")
        msg = text[5:].strip() if warn else text
        out.append({"severity": "warning" if warn else "error", "message": msg, "code": getattr(text, "code", "") or code_of(msg),
                    "areas": list(getattr(text, "areas", ()) or ()),
                    "tags": sorted(set(TAG_IN_TEXT.findall(msg))), "lines": sorted(set(LINE_IN_TEXT.findall(msg))),
                    **({"key": text.key, "covers": text.covers} if getattr(text, "key", "") else {})})
        if out[-1]["code"] in PROPOSED_CODES:
            out[-1]["group"] = "proposed"
    return out


# 0.15.134 (prerequisite S2 of the AI operations): the flags of a behaviour that say which rows of the control model a tag can have
CONTROL_FLAGS = ("has_setpoint", "has_alarm", "has_threshold", "is_controller", "can_be_pv", "can_be_output", "can_be_interlocked")
ANY_STATE = "*"       # the state of an alarm or a threshold that holds in every state (its row of a state then overrides it)


def control_targets(db, flag: str | None = None) -> list[dict]:
    """What a row of the control model can name, from the DATABASE (the PFD loaded): first TYPICAL.role of every typical (a row
    written so holds for every instance), then the tags of the objects outside the typicals (an object of an instance is reached
    only through TYPICAL.role). With `flag` (one of CONTROL_FLAGS) only those whose behaviour has it; an unknown flag = no filter.
    [{target, name, equipment, typical: bool}] — the dashboard builds its lists from this, the operations of the control model
    check what they are given against it."""
    flag = flag if flag in CONTROL_FLAGS else None
    out = []
    for r in db.rows("SELECT typical, role, class_code, behaviour, name FROM v_typical ORDER BY typical, sort"):
        beh = r["behaviour"] or db.default_behaviour(r["class_code"])
        if flag and not db.scalar(f"SELECT {flag} FROM behaviour WHERE code = ?", (beh,)):
            continue
        out.append({"target": f"{r['typical']}.{r['role']}", "name": r["name"] or "", "equipment": "", "typical": True})
    where = "WHERE e.typical_code IS NULL" + (f" AND b.{flag} = 1" if flag else "")
    for r in db.rows(f"SELECT b.tag15p, b.name, b.equipment FROM v_behaviour b JOIN equipment e ON e.id = b.equipment_id {where} ORDER BY b.tag15p"):
        out.append({"target": r["tag15p"], "name": r["name"] or "", "equipment": r["equipment"] or "", "typical": False})
    return out


MODEL_LEVELS = (("bfd", "BFD"), ("pfd", "PFD"), ("bal", "BAL"), ("ctrl", "CTRL"), ("piping", "PIPING"), ("team", "TEAM"))


def unloaded_models(db) -> list[str]:
    """0.15.120 (point 80.3, a test with a local model): the Check reads the database, not the files — a model file never loaded, or
    changed since its last Load, is said first, so that an empty database does not answer 'OK — no issues'."""
    out = []
    for key, level in MODEL_LEVELS:
        try:
            path = db.model_path(key)
            if not path.exists():
                continue
            name = level if key in ("bfd", "pfd") else key
            if db.loaded_sha(level) in (None, "new"):              # 'new': the hash of a file that was not there
                out.append(_("the {model} model was never loaded: the Check sees only the database — Load it first ({file})")
                           .format(model=name, file=path.relative_to(db.root).as_posix()))
            elif db.changed_since_load(level, path):
                out.append(_("the {model} model changed since its last Load: the Check sees the database, not the file — Load it first ({file})")
                           .format(model=name, file=path.relative_to(db.root).as_posix()))
        except (OSError, ValueError, KeyError):
            continue
    return out


def plugin_warnings(db) -> list[str]:
    """0.15.124 (point 81): a plugin activated on this computer that cannot be used, and a plugin the project names (project.json ›
    plugins) that is not active here — its data are kept, its functions are missing."""
    try:
        from .. import plugins
        out = [_("plugin {name}: activated on this computer but not used — {error}").format(name=p.name, error=p.error) for p in plugins.broken_active()]
        active = {p.name for p in plugins.active_plugins()}
        for name in (db.config.get("plugins") or []) if isinstance(db.config.get("plugins"), list) else []:
            if str(name) not in active:
                out.append(_("the project uses the plugin {name}, not active on this computer: its data are kept, what it does is missing").format(name=name))
        return out + plugins.check_findings(getattr(db, "root", None))          # 0.15.125: what the active plugins check, named after them
    except Exception:                  # noqa: BLE001 — the Check never fails because of a plugin
        return []


def store_issues(db, found: list) -> None:
    """0.15.49 (point 38): the result of the last Check, kept in the database (meta check_report) for the forms of the objects and
    the lists of the dashboard, with its time. Never in the way: a database that cannot be written keeps the old one."""
    import datetime
    try:
        with db.con:
            db.con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('check_report', ?)",
                           (json.dumps({"at": datetime.datetime.now().isoformat(timespec="minutes"), "issues": found}, ensure_ascii=False),))
    except Exception:          # noqa: BLE001
        pass


def stored_issues(db) -> dict | None:
    """{at, issues} of the last Check (None: never run since 0.15.49)."""
    try:
        v = db.scalar("SELECT value FROM meta WHERE key = 'check_report'")
        return json.loads(v) if v else None
    except Exception:          # noqa: BLE001
        return None


def issues_of(report: dict | None, tags) -> list[dict]:
    """The findings of a stored Check that name one of the tags."""
    want = {t for t in tags if t}
    return [i for i in (report or {}).get("issues", []) if want & set(i.get("tags") or [])]


def _attr_specs(db, class_code: str) -> list[dict]:
    """The attributes the catalogs know for a class: [{key, uom, level, group, options?, help?}]."""
    f = PKG_DIR / "attr_catalog.json"
    acat = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    base = acat.get("alias", {}).get(class_code, class_code)
    cls = acat.get("classes", {}).get(base, {})
    skip = set(cls.get("exclude_common", []))
    rows = [r for r in acat.get("common", []) if r["key"] not in skip] + list(cls.get("attrs", [])) + list(acat.get("extra", {}).get(class_code, []))
    seen, out = set(), []
    for r in rows:
        if r["key"] in seen:
            continue
        seen.add(r["key"])
        rec = {k: r[k] for k in ("key", "uom", "level", "group", "options", "open", "help") if r.get(k) not in (None, "")}
        ch = option_choices(rec.get("options"))
        if ch:
            rec["choices"] = ch            # 0.15.98: the value stored, its short code and its label, apart
        out.append(rec)
    for key in sorted(db.allowed_attr_keys(class_code) - seen):
        out.append({"key": key})
    return out


_CODE_RE = re.compile(r"^\s*([A-Za-z0-9_+-]{1,8})\s*\((.+)\)\s*$")


def option_parts(option) -> tuple[str, str] | None:
    """0.15.98: 'FC (fail close)' -> ('FC', 'fail close'); an option without a short code -> None."""
    m = _CODE_RE.match(str(option))
    return (m[1], m[2].strip()) if m else None


def option_match(value, options) -> str | None:
    """0.15.98: the option of the catalog a value stands for, or None — the option itself, the same in other letter case, its short
    code ('FC', 'fc') or the words in brackets ('fail close'), when only one option has them. What is stored is the option."""
    if value is None:
        return None
    raw = str(value).strip()
    opts = [str(o) for o in options or []]
    if raw in opts:
        return raw
    low = raw.lower()
    before = lambda o: re.sub(r"\s*\(.*\)\s*$", "", o).strip()          # noqa: E731 — 'cast iron' for 'cast iron (GG25)', 'yes' for 'yes (flash point)'
    for test in (lambda o: o.lower() == low,
                 lambda o: (option_parts(o) or ("", ""))[0].lower() == low,
                 lambda o: (option_parts(o) or ("", ""))[1].lower() == low,
                 lambda o: "(" in o and before(o).lower() == low):
        hits = [o for o in opts if test(o)]
        if len(hits) == 1:
            return hits[0]
    return None


def option_choices(options) -> list[dict] | None:
    """0.15.98: [{value, code, label}] for options written 'CODE (label)' (value = what is stored, code = what may be written too)."""
    parts = [option_parts(o) for o in options or []]
    if not parts or not all(parts):
        return None
    return [{"value": str(o), "code": c, "label": lab} for o, (c, lab) in zip(options, parts)]


def attr_spec(db, class_code: str, key: str) -> dict | None:
    return next((r for r in _attr_specs(db, class_code) if r["key"] == key), None)


@op("status", "read", "Where the project stands: counts, progress (nozzles on a line, lines with their data, values confirmed…), alerts "
                      "(Check, models to load, outputs to regenerate, sheets that do not fit, requests waiting for a person) and what is "
                      "missing, each with the page of the dashboard where it is done; next: the next step of the work, the one the dashboard "
                      "proposes on top of the tab Project. Start here.", group="read")
def status(ws, p, preview):
    db = ws.db
    proj = dict(db.rows("SELECT * FROM project")[0])
    count = lambda sql: db.scalar(sql) or 0          # noqa: E731
    found = issues(db)
    from . import requests as rq
    todo = []
    orphan = cn.orphans(db)
    if orphan:
        todo.append(_("{n} nozzle(s), signal(s) or object(s) not connected: operation orphans").format(n=len(orphan)))
    proposed = count("SELECT COUNT(*) FROM attr a JOIN sub_equipment se ON se.id = a.owner_id WHERE a.owner_kind = 'sub_equipment' "
                     "AND a.status = 'proposed' AND se.status = 'active'")
    if proposed:
        todo.append(_("{n} attribute value(s) proposed and not validated by a person").format(n=proposed))
    try:                                                 # 0.17.2 (issue #43): the notes for the AI on the sheets
        from .placing import all_notes
        open_notes = sum(1 for n in all_notes(ws) if not n["done"])
    except Exception:                                    # noqa: BLE001 — a drawing that cannot be read: no count
        open_notes = 0
    if open_notes:
        todo.append(_("{n} note(s) for the AI on the sheets of the P&ID: sheet_notes").format(n=open_notes))
    from .authorisation import current
    job = current(ws.root)                         # 0.17.3: a person accepted a whole job of an AI: until when, for which session
    job = {k: job.get(k) for k in ("by", "until", "session", "actor", "note", "writes")} if job else None
    return {"data": {
        "project": {k: proj.get(k) for k in ("code", "name", "client") if k in proj},
        "counts": {"units": count("SELECT COUNT(*) FROM unit"), "equipment": count("SELECT COUNT(*) FROM equipment WHERE status = 'active'"),
                   "tagged_items": count("SELECT COUNT(*) FROM v_tag WHERE status = 'active'"), "lines": count("SELECT COUNT(*) FROM line WHERE status = 'active'"),
                   "typicals": count("SELECT COUNT(*) FROM typical")},
        "check": {"errors": sum(1 for i in found if i["severity"] == "error"),
                  "warnings": sum(1 for i in split_proposed(found)[0] if i["severity"] == "warning"),
                  "to_confirm": len(split_proposed(found)[1])},          # findings that only say: proposed, not confirmed yet
        "to_do": todo,
        "requests_waiting": [{"id": r["id"], "op": r["op"], "summary": r.get("summary", [])} for r in rq.pending(ws.root)],
        **({"authorised_job": job} if job else {}),
        **_not_carried_out(ws),
        **_status_more(ws),
    }}


def _not_carried_out(ws) -> dict:
    """0.15.99: proposals and requests that could not be carried out when the user accepted them — one sentence each for the AI."""
    from . import requests as rq
    rows = rq.failed(ws.root)
    if not rows:
        return {}
    return {"not_carried_out": [_not_carried_line(r) for r in rows]}


def _not_carried_line(r: dict) -> str:
    kind = _("proposal") if r.get("kind") == "proposal" else _("request")
    line = _("{kind} {n} ({op}) could not be carried out: {error} — read the objects again and propose the right operation").format(
        kind=kind, n=r.get("id"), op=r.get("op"), error=(r.get("error") or {}).get("message") or "?")
    return line


def _status_more(ws) -> dict:
    """0.14.4: what the tab Status shows (without the review of the P&ID: operation review)."""
    from .. import status as st
    from ..webui import cards
    files = ws.models.files
    outputs = cards.output_states(ws.db, files)
    rep = st.report(ws.db, ws.root, {k: mf.path for k, mf in files.items()}, outputs, with_review=False)
    from .. import virgil as vg
    nxt = vg.next_step(ws.db, ws.root, {k: mf.path for k, mf in files.items()}, outputs)
    return {"progress": rep["progress"], "missing": rep["missing"],
            "alerts": [{k: v for k, v in a.items() if k != "items"} for a in rep["alerts"]],
            "next": {"text": nxt["text"], "page": nxt.get("link") or "/", "step": nxt.get("step", "")} if nxt else None}      # a button (post): on the tab Project


@op("check", "read", "The consistency checks of the project, as data: every error and warning with its stable code, the tags and lines it names, "
                     "and `fixes`: the ids of the corrections that answer it (carry one out with the operation fix, preview first). A finding with a `key` can "
                     "be accepted by a person with a reason (review_decide): it is then in `accepted`, not in `issues`. The findings with group `proposed` only say that a value waits "
                     "for a person's confirmation: `counts` has them apart; look at the others first.", group="read")
def check(ws, p, preview):
    found, accepted = _decide(ws.db, _issues(ws.db))
    try:                                       # 0.16.11 (rest of point 73): the Fix… of a finding, matched by its code, not by its words
        from .fixes import find, for_message
        fx = find(ws.db, {k: ws.data(k) for k in ("pfd", "piping", "ctrl", "bal") if k in ws.models.files})
        for i in found:
            ids = [f["id"] for f in for_message(fx, i["message"], i.get("code") or "")]
            if ids:
                i["fixes"] = ids
    except Exception:          # noqa: BLE001 — a model file in a shape the finder does not know: the findings without their corrections
        pass
    look, wait = split_proposed(found)
    counts = {"errors": sum(1 for i in look if i["severity"] == "error"), "warnings": sum(1 for i in look if i["severity"] == "warning"), "to_confirm": len(wait)}
    return {"data": {"counts": counts, "issues": look + wait, **({"accepted": accepted} if accepted else {})}}


@op("units", "read", "The cells and units of the project with their codes and names (a new equipment goes into one of them).", group="read")
def units(ws, p, preview):
    rows = ws.db.rows("SELECT c.code || u.code AS unit, c.code AS cell, u.code, u.name, (SELECT COUNT(*) FROM equipment e WHERE e.unit_id = u.id AND e.status = 'active') AS n "
                      "FROM unit u JOIN cell c ON c.id = u.cell_id ORDER BY 1")
    return {"data": {"units": [{"unit": r["unit"], "cell": r["cell"], "code": r["code"], "name": r["name"], "equipment": r["n"]} for r in rows]}}


@op("equipment", "read", "Every equipment with its id, unit, typical and tagged items (tag, class, name).", group="read",
    params={"unit": {"type": "string", "description": "only this unit (cell + unit, e.g. 30010)"}})
def equipment(ws, p, preview):
    db = ws.db
    out = []
    for e in db.rows("SELECT e.id, e.name, e.description, e.typical_code, e.n, c.code || u.code AS unit FROM equipment e JOIN unit u ON u.id = e.unit_id "
                     "JOIN cell c ON c.id = u.cell_id WHERE e.status = 'active' ORDER BY unit, e.id"):
        if p.get("unit") and e["unit"] != p["unit"]:
            continue
        items = db.rows("SELECT t.tag15p, se.class_code, se.name FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                        "WHERE se.equipment_id = ? AND se.status = 'active' AND t.status = 'active' ORDER BY t.tag15p", (e["id"],))
        out.append({"id": e["id"], "unit": e["unit"], "name": e["name"], "description": e["description"] or "", "typical": e["typical_code"], "n": e["n"],
                    "items": [{"tag": i["tag15p"], "class": i["class_code"], "name": i["name"]} for i in items]})
    return {"data": {"equipment": out}}


@op("describe", "read", "Everything about one tagged item: class, attributes with their status, nozzles and what each is joined to, what it is "
                        "mounted on or drives, its lines, setpoints, alarms, thresholds and loops.", group="read",
    params={"tag": {"type": "string", "description": "15P tag, e.g. 30010PU001"}}, required=("tag",))
def describe(ws, p, preview):
    db, tag = ws.db, p["tag"].strip()
    r = ws.tag_row(tag)
    if r is None:
        raise OpError("unknown_tag", _("'{tag}' is not the tag of a loaded item").format(tag=tag))
    se = db.rows("SELECT * FROM sub_equipment WHERE id = ?", (r["sid"],))[0]
    beh = db.rows("SELECT * FROM v_behaviour WHERE tag15p = ?", (tag,))
    attrs = {}
    from ..db import safety_of_row
    for a in db.rows("SELECT * FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = ? ORDER BY key", (r["sid"],)):
        attrs[a["key"]] = {k: a[k] for k in ("value", "uom", "source", "status", "target", "vmin", "vmax") if a[k] not in (None, "")}
        if safety_of_row(a):                       # point 71: a safety requirement on the value — an AI never changes it
            attrs[a["key"]]["safety"] = safety_of_row(a)
    guide = ConnectGuide(db, ws.data("pfd"), ws.data("piping"))
    joined = guide.status(tag)
    comps = []
    for c in db.rows("SELECT name, kind, direction, role, rank, description FROM component WHERE sub_equipment_id = ? ORDER BY id", (r["sid"],)):
        st = joined.get(c["name"]) or {}
        comps.append({"name": c["name"], "kind": c["kind"], "role": c["role"] or "", "direction": c["direction"] or "", "description": c["description"] or "",
                      **{k: v for k, v in st.items() if k in ("state", "line", "other", "item", "host") and v not in (None, "")}})
    tag_of = lambda sid: db.scalar("SELECT tag15p FROM v_tag WHERE sub_equipment_id = ? AND status = 'active'", (sid,)) if sid else None      # noqa: E731
    mounted = db.rows("SELECT host, host_kind FROM v_mounted WHERE item = ?", (tag,))
    lines = db.rows("SELECT number4, from_label, to_label, service, dn, pipe_class, inline_items FROM v_line WHERE status = 'active' AND "
                    "(from_tag = ? OR to_tag = ? OR ',' || REPLACE(COALESCE(inline_items, ''), ' ', '') || ',' LIKE ?) ORDER BY number", (tag, tag, f"%,{tag},%"))
    out = {
        "tag": tag, "status": r["status"], "class": r["class_code"], "name": r["name"], "service": se["service"] or "",
        "equipment": {"id": r["equipment_id"], "name": r["equipment"], "typical": r["typical_code"], "role": r["role"]},
        "behaviour": beh[0]["behaviour"] if beh else se["behaviour"],
        "attributes": attrs, "components": comps,
        "mounted_on": mounted[0]["host"] if mounted else None,
        "drives": tag_of(se["drives_id"]), "driven_by": [x["tag15p"] for x in db.rows(
            "SELECT t.tag15p FROM sub_equipment d JOIN v_tag t ON t.sub_equipment_id = d.id WHERE d.drives_id = ? AND d.status = 'active'", (r["sid"],))],
        "lines": [{"number": ln["number4"], "from": ln["from_label"], "to": ln["to_label"], "service": ln["service"], "dn": ln["dn"],
                   "pipe_class": ln["pipe_class"], "inline": ln["inline_items"] or ""} for ln in lines],
        "setpoints": [{k: s[k] for k in ("state", "value", "uom", "mode")} for s in db.rows("SELECT * FROM v_setpoint WHERE tag15p = ? ORDER BY state_sort", (tag,))],
        "alarms": [{k: a[k] for k in ("state", "type", "value", "uom", "delay_s", "used", "sys_reaction")} for a in db.rows("SELECT * FROM v_alarm WHERE tag15p = ? ORDER BY state_sort, type", (tag,))],
        "thresholds": [{k: t[k] for k in ("state", "code", "condition", "value", "uom", "action", "next_state")} for t in db.rows("SELECT * FROM v_threshold WHERE tag15p = ? ORDER BY state_sort", (tag,))],
        "loops": [{k: lp[k] for k in ("controller", "pv", "output", "range_low", "range_high", "action")} for lp in db.rows(
            "SELECT * FROM v_loop WHERE controller = ? OR pv = ? OR output = ?", (tag, tag, tag))],
    }
    try:                                                        # 0.16.55 (issue #31): new or existing, and where it comes from
        sc = db.rows("SELECT scope, scope_from FROM v_scope WHERE kind = 'item' AND sub_equipment_id = ?", (r["sid"],))
    except Exception:                                           # noqa: BLE001 — a database of before 0.16.55, not upgraded yet
        sc = []
    if sc:
        out["scope"] = {"scope": sc[0]["scope"], "from": {"own": "own", "equipment": "equipment", "default": "default"}[sc[0]["scope_from"]]}
    found = issues_of(stored_issues(db), [tag])                 # 0.15.93: what the last Check said of it (the view of the object in the chat)
    if found:
        out["check_findings"] = found
    if r["typical_code"]:
        out["note"] = _("an object of an instance of the typical {code}: what it is belongs to the typical (role {role}) and is the same in every instance")\
            .format(code=r["typical_code"], role=r["role"])
    return {"data": out}


@op("orphans", "read", "What is not connected yet: nozzles without a line, in-line objects on no line, signals and power not wired, objects to mount, "
                       "battery limits without a line — each with the reference to use in connect or mount.", group="read",
    params={"unit": {"type": "string", "description": "only this unit (cell + unit)"}, "kind": {"type": "string", "description": "nozzle | inline | signal | electrical | mount | terminal"}})
def orphans(ws, p, preview):
    rows = [r for r in cn.orphans(ws.db) if (not p.get("unit") or r["unit"] == p["unit"]) and (not p.get("kind") or r["kind"] == p["kind"])]
    return {"data": {"orphans": [{k: r[k] for k in ("ref", "kind", "class", "item", "equipment", "unit", "role", "direction", "service")} for r in rows]}}


@op("classes", "read", "The class codes of the catalog (PU pump, TK tank, TT temperature transmitter…) by category. A class code is never invented.", group="read")
def classes(ws, p, preview):
    out = []
    for cat, fams in ws.db.class_tree():
        for fam, lst in fams:
            for code, desc in lst:
                out.append({"class": code, "description": desc, "category": cat, "family": fam or "", "behaviour": ws.db.default_behaviour(code)})
    return {"data": {"classes": out, "inline_classes": sorted(ws.db.catalog.get("inline_classes", []))}}


@op("class_info", "read", "What the catalog says of one class: the attributes it accepts (key, unit of measure, allowed options) and its standard "
                          "components (nozzles, shafts, signals) with their roles.", group="read",
    params={"class": {"type": "string", "description": "class code, e.g. PU"}}, required=("class",))
def class_info(ws, p, preview):
    code = p["class"].strip().upper()
    if not ws.db.class_known(code):
        raise OpError("unknown_class", _("'{code}' is not a class of the catalog (operation classes lists them)").format(code=code))
    rules = [{k: r.get(k) for k in ("role", "level", "kind", "direction", "name") if r.get(k) is not None} for r in ws.db.component_rules(code)]
    from ..db import class_roles
    others = sorted((class_roles(ws.db.ccat, code) or set()) - {r["role"] for r in rules})       # 0.15.86: the roles of its variants (jacketed…)
    return {"data": {"class": code, "behaviour": ws.db.default_behaviour(code), "attributes": _attr_specs(ws.db, code),
                     "components": rules, "other_roles": others, "levels": {"R": "required", "D": "default", "O": "optional"}}}


def services_of(db) -> list[dict]:
    """0.15.86 (point 69): the line services the project knows — the base codes of the program and the project's own — with their
    title and style group."""
    return [{"code": r["code"], "title": r["title"], "group": r["grp"], "own": bool(r["project"])}
            for r in db.rows("SELECT code, title, grp, project FROM line_service ORDER BY project, sort, code")]


def service_problem(db, service: str | None) -> str | None:
    """None when `service` is empty or a known line service; else the message with the codes the project knows."""
    svc = (service or "").strip()
    if not svc or db.scalar("SELECT code FROM line_service WHERE code = ?", (svc,)) is not None:
        return None
    codes = ", ".join(r["code"] for r in services_of(db))
    return _("'{service}' is not a line service of this project — services: {codes} (operation services gives their titles)").format(service=svc, codes=codes)


@op("services", "read", "0.15.86: the line services a line can have (PROD product, LS low-pressure steam, CWS cooling water supply…): code, title, "
                        "style group, and whether the project added it. The service of connect is one of these codes; a service is never invented.",
    group="read")
def services(ws, p, preview):
    return {"data": {"services": services_of(ws.db)}}


@op("help", "read", "0.15.91: the help of OpenPnID, the same the engineer reads in the dashboard: without parameters the chapters (slug, title, "
                    "summary); `query` finds the sections that contain all its words; `chapter` returns a chapter in Markdown, or one of its sections "
                    "with `section` (the id a query returned). Read it before you explain a page, a message or a behaviour in detail — never "
                    "guess how the program behaves.", group="read",
    params={"chapter": {"type": "string", "description": "the slug of a chapter (pid, typicals, piping, how-it-behaves…)"},
            "section": {"type": "string", "description": "with chapter: the id of a section (from a query), e.g. the-parking"},
            "query": {"type": "string", "description": "words to find, e.g. 'parking lines not drawn'"}})
def help_(ws, p, preview):
    import re
    from ..webui import help as hp
    chs = hp.chapters("en")
    if (p.get("query") or "").strip():
        hits = hp.search(p["query"], "en", limit=15)
        return {"data": {"hits": [{"chapter": h["slug"], "section": h["id"], "title": h["title"], "text": h["snip"]} for h in hits]}}
    slug_ = (p.get("chapter") or "").strip()
    if not slug_:
        return {"data": {"chapters": [{"chapter": c["slug"], "title": c["title"], "summary": c["summary"], "group": c["group"]} for c in chs]}}
    ch = next((c for c in chs if c["slug"] == slug_), None)
    if ch is None:
        raise OpError("unknown_chapter", _("there is no chapter '{slug}' — chapters: {list}").format(slug=slug_, list=", ".join(c["slug"] for c in chs)))
    _meta, body = hp._read(ch["path"])
    sec = (p.get("section") or "").strip()
    if sec:
        lines, out, level = body.splitlines(), [], 0
        for ln in lines:
            m = re.match(r"^(#{1,4})\s+(.*)$", ln)
            if m and level and len(m[1]) <= level:
                break
            if m and not level and hp.slug(m[2]) == sec:
                level = len(m[1])
            if level:
                out.append(ln)
        if not out:
            raise OpError("unknown_section", _("the chapter {slug} has no section '{section}' (a query gives the ids)").format(slug=slug_, section=sec))
        body = "\n".join(out)
    return {"data": {"chapter": slug_, "title": ch["title"], "text": body.strip()}}


@op("deleted", "read", "The objects deleted from this project that can still be restored, with the index to give to restore.", group="read")
def deleted(ws, p, preview):
    from .removal import Trash
    tr = Trash(ws.data("pfd"), ws.data("piping"), ws.data("ctrl"))
    return {"data": {"deleted": [{"index": i, "what": e.get("what"), "date": e.get("date"), "by": e.get("by")} for i, e in enumerate(tr.entries())]}}


@op("requests", "read", "What an AI asked and a person has to approve (or has approved, or rejected). Status pending, done, rejected, or "
                        "failed: accepted when the project had changed and it could not be carried out — 'error' says why; read the objects "
                        "again and propose the right operation (never the same one again).", group="read")
def requests_(ws, p, preview):
    from . import requests as rq
    return {"data": {"requests": rq.all_requests(ws.root)}}
