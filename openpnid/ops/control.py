"""0.15.134 (prerequisite S8 of the AI operations) — the rows of the control model written one at a time, by their key.

The operations of the control model (setpoint_set, alarm_set, threshold_set, interlock_set, equipment_states_set: plan of the
missing AI operations, version V1) will all write a row the same way: find it by the key of its section, change the fields given,
or add it; or take it away. This module is that one way. It is not an operation: it changes the data of ctrl_model.json in
memory; the caller saves the file and runs the Load, which validates everything (db._load_ctrl) and takes the change back when
it refuses it.

The keys and the fields of each section come from webui/forms.json (the same that the dashboard's forms use): one source.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from ..i18n import _
from .core import OpError, op

FORMS = Path(__file__).resolve().parent.parent / "webui" / "forms.json"


@lru_cache(maxsize=1)
def sections() -> dict:
    """{section: {"key": [...], "fields": [...]}} of the control model."""
    spec = json.loads(FORMS.read_text(encoding="utf-8"))["files"]["ctrl"]["sections"]
    return {s: {"key": list(v.get("key") or []), "fields": [f["name"] for f in v.get("fields", [])]} for s, v in spec.items()}


def _norm(v) -> str:
    return "" if v is None else str(v).strip()


def key_of(section: str, row: dict) -> tuple:
    """The key of a row in its section, as texts ('' for a field not written: equipment_states has equipment OR typical)."""
    return tuple(_norm(row.get(k)) for k in sections()[section]["key"])


def ctrl_upsert(ctrl: dict, section: str, row: dict, remove: bool = False) -> tuple[str, dict | None]:
    """Write one row of the control model by its key. `row` has the key fields and the fields to change; a field given as None
    is taken away from the row. remove=True takes the row of that key away.
    Returns (what, row): 'added', 'changed', 'unchanged', 'removed' or 'absent' (remove of a row that is not there), and the row
    as it is now (None when removed or absent). Refuses an unknown section or field, and a row without its key."""
    spec = sections().get(section)
    if spec is None:
        raise OpError("unknown_parameter", _("the control model has no section '{section}' — sections: {list}")
                      .format(section=section, list=", ".join(sections())))
    unknown = sorted(k for k in row if k not in spec["fields"])
    if unknown:
        raise OpError("unknown_parameter", _("{section}: no field {fields} — fields: {list}")
                      .format(section=section, fields=", ".join(unknown), list=", ".join(spec["fields"])))
    key = key_of(section, row)
    if not any(key) or (len(spec["key"]) > 1 and section != "equipment_states" and not all(key)):
        raise OpError("missing_parameter", _("{section}: a row is found by {key} — give them").format(section=section, key=" + ".join(spec["key"])))
    rows = ctrl.setdefault(section, [])
    at = next((i for i, r in enumerate(rows) if isinstance(r, dict) and key_of(section, r) == key), None)
    if remove:
        if at is None:
            return "absent", None
        rows.pop(at)
        return "removed", None
    if at is None:
        new = {k: v for k, v in row.items() if v is not None}
        rows.append(new)
        return "added", new
    cur = rows[at]
    before = dict(cur)
    for k, v in row.items():
        if v is None:
            cur.pop(k, None)
        else:
            cur[k] = v
    return ("unchanged" if cur == before else "changed"), cur


# ------------------------------------------------------------------------------------------- 0.15.139: the operations (V1)
# Plan of the missing AI operations, V1; decisions of 24/12: D1 = a (a row an AI writes is 'proposed' until a person
# confirms it), D3 = yes (TYPICAL.role holds for every instance, as in the file). The Load validates every row (db._load_ctrl): an
# operation writes the row, saves, loads, and is taken back when the Load refuses or skips it.
ROW_OPS = {"setpoints": ("has_setpoint", False), "alarms": ("has_alarm", True), "thresholds": ("has_threshold", True)}


def _status(ws, p: dict) -> str | None:
    """The status a row gets: an AI writes 'proposed' (it can never confirm: section 3 of the guide); a person writes nothing (a
    person's row) or 'confirmed' (the same in the database) — a person confirming an AI's row writes status=confirmed."""
    want = str(p.get("status") or "").strip()
    if want and want not in ("proposed", "confirmed"):
        raise OpError("bad_status", _("status '{status}': proposed or confirmed").format(status=want))
    if ws.actor.is_ai:
        if want == "confirmed":
            raise OpError("ai_cannot_confirm", _("an AI does not confirm a row of the control model: a person does (status confirmed)"))
        return "proposed"
    return "proposed" if want == "proposed" else None              # confirmed = a person's row: no status in the file


def _check_target(ws, tag: str, flag: str) -> None:
    from .read import control_targets
    tag = str(tag or "").strip()
    if any(r["target"] == tag for r in control_targets(ws.db, flag)):
        return
    if any(r["target"] == tag for r in control_targets(ws.db)):
        beh = ws.db.scalar("SELECT se.behaviour FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE t.tag15p = ?", (tag,))
        raise OpError("refused", _("{tag}: its behaviour '{behaviour}' has no {flag} — this row does not belong to it").format(tag=tag, behaviour=beh or "?", flag=flag))
    r = ws.db.rows("SELECT e.typical_code, se.role FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id JOIN equipment e ON e.id = se.equipment_id "
                   "WHERE t.tag15p = ?", (tag,))
    if r and r[0]["typical_code"]:
        raise OpError("typical_instance", _("{tag} is an object of an instance of {code}: write the row for {code}.{role} — it holds for every instance")
                      .format(tag=tag, code=r[0]["typical_code"], role=r[0]["role"]))
    raise OpError("unknown_tag", _("'{tag}' is neither the tag of an object outside the typicals nor TYPICAL.role (operation control lists what a row can name)").format(tag=tag))


def _check_state(ws, state: str, any_state: bool) -> None:
    state = str(state or "").strip()
    if any_state and state == "*":
        return
    codes = [str(s.get("code")) for s in ws.data("ctrl").get("states", []) or [] if isinstance(s, dict)]
    if state not in codes:
        raise OpError("unknown_state", _("'{state}' is not a plant state of the control model — states: {list}{star}")
                      .format(state=state, list=", ".join(codes) or "-", star=" (or * = every state)" if any_state else ""))


def _write(ws, section: str, row: dict, preview: bool, what: str) -> dict:
    ctrl = ws.data("ctrl")
    if preview:
        import copy
        ctrl = copy.deepcopy(ctrl)
    done, now = ctrl_upsert(ctrl, section, row)
    change = _("{what}: {result}").format(what=what, result={"added": _("added"), "changed": _("changed"), "unchanged": _("unchanged")}[done])
    if preview or done == "unchanged":
        return {"changes": [change], "data": {"row": now, "result": done}}
    ws.save("ctrl", what)
    ws.load("ctrl")
    return {"changes": [change], "data": {"row": now, "result": done}}


def _row(p: dict, keys: tuple) -> dict:
    return {k: p[k] for k in keys if k in p and p[k] is not None}


def _refs_ok(p: dict, keys: tuple) -> None:
    """0.16.52 (issue #19): a value written as a reference reads (what it names is checked by the Load: the Load says it)."""
    from ..ctrl_refs import RefError, is_ref, parse
    for k in keys:
        if is_ref(p.get(k)):
            try:
                parse(p[k])
            except RefError as e:
                raise OpError("bad_reference", _("{name}: {error}").format(name=k, error=e)) from None
            p[k] = " ".join(str(p[k]).split())


@op("setpoint_set", "write", "0.15.139: writes the setpoint of an object (or of TYPICAL.role: every instance) in a plant state — added, or changed "
                             "where tag + state is there already — and loads the control model. Written by an AI the row is proposed until a "
                             "person confirms it.", group="control",
    params={"tag": {"type": "string", "description": "15P tag (behaviour with has_setpoint) or TYPICAL.role"},
            "state": {"type": "string", "description": "a plant state of the control model"},
            "value": {"type": "number", "description": "the value (1/0 with uom ONOFF for an active device)"},
            "uom": {"type": "string"}, "mode": {"type": "string", "description": "auto | fix_output | na | cascade"},
            "forced": {"type": "boolean"}, "starting_output": {"type": "number", "description": "a number, or a reference (0.16.52): a parameter of the object (MOIST_DB), SP, TAG.SP, TAG.PARAMETER, in a typical role.SP (0.17.6), with + or - (SP - MOIST_DB)"}, "cascade_from": {"type": "string", "description": "the master controller (mode cascade)"},
            "note": {"type": "string"}, "status": {"type": "string", "description": "a person only: confirmed"}},
    required=("tag", "state", "value"))
def setpoint_set(ws, p, preview):
    _check_target(ws, p["tag"], "has_setpoint")
    _check_state(ws, p["state"], False)
    _refs_ok(p, ("starting_output",))
    row = _row(p, ("tag", "state", "value", "uom", "mode", "forced", "starting_output", "cascade_from", "note"))
    row["status"] = _status(ws, p)
    return _write(ws, "setpoints", row, preview, _("setpoint {tag}/{state}").format(tag=p["tag"], state=p["state"]))


def _switch_alarm(ws, target: str) -> tuple[str | None, str | None]:
    """(switch_function, the type of alarm it stands for) of a switch — a tag or TYPICAL.role; (None, None) for anything else."""
    from ..db import attr_value
    value = ws.db.scalar("SELECT a.value FROM attr a JOIN v_tag t ON t.sub_equipment_id = a.owner_id WHERE a.owner_kind = 'sub_equipment' "
                         "AND a.key = 'switch_function' AND t.tag15p = ?", (target,))
    if value is None and "." in target:
        code, role = target.split(".", 1)
        for t in ws.data("pfd").get("typicals", []) or []:
            if t.get("code") == code:
                rec = next((s for s in t.get("sub", []) or [] if s.get("role") == role), {})
                value = attr_value((rec.get("attrs") or {}).get("switch_function"))
    return value, ws.db.ALARM_FOR_FUNCTION.get(str(value or "").strip())


@op("alarm_set", "write", "0.15.139: writes an alarm (LL, L, H, HH) of a probe or a calc in a plant state, or in every state (state *), and loads the "
                          "control model; used=false keeps the row but disables the alarm in that state. Written by an AI the row is proposed.",
    group="control",
    params={"tag": {"type": "string", "description": "15P tag (behaviour with has_alarm) or TYPICAL.role"},
            "state": {"type": "string", "description": "a plant state, or * (every state)"}, "type": {"type": "string", "description": "LL | L | H | HH; a switch: leave it out, it follows from its switch_function (high-high: HH)"},
            "value": {"type": "number"}, "uom": {"type": "string"}, "delay_s": {"type": "number"}, "used": {"type": "boolean"},
            "sys_reaction": {"type": "string"}, "op_reaction": {"type": "string"}, "time_to_react": {"type": "string"},
            "consequences": {"type": "string"}, "note": {"type": "string"}, "status": {"type": "string", "description": "a person only: confirmed"}},
    required=("tag", "state"))
def alarm_set(ws, p, preview):
    _check_target(ws, p["tag"], "has_alarm")
    _check_state(ws, p["state"], True)
    fn, want = _switch_alarm(ws, str(p["tag"]).strip())
    if want and p.get("type") in (None, ""):
        p = dict(p, type=want)
    elif want and p["type"] in ("LL", "L", "H", "HH") and p["type"] != want:
        raise OpError("bad_option", _("{tag} is a switch with switch_function {function}: its alarm is {want}, not {type} — also to say that it is not used "
                                      "(used false); leave type out and it is set by itself").format(tag=p["tag"], function=fn, want=want, type=p["type"]))
    if p.get("type") in (None, ""):
        raise OpError("missing_parameter", _("alarm_set: parameter(s) missing: type (LL, L, H or HH)"))
    if p["type"] not in ("LL", "L", "H", "HH"):
        raise OpError("bad_option", _("alarm type '{type}': LL, L, H or HH").format(type=p["type"]))
    row = _row(p, ("tag", "state", "type", "value", "uom", "delay_s", "sys_reaction", "op_reaction", "time_to_react", "consequences", "note"))
    if "used" in p and p["used"] is not None:
        row["used"] = 1 if p["used"] else 0
    row["status"] = _status(ws, p)
    return _write(ws, "alarms", row, preview, _("alarm {tag}/{state}/{type}").format(tag=p["tag"], state=p["state"], type=p["type"]))


@op("threshold_set", "write", "0.15.139: writes a threshold (a condition on a value that triggers an action or a change of state) or a parameter of a "
                              "CALC (kind parameter: a constant per state), and loads the control model. Written by an AI the row is proposed.",
    group="control",
    params={"tag": {"type": "string", "description": "15P tag (behaviour with has_threshold) or TYPICAL.role"},
            "state": {"type": "string", "description": "a plant state, or * (every state)"}, "code": {"type": "string", "description": "EMPTY_DONE, TANK_FULL…; a parameter: its alias"},
            "kind": {"type": "string", "description": "threshold (default) | parameter"}, "condition": {"type": "string", "description": "< | <= | > | >= | = (not for a parameter)"},
            "value": {"type": "number", "description": "a number, or a reference (0.16.52): a parameter of the object (MOIST_DB), SP, TAG.SP, TAG.PARAMETER, in a typical role.SP (0.17.6), with + or - (SP - MOIST_DB)"}, "uom": {"type": "string"}, "delay_s": {"type": "number", "description": "a number, or a reference (0.16.52): a parameter of the object (MOIST_DB), SP, TAG.SP, TAG.PARAMETER, in a typical role.SP (0.17.6), with + or - (SP - MOIST_DB)"},
            "action": {"type": "string"}, "next_state": {"type": "string", "description": "the state it leads to, when the action is a change of state"},
            "note": {"type": "string"}, "status": {"type": "string", "description": "a person only: confirmed"}},
    required=("tag", "state", "code", "value"))
def threshold_set(ws, p, preview):
    _check_target(ws, p["tag"], "has_threshold")
    _check_state(ws, p["state"], True)
    if p.get("next_state"):
        _check_state(ws, p["next_state"], False)
    _refs_ok(p, ("value", "delay_s"))
    row = _row(p, ("tag", "state", "code", "kind", "condition", "value", "uom", "delay_s", "action", "next_state", "note"))
    row["status"] = _status(ws, p)
    return _write(ws, "thresholds", row, preview, _("threshold {tag}/{state}/{code}").format(tag=p["tag"], state=p["state"], code=p["code"]))


@op("equipment_states_set", "write", "0.15.139: the plant states an equipment (or every instance of a typical) goes through — the list replaces the one "
                                     "there — and loads the control model; says which setpoints of its objects stay in states it no longer has. "
                                     "Written by an AI the row is proposed.", group="control",
    params={"equipment": {"type": "integer", "description": "the id of a plain equipment"}, "typical": {"type": "string", "description": "or the code of a typical"},
            "states": {"type": "array", "items": {"type": "string"}, "description": "codes of plant states"},
            "status": {"type": "string", "description": "a person only: confirmed"}},
    required=("states",))
def equipment_states_set(ws, p, preview):
    if bool(p.get("equipment") is not None) == bool(p.get("typical")):
        raise OpError("missing_parameter", _("give equipment (an id) or typical (a code), one of the two"))
    if p.get("equipment") is not None:
        if ws.db.scalar("SELECT id FROM equipment WHERE id = ? AND status = 'active'", (int(p["equipment"]),)) is None:
            raise OpError("unknown_equipment", _("there is no equipment with id {id} (operation equipment lists them)").format(id=p["equipment"]))
        if ws.db.scalar("SELECT typical_code FROM equipment WHERE id = ?", (int(p["equipment"]),)):
            raise OpError("typical_instance", _("equipment #{id} is an instance of a typical: give typical instead").format(id=p["equipment"]))
        row, what = {"equipment": int(p["equipment"])}, _("plant states of equipment #{id}").format(id=p["equipment"])
    else:
        if ws.db.scalar("SELECT code FROM typical WHERE code = ?", (p["typical"],)) is None:
            raise OpError("unknown_typical", _("there is no typical {code}").format(code=p["typical"]))
        row, what = {"typical": p["typical"]}, _("plant states of the typical {code}").format(code=p["typical"])
    states = [str(s).strip() for s in p["states"] if str(s).strip()]
    for s in states:
        _check_state(ws, s, False)
    row["states"] = states
    row["status"] = _status(ws, p)
    out = _write(ws, "equipment_states", row, preview, what)
    out["data"]["outside"] = _outside(ws, row, states)
    out["changes"] += [_("{tag}: a {kind} in state {state}, which the equipment no longer goes through").format(**o) for o in out["data"]["outside"]]
    return out


def _outside(ws, row: dict, states: list) -> list[dict]:
    """Setpoints and alarms of the objects of the equipment (or written TYPICAL.role) in states it will not go through."""
    if row.get("equipment") is not None:
        names = {r["tag15p"] for r in ws.db.rows("SELECT t.tag15p FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id WHERE se.equipment_id = ?", (row["equipment"],))}
        mine = lambda tag: tag in names                                       # noqa: E731
    else:
        mine = lambda tag: str(tag).startswith(row["typical"] + ".")          # noqa: E731
    out = []
    for sec, kind in (("setpoints", _("setpoint")), ("alarms", _("alarm")), ("thresholds", _("threshold"))):
        for r in ws.data("ctrl").get(sec, []) or []:
            if isinstance(r, dict) and mine(r.get("tag")) and r.get("state") not in states and r.get("state") != "*":
                out.append({"tag": r.get("tag"), "kind": kind, "state": r.get("state")})
    return out


@op("control_row_delete", "destructive", "0.15.139: takes one row out of the control model (a setpoint, an alarm, a threshold, the plant states of an "
                                         "equipment) by its key, and loads it. Asked by an AI it waits for the approval of a person; the session "
                                         "(session_undo) and the history of the file bring it back.", group="control",
    params={"section": {"type": "string", "description": "setpoints | alarms | thresholds | equipment_states | interlocks (0.15.142: by code)"},
            "tag": {"type": "string"}, "state": {"type": "string"}, "type": {"type": "string", "description": "alarms: LL | L | H | HH"},
            "code": {"type": "string", "description": "thresholds: the code; interlocks: IL-…"}, "equipment": {"type": "integer"}, "typical": {"type": "string"}},
    required=("section",))
def control_row_delete(ws, p, preview):
    sec = p["section"]
    if sec not in ("setpoints", "alarms", "thresholds", "equipment_states", "interlocks"):
        raise OpError("bad_option", _("section '{section}': setpoints, alarms, thresholds, equipment_states or interlocks").format(section=sec))
    key = {k: p[k] for k in sections()[sec]["key"] if p.get(k) not in (None, "")}
    ctrl = ws.data("ctrl")
    if preview:
        import copy
        ctrl = copy.deepcopy(ctrl)
    rows = [r for r in ctrl.get(sec, []) or [] if isinstance(r, dict) and key_of(sec, r) == key_of(sec, key)]
    done, _gone = ctrl_upsert(ctrl, sec, key, remove=True)
    if done == "absent":
        raise OpError("unknown_row", _("{section}: no row {key} (operation control lists them)").format(section=sec, key=" / ".join(map(str, key.values()))))
    change = _("{section}: row {key} taken out").format(section=sec, key=" / ".join(map(str, key.values())))
    if not preview:
        ws.save("ctrl", change)
        ws.load("ctrl")
    return {"changes": [change], "data": {"removed": rows[0] if rows else key}}


@op("control", "read", "0.15.139: the rows of the control model that concern an object (its tag, or TYPICAL.role for an object of an instance), an "
                       "equipment (its objects and its plant states) or a typical (TYPICAL.* and its plant states), as they are in the file, with "
                       "their status (proposed = an AI wrote it, no person confirmed it yet). Without parameters: every row that is proposed.",
    group="control", params={"tag": {"type": "string"}, "equipment": {"type": "integer"}, "typical": {"type": "string"}})
def control(ws, p, preview):
    ctrl = ws.data("ctrl")
    db = ws.db
    tags, eq_key = set(), None
    if p.get("tag"):
        tag = str(p["tag"]).strip()
        tags.add(tag)
        r = db.rows("SELECT e.typical_code, se.role FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id JOIN equipment e ON e.id = se.equipment_id WHERE t.tag15p = ?", (tag,))
        if r and r[0]["typical_code"]:
            tags.add(f"{r[0]['typical_code']}.{r[0]['role']}")
        elif not r and "." not in tag:
            raise OpError("unknown_tag", _("there is no object {tag}").format(tag=tag))
    elif p.get("equipment") is not None:
        eid = int(p["equipment"])
        if db.scalar("SELECT id FROM equipment WHERE id = ?", (eid,)) is None:
            raise OpError("unknown_equipment", _("there is no equipment with id {id} (operation equipment lists them)").format(id=eid))
        tags |= {r["tag15p"] for r in db.rows("SELECT t.tag15p FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id WHERE se.equipment_id = ?", (eid,))}
        eq_key = ("equipment", str(eid))
    elif p.get("typical"):
        code = str(p["typical"]).strip()
        if db.scalar("SELECT code FROM typical WHERE code = ?", (code,)) is None:
            raise OpError("unknown_typical", _("there is no typical {code}").format(code=code))
        eq_key = ("typical", code)
        tags = None
    out = {}
    for sec in ("equipment_states", "setpoints", "alarms", "thresholds", "interlocks"):
        rows = []
        for r in ctrl.get(sec, []) or []:
            if not isinstance(r, dict):
                continue
            if not p.get("tag") and p.get("equipment") is None and not p.get("typical"):
                hit = r.get("status") == "proposed"
            elif sec == "equipment_states":
                hit = eq_key is not None and str(r.get(eq_key[0]) or "") == eq_key[1]
            elif sec == "interlocks":
                names = tags if tags is not None else set()
                text = f"{r.get('target', '')} {r.get('logic', '')}"
                hit = any(n and n in text for n in names) or (tags is None and f"{eq_key[1]}." in text)
            else:
                hit = (r.get("tag") in tags) if tags is not None else str(r.get("tag") or "").startswith(eq_key[1] + ".")
            if hit:
                rows.append(r)
        out[sec] = rows
    out["interlocks"] = [dict(r, groups=logic_structure(r.get("logic") or "")) for r in out["interlocks"]]       # 0.15.142 (D2)
    n = sum(len(v) for v in out.values())
    proposed = sum(1 for v in out.values() for r in v if r.get("status") == "proposed")
    return {"changes": [_("{n} row(s), {m} proposed").format(n=n, m=proposed)], "data": out}


# ------------------------------------------------------------------------------------------- 0.15.142: the operations (V2)
# Decision D2 of 24/12: the logic of an interlock written by an AI is STRUCTURED — groups (ANDed) of terms (ORed), each term with a
# stable identity — "because it can then be used in the verification of the risks" (fault trees with failure frequencies, LISTA
# 85: only prepared, see openpnid/reliability.py). The file keeps the text the Load reads, written by interlock_logic.text().
TERM_KINDS = ("alarm", "threshold", "switch", "onoff", "state", "interlock")


def _term_ref(t: dict) -> str:
    """A term of the structured logic → its reference text: {ref} as it is, or {object, kind, code}."""
    if t.get("ref"):
        return str(t["ref"]).strip()
    kind, obj, code = str(t.get("kind") or "").strip(), str(t.get("object") or "").strip(), str(t.get("code") or "").strip()
    if kind not in TERM_KINDS:
        raise OpError("bad_option", _("term kind '{kind}': {list} (or give ref)").format(kind=kind, list=", ".join(TERM_KINDS)))
    if kind == "state":
        return f"state:{obj or code}"
    if kind == "interlock":
        return obj or code
    if kind == "switch":
        return obj
    if not code:
        need = {"onoff": _("on or off"), "alarm": _("LL, L, H or HH"), "threshold": _("the code of the threshold")}[kind]
        raise OpError("bad_logic", _("term {object} of kind {kind}: the code is missing — {need}").format(object=obj or "?", kind=kind, need=need))
    return f"{obj}.{code}"


def logic_structure(text: str) -> list[dict]:
    """The logic text of a row → [{group: n, terms: [{id: 'g1t2', ref, not, kind, object, code}]}] (groups ANDed, terms ORed);
    [] when the text does not read (the Load says why)."""
    from .. import interlock_logic as L
    try:
        groups = L.parse(text)
    except L.LogicError:
        return []
    return [{"group": g, "terms": [{"id": f"g{g}t{k}", "ref": term.ref, "not": term.neg, "kind": term.kind, "object": term.obj, "code": term.code}
                                   for k, term in enumerate(group, start=1)]}
            for g, group in enumerate(groups, start=1)]


def _term(t):
    from .. import interlock_logic as L
    return L.Term(bool(t.get("not")), _term_ref(t)) if isinstance(t, dict) else L.Term(False, str(t))


def trips_text(causes) -> str:
    """trips_if: a list of causes, any one of which stops the target — a cause is one term, or a list of terms that hold together
    (A AND B) → the canonical text of the condition that lets it run (De Morgan)."""
    from .. import interlock_logic as L
    if not isinstance(causes, list) or not causes:
        raise OpError("bad_logic", _("trips_if: a list of causes, any one of which stops the target — a cause is a term, or a list of terms that must hold "
                                     "together: [{{\"ref\": \"30010TT001.HH\"}}, [{{\"ref\": \"30010LS002\"}}, {{\"ref\": \"30010XV001.off\"}}]]").format())
    out = []
    try:
        for c in causes:
            terms = c.get("terms") if isinstance(c, dict) and "terms" in c else c
            terms = terms if isinstance(terms, list) else [terms]
            if not terms or not all(isinstance(t, (dict, str)) for t in terms):
                raise OpError("bad_logic", _("trips_if: a cause is a term, or a list of terms that must hold together (A AND B); an OR inside a cause is two causes"))
            out.append([_term(t) for t in terms])
        text = L.text(L.from_trips(out))
        L.parse(text)
    except L.LogicError as e:
        raise OpError("bad_logic", str(e)) from None
    return text


def logic_text(groups) -> str:
    """Structured logic (a list of groups, each a list of terms or {terms: [...]}) → the canonical text; refused with the reason."""
    from .. import interlock_logic as L
    if not isinstance(groups, list) or not groups:
        raise OpError("bad_logic", _("logic: a list of groups (ANDed), each a list of terms (ORed) — e.g. [[{\"ref\": \"30010LS001\", \"not\": true}], [{\"ref\": \"30010PU001.on\"}, {\"ref\": \"30010PU002.on\"}]]"))
    out = []
    try:
        for g in groups:
            terms = g.get("terms") if isinstance(g, dict) else g
            if not isinstance(terms, list) or not terms:
                raise OpError("bad_logic", _("logic: every group is a non-empty list of terms"))
            out.append([_term(t) for t in terms])
        text = L.text(out)
        L.parse(text)                                    # the same rules as the file: no term twice, no deeper nesting
    except L.LogicError as e:
        raise OpError("bad_logic", str(e)) from None
    return text


TERM_FLAGS = {"alarm": "has_alarm", "threshold": "has_threshold", "switch": "is_digital", "onoff": "has_onoff"}     # as the Check (db._check_interlock)


def _behaviour_of(ws, obj: str) -> dict | None:
    """The behaviour flags of a tag outside the typicals or of TYPICAL.role (None: the control model does not know it)."""
    db = ws.db
    r = db.rows("SELECT behaviour FROM v_behaviour b JOIN equipment e ON e.id = b.equipment_id WHERE b.tag15p = ? AND e.typical_code IS NULL", (obj,))
    beh = r[0]["behaviour"] if r else None
    if beh is None and "." in obj:
        code, role = obj.split(".", 1)
        t = db.rows("SELECT class_code, behaviour FROM v_typical WHERE typical = ? AND role = ?", (code, role))
        beh = (t[0]["behaviour"] or db.default_behaviour(t[0]["class_code"])) if t else None
    if beh is None:
        return None
    row = db.rows("SELECT * FROM behaviour WHERE code = ?", (beh,))
    return dict(row[0]) if row else None


def _check_terms(ws, text: str) -> None:
    """0.16.32 (issue #25): every term names what its object can have — the rule of the Check (db._check_interlock), before the row is
    written, so that an approved proposal does not put an error into the project. An object the control model does not know is left to
    the Load."""
    from .. import interlock_logic as L
    for group in L.parse(text):
        for t in group:
            flag = TERM_FLAGS.get(t.kind)
            b = _behaviour_of(ws, t.obj or "") if flag else None
            if b is None or b.get(flag):
                continue
            if t.kind == "onoff" and b.get("is_digital"):
                raise OpError("bad_logic", _("{ref}: {obj} is a switch — write the tag alone ({obj}, or NOT {obj}); .on and .off are for pumps, valves and motors")
                              .format(ref=t.ref, obj=t.obj))
            raise OpError("bad_logic", _("{ref}: the behaviour of {obj} has no {flag} — an alarm or a threshold is written TAG.HH of a transmitter, "
                                         "a switch with its tag alone, .on / .off on a pump, a valve or a motor").format(ref=t.ref, obj=t.obj, flag=flag))


def _interlock_words(ws, target: str, text: str, safe: str) -> dict:
    """The logic said in words, both ways: when the target may leave its safe state, and what brings it back."""
    from .. import interlock_logic as L
    keep, stop = L.in_words(L.parse(text))
    obj = target.split(".", 1)
    cls = ws.db.scalar("SELECT se.class_code FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE t.tag15p = ?", (target,)) or (
        ws.db.scalar("SELECT class_code FROM v_typical WHERE typical = ? AND role = ?", tuple(obj)) if len(obj) == 2 else None) or ""
    valve = cls.endswith("V") and cls not in ("EV", "DV")
    while_, any_of = "; ".join(keep), "; ".join(stop)
    if valve and safe == "on":
        s = [_("{tag} may close only while: {list}"), _("{tag} opens if any of: {list}"), _("safe state: open")]
    elif valve:
        s = [_("{tag} may open only while: {list}"), _("{tag} closes if any of: {list}"), _("safe state: closed")]
    elif safe == "on":
        s = [_("{tag} may stop only while: {list}"), _("{tag} runs if any of: {list}"), _("safe state: running")]
    else:
        s = [_("{tag} may run only while: {list}"), _("{tag} stops if any of: {list}"), _("safe state: stopped")]
    return {"only_while_all": keep, "back_if_any": stop, "safe_state": safe, "sentences": [s[0].format(tag=target, list=while_), s[1].format(tag=target, list=any_of), s[2]]}


@op("interlock_set", "write", "0.15.142: writes an interlock. The logic is the condition that LETS THE TARGET RUN, never the cause that trips it: a pump "
                              "that stops on a low-low level or on the emergency stop is NOT level AND NOT stop — right: groups "
                              "[[{ref: 30010LS002, not: true}], [{ref: 30010HS001, not: true}]]; wrong: [[{ref: 30010LS002}, {ref: 30010HS001}]] (it would "
                              "run only in the emergency). Thinking in causes, give trips_if instead of groups: [{ref: 30010LS002}, {ref: 30010HS001}] (any "
                              "one trips) and the program writes the condition. Code (IL-…), target (tag or TYPICAL.role: one per instance), "
                              "kind, safe state, delay, reset — added, or changed where the code is there, and the control model is loaded. The answer "
                              "says in words when the target may run and what stops it: read it back. Written by an AI it is proposed until a person "
                              "confirms it.", group="control",
    params={"code": {"type": "string", "description": "IL- then capitals, digits, _ or -"},
            "target": {"type": "string", "description": "15P tag (behaviour with can_be_interlocked) or TYPICAL.role"},
            "kind": {"type": "string", "description": "permission | interlock | trip | absolute"},
            "groups": {"type": "array", "description": "what lets the target run: [[term, …], …]: the groups are ANDed, the terms of a group ORed; a term is {ref: '30010TT001.HH', not: true} "
                       "or {object, kind: alarm|threshold|switch|onoff|state|interlock, code, not}", "items": {"type": "array"}},
            "trips_if": {"type": "array", "description": "instead of groups — the causes, any one of which stops the target: [cause, …]; a cause is a term as in groups, "
                         "or a list of terms that must hold together (A AND B)"},
            "safe_state": {"type": "string", "description": "off (default) | on"}, "delay_s": {"type": "number"},
            "reset": {"type": "string", "description": "auto | manual"}, "description": {"type": "string"}, "note": {"type": "string"},
            "status": {"type": "string", "description": "a person only: confirmed"}},
    required=("code", "target", "kind"))
def interlock_set(ws, p, preview):
    from .. import interlock_logic as L
    code = str(p["code"]).strip()
    if not L.INTERLOCK_CODE_RE.match(code):
        raise OpError("refused", _("interlock '{code}': IL- followed by capitals, digits, _ or -").format(code=code))
    if p["kind"] not in ("permission", "interlock", "trip", "absolute"):
        raise OpError("bad_option", _("kind '{kind}': permission, interlock, trip or absolute").format(kind=p["kind"]))
    for k, allowed in (("safe_state", ("off", "on")), ("reset", ("auto", "manual"))):
        if p.get(k) not in (None, "") and p[k] not in allowed:
            raise OpError("bad_option", _("{key} '{value}': {list}").format(key=k, value=p[k], list=" or ".join(allowed)))
    _check_target(ws, p["target"], "can_be_interlocked")
    if p.get("groups") and p.get("trips_if"):
        raise OpError("bad_logic", _("give groups (what lets the target run) or trips_if (what stops it), not both"))
    if p.get("groups") is None and p.get("trips_if") is None:
        raise OpError("missing_parameter", _("interlock_set: the logic is missing — groups (what lets the target run) or trips_if (the causes that stop it)"))
    text = trips_text(p["trips_if"]) if p.get("trips_if") is not None and not p.get("groups") else logic_text(p["groups"])
    _check_terms(ws, text)
    row = {"code": code, "target": str(p["target"]).strip(), "kind": p["kind"], "logic": text}
    row.update(_row(p, ("safe_state", "delay_s", "reset", "description", "note")))
    row["status"] = _status(ws, p)
    out = _write(ws, "interlocks", row, preview, _("interlock {code}").format(code=code))
    out["data"]["logic"] = text
    words = _interlock_words(ws, row["target"], text, out["data"]["row"].get("safe_state") or "off")
    out["changes"] += words["sentences"]
    out["data"]["in_words"] = words
    out["data"]["groups"] = logic_structure(text)
    return out


def loop_fields(rec: dict, p: dict) -> list[str]:
    """The fields of a loop (pv, outputs, letters) given in the parameters `p`, written into its record; returns the changes in words
    (0.15.142; 0.16.24: also for a LOOP that is born with them, item_add)."""
    changes = []
    if p.get("pv") not in (None, ""):
        rec["pv"] = str(p["pv"]).strip()
        changes.append(_("pv {pv}").format(pv=rec["pv"]))
    if p.get("outputs") is not None:
        outs = []
        for o in p["outputs"]:
            if not isinstance(o, dict) or not str(o.get("tag") or "").strip():
                raise OpError("wrong_type", _("outputs: [{tag, range_low?, range_high?, action?, note?}]"))
            x = {"tag": str(o["tag"]).strip()}
            lo, hi = o.get("range_low"), o.get("range_high")
            if lo is not None or hi is not None:
                if lo is None or hi is None or not (0 <= float(lo) < float(hi) <= 100):
                    raise OpError("refused", _("output {tag}: range 0 <= low < high <= 100").format(tag=x["tag"]))
                if (float(lo), float(hi)) != (0.0, 100.0):
                    x["range_low"], x["range_high"] = lo, hi
            if o.get("action") not in (None, "", "direct"):
                if o["action"] != "reverse":
                    raise OpError("bad_option", _("action '{action}': direct or reverse").format(action=o["action"]))
                x["action"] = "reverse"
            if o.get("note"):
                x["note"] = str(o["note"])
            outs.append(x)
        rec["outputs"] = outs
        changes.append(_("outputs {list}").format(list=", ".join(o["tag"] for o in outs) or "-"))
    if p.get("letters") not in (None, ""):
        rec["letters"] = str(p["letters"]).strip()
        changes.append(_("letters {letters}").format(letters=rec["letters"]))
    return changes


@op("loop_set", "write", "0.15.142: the process variable and the outputs of a control loop (the LOOP object of the PFD model; of a typical: "
                         "CODE.role, for every instance) — pv, outputs with their split range and action, letters — and loads the PFD "
                         "model. Give only what changes.", group="control",
    params={"loop": {"type": "string", "description": "the tag of the LOOP, or TYPICAL.role"},
            "pv": {"type": "string", "description": "the sensor: tag, role or name in the same equipment, port:CODE, or TAG:signal"},
            "outputs": {"type": "array", "items": {"type": "object"}, "description": "[{tag, range_low?, range_high?, action?: direct|reverse, note?}] — 2 or more = split range"},
            "letters": {"type": "string", "description": "tag letters by hand (a calculated pv: MOIC)"}},
    required=("loop",))
def loop_set(ws, p, preview):
    import copy
    import re as _re
    ref = str(p["loop"]).strip()
    pfd = ws.data("pfd")
    if preview:
        pfd = copy.deepcopy(pfd)
    rec = None
    if _re.match(r"^[A-Z][A-Z0-9_]*\.[a-z][a-z0-9_]*$", ref):
        code, role = ref.split(".", 1)
        typ = next((t for t in pfd.get("typicals", []) or [] if t.get("code") == code), None)
        if typ is None:
            raise OpError("unknown_typical", _("there is no typical {code}").format(code=code))
        rec = next((s for s in typ.get("sub", []) or [] if s.get("role") == role), None)
        if rec is None:
            raise OpError("unknown_role", _("the typical {code} has no object with the role {role}").format(code=code, role=role))
    else:
        rec0, _parent, _typ = ws.item_record(ref)
        rec = rec0
        if preview:                                   # the same record in the copy
            rec = copy.deepcopy(rec0)
    if rec.get("class") != "LOOP":
        raise OpError("unknown_loop", _("'{ref}' is not a loop (class LOOP)").format(ref=ref))
    changes = loop_fields(rec, p)
    if not changes:
        return {"changes": [_("nothing to change")]}
    changes = [_("loop {ref}: {what}").format(ref=ref, what="; ".join(changes))]
    if preview:
        return {"changes": changes}
    ws.save("pfd", changes[0])
    ws.load("pfd")
    return {"changes": changes, "data": {"loop": ref, "pv": rec.get("pv"), "outputs": rec.get("outputs", [])}}


@op("control_validate", "read", "0.15.142: what the Check says of the control model — its errors and warnings (states, setpoints, alarms, "
                                "thresholds, loops, interlocks, what is missing, the rows still proposed), optionally only those that name the "
                                "objects of a unit or an equipment.", group="control",
    params={"unit": {"type": "string", "description": "cell + unit, e.g. 30010"}, "equipment": {"type": "integer"}})
def control_validate(ws, p, preview):
    from .read import issues
    found = [i for i in issues(ws.db) if "control" in (i.get("areas") or [])]
    want = None
    if p.get("equipment") is not None:
        want = {r["tag15p"] for r in ws.db.rows("SELECT t.tag15p FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id WHERE se.equipment_id = ?", (int(p["equipment"]),))}
    elif p.get("unit"):
        want = {r["tag15p"] for r in ws.db.rows("SELECT tag15p FROM v_tag WHERE tag15p LIKE ?", (str(p["unit"]).strip() + "%",))}
    if want is not None:
        found = [i for i in found if want & set(i.get("tags") or [])]
    e = sum(1 for i in found if i["severity"] == "error")
    return {"changes": [_("{e} error(s), {w} warning(s) of the control model").format(e=e, w=len(found) - e)], "data": {"issues": found}}
