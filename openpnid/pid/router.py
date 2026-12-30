"""0.17.3: the routes of the lines and signals of a page of the P&ID — orthogonal, round the symbols, off the texts, off one another.

`PageGeometry` reads and writes a page (its XML, the geometry of the page: diagram_root). `Router` finds the route of an edge on a grid
of 10 px: first the simple ones (straight, one elbow, two elbows), then a search (A*) where turns, texts, lines alongside and
crossings cost. Symbols are never crossed; without a free way the edge is left without waypoints and named in `failed`. The route is
written as waypoints, the way draw.io keeps one drawn by hand, so the next Generate keeps it as it is. Then the label of every line goes
above its longest free stretch and a tag or a name crossed by a line to a free side of its symbol. Pure Python, deterministic."""
from __future__ import annotations

import heapq
import html
import math
import re
import xml.etree.ElementTree as ET

from . import textsize

G = 10                                                          # px of the grid
MARGIN = 5.0                                                    # kept free round a symbol
TURN, TEXT, TAP, ALONG, CROSS, NEAR = 7.0, 16.0, 12.0, 45.0, 9.0, 1.5
LINE, MOUNT, SIGNAL, OTHER = 0, 1, 2, 3
CONNECTORS = ("offpage", "offpage_signal", "terminal", "port")
VERTICAL_ENTRY = ("FV", "PV", "LV", "TV", "PCV", "TCV", "FCV", "XV", "HV")       # a signal reaches a valve at its actuator, from above
SIDES = ((-1, 0), (1, 0), (0, -1), (0, 1))


def area_of(diagram: ET.Element, config: dict) -> tuple:
    """((x0, y0, x1, y1), corner) in px of the page: the drawing area of the format of the page and the corner of its title block."""
    import json
    from . import sheet as sh
    from .sheets import FORMATS
    cfg = sh.with_project(json.loads(sh.CONFIG_FILE.read_text(encoding="utf-8")), config)
    k = cfg["sheet"]["px_per_mm"]
    model = diagram.find("mxGraphModel")
    w, h = float(model.get("pageWidth") or 0), float(model.get("pageHeight") or 0)
    fmt = min(FORMATS, key=lambda f: abs(FORMATS[f][0] * k - w) + abs(FORMATS[f][1] * k - h))
    x1, y1, x2, y2, corner = sh.SheetBuilder(sh.config_for(cfg, fmt)).drawing_area()
    return (x1 * k, y1 * k, x2 * k, y2 * k), tuple(v * k for v in corner)


def kind_of(eid: str) -> int:
    return {"l:": LINE, "m:": MOUNT, "s:": SIGNAL}.get(eid[:2], OTHER)


def overlap(a, b, margin: float = 0.0) -> bool:
    return a[0] + margin < b[0] + b[2] and b[0] + margin < a[0] + a[2] and a[1] + margin < b[1] + b[3] and b[1] + margin < a[1] + a[3]


