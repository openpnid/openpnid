"""Guided connection (0.13.5) — from a nozzle to what it can be joined to.

Start from the nozzle of an object (the item form), press Connect, and choose on the right
among the possible ends — the object first, then its nozzle. A line is made (the same rules as the Connections page: this
module only proposes, connections.py writes); its in-line objects are added later, from the line form. A nozzle may also
carry a mounted object (a bottom valve bolted on the tank, an instrument in a thermowell): Mount.

    ConnectGuide(db, pfd, piping)
        .status(tag)                 what every nozzle of a tagged item is joined to, for the item form
        .typical_status(code, role)  the same for an item of a typical (from the files: its lines are typical lines)
        .start(ref)                  the nozzle the guide starts from ('TAG:N1' or 'TYPICAL.role:N1')
        .candidates(start)           the ends it can be joined to, object by object
        .mountable(start)            the objects that can be mounted on it
        .inline_candidates(line)     the in-line objects that are on no line yet, for the line form
"""

import re

from ..db import variant_text
from ..i18n import _
from . import connections as cn
from ..piping import OPEN_END, typ_line_label

TYP_REF_RE = re.compile(r"^([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+):(.+)$")
PORT_START_RE = re.compile(r"^([A-Z][A-Z0-9_]*)\.port:([A-Z][A-Z0-9_]*)$")       # 0.15.38: a port of a typical, from inside
PORT_RE = re.compile(r"^port:(.+)$")


def _src(direction) -> bool:
    """Can a line START here? (an outlet, or a nozzle that goes both ways)"""
    return direction in ("out", "bidir", None, "")


def _dst(direction) -> bool:
    return direction in ("in", "bidir", None, "")


