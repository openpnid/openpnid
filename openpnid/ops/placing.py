"""0.17.2 (issue #39) — who placed what on a sheet of the P&ID, through the operations: `sheet_geometry` reads a page (ids, places,
sizes, waypoints, auto / ai / person), `placed_reset` gives a selection back to the program. The marks are in pid/placed.py."""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from ..i18n import _
from .core import OpError, op
from .sheet_image import drawings


def open_page(ws, sheet: str):
    """(file, tree, diagram, root, page id, drawing number) of a page of the P&ID — the root with the geometry of the page."""
    from ..pid.pid_drawio import diagram_root
    files = drawings(ws.root, ws.db.config)
    if not files:
        raise OpError("unknown_sheet", _("the P&ID has not been generated yet: generate first"))
    want = str(sheet or "").strip().lower()
    names = []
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
            pid = str(d.get("id") or "")
            names.append(f"{pid} ({dno})" if dno else pid)
            if want in (pid.lower(), dno.lower(), str(d.get("name") or "").lower()):
                return f, tree, d, root, pid, dno
    raise OpError("unknown_sheet", _("no page '{sheet}' in the P&ID — pages: {list}").format(sheet=sheet, list=", ".join(names) or "-"))


def write_page(ws, f: Path, tree: ET.ElementTree, root: ET.Element, why: str) -> None:
    """The page back into its file: the drive trains grouped again, the file as it was into the history of the drawing."""
    from ..drawing_history import before_write
    from ..pid.pid_drawio import group_chains
    for d in tree.getroot().iter("diagram"):
        r_ = d.find("./mxGraphModel/root")
        if r_ is not None:
            group_chains(r_)
    before_write(ws.db, f, why)
    ET.indent(tree)
    tree.write(f, encoding="utf-8", xml_declaration=False)


def line_of(cid: str, kind: str = "l"):
    """The number of the line of a piece (l:0012:1) or of a tap (p:0012:T1), None for anything else."""
    m = re.match(kind + r":0*(\d+):", cid or "")
    return int(m[1]) if m else None


def resolve_ids(root: ET.Element, names) -> tuple[set, list]:
    """The ids of a page from what was given: an id of the page (o:30010PU001, l:12:1), a tag, or a line (12, 0012, L0012: all its
    pieces). Returns (ids, names not found)."""
    from ..pid import placed
    syms, routes = placed.read_page(root)
    ids, missing = set(), []
    for raw in names or []:
        n = str(raw).strip()
        if n in syms or n in routes:
            ids.add(n)
            continue
        hit = [k for k in syms if k.split(":", 1)[-1] == n or k == f"o:{n}"]
        m = re.fullmatch(r"[Ll]?0*(\d{1,5})", n)
        if m:
            hit += [k for k in routes if line_of(k) == int(m[1])]
        if hit:
            ids.update(hit)
        else:
            missing.append(n)
    return ids, missing


@op("sheet_geometry", "read", "0.17.2 (issue #39): what is on a page of the P&ID and who placed it — every symbol (objects, terminals, end boxes, "
                              "connectors, taps: id, tag, kind, x, y, width, height in px of the page, parked) and every route of a line or "
                              "signal (id, source, target, waypoints), each with placed: auto (Generate), ai (an operation) or person (moved in "
                              "draw.io; everything of a drawing made before 0.17.2). Move auto and ai freely; what a person placed only when "
                              "they ask.", group="read",
    params={"sheet": {"type": "string", "description": "the page: its id (pid-30010, typ-EVAP_STAGE), its drawing number or its name; `sheets` lists them"},
            "placed": {"type": "string", "description": "only these: auto, ai or person"}},
    required=("sheet",))
def sheet_geometry(ws, p, preview):
    from ..pid import placed
    f, _tree, _d, root, pid, dno = open_page(ws, p["sheet"])
    geo = placed.geometry(root)
    want = str(p.get("placed") or "").strip()
    if want and want not in placed.PLACED:
        raise OpError("bad_option", _("placed '{value}': auto, ai or person").format(value=want))
    if want:
        geo = {k: [x for x in v if x["placed"] == want] for k, v in geo.items()}
    count = {k: sum(1 for x in geo["objects"] + geo["routes"] if x["placed"] == k) for k in placed.PLACED}
    return {"changes": [_("{sheet}: {n} symbol(s), {m} route(s) — auto {auto}, ai {ai}, person {person}").format(
                sheet=pid, n=len(geo["objects"]), m=len(geo["routes"]), **count)],
            "data": {"sheet": pid, "drawing_no": dno, "file": f.relative_to(ws.root).as_posix(), **geo}}


@op("placed_reset", "write", "0.17.2 (issue #39): gives symbols and routes of a page of the P&ID back to the program — they become placed auto "
                             "where they are now (nothing moves): an AI may then move them. Only when the user asks for it. ids: tags, ids of "
                             "the page or lines (all their pieces); all: everything on the page. Close the drawing in draw.io first "
                             "(closed_in_drawio: true). The drawing as it was goes into its history.", group="build",
    params={"sheet": {"type": "string", "description": "the page: its id, its drawing number or its name"},
            "ids": {"type": "array", "items": {"type": "string"}, "description": "tags, ids of the page (o:…, l:12:1) or lines (L0012)"},
            "all": {"type": "boolean", "description": "everything on the page"},
            "closed_in_drawio": {"type": "boolean", "description": "true: the drawing is not open in draw.io (it would save its old copy over this one)"}},
    required=("sheet",))
def placed_reset(ws, p, preview):
    from ..pid import placed
    if p.get("closed_in_drawio") is not True and str(p.get("closed_in_drawio")).lower() != "true":
        raise OpError("missing_parameter", _("close the drawing in draw.io first and say so with closed_in_drawio: true — an open draw.io saves its "
                                             "old copy over the new one"))
    f, tree, _d, root, pid, _dno = open_page(ws, p["sheet"])
    if p.get("all") in (True, "true"):
        ids, missing = None, []
    else:
        if not p.get("ids"):
            raise OpError("missing_parameter", _("give ids (tags, ids of the page, lines) or all: true"))
        ids, missing = resolve_ids(root, p["ids"])
    if missing:
        raise OpError("not_found", _("not on {sheet}: {names}").format(sheet=pid, names=", ".join(missing)))
    syms, routes = placed.read_page(root)
    was = {**{k: v[0] for k, v in syms.items()}, **{k: v[0] for k, v in routes.items()}}
    done = placed.set_placed(root, ids, "auto")
    changed = sorted(k for k in done if was.get(k) != "auto")
    summary = _("{sheet}: {n} given back to the program (placed auto, nothing moved): {list}").format(
        sheet=pid, n=len(changed), list=", ".join(changed[:12]) + (" …" if len(changed) > 12 else "") if changed else "-")
    if preview or not changed:
        return {"changes": [summary], "data": {"sheet": pid, "ids": changed}}
    write_page(ws, f, tree, root, _("before placed_reset"))
    return {"changes": [summary], "data": {"sheet": pid, "ids": changed}}


