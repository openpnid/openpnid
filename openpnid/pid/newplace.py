"""0.15.30 (point 18 of the list) — where a NEW object of the P&ID is born, so that its lines do not spoil the drawing.

Before, an object without a place in the drawing went to the automatic grid under everything else on the sheet ("nell'angolo"),
and as soon as it was connected its lines crossed the sheet to reach it. Now, on a page that was already drawn, an object that has
no geometry yet (one that has its place in the drawing is never moved) is born where it belongs:

  A1  an in-line object put in a line that is drawn: on the line, at the middle of the longest straight stretch of its old route
      (ends and waypoints); the old route is cut there — the piece that comes before keeps the waypoints before the point, the
      piece after the ones after it. The line stays where it was.
  A2  an object mounted on an object, or on a tap of a line: next to what carries it (above it, else beside or below), on the
      first place that covers nothing.
  A3  an object at the end of a line whose other end is drawn: just out of that nozzle, on the side the nozzle faces.
  B   everything else (a new equipment with nothing drawn to connect to on this sheet, no free place): the PARKING area of the
      sheet — a column inside the drawing area, on the right above the title block, framed on a layer of its own. The lines of
      an object in the parking are not drawn (nor the line to what carries it) until it is moved out of the parking: at the next
      Generate they are drawn as usual. The sheet and the summary of the Generate say how many are parked; Check says it too.

0.15.100: the parking in three times for a new equipment WITH connections. Generate 1 puts it in the parking as a
GROUP — the body, the objects mounted on it beside it, the in-line objects and the objects on taps of its lines in a row under it —
and draws none of its lines; no tap of a parked object is drawn on an existing line (that line does not move). The user drags the
body out and saves. Generate 2 draws a line when all its ends are out of the parking (or drawn): its objects left in the parking go
on it (A1 on the old route, else along the new one), the mounted ones next to what carries them (A2). An object dragged out by
hand keeps its place (0.15.44). A3 stays for a new object with ONE line to a drawn nozzle (a drain pot); a new object with no line
is parked as before. The parking grows down, then in columns to the right, outside the frame of the sheet.

A page drawn for the first time (a new sheet, a new project) keeps the automatic grid: there is nothing to spoil yet.
Mixed into PIDRenderer (pid_drawio.py); the renderer calls _defer / _place_new / _route_plan / _parked_line / _parking_frame.
"""
from __future__ import annotations

import copy
import html
from xml.etree import ElementTree as ET

PARK_W_MM = 62                     # width of the parking column
MARGIN = 14                        # px kept free around a new object
MARK_GAP = 4                       # 0.16.53: px kept free between a new object and a text or a line already drawn
MARK_LAYERS = {"tags", "names", "reducer_sizes", "notes"}     # 0.16.53: layers whose cells are texts (the nozzle descriptions are off)


def obj_of(cell: str | None) -> str:
    """The object a cell belongs to: 'o:TAG:N1' -> 'o:TAG', 't:CODE:role:N1' -> 't:CODE:role', 'i:12:role:N2' -> 'i:12:role'; a tap,
    a terminal, an off-page connector are themselves."""
    c = cell or ""
    if c.startswith("o:") and c.count(":") >= 2:
        return c.rsplit(":", 1)[0]
    if c.startswith(("t:", "i:")) and c.count(":") >= 3:
        return c.rsplit(":", 1)[0]
    return c


def _rect_overlap(a, b) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _seg_hits(p, q, r) -> bool:
    """0.16.53: the segment p-q crosses (or is inside) the rectangle r = (x, y, w, h) — Liang-Barsky clipping."""
    x0, y0 = p
    dx, dy = q[0] - p[0], q[1] - p[1]
    t0, t1 = 0.0, 1.0
    for pk, qk in ((-dx, x0 - r[0]), (dx, r[0] + r[2] - x0), (-dy, y0 - r[1]), (dy, r[1] + r[3] - y0)):
        if pk == 0:
            if qk < 0:
                return False
            continue
        t = qk / pk
        if pk < 0:
            if t > t1:
                return False
            t0 = max(t0, t)
        else:
            if t < t0:
                return False
            t1 = min(t1, t)
    return t0 <= t1


