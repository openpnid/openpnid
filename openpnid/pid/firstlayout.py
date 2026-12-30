"""0.17.3: the first layout of a page of the P&ID, worked on the drawn page.

The Generate draws a page the first time (or when the user asks Reposition) with places worked out from the topology; that says who is
connected to whom, not where twenty valves of a line go. Here the page is laid out as a P&ID is drawn by hand:

    rows        what a line runs through — valves, meters, reducers, taps, tees by their run, pumps, exchangers crossed from side to side —
                on one horizontal, at a pitch, the flow from left to right (a line that goes back to an earlier point: from right to left);
                a row longer than the sheet goes on in a second one;
    stations    vessels and what else a line only starts from or ends on; their instruments beside their nozzles, their motor at the shaft;
    places      one after the other, each next to what it is connected to, on the height of its nozzle when it can, on free paper always;
    branches    a drain, a safety valve, a sample on their own short row next to their nozzle, tap or tee;
    borders     sheet connectors and battery limits left (what comes) and right (what goes), at the height of their line;
    signals     controllers over or between what they read and move, their lines after those of the process;

then the free height is shared among the rows, and router.py draws the lines, puts the labels and moves the texts a line would cross. A few
pitches are tried; the measure is what the operation sheet_image lists (symbols and texts on one another, lines through a symbol) and what
is outside the drawing area. The places go into the page as if they had been drawn, and the Generate keeps them from then on."""
from __future__ import annotations

import copy
import math
import xml.etree.ElementTree as ET

from . import router
from .router import LINE, MOUNT, OTHER, SIGNAL, G, kind_of

PITCHES = ((110.0, 1.0), (100.0, 0.8), (90.0, 0.6), (80.0, 0.45))          # (between two valves, the rest in proportion)
BORDER = 12.0                                                             # from the frame to a connector
COLUMN = 40.0                                                             # the column of the connectors on each side: this and the widest
ABOVE = 62.0                                                              # an instrument over its tap
BUBBLE_GAP = 38.0
MAX_ROW_H, MAX_ROW_W = 80.0, 190.0                                        # larger than this a line does not run through it


class Block:
    """What is placed in one piece: cells with their place against the origin of the block, and the paper it takes."""

    def __init__(self, name):
        self.name, self.at, self.rects, self.links = name, {}, [], []
        self.x = self.y = None
        self.row = False

    def paper(self) -> list:
        """[(row of the grid, bits)] taken by the block at the origin, one cell wider all round."""
        if getattr(self, "_paper", None) is None:
            rows = {}
            for x, y, w, h in self.rects:
                i0, i1 = math.floor(x / G) - 1, math.ceil((x + w) / G) + 1
                bits = ((1 << (i1 - i0 + 1)) - 1) << (i0 + self.OFFSET)
                for j in range(math.floor(y / G) - 1, math.ceil((y + h) / G) + 1):
                    rows[j] = rows.get(j, 0) | bits
            self._paper = sorted(rows.items())
        return self._paper

    OFFSET = 512                                                          # the bits of a block may lie left of its origin

    def left(self):
        return min(r[0] for r in self.rects)

    def right(self):
        return max(r[0] + r[2] for r in self.rects)


