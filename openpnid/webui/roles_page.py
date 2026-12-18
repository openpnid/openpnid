"""0.15.89 (point 52 of the list): the page Roles — the roles of the components on three levels (standard, the user's library, the
project), per class, with where each one comes from; a difference written in the project or in the library, and taken back. Everything
goes through the operations roles / role_set / role_reset."""

from __future__ import annotations

from html import escape
from urllib.parse import quote

from .. import role_catalog as rc
from ..i18n import _
from ..ops.roles import KINDS, class_rows, switched_off

E = lambda s: escape(str(s if s is not None else ""), quote=True)        # noqa: E731

ORIGIN_STYLE = {"standard": "", "library": "background:#eef6fb", "project": "background:#fbe9df"}


def _origin(o: str) -> str:
    return {"standard": _("standard"), "library": _("library"), "project": _("project")}.get(o, o)


def page(db, root, config: dict, q: dict) -> str:
    cat = db.ccat or {}
    files = rc.level_files(root, config)
    out = [f"<p class='help'>{E(_('Three levels, one above the other: the standard roles of the program; your own library (a folder chosen in Settings › Program › roles library, shared by your projects, a company library too); the roles of this project. A level writes only what it changes — a new role, new fields of a role, a role for a class, a role a class no longer offers — and the level above wins, field by field. A role is never renamed: add a synonym.'))}</p>"]
    lib = files.get("library")
    levels = ("<table><tbody>"
              + f"<tr><th>{E(_('standard'))}</th><td><code>openpnid/component_catalog.json</code> — {E(_('with the program, never changed here'))}</td></tr>"
              + f"<tr><th>{E(_('library'))}</th><td>" + (f"<code>{E(lib.as_posix())}</code>" if lib else
                                                        E(_('not set')) + f" — <a href='/settings'>{E(_('Settings › Program › roles library'))}</a>") + "</td></tr>"
              + f"<tr><th>{E(_('project'))}</th><td><code>{E(rc.PROJECT_FILE.as_posix())}</code></td></tr></tbody></table>")
    out.append(levels)
    for code, lvl in sorted(((cat.get("_origins") or {}).get("shadowed") or {}).items()):
        out.append("<div class='banner' style='background:#fff6e0;border-color:#a33e03'>" + E(_("The standard has a role {role} too: the one of your {level} wins. To take the standard's, use 'back to the level below' on it.").format(role=code, level=_origin(lvl))) + "</div>")
    for pr in cat.get("_problems") or []:
        out.append(f"<div class='banner' style='background:#fdecea;border-color:#a33e03'>{E(pr)}</div>")
    if q.get("error", [None])[0]:
        out.append(f"<div class='banner' style='background:#fdecea;border-color:#a33e03'>{E(q['error'][0])}</div>")
    if q.get("preview", [None])[0]:
        out.append("<div class='banner'><b>" + E(_("Preview — nothing written yet:")) + "</b><br>" + "<br>".join(E(x) for x in q["preview"][0].split("\n")) + "</div>")
    classes = sorted(set((cat.get("classes") or {}).keys()) | set((cat.get("alias") or {}).keys()))
    cls = (q.get("class", [""])[0] or "").strip().upper()
    variant = (q.get("variant", [""])[0] or "").strip()
    opts = "".join(f"<option value='{E(c)}'{' selected' if c == cls else ''}>{E(c)}</option>" for c in classes)
    out.append(f"<form method='get' action='/roles' class='inline'><label>{E(_('class'))} <select name='class' onchange='this.form.submit()' style='width:auto'>"
               f"<option value=''>—</option>{opts}</select></label> ")
    if cls:
        base = (cat.get("alias") or {}).get(cls, cls)
        vs = sorted(((cat.get("variants") or {}).get(base) or {}).keys())
        if vs:
            vopts = "".join(f"<option value='{E(v)}'{' selected' if v == variant else ''}>{E(v)}</option>" for v in vs)
            out.append(f"<label>{E(_('variant'))} <select name='variant' onchange='this.form.submit()' style='width:auto'><option value=''>{E(_('(the class)'))}</option>{vopts}</select></label>")
    out.append(" <button class='btn sec'>" + E(_("Show")) + "</button></form>")
    if not cls:
        rows = sorted((cat.get("roles") or {}).items())
        own = [(k, v) for k, v in rows if rc.origin_of_role(cat, k) != "standard"]
        out.append("<h2>" + E(_("Roles of your library and of the project")) + "</h2>")
        if not own:
            out.append("<p>" + E(_("None: every role is the standard one. Choose a class to see its roles.")) + "</p>")
        else:
            out.append(_table([{"role": k, "name": v.get("name", k), "kind": v.get("kind", ""), "direction": v.get("direction", ""), "level": "",
                                "multiple": False, "description": v.get("description", ""), "origin": rc.origin_of_role(cat, k),
                                "role_origin": rc.origin_of_role(cat, k)} for k, v in own], "", ""))
        out.append(_form("", "", {}))
        return "".join(out)
    rows = class_rows(cat, cls, variant)
    where = f"{cls} {variant}".strip()
    out.append("<h2>" + E(_("Roles of {where}").format(where=where)) + "</h2>")
    out.append(_table(rows, cls, variant))
    off = switched_off(cat, cls, variant)
    if off:
        out.append("<p class='help'>" + E(_("Switched off: {list}").format(list=", ".join(f"{o['role']} ({_origin(o['origin'])})" for o in off))) + "</p>")
    out.append(_form(cls, variant, {}))
    return "".join(out)


