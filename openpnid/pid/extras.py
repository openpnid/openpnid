"""Generated sheets of the P&ID drawing (0.11.13): the LEGEND and the LINE LIST.

Both are ordinary A3 pages of <code>-PID-001.drawio with the same frame and title block as the unit pages, written after
them (page ids 'leg-…' and 'lst-…', cell ids 'g:…'): regenerated at every `pid`, like the instance pages — what is drawn
on them by hand is kept (hand cells), the generated cells are not.

LEGEND       the symbols actually used in the project (equipment classes drawn on the P&ID, with the variant names),
             the instrument bubbles, the line styles of the services used by the lines (+ the signal line), nozzle,
             battery-limit terminal and off-page connector — drawn with the same styles as the pages.
LINE LIST    one row per active line (number, service, DN, class, from, to, insulation, design P / T), split over as
             many pages as needed; the line list ODS (`lines --ods`) remains the document of record.
"""

import html
import json
from xml.etree import ElementTree as ET

from . import sheet as sh

FONT = "fontFamily=Liberation Sans;"


def _text(root, cid, text, x, y, w, h, size=8, bold=False, color="#1a1a1a", align="left", parent="notes"):
    c = ET.SubElement(root, "mxCell", id=cid, value=html.escape(text, quote=False),
                      style=f"text;html=1;whiteSpace=wrap;overflow=hidden;align={align};verticalAlign=middle;{FONT}fontSize={size};"
                            f"fontColor={color};fontStyle={1 if bold else 0};spacing=1;", vertex="1", parent=parent)
    ET.SubElement(c, "mxGeometry", x=f"{x:.1f}", y=f"{y:.1f}", width=f"{w:.1f}", height=f"{h:.1f}", **{"as": "geometry"})
    return c


def _edge(root, cid, style, x1, y, x2, label="", parent="lines"):
    c = ET.SubElement(root, "mxCell", id=cid, value=html.escape(label, quote=False), style=style.replace("edgeStyle=orthogonalEdgeStyle;", ""), edge="1", parent=parent)
    g = ET.SubElement(c, "mxGeometry", relative="1", **{"as": "geometry"})
    ET.SubElement(g, "mxPoint", x=f"{x1:.1f}", y=f"{y:.1f}", **{"as": "sourcePoint"})
    ET.SubElement(g, "mxPoint", x=f"{x2:.1f}", y=f"{y:.1f}", **{"as": "targetPoint"})
    return c


class Flow:
    """Entries placed top-down in columns inside the drawing area, avoiding the title-block corner."""

    def __init__(self, r, col_w: float, row_h: float):
        x1, y1, x2, y2, reserved = r.builder.drawing_area()
        k = r.k
        self.ax, self.ay, self.bx, self.by = x1 * k + 20, y1 * k + 30, x2 * k - 20, y2 * k - 20
        self.res_x, self.res_y = reserved[0] * k - 10, reserved[1] * k - 10
        self.col_w, self.row_h = col_w, row_h
        self.x, self.y = self.ax, self.ay

    def heading(self, root, cid, text):
        if self.y + 2 * self.row_h > self._bottom():
            self._next_col()
        _text(root, cid, text, self.x, self.y, self.col_w - 10, 18, size=10, bold=True, color="#0369a3")
        self.y += 24

    def _bottom(self):
        return self.res_y if self.x + self.col_w > self.res_x else self.by

    def _next_col(self):
        self.x += self.col_w
        self.y = self.ay

    def slot(self, h: float | None = None) -> tuple[float, float]:
        h = h or self.row_h
        if self.y + h > self._bottom():
            self._next_col()
        x, y = self.x, self.y
        self.y += h
        return x, y

    def overflow(self) -> bool:
        return self.x + self.col_w > self.bx + 1


