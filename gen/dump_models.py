"""Project database -> model files (bfd_model.json, pfd_model.json, ctrl_model.json, balance_model.json).

    python3 gen/dump_models.py <project root> [-o OUTDIR]

A RECOVERY / TEST tool, not part of the normal flow (the model files own the data, the database is
rebuilt from them). It writes what the database holds in the model-file formats of the current schema,
so that a project whose files were lost can be rebuilt, and so that the toolchain tests can start from
a database alone. Tag numbers are written as explicit `seq` so that a reload reproduces the same tags.
Output goes to OUTDIR (default: a `dump/` folder next to project.json) — never over the real files.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from openpnid.db import ProjectDB   # noqa: E402


def attrs_of(db, kind, oid):
    out = {}
    cols = "key, value, uom, source, status" + (", target, vmin, vmax" if db.scalar("SELECT 1 FROM pragma_table_info('attr') WHERE name = 'target'") else ", NULL AS target, NULL AS vmin, NULL AS vmax")
    for a in db.rows(f"SELECT {cols} FROM attr WHERE owner_kind = ? AND owner_id = ? ORDER BY key", (kind, oid)):
        def conv(x):
            if x is None:
                return None
            try:
                return int(x) if x.lstrip("-").isdigit() else float(x)
            except ValueError:
                return x
        v = conv(a["value"])
        if a["target"] is not None or a["vmin"] is not None or a["vmax"] is not None:
            d = {"design": v}
            for q, col in (("target", "target"), ("min", "vmin"), ("max", "vmax")):
                if a[col] is not None:
                    d[q] = conv(a[col])
            if a["uom"]:
                d["uom"] = a["uom"]
            if a["source"] != "design":
                d["source"] = a["source"]
            if a["status"] != "wip":
                d["status"] = a["status"]
            out[a["key"]] = d
            continue
        spec = [v, a["uom"], a["source"], a["status"]]
        if spec[3] == "wip":
            spec[3] = None
            if spec[2] == "design":
                spec[2] = None
        while len(spec) > 1 and spec[-1] is None:
            spec.pop()
        out[a["key"]] = spec if len(spec) > 1 else spec[0]
    return out


def _components_attrs(db, sid: int) -> dict:
    out, comps = {}, []
    has_role = bool(db.scalar("SELECT 1 FROM pragma_table_info('component') WHERE name = 'role'"))
    for c in db.rows("SELECT * FROM component WHERE sub_equipment_id = ? ORDER BY id", (sid,)):
        cd = {"name": c["name"], "kind": c["kind"]}
        if has_role and c["role"]:
            cd["role"] = c["role"]
        if c["direction"]:
            cd["direction"] = c["direction"]
        if c["description"]:
            cd["description"] = c["description"]
        ca = attrs_of(db, "component", c["id"])
        if ca:
            cd["attrs"] = ca
        comps.append(cd)
    if comps:
        out["components"] = comps
    a = attrs_of(db, "sub_equipment", sid)
    if a:
        out["attrs"] = a
    return out


def _loop_fields(db, sid: int, eid: int, typical: bool) -> dict:
    """0.10.5: pv / outputs / letters of a LOOP (letters of a CALC) — references: role (typical master) or tag."""
    if not db.scalar("SELECT 1 FROM pragma_table_info('sub_equipment') WHERE name = 'tag_letters'"):
        return {}
    out = {}
    se = db.rows("SELECT class_code, tag_letters FROM sub_equipment WHERE id = ?", (sid,))[0]

    def r(oid):
        o = db.rows("SELECT se.equipment_id, se.role, t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.id = ?", (oid,))[0]
        return o["role"] if typical and o["equipment_id"] == eid and o["role"] else o["tag15p"]
    if se["class_code"] == "CALC" and se["tag_letters"]:
        out["letters"] = se["tag_letters"]
    if se["class_code"] != "LOOP":
        return out
    lp = db.rows("SELECT * FROM control_loop WHERE controller_id = ?", (sid,))
    if lp:
        out["pv"] = r(lp[0]["pv_id"])
        if se["tag_letters"] and se["tag_letters"] != db.loop_letters(lp[0]["pv_id"]):
            out["letters"] = se["tag_letters"]
        outs = []
        for o in db.rows("SELECT * FROM loop_output WHERE loop_id = ? ORDER BY range_low", (lp[0]["id"],)):
            od = {"tag": r(o["sub_equipment_id"])}
            if (o["range_low"], o["range_high"]) != (0, 100):
                od["range_low"], od["range_high"] = o["range_low"], o["range_high"]
            if o["action"] != "direct":
                od["action"] = o["action"]
            if o["note"]:
                od["note"] = o["note"]
            outs.append(od)
        if outs:
            out["outputs"] = outs
    elif se["tag_letters"]:
        out["letters"] = se["tag_letters"]
    return out


def endpoint(s, side):
    if s[f"{side}_terminal_id"]:
        return s[f"{side}_terminal"]
    if s[f"{side}_unit_id"]:
        return s[f"{side}_unit"]
    return s[f"{side}_equipment_id"]


def streams(db, level):
    rows = db.rows("SELECT s.*, fu.code AS from_unit, tu.code AS to_unit, ft.code AS from_terminal, tt.code AS to_terminal FROM stream s "
                   "LEFT JOIN unit fu ON fu.id = s.from_unit_id LEFT JOIN unit tu ON tu.id = s.to_unit_id "
                   "LEFT JOIN terminal ft ON ft.id = s.from_terminal_id LEFT JOIN terminal tt ON tt.id = s.to_terminal_id "
                   "WHERE s.level = ? ORDER BY s.number", (level,))
    out = []
    for s in rows:
        d = {"number": s["number"], "name": s["name"]}
        if level == "BFD":
            d["kind"] = s["kind"]
        if s["fluid"]:
            d["fluid"] = s["fluid"]
        d["from"], d["to"] = endpoint(s, "from"), endpoint(s, "to")
        if s["optional"]:
            d["optional"] = 1
        out.append(d)
    return out


def diagrams(db, dtype):
    out = []
    for d in db.rows("SELECT d.*, oc.code AS case_code FROM diagram d LEFT JOIN operating_case oc ON oc.id = d.case_id WHERE d.type = ? ORDER BY d.code", (dtype,)):
        rec = {"code": d["code"], "type": d["type"], "title": d["title"]}
        nodes = {}
        for n in db.rows("SELECT * FROM diagram_node WHERE diagram_id = ?", (d["id"],)):
            if n["object_type"] == "unit":
                ref = db.scalar("SELECT code FROM unit WHERE id = ?", (n["object_id"],))
            elif n["object_type"] == "terminal":
                ref = db.scalar("SELECT code FROM terminal WHERE id = ?", (n["object_id"],))
            elif n["object_type"] == "equipment":
                ref = str(n["object_id"])
            else:
                ref = db.tag(n["object_id"])
            nodes[ref] = [n["x"], n["y"], n["w"], n["h"]]
        if nodes:
            rec["nodes"] = nodes
        out.append(rec)
    return out


def dump(db) -> dict[str, dict]:
    cases = [{"code": r["code"], "name": r["name"], **({"description": r["description"]} if r["description"] else {}), "sort": r["sort"]}
             for r in db.rows("SELECT * FROM operating_case ORDER BY sort, code")]
    bfd = {"level": "BFD",
           "cells": [{"code": r["code"], "name": r["name"]} for r in db.rows("SELECT * FROM cell ORDER BY code")],
           "units": [], "terminals": [], "streams": streams(db, "BFD"), "diagrams": diagrams(db, "BFD")}
    for u in db.rows("SELECT u.*, c.code AS cell FROM unit u JOIN cell c ON c.id = u.cell_id ORDER BY c.code, u.code"):
        d = {"cell": u["cell"], "code": u["code"], "name": u["name"]}
        if u["description"]:
            d["description"] = u["description"]
        if u["optional"]:
            d["optional"] = 1
        if not u["in_bfd"]:
            d["in_bfd"] = 0
        bfd["units"].append(d)
    for t in db.rows("SELECT * FROM terminal ORDER BY code"):
        rec = {"code": t["code"], "name": t["name"], "kind": t["kind"], "direction": t["direction"]}
        for k in ("utility", "service"):                                  # 0.11.10
            if t[k]:
                rec[k] = t[k]
        bfd["terminals"].append(rec)

    pfd = {"level": "PFD", "utilities": [], "models": [], "equipment": [], "streams": streams(db, "PFD"), "diagrams": diagrams(db, "PFD")}
    for u in db.rows("SELECT * FROM utility ORDER BY sort, code"):
        pfd["utilities"].append({"code": u["code"], "name": u["name"], "uom": u["uom"], **({"basis": u["basis"]} if u["basis"] else {}), "sort": u["sort"]})
    for m in db.rows("SELECT * FROM equipment_model ORDER BY maker, model"):
        d = {"maker": m["maker"], "model": m["model"]}
        if m["description"]:
            d["description"] = m["description"]
        a = attrs_of(db, "equipment_model", m["id"])
        if a:
            d["attrs"] = a
        pfd["models"].append(d)
    has_typ = bool(db.scalar("SELECT name FROM sqlite_master WHERE name = 'typical_object'"))
    has_drives = bool(db.scalar("SELECT 1 FROM pragma_table_info('sub_equipment') WHERE name = 'drives_id'"))
    has_same = bool(db.scalar("SELECT 1 FROM pragma_table_info('sub_equipment') WHERE name = 'same_as_id'"))     # 0.11.5
    if has_typ:
        pfd["typicals"] = []
        for t in db.rows("SELECT * FROM typical ORDER BY code"):
            first = db.scalar("SELECT MIN(id) FROM equipment WHERE typical_code = ? AND status = 'active'", (t["code"],))
            n1 = db.scalar("SELECT n FROM equipment WHERE id = ?", (first,)) if first else None
            td = {"code": t["code"], "name": t["name"], **({"description": t["description"]} if t["description"] else {}), "sub": [], "ports": []}
            for o in db.rows("SELECT * FROM typical_object WHERE typical_code = ? ORDER BY sort", (t["code"],)):
                m = {"class": o["class_code"], "role": o["role"], "name": o["name"]}
                if o["behaviour"]:
                    m["behaviour"] = o["behaviour"]
                if first:   # attributes / components / service of the master: read from the first instance's object
                    se = db.rows("SELECT * FROM sub_equipment se WHERE se.equipment_id = ? AND se.role = ? AND se.status = 'active'", (first, o["role"]))
                    if se:
                        se = se[0]
                        for k in ("service", "tag_client"):
                            if se[k]:
                                m[k] = se[k].replace(str(n1), "{n}") if n1 is not None else se[k]
                        if se["model_id"]:
                            m["model"] = db.scalar("SELECT maker || '/' || model FROM equipment_model WHERE id = ?", (se["model_id"],))
                        if se["optional"]:
                            m["optional"] = 1
                        if has_drives and se["drives_id"]:
                            m["drives"] = db.scalar("SELECT role FROM sub_equipment WHERE id = ?", (se["drives_id"],))
                        m.update(_loop_fields(db, se["id"], first, True))
                        m.update(_components_attrs(db, se["id"]))
                td["sub"].append(m)
            for pt in db.rows("SELECT * FROM typical_port WHERE typical_code = ? ORDER BY sort", (t["code"],)):
                td["ports"].append({"code": pt["code"], "name": pt["name"], "direction": pt["direction"]})
            pfd["typicals"].append(td)
    for e in db.rows("SELECT e.*, c.code || u.code AS unit FROM equipment e JOIN unit u ON u.id = e.unit_id JOIN cell c ON c.id = u.cell_id "
                     "WHERE e.status = 'active' ORDER BY e.id"):     # 0.11.3: cell + unit
        d = {"id": e["id"], "unit": e["unit"], "name": e["name"]}
        if e["description"]:
            d["description"] = e["description"]
        if e["optional"]:
            d["optional"] = 1
        if has_typ and e["typical_code"]:
            d["typical"], d["n"] = e["typical_code"], e["n"]
            pfd["equipment"].append(d)
            continue
        d["sub"] = []
        for se in db.rows("SELECT se.*, m.maker || '/' || m.model AS model FROM sub_equipment se LEFT JOIN equipment_model m ON m.id = se.model_id "
                          "WHERE se.equipment_id = ? AND se.status = 'active' ORDER BY se.class_code, se.seq", (e["id"],)):
            s = {"class": se["class_code"], "name": se["name"], "seq": se["seq"]}
            for k in ("service", "tag_client", "model"):
                if se[k]:
                    s[k] = se[k]
            if se["behaviour"] and se["behaviour"] != db.default_behaviour(se["class_code"]):
                s["behaviour"] = se["behaviour"]
            if se["optional"]:
                s["optional"] = 1
            if has_drives and se["drives_id"]:
                s["drives"] = db.scalar("SELECT tag15p FROM v_tag WHERE sub_equipment_id = ?", (se["drives_id"],))
            s.update(_loop_fields(db, se["id"], e["id"], False))
            if has_same and se["same_as_id"]:                 # a copy: the master's tag only, no data of its own
                s["same_as"] = db.scalar("SELECT tag15p FROM v_tag WHERE sub_equipment_id = ?", (se["same_as_id"],))
                if se["same_as_ctrl"]:
                    s["same_as_ctrl"] = "linked"
                s.pop("behaviour", None)
                s.pop("model", None)
            else:
                s.update(_components_attrs(db, se["id"]))
            d["sub"].append(s)
        pfd["equipment"].append(d)

    ctrl = {"level": "CTRL", "states": [], "equipment_states": [], "setpoints": [], "alarms": [], "thresholds": [], "loops": []}   # loops: only before 0.10.5
    for st in db.rows("SELECT * FROM plant_state WHERE code <> '*' ORDER BY sort, code"):
        ctrl["states"].append({"code": st["code"], "name": st["name"], **({"description": st["description"]} if st["description"] else {}), "sort": st["sort"]})
    typ_of = {r["id"]: r["typical_code"] for r in db.rows("SELECT id, typical_code FROM equipment WHERE typical_code IS NOT NULL")} if has_typ else {}
    done_typ = set()
    for e in db.rows("SELECT DISTINCT equipment_id FROM equipment_state ORDER BY equipment_id"):
        states = [r["code"] for r in db.rows("SELECT ps.code FROM equipment_state es JOIN plant_state ps ON ps.id = es.state_id "
                                             "WHERE es.equipment_id = ? ORDER BY ps.sort", (e["equipment_id"],))]
        typ = typ_of.get(e["equipment_id"])
        if typ:
            if typ in done_typ:
                continue
            done_typ.add(typ)
            ctrl["equipment_states"].append({"typical": typ, "states": states})
        else:
            ctrl["equipment_states"].append({"equipment": e["equipment_id"], "states": states})
    def clean(d):
        return {k: v for k, v in d.items() if v is not None and v != ""}
    linked = {r[0] for r in db.rows("SELECT id FROM sub_equipment WHERE same_as_ctrl = 1 AND same_as_id IS NOT NULL")} if has_same else set()
    role_ref = {}      # sub_equipment id -> 'TYPICAL.role' for instance objects (control rows expanded from a typical)
    if has_typ:
        for r in db.rows("SELECT se.id, e.typical_code, se.role FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id "
                         "WHERE e.typical_code IS NOT NULL AND se.role IS NOT NULL"):
            role_ref[r["id"]] = f"{r['typical_code']}.{r['role']}"
    seen_roles = set()

    def ref(sid, tag):
        return role_ref.get(sid, tag)

    for sp in db.rows("SELECT sp.*, t.tag15p, ps.code AS state, (SELECT tag15p FROM v_tag WHERE sub_equipment_id = sp.cascade_from) AS cf "
                      "FROM setpoint sp JOIN v_tag t ON t.sub_equipment_id = sp.sub_equipment_id JOIN plant_state ps ON ps.id = sp.state_id "
                      "ORDER BY t.tag15p, ps.sort"):
        if sp["sub_equipment_id"] in linked:          # 0.11.5: a linked copy has no rows of its own
            continue
        if sp["sub_equipment_id"] in role_ref:
            k = ("sp", role_ref[sp["sub_equipment_id"]], sp["state"])
            if k in seen_roles:
                continue
            seen_roles.add(k)
        d = {"tag": ref(sp["sub_equipment_id"], sp["tag15p"]), "state": sp["state"], "value": sp["value"], "uom": sp["uom"]}
        if sp["mode"] != "auto":
            d["mode"] = sp["mode"]
        if sp["forced"]:
            d["forced"] = 1
        d["starting_output"] = sp["starting_output"]; d["cascade_from"] = ref(sp["cascade_from"], sp["cf"]) if sp["cascade_from"] else None; d["note"] = sp["note"]
        ctrl["setpoints"].append(clean(d))
    for a in db.rows("SELECT a.*, t.tag15p, ps.code AS state FROM alarm a JOIN v_tag t ON t.sub_equipment_id = a.sub_equipment_id "
                     "JOIN plant_state ps ON ps.id = a.state_id ORDER BY t.tag15p, ps.sort, a.type"):
        if a["sub_equipment_id"] in linked:          # 0.11.5: a linked copy has no rows of its own
            continue
        if a["sub_equipment_id"] in role_ref:
            k = ("al", role_ref[a["sub_equipment_id"]], a["state"], a["type"])
            if k in seen_roles:
                continue
            seen_roles.add(k)
        d = {"tag": ref(a["sub_equipment_id"], a["tag15p"]), "state": a["state"], "type": a["type"], "value": a["value"], "uom": a["uom"], "delay_s": a["delay_s"],
             "sys_reaction": a["sys_reaction"], "op_reaction": a["op_reaction"], "time_to_react": a["time_to_react"],
             "consequences": a["consequences"], "note": a["note"]}
        if not a["used"]:
            d["used"] = 0
        ctrl["alarms"].append(clean(d))
    for th in db.rows("SELECT th.*, t.tag15p, ps.code AS state, ns.code AS next_state FROM threshold th JOIN v_tag t ON t.sub_equipment_id = th.sub_equipment_id "
                      "JOIN plant_state ps ON ps.id = th.state_id LEFT JOIN plant_state ns ON ns.id = th.next_state_id ORDER BY t.tag15p, ps.sort, th.code"):
        if th["sub_equipment_id"] in linked:          # 0.11.5: a linked copy has no rows of its own
            continue
        if th["sub_equipment_id"] in role_ref:
            k = ("th", role_ref[th["sub_equipment_id"]], th["state"], th["code"])
            if k in seen_roles:
                continue
            seen_roles.add(k)
        ctrl["thresholds"].append(clean({"tag": ref(th["sub_equipment_id"], th["tag15p"]), "state": th["state"], "code": th["code"], "condition": th["condition"], "value": th["value"],
                                         "uom": th["uom"], "delay_s": th["delay_s"], "action": th["action"], "next_state": th["next_state"], "note": th["note"]}))
    loops_on_objects = bool(db.scalar("SELECT 1 FROM pragma_table_info('sub_equipment') WHERE name = 'tag_letters'"))
    for l in [] if loops_on_objects else db.rows("SELECT l.*, tc.tag15p AS controller, tp.tag15p AS pv FROM control_loop l JOIN v_tag tc ON tc.sub_equipment_id = l.controller_id "
                     "JOIN v_tag tp ON tp.sub_equipment_id = l.pv_id ORDER BY tc.tag15p"):
        if l["controller_id"] in role_ref:
            k = ("lp", role_ref[l["controller_id"]])
            if k in seen_roles:
                continue
            seen_roles.add(k)
        outs = []
        for o in db.rows("SELECT lo.*, t.tag15p FROM loop_output lo JOIN v_tag t ON t.sub_equipment_id = lo.sub_equipment_id WHERE lo.loop_id = ? ORDER BY lo.range_low", (l["id"],)):
            od = {"tag": ref(o["sub_equipment_id"], o["tag15p"])}
            if (o["range_low"], o["range_high"]) != (0, 100):
                od["range_low"], od["range_high"] = o["range_low"], o["range_high"]
            if o["action"] != "direct":
                od["action"] = o["action"]
            if o["note"]:
                od["note"] = o["note"]
            outs.append(od)
        ctrl["loops"].append(clean({"controller": ref(l["controller_id"], l["controller"]), "pv": ref(l["pv_id"], l["pv"]), "description": l["description"], "outputs": outs}))
    if not ctrl["loops"]:
        del ctrl["loops"]                        # 0.10.5: the loops live on the LOOP objects of the PFD model

    # interlocks (0.10): logic rebuilt from the terms; the rows expanded from a typical are written once per role
    if db.scalar("SELECT name FROM sqlite_master WHERE name = 'interlock'"):
        ctrl["interlocks"] = []
        for il in db.rows("SELECT i.*, (SELECT target_id FROM interlock x WHERE x.id = i.interlock_id) AS target_id FROM v_interlock i "
                          "ORDER BY (SELECT sort FROM interlock x WHERE x.id = i.interlock_id), i.code"):
            code, logic = il["code"], il["logic"] or ""
            if il["from_typical"]:
                k = ("il", role_ref.get(il["target_id"]), code.rsplit("-", 1)[0])
                if k in seen_roles:
                    continue
                seen_roles.add(k)
                code = code.rsplit("-", 1)[0]
                for t in db.rows("SELECT * FROM v_interlock_term WHERE interlock_id = ?", (il["interlock_id"],)):
                    if t["ref_kind"] in ("alarm", "threshold", "switch", "onoff") and t["object"]:
                        sid = db.scalar("SELECT sub_equipment_id FROM v_tag WHERE tag15p = ?", (t["object"],))
                        if sid in role_ref and role_ref[sid].split(".")[0] == role_ref.get(il["target_id"], "").split(".")[0]:
                            logic = logic.replace(t["object"], role_ref[sid])
                    if t["ref_kind"] == "interlock" and t["object"]:
                        logic = logic.replace(t["object"], t["object"].rsplit("-", 1)[0] if t["object"].endswith("-" + code.split("-")[-1]) else t["object"])
            d = {"code": code, "target": ref(il["target_id"], il["target"]), "kind": il["kind"], "logic": logic}
            if il["safe_state"] != "off":
                d["safe_state"] = il["safe_state"]
            d["delay_s"] = il["delay_s"]
            from openpnid.db import INTERLOCK_RESET_DEFAULT
            if il["reset"] != INTERLOCK_RESET_DEFAULT[il["kind"]]:
                d["reset"] = il["reset"]
            d["description"], d["note"] = il["description"], il["note"]
            ctrl["interlocks"].append(clean(d))
    out = {"bfd": bfd, "pfd": pfd, "ctrl": ctrl}
    if db.scalar("SELECT name FROM sqlite_master WHERE name = 'project_user'"):
        team = {"level": "TEAM", "users": [], "rasci": []}
        for u in db.rows("SELECT * FROM project_user ORDER BY sort, code"):
            team["users"].append(clean({"code": u["code"], "name": u["name"], "initials": u["initials"], "email": u["email"],
                                        "organisation": u["organisation"], **({"active": 0} if not u["active"] else {})}))
        for d in db.rows("SELECT DISTINCT deliverable FROM rasci ORDER BY deliverable"):
            row = {"deliverable": d["deliverable"]}
            for r in db.rows("SELECT role, user_code FROM rasci WHERE deliverable = ? ORDER BY role, user_code", (d["deliverable"],)):
                row.setdefault(r["role"], []).append(r["user_code"])
            team["rasci"].append(row)
        out["team"] = team
    # operating cases: in the balance model from schema 0.9, in the BFD model before
    if db.scalar("SELECT name FROM sqlite_master WHERE name = 'stream_property'"):
        out["bal"] = dump_balance(db, cases)
    else:
        bfd["operating_cases"] = cases
    if db.scalar("SELECT name FROM sqlite_master WHERE name = 'line'"):      # 0.11
        out["piping"] = dump_piping(db)
    return out


def dump_piping(db) -> dict:
    """Piping model (0.11): settings, project services, pipe classes, lines (typical lines once, with their numbers per instance)."""
    def clean(d):
        return {k: v for k, v in d.items() if v not in (None, "", [], {})}
    pm = {"level": "PIPING", "master_case": db.scalar("SELECT value FROM meta WHERE key = 'master_case'") or "",
          "line_name": db.scalar("SELECT value FROM meta WHERE key = 'line_name'") or "", "line_label": db.scalar("SELECT value FROM meta WHERE key = 'line_label'") or "",
          "services": [], "pipe_classes": [], "lines": []}
    for r in db.rows("SELECT * FROM line_service WHERE project = 1 ORDER BY sort, code"):
        pm["services"].append({"code": r["code"], "title": r["title"], "group": r["grp"]})
    for r in db.rows("SELECT * FROM pipe_class ORDER BY sort, code"):
        c = clean({"code": r["code"], "description": r["description"], "material": r["material"], "tube_standard": r["tube_standard"], "joining": r["joining"],
                   "connection": r["connection"], "gasket": r["gasket"], "surface_finish_ra_um": r["surface_finish_ra_um"], "rating": r["rating"],
                   "limits": json.loads(r["limits"] or "[]"), "services": json.loads(r["services"] or "[]"), "hygienic": bool(r["hygienic"]), "note": r["note"], "origin": r["origin"]})
        c["dn"] = {str(d["dn"]): {"od_mm": d["od_mm"], "wall_mm": d["wall_mm"]} for d in db.rows("SELECT * FROM pipe_class_dn WHERE pipe_class = ? ORDER BY dn", (r["code"],))}
        pm["pipe_classes"].append(c)
    seen_typ = {}
    for r in db.rows("SELECT l.*, s.number AS stream_number, mc.code AS master_code FROM line l LEFT JOIN stream s ON s.id = l.stream_id "
                     "LEFT JOIN operating_case mc ON mc.id = l.master_case_id WHERE l.status = 'active' ORDER BY l.sort, l.number"):
        inline = [db.tag(x["sub_equipment_id"]) for x in db.rows("SELECT sub_equipment_id FROM line_inline WHERE line_id = ? ORDER BY sort", (r["id"],))]
        values = {}
        for v in db.rows("SELECT oc.code AS case_code, v.* FROM line_value v JOIN operating_case oc ON oc.id = v.case_id WHERE v.line_id = ? ORDER BY oc.sort, v.property", (r["id"],)):
            if v["status"] == "suggested":
                continue                                   # the balance gives them again at the next load
            values.setdefault(v["case_code"], {})[v["property"]] = [v["value"], v["uom"], v["status"], v["source"] or ""]
        d = clean({"number": r["number"], "line_client": r["line_client"], "from": r["from_ref"], "to": r["to_ref"], "service": r["service"], "fluid": r["fluid"],
                   "pipe_class": r["pipe_class"], "dn": r["dn"], "rank": r["rank"] if r["rank"] != "main" else None, "stream": r["stream_number"],
                   "fraction": r["fraction"] if r["fraction"] != 1 else None, "utility": r["utility"], "inline": inline, "insulation": r["insulation"],
                   "insulation_thickness": r["insulation_thickness"], "tracing": r["tracing"], "design_pressure": r["design_pressure"],
                   "design_temperature": r["design_temperature"], "test": r["test"], "master_case": r["master_code"], "note": r["note"], "values": values})
        if r["typical_code"]:
            key = (r["typical_code"], r["sort"])
            eid = db.scalar("SELECT equipment_id FROM sub_equipment WHERE id = ?", (r["from_sub_equipment_id"] or r["to_sub_equipment_id"],)) \
                if (r["from_sub_equipment_id"] or r["to_sub_equipment_id"]) else (r["from_equipment_id"] or r["to_equipment_id"])
            if key not in seen_typ:
                roles = {}
                for side in ("from", "to"):
                    sid = r[f"{side}_sub_equipment_id"]
                    if sid:
                        role, noz = db.scalar("SELECT role FROM sub_equipment WHERE id = ?", (sid,)), r[f"{side}_nozzle"]
                        roles[side] = f"{r['typical_code']}.{role}:{noz}"
                    elif r[f"{side}_port"]:
                        roles[side] = f"port:{r[f'{side}_port']}"
                d.update({"typical": r["typical_code"], "from": roles.get("from", r["from_ref"]), "to": roles.get("to", r["to_ref"])})
                d.pop("number", None)
                d["inline"] = [f"{r['typical_code']}.{db.scalar('SELECT role FROM sub_equipment WHERE id = ?', (x['sub_equipment_id'],))}"
                               for x in db.rows("SELECT sub_equipment_id FROM line_inline WHERE line_id = ? ORDER BY sort", (r["id"],))] or None
                d = clean(d)
                d["numbers"] = {}
                seen_typ[key] = d
                pm["lines"].append(d)
            seen_typ[key]["numbers"][str(eid)] = r["number"]
            continue
        pm["lines"].append(d)
    return clean(pm) | {"lines": pm["lines"]}


def dump_balance(db, cases) -> dict:
    bal = {"level": "BAL", "cases": cases, "properties": [], "substances": [], "streams": {}, "consumptions": {}}
    for p in db.rows("SELECT * FROM stream_property WHERE project = 1 ORDER BY sort, code"):
        bal["properties"].append({"code": p["code"], "name": p["name"], "uom": p["uom"], "sort": p["sort"]})
    for s in db.rows("SELECT * FROM substance ORDER BY sort, code"):
        bal["substances"].append({"code": s["code"], "name": s["name"]})
    for v in db.rows("SELECT s.number, oc.code AS case_code, v.property, v.value, v.source FROM stream_value v JOIN stream s ON s.id = v.stream_id "
                     "JOIN operating_case oc ON oc.id = v.case_id ORDER BY s.number, oc.sort, v.property"):
        val = v["value"]
        try:
            val = float(val)
            val = int(val) if val == int(val) else val
        except ValueError:
            pass
        bal["streams"].setdefault(v["number"], {}).setdefault(v["case_code"], {})[v["property"]] = val if v["source"] == "calc" else [val, v["source"]]
    for c in db.rows("SELECT s.number, oc.code AS case_code, su.code AS substance, c.mass_fraction, c.source FROM stream_composition c "
                     "JOIN stream s ON s.id = c.stream_id JOIN operating_case oc ON oc.id = c.case_id JOIN substance su ON su.id = c.substance_id "
                     "ORDER BY s.number, oc.sort, su.sort"):
        comp = bal["streams"].setdefault(c["number"], {}).setdefault(c["case_code"], {}).setdefault("composition", {})
        comp[c["substance"]] = c["mass_fraction"] if c["source"] == "calc" else [c["mass_fraction"], c["source"]]
    for u in db.rows("SELECT uc.equipment_id, oc.code AS case_code, ut.code AS utility, uc.value, uc.source FROM utility_consumption uc "
                     "JOIN operating_case oc ON oc.id = uc.case_id JOIN utility ut ON ut.id = uc.utility_id JOIN equipment e ON e.id = uc.equipment_id "
                     "WHERE e.status = 'active' ORDER BY uc.equipment_id, oc.sort, ut.sort"):
        bal["consumptions"].setdefault(str(u["equipment_id"]), {}).setdefault(u["case_code"], {})[u["utility"]] = \
            u["value"] if u["source"] == "calc" else [u["value"], u["source"]]
    return bal


def main():
    ap = argparse.ArgumentParser(description="project database -> model files (recovery / test)")
    ap.add_argument("root")
    ap.add_argument("-o", "--out")
    a = ap.parse_args()
    db = ProjectDB(Path(a.root))
    out = Path(a.out) if a.out else db.root / "dump"
    names = {"bfd": "bfd_model.json", "pfd": "pfd_model.json", "ctrl": "ctrl_model.json", "bal": "balance_model.json", "team": "team_model.json",
             "piping": "piping_model.json"}
    for key, model in dump(db).items():
        p = out / names[key]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(model, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Written: {p}")


if __name__ == "__main__":
    main()
