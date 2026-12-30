"""0.15.83 (point 68 of the list) — a sheet (or a TYP page) of the P&ID laid out again from how its
objects are connected (autolayout.py), at the Generate of a renderer whose `relayout_pages` names it.

The objects that are ends of lines and have a symbol are the nodes of the graph; the lines between them its edges (the band from the
style group of the service: utilities below the process). Then, around the nodes:

    in-line objects   on the straight stretch between the two ends of their line, spread evenly in the order of the line;
    mounted objects   40 px above the object that carries them (spread when there are several);
    motors and VSDs   next to what they drive (the drive links are taken as new: _align_drives places them, as the first time);
    other bubbles     a row above the process band (the loops and the calculated values next to one another);
    terminals and off-page connectors   on the margins again, as on a new page.

What the page had — the places of its objects, of the nozzles dragged by hand, of the texts against their symbols, the waypoints of
its lines — is forgotten on that page only: the places computed here are given to the renderer as if they were the previous drawing,
and the Generate does the rest as always (the lines with their orthogonal routes, the texts under their symbols). The other pages,
the notes drawn by hand and the blocks of the instances (they follow their TYP page) do not change; the version before is kept by
the Generate (drawing history).
"""
from __future__ import annotations

from ..i18n import _
from . import autolayout as al
from . import sheets as shm


def _page_objects(r, plan, pid: str) -> list:
    """[(geometry id, object row)] of the objects laid out by the program on that page."""
    tp = shm.typ_page(pid)
    if tp:
        code, part = tp
        first = r.db.scalar("SELECT id FROM equipment WHERE typical_code = ? AND status = 'active' ORDER BY n LIMIT 1", (code,))
        if first is None:
            return []
        return [(f"t:{code}:{o['role']}", o) for o in r._objects(first) if plan.part_of_role(code, o["role"]) == part]
    sheet = next((s for s in plan.sheets if s["id"] == pid), None)
    if sheet is None:
        return []
    out = []
    for b in sheet["blocks"]:
        e = plan.equipment(b["equipment"]) or {}
        if e.get("typical_code") or not e.get("id"):
            continue                                   # an instance block follows its TYP page
        out += [(f"o:{o['tag15p']}", o) for o in r._objects(e["id"])]
    return out


def _area(r, plan, pid: str) -> tuple:
    tp = shm.typ_page(pid)
    if tp:
        fmt, typical = plan.typ_format(*tp), True
    else:
        sheet = next(s for s in plan.sheets if s["id"] == pid)
        fmt, typical = sheet["format"], False
    x1, y1, x2, y2, res = r._fmt(fmt, typical)[1].drawing_area()
    k = r.k
    side = 100 if typical else 60                      # the ports of a TYP page, the terminals of a sheet
    top = y1 * k + 30 + (40 if typical else 0) + 70    # a row for the bubbles
    park = 62 * k + 20                                 # the column of the parking
    return (x1 * k + 20 + side, top, x2 * k - 20 - max(side, park), res[1] * k - 30), (fmt, typical)


def _frame(r, plan, pid: str) -> tuple:
    """0.15.132 (BUG-06): the drawing frame of the page, px (x0, y0, x1, y1) — what the result must stay inside to fit its format."""
    tp = shm.typ_page(pid)
    if tp:
        fmt, typical = plan.typ_format(*tp), True
    else:
        fmt, typical = next(s for s in plan.sheets if s["id"] == pid)["format"], False
    x1, y1, x2, y2, res = r._fmt(fmt, typical)[1].drawing_area()
    k = r.k
    return (x1 * k, y1 * k, x2 * k, res[1] * k)


