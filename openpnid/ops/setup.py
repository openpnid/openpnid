"""0.14.5 — operations that set a project up (the steps of Virgil, the guide of the dashboard; an AI can use them too): cells and
units, operating cases, plant states, pipe classes from the library and line services, users and the person responsible.
They only add (or rename what they are given again): nothing is removed here."""

from __future__ import annotations

import json
import re

from ..db import PKG_DIR
from ..i18n import N_, _
from .core import OpError, op

CELL_RE = re.compile(r"^\d{2}$")
UNIT_RE = re.compile(r"^\d{3}$")
CODE_RE = re.compile(r"^[A-Z][A-Z0-9_-]{0,11}$")
USER_RE = re.compile(r"^[a-z][a-z0-9_.-]*$")

STANDARD_CASES = (("DES", N_("Design"), N_("the case the equipment is sized for")), ("NOM", N_("Nominal"), N_("normal production")),
                  ("MIN", N_("Minimum"), N_("lowest throughput the plant runs at")), ("MAX", N_("Maximum"), N_("highest throughput")))
STANDARD_STATES = (("OFF", N_("Stopped"), N_("plant stopped, utilities closed")), ("STARTUP", N_("Start-up"), N_("from stopped to production")),
                   ("RUN", N_("Production"), N_("normal production")), ("SHUTDOWN", N_("Shutdown"), N_("from production to stopped")),
                   ("CIP", N_("Cleaning"), N_("cleaning in place")))


def _rows(p, key: str) -> list[dict]:
    rows = p.get(key) or []
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise OpError("wrong_type", _("'{key}' must be a list of objects").format(key=key))
    return rows


def _add(target: list, rec: dict, key: str = "code") -> str:
    """Adds rec to the list, or updates the record with the same key. Returns 'new' / 'changed' / 'same'."""
    old = next((r for r in target if r.get(key) == rec[key] and all(r.get(k) == rec.get(k) for k in ("cell",) if k in rec)), None)
    if old is None:
        target.append(rec)
        return "new"
    changed = any(rec.get(k) not in (None, "") and old.get(k) != rec[k] for k in rec)
    old.update({k: v for k, v in rec.items() if v not in (None, "")})
    return "changed" if changed else "same"


@op("units_add", "write", "Adds cells and units to the BFD model (a cell: 2 digits, '30'; a unit: 3 digits in a cell, '010' → written 30010 in the tags) "
                          "and loads it. A cell or unit that exists is renamed with what is given.", group="build",
    params={"cells": {"type": "array", "description": "[{code: '30', name}]", "items": {"type": "object"}},
            "units": {"type": "array", "description": "[{cell: '30', code: '010', name, description?}]", "items": {"type": "object"}}})
def units_add(ws, p, preview):
    bfd = ws.data("bfd")
    cells, units = _rows(p, "cells"), _rows(p, "units")
    changes = []
    known = {str(c.get("code")) for c in bfd.get("cells", [])}
    for c in cells:
        code, name = str(c.get("code") or "").strip(), str(c.get("name") or "").strip()
        if not CELL_RE.match(code):
            raise OpError("refused", _("cell '{code}': two digits (30)").format(code=code))
        if not name:
            raise OpError("refused", _("cell {code}: it needs a name").format(code=code))
        if _add(bfd.setdefault("cells", []), {"code": code, "name": name}) != "same":
            changes.append(_("cell {code} {name}").format(code=code, name=name))
        known.add(code)
    for u in units:
        cell, code, name = str(u.get("cell") or "").strip(), str(u.get("code") or "").strip(), str(u.get("name") or "").strip()
        if cell not in known:
            raise OpError("refused", _("unit {code}: cell '{cell}' does not exist — add it first").format(code=code, cell=cell))
        if not UNIT_RE.match(code):
            raise OpError("refused", _("unit '{code}': three digits (010)").format(code=code))
        if not name:
            raise OpError("refused", _("unit {cell}{code}: it needs a name").format(cell=cell, code=code))
        rec = {"cell": cell, "code": code, "name": name}
        if u.get("description"):
            rec["description"] = str(u["description"]).strip()
        old = next((x for x in bfd.get("units", []) if str(x.get("cell")) == cell and str(x.get("code")) == code), None)
        if old is None:
            bfd.setdefault("units", []).append(rec)
            changes.append(_("unit {cell}{code} {name}").format(cell=cell, code=code, name=name))
        elif any(old.get(k) != v for k, v in rec.items()):
            old.update(rec)
            changes.append(_("unit {cell}{code} {name}").format(cell=cell, code=code, name=name))
    if not changes:
        return {"changes": [_("nothing to change")]}
    if preview:
        return {"changes": changes}
    ws.save("bfd", _("cells and units"))
    ws.load("bfd")
    return {"changes": changes}


