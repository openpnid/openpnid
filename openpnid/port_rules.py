"""0.15.79 (point 65 of the list; decision 2: both ways, chosen at the Connect) — the rules of the
process and utility ports of a typical, outside, for every instance:

    nozzle_each   {"mode": "nozzle_each", "host": "30010TK001", "role": "outlet"}: a nozzle of that role on the object of the plant for
                  every instance, and a line from it to <instance id>:PORT (the other way for a port 'out': the outlets of every
                  instance into one tank)
    header        {"mode": "header", "line": "0012", "equipment": 4}: a branch from the header line 0012 for every instance — a tee (TEE)
                  in the header for each one (0.15.86, decided: a tap carries a mounted object, never a line), in the equipment
                  `equipment` of the plant (default: the equipment of the object at an end of the header), and the branch line from
                  its third nozzle to <instance id>:PORT (the other way for a port 'out'). In two steps: the tees first (the Load of
                  the PFD model gives them their tags), then the lines (run_sync does both). The header keeps its number on its last
                  piece; the pieces before each tee are new lines marked "header_of".

The rule is kept in the port record of the PFD model, next to the port. What a rule makes is written in the model files like what is
made by hand — the nozzle in the components of the host (PFD model) and the line in the lines (piping model) — with the mark "rule": "<TYPICAL>.<PORT>#<instance id>", so that it is found again and never made twice; the Load gives
the line its number and the tap its name as always. A line written by hand at <instance id>:PORT wins over the rule on that instance.
sync() writes what is missing (an instance added later included); it never takes anything away.

The signal and power rule same_source is made by the Load itself (db._port_rule_rows): a connection lives in the database only.
"""

from __future__ import annotations

import re

from .i18n import _

PROCESS_MODES = ("nozzle_each", "header")


def mark(typical: str, port: str, eid) -> str:
    return f"{typical}.{port}#{eid}"


def _hosts(pfd: dict) -> dict:
    """The objects of the plant (not of a typical, not of an instance) by tag."""
    out = {}
    for e in pfd.get("equipment", []) or []:
        if isinstance(e, dict) and not e.get("typical"):
            for s in e.get("sub", []) or []:
                if isinstance(s, dict) and s.get("tag"):
                    out[str(s["tag"])] = s
    return out


def _line_number(ln: dict):
    try:
        return int(ln.get("number"))
    except (TypeError, ValueError):
        return None


def _next_nozzle(comps: list) -> str:
    nums = [int(m[1]) for c in comps if isinstance(c, dict) for m in [re.fullmatch(r"N(\d+)", str(c.get("name") or ""))] if m]
    return f"N{max(nums + [0]) + 1}"


def plan(pfd: dict, piping: dict) -> list[dict]:
    """What the rules of the ports still have to make: [{typical, port, eid, instance, mode, rule, port_rec}] — an active instance (with
    its id) whose port has a process rule, no line of the rule and no line written by hand."""
    out = []
    lines = [ln for ln in piping.get("lines", []) or [] if isinstance(ln, dict)]
    marks = {str(ln.get("rule")) for ln in lines if ln.get("rule")}
    for t in pfd.get("typicals", []) or []:
        if not isinstance(t, dict):
            continue
        for p in t.get("ports", []) or []:
            rule = p.get("rule") if isinstance(p, dict) else None
            if not isinstance(rule, dict) or rule.get("mode") not in PROCESS_MODES:
                continue
            for e in pfd.get("equipment", []) or []:
                if not (isinstance(e, dict) and e.get("typical") == t.get("code") and e.get("id") is not None):
                    continue
                ref = f"{e['id']}:{p['code']}"
                if mark(t["code"], p["code"], e["id"]) in marks:
                    continue
                if any(not ln.get("typical") and not ln.get("rule") and ref in (str(ln.get("from") or "").strip(), str(ln.get("to") or "").strip()) for ln in lines):
                    continue                                         # by hand: the hand wins
                out.append({"typical": t["code"], "port": p["code"], "eid": e["id"], "instance": e.get("name") or "", "mode": rule["mode"],
                            "rule": rule, "port_rec": p})
    return out


