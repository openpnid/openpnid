"""DEXPI export (0.12.1) — the project as DEXPI P&IDs in Proteus XML (Proteus Schema 4.1.1, DEXPI 1.3 mapping), the format
the P&ID tools exchange (Comos, SmartPlant, AVEVA, P&ID Toolbox, pyDEXPI…).

One file per P&ID sheet, as the P&ID drawing has them: a unit page (the plain equipment of a unit) or an instance page
(an instance of a typical); `--plant` writes the whole plant in one file. Folder: 03_schematics/dexpi (paths.dexpi).

  PlantInformation    Application OpenPnID, SchemaVersion 4.1.1, Units mm
  MetaData            drawing name / number, project, revision, sheet, enterprise (DexpiAttributes)
  Equipment           every tagged item that is not in-line and not an instrument: class from dexpi_map.json (variants by the
                      attribute type / symbol), TagName, its Nozzles (SubTagName N1…, a process node with the DN of the
                      nozzle size), Position from the P&ID drawing when it exists
  PipingNetworkSystem every active line on the sheet: LineNumber (the 4-digit number), FluidCode (service), NominalDiameter,
                      PipingClassCode; one PipingNetworkSegment with the in-line objects as PipingComponents in flow order
                      (valves, tees, reducers, strainers…), Connection FromID/ToID = the end nozzles; a battery limit or an
                      end on another sheet becomes a PipeOffPageConnector (FlowIn / FlowOut)
  ProcessInstrumentationFunction  every instrument and loop bubble: category (first letter), functions (the other
                      letters), number; ProcessSignalGeneratingFunction for transmitters / elements; the loops as
                      InstrumentationLoopFunction (pv + controller) with a SignalConveyingFunction pv -> controller and an
                      ActuatingSystem (ControlledActuator + OperatedValveReference) for every valve output
  Drawing             name, A3 extent
OpenPnID data that DEXPI has no attribute for (class code, name, service, attributes with uom, same-as, typical role,
PLC channels…) goes in a second attribute set, GenericAttributes Set="OpenPnIDAttributes" — readers ignore it, the
OpenPnID import (0.12.2) reads it back.
"""

import json
import re
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

from .db import PKG_DIR, TAG_RE, ProjectDB
from .i18n import _

MAP_FILE = PKG_DIR / "dexpi_map.json"
SANDBOX = "http://sandbox.dexpi.org/rdl/"
OPN_SET = "OpenPnIDAttributes"
PAGE_W, PAGE_H = 420.0, 297.0                      # A3 landscape, mm (the P&ID sheet)


def _id(*parts) -> str:
    """An XML ID from parts: letters, digits, '-', '_', '.'; starts with a letter."""
    s = "-".join(re.sub(r"[^A-Za-z0-9_.]+", "_", str(p)) for p in parts if p not in (None, ""))
    return s if s[:1].isalpha() else "X" + s