# ---------------------------------------------------------------------------------------------- 0.17.2 (issues #37, #40): sheet_place
RELATIONS = ("left_of", "right_of", "above", "below")
GAP = 40.0


def _style_set(style: str, key: str, value) -> str:
    """The style of a cell with key=value (value None: without the key)."""
    parts = [x for x in (style or "").split(";") if x and not x.startswith(key + "=")]
    if value is not None:
        parts.append(f"{key}={value}")
    return ";".join(parts) + ";"


class Page:
    """A page open for placing: its symbols, texts, nozzles and routes, with the geometry of the page."""

    def __init__(self, root: ET.Element):
        from ..pid import placed
        from .sheet_image import geometry
        self.root = root
        self.geo = geometry(root)
        self.syms, self.routes = placed.read_page(root)
        self.el = {e.get("id"): e for e in root if e.get("id")}

    def cell(self, cid):
        e = self.el.get(cid)
        return e if e is None or e.tag == "mxCell" else e.find("mxCell")

    def rect(self, cid):
        return self.geo["all"].get(cid)

    def centre(self, cid):
        r = self.rect(cid)
        return (r[0] + r[2] / 2, r[1] + r[3] / 2) if r else None

    def nozzles(self, cid) -> list:
        """[(name, centre)] of the nozzles of a symbol, in px of the page."""
        out = []
        for k, r in self.geo["all"].items():
            if k.startswith(cid + ":") and (self.el.get(k) is not None and self.el[k].get("p15_type") == "nozzle"):
                out.append((k.rsplit(":", 1)[1], (r[0] + r[2] / 2, r[1] + r[3] / 2)))
        return out

    def mirror_nozzles(self, cid: str, vertical: bool) -> None:
        """0.17.3: the nozzles of a symbol mirrored with it, as draw.io does with the children of a shape."""
        k, size, side = ("y", "height", 3) if vertical else ("x", "width", 2)
        for i, e in self.el.items():
            if i.startswith(cid + ":") and e.get("p15_type") == "nozzle":
                g = self.cell(i).find("mxGeometry")
                g.set(k, f"{self.rect(cid)[side] - float(g.get(k, 0)) - float(g.get(size, 0)):.1f}")

    def find(self, name: str):
        """The id of a symbol from a tag, an id of the page, a tap (L0012:T1, p:12:T1) or an end (BL-OUT)."""
        n = str(name or "").strip()
        if n in self.syms:
            return n
        for k in self.syms:
            if k == f"o:{n}" or k.split(":", 1)[-1] == n or (k.startswith("b:") and k.rsplit(":", 1)[-1] == n):
                return k                              # b:pid-30010:BL-A: the end box of a battery limit on that page
        m = re.fullmatch(r"[Ll]?0*(\d{1,5}):(T\d+)", n)
        if m:
            hit = next((k for k in self.syms if k.startswith("p:") and line_of(k, "p") == int(m[1]) and k.endswith(":" + m[2])), None)
            if hit:
                return hit
        return None

    def taken(self, skip: set) -> list:
        """The boxes of the page something new must not cover: symbols and texts (not those of what is being placed)."""
        def mine(k):
            return any(k == s or k.startswith(s + ":") or re.match(r"^[a-z]{2}:" + re.escape(s) + r"(:|$)", k) for s in skip)
        return [(k, r) for k, r in list(self.geo["objects"].items()) + list(self.geo["texts"].items()) if not mine(k)]

    def move(self, cid: str, x: float, y: float) -> tuple[float, float]:
        """The symbol to (x, y) with its texts (they keep their place against it); returns the move."""
        g = self.cell(cid).find("mxGeometry")
        x0, y0 = float(g.get("x", 0)), float(g.get("y", 0))
        dx, dy = x - x0, y - y0
        g.set("x", f"{x:.1f}")
        g.set("y", f"{y:.1f}")
        pat = re.compile(r"^[a-z]{2}:" + re.escape(cid) + r"(:|$)")
        for k, e in self.el.items():
            if not pat.match(k) or e.tag != "object":
                continue
            tg = e.find("mxCell/mxGeometry")
            if tg is not None and e.find("mxCell").get("parent") != cid:
                tg.set("x", f"{float(tg.get('x', 0)) + dx:.1f}")
                tg.set("y", f"{float(tg.get('y', 0)) + dy:.1f}")
            if e.get("p15_anchor"):
                try:
                    ax, ay = (float(v) for v in e.get("p15_anchor").split(","))
                    e.set("p15_anchor", f"{ax + dx:.1f},{ay + dy:.1f}")
                except ValueError:
                    pass
        self.geo["all"][cid] = (x, y) + tuple(self.geo["all"][cid][2:])
        if cid in self.geo["objects"]:
            self.geo["objects"][cid] = self.geo["all"][cid]
        return dx, dy


def _free_near(page: Page, rect, skip: set, step: float = 10.0, reach: float = 300.0):
    """(x, y) nearest to the corner of rect where it covers nothing, and what is in the way of rect itself."""
    from .sheet_image import _overlap
    boxes = page.taken(skip)
    in_way = [k for k, r in boxes if _overlap(rect, r, 2.0)]
    if not in_way:
        return (rect[0], rect[1]), []
    best = None
    k = int(reach / step)
    for i in range(-k, k + 1):
        for j in range(-k, k + 1):
            d = math.hypot(i, j)
            if best is not None and d >= best[0]:
                continue
            cand = (rect[0] + i * step, rect[1] + j * step, rect[2], rect[3])
            if cand[0] < 0 or cand[1] < 0:
                continue
            if not any(_overlap(cand, r, 2.0) for _k, r in boxes):
                best = (d, cand[0], cand[1])
    return ((best[1], best[2]) if best else None), in_way


