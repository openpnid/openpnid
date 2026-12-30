"""InterlockRenderer — the interlock bubble diagram (draw.io) from the project database, one page per unit.

The notation: a bubble per cause (object + condition: "LT001 HH alarm", "PU001 running", "LSH001") and a
bubble per target (the interlocked object); an arrow cause -> target per term, labelled NEG when the term is
negated; the arrows of an OR group are tied by a blue arc labelled OR (an edge connected to the two arrows);
the arrow style says the kind (permission dashed, interlock plain, trip red, absolute red double link).

Pages: one per unit of the targets ("30010 Feed buffer"); causes of other units are bubbles on that page too.
Cell ids are prefixed with the unit so one geometry map covers the whole file:
    <unit>:t:<tag>            target bubble
    <unit>:c:<ref>            cause bubble (ref = the term text: 30010LT001.LL, 30030PU001.on, state:RUN, IL-X)
    <unit>:e:<code>:<ref>     arrow of one term of interlock <code>
    <unit>:o:<code>:<g>:<k>   OR arc k of group g of interlock <code>
Same ownership as the other drawings: the drawing owns the layout (kept at every update), the database owns
the objects. `interlock_data()` is also what the cause & effect ODS reads.
"""

import html
import json
import math
from pathlib import Path
from xml.etree import ElementTree as ET

from .db import ProjectDB
from .i18n import _, doc_lang, for_lang

STYLE_FILE = Path(__file__).resolve().parent / "drawio_styles.json"
VALVE_CLASSES = {"XV", "TV", "PV", "LV", "FV", "CV"}


def interlock_data(db: ProjectDB) -> list[dict]:
    """[{unit_full, unit_name, interlocks: [{code, kind, target, target_name, class_code, safe_state, reset, delay_s,
    description, note, from_typical, logic, groups: [[{ref, neg, kind, object, code, object_name, class_code}]]}]}]
    ordered by unit then interlock sort."""
    units = {}
    for il in db.rows("SELECT i.*, u.name AS unit_name FROM v_interlock i JOIN unit u ON u.id = (SELECT unit_id FROM sub_equipment WHERE id = "
                      "(SELECT target_id FROM interlock WHERE id = i.interlock_id)) ORDER BY i.unit_full, "
                      "(SELECT sort FROM interlock WHERE id = i.interlock_id), i.code"):
        groups = {}
        for t in db.rows("SELECT * FROM v_interlock_term WHERE interlock_id = ? ORDER BY group_no, term_no", (il["interlock_id"],)):
            groups.setdefault(t["group_no"], []).append({"ref": t["ref"], "neg": bool(t["neg"]), "kind": t["ref_kind"], "object": t["object"],
                                                          "code": t["ref_code"], "object_name": t["object_name"], "class_code": t["class_code"]})
        rec = dict(il)
        rec["groups"] = [groups[g] for g in sorted(groups)]
        u = units.setdefault(il["unit_full"], {"unit_full": il["unit_full"], "unit_name": il["unit_name"], "interlocks": []})
        u["interlocks"].append(rec)
    return [units[k] for k in sorted(units)]


def term_label(term: dict, _d) -> str:
    """Two-line label of a cause bubble: object, then the condition (document language)."""
    k, obj, code, cls = term["kind"], term["object"], term["code"], term["class_code"]
    if k == "alarm":
        return f"<b>{html.escape(obj)}</b><br>{html.escape(_d('{type} alarm').format(type=code))}"
    if k == "threshold":
        return f"<b>{html.escape(obj)}</b><br>{html.escape(code)}"
    if k == "switch":      # 0.10.8: LS001 + what it detects (high-high, open...), from the attribute switch_function
        return f"<b>{html.escape(obj)}</b>" + (f"<br>{html.escape(code)}" if code else "")
    if k == "onoff":
        if cls in VALVE_CLASSES:
            word = _d("open") if code == "on" else _d("closed")
        else:
            word = _d("running") if code == "on" else _d("stopped")
        return f"<b>{html.escape(obj)}</b><br>{html.escape(word)}"
    if k == "state":
        return f"<i>{html.escape(_d('state'))}</i><br><b>{html.escape(obj)}</b>"
    if k == "interlock":
        return f"<b>{html.escape(obj)}</b><br>{html.escape(_d('healthy'))}"
    return html.escape(term["ref"])


