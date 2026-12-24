"""Writes docs/schemas/<model>.schema.json from the forms of the dashboard (openpnid/model_schemas.py, 0.15.134).  --check:
fails when a file is not what the program produces — run it before every delivery, like make_ai_guide.py."""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from openpnid.model_schemas import schemas, text_of  # noqa: E402

TARGET = REPO / "docs" / "schemas"


def main() -> int:
    want = {name[:-5] + ".schema.json": text_of(s) for name, s in schemas().items()}
    if "--check" in sys.argv:
        bad = [n for n, t in want.items() if not (TARGET / n).exists() or (TARGET / n).read_text(encoding="utf-8") != t]
        extra = sorted(p.name for p in TARGET.glob("*.schema.json") if p.name not in want) if TARGET.exists() else []
        if bad or extra:
            print(f"docs/schemas is not up to date ({', '.join(bad + extra)}): run  python3 gen/make_model_schemas.py")
            return 1
        print(f"docs/schemas: up to date ({len(want)} schemas)")
        return 0
    TARGET.mkdir(parents=True, exist_ok=True)
    for n, t in want.items():
        (TARGET / n).write_text(t, encoding="utf-8", newline="\n")
    print(f"Written: {len(want)} schemas in docs/schemas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
