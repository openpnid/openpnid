"""Reviewed attribute spreadsheet (.ods) -> openpnid/attr_catalog.json.

    python3 gen/make_attr_catalog.py 15P-p15chain-attributi-proposta.ods [-o openpnid/attr_catalog.json]
                                     [--status validated|provisional] [--check]

Reads the sheets written by gen/attr_proposal.py after the engineer's review:
  Classi   keep = N removes the whole class (and its sheet)
  COMMON   keys valid for every class
  <CLASS …> one sheet per base class; the sheet name starts with the class code, the title row
           names the aliases ("also TE, TI") — aliases are re-read from the sheet names
  keep: S or empty = keep as written (an added row is simply a row with a key), N = drop,
        M = keep as written (the correction is already in the row)
  options / help: values separated by ' | ' -> options list (help = same text); otherwise help text
  notes: ignored (review comments)
The 'extra' keys (switch_function) and the _doc come from the existing catalog (not reviewed in the sheet); the class tree is in equipment_catalog.json.
Ranged keys: x_design / x_min / x_max rows of a process quantity are merged into one key x with "range": true
(design, target, min, max values); other process quantities with a numeric uom are ranged too (rangeify()).
Validation (errors stop the write): key format, duplicate keys in a sheet (a class key
that repeats a COMMON key is an override for that class and is allowed), level not in R/D/V, source not in design/calc/vendor/assumption,
class code not in equipment_catalog.json. --check only validates and prints a summary.
Standard library only.
"""

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "openpnid" / "attr_catalog.json"
EQUIPMENT_CATALOG = ROOT / "openpnid" / "equipment_catalog.json"
NS = {"table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
      "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
      "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0"}
T, X, O = (f"{{{NS['table']}}}", f"{{{NS['text']}}}", f"{{{NS['office']}}}")
LEVELS = ("R", "D", "V")
SOURCES = ("design", "calc", "vendor", "assumption")
KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")
HEAD = ("keep", "group", "key", "uom", "level", "source", "options / help", "notes")
SKIP_SHEETS = ("Istruzioni",)

# ---- ranged keys (design / target / min / max): process quantities of these groups with a numeric uom
RANGE_GROUPS = ("process", "fluid", "design", "utilities")
RANGE_UOMS = {"kg/h", "m3/h", "Nm3/h", "t/h", "l/h", "l/min", "kg/batch", "°C", "K", "bar(a)", "bar(g)", "bar", "mbar(a)", "mbar", "kPa",
              "mPa·s", "cP", "kg/m3", "kW", "W", "rpm", "m", "%", "% w/w", "s", "min", "h", "m/s"}
RANGE_SUFFIX = re.compile(r"^(.+?)_(design|min|max|target|normal)$")
NOT_RANGED = ("design_", "set_pressure", "cracking_pressure", "volume_total", "volume_working", "range_", "motive_steam_pressure")


def rangeify(attrs: list[dict]) -> list[dict]:
    """Merge x_design / x_min / x_max / x_normal into one key x with range = true, and mark as ranged the other
    process quantities (numeric uom in RANGE_GROUPS). A ranged attribute holds design, target, min and max values."""
    out, index = [], {}
    for a in attrs:
        k, g = a["key"], a.get("group", "")
        m = RANGE_SUFFIX.match(k)
        if g in RANGE_GROUPS and a.get("uom", "") in RANGE_UOMS and not k.startswith(NOT_RANGED) and m:
            base, part = m[1], m[2]
            if base in index:                       # already there: keep the best help, nothing else
                b = index[base]
                if part == "design" and a.get("help") and not b.get("help"):
                    b["help"] = a["help"]
                b["range"] = True
                continue
            b = dict(a); b["key"] = base; b["range"] = True
            if part != "design" and a.get("help") and part in ("min", "max"):
                b["help"] = a["help"]
            index[base] = b
            out.append(b)
            continue
        if k in index:
            b = index[k]
            if a.get("help") and not b.get("help"):
                b["help"] = a["help"]
            continue
        b = dict(a)
        if g in RANGE_GROUPS and a.get("uom", "") in RANGE_UOMS and not k.startswith(NOT_RANGED) and not a.get("options"):
            b["range"] = True
        index[k] = b
        out.append(b)
    return out



