"""Connections (0.11.10) — what every nozzle is connected to, what is still orphan, and the tool that joins two ends into a line.

Rules:
  * a line goes from a nozzle (TAG:nozzle) or a battery-limit terminal (BL-…) to another one; an in-line object (a valve, an
    in-line instrument: catalog inline_classes) does NOT end the line — connecting tank -> valve opens a DRAFT line (from,
    inline, no 'to'); connecting valve -> pump closes it. A draft is a line record without 'to': the piping Load skips it
    (partial load) and the page shows it as "to complete";
  * the header of a utility is a BFD terminal of kind 'utility' with its utility (STEAM, CW…) and the service of its lines;
  * the service of the new line is proposed: a terminal's service, else the nozzle role's hint (component catalog
    roles.<role>.service: steam_in -> LS, drain -> DR…), else nothing — set it in the line form;
  * an outlet (or a terminal) that already feeds a line gets a TEE: the existing line is cut at the tee (TEE in the equipment
    of the outlet's object), the new branch starts from the tee. The TEE needs its tag: the caller runs the PFD Load between
    prepare_tee() and connect().
Nothing here writes the database: the model files only (pfd_model.json for a tee, piping_model.json for the lines).
"""

import re

from ..db import variant_text
from ..i18n import _

TAG_RE = re.compile(r"^[0-9]{5}[A-Z]{2,6}[0-9]{3}$")


def _hint(db, role: str | None) -> str | None:
    if not role:
        return None
    return ((db.ccat or {}).get("roles", {}).get(role) or {}).get("service")


def orphans(db) -> list[dict]:
    """Nozzles in / out without a line (active objects of plain equipment and instances) and terminals without a line, with the
    service to propose. [{ref, kind, tag, item, equipment, unit, nozzle, role, direction, service}]"""
    out = []
    inline = set(db.catalog.get("inline_classes", []))
    for r in db.rows("SELECT n.*, e.name AS equipment, c.code || u.code AS unit_full FROM v_nozzle_unconnected n "
                     "JOIN v_tag t ON t.tag15p = n.tag15p JOIN sub_equipment se ON se.id = t.sub_equipment_id "
                     "JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id "
                     "ORDER BY n.tag15p, n.nozzle"):
        if r["class_code"] in inline:               # a valve's nozzles are never line ends: the valve itself is on a line, or orphan (below)
            continue
        out.append({"ref": f"{r['tag15p']}:{r['nozzle']}", "kind": "nozzle", "tag": r["tag15p"], "item": r["item"], "class": r["class_code"],
                    "equipment": r["equipment"], "unit": r["unit_full"], "nozzle": r["nozzle"], "role": r["role"] or "",
                    "direction": r["direction"], "service": _hint(db, r["role"]) or ""})
    if inline:                                       # in-line objects on no line at all
        on_line = {r["tag15p"] for r in db.rows("SELECT tag15p FROM v_inline_item")}
        on_line |= {r["item"] for r in db.rows("SELECT item FROM v_mounted")}       # 0.13.0: a valve mounted on a nozzle or a tap is on its place
        for r in db.rows("SELECT t.tag15p, se.name, se.class_code, e.name AS equipment, c.code || u.code AS unit_full FROM sub_equipment se "
                         "JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id "
                         "JOIN cell c ON c.id = u.cell_id WHERE se.status = 'active' AND e.status = 'active' AND se.class_code IN (%s) ORDER BY t.tag15p"
                         % ",".join("?" * len(inline)), tuple(sorted(inline))):
            if r["tag15p"] in on_line:
                continue
            out.append({"ref": r["tag15p"], "kind": "inline", "tag": r["tag15p"], "item": r["name"], "class": r["class_code"], "equipment": r["equipment"],
                        "unit": r["unit_full"], "nozzle": "", "role": _("in-line"), "direction": "bidir", "service": ""})
    for r in db.rows("SELECT u.*, e.name AS equipment, c.code || un.code AS unit_full FROM v_component_unconnected u "       # 0.11.11: signals and power
                     "JOIN v_tag t ON t.tag15p = u.tag15p JOIN sub_equipment se ON se.id = t.sub_equipment_id JOIN equipment e ON e.id = se.equipment_id "
                     "JOIN unit un ON un.id = se.unit_id JOIN cell c ON c.id = un.cell_id ORDER BY u.tag15p, u.component"):
        out.append({"ref": f"{r['tag15p']}:{r['component']}", "kind": r["kind"], "tag": r["tag15p"], "item": r["item"], "class": r["class_code"],
                    "equipment": r["equipment"], "unit": r["unit_full"], "nozzle": r["component"], "role": r["role"] or "", "direction": r["direction"] or "",
                    "service": signal_type(db, r["tag15p"], r["kind"])})
    for r in db.rows("SELECT * FROM v_unmounted"):   # 0.13.1: objects made to be mounted (an instrument, a cap) that are on nothing
        out.append({"ref": r["tag15p"], "kind": "mount", "tag": r["tag15p"], "item": r["item"], "class": r["class_code"], "equipment": r["equipment"],
                    "unit": r["unit_full"], "nozzle": "", "role": _("to mount"), "direction": "out", "service": ""})
    for t in db.rows("SELECT t.* FROM terminal t WHERE t.kind IN ('process', 'utility') AND NOT EXISTS (SELECT 1 FROM line l WHERE l.status = 'active' AND (l.from_terminal_id = t.id OR l.to_terminal_id = t.id)) ORDER BY t.code"):
        out.append({"ref": t["code"], "kind": "terminal", "tag": t["code"], "item": t["name"], "class": t["kind"], "equipment": "", "unit": "",
                    "nozzle": "", "role": t["utility"] or "", "direction": t["direction"], "service": t["service"] or ""})
    return out


def signal_type(db, tag: str, kind: str) -> str:
    """The type to propose for a signal / power connection of an item: its output_signal (signal) or supply / voltage (electrical) attribute."""
    sid = db.scalar("SELECT sub_equipment_id FROM v_tag WHERE tag15p = ?", (tag,))
    keys = ("output_signal", "signal") if kind == "signal" else ("supply", "voltage")
    for k in keys:
        v = db.scalar("SELECT value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = ? AND key = ?", (sid, k))
        if v:
            return str(v)
    return ""


