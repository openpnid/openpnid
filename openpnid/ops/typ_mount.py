"""0.16.28 — an object mounted INSIDE a typical (plan of the night of 28/12, §0ter): what the dashboard writes when a person presses
Mount… in the form of an object of the typical, now also for connect, mount, mount_by_role and mount_move (an assistant, the command line).

  CODE.role on CODE.host:N    'mounted_on' of the object in the typical = 'host:N' (PFD model); the PFD Load mounts it in every instance
  CODE.role on CODE:L1        a new tap of the line L1 of the typical carries CODE.role (piping model; 'after' places it along the line);
  CODE.role on CODE:L1:T2     that open tap of it; the piping Load puts the tap, with the object of the instance, on every line of every instance

The barriers are those of a plain line: only the classes of tap_valve_classes go on a tap, an object in a line is not mounted, a nozzle
carries a line or a mounted object (not both, and one object), an object mounted elsewhere moves only with mount_move, and the object
gets the components its class requires to be mounted (complete_for_mount). An object of the typical is mounted inside its own typical,
never on a plain object nor on another typical. Nothing here writes the database: the model files only (as connections.py).
"""

from __future__ import annotations

import re

from .. import piping_order as po
from ..i18n import _
from ..piping import typ_line_label
from . import connections as cn

TYP_LINE_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*):(L\d+)(?::(T\d+))?$", re.I)


def _typical(pfd: dict, code: str) -> dict | None:
    return next((t for t in pfd.get("typicals", []) or [] if isinstance(t, dict) and t.get("code") == code), None)


def _rec(typ: dict | None, role: str) -> dict | None:
    return next((s for s in (typ or {}).get("sub", []) or [] if isinstance(s, dict) and s.get("role") == role), None)


def item_of(pfd: dict, ref: str) -> dict | None:
    """CODE.role (or CODE.role:N, its connection) of an object of a typical: the record mount() wants as its item; None: not that."""
    head = (ref or "").strip().partition(":")[0]
    code, dot, role = head.partition(".")
    rec = _rec(_typical(pfd, code), role) if dot else None
    if rec is None:
        return None
    return {"tag": f"{code}.{role}", "typical": code, "role": role, "class": str(rec.get("class") or ""), "sid": None, "name": rec.get("name") or ""}


def is_typ_line(pfd: dict, ref: str) -> bool:
    """CODE:L1 (or CODE:L1:T2): a line of a typical — its local name."""
    m = TYP_LINE_RE.match((ref or "").strip())
    return bool(m and _typical(pfd, m[1]))


def _places_hint(db, pfd: dict, code: str, role: str) -> str:
    """A few places the message can show: nozzles of the other objects of the typical that can carry something, and the form of a line."""
    from .guided import ConnectGuide
    typ, inline = _typical(pfd, code), set(db.catalog.get("inline_classes", []))
    out = []
    for s in (typ or {}).get("sub", []) or []:
        if not isinstance(s, dict) or s.get("role") == role or s.get("class") in inline:
            continue
        for c in ConnectGuide.typ_components(typ, s):
            if c.get("kind", "nozzle") == "nozzle" and c.get("name") and (db.nozzle_rank(c.get("role")) or "main") not in ("mount", "none"):
                out.append(f"{code}.{s['role']}:{c['name']}")
    return ", ".join(out[:3] + [f"{code}:L1"])


