"""0.15.67 (point 60) — the parts catalog seen from a project, in the dashboard: the box Part in the form of an object, *Add to catalog*
for one object and the proposal for the whole project (/parts/from-project). The work is done by the operations of
ops/parts_project.py, run as the person who clicks (an AI calls the same operations and asks)."""

from __future__ import annotations

import html

from .. import parts as pt
from ..i18n import _
from .parts_page import _q, _cat_of, head

E = html.escape


def _run(db, name: str, params: dict, user: str, preview: bool = False) -> dict:
    from .. import ops
    return ops.run(db.root, name, params, actor=user or "user", preview=preview)


def item_box(db, sec: str, rec: dict, action: str) -> str:
    """The box Part in the form of an object (an object of a plain equipment or of a typical, once saved)."""
    if not action.endswith("/edit") or sec not in ("sub", "tsub"):
        return ""
    ref = action[len("/model/pfd/"):-len("/edit")] if action.startswith("/model/pfd/") else ""
    if rec.get("part"):
        return linked_box(db, rec, ref)
    if not pt.catalogs(db.config) or rec.get("same_as"):
        return ""
    return (f"<p class='k'>{E(_('Part'))}: <i>{E(_('not from the catalog'))}</i> "
            f"<a class='btn sec' href='/parts/choose?{_q(item=ref)}'>{E(_('From catalog…'))}</a> "
            f"<a class='btn sec' href='/parts/from-item?{_q(item=ref)}'>{E(_('Add to catalog'))}</a></p>")


def linked_box(db, rec: dict, ref: str) -> str:
    """An object from the catalog: its part, where it is, and the way out (Unlink, with or without the values it had)."""
    cat_code, code = pt.split_ref(rec["part"])
    from .. import parts_costing  # noqa: F401 — the corporate box, later
    pfd_copy = None
    try:
        from .models import Models
        pfd_copy = next((x for x in Models(db).files["pfd"].data.get("parts", []) or [] if x.get("catalog") == cat_code and x.get("code") == code), None)
    except Exception:          # noqa: BLE001
        pfd_copy = None
    name = (pfd_copy or {}).get("name", "")
    reach = any(c.code == cat_code for c in pt.catalogs(db.config))
    link = (f"<a class='tag' href='/parts/entry?{_q(cat=cat_code, id=code)}'>{E(rec['part'])}</a>" if reach else f"<span class='tag'>{E(rec['part'])}</span>")
    out = [f"<div class='card'><b>{E(_('Part'))}</b>: {link} {E(name)}"]
    if pfd_copy:
        bits = [x for x in (pfd_copy.get("maker"), pfd_copy.get("model"), pfd_copy.get("stock_code") and _("stock code {code}").format(code=pfd_copy["stock_code"])) if x]
        if bits:
            out.append(f" <span class='k'>{E(' · '.join(str(b) for b in bits))}</span>")
        sups = ", ".join(f"{s.get('supplier')}{(' ' + str(s['supplier_code'])) if s.get('supplier_code') else ''}" for s in pfd_copy.get("suppliers") or [])
        if sups:
            out.append(f"<br><span class='help'>{E(_('suppliers'))}: {E(sups)}</span>")
    if not reach:
        out.append(f"<br><span class='help'>{E(_('the catalog {code} is not reachable from this computer: the project keeps its copy of the part').format(code=cat_code))}</span>")
    was = rec.get("part_was") or {}
    if was:
        out.append(f"<br><span class='help'>{E(_('values before the part'))}: {E(', '.join(f'{k} {pt.attr_text(v)}' for k, v in was.items()))}</span>")
    out.append(f"<form method='post' action='/parts/unlink' style='margin-top:6px'><input type='hidden' name='item' value='{E(ref)}'>"
               f"<label class='inline' style='display:inline;font-weight:normal'><input type='checkbox' name='restore' value='1'> {E(_('put back the values it had'))}</label> "
               f"<button class='btn sec'>{E(_('Unlink'))}</button></form></div>")
    return "".join(out)


def new_from_catalog_link(db, parent_sec: str, parent_index: int) -> str:
    """In the list of the items of a plain equipment: a new item from a part of the catalog."""
    if parent_sec != "equipment" or not pt.catalogs(db.config):
        return ""
    return f"<p><a class='btn sec' href='/parts/choose?{_q(equipment=parent_index)}'>{E(_('+ New from the catalog…'))}</a></p>"


