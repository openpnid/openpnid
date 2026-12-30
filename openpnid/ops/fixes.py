"""0.15.47 (point 50) —
the corrections the program can propose.

Where a message of the Load, of the Status or of the Check has a remedy that is certain (or a short list of candidates), the
program proposes it — never by itself, never silently: find() lists the corrections with the exact changes (file, record, before →
after), the operation `fix` carries one out after the person (or an AI, with its preview) chose; the files are saved by the same
ModelFile (versions, audit line, session) and loaded again. Where there is no candidate, the message stays as it is.

Kinds of the first version:
    port_case     a port of a typical written in lower case ('Vent'): renamed in capitals, the lines and connections that name it follow
    line_port     a line names a port its typical has not: the same in capitals, or a choice among the ports of the typical
    port_twice    a port written twice (HW in, HW out): two codes proposed (HWS / HWR, else HW_IN / HW_OUT), the lines follow by direction
    roles         roles of components outside the catalog of their class: a table, one row per component, ticked rows only
    line_role     a line names a nozzle by a role the catalog renamed for its class (EV …:steam_in → heating_in)
    orphans       what the model files name although it is gone (the consumptions of a deleted equipment…): Clean orphans
    piping_load   an instance without the lines of its typical (the piping model loaded before the instance was born): Load it
    typical_source 0.15.64 (point 59.4): a CALC input / LOOP pv of a typical that reads the object of one instance: the role instead
    make_port     0.15.78 (point 65): a CALC input / LOOP pv of a typical that reads a sensor of the plant: a signal port of the typical,
                  the readers on port:CODE, and the rule 'one source for every instance' with that sensor
    port_rules    0.15.79 (point 65): an instance open at a port that has a process rule (born after the rule): what the rule makes for it
    mount_inline  0.15.59 (point 56): an object mounted AND in a line: the mount taken away (the line stays as it is)
    fail_position 0.15.58 (point 55): the XV without fail position (born before XV were born FC): FC (fail close) to all of them
    part_changed  0.15.68 (point 60): a part changed in its catalog: update the objects from the catalog, or keep the project's data
    part_modified 0.15.68: an object changed after it took its part: back to the part's values, or unlink it

Never proposed: tags, line numbers, values of the process, anything that asks an engineering choice without candidates.
"""

from __future__ import annotations

import difflib
import re

from ..db import PORT_CODE_RE, ProjectDB, class_roles, suggest_role
from ..i18n import _
from .core import OpError, op

KINDS = ("port_case", "line_port", "port_twice", "roles", "line_role", "orphans", "piping_load", "fail_position", "mount_inline", "typical_source", "make_port", "port_rules",
         "part_changed", "part_modified")
MODEL_FILES = {"pfd": "pfd_model.json", "piping": "piping_model.json", "ctrl": "ctrl_model.json", "bal": "balance_model.json"}


def _good_code(code: str) -> str:
    return re.sub(r"[^A-Z0-9_]", "_", str(code).upper()).lstrip("_0123456789") or "PORT"


def _typicals(pfd: dict) -> dict:
    return {t.get("code"): t for t in pfd.get("typicals", []) or [] if isinstance(t, dict) and t.get("code")}


def _instances(pfd: dict, code: str) -> set:
    return {str(e.get("id")) for e in pfd.get("equipment", []) or [] if isinstance(e, dict) and e.get("typical") == code and e.get("id") is not None}


def _line_name(ln: dict, i: int) -> str:
    if ln.get("typical"):
        return _("line {local} of the typical {code}").format(local=ln.get("local") or f"#{i + 1}", code=ln["typical"])
    if ln.get("number"):
        return _("line {number}").format(number=f"{int(ln['number']):04d}" if str(ln["number"]).isdigit() else ln["number"])
    return _("line {frm} → {to}").format(frm=ln.get("from") or "?", to=ln.get("to") or "?")


def _wanted(side: str, typical_line: bool) -> tuple:
    """The directions a port must have to be the end `side` of a line: inside a typical the line leaves an 'in' port; outside, a
    line that starts at an instance leaves through an 'out' port."""
    flows_from_port = (side == "from")
    if typical_line:
        return ("in", "bidir") if flows_from_port else ("out", "bidir")
    return ("out", "bidir") if flows_from_port else ("in", "bidir")


def _ranked_ports(ports: list, bad: str, side: str, typical_line: bool) -> list:
    """The codes of the ports of a typical for a line end that names `bad`: those of the right direction first, the most similar
    first; then the others."""
    want = _wanted(side, typical_line)

    def key(p):
        code = str(p.get("code") or "")
        sim = difflib.SequenceMatcher(None, bad.upper(), code.upper()).ratio()
        return (0 if p.get("direction") in want else 1, -sim, code)
    out = []
    for p in sorted((p for p in ports if isinstance(p, dict) and p.get("code")), key=key):
        if str(p.get("code")) not in out:
            out.append(str(p.get("code")))
    return out


