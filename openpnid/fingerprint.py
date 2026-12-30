"""0.14.8 — fingerprints of the data of a project: a short hash of a named set of data (the items, the lines, the control rows…),
for the whole project or one unit. The workflow keeps the fingerprint of what a phase or a document was made of when it was
marked *completed*, and of what a step built on when it was done; a different fingerprint later means the data changed.

The data are read from the views of the database with the names a person reads (tags, line numbers, codes of cases and states),
never with the ids of the database: those of tagged items, loops or interlocks may differ on another computer, where the database
is rebuilt from the same model files, and the fingerprint must not. (The equipment id is written in the model files: it stays.)
"""

from __future__ import annotations

import hashlib
import json
import re

# name -> [(query, how to keep one unit: 'unit_full' (a column) | 'owner' (a tag / reference that starts with the unit) | None)]
DATASETS: dict[str, list[tuple[str, str | None]]] = {
    "units": [("SELECT * FROM v_unit", "unit_full")],
    "cases": [("SELECT code, name, description, sort FROM operating_case", None)],
    "states": [("SELECT code, name, description, sort FROM plant_state", None)],
    "piping_setup": [("SELECT * FROM pipe_class", None), ("SELECT code, title, grp FROM line_service WHERE project = 1", None)],
    "team": [("SELECT code, name, initials, email, organisation, active FROM project_user", None),
             ("SELECT deliverable, user_code, role FROM rasci", None)],
    "bfd_streams": [("SELECT * FROM v_stream WHERE level = 'BFD'", None)],
    "equipment": [("SELECT * FROM v_equipment WHERE status = 'active'", "unit_full")],
    "pfd_streams": [("SELECT * FROM v_stream WHERE level = 'PFD'", None)],
    "stream_values": [("SELECT * FROM v_stream_value", None)],
    "utilities": [("SELECT uc.equipment_id, oc.code AS case_code, ut.code AS utility, uc.value, uc.source FROM utility_consumption uc "
                   "JOIN operating_case oc ON oc.id = uc.case_id JOIN utility ut ON ut.id = uc.utility_id", None)],
    # the structure of the tagged items (what the next phases build on) — not their attributes
    "items": [("SELECT tag15p, tag_client, class_code, name, service, equipment_id, unit_full, behaviour, optional, status, typical, role, "
               "drives, driven_by, same_as FROM v_sub_equipment WHERE status = 'active'", "unit_full")],
    "item_attrs": [("SELECT owner, key, value, uom, status, target, min, max FROM v_attr WHERE owner_kind = 'sub_equipment'", "owner")],
    "nozzles": [("SELECT tag15p, nozzle, role, direction, service, size, rating, connection, facing, position, elevation, radius, "
                 "orientation, blind, material, rank, unit_full FROM v_nozzle_list", "unit_full")],
    # what is joined to what: the ends of the lines and their in-line objects, the mounted objects, signals and power
    "connections": [("SELECT line, network, unit_full, \"from\", \"to\", inline_items, typical FROM v_line_list", "unit_full"),
                    ("SELECT item, host_kind, host, host_tag, line, unit_full FROM v_mounted", "unit_full"),
                    ("SELECT kind, from_ref, to_ref, type, cable, unit_full FROM v_connection_row", "unit_full")],
    "line_data": [("SELECT * FROM v_line_list", "unit_full")],
    "control": [("SELECT * FROM v_setpoint", "unit_full"), ("SELECT * FROM v_alarm", "unit_full"), ("SELECT * FROM v_threshold", "unit_full"),
                ("SELECT * FROM v_interlock", "unit_full"), ("SELECT * FROM v_loop", "unit_full")],
    "motors": [("SELECT tag15p, name, equipment_id, unit_full, drives, driven_by, class_code, status FROM v_sub_equipment "
                "WHERE class_code IN ('MO', 'VSD') AND status = 'active'", "unit_full"),
               ("SELECT a.owner, a.key, a.value, a.uom, a.status FROM v_attr a WHERE a.owner_kind = 'sub_equipment' AND a.owner IN "
                "(SELECT tag15p FROM v_sub_equipment WHERE class_code IN ('MO', 'VSD'))", "owner")],
}
# 0.16.55 (issue #31): queries added to a dataset only when they find something — a project with nothing marked existing keeps the
# fingerprints it had (no document marked completed turns red for the new field)
WHEN_ANY: dict[str, list[tuple[str, str | None]]] = {
    "equipment": [("SELECT ref, unit_full, scope FROM v_scope WHERE kind = 'equipment' AND scope = 'existing'", "unit_full")],
    "items": [("SELECT ref, unit_full, scope FROM v_scope WHERE kind = 'item' AND scope_from = 'own'", "unit_full")],
    "motors": [("SELECT ref, unit_full, scope FROM v_scope WHERE kind = 'item' AND scope = 'existing'", "unit_full")],
    "connections": [("SELECT ref, unit_full, scope FROM v_scope WHERE kind = 'line' AND scope = 'existing'", "unit_full")],
    "line_data": [("SELECT ref, unit_full, scope FROM v_scope WHERE kind = 'line' AND scope = 'existing'", "unit_full")],
    "nozzles": [("SELECT ref, unit_full, scope FROM v_scope WHERE kind = 'item' AND scope = 'existing'", "unit_full")],
}
ID_COL = re.compile(r"(^|_)id$")
KEEP = {"equipment_id"}                  # written in the model files: the same on every computer


def _rows(db, sql: str, how: str | None, unit: str | None) -> list:
    args: tuple = ()
    if unit and how == "unit_full":
        sql, args = f"SELECT * FROM ({sql}) WHERE unit_full = ?", (unit,)
    elif unit and how == "owner":
        sql, args = f"SELECT * FROM ({sql}) WHERE owner LIKE ? || '%'", (unit,)
    try:
        cur = db.con.execute(sql, args)
    except Exception as e:               # noqa: BLE001 — a view of a newer schema not there yet: nothing, the same every time
        return [["?", type(e).__name__]]
    cols = [d[0] for d in cur.description]
    keep = [i for i, c in enumerate(cols) if c in KEEP or not ID_COL.search(c)]
    out = [[("" if r[i] is None else r[i]) for i in keep] for r in cur.fetchall()]
    return sorted(out, key=lambda r: json.dumps(r, default=str, ensure_ascii=False))


def of(db, names, unit: str | None = None) -> dict:
    """{dataset: hash} of the datasets `names` (unknown names are skipped), for the project or one unit."""
    out = {}
    for name in names:
        if name not in DATASETS:
            continue
        rows = [_rows(db, sql, how, unit) for sql, how in DATASETS[name]]
        for sql, how in WHEN_ANY.get(name, []):
            got = _rows(db, sql, how, unit)
            if got and got[0][:1] != ["?"]:              # found something (a database of before 0.16.55 has no v_scope: nothing)
                rows.append(got)
        out[name] = hashlib.sha1(json.dumps(rows, default=str, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    return out


def changed(before: dict, now: dict) -> list[str]:
    """The datasets whose fingerprint is different (or new) — in the order of `now`."""
    return [k for k, v in now.items() if before.get(k) != v]