def plan_page(r, plan, pid: str) -> dict:
    """The places of the objects of the page: {'geo': {gid: (x, y, w, h)}, 'drop': {gids forgotten}, 'fits', 'crossings_before',
    'crossings_after', 'moved'}."""
    objs = _page_objects(r, plan, pid)
    if not objs:
        return {"geo": {}, "drop": set(), "fits": True, "crossings_before": 0, "crossings_after": 0, "moved": 0}
    by_id = {o["id"]: (gid, o) for gid, o in objs}
    ids = tuple(by_id)
    q = ",".join("?" * len(ids))
    inline = {}
    for row in r.db.rows(f"SELECT li.line_id, li.sub_equipment_id, li.sort FROM line_inline li JOIN line l ON l.id = li.line_id "
                         f"WHERE l.status = 'active' AND li.sub_equipment_id IN ({q}) ORDER BY li.line_id, li.sort", ids):
        inline.setdefault(row["line_id"], []).append(row["sub_equipment_id"])
    in_line = {s for v in inline.values() for s in v}
    sizes, spec_of = {}, {}
    for sid, (gid, o) in by_id.items():
        attrs = {a["key"]: a["value"] for a in r.db.rows("SELECT key, value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = ?", (sid,))}
        cls = o["class_code"]
        bubble = cls in r.instruments or (r.sym["classes"].get(cls) or {}).get("bubble")
        spec = None if bubble else r.symbol(cls, attrs)
        spec_of[sid] = spec
        sizes[sid] = tuple(r.sym["bubble"]["size"]) if spec is None else r._size(spec, cls)
    lines = r.db.rows(f"SELECT l.id, l.from_sub_equipment_id AS a, l.to_sub_equipment_id AS b, ls.grp FROM line l "
                      f"LEFT JOIN line_service ls ON ls.code = l.service WHERE l.status = 'active' "
                      f"AND (l.from_sub_equipment_id IN ({q}) OR l.to_sub_equipment_id IN ({q}))", ids * 2)
    ends = {x for ln in lines for x in (ln["a"], ln["b"]) if x in by_id}
    nodes = {sid: sizes[sid] for sid in by_id if spec_of[sid] is not None and sid not in in_line
             and (sid in ends or (by_id[sid][1]["mounted_on_id"] is None and by_id[sid][1]["drives_id"] is None))}
    edges = [(ln["a"], ln["b"], al.band_of_group(ln["grp"])) for ln in lines if ln["a"] in nodes and ln["b"] in nodes]
    area, _fmt = _area(r, plan, pid)
    res = al.layout(nodes, edges, area)
    before = {sid: r.prev[by_id[sid][0]][:2] for sid in nodes if by_id[sid][0] in r.prev}
    geo = {}
    for sid, (x, y) in res["pos"].items():
        w, h = sizes[sid]
        geo[by_id[sid][0]] = (x, y, w, h)

    def centre(sid):
        g = geo.get(by_id[sid][0])
        return (g[0] + g[2] / 2, g[1] + g[3] / 2) if g else None
    for ln in lines:                                    # in-line objects on the stretch between the two ends
        objs_ = inline.get(ln["id"]) or []
        ca, cb = (centre(ln["a"]) if ln["a"] in by_id else None), (centre(ln["b"]) if ln["b"] in by_id else None)
        if not objs_ or not (ca or cb):
            continue
        ca, cb = ca or (cb[0] - 160, cb[1]), cb or (ca[0] + 160, ca[1])
        for k, sid in enumerate(objs_):
            if sid not in by_id or by_id[sid][0] in geo:
                continue
            t = (k + 1) / (len(objs_) + 1)
            w, h = sizes[sid]
            geo[by_id[sid][0]] = (ca[0] + (cb[0] - ca[0]) * t - w / 2, ca[1] + (cb[1] - ca[1]) * t - h / 2, w, h)
    on_host = {}
    for sid, (gid, o) in sorted(by_id.items()):         # mounted objects above what carries them; drivers next to their machine
        host = o["mounted_on_id"] if o["mounted_on_id"] in by_id else (o["drives_id"] if o["drives_id"] in by_id else None)
        if gid in geo or host is None:
            continue
        hg = geo.get(by_id[host][0])
        if hg is None:
            continue
        w, h = sizes[sid]
        k = on_host.setdefault(host, 0)
        on_host[host] += 1
        if o["drives_id"] is not None and o["mounted_on_id"] is None:
            geo[gid] = (hg[0] + hg[2] / 2 - w / 2, hg[1] + hg[3] + 50, w, h)          # _align_drives puts it at the shaft
        else:
            geo[gid] = (hg[0] + hg[2] / 2 - w / 2 + (k - 0.5 * (k > 0)) * (w + 12) * (1 if k % 2 else -1), hg[1] - 40 - h, w, h)
    frame = _frame(r, plan, pid)
    x0, y0 = area[0], area[1] - 64                      # the other bubbles: a row above the process band
    for sid, (gid, o) in sorted(by_id.items(), key=lambda kv: (kv[1][1]["class_code"] != "LOOP", kv[1][0])):
        if gid in geo:
            continue
        w, h = sizes[sid]
        if x0 + w > area[2] and x0 > area[0]:           # 0.15.132 (BUG-06): a full row goes on in a row above, not off the sheet
            x0, y0 = area[0], y0 - h - 16
        geo[gid] = (x0, y0, w, h)
        x0 += w + 24
    nodes_after = {sid: res["pos"][sid] for sid in nodes}
    moved = sum(1 for gid, g in geo.items() if gid not in r.prev or abs(r.prev[gid][0] - g[0]) > 0.5 or abs(r.prev[gid][1] - g[1]) > 0.5)
    outside = sorted(gid for gid, g in geo.items()                # 0.15.132 (BUG-06): everything placed, not only the main objects
                     if g[0] < frame[0] - 0.5 or g[1] < frame[1] - 0.5 or g[0] + g[2] > frame[2] + 0.5 or g[1] + g[3] > frame[3] + 0.5)
    return {"geo": geo, "drop": {gid for gid, _o in objs}, "fits": bool(res["fits"]) and not outside, "outside": len(outside), "moved": moved,
            "crossings_before": al.crossings(before, nodes, edges) if len(before) == len(nodes) else None,
            "crossings_after": al.crossings(nodes_after, nodes, edges), "nodes": len(nodes), "edges": len(edges)}


