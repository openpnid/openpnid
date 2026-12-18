"""Writes docs/AI_GUIDE.md from the registry of the operations (openpnid/ops/guide.py).  --check: fails when the file is not
what the program produces — run it before every delivery, like make_help_reference.py."""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from openpnid.ops.guide import guide_text  # noqa: E402

TARGET = REPO / "docs" / "AI_GUIDE.md"


def main() -> int:
    text = guide_text()
    if "--check" in sys.argv:
        old = TARGET.read_text(encoding="utf-8") if TARGET.exists() else ""
        if old != text:
            print(f"{TARGET.relative_to(REPO)} is not up to date: run  python3 gen/make_ai_guide.py")
            return 1
        print(f"{TARGET.relative_to(REPO)}: up to date")
        return 0
    TARGET.write_text(text, encoding="utf-8", newline="\n")
    print(f"Written: {TARGET.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
