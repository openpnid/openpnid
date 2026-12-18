"""The answer key of a P&ID in the reading format of the P&ID reader of claude-pid-generator (reader/READING.md by Alireza
Banisharif, MIT): what is drawn on each sheet of the generated P&ID, written as a careful reader would write it, so that his reader
can be measured on the PDF of the same drawing (found, missed, invented). Not a command of the program; nothing is written into the
project.

    python3 tools/export_reading_key.py <project folder> <out folder> [--pdf NAME]

Writes <out>/sheets/page_NN.json (one per sheet of the P&ID, in the order of the sheets: the order of the pages of the PDF made by
tools/pid_pdf.py) and <out>/manifest.json (version of OpenPnID, commit, the PDF). Only what is drawn on a sheet goes in: an object of
the database that is not on that sheet is not in its file. Tags as printed (an instrument joins the two lines of its bubble: FT-001).
Boxes in fractions of the upright page, origin top left, from the geometry of the .drawio against the size of the page.
Format pid-reading/1.0 (claude-pid-generator v1.8.0, with the JSON schema reader/pid-reading.schema.json): 'format' in every file,
'confidence' (sure: this is the truth), 'zone' on the connectors, 'source' (tool, version, date; 'role' is ours, the schema allows
it). Score a reading against it with his `pid_read.py score W <out>`. The class -> kind table is tools/reading_key_map.json."""

from __future__ import annotations

import html
import json
import re
import subprocess
from datetime import date
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
MAP = json.loads((Path(__file__).resolve().parent / "reading_key_map.json").read_text(encoding="utf-8"))
FORMAT = "pid-reading/1.0"   # the format of claude-pid-generator v1.8.0 (PR #4): reader/pid-reading.schema.json


def plain(label: str) -> str:
    """The text of an html label as printed: <br> -> space, tags and entities gone."""
    t = re.sub(r"<br\s*/?>", " ", label or "", flags=re.I)
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    return re.sub(r"\s+", " ", t).strip()


def commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True).stdout.strip()
    except OSError:
        return ""


def sheet_pages(drawing: Path) -> list:
    """The diagrams of the sheets of the P&ID (not the typical pages, the legend or the line list), in their order."""
    root = ET.parse(drawing).getroot()
    return [d for d in root.iter("diagram") if (d.get("id") or "").startswith(("pid-", "inst-")) and d.find("mxGraphModel") is not None]


class Page:
    def __init__(self, diag):
        self.model = diag.find("mxGraphModel")
        self.root = self.model.find("root")
        self.w, self.h = float(self.model.get("pageWidth")), float(self.model.get("pageHeight"))
        self.cells = {}
        for e in self.root:
            c = e if e.tag == "mxCell" else e.find("mxCell")
            if c is not None and e.get("id"):
                self.cells[e.get("id")] = (e, c)
        self.layers = {e.get("id") for e, c in self.cells.values() if c.get("parent") == "0"}
        self.hidden = {e.get("id") for e, c in self.cells.values() if c.get("parent") == "0" and c.get("visible") == "0"}
        self.cell0 = self.root.find("object[@id='0']")

    def geo(self, cid: str):
        """Absolute (x, y, w, h) of a cell: its geometry plus that of the groups it is in."""
        e, c = self.cells[cid]
        g = c.find("mxGeometry")
        x, y, w, h = (float(g.get(a, 0)) for a in ("x", "y", "width", "height"))
        parent = c.get("parent")
        while parent and parent not in self.layers and parent in self.cells:
            pg = self.cells[parent][1].find("mxGeometry")
            if pg is not None:
                x, y = x + float(pg.get("x", 0)), y + float(pg.get("y", 0))
            parent = self.cells[parent][1].get("parent")
        return x, y, w, h

    def box(self, cid: str) -> list:
        x, y, w, h = self.geo(cid)
        return [round(max(0.0, x / self.w), 4), round(max(0.0, y / self.h), 4), round(min(1.0, (x + w) / self.w), 4), round(min(1.0, (y + h) / self.h), 4)]

    def visible(self, cid: str) -> bool:
        layer = self.cells[cid][1].get("parent")
        return layer not in self.hidden


def bubble_location(style: str, sym: dict) -> str:
    stencil = lambda s: (re.search(r"shape=stencil\(([^)]*)\)", s or "") or [None, None])[1]      # noqa: E731
    mine = stencil(style)
    if mine and mine == stencil(sym["bubble"].get("style_loop")):
        return "dcs"
    if mine and mine == stencil(sym["bubble"].get("style_plc")):
        return "plc"
    return "field"


