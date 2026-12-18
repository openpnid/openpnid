"""0.15.66 (point 60) — the tab Parts of the dashboard: the catalogs of the components a skid builder buys, kept outside the project.

    /parts                    the tree of a catalog and the parts under the group chosen, with filters; the catalogs this project uses
    /parts/entry, /parts/new  one group, part or spare: every field with where it comes from (written here, or inherited from a group)
    /parts/suppliers          the register of the suppliers; /parts/supplier: the parts one supplier sells
    /parts/fields             the fields of the user and the matching keys of the classes
    /parts/trash              what was deleted, restorable
A person writes in the catalog from here directly (an AI goes through the operations and asks: openpnid/ops/parts.py).
"""

from __future__ import annotations

import html
import json
from urllib.parse import quote, urlencode

from .. import parts as pt
from ..i18n import _

E = html.escape

CSS = """
.partsgrid{display:grid;grid-template-columns:minmax(240px,330px) 1fr;gap:14px;align-items:start}
.partstree{background:#fff;border:1px solid #d6dee3;border-radius:4px;padding:8px 10px;max-height:78vh;overflow:auto;font-size:13px}
.partstree ul{list-style:none;padding-left:14px;margin:2px 0}.partstree>ul{padding-left:0}.partstree a{text-decoration:none}
.partstree a.on{font-weight:bold;background:#eef6fb;border-radius:3px;padding:0 3px}.partstree .n{color:#8a99a4;font-size:11px}
.partstree .obs{color:#8a99a4;text-decoration:line-through}
td.old,span.old{color:#a33e03;font-weight:bold}.inh{color:#8a99a4;font-size:12px}.inh b{color:#5a6a75}
table.pform td{vertical-align:top}table.pform td input,table.pform td select{max-width:260px}table.pform td.v{white-space:nowrap}
table.pform td.v input,table.pform td.v select{width:auto;min-width:120px}table.pform td.v input.u{max-width:70px;min-width:50px}
.corp{background:#f3f4f5;border:1px dashed #8a99a4;border-radius:4px;padding:8px 12px;color:#5a6a75;margin:10px 0}
.corp .btn{background:#c6cdd2;border-color:#c6cdd2;color:#fff;cursor:not-allowed}
button.corpgrey{opacity:.45;cursor:not-allowed}a.corpgrey{color:#8a99a4;font-size:12px}
"""

SCALAR_FIELDS = (("description", "description"), ("maker", "maker"), ("model", "model"), ("purchase_description", "purchase description"),
                 ("unit", "unit of purchase"), ("notes", "notes"))
PRICE_FIELDS = (("price", "price"), ("currency", "currency"), ("price_date", "price date"), ("price_supplier", "price from"))


# ------------------------------------------------------------------------------------------------------------ helpers
def _q(**kw) -> str:
    return urlencode({k: v for k, v in kw.items() if v not in (None, "")})


def _cfg(db) -> dict:
    return db.config


def _cat_of(db, code: str | None) -> pt.Catalog | None:
    found = pt.catalogs(_cfg(db))
    if code:
        return next((c for c in found if c.code == code), None)
    act = pt.active_catalogs(_cfg(db))
    sett = pt.project_settings(_cfg(db))
    return next((c for c in act if c.code == sett["write_to"]), None) or (act[0] if act else (found[0] if found else None))


def _num_or_text(v: str):
    """A number when the text is one (25, 2.5, 2,5), else the text."""
    v = (v or "").strip()
    if v == "":
        return ""
    t = v.replace(",", ".")
    try:
        f = float(t)
    except ValueError:
        return v
    if f != f or f in (float("inf"), float("-inf")):
        return v
    return int(f) if f.is_integer() and "." not in t and "e" not in t.lower() else f


def _origin_text(cat: pt.Catalog, nodes: dict, origin: str | None, me: str) -> str:
    if not origin:
        return ""
    if origin == me:
        return _("written here")
    n = nodes.get(origin) or {}
    return _("from {code} {name}").format(code=origin, name=n.get("name", ""))


def _price_cell(r: dict, months: int) -> str:
    if r.get("price") in (None, ""):
        return ""
    old = pt.price_is_old(r.get("price_date", ""), months)
    title = _("older than {n} months, or without a date: ask again before quoting").format(n=months) if old else ""
    return f"<span class='{'old' if old else ''}' title='{E(title)}'>{E(str(r['price']))} {E(r.get('currency') or '')}</span>"


def corporate_box(what: str = "", ref: str = "") -> str:
    """A function of OpenPnID Corporate: shown, grey, not clickable (point 60)."""
    from .. import parts_costing
    return parts_costing.grey_box(what, ref)


# ------------------------------------------------------------------------------------------------------------ pages
def head(db, cat: pt.Catalog | None, here: str) -> str:
    found = pt.catalogs(_cfg(db))
    links = []
    if cat:
        for path, label in (("/parts", _("Tree")), ("/parts/suppliers", _("Suppliers")), ("/parts/fields", _("Fields")), ("/parts/trash", _("Trash"))):
            cls = "btn" if path == here else "btn sec"
            links.append(f"<a class='{cls}' href='{path}?{_q(cat=cat.code)}'>{E(label)}</a>")
    sel = ""
    if len(found) > 1 and cat:
        opts = "".join(f"<option value='{E(c.code)}'{' selected' if c.code == cat.code else ''}>{E(c.code)} — {E(c.name)}</option>" for c in found)
        sel = (f"<form class='inline' method='get' action='{here}'><select name='cat' style='max-width:260px' onchange='this.form.submit()'>{opts}</select></form> ")
    return f"<p>{sel}{' '.join(links)}</p>"


def new_catalog_form() -> str:
    from ..project import DATA_DIR
    return (f"<details open><summary><b>{E(_('New catalog'))}</b></summary>"
            f"<form method='post' action='/parts/catalog-new' class='grid' style='grid-template-columns:160px 1fr'>"
            f"<span class='lbl'>{E(_('code'))}</span><input type='text' name='code' placeholder='ACME' required>"
            f"<span class='lbl'>{E(_('name'))}</span><input type='text' name='name' placeholder='{E(_('Our valves and motors'))}'>"
            f"<span class='lbl'>{E(_('currency'))}</span><input type='text' name='currency' value='EUR'>"
            f"<span class='lbl'>{E(_('folder'))}</span><input type='text' name='folder' placeholder='{E((DATA_DIR / 'parts' / 'CODE').as_posix())}'>"
            f"<span></span><span><button class='btn'>{E(_('Create'))}</button> <span class='help'>{E(_('empty folder: the parts folder of OpenPnID; a shared folder is added in Settings › Program › parts catalogs'))}</span></span>"
            f"</form></details>")


