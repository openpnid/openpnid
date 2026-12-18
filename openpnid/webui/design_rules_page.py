"""Point 71 of the list: the page Design rules — the rules of the review on three levels (standard, the user's library, the project),
per class, with where each rule and each changed field comes from; a rule switched off or back on in the project or the library, a new
rule added, a level's difference taken back. Everything goes through the operations review_rules / design_rule_set. The rules that
apply to one object, with its state, are on the form of the object (rules_here)."""

from __future__ import annotations

import json
from html import escape
from urllib.parse import quote

from .. import design_rules as drc
from ..i18n import _

E = lambda s: escape(str(s if s is not None else ""), quote=True)        # noqa: E731
ORIGIN_STYLE = {"standard": "", "library": "background:#eef6fb", "project": "background:#fbe9df"}
MORE_EXAMPLE = '{"expect": ["PDT", "PDS"]}'


def _origin(o: str) -> str:
    return {"standard": _("standard"), "library": _("library"), "project": _("project")}.get(o, o)


def _small(r: dict) -> str:
    """0.15.105: under the reason, the exceptions of the rule and its small print (standards, where it comes from), in small."""
    out = ""
    if r.get("exceptions"):
        out += f"<div class='k'><i>{E(_('not when:'))}</i> {E(r['exceptions'])}</div>"
    if drc.refs(r):
        out += f"<div class='k' style='font-size:85%'>{E(drc.refs(r))}</div>"
    if r.get("withdrawn"):
        out += f"<div class='k'>{E(_('withdrawn: the id stays, the rule no longer runs'))}</div>"
    return out


