"""A complete example: a forced-recirculation evaporator for a sugar solution, built from nothing through the operations of OpenPnID.

    python3 examples/evaporator/build_evaporator.py <folder>       makes <folder>/evaporator (a new project 15P-EVAP) and builds it

The same steps a person does in the dashboard, or an AI through the operations, in the order of the chain:

    BFD        one cell, two units (20010 evaporation, 20020 condensation and vacuum), battery limits, streams
    PFD        three equipment with their tagged items: the feed tank and its pump; the evaporator — heater, vapour separator,
               recirculation pump, concentrate pump, steam valve and trap, extraction valve; the condenser, the condensate
               receiver, the liquid ring vacuum pump and the condensate pump; instruments mounted on their nozzles; three loops
    balance    one case, water and sugar, the flows and temperatures of the streams, the steam and cooling water used
    control    the states, the setpoints, the alarms, an interlock (the recirculation pump stops on very low level)
    piping     two pipe classes, the lines nozzle to nozzle with their in-line objects, DN and design conditions
    signals    every transmitter to a channel of the PLC, every motor to the motor control centre
    documents  the P&ID (two sheets, one per unit), the equipment, line, I/O and motor lists, the datasheets and the requests
               for quotation, the review of the design with two decisions

Values are an illustration, not a design: an engineer sizes a real plant. Run it again with every new version of OpenPnID: the
test tests/test_example_evaporator.py does, and the Check of the project has no error.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))
from openpnid import ops   # noqa: E402

ACTOR = "engineer"
CODE = "15P-EVAP"


def cli(root: Path, *args, cwd: Path | None = None) -> str:
    env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or root, env=env, capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise RuntimeError("openpnid " + " ".join(args) + "\n" + r.stdout + r.stderr)
    return r.stdout


class Builder:
    def __init__(self, root: Path):
        self.root = root
        self.tag: dict[str, str] = {}

    def do(self, name: str, params: dict) -> dict:
        r = ops.run(self.root, name, params, actor=ACTOR)
        if not r.get("ok"):
            raise RuntimeError(f"{name} {json.dumps(params, ensure_ascii=False)[:400]}\n{json.dumps(r.get('error'), ensure_ascii=False)[:1200]}")
        return r

    def item(self, key: str, equipment: int, cls: str, name: str, **extra) -> str:
        self.tag[key] = self.do("item_add", dict(extra, equipment=equipment, name=name, **{"class": cls}))["data"]["tag"]
        return self.tag[key]

    def nozzle(self, key: str, role: str, new: bool = False) -> str:
        """TAG:N… of the nozzle with that role (added when the item has none yet, or when new: a second inlet)."""
        tag = self.tag[key]
        comps = self.do("describe", {"tag": tag})["data"].get("components", [])
        for c in comps if not new else []:
            if c.get("role") == role and c.get("kind", "nozzle") == "nozzle":
                return f"{tag}:{c['name']}"
        r = self.do("component_add", {"item": tag, "role": role})
        return f"{tag}:{r['data']['component']}"

    def piping(self) -> dict:
        return json.loads((self.root / "03_schematics" / "pid" / "piping_model.json").read_text(encoding="utf-8"))

    def line(self, frm: str, to: str | None = None) -> str:
        for ln in self.piping()["lines"]:
            if ln.get("from") == frm and (to is None or ln.get("to") == to):
                return str(ln["number"])
        raise RuntimeError(f"no line {frm} -> {to}")

    def connect(self, frm: str, to: str, service: str, inline: tuple = (), **data) -> str:
        """A line from a nozzle (or a battery limit) to another, with its in-line objects in order and its data."""
        self.do("connect", {"from": frm, "to": to, "service": service})
        n = self.line(frm, to)
        for t in inline:
            self.do("inline_add", {"tag": self.tag[t], "line": n})
        if data:
            self.do("line_set", dict(data, line=n))
        return n


def build(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    cli(folder, "new", "evaporator", "--code", CODE, "--name", "Sugar evaporator", "--client", "Example", cwd=folder)
    root = folder / "evaporator"
    cli(root, "init")
    b = Builder(root)
    do, item, nz = b.do, b.item, b.nozzle

    # ---------------------------------------------------------------------------------------------- BFD
    do("units_add", {"cells": [{"code": "20", "name": "Evaporation"}],
                     "units": [{"cell": "20", "code": "010", "name": "Evaporator"}, {"cell": "20", "code": "020", "name": "Condensation and vacuum"}]})
    for code, name, kind, direction, extra in (
            ("BL-FEED", "Sugar solution", "process", "in", {"service": "PROD"}), ("BL-CONC", "Concentrate", "process", "out", {"service": "PROD"}),
            ("BL-COND", "Process condensate", "process", "out", {"service": "PROD"}), ("BL-VENT", "Vent", "process", "out", {"service": "PROD"})):
        do("battery_limit_add", dict(extra, code=code, name=name, kind=kind, direction=direction))
    for number, name, frm, to in (("1", "Sugar solution", "BL-FEED", "010"), ("2", "Concentrate", "010", "BL-CONC"),
                                  ("3", "Vapour", "010", "020"), ("4", "Condensate", "020", "BL-COND"), ("5", "Non-condensables", "020", "BL-VENT")):
        do("stream_set", {"level": "BFD", "number": number, "name": name, "kind": "process", "from": frm, "to": to})

    # ---------------------------------------------------------------------------------------------- PFD: equipment and items
    do("utility_add", {"code": "STEAM", "name": "Steam 3 bar(g)", "uom": "kg/h"})
    do("utility_add", {"code": "CW", "name": "Cooling water 25/35 °C", "uom": "m3/h"})
    feed = do("equipment_add", {"unit": "20010", "name": "Feed tank", "description": "Feed tank of the sugar solution with its feed pump"})["data"]["id"]
    evap = do("equipment_add", {"unit": "20010", "name": "Recirculation evaporator",
                                "description": "Forced-recirculation evaporator: steam heater, vapour separator, recirculation and concentrate pumps"})["data"]["id"]
    vac = do("equipment_add", {"unit": "20020", "name": "Condenser and vacuum",
                               "description": "Surface condenser, condensate receiver, liquid ring vacuum pump and condensate pump"})["data"]["id"]

    item("tk1", feed, "TK", "Feed tank", attrs={"volume_total": [5, "m3"]})
    item("lt1", feed, "LT", "Feed tank level")
    item("pu1", feed, "PU", "Feed pump", attrs={"pump_type": "centrifugal", "capacity": [2.5, "m3/h"], "head": [25, "m"]})
    item("mo1", feed, "MO", "Feed pump motor", drives=b.tag["pu1"], attrs={"power": [1.1, "kW"]})
    item("hv1", feed, "HV", "Feed tank outlet valve", attrs={"valve_type": "ball"})
    item("ft1", feed, "FT", "Feed flow")
    item("fv1", feed, "FV", "Feed flow valve", attrs={"fail_position": "FC", "valve_type": "globe"})

    item("he1", evap, "HE", "Evaporator heater", attrs={"exchanger_type": "shell & tube"})
    item("sep", evap, "SEP", "Vapour separator")
    item("pu2", evap, "PU", "Recirculation pump", attrs={"pump_type": "centrifugal", "capacity": [60, "m3/h"], "head": [12, "m"]})
    item("mo2", evap, "MO", "Recirculation pump motor", drives=b.tag["pu2"], attrs={"power": [5.5, "kW"]})
    item("pu3", evap, "PU", "Concentrate pump", attrs={"pump_type": "centrifugal", "capacity": [1, "m3/h"], "head": [30, "m"]})
    item("mo3", evap, "MO", "Concentrate pump motor", drives=b.tag["pu3"], attrs={"power": [1.1, "kW"]})
    item("lt2", evap, "LT", "Separator level")
    item("pt1", evap, "PT", "Separator pressure")
    item("tt1", evap, "TT", "Separator temperature")
    item("tv1", evap, "TV", "Steam valve", attrs={"fail_position": "FC", "valve_type": "globe"})
    item("str", evap, "STR", "Heater steam trap")
    item("lv1", evap, "LV", "Concentrate extraction valve", attrs={"fail_position": "FC", "valve_type": "globe"})
    item("cv1", evap, "CV", "Concentrate pump check valve")

    item("he2", vac, "HE", "Vacuum condenser", attrs={"exchanger_type": "shell & tube"})
    item("tk2", vac, "TK", "Condensate receiver", attrs={"volume_total": [0.5, "m3"]})
    item("lt3", vac, "LT", "Condensate receiver level")
    item("pt2", vac, "PT", "Vacuum pressure")
    item("pu4", vac, "PU", "Vacuum pump", attrs={"pump_type": "liquid ring"})
    item("mo4", vac, "MO", "Vacuum pump motor", drives=b.tag["pu4"], attrs={"power": [4, "kW"]})
    item("pv1", vac, "PV", "Vacuum air bleed valve", attrs={"fail_position": "FO", "valve_type": "globe"})
    item("pu5", vac, "PU", "Condensate pump", attrs={"pump_type": "centrifugal", "capacity": [1.5, "m3/h"], "head": [25, "m"]})
    item("mo5", vac, "MO", "Condensate pump motor", drives=b.tag["pu5"], attrs={"power": [0.75, "kW"]})
    item("cv2", vac, "CV", "Condensate pump check valve")

    for key, eq, name, pv, out in (("fic", feed, "Feed flow control", "ft1", "fv1"), ("tic", evap, "Separator temperature control", "tt1", "tv1"),
                                   ("lic", evap, "Separator level control", "lt2", "lv1"), ("pic", vac, "Vacuum control", "pt2", "pv1")):
        item(key, eq, "LOOP", name)
        do("loop_set", {"loop": b.tag[key], "pv": b.tag[pv], "outputs": [{"tag": b.tag[out]}]})
    names = {it["name"]: it["tag"] for e in do("equipment", {})["data"]["equipment"] for it in e["items"]}
    for key, name in (("fic", "Feed flow control"), ("tic", "Separator temperature control"), ("lic", "Separator level control"), ("pic", "Vacuum control")):
        b.tag[key] = names[name]                        # a loop takes the letters of its process variable: 20010LOOP001 -> 20010FIC001
    for inst, host in (("lt1", "tk1"), ("lt2", "sep"), ("pt1", "sep"), ("tt1", "sep"), ("lt3", "tk2"), ("pt2", "tk2")):
        do("mount_by_role", {"item": b.tag[inst], "host": b.tag[host]})

    # ---------------------------------------------------------------------------------------------- PFD streams, balance
    for number, name, fluid, frm, to in (("11", "Sugar solution to the feed tank", "Sugar solution", "BL-FEED", feed),
                                         ("12", "Feed to the evaporator", "Sugar solution", feed, evap),
                                         ("13", "Concentrate", "Sugar concentrate", evap, "BL-CONC"),
                                         ("14", "Vapour to the condenser", "Water vapour", evap, vac),
                                         ("15", "Process condensate", "Water", vac, "BL-COND"),
                                         ("16", "Non-condensables", "Air and water vapour", vac, "BL-VENT")):
        do("stream_set", {"level": "PFD", "number": number, "name": name, "fluid": fluid, "from": str(frm), "to": str(to)})
    do("cases_add", {"cases": [{"code": "NOM", "name": "Nominal"}]})
    do("substances_add", {"substances": [{"code": "WATER", "name": "Water"}, {"code": "SUGAR", "name": "Sucrose"}]})
    for k, (flow, temp, water, sugar, source) in {"11": (2000, 20, .85, .15, "BOD"), "12": (2000, 20, .85, .15, "calc"),
                                                  "13": (500, 65, .40, .60, "BOD"), "14": (1495, 65, 1, 0, "calc"),
                                                  "15": (1490, 40, 1, 0, "calc"), "16": (5, 40, 1, 0, "assumption")}.items():
        do("balance_set", {"stream": k, "case": "NOM", "values": {"mass_flow": flow, "temperature": temp},
                           "composition": {"WATER": water, "SUGAR": sugar}, "source": source})
    do("consumption_set", {"equipment": evap, "case": "NOM", "values": {"STEAM": 1650}, "source": "calc"})
    do("consumption_set", {"equipment": vac, "case": "NOM", "values": {"CW": 90}, "source": "calc"})

    # ---------------------------------------------------------------------------------------------- control
    do("states_add", {"states": [{"code": "STOP", "name": "Stopped"}, {"code": "RUN", "name": "Production"}, {"code": "CIP", "name": "Cleaning in place"}]})
    for eq in (feed, evap, vac):
        do("equipment_states_set", {"equipment": eq, "states": ["STOP", "RUN", "CIP"]})
    for key, value, uom in (("fic", 2.0, "m3/h"), ("tic", 65, "°C"), ("lic", 40, "%"), ("pic", 250, "mbar"),
                            ("pu1", 1, "ONOFF"), ("pu2", 1, "ONOFF"), ("pu3", 1, "ONOFF"), ("pu4", 1, "ONOFF"), ("pu5", 1, "ONOFF")):
        do("setpoint_set", {"tag": b.tag[key], "state": "RUN", "value": value, "uom": uom})
    for key, typ, value, uom in (("lt1", "L", 20, "%"), ("lt1", "LL", 10, "%"), ("lt1", "H", 85, "%"),
                                 ("lt2", "L", 25, "%"), ("lt2", "LL", 15, "%"), ("lt2", "H", 70, "%"),
                                 ("tt1", "H", 72, "°C"), ("tt1", "HH", 78, "°C"), ("pt2", "H", 350, "mbar"), ("pt2", "HH", 450, "mbar"),
                                 ("lt3", "H", 80, "%"), ("lt3", "L", 20, "%")):
        do("alarm_set", {"tag": b.tag[key], "state": "*", "type": typ, "value": value, "uom": uom})
    do("interlock_set", {"code": "IL-PU-RECIRC", "target": b.tag["pu2"], "kind": "interlock",
                         "groups": [[{"object": b.tag["lt2"], "kind": "alarm", "code": "LL", "not": True}]],
                         "description": "The recirculation pump stops on very low level in the vapour separator (it must not run dry)"})
    do("interlock_set", {"code": "IL-PU-FEED", "target": b.tag["pu1"], "kind": "interlock",
                         "groups": [[{"object": b.tag["lt1"], "kind": "alarm", "code": "LL", "not": True}]],
                         "description": "The feed pump stops on very low level in the feed tank"})

    # ---------------------------------------------------------------------------------------------- piping
    do("settings_set", {"values": {"lines": {"master_case": "NOM"}}})
    do("piping_setup", {"pipe_classes": ["A1", "B1"]})
    do("battery_limit_add", {"code": "BL-STM", "name": "Steam header 3 bar(g)", "kind": "utility", "direction": "in", "utility": "STEAM", "service": "LS"})
    do("battery_limit_add", {"code": "BL-SC", "name": "Steam condensate return", "kind": "utility", "direction": "out", "utility": "STEAM", "service": "SC"})
    do("battery_limit_add", {"code": "BL-CWS", "name": "Cooling water supply", "kind": "utility", "direction": "in", "utility": "CW", "service": "CWS"})
    do("battery_limit_add", {"code": "BL-CWR", "name": "Cooling water return", "kind": "utility", "direction": "out", "utility": "CW", "service": "CWR"})
    for number, name, frm, to in (("6", "Heating steam", "BL-STM", "010"), ("7", "Steam condensate", "010", "BL-SC"),
                                  ("8", "Cooling water supply", "BL-CWS", "020"), ("9", "Cooling water return", "020", "BL-CWR")):
        do("stream_set", {"level": "BFD", "number": number, "name": name, "kind": "utility", "from": frm, "to": to})
    prod = dict(pipe_class="A1", design_pressure=[6, "bar(g)"], design_temperature=[90, "°C"])
    vacl = dict(pipe_class="A1", design_pressure=[-1, "bar(g)"], design_temperature=[90, "°C"])
    stm = dict(pipe_class="B1", design_pressure=[6, "bar(g)"], design_temperature=[165, "°C"])
    cw = dict(pipe_class="A1", design_pressure=[6, "bar(g)"], design_temperature=[50, "°C"])
    b.connect("BL-FEED", nz("tk1", "inlet"), "PROD", dn=50, stream="11", **prod)
    b.connect(nz("tk1", "outlet"), nz("pu1", "suction"), "PROD", ("hv1",), dn=50, stream="12", **prod)
    b.connect(nz("pu1", "discharge"), nz("sep", "inlet", new=True), "PROD", ("ft1", "fv1"), dn=32, stream="12", **prod)    # the feed joins the loop
    b.connect(nz("he1", "tube_out"), nz("sep", "inlet"), "PROD", dn=150, **vacl)
    b.connect(nz("sep", "heavy_out"), nz("pu2", "suction"), "PROD", dn=150, **vacl)
    b.connect(nz("pu2", "discharge"), nz("he1", "tube_in"), "PROD", dn=125, **prod)
    b.connect(nz("sep", "light_out"), nz("pu3", "suction"), "PROD", dn=40, stream="13", **vacl)
    b.connect(nz("pu3", "discharge"), "BL-CONC", "PROD", ("cv1", "lv1"), dn=25, stream="13", **prod)
    b.connect(nz("sep", "gas_out"), nz("he2", "shell_in"), "PV", dn=150, stream="14", **vacl)
    b.connect(nz("he2", "shell_out"), nz("tk2", "inlet"), "PROD", dn=50, stream="15", **vacl)
    b.connect(nz("tk2", "outlet"), nz("pu5", "suction"), "PROD", dn=50, stream="15", **vacl)
    b.connect(nz("pu5", "discharge"), "BL-COND", "PROD", ("cv2",), dn=25, stream="15", **prod)
    b.connect(nz("tk2", "vent"), nz("pu4", "suction"), "PV", ("pv1",), dn=50, stream="16", **vacl)
    b.connect(nz("pu4", "discharge"), "BL-VENT", "PV", dn=50, stream="16", **prod)
    b.connect("BL-STM", nz("he1", "shell_in"), "LS", ("tv1",), dn=80, **stm)
    b.connect(nz("he1", "shell_out"), "BL-SC", "SC", ("str",), dn=40, **stm)
    b.connect("BL-CWS", nz("he2", "tube_in"), "CWS", dn=100, **cw)
    b.connect(nz("he2", "tube_out"), "BL-CWR", "CWR", dn=100, **cw)

    # ---------------------------------------------------------------------------------------------- signals
    do("battery_limit_add", {"code": "PLC-01", "name": "Evaporator PLC", "kind": "control", "direction": "bidir"})
    do("battery_limit_add", {"code": "MCC-01", "name": "Motor control centre", "kind": "electrical", "direction": "out"})
    for i, key in enumerate(("lt1", "ft1", "lt2", "pt1", "tt1", "lt3", "pt2"), 1):
        do("connect", {"from": f"{b.tag[key]}:SG1", "to": f"PLC-01:AI{i:02d}", "service": "4-20mA"})
    for i, key in enumerate(("mo1", "mo2", "mo3", "mo4", "mo5"), 1):
        do("connect", {"from": f"{b.tag[key]}:EL1", "to": f"MCC-01:F{i:02d}", "service": "400V 3ph"})

    # ---------------------------------------------------------------------------------------------- documents
    # two sheets: the feed tank with the evaporator (unit 20010, A2), the condenser and the vacuum (unit 20020)
    do("sheets_edit", {"moves": [{"equipment": evap, "to": "pid-20010"}],
                       "sheets": [{"sheet": "pid-20010", "format": "A2", "title": "20010 Feed and evaporator"}]})
    do("generate", {"what": "both"})
    lay_out(root)                                     # as a person does in draw.io: the objects where they read well, then Generate again
    do("generate", {"what": "pid"})
    # the review of the design: two decisions of the engineer (an AI may propose them; a person takes them)
    findings = do("review", {})["data"]["findings"]

    def decide(tag: str, words: str, what: str, text: str = "") -> None:
        f = next((f for f in findings if f.get("tag") == tag and words in (f.get("message") or f.get("title") or "")), None)
        if f is not None:
            do("review_decide", {"key": f["key"], "what": what, **({"text": text} if text else {})})
    decide(b.tag["pu2"], "strainer", "accept", "a sugar concentrate would plug a strainer: the pump is cleaned in place (CIP)")
    decide(b.tag["str"], "steam trap", "confirm")
    for args in (["tags", "--ods"], ["lines", "--ods"], ["io", "--ods"], ["motors", "--ods"], ["nozzles", "--ods"], ["streams", "--ods"],
                 ["utilities", "--detail", "--ods"], ["interlocks", "--ods"], ["datasheets"], ["rfq", "--all"]):
        cli(root, *args)
    return root


LAYOUT = {   # cell id of the P&ID (the tags of a new project are always the same) -> (x, y) of its top left corner on its sheet, px
    # sheet 1 (A2): feed tank and pump on the left, the separator with its recirculation loop in the middle, the concentrate on the right
    "b:pid-20010:BL-FEED": (110, 640), "o:20010TK001": (300, 560), "o:20010LT001": (240, 520), "o:20010HV001": (420, 750),
    "dg:o:20010MO001": (520, 690), "o:20010FT001": (690, 735), "o:20010FV001": (780, 720), "o:20010FIC001": (790, 600),
    "o:20010SEP001": (1150, 420), "o:20010PT001": (1180, 340), "o:20010TT001": (1215, 340), "o:20010LT002": (1250, 340),
    "o:20010TIC002": (930, 560), "o:20010LIC003": (1560, 600),
    "dg:o:20010MO002": (1150, 780), "o:20010HE001": (900, 640), "o:20010TV001": (760, 900), "o:20010STR001": (1050, 960),
    "dg:o:20010MO003": (1450, 690), "o:20010CV001": (1650, 735), "o:20010LV001": (1760, 720),
    "b:pid-20010:BL-STM": (110, 900), "b:pid-20010:BL-SC": (2180, 960), "b:pid-20010:BL-CONC": (2180, 740), "x:0009:to": (2180, 420),
    # sheet 2 (A3): the vapour from the left, down into the condenser; the cooling water straight through it, supply on the left and
    # return on the right, above the process lines (the order of the nozzles leaves no other way without a crossing); below, the
    # receiver with the vacuum pump on its vent and the condensate pump at the bottom
    "x:0009:from": (110, 150), "o:20020HE001": (330, 230), "b:pid-20020:BL-CWS": (110, 233), "b:pid-20020:BL-CWR": (1500, 233),
    "o:20020TK001": (560, 410), "o:20020LT001": (480, 497), "o:20020PT001": (670, 430), "o:20020PIC001": (670, 300),
    "o:20020PV001": (760, 385), "dg:o:20020MO001": (900, 388), "b:pid-20020:BL-VENT": (1500, 401),
    "dg:o:20020MO002": (800, 600), "o:20020CV001": (1000, 613), "b:pid-20020:BL-COND": (1500, 613)}


def lay_out(root: Path) -> None:
    from xml.etree import ElementTree as ET
    f = next((root / "03_schematics" / "pid").glob("*-PID-001.drawio"))
    tree = ET.parse(f)
    for e in tree.getroot().iter():
        if e.get("id") in LAYOUT:
            c = e if e.tag == "mxCell" else e.find("mxCell")
            g = c.find("mxGeometry") if c is not None else None
            if g is not None:
                x, y = LAYOUT[e.get("id")]
                if e.get("id").startswith(("b:", "x:")):           # a connector is as large as its text: the place is that of a 72 x 24 one
                    w, h = float(g.get("width")), float(g.get("height"))
                    x, y = (x + 72 - w if x > 1000 else x), y + 12 - h / 2
                g.set("x", str(x))
                g.set("y", str(y))
    tree.write(f, encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    print(build(Path(sys.argv[1]).resolve()))