def use_form(db) -> str:
    """Which catalogs this project uses, and the one it writes to."""
    found = pt.catalogs(_cfg(db))
    if not found:
        return ""
    sett = pt.project_settings(_cfg(db))
    ticks = " ".join(f"<label class='inline' style='display:inline;font-weight:normal;margin-right:10px'><input type='checkbox' name='use.{E(c.code)}'"
                     f"{' checked' if c.code in sett['catalogs'] else ''}> {E(c.code)}</label>" for c in found)
    opts = "<option value=''>—</option>" + "".join(f"<option{' selected' if c.code == sett['write_to'] else ''}>{E(c.code)}</option>" for c in found)
    return (f"<details><summary>{E(_('This project uses'))}: {E(', '.join(sett['catalogs']) or _('every catalog found'))}</summary>"
            f"<form method='post' action='/parts/use'><p>{ticks}</p><p class='help'>{E(_('none ticked: every catalog found'))}</p>"
            f"<p>{E(_('new entries go to'))} <select name='write_to' style='max-width:200px'>{opts}</select> "
            f"<button class='btn'>{E(_('Save'))}</button></p></form></details>")


def tree_html(cat: pt.Catalog, node: str, show_obsolete: bool) -> str:
    def walk(items):
        out = []
        for it in items:
            label = f"{E(it['name'] or it['id'])}"
            if it["kind"] == "group" and it.get("class"):
                label += f" <span class='k'>{E(it['class'])}</span>"
            cls = ("on " if it["id"] == node else "") + ("obs" if it["status"] == "obsolete" else "")
            if it["kind"] == "group":
                sub = walk(it["children"])
                out.append(f"<li><a class='{cls}' href='/parts?{_q(cat=cat.code, node=it['id'], obs='1' if show_obsolete else '')}'>{label}</a> "
                           f"<span class='n'>{it['count']}</span>{('<ul>' + sub + '</ul>') if sub else ''}</li>")
        return "".join(out)
    root = f"<a class='{'on' if not node else ''}' href='/parts?{_q(cat=cat.code)}'>{E(cat.name)}</a>"
    return f"<div class='partstree'>{root}<ul>{walk(cat.tree(show_obsolete))}</ul></div>"


def main_page(db, q: dict, msg: str = "", error: str = "") -> str:
    out = []
    if error:
        out.append(f"<div class='banner'>{E(error)}</div>")
    if msg:
        out.append(f"<div class='banner' style='background:#eaf6e6;border-color:#18a303'>{E(msg)}</div>")
    out.append("<p class='help'>" + E(_("The catalog of the components you buy again and again, outside the project: groups hold what their parts have in "
                                         "common, a part writes only what is its own and inherits the rest.")) + " <a href='/help/parts'>" + E(_("Help")) + "</a></p>")
    cat = _cat_of(db, q.get("cat"))
    if cat is None:
        out.append("<p>" + E(_("No parts catalog yet.")) + "</p>" + new_catalog_form())
        return "".join(out)
    nodes = cat.nodes()
    node = q.get("node", "")
    if node and node not in nodes:
        node = ""
    obs = bool(q.get("obs"))
    out.append(head(db, cat, "/parts"))
    for p_ in cat.problems:
        out.append(f"<div class='banner'>{E(p_)}</div>")
    months = pt.project_settings(_cfg(db))["price_max_age_months"]
    # the right side: where we are, what can be made here, the parts under it
    crumbs = [f"<a href='/parts?{_q(cat=cat.code)}'>{E(cat.name)}</a>"] + [
        f"<a href='/parts?{_q(cat=cat.code, node=n['id'])}'>{E(n.get('name') or n['id'])}</a>" for n in reversed(cat.chain(node, nodes))] if node else [E(cat.name)]
    right = [f"<nav class='crumbs'>{' <span class=sep>›</span> '.join(crumbs)}</nav>"]
    if node:
        right.append(f"<p><a class='btn sec' href='/parts/entry?{_q(cat=cat.code, id=node)}'>{E(_('Open the group'))}</a> ")
    else:
        right.append("<p>")
    for kind, label in (("group", _("New group")), ("part", _("New part")), ("spare", _("New spare"))):
        if kind == "part" and not node:
            continue
        right.append(f"<a class='btn' href='/parts/new?{_q(cat=cat.code, parent=node if kind != 'spare' or node else '', kind=kind)}'>{E(label)}</a> ")
    right.append("</p>")
    classes = sorted(pt.class_codes())
    copts = "".join(f"<option value='{c}'>{c} — {E(pt.class_title(c))}</option>" for c in classes)
    right.append(f"<details><summary>{E(_('Start from the class tree'))}</summary><form method='post' action='/parts/start-class'>"
                 f"<input type='hidden' name='cat' value='{E(cat.code)}'><select name='class' style='max-width:360px'>{copts}</select> "
                 f"<button class='btn'>{E(_('Make the groups'))}</button> <span class='help'>{E(_('category › family › class, made when missing'))}</span></form></details>")
    # filters
    sups = cat.suppliers()
    sopts = "<option value=''>" + E(_("any supplier")) + "</option>" + "".join(
        f"<option value='{E(s['code'])}'{' selected' if q.get('sup') == s['code'] else ''}>{E(s['code'])}</option>" for s in sups)
    clopts = "<option value=''>" + E(_("any class")) + "</option>" + "".join(
        f"<option{' selected' if q.get('cls') == c else ''}>{c}</option>" for c in sorted({r.get('class') for r in cat.parts(('part',)) if r.get('class')}))
    right.append(f"<form method='get' action='/parts' class='dtbar'><input type='hidden' name='cat' value='{E(cat.code)}'><input type='hidden' name='node' value='{E(node)}'>"
                 f"<input type='text' class='filter' name='q' value='{E(q.get('q', ''))}' placeholder='{E(_('words: code, name, maker, model, stock code, supplier code, values'))}'>"
                 f"<select name='cls' style='max-width:140px'>{clopts}</select><select name='sup' style='max-width:160px'>{sopts}</select>"
                 f"<label class='inline' style='display:inline;font-weight:normal'><input type='checkbox' name='obs' value='1'{' checked' if obs else ''}> {E(_('show obsolete'))}</label>"
                 f"<button class='btn sec'>{E(_('Search'))}</button></form>")
    found = cat.search(q.get("q", ""), q.get("cls", ""), "", "" if obs else "active", q.get("sup", ""), node, ("part", "spare"))
    if found:
        rows = []
        for r in found:
            sup = r.get("suppliers") or []
            pref = next((s for s in sup if s.get("preferred")), sup[0] if sup else {})
            name = r.get("name") or r.get("description") or ""
            st = "" if r["status"] == "active" else f" <span class='k'>{E(_('obsolete'))}</span>"
            rows.append(f"<tr><td><a class='tag' href='/parts/entry?{_q(cat=cat.code, id=r['id'])}'>{E(r['id'])}</a>{st}</td><td>{E(name)}</td>"
                        f"<td>{E(r.get('class', '') or _('spare'))}</td><td>{E(' '.join(str(x) for x in (r.get('maker', ''), r.get('model', '')) if x))}</td>"
                        f"<td>{E(str(r.get('stock_code', '')))}</td><td>{E(pref.get('supplier', ''))}</td><td>{_price_cell(r, months)}</td><td>{E(str(r.get('price_date', '')))}</td></tr>")
        right.append(f"<table><tr><th>{_('code')}</th><th>{_('name')}</th><th>{_('class')}</th><th>{_('maker / model')}</th><th>{_('stock code')}</th>"
                     f"<th>{_('preferred supplier')}</th><th>{_('price')}</th><th>{_('date')}</th></tr>{''.join(rows)}</table>")
    else:
        right.append("<p class='help'>" + E(_("No part here yet.")) + "</p>")
    right.append(f"<p><a class='btn sec' href='/parts/match'>{E(_('Match the project…'))}</a> <a class='btn sec' href='/parts/from-project'>{E(_('From the project…'))}</a> <span class='help'>"
                 f"{E(_('the objects of this project that are not from a catalog, grouped: put them into the catalog'))}</span></p>")
    right.append(f"<details><summary>{E(_('Spreadsheet (ODS)'))}</summary><p><form class='inline' method='post' action='/parts/export'>"
                 f"<input type='hidden' name='cat' value='{E(cat.code)}'><button class='btn sec'>{E(_('Export ODS'))}</button></form> "
                 f"<span class='help'>{E(_('in the project folder, 04_lists/parts; grey = inherited'))}</span></p>"
                 f"<form method='post' action='/parts/import'><input type='hidden' name='cat' value='{E(cat.code)}'>"
                 f"<input type='text' name='file' placeholder='04_lists/parts/{E(cat.code)}_parts.ods' style='max-width:420px'> "
                 f"<button class='btn sec'>{E(_('Import ODS…'))}</button> <span class='help'>{E(_('a preview of every change first'))}</span></form></details>")
    right.append(corporate_box("bom"))
    out.append(f"<div class='partsgrid'>{tree_html(cat, node, obs)}<div>{''.join(right)}</div></div>")
    out.append("<h2>" + E(_("Catalogs")) + "</h2>")
    rows = []
    for c in pt.catalogs(_cfg(db)):
        n = c.nodes()
        rows.append(f"<tr><td><a href='/parts?{_q(cat=c.code)}'>{E(c.code)}</a></td><td>{E(c.name)}</td><td class='k'>{E(c.folder.as_posix())}</td>"
                    f"<td>{sum(1 for x in n.values() if x.get('kind') == 'part')}</td><td>{E(c.currency)}</td></tr>")
    out.append(f"<table><tr><th>{_('code')}</th><th>{_('name')}</th><th>{_('folder')}</th><th>{_('parts')}</th><th>{_('currency')}</th></tr>{''.join(rows)}</table>")
    out.append(use_form(db))
    out.append(new_catalog_form().replace("<details open>", "<details>"))
    return "".join(out)


