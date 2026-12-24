"""Symbol review sheet (0.13.19): where the nozzles of each class START on its symbol.

    python3 gen/symbol_review.py make  <file.drawio>     every symbol (and variant) enlarged, with ALL the nozzles of the catalog
                                                         (R required, D default, O optional) where the program puts them today;
                                                         --only COL,RX,SEP.scrubber: only those classes and variants
    python3 gen/symbol_review.py read  <file.drawio>     print what was moved, the levels changed and the notes
    python3 gen/symbol_review.py apply <file.drawio>     write the positions into openpnid/pid/symbols.json ('roles' per symbol)
                                                         and the levels into openpnid/component_catalog.json
    python3 gen/symbol_review.py own   <file.drawio>     our symbols (pid/stencils, compiled into 'style' by gen/make_stencils.py)
                                                         beside the draw.io ones they replaced, same scale, with the nozzles of the
                                                         roles and their names; read prints the notes written on it

The engineer drags the dots in draw.io and sends the file back. A position is a fraction of the width and height of the
symbol, so the enlargement does not matter. The text 'notes' under each symbol is free: it is printed by read.
0.15.1: the optional nozzles (O) too, so that each has its place; the dots are NOT children of the symbol (dragged directly,
nothing to ungroup); the level is written in the label of the dot ("N3 Drain [D]"): change the letter to R, D or O to change it."""
from __future__ import annotations

import html
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from openpnid.db import catalog_rules                      # noqa: E402
from openpnid.pid.pid_drawio import place_nozzles          # noqa: E402
from openpnid.pid.colors import resolve                    # noqa: E402
from openpnid.pid import own_symbols                       # noqa: E402

ROOT = Path(__file__).resolve().parent.parent / "openpnid"
SYMBOLS = ROOT / "pid" / "symbols.json"
CATALOG = ROOT / "component_catalog.json"
PAGE_W, PAGE_H = 1587, 1123                               # A3 landscape, px
COLS, ROWS = 4, 2
CELL_W, CELL_H = PAGE_W // COLS, (PAGE_H - 60) // ROWS
BOX = 230                                                  # the symbol is enlarged to fit a square of this side
DOT = 10
LEVEL_COLOUR = {"R": "#c00000", "D": "#0369a3", "O": "#18a303"}
LEVEL_NAME = {"R": "required", "D": "default", "O": "optional"}
LEVEL_RE = __import__("re").compile(r"\[\s*([RDO])\s*\]\s*$", __import__("re").I)
FONT = "fontFamily=Liberation Sans;"


def cells() -> tuple:
    """symbols.json and [(class, variant or '', spec, [pseudo components])] — every symbol the P&ID can draw."""
    sym = json.loads(SYMBOLS.read_text(encoding="utf-8"))
    sym = resolve(sym)                                     # 0.14.6.1: @instrument -> the colour of the instrumentation
    cat = json.loads(CATALOG.read_text(encoding="utf-8"))
    out = []
    for cls in sorted(sym["classes"]):
        entry = sym["classes"][cls]
        if entry.get("alias") or entry.get("bubble") or not entry.get("style"):
            continue
        base = {k: entry[k] for k in ("symbol", "style", "drawio", "size", "nozzles", "roles", "inline", "fitting") if k in entry}
        out.append((cls, "", base, _comps(cat, cls, "")))
        for name, var in entry.get("variants", {}).items():
            spec = dict(base)
            spec.pop("drawio", None)                       # the draw.io shape of a variant is its own record
            spec.update(var)
            out.append((cls, name, spec, _comps(cat, cls, name)))
    return sym, out


def _comps(cat: dict, cls: str, variant: str) -> list:
    """The required and default components of a class (of its variant): the nozzles get a dot, the others a line of text."""
    comps, n = [], 0
    for r in catalog_rules(cat, cls, variant) or []:
        role = cat["roles"].get(r["role"], {})
        if r.get("level") not in LEVEL_COLOUR:
            continue
        kind = role.get("kind") or "other"
        if kind == "nozzle":
            n += 1
        comps.append({"name": f"N{n}" if kind == "nozzle" else kind, "role": r["role"], "direction": role.get("direction") or "", "kind": kind,
                      "description": role.get("name") or r["role"], "level": r["level"], "multiple": bool(r.get("multiple"))})
    return comps


