"""Lines drawn by hand in the P&ID (0.11.13) — the drawing proposes, the database confirms.

An edge drawn in draw.io between two nozzles of the P&ID (sheets 'pid-…' and typical pages 'typ-…'; the instance
pages are regenerated and not read) is a *proposal* of a line of the piping model. Edges through in-line objects
(tank:N2 → valve → pump:N1, the valve's symbol or its nozzles) are chained into one proposal with the valves in
`inline`. A typical page gives typical lines (`CODE.role:N2`, `port:IN`).

  proposals(db, drawing, piping)   -> [{n, page, from, to, through, typical, edges, status, note, dn, service}]
  accept(db, piping, props, which) -> lines appended to the piping model (dict changed in place), messages

status: new (can be accepted) · exists (the piping model has that line already) · differs (same ends, other in-line
objects) · conflict (an end is already on another line) · incomplete (an end is a symbol without a nozzle and no single
free nozzle fits, or an end is not a P&ID object) · branch (three or more ends joined: draw a tee or connect step by step).

After the piping Load, `pid` recognises the hand edges of an accepted line (same ends as an active line), removes them
and gives their waypoints to the generated line: the line is now owned by the database, the layout by the drawing.
"""

import re
from xml.etree import ElementTree as ET

from ..i18n import _

READ_PAGES = re.compile(r"^(pid-|typ-)")
GENERATED_ID = re.compile(r"^(0|equipment|lines|instrumentation|nozzle_descriptions|reducer_sizes|notes|ai_notes|parking|sheet|sh\d+|note-sh\d+|[otisblxgpmd]:.*|nd:.*|rs:.*|lw:.*|ex:.*|pk:.*|dg:.*)$")


def _dn(v) -> int | None:
    m = re.search(r"(\d+)", str(v or ""))
    return int(m.group(1)) if m and not str(v).strip().endswith('"') else None