def _input(name: str, value, placeholder: str = "", width: int = 260, typ: str = "text") -> str:
    v = "" if value in (None, "") else (json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else str(value))
    return f"<input type='{typ}' name='{E(name)}' value='{E(v)}' placeholder='{E(str(placeholder or ''))}' style='max-width:{width}px'>"


def _select(name: str, value, options, blank: str = "") -> str:
    opts = f"<option value=''>{E(blank)}</option>" + "".join(
        f"<option value='{E(str(o))}'{' selected' if str(o) == str(value or '') else ''}>{E(str(lbl))}</option>" for o, lbl in options)
    return f"<select name='{E(name)}' style='max-width:260px'>{opts}</select>"


def entry_page(db, cat: pt.Catalog, rec: dict, error: str = "", msg: str = "") -> str:
    """The page of one entry. `rec` = what the entry writes itself (from the file, or the values just typed when a Save was refused)."""
    nodes = cat.nodes()
    new = not rec.get("id") or rec["id"] not in nodes
    kind = rec.get("kind", "part")
    view = dict(nodes)
    probe = rec.get("id") or "__new__"
    view[probe] = {**rec, "id": probe}
    res = cat.resolve(probe, view)
    origin = res["origin"]

    def inh(key: str, attr: str | None = None) -> str:
        """The inherited value of a field (what the part has when nothing is written here) and where it comes from."""
        parent = rec.get("parent")
        if not parent or parent not in nodes:
            return ""
        up = cat.resolve(parent, nodes)
        val = (up.get("attrs") or {}).get(attr) if attr else (up.get("fields") or {}).get(key[7:]) if key.startswith("fields.") else up.get(key)
        src = up["origin"].get(f"attrs.{attr}" if attr else key)
        if val in (None, "", []) or not src:
            return ""
        txt = pt.attr_text(val) if attr else str(val)
        return f"<span class='inh'>{E(_('inherited'))}: <b>{E(txt)}</b> · {E(_origin_text(cat, nodes, src, ''))}</span>"

    out = []
    if error:
        out.append(f"<div class='banner'>{E(error)}</div>")
    if msg:
        out.append(f"<div class='banner' style='background:#eaf6e6;border-color:#18a303'>{E(msg)}</div>")
    out.append(head(db, cat, "/parts"))
    chain = cat.chain(rec.get("parent") or "", nodes) if rec.get("parent") else []
    crumbs = [f"<a href='/parts?{_q(cat=cat.code)}'>{E(cat.name)}</a>"] + [f"<a href='/parts/entry?{_q(cat=cat.code, id=n['id'])}'>{E(n.get('name') or n['id'])}</a>" for n in reversed(chain)]
    crumbs.append(f"<b>{E(_('new') if new else rec['id'])}</b>")
    out.append(f"<nav class='crumbs'>{' <span class=sep>›</span> '.join(crumbs)}</nav>")
    kind_label = {"group": _("group"), "part": _("part"), "spare": _("spare")}[kind]
    status = res.get("status", "active")
    if not new:
        out.append(f"<p class='k'>{E(kind_label)} · {E(_('status'))} {E(status)} · {E(_('hash'))} {E(res['hash'])}</p>")
    if not new and kind == "group":
        n = cat.affected(rec["id"])
        if n:
            out.append("<p class='help'>" + E(_("Changing this group changes the {n} part(s) under it; the projects that use them see it in their Check.").format(n=n)) + "</p>")
    out.append(f"<form method='post' action='/parts/save'><input type='hidden' name='cat' value='{E(cat.code)}'><input type='hidden' name='id' value='{E(rec.get('id', '') if not new else '')}'>"
               f"<input type='hidden' name='kind' value='{E(kind)}'><input type='hidden' name='parent' value='{E(rec.get('parent') or '')}'>")
    rows = [f"<tr><td class='lbl'>{E(_('name'))}</td><td class='v'>{_input('name', rec.get('name'), '', 420)}</td><td></td></tr>"]
    above = cat.class_above(rec.get("parent"), nodes)
    if kind != "spare":
        if above:
            rows.append(f"<tr><td class='lbl'>{E(_('class'))}</td><td class='v'><b>{E(above)}</b> {E(pt.class_title(above))}</td><td class='inh'>{E(_('fixed by a group above'))}</td></tr>")
        else:
            copts = [(c, f"{c} — {pt.class_title(c)}") for c in sorted(pt.class_codes())]
            rows.append(f"<tr><td class='lbl'>{E(_('class'))}</td><td class='v'>{_select('class', rec.get('class'), copts, '—')}</td>"
                        f"<td class='inh'>{E(_('fixed for everything under this entry'))}</td></tr>")
    for key, label in SCALAR_FIELDS:
        rows.append(f"<tr><td class='lbl'>{E(_(label))}</td><td class='v'>{_input(key, rec.get(key), '', 420)}</td><td>{inh(key)}</td></tr>")
    if kind != "group":
        rows.append(f"<tr><td class='lbl'>{E(_('stock code'))}</td><td class='v'>{_input('stock_code', rec.get('stock_code'))}</td><td class='inh'>{E(_('your warehouse code, unique'))}</td></tr>")
    sup_opts = [(s["code"], f"{s['code']} — {s.get('name', '')}") for s in cat.suppliers()]
    for key, label in PRICE_FIELDS:
        field = _select(key, rec.get(key), sup_opts, "—") if key == "price_supplier" else _input(key, rec.get(key), "YYYY-MM-DD" if key == "price_date" else ("EUR" if key == "currency" else ""))
        rows.append(f"<tr><td class='lbl'>{E(_(label))}</td><td class='v'>{field}</td><td>{inh(key)}</td></tr>")
    out.append(f"<h2>{E(_('General'))}</h2><table class='pform' data-nofilter='1'>{''.join(rows)}</table>")
    if res.get("price") not in (None, "") and pt.price_is_old(res.get("price_date", ""), pt.project_settings(_cfg(db))["price_max_age_months"]):
        out.append("<p><span class='old'>" + E(_("The price is old (or has no date): ask again before quoting.")) + "</span></p>")
    out.append(corporate_box("prices", pt.part_ref(cat.code, rec["id"]) if not new and kind != "group" else ""))
    cls = above or str(rec.get("class") or "").upper()
    if cls and kind != "spare":
        specs = pt.part_specs(cls)
        arows = []
        own = rec.get("attrs") or {}
        for s in specs:
            k = s["key"]
            v = own.get(k)
            if s.get("options"):
                field = _select(f"attr.{k}.v", pt.attr_value(v), [(o, o) for o in s["options"]], "")
            else:
                field = _input(f"attr.{k}.v", pt.attr_value(v), "", 200)
            field += " " + f"<input class='u' type='text' name='attr.{E(k)}.u' value='{E(str(pt.attr_uom(v) or ''))}' placeholder='{E(s.get('uom') or '')}' style='max-width:70px'>"
            arows.append(f"<tr><td class='lbl'>{E(k)}</td><td class='k'>{E(s.get('group', ''))}</td><td class='v'>{field}</td><td>{inh('attrs', k)}</td></tr>")
        out.append(f"<h2>{E(_('Attributes'))} <span class='k'>{E(cls)}</span></h2><p class='help'>{E(_('Empty: the value of the group above. The fluid and the operating point belong to the object in the plant, not to the part.'))}</p>"
                   f"<table class='pform'><tr><th>{_('key')}</th><th>{_('group')}</th><th>{_('written here')}</th><th>{_('inherited')}</th></tr>{''.join(arows)}</table>")
    flds = cat.fields()
    if flds:
        frows = []
        for f in flds:
            if f.get("level") == "part" and kind == "group":
                continue
            v = (rec.get("fields") or {}).get(f["key"])
            if f.get("type") == "choice":
                field = _select(f"field.{f['key']}", v, [(o, o) for o in f.get("options", [])], "")
            elif f.get("type") == "bool":
                field = _select(f"field.{f['key']}", "" if v is None else ("true" if v in (True, "true", "yes", "1") else "false"), [("true", _("yes")), ("false", _("no"))], "")
            else:
                field = _input(f"field.{f['key']}", v, "YYYY-MM-DD" if f.get("type") == "date" else "")
            frows.append(f"<tr><td class='lbl'>{E(f.get('label') or f['key'])}</td><td class='k'>{E(f.get('group', ''))}</td><td class='v'>{field}</td><td>{inh('fields.' + f['key'])}</td></tr>")
        out.append(f"<h2>{E(_('Fields of the catalog'))}</h2><table class='pform'>{''.join(frows)}</table>")
    # suppliers: the rows written here (editable) and those inherited (read only)
    own_rows = list(rec.get("suppliers") or [])
    srows = []
    for r in res.get("suppliers") or []:
        src = origin.get(f"suppliers.{r.get('supplier')}")
        if src == probe:
            continue
        srows.append(f"<tr><td>{E(r.get('supplier', ''))}</td><td>{E(str(r.get('supplier_code', '')))}</td><td>{E(str(r.get('moq', '')))}</td>"
                     f"<td>{E(str(r.get('lead_time_weeks', '')))}</td><td>{'✓' if r.get('preferred') else ''}</td><td class='inh'>{E(_origin_text(cat, nodes, src, probe))}</td></tr>")
    for i, r in enumerate(own_rows + [{}]):
        srows.append(f"<tr><td>{_select(f'sup.{i}.supplier', r.get('supplier'), sup_opts, '—')}</td><td>{_input(f'sup.{i}.supplier_code', r.get('supplier_code'), '', 140)}</td>"
                     f"<td>{_input(f'sup.{i}.moq', r.get('moq'), '', 70)}</td><td>{_input(f'sup.{i}.lead_time_weeks', r.get('lead_time_weeks'), '', 70)}</td>"
                     f"<td><input type='radio' name='sup.preferred' value='{i}'{' checked' if r.get('preferred') else ''}></td><td class='inh'>{E(_('written here') if r else _('add a supplier'))}</td></tr>")
    out.append(f"<h2>{E(_('Suppliers'))}</h2><p class='help'>{E(_('A row written on a group is for every part under it. Empty the supplier to take a row away.'))} "
               f"<a href='/parts/suppliers?{_q(cat=cat.code)}'>{E(_('the register'))}</a></p>"
               f"<table class='pform' data-nofilter='1'><tr><th>{_('supplier')}</th><th>{_('supplier code')}</th><th>{_('min. order qty')}</th><th>{_('lead time (weeks)')}</th>"
               f"<th>{_('preferred')}</th><th></th></tr>{''.join(srows)}</table>")
    if kind != "spare":
        spares = [(n["id"], f"{n['id']} — {n.get('name', '')}") for n in nodes.values() if n.get("kind") == "spare"]
        prows = []
        for r in res.get("spares") or []:
            src = origin.get(f"spares.{r.get('spare')}")
            if src == probe:
                continue
            prows.append(f"<tr><td>{E(r.get('spare', ''))}</td><td>{E(str(r.get('qty', '')))}</td><td>{E(r.get('kind', ''))}</td><td>{'✓' if r.get('recommended') else ''}</td>"
                         f"<td class='inh'>{E(_origin_text(cat, nodes, src, probe))}</td></tr>")
        for i, r in enumerate(list(rec.get("spares") or []) + [{}]):
            prows.append(f"<tr><td>{_select(f'spa.{i}.spare', r.get('spare'), spares, '—')}</td><td>{_input(f'spa.{i}.qty', r.get('qty'), '1', 70)}</td>"
                         f"<td>{_select(f'spa.{i}.kind', r.get('kind'), [(k, k) for k in pt.SPARE_KINDS], '')}</td>"
                         f"<td><input type='checkbox' name='spa.{i}.recommended'{' checked' if r.get('recommended') else ''}></td><td class='inh'>{E(_('written here') if r else _('add a spare'))}</td></tr>")
        out.append(f"<h2>{E(_('Spares'))}</h2><p class='help'>{E(_('Quantity per installed piece. A spare is an entry of kind spare (New spare).'))}</p>"
                   f"<table class='pform' data-nofilter='1'><tr><th>{_('spare')}</th><th>{_('qty')}</th><th>{_('kind')}</th><th>{_('recommended')}</th><th></th></tr>{''.join(prows)}</table>")
    if res.get("components"):
        out.append(f"<h2>{E(_('Components'))}</h2><p class='k'>{E(', '.join(str(c.get('name', '')) + ' ' + str(c.get('role', '')) for c in res['components']))}</p>")
    out.append(f"<p><button class='btn'>{E(_('Save'))}</button> <a class='btn sec' href='/parts?{_q(cat=cat.code, node=rec.get('parent') or '')}'>{E(_('Cancel'))}</a></p></form>")
    if not new:
        ident = rec["id"]
        acts = [f"<form class='inline' method='post' action='/parts/duplicate'><input type='hidden' name='cat' value='{E(cat.code)}'><input type='hidden' name='id' value='{E(ident)}'>"
                f"<input type='text' name='name' placeholder='{E(_('name of the copy'))}' style='max-width:240px'> <button class='btn sec'>{E(_('Duplicate as…'))}</button></form>"]
        st = "active" if status == "obsolete" else "obsolete"
        acts.append(f"<form class='inline' method='post' action='/parts/status'><input type='hidden' name='cat' value='{E(cat.code)}'><input type='hidden' name='id' value='{E(ident)}'>"
                    f"<input type='hidden' name='status' value='{st}'><button class='btn sec'>{E(_('Make active') if st == 'active' else _('Obsolete'))}</button></form>")
        acts.append(f"<form class='inline' method='post' action='/parts/delete' onsubmit=\"return confirm('{E(_('Send this entry to the trash of the catalog?'))}')\">"
                    f"<input type='hidden' name='cat' value='{E(cat.code)}'><input type='hidden' name='id' value='{E(ident)}'><button class='btn sec'>{E(_('Delete'))}</button></form>")
        out.append("<p>" + " ".join(acts) + "</p>")
        if kind == "group":
            kids = cat.children(ident, nodes)
            out.append(f"<h2>{E(_('Under this group'))}</h2>")
            if kids:
                out.append("<ul>" + "".join(f"<li><a class='tag' href='/parts/entry?{_q(cat=cat.code, id=k['id'])}'>{E(k['id'])}</a> {E(k.get('name', ''))} <span class='k'>{E(k.get('kind', ''))}</span></li>" for k in kids) + "</ul>")
            out.append("<p>" + " ".join(f"<a class='btn' href='/parts/new?{_q(cat=cat.code, parent=ident, kind=kd)}'>{E(lbl)}</a>"
                                        for kd, lbl in (("group", _("New group")), ("part", _("New part")), ("spare", _("New spare")))) + "</p>")
    return "".join(out)


