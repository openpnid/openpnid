"""0.14.2 — the tab Sheets of the dashboard: which equipment goes on which sheet of the P&ID, the format of every sheet, the parts
of the typicals. The page reads the operation 'sheets'; Save runs the operation 'sheets_edit' (the rules are in pid/sheets.py)."""

from __future__ import annotations

import html

from ..i18n import _
from ..pid import sheets as shm

E = html.escape


def _fit(f, needs) -> str:
    if f is None:
        return "<span class='k'>—</span>"
    if f:
        return "<span style='color:#18a303'>✓</span>"
    if needs:
        return "<span style='color:#c0392b'>" + E(_("does not fit: {format} or larger").format(format=needs)) + "</span>"
    return "<span style='color:#c0392b'>" + E(_("does not fit even on A0: move something to another sheet")) + "</span>"


def _fmt_select(name: str, value: str, formats) -> str:
    opts = "".join(f"<option value='{f}'{' selected' if f == value else ''}>{f}</option>" for f in formats)
    return f"<select name='{E(name)}'>{opts}</select>"


def page(db) -> str:
    rep = shm.report(db)
    sheets, formats = rep["sheets"], rep["formats"]
    out = ("<p class='help'>" + E(_("Every sheet is a page of the P&ID. An equipment that is on no sheet gets a sheet of its own; move it onto another "
                                    "sheet to draw them together (any unit, plain equipment and instances of typicals alike). A sheet left with "
                                    "nothing on it is removed. Save, then Generate the P&ID.")) + "</p>")
    if rep["notes"]:
        out += "<div class='banner'>" + "<br>".join(E(n) for n in rep["notes"]) + "</div>"
    if not sheets:
        return out + "<p>" + E(_("No equipment with something to draw in the P&ID yet.")) + "</p>"
    rows = ""
    for i, s in enumerate(sheets):
        moves = ""
        for b in s["blocks"]:
            key = f"to_{b['equipment']}_{b['part']}"
            opts = "".join(f"<option value='{E(o['id'])}'{' selected' if o['id'] == s['id'] else ''}>{E(o['drawing_no'])}</option>" for o in sheets)
            opts += f"<option value='new'>{E(_('a new sheet'))}</option>"
            moves += (f"<div>{E(b['label'])} <span class='k'>→</span> <select name='{E(key)}' title='{E(_('the sheet this is drawn on'))}'>{opts}</select>"
                      f"<input type='hidden' name='at_{b['equipment']}_{b['part']}' value='{E(s['id'])}'></div>")
        rows += (f"<tr><td><input type='number' name='pos_{i}' value='{s['page']}' min='1' style='width:4em' title='{E(_('page'))}'>"
                 f"<input type='hidden' name='id_{i}' value='{E(s['id'])}'></td>"
                 f"<td><input type='text' name='dn_{i}' value='{E(s['drawing_no'])}' style='width:14em'></td>"
                 f"<td><input type='text' name='title_{i}' value='{E(s['own_title'])}' placeholder='{E(s['title'])}' style='width:16em'></td>"
                 f"<td>{_fmt_select('fmt_' + str(i), s['format'], formats)}</td><td>{moves}</td><td>{_fit(s['fits'], s['needs'])}</td>"
                 f"<td><button class='btn sec' formaction='/sheets/relayout' name='relayout' value='{E(s['id'])}' "
                 f"title='{E(_('lay this sheet out again from how its objects are connected (preview first)'))}'>{E(_('Reposition…'))}</button></td></tr>")
    out += (f"<form method='post' action='/sheets/save'><input type='hidden' name='n' value='{len(sheets)}'>"
            f"<table class='nodt'><thead><tr><th>{E(_('page'))}</th><th>{E(_('drawing number'))}</th><th>{E(_('title (empty: from what is on it)'))}</th>"
            f"<th>{E(_('format'))}</th><th>{E(_('on this sheet'))}</th><th>{E(_('fits'))}</th><th></th></tr></thead><tbody>{rows}</tbody></table>"
            f"<p><button class='btn'>{E(_('Save'))}</button> <span class='k'>{E(_('The check of the format is made on the P&ID as it is now: generate it after a change to see it again.'))}</span></p></form>")
    if rep["typicals"]:
        out += "<h2>" + E(_("Typicals")) + "</h2><p class='help'>" + E(_("A typical is drawn on its own sheets, with TYPICAL written on them. When it is too big "
                                                                         "for one sheet, give it more parts and say which role goes on which part (the ports go with the role their line joins): "
                                                                         "every instance then has one block per part, each on the sheet you choose above.")) + "</p>"
    for t in rep["typicals"]:
        n = len(t["parts"])
        prow = ""
        for p in t["parts"]:
            sel = _fmt_select("tfmt_" + str(p["part"]), p["format"], formats)
            tpid = shm.typ_page_id(t["code"], p["part"])
            prow += (f"<tr><td>{p['part']}</td><td><input type='text' name='tdn_{p['part']}' value='{E(p['drawing_no'])}' style='width:16em'></td>"
                     f"<td>{sel}</td><td>{_fit(p['fits'], p['needs'])}</td>"
                     f"<td><button class='btn sec' formaction='/sheets/relayout' name='relayout' value='{E(tpid)}'>{E(_('Reposition…'))}</button></td></tr>")
        rrow = ""
        for r in t["roles"]:
            opts = "".join(f"<option value='{k}'{' selected' if k == r['part'] else ''}>{k}</option>" for k in range(1, n + 1))
            rrow += f"<tr><td>{E(r['role'])}</td><td><select name='role_{E(r['role'])}'>{opts}</select></td></tr>"
        out += (f"<h3>{E(t['code'])} — {E(t['name'])}</h3><form method='post' action='/sheets/typical'><input type='hidden' name='typical' value='{E(t['code'])}'>"
                f"<p>{E(_('parts'))} <input type='number' name='parts' value='{n}' min='1' max='9' style='width:4em'></p>"
                f"<table class='nodt'><thead><tr><th>{E(_('part'))}</th><th>{E(_('drawing number'))}</th><th>{E(_('format'))}</th><th>{E(_('fits'))}</th><th></th></tr></thead><tbody>{prow}</tbody></table>"
                f"<table class='nodt'><thead><tr><th>{E(_('role'))}</th><th>{E(_('part'))}</th></tr></thead><tbody>{rrow}</tbody></table>"
                f"<p><button class='btn'>{E(_('Save'))}</button></p></form>")
    return out