class ConnectGuide:
    def __init__(self, db, pfd: dict, piping: dict):
        self.db = db
        self.pfd = pfd or {}
        self.piping = piping or {}
        self.inline = set(db.catalog.get("inline_classes", []))

    # ------------------------------------------------------------------ plain items (database)
    def _mount_side(self, sid: int) -> str | None:
        """The nozzle by which a mounted object sits on its host (the same rule as v_nozzle_list and the P&ID)."""
        if self.db.scalar("SELECT mounted_on_id FROM sub_equipment WHERE id = ?", (sid,)) is None \
                and self.db.scalar("SELECT 1 FROM line_tap WHERE sub_equipment_id = ?", (sid,)) is None:
            return None
        side = self.db.scalar("SELECT mounted_side FROM sub_equipment WHERE id = ?", (sid,))      # 0.15.55: chosen or proposed at Load
        if side:
            return side
        r = self.db.rows("SELECT name FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' "
                         "ORDER BY (rank IS 'mount') DESC, (role IS 'inlet') DESC, (direction IS 'in') DESC, id LIMIT 1", (sid,))
        return r[0]["name"] if r else None

    def _line_index(self, number4) -> int | None:
        for i, ln in enumerate(self.piping.get("lines", []) or []):
            if not ln.get("typical") and str(ln.get("number") or "").isdigit() and f"{int(ln['number']):04d}" == number4:
                return i
        return None

    def status(self, tag: str) -> dict:
        """{nozzle name: {state, …}} for a loaded item. States: line (number, other, index, can_branch), carries (item),
        mounted (host), inline (line), free (rank main | tap), none."""
        sid = self.db.scalar("SELECT sub_equipment_id FROM v_tag WHERE tag15p = ? AND status = 'active'", (tag,))
        if sid is None:
            return {}
        cls = self.db.scalar("SELECT class_code FROM sub_equipment WHERE id = ?", (sid,))
        side = self._mount_side(sid)
        host = self.db.scalar("SELECT host FROM v_mounted WHERE item = ?", (tag,))
        on_line = self.db.scalar("SELECT line FROM v_inline_item WHERE tag15p = ?", (tag,))
        out = {}
        for r in self.db.rows("SELECT nozzle, rank, direction, line, other_end, carries FROM v_nozzle_list WHERE tag15p = ?", (tag,)):
            rank = r["rank"] or "main"
            if r["line"]:
                out[r["nozzle"]] = {"state": "line", "line": r["line"], "other": r["other_end"], "index": self._line_index(r["line"]),
                                    "can_branch": _src(r["direction"]) and r["direction"] != "bidir" and r["other_end"] is not None}
            elif r["carries"]:
                out[r["nozzle"]] = {"state": "carries", "item": r["carries"]}
            elif side == r["nozzle"]:
                out[r["nozzle"]] = {"state": "mounted", "host": host}
            elif rank == "none":
                out[r["nozzle"]] = {"state": "none"}
            elif rank == "mount":
                out[r["nozzle"]] = {"state": "to_mount"}
            elif cls in self.inline and side is None:           # a valve crossed by a line: its nozzles are the line's
                out[r["nozzle"]] = {"state": "inline", "line": on_line}
            else:
                out[r["nozzle"]] = {"state": "free", "rank": rank}
        return out

    # ------------------------------------------------------------------ items of a typical (files)
    def _typical(self, code: str) -> dict | None:
        return next((t for t in self.pfd.get("typicals", []) or [] if t.get("code") == code), None)

    @staticmethod
    def typ_components(typ: dict, s: dict) -> list:
        """0.15.10: the components of an object of a typical — those of its master when it is the same as another object."""
        ref = str(s.get("same_as") or "").strip()
        if ref:
            master = next((m for m in (typ or {}).get("sub", []) or [] if m.get("role") == ref), None)
            return (master or {}).get("components", []) or []
        return s.get("components", []) or []

    def _typ_nozzles(self, code: str) -> list[dict]:
        """Every nozzle of the items of a typical: {role, cls, name, nozzle, nrole, direction, rank, size}."""
        t = self._typical(code)
        out = []
        for s in (t or {}).get("sub", []) or []:
            for c in self.typ_components(t, s):
                if c.get("kind", "nozzle") != "nozzle" or not c.get("name"):
                    continue
                size = (c.get("attrs") or {}).get("size")
                out.append({"role": s.get("role"), "cls": s.get("class"), "name": s.get("name", ""), "nozzle": c["name"], "nrole": c.get("role") or "",
                            "direction": c.get("direction"), "rank": self.db.nozzle_rank(c.get("role")) or "main",
                            "size": (size[0] if isinstance(size, list) and size else size)})
        return out

    def _typ_norm(self, code: str, ref: str) -> str:
        """'CODE.role:feed' -> 'CODE.role:N1' (a nozzle may be written by its role); ports and anything else as they are."""
        m = TYP_REF_RE.match(str(ref or ""))
        if not m or m[1] != code:
            return str(ref or "")
        for n in self._typ_nozzles(code):
            if n["role"] == m[2] and m[3] in (n["nozzle"], n["nrole"]):
                return f"{code}.{m[2]}:{n['nozzle']}"
        return str(ref)

    def _typ_lines(self, code: str) -> list[tuple[int, str, str]]:
        return [(i, self._typ_norm(code, ln.get("from")), self._typ_norm(code, ln.get("to")))
                for i, ln in enumerate(self.piping.get("lines", []) or []) if ln.get("typical") == code]

    def typical_status(self, code: str, role: str) -> dict:
        out = {}
        lines = self._typ_lines(code)
        carried = {}                                     # 0.15.12: nozzle (name or role) -> role of the object mounted on it
        for s in (self._typical(code) or {}).get("sub", []) or []:
            host, sep, noz = str(s.get("mounted_on") or "").partition(":") if isinstance(s, dict) else ("", "", "")
            if sep and host == role and noz:
                carried[noz] = s.get("role") or ""
        on_line, tap = self._typ_on_lines(code, role)
        own = next((str(s.get("mounted_on")) for s in (self._typical(code) or {}).get("sub", []) or []
                    if isinstance(s, dict) and s.get("role") == role and ":" in str(s.get("mounted_on") or "")), None)
        if own and not tap:                                  # 0.15.54 (pilot): mounted on a nozzle of another object of the typical
            tap = f"{code}.{own}"
        side = self._typ_mount_side(code, role) if tap else None
        for n in self._typ_nozzles(code):
            if n["role"] != role:
                continue
            ref = f"{code}.{role}:{n['nozzle']}"
            hit = next(((i, f, t) for i, f, t in lines if ref in (f, t)), None)
            on = carried.get(n["nozzle"]) or (carried.get(n["nrole"]) if n["nrole"] else None)
            if on and not hit:
                out[n["nozzle"]] = {"state": "carries", "item": f"{code}.{on}"}
            elif hit:
                local = (self.piping.get("lines", []) or [{}] * (hit[0] + 1))[hit[0]].get("local")      # 0.15.29: L7
                out[n["nozzle"]] = {"state": "line", "line": local or _("typical line"), "other": hit[2] if hit[1] == ref else hit[1], "index": hit[0], "can_branch": False}
            elif n["rank"] in ("none", "mount"):
                out[n["nozzle"]] = {"state": "none" if n["rank"] == "none" else "to_mount"}
            elif n["rank"] == "tap":
                out[n["nozzle"]] = {"state": "tap_typical"}
            elif tap and n["nozzle"] == side:                # 0.15.32: on a tap of a line of the typical (a drain valve)
                out[n["nozzle"]] = {"state": "mounted", "host": tap}
            elif on_line is not None and n["cls"] in self.inline and side is None:     # 0.15.32: crossed by a line of the typical
                out[n["nozzle"]] = {"state": "inline", "line": on_line[0], "index": on_line[1]}
            else:
                out[n["nozzle"]] = {"state": "free", "rank": "main", "typical": True}
        return out

    def _typ_on_lines(self, code: str, role: str) -> tuple:
        """0.15.32: where an object of a typical is on the lines of the typical: ((L7, index) of the line that crosses it or None,
        'tap T1 of line L4' or None)."""
        names = {f"{code}.{role}", str(role)}
        on_line, tap = None, None
        for i, ln in enumerate(self.piping.get("lines", []) or []):
            if not isinstance(ln, dict) or ln.get("typical") != code:
                continue
            label = ln.get("local") or _("typical line")
            if on_line is None and any(str(x) in names for x in ln.get("inline") or []):
                on_line = (label, i)
            for tp in ln.get("taps") or []:
                if tap is None and isinstance(tp, dict) and str(tp.get("item") or "") in names:
                    tap = _("tap {tap} of line {line}").format(tap=tp.get("name") or "?", line=label)
        return on_line, tap

    def _typ_mount_side(self, code: str, role: str) -> str | None:
        """The nozzle by which an object of a typical sits on a tap or on a nozzle of another object of the typical. 0.15.55: its
        field mounted_side when chosen, else proposed from the flow (ProjectDB.proposed_side); on a tap: rank mount, inlet, in, first."""
        from ..db import ProjectDB
        allnz = self._typ_nozzles(code)
        nz = [n for n in allnz if n["role"] == role]
        if not nz:
            return None
        sub = next((s for s in (self._typical(code) or {}).get("sub", []) or [] if isinstance(s, dict) and s.get("role") == role), {})
        chosen = str(sub.get("mounted_side") or "").strip()
        if chosen:
            hit = next((n for n in nz if n["nozzle"] == chosen), None) or next((n for n in nz if n["nrole"] == chosen), None)
            if hit:
                return hit["nozzle"]
        ends = cn.line_use(self.piping, [{"name": n["nozzle"], "role": n["nrole"]} for n in nz], f"{code}.{role}", code)["ends"]
        nz = [n for n in nz if n["nozzle"] not in ends] or nz       # 0.15.59 (point 56): not a nozzle that is the end of a line
        host, sep, hnoz = str(sub.get("mounted_on") or "").partition(":")
        host_dir = None
        if sep:
            host = host.split(".", 1)[1] if host.startswith(code + ".") else host
            h = next((n for n in allnz if n["role"] == host and (n["nozzle"] == hnoz or n["nrole"] == hnoz)), None)
            host_dir = h["direction"] if h else None
        return ProjectDB.proposed_side([{"name": n["nozzle"], "role": n["nrole"], "direction": n["direction"], "rank": n["rank"]} for n in nz], host_dir)

    # ------------------------------------------------------------------ 0.15.32: shaft, power and signal of an item
    def links(self, tag: str) -> dict:
        """{component name: {state, item, …}} for the components that are not nozzles of a loaded item: the shaft of a machine
        (driven by its motor) or of a motor (drives the machine); the power of a motor fed by a VSD; signal and power connections
        of the control model; the signal of an object commanded by a loop, of the PV of a loop. States: driven, drives, fed,
        feeds, wired (other), commanded, pv."""
        db = self.db
        sid = db.scalar("SELECT sub_equipment_id FROM v_tag WHERE tag15p = ? AND status = 'active'", (tag,))
        if sid is None:
            return {}

        def tag_of(i):
            return db.scalar("SELECT tag15p FROM v_tag WHERE sub_equipment_id = ?", (i,)) if i is not None else None
        drives = tag_of(db.scalar("SELECT drives_id FROM sub_equipment WHERE id = ?", (sid,)))
        driver = db.rows("SELECT se.id, se.class_code FROM sub_equipment se WHERE se.drives_id = ? AND se.status = 'active'", (sid,))
        driver = (tag_of(driver[0]["id"]), driver[0]["class_code"]) if driver else None
        loops = [r["c"] for r in db.rows("SELECT t.tag15p AS c FROM loop_output o JOIN control_loop l ON l.id = o.loop_id "
                                         "JOIN v_tag t ON t.sub_equipment_id = l.controller_id WHERE o.sub_equipment_id = ?", (sid,))]
        pv_of = [r["c"] for r in db.rows("SELECT t.tag15p AS c FROM control_loop l JOIN v_tag t ON t.sub_equipment_id = l.controller_id "
                                         "WHERE l.pv_id = ?", (sid,))]
        wired = {}
        for r in db.rows("SELECT from_sub_equipment_id AS fs, from_component AS fc, from_ref, to_sub_equipment_id AS ts, to_component AS tc, to_ref "
                         "FROM connection WHERE from_sub_equipment_id = ? OR to_sub_equipment_id = ?", (sid, sid)):
            if r["fs"] == sid and r["fc"]:
                wired.setdefault(r["fc"], []).append(r["to_ref"])
            if r["ts"] == sid and r["tc"]:
                wired.setdefault(r["tc"], []).append(r["from_ref"])
        comps = [(r["name"], r["kind"], r["role"] or "") for r in db.rows(
            "SELECT name, kind, role FROM component WHERE sub_equipment_id = ? AND kind IN ('shaft', 'electrical', 'signal') ORDER BY id", (sid,))]
        vsd = db.scalar("SELECT class_code FROM sub_equipment WHERE id = ?", (sid,)) == "VSD"
        return self._links(comps, drives, driver, loops, pv_of, wired, vsd)

    def typ_links(self, code: str, role: str) -> dict:
        """The same for an object of a typical, from the typical: 'drives' of its objects (by role) and its loops (pv, outputs)."""
        t = self._typical(code)
        rec = next((x for x in (t or {}).get("sub", []) or [] if x.get("role") == role), None)
        if rec is None:
            return {}

        def full(r):
            return f"{code}.{r}"
        subs = [x for x in t.get("sub", []) or [] if isinstance(x, dict)]
        drives = full(rec["drives"]) if str(rec.get("drives") or "").strip() else None
        d = next((x for x in subs if str(x.get("drives") or "").strip() == role), None)
        driver = (full(d.get("role")), d.get("class")) if d else None
        loops, pv_of = [], []
        for x in subs:
            outs = [o.get("tag") if isinstance(o, dict) else o for o in (x.get("outputs") or [])] if isinstance(x.get("outputs"), list) else []
            if role in [str(o or "").strip() for o in outs]:
                loops.append(full(x.get("role")))
            if str(x.get("pv") or "").strip() == role:
                pv_of.append(full(x.get("role")))
        comps = [(c.get("name"), c.get("kind"), c.get("role") or "") for c in self.typ_components(t, rec)
                 if c.get("kind") in ("shaft", "electrical", "signal") and c.get("name")]
        return self._links(comps, drives, driver, loops, pv_of, {}, rec.get("class") == "VSD")

    @staticmethod
    def _links(comps, drives, driver, loops, pv_of, wired, vsd: bool = False) -> dict:
        out = {}
        shaft_done = power_done = signal_done = False
        for name, kind, crole in comps:
            if name in wired:
                out[name] = {"state": "wired", "other": ", ".join(wired[name])}
                continue
            if kind == "shaft" and not shaft_done:
                if drives:
                    out[name], shaft_done = {"state": "drives", "item": drives}, True
                elif driver:
                    out[name], shaft_done = {"state": "driven", "item": driver[0]}, True
            elif kind == "electrical" and crole == "power_out":            # 0.17.3: the output of a drive, to its motor
                if vsd and drives:
                    out[name] = {"state": "feeds", "item": drives}
            elif kind == "electrical" and not power_done:
                if driver and driver[1] == "VSD":
                    out[name], power_done = {"state": "fed", "item": driver[0]}, True
            elif kind == "signal" and not signal_done:
                if loops:
                    out[name], signal_done = {"state": "commanded", "item": ", ".join(loops)}, True
                elif pv_of:
                    out[name], signal_done = {"state": "pv", "item": ", ".join(pv_of)}, True
        return out

    # ------------------------------------------------------------------ the start
    def start(self, ref: str) -> dict:
        ref = (ref or "").strip()
        port = self._port_start(ref)                              # 0.15.38: a port of a typical, or of one of its instances
        if port is not None:
            return port
        m = TYP_REF_RE.match(ref)
        if m and self._typical(m[1]):
            code, role = m[1], m[2]
            n = next((n for n in self._typ_nozzles(code) if n["role"] == role and m[3] in (n["nozzle"], n["nrole"])), None)
            if n is None:
                raise KeyError(_("{ref}: the typical {code} has no item '{role}' with a nozzle '{nozzle}'").format(ref=ref, code=code, role=role, nozzle=m[3]))
            return {"ref": f"{code}.{role}:{n['nozzle']}", "typical": code, "role": role, "tag": f"{code}.{role}", "item": n["name"], "cls": n["cls"],
                    "nozzle": n["nozzle"], "nrole": n["nrole"], "direction": n["direction"], "rank": n["rank"], "size": n["size"], "unit": "", "equipment": code}
        e = cn.parse_end(self.db, ref)
        if e["kind"] != "nozzle":
            raise ValueError(_("{ref} is not a nozzle of an item").format(ref=ref))
        r = self.db.rows("SELECT se.name, se.class_code, co.role, co.rank, e.name AS equipment, c.code || u.code AS unit_full, "
                         "(SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = co.id AND key = 'size') AS size "
                         "FROM component co JOIN sub_equipment se ON se.id = co.sub_equipment_id JOIN equipment e ON e.id = se.equipment_id "
                         "JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id WHERE se.id = ? AND co.name = ?", (e["sid"], e["nozzle"]))[0]
        return {"ref": e["ref"], "typical": None, "tag": e["tag"], "sid": e["sid"], "item": r["name"], "cls": r["class_code"], "nozzle": e["nozzle"],
                "nrole": r["role"] or "", "direction": e["direction"], "rank": r["rank"] or "main", "size": r["size"], "unit": r["unit_full"],
                "equipment": r["equipment"], "state": self.status(e["tag"]).get(e["nozzle"], {})}

    def _port_start(self, ref: str) -> dict | None:
        """0.15.38: 'TYPICAL.port:CODE' (inside the typical: the line of the typical from or to the port) or '<equipment id>:CODE'
        (outside: the line of the plant to the port of that instance). The direction is the one the outside sees: a port 'in'
        feeds the typical, so inside it is where a line starts."""
        flip = {"in": "out", "out": "in"}
        m = PORT_START_RE.match(ref)
        if m and self._typical(m[1]):
            p = next((p for p in (self._typical(m[1]) or {}).get("ports", []) or [] if p.get("code") == m[2]), None)
            if p is None:
                raise KeyError(_("{ref}: the typical {code} has no port '{port}'").format(ref=ref, code=m[1], port=m[2]))
            return {"ref": ref, "end": f"port:{m[2]}", "typical": m[1], "role": None, "tag": ref, "item": p.get("name") or m[2],
                    "cls": _("port of the typical"), "nozzle": m[2], "nrole": p.get("kind") or "process", "direction": flip.get(p.get("direction"), "bidir"),
                    "rank": "main", "size": p.get("size"), "unit": "", "equipment": m[1], "port": True}
        m = re.match(r"^(\d+):([A-Z][A-Z0-9_]*)$", ref)
        if not m:
            return None
        r = self.db.rows("SELECT e.id, e.name, e.typical_code, tp.direction, tp.name AS pname, tp.kind, tp.size, c.code || u.code AS unit_full FROM equipment e "
                         "JOIN typical_port tp ON tp.typical_code = e.typical_code JOIN unit u ON u.id = e.unit_id JOIN cell c ON c.id = u.cell_id "
                         "WHERE e.id = ? AND e.status = 'active' AND tp.code = ?", (int(m[1]), m[2]))
        if not r:
            raise KeyError(_("equipment #{id} has no port '{port}' (ports belong to the instances of a typical)").format(id=m[1], port=m[2]))
        r = r[0]
        return {"ref": ref, "typical": None, "tag": ref, "sid": None, "eid": r["id"], "item": f"{r['pname'] or m[2]} — #{r['id']} {r['name']}",
                "cls": _("port of {typical}").format(typical=r["typical_code"]), "nozzle": m[2], "nrole": r["kind"] or "process",
                "direction": {"in": "out", "out": "in"}.get(r["direction"], "bidir"), "rank": "main", "size": r["size"],
                "unit": r["unit_full"], "equipment": r["name"], "port": True, "state": {}}

    # ------------------------------------------------------------------ candidates of a line
    def candidates(self, st: dict) -> list[dict]:
        """Objects with the nozzles the start can be joined to: [{tag, item, cls, equipment, unit, near, ends: [{from, to, label,
        note}]}] — 'from' and 'to' are the two fields of the Connect, already in the right order."""
        return self._typ_candidates(st) if st.get("typical") else self._plain_candidates(st)

    def _plain_candidates(self, st: dict) -> list[dict]:
        db = self.db
        groups, order = {}, []
        branch = st.get("state", {}).get("state") == "line"       # the start already feeds a line: a tee, towards inlets only

        def add(key, head, end):
            if key not in groups:
                groups[key] = dict(head, ends=[])
                order.append(key)
            groups[key]["ends"].append(end)
        mounted = {r["item"] for r in db.rows("SELECT item FROM v_mounted")}
        for r in db.rows("SELECT n.tag15p, n.item, n.class_code, n.nozzle, n.role, n.direction, n.size, n.line, n.carries, n.rank, e.name AS equipment, "
                         "c.code || u.code AS unit_full, se.id AS sid, e.id AS eid FROM v_nozzle_list n JOIN v_tag t ON t.tag15p = n.tag15p "
                         "JOIN sub_equipment se ON se.id = t.sub_equipment_id JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id "
                         "JOIN cell c ON c.id = u.cell_id WHERE se.status = 'active' AND e.status = 'active' ORDER BY n.tag15p, n.nozzle"):
            if r["tag15p"] == st["tag"] or (r["rank"] or "main") != "main" or r["carries"] or (st.get("eid") and r["eid"] == st["eid"]):
                continue                                           # 0.15.38: from a port of an instance, not its own objects
            if r["class_code"] in self.inline:                    # a valve: its nozzles are ends only when it is mounted (its free side)
                if r["tag15p"] not in mounted or self._mount_side(r["sid"]) == r["nozzle"]:
                    continue
            ref = f"{r['tag15p']}:{r['nozzle']}"
            label = " ".join(x for x in (r["nozzle"], r["role"] or "", f"DN{r['size']}" if r["size"] else "") if x)
            head = {"tag": r["tag15p"], "item": r["item"], "cls": r["class_code"], "equipment": r["equipment"], "unit": r["unit_full"],
                    "near": r["unit_full"] == st["unit"]}
            taken = bool(r["line"]) or cn._taken(self.piping, ref) is not None
            if _src(st["direction"]) and _dst(r["direction"]) and not taken:                    # start -> this inlet
                add(r["tag15p"], head, {"from": st["ref"], "to": ref, "label": label, "note": _("tee on the line of the start") if branch else ""})
            elif _dst(st["direction"]) and r["direction"] == "out" and not branch:              # this outlet -> start
                if taken and str((self.piping.get("lines") or [{}])[cn._taken(self.piping, ref) or 0].get("from")) != ref:
                    continue                                       # an outlet that is the END of a line cannot feed another
                add(r["tag15p"], head, {"from": ref, "to": st["ref"], "label": label, "note": _("already feeds a line: a tee is made") if taken else ""})
        for t in db.rows("SELECT * FROM terminal WHERE kind IN ('process', 'utility') ORDER BY code"):
            taken = cn._taken(self.piping, t["code"]) is not None
            head = {"tag": t["code"], "item": t["name"], "cls": _("battery limit"), "equipment": "", "unit": "", "near": False}
            if t["direction"] == "out" and _src(st["direction"]) and not taken:
                add(t["code"], head, {"from": st["ref"], "to": t["code"], "label": t["code"], "note": _("tee on the line of the start") if branch else ""})
            elif t["direction"] == "in" and _dst(st["direction"]) and not branch:
                add(t["code"], head, {"from": t["code"], "to": st["ref"], "label": t["code"], "note": _("already feeds a line: a tee is made") if taken else ""})
        for r in db.rows("SELECT e.id, e.name, e.typical_code, tp.code, tp.name AS pname, tp.direction, c.code || u.code AS unit_full FROM equipment e "      # 0.13.14
                         "JOIN typical_port tp ON tp.typical_code = e.typical_code JOIN unit u ON u.id = e.unit_id JOIN cell c ON c.id = u.cell_id "
                         "WHERE e.status = 'active' ORDER BY e.n, e.id, tp.code"):
            ref = f"{r['id']}:{r['code']}"
            if cn._taken(self.piping, ref) is not None or r["id"] == st.get("eid"):
                continue
            head = {"tag": f"#{r['id']}", "item": r["name"], "cls": _("port of {typical}").format(typical=r["typical_code"]), "equipment": r["name"],
                    "unit": r["unit_full"], "near": False}
            label = f"{r['code']} {r['pname'] or ''}".strip()
            if r["direction"] in ("out", "bidir") and _dst(st["direction"]) and not branch:       # what leaves the typical -> this inlet
                add(f"#{r['id']}", head, {"from": ref, "to": st["ref"], "label": label, "note": ""})
            elif r["direction"] in ("in", "bidir") and _src(st["direction"]):                      # this outlet -> what enters the typical
                add(f"#{r['id']}", head, {"from": st["ref"], "to": ref, "label": label, "note": _("tee on the line of the start") if branch else ""})
        return sorted((groups[k] for k in order), key=lambda g: (not g["near"], g["cls"] == _("battery limit"), g["tag"]))

    def _typ_candidates(self, st: dict) -> list[dict]:
        code = st["typical"]
        used = {x for _i, f, t in self._typ_lines(code) for x in (f, t)}
        groups, order = {}, []
        for n in self._typ_nozzles(code):
            ref = f"{code}.{n['role']}:{n['nozzle']}"
            if n["role"] == st["role"] or n["rank"] != "main" or ref in used:
                continue
            label = " ".join(x for x in (n["nozzle"], n["nrole"], f"DN{n['size']}" if n["size"] else "") if x)
            me = st.get("end") or st["ref"]                       # 0.15.38: a port is written port:CODE in the line
            if _src(st["direction"]) and _dst(n["direction"]):
                end = {"from": me, "to": ref, "label": label, "note": ""}
            elif _dst(st["direction"]) and n["direction"] == "out":
                end = {"from": ref, "to": me, "label": label, "note": ""}
            else:
                continue
            key = n["role"]
            if key not in groups:
                groups[key] = {"tag": f"{code}.{n['role']}", "item": n["name"], "cls": n["cls"], "equipment": code, "unit": "", "near": True, "ends": []}
                order.append(key)
            groups[key]["ends"].append(end)
        out = [groups[k] for k in order]
        if st.get("port"):                                    # a line of a typical joins a port to a nozzle, never two ports
            return out
        for p in (self._typical(code) or {}).get("ports", []) or []:
            ref = f"port:{p.get('code')}"
            head = {"tag": ref, "item": p.get("name", ""), "cls": _("port of the typical"), "equipment": code, "unit": "", "near": True}
            if p.get("direction") in ("out", "bidir") and _src(st["direction"]):
                out.append(dict(head, ends=[{"from": st["ref"], "to": ref, "label": ref, "note": ""}]))
            elif p.get("direction") in ("in", "bidir") and _dst(st["direction"]):
                out.append(dict(head, ends=[{"from": ref, "to": st["ref"], "label": ref, "note": ""}]))
        return out

    def connect_typical(self, frm: str, to: str) -> dict:
        """A line of a typical in the piping model: {'typical', 'from', 'to'}; one line per instance at the Load. No tee here:
        a branch inside a typical needs a TEE item in the typical."""
        code = next((m[1] for m in (TYP_REF_RE.match(frm or ""), TYP_REF_RE.match(to or "")) if m and self._typical(m[1])), None)
        if code is None:
            raise ValueError(_("{frm} -> {to}: not the ends of a typical line").format(frm=frm, to=to))
        nz = {f"{code}.{n['role']}:{n['nozzle']}": n for n in self._typ_nozzles(code)}
        ports = {f"port:{p.get('code')}": p for p in (self._typical(code) or {}).get("ports", []) or []}
        ends = []
        for ref in (frm, to):
            ref = self._typ_norm(code, ref)
            if ref not in nz and ref not in ports:
                raise KeyError(_("{ref} is not a nozzle of an item of the typical {code}, nor one of its ports").format(ref=ref, code=code))
            ends.append(ref)
        if ends[0] in ports and ends[1] in ports:
            raise ValueError(_("{frm} -> {to}: two ports — one end must be a nozzle of an item").format(frm=frm, to=to))
        used = {x: i for i, f, t in self._typ_lines(code) for x in (f, t)}
        for ref in ends:
            if ref in nz and ref in used:
                raise ValueError(_("{ref} is already on a line of the typical — a branch inside a typical needs a TEE item in the typical").format(ref=ref))
        if ends[0] in nz and nz[ends[0]]["direction"] == "in":
            raise ValueError(_("{ref} is an inlet: a line starts from an outlet or a port — swap the two ends").format(ref=ends[0]))
        if ends[1] in nz and nz[ends[1]]["direction"] == "out":
            raise ValueError(_("{ref} is an outlet: a line ends at an inlet or a port").format(ref=ends[1]))
        new = {"typical": code, "from": ends[0], "to": ends[1]}
        hint = next((h for h in (cn._hint(self.db, nz[e]["nrole"]) for e in ends if e in nz) if h), None)
        if hint:
            new["service"] = hint
        dns = [int(m[1]) for m in (re.search(r"(\d+)", str(nz[e]["size"] or "")) for e in ends if e in nz) if m]
        if dns:
            new["dn"] = max(dns)
        lines = self.piping.setdefault("lines", [])
        lines.append(new)
        return {"action": "line", "index": len(lines) - 1,
                "message": _("typical line {frm} → {to} created: one line per instance of {code}").format(frm=ends[0], to=ends[1], code=code)}

    # ------------------------------------------------------------------ what is already at the end of a line
    def _line_end_tags(self) -> set:
        """0.15.15: the tags of the objects that are an end of a plain line — nozzle by nozzle, in the database (loaded lines) or
        in the piping model (lines not loaded yet). Such an object is on its place: it is not proposed in-line, on a tap or mounted."""
        out = {r["tag15p"] for r in self.db.rows(
            "SELECT t.tag15p FROM line l JOIN v_tag t ON t.sub_equipment_id IN (l.from_sub_equipment_id, l.to_sub_equipment_id) WHERE l.status = 'active'")}
        for ln in self.piping.get("lines", []) or []:
            if ln.get("typical"):
                continue
            for side in ("from", "to"):
                tag, sep, _noz = str(ln.get(side) or "").partition(":")
                if sep and tag:
                    out.add(tag)
        return out

    def _typ_line_end_roles(self, code: str) -> set:
        """0.15.15: the roles of the items of a typical that are an end of one of its lines ('CODE.role:N1')."""
        out = set()
        for _i, f, t in self._typ_lines(code):
            for ref in (f, t):
                m = TYP_REF_RE.match(ref or "")
                if m and m[1] == code:
                    out.add(m[2])
        return out

    # ------------------------------------------------------------------ mounting
    def mountable(self, st: dict) -> list[dict]:
        """Objects that can go on the nozzle: those made to be mounted that are on nothing (instruments, caps) and the in-line
        objects on no line and on no nozzle (a valve bolted on the tank). The unit of the host first."""
        if st.get("typical"):
            return []
        placed = {r["tag15p"] for r in self.db.rows("SELECT tag15p FROM v_inline_item")} | {r["item"] for r in self.db.rows("SELECT item FROM v_mounted")}
        placed |= self._line_end_tags()                    # 0.15.15: a valve at the end of a line is on its place
        inline = {r["tag15p"]: r for r in self.db.rows(
            "SELECT t.tag15p, se.name AS item, se.class_code, e.name AS equipment, c.code || u.code AS unit_full FROM sub_equipment se "
            "JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id "
            "WHERE se.status = 'active' AND e.status = 'active' AND se.class_code IN (%s)" % ",".join("?" * len(self.inline)), tuple(sorted(self.inline)))} if self.inline else {}
        drafts = {str(x) for _i, ln in cn.drafts(self.piping) for x in ln.get("inline") or []}
        out = []
        for r in self.db.rows("SELECT tag15p, item, class_code, equipment, unit_full FROM v_unmounted"):
            out.append({"tag": r["tag15p"], "item": r["item"], "cls": r["class_code"], "equipment": r["equipment"], "unit": r["unit_full"],
                        "kind": _("to mount"), "made": True})
        seen = {o["tag"] for o in out}
        taps = {r["item"] for r in self.db.rows("SELECT item FROM v_tap WHERE item IS NOT NULL")}
        taps |= {str(tp.get("item")) for ln in self.piping.get("lines", []) or [] if not ln.get("typical")
                 for tp in ln.get("taps") or [] if isinstance(tp, dict) and tp.get("item")}
        for r in self.db.rows(                             # 0.15.15: instruments made to be mounted that do not have their connection yet
                "SELECT t.tag15p, se.id, se.name AS item, se.class_code, e.name AS equipment, c.code || u.code AS unit_full FROM sub_equipment se "
                "JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id "
                "WHERE se.status = 'active' AND e.status = 'active' AND se.mounted_on_id IS NULL "
                "AND NOT EXISTS (SELECT 1 FROM component co WHERE co.sub_equipment_id = se.id AND co.kind = 'nozzle' AND co.rank = 'mount') ORDER BY t.tag15p"):
            if r["tag15p"] in seen or r["tag15p"] in placed or r["tag15p"] in taps or r["tag15p"] in drafts:
                continue
            if self.db.made_to_mount(r["class_code"], self.db.variant_of(r["id"])):
                out.append({"tag": r["tag15p"], "item": r["item"], "cls": r["class_code"], "equipment": r["equipment"], "unit": r["unit_full"],
                            "kind": _("to mount — its process connection is added"), "made": True})
                seen.add(r["tag15p"])
        line_tap = st.get("tag") is None and st.get("rank") == "tap"          # 0.15.28 (point 19): a tap of a line is a branch
        for tag, r in inline.items():
            if line_tap and cn.tap_refused(self.db.catalog, r["class_code"]):
                continue
            if tag not in placed and tag not in drafts and tag not in seen and tag != st["tag"]:
                out.append({"tag": tag, "item": r["item"], "cls": r["class_code"], "equipment": r["equipment"], "unit": r["unit_full"], "kind": _("valve / in-line object")})
        tap = st["rank"] == "tap"
        return sorted((o for o in out if o["tag"] != st["tag"]),
                      key=lambda o: (o["unit"] != st["unit"], bool(o.get("made")) != tap, o["tag"]))

    def _line_unit(self, ln: dict) -> str:
        for ref in (ln.get("from"), ln.get("to")):
            u = self.db.scalar("SELECT c.code || u.code FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id JOIN unit u ON u.id = se.unit_id "
                               "JOIN cell c ON c.id = u.cell_id WHERE t.tag15p = ?", (str(ref or "").partition(":")[0],))
            if u:
                return u
        return ""

    def tap_candidates(self, ln: dict) -> list[dict]:
        """0.13.7: what can go on a tap of this (plain) line — the same objects as on a tap nozzle: instruments and caps on
        nothing first, then the valves on no line; the unit of the line first."""
        if ln.get("typical"):
            return self._typ_free(ln["typical"], taps=True)
        return self.mountable({"tag": None, "unit": self._line_unit(ln), "rank": "tap", "typical": None})

    def _typ_free(self, code: str, taps: bool) -> list[dict]:
        """0.13.8: the items of a typical that are on nothing yet, by role ('CODE.role') — from the files, a typical has no
        tags. In-line: the in-line classes that no line of the typical crosses, mounted on nothing. Taps: the items made to
        be mounted (a connection of rank mount: instruments, caps) first, then those same free in-line items (a drain valve)."""
        t = self._typical(code)
        if t is None:
            return []
        used = set()
        for ln in self.piping.get("lines", []) or []:
            if ln.get("typical") != code:
                continue
            used |= {str(x) for x in ln.get("inline") or []}
            used |= {str(tp.get("item")) for tp in ln.get("taps") or [] if isinstance(tp, dict) and tp.get("item")}
        used |= {u.split(".", 1)[1] for u in used if u.startswith(code + ".")}      # written with or without the code
        used |= self._typ_line_end_roles(code)                                      # 0.15.15: an end of a line of the typical
        out = []
        for s in t.get("sub", []) or []:
            role, cls = s.get("role"), s.get("class")
            if not role or role in used or f"{code}.{role}" in used or s.get("mounted_on"):
                continue
            made = any(self.db.nozzle_rank(c.get("role")) == "mount" for c in self.typ_components(t, s) if c.get("kind", "nozzle") == "nozzle")
            inline = cls in self.inline
            if taps and inline and cn.tap_refused(self.db.catalog, cls):          # 0.15.28 (point 19): not on a tap, in the line
                continue
            bare = not made and not inline and self.db.made_to_mount(cls, variant_text(s.get("attrs")))    # 0.15.15: without its connection yet
            if (taps and (made or inline or bare)) or (not taps and inline):
                kind = (_("to mount") if made and not inline else _("to mount — its process connection is added") if bare
                        else _("valve / in-line object"))
                out.append({"tag": f"{code}.{role}", "item": s.get("name", ""), "cls": cls, "equipment": code, "unit": "", "near": True,
                            "kind": kind, "made": (made or bare) and not inline})
        return sorted(out, key=lambda o: (not o["made"] if taps else False, o["tag"]))

    def mount_request(self, item_tag: str, st: dict) -> dict:
        """The record connections.mount() wants, for ANY object on this nozzle (the Connections page decides by class; here the
        user chose Mount). The nozzle must be able to carry something."""
        if st.get("typical"):
            raise ValueError(_("an item of a typical is mounted in the typical: field mounted_on of the item"))
        if st["rank"] in ("mount", "none"):
            raise ValueError(_("{ref} is not a nozzle that carries an object").format(ref=st["ref"]))
        it = self.db.rows("SELECT se.id, se.class_code, se.name FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE t.tag15p = ? AND se.status = 'active'",
                          ((item_tag or "").strip(),))
        if not it:
            raise KeyError(_("'{tag}' is not the tag of a loaded item").format(tag=item_tag))
        return {"item": {"tag": item_tag.strip(), "sid": it[0]["id"], "class": it[0]["class_code"], "name": it[0]["name"]}, "kind": "nozzle",
                "host": st["tag"], "host_sid": st["sid"], "nozzle": st["nozzle"], "rank": st["rank"]}

    # ------------------------------------------------------------------ 0.15.22: mounting seen from both sides (points 9 and 11)
    @staticmethod
    def _roles_for(cls: str) -> tuple:
        from .by_role import mount_roles
        return mount_roles(cls or "")

    def fits(self, cls: str, nrole: str, same_place: bool) -> bool:
        """Is a nozzle of role `nrole` the usual place for an object of class `cls`? An instrument by the roles of its class (TT on
        the thermowell, LS on the high / low switch nozzle — by_role.MOUNT_ROLES), any other object (a valve, a cap) when the
        nozzle is in the same equipment (same_place). The others are offered under 'show all'."""
        roles = self._roles_for(cls)
        return (nrole or "") in roles if roles else bool(same_place)

    def mount_places(self, tag: str) -> list[dict]:
        """Where a loaded item can be mounted (Mount from its form): the free nozzles of the other objects (no line, nothing on
        them, a rank that carries something) and the open taps of the plain lines. [{kind: nozzle | tap, value, place, host, item,
        cls, equipment, unit, pertinent, guide (nozzle) | line, tap (tap)}] — pertinent: the role of the class (fits) for a nozzle,
        the same unit for a tap; pertinent first."""
        it = self.db.rows("SELECT se.id, se.class_code, se.equipment_id, c.code || u.code AS unit_full FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                          "JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id WHERE t.tag15p = ? AND se.status = 'active'", (tag,))
        if not it:
            return []
        it = it[0]
        roles = self._roles_for(it["class_code"])
        out = []
        for r in self.db.rows("SELECT n.tag15p, n.item, n.class_code, n.nozzle, n.role, n.rank, n.line, n.carries, se.equipment_id, e.name AS equipment, "
                              "c.code || u.code AS unit_full FROM v_nozzle_list n JOIN v_tag t ON t.tag15p = n.tag15p JOIN sub_equipment se ON se.id = t.sub_equipment_id "
                              "JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id "
                              "WHERE se.status = 'active' AND e.status = 'active' ORDER BY n.tag15p, n.nozzle"):
            if r["tag15p"] == tag or (r["rank"] or "main") in ("mount", "none") or r["line"] or r["carries"] or r["class_code"] in self.inline:
                continue
            ref = f"{r['tag15p']}:{r['nozzle']}"
            if cn._taken(self.piping, ref) is not None:
                continue
            pert = self.fits(it["class_code"], r["role"] or "", r["equipment_id"] == it["equipment_id"])
            out.append({"kind": "nozzle", "value": ref, "place": f"{r['nozzle']} {r['role'] or ''}".strip(), "host": r["tag15p"], "item": r["item"],
                        "cls": r["class_code"], "equipment": r["equipment"], "unit": r["unit_full"], "pertinent": pert, "guide": ref,
                        "order": roles.index(r["role"]) if r["role"] in roles else len(roles)})
        no_tap = cn.tap_refused(self.db.catalog, it["class_code"])                # 0.15.28 (point 19): a check valve is not on a tap
        for i, ln in enumerate(self.piping.get("lines", []) or []):
            if no_tap or not isinstance(ln, dict) or ln.get("typical") or not str(ln.get("number") or "").isdigit():
                continue
            unit = self._line_unit(ln)
            for tp in ln.get("taps") or []:
                if isinstance(tp, dict) and tp.get("name") and str(tp.get("item") or "").strip() in ("", "-"):
                    num = f"{int(ln['number']):04d}"
                    out.append({"kind": "tap", "value": f"{num}:{tp['name']}", "place": _("tap {tap}").format(tap=tp["name"]) + (f" ({tp['role']})" if tp.get("role") else ""),
                                "host": _("line {number}").format(number=num), "item": ln.get("service") or "", "cls": _("line"), "equipment": "",
                                "unit": unit, "pertinent": unit == it["unit_full"], "line": i, "tap": tp["name"], "order": 0})
        return sorted(out, key=lambda o: (not o["pertinent"], o["order"], o["unit"] != it["unit_full"], o["value"]))

    def typ_mount_places(self, code: str, role: str) -> list[dict]:
        """The same for an object of a typical, by role: the free nozzles of its other objects (ROLE:N, not the end of a line of the
        typical, nothing mounted on them) and the open taps of the lines of the typical."""
        t = self._typical(code)
        rec = next((x for x in (t or {}).get("sub", []) or [] if x.get("role") == role), None)
        if rec is None:
            return []
        roles = self._roles_for(rec.get("class") or "")
        used = {x for _i, f, to in self._typ_lines(code) for x in (f, to)}
        carried = set()
        for x in t.get("sub", []) or []:
            host, sep, noz = str(x.get("mounted_on") or "").partition(":")
            if sep and x is not rec:
                carried.add((host, noz))
        out = []
        for n in self._typ_nozzles(code):
            if n["role"] == role or n["rank"] in ("mount", "none") or n["cls"] in self.inline:
                continue
            if f"{code}.{n['role']}:{n['nozzle']}" in used or (n["role"], n["nozzle"]) in carried or (n["nrole"] and (n["role"], n["nrole"]) in carried):
                continue
            out.append({"kind": "nozzle", "value": f"{n['role']}:{n['nozzle']}", "place": f"{n['nozzle']} {n['nrole']}".strip(), "host": f"{code}.{n['role']}",
                        "item": n["name"], "cls": n["cls"], "equipment": code, "unit": "", "pertinent": self.fits(rec.get("class") or "", n["nrole"], True),
                        "order": roles.index(n["nrole"]) if n["nrole"] in roles else len(roles)})
        no_tap = cn.tap_refused(self.db.catalog, rec.get("class"))                # 0.15.28 (point 19)
        for i, ln in enumerate(self.piping.get("lines", []) or []):
            if no_tap or not isinstance(ln, dict) or ln.get("typical") != code:
                continue
            for tp in ln.get("taps") or []:
                if isinstance(tp, dict) and tp.get("name") and str(tp.get("item") or "").strip() in ("", "-"):
                    out.append({"kind": "tap", "value": f"{ln.get('from')}>{tp['name']}", "place": _("tap {tap}").format(tap=tp["name"]) + (f" ({tp['role']})" if tp.get("role") else ""),
                                "host": typ_line_label(ln), "item": ln.get("service") or "",
                                "cls": _("line"), "equipment": code, "unit": "", "pertinent": True, "line": i, "tap": tp["name"], "order": 0})
        return sorted(out, key=lambda o: (not o["pertinent"], o["order"], o["value"]))

    def mounted_where(self, tag: str | None = None, code: str | None = None, role: str | None = None) -> dict | None:
        """What an object is mounted on (its form shows it read-only): {kind: nozzle, ref} from 'mounted_on', or {kind: tap,
        line (index), number, tap} from the taps of the lines. A loaded item by its tag; an object of a typical by code and role."""
        if code:
            rec = next((x for x in (self._typical(code) or {}).get("sub", []) or [] if x.get("role") == role), None)
            if rec and str(rec.get("mounted_on") or "").strip():
                return {"kind": "nozzle", "ref": str(rec["mounted_on"]).strip()}
            names = {f"{code}.{role}", str(role)}
            for i, ln in enumerate(self.piping.get("lines", []) or []):
                if isinstance(ln, dict) and ln.get("typical") == code:
                    for tp in ln.get("taps") or []:
                        if isinstance(tp, dict) and str(tp.get("item") or "") in names:
                            return {"kind": "tap", "line": i, "number": None, "tap": tp.get("name") or "?",
                                    "label": typ_line_label(ln)}
            return None
        for e in self.pfd.get("equipment", []) or []:
            for x in e.get("sub", []) or []:
                if isinstance(x, dict) and x.get("tag") == tag and str(x.get("mounted_on") or "").strip():
                    return {"kind": "nozzle", "ref": str(x["mounted_on"]).strip()}
        for i, ln in enumerate(self.piping.get("lines", []) or []):
            if isinstance(ln, dict) and not ln.get("typical"):
                for tp in ln.get("taps") or []:
                    if isinstance(tp, dict) and str(tp.get("item") or "") == tag:
                        num = f"{int(ln['number']):04d}" if str(ln.get("number") or "").isdigit() else "?"
                        return {"kind": "tap", "line": i, "number": num, "tap": tp.get("name") or "?", "label": _("line {number}").format(number=num)}
        return None

    def mountable_rows(self, st: dict) -> list[dict]:
        """The objects that can go on the nozzle of the start (Connect from the nozzle page), each with 'pertinent': an instrument
        whose class goes on a nozzle of this role, or another object (a valve, a cap) of the same unit. A start of a typical: the
        objects of the typical that are on nothing yet (by role)."""
        if st.get("typical"):
            rows = [dict(o) for o in self._typ_free(st["typical"], taps=True) if o["tag"] != st["tag"]]
            for o in rows:
                o["pertinent"] = self.fits(o["cls"], st["nrole"], True)
        else:
            rows = [dict(o) for o in self.mountable(st)]
            for o in rows:
                o["pertinent"] = self.fits(o["cls"], st["nrole"], o["unit"] == st["unit"])
        return sorted(rows, key=lambda o: (not o["pertinent"], o["unit"] != st.get("unit"), o["tag"]))

    # ------------------------------------------------------------------ in-line objects for a line
    def dead_ends(self) -> list[dict]:
        """0.13.11: ends of the lines of the file that name an object deleted before the program cleaned up after a deletion — a tag
        the database has retired, a role its typical no longer has. [{index, side, ref}]"""
        out = []
        for i, ln in enumerate(self.piping.get("lines", []) or []):
            code = ln.get("typical")
            roles = {s.get("role") for s in (self._typical(code) or {}).get("sub", []) or []} if code else set()
            for side in ("from", "to"):
                ref = str(ln.get(side) or "").strip()
                left = ref.rsplit(":", 1)[0] if ":" in ref else ""
                if code:
                    m = re.match(r"^([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)$", left)
                    dead = bool(m and m[1] == code and self._typical(code) and m[2] not in roles)
                else:
                    dead = bool(left) and self.db.scalar("SELECT se.status FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                                                         "WHERE t.tag15p = ?", (left,)) == "deleted"
                if dead:
                    out.append({"index": i, "side": side, "ref": ref})
        return out

    def open_lines(self, st: dict) -> list[dict]:
        """0.13.11: the lines with an open end (the object they ended at was deleted) that this nozzle can take — a plain nozzle
        the plain lines, a nozzle of a typical the lines of its typical; 'from' open wants a nozzle a line can start at, 'to' open
        one it can end at. Nothing when the nozzle is already the end of a line. [{index, side, label, other, service, dn}]"""
        lines = self.piping.get("lines", []) or []
        code = st.get("typical")
        ref = st.get("end") or st["ref"]                         # 0.15.38: a port of a typical is port:CODE in the lines
        if any((ln.get("typical") or None) == code and ref in (self._typ_norm(code, ln.get("from")) if code else str(ln.get("from") or ""),
                                                               self._typ_norm(code, ln.get("to")) if code else str(ln.get("to") or "")) for ln in lines):
            return []
        out = []
        for i, ln in enumerate(lines):
            if (ln.get("typical") or None) != code:
                continue
            for side, fits in (("from", _src), ("to", _dst)):
                if str(ln.get(side) or "").strip().lower() != OPEN_END or not fits(st.get("direction")):
                    continue
                other = str(ln.get("to" if side == "from" else "from") or "")
                num = ln.get("number")
                label = _("line {number}").format(number=f"{int(num):04d}") if str(num).isdigit() else typ_line_label(ln)
                out.append({"index": i, "side": side, "label": label, "other": other, "service": ln.get("service") or "", "dn": ln.get("dn") or ""})
        return out

    def inline_candidates(self, ln: dict) -> list[dict]:
        """In-line objects on no line yet (and not mounted, and not the end of a line), for the form of a plain line: those of the
        units of its ends first."""
        if ln.get("typical"):
            return self._typ_free(ln["typical"], taps=False)
        if not self.inline:
            return []
        placed = {r["tag15p"] for r in self.db.rows("SELECT tag15p FROM v_inline_item")} | {r["item"] for r in self.db.rows("SELECT item FROM v_mounted")}
        placed |= {str(x) for l2 in self.piping.get("lines", []) or [] for x in l2.get("inline") or []}
        placed |= self._line_end_tags()                    # 0.15.15: a valve that ends a line, nozzle by nozzle, is not offered again
        units = set()
        for ref in (ln.get("from"), ln.get("to")):
            tag = str(ref or "").partition(":")[0]
            u = self.db.scalar("SELECT c.code || u.code FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id JOIN unit u ON u.id = se.unit_id "
                               "JOIN cell c ON c.id = u.cell_id WHERE t.tag15p = ?", (tag,))
            if u:
                units.add(u)
        out = []
        for r in self.db.rows("SELECT t.tag15p, se.name AS item, se.class_code, c.code || u.code AS unit_full FROM sub_equipment se "
                              "JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id "
                              "WHERE se.status = 'active' AND e.status = 'active' AND e.typical_code IS NULL AND se.class_code IN (%s) ORDER BY t.tag15p"
                              % ",".join("?" * len(self.inline)), tuple(sorted(self.inline))):
            if r["tag15p"] not in placed:
                out.append({"tag": r["tag15p"], "item": r["item"], "cls": r["class_code"], "unit": r["unit_full"], "near": r["unit_full"] in units})
        return sorted(out, key=lambda o: (not o["near"], o["tag"]))
