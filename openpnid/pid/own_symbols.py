"""Our P&ID symbols: mxGraph stencils drawn from the norms (ISO 10628-2, ISO 14617, ISA 5.1). 0.15.17: beside the draw.io
shapes, for review; 0.15.18: what the program draws (Generate, the preview, the box Symbol).

The source of each symbol is a readable stencil, `pid/stencils/<name>.xml` (the format draw.io and mxGraph read: <shape> with
<foreground> paths, in px of the symbol). `pid/stencils/index.json` says which symbol of `pid/symbols.json` each one draws.
`gen/make_stencils.py` compiles them into `style` of `symbols.json`: `shape=stencil(<compressed stencil>)` and the rest of the
style. The draw.io shape a symbol had before stays beside it as `drawio` (bubbles: `drawio`, `drawio_plc`, `drawio_loop`) —
only a record of what it replaced, for the review sheet (gen/symbol_review.py own): the program never draws it.

A compressed stencil is base64(deflateRaw(encodeURIComponent(xml))), what draw.io's Graph.compress writes and
Graph.decompress reads. Compressed bytes can differ between zlib builds: compare the XML (`decode`), never the base64.
mxGraph does not read `shape=stencil(...)` by itself: the dashboard registers every stencil under that very name
(`stencils_js`), so the styles are the same in the .drawio file and in the browser.
"""
from __future__ import annotations

import base64
import json
import re
import urllib.parse
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
STENCILS = HERE / "stencils"
INDEX = STENCILS / "index.json"
SYMBOLS = HERE / "symbols.json"
DRAWIO_PARAMS = ("shape", "valveType", "actuator", "mounting")      # what the stencil itself draws
BUBBLE_DRAWIO = {"style": "drawio", "style_plc": "drawio_plc", "style_loop": "drawio_loop"}
SAFE = "-_.!~*'()"                                                   # what encodeURIComponent leaves as it is


def index() -> dict:
    return json.loads(INDEX.read_text(encoding="utf-8"))


def names() -> list:
    return sorted(p.stem for p in STENCILS.glob("*.xml"))


def root(name: str) -> ET.Element:
    """The stencil as an element, comments and blank text dropped."""
    el = ET.fromstring((STENCILS / f"{name}.xml").read_text(encoding="utf-8"))
    for node in el.iter():
        if node.text is not None and not node.text.strip():
            node.text = None
        if node.tail is not None and not node.tail.strip():
            node.tail = None
    return el


def canonical(name: str) -> str:
    """The stencil as one line of XML: what goes into the style."""
    return ET.tostring(root(name), encoding="unicode", short_empty_elements=True)


def encode(xml: str) -> str:
    raw = urllib.parse.quote(xml, safe=SAFE).encode("ascii")
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    return base64.b64encode(c.compress(raw) + c.flush()).decode("ascii")


def decode(data: str) -> str:
    return urllib.parse.unquote(zlib.decompress(base64.b64decode(data), -15).decode("ascii"))


def stencil_of(style: str) -> str | None:
    """The XML of the stencil a style draws (shape=stencil(...)), or None."""
    m = re.search(r"shape=stencil\(([^)]*)\)", style or "")
    return decode(m.group(1)) if m else None


def own_style(style: str, name: str) -> str:
    """`style` drawn with our stencil `name`: the draw.io shape and its parameters out, the rest kept in its order."""
    rest = [p for p in (style or "").split(";") if p and p.split("=", 1)[0] not in DRAWIO_PARAMS]
    return ";".join([f"shape=stencil({encode(canonical(name))})"] + rest) + ";"


def _entries(sym: dict):
    """(key, entry) of every symbol and variant of symbols.json: 'TK', 'TK.agitated'…"""
    for cls, entry in sym["classes"].items():
        yield cls, entry
        for var, ventry in entry.get("variants", {}).items():
            yield f"{cls}.{var}", ventry


def compile_into(sym: dict) -> dict:
    """symbols.json with every style the index names drawn by our stencil (the dict is changed and returned). A style that still
    draws a draw.io shape is kept first as `drawio`; the field `own` of 0.15.17 goes."""
    idx = index()
    for key, entry in _entries(sym):
        entry.pop("own", None)
        name = idx["symbols"].get(key)
        if name:
            if "mxgraph." in entry.get("style", ""):
                entry["drawio"] = entry["style"]
            entry["style"] = own_style(entry["drawio"], name)
        elif idx.get("born", {}).get(key):            # 0.15.121: a symbol born ours (no draw.io shape before it): the rest of its style kept
            entry["style"] = own_style(entry.get("style", ""), idx["born"][key])
    for k in ("own", "own_plc", "own_loop"):
        sym["bubble"].pop(k, None)
    for key, name in idx["bubbles"].items():
        if "mxgraph." in sym["bubble"].get(key, ""):
            sym["bubble"][BUBBLE_DRAWIO[key]] = sym["bubble"][key]
        sym["bubble"][key] = own_style(sym["bubble"][BUBBLE_DRAWIO[key]], name)
    return sym


