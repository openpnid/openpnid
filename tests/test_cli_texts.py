"""The texts a new user meets first on the command line: no version marks in the help of the commands, of the options and of
the views (the reference chapters of the help are generated from them), and the hint after `new` names the command the user typed.
0.15.116: a project folder whose database was never built on this computer gets a message with the remedy, not a traceback."""

import contextlib
import io
import os
import subprocess
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import support  # noqa: E402,F401  (temporary XDG folders, the repository on sys.path)

from openpnid import __main__ as cli  # noqa: E402

HELP = Path(cli.__file__).resolve().parent / "help" / "en"
VERSION_MARK = re.compile(r"\b0\.1[0-9](?:\.[0-9]+)?\b")


class NoVersionMarks(unittest.TestCase):
    def test_generated_reference_chapters(self):
        for f in sorted(HELP.glob("8[0-5]-ref-*.md")):
            with self.subTest(chapter=f.name):
                hits = VERSION_MARK.findall(f.read_text(encoding="utf-8"))
                self.assertEqual(hits, [], f"{f.name} shows version numbers: {hits[:5]}")

    def test_view_descriptions(self):
        from openpnid.ods_export import VIEW_DOC
        marked = {n: d for n, d in VIEW_DOC.items() if VERSION_MARK.search(d)}
        self.assertEqual(marked, {})


class HintAfterNew(unittest.TestCase):
    def _run_new(self, argv0):
        with tempfile.TemporaryDirectory() as d:
            out = io.StringIO()
            argv = [argv0, "new", str(Path(d) / "p"), "--code", "T-1"]
            with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
                cli.main()
            return out.getvalue()

    def test_installed_command(self):
        self.assertIn("&& openpnid init", self._run_new("/opt/venvs/openpnid/bin/openpnid"))

    def test_python_m(self):
        self.assertIn("&& python3 -m openpnid init", self._run_new(cli.__file__))


class NoDatabaseYet(unittest.TestCase):
    """A project folder copied from another computer: the database is not built here (the dashboard builds it at the first opening)."""

    def test_message_instead_of_a_traceback(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, PYTHONPATH=str(support.REPO), PYTHONIOENCODING="utf-8", OPENPNID_DB_DIR=str(Path(d) / "db"))
            run = lambda *args, cwd=d: subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env,  # noqa: E731
                                                      capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(run("new", "p", "--code", "T-1").returncode, 0)
            for args in (["check"], ["lines"], ["interlocks", "--ods"], ["verify"]):
                with self.subTest(args=args):
                    r = run(*args, cwd=str(Path(d) / "p"))
                    self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                    self.assertNotIn("Traceback", r.stderr)
                    self.assertIn("ERROR: the database of this project is not built on this computer", r.stderr)
                    self.assertIn("openpnid init", r.stderr)
            self.assertEqual(run("init", cwd=str(Path(d) / "p")).returncode, 0)
            r = run("check", cwd=str(Path(d) / "p"))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("OK — no issues", r.stdout)


if __name__ == "__main__":
    unittest.main()
