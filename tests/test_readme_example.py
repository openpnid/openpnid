"""0.15.90 (point 30 of the list): the first steps of the README, on an empty project, in the public tree too — openpnid new, init,
a tank feeding a pump through the operations, the Check, the PFD drawing and the P&ID written, the equipment list and the line list.
The program a newcomer installs has to get this far; nothing here needs the reference project of the development repository."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402

from openpnid import ops   # noqa: E402


class ReadmeFirstSteps(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-readme-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cli(self, *args, cwd=None):
        r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd or self.root, env=self.env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def do(self, name, params):
        r = ops.run(self.root, name, params, actor="engineer")
        self.assertTrue(r["ok"], r)
        return r

    def test_from_new_to_the_lists(self):
        from openpnid import __version__
        self.assertIn(__version__, self.cli("--version", cwd=self.tmp))
        self.cli("new", "my_skid", "--code", "15P-DRY", "--name", "Drying demo", cwd=self.tmp)
        self.root = self.tmp / "my_skid"
        self.cli("init")
        self.do("units_add", {"cells": [{"code": "30", "name": "Process"}], "units": [{"cell": "30", "code": "010", "name": "Drying"}]})
        eq = self.do("equipment_add", {"unit": "30010", "name": "Feed buffer"})["data"]["id"]
        tank = self.do("item_add", {"equipment": eq, "class": "TK", "name": "Feed tank"})["data"]["tag"]
        pump = self.do("item_add", {"equipment": eq, "class": "PU", "name": "Feed pump"})["data"]["tag"]
        self.do("item_add", {"equipment": eq, "class": "MO", "name": "Feed pump motor", "drives": pump})
        self.do("battery_limit_add", {"code": "BL-FEED", "name": "Wet feed", "kind": "process", "direction": "in", "service": "PROD"})
        self.do("connect", {"from": "BL-FEED", "to": f"{tank}:N1", "service": "PROD"})
        self.do("connect_by_role", {"from": tank, "to": pump, "service": "PROD"})
        self.cli("check")
        self.do("generate", {"what": "both"})
        self.assertTrue((self.root / "03_schematics/pfd/15P-DRY-PFD-001.drawio").exists())
        self.assertTrue((self.root / "03_schematics/pid/15P-DRY-PID-001.drawio").exists())
        tags = self.cli("tags")
        self.assertIn(tank, tags)
        self.assertIn(pump, tags)
        self.assertIn("PROD", self.cli("lines"))


if __name__ == "__main__":
    unittest.main()
