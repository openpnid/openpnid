"""0.17.2 (issue #44, version 1): the page Values to confirm — the rows of the control model an AI proposed (setpoints, alarms,
thresholds, plant states, interlocks), grouped by equipment and by typical, safety values first. A person ticks rows (or a whole
group), corrects a value in its box and confirms; filters by kind, unit and safety; the same table as ODS. Everything goes through
the operation control_confirm (an AI cannot confirm)."""

from __future__ import annotations

from html import escape as E
from pathlib import Path

from .. import ops
from ..i18n import _
from ..ops.confirm import KINDS, group_label, proposed


def _filters(query: dict) -> dict:
    return {"kind": query.get("kind") if query.get("kind") in KINDS else "", "unit": str(query.get("unit") or "").strip(),
            "safety": query.get("safety") in ("1", "on", "true")}


def rows(db, ctrl: dict, f: dict) -> list[dict]:
    return [w for w in proposed(db, ctrl) if (not f["kind"] or w["section"] == f["kind"]) and (not f["unit"] or w["unit"] == f["unit"])
            and (not f["safety"] or w["safety"])]


def _state(w: dict) -> str:
    r = w["row"]
    if w["section"] == "equipment_states":
        return ", ".join(r.get("states") or []) if isinstance(r.get("states"), list) else str(r.get("states") or "")
    return str(r.get("state") or "")


def _what(w: dict) -> str:
    r = w["row"]
    return {"setpoints": lambda: _("setpoint"), "alarms": lambda: _("alarm {type}").format(type=r.get("type") or ""),
            "thresholds": lambda: _("threshold {code}").format(code=r.get("code") or ""), "equipment_states": lambda: _("plant states"),
            "interlocks": lambda: _("interlock {code}").format(code=r.get("code") or "")}[w["section"]]()


def _object(w: dict) -> str:
    r = w["row"]
    if w["section"] == "equipment_states":
        return str(r.get("typical") or ("#" + str(r.get("equipment") or "")))
    return str(r.get("target") if w["section"] == "interlocks" else r.get("tag") or "")


def page(db, ctrl: dict, query: dict, flash: str = "") -> str:
    f = _filters(query)
    found = rows(db, ctrl, f)
    total = len(proposed(db, ctrl))
    units = sorted({w["unit"] for w in proposed(db, ctrl) if w["unit"]})
    kopts = "".join(f"<option value='{k}'{' selected' if f['kind'] == k else ''}>{E(k)}</option>" for k in KINDS)
    uopts = "".join(f"<option value='{E(u)}'{' selected' if f['unit'] == u else ''}>{E(u)}</option>" for u in units)
    qs = "&".join(f"{k}={E(str(v))}" for k, v in (("kind", f["kind"]), ("unit", f["unit"]), ("safety", "1" if f["safety"] else "")) if v)
    out = [f"<p class='help'>{E(_('What an assistant wrote in the control model waits here until a person confirms it: setpoints, alarms, thresholds, plant states and interlocks, grouped by equipment and by typical, the safety values first. Tick the rows (or confirm a whole group), correct a value in its box if it is wrong, and confirm: a corrected value is saved as yours. The balance and the attributes come later.'))}</p>"]
    if flash:
        out.append(f"<div class='banner'>{E(flash)}</div>")
    out.append(f"<form method='get' action='/confirm-values' class='inline'>{E(_('kind'))} <select name='kind' style='width:auto'><option value=''>{E(_('all'))}</option>{kopts}</select> "
               f"{E(_('unit'))} <select name='unit' style='width:auto'><option value=''>{E(_('all'))}</option>{uopts}</select> "
               f"<label><input type='checkbox' name='safety' value='1'{' checked' if f['safety'] else ''}> {E(_('only the safety values'))}</label> "
               f"<button class='btn sec'>{E(_('Filter'))}</button></form> "
               f"<a class='btn sec' href='/confirm-values.ods{('?' + qs) if qs else ''}'>{E(_('ODS'))}</a>")
    out.append(f"<p><b>{E(_('{n} value(s) to confirm').format(n=total))}</b>" + (f" — {E(_('{n} shown').format(n=len(found)))}" if len(found) != total else "") + "</p>")
    if not found:
        out.append(f"<p>{E(_('Nothing waits to be confirmed.'))}</p>")
        return "".join(out)
    out.append("<form method='post' action='/confirm-values'>"
               + "".join(f"<input type='hidden' name='f_{k}' value='{E(str(v))}'>" for k, v in (("kind", f["kind"]), ("unit", f["unit"]), ("safety", "1" if f["safety"] else "")))
               + f"<table><thead><tr><th></th><th>{E(_('object'))}</th><th>{E(_('what'))}</th><th>{E(_('state'))}</th><th>{E(_('value'))}</th>"
               f"<th>{E(_('unit of measure'))}</th><th>{E(_('note'))}</th></tr></thead><tbody>")
    last = None
    for i, w in enumerate(found):
        g = (w["group"], w["group_key"])
        if g != last:
            last = g
            gname = "g_" + ("equipment" if g[0] == "equipment" else "typical")
            out.append(f"<tr><td colspan='7' style='background:#f3f0f8'><b>{E(group_label(db, *g))}</b> "
                       f"<button class='btn sec' name='{gname}' value='{E(g[1])}' style='padding:1px 8px'>{E(_('Confirm the group'))}</button></td></tr>")
        r = w["row"]
        key = "|".join(w["key"])
        val = "" if r.get("value") is None else str(r.get("value"))
        box = (f"<input type='text' name='v_{i}' value='{E(val)}' style='width:80px;color:#7a3fb0;font-style:italic'>"
               if w["section"] in ("setpoints", "alarms", "thresholds") else E(str(r.get("logic") or "")))
        safe = f" <span class='err' title='{E(_('safety value'))}'>⚠</span>" if w["safety"] else ""
        out.append(f"<tr><td><input type='checkbox' name='sel' value='{i}'><input type='hidden' name='k_{i}' value='{E(w['section'])}|{E(key)}'>"
                   f"<input type='hidden' name='o_{i}' value='{E(val)}'></td>"
                   f"<td>{E(_object(w))}{safe}</td><td>{E(_what(w))}</td><td>{E(_state(w))}</td><td>{box}</td><td>{E(str(r.get('uom') or ''))}</td>"
                   f"<td>{E(str(r.get('note') or r.get('description') or ''))}</td></tr>")
    out.append(f"</tbody></table><p><button class='btn' name='go' value='selected'>{E(_('Confirm selected'))}</button> "
               f"<button class='btn sec' name='go' value='shown' onclick=\"return confirm('{E(_('Confirm every row shown?'))}')\">{E(_('Confirm all shown'))}</button></p></form>")
    return "".join(out)