def _strings(data):
    if isinstance(data, str):
        yield data
    elif isinstance(data, dict):
        for k, v in data.items():
            if not str(k).startswith("drawio"):
                yield from _strings(v)
    elif isinstance(data, list):
        for v in data:
            yield from _strings(v)


def drawn_styles(sym: dict) -> list:
    """Every style string of symbols.json the program can draw (the records `drawio` left out)."""
    return list(_strings({k: v for k, v in sym.items() if k != "_doc"}))


def stencil_map(sym: dict) -> dict:
    """{'stencil(<compressed>)': stencil XML} of every stencil symbols.json draws — ours and the older ones written straight into
    their style (EV, EW, STR, TEE…)."""
    out = {}
    for st in drawn_styles(sym):
        for data in re.findall(r"shape=stencil\(([^)]*)\)", st):
            out[f"stencil({data})"] = decode(data)
    return dict(sorted(out.items()))


def stencils_js(sym: dict) -> str:
    """The script the dashboard serves (/static/symbol-stencils.js): the stencils, for mxGraph to register by their name."""
    return "window.OPENPNID_STENCILS = " + json.dumps(stencil_map(sym), ensure_ascii=True, separators=(",", ":")) + ";\n"


def problems(sym: dict) -> list:
    """What is not up to date or not right in symbols.json and the index: [] when all is well. Compares the XML, not the bytes."""
    idx, out = index(), []
    known = set(names())
    used = set(idx["symbols"].values()) | set(idx["bubbles"].values()) | set(idx.get("born", {}).values())
    out += [f"stencil {n}.xml is in no symbol of index.json" for n in sorted(known - used)]   # i18n: skip (for the developer)
    out += [f"index.json names {n}.xml, which is not there" for n in sorted(used - known)]   # i18n: skip (for the developer)
    keys = dict(_entries(sym))
    for key, name in idx["symbols"].items():
        entry = keys.get(key)
        if entry is None:
            out.append(f"index.json: {key} is not a symbol of symbols.json")   # i18n: skip (for the developer)
            continue
        if name not in known:
            continue
        if not entry.get("drawio") or stencil_of(entry.get("style", "")) != canonical(name) \
                or _rest(entry["style"]) != _rest(own_style(entry["drawio"], name)):
            out.append(f"{key}: 'style' is not the compiled {name}.xml — run gen/make_stencils.py")   # i18n: skip (for the developer)
    for key, name in idx.get("born", {}).items():          # 0.15.121: the symbols born ours — no draw.io record
        entry = keys.get(key)
        if entry is None:
            out.append(f"index.json: born {key} is not a symbol of symbols.json")   # i18n: skip (for the developer)
        elif key in idx["symbols"] or "drawio" in entry:
            out.append(f"{key}: born ours, but with a draw.io record or also under symbols")   # i18n: skip (for the developer)
        elif name in known and (stencil_of(entry.get("style", "")) != canonical(name) or _rest(entry["style"]) != _rest(own_style(entry["style"], name))):
            out.append(f"{key}: 'style' is not the compiled {name}.xml — run gen/make_stencils.py")   # i18n: skip (for the developer)
    for key, name in idx["bubbles"].items():
        st, old = sym["bubble"].get(key, ""), sym["bubble"].get(BUBBLE_DRAWIO[key], "")
        if name in known and (not old or stencil_of(st) != canonical(name) or _rest(st) != _rest(own_style(old, name))):
            out.append(f"bubble {key}: not the compiled {name}.xml — run gen/make_stencils.py")   # i18n: skip (for the developer)
    for key, entry in keys.items():
        if "own" in entry:
            out.append(f"{key}: the field 'own' of 0.15.17 is still there — run gen/make_stencils.py")   # i18n: skip (for the developer)
        if "drawio" in entry and key not in idx["symbols"]:
            out.append(f"{key}: 'drawio' without a stencil in index.json")   # i18n: skip (for the developer)
    for st in drawn_styles(sym):
        m = re.search(r"shape=(mxgraph\.[^;]*)", st)
        if m:
            out.append(f"a style draws the draw.io shape {m[1]}: a stencil of ours is missing")   # i18n: skip (for the developer)
    return out


def _rest(style: str) -> list:
    return [p for p in (style or "").split(";") if p and not p.startswith("shape=")]


