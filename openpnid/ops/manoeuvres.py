"""0.15.48 (point 49a of the list) — manoeuvres on the
model that do not spoil the P&ID, and what an AI needs to make them: find a tag from a short name, generate the drawing.

    inline_move   an object in a line goes before / after another element of the same line, or swaps with another one; the
                  next Generate adjusts the drawing (pid/relayout.py: two objects that exchanged places exchange their centres,
                  otherwise the object moved is placed again on its line and the pieces that changed are rerouted)
    find          'XV05', 'xv-5', 'XV 005', a client tag or words of the name -> the tags that answer (all of them: ask the user)
    generate      what the button Generate of the dashboard does for the P&ID: the models changed since their Load are loaded,
                  then the PFD drawing and the P&ID are written (the layout of draw.io is kept)

The model never writes into the .drawio: the Generate compares the order drawn with the order of the model.
"""
from __future__ import annotations

import copy
import re

from .. import piping_order as po
from ..i18n import _
from .core import LOAD_ORDER, OpError, op
from .fixes import _line_name

SHORT_TAG_RE = re.compile(r"^\s*(?:(\d{2,5})\s*[-_. ]?\s*)?([A-Za-z]{1,6})\s*[-_. ]?\s*(\d{1,3})\s*$")


# ------------------------------------------------------------------------------------------------------------- find
@op("find", "read", "0.15.48: the tags that answer a short name or words: 'XV05', 'xv-5', 'XV 005', '010XV005', a client tag, or words of the "
                    "name / description ('feed valve'). Returns every match: when there are several, ask the user which one — never guess "
                    "a tag. When the class does not fit the user's words (a 'flow meter TT03': TT is a temperature transmitter), ask first.",
    group="read", params={"text": {"type": "string", "description": "what the user wrote: a short tag, a client tag, words of the name"}},
    required=("text",))
def find(ws, p, preview):
    text = str(p["text"] or "").strip()
    if not text:
        raise OpError("empty", _("write a tag, a short tag (XV05) or words of the name"))
    rows = ws.db.rows("SELECT t.tag15p, t.status, se.id, se.class_code, se.name, se.service, se.tag_client, se.role, e.name AS equipment, e.typical_code, e.n "
                      "FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
                      "WHERE se.status = 'active' AND e.status = 'active' ORDER BY t.tag15p")
    hits, how = [], ""
    up = text.upper().replace(" ", "")
    exact = [r for r in rows if r["tag15p"] == up or (r["tag_client"] or "").upper().replace(" ", "") == up]
    if exact:
        hits, how = exact, "tag"
    else:
        m = SHORT_TAG_RE.match(text)
        if m:
            unit, letters, num = m[1] or "", m[2].upper(), int(m[3])
            for r in rows:
                tm = re.match(r"^(\d{5})([A-Z]{2,6})(\d{3})$", r["tag15p"])
                if tm and tm[2] == letters and int(tm[3]) == num and (not unit or tm[1].endswith(unit)):
                    hits.append(r)
            how = "short tag"
        if not hits:
            words = [w for w in re.split(r"\s+", text.lower()) if w]
            hits = [r for r in rows if all(w in " ".join(str(x or "") for x in (r["name"], r["service"], r["tag_client"], r["role"])).lower() for w in words)]
            how = "words"
    out = [{"tag": r["tag15p"], "class": r["class_code"], "name": r["name"], "description": r["service"] or "", "client_tag": r["tag_client"] or "",
            "equipment": r["equipment"], **({"typical": r["typical_code"], "instance": r["n"], "role": r["role"]} if r["typical_code"] else {})} for r in hits[:50]]
    note = ""
    if len(out) > 1:
        note = _("{n} items answer '{text}': ask the user which one").format(n=len(out), text=text)
    elif not out:
        note = _("nothing answers '{text}': ask the user for the tag (operation equipment lists them)").format(text=text)
    return {"data": {"matches": out, "by": how, "note": note}}


# ------------------------------------------------------------------------------------------------------------- inline_move
def _line_of(ws, ref: str, line: str | None, index: int | None) -> tuple[int, dict]:
    lines = ws.data("piping").get("lines", []) or []
    if index is not None:
        if not (0 <= index < len(lines)) or not isinstance(lines[index], dict):
            raise OpError("unknown_line", _("there is no line at row {n} of the piping model").format(n=index))
        return index, lines[index]
    found = []
    for i, ln in enumerate(lines):
        if not isinstance(ln, dict):
            continue
        refs = [str(x) for x in ln.get("inline") or []] + [str(t.get("item")) for t in ln.get("taps") or [] if isinstance(t, dict) and t.get("item")]
        if ref in refs:
            found.append((i, ln))
    if line:
        want = str(line).strip().upper().lstrip("L").lstrip("0")
        found = [(i, ln) for i, ln in found if str(ln.get("number") or "").lstrip("0") == want or str(ln.get("local") or "").upper().lstrip("L") == want]
    if not found:
        raise OpError("not_on_a_line", _("{ref} is not in a line of the piping model (in-line objects: operation describe; to put it in one: connect)").format(ref=ref))
    if len(found) > 1:
        raise OpError("several_lines", _("{ref} is on {n} lines: give line").format(ref=ref, n=len(found)))
    return found[0]


def _key(e: dict) -> str:
    if e["kind"] == "inline":
        return str(e["ref"])
    t = e["ref"] if isinstance(e["ref"], dict) else {}
    return str(t.get("item") or t.get("name") or "")


def _find(seq: list, ref: str) -> int | None:
    for k, e in enumerate(seq):
        if _key(e) == ref or (e["kind"] == "tap" and isinstance(e["ref"], dict) and ref in (e["ref"].get("name"), f"tap:{e['ref'].get('name')}")):
            return k
    return None


def drawing_effect(old: list, new: list) -> str:
    """What the next Generate does to the drawing for an order `old` -> `new` (the keys of the elements), in words."""
    diff = [i for i in range(min(len(old), len(new))) if old[i] != new[i]]
    if not diff:
        return _("the order does not change: nothing to do")
    if len(diff) == 2 and old[diff[0]] == new[diff[1]] and old[diff[1]] == new[diff[0]]:
        return _("in the drawing {a} and {b} exchange their places; the rest of the line does not move").format(a=old[diff[0]], b=old[diff[1]])
    return _("in the drawing the object moved is placed again on the line between its new neighbours, and the pieces of line that change are "
             "rerouted; the rest of the line does not move")


@op("inline_move", "write", "0.15.48: moves an object along its line — before or after another element of the same line (an in-line object, or a tap by "
                            "its name or the tag of what it carries), or swaps it with another in-line object of the line. Taps keep their place. "
                            "The next Generate adjusts the P&ID without a zig-zag (two objects that exchange places exchange their centres; "
                            "otherwise the object is placed again between its new neighbours). Then run generate.", group="build",
    params={"tag": {"type": "string", "description": "the object to move (its tag; in a typical CODE.role)"},
            "before": {"type": "string", "description": "the element it goes before"},
            "after": {"type": "string", "description": "the element it goes after"},
            "swap_with": {"type": "string", "description": "the in-line object it exchanges places with"},
            "line": {"type": "string", "description": "the line (number, or L7 in a typical) when the object is on more than one"},
            "line_index": {"type": "integer", "description": "the row of the line in the piping model (the dashboard)"}},
    required=("tag",))
