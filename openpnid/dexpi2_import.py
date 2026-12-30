"""DEXPI 2.0.1 import (0.15.106) — a P&ID written in the XML of DEXPI 2.0 (root <Model>, the classes of
https://data.dexpi.org/models/2.0.1/, as AI-PID-Generator and other new tools write it) read into the same Proposal as a DEXPI 1.3
Proteus file: dexpi_import.apply() and connect_lines(), the page DEXPI and the command `openpnid dexpi --import` are the same.

What is read:
  equipment        the TaggedPlantItems (class from the DEXPI class name, TagName kept as the client tag, EquipmentDescription as
                   the name) and their nozzles (ProcessNozzle, InstrumentNozzle: SubTagName as the name)
  in-line objects  the Items of the piping segments: valves (the class from the body; a valve of an ActuatingSystem gets the letters
                   of its number — LV, FV, TV, PV, XV — and its FailAction as fail_position), check valves, safety valves, strainers,
                   steam traps, orifices, flow elements, tees and reducers; valve_type from the body (ball, gate, globe…)
  terminals        the off-page connectors that lead out of the plant (FlowIn… / FlowOut…, PipeConnectorDescription as the name); a
                   pair of connectors that reference each other (two sheets of the same file) joins the two halves into one line
  lines            the Pipes of the segments, as a graph of the nodes, traced through the valves as for DEXPI 1.3 (dexpi_import.
                   trace_lines); DN (NominalDiameterRepresentation: 3" -> DN80, DN50 -> 50), pipe class, fluid code, line number
                   (LineNumber kept as the client line number); flanges, line blinds and spec breaks are passed through
  instruments      the ProcessInstrumentationFunctions (category + functions -> class, as for DEXPI 1.3); the loops are said in
                   the notes with their measurement, controller and final element (the wiring is done in the PFD model)
Not read (said in the notes): graphics, signal lines as such, caps and plugs at the end of a vent or drain (the valve is imported,
not connected: mount it), the process data that DEXPI 2.0 does not carry in these files."""

from __future__ import annotations

import re
from pathlib import Path
from xml.etree import ElementTree as ET

from .db import TAG_RE
from .i18n import _

DEXPI2 = re.compile(r"dexpi\.org/models/(2\.\d+(?:\.\d+)?)/")
PASS_THROUGH = {"Flange", "LineBlind", "SpecBreak", "PipeCoupling", "Union", "PipeFitting", "WeldNeckFlange", "SpectacleBlind"}
END_CAPS = {"PipeCap", "PipePlug", "BlindFlange"}
VALVE_TYPE = {"BallValve": "ball", "GateValve": "gate", "GlobeValve": "globe", "ButterflyValve": "butterfly", "PlugValve": "plug",
              "NeedleValve": "needle", "DiaphragmValve": "diaphragm", "AngleGlobeValve": "globe", "AngleBallValve": "ball"}
PIPING_MORE = {"GlobeCheckValve": "CV", "SwingCheckValve": "CV", "CheckValve": "CV", "LiftCheckValve": "CV", "BallCheckValve": "CV",
               "SpringLoadedGlobeSafetyValve": "PSV", "SpringLoadedAngleGlobeSafetyValve": "PSV", "SafetyValveOrFitting": "PSV",
               "RuptureDisc": "PSE", "Strainer": "SR", "ConicalStrainer": "SR", "SteamTrap": "STR", "RestrictionOrifice": "RO",
               "FlowMeasuringElement": "FE", "VenturiTube": "FE", "OrificeFlowMeter": "FE", "ElectromagneticFlowMeter": "FT",
               "CoriolisFlowMeter": "FT", "TurbineFlowMeter": "FT", "SightGlass": "SG", "Hose": "FX", "PipeTee": "TEE", "PipeReducer": "RED",
               "OperatedValve": "XV", "DiaphragmValve": "HV"}
