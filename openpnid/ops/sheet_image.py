"""0.16.63 (issue #36): an AI can look at a sheet of the P&ID — the operation `sheet_image` draws a page of the drawing as a PNG (all
of it, or the area around a tag) the way the dashboard draws it (mxGraph with our symbols, offline, through Playwright and Chromium)
and lists what overlaps: a symbol on a symbol, a text on a text, a line through a box that is not one of its ends. Nothing in the
project changes: the image goes to the temporary folder of the computer. Through the MCP server the image itself is in the answer."""

from __future__ import annotations

import json
import re
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from ..i18n import _
from .core import OpError, op

BORDER = 10
MAX_SIDE = 6000             # px of the image: a larger page is drawn at a smaller scale
OBJ_RE = re.compile(r"^(o:[^:]+|i:\d+:[^:]+|t:[^:]+:[^:]+|b:[^:]+:[^:]+)$")      # a symbol (plain, instance, TYP page) or an end box
TEXT_RE = re.compile(r"^(tg|nm):")


def drawings(root: Path, config: dict) -> list[Path]:
    d = Path(root) / (config.get("paths") or {}).get("pid", "03_schematics/pid")
    return sorted(p for p in d.glob("*.drawio") if p.is_file()) if d.is_dir() else []


def find_page(files: list[Path], sheet: str):
    """(file, diagram element, page id, drawing number) of the page whose id, drawing number or name is `sheet`; None when not there."""
    from ..pid.pid_drawio import diagram_root
    want = str(sheet or "").strip().lower()
    pages = []
    for f in files:
        try:
            tree = ET.parse(f)
        except (OSError, ET.ParseError):
            continue
        for d in tree.getroot().iter("diagram"):
            root = diagram_root(d)
            if root is None:
                continue
            cell0 = root.find("./object[@id='0']")
            dno = (cell0.get("drawing_no") if cell0 is not None else "") or ""
            pages.append((f, d, root, str(d.get("id") or ""), dno, str(d.get("name") or "")))
    for p in pages:
        if want in (p[3].lower(), p[4].lower(), p[5].lower()):
            return p, pages
    return None, pages


def geometry(root: ET.Element) -> dict:
    """{'objects': {id: rect}, 'texts': {id: rect}, 'edges': [(id, source, target, points)], 'all': {id: rect}} of a page, in absolute
    px of the page (a child — a nozzle, a text of a group — relative to its parent)."""
    from ..pid.pid_drawio import LAYER_IDS
    cells = {}
    for el in root:
        cid = el.get("id")
        cell = el.find("mxCell") if el.tag == "object" else el
        if cid is not None and cell is not None:
            cells[cid] = cell
    tops = LAYER_IDS | {"0", "1"}
    memo: dict = {}

    def absolute(cid, depth=0):
        if cid in memo:
            return memo[cid]
        cell = cells.get(cid)
        g = cell.find("mxGeometry") if cell is not None else None
        if cell is None or g is None or cell.get("vertex") != "1" or g.get("relative") == "1" or depth > 8:
            memo[cid] = None
            return None
        x, y = float(g.get("x", 0) or 0), float(g.get("y", 0) or 0)
        par = cell.get("parent")
        if par not in tops and par in cells:
            pr = absolute(par, depth + 1)
            if pr is not None:
                x, y = x + pr[0], y + pr[1]
        memo[cid] = (x, y, float(g.get("width", 0) or 0), float(g.get("height", 0) or 0))
        return memo[cid]
    out = {"objects": {}, "texts": {}, "edges": [], "all": {}}
    for cid, cell in cells.items():
        if cell.get("edge") == "1":
            g = cell.find("mxGeometry")
            pts = [(float(q.get("x", 0)), float(q.get("y", 0))) for q in g.findall("./Array[@as='points']/mxPoint")] if g is not None else []
            out["edges"].append((cid, cell.get("source") or "", cell.get("target") or "", pts))
            continue
        r = absolute(cid)
        if r is None:
            continue
        out["all"][cid] = r
        if OBJ_RE.match(cid) and cell.get("parent") in tops:
            out["objects"][cid] = r
        elif TEXT_RE.match(cid):
            out["texts"][cid] = r
    return out


