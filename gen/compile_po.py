"""Compile a gettext .po file into the .mo the program reads — standard library only (no msgfmt needed).

    python3 gen/compile_po.py openpnid/i18n/it/LC_MESSAGES/openpnid.po        -> openpnid.mo next to it

Handles msgid / msgstr (multi-line strings, escapes), skips fuzzy and untranslated entries. Plural forms and
contexts are not used by OpenPnID. For anything more, use msgfmt (gettext) or Poedit.
"""

import ast
import struct
import sys
from pathlib import Path


def parse_po(text: str) -> dict[str, str]:
    entries, msgid, msgstr, cur, fuzzy = {}, None, None, None, False

    def flush():
        nonlocal msgid, msgstr, fuzzy
        if msgid is not None and msgstr and not fuzzy and msgid != "":
            entries[msgid] = msgstr
        elif msgid == "" and msgstr is not None:
            entries[""] = msgstr          # header
        msgid, msgstr, fuzzy = None, None, False

    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("#,") and "fuzzy" in line:
            fuzzy = True
        if not line or line.startswith("#"):
            if not line:
                flush()
            continue
        if line.startswith("msgid "):
            if msgid is not None:
                flush()
            msgid, cur = ast.literal_eval(line[6:]), "id"
        elif line.startswith("msgstr "):
            msgstr, cur = ast.literal_eval(line[7:]), "str"
        elif line.startswith('"'):
            piece = ast.literal_eval(line)
            if cur == "id":
                msgid += piece
            elif cur == "str":
                msgstr += piece
    flush()
    return entries


def write_mo(entries: dict[str, str], out: Path) -> None:
    keys = sorted(entries)
    ids = b"".join(k.encode("utf-8") + b"\0" for k in keys)
    strs = b"".join(entries[k].encode("utf-8") + b"\0" for k in keys)
    n = len(keys)
    offsets, o_id, o_str = [], 0, 0
    for k in keys:
        li, ls = len(k.encode("utf-8")), len(entries[k].encode("utf-8"))
        offsets.append((li, o_id, ls, o_str))
        o_id += li + 1
        o_str += ls + 1
    ids_start = 7 * 4 + 16 * n
    strs_start = ids_start + len(ids)
    table_id = b"".join(struct.pack("Ii", li, ids_start + oi) for li, oi, _, _ in offsets)
    table_str = b"".join(struct.pack("Ii", ls, strs_start + os_) for _, _, ls, os_ in offsets)
    header = struct.pack("Iiiiiii", 0x950412de, 0, n, 7 * 4, 7 * 4 + 8 * n, 0, 0)
    out.write_bytes(header + table_id + table_str + ids + strs)


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    po = Path(sys.argv[1])
    entries = parse_po(po.read_text(encoding="utf-8"))
    out = po.with_suffix(".mo")
    write_mo(entries, out)
    print(f"Written: {out} — {len([k for k in entries if k])} translated texts")


if __name__ == "__main__":
    main()
