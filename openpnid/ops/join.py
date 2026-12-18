"""A valve between two lines (0.15.15).

A valve (or another object of the in-line classes) that is the END of one line, nozzle by nozzle, and the START of another,
by its other process nozzle, sits between two lines that are really one: the pipe goes through the valve. This module finds
those valves and joins the two lines into one, with the valve in-line:

    pairs(db, pfd, piping)                every valve between two lines, plain or of a typical: [{valve, typical, a, b, …}]
    pair_of(db, pfd, piping, valve)       the pair of one valve ('30010XV002' or 'CODE.role'), or None
    join_all(db, pfd, piping, others)     every pair joined at once, the first line kept, not where class or service change
    join(db, pfd, piping, models, pair, keep)
                                          the two lines become one — from the start of the first to the end of the second, the
                                          in-line objects in order (those of the first, the valve, those of the second), the taps of
                                          both. The line KEPT (keep 'a' or 'b') gives the number and the data; the other one leaves the
                                          piping model (its number is retired by the Load that follows) and is kept, whole, in
                                          'joined_lines' of the piping model. What named it (L0013, L0013:T1) is moved to the kept line.

Nothing is decided here: the user sees both lines side by side and chooses which one to keep (the other may be the one full of
data), and confirms. Nothing is saved here either: the caller saves the model files changed and runs the Load.
"""
from __future__ import annotations

import copy
import re

from ..i18n import _
from .guided import TYP_REF_RE, ConnectGuide

TAP_NAME_RE = re.compile(r"^T([1-9]\d{0,3})$")
JOINED = "joined_lines"
JOINED_MAX = 50


def _num4(ln: dict) -> str | None:
    n = ln.get("number")
    return f"{int(n):04d}" if str(n).isdigit() else None


def line_label(ln: dict) -> str:
    """'line 0012', or for a line of a typical its ends ('typical EVAP_STAGE: feed_pump:N2 → evaporator:N1')."""
    n = _num4(ln)
    if n:
        return _("line {number}").format(number=n)
    if ln.get("typical"):
        code = ln["typical"]

        def short(ref):
            ref = str(ref or "")
            return ref[len(code) + 1:] if ref.startswith(code + ".") else ref
        return _("typical {code}: {frm} → {to}").format(code=code, frm=short(ln.get("from")), to=short(ln.get("to")))
    return _("line {frm} → {to}").format(frm=ln.get("from") or "?", to=ln.get("to") or "?")


