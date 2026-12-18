"""Our P&ID symbols: compile openpnid/pid/stencils/*.xml into the styles of openpnid/pid/symbols.json.

    python3 gen/make_stencils.py            write 'style' of every symbol that index.json names (and of the three bubbles):
                                            shape=stencil(<the compiled stencil>) and the rest of the style; the draw.io shape it
                                            replaced stays as 'drawio' (a record, never drawn); symbols.json is rewritten the way
                                            the catalogs are
    python3 gen/make_stencils.py --check    nothing written: exit 1 when a style is not the compiled stencil, a stencil is in no
                                            symbol, or a style still draws a draw.io shape

After changing a stencil: this script, then the tests (tests/test_own_symbols.py) and a new review sheet
(python3 gen/symbol_review.py own <file.drawio>). The dashboard reads the stencils from symbols.json (/static/symbol-stencils.js).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from openpnid.pid import own_symbols as osy                 # noqa: E402


def main(argv: list) -> int:
    check = "--check" in argv[1:]
    text = osy.SYMBOLS.read_text(encoding="utf-8")
    sym = json.loads(text)
    if check:
        bad = osy.problems(sym)
        for line in bad:
            print(line)
        print(f"openpnid/pid/symbols.json: {'out of date' if bad else 'our symbols up to date'} ({len(osy.names())} stencils)")
        return 1 if bad else 0
    new = json.dumps(osy.compile_into(sym), indent=2, ensure_ascii=False) + "\n"
    if new != text:
        osy.SYMBOLS.write_text(new, encoding="utf-8")
    bad = osy.problems(json.loads(new))
    for line in bad:
        print(line)
    print(f"{len(osy.names())} stencils compiled into openpnid/pid/symbols.json")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
