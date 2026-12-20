"""0.15.117: the page header and footer of the datasheets (.ods and .odt, the RFQ package) and the company in the footer of the lists
come from the project. A project made by openpnid new (title block base neutral, 0.15.86) takes its own title block — contacts in
the header, company in the footer — and carries nothing of 15P; a project of before 0.15.86 keeps the 15P texts it always had;
project.json › letterhead still wins over both."""

import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import support  # noqa: E402

from openpnid import settings  # noqa: E402
from openpnid.ods_export import OdsBook  # noqa: E402
from openpnid.odt_export import letterhead  # noqa: E402

NEUTRAL = {"drawings": {"title_block": {"base": "neutral"}}}


def footer_of(config: dict) -> str:
    class Book(OdsBook):
        def build(self):
            return []
    styles = Book(SimpleNamespace(config=config, root=Path("/opt/none")))._styles()
    return re.sub(r"<[^>]+>", " ", re.search(r"<style:footer>(.*?)</style:footer>", styles, re.S).group(1))


class Defaults(unittest.TestCase):
    def test_project_of_before_keeps_the_15p_texts(self):
        d = settings.letterhead_default({})
        self.assertIn("15p.solutions", d["header"])
        self.assertIn("15P solutions", d["footer"])
        self.assertIn("15P solutions", footer_of({}))

    def test_new_project_is_neutral(self):
        d = settings.letterhead_default(NEUTRAL)
        self.assertEqual(d, {"header": "", "footer": "", "company": ""})
        self.assertNotIn("15P", footer_of(NEUTRAL))
        self.assertEqual(footer_of(NEUTRAL).split(), ["1", "/", "1"])           # the page and the count only

    def test_new_project_takes_its_title_block(self):
        cfg = {"drawings": {"title_block": {"base": "neutral", "company": "ACME", "company_2": "Engineering",
                                            "contacts": ["www.acme.example", "+1 555 0100", ""]}}}
        self.assertEqual(settings.letterhead_default(cfg),
                         {"header": "www.acme.example – +1 555 0100", "footer": "ACME Engineering", "company": "ACME Engineering"})
        self.assertIn("ACME Engineering –", footer_of(cfg))

    def test_project_json_letterhead_wins(self):
        cfg = dict(NEUTRAL, letterhead={"header": "My header", "footer": "My footer"})
        lh = letterhead(cfg, None)
        self.assertEqual((lh["header"], lh["footer"], lh["background"]), ("My header", "My footer", None))


class NewProjectDatasheets(unittest.TestCase):
    def test_datasheets_of_a_new_project_carry_nothing_of_15p(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, PYTHONPATH=str(support.REPO), PYTHONIOENCODING="utf-8", OPENPNID_DB_DIR=str(Path(d) / "db"))
            def run(*args, cwd):
                r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                return r
            run("new", "p", "--code", "T-1", "--name", "Test", cwd=d)
            root = Path(d) / "p"
            run("init", cwd=root)
            run("tags", "--ods", cwd=root)
            from openpnid.db import ProjectDB
            from openpnid.ods_export import DatasheetODS
            old = os.environ.get("OPENPNID_DB_DIR")
            os.environ["OPENPNID_DB_DIR"] = env["OPENPNID_DB_DIR"]
            try:
                db = ProjectDB(root)
                DatasheetODS(db).write(root / "04_lists" / "datasheets" / "T-1-DS-001.ods")      # no item yet: the Index only
                db.con.close()
            finally:
                os.environ.pop("OPENPNID_DB_DIR") if old is None else os.environ.__setitem__("OPENPNID_DB_DIR", old)
            files = [*root.glob("04_lists/datasheets/*.ods"), *root.glob("04_lists/equipment_list/*.ods")]
            self.assertEqual(len(files), 2, files)
            for f in files:
                with self.subTest(file=f.name):
                    styles = zipfile.ZipFile(f).read("styles.xml").decode("utf-8")
                    self.assertNotRegex(styles, r"(?i)15p\.solutions|15P solutions|Palladio|VAT")


if __name__ == "__main__":
    unittest.main()