def parse(db, pfd: dict, item_ref: str, on: str) -> dict:
    """The mount `item_ref` (CODE.role) on `on`, or OpError not_a_mount with the places it can go."""
    from .core import OpError
    item = item_of(pfd, item_ref)
    code, role = item["typical"], item["role"]
    on = (on or "").strip()
    m = TYP_LINE_RE.match(on)
    if m and _typical(pfd, m[1]):
        if m[1] != code:
            raise OpError("not_a_mount", _("{ref} belongs to the typical {code}: it is mounted inside {code}, not on a line of {other}").format(ref=item["tag"], code=code, other=m[1]))
        return {"item": item, "kind": "typ_tap", "typical": code, "local": m[2].upper(), "tap": m[3].upper() if m[3] else None}
    head, _sep, noz = on.partition(":")
    hcode, hdot, hrole = head.partition(".")
    if hdot and _typical(pfd, hcode):
        if hcode != code:
            raise OpError("not_a_mount", _("{ref} belongs to the typical {code}: it is mounted inside {code}, not on an object of {other}").format(ref=item["tag"], code=code, other=hcode))
        if not noz:
            raise OpError("not_a_mount", _("{ref}: write the nozzle of {host} it goes on, {host}:N (describe lists them), or use mount_by_role").format(ref=item["tag"], host=head))
        return {"item": item, "kind": "typ_nozzle", "typical": code, "host_role": hrole, "nozzle": noz}
    raise OpError("not_a_mount", _("{ref} belongs to the typical {code}: it is mounted inside the typical, once for every instance — on a nozzle of another of its "
                                   "objects or on a tap of one of its lines ({places}) — not on {on}").format(ref=item["tag"], code=code, places=_places_hint(db, pfd, code, role), on=on))


def instance_tags(db, code: str, role: str) -> list[str]:
    """The tags the object CODE.role has in the instances (none before the first Load of an instance)."""
    return [r["tag15p"] for r in db.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
                                         "WHERE e.typical_code = ? AND se.role = ? AND se.status = 'active' ORDER BY t.tag15p", (code, role))]


def mounted_where(pfd: dict, piping: dict, code: str, role: str) -> tuple[str | None, str | None]:
    """(where CODE.role is mounted, in words, or None; the value of 'mounted_on' when it is on a nozzle)."""
    rec = _rec(_typical(pfd, code), role) or {}
    own = str(rec.get("mounted_on") or "").strip()
    if own:
        return f"{code}.{own}", own
    names = {f"{code}.{role}", role}
    for ln in piping.get("lines", []) or []:
        if isinstance(ln, dict) and ln.get("typical") == code:
            for tp in ln.get("taps") or []:
                if isinstance(tp, dict) and str(tp.get("item") or "") in names:
                    return _("{line}, tap {tap}").format(line=typ_line_label(ln), tap=tp.get("name") or "?"), None
    return None, None


def take_off(pfd: dict, piping: dict, code: str, role: str) -> tuple[str | None, set]:
    """mount_move: CODE.role leaves where it is (the tap stays, open). (where it was, the models changed)."""
    rec = _rec(_typical(pfd, code), role) or {}
    if str(rec.get("mounted_on") or "").strip():
        was = f"{code}.{rec.pop('mounted_on')}"
        rec.pop("mounted_side", None)
        return was, {"pfd"}
    names = {f"{code}.{role}", role}
    for ln in piping.get("lines", []) or []:
        if isinstance(ln, dict) and ln.get("typical") == code:
            for tp in ln.get("taps") or []:
                if isinstance(tp, dict) and str(tp.get("item") or "") in names:
                    tp.pop("item", None)
                    return _("{line}, tap {tap}").format(line=typ_line_label(ln), tap=tp.get("name") or "?"), {"piping"}
    return None, set()


def _find(seq: list, ref: str, code: str) -> int | None:
    """An element of a line of the typical: an in-line object (CODE.role or role), a tap by its name or by what it carries."""
    names = {ref, ref.split(".", 1)[1] if ref.startswith(code + ".") else f"{code}.{ref}"}
    for k, e in enumerate(seq):
        if e["kind"] == "inline" and str(e["ref"]) in names:
            return k
        t = e["ref"] if e["kind"] == "tap" and isinstance(e["ref"], dict) else None
        if t is not None and (ref in (t.get("name"), f"tap:{t.get('name')}") or str(t.get("item") or "") in names):
            return k
    return None


