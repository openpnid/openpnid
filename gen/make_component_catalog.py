"""Reviewed component spreadsheet (.ods) -> openpnid/component_catalog.json.

    python3 gen/make_component_catalog.py 15P-p15chain-componenti-proposta.ods [--check] [--status validated|provisional]

Reads the sheets written by gen/component_proposal.py after the review: 'Ruoli' (roles; keep N drops a role, added
rows add one), one sheet per class (keep, role, level R/D/O, multiple), 'kind <kind>' sheets (attribute keys, same
rules as gen/make_attr_catalog.py). Validation: unknown role in a class sheet, level not in R/D/O, kind not known,
attribute keys (format, duplicates, level, source). name_prefix and alias come from the existing catalog.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gen.make_attr_catalog import read_ods, parse_attrs   # noqa: E402

CATALOG = ROOT / "openpnid" / "component_catalog.json"
KINDS = ("nozzle", "shaft", "electrical", "signal", "internal", "spare_part", "other")
LEVELS = ("R", "D", "O")


def header_index(rows, first: str, second: str):
    for i, r in enumerate(rows):
        if len(r) >= 2 and r[0].lower() == first and r[1].lower() == second:
            return i
    return None


def build(path: Path, old: dict, status: str):
    errors, stats = [], {}
    sheets = read_ods(path)
    roles = {}
    rows = sheets.get("Ruoli", [])
    h = header_index(rows, "keep", "role")
    if h is None:
        errors.append("sheet 'Ruoli': header not found")
    else:
        for n, r in enumerate(rows[h + 1:], start=h + 2):
            r = list(r) + [""] * 6
            keep, code, name, kind, direction = (c.strip() for c in r[:5])
            if not code or keep.upper() == "N":
                continue
            if kind not in KINDS:
                errors.append(f"Ruoli row {n}: role '{code}': kind '{kind}' not in {KINDS}")
            if direction and direction not in ("in", "out", "bidir"):
                errors.append(f"Ruoli row {n}: role '{code}': direction '{direction}' not in in / out / bidir")
            roles[code] = {"name": name or code, "kind": kind or "other", **({"direction": direction} if direction else {})}
    classes, kinds = {}, {}
    for name, rows in sheets.items():
        if name in ("Istruzioni", "Ruoli"):
            continue
        if name.startswith("kind "):
            kind = name[5:].strip()
            if kind not in KINDS:
                errors.append(f"sheet '{name}': kind '{kind}' not in {KINDS}")
            kinds[kind] = parse_attrs(rows, name, errors)
            stats[name] = f"{len(kinds[kind])} keys"
            continue
        code = name.split()[0]
        h = header_index(rows, "keep", "role")
        if h is None:
            errors.append(f"sheet '{name}': header not found")
            continue
        lst, seen = [], set()
        for n, r in enumerate(rows[h + 1:], start=h + 2):
            r = list(r) + [""] * 6
            keep, role, _name, level, multiple = (c.strip() for c in r[:5])
            if not role or keep.upper() == "N":
                continue
            if role not in roles:
                errors.append(f"{name} row {n}: role '{role}' not in the Ruoli sheet")
            level = (level or "O").upper()
            if level not in LEVELS:
                errors.append(f"{name} row {n}: level '{level}' not in {LEVELS}")
            if role in seen:
                errors.append(f"{name} row {n}: role '{role}' twice")
            seen.add(role)
            e = {"role": role, "level": level}
            if multiple.upper() == "S":
                e["multiple"] = True
            lst.append(e)
        classes[code] = lst
        stats[code] = f"{len(lst)} components"
    for k in old.get("kinds", {}):
        if k not in kinds:
            errors.append(f"kind '{k}' has no sheet in the file")
    doc = [d for d in old.get("_doc", []) if not d.startswith("PROVISIONAL")]
    doc.insert(1, f"Validated by the engineer from the review spreadsheet {path.name} (gen/make_component_catalog.py)." if status == "validated"
               else "PROVISIONAL: not yet validated by the engineer.")
    new = {"_doc": doc, "status": status, "name_prefix": old.get("name_prefix", {}), "roles": roles, "classes": classes, "kinds": kinds,
           "alias": old.get("alias", {})}
    return new, errors, stats


def main():
    ap = argparse.ArgumentParser(description="reviewed .ods -> component_catalog.json")
    ap.add_argument("ods")
    ap.add_argument("-o", "--out", default=str(CATALOG))
    ap.add_argument("--status", default="validated", choices=("validated", "provisional"))
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    old = json.loads(CATALOG.read_text(encoding="utf-8")) if CATALOG.exists() else {}
    new, errors, stats = build(Path(a.ods), old, a.status)
    for k, v in stats.items():
        print(f"  {k:14} {v}")
    print(f"{len(new['roles'])} roles, {len(new['classes'])} classes, {sum(len(v) for v in new['kinds'].values())} attribute keys in {len(new['kinds'])} kinds")
    if errors:
        print("\n".join(f"  ! {e}" for e in errors), file=sys.stderr)
        print(f"ERROR: {len(errors)} problem(s) — nothing written", file=sys.stderr)
        sys.exit(1)
    if a.check:
        print("OK — check only, nothing written")
        return
    Path(a.out).write_text(json.dumps(new, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Written: {a.out} (status {a.status})")


if __name__ == "__main__":
    main()