def choose_page(db, user: str, q: dict) -> str:
    """The parts of the catalogs this project uses: for an object, ordered by how well they answer it (sure, probable…); for a new
    object, by class and words."""
    from ..ops import parts_project as pp
    from ..ops.core import Actor, OpError, Workspace
    cats = pt.active_catalogs(db.config)
    if not cats:
        return "<p>" + E(_("No parts catalog yet.")) + " <a href='/parts'>" + E(_("Parts")) + "</a></p>"
    item, eqi = q.get("item", ""), q.get("equipment", "")
    out, data, title = [], None, ""
    if item:
        ws = Workspace(db.root, Actor(user or "user"))
        try:
            try:
                ref, rec, parent, typ = pp.find_item(ws, item)
            except OpError as e:
                return f"<div class='banner'>{E(e.message)}</div>"
            data = pp.with_line_data(ws, rec, pt.item_part_data(rec, ws.data("pfd")))
            title = pp.label_of(rec, parent, typ)
        finally:
            ws.close()
        out.append(f"<p><a href='/model/pfd/{E(ref)}/edit'>&larr; {E(title)}</a></p>")
        out.append("<p class='help'>" + E(_("The parts of class {cls}, best first. sure: every matching key equal (or maker and model); probable: the main "
                                             "ones equal; conflict: the part is less than the object asks (another size, a lower rating, another material…) — "
                                             "possible, but read why.").format(cls=data["class"])) + "</p>")
    words, cls = q.get("q", ""), (q.get("cls") or "").upper()
    out.append(f"<form method='get' action='/parts/choose' class='dtbar'>" + (f"<input type='hidden' name='item' value='{E(item)}'>" if item else "")
               + (f"<input type='hidden' name='equipment' value='{E(eqi)}'>" if eqi else "")
               + f"<input type='text' class='filter' name='q' value='{E(words)}' placeholder='{E(_('words'))}'>"
               + ("" if item else f"<input type='text' name='cls' value='{E(cls)}' placeholder='{E(_('class'))}' style='max-width:80px'>")
               + f"<button class='btn sec'>{E(_('Search'))}</button></form>")
    rows = []
    if data is not None:
        found = pt.candidates(cats, data, 0)
        if words:
            hits = {(c.code, r["id"]) for c in cats for r in c.search(words, data["class"])}
            found = [x for x in found if (x["catalog"], x["part"]["id"]) in hits]
    else:
        found = [{"catalog": c.code, "part": r, "match": None} for c in cats for r in c.search(words, cls, "", "active", "", "", ("part",))]
    for x in found[:200]:
        r, m = x["part"], x["match"]
        refp = pt.part_ref(x["catalog"], r["id"])
        if m:
            why = []
            if m["conflicts"]:
                why.append(_("conflict: {keys}").format(keys=", ".join(m["conflicts"])))
            if m["differ"]:
                why.append(_("different: {keys}").format(keys=", ".join(m["differ"])))
            if m["missing"]:
                why.append(_("not said: {keys}").format(keys=", ".join(m["missing"])))
            go = f"/parts/link?{_q(item=item, part=refp)}"
            res = f"<td><b class='{'err' if m['outcome'] == 'conflict' else ('ok' if m['outcome'] == 'sure' else '')}'>{E(m['outcome'])}</b></td><td class='help'>{E('; '.join(why))}</td>"
        else:
            go = f"/parts/new-item?{_q(equipment=eqi, part=refp)}"
            res = ""
        attrs = ", ".join(f"{k} {pt.attr_text(v)}" for k, v in list((r.get("attrs") or {}).items())[:5])
        rows.append(f"<tr><td><a class='tag' href='{E(go)}'>{E(refp)}</a></td><td>{E(r.get('name', ''))}</td><td>{E(r.get('class', ''))}</td>"
                    f"<td>{E(' '.join(str(v) for v in (r.get('maker', ''), r.get('model', '')) if v))}</td><td class='help'>{E(attrs)}</td>{res}"
                    f"<td><a class='btn' href='{E(go)}'>{E(_('Choose'))}</a></td></tr>")
    heads = f"<th>{_('part')}</th><th>{_('name')}</th><th>{_('class')}</th><th>{_('maker / model')}</th><th>{_('data')}</th>" + (f"<th>{_('match')}</th><th>{_('why')}</th>" if data is not None else "") + "<th></th>"
    out.append(f"<table><tr>{heads}</tr>{''.join(rows)}</table>" if rows else "<p class='help'>" + E(_("No part found.")) + "</p>")
    return "".join(out)