def mount(db, pfd: dict, piping: dict, m: dict, after: str | None = None, tap_role: str | None = None) -> dict:
    """Write the mount of an object of a typical (m from parse) into the model that owns it; the same answer as connections.mount:
    {model, index, message, added, pfd_changed}."""
    from .core import OpError
    from .guided import ConnectGuide
    item = m["item"]
    code, role, ref = item["typical"], item["role"], item["tag"]
    typ = _typical(pfd, code)
    rec = _rec(typ, role)
    if rec is None:
        raise OpError("unknown_role", _("{ref}: the typical {code} has no object with that role").format(ref=ref, code=code))
    g = ConnectGuide(db, pfd, piping)
    nz = [{"name": c["name"], "role": c.get("role")} for c in g.typ_components(typ, rec) if isinstance(c, dict) and c.get("kind", "nozzle") == "nozzle" and c.get("name")]
    use = cn.line_use(piping, nz, ref, code)
    if use["inline"]:
        raise OpError("already_in_line", _("{tag} is in-line on {line}: a mounted object hangs on one nozzle, an in-line one sits between two "
                                           "pieces of line — take it off the line first").format(tag=ref, line=use["inline"][1]))
    if nz and len(use["ends"]) >= len(nz):
        raise OpError("nozzles_on_lines", _("{tag}: every nozzle is the end of a line ({list}) — nothing is left to sit on a host: Disconnect "
                                            "one of them first").format(tag=ref, list=", ".join(f"{k} {v[1]}" for k, v in use["ends"].items())))
    was, own = mounted_where(pfd, piping, code, role)
    tags = instance_tags(db, code, role)
    every = (" — " + _("every instance follows: {tags}").format(tags=", ".join(tags))) if tags else (" — " + _("no instance yet: it holds for the next ones"))
    if m["kind"] == "typ_nozzle":
        hrole = m["host_role"]
        host = _rec(typ, hrole)
        if host is None:
            raise OpError("unknown_role", _("the typical {code} has no object {role}: its objects are {list}").format(
                code=code, role=hrole, list=", ".join(str(s.get("role")) for s in typ.get("sub", []) or [] if isinstance(s, dict))))
        if hrole == role:
            raise OpError("not_a_mount", _("{tag}: an object is not mounted on itself").format(tag=ref))
        mine = [n for n in g._typ_nozzles(code) if n["role"] == hrole]
        hit = next((n for n in mine if n["nozzle"] == m["nozzle"]), None) or next((n for n in mine if n["nrole"] == m["nozzle"]), None)
        if hit is None:
            raise OpError("not_a_nozzle", _("{host} has no nozzle {noz}: its nozzles are {list}").format(
                host=f"{code}.{hrole}", noz=m["nozzle"], list=", ".join(f"{n['nozzle']} {n['nrole']}".strip() for n in mine) or "—"))
        noz, on = hit["nozzle"], f"{code}.{hrole}:{hit['nozzle']}"
        if hit["rank"] in ("mount", "none") or hit["cls"] in set(db.catalog.get("inline_classes", [])):
            raise OpError("not_a_nozzle", _("{ref} is not a nozzle that carries an object").format(ref=on))
        line = next((i for i, f, t in g._typ_lines(code) if on in (f, t)), None)
        if line is not None:
            raise OpError("taken", _("{ref} is an end of line {line}: a nozzle carries a line or a mounted object, not both").format(
                ref=on, line=typ_line_label(piping["lines"][line])))
        for s in typ.get("sub", []) or []:
            h, sep, n = str(s.get("mounted_on") or "").partition(":") if isinstance(s, dict) else ("", "", "")
            if sep and s is not rec and h == hrole and n in (noz, hit["nrole"]):
                raise OpError("taken", _("{ref} already carries {other}: one object per nozzle").format(ref=on, other=f"{code}.{s.get('role')}"))
        if own and own.partition(":")[0] == hrole and own.partition(":")[2] in (noz, hit["nrole"]):
            return {"model": "pfd", "index": None, "added": [], "message": _("{tag} is already mounted on {ref}").format(tag=ref, ref=on)}
        if was:
            raise OpError("mounted", _("{tag} is already mounted on {was}: mount_move (item, on) moves it to {on}").format(tag=ref, was=was, on=on))
        rec["mounted_on"] = f"{hrole}:{noz}"
        rec.pop("mounted_side", None)                   # 0.15.55: a new place: the side is proposed again from the flow
        conn = next((c.get("attrs") or {} for c in g.typ_components(typ, host) if isinstance(c, dict) and c.get("name") == noz), {})
        hconn = {}
        for k in ("size", "rating", "connection"):
            if conn.get(k) not in (None, ""):
                hconn[k] = conn[k]
        added = cn.complete_for_mount(db, rec, item["class"], hconn)
        return {"model": "pfd", "index": None, "added": added,
                "message": _("{tag} mounted on {ref}").format(tag=ref, ref=on) + every + cn._added_text(added)}
    # a tap of a line of the typical
    idx = next((i for i, ln in enumerate(piping.get("lines", []) or []) if isinstance(ln, dict) and ln.get("typical") == code
                and str(ln.get("local") or "").upper() == m["local"]), None)
    if idx is None:
        have = [str(ln.get("local")) for ln in piping.get("lines", []) or [] if isinstance(ln, dict) and ln.get("typical") == code and ln.get("local")]
        raise OpError("unknown_line", _("the typical {code} has no line {local} (its lines: {list}; a new line gets its L-name at the Load)").format(
            code=code, local=m["local"], list=", ".join(have) or "—"))
    ln = piping["lines"][idx]
    label = typ_line_label(ln)
    if cn.tap_refused(db.catalog, item["class"]):
        raise OpError("not_a_mount", _("{tag} ({cls}) does not go on a tap: a tap is a branch and the line does not pass through it — put it in the line "
                                       "with inline_add (only {classes} go on a tap: drain, vent, sampling)")
                      .format(tag=ref, cls=item["class"], classes=", ".join(db.catalog.get("tap_valve_classes", []))))
    if not isinstance(ln.get("taps") or [], list):
        raise OpError("refused", _("line {line}: 'taps' is not a list — correct it in the line form").format(line=label))
    taps = ln.setdefault("taps", [])
    names = {ref, role}
    if m["tap"]:
        tp = next((t for t in taps if isinstance(t, dict) and str(t.get("name") or "").upper() == m["tap"]), None)
        if tp is None:
            raise OpError("unknown_line", _("{line} has no tap {tap}: write {code}:{local} alone for a new tap").format(line=label, tap=m["tap"], code=code, local=m["local"]))
        if str(tp.get("item") or "") in names:
            return {"model": "piping", "index": idx, "added": [], "message": _("{tag} is already on the tap {tap} of {line}").format(tag=ref, tap=tp["name"], line=label)}
        if str(tp.get("item") or "").strip() not in ("", "-"):
            raise OpError("taken", _("the tap {tap} of {line} already carries {other}: one object per tap").format(tap=tp["name"], line=label, other=tp["item"]))
        if was:
            raise OpError("mounted", _("{tag} is already mounted on {was}: mount_move (item, on) moves it to {on}").format(tag=ref, was=was, on=f"{code}:{m['local']}:{m['tap']}"))
        tp["item"] = ref
        if tap_role:                                    # 0.16.34 (issue #5)
            tp["role"] = tap_role
        message = _("{tag} mounted on the tap {tap} of {line}").format(tag=ref, tap=tp["name"], line=label)
    else:
        if was:
            raise OpError("mounted", _("{tag} is already mounted on {was}: mount_move (item, on) moves it to {on}").format(tag=ref, was=was, on=f"{code}:{m['local']}"))
        k_after = None
        if after:
            k_after = _find(po.sequence(ln), after, code)
            if k_after is None:
                raise OpError("not_same_line", _("{other} is not on that line").format(other=after))
        kind = tap_role or ("instrument" if item["class"] in db.catalog.get("instrument_codes", {}) else "spare" if item["class"] == "CAP" else None)
        taps.append({k: v for k, v in (("role", kind), ("item", ref)) if v})
        po.place(ln, "tap", len(taps) - 1, k_after)
        left, right = po.between(ln, ref)
        message = _("a new tap on {line} carries {tag}, between {left} and {right} — its name (T1, T2…) comes with the Load").format(
            line=label, tag=ref, left=left, right=right)
    added = cn.complete_for_mount(db, rec, item["class"])
    return {"model": "piping", "index": idx, "pfd_changed": bool(added), "added": added, "message": message + every + cn._added_text(added)}
