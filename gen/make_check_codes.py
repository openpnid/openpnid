"""The stable codes of the findings of the Check (0.16.5, decision D11 of 24/12: 'area.what', lower case, stable from 0.16).

Reads the texts (the msgid of `_("…")`) in the functions that make the findings of the Check — ProjectDB.check and its _check_*
helpers (db.py), piping.check / check_utility_sources / check_ports / check_free_process_nozzles, units.check, interlock_check — and keeps openpnid/check_codes.json:
{code: template}. A code, once given, never changes: a text that is new gets a new code (area from the function, then the first
words of the text); a text that is gone keeps its code in "retired" (never given again). 0.17.1: "fragments" lists the texts that
are pieces of a message (the "where" of a finding: `typical {typical} (e.g. {tag})`, `line {number}`), not findings: they get no code.

    python3 gen/make_check_codes.py          add the codes of new texts, retire the codes of texts that are gone
    python3 gen/make_check_codes.py --check  exit 1 when a text of the Check has no code (part of `bash gen/fulltest.sh checks`)
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TARGET = REPO / "openpnid" / "check_codes.json"
# (file, function) -> area; the area is the first of the areas the Check gives these findings (db.check › tag_areas)
FUNCS = {
    ("db.py", "check"): "model", ("db.py", "_check_pfd"): "pfd", ("db.py", "_check_mounts"): "mount", ("db.py", "_check_orphans"): "orphans",
    ("db.py", "_check_calc"): "calc", ("db.py", "_check_typical_sources"): "typical", ("db.py", "_check_loop_ports"): "loop",
    ("db.py", "_check_parts"): "parts", ("db.py", "_check_switches"): "switch", ("db.py", "_check_components"): "component",
    ("db.py", "_check_file_identities"): "identity", ("db.py", "_check_typical"): "typical", ("db.py", "_check_bal"): "balance",
    ("db.py", "_check_ctrl"): "control", ("db.py", "_check_interlock"): "interlock", ("db.py", "_check_team"): "team",
    ("db.py", "_check_drives"): "drive", ("db.py", "_check_same_as"): "same_as", ("db.py", "_check_scope"): "scope",
    ("piping.py", "check"): "piping", ("piping.py", "check_utility_sources"): "utility", ("piping.py", "check_ports"): "port",
    ("piping.py", "check_free_process_nozzles"): "piping",
    ("units.py", "check"): "units",
    ("interlock_check.py", "suspicious"): "interlock", ("interlock_check.py", "kind_reset"): "interlock",
    ("interlock_check.py", "states"): "interlock", ("interlock_check.py", "start_up"): "interlock",
}
STOP = {"a", "an", "the", "of", "to", "in", "on", "is", "are", "and", "or", "its", "it", "for", "by", "be", "with", "as", "at", "not", "no",
        "has", "have", "but", "from", "that", "this", "these", "than", "then", "see", "view", "e", "g", "s"}


def texts() -> dict[str, str]:
    """{template: area} of every `_("…")` in the functions of FUNCS."""
    out = {}
    for (fname, func), area in FUNCS.items():
        tree = ast.parse((REPO / "openpnid" / fname).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == func:
                for call in ast.walk(node):
                    if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "_" and call.args
                            and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str)):
                        out.setdefault(call.args[0].value, area)
    return out


def slug(template: str, area: str) -> str:
    words = re.sub(r"\{[^}]*\}", " ", template).lower()
    words = [w for w in re.findall(r"[a-z][a-z0-9_]*", words) if w not in STOP]
    return area + "." + "_".join(words[:5] or ["finding"])


def main() -> int:
    data = json.loads(TARGET.read_text(encoding="utf-8")) if TARGET.exists() else {"_doc": __doc__.strip().splitlines()[:3], "codes": {}, "retired": {}}
    codes, retired = data.setdefault("codes", {}), data.setdefault("retired", {})
    have = {t: c for c, t in codes.items()}
    pieces = set(data.get("fragments") or [])
    found = {t: a for t, a in texts().items() if t not in pieces}
    missing = [t for t in found if t not in have]
    gone = [c for c, t in codes.items() if t not in found]
    if "--check" in sys.argv:
        if missing or gone:
            print(f"openpnid/check_codes.json is not up to date ({len(missing)} text(s) without a code, {len(gone)} gone): run  python3 gen/make_check_codes.py")
            return 1
        print(f"openpnid/check_codes.json: up to date ({len(codes)} codes)")
        return 0
    for c in gone:
        retired[c] = codes.pop(c)
    taken = set(codes) | set(retired)
    for t in missing:
        base = slug(t, found[t])
        code, n = base, 2
        while code in taken:
            code, n = f"{base}_{n}", n + 1
        codes[code] = t
        taken.add(code)
    data["codes"] = dict(sorted(codes.items()))
    if pieces:
        data["fragments"] = sorted(pieces)
    data["retired"] = dict(sorted(retired.items()))
    TARGET.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Written: openpnid/check_codes.json — {len(missing)} new, {len(gone)} retired, {len(codes)} codes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