def link_page(db, user: str, item: str, part: str, error: str = "") -> str:
    """What linking an object to a part changes, before it is done."""
    res = _run(db, "item_link_part", {"item": item, "part": part}, user, preview=True)
    out = [f"<div class='banner'>{E(error)}</div>" if error else "", f"<p><a href='/model/pfd/{E(item)}/edit'>&larr; {E(_('back'))}</a> · "
           f"<a href='/parts/choose?{_q(item=item)}'>{E(_('another part'))}</a></p>"]
    if not res.get("ok"):
        return "".join(out) + f"<div class='banner'>{E(res['error']['message'])}</div>"
    out.append("<ul>" + "".join(f"<li>{E(c)}</li>" for c in res.get("changes", [])) + "</ul>")
    out += [f"<div class='banner'>{E(w)}</div>" for w in res.get("warnings") or []]
    out.append(f"<form method='post' action='/parts/link'><input type='hidden' name='item' value='{E(item)}'><input type='hidden' name='part' value='{E(part)}'>"
               f"<button class='btn'>{E(_('Take the part'))}</button></form>")
    return "".join(out)


def new_item_page(db, eqi: str, part: str, error: str = "") -> str:
    from .models import Models
    pfd = Models(db).files["pfd"].data
    try:
        eq = (pfd.get("equipment") or [])[int(eqi)]
    except (ValueError, IndexError, TypeError):
        return f"<div class='banner'>{E(_('no such equipment'))}</div>"
    cat_code, code = pt.split_ref(part)
    cat = next((c for c in pt.catalogs(db.config) if c.code == cat_code), None)
    r = cat.resolve(code) if cat and cat.has(code) else {}
    intro = _("A new object of {equipment} from the part {ref} {name}: it is born with the class, attributes, components and behaviour of the part; "
              "the database gives it its tag.").format(equipment=eq.get("name", ""), ref=part, name=r.get("name", ""))
    return (f"<div class='banner'>{E(error)}</div>" * bool(error) + f"<p><a href='/model/pfd/equipment/{E(eqi)}/sub'>&larr; {E(eq.get('name', ''))}</a></p>"
            f"<p>{E(intro)}</p>"
            f"<form method='post' action='/parts/new-item'><input type='hidden' name='equipment' value='{E(eqi)}'><input type='hidden' name='part' value='{E(part)}'>"
            f"<label>{E(_('name'))}</label><input type='text' name='name' required style='max-width:420px'>"
            f"<label>{E(_('service'))}</label><input type='text' name='service' style='max-width:420px'>"
            f"<p><button class='btn'>{E(_('Create'))}</button></p></form>")