def systems(db) -> list[dict]:
    """The control and electrical terminals (PLC, MCC…) with how many connections each has."""
    return [dict(r) | {"n": db.scalar("SELECT COUNT(*) FROM connection WHERE from_terminal_id = ? OR to_terminal_id = ?", (r["id"], r["id"]))}
            for r in db.rows("SELECT * FROM terminal WHERE kind IN ('control', 'electrical') ORDER BY kind, code")]


def drafts(piping: dict) -> list[tuple[int, dict]]:
    """Lines of the piping model without 'to' (open at an in-line object) — (index in the file, record)."""
    return [(i, ln) for i, ln in enumerate(piping.get("lines", [])) if ln.get("from") and not ln.get("to")]


def parse_end(db, text: str) -> dict:
    """'TAG:nozzle' | 'BL-code' | 'TAG' (an in-line object) -> {ref, kind: nozzle | terminal | inline, tag, nozzle, sid, service}."""
    ref = (text or "").strip()
    if not ref:
        raise ValueError(_("an end is missing"))
    tag, _sep, noz = ref.partition(":")
    t = db.rows("SELECT * FROM terminal WHERE code = ?", (tag,))
    if t and t[0]["kind"] in ("control", "electrical"):             # 0.11.11: PLC-01:AI03, MCC-01:F12
        if not noz:
            raise ValueError(_("{code} is a {kind} terminal: give the channel / feeder, {code}:AI03").format(code=tag, kind=t[0]["kind"]))
        return {"ref": f"{tag}:{noz}", "kind": "signal" if t[0]["kind"] == "control" else "electrical", "tag": tag, "nozzle": noz, "sid": None,
                "service": "", "direction": "bidir", "system": True}
    if t:
        return {"ref": tag, "kind": "terminal", "tag": tag, "nozzle": None, "sid": None, "service": t[0]["service"], "direction": t[0]["direction"]}
    if ref.startswith("BL-"):
        raise KeyError(_("terminal '{code}' not found (BFD model › Battery limits)").format(code=ref))
    if tag.isdigit() and noz:                                       # 0.13.14: a port of an instance of a typical, '<equipment id>:PORT'
        port = db.rows("SELECT tp.direction, tp.name, tp.kind, tp.service FROM equipment e JOIN typical_port tp ON tp.typical_code = e.typical_code "
                       "WHERE e.id = ? AND e.status = 'active' AND tp.code = ?", (int(tag), noz))
        if not port:
            raise KeyError(_("equipment #{id} has no port '{port}' (ports belong to the instances of a typical)").format(id=tag, port=noz))
        if port[0]["kind"] in ("signal", "power"):                  # 0.15.39: a signal / power port: a connection of the control model
            return {"ref": ref, "kind": "signal" if port[0]["kind"] == "signal" else "electrical", "tag": ref, "nozzle": None, "sid": None,
                    "service": port[0]["service"], "port": True, "direction": port[0]["direction"]}
        return {"ref": ref, "kind": "terminal", "tag": ref, "nozzle": None, "sid": None, "service": None, "port": True,
                "direction": {"out": "in", "in": "out"}.get(port[0]["direction"], "bidir")}     # what leaves the typical is a source, like a BL 'in'
    sid = db.scalar("SELECT sub_equipment_id FROM v_tag WHERE tag15p = ? AND status = 'active'", (tag,))
    if sid is None:
        raise KeyError(_("'{tag}' is not the tag of a loaded item (Load the PFD model first)").format(tag=tag))
    cls = db.scalar("SELECT class_code FROM sub_equipment WHERE id = ?", (sid,))
    inline = set(db.catalog.get("inline_classes", []))
    if not noz:
        if cls in inline:
            return {"ref": tag, "kind": "inline", "tag": tag, "nozzle": None, "sid": sid, "service": None, "direction": None}
        raise ValueError(_("{tag} ({cls}) is not an in-line object: give its nozzle, TAG:nozzle").format(tag=tag, cls=cls))
    co = db.rows("SELECT * FROM component WHERE sub_equipment_id = ? AND kind IN ('nozzle', 'signal', 'electrical') AND (name = ? OR role = ?)", (sid, noz, noz))
    if not co:
        raise KeyError(_("{tag} has no nozzle / signal / electrical component '{nozzle}' (name or role) — add it in the item form").format(tag=tag, nozzle=noz))
    if co[0]["kind"] in ("signal", "electrical"):                    # 0.11.11
        return {"ref": f"{tag}:{co[0]['name']}", "kind": co[0]["kind"], "tag": tag, "nozzle": co[0]["name"], "sid": sid,
                "service": signal_type(db, tag, co[0]["kind"]), "direction": co[0]["direction"] or "bidir"}
    return {"ref": f"{tag}:{co[0]['name']}", "kind": "nozzle", "tag": tag, "nozzle": co[0]["name"], "sid": sid,
            "service": _hint(db, co[0]["role"]), "direction": co[0]["direction"]}


TAP_TARGET_RE = re.compile(r"^L(\d{1,6})(?::(T[1-9]\d{0,3}))?$")


def mount_targets(db) -> list[dict]:
    """0.13.1: where an object can be mounted — the free taps of the objects (thermowells, pressure taps, safety valve nozzles…)
    and the lines (a new tap, or an open one). [{ref, label}]"""
    out = []
    for r in db.rows("SELECT t.tag15p, se.name, co.name AS noz, co.role FROM component co JOIN sub_equipment se ON se.id = co.sub_equipment_id "
                     "JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
                     "WHERE co.kind = 'nozzle' AND co.rank = 'tap' AND se.status = 'active' AND e.status = 'active' "
                     "AND NOT EXISTS (SELECT 1 FROM sub_equipment m WHERE m.mounted_on_id = se.id AND m.mounted_on_nozzle = co.name AND m.status = 'active') "
                     "ORDER BY t.tag15p, co.id"):
        out.append({"ref": f"{r['tag15p']}:{r['noz']}", "label": _("{item} · {role} (tap: mount an object)").format(item=r["name"], role=r["role"] or r["noz"])})
    for r in db.rows("SELECT ref, role, line FROM v_tap WHERE state = 'open' AND typical IS NULL ORDER BY line, sort"):
        out.append({"ref": r["ref"], "label": _("open tap of line {line} ({role})").format(line=r["line"], role=r["role"] or "-")})
    for r in db.rows("SELECT number4, from_label, to_label FROM v_line WHERE status = 'active' AND typical IS NULL ORDER BY number"):
        out.append({"ref": f"L{r['number4']}", "label": _("new tap on line {line}: {frm} → {to}").format(line=r["number4"], frm=r["from_label"], to=r["to_label"])})
    return out


