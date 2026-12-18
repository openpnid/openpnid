"""The drying demo (15P-DRY) on two P&ID sheets, built through the operations — the source of the demo PDF and of its reading key
(tools/export_reading_key.py), and of tests/test_reading_key.py. Not a command of the program.

    python3 tools/demo_drying.py <folder>          makes <folder>/demo (a new project), builds it, generates the P&ID

Sheet 1: the feed tank (level transmitter with its alarms, temperature transmitter), the feed pump with its motor, a suction valve, a
check valve, a flow transmitter and a flow control valve that fails closed, the flow loop. Sheet 2: the dryer, a pressure
transmitter and the product outlet. The pump line crosses from sheet 1 to sheet 2 (a pair of off-page connectors)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from openpnid import ops   # noqa: E402


def cli(root: Path, *args, cwd: Path | None = None) -> str:
    env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or root, env=env, capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise RuntimeError(" ".join(args) + "\n" + r.stdout + r.stderr)
    return r.stdout


def do(root: Path, name: str, params: dict) -> dict:
    r = ops.run(root, name, params, actor="engineer")
    if not r["ok"]:
        raise RuntimeError(json.dumps(r, ensure_ascii=False)[:1500])
    return r


def build(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    cli(folder, "new", "demo", "--code", "15P-DRY", "--name", "Drying demo", "--client", "Demo client", cwd=folder)
    root = folder / "demo"
    cli(root, "init")
    do(root, "units_add", {"cells": [{"code": "30", "name": "Process"}], "units": [{"cell": "30", "code": "010", "name": "Drying"}]})
    feed = do(root, "equipment_add", {"unit": "30010", "name": "Feed"})["data"]["id"]
    dry = do(root, "equipment_add", {"unit": "30010", "name": "Dryer"})["data"]["id"]
    tag = {}
    for key, eq, cls, name, attrs in (("tk", feed, "TK", "Feed tank", {}), ("pu", feed, "PU", "Feed pump", {"pump_type": "centrifugal"}),
                                      ("hv", feed, "HV", "Pump suction valve", {"valve_type": "ball"}), ("cv", feed, "CV", "Pump check valve", {}),
                                      ("ft", feed, "FT", "Feed flow", {}), ("fv", feed, "FV", "Feed flow valve", {"fail_position": "FC"}),
                                      ("lt", feed, "LT", "Feed tank level", {}), ("tt", feed, "TT", "Feed tank temperature", {}),
                                      ("dy", dry, "DY", "Dryer", {}), ("pt", dry, "PT", "Dryer pressure", {})):
        tag[key] = do(root, "item_add", {"equipment": eq, "class": cls, "name": name, "attrs": attrs})["data"]["tag"]
    tag["mo"] = do(root, "item_add", {"equipment": feed, "class": "MO", "name": "Feed pump motor", "drives": tag["pu"]})["data"]["tag"]
    do(root, "piping_setup", {"pipe_classes": ["A1"]})
    for bl, name, d in (("BL-FEED", "Wet feed", "in"), ("BL-PROD", "Dry product", "out")):
        do(root, "battery_limit_add", {"code": bl, "name": name, "kind": "process", "direction": d, "service": "PROD"})
    do(root, "connect", {"from": "BL-FEED", "to": f"{tag['tk']}:N1", "service": "PROD"})
    do(root, "connect", {"from": f"{tag['tk']}:N2", "to": tag["hv"], "service": "PROD"})
    do(root, "connect", {"from": tag["hv"], "to": f"{tag['pu']}:N1"})
    for x in ("cv", "ft"):
        do(root, "connect", {"from": f"{tag['pu']}:N2" if x == "cv" else tag["cv"], "to": tag[x], "service": "PROD"})
    do(root, "connect", {"from": tag["ft"], "to": tag["fv"]})
    dy = do(root, "describe", {"tag": tag["dy"]})["data"]
    comps = {c.get("role"): c.get("name") for c in dy.get("components", [])}
    do(root, "connect", {"from": tag["fv"], "to": f"{tag['dy']}:{comps.get('inlet', 'N1')}"})
    do(root, "connect", {"from": f"{tag['dy']}:{comps.get('outlet', 'N2')}", "to": "BL-PROD", "service": "PROD"})
    for item, host in (("lt", "tk"), ("tt", "tk"), ("pt", "dy")):
        do(root, "mount_by_role", {"item": tag[item], "host": tag[host]})
    pp = root / "03_schematics/pid/piping_model.json"
    piping = json.loads(pp.read_text(encoding="utf-8"))
    for ln in piping["lines"]:
        ln.update({"pipe_class": "A1", "dn": 50 if ln["from"] in ("BL-FEED", f"{tag['tk']}:N2") else 40, "design_pressure": 6, "design_temperature": 90})
    pp.write_text(json.dumps(piping, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    pfd_path = root / "03_schematics/pfd/pfd_model.json"
    pfd = json.loads(pfd_path.read_text(encoding="utf-8"))
    eq = next(e for e in pfd["equipment"] if e["id"] == feed)
    eq["sub"].append({"class": "LOOP", "name": "Feed flow controller", "pv": tag["ft"], "outputs": [{"tag": tag["fv"]}], "behaviour": "loop"})
    pfd_path.write_text(json.dumps(pfd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    ctrl = {"level": "CTRL", "states": [{"code": "OFF", "name": "Stopped", "sort": 0}, {"code": "RUN", "name": "Production", "sort": 1}],
            "equipment_states": [{"equipment": feed, "states": ["OFF", "RUN"]}, {"equipment": dry, "states": ["OFF", "RUN"]}],
            "alarms": [{"tag": tag["lt"], "state": "*", "type": "H", "value": 85, "uom": "%"}, {"tag": tag["lt"], "state": "*", "type": "LL", "value": 10, "uom": "%"},
                       {"tag": tag["tt"], "state": "*", "type": "H", "value": 70, "uom": "°C"}],
            "interlocks": [{"code": "IL-PU-LEVEL", "target": tag["pu"], "kind": "interlock", "logic": f"NOT {tag['lt']}.LL",
                            "description": "the feed pump stops on low-low level of the feed tank"}]}
    (root / "03_schematics/ctrl/ctrl_model.json").write_text(json.dumps(ctrl, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for m in ("03_schematics/pfd/pfd_model.json", "03_schematics/pid/piping_model.json", "03_schematics/ctrl/ctrl_model.json"):
        cli(root, "load", m)
    do(root, "sheets_edit", {"moves": [{"equipment": dry, "to": "new"}]})
    cli(root, "pid", "--no-export")
    lay_out(root)                                        # as a person would in draw.io: the objects where they read well
    cli(root, "pid", "--no-export")
    return root


LAYOUT = {   # cell id (tags of the demo, always the same in a new project) -> (x, y) on its sheet, px
    "o:30010TK001": (300, 330), "dg:o:30010MO001": (620, 400), "o:30010HV001": (470, 431), "o:30010CV001": (760, 413),
    "o:30010FT001": (880, 417), "o:30010FV001": (960, 397), "o:30010FIC001": (972, 290), "o:30010LT001": (226, 330), "o:30010TT001": (226, 380),
    "b:pid-30010:BL-FEED": (110, 300), "x:0003:to": (1480, 405),
    "o:30010DY001": (600, 380), "o:30010PT001": (520, 300), "x:0003:from": (110, 400), "b:pid-S001:BL-PROD": (1480, 400)}


def lay_out(root: Path) -> None:
    from xml.etree import ElementTree as ET
    f = next((root / "03_schematics/pid").glob("*-PID-001.drawio"))
    tree = ET.parse(f)
    for e in tree.getroot().iter():
        if e.get("id") in LAYOUT:
            c = e if e.tag == "mxCell" else e.find("mxCell")
            g = c.find("mxGeometry")
            g.set("x", str(LAYOUT[e.get("id")][0]))
            g.set("y", str(LAYOUT[e.get("id")][1]))
    tree.write(f, encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    print(build(Path(sys.argv[1]).resolve()))
