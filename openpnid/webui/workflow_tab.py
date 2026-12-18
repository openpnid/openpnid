"""0.14.7 — the tab Workflow of the dashboard: the map of the phases of the project (an SVG drawn here: blocks, arrows, % and what
is open), the steps of the phase you click, for the whole project or one unit, and the goal of the project (what is outside it is
drawn faded). Data from openpnid/workflow.py (the operation 'workflow' returns the same); a person's decisions on a step go
through the operation workflow_mark."""

from __future__ import annotations

import csv
import html
import io
from urllib.parse import quote

from .. import workflow as wf
from ..i18n import _
from .settings_tab import tabs

E = html.escape
BOX_W, BOX_H, GAP_X, GAP_Y, PAD = 150, 82, 34, 26, 12
COLOURS = {"done": "#18a303", "doing": "#e08a00", "todo": "#9aa5ad", "blocked": "#c3cbd1", "stale": "#c0392b", "not_needed": "#d5dadd",
           "out_of_scope": "#d5dadd", "unknown": "#c3cbd1", "unavailable": "#c3cbd1"}


def state_label(state: str, started: bool = False) -> str:
    if state == "out_of_scope":
        return _("outside the goal · started") if started else _("outside the goal")
    return {"done": _("done"), "doing": _("in progress"), "todo": _("to do"), "blocked": _("blocked"), "stale": _("to be redone"),
            "not_needed": _("not needed"), "unknown": _("cannot be told"), "unavailable": _("after 1.0")}.get(state, state)


def data_label(name: str) -> str:
    """0.14.8: a dataset of the fingerprints, in words."""
    return {"units": _("cells and units"), "cases": _("operating cases"), "states": _("plant states"), "piping_setup": _("pipe classes and services"),
            "team": _("team"), "bfd_streams": _("BFD streams"), "equipment": _("equipment"), "pfd_streams": _("PFD streams"),
            "stream_values": _("stream values"), "utilities": _("utility consumptions"), "items": _("tagged items"),
            "item_attrs": _("attributes of the items"), "nozzles": _("nozzles"), "connections": _("lines, mounting, signals and power"),
            "line_data": _("data of the lines"), "control": _("setpoints, alarms, thresholds, interlocks, loops"),
            "motors": _("motors and drives")}.get(name, name)


def completed_text(c: dict) -> str:
    who = _("completed by {who} on {when}").format(who=c.get("by") or _("someone"), when=(c.get("at") or "")[:10])
    if c.get("rev"):
        who += " · " + _("REV {rev}").format(rev=c["rev"])
    if c.get("changed"):
        return _("completed · changed") + " — " + _("changed since: {list}").format(list=", ".join(data_label(d) for d in c["changed"])) + f" ({who})"
    return who


def _complete_form(kind: str, ident: str, what: str, label: str, unit: str, back: str, primary: bool = False) -> str:
    u = f"<input type='hidden' name='unit' value='{E(unit)}'>" if unit else ""
    return (f"<form class='inline' method='post' action='/workflow/complete'><input type='hidden' name='kind' value='{kind}'>"
            f"<input type='hidden' name='id' value='{E(ident)}'><input type='hidden' name='what' value='{what}'>{u}"
            f"<input type='hidden' name='back' value='{E(back)}'><button class='btn{'' if primary else ' sec'}' style='padding:1px 8px'>{E(label)}</button></form>")


def completed_buttons(kind: str, ident: str, c: dict | None, unit: str, back: str) -> str:
    if not c:
        return _complete_form(kind, ident, "complete", _("Mark as completed"), unit, back)
    out = ""
    if c.get("changed"):
        out += _complete_form(kind, ident, "reviewed", _("Reviewed, still valid"), unit, back, primary=True) + " "
    return out + _complete_form(kind, ident, "reopen", _("Reopen"), unit, back)


def engine(db, root, files: dict, outputs: list | None = None) -> wf.Workflow:
    return wf.Workflow(db, root, {k: mf.path for k, mf in files.items()}, outputs)