def inline_move(ws, p, preview):
    ref = str(p["tag"]).strip()
    how = [k for k in ("before", "after", "swap_with") if str(p.get(k) or "").strip()]
    if len(how) != 1:
        raise OpError("bad_request", _("give one of before, after, swap_with"))
    other = str(p[how[0]]).strip()
    r = ws.tag_row(ref) if re.match(r"^\d{5}[A-Z]{2,6}\d{3}$", ref) else None
    if r is not None and r["typical_code"]:
        raise OpError("instance_line", _("{tag} is an object of the instance of the typical {code}: change the typical — {code}.{role}").format(
            tag=ref, code=r["typical_code"], role=r["role"]))
    i, ln = _line_of(ws, ref, p.get("line"), p.get("line_index"))
    seq = po.sequence(ln)
    k = _find(seq, ref)
    j = _find(seq, other)
    if k is None or seq[k]["kind"] != "inline":
        raise OpError("not_inline", _("{ref} is not an in-line object of {line}").format(ref=ref, line=_line_name(ln, i)))
    if j is None:
        raise OpError("not_same_line", _("{other} is not on {line}, where {ref} is: they are not on the same line").format(other=other, line=_line_name(ln, i), ref=ref))
    if j == k:
        raise OpError("same", _("{ref} and {other} are the same element").format(ref=ref, other=other))
    old = [_key(e) for e in seq]
    if how[0] == "swap_with":
        if seq[j]["kind"] != "inline":
            raise OpError("not_inline", _("{other} is a tap: a tap keeps its place — move the object before or after it").format(other=other))
        seq[k], seq[j] = seq[j], seq[k]
    else:
        me = seq.pop(k)
        j = _find(seq, other)
        seq.insert(j if how[0] == "before" else j + 1, me)
    new = [_key(e) for e in seq]
    name = _line_name(ln, i)
    changes = [_("{line}: {old} → {new}").format(line=name, old=" · ".join(old), new=" · ".join(new))]
    if old == new:
        return {"changes": [_("{line}: {ref} is already there").format(line=name, ref=ref)], "data": {"order": new}}
    effect = drawing_effect([x for x in old if x in new], new)
    changes.append(effect)
    if preview:
        return {"changes": changes, "data": {"order": new, "line_index": i}}
    po.write(ln, seq)
    ws.save("piping", _("{ref} moved along {line}").format(ref=ref, line=name))
    ws.load("piping")
    return {"changes": changes, "data": {"order": new, "line_index": i, "drawing": effect}}


# ------------------------------------------------------------------------------------------------------------- generate
@op("generate", "write", "0.15.48: what the button Generate of the dashboard does for the P&ID: the models changed since their Load are loaded (in "
                         "the order of the chain), then the drawings asked are written (default the PFD and the P&ID). A BFD or a "
                         "PFD that has no entry in its model yet gets one. The layout drawn in draw.io is kept; what a "
                         "manoeuvre changed is adjusted. Nothing else is changed in the models. Tell the user to close the drawing in draw.io first: an open "
                         "draw.io saves its old copy over the new one.", group="build",
    params={"what": {"type": "string", "enum": ["pid", "pfd", "both", "bfd", "all"], "description": "default both (the PFD drawing, then the P&ID); all: the BFD too"}})
def generate(ws, p, preview):
    from ..webui import actions
    what = p.get("what") or "both"
    if what not in ("pid", "pfd", "both", "bfd", "all"):
        raise OpError("bad_request", _("what is pid, pfd, both, bfd or all"))
    todo = [k for k in LOAD_ORDER if k in ws.models.files and ws.models.files[k].path.exists()
            and ws.db.changed_since_load({"bal": "BAL", "ctrl": "CTRL"}.get(k, k.upper()), ws.models.files[k].path)]
    cmds = (["bfd"] if what in ("bfd", "all") else []) + (["pfd"] if what in ("pfd", "both", "all") else []) + (["pid"] if what in ("pid", "both", "all") else [])
    first = []
    from .. import diagrams as dg
    for kind in [c for c in cmds if c != "pid"]:                        # 0.15.86 (point 69): a new project has no entry yet
        code = dg.missing(ws.db, ws.data(kind), kind.upper())
        if code is None:
            continue
        data = copy.deepcopy(ws.data(kind)) if preview else ws.data(kind)
        first.append(dg.add(data, kind.upper(), code))
        if not preview:
            ws.save(kind, first[-1])
            if kind not in todo:
                todo = [k for k in LOAD_ORDER if k in todo or k == kind]
    changes = first + [_("Load of the {model} model").format(model=k) for k in todo] + [_("{drawing} written").format(drawing="P&ID" if c == "pid" else c.upper()) for c in cmds]
    warn = [_("close the drawing in draw.io before: an open draw.io keeps its old copy and saves it over the new one")]
    if preview:
        return {"changes": changes, "warnings": warn}
    if todo:
        ws.load(*todo, partial_ok=True)
    out = {}
    paths = {k: str(mf.path.relative_to(ws.root).as_posix()) for k, mf in ws.models.files.items()}
    for c in cmds:
        act = next((a for a in ws.models.forms["actions"] if a["id"] == c), None)
        if act is None:
            raise OpError("no_command", c)
        db = ws.db
        ws.close()
        code, text, _secs = actions.run(db, act["cmd"], paths)
        ws.open()
        lines = [x for x in (text or "").splitlines() if x.strip()]
        out[c] = {"code": code, "output": lines[-20:]}
        if code == dg.NOTHING_DRAWN:
            changes = [x for x in changes if x != _("{drawing} written").format(drawing=c.upper())]
            warn.append(lines[-1] if lines else c)
            continue
        if code != 0:
            raise OpError("generate_failed", _("the {drawing} was not written:\n{output}").format(drawing=c.upper(), output="\n".join(lines[-12:])), {"output": lines})
    return {"changes": changes, "data": out, "warnings": warn}