def _overlap(a, b, margin: float = 1.0) -> bool:
    return a[0] + margin < b[0] + b[2] and b[0] + margin < a[0] + a[2] and a[1] + margin < b[1] + b[3] and b[1] + margin < a[1] + a[3]


def _seg_box(p, q, r) -> bool:
    """The segment p-q crosses the inside of the box r (x, y, w, h), shrunk by 2 px."""
    x1, y1, x2, y2 = r[0] + 2, r[1] + 2, r[0] + r[2] - 2, r[1] + r[3] - 2
    if x2 <= x1 or y2 <= y1:
        return False
    steps = max(2, int((abs(q[0] - p[0]) + abs(q[1] - p[1])) / 4))
    for i in range(steps + 1):
        t = i / steps
        x, y = p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t
        if x1 < x < x2 and y1 < y < y2:
            return True
    return False


def overlaps(geo: dict, area: tuple | None = None) -> list[dict]:
    """What covers what on the page (only inside `area`, when given)."""
    def inside(r):
        return area is None or _overlap(r, area, 0)
    out = []
    objs = [(k, r) for k, r in geo["objects"].items() if inside(r)]
    for i, (a, ra) in enumerate(objs):
        for b, rb in objs[i + 1:]:
            if _overlap(ra, rb, 2):
                out.append({"kind": "symbol on symbol", "ids": [a, b]})
    texts = [(k, r) for k, r in geo["texts"].items() if inside(r)]
    for i, (a, ra) in enumerate(texts):
        for b, rb in texts[i + 1:]:
            if _overlap(ra, rb, 1):
                out.append({"kind": "text on text", "ids": [a, b]})

    def owner(end: str) -> str:
        parts = end.split(":")
        for n in range(len(parts), 0, -1):
            k = ":".join(parts[:n])
            if k in geo["objects"]:
                return k
        return end

    def centre(end: str):
        r = geo["all"].get(end) or geo["objects"].get(owner(end))
        return (r[0] + r[2] / 2, r[1] + r[3] / 2) if r else None
    for eid, src, dst, pts in geo["edges"]:
        a, b = centre(src), centre(dst)
        if a is None or b is None:
            continue
        poly = [a] + pts + [b]
        ends = {owner(src), owner(dst)}
        for k, r in objs:
            if k in ends:
                continue
            if any(_seg_box(poly[i], poly[i + 1], r) for i in range(len(poly) - 1)):
                out.append({"kind": "line through a box", "ids": [eid, k]})
    return out


def boxes_of(root: ET.Element, geo: dict, area: tuple | None = None) -> list[dict]:
    """0.17.3: where every object is, in px of the page (the coordinates of sheet_place and line_route): symbols, taps, end boxes,
    connectors with their box, and the centre of every nozzle inside its symbol's entry."""
    out, by = [], {}
    kinds = ("sub_equipment", "tap", "terminal", "offpage", "offpage_signal", "port")
    for e in root.iter("object"):
        cid = e.get("id") or ""
        r = geo["all"].get(cid)
        if r is None or (area is not None and not _overlap(r, area, 0)):
            continue
        if e.get("p15_type") in kinds:
            by[cid] = {"id": cid, "ref": e.get("p15_ref") or "", "class": e.get("pid_class") or e.get("p15_type"),
                       "x": round(r[0], 1), "y": round(r[1], 1), "w": round(r[2], 1), "h": round(r[3], 1)}
            out.append(by[cid])
    for e in root.iter("object"):
        cid = e.get("id") or ""
        if e.get("p15_type") == "nozzle" and cid.rsplit(":", 1)[0] in by and cid in geo["all"]:
            r = geo["all"][cid]
            by[cid.rsplit(":", 1)[0]].setdefault("nozzles", {})[cid.rsplit(":", 1)[1]] = [round(r[0] + r[2] / 2, 1), round(r[1] + r[3] / 2, 1)]
    return out


