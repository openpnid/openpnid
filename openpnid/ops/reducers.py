"""0.17.3: a change of size inside a line. One line has one DN: a smaller meter or valve makes the line three lines with a reducer between
each two. `reducer_add` does it in one step — it makes the RED (one, or one on each side of what is smaller), cuts the line there, gives
each part its DN and leaves every in-line object, tap and value on its part."""

from __future__ import annotations

import copy

from .. import piping_order as po
from ..i18n import _
from . import connections as cn
from .core import OpError, op
from .manoeuvres import _find, _key, _line_by_name, _line_name

DATA = ("values", "stream", "fraction", "utility", "note")        # the same fluid on both sides: they go to the new part too


def _dn(p: dict, key: str):
    v = p.get(key)
    if v in (None, ""):
        return None
    try:
        n = int(str(v).upper().replace("DN", "").strip())
    except ValueError:
        n = 0
    if not 0 < n <= 4000:
        raise OpError("wrong_type", _("{key}: a nominal size, for example 80").format(key=key))
    return n


def _not_confirmed(values):
    """The values of a line for its new part: the same numbers, but what a person confirmed was confirmed for the line it was on."""
    out = copy.deepcopy(values)
    for case in (out or {}).values() if isinstance(out, dict) else []:
        for row in case.values() if isinstance(case, dict) else []:
            if isinstance(row, list) and len(row) > 2 and row[2] == "confirmed":
                row[2] = "proposed"
    return out


def cut(piping: dict, li: int, k: int, red: str) -> tuple[dict, dict]:
    """Line li cut at place k of its sequence by the reducer `red`: (part before, part after). The number stays on the part before; the part
    after is a new line with the same data and values."""
    lines = piping["lines"]
    ln = lines[li]
    seq = po.sequence(ln)
    after = {key: copy.deepcopy(v) for key, v in ln.items() if key not in cn.SPLIT_KEEP}
    for key in DATA:
        if ln.get(key) not in (None, ""):
            after[key] = _not_confirmed(ln[key]) if key == "values" else copy.deepcopy(ln[key])
    after["from"], after["to"] = f"{red}:N2", ln.get("to")
    ln["to"] = f"{red}:N1"
    po.write(ln, seq[:k])
    po.write(after, seq[k:])
    lines.insert(li + 1, after)
    return ln, after


def _host(ws, ln: dict, name: str):
    """(index in the PFD, id) of the equipment that takes the reducer: that of an object of the line, else of an end of it."""
    tags = [str(x) for x in ln.get("inline") or []] + [str(e).split(":")[0] for e in (ln.get("from"), ln.get("to"))]
    for tag in tags:
        row = ws.tag_row(tag) if cn.TAG_RE.match(tag) else None
        if row is None:
            continue
        if row["typical_code"]:
            continue
        eid = ws.db.scalar("SELECT equipment_id FROM sub_equipment WHERE id = ?", (row["sid"],))
        for i, e in enumerate(ws.data("pfd").get("equipment", []) or []):
            if e.get("id") is not None and int(e["id"]) == int(eid) and not e.get("typical"):
                return i, int(eid)
    raise OpError("instance_line", _("{line} joins no plain object of the plant (only battery limits or objects of a typical): put the reducer in the "
                                     "typical, or connect a RED by hand").format(line=name))


@op("reducer_add", "write", "0.17.3: a change of size inside an existing line. One line has one DN, so a part with another size is another line with a "
                            "reducer (RED) between them: this makes the RED with its tag, cuts the line there, gives each part its DN, and leaves "
                            "in-line objects, taps and values on their part; service, class, insulation, design data and process values are the same "
                            "on both. Two ways: around = the object (or the first and the last) that is smaller, with its dn — one reducer on each "
                            "side of it, the case of a flowmeter or a control valve; or after / before = one element of the line, with dn_after "
                            "and / or dn_before — one reducer. The number of the line stays on the part before; the new parts get their number "
                            "at the Load. Then generate.", group="build",
    params={"line": {"type": "string", "description": "the line: 12, 0012 or L0012"},
            "around": {"type": "array", "items": {"type": "string"},
                       "description": "the in-line object (or [first, last] along the flow) that has another size: a reducer before and one after"},
            "dn": {"type": "integer", "description": "with around: the DN of that part"},
            "after": {"type": "string", "description": "one reducer right after this element (an in-line object, a tap by its name or what it carries)"},
            "before": {"type": "string", "description": "one reducer right before this element"},
            "dn_before": {"type": "integer", "description": "the DN of the part before the reducer (default: that of the line)"},
            "dn_after": {"type": "integer", "description": "the DN of the part after it (default: that of the line)"},
            "reducer_type": {"type": "string", "enum": ["concentric", "eccentric"], "description": "default concentric; eccentric keeps the bottom or the top level (pump suction, drainable lines)"}},
    required=("line",))
