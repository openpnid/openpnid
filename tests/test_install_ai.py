"""0.15.75: the installation guides for an AI assistant (INSTALL_AI.md, INSTALL_AI_short.md) say what the help says.

The help chapter Installation is the single source: every command of the guides, every row of their troubleshooting
tables (complete guide) and the address of the repository must be found there, so a change of the installation is made
in the help first and a guide left behind fails here."""

import re
import subprocess
import sys
import tomllib
import unittest

from support import REPO

HELP = REPO / "openpnid" / "help" / "en" / "005-installation.md"
GUIDES = [REPO / "INSTALL_AI.md", REPO / "INSTALL_AI_short.md"]


def commands(text, lang="sh"):
    """The command lines of the ```sh blocks (```powershell: the Windows steps), without comments."""
    out = []
    for block in re.findall(r"```" + lang + r"\n(.*?)```", text, re.S):
        for line in block.splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                out.append(line)
    return out


def help_commands(text):
    """Every command the help shows: the lines of its code blocks (without comments) and its `inline` code."""
    found = set()
    for block in re.findall(r"```\n(.*?)```", text, re.S):
        for line in block.splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                found.add(line)
    found.update(c.strip() for c in re.findall(r"`([^`\n]+)`", text))
    return found


class InstallGuides(unittest.TestCase):
    def setUp(self):
        self.help = HELP.read_text(encoding="utf-8")
        self.known = help_commands(self.help)

    def test_every_command_is_in_the_help(self):
        for guide in GUIDES:
            cmds = commands(guide.read_text(encoding="utf-8"))
            self.assertTrue(len(cmds) >= 7, guide.name)
            for c in cmds:
                self.assertIn(c, self.known, f"{guide.name}: `{c}` is not in the help chapter Installation")

    def test_the_windows_steps_are_in_the_help(self):
        for guide in GUIDES:
            cmds = [c.strip() for block in re.findall(r"```powershell\n(.*?)```", guide.read_text(encoding="utf-8"), re.S)
                    for c in block.splitlines() if c.strip()]
            self.assertIn("py -m venv $HOME\\.venvs\\openpnid", cmds, guide.name)
            for c in cmds:
                self.assertIn(c, self.known, f"{guide.name}: `{c}` is not in the help chapter Installation")

    def test_the_steps_are_all_there(self):
        for guide in GUIDES:
            cmds = commands(guide.read_text(encoding="utf-8"))
            for must in ("python3 -m venv ~/.venvs/openpnid", "~/.venvs/openpnid/bin/pip install -e .",
                         "openpnid --version", "openpnid web"):
                self.assertIn(must, cmds, guide.name)

    def test_troubleshooting_rows_are_the_help_rows(self):
        text = (REPO / "INSTALL_AI.md").read_text(encoding="utf-8")
        part = text.split("### If something goes wrong", 1)[1].split("###", 1)[0]
        rows = [r for r in part.splitlines() if r.startswith("| `")]
        self.assertTrue(len(rows) >= 5)
        for r in rows:
            self.assertIn(r, self.help)

    def test_repository_and_python(self):
        meta = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        url = meta["urls"]["Repository"]
        minimum = meta["requires-python"].lstrip(">=")
        self.assertIn(f"git clone {url} ~/apps/openpnid", self.help)
        self.assertIn(f"Python {minimum} or newer", self.help)
        for guide in GUIDES:
            text = guide.read_text(encoding="utf-8")
            self.assertIn(url, text)
            self.assertIn(f"{minimum} or newer", text)
            self.assertEqual([], re.findall(r"(?<![\d.])0\.\d+\.\d+(?![\d.])", text),
                             f"{guide.name}: no version number in a guide, it would go stale")

    def test_linked_from_the_help_and_the_readme(self):
        readme = (REPO / "README.md").read_text(encoding="utf-8")
        for guide in GUIDES:
            self.assertIn(guide.name, self.help)
            self.assertIn(guide.name, readme)

    def test_version_option(self):
        from openpnid import __version__
        r = subprocess.run([sys.executable, "-m", "openpnid", "--version"], cwd=REPO, capture_output=True, text=True)
        self.assertEqual(0, r.returncode)
        self.assertEqual(f"openpnid {__version__}", r.stdout.strip())


if __name__ == "__main__":
    unittest.main()