def _cut(root: ET.Element, geo: dict, area: tuple) -> ET.Element:
    """A copy of the page with only what is in `area`: the layers, the objects and texts that touch it (with their children) and the
    lines with an end among them."""
    keep_v = {k for k, r in geo["all"].items() if _overlap(r, area, 0)}
    out = ET.Element("root")
    kept = set()
    for el in root:
        cid = el.get("id") or ""
        cell = el.find("mxCell") if el.tag == "object" else el
        if cell is None:
            continue
        par = cell.get("parent") or ""
        if cid in ("0",) or par == "0":
            out.append(el); kept.add(cid)
        elif cell.get("vertex") == "1" and cid in keep_v and par != "sheet":      # not the frame nor the title block
            out.append(el); kept.add(cid)
    for el in root:
        cid = el.get("id") or ""
        cell = el.find("mxCell") if el.tag == "object" else el
        if cell is None or cid in kept or cell.get("edge") != "1":
            continue
        ends = [cell.get("source") or "", cell.get("target") or ""]
        if any(e in kept or e.rsplit(":", 1)[0] in kept for e in ends if e):
            for e in ends:                         # an end outside the area is still drawn, so that the line has its two ends
                if e and e not in kept:
                    hit = next((x for x in root if x.get("id") == e), None)
                    if hit is not None:
                        out.append(hit); kept.add(e)
                    owner = e.rsplit(":", 1)[0]
                    hit = next((x for x in root if x.get("id") == owner), None)
                    if hit is not None and owner not in kept:
                        out.append(hit); kept.add(owner)
            out.append(el); kept.add(cid)
    return out


def _model_xml(root: ET.Element) -> str:
    model = ET.Element("mxGraphModel")
    model.append(root)
    return ET.tostring(model, encoding="unicode")


def render(xml: str, out: Path, scale: float, clip: tuple | None) -> None:
    """The page drawn by mxGraph with our symbols (the way the dashboard draws), cut to `clip` (x, y, w, h in px of the page)."""
    from playwright.sync_api import sync_playwright
    from ..pid import own_symbols as osy
    static = Path(__file__).resolve().parent.parent / "webui" / "static"
    js = r"""(args) => new XMLSerializer().serializeToString(window.OpenPnIDDraw.svgOf(args.xml, 1e9, 1e9, args.scale, document, args.border))"""
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1200, "height": 800}, device_scale_factor=1)
            page.set_content("<html><body style='margin:0;background:#fff'><script>window.mxLoadResources=false;window.mxLoadStylesheets=false;"
                             "</script></body></html>")
            page.add_script_tag(path=str(static / "mxgraph" / "mxClient.min.js"))
            page.add_script_tag(content=osy.stencils_js(json.loads(osy.SYMBOLS.read_text(encoding="utf-8"))))
            page.add_script_tag(path=str(static / "symprev.js"))
            svg = page.evaluate(js, {"xml": xml, "scale": scale, "border": BORDER})
            page.set_content(f"<html><body style='margin:0;background:#fff'><div id='s' style='display:inline-block'>{svg}</div></body></html>")
            if clip:
                page.screenshot(path=str(out), clip={"x": clip[0], "y": clip[1], "width": clip[2], "height": clip[3]}, full_page=True)
            else:
                page.locator("#s").screenshot(path=str(out))
        finally:
            browser.close()


@op("sheet_image", "read", "0.16.63 (issue #36): look at a sheet of the P&ID — a PNG of the page (or of the area around a tag) drawn as the "
                           "dashboard draws it, its path, and the list of what overlaps there: a symbol on a symbol, a text on a text, a line "
                           "through a box that is not one of its ends (with the ids); and the box of every object with the centre of its nozzles, in px of "
                           "the page: the coordinates of sheet_place and line_route. Nothing in the project changes; through the MCP server the "
                           "image itself is in the answer. Needs Playwright with Chromium on this computer: without them the answer says what to "
                           "install (the list of overlaps comes anyway). Use it after every Generate that placed something new, before telling "
                           "the user that it is done.", group="read",
    params={"sheet": {"type": "string", "description": "the page: its id (pid-30010, inst-2, typ-EVAP_STAGE), its drawing number or its name; `sheets` lists them"},
            "tag": {"type": "string", "description": "centre the image on this object (a tag, or an id of the page such as i:2:pump)"},
            "size": {"type": "integer", "description": "with tag: the side of the area in px of the page (default 600)"},
            "scale": {"type": "number", "description": "the scale of the image (default 1; a large page is drawn smaller)"}},
    required=("sheet",))
