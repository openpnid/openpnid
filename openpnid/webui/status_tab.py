"""0.14.4 — the tab Status of the dashboard: where the project stands — alerts, progress, what is missing (each with the page where
it is done), the review of the P&ID, the counters. Data from openpnid/status.py (the operation 'status' returns the same)."""

from __future__ import annotations

import html

from .. import status as st
from ..i18n import _
from . import cards
from .settings_tab import tabs

E = html.escape
COLOURS = {"error": "#c0392b", "warning": "#e08a00", "info": "#0369a3"}


def page(db, root, files: dict, mismatch: dict | None = None, rv: str = "open") -> str:
    outputs = cards.output_states(db, {k: mf for k, mf in files.items()}, mismatch)
    rep = st.report(db, root, {k: mf.path for k, mf in files.items()}, outputs)
    out = tabs("status")
    # --- alerts
    out += f"<h2>{E(_('Alerts'))}</h2>"
    if not rep["alerts"]:
        out += "<p><span style='color:#18a303'>✓</span> " + E(_("Nothing needs attention: the Check is clean, every model is loaded, every output is up to date.")) + "</p>"
    from . import fixes_page as fxp                     # 0.15.47 (point 50): the corrections the program can propose
    fixes = fxp.find(db, files)
    for a in rep["alerts"]:
        dot = f"<span class='dot' style='display:inline-block;width:9px;height:9px;border-radius:50%;background:{COLOURS[a['level']]};margin-right:6px'></span>"
        text = E(a["text"])
        if a["link"]:
            text = f"<a href='{E(a['link'])}'>{text}</a>"
        if a.get("items"):
            body = "".join(f"<li>{E(x)} {fxp.buttons_for(fixes, x)}</li>" for x in a["items"])
            out += f"<details><summary>{dot}{text}</summary><ul>{body}</ul></details>"
        else:
            out += f"<div>{dot}{text}</div>"
    # --- 0.15.19: what the model files still name although it is gone
    try:
        from ..ops.removal import Orphans, live_tags
        orph = Orphans(*(files[k].data if k in files else {} for k in ("pfd", "piping", "ctrl", "bal")), live_tags(db)).find()
    except Exception:          # noqa: BLE001 — a model file that cannot be read: the Load says more
        orph = []
    if orph:
        out += (f"<div class='banner' style='background:#fff4e0'>{E(_('{n} orphan reference(s) in the model files: they name what is gone.').format(n=len(orph)))} "
                f"<a class='btn' href='/orphans'>{E(_('Clean orphans…'))}</a></div>")
    out += fxp.section(fixes)
    out += judge_section(rep)
    # --- progress
    out += f"<h2>{E(_('Progress'))}</h2><table class='nodt'><tbody>"
    for p in rep["progress"]:
        pct = round(100 * p["done"] / p["total"]) if p["total"] else None
        bar = (f"<div style='background:#e3eef5;width:220px;height:10px;border-radius:5px;display:inline-block;vertical-align:middle'>"
               f"<div style='background:#18a303;width:{pct or 0}%;height:10px;border-radius:5px'></div></div>") if pct is not None else ""
        num = f"{p['done']} / {p['total']}" + (f" ({pct} %)" if pct is not None else "") if p["total"] else _("nothing yet")
        out += f"<tr><td><a href='{E(p['link'])}'>{E(p['label'])}</a></td><td>{bar}</td><td class='k'>{E(num)}</td></tr>"
    out += "</tbody></table>"
    # --- what is missing
    out += f"<h2>{E(_('What is missing'))}</h2>"
    if not rep["missing"]:
        out += "<p>" + E(_("Nothing found: every nozzle is on a line, every line has its data, every instrument is mounted.")) + "</p>"
    else:
        rows = "".join(f"<tr><td><a href='{E(m['link'])}'>{E(m['what'])}</a></td><td><b>{m['n']}</b></td>"
                       f"<td class='k'>{E(', '.join(m['sample']))}{' …' if m['n'] > len(m['sample']) else ''}</td></tr>" for m in rep["missing"])
        out += f"<table class='nodt'><thead><tr><th>{E(_('what'))}</th><th>{E(_('how many'))}</th><th>{E(_('for example'))}</th></tr></thead><tbody>{rows}</tbody></table>"
    # --- review of the P&ID
    out += review_section(rep, fixes, rv)
    # --- counters
    out += f"<h2>{E(_('Statistics'))}</h2><div class='kpis'>" + "".join(
        f"<a href='{E(s['link'])}'><b>{s['n']}</b><span>{E(s['label'])}</span></a>" for s in rep["stats"]) + "</div>"
    return out


