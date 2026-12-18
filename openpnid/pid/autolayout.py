"""0.15.83 (point 68 of the list — the objects of a sheet of the P&ID laid out from how they are
connected, instead of the grid). Pure Python, no dependency (no Graphviz, no networkx): a layered drawing in the manner of Sugiyama.

    nodes   {id: (width, height)}            the objects with a symbol that are ends of lines (tanks, exchangers, pumps, tees…)
    edges   [(from id, to id, band)]         the lines between them, in the direction of the line; band 'process' or 'utility'

1. bands: an object is in the band of most of its lines (process on top, utilities below); an object without lines: process;
2. columns: the flow goes from left to right — cycles (a recirculation, a closed cooling circuit) are broken by a depth-first visit
   that sets aside the edges going back; every node goes in the column of the longest path from the inlets;
3. order inside a column: barycentre heuristic, six passes alternately forwards and backwards (fewer crossings);
4. coordinates: the width of a column from its widest symbol plus a margin, the distance of two nodes from their height plus room
   for texts and instruments; inside the area given; the gaps shrink when it does not fit, and `fits` says whether it does.

Deterministic: the same graph gives the same result (the ids are sorted before every choice).
"""
from __future__ import annotations

UTILITY_GROUPS = {"steam", "condensate", "cooling_water", "chilled_water", "hot_water", "air", "nitrogen", "water", "electric_power"}
GAP_X, GAP_Y, BAND_GAP, MIN_GAP = 90.0, 80.0, 70.0, 24.0


def band_of_group(grp: str | None) -> str:
    return "utility" if (grp or "") in UTILITY_GROUPS else "process"


def _bands(nodes: dict, edges: list) -> dict:
    count = {n: {"process": 0, "utility": 0} for n in nodes}
    for a, b, band in edges:
        for x in (a, b):
            if x in count:
                count[x][band] += 1
    return {n: ("utility" if c["utility"] > c["process"] else "process") for n, c in count.items()}


def _acyclic(nodes: list, edges: list) -> list:
    """The edges with those that close a cycle reversed (depth-first visit from the nodes in sorted order, sources first)."""
    out_ = {n: [] for n in nodes}
    for a, b, _band in edges:
        if a != b:
            out_[a].append(b)
    for n in out_:
        out_[n] = sorted(set(out_[n]))
    indeg = {n: 0 for n in nodes}
    for a, b, _band in edges:
        if a != b:
            indeg[b] += 1
    state, back = {}, set()
    for root in sorted(nodes, key=lambda n: (indeg[n] > 0, n)):
        if root in state:
            continue
        stack = [(root, iter(out_[root]))]
        state[root] = 1
        while stack:
            v, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                state[v] = 2
                stack.pop()
            elif state.get(nxt) == 1:
                back.add((v, nxt))
            elif nxt not in state:
                state[nxt] = 1
                stack.append((nxt, iter(out_[nxt])))
    dag = []
    for a, b, band in edges:
        if a == b:
            continue
        dag.append((b, a, band) if (a, b) in back else (a, b, band))
    return dag


def _layers(nodes: list, dag: list) -> dict:
    """Longest path from the inlets (Kahn's order)."""
    succ = {n: [] for n in nodes}
    indeg = {n: 0 for n in nodes}
    for a, b, _band in dag:
        succ[a].append(b)
        indeg[b] += 1
    layer = {n: 0 for n in nodes}
    todo = sorted(n for n in nodes if indeg[n] == 0)
    while todo:
        v = todo.pop(0)
        for w in sorted(succ[v]):
            layer[w] = max(layer[w], layer[v] + 1)
            indeg[w] -= 1
            if indeg[w] == 0:
                todo.append(w)
        todo.sort()
    return layer