class DexpiExporter:
    def __init__(self, db: ProjectDB):
        self.db = db
        self.map = json.loads(MAP_FILE.read_text(encoding="utf-8"))
        cat = db.catalog
        self.instruments = set(cat.get("instrument_codes", {}))
        self.inline = set(cat.get("inline_classes", [])) | set(cat.get("functional_classes", []))
        self.codes = dict(cat.get("codes", {})) | dict(cat.get("instrument_codes", {}))
        self.project = db.rows("SELECT * FROM project")[0]
        self.geo = {}                                 # sub_equipment id -> (page id, x, y, w, h) px from the P&ID
        self.noz_geo = {}                             # (sid, nozzle) -> (x, y) px absolute
        self.k = 3.937007874
        from .pid.sheets import Plan
        self.plan = Plan(db)                          # 0.14.2: the sheets of the P&ID (what is on each, their format)
        self.page_h = PAGE_H                          # mm, height of the sheet being written (y up in Proteus)
        self._read_drawing()
        self.warnings = []

    # ------------------------------------------------------------------ data
    def _read_drawing(self):
        code = self.project["code"]
        path = self.db.root / self.db.config["paths"].get("pid", "03_schematics/pid") / f"{code}-PID-001.drawio"
        if not path.exists():
            return
        from .pid.pid_drawio import diagram_root
        try:
            tree = ET.parse(path)
        except ET.ParseError:
            return
        tag_sid = {r["tag15p"]: r["sub_equipment_id"] for r in self.db.rows("SELECT tag15p, sub_equipment_id FROM v_tag")}
        role_sid = {(r["equipment_id"], r["role"]): r["id"] for r in self.db.rows("SELECT id, equipment_id, role FROM sub_equipment WHERE role IS NOT NULL")}
        for diag in tree.getroot().iter("diagram"):
            pid = diag.get("id") or ""
            if pid not in self.plan.by_id:
                continue
            root = diagram_root(diag)
            if root is None:
                continue
            cells = {}
            for obj in root.iter("object"):
                c = obj.find("mxCell")
                g = c.find("mxGeometry") if c is not None else None
                if g is not None and g.get("x") is not None:
                    cells[obj.get("id")] = (float(g.get("x", 0)), float(g.get("y", 0)), float(g.get("width", 0)), float(g.get("height", 0)), c.get("parent"))
            for cid, (x, y, w, h, parent) in cells.items():
                parts = cid.split(":")
                sid = None
                if parts[0] == "o" and len(parts) == 2:
                    sid = tag_sid.get(parts[1])
                elif parts[0] == "i" and len(parts) == 3 and parts[1].isdigit():
                    sid = role_sid.get((int(parts[1]), parts[2]))
                if sid is not None:
                    self.geo[sid] = (pid, x, y, w, h)
                elif (parts[0] == "o" and len(parts) == 3) or (parts[0] == "i" and len(parts) == 4):
                    owner = ":".join(parts[:-1])
                    if owner in cells:
                        ox, oy = cells[owner][0], cells[owner][1]
                        osid = tag_sid.get(parts[1]) if parts[0] == "o" else role_sid.get((int(parts[1]), parts[2])) if parts[1].isdigit() else None
                        if osid is not None:
                            self.noz_geo[(osid, parts[-1])] = (ox + x + w / 2, oy + y + h / 2)

    def _mm(self, x_px: float, y_px: float) -> tuple[float, float]:
        """draw.io px (y down) -> Proteus mm (y up)."""
        return round(x_px / self.k, 2), round(self.page_h - y_px / self.k, 2)

    def items(self) -> list[dict]:
        rows = self.db.rows(
            "SELECT se.id, se.class_code, se.name, se.role, se.service, se.equipment_id, se.drives_id, se.same_as_id, t.tag15p, e.typical_code, e.n, e.name AS equipment, "
            "c.code AS cell, u.code AS unit FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
            "JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id WHERE se.status = 'active' AND e.status = 'active' ORDER BY t.tag15p")
        out = []
        for r in rows:
            d = dict(r)
            d["page"] = self.plan.page_of_object(r["id"]) or ""
            d["page_name"] = self.plan.title(d["page"]) if d["page"] else ""
            d["drawing_no"] = self.plan.drawing_no(d["page"]) if d["page"] else ""
            d["attrs"] = {a["key"]: (a["value"], a["uom"]) for a in self.db.rows("SELECT key, value, uom FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = ?", (r["id"],))}
            d["kind"] = "instrument" if r["class_code"] in self.instruments else ("piping" if r["class_code"] in self.inline or r["class_code"] in self.map["piping"] else "equipment")
            out.append(d)
        return out

    def dexpi_class(self, it: dict) -> str:
        table = self.map["piping"] if it["kind"] == "piping" else self.map["equipment"]
        entry = table.get(it["class_code"])
        if not entry:
            return "CustomPipingComponent" if it["kind"] == "piping" else "CustomEquipment"
        want = " ".join(str(it["attrs"].get(k, ("",))[0] or "") for k in ("type", "symbol", "valve_type", "pump_type")).lower()
        for sub, cls in (entry.get("variants") or {}).items():
            if sub in want:
                return cls
        return entry["class"]

    def uri(self, cls: str) -> str:
        return self.map["uris"].get(cls) or SANDBOX + cls

    # --------------------------------------------------------------- xml bits
    @staticmethod
    def _ga(parent, attrs: list[tuple], set_name: str = "DexpiAttributes"):
        """attrs: [(Name, Value, Format?, Units?)] -> <GenericAttributes>; empty values are left out."""
        rows = [a for a in attrs if a[1] not in (None, "")]
        if not rows:
            return None
        ga = ET.SubElement(parent, "GenericAttributes", Set=set_name, Number=str(len(rows)))
        for a in rows:
            name, value = a[0], a[1]
            fmt = a[2] if len(a) > 2 and a[2] else "string"
            el = ET.SubElement(ga, "GenericAttribute", Name=name, Format=fmt, Value=str(value))
            if set_name == "DexpiAttributes":
                el.set("AttributeURI", SANDBOX + name)
            if len(a) > 3 and a[3]:
                el.set("Units", a[3])
        return ga

    @staticmethod
    def _position(parent, x: float, y: float, ref=(1, 0)):
        pos = ET.SubElement(parent, "Position")
        ET.SubElement(pos, "Location", X=f"{x:g}", Y=f"{y:g}", Z="0")
        ET.SubElement(pos, "Axis", X="0", Y="0", Z="1")
        ET.SubElement(pos, "Reference", X=str(ref[0]), Y=str(ref[1]), Z="0")
        return pos

    @staticmethod
    def _dn_attrs(dn) -> list[tuple]:
        if not dn:
            return []
        return [("NominalDiameterNumericalValueRepresentationAssignmentClass", str(dn)), ("NominalDiameterRepresentationAssignmentClass", f"DN {dn}"),
                ("NominalDiameterTypeRepresentationAssignmentClass", "DN")]

    def _opn_attrs(self, parent, it: dict, extra: list | None = None):
        attrs = [("OpenPnIDTag", it["tag15p"]), ("OpenPnIDClass", it["class_code"]), ("OpenPnIDName", it["name"]), ("OpenPnIDService", it.get("service")),
                 ("OpenPnIDEquipment", it.get("equipment")), ("OpenPnIDTypicalRole", f"{it['typical_code']}.{it['role']}" if it.get("typical_code") and it.get("role") else None)]
        if it.get("same_as_id"):
            attrs.append(("OpenPnIDSameAs", self.db.scalar("SELECT tag15p FROM v_tag WHERE sub_equipment_id = ?", (it["same_as_id"],))))
        if it.get("drives_id"):
            attrs.append(("OpenPnIDDrives", self.db.scalar("SELECT tag15p FROM v_tag WHERE sub_equipment_id = ?", (it["drives_id"],))))
        attrs.append(("OpenPnIDMountedOn", self.db.scalar("SELECT host FROM v_mounted WHERE item = ?", (it["tag15p"],))))     # 0.13.2: a nozzle or a tap of a line
        for k, (v, uom) in sorted(it["attrs"].items()):
            attrs.append((f"OpenPnIDAttr.{k}", v, "string", uom or None))
        attrs += extra or []
        self._ga(parent, attrs, OPN_SET)

    # ------------------------------------------------------------------ build
    def pages(self) -> list[tuple[str, str]]:
        """(page id, title) of the sheets that have something on them, in the order of the P&ID."""
        seen = {}
        for it in self.items():
            if it["page"]:
                seen.setdefault(it["page"], it["page_name"])
        order = [s["id"] for s in self.plan.sheets]
        return sorted(seen.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else len(order))

    def build(self, page: str | None = None) -> ET.Element:
        """The PlantModel of one sheet (its page id: 'pid-30010', 'inst-5', 'pid-S004'), or of the whole plant (page None)."""
        db = self.db
        items = [it for it in self.items() if page is None or it["page"] == page]
        geo = page is not None
        fmt = (self.plan.sheet_of_page(page) or {}).get("format", "A3") if page else "A3"
        from .pid.sheets import format_size
        page_w, self.page_h = format_size(fmt)
        by_sid = {it["id"]: it for it in items}
        p = self.project
        now = datetime.now()
        from . import __version__
        pm = ET.Element("PlantModel")
        ET.SubElement(ET.SubElement(pm, "PlantInformation", Application="OpenPnID", ApplicationVersion=__version__, Date=now.date().isoformat(), Discipline="PID",
                                    Is3D="no", OriginatingSystem="OpenPnID", OriginatingSystemVendor="15P Solutions", OriginatingSystemVersion=__version__,
                                    SchemaVersion="4.1.1", Time=now.strftime("%H:%M:%S"), Units="mm"), "UnitsOfMeasure")
        pname = dict(self.pages()).get(page, "") if page else _("whole plant")
        md = ET.SubElement(pm, "MetaData", ID="MetaData-1", ComponentClass="MetaData", ComponentClassURI=SANDBOX + "MetaData")
        self._ga(md, [("DrawingNameAssignmentClass", f"{p['name']} — {pname}"), ("DrawingNumberAssignmentClass", self.plan.drawing_no(page) if page else f"{p['code']}-PLANT-PID"),
                      ("ProjectNameAssignmentClass", p["name"]), ("ProjectNumberAssignmentClass", p["code"]), ("RevisionNumberAssignmentClass", p["revision"] or "0"),
                      ("EnterpriseNameAssignmentClass", p["client"] or ""), ("SheetFormatAssignmentClass", f"ISO {fmt}"),
                      ("CreationDateRepresentationAssignmentClass", now.date().isoformat())])
        ids = {}                                       # sid -> DEXPI ID of its element
        nozzle_ids = {}                                # (sid, nozzle name) -> (owner ID, node index)
        # --- equipment and their nozzles
        for it in items:
            if it["kind"] != "equipment":
                continue
            cls = self.dexpi_class(it)
            eid = _id(cls, it["tag15p"])
            ids[it["id"]] = eid
            el = ET.SubElement(pm, "Equipment", ID=eid, ComponentClass=cls, ComponentClassURI=self.uri(cls))
            g = self.geo.get(it["id"]) if geo else None
            if g and g[0] == page:
                self._position(el, *self._mm(g[1] + g[3] / 2, g[2] + g[4] / 2))
            m = TAG_RE.match(it["tag15p"])
            dex = [("TagNameAssignmentClass", it["tag15p"]), ("TagNamePrefixAssignmentClass", m[3] if m else it["class_code"]),
                   ("TagNameSequenceNumberAssignmentClass", m[4] if m else "")]
            if cls.startswith("Custom"):
                dex.append(("TypeNameAssignmentClass", str(self.codes.get(it["class_code"], it["class_code"]))))
            self._ga(el, dex)
            self._opn_attrs(el, it)
            for co in db.rows("SELECT co.id, co.name, co.role, co.direction, co.description FROM component co WHERE co.sub_equipment_id = ? AND co.kind = 'nozzle' ORDER BY co.id", (it["id"],)):
                nid = _id("Nozzle", it["tag15p"], co["name"])
                nz = ET.SubElement(el, "Nozzle", ID=nid, ComponentClass="Nozzle", ComponentClassURI=self.uri("Nozzle"))
                cp = ET.SubElement(nz, "ConnectionPoints", NumPoints="2")
                ET.SubElement(cp, "Node", ID=nid + "-DefaultNode")
                node = ET.SubElement(cp, "Node", Type="process", ID=nid + "-1")
                size = db.scalar("SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = ? AND key = 'size'", (co["id"],))
                dn = re.search(r"\d+", str(size or ""))
                self._ga(node, self._dn_attrs(dn.group(0) if dn else None))
                ng = self.noz_geo.get((it["id"], co["name"])) if geo else None
                if ng and g and g[0] == page:
                    self._position(nz, *self._mm(*ng))
                self._ga(nz, [("SubTagNameAssignmentClass", co["name"])])
                self._ga(nz, [("OpenPnIDRole", co["role"]), ("OpenPnIDDirection", co["direction"]), ("OpenPnIDService", co["description"])], OPN_SET)
                nozzle_ids[(it["id"], co["name"])] = (nid, 1)
        # --- piping: one system per line with an end or an in-line object on the sheet
        self._piping(pm, items, by_sid, ids, nozzle_ids, page)
        # --- instrumentation
        self._instrumentation(pm, items, by_sid, ids, page)
        dr = ET.SubElement(pm, "Drawing", Name=f"{p['code']} {pname}".strip(), Type="PID")
        ET.SubElement(dr, "Presentation", R="1", G="1", B="1")
        ext = ET.SubElement(dr, "Extent")
        ET.SubElement(ext, "Min", X="0", Y="0")
        ET.SubElement(ext, "Max", X=f"{page_w:g}", Y=f"{self.page_h:g}")
        return pm

    def _piping(self, pm, items, by_sid, ids, nozzle_ids, page):
        db = self.db
        on_sheet = set(by_sid)
        comp_nodes = {}                                # sid of an in-line object -> its PipingComponent element (one per sheet)
        lines = db.rows("SELECT l.id, l.number, l.service, l.dn, l.pipe_class, l.fluid, l.from_sub_equipment_id AS fs, l.from_nozzle AS fn, l.from_terminal_id AS ft, "
                        "l.to_sub_equipment_id AS ts, l.to_nozzle AS tn, l.to_terminal_id AS tt, l.from_equipment_id AS fe, l.to_equipment_id AS te, l.insulation, "
                        "l.design_pressure, l.design_temperature FROM line l WHERE l.status = 'active' ORDER BY l.number")
        fittings = set(self.db.catalog.get("functional_classes", []))
        for ln in lines:
            inline = [r["sub_equipment_id"] for r in db.rows("SELECT sub_equipment_id FROM line_inline WHERE line_id = ? ORDER BY sort", (ln["id"],))]
            ends = [ln["fs"], ln["ts"]]
            taps = db.rows("SELECT lt.name, lt.role, lt.sub_equipment_id AS sid, ti.tag15p AS item, ta.tag15p AS after FROM line_tap lt "       # 0.13.2
                           "LEFT JOIN v_tag ti ON ti.sub_equipment_id = lt.sub_equipment_id LEFT JOIN v_tag ta ON ta.sub_equipment_id = lt.after_sub_equipment_id "
                           "WHERE lt.line_id = ? ORDER BY lt.sort, lt.name", (ln["id"],))
            if not ({x for x in ends + inline + [t["sid"] for t in taps] if x} & on_sheet):
                continue
            num = f"{ln['number']:04d}"
            sysid = _id("PipingNetworkSystem", num)
            sy = ET.SubElement(pm, "PipingNetworkSystem", ID=sysid, ComponentClass="PipingNetworkSystem", ComponentClassURI=SANDBOX + "PipingNetworkSystem")
            common = [("FluidCodeAssignmentClass", ln["service"]), ("LineNumberAssignmentClass", num), *self._dn_attrs(ln["dn"]),
                      ("PipingClassCodeAssignmentClass", ln["pipe_class"])]
            self._ga(sy, common)
            self._ga(sy, [("OpenPnIDFluid", ln["fluid"]), ("OpenPnIDInsulation", ln["insulation"]),
                          ("OpenPnIDDesignPressure", ln["design_pressure"], "string", "bar" if ln["design_pressure"] is not None else None),
                          ("OpenPnIDDesignTemperature", ln["design_temperature"], "string", "degC" if ln["design_temperature"] is not None else None)], OPN_SET)
            seg = ET.SubElement(sy, "PipingNetworkSegment", ID=_id("PipingNetworkSegment", num, "1"), ComponentClass="PipingNetworkSegment",
                                ComponentClassURI=SANDBOX + "PipingNetworkSegment")
            self._ga(seg, [x for x in common if x[0] != "LineNumberAssignmentClass"] + [("SegmentNumberAssignmentClass", "S1")])

            def end(side):
                sid, noz, term, eqp = (ln["fs"], ln["fn"], ln["ft"], ln["fe"]) if side == "from" else (ln["ts"], ln["tn"], ln["tt"], ln["te"])
                if sid in on_sheet:
                    it = by_sid[sid]
                    if it["class_code"] in fittings or it["kind"] == "piping":       # an end on a tee / reducer: the component, node N<k>
                        inside = sid not in comp_nodes                                  # DEXPI: a segment holding the fitting passes through it
                        el = self._component(seg, it, comp_nodes, ln)
                        k = int(re.sub(r"\D", "", noz or "1") or 1)
                        if side == "to" and inside and k == 1:
                            k = 2                       # enters at the inlet N1, the segment ends at the run outlet (node 2)
                        return el.get("ID"), k
                    if (sid, noz) in nozzle_ids:
                        return nozzle_ids[(sid, noz)]
                    if sid in ids:
                        return ids[sid], None
                # not on the sheet: an off-page connector (a terminal, or the other sheet)
                other = ""
                if term:
                    other = db.scalar("SELECT code FROM terminal WHERE id = ?", (term,)) or ""
                elif sid:
                    o = db.rows("SELECT t.tag15p FROM v_tag t WHERE t.sub_equipment_id = ?", (sid,))
                    other = (o[0]["tag15p"] + (f":{noz}" if noz else "")) if o else ""
                elif eqp:
                    other = f"#{eqp}"
                cls = "FlowInPipeOffPageConnector" if side == "from" else "FlowOutPipeOffPageConnector"
                oid = _id(cls, num, side)
                opc = ET.SubElement(seg, "PipeOffPageConnector", ID=oid, ComponentClass=cls, ComponentClassURI=SANDBOX + cls)
                cp = ET.SubElement(opc, "ConnectionPoints", NumPoints="2", **({"FlowOut": "1"} if side == "from" else {"FlowIn": "1"}))
                ET.SubElement(cp, "Node", ID=oid + "-DefaultNode")
                ET.SubElement(cp, "Node", Type="process", ID=oid + "-1")
                self._ga(opc, [("OpenPnIDOtherEnd", other), ("OpenPnIDTerminal", "yes" if term else None)], OPN_SET)
                return oid, 1

            self._ga(seg, [("OpenPnIDTaps", "; ".join(" ".join(x for x in (t["name"], t["role"] or "-", t["item"] or "-", f"after {t['after']}" if t["after"] else "") if x)
                                                      for t in taps))], OPN_SET)
            frm = end("from")
            for sid in inline:
                if sid in by_sid:
                    self._component(seg, by_sid[sid], comp_nodes, ln)
            to = end("to")
            # 0.13.2: a valve or a cap mounted on a tap of the line — a branch segment of the same system that ends at it (the
            # tap itself has no item in DEXPI: the segment carries its reference); an instrument on a tap is in the instrumentation
            for t in taps:
                it = by_sid.get(t["sid"])
                if it is None or it["id"] in comp_nodes or not (it["class_code"] in fittings or it["kind"] == "piping"):
                    continue
                bs = ET.SubElement(sy, "PipingNetworkSegment", ID=_id("PipingNetworkSegment", num, t["name"]), ComponentClass="PipingNetworkSegment",
                                   ComponentClassURI=SANDBOX + "PipingNetworkSegment")
                self._ga(bs, [x for x in common if x[0] not in ("LineNumberAssignmentClass", "NominalDiameterNumericalValueRepresentationAssignmentClass",
                                                              "NominalDiameterRepresentationAssignmentClass", "NominalDiameterTypeRepresentationAssignmentClass")]
                         + [("SegmentNumberAssignmentClass", t["name"])])
                self._ga(bs, [("OpenPnIDTap", f"L{num}:{t['name']}"), ("OpenPnIDTapRole", t["role"])], OPN_SET)
                pc = self._component(bs, it, comp_nodes, dict(ln) | {"dn": None})
                ET.SubElement(bs, "Connection", ToID=pc.get("ID"), ToNode="1")
            conn = ET.SubElement(seg, "Connection")
            if frm:
                conn.set("FromID", frm[0])
                if frm[1] is not None:
                    conn.set("FromNode", str(frm[1]))
            if to:
                conn.set("ToID", to[0])
                if to[1] is not None:
                    conn.set("ToNode", str(to[1]))

    def _component(self, seg, it, comp_nodes, ln):
        """A PipingComponent for an in-line object / fitting, once per sheet (the first line that passes it holds it)."""
        if it["id"] in comp_nodes:
            return comp_nodes[it["id"]]
        cls = self.dexpi_class(it)
        cid = _id(cls, it["tag15p"])
        n_nodes = {"TEE": 3, "CAP": 1}.get(it["class_code"], 2)                # 0.13.0: a cap has one connection
        pc = ET.SubElement(seg, "PipingComponent", ID=cid, ComponentClass=cls, ComponentClassURI=self.uri(cls))
        cp = ET.SubElement(pc, "ConnectionPoints", NumPoints=str(n_nodes + 1), FlowIn="1", FlowOut=str(min(2, n_nodes)))
        ET.SubElement(cp, "Node", ID=cid + "-DefaultNode")
        for i in range(1, n_nodes + 1):
            node = ET.SubElement(cp, "Node", Type="process", ID=f"{cid}-{i}")
            self._ga(node, self._dn_attrs(ln["dn"]))
        g = self.geo.get(it["id"])
        if g and g[0] == it["page"]:
            self._position(pc, *self._mm(g[1] + g[3] / 2, g[2] + g[4] / 2))
        m = TAG_RE.match(it["tag15p"])
        dex = [("PipingComponentNumberAssignmentClass", it["tag15p"]), ("PipingComponentNameAssignmentClass", it["name"]),
               ("FluidCodeAssignmentClass", ln["service"]), ("PipingClassCodeAssignmentClass", ln["pipe_class"])]
        if cls.startswith("Custom"):
            dex.append(("TypeNameAssignmentClass", str(self.codes.get(it["class_code"], it["class_code"]))))
        self._ga(pc, dex)
        self._opn_attrs(pc, it)
        comp_nodes[it["id"]] = pc
        if m is None:
            self.warnings.append(_("{tag}: not a 15P tag").format(tag=it["tag15p"]))
        return pc

    def _instrumentation(self, pm, items, by_sid, ids, page):
        db = self.db
        pif_ids = {}
        for it in items:
            if it["kind"] != "instrument":
                continue
            m = TAG_RE.match(it["tag15p"])
            letters = m[3] if m else it["class_code"]
            if it["class_code"] == "LOOP" and m:
                letters = m[3]
            pid_ = _id("ProcessInstrumentationFunction", it["tag15p"])
            pif_ids[it["id"]] = pid_
            el = ET.SubElement(pm, "ProcessInstrumentationFunction", ID=pid_, ComponentClass="ProcessInstrumentationFunction",
                               ComponentClassURI=SANDBOX + "ProcessInstrumentationFunction")
            g = self.geo.get(it["id"])
            if page and g and g[0] == page:
                self._position(el, *self._mm(g[1] + g[3] / 2, g[2] + g[4] / 2))
            self._ga(el, [("LocationSpecialization", "Field" if it["class_code"] not in ("LOOP", "CALC") else "CentralControlRoom", "anyURI"),
                          ("ProcessInstrumentationFunctionCategoryAssignmentClass", letters[:1]),
                          ("ProcessInstrumentationFunctionNumberAssignmentClass", (m[1] + m[2] + "." + m[4]) if m else it["tag15p"]),
                          ("ProcessInstrumentationFunctionsAssignmentClass", letters[1:])])
            chans = [f"{r['to_ref'] if r['from_sub_equipment_id'] == it['id'] else r['from_ref']} {r['type'] or ''}".strip()
                     for r in db.rows("SELECT * FROM connection WHERE from_sub_equipment_id = ? OR to_sub_equipment_id = ?", (it["id"], it["id"]))]
            self._opn_attrs(el, it, [("OpenPnIDSignal", "; ".join(chans))])
            cp = ET.SubElement(el, "ConnectionPoints", NumPoints="2")
            ET.SubElement(cp, "Node", ID=pid_ + "-DefaultNode")
            ET.SubElement(cp, "Node", Type="signal", ID=pid_ + "-1")
            if letters[-1:] in ("T", "E") or it["class_code"] in ("TE", "PE", "LE", "FE", "AE"):
                psg = ET.SubElement(el, "ProcessSignalGeneratingFunction", ID=_id("ProcessSignalGeneratingFunction", it["tag15p"]),
                                    ComponentClass="ProcessSignalGeneratingFunction", ComponentClassURI=SANDBOX + "ProcessSignalGeneratingFunction")
                self._ga(psg, [("ProcessSignalGeneratingFunctionNumberAssignmentClass", it["tag15p"])])
                owner = it.get("equipment_id")
                host = next((ids[s] for s, x in by_sid.items() if x.get("equipment_id") == owner and s in ids and x["kind"] == "equipment"), None)
                if host:
                    ET.SubElement(psg, "Association", Type="is located in", ItemID=host)
        # loops: pv -> controller signal, valve outputs as actuating systems
        n = 0
        for lp in db.rows("SELECT id, controller_id, pv_id FROM control_loop"):
            if lp["controller_id"] not in pif_ids:
                continue
            ctl = by_sid[lp["controller_id"]]
            lid = _id("InstrumentationLoopFunction", ctl["tag15p"])
            loop = ET.SubElement(pm, "InstrumentationLoopFunction", ID=lid, ComponentClass="InstrumentationLoopFunction", ComponentClassURI=SANDBOX + "InstrumentationLoopFunction")
            self._ga(loop, [("InstrumentationLoopFunctionNumberAssignmentClass", ctl["tag15p"])])
            for s in (lp["pv_id"], lp["controller_id"]):
                if s in pif_ids:
                    ET.SubElement(loop, "Association", Type="is a collection including", ItemID=pif_ids[s])
            ctl_el = pm.find(f"./ProcessInstrumentationFunction[@ID='{pif_ids[lp['controller_id']]}']")
            if lp["pv_id"] in pif_ids:
                n += 1
                sid_ = _id("SignalConveyingFunction", ctl["tag15p"], n)
                fl = ET.SubElement(ctl_el, "InformationFlow", ID=sid_, ComponentClass="SignalConveyingFunction", ComponentClassURI=SANDBOX + "SignalConveyingFunction")
                ET.SubElement(fl, "Association", Type="has logical start", ItemID=pif_ids[lp["pv_id"]])
                ET.SubElement(fl, "Association", Type="has logical end", ItemID=pif_ids[lp["controller_id"]])
                ET.SubElement(fl, "Connection", FromID=pif_ids[lp["pv_id"]], FromNode="1", ToID=pif_ids[lp["controller_id"]], ToNode="1")
            for out in db.rows("SELECT sub_equipment_id FROM loop_output WHERE loop_id = ? ORDER BY range_low", (lp["id"],)):
                tgt = by_sid.get(out["sub_equipment_id"])
                if not tgt:
                    continue
                if tgt["kind"] == "piping":
                    valve = pm.find(f".//PipingComponent[@ID='{_id(self.dexpi_class(tgt), tgt['tag15p'])}']")
                    if valve is None:
                        continue
                    afid = _id("ActuatingFunction", tgt["tag15p"])
                    af = ET.SubElement(ctl_el, "ActuatingFunction", ID=afid, ComponentClass="ActuatingFunction", ComponentClassURI=SANDBOX + "ActuatingFunction")
                    self._ga(af, [("ActuatingFunctionNumberAssignmentClass", tgt["tag15p"])])
                    asid = _id("ActuatingSystem", tgt["tag15p"])
                    asys = ET.SubElement(pm, "ActuatingSystem", ID=asid, ComponentClass="ActuatingSystem", ComponentClassURI=SANDBOX + "ActuatingSystem")
                    self._ga(asys, [("ActuatingSystemNumberAssignmentClass", tgt["tag15p"])])
                    ET.SubElement(asys, "Association", Type="fulfills", ItemID=afid)
                    ET.SubElement(af, "Association", Type="is fulfilled by", ItemID=asid)
                    act = ET.SubElement(asys, "ActuatingSystemComponent", ID=_id("ControlledActuator", tgt["tag15p"]), ComponentClass="ControlledActuator",
                                        ComponentClassURI=SANDBOX + "ControlledActuator")
                    self._ga(act, [("SubTagNameAssignmentClass", tgt["tag15p"] + "_YC")])
                    ref = ET.SubElement(asys, "ActuatingSystemComponent", ID=_id("OperatedValveReference", tgt["tag15p"]), ComponentClass="OperatedValveReference",
                                        ComponentClassURI=SANDBOX + "OperatedValveReference")
                    ET.SubElement(ref, "Association", Type="refers to", ItemID=valve.get("ID"))
                    ET.SubElement(valve, "Association", Type="is referenced by", ItemID=ref.get("ID"))
                elif tgt["id"] in pif_ids or tgt["id"] in ids:
                    n += 1
                    target = pif_ids.get(tgt["id"]) or ids[tgt["id"]]
                    fl = ET.SubElement(ctl_el, "InformationFlow", ID=_id("SignalConveyingFunction", ctl["tag15p"], n), ComponentClass="SignalConveyingFunction",
                                       ComponentClassURI=SANDBOX + "SignalConveyingFunction")
                    ET.SubElement(fl, "Association", Type="has logical start", ItemID=pif_ids[lp["controller_id"]])
                    ET.SubElement(fl, "Association", Type="has logical end", ItemID=target)
                    ET.SubElement(fl, "Connection", FromID=pif_ids[lp["controller_id"]], FromNode="1", ToID=target)

    # ------------------------------------------------------------------ write
    def write(self, folder: Path, plant: bool = False) -> list[Path]:
        folder.mkdir(parents=True, exist_ok=True)
        code = self.project["code"]
        out = []
        targets = [(None, f"{code}-PLANT")] if plant else [(pid, self.plan.drawing_no(pid)) for pid, _n in self.pages()]
        for pid, name in targets:                    # 0.14.2: one file per sheet, named after its drawing number
            tree = ET.ElementTree(self.build(pid))
            ET.indent(tree)
            path = folder / (re.sub(r"[^A-Za-z0-9_.-]+", "_", name) + ".dexpi.xml")
            tree.write(path, encoding="UTF-8", xml_declaration=True)
            out.append(path)
        return out


