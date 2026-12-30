"""BFDRenderer — generate or update a draw.io BFD from the project database.

Ownership (see ARCHITETTURA.md):
  - the DRAWING owns the layout: positions, sizes, waypoints, line anchors, label positions;
  - the DATABASE owns the objects: which blocks/lines exist, names, connections.
When the .drawio already exists it is UPDATED: every object keeps the geometry it has in the
drawing; objects new in the database get the initial layout (diagram_node, from the model
file) or an automatic position; objects no longer in the database disappear. Data edited in
the drawing (names, connections) is overwritten by the database.

Every cell carries p15_type / p15_ref attributes linking it to the database record.
"""

import html
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from .db import ProjectDB
from .i18n import _, doc_lang, for_lang

STYLE_FILE = Path(__file__).resolve().parent / "drawio_styles.json"

ANCHOR_KEYS = ("exitX", "exitY", "exitDx", "exitDy", "exitPerimeter",
               "entryX", "entryY", "entryDx", "entryDy", "entryPerimeter")


PAGES = (("A3", 1654, 1169), ("A2", 2339, 1654), ("A1", 3311, 2339), ("A0", 4681, 3311))     # landscape, px of draw.io (100 per inch)
TITLE = (1214, 1000, 400, 140)                       # the title block on an A3: 40 px from the right, 29 from the bottom