def parse_mount(db, frm: str, to: str) -> dict | None:
    """0.13.1: is `from -> to` a mount and not a line? from: the tag of an object (or TAG:its connection); to: 'L0012' (a new
    tap on that line), 'L0012:T3' (that open tap), or HOST:nozzle. A mount when the target is a tap (of a line, or a nozzle of
    rank tap), or when the object is made to be mounted (it has a connection of rank mount, and is not an in-line class) and
    the target is a main nozzle. None: an ordinary connection, for connect()."""
    frm, to = (frm or "").strip(), (to or "").strip()
    tag, _sep, noz = frm.partition(":")
    it = db.rows("SELECT se.id, se.class_code, se.name FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE t.tag15p = ? AND se.status = 'active'", (tag,))
    if not it:
        return None
    sid, cls = it[0]["id"], it[0]["class_code"]
    mounts = [r["name"] for r in db.rows("SELECT name FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' AND rank = 'mount'", (sid,))]
    if noz:
        co = db.rows("SELECT name, kind FROM component WHERE sub_equipment_id = ? AND (name = ? OR role = ?)", (sid, noz, noz))
        if not co or co[0]["kind"] != "nozzle":
            return None
        noz = co[0]["name"]
    made = bool(mounts) and (not noz or noz in mounts) and cls not in set(db.catalog.get("inline_classes", []))
    if not mounts and not noz and db.made_to_mount(cls, db.variant_of(sid)):
        made = True                                  # 0.15.15: an instrument without its process connection yet: it comes with the mount
    item = {"tag": tag, "sid": sid, "class": cls, "name": it[0]["name"]}
    m = TAP_TARGET_RE.match(to)
    if m:
        return {"item": item, "kind": "tap", "number": int(m[1]), "tap": m[2]}
    host, _sep, hnoz = to.partition(":")
    h = db.rows("SELECT se.id FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE t.tag15p = ? AND se.status = 'active'", (host,))
    if not h or not hnoz:
        return None
    co = db.rows("SELECT name, rank FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' AND (name = ? OR role = ?) ORDER BY (name = ?) DESC", (h[0]["id"], hnoz, hnoz, hnoz))
    if not co:
        return None
    rank = co[0]["rank"] or "main"
    if rank == "tap" or (rank == "main" and made):
        return {"item": item, "kind": "nozzle", "host": host, "host_sid": h[0]["id"], "nozzle": co[0]["name"], "rank": rank}
    return None


