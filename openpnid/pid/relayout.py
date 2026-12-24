"""0.15.48 (point 49a of the list) — the order along a line changed in the model, and the drawing follows it without a zig-zag.

Before, the Generate kept every symbol where it was drawn and joined them in the new order: an object moved one place up with ↑
was joined first, then the line came back to the one it had passed — a zig-zag. Now the Generate compares, line by line and page
by page, the order DRAWN (the pieces of the line in the previous drawing) with the order of the MODEL, and adjusts the drawing:

    swap      two objects of the line exchanged places (neighbours or not, taps and other objects staying): they exchange their
              centres, each keeps its size and flip; the pieces of the line keep their routes (the piece that now joins the same
              places takes the waypoints of the piece that joined them);
    replace   any other change: the objects that left their place (the fewest; a tap never moves — rule of 0.15.23) forget their
              geometry and are born again as new objects (rules A1–A3 of newplace.py: on the line, between their new neighbours);
    reroute   the pieces whose two ends were not neighbours before lose their waypoints; all the others keep theirs.

Nothing is written for this between two Generates: the comparison is made at the Generate, from the drawing and the model as they
are — several clicks (↑ ↑ ↑), clicks that cancel out (↑ then ↓), an order changed by an AI, by hand in the file or by an older
program all give the same drawing. The model never writes into the .drawio. The instances follow their TYP page as always.
Mixed into PIDRenderer.
"""
from __future__ import annotations

from .newplace import obj_of


def _lis_keep(old_pos: list, weight: list) -> set:
    """Indexes of the heaviest increasing subsequence of `old_pos` (positions in the old order, listed in the new order)."""
    n = len(old_pos)
    best = [weight[i] for i in range(n)]
    prev = [-1] * n
    for i in range(n):
        for j in range(i):
            if old_pos[j] < old_pos[i] and best[j] + weight[i] > best[i]:
                best[i], prev[i] = best[j] + weight[i], j
    if not n:
        return set()
    i = max(range(n), key=lambda k: (best[k], -k))
    keep = set()
    while i >= 0:
        keep.add(i)
        i = prev[i]
    return keep


