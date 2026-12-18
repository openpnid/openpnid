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
                         "the order of the chain), then the PFD drawing and the P&ID are written. The layout drawn in draw.io is kept; what a "
                         "manoeuvre changed is adjusted. No model is changed. Tell the user to close the drawing in draw.io first: an open "
                         "draw.io saves its old copy over the new one.", group="build",
    params={"what": {"type": "string", "enum": ["pid", "pfd", "both"], "description": "default both (the PFD drawing, then the P&ID)"}})
def generate(ws, p, preview):
    from ..webui import actions
    what = p.get("what") or "both"
    if what not in ("pid", "pfd", "both"):
        raise OpError("bad_request", _("what is pid, pfd or both"))
    todo = [k for k in LOAD_ORDER if k in ws.models.files and ws.models.files[k].path.exists()
            and ws.db.changed_since_load({"bal": "BAL", "ctrl": "CTRL"}.get(k, k.upper()), ws.models.files[k].path)]
    cmds = (["pfd"] if what in ("pfd", "both") else []) + (["pid"] if what in ("pid", "both") else [])
    first = []
    pfd = ws.data("pfd")
    if "pfd" in cmds and not any(str(d.get("type", "")).upper() == "PFD" for d in pfd.get("diagrams", []) or [] if isinstance(d, dict)):
        code = "{p}-PFD-001".format(p=(ws.db.config.get("project") or {}).get("code") or "PRJ")        # 0.15.86 (point 69): a new project has none
        first.append(_("PFD diagram {code} added to the PFD model (a new project has none yet)").format(code=code))
        if not preview:
            pfd.setdefault("diagrams", []).append({"code": code, "type": "PFD", "title": _("Process flow diagram")})
            ws.save("pfd", _("PFD diagram {code}").format(code=code))
            if "pfd" not in todo:
                todo = [k for k in LOAD_ORDER if k in todo or k == "pfd"]
    changes = first + [_("Load of the {model} model").format(model=k) for k in todo] + [_("{drawing} written").format(drawing="P&ID" if c == "pid" else "PFD") for c in cmds]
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
                           "next to what carries it now. Plain items (an object of a typical: change mounted_on in the typical).", group="build",
    params={"item": {"type": "string", "description": "tag of the mounted object"},
            "on": {"type": "string", "description": "HOST:nozzle | L0012 (a new tap on line 0012) | L0012:T1 (that open tap)"}},
    required=("item", "on"))
def mount_move(ws, p, preview):
    import copy
    from . import connections as cn
    tag, on = str(p["item"]).strip(), str(p["on"]).strip()
    r = ws.tag_row(tag)
    if r is None or r["status"] != "active":
        raise OpError("unknown_tag", _("'{tag}' is not the tag of a loaded item").format(tag=tag))
    if r["typical_code"]:
        raise OpError("instance", _("{tag} is an object of an instance of {code}: change 'mounted_on' of {code}.{role} in the typical").format(
            tag=tag, code=r["typical_code"], role=r["role"]))
    pfd, piping = (copy.deepcopy(ws.data("pfd")), copy.deepcopy(ws.data("piping"))) if preview else (ws.data("pfd"), ws.data("piping"))
    was = None
    for e in pfd.get("equipment", []) or []:
        for s in e.get("sub", []) or [] if not e.get("typical") else []:
            if isinstance(s, dict) and s.get("tag") == tag and s.get("mounted_on"):
                was = s.pop("mounted_on")
                s.pop("mounted_side", None)             # 0.15.55
    keys = {"pfd"} if was else set()
    if was is None:
        for i, ln in enumerate(piping.get("lines", []) or []):
            for t in (ln.get("taps") or []) if isinstance(ln, dict) else []:
                if isinstance(t, dict) and str(t.get("item") or "") == tag:
                    t.pop("item", None)
                    was = _("{line}, tap {tap}").format(line=_line_name(ln, i), tap=t.get("name") or "?")
                    keys.add("piping")
    if was is None:
        raise OpError("not_mounted", _("{tag} is not mounted on anything: use mount").format(tag=tag))
    m = cn.parse_mount(ws.db, tag, on)
    if not m:
        raise OpError("not_a_mount", _("{item} on {on} is not a mount: the object is not made to be mounted there").format(item=tag, on=on))
    changes = [_("{tag} leaves {was}").format(tag=tag, was=was), _("{tag} mounted on {on}").format(tag=tag, on=on),
               _("in the drawing {tag} is placed again next to what carries it now").format(tag=tag)]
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


@op("replace_item", "destructive", "0.15.50: replaces a tagged item with an object of another class in the same place (a manual valve HV by an automatic "
                                   "one XV, say). A class changed is a new object: the new one gets a new tag from the Load, the old one goes to the "
                                   "trash (Restore puts it back). The new one takes its place in the line (or its tap, or its mount) and the line ends "
                                   "on nozzles of the same role; nozzles without a match stay open (listed). Not passed: the attributes (only name and "
                                   "description), the setpoints, alarms, thresholds, loops and interlocks of the old one — listed 'to redo', they stay "
                                   "with it in the trash. The next Generate puts the new symbol where the old one was. Asked by an AI it waits for a person.",
    group="remove",
    params={"tag": {"type": "string", "description": "the item to replace"}, "class": {"type": "string", "description": "the class of the new object"},
            "name": {"type": "string", "description": "default: the name of the old one"}},
    required=("tag", "class"))
def replace_item(ws, p, preview):
    import time
    from .removal import Removal, Trash
    tag, new_cls = str(p["tag"]).strip(), str(p["class"]).strip().upper()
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
