"""PFDRenderer — generate or update a draw.io PFD from the project database.

One block per equipment (main item: e.g. an evaporator with its feed pump), grouped in
unit containers; process streams between equipment and battery limits. No symbols (they
belong to the P&ID) and no data tables (utility consumptions go to a separate document).

Cell ids: u-<cell><unit code> (container, 0.11.9; before: u-<unit code>), e-<equipment id>, t-<terminal code>, s-<stream number>.
Same ownership as the BFD: the drawing owns the layout, the database owns the objects.
Objects not yet in the drawing get an automatic position (pfd_layout in drawio_styles.json).
An equipment always goes into the container of its database unit, at the absolute position
it has in the drawing.
"""

import html

from .bfd_drawio import BFDRenderer


class PFDRenderer(BFDRenderer):

    def build(self):
        mxfile = self._new_model()
        self.bottom = 0.0
        self._layout_and_blocks()
        self._pfd_terminals()
        self._pfd_streams()
        self._title_block()
        self._page_size(mxfile)
        return mxfile

    def _layout_and_blocks(self):
        L = self.st["pfd_layout"]
        x0, y0 = L["origin"]
        bw, bh = L["block"]
        pad, head, ugap, bgap = L["unit_padding"], L["unit_header"], L["unit_gap"], L["block_gap"]
        units = self.db.rows(
            "SELECT u.id, u.code, u.name, u.optional, c.code AS cell FROM unit u JOIN cell c ON c.id = u.cell_id "
            "WHERE EXISTS (SELECT 1 FROM equipment e WHERE e.unit_id = u.id AND e.status = 'active') "
            "ORDER BY c.code, u.code")
        # automatic positions start to the right of everything already drawn
        x = max([x0] + [g[0] + g[2] + ugap for cid, g in self.prev_v.items() if cid.startswith("u-")])
        self.right = x0
        self.eq_y = {}                                                # 0.16.29: middle height of each block, for the battery limits
        for u in units:
            eqs = self.db.rows("SELECT * FROM equipment WHERE unit_id = ? AND status = 'active' ORDER BY id", (u["id"],))
            cid = f"u-{u['cell']}{u['code']}"                        # 0.11.9: cell + unit
            new_container = cid not in self.prev_v
            title_w = 7.5 * len(f"{u['cell']}{u['code']} {u['name']}") + 20      # ~bold 11 px
            auto_h = head + 2 * pad + len(eqs) * (bh + bgap) - bgap
            cx, cy, cw, ch = self._geom(cid, (x, y0, max(bw + 2 * pad, title_w), auto_h))
            if new_container:
                x += cw + ugap
            # new blocks go below the lowest block already in this container
            slot_y = max([cy + head + pad] + [self.prev_v[f"e-{e['id']}"][1] + self.prev_v[f"e-{e['id']}"][3] + bgap
                                              for e in eqs if f"e-{e['id']}" in self.prev_v])
            blocks, grow_to = [], 0.0
            for e in eqs:
                eid = f"e-{e['id']}"
                default = None
                if eid not in self.prev_v:
                    default = (cx + (cw - bw) / 2, slot_y, bw, bh)
                    slot_y += bh + bgap
                    grow_to = max(grow_to, default[1] + bh + pad - cy)     # new block must fit in the container
                blocks.append((e, self._geom(eid, default)))
            ch = max(ch, grow_to)
            label = f"{u['cell']}{u['code']} {html.escape(u['name'])}"
            self._vertex(cid, label, self.st["unit_container"], cx, cy, cw, ch,
                         p15_type="unit", p15_ref=f"{u['cell']}{u['code']}")
            for e, (ex, ey, ew, eh) in blocks:
                style = self.st["equipment_optional" if e["optional"] else "equipment"]
                label = f"<b>#{e['id']}</b><br>{html.escape(e['name'])}" + ("<br><i>" + html.escape(self._d("(optional)")) + "</i>" if e["optional"] else "")
                self._vertex(f"e-{e['id']}", label, style, ex - cx, ey - cy, ew, eh, parent=cid,   # relative to container
                             p15_type="equipment", p15_ref=str(e["id"]), tooltip=e["description"] or "")
                self.bottom = max(self.bottom, ey + eh)
                self.eq_y[e["id"]] = ey + eh / 2
            self.bottom = max(self.bottom, cy + ch)
            self.right = max(self.right, cx + cw)

    def _pfd_terminals(self):
        L = self.st["pfd_layout"]
        tw, th = L["terminal"]
        gap, margin = L["terminal_gap"], L["terminal_margin"]
        x0, y0 = L["origin"]
        terms = self.db.rows(
            "SELECT DISTINCT t.* FROM terminal t JOIN stream s ON s.level = 'PFD' AND "
            "(s.from_terminal_id = t.id OR s.to_terminal_id = t.id) ORDER BY t.code")
        terms = sorted(terms, key=lambda t: (self._terminal_height(t["id"]), t["code"]))
        n_in = n_out = 0
        for t in terms:
            cid = f"t-{t['code']}"
            default = None
            if cid not in self.prev_v:
                if t["direction"] == "in":
                    default = (max(20, x0 - margin - tw), y0 + 30 + n_in * (th + gap), tw, th); n_in += 1
                else:
                    default = (self.right + margin, y0 + 30 + n_out * (th + gap), tw, th); n_out += 1
            g = self._geom(cid, default)
            style = dict(self.st[f"terminal_{t['kind']}"])
            optional = self.db.scalar("SELECT MIN(optional) FROM stream WHERE level = 'PFD' AND "
                                      "(from_terminal_id = ? OR to_terminal_id = ?)", (t["id"], t["id"]))
            if optional:
                style.update(self.st["optional_overlay"])
            self._vertex(cid, html.escape(t["name"]), style, *g, p15_type="terminal", p15_ref=t["code"])

    def _terminal_height(self, tid) -> float:
        """0.16.29: a new battery limit is stacked in the order of the height of the equipment its streams join (the mean of their
        blocks), not of its code: the concentrate of a lower evaporator no longer climbs over the vent of a condenser drawn above it.
        A terminal joined to no drawn equipment goes last, by its code."""
        ys = [self.eq_y[r["eq"]] for r in self.db.rows(
            "SELECT CASE WHEN from_terminal_id = ? THEN to_equipment_id ELSE from_equipment_id END AS eq FROM stream "
            "WHERE level = 'PFD' AND (from_terminal_id = ? OR to_terminal_id = ?)", (tid, tid, tid)) if r["eq"] in self.eq_y]
        return sum(ys) / len(ys) if ys else float("inf")

    def _pfd_streams(self):
        q = ("SELECT s.*, ft.code AS ft, tt.code AS tt FROM stream s "
             "LEFT JOIN terminal ft ON ft.id = s.from_terminal_id LEFT JOIN terminal tt ON tt.id = s.to_terminal_id "
             "WHERE s.level = 'PFD' ORDER BY s.number")
        self._n_open = 0
        for s in self.db.rows(q):
            src = f"e-{s['from_equipment_id']}" if s["from_equipment_id"] else (f"t-{s['ft']}" if s["ft"] else self._open_end(s["number"], "from"))
            tgt = f"e-{s['to_equipment_id']}" if s["to_equipment_id"] else (f"t-{s['tt']}" if s["tt"] else self._open_end(s["number"], "to"))
            style = dict(self.st["stream_process"])
            if s["optional"]:
                style.update(self.st["optional_overlay"])
            if src.startswith("o-") or tgt.startswith("o-"):
                style.update(self.st["open_overlay"])
            tip = s["name"] + (f" — {s['fluid']}" if s["fluid"] else "")
            self._edge(f"s-{s['number']}", f"<b>{s['number']}</b>", style, src, tgt,
                       p15_type="stream", p15_ref=s["number"], tooltip=tip)

    def _open_end(self, number: str, side: str) -> str:
        """0.15.3: the end of a stream whose equipment was deleted — a small marker 'open' the stream hangs on, to the right of the
        drawing the first time (moved by hand, it stays where it was put). Not an object of the database: the sync ignores it."""
        L = self.st["pfd_layout"]
        cid = f"o-{number}-{side}"
        default = None
        if cid not in self.prev_v:
            x0, y0 = L["origin"]
            default = (self.right + L["terminal_margin"] + 160, y0 + 30 + self._n_open * 50, 60, 30)
            self._n_open += 1
        g = self._geom(cid, default)
        self._vertex(cid, html.escape(self._d("open")), dict(self.st["open_end"]), *g, p15_type="open_end", p15_ref=f"{number}:{side}",
                     tooltip=self._d("stream {number}: the equipment it reached was deleted — give the stream another end").format(number=number))
        return cid