def record_from_form(cat: pt.Catalog, form: dict, raw: str) -> dict:
    """What an entry writes itself, from the form of its page (empty = inherited, so not written)."""
    from urllib.parse import parse_qs
    nodes = cat.nodes()
    ident = (form.get("id") or "").strip()
    rec = dict(nodes.get(ident, {})) if ident else {}
    rec.update({"kind": form.get("kind") or rec.get("kind") or "part"})
    if ident:
        rec["id"] = ident
    parent = (form.get("parent") or "").strip()
    if parent:
        rec["parent"] = parent
    else:
        rec.pop("parent", None)
    for key in ("name", "class", "stock_code") + tuple(k for k, _l in SCALAR_FIELDS) + tuple(k for k, _l in PRICE_FIELDS):
        if key not in form:
            continue
        v = (form.get(key) or "").strip()
        if key == "price":
            v = _num_or_text(v)
        if v in ("", None):
            rec.pop(key, None)
        else:
            rec[key] = v
    attrs = {}
    for k, v in form.items():
        if k.startswith("attr.") and k.endswith(".v") and str(v).strip() != "":
            key = k[5:-2]
            u = (form.get(f"attr.{key}.u") or "").strip()
            val = _num_or_text(v)
            attrs[key] = [val, u] if u else val
    if any(k.startswith("attr.") for k in form):
        rec["attrs"] = attrs
    fdefs = {f["key"]: f for f in cat.fields()}
    flds = {}
    for k, v in form.items():
        if k.startswith("field.") and str(v).strip() != "":
            key = k[6:]
            t = (fdefs.get(key) or {}).get("type")
            flds[key] = _num_or_text(v) if t == "number" else (str(v).lower() == "true" if t == "bool" else v.strip())
    if any(k.startswith("field.") for k in form):
        rec["fields"] = flds
    multi = parse_qs(raw or "", keep_blank_values=True)
    pref = (multi.get("sup.preferred") or [""])[0]
    sups = []
    before = {str(r.get("supplier")): r for r in (nodes.get(ident, {}).get("suppliers") or []) if isinstance(r, dict)}
    edited = ("supplier", "supplier_code", "moq", "lead_time_weeks", "preferred")
    i = 0
    while f"sup.{i}.supplier" in form:
        code = (form.get(f"sup.{i}.supplier") or "").strip()
        if code:
            row = {"supplier": code}
            row.update({k: v for k, v in (before.get(code) or {}).items() if k not in edited})   # 0.15.71: what the form does not edit stays
            if (form.get(f"sup.{i}.supplier_code") or "").strip():
                row["supplier_code"] = form[f"sup.{i}.supplier_code"].strip()
            for k in ("moq", "lead_time_weeks"):
                if (form.get(f"sup.{i}.{k}") or "").strip():
                    row[k] = _num_or_text(form[f"sup.{i}.{k}"])
            if pref == str(i):
                row["preferred"] = True
            sups.append(row)
        i += 1
    if "sup.0.supplier" in form:
        rec["suppliers"] = sups
    spares = []
    i = 0
    while f"spa.{i}.spare" in form:
        code = (form.get(f"spa.{i}.spare") or "").strip()
        if code:
            row = {"spare": code, "qty": _num_or_text(form.get(f"spa.{i}.qty") or "1") or 1}
            if form.get(f"spa.{i}.kind"):
                row["kind"] = form[f"spa.{i}.kind"]
            if form.get(f"spa.{i}.recommended"):
                row["recommended"] = True
            spares.append(row)
        i += 1
    if "spa.0.spare" in form:
        rec["spares"] = spares
    return rec