# ------------------------------------------------------------------------------------------------------------- 49b (0.15.49)
def _line_by_name(ws, text: str) -> tuple[int, dict]:
    """A line of the piping model from its number ('12', '0012', 'L0012'), its row (#3) or, in a typical, CODE:L7."""
    lines = ws.data("piping").get("lines", []) or []
    t = str(text or "").strip()
    if t.startswith("#") and t[1:].isdigit() and int(t[1:]) < len(lines):
        return int(t[1:]), lines[int(t[1:])]
    code, sep, local = t.rpartition(":")
    for i, ln in enumerate(lines):
        if not isinstance(ln, dict):
            continue
        if sep and ln.get("typical") == code and str(ln.get("local") or "").upper() == local.upper():
            return i, ln
        num = str(ln.get("number") or "")
        if not sep and num and num.lstrip("0") == t.upper().lstrip("L").lstrip("0"):
            return i, ln
    if t.upper().lstrip("L").isdigit():
        n = int(t.upper().lstrip("L"))
        row = ws.db.rows("SELECT from_ref, to_ref FROM line WHERE number = ? AND status = 'active'", (n,))
        if row:
            for i, ln in enumerate(lines):
                if isinstance(ln, dict) and not ln.get("typical") and str(ln.get("from")) == row[0]["from_ref"] and str(ln.get("to")) == row[0]["to_ref"]:
                    return i, ln
    raise OpError("unknown_line", _("there is no line '{line}' (a number, L0012, or CODE:L7 for a line of a typical)").format(line=text))


def _place_at(ln: dict, ref: str, before: str | None, after: str | None) -> None:
    """An in-line object put in a line: right before / after an element of it, else at the end (right before 'to')."""
    ln.setdefault("inline", []).append(ref)
    seq = po.sequence(ln)
    me = next(k for k, e in enumerate(seq) if e["kind"] == "inline" and str(e["ref"]) == ref and e["index"] == len(ln["inline"]) - 1)
    rest = seq[:me] + seq[me + 1:]
    target = before or after
    if target:
        j = _find(rest, target)
        if j is None:
            raise OpError("not_same_line", _("{other} is not on that line").format(other=target))
        rest.insert(j if before else j + 1, seq[me])
    else:
        rest.append(seq[me])
    po.write(ln, rest)


@op("inline_transfer", "write", "0.15.49: moves an in-line object from its line to another line (from the discharge to the recirculation, say), before "
                                "or after an element of the new line, or at its end. The old line closes over the place it leaves (its taps stay); "
                                "at the next Generate the object is placed again on its new line and the pieces that changed are rerouted. Then generate.",
    group="build",
    params={"tag": {"type": "string", "description": "the in-line object (a tag; in a typical CODE.role)"},
            "to_line": {"type": "string", "description": "the new line: number (12, L0012) or, in a typical, CODE:L7"},
            "before": {"type": "string"}, "after": {"type": "string"}},
    required=("tag", "to_line"))
def inline_transfer(ws, p, preview):
    ref = str(p["tag"]).strip()
    r = ws.tag_row(ref) if re.match(r"^\d{5}[A-Z]{2,6}\d{3}$", ref) else None
    if r is not None and r["typical_code"]:
        raise OpError("instance_line", _("{tag} is an object of the instance of the typical {code}: change the typical — {code}.{role}").format(
            tag=ref, code=r["typical_code"], role=r["role"]))
    i, ln = _line_of(ws, ref, None, None)
    j, ln2 = _line_by_name(ws, p["to_line"])
    if i == j:
        raise OpError("same_line", _("{ref} is already on that line: inline_move moves it along it").format(ref=ref))
    if (ln.get("typical") or None) != (ln2.get("typical") or None):
        raise OpError("not_same_typical", _("an object of a typical moves only between lines of the same typical, a plain one between plain lines"))
    seq = po.sequence(ln)
    k = _find(seq, ref)
    if k is None or seq[k]["kind"] != "inline":
        raise OpError("not_inline", _("{ref} is not an in-line object of {line}").format(ref=ref, line=_line_name(ln, i)))
    before = [_key(e) for e in seq]
    work1, work2 = (dict(ln), dict(ln2)) if preview else (ln, ln2)
    if preview:
        work1["inline"], work2["inline"] = list(ln.get("inline") or []), list(ln2.get("inline") or [])
        work1["taps"], work2["taps"] = [dict(t) for t in ln.get("taps") or []], [dict(t) for t in ln2.get("taps") or []]
    po.remove(work1, _find(po.sequence(work1), ref))
    _place_at(work2, ref, (p.get("before") or "").strip() or None, (p.get("after") or "").strip() or None)
    n1, n2 = _line_name(ln, i), _line_name(ln2, j)
    changes = [_("{line}: {old} → {new}").format(line=n1, old=" · ".join(before), new=" · ".join(_key(e) for e in po.sequence(work1)) or "—"),
               _("{line}: → {new}").format(line=n2, new=" · ".join(_key(e) for e in po.sequence(work2))),
               _("in the drawing {ref} is placed again on {line}, between its new neighbours; the pieces of the two lines that change are rerouted").format(ref=ref, line=n2)]
    if preview:
        return {"changes": changes}
    ws.save("piping", _("{ref} moved from {a} to {b}").format(ref=ref, a=n1, b=n2))
    ws.load("piping")
    return {"changes": changes}


def _mounted_on(ws, ref: str, typical: str | None) -> str | None:
    """0.15.59: where an object is mounted (HOST:N, or a tap of a line) — a plain tag, or CODE.role / role in a typical; None: nowhere."""
    if typical:
        role = ref.split(".", 1)[1] if ref.startswith(typical + ".") else ref
        t = next((t for t in ws.data("pfd").get("typicals", []) or [] if isinstance(t, dict) and t.get("code") == typical), {})
        rec = next((x for x in t.get("sub", []) or [] if isinstance(x, dict) and x.get("role") == role), {})
        if str(rec.get("mounted_on") or "").strip():
            return f"{typical}.{rec['mounted_on']}"
        names = {f"{typical}.{role}", role}
    else:
        for e in ws.data("pfd").get("equipment", []) or []:
            for x in e.get("sub", []) or [] if not e.get("typical") else []:
                if isinstance(x, dict) and x.get("tag") == ref and str(x.get("mounted_on") or "").strip():
                    return str(x["mounted_on"]).strip()
        names = {ref}
    for i, ln in enumerate(ws.data("piping").get("lines", []) or []):
        if isinstance(ln, dict) and (ln.get("typical") or None) == (typical or None):
            for tp in ln.get("taps") or []:
                if isinstance(tp, dict) and str(tp.get("item") or "") in names:
                    return _("{line}, tap {tap}").format(line=_line_name(ln, i), tap=tp.get("name") or "?")
    return None


@op("inline_add", "write", "0.15.49: puts an in-line object (a valve, a filter, an in-line instrument that is on no line yet) into a line, right "
                           "before or after an element of it (an in-line object, a tap by its name or the tag of what it carries), or at its end. "
                           "The next Generate draws it on the line, between its neighbours. Then generate. A mounted object is refused "
                           "(mounted): Disconnect it first.", group="build",
    params={"tag": {"type": "string"}, "line": {"type": "string", "description": "number (12, L0012) or CODE:L7"},
            "before": {"type": "string"}, "after": {"type": "string"}},
    required=("tag", "line"))