# ------------------------------------------------------------------------------------------------------------ the map
def layout(phases: list[dict]) -> dict:
    """{phase id: (column, row)}: the column from the arrows (longest path from the start), the row from the catalog (row 0 the
    main chain, 1 below it); two phases on the same place: the second goes one row down."""
    by_id = {p["id"]: p for p in phases}
    col: dict = {}

    def depth(pid, seen=()):
        if pid in col:
            return col[pid]
        if pid in seen:
            return 0
        after = [a for a in by_id[pid].get("after", []) if a in by_id]
        col[pid] = 1 + max((depth(a, seen + (pid,)) for a in after), default=-1)
        return col[pid]
    for p in phases:
        depth(p["id"])
    taken, out = set(), {}
    for p in phases:
        c, r = col[p["id"]], int(p.get("row") or 0)
        while (c, r) in taken:
            r += 1
        taken.add((c, r))
        out[p["id"]] = (c, r)
    return out


def svg(report: dict, link: bool = True) -> str:
    """The map of the phases as an SVG: one block per phase (title, bar, state, what is open), the arrows of the order, a mark on
    the phase of the next step. `link`: each block opens its steps (the tab); False for the exported file."""
    phases = report["phases"]
    pos = layout(phases)
    unit = report.get("unit") or ""
    nxt = (report.get("next") or {}).get("phase") or ""
    cols = 1 + max((c for c, _r in pos.values()), default=0)
    rows = 1 + max((r for _c, r in pos.values()), default=0)
    width, height = PAD * 2 + cols * BOX_W + (cols - 1) * GAP_X, PAD * 2 + rows * BOX_H + (rows - 1) * GAP_Y + 14

    def xy(pid):
        c, r = pos[pid]
        return PAD + c * (BOX_W + GAP_X), PAD + 14 + r * (BOX_H + GAP_Y)
    out = [f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {width} {height}' width='{width}' height='{height}' "
           "font-family='Liberation Sans, Arial, sans-serif' role='img'>",
           "<defs><marker id='wfa' viewBox='0 0 8 8' refX='7' refY='4' markerWidth='7' markerHeight='7' orient='auto'>"
           "<path d='M0,0 L8,4 L0,8 z' fill='#8a959c'/></marker></defs>"]
    state_of = {p["id"]: p["state"] for p in phases}
    for p in phases:                                      # arrows first, under the blocks
        x2, y2 = xy(p["id"])
        for a in p.get("after", []):
            if a not in pos:
                continue
            x1, y1 = xy(a)
            sx, sy, ex, ey = x1 + BOX_W, y1 + BOX_H / 2, x2, y2 + BOX_H / 2
            mid = sx + GAP_X / 2
            faded = state_of.get(a) == "out_of_scope" or state_of.get(p["id"]) == "out_of_scope"
            colour = "#c0392b" if state_of.get(a) == "stale" and state_of.get(p["id"]) in ("done", "stale") else "#8a959c"
            if ex <= sx:                                  # same column (a phase drawn below its parent): down the left side
                d = f"M{x1 + 20},{y1 + BOX_H} V{y2}"
            else:
                d = f"M{sx},{sy} H{mid} V{ey} H{ex - 2}"
            op = " opacity='0.35'" if faded else ""
            out.append(f"<path d='{d}' fill='none' stroke='{colour}' stroke-width='1.3' marker-end='url(#wfa)'{op}/>")
    for p in phases:
        x, y = xy(p["id"])
        st, colour = p["state"], COLOURS.get(p["state"], "#9aa5ad")
        faded = st in ("out_of_scope", "not_needed", "unavailable")
        dash = " stroke-dasharray='5 3'" if st in ("blocked", "out_of_scope", "unavailable") else ""
        op = " opacity='0.5'" if faded else ""
        g = [f"<g{op}>",
             f"<rect x='{x}' y='{y}' width='{BOX_W}' height='{BOX_H}' rx='6' fill='#ffffff' stroke='{colour}' stroke-width='2'{dash}/>",
             f"<rect x='{x}' y='{y}' width='6' height='{BOX_H}' rx='3' fill='{colour}'/>",
             f"<text x='{x + 14}' y='{y + 20}' font-size='12' font-weight='bold' fill='#1a1a1a'>{E(p['title'])}</text>"]
        if p["pct"] is not None and st not in ("out_of_scope", "not_needed"):
            w = round((BOX_W - 28) * p["pct"] / 100)
            g.append(f"<rect x='{x + 14}' y='{y + 30}' width='{BOX_W - 28}' height='7' rx='3' fill='#e3eef5'/>"
                     f"<rect x='{x + 14}' y='{y + 30}' width='{w}' height='7' rx='3' fill='{colour}'/>"
                     f"<text x='{x + BOX_W - 14}' y='{y + 52}' font-size='11' text-anchor='end' fill='#1a1a1a'>{p['pct']} %</text>")
        g.append(f"<text x='{x + 14}' y='{y + 52}' font-size='10' fill='#555555'>{E(state_label(st, p.get('started')))}</text>")
        c = p.get("completed")
        if c:                                              # 0.14.8: completed (green) or completed · changed (red)
            bad = bool(c.get("changed"))
            g.append(f"<text x='{x + BOX_W - 8}' y='{y + 18}' font-size='10' text-anchor='end' font-weight='bold' fill='{'#c0392b' if bad else '#18a303'}'>"
                     f"{E(_('changed') if bad else '✓')}</text>")
        if p["open"] and st not in ("out_of_scope", "not_needed"):
            g.append(f"<text x='{x + 14}' y='{y + 70}' font-size='10' fill='#555555'>{E(_('{n} open').format(n=p['open']))}</text>")
        g.append("</g>")
        if p["id"] == nxt:                                 # you are here: the phase of the next step
            g.append(f"<text x='{x + BOX_W - 8}' y='{y - 4}' font-size='10' text-anchor='end' fill='#0369a3' font-weight='bold'>▼ {E(_('next step'))}</text>")
        body = "".join(g)
        if link:
            href = f"/workflow?phase={quote(p['id'])}" + (f"&amp;unit={quote(unit)}" if unit else "") + "#steps"
            body = f"<a href='{href}'><title>{E(p['title'])}: {E(state_label(st, p.get('started')))}</title>{body}</a>"
        out.append(body)
    out.append("</svg>")
    return "".join(out)