def make(path: Path, only: list | None = None) -> int:
    sym, todo = cells()
    if only:                                               # 0.15.121: only these classes (CLASS) or variants (CLASS.variant)
        todo = [t for t in todo if t[0] in only or f"{t[0]}.{t[1]}" in only]
    mxfile = ET.Element("mxfile", host="openpnid", type="device")
    per = COLS * ROWS
    for p in range(0, len(todo), per):
        diag = ET.SubElement(mxfile, "diagram", id=f"review{p // per + 1}", name=f"Symbols {p // per + 1}")
        model = ET.SubElement(diag, "mxGraphModel", dx="1200", dy="800", grid="1", gridSize="5", guides="1", page="1", pageWidth=str(PAGE_W), pageHeight=str(PAGE_H))
        root = ET.SubElement(model, "root")
        ET.SubElement(root, "mxCell", id="0")
        ET.SubElement(root, "mxCell", id="1", parent="0")
        head = ET.SubElement(root, "mxCell", id=f"h{p}", vertex="1", parent="1", style=f"text;html=1;align=left;verticalAlign=middle;{FONT}fontSize=13;",
                             value="<b>OpenPnID — symbol review.</b> Drag the dots where each nozzle must START on the symbol. Red = required, blue = default. "
                                   "Green = optional. The level is the letter in [ ] after the name of the dot: change it to R, D or O. "
                                   "The dots are free (nothing to ungroup). Do not delete or copy dots; write remarks in the yellow note. Save and send the file back.")
        ET.SubElement(head, "mxGeometry", x="20", y="10", width=str(PAGE_W - 40), height="36", **{"as": "geometry"})
        for k, (cls, var, spec, comps) in enumerate(todo[p:p + per]):
            x0, y0 = (k % COLS) * CELL_W + 20, (k // COLS) * CELL_H + 60
            key = f"{cls}.{var}" if var else cls
            w0, h0 = spec.get("size") or [40, 40]
            f = BOX / max(w0, h0)
            w, h = w0 * f, h0 * f
            title = ET.SubElement(root, "mxCell", id=f"t:{key}", vertex="1", parent="1", style=f"text;html=1;align=left;verticalAlign=top;{FONT}fontSize=12;",
                                  value=f"<b>{html.escape(cls)}</b>{' — variant <b>' + html.escape(var) + '</b>' if var else ''}<br>"
                                        f"<font color='#666666'>{html.escape(spec.get('symbol', ''))} · {w0}×{h0}</font>")
            ET.SubElement(title, "mxGeometry", x=str(x0), y=str(y0), width=str(CELL_W - 30), height="34", **{"as": "geometry"})
            sid = f"sym:{key}"
            obj = ET.SubElement(root, "object", id=sid, label="", sr_class=cls, sr_variant=var)
            c = ET.SubElement(obj, "mxCell", vertex="1", parent="1", style=sym["style_common"] + spec["style"] + ";resizable=0;rotatable=0;connectable=0;")
            sx, sy = x0 + 10 + (BOX - w) / 2, y0 + 50
            ET.SubElement(c, "mxGeometry", x=f"{sx:.1f}", y=f"{sy:.1f}", width=f"{w:.1f}", height=f"{h:.1f}", **{"as": "geometry"})
            lines = []
            others = [c_ for c_ in comps if c_["kind"] != "nozzle"]
            comps = [c_ for c_ in comps if c_["kind"] == "nozzle"]
            for comp, (fx, fy) in place_nozzles(sym, spec, comps):
                col = LEVEL_COLOUR[comp["level"]]
                d = ET.SubElement(root, "object", id=f"{sid}:{comp['role']}", label=f"{comp['name']} {html.escape(comp['description'])} [{comp['level']}]",
                                  sr_role=comp["role"], sr_level=comp["level"], tooltip=f"{comp['role']} ({comp['direction'] or '-'}) {comp['level']}")
                dc = ET.SubElement(d, "mxCell", vertex="1", parent="1",                 # 0.15.1: free, beside the symbol
                                   style=f"ellipse;aspect=fixed;fillColor={col};strokeColor=#ffffff;{FONT}fontSize=7;fontColor={col};labelBackgroundColor=#ffffff;"
                                         + ("labelPosition=left;align=right;" if fx < 0.5 else "labelPosition=right;align=left;")
                                         + "verticalLabelPosition=middle;verticalAlign=middle;resizable=0;rotatable=0;connectable=0;")
                ET.SubElement(dc, "mxGeometry", x=f"{sx + fx * w - DOT / 2:.1f}", y=f"{sy + fy * h - DOT / 2:.1f}", width=str(DOT), height=str(DOT), **{"as": "geometry"})
                lines.append(f"<font color='{col}'><b>{comp['name']}</b></font> {html.escape(comp['description'])} — <i>{html.escape(comp['role'])}</i>, "
                             f"{comp['direction'] or '-'}, {LEVEL_NAME[comp['level']]}{', one or more' if comp['multiple'] else ''}")
            for comp in others:
                lines.append(f"<font color='#666666'>{html.escape(comp['kind'])}: {html.escape(comp['description'])} — <i>{html.escape(comp['role'])}</i>, "
                             f"{LEVEL_NAME[comp['level']]} (no dot)</font>")
            lx = x0 + BOX + 30
            fs = 9 if len(lines) <= 16 else 8 if len(lines) <= 20 else 7          # 0.15.1: the optional ones make long lists
            leg = ET.SubElement(root, "mxCell", id=f"l:{key}", vertex="1", parent="1", style=f"text;html=1;align=left;verticalAlign=top;whiteSpace=wrap;{FONT}fontSize={fs};",
                                value="<br>".join(lines) or "<i>no nozzle asked by the catalog: the line joins the symbol itself</i>")
            ET.SubElement(leg, "mxGeometry", x=str(lx), y=str(y0 + 50), width=str(CELL_W - BOX - 50), height=str(BOX), **{"as": "geometry"})
            note = ET.SubElement(root, "object", id=f"n:{key}", label="notes:", sr_note=key)
            nc = ET.SubElement(note, "mxCell", vertex="1", parent="1", style=f"rounded=0;whiteSpace=wrap;html=1;align=left;verticalAlign=top;fillColor=#fff9c4;strokeColor=#d6b656;{FONT}fontSize=9;spacing=4;")
            ET.SubElement(nc, "mxGeometry", x=str(lx), y=str(y0 + 60 + BOX), width=str(CELL_W - BOX - 50), height="70", **{"as": "geometry"})
    ET.indent(mxfile)
    path.write_text(ET.tostring(mxfile, encoding="unicode"), encoding="utf-8")
    print(f"{path.as_posix()}: {len(todo)} symbols on {(len(todo) + per - 1) // per} pages")
    return 0


def read(path: Path) -> tuple:
    """({(class, variant): {role: [fx, fy]}}, {key: note}) as the sheet says now. A dot belongs to the symbol its id names
    ('sym:TK.separator:inlet'); it is either inside the symbol or, when the engineer grouped them in draw.io, beside it in
    the same group: then its place is taken from the corner of the symbol. A dot that was deleted is simply not there."""
    tree = ET.parse(path)
    size, pos, notes = {}, {}, {}
    for obj in tree.iter("object"):
        c = obj.find("mxCell")
        g = c.find("mxGeometry") if c is not None else None
        if obj.get("sr_class") and g is not None:
            size[obj.get("id")] = (obj.get("sr_class"), obj.get("sr_variant") or "", float(g.get("x", 0)), float(g.get("y", 0)),
                                   float(g.get("width")), float(g.get("height")), c.get("parent"))
        text = (obj.get("label") or "").strip()
        if obj.get("sr_note") and text not in ("", "notes:"):
            notes[obj.get("sr_note")] = text
    for obj in tree.iter("object"):
        c = obj.find("mxCell")
        sid = (obj.get("id") or "").rsplit(":", 1)[0]
        if not obj.get("sr_role") or c is None or sid not in size:
            continue
        cls, var, sx, sy, w, h, sparent = size[sid]
        g = c.find("mxGeometry")
        x, y = float(g.get("x", 0)), float(g.get("y", 0))
        if c.get("parent") != sid:
            if c.get("parent") != sparent:
                continue                                  # moved somewhere else: not readable
            x, y = x - sx, y - sy
        fx = min(1.0, max(0.0, (x + float(g.get("width", DOT)) / 2) / w))
        fy = min(1.0, max(0.0, (y + float(g.get("height", DOT)) / 2) / h))
        pos.setdefault((cls, var), {})[obj.get("sr_role")] = [round(fx, 3) + 0.0, round(fy, 3) + 0.0]
    return pos, notes


def levels(path: Path) -> dict:
    """{(class, variant): {role: (old level, new level)}} — the dots whose letter in [ ] was changed (0.15.1)."""
    out = {}
    for obj in ET.parse(path).iter("object"):
        role, old = obj.get("sr_role"), obj.get("sr_level")
        if not role or not old:
            continue
        m = LEVEL_RE.search(_plain(obj.get("label") or ""))
        if m and m[1].upper() != old:
            cls, _sep, var = (obj.get("id") or "")[4:].rsplit(":", 1)[0].partition(".")
            out.setdefault((cls, var), {})[role] = (old, m[1].upper())
    return out


def _plain(text: str) -> str:
    import re
    return html.unescape(re.sub(r"<[^>]+>", " ", text)).strip()


def apply_levels(path: Path) -> int:
    """The changed levels into component_catalog.json: the list of the variant when the catalog has one, else of the class.
    The same role changed differently on two variants that share the class list: the first wins, the other is printed."""
    ch = levels(path)
    if not ch:
        return 0
    cat = json.loads(CATALOG.read_text(encoding="utf-8"))
    done = {}
    for (cls, var), roles in sorted(ch.items()):
        base = cat.get("alias", {}).get(cls, cls)
        vlists = cat.get("variants", {}).get(base) or {}
        key, rules = ((base, var), vlists[var]) if var and var in vlists else ((base, ""), cat["classes"].get(base))
        for role, (old, new) in roles.items():
            if (key, role) in done and done[(key, role)] != new:
                print(f"{cls}{'.' + var if var else ''}: {role} {new} not applied — the same list already got {done[(key, role)]}")
                continue
            r = next((r for r in rules or [] if r["role"] == role), None)
            if r is None:
                continue
            r["level"] = new
            done[(key, role)] = new
            print(f"{cls}{'.' + var if var else ''}: {role} {old} -> {new}")
    CATALOG.write_text(json.dumps(cat, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return len(done)


def deleted(path: Path) -> dict:
    """{(class, variant): [roles]} — the dots the sheet was made with and that are no longer in it."""
    sym, todo = cells()
    pos, _notes = read(path)
    out = {}
    for cls, var, _spec, comps in todo:
        gone = [c["role"] for c in comps if c["kind"] == "nozzle" and c["role"] not in pos.get((cls, var), {})]
        if gone and (cls, var) in pos:
            out[(cls, var)] = gone
    return out


def moved(path: Path) -> dict:
    """Only the symbols where a dot is not where the program puts it today."""
    sym, todo = cells()
    now = {(cls, var): {c["role"]: [round(p[0], 3), round(p[1], 3)] for c, p in place_nozzles(sym, spec, [x for x in comps if x["kind"] == "nozzle"])}
           for cls, var, spec, comps in todo}
    pos, _notes = read(path)
    return {k: v for k, v in pos.items() if any(abs(a - b) > 0.004 for r in v for a, b in zip(v[r], now.get(k, {}).get(r, [9, 9])))}


def apply(path: Path) -> int:
    data = json.loads(SYMBOLS.read_text(encoding="utf-8"))
    ch = moved(path)
    for (cls, var), roles in sorted(ch.items()):
        entry = data["classes"][cls]
        (entry["variants"][var] if var else entry)["roles"] = roles
        print(f"{cls}{'.' + var if var else ''}: {roles}")
    if ch:
        SYMBOLS.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(ch)} symbol(s) changed")
    print(f"{apply_levels(path)} level(s) changed")
    return 0


OWN_COLS, OWN_ROWS = 2, 3
OWN_BOX = 170                                              # both symbols enlarged by the same factor to fit this square
OFF = 2.0                                                  # px of the symbol: a nozzle farther than this from our drawing is flagged


def own_cells() -> tuple:
    """symbols.json and [(key, title, draw.io style it replaced (or the style), our style or None, size, [(component, fx, fy)],
    stencil)] — every symbol and variant, then the three instrument bubbles. None: no draw.io shape was replaced (already ours)."""
    sym, todo = cells()
    idx = own_symbols.index()
    out = []
    for cls, var, spec, comps in todo:
        key = f"{cls}.{var}" if var else cls
        noz = [c for c in comps if c["kind"] == "nozzle"]
        placed = [(c, fx, fy) for c, (fx, fy) in place_nozzles(sym, spec, noz)]
        out.append((key, f"<b>{html.escape(cls)}</b>" + (f" — variant <b>{html.escape(var)}</b>" if var else ""),
                    spec.get("drawio") or spec["style"], spec["style"] if spec.get("drawio") else None, spec.get("size") or [40, 40],
                    placed, idx["symbols"].get(key)))
    for k, (old_key, title) in {"style": ("drawio", "field instrument"), "style_plc": ("drawio_plc", "PLC function"),
                                "style_loop": ("drawio_loop", "loop / shared control")}.items():
        old = sym["bubble"].get(old_key)
        out.append((f"bubble.{k}", f"<b>Instrument bubble</b> — {title}", old or sym["bubble"][k], sym["bubble"][k] if old else None,
                    sym["bubble"].get("size") or [16, 16], [], idx["bubbles"].get(k)))
    return sym, out


def make_own(path: Path) -> int:
    """The review sheet of our symbols: for each class and variant the draw.io symbol it replaced (left) and ours (right), at the
    same scale, with the nozzles of the roles where the program puts them and their names. A nozzle that does not fall on our
    drawing is ringed in orange and named in the list under the title."""
    sym, todo = own_cells()
    mxfile = ET.Element("mxfile", host="openpnid", type="device")
    per = OWN_COLS * OWN_ROWS
    cw, ch = PAGE_W // OWN_COLS, (PAGE_H - 60) // OWN_ROWS
    flagged = 0
    for p in range(0, len(todo), per):
        diag = ET.SubElement(mxfile, "diagram", id=f"own{p // per + 1}", name=f"Own symbols {p // per + 1}")
        model = ET.SubElement(diag, "mxGraphModel", dx="1200", dy="800", grid="1", gridSize="5", guides="1", page="1", pageWidth=str(PAGE_W), pageHeight=str(PAGE_H))
        root = ET.SubElement(model, "root")
        ET.SubElement(root, "mxCell", id="0")
        ET.SubElement(root, "mxCell", id="1", parent="0")
        head = ET.SubElement(root, "mxCell", id=f"h{p}", vertex="1", parent="1", style=f"text;html=1;align=left;verticalAlign=middle;{FONT}fontSize=13;",
                             value="<b>OpenPnID — our symbols.</b> Left: the draw.io symbol it replaced (shown only where draw.io draws it). Right: ours, drawn from the norms "
                                   "(ISO 10628-2, ISO 14617, ISA 5.1), same size, same nozzle places. Dots: the nozzles of the roles "
                                   "(red required, blue default, green optional); <font color='#e07000'><b>orange ring</b></font> = not on our drawing. "
                                   "Write remarks in the yellow note; save and send the file back.")
        ET.SubElement(head, "mxGeometry", x="20", y="10", width=str(PAGE_W - 40), height="36", **{"as": "geometry"})
        for k, (key, title, style, own, size, placed, stencil) in enumerate(todo[p:p + per]):
            x0, y0 = (k % OWN_COLS) * cw + 20, (k // OWN_COLS) * ch + 60
            w0, h0 = size
            f = OWN_BOX / max(w0, h0)
            w, h = w0 * f, h0 * f
            segs = own_symbols.outline(stencil) if stencil and own else None
            off = [c["role"] for c, fx, fy in placed if segs is not None and own_symbols.distance(segs, fx * w0, fy * h0) > OFF]
            flagged += len(off)
            what = (f"stencil <b>{html.escape(stencil)}</b>" if own else "already ours (no draw.io shape): the same on both sides")
            sub = f"<font color='#666666'>{w0}×{h0} · {what}</font>"
            if off:
                sub += f"<br><font color='#e07000'>not on our drawing: {html.escape(', '.join(off))}</font>"
            t = ET.SubElement(root, "mxCell", id=f"ot:{key}", vertex="1", parent="1", style=f"text;html=1;align=left;verticalAlign=top;{FONT}fontSize=11;",
                              value=f"{title}<br>{sub}")
            ET.SubElement(t, "mxGeometry", x=str(x0), y=str(y0), width=str(cw - 40), height="40", **{"as": "geometry"})
            for side, (lx, label, st) in enumerate(((x0 + 110, "draw.io (before)", style), (x0 + 110 + OWN_BOX + 150, "ours", own or style))):
                cap = ET.SubElement(root, "mxCell", id=f"oc{side}:{key}", vertex="1", parent="1",
                                    style=f"text;html=1;align=center;verticalAlign=top;{FONT}fontSize=9;fontColor=#666666;", value=label)
                ET.SubElement(cap, "mxGeometry", x=str(lx), y=str(y0 + 42), width=str(OWN_BOX), height="14", **{"as": "geometry"})
                sx, sy = lx + (OWN_BOX - w) / 2, y0 + 58 + (OWN_BOX - h) / 2
                c = ET.SubElement(root, "mxCell", id=f"os{side}:{key}", vertex="1", parent="1",
                                  style=sym["style_common"] + st + ";resizable=0;rotatable=0;connectable=0;movable=0;")
                ET.SubElement(c, "mxGeometry", x=f"{sx:.1f}", y=f"{sy:.1f}", width=f"{w:.1f}", height=f"{h:.1f}", **{"as": "geometry"})
                for comp, fx, fy in placed:
                    col = LEVEL_COLOUR.get(comp["level"], "#666666")
                    bad = side == 1 and comp["role"] in off
                    d = ET.SubElement(root, "mxCell", id=f"od{side}:{key}:{comp['role']}", vertex="1", parent="1", value=html.escape(comp["role"]),
                                      style=f"ellipse;aspect=fixed;fillColor={col};strokeColor={'#e07000' if bad else '#ffffff'};strokeWidth={3 if bad else 1};"
                                            f"{FONT}fontSize=7;fontColor={'#e07000' if bad else col};labelBackgroundColor=none;"
                                            + ("labelPosition=left;align=right;" if fx < 0.5 else "labelPosition=right;align=left;")
                                            + "verticalLabelPosition=middle;verticalAlign=middle;resizable=0;rotatable=0;connectable=0;movable=0;")
                    dd = 9 if bad else 6
                    ET.SubElement(d, "mxGeometry", x=f"{sx + fx * w - dd / 2:.1f}", y=f"{sy + fy * h - dd / 2:.1f}", width=str(dd), height=str(dd), **{"as": "geometry"})
            note = ET.SubElement(root, "object", id=f"on:{key}", label="notes:", sr_note=f"own:{key}")
            nc = ET.SubElement(note, "mxCell", vertex="1", parent="1", style=f"rounded=0;whiteSpace=wrap;html=1;align=left;verticalAlign=top;fillColor=#fff9c4;strokeColor=#d6b656;{FONT}fontSize=9;spacing=4;")
            ET.SubElement(nc, "mxGeometry", x=str(x0), y=str(y0 + 58 + OWN_BOX + 18), width=str(cw - 40), height=str(ch - OWN_BOX - 88), **{"as": "geometry"})
    ET.indent(mxfile)
    path.write_text(ET.tostring(mxfile, encoding="unicode"), encoding="utf-8")
    print(f"{path.as_posix()}: {len(todo)} symbols on {(len(todo) + per - 1) // per} pages, {flagged} nozzle(s) not on our drawing")
    return 0


def main(argv: list) -> int:
    only = None
    if "--only" in argv:                                   # 0.15.121: make <file> --only COL,RX,SEP.scrubber
        k = argv.index("--only")
        only = [x.strip() for x in (argv[k + 1] if k + 1 < len(argv) else "").split(",") if x.strip()]
        argv = argv[:k] + argv[k + 2:]
    if len(argv) != 3 or argv[1] not in ("make", "read", "apply", "own"):
        print(__doc__)
        return 2
    path = Path(argv[2])
    if argv[1] == "make":
        return make(path, only)
    if argv[1] == "own":
        return make_own(path)
    if argv[1] == "apply":
        return apply(path)
    for (cls, var), roles in sorted(moved(path).items()):
        print(f"{cls}{'.' + var if var else ''}: {roles}")
    for (cls, var), roles in sorted(levels(path).items()):
        for role, (old, new) in roles.items():
            print(f"{cls}{'.' + var if var else ''}: level of {role} {old} -> {new}")
    for key, text in sorted(read(path)[1].items()):
        print(f"note {key}: {text}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
