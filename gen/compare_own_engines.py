"""Does the dashboard draw our symbols as draw.io does? (0.15.17, 0.15.18) Not part of the program: a check to run when mxGraph,
draw.io or the stencils change.

    python3 gen/compare_own_engines.py <drawio>/src/main/webapp/js [out folder]

<drawio>: a clone of https://github.com/jgraph/drawio (a sparse checkout of src/main/webapp/js is enough). Needs Playwright with
Chromium. Offline once the clone is there.

Two sets of drawings, each made twice:
  symbols   every stencil symbols.json draws (ours and the 7 written before), one cell at its size, the common style;
  previews  the preview of an item of every class and variant (pid/preview.object_model: the symbol, its nozzles with their
            names where Generate puts them, the tag and the name) and the three bubbles;
  A  the draw.io exporter — app.min.js + stencils.min.js + shapes-14-6-5.min.js, Graph.getSvg (what export3.html does);
  B  the dashboard — static/mxgraph/mxClient.min.js (mxGraph 4.2.2), /static/symbol-stencils.js and static/symprev.js
     (window.OpenPnIDDraw.svgOf: mxImageExport on an mxSvgCanvas2D).
They are compared on what draws: the elements path, ellipse, rect… with their attributes, and the texts. The SVG around them
(root, size, data-cell-id, pointer-events) is written differently by the two programs and is not compared, and so is the plain-text copy draw.io puts after each text
for the programs that cannot show HTML in an SVG; the style draw.io
adds to each element for its dark mode (style="fill: light-dark(…)") is left out, and so are the invisible rectangles draw.io
writes under a text cell (no fill, no stroke: where it can be clicked). The differences are
printed; with an out folder the SVGs are written there too.
"""
from __future__ import annotations

import html
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "gen"))
from openpnid.pid import own_symbols as osy                 # noqa: E402
from openpnid.pid.colors import load_symbols                # noqa: E402
from openpnid.pid.preview import object_model               # noqa: E402

STATIC = REPO / "openpnid" / "webui" / "static"
SVGNS = "{http://www.w3.org/2000/svg}"
BORDER = 4
DRAWIO = r"""
(items) => items.map((xml) => {
  const div = document.createElement('div'); document.body.appendChild(div);
  const g = new Graph(div); g.setEnabled(false);
  const doc = mxUtils.parseXml(xml);
  new mxCodec(doc).decode(doc.documentElement, g.getModel());
  const svg = g.getSvg(null, 1, BORDER, false, null, true, null, null, null, null, null, 'light');
  const s = new XMLSerializer().serializeToString(svg); g.destroy(); div.remove(); return s;
})
""".replace("BORDER", str(BORDER))
OURS = r"""
(items) => items.map((xml) => new XMLSerializer().serializeToString(window.OpenPnIDDraw.svgOf(xml, 1e6, 1e6, 1, document, BORDER)))
""".replace("BORDER", str(BORDER))
LIGHT_DARK = re.compile(r"^\s*((fill|stroke|color)\s*:\s*light-dark\([^;]*\)\s*;?\s*)+$")
SHAPES = ("path", "ellipse", "rect", "circle", "line", "polyline", "polygon")


def _model(cells: str) -> str:
    return '<mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>' + cells + "</root></mxGraphModel>"


def symbols() -> list:
    """(label, xml) of every stencil alone, at the size of a symbol that draws it."""
    sym = load_symbols()
    out, seen = [], set()
    entries = list(osy._entries(sym)) + [(f"bubble.{k}", {"style": sym["bubble"][k], "size": sym["bubble"]["size"]})
                                         for k in ("style", "style_plc", "style_loop")]
    for key, entry in entries:
        m = re.search(r"shape=(stencil\([^)]*\))", entry.get("style", ""))
        if not m or m[1] in seen:
            continue
        seen.add(m[1])
        w, h = entry.get("size") or sym["classes"][key.split(".")[0]].get("size") or [40, 40]
        label = re.search(r'name="([^"]+)"', osy.decode(m[1][8:-1]))
        cell = (f'<mxCell id="2" value="" vertex="1" parent="1" style="{html.escape(sym["style_common"] + entry["style"])}">'
                f'<mxGeometry x="0" y="0" width="{w}" height="{h}" as="geometry"/></mxCell>')
        out.append((label[1] if label else key, _model(cell)))
    return out


def previews() -> list:
    """(label, xml) of the preview of an item of every class and variant (its catalog nozzles) and of the three bubbles."""
    import symbol_review as sr
    _sym, todo = sr.cells()
    out = []
    for cls, var, _spec, comps in todo:
        noz = [{"name": c["name"], "role": c["role"], "kind": "nozzle", "direction": c["direction"], "description": c["description"]}
               for c in comps if c["kind"] == "nozzle"]
        out.append((f"preview {cls}{'.' + var if var else ''}", _framed(object_model(cls, {"symbol": var} if var else {}, noz, "Item name", "10010XX001"))))
    for cls, tag in (("TT", "10010TT001"), ("CALC", "10010FY001"), ("LOOP", "10010TIC001")):
        out.append((f"preview {cls}", _framed(object_model(cls, {}, [], "Item name", tag))))
    return out