class InterlockRenderer:
    def __init__(self, db: ProjectDB, styles: dict | None = None):
        self.db = db
        self.st = styles or json.loads(STYLE_FILE.read_text(encoding="utf-8"))
        self._d = for_lang(doc_lang(db.config))
        self.prev_v, self.prev_e = {}, {}
        self.kept = self.placed = 0
        self.pages = 0

    # ------------------------------------------------------ existing drawing
    def load_previous(self, path: Path) -> None:
        tree = ET.parse(path)
        for page in tree.iter("diagram"):
            cells = {c.get("id"): c for c in page.iter("mxCell")}
            for obj in page.iter("object"):
                c = obj.find("mxCell")
                if c is not None:
                    cells[obj.get("id")] = c
            for cid, c in cells.items():
                g = c.find("mxGeometry")
                if cid is None or g is None:
                    continue
                if c.get("vertex") == "1":
                    self.prev_v[cid] = (float(g.get("x", 0)), float(g.get("y", 0)), float(g.get("width", 0)), float(g.get("height", 0)))
                elif c.get("edge") == "1":
                    style = dict(kv.split("=", 1) for kv in (c.get("style") or "").split(";") if "=" in kv)
                    off = g.find("mxPoint[@as='offset']")
                    self.prev_e[cid] = {"src": c.get("source"), "tgt": c.get("target"),
                                        "anchors": {k: style[k] for k in ("exitX", "exitY", "entryX", "entryY", "exitPerimeter", "entryPerimeter") if k in style},
                                        "points": [[float(p.get("x", 0)), float(p.get("y", 0))] for p in g.findall("Array/mxPoint")],
                                        "label": {"x": g.get("x"), "y": g.get("y"), "dx": off.get("x") if off is not None else None,
                                                  "dy": off.get("y") if off is not None else None}}

    def _geom(self, cid, default):
        if cid in self.prev_v:
            self.kept += 1
            return self.prev_v[cid]
        self.placed += 1
        return default

    # --------------------------------------------------------------- helpers
    @staticmethod
    def _style(d: dict) -> str:
        return ";".join(f"{k}={v}" for k, v in d.items() if not k.startswith("_")) + ";"

    def _vertex(self, root, cid, label, style, x, y, w, h, **attrs):
        obj = ET.SubElement(root, "object", id=cid, label=label, **attrs)
        cell = ET.SubElement(obj, "mxCell", style=self._style(style), vertex="1", parent="1")
        ET.SubElement(cell, "mxGeometry", x=f"{x}", y=f"{y}", width=f"{w}", height=f"{h}", **{"as": "geometry"})

    def _edge(self, root, cid, label, style, src, tgt, **attrs):
        prev = self.prev_e.get(cid)
        if prev and (prev["src"], prev["tgt"]) == (src, tgt):
            style = dict(style, **prev["anchors"])
        else:
            prev = None
        obj = ET.SubElement(root, "object", id=cid, label=label, **attrs)
        cell = ET.SubElement(obj, "mxCell", style=self._style(style), edge="1", parent="1", source=src, target=tgt)
        geo = ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})
        if prev:
            lab = prev["label"]
            for k in ("x", "y"):
                if lab[k] is not None:
                    geo.set(k, lab[k])
            if lab["dx"] is not None or lab["dy"] is not None:
                ET.SubElement(geo, "mxPoint", x=lab["dx"] or "0", y=lab["dy"] or "0", **{"as": "offset"})
            if prev["points"]:
                arr = ET.SubElement(geo, "Array", **{"as": "points"})
                for x, y in prev["points"]:
                    ET.SubElement(arr, "mxPoint", x=f"{x}", y=f"{y}")

    # ----------------------------------------------------------------- build
    def build(self) -> ET.Element:
        mxfile = ET.Element("mxfile", host="openpnid", type="device")
        data = interlock_data(self.db)
        if not data:
            raise ValueError(_("no interlocks in the database — add an 'interlocks' section to the control model and load it"))
        for unit in data:
            self._page(mxfile, unit)
            self.pages += 1
        return mxfile

    def _page(self, mxfile, unit: dict):
        u = unit["unit_full"]
        diagram = ET.SubElement(mxfile, "diagram", id=f"il-{u}", name=f"{u} {unit['unit_name']}")
        model = ET.SubElement(diagram, "mxGraphModel", grid="1", gridSize="10", guides="1", tooltips="1", connect="1", arrows="1",
                              fold="1", page="1", pageScale="1", pageWidth="1654", pageHeight="1169", math="0", shadow="0")
        root = ET.SubElement(model, "root")
        ET.SubElement(root, "mxCell", id="0")
        ET.SubElement(root, "mxCell", id="1", parent="0")
        L = self.st["il_layout"]
        x0, y0 = L["origin"]
        b, tb, gap, rgap, per_row = L["bubble"], L["target_bubble"], L["gap_x"], L["row_gap"], L["per_row"]
        _d = self._d
        # causes: distinct refs on the page, in order of first use
        causes = {}
        for il in unit["interlocks"]:
            for g in il["groups"]:
                for t in g:
                    causes.setdefault(t["ref"], t)
        for i, (ref, t) in enumerate(causes.items()):
            cid = f"{u}:c:{ref}"
            x = x0 + (i % per_row) * (b + gap)
            y = y0 + (i // per_row) * (b + rgap)
            self._vertex(root, cid, term_label(t, _d), self.st["il_cause"], *self._geom(cid, (x, y, b, b)),
                         p15_type="il_cause", p15_ref=ref, tooltip=t["object_name"] or "")
        # targets: distinct tags
        targets = {}
        for il in unit["interlocks"]:
            targets.setdefault(il["target"], il)
        rows_of_causes = (len(causes) - 1) // per_row + 1
        ty = max(L["target_y"], y0 + rows_of_causes * (b + rgap) + 60)
        for i, (tag, il) in enumerate(targets.items()):
            cid = f"{u}:t:{tag}"
            x = x0 + i * (tb + gap) * 2
            label = f"<b>{html.escape(tag)}</b><br><span style='font-size:8px'>{html.escape(il['target_name'] or '')}</span>"
            self._vertex(root, cid, label, self.st["il_target"], *self._geom(cid, (x, ty, tb, tb)),
                         p15_type="il_target", p15_ref=tag, tooltip=il["target_name"] or "")
        # arrows and OR arcs
        kinds = self.st["il_edge_kind"]
        for il in unit["interlocks"]:
            tgt = f"{u}:t:{il['target']}"
            for gi, group in enumerate(il["groups"]):
                edge_ids = []
                for t in group:
                    eid = f"{u}:e:{il['code']}:{t['ref']}"
                    style = dict(self.st["il_edge"], **kinds.get(il["kind"], {}))
                    label = "NEG" if t["neg"] else ""
                    self._edge(root, eid, label, style, f"{u}:c:{t['ref']}", tgt, p15_type="il_term", p15_ref=il["code"],
                               tooltip=f"{il['code']} ({il['kind']})" + (f": {il['description']}" if il["description"] else ""))
                    edge_ids.append(eid)
                for k in range(len(edge_ids) - 1):          # arc between consecutive arrows of an OR group
                    oid = f"{u}:o:{il['code']}:{gi}:{k}"
                    self._edge(root, oid, "OR", self.st["il_or_arc"], edge_ids[k], edge_ids[k + 1], p15_type="il_or", p15_ref=il["code"])
        self._place_labels(root)
        self._legend(root, u, unit)

    def _place_labels(self, root) -> None:
        """0.17.3: with many terms the arrows meet at their target and NEG / OR, all at the middle of their arrow, covered one another. A
        label goes along its arrow, from the side of its cause, to the first place where it covers no other label and no bubble; one that
        has a place in the drawing (moved by hand, or put there by an earlier Generate) keeps it."""
        cells = {o.get("id"): o for o in root.findall("object")}
        boxes, middle = {}, {}
        for cid, o in cells.items():
            c, g = o.find("mxCell"), o.find("mxCell/mxGeometry")
            if c.get("vertex") == "1":
                boxes[cid] = tuple(float(g.get(k, 0)) for k in ("x", "y", "width", "height"))

        def centre(cid):
            b = boxes.get(cid)
            return (b[0] + b[2] / 2, b[1] + b[3] / 2) if b else middle.get(cid)

        def hits(q, r):
            return q[0] < r[0] + r[2] and r[0] < q[0] + q[2] and q[1] < r[1] + r[3] and r[1] < q[1] + q[3]
        taken = []
        for arcs, placed in ((False, True), (True, True), (False, False), (True, False)):     # the arrows first: an arc of an OR joins two of them
            for cid, o in cells.items():
                c, g = o.find("mxCell"), o.find("mxCell/mxGeometry")
                if c.get("edge") != "1" or (o.get("p15_type") == "il_or") != arcs or (g.get("x") is not None) != placed:
                    continue
                a, b = centre(c.get("source")), centre(c.get("target"))
                if a is None or b is None:
                    continue
                way = [a] + [(float(p.get("x")), float(p.get("y"))) for p in g.findall("Array/mxPoint")] + [b]
                total = sum(math.dist(p, q) for p, q in zip(way, way[1:])) or 1.0

                def at(f):
                    left = f * total
                    for p, q in zip(way, way[1:]):
                        n = math.dist(p, q)
                        if left <= n or q is way[-1]:
                            t = left / n if n else 0.0
                            return p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t
                        left -= n
                    return b
                middle[cid] = at(0.5)
                if not o.get("label"):
                    continue
                w, h = 8.0 + 7.0 * len(o.get("label")), 13.0
                off = g.find("mxPoint[@as='offset']")
                dx, dy = (float(off.get("x", 0)), float(off.get("y", 0))) if off is not None else (0.0, 0.0)
                now = (float(g.get("x") or 0) + 1) / 2

                def free(f, dx=0.0, dy=0.0):
                    x, y = at(f)
                    q = (x + dx - w / 2, y + dy - h / 2, w, h)
                    return q if placed or (not any(hits(q, r) for r in taken) and not any(hits(q, r) for r in boxes.values())) else None
                box = free(now, dx, dy)
                if box is None:
                    f = next((f for f in [k / 40 for k in ([20 - n * s for n in range(1, 19) for s in (1, -1)] if arcs else range(6, 38))] if free(f)), None)
                    if f is None:
                        continue                                        # no room anywhere on the arrow: where it was
                    box = free(f)
                    g.set("x", f"{2 * f - 1:.3f}")
                    g.set("y", "0")
                    if off is not None:
                        g.remove(off)
                taken.append(box)

    def _legend(self, root, u: str, unit: dict):
        p = self.db.rows("SELECT * FROM project")[0]
        c = self.st["colors"]
        _d = self._d
        rows = "".join(f"<tr><td>{html.escape(k)}</td><td>{html.escape(v)}</td></tr>" for k, v in (
            (_d("permission"), _d("dashed — checked at the command")), (_d("interlock"), _d("plain — continuous, automatic return")),
            (_d("trip"), _d("red — continuous, latched, manual reset")), (_d("absolute"), _d("red double — holds even with the PLC in manual")),
            ("NEG", _d("negated term")), ("OR", _d("arc: terms in OR (otherwise AND)"))))
        label = (f"<table cellpadding='3' style='border-collapse:collapse;font-size:9px;width:100%' border='1'>"
                 f"<tr><td colspan='2' style='background:{c['green']};color:#fff;font-size:12px'><b>15P solutions</b> — "
                 f"{html.escape(_d('Interlocks'))} {html.escape(u)} {html.escape(unit['unit_name'])}</td></tr>"
                 f"<tr><td colspan='2'><b>{html.escape(p['code'])} — {html.escape(p['name'])}</b> · "
                 f"{html.escape(_d('arrow = the condition that lets the target run; the target goes to its safe state when the logic is false'))}</td></tr>{rows}</table>")
        cid = f"{u}:title"
        self._vertex(root, cid, label, self.st["text_block"], *self._geom(cid, tuple(self.st["il_layout"]["title"])), p15_type="title_block", p15_ref=u)

    def write(self, path: Path) -> Path:
        if path.exists():
            from .renames import pending           # 0.10.8: old tags still in the drawing -> its hand layout would be lost
            left = pending(self.db)
            if left:
                raise ValueError(_("tags were changed by the migration and these files still carry the old ones: {files} — run  openpnid renames --apply  first (otherwise the hand layout of the drawing is lost)").format(files=", ".join(left)))
            self.load_previous(path)
        tree = ET.ElementTree(self.build())
        ET.indent(tree)
        path.parent.mkdir(parents=True, exist_ok=True)
        from .drawing_history import before_write                     # 0.15.33: the drawing as it was, into its history
        self.history = before_write(self.db, path, _("before Generate"))
        tree.write(path, encoding="utf-8", xml_declaration=False)
        return path
