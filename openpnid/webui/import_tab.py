"""0.15 — the page Import of the dashboard: the tagged items of a spreadsheet into the project, through the operation items_import.
First a preview; what the sheet names and the project has not (cells, units, equipment) is created only when ticked; every item
already in the project is overwritten or skipped as you choose — one by one, or one choice for all of them."""

from __future__ import annotations

import html

from ..i18n import _

E = html.escape


def params_from_form(form: dict) -> dict:
    p = {"file": (form.get("file") or "").strip()}
    if form.get("sheet", "").strip():
        p["sheet"] = form["sheet"].strip()
    if form.get("create_missing"):
        p["create_missing"] = True
    existing = {}
    if form.get("all") in ("overwrite", "skip"):
        existing["*"] = form["all"]
    for k, v in form.items():
        if k.startswith("ex.") and v in ("overwrite", "skip"):
            existing[k[3:]] = v
    if existing:
        p["existing"] = existing
    return p


def _hidden(p: dict) -> str:
    out = f"<input type='hidden' name='file' value='{E(p['file'])}'>"
    if p.get("sheet"):
        out += f"<input type='hidden' name='sheet' value='{E(p['sheet'])}'>"
    if p.get("create_missing"):
        out += "<input type='hidden' name='create_missing' value='1'>"
    for k, v in (p.get("existing") or {}).items():
        out += f"<input type='hidden' name='{'all' if k == '*' else 'ex.' + E(k)}' value='{E(v)}'>"
    return out


def page(form: dict | None = None, result: dict | None = None) -> str:
    form = form or {}
    p = params_from_form(form) if form else {"file": ""}
    out = (f"<h2>{E(_('Import items from a spreadsheet'))}</h2><p class='help'>"
           + E(_("One row per tagged item: cell, unit, equipment, class and name are required (a row without them is left out, never guessed); then the "
                 "client tag, the service and any attribute of the catalog by its key, with the unit of measure in the header (power_rated [kW]) or in the "
                 "cell (5,5 kW). .csv, .ods (LibreOffice) and .xlsx (Excel). Every value comes in as proposed; the tags are given by the Load.")) + "</p>"
           f"<p><a class='btn sec' href='/import/template.csv'>{E(_('Download the template (CSV)'))}</a></p>"
           f"<form method='post' action='/import'><input type='text' name='file' value='{E(p['file'])}' style='max-width:520px' "
           f"placeholder='{E(_('the path of the file on this computer'))}'> <input type='text' name='sheet' value='{E(p.get('sheet', ''))}' "
           f"style='max-width:140px' placeholder='{E(_('sheet (first)'))}'> <button class='btn' name='go' value='preview'>{E(_('Preview'))}</button></form>")
    if not result:
        return out
    if not result.get("ok"):
        err = result["error"]
        data = err.get("data") or {}
        out += f"<div class='banner'>{E(err['message'])}</div>"
        if err["code"] == "confirm_hierarchy":
            m = data.get("missing") or {}
            items = [_("cell {code} {name}").format(code=c, name=n) for c, n in (m.get("cells") or {}).items()]
            items += [_("unit {code} {name}").format(code=u, name=n) for u, n in (m.get("units") or {}).items()]
            items += [_("equipment {name}").format(name=e) for e in m.get("equipment") or []]
            out += ("<form method='post' action='/import'>" + _hidden({**p, "create_missing": False})
                    + "<ul>" + "".join(f"<li>{E(x)}</li>" for x in items) + "</ul>"
                    f"<label class='inline' style='font-weight:normal'><input type='checkbox' name='create_missing' value='1'> {E(_('create them'))}</label> "
                    f"<button class='btn' name='go' value='preview'>{E(_('Preview again'))}</button></form>")
        elif err["code"] == "choose":
            rows = "".join(f"<tr><td>{E(k)}</td><td><label class='inline' style='font-weight:normal'><input type='radio' name='ex.{E(k)}' value='overwrite'> "
                           f"{E(_('overwrite'))}</label> <label class='inline' style='font-weight:normal'><input type='radio' name='ex.{E(k)}' value='skip'> "
                           f"{E(_('skip'))}</label></td></tr>" for k in data.get("existing") or [])
            out += ("<form method='post' action='/import'>" + _hidden({k: v for k, v in p.items() if k != "existing"})
                    + f"<p>{E(_('Already in the project — reimport and overwrite, or skip?'))}</p><table class='nodt'><tbody>{rows}</tbody></table>"
                    f"<p>{E(_('apply to all the others'))}: <select name='all'><option value=''>—</option><option value='overwrite'>{E(_('overwrite'))}</option>"
                    f"<option value='skip'>{E(_('skip'))}</option></select> <button class='btn' name='go' value='preview'>{E(_('Preview again'))}</button></p></form>")
        return out
    head = _("Preview — nothing written yet") if result.get("preview") else _("Imported")
    out += f"<h2>{E(head)}</h2><ul>" + "".join(f"<li>{E(c)}</li>" for c in result.get("changes", [])) + "</ul>"
    if result.get("warnings"):
        out += f"<details open><summary>{E(_('{n} note(s)').format(n=len(result['warnings'])))}</summary><ul>" + "".join(
            f"<li>{E(w)}</li>" for w in result["warnings"]) + "</ul></details>"
    if result.get("preview"):
        out += (f"<form method='post' action='/import'>{_hidden(p)}<button class='btn' name='go' value='import'>{E(_('Import'))}</button> "
                f"<a class='btn sec' href='/import'>{E(_('Cancel'))}</a></form>")
    else:
        out += f"<p><a class='btn' href='/'>{E(_('Back to the project'))}</a> <a class='btn sec' href='/view/v_sub_equipment'>{E(_('See the items'))}</a></p>"
    return out