def legend_page(r, mxfile, n: int) -> sh.DrawioPage:
    """The LEGEND page of the renderer `r` (a PIDRenderer after its unit / typical pages)."""
    db, d = r.db, r._d
    code = r.project["code"]
    page = sh.DrawioPage(mxfile, "leg-legend", d("LEGEND"), r.cfg["sheet"],
                         r._page_data("", "", d("LEGEND — SYMBOLS AND LINES"), f"{code}-PID-LEG", n))
    page.frame(r.frame)
    root = page.root
    f = Flow(r, 330, 46)
    # equipment symbols used in the project (classes drawn on the P&ID)
    used = db.rows("SELECT se.class_code, COUNT(*) AS n FROM sub_equipment se JOIN behaviour b ON b.code = se.behaviour JOIN equipment e ON e.id = se.equipment_id "
                   "WHERE se.status = 'active' AND e.status = 'active' AND b.in_pid = 1 AND se.drawn = 1 GROUP BY se.class_code ORDER BY se.class_code")
    codes = dict(db.catalog.get("codes", {})) | dict(db.catalog.get("instrument_codes", {}))
    eq, inst = [], []
    for u in used:
        cls = u["class_code"]
        is_bubble = cls in r.instruments or (r.sym["classes"].get(cls) or {}).get("bubble")
        (inst if is_bubble else eq).append(cls)
    if eq:
        f.heading(root, "g:leg:h:eq", d("Equipment and in-line items"))
        for cls in eq:
            spec = r.symbol(cls, {})
            if not spec:
                continue
            x, y = f.slot()
            w, h = spec["size"]
            s = min(1.0, 40 / max(w, h))
            style = r.sym["style_common"] + spec["style"] + ";"
            from . import look as lookm                  # 0.15.31: the colour of its kind, as on the sheets
            style = lookm.symbol_colour(style, r.look, spec, r.is_instrument(cls)) if hasattr(r, "look") else style
            c = ET.SubElement(root, "mxCell", id=f"g:leg:eq:{cls}", value="", style=style, vertex="1", parent="equipment")
            ET.SubElement(c, "mxGeometry", x=f"{x + (44 - w * s) / 2:.1f}", y=f"{y + (40 - h * s) / 2:.1f}", width=f"{w * s:.1f}", height=f"{h * s:.1f}", **{"as": "geometry"})
            entry = r.sym["classes"].get(cls) or {}
            if entry.get("alias"):
                entry = r.sym["classes"].get(entry["alias"]) or {}
            variants = ", ".join(entry.get("variants", {}))
            desc = str(codes.get(cls, "")).split(" — ")[0] if codes.get(cls) else ""
            _text(root, f"g:leg:eqt:{cls}", f"{cls} — {desc}" + (f" ({d('variants')}: {variants})" if variants else ""), x + 52, y + 4, f.col_w - 64, 34, size=8)
    for key, eid, label, cls in (("drive_style", "drv", d("Drive: shaft of the motor to the machine it drives"), "MO"),
                                 ("power_style", "pwr", d("Power from the variable speed drive to its motor"), "VSD")):     # 0.15.11
        if r.sym.get(key) and r.db.scalar("SELECT 1 FROM sub_equipment WHERE class_code = ? AND drives_id IS NOT NULL AND status = 'active'", (cls,)):
            x, y = f.slot()
            _edge(root, f"g:leg:{eid}", r.sym[key], x + 2, y + 20, x + 46, "", parent="equipment")
            _text(root, f"g:leg:{eid}t", label, x + 52, y + 4, f.col_w - 64, 34)
    f.heading(root, "g:leg:h:inst", d("Instruments"))
    for key, label in (("style", d("Field instrument (ISA bubble): letters and number of the tag")),
                       ("style_plc", d("Function in the PLC (calculated value, CALC)")),
                       ("style_loop", d("Control loop (shared display / control, LOOP)"))):
        x, y = f.slot()
        w, h = r.sym["bubble"]["size"]
        c = ET.SubElement(root, "mxCell", id=f"g:leg:b:{key}", value="TT<br>001" if key == "style" else ("CALC" if key == "style_plc" else "TIC"),
                          style=r.sym["bubble"][key], vertex="1", parent="instrumentation")
        ET.SubElement(c, "mxGeometry", x=f"{x + 7:.1f}", y=f"{y + 5:.1f}", width=f"{w}", height=f"{h}", **{"as": "geometry"})
        _text(root, f"g:leg:bt:{key}", label, x + 52, y + 4, f.col_w - 64, 34)
    if inst:
        x, y = f.slot(30)
        _text(root, "g:leg:inst:list", d("Instrument classes in this project: {classes}").format(classes=", ".join(inst)), x, y, f.col_w - 10, 28, size=7, color="#555555")
    x, y = f.slot()
    _edge(root, "g:leg:sig", r.sym["signal_style"], x + 2, y + 20, x + 46, "")
    _text(root, "g:leg:sigt", d("Signal line (loop: measurement → controller → final element; split range labelled)"), x + 52, y + 4, f.col_w - 64, 34)
    if r.sym.get("mount_style_instrument"):                       # 0.14.6.1
        x, y = f.slot()
        _edge(root, "g:leg:mnt", r.sym["mount_style_instrument"], x + 2, y + 20, x + 46, "", parent="instrumentation")
        _text(root, "g:leg:mntt", d("Instrument mounted on a nozzle or on a tap of a line"), x + 52, y + 4, f.col_w - 64, 34)
    # line styles of the services used
    services = {s["code"]: s for s in r.styles.get("services", [])}
    groups = {g["id"]: g for g in r.styles.get("groups", [])}
    used_svc = [row["service"] for row in db.rows("SELECT DISTINCT service FROM line WHERE status = 'active' ORDER BY service")]
    by_group = {}
    for svc in used_svc:
        g = ((services.get(svc) or {}).get("group") or db.scalar("SELECT grp FROM line_service WHERE code = ?", (svc,)) or "process") if svc else "process"
        by_group.setdefault(g, []).append(svc or d("(no service yet)"))
    f.heading(root, "g:leg:h:lines", d("Lines"))
    if not by_group:
        x, y = f.slot(30)
        _text(root, "g:leg:lines:none", d("No lines yet (piping model): the styles appear here when lines use them"), x, y, f.col_w - 10, 28, size=7, color="#555555")
    for gid, svcs in sorted(by_group.items()):
        g = groups.get(gid, {"title": gid})
        x, y = f.slot()
        style = r._line_style({"style_group": gid, "rank": "main"}) + "endArrow=none;"
        _edge(root, f"g:leg:ln:{gid}", style, x + 2, y + 20, x + 46)
        names = ", ".join(f"{s_} {(services.get(s_) or {}).get('title', '')}".strip() for s_ in svcs)
        _text(root, f"g:leg:lnt:{gid}", f"{g.get('title', gid)} — {names}", x + 52, y + 4, f.col_w - 64, 34)
    # connections
    f.heading(root, "g:leg:h:conn", d("Connections"))
    x, y = f.slot()
    ns = r.sym["nozzle_size"]
    c = ET.SubElement(root, "mxCell", id="g:leg:noz", value="N1", style=r.sym["nozzle_style"], vertex="1", parent="equipment")
    ET.SubElement(c, "mxGeometry", x=f"{x + 20:.1f}", y=f"{y + 16:.1f}", width=f"{ns}", height=f"{ns}", **{"as": "geometry"})
    _text(root, "g:leg:nozt", d("Nozzle (component of the item: N1, N2…; lines start and end on nozzles)"), x + 52, y + 4, f.col_w - 64, 34)
    if r.capped():                                                 # 0.15.12: caps not drawn
        x, y = f.slot()
        c = ET.SubElement(root, "mxCell", id="g:leg:nozc", value="N2", style=r.sym["nozzle_style"] + r.sym.get("nozzle_closed", ""), vertex="1", parent="equipment")
        ET.SubElement(c, "mxGeometry", x=f"{x + 20:.1f}", y=f"{y + 16:.1f}", width=f"{ns}", height=f"{ns}", **{"as": "geometry"})
        _text(root, "g:leg:nozct", d("Nozzle closed by a cap, plug or blind flange (accessory, not drawn: see the accessories list)"), x + 52, y + 4, f.col_w - 64, 34)
    for key, label, text in (("term", "BL-STM", d("Battery limit / utility header (BFD terminal)")),
                             ("off", "0012", d("Off-page connector: line number and the page of its other end"))):
        x, y = f.slot()
        c = ET.SubElement(root, "mxCell", id=f"g:leg:{key}", value=f"<b>{label}</b>", style=r.sym.get("terminal_style", "shape=step;html=1;"), vertex="1", parent="lines")
        ET.SubElement(c, "mxGeometry", x=f"{x:.1f}", y=f"{y + 8:.1f}", width="46", height="24", **{"as": "geometry"})
        _text(root, f"g:leg:{key}t", text, x + 52, y + 4, f.col_w - 64, 34)
    if getattr(r, "existing_drawn", False):                         # 0.16.57 (issue #31): the existing objects and lines
        x, y = f.slot()
        grey = r.look["color"].get("existing", "#9aa0a6")
        c = ET.SubElement(root, "mxCell", id="g:leg:exist", value=f"<b>{html.escape(d('EXISTING'))}</b>", vertex="1", parent="equipment",
                          style=f"rounded=0;html=1;fillColor=none;strokeColor={grey};fontColor={grey};fontSize=7;")
        ET.SubElement(c, "mxGeometry", x=f"{x:.1f}", y=f"{y + 8:.1f}", width="46", height="24", **{"as": "geometry"})
        _text(root, "g:leg:existt", d("Existing — already on site, not to buy (field scope): drawn in this colour, the text EXISTING above the object"),
              x + 52, y + 4, f.col_w - 64, 34)
    x, y = f.slot(30)
    _text(root, "g:leg:note", d("Generated by OpenPnID from the database and the symbol library at every 'pid': draw your own notes on this page, they are kept."),
          x, y, f.col_w - 10, 28, size=7, color="#a33e03")
    return page