def inline_add(ws, p, preview):
    ref = str(p["tag"]).strip()
    j, ln = _line_by_name(ws, p["line"])
    for i, other in enumerate(ws.data("piping").get("lines", []) or []):
        if isinstance(other, dict) and ref in [str(x) for x in other.get("inline") or []]:
            raise OpError("already_on_a_line", _("{ref} is already on {line}: inline_transfer moves it to another line").format(ref=ref, line=_line_name(other, i)))
    mounted = _mounted_on(ws, ref, ln.get("typical"))         # 0.15.59 (point 56): a mounted object is not put in a line
    if mounted:
        raise OpError("mounted", _("{ref} is mounted on {host} — Disconnect it first, then put it in the line").format(ref=ref, host=mounted))
    if not ln.get("typical"):
        cls = ws.db.scalar("SELECT se.class_code FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE t.tag15p = ? AND se.status = 'active'", (ref,))
        if cls is None:
            raise OpError("unknown_tag", _("'{tag}' is not the tag of a loaded item").format(tag=ref))
        if cls not in set(ws.db.catalog.get("inline_classes", [])):
            raise OpError("not_inline", _("{tag} ({cls}) is not an in-line class: connect it with its nozzles, or mount it").format(tag=ref, cls=cls))
    work = ln if not preview else {**ln, "inline": list(ln.get("inline") or []), "taps": [dict(t) for t in ln.get("taps") or []]}
    _place_at(work, ref, (p.get("before") or "").strip() or None, (p.get("after") or "").strip() or None)
    name = _line_name(ln, j)
    changes = [_("{line}: → {new}").format(line=name, new=" · ".join(_key(e) for e in po.sequence(work)))]
    if preview:
        return {"changes": changes}
    ws.save("piping", _("{ref} put in {line}").format(ref=ref, line=name))
    ws.load("piping")
    return {"changes": changes}


@op("mount_move", "write", "0.15.49: moves a mounted object (an instrument, a drain valve, a cap) from where it is to another nozzle, to a tap of a "
                           "line or from a tap to a nozzle, in one step (before: Disconnect, then Mount). At the next Generate it is placed again "
                           "next to what carries it now. An object of a typical (CODE.role) moves inside its typical, for every instance "
                           "(CODE.host:N, CODE:L1, CODE:L1:T1). 0.16.62 (#50): a tap without a role that it leaves empty is removed from its "
                           "line (keep_tap: true keeps it open); a tap with a role of its own (drain, vent, sample, flush) stays.", group="build",
    params={"item": {"type": "string", "description": "tag of the mounted object; in a typical CODE.role"},
            "on": {"type": "string", "description": "HOST:nozzle | L0012 (a new tap on line 0012) | L0012:T1 (that open tap); in a typical CODE.host:N | CODE:L1 | CODE:L1:T1"},
            "keep_tap": {"type": "boolean", "description": "keep the tap the object leaves, open (default: a tap without a role is removed)"}},
    required=("item", "on"))
def mount_move(ws, p, preview):
    import copy
    from . import connections as cn
    from . import typ_mount
    tag, on = str(p["item"]).strip(), str(p["on"]).strip()
    if typ_mount.item_of(ws.data("pfd"), tag):            # 0.16.28 (plan 28/12 §0ter): inside a typical
        return _typ_mount_move(ws, tag, on, preview)
    r = ws.tag_row(tag)
    if r is None or r["status"] != "active":
        raise OpError("unknown_tag", _("'{tag}' is not the tag of a loaded item").format(tag=tag))
    if r["typical_code"]:
        raise OpError("instance", _("{tag} is an object of an instance of {code}: it moves in the typical, for every instance — mount_move item={code}.{role}").format(
            tag=tag, code=r["typical_code"], role=r["role"]))
    pfd, piping = (copy.deepcopy(ws.data("pfd")), copy.deepcopy(ws.data("piping"))) if preview else (ws.data("pfd"), ws.data("piping"))
    was = None
    for e in pfd.get("equipment", []) or []:
        for s in e.get("sub", []) or [] if not e.get("typical") else []:
            if isinstance(s, dict) and s.get("tag") == tag and s.get("mounted_on"):
                was = s.pop("mounted_on")
                s.pop("mounted_side", None)             # 0.15.55
    keys = {"pfd"} if was else set()
    left = None                                             # 0.16.62 (#50): the tap left empty, (line, tap)
    if was is None:
        for i, ln in enumerate(piping.get("lines", []) or []):
            for t in (ln.get("taps") or []) if isinstance(ln, dict) else []:
                if isinstance(t, dict) and str(t.get("item") or "") == tag:
                    t.pop("item", None)
                    was = _("{line}, tap {tap}").format(line=_line_name(ln, i), tap=t.get("name") or "?")
                    keys.add("piping")
                    left = (ln, t, _line_name(ln, i))
    if was is None:
        raise OpError("not_mounted", _("{tag} is not mounted on anything: use mount").format(tag=tag))
    m = cn.parse_mount(ws.db, tag, on)
    if not m:
        raise OpError("not_a_mount", _("{item} on {on} is not a mount: the object is not made to be mounted there").format(item=tag, on=on))
    changes = [_("{tag} leaves {was}").format(tag=tag, was=was), _("{tag} mounted on {on}").format(tag=tag, on=on),
               _("in the drawing {tag} is placed again next to what carries it now").format(tag=tag)]
    if left is not None:
        ln0, t0, lname = left
        head, _sep, tail = on.rpartition(":")
        same = bool(t0.get("name")) and tail.upper() == str(t0.get("name")).upper() and \
            head.upper().lstrip("L").lstrip("0") == str(ln0.get("number") or "").upper().lstrip("L").lstrip("0")
        from ..piping import TAP_END_ROLES
        if t0.get("role") in TAP_END_ROLES:                 # made for a purpose (drain, vent…): it stays; 'instrument'/'spare' came with the object
            changes.append(_("the tap {tap} of {line} ({role}) stays, open").format(tap=t0.get("name") or "?", line=lname, role=t0["role"]))
        elif p.get("keep_tap") or same:
            changes.append(_("the tap {tap} of {line} stays, open").format(tap=t0.get("name") or "?", line=lname))
        else:
            from .. import piping_order as po
            k = next((n for n, e in enumerate(po.sequence(ln0)) if e["kind"] == "tap" and e["ref"] is t0), None)
            if k is not None:
                po.remove(ln0, k)
                changes.append(_("the tap {tap} of {line}, left empty, is removed (keep_tap: true keeps it)").format(tap=t0.get("name") or "?", line=lname))
    if preview:
        return {"changes": changes}
    for k in ("pfd", "piping"):
        if k in keys:
            ws.save(k, _("{tag} taken off {was}").format(tag=tag, was=was))
    ws.load(*[k for k in ("pfd", "piping") if k in keys])
    r2 = cn.mount(ws.db, ws.data("pfd"), ws.data("piping"), m)
    if r2.get("pfd_changed"):
        ws.save("pfd", _("components of {tag} for the mount").format(tag=tag))
    ws.save(r2["model"], _("mount {tag}").format(tag=tag))
    ws.load(*sorted({r2["model"]} | ({"pfd"} if r2.get("pfd_changed") else set()), key=LOAD_ORDER.index))
    return {"changes": changes[:1] + [r2["message"]] + changes[2:]}


