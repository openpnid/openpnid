"""0.15.102: the batch files for Windows (install-windows.bat, start-windows.bat, uninstall-windows.bat) — read here as text: they
are run for real by the CI on Windows (install-windows.bat --unattended). Run: python3 -m unittest discover tests"""
import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BATS = ("install-windows.bat", "start-windows.bat", "uninstall-windows.bat")


class Batches(unittest.TestCase):
    def test_crlf_and_kept_byte_for_byte(self):
        for name in BATS:
            data = (REPO / name).read_bytes()
            self.assertNotIn(b"\n", data.replace(b"\r\n", b""), name)          # every line ends with CRLF
            self.assertTrue(data.isascii(), name)
        self.assertIn("*.bat -text", (REPO / ".gitattributes").read_text(encoding="utf-8"))

    def test_every_goto_and_call_has_its_label(self):
        for name in BATS:
            text = (REPO / name).read_text(encoding="ascii")
            labels = {m.lower() for m in re.findall(r"^:(\w+)", text, re.M)} | {"eof"}
            used = {m.lower() for m in re.findall(r"\b(?:goto|call)\s+:?(\w+)", text, re.I)}
            used -= {"install", "the"}                                         # words of the comments
            self.assertFalse(used - labels, f"{name}: no label for {sorted(used - labels)}")

    def test_same_places_as_the_help(self):
        help_ = (REPO / "openpnid" / "help" / "en" / "005-installation.md").read_text(encoding="utf-8")
        self.assertIn(r"$HOME\.venvs\openpnid", help_)
        self.assertIn("install-windows.bat", help_)
        for name in BATS:
            self.assertIn(r"%USERPROFILE%\.venvs\openpnid", (REPO / name).read_text(encoding="ascii"), name)
        inst = (REPO / "install-windows.bat").read_text(encoding="ascii")
        self.assertIn("pip install --disable-pip-version-check -q -e", inst)
        self.assertIn("--unattended", inst)
        self.assertTrue((REPO / "openpnid" / "webui" / "static" / "openpnid.ico").is_file())    # the icon of the shortcut
        self.assertIn(r"openpnid\webui\static\openpnid.ico", inst)


    def test_winget_from_its_own_source_and_checked(self):
        """0.15.110 (first try on a real PC): Python.Python.3.12 is also in the Microsoft Store source; without --source winget
        stops and asks, and the script said "Python is installed" all the same."""
        lines = (REPO / "install-windows.bat").read_text(encoding="ascii").splitlines()
        calls = [i for i, l in enumerate(lines) if l.lstrip().startswith("winget install")]
        self.assertTrue(calls)
        for i in calls:
            self.assertIn("--source winget", lines[i])
            self.assertTrue(lines[i + 1].lstrip().lower().startswith("if errorlevel 1"), lines[i + 1])

    def test_listed_in_settings_apps_and_removed(self):
        """0.15.110: OpenPnID in Settings > Apps for this user (HKCU, no administrator), removed by uninstall-windows.bat."""
        key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\OpenPnID"
        inst = (REPO / "install-windows.bat").read_text(encoding="ascii")
        self.assertIn("HKCU:\\" + key, inst)
        self.assertIn("uninstall-windows.bat", inst.split("UninstallString", 1)[1].splitlines()[0])
        self.assertIn("HKCU:\\" + key, (REPO / "uninstall-windows.bat").read_text(encoding="ascii"))
        self.assertNotIn("HKLM", inst)

if __name__ == "__main__":
    unittest.main()
