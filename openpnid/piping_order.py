"""0.15.23 — the order along a line: its in-line objects and its taps as one sequence (point 15 of the list).

The piping model writes the order in two places: 'inline' lists the in-line objects in the order of the flow (from 'from' to 'to'),
each tap says after which in-line object it sits ('after'; without it, before the first one) and the taps of the same stretch
follow the order of the rows of 'taps'. Here they are read as one sequence and written back from it:

    sequence(line)        [{kind: inline | tap, index: in 'inline' / 'taps', ref}] in the order along the line
    write(line, seq)      'inline', the 'after' of the taps and the order of the rows of 'taps' from a sequence
    move(line, k, step)   element k one place up (-1) or down (+1): only that element moves — the taps keep their place when an
                          in-line object passes them (decision: ), a tap that passes an in-line object
                          changes its 'after'
    place(line, kind, index, after)   an element just added (at the end of its list) put after element `after` of the others
                          (-1: at the start, right after 'from'; None: at the end, right before 'to')

A tap whose 'after' names nothing of 'inline' (a file changed by hand) is read at the start, and written so.

0.15.28 (points 19 and 20 of the list, 4/12):
    remove(line, k)       element k taken off the line: an in-line object leaves 'inline' (the line closes over it, the taps after
                          it are then after the one before), a tap leaves 'taps' (its name is not given again: tap_next)
    to_inline(line, k)    the object on tap k put IN the line at the same place: the tap goes, the object enters 'inline' there
"""
from __future__ import annotations


def sequence(ln: dict) -> list[dict]:
    inline = [x for x in ln.get("inline") or []] if isinstance(ln.get("inline"), list) else []
    taps = [t for t in ln.get("taps") or []] if isinstance(ln.get("taps"), list) else []
    keys = [str(x) for x in inline]
    seg: dict[int, list[dict]] = {}
    for i, t in enumerate(taps):
        after = str(t.get("after") or "") if isinstance(t, dict) else ""
        k = keys.index(after) + 1 if after in keys else 0
        seg.setdefault(k, []).append({"kind": "tap", "index": i, "ref": t})
    out = list(seg.get(0, []))
    for k, x in enumerate(inline, start=1):
        out.append({"kind": "inline", "index": k - 1, "ref": x})
        out += seg.get(k, [])
    return out


def write(ln: dict, seq: list[dict]) -> None:
    inline, taps, last = [], [], None
    for e in seq:
        if e["kind"] == "inline":
            inline.append(e["ref"])
            last = e["ref"]
        else:
            t = e["ref"]
            if isinstance(t, dict):
                t = dict(t)
                if last is None:
                    t.pop("after", None)
                else:
                    t["after"] = last
            taps.append(t)
    if inline:
        ln["inline"] = inline
    else:
        ln.pop("inline", None)
    if taps:
        ln["taps"] = taps
    else:
        ln.pop("taps", None)


def move(ln: dict, k: int, step: int) -> bool:
    """Element k of the sequence one place up (step -1) or down (+1). False when it cannot move (the first up, the last down)."""
    seq = sequence(ln)
    j = k + step
    if not (0 <= k < len(seq)) or not (0 <= j < len(seq)) or step not in (-1, 1):
        return False
    seq[k], seq[j] = seq[j], seq[k]
    write(ln, seq)
    return True


def place(ln: dict, kind: str, index: int, after: int | None) -> None:
    """The element `kind`/`index` (just appended to its list) put right after element `after` of the sequence without it."""
    seq = sequence(ln)
    me = next((e for e in seq if e["kind"] == kind and e["index"] == index), None)
    if me is None:
        return
    rest = [e for e in seq if e is not me]
    at = len(rest) if after is None or after >= len(rest) else max(after + 1, 0)
    rest.insert(at, me)
    write(ln, rest)


def between(ln: dict, ref) -> tuple[str, str]:
    """What stands on the two sides of an element along the line (the tag of an in-line object, the name of a tap with what it carries, an
    end of the line): the element is given by its own record (a tap) or its tag."""
    seq = sequence(ln)
    names = [str(ln.get("from") or "?")] + [str(e["ref"]) if e["kind"] == "inline" else
                                            " ".join(x for x in (str((e["ref"] or {}).get("name") or "tap"), str((e["ref"] or {}).get("item") or "")) if x)
                                            if isinstance(e["ref"], dict) else "tap" for e in seq] + [str(ln.get("to") or "?")]
    item = str(ref.get("item") or "") if isinstance(ref, dict) else str(ref)
    k = next((i for i, e in enumerate(seq) if (isinstance(e["ref"], dict) and str(e["ref"].get("item") or "") == item) or
              (e["kind"] == "inline" and str(e["ref"]) == item)), None)
    return ("?", "?") if k is None else (names[k], names[k + 2])


def labels(ln: dict) -> list[str]:
    """What each element of the sequence is, for a menu 'after…': the tag of an in-line object, 'tap T2 (drain) 30010HV002'."""
    out = []
    for e in sequence(ln):
        if e["kind"] == "inline":
            out.append(str(e["ref"]))
        else:
            t = e["ref"] if isinstance(e["ref"], dict) else {}
            out.append(" ".join(x for x in (f"tap {t.get('name') or 'new'}", f"({t['role']})" if t.get("role") else "", str(t.get("item") or "")) if x))
    return out


def remove(ln: dict, k: int):
    """Element k of the sequence off the line; returns it ({kind, index, ref}) or None when k is not an element."""
    seq = sequence(ln)
    if not (0 <= k < len(seq)):
        return None
    gone = seq.pop(k)
    write(ln, seq)
    return gone


def to_inline(ln: dict, k: int):
    """The object on tap k (a tap with an 'item') put in the line at the place of the tap; returns the object, or None when element k
    is not a tap that carries an object."""
    seq = sequence(ln)
    if not (0 <= k < len(seq)) or seq[k]["kind"] != "tap" or not isinstance(seq[k]["ref"], dict):
        return None
    item = str(seq[k]["ref"].get("item") or "").strip()
    if item in ("", "-"):
        return None
    seq[k] = {"kind": "inline", "index": -1, "ref": item}
    write(ln, seq)
    return item
