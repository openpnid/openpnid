"""0.14.5 — Virgil in the dashboard: the pages of the setup (one per step) and the box of the next step on the tab Project.
Every step saves through an operation (openpnid/ops/setup.py, settings.py); the rules are there."""

from __future__ import annotations

import html

from .. import settings as st
from .. import virgil as vg
from ..i18n import _

E = html.escape
GRID = "class='grid' style='grid-template-columns:190px 1fr'"


def _steps_bar(db, step: str) -> str:
    done = set(vg.state(db.config).get("done", []))
    out = []
    for i, (sid, title) in enumerate(vg.STEPS, start=1):
        mark = "✓ " if sid in done else ""
        cls = "btn" if sid == step else "btn sec"
        out.append(f"<a class='{cls}' href='/virgil/{sid}'>{i}. {mark}{E(_(title))}</a>")
    return "<p class='tabs'>" + " ".join(out) + "</p>"


def _buttons(step: str) -> str:
    back = "" if step == vg.STEP_IDS[0] else f"<button class='btn sec' name='go' value='back'>{E(_('Back'))}</button> "
    return (f"<p>{back}<button class='btn' name='go' value='next'>{E(_('Save and go on'))}</button> "
            f"<button class='btn sec' name='go' value='skip' title='{E(_('nothing is saved; the step can be taken again'))}'>{E(_('Skip'))}</button> "
            f"<button class='btn sec' name='go' value='close'>{E(_('Close Virgil'))}</button></p>")


def _text(name: str, value="", width: int = 320, placeholder: str = "") -> str:
    return f"<input type='text' name='{name}' value='{E(str(value or ''))}' style='max-width:{width}px' placeholder='{E(placeholder)}'>"


def _row(label: str, field: str, help_text: str = "") -> str:
    return f"<span class='lbl'>{E(label)}</span><span>{field}" + (f" <span class='help'>{E(help_text)}</span>" if help_text else "") + "</span>"


def _select(name: str, value: str, options) -> str:
    return f"<select name='{name}'>" + "".join(f"<option value='{E(v)}'{' selected' if v == value else ''}>{E(t)}</option>" for v, t in options) + "</select>"


def page(db, step: str) -> str:
    if step not in vg.STEP_IDS:
        step = vg.STEP_IDS[0]
    s = st.read(db.root)
    intro = {"goal": _("I am Virgil: I take you through the setup of the project, one step at a time. First: what does the project want to get? "
                       "Choose the goal; what is outside it is not proposed nor checked, and you can widen it at any time in the tab Settings."),
             "project": _("I am Virgil: I take you through the setup of the project, one step at a time. Every step can be skipped and taken again later "
                          "(the button Virgil on the dashboard). What you write is saved in the model files, as on the other pages."),
             "titleblock": _("The title block of the drawings: the company and the contacts in the logo column, the owner, the status of the documents; "
                             "and the format of the sheets of the P&ID."),
             "done": _("The project is set up. The plant itself is built on its own pages; on top of the tab Project the dashboard says what to do next.")}[step]
    out = f"<h2>{E(_('Virgil'))}</h2>{_steps_bar(db, step)}<p class='help'>{E(intro)}</p><form method='post' action='/virgil/{step}'>"
    if step == "goal":                                    # 0.14.7
        cur = s["project"]["goal"]
        out += "<div>" + "".join(
            f"<label style='display:block;margin:6px 0;font-weight:normal'><input type='radio' name='goal' value='{E(g['id'])}'"
            f"{' checked' if g['id'] == cur else ''}> <b>{E(g['title'])}</b>" + (f" — <span class='k'>{E(g['text'])}</span>" if g["text"] else "") + "</label>"
            for g in s["goals"]) + "</div>"
        ticks = set(s["project"]["deliverables"])                      # 0.14.9: the ticks of Custom
        out += "<p class='help'>" + E(_("Custom: tick the documents (what they need is included by itself)")) + "</p><div>" + "".join(
            f"<label class='inline' style='display:inline-block;font-weight:normal;margin-right:12px'><input type='checkbox' name='deliv.{E(d['id'])}'"
            f"{' checked' if d['id'] in ticks else ''}> {E(d['title'])}</label>" for d in s["deliverables"]) + "</div>"
    elif step == "project":
        p = s["project"]
        out += f"<div {GRID}>" + _row(_("code"), f"<b>{E(p['code'])}</b>", _("given at the creation; it is in the names of the files"))
        out += _row(_("name"), _text("name", p["name"], 420)) + _row(_("client"), _text("client", p["client"], 420))
        out += _row(_("language of the documents"), _select("language", p["language"], [(x, x) for x in s["languages"]]))
        out += _row(_("revision"), _text("revision", p["revision"], 80)) + _row(_("start"), f"<input type='date' name='start' value='{E(p['start'])}'>", _("first day of the Gantt"))
        out += "</div>"
    elif step == "titleblock":
        d, tb = s["drawings"], s["drawings"]["title_block"]
        out += f"<div {GRID}>"
        out += _row(_("company (logo)"), _text("company", tb["company"], 140) + " " + _text("company_2", tb["company_2"], 200), _("two words: the first bold green, the second blue"))
        out += _row(_("contacts"), f"<textarea name='contacts' rows='3' style='max-width:520px'>{E(chr(10).join(x for x in tb['contacts'] if x))}</textarea>", _("three lines at most"))
        out += _row(_("legal owner"), _text("legal_owner", tb["legal_owner"], 420)) + _row(_("document status"), _text("doc_status", tb["doc_status"], 260))
        out += _row(_("owner note"), f"<textarea name='owner_note' rows='2' style='max-width:520px'>{E(tb['owner_note'])}</textarea>")
        out += _row(_("format of the sheets"), _select("sheet_format", d["sheet_format"], [(f, f) for f in s["formats"]]), _("A3 is the usual one; each sheet can have its own later"))
        out += "</div>"
    else:
        n = lambda sql: db.scalar(sql) or 0          # noqa: E731
        counts = {"units": n("SELECT COUNT(*) FROM unit"), "cases": n("SELECT COUNT(*) FROM operating_case"),
                  "states": n("SELECT COUNT(*) FROM plant_state WHERE code != '*'"),
                  "piping": n("SELECT COUNT(*) FROM pipe_class"), "team": n("SELECT COUNT(*) FROM project_user")}
        out += "<p>" + E(_("Where the rest is made:")) + "</p><ul>" + "".join(
            f"<li><a href='{link}'>{E(_(title))}</a> <span class='k'>{counts[key]}</span></li>" for key, title, link in vg.PAGES) + "</ul>"
        out += f"<p><button class='btn' name='go' value='finish'>{E(_('To the dashboard'))}</button></p></form>"
        return out
    return out + _buttons(step) + "</form>"


