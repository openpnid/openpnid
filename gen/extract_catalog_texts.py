"""Catalog texts -> i18n/en/catalog.json: the English skeleton a translator copies to i18n/<lang>/catalog.json.

    python3 gen/extract_catalog_texts.py          writes openpnid/i18n/en/catalog.json
    python3 gen/extract_catalog_texts.py --check  compares every i18n/<lang>/catalog.json with the skeleton (missing / stale keys)

Sections and keys (ct(section, key, default) in the code):
  class          PU, TT …          class code -> description (equipment_catalog.json codes + instrument_codes)
  attr_group     identity …        group name of the attribute tables (attr_catalog.json)
  attr_help      PU.flow_design …  help of an attribute key (CLASS.key; COMMON.key for the common ones)
  attr_option    centrifugal …     label of a drop-down value (the stored value stays English)
  family         machines …        family name of the class picker
  property       mass_flow …       stream property name (stream_properties.json)
  behaviour      passive …         behaviour name (behaviours.json); behaviour_help: its description
  view           v_tree …          description of a database view (ods_export.VIEW_DOC)
  form_title     pfd.sub …         title of a form section (webui/forms.json: file.section)
  form_help      pfd.sub.name …    help of a form field (file.section.field)
  form_label     bfd.units.name …  label of a form field, also its column header (file.section.field) — fields without one show their name
  pdp            phase.1 / deliverable.<id> / category.<id>   titles of the PDP template (pdp/pdp_template.json)
  workflow       phase.<id> / step.<id> / hint.<id> / goal.<id> / goaltext.<id>   titles of the workflow (workflow.json, 0.14.6–0.14.7)
  label          R / nozzle …      fixed labels of the tables (level R/D/V, component kinds, sources, statuses)
  comp_role      inlet …           names of the component roles (component_catalog.json); comp_attr_help: kind.key; comp_attr_option
  comp_role_help inlet …           description of a component role (component_catalog.json roles.<role>.description, 0.15.24)
  design_rule    <id>.title / .why / .asks   texts of the design rules (design_rules.json, point 71)
The ENGLISH text is the source: the JSON catalogs stay in English, translations never change a code.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "openpnid"
sys.path.insert(0, str(ROOT))


def load(name):
    return json.loads((PKG / name).read_text(encoding="utf-8"))


def build() -> dict:
    from openpnid.ods_export import VIEW_DOC
    from openpnid.webui import tables
    cat = {k: {} for k in ("class", "attr_group", "attr_help", "attr_option", "category", "family", "property", "behaviour", "behaviour_help",
                           "view", "form_title", "form_help", "form_label", "pdp", "label", "comp_role", "comp_role_help", "comp_attr_help", "comp_attr_option", "workflow", "design_rule")}
    ecat = load("equipment_catalog.json")
    cat["class"].update(ecat.get("codes", {}))
    cat["class"].update(ecat.get("instrument_codes", {}))
    acat = load("attr_catalog.json")
    for category, body in ecat.get("class_tree", {}).items():          # 0.10.8: class picker tree
        if category.startswith("_"):
            continue
        cat["category"][category] = category
        if isinstance(body, dict):
            for fam in body:
                cat["family"][fam] = fam
    for code, rows_ in acat.get("extra", {}).items():                 # 0.10.8: keys added to an aliased class (switch_function)
        if code.startswith("_"):
            continue
        for a in rows_:
            cat["attr_group"].setdefault(a["group"], a["group"])
            if a.get("help"):
                cat["attr_help"][f"{code}.{a['key']}"] = a["help"]
            for o in a.get("options", []):
                cat["attr_option"].setdefault(o, o)
    for a in acat.get("common", []):
        cat["attr_group"].setdefault(a["group"], a["group"])
        if a.get("help"):
            cat["attr_help"][f"COMMON.{a['key']}"] = a["help"]
        for o in a.get("options", []):
            cat["attr_option"].setdefault(o, o)
    for code, cls in acat.get("classes", {}).items():
        if cls.get("title"):
            cat["class"].setdefault(code, cls["title"])
        for a in cls.get("attrs", []):
            cat["attr_group"].setdefault(a["group"], a["group"])
            if a.get("help"):
                cat["attr_help"][f"{code}.{a['key']}"] = a["help"]
            for o in a.get("options", []):
                cat["attr_option"].setdefault(o, o)
    ccat = load("component_catalog.json") if (PKG / "component_catalog.json").exists() else {}
    for code, r in ccat.get("roles", {}).items():
        cat["comp_role"][code] = r.get("name", code)
        if r.get("description"):                                      # 0.15.24: shown in the list of the nozzles of an item
            cat["comp_role_help"][code] = r["description"]
    for key, rules in load("design_rules.json").get("classes", {}).items():     # point 71: the texts of the design rules
        for rid, r in rules.items():
            for f in ("title", "why", "asks", "exceptions"):               # 0.15.105: the exceptions too (see and source are not translated)
                if r.get(f):
                    cat["design_rule"][f"{rid}.{f}"] = r[f]
    for kind, attrs in ccat.get("kinds", {}).items():
        for a in attrs:
            cat["attr_group"].setdefault(a["group"], a["group"])
            if a.get("help"):
                cat["comp_attr_help"][f"{kind}.{a['key']}"] = a["help"]
            for o in a.get("options", []):
                cat["comp_attr_option"].setdefault(o, o)
    for p in load("stream_properties.json")["properties"]:
        cat["property"][p["code"]] = p["name"]
    for b in load("behaviours.json")["behaviours"]:
        cat["behaviour"][b["code"]] = b["name"]
        if b.get("description"):
            cat["behaviour_help"][b["code"]] = b["description"]
    cat["view"].update(VIEW_DOC)
    forms = load("webui/forms.json")
    for fk, f in forms["files"].items():
        cat["form_title"][fk] = f["title"]
        for sec, spec in f["sections"].items():
            cat["form_title"][f"{fk}.{sec}"] = spec["title"]
            for fld in spec["fields"]:
                if fld.get("help"):
                    cat["form_help"][f"{fk}.{sec}.{fld['name']}"] = fld["help"]
                if fld.get("label"):                                     # 0.12.11: column header / form label of the field
                    cat["form_label"][f"{fk}.{sec}.{fld['name']}"] = fld["label"]
    for act in forms.get("actions", []):
        cat["form_title"][f"action.{act['id']}"] = act["label"]
        if act.get("help"):
            cat["form_help"][f"action.{act['id']}"] = act["help"]
    pdp = load("pdp/pdp_template.json")
    for ph in pdp.get("phases", []):
        cat["pdp"][f"phase.{ph['id']}"] = ph["title"]
    for c in pdp.get("categories", []):
        cat["pdp"][f"category.{c}"] = c
    for d in pdp.get("deliverables", []):
        cat["pdp"][f"deliverable.{d['id']}"] = d.get("title", d["id"])
    wfc = load("workflow.json")                                            # 0.14.6
    for ph in wfc.get("phases", []):
        cat["workflow"][f"phase.{ph['id']}"] = ph["title"]
    for st in wfc.get("steps", []):
        cat["workflow"][f"step.{st['id']}"] = st["title"]
        if st.get("hint"):
            cat["workflow"][f"hint.{st['id']}"] = st["hint"]
    for d in wfc.get("deliverables", []):                                    # 0.14.9: what a person ticks for a goal of their own
        cat["workflow"][f"deliv.{d['id']}"] = d["title"]
    for d in wfc.get("documents", []):                                       # 0.14.8: documents that can be completed
        cat["workflow"][f"doc.{d['id']}"] = d["title"]
    for g in wfc.get("goals", []):                                           # 0.14.7: the goals of a project
        cat["workflow"][f"goal.{g['id']}"] = g["title"]
        if g.get("text"):
            cat["workflow"][f"goaltext.{g['id']}"] = g["text"]
    for k, v in tables.LEVEL_HELP.items():
        cat["label"][f"level.{k}"] = v
    for k in tables.KINDS:
        cat["label"][f"kind.{k}"] = k.replace("_", " ")
    for k in tables.SOURCES:
        cat["label"][f"source.{k}"] = k
    for k in tables.STATUS:
        cat["label"][f"status.{k}"] = k
    return cat


def main():
    ap = argparse.ArgumentParser(description="catalog texts -> i18n/en/catalog.json")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    cat = build()
    out = PKG / "i18n" / "en" / "catalog.json"
    if a.check:
        bad = 0
        for p in sorted((PKG / "i18n").glob("*/catalog.json")):
            if p.parent.name == "en":
                continue
            tr = json.loads(p.read_text(encoding="utf-8"))
            missing = [f"{s}.{k}" for s in cat for k in cat[s] if k not in tr.get(s, {})]
            stale = [f"{s}.{k}" for s in tr for k in tr[s] if k not in cat.get(s, {})]
            print(f"{p.relative_to(PKG)}: {len(missing)} missing, {len(stale)} stale" + (f"\n  missing: {', '.join(missing[:15])}{' …' if len(missing) > 15 else ''}" if missing else ""))
            bad += len(stale)
        sys.exit(1 if bad else 0)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cat, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    n = sum(len(v) for v in cat.values())
    print(f"Written: {out.relative_to(ROOT)} — {n} texts in {len(cat)} sections")


if __name__ == "__main__":
    main()