def from_item_page(db, user: str, item: str, error: str = "") -> str:
    from ..ops import parts_project as pp
    from ..ops.core import Actor, OpError, Workspace
    cat = _cat_of(db, None)
    if cat is None:
        return "<p>" + E(_("No parts catalog yet.")) + " <a href='/parts'>" + E(_("Parts")) + "</a></p>"
    ws = Workspace(db.root, Actor(user or "user"))
    try:
        try:
            ref, rec, parent, typ = pp.find_item(ws, item)
        except OpError as e:
            return f"<div class='banner'>{E(e.message)}</div>"
        data = pt.item_part_data(rec, ws.data("pfd"))
    finally:
        ws.close()
    cands = pt.group_candidates(cat, data["class"], data)
    out = [f"<div class='banner'>{E(error)}</div>" if error else "", head(db, cat, "/parts")]
    out.append(f"<p><a href='/model/pfd/{E(ref)}/edit'>&larr; {E(pp.label_of(rec, parent, typ))}</a></p>")
    out.append("<p class='help'>" + E(_("The object becomes a part of the catalog {catalog}. What its group already says is not written again; tag, name, "
                                         "service and process values stay in the project.").format(catalog=cat.code)) + "</p>")
    arows = "".join(f"<tr><td class='k'>{E(k)}</td><td>{E(pt.attr_text(v))}</td></tr>" for k, v in (data.get("attrs") or {}).items())
    extra = "".join(f"<tr><td class='k'>{E(k)}</td><td>{E(str(data[k]))}</td></tr>" for k in ("maker", "model", "behaviour") if data.get(k))
    comps = ", ".join(f"{c.get('name', '')} {c.get('role', '')}".strip() for c in data.get("components") or [])
    out.append(f"<h2>{E(_('What goes into the part'))} <span class='k'>{E(data['class'])}</span></h2>"
               f"<table data-nofilter='1'>{extra}{arows}<tr><td class='k'>{E(_('components'))}</td><td>{E(comps)}</td></tr></table>")
    opts = []
    for i, c in enumerate(cands):
        note = _("{n} attribute(s) in common").format(n=c["common"])
        if c["differ"]:
            note += " · " + _("{n} different: the part overrides them").format(n=c["differ"])
        if not c["class"]:
            note += " · " + _("no class yet")
        opts.append(f"<label style='font-weight:normal'><input type='radio' name='parent' value='{E(c['id'])}'{' checked' if i == 0 else ''}> "
                    f"<b>{E(c['path'])}</b> <span class='k'>{E(c['id'])}</span> <span class='help'>{E(note)}</span></label>")
    opts.append(f"<label style='font-weight:normal'><input type='radio' name='parent' value=''{'' if cands else ' checked'}> {E(_('at the top of the catalog'))}</label>")
    out.append(f"<form method='post' action='/parts/from-item'><input type='hidden' name='item' value='{E(ref)}'><input type='hidden' name='cat' value='{E(cat.code)}'>"
               f"<h2>{E(_('Under which group'))}</h2>{''.join(opts)}"
               f"<p><label>{E(_('name of the part'))}</label><input type='text' name='name' value='{E(pp.default_name(data))}' style='max-width:420px'></p>"
               f"<p><button class='btn'>{E(_('Add to catalog'))}</button></p></form>")
    return "".join(out)


def from_project_page(db, user: str, msg: str = "", error: str = "") -> str:
    cat = _cat_of(db, None)
    if cat is None:
        return "<p>" + E(_("No parts catalog yet.")) + " <a href='/parts'>" + E(_("Parts")) + "</a></p>"
    res = _run(db, "parts_from_project", {"catalog": cat.code}, user)
    out = [f"<div class='banner'>{E(error)}</div>" if error else "", f"<div class='banner' style='background:#eaf6e6;border-color:#18a303'>{E(msg)}</div>" if msg else "",
           head(db, cat, "/parts")]
    if not res.get("ok"):
        return "".join(out) + f"<div class='banner'>{E(res['error']['message'])}</div>"
    props = res["data"]["proposals"]
    out.append("<p class='help'>" + E(_("The objects of this project that are not from a catalog, grouped when they are the same thing to buy. Tick the ones "
                                         "to put into the catalog {catalog} and choose the group of each. A series (same data, only the size differs) "
                                         "can become one new group with one part per size.").format(catalog=cat.code)) + "</p>")
    if not props:
        return "".join(out) + "<p>" + E(_("Every object of the project is from a catalog already.")) + "</p>"
    rows = []
    series = {}
    for i, g in enumerate(props):
        gopts = "".join(f"<option value='{E(c['id'])}'>{E(c['path'])} ({c['common']}/{c['differ']})</option>" for c in g["groups"]) + f"<option value=''>{E(_('top of the catalog'))}</option>"
        attrs = ", ".join(f"{k} {v}" for k, v in list(g["attrs"].items())[:6])
        objs = ", ".join(g["objects"][:6]) + (" …" if len(g["objects"]) > 6 else "")
        mark = " <span class='k'>" + E(_("series")) + "</span>" if g["series"] else ""
        if g["series"]:
            series.setdefault(g["class"], []).append(i)
        rows.append(f"<tr><td><input type='checkbox' name='pick.{i}' value='1'><input type='hidden' name='key.{i}' value='{E(g['key'])}'></td>"
                    f"<td>{E(g['class'])}{mark}</td><td><input type='text' name='name.{i}' value='{E(g['name'])}' style='max-width:220px'></td><td>{g['count']}</td>"
                    f"<td class='k'>{E(objs)}</td><td class='help'>{E(attrs)}</td><td><select name='parent.{i}' style='max-width:300px'>{gopts}</select></td></tr>")
    out.append(f"<form method='post' action='/parts/from-project'><input type='hidden' name='cat' value='{E(cat.code)}'>"
               f"<table><tr><th></th><th>{_('class')}</th><th>{_('name of the part')}</th><th>{_('objects')}</th><th>{_('tags')}</th><th>{_('data')}</th>"
               f"<th>{_('group (attributes in common / different)')}</th></tr>{''.join(rows)}</table>")
    if series:
        out.append(f"<p><label style='font-weight:normal'><input type='checkbox' name='as_series' value='1'> "
                   f"{E(_('the ticked members of a series: one new group (under the group chosen for the first) with what they share, and one part per size'))}</label></p>")
    out.append(f"<p><button class='btn'>{E(_('Add the ticked ones to the catalog'))}</button></p></form>")
    return "".join(out)