def params(step: str, form: dict) -> tuple[str, dict] | None:
    """(operation, parameters) of a step from its form; None: nothing to save."""
    if step == "goal":
        if not form.get("goal"):
            return None
        pv = {"goal": form["goal"]}
        if form["goal"] == "custom":
            pv["deliverables"] = [k[6:] for k in form if k.startswith("deliv.")]
        return "settings_set", {"values": {"project": pv}}
    if step == "project":
        return "settings_set", {"values": {"project": {k: form.get(k, "") for k in ("name", "client", "language", "revision", "start")}}}
    if step == "titleblock":
        tb = {k: form.get(k, "") for k in ("company", "company_2", "legal_owner", "doc_status", "owner_note")}
        tb["contacts"] = (form.get("contacts") or "").splitlines()
        return "settings_set", {"values": {"drawings": {"sheet_format": form.get("sheet_format", ""), "title_block": tb}}}
    return None


def next_box(db, root, files: dict, outputs: list) -> str:
    """The box on top of the tab Project: the next step, or (hidden) only the button that opens Virgil."""
    stt = vg.state(db.config)
    done = set(stt.get("done", []))
    setup = "/virgil/" + next((x for x in vg.STEP_IDS if x not in done), vg.STEP_IDS[0])
    if stt.get("hide_next"):
        return (f"<p><a class='btn sec' href='{setup}'>{E(_('Virgil'))}</a> "
                f"<form class='inline' method='post' action='/virgil/hide-next'><input type='hidden' name='on' value='0'>"
                f"<button class='btn sec'>{E(_('show the next step'))}</button></form></p>")
    nxt = vg.next_step(db, root, files, outputs)
    if not nxt:
        return ""
    if nxt.get("post"):
        act = f"<form class='inline' method='post' action='{E(nxt['post'])}'><input type='hidden' name='back' value='/'><button class='btn'>{E(_('Do it'))}</button></form>"
    else:
        act = f"<a class='btn' href='{E(nxt['link'])}'>{E(_('Go'))}</a>"
    return (f"<div class='banner' style='background:#eef6fb;border-color:#0369a3'><b>{E(_('Virgil — next step'))}:</b> {E(nxt['text'])} {act} "
            f"<a class='btn sec' href='{setup}'>{E(_('Setup'))}</a> "
            f"<form class='inline' method='post' action='/virgil/hide-next'><input type='hidden' name='on' value='1'>"
            f"<button class='btn sec' title='{E(_('the button Virgil stays'))}'>{E(_('hide'))}</button></form></div>")