def _order(nodes: list, dag: list, layer: dict, band: dict) -> dict:
    """The rank of every node in its column (per band), by the barycentre of its neighbours, six passes."""
    cols = {}
    for n in sorted(nodes):
        cols.setdefault((band[n], layer[n]), []).append(n)
    nb_prev, nb_next = {n: [] for n in nodes}, {n: [] for n in nodes}
    for a, b, _band in dag:
        nb_next[a].append(b)
        nb_prev[b].append(a)
    rank = {}
    for col in cols.values():
        for i, n in enumerate(col):
            rank[n] = i
    top = max(layer.values()) if layer else 0
    for p in range(6):
        forward = p % 2 == 0
        seq = range(0, top + 1) if forward else range(top, -1, -1)
        for lv in seq:
            for b_ in ("process", "utility"):
                col = cols.get((b_, lv))
                if not col:
                    continue
                def bary(n):
                    nb = nb_prev[n] if forward else nb_next[n]
                    nb = [m for m in nb if band[m] == b_] or nb
                    return (sum(rank[m] for m in nb) / len(nb)) if nb else rank[n]
                col.sort(key=lambda n: (bary(n), rank[n], n))
                for i, n in enumerate(col):
                    rank[n] = i
    return rank


def crossings(pos: dict, sizes: dict, edges: list) -> int:
    """Pairs of lines whose straight segments (centre to centre) cross — an estimate, for the preview."""
    segs = []
    for a, b, _band in edges:
        if a in pos and b in pos and a != b:
            (ax, ay), (bx, by) = pos[a], pos[b]
            wa, ha = sizes[a]
            wb, hb = sizes[b]
            segs.append(((ax + wa / 2, ay + ha / 2), (bx + wb / 2, by + hb / 2), a, b))

    def ccw(p, q, r):
        return (r[1] - p[1]) * (q[0] - p[0]) - (q[1] - p[1]) * (r[0] - p[0])
    n = 0
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            p1, p2, a1, b1 = segs[i]
            q1, q2, a2, b2 = segs[j]
            if {a1, b1} & {a2, b2}:
                continue
            d1, d2, d3, d4 = ccw(q1, q2, p1), ccw(q1, q2, p2), ccw(p1, p2, q1), ccw(p1, p2, q2)
            if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and 0 not in (d1, d2, d3, d4):
                n += 1
    return n


def layout(nodes: dict, edges: list, area: tuple) -> dict:
    """{'pos': {id: (x, y)}, 'band': {id: band}, 'layer': {id: column}, 'fits': bool, 'crossings': int} — the top-left corner of every
    node inside area = (x0, y0, x1, y1) px."""
    ids = sorted(nodes)
    edges = [(a, b, band) for a, b, band in edges if a in nodes and b in nodes]
    if not ids:
        return {"pos": {}, "band": {}, "layer": {}, "fits": True, "crossings": 0}
    band = _bands(nodes, edges)
    dag = _acyclic(ids, edges)
    layer = _layers(ids, dag)
    rank = _order(ids, dag, layer, band)
    x0, y0, x1, y1 = area
    n_cols = max(layer.values()) + 1
    col_w = [max([nodes[n][0] for n in ids if layer[n] == c] or [0.0]) for c in range(n_cols)]
    gap_x = GAP_X
    if n_cols > 1 and sum(col_w) + gap_x * (n_cols - 1) > x1 - x0:
        gap_x = max(MIN_GAP, (x1 - x0 - sum(col_w)) / (n_cols - 1))
    gap_y = GAP_Y

    def heights(gy):
        out = {}
        for b_ in ("process", "utility"):
            out[b_] = max([sum(nodes[n][1] + gy for n in ids if band[n] == b_ and layer[n] == c) for c in range(n_cols)] or [0.0])
        return out
    hh = heights(gap_y)
    if hh["process"] + hh["utility"] + BAND_GAP > y1 - y0:
        gap_y = MIN_GAP
        hh = heights(gap_y)
    pos = {}
    xs, x = [], x0
    for c in range(n_cols):
        xs.append(x)
        x += col_w[c] + gap_x
    top = {"process": y0, "utility": y0 + hh["process"] + (BAND_GAP if hh["process"] else 0)}
    for b_ in ("process", "utility"):
        for c in range(n_cols):
            col = sorted((n for n in ids if band[n] == b_ and layer[n] == c), key=lambda n: rank[n])
            y = top[b_]
            for n in col:
                w, h = nodes[n]
                pos[n] = (xs[c] + (col_w[c] - w) / 2, y)
                y += h + gap_y
    right = max(p[0] + nodes[n][0] for n, p in pos.items())
    bottom = max(p[1] + nodes[n][1] for n, p in pos.items())
    return {"pos": pos, "band": band, "layer": layer, "fits": right <= x1 + 0.5 and bottom <= y1 + 0.5,
            "crossings": crossings(pos, nodes, edges)}
