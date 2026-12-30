"""0.15 — the items of a spreadsheet into the project: a door in, once (an equipment list made elsewhere, in Excel or LibreOffice).

One row per tagged item. Columns, in any order (the header row names them; other names recognised, Italian too):
    cell (2 digits)  unit (3 digits, or cell + unit: 30010)  equipment (its name)  class (PU, TK… of the catalog)  name
    client tag (optional)  service (optional)  then any attribute of the catalog: its key (power_rated), with the unit of
    measure in the header ("power_rated [kW]") or in the cell ("5,5 kW")
The hierarchy is required (cell, unit, equipment, class, name): a row without it is left out with the reason, never guessed.
Cells, units and equipment that do not exist yet are created only when the person says so (create_missing). An item that exists
(same unit, equipment, class and name) is overwritten or skipped as the person decides, for each one or for all. Every value
written is `proposed`; the tags are given by the Load (a 15P tag in the sheet is never taken; a column tag goes to the client tag).
"""

from __future__ import annotations

import re

from .. import sheet_read
from ..db import with_attr_defaults
from ..i18n import _
from .core import OpError, op
from .read import option_match

HEADERS = {   # the name of a column (lower case, spaces and dashes as _) -> the field
    "cell": "cell", "cella": "cell", "cell_code": "cell",
    "unit": "unit", "unità": "unit", "unita": "unit", "unit_code": "unit",
    "equipment": "equipment", "equipment_name": "equipment", "apparecchiatura": "equipment", "gruppo": "equipment",
    "class": "class", "class_code": "class", "classe": "class", "code": "class", "type": "class",
    "name": "name", "item": "name", "item_name": "name", "description": "name", "descrizione": "name", "nome": "name",
    "tag": "tag_client", "client_tag": "tag_client", "tag_client": "tag_client", "tag_cliente": "tag_client",
    "service": "service", "servizio": "service",
    "cell_name": "cell_name", "nome_cella": "cell_name", "unit_name": "unit_name", "nome_unità": "unit_name", "nome_unita": "unit_name",
}
REQUIRED = ("cell", "unit", "equipment", "class", "name")
NUM_RE = re.compile(r"^\s*([-+]?\d+(?:[.,]\d+)?)\s*([^\d\s].*)?$")
UOM_IN_HEADER = re.compile(r"^(.*?)\s*(?:\[\s*(.+?)\s*\]|\(\s*([^()]+?)\s*\))\s*$")      # "key [bar(g)]" or "key (kW)"
CONVERT = {   # (from, to) -> factor: the few units a sheet writes differently from the catalog
    ("W", "kW"): 0.001, ("kW", "W"): 1000, ("kPa", "bar"): 0.01, ("bar", "kPa"): 100, ("MPa", "bar"): 10, ("bar", "MPa"): 0.1,
    ("Pa", "bar"): 1e-5, ("mbar", "bar"): 0.001, ("bar", "mbar"): 1000, ("m", "mm"): 1000, ("mm", "m"): 0.001, ("cm", "mm"): 10,
    ("l/h", "m3/h"): 0.001, ("m3/h", "l/h"): 1000, ("m³/h", "m3/h"): 1, ("rpm", "1/min"): 1, ("1/min", "rpm"): 1, ("t", "kg"): 1000, ("kg", "t"): 0.001,
}


def norm(text: str) -> str:
    return re.sub(r"[\s\-]+", "_", (text or "").strip().lower())


def _number(text: str):
    m = NUM_RE.match(text or "")
    if not m:
        return None, None
    return float(m[1].replace(",", ".")), (m[2] or "").strip() or None