LINE_COLS = (("line", 46), ("service", 44), ("dn", 34), ("class", 40), ("from", 170), ("to", 170), ("through", 150),
             ("insulation", 60), ("design", 90), ("fluid", 210))


def line_rows(db) -> list[dict]:
    out = []
    for l in db.rows("SELECT * FROM v_line WHERE status = 'active' ORDER BY number"):
        out.append({"line": l["number4"], "service": l["service"] or "", "dn": str(l["dn"] or ""), "class": l["pipe_class"] or "",
                    "from": l["from_label"] or "", "to": l["to_label"] or "", "through": (l["inline_items"] or "").replace(",", ", "),
                    "insulation": (l["insulation"] or "") + (f" {l['insulation_thickness']:g}" if l["insulation_thickness"] else ""),
                    "design": " / ".join(x for x in (f"{l['design_pressure']:g} bar" if l["design_pressure"] is not None else "",
                                                     f"{l['design_temperature']:g} °C" if l["design_temperature"] is not None else "") if x),
                    "fluid": l["fluid"] or ""})
    return out


def line_list_pages(r, mxfile, n0: int, rows: list[dict] | None = None) -> list[sh.DrawioPage]:
    """LINE LIST pages (as many as needed); n0 = page number of the first one."""
    db, d = r.db, r._d
    rows = line_rows(db) if rows is None else rows
    code = r.project["code"]
    x1, y1, x2, y2, reserved = r.builder.drawing_area()
    k = r.k
    ax, ay = x1 * k + 20, y1 * k + 30
    row_h = 16
    per_page = max(1, int((reserved[1] * k - 20 - ay - 30) // row_h))
    chunks = [rows[i:i + per_page] for i in range(0, len(rows), per_page)] or [[]]
    pages = []
    heads = {"line": d("Line"), "service": d("Service"), "dn": "DN", "class": d("Class"), "from": d("From"), "to": d("To"),
             "through": d("Through"), "insulation": d("Insul."), "design": d("Design P / T"), "fluid": d("Fluid")}
    for i, chunk in enumerate(chunks, start=1):
        page = sh.DrawioPage(mxfile, f"lst-{i}", d("LINE LIST") + (f" {i}" if len(chunks) > 1 else ""), r.cfg["sheet"],
                             r._page_data("", "", d("LINE LIST"), f"{code}-PID-LL-{i:03d}", n0 + i - 1))
        page.frame(r.frame)
        root = page.root
        x = ax
        for key, w in LINE_COLS:
            c = _text(root, f"g:ll:{i}:h:{key}", heads[key], x, ay, w, row_h, size=7, bold=True, color="#ffffff", align="center", parent="notes")
            c.set("style", c.get("style") + "fillColor=#0369a3;strokeColor=#888888;")
            x += w
        for j, row in enumerate(chunk):
            x = ax
            y = ay + (j + 1) * row_h
            for key, w in LINE_COLS:
                c = _text(root, f"g:ll:{i}:{j}:{key}", row[key], x, y, w, row_h, size=7, bold=key == "line", parent="notes")
                c.set("style", c.get("style") + "strokeColor=#bbbbbb;" + ("fillColor=#f4f8fb;" if j % 2 else ""))
                x += w
        _text(root, f"g:ll:{i}:note", d("Generated by OpenPnID from the piping model ({n} active lines). The document of record is the line list (lines --ods).").format(n=len(rows)),
              ax, ay + (len(chunk) + 1) * row_h + 6, 900, 14, size=7, color="#a33e03")
        pages.append(page)
    return pages


def line_pages_needed(r) -> int:
    x1, y1, x2, y2, reserved = r.builder.drawing_area()
    k = r.k
    per_page = max(1, int((reserved[1] * k - 20 - (y1 * k + 30) - 30) // 16))
    n = r.db.scalar("SELECT COUNT(*) FROM line WHERE status = 'active'") or 0
    return max(1, -(-n // per_page))


def layout_for_typical(drawing_xml: ET.Element, code: str) -> dict:
    """The layout layer of a typical (0.11.13): geometry of the cells of its TYP page whose ids are made by the generator
    ('t:CODE:…' objects, nozzles and ports; 'p:t:CODE:…' taps; 'l:t:CODE:…' lines; 's:t:CODE:…' signal lines; 'm:t:CODE:…' mount links), with CODE replaced by '@'
    so it can be imported under another code. {"cells": {id: [x, y, w, h]}, "edges": {id: <mxGeometry> as string}}."""
    cells, edges = {}, {}
    for diag in drawing_xml.iter("diagram"):
        from .sheets import typ_page
        if (typ_page(diag.get("id") or "") or ("",))[0] != code:        # 0.14.2: every part of the typical
            continue
        from .pid_drawio import diagram_root
        root = diagram_root(diag)
        if root is None:
            continue
        for obj in root.iter("object"):
            cid = obj.get("id") or ""
            c = obj.find("mxCell")
            g = c.find("mxGeometry") if c is not None else None
            if g is not None and cid.startswith(f"p:t:{code}:"):          # 0.13.1: the taps of its lines
                cells[cid.replace(f"t:{code}:", "t:@:")] = [float(g.get("x", 0)), float(g.get("y", 0)), float(g.get("width", 0)), float(g.get("height", 0))]
            if g is not None and cid.startswith(f"t:{code}:"):
                cells["t:@:" + cid[len(code) + 3:]] = [float(g.get("x", 0)), float(g.get("y", 0)), float(g.get("width", 0)), float(g.get("height", 0))]
        for c in root.iter("mxCell"):
            cid = c.get("id") or ""
            g = c.find("mxGeometry")
            if c.get("edge") == "1" and g is not None and cid.startswith((f"l:t:{code}:", f"s:t:{code}:", f"m:t:{code}:", f"d:t:{code}:")):
                edges[cid.replace(f"t:{code}:", "t:@:")] = ET.tostring(g, encoding="unicode")     # every occurrence: the ends of a line name the typical too
    return {"cells": cells, "edges": edges} if cells or edges else {}


def apply_layout(r, layout: dict, code: str) -> int:
    """Seed the renderer's previous geometry with a typical's layout layer (only for ids the drawing does not have yet)."""
    n = 0
    for cid, geo in (layout.get("cells") or {}).items():
        real = cid.replace("t:@:", f"t:{code}:")
        if real not in r.prev:
            r.prev[real] = tuple(geo)
            n += 1
    for cid, xml in (layout.get("edges") or {}).items():
        real = cid.replace("t:@:", f"t:{code}:")
        if real not in r.prev_edges:
            try:
                r.prev_edges[real] = ET.fromstring(xml)
                if real.startswith("d:"):
                    r.prev_drive.add(real)                 # 0.15.11: its motors are placed as in the layout, not moved
                n += 1
            except ET.ParseError:
                pass
    return n


def load_layouts(r) -> int:
    """Layouts of imported typicals: 03_schematics/pid/layouts/<CODE>.json (written by a blueprint import)."""
    folder = r.db.root / r.db.config["paths"].get("pid", "03_schematics/pid") / "layouts"
    n = 0
    if folder.is_dir():
        for f in sorted(folder.glob("*.json")):
            try:
                k = apply_layout(r, json.loads(f.read_text(encoding="utf-8")), f.stem)
                n += k
                if k:
                    r.layout_codes.add(f.stem)             # 0.17.3: its new page keeps this layout, it is not laid out again
            except (OSError, ValueError):
                continue
    return n
