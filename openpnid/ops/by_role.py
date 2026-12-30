"""0.14.9 — joining by role, for the projects that do not detail their nozzles (project.json › project.nozzles = implicit):

  connect A -> B      the free outlet of A and the free inlet of B are found by themselves; one candidate on each side: the line is
                      made; more: the person chooses (the candidates of the role come first); none: said, nothing is made
  mount TT on TK      the free nozzle of the tank with the role the instrument needs (a temperature transmitter: temperature_probe);
                      more than one: the person chooses; none: a nozzle with that role is added to the tank (its data proposed,
                      to be detailed later) and the instrument is mounted on it

Nothing is ever chosen at random. The nozzles found or added are real nozzles of the model files: detailing them later changes
nothing else.
"""

from __future__ import annotations

import re

from ..i18n import _
from . import connections as cn

# the nozzle roles of the host an instrument goes on, by the letters of its class (first the most specific)
MOUNT_ROLES = {
    "LS": ("level_switch_high", "level_switch_low", "level_switch"),      # 0.15.6: one high nozzle, one low (level_switch: older tanks)
    "PDT": ("pressure_tap_in", "pressure_tap_out", "pressure_tap"), "PDS": ("pressure_tap_in", "pressure_tap_out", "pressure_tap"),
    "PSV": ("relief", "psv", "pressure_tap"), "PSE": ("relief", "psv", "pressure_tap"),   # 0.15.98: the relief nozzle where the class has one
    # (pump, compressor); 0.17.1 (decision of 30/12): on a tank its safety valve nozzle `psv`, before a pressure tap
    "PDI": ("pressure_tap_in", "pressure_tap_out", "pressure_tap"),             # 0.15.121: the classes of group A
    "PVRV": ("vent", "psv"), "VB": ("vent",), "FA": ("vent",),
    "BE": ("flame_detector",), "BS": ("flame_detector",), "BRN": ("burner",),
}
FIRST_LETTER = {"T": ("temperature_probe", "thermowell"), "L": ("level_probe",), "P": ("pressure_tap",)}
INLETS = ("inlet", "suction", "feed", "in")
OUTLETS = ("outlet", "discharge", "out")


def mount_roles(cls: str) -> tuple:
    """The nozzle roles an instrument of class `cls` is mounted on (empty: not by role, e.g. a flow transmitter goes in line)."""
    return MOUNT_ROLES.get(cls) or FIRST_LETTER.get((cls or "")[:1], ())


def _item(db, tag: str) -> dict | None:
    r = db.rows("SELECT se.id, se.class_code, se.name, e.typical_code FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                "JOIN equipment e ON e.id = se.equipment_id WHERE t.tag15p = ? AND se.status = 'active'", (tag,))
    return dict(r[0]) if r else None


def connect_candidates(db, frm: str, to: str) -> tuple[list[str], list[str]]:
    """([refs of A that can start the line], [refs of B that can end it]). An in-line object (a valve) is its own end."""
    inline = set(db.catalog.get("inline_classes", []))
    free = cn.orphans(db)

    def ends(tag: str, direction: str, roles: tuple) -> list[str]:
        it = _item(db, tag)
        if it is None:
            raise ValueError(_("{tag}: no such tagged item").format(tag=tag))
        if it["class_code"] in inline:
            return [tag]
        rows = [o for o in free if o["kind"] == "nozzle" and o["tag"] == tag and o["direction"] in (direction, "bidir")]
        rows.sort(key=lambda o: (o["role"] not in roles, o["direction"] != direction, o["nozzle"]))     # the role first
        return [o["ref"] for o in rows]
    return ends(frm, "out", OUTLETS), ends(to, "in", INLETS)


def mount_candidates(db, item: str, host: str) -> tuple[list[str], tuple]:
    """([HOST:nozzle that can carry the instrument], the roles looked for)."""
    it = _item(db, item)
    if it is None:
        raise ValueError(_("{tag}: no such tagged item").format(tag=item))
    if _item(db, host) is None:
        raise ValueError(_("{tag}: no such tagged item").format(tag=host))
    roles = mount_roles(it["class_code"])
    fn = (db.scalar("SELECT value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = ? AND key = 'switch_function'", (it["id"],)) or "").lower()
    if "level_switch_high" in roles and fn:            # 0.15.1: a high switch goes on the high nozzle (top), a low one on the low one
        first = "level_switch_high" if fn.startswith("high") else "level_switch_low" if fn.startswith("low") else ""
        if first:
            roles = (first,) + tuple(r for r in roles if r != first)
    if not roles:
        raise ValueError(_("{tag} ({cls}) is not mounted by role: put it on a line or choose the nozzle").format(tag=item, cls=it["class_code"]))
    rows = db.rows("SELECT nozzle, role FROM v_nozzle_list WHERE tag15p = ? AND line IS NULL AND COALESCE(carries, '') = ''", (host,))   # free: no line, nothing on it
    out = sorted((r for r in rows if (r["role"] or "") in roles), key=lambda r: (roles.index(r["role"]), r["nozzle"]))
    return [f"{host}:{r['nozzle']}" for r in out], roles


def add_nozzle(pfd: dict, host: str, role: str, item: str) -> str:
    """A nozzle with `role` added to the item `host` in the PFD model (in memory): its name (the next free N…). Refused for an
    object of a typical (the nozzle goes into the typical, for every instance)."""
    for e in pfd.get("equipment", []) or []:
        for s in e.get("sub", []) or []:
            if str(s.get("tag") or "") == host:
                comps = s.setdefault("components", [])
                used = [int(m[1]) for c in comps if (m := re.fullmatch(r"N(\d+)", str(c.get("name") or "")))]
                name = f"N{max(used, default=0) + 1}"
                comps.append({"name": name, "kind": "nozzle", "role": role, "direction": "bidir",
                              "description": _("added for {item} (by role)").format(item=item)})
                return name
        if e.get("typical"):
            continue
    raise ValueError(_("{host}: not found in the PFD model as a plain item (an object of a typical gets its nozzle in the typical)").format(host=host))