class Relayout:
    """Mixin of PIDRenderer. State: swap_route, reroute_pairs, relayouts (set in _init_relayout)."""

    def _init_relayout(self):
        self.swap_route = {}       # (object before, object after) -> id of the piece of the previous drawing whose route it takes
        self.reroute_pairs = set()  # (object before, object after): a new piece of a line, drawn without waypoints
        self.relayouts = []        # what was adjusted, for the summary of the Generate
        self.prev_mount_target = {}  # 0.15.49: cell of a mounted object -> the cell its mount link ended at in the previous drawing
        self._rl_lines = {}        # 0.15.49: (page id, line key) -> (old inner keys, new inner keys) of the lines drawn before
        self.rl_inner_old = {}     # 0.15.49: (page id, object cell) -> the line it was drawn in

    def _rl_cell(self, page_id: str, sid: int) -> str | None:
        if page_id.startswith("typ-"):
            r = self.db.rows("SELECT e.typical_code, se.role FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id WHERE se.id = ?", (sid,))
            return f"t:{r[0]['typical_code']}:{r[0]['role']}" if r and r[0]["role"] else None
        tag = self.db.tag(sid)
        return f"o:{tag}" if tag else None

    def _rl_inner(self, node: str) -> bool:
        """A node that is inside a line: a tap, or an in-line object (it never ends a line)."""
        if node.startswith("p:"):
            return True
        inline = set(self.db.catalog.get("inline_classes", []))
        if node.startswith("o:"):
            cls = self.db.scalar("SELECT se.class_code FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE t.tag15p = ?", (node[2:],))
        elif node.startswith("t:"):
            parts = node.split(":")
            cls = self.db.scalar("SELECT se.class_code FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id WHERE e.typical_code = ? "
                                 "AND se.role = ? LIMIT 1", (parts[1], parts[2])) if len(parts) >= 3 else None
        else:
            return False
        return cls in inline

    @staticmethod
    def _rl_key(node: str) -> str:
        """A tap by its name (the id of a tap of a TYP page carries the ends of its piece), anything else by its cell."""
        return "tap:" + node.rsplit(":", 1)[1] if node.startswith("p:") else node

    def _rl_end(self, page_id: str, l: dict, side: str) -> str | None:
        """The cell an end of the line is drawn at on the page (a nozzle, a port of the TYP page), None for anything else."""
        sid, noz = l[f"{side}_sid"], l.get(f"{side}_nozzle")
        if sid:
            c = self._rl_cell(page_id, sid)
            return f"{c}:{noz}" if c and noz else c
        if l.get(f"{side}_port") and page_id.startswith("typ-"):
            return f"t:{l['typical']}:port:{l[f'{side}_port']}"
        return None

    def _rl_old_chain(self, page_id: str, l: dict) -> list | None:
        """The nodes of the line as drawn on the page (end, inner nodes…, end) — its own pieces of the previous drawing: on a sheet the
        pieces named after its number, on a TYP page those that leave its 'from' end and go on through in-line objects and taps.
        None when the line was not drawn there."""
        edges = self.prev_line_edges.get(page_id, {})
        if not l["typical"]:
            mine = {eid: e for eid, e in edges.items() if eid.startswith(f"l:{l['number4']}:")}
            if not mine:
                return None
            targets = {t for _s, t in mine.values()}
            start = next((s for s, _t in mine.values() if s not in targets), None)
            succ = {}
            for s_, t_ in mine.values():
                succ.setdefault(obj_of(s_), []).append(t_)
                succ.setdefault(s_, []).append(t_)
        else:
            start = self._rl_end(page_id, l, "from")
            mine = {eid: e for eid, e in edges.items() if eid.startswith(f"l:t:{l['typical']}:")}
            succ = {}
            for s_, t_ in mine.values():
                succ.setdefault(s_, []).append(t_)
                if self._rl_inner(obj_of(s_)):
                    succ.setdefault(obj_of(s_), []).append(t_)
        if start is None or start not in succ:
            return None
        chain, seen, cur = [obj_of(start)], set(), start
        while True:
            nxt = succ.get(cur) or []
            if len(nxt) != 1:
                break
            t = nxt[0]
            o = obj_of(t)
            if o in seen:
                break
            seen.add(o)
            chain.append(o)
            if not self._rl_inner(o):
                break
            cur = o
        return chain if len(chain) >= 2 else None

    def _relayout_plan(self, rows: list) -> None:
        """For every line drawn before, on every page where it was: the order drawn against the order of the model (see above)."""
        for l in rows:
            if l["typical"]:
                first = self.db.scalar("SELECT id FROM equipment WHERE typical_code = ? AND status = 'active' ORDER BY n LIMIT 1", (l["typical"],))
                owners = {self.db.scalar("SELECT equipment_id FROM sub_equipment WHERE id = ?", (sid,)) for sid in (l["from_sid"], l["to_sid"]) if sid}
                owners |= {eid for eid in (l["from_eid"], l["to_eid"]) if eid}
                if not first or owners != {first}:
                    continue                                       # an instance: it follows its TYP page
                pages = {self._typ_end_page(l, "from"), self._typ_end_page(l, "to")} - {None}
            else:
                pages = {self._end_page(l, "from"), self._end_page(l, "to")} - {None}
            for page_id in pages:
                if page_id in self.prev_line_edges:
                    try:
                        self._relayout_line(page_id, l)
                    except Exception:      # noqa: BLE001 — a drawing in a shape not understood: the line is drawn as before
                        continue
        try:
            self._relayout_transfers()
            self._relayout_mounts()
        except Exception:          # noqa: BLE001 — the drawing as before
            pass

    def _relayout_transfers(self) -> None:
        """0.15.49 (point 49b, inline_transfer): an in-line object drawn in one line and now in another one on the same page is born
        again on its new line (A1, between its new neighbours); on both lines the pieces whose ends were not neighbours are rerouted."""
        where_old = {}
        for (page_id, key), (old, _new, _pairs, _name) in self._rl_lines.items():
            for k in old:
                if not k.startswith("tap:"):
                    where_old[(page_id, k)] = key
        for (page_id, key), (old, new, pairs, name) in self._rl_lines.items():
            came = [k for k in new if not k.startswith("tap:") and k not in old and where_old.get((page_id, k)) not in (None, key)]
            left = [k for k in old if not k.startswith("tap:") and k not in new and any(k in n for (pg, _k2), (_o, n, _p, _nm) in self._rl_lines.items() if pg == page_id)]
            if not came and not left:
                continue
            for k in came:
                self.prev.pop(k, None)
                self.relayouts.append(self._d("line {line}: {item} came from another line: placed again on it").format(line=name, item=self._rl_label(k)))
            for a, b in pairs:
                self.reroute_pairs.add((a, b))

    def _relayout_mounts(self) -> None:
        """0.15.49 (point 49b, mount_move): a mounted object whose link ended elsewhere in the previous drawing (another nozzle, another
        object, a tap of a line) is born again next to what carries it now (A2); its link is drawn again."""
        for cell, old in self.prev_mount_target.items():
            if not cell.startswith("o:"):
                continue
            r = self.db.rows("SELECT se.id, se.mounted_on_id AS host, se.mounted_on_nozzle AS noz FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                             "WHERE t.tag15p = ? AND se.status = 'active'", (cell[2:],))
            if not r:
                continue
            now = None
            if r[0]["host"]:
                now = f"o:{self.db.tag(r[0]['host'])}" + (f":{r[0]['noz']}" if r[0]["noz"] else "")
            else:
                t = self.db.rows("SELECT l.number, lt.name FROM line_tap lt JOIN line l ON l.id = lt.line_id WHERE lt.sub_equipment_id = ? AND l.status = 'active'", (r[0]["id"],))
                if t:
                    now = f"p:{t[0]['number']:04d}:{t[0]['name']}"
            if now is None or now == old or (obj_of(old) == obj_of(now) and old == obj_of(old)):
                continue                                   # unchanged (a host drawn without its nozzle: the object itself)
            self.prev.pop(cell, None)
            self.prev_edges.pop(f"m:{cell}", None)
            self.relayouts.append(self._d("{item} is mounted elsewhere now: placed again next to what carries it").format(item=cell[2:]))

    def _relayout_line(self, page_id: str, l: dict) -> None:
        taps_after = {}
        for t in l.get("taps", []):
            if not self._tap_here(page_id, l, t, bool(l["typical"])):      # 0.16.8: drawn on the other page of the line
                continue
            taps_after.setdefault(t["after"], []).append("tap:" + t["name"])
        new = list(taps_after.get(None, []))
        for sid in l["inline"]:
            c = self._rl_cell(page_id, sid)
            if c:
                new.append(c)
            new += taps_after.get(sid, [])
        old_nodes = self._rl_old_chain(page_id, l)
        if not old_nodes:
            return
        old_inner = [self._rl_key(n) for n in old_nodes[1:-1]]
        node_of0 = {self._rl_key(n): n for n in old_nodes}
        name0 = l["number4"] if not l["typical"] else f"{l['typical']} {l.get('typical_local') or ''}".strip()
        full0 = [obj_of(old_nodes[0])] + [node_of0.get(k, k) for k in old_inner] + [obj_of(old_nodes[-1])]
        seq0 = [full0[0]] + [node_of0.get(k, k) for k in new] + [full0[-1]]
        old_pairs0 = set(zip(full0, full0[1:]))
        self._rl_lines[(page_id, l["number4"] if not l["typical"] else f"{l['typical']}:{l.get('typical_local')}")] = (
            old_inner, new, [(obj_of(a), obj_of(b)) for a, b in zip(seq0, seq0[1:]) if (a, b) not in old_pairs0], name0)
        self._rl_inherit(old_inner, new, full0, seq0, name0)
        if len(new) < 2:
            return
        old_set, new_set = set(old_inner), set(new)
        old_c = [x for x in old_inner if x in new_set]
        new_c = [x for x in new if x in old_set]
        if old_c == new_c or len(old_c) != len(new_c):
            return
        node_of = {self._rl_key(n): n for n in old_nodes}
        name = l["number4"] if not l["typical"] else f"{l['typical']} {l.get('typical_local') or ''}".strip()
        diff = [i for i in range(len(new_c)) if old_c[i] != new_c[i]]
        ends = (obj_of(old_nodes[0]), obj_of(old_nodes[-1]))
        full_old = [ends[0]] + [node_of.get(x, x) for x in old_inner] + [ends[1]]
        if len(diff) == 2 and all(not new_c[i].startswith("tap:") for i in diff) and old_c[diff[0]] == new_c[diff[1]] and old_c[diff[1]] == new_c[diff[0]]:
            x, y = old_c[diff[0]], old_c[diff[1]]
            gx, gy = self.prev.get(x), self.prev.get(y)
            if gx is None or gy is None:
                return
            cx, cy = (gx[0] + gx[2] / 2, gx[1] + gx[3] / 2), (gy[0] + gy[2] / 2, gy[1] + gy[3] / 2)
            self.prev[x] = (cy[0] - gx[2] / 2, cy[1] - gx[3] / 2, gx[2], gx[3])
            self.prev[y] = (cx[0] - gy[2] / 2, cx[1] - gy[3] / 2, gy[2], gy[3])
            sigma = {x: y, y: x}
            by_pair = {(obj_of(s), obj_of(t)): eid for eid, (s, t) in self.prev_line_edges.get(page_id, {}).items()}
            full_new = [full_old[0]] + [sigma.get(n, n) for n in full_old[1:-1]] + [full_old[-1]]
            for a, b in zip(full_new, full_new[1:]):
                old_pair = (sigma.get(a, a), sigma.get(b, b))
                if old_pair in by_pair and (a, b) != old_pair:
                    self.swap_route[(a, b)] = by_pair[old_pair]
            self.relayouts.append(self._d("line {line}: {a} and {b} exchanged their places").format(line=name, a=self._rl_label(x), b=self._rl_label(y)))
            return
        pos = {k: i for i, k in enumerate(old_c)}
        keep = _lis_keep([pos[k] for k in new_c], [1000 if k.startswith("tap:") else 1 for k in new_c])
        moved = [new_c[i] for i in range(len(new_c)) if i not in keep]
        for k in moved:
            if k.startswith("tap:"):
                self.prev.pop(node_of.get(k, ""), None)
                continue
            self.prev.pop(k, None)                 # born again as a new object: A1 puts it on its line, between its new neighbours
        old_pairs = {(a, b) for a, b in zip(full_old, full_old[1:])}
        seq_new = [full_old[0]] + [node_of.get(k, k) if k.startswith("tap:") else k for k in new] + [full_old[-1]]
        for a, b in zip(seq_new, seq_new[1:]):
            if (obj_of(a), obj_of(b)) not in old_pairs:
                self.reroute_pairs.add((obj_of(a), obj_of(b)))
        self.relayouts.append(self._d("line {line}: {items} placed again on the line (the order changed), the pieces that changed rerouted")
                              .format(line=name, items=", ".join(self._rl_label(k) for k in moved)))

    def _rl_inherit(self, old_inner: list, new: list, full_old: list, full_new: list, name: str) -> None:
        """0.15.50 (point 49c, replace_item): an object new to the drawing that sits between the same two neighbours as an object
        that is gone from the line (replaced by it) takes its place: the geometry of the old one."""
        gone = [k for k in old_inner if k not in new and not k.startswith("tap:")]
        if not gone:
            return
        old_nb = {full_old[i]: (full_old[i - 1], full_old[i + 1]) for i in range(1, len(full_old) - 1)}
        for i in range(1, len(full_new) - 1):
            y = full_new[i]
            if y in self.prev or y.startswith(("tap:", "p:")) or y in old_inner:
                continue
            x = next((g for g in gone if old_nb.get(g) == (full_new[i - 1], full_new[i + 1]) and g in self.prev), None)
            if x is None:
                continue
            self.prev[y] = self.prev[x]
            if x in self.prev_scale:
                self.prev_scale[y] = self.prev_scale[x]
            if x in self.prev_flip:
                self.prev_flip[y] = self.prev_flip[x]
            gone.remove(x)
            self.relayouts.append(self._d("line {line}: {new} takes the place of {old}").format(line=name, new=self._rl_label(y), old=self._rl_label(x)))

    def _rl_label(self, node: str) -> str:
        if node.startswith("o:"):
            return node[2:]
        if node.startswith("t:"):
            return ".".join(node.split(":")[1:3])
        return node.split(":", 1)[-1]

    def _rl_end_changed(self, page_id: str, eid: str, scid: str, dcid: str) -> bool:
        """0.15.49 (point 49b, line_reconnect): the piece of a line whose end nozzle is another one than in the previous drawing (on an
        object that was drawn there): its old route led elsewhere, it is drawn again without waypoints."""
        prev = self.prev_line_edges.get(page_id, {}).get(eid)
        if not prev:
            return False
        for old, new in ((prev[0], scid), (prev[1], dcid)):
            if old != new and obj_of(new) != new and obj_of(new) in self.prev and not self._rl_inner(obj_of(new)):
                return True
        return False

    def _relayout_route(self, cell, a: str, b: str, instance: bool = False) -> bool:
        """The geometry of a piece of line the relayout decided (a, b: the objects it joins, as on the TYP page for an instance;
        an instance keeps the route of its own piece at the same place along the line, which an exchange does not change)."""
        import copy
        from xml.etree import ElementTree as ET
        old = None if instance else self.swap_route.get((a, b))
        if old is not None and old in self.prev_edges:
            cell.append(copy.deepcopy(self.prev_edges[old]))
            return True
        if (a, b) in self.reroute_pairs:
            ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})
            return True
        return False