# ------------------------------------------------------------------------------------------------------------ the page
def _chip(state: str, started: bool = False) -> str:
    colour = COLOURS.get(state, "#9aa5ad")
    return (f"<span style='display:inline-block;border:1px solid {colour};border-left:6px solid {colour};border-radius:4px;padding:0 6px;"
            f"font-size:12px;white-space:nowrap'>{E(state_label(state, started))}</span>")


def _mark_form(step: dict, unit: str, what: str, label: str) -> str:
    u = f"<input type='hidden' name='unit' value='{E(unit)}'>" if unit and step["scope"] == "unit" else ""
    return (f"<form class='inline' method='post' action='/workflow/mark'><input type='hidden' name='step' value='{E(step['id'])}'>{u}"
            f"<input type='hidden' name='what' value='{what}'><input type='hidden' name='back' value='{E(step['phase'])}'>"
            f"<button class='btn sec' style='padding:1px 8px'>{E(label)}</button></form>")


def steps_table(phase: dict, unit: str, nxt: str) -> str:
    rows = []
    for s in phase["steps"]:
        measure = "" if s["manual"] else (f"{s['done']} / {s['total']}" if s["total"] else _("nothing to count yet"))
        notes = []
        if s["project_wide"]:
            notes.append(_("project-wide"))
        if s["blocked_by"]:
            notes.append(_("needs: {list}").format(list=", ".join(s["blocked_by"])))
        if s["sample"] and s["state"] not in ("done", "not_needed"):
            notes.append(_("e.g. {list}").format(list=", ".join(s["sample"][:5])))
        if s.get("stale_data"):
            notes.append(_("the data of {phases} changed since it was done").format(phases=", ".join(s["stale_data"])))
        elif s.get("hint") and s["state"] not in ("done", "not_needed", "out_of_scope"):
            notes.append(s["hint"])
        if s.get("decided"):
            d = s["decided"]
            notes.append(_("{who}, {when}").format(who=d.get("by") or _("someone"), when=(d.get("at") or "")[:16].replace("T", " "))
                         + (f" — {d['note']}" if d.get("note") else ""))
        acts = []
        if s["link"] and s["state"] not in ("not_needed", "out_of_scope"):
            acts.append(f"<a class='btn sec' style='padding:1px 8px' href='{E(s['link'])}'>{E(_('Go'))}</a>")
        if s["manual"] and s["state"] != "not_needed":
            acts.append(_mark_form(s, unit, "undone" if s["state"] == "done" else "done", _("Not done") if s["state"] == "done" else _("Mark as done")))
        if s.get("stale_data"):
            acts.append(_mark_form(s, unit, "reviewed", _("Reviewed, still valid")))
        if s["state"] == "not_needed":
            acts.append(_mark_form(s, unit, "needed", _("Needed again")))
        elif s["state"] == "out_of_scope":
            acts.append(f"<a class='btn sec' style='padding:1px 8px' href='/settings#goal'>{E(_('Change the goal'))}</a>")
        else:
            acts.append(_mark_form(s, unit, "not_needed", _("Not needed in this project")))
        here = " <b style='color:#0369a3'>▶</b>" if s["id"] == nxt else ""
        rows.append(f"<tr><td>{_chip(s['state'], s.get('started'))}</td><td><b>{E(s['title'])}</b>{here}</td><td class='k'>{E(measure)}</td>"
                    f"<td class='k'>{E(' · '.join(notes))}</td><td>{' '.join(acts)}</td></tr>")
    head = f"<tr><th>{E(_('state'))}</th><th>{E(_('step'))}</th><th>{E(_('done'))}</th><th>{E(_('notes'))}</th><th></th></tr>"
    return f"<table class='nodt'><thead>{head}</thead><tbody>{''.join(rows)}</tbody></table>"