def classify(cls: str, attrs: dict, instrument_codes: set) -> tuple[str | None, str]:
    if cls in MAP["skip"]:
        return None, ""
    if cls in instrument_codes and cls not in MAP["valve"]:
        return "instrument", ""
    if cls == "PU":
        return "equipment", MAP["pump"].get(str(attrs.get("pump_type") or ""), "pump")
    if cls == "HV":
        vt = str(attrs.get("valve_type") or "")
        return "valve", next((k_ for w, k_ in MAP["hand_valve"].items() if w and w in vt), MAP["hand_valve"][""])
    if cls in MAP["valve"]:
        return "valve", MAP["valve"][cls]
    if cls in MAP["fitting"]:
        return "fitting", MAP["fitting"][cls]
    return "equipment", MAP["equipment"].get(cls, "other")


def export(project: Path, out: Path, pdf: str = "") -> dict:
    from openpnid import __version__
    from openpnid.db import ProjectDB
    sym = json.loads((REPO / "openpnid/pid/symbols.json").read_text(encoding="utf-8"))
    cat = json.loads((REPO / "openpnid/equipment_catalog.json").read_text(encoding="utf-8"))
    instrument_codes = set(cat.get("instrument_codes", {}))
    db = ProjectDB(project)
    attrs = {}
    for r in db.rows("SELECT t.tag15p, a.key, a.value FROM attr a JOIN v_tag t ON t.sub_equipment_id = a.owner_id WHERE a.owner_kind = 'sub_equipment'"):
        attrs.setdefault(r["tag15p"], {})[r["key"]] = r["value"]
    terminals = {r["code"]: dict(r) for r in db.rows("SELECT code, name, direction FROM terminal")}
    piping = json.loads((project / "03_schematics/pid/piping_model.json").read_text(encoding="utf-8"))
    lines_model = {f"{int(ln['number']):04d}": ln for ln in piping.get("lines", []) if str(ln.get("number", "")).isdigit()}
    drawing = next((project / "03_schematics/pid").glob("*-PID-001.drawio"))
    (out / "sheets").mkdir(parents=True, exist_ok=True)
    summary = {"sheets": [], "other": []}
    for n, diag in enumerate(sheet_pages(drawing), start=1):
        pg = Page(diag)
        c0 = pg.cell0.attrib if pg.cell0 is not None else {}
        sheet = {"number": c0.get("drawing_no", ""), "title": c0.get("title", ""), "revision": c0.get("rev", ""), "status": c0.get("doc_status", "").lower()}
        items, ids, vno = [], {}, 0
        objs = [(cid, e) for cid, (e, c) in pg.cells.items() if e.tag == "object" and e.get("p15_type") == "sub_equipment" and pg.visible(cid)]
        for cid, e in objs:
            tag15, cls = e.get("tag") or e.get("p15_ref"), e.get("class") or ""
            typ, kind = classify(cls, attrs.get(tag15, {}), instrument_codes)
            if typ is None:
                continue
            rec = {"type": typ}
            if typ == "instrument":
                printed = plain(e.get("label")).replace(" ", "-")
                rec.update(tag=printed, location=bubble_location(pg.cells[cid][1].get("style"), sym))
            else:
                tg = f"tg:{cid}"
                printed = plain(pg.cells[tg][0].get("label")) if tg in pg.cells and pg.visible(tg) else ""
                if printed:
                    rec["tag"] = printed
                rec["kind"] = kind
                if typ == "equipment":
                    nm = f"nm:{cid}"
                    if nm in pg.cells and pg.visible(nm):
                        rec["name"] = plain(pg.cells[nm][0].get("label"))
                    if kind == "other":
                        summary["other"].append(f"{tag15} ({cls})")
                if f"{cid}:fp" in pg.cells:
                    rec["fail"] = plain(pg.cells[f"{cid}:fp"][0].get("label"))
            if rec.get("tag"):
                rid = rec["tag"]
            else:
                vno += 1
                rid = f"V{vno}"
            rec = {"id": rid, **rec, "box": pg.box(cid), "confidence": "sure"}
            ids[tag15] = rid
            items.append(rec)
        conn = 0
        for cid, (e, c) in pg.cells.items():
            if e.tag != "object":
                continue
            if e.get("p15_type") == "offpage":
                conn += 1
                side = cid.rsplit(":", 1)[-1]
                rec = {"id": f"C{conn}", "type": "connector", "direction": "out" if side == "to" else "in", "text": plain(e.get("label")),
                       "drawing": e.get("drawing_no", ""), "line": e.get("p15_ref", ""), "box": pg.box(cid), "confidence": "sure"}
                if e.get("zone"):
                    rec["zone"] = e.get("zone")
                ids[cid] = rec["id"]
                items.append(rec)
            elif e.get("p15_type") == "terminal":
                code = e.get("p15_ref", "")
                t = terminals.get(code, {})
                rec = {"id": code, "type": "boundary", "text": code, "direction": "sink" if t.get("direction") == "out" else "source",
                       "box": pg.box(cid), "confidence": "sure"}
                ids[cid] = code
                items.append(rec)
        by_id = {it["id"]: it for it in items}
        for cid, (e, c) in pg.cells.items():                     # where the mounted instruments sense: the object they sit on
            if c.get("edge") == "1" and cid.startswith("m:"):
                src = (c.get("source") or "")[2:]
                host = re.sub(r":[^:]+$", "", (c.get("target") or "")[2:])
                if src in ids and host in ids and by_id[ids[src]]["type"] == "instrument":
                    by_id[ids[src]]["on"] = ids[host]
        lines = []
        drawn = sorted({m[1] for cid in pg.cells for m in [re.match(r"l:(\d{4}):\d+$", cid)] if m})
        for k, num in enumerate(drawn, start=1):
            ln = lines_model.get(num, {})

            def end(side):
                ref = str(ln.get(side) or "")
                tag = ref.split(":")[0]
                if tag in ids:
                    return ids[tag]
                for key in (f"b:{diag.get('id')}:{ref}", f"x:{num}:{side}"):
                    if key in ids:
                        return ids[key]
                return None

            label = plain(pg.cells.get(f"l:{num}:0", (None, ET.Element("x")))[1].get("value", "") or "")
            rec = {"id": f"L{k}", **({"number": label} if label else {}), "from": end("from"), "to": end("to"),
                   "via": [ids[t] for t in ln.get("inline", []) or [] if t in ids], "confidence": "sure"}
            lines.append(rec)
        signals = []
        for cid, (e, c) in pg.cells.items():
            m = re.match(r"s:o:([^>]+)>o:(.+)$", cid)
            if c.get("edge") == "1" and m and m[1] in ids and m[2] in ids:
                a, b = by_id[ids[m[1]]], by_id[ids[m[2]]]
                loop = lambda it: it["type"] == "instrument" and it.get("location") in ("dcs", "plc")      # noqa: E731
                signals.append({"from": a["id"], "to": b["id"], "kind": "electric", "purpose": "control" if loop(a) else "measure"})
        data = {"format": FORMAT, "page": n, "sheet": sheet, "items": items, "lines": lines, "signals": signals, "unreadable": [],
                "source": {"tool": "OpenPnID", "version": __version__, "date": date.today().isoformat(), "role": "answer key"}}
        problems = check(data)
        (out / "sheets" / f"page_{n:02d}.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        summary["sheets"].append({"page": n, "number": sheet["number"], "items": len(items), "lines": len(lines), "signals": len(signals),
                                  "problems": problems})
    manifest = {"source": pdf or drawing.name, "name": db.config["project"].get("name") or db.config["project"]["code"],   # what pid_read.py build reads
                "format": FORMAT, "tool": "OpenPnID", "version": __version__, "commit": commit(), "pdf": pdf, "project": db.config["project"]["code"],
                "sheets": [{"page": s["page"], "number": s["number"]} for s in summary["sheets"]]}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    db.con.close()
    return summary


