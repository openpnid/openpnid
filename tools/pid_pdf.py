"""The sheets of a generated P&ID as one PDF, one page per sheet at the size of its format (A3: 420 x 297 mm), drawn as the dashboard
draws (mxGraph with the stencils of our symbols, offline) — for a demo or for a reader to try on, when draw.io desktop is not there
(where it is, the PDF of the program is the one draw.io exports: same page sizes, so the boxes of tools/export_reading_key.py hold for
both). Layers hidden in the drawing stay hidden. Not a command of the program; needs Playwright with Chromium.

    python3 tools/pid_pdf.py <file.drawio> <out.pdf>"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from openpnid.pid import own_symbols as osy   # noqa: E402

STATIC = REPO / "openpnid" / "webui" / "static"
PX_PER_MM = 3.937007874
DRAW = r"""
(args) => args.pages.map((p) => {
  const div = document.createElement('div'); document.body.appendChild(div);
  const graph = new mxGraph(div);
  graph.foldingEnabled = false;
  graph.convertValueToString = function (cell) {
    const v = cell.value;
    if (v && v.nodeType === 1) { return v.getAttribute('label') || ''; }
    return mxGraph.prototype.convertValueToString.apply(this, arguments);
  };
  graph.setEnabled(false); graph.setHtmlLabels(true);
  const ss = graph.getStylesheet(); const v = ss.getDefaultVertexStyle();
  v[mxConstants.STYLE_FILLCOLOR] = '#ffffff'; v[mxConstants.STYLE_STROKECOLOR] = '#000000'; v[mxConstants.STYLE_FONTCOLOR] = '#000000';
  const e = ss.getDefaultEdgeStyle(); e[mxConstants.STYLE_STROKECOLOR] = '#000000';
  const none = {}; none[mxConstants.STYLE_FILLCOLOR] = 'none'; none[mxConstants.STYLE_STROKECOLOR] = 'none';
  ss.putCellStyle('group', none);                                   // the named styles of draw.io the drawings use
  const text = {}; text[mxConstants.STYLE_FILLCOLOR] = 'none'; text[mxConstants.STYLE_STROKECOLOR] = 'none';
  text[mxConstants.STYLE_ALIGN] = 'left'; text[mxConstants.STYLE_VERTICAL_ALIGN] = 'top'; ss.putCellStyle('text', text);
  const x = mxUtils.parseXml(p.xml); new mxCodec(x).decode(x.documentElement, graph.getModel());
  const NS = mxConstants.NS_SVG; const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('width', p.wmm + 'mm'); svg.setAttribute('height', p.hmm + 'mm');
  svg.setAttribute('viewBox', '0 0 ' + p.w + ' ' + p.h);
  const g = document.createElementNS(NS, 'g'); svg.appendChild(g);
  const canvas = new mxSvgCanvas2D(g);
  new mxImageExport().drawState(graph.getView().getState(graph.getModel().getRoot()), canvas);
  const out = new XMLSerializer().serializeToString(svg); graph.destroy(); div.remove(); return out;
})
"""


def sheets(drawing: Path) -> list:
    out = []
    for d in ET.parse(drawing).getroot().iter("diagram"):
        m = d.find("mxGraphModel")
        if m is None or not (d.get("id") or "").startswith(("pid-", "inst-")):
            continue
        w, h = float(m.get("pageWidth")), float(m.get("pageHeight"))
        c0 = m.find("root/object[@id='0']")
        data = dict(c0.attrib) if c0 is not None else {}
        for e in m.iter():                               # the placeholders of the title block, as draw.io fills them (%title%)
            for k in ("label", "value"):
                if "%" in (e.get(k) or ""):
                    e.set(k, re.sub(r"%([A-Za-z0-9_]+)%", lambda x: data.get(x[1], ""), e.get(k)))
        out.append({"xml": ET.tostring(m, encoding="unicode"), "w": w, "h": h, "wmm": round(w / PX_PER_MM, 1), "hmm": round(h / PX_PER_MM, 1)})
    return out


def write(drawing: Path, pdf: Path) -> int:
    from playwright.sync_api import sync_playwright
    pages = sheets(drawing)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.set_content("<html><body style='margin:0'><script>window.mxLoadResources=false;window.mxLoadStylesheets=false;</script></body></html>")
        page.add_script_tag(path=str(STATIC / "mxgraph" / "mxClient.min.js"))
        page.add_script_tag(content=osy.stencils_js(json.loads(osy.SYMBOLS.read_text(encoding="utf-8"))))
        page.add_script_tag(path=str(STATIC / "symprev.js"))
        page.evaluate("() => window.OpenPnIDDraw && window.OpenPnIDDraw.ready()")
        page.evaluate("() => { try { window.OpenPnIDDraw.svgOf('<mxGraphModel><root><mxCell id=\"0\"/></root></mxGraphModel>', 10, 10, 1); } catch (e) {} }")
        svgs = page.evaluate(DRAW, {"pages": pages})
        p0 = pages[0]
        css = (f"@page {{ size: {p0['wmm']}mm {p0['hmm']}mm; margin: 0 }} body {{ margin: 0 }} "
               ".s { page-break-after: always; overflow: hidden } .s:last-child { page-break-after: auto }")
        body = "".join(f"<div class='s' style='width:{p['wmm']}mm;height:{p['hmm']}mm'>{s}</div>" for p, s in zip(pages, svgs))
        page.set_content(f"<html><head><style>{css}</style></head><body>{body}</body></html>")
        page.pdf(path=str(pdf), width=f"{p0['wmm']}mm", height=f"{p0['hmm']}mm", print_background=True, margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})
        browser.close()
    return len(pages)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    n = write(Path(sys.argv[1]), Path(sys.argv[2]))
    print(f"{sys.argv[2]}: {n} sheet(s)")
