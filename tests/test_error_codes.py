"""0.15.134 (prerequisite S4 of the AI operations): every code of a refusal that an operation can give is in the table of
section 6 of the guide for the AI (`ops/guide.py › ERRORS`), and every code of the table is still given somewhere. The codes are
read from the source: OpError("code", …), PartsError("code", …) (the parts operations pass them on) and the error dictionaries
written by hand ("error": {"code": "…"})."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
from openpnid import ops   # noqa: E402,F401  (registers the operations)
from openpnid.ops import core, guide   # noqa: E402

RAISED = re.compile(r'(?:OpError|PartsError)\(\s*"([a-z_]+)"')
WRITTEN = re.compile(r'"error":\s*\{\s*"code":\s*"([a-z_]+)"')
# codes of the table that are not raised as such: a remark on a result that is ok
NOT_RAISED = {"needs_approval"}


def used_codes() -> dict:
    found = {}
    for f in sorted((REPO / "openpnid").rglob("*.py")):
        text = f.read_text(encoding="utf-8")
        for rx in (RAISED, WRITTEN):
            for m in rx.finditer(text):
                found.setdefault(m[1], set()).add(f.relative_to(REPO).as_posix())
    return found


def table_codes() -> set:
    out = set()
    for codes, _text in guide.ERRORS:
        for c in codes.split(" / "):
            out.add(c.split(" (")[0].strip("` "))
    return out


class ErrorTable(unittest.TestCase):
    def test_every_code_given_is_in_the_table(self):
        missing = {c: sorted(fs) for c, fs in used_codes().items() if c not in table_codes()}
        self.assertEqual({}, missing, "codes given by the operations but not in guide.ERRORS — write their row")

    def test_every_code_of_the_table_is_given(self):
        dead = sorted(table_codes() - set(used_codes()) - NOT_RAISED)
        self.assertEqual([], dead, "codes in guide.ERRORS that no operation gives any more")

    def test_operations_named_in_the_table_exist(self):
        named = {n for _codes, text in guide.ERRORS for n in re.findall(r"`([a-z_]+)`", text)}
        self.assertEqual([], sorted(named - set(core.REGISTRY)))

    def test_the_guide_has_the_table(self):
        text = guide.guide_text()
        for codes, _text in guide.ERRORS:
            self.assertIn("| `" + codes + "` |", text)


if __name__ == "__main__":
    unittest.main()
