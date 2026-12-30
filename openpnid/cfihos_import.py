"""0.16.61 (point 94 of the list, second half): import of tables of CFIHOS 2.0 (IOGP JIP36), the ones the export of 0.16.41 writes and a
system that hands over plant data in that form would give:

  master_tag_equipment_register.csv   required: tag name, process unit code, tag description, tag class name (+ manufacturer company
                                      name, model part name)
  tag_property_value.csv              optional: tag name, property name, property value, unit of measure
  piping_line_list.csv                optional: the data of the lines that are already in the project (piping class, service code,
                                      nominal diameter, design pressure and temperature, insulation, remarks)
  tag_alias.csv                       optional (OpenPnID's own layout): tag name, client tag name

BY NAME ONLY, as the export: the tag class name and the property name are read back through cfihos_map.json; a name the map has not is
reported, never guessed. Everything is written PROPOSED. The tag of the file is the CLIENT TAG (the 15P tag is given by OpenPnID); an
object that has it already — or whose 15P tag it is, a file exported by OpenPnID — is updated instead of made again. Nothing is
deleted: an object of the project that the file has not is only counted. Lines are not made (they need nozzles): the lines of the file
that the project has not are listed. Never a drawing: Generate after the import.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

from .cfihos_export import FILES, load_map
from .i18n import _

TAG15 = re.compile(r"^\d{5}[A-Z]{2,6}\d{3}$")
EQUIPMENT_NAME = "Imported from CFIHOS"


def read_tables(folder) -> dict:
    """{register, values, lines, aliases}: the rows of each CSV of the folder (lists of dicts with lower-case column names)."""
    folder = Path(folder).expanduser()
    if not folder.is_dir():
        raise ValueError(_("{folder}: not a folder with the CSV tables of CFIHOS").format(folder=folder))
    out = {}
    for key in ("register", "values", "lines", "aliases"):
        f = folder / FILES[key]
        if not f.exists():
            out[key] = []
            continue
        with f.open(encoding="utf-8-sig", newline="") as fh:
            out[key] = [{(k or "").strip().lower(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(fh)]
    if not out["register"]:
        raise ValueError(_("{file} is missing or empty in {folder}: it is the table of the tags").format(file=FILES["register"], folder=folder))
    if "tag name" not in out["register"][0]:
        raise ValueError(_("{file}: no column 'tag name'").format(file=FILES["register"]))
    return out


def reverse_classes(cmap: dict) -> dict:
    """{tag class name (lower case): (class, {attribute: value} the rule of the class asks)} — the first class that names it."""
    out = {}
    for cls, rules in (cmap.get("classes") or {}).items():
        for r in rules:
            name = str(r.get("name") or "").lower()
            if not name or name in out:
                continue
            attrs = {k: v[0] for k, v in (r.get("when") or {}).items() if k != "variant" and v}
            out[name] = (cls, attrs)
    return out


def reverse_properties(cmap: dict) -> dict:
    """{property name (lower case): [(attribute, {only, uom})]} — more than one attribute may share a name (power, power_rated)."""
    out: dict = {}
    for key, spec in (cmap.get("properties") or {}).items():
        out.setdefault(str(spec.get("name") or "").lower(), []).append((key, spec))
    return out


def plan(db, pfd: dict, piping: dict, tables: dict) -> dict:
    """What the tables would do — nothing written: {items: [...], lines: [...], unknown: [...], warnings: [...], missing_units: [...],
    not_in_file: n}. An item: {tag, client, class, name, unit, attrs, match (15P tag of the object updated, or None)}."""
    from .piping import line_rows
    cmap = load_map()
    classes, props = reverse_classes(cmap), reverse_properties(cmap)
    reg_cols = {v.lower(): k for k, v in (cmap.get("register") or {}).items()}
    units = {r["unit"] for r in db.rows("SELECT c.code || u.code AS unit FROM unit u JOIN cell c ON c.id = u.cell_id")}
    objs = {r["tag15p"]: dict(r) for r in db.rows(
        "SELECT t.tag15p, se.tag_client, se.class_code, se.name, e.typical_code FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
        "JOIN equipment e ON e.id = se.equipment_id WHERE se.status = 'active' AND e.status = 'active'")}
    by_client = {str(o["tag_client"]).strip(): t for t, o in objs.items() if str(o["tag_client"] or "").strip()}
    aliases = {r.get("tag name", ""): r.get("client tag name", "") for r in tables.get("aliases", []) if r.get("tag name")}
    values: dict = {}
    for r in tables.get("values", []):
        values.setdefault(r.get("tag name", ""), []).append(r)
    items, unknown, warnings, missing_units, seen = [], [], [], set(), set()
    for n, r in enumerate(tables["register"], start=2):
        tag = r.get("tag name", "")
        if not tag:
            unknown.append(_("register, row {n}: no tag name").format(n=n))
            continue
        if tag in seen:
            unknown.append(_("register, row {n}: tag {tag} twice in the file — the second left out").format(n=n, tag=tag))
            continue
        seen.add(tag)
        match = tag if tag in objs else by_client.get(tag) or by_client.get(aliases.get(tag, ""))
        cname = r.get("tag class name", "").lower()
        if match:
            cls, rule_attrs = objs[match]["class_code"], {}
        elif cname in classes:
            cls, rule_attrs = classes[cname]
        else:
            unknown.append(_("{tag}: tag class name '{name}' has no OpenPnID class in cfihos_map.json — left out").format(tag=tag, name=r.get("tag class name", "") or "—"))
            continue
        unit = r.get("process unit code", "")
        if not match and not re.fullmatch(r"\d{5}", unit):
            unknown.append(_("{tag}: process unit code '{unit}' is not cell + unit of OpenPnID (5 digits, 30010) — left out").format(tag=tag, unit=unit or "—"))
            continue
        if not match and unit not in units:
            missing_units.add(unit)
        attrs = dict(rule_attrs) if not match else {}
        for col, key in reg_cols.items():
            if r.get(col):
                attrs[key] = r[col]
        for v in values.get(tag, []):
            pname, raw, uom = v.get("property name", "").lower(), v.get("property value", ""), v.get("unit of measure", "")
            if not raw:
                continue
            cands = [(k, s) for k, s in props.get(pname, []) if not s.get("only") or cls in s["only"]]
            if not cands:
                warnings.append(_("{tag}: property '{name}' has no OpenPnID attribute for class {cls} — left out").format(tag=tag, name=v.get("property name"), cls=cls))
                continue
            key, spec = cands[0]
            if spec.get("uom") and uom not in spec["uom"]:
                warnings.append(_("{tag}: {name} in '{uom}' — OpenPnID writes it in {want}: left out (convert it in the file)").format(
                    tag=tag, name=v.get("property name"), uom=uom or "—", want=" / ".join(spec["uom"])))
                continue
            attrs[key] = [raw, uom] if uom else raw
        client = aliases.get(tag, "") if match == tag else (aliases.get(tag) or tag)      # a 15P tag of this project is not its own client tag
        items.append({"tag": tag, "client": client, "class": cls, "name": r.get("tag description", "") or tag, "unit": unit, "attrs": attrs,
                      "match": match, "typical": (objs.get(match) or {}).get("typical_code")})
    lines, line_by = [], {}
    for ln in line_rows(db):
        for k in (ln["name"], ln["number4"], str(ln["line_client"] or "").strip()):
            if k:
                line_by.setdefault(k, ln["number"])
    cols = {"piping class": "pipe_class", "service code": "service", "nominal diameter": "dn", "upper limit design pressure": "design_pressure",
            "upper limit design temperature": "design_temperature", "insulation type": "insulation", "insulation thickness": "insulation_thickness",
            "remarks": "note"}
    for r in tables.get("lines", []):
        name = r.get("tag name", "")
        num = line_by.get(name) or line_by.get(aliases.get(name, ""))
        if num is None:
            unknown.append(_("line {name}: not in the project — lines are not made by the import (they need nozzles): connect it, then import again").format(name=name or "—"))
            continue
        fields = {}
        for col, key in cols.items():
            v = r.get(col, "")
            if v == "":
                continue
            if key in ("dn",):
                try:
                    v = int(float(v))
                except ValueError:
                    warnings.append(_("line {name}: {col} '{v}' is not a number — left out").format(name=name, col=col, v=v))
                    continue
            elif key in ("design_pressure", "design_temperature", "insulation_thickness"):
                try:
                    v = float(v)
                except ValueError:
                    warnings.append(_("line {name}: {col} '{v}' is not a number — left out").format(name=name, col=col, v=v))
                    continue
            fields[key] = v
        if fields:
            lines.append({"name": name, "number": num, "fields": fields})
    not_in_file = len(set(objs) - {i["match"] for i in items if i["match"]})
    return {"items": items, "lines": lines, "unknown": unknown, "warnings": warnings, "missing_units": sorted(missing_units), "not_in_file": not_in_file}