class Resolver:
    """Cell id of the P&ID -> end descriptor {key, ref, kind: nozzle|inline|object|terminal|port, tag, typical, sid, direction}."""

    def __init__(self, db):
        self.db = db
        self.inline = set(db.catalog.get("inline_classes", []))
        self._cache = {}

    def _obj(self, tag: str | None, typical: str | None, role: str | None):
        if typical:
            rows = self.db.rows("SELECT se.id, se.class_code FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id WHERE e.typical_code = ? "
                                "AND se.role = ? AND se.status = 'active' AND e.status = 'active' ORDER BY e.n LIMIT 1", (typical, role))
        else:
            rows = self.db.rows("SELECT se.id, se.class_code FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE t.tag15p = ? "
                                "AND se.status = 'active'", (tag,))
        return rows[0] if rows else None

    def end(self, cid: str) -> dict | None:
        if cid in self._cache:
            return self._cache[cid]
        out = None
        parts = (cid or "").split(":")
        if parts[0] == "o" and len(parts) in (2, 3):
            o = self._obj(parts[1], None, None)
            if o:
                out = self._make(parts[1], None, o, parts[2] if len(parts) == 3 else None)
        elif parts[0] == "t" and len(parts) >= 3:
            code = parts[1]
            if parts[2] == "port" and len(parts) == 4:
                p = self.db.rows("SELECT direction FROM typical_port WHERE typical_code = ? AND code = ?", (code, parts[3]))
                out = {"key": f"P:{code}:{parts[3]}", "ref": f"port:{parts[3]}", "kind": "port", "typical": code,
                       "direction": {"in": "out", "out": "in"}.get(p[0]["direction"], "bidir") if p else None}   # an 'in' port feeds the typical
            elif len(parts) in (3, 4):
                o = self._obj(None, code, parts[2])
                if o:
                    out = self._make(f"{code}.{parts[2]}", code, o, parts[3] if len(parts) == 4 else None)
        elif parts[0] == "b" and len(parts) >= 3:
            code = parts[-1]
            t = self.db.rows("SELECT code, direction, service, kind FROM terminal WHERE code = ?", (code,))
            if t and t[0]["kind"] in ("process", "utility"):
                out = {"key": f"T:{code}", "ref": code, "kind": "terminal", "typical": None,
                       "direction": "out" if t[0]["direction"] == "in" else "in", "service": t[0]["service"]}   # BL in = a source
        self._cache[cid] = out
        return out

    def _make(self, objref: str, typical: str | None, o, noz: str | None) -> dict:
        if o["class_code"] in self.inline:
            return {"key": f"I:{objref}", "ref": objref, "kind": "inline", "typical": typical, "sid": o["id"]}
        if noz:
            c = self.db.rows("SELECT name, role, direction FROM component WHERE sub_equipment_id = ? AND name = ? AND kind = 'nozzle'", (o["id"], noz))
            if c:
                size = self.db.scalar("SELECT a.value FROM attr a JOIN component co ON co.id = a.owner_id WHERE a.owner_kind = 'component' "
                                      "AND co.sub_equipment_id = ? AND co.name = ? AND a.key = 'size'", (o["id"], noz))
                return {"key": f"N:{objref}:{noz}", "ref": f"{objref}:{noz}", "kind": "nozzle", "typical": typical, "sid": o["id"],
                        "direction": c[0]["direction"], "role": c[0]["role"], "size": size}
        return {"key": f"O:{objref}", "ref": objref, "kind": "object", "typical": typical, "sid": o["id"]}

    def free_nozzle(self, end: dict, want: str, used: set) -> dict | None:
        """The single free nozzle of an object with direction `want` (in / out), or None."""
        rows = self.db.rows("SELECT name, role, direction FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' AND direction = ? ORDER BY id",
                            (end["sid"], want))
        free = [r for r in rows if f"{end['ref']}:{r['name']}" not in used]
        if len(free) != 1:
            return None
        c = free[0]
        size = self.db.scalar("SELECT a.value FROM attr a JOIN component co ON co.id = a.owner_id WHERE a.owner_kind = 'component' "
                              "AND co.sub_equipment_id = ? AND co.name = ? AND a.key = 'size'", (end["sid"], c["name"]))
        return {**end, "key": f"N:{end['ref']}:{c['name']}", "ref": f"{end['ref']}:{c['name']}", "kind": "nozzle", "direction": c["direction"],
                "role": c["role"], "size": size, "guessed": True}


def hand_edges(drawing: ET.Element) -> list[dict]:
    """Edges drawn by hand on the unit and typical pages: [{page, page_name, id, source, target, geometry}]."""
    from .pid_drawio import diagram_root
    out = []
    for diag in drawing.iter("diagram"):
        if not READ_PAGES.match(diag.get("id") or ""):
            continue
        root = diagram_root(diag)
        if root is None:
            continue
        for c in root.iter("mxCell"):
            cid = c.get("id") or ""
            if c.get("edge") != "1" or GENERATED_ID.match(cid) or c.get("parent") == "sheet":
                continue
            if (c.get("source") or "").startswith("i:") or (c.get("target") or "").startswith("i:"):
                continue                     # 0.14.2: a block of an instance on a sheet is regenerated from its typical page
            out.append({"page": diag.get("id"), "page_name": diag.get("name"), "id": cid, "source": c.get("source"), "target": c.get("target"),
                        "geometry": c.find("mxGeometry")})
    return out


def _line_key(ln: dict) -> tuple:
    return (str(ln.get("from", "")), str(ln.get("to", "")), ln.get("typical") or None)