# ---------------------------------------------------------------- the outline of a stencil, to tell where a nozzle falls

def _arc_points(x0, y0, rx, ry, rot, large, sweep, x1, y1, n=24):
    """Points of an SVG elliptical arc (endpoint form), x0,y0 excluded."""
    import math
    if rx == 0 or ry == 0 or (x0 == x1 and y0 == y1):
        return [(x1, y1)]
    phi = math.radians(rot)
    cp, sp = math.cos(phi), math.sin(phi)
    dx, dy = (x0 - x1) / 2, (y0 - y1) / 2
    x1p, y1p = cp * dx + sp * dy, -sp * dx + cp * dy
    rx, ry = abs(rx), abs(ry)
    lam = (x1p / rx) ** 2 + (y1p / ry) ** 2
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    co = math.sqrt(max(0.0, num / den)) * (-1 if large == sweep else 1)
    cxp, cyp = co * rx * y1p / ry, -co * ry * x1p / rx
    cx, cy = cp * cxp - sp * cyp + (x0 + x1) / 2, sp * cxp + cp * cyp + (y0 + y1) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a
    t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    out = []
    for i in range(1, n + 1):
        t = t1 + dt * i / n
        out.append((cx + rx * math.cos(t) * cp - ry * math.sin(t) * sp, cy + rx * math.cos(t) * sp + ry * math.sin(t) * cp))
    return out


def outline(name: str) -> list:
    """The strokes of a stencil as segments [(x1, y1, x2, y2)] in px of the symbol (curves and arcs as short segments).
    Only what is stroked or filled counts; text does not."""
    segs = []
    for node in root(name).iter():
        tag = node.tag
        g = {k: float(v) for k, v in node.attrib.items() if re.fullmatch(r"-?\d+(\.\d+)?", v or "")}
        if tag == "path":
            pts, start, cur = [], None, None
            for step in node:
                a = {k: float(v) for k, v in step.attrib.items()}
                if step.tag == "move":
                    cur = start = (a["x"], a["y"])
                    pts.append([cur])
                elif step.tag == "line":
                    cur = (a["x"], a["y"])
                    pts[-1].append(cur)
                elif step.tag == "quad":
                    p0 = cur
                    for i in range(1, 17):
                        t = i / 16
                        pts[-1].append(((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * a["x1"] + t * t * a["x2"],
                                        (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * a["y1"] + t * t * a["y2"]))
                    cur = (a["x2"], a["y2"])
                elif step.tag == "curve":
                    p0 = cur
                    for i in range(1, 25):
                        t = i / 24
                        u = 1 - t
                        pts[-1].append((u ** 3 * p0[0] + 3 * u * u * t * a["x1"] + 3 * u * t * t * a["x2"] + t ** 3 * a["x3"],
                                        u ** 3 * p0[1] + 3 * u * u * t * a["y1"] + 3 * u * t * t * a["y2"] + t ** 3 * a["y3"]))
                    cur = (a["x3"], a["y3"])
                elif step.tag == "arc":
                    pts[-1].extend(_arc_points(cur[0], cur[1], a["rx"], a["ry"], a["x-axis-rotation"], int(a["large-arc-flag"]),
                                               int(a["sweep-flag"]), a["x"], a["y"]))
                    cur = (a["x"], a["y"])
                elif step.tag == "close" and start is not None:
                    pts[-1].append(start)
                    cur = start
            for poly in pts:
                segs += [(p[0], p[1], q[0], q[1]) for p, q in zip(poly, poly[1:])]
        elif tag in ("rect", "roundrect"):
            x, y, w, h = g["x"], g["y"], g["w"], g["h"]
            c = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
            segs += [(p[0], p[1], q[0], q[1]) for p, q in zip(c, c[1:])]
        elif tag == "ellipse":
            import math
            x, y, w, h = g["x"], g["y"], g["w"], g["h"]
            c = [(x + w / 2 + w / 2 * math.cos(2 * math.pi * i / 72), y + h / 2 + h / 2 * math.sin(2 * math.pi * i / 72)) for i in range(73)]
            segs += [(p[0], p[1], q[0], q[1]) for p, q in zip(c, c[1:])]
    return segs


def distance(segs: list, x: float, y: float) -> float:
    """How far the point is from the nearest stroke (px)."""
    best = float("inf")
    for x1, y1, x2, y2 in segs:
        dx, dy = x2 - x1, y2 - y1
        n = dx * dx + dy * dy
        t = 0.0 if n == 0 else max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / n))
        px, py = x1 + t * dx - x, y1 + t * dy - y
        best = min(best, (px * px + py * py) ** 0.5)
    return best