def proposal(rep: dict) -> str:
    """0.17.3: what to do with a sheet its content does not fit (said, never done)."""
    if rep.get("outside"):
        return _("{n} object(s) would be outside the frame, ").format(n=rep["outside"]) + proposal(dict(rep, outside=0))
    if rep.get("needs"):
        return _("it does not fit its format: {format} would do (tab Sheets, sheets_edit)").format(format=rep["needs"])
    return _("it does not fit even on A0: put part of its equipment on another sheet (tab Sheets, sheets_edit)")


def resolve(plan, ref: str) -> str | None:
    """The page id of a sheet or a TYP page named by its id (pid-30010, typ-EVAP_STAGE), its drawing number, its name or its title."""
    t = str(ref or "").strip()
    if not t:
        return None
    for s in plan.sheets:
        if t.lower() in (str(s["id"]).lower(), str(s.get("drawing_no") or "").lower(), str(s.get("name") or "").lower(),
                         str(plan.title(s["id"]) or "").lower()):
            return s["id"]
    tp = shm.typ_page(t if t.lower().startswith("typ-") else f"typ-{t}")
    if tp and plan.n_parts(tp[0]) >= tp[1] and plan.db.scalar("SELECT 1 FROM typical WHERE code = ?", (tp[0],)):
        return shm.typ_page_id(*tp)
    return None


def apply(r, plan) -> None:
    """Gives the renderer the places of the pages in r.relayout_pages, and makes it forget what those pages had."""
    for pid in sorted(r.relayout_pages):
        try:
            p = plan_page(r, plan, pid)
        except Exception:      # noqa: BLE001 — the layout could not be made: the page keeps the grid (a new page) or its places
            r.relayout_report[pid] = {"failed": True, "moved": 0, "fits": True, "crossings_before": None, "crossings_after": 0}
            continue
        if not p["geo"]:
            continue
        r.relayout_report[pid] = {k: v for k, v in p.items() if k not in ("geo", "drop")}
        drop = p["drop"]
        for key in list(r.prev):                        # the objects, their nozzles dragged by hand, terminals and connectors of the page
            base = key
            if any(key == g or key.startswith(g + ":") for g in drop) or (r.prev_page.get(key) == pid and key.startswith(("b:", "x:", "xs:"))):
                r.prev.pop(base, None)
        for g in drop:
            for t in ("tg:", "nm:"):
                r.prev_rel.pop(t + g, None)
        for key in list(r.prev_rel):                    # the descriptions of the nozzles
            if key.startswith("nd:") and any(key[3:].startswith(g + ":") for g in drop):
                r.prev_rel.pop(key, None)
        for e in r.prev_page_edges.get(pid, ()):        # the waypoints of the lines and links drawn on that page
            r.prev_edges.pop(e, None)
            r.prev_drive.discard(e)
        r.prev_parked -= drop
        r._taken.pop(pid, None)
        r.prev.update(p["geo"])
        r.topology_geo |= set(p["geo"])
