"""Help chapters and their translations.

    python3 gen/help_status.py              table: chapter, English hash, languages present / stale
    python3 gen/help_status.py --check      exit 1 if a translation is stale or its source hash is missing, or a link is broken

The `source:` of a translated chapter's front matter must be the hash of the English text it was made from (printed here).
--check also verifies the `help:` links of every chapter (chapter exists; anchor exists in the English text), the links to a
section of the same chapter (`](#anchor)`) and the targets of help_map.json (the ? of every page of the dashboard).
0.15.99: and that every operation the help names — `openpnid do NAME`, "operation `NAME`", "operations `A`, `B`" — exists in the
registry of the operations (an assistant reads the help: it must never be sent to an operation that does not exist).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from openpnid.webui import help as h  # noqa: E402


def main() -> int:
    check = "--check" in sys.argv
    en = {c["slug"]: c for c in h.chapters("en")}
    langs = sorted(p.name for p in h.HELP_DIR.iterdir() if p.is_dir() and p.name != "en")
    bad = 0
    anchors = {}
    for slug, c in en.items():
        meta, body = h._read(c["path"])
        doc = h._Doc()
        h._blocks(body.splitlines(), doc)
        anchors[slug] = {hid for _l, hid, _t in doc.heads}
    print(f"{'chapter':<22}{'hash':<12}" + "".join(f"{l:<10}" for l in langs))
    for slug, c in en.items():
        _m, body = h._read(c["path"])
        hs = h.source_hash(body)
        row = f"{slug:<22}{hs:<12}"
        for l in langs:
            f = h.HELP_DIR / l / c["path"].name
            if not f.is_file():
                row += f"{'missing':<10}"
                continue
            meta, _b = h._read(f)
            st = "ok" if meta.get("source") == hs else "STALE"
            bad += st != "ok"
            row += f"{st:<10}"
        print(row)
    for f in sorted(h.HELP_DIR.glob("*/*.md")):
        _m, body = h._read(f)
        for m in re.finditer(r"\(help:([\w-]+)(?:#([\w-]+))?\)", body):
            if m[1] not in en:
                print(f"broken link in {f.relative_to(h.HELP_DIR)}: help:{m[1]}")
                bad += 1
            elif m[2] and m[2] not in anchors[m[1]]:
                print(f"broken anchor in {f.relative_to(h.HELP_DIR)}: help:{m[1]}#{m[2]}")
                bad += 1
        slug = re.sub(r"^\d+-", "", f.stem)
        for m in re.finditer(r"\]\(#([\w-]+)\)", body):                    # a section of the same chapter
            if slug in anchors and m[1] not in anchors[slug]:
                print(f"broken anchor in {f.relative_to(h.HELP_DIR)}: #{m[1]}")
                bad += 1
    import openpnid.ops  # noqa: F401,E402  (registers the operations)
    from openpnid.ops.core import REGISTRY
    named = re.compile(r"openpnid do ([a-z_]+)|\boperations? ((?:`[a-z_]+`(?:,? (?:and |or )?)?)+)")
    for f in sorted(h.HELP_DIR.glob("en/*.md")):                         # 0.15.99: the operations the help names exist
        _m, body = h._read(f)
        for m in named.finditer(body):
            for name in ([m[1]] if m[1] else re.findall(r"`([a-z_]+)`", m[2])):
                if name not in REGISTRY:
                    print(f"{f.relative_to(h.HELP_DIR)}: operation {name} is not in the registry of the operations")
                    bad += 1
    for rule in h.help_map():                                              # the ? of the dashboard pages
        try:
            re.compile(rule[0])
        except re.error as e:
            print(f"help_map.json: {rule[0]!r} is not a regular expression ({e})")
            bad += 1
        target, _sep, anchor = rule[1].partition("#")
        if target not in en or (anchor and anchor not in anchors[target]):
            print(f"help_map.json: {rule[0]} -> {rule[1]}: no such chapter or section")
            bad += 1
    return 1 if (check and bad) else 0


if __name__ == "__main__":
    sys.exit(main())