class PageGeometry:
    """The cells of a page: boxes, ends and routes, read and written in place."""

    def __init__(self, root: ET.Element):
        self.root, self.el, self.cell = root, {}, {}
        for e in root:
            c = e if e.tag == "mxCell" else e.find("mxCell")
            if c is not None and e.get("id"):
                self.el[e.get("id")], self.cell[e.get("id")] = e, c
        self.symbols = [i for i, e in self.el.items() if e.get("p15_type") == "sub_equipment"]
        self.connectors = [i for i, e in self.el.items() if e.get("p15_type") in CONNECTORS and self.geo(i) is not None]
        self.taps = [i for i, e in self.el.items() if e.get("p15_type") == "tap"]
        self.solid = set(self.symbols) | set(self.connectors)
        self.notes = [self.box(i) for i, c in self.cell.items() if c.get("parent") == "notes" and c.get("vertex") == "1" and self.geo(i) is not None]
        self.nozzles = {}                                        # symbol -> its nozzles
        for i, e in self.el.items():
            if e.get("p15_type") == "nozzle":
                self.nozzles.setdefault(self.cell[i].get("parent"), []).append(i)
        self.edges = [i for i, c in self.cell.items() if c.get("edge") == "1" and i[:2] in ("l:", "m:", "s:", "d:")
                      and c.get("source") in self.cell and c.get("target") in self.cell]

    def geo(self, i):
        return self.cell[i].find("mxGeometry")

    def box(self, i) -> tuple:
        g = self.geo(i)
        x, y, w, h = (float(g.get(k) or 0) for k in ("x", "y", "width", "height"))
        p = self.cell[i].get("parent")
        if p in self.solid:
            q = self.box(p)
            x, y = x + q[0], y + q[1]
        return x, y, w, h

    def centre(self, i) -> tuple:
        x, y, w, h = self.box(i)
        return x + w / 2, y + h / 2

    def owner(self, end: str) -> str:
        p = self.cell[end].get("parent")
        return p if p in self.solid else end

    def texts_of(self, i) -> list:
        return [t for t in (f"tg:{i}", f"nm:{i}", f"rs:{i}") if t in self.cell]

    def shift(self, i, dx: float, dy: float) -> None:
        g = self.geo(i)
        g.set("x", f"{float(g.get('x') or 0) + dx:.1f}")
        g.set("y", f"{float(g.get('y') or 0) + dy:.1f}")

    def move(self, i, x: float, y: float) -> None:
        """The top left corner of a symbol, a tap or a connector to (x, y), its texts with it."""
        x0, y0, _w, _h = self.box(i)
        dx, dy = round(x, 1) - x0, round(y, 1) - y0
        self.shift(i, dx, dy)
        for t in self.texts_of(i):
            self.shift(t, dx, dy)
            anchor = self.el[t].get("p15_anchor")
            if anchor:
                ax, ay = (float(v) for v in anchor.split(","))
                self.el[t].set("p15_anchor", f"{ax + dx:.1f},{ay + dy:.1f}")

    def flip(self, i, horizontal: bool = False, vertical: bool = False) -> None:
        """Mirrors a symbol, its nozzles with it, the way draw.io does."""
        st = self.cell[i].get("style") or ""
        w, h = self.box(i)[2:]
        for on, key in ((horizontal, "flipH=1;"), (vertical, "flipV=1;")):
            if on:
                st = st.replace(key, "") if key in st else st + ("" if not st or st.endswith(";") else ";") + key
        self.cell[i].set("style", st)
        for n in self.nozzles.get(i, ()):
            g = self.geo(n)
            if horizontal:
                g.set("x", f"{w - float(g.get('x')) - float(g.get('width')):.1f}")
            if vertical:
                g.set("y", f"{h - float(g.get('y')) - float(g.get('height')):.1f}")

    def side(self, end: str) -> list:
        """The directions a line may leave an end in."""
        own = self.owner(end)
        if own != end:
            x, y = self.centre(end)
            bx, by, bw, bh = self.box(own)
            d = {(-1, 0): abs(x - bx), (1, 0): abs(bx + bw - x), (0, -1): abs(y - by), (0, 1): abs(by + bh - y)}
            least = min(d.values())
            if least > 4 and 0.2 * bw < x - bx < 0.8 * bw:         # inside its symbol (the bottom of a tank on legs): down, or up
                return [(0, 1)] if y > by + bh / 2 else [(0, -1)]
            return [s for s in SIDES if d[s] <= least + 1.5]
        return list(SIDES)

    def points(self, eid) -> list:
        g = self.geo(eid)
        return [] if g is None else [(float(p.get("x", 0)), float(p.get("y", 0))) for p in g.findall("./Array[@as='points']/mxPoint")]

    def set_points(self, eid, pts: list) -> None:
        g = self.geo(eid)
        if g is None:
            g = ET.SubElement(self.cell[eid], "mxGeometry", relative="1", **{"as": "geometry"})
        for a in g.findall("Array"):
            g.remove(a)
        if pts:
            arr = ET.SubElement(g, "Array", **{"as": "points"})
            for x, y in pts:
                ET.SubElement(arr, "mxPoint", x=f"{x:.1f}", y=f"{y:.1f}")

    def path(self, eid) -> list:
        """The points of an edge as it is drawn: its ends, its waypoints, and the elbow draw.io adds where two do not line up."""
        c = self.cell[eid]
        raw = [self.centre(c.get("source"))] + self.points(eid) + [self.centre(c.get("target"))]
        out = [raw[0]]
        for k, q in enumerate(raw[1:], 1):
            p = out[-1]
            if abs(p[0] - q[0]) > 0.7 and abs(p[1] - q[1]) > 0.7:
                level = self.side(c.get("source"))[0][0] != 0 if len(out) == 1 else out[-2][0] == p[0]
                out.append((q[0], p[1]) if level else (p[0], q[1]))
            out.append(q)
        return out