def page(db, root, config: dict, q: dict) -> str:
    rules, problems = drc.load(root, config, with_problems=True)
    files = drc.level_files(root, config)
    lib = files.get("library")
    out = [f"<p class='help'>{E(_('The rules the review of the P&ID applies (tab Status). Three levels, one above the other: the standard rules of the program; your own library (the folder of the roles library, Settings › Program); the rules of this project. A level writes only what it changes and the level above wins, field by field. Rules marked draft are written by us and not yet reviewed by an engineer.'))} "
           f"<a href='/help/design-rules'>{E(_('Help'))}</a></p>"]
    levels_table = ("<table><tbody>"
               + f"<tr><th>{E(_('standard'))}</th><td><code>openpnid/design_rules.json</code> — {E(_('with the program, never changed here'))}</td></tr>"
               + f"<tr><th>{E(_('library'))}</th><td>" + (f"<code>{E(lib.as_posix())}</code>" if lib else
                                                         E(_('not set')) + f" — <a href='/settings'>{E(_('Settings › Program › roles library'))}</a>") + "</td></tr>"
               + f"<tr><th>{E(_('project'))}</th><td><code>{E(drc.PROJECT_FILE.as_posix())}</code></td></tr></tbody></table>")
    out.append(levels_table)
    for pr in problems:
        out.append(f"<div class='banner' style='background:#fdecea;border-color:#a33e03'>{E(pr)}</div>")
    if q.get("error", [None])[0]:
        out.append(f"<div class='banner' style='background:#fdecea;border-color:#a33e03'>{E(q['error'][0])}</div>")
    if q.get("preview", [None])[0]:
        out.append("<div class='banner'><b>" + E(_("Preview — nothing written yet:")) + "</b><br>" + "<br>".join(E(x) for x in q["preview"][0].split("\n")) + "</div>")
    classes = sorted({c for r in rules for c in r.get("class") or []})
    cls = (q.get("class", [""])[0] or "").strip().upper()
    opts = "".join(f"<option value='{E(c)}'{' selected' if c == cls else ''}>{E(c)}</option>" for c in classes)
    out.append(f"<form method='get' action='/design-rules' class='inline'><label>{E(_('class'))} <select name='class' onchange='this.form.submit()' style='width:auto'>"
               f"<option value=''>{E(_('(all)'))}</option>{opts}</select></label> <button class='btn sec'>{E(_('Show'))}</button></form>")
    shown = [r for r in rules if not cls or cls in (r.get("class") or [])]
    rows = []
    back = "/design-rules" + (f"?class={quote(cls)}" if cls else "")
    for r in sorted(shown, key=lambda r: (" ".join(r.get("class") or []), r["id"])):
        changed = ", ".join(f"{k}: {_origin(v)}" for k, v in sorted((r.get("fields") or {}).items()))
        style = ORIGIN_STYLE.get(r.get("origin", "standard"), "") if not changed else ORIGIN_STYLE.get(sorted(set((r.get("fields") or {}).values()))[-1], "")
        on = r.get("enabled", True)
        act = []
        for level in ("project", "library"):
            if level == "library" and not lib:
                continue
            act.append(f"<form method='post' action='/design-rules' style='display:inline'><input type='hidden' name='id' value='{E(r['id'])}'>"
                       f"<input type='hidden' name='level' value='{level}'><input type='hidden' name='back' value='{E(back)}'>"
                       f"<button class='btn sec' name='enabled' value='{'0' if on else '1'}'>{E((_('off in the {level}') if on else _('on in the {level}')).format(level=_origin(level)))}</button>"
                       + (f" <button class='btn sec' name='reset' value='1'>{E(_('back to the level below'))}</button>" if r.get("origin") == level or level in (r.get("fields") or {}).values() else "")
                       + "</form>")
        rows.append(f"<tr style='{style}{'' if on else ';color:#888'}'><td><code>{E(r['id'])}</code>{(' <i>' + E(_('draft')) + '</i>') if r.get('draft') else ''}</td>"
                    f"<td>{E(' '.join(r.get('class') or []))}</td><td>{E(r.get('type'))}</td><td>{E(r.get('severity', 'warning'))}</td>"
                    f"<td>{E(r.get('asks') or r.get('title'))}<div class='k'>{E(r.get('why') or '')}</div>{_small(r)}</td>"
                    f"<td class='k'>{E(_origin(r.get('origin', 'standard')))}{(' — ' + E(changed)) if changed else ''}{'' if on else ' — ' + E(_('off'))}</td>"
                    f"<td>{' '.join(act)}</td></tr>")
    out.append(f"<table class='nodt'><thead><tr><th>{E(_('rule'))}</th><th>{E(_('class'))}</th><th>{E(_('type'))}</th><th>{E(_('severity'))}</th>"
               f"<th>{E(_('observation'))}</th><th>{E(_('where it comes from'))}</th><th></th></tr></thead><tbody>{''.join(rows)}</tbody></table>")
    types = "".join(f"<option>{E(t)}</option>" for t in drc.TYPES)
    levels = "<option value='project'>" + E(_("project")) + "</option>" + ("<option value='library'>" + E(_("library")) + "</option>" if lib else "")
    add_form = (f"<h2>{E(_('Add a rule'))}</h2><form method='post' action='/design-rules'><input type='hidden' name='back' value='{E(back)}'><table><tbody>"
               f"<tr><th>{E(_('level'))}</th><td><select name='level' style='width:auto'>{levels}</select></td></tr>"
               f"<tr><th>{E(_('id'))}</th><td><input name='id' required placeholder='filter-dp'></td></tr>"
               f"<tr><th>{E(_('class'))}</th><td><input name='class' required value='{E(cls)}' placeholder='FLT'></td></tr>"
               f"<tr><th>{E(_('type'))}</th><td><select name='type' style='width:auto'>{types}</select></td></tr>"
               f"<tr><th>{E(_('severity'))}</th><td><select name='severity' style='width:auto'><option>warning</option><option>info</option><option>error</option></select></td></tr>"
               f"<tr><th>{E(_('title'))}</th><td><input name='title' required size='60'></td></tr>"
               f"<tr><th>{E(_('why'))}</th><td><input name='why' size='60'></td></tr>"
               f"<tr><th>{E(_('other fields'))}</th><td><textarea name='more' rows='3' cols='60' placeholder='{E(MORE_EXAMPLE)}'></textarea>"
               f"<div class='help'>{E(_('JSON: the fields of the type (chapter Design rules of the help)'))}</div></td></tr></tbody></table>"
               f"<p><button class='btn sec' name='go' value='preview'>{E(_('Preview'))}</button> <button class='btn' name='go' value='save'>{E(_('Save the rule'))}</button></p></form>")
    out.append(add_form)
    return "".join(out)