class BFDRenderer:
    def __init__(self, db: ProjectDB, diagram_code: str, styles: dict | None = None):
        self.db = db
        self.st = styles or json.loads(STYLE_FILE.read_text(encoding="utf-8"))
        rows = db.rows("SELECT d.*, c.code AS case_code, c.name AS case_name FROM diagram d "
                       "LEFT JOIN operating_case c ON c.id = d.case_id WHERE d.code = ?", (diagram_code,))
        if not rows:
            raise KeyError(_("diagram '{code}' not found in the database").format(code=diagram_code))
        self.d = rows[0]
        self._d = for_lang(doc_lang(db.config))     # texts drawn on the sheet are in the DOCUMENT language
        self.root = None
        self.geo = {}            # initial layout from the model file: (object_type, id) -> (x, y, w, h)
        self.prev_v = {}         # existing drawing: vertex id -> absolute (x, y, w, h)
        self.prev_e = {}         # existing drawing: edge id -> {src, tgt, anchors, points, label}
        self.kept = self.placed = 0
        self._row = None         # 0.13.3: where the next block without a position goes
        self.auto = []           # blocks placed by the program in this run
        self.migrated_units = []  # 0.11.9: unit nodes renamed from u-<unit> to u-<cell><unit> in this run

    # ------------------------------------------------------- existing drawing
    def load_previous(self, path: Path) -> None:
        """Read geometry from an existing drawing (the drawing owns the layout)."""
        tree = ET.parse(path)
        cells = {c.get("id"): c for c in tree.iter("mxCell")}
        for obj in tree.iter("object"):
            c = obj.find("mxCell")
            if c is not None:
                cells[obj.get("id")] = c

        def absolute(c):
            g = c.find("mxGeometry")
            x, y = float(g.get("x", 0)), float(g.get("y", 0))
            p = cells.get(c.get("parent"))
            while p is not None and p.get("vertex") == "1":
                pg = p.find("mxGeometry")
                x += float(pg.get("x", 0)); y += float(pg.get("y", 0))
                p = cells.get(p.get("parent"))
            return (x, y, float(g.get("width", 0)), float(g.get("height", 0)))

        for cid, c in cells.items():
            g = c.find("mxGeometry")
            if cid is None or g is None:
                continue
            if c.get("vertex") == "1":
                self.prev_v[cid] = absolute(c)
            elif c.get("edge") == "1":
                style = dict(kv.split("=", 1) for kv in (c.get("style") or "").split(";") if "=" in kv)
                off = g.find("mxPoint[@as='offset']")
                self.prev_e[cid] = {
                    "src": c.get("source"), "tgt": c.get("target"),
                    "anchors": {k: style[k] for k in ANCHOR_KEYS if k in style},
                    "points": [[float(p.get("x", 0)), float(p.get("y", 0))] for p in g.findall("Array/mxPoint")],
                    "label": {"x": g.get("x"), "y": g.get("y"),
                              "dx": off.get("x") if off is not None else None,
                              "dy": off.get("y") if off is not None else None}}
        self._migrate_unit_ids()

    def _migrate_unit_ids(self) -> None:
        """0.11.9: unit nodes are u-<cell><unit> (30010). A drawing made before has u-<unit> (010): its geometry
        and the routing of its streams are carried over once, when only one cell has that unit code."""
        self.migrated_units = []
        units = self.db.rows("SELECT u.code, c.code AS cell FROM unit u JOIN cell c ON c.id = u.cell_id")
        by_code = {}
        for u in units:
            by_code.setdefault(u["code"], []).append(u["cell"])
        renamed = {}
        for code, cells in by_code.items():
            old, new = f"u-{code}", f"u-{cells[0]}{code}"
            if len(cells) == 1 and old in self.prev_v and new not in self.prev_v:
                self.prev_v[new] = self.prev_v.pop(old)
                renamed[old] = new
                self.migrated_units.append(new[2:])
        for e in self.prev_e.values():
            for k in ("src", "tgt"):
                if e[k] in renamed:
                    e[k] = renamed[e[k]]

    def _geom(self, cid, default, kind=None):
        """Geometry of a vertex: from the existing drawing if present, else the default (the position in 'nodes' of the diagram);
        0.13.3: a unit or a battery limit with neither is placed by the program (kind 'u' or 't'), as the PFD does."""
        if cid in self.prev_v:
            self.kept += 1
            return self.prev_v[cid]
        if default is None and kind:
            default = self._auto(kind)
        if default is not None:
            self.placed += 1
        return default

    def _auto(self, kind: str):
        """A place for a new block: a row below everything that has a place already (drawing and 'nodes'), from the left, each
        new one to the right of the last; the size of the blocks of its kind that are there (median), else a standard one."""
        if self._row is None:
            boxes = [g for cid, g in self.prev_v.items() if cid != "title-block" and cid[:2] in ("u-", "t-")] + list(self.geo.values())
            x0 = min((g[0] for g in boxes), default=120.0)
            y0 = max((g[1] + g[3] for g in boxes), default=80.0) + 60
            self._row = [x0, y0]
        sizes = sorted((g[2], g[3]) for cid, g in self.prev_v.items() if cid.startswith(kind + "-")) or \
            sorted((g[2], g[3]) for (typ, _i), g in self.geo.items() if typ == ("unit" if kind == "u" else "terminal"))
        w, h = sizes[len(sizes) // 2] if sizes else ((160.0, 80.0) if kind == "u" else (120.0, 50.0))
        x, y = self._row
        self._row[0] = x + w + 40
        self.auto.append(kind)
        return (x, y, w, h)

    # ------------------------------------------------------------- helpers
    @staticmethod
    def _style(d: dict) -> str:
        return ";".join(f"{k}={v}" for k, v in d.items()) + ";"

    def _vertex(self, cid, label, style, x, y, w, h, parent="1", **attrs):
        obj = ET.SubElement(self.root, "object", id=cid, label=label, **attrs)
        cell = ET.SubElement(obj, "mxCell", style=self._style(style), vertex="1", parent=parent)
        ET.SubElement(cell, "mxGeometry", x=f"{x}", y=f"{y}", width=f"{w}", height=f"{h}", **{"as": "geometry"})

    def _edge(self, cid, label, style, src, tgt, **attrs):
        """Edge; routing (anchors, waypoints, label position) kept from the drawing if the
        line still connects the same two objects."""
        prev = self.prev_e.get(cid)
        if prev and (prev["src"], prev["tgt"]) == (src, tgt):
            style = dict(style, **prev["anchors"])
        else:
            prev = None
        obj = ET.SubElement(self.root, "object", id=cid, label=label, **attrs)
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

    def _new_model(self):
        mxfile = ET.Element("mxfile", host="openpnid", type="device")
        diagram = ET.SubElement(mxfile, "diagram", id=self.d["code"], name=self.d["code"])
        model = ET.SubElement(diagram, "mxGraphModel", grid="1", gridSize="10", guides="1", tooltips="1",
                              connect="1", arrows="1", fold="1", page="1", pageScale="1",
                              pageWidth=str(PAGES[0][1]), pageHeight=str(PAGES[0][2]), math="0", shadow="0")   # A3 landscape
        self.root = ET.SubElement(model, "root")
        ET.SubElement(self.root, "mxCell", id="0")
        ET.SubElement(self.root, "mxCell", id="1", parent="0")
        for n in self.db.rows("SELECT * FROM diagram_node WHERE diagram_id = ?", (self.d["id"],)):
            self.geo[(n["object_type"], n["object_id"])] = (n["x"], n["y"], n["w"], n["h"])
        return mxfile

    # ---------------------------------------------------------------- build
    def build(self) -> ET.Element:
        mxfile = self._new_model()
        self._units()
        self._terminals()
        self._streams()
        self._title_block()          # no stream table on the drawing: stream values live in the database / exports
        self._page_size(mxfile)
        return mxfile

    def _page_size(self, mxfile) -> None:
        """0.17.3: the page is as large as what is drawn needs (A3 to A0), so that it prints on one sheet. The title block goes with the corner
        of the page while it is where the program puts it; moved by hand, it stays."""
        model, title, boxes = mxfile.find("diagram/mxGraphModel"), None, []
        cells = {}
        for e in self.root:
            c = e if e.tag == "mxCell" else e.find("mxCell")
            if c is not None:
                cells[e.get("id")] = c
        for cid, c in cells.items():
            g = c.find("mxGeometry")
            if g is None:
                continue
            if c.get("vertex") == "1":
                x, y = float(g.get("x", 0)), float(g.get("y", 0))
                up = cells.get(c.get("parent"))
                if up is not None and up.get("vertex") == "1":            # a block inside its unit
                    x, y = x + float(up.find("mxGeometry").get("x", 0)), y + float(up.find("mxGeometry").get("y", 0))
                box = (x, y, x + float(g.get("width", 0)), y + float(g.get("height", 0)))
                if cid == "title-block":
                    title = (g, box)
                else:
                    boxes.append(box)
            for p in g.findall("Array/mxPoint"):
                x, y = float(p.get("x", 0)), float(p.get("y", 0))
                boxes.append((x, y, x, y))
        places = [(w - 440, h - 169, 400, 140) for _f, w, h in PAGES]
        placed = title is not None and any(abs(title[1][0] - x) < 0.6 and abs(title[1][1] - y) < 0.6 for x, y, _w, _h in places)
        if title is not None and not placed:
            boxes.append(title[1])
        right, bottom = max((b[2] for b in boxes), default=0.0), max((b[3] for b in boxes), default=0.0)
        for (_f, w, h), (tx, ty, _tw, _th) in zip(PAGES, places):
            if right <= w and bottom <= h and not (placed and any(b[2] > tx and b[3] > ty for b in boxes)):
                break
        model.set("pageWidth", str(w))
        model.set("pageHeight", str(h))
        if placed:
            title[0].set("x", f"{tx}")
            title[0].set("y", f"{ty}")

    def _units(self):
        for u in self.db.rows("SELECT u.*, c.code AS cell FROM unit u JOIN cell c ON c.id = u.cell_id WHERE in_bfd = 1"):
            uid = f"u-{u['cell']}{u['code']}"                         # 0.11.9: cell + unit, like the tags
            g = self._geom(uid, self.geo.get(("unit", u["id"])), "u")
            if not g:
                continue
            style = dict(self.st["unit_optional" if u["optional"] else "unit"])
            label = f"<b>{u['cell']}{u['code']}</b><br>{html.escape(u['name'])}"
            if u["optional"]:
                label += "<br><i>" + html.escape(self._d("(optional)")) + "</i>"
            self._vertex(uid, label, style, *g, p15_type="unit", p15_ref=f"{u['cell']}{u['code']}",
                         tooltip=u["description"] or "")

    def _terminals(self):
        for t in self.db.rows("SELECT DISTINCT t.* FROM terminal t JOIN stream s ON s.level = 'BFD' AND "
                              "(s.from_terminal_id = t.id OR s.to_terminal_id = t.id)"):
            g = self._geom(f"t-{t['code']}", self.geo.get(("terminal", t["id"])), "t")
            if not g:
                continue
            style = dict(self.st[f"terminal_{t['kind']}"])
            optional = self.db.scalar("SELECT MIN(optional) FROM stream WHERE level = 'BFD' AND "
                                      "(from_terminal_id = ? OR to_terminal_id = ?)", (t["id"], t["id"]))
            if optional:
                style.update(self.st["optional_overlay"])
            self._vertex(f"t-{t['code']}", html.escape(t["name"]), style, *g, p15_type="terminal", p15_ref=t["code"])

    def _streams(self):
        q = ("SELECT s.*, fc.code || fu.code AS fu, ft.code AS ft, tc.code || tu.code AS tu, tt.code AS tt FROM stream s "
             "LEFT JOIN unit fu ON fu.id = s.from_unit_id LEFT JOIN cell fc ON fc.id = fu.cell_id LEFT JOIN terminal ft ON ft.id = s.from_terminal_id "
             "LEFT JOIN unit tu ON tu.id = s.to_unit_id LEFT JOIN cell tc ON tc.id = tu.cell_id LEFT JOIN terminal tt ON tt.id = s.to_terminal_id "
             "WHERE s.level = 'BFD'")
        for s in self.db.rows(q):
            src = f"u-{s['fu']}" if s["fu"] else f"t-{s['ft']}"
            tgt = f"u-{s['tu']}" if s["tu"] else f"t-{s['tt']}"
            style = dict(self.st[f"stream_{s['kind']}"])
            if s["optional"]:
                style.update(self.st["optional_overlay"])
            self._edge(f"s-{s['number']}", f"<b>{s['number']}</b>", style, src, tgt,
                       p15_type="stream", p15_ref=s["number"], tooltip=s["name"])

    def _title_block(self):
        p = self.db.rows("SELECT * FROM project")[0]
        c = self.st["colors"]
        _d = self._d
        l_project, l_drawing, l_docno, l_rev = (html.escape(_d("Project")), html.escape(_d("Drawing")),
                                               html.escape(_d("Doc. no.")), html.escape(_d("Rev.")))
        from .settings import title_block                           # 0.15.120 (point 80.4): the company of the project's title block
        tb = title_block(getattr(self.db, "config", None) or {})
        company = " ".join(x for x in (str(tb.get("company") or "").strip(), str(tb.get("company_2") or "").strip()) if x)
        band = (f"<tr><td colspan='2' style='background:{c['green']};color:#fff;font-size:13px'><b>{html.escape(company)}</b></td></tr>"
                if company else "")                                      # a neutral project with no company yet: no band
        label = (f"<table cellpadding='4' style='border-collapse:collapse;font-size:10px;width:100%' border='1'>"
                 f"{band}"
                 f"<tr><td>{l_project}</td><td><b>{html.escape(p['code'])} — {html.escape(p['name'])}</b></td></tr>"
                 f"<tr><td>{l_drawing}</td><td><b>{html.escape(self.d['title'])}</b></td></tr>"
                 f"<tr><td>{l_docno}</td><td>{html.escape(self.d['code'])}</td></tr>"
                 f"<tr><td>{l_rev}</td><td>{html.escape(self.d['revision'])}</td></tr></table>")
        self._vertex("title-block", label, self.st["text_block"], *self._geom("title-block", TITLE),
                     p15_type="title_block", p15_ref=self.d["code"])

    def write(self, path: Path) -> Path:
        """Create the drawing, or update it keeping the layout of the existing file."""
        if path.exists():
            self.load_previous(path)
        tree = ET.ElementTree(self.build())
        ET.indent(tree)
        path.parent.mkdir(parents=True, exist_ok=True)
        from .drawing_history import before_write                     # 0.15.33: the drawing as it was, into its history
        self.history = before_write(self.db, path, _("before Generate"))
        tree.write(path, encoding="utf-8", xml_declaration=False)
        return path
