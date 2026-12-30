"""0.17.2 (issue #39): who placed what is on a sheet of the P&ID — `auto` (Generate), `ai` (an operation of an AI) or `person` (moved
in draw.io).

Every symbol of a sheet (objects, terminals, end boxes, connectors, taps) carries `p15_placed` and `p15_at` — the place the program
wrote last, "x,y" in px of the page. At the next Generate a symbol that is no longer at `p15_at` was moved by a person; one without
`p15_at` (a drawing of before 0.17.2) counts as placed by a person too, except what sits in the parking. The routes of the lines and
signals (their waypoints) are kept the same way in the data of the page (`p15_routes` = {edge id: [placed, waypoints]}): draw.io
keeps the attributes of a shape, not those of a plain edge. A route without waypoints is drawn by draw.io itself: `auto`.

0.17.3: on a page the program laid out (firstlayout.py) the page also keeps where the two ends of every route of the program were
(`p15_ends` = {edge id: [x, y, x, y]}). A symbol moved afterwards, by hand or by an operation, leaves the corners of its lines where they
were: at the next Generate those routes — never one of a person or of an AI — are looked for again. A page without `p15_ends` (every
drawing of before) is left as it is.

Generate never moves what a person placed (it never did); the mark says it to an AI, which may move `auto` and `ai` and asks for
`person`. `placed_reset` gives a selection back to the program."""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET

PLACED = ("auto", "ai", "person")
SYMBOL_PREFIXES = ("o:", "t:", "b:", "x:", "xs:", "p:")       # objects, terminals / typical objects, boxes, connectors, taps
ROUTE_PREFIXES = ("l:", "s:")                                  # pieces of the lines, signals
TOLERANCE = 0.5


def _cell(e: ET.Element):
    return e if e.tag == "mxCell" else e.find("mxCell")


def _xy(e: ET.Element):
    """(x, y) of a symbol of the page, None for anything else (a nozzle, a relative cell, a text)."""
    cid = e.get("id") or ""
    if e.tag != "object" or not cid.startswith(SYMBOL_PREFIXES) or e.get("p15_type") == "nozzle":
        return None
    c = _cell(e)
    g = c.find("mxGeometry") if c is not None else None
    if g is None or c.get("vertex") != "1" or g.get("relative") == "1":
        return None
    try:
        return float(g.get("x", 0)), float(g.get("y", 0))
    except ValueError:
        return None


def _parse_at(text):
    try:
        x, y = (float(v) for v in str(text).split(",")[:2])
        return x, y
    except (TypeError, ValueError):
        return None


def _moved(a, b) -> bool:
    return abs(a[0] - b[0]) > TOLERANCE or abs(a[1] - b[1]) > TOLERANCE


def route_sig(c: ET.Element) -> str:
    """The waypoints of an edge as text ('x,y;x,y'), '' when it has none."""
    g = c.find("mxGeometry")
    arr = g.find("Array") if g is not None else None
    if arr is None:
        return ""
    pts = []
    for p in arr.findall("mxPoint"):
        try:
            pts.append(f"{round(float(p.get('x', 0)))},{round(float(p.get('y', 0)))}")
        except ValueError:
            continue
    return ";".join(pts)