def match_banner(db, user: str = "") -> str:
    """0.15.68: after an import, the objects that could come from the catalog — the way to the page Match."""
    try:
        if not pt.active_catalogs(db.config):
            return ""
        res = _run(db, "parts_match", {}, user)
    except Exception:          # noqa: BLE001 — never in the way of the import itself
        return ""
    c = (res.get("data") or {}).get("counts") or {}
    n = c.get("sure", 0) + c.get("probable", 0)
    if not res.get("ok") or not n:
        return ""
    return (f"<div class='banner' style='background:#eef6fb;border-color:#0369a3'>"
            f"{E(_('{n} object(s) could come from your parts catalog ({sure} sure, {probable} probable).').format(n=n, sure=c.get('sure', 0), probable=c.get('probable', 0)))} "
            f"<a class='btn' href='/parts/match'>{E(_('Match…'))}</a></div>")


def match_page(db, user: str, q: dict, msg: str = "", error: str = "") -> str:
    """Match to catalog: every object not from a catalog with the best part, the outcome and the differences; Accept / Reject / another."""
    cats = pt.active_catalogs(db.config)
    out = [f"<div class='banner'>{E(error)}</div>" if error else "", f"<div class='banner' style='background:#eaf6e6;border-color:#18a303;white-space:pre-line'>{E(msg)}</div>" if msg else ""]
    if not cats:
        return "".join(out) + "<p>" + E(_("No parts catalog yet.")) + " <a href='/parts'>" + E(_("Parts")) + "</a></p>"
    out.append(head(db, cats[0], "/parts"))
    res = _run(db, "parts_match", {"show_rejected": bool(q.get("rej"))}, user)
    if not res.get("ok"):
        return "".join(out) + f"<div class='banner'>{E(res['error']['message'])}</div>"
    counts, rows = res["data"]["counts"], res["data"]["rows"]
    want = q.get("outcome", "")
    names = {"sure": _("sure"), "probable": _("probable"), "conflict": _("conflict"), "none": _("none")}
    out.append("<p class='help'>" + E(_("The objects of this project that are not from a catalog, each with the part that answers it best. sure: every "
                                         "matching key equal (or maker and model); probable: the main keys equal; conflict: the part is less than the object "
                                         "asks — never in Accept all; none: no part of its class fits (Add to catalog makes one).")) + "</p>")
    links = [f"<a class='btn {'sec' if want else ''}' href='/parts/match'>{E(_('all'))} ({sum(counts.values())})</a>"]
    for k in ("sure", "probable", "conflict", "none"):
        links.append(f"<a class='btn {'' if want == k else 'sec'}' href='/parts/match?{_q(outcome=k)}'>{E(names[k])} ({counts.get(k, 0)})</a>")
    links.append(f"<a class='btn sec' href='/parts/match?{_q(outcome=want, rej='' if q.get('rej') else '1')}'>{E(_('hide rejected') if q.get('rej') else _('show rejected'))}</a>")
    out.append("<p>" + " ".join(links) + "</p>")
    if counts.get("sure"):
        n = counts["sure"]
        out.append(f"<form method='post' action='/parts/match-accept' onsubmit=\"return confirm('{E(_('Accept the {n} sure proposals? Each object takes the data of its part.').format(n=n))}')\">"
                   f"<input type='hidden' name='all_sure' value='1'><button class='btn'>{E(_('Accept all sure ({n})').format(n=n))}</button></form>")
    body = []
    for r in rows:
        if want and r["outcome"] != want:
            continue
        m = r["match"] or {}
        det = []
        for key, lbl in (("equal", _("equal")), ("differ", _("different")), ("missing", _("not said")), ("conflicts", _("conflict"))):
            if m.get(key):
                det.append(f"{lbl}: {', '.join(m[key])}")
        if m.get("maker_model"):
            det.insert(0, _("maker and model equal"))
        cls = {"sure": "ok", "conflict": "err"}.get(r["outcome"], "")
        acts = []
        if r["part"]:
            hidden = f"<input type='hidden' name='item' value='{E(r['ref'])}'><input type='hidden' name='part' value='{E(r['part'])}'>"
            if r["outcome"] == "conflict":
                acts.append(f"<form class='inline' method='post' action='/parts/match-accept'>{hidden}<input type='hidden' name='force' value='1'>"
                            f"<input type='text' name='reason' required placeholder='{E(_('why it is right'))}' style='max-width:160px'> <button class='btn sec'>{E(_('Accept'))}</button></form>")
            else:
                acts.append(f"<form class='inline' method='post' action='/parts/match-accept'>{hidden}<button class='btn'>{E(_('Accept'))}</button></form>")
            acts.append(f"<form class='inline' method='post' action='/parts/match-reject'>{hidden}<button class='btn sec'>{E(_('Reject'))}</button></form>")
        acts.append(f"<a class='btn sec' href='/parts/choose?{_q(item=r['ref'])}'>{E(_('another…'))}</a>")
        if r["outcome"] in ("none", "conflict"):
            acts.append(f"<a class='btn sec' href='/parts/from-item?{_q(item=r['ref'])}'>{E(_('Add to catalog'))}</a>")
        part = f"{E(r['part'])} {E(r['part_name'])}" + (f" <span class='k'>{E(_('rejected'))}</span>" if r["rejected"] else "")
        body.append(f"<tr><td><a class='tag' href='/model/pfd/{E(r['ref'])}/edit'>{E(r['label'])}</a></td><td>{E(r['class'])}</td><td>{part}</td>"
                    f"<td><b class='{cls}'>{E(names[r['outcome']])}</b></td><td class='help'>{E('; '.join(det))}{(' · ' + E(_('{n} other candidate(s)').format(n=r['others']))) if r['others'] else ''}</td>"
                    f"<td style='white-space:nowrap'>{' '.join(acts)}</td></tr>")
    out.append(f"<table><tr><th>{_('object')}</th><th>{_('class')}</th><th>{_('part proposed')}</th><th>{_('match')}</th><th>{_('why')}</th><th></th></tr>{''.join(body)}</table>"
               if body else "<p class='help'>" + E(_("Nothing to match.")) + "</p>")
    return "".join(out)