class Router:
    """Routes on the grid of one page. frame = (x0, y0, x1, y1) of the drawing area, corner = the rectangle of the title block."""

    def __init__(self, page: PageGeometry, frame: tuple, corner: tuple | None = None):
        self.p, self.frame = page, frame
        self.nx, self.ny = int(frame[2] // G) + 2, int(frame[3] // G) + 2
        n = self.nx * self.ny
        self.hard, self.soft = bytearray(n), [0.0] * n
        self.level, self.upright = {}, {}                         # cell -> the edges that run there, horizontally / vertically
        self.failed: list = []
        self.ends = {}                                            # edge -> its two ends, for the signals that leave the same object
        for i in page.solid:
            self._mark(page.box(i), MARGIN, None)
        for i in page.symbols:
            for t in page.texts_of(i):
                self._mark(page.box(t), 1, TEXT)
        for i in page.taps:
            self._mark(page.box(i), 6, TAP)
        for b in page.notes:
            self._mark(b, 1, TEXT)
        if corner:
            self._mark((corner[0], corner[1], corner[2] - corner[0], corner[3] - corner[1]), 5, None)
        for y in range(self.ny):
            for x in range(self.nx):
                if not (frame[0] < x * G < frame[2] and frame[1] < y * G < frame[3]):
                    self.hard[y * self.nx + x] = 1

    def _mark(self, box, m: float, cost) -> None:
        x, y, w, h = box
        for j in range(max(0, math.ceil((y - m) / G)), min(self.ny - 1, math.floor((y + h + m) / G)) + 1):
            for i in range(max(0, math.ceil((x - m) / G)), min(self.nx - 1, math.floor((x + w + m) / G)) + 1):
                if cost is None:
                    self.hard[j * self.nx + i] = 1
                else:
                    self.soft[j * self.nx + i] = max(self.soft[j * self.nx + i], cost)

    # ------------------------------------------------------------------------------------------------ what is there already
    def occupy(self, eid: str, path: list) -> None:
        c = self.p.cell[eid]
        self.ends[eid] = (c.get("source"), c.get("target"))
        for a, b in zip(path, path[1:]):
            i0, j0, i1, j1 = (round(v / G) for v in (*a, *b))
            if i0 == i1 and j0 == j1:
                continue
            if abs(b[0] - a[0]) >= abs(b[1] - a[1]):
                for i in range(min(i0, i1), max(i0, i1) + 1):
                    self.level.setdefault(j0 * self.nx + i, set()).add(eid)
            else:
                for j in range(min(j0, j1), max(j0, j1) + 1):
                    self.upright.setdefault(j * self.nx + i0, set()).add(eid)

    def _step(self, k: int, d: tuple, eid: str, kind: int) -> float:
        """The cost of going one cell in direction d onto cell k."""
        cost = 1.0 + (self.soft[k] if kind != SIGNAL else 0.6 * self.soft[k])
        same, other = (self.level, self.upright) if d[0] else (self.upright, self.level)
        if k in same:
            me = self.ends[eid][0]
            for e in same[k]:
                cost += 2.0 if kind == SIGNAL and self.ends[e][0] == me and kind_of(e) == SIGNAL else ALONG
        if k in other:
            cost += (CROSS if kind != SIGNAL else CROSS - 3) * len(other[k])
        n = self.nx if d[0] else 1
        if k + n in same or k - n in same:
            cost += NEAR
        return cost

    def _exits(self, end: str, dirs: list) -> list:
        """[(cell, direction)]: the first cells out of the box of an end, straight out of it."""
        p = self.p
        x, y = p.centre(end)
        own = p.owner(end)
        i, j = round(x / G), round(y / G)
        out = []
        b = p.box(own) if own in p.solid else None
        for d in dirs:
            u, v = i, j
            if b is not None:
                while b[0] - MARGIN <= u * G <= b[0] + b[2] + MARGIN and b[1] - MARGIN <= v * G <= b[1] + b[3] + MARGIN:
                    u, v = u + d[0], v + d[1]
            if 0 <= u < self.nx and 0 <= v < self.ny and not self.hard[v * self.nx + u]:
                out.append((v * self.nx + u, d))
        return out

    def _directions(self, eid: str, end: str) -> list:
        p = self.p
        if end in p.connectors:
            return [(1, 0)] if p.centre(end)[0] < (self.frame[0] + self.frame[2]) / 2 else [(-1, 0)]
        if kind_of(eid) == SIGNAL and end in p.symbols and p.el[end].get("pid_class") in VERTICAL_ENTRY:
            return [(0, -1)]
        return p.side(end)

    # ------------------------------------------------------------------------------------------------ one route
    def route(self, eid: str) -> bool:
        """Finds and writes the route of one edge; False when there is no free way (it is left without waypoints)."""
        p, c, kind = self.p, self.p.cell[eid], kind_of(eid)
        a, b = c.get("source"), c.get("target")
        self.ends[eid] = (a, b)
        pa, pb = p.centre(a), p.centre(b)
        da, db = self._directions(eid, a), self._directions(eid, b)
        full = self._straight(eid, a, b, pa, pb, da, db)
        if full is None:
            starts = self._exits(a, da)
            goals = {(k, (-d[0], -d[1])) for k, d in self._exits(b, db)}
            cells = self._simple(eid, kind, starts, goals) or self._search(eid, kind, starts, goals)
            if not cells:
                p.set_points(eid, [])
                self.failed.append(eid)
                self.occupy(eid, p.path(eid))
                return False
            full = self._exact(cells, pa, pb)
        p.set_points(eid, full[1:-1])
        self.occupy(eid, full)
        return True

    def _straight(self, eid, a, b, pa, pb, da, db):
        """Two ends that face each other on the same height (or one above the other) with nothing between: no waypoint."""
        for u in (0, 1):
            v = 1 - u
            if abs(pa[v] - pb[v]) > 0.7:
                continue
            s = 1 if pb[u] > pa[u] else -1
            d = (s, 0) if u == 0 else (0, s)
            if d not in da or (-d[0], -d[1]) not in db:
                continue
            own = {self.p.owner(a), self.p.owner(b)}
            lo, hi = min(pa[u], pb[u]), max(pa[u], pb[u])
            seg = (lo, pa[v] - 1, hi - lo, 2) if u == 0 else (pa[v] - 1, lo, 2, hi - lo)
            if any(i not in own and overlap(seg, self.p.box(i), 0) for i in self.p.solid):
                continue
            table = self.level if u == 0 else self.upright
            line = round(pa[v] / G)
            ks = [line * self.nx + i if u == 0 else i * self.nx + line for i in range(math.ceil(lo / G) + 1, math.floor(hi / G))]
            if any(e != eid for k in ks for e in table.get(k, ())):
                continue
            return [pa, pb]
        return None

    def _simple(self, eid, kind, starts, goals):
        """The cells of a route with at most two turns that crosses nothing and touches nothing, the shortest; None: none is clean."""
        nx = self.nx
        best = None
        for k, d in starts:
            x0, y0 = k % nx, k // nx
            for g, e in goals:
                x1, y1 = g % nx, g // nx
                shapes = []
                if d == e:                                        # straight on, or a Z
                    if d[0]:
                        if y0 == y1:
                            shapes = [[(x0, y0), (x1, y1)]] if (x1 - x0) * d[0] >= 0 else []
                        elif (x1 - x0) * d[0] > 0:
                            shapes = [[(x0, y0), (m, y0), (m, y1), (x1, y1)] for m in self._middles(x0, x1)]
                    elif x0 == x1:
                        shapes = [[(x0, y0), (x1, y1)]] if (y1 - y0) * d[1] >= 0 else []
                    elif (y1 - y0) * d[1] > 0:
                        shapes = [[(x0, y0), (x0, m), (x1, m), (x1, y1)] for m in self._middles(y0, y1)]
                elif d[0] and e[1] and (x1 - x0) * d[0] >= 0 and (y1 - y0) * e[1] >= 0:
                    shapes = [[(x0, y0), (x1, y0), (x1, y1)]]
                elif d[1] and e[0] and (y1 - y0) * d[1] >= 0 and (x1 - x0) * e[0] >= 0:
                    shapes = [[(x0, y0), (x0, y1), (x1, y1)]]
                for s in shapes:
                    n = abs(x1 - x0) + abs(y1 - y0) + TURN * (len(s) - 2)
                    if best is not None and n >= best[0]:
                        continue
                    cells = self._cells(s, d)
                    if all(not self.hard[c] and self._step(c, t, eid, kind) <= 1.0 for c, t in cells):
                        best = (n, cells)
        return best and best[1]

    @staticmethod
    def _middles(a: int, b: int) -> list:
        m = (a + b) // 2
        return sorted(range(min(a, b), max(a, b) + 1), key=lambda v: (abs(v - m), v))[:40]

    def _cells(self, corners: list, d: tuple) -> list:
        out = [(corners[0][1] * self.nx + corners[0][0], d)]
        for (x0, y0), (x1, y1) in zip(corners, corners[1:]):
            s = ((x1 > x0) - (x1 < x0), (y1 > y0) - (y1 < y0))
            x, y = x0, y0
            while (x, y) != (x1, y1):
                x, y = x + s[0], y + s[1]
                out.append((y * self.nx + x, s))
        return out

    def _search(self, eid, kind, starts, goals):
        nx, hard = self.nx, self.hard
        if not starts or not goals:
            return None
        gx = [(g % nx, g // nx) for g, _d in goals]

        def left(k):
            x, y = k % nx, k // nx
            return min(abs(x - u) + abs(y - v) for u, v in gx)
        heap, cost, back = [], {}, {}
        for st in starts:
            cost[st] = 0.0
            heapq.heappush(heap, (float(left(st[0])), 0.0, st))
        n = 0
        while heap:
            _f, c, st = heapq.heappop(heap)
            if c > cost.get(st, 1e18):
                continue
            if st in goals:
                out = [st]
                while out[-1] in back:
                    out.append(back[out[-1]])
                return out[::-1]
            n += 1
            if n > 60000:
                return None
            k, d = st
            for t in (d, (d[1], d[0]), (-d[1], -d[0])):
                q = k + t[1] * nx + t[0]
                if hard[q]:
                    continue
                v = c + self._step(q, t, eid, kind) + (0.0 if t == d else TURN)
                nxt = (q, t)
                if v < cost.get(nxt, 1e18) - 1e-9:
                    cost[nxt] = v
                    back[nxt] = st
                    heapq.heappush(heap, (v + left(q), v, nxt))
        return None

    def _exact(self, cells: list, pa: tuple, pb: tuple) -> list:
        """The corners of a route; the first and the last stretch take the exact height (or place) of their end."""
        nx = self.nx
        way = [cells[0][1]] + [d for _k, d in cells[1:]]
        pts = [[cells[i][0] % nx * G, cells[i][0] // nx * G] for i in range(len(cells) - 1) if way[i] != way[i + 1]]
        first, last = way[0], way[-1]
        u, w = (1 if first[0] else 0), (1 if last[0] else 0)      # the coordinate a stretch keeps
        if not pts:                                               # straight on the grid: a jog in the middle when the ends differ
            if abs(pa[u] - pb[u]) <= 0.7:
                return [pa, pb]
            m = round((pa[1 - u] + pb[1 - u]) / 2, 1)
            q, r = [0.0, 0.0], [0.0, 0.0]
            q[u], q[1 - u], r[u], r[1 - u] = pa[u], m, pb[u], m
            return [pa, tuple(q), tuple(r), pb]
        pts[0][u] = pa[u]
        pts[-1][w] = pb[w]
        return [pa] + [tuple(float(v) for v in q) for q in pts] + [pb]

    # ------------------------------------------------------------------------------------------------ many routes
    def run(self, edges: list, keep: list = ()) -> list:
        """Routes `edges` (lines first, then what is mounted, then the signals; the short ones first) round those of `keep`, which stay
        as they are. Returns the edges without a free way."""
        p = self.p
        for e in keep:
            self.occupy(e, p.path(e))

        def length(e):
            a, b = p.centre(p.cell[e].get("source")), p.centre(p.cell[e].get("target"))
            return abs(a[0] - b[0]) + abs(a[1] - b[1])
        for e in sorted((e for e in edges if kind_of(e) != OTHER), key=lambda e: (kind_of(e), length(e), e)):
            self.route(e)
        return self.failed


# ------------------------------------------------------------------------------------------------ texts round the routes
def _segments(page: PageGeometry) -> list:
    out = []
    for e in page.edges:
        if kind_of(e) == OTHER:
            continue
        path = page.path(e)
        out += [(e, (min(a[0], b[0]) - 1, min(a[1], b[1]) - 1, abs(a[0] - b[0]) + 2, abs(a[1] - b[1]) + 2)) for a, b in zip(path, path[1:])]
    return out


def place_texts(page: PageGeometry, frame: tuple, symbols=None) -> None:
    """A tag and name crossed by a line or over something goes to a free side of its symbol: under it, above, right, left."""
    segs = _segments(page)
    solid = {i: page.box(i) for i in page.solid}
    taps = {i: page.box(i) for i in page.taps}
    texts = {t: page.box(t) for i in page.symbols for t in page.texts_of(i)}
    for i in page.symbols if symbols is None else symbols:
        mine = [t for t in page.texts_of(i) if t[:2] in ("tg", "nm")]
        if not mine:
            continue
        x, y, w, h = solid[i]

        stubs = [page.box(k) for k in page.nozzles.get(i, ())]

        def cost(boxes):
            n = 0
            for q in boxes:
                n += 2 * sum(1 for b in stubs if overlap(q, b, 1))
                n += 10 * sum(1 for k, b in solid.items() if k != i and overlap(q, b)) + 4 * sum(1 for b in taps.values() if overlap(q, b))
                n += 10 * sum(1 for k, b in texts.items() if k not in mine and overlap(q, b, 0.5)) + 6 * sum(1 for _e, b in segs if overlap(q, b))
                n += 30 * (q[0] < frame[0] or q[1] < frame[1] or q[0] + q[2] > frame[2] or q[1] + q[3] > frame[3])
            return n
        now = [texts[t] for t in mine]
        best = (cost(now), 0, None)
        if best[0]:
            tall = sum(b[3] for b in now)
            wide = max(b[2] for b in now)
            places = [("c", x + w / 2, y + h + 2), ("c", x + w / 2, y - tall - 2), ("l", x + w + 4, y + h / 2 - tall / 2), ("r", x - 4, y + h / 2 - tall / 2),
                      ("l", x + w / 2 + 6, y + h + 2), ("r", x + w / 2 - 6, y + h + 2), ("l", x + w / 2 + 6, y - tall - 2), ("r", x + w / 2 - 6, y - tall - 2),
                      ("c", x + w / 2, y + h + 12), ("l", x + w + 4, y + 2), ("l", x + w + 4, y + h - tall), ("r", x - 4, y + 2), ("r", x - 4, y + h - tall)]
            places += [("c", x + w / 2 + s * k, y + h + 2) for k in (15, 30, 45) for s in (1, -1)] if wide > 60 else []
            for n, (how, ax, ay) in enumerate(places, 1):
                boxes, yy = [], ay
                for b in now:
                    xx = ax - b[2] / 2 if how == "c" else ax if how == "l" else ax - b[2]
                    boxes.append((round(xx, 1), round(yy, 1), b[2], b[3]))
                    yy += b[3]
                c = cost(boxes)
                if c < best[0]:
                    best = (c, n, boxes)
                    if not c:
                        break
        if best[2]:
            for t, q in zip(mine, best[2]):
                b = texts[t]
                page.shift(t, q[0] - b[0], q[1] - b[1])
                texts[t] = page.box(t)


def label_size(page: PageGeometry, eid: str) -> tuple | None:
    text = html.unescape(re.sub(r"<[^>]*>", "", page.cell[eid].get("value") or "")).strip()
    return (textsize.text_width(text, 7) + 4, 9.0) if text else None


def place_labels(page: PageGeometry, frame: tuple, edges=None) -> None:
    """The label of every line above (or under, or beside) its longest free stretch, off symbols, texts, taps and other lines."""
    segs = _segments(page)
    boxes = [page.box(i) for i in page.solid] + [page.box(t) for i in page.symbols for t in page.texts_of(i)] + [page.box(i) for i in page.taps]
    for e in sorted(page.edges):
        size = label_size(page, e) if kind_of(e) in (LINE, SIGNAL) else None
        if size is None or (edges is not None and e not in edges):
            continue
        tw, th = size
        path = page.path(e)
        total = sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(path, path[1:])) or 1.0
        best, run = None, 0.0
        for a, b in zip(path, path[1:]):
            n = abs(a[0] - b[0]) + abs(a[1] - b[1])
            level = abs(a[1] - b[1]) < 1
            for f in (0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8, 0.1, 0.9):
                x, y = a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
                for ox, oy in ([(0, -8), (0, 9), (-tw / 3, -8), (tw / 3, -8), (-tw / 3, 9), (tw / 3, 9), (0, -17), (0, 18)] if level else [(tw / 2 + 5, 0), (-tw / 2 - 5, 0)]):
                    q = (x + ox - tw / 2, y + oy - th / 2, tw, th)
                    c = 30.0 * sum(1 for o in boxes if overlap(q, o)) + 8.0 * sum(1 for s, o in segs if s != e and overlap(q, o))
                    c += (0 if n >= tw else 5) + (0 if level else 3) + abs(oy) * 0.1 + abs(ox) * 0.02 * level + abs(f - 0.5) - min(n, 400) / 400
                    if q[0] < frame[0] or q[0] + tw > frame[2] or q[1] < frame[1] or q[1] + th > frame[3]:
                        c += 60
                    if best is None or c < best[0] - 1e-9:
                        best = (c, (run + n * f) / total * 2 - 1, ox, oy, q)
            run += n
        g = page.geo(e)
        g.set("x", f"{best[1]:.3f}")
        g.set("y", "0")
        for q in [q for q in g.findall("mxPoint") if q.get("as") == "offset"]:
            g.remove(q)
        ET.SubElement(g, "mxPoint", x=f"{best[2]:.1f}", y=f"{best[3]:.1f}", **{"as": "offset"})
        boxes.append(best[4])
