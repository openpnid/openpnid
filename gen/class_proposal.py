"""From the proposal of a new class (the file of the page Propose a new class or of the operation class_propose) to a DRAFT of what
the catalogs need — for the maintainers, reviewed before anything enters (0.15.130, point 82 of the list).

    python3 gen/class_proposal.py PROPOSAL.json --code XXX [--out DIR]

--code is the code the maintainers decided (the one in the file is only a wish; nothing is written without it). DIR (default
class_draft_<code>/) gets:
    README.md                     what was proposed, the closest classes, the warnings, and the list of what to review
    equipment_catalog.draft.json  the code (codes or instrument_codes), its place in class_tree, inline / tap lists
    attr_catalog.draft.json       the attributes of the class (key, uom, options, level R/O, default, safety)
    component_catalog.draft.json  its roles (nozzles and components), new roles with their direction
    dexpi_map.draft.json          its DEXPI class (CustomEquipment when not given)
    design_rules.draft.json       the rules proposed, as draft rules of type text_only
    stencil_<code>.xml            a stencil to draw: the outline of the size given, a comment per nozzle place
Nothing in openpnid/ is changed: the drafts are copied into the catalogs by hand, then make_stencils, the symbol sheet, the tests.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from openpnid import class_proposal as cp  # noqa: E402

PKG = REPO / "openpnid"


def _dump(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def drafts(prop: dict, code: str) -> dict:
    """{file name: content} of the drafts."""
    idn = prop.get("identity") or {}
    name = idn.get("name") or code
    kind = idn.get("kind") or "equipment"
    known_roles = set(json.loads((PKG / "component_catalog.json").read_text(encoding="utf-8")).get("roles", {}))
    eq = {"codes" if kind != "instrument" else "instrument_codes": {code: name}}
    if idn.get("family"):
        eq["class_tree (where)"] = idn["family"]
    if idn.get("placement") == "in a line":
        eq["inline_classes (add)"] = [code]
    if idn.get("placement") == "on a tap of a line":
        eq["tap_valve_classes (add)"] = [code]
    attrs = []
    for a in prop.get("attributes") or []:
        key = re.sub(r"[^a-z0-9_]+", "_", str(a.get("key", "")).lower()).strip("_")
        if not key:
            continue
        row = {"group": a.get("section") or "design", "key": key, "uom": a.get("unit") or "", "level": "R" if a.get("required") else "O",
               "source": "design"}
        if a.get("options"):
            row["options"] = list(a["options"])
            row["help"] = " | ".join(a["options"])
        if a.get("default") not in (None, ""):
            row["default"] = a["default"]
        if a.get("safety"):
            row["safety"] = True
        attrs.append(row)
    if idn.get("variants"):
        attrs.insert(0, {"group": "design", "key": "type", "uom": "", "level": "R", "source": "design", "options": list(idn["variants"]),
                         "help": " | ".join(idn["variants"])})
    roles, new_roles = [], {}
    for n in prop.get("nozzles") or []:
        role = re.sub(r"[^a-z0-9_]+", "_", str(n.get("role", "")).lower()).strip("_")
        if not role:
            continue
        r = {"role": role, "level": "R"}
        if str(n.get("count") or "1") not in ("1", ""):
            r["multiple"] = True
        roles.append(r)
        if role not in known_roles:
            d = {"in": "in", "out": "out", "in/out": "bidir"}.get(str(n.get("direction") or ""), "")
            new_roles[role] = {"name": role.replace("_", " ").capitalize(), "description": n.get("description") or "", "kind": "nozzle",
                               **({"direction": d} if d else {})}
    comp = {"classes": {code: roles}}
    if new_roles:
        comp["roles (new, to review)"] = new_roles
    dexpi = {"equipment": {code: {"class": (prop.get("dexpi") or {}).get("class") or "CustomEquipment"}}}
    rules = {"classes": {code: {f"{code.lower()}-{i + 1}": {"type": "text_only", "severity": "info", "draft": True, "title": str(t)[:80],
                                                              "why": str(t), "source": "proposal of a new class"}
                                for i, t in enumerate(prop.get("rules") or [])}}}
    sym = prop.get("symbol") or {}
    m = re.findall(r"\d+(?:[.,]\d+)?", sym.get("size") or "")
    w, h = (float(m[0].replace(",", ".")), float(m[1].replace(",", "."))) if len(m) >= 2 else (60.0, 40.0)
    w, h = max(10, round(w * (4 if w < 50 else 1))), max(10, round(h * (4 if h < 50 else 1)))
    places = "\n".join(f"     nozzle: {p}" for p in sym.get("nozzle_places") or []) or "     nozzle places: not given"
    stencil = (f"<!-- OpenPnID symbol \"{code.lower()}\": {name} — DRAFT from a proposal, to be drawn.\n"
               f"     Drawn from {sym.get('standard') or '(standard not given)'} {sym.get('reference') or ''}.\n"
               f"     Units: px of the symbol ({w} x {h}); the nozzle places of symbols.json are fractions of it.\n{places} -->\n"
               f"<shape name=\"{code.lower()}\" w=\"{w}\" h=\"{h}\" aspect=\"variable\" strokewidth=\"inherit\">\n"
               f"  <foreground>\n    <rect x=\"0\" y=\"0\" w=\"{w}\" h=\"{h}\"/><stroke/>\n  </foreground>\n</shape>\n")
    near = cp.closest(name, idn.get("description", ""), idn.get("family", ""), (prop.get("dexpi") or {}).get("class", ""), 6)
    readme = [f"# Draft of the class {code} — {name}", "",
              f"Proposed with {prop.get('written_with', '?')} on {prop.get('date', '?')}; field: {(prop.get('sector') or {}).get('field', '?')}.",
              f"Code wished in the proposal: {idn.get('code_proposed') or '(none)'} — code decided: **{code}**.", "",
              f"What it does: {idn.get('description', '')}", "", "## The closest classes there are", ""]
    readme += [f"- `{r['code']}` {r['name']} — {r['why']}" for r in near] or ["- none"]
    readme += ["", f"Why the proposer says none fits: {(prop.get('why_not_existing') or {}).get('reason') or '(not said)'}", ""]
    if prop.get("warnings"):
        readme += ["## Warnings written in the proposal", ""] + [f"- {x}" for x in prop["warnings"]] + [""]
    readme += ["## To review before it enters", "",
               "1. The code (rules of the classes: 2–4 capital letters, never the code of another class).",
               "2. `attr_catalog.draft.json`: keys and units (every uom must be in `uom_catalog.csv`), the safety keys.",
               "3. `component_catalog.draft.json`: the roles, the new roles and their direction.",
               "4. `stencil_" + code.lower() + ".xml`: draw it from the standard, then `python3 gen/make_stencils.py`, the nozzle places in "
               "`pid/symbols.json`, `test_own_symbols`, the symbol sheet (`gen/symbol_review.py own`).",
               "5. The datasheet fields, the DEXPI class, the draft rules, the texts to translate (`gen/extract_catalog_texts.py`).",
               "6. Help *Classes* (`gen/make_help_reference.py`), CHANGELOG, tests.", ""]
    if (prop.get("datasheet") or {}).get("fields"):
        readme += ["## Datasheet fields proposed", ""] + [f"- {x}" for x in prop["datasheet"]["fields"]] + [""]
    if prop.get("example"):
        readme += ["## Example of use", "", prop["example"], ""]
    if prop.get("attachments"):
        readme += ["## Attached to the issue", ""] + [f"- {x}" for x in prop["attachments"]] + [""]
    return {"README.md": "\n".join(readme), "equipment_catalog.draft.json": eq, "attr_catalog.draft.json": {"classes": {code: {"title": name, "attrs": attrs}}},
            "component_catalog.draft.json": comp, "dexpi_map.draft.json": dexpi, "design_rules.draft.json": rules, f"stencil_{code.lower()}.xml": stencil}


def main(argv: list[str]) -> int:
    if not argv or "--code" not in argv:
        print(__doc__)
        return 2
    src = Path(argv[0])
    code = argv[argv.index("--code") + 1].strip().upper()
    if not cp.CODE_RE.match(code):
        print(f"--code {code}: 2 to 4 capital letters")
        return 2
    prop = json.loads(src.read_text(encoding="utf-8"))
    if prop.get("openpnid_class_proposal") != cp.FORMAT:
        print(f"{src} is not a proposal of a class (openpnid_class_proposal: {cp.FORMAT})")
        return 1
    if code in cp.catalog():
        print(f"{code} is already a class of the catalog ({cp.catalog()[code]['name']}): choose another code")
        return 1
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else Path(f"class_draft_{code}")
    out.mkdir(parents=True, exist_ok=True)
    for name, content in drafts(prop, code).items():
        if isinstance(content, str):
            (out / name).write_text(content, encoding="utf-8")
        else:
            _dump(out / name, content)
    print(f"Written: {out}/ (README.md and the drafts) — nothing in the catalogs changed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