def _routes_of(cell0) -> dict:
    try:
        data = json.loads((cell0.get("p15_routes") if cell0 is not None else "") or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def ends_now(root: ET.Element) -> dict:
    """0.17.3: {edge id: [x, y, x, y]} — where the two ends of the lines and signals of a page are (the middle of a nozzle or of a bubble;
    of a connector its outer edge, that does not move when it grows with its text). Not the lines inside an instance block, that follow
    the page of their typical."""
    from .router import PageGeometry
    p = PageGeometry(root)
    width = max([p.box(i)[0] + p.box(i)[2] for i in p.connectors] + [0.0])

    def at(end):
        x, y = p.centre(end)
        if end in p.connectors:
            bx, _by, bw, _bh = p.box(end)
            x = bx if x < width / 2 else bx + bw
        return [round(x, 1), round(y, 1)]
    out = {}
    for e in p.edges:
        c = p.cell[e]
        if e.startswith((*ROUTE_PREFIXES, "m:")) and "p15typline=" not in (c.get("style") or ""):
            out[e] = at(c.get("source")) + at(c.get("target")) + ([route_sig(c)] if e.startswith("m:") else [])     # not in p15_routes
    return out


def ends_of(root: ET.Element) -> dict | None:
    """What the page says of the ends of its routes when the program wrote them; None: a page the program did not lay out."""
    cell0 = root.find("./object[@id='0']")
    try:
        data = json.loads((cell0.get("p15_ends") if cell0 is not None else "") or "null")
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def write_ends(root: ET.Element, routes: dict | None = None) -> None:
    """Writes p15_ends for the routes of the program (routes: {edge id: (placed, waypoints)}; None: all of them)."""
    cell0 = root.find("./object[@id='0']")
    if cell0 is None:
        return
    keep = {e: v for e, v in ends_now(root).items() if routes is None or routes.get(e, ("auto",))[0] == "auto"}
    cell0.set("p15_ends", json.dumps(keep, sort_keys=True, separators=(",", ":")))


def _step(a, b) -> tuple:
    return b[0] - a[0], b[1] - a[1]


def _alike(a, b, by: float) -> bool:
    return abs(a[0] - b[0]) <= by and abs(a[1] - b[1]) <= by


def _carried(old: str, new: str, was, now) -> bool:
    """The corners of a route moved together with its two ends (both symbols and the line selected and dragged in draw.io)."""
    try:
        a = [tuple(float(v) for v in t.split(",")) for t in old.split(";")]
        b = [tuple(float(v) for v in t.split(",")) for t in new.split(";")]
    except ValueError:
        return False
    if not was or not now or len(a) != len(b):
        return False
    d = _step(was[:2], now[:2])
    return _alike(d, _step(was[2:4], now[2:4]), 1.5) and all(_alike(d, _step(p, q), 1.5) for p, q in zip(a, b))


def left_behind(root: ET.Element, was: dict, before: dict, drawn: dict) -> list[str]:
    """The routes of the program on a page just drawn whose symbols were moved since the last drawing, without their corners. `was`,
    `before`: p15_ends and p15_routes of the last drawing; `drawn`: its routes as read_page tells them."""
    out, now = [], ends_now(root)
    sigs = {c.get("id"): route_sig(c) for c in root.iter("mxCell") if c.get("edge") == "1"}
    for e, ends in now.items():
        old = was.get(e)
        if not old or drawn.get(e, ("auto",))[0] != "auto" or (_alike(old[:2], ends[:2], 3.0) and _alike(old[2:4], ends[2:4], 3.0)):
            continue
        rec = before.get(e)
        corners = old[4] if len(old) > 4 else rec[1] if isinstance(rec, list) and len(rec) == 2 else ""
        if len(old) > 4 and sigs.get(e) not in ("", corners):                 # the line of a mounted object, given other corners by hand
            continue
        if corners or sigs.get(e):
            if _carried(corners, sigs.get(e) or "", old, ends):
                continue
        elif _alike(_step(old[:2], ends[:2]), _step(old[2:4], ends[2:4]), 1.5):
            continue
        out.append(e)
    return sorted(out)


def read_page(root: ET.Element) -> tuple[dict, dict]:
    """({symbol id: (placed, x, y)}, {edge id: (placed, waypoints)}) of a page of the previous drawing (geometry of the page: groups
    taken apart by diagram_root)."""
    syms, routes = {}, {}
    for e in root.iter("object"):
        xy = _xy(e)
        if xy is None:
            continue
        at, was = _parse_at(e.get("p15_at")), e.get("p15_placed")
        if e.get("p15_parked"):
            st = "auto"                                   # in the parking: where the program put it
        elif at is None:
            st = "person"                                 # a drawing of before 0.17.2: what is drawn is the person's
        elif _moved(xy, at):
            st = "person"                                 # moved in draw.io since the program wrote it
        else:
            st = was if was in PLACED else "auto"
        syms[e.get("id")] = (st, xy[0], xy[1])
    before = _routes_of(root.find("./object[@id='0']"))
    was, now = ends_of(root), None
    for c in root.iter("mxCell"):
        eid = c.get("id") or ""
        if c.get("edge") != "1" or not eid.startswith(ROUTE_PREFIXES):
            continue
        sig = route_sig(c)
        rec = before.get(eid)
        if not sig:
            st = "auto"
        elif not (isinstance(rec, list) and len(rec) == 2):
            st = "person"
        elif rec[1] != sig:
            if was and eid in was:                        # 0.17.3: dragged with its two symbols: still the route it was
                now = ends_now(root) if now is None else now
            st = rec[0] if now and rec[0] in PLACED and _carried(rec[1], sig, was.get(eid), now.get(eid)) else "person"
        else:
            st = rec[0] if rec[0] in PLACED else "auto"
        routes[eid] = (st, sig)
    return syms, routes


def mark_page(root: ET.Element, prev_syms: dict, prev_routes: dict) -> None:
    """Writes p15_placed / p15_at on the symbols of a page Generate made, and p15_routes on its data. Run before the drive trains are
    grouped (the geometry is the one of the page). A symbol new to the page, parked, or moved by the program is `auto`; one the
    program left where it was keeps its mark."""
    for e in root.iter("object"):
        xy = _xy(e)
        if xy is None:
            continue
        prev = prev_syms.get(e.get("id"))
        if e.get("p15_parked") or prev is None or _moved(xy, prev[1:]):
            st = "auto"
        else:
            st = prev[0]
        e.set("p15_placed", st)
        e.set("p15_at", f"{xy[0]:.1f},{xy[1]:.1f}")
    routes = {}
    for c in root.iter("mxCell"):
        eid = c.get("id") or ""
        if c.get("edge") != "1" or not eid.startswith(ROUTE_PREFIXES):
            continue
        sig = route_sig(c)
        if not sig:
            continue
        prev = prev_routes.get(eid)
        routes[eid] = [prev[0] if prev is not None and prev[1] == sig else "auto", sig]
    cell0 = root.find("./object[@id='0']")
    if cell0 is not None:
        if routes:
            cell0.set("p15_routes", json.dumps(routes, sort_keys=True, separators=(",", ":")))
        else:
            cell0.attrib.pop("p15_routes", None)


def set_placed(root: ET.Element, ids: set | None, placed: str) -> list[str]:
    """Marks the symbols and routes of a page (all when ids is None) as `placed` where they are now; returns the ids marked. For the
    operations that write a drawing (placed_reset, sheet_place)."""
    syms, routes = read_page(root)
    done = []
    for e in root.iter("object"):
        cid = e.get("id") or ""
        xy = _xy(e)
        if xy is None or (ids is not None and cid not in ids):
            continue
        e.set("p15_placed", placed)
        e.set("p15_at", f"{xy[0]:.1f},{xy[1]:.1f}")
        done.append(cid)
    cell0 = root.find("./object[@id='0']")
    if cell0 is not None:
        keep = {eid: [st, sig] for eid, (st, sig) in routes.items() if sig}
        for eid in keep:
            if ids is None or eid in ids:
                keep[eid][0] = placed
                done.append(eid)
        if keep:
            cell0.set("p15_routes", json.dumps(keep, sort_keys=True, separators=(",", ":")))
        else:
            cell0.attrib.pop("p15_routes", None)
    return done


def geometry(root: ET.Element) -> dict:
    """What is on a page and who placed it: {'objects': [...], 'routes': [...]} — for sheet_geometry."""
    syms, routes = read_page(root)
    objs = []
    for e in root.iter("object"):
        cid = e.get("id") or ""
        if cid not in syms:
            continue
        g = _cell(e).find("mxGeometry")
        objs.append({"id": cid, "ref": e.get("p15_ref") or "", "kind": e.get("p15_type") or "", "symbol": e.get("symbol") or "",
                     "x": round(syms[cid][1], 1), "y": round(syms[cid][2], 1),
                     "w": round(float(g.get("width", 0)), 1), "h": round(float(g.get("height", 0)), 1),
                     "placed": syms[cid][0], **({"parked": True} if e.get("p15_parked") else {})})
    out_routes = []
    for c in root.iter("mxCell"):
        eid = c.get("id") or ""
        if eid not in routes:
            continue
        out_routes.append({"id": eid, "source": c.get("source") or "", "target": c.get("target") or "",
                           "points": [[int(v) for v in pt.split(",")] for pt in routes[eid][1].split(";") if pt],
                           "placed": routes[eid][0]})
    return {"objects": objs, "routes": out_routes}