def post(app, user: str, form: dict) -> tuple[str, bool, str]:
    """(message, ok, address to go back to)."""
    back = "/confirm-values"
    q = {k[2:]: form.get(k) for k in ("f_kind", "f_unit", "f_safety") if form.get(k)}
    if q:
        back += "?" + "&".join(f"{k}={v}" for k, v in q.items())
    if form.get("g_equipment"):
        params = {"equipment": int(form["g_equipment"])}
    elif form.get("g_typical"):
        params = {"typical": form["g_typical"]}
    elif form.get("go") == "shown":
        params = {"all": True, **({"kind": q["kind"]} if q.get("kind") else {}), **({"unit": q["unit"]} if q.get("unit") else {}),
                  **({"safety": True} if q.get("safety") else {})}
    else:
        picked = form.get("sel")
        picked = picked if isinstance(picked, list) else ([picked] if picked else [])
        if not picked:
            return _("Tick the rows to confirm first."), False, back
        want = []
        for i in picked:
            sec, _sep, key = str(form.get(f"k_{i}") or "").partition("|")
            v, was = form.get(f"v_{i}"), form.get(f"o_{i}")
            want.append({"section": sec, "key": key.split("|"), **({"value": v} if v not in (None, "") and v != was else {})})
        params = {"rows": want}
    res = ops.run(app.root, "control_confirm", params, actor=user or None)
    if not res.get("ok"):
        return res["error"]["message"], False, back
    d = res.get("data") or {}
    return _("{n} row(s) confirmed; {left} still to confirm.").format(n=d.get("confirmed", 0), left=d.get("left", 0)), True, back


def ods(db, ctrl: dict, query: dict, path: Path) -> Path:
    from ..ods_export import OdsBook, Sheet
    f = _filters(query)
    found = rows(db, ctrl, f)

    class Book(OdsBook):
        def build(self):
            sh = Sheet(_("Values to confirm"), [3.2, 3.0, 2.4, 3.0, 1.6, 1.4, 1.2, 5.0])
            p = db.rows("SELECT * FROM project")[0]
            sh.add((f"{p['code']} — {p['name']}", "title"))
            sh.add((_("Values of the control model proposed by an AI, not confirmed yet"), "subtitle"))
            sh.add()
            sh.add(*[(h, "head") for h in (_("Group"), _("Object"), _("What"), _("State"), _("Value"), _("Unit of measure"), _("Safety"), _("Note"))])
            for w in found:
                r = w["row"]
                sh.add((group_label(db, w["group"], w["group_key"]), "text"), (_object(w), "text_b"), (_what(w), "text"), (_state(w), "text"),
                       (str(r.get("value") if r.get("value") is not None else (r.get("logic") or "")), "text"), (str(r.get("uom") or ""), "text"),
                       (_("yes") if w["safety"] else "", "text"), (str(r.get("note") or r.get("description") or ""), "text"))
            return [sh]
    return Book(db).write(path)
