"""P&ID sheet (frame, zones, title block, revision table) for draw.io — port of cartiglio/titleblock.py.

SheetBuilder turns a3_titleblock.json into primitives in millimetres; DrawioPage writes them on a draw.io page:
the frame on the locked layer "Sheet frame", the title-block fields as %placeholders% resolved from the page data
(cell 0 attributes: editable in draw.io with Edit > Edit Data, Ctrl+M, nothing selected). Layers bottom to top:
Equipment, Lines, Instrumentation, Notes, Sheet frame (locked).
"""

from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET

CONFIG_FILE = Path(__file__).resolve().parent / "a3_titleblock.json"


def with_project(cfg: dict, project_config: dict) -> dict:
    """0.14.3: the title-block config with what the project sets (Settings: document status, legal owner, company, contacts,
    owner note)."""
    import copy
    from ..settings import title_block
    tb = title_block(project_config)
    out = copy.deepcopy(cfg)
    out["defaults"]["doc_status"] = tb["doc_status"]
    out["defaults"]["legal_owner"] = tb["legal_owner"]
    logo = out["title_block"]["logo"]
    logo["wordmark_1"], logo["wordmark_2"] = tb["company"], tb["company_2"]
    logo["contacts"] = [c for c in tb["contacts"]]
    logo["owner_note"] = tb["owner_note"]
    return out


def config_for(cfg: dict, fmt: str, typical: bool = False) -> dict:
    """0.14.2: the title-block config for a sheet format (A4…A0, landscape): same title block, revision table and margins, the
    frame and the zones of that size. A sheet of a typical has its frame in the brand orange and TYPICAL written on it."""
    import copy
    from .sheets import FORMATS
    w, h, cols, rows = FORMATS[fmt]
    out = copy.deepcopy(cfg)
    out["sheet"].update({"name": f"{fmt} landscape", "width_mm": w, "height_mm": h, "zones": {"cols": cols, "rows": rows}})
    if typical:
        out["style"]["line_color"] = out["style"].get("brand_orange", "#a33e03")
        out["typical"] = True
    return out


@dataclass
class Rect:
    x: float; y: float; w: float; h: float
    stroke: str = "#000000"; stroke_w: float = 1.0; fill: str | None = None


@dataclass
class Line:
    x1: float; y1: float; x2: float; y2: float
    stroke: str = "#000000"; stroke_w: float = 1.0


@dataclass
class Text:
    x: float; y: float; w: float; h: float; text: str
    size: float = 10.0; color: str = "#000000"; bold: bool = False
    align: str = "left"; valign: str = "middle"; placeholder: bool = False
    font: str = "Liberation Sans"; wrap: bool = False