def check(data: dict) -> list:
    """The checks of 'Before saving' of READING.md: every tag once; every valve on a line in exactly one via; every line with both
    ends; every field instrument with 'on', a signal, or in a via; every line that leaves the sheet ends in a connector or a boundary."""
    out = []
    tags = [it.get("tag") for it in data["items"] if it.get("tag")]
    out += [f"tag {t} twice" for t in sorted({t for t in tags if tags.count(t) > 1})]
    vias = [v for ln in data["lines"] for v in ln["via"]]
    out += [f"{v} in {vias.count(v)} via" for v in sorted(set(vias)) if vias.count(v) > 1]
    out += [f"line {ln['id']} without its {side}" for ln in data["lines"] for side in ("from", "to") if not ln.get(side)]
    with_signal = {s["from"] for s in data["signals"]} | {s["to"] for s in data["signals"]}
    for it in data["items"]:
        if it["type"] == "instrument" and it.get("location") == "field" and not it.get("on") and it["id"] not in with_signal | set(vias):
            out.append(f"{it['id']}: a field instrument without 'on' or a signal")
    return out


def main(argv: list) -> int:
    args = [a for a in argv[1:] if not a.startswith("--pdf")]
    pdf = next((a.split("=", 1)[1] for a in argv[1:] if a.startswith("--pdf=")), "")
    if len(args) != 2:
        print(__doc__)
        return 2
    s = export(Path(args[0]).resolve(), Path(args[1]).resolve(), pdf)
    for sh in s["sheets"]:
        print(f"page {sh['page']} {sh['number']}: {sh['items']} items, {sh['lines']} lines, {sh['signals']} signals" + (f" — PROBLEMS: {sh['problems']}" if sh["problems"] else ""))
    if s["other"]:
        print("kind 'other': " + ", ".join(s["other"]))
    return 1 if any(sh["problems"] for sh in s["sheets"]) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