def _mount_end(db, pfd: dict, ref: str) -> dict | None:
    """0.16.18: is this end of a connection an object that is MOUNTED — made to be mounted (an instrument, a cap), given by its tag alone or
    by its process connection (rank mount)? {ref: how the object is called, tag | None, typical | None, role}; None: an end of a line, a
    signal, an in-line object, anything else. The object may be a tag or CODE.role of a typical."""
    head, _sep, noz = (ref or "").strip().partition(":")
    if TAG_RE.match(head):
        r = db.rows("SELECT se.id, se.class_code, se.role, se.equipment_id, e.typical_code FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                    "JOIN equipment e ON e.id = se.equipment_id WHERE t.tag15p = ? AND se.status = 'active'", (head,))
        if not r:
            return None
        if noz:
            hit = db.scalar("SELECT 1 FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' AND rank = 'mount' AND (name = ? OR role = ?)", (r[0]["id"], noz, noz))
        else:
            hit = db.made_to_mount(r[0]["class_code"], db.variant_of(r[0]["id"]))
        return {"ref": head, "tag": head, "typical": r[0]["typical_code"], "role": r[0]["role"], "equipment": r[0]["equipment_id"]} if hit else None
    code, dot, role = head.partition(".")
    typ = next((t for t in pfd.get("typicals", []) or [] if isinstance(t, dict) and t.get("code") == code), None) if dot else None
    rec = next((s for s in (typ or {}).get("sub", []) or [] if isinstance(s, dict) and s.get("role") == role), None)
    if rec is None:
        return None
    if noz:
        master = next((s for s in typ["sub"] if isinstance(s, dict) and s.get("role") == rec.get("same_as")), rec) if rec.get("same_as") else rec
        hit = any(c.get("kind", "nozzle") == "nozzle" and noz in (c.get("name"), c.get("role")) and db.nozzle_rank(c.get("role")) == "mount"
                  for c in master.get("components") or [] if isinstance(c, dict))
    else:
        hit = db.made_to_mount(str(rec.get("class") or ""), variant_text(rec.get("attrs")))
    return {"ref": head, "tag": None, "typical": code, "role": role} if hit else None


def mount_or_line(db, pfd: dict, frm: str, to: str) -> dict | None:
    """0.16.18: the mount `from -> to` stands for (as parse_mount), whichever end the instrument is written at; None: a line or a signal,
    for connect(). An object made to be mounted never becomes the end of a line: what cannot be mounted this way is refused, with
    what to write instead (OpError not_a_mount / typical_instance).
    0.16.28 (plan 28/12 §0ter): an object of a typical written CODE.role is mounted inside its typical — on CODE.host:N or on a tap of a
    line of the typical, CODE:L1 (typ_mount.parse: kind typ_nozzle / typ_tap); an object of an instance is still refused, with what to write."""
    from . import typ_mount
    from .core import OpError
    frm, to = (frm or "").strip(), (to or "").strip()
    a, b = _mount_end(db, pfd, frm), _mount_end(db, pfd, to)
    if not a and not b:
        for x, y in ((frm, to), (to, frm)):               # 0.16.28: a valve of the typical on a tap of a line of the typical
            if typ_mount.is_typ_line(pfd, y) and typ_mount.item_of(pfd, x):
                return typ_mount.parse(db, pfd, x, y)
        return parse_mount(db, frm, to)                 # a valve on a tap, or an ordinary connection
    if a and b:
        raise OpError("not_a_mount", _("{frm} -> {to}: both are objects that are mounted — each goes on a nozzle of its host (HOST:nozzle) or on a tap of a line (L0012)")
                      .format(frm=frm, to=to))
    it, host = (a, to) if a else (b, frm)
    if ":" not in (frm if a else to) and db.scalar("SELECT 1 FROM terminal WHERE code = ? AND kind IN ('control', 'electrical')", (host.partition(":")[0],)):
        return None                                     # the bare tag to a PLC or an MCC: a signal, connect() asks for its component
    if it["typical"] and it["tag"] is None:             # 0.16.28: CODE.role, mounted inside the typical
        return typ_mount.parse(db, pfd, it["ref"], host)
    if it["typical"]:
        raise typical_mount_refused(it, host, db)
    code, dot, role = host.partition(":")[0].partition(".")
    if dot and any(isinstance(t, dict) and t.get("code") == code for t in pfd.get("typicals", []) or []):
        raise OpError("not_a_mount", _("{host} is a nozzle of the typical {code}, the same in every instance, and {tag} is one object of the plant: mount it on the "
                                       "nozzle of one instance (the tag of its {role}, then the nozzle)").format(host=host, code=code, tag=it["ref"], role=role))
    m = parse_mount(db, frm if a else to, host)
    if m:
        return m
    if TAG_RE.match(host):
        raise OpError("not_a_mount", _("{tag} is mounted on a nozzle: write it, {host}:nozzle (describe lists the nozzles), or use mount_by_role").format(tag=it["ref"], host=host))
    raise OpError("not_a_mount", _("{tag} cannot be joined to {host}: its process connection is mounted on a nozzle (HOST:nozzle) or on a tap of a line (L0012), "
                                   "never the end of a line").format(tag=it["ref"], host=host))


def typical_mount_refused(it: dict, host: str | None = None, db=None):
    """The refusal of a mount for an object of an instance of a typical ({ref, typical, role[, equipment]}): it is mounted in the typical,
    for every instance. 0.16.28: the message writes the call to make — mount with CODE.role, and the host in the typical when it is an
    object of the same instance (CODE.host:N) or one of its lines."""
    from .core import OpError
    name = f"{it['typical']}.{it['role']}"
    on = f"{it['typical']}.host:N | {it['typical']}:L1"
    head, _sep, noz = (host or "").partition(":")
    if db is not None and it.get("equipment") and TAG_RE.match(head) and noz:
        r = db.rows("SELECT se.role FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE t.tag15p = ? AND se.equipment_id = ? AND se.status = 'active'",
                    (head, it["equipment"]))
        if r and r[0]["role"]:
            on = f"{it['typical']}.{r[0]['role']}:{noz}"
    return OpError("typical_instance", _("{ref} belongs to the typical {code}: no line is made — it is mounted once in the typical, for every instance: "
                                         "mount item={name} on={on}").format(ref=it["ref"], code=it["typical"], name=name, on=on))


def _item_place(db, piping: dict, item: dict, skip_line: int | None = None) -> str | None:
    """Where the object already is, as the files say it: a tap of a line or the 'inline' of a line (None: nowhere)."""
    for ln in piping.get("lines", []) or []:
        if ln.get("typical"):
            continue
        label = _line_label(ln)
        if item["tag"] in [str(x) for x in (ln.get("inline") or [])]:
            return _("in-line on line {line}").format(line=label)
        for tp in ln.get("taps") or []:
            if isinstance(tp, dict) and str(tp.get("item") or "") == item["tag"] and ln.get("number") != skip_line:
                return _("on the tap {tap} of line {line}").format(tap=tp.get("name") or "?", line=label)
    return None


def host_connection(db, host_sid: int, nozzle: str) -> dict:
    """0.15.15: size, rating and connection of the nozzle of a host, from the database: {size: [25, 'DN'], connection, rating}."""
    out = {}
    for r in db.rows("SELECT a.key, a.value, a.uom FROM attr a JOIN component co ON co.id = a.owner_id AND a.owner_kind = 'component' "
                     "WHERE co.sub_equipment_id = ? AND co.name = ? AND a.key IN ('size', 'rating', 'connection')", (host_sid, nozzle)):
        v = r["value"]
        if r["key"] == "size":
            try:
                f = float(v)
                v = [int(f) if f == int(f) else f, r["uom"] or "DN"]
            except (TypeError, ValueError):
                v = [v, r["uom"]] if r["uom"] else v
        out[r["key"]] = v
    return out


def complete_for_mount(db, rec: dict, cls: str, host: dict | None = None) -> list[str]:
    """0.15.15: an object mounted (on a nozzle or a tap) gets the components its class requires and it does not have yet — the
    process connection of an instrument above all, and its signal. The new mount connection takes size, rating and the mating
    connection of the host nozzle when they are known. `rec` is the record of the item in the PFD model (changed in place); returns
    the descriptions of what was added. A 'same as' copy has the components of its master: nothing is added."""
    if not isinstance(rec, dict) or str(rec.get("same_as") or "").strip() or not db.made_to_mount(cls, variant_text(rec.get("attrs"))):
        return []
    comps = rec.get("components") if isinstance(rec.get("components"), list) else []
    added = db.standard_components(cls, [c for c in comps if isinstance(c, dict)], ("R",), variant=variant_text(rec.get("attrs")))
    if not added:
        return []
    host = host or {}
    for c in added:
        if c.get("kind") == "nozzle" and db.nozzle_rank(c.get("role")) == "mount":
            a = {k: host[k] for k in ("size", "rating") if host.get(k) not in (None, "")}
            if host.get("connection"):
                a["connection"] = db.mating(host["connection"])
            if a:
                c["attrs"] = a
    rec["components"] = comps + added
    return [str(c.get("description") or c.get("role") or c["name"]).lower() for c in added]


def _added_text(added: list[str]) -> str:
    return (" — " + _("added: {what}").format(what=", ".join(added))) if added else ""


def _plain_rec(pfd: dict, tag: str) -> dict | None:
    for eq in pfd.get("equipment", []) or []:
        if eq.get("typical"):
            continue
        for rec in eq.get("sub", []) or []:
            if str(rec.get("tag") or "") == tag:
                return rec
    return None


def tap_refused(catalog: dict, cls: str | None) -> bool:
    """0.15.28 (point 19): an in-line class that does not go on a tap — a tap is a branch (drain, vent, sampling point), the line
    does not pass through what is on it. Only the classes of 'tap_valve_classes' (HV, XV, SMP) may; a check valve, a sight glass,
    a flow element, a control valve… go in the line ('inline'). Instruments, caps and the other classes are not concerned."""
    inline = set(catalog.get("inline_classes", []))
    return bool(cls) and cls in inline and cls not in set(catalog.get("tap_valve_classes", inline))


def in_line_refused(db, piping: dict, item: dict) -> None:
    """0.15.59 (point 56): an object in a line (in the 'inline' of a line) is not mounted — a mounted object hangs on one nozzle, an
    in-line one sits between two pieces of line; nor one whose every nozzle is an end of a line (a valve between two lines).
    OpError already_in_line / nozzles_on_lines."""
    from .core import OpError
    nz = [dict(r) for r in db.rows("SELECT name, role FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' ORDER BY id", (item["sid"],))]
    use = line_use(piping, nz, item["tag"])
    if use["inline"]:
        raise OpError("already_in_line", _("{tag} is in-line on {line}: a mounted object hangs on one nozzle, an in-line one sits between two "
                                           "pieces of line — take it off the line first").format(tag=item["tag"], line=use["inline"][1]))
    if nz and len(use["ends"]) >= len(nz):
        raise OpError("nozzles_on_lines", _("{tag}: every nozzle is the end of a line ({list}) — nothing is left to sit on a host: Disconnect "
                                            "one of them first").format(tag=item["tag"], list=", ".join(f"{k} {v[1]}" for k, v in use["ends"].items())))


def mount(db, pfd: dict, piping: dict, m: dict, after: str | None = None, tap_role: str | None = None) -> dict:
    """Write the mount into the model that owns it: 'mounted_on' of the item (PFD model) for a nozzle, the tap of the line
    (piping model) for a line. Returns {model, message, index, pfd_changed}; the caller saves and loads that model — and first the
    PFD model when pfd_changed (0.15.15: the components the mounted object was missing were added to it).
    0.16.28: an object of a typical (kind typ_nozzle / typ_tap) goes to typ_mount.mount; `after` (an element of the line: an in-line
    object, a tap by its name or by what it carries) places a NEW tap along the line — without it, at the end. 0.16.34 (issue #5):
    tap_role (piping.TAP_END_ROLES: drain, vent, sample, flush) is the role of the tap — the new one, or the open one named."""
    if tap_role and m["kind"] in ("nozzle", "typ_nozzle"):
        from .core import OpError
        raise OpError("bad_option", _("tap_role is the role of a tap of a line: {ref} is a nozzle").format(ref=m.get("nozzle") or "?"))
    if m["kind"] in ("typ_nozzle", "typ_tap"):
        from . import typ_mount
        return typ_mount.mount(db, pfd, piping, m, after, tap_role)
    item = m["item"]
    in_line_refused(db, piping, item)               # 0.15.59 (point 56): an in-line object is not mounted
    if m["kind"] == "nozzle":
        ref = f"{m['host']}:{m['nozzle']}"
        if m["host_sid"] == item["sid"]:
            raise ValueError(_("{tag}: an object is not mounted on itself").format(tag=item["tag"]))
        other = db.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.mounted_on_id = ? AND se.mounted_on_nozzle = ? "
                        "AND se.status = 'active' AND se.id <> ?", (m["host_sid"], m["nozzle"], item["sid"]))
        if other:
            raise ValueError(_("{ref} already carries {other}: one object per nozzle").format(ref=ref, other=other[0]["tag15p"]))
        ti = _taken(piping, ref)
        if ti is not None:
            raise ValueError(_("{ref} is an end of line {line}: a nozzle carries a line or a mounted object, not both").format(ref=ref, line=_line_label(piping["lines"][ti])))
        where = _item_place(db, piping, item)
        if where:
            raise ValueError(_("{tag} is already {where}: take it away from there first (piping model)").format(tag=item["tag"], where=where))
        for ei, eq in enumerate(pfd.get("equipment", []) or []):
            for si, rec in enumerate(eq.get("sub", []) or []):
                if str(rec.get("tag") or "") == item["tag"] and not eq.get("typical"):
                    old = rec.get("mounted_on")
                    rec["mounted_on"] = ref
                    rec.pop("mounted_side", None)       # 0.15.55: a new place: the side is proposed again from the flow
                    added = complete_for_mount(db, rec, item["class"], host_connection(db, m["host_sid"], m["nozzle"]))
                    return {"model": "pfd", "index": (ei, si), "message": (_("{tag} mounted on {ref} (it was on {old})") if old else _("{tag} mounted on {ref}"))
                            .format(tag=item["tag"], ref=ref, old=old) + _added_text(added), "added": added}
        raise ValueError(_("{tag} is not an item of a plain equipment in the PFD model (an instance of a typical: set 'mounted_on' of the item in the typical)").format(tag=item["tag"]))
    idx = next((i for i, ln in enumerate(piping.get("lines", []) or []) if not ln.get("typical") and str(ln.get("number") or "").isdigit() and int(ln["number"]) == m["number"]), None)
    if idx is None:
        raise KeyError(_("line {line} is not a line of the piping model (a line of a typical: add the tap to the typical's line)").format(line=f"{m['number']:04d}"))
    ln = piping["lines"][idx]
    if tap_refused(db.catalog, item["class"]):
        raise ValueError(_("{tag} ({cls}) does not go on a tap: a tap is a branch and the line does not pass through it — put it in the line "
                           "with + in-line object… (only {classes} go on a tap: drain, vent, sampling)")
                         .format(tag=item["tag"], cls=item["class"], classes=", ".join(db.catalog.get("tap_valve_classes", []))))
    host = db.rows("SELECT ht.tag15p AS tag, se.mounted_on_nozzle AS noz FROM sub_equipment se JOIN v_tag ht ON ht.sub_equipment_id = se.mounted_on_id WHERE se.id = ?", (item["sid"],))
    if host:
        raise ValueError(_("{tag} is already mounted on {host}: clear 'mounted_on' of the item first (PFD model)").format(tag=item["tag"], host=f"{host[0]['tag']}:{host[0]['noz']}"))
    where = _item_place(db, piping, item)
    if where:
        raise ValueError(_("{tag} is already {where}: take it away from there first (piping model)").format(tag=item["tag"], where=where))
    if not isinstance(ln.get("taps") or [], list):
        raise ValueError(_("line {line}: 'taps' is not a list — correct it in the line form").format(line=_line_label(ln)))
    taps = ln.setdefault("taps", [])
    if m["tap"]:
        tp = next((t for t in taps if isinstance(t, dict) and t.get("name") == m["tap"]), None)
        if tp is None:
            raise KeyError(_("line {line} has no tap {tap}: write L{line} alone for a new tap").format(line=_line_label(ln), tap=m["tap"]))
        if str(tp.get("item") or "").strip() not in ("", "-"):
            raise ValueError(_("tap L{line}:{tap} already carries {other}: one object per tap").format(line=_line_label(ln), tap=m["tap"], other=tp["item"]))
        tp["item"] = item["tag"]
        if tap_role:
            tp["role"] = tap_role
        added = complete_for_mount(db, _plain_rec(pfd, item["tag"]), item["class"])
        return {"model": "piping", "index": idx, "pfd_changed": bool(added), "added": added,
                "message": _("{tag} mounted on the tap L{line}:{tap}").format(tag=item["tag"], line=_line_label(ln), tap=m["tap"]) + _added_text(added)}
    k_after = None
    from .. import piping_order as po
    if after:                                           # 0.16.28: where along the line
        seq = po.sequence(ln)
        k_after = next((k for k, e in enumerate(seq) if (e["kind"] == "inline" and str(e["ref"]) == after) or (e["kind"] == "tap" and isinstance(e["ref"], dict)
                        and after in (e["ref"].get("name"), f"tap:{e['ref'].get('name')}", str(e["ref"].get("item") or "")))), None)
        if k_after is None:
            from .core import OpError
            raise OpError("not_same_line", _("{other} is not on that line").format(other=after))
    role = tap_role or ("instrument" if item["class"] in db.catalog.get("instrument_codes", {}) else "spare" if item["class"] == "CAP" else None)
    taps.append({k: v for k, v in (("role", role), ("item", item["tag"])) if v})
    po.place(ln, "tap", len(taps) - 1, k_after)          # without `after`: at the end, written so (a tap with no `after` is read at the start)
    left, right = po.between(ln, item["tag"])
    added = complete_for_mount(db, _plain_rec(pfd, item["tag"]), item["class"])
    return {"model": "piping", "index": idx, "pfd_changed": bool(added), "added": added,
            "message": _("a new tap on line {line} carries {tag}, between {left} and {right} — its name (T1, T2…) comes with the Load; role and place along the "
                         "line in the line form").format(tag=item["tag"], line=_line_label(ln), left=left, right=right) + _added_text(added)}


