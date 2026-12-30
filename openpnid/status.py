"""0.14.4 — where the project stands, as data: statistics, progress, alerts, what is missing, the review of the P&ID.
The tab Status of the dashboard shows it; the operation 'status' returns it (an AI starts there). Nothing is changed."""

from __future__ import annotations

from pathlib import Path

from .i18n import _, N_

STATS = (            # label, query, link (the counters of the dashboard)
    (N_("units"), "SELECT COUNT(*) FROM unit", "/view/v_unit"),
    (N_("equipment"), "SELECT COUNT(*) FROM equipment WHERE status='active'", "/view/v_equipment"),
    (N_("tagged items"), "SELECT COUNT(*) FROM sub_equipment WHERE status='active'", "/view/v_sub_equipment"),
    (N_("typicals"), "SELECT COUNT(*) FROM typical", "/view/v_typical"),
    (N_("BFD streams"), "SELECT COUNT(*) FROM stream WHERE level='BFD'", "/view/v_stream"),
    (N_("PFD streams"), "SELECT COUNT(*) FROM stream WHERE level='PFD'", "/view/v_stream"),
    (N_("operating cases"), "SELECT COUNT(*) FROM operating_case", "/balance"),
    (N_("stream values"), "SELECT COUNT(*) FROM stream_value", "/view/v_stream_value"),
    (N_("plant states"), "SELECT COUNT(*) FROM plant_state", "/model/ctrl"),
    (N_("setpoints"), "SELECT COUNT(*) FROM setpoint", "/view/v_setpoint"),
    (N_("alarms"), "SELECT COUNT(*) FROM alarm", "/view/v_alarm"),
    (N_("thresholds"), "SELECT COUNT(*) FROM threshold", "/view/v_threshold"),
    (N_("control loops"), "SELECT COUNT(*) FROM control_loop", "/view/v_loop"),
    (N_("interlocks"), "SELECT COUNT(*) FROM interlock", "/view/v_interlock"),
    (N_("lines"), "SELECT COUNT(*) FROM line WHERE status='active'", "/view/v_line_list"),
    (N_("sheets of the P&ID"), "SELECT COUNT(*) FROM pid_sheet", "/sheets"),
    (N_("users"), "SELECT COUNT(*) FROM project_user", "/view/v_user"),
)
LEVELS = ("bfd", "pfd", "bal", "ctrl", "piping", "team")
LEVEL_OF = {"bfd": "BFD", "pfd": "PFD", "bal": "BAL", "ctrl": "CTRL", "team": "TEAM", "piping": "PIPING"}


def _n(db, sql: str, args=()) -> int:
    try:
        return int(db.scalar(sql, args) or 0)
    except Exception:          # noqa: BLE001 — a table of a newer schema not there yet: nothing to count
        return 0


def stats(db) -> list[dict]:
    return [{"label": _(label), "n": _n(db, q), "link": link} for label, q, link in STATS]


def progress(db) -> list[dict]:
    """How far the project is, measure by measure: {label, done, total, link}."""
    from .ops import connections as cn
    orphans = cn.orphans(db)
    noz_total = _n(db, "SELECT COUNT(*) FROM component co JOIN sub_equipment se ON se.id = co.sub_equipment_id JOIN equipment e ON e.id = se.equipment_id "
                       "WHERE co.kind = 'nozzle' AND co.direction IN ('in', 'out') AND se.status = 'active' AND e.status = 'active' "
                       "AND se.class_code NOT IN (%s)" % (",".join("?" * len(db.catalog.get("inline_classes", []))) or "''"),
                   tuple(db.catalog.get("inline_classes", [])))
    noz_open = sum(1 for o in orphans if o["kind"] == "nozzle")
    sig_total = _n(db, "SELECT COUNT(*) FROM component co JOIN sub_equipment se ON se.id = co.sub_equipment_id JOIN equipment e ON e.id = se.equipment_id "
                       "WHERE co.kind IN ('signal', 'electrical') AND co.direction IN ('in', 'out', 'bidir') AND se.status = 'active' AND e.status = 'active'")
    sig_open = _n(db, "SELECT COUNT(*) FROM v_component_unconnected")
    lines = _n(db, "SELECT COUNT(*) FROM line WHERE status = 'active'")
    lines_missing = _n(db, "SELECT COUNT(*) FROM v_line_missing")
    attrs = _n(db, "SELECT COUNT(*) FROM attr a JOIN sub_equipment se ON se.id = a.owner_id WHERE a.owner_kind = 'sub_equipment' AND se.status = 'active'")
    confirmed = _n(db, "SELECT COUNT(*) FROM attr a JOIN sub_equipment se ON se.id = a.owner_id WHERE a.owner_kind = 'sub_equipment' AND se.status = 'active' "
                       "AND a.status = 'confirmed'")
    to_mount = _n(db, "SELECT COUNT(*) FROM v_unmounted")
    mountable = to_mount + _n(db, "SELECT COUNT(*) FROM v_mounted")
    out = [
        {"label": _("nozzles joined to a line"), "done": noz_total - noz_open, "total": noz_total, "link": "/connections", "step": "nozzles_on_line"},
        {"label": _("signals and power wired"), "done": sig_total - sig_open, "total": sig_total, "link": "/connections", "step": "signals_wired"},
        {"label": _("lines with service, class, DN and design conditions"), "done": lines - lines_missing, "total": lines, "link": "/view/v_line_missing",
         "step": "line_data"},
        {"label": _("instruments and caps mounted"), "done": mountable - to_mount, "total": mountable, "link": "/view/v_unmounted", "step": "items_mounted"},
        {"label": _("attribute values confirmed"), "done": confirmed, "total": attrs, "link": "/view/v_attr", "step": "values_validated"},
    ]
    return out


