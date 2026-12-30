"""0.16.41 (point 94 of the list): export of the project as tables of CFIHOS 2.0 (IOGP JIP36), the specification of the handover of plant
data to the owner. CSV files in UTF-8, one per table, with the column names of the specification:

  master_tag_equipment_register.csv   every active tagged object: tag name, plant / area / process unit code, parent tag name, tag
                                      description, tag class name (cfihos_map.json), manufacturer company name, model part name
  piping_line_list.csv                every active line: its name, from tag name, to tag name, piping class, service code, nominal
                                      diameter, design pressure and temperature, insulation, remarks
  tag_property_value.csv              one row per value: tag name, property name, property value, unit of measure (only the attributes
                                      that have a CFIHOS property name in cfihos_map.json)
  tag_alias.csv                       0.16.42: the client tag of every object and line that has one (tag name, client tag name: our
                                      layout, the CFIHOS 2.0 pages read have no column for a second name of a tag)
  cfihos_report.txt                   what has no CFIHOS name (classes, attributes), how many values are not confirmed, the units used

BY NAME ONLY: the CFIHOS reference data library is not open (All Rights Reserved), so no CFIHOS code, definition or picklist is written;
what has no safe name is left out and counted in the report, never invented. The units are those of OpenPnID (bar(g), °C, kg, kW, DN).
The status of a value (proposed / wip / confirmed) has no column in these tables: the report says how many are not confirmed.
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

from .db import ProjectDB, variant_text
from .i18n import _

MAP_FILE = Path(__file__).resolve().parent / "cfihos_map.json"
REGISTER = ("tag name", "plant code", "area code", "process unit code", "parent tag name", "tag description", "tag status",
            "tag class name", "equipment class name", "manufacturer company name", "model part name",
            "safety critical item indicator", "production critical item indicator")
LINE_LIST = ("tag name", "area code", "from tag name", "to tag name", "tag description", "tag status", "tag class name", "piping class",
             "service code", "nominal diameter", "upper limit design pressure", "upper limit design temperature", "insulation type",
             "insulation thickness", "remarks")
PROPERTY_VALUES = ("tag name", "property name", "property value", "unit of measure")
ALIASES = ("tag name", "client tag name")         # 0.16.42: OpenPnID's own layout — no CFIHOS column for a second name of a tag was found
FILES = {"register": "master_tag_equipment_register.csv", "lines": "piping_line_list.csv", "values": "tag_property_value.csv",
         "aliases": "tag_alias.csv", "report": "cfihos_report.txt"}


def load_map() -> dict:
    return json.loads(MAP_FILE.read_text(encoding="utf-8"))


def class_name(cmap: dict, cls: str, attrs: dict) -> str:
    """The tag class name of an object: the first rule of its class that matches (an attribute value, or a word of its variant)."""
    variant = variant_text(attrs)
    cls = (cmap.get("same_as") or {}).get(cls, cls)
    for rule in (cmap.get("classes") or {}).get(cls, []):
        when = rule.get("when") or {}
        if not when:
            return rule["name"]
        for key, values in when.items():
            if key == "variant":
                if any(v in variant for v in values):
                    return rule["name"]
            elif str(attrs.get(key) or "").strip().lower() in [v.lower() for v in values]:
                return rule["name"]
    return ""


def default_folder(db: ProjectDB) -> Path:
    return db.root / db.config.get("paths", {}).get("lists", "04_lists") / "cfihos"


class CfihosExporter:
    def __init__(self, db: ProjectDB, cmap: dict | None = None):
        self.db, self.map = db, cmap or load_map()
        self.unmapped_classes: Counter = Counter()
        self.unmapped_attrs: Counter = Counter()
        self.wrong_uom: Counter = Counter()
        self.not_confirmed = 0
        self.counts = {"tags": 0, "lines": 0, "values": 0, "aliases": 0}

    # ------------------------------------------------------------------ rows
    def _attrs(self) -> dict:
        out: dict = {}
        for r in self.db.rows("SELECT owner_id, key, value, uom, status FROM attr WHERE owner_kind = 'sub_equipment'"):
            out.setdefault(r["owner_id"], {})[r["key"]] = dict(r)
        return out

    def items(self) -> list[dict]:
        return [dict(r) for r in self.db.rows(
            "SELECT se.id, t.tag15p, se.name, se.class_code, se.drives_id, se.mounted_on_id, c.code AS cell, c.code || u.code AS unit_full "
            "FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
            "JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id "
            "WHERE se.status = 'active' AND e.status = 'active' ORDER BY t.tag15p")]

    def register_and_values(self) -> tuple[list[dict], list[dict]]:
        plant = self.db.scalar("SELECT code FROM project") or ""
        attrs = self._attrs()
        props, reg_attrs = self.map.get("properties") or {}, self.map.get("register") or {}
        tag_of = {it["id"]: it["tag15p"] for it in self.items()}
        chooses = {k for rules in (self.map.get("classes") or {}).values() for r in rules for k in (r.get("when") or {})}   # they gave the class
        rows, values = [], []
        for it in self.items():
            a = {k: v["value"] for k, v in attrs.get(it["id"], {}).items()}
            cls_name = class_name(self.map, it["class_code"], a)
            if not cls_name:
                self.unmapped_classes[it["class_code"]] += 1
            parent = tag_of.get(it["drives_id"]) or tag_of.get(it["mounted_on_id"]) or ""
            row = {k: "" for k in REGISTER}
            row.update({"tag name": it["tag15p"], "plant code": plant, "area code": it["cell"], "process unit code": it["unit_full"],
                        "parent tag name": parent, "tag description": it["name"] or "", "tag class name": cls_name})
            for key, col in reg_attrs.items():
                if a.get(key):
                    row[col] = a[key]
            rows.append(row)
            for key, rec in sorted(attrs.get(it["id"], {}).items()):
                if key in reg_attrs or key in chooses or rec["value"] in (None, ""):
                    continue
                spec = props.get(key)
                if not spec or (spec.get("only") and it["class_code"] not in spec["only"]):
                    self.unmapped_attrs[key] += 1
                    continue
                if spec.get("uom") and (rec["uom"] or "") not in spec["uom"]:
                    self.wrong_uom[f"{key} [{rec['uom'] or '—'}]"] += 1
                    continue
                values.append({"tag name": it["tag15p"], "property name": spec["name"], "property value": rec["value"],
                               "unit of measure": rec["uom"] or ""})
                if rec["status"] != "confirmed":
                    self.not_confirmed += 1
        self.counts["tags"], self.counts["values"] = len(rows), len(values)
        return rows, values

    def aliases(self) -> list[dict]:
        """0.16.42 (asked on 29/12: the client tags too, if possible): the client tags — of the objects and of the lines (line_client)."""
        from .piping import line_rows
        out = [{"tag name": r["tag15p"], "client tag name": r["tag_client"]} for r in self.db.rows(
            "SELECT t.tag15p, se.tag_client FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
            "WHERE se.status = 'active' AND e.status = 'active' AND COALESCE(TRIM(se.tag_client), '') <> '' ORDER BY t.tag15p")]
        out += [{"tag name": ln["name"], "client tag name": ln["line_client"]} for ln in line_rows(self.db) if str(ln.get("line_client") or "").strip()]
        self.counts["aliases"] = len(out)
        return out

    def line_list(self) -> list[dict]:
        from .piping import line_rows
        cls = (self.map.get("lines") or {}).get("tag class name", "")
        cell_of = {r["id"]: r["code"] for r in self.db.rows("SELECT se.id, c.code FROM sub_equipment se JOIN unit u ON u.id = se.unit_id "
                                                          "JOIN cell c ON c.id = u.cell_id")}
        ends = {r["id"]: (r["f"], r["t"]) for r in self.db.rows("SELECT id, from_sub_equipment_id AS f, to_sub_equipment_id AS t FROM line")}
        out = []
        for ln in line_rows(self.db):
            f, t = ends.get(ln["line_id"], (None, None))
            row = {k: "" for k in LINE_LIST}
            row.update({"tag name": ln["name"], "area code": cell_of.get(f) or cell_of.get(t) or "",
                        "from tag name": ln["from_tag"] or ln["from_terminal"] or "", "to tag name": ln["to_tag"] or ln["to_terminal"] or "",
                        "tag description": ln["service_name"] or "", "tag class name": cls, "piping class": ln["pipe_class"] or "",
                        "service code": ln["service"] or "", "nominal diameter": "" if ln["dn"] is None else ln["dn"],
                        "upper limit design pressure": "" if ln["design_pressure"] is None else ln["design_pressure"],
                        "upper limit design temperature": "" if ln["design_temperature"] is None else ln["design_temperature"],
                        "insulation type": ln["insulation"] or "",
                        "insulation thickness": "" if ln["insulation_thickness"] is None else ln["insulation_thickness"],
                        "remarks": ln["note"] or ""})
            out.append(row)
        self.counts["lines"] = len(out)
        return out

    # ------------------------------------------------------------------ files
    @staticmethod
    def _csv(path: Path, columns, rows) -> None:
        with path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(columns))
            w.writeheader()
            w.writerows(rows)

    def report_text(self) -> str:
        c = self.counts
        out = [_("OpenPnID — export as tables of CFIHOS 2.0 (by name only)"), "",
               _("{tags} tagged objects, {lines} lines, {values} property values").format(**c),
               _("{n} client tag(s) in tag_alias.csv (tag name, client tag name: a layout of OpenPnID, no CFIHOS column for it was found)").format(n=c["aliases"]), ""]
        if self.unmapped_classes:
            out.append(_("Tag class name left empty — no CFIHOS name for these OpenPnID classes ({n} objects):").format(n=sum(self.unmapped_classes.values())))
            out += [f"  {k}: {v}" for k, v in sorted(self.unmapped_classes.items())]
            out.append("")
        if self.unmapped_attrs:
            out.append(_("Attributes not exported — no CFIHOS property name ({n} values):").format(n=sum(self.unmapped_attrs.values())))
            out += [f"  {k}: {v}" for k, v in sorted(self.unmapped_attrs.items())]
            out.append("")
        if self.wrong_uom:
            out.append(_("Values not exported — another unit than the one the property is mapped with:"))
            out += [f"  {k}: {v}" for k, v in sorted(self.wrong_uom.items())]
            out.append("")
        out.append(_("{n} exported value(s) are not confirmed (proposed or wip): the tables have no column for the status.").format(n=self.not_confirmed))
        out += ["", _("Units are those of OpenPnID: pressure bar(g), temperature °C, mass kg, power kW, nominal diameter DN, insulation thickness mm. "
                      "No code, definition or picklist of the CFIHOS reference data library is written (it is not open); tag status, equipment "
                      "class name and the critical item indicators are left empty. Not checked against files of other systems yet.")]
        return "\n".join(out) + "\n"

    def write(self, folder: Path) -> list[Path]:
        folder.mkdir(parents=True, exist_ok=True)
        reg, values = self.register_and_values()
        lines = self.line_list()
        paths = {k: folder / v for k, v in FILES.items()}
        self._csv(paths["register"], REGISTER, reg)
        self._csv(paths["lines"], LINE_LIST, lines)
        self._csv(paths["values"], PROPERTY_VALUES, values)
        self._csv(paths["aliases"], ALIASES, self.aliases())
        paths["report"].write_text(self.report_text(), encoding="utf-8")
        return list(paths.values())
