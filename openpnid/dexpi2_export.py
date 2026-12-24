"""DEXPI 2.0.1 export (0.15.135) — the project as P&IDs in the XML of DEXPI 2.0 (root <Model>, the classes of
https://data.dexpi.org/models/2.0.1/), the format the new tools write and read (AI-PID-Generator, pyDEXPI 2…). The DEXPI 1.3
export (dexpi.py, Proteus 4.1.1) stays as it is: the two are written side by side, `openpnid dexpi --format 2.0`.

The same sheets and the same choice of objects as the 1.3 export (DexpiExporter: items, classes from dexpi_map.json, pages):
  TaggedPlantItems      every tagged item that is not in-line and not an instrument: Plant/ProcessEquipment.<class>, TagName (the
                        15P tag), EquipmentDescription (the name), its nozzles (ProcessNozzle, SubTagName, one PipingNode)
  PipingNetworkSystems  every active line on the sheet: FluidCode (service), LineNumber (the 4-digit number), NominalDiameter-
                        Representation (DN…), PipingClassCode; one segment: its in-line objects as Items (Plant/Piping.<class>,
                        PipingComponentNumber = the tag, the nodes they have) and the Pipes from end to end in flow order; an end on
                        a battery limit or on another sheet is an off-page connector (FlowIn… / FlowOut…, PipeConnectorDescription);
                        a tee or a reducer is an Item of the first line that reaches it, the other lines end on its nodes
  ActuatingSystems      every actuated valve (XV, FV, TV, PV, LV): ActuatingSystemNumber (its tag), ControlledActuator with the
                        FailAction from fail_position, OperatedValveReference to the valve
  ProcessInstrumentationFunctions  every instrument and loop bubble: category (first letter), functions (the other letters),
                        number (the 15P tag); a transmitter or an element has a ProcessSignalGeneratingFunction; a controller has an
                        ActuatingFunction for each valve it drives
  InstrumentationLoopFunctions     every loop: its number, the measurement and the controller it collects
Not written (said in the help): positions and graphics, signal lines, interlocks, the taps of a line, the OpenPnID data with no
DEXPI property (attributes with units, roles, same-as: the 1.3 export carries them in its own attribute set).
"""

from __future__ import annotations

import re
from pathlib import Path
from xml.etree import ElementTree as ET

from .db import TAG_RE
from .dexpi import DexpiExporter, _id
from .i18n import _

BASE = "https://data.dexpi.org/models/2.0.1/"
FAIL = {"FC": "FailClose", "FO": "FailOpen", "FL": "FailLastPosition"}
VALVE_BODY = {"ball": "BallValve", "globe": "GlobeValve", "butterfly": "ButterflyValve", "gate": "GateValve", "plug": "PlugValve",
              "needle": "NeedleValve", "diaphragm": "DiaphragmValve"}


def _data(parent, prop: str, value) -> None:
    if value in (None, ""):
        return
    d = ET.SubElement(parent, "Data", property=prop)
    ET.SubElement(d, "String").text = str(value)


def _ref(parent, prop: str, *ids) -> None:
    ids = [i for i in ids if i]
    if ids:
        ET.SubElement(parent, "References", objects=" ".join("#" + i for i in ids), property=prop)


def _obj(parent, typ: str, oid: str | None = None) -> ET.Element:
    el = ET.SubElement(parent, "Object", type=typ)
    if oid:
        el.set("id", oid)
    return el


def _comps(parent, prop: str) -> ET.Element:
    return ET.SubElement(parent, "Components", property=prop)


def _nodes(el: ET.Element, oid: str, n: int) -> list[str]:
    """n PipingNodes of an item: their ids, in order (node 1 is the inlet)."""
    c = _comps(el, "Nodes")
    ids = [f"PipingNode_{oid}_{k}" for k in range(1, n + 1)]
    for i in ids:
        _obj(c, "Plant/Piping.PipingNode", i)
    return ids