def _relative_place(page: Page, cid: str, spec: dict, lines: dict) -> tuple:
    """(x, y) of the corner of symbol cid from a relation of spec; raises OpError with what is missing."""
    w, h = page.rect(cid)[2:]
    gap = float(spec.get("gap") or GAP)

    def need(name):
        k = page.find(name)
        if k is None:
            raise OpError("not_found", _("{name} is not on this page").format(name=name))
        return k
    rel = next((r for r in RELATIONS if spec.get(r)), None)
    if rel:
        t = need(spec[rel])
        tr = page.rect(t)
        tc = page.centre(t)
        if rel == "left_of":
            x, y = tr[0] - gap - w, tc[1] - h / 2
        elif rel == "right_of":
            x, y = tr[0] + tr[2] + gap, tc[1] - h / 2
        elif rel == "above":
            x, y = tc[0] - w / 2, tr[1] - gap - h
        else:
            x, y = tc[0] - w / 2, tr[1] + tr[3] + gap
        if spec.get("align") == "nozzle" and rel in ("left_of", "right_of"):
            mine, theirs = page.nozzles(cid), page.nozzles(t)
            if mine and theirs:                       # the facing nozzles on one height
                me = max(mine, key=lambda n: n[1][0]) if rel == "left_of" else min(mine, key=lambda n: n[1][0])
                it = min(theirs, key=lambda n: n[1][0]) if rel == "left_of" else max(theirs, key=lambda n: n[1][0])
                y += it[1][1] - (me[1][1] - page.rect(cid)[1] + y)
        elif spec.get("align") == "nozzle":
            mine, theirs = page.nozzles(cid), page.nozzles(t)
            if mine and theirs:
                me = max(mine, key=lambda n: n[1][1]) if rel == "above" else min(mine, key=lambda n: n[1][1])
                it = min(theirs, key=lambda n: n[1][1]) if rel == "above" else max(theirs, key=lambda n: n[1][1])
                x += it[1][0] - (me[1][0] - page.rect(cid)[0] + x)
        return x, y, _("{rel} {target}").format(rel=rel, target=spec[rel])
    if spec.get("between"):
        pair = spec["between"]
        if not isinstance(pair, list) or len(pair) != 2:
            raise OpError("wrong_type", _("between: two objects [A, B]"))
        a, b = page.centre(need(pair[0])), page.centre(need(pair[1]))
        return (a[0] + b[0]) / 2 - w / 2, (a[1] + b[1]) / 2 - h / 2, _("between {a} and {b}").format(a=pair[0], b=pair[1])
    if spec.get("on_line"):
        m = re.fullmatch(r"[Ll]?0*(\d{1,5})", str(spec["on_line"]).strip())
        if not m:
            raise OpError("wrong_type", _("on_line: a line number (12, L0012)"))
        num = int(m[1])
        pieces = [(eid, s, t, pts) for eid, s, t, pts in page.geo["edges"] if line_of(eid) == num]
        if not pieces:
            raise OpError("not_found", _("line {line} is not drawn on this page").format(line=spec["on_line"]))
        ends = [need(spec[k]) for k in ("after", "before") if spec.get(k)]
        if not ends:
            raise OpError("missing_parameter", _("on_line: give after and/or before (a tag or a tap of the line)"))

        def touch(k):                                 # where a piece of the line meets k: the centre of its nozzle, or its own
            for _eid, s, t, _pts in pieces:
                for end in (s, t):
                    if end == k or end.startswith(k + ":"):
                        return page.centre(end) or page.centre(k)
            return page.centre(k)
        if len(ends) == 2:
            a, b = touch(ends[0]), touch(ends[1])
            cx, cy = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            if abs(b[0] - a[0]) >= abs(b[1] - a[1]):
                cy = a[1]                             # a horizontal run: on its height
            else:
                cx = a[0]
        else:
            a = touch(ends[0])
            sign = 1 if spec.get("after") else -1
            other = None
            for _eid, s, t, pts in pieces:
                if s == ends[0] or s.startswith(ends[0] + ":"):
                    other = pts[0] if pts else page.centre(t)
                elif t == ends[0] or t.startswith(ends[0] + ":"):
                    other = pts[-1] if pts else page.centre(s)
            if other is None:
                other = (a[0] + sign, a[1])
            dx, dy = other[0] - a[0], other[1] - a[1]
            if abs(dx) >= abs(dy):
                cx, cy = a[0] + (gap + w / 2) * (1 if dx >= 0 else -1), a[1]
            else:
                cx, cy = a[0], a[1] + (gap + h / 2) * (1 if dy >= 0 else -1)
        return cx - w / 2, cy - h / 2, _("on line {line}").format(line=spec["on_line"])
    raise OpError("missing_parameter", _("give x and y, or a place by relation: on_line (after / before), between, left_of, right_of, above, below"))


def _place_part(page: Page, it: dict, pid: str, also: bool, theirs: list, parts: list, changes: list, ai: bool) -> None:
    """0.17.3: a nozzle on its symbol, or the tag / name / sizes text of a symbol, to a new place."""
    if it.get("nozzle"):
        name = str(it["nozzle"]).strip()
        host, _sep, noz = name.rpartition(":")
        cid = page.find(host)
        nid = f"{cid}:{noz}"
        if cid is None or page.el.get(nid) is None or page.el[nid].get("p15_type") != "nozzle":
            raise OpError("not_found", _("{name} is not on {sheet} — sheet_geometry lists what is there").format(name=name, sheet=pid))
        e, g = page.el[nid], page.cell(nid).find("mxGeometry")
        w, h, n = page.rect(cid)[2], page.rect(cid)[3], float(g.get("width", 8))
        here = (float(g.get("x", 0)), float(g.get("y", 0)))
        auto = [float(v) for v in e.get("p15_auto").split(",")] if e.get("p15_auto") else here
        from ..pid.pid_drawio import moved_by
        mark = moved_by(e.get("p15_moved"), here) if e.get("p15_moved") else ""
        if mark == "1" or (not mark and max(abs(here[0] - auto[0]), abs(here[1] - auto[1])) > 0.5):
            theirs.append(nid)
            if not also:
                return
        side = str(it.get("side") or "")
        try:
            if side:
                f = min(1.0, max(0.0, float(it.get("at", 0.5))))
                fx, fy = {"left": (0.0, f), "right": (1.0, f), "top": (f, 0.0), "bottom": (f, 1.0)}[side]
            else:                                          # px of the page, the centre of the nozzle, as sheet_image gives it
                fx, fy = (float(it["x"]) - page.rect(cid)[0]) / w, (float(it["y"]) - page.rect(cid)[1]) / h
        except (KeyError, TypeError, ValueError):
            raise OpError("missing_parameter", _("a nozzle needs its side (left, right, top, bottom) and at (0 to 1 along it), or x and y of its "
                                                 "centre in px of the page")) from None
        if not (-0.01 <= fx <= 1.01 and -0.01 <= fy <= 1.01):
            raise OpError("bad_place", _("{name}: a nozzle stays on its symbol — its box goes from {x1:.0f}, {y1:.0f} to {x2:.0f}, {y2:.0f}").format(
                name=name, x1=page.rect(cid)[0], y1=page.rect(cid)[1], x2=page.rect(cid)[0] + w, y2=page.rect(cid)[1] + h))
        g.set("x", f"{fx * w - n / 2:.1f}")
        g.set("y", f"{fy * h - n / 2:.1f}")
        e.set("p15_moved", f"ai:{g.get('x')},{g.get('y')}" if ai else "1")
        parts.append(nid)
        changes.append(_("{name} → {x:.0f}, {y:.0f} ({how})").format(name=name, x=page.rect(cid)[0] + fx * w, y=page.rect(cid)[1] + fy * h,
                                                                       how=side or _("on its symbol")))
        return
    kind = {"tag": "tg", "name": "nm", "sizes": "rs"}.get(str(it["text"]).strip())
    if kind is None:
        raise OpError("bad_option", _("text '{value}': tag, name or sizes (of a reducer)").format(value=it["text"]))
    name = it.get("tag") or it.get("id")
    cid = page.find(name)
    t = f"{kind}:{cid}"
    if cid is None or t not in page.el:
        raise OpError("not_found", _("{name} has no such text on {sheet}").format(name=name, sheet=pid))
    try:
        x, y = float(it["x"]), float(it["y"])
    except (KeyError, TypeError, ValueError):
        raise OpError("missing_parameter", _("a text needs x and y: its top left corner in px of the page")) from None
    g = page.cell(t).find("mxGeometry")
    g.set("x", f"{x:.1f}")
    g.set("y", f"{y:.1f}")
    parts.append(t)
    changes.append(_("{name} → {x:.0f}, {y:.0f} ({how})").format(name=name, x=x, y=y, how=it["text"]))