# ------------------------------------------------------------------------------------------------------------ the matrix (0.14.9)
def matrix_data(eng: wf.Workflow, sort: str = "code", only_open: bool = False) -> dict:
    """Units × phases: {cols: [phase], rows: [{unit, name, cell, cells: {phase: {pct, state, completed}}, total}], totals: {phase: pct}}.
    The columns are the phases measured per unit; a cell names the steps open in that unit."""
    cols = [pid for pid in eng.phases if pid != "model3d" and any(s["scope"] == "unit" for s in eng.cat["steps"] if s["phase"] == pid)]
    rows = []
    for u in eng.ctx.units:
        cells = {}
        for pid in cols:
            ph = eng.phase(pid, u["unit"])
            open_ = [s["title"] for s in ph["steps"] if not s["project_wide"] and s["state"] in ("todo", "doing", "blocked", "stale")]
            cells[pid] = {"pct": ph["pct"], "state": ph["state"], "completed": ph.get("completed"), "open": open_}
        pcts = [c["pct"] for c in cells.values() if c["pct"] is not None and c["state"] not in ("out_of_scope", "not_needed")]
        total = round(sum(pcts) / len(pcts)) if pcts else None
        if only_open and all(c["state"] in ("done", "not_needed", "out_of_scope", "unknown") for c in cells.values()):
            continue
        rows.append({"unit": u["unit"], "name": u.get("name") or "", "cell": u["unit"][:2], "cells": cells, "total": total})
    if sort == "behind":
        rows.sort(key=lambda r: (r["total"] if r["total"] is not None else 101, r["unit"]))
    totals = {pid: eng.phase(pid, None)["pct"] for pid in cols}
    eng.save_fingerprints()
    return {"cols": cols, "titles": {pid: eng.phase_title(pid) for pid in cols}, "rows": rows, "totals": totals}