def check(root: ET.Element) -> list[str]:
    """Structural checks of a Proteus file (no XSD here): unique IDs, every FromID / ToID / ItemID resolves, NumPoints = the
    number of Nodes, node indexes within the ConnectionPoints, every Equipment / PipingComponent with a ComponentClass."""
    issues = []
    ids = {}
    for e in root.iter():
        i = e.get("ID")
        if i:
            if i in ids:
                issues.append(f"duplicate ID {i}")      # i18n: skip (XML diagnostics)
            ids[i] = e
    for e in root.iter():
        for a in ("FromID", "ToID", "ItemID"):
            v = e.get(a)
            if v and v not in ids:
                issues.append(f"{e.tag} {a}={v} does not resolve")      # i18n: skip (XML diagnostics)
        if e.tag == "ConnectionPoints" and e.get("NumPoints") and int(e.get("NumPoints")) != len(e.findall("Node")):
            issues.append(f"ConnectionPoints NumPoints={e.get('NumPoints')} with {len(e.findall('Node'))} nodes")      # i18n: skip (XML diagnostics)
        if e.tag == "Connection":
            for side in ("From", "To"):
                ref, node = e.get(f"{side}ID"), e.get(f"{side}Node")
                if ref and node and ref in ids:
                    cp = ids[ref].find("ConnectionPoints")
                    n = len(cp.findall("Node")) if cp is not None else 0
                    if int(node) >= n:
                        issues.append(f"Connection {side}ID={ref} {side}Node={node}: the item has {n} nodes")      # i18n: skip (XML diagnostics)
        if e.tag in ("Equipment", "PipingComponent", "Nozzle", "PipingNetworkSystem", "ProcessInstrumentationFunction") and not e.get("ComponentClass"):
            issues.append(f"{e.tag} {e.get('ID')} without ComponentClass")      # i18n: skip (XML diagnostics)
    if root.tag != "PlantModel" or root.find("PlantInformation") is None:
        issues.append("not a Proteus PlantModel")      # i18n: skip (XML diagnostics)
    return issues