EQUIPMENT_MORE = {"TubularHeatExchanger": "HE", "PlateHeatExchanger": "HE", "ReciprocatingPump": "PU", "CentrifugalPump": "PU", "Tank": "TK",
                  "Vessel": "TK", "ProcessColumn": "COL", "Filter": "FLT", "CoolingTower": "CT", "Blower": "CP", "Agitator": "AG"}
FAIL = {"FailClose": "FC (fail close)", "FailOpen": "FO (fail open)", "FailLastPosition": "FL (fail last)", "FailLast": "FL (fail last)"}


def is_dexpi2(root) -> bool:
    return root.tag == "Model" and any(DEXPI2.search(i.get("source") or "") for i in root.findall("Import"))


def own_class(tag: str, dexpi_class: str, codes: set) -> str | None:
    """0.16.23: DEXPI has one class where OpenPnID has several (Tank: TK, RX…; FlowMeasuringElement: FE, FT, FI, FQ; PipeFitting: SMP, CAP, VB…).
    A 15P tag, as our own export writes it, says which with its letters — when they are a class of the catalog that is written
    with this very DEXPI class; None otherwise (another tool's file: the class of DEXPI decides)."""
    from .dexpi2_export import classes_of
    m = TAG_RE.match(tag or "")
    return m[3] if m and m[3] in codes and dexpi_class in classes_of(m[3]) else None


class Obj:
    """An <Object> of DEXPI 2.0: its class name (the part after the last '.' or '/'), id, Data (property -> text), Components
    (property -> [Obj]) and References (property -> [ids])."""
    __slots__ = ("type", "cls", "id", "data", "comps", "refs")

    def __init__(self, el, index: dict):
        self.type = el.get("type") or ""
        self.cls = re.split(r"[./]", self.type)[-1]
        self.id = el.get("id") or ""
        self.data, self.comps, self.refs = {}, {}, {}
        for c in el:
            prop = c.get("property") or ""
            if c.tag == "Data":
                s = c.find("String")
                r = c.find("DataReference")
                if s is not None:
                    self.data[prop] = (s.text or "").strip()
                elif r is not None:
                    self.data[prop] = (r.get("data") or "").rsplit(".", 1)[-1]
                else:                                    # a multi-language string, an aggregated value: its first text (not its Language)
                    lang = {id(x) for d in c.iter("Data") if d.get("property") == "Language" for x in d.iter("String")}
                    t = next((x.text for x in c.iter("String") if (x.text or "").strip() and id(x) not in lang), None)
                    if t is not None:
                        self.data[prop] = t.strip()
            elif c.tag == "Components":
                self.comps[prop] = [Obj(o, index) for o in c.findall("Object")]
            elif c.tag == "References":
                self.refs[prop] = [x.lstrip("#") for x in (c.get("objects") or "").split() if x]
        if self.id:
            index[self.id] = self

    def all(self, prop: str) -> list:
        return self.comps.get(prop, [])

    def ref(self, prop: str) -> str | None:
        return (self.refs.get(prop) or [None])[0]


def dn_of(text) -> int | None:
    """'3"' -> 80, 'DN50' -> 50, '50' -> 50 (a bare number is a DN), '1-1/2"' -> 40; None when it cannot be read."""
    t = str(text or "").strip().replace("”", '"')
    if not t:
        return None
    m = re.fullmatch(r"(?i)DN\s*(\d+)", t) or re.fullmatch(r"(\d+)", t)
    if m:
        return int(m[1])
    m = re.fullmatch(r"(?:(\d+)[- ])?(?:(\d+)/(\d+)|(\d+(?:\.\d+)?))\s*(?:\"|in|inch)?", t)
    if not m:
        return None
    inch = float(m[1] or 0) + (float(m[2]) / float(m[3]) if m[2] else float(m[4] or 0))
    table = {0.5: 15, 0.75: 20, 1: 25, 1.25: 32, 1.5: 40, 2: 50, 2.5: 65, 3: 80, 4: 100, 5: 125, 6: 150, 8: 200, 10: 250, 12: 300, 14: 350,
             16: 400, 18: 450, 20: 500, 24: 600}
    return table.get(inch)