def matrix_html(m: dict, sort: str, only_open: bool) -> str:
    def cell(pid, c, unit):
        colour = COLOURS.get(c["state"], "#9aa5ad")
        text = f"{c['pct']} %" if c["pct"] is not None and c["state"] not in ("out_of_scope", "not_needed") else state_label(c["state"])
        mark = ""
        if c.get("completed"):
            mark = " <b style='color:#c0392b'>!</b>" if c["completed"].get("changed") else " <b style='color:#18a303'>✓</b>"
        tip = E("; ".join(c["open"][:6]) or state_label(c["state"]))
        faded = " opacity:.45;" if c["state"] in ("out_of_scope", "not_needed") else ""
        return (f"<td style='border-left:5px solid {colour};{faded}' title='{tip}'><a href='/workflow?phase={quote(pid)}&amp;unit={quote(unit)}#steps'>"
                f"{E(text)}</a>{mark}</td>")
    head = "<tr><th>" + E(_("unit")) + "</th>" + "".join(f"<th>{E(m['titles'][p])}</th>" for p in m["cols"]) + f"<th>{E(_('total'))}</th></tr>"
    body, cell_now = [], None
    for r in m["rows"]:
        if sort != "behind" and r["cell"] != cell_now:
            cell_now = r["cell"]
            body.append(f"<tr><td colspan='{len(m['cols']) + 2}' class='k'><b>{E(_('cell {cell}').format(cell=cell_now))}</b></td></tr>")
        body.append(f"<tr><td><a href='/workflow?unit={quote(r['unit'])}'><b>{E(r['unit'])}</b></a> {E(r['name'])}</td>"
                    + "".join(cell(p, r["cells"][p], r["unit"]) for p in m["cols"])
                    + f"<td class='k'><b>{'' if r['total'] is None else str(r['total']) + ' %'}</b></td></tr>")
    body.append("<tr><td class='k'><b>" + E(_("whole project")) + "</b></td>"
                + "".join(f"<td class='k'>{'' if m['totals'][p] is None else str(m['totals'][p]) + ' %'}</td>" for p in m["cols"]) + "<td></td></tr>")
    links = (f"<a class='btn{' sec' if sort == 'behind' else ''}' style='padding:1px 8px' href='/workflow?view=matrix{'&amp;open=1' if only_open else ''}'>{E(_('by code'))}</a> "
             f"<a class='btn{' sec' if sort != 'behind' else ''}' style='padding:1px 8px' href='/workflow?view=matrix&amp;sort=behind{'&amp;open=1' if only_open else ''}'>{E(_('furthest behind first'))}</a> "
             f"<a class='btn sec' style='padding:1px 8px' href='/workflow?view=matrix{'&amp;sort=behind' if sort == 'behind' else ''}{'' if only_open else '&amp;open=1'}'>"
             f"{E(_('all units') if only_open else _('only units with something open'))}</a> "
             f"<a class='btn sec' style='padding:1px 8px' href='/workflow.csv?view=matrix'>{E(_('Export the matrix (CSV)'))}</a>")
    return (f"<p>{links}</p><table class='nodt'><thead>{head}</thead><tbody>{''.join(body)}</tbody></table>"
            "<p class='help'>" + E(_("Click a cell for the steps of that phase in that unit; ✓ completed, ! completed · changed; hover a cell to read what is open.")) + "</p>")