def suppliers_page(db, cat: pt.Catalog, error: str = "", msg: str = "") -> str:
    out = [f"<div class='banner'>{E(error)}</div>" if error else "", f"<div class='banner' style='background:#eaf6e6;border-color:#18a303'>{E(msg)}</div>" if msg else "",
           head(db, cat, "/parts/suppliers")]
    count = {}
    for r in cat.parts():
        for s in r.get("suppliers") or []:
            count[s.get("supplier")] = count.get(s.get("supplier"), 0) + 1
    rows = "".join(f"<tr><td><a class='tag' href='/parts/supplier?{_q(cat=cat.code, code=s['code'])}'>{E(s['code'])}</a></td><td>{E(s.get('name', ''))}</td>"
                   f"<td>{E(s.get('contact', ''))}</td><td>{E(s.get('email', ''))}</td><td>{E(s.get('phone', ''))}</td><td>{E(s.get('currency', ''))}</td>"
                   f"<td>{count.get(s['code'], 0)}</td></tr>" for s in cat.suppliers())
    out.append(f"<table><tr><th>{_('code')}</th><th>{_('name')}</th><th>{_('contact')}</th><th>{_('e-mail')}</th><th>{_('phone')}</th><th>{_('currency')}</th><th>{_('parts')}</th></tr>{rows}</table>")
    out.append(supplier_form(cat, {}))
    out.append(corporate_box("offers", cat.code))
    return "".join(out)


