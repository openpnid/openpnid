"""0.12.7: the CLI on a console in a legacy code page (a Windows cp1252 pipe) prints, it does not stop with 'charmap'."""
import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


class LegacyConsole(unittest.TestCase):
    def test_help_in_cp1252(self):
        env = dict(os.environ, PYTHONIOENCODING="cp1252", PYTHONPATH=str(REPO))
        r = subprocess.run([sys.executable, "-m", "openpnid", "--help"], capture_output=True, env=env, cwd=REPO)
        self.assertEqual(r.returncode, 0, r.stderr.decode("cp1252", "replace"))
        self.assertIn(b"OpenPnID", r.stdout)


if __name__ == "__main__":
    unittest.main()