@op("sheet_place", "write", "0.17.2 (issues #37, #40): places objects and routes on a page of the P&ID (a sheet or the page of a typical) — and "
                            "nothing else: objects not listed do not move. Each item: the object (a tag, an id of the page, a tap L0012:T1, an end "
                            "box) and its place — x, y in px of the page, or a relation: on_line with after / before (on the route, aligned with "
                            "the pipe), between [A, B], left_of / right_of / above / below a tag with gap and align (nozzle | centre). A place by "
                            "relation that would cover a symbol or a text goes to the nearest free place (the answer says what was in the way); "
                            "optional mirror, mirror_v (true / false) and rotation (degrees). A nozzle on its symbol: {nozzle: TAG:N1, side + at (0–1), or x, y "
                            "of its centre}; a text: {tag, text: tag | name | sizes, x, y}. Routes (or line_route): {line or id, waypoints [[x, y]…]}. By default only "
                            "what Generate or an AI placed (and the parking); what a person placed needs also_placed: true, and the preview lists "
                            "it. Close the drawing in draw.io first (closed_in_drawio: true); the drawing before goes into its history and the "
                            "session can undo it. Then Generate: nozzles, texts and lines follow.", group="build",
    params={"sheet": {"type": "string", "description": "the page: its id (pid-30010, typ-EVAP_STAGE), its drawing number or its name"},
            "items": {"type": "array", "items": {"type": "object"},
                      "description": "[{tag (or id), x, y | on_line + after/before | between | left_of/right_of/above/below + gap + align, mirror, mirror_v, "
                                     "rotation} | {nozzle: TAG:N1, side: left/right/top/bottom + at: 0–1 | x, y} | {tag, text: tag/name/sizes, x, y}]"},
            "routes": {"type": "array", "items": {"type": "object"}, "description": "[{line: L0012 (its only piece on the page) or id: l:12:1, waypoints: [[x, y]…]}]"},
            "also_placed": {"type": "boolean", "description": "also what a person placed (only when the user asks)"},
            "closed_in_drawio": {"type": "boolean", "description": "true: the drawing is not open in draw.io"}},
    required=("sheet",))