def chains(db, drawing: ET.Element) -> list[dict]:
    """Hand edges grouped into chains end -> in-line objects -> end, oriented from the source side."""
    res = Resolver(db)
    edges = hand_edges(drawing)
    out = []
    by_page = {}
    for e in edges:
        by_page.setdefault(e["page"], []).append(e)
    for page, es in by_page.items():
        adj, nodes = {}, {}
        bad = []
        for e in es:
            a, b = res.end(e["source"]) if e["source"] else None, res.end(e["target"]) if e["target"] else None
            if not a or not b:
                bad.append(e)
                continue
            # an edge on the symbol of an item (not a nozzle): an end of its own, it never joins two edges into one chain
            a, b = ({**a, "key": a["key"] + "#" + e["id"]} if a["kind"] == "object" else a), ({**b, "key": b["key"] + "#" + e["id"]} if b["kind"] == "object" else b)
            nodes[a["key"]], nodes[b["key"]] = a, b
            adj.setdefault(a["key"], []).append((b["key"], e, False))
            adj.setdefault(b["key"], []).append((a["key"], e, True))
        for e in bad:
            ends = [x for x in (res.end(e["source"]) if e["source"] else None, res.end(e["target"]) if e["target"] else None) if x]
            out.append({"page": page, "page_name": e["page_name"], "edges": [e], "ends": ends, "status": "incomplete",
                        "note": _("edge {id}: an end is not attached to a nozzle, an object or a terminal of the P&ID").format(id=e["id"])})
        seen = set()
        for start in adj:
            if start in seen:
                continue
            comp, stack = set(), [start]                     # connected component
            while stack:
                k = stack.pop()
                if k in comp:
                    continue
                comp.add(k)
                stack += [n for n, _e, _r in adj[k]]
            seen |= comp
            ends = [k for k in comp if nodes[k]["kind"] != "inline"]
            comp_edges = {id(e): e for k in comp for _n, e, _r in adj[k]}
            if len(ends) != 2 or any(len(adj[k]) > 2 for k in comp if nodes[k]["kind"] == "inline") or any(len(adj[k]) > 1 for k in ends):
                out.append({"page": page, "page_name": es[0]["page_name"], "edges": list(comp_edges.values()), "ends": [nodes[k] for k in ends],
                            "status": "branch", "note": _("{n} ends joined by hand edges: a line has two ends — draw a tee, or connect step by step in Connections").format(n=len(ends))})
                continue
            path, edges_in_order, prev, cur = [ends[0]], [], None, ends[0]
            while True:
                nxt = [(n, e, r) for n, e, r in adj[cur] if n != prev and e not in edges_in_order]
                if not nxt:
                    break
                n, e, r = nxt[0]
                edges_in_order.append(e)
                path.append(n)
                prev, cur = cur, n
                if nodes[n]["kind"] != "inline":
                    break
            out.append({"page": page, "page_name": es[0]["page_name"], "ends": [nodes[path[0]], nodes[path[-1]]],
                        "through": [nodes[k] for k in path[1:-1]], "edges": edges_in_order, "status": None, "note": ""})
    return out


def describe(db, end: dict) -> str:
    """0.13.14: an end in words — 'Feed buffer tank, N2 Outlet' — a tag and N1 alone do not say what it is."""
    if not end:
        return ""
    kind = end.get("kind")
    if kind == "terminal":
        return db.scalar("SELECT name FROM terminal WHERE code = ?", (end["ref"],)) or ""
    if kind == "port":
        name = db.scalar("SELECT name FROM typical_port WHERE typical_code = ? AND code = ?", (end.get("typical"), end["ref"][5:]))
        return _("port {name}").format(name=name or end["ref"][5:])
    item = db.scalar("SELECT name FROM sub_equipment WHERE id = ?", (end.get("sid"),)) or ""
    if kind == "nozzle":
        noz = end["ref"].rsplit(":", 1)[-1]
        role = end.get("role") or ""
        names = {k: (v or {}).get("name") for k, v in ((getattr(db, "ccat", None) or {}).get("roles") or {}).items()}     # 0.15.89: with the levels
        return f"{item}, {noz} {names.get(role) or role}".strip()
    return item