def missing(db) -> list[dict]:
    """What is still to do, each with the page where it is done: {what, n, link, sample: [...]}."""
    from .ops import connections as cn
    orphans = cn.orphans(db)
    out = []

    def add(what, rows, link, sample, step=""):
        if rows:
            out.append({"what": what, "n": len(rows), "link": link, "sample": sample[:6], "step": step})
    noz = [o for o in orphans if o["kind"] == "nozzle"]
    add(_("nozzles without a line"), noz, "/connections", [o["ref"] for o in noz], "nozzles_on_line")
    inl = [o for o in orphans if o["kind"] == "inline"]
    add(_("in-line objects (valves, in-line instruments) on no line"), inl, "/connections", [o["ref"] for o in inl], "inline_on_line")
    sig = [o for o in orphans if o["kind"] in ("signal", "electrical")]
    add(_("signals and power not wired"), sig, "/connections", [o["ref"] for o in sig], "signals_wired")
    term = [o for o in orphans if o["kind"] == "terminal"]
    add(_("battery limits without a line"), term, "/connections", [o["ref"] for o in term], "battery_limits")
    rows = db.rows("SELECT line, missing FROM v_line_missing")
    add(_("lines without service, class, DN or design conditions"), rows, "/view/v_line_missing", [f"{r['line']}: {r['missing']}" for r in rows], "line_data")
    rows = db.rows("SELECT tag15p FROM v_unmounted")
    add(_("instruments and caps on nothing"), rows, "/view/v_unmounted", [r["tag15p"] for r in rows], "items_mounted")
    rows = db.rows("SELECT DISTINCT t.tag15p FROM attr a JOIN sub_equipment se ON se.id = a.owner_id JOIN v_tag t ON t.sub_equipment_id = se.id "
                   "WHERE a.owner_kind = 'sub_equipment' AND a.status = 'proposed' AND se.status = 'active' ORDER BY t.tag15p")
    add(_("items with values proposed and not validated"), rows, "/view/v_attr", [r["tag15p"] for r in rows], "values_validated")
    rows = db.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.class_code = 'LOOP' AND se.status = 'active' "
                   "AND (NOT EXISTS (SELECT 1 FROM control_loop l WHERE l.controller_id = se.id) "
                   "OR NOT EXISTS (SELECT 1 FROM control_loop l JOIN loop_output lo ON lo.loop_id = l.id WHERE l.controller_id = se.id)) ORDER BY t.tag15p")
    add(_("loops without process variable or outputs"), rows, "/model/pfd", [r["tag15p"] for r in rows], "loops_complete")
    try:
        rows = db.rows("SELECT DISTINCT tag15p FROM v_setpoint_missing ORDER BY tag15p")
    except Exception:          # noqa: BLE001
        rows = []
    add(_("objects without a setpoint in a plant state"), rows, "/view/v_setpoint_missing", [r["tag15p"] for r in rows], "setpoints")
    rows = db.rows("SELECT e.id, e.name FROM equipment e WHERE e.status = 'active' AND NOT EXISTS "
                   "(SELECT 1 FROM sub_equipment se WHERE se.equipment_id = e.id AND se.status = 'active') ORDER BY e.id")
    add(_("equipment without tagged items (nothing to draw)"), rows, "/model/pfd", [f"#{r['id']} {r['name']}" for r in rows], "items_tagged")
    return out


