"""Point 71 of the list: safety parameters in the dashboard — the box on the form of an object (mark a value as a safety requirement with
its reference, remove a mark with a reason) and the page Safety parameters (every marked value and every safety key of the catalog,
with the ODS list). Everything goes through the operation safety_mark; the values themselves are changed in the form, with a reason."""

from __future__ import annotations

from html import escape
from urllib.parse import quote

from .. import safety as sf
from ..i18n import _

E = lambda s: escape(str(s if s is not None else ""), quote=True)        # noqa: E731


def box(rec: dict, tag: str, back: str) -> str:
    """On the form of an object: its safety requirements, and a small form to mark a value."""
    attrs = rec.get("attrs") if isinstance(rec.get("attrs"), dict) else {}
    cls = str(rec.get("class") or "")
    keys = sf.catalog_keys()
    marked = [(k, sf.mark_of(v), v) for k, v in sorted(attrs.items()) if sf.mark_of(v)]
    with_value = [k for k, v in sorted(attrs.items()) if sf.value_of(v) not in (None, "") and not sf.mark_of(v)]
    if not marked and not with_value:
        return ""
    rows = []
    for k, m, v in marked:
        log = m.get("log") or []
        last = (" — " + _("changed {n} time(s) since, last: {from_} → {to} ({reason})").format(n=len(log), from_=log[-1].get("from"), to=log[-1].get("to"),
                                                                                              reason=log[-1].get("reason", ""))) if log else ""
        rows.append(f"<li>&#128737; <b>{E(k)}</b> = {E(sf.value_of(v))} — {E(m.get('ref'))} <span class='k'>({E(m.get('by', ''))}, {E(m.get('on', ''))}){E(last)}</span> "
                    f"<form method='post' action='/safety/mark' style='display:inline'><input type='hidden' name='tag' value='{E(tag)}'>"
                    f"<input type='hidden' name='key' value='{E(k)}'><input type='hidden' name='back' value='{E(back)}'><input type='hidden' name='remove' value='1'>"
                    f"<input name='reason' size='28' required placeholder='{E(_('reason to remove the mark'))}'> <button class='btn sec'>{E(_('Remove the mark'))}</button></form></li>")
    opts = "".join(f"<option value='{E(k)}'>{E(k)}{' (' + E(_('safety parameter')) + ')' if sf.is_catalog_safety(cls, k, keys) else ''}</option>" for k in with_value)
    mark_form = (f"<form method='post' action='/safety/mark'><input type='hidden' name='tag' value='{E(tag)}'><input type='hidden' name='back' value='{E(back)}'>"
                 f"<select name='key' style='width:auto'>{opts}</select> <input name='ref' size='40' required placeholder='{E(_('reference, e.g. HAZOP 2027-03, node 4, rec. 12'))}'> "
                 f"<button class='btn sec'>{E(_('Mark as a safety requirement'))}</button></form>") if with_value else ""
    head = _("Safety requirements ({n})").format(n=len(marked))
    return (f"<details class='safety-box'{' open' if marked else ''}><summary>&#128737; {E(head)}</summary>"
            f"<p class='help'>{E(_('A value a safety study asks for (a set pressure, a trip value): mark it with its reference. It stays in evidence, in the list of the safety parameters, and changing it asks for the reason. An AI never changes it.'))} "
            f"<a href='/help/safety-parameters'>{E(_('Help'))}</a> · <a href='/safety'>{E(_('Safety parameters'))}</a></p>"
            f"<ul>{''.join(rows)}</ul>{mark_form}</details>")


def page(db) -> str:
    rows = sf.rows(db)
    intro = (f"<p class='help'>{E(_('Every value marked as a safety requirement, with its reference, and every value of a key the catalog calls a safety parameter (not marked yet). The ODS list is in the tile Lists (Safety), or: openpnid safety --ods.'))} "
             f"<a href='/help/safety-parameters'>{E(_('Help'))}</a></p>")
    if not rows:
        return intro + "<p>" + E(_("No safety parameter yet: mark a value on the form of its object (box Safety requirements).")) + "</p>"
    body = "".join(
        f"<tr{' style=' + repr('background:#fdecea') if r['ref'] else ''}><td>{E(r['unit'])}</td><td><a href='/goto-tag?tag={E(quote(r['tag']))}'>{E(r['tag'])}</a> {E(r['item'])}</td>"
        f"<td>{E(r['key'])}</td><td><b>{E(r['value'])}</b> {E(r['uom'])}</td><td>{E(r['status'])}</td><td>{E(r['ref']) or '<i>' + E(_('not marked')) + '</i>'}</td>"
        f"<td class='k'>{E(r['by'])} {E(r['on'])}</td><td class='k'>{E(r['why'])}</td><td class='k'>{E(len(r['log']) or '')}</td></tr>" for r in rows)
    table = (f"<table class='nodt'><thead><tr><th>{E(_('unit'))}</th><th>{E(_('item'))}</th><th>{E(_('parameter'))}</th><th>{E(_('value'))}</th>"
             f"<th>{E(_('status'))}</th><th>{E(_('reference'))}</th><th>{E(_('marked by'))}</th><th>{E(_('why listed'))}</th><th>{E(_('changes since'))}</th></tr></thead><tbody>{body}</tbody></table>")
    return intro + table


def post(app, user: str | None, form: dict) -> str:
    from .. import ops
    back = form.get("back") or "/safety"
    if not back.startswith("/"):
        back = "/safety"
    params = {k: form[k].strip() for k in ("tag", "key", "ref", "reason") if (form.get(k) or "").strip()}
    if form.get("remove"):
        params["remove"] = True
    res = ops.run(app.root, "safety_mark", params, actor=user or None)
    app.state.flash = (("\n".join(list(res.get("changes") or []) + list(res.get("warnings") or [])) if res.get("ok") else res["error"]["message"]), bool(res.get("ok")))
    return back