# ------------------------------------------------------------------ ODS reading
def _text(cell) -> str:
    """Visible text of a cell: paragraphs joined with newlines, text:s expanded."""
    sv = cell.get(f"{O}string-value")
    if sv is not None:
        return sv
    paras = []
    for p in cell.findall(f"{X}p"):
        parts = []
        for node in p.iter():
            if node.tag == f"{X}s":
                parts.append(" " * int(node.get(f"{X}c", "1")))
            elif node.tag == f"{X}tab":
                parts.append("\t")
            if node.text and node.tag != f"{X}s":
                parts.append(node.text)
            if node.tail and node is not p:
                parts.append(node.tail)
        paras.append("".join(parts))
    if paras:
        return "\n".join(paras)
    v = cell.get(f"{O}value")
    if v is not None:                       # a number typed in a text column
        return v[:-2] if v.endswith(".0") else v
    return ""


def read_ods(path: Path) -> dict[str, list[list[str]]]:
    """{sheet name: rows of cell texts} — repeated rows/columns expanded, trailing empties trimmed."""
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("content.xml"))
    sheets = {}
    for tbl in root.iter(f"{T}table"):
        rows = []
        for row in tbl.iter(f"{T}table-row"):
            cells = []
            for cell in row:
                if cell.tag not in (f"{T}table-cell", f"{T}covered-table-cell"):
                    continue
                rep = int(cell.get(f"{T}number-columns-repeated", "1"))
                txt = _text(cell).strip()
                cells.extend([txt] * min(rep, 64))
            while cells and cells[-1] == "":
                cells.pop()
            rrep = int(row.get(f"{T}number-rows-repeated", "1"))
            for _ in range(min(rrep, 4)):
                rows.append(cells)
        while rows and not rows[-1]:
            rows.pop()
        sheets[tbl.get(f"{T}name")] = rows
    return sheets


# ------------------------------------------------------------------ parsing
def find_header(rows: list[list[str]]) -> int:
    for i, r in enumerate(rows):
        if len(r) >= 3 and r[0].lower() == "keep" and r[2].lower() == "key":
            return i
    raise ValueError("header row 'keep | group | key | …' not found")


def parse_attrs(rows: list[list[str]], sheet: str, errors: list[str]) -> list[dict]:
    h = find_header(rows)
    out, seen = [], set()
    for n, r in enumerate(rows[h + 1:], start=h + 2):
        r = list(r) + [""] * (len(HEAD) - len(r))
        keep, group, key, uom, level, source, opts = (c.strip() for c in r[:7])
        if not key:
            if keep.upper() not in ("", "S", "N", "M") or group or opts:
                errors.append(f"{sheet} row {n}: row without key is ignored (keep='{keep}')")
            continue
        if keep.upper() == "N":
            continue
        if keep.upper() not in ("", "S", "M"):
            errors.append(f"{sheet} row {n}: keep '{keep}' not in S / N / M")
        key = key.strip()
        if not KEY_RE.match(key):
            errors.append(f"{sheet} row {n}: key '{key}' — lowercase letters, digits and _ only, no spaces")
        if key in seen:
            errors.append(f"{sheet} row {n}: key '{key}' twice")
        seen.add(key)
        level = (level or "D").upper()
        if level not in LEVELS:
            errors.append(f"{sheet} row {n} ({key}): level '{level}' not in {LEVELS}")
        source = (source or "design").lower()
        if source not in SOURCES:
            errors.append(f"{sheet} row {n} ({key}): source '{source}' not in {SOURCES}")
        a = {"group": group or "other", "key": key, "uom": uom, "level": level, "source": source}
        if " | " in opts or (opts and "|" in opts and len(opts.split("|")) > 1 and len(opts) < 200):
            options = [o.strip() for o in opts.split("|") if o.strip()]
            a["options"] = options
            a["help"] = " | ".join(options)
        elif opts:
            a["help"] = opts
        out.append(a)
    return out