def matrix_csv(eng: wf.Workflow) -> bytes:
    m = matrix_data(eng)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([_("unit"), _("name")] + [m["titles"][p] for p in m["cols"]] + [_("total")])
    for r in m["rows"]:
        w.writerow([r["unit"], r["name"]] + [("" if r["cells"][p]["pct"] is None else r["cells"][p]["pct"]) for p in m["cols"]] + ["" if r["total"] is None else r["total"]])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def documents_table(rep: dict, unit: str) -> str:
    rows = []
    for d in rep.get("documents", []):
        c = d.get("completed")
        state = completed_text(c) if c else _("not marked completed")
        colour = "#c0392b" if c and c.get("changed") else ("#18a303" if c else "#9aa5ad")
        faded = " style='opacity:.5'" if d.get("outside") and not c else ""
        rows.append(f"<tr{faded}><td><b>{E(d['title'])}</b></td><td class='k'>{E(', '.join(data_label(x) for x in d['data']))}</td>"
                    f"<td><span style='border-left:6px solid {colour};padding-left:6px'>{E(state)}</span></td>"
                    f"<td>{completed_buttons('document', d['id'], c, unit, 'documents')}</td></tr>")
    head = f"<tr><th>{E(_('document'))}</th><th>{E(_('made of'))}</th><th>{E(_('state'))}</th><th></th></tr>"
    return (f"<h2 id='documents'>{E(_('Documents'))}</h2><p class='help'>"
            + E(_("A list or a drawing marked completed keeps a fingerprint of the data it is made of: when they change it shows completed · "
                  "changed and what changed. Nothing is blocked: Reviewed, still valid takes a new fingerprint, Reopen drops the mark.")) + "</p>"
            f"<table class='nodt'><thead>{head}</thead><tbody>{''.join(rows)}</tbody></table>")


def rev_box(rev: str) -> str:
    """0.14.8: after a completed — the next revision of the documents, to issue in one click (tab Settings › revision)."""
    if not rev:
        return ""
    return (f"<div class='box' style='border:1px solid #0369a3;border-radius:6px;padding:6px 10px;margin:8px 0'>"
            + E(_("Completed. Issue the documents as revision {rev}?").format(rev=rev))
            + f" <form class='inline' method='post' action='/settings/save'><input type='hidden' name='project.revision' value='{E(rev)}'>"
            f"<button class='btn' style='padding:1px 8px'>{E(_('Issue REV {rev}').format(rev=rev))}</button></form> "
            f"<a class='btn sec' style='padding:1px 8px' href='/workflow'>{E(_('Not now'))}</a></div>")