def _typ_mount_move(ws, ref: str, on: str, preview: bool):
    """0.16.28: an object of a typical leaves where it is mounted in the typical and is mounted on `on`, inside the same typical."""
    import copy
    from . import connections as cn
    from . import typ_mount
    pfd, piping = copy.deepcopy(ws.data("pfd")), copy.deepcopy(ws.data("piping"))
    m = typ_mount.parse(ws.db, pfd, ref, on)
    item = m["item"]
    was, keys = typ_mount.take_off(pfd, piping, item["typical"], item["role"])
    if was is None:
        raise OpError("not_mounted", _("{tag} is not mounted on anything: use mount").format(tag=item["tag"]))
    r = cn.mount(ws.db, pfd, piping, m)                       # on a copy first: a refusal writes nothing
    changes = [_("{tag} leaves {was}").format(tag=item["tag"], was=was), r["message"],
               _("in the drawing {tag} is placed again next to what carries it now").format(tag=item["tag"])]
    if preview:
        return {"changes": changes}
    typ_mount.take_off(ws.data("pfd"), ws.data("piping"), item["typical"], item["role"])      # as a plain object: off, loaded, then on
    for k in sorted(keys, key=LOAD_ORDER.index):
        ws.save(k, _("{tag} taken off {was}").format(tag=item["tag"], was=was))
    ws.load(*sorted(keys, key=LOAD_ORDER.index))
    r = cn.mount(ws.db, ws.data("pfd"), ws.data("piping"), m)
    keys2 = {r["model"]} | ({"pfd"} if r.get("pfd_changed") else set())
    for k in sorted(keys2, key=LOAD_ORDER.index):
        ws.save(k, _("mount {tag}").format(tag=item["tag"]))
    ws.load(*sorted(keys2, key=LOAD_ORDER.index))
    return {"changes": changes}


@op("tap_delete", "write", "0.16.62 (#50): removes an empty tap from a line (nothing mounted on it); its name is not given again. At the next "
                           "Generate the dot goes and the rest of the line stays where it is. A tap that carries an object is refused: mount_move or "
                           "Disconnect it first.", group="remove",
    params={"line": {"type": "string", "description": "number (12, L0012) or, in a typical, CODE:L1"},
            "tap": {"type": "string", "description": "name of the tap (T2)"}},
    required=("line", "tap"))
def tap_delete(ws, p, preview):
    from .. import piping_order as po
    j, ln = _line_by_name(ws, p["line"])
    name = _line_name(ln, j)
    want = str(p["tap"]).strip().upper()
    seq = po.sequence(ln)
    k = next((n for n, e in enumerate(seq) if e["kind"] == "tap" and isinstance(e["ref"], dict)
              and str(e["ref"].get("name") or "").upper() == want), None)
    if k is None:
        names = [str(e["ref"].get("name")) for e in seq if e["kind"] == "tap" and isinstance(e["ref"], dict) and e["ref"].get("name")]
        raise OpError("unknown_tap", _("{line} has no tap {tap} (taps: {taps})").format(line=name, tap=p["tap"], taps=", ".join(names) or "-"))
    t = seq[k]["ref"]
    if str(t.get("item") or "").strip() not in ("", "-"):
        raise OpError("tap_in_use", _("{object} is mounted on the tap {tap} of {line}: mount_move it elsewhere or Disconnect it first").format(
            object=t["item"], tap=t.get("name"), line=name))
    changes = [_("the tap {tap} of {line} is removed{role}").format(tap=t.get("name"), line=name, role=f" ({t['role']})" if t.get("role") else ""),
               _("in the drawing the dot goes; the rest of the line keeps its route")]
    if preview:
        return {"changes": changes}
    po.remove(ln, k)
    ws.save("piping", _("tap {tap} of {line} removed").format(tap=t.get("name"), line=name))
    ws.load("piping")
    return {"changes": changes}


@op("line_reconnect", "write", "0.15.49: moves the 'from' or the 'to' end of a line to another nozzle (free: no line, no mounted object) — of the same "
                               "object or of another one. The rest of the line stays; at the next Generate only the piece at that end is drawn again. "
                               "An outlet that already has a line: use connect, which makes a tee.", group="build",
    params={"line": {"type": "string", "description": "number (12, L0012) or CODE:L7"},
            "end": {"type": "string", "enum": ["from", "to"]},
            "to": {"type": "string", "description": "TAG:nozzle (or its role); in a typical CODE.role:nozzle"}},
    required=("line", "end", "to"))
def line_reconnect(ws, p, preview):
    from . import connections as cn
    end, ref = p["end"], str(p["to"]).strip()
    if end not in ("from", "to"):
        raise OpError("bad_request", _("end is from or to"))
    j, ln = _line_by_name(ws, p["line"])
    if ln.get("typical"):
        if not ref.startswith(f"{ln['typical']}."):
            raise OpError("not_same_typical", _("a line of the typical {code} ends on an object of the typical: {code}.role:nozzle").format(code=ln["typical"]))
        new = ref
    else:
        e = cn.parse_end(ws.db, ref)
        if e["kind"] != "nozzle":
            raise OpError("not_a_nozzle", _("{ref} is not a nozzle: a line ends on a nozzle (an in-line object is put in a line with inline_add)").format(ref=ref))
        new = e["ref"]
        if cn._taken(ws.data("piping"), new) is not None:
            raise OpError("taken", _("{ref} is already an end of a line: connect makes a tee there").format(ref=new))
        if ws.db.scalar("SELECT 1 FROM sub_equipment WHERE mounted_on_id = ? AND mounted_on_nozzle = ? AND status = 'active'", (e["sid"], e["nozzle"])):
            raise OpError("taken", _("{ref} carries a mounted object: a nozzle carries a line or a mounted object, not both").format(ref=new))
        if e.get("direction") and e["direction"] != "bidir" and e["direction"] != ("out" if end == "from" else "in"):
            ws.warnings.append(_("{ref} is an {direction} nozzle at the {end} end of the line: check the direction").format(ref=new, direction=e["direction"], end=end))
    old = str(ln.get(end) or "")
    name = _line_name(ln, j)
    changes = [_("{line} · {end}: {old} → {new}").format(line=name, end=end, old=old, new=new),
               _("in the drawing only the piece at that end is drawn again; the rest of the line keeps its route")]
    if preview:
        return {"changes": changes}
    ln[end] = new
    ws.save("piping", _("{line}: {end} moved to {new}").format(line=name, end=end, new=new))
    ws.load("piping")
    return {"changes": changes}