def _coded(ws, p, key: str, model: str, section: str, what: str, preview: bool) -> dict:
    data = ws.data(model)
    changes = []
    for r in _rows(p, key):
        code, name = str(r.get("code") or "").strip().upper(), str(r.get("name") or "").strip()
        if not CODE_RE.match(code):
            raise OpError("refused", _("{what} '{code}': capital letters, digits, _ or -, starting with a letter, 12 at most").format(what=what, code=code))
        if not name:
            raise OpError("refused", _("{what} {code}: it needs a name").format(what=what, code=code))
        rec = {"code": code, "name": name}
        if r.get("description"):
            rec["description"] = str(r["description"]).strip()
        lst = data.setdefault(section, [])
        if not any(x.get("code") == code for x in lst):
            rec["sort"] = max([int(x.get("sort") or 0) for x in lst] + [0]) + 1
        if _add(lst, rec) != "same":
            changes.append(f"{what} {code} {name}")
    if not changes:
        return {"changes": [_("nothing to change")]}
    if preview:
        return {"changes": changes}
    ws.save(model, what)
    ws.load(model)
    return {"changes": changes}


@op("cases_add", "write", "Adds operating cases to the balance model (DES design, NOM nominal…: code in capitals, name, description) and loads it.",
    group="build", params={"cases": {"type": "array", "description": "[{code, name, description?}]", "items": {"type": "object"}}}, required=("cases",))
def cases_add(ws, p, preview):
    return _coded(ws, p, "cases", "bal", "cases", _("operating case"), preview)


@op("states_add", "write", "Adds plant states to the control model (OFF, STARTUP, RUN…: code in capitals, name, description) and loads it.",
    group="build", params={"states": {"type": "array", "description": "[{code, name, description?}]", "items": {"type": "object"}}}, required=("states",))
def states_add(ws, p, preview):
    for r in _rows(p, "states"):
        if str(r.get("code") or "").strip() == "*":
            raise OpError("refused", _("state '*' is reserved (every state): do not define it in the model"))
    return _coded(ws, p, "states", "ctrl", "states", _("plant state"), preview)


@op("states_delete", "destructive", "0.16.20: takes plant states out of the control model with what names them — their setpoints, alarms and thresholds, "
                                    "their place in the states of the equipment, the next state of the thresholds that lead to them — and "
                                    "loads it. The preview lists every row. Refused while the logic of an interlock reads the state "
                                    "(state:CODE). Asked by an AI it waits for the approval of a person. It can be restored.", group="control",
    params={"states": {"type": "array", "description": "the codes of the states, e.g. ['CIP']", "items": {"type": "string"}}}, required=("states",))
def states_delete(ws, p, preview):
    import copy
    import time
    from .removal import Trash, remove_state
    ctrl = copy.deepcopy(ws.data("ctrl")) if preview else ws.data("ctrl")
    have = [str(s.get("code")) for s in ctrl.get("states") or [] if isinstance(s, dict)]
    codes = [str(c or "").strip() for c in p["states"]]
    if not codes:
        raise OpError("missing_parameter", _("states: which ones? The plant has {list}").format(list=", ".join(have) or "-"))
    codes = list(dict.fromkeys(c if c in have else c.upper() for c in codes))
    unknown = [c for c in codes if c not in have]
    if unknown:
        raise OpError("unknown_state", _("'{code}' is not a plant state of the control model — states: {list}").format(code=", ".join(unknown), list=", ".join(have) or "-"))
    changes, gone = [], []
    try:
        for c in codes:
            rec, undo, said = remove_state(ctrl, c)
            gone.append((c, rec, undo))
            changes += said
    except ValueError as e:
        raise OpError("refused", str(e)) from None
    if preview:
        return {"changes": changes}
    trash = Trash(ws.data("pfd"), ws.data("piping"), ctrl, ws.data("bal"))
    for c, rec, undo in gone:
        trash.put(_("plant state {code}").format(code=c), "states", {}, rec, undo, time.strftime("%Y-%m-%d %H:%M"), ws.actor.label)
    note = _("delete the plant state(s) {list}").format(list=", ".join(codes))
    ws.save("pfd", note)                                       # the trash is in the PFD model file
    ws.save("ctrl", note)
    ws.load("pfd", "ctrl")
    return {"changes": changes, "data": {"deleted": codes}}


@op("piping_setup", "write", "Copies pipe classes from the library into the project and adds the project's own line services (code, title, the "
                             "style group of line_styles.json), names the master case of the lines, then loads the piping model. A class already in "
                             "the project is left as it is.",
    group="build", params={"pipe_classes": {"type": "array", "description": "codes of library classes, e.g. ['A1', 'B1']", "items": {"type": "string"}},
                           "services": {"type": "array", "description": "[{code: 'SYR', title, group: 'process'}]", "items": {"type": "object"}},
                           "master_case": {"type": "string", "description": "0.16.19: the operating case the line list and the sizing refer to, one of the "
                                                                            "balance (cases_add), e.g. DES"}})