def edits_from_form(db, form: dict) -> dict:
    """The form of the sheets -> the parameters of sheets_edit (only what changed)."""
    rep = shm.report(db, fit=False)
    cur = {s["id"]: s for s in rep["sheets"]}
    moves, data, pos = [], [], []
    for i in range(int(form.get("n") or 0)):
        sid = form.get(f"id_{i}") or ""
        s = cur.get(sid)
        if s is None:
            continue
        d = {"sheet": sid}
        if (form.get(f"fmt_{i}") or s["format"]) != s["format"]:
            d["format"] = form.get(f"fmt_{i}")
        if (form.get(f"title_{i}") or "").strip() != s["own_title"]:
            d["title"] = (form.get(f"title_{i}") or "").strip()
        if (form.get(f"dn_{i}") or "").strip() and (form.get(f"dn_{i}") or "").strip() != s["drawing_no"]:
            d["drawing_no"] = form.get(f"dn_{i}").strip()
        if len(d) > 1:
            data.append(d)
        try:
            pos.append((float(form.get(f"pos_{i}") or s["page"]), i, sid))
        except ValueError:
            pos.append((float(s["page"]), i, sid))
        for b in s["blocks"]:
            to = form.get(f"to_{b['equipment']}_{b['part']}")
            if to and to != sid:
                mv = {"equipment": b["equipment"], "to": to}
                if b["typical"]:
                    mv["part"] = b["part"]
                moves.append(mv)
    order = [sid for _p, _i, sid in sorted(pos)]
    out = {}
    if moves:
        out["moves"] = moves
    if data:
        out["sheets"] = data
    if order != [s["id"] for s in rep["sheets"]]:
        out["order"] = order
    return out


def typical_from_form(db, form: dict) -> dict:
    code = (form.get("typical") or "").strip()
    rep = shm.report(db, fit=False)
    t = next((x for x in rep["typicals"] if x["code"] == code), None)
    if t is None:
        return {"typicals": [{"typical": code}]}
    edit: dict = {"typical": code}
    n = len(t["parts"])
    if (form.get("parts") or str(n)) != str(n):
        edit["parts"] = form.get("parts")
    edit["formats"] = [form.get(f"tfmt_{p['part']}") or p["format"] for p in t["parts"]]
    edit["drawing_nos"] = [(form.get(f"tdn_{p['part']}") or "").strip() or p["drawing_no"] for p in t["parts"]]
    roles = {}
    for r in t["roles"]:
        v = form.get(f"role_{r['role']}")
        if v and v != str(r["part"]):
            roles[r["role"]] = v
    if roles:
        edit["roles"] = roles
    return {"typicals": [edit]}