def proposals(db, drawing: ET.Element, piping: dict) -> list[dict]:
    res = Resolver(db)
    lines = piping.get("lines", []) or []
    used = set()
    for ln in lines:
        used |= {str(ln.get("from", "")), str(ln.get("to", ""))}
    out = []
    for n, ch in enumerate(chains(db, drawing), start=1):
        p = {"n": n, "page": ch["page"], "page_name": ch["page_name"], "edges": [e["id"] for e in ch["edges"]], "status": ch["status"],
             "note": ch["note"], "from": "", "to": "", "through": [], "typical": None, "dn": None, "service": None}
        if ch["status"]:
            p["from"] = ch["ends"][0]["ref"] if ch["ends"] else "?"
            p["to"] = ch["ends"][1]["ref"] if len(ch["ends"]) > 1 else "?"
            p["from_desc"] = describe(db, ch["ends"][0]) if ch["ends"] else ""
            p["to_desc"] = describe(db, ch["ends"][1]) if len(ch["ends"]) > 1 else ""
            p["note"] = "; ".join(x for x in (_ends_note(p), p["note"]) if x)
            out.append(p)
            continue
        a, b = ch["ends"]
        through = ch["through"]
        # orientation: a line starts at an outlet / a source terminal / an 'in' port of a typical
        if a.get("direction") == "in" or b.get("direction") == "out":
            a, b, through = b, a, list(reversed(through))
            p["reversed"] = True
        notes = []
        for side, want in (("a", "out"), ("b", "in")):
            e = a if side == "a" else b
            if e["kind"] == "object":
                g = res.free_nozzle(e, want, used)
                if g:
                    notes.append(_("{obj}: nozzle {noz} assumed (the only free {dir} nozzle)").format(obj=e["ref"], noz=g["ref"].split(":")[-1], dir=want))
                    if side == "a":
                        a = g
                    else:
                        b = g
                else:
                    p["status"] = "incomplete"
                    notes.append(_("{obj}: the edge ends on the symbol — attach it to a nozzle").format(obj=e["ref"]))
        typ = {x.get("typical") for x in (a, b, *through) if x.get("typical")}
        if len(typ) > 1:
            p["status"] = "incomplete"
            notes.append(_("ends in different typicals"))
        p["typical"] = typ.pop() if len(typ) == 1 else None
        p["from"], p["to"], p["through"] = a["ref"], b["ref"], [t["ref"] for t in through]
        sizes = [_dn(x.get("size")) for x in (a, b) if x.get("size")]
        sizes = [s for s in sizes if s]
        if sizes:
            p["dn"] = max(sizes)
            if len(set(sizes)) > 1:
                notes.append(_("nozzle sizes differ ({sizes}): DN {dn} proposed, check it").format(sizes=", ".join(map(str, sizes)), dn=p["dn"]))
        from ..ops.connections import _hint
        p["service"] = _hint(db, a.get("role")) or _hint(db, b.get("role")) or a.get("service") or b.get("service")
        if not p["status"]:
            same = [ln for ln in lines if {str(ln.get("from")), str(ln.get("to"))} == {p["from"], p["to"]} and (ln.get("typical") or None) == p["typical"]]
            if same:
                p["status"] = "exists" if [str(x) for x in same[0].get("inline", []) or []] == p["through"] else "differs"
                if p["status"] == "differs":
                    notes.append(_("the piping model has this line through {inline}").format(inline=", ".join(same[0].get("inline", []) or []) or "—"))
            elif p["to"] in used and b["kind"] != "terminal":
                p["status"] = "conflict"
                notes.append(_("{ref} is already on another line of the piping model").format(ref=p["to"]))
            elif p["from"] in used and a["kind"] == "nozzle":
                p["status"] = "conflict"
                notes.append(_("{ref} already feeds a line: connect it in Connections (a tee is made there)").format(ref=p["from"]))
            else:
                p["status"] = "new"
        p["from_desc"], p["to_desc"] = describe(db, a), describe(db, b)
        p["note"] = "; ".join(x for x in (_ends_note(p), *notes) if x)
        out.append(p)
    return out


def _ends_note(p: dict) -> str:
    parts = [_("from: {text}").format(text=p["from_desc"]) if p.get("from_desc") else "", _("to: {text}").format(text=p["to_desc"]) if p.get("to_desc") else ""]
    return " — ".join(x for x in parts if x)