FRAME = ('<mxCell id="frame" value="" vertex="1" parent="1" style="fillColor=none;strokeColor=none;">'
         '<mxGeometry x="-20" y="-20" width="320" height="320" as="geometry"/></mxCell>')


def _framed(xml: str) -> str:
    """An invisible cell around the drawing: the two programs measure the texts differently, so the bounds of the drawing (and
    with them the place of everything in the SVG) would differ by a pixel; with the frame (larger than any of them) both start at its corner."""
    return xml.replace('<mxCell id="1" parent="0" />', '<mxCell id="1" parent="0" />' + FRAME, 1).replace(
        '<mxCell id="1" parent="0"/>', '<mxCell id="1" parent="0"/>' + FRAME, 1)


def run(scripts: list, js: str, data: list, setup: str = "") -> list:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        p = b.new_page()
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.set_content("<html><body><script>" + setup + "</script></body></html>")
        for f in scripts:
            if isinstance(f, Path):
                p.add_script_tag(path=str(f))
            else:
                p.add_script_tag(content=f)
        res = p.evaluate(js, data)
        b.close()
    if errors:
        print("JavaScript errors:", errors[:3])
    return res


NUM = re.compile(r"-?\d+\.\d+")


def drawing(svg: str, rounded: bool = False) -> tuple:
    """(shapes, texts, dark): the drawing elements with their attributes in order, the texts in order, and how many elements
    carry draw.io's dark-mode style (left out of their attributes). rounded: every number with two decimals at most, as draw.io
    writes them (mxGraph 4.2.2 writes the radius of an ellipse unrounded)."""
    root = ET.fromstring(svg)
    shapes, texts, dark = [], [], 0
    fallback = set()                                      # draw.io: <switch><foreignObject/><a><text>…</text></a></switch>
    for sw in root.iter(f"{SVGNS}switch"):
        for child in list(sw)[1:]:
            fallback.update(id(e) for e in child.iter())
    for el in root.iter():
        if id(el) in fallback:
            continue
        tag = el.tag.replace(SVGNS, "").split("}")[-1]
        if tag in SHAPES:
            attrs = {k: v for k, v in el.attrib.items() if k != "pointer-events"}
            if LIGHT_DARK.match(attrs.get("style", "")):
                del attrs["style"]
                dark += 1
            if attrs.get("fill") == "none" and attrs.get("stroke") == "none":
                continue                                  # draw.io's invisible area of a text cell (where it can be clicked)
            if rounded:
                attrs = {k: NUM.sub(lambda m: f"{float(m[0]):.2f}".rstrip("0").rstrip("."), v) for k, v in attrs.items()}
            shapes.append((tag, tuple(sorted(attrs.items()))))
        elif tag == "foreignObject" or tag == "text":
            texts.append(" ".join("".join(el.itertext()).split()))
    return shapes, texts, dark


def main(argv: list) -> int:
    if len(argv) not in (2, 3):
        print(__doc__)
        return 2
    js = Path(argv[1])
    out = Path(argv[2]) if len(argv) == 3 else None
    items = symbols() + previews()
    xmls = [x for _l, x in items]
    cfg = "window.STENCIL_PATH='stencils';window.SHAPES_PATH='shapes';window.mxLoadResources=false;window.mxLoadStylesheets=false;"
    a = run([js / "app.min.js", js / "stencils.min.js", js / "shapes-14-6-5.min.js"], DRAWIO, xmls, cfg)
    sym = json.loads(osy.SYMBOLS.read_text(encoding="utf-8"))
    b = run([STATIC / "mxgraph" / "mxClient.min.js", osy.stencils_js(sym), STATIC / "symprev.js"], OURS, xmls,
            "window.mxLoadResources=false;window.mxLoadStylesheets=false;")
    same = texts_differ = 0
    differ, only_rounding = [], []
    for (label, _x), sa, sb in zip(items, a, b):
        if out:
            out.mkdir(parents=True, exist_ok=True)
            safe = re.sub(r"[^\w.-]+", "_", label)
            (out / f"{safe}.drawio.svg").write_text(sa, encoding="utf-8")
            (out / f"{safe}.mxgraph.svg").write_text(sb, encoding="utf-8")
        (da, ta, _dk), (db, tb, _dk2) = drawing(sa), drawing(sb)
        if da != db and drawing(sa, True)[0] == drawing(sb, True)[0]:
            only_rounding.append(label)
            da, db = drawing(sa, True)[0], drawing(sb, True)[0]
        if da != db:
            differ.append(label)
            print(f"{label}: the drawing differs ({len(da)} / {len(db)} elements)")
            for x, y in zip(da, db):
                if x != y:
                    print("   draw.io:", x)
                    print("   mxGraph:", y)
                    break
            continue
        same += 1
        if ta != tb:
            texts_differ += 1
            print(f"{label}: the same drawing, the texts differ: {ta} / {tb}")
    n = len(items)
    print(f"{n} drawings ({len(symbols())} symbols, {n - len(symbols())} previews) — the same drawing elements in draw.io and in the "
          f"dashboard: {same} (of which {len(only_rounding)} once the numbers are rounded to two decimals: {', '.join(only_rounding) or '-'}), "
          f"different: {len(differ)}; texts different: {texts_differ}")
    return 0 if not differ and not texts_differ else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