class Paper:
    """What is taken on the page, one integer of bits for every row of the grid."""

    def __init__(self, frame, corner, column=112.0):
        self.frame, self.column = frame, column
        self.nx, self.ny = int(frame[2] // G) + 2, int(frame[3] // G) + 2
        side = column
        full = (1 << (self.nx + 2 * Block.OFFSET)) - 1
        i0, i1 = math.ceil((frame[0] + side) / G), math.floor((frame[2] - side) / G)
        inner = ((1 << (i1 - i0 + 1)) - 1) << (i0 + Block.OFFSET)
        self.rows = [full if not frame[1] + 14 < j * G < frame[3] - 6 else full & ~inner for j in range(self.ny)]
        self.solid = list(self.rows)                                      # without the lanes
        if corner:
            self.take((corner[0] - 10, corner[1] - 10, frame[2] - corner[0] + 10, frame[3] - corner[1] + 10))

    def take(self, r, lane: bool = False) -> None:
        i0, i1 = max(-Block.OFFSET, math.floor(r[0] / G)), math.ceil((r[0] + r[2]) / G)
        bits = ((1 << max(1, i1 - i0 + 1)) - 1) << (i0 + Block.OFFSET)
        for j in range(max(0, math.floor(r[1] / G)), min(self.ny - 1, math.ceil((r[1] + r[3]) / G)) + 1):
            self.rows[j] |= bits
            if not lane:
                self.solid[j] |= bits

    def free(self, paper: list, x: float, y: float, lanes: bool = True) -> bool:
        i, j = math.floor(x / G), math.floor(y / G)
        rows = self.rows if lanes else self.solid
        for dj, bits in paper:
            k = j + dj
            if not 0 <= k < self.ny:
                return False
            if rows[k] & (bits << i if i >= 0 else bits >> -i):
                return False
        return True

    def lane_free(self, x0: float, x1: float, y: float) -> bool:
        j = round(y / G)
        if not 0 <= j < self.ny:
            return False
        if x1 <= x0:
            return True
        a, b = math.ceil(x0 / G) + 1, math.floor(x1 / G) - 1
        a, b = max(a, math.ceil((self.frame[0] + self.column) / G)), min(b, math.floor((self.frame[2] - self.column) / G))
        return b < a or not self.rows[j] & (((1 << (b - a + 1)) - 1) << (a + Block.OFFSET))


class Link:
    """A line between two ends: each end a point of a block (or a connector: block None), the ways a line may leave it, the flow a -> b."""

    def __init__(self, edge, a, pa, da, b, pb, db, ca=None, cb=None):
        self.edge, self.a, self.pa, self.da, self.b, self.pb, self.db, self.ca, self.cb = edge, a, pa, da, b, pb, db, ca, cb

    def seen_from(self, block):
        """(my point, my ways, the other block, its point, its ways, +1 when the other is upstream, else -1, its connector)."""
        if self.a is block:
            return self.pa, self.da, self.b, self.pb, self.db, -1, self.cb
        return self.pb, self.db, self.a, self.pa, self.da, 1, self.ca


class PageLayout:
    def __init__(self, root: ET.Element, frame: tuple, corner: tuple | None, pitch=PITCHES[0]):
        self.p = router.PageGeometry(root)
        self.frame, self.corner, self.pitch, self.scale = frame, corner, pitch[0], pitch[1]
        p = self.p
        typical = {e for e in p.edges if "p15typline=" in (p.cell[e].get("style") or "")}          # they follow the page of their typical
        held = {x for e in typical for x in (p.cell[e].get("source"), p.cell[e].get("target"))}
        self.movable = {i for i in p.symbols if i.startswith(("o:", "t:"))}
        self.taps = {i for i in p.taps if i not in held}
        self.borders = [i for i in p.connectors if not i.startswith("i:") and i not in held]
        self.edges = [e for e in p.edges if e not in typical
                      and any(p.owner(x) in self.movable or x in self.taps or x in self.borders for x in (p.cell[e].get("source"), p.cell[e].get("target")))]
        self.fixed = sorted(i for i in p.solid if i not in self.movable and i not in self.borders)     # the blocks of the instances
        self.done = set()
        self.column = COLUMN + max([p.box(i)[2] for i in self.borders] + [72.0])

    # ------------------------------------------------------------------------------------------------ who is what
    def bubble(self, i) -> bool:
        return (self.p.el[i].get("symbol") or "").startswith("INSTRUMENT") or not self.p.nozzles.get(i)

    def ends(self, e):
        c = self.p.cell[e]
        return c.get("source"), c.get("target")

    def far(self, e, owner):
        a, b = self.ends(e)
        return b if self.p.owner(a) == owner else a

    def near(self, e, owner):
        a, b = self.ends(e)
        return a if self.p.owner(a) == owner else b

    def rel(self, end) -> tuple:
        """An end against the top left corner of its symbol."""
        o = self.p.owner(end)
        b, c = self.p.box(o), self.p.centre(end)
        return c[0] - b[0], c[1] - b[1]

    def collect(self):
        p = self.p
        self.lines, self.mounts, self.drives = {}, {}, {}
        for e in self.edges:
            a, b = (p.owner(x) for x in self.ends(e))
            k = kind_of(e)
            if k == LINE:
                for x in {a, b}:
                    self.lines.setdefault(x, []).append(e)
            elif k == MOUNT:
                self.mounts.setdefault(b, []).append(e)
            elif k == OTHER:
                self.drives[a] = (b, e)
        self.hung = {}                                       # a valve (not a bubble) mounted on a nozzle or a tap: its own short row
        self.beside = {}                                     # host -> the bubbles on its nozzles
        for host, es in self.mounts.items():
            for e in es:
                i = p.owner(self.ends(e)[0])
                if i not in self.movable:
                    continue
                if self.bubble(i) and i not in self.lines:
                    self.beside.setdefault(host, []).append((i, self.ends(e)[1]))
                else:
                    self.hung[i] = e
        self.row_of, self.small = {}, {}
        for i in sorted(self.movable | self.taps):
            pair = self.through(i)
            if pair is not None:
                self.small[i] = pair

    def through(self, i):
        """The (at most two) edges of the row through a symbol or a tap; None: a line does not run through it."""
        es = sorted(self.lines.get(i, []))
        if i in self.taps:
            return es[:2]
        if i in self.drives or (not es and i not in self.hung):
            return None
        x, y, w, h = self.p.box(i)
        if h > MAX_ROW_H or w > MAX_ROW_W:
            return None
        if self.bubble(i):
            return es[:2]
        ends = [(e, *self.rel(self.near(e, i))) for e in es + ([self.hung[i]] if i in self.hung else [])]
        left = [q for q in ends if q[1] < 0.3 * w]
        right = [q for q in ends if q[1] > 0.7 * w]
        best = None
        for a in left:
            for b in right:
                if abs(a[2] - b[2]) <= max(2.0, 0.12 * h) and (best is None or b[1] - a[1] > best[0]):
                    best = (b[1] - a[1], [a[0], b[0]])
        if best:
            return best[1]
        if len(ends) == 1 and (left or right):
            return [ends[0][0]]
        if len(ends) == 2 and i in self.hung and (left or right):         # a safety valve: in at the bottom, out at the side
            return [e for e in es if e != self.hung[i]][:1]
        return None

    # ------------------------------------------------------------------------------------------------ rows
    def make_rows(self) -> list:
        """[(items from left to right, edges: before the first, between, after the last)] — an edge None: nothing on that side."""
        rows, seen = [], set()

        def walk(i, e):
            items, edges = [], []
            while True:
                edges.append(e)
                if e is None:
                    return items, edges
                j = self.p.owner(self.far(e, i))
                if j in seen or j not in self.small or e not in self.small[j]:
                    return items, edges
                seen.add(j)
                items.append(j)
                e = next((x for x in self.small[j] if x != e), None)
                i = j
        for i in sorted(self.small, key=lambda i: (i in self.taps, i)):
            if i in seen:
                continue
            seen.add(i)
            pair = list(self.small[i]) + [None, None]
            fw, fe = walk(i, pair[1])
            bw, be = walk(i, pair[0])
            items, edges = bw[::-1] + [i] + fw, be[::-1] + fe
            flow = 0
            for k, e in enumerate(edges):
                if e is None or kind_of(e) != LINE:
                    continue
                a, _b = self.ends(e)
                before = items[k - 1] if k else None
                after = items[k] if k < len(items) else None
                o = self.p.owner(a)
                flow += 1 if (o == before or (before is None and o != after)) else -1
            if flow < 0:
                items, edges = items[::-1], edges[::-1]
            if len(items) == 1 and edges[0] is None and items[0] in self.hung and kind_of(edges[1] or "l:") != MOUNT:
                edges[0] = self.hung[items[0]]
            rows.append((items, edges))
        return rows

    def label(self, e) -> float:
        s = router.label_size(self.p, e) if e else None
        return s[0] if s else 0.0

    def text_width(self, i) -> float:
        return max([self.p.box(t)[2] for t in self.p.texts_of(i) if t[:2] != "rs"] or [0.0])

    def row_places(self, items, edges) -> list:
        """The centres of the items of a row against the first one."""
        p, xs, last_text = self.p, [0.0], None
        for k, i in enumerate(items):
            w = p.box(i)[2]
            tw = 0.0 if i in self.driven else self.text_width(i)
            if k:
                j = items[k - 1]
                both = [x not in self.taps and p.box(x)[2] > 20 for x in (i, j)]
                pitch = self.pitch if all(both) else 0.62 * self.pitch if any(both) else 0.5 * self.pitch
                d = max(pitch, w / 2 + p.box(j)[2] / 2 + 24 * self.scale + 6)
                if self.label(edges[k]):
                    d = max(d, w / 2 + p.box(j)[2] / 2 + self.label(edges[k]) + 12)
                x = xs[-1] + d
                if tw and last_text is not None:
                    x = max(x, last_text + tw / 2 + 8)
                xs.append(math.ceil(x / G) * G)
            if tw:
                last_text = xs[-1] + tw / 2
        return xs

    def row_block(self, items, edges, way: int) -> Block:
        p, b = self.p, Block(items[0])
        b.row, b.items, b.edges, b.way = True, items, edges, way
        xs = self.row_places(items, edges)
        xs = [x * way for x in xs]
        ys = []
        for k, (i, x) in enumerate(zip(items, xs)):
            bx, by, w, h = p.box(i)
            y = h / 2
            if i not in self.taps and not self.bubble(i):
                sides = []                                       # the nozzles of the row: before on the left (way 1), after on the right
                for e, want in ((edges[k], -way), (edges[k + 1], way)):
                    if e is not None and self.owner_end(e, i) is not None:
                        rx, ry = self.rel(self.owner_end(e, i))
                        if rx < 0.3 * w or rx > 0.7 * w:
                            sides.append((e, rx, ry, want))
                if sides and (sides[0][1] > w / 2) != (sides[0][3] > 0):
                    p.flip(i, horizontal=True)
                pick = next((s for s in sides if kind_of(s[0]) == LINE), sides[0] if sides else None)
                if pick:
                    y = pick[2]
            ys.append(y)
            self.put(b, i, x - w / 2, -y)
            if p.el[i].get("pid_class") == "TEE":                        # room for the branch, up or down
                b.rects.append((x - 8, -36, 16, 72))
            if i in self.taps:
                for m, _end in self.beside.get(i, []):
                    mw, mh = p.box(m)[2:]
                    self.put(b, m, x - mw / 2, -ABOVE - mh / 2)
                    b.rects.append((x - 3, -ABOVE, 6, ABOVE))
            else:
                self.instruments(b, i)
                self.machine(b, i)
        lo, hi = min(xs), max(xs)
        b.rects.append((lo, -14, hi - lo, 18))                          # the line and its labels
        b.first, b.last = xs[0], xs[-1]
        return b

    def owner_end(self, e, i):
        for x in self.ends(e):
            if self.p.owner(x) == i:
                return x
        return None

    def put(self, b: Block, i, x: float, y: float) -> None:
        """A symbol of the block at (x, y) against its origin, with its texts."""
        p = self.p
        bx, by, w, h = p.box(i)
        b.at[i] = (x, y)
        b.rects.append((x - 6, y - 6, w + 12, h + 12))
        for t in p.texts_of(i):
            tx, ty, tw, th = p.box(t)
            b.rects.append((x + tx - bx, y + ty - by, tw, th))
        self.done.add(i)

    def station_block(self, i) -> Block:
        b = Block(i)
        if not self.bubble(i) and i not in self.drives:                  # turned when most of its lines would come from the wrong side
            w, right = self.p.box(i)[2], 0
            for e in self.lines.get(i, []):
                n = self.near(e, i)
                side = self.p.side(n)[0][0] if n != i else 0
                right += side if self.p.cell[e].get("source") == n else -side
            if right < 0 and w:
                self.p.flip(i, horizontal=True)
        self.put(b, i, 0.0, 0.0)
        self.instruments(b, i)
        self.machine(b, i)
        return b

    def instruments(self, b: Block, i) -> None:
        """The bubbles on the nozzles of a symbol, beside it at the height of their nozzle (over or under it for those of the top and bottom)."""
        p = self.p
        x0, y0 = b.at[i]
        w, h = p.box(i)[2:]
        groups = {}
        for m, end in self.beside.get(i, []):
            if m in self.done:
                continue
            rx, ry = self.rel(end) if p.owner(end) == i and end != i else (w, h / 2)
            d = {"l": rx, "r": w - rx, "t": ry, "b": h - ry}
            groups.setdefault(min(d, key=lambda k: (d[k], k)), []).append((m, rx, ry))
        lines = [self.rel(self.near(e, i))[1] for e in self.lines.get(i, []) if self.near(e, i) != i]
        for side, ms in sorted(groups.items()):
            level = side in "lr"
            ms.sort(key=lambda q: (q[2] if level else q[1], q[0]))
            at = []
            for m, rx, ry in ms:
                v = ry if level else rx
                at.append(max(v, at[-1] + BUBBLE_GAP) if at else v)
            over = at[-1] - (ms[-1][2] if level else ms[-1][1])          # pushed too far one way: shared
            if over > 1 and len(at) > 1:
                at = [v - over / 2 for v in at]
            for (m, rx, ry), v in zip(ms, at):
                mw, mh = p.box(m)[2:]
                gap = 48.0 if level else 40.0
                if level and any(abs(v - ly) < 12 for ly in lines if ly is not None) and len(ms) == 1:
                    v += 0.0
                cx = -gap - mw / 2 if side == "l" else w + gap + mw / 2 if side == "r" else v
                cy = v if level else -gap - mh / 2 if side == "t" else h + gap + 24 + mh / 2
                self.put(b, m, x0 + cx - mw / 2, y0 + cy - mh / 2)

    def machine(self, b: Block, i) -> None:
        """The motor of a machine at its shaft and the drive of the motor beside it."""
        p = self.p
        for m in sorted(k for k, (host, _e) in self.drives.items() if host == i and k not in self.done and k in self.movable):
            x0, y0 = b.at[i]
            w, h = p.box(i)[2:]
            at = router_end(p.cell[self.drives[m][1]].get("style"), "entry") or (0.5, 1.0)
            mw, mh = p.box(m)[2:]
            sx, sy = x0 + at[0] * w, y0 + at[1] * h
            if at[1] >= 0.95 or not (at[0] <= 0.05 or at[0] >= 0.95 or at[1] <= 0.05):
                x, y = sx - mw / 2, y0 + h + 46
                self.texts_aside(b, i, sx)
            elif at[1] <= 0.05:
                x, y = sx - mw / 2, y0 - 46 - mh
                self.put(b, m, x, y)
                self.texts_aside(b, m, sx)
            else:
                x, y = (x0 - 46 - mw if at[0] <= 0.05 else x0 + w + 46), sy - mh / 2
            self.put(b, m, x, y)
            for v in sorted(k for k, (host, _e) in self.drives.items() if host == m and k not in self.done):
                vw, vh = p.box(v)[2:]
                tw = max(self.text_width(v), self.text_width(m))
                self.put(b, v, x + mw / 2 + max(mw / 2 + 40, tw + 12) - vw / 2 + 8, y + mh / 2 - vh / 2)

    def texts_aside(self, b: Block, i, x: float) -> None:
        """The tag and the name under a machine left of its shaft."""
        p = self.p
        bx, by, _w, _h = p.box(i)
        dx = b.at[i][0]
        for t in p.texts_of(i):
            if t[:2] == "rs":
                continue
            tx, ty, tw, th = p.box(t)
            new = x - 8 - tw
            p.shift(t, new - (dx + tx - bx), 0.0)
            b.rects.append((new, b.at[i][1] + ty - by, tw, th))

    # ------------------------------------------------------------------------------------------------ blocks and links
    def make_blocks(self) -> None:
        width = self.frame[2] - self.frame[0] - 2 * self.column - 20
        self.driven = {host for m, (host, _e) in self.drives.items()}
        parts = []
        for items, edges in self.make_rows():
            xs = self.row_places(items, edges)
            n = max(1, math.ceil((xs[-1] + 80) / width))
            cut = [0]
            for k in range(1, n):                                       # a row longer than the sheet: in pieces of about the same length
                cut.append(max(cut[-1] + 1, min(range(len(xs)), key=lambda q: abs(xs[q] - xs[-1] * k / n))))
            cut = [c for c in cut if c < len(items)] + [len(items)]
            parts += [(items[a:z], edges[a:z + 1]) for a, z in zip(cut, cut[1:]) if z > a]
        self.parts = parts
        self.where = {}
        ways = getattr(self, "ways", {})
        self.blocks = []
        for items, edges in parts:
            b = self.row_block(items, edges, ways.get(items[0], 1))
            self.blocks.append(b)
        for i in sorted(self.movable):
            if i in self.done or i in self.drives:
                continue
            if self.lines.get(i) or i in self.hung or i in self.beside or i in self.driven:
                self.blocks.append(self.station_block(i))
        for i in sorted(self.drives):                                   # a drive of something that is not on this page
            if i not in self.done and i in self.movable:
                self.blocks.append(self.station_block(i))
        for b in self.blocks:
            for i in b.at:
                self.where[i] = b
        for i in self.fixed:                                            # they stay where the page of their typical has them
            b = Block(i)
            b.x, b.y, w, h = self.p.box(i)
            b.at[i], b.rects = (0.0, 0.0), [(0.0, 0.0, w, h)]
            self.where[i] = b
        self.links = []
        inner = {e for b in self.blocks if b.row for e in b.edges[1:-1] if e}
        for e in self.edges:
            if kind_of(e) not in (LINE, MOUNT) or e in inner:
                continue
            a, z = self.ends(e)
            if kind_of(e) == MOUNT:
                if self.p.owner(a) not in self.hung:
                    continue
                a, z = z, a                                             # from what carries it to the valve
            ba, bz = self.where.get(self.p.owner(a)), self.where.get(self.p.owner(z))
            if (ba is None and bz is None) or ba is bz:
                continue
            k = Link(e, ba, self.point(ba, a), self.ways_of(e, a), bz, self.point(bz, z), self.ways_of(e, z), None if ba else a, None if bz else z)
            self.links.append(k)
            for b in (ba, bz):
                if b is not None:
                    b.links.append(k)

    def point(self, b, end):
        if b is None:
            return None
        o = self.p.owner(end)
        x, y = b.at[o]
        if end == o:
            w, h = self.p.box(o)[2:]
            return x + w / 2, y + h / 2
        r = self.rel(end)
        return x + r[0], y + r[1]

    def ways_of(self, e, end) -> list:
        o = self.p.owner(end)
        b = self.where.get(o)
        if b is not None and b.row and o in (b.items[0], b.items[-1]) and (o in self.taps or self.bubble(o)):
            if len(b.items) > 1:                                        # the end of a row: straight out of it
                return [(-b.way, 0)] if o == b.items[0] else [(b.way, 0)]
        return self.p.side(end)

    # ------------------------------------------------------------------------------------------------ from left to right
    def order(self) -> dict:
        """The least x of every block from the flow; a row that goes back to something upstream is turned (way -1)."""
        flow = {id(b): [] for b in self.blocks}
        for k in self.links:
            if id(k.a) in flow and id(k.b) in flow:
                gap = 40.0 + (self.label(k.edge) if (1, 0) in k.da and (-1, 0) in k.db else 0.0)
                if kind_of(k.edge) == MOUNT:
                    gap = 30.0
                flow[id(k.a)].append((k.b, k.pa[0] + gap - k.pb[0], k))
        into = {id(b): 0 for b in self.blocks}
        for b in self.blocks:
            for t, _d, _k in flow[id(b)]:
                into[id(t)] += 1
        state, back = {}, set()

        def rank(b):
            fed = any(k.b is b and k.ca for k in b.links)
            return into[id(b)] > 0, not fed, -len(getattr(b, "items", ())), b.name
        for root in sorted(self.blocks, key=rank):
            stack = [(root, iter(sorted(flow[id(root)], key=lambda q: q[0].name)))] if id(root) not in state else []
            state.setdefault(id(root), 1)
            while stack:
                b, it = stack[-1]
                nxt = next(it, None)
                if nxt is None:
                    state[id(b)] = 2
                    stack.pop()
                elif state.get(id(nxt[0])) == 1:
                    back.add(id(nxt[2]))
                elif id(nxt[0]) not in state:
                    state[id(nxt[0])] = 1
                    stack.append((nxt[0], iter(sorted(flow[id(nxt[0])], key=lambda q: q[0].name))))
        self.back = back
        turned = set()
        for b in self.blocks:
            if b.row and b.way == 1 and any(id(k) in back and k.edge == b.edges[-1] for k in b.links) \
                    and any(k.edge == b.edges[0] and k.a is not None for k in b.links):
                turned.add(b.items[0])
        least = {id(b): 0.0 for b in self.blocks}
        for _n in range(len(self.blocks)):                               # longest path
            moved = False
            for b in self.blocks:
                for t, d, k in flow[id(b)]:
                    if id(k) in back or getattr(b, "way", 1) < 0 or getattr(t, "way", 1) < 0:
                        continue
                    v = least[id(b)] + d
                    if v > least[id(t)] + 0.5:
                        least[id(t)] = v
                        moved = True
            if not moved:
                break
        self.least = least
        return turned

    # ------------------------------------------------------------------------------------------------ one after the other
    def place(self) -> bool:
        f = self.frame
        paper = self.paper = Paper(f, self.corner, self.column)
        for i in self.fixed:
            x, y, w, h = self.p.box(i)
            paper.take((x - 20, y - 20, w + 40, h + 60))
        for x, y, w, h in self.p.notes:
            paper.take((x - 6, y - 6, w + 12, h + 12))
        x0 = f[0] + self.column + 10
        todo = list(self.blocks)
        ok = True

        def weight(b):
            best = 0
            for k in b.links:
                _p, mine, other, _q, its, _s, con = k.seen_from(b)
                if other is not None and other.x is not None:
                    straight = any((-d[0], -d[1]) in its and d[0] for d in mine)
                    best = max(best, 3 if straight else 2)
            size = sum(r[2] * r[3] for r in b.rects)
            return -best, -(size if best else size + 1e5 * any(k.ca for k in b.links)), b.name
        while todo:
            b = min(todo, key=weight)
            todo.remove(b)
            if not self.place_one(b, x0):
                ok = False
        return ok

    def place_one(self, b: Block, x0: float) -> bool:
        f, paper, sheet = self.frame, b.paper(), self.paper
        near = [k.seen_from(b) for k in b.links]
        near = [(p, mine, o, (o.x + q[0], o.y + q[1]) if o is not None and o.x is not None else None, its, s, con, k)
                for (p, mine, o, q, its, s, con), k in zip(near, b.links)]
        known = [n for n in near if n[3] is not None]
        way = getattr(b, "way", 1)
        least = x0 + self.least[id(b)] - (b.left() if not b.row else 0.0)
        ys, xs = set(), set()
        for p, mine, o, q, its, s, con, k in known:
            level, its_level = any(d[0] for d in mine), any(d[0] for d in its)
            if level and its_level:
                ys.add(q[1] - p[1])
            for d in its:
                if d[1]:
                    ys.update(q[1] + d[1] * v - p[1] for v in (60, 80, 100, 120, 150))
            for d in mine:
                if d[1]:
                    ys.update(q[1] - d[1] * v - p[1] for v in (50, 70, 90, 120))
            for d in mine:
                if d[0]:
                    xs.update(q[0] - d[0] * v - p[0] for v in (34, 50, 70, 100, 140))
                elif any(e[1] == -d[1] for e in its):
                    xs.add(q[0] - p[0])
        top, bottom = f[1] + 20, f[3] - 20
        step = 2 * G
        ys = {y for y in ys if top < y < bottom} | {round(top + 10 + v * step, 1) for v in range(int((bottom - top) / step))}
        a, z = x0 - (b.left()), f[2] - self.column - 10 - b.right()
        xs = {x for x in xs if a <= x <= z} | {round(a + v * step, 1) for v in range(max(1, int((z - a) / step) + 1))}
        if not known:
            xs.add(max(a, min(z, least)))
        best = None
        n_known = len(known)
        head = top - min(r[1] for r in b.rects)                         # room over a top nozzle, over the valves that go on a tap
        head += 100 if not b.row and any(d[1] < 0 for n in near for d in n[1]) else 50 if any(kind_of(k.edge) == MOUNT for k in b.links) else 0
        for y in sorted(ys):
            for x in sorted(xs):
                c = 0.0
                for p, mine, o, q, its, s, con, k in near:
                    mx, my = x + p[0], y + p[1]
                    if q is not None:
                        dx, dy = q[0] - mx, q[1] - my
                        c += abs(dx) * 0.8 + abs(dy)
                        if any(d[0] and (-d[0], 0) in its and dx * d[0] > 0 for d in mine) and abs(dy) > 0.7:
                            c += 30
                        if not any(dx * d[0] + dy * d[1] > 22 for d in mine):
                            c += 90                                     # it would leave the wrong way
                        if not any(-dx * d[0] - dy * d[1] > 22 for d in its):
                            c += 90
                    elif con is not None:
                        edge = f[0] if s > 0 else f[2]
                        c += abs(mx - edge) * 0.06
                        if not any(d[0] * (edge - mx) > 0 for d in mine):
                            c += 40
                if n_known:
                    c += max(0.0, least - x) * 0.05 * way
                else:
                    c += abs(x - least) * 0.8 + abs(y - head) * 0.5
                if best is not None and c >= best[0]:
                    continue
                if not sheet.free(paper, x, y):
                    continue
                for p, mine, o, q, its, s, con, k in near:
                    if con is not None and (1 if s < 0 else -1, 0) in mine and not sheet.lane_free(
                            *((f[0], x + b.left()) if s > 0 else (x + b.right(), f[2])), y + p[1]):
                        c += 120
                    elif q is not None and abs(q[1] - y - p[1]) <= 0.7 and not sheet.lane_free(
                            *((o.x + o.right(), x + b.left()) if q[0] < x + p[0] else (x + b.right(), o.x + o.left())), y + p[1]):
                        c += 60
                if best is None or c < best[0]:
                    best = (c, x, y)
        if best is None:                                                # no free paper: over the lanes, else at the least bad place
            for y in sorted(ys):
                for x in sorted(xs):
                    if sheet.free(paper, x, y, lanes=False):
                        c = sum(abs(q[0] - x - p[0]) + abs(q[1] - y - p[1]) for p, _m, _o, q, _i, _s, _c, _k in known)
                        if best is None or c < best[0]:
                            best = (c, x, y)
        good = best is not None
        if not good:
            best = (0.0, max(a, min(z, least)), known[0][3][1] if known else (top + bottom) / 2)
            self.crowded = getattr(self, "crowded", 0) + 1
        b.x, b.y = best[1], best[2]
        for r in b.rects:
            sheet.take((b.x + r[0], b.y + r[1], r[2], r[3]))
        for p, mine, o, q, its, s, con, k in near:
            mx, my = b.x + p[0], b.y + p[1]
            if con is not None and any(d[0] for d in mine):
                edge = f[0] if s > 0 else f[2]
                sheet.take((min(mx, edge), my - 3, abs(mx - edge), 6), lane=True)
            elif q is not None and abs(q[1] - my) <= 0.7:
                sheet.take((min(mx, q[0]), my - 3, abs(mx - q[0]), 6), lane=True)
        return good

    # ------------------------------------------------------------------------------------------------ the free height
    def spread(self) -> None:
        """The height nobody takes is shared among the gaps between the rows (up to 140 px each); the page starts from its top."""
        f = self.frame
        if self.fixed or not self.blocks:
            return
        taken = sorted((b.y + min(r[1] for r in b.rects), b.y + max(r[1] + r[3] for r in b.rects)) for b in self.blocks)
        bands = []
        for lo, hi in taken:
            if bands and lo <= bands[-1][1] + 1:
                bands[-1][1] = max(bands[-1][1], hi)
            else:
                bands.append([lo, hi])
        bottom = f[3] - 30
        if self.corner and max(b.x + b.right() for b in self.blocks) > self.corner[0] - 20:
            bottom = self.corner[1] - 20
        room = bottom - (f[1] + 60) - sum(hi - lo for lo, hi in bands)
        gaps = [q[0] - p[1] for p, q in zip(bands, bands[1:])]
        if room <= sum(gaps):
            return
        extra = min(140.0, (room - sum(gaps)) / (len(bands) + 1))
        y, moves = f[1] + 60 + extra * 0.6, []
        for n, (lo, hi) in enumerate(bands):
            moves.append((lo, hi, round((y - lo) / G) * G))
            y += hi - lo + (min(gaps[n], 60.0) + extra if n < len(gaps) else 0)
        for b in self.blocks:
            top = b.y + min(r[1] for r in b.rects)
            b.y += next(d for lo, hi, d in moves if lo - 1 <= top <= hi + 1)

    # ------------------------------------------------------------------------------------------------ onto the page
    def write(self) -> None:
        for b in self.blocks:
            for i, (x, y) in b.at.items():
                self.p.move(i, b.x + x, b.y + y)
        for i in sorted(self.movable):                                   # a tee whose branch goes up is turned
            if self.p.el[i].get("pid_class") != "TEE":
                continue
            for e in self.lines.get(i, []):
                n = self.near(e, i)
                side = self.p.side(n)
                if n != i and side and side[0][1] and e not in self.small.get(i, []):
                    if (self.p.centre(self.far(e, i))[1] - self.p.centre(i)[1]) * side[0][1] < -20:
                        self.p.flip(i, vertical=True)

    def borders_of(self, signals: bool) -> None:
        """The connectors of the lines (or of the signals) on their border, at the height of what they are joined to."""
        p, f = self.p, self.frame
        used = self.used
        todo = []
        for i in self.borders:
            es = [e for e in self.edges if i in self.ends(e)]
            if any(kind_of(e) == SIGNAL for e in es) != signals:
                continue
            out = any(p.cell[e].get("source") == i for e in es) or (not es and p.el[i].get("direction") == "in")
            ys = []
            for e in es:
                far = self.far(e, i)
                x, y = p.centre(far)
                ways = p.side(far)
                level = any(d[0] == (-1 if out else 1) for d in ways) or signals
                ys.append((0 if level else 1, y if level else y + 50 * (ways[0][1] or 0), e))
            ys.sort()
            todo.append((ys[0][0] if ys else 2, ys[0][1] if ys else f[1] + 120, i, out))
        for how, y, i, out in sorted(todo):
            w, h = p.box(i)[2:]
            side = "l" if out else "r"
            top, bottom = f[1] + h / 2 + 10, (f[3] if side == "l" or not self.corner else self.corner[1]) - h / 2 - 8
            y = min(max(y, top), bottom)
            k, at = 0, y
            while any(abs(at - u) < (h + v) / 2 + 8 for u, v in used[side]) or not top - 1 <= at <= bottom + 1:
                k += 1
                at = y + (k + 1) // 2 * 5 * (1 if k % 2 else -1)
                if k > 800:
                    at = y
                    break
            used[side].append((at, h))
            p.move(i, f[0] + BORDER if side == "l" else f[2] - BORDER - w, at - h / 2)

    def controllers(self) -> None:
        """What only signals reach (controllers, calculated values), over or between what it is joined to."""
        p, f = self.p, self.frame
        left = [i for i in sorted(self.movable) if i not in self.done]
        joined = {i: [] for i in left}
        for e in self.edges:
            if kind_of(e) == SIGNAL:
                a, b = (p.owner(x) for x in self.ends(e))
                for x, y in ((a, b), (b, a)):
                    if x in joined and y != x:
                        joined[x].append(y)
        paper = Paper(f, self.corner, self.column)
        for r in p.notes:
            paper.take(r)
        for i in p.solid:
            if i in left or i in self.borders:
                continue
            x, y, w, h = p.box(i)
            paper.take((x - 8, y - 8, w + 16, h + 16))
            for t in p.texts_of(i):
                paper.take(p.box(t))
        for e in self.edges:                                             # off the straight stretches of the lines
            if kind_of(e) in (LINE, MOUNT):
                a, b = (p.centre(x) for x in self.ends(e))
                if abs(a[1] - b[1]) < 1 or abs(a[0] - b[0]) < 1:
                    paper.take((min(a[0], b[0]) - 4, min(a[1], b[1]) - 10, abs(a[0] - b[0]) + 8, abs(a[1] - b[1]) + 16))
        while left:
            i = max(left, key=lambda i: (sum(1 for j in joined[i] if j not in left and j not in self.borders), -left.index(i)))
            left.remove(i)
            w, h = p.box(i)[2:]
            b = Block(i)
            b.rects = [(-8, -8, w + 16, h + 16)] + [(p.box(t)[0] - p.box(i)[0], p.box(t)[1] - p.box(i)[1], *p.box(t)[2:]) for t in p.texts_of(i)]
            near = [p.centre(j) for j in joined[i] if j not in left and j not in self.borders]
            side = [f[0] if any(p.cell[e].get("source") == j for e in self.edges if j in self.ends(e)) else f[2] for j in joined[i] if j in self.borders]
            best = None
            for y in range(int(f[1] + 24), int(f[3] - 40), 10):
                for x in range(int(f[0] + self.column + 10), int(f[2] - self.column - w), 20):
                    cx, cy = x + w / 2, y + h / 2
                    c = 0.0
                    for q in near:
                        c += abs(cx - q[0]) + abs(cy - q[1]) + (24 if cy > q[1] - 20 else 0)
                    if not near:
                        c = (cy - f[1]) * 1.0 + abs(cx - (f[0] + 300)) * 0.3
                    c += sum(abs(cx - s) * 0.05 for s in side)
                    if (best is None or c < best[0]) and paper.free(b.paper(), x, y):
                        best = (c, x, y)
            if best is None:
                best = (0, f[0] + self.column + 20, f[1] + 30)
                self.crowded = getattr(self, "crowded", 0) + 1
            y = best[2] + h / 2
            for q in near:                                              # exactly on the height of one it reads or moves, when that is close
                if abs(q[1] - y) < 12 and paper.free(b.paper(), best[1], q[1] - h / 2):
                    y = q[1]
                    break
            p.move(i, best[1], y - h / 2)
            self.done.add(i)
            paper.take((best[1] - 14, y - h / 2 - 14, w + 28, h + 28))

    def run(self) -> dict:
        p = self.p
        for i in self.movable:                                          # the texts under their symbols: from there they are moved
            x, y, w, h = p.box(i)
            yy = y + h + 2
            for t in p.texts_of(i):
                _x, _y, tw, th = p.box(t)
                if t[:2] == "rs":
                    p.shift(t, x + w / 2 - tw / 2 - _x, y - th - 1 - _y)
                else:
                    p.shift(t, x + w / 2 - tw / 2 - _x, yy - _y)
                    yy += th
        self.collect()
        self.ways = {}
        self.make_blocks()
        turned = self.order()
        if turned:
            self.ways = {i: -1 for i in turned}
            self.done = set()
            self.blocks = []
            self.make_blocks()
            self.order()
        self.crowded = 0
        self.place()
        self.spread()
        self.write()
        self.used = {"l": [], "r": []}
        for i in p.connectors:
            if i not in self.borders:
                x, y, w, h = p.box(i)
                if x < self.frame[0] + self.column:
                    self.used["l"].append((y + h / 2, h))
                elif x + w > self.frame[2] - self.column:
                    self.used["r"].append((y + h / 2, h))
        self.borders_of(False)
        self.controllers()
        self.borders_of(True)
        way = router.Router(p, self.frame, self.corner)
        edges = [e for e in self.edges if kind_of(e) != OTHER]
        for e in self.edges:
            p.set_points(e, [])
        failed = way.run(edges, keep=[e for e in p.edges if e not in self.edges and kind_of(e) != OTHER])
        router.place_texts(p, self.frame, sorted(self.movable))
        router.place_labels(p, self.frame, set(edges))
        return {"failed": failed, "crowded": self.crowded}


def router_end(style, which):
    from .pid_drawio import line_end
    return line_end(style, which)


def outside(p: router.PageGeometry, frame: tuple, corner: tuple | None) -> int:
    n = 0
    boxes = [p.box(i) for i in list(p.solid) + p.taps] + [p.box(t) for i in p.symbols for t in p.texts_of(i)]
    for x, y, w, h in boxes:
        n += x < frame[0] - 0.5 or y < frame[1] - 0.5 or x + w > frame[2] + 0.5 or y + h > frame[3] + 0.5
        if corner:
            n += router.overlap((x, y, w, h), (corner[0], corner[1], corner[2] - corner[0], corner[3] - corner[1]))
    return n


def measure(root: ET.Element, frame: tuple, corner: tuple | None) -> dict:
    """What is wrong on a page: what overlaps (the list of sheet_image) and what is outside the drawing area."""
    from ..ops.sheet_image import geometry, overlaps
    p = router.PageGeometry(root)
    return {"overlaps": len(overlaps(geometry(root))), "outside": outside(p, frame, corner)}


def lay_out(root: ET.Element, frame: tuple, corner: tuple | None) -> dict | None:
    """Lays the page out in place; the best of a few pitches. Returns {overlaps, outside, failed, moved, ...}, None: nothing to place."""
    best = None
    p = router.PageGeometry(root)
    if not any(i.startswith(("o:", "t:")) for i in p.symbols) and not any(i.startswith(("x:", "xs:", "b:")) for i in p.connectors):
        return None
    for n, pitch in enumerate(PITCHES):
        work = copy.deepcopy(root)
        job = PageLayout(work, frame, corner, pitch)
        r = job.run()
        r.update(measure(work, frame, corner), pitch=pitch[0], symbols=len(job.movable))
        score = 10 * r["overlaps"] + 20 * r["outside"] + 30 * len(r["failed"]) + 5 * r["crowded"]
        if best is None or score < best[0]:
            best = (score, n, work, r)
        if not score:
            break
    root[:] = list(best[2])
    return best[3]


# ------------------------------------------------------------------------------------------------ for the Generate
def _places(root: ET.Element) -> dict:
    p = router.PageGeometry(root)
    return {i: p.box(i)[:2] for i in p.symbols if i.startswith(("o:", "t:"))}


def state_of(root: ET.Element, diagram: ET.Element, config: dict) -> tuple:
    """(what overlaps, the places of the symbols) of a page as it is."""
    from ..ops.sheet_image import geometry, overlaps
    return len(overlaps(geometry(root))), _places(root)


def lay_page(r, diagram: ET.Element) -> bool:
    """Lays out a page of the drawing r has made (in place); False when there is nothing to place on it."""
    from . import placed
    from .pid_drawio import diagram_root
    root = diagram_root(diagram)
    if root is None:
        return False
    frame, corner = router.area_of(diagram, r.db.config)
    try:
        found = lay_out(root, frame, corner)
    except Exception:      # noqa: BLE001 — it worked on a copy: the page keeps the places it was drawn with
        r.relayout_report.setdefault(diagram.get("id"), {"moved": 0, "fits": True})["failed"] = True
        return False
    if found is None:
        return False
    if found["outside"] or found["crowded"] or found["failed"]:         # not on this format: which one would do, only said
        found["needs"] = larger_format(root, diagram, r.db.config)
    for e in [e for e in root if (e.get("id") or "").startswith("nd:")]:  # the descriptions of the nozzles: at their place by default
        root.remove(e)
    placed.set_placed(root, None, "auto")
    placed.write_ends(root)
    if diagram.get("id") in r.relayout_report:
        r.relayout_report[diagram.get("id")]["layout"] = found
    return True


def larger_format(root: ET.Element, diagram: ET.Element, config: dict) -> str | None:
    """The smallest format larger than that of the page on which everything finds its place; None: not even on A0 (split the sheet)."""
    from .sheets import FORMATS
    model = diagram.find("mxGraphModel")
    width = float(model.get("pageWidth") or 0)
    k = None
    for fmt, (w, h, _c, _r) in FORMATS.items():
        probe = ET.Element("diagram")
        if k is None:
            import json
            from . import sheet as sh
            k = json.loads(sh.CONFIG_FILE.read_text(encoding="utf-8"))["sheet"]["px_per_mm"]
        if w * k <= width + 1:
            continue
        ET.SubElement(probe, "mxGraphModel", pageWidth=f"{w * k:.0f}", pageHeight=f"{h * k:.0f}")
        frame, corner = router.area_of(probe, config)
        found = lay_out(copy.deepcopy(root), frame, corner)
        if found and not (found["outside"] or found["crowded"] or found["failed"]):
            return fmt
    return None


def report_page(r, diagram: ET.Element) -> None:
    """What Reposition says of a page: how many objects moved, what overlaps before and after, whether it fits."""
    from .pid_drawio import diagram_root
    rep = r.relayout_report.get(diagram.get("id")) or {}
    found = rep.pop("layout", None)
    root = diagram_root(copy.deepcopy(diagram))                        # a copy: reading it takes the groups apart
    if found is None or root is None:
        return
    frame, corner = router.area_of(diagram, r.db.config)
    now = measure(root, frame, corner)
    before, places = r.prev_measure.get(diagram.get("id"), (None, {}))
    here = _places(root)
    rep.update(overlaps_before=before, overlaps_after=now["overlaps"], outside=now["outside"], needs=found.get("needs"),
               fits=not now["outside"] and not found["crowded"], no_way=found["failed"],
               moved=sum(1 for i, q in here.items() if i not in places or abs(q[0] - places[i][0]) > 0.5 or abs(q[1] - places[i][1]) > 0.5))