def supplier_form(cat: pt.Catalog, s: dict) -> str:
    fields = "".join(f"<span class='lbl'>{E(_(lbl))}</span>{_input(k, s.get(k), '', 360)}" for k, lbl in
                     (("code", "code"), ("name", "name"), ("contact", "contact"), ("email", "e-mail"), ("phone", "phone"), ("website", "website"),
                      ("currency", "currency"), ("notes", "notes")))
    title = _("Change the supplier") if s else _("New supplier")
    return (f"<h2>{E(title)}</h2><form method='post' action='/parts/supplier-save' class='grid' style='grid-template-columns:160px 1fr'>"
            f"<input type='hidden' name='cat' value='{E(cat.code)}'>{fields}<span></span><span><button class='btn'>{E(_('Save'))}</button></span></form>")


def supplier_page(db, cat: pt.Catalog, code: str) -> str:
    s = cat.supplier(code)
    if s is None:
        return f"<div class='banner'>{E(_('{catalog} has no supplier {code}').format(catalog=cat.code, code=code))}</div>"
    months = pt.project_settings(_cfg(db))["price_max_age_months"]
    rows = "".join(f"<tr><td><a class='tag' href='/parts/entry?{_q(cat=cat.code, id=x['part']['id'])}'>{E(x['part']['id'])}</a></td><td>{E(x['part'].get('name', ''))}</td>"
                   f"<td>{E(str(x['row'].get('supplier_code', '')))}</td><td>{E(str(x['row'].get('moq', '')))}</td><td>{E(str(x['row'].get('lead_time_weeks', '')))}</td>"
                   f"<td>{'✓' if x['row'].get('preferred') else ''}</td><td>{_price_cell(x['part'], months)}</td></tr>" for x in cat.supplier_parts(code))
    return (head(db, cat, "/parts/suppliers") + f"<h2>{E(s['code'])} — {E(s.get('name', ''))}</h2>"
            f"<table><tr><th>{_('code')}</th><th>{_('name')}</th><th>{_('supplier code')}</th><th>{_('min. order qty')}</th><th>{_('lead time (weeks)')}</th>"
            f"<th>{_('preferred')}</th><th>{_('price')}</th></tr>{rows}</table>" + supplier_form(cat, s))


