"""0.14.2 — the sheets of the P&ID through the operations: what is on each sheet, in which format; the parts of the typicals.
The tab Sheets of the dashboard uses the same operation (the rules are in pid/sheets.py, once)."""

from __future__ import annotations

import copy

from ..i18n import _
from ..pid import sheets as shm
from .core import OpError, op


@op("sheets", "read", "The sheets of the P&ID in their order: id, drawing number, format (A4…A0), title and what is drawn on each (an equipment, or a "
                      "part of an instance of a typical), and whether it fits its format — else the smallest format that does. Also the parts of "
                      "the typicals (format, drawing number, which role is on which part).", group="read")
def sheets(ws, p, preview):
    return {"data": shm.report(ws.db)}


@op("sheets_edit", "write", "Changes the sheets of the P&ID: moves equipment from sheet to sheet (to = a sheet id, its drawing number, or 'new'), "
                            "sets the format (A4, A3, A2, A1, A0), the title or the drawing number of a sheet, the order of the sheets, and the "
                            "parts of a typical (how many, their format, which role goes on which part). A sheet left with nothing on it is "
                            "removed. Nothing is drawn here: generate the P&ID afterwards (openpnid pid).", group="build",
    params={"moves": {"type": "array", "description": "[{equipment: id, part: n (instances of a typical drawn on more than one sheet), to: sheet id | drawing number | 'new'}]",
                      "items": {"type": "object"}},
            "sheets": {"type": "array", "description": "[{sheet: id | drawing number, format?: A4…A0, title?: text ('' = automatic), drawing_no?: text}]",
                       "items": {"type": "object"}},
            "order": {"type": "array", "description": "sheet ids or drawing numbers: these sheets first, in this order", "items": {"type": "string"}},
            "typicals": {"type": "array", "description": "[{typical: code, parts?: 1-9, formats?: [A3, A2…] per part, drawing_nos?: [...], roles?: {role: part}}]",
                         "items": {"type": "object"}}})
def sheets_edit(ws, p, preview):
    piping = ws.data("piping")
    model = copy.deepcopy(piping) if preview else piping
    try:
        changes = shm.apply_edits(ws.db, model, p.get("moves"), p.get("sheets"), p.get("order"), p.get("typicals"))
    except ValueError as e:
        raise OpError("refused", str(e.args[0] if e.args else e)) from None
    if not changes:
        return {"changes": [_("nothing to change")]}
    if preview:
        return {"changes": changes}
    model.setdefault("level", "PIPING")
    ws.save("piping", _("sheets of the P&ID"))
    ws.load("piping")
    return {"changes": changes, "data": {"sheets": [{"id": s["id"], "drawing_no": s["drawing_no"], "format": s["format"],
                                                     "blocks": s["blocks"]} for s in ws.data("piping").get("sheets", [])]}}


@op("sheet_relayout", "write", "0.15.83: Reposition — lays out a sheet of the P&ID (or a TYP page, typ-CODE) again from how its objects are connected: "
                               "every main line on a horizontal row from left to right with its valves, meters and taps at a pitch, vessels next to "
                               "their lines, instruments above their tap or beside their nozzle, controllers between what they read and move, the "
                               "connectors on the borders at the height of their line, routes round the symbols and off the texts. The answer counts "
                               "what overlaps before and after (the list of sheet_image) and, when the sheet is too small, the format that would do. The places drawn by hand on that sheet are lost (the "
                               "version before is kept in the history of the drawing); the other sheets, the notes and the instance blocks do not "
                               "change. On a sheet that has a layout, only when the user asks for it, preview first. Close the drawing in draw.io "
                               "first.", group="build",
    params={"sheet": {"type": "string", "description": "the sheet: its id (pid-30010), its drawing number or its name; a TYP page: typ-CODE"}},
    required=("sheet",))
def sheet_relayout(ws, p, preview):
    from ..pid import reposition
    from ..pid.pid_drawio import PIDRenderer
    from .core import LOAD_ORDER
    plan = shm.Plan(ws.db)
    pid = reposition.resolve(plan, p["sheet"])
    if pid is None:
        raise OpError("unknown_sheet", _("no sheet '{sheet}' — the sheets: {list}").format(
            sheet=p["sheet"], list=", ".join(f"{s['id']} ({s.get('drawing_no') or ''})" for s in plan.sheets)))
    code = ws.db.scalar("SELECT code FROM project")
    target = ws.root / ws.db.config["paths"].get("pid", "03_schematics/pid") / f"{code}-PID-001.drawio"
    r = PIDRenderer(ws.db)
    r.legend = r.line_list = False
    r.auto_layout_new = False
    r.relayout_pages = {pid}
    try:
        r.dry_run(target)                             # 0.17.3: the drawing as Reposition would make it, nothing written
    except ValueError as e:
        raise OpError("generate_failed", str(e)) from None
    rep = r.relayout_report.get(pid) or {"moved": 0, "fits": True}
    summary = _("{sheet}: {moved} object(s) placed from the topology ({nodes} nodes, {edges} lines between them); what overlaps {before}{after}; {fits}").format(
        sheet=pid, moved=rep["moved"], nodes=rep.get("nodes", 0), edges=rep.get("edges", 0),
        before="" if rep.get("overlaps_before") is None else f"{rep['overlaps_before']} → ", after=rep.get("overlaps_after", 0),
        fits=_("it fits its format") if rep["fits"] else reposition.proposal(rep))
    data = {"sheet": pid, "moved": rep["moved"], "fits": rep["fits"], "outside": rep.get("outside", 0), "needs": rep.get("needs"),
            "overlaps_before": rep.get("overlaps_before"), "overlaps_after": rep.get("overlaps_after", 0), "no_way": rep.get("no_way") or []}
    warn = [_("close the drawing in draw.io before: an open draw.io keeps its old copy and saves it over the new one")]
    if preview:
        return {"changes": [summary], "data": data, "warnings": warn}
    from ..webui import actions
    todo = [k for k in LOAD_ORDER if k in ws.models.files and ws.models.files[k].path.exists()
            and ws.db.changed_since_load({"bal": "BAL", "ctrl": "CTRL"}.get(k, k.upper()), ws.models.files[k].path)]
    if todo:
        ws.load(*todo, partial_ok=True)
    paths = {k: str(mf.path.relative_to(ws.root).as_posix()) for k, mf in ws.models.files.items()}
    db = ws.db
    ws.close()
    rc, text, _secs = actions.run(db, ["pid", "--relayout", pid], paths)
    ws.open()
    lines = [x for x in (text or "").splitlines() if x.strip()]
    if rc != 0:
        raise OpError("generate_failed", _("the P&ID was not written:\n{output}").format(output="\n".join(lines[-12:])), {"output": lines})
    return {"changes": [summary], "data": dict(data, output=lines[-20:]), "warnings": warn}
