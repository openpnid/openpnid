"""A .drawio file as one PNG image (its pages one under the other).

    python3 gen/drawio_png.py <file.drawio> <image.png> [scale]
    python3 gen/drawio_png.py --drawio <drawio>/src/main/webapp/js <file.drawio> <image.png> [scale]

By default drawn as the dashboard draws: mxGraph (openpnid/webui/static/mxgraph) with the stencils of our symbols — offline.
Shapes of the draw.io libraries (the left side of the sheet of gen/symbol_review.py own) are not in mxGraph: with --drawio and
a clone of https://github.com/jgraph/drawio the viewer of draw.io draws the file instead (viewer-static.min.js + stencils.min.js).
Needs Playwright with Chromium. Made for the review sheets (gen/symbol_review.py make / own), uncompressed .drawio files.
An image taller than 8000 px may not be accepted everywhere: split the sheet or use a smaller scale.
"""
from __future__ import annotations

import base64
import json
import sys
import urllib.parse
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from openpnid.pid import own_symbols as osy                 # noqa: E402

STATIC = REPO / "openpnid" / "webui" / "static"
DRAWIO = r"""
(args) => args.pages.map((xml) => {
  const div = document.createElement('div'); document.body.appendChild(div);
  const g = new Graph(div); g.setEnabled(false);
  const doc = mxUtils.parseXml(xml);
  new mxCodec(doc).decode(doc.documentElement, g.getModel());
  const svg = g.getSvg('#ffffff', args.scale, 10, false, null, true, null, null, null, null, null, 'light');
  const s = new XMLSerializer().serializeToString(svg); g.destroy(); div.remove(); return s;
})
"""
OURS = r"""
(args) => args.pages.map((xml) => new XMLSerializer().serializeToString(window.OpenPnIDDraw.svgOf(xml, 1e9, 1e9, args.scale, document, 10)))
"""


def pages(path: Path) -> list:
    out = []
    for diag in ET.parse(path).getroot().iter("diagram"):
        model = diag.find("mxGraphModel")
        if model is not None:
            out.append(ET.tostring(model, encoding="unicode"))
        elif (diag.text or "").strip():                       # a compressed page (draw.io saved it)
            raw = zlib.decompress(base64.b64decode(diag.text.strip()), -15).decode("utf-8")
            out.append(urllib.parse.unquote(raw))
    return out


def main(argv: list) -> int:
    args = argv[1:]
    drawio = None
    if args[:1] == ["--drawio"] and len(args) >= 2:
        drawio, args = Path(args[1]), args[2:]
    if len(args) not in (2, 3):
        print(__doc__)
        return 2
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright is not installed: pip install playwright; playwright install chromium")
        return 1
    scale = float(args[2]) if len(args) == 3 else 1.0
    src = pages(Path(args[0]))
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1200, "height": 800}, device_scale_factor=1)
        page.set_content("<html><body style='margin:0;background:#fff'><script>window.STENCIL_PATH='stencils';window.SHAPES_PATH='shapes';"
                         "window.mxLoadResources=false;window.mxLoadStylesheets=false;</script></body></html>")
        if drawio:
            for f in ("viewer-static.min.js", "stencils.min.js"):
                page.add_script_tag(path=str(drawio / f))
            js = DRAWIO
        else:
            page.add_script_tag(path=str(STATIC / "mxgraph" / "mxClient.min.js"))
            page.add_script_tag(content=osy.stencils_js(json.loads(osy.SYMBOLS.read_text(encoding="utf-8"))))
            page.add_script_tag(path=str(STATIC / "symprev.js"))
            js = OURS
        svgs = page.evaluate(js, {"pages": src, "scale": scale})
        page.set_content("<html><body style='margin:0;background:#fff'>" + "".join(f"<div style='border-bottom:2px solid #999'>{s}</div>" for s in svgs) + "</body></html>")
        page.screenshot(path=args[1], full_page=True)
        browser.close()
    print(f"{args[1]}: {len(svgs)} page(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