class SheetBuilder:
    """JSON config -> list of primitives (mm)."""

    PAD = 1.0

    def __init__(self, cfg: dict):
        self.cfg, self.s, self.st = cfg, cfg["sheet"], cfg["style"]
        self.items = []

    def _c(self, name):
        return self.st.get(name, name)

    def _txt(self, *a, **k):
        k.setdefault("font", self.st["font"])
        t = Text(*a, **k)
        self.items.append(t)
        return t

    def _field(self, x, y, w, h, label, value, *, size=None, bold=False, color=None, align="left", fill=None, inline_label=False):
        st = self.st
        self.items.append(Rect(x, y, w, h, st["line_color"], st["line_width"], fill or "#ffffff"))
        lab_h = self.cfg["title_block"].get("label_h_mm", 2.6)
        self._txt(x + self.PAD, y + 0.25, w - 2 * self.PAD, lab_h, label, size=st["label_size"], color=st["label_color"], valign="top")
        if inline_label:
            lab_w = len(label) * st["label_size"] / self.s["px_per_mm"] * 0.62 + 2.0
            self._txt(x + self.PAD + lab_w, y + 0.2, w - 2 * self.PAD - lab_w, h - 0.4, value, size=size or st["value_size"], bold=bold,
                      color=self._c(color) if color else st["value_color"], align=align, placeholder="%" in value)
            return
        body = h - lab_h - 0.2
        self._txt(x + self.PAD, y + lab_h, w - 2 * self.PAD, body, value, size=size or st["value_size"], bold=bold,
                  color=self._c(color) if color else st["value_color"], align=align, placeholder="%" in value)

    @property
    def outer(self):
        m = self.s["margin_mm"]
        return (m["left"], m["top"], self.s["width_mm"] - m["right"], self.s["height_mm"] - m["bottom"])

    @property
    def inner(self):
        x1, y1, x2, y2 = self.outer
        z = self.s["zone_strip_mm"]
        return x1 + z, y1 + z, x2 - z, y2 - z

    def zone_of(self, x_mm: float, y_mm: float) -> str:
        """0.15.104: the zone of the frame a point (mm) is in — row letter and column number, as the strips print them ('C4');
        '' outside the inner frame."""
        ix1, iy1, ix2, iy2 = self.inner
        if not (ix1 <= x_mm <= ix2 and iy1 <= y_mm <= iy2):
            return ""
        cols, rows = self.s["zones"]["cols"], self.s["zones"]["rows"]
        col = min(cols - 1, int((x_mm - ix1) / ((ix2 - ix1) / cols)))
        row = min(rows - 1, int((y_mm - iy1) / ((iy2 - iy1) / rows)))
        return f"{chr(ord('A') + row)}{col + 1}"

    def title_block_h(self):
        return sum(r["h"] for r in self.cfg["title_block"]["rows"])

    def revision_h(self):
        rt = self.cfg["revision_table"]
        return rt["header_h"] + rt["rows"] * rt["row_h"]

    def drawing_area(self):
        """Usable rectangle (mm) = inner frame minus the title-block corner (bottom right): (x1, y1, x2, y2, reserved)."""
        x1, y1, x2, y2 = self.inner
        tb_w = self.cfg["title_block"]["width_mm"]
        return x1, y1, x2, y2, (x2 - tb_w, y2 - self.title_block_h() - self.revision_h(), x2, y2)

    def build(self):
        self.items = []
        self._frame(); self._zones(); self._title_block(); self._revision_table()
        if self.cfg.get("typical"):                        # 0.14.2: a sheet of a typical says so, big, at the top of the drawing area
            x1, y1, x2, _y2 = self.inner
            self._txt((x1 + x2) / 2 - 40, y1 + 0.5, 80, 8, "TYPICAL", size=20, bold=True, color=self.st.get("brand_orange", "#a33e03"), align="center", valign="top")
        return self.items

    def _frame(self):
        st = self.st
        x1, y1, x2, y2 = self.outer
        self.items.append(Rect(x1, y1, x2 - x1, y2 - y1, st["line_color"], st["frame_width"]))
        x1, y1, x2, y2 = self.inner
        self.items.append(Rect(x1, y1, x2 - x1, y2 - y1, st["line_color"], st["line_width"]))

    def _zones(self):
        st = self.st
        ox1, oy1, ox2, oy2 = self.outer
        ix1, iy1, ix2, iy2 = self.inner
        cols, rows = self.s["zones"]["cols"], self.s["zones"]["rows"]
        z = self.s["zone_strip_mm"]
        cw, rh = (ix2 - ix1) / cols, (iy2 - iy1) / rows
        for i in range(cols):
            xa = ix1 + i * cw
            if i:
                self.items.append(Line(xa, oy1, xa, iy1, st["line_color"], st["line_width"]))
                self.items.append(Line(xa, iy2, xa, oy2, st["line_color"], st["line_width"]))
            for yy in (oy1, iy2):
                self._txt(xa, yy, cw, z, str(i + 1), size=st["zone_label_size"], color=st["line_color"], align="center")
        for j in range(rows):
            ya = iy1 + j * rh
            if j:
                self.items.append(Line(ox1, ya, ix1, ya, st["line_color"], st["line_width"]))
                self.items.append(Line(ix2, ya, ox2, ya, st["line_color"], st["line_width"]))
            for xx in (ox1, ix2):
                self._txt(xx, ya, z, rh, chr(ord("A") + j), size=st["zone_label_size"], color=st["line_color"], align="center")

    def _title_block(self):
        tb, st = self.cfg["title_block"], self.st
        _, _, ix2, iy2 = self.inner
        w, lw = tb["width_mm"], tb["logo_width_mm"]
        h = self.title_block_h()
        x0, y0 = ix2 - w, iy2 - h
        logo = tb["logo"]
        self.items.append(Rect(x0, y0, lw, h, st["line_color"], st["line_width"], "#ffffff"))
        wh, w1 = logo["wordmark_h"], logo["wordmark_1_w"]
        s1, s2 = logo["wordmark_1_size"], logo["wordmark_2_size"]
        # 0.14.3: another company than 15P — the two words are measured (about 0.216 mm per character and point; bold, sans)
        # and made smaller when they do not fit the logo column
        n1, n2 = len(logo["wordmark_1"]), len(logo["wordmark_2"])
        w1 = n1 * s1 * 0.216 if n1 != 3 else w1
        need = w1 + 0.5 + n2 * s2 * 0.2
        if need > lw - 3:
            k = (lw - 3) / need
            s1, s2, w1 = s1 * k, s2 * k, w1 * k
        self._txt(x0 + 1.5, y0 + 1, w1, wh, logo["wordmark_1"], size=round(s1, 1), bold=True, color=st["brand_green"])
        self._txt(x0 + 1.5 + w1 + 0.5, y0 + 1, lw - w1 - 3.5, wh, logo["wordmark_2"], size=round(s2, 1), color=st["brand_blue"])
        ly = y0 + wh + 1.5
        self.items.append(Line(x0 + 1.5, ly, x0 + lw - 1.5, ly, st["brand_orange"], 1.5))
        cy, clh = ly + 0.6, logo["contact_line_h"]
        for i, txt in enumerate(logo["contacts"]):
            self._txt(x0 + 1.5, cy + i * clh, lw - 3, clh, txt, size=logo["contact_size"], color=st["line_color"])
        oy = cy + len(logo["contacts"]) * clh + 1.2
        lab_h = tb.get("label_h_mm", 2.6)
        self.items.append(Line(x0, oy, x0 + lw, oy, st["line_color"], st["line_width"]))
        self._txt(x0 + self.PAD, oy + 0.3, lw - 2, lab_h, "LEGAL OWNER", size=st["label_size"], color=st["label_color"], valign="top")
        self._txt(x0 + self.PAD, oy + lab_h, lw - 2, 4, "%legal_owner%", size=st["value_size"], bold=True, color=st["value_color"], placeholder=True)
        ny = oy + lab_h + 4.5
        att = logo.get("attribution")                     # 0.12.0: "Built with OpenPnID" at the foot of the logo column
        self._txt(x0 + self.PAD, ny, lw - 2, y0 + h - ny - (3 if att else 0.5), logo["owner_note"], size=logo["note_size"], color="#555555", valign="top", wrap=True)
        if att:
            self._txt(x0 + self.PAD, y0 + h - 2.6, lw - 2, 2.2, att, size=logo.get("attribution_size", 3.5), color=st["brand_green"], valign="top")
        gx = x0 + lw
        y = y0
        for row in tb["rows"]:
            x = gx
            for c in row["cells"]:
                self._field(x, y, c["w"], row["h"], c["label"], c.get("text", f"%{c['key']}%"), size=c.get("size"), bold=c.get("bold", False),
                            color=c.get("color"), align=c.get("align", "left"), inline_label=c.get("inline_label", False))
                x += c["w"]
            y += row["h"]
        self.items.append(Rect(x0, y0, w, h, st["line_color"], st["frame_width"]))

    def _revision_table(self):
        rt, st = self.cfg["revision_table"], self.st
        _, _, ix2, iy2 = self.inner
        w = self.cfg["title_block"]["width_mm"]
        x0 = ix2 - w
        y_hdr = iy2 - self.title_block_h() - rt["header_h"]
        x = x0
        for c in rt["columns"]:
            self.items.append(Rect(x, y_hdr, c["w"], rt["header_h"], st["line_color"], st["line_width"], st["header_fill"]))
            self._txt(x, y_hdr, c["w"], rt["header_h"], c["label"], size=st["label_size"] + 1, bold=True, color=st["label_color"], align="center")
            x += c["w"]
        for i in range(rt["rows"]):
            y = y_hdr - (i + 1) * rt["row_h"]
            x = x0
            for c in rt["columns"]:
                self.items.append(Rect(x, y, c["w"], rt["row_h"], st["line_color"], st["line_width"], "#ffffff"))
                self._txt(x + self.PAD, y, c["w"] - 2 * self.PAD, rt["row_h"], f"%rev{i}_{c['key']}%", size=st["value_size"] - 2,
                          color=st["value_color"], align=c.get("align", "left"), placeholder=True)
                x += c["w"]
        top = y_hdr - rt["rows"] * rt["row_h"]
        self.items.append(Rect(x0, top, w, self.revision_h(), st["line_color"], st["frame_width"]))

    def field_keys(self) -> dict:
        keys = dict(self.cfg["defaults"])
        for i in range(self.cfg["revision_table"]["rows"]):
            for c in self.cfg["revision_table"]["columns"]:
                keys.setdefault(f"rev{i}_{c['key']}", "")
        return keys