def _taken(piping: dict, ref: str) -> int | None:
    """Index of the line of the file that already starts or ends at this nozzle / terminal (a terminal may feed one line only too)."""
    for i, ln in enumerate(piping.get("lines", [])):
        if ln.get("typical"):
            continue
        if str(ln.get("from", "")) == ref or str(ln.get("to", "")) == ref:
            return i
    return None


def prepare_tee(db, pfd: dict, piping: dict, a: dict) -> dict | None:
    """When `a` (an outlet or a terminal) already feeds a line: the TEE record to add to the PFD model, in the equipment of the
    outlet's object (for a terminal: of the object at the other end of its line). Returns {equipment_index, equipment_id, name} or None."""
    eqs = pfd.get("equipment", [])
    sid = a["sid"]
    if sid is None:                                  # terminal: the equipment of the item its line goes to
        ti = _taken(piping, a["ref"])
        if ti is None:
            return None
        other = str(piping["lines"][ti].get("to") or "")
        tag = other.split(":")[0]
        sid = db.scalar("SELECT sub_equipment_id FROM v_tag WHERE tag15p = ? AND status = 'active'", (tag,))
        if sid is None:
            raise ValueError(_("the line from {ref} ends at {other}, which has no loaded object: cannot place the tee").format(ref=a["ref"], other=other))
    eid = db.scalar("SELECT equipment_id FROM sub_equipment WHERE id = ?", (sid,))
    idx = next((i for i, e in enumerate(eqs) if e.get("id") is not None and int(e["id"]) == int(eid)), None)
    if idx is None or eqs[idx].get("typical"):
        raise ValueError(_("{tag} belongs to an instance of a typical: add the tee in the typical, then connect").format(tag=a["tag"]))
    name = _("Tee at {ref}").format(ref=a["ref"])
    n = 2
    base = name
    while any(s.get("class") == "TEE" and s.get("name") == name for s in eqs[idx].get("sub", []) or []):
        name = f"{base} {n}"; n += 1
    eqs[idx].setdefault("sub", []).append({"class": "TEE", "name": name, "behaviour": "fitting",
                                           "components": [{"name": "N1", "kind": "nozzle", "role": "port_1", "direction": "in"},
                                                          {"name": "N2", "kind": "nozzle", "role": "port_2", "direction": "out"},
                                                          {"name": "N3", "kind": "nozzle", "role": "port_3", "direction": "bidir"}]})
    return {"equipment_index": idx, "equipment_id": int(eid), "name": name}