def sheet_image(ws, p, preview):
    files = drawings(ws.root, ws.db.config)
    if not files:
        raise OpError("unknown_sheet", _("the P&ID has not been generated yet: generate first"))
    hit, pages = find_page(files, p["sheet"])
    if hit is None:
        raise OpError("unknown_sheet", _("no page '{sheet}' in the P&ID — pages: {list}").format(
            sheet=p["sheet"], list=", ".join(f"{q[3]} ({q[4]})" if q[4] else q[3] for q in pages) or "-"))
    f, _diag, root, pid, dno, name = hit
    geo = geometry(root)
    area = None
    tag = str(p.get("tag") or "").strip()
    if tag:
        key = tag if tag in geo["all"] else next((k for k in (f"o:{tag}",) if k in geo["all"]), None)
        if key is None:
            key = next((k for k in geo["objects"] if k.split(":")[-1] == tag), None)
        if key is None:
            from .. import db as _db  # noqa: F401
            row = ws.db.rows("SELECT e.id AS eid, se.role FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
                             "WHERE t.tag15p = ? AND e.typical_code IS NOT NULL", (tag,))
            if row and f"i:{row[0]['eid']}:{row[0]['role']}" in geo["all"]:
                key = f"i:{row[0]['eid']}:{row[0]['role']}"
        if key is None:
            raise OpError("unknown_tag", _("{tag} is not drawn on {sheet}").format(tag=tag, sheet=pid))
        r = geo["all"][key]
        side = float(p.get("size") or 600)
        area = (r[0] + r[2] / 2 - side / 2, r[1] + r[3] / 2 - side / 2, side, side)
    found = overlaps(geo, area)
    data = {"sheet": pid, "drawing_no": dno, "file": f.relative_to(ws.root).as_posix(), "overlaps": found, "image": None,
            "objects": boxes_of(root, geo, area)}
    warnings = []
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        warnings.append(_("no picture: Playwright with Chromium is not installed on this computer (pip install playwright, then playwright install "
                          "chromium) — the list of overlaps is complete without it"))
        return {"data": data, "warnings": warnings}
    xs = [r[0] for r in geo["all"].values()] + [0.0]
    ys = [r[1] for r in geo["all"].values()] + [0.0]
    xe = [r[0] + r[2] for r in geo["all"].values()] + [1.0]
    ye = [r[1] + r[3] for r in geo["all"].values()] + [1.0]
    scale = float(p.get("scale") or 1.0)
    big = max(max(xe) - min(xs), max(ye) - min(ys)) * scale
    if big > MAX_SIDE and not area:
        scale = scale * MAX_SIDE / big
        warnings.append(_("the page is large: drawn at the scale {scale:.2f}").format(scale=scale))
    clip = None
    if area:                                       # only what is in the area is drawn: the picture is the area
        root = _cut(root, geo, area)
    else:
        layer = next((c.get("id") for c in root if c.get("parent") == "0"), None)
        if layer:                                  # the whole page from its top left corner
            marker = ET.SubElement(root, "mxCell", id="p15-sheet-image-origin", value="", style="fillColor=none;strokeColor=none;", vertex="1", parent=layer)
            ET.SubElement(marker, "mxGeometry", x="0", y="0", width="1", height="1", **{"as": "geometry"})
    out_dir = Path(tempfile.gettempdir()) / "openpnid-sheet-images"
    out_dir.mkdir(parents=True, exist_ok=True)
    code = str(ws.db.config.get("project", {}).get("code") or ws.root.name)
    out = out_dir / f"{time.strftime('%Y%m%d_%H%M%S')}_{re.sub(r'[^A-Za-z0-9_-]+', '_', code)}_{re.sub(r'[^A-Za-z0-9_-]+', '_', pid)}{'_' + re.sub(r'[^A-Za-z0-9_-]+', '_', tag) if tag else ''}.png"
    try:
        render(_model_xml(root), out, scale, None)
    except Exception as e:      # noqa: BLE001 — Chromium missing or not starting: the overlaps still come
        warnings.append(_("no picture: the browser could not draw it ({error}) — playwright install chromium").format(error=str(e).splitlines()[0][:200]))
        return {"data": data, "warnings": warnings}
    data["image"] = out.as_posix()
    return {"data": data, "warnings": warnings}