def _value(raw: str, header_uom: str | None, spec: dict):
    """(value, uom, None) or (None, None, why): a number with its unit, converted to the catalog's when they differ; a text of the
    options as it is. Nothing guessed."""
    opts = spec.get("options")
    if opts:
        hit = option_match(raw, opts)                     # 0.15.98: also the short code (FC) or the words in brackets
        if hit is None and spec.get("open"):              # 0.17.3: the usual values, others as they are written
            hit = raw
        return (hit, None, None) if hit is not None else (None, None, _("'{value}' is not one of: {options}").format(value=raw, options=" | ".join(map(str, opts))))
    num, uom = _number(raw)
    want = spec.get("uom")
    if num is None:
        return (raw, None, None) if not want else (None, None, _("'{value}' is not a number").format(value=raw))
    uom = uom or header_uom
    if want and uom and uom != want:
        f = CONVERT.get((uom, want))
        if f is None:
            return None, None, _("'{value}': {uom} cannot be turned into {want}").format(value=raw, uom=uom, want=want)
        num = num * f
    value = int(num) if float(num).is_integer() else round(num, 6)
    return value, (want or uom), None


def plan(ws, rows: list[list[str]]) -> dict:
    """What the sheet would do: {items: [...], skipped: [(row, why)], missing: {cells, units, equipment}, existing: [keys],
    columns_ignored: [...]} — nothing written."""
    from .read import _attr_specs
    if not rows:
        raise OpError("refused", _("the sheet is empty"))
    head = [norm(h) for h in rows[0]]
    fields, attr_cols = {}, {}
    for i, h in enumerate(head):
        m = UOM_IN_HEADER.match(rows[0][i] or "")
        base, uom = (norm(m[1]), m[2] or m[3]) if m else (h, None)
        if base in HEADERS:
            fields.setdefault(HEADERS[base], i)
        elif base:
            attr_cols[i] = (base, uom)
    lack = [f for f in REQUIRED if f not in fields]
    if lack:
        raise OpError("refused", _("the sheet has no column {cols} (the hierarchy is required: cell, unit, equipment, class, name — the template of the "
                                   "dashboard has them)").format(cols=", ".join(lack)))
    db = ws.db
    units = {r["unit"] for r in db.rows("SELECT c.code || u.code AS unit FROM unit u JOIN cell c ON c.id = u.cell_id")}
    cells = {r["code"] for r in db.rows("SELECT code FROM cell")}
    pfd = ws.data("pfd")
    eqs = {(str(e.get("unit")), e.get("name")): e for e in pfd.get("equipment", []) or []}
    items, skipped, warn = [], [], []
    missing = {"cells": {}, "units": {}, "equipment": []}
    used_cols: set = set()
    for n, r in enumerate(rows[1:], start=2):
        if not any(r):
            continue
        get = {f: (r[i] if i < len(r) else "").strip() for f, i in fields.items()}
        cell, unit = get["cell"], get["unit"]
        if re.fullmatch(r"\d{5}", unit):
            cell, unit = cell or unit[:2], unit[2:]
        if not re.fullmatch(r"\d{2}", cell or "") or not re.fullmatch(r"\d{3}", unit or ""):
            skipped.append((n, _("cell '{cell}' and unit '{unit}': two and three digits (30, 010)").format(cell=cell, unit=unit)))
            continue
        if not get["equipment"] or not get["name"] or not get["class"]:
            skipped.append((n, _("equipment, class and name are required")))
            continue
        cls = get["class"].upper()
        if not db.class_known(cls):
            skipped.append((n, _("class '{cls}' is not in the catalog").format(cls=cls)))
            continue
        uf = cell + unit
        if cell not in cells:
            missing["cells"].setdefault(cell, get.get("cell_name") or _("Cell {code}").format(code=cell))
        if uf not in units:
            missing["units"].setdefault(uf, get.get("unit_name") or _("Unit {code}").format(code=uf))
        if (uf, get["equipment"]) not in eqs and get["equipment"] not in [e for u_, e in missing["equipment"] if u_ == uf] and \
                (unit, get["equipment"]) not in eqs:
            missing["equipment"].append((uf, get["equipment"]))
        specs = {s["key"]: s for s in _attr_specs(db, cls)}
        attrs = {}
        for i, (key, huom) in attr_cols.items():
            raw = (r[i] if i < len(r) else "").strip()
            if not raw:
                continue
            if key not in specs:
                continue
            used_cols.add(i)
            val, uom, why = _value(raw, huom, specs[key])
            if why:
                warn.append(_("row {n}, {key}: {why} — left out").format(n=n, key=key, why=why))
                continue
            attrs[key] = [val, uom] if uom else val
        tag = get.get("tag_client", "")
        if tag and re.fullmatch(r"\d{5}[A-Z]{2,6}\d{3}", tag):
            warn.append(_("row {n}: '{tag}' looks like a 15P tag — the tags are given by the Load; it is kept as the client tag").format(n=n, tag=tag))
        e = eqs.get((uf, get["equipment"])) or eqs.get((unit, get["equipment"]))
        exists = bool(e and any(s.get("class") == cls and s.get("name") == get["name"] for s in e.get("sub", []) or []))
        items.append({"row": n, "unit": uf, "equipment": get["equipment"], "class": cls, "name": get["name"], "tag_client": tag,
                      "service": get.get("service", ""), "attrs": attrs, "exists": exists,
                      "key": f"{uf}/{get['equipment']}/{cls}/{get['name']}"})
    ignored = [rows[0][i] for i in attr_cols if i not in used_cols and any((r[i] if i < len(r) else "") for r in rows[1:])]
    if ignored:
        warn.append(_("column(s) {cols}: not an attribute of the classes of the sheet — left out").format(cols=", ".join(ignored)))
    return {"items": items, "skipped": skipped, "warnings": warn, "existing": [i["key"] for i in items if i["exists"]],
            "missing": {"cells": missing["cells"], "units": missing["units"], "equipment": missing["equipment"]}}