def sheet_place(ws, p, preview):
    if p.get("closed_in_drawio") is not True and str(p.get("closed_in_drawio")).lower() != "true":
        raise OpError("missing_parameter", _("close the drawing in draw.io first and say so with closed_in_drawio: true — an open draw.io saves its "
                                             "old copy over the new one"))
    items, routes = p.get("items") or [], p.get("routes") or []
    if not items and not routes:
        raise OpError("missing_parameter", _("give items (objects and their places) or routes (lines and their waypoints)"))
    f, tree, _d, root, pid, _dno = open_page(ws, p["sheet"])
    page = Page(root)
    also = p.get("also_placed") in (True, "true")
    changes, warnings, theirs, done, parts = [], [], [], [], []
    for it in items:
        if not isinstance(it, dict):
            raise OpError("wrong_type", _("items: objects {tag, x, y…}"))
        if it.get("nozzle") or it.get("text"):
            _place_part(page, it, pid, also, theirs, parts, changes, ws.actor.is_ai)
            continue
        name = it.get("tag") or it.get("id")
        cid = page.find(name)
        if cid is None:
            raise OpError("not_found", _("{name} is not on {sheet} — sheet_geometry lists what is there").format(name=name, sheet=pid))
        if page.syms[cid][0] == "person":
            theirs.append(cid)
            if not also:
                continue
        if it.get("x") is not None and it.get("y") is not None:
            try:
                x, y = float(it["x"]), float(it["y"])
            except (TypeError, ValueError):
                raise OpError("wrong_type", _("x and y: numbers (px of the page)")) from None
            how = f"x {x:g}, y {y:g}"
            from .sheet_image import _overlap
            hit = [k for k, r in page.taken({cid}) if _overlap((x, y) + tuple(page.rect(cid)[2:]), r, 2.0)]
            if hit:
                warnings.append(_("{name} at {place} covers {list}").format(name=name, place=how, list=", ".join(hit[:6])))
        else:
            x, y, how = _relative_place(page, cid, it, {})
            spot, in_way = _free_near(page, (x, y) + tuple(page.rect(cid)[2:]), {cid})
            if in_way:
                if spot is None:
                    raise OpError("no_room", _("{name} {how}: no free place near it — in the way: {list}").format(name=name, how=how, list=", ".join(in_way[:6])))
                warnings.append(_("{name} {how}: the place was taken by {list} — put at the nearest free place").format(name=name, how=how, list=", ".join(in_way[:6])))
                x, y = spot
        page.move(cid, x, y)
        e = page.el[cid]
        c = page.cell(cid)
        for key, flip in (("mirror", "flipH"), ("mirror_v", "flipV")):
            if key in it:
                on = it[key] in (True, "true", 1)
                if key == "mirror" and e.get("p15_dnflip") == "1":      # 0.17.3: a reducer already mirrored for its larger DN
                    on = not on
                if on != (f"{flip}=1" in (c.get("style") or "")):
                    c.set("style", _style_set(c.get("style"), flip, 1 if on else None))
                    page.mirror_nozzles(cid, flip == "flipV")
        if it.get("rotation") not in (None, ""):
            try:
                deg = float(it["rotation"]) % 360
            except (TypeError, ValueError):
                raise OpError("wrong_type", _("rotation: degrees")) from None
            c.set("style", _style_set(c.get("style"), "rotation", f"{deg:g}" if deg else None))
        e.attrib.pop("p15_parked", None)              # out of the parking: placed
        done.append(cid)
        changes.append(_("{name} → {x:.0f}, {y:.0f} ({how})").format(name=name, x=x, y=y, how=how))
    route_ids = []
    for r in routes:
        if not isinstance(r, dict):
            raise OpError("wrong_type", _("routes: objects {line or id, waypoints}"))
        eid = str(r.get("id") or "").strip()
        if not eid and r.get("line") not in (None, ""):
            m = re.fullmatch(r"[Ll]?0*(\d{1,5})", str(r["line"]).strip())
            pieces = [k for k, _s, _t, _p in page.geo["edges"] if m and line_of(k) == int(m[1])]
            if len(pieces) != 1:
                raise OpError("choose", _("line {line} has {n} pieces on this page: give the id of one — {list}").format(
                    line=r["line"], n=len(pieces), list=", ".join(pieces) or "-"))
            eid = pieces[0]
        c = page.cell(eid)
        if c is None or c.get("edge") != "1":
            raise OpError("not_found", _("{name} is not a route on {sheet}").format(name=eid or "?", sheet=pid))
        if page.routes.get(eid, ("auto",))[0] == "person":
            theirs.append(eid)
            if not also:
                continue
        try:
            pts = [(float(a), float(b)) for a, b in (r.get("waypoints") or [])]
        except (TypeError, ValueError):
            raise OpError("wrong_type", _("waypoints: [[x, y]…]")) from None
        g = c.find("mxGeometry")
        if g is None:
            g = ET.SubElement(c, "mxGeometry", relative="1", **{"as": "geometry"})
        for arr in g.findall("Array"):
            g.remove(arr)
        if pts:
            arr = ET.SubElement(g, "Array", **{"as": "points"})
            for a, b in pts:
                ET.SubElement(arr, "mxPoint", x=f"{a:.1f}", y=f"{b:.1f}")
        route_ids.append(eid)
        changes.append(_("{route}: {n} waypoint(s)").format(route=eid, n=len(pts)))
    if theirs:
        warnings.append((_("placed by a person, moved because also_placed: {list}") if also else
                         _("placed by a person, left where they are (also_placed: true moves them, only when the user asks): {list}")).format(list=", ".join(theirs)))
    data = {"sheet": pid, "placed": done, "routes": route_ids, "parts": parts, "placed_by_person": theirs}
    if not done and not route_ids and not parts:
        return {"changes": changes or [_("nothing placed")], "data": data, "warnings": warnings}
    if preview:
        data["places"] = {k: list(page.rect(k)[:2]) for k in done}
        return {"changes": changes, "data": data, "warnings": warnings}
    from ..pid import placed
    placed.set_placed(root, set(done) | set(route_ids), "ai" if ws.actor.is_ai else "person")
    write_page(ws, f, tree, root, _("before sheet_place"))
    changes.append(_("Generate now: nozzles, texts and lines follow what was placed"))
    return {"changes": changes, "data": data, "warnings": warnings}


# ---------------------------------------------------------------------------------------------- 0.17.3: line_route
@op("line_route", "write", "0.17.3: the route of lines and signals on a page of the P&ID — nothing else moves. Each route: a line (L0012: all its "
                           "pieces on the page, a signal by its id s:…) or the id of a piece (l:0012:1), and either points [[x, y]…] (px of the "
                           "page, the corners between its two ends; one piece only) or again: true — the program looks for the way round the "
                           "symbols, off the texts and off the other lines, and puts the label of the line on its longest free stretch. "
                           "all: true routes every line and signal of the page again. By default only what Generate or an AI routed; what a "
                           "person routed needs also_placed: true, only when the user asks. Close the drawing in draw.io first "
                           "(closed_in_drawio: true); the drawing before goes into its history and the session can undo it.", group="build",
    params={"sheet": {"type": "string", "description": "the page: its id (pid-30010, typ-EVAP_STAGE), its drawing number or its name"},
            "routes": {"type": "array", "items": {"type": "object"}, "description": "[{line: L0012 or id: l:0012:1 / s:…, points: [[x, y]…] | again: true}]"},
            "all": {"type": "boolean", "description": "every line and signal of the page, routed again"},
            "also_placed": {"type": "boolean", "description": "also the routes a person drew (only when the user asks)"},
            "closed_in_drawio": {"type": "boolean", "description": "true: the drawing is not open in draw.io"}},
    required=("sheet",))
