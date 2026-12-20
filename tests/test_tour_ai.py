"""The guided tour for an AI assistant (TOUR_AI.md) names only what exists: the operations it tells the assistant to use, the
commands, the chapters of the help it cites, the goals of a project, the files it points to — and no version number, which
would go stale. It is linked from the README, from the help (Quick start, Working with an AI) and from the page of the site."""

import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO  # noqa: E402

import openpnid.ops  # noqa: E402,F401  (registers every operation)
from openpnid.ops import cli as ops_cli, core  # noqa: E402
from openpnid import __main__ as main_mod  # noqa: E402

GUIDE = REPO / "TOUR_AI.md"
HELP = REPO / "openpnid" / "help" / "en"


def help_titles() -> set:
    out = set()
    for f in HELP.glob("*.md"):
        m = re.search(r"^title: (.+)$", f.read_text(encoding="utf-8"), re.M)
        if m:
            out.add(m.group(1).strip())
    return out


class TourGuide(unittest.TestCase):
    def setUp(self):
        self.text = GUIDE.read_text(encoding="utf-8")

    def test_operations_exist(self):
        names = set(re.findall(r"`([a-z_]+)`", self.text))
        self.assertTrue({"help", "status", "describe", "screen", "session_begin", "session_undo"} <= names)
        unknown = sorted(n for n in names if n not in core.REGISTRY)
        self.assertEqual(unknown, [], "operations named in TOUR_AI.md that do not exist")

    def test_commands_exist(self):
        src = Path(main_mod.__file__).read_text(encoding="utf-8") + Path(ops_cli.__file__).read_text(encoding="utf-8")
        commands = set(re.findall(r"add_parser\(\"([a-z-]+)\"", src))
        used = set(re.findall(r"`openpnid ([a-z-]+)", self.text))
        self.assertTrue(used)
        self.assertEqual(sorted(used - commands), [])

    def test_chapters_exist(self):
        titles = help_titles()
        cited = set()
        for group in re.findall(r"[Cc]hapters? ((?:\*[^*]+\*(?:, | and )?)+)", self.text):
            cited.update(re.findall(r"\*([^*]+)\*", group))
        self.assertTrue({"Known limits", "Installation", "How OpenPnID behaves", "Working with an AI"} <= cited, cited)
        self.assertEqual(sorted(cited - titles), [], "chapters cited by TOUR_AI.md that the help does not have")
        self.assertIn("Worked example", titles)
        self.assertIn("*Worked example*", self.text)

    def test_goals_are_the_goals_of_the_program(self):
        goals = [g["title"] for g in json.loads((REPO / "openpnid" / "workflow.json").read_text(encoding="utf-8"))["goals"]]
        sentence = self.text.split("OpenPnID lets a project aim at a **goal**", 1)[1].split("\n", 1)[0]
        self.assertEqual(re.findall(r"\*([^*]+)\*", sentence)[:len(goals)], goals)
        for row in re.findall(r"^\| [A-Z][^|]+\| [^|]+\| \*([^*|]+)\* \|$", self.text, re.M):
            self.assertIn(row, goals)

    def test_files_exist(self):
        for f in ("INSTALL_AI.md", "docs/AI_GUIDE.md", "openpnid/help/en/"):
            self.assertIn(f"`{f}`", self.text)
            self.assertTrue((REPO / f).exists(), f)

    def test_no_version_number(self):
        self.assertEqual([], re.findall(r"(?<![\d.])0\.\d+\.\d+(?![\d.])", self.text))

    def test_linked(self):
        self.assertIn("TOUR_AI.md", (REPO / "README.md").read_text(encoding="utf-8"))
        self.assertIn("`TOUR_AI.md`", (HELP / "00-quick-start.md").read_text(encoding="utf-8"))
        self.assertIn("`TOUR_AI.md`", (HELP / "23-ai.md").read_text(encoding="utf-8"))
        site = REPO / "site" / "openpnid"
        if site.is_dir():                     # the site is in the private repository only
            self.assertIn("downloads/TOUR_AI.md", (site / "index.html").read_text(encoding="utf-8"))
            self.assertEqual((site / "downloads" / "TOUR_AI.md").read_text(encoding="utf-8"), self.text)


if __name__ == "__main__":
    unittest.main()