class Dexpi2Exporter(DexpiExporter):
    """The 1.3 exporter's reading of the project, written as DEXPI 2.0.1."""

    def body_class(self, it: dict) -> str:
        """An actuated valve in DEXPI 2.0 is its body (globe, ball…) with an ActuatingSystem; the others as in dexpi_map.json."""
        entry = self.map["piping"].get(it["class_code"]) or {}
        if entry.get("actuated") or it["class_code"] in ("XV", "FV", "TV", "PV", "LV"):
            vt = str(it["attrs"].get("valve_type", ("",))[0] or "").lower()
            return next((cls for word, cls in VALVE_BODY.items() if word in vt), "OperatedValve")
        return self.dexpi_class(it)

    def build(self, page: str | None = None) -> ET.Element:
        db = self.db
        items = [it for it in self.items() if page is None or it["page"] == page]
        by_sid = {it["id"]: it for it in items}
        p = self.project
        name = (self.plan.drawing_no(page) if page else f"{p['code']}-PLANT")
        model = ET.Element("Model", name=re.sub(r"[^A-Za-z0-9_]+", "_", name), uri=f"urn:openpnid:{re.sub(r'[^A-Za-z0-9_.-]+', '-', p['code'])}:{re.sub(r'[^A-Za-z0-9_.-]+', '-', name)}")
        ET.SubElement(model, "Import", prefix="Core", source=BASE + "Core.xml")
        ET.SubElement(model, "Import", prefix="Plant", source=BASE + "Plant.xml")
        em = _obj(model, "Core/EngineeringModel")
        pm = _obj(_comps(em, "ConceptualModel"), "Plant/PlantModel", "PlantModel")
        self.nozzle_node = {}                         # (sid, nozzle name) -> (nozzle id, node id)
        self.item_nodes = {}                          # sid of an in-line object / fitting -> (item id, [node ids])
        tagged = _comps(pm, "TaggedPlantItems")
        for it in items:
            if it["kind"] != "equipment":
                continue
            cls = self.dexpi_class(it)
            eid = _id(cls, it["tag15p"])
            el = _obj(tagged, f"Plant/ProcessEquipment.{cls}", eid)
            _data(el, "EquipmentDescription", it["name"])
            _data(el, "TagName", it["tag15p"])
            noz = db.rows("SELECT name FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' ORDER BY id", (it["id"],))
            if noz:
                cn = _comps(el, "Nozzles")
                for co in noz:
                    nid = _id("ProcessNozzle", it["tag15p"], co["name"])
                    nz = _obj(cn, "Plant/ProcessEquipment.ProcessNozzle", nid)
                    _data(nz, "SubTagName", co["name"])
                    self.nozzle_node[(it["id"], co["name"])] = (nid, _nodes(nz, nid, 1)[0])
        systems = _comps(pm, "PipingNetworkSystems")
        self._lines(systems, by_sid, page)
        self._actuating(pm, items)
        self._instruments(pm, items, by_sid)
        for c in list(pm):                            # an empty section is left out
            if c.tag == "Components" and not len(c):
                pm.remove(c)
        return model

    # ------------------------------------------------------------------ piping
    def _item(self, seg_items, it: dict, dn) -> tuple[str, list[str]]:
        if it["id"] in self.item_nodes:
            return self.item_nodes[it["id"]]
        cls = self.body_class(it)
        oid = _id(cls, it["tag15p"])
        el = _obj(seg_items, f"Plant/Piping.{cls}", oid)
        _data(el, "PipingComponentNumber", it["tag15p"])
        _data(el, "PipingComponentName", it["name"])
        n = {"TEE": 3, "CAP": 1}.get(it["class_code"], 2)
        self.item_nodes[it["id"]] = (oid, _nodes(el, oid, n))
        return self.item_nodes[it["id"]]

    def _lines(self, systems, by_sid, page):
        db = self.db
        on_sheet = set(by_sid)
        fittings = set(db.catalog.get("functional_classes", []))
        lines = db.rows("SELECT l.id, l.number, l.service, l.dn, l.pipe_class, l.from_sub_equipment_id AS fs, l.from_nozzle AS fn, l.from_terminal_id AS ft, "
                        "l.to_sub_equipment_id AS ts, l.to_nozzle AS tn, l.to_terminal_id AS tt, l.from_equipment_id AS fe, l.to_equipment_id AS te "
                        "FROM line l WHERE l.status = 'active' ORDER BY l.number")
        for ln in lines:
            inline = [r["sub_equipment_id"] for r in db.rows("SELECT sub_equipment_id FROM line_inline WHERE line_id = ? ORDER BY sort", (ln["id"],))]
            if not ({x for x in [ln["fs"], ln["ts"]] + inline if x} & on_sheet):
                continue
            num = f"{ln['number']:04d}"
            sy = _obj(systems, "Plant/Piping.PipingNetworkSystem", _id("PipingNetworkSystem", num))
            _data(sy, "FluidCode", ln["service"])
            _data(sy, "LineNumber", num)
            _data(sy, "NominalDiameterRepresentation", f"DN{ln['dn']}" if ln["dn"] else None)
            _data(sy, "PipingClassCode", ln["pipe_class"])
            seg = _obj(_comps(sy, "Segments"), "Plant/Piping.PipingNetworkSegment", _id("Segment", num))
            conns = _comps(seg, "Connections")
            seg_items = _comps(seg, "Items")

            def end(side):
                sid, noz, term, eqp = (ln["fs"], ln["fn"], ln["ft"], ln["fe"]) if side == "from" else (ln["ts"], ln["tn"], ln["tt"], ln["te"])
                if sid in on_sheet:
                    it = by_sid[sid]
                    if it["class_code"] in fittings or it["kind"] == "piping":      # a tee / a reducer: the node of its nozzle N<k>
                        oid, nids = self._item(seg_items, it, ln["dn"])
                        k = int(re.sub(r"\D", "", noz or "1") or 1)
                        return oid, nids[min(max(k, 1), len(nids)) - 1]
                    if (sid, noz) in self.nozzle_node:
                        return self.nozzle_node[(sid, noz)]
                text = ""
                if term:
                    t = db.rows("SELECT code, name FROM terminal WHERE id = ?", (term,))
                    text = f"{t[0]['code']} {t[0]['name'] or ''}".strip() if t else ""
                elif sid:
                    o = db.rows("SELECT tag15p FROM v_tag WHERE sub_equipment_id = ?", (sid,))
                    text = (o[0]["tag15p"] + (f":{noz}" if noz else "")) if o else ""
                elif eqp:
                    text = f"#{eqp}"
                cls = "FlowInPipeOffPageConnector" if side == "from" else "FlowOutPipeOffPageConnector"
                oid = _id(cls, num, side)
                el = _obj(seg_items, f"Plant/Piping.{cls}", oid)
                _data(el, "PipeConnectorDescription", text or _("open end"))
                return oid, _nodes(el, oid, 1)[0]

            chain = [end("from")]
            for sid in inline:
                if sid in by_sid:
                    oid, nids = self._item(seg_items, by_sid[sid], ln["dn"])
                    chain.append((oid, nids[0], nids[-1] if len(nids) > 1 else nids[0]))
            chain.append(end("to"))
            for i in range(len(chain) - 1):
                a, b = chain[i], chain[i + 1]
                pipe = _obj(conns, "Plant/Piping.Pipe", _id("Pipe", num, i + 1))
                _ref(pipe, "SourceItem", a[0])
                _ref(pipe, "SourceNode", a[2] if len(a) > 2 else a[1])
                _ref(pipe, "TargetItem", b[0])
                _ref(pipe, "TargetNode", b[1])
            if not len(seg_items):
                seg.remove(seg_items)

    # ------------------------------------------------------------- control
    def _actuating(self, pm, items):
        self.actuating = {}                            # sid of a valve -> ActuatingSystem id
        sec = _comps(pm, "ActuatingSystems")
        for it in items:
            if it["id"] not in self.item_nodes:
                continue
            entry = self.map["piping"].get(it["class_code"]) or {}
            if not (entry.get("actuated") or it["class_code"] in ("XV", "FV", "TV", "PV", "LV")):
                continue
            aid = _id("ActuatingSystem", it["tag15p"])
            el = _obj(sec, "Plant/Instrumentation.ActuatingSystem", aid)
            _data(el, "ActuatingSystemNumber", it["tag15p"])
            act = _obj(_comps(el, "ControlledActuator"), "Plant/Instrumentation.ControlledActuator", _id("ControlledActuator", it["tag15p"]))
            fail = str(it["attrs"].get("fail_position", ("",))[0] or "")[:2].upper()
            if fail in FAIL:
                d = ET.SubElement(act, "Data", property="FailAction")
                ET.SubElement(d, "DataReference", data=f"Plant/Enumerations.FailActionClassification.{FAIL[fail]}")
            ref = _obj(_comps(el, "OperatedValveReference"), "Plant/Instrumentation.OperatedValveReference", _id("OperatedValveReference", it["tag15p"]))
            _ref(ref, "Valve", self.item_nodes[it["id"]][0])
            self.actuating[it["id"]] = aid

    def _instruments(self, pm, items, by_sid):
        db = self.db
        sec = _comps(pm, "ProcessInstrumentationFunctions")
        pif = {}
        outputs = {}
        for lp in db.rows("SELECT id, controller_id, pv_id FROM control_loop"):
            outputs[lp["controller_id"]] = [r["sub_equipment_id"] for r in db.rows("SELECT sub_equipment_id FROM loop_output WHERE loop_id = ? ORDER BY range_low", (lp["id"],))]
        for it in items:
            if it["kind"] != "instrument":
                continue
            m = TAG_RE.match(it["tag15p"])
            letters = m[3] if m else it["class_code"]
            fid = _id("ProcessInstrumentationFunction", it["tag15p"])
            pif[it["id"]] = fid
            el = _obj(sec, "Plant/Instrumentation.ProcessInstrumentationFunction", fid)
            acts = [self.actuating[s] for s in outputs.get(it["id"], []) if s in self.actuating]
            if acts:
                ca = _comps(el, "ActuatingFunctions")
                for s in outputs[it["id"]]:
                    if s in self.actuating:
                        af = _obj(ca, "Plant/Instrumentation.ActuatingFunction", _id("ActuatingFunction", by_sid[s]["tag15p"]))
                        _data(af, "ActuatingFunctionNumber", by_sid[s]["tag15p"])
                        _ref(af, "Systems", self.actuating[s])
            _data(el, "ProcessInstrumentationFunctionCategory", letters[:1])
            _data(el, "ProcessInstrumentationFunctionNumber", it["tag15p"])
            _data(el, "ProcessInstrumentationFunctions", letters[1:])
            if letters[-1:] in ("T", "E"):
                g = _obj(_comps(el, "ProcessSignalGeneratingFunctions"), "Plant/Instrumentation.ProcessSignalGeneratingFunction",
                         _id("ProcessSignalGeneratingFunction", it["tag15p"]))
                _data(g, "ProcessSignalGeneratingFunctionNumber", it["tag15p"])
        loops = _comps(pm, "InstrumentationLoopFunctions")
        for lp in db.rows("SELECT id, controller_id, pv_id FROM control_loop ORDER BY id"):
            if lp["controller_id"] not in pif:
                continue
            ctl = by_sid[lp["controller_id"]]
            el = _obj(loops, "Plant/Instrumentation.InstrumentationLoopFunction", _id("InstrumentationLoopFunction", ctl["tag15p"]))
            _data(el, "InstrumentationLoopFunctionNumber", ctl["tag15p"])
            _ref(el, "ProcessInstrumentationFunctions", *[pif[s] for s in (lp["pv_id"], lp["controller_id"]) if s in pif])

    # ------------------------------------------------------------------ write
    def write(self, folder: Path, plant: bool = False) -> list[Path]:
        folder.mkdir(parents=True, exist_ok=True)
        code = self.project["code"]
        out = []
        targets = [(None, f"{code}-PLANT")] if plant else [(pid, self.plan.drawing_no(pid)) for pid, _n in self.pages()]
        for pid, name in targets:
            tree = ET.ElementTree(self.build(pid))
            ET.indent(tree)
            path = folder / (re.sub(r"[^A-Za-z0-9_.-]+", "_", name) + ".dexpi2.xml")
            tree.write(path, encoding="UTF-8", xml_declaration=True)
            out.append(path)
        return out


def check(root: ET.Element) -> list[str]:
    """Structural checks of a DEXPI 2.0 file (no XSD here): the root and its imports, unique ids, every reference resolves, every
    Pipe has its two ends."""
    issues = []
    if root.tag != "Model" or not any((i.get("source") or "").startswith(BASE) for i in root.findall("Import")):
        issues.append("not a DEXPI 2.0.1 Model")      # i18n: skip (XML diagnostics)
    ids = {}
    for e in root.iter("Object"):
        i = e.get("id")
        if i:
            if i in ids:
                issues.append(f"duplicate id {i}")      # i18n: skip (XML diagnostics)
            ids[i] = e
    for r in root.iter("References"):
        for x in (r.get("objects") or "").split():
            if x.lstrip("#") not in ids:
                issues.append(f"References {r.get('property')}: {x} does not resolve")      # i18n: skip (XML diagnostics)
    for e in root.iter("Object"):
        if e.get("type") == "Plant/Piping.Pipe":
            props = {r.get("property") for r in e.findall("References")}
            for need in ("SourceItem", "SourceNode", "TargetItem", "TargetNode"):
                if need not in props:
                    issues.append(f"Pipe {e.get('id')} without {need}")      # i18n: skip (XML diagnostics)
    return issues