def header_line(piping: dict, number) -> dict | None:
    """The line of the plant with that number (the last piece of a header keeps it)."""
    try:
        n = int(str(number).strip().upper().lstrip("L"))
    except (TypeError, ValueError):
        return None
    return next((ln for ln in piping.get("lines", []) or [] if isinstance(ln, dict) and not ln.get("typical") and _line_number(ln) == n), None)


def _equipment_of_tag(pfd: dict, tag: str):
    for e in pfd.get("equipment", []) or []:
        if isinstance(e, dict) and not e.get("typical") and any(isinstance(s, dict) and str(s.get("tag") or "") == tag for s in e.get("sub", []) or []):
            return e
    return None


def header_holder(pfd: dict, piping: dict, rule: dict):
    """The equipment of the plant that holds the tees of a header rule: `equipment` of the rule, else the equipment of the object at
    an end of the header line (from first). None: nobody (a header between two battery limits) — the rule has to name it."""
    if rule.get("equipment") not in (None, ""):
        return next((e for e in pfd.get("equipment", []) or [] if isinstance(e, dict) and not e.get("typical") and str(e.get("id")) == str(rule["equipment"])), None)
    ln = header_line(piping, rule.get("line"))
    for side in ("from", "to"):
        ref = str((ln or {}).get(side) or "")
        if ":" in ref:
            e = _equipment_of_tag(pfd, ref.split(":", 1)[0])
            if e is not None:
                return e
    return None


def tee_of(pfd: dict, mk: str):
    """(equipment, TEE record) a header rule made for an instance, or (None, None)."""
    for e in pfd.get("equipment", []) or []:
        if isinstance(e, dict) and not e.get("typical"):
            for s in e.get("sub", []) or []:
                if isinstance(s, dict) and s.get("class") == "TEE" and s.get("rule") == mk:
                    return e, s
    return None, None


def _header_step(w: dict, pfd: dict, piping: dict, changes: list, keys: set) -> bool:
    """One instance of a header rule: the tee first, the lines once the tee has its tag. True: the tee waits for its Load."""
    rule, p, mk = w["rule"], w["port_rec"], mark(w["typical"], w["port"], w["eid"])
    head = header_line(piping, rule.get("line"))
    if head is None:
        raise ValueError(_("rule of the port {typical}.{port}: there is no line {line} of the plant — choose the header again").format(
            typical=w["typical"], port=w["port"], line=rule.get("line")))
    eq, tee = tee_of(pfd, mk)
    if tee is None:
        eq = header_holder(pfd, piping, rule)
        if eq is None:
            raise ValueError(_("rule of the port {typical}.{port}: the header {line} joins no object of the plant — name the equipment that holds its tees").format(
                typical=w["typical"], port=w["port"], line=rule.get("line")))
        name = _("Tee of {line} for #{id} {instance}").format(line=rule.get("line"), id=w["eid"], instance=w["instance"]).strip()
        eq.setdefault("sub", []).append({"class": "TEE", "name": name, "behaviour": "fitting", "rule": mk,
                                         "components": [{"name": "N1", "kind": "nozzle", "role": "port_1", "direction": "in"},
                                                        {"name": "N2", "kind": "nozzle", "role": "port_2", "direction": "out"},
                                                        {"name": "N3", "kind": "nozzle", "role": "port_3", "direction": "bidir"}]})
        keys.add("pfd")
        changes.append(_("tee '{name}' in the header {line} (equipment {equipment})").format(name=name, line=rule.get("line"), equipment=eq.get("name")))
        return True
    if not tee.get("tag"):
        return True
    t = tee["tag"]
    lines = piping.setdefault("lines", [])
    if not any(isinstance(ln, dict) and str(ln.get("to") or "") == f"{t}:N1" for ln in lines):
        stub = {k: v for k, v in head.items() if k not in ("number", "to", "inline", "taps", "tap_next", "values", "stream", "fraction", "utility", "rule", "header_of")}
        stub["from"], stub["to"], stub["header_of"] = head.get("from"), f"{t}:N1", mk
        head["from"] = f"{t}:N2"
        lines.insert(lines.index(head), stub)
        changes.append(_("tee {tee} inserted in the header {line}").format(tee=t, line=rule.get("line")))
    ref = f"{w['eid']}:{w['port']}"
    ln = {"from": ref, "to": f"{t}:N3"} if p.get("direction") == "out" else {"from": f"{t}:N3", "to": ref}
    svc = p.get("service") or head.get("service")
    if svc:
        ln["service"] = svc
    if p.get("size") not in (None, ""):
        ln["dn"] = p["size"]
    for k in ("fluid", "pipe_class", "insulation", "insulation_thickness", "tracing", "design_pressure", "design_temperature", "test"):
        if head.get(k) not in (None, ""):
            ln[k] = head[k]
    ln["rule"] = mk
    lines.append(ln)
    keys.add("piping")
    changes.append(_("line {frm} → {to} for #{id} {instance} (rule of the port {port})").format(frm=ln["from"], to=ln["to"], id=w["eid"],
                                                                                                instance=w["instance"], port=w["port"]))
    return False