def alerts(db, root: Path, files: dict | None = None, outputs: list | None = None, fit: bool = True) -> list[dict]:
    """What needs attention: {level: error | warning | info, text, link}."""
    from .ops import read as rd
    from .ops import requests as rq
    out = []
    found = rd.issues(db)
    rd.store_issues(db, found)                                                # 0.15.49 (point 38): for the forms of the objects
    errors = [i for i in found if i["severity"] == "error"]                  # an error is always shown, whatever the goal
    hidden_phases = _phases_outside(root)                                     # 0.14.8: warnings only outside the goal are not
    try:                                                                      # 0.14.9: nor the details of implicit nozzles
        if (db.config.get("project") or {}).get("nozzles") == "implicit":
            hidden_phases = set(hidden_phases) | {"nozzle_detail"}
    except AttributeError:
        pass
    warnings = [i for i in found if i["severity"] == "warning" and not (i.get("areas") and set(i["areas"]) <= hidden_phases)]
    hidden = sum(1 for i in found if i["severity"] == "warning") - len(warnings)
    if errors:
        out.append({"level": "error", "text": _("{n} error(s) of the Check").format(n=len(errors)), "link": "", "items": [i["message"] for i in errors]})
    warnings, waiting_ = rd.split_proposed(warnings)
    if waiting_:                                                              # they hide the others: counted and shown apart
        out.append({"level": "info", "text": _("{n} finding(s) that only say: proposed, not confirmed yet").format(n=len(waiting_)), "link": "",
                    "items": [i["message"] for i in waiting_]})
    if warnings:
        out.append({"level": "warning", "text": _("{n} warning(s) of the Check").format(n=len(warnings)), "link": "", "items": [i["message"] for i in warnings]})
    if hidden:
        out.append({"level": "info", "text": _("{n} warning(s) of the Check about what is outside the goal of the project, not shown (operation check, or the command check, lists them all)").format(n=hidden),
                    "link": "/workflow", "items": []})
    waiting = rq.pending(root)
    if waiting:
        out.append({"level": "warning", "text": _("{n} request(s) of an AI waiting for your approval").format(n=len(waiting)), "link": "/requests", "items": []})
    for key in LEVELS:
        path = (files or {}).get(key)
        if path is None:
            continue
        name = key.upper() if key in ("bfd", "pfd") else key
        link = f"/model/{key}" if key != "bal" else "/balance"
        skipped = db.skipped_at_load(LEVEL_OF[key], path)
        if skipped:
            out.append({"level": "error", "text": _("the last Load of the {model} model SKIPPED {n} record(s): they are not in the database").format(model=name, n=skipped),
                        "link": link, "items": []})
        elif db.changed_since_load(LEVEL_OF[key], path):
            out.append({"level": "warning", "text": _("the {model} model changed since its last Load").format(model=name), "link": link, "items": []})
    from .webui.cards import OUTPUT_STEPS, faded
    outside = _outside(root)
    for o in outputs or []:
        if o["cls"] == "old" and not faded(o["key"], OUTPUT_STEPS, outside):
            out.append({"level": "info", "text": _("{name}: {state}").format(name=o["name"], state=o["state"]), "link": "/", "items": []})
    if fit:
        from .pid import sheets as shm
        try:
            rep = shm.report(db)
        except Exception:      # noqa: BLE001 — a drawing that cannot be read: the tab Sheets says more
            rep = {"sheets": [], "typicals": []}
        for s in rep["sheets"]:
            if s["fits"] is False:
                out.append({"level": "warning", "text": (_("sheet {sheet}: what is drawn does not fit {format} — {needs} would do").format(sheet=s["drawing_no"], format=s["format"], needs=s["needs"])
                                                          if s["needs"] else _("sheet {sheet}: what is drawn does not fit even on A0 — move something to another sheet").format(sheet=s["drawing_no"])),
                            "link": "/sheets", "items": []})
    return out


def review(db, root: Path) -> dict:
    from .ops.review import run_review
    try:
        return run_review(db, root)
    except Exception as e:     # noqa: BLE001 — a project file of rules that cannot be read
        return {"rules": 0, "items": 0, "findings": [], "by_rule": {}, "error": str(e)}


def _phases_outside(root) -> set:
    from . import workflow as wf
    try:
        return wf.phases_out_of_goal(root)
    except Exception:          # noqa: BLE001
        return set()


def _outside(root) -> set:
    """0.14.7: the steps outside the goal of the project (their progress and what they miss are not shown)."""
    from . import workflow as wf
    try:
        return wf.out_of_goal(root)
    except Exception:          # noqa: BLE001 — a project without project.json (tests): the complete project
        return set()


def report(db, root: Path, files: dict | None = None, outputs: list | None = None, fit: bool = True, with_review: bool = True) -> dict:
    outside = _outside(root)
    out = {"stats": stats(db), "progress": [p for p in progress(db) if p.get("step") not in outside],
           "alerts": alerts(db, root, files, outputs, fit), "missing": [m for m in missing(db) if m.get("step") not in outside]}
    from .ops import read as rd
    found = rd.stored_issues(db)                                              # just written by alerts()
    out["to_judge"] = [i for i in (found or {}).get("issues", []) if i.get("key")]      # findings a person can accept with a reason
    out["accepted"] = rd.accepted_issues(db)
    if with_review and "review_clean" not in outside:                         # 0.14.8: no P&ID in the goal, no review of it
        out["review"] = review(db, root)
    return out