class NewPlaces:
    """Mixin of PIDRenderer. State (set in _init_newplace): new_cells, parked, typ_parked, split_plan, parked_tags, deferred."""

    def _init_newplace(self):
        self.new_cells = set()          # geometry ids of the objects placed new this time (no geometry in the drawing)
        self.parked = {}                # page id -> {sub_equipment id} in the parking area
        self.typ_parked = set()         # geometry ids of the TYP pages in their parking (their instances are parked too)
        self.parked_tags = []           # tags (or CODE.role) parked, for the summary and the Check
        self.split_plan = {}            # (page id, object before, object after) -> waypoints of a piece of line cut by a new object
        self.prev_line_edges = {}       # page id -> {edge id: (source, target)} of the line pieces of the previous drawing
        self.prev_parked = set()        # cell ids put in the parking by the last Generate (attribute p15_parked): only those can be parked
        self.deferred = []              # objects waiting for their place (this _place call)
        self.park_cells = set()         # cell ids parked this time: their symbol gets p15_parked="1"
        self.park_label = {}            # 0.15.120: cell id parked this time -> its label in parked_tags
        self.placed_near = 0            # objects born where they belong (A1-A3)
        self.lines_parked = 0           # line pieces not drawn: an end in the parking
        self.relaid = set()             # 0.15.37: cells of a page left all in the parking, laid out again as on a new page
        self._laid = {}                 # 0.15.37: page id -> the page still has something of its old layout
        self.replaced = set()           # 0.15.100: cells left in the parking that get a new place this time (the parking is laid out again)
        self.lines_waiting = []         # 0.15.100: numbers of the lines not drawn because an end or an object of theirs is in the parking
        self.groups_parked = []         # 0.15.100: equipment parked with their objects, one group each
        self.prev_marks = {}            # 0.16.53: page id -> [(x, y, w, h)] of the texts of the previous drawing
        self.prev_paths = {}            # 0.16.53: page id -> [(source, target, source point, target point, [waypoints])] of its edges
        self._paths_now = {}            # 0.16.53: page id -> [[(x, y), ...]] the edges as polylines (worked out once per _place_new)
        self._marks_on = True           # 0.16.53: _free also asks texts and lines (off for the second try, the rule before 0.16.53)

    # ------------------------------------------------------------------ a page with nothing of its old layout (0.15.37)
    def _still_here(self, cid: str) -> bool:
        """An object cell of the drawing that is an object of the database now: 'o:TAG' active, 't:CODE:role' a role of a typical
        that has an active instance."""
        if cid.startswith("o:"):
            return bool(self.db.scalar("SELECT 1 FROM v_tag WHERE tag15p = ? AND status = 'active'", (cid[2:],)))
        if cid.startswith("t:"):
            parts = cid.split(":", 2)
            if len(parts) < 3:
                return False
            return bool(self.db.scalar("SELECT 1 FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id WHERE e.typical_code = ? "
                                       "AND se.role = ? AND se.status = 'active' AND e.status = 'active'", (parts[1], parts[2])))
        return False

    def _left_parked(self, cid: str, page_id: str) -> bool:
        """0.15.44: put in the parking by the program AND still in the parking. An object the engineer dragged out of the parking
        keeps the attribute p15_parked in draw.io, but its place is his: it is part of his layout."""
        if cid not in self.prev_parked:
            return False
        geo = self.prev.get(cid)
        return geo is None or self._in_parking(page_id, geo)

    def _laid_out(self, page_id: str) -> bool:
        """A page drawn before that still carries a layout of the engineer: an object that is still in the database and that the
        program did not put in the parking. A page whose old objects are all gone (a typical page kept from instances that were
        deleted) or all left in the parking is laid out again as a new page: new objects are not parked there."""
        if page_id not in self._laid:
            self._laid[page_id] = any(pid == page_id and cid.startswith(("o:", "t:")) and not self._left_parked(cid, pid)
                                      and self._still_here(cid) for cid, pid in self.prev_page.items())
        return self._laid[page_id]

    def _relaid(self, gid: str, page_id: str) -> bool:
        """An object the program parked on a page that has nothing else of its old layout: it gets the automatic place again."""
        if page_id in self.prev_pages and self._left_parked(gid, page_id) and not self._laid_out(page_id):
            self.relaid.add(gid)
            return True
        return False

    # ------------------------------------------------------------------ texts and lines of the previous drawing (0.16.53)
    def _read_marks(self, page_id: str, root) -> None:
        """0.16.53 (rest of issue #3, I-051): the texts (tags, names, reducer sizes, notes, any text cell) and the edges (lines, signal
        lines, hand lines) of a page of the previous drawing, so that a new object is not put on them."""
        marks, paths = [], []
        for el in root:
            c = el if el.tag == "mxCell" else el.find("mxCell")
            if c is None:
                continue
            g = c.find("mxGeometry")
            if g is None or g.get("relative") == "1" and c.get("edge") != "1":
                continue
            if c.get("vertex") == "1":
                st = c.get("style") or ""
                if c.get("parent") in MARK_LAYERS or st.startswith("text;") or ";text;" in st:
                    try:
                        r = tuple(float(g.get(a, 0)) for a in ("x", "y", "width", "height"))
                    except ValueError:
                        continue
                    if r[2] > 0 and r[3] > 0:
                        marks.append(r)
            elif c.get("edge") == "1":
                def pt(name):
                    q = g.find(f"./mxPoint[@as='{name}']")
                    try:
                        return (float(q.get("x", 0)), float(q.get("y", 0))) if q is not None else None
                    except ValueError:
                        return None
                try:
                    way = [(float(q.get("x", 0)), float(q.get("y", 0))) for q in g.findall("./Array[@as='points']/mxPoint")]
                except ValueError:
                    way = []
                paths.append((c.get("source") or "", c.get("target") or "", pt("sourcePoint"), pt("targetPoint"), way))
        self.prev_marks[page_id] = marks
        self.prev_paths[page_id] = paths

    def _polylines(self, page_id: str) -> list:
        """The edges of the previous drawing of this page as polylines, their ends where their cells are now."""
        if page_id not in self._paths_now:
            out = []
            for src, tgt, sp, tp, way in self.prev_paths.get(page_id, []):
                a = (self._abs(page_id, src) if src else None) or sp
                b = (self._abs(page_id, tgt) if tgt else None) or tp
                poly = ([a] if a else []) + way + ([b] if b else [])
                if len(poly) >= 2:
                    out.append(poly)
            self._paths_now[page_id] = out
        return self._paths_now[page_id]

    def _on_marks(self, page_id: str, rect: tuple) -> bool:
        """A text or a line of the previous drawing under rect (grown by MARK_GAP)."""
        g = (rect[0] - MARK_GAP, rect[1] - MARK_GAP, rect[2] + 2 * MARK_GAP, rect[3] + 2 * MARK_GAP)
        if any(_rect_overlap(g, r) for r in self.prev_marks.get(page_id, [])):
            return True
        return any(_seg_hits(poly[i], poly[i + 1], g) for poly in self._polylines(page_id) for i in range(len(poly) - 1))

    def _try_places(self, fn, *args):
        """0.16.53: a rule tried first on places free of symbols, texts and lines; when none is, again on places free of symbols only
        (the rule before 0.16.53: a text or a line under a new object is better than the parking)."""
        self._marks_on = True
        xy = fn(*args)
        if xy is None:
            self._marks_on = False
            try:
                xy = fn(*args)
            finally:
                self._marks_on = True
        return xy

    # ------------------------------------------------------------------ the parking area
    def _park_rect(self, page_id: str) -> tuple:
        """(x, y, w, h) px: a column at the right of the drawing area, above the title block."""
        x1, y1, x2, _y2, res = self._area(page_id)
        k = self.k
        top = y1 * k + 30 + (40 if self.page_fmt.get(page_id, ("", False))[1] else 0)
        w = PARK_W_MM * k
        x = x2 * k - 20 - w
        return (x, top, w, max(res[1] * k - 10 - top, 120.0))

    def _in_parking(self, page_id: str, rect: tuple) -> bool:
        """In the column of the parking, or in its columns to the right of the frame (0.15.100: out of the drawing area)."""
        px, py, pw, ph = self._park_rect(page_id)
        cx, cy = rect[0] + rect[2] / 2, rect[1] + rect[3] / 2
        return (px <= cx <= px + pw and py <= cy <= py + ph) or (cx > px + pw + 10 and cy >= py)

    def _park_box(self, page_id: str, w: float, h: float) -> tuple:
        """0.15.100: the top left corner of a box w × h in the parking: down the column inside the frame, then in columns to the right
        of the frame (draw.io has no limit; the print of the sheet stays the frame)."""
        px, py, pw, ph = self._park_rect(page_id)
        n = self._slots.setdefault((page_id, "park"), [0.0, 0])          # [y used in the column, column]
        if n[0] and n[0] + h + 24 > ph:
            n[0], n[1] = 0.0, n[1] + 1
        x = px + n[1] * (pw + 40) + max((pw - w) / 2, 4) if w < pw else px + n[1] * (pw + 40) + 4
        y = py + 24 + n[0]
        n[0] += h + 24
        self._slots[(page_id, "park_cols")] = max(self._slots.get((page_id, "park_cols"), 1), n[1] + 1)
        return x, y

    def _park_slot(self, page_id: str, w: float, h: float) -> tuple:
        return self._park_box(page_id, w, h + 22)

    def _parking_frame(self, page) -> None:
        """The frame of the parking, on its own layer, when something is parked on this page."""
        if not self.parked.get(page.id):
            return
        x, y, w, h = self._park_rect(page.id)
        w += (self._slots.get((page.id, "park_cols"), 1) - 1) * (w + 40)      # 0.15.100: its columns out of the frame of the sheet
        txt = self._d("PARKING — new objects: drag them where they belong; their lines are drawn at the next Generate")
        obj = ET.SubElement(page.root, "object", id=f"pk:{page.id}", label=html.escape(txt), p15_type="parking")
        c = ET.SubElement(obj, "mxCell", style="rounded=0;whiteSpace=wrap;html=1;fillColor=none;dashed=1;strokeColor=#9aa7b0;fontColor=#5a6a75;"
                          "fontSize=8;verticalAlign=top;align=left;spacingLeft=4;", vertex="1", parent="parking")
        ET.SubElement(c, "mxGeometry", x=f"{x:.1f}", y=f"{y:.1f}", width=f"{w:.1f}", height=f"{h:.1f}", **{"as": "geometry"})

    # ------------------------------------------------------------------ geometry helpers
    def _occupied(self, page_id: str) -> list:
        here = list(self.page_pos.get(page_id, {}).values())
        here += [g for cid, g in self.prev.items() if self.prev_page.get(cid) == page_id and obj_of(cid) == cid and not cid.startswith("p:")]
        here.append(self._park_rect(page_id))
        return here

    def _free(self, page_id: str, rect: tuple) -> bool:
        x1, y1, x2, y2, _res = self._area(page_id)
        k = self.k
        if rect[0] < x1 * k + 10 or rect[1] < y1 * k + 10 or rect[0] + rect[2] > x2 * k - 10 or rect[1] + rect[3] > y2 * k - 10:
            return False
        grown = (rect[0] - MARGIN, rect[1] - MARGIN, rect[2] + 2 * MARGIN, rect[3] + 2 * MARGIN)
        if any(_rect_overlap(grown, r) for r in self._occupied(page_id)):
            return False
        return not (self._marks_on and self._on_marks(page_id, rect))

    def _rect_of(self, page_id: str, cell: str):
        """(x, y, w, h) of an object cell: placed this time, else from the drawing."""
        for sid, (cid, gid) in self.page_objs.get(page_id, {}).items():
            if cid == cell and sid in self.page_pos.get(page_id, {}):
                return self.page_pos[page_id][sid]
        return self.prev.get(cell)

    def _abs(self, page_id: str, cell: str):
        """The centre of a cell: an object, a tap, a terminal; a nozzle inside its symbol."""
        base = obj_of(cell)
        if base != cell:
            r, n = self._rect_of(page_id, base), self.prev.get(cell)
            if r is None:
                return None
            if n is None:
                return (r[0] + r[2] / 2, r[1] + r[3] / 2)
            return (r[0] + n[0] + n[2] / 2, r[1] + n[1] + n[3] / 2)
        r = self._rect_of(page_id, cell)
        return (r[0] + r[2] / 2, r[1] + r[3] / 2) if r else None

    def _cell_of(self, page_id: str, sid: int):
        """The cell id of an object on this page — placed already this time, or the one it had in the drawing."""
        hit = self.page_objs.get(page_id, {}).get(sid)
        if hit:
            return hit[0]
        kind = (self.page_info.get(page_id) or ("sheet",))[0]
        if kind == "typical":
            code, role = self.db.rows("SELECT e.typical_code, se.role FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id WHERE se.id = ?", (sid,))[0]
            return f"t:{code}:{role}"
        return f"o:{self.db.tag(sid)}"

    # ------------------------------------------------------------------ deferring the new objects of a _place
    def _defer(self, page, it, spec, w, h, objmap, off, move) -> bool:
        """A new object on a page drawn before: kept aside, placed by _place_new after the others of the block."""
        gid = it[0]
        cid = it[4] if len(it) > 4 else gid
        if cid != gid or page.id not in self.prev_pages or getattr(self, "_placing", False):
            return False
        if gid in self.prev and not (self._left_parked(gid, page.id) and self._laid_out(page.id)):     # 0.15.100: left in the parking: placed again
            return False
        if not self._laid_out(page.id):            # 0.15.37: nothing of the old layout is left on the page: laid out as a new page
            return False
        self.deferred.append((page, it, spec, w, h, objmap, off, move))
        return True

    def _place_new(self) -> None:
        """The objects deferred (new, or left in the parking by the last Generate), in this order (0.15.100):
        1. bodies — an object that is not in a line, not on a tap, not mounted: one left in the parking stays there; a new one with no
           line, or with more than one, or whose line does not reach a drawn end, goes to the parking with its objects (a group);
           one with a single line to a drawn nozzle is born out of that nozzle (A3);
        2. mounted objects: next to what carries them (A2), in its group when that is parked;
        3. objects in a line or on a tap: when every end of their line is drawn and out of the parking, on the line (A1 on the old route,
           else along the new one; a tap on the route of now); else in the group of the parked end.
        What finds no place goes to the parking on its own. The groups are laid out last, one under the other."""
        items, self.deferred = self.deferred, []
        if not items:
            return
        kind = {d[1][1]["id"]: self._kind_of(d[1][1]["id"]) for d in items}
        self._paths_now = {}                   # 0.16.53: the ends of the old edges where their objects are now
        self._round = set(kind)
        groups: dict = {}                      # (page id, body sid) -> [deferred]
        order: list = []                       # the group keys in the order they were made
        later: list = []                       # (deferred, how) placed after the bodies

        def park_group(d, key=None):
            key = key or (d[0].id, d[1][1]["id"])
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(d)
            self.parked.setdefault(d[0].id, set()).add(d[1][1]["id"])     # its lines wait from now on

        bodies = [d for d in items if kind[d[1][1]["id"]][0] == "body"]
        for d in bodies:
            page, it = d[0], d[1]
            sid = it[1]["id"]
            if it[0] in self.prev:                           # left in the parking by the last Generate: still there
                park_group(d)
                continue
            lines = self._lines_of(sid)
            if len(lines) >= 2:                              # 0.16.62 (#35): a tee born on a line that was drawn: on its old route
                xy = self._on_cut_line(page.id, sid, *self._wh(d))
                if xy is not None:
                    self._put_new(d, xy)
                    continue
            if len(lines) == 1 and self._end_drawn(page.id, lines[0], sid):
                xy = self._try_places(self._near_nozzle, page.id, sid, *self._wh(d))
                if xy is not None:
                    self._put_new(d, xy)
                    continue
            park_group(d)
        rest = [d for d in items if kind[d[1][1]["id"]][0] != "body"]
        rest.sort(key=lambda d: {"mounted": 0, "tap": 1, "inline": 2}[kind[d[1][1]["id"]][0]])
        for d in rest:
            page, it = d[0], d[1]
            sid = it[1]["id"]
            how, ref = kind[sid]
            w, h = self._wh(d)
            if how == "mounted":
                if (page.id, ref) in groups:
                    park_group(d, (page.id, ref))
                    continue
                xy = self._try_places(self._near_host, page.id, sid, w, h)
            else:
                ln = self._line_row(ref)
                ends = [e for e in (ln["fs"], ln["ts"]) if e] if ln else []
                parked_end = next((e for e in ends if (page.id, e) in groups or e in self.parked.get(page.id, set())), None)
                if parked_end is not None:
                    park_group(d, (page.id, parked_end) if (page.id, parked_end) in groups else None)
                    continue
                if how == "tap":
                    xy = self._try_places(self._near_host, page.id, sid, w, h)
                else:
                    xy = self._near_inline(page.id, sid, it[0], w, h) or self._along_new(page.id, sid, w, h)
            if xy is None:
                park_group(d)
                continue
            self._put_new(d, xy)
        for key in order:
            self._lay_group(key, groups[key])

    def _wh(self, d) -> tuple:
        return (d[3], d[4]) if d[2] is not None else tuple(self.sym["bubble"]["size"])

    def _put_new(self, d, xy, parked: bool = False) -> None:
        page, it, spec, w, h, objmap, off, move = d
        if spec is None:
            w, h = self.sym["bubble"]["size"]
        if parked:
            self._park(page.id, it[1]["id"], it[0], it[2])
        else:
            self.placed_near += 1
            self.parked.get(page.id, set()).discard(it[1]["id"])
        self.new_cells.add(it[0])
        if it[0] in self.prev:
            self.replaced.add(it[0])
        self._placing = True
        try:
            self._put(page, it, spec, xy[0], xy[1], w, h, objmap, off, move)
        finally:
            self._placing = False

    def _lay_group(self, key: tuple, members: list) -> None:
        """0.15.100: a group in the parking — the body first with what is mounted on it beside it, then its in-line objects and those on
        taps in rows under it, within the width of the column."""
        page_id = key[0]
        _px, _py, pw, _ph = self._park_rect(page_id)
        size = {id(d): self._wh(d) for d in members}
        first = [d for d in members if d[1][1]["id"] == key[1]]
        top = first + [d for d in members if d not in first and self._kind_of(d[1][1]["id"])[0] == "mounted"]
        below = [d for d in members if d not in top]
        rows, cur, cw = [], [], 0.0
        for d in top:
            w = size[id(d)][0]
            if cur and cw + w + 16 > pw - 8:
                rows.append(cur)
                cur, cw = [], 0.0
            cur.append(d)
            cw += w + 16
        if cur:
            rows.append(cur)
        cur, cw = [], 0.0
        for d in below:
            w = size[id(d)][0]
            if cur and cw + w + 24 > pw - 8:
                rows.append(cur)
                cur, cw = [], 0.0
            cur.append(d)
            cw += w + 24
        if cur:
            rows.append(cur)
        heights = [max(size[id(d)][1] for d in r) + 26 for r in rows]          # 26: the tag under each object
        x0, y0 = self._park_box(page_id, pw - 8, sum(heights))
        y = y0
        for r, hh in zip(rows, heights):
            x = x0
            for d in r:
                w, h = size[id(d)]
                self._put_new(d, (x, y + (hh - 26 - h) / 2), parked=True)
                x += w + (16 if r is rows[0] else 24)
            y += hh
        if key[1] in {d[1][1]["id"] for d in first} and len(members) > 1:
            self.groups_parked.append(first[0][1][2])

    # ------------------------------------------------------------------ what an object is, its lines (0.15.100)
    def _kind_of(self, sid: int) -> tuple:
        """('inline', line id) | ('tap', line id) | ('mounted', host sid) | ('body', None)."""
        r = self.db.rows("SELECT li.line_id FROM line_inline li JOIN line l ON l.id = li.line_id WHERE li.sub_equipment_id = ? AND l.status = 'active' "
                         "ORDER BY l.number LIMIT 1", (sid,))
        if r:
            return ("inline", r[0]["line_id"])
        r = self.db.rows("SELECT lt.line_id FROM line_tap lt JOIN line l ON l.id = lt.line_id WHERE lt.sub_equipment_id = ? AND l.status = 'active' LIMIT 1", (sid,))
        if r:
            return ("tap", r[0]["line_id"])
        host = self.db.scalar("SELECT mounted_on_id FROM sub_equipment WHERE id = ?", (sid,))
        if host:
            return ("mounted", host)
        return ("body", None)

    def _line_row(self, line_id: int):
        r = self.db.rows("SELECT id, number, from_sub_equipment_id AS fs, from_nozzle AS fn, to_sub_equipment_id AS ts, to_nozzle AS tn "
                         "FROM line WHERE id = ?", (line_id,))
        return r[0] if r else None

    def _lines_of(self, sid: int) -> list:
        return self.db.rows("SELECT id, number, from_sub_equipment_id AS fs, from_nozzle AS fn, to_sub_equipment_id AS ts, to_nozzle AS tn FROM line "
                            "WHERE status = 'active' AND (from_sub_equipment_id = ? OR to_sub_equipment_id = ?) ORDER BY number", (sid, sid))

    def _end_drawn(self, page_id: str, ln: dict, me: int) -> bool:
        """The other end of a line of `me` is a nozzle of an object already drawn on this page and not in the parking (a terminal, an
        open end, an object of another page are not a place to be born at)."""
        other = ln["ts"] if ln["fs"] == me else ln["fs"]
        if not other or other in self.parked.get(page_id, set()):
            return False
        cell = self._cell_of(page_id, other)
        return self._rect_of(page_id, cell) is not None and other not in getattr(self, "_round", set())

    def _along_new(self, page_id: str, sid: int, w: float, h: float):
        """0.15.100: an in-line object whose line was never drawn (it waited in the parking): along the straight way between what comes
        before and after it on the line, at its turn among the in-line objects; from the known end, to the right, when the other end
        is not drawn yet (a terminal, an off-page connector)."""
        nb = self._neighbours(page_id, sid)
        if not nb:
            return None
        a, b, ln = nb
        inline = [x["sub_equipment_id"] for x in self.db.rows("SELECT sub_equipment_id FROM line_inline WHERE line_id = ? ORDER BY sort", (ln["id"],))]
        pa = self._end_point(page_id, ln, "from")
        pb = self._end_point(page_id, ln, "to")
        if pa is None and pb is None:
            return None
        n, k = len(inline), inline.index(sid) + 1
        # 0.16.47 (issue #3, I-051): its place, else a little before or after it along the same way; on a symbol everywhere: none
        for shift in (0.0, -0.15, 0.15, -0.3, 0.3):
            if pa is not None and pb is not None:
                dx, dy = pb[0] - pa[0], pb[1] - pa[1]
                f = min(0.95, max(0.05, k / (n + 1) + shift / (n + 1)))
                if abs(dx) >= abs(dy):
                    cx, cy = pa[0] + dx * f, pa[1]
                else:
                    cx, cy = pa[0], pa[1] + dy * f
            elif pa is not None:
                cx, cy = pa[0] + (k + shift * 2) * (w + 50), pa[1]
            else:
                cx, cy = pb[0] - (n + 1 - k - shift * 2) * (w + 50), pb[1]
            if self._clear(page_id, (cx - w / 2, cy - h / 2, w, h)):
                return (cx - w / 2, cy - h / 2)
        return None

    def _end_point(self, page_id: str, ln: dict, side: str):
        """The point of a line end on this page: the nozzle of a drawn object, or a terminal drawn before."""
        s_, noz = (ln["fs"], ln["fn"]) if side == "from" else (ln["ts"], ln["tn"])
        if not s_:
            return None
        cell = self._cell_of(page_id, s_)
        if self._rect_of(page_id, cell) is None:
            return None
        return self._abs(page_id, f"{cell}:{noz}" if noz else cell)

    def _park(self, page_id: str, sid: int, gid: str, label: str) -> None:
        self.parked.setdefault(page_id, set()).add(sid)
        self.park_cells.add(gid)
        self.park_label[gid] = label
        if gid.startswith("t:"):
            self.typ_parked.add(gid)
        if label not in self.parked_tags:
            self.parked_tags.append(label)

    def _unpark(self, page, sid: int) -> bool:
        """0.15.120 (point 80.2): an object the program parked and then put in its place in the same Generate (a motor or a VSD moved
        next to what it drives by _align_drives) is no longer in the parking — no p15_parked, not in the summary nor in the Check, its
        links drawn; the frame of the parking goes when nothing else is parked on the page."""
        cid, gid = self.page_objs.get(page.id, {}).get(sid, (None, None))
        if gid is None or gid not in self.park_cells:
            return False
        self.park_cells.discard(gid)
        self.typ_parked.discard(gid)
        self.parked.get(page.id, set()).discard(sid)
        label = self.park_label.pop(gid, None)
        if label is not None and label in self.parked_tags and label not in self.park_label.values():
            self.parked_tags.remove(label)
        el = page.root.find(f"./object[@id='{cid}']")
        if el is not None and "p15_parked" in el.attrib:
            del el.attrib["p15_parked"]
        self.placed_near += 1
        return True

    def _check_parked(self, page_id: str, sid: int, gid: str, cid: str, rect: tuple, label: str) -> None:
        """An object that has its place: parked when it is in the parking area (left there), or its TYP object is."""
        if cid != gid:
            if gid in self.typ_parked:
                self.parked.setdefault(page_id, set()).add(sid)
            return
        if gid in self.new_cells or gid in self.relaid:
            return
        if gid in self.prev_parked and self._in_parking(page_id, rect):        # put there by the program and left there
            self._park(page_id, sid, gid, label)

    # ------------------------------------------------------------------ A1: in a line that is drawn
    def _neighbours(self, page_id: str, sid: int):
        """The cells before and after an in-line object along its line (an in-line object, a tap, the end), and the line."""
        r = self.db.rows("SELECT l.id, l.number, l.typical_code, l.from_sub_equipment_id AS fs, l.from_nozzle AS fn, l.to_sub_equipment_id AS ts, "
                         "l.to_nozzle AS tn, l.from_terminal_id AS ft, l.to_terminal_id AS tt FROM line_inline li JOIN line l ON l.id = li.line_id "
                         "WHERE li.sub_equipment_id = ? AND l.status = 'active' ORDER BY l.number LIMIT 1", (sid,))
        if not r:
            return None
        ln = r[0]
        typ = (self.page_info.get(page_id) or ("sheet",))[0] == "typical"
        inline = [x["sub_equipment_id"] for x in self.db.rows("SELECT sub_equipment_id FROM line_inline WHERE line_id = ? ORDER BY sort", (ln["id"],))]
        taps = self.db.rows("SELECT name, after_sub_equipment_id AS after FROM line_tap WHERE line_id = ? ORDER BY sort, name", (ln["id"],))
        seq = [("tap", t["name"]) for t in taps if t["after"] is None]
        for x in inline:
            seq.append(("obj", x))
            seq += [("tap", t["name"]) for t in taps if t["after"] == x]
        k = seq.index(("obj", sid))
        num4 = f"{ln['number']:04d}"

        def cell(e, side):
            if e is None:
                s_, n_, term = (ln["fs"], ln["fn"], ln["ft"]) if side == "from" else (ln["ts"], ln["tn"], ln["tt"])
                if s_:
                    return self._cell_of(page_id, s_)
                if term:
                    code = self.db.scalar("SELECT code FROM terminal WHERE id = ?", (term,))
                    return f"b:{page_id}:{code}"
                return None if typ else f"x:{num4}:{side}"
            if e[0] == "tap":
                return None if typ else f"p:{num4}:{e[1]}"          # the taps of a TYP page are named after their ends: not followed
            return self._cell_of(page_id, e[1])
        a = cell(seq[k - 1] if k > 0 else None, "from")
        b = cell(seq[k + 1] if k + 1 < len(seq) else None, "to")
        return a, b, ln

    def _near_inline(self, page_id: str, sid: int, gid: str, w: float, h: float):
        nb = self._neighbours(page_id, sid)
        if not nb or not nb[0] or not nb[1]:
            return None
        a, b, _ln = nb
        return self._on_old_route(page_id, sid, a, b, w, h)

    def _line_cells(self, page_id: str, line_id: int) -> list:
        """0.16.62 (#35): the cells along a line, from its start to its end — the start, its in-line objects and taps in their order, the
        end (None where a piece is not followed: an open end, a tap of a TYP page)."""
        r = self.db.rows("SELECT id, number, from_sub_equipment_id AS fs, to_sub_equipment_id AS ts, from_terminal_id AS ft, to_terminal_id AS tt "
                         "FROM line WHERE id = ?", (line_id,))
        if not r:
            return []
        ln = r[0]
        typ = (self.page_info.get(page_id) or ("sheet",))[0] == "typical"
        num4 = f"{ln['number']:04d}"
        inline = [x["sub_equipment_id"] for x in self.db.rows("SELECT sub_equipment_id FROM line_inline WHERE line_id = ? ORDER BY sort", (ln["id"],))]
        taps = self.db.rows("SELECT name, after_sub_equipment_id AS after FROM line_tap WHERE line_id = ? ORDER BY sort, name", (ln["id"],))
        seq = [("tap", t["name"]) for t in taps if t["after"] is None]
        for x in inline:
            seq.append(("obj", x))
            seq += [("tap", t["name"]) for t in taps if t["after"] == x]

        def end(side):
            s_, term = (ln["fs"], ln["ft"]) if side == "from" else (ln["ts"], ln["tt"])
            if s_:
                return self._cell_of(page_id, s_)
            if term:
                return f"b:{page_id}:{self.db.scalar('SELECT code FROM terminal WHERE id = ?', (term,))}"
            return None if typ else f"x:{num4}:{side}"
        mid = [(None if typ else f"p:{num4}:{e[1]}") if e[0] == "tap" else self._cell_of(page_id, e[1]) for e in seq]
        return [end("from")] + mid + [end("to")]

    def _on_cut_line(self, page_id: str, sid: int, w: float, h: float):
        """0.16.62 (#35): a new tee whose run (N1 in, N2 out) sits on two pieces of a line that was drawn as one: on the route of the old
        line, between its neighbours, as an in-line object (A1); the waypoints of the old line are shared between the two pieces."""
        lines = self._lines_of(sid)
        x = next((ln for ln in lines if ln["ts"] == sid and ln["tn"] == "N1"), None)
        y = next((ln for ln in lines if ln["fs"] == sid and ln["fn"] == "N2"), None)
        if x is None or y is None:
            return None
        cx, cy = self._line_cells(page_id, x["id"]), self._line_cells(page_id, y["id"])
        if len(cx) < 2 or len(cy) < 2 or not cx[-2] or not cy[1]:
            return None
        return self._on_old_route(page_id, sid, cx[-2], cy[1], w, h)

    def _on_old_route(self, page_id: str, sid: int, a: str, b: str, w: float, h: float):
        """On the route the drawing had from cell a to cell b (A1), at the middle of a straight stretch where nothing is drawn."""
        old = next(((eid, ends) for eid, ends in self.prev_line_edges.get(page_id, {}).items() if obj_of(ends[0]) == a and obj_of(ends[1]) == b), None)
        if old is None or old[0] not in self.prev_edges:
            return None
        eid, (src, dst) = old
        g = self.prev_edges[eid]
        pa, pb = self._abs(page_id, src), self._abs(page_id, dst)
        if pa is None or pb is None:
            return None
        wps = [(float(p.get("x", 0)), float(p.get("y", 0))) for p in g.findall("./Array[@as='points']/mxPoint")]
        poly = [pa] + wps + [pb]
        best, i_best = -1.0, 0
        for i in range(len(poly) - 1):
            d = abs(poly[i + 1][0] - poly[i][0]) + abs(poly[i + 1][1] - poly[i][1])
            if d > best:
                best, i_best = d, i
        if best < max(w, h) + 20:                        # no room on the line for it
            return None
        # 0.16.47 (issue #3, I-051): the middle of the longest stretch, unless something is drawn there — then other places along the
        # stretches of the route, the longest first; none free: no place here (the next rule, or the parking)
        order = sorted(range(len(poly) - 1), key=lambda i: -(abs(poly[i + 1][0] - poly[i][0]) + abs(poly[i + 1][1] - poly[i][1])))
        for i in order:
            d = abs(poly[i + 1][0] - poly[i][0]) + abs(poly[i + 1][1] - poly[i][1])
            if d < max(w, h) + 20:
                break
            for f in (0.5, 0.35, 0.65, 0.2, 0.8):
                mx, my = poly[i][0] + (poly[i + 1][0] - poly[i][0]) * f, poly[i][1] + (poly[i + 1][1] - poly[i][1]) * f
                if not self._clear(page_id, (mx - w / 2, my - h / 2, w, h)):
                    continue
                me = self._cell_of(page_id, sid)
                self.split_plan[(page_id, a, me)] = wps[:i]
                self.split_plan[(page_id, me, b)] = wps[i:]
                return (mx - w / 2, my - h / 2)
        return None

    def _clear(self, page_id: str, rect: tuple) -> bool:
        """0.16.47 (issue #3): on no symbol already drawn (a line under an in-line object is where it belongs; the margin of _free is
        not asked: a valve may sit close to its neighbours on the line)."""
        return not any(_rect_overlap(rect, r) for r in self._occupied(page_id))

    # ------------------------------------------------------------------ A2: mounted
    def _near_host(self, page_id: str, sid: int, w: float, h: float):
        r = self.db.rows("SELECT mounted_on_id AS host, mounted_on_nozzle AS noz FROM sub_equipment WHERE id = ?", (sid,))
        rect = None
        if r and r[0]["host"]:
            if r[0]["host"] in self.parked.get(page_id, set()):
                return None
            hcell = self._cell_of(page_id, r[0]["host"])
            rect = self._rect_of(page_id, hcell)
            beside = self._beside_nozzle(page_id, hcell, rect, r[0]["noz"], w, h) if rect is not None and r[0]["noz"] else None
            if beside is not None:                     # 0.16.47 (issue #3, I-051): next to its nozzle, on the side the nozzle faces
                return beside
        else:
            t = self.db.rows("SELECT l.id, l.number, lt.name FROM line_tap lt JOIN line l ON l.id = lt.line_id WHERE lt.sub_equipment_id = ? AND l.status = 'active'", (sid,))
            if t and (self.page_info.get(page_id) or ("sheet",))[0] != "typical":
                rect = self._tap_prev(page_id, f"p:{t[0]['number']:04d}:{t[0]['name']}")
                if rect is not None and self._in_parking(page_id, rect):     # 0.15.100: a tap drawn in the parking (before 0.15.100): placed again
                    rect = None
                if rect is None:                           # 0.15.49: a new tap — on the route of the line where it sits, the object above it
                    pt = self._tap_point(page_id, t[0]["id"], t[0]["name"])
                    if pt is not None:
                        for dx in (0, 1, -1, 2, -2):
                            x, y = pt[0] - w / 2 + dx * (w + 20), pt[1] - h - 40
                            if self._free(page_id, (x, y, w, h)):
                                return (x, y)
        if rect is None:
            return None
        cx, cy = rect[0] + rect[2] / 2, rect[1] + rect[3] / 2
        for dist in (40, 80, 130):
            for dx, dy in ((0, -1), (1, 0), (-1, 0), (0, 1), (1, -1), (-1, -1)):
                x = cx + dx * (rect[2] / 2 + dist + w / 2) - w / 2
                y = cy + dy * (rect[3] / 2 + dist + h / 2) - h / 2
                if self._free(page_id, (x, y, w, h)):
                    return (x, y)
        return None

    def _beside_nozzle(self, page_id: str, hcell: str, rect: tuple, noz: str, w: float, h: float):
        """0.16.47 (issue #3, I-051): a place for an object mounted on a nozzle — out from the side of its host the nozzle is on, a little
        away, then along that side; None when the nozzle is not drawn or nothing there is free."""
        n = self.prev.get(f"{hcell}:{noz}")
        if n is None or rect is None:
            return None
        nx, ny = rect[0] + n[0] + n[2] / 2, rect[1] + n[1] + n[3] / 2
        fx, fy = (nx - rect[0]) / max(rect[2], 1), (ny - rect[1]) / max(rect[3], 1)
        side = min((("left", fx), ("right", 1 - fx), ("top", fy), ("bottom", 1 - fy)), key=lambda t: t[1])[0]
        dx, dy = {"left": (-1, 0), "right": (1, 0), "top": (0, -1), "bottom": (0, 1)}[side]
        for dist in (30, 60, 100):
            for slide in (0, 1, -1, 2, -2):
                x = nx + dx * (dist + w / 2) - w / 2 + (0 if dx else slide * (w + 16))
                y = ny + dy * (dist + h / 2) - h / 2 + (0 if dy else slide * (h + 16))
                if self._free(page_id, (x, y, w, h)):
                    return (x, y)
        return None

    def _tap_point(self, page_id: str, line_id: int, name: str):
        """0.15.49: the middle of the longest straight stretch of the route, in the previous drawing, between the elements a new tap
        sits between (as for an in-line object, A1); None when that piece was not drawn."""
        ln = self.db.rows("SELECT number, from_sub_equipment_id AS fs, from_nozzle AS fn, to_sub_equipment_id AS ts, to_nozzle AS tn FROM line WHERE id = ?", (line_id,))
        if not ln:
            return None
        ln = ln[0]
        inline = [x["sub_equipment_id"] for x in self.db.rows("SELECT sub_equipment_id FROM line_inline WHERE line_id = ? ORDER BY sort", (line_id,))]
        taps = self.db.rows("SELECT name, after_sub_equipment_id AS after FROM line_tap WHERE line_id = ? ORDER BY sort, name", (line_id,))
        seq = [("tap", t["name"]) for t in taps if t["after"] is None]
        for x in inline:
            seq.append(("obj", x))
            seq += [("tap", t["name"]) for t in taps if t["after"] == x]
        if ("tap", name) not in seq:
            return None
        k = seq.index(("tap", name))
        num4 = f"{ln['number']:04d}"

        def cell(e, side):
            if e is None:
                s_ = ln["fs"] if side == "from" else ln["ts"]
                return self._cell_of(page_id, s_) if s_ else None
            return f"p:{num4}:{e[1]}" if e[0] == "tap" else self._cell_of(page_id, e[1])
        before = next((seq[i] for i in range(k - 1, -1, -1) if seq[i][0] == "obj" or f"p:{num4}:{seq[i][1]}" in self.prev), None)
        after = next((seq[i] for i in range(k + 1, len(seq)) if seq[i][0] == "obj" or f"p:{num4}:{seq[i][1]}" in self.prev), None)
        a, b = cell(before, "from"), cell(after, "to")
        old = next(((eid, ends) for eid, ends in self.prev_line_edges.get(page_id, {}).items() if obj_of(ends[0]) == a and obj_of(ends[1]) == b), None)
        if old is None or old[0] not in self.prev_edges:
            # 0.15.100: that piece was never drawn (its line waited in the parking): the middle of the way between the two
            pa, pb = (self._abs(page_id, a) if a else None), (self._abs(page_id, b) if b else None)
            if pa is None or pb is None:
                return None
            return ((pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2)
        g = self.prev_edges[old[0]]
        pa, pb = self._abs(page_id, old[1][0]), self._abs(page_id, old[1][1])
        if pa is None or pb is None:
            return None
        poly = [pa] + [(float(q.get("x", 0)), float(q.get("y", 0))) for q in g.findall("./Array[@as='points']/mxPoint")] + [pb]
        i_best = max(range(len(poly) - 1), key=lambda i: abs(poly[i + 1][0] - poly[i][0]) + abs(poly[i + 1][1] - poly[i][1]))
        return ((poly[i_best][0] + poly[i_best + 1][0]) / 2, (poly[i_best][1] + poly[i_best + 1][1]) / 2)

    # ------------------------------------------------------------------ A3: at the end of a line whose other end is drawn
    def _near_nozzle(self, page_id: str, sid: int, w: float, h: float):
        for l in self.db.rows("SELECT from_sub_equipment_id AS fs, from_nozzle AS fn, to_sub_equipment_id AS ts, to_nozzle AS tn FROM line "
                              "WHERE status = 'active' AND (from_sub_equipment_id = ? OR to_sub_equipment_id = ?) ORDER BY number", (sid, sid)):
            other, noz = (l["ts"], l["tn"]) if l["fs"] == sid else (l["fs"], l["fn"])
            if not other or other in self.parked.get(page_id, set()):
                continue
            ocell = self._cell_of(page_id, other)
            rect = self._rect_of(page_id, ocell)
            n = self.prev.get(f"{ocell}:{noz}") if noz else None
            if rect is None or n is None:
                continue
            nx, ny = rect[0] + n[0] + n[2] / 2, rect[1] + n[1] + n[3] / 2
            fx, fy = (nx - rect[0]) / max(rect[2], 1), (ny - rect[1]) / max(rect[3], 1)
            sides = sorted((("left", fx), ("right", 1 - fx), ("top", fy), ("bottom", 1 - fy)), key=lambda s: s[1])   # the side it faces first
            for side, _d in sides:
                dx, dy = {"left": (-1, 0), "right": (1, 0), "top": (0, -1), "bottom": (0, 1)}[side]
                # from the nozzle when it faces that side, else from the edge of its object on that side
                bx = nx if side == sides[0][0] else (rect[0] if dx < 0 else rect[0] + rect[2] if dx > 0 else nx)
                by = ny if side == sides[0][0] else (rect[1] if dy < 0 else rect[1] + rect[3] if dy > 0 else ny)
                for dist in (60, 110, 170):
                    for slide in (0, 1, -1, 2, -2):
                        x = bx + dx * (dist + w / 2) - w / 2 + (0 if dx else slide * (w + 20))
                        y = by + dy * (dist + h / 2) - h / 2 + (0 if dy else slide * (h + 20))
                        if self._free(page_id, (x, y, w, h)):
                            return (x, y)
        return None

    # ------------------------------------------------------------------ the lines
    def _parked_line(self, page_id: str, l: dict) -> bool:
        """A line with an end or an in-line object in the parking is not drawn on this page."""
        here = self.parked.get(page_id)
        waits = bool(here) and any(s in here for s in [l["from_sid"], l["to_sid"]] + list(l["inline"]) if s)
        if waits and l.get("number4") and l["number4"] not in self.lines_waiting:       # 0.15.100: named in the summary and by the Check
            self.lines_waiting.append(l["number4"])
        return waits

    def _tap_waits(self, page_id: str, tp: dict, num4: str) -> bool:
        """0.15.100: a tap whose object is in the parking is not drawn (the line keeps its route) — unless it was drawn before in a
        place of the drawing that is not the parking."""
        if not tp.get("sid") or tp["sid"] not in self.parked.get(page_id, set()):
            return False
        g = self._tap_prev(page_id, f"p:{num4}:{tp.get('name')}")
        return g is None or self._in_parking(page_id, g)

    def _route_plan(self, cell, page_id: str, eid: str, gkey: str, scid: str, dcid: str, keys: tuple | None = None, instance: bool = False) -> bool:
        """The geometry of a piece of line when a new object changed it: the half of the old route cut by the object (A1); the
        piece of the drawing that joined the same two cells under another id (the pieces of a line are numbered along it, a new
        object shifts the numbers after it); a piece that reaches a new object and has no such route: no waypoints."""
        plan = self.split_plan.get((page_id, obj_of(scid), obj_of(dcid)))
        if plan is not None:
            g = ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})
            if plan:
                arr = ET.SubElement(g, "Array", **{"as": "points"})
                for x, y in plan:
                    ET.SubElement(arr, "mxPoint", x=f"{x:.1f}", y=f"{y:.1f}")
            return True
        if keys and self._relayout_route(cell, keys[0], keys[1], instance):       # 0.15.48 (point 49a): the order along the line changed
            return True
        if gkey != eid:
            return False
        if self._rl_end_changed(page_id, eid, scid, dcid):                        # 0.15.49 (point 49b): an end of the line reconnected
            ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})
            return True
        edges = self.prev_line_edges.get(page_id, {})
        if edges.get(eid) == (scid, dcid):
            return False                                  # the same piece as before: as usual
        same = next((k for k, ends in edges.items() if ends == (scid, dcid) and k != eid and k in self.prev_edges), None)
        if same is not None:
            cell.append(copy.deepcopy(self.prev_edges[same]))
            return True
        if obj_of(scid) in self.new_cells or obj_of(dcid) in self.new_cells:
            ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})
            return True
        return False