def fields_page(db, cat: pt.Catalog, error: str = "", msg: str = "") -> str:
    out = [f"<div class='banner'>{E(error)}</div>" if error else "", f"<div class='banner' style='background:#eaf6e6;border-color:#18a303'>{E(msg)}</div>" if msg else "",
           head(db, cat, "/parts/fields")]
    rows = "".join(f"<tr><td class='k'>{E(f['key'])}</td><td>{E(f.get('label', ''))}</td><td>{E(f.get('type', ''))}</td><td>{E(f.get('level', ''))}</td>"
                   f"<td>{E(f.get('group', ''))}</td><td>{E(' | '.join(f.get('options', [])))}</td></tr>" for f in cat.fields())
    out.append(f"<h2>{E(_('Fields of the user'))}</h2><table><tr><th>{_('key')}</th><th>{_('label')}</th><th>{_('type')}</th><th>{_('level')}</th><th>{_('group')}</th>"
               f"<th>{_('options')}</th></tr>{rows}</table>")
    out.append(f"<form method='post' action='/parts/field-save' class='grid' style='grid-template-columns:160px 1fr'><input type='hidden' name='cat' value='{E(cat.code)}'>"
               f"<span class='lbl'>{E(_('key'))}</span><input type='text' name='key' placeholder='warranty_years' required>"
               f"<span class='lbl'>{E(_('label'))}</span><input type='text' name='label'>"
               f"<span class='lbl'>{E(_('type'))}</span>{_select('type', 'text', [(t, t) for t in pt.FIELD_TYPES])}"
               f"<span class='lbl'>{E(_('level'))}</span>{_select('level', 'any', [('any', _('any level')), ('part', _('parts only'))])}"
               f"<span class='lbl'>{E(_('group'))}</span>{_select('group', 'commercial', [('commercial', _('commercial')), ('technical', _('technical (datasheet)'))])}"
               f"<span class='lbl'>{E(_('options'))}</span><input type='text' name='options' placeholder='a | b | c'>"
               f"<span></span><span><button class='btn'>{E(_('Add the field'))}</button></span></form>")
    mk = cat.meta.get("match_keys") or {}
    rows = "".join(f"<tr><td class='k'>{E(c)}</td><td>{E(', '.join(k))}</td></tr>" for c, k in sorted(mk.items()))
    copts = "".join(f"<option value='{c}'>{c} — {E(pt.class_title(c))}</option>" for c in sorted(pt.class_codes()))
    out.append(f"<h2>{E(_('Matching keys'))}</h2><p class='help'>{E(_('The attributes that say an object of a project is the same thing to buy as a part. Without a row the program uses its own (valves: valve type, size, rating, body material, actuator, fail position, connection).'))}</p>"
               f"<table><tr><th>{_('class')}</th><th>{_('keys')}</th></tr>{rows}</table>"
               f"<form method='post' action='/parts/match-keys'><input type='hidden' name='cat' value='{E(cat.code)}'><select name='class' style='max-width:300px'>{copts}</select> "
               f"<input type='text' name='keys' placeholder='valve_type, size, rating' style='max-width:360px'> <button class='btn sec'>{E(_('Save'))}</button></form>")
    return "".join(out)


def trash_page(db, cat: pt.Catalog) -> str:
    rows = "".join(f"<tr><td class='k'>{E(t['id'])}</td><td>{E(t.get('name', ''))}</td><td>{E(t.get('kind', ''))}</td><td>{E(t.get('deleted', ''))}</td>"
                   f"<td><form class='inline' method='post' action='/parts/restore'><input type='hidden' name='cat' value='{E(cat.code)}'><input type='hidden' name='id' value='{E(t['id'])}'>"
                   f"<button class='btn sec'>{E(_('Restore'))}</button></form></td></tr>" for t in sorted(cat.trashed().values(), key=lambda x: x.get("deleted", ""), reverse=True))
    return head(db, cat, "/parts/trash") + (f"<table><tr><th>{_('code')}</th><th>{_('name')}</th><th>{_('kind')}</th><th>{_('deleted')}</th><th></th></tr>{rows}</table>"
                                            if rows else "<p class='help'>" + E(_("The trash is empty.")) + "</p>")


# ------------------------------------------------------------------------------------------------------------ routes
def get(db, path: str, q: dict, user: str = "") -> tuple[str, str] | None:
    """(title, body) of a page of the tab, None when the path is not one of ours."""
    if path in ("/parts/from-item", "/parts/from-project", "/parts/choose", "/parts/link", "/parts/new-item", "/parts/match"):   # 0.15.67–68: project ↔ catalog
        from . import parts_project as ppj
        if path == "/parts/match":
            return _("Match to catalog"), ppj.match_page(db, user, q, q.get("msg", ""), q.get("error", ""))
        if path == "/parts/choose":
            return _("From catalog"), ppj.choose_page(db, user, q)
        if path == "/parts/link":
            return _("Take the part"), ppj.link_page(db, user, q.get("item", ""), q.get("part", ""))
        if path == "/parts/new-item":
            return _("New from the catalog"), ppj.new_item_page(db, q.get("equipment", ""), q.get("part", ""))
        if path == "/parts/from-item":
            return _("Add to catalog"), ppj.from_item_page(db, user, q.get("item", ""), q.get("error", ""))
        return _("From the project to the catalog"), ppj.from_project_page(db, user, q.get("msg", ""), q.get("error", ""))
    if path == "/parts":
        return _("Parts"), main_page(db, q, q.get("msg", ""), q.get("error", ""))
    cat = _cat_of(db, q.get("cat"))
    if cat is None:
        return _("Parts"), main_page(db, {}, "", _("no such catalog"))
    if path == "/parts/entry":
        try:
            rec = dict(cat.node(q.get("id", "")))
        except pt.PartsError as e:
            return _("Parts"), main_page(db, {"cat": cat.code}, "", e.message)
        return f"{rec['id']} {rec.get('name', '')}", entry_page(db, cat, rec, q.get("error", ""), q.get("msg", ""))
    if path == "/parts/new":
        kind = q.get("kind") if q.get("kind") in pt.KINDS else "part"
        rec = {"kind": kind, **({"parent": q["parent"]} if q.get("parent") else {})}
        return _("New {kind}").format(kind=kind), entry_page(db, cat, rec)
    if path == "/parts/suppliers":
        return _("Suppliers"), suppliers_page(db, cat, q.get("error", ""), q.get("msg", ""))
    if path == "/parts/supplier":
        return _("Supplier"), supplier_page(db, cat, q.get("code", ""))
    if path == "/parts/fields":
        return _("Fields"), fields_page(db, cat, q.get("error", ""), q.get("msg", ""))
    if path == "/parts/trash":
        return _("Trash"), trash_page(db, cat)
    return None