def reducer_add(ws, p, preview):
    j, ln = _line_by_name(ws, p["line"])
    name = _line_name(ln, j)
    if ln.get("typical"):
        raise OpError("instance_line", _("{line} is a line of a typical: add the RED to the typical and connect it there").format(line=name))
    seq = po.sequence(ln)

    def place(ref):
        k = _find(seq, str(ref).strip())
        if k is None:
            raise OpError("not_same_line", _("{other} is not on that line").format(other=ref))
        return k
    old = _dn(ln, "dn")
    around = p.get("around")
    if isinstance(around, str):
        around = [x for x in (y.strip() for y in around.split(",")) if x]
    if around:
        if p.get("after") or p.get("before"):
            raise OpError("bad_request", _("around, or after / before: not both"))
        if len(around) > 2:
            raise OpError("bad_request", _("around: one object, or the first and the last"))
        new = _dn(p, "dn")
        if new is None:
            raise OpError("missing_parameter", _("around: give dn, the size of that part"))
        a, b = sorted((place(around[0]), place(around[-1])))
        cuts, sizes = [a, b + 1], [old, new, old]
    elif p.get("after") or p.get("before"):
        if p.get("after") and p.get("before"):
            raise OpError("bad_request", _("after or before: not both"))
        k = place(p["after"]) + 1 if p.get("after") else place(p["before"])
        cuts, sizes = [k], [_dn(p, "dn_before") or old, _dn(p, "dn_after") or old]
        if not p.get("dn_before") and not p.get("dn_after"):
            raise OpError("missing_parameter", _("give dn_after (the size after the reducer) or dn_before"))
    else:
        raise OpError("missing_parameter", _("where: around (with dn), or after / before an element of the line (with dn_after or dn_before)"))
    if None in sizes:
        raise OpError("no_dn", _("{line} has no DN yet: line_set gives it its size first").format(line=name))
    if any(x == y for x, y in zip(sizes, sizes[1:])):
        raise OpError("same", _("the size is DN{dn} on both sides: no reducer to put there").format(dn=sizes[0]))
    i_eq, eid = _host(ws, ln, name)
    parts, last = [], 0
    for c in cuts + [len(seq)]:
        parts.append([_key(e) for e in seq[last:c]])
        last = c
    what = [_("DN{dn}: {items}").format(dn=dn, items=" · ".join(x for x in part if x) or _("nothing on it")) for dn, part in zip(sizes, parts)]
    changes = [_("{line} becomes {n} lines with {m} reducer(s) between them").format(line=name, n=len(sizes), m=len(cuts))] + what + \
              [_("the number of {line} stays on the first part; service, class, insulation, design data and process values are the same on all").format(line=name)]
    confirmed = any(isinstance(r, list) and len(r) > 2 and r[2] == "confirmed" for c in (ln.get("values") or {}).values() if isinstance(c, dict) for r in c.values())
    warnings = [_("values of {line} that are confirmed stay confirmed on it and are proposed on the new part(s): confirm them there too").format(line=name)] if confirmed else []
    if preview:
        return {"changes": changes, "warnings": warnings}
    pfd = ws.data("pfd")
    subs = pfd["equipment"][i_eq].setdefault("sub", [])
    names = []
    for m, (x, y) in enumerate(zip(sizes, sizes[1:])):
        base = title = _("Reducer DN{a} x DN{b}, line {line}").format(a=max(x, y), b=min(x, y), line=name)
        n = 2
        while any(s.get("class") == "RED" and s.get("name") == title for s in subs):
            title = f"{base} ({n})"
            n += 1
        st = "proposed" if ws.actor.is_ai else "wip"
        src = "assumption" if ws.actor.is_ai else "design"
        subs.append({"class": "RED", "name": title, "behaviour": "fitting",
                     "attrs": {"reducer_type": [p.get("reducer_type") or "concentric", None, src, st], "dn_large": [max(x, y), "DN", src, st],
                               "dn_small": [min(x, y), "DN", src, st]},
                     "components": [{"name": "N1", "kind": "nozzle", "role": "inlet", "direction": "in", "attrs": {"size": [x, "DN", src, st]}},
                                    {"name": "N2", "kind": "nozzle", "role": "outlet", "direction": "out", "attrs": {"size": [y, "DN", src, st]}}]})
        names.append(title)
    ws.save("pfd", _("{n} reducer(s) for {line}").format(n=len(names), line=name))
    ws.load("pfd")
    tags = [ws.db.scalar("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.equipment_id = ? AND se.class_code = 'RED' "
                         "AND se.name = ? AND se.status = 'active'", (eid, t)) for t in names]
    if None in tags:
        raise OpError("no_tag", _("the reducer was written but the Load gave it no tag"))
    piping = ws.data("piping")
    j, ln = _line_by_name(ws, p["line"])
    for m in reversed(range(len(cuts))):                               # from the end: the places before a cut do not change
        _before, after = cut(piping, j, cuts[m], tags[m])
        after["dn"] = sizes[m + 1]
    ln["dn"] = sizes[0]
    ws.save("piping", _("{line} cut by {tags}").format(line=name, tags=", ".join(tags)))
    ws.load("piping")
    lines = ws.data("piping")["lines"]
    numbers = [lines[j + m].get("number") for m in range(len(sizes))]
    changes[0] += f" — {', '.join(tags)}"
    return {"changes": changes, "warnings": warnings,
            "data": {"reducers": tags, "lines": [{"line": f"{int(n):04d}" if n else None, "dn": dn} for n, dn in zip(numbers, sizes)]}}