LINE_REF_RE = re.compile(r"^L(\d{1,5})$", re.I)
SPLIT_KEEP = ("number", "to", "inline", "taps", "tap_next", "values", "stream", "fraction", "utility")
BRANCH_DATA = ("fluid", "pipe_class", "insulation", "insulation_thickness", "tracing", "design_pressure", "design_temperature", "test")


def split_with_tee(piping: dict, li: int, k: int, tee: str) -> tuple[dict, dict]:
    """0.16.62 (#34): line li cut at place k of its sequence (0 = right after its start, len = right before its end) by the tee `tee`:
    the elements before k stay before the tee, those after go after it, each where it was. The number stays on the piece that keeps
    elements before the tee (on the piece after it when the tee is at the start, as for the tee of an outlet); the other piece is new
    (its number at the Load) and has the same data (service, class, DN, insulation, design). Returns (piece before, piece after)."""
    from .. import piping_order as po
    lines = piping["lines"]
    ln = lines[li]
    seq = po.sequence(ln)
    first, second = seq[:k], seq[k:]
    other = {key: v for key, v in ln.items() if key not in SPLIT_KEEP}
    if k == 0:                                   # the number goes after the tee (the outlet case)
        before, after = other, ln
        before["from"], before["to"] = ln["from"], f"{tee}:N1"
        after["from"] = f"{tee}:N2"
        po.write(after, second)
        lines.insert(li, before)
    else:
        before, after = ln, other
        after["from"], after["to"] = f"{tee}:N2", ln.get("to")
        before["to"] = f"{tee}:N1"
        po.write(before, first)
        po.write(after, second)
        lines.insert(li + 1, after)
    return before, after