def judge_section(rep: dict) -> str:
    """The findings of the Check on the meaning of the interlocks (interlock_check.py): a person corrects the logic or accepts it with
    a reason; an accepted one stays here in grey, with who and why, and comes back when the logic changes."""
    rows = []
    for f in rep.get("to_judge") or []:
        was = f.get("decision")
        note = ("<div class='k'>" + E(_("accepted before by {by} ({text}), then changed: {what}").format(
            by=was.get("by", ""), text=was.get("text", ""), what=", ".join(f.get("changed") or []))) + "</div>") if was else ""
        rows.append(f"<tr><td>{E(f['message'])}{note}<details class='decide'><summary>{E(_('Accept…'))}</summary><form method='post' action='/review/decide'>"
                    f"<input type='hidden' name='key' value='{E(f['key'])}'><input type='hidden' name='what' value='accept'>"
                    f"<input name='text' size='40' required placeholder='{E(_('the reason, e.g. the permission really waits for this level'))}'> "
                    f"<button class='btn'>{E(_('Accept'))}</button></form></details></td></tr>")
    for f in rep.get("accepted") or []:
        dec = f.get("decision") or {}
        rows.append(f"<tr style='color:#888'><td>{E(f['message'])}<div class='k'>{E(_('accepted'))} {E(dec.get('on', ''))} — {E(dec.get('by', ''))}: {E(dec.get('text', ''))} "
                    f"<form method='post' action='/review/decide' style='display:inline'><input type='hidden' name='key' value='{E(f['key'])}'>"
                    f"<button class='btn' name='what' value='remove'>{E(_('Remove the decision'))}</button></form></div></td></tr>")
    if not rows:
        return ""
    return (f"<h2 id='interlocks'>{E(_('Interlocks to read again'))}</h2><p class='help'>{E(_('The logic of an interlock is the condition that lets its target run. Correct it in the control model, or accept it as it is with a reason.'))}</p>"
            f"<table class='nodt'><tbody>{''.join(rows)}</tbody></table>")


def state_label(state: str) -> str:
    return {"open": _("open"), "to_confirm": _("to confirm"), "not_verifiable": _("not verifiable"), "reopened": _("reopened"),
            "decided": _("decided")}.get(state, state)


def origin_label(origin: str) -> str:
    return {"standard": _("standard"), "library": _("library"), "project": _("project")}.get(origin, origin)


def filters() -> tuple:
    return (("open", _("open")), ("decided", _("decided")), ("nv", _("not verifiable")), ("all", _("all")))


