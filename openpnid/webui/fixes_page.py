"""0.15.47 (point 50) — the corrections the program proposes, in the dashboard: a button Fix… beside a message that has a remedy
(the box of the Load and of the Check, the tab Status), the page of a correction with the exact changes and the choices, Apply.
What a correction does is the operation `fix` (openpnid/ops/fixes.py), the same an AI calls."""

from __future__ import annotations

import html
from urllib.parse import quote

from ..i18n import _

E = html.escape


def find(db, files: dict) -> list[dict]:
    from ..ops import fixes as fx
    try:
        return fx.find(db, {k: files[k].data for k in ("pfd", "piping", "ctrl", "bal") if k in files})
    except Exception:          # noqa: BLE001 — a model file that cannot be read: no proposal, the messages stay as they are
        return []


def href(f: dict) -> str:
    return f.get("link") or "/fix?id=" + quote(f["id"], safe="")


def button(f: dict, label: str | None = None) -> str:
    return f"<a class='btn fixbtn' href='{E(href(f))}' title='{E(f['title'])}'>{E(label or _('Fix…'))}</a>"


def buttons_for(fixes: list, text: str, code: str | None = None) -> str:
    """The Fix… buttons of the corrections that answer a message ('' when there is none); `code` = its code of the Check when known
    (0.16.11: '' for a message that has none, e.g. a rule of good practice; None = read it from the text)."""
    from ..ops.fixes import for_message
    return " ".join(button(f) for f in for_message(fixes, text, code))


def for_output(fixes: list, output: str) -> str:
    """0.15.47: under the output of a Load or of the Check, the corrections that answer its lines (each once)."""
    from ..ops.fixes import for_message
    seen, rows = set(), []
    for line in (output or "").splitlines():
        for f in for_message(fixes, line):
            if f["id"] not in seen:
                seen.add(f["id"])
                rows.append(f"<li>{button(f)} {E(f['title'])}</li>")
    if not rows:
        return ""
    return f"<div class='jb-fix'><b>{E(_('Corrections the program can propose:'))}</b><ul>{''.join(rows)}</ul></div>"


def obj_link(ref: str, label: str | None = None) -> str:
    """0.15.70 (point 62): an object of a correction as a link to its form, in a new tab of the browser (the ticks and choices already
    made on the page of the correction stay)."""
    from urllib.parse import quote
    text = label or (ref.split(":", 1)[1] if ref.split(":", 1)[0] in ("typical", "equipment") else ref)
    if ref.startswith("line:"):
        idx, _eq, name = ref[5:].partition("=")
        ref = f"line:{idx}"
        text = label or name or _("line {n}").format(n=idx)
    return (f"<a class='tag' href='/goto-object?o={quote(ref, safe='')}' target='_blank' rel='noopener' "
            f"title='{E(_('open its form in a new tab'))}'>{E(text)}</a>")


def objects_line(f: dict) -> str:
    from ..ops.fixes import objects
    objs = objects(f)
    if not objs:
        return ""
    more = f" … (+{len(objs) - 12})" if len(objs) > 12 else ""
    return f"<p class='k'>{E(_('object(s)'))}: " + ", ".join(obj_link(o) for o in objs[:12]) + more + "</p>"


def section(fixes: list) -> str:
    """0.15.47: the tab Status — every correction the program can propose now."""
    if not fixes:
        return ""
    rows = "".join(f"<tr><td>{button(f)}</td><td>{E(f['title'])}{objects_line(f)}</td><td class='k'>{E(f.get('message') or '')}</td></tr>" for f in fixes)
    return (f"<h2>{E(_('Corrections'))}</h2><p class='help'>{E(_('The program knows the remedy of these messages: Fix… shows the exact changes, nothing is changed before Apply.'))}</p>"
            f"<table class='nodt'><tbody>{rows}</tbody></table>")


