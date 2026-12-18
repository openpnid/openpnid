"""The preview of a symbol in the form of an item (0.15.16).

While the form is being changed — a nozzle added or taken away, a role changed, another symbol chosen in the box Symbol — the
browser sends the fields it has (not saved) and gets back the drawing of that one object as draw.io would have it in the P&ID:
the symbol of its class and variant, its nozzles with their names where Generate puts them (`place_nozzles`), the tag and the
name under it. The browser draws it with the drawing library that comes with the program (static/mxgraph: mxGraph 4.2.2 and
the stencils of our symbols, 0.15.18; the viewer of draw.io in 0.15.16). Nothing of the database is read here and nothing is
written: the same functions as the generator, on the record of the form.

    object_model(cls, attrs, comps, name, label, instruments)   -> the mxGraphModel XML of the object alone
    box_symbols(cls)                                              -> [(variant, words, style, w, h)] for the box Symbol

Not shown: the lines, the mounted objects, a flip made in draw.io, nozzles dragged by hand in the drawing.
"""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET

from ..db import TAG_RE, norm_role
from . import colors
from . import textsize
from .pid_drawio import place_nozzles, symbol_spec, symbol_style

MARGIN = 30                      # px around the object: the texts under it, the nozzles on its edges


def _comps(comps) -> list[dict]:
    """The nozzles of the record of the form, as place_nozzles wants them (role written as the save will write it)."""
    out = []
    for c in comps or []:
        if not isinstance(c, dict) or (c.get("kind") or "nozzle") != "nozzle" or not str(c.get("name") or "").strip():
            continue
        role = str(c.get("role") or "").strip()
        out.append({"name": str(c["name"]).strip(), "role": norm_role(role) if role else None,
                    "direction": c.get("direction") or None, "description": c.get("description") or ""})
    return out


def object_model(cls: str, attrs: dict, comps, name: str, label: str, instruments=()) -> str:
    sym = colors.load_symbols()
    spec = symbol_spec(sym, cls, attrs if isinstance(attrs, dict) else {})
    model = ET.Element("mxGraphModel")
    root = ET.SubElement(model, "root")
    ET.SubElement(root, "mxCell", id="0")
    ET.SubElement(root, "mxCell", id="1", parent="0")
    instrument = cls in set(instruments or ())
    x = y = MARGIN
    if spec is None:                                 # a bubble: an instrument, a loop
        bw, bh = sym["bubble"]["size"]
        m = TAG_RE.match(label or "")
        letters, number = (m[3], m[4]) if m else (cls or "?", "")
        kind = {"CALC": "style_plc", "LOOP": "style_loop"}.get(cls, "style")
        if len(letters) > 4:
            bw += 8
        text = f"{letters}<br>{number}" if number else html.escape(letters)
        cell = ET.SubElement(root, "mxCell", id="o", value=text, style=sym["bubble"][kind], vertex="1", parent="1")
        ET.SubElement(cell, "mxGeometry", x=f"{x}", y=f"{y}", width=f"{bw}", height=f"{bh}", **{"as": "geometry"})
        w, h = bw, bh
    else:
        w, h = (spec.get("size") or [40, 40])
        cell = ET.SubElement(root, "mxCell", id="o", value="", style=symbol_style(sym, spec, instrument), vertex="1", parent="1")
        ET.SubElement(cell, "mxGeometry", x=f"{x}", y=f"{y}", width=f"{w}", height=f"{h}", **{"as": "geometry"})
        ns = sym["nozzle_size"]
        for k, (c, (fx, fy)) in enumerate(place_nozzles(sym, spec, _comps(comps))):
            n = ET.SubElement(root, "mxCell", id=f"n{k}", value=html.escape(c["name"]), style=sym["nozzle_style"], vertex="1", parent="o")
            ET.SubElement(n, "mxGeometry", x=f"{fx * w - ns / 2:.1f}", y=f"{fy * h - ns / 2:.1f}", width=f"{ns}", height=f"{ns}", **{"as": "geometry"})
    ts = sym.get("text_layers", {})
    colour = sym.get("instrument_color", colors.DEFAULT) if instrument else None
    items = []
    if label and cls != "CAP" and spec is not None:
        items.append(("tg", f"<b>{html.escape(label)}</b>", ts.get("tag", {})))
    if (name or "").strip() and not (spec or {}).get("fitting"):
        items.append(("nm", html.escape(name.strip()), ts.get("name", {})))
    dy = h + 2                                       # where Generate puts the tag, then the name
    for tid, text, st in items:
        style = st.get("style", "text;html=1;align=center;verticalAlign=top;fontSize=8;") + (f"fontColor={colour};" if colour else "")
        tw, th = textsize.style_box(html.unescape(re.sub(r"<[^>]+>", "", text)), style), st.get("h", 10)     # 0.15.63: as Generate
        t = ET.SubElement(root, "mxCell", id=tid, value=text, style=style, vertex="1", parent="1")
        ET.SubElement(t, "mxGeometry", x=f"{x + w / 2 - tw / 2:.1f}", y=f"{y + dy:.1f}", width=f"{tw}", height=f"{th}", **{"as": "geometry"})
        dy += th
    return ET.tostring(model, encoding="unicode")


def box_symbols(cls: str) -> list[tuple]:
    """The symbols of the box Symbol of a class, to be drawn by the browser: [(variant, words, style, w, h)]."""
    from .previews import choices
    sym = colors.load_symbols()
    out = []
    for v, words in choices(cls):
        spec = symbol_spec(sym, cls, {"symbol": v} if v else {})
        if spec is None:
            continue
        w, h = spec.get("size") or [40, 40]
        out.append((v, words, sym["style_common"] + spec["style"], w, h))
    return out


SAFE_KEY_RE = re.compile(r"^[\w.-]+$")