def line_route(ws, p, preview):
    from ..pid import placed, router
    from .sheet_image import geometry, overlaps
    if p.get("closed_in_drawio") is not True and str(p.get("closed_in_drawio")).lower() != "true":
        raise OpError("missing_parameter", _("close the drawing in draw.io first and say so with closed_in_drawio: true — an open draw.io saves its "
                                             "old copy over the new one"))
    everything = p.get("all") in (True, "true")
    if not everything and not p.get("routes"):
        raise OpError("missing_parameter", _("give routes (lines or signals, with points or again: true) or all: true"))
    f, tree, diag, root, pid, _dno = open_page(ws, p["sheet"])
    page = router.PageGeometry(root)
    known = placed.read_page(root)[1]
    routed = [e for e in page.edges if router.kind_of(e) != router.OTHER]
    given, again, theirs = {}, set(routed) if everything else set(), []
    for r in p.get("routes") or []:
        if not isinstance(r, dict):
            raise OpError("wrong_type", _("routes: objects {line or id, points or again}"))
        name = str(r.get("id") or r.get("line") or "").strip()
        m = re.fullmatch(r"[Ll]?0*(\d{1,5})", name)
        ids = [e for e in routed if e == name or (m and line_of(e) == int(m[1]))]
        if not ids:
            raise OpError("not_found", _("{name} is not a route on {sheet}").format(name=name or "?", sheet=pid))
        if r.get("points") is None:
            if r.get("again") not in (True, "true"):
                raise OpError("missing_parameter", _("{name}: give points ([[x, y]…]) or again: true").format(name=name))
            again.update(ids)
            continue
        if len(ids) != 1:
            raise OpError("choose", _("line {line} has {n} pieces on this page: give the id of one — {list}").format(line=name, n=len(ids), list=", ".join(ids)))
        try:
            given[ids[0]] = [(float(a), float(b)) for a, b in r["points"]]
        except (TypeError, ValueError):
            raise OpError("wrong_type", _("points: [[x, y]…]")) from None
    again -= set(given)
    for e in sorted(again | set(given)):
        if known.get(e, ("auto",))[0] == "person":
            theirs.append(e)
            if p.get("also_placed") not in (True, "true"):
                again.discard(e)
                given.pop(e, None)
    warnings = []
    if theirs:
        warnings.append((_("routed by a person, changed because also_placed: {list}") if p.get("also_placed") in (True, "true") else
                         _("routed by a person, left as they are (also_placed: true changes them, only when the user asks): {list}")).format(list=", ".join(theirs)))
    done = sorted(again | set(given))
    if not done:
        return {"changes": [_("no route changed")], "data": {"sheet": pid, "routes": {}, "placed_by_person": theirs}, "warnings": warnings}
    before = len(overlaps(geometry(root)))
    for e, pts in given.items():
        page.set_points(e, pts)
    frame, corner = router.area_of(diag, ws.db.config)
    failed = router.Router(page, frame, corner).run(sorted(again), keep=[e for e in routed if e not in again]) if again else []
    router.place_labels(page, frame, set(done))
    after = len(overlaps(geometry(root)))
    if failed:
        warnings.append(_("no free way for {list}: left without corners — make room round their ends (sheet_place), then again").format(list=", ".join(failed)))
    data = {"sheet": pid, "routes": {e: [[round(a, 1), round(b, 1)] for a, b in page.points(e)] for e in done}, "failed": failed,
            "placed_by_person": theirs, "overlaps_before": before, "overlaps_after": after}
    changes = [_("{route}: {n} corner(s)").format(route=e, n=len(page.points(e))) for e in done] + \
              [_("what overlaps on the page: {before} before, {after} after").format(before=before, after=after)]
    if preview:
        return {"changes": changes, "data": data, "warnings": warnings}
    placed.set_placed(root, set(done), "ai" if ws.actor.is_ai else "person")
    write_page(ws, f, tree, root, _("before line_route"))
    return {"changes": changes, "data": data, "warnings": warnings}


# ---------------------------------------------------------------------------------------------- 0.17.2 (issue #41): header_space
ROOM = 70.0              # the least distance between two tees of a header: the tee and the number of the line between them
BOX_GAP = 80.0           # from the run of the header to the end box of a branch
ROW_GAP = 60.0           # a second row of end boxes, further out


def header_of(lines: list, li: int, tee_tags: set) -> tuple[list, list]:
    """The header line li is part of: (the lines of the run in their order, the tees between them). A run goes through the tees by
    N1 → N2; a branch leaves (or reaches) a tee at N3."""
    def tee_in(ref):                                  # 'TEE:N1' -> 'TEE'
        t, _sep, noz = str(ref or "").rpartition(":")
        return t if noz in ("N1", "N2") and t in tee_tags else None
    run = [lines[li]]
    seen = {id(lines[li])}
    while True:
        t = tee_in(run[0].get("from"))
        prev = next((ln for ln in lines if isinstance(ln, dict) and t and str(ln.get("to") or "") == f"{t}:N1" and id(ln) not in seen), None) \
            if t and str(run[0].get("from")).endswith(":N2") else None
        if prev is None:
            break
        run.insert(0, prev)
        seen.add(id(prev))
    while True:
        t = tee_in(run[-1].get("to"))
        nxt = next((ln for ln in lines if isinstance(ln, dict) and t and str(ln.get("from") or "") == f"{t}:N2" and id(ln) not in seen), None) \
            if t and str(run[-1].get("to")).endswith(":N1") else None
        if nxt is None:
            break
        run.append(nxt)
        seen.add(id(nxt))
    tees = [str(ln.get("to")).rpartition(":")[0] for ln in run[:-1]]
    return run, tees


@op("header_space", "write", "0.17.2 (issue #41): spaces the tees of a header evenly between its ends, with room for the numbers of the lines, and "
                             "puts the end boxes of its branches (battery limits, off-page connectors) under or over their tee — on two rows when "
                             "they do not fit on one. Only on request, never by itself at Generate. What a person placed stays where it is: the "
                             "others are spread between those fixed points. No room: nothing moves and the answer says it. The page: where the "
                             "line is drawn (or sheet). Close the drawing in draw.io first (closed_in_drawio: true); then Generate.", group="build",
    params={"line": {"type": "string", "description": "a line of the header: 12, 0012, L0012"},
            "sheet": {"type": "string", "description": "the page, when the header is on more than one"},
            "closed_in_drawio": {"type": "boolean", "description": "true: the drawing is not open in draw.io"}},
    required=("line",))