def read_root(root, path: Path, catalog: dict):
    from .dexpi_import import Proposal, reverse_maps, trace_lines
    version = next((DEXPI2.search(i.get("source") or "")[1] for i in root.findall("Import") if DEXPI2.search(i.get("source") or "")), "2")
    index: dict = {}
    for o in root.findall("Object"):
        Obj(o, index)
    plant = next((o for o in index.values() if o.cls == "PlantModel"), None)
    if plant is None:
        raise ValueError(_("{file}: a DEXPI {version} file without a PlantModel").format(file=path.name, version=version))
    rev_eq, rev_pc = reverse_maps()
    rev_eq.update(EQUIPMENT_MORE)
    rev_pc.update(PIPING_MORE)
    instruments = set(catalog.get("instrument_codes", {}))
    plain_codes = set(catalog.get("codes", {}))
    p = Proposal(source=str(path), drawing=re.sub(r"^M_(?=\d)", "", root.get("name") or "").replace("_", " "))
    p.dexpi_version = version
    owner, node_of = {}, {}                              # element id -> (kind, record, nozzle record); PipingNode id -> (element id, index)

    def nodes(o: Obj, eid: str) -> int:
        ns = o.all("Nodes")
        for i, n in enumerate(ns, start=1):
            node_of[n.id] = (eid, i)
        return len(ns)

    # --- equipment and nozzles
    for e in plant.all("TaggedPlantItems"):
        tag = e.data.get("TagName") or e.id
        cls = own_class(tag, e.cls, plain_codes) or rev_eq.get(e.cls)
        if not cls:
            cls = "PK"
            p.notes.append(_("{tag}: DEXPI class {cls} has no OpenPnID class — imported as PK (package); change the class after the import").format(tag=tag, cls=e.cls))
        desc = (e.data.get("EquipmentDescription") or "").split(";")[0].strip()[:60]
        rec = {"id": e.id, "dexpi_class": e.cls, "class": cls, "tag": tag, "name": desc or f"{tag} {e.cls}",
               "service": None, "attrs": {}, "nozzles": []}
        for i, nz in enumerate(e.all("Nozzles"), start=1):
            name = re.sub(r"[^A-Za-z0-9_]", "", nz.data.get("SubTagName") or "") or f"N{i}"
            if any(n["name"] == name for n in rec["nozzles"]):
                name = f"N{i}"
            nrec = {"id": nz.id, "name": name, "dn": None, "role": None, "direction": None,
                    "description": _("instrument connection") if nz.cls == "InstrumentNozzle" else None}
            rec["nozzles"].append(nrec)
            owner[nz.id] = ("nozzle", rec, nrec)
            nodes(nz, nz.id)
        other = [k for k in e.comps if k != "Nozzles"]
        if other:
            p.notes.append(_("{tag}: {what} of the equipment not read").format(tag=tag, what=", ".join(sorted(other))))
        p.equipment.append(rec)
        owner[e.id] = ("equipment", rec, None)
    # --- actuating systems: the operated valves, their letters and fail action
    actuated = {}                                        # valve id -> (number, fail action)
    for a in plant.all("ActuatingSystems"):
        number = a.data.get("ActuatingSystemNumber") or ""
        fail = next((c.data.get("FailAction") for c in a.all("ControlledActuator") if c.data.get("FailAction")), None)
        for r in a.all("OperatedValveReference"):
            if r.ref("Valve"):
                actuated[r.ref("Valve")] = (number, fail)
    # --- piping: components, connectors, pipes
    lines_info, pipes, pairs = {}, [], []
    n_term = 0
    caps = 0
    for sy in plant.all("PipingNetworkSystems"):
        sys_info = {"dn": dn_of(sy.data.get("NominalDiameterRepresentation")), "service": sy.data.get("FluidCode"),
                    "pipe_class": sy.data.get("PipingClassCode"), "number": sy.data.get("LineNumber"), "fluid": None}
        for seg in sy.all("Segments"):
            info = {"dn": dn_of(seg.data.get("NominalDiameterRepresentation")) or sys_info["dn"],
                    "service": seg.data.get("FluidCode") or sys_info["service"], "pipe_class": seg.data.get("PipingClassCode") or sys_info["pipe_class"],
                    "number": sys_info["number"], "fluid": None}
            for it in seg.all("Items"):
                if it.id in owner:
                    continue
                n = nodes(it, it.id)
                if "PipeOffPageConnector" in it.cls:
                    n_term += 1
                    name = it.data.get("PipeConnectorDescription") or it.data.get("PipeConnectorNumber") or it.id
                    rec = {"id": it.id, "code": f"BL-DX{n_term}", "known": False, "name": _("off-page {name} (DEXPI import)").format(name=name),
                           "direction": "in" if it.cls.startswith("FlowIn") else "out"}
                    for cr in it.all("ConnectorReference"):
                        if cr.ref("ReferencedConnector"):
                            pairs.append((it.id, cr.ref("ReferencedConnector")))
                    p.terminals.append(rec)
                    owner[it.id] = ("terminal", rec, None)
                    continue
                own = own_class(it.data.get("PipingComponentNumber") or it.data.get("PositionNumber"), it.cls, plain_codes | instruments)
                if not own and (it.cls in PASS_THROUGH or (it.cls in END_CAPS and n >= 2)):
                    owner[it.id] = ("through", None, None)
                    continue
                if it.cls in END_CAPS and not own:
                    owner[it.id] = ("passive", None, None)
                    caps += 1
                    continue
                number, fail = actuated.get(it.id, (None, None))
                cls = own or rev_pc.get(it.cls)
                tag = it.data.get("PipingComponentNumber") or it.data.get("PositionNumber") or it.data.get("PipingComponentName") or ""
                attrs = {}
                if number:
                    m15 = TAG_RE.match(number)                # 0.15.135: a 15P tag (our own export): its letters
                    letters = m15[3] if m15 else re.match(r"[A-Za-z]+", number)
                    letters = letters if isinstance(letters, str) else (letters[0].upper() if letters else "")
                    cls = letters if letters in ("XV", "TV", "PV", "LV", "FV", "PCV") else "XV"
                    tag = number
                    if fail in FAIL:
                        attrs["fail_position"] = (FAIL[fail], None)
                if it.cls in VALVE_TYPE and cls in ("HV", "XV", "TV", "PV", "LV", "FV"):
                    vt = VALVE_TYPE[it.cls]
                    if cls != "HV" and vt in ("gate", "plug", "needle"):
                        vt = None                         # not among the bodies of an actuated valve in the catalog
                    if vt:
                        attrs["valve_type"] = (vt, None)
                if not cls:
                    cls = "HV"
                    p.notes.append(_("{tag}: DEXPI class {cls} has no OpenPnID class — imported as HV (manual valve); change the class after the import")
                                   .format(tag=tag or it.id, cls=it.cls))
                label = tag or f"{it.cls} {sys_info['number'] or ''}".strip()
                rec = {"id": it.id, "dexpi_class": it.cls, "class": cls, "tag": tag, "name": label, "attrs": attrs, "flow_in": 1, "nodes": n}
                p.inline.append(rec)
                owner[it.id] = ("fitting" if cls in ("TEE", "RED") else "inline", rec, None)
            for c in seg.all("Connections"):
                if c.cls == "Pipe" or c.refs.get("SourceItem") or c.refs.get("SourceNode"):
                    pipes.append((c, info))
            lines_info[seg.id] = info
    # --- the graph of the ends (as dexpi_import.read): a valve one node, a tee / reducer one node per connection point, a nozzle, an
    # off-page connector one node; flanges, line blinds, spec breaks passed through; a pair of off-page connectors joined
    adj: dict = {}

    def gnode(eid, idx):
        k_ = owner.get(eid, ("?",))[0]
        if k_ == "inline":
            return ("V", eid, 0)
        if k_ == "fitting":
            return ("F", eid, idx or 1)
        return ({"nozzle": "N", "terminal": "T", "passive": "P", "equipment": "E", "through": "S"}.get(k_, "?"), eid, 0)

    def end(c: Obj, side: str):
        nid = c.ref(f"{side}Node")
        if nid in node_of:
            return node_of[nid]
        item = c.ref(f"{side}Item")
        return (item, 1) if item else None

    def link(a_, b_, info):
        adj.setdefault(a_, []).append((b_, info))
        adj.setdefault(b_, []).append((a_, info))

    free = 0
    for c, info in pipes:
        a, b = end(c, "Source"), end(c, "Target")
        if not a and not b:
            continue
        if not a or not b:                               # open to the atmosphere, a drain hub, a hose: a battery limit of its own
            free += 1
            n_term += 1
            oid = f"open:{c.id}"
            rec = {"id": oid, "code": f"BL-DX{n_term}", "known": False, "direction": "in" if not a else "out",
                   "name": _("open end of {line} (DEXPI import)").format(line=info.get("number") or c.id)}
            p.terminals.append(rec)
            owner[oid] = ("terminal", rec, None)
            if not a:
                a = (oid, 1)
            else:
                b = (oid, 1)
        ga, gb = gnode(*a), gnode(*b)
        link(ga, gb, info)
        k_a, k_b = owner.get(a[0]), owner.get(b[0])
        if k_a and k_a[0] == "nozzle" and not k_a[2].get("direction"):
            k_a[2]["direction"] = "out"                  # a pipe leaves it
        if k_b and k_b[0] == "nozzle" and not k_b[2].get("direction"):
            k_b[2]["direction"] = "in"
        if k_b and k_b[0] == "fitting" and not k_b[1].get("_in"):
            k_b[1]["flow_in"], k_b[1]["_in"] = b[1], True
        for k_ in (k_a, k_b):                            # the DN of a nozzle: the one of the line that reaches it
            if k_ and k_[0] == "nozzle" and not k_[2].get("dn") and info.get("dn"):
                k_[2]["dn"] = info["dn"]
    joined = 0
    for x, y in pairs:                                   # two halves of one line on two sheets: one path through both connectors
        if x in owner and y in owner and owner[x][0] == owner[y][0] == "terminal":
            gx, gy = gnode(x, 1), gnode(y, 1)
            if gx in adj and gy in adj and not any(n_ == gy for n_, _i in adj[gx]):
                link(gx, gy, adj[gx][0][1])
            owner[x], owner[y] = ("through", owner[x][1], None), ("through", owner[y][1], None)
            joined += 1
    changed = True
    while changed:                                       # pass-through nodes with two neighbours: their neighbours joined directly
        changed = False
        for n_ in [k for k in adj if k[0] == "S" or (k[0] == "T" and owner.get(k[1], ("",))[0] == "through")]:
            nb = adj.get(n_, [])
            if len(nb) == 2 and nb[0][0] != n_ and nb[1][0] != n_:
                (a_, ia), (b_, ib) = nb
                adj[a_] = [(b_ if q == n_ else q, i) for q, i in adj[a_]]
                adj[b_] = [(a_ if q == n_ else q, i) for q, i in adj[b_]]
                del adj[n_]
                changed = True
    for n_ in [k for k in adj if k[0] == "S" or (k[0] == "T" and owner.get(k[1], ("",))[0] == "through")]:
        if adj[n_]:
            p.notes.append(_("{id}: a fitting or connector at a branch or an open end — the line is not imported through it").format(id=n_[1]))
        owner[n_[1]] = ("passive", None, None)
        new_key = ("P", n_[1], 0)
        for q, _i in adj[n_]:
            adj[q] = [(new_key if r == n_ else r, i) for r, i in adj[q]]
        adj[new_key] = adj.pop(n_)
    paired = {x for pr in pairs for x in pr}
    p.terminals = [t for t in p.terminals if t["id"] not in paired or owner.get(t["id"], ("",))[0] == "terminal"]
    for t in p.terminals:                                # what a connector's line gives: out of the plant / into it
        t.setdefault("direction", "in")
    trace_lines(p, adj, owner, set(catalog.get("inline_classes", [])))
    if free:
        p.notes.append(_("{n} pipe(s) open at one end (a vent to the atmosphere, a drain to a funnel, a hose): each end is a battery limit of "
                         "its own (BL-DX…) — give it its service (VE, DR) or join it to the right terminal").format(n=free))
    if joined:
        p.notes.append(_("{n} pair(s) of off-page connectors between sheets of the file joined: each pair is one line").format(n=joined))
    if caps:
        p.notes.append(_("{n} cap(s), plug(s) or blind flange(s) at the end of a vent or drain: the valve before it is imported, not connected — mount it on its nozzle (mount)")
                       .format(n=caps))
    # --- instruments and loops
    pif_by_id = {}
    for f in plant.all("ProcessInstrumentationFunctions"):
        letters = ((f.data.get("ProcessInstrumentationFunctionCategory") or "") + (f.data.get("ProcessInstrumentationFunctions") or "")).upper()
        number = f.data.get("ProcessInstrumentationFunctionNumber") or f.id
        cls = None
        if letters in instruments:
            cls = letters
        elif len(letters) >= 2 and "C" in letters[1:]:
            cls = "LOOP"
        elif letters[:2] in instruments:
            cls = letters[:2]
        elif letters in plain_codes:
            cls = letters
        elif letters[:1] and letters.endswith("T") and (letters[:1] + "T") in instruments:
            cls = letters[:1] + "T"                      # AIT -> AT
        elif letters[:1] and (letters[:1] + "I") in instruments:
            cls = letters[:1] + "I"
        tag = number if re.match(r"[A-Za-z]", number) or TAG_RE.match(number) else f"{letters}-{number}"      # 0.15.135: a 15P tag as it is
        pif_by_id[f.id] = tag
        if not letters:                                  # an interlock (I-101): said, written in the control model by hand
            causes = []
            for sl in f.all("SignalConveyingFunctions"):
                src = index.get(sl.ref("Source") or "")
                if src is not None and src.id != f.id:
                    causes.append(src.data.get("ProcessSignalGeneratingFunctionNumber") or pif_by_id.get(src.id) or src.id)
            effects = [a.data.get("ActuatingFunctionNumber") or a.id for a in f.all("ActuatingFunctions")] or ["?"]
            p.notes.append(_("interlock {code}: {causes} → {effects} — write it in the control model (interlocks)").format(
                code=number, causes=", ".join(causes) or "?", effects=", ".join(effects)))
            continue
        if not cls:
            p.notes.append(_("instrument {letters} {number}: no OpenPnID class for these letters — not imported").format(letters=letters or "?", number=number))
            continue
        if TAG_RE.match(number) and any(i["tag"] == number for i in p.inline):
            continue                                     # 0.16.23: our own flow transmitter in the pipe: it is already there, as an in-line object
        p.instruments.append({"id": f.id, "class": cls, "letters": letters, "number": number, "tag": tag, "name": tag, "attrs": {}})
    for lp in plant.all("InstrumentationLoopFunctions"):
        members = [index[x] for x in lp.refs.get("ProcessInstrumentationFunctions", []) if x in index]
        final = []
        for m in members:
            for af in m.all("ActuatingFunctions"):
                for sid in af.refs.get("Systems", []):
                    if sid in index and index[sid].data.get("ActuatingSystemNumber"):
                        final.append(index[sid].data["ActuatingSystemNumber"])
        p.notes.append(_("loop {loop}: {members}{final} — wire it in the PFD model (pv and outputs of the LOOP object)").format(
            loop=lp.data.get("InstrumentationLoopFunctionNumber") or lp.id, members=", ".join(pif_by_id.get(m.id, m.id) for m in members),
            final=(" → " + ", ".join(final)) if final else ""))
    p._owner = owner                                     # noqa: SLF001 — used by apply()
    return p