def post(app, user: str | None, form: dict) -> str:
    """POST /design-rules: the operation design_rule_set, then back to the page (with the preview, the error or the result)."""
    from .. import ops
    back = form.get("back") or "/design-rules"
    if not back.startswith("/design-rules"):
        back = "/design-rules"
    sep = "&" if "?" in back else "?"
    params = {"id": (form.get("id") or "").strip(), "level": (form.get("level") or "project").strip()}
    if form.get("reset"):
        params["reset"] = True
    elif form.get("enabled") in ("0", "1"):
        params["enabled"] = form["enabled"] == "1"
    else:
        fields = {k: form[k].strip() for k in ("type", "severity", "title", "why") if (form.get(k) or "").strip()}
        more = (form.get("more") or "").strip()
        if more:
            try:
                extra = json.loads(more)
            except ValueError as e:
                return back + sep + "error=" + quote(_("other fields: not valid JSON ({error})").format(error=e))
            if not isinstance(extra, dict):
                return back + sep + "error=" + quote(_("other fields: a record {field: value}"))
            fields.update(extra)
        params["fields"] = fields
        params["class"] = (form.get("class") or "").strip()
    res = ops.run(app.root, "design_rule_set", params, actor=user or None, preview=(form.get("go") == "preview"))
    if not res.get("ok"):
        return back + sep + "error=" + quote(str((res.get("error") or {}).get("message") or "?"))
    if form.get("go") == "preview":
        return back + sep + "preview=" + quote("\n".join(res.get("changes") or []))
    app.state.flash = ("\n".join(list(res.get("changes") or []) + list(res.get("warnings") or [])), True)
    return back


def rules_here(db, root, tag: str, cls: str) -> str:
    """On the form of an object: the design rules of its class, with the state of each one for this object."""
    from ..ops.review import run_review
    try:
        rules = drc.for_class(drc.load(root), cls)
        found = [f for f in run_review(db, root)["findings"] if f["tag"] == tag]
    except Exception:          # noqa: BLE001 — a broken old project file of rules: the review in the tab Status says it
        return ""
    if not rules:
        return ""
    by_rule: dict = {}
    for f in found:
        by_rule.setdefault(f["rule"], []).append(f)
    rows = []
    for r in sorted(rules, key=lambda r: r["id"]):
        mine = by_rule.get(r["id"], [])
        if not r.get("enabled", True):
            state = _("off")
        elif r["type"] == "text_only":
            state = _("for an AI's review")
        elif not mine:
            state = "✓ " + _("met, or not for this object")
        else:
            from .status_tab import state_label
            state = "; ".join(f"{f['message']} ({state_label(f.get('state', 'open'))})" for f in mine)
        rows.append(f"<tr><td><code>{E(r['id'])}</code>{(' <i>' + E(_('draft')) + '</i>') if r.get('draft') else ''}</td>"
                    f"<td>{E(r.get('asks') or r.get('title'))}<div class='k'>{E(r.get('why') or '')}</div>{_small(r)}</td><td>{E(state)}</td></tr>")
    n = sum(1 for f in found if f.get("state") != "decided")
    head = _("Design rules that apply here ({n}) — open for this object: {open}").format(n=len(rules), open=n)
    return (f"<details class='rules-here'><summary>{E(head)}</summary><table class='nodt'><tbody>{''.join(rows)}</tbody></table>"
            f"<p class='k'><a href='/status#review'>{E(_('Status › Review'))}</a> · <a href='/design-rules?class={E(quote(cls))}'>{E(_('Design rules of {cls}').format(cls=cls))}</a></p></details>")
