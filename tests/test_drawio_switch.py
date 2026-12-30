"""0.16.39 (issue #9, I-057): the tests never start the draw.io of the computer, and the export can be switched off. Up to 0.16.38 a
draw.io installed as a snap (it cannot read /tmp) made every export of the suite wait about 5 s and fail (test_find_move_generate).
Now the suite sets OPENPNID_DRAWIO_FIND=0 (tests/support.py; OPENPNID_TEST_DRAWIO=1 to use the real one): a draw.io on the PATH or in
the usual places is not looked for, one given by path is still used. Settings › This computer › export of the drawings: off writes the
drawings and never starts draw.io."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import REPO   # noqa: E402
from openpnid import drawio_export as dx   # noqa: E402
from openpnid import ops   # noqa: E402


class TheSwitch(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-dxswitch-"))
        self.exe = self.tmp / "drawio"
        self.exe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        self.exe.chmod(self.exe.stat().st_mode | stat.S_IEXEC)
        self.cfg = Path(os.environ["XDG_CONFIG_HOME"]) / "openpnid" / "config.json"
        self.saved = self.cfg.read_text(encoding="utf-8") if self.cfg.exists() else None

    def tearDown(self):
        if self.saved is None:
            self.cfg.unlink(missing_ok=True)
        else:
            self.cfg.write_text(self.saved, encoding="utf-8")

    def write_cfg(self, data):
        self.cfg.parent.mkdir(parents=True, exist_ok=True)
        self.cfg.write_text(json.dumps(data), encoding="utf-8")

    def test_the_suite_does_not_look_for_the_draw_io_of_the_computer(self):
        self.write_cfg({})
        self.assertEqual("0", os.environ.get("OPENPNID_DRAWIO_FIND"))
        with mock.patch.dict(os.environ, {"PATH": str(self.tmp) + os.pathsep + os.environ.get("PATH", "")}):
            self.assertIsNone(dx.find_exe({}))
            with mock.patch.dict(os.environ, {"OPENPNID_DRAWIO_FIND": "1"}):
                self.assertEqual(str(self.exe), dx.find_exe({}))

    def test_a_draw_io_given_by_path_is_still_used(self):
        self.write_cfg({})
        self.assertEqual(str(self.exe), dx.find_exe({"toolchain": {"drawio": str(self.exe)}}))
        self.write_cfg({"drawio": str(self.exe)})
        self.assertEqual(str(self.exe), dx.find_exe({}))

    def test_switched_off_never_starts_it(self):
        self.write_cfg({"drawio": str(self.exe), "drawio_export": "off"})
        self.assertIsNone(dx.find_exe({}))
        drawing = self.tmp / "a.drawio"
        drawing.write_text("<mxfile><diagram name='p'><mxGraphModel/></diagram></mxfile>", encoding="utf-8")
        rc, msg = dx.export(dx.find_exe({}), drawing)
        self.assertEqual(1, rc)
        self.assertIn("switched off", msg)
        self.assertFalse(drawing.with_suffix(".svg").exists())


class TheSetting(unittest.TestCase):
    """The project is built from nothing (15P-DRY): this file runs in the public tree too."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openpnid-dxswitch-"))
        self.root = self.tmp / "c"
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
        for args, cwd in ((("new", "c", "--code", "15P-DRY", "--name", "Switch"), self.tmp), (("init",), self.root)):
            subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, check=True)

    def tearDown(self):
        ops.run(self.root, "settings_set", {"values": {"computer": {"drawio_export": "on"}}}, actor="engineer")
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_on_and_off_from_the_settings(self):
        r = ops.run(self.root, "settings_set", {"values": {"computer": {"drawio_export": "off"}}}, actor="engineer")
        self.assertTrue(r["ok"], r)
        self.assertIn("export of the drawings on this computer: off", r["changes"])
        self.assertTrue(dx.is_off())
        self.assertEqual("off", ops.run(self.root, "settings", {}, actor="engineer")["data"]["computer"]["drawio_export"])
        r = ops.run(self.root, "settings_set", {"values": {"computer": {"drawio_export": "maybe"}}}, actor="engineer")
        self.assertFalse(r["ok"])
        r = ops.run(self.root, "settings_set", {"values": {"computer": {"drawio_export": "off"}}}, actor="ai:test")
        self.assertFalse(r["ok"], "the settings of this computer are a person's")
        ops.run(self.root, "settings_set", {"values": {"computer": {"drawio_export": "on"}}}, actor="engineer")
        self.assertFalse(dx.is_off())


if __name__ == "__main__":
    unittest.main()