def sync(db, pfd: dict, piping: dict) -> tuple[list[str], set]:
    """Writes into the model data what plan() lists. Returns (changes, model keys changed). A rule whose host is not there
    raises ValueError with what to do. A header rule writes its tees first; their lines come at the next call, after the Load of the
    PFD model (pending() says whether one waits)."""
    changes, keys = [], set()
    hosts = _hosts(pfd)
    lines = piping.setdefault("lines", [])
    for w in plan(pfd, piping):
        rule, p, mk = w["rule"], w["port_rec"], mark(w["typical"], w["port"], w["eid"])
        ref = f"{w['eid']}:{w['port']}"
        if rule.get("mode") == "header":                         # 0.15.86
            _header_step(w, pfd, piping, changes, keys)
            continue
        host = hosts.get(str(rule.get("host") or ""))
        if host is None:
            raise ValueError(_("rule of the port {typical}.{port}: {host} is not an object of the plant (outside the typicals) — choose the host again")
                             .format(typical=w["typical"], port=w["port"], host=rule.get("host")))
        comps = host.setdefault("components", [])
        comp = next((c for c in comps if isinstance(c, dict) and c.get("rule") == mk), None)
        if comp is None:
            comp = {"name": _next_nozzle(comps), "kind": "nozzle", "role": rule.get("role") or "outlet", "rule": mk}
            comps.append(comp)
            keys.add("pfd")
            changes.append(_("{host}: nozzle {name} ({role}) for #{id} {instance}").format(host=host["tag"], name=comp["name"], role=comp["role"],
                                                                                          id=w["eid"], instance=w["instance"]))
        end = f"{host['tag']}:{comp['name']}"
        ln = {"from": ref, "to": end} if p.get("direction") == "out" else {"from": end, "to": ref}
        if p.get("service"):
            ln["service"] = p["service"]
        if p.get("size") not in (None, ""):
            ln["dn"] = p["size"]
        ln["rule"] = mk
        lines.append(ln)
        keys.add("piping")
        changes.append(_("line {frm} → {to} for #{id} {instance} (rule of the port {port})").format(frm=ln["from"], to=ln["to"], id=w["eid"],
                                                                                                    instance=w["instance"], port=w["port"]))
    return changes, keys


def pending(pfd: dict, piping: dict) -> bool:
    """A header rule whose tee is written but not its lines yet (they need the tag the Load of the PFD model gives the tee)."""
    for w in plan(pfd, piping):
        if w["rule"].get("mode") == "header":
            _eq, tee = tee_of(pfd, mark(w["typical"], w["port"], w["eid"]))
            if tee is not None:
                return True
    return False


def run_sync(ws, preview: bool) -> tuple[list[str], set]:
    """0.15.86: sync() on the files of an operation, the two steps of a header included: the tees written and the PFD model loaded,
    then the lines written and the piping model loaded. preview: what the first step writes, and the lines of the second said in words."""
    import copy
    saved = {k: copy.deepcopy(ws.data(k)) for k in ("pfd", "piping")}
    try:
        changes, keys = sync(ws.db, ws.data("pfd"), ws.data("piping"))
    except ValueError:
        for k, v in saved.items():
            ws.models.files[k].data = v
        raise
    if preview:
        later = pending(ws.data("pfd"), ws.data("piping"))
        for k, v in saved.items():
            ws.models.files[k].data = v
        if later:
            changes.append(_("then, after the Load of the PFD model: each tee inserted in the header and the branch to its instance"))
        return changes, keys
    return changes, keys