def piping_setup(ws, p, preview):
    from .. import piping
    data = ws.data("piping")
    changes = []
    lib = {c["code"]: c for c in piping.library(ws.db.config)}
    have = {c.get("code") for c in data.get("pipe_classes", [])}
    for code in p.get("pipe_classes") or []:
        code = str(code).strip()
        if code not in lib:
            raise OpError("refused", _("pipe class '{code}' is not in the library").format(code=code))
        if code in have:
            continue
        data.setdefault("pipe_classes", []).append({k: v for k, v in lib[code].items() if k not in ("status", "origin")})
        have.add(code)
        changes.append(_("pipe class {code}").format(code=code))
    master = str(p.get("master_case") or "").strip()                    # 0.16.19: without it the line list has no process values
    if master:
        cases = [r["code"] for r in ws.db.rows("SELECT code FROM operating_case ORDER BY sort, code")]
        hit = master if master in cases else next((c for c in cases if c.upper() == master.upper()), None)
        if hit is None:
            raise OpError("refused", _("'{case}' is not an operating case of the balance — cases: {list} (cases_add adds one)").format(case=master, list=", ".join(cases) or "-"))
        old = str(data.get("master_case") or "").strip()
        if old != hit:
            data["master_case"] = hit
            changes.append(_("master case of the lines {case} (it was {old})").format(case=hit, old=old) if old else _("master case of the lines {case}").format(case=hit))
    groups = {g["id"] for g in piping.styles()["groups"]}
    for s in _rows(p, "services"):
        code, title, group = str(s.get("code") or "").strip().upper(), str(s.get("title") or "").strip(), str(s.get("group") or "").strip()
        if not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,9}", code):
            raise OpError("refused", _("service '{code}': 1 to 10 uppercase letters, digits, _ or -").format(code=code))
        if group not in groups:
            raise OpError("refused", _("service {code}: group '{group}' not in line_styles.json").format(code=code, group=group))
        if _add(data.setdefault("services", []), {"code": code, "title": title or code, "group": group}) != "same":
            changes.append(_("line service {code} {title}").format(code=code, title=title or code))
    if not changes:
        return {"changes": [_("nothing to change")]}
    if preview:
        return {"changes": changes}
    data.setdefault("level", "PIPING")
    ws.save("piping", _("pipe classes, services and master case") if master else _("pipe classes and services"))
    ws.load("piping")
    return {"changes": changes}


def deliverables() -> list[str]:
    return [d["id"] for d in json.loads((PKG_DIR / "pdp" / "pdp_template.json").read_text(encoding="utf-8"))["deliverables"]]


@op("users_add", "write", "Adds users to the team model (code in lower case, name, initials, email, organisation) and, with 'responsible', makes "
                          "that user R and A of every deliverable that has nobody yet (the CREATED BY of the title blocks); loads the team model.",
    group="build", params={"users": {"type": "array", "description": "[{code: 'fm', name, initials?, email?, organisation?}]", "items": {"type": "object"}},
                           "responsible": {"type": "string", "description": "code of a user: R and A of every deliverable without one"}})
def users_add(ws, p, preview):
    team = ws.data("team")
    changes = []
    for u in _rows(p, "users"):
        code, name = str(u.get("code") or "").strip(), str(u.get("name") or "").strip()
        if not USER_RE.match(code):
            raise OpError("refused", _("user '{code}': code must be lowercase (letters, digits, _ . -)").format(code=code))
        if not name:
            raise OpError("refused", _("user {code}: it needs a name").format(code=code))
        rec = {"code": code, "name": name}
        for k in ("initials", "email", "organisation"):
            if str(u.get(k) or "").strip():
                rec[k] = str(u[k]).strip()
        if _add(team.setdefault("users", []), rec) != "same":
            changes.append(_("user {code} {name}").format(code=code, name=name))
    who = str(p.get("responsible") or "").strip()
    if who:
        if not any(u.get("code") == who for u in team.get("users", [])):
            raise OpError("refused", _("'{code}' is not a user of the team").format(code=who))
        rasci = team.setdefault("rasci", [])
        n = 0
        for d in deliverables():
            row = next((r for r in rasci if r.get("deliverable") == d), None)
            if row is None:
                rasci.append({"deliverable": d, "R": [who], "A": [who]})
                n += 1
            else:
                for role in ("R", "A"):
                    if not row.get(role):
                        row[role] = [who]
                        n += 1
        if n:
            changes.append(_("{user} responsible (R and A) of the deliverables that had nobody: {n}").format(user=who, n=n))
    if not changes:
        return {"changes": [_("nothing to change")]}
    if preview:
        return {"changes": changes}
    ws.save("team", _("users of the team"))
    ws.load("team")
    return {"changes": changes}