def delete(path, edge_ids: list[str]) -> int:
    """0.13.14: takes hand edges out of the drawing file (a proposal that is not wanted). Returns how many cells were removed."""
    tree = ET.parse(path)
    want, n = set(edge_ids), 0
    for parent in list(tree.getroot().iter()):
        for child in list(parent):
            if child.get("id") in want and child.tag in ("mxCell", "object", "UserObject"):
                parent.remove(child)
                n += 1
    if n:
        ET.indent(tree)
        tree.write(path, encoding="utf-8", xml_declaration=False)
    return n


def accept(piping: dict, props: list[dict], which: list[int] | None = None) -> list[str]:
    """Append the 'new' proposals (all, or the numbers in `which`) to the piping model. Returns messages."""
    msgs = []
    lines = piping.setdefault("lines", [])
    for p in props:
        if which is not None and p["n"] not in which:
            continue
        if p["status"] != "new":
            if which is not None:
                msgs.append(_("#{n} {frm} → {to}: {status} — not accepted").format(n=p["n"], frm=p["from"], to=p["to"], status=p["status"]))
            continue
        ln = {"from": p["from"], "to": p["to"]}
        if p["typical"]:
            ln = {"typical": p["typical"], **ln}
        if p["through"]:
            ln["inline"] = p["through"]
        if p["service"]:
            ln["service"] = p["service"]
        if p["dn"]:
            ln["dn"] = p["dn"]
        ln["note"] = _("drawn in the P&ID ({page})").format(page=p["page_name"])
        lines.append(ln)
        p["status"] = "accepted"
        msgs.append(_("#{n} line {frm} → {to} added to the piping model").format(n=p["n"], frm=p["from"], to=p["to"]) +
                    (f" ({_('through')} {', '.join(p['through'])})" if p["through"] else ""))
    return msgs


def registered(db, drawing: ET.Element) -> dict:
    """Hand chains whose line is now an active line of the database. Returns {"drop": {hand edge ids}, "geo": {key: [(geometry,
    reversed?) per segment]}} with key ('u', page id, number) on a unit page, ('t', page id, from_ref, to_ref) on a typical page
    (refs as resolved in the database, first instance) — the renderer gives the hand waypoints to the generated segments."""
    drop, geo = set(), {}
    for ch in chains(db, drawing):
        if ch["status"] or len(ch["ends"]) != 2:
            continue
        a, b = ch["ends"]
        rev = a.get("direction") == "in" or b.get("direction") == "out"
        if rev:
            a, b = b, a
        if a["kind"] == "object" or b["kind"] == "object":
            continue
        edges = list(reversed(ch["edges"])) if rev else ch["edges"]
        if ch["page"].startswith("typ-"):
            from .sheets import typ_page
            code = typ_page(ch["page"])[0]
            first = db.scalar("SELECT id FROM equipment WHERE typical_code = ? AND status = 'active' ORDER BY n LIMIT 1", (code,))

            def resolved(x):
                if x["kind"] == "port":
                    return f"{first}:{x['ref'][5:]}"
                if x["kind"] == "terminal":
                    return x["ref"]
                tag = db.scalar("SELECT tag15p FROM v_tag WHERE sub_equipment_id = ?", (x["sid"],))
                return f"{tag}:{x['ref'].split(':', 1)[1]}" if ":" in x["ref"] else tag
            fr, to = resolved(a), resolved(b)
            if not db.rows("SELECT 1 FROM line WHERE status = 'active' AND typical_code = ? AND from_ref = ? AND to_ref = ?", (code, fr, to)):
                continue
            key = ("t", ch["page"], fr, to)
        else:
            row = db.rows("SELECT number FROM line WHERE status = 'active' AND from_ref = ? AND to_ref = ? LIMIT 1", (a["ref"], b["ref"]))
            if not row:
                continue
            key = ("u", ch["page"], row[0]["number"])
        geo[key] = [(e["geometry"], rev) for e in edges]
        drop |= {e["id"] for e in edges}
    return {"drop": drop, "geo": geo}