def header_space(ws, p, preview):
    from .manoeuvres import _line_by_name
    from .sheet_image import _seg_box
    from ..pid.pid_drawio import CONNECTORS
    if p.get("closed_in_drawio") is not True and str(p.get("closed_in_drawio")).lower() != "true":
        raise OpError("missing_parameter", _("close the drawing in draw.io first and say so with closed_in_drawio: true — an open draw.io saves its "
                                             "old copy over the new one"))
    lines = ws.data("piping").get("lines", []) or []
    li, _ln = _line_by_name(ws, p["line"])
    tee_tags = {r["tag15p"] for r in ws.db.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                                                "WHERE se.class_code = 'TEE' AND se.status = 'active'")}
    run, tees = header_of(lines, li, tee_tags)
    if not tees:
        raise OpError("refused", _("line {line} is not part of a header: no tee on its run").format(line=p["line"]))
    nums = [int(ln["number"]) for ln in run if str(ln.get("number") or "").isdigit()]
    if p.get("sheet"):
        f, tree, _d, root, pid, _dno = open_page(ws, p["sheet"])
    else:
        from ..pid.pid_drawio import diagram_root
        want = {f"o:{t}" for t in tees}
        found, parked_on = None, None             # the page that draws the header; else the one whose parking has its tees
        for fl in drawings(ws.root, ws.db.config):
            t_ = ET.parse(fl)
            for d in t_.getroot().iter("diagram"):
                r_ = diagram_root(d)
                if r_ is None:
                    continue
                here = [o for o in r_.iter("object") if o.get("id") in want]
                if any(line_of(c.get("id") or "") in nums for c in r_.iter("mxCell") if c.get("edge") == "1") or any(not o.get("p15_parked") for o in here):
                    found = (fl, t_, d, r_, str(d.get("id") or ""), "")
                    break
                if here and parked_on is None:
                    parked_on = (fl, t_, d, r_, str(d.get("id") or ""), "")
            if found:
                break
        found = found or parked_on
        if found is None:
            raise OpError("unknown_sheet", _("the header of line {line} is not drawn: generate first").format(line=p["line"]))
        f, tree, _d, root, pid, _dno = found
    page = Page(root)
    tee_ids = [page.find(t) for t in tees]
    if any(t is None for t in tee_ids):
        miss = [t for t, k in zip(tees, tee_ids) if k is None]
        raise OpError("refused", _("{tees}: not drawn on {sheet} (in the parking, or on another page): place them first").format(tees=", ".join(miss), sheet=pid))
    pieces = [(eid, s, t, pts) for eid, s, t, pts in page.geo["edges"] if line_of(eid) in nums]

    def end_point(ln, side):
        ref = str(ln.get(side) or "")
        k = page.find(ref.rpartition(":")[0] if ":" in ref and not ref.startswith("BL-") else ref) or page.find(ref)
        if k is None:                                 # an off-page connector of the run
            num = int(ln["number"]) if str(ln.get("number") or "").isdigit() else None
            k = next((s_ if side == "from" else t_ for e_, s_, t_, _p in pieces if line_of(e_) == num), None)
            k = k.rsplit(":", 1)[0] if k and k not in page.syms and k.rsplit(":", 1)[0] in page.syms else k
        noz = ref.rpartition(":")[2]
        here = page.centre(f"{k}:{noz}") if k and f"{k}:{noz}" in page.geo["all"] else (page.centre(k) if k else None)
        return k, here
    a_id, a = end_point(run[0], "from")
    b_id, b = end_point(run[-1], "to")
    if a is None or b is None:
        raise OpError("refused", _("the ends of the header are not both drawn on {sheet}").format(sheet=pid))
    horizontal = abs(b[0] - a[0]) >= abs(b[1] - a[1])
    ax_ = 0 if horizontal else 1
    level = a[1 - ax_]                                # the run: on the height (or the x) of the nozzle it starts from
    fixed = [(a[ax_], None)] + [(page.centre(t)[ax_] if page.syms[t][0] == "person" else None, t) for t in tee_ids] + [(b[ax_], None)]
    places, short = {}, []
    k = 0
    while k < len(fixed) - 1:                         # between two fixed points, the free tees evenly
        j = k + 1
        while fixed[j][0] is None:
            j += 1
        start, end, free = fixed[k][0], fixed[j][0], [fixed[i][1] for i in range(k + 1, j)]
        if free:
            step = (end - start) / (len(free) + 1)
            if abs(step) < ROOM:
                short.append(_("{n} tee(s) between {a:.0f} and {b:.0f}: {step:.0f} px each, {room:.0f} needed").format(
                    n=len(free), a=start, b=end, step=abs(step), room=ROOM))
            for i, t in enumerate(free, start=1):
                places[t] = start + i * step
        k = j
    if short:
        return {"changes": [_("header of line {line} on {sheet}: no room — nothing moved; {why}. Move an end of the header further, or "
                              "a larger format (sheets_edit)").format(line=p["line"], sheet=pid, why="; ".join(short))],
                "data": {"sheet": pid, "moved": [], "no_room": short}}
    changes, moved = [], []
    for t, at in places.items():
        w_, h_ = page.rect(t)[2:]
        x, y = (at - w_ / 2, level - h_ / 2) if horizontal else (level - w_ / 2, at - h_ / 2)
        if abs(x - page.rect(t)[0]) > 0.5 or abs(y - page.rect(t)[1]) > 0.5:
            page.move(t, x, y)
            page.el[t].attrib.pop("p15_parked", None)        # out of the parking: placed
            moved.append(t)
            changes.append(_("tee {tee} → {x:.0f}, {y:.0f}").format(tee=t.split(":", 1)[-1], x=x, y=y))
    # the end boxes of the branches: under or over their tee (the side they were on), on two rows when they do not fit on one
    boxes = []
    for t_id, t in zip(tee_ids, tees):
        for ln in lines:
            if not isinstance(ln, dict):
                continue
            side = "to" if str(ln.get("from") or "") == f"{t}:N3" else ("from" if str(ln.get("to") or "") == f"{t}:N3" else None)
            if side is None:
                continue
            num = int(ln["number"]) if str(ln.get("number") or "").isdigit() else None
            far = None
            for e_, s_, tt_, _p in page.geo["edges"]:
                if line_of(e_) == num:
                    for end in (s_, tt_):
                        sym = end if end in page.syms else end.rsplit(":", 1)[0]
                        if sym in page.syms and sym != t_id and page.el[sym].get("p15_type") in CONNECTORS:
                            far = sym
            if far and page.syms[far][0] != "person":
                boxes.append((t_id, far, num))
    if boxes:
        widths = [page.rect(bx)[2 if horizontal else 3] for _t, bx, _n in boxes]
        spacing = min((abs(places.get(boxes[i + 1][0], page.centre(boxes[i + 1][0])[ax_]) - places.get(boxes[i][0], page.centre(boxes[i][0])[ax_]))
                       for i in range(len(boxes) - 1)), default=1e9)
        two_rows = max(widths) + 10 > spacing
        for i, (t_id, bx, _num) in enumerate(boxes):
            tc = page.centre(t_id)
            bw, bh = page.rect(bx)[2:]
            out = 1 if page.centre(bx)[1 - ax_] >= level else -1       # the side it was on
            dist = BOX_GAP + (ROW_GAP if two_rows and i % 2 else 0)
            if horizontal:
                x, y = tc[0] - bw / 2, (level + out * dist) - (0 if out > 0 else bh)
            else:
                x, y = (level + out * dist) - (0 if out > 0 else bw), tc[1] - bh / 2
            page.move(bx, x, y)
            moved.append(bx)
            changes.append(_("end box {box} → {x:.0f}, {y:.0f}").format(box=bx.split(":", 1)[-1], x=x, y=y))
    crossing = []
    for t_id, bx, _num in boxes:                      # no branch through a box: the straight branch from the tee to its box
        p1, p2 = page.centre(t_id), page.centre(bx)
        for _t2, other, _n2 in boxes:
            if other != bx and _seg_box(p1, p2, page.rect(other)):
                crossing.append(f"{bx.split(':', 1)[-1]} / {other.split(':', 1)[-1]}")
    data = {"sheet": pid, "moved": moved, "tees": [t.split(":", 1)[-1] for t in tee_ids], "lines": nums}
    warnings = [_("a branch would cross a box: {list} — move it by hand or with sheet_place").format(list=", ".join(crossing))] if crossing else []
    if not moved:
        return {"changes": [_("header of line {line} on {sheet}: already spaced, nothing to move").format(line=p["line"], sheet=pid)], "data": data}
    if preview:
        return {"changes": changes, "data": data, "warnings": warnings}
    from ..pid import placed
    for eid, _s, _t, _pts in page.geo["edges"]:       # the routes of the header and of its branches start again (not those of a person)
        if (line_of(eid) in nums or any(line_of(eid) == n for _t3, _b3, n in boxes)) and page.routes.get(eid, ("auto",))[0] != "person":
            g = page.cell(eid).find("mxGeometry")
            for arr in (g.findall("Array") if g is not None else []):
                g.remove(arr)
    placed.set_placed(root, set(moved), "ai" if ws.actor.is_ai else "auto")      # asked by a person, placed by the program
    write_page(ws, f, tree, root, _("before header_space"))
    changes.append(_("Generate now: lines and texts follow"))
    return {"changes": changes, "data": data, "warnings": warnings}


