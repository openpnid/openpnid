"""0.17.2 (issue #44, version 1, decided on 30/12): the values of the control model an AI proposed, confirmed by a person
from one table — by row, by group (an equipment, a typical) or all that a filter shows, a value corrected on the way. The balance and
the attributes come later. An AI never confirms."""

from __future__ import annotations

import copy

from ..i18n import _
from .control import key_of, sections
from .core import OpError, op

KINDS = ("setpoints", "alarms", "thresholds", "equipment_states", "interlocks")
SAFETY_ALARMS = ("HH", "LL")


def _norm(v) -> str:
    return "" if v is None else str(v).strip()


def is_safety(section: str, row: dict) -> bool:
    """A safety value: an interlock, an alarm HH / LL, a threshold whose action or kind says trip or a safe state."""
    if section == "interlocks":
        return True
    if section == "alarms":
        return _norm(row.get("type")).upper() in SAFETY_ALARMS
    if section == "thresholds":
        text = f"{row.get('kind') or ''} {row.get('action') or ''}".lower()
        return any(w in text for w in ("trip", "safe", "interlock", "shutdown"))
    return False


def owner(db, section: str, row: dict) -> tuple[str, str, str]:
    """The group of a row and its unit: ('equipment', '12', '30010'), ('typical', 'EVAP_STAGE', '')."""
    if section == "equipment_states":
        if row.get("typical"):
            return "typical", _norm(row["typical"]), ""
        eid = _norm(row.get("equipment"))
        unit = db.scalar("SELECT c.code || u.code FROM equipment e JOIN unit u ON u.id = e.unit_id JOIN cell c ON c.id = u.cell_id WHERE e.id = ?",
                         (int(eid),)) if eid.isdigit() else None
        return "equipment", eid, unit or ""
    tag = _norm(row.get("target") if section == "interlocks" else row.get("tag"))
    if "." in tag:
        return "typical", tag.split(".", 1)[0], ""
    r = db.rows("SELECT e.id, c.code || u.code AS unit FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id JOIN equipment e ON e.id = se.equipment_id "
                "JOIN unit u ON u.id = e.unit_id JOIN cell c ON c.id = u.cell_id WHERE t.tag15p = ?", (tag,))
    return ("equipment", str(r[0]["id"]), r[0]["unit"] or "") if r else ("equipment", "", "")


def proposed(db, ctrl: dict) -> list[dict]:
    """Every row of the control model with status proposed: {section, key, row, group, group_key, unit, safety}, safety first."""
    out = []
    for sec in KINDS:
        for r in ctrl.get(sec, []) or []:
            if isinstance(r, dict) and r.get("status") == "proposed":
                g, gk, unit = owner(db, sec, r)
                out.append({"section": sec, "key": list(key_of(sec, r)), "row": r, "group": g, "group_key": gk, "unit": unit,
                            "safety": is_safety(sec, r)})
    out.sort(key=lambda x: (not x["safety"], x["group"], x["group_key"], KINDS.index(x["section"])))
    return out


def group_label(db, group: str, key: str) -> str:
    if group == "typical":
        return _("typical {code}").format(code=key)
    if key.isdigit():
        name = db.scalar("SELECT name FROM equipment WHERE id = ?", (int(key),))
        return f"#{key} {name or ''}".strip()
    return _("(no equipment)")


@op("control_confirm", "write", "0.17.2 (issue #44): a person confirms rows of the control model an AI proposed (setpoints, alarms, thresholds, plant "
                                "states, interlocks) — the rows listed ({section, key: [...] as control returns it, value: a corrected value}), "
                                "every proposed row of a group (equipment: id, or typical: code), or all (with kind / unit / safety to narrow). "
                                "A corrected value is saved as confirmed by that person. An AI cannot confirm: it tells the user what is waiting "
                                "(the page Values to confirm of the dashboard).", group="control",
    params={"rows": {"type": "array", "items": {"type": "object"}, "description": "[{section, key: [...], value?}]"},
            "equipment": {"type": "integer", "description": "every proposed row of this equipment"},
            "typical": {"type": "string", "description": "every proposed row of this typical"},
            "all": {"type": "boolean", "description": "every proposed row (narrowed by kind, unit, safety)"},
            "kind": {"type": "string", "description": "with all: setpoints, alarms, thresholds, equipment_states or interlocks"},
            "unit": {"type": "string", "description": "with all: the unit (30010)"},
            "safety": {"type": "boolean", "description": "with all: only the safety values (interlocks, alarms HH / LL, trips)"}})
def control_confirm(ws, p, preview):
    if ws.actor.is_ai:
        raise OpError("ai_cannot_confirm", _("an AI does not confirm a row of the control model: a person does (page Values to confirm)"))
    ctrl = ws.data("ctrl")
    if preview:
        ctrl = copy.deepcopy(ctrl)
    waiting = proposed(ws.db, ctrl)
    chosen = []                                        # (item, corrected value or None)
    if p.get("rows"):
        for want in p["rows"]:
            if not isinstance(want, dict) or want.get("section") not in KINDS:
                raise OpError("wrong_type", _("rows: [{section, key: [...], value?}] — section: {list}").format(list=", ".join(KINDS)))
            key = [_norm(k) for k in (want.get("key") or [])]
            hit = next((w for w in waiting if w["section"] == want["section"] and w["key"] == key), None)
            if hit is None:
                raise OpError("not_found", _("{section} {key}: no proposed row with this key").format(section=want["section"], key=" / ".join(key) or "-"))
            chosen.append((hit, want.get("value")))
    elif p.get("equipment") is not None or p.get("typical"):
        g, gk = ("equipment", str(int(p["equipment"]))) if p.get("equipment") is not None else ("typical", _norm(p["typical"]))
        chosen = [(w, None) for w in waiting if w["group"] == g and w["group_key"] == gk]
    elif p.get("all") in (True, "true"):
        chosen = [(w, None) for w in waiting if (not p.get("kind") or w["section"] == p["kind"]) and (not p.get("unit") or w["unit"] == _norm(p["unit"]))
                  and (not p.get("safety") or w["safety"])]
    else:
        raise OpError("missing_parameter", _("give rows, equipment, typical or all"))
    if not chosen:
        return {"changes": [_("nothing to confirm")], "data": {"confirmed": 0, "left": len(waiting)}}
    changes = []
    for item, value in chosen:
        r = item["row"]
        if value not in (None, ""):
            if "value" not in sections()[item["section"]]["fields"]:
                raise OpError("refused", _("{section}: a row of this kind has no value to correct").format(section=item["section"]))
            try:
                v = float(value)
                r["value"] = int(v) if v.is_integer() else v
            except (TypeError, ValueError):
                if item["section"] != "thresholds":            # a threshold may name a parameter (float_or_ref)
                    raise OpError("wrong_type", _("value: a number")) from None
                r["value"] = _norm(value)
        r.pop("status", None)
        changes.append(_("{section} {key}: confirmed{value}").format(section=item["section"], key=" / ".join(x for x in item["key"] if x),
                                                                    value=(" " + _("with the value {v}").format(v=r.get("value"))) if value not in (None, "") else ""))
    left = len(waiting) - len(chosen)
    if preview:
        return {"changes": changes, "data": {"confirmed": len(chosen), "left": left}}
    ws.save("ctrl", _("{n} row(s) of the control model confirmed").format(n=len(chosen)))
    ws.load("ctrl")
    return {"changes": changes + [_("{n} still to confirm").format(n=left)], "data": {"confirmed": len(chosen), "left": left}}