@op("line_disconnect", "write", "0.15.55: frees the 'from' or the 'to' end of a line from its nozzle: the line stays (number, service, DN, class, "
                                "in-line objects), that end becomes open — to connect again (line_reconnect) — and the nozzle is free (a valve that "
                                "was at the end can then be put in the line, inline_add). Nothing is deleted.", group="build",
    params={"line": {"type": "string", "description": "number (12, L0012), #row or CODE:L7"},
            "end": {"type": "string", "enum": ["from", "to"]}},
    required=("line", "end"))
def line_disconnect(ws, p, preview):
    from ..piping import OPEN_END
    end = p["end"]
    if end not in ("from", "to"):
        raise OpError("bad_request", _("end is from or to"))
    j, ln = _line_by_name(ws, p["line"])
    old = str(ln.get(end) or "")
    if not old or old == OPEN_END:
        raise OpError("open", _("the {end} end of the line is open already").format(end=end))
    name = _line_name(ln, j)
    changes = [_("{line} · {end}: {old} → open").format(line=name, end=end, old=old),
               _("the line stays with its number and data; {old} is free").format(old=old),
               _("in the drawing the piece at that end ends open until it is connected again")]
    if preview:
        return {"changes": changes}
    ln[end] = OPEN_END
    ws.save("piping", _("{line}: {end} end taken off {old}").format(line=name, end=end, old=old))
    ws.load("piping")
    return {"changes": changes}


# ------------------------------------------------------------------------------------------------------------- 49c (0.15.50)
def _replace_plan(ws, tag: str, new_cls: str) -> dict:
    """What replace_item does, worked out on the files and the database without changing anything."""
    db = ws.db
    r = ws.tag_row(tag)
    if r is None or r["status"] != "active":
        raise OpError("unknown_tag", _("'{tag}' is not the tag of a loaded item").format(tag=tag))
    if r["typical_code"]:
        raise OpError("instance", _("{tag} is an object of an instance of {code}: replace {code}.{role} in the typical").format(tag=tag, code=r["typical_code"], role=r["role"]))
    if not db.class_known(new_cls):
        raise OpError("unknown_class", _("'{code}' is not a class of the catalog (operation classes lists them)").format(code=new_cls))
    if new_cls == r["class_code"]:
        raise OpError("same_class", _("{tag} is a {cls} already: change its attributes (attrs_set) — replacing is for another class").format(tag=tag, cls=new_cls))
    rec, parent, _typ = ws.item_record(tag)
    new_comps = db.standard_components(new_cls, [], ("R",))
    by_role = {c.get("role"): c["name"] for c in new_comps if c.get("kind", "nozzle") == "nozzle" and c.get("role")}
    old_noz = [dict(c) for c in db.rows("SELECT name, role FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' ORDER BY id", (r["sid"],))]
    mapping = {c["name"]: by_role.get(c["role"]) for c in old_noz}
    for c in old_noz:                                      # a line may name the nozzle by its role
        if c["role"] and by_role.get(c["role"]):
            mapping.setdefault(c["role"], by_role[c["role"]])
    used = []                                              # what names the old object: (what, where, old ref, new ref or None)
    piping = ws.data("piping")
    for i, ln in enumerate(piping.get("lines", []) or []):
        if not isinstance(ln, dict) or ln.get("typical"):
            continue
        if tag in [str(x) for x in ln.get("inline") or []]:
            used.append(("inline", _line_name(ln, i), tag, "NEW"))
        for t in ln.get("taps") or []:
            if isinstance(t, dict) and str(t.get("item") or "") == tag:
                used.append(("tap", _("{line}, tap {tap}").format(line=_line_name(ln, i), tap=t.get("name") or "?"), tag, "NEW"))
        for side in ("from", "to"):
            v = str(ln.get(side) or "")
            if v.startswith(tag + ":"):
                noz = v.split(":", 1)[1]
                used.append(("end", f"{_line_name(ln, i)} · {side}", v, mapping.get(noz)))
    for e in ws.data("pfd").get("equipment", []) or []:
        for s in e.get("sub", []) or [] if not e.get("typical") else []:
            v = str(s.get("mounted_on") or "") if isinstance(s, dict) else ""
            if v.startswith(tag + ":"):
                used.append(("mount", _("{item} mounted on {ref}").format(item=s.get("tag") or s.get("name"), ref=v), v, mapping.get(v.split(":", 1)[1])))
    ctrl = ws.data("ctrl")
    redo = []
    for sec in ("setpoints", "alarms", "thresholds"):
        n = sum(1 for x in ctrl.get(sec, []) or [] if isinstance(x, dict) and str(x.get("tag") or "") == tag)
        if n:
            redo.append(_("{n} {what}").format(n=n, what=sec))
    for x in db.rows("SELECT t.tag15p FROM control_loop cl JOIN v_tag t ON t.sub_equipment_id = cl.controller_id WHERE cl.pv_id = ?", (r["sid"],)):
        redo.append(_("the loop {loop} (its process variable)").format(loop=x["tag15p"]))
    for x in db.rows("SELECT DISTINCT t.tag15p FROM loop_output lo JOIN control_loop cl ON cl.id = lo.loop_id JOIN v_tag t ON t.sub_equipment_id = cl.controller_id "
                     "WHERE lo.sub_equipment_id = ?", (r["sid"],)):
        redo.append(_("the loop {loop} (its output)").format(loop=x["tag15p"]))
    if db.scalar("SELECT 1 FROM sqlite_master WHERE name = 'interlock_term'"):
        for x in db.rows("SELECT DISTINCT i.code FROM interlock_term it JOIN interlock i ON i.id = it.interlock_id WHERE it.sub_equipment_id = ?", (r["sid"],)):
            redo.append(_("the interlock {code}").format(code=x["code"]))
    attrs = sorted((rec.get("attrs") or {}).keys())
    return {"row": r, "rec": rec, "parent": parent, "new_comps": new_comps, "mapping": mapping, "used": used, "redo": redo, "attrs": attrs}