def post(db, path: str, form: dict, raw: str, user: str) -> tuple[str, str] | tuple[str, str, str]:
    """('redirect', url) or ('page', title, body) — a refused Save shows the page again with what was typed."""
    cfg = _cfg(db)
    if path in ("/parts/from-item", "/parts/from-project", "/parts/link", "/parts/unlink", "/parts/new-item", "/parts/match-accept", "/parts/match-reject"):     # 0.15.67–68
        from . import parts_project as ppj
        return ppj.post(db, path, form, user)
    if path == "/parts/catalog-new":
        from pathlib import Path
        code = (form.get("code") or "").strip()
        try:
            if any(c.code == code for c in pt.catalogs(cfg)):
                raise pt.PartsError("exists", _("there is a parts catalog {code} already").format(code=code))
            folder = Path(form["folder"].strip()).expanduser() if (form.get("folder") or "").strip() else pt.catalog_roots(cfg)[0] / code
            c = pt.create_catalog(folder, code, (form.get("name") or "").strip(), (form.get("currency") or "EUR").strip(), user)
        except (pt.PartsError, OSError) as e:
            return "redirect", "/parts?" + _q(error=getattr(e, "message", str(e)))
        found = [x.code for x in pt.catalogs(cfg)]
        if c.code not in found:
            return "redirect", "/parts?" + _q(error=_("the catalog was made in {folder}, but that folder is not one where OpenPnID looks: add its parent in Settings › Program › parts catalogs").format(folder=c.folder.as_posix()))
        return "redirect", "/parts?" + _q(cat=c.code, msg=_("catalog {code} made").format(code=c.code))
    if path == "/parts/use":
        import json as _json
        pj = db.root / "project.json"
        data = _json.loads(pj.read_text(encoding="utf-8"))
        chosen = [c.code for c in pt.catalogs(cfg) if form.get(f"use.{c.code}")]
        p = data.setdefault("parts", {})
        p["catalogs"] = chosen
        if form.get("write_to"):
            p["write_to"] = form["write_to"]
        else:
            p.pop("write_to", None)
        pj.write_text(_json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        db.config.update({"parts": p})
        return "redirect", "/parts?" + _q(msg=_("saved"))
    cat = _cat_of(db, form.get("cat"))
    if cat is None:
        return "redirect", "/parts?" + _q(error=_("no such catalog"))
    back = "/parts?" + _q(cat=cat.code)
    try:
        if path == "/parts/save":
            rec = record_from_form(cat, form, raw)
            try:
                out = cat.write(rec)
            except pt.PartsError as e:
                return "page", _("Not saved"), entry_page(db, cat, rec, e.message)
            return "redirect", "/parts/entry?" + _q(cat=cat.code, id=out["id"], msg=_("saved"))
        if path == "/parts/duplicate":
            changes = {"name": form["name"].strip()} if (form.get("name") or "").strip() else {}
            out = cat.duplicate(form.get("id", ""), changes)
            return "redirect", "/parts/entry?" + _q(cat=cat.code, id=out["id"], msg=_("{new}: copy of {code}").format(new=out["id"], code=form.get("id", "")))
        if path == "/parts/status":
            out = cat.set_status(form.get("id", ""), "obsolete" if form.get("status") == "obsolete" else "active")
            return "redirect", "/parts/entry?" + _q(cat=cat.code, id=out["id"], msg=out.get("status", ""))
        if path == "/parts/delete":
            n = cat.node(form.get("id", ""))
            cat.delete(n["id"])
            return "redirect", "/parts?" + _q(cat=cat.code, node=n.get("parent") or "", msg=_("{code} sent to the trash of the catalog").format(code=n["id"]))
        if path == "/parts/restore":
            out = cat.restore(form.get("id", ""))
            return "redirect", "/parts/entry?" + _q(cat=cat.code, id=out["id"], msg=_("restored"))
        if path == "/parts/supplier-save":
            s = cat.supplier_save(form)
            return "redirect", "/parts/supplier?" + _q(cat=cat.code, code=s["code"])
        if path == "/parts/field-save":
            f = cat.field_save(form)
            return "redirect", "/parts/fields?" + _q(cat=cat.code, msg=_("field {key} saved").format(key=f["key"]))
        if path == "/parts/match-keys":
            keys = [k.strip() for k in (form.get("keys") or "").replace(";", ",").split(",") if k.strip()]
            cat.match_keys_save(form.get("class", ""), keys)
            return "redirect", "/parts/fields?" + _q(cat=cat.code, msg=_("saved"))
        if path == "/parts/export":                                  # 0.15.69
            from .. import ops
            res = ops.run(db.root, "parts_export", {"catalog": cat.code}, actor=user or "user")
            if not res.get("ok"):
                return "redirect", back + "&" + _q(error=res["error"]["message"])
            return "redirect", back + "&" + _q(msg=_("written: {file}").format(file=res["data"]["file"]))
        if path in ("/parts/import", "/parts/import-apply"):
            from .. import ops
            res = ops.run(db.root, "parts_import", {"catalog": cat.code, "file": form.get("file", "")}, actor=user or "user", preview=(path == "/parts/import"))
            if not res.get("ok"):
                err = res["error"]
                more = "".join(f"<li>{E(c)}</li>" for c in (err.get("data") or {}).get("changes", []))
                return "page", _("Import ODS"), (head(db, cat, "/parts") + f"<div class='banner'>{E(err['message'])}</div>" + (f"<ul>{more}</ul>" if more else ""))
            if path == "/parts/import-apply":
                if res.get("data", {}).get("needs_approval"):
                    return "redirect", "/requests"
                return "redirect", back + "&" + _q(msg=_("{n} change(s) imported").format(n=len(res.get("changes", []))))
            rows = "".join(f"<li>{E(c)}</li>" for c in res.get("changes", []))
            warn = "".join(f"<p class='help'>{E(w)}</p>" for w in res.get("warnings", []))
            apply_ = (f"<form method='post' action='/parts/import-apply'><input type='hidden' name='cat' value='{E(cat.code)}'><input type='hidden' name='file' value='{E(form.get('file', ''))}'>"
                      f"<button class='btn'>{E(_('Import these changes'))}</button> <a class='btn sec' href='{E(back)}'>{E(_('Cancel'))}</a></form>") if rows else ""
            return "page", _("Import ODS"), head(db, cat, "/parts") + f"<h2>{E(_('What the file changes'))}</h2>{warn}<ul>{rows}</ul>{apply_}", 200
        if path == "/parts/start-class":
            g = cat.start_from_class(form.get("class", ""))
            return "redirect", "/parts?" + _q(cat=cat.code, node=g["id"])
    except pt.PartsError as e:
        target = {"/parts/supplier-save": "/parts/suppliers", "/parts/field-save": "/parts/fields", "/parts/match-keys": "/parts/fields"}.get(path, "/parts")
        return "redirect", target + "?" + _q(cat=cat.code, error=e.message)
    return "redirect", back