def page(db, root, files: dict, outputs: list | None, unit: str = "", phase: str = "", rev: str = "", view: str = "map",
         sort: str = "code", only_open: bool = False) -> str:
    out = tabs("workflow")
    try:
        eng = engine(db, root, files, outputs)
        rep = eng.report(unit or None)
    except (wf.CatalogError, ValueError) as e:
        return out + f"<p class='err'>{E(str(e))}</p>"
    goal = rep["goal"]
    out += rev_box(rev)
    out += (f"<p><b>{E(_('Goal of the project'))}:</b> {E(goal['title'])}" + (f" — <span class='k'>{E(goal['text'])}</span>" if goal["text"] else "")
            + f" <a class='btn sec' style='padding:1px 8px' href='/settings#goal'>{E(_('change'))}</a></p>")
    if goal["out"]:
        out += "<p class='help'>" + E(_("What is outside the goal is drawn faded: it is not measured into the %, not proposed as the next step and not "
                                        "checked; its data stays, and widening the goal brings it back.")) + "</p>"
    opts = [("", _("Whole project"))] + [(u["unit"], f"{u['unit']} {u.get('name') or ''}".strip()) for u in rep["units"]]
    sel = "".join(f"<option value='{E(v)}'{' selected' if v == unit else ''}>{E(t)}</option>" for v, t in opts)
    exp = f"?unit={quote(unit)}" if unit else ""
    out += (f"<form method='get' action='/workflow' class='inline'><select name='unit' onchange='this.form.submit()'>{sel}</select>"
            + (f"<input type='hidden' name='phase' value='{E(phase)}'>" if phase else "") + "</form> "
            f"<a class='btn sec' href='/workflow.svg{exp}'>{E(_('Export the map (SVG)'))}</a> "
            f"<a class='btn sec' href='/workflow.csv{exp}'>{E(_('Export the steps (CSV)'))}</a>")
    nxt = rep.get("next") or {}
    if nxt.get("text"):
        target = nxt.get("link") or "/"
        out += f"<p><b>{E(_('Next step'))}:</b> <a href='{E(target)}'>{E(nxt['text'])}</a></p>" if not nxt.get("post") else \
            f"<p><b>{E(_('Next step'))}:</b> {E(nxt['text'])}</p>"
    out += (f"<p class='tabs'><a class='btn{'' if view != 'matrix' else ' sec'}' href='/workflow{exp}'>{E(_('Map'))}</a> "
            f"<a class='btn{'' if view == 'matrix' else ' sec'}' href='/workflow?view=matrix'>{E(_('Matrix units × phases'))}</a></p>")
    if view == "matrix":                                   # 0.14.9
        return out + matrix_html(matrix_data(eng, sort, only_open), sort, only_open) + documents_table(rep, unit)
    out += f"<div style='overflow-x:auto;margin:8px 0'>{svg(rep)}</div>"
    out += "<p class='help'>" + E(_("Click a phase to see its steps. Green done, amber in progress, grey to do (dashed: blocked by a step before it), "
                                    "red to be redone (older than the models), faded: not needed or outside the goal.")) + "</p>"
    chosen = next((p for p in rep["phases"] if p["id"] == phase), None)
    if chosen is None:
        chosen = next((p for p in rep["phases"] if p["id"] == nxt.get("phase")), None)
    if chosen:
        out += (f"<h2 id='steps'>{E(chosen['title'])} {_chip(chosen['state'], chosen.get('started'))}"
                + (f" <span class='k'>{chosen['pct']} %</span>" if chosen["pct"] is not None and chosen["state"] not in ("out_of_scope",) else "")
                + (f" <span class='k'>— {E(unit)}</span>" if unit else "") + "</h2>")
        if chosen["state"] == "unavailable":
            out += "<p>" + E(_("Not available yet: it comes after the 1.0.")) + "</p>"
        else:
            c = chosen.get("completed")
            if chosen.get("state") != "out_of_scope" or c:
                out += (f"<p>{E(completed_text(c)) if c else ''} "
                        f"{completed_buttons('phase', chosen['id'], c, unit, chosen['id'])}</p>")
            out += steps_table(chosen, unit, nxt.get("step") or "")
    out += documents_table(rep, unit)
    return out


def csv_bytes(db, root, files: dict, outputs: list | None, unit: str = "") -> bytes:
    rep = engine(db, root, files, outputs).report(unit or None)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([_("phase"), _("step"), _("id"), _("state"), _("done"), _("total"), _("unit"), _("for example")])
    for p in rep["phases"]:
        for s in p["steps"]:
            w.writerow([p["title"], s["title"], s["id"], state_label(s["state"], s.get("started")), s["done"], s["total"],
                        unit if s["scope"] == "unit" else "", ", ".join(s["sample"][:8])])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def svg_bytes(db, root, files: dict, outputs: list | None, unit: str = "") -> bytes:
    rep = engine(db, root, files, outputs).report(unit or None)
    return ("<?xml version='1.0' encoding='UTF-8'?>\n" + svg(rep, link=False)).encode("utf-8")


def goal_confirm(form: dict, impact: list[dict], goal_title: str) -> str:
    """0.14.7: the page that asks to confirm a narrower goal when the steps it leaves out already have data."""
    rows = "".join(f"<li><b>{E(i['title'])}</b>: {i['done']} / {i['total']}</li>" for i in impact)
    hidden = "".join(f"<input type='hidden' name='{E(k)}' value='{E(v)}'>" for k, v in form.items() if k != "confirm_goal")
    return (f"<h2>{E(_('Change the goal to: {goal}').format(goal=goal_title))}</h2>"
            "<p>" + E(_("These steps come out of the goal and already have data. The data stays, but it will no longer be measured, proposed nor checked:")) + "</p>"
            f"<ul>{rows}</ul><form method='post' action='/settings/save'>{hidden}<input type='hidden' name='confirm_goal' value='1'>"
            f"<button class='btn'>{E(_('OK, change the goal'))}</button> <a class='btn sec' href='/settings'>{E(_('Cancel'))}</a></form>")