def review_section(rep: dict, fixes, rv: str = "open") -> str:
    """Point 71: the findings of the review with their state — open, to confirm ("checked?"), not verifiable, reopened, decided (grey,
    never hidden) — the origin of the rule (standard, library, project; draft), and Fix… / Accept… / Confirm… for a person."""
    from . import fixes_page as fxp
    rv_ = rep.get("review") or {}
    findings = rv_.get("findings", [])
    out = f"<h2 id='review'>{E(_('Review of the P&ID'))}</h2>"
    if "review" not in rep:                       # 0.14.8: the P&ID is outside the goal of the project
        return out + "<p>" + E(_("The P&ID is outside the goal of the project.")) + "</p>"
    if rv_.get("error"):
        return out + "<p class='err'>" + E(rv_["error"]) + "</p>"
    if not findings:
        return out + "<p>" + E(_("{rules} rule(s) of good practice on {items} item(s): no observation.").format(rules=rv_.get("rules", 0), items=rv_.get("items", 0))) + "</p>"
    n_open = sum(1 for f in findings if f.get("state") != "decided")
    head = _("{n} observation(s) of {rules} rule(s) of good practice on {items} item(s) — for a person to judge, nothing is changed").format(
        n=len(findings), rules=rv_.get("rules", 0), items=rv_.get("items", 0))
    counts = _("open {open} · decided {decided} · not verifiable {nv}").format(open=n_open, decided=rv_.get("decided", 0), nv=rv_.get("not_verifiable", 0))
    links = " ".join((f"<b>{E(label)}</b>" if key == rv else f"<a href='/status?rv={key}#review'>{E(label)}</a>") for key, label in filters())
    keep = {"open": lambda f: f.get("state") != "decided", "decided": lambda f: f.get("state") == "decided",
            "nv": lambda f: f.get("state") == "not_verifiable"}.get(rv, lambda f: True)
    rows = []
    for f in findings:
        if not keep(f):
            continue
        state = f.get("state", "open")
        grey = " style='color:#888'" if state == "decided" else ""
        origin = origin_label(f.get("origin", "standard")) + (" · " + _("draft") if f.get("draft") else "")
        cell = E(f["message"]) + " " + fxp.buttons_for(fixes, f["tag"] + " " + f["message"], "")
        dec = f.get("decision")
        if dec:
            said = _("accepted") if dec.get("what") == "accepted" else _("confirmed")
            cell += (f"<div class='k'>{E(said)} {E(dec.get('on', ''))} — {E(dec.get('by', ''))}{(': ' + E(dec['text'])) if dec.get('text') else ''}"
                     + ((" — " + E(_("then changed: {what}").format(what=", ".join(f.get("changed") or [])))) if state == "reopened" else "")
                     + f" <form method='post' action='/review/decide' style='display:inline'><input type='hidden' name='key' value='{E(f['key'])}'>"
                     f"<button class='btn' name='what' value='remove'>{E(_('Remove the decision'))}</button></form></div>")
        if state != "decided":
            if state in ("to_confirm", "reopened") and (f.get("asks") or (dec or {}).get("what") == "confirmed"):
                cell += (f"<details class='decide'><summary>{E(_('Confirm…'))}</summary><form method='post' action='/review/decide'>"
                         f"<input type='hidden' name='key' value='{E(f['key'])}'><input type='hidden' name='what' value='confirm'>"
                         f"<input name='text' size='40' placeholder='{E(_('note (optional)'))}'> <button class='btn'>{E(_('Confirm'))}</button></form></details>")
            cell += (f"<details class='decide'><summary>{E(_('Accept…'))}</summary><form method='post' action='/review/decide'>"
                     f"<input type='hidden' name='key' value='{E(f['key'])}'><input type='hidden' name='what' value='accept'>"
                     f"<input name='text' size='40' required placeholder='{E(_('the reason, e.g. relief integral, see the datasheet'))}'> "
                     f"<button class='btn'>{E(_('Accept'))}</button></form></details>")
        rows.append(f"<tr{grey}><td>{E(f['unit'])}</td><td><a href='/goto-tag?tag={E(f['tag'])}'>{E(f['tag'])}</a> {E(f.get('name') or '')}</td>"
                    f"<td>{cell}</td><td class='k'>{E(state_label(state))}</td><td class='k'>{E(origin)}</td>"
                    f"<td class='k'>{E(f.get('why') or '')}{(' — ' + E(f['note'])) if f.get('note') else ''}"
                    + (f"<div><i>{E(_('not when:'))}</i> {E(f['exceptions'])}</div>" if f.get("exceptions") else "")
                    + (f"<div style='font-size:85%'>{E(f['refs'])}</div>" if f.get("refs") else "") + "</td></tr>")
    body = "".join(rows) or f"<tr><td colspan='6'>{E(_('Nothing in this view.'))}</td></tr>"
    return (out + f"<details open><summary>{E(head)}</summary><p class='k'>{E(counts)} — {links}</p><table class='nodt'><thead><tr><th>{E(_('unit'))}</th>"
            f"<th>{E(_('item'))}</th><th>{E(_('observation'))}</th><th>{E(_('state'))}</th><th>{E(_('rule'))}</th><th>{E(_('why'))}</th></tr></thead>"
            f"<tbody>{body}</tbody></table></details>")