def _replace_in_typical(ws, ref: str, new_cls: str, p: dict, preview: bool) -> dict:
    """0.16.50 (issue #22): replace_item on an object of a typical (CODE.role, or the tag of one of its instances) — the object of the
    typical takes the new class in the same place (its role stays: the lines, taps and mounts of the typical name it by role), its
    nozzles go to the nozzles of the same role of the new class; at the Load every instance gets a new object with a new tag (a class
    changed is a new object), the old tags retired. Refused when a line or a mount of the typical is on a nozzle whose role the new class
    has not: connect it differently first."""
    from .write import _typ_or_tag
    db = ws.db
    rec, typ, _in = _typ_or_tag(ws, ref)
    code, role, old_cls = typ.get("code"), rec.get("role"), str(rec.get("class") or "")
    if not db.class_known(new_cls):
        raise OpError("unknown_class", _("'{code}' is not a class of the catalog (operation classes lists them)").format(code=new_cls))
    if new_cls == old_cls:
        raise OpError("same_class", _("{tag} is a {cls} already: change its attributes (attrs_set) — replacing is for another class").format(tag=ref, cls=new_cls))
    new_comps = db.standard_components(new_cls, [], ("R",))
    by_role = {c.get("role"): c["name"] for c in new_comps if c.get("kind", "nozzle") == "nozzle" and c.get("role")}
    olds = [c for c in rec.get("components") or [] if isinstance(c, dict) and c.get("kind", "nozzle") == "nozzle"]
    if not olds:                                       # the components of the first instance (the typical takes those of its class)
        first = next((t for e in ws.data("pfd").get("equipment", []) or [] if e.get("typical") == code and (t := (e.get("tags") or {}).get(role))), None)
        sid = db.scalar("SELECT sub_equipment_id FROM v_tag WHERE tag15p = ?", (first,)) if first else None
        olds = [dict(c) for c in db.rows("SELECT name, role FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' ORDER BY id", (sid,))] if sid else []
    mapping = {c["name"]: by_role.get(c.get("role")) for c in olds}
    changes = [_("in the typical {code}: {ref} becomes a {cls} '{name}' in the same place — at the Load every instance gets a new object with a new tag "
                 "(a class changed is a new object), the old tags are retired").format(code=code, ref=ref, cls=new_cls, name=rec.get("name") or "")]
    piping, lost, todo = ws.data("piping"), [], []
    heads = (f"{code}.{role}:", f"{role}:")              # a line of the typical names it CODE.role:N (role:N in a mount of the typical)
    for i, ln in enumerate(piping.get("lines", []) or []):
        if not isinstance(ln, dict) or ln.get("typical") != code:
            continue
        for side in ("from", "to"):
            v = str(ln.get(side) or "")
            pre = next((x for x in heads if v.startswith(x)), None)
            if pre:
                noz = v[len(pre):]
                if mapping.get(noz):
                    todo.append((ln, side, f"{pre}{mapping[noz]}"))
                    changes.append(_("{where}: {old} → {new}").format(where=f"{code}:{ln.get('local') or _line_name(ln, i)} · {side}", old=v, new=f"{pre}{mapping[noz]}"))
                else:
                    lost.append(f"{code}:{ln.get('local') or _line_name(ln, i)} ({v})")
        if {role, f"{code}.{role}"} & {str(x) for x in ln.get("inline") or []}:
            changes.append(_("{where}: in the line, its place kept").format(where=f"{code}:{ln.get('local') or _line_name(ln, i)}"))
    for s_ in typ.get("sub", []) or []:
        v = str(s_.get("mounted_on") or "") if isinstance(s_, dict) else ""
        pre = next((x for x in heads if v.startswith(x)), None)
        if pre:
            noz = v[len(pre):]
            if mapping.get(noz):
                todo.append((s_, "mounted_on", f"{pre}{mapping[noz]}"))
            else:
                lost.append(_("{item} mounted on {ref}").format(item=f"{code}.{s_.get('role')}", ref=v))
    if lost:
        raise OpError("nozzle_lost", _("a {cls} has no nozzle of the role these use: {list} — connect them differently first").format(cls=new_cls, list="; ".join(lost)))
    inst = [t for e in ws.data("pfd").get("equipment", []) or [] if e.get("typical") == code and (t := (e.get("tags") or {}).get(role))]
    changes.append(_("instances now: {tags} — retired at the Load").format(tags=", ".join(inst) or _("none yet")))
    ctrl, redo = ws.data("ctrl"), []
    for sec in ("setpoints", "alarms", "thresholds"):
        n = sum(1 for x in ctrl.get(sec, []) or [] if isinstance(x, dict) and str(x.get("tag") or "") == ref)
        if n:
            redo.append(_("{n} {what}").format(n=n, what=sec))
    if redo:
        changes.append(_("to check on the new one: {list}").format(list=", ".join(redo)))
    dropped = sorted((rec.get("attrs") or {}).keys())
    if dropped:
        changes.append(_("attributes not passed (only name and description): {list}").format(list=", ".join(dropped)))
    if preview:
        return {"changes": changes, "warnings": [_("{ref} is an object of the typical {code}: every instance changes").format(ref=ref, code=code)]}
    rec["class"] = new_cls
    rec["components"] = new_comps
    if str(p.get("name") or "").strip():
        rec["name"] = str(p["name"]).strip()
    for k in ("attrs", "symbol", "behaviour", "model"):
        rec.pop(k, None)
    for d, k, v in todo:
        d[k] = v
    what = _("{ref} replaced by a {cls}").format(ref=ref, cls=new_cls)
    ws.save("pfd", what)
    ws.save("piping", what)
    ws.load("pfd", "piping")
    now = [t for e in ws.data("pfd").get("equipment", []) or [] if e.get("typical") == code and (t := (e.get("tags") or {}).get(role))]
    return {"changes": changes + [_("new tags: {tags}").format(tags=", ".join(now) or _("none yet"))], "data": {"typical": code, "role": role,
            "old_tags": inst, "new_tags": now}}


@op("replace_item", "destructive", "0.15.50: replaces a tagged item with an object of another class in the same place (a manual valve HV by an automatic "
                                   "one XV, say). A class changed is a new object: the new one gets a new tag from the Load, the old one goes to the "
                                   "trash (Restore puts it back). The new one takes its place in the line (or its tap, or its mount) and the line ends "
                                   "on nozzles of the same role; nozzles without a match stay open (listed). Not passed: the attributes (only name and "
                                   "description), the setpoints, alarms, thresholds, loops and interlocks of the old one — listed 'to redo', they stay "
                                   "with it in the trash. The next Generate puts the new symbol where the old one was. Asked by an AI it waits for a person. "
                                   "0.16.50: an object of a typical (CODE.role, or the tag of one of its instances) is replaced in the typical: every "
                                   "instance gets the new object with a new tag at the Load.",
    group="remove",
    params={"tag": {"type": "string", "description": "the item to replace (CODE.role for an object of a typical)"}, "class": {"type": "string", "description": "the class of the new object"},
            "name": {"type": "string", "description": "default: the name of the old one"}},
    required=("tag", "class"))
