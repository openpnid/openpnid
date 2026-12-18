"""DEXPI import (0.12.2) — a DEXPI P&ID in Proteus XML (from Comos, SmartPlant, AVEVA, P&ID Toolbox, pyDEXPI… or an OpenPnID
export) read into a *proposal* for the model files; nothing is written until it is applied. The same "the file proposes,
the model confirms" step as the lines drawn in the P&ID.

  read(path)            -> Proposal: equipment (class mapped back through dexpi_map.json, the DEXPI tag kept as the client
                           tag, nozzles), in-line objects (valves, tees, reducers, strainers…), instruments (letters of the
                           bubble -> class), lines (piping segments merged across valves, split at tees / reducers; an
                           off-page connector becomes a battery limit), notes on what is not taken
  apply(db, proposal, unit, name)
                        -> writes pfd_model.json (one equipment per DEXPI equipment, one "piping and instruments" equipment
                           for the in-line objects and the bubbles, in the given unit), bfd_model.json (the battery limits),
                           loads the PFD to give the tags, then writes the lines into piping_model.json on the new tags.

An OpenPnID export comes back with its own classes, names, attributes and services (attribute set OpenPnIDAttributes).
What is not imported (and listed in the notes): graphics, loops and actuating systems as such (the bubbles are imported,
the loop wiring is redone in the PFD / control model), process data of the DEXPI attribute sets except DN and pipe class.
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

from .db import PKG_DIR, ProjectDB
from .i18n import _

MAP_FILE = PKG_DIR / "dexpi_map.json"


def _attrs(el, set_name: str | None = None) -> dict:
    out = {}
    for ga in el.findall("GenericAttributes"):
        if set_name and ga.get("Set") != set_name:
            continue
        for g in ga.findall("GenericAttribute"):
            if g.get("Value") is not None and g.get("Name") not in out:
                out[g.get("Name")] = (g.get("Value"), g.get("Units"))
    return out


def _val(d: dict, *names):
    for n in names:
        if n in d and d[n][0] not in (None, ""):
            return d[n][0]
    return None


@dataclass
class Proposal:
    source: str
    drawing: str = ""
    equipment: list = field(default_factory=list)      # [{id, dexpi_class, class, name, tag, attrs, nozzles: [{id, name, dn}]}]
    inline: list = field(default_factory=list)         # [{id, dexpi_class, class, name, tag, nodes}]
    instruments: list = field(default_factory=list)    # [{id, class, name, letters, number}]
    terminals: list = field(default_factory=list)      # [{id, code, name, direction}]
    lines: list = field(default_factory=list)          # [{from: (kind, id, node), to: (...), inline: [ids], dn, service, pipe_class, number}]
    notes: list = field(default_factory=list)

    def summary(self) -> dict:
        return {"equipment": len(self.equipment), "inline": len(self.inline), "instruments": len(self.instruments),
                "terminals": len(self.terminals), "lines": len(self.lines), "notes": len(self.notes)}


def reverse_maps() -> tuple[dict, dict]:
    """DEXPI class name -> OpenPnID class, for equipment and for piping components (dexpi_map.json read backwards, and the usual
    names of other tools)."""
    mp = json.loads(MAP_FILE.read_text(encoding="utf-8"))
    rev_eq, rev_pc = {}, {}
    for code, e in mp["equipment"].items():
        rev_eq.setdefault(e["class"], code)
        for c in (e.get("variants") or {}).values():
            rev_eq.setdefault(c, code)
    for code, e in mp["piping"].items():
        rev_pc.setdefault(e["class"], code)
        for c in (e.get("variants") or {}).values():
            rev_pc.setdefault(c, code)
    rev_eq.update({"Vessel": "TK", "PressureVessel": "TK", "ProcessColumn": "TK", "SpiralHeatExchanger": "HE", "Blower": "CP", "AxialFan": "FN",
                   "CentrifugalCompressor": "CP", "RotaryPump": "PU", "ReciprocatingPump": "PU", "Pump": "PU", "Motor": "MO", "DirectCurrentMotor": "MO"})
    rev_pc.update({"GlobeValve": "HV", "GateValve": "HV", "ButterflyValve": "HV", "PlugValve": "HV", "NeedleValve": "HV", "StraightwayValve": "HV",
                   "AngleValve": "HV", "AngleGlobeValve": "HV", "AngleBallValve": "HV", "SwingCheckValve": "CV", "GlobeCheckValve": "CV",
                   "SafetyValveOrFitting": "PSV", "SpringLoadedAngleGlobeSafetyValve": "PSV", "ConicalStrainer": "SR"})
    return rev_eq, rev_pc


def read(path: Path, catalog: dict) -> Proposal:
    """A DEXPI file -> Proposal. Proteus XML (DEXPI 1.3, root PlantModel) is read here; DEXPI 2.0.1 (root Model, 0.15.106) by
    dexpi2_import, into the same Proposal."""
    root = ET.parse(path).getroot()
    from . import dexpi2_import as d2
    if d2.is_dexpi2(root):
        return d2.read_root(root, path, catalog)
    if root.tag != "PlantModel":
        raise ValueError(_("{file}: not a DEXPI file (root element {tag}, expected PlantModel — DEXPI 1.3 Proteus — or Model — DEXPI 2.0)")
                         .format(file=path.name, tag=root.tag))
    rev_eq, rev_pc = reverse_maps()
    instruments = set(catalog.get("instrument_codes", {}))
    plain_codes = set(catalog.get("codes", {}))
    p = Proposal(source=str(path))
    shapes = root.find("ShapeCatalogue")
    if shapes is not None:                              # symbol definitions, not plant items
        root.remove(shapes)
    md = root.find("MetaData")
    if md is not None:
        p.drawing = _val(_attrs(md), "DrawingNameAssignmentClass", "DrawingNumberAssignmentClass") or ""
    dr = root.find("Drawing")
    if not p.drawing and dr is not None:
        p.drawing = dr.get("Name") or ""
    owner = {}                                          # nozzle / component id -> (kind, owner record)
    # --- equipment
    for e in root.findall("Equipment"):
        dcls = e.get("ComponentClass") or "Equipment"
        da, oa = _attrs(e, "DexpiAttributes"), _attrs(e, "OpenPnIDAttributes")
        cls = _val(oa, "OpenPnIDClass") or rev_eq.get(dcls)
        tag = _val(da, "TagNameAssignmentClass") or e.get("ID")
        if not cls:
            cls = "PK"
            p.notes.append(_("{tag}: DEXPI class {cls} has no OpenPnID class — imported as PK (package); change the class after the import").format(tag=tag, cls=dcls))
        rec = {"id": e.get("ID"), "dexpi_class": dcls, "class": cls, "tag": tag, "name": _val(oa, "OpenPnIDName") or f"{tag} {dcls}",
               "service": _val(oa, "OpenPnIDService"), "attrs": {k[len("OpenPnIDAttr."):]: v for k, v in oa.items() if k.startswith("OpenPnIDAttr.")},
               "nozzles": []}
        for i, nz in enumerate(e.iter("Nozzle"), start=1):
            na, no = _attrs(nz, "DexpiAttributes"), _attrs(nz, "OpenPnIDAttributes")
            dn = None
            for node in nz.findall("ConnectionPoints/Node"):
                dn = dn or _val(_attrs(node), "NominalDiameterNumericalValueRepresentationAssignmentClass")
            name = re.sub(r"[^A-Za-z0-9_]", "", _val(na, "SubTagNameAssignmentClass") or "") or f"N{i}"
            if any(n["name"] == name for n in rec["nozzles"]):
                name = f"N{i}"
            nrec = {"id": nz.get("ID"), "name": name, "dn": dn, "role": _val(no, "OpenPnIDRole"), "direction": _val(no, "OpenPnIDDirection"),
                    "description": _val(no, "OpenPnIDService")}
            rec["nozzles"].append(nrec)
            owner[nz.get("ID")] = ("nozzle", rec, nrec)
        p.equipment.append(rec)
        owner[e.get("ID")] = ("equipment", rec, None)
    # --- in-line components and off-page connectors, from the piping segments
    for pc in root.iter("PipingComponent"):
        dcls = pc.get("ComponentClass") or "PipingComponent"
        da, oa = _attrs(pc, "DexpiAttributes"), _attrs(pc, "OpenPnIDAttributes")
        cls = _val(oa, "OpenPnIDClass") or rev_pc.get(dcls)
        tag = _val(da, "PipingComponentNumberAssignmentClass", "TagNameAssignmentClass") or pc.get("ID")
        if not cls:
            if dcls in ("BlindFlange", "Flange", "PipeFitting", "PipeCoupling", "Union"):
                owner[pc.get("ID")] = ("passive", None, None)       # flanges and fittings are not items in OpenPnID
                continue
            cls = "HV"
            p.notes.append(_("{tag}: DEXPI class {cls} has no OpenPnID class — imported as HV (manual valve); change the class after the import").format(tag=tag, cls=dcls))
        cp = pc.find("ConnectionPoints")
        rec = {"id": pc.get("ID"), "dexpi_class": dcls, "class": cls, "tag": tag, "name": _val(oa, "OpenPnIDName") or f"{tag} {dcls}",
               "attrs": {k[len("OpenPnIDAttr."):]: v for k, v in oa.items() if k.startswith("OpenPnIDAttr.")},
               "flow_in": int(cp.get("FlowIn") or 1) if cp is not None else 1, "nodes": len(cp.findall("Node")) - 1 if cp is not None else 2}
        p.inline.append(rec)
        owner[pc.get("ID")] = ("fitting" if cls in ("TEE", "RED") else "inline", rec, None)
    for n_opc, opc in enumerate(root.iter("PipeOffPageConnector"), start=1):
        oa = _attrs(opc, "OpenPnIDAttributes")
        name = _val(oa, "OpenPnIDOtherEnd") or opc.get("ID")
        known = _val(oa, "OpenPnIDTerminal") == "yes" and re.fullmatch(r"BL-[A-Z0-9_-]+", name or "")
        code = name if known else f"BL-DX{n_opc}"        # an OpenPnID battery limit keeps its code; others made unique at apply()
        rec = {"id": opc.get("ID"), "code": code, "known": bool(known), "name": _("off-page {name} (DEXPI import)").format(name=name),
               "direction": "in" if "FlowIn" in (opc.get("ComponentClass") or "") else "out"}
        p.terminals.append(rec)
        owner[opc.get("ID")] = ("terminal", rec, None)
    # --- instruments
    for f in root.findall("ProcessInstrumentationFunction"):
        da, oa = _attrs(f, "DexpiAttributes"), _attrs(f, "OpenPnIDAttributes")
        letters = ((_val(da, "ProcessInstrumentationFunctionCategoryAssignmentClass") or "") + (_val(da, "ProcessInstrumentationFunctionsAssignmentClass") or "")).upper()
        number = _val(da, "ProcessInstrumentationFunctionNumberAssignmentClass") or f.get("ID")
        cls = _val(oa, "OpenPnIDClass")
        if not cls:
            if letters in instruments:
                cls = letters
            elif len(letters) >= 2 and "C" in letters[1:]:
                cls = "LOOP"
            elif letters[:2] in instruments:
                cls = letters[:2]
            elif letters in plain_codes:                # HS hand switch and the like
                cls = letters
            elif letters[:1] and (letters[:1] + "I") in instruments:
                cls = letters[:1] + "I"
        if not cls:
            p.notes.append(_("instrument {letters} {number}: no OpenPnID class for these letters — not imported").format(letters=letters or "?", number=number))
            continue
        p.instruments.append({"id": f.get("ID"), "class": cls, "letters": letters, "number": number,
                              "name": _val(oa, "OpenPnIDName") or f"{letters} {number}".strip(), "attrs": {k[len("OpenPnIDAttr."):]: v for k, v in oa.items() if k.startswith("OpenPnIDAttr.")}})
    if root.findall("InstrumentationLoopFunction") or root.findall("ActuatingSystem"):
        p.notes.append(_("{n} loop(s) and {m} actuating system(s) read: the bubbles are imported, the loop wiring (pv, outputs) is to redo in the PFD model")
                       .format(n=len(root.findall("InstrumentationLoopFunction")), m=len(root.findall("ActuatingSystem"))))
    # --- lines. DEXPI: a segment runs from its FromID / FromNode through the components inside it to its ToID / ToNode; a component
    # that is the ToID and lies inside the segment is passed through (the segment ends at its ToNode). Graph of the ends: a valve
    # is one node (in-line), a tee / reducer one node per connection point (each is an end of an OpenPnID line), a nozzle and an
    # off-page connector one node each; the OpenPnID lines are the paths between two non-valve nodes through valves.
    inline_ok = set(catalog.get("inline_classes", []))
    adj = {}

    def gnode(eid, node):
        k_ = owner.get(eid, ("?",))[0]
        if k_ == "inline":
            return ("V", eid, 0)
        if k_ == "fitting":
            return ("F", eid, node or 1)
        return ({"nozzle": "N", "terminal": "T", "passive": "P", "equipment": "E"}.get(k_, "?"), eid, 0)

    def link(a_, b_, info):
        adj.setdefault(a_, []).append((b_, info))
        adj.setdefault(b_, []).append((a_, info))

    for sy in root.iter("PipingNetworkSystem"):
        sa, so = _attrs(sy), _attrs(sy, "OpenPnIDAttributes")
        for seg in sy.findall("PipingNetworkSegment"):
            ga = _attrs(seg)
            c = seg.find("Connection")
            info = {"dn": _val(ga, "NominalDiameterNumericalValueRepresentationAssignmentClass") or _val(sa, "NominalDiameterNumericalValueRepresentationAssignmentClass"),
                    "service": _val(ga, "FluidCodeAssignmentClass") or _val(sa, "FluidCodeAssignmentClass"),
                    "pipe_class": _val(ga, "PipingClassCodeAssignmentClass") or _val(sa, "PipingClassCodeAssignmentClass"),
                    "number": _val(sa, "LineNumberAssignmentClass"), "fluid": _val(so, "OpenPnIDFluid")}
            if c is None or not c.get("FromID") or not c.get("ToID"):
                end_ = (c.get("FromID") or c.get("ToID")) if c is not None else seg.get("ID")
                p.notes.append(_("a piping segment with a free end ({end}) — not imported as a line").format(end=end_))
                continue
            fid, fnode, tid, tnode = c.get("FromID"), int(c.get("FromNode") or 1), c.get("ToID"), int(c.get("ToNode") or 1)
            cur = gnode(fid, fnode)
            for comp in [x.get("ID") for x in seg if x.tag == "PipingComponent"]:
                if comp == fid:
                    continue
                if comp == tid:
                    k_ = owner.get(comp, ("?",))
                    if k_[0] == "fitting":                 # passed through: enter at its inlet (or the other run node), end at ToNode
                        fin = k_[1].get("flow_in") or 1
                        entry = fin if fin != tnode else (2 if tnode != 2 else 1)
                        link(cur, gnode(comp, entry), info)
                        cur = None
                    break
                nxt = gnode(comp, 1)
                link(cur, nxt, info)
                cur = nxt
            if cur is not None:
                link(cur, gnode(tid, tnode), info)

    trace_lines(p, adj, owner, inline_ok)
    p._owner = owner                                     # noqa: SLF001 — used by apply()
    return p


def trace_lines(p: Proposal, adj: dict, owner: dict, inline_ok: set) -> None:
    """The OpenPnID lines of a graph of ends (see read): the paths between two nodes that are not valves, through valves. Shared by the
    readers of DEXPI 1.3 and 2.0."""
    def role(n):
        if n[0] == "F":
            return "in" if n[2] == (owner[n[1]][1].get("flow_in") or 1) else "out"
        if n[0] == "T":
            return "out" if owner[n[1]][1]["direction"] == "in" else "in"
        if n[0] == "N":
            d = owner[n[1]][2].get("direction")
            return {"out": "out", "in": "in"}.get(d)
        return None

    seen = set()
    for start in sorted(adj, key=str):
        if start[0] == "V" or start in seen:
            continue
        for first, info in adj[start]:
            path, prev, cur_ = [start], start, first
            infos = [info]
            while cur_[0] == "V" and cur_ not in path:
                path.append(cur_)
                nxt = [(n_, i_) for n_, i_ in adj[cur_] if n_ != prev]
                if len(nxt) != 1:
                    break
                prev, (cur_, i2) = cur_, nxt[0]
                infos.append(i2)
            path.append(cur_)
            key = frozenset(map(str, (path[0], path[-1]))) | frozenset(str(x) for x in path[1:-1])
            if key in seen or cur_[0] == "V":
                if cur_[0] == "V" and key not in seen:
                    seen.add(key)
                    p.notes.append(_("line {frm} -> {to}: it ends at a valve — not imported as a line").format(frm=path[0][1], to=cur_[1]))
                continue
            seen.add(key)
            a_, b_ = path[0], path[-1]
            bad = [x for x in (a_, b_) if x[0] in ("P", "E", "?")]
            if bad:
                what = {"P": _("a flange / fitting that OpenPnID does not model"), "E": _("an equipment without a nozzle"), "?": _("an unknown element")}
                p.notes.append(_("line {frm} -> {to}: an end is {what} — not imported as a line").format(frm=a_[1], to=b_[1], what=what[bad[0][0]]))
                continue
            valves = [x[1] for x in path[1:-1]]
            if role(a_) == "in" or role(b_) == "out":
                a_, b_, valves = b_, a_, list(reversed(valves))
            odd = [owner[v][1] for v in valves if owner[v][1]["class"] not in inline_ok]
            if odd:
                p.notes.append(_("line {frm} -> {to}: {tag} ({cls}) sits in the pipe, but it is not an in-line class in OpenPnID (connect it at a nozzle) — line not imported")
                               .format(frm=a_[1], to=b_[1], tag=odd[0]["tag"], cls=odd[0]["class"]))
                continue
            kept = list(valves)
            merged = {k: next((x[k] for x in infos if x.get(k)), None) for k in ("dn", "service", "pipe_class", "number", "fluid")}
            p.lines.append({"from": (a_[1], a_[2]), "to": (b_[1], b_[2]), "comps": kept, **merged})


def _end_ref(p: Proposal, ref, names: dict) -> str | None:
    """A DEXPI end (element id, node) -> 'TAG:N1' / terminal code, through `names` (DEXPI id -> new tag)."""
    k = p._owner.get(ref[0])
    if not k:
        return None
    if k[0] == "nozzle":
        tag = names.get(k[1]["id"])
        return f"{tag}:{k[2]['name']}" if tag else None
    if k[0] == "terminal":
        return k[1]["code"]
    if k[0] == "fitting":
        tag = names.get(k[1]["id"])
        if not tag:
            return None
        node = ref[1]
        fin = k[1].get("flow_in") or 1
        order = [fin] + [n for n in range(1, (k[1].get("nodes") or 3) + 1) if n != fin]
        return f"{tag}:N{order.index(node) + 1 if node in order else node}"
    return None


def apply(db: ProjectDB, p: Proposal, unit: str, name: str | None = None) -> dict:
    """Write the proposal into the model files (see the module doc). Returns {files, tags, lines, warnings}."""
    from . import blueprint as bpm
    if not re.fullmatch(r"\d{5}", str(unit or "")):
        raise ValueError(_("the unit is cell + unit, five digits (30050)"))
    if not db.rows("SELECT 1 FROM unit u JOIN cell c ON c.id = u.cell_id WHERE c.code || u.code = ?", (unit,)):
        raise KeyError(_("unit {unit} is not in the BFD model: add it there first").format(unit=unit))
    pfd_path = db.model_path("pfd")
    pfd = json.loads(pfd_path.read_text(encoding="utf-8")) if pfd_path.exists() else {"level": "PFD"}      # 0.15.106: a new project too
    eqs = pfd.setdefault("equipment", [])
    base = (name or p.drawing or Path(p.source).stem).strip()
    files, warnings = [], []
    created = []                                       # (dexpi id, equipment name, class, item name)

    def item(rec, cls, nozzles=None):
        it = {"class": cls, "name": rec["name"], "tag_client": rec.get("tag") or ""}
        if rec.get("service"):
            it["service"] = rec["service"]
        if rec.get("attrs"):
            it["attrs"] = {k: ([float(v[0]), v[1]] if v[1] and re.fullmatch(r"-?\d+(\.\d+)?", str(v[0])) else v[0]) for k, v in rec["attrs"].items()}
        if nozzles:
            it["components"] = [{"name": n["name"], "kind": "nozzle", **({"role": n["role"]} if n.get("role") else {}),
                                 "direction": n.get("direction") or "bidir", **({"description": n["description"]} if n.get("description") else {}),
                                 **({"attrs": {"size": [float(n["dn"]), "DN"]}} if n.get("dn") and str(n["dn"]).replace(".", "", 1).isdigit() else {})} for n in nozzles]
        return it

    for ln in p.lines:                                   # a nozzle without a direction gets the one its line gives
        for ref, d in ((ln["from"], "out"), (ln["to"], "in")):
            k_ = p._owner.get(ref[0])
            if k_ and k_[0] == "nozzle" and not k_[2].get("direction"):
                k_[2]["direction"] = d
    used_names = {(e.get("name"), str(e.get("unit"))) for e in eqs}
    for rec in p.equipment:
        ename = rec["name"]
        while (ename, unit) in used_names:
            ename += " (DEXPI)"
        used_names.add((ename, unit))
        eqs.append({"name": ename, "unit": unit, "description": _("imported from DEXPI {file}").format(file=Path(p.source).name),
                    "sub": [item(rec, rec["class"], rec["nozzles"])], "origin": {"dexpi": Path(p.source).name, "dexpi_id": rec["id"]}})
        created.append((rec["id"], ename, rec["class"], rec["name"]))
    if p.inline or p.instruments:
        pname = _("{name} — piping and instruments").format(name=base)
        while (pname, unit) in used_names:
            pname += " (DEXPI)"
        subs, seen = [], set()
        for rec in p.inline + p.instruments:
            nm = rec["name"]
            while (rec["class"], nm) in seen:
                nm += " (2)"
            seen.add((rec["class"], nm))
            rec["name"] = nm
            it = item(rec, rec["class"])
            if rec["class"] in ("TEE", "RED"):
                it["components"] = [{"name": f"N{i}", "kind": "nozzle", "direction": "in" if i == 1 else "out"} for i in range(1, (3 if rec["class"] == "TEE" else 2) + 1)]
            subs.append(it)
            created.append((rec["id"], pname, rec["class"], nm))
        eqs.append({"name": pname, "unit": unit, "description": _("in-line objects and instruments imported from DEXPI {file}").format(file=Path(p.source).name),
                    "sub": subs, "origin": {"dexpi": Path(p.source).name}})
    bpm._save(pfd_path, pfd)
    files.append(str(pfd_path.relative_to(db.root).as_posix()))
    if p.terminals and p.lines:
        bfd_path = db.model_path("bfd")
        bfd = json.loads(bfd_path.read_text(encoding="utf-8")) if bfd_path.exists() else {"level": "BFD"}
        have = {t.get("code") for t in bfd.get("terminals", [])}
        needed = {r for ln in p.lines for r in (ln["from"][0], ln["to"][0])}
        k = 1
        for t in p.terminals:
            if t["id"] in needed and t.get("known") and t["code"] in have:
                continue                                 # the battery limit exists in this project
            if t["id"] in needed:
                while f"BL-DX{k}" in have:
                    k += 1
                t["code"] = f"BL-DX{k}"
                bfd.setdefault("terminals", []).append({"code": t["code"], "name": t["name"], "kind": "process", "direction": t["direction"]})
                have.add(t["code"])
        bpm._save(bfd_path, bfd)
        files.append(str(bfd_path.relative_to(db.root).as_posix()))
    return {"files": files, "created": created, "warnings": warnings}


def connect_lines(db: ProjectDB, p: Proposal, created: list) -> dict:
    """After the BFD and PFD Load: the lines of the proposal on the new tags, into piping_model.json."""
    names = {}
    for did, ename, cls, iname in created:
        t = db.scalar("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
                      "WHERE e.name = ? AND se.class_code = ? AND se.name = ? AND se.status = 'active'", (ename, cls, iname))
        if t:
            names[did] = t
    path = db.model_path("piping")
    piping = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"level": "PIPING"}
    n, warnings = 0, []
    from .blueprint import styles_services
    known_svc = {x["code"] for x in styles_services()} | {x.get("code") for x in piping.get("services", [])}
    known_cls = {r["code"] for r in db.rows("SELECT code FROM pipe_class")}
    for ln in p.lines:
        a, b = _end_ref(p, ln["from"], names), _end_ref(p, ln["to"], names)
        if not a or not b:
            warnings.append(_("line {frm} -> {to}: an end has no tag (the PFD Load failed?) — not written").format(frm=ln["from"][0], to=ln["to"][0]))
            continue
        rec = {"from": a, "to": b}
        inl = [names[c] for c in ln["comps"] if c in names]
        if inl:
            rec["inline"] = inl
        notes = []
        if ln.get("service"):
            if ln["service"] in known_svc:
                rec["service"] = ln["service"]
            else:
                notes.append(_("fluid code {code}").format(code=ln["service"]))
        if ln.get("pipe_class"):
            if ln["pipe_class"] in known_cls:
                rec["pipe_class"] = ln["pipe_class"]
            else:
                notes.append(_("piping class {code}").format(code=ln["pipe_class"]))
        if ln.get("fluid"):
            rec["fluid"] = ln["fluid"]
        if ln.get("dn") and str(ln["dn"]).replace(".", "", 1).isdigit():
            rec["dn"] = int(float(ln["dn"]))
        if ln.get("number"):
            rec["line_client"] = ln["number"]
        rec["note"] = _("imported from DEXPI {file}").format(file=Path(p.source).name) + (" — " + ", ".join(notes) if notes else "")      # unknown codes kept as text
        piping.setdefault("lines", []).append(rec)
        n += 1
    from . import blueprint as bpm
    if n:
        piping.setdefault("level", "PIPING")
        bpm._save(path, piping)
    return {"lines": n, "warnings": warnings, "file": str(path.relative_to(db.root).as_posix()) if n else None}