def parse_classes_index(rows: list[list[str]], errors: list[str]) -> dict[str, dict]:
    """{code: {keep, title, family, behaviour}} from the 'Classi' sheet."""
    h = None
    for i, r in enumerate(rows):
        if len(r) >= 2 and r[0].lower() == "keep" and r[1].lower() == "class":
            h = i
            break
    if h is None:
        errors.append("sheet 'Classi': header not found — class-level keep ignored")
        return {}
    out = {}
    for r in rows[h + 1:]:
        r = list(r) + [""] * 8
        if r[1]:
            out[r[1].strip()] = {"keep": r[0].strip().upper() or "S", "title": r[2].strip(), "family": r[3].strip()}
    return out


def build(path: Path, old: dict, ecat: dict, status: str) -> tuple[dict, list[str], dict]:
    errors, stats = [], {}
    sheets = read_ods(path)
    known = set(ecat.get("codes", {})) | set(ecat.get("instrument_codes", {})) | {"LOOP", "CALC"}
    index = parse_classes_index(sheets.get("Classi", []), errors)
    common = rangeify(parse_attrs(sheets["COMMON"], "COMMON", errors)) if "COMMON" in sheets else []
    if not common:
        errors.append("sheet COMMON missing or empty")
    common_keys = {a["key"] for a in common}
    classes, alias = {}, {}
    for name, rows in sheets.items():
        if name in SKIP_SHEETS or name in ("Classi", "COMMON"):
            continue
        codes = name.split()
        code, aliases = codes[0], codes[1:]
        if index.get(code, {}).get("keep") == "N":
            stats[code] = "dropped (Classi keep = N)"
            continue
        if code not in known:
            errors.append(f"sheet '{name}': class '{code}' not in equipment_catalog.json")
        attrs = rangeify(parse_attrs(rows, name, errors))
        n_over = sum(a["key"] in common_keys for a in attrs)      # class-specific overrides of COMMON keys: allowed
        title = old["classes"].get(code, {}).get("title", "")
        for r in rows[:1]:
            if r and " — " in r[0]:
                title = r[0].split(" — ", 1)[1].split("  (also")[0].strip()
        classes[code] = {"title": title, "attrs": attrs}
        if old["classes"].get(code, {}).get("exclude_common"):          # kept from the current catalog (not in the sheet)
            classes[code]["exclude_common"] = old["classes"][code]["exclude_common"]
        for al in aliases:
            alias[al] = code
        stats[code] = f"{len(attrs)} keys" + (f", {n_over} override COMMON" if n_over else "") + (f" (+{len(aliases)} aliases)" if aliases else "")
    for code in old["classes"]:
        if code not in classes and code not in stats:
            errors.append(f"class '{code}' has no sheet in the file (removed? use keep = N in 'Classi' to drop it)")
    doc = [d for d in old.get("_doc", []) if not d.startswith("PROVISIONAL")]
    if status == "validated":
        doc.insert(1, f"Validated by the engineer from the review spreadsheet {path.name} (gen/make_attr_catalog.py).")
    else:
        doc.insert(1, "PROVISIONAL: not yet validated by the engineer.")
    new = {"_doc": doc, "status": status, "common": common, "classes": classes, "alias": alias,
           "extra": old.get("extra", {})}
    return new, errors, stats


def main():
    ap = argparse.ArgumentParser(description="reviewed .ods -> attr_catalog.json")
    ap.add_argument("ods")
    ap.add_argument("-o", "--out", default=str(CATALOG))
    ap.add_argument("--status", default="validated", choices=("validated", "provisional"))
    ap.add_argument("--check", action="store_true", help="validate and summarize only, write nothing")
    a = ap.parse_args()
    old = json.loads(CATALOG.read_text(encoding="utf-8")) if CATALOG.exists() else {"classes": {}, "_doc": []}
    ecat = json.loads(EQUIPMENT_CATALOG.read_text(encoding="utf-8"))
    new, errors, stats = build(Path(a.ods), old, ecat, a.status)
    for code, s in stats.items():
        print(f"  {code:6} {s}")
    nk = sum(len(c["attrs"]) for c in new["classes"].values())
    print(f"COMMON {len(new['common'])} keys; {len(new['classes'])} classes, {nk} class keys, {len(new['alias'])} aliases")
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