def tee_tag(db, tee: dict) -> str | None:
    return db.scalar("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.equipment_id = ? "
                     "AND se.class_code = 'TEE' AND se.name = ? AND se.status = 'active'", (tee["equipment_id"], tee["name"]))


def nozzle_dn(db, end: dict) -> int | None:
    """0.11.13: the DN proposed for a line from the size attribute of a nozzle end ('DN50', '50'; inches are not converted)."""
    if not end or end.get("kind") != "nozzle" or not end.get("sid"):
        return None
    v = db.scalar("SELECT a.value FROM attr a JOIN component co ON co.id = a.owner_id WHERE a.owner_kind = 'component' "
                  "AND co.sub_equipment_id = ? AND co.name = ? AND a.key = 'size'", (end["sid"], end["nozzle"]))
    m = re.search(r"(\d+)", str(v or ""))
    return int(m.group(1)) if m and not str(v).strip().endswith('"') else None


def _set_dn(db, ln: dict, *ends):
    if ln.get("dn"):
        return
    dns = [d for d in (nozzle_dn(db, e) for e in ends) if d]
    if dns:
        ln["dn"] = max(dns)


def connect(db, piping: dict, a: dict, b: dict, service: str | None = None, tee_tag_: str | None = None) -> dict:
    """Join two ends in the piping model. Returns {action, index, message}. Actions: 'line' (new complete line), 'draft' (new
    open line ending at an in-line object), 'extend' (an in-line object appended to a draft), 'close' (a draft completed),
    'tee' (a tee inserted on the existing line of `a`, new branch created)."""
    lines = piping.setdefault("lines", [])
    svc = (service or "").strip() or a.get("service") or b.get("service") or None
    if a["kind"] == "inline":                        # continue the draft that ends at this object
        di = next((i for i, ln in drafts(piping) if (ln.get("inline") or [None])[-1] == a["tag"]), None)
        if di is None:
            raise ValueError(_("no open line ends at {tag}: connect its upstream end first (tank:outlet -> {tag})").format(tag=a["tag"]))
        ln = lines[di]
        if b["kind"] == "inline":
            if b["tag"] in (ln.get("inline") or []):
                raise ValueError(_("{tag} is already on this line").format(tag=b["tag"]))
            ln["inline"].append(b["tag"])
            return {"action": "extend", "index": di, "message": _("{tag} added to the open line from {frm} ({n} in-line objects) — connect its downstream end to close it")
                    .format(tag=b["tag"], frm=ln["from"], n=len(ln["inline"]))}
        if _taken(piping, b["ref"]) is not None and b["kind"] == "nozzle":
            raise ValueError(_("{ref} is already on line {other}: an inlet takes one line — to join one more branch into it, connect to the line: "
                               "to = L{other} (before / after an element of it); a tee is placed there").format(ref=b["ref"], other=_line_label(lines[_taken(piping, b['ref'])])))
        ln["to"] = b["ref"]
        if svc and not ln.get("service"):
            ln["service"] = svc
        _set_dn(db, ln, b)
        return {"action": "close", "index": di, "message": _("line {frm} → {to} closed through {inline}").format(frm=ln["from"], to=ln["to"], inline=", ".join(ln["inline"]))}
    # a is a nozzle or a terminal: the start of a new line
    if a["kind"] == "nozzle" and a.get("direction") == "in":
        raise ValueError(_("{ref} is an inlet: a line starts from an outlet or a terminal — swap the two ends").format(ref=a["ref"]))
    if b["kind"] == "nozzle" and b.get("direction") == "out" and a["kind"] == "nozzle":
        raise ValueError(_("{ref} is an outlet: a line ends at an inlet, an in-line object or a terminal").format(ref=b["ref"]))
    if b["kind"] != "inline" and _taken(piping, b["ref"]) is not None:
        raise ValueError(_("{ref} is already on line {other} — to join one more branch into it, connect to the line: to = L{other} (before / after "
                           "an element of it); a tee is placed there").format(ref=b["ref"], other=_line_label(lines[_taken(piping, b['ref'])])))
    ti = _taken(piping, a["ref"])
    start = a["ref"]
    message_tee = ""
    if ti is not None:                               # the outlet already feeds a line: cut it with a tee
        if not tee_tag_:
            raise ValueError(_("{ref} already feeds line {other}: a tee is needed (the page does it)").format(ref=a["ref"], other=_line_label(lines[ti])))
        old = lines[ti]
        if str(old.get("from")) != a["ref"]:
            raise ValueError(_("{ref} is the end of line {other}, not its start: connect from the other side").format(ref=a["ref"], other=_line_label(old)))
        stub = {k: v for k, v in old.items() if k not in ("number", "to", "inline", "taps", "tap_next", "values", "stream", "fraction", "utility")}   # 0.13.0: the taps stay on the line that keeps its number
        stub["from"], stub["to"] = a["ref"], f"{tee_tag_}:N1"
        old["from"] = f"{tee_tag_}:N2"
        lines.insert(ti, stub)
        start = f"{tee_tag_}:N3"
        svc = svc or old.get("service")
        message_tee = _("tee {tee} inserted on line {other}; ").format(tee=tee_tag_, other=_line_label(old))
    new = {"from": start}
    if svc:
        new["service"] = svc
    if ti is not None:                               # 0.13.16: the branch of a tee starts with the data of the line it leaves
        for k in ("fluid", "pipe_class", "insulation", "insulation_thickness", "tracing", "design_pressure", "design_temperature", "test"):
            if old.get(k) not in (None, ""):
                new[k] = old[k]
    _set_dn(db, new, a, b)                           # 0.11.13: DN from the nozzle size
    if b["kind"] == "inline":
        new["inline"] = [b["tag"]]
        lines.append(new)
        return {"action": "draft", "index": len(lines) - 1, "message": message_tee + _("open line from {frm} through {tag}: connect its downstream end to close it").format(frm=start, tag=b["tag"])}
    new["to"] = b["ref"]
    lines.append(new)
    return {"action": "tee" if ti is not None else "line", "index": len(lines) - 1,
            "message": message_tee + _("line {frm} → {to} created{svc} — the number comes at the piping Load; set class, DN and values in its form")
            .format(frm=start, to=b["ref"], svc=(" (" + svc + ")") if svc else "")}


