"""0.17.6 (issue #53): the registry of the projects (projects.json) — temporary copies made by the program (the preview of a group, verify)
never enter it and get no safety copy; it is written through a temporary file under a lock, so parallel commands lose no entry; a file
that does not read is never replaced by an empty one."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
from openpnid import project as prj   # noqa: E402

TOUCH = """
import sys, json
from pathlib import Path
from openpnid import project as prj
for i in range(int(sys.argv[2])):
    prj.touch_registry(Path(sys.argv[1]), {"project": {"code": "P" + Path(sys.argv[1]).name, "name": "x"}})
    prj.registry()
"""


class RegistrySafe(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-registry-"))
        self.env = dict(os.environ, PYTHONPATH=str(REPO), XDG_CONFIG_HOME=str(self.tmp / "config"), XDG_DATA_HOME=str(self.tmp / "data"))
        self.reg = self.tmp / "config" / "openpnid" / "projects.json"

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def folder(self, name, temporary=False):
        f = self.tmp / name
        f.mkdir()
        (f / "project.json").write_text(json.dumps({"project": {"code": "P" + name}}), encoding="utf-8")
        if temporary:
            prj.mark_temporary(f)
        return f

    def run_touch(self, folder, n=1):
        return subprocess.Popen([sys.executable, "-c", TOUCH, str(folder), str(n)], env=self.env)

    def test_parallel_writers_lose_nothing(self):
        folders = [self.folder(f"f{i}") for i in range(8)]
        procs = [self.run_touch(f, 15) for f in folders]
        for p in procs:
            self.assertEqual(p.wait(), 0)
        reg = json.loads(self.reg.read_text(encoding="utf-8"))
        self.assertEqual(sorted(reg), sorted("P" + f.name for f in folders))
        self.assertEqual([], [x.name for x in self.reg.parent.iterdir() if x.name.endswith((".tmp", ".lock"))])

    def test_temporary_copy_and_unreadable_file(self):
        self.assertEqual(self.run_touch(self.folder("tmpcopy", temporary=True)).wait(), 0)
        self.assertFalse(self.reg.exists(), "a temporary copy is not a known project")
        self.assertEqual(self.run_touch(self.folder("real")).wait(), 0)
        self.assertIn("Preal", json.loads(self.reg.read_text(encoding="utf-8")))
        self.reg.write_text('{"Preal": {"path": "/x"', encoding="utf-8")            # half a file
        self.assertEqual(self.run_touch(self.folder("other")).wait(), 0)
        self.assertEqual('{"Preal": {"path": "/x"', self.reg.read_text(encoding="utf-8"), "never replaced by an empty one")


class TemporaryCopies(unittest.TestCase):
    """The copy of the preview of a group and of verify are marked, so they never enter the registry."""

    def test_group_and_verify_mark_their_copy(self):
        src = (REPO / "openpnid" / "ops" / "group.py").read_text(encoding="utf-8")
        self.assertIn("prj.mark_temporary(dst)", src)
        main = (REPO / "openpnid" / "__main__.py").read_text(encoding="utf-8")
        self.assertIn("prj.mark_temporary(copy)", main)
        from openpnid import updates

        class FakeDB:
            root = Path(tempfile.mkdtemp(prefix="openpnid-fake-"))
        prj.mark_temporary(FakeDB.root)
        self.assertIsNone(updates.backup_before_upgrade(FakeDB, "0.1"))


if __name__ == "__main__":
    unittest.main()