LAYERS = [("equipment", "Equipment"), ("lines", "Lines"), ("instrumentation", "Instrumentation"), ("tags", "Tags"), ("names", "Names"),
          ("nozzle_descriptions", "Nozzle descriptions"), ("reducer_sizes", "Reducer sizes"), ("notes", "Notes"),
          ("ai_notes", "AI notes (not printed)"), ("parking", "Parking"), ("sheet", "Sheet frame (locked)")]
# 0.15.1: Tags and Names; 0.15.30: the parking of the new objects; 0.15.46: the descriptions of the nozzles (off by default);
# 0.16.43: the two sizes of the reducers; 0.17.2 (issue #43): the notes for the AI (a text that starts with AI:), not in the PDF


class DrawioPage:
    """One draw.io <diagram> with the sheet frame on the locked layer and the page data on cell 0."""

    def __init__(self, mxfile: ET.Element, page_id: str, name: str, sheet_cfg: dict, page_data: dict):
        self.k = sheet_cfg["px_per_mm"]
        self.id = page_id
        pw, ph = round(sheet_cfg["width_mm"] * self.k), round(sheet_cfg["height_mm"] * self.k)
        diag = ET.SubElement(mxfile, "diagram", id=page_id, name=name)
        model = ET.SubElement(diag, "mxGraphModel", dx="1400", dy="900", grid="1", gridSize="10", guides="1", tooltips="1", connect="1",
                              arrows="1", fold="1", page="1", pageScale="1", pageWidth=str(pw), pageHeight=str(ph), math="0", shadow="0")
        self.root = ET.SubElement(model, "root")
        obj = ET.SubElement(self.root, "object", label="", id="0", **{k: str(v) for k, v in page_data.items()})
        ET.SubElement(obj, "mxCell")
        for lid, lname in LAYERS:
            cell = ET.SubElement(self.root, "mxCell", id=lid, value=lname, parent="0")
            if lid == "sheet":
                cell.set("style", "locked=1;")
            if lid == "nozzle_descriptions":
                cell.set("visible", "0")             # 0.15.46: off until turned on in draw.io (the P&ID keeps it on then)
        self._n = 0

    def _id(self):
        self._n += 1
        return f"sh{self._n}"

    def _geo(self, parent, x, y, w, h):
        k = self.k
        ET.SubElement(parent, "mxGeometry", x=f"{x * k:.2f}", y=f"{y * k:.2f}", width=f"{w * k:.2f}", height=f"{h * k:.2f}", **{"as": "geometry"})

    def frame(self, items):
        """The sheet primitives (mm) on the locked layer."""
        k = self.k
        for it in items:
            if isinstance(it, Rect):
                style = f"rounded=0;whiteSpace=wrap;html=1;strokeColor={it.stroke};strokeWidth={it.stroke_w};fillColor={it.fill or 'none'};"
                c = ET.SubElement(self.root, "mxCell", id=self._id(), value="", style=style, vertex="1", parent="sheet")
                self._geo(c, it.x, it.y, it.w, it.h)
            elif isinstance(it, Line):
                c = ET.SubElement(self.root, "mxCell", id=self._id(), value="", style=f"endArrow=none;html=1;strokeColor={it.stroke};strokeWidth={it.stroke_w};",
                                  edge="1", parent="sheet")
                g = ET.SubElement(c, "mxGeometry", relative="1", **{"as": "geometry"})
                ET.SubElement(g, "mxPoint", x=f"{it.x1 * k:.2f}", y=f"{it.y1 * k:.2f}", **{"as": "sourcePoint"})
                ET.SubElement(g, "mxPoint", x=f"{it.x2 * k:.2f}", y=f"{it.y2 * k:.2f}", **{"as": "targetPoint"})
            elif isinstance(it, Text):
                style = (f"text;html=0;strokeColor=none;fillColor=none;spacing=0;whiteSpace={'wrap' if it.wrap else 'nowrap'};overflow=hidden;"
                         f"align={it.align};verticalAlign={it.valign};fontFamily={it.font};fontSize={it.size};fontColor={it.color};fontStyle={1 if it.bold else 0};")
                if it.placeholder:
                    obj = ET.SubElement(self.root, "UserObject", label=it.text, placeholders="1", id=self._id())
                    c = ET.SubElement(obj, "mxCell", style=style, vertex="1", parent="sheet")
                else:
                    c = ET.SubElement(self.root, "mxCell", id=self._id(), value=it.text, style=style, vertex="1", parent="sheet")
                self._geo(c, it.x, it.y, it.w, it.h)