def channel_type(ref: str) -> str:
    """0.16.62 (#47): the type of a signal proposed from the channel of a PLC — AI / AO: '4-20mA', DI / DO: '24 VDC' (digital in the I/O
    list); '' when the channel says nothing."""
    ch = str(ref or "").rpartition(":")[2].strip().upper()
    if ch.startswith(("AI", "AO")):
        return "4-20mA"
    if ch.startswith(("DI", "DO")):
        return "24 VDC"
    return ""


def connect_signal(db, ctrl: dict, a: dict, b: dict, type_: str | None = None, cable: str | None = None, note: str | None = None) -> dict:
    """0.11.11: a signal / power connection in the control model (section 'connections'). Both ends signal, or both electrical
    (a control terminal counts as signal, an electrical one as electrical); not two terminals; not two inputs / two outputs."""
    if a["kind"] != b["kind"]:
        # one exception: a signal component on an electrical terminal (motor thermistor to the PTC relay of the MCC) — a signal connection
        term, comp = (a, b) if a.get("system") else (b, a)
        if not (term.get("system") and term["kind"] == "electrical" and not comp.get("system") and comp["kind"] == "signal"):
            raise ValueError(_("{frm} -> {to}: a {ka} end and a {kb} end — signals connect to signals / a control terminal (or a board), power to power / an electrical terminal")
                             .format(frm=a["ref"], to=b["ref"], ka=a["kind"], kb=b["kind"]))
    kind = a["kind"] if not a.get("system") else b["kind"]
    if a.get("system") and b.get("system"):
        raise ValueError(_("{frm} -> {to}: two terminals — one end must be a component of an item").format(frm=a["ref"], to=b["ref"]))
    if a.get("direction") == b.get("direction") and a.get("direction") in ("in", "out"):
        raise ValueError(_("{frm} -> {to}: both ends are '{d}' — a signal goes from an output to an input").format(frm=a["ref"], to=b["ref"], d=a["direction"]))
    rows = ctrl.setdefault("connections", [])
    for ln in rows:
        if {str(ln.get("from")), str(ln.get("to"))} == {a["ref"], b["ref"]}:
            raise ValueError(_("{frm} -> {to} is already connected").format(frm=a["ref"], to=b["ref"]))
    for end in (a, b):
        if not end.get("system"):
            other = next((ln for ln in rows if end["ref"] in (str(ln.get("from")), str(ln.get("to")))), None)
            if other and end["kind"] == "signal" and end.get("direction") == "in":
                raise ValueError(_("{ref} is already fed by {frm} -> {to}: an input takes one signal").format(ref=end["ref"], frm=other.get("from"), to=other.get("to")))
    typ = (type_ or "").strip() or a.get("service") or b.get("service") or ""
    proposed = False
    if not typ and kind == "signal":                 # 0.16.62 (#47): from the kind of channel, so that the I/O list has its type
        typ = channel_type(a["ref"] if a.get("system") else b["ref"] if b.get("system") else "")
        proposed = bool(typ)
    new = {"from": a["ref"], "to": b["ref"]}
    if typ:
        new["type"] = typ
    for k, v in (("cable", cable), ("note", note)):
        if str(v or "").strip():
            new[k] = str(v).strip()
    rows.append(new)
    return {"action": "signal" if kind == "signal" else "power", "index": len(rows) - 1,
            "message": _("{kind} connection {frm} → {to} written to the control model{typ} — Load the control model; cable and note in its form")
            .format(kind=_("signal") if kind == "signal" else _("power"), frm=a["ref"], to=b["ref"],
                    typ=(" (" + typ + (", " + _("type from the channel") if proposed else "") + ")") if typ else "")}


def line_use(piping: dict, nozzles: list, ref: str, typical: str | None = None) -> dict:
    """0.15.56 → 0.15.59 (point 56): what the lines of the piping model do with an object — {"inline": (line index, label) or None, "ends": {nozzle name:
    (line index, label)}}. `ref` is the tag of a plain object, or CODE.role of an object of the typical `typical`; `nozzles` its
    nozzles [{name, role}] (a line names a nozzle by its name or by its role)."""
    from ..piping import typ_line_label
    names = {}
    for c in nozzles or []:
        if isinstance(c, dict) and c.get("name"):
            names[str(c["name"])] = str(c["name"])
            if c.get("role"):
                names.setdefault(str(c["role"]), str(c["name"]))
    alias = {ref} | ({ref.split(".", 1)[1]} if typical and "." in ref else set())
    out = {"inline": None, "ends": {}}
    for i, ln in enumerate(piping.get("lines", []) or []):
        if not isinstance(ln, dict) or (ln.get("typical") or None) != (typical or None):
            continue
        label = typ_line_label(ln) if typical else _("line {line}").format(line=_line_label(ln))
        if out["inline"] is None and any(str(x) in alias for x in ln.get("inline") or []):
            out["inline"] = (i, label)
        for side in ("from", "to"):
            left, sep, right = str(ln.get(side) or "").rpartition(":")
            if sep and left == ref and right in names:
                out["ends"].setdefault(names[right], (i, label))
    return out


def _line_label(ln: dict) -> str:
    n = ln.get("number")
    return f"{int(n):04d}" if isinstance(n, int) or (isinstance(n, str) and n.isdigit()) else f"{ln.get('from')} → {ln.get('to') or '…'}"


def connected(db) -> list[dict]:
    """Every active line as a connection: from, in-line objects, to, number, service, network."""
    return [dict(r) for r in db.rows("SELECT number4, from_label, inline_items, to_label, service, network, unit_full FROM v_line WHERE status = 'active' ORDER BY number")]