class Finder:
    """Looks at the model files (as dicts) and at the database for what has a remedy."""

    def __init__(self, db: ProjectDB, data: dict):
        self.db = db
        self.pfd = data.get("pfd") or {}
        self.piping = data.get("piping") or {}
        self.ctrl = data.get("ctrl") or {}
        self.bal = data.get("bal") or {}
        self.ccat = getattr(db, "ccat", None) or {}

    def all(self) -> list[dict]:
        out = []
        for fn in (self.port_case, self.port_twice, self.line_port, self.line_role, self.roles, self.orphans, self.piping_load, self.fail_position, self.mount_inline, self.typical_source,
                   self.make_port, self.port_rules, self.parts):
            try:
                out += fn()
            except Exception:          # noqa: BLE001 — a file in a shape the finder does not know: no proposal, the message stays
                continue
        return out

    # ------------------------------------------------------------------------------------------------- ports
    def port_case(self) -> list[dict]:
        out = []
        for code, t in _typicals(self.pfd).items():
            codes = [str(p.get("code") or "") for p in t.get("ports", []) or [] if isinstance(p, dict)]
            for pc in codes:
                if not pc or PORT_CODE_RE.match(pc):
                    continue
                good = _good_code(pc)
                if good in codes:
                    continue                      # the code in capitals is another port: no certain remedy
                out.append({"id": f"port_case:{code}:{pc}", "kind": "port_case", "typical": code, "old": pc, "new": good,
                            "title": _("typical {code}: port '{port}' → {good}").format(code=code, port=pc, good=good),
                            "message": _("the code of a port is in capitals: {port} becomes {good}, and the lines and connections that name it "
                                         "follow").format(port=pc, good=good),
                            "needles": [code, f"'{pc}'"], "choices": []})
        return out

    def port_twice(self) -> list[dict]:
        out = []
        services = {str(s.get("code")) for s in self.piping.get("services", []) or [] if isinstance(s, dict)}
        services |= {r[0] for r in self.db.con.execute("SELECT code FROM line_service")} if self._has_table("line_service") else set()
        for code, t in _typicals(self.pfd).items():
            ports = [p for p in t.get("ports", []) or [] if isinstance(p, dict)]
            seen = {}
            for i, p in enumerate(ports):
                seen.setdefault(str(p.get("code") or ""), []).append(i)
            for pc, idx in seen.items():
                if not pc or len(idx) < 2:
                    continue
                taken = {str(p.get("code")) for p in ports}
                props = []
                for i in idx:
                    p = ports[i]
                    svc = str(p.get("service") or "").upper()
                    d = p.get("direction")
                    if svc and svc != pc and PORT_CODE_RE.match(svc):
                        new = svc
                    elif d in ("in", "out") and f"{pc}S" in services and f"{pc}R" in services:
                        new = f"{pc}S" if d == "in" else f"{pc}R"
                    else:
                        new = f"{pc}_IN" if d == "in" else f"{pc}_OUT" if d == "out" else f"{pc}_{len(props) + 1}"
                    while new in taken or new in [x["new"] for x in props]:
                        new += "_2"
                    props.append({"index": i, "direction": d, "new": new})
                out.append({"id": f"port_twice:{code}:{pc}", "kind": "port_twice", "typical": code, "old": pc, "ports": props,
                            "title": _("typical {code}: port {port} written twice → {codes}").format(code=code, port=pc, codes=" / ".join(x["new"] for x in props)),
                            "message": _("each port needs its own code; the lines that name {port} follow by their direction (a line that leaves "
                                         "the typical takes the out port)").format(port=pc),
                            "needles": [code, pc, "twice"], "choices": []})
        return out

    def _has_table(self, name: str) -> bool:
        return bool(self.db.scalar("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)))

    def line_port(self) -> list[dict]:
        out = []
        typs = _typicals(self.pfd)
        inst = {}
        for code in typs:
            for eid in _instances(self.pfd, code):
                inst[eid] = code
        for i, ln in enumerate(self.piping.get("lines", []) or []):
            if not isinstance(ln, dict):
                continue
            for side in ("from", "to"):
                v = str(ln.get(side) or "").strip()
                left, sep, right = v.rpartition(":")
                if not sep:
                    continue
                code = ln.get("typical") if left == "port" and ln.get("typical") else inst.get(left) if left.isdigit() and not ln.get("typical") else None
                if not code or code not in typs:
                    continue
                ports = [p for p in typs[code].get("ports", []) or [] if isinstance(p, dict)]
                codes = [str(p.get("code")) for p in ports]
                if right in codes:
                    continue
                same = [c for c in codes if c.upper() == right.upper()]
                if len(same) == 1 and right.upper() != right:
                    ranked = same
                else:
                    good = _good_code(right)
                    if any(f["kind"] == "port_case" and f["typical"] == code and f["new"] == good for f in self.port_case()) and right.upper() != right:
                        continue                                   # the port itself is being renamed: that fix carries the line
                    ranked = _ranked_ports(ports, right, side, bool(ln.get("typical")))
                if not ranked:
                    continue
                head = f"{left}:" if left != "port" else "port:"
                out.append({"id": f"line_port:{i}:{side}:{v}", "kind": "line_port", "index": i, "side": side, "old": v, "typical": code, "line_name": _line_name(ln, i),
                            "choices": [head + c for c in ranked], "certain": len(ranked) == 1,
                            "title": _("{line}: {side} {ref} → {new}").format(line=_line_name(ln, i), side=side, ref=v, new=head + ranked[0]),
                            "message": _("the typical {code} has no port '{port}'; its ports: {ports}").format(code=code, port=right, ports=", ".join(codes) or "—"),
                            "needles": [code, f"'{right}'"]})
        return out

    # ------------------------------------------------------------------------------------------------- roles
    def _items(self):
        """(where, class, item record, owner) of every object of the PFD model: plain items by tag, objects of a typical CODE.role."""
        for e in self.pfd.get("equipment", []) or []:
            if not isinstance(e, dict):
                continue
            for s in e.get("sub", []) or []:
                if isinstance(s, dict):
                    yield (s.get("tag") or s.get("name") or "?"), str(s.get("class") or ""), s, e
        for code, t in _typicals(self.pfd).items():
            for s in t.get("sub", []) or []:
                if isinstance(s, dict):
                    yield f"{code}.{s.get('role')}", str(s.get("class") or ""), s, t

    def roles(self) -> list[dict]:
        rows = []
        for where, cls, s, _owner in self._items():
            allowed = class_roles(self.ccat, cls)
            if allowed is None:
                continue
            for comp in s.get("components", []) or []:
                if not isinstance(comp, dict):
                    continue
                role = str(comp.get("role") or "").strip()
                if not role or role in allowed:
                    continue
                instead = ((self.ccat.get("roles", {}) or {}).get(role) or {}).get("replaced_by")
                if instead and instead in allowed:
                    continue                                # the Load renames it (0.15.27)
                rows.append({"row": f"{where}|{comp.get('name')}", "where": where, "class": cls, "component": str(comp.get("name") or ""),
                             "role": role, "proposed": suggest_role(self.ccat, cls, role), "options": sorted(allowed)})
        if not rows:
            return []
        hinted = sum(1 for r in rows if r["proposed"])
        return [{"id": "roles", "kind": "roles", "rows": rows, "choices": [],
                 "title": _("{n} role(s) of components outside the catalog of their class ({k} with a proposal)").format(n=len(rows), k=hinted),
                 "message": _("tick the rows to change and choose the role from the list of the class; the rows not ticked stay as they are"),
                 "needles": ["not a role of"], "codes": ["component.component", "component.typical", "component.component_role_expected_class",
                                                    "component.component_role_component_catalog"],   # component.typical: what code_of gives today to the
                                                    # finding '{where}: component {name}: {problem}' of an object of a typical (0.16.11 note)
                 "any_names": sorted({r["where"].partition(".")[0] if "." in r["where"] else r["where"] for r in rows})}]   # the Check names a typical, not CODE.role

    def line_role(self) -> list[dict]:
        out = []
        typs = _typicals(self.pfd)
        for i, ln in enumerate(self.piping.get("lines", []) or []):
            if not isinstance(ln, dict):
                continue
            for side in ("from", "to"):
                v = str(ln.get(side) or "").strip()
                left, sep, right = v.rpartition(":")
                if not sep or left == "port" or left.isdigit():
                    continue
                cls = None
                comps = None
                if ln.get("typical") and "." in left:
                    code, _dot, role = left.partition(".")
                    s = next((s for s in (typs.get(code) or {}).get("sub", []) or [] if isinstance(s, dict) and s.get("role") == role), None)
                    if s:
                        cls = str(s.get("class") or "")
                        sid = self.db.scalar("SELECT se.id FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id WHERE e.typical_code = ? "
                                             "AND se.role = ? AND se.status = 'active' ORDER BY e.n LIMIT 1", (code, role))
                        comps = [dict(c) for c in self.db.rows("SELECT name, role FROM component WHERE sub_equipment_id = ?", (sid,))] if sid else None
                else:
                    r = self.db.rows("SELECT se.id, se.class_code FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE t.tag15p = ? "
                                     "AND se.status = 'active'", (left,))
                    if r:
                        cls = r[0]["class_code"]
                        comps = [dict(c) for c in self.db.rows("SELECT name, role FROM component WHERE sub_equipment_id = ?", (r[0]["id"],))]
                new = ProjectDB.ROLE_RENAMES.get(cls or "", {}).get(right)
                if not new:
                    continue
                if comps is not None and any(isinstance(c, dict) and right in (c.get("name"), c.get("role")) for c in comps):
                    continue                                # the old role is still there: nothing to follow
                out.append({"id": f"line_role:{i}:{side}:{v}", "kind": "line_role", "index": i, "side": side, "old": v, "choices": [f"{left}:{new}"], "line_name": _line_name(ln, i),
                            "certain": True, "title": _("{line}: {side} {ref} → {new}").format(line=_line_name(ln, i), side=side, ref=v, new=f"{left}:{new}"),
                            "message": _("the catalog renamed the role {old} of class {cls}: {new}").format(old=right, cls=cls, new=new),
                            "needles": [left, f"'{right}'"]})
        return out

    # ------------------------------------------------------------------------------------------------- actions
    def orphans(self) -> list[dict]:
        from .removal import Orphans, live_tags
        found = Orphans(self.pfd, self.piping, self.ctrl, self.bal, live_tags(self.db)).find()
        if not found:
            return []
        return [{"id": "orphans", "kind": "orphans", "choices": [], "link": "/orphans", "items": [f"{f.where}: {f.action}" for f in found],
                 "title": _("{n} orphan reference(s) in the model files: Clean orphans").format(n=len(found)),
                 "message": _("they name what is gone (an equipment, an instance or a stream deleted with an older program); Clean orphans takes them "
                              "out into the trash, after its own confirmation"),
                 "needles": ["Clean orphans"], "codes": ["orphans.orphan_reference_model_files_what"]}]

    def piping_load(self) -> list[dict]:
        out = []
        per_typ = {}
        for ln in self.piping.get("lines", []) or []:
            if isinstance(ln, dict) and ln.get("typical") and ln.get("from") and ln.get("to"):
                per_typ[ln["typical"]] = per_typ.get(ln["typical"], 0) + 1
        for code, k in per_typ.items():
            for e in self.db.rows("SELECT id, name, n FROM equipment WHERE typical_code = ? AND status = 'active' ORDER BY n", (code,)):
                have = self.db.scalar("SELECT COUNT(DISTINCT l.id) FROM line l WHERE l.status = 'active' AND l.from_typical = 1 AND ("
                                      "l.from_equipment_id = ? OR l.to_equipment_id = ? OR l.from_sub_equipment_id IN (SELECT id FROM sub_equipment WHERE equipment_id = ?) "
                                      "OR l.to_sub_equipment_id IN (SELECT id FROM sub_equipment WHERE equipment_id = ?))", (e["id"],) * 4) or 0
                if have < k:
                    out.append({"id": f"piping_load:{e['id']}", "kind": "piping_load", "equipment": e["id"], "choices": [],
                                "title": _("{name} (typical {code} #{n}): {k} line(s) of the typical not in the database — Load the piping model").format(
                                    name=e["name"], code=code, n=e["n"], k=k - have),
                                "message": _("the instance was born after the last Load of the piping model; the Load draws its lines from the typical"),
                                "needles": [code, "Load the piping model"]})
        return out


    # ------------------------------------------------------------------------------------------- defaults (0.15.58)
    def _no_default(self):
        """(where, class, record, key, value) of every object of the PFD model without a value its class gives by default to the
        new ones (XV: fail_position FC)."""
        from ..db import attr_defaults
        for where, cls, s, _owner in self._items():
            for key, value in attr_defaults(cls.upper(), s.get("attrs") if isinstance(s.get("attrs"), dict) else {}).items():   # 0.15.62: FL with a motor
                v = (s.get("attrs") or {}).get(key) if isinstance(s.get("attrs"), dict) else None
                if isinstance(v, list):
                    v = v[0] if v else None
                elif isinstance(v, dict):
                    v = v.get("value", v.get("design"))
                if v in (None, ""):
                    yield where, cls, s, key, value

    def fail_position(self) -> list[dict]:
        todo = [(w, c, k, v) for w, c, _s, k, v in self._no_default() if k == "fail_position"]
        if not todo:
            return []
        values = sorted({v for *_r, v in todo})
        value = " / ".join(values)
        return [{"id": "fail_position", "kind": "fail_position", "choices": [], "items": [f"{w}: {v}" for w, _c, _k, v in todo], "certain": True,
                 "title": _("put {value} to the {n} {cls} without fail position").format(value=value, n=len(todo), cls="/".join(sorted({c for _w, c, *_r in todo}))),
                 "message": _("the new XV are born FC (fail close), those with a motor or an electric actuator FL (fail last); these were made before — "
                              "change the ones that must open (FO) in their form afterwards"),
                 "needles": ["XV", "no fail_position"]}]


    def parts(self) -> list[dict]:
        """0.15.68 (point 60): a part changed in its catalog, an object changed after it took its part."""
        return _part_fixes(self.db)

    # ------------------------------------------------------------------------------------------- mounted and in line (0.15.59)
    def _mount_record(self, tag: str):
        """The record that says an object is mounted on a nozzle: (where, record) — the plain item, or the object of its typical."""
        for e in self.pfd.get("equipment", []) or []:
            for x in e.get("sub", []) or [] if isinstance(e, dict) and not e.get("typical") else []:
                if isinstance(x, dict) and x.get("tag") == tag:
                    return tag, x
        r = self.db.rows("SELECT e.typical_code, se.role FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                         "JOIN equipment e ON e.id = se.equipment_id WHERE t.tag15p = ?", (tag,))
        if r and r[0]["typical_code"]:
            t = _typicals(self.pfd).get(r[0]["typical_code"]) or {}
            x = next((x for x in t.get("sub", []) or [] if isinstance(x, dict) and x.get("role") == r[0]["role"]), None)
            if x is not None:
                return f"{r[0]['typical_code']}.{r[0]['role']}", x
        return None, None

    def mount_inline(self) -> list[dict]:
        out, seen = [], set()
        for r in self.db.rows("SELECT m.item, m.host, m.host_kind, v.line FROM v_mounted m JOIN v_inline_item v ON v.tag15p = m.item"):
            if r["host_kind"] != "nozzle":
                continue
            where, rec = self._mount_record(r["item"])
            if rec is None or not str(rec.get("mounted_on") or "").strip() or where in seen:
                continue
            seen.add(where)
            out.append({"id": f"mount_inline:{where}", "kind": "mount_inline", "where": where, "choices": [], "certain": True,
                        "title": _("{where}: take away the mount on {host} — it stays in-line on line {line}").format(where=where, host=r["host"], line=r["line"]),
                        "message": _("an object is either crossed by a line or mounted on a nozzle; the line stays as it is, the nozzle {host} becomes free").format(host=r["host"]),
                        "needles": [r["item"], "is mounted on", "in-line on line"], "codes": ["mount.mounted_line_line_object_either"], "names": [r["item"]]})
        return out


    # ------------------------------------------------------------------------------- source of a typical in an instance (0.15.64)
    def typical_source(self) -> list[dict]:
        out = []
        for f in self.db.typical_source_findings():
            if not f["own"]:
                continue                                    # outside the typical: wanted (a common sensor), no correction
            what = f["what"]
            out.append({"id": f"typical_source:{f['typical']}.{f['role']}:{what}", "kind": "typical_source", "typical": f["typical"],
                        "role": f["role"], "what": what, "old": f["source"], "choices": [f["own"]], "certain": True,
                        "title": _("{typical}.{role}: {what} reads {old} → {new} (each instance its own)").format(
                            typical=f["typical"], role=f["role"], what=what, old=f["source"], new=f["own"]),
                        "message": _("{old} is an object of the instance {n}: written as the role of the typical, every instance reads its own").format(
                            old=f["source"], n=f["instance"]),
                        "needles": [f"{f['typical']}.{f['role']}", f["source"], "an object of the instance"],
                        "codes": ["typical.reads_object_instance_every_instance"], "names": [f"{f['typical']}.{f['role']}", f["source"]]})
        return out


    def port_rules(self) -> list[dict]:
        """0.15.79: the instances a process rule of a port has not reached yet (port_rules.plan), one correction per port."""
        from .. import port_rules as pr
        by = {}
        for w in pr.plan(self.pfd, self.piping):
            by.setdefault((w["typical"], w["port"]), []).append(w)
        out = []
        for (typ, port), ws_ in by.items():
            items = [f"#{w['eid']} {w['instance']}" for w in ws_]
            mode = ws_[0]["mode"]
            out.append({"id": f"port_rules:{typ}.{port}", "kind": "port_rules", "typical": typ, "port": port, "items": items, "certain": True,
                        "choices": ["apply"],
                        "title": _("port {typical}.port:{port}: the rule {mode} for {items}").format(typical=typ, port=port, mode=mode, items=", ".join(items)),
                        "message": _("the nozzle on the host and the line, as for the other instances"),
                        "needles": [f"port {typ}.port:{port} is open outside"], "codes": ["port.port_open_outside_connect_port"], "names": [f"{typ}.port:{port}"]})
        return out

    def make_port(self) -> list[dict]:
        """0.15.78 (point 65, decision 3): the readers of one sensor of the plant in one typical -> one port."""
        groups = {}
        for f in self.db.typical_source_findings():
            if not f["own"]:
                groups.setdefault((f["typical"], f["source"]), []).append(f)
        out = []
        for (typ, tag), fs in groups.items():
            t = _typicals(self.pfd).get(typ)
            if t is None:
                continue
            taken = {str(p.get("code") or "") for p in t.get("ports", []) or [] if isinstance(p, dict)}
            base = _good_code(re.sub(r"^\d+", "", tag))
            code, k = base, 2
            while code in taken:
                code, k = f"{base}_{k}", k + 1
            comp = next((x["component"] for x in fs if x.get("component")), None)
            if comp is None:                            # the measurement of the object: its signal component (sensor_signal first)
                r = self.db.rows("SELECT name FROM component WHERE sub_equipment_id = ? AND kind = 'signal' AND direction = 'out' "
                                 "ORDER BY (role = 'sensor_signal') DESC, id LIMIT 1", (fs[0]["source_id"],))
                comp = r[0]["name"] if r else None
            name = self.db.scalar("SELECT name FROM sub_equipment WHERE id = ?", (fs[0]["source_id"],)) or tag
            readers = [{"role": x["role"], "what": x["what"]} for x in fs]
            who = ", ".join(f"{x['role']} ({x['what']})" for x in readers)
            out.append({"id": f"make_port:{typ}:{tag}", "kind": "make_port", "typical": typ, "old": tag, "code": code, "component": comp,
                        "name": name, "readers": readers, "certain": True, "choices": [code],
                        "title": _("{typical}: {tag} read by {who} → a signal port {code} of the typical, with the rule 'one source for every instance'").format(
                            typical=typ, tag=tag, who=who, code=code),
                        "message": (_("the port {code} (signal, in) is added to {typical}; {who} read port:{code}; outside, every instance is joined to "
                                      "{source} by the rule of the port").format(code=code, typical=typ, who=who, source=f"{tag}:{comp}") if comp else
                                    _("the port {code} (signal, in) is added to {typical}; {who} read port:{code}; {tag} has no signal component: add it, "
                                      "then give the port its rule (Connect all instances…)").format(code=code, typical=typ, who=who, tag=tag)),
                        "needles": [typ, tag, "outside the typical"], "codes": ["typical.reads_outside_typical_signal_outside"], "names": [typ, tag]})
        return out


def _part_fixes(db) -> list[dict]:
    out = []
    for f in db.part_findings():
        if f["kind"] == "changed":
            out.append({"id": f"part_changed:{f['ref']}", "kind": "part_changed", "ref": f["ref"], "choices": ["update", "keep"], "items": f["items"],
                        "title": _("part {ref} changed in its catalog: update {n} object(s), or keep the project's data").format(ref=f["ref"], n=len(f["items"])),
                        "message": _("update: the objects take the attributes of the part as it is now (the values they had are kept and shown); keep: "
                                     "the project keeps its copy, and the warning goes away until the part changes again"),
                        "needles": ["part " + f["ref"], "changed in its catalog"], "codes": ["parts.part_changed_catalog_since_project"], "names": [f["ref"]]})
        elif f["kind"] == "modified":
            out.append({"id": f"part_modified:{f['items'][0]}", "kind": "part_modified", "ref": f["ref"], "item": f["items"][0], "keys": f["keys"],
                        "choices": ["restore", "unlink"], "items": f["keys"],
                        "title": _("{item}: back to the values of its part {ref}, or unlink it").format(item=f["items"][0], ref=f["ref"]),
                        "message": _("restore: {keys} take the values of the part again; unlink: the object keeps its values and is no longer from the catalog").format(keys=", ".join(f["keys"])),
                        "needles": [f["items"][0] + ":", "not as its part"], "codes": ["parts.part_says_changed_after_was"], "names": [f["items"][0]]})
    return out


def find(db, data: dict) -> list[dict]:
    """Every correction the program can propose now, from the model files `data` ({pfd, piping, ctrl, bal}) and the database."""
    return Finder(db, data).all()


def find_in(root) -> list[dict]:
    """The same, for a project folder (opens it, reads the model files)."""
    from ..webui.models import Models
    db = ProjectDB(root)
    try:
        m = Models(db)
        return find(db, {k: m.files[k].data for k in ("pfd", "piping", "ctrl", "bal") if k in m.files})
    finally:
        db.con.close()


_LEAD = re.compile(r"^\s*(?:!\s*)?(?:warn:\s*)?")


def message_code(text: str) -> str:
    """0.16.11: the stable code of the Check ('area.what', openpnid/check_codes.json) of a message — also of a line of the output of
    `openpnid check` ('  ! warn: …'); '' for a message of the Load, of the Status, of a rule, or one no template knows."""
    from .read import code_of
    try:
        return code_of(_LEAD.sub("", str(text or "")))
    except Exception:          # noqa: BLE001 — no table of the codes: the words decide, as before
        return ""


def _has_key(text: str, key: str) -> bool:
    """A name (a tag, CODE.role, a typical code, a port, a part) in the message as a whole word: 30010TT001 is not in 30010TT0012."""
    return bool(key) and re.search(r"(?<![A-Za-z0-9_])" + re.escape(str(key)) + r"(?![A-Za-z0-9_])", text) is not None


def answers(f: dict, text: str, code: str) -> bool:
    """0.16.11 (rest of point 73): does the correction `f` answer the message `text` (whose code of the Check is `code`, '' none)?
    A correction that knows the codes of the Check it answers is matched by the code and by its `names` — the tags and names, which a
    translation does not change: the words change with the language and with a rewording, the code does not. Otherwise (a message
    without a code: the Load, the Status, the rules of good practice; or a code the correction does not list) by the words, as before
    — so that nothing a correction answered before 0.16.11 is lost."""
    if code and code in (f.get("codes") or ()):
        if not all(_has_key(text, k) for k in f.get("names") or []):
            return False
        return not f.get("any_names") or any(_has_key(text, k) for k in f["any_names"])
    return bool(f.get("needles")) and all(n in text for n in f["needles"])


def for_message(fixes: list, text: str, code: str | None = None) -> list[dict]:
    """The corrections that answer a message: by its code of the Check (given, e.g. the `code` of a finding of the operation check, or
    read from the text) and the `names` of the correction; a message without a code by the words (all the needles in it)."""
    t = str(text or "")
    c = message_code(t) if code is None else str(code or "")
    return [f for f in fixes if answers(f, t, c)]


def objects(f: dict) -> list[str]:
    """0.15.70 (point 62): the objects a correction is about, as references the dashboard opens (/goto-object): a tag, CODE.role
    (an object of a typical), typical:CODE, equipment:<id>, line:<index of the piping model>."""
    out = []
    k = f.get("kind")
    if k in ("port_case", "port_twice"):
        out.append(f"typical:{f.get('typical')}")
    elif k in ("line_port", "line_role"):
        out.append(f"line:{f.get('index')}" + (f"={f['line_name']}" if f.get("line_name") else ""))
    elif k == "piping_load":
        out.append(f"equipment:{f.get('equipment')}")
    elif k == "typical_source":
        out.append(f"{f.get('typical')}.{f.get('role')}" if f.get("role") else f"typical:{f.get('typical')}")
    elif k in ("make_port", "port_rules"):
        out.append(f"typical:{f.get('typical')}")
    elif k == "roles":
        out += [r["where"] for r in f.get("rows") or []]
    elif k == "fail_position":
        out += [str(i).split(": ")[0] for i in f.get("items") or []]
    elif k == "part_changed":
        out += list(f.get("items") or [])
    for key in ("where", "item"):
        if f.get(key):
            out.append(str(f[key]))
    seen = []
    for o in out:
        if o and o not in seen:
            seen.append(o)
    return seen


def public(f: dict) -> dict:
    """A correction as the operation `fixes` returns it (no internal keys)."""
    f = dict(f, objects=objects(f))
    keep = ("id", "kind", "title", "message", "choices", "rows", "ports", "items", "link", "certain", "objects", "codes")
    return {k: f[k] for k in keep if k in f and f[k] not in (None, [], "")}


# ------------------------------------------------------------------------------------------------------------- apply
def _apply_port_case(ws, f: dict) -> tuple[list, set]:
    from .removal import rename_port, renamed_ports
    t = _typicals(ws.data("pfd")).get(f["typical"])
    rec = next((p for p in (t or {}).get("ports", []) or [] if isinstance(p, dict) and p.get("code") == f["old"]), None)
    if rec is None:
        raise OpError("stale", _("the file changed: the port is no longer there — look at the corrections again"))
    changes = [_("pfd_model.json · typical {code} · port: {old} → {new}").format(code=f["typical"], old=f["old"], new=f["new"])]
    before = [(i, ln.get("from"), ln.get("to")) for i, ln in enumerate(ws.data("piping").get("lines", []) or []) if isinstance(ln, dict)]
    keys = {"pfd"} | rename_port(ws.data("pfd"), ws.data("piping"), ws.data("ctrl"), f["typical"], f["old"], f["new"])
    rec["code"] = f["new"]
    mp = renamed_ports(t.get("renamed_ports"), {f["old"]: f["new"]}, {str(p.get("code")) for p in t.get("ports", []) or [] if isinstance(p, dict)})
    if mp:
        t["renamed_ports"] = mp
    lines = ws.data("piping").get("lines", []) or []
    for i, frm, to in before:
        ln = lines[i]
        for side, old in (("from", frm), ("to", to)):
            if ln.get(side) != old:
                changes.append(_("piping_model.json · {line} · {side}: {old} → {new}").format(line=_line_name(ln, i), side=side, old=old, new=ln.get(side)))
    if "ctrl" in keys:
        changes.append(_("ctrl_model.json · the connections that name the port follow"))
    return changes, keys


def _apply_port_twice(ws, f: dict, codes: dict) -> tuple[list, set]:
    t = _typicals(ws.data("pfd")).get(f["typical"])
    ports = [p for p in (t or {}).get("ports", []) or [] if isinstance(p, dict)]
    news = {}
    for pr in f["ports"]:
        new = str(codes.get(str(pr["index"])) or codes.get(pr.get("direction") or "") or pr["new"]).strip()
        if not PORT_CODE_RE.match(new):
            raise OpError("bad_port", _("'{code}' — the code of a port is UPPERCASE letters, digits and _").format(code=new))
        news[pr["index"]] = new
    if len(set(news.values())) != len(news) or any(str(p.get("code")) in news.values() for i, p in enumerate(ports) if i not in news):
        raise OpError("bad_port", _("each port needs its own code: {codes}").format(codes=", ".join(news.values())))
    if any(i >= len(ports) or ports[i].get("code") != f["old"] for i in news):
        raise OpError("stale", _("the file changed: the ports are no longer as they were — look at the corrections again"))
    by_dir = {}
    for i, new in news.items():
        by_dir.setdefault(ports[i].get("direction"), new)
    changes = []
    for i, new in news.items():
        changes.append(_("pfd_model.json · typical {code} · port {old} ({direction}): → {new}").format(code=f["typical"], old=f["old"], direction=ports[i].get("direction"), new=new))
        ports[i]["code"] = new
    keys = {"pfd"}
    eids = _instances(ws.data("pfd"), f["typical"])
    for i, ln in enumerate(ws.data("piping").get("lines", []) or []):
        if not isinstance(ln, dict):
            continue
        for side in ("from", "to"):
            v = str(ln.get(side) or "")
            left, sep, right = v.rpartition(":")
            if right != f["old"] or not ((ln.get("typical") == f["typical"] and left == "port") or (not ln.get("typical") and left in eids)):
                continue
            want = _wanted(side, bool(ln.get("typical")))
            new = next((by_dir[d] for d in want if d in by_dir), None) or next(iter(news.values()))
            ln[side] = f"{left}:{new}"
            keys.add("piping")
            changes.append(_("piping_model.json · {line} · {side}: {old} → {new}").format(line=_line_name(ln, i), side=side, old=v, new=ln[side]))
    return changes, keys


def _apply_line_end(ws, f: dict, choice: str | None) -> tuple[list, set]:
    lines = ws.data("piping").get("lines", []) or []
    i = f["index"]
    if i >= len(lines) or str(lines[i].get(f["side"]) or "").strip() != f["old"]:
        raise OpError("stale", _("the file changed: the line is no longer as it was — look at the corrections again"))
    new = choice or f["choices"][0]
    if new not in f["choices"]:
        raise OpError("bad_choice", _("'{choice}' is not one of the proposals: {choices}").format(choice=new, choices=", ".join(f["choices"])))
    lines[i][f["side"]] = new
    return [_("piping_model.json · {line} · {side}: {old} → {new}").format(line=_line_name(lines[i], i), side=f["side"], old=f["old"], new=new)], {"piping"}


def _apply_roles(ws, f: dict, rows: dict) -> tuple[list, set]:
    want = {str(k): str(v).strip() for k, v in (rows or {}).items() if str(v or "").strip()}
    if not want:
        raise OpError("nothing_ticked", _("no row ticked: nothing to change"))
    by_row = {r["row"]: r for r in f["rows"]}
    changes, keys = [], set()
    renames, done = {}, set()
    fd = Finder(ws.db, {"pfd": ws.data("pfd")})
    for where, cls, s, _owner in fd._items():
        for comp in s.get("components", []) or []:
            if not isinstance(comp, dict):
                continue
            key = f"{where}|{comp.get('name')}"
            if key not in want:
                continue
            r = by_row.get(key)
            new = want[key]
            if r is None or str(comp.get("role") or "") != r["role"]:
                raise OpError("stale", _("the file changed: {where} {component} no longer has the role it had — look at the corrections again")
                              .format(where=where, component=comp.get("name")))
            if new not in r["options"]:
                raise OpError("bad_choice", _("'{role}' is not a role of {cls} in the catalog").format(role=new, cls=cls))
            comp["role"] = new
            done.add(key)
            keys.add("pfd")
            renames[(where, r["role"])] = new
            changes.append(_("pfd_model.json · {where} · component {name} · role: {old} → {new}").format(where=where, name=comp.get("name"), old=r["role"], new=new))
    missing = set(want) - done
    if missing:
        raise OpError("stale", _("the file changed: {rows} not found — look at the corrections again").format(rows=", ".join(sorted(missing))))
    for i, ln in enumerate(ws.data("piping").get("lines", []) or []):       # a line that named the nozzle by its old role follows
        if not isinstance(ln, dict):
            continue
        for side in ("from", "to"):
            v = str(ln.get(side) or "")
            left, sep, right = v.rpartition(":")
            if sep and (left, right) in renames:
                ln[side] = f"{left}:{renames[(left, right)]}"
                keys.add("piping")
                changes.append(_("piping_model.json · {line} · {side}: {old} → {new}").format(line=_line_name(ln, i), side=side, old=v, new=ln[side]))
    return changes, keys


def _apply_defaults(ws, f: dict, key: str) -> tuple[list, set]:
    """0.15.58: the default value of the class to every object of the correction that has none (the list may have changed: what
    is without it now)."""
    fd = Finder(ws.db, {"pfd": ws.data("pfd")})
    changes = []
    for where, _cls, s, k, value in list(fd._no_default()):
        if k != key:
            continue
        attrs = s.get("attrs") if isinstance(s.get("attrs"), dict) else {}
        attrs[k] = value
        s["attrs"] = attrs
        changes.append(_("pfd_model.json · {where} · {key}: (empty) → {value}").format(where=where, key=k, value=value))
    if not changes:
        raise OpError("stale", _("nothing left to change — look at the corrections again"))
    return changes, {"pfd"}


def _apply_mount_inline(ws, f: dict) -> tuple[list, set]:
    """0.15.59: 'mounted_on' (and 'mounted_side') taken away from the record of the object."""
    fd = Finder(ws.db, {"pfd": ws.data("pfd")})
    where = f["where"]
    if "." in where:
        code, role = where.split(".", 1)
        rec = next((x for x in (_typicals(fd.pfd).get(code) or {}).get("sub", []) or [] if isinstance(x, dict) and x.get("role") == role), None)
    else:
        rec = fd._mount_record(where)[1]
    if rec is None or not str(rec.get("mounted_on") or "").strip():
        raise OpError("stale", _("the file changed: {where} is no longer mounted — look at the corrections again").format(where=where))
    old = rec.pop("mounted_on")
    rec.pop("mounted_side", None)
    return [_("pfd_model.json · {where} · mounted_on: {old} → (empty)").format(where=where, old=old)], {"pfd"}


def _apply_typical_source(ws, f: dict) -> tuple[list, set]:
    """0.15.64: the source of the input (or the pv) of the object of the typical written as the role."""
    t = _typicals(ws.data("pfd")).get(f["typical"]) or {}
    rec = next((x for x in t.get("sub", []) or [] if isinstance(x, dict) and x.get("role") == f["role"]), None)
    if rec is None:
        raise OpError("stale", _("the file changed: {typical}.{role} not found — look at the corrections again").format(typical=f["typical"], role=f["role"]))
    new, changes = f["choices"][0], []
    if f["what"] == "pv":
        if str(rec.get("pv") or "").strip() == f["old"]:
            rec["pv"] = new
            changes.append(_("pfd_model.json · {typical}.{role} · pv: {old} → {new}").format(typical=f["typical"], role=f["role"], old=f["old"], new=new))
    else:
        for i in rec.get("inputs") or []:
            if isinstance(i, dict) and i.get("alias") == f["what"] and str(i.get("source") or "").strip() == f["old"]:
                i["source"] = new
                changes.append(_("pfd_model.json · {typical}.{role} · input {alias}: {old} → {new}").format(
                    typical=f["typical"], role=f["role"], alias=f["what"], old=f["old"], new=new))
    if not changes:
        raise OpError("stale", _("the file changed: {typical}.{role} no longer reads {old} — look at the corrections again").format(
            typical=f["typical"], role=f["role"], old=f["old"]))
    return changes, {"pfd"}


def _apply_make_port(ws, f: dict, code: str | None) -> tuple[list, set]:
    """0.15.78: the port, the readers on port:CODE, the rule of the port outside."""
    t = _typicals(ws.data("pfd")).get(f["typical"])
    if t is None:
        raise OpError("stale", _("the file changed: the typical {typical} is not there — look at the corrections again").format(typical=f["typical"]))
    code = (code or f["code"]).strip().upper()
    if not PORT_CODE_RE.match(code):
        raise OpError("bad_port", _("port '{port}': the code is capital letters, digits and _ (FEED, HWS, VENT_1)").format(port=code))
    ports = t.setdefault("ports", [])
    if any(isinstance(p, dict) and p.get("code") == code for p in ports):
        raise OpError("bad_port", _("the typical {typical} has a port {port} already: choose another code").format(typical=f["typical"], port=code))
    port = {"code": code, "direction": "in", "name": f.get("name") or code, "kind": "signal"}
    if f.get("component"):
        port["rule"] = {"mode": "same_source", "source": f"{f['old']}:{f['component']}"}
    ports.append(port)
    changes = [_("pfd_model.json · {typical} · port {port} (signal, in){rule}").format(
        typical=f["typical"], port=code, rule=(" — " + _("rule: one source for every instance, {source}").format(source=port["rule"]["source"])) if port.get("rule") else "")]
    for r in f["readers"]:
        rec = next((x for x in t.get("sub", []) or [] if isinstance(x, dict) and x.get("role") == r["role"]), None)
        if rec is None:
            continue
        if r["what"] == "pv":
            if str(rec.get("pv") or "").strip().split(":")[0] == f["old"]:
                old = rec["pv"]
                rec["pv"] = f"port:{code}"
                changes.append(_("pfd_model.json · {typical}.{role} · pv: {old} → {new}").format(typical=f["typical"], role=r["role"], old=old, new=rec["pv"]))
            continue
        for i in rec.get("inputs") or []:
            if isinstance(i, dict) and i.get("alias") == r["what"] and str(i.get("source") or "").strip().split(":")[0] == f["old"]:
                old = i["source"]
                i["source"] = f"port:{code}"
                changes.append(_("pfd_model.json · {typical}.{role} · input {alias}: {old} → {new}").format(
                    typical=f["typical"], role=r["role"], alias=r["what"], old=old, new=i["source"]))
    if len(changes) == 1:
        raise OpError("stale", _("the file changed: nothing in {typical} reads {old} now — look at the corrections again").format(typical=f["typical"], old=f["old"]))
    return changes, {"pfd"}


def _find_one(ws, fid: str) -> dict:
    data = {k: ws.data(k) for k in ("pfd", "piping", "ctrl", "bal") if k in ws.models.files}
    for f in find(ws.db, data):
        if f["id"] == fid:
            return f
    raise OpError("unknown_fix", _("there is no correction '{id}' now (operation fixes lists them; the file may have changed)").format(id=fid))


@op("fixes", "read", "0.15.47: the corrections the program can propose for the messages of the Load, the Status and the Check: a port written in lower "
                     "case, a line that names a port its typical has not, a port written twice, roles outside the catalog, a role the catalog "
                     "renamed, orphan references, an instance without the lines of its typical, XV without fail position (FC to all), an object mounted and in a line (the mount taken away), a CALC / LOOP of a typical reading the object of one instance (the role), a CALC / LOOP of a typical reading a sensor of the plant (a signal port with its rule), a part changed in its catalog (update / keep), an object changed after it took its part (restore / unlink). Each has an id, what it changes and the "
                     "choices; carry one out with the operation fix (preview first).", group="read")
def fixes_op(ws, p, preview):
    data = {k: ws.data(k) for k in ("pfd", "piping", "ctrl", "bal") if k in ws.models.files}
    return {"data": {"fixes": [public(f) for f in find(ws.db, data)]}}


@op("fix", "write", "0.15.47: carries out one correction listed by the operation fixes — the exact changes to the model files, then the Loads. "
                    "Where there are choices, give `choice` (one of them; default the first, the most probable); for roles give `rows` = "
                    "{row id: role} with only the rows to change; for a port written twice `codes` = {index or direction: code}. Never changes "
                    "a tag, a line number or a value. Orphans: use clean_orphans.", group="build",
    params={"id": {"type": "string", "description": "the id of a correction from the operation fixes"},
            "choice": {"type": "string", "description": "one of the choices of the correction"},
            "rows": {"type": "object", "description": "roles: {row id: new role} — only the rows to change"},
            "codes": {"type": "object", "description": "port written twice: {port index or direction: new code}"}},
    required=("id",))
def fix_op(ws, p, preview):
    import copy
    f = _find_one(ws, p["id"].strip())
    if f["kind"] == "orphans":
        raise OpError("use_clean_orphans", _("orphan references are taken out by Clean orphans (operation clean_orphans, or Status › Clean orphans): "
                                             "it puts them into the trash after its own confirmation"), {"items": f.get("items", [])})
    if f["kind"] == "piping_load":
        changes = [_("Load of the piping model: the lines of the typical are drawn for its instances")]
        if preview:
            return {"changes": changes}
        ws.load("piping", partial_ok=True)
        return {"changes": changes}
    saved = {k: copy.deepcopy(ws.data(k)) for k in ("pfd", "piping", "ctrl") if k in ws.models.files} if preview else None
    try:
        if f["kind"] == "port_case":
            changes, keys = _apply_port_case(ws, f)
        elif f["kind"] == "port_twice":
            changes, keys = _apply_port_twice(ws, f, p.get("codes") or {})
        elif f["kind"] in ("line_port", "line_role"):
            changes, keys = _apply_line_end(ws, f, (p.get("choice") or "").strip() or None)
        elif f["kind"] == "roles":
            changes, keys = _apply_roles(ws, f, p.get("rows") or {})
        elif f["kind"] == "fail_position":
            changes, keys = _apply_defaults(ws, f, "fail_position")
        elif f["kind"] == "mount_inline":
            changes, keys = _apply_mount_inline(ws, f)
        elif f["kind"] == "typical_source":
            changes, keys = _apply_typical_source(ws, f)
        elif f["kind"] == "make_port":
            changes, keys = _apply_make_port(ws, f, (p.get("choice") or "").strip() or None)
        elif f["kind"] == "port_rules":
            from .. import port_rules as pr
            if not preview:                                      # 0.15.86: a header rule writes in two steps, with a Load between them
                from .write import apply_port_rules
                return {"changes": apply_port_rules(ws, _("correction: {title}").format(title=f["title"])), "data": {"fix": public(f)}}
            try:
                changes, keys = pr.run_sync(ws, True)
            except ValueError as e:
                raise OpError("bad_source", str(e.args[0])) from None
        elif f["kind"] in ("part_changed", "part_modified"):
            from .parts_project import apply_part_fix
            changes, keys = apply_part_fix(ws, f, (p.get("choice") or "").strip() or f["choices"][0])
        else:
            raise OpError("unknown_fix", f["kind"])
        if preview:
            return {"changes": changes, "data": {"fix": public(f)}}
    finally:
        if saved is not None:
            for k, v in saved.items():
                ws.models.files[k].data = v
    what = _("correction: {title}").format(title=f["title"])
    order = [k for k in ("pfd", "ctrl", "piping") if k in keys]
    for k in order:
        ws.save(k, what)
    ws.load(*(order + (["piping"] if "pfd" in order and "piping" not in order and f["kind"] in ("port_case", "port_twice") else [])), partial_ok=True)
    return {"changes": changes, "data": {"fix": public(f)}}