# ---------------------------------------------------------------------------------------------- 0.17.2 (issue #43): notes for the AI
def _seg_dist(p, a, b) -> float:
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    if dx == dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def page_notes(root: ET.Element, pid: str) -> list[dict]:
    """The notes for the AI of a page with what is near: the three nearest symbols, the two nearest lines, the object an arrow drawn
    from the note points to."""
    from ..pid import notes
    from .sheet_image import geometry
    geo = geometry(root)
    out = []
    centres = {k: (r[0] + r[2] / 2, r[1] + r[3] / 2) for k, r in geo["objects"].items()}
    for e in root:
        if not notes.is_ai_note(e):
            continue
        nid = e.get("id")
        r = geo["all"].get(nid)
        if r is None:
            continue
        c = (r[0] + r[2] / 2, r[1] + r[3] / 2)
        near = sorted(centres, key=lambda k: math.hypot(centres[k][0] - c[0], centres[k][1] - c[1]))[:3]
        lines = {}
        for eid, s, t, pts in geo["edges"]:
            num = line_of(eid)
            if num is None:
                continue
            path = [centres.get(s) or (geo["all"].get(s) and (geo["all"][s][0], geo["all"][s][1]))] + list(pts) + \
                   [centres.get(t) or (geo["all"].get(t) and (geo["all"][t][0], geo["all"][t][1]))]
            path = [q for q in path if q]
            d = min((_seg_dist(c, path[i], path[i + 1]) for i in range(len(path) - 1)), default=None)
            if d is not None and (num not in lines or d < lines[num]):
                lines[num] = d
        points_to = None
        for eid, s, t, _pts in geo["edges"]:          # an arrow drawn from the note
            if s == nid and t:
                sym = t if t in geo["objects"] else next((k for k in geo["objects"] if t.startswith(k + ":")), t)
                points_to = sym
        out.append({"sheet": pid, "id": nid, "text": notes.PREFIX.sub("", notes.DONE_RE.sub("", notes.plain(notes.label_of(e)))).strip(),
                    "x": round(r[0], 1), "y": round(r[1], 1), "done": notes.done_on(e),
                    "near": [k.split(":", 1)[-1] if k.startswith("o:") else k for k in near],
                    "lines": [f"L{n:04d}" for n in sorted(lines, key=lines.get)[:2]],
                    **({"points_to": points_to.split(":", 1)[-1] if points_to.startswith("o:") else points_to} if points_to else {})})
    return out


def all_notes(ws) -> list[dict]:
    from ..pid.pid_drawio import diagram_root
    out = []
    for f in drawings(ws.root, ws.db.config):
        try:
            tree = ET.parse(f)
        except (OSError, ET.ParseError):
            continue
        for d in tree.getroot().iter("diagram"):
            root = diagram_root(d)
            if root is not None:
                out += page_notes(root, str(d.get("id") or ""))
    return out


@op("sheet_notes", "read", "0.17.2 (issue #43): the notes for the AI written on the sheets of the P&ID — a text drawn in draw.io that starts with "
                           "AI: (Generate keeps it on the layer AI notes, not printed). Each: sheet, id, text, place, the nearest objects and "
                           "lines, the object an arrow drawn from the note points to, done (the date) or not. A note is a request of whoever "
                           "edits the drawing: list the notes to the user with what you would do, then propose — never carry one out by "
                           "yourself. When the proposals are accepted: sheet_note_done.", group="read",
    params={"sheet": {"type": "string", "description": "only this page"}, "open": {"type": "boolean", "description": "only those not done"}})
def sheet_notes(ws, p, preview):
    rows = all_notes(ws)
    if p.get("sheet"):
        want = str(p["sheet"]).strip().lower()
        rows = [r for r in rows if r["sheet"].lower() == want]
    if p.get("open") in (True, "true"):
        rows = [r for r in rows if not r["done"]]
    n_open = sum(1 for r in rows if not r["done"])
    return {"changes": [_("{n} note(s) for the AI, {k} open").format(n=len(rows), k=n_open)], "data": {"notes": rows}}


@op("sheet_note_done", "write", "0.17.2 (issue #43): marks notes for the AI as done — grey, with the date under the text; the user deletes them. "
                                "After the proposals that answer them were accepted. Close the drawing in draw.io first (closed_in_drawio: true).",
    group="build",
    params={"sheet": {"type": "string", "description": "the page of the notes"},
            "notes": {"type": "array", "items": {"type": "string"}, "description": "the ids of the notes (sheet_notes)"},
            "closed_in_drawio": {"type": "boolean", "description": "true: the drawing is not open in draw.io"}},
    required=("sheet", "notes"))
def sheet_note_done(ws, p, preview):
    from datetime import date
    from ..pid import notes
    if p.get("closed_in_drawio") is not True and str(p.get("closed_in_drawio")).lower() != "true":
        raise OpError("missing_parameter", _("close the drawing in draw.io first and say so with closed_in_drawio: true — an open draw.io saves its "
                                             "old copy over the new one"))
    f, tree, _d, root, pid, _dno = open_page(ws, p["sheet"])
    by_id = {e.get("id"): e for e in root if notes.is_ai_note(e)}
    missing = [n for n in p["notes"] or [] if n not in by_id]
    if missing:
        raise OpError("not_found", _("not a note for the AI on {sheet}: {ids} — sheet_notes lists them").format(sheet=pid, ids=", ".join(missing)))
    day = date.today().isoformat()
    changed = [n for n in p["notes"] if not notes.done_on(by_id[n])]
    summary = _("{sheet}: {n} note(s) marked done ({day})").format(sheet=pid, n=len(changed), day=day)
    if preview or not changed:
        return {"changes": [summary], "data": {"sheet": pid, "done": changed}}
    for n in changed:
        notes.mark_done(by_id[n], day)
    write_page(ws, f, tree, root, _("before sheet_note_done"))
    return {"changes": [summary], "data": {"sheet": pid, "done": changed}}