def replace_item(ws, p, preview):
    import time
    from .removal import Removal, Trash
    tag, new_cls = str(p["tag"]).strip(), str(p["class"]).strip().upper()
    row = None if re.match(r"^[A-Z][A-Z0-9_]*\.[a-z][a-z0-9_]*$", tag) else ws.tag_row(tag)
    if row is None and re.match(r"^[A-Z][A-Z0-9_]*\.[a-z][a-z0-9_]*$", tag):
        return _replace_in_typical(ws, tag, new_cls, p, preview)              # 0.16.50 (issue #22)
    if row is not None and row["status"] == "active" and row["typical_code"]:
        return _replace_in_typical(ws, f"{row['typical_code']}.{row['role']}", new_cls, p, preview)
    plan = _replace_plan(ws, tag, new_cls)
    rec, parent = plan["rec"], plan["parent"]
    name = str(p.get("name") or "").strip() or rec.get("name") or ""
    changes = [_("new {cls} '{name}' in equipment {equipment}, in the place of {tag}: a new tag from the Load (a class changed is a new object)").format(
                   cls=new_cls, name=name, equipment=parent.get("name"), tag=tag),
               _("{tag} goes to the trash (Restore puts it back, with what stays with it)").format(tag=tag)]
    for kind, where, old, new in plan["used"]:
        if new is None:
            changes.append(_("{where}: {old} — no nozzle of the same role on a {cls}: left open, to connect again").format(where=where, old=old, cls=new_cls))
        else:
            changes.append(_("{where}: {old} → the new {cls}{noz}").format(where=where, old=old, cls=new_cls, noz=f":{new}" if new != "NEW" else ""))
    if plan["redo"]:
        changes.append(_("to redo on the new one (they stay with {tag} in the trash): {list}").format(tag=tag, list=", ".join(plan["redo"])))
    if plan["attrs"]:
        changes.append(_("attributes not passed (only name and description): {list}").format(list=", ".join(plan["attrs"])))
    if preview:
        return {"changes": changes}
    pfd = ws.data("pfd")
    new = {"class": new_cls, "name": name}
    if rec.get("service"):
        new["service"] = rec["service"]
    if plan["new_comps"]:
        new["components"] = plan["new_comps"]
    if rec.get("mounted_on"):
        new["mounted_on"] = rec["mounted_on"]
    parent["sub"].insert(parent["sub"].index(rec) + 1, new)
    ws.save("pfd", _("{cls} '{name}' in the place of {tag}").format(cls=new_cls, name=name, tag=tag))
    ws.load("pfd")
    rec, parent = ws.item_record(tag)[:2]
    pfd = ws.data("pfd")                                   # the Load opened the files again
    new_tag = ws.db.scalar("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.equipment_id = ? AND se.class_code = ? "
                           "AND se.name = ? AND se.status = 'active' ORDER BY se.id DESC LIMIT 1", (parent.get("id"), new_cls, name))
    if not new_tag:
        raise OpError("no_tag", _("the new item was written but the Load gave it no tag"))
    piping = ws.data("piping")
    for ln in piping.get("lines", []) or []:
        if not isinstance(ln, dict) or ln.get("typical"):
            continue
        if isinstance(ln.get("inline"), list):
            ln["inline"] = [new_tag if str(x) == tag else x for x in ln["inline"]]
        for t in ln.get("taps") or []:
            if isinstance(t, dict) and str(t.get("item") or "") == tag:
                t["item"] = new_tag
            if isinstance(t, dict) and str(t.get("after") or "") == tag:
                t["after"] = new_tag
        for side in ("from", "to"):
            v = str(ln.get(side) or "")
            if v.startswith(tag + ":") and plan["mapping"].get(v.split(":", 1)[1]):
                ln[side] = f"{new_tag}:{plan['mapping'][v.split(':', 1)[1]]}"
    for e in pfd.get("equipment", []) or []:
        for s in e.get("sub", []) or [] if not e.get("typical") else []:
            v = str(s.get("mounted_on") or "") if isinstance(s, dict) else ""
            if v.startswith(tag + ":") and plan["mapping"].get(v.split(":", 1)[1]):
                s["mounted_on"] = f"{new_tag}:{plan['mapping'][v.split(':', 1)[1]]}"
    rm = Removal(pfd, piping, ws.data("ctrl"), ws.data("bal"))
    rm.add_item(parent, rec)
    rm.apply()
    si = parent["sub"].index(rec)
    del parent["sub"][si]
    what = _("{tag} replaced by {new}").format(tag=tag, new=new_tag)
    Trash(pfd, piping, ws.data("ctrl"), ws.data("bal")).put(tag, "sub", parent, rec, rm.undo, time.strftime("%Y-%m-%d %H:%M"), ws.actor.label)
    keys = ["pfd", "piping"] + [k for k in ("bal", "ctrl") if k in rm.changed]
    for k in keys:
        ws.save(k, what)
    ws.load(*[k for k in LOAD_ORDER if k in keys])
    return {"changes": changes + [_("new tag {tag}").format(tag=new_tag)], "data": {"new_tag": new_tag, "old_tag": tag}}


@op("lists_update", "write", "0.16.62 (#38): writes again the lists older than their models (what Regenerate the red ones of the tile Lists "
                             "does), or every list with all: true. No Load and no drawing (update_all does those too). No model file is "
                             "changed. preview=true names the lists. Write the lists last, after the last Load and the last Generate.", group="build",
    params={"all": {"type": "boolean", "description": "every list, also those up to date"}})
def lists_update(ws, p, preview):
    from .. import update_all as ua
    todo = ua.stale_lists(ws.db, bool(p.get("all")))
    changes = [label for label, _cmd in todo] or [_("All the lists are up to date.")]
    warn = [_("close the lists in LibreOffice before: an open list cannot be written on Windows")] if todo else []
    if preview or not todo:
        return {"changes": changes, "warnings": warn}
    db, lines = ws.db, []
    ws.close()
    try:
        code, results = ua.run_lists(db, bool(p.get("all")), say=lines.append)
    finally:
        ws.open()
    data = {"lists": [{"list": label, "code": rc} for label, _cmd, rc in results], "output": lines[-30:]}
    return {"changes": changes, "data": data, "warnings": warn + ([lines[-1]] if code else [])}


@op("update_all", "write", "0.16.44: what the button Update all of the dashboard does: the Load of every model in the order of the chain, then "
                           "every drawing (BFD, PFD, P&ID, interlocks), every list and the datasheets, then the Check. A Load that fails stops "
                           "it; a drawing or a list that fails does not stop the others. No model file is changed, but for the entry of the BFD or PFD drawing a new project does not have yet. preview=true lists the steps. "
                           "Tell the user to close the drawings in draw.io and the lists in LibreOffice first.", group="build")
def update_all(ws, p, preview):
    from .. import update_all as ua
    steps = ua.steps(ws.db)
    changes = [label for label, _cmd in steps] + [ua.check_step()[0]]
    warn = [_("close the drawings in draw.io and the lists in LibreOffice before: an open draw.io keeps its old copy and saves it over the new one")]
    if preview:
        return {"changes": changes, "warnings": warn}
    db, lines = ws.db, []
    ws.close()
    try:
        code, results = ua.run(db, say=lines.append)
    finally:
        ws.open()
    data = {"steps": [{"step": label, "code": rc} for label, _cmd, rc in results], "summary": ua.summary(results), "output": lines[-40:]}
    if code == 1 and results and ua.is_load(results[-1][1]) and results[-1][2] not in (0, 2):
        raise OpError("load_failed", _("{step} failed: nothing was written\n{output}").format(step=results[-1][0], output="\n".join(lines[-12:])), data)
    return {"changes": changes, "data": data, "warnings": warn + ([" · ".join(ua.summary(results)[1:])] if code else [])}