def post(db, path: str, form: dict, user: str):
    """('redirect', url) | ('page', title, body)"""
    if path in ("/parts/match-accept", "/parts/match-reject"):        # 0.15.68
        if path == "/parts/match-reject":
            res = _run(db, "parts_match_reject", {"item": form.get("item", ""), "part": form.get("part", "")}, user)
        elif form.get("all_sure"):
            res = _run(db, "parts_match_accept", {"all_sure": True}, user)
        else:
            params = {"items": [{"item": form.get("item", ""), "part": form.get("part", "")}]}
            if form.get("force"):
                params.update({"force": True, "reason": form.get("reason", "")})
            res = _run(db, "parts_match_accept", params, user)
        if not res.get("ok"):
            return "redirect", "/parts/match?" + _q(error=res["error"]["message"])      # i18n: skip (an address)
        return "redirect", "/parts/match?" + _q(msg="\n".join(res.get("changes", [])[:30]))      # i18n: skip (an address)
    if path == "/parts/link":                                      # 0.15.67
        res = _run(db, "item_link_part", {"item": form.get("item", ""), "part": form.get("part", "")}, user)
        if not res.get("ok"):
            return "page", _("Not saved"), link_page(db, user, form.get("item", ""), form.get("part", ""), res["error"]["message"])
        return "redirect", f"/model/pfd/{form.get('item', '')}/edit"      # i18n: skip (an address)
    if path == "/parts/unlink":
        res = _run(db, "item_unlink_part", {"item": form.get("item", ""), "restore": bool(form.get("restore"))}, user)
        if not res.get("ok"):
            return "page", _("Not saved"), f"<div class='banner'>{E(res['error']['message'])}</div>"
        return "redirect", f"/model/pfd/{form.get('item', '')}/edit"      # i18n: skip (an address)
    if path == "/parts/new-item":
        from .models import Models
        pfd = Models(db).files["pfd"].data
        try:
            eq = (pfd.get("equipment") or [])[int(form.get("equipment", ""))]
        except (ValueError, IndexError, TypeError):
            return "redirect", "/model/pfd/equipment"      # i18n: skip (an address)
        params = {"equipment": int(eq.get("id")), "name": (form.get("name") or "").strip(), "part": form.get("part", "")}
        if (form.get("service") or "").strip():
            params["service"] = form["service"].strip()
        res = _run(db, "item_add", params, user)
        if not res.get("ok"):
            return "page", _("Not saved"), new_item_page(db, form.get("equipment", ""), form.get("part", ""), res["error"]["message"])
        return "redirect", f"/model/pfd/equipment/{form.get('equipment', '')}/sub"      # i18n: skip (an address)
    if path == "/parts/from-item":
        params = {"catalog": form.get("cat") or None, "item": form.get("item", ""), "parent": form.get("parent") or "", "name": form.get("name") or ""}
        res = _run(db, "part_from_item", {k: v for k, v in params.items() if v not in (None, "")}, user)
        if not res.get("ok"):
            return "page", _("Not saved"), from_item_page(db, user, form.get("item", ""), res["error"]["message"])
        if res.get("data", {}).get("needs_approval"):
            return "redirect", "/requests"
        code = res["data"]["code"]
        warn = "; ".join(res.get("warnings") or [])
        return "redirect", "/parts/entry?" + _q(cat=res["data"]["catalog"], id=code, msg=(res["changes"][0] + (" — " + warn if warn else "")))
    if path == "/parts/from-project":
        res = _run(db, "parts_from_project", {"catalog": form.get("cat")}, user)
        props = {g["key"]: g for g in (res.get("data") or {}).get("proposals", [])}
        picks = [i for i in range(len(props) + 50) if form.get(f"pick.{i}")]
        add, series_rows = [], {}
        for i in picks:
            key = form.get(f"key.{i}", "")
            g = props.get(key)
            if g is None:
                continue
            if form.get("as_series") and g["series"]:
                series_rows.setdefault(g["class"], {"keys": [], "parent": form.get(f"parent.{i}", ""), "name": ""})["keys"].append(key)
            else:
                add.append({"key": key, "parent": form.get(f"parent.{i}", ""), "name": form.get(f"name.{i}", "")})
        series = [s for s in series_rows.values() if len(s["keys"]) > 1]
        for s in series_rows.values():
            if len(s["keys"]) == 1:
                add.append({"key": s["keys"][0], "parent": s["parent"], "name": props[s["keys"][0]]["name"]})
        if not add and not series:
            return "redirect", "/parts/from-project?" + _q(error=_("nothing ticked"))      # i18n: skip (an address)
        res = _run(db, "parts_from_project_add", {"catalog": form.get("cat"), "add": add, "series": series}, user)
        if not res.get("ok"):
            return "redirect", "/parts/from-project?" + _q(error=res["error"]["message"])      # i18n: skip (an address)
        if res.get("data", {}).get("needs_approval"):
            return "redirect", "/requests"
        return "redirect", "/parts?" + _q(cat=form.get("cat"), msg=_("{n} new entr(ies) in the catalog: {list}").format(n=len(res["data"]["codes"]), list=", ".join(res["data"]["codes"])))
    return None