@op("items_import", "write", "0.15: the tagged items of a spreadsheet (.csv, .ods, .xlsx) into the project, once — an equipment list made elsewhere. "
                             "Columns: cell, unit, equipment, class, name (required), client tag, service, attributes by their key (unit of "
                             "measure in the header 'power_rated [kW]' or in the cell '5,5 kW'). A row without the hierarchy is left out. "
                             "Missing cells, units, equipment: refused (code confirm_hierarchy) unless create_missing. Items that exist: refused "
                             "(code choose) unless existing says, for each key UNIT/EQUIPMENT/CLASS/NAME or '*', overwrite or skip. Every value "
                             "proposed; tags from the Load. Preview first.", group="build",
    params={"file": {"type": "string", "description": "path of the spreadsheet (relative to the project folder, or absolute)"},
            "sheet": {"type": "string", "description": "the sheet to read (default: the first)"},
            "create_missing": {"type": "boolean", "description": "create the cells, units and equipment the sheet names and the project has not"},
            "existing": {"type": "object", "description": "{'*': 'overwrite' | 'skip', 'UNIT/EQUIPMENT/CLASS/NAME': 'overwrite' | 'skip'}"}},
    required=("file",))
def items_import(ws, p, preview):
    from pathlib import Path
    from .setup import units_add
    from .write import merge_attrs
    f = Path(p["file"]).expanduser()
    if not f.is_absolute():
        f = ws.root / f
    try:
        rows = sheet_read.read(f, p.get("sheet") or None)
    except ValueError as e:
        raise OpError("refused", str(e)) from None
    pl = plan(ws, rows)
    miss = pl["missing"]
    if (miss["cells"] or miss["units"] or miss["equipment"]) and not p.get("create_missing"):
        parts = [_("cells {list}").format(list=", ".join(miss["cells"]))] if miss["cells"] else []
        parts += [_("units {list}").format(list=", ".join(miss["units"]))] if miss["units"] else []
        parts += [_("equipment {list}").format(list=", ".join(f"{u} {e}" for u, e in miss["equipment"]))] if miss["equipment"] else []
        raise OpError("confirm_hierarchy", _("the sheet names what the project has not: {list} — confirm to create them (create_missing)").format(list="; ".join(parts)),
                      {"missing": {"cells": miss["cells"], "units": miss["units"], "equipment": [f"{u} {e}" for u, e in miss["equipment"]]}})
    decide = dict(p.get("existing") or {})
    undecided = [k for k in pl["existing"] if decide.get(k, decide.get("*")) not in ("overwrite", "skip")]
    if undecided:
        raise OpError("choose", _("{n} item(s) already in the project: {list} — overwrite or skip (existing)").format(n=len(undecided), list=", ".join(undecided[:12])),
                      {"existing": undecided})
    changes = []
    if miss["cells"] or miss["units"]:
        res = units_add(ws, {"cells": [{"code": c, "name": n} for c, n in miss["cells"].items()],
                             "units": [{"cell": u[:2], "code": u[2:], "name": n} for u, n in miss["units"].items()]}, preview)
        changes += res.get("changes", [])
    pfd = ws.data("pfd")
    eqs = {(str(e.get("unit")), e.get("name")): e for e in pfd.get("equipment", []) or []}
    for u, name in miss["equipment"]:
        rec = {"unit": u, "name": name}
        pfd.setdefault("equipment", []).append(rec)
        eqs[(u, name)] = rec
        changes.append(_("new equipment '{name}' in unit {unit}").format(name=name, unit=u))
    made = updated = skipped = 0
    for it in pl["items"]:
        e = eqs.get((it["unit"], it["equipment"])) or eqs.get((it["unit"][2:], it["equipment"]))
        if e is None:
            continue
        if e.get("typical"):
            pl["warnings"].append(_("row {n}: {equipment} is an instance of a typical — its items belong to the typical, left out").format(n=it["row"], equipment=it["equipment"]))
            continue
        cur = next((s for s in e.get("sub", []) or [] if s.get("class") == it["class"] and s.get("name") == it["name"]), None)
        try:
            if cur is not None:
                if decide.get(it["key"], decide.get("*")) == "skip":
                    skipped += 1
                    continue
                if it["attrs"]:
                    cur["attrs"], _ch = merge_attrs(ws, it["class"], cur.get("attrs") if isinstance(cur.get("attrs"), dict) else {}, it["attrs"], None, "proposed")
                for k in ("tag_client", "service"):
                    if it[k]:
                        cur[k] = it[k]
                updated += 1
                changes.append(_("{key}: overwritten ({n} value(s), proposed)").format(key=it["key"], n=len(it["attrs"])))
            else:
                rec = {"class": it["class"], "name": it["name"]}
                for k in ("tag_client", "service"):
                    if it[k]:
                        rec[k] = it[k]
                if it["attrs"]:
                    rec["attrs"], _ch = merge_attrs(ws, it["class"], {}, it["attrs"], None, "proposed")
                with_attr_defaults(rec)                    # 0.15.58 (point 55): a new XV is born FC
                comps = ws.db.standard_components(it["class"], [], ("R",))
                if comps:
                    rec["components"] = comps
                e.setdefault("sub", []).append(rec)
                made += 1
        except OpError as err:
            pl["warnings"].append(_("row {n}: {why} — left out").format(n=it["row"], why=err.message))
    changes.append(_("{made} new item(s), {updated} overwritten, {skipped} skipped, {left} row(s) left out").format(
        made=made, updated=updated, skipped=skipped, left=len(pl["skipped"])))
    warnings = [_("row {n}: {why} — left out").format(n=n, why=why) for n, why in pl["skipped"]] + pl["warnings"]
    if preview:
        return {"changes": changes, "warnings": warnings, "data": {"plan": pl}}
    if made or updated or miss["equipment"]:
        ws.save("pfd", _("import of {file}").format(file=f.name))
        ws.load("pfd")
    return {"changes": changes, "warnings": warnings, "data": {"made": made, "updated": updated, "skipped": skipped, "left_out": len(pl["skipped"])}}


def template_csv(db) -> bytes:
    """The template of the import: the hierarchy, the client tag, the service and the usual attributes of the classes."""
    head = ["cell", "unit", "equipment", "class", "name", "client tag", "service", "design_pressure [bar(g)]", "design_temperature [°C]",
            "flow [m3/h]", "power_rated [kW]", "maker", "remarks"]
    rows = [head, ["30", "010", "Feed tank", "TK", "Feed tank", "T-101", "product buffer", "3", "120", "", "", "", ""],
            ["30", "010", "Feed tank", "PU", "Feed pump", "P-101", "transfer to the evaporator", "10", "120", "5", "", "", ""],
            ["30", "010", "Feed tank", "MO", "Feed pump motor", "", "", "", "", "", "4", "", ""]]
    import csv
    import io
    buf = io.StringIO()
    csv.writer(buf, delimiter=";").writerows(rows)
    return ("﻿" + buf.getvalue()).encode("utf-8")