def pairs(db, pfd: dict, piping: dict) -> list[dict]:
    """Every in-line object that ends one line by a nozzle and starts another by another nozzle. [{valve, typical, cls, item, a, b,
    nozzle_in, nozzle_out}] — a, b: indexes of the two lines in the piping model (a reaches the valve, b leaves it)."""
    g = ConnectGuide(db, pfd, piping)
    if not g.inline:
        return []
    lines = piping.get("lines", []) or []
    ends_to, ends_from = {}, {}                      # (typical or None, object ref) -> [(index, nozzle)]
    for i, ln in enumerate(lines):
        if not isinstance(ln, dict) or not ln.get("from") or not ln.get("to"):
            continue
        code = ln.get("typical") or None
        for side, bag in (("to", ends_to), ("from", ends_from)):
            ref = g._typ_norm(code, ln.get(side)) if code else str(ln.get(side) or "").strip()
            obj, sep, noz = ref.rpartition(":")
            if not sep or not obj or obj == "port":
                continue
            bag.setdefault((code, obj), []).append((i, noz))
    out = []
    for key, ins in ends_to.items():
        outs = ends_from.get(key) or []
        if len(ins) != 1 or len(outs) != 1 or ins[0][1] == outs[0][1] or ins[0][0] == outs[0][0]:
            continue                                 # one line in, one line out, by two different nozzles
        code, obj = key
        if code:
            m = TYP_REF_RE.match(obj + ":x")
            if not m or m[1] != code:
                continue
            rec = next((s for s in (g._typical(code) or {}).get("sub", []) or [] if s.get("role") == m[2]), None)
            cls, item = (rec or {}).get("class"), (rec or {}).get("name", "")
        else:
            r = db.rows("SELECT se.class_code, se.name FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                        "WHERE t.tag15p = ? AND se.status = 'active'", (obj,))
            cls, item = (r[0]["class_code"], r[0]["name"]) if r else (None, "")
        if cls not in g.inline:
            continue
        out.append({"valve": obj, "typical": code, "cls": cls, "item": item, "a": ins[0][0], "b": outs[0][0],
                    "nozzle_in": ins[0][1], "nozzle_out": outs[0][1]})
    return sorted(out, key=lambda p: (p["typical"] or "", p["valve"]))


def pair_of(db, pfd: dict, piping: dict, valve: str) -> dict | None:
    return next((p for p in pairs(db, pfd, piping) if p["valve"] == str(valve or "").strip()), None)


def _tap_numbers(ln: dict) -> list[int]:
    return [int(m[1]) for m in (TAP_NAME_RE.match(str(t.get("name") or "")) for t in ln.get("taps") or [] if isinstance(t, dict)) if m]


def _replace_refs(data, old_new: dict, path: str, found: list):
    """Every string of a model that is exactly one of the old references (L0013, L0013:T1) becomes the new one."""
    if isinstance(data, dict):
        for k, v in data.items():
            if isinstance(v, str) and v.strip() in old_new:
                data[k] = old_new[v.strip()]
                found.append(f"{path}.{k}: {v.strip()} → {data[k]}")
            elif isinstance(v, (dict, list)):
                _replace_refs(v, old_new, f"{path}.{k}", found)
    elif isinstance(data, list):
        for i, v in enumerate(data):
            if isinstance(v, str) and v.strip() in old_new:
                data[i] = old_new[v.strip()]
                found.append(f"{path}[{i}]: {v.strip()} → {data[i]}")
            elif isinstance(v, (dict, list)):
                _replace_refs(v, old_new, f"{path}[{i}]", found)


def join(db, pfd: dict, piping: dict, others: dict, pair: dict, keep: str, when: str = "", who: str = "") -> dict:
    """The two lines of `pair` become one; `keep` ('a' or 'b') is the line that gives number and data. `others`: {model key:
    data} of the other model files where a reference to the line that goes may sit (pfd, ctrl…), changed in place.
    Returns {index (of the line kept, after the other left), kept, gone, moved: [refs moved], changed: {model keys}, message}."""
    if keep not in ("a", "b"):
        raise ValueError(_("choose the line to keep"))
    lines = piping.get("lines", []) or []
    a, b = lines[pair["a"]], lines[pair["b"]]
    kept, gone = (a, b) if keep == "a" else (b, a)
    code = pair["typical"]
    valve = pair["valve"]
    gone_label, kept_label = line_label(gone), line_label(kept)
    new = copy.deepcopy(kept)
    new["from"], new["to"] = a.get("from"), b.get("to")
    new["inline"] = [str(x) for x in a.get("inline") or []] + [valve] + [str(x) for x in b.get("inline") or []]
    # taps: those of the kept line keep their names; those of the other get the next free names of the kept line
    nxt = max([int(kept.get("tap_next") or 1)] + [n + 1 for n in _tap_numbers(kept)])
    n4 = _num4(kept)
    if n4:
        nxt = max(nxt, int(db.scalar("SELECT tap_next FROM line WHERE number = ? AND status = 'active'", (int(n4),)) or 1))
    renamed = {}
    gone_n4 = _num4(gone)
    taps_a, taps_b = copy.deepcopy(a.get("taps") or []), copy.deepcopy(b.get("taps") or [])
    for tp in taps_b:                                # a tap right after the start of the second line is right after the valve now
        if isinstance(tp, dict) and not str(tp.get("after") or "").strip():
            tp["after"] = valve
    moved_taps = taps_b if keep == "a" else taps_a
    for tp in moved_taps:
        if isinstance(tp, dict) and str(tp.get("name") or "").strip():
            old = tp["name"]
            tp["name"] = f"T{nxt}"
            nxt += 1
            if gone_n4 and n4:
                renamed[f"L{gone_n4}:{old}"] = f"L{n4}:{tp['name']}"
    taps = [t for t in taps_a + taps_b if t]
    if taps:
        new["taps"] = taps
        new["tap_next"] = nxt
    else:
        new.pop("taps", None)
    if not new["inline"]:
        new.pop("inline", None)
    ia, ib = pair["a"], pair["b"]
    keep_i, gone_i = (ia, ib) if keep == "a" else (ib, ia)
    lines[keep_i] = new
    del lines[gone_i]
    index = keep_i - (1 if gone_i < keep_i else 0)
    archive = piping.setdefault(JOINED, [])
    archive.append({"date": when, "by": who, "into": n4 or kept_label, "valve": valve, "record": copy.deepcopy(gone)})
    del archive[:-JOINED_MAX]
    moved, changed = [], {"piping"}
    if gone_n4 and n4:
        old_new = dict(renamed)
        old_new[f"L{gone_n4}"] = f"L{n4}"
        for key, data in (others or {}).items():
            found = []
            _replace_refs(data, old_new, key, found)
            if found:
                changed.add(key)
                moved += found
    message = _("{gone} and {kept} are one line now, through {valve}: {kept} kept, {gone} deleted (its number is retired)").format(
        gone=gone_label, kept=kept_label, valve=valve)
    if renamed:
        message += " — " + _("taps renamed: {pairs}").format(pairs=", ".join(f"{k} → {v}" for k, v in renamed.items()))
    if moved:
        message += " — " + _("references moved: {n}").format(n=len(moved))
    return {"index": index, "kept": kept_label, "gone": gone_label, "renamed": renamed, "moved": moved, "changed": changed, "message": message}


def differs(piping: dict, pair: dict) -> str | None:
    """0.15.32: why the two lines of a valve are really two (where the pipe class or the service changes the valve
    stays between two lines — a spec break): the reason, or None when nothing written says so."""
    lines = piping.get("lines", []) or []
    a, b = lines[pair["a"]], lines[pair["b"]]
    for key, what in (("pipe_class", _("pipe class")), ("service", _("service"))):
        va, vb = str(a.get(key) or "").strip(), str(b.get(key) or "").strip()
        if va and vb and va != vb:
            return _("{what} {a} → {b}").format(what=what, a=va, b=vb)
    return None


def join_all(db, pfd: dict, piping: dict, others: dict, when: str = "", who: str = "") -> dict:
    """0.15.32: every valve between two lines joined at once, the first line (the one that reaches the valve, upstream)
    kept — but not where the pipe class or the service changes (differs). Pairs are found again after every join (the indexes move).
    Returns {joined: [result of join], kept_apart: [(valve, reason)], changed: {model keys}}."""
    done, apart, changed = [], [], set()
    seen = set()
    while True:
        todo = [p for p in pairs(db, pfd, piping) if (p["typical"], p["valve"]) not in seen]
        if not todo:
            break
        p = todo[0]
        seen.add((p["typical"], p["valve"]))
        why = differs(piping, p)
        if why:
            apart.append((p["valve"], why))
            continue
        r = join(db, pfd, piping, others, p, "a", when=when, who=who)
        done.append(r)
        changed |= r["changed"]
    return {"joined": done, "kept_apart": apart, "changed": changed}