def page(f: dict, preview: dict) -> str:
    """The page of one correction: what it answers, the choices, the exact changes (preview of the operation fix), Apply."""
    out = f"<p><b>{E(f['title'])}</b></p>" + ("" if f["kind"] == "roles" else objects_line(f)) + f"<p>{E(f.get('message') or '')}</p>"
    form = f"<form method='post' action='/fix'><input type='hidden' name='id' value='{E(f['id'])}'>"
    if f["kind"] in ("line_port", "line_role") and len(f.get("choices") or []) > 1:
        opts = "".join(f"<option value='{E(c)}'>{E(c)}</option>" for c in f["choices"])
        form += f"<p><label>{E(_('becomes'))} <select name='choice'>{opts}</select></label> <span class='help'>{E(_('the most probable first'))}</span></p>"
    elif f["kind"] == "port_twice":
        rows = "".join(f"<tr><td>{E(f['old'])}</td><td>{E(pr.get('direction') or '')}</td>"
                       f"<td><input name='code:{pr['index']}' value='{E(pr['new'])}' size='10'></td></tr>" for pr in f["ports"])
        form += (f"<table class='nodt'><thead><tr><th>{E(_('port'))}</th><th>{E(_('direction'))}</th><th>{E(_('new code'))}</th></tr></thead>"
                 f"<tbody>{rows}</tbody></table>")
    elif f["kind"] == "roles":
        rows = ""
        for r in f["rows"]:
            opts = (f"<option value=''>{E(_('choose…'))}</option>" if not r["proposed"] else "") + "".join(
                f"<option value='{E(o)}'{' selected' if o == r['proposed'] else ''}>{E(o)}</option>" for o in r["options"])
            rows += (f"<tr><td><input type='checkbox' name='tick' value='{E(r['row'])}'{' checked' if r['proposed'] else ''}></td>"
                     f"<td>{obj_link(r['where'])}</td><td>{E(r['component'])}</td><td><code>{E(r['role'])}</code></td>"
                     f"<td>{E(r['proposed'] or '—')}</td><td><select name='role:{E(r['row'])}'>{opts}</select></td></tr>")
        form += (f"<table class='nodt' data-nofilter='1'><thead><tr><th>✓</th><th>{E(_('object'))}</th><th>{E(_('component'))}</th><th>{E(_('role now'))}</th>"
                 f"<th>{E(_('proposed'))}</th><th>{E(_('becomes'))}</th></tr></thead><tbody>{rows}</tbody></table>"
                 f"<p class='help'>{E(_('Only the ticked rows change. A row without a proposal: choose the role from the list of the class, then tick it.'))}</p>")
    changes = preview.get("changes") or []
    if preview.get("ok") is False:
        out += f"<p class='err'>{E(preview['error']['message'])}</p>"
    elif changes:
        head = _("What changes (with the first choice):") if f["kind"] in ("line_port", "roles", "port_twice") else _("What changes:")
        out += f"<p>{E(head)}</p><ul>" + "".join(f"<li><code>{E(c)}</code></li>" for c in changes) + "</ul>"
    out += form + (f"<p class='help'>{E(_('The model files are saved (their previous version is kept: tab Drawings › versions, or the session of an AI) and loaded again.'))}</p>"
                   f"<button class='btn'>{E(_('Apply'))}</button> <a class='btn sec' href='/status'>{E(_('Cancel'))}</a></form>")
    return out


def params(form: dict, f: dict, multi: dict | None = None) -> dict:
    """The parameters of the operation fix from the form of the page."""
    p = {"id": f["id"]}
    if form.get("choice"):
        p["choice"] = form["choice"]
    if f["kind"] == "port_twice":
        p["codes"] = {str(pr["index"]): (form.get(f"code:{pr['index']}") or pr["new"]).strip().upper() for pr in f["ports"]}
    if f["kind"] == "roles":
        ticked = (multi or {}).get("tick") or ([form["tick"]] if form.get("tick") else [])
        p["rows"] = {r: form.get(f"role:{r}") or "" for r in ticked}
    return p


def result(res: dict) -> str:
    """What Apply did: the changes, the Loads, what is left."""
    if not res.get("ok"):
        return f"<p class='err'>{E(res['error']['message'])}</p><p><a class='btn sec' href='/status'>{E(_('back'))}</a></p>"
    out = "<p>" + E(_("Done:")) + "</p><ul>" + "".join(f"<li><code>{E(c)}</code></li>" for c in res.get("changes", [])) + "</ul>"
    for ld in res.get("loads", []):
        ok = ld["code"] == 0
        out += (f"<p>{E(_('Load of the {model} model').format(model=ld['model']))}: <b style='color:{'#18a303' if ok else '#a33e03'}'>"
                f"{E(_('complete') if ok else _('records still skipped'))}</b></p><pre>{E(chr(10).join(ld.get('output') or []))}</pre>")
    for w in res.get("warnings", []):
        out += f"<p class='warn'>{E(w)}</p>"
    return out + f"<p><a class='btn' href='/status'>{E(_('Status'))}</a> <a class='btn sec' href='/'>{E(_('Dashboard'))}</a></p>"