def _table(rows: list[dict], cls: str, variant: str) -> str:
    head = "".join(f"<th>{E(h)}</th>" for h in (_("role"), _("name"), _("kind"), _("direction"), _("level"), _("multiple"), _("from"), _("description"), ""))
    body = []
    for r in rows:
        style = ORIGIN_STYLE.get(r["origin"].split(":")[0], "")
        back = ""
        lvl = r["origin"] if r["origin"] in ("library", "project") else (r["role_origin"] if r["role_origin"] in ("library", "project") else "")
        if lvl:
            back = (f"<form method='post' action='/roles/reset' class='inline'><input type='hidden' name='role' value='{E(r['role'])}'>"
                    f"<input type='hidden' name='level' value='{E(lvl)}'><input type='hidden' name='class' value='{E(cls)}'>"
                    f"<input type='hidden' name='variant' value='{E(variant)}'>"
                    f"<button class='btn sec' title='{E(_('take back what the {level} writes: the level below holds again').format(level=_origin(lvl)))}'>"
                    f"{E(_('back to the level below'))}</button></form>")
        origin = _origin(r["origin"]) + (f" ({_('role')}: {_origin(r['role_origin'])})" if r.get("role_origin") not in (None, "standard", r["origin"]) else "")
        body.append(f"<tr style='{style}'><td><code>{E(r['role'])}</code></td><td>{E(r['name'])}</td><td>{E(r['kind'])}</td><td>{E(r['direction'])}</td>"
                    f"<td>{E(r['level'])}</td><td>{'✓' if r['multiple'] else ''}</td><td>{E(origin)}</td><td>{E(r['description'])}</td><td>{back}</td></tr>")
    return f"<div class='wrap'><table data-nofilter='1'><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></div>"


def _form(cls: str, variant: str, v: dict) -> str:
    kinds = "".join(f"<option value='{k}'>{k}</option>" for k in ("",) + KINDS)
    dirs = "".join(f"<option value='{k}'>{k}</option>" for k in ("", "in", "out", "bidir"))
    lv = "".join(f"<option value='{k}'>{k}</option>" for k in ("", "R", "D", "O"))
    where = f"{cls} {variant}".strip()
    return ("<h2>" + E(_("Write a difference")) + "</h2>"
            f"<form method='post' action='/roles'><input type='hidden' name='class' value='{E(cls)}'><input type='hidden' name='variant' value='{E(variant)}'>"
            "<table><tbody>"
            f"<tr><th>{E(_('in'))}</th><td><label><input type='radio' name='level' value='project' checked> {E(_('this project'))}</label> "
            f"<label><input type='radio' name='level' value='library'> {E(_('my library (every project that uses it)'))}</label></td></tr>"
            f"<tr><th>{E(_('role'))}</th><td><input type='text' name='role' placeholder='electric_heater' style='max-width:220px'> "
            f"<span class='help'>{E(_('the code: lowercase, digits and _; an existing one to change it, a new one to add it'))}</span></td></tr>"
            f"<tr><th>{E(_('name'))}</th><td><input type='text' name='name' style='max-width:320px'></td></tr>"
            f"<tr><th>{E(_('kind'))}</th><td><select name='kind' style='width:auto'>{kinds}</select> {E(_('direction'))} <select name='direction' style='width:auto'>{dirs}</select> "
            f"<span class='help'>{E(_('the kind is needed for a new role'))}</span></td></tr>"
            f"<tr><th>{E(_('description'))}</th><td><input type='text' name='description' style='max-width:520px'></td></tr>"
            f"<tr><th>{E(_('synonyms'))}</th><td><input type='text' name='synonyms' placeholder='heating element, heater' style='max-width:420px'></td></tr>"
            + (f"<tr><th>{E(where)}</th><td>{E(_('level'))} <select name='rule_level' style='width:auto'>{lv}</select> "
               f"<label><input type='checkbox' name='multiple' value='1'> {E(_('more than one'))}</label> "
               f"<label><input type='checkbox' name='disable' value='1'> {E(_('no longer offered by {where}').format(where=where))}</label></td></tr>" if cls else "")
            + "</tbody></table>"
            f"<p><button class='btn sec' name='go' value='preview'>{E(_('Preview'))}</button> <button class='btn' name='go' value='save'>{E(_('Save'))}</button></p></form>")


def post(app, user: str | None, form: dict, reset: bool) -> str:
    """POST /roles and /roles/reset: the operation, then back to the page (with the preview, the error or the result)."""
    from .. import ops
    cls, variant = (form.get("class") or "").strip(), (form.get("variant") or "").strip()
    page_url = "/roles" + (f"?class={quote(cls)}" + (f"&variant={quote(variant)}" if variant else "") if cls else "")
    sep = "&" if "?" in page_url else "?"
    if reset:
        params = {k: form[k].strip() for k in ("role", "level", "class", "variant") if (form.get(k) or "").strip()}
        res = ops.run(app.root, "role_reset", params, actor=user or None)
    else:
        params = {k: form[k].strip() for k in ("role", "level", "name", "kind", "direction", "description", "synonyms", "class", "variant", "rule_level")
                  if (form.get(k) or "").strip()}
        if form.get("multiple"):
            params["multiple"] = True
        if form.get("disable"):
            params["disable"] = True
        res = ops.run(app.root, "role_set", params, actor=user or None, preview=(form.get("go") == "preview"))
    if not res.get("ok"):
        return page_url + sep + "error=" + quote(str((res.get("error") or {}).get("message") or "?"))
    if form.get("go") == "preview" and not reset:
        return page_url + sep + "preview=" + quote("\n".join(res.get("changes") or []))
    app.state.flash = ("\n".join(list(res.get("changes") or []) + list(res.get("warnings") or [])), True)
    return page_url
