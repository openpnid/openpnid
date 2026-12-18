"""`python3 -m p15chain …` = `python3 -m openpnid …` (old name, kept for 0.12.x)."""
import sys

from openpnid.__main__ import run

if __name__ == "__main__":
    if "--quiet-alias" not in sys.argv and sys.stderr.isatty():
        print("p15chain is now OpenPnID: use  python3 -m openpnid …  (or the command openpnid)", file=sys.stderr)
    sys.argv = [a for a in sys.argv if a != "--quiet-alias"]
    run()
