"""0.15.103 (B3): a small drying demo (15P-DRY) with errors put in on purpose, and what the Check and the review find of them.
The models and the list of the seeded errors are in tests/seeded_errors/ (expected.json says, for each error, the finding that must
come out). The test prints 'seeded errors found: N of M'; it fails when a found error is no longer found (a check or a rule broken)
and when one the program did not see is found (then expected.json and the CHANGELOG are updated with the new count). Nothing here
needs the reference project of the development repository: it runs in the public tree too."""

import json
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

HERE = Path(__file__).resolve().parent / "seeded_errors"
MODELS = (("bfd_model.json", "03_schematics/bfd"), ("pfd_model.json", "03_schematics/pfd"),
          ("piping_model.json", "03_schematics/pid"), ("ctrl_model.json", "03_schematics/ctrl"))


def matches(err: dict, check: list, review: list) -> bool:
    if err["where"] == "review":
        return any(f["key"] == err["key"] for f in review)
    want = [x for x in (err.get("tag"), err.get("line"), err.get("contains")) if x]
    return any(all(w in i["message"] for w in want) for i in check)


class SeededErrors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="openpnid-seeded-"))
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")

        def cli(*args, cwd):
            r = subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
            assert r.returncode == 0, " ".join(args) + "\n" + r.stdout + r.stderr
            return r.stdout

        cli("new", "seeded", "--code", "15P-DRY", "--name", "Drying demo, seeded errors", cwd=cls.tmp)
        cls.root = cls.tmp / "seeded"
        cli("init", cwd=cls.root)
        for name, folder in MODELS:
            (cls.root / folder).mkdir(parents=True, exist_ok=True)
            shutil.copyfile(HERE / name, cls.root / folder / name)
            cli("load", f"{folder}/{name}", "--prune", cwd=cls.root)
        cls.check = ops.run(cls.root, "check", {}, actor="engineer")["data"]["issues"]
        cls.review = ops.run(cls.root, "review", {}, actor="engineer")["data"]["findings"]
        cls.expected = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))["errors"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_what_is_found(self):
        found = {e["id"] for e in self.expected if matches(e, self.check, self.review)}
        said = {e["id"] for e in self.expected if e["found"]}
        print(f"\nseeded errors found: {len(found)} of {len(self.expected)}", file=sys.stderr)
        lost = sorted(said - found)
        self.assertFalse(lost, "seeded errors no longer found: " + "; ".join(f"{e['id']} {e['what']}" for e in self.expected if e["id"] in lost))
        new = sorted(found - said)
        self.assertFalse(new, "seeded errors found now (update tests/seeded_errors/expected.json and the CHANGELOG): " + ", ".join(new))

    def test_every_finding_has_its_code(self):
        """0.16.5 (D11): every finding of the Check of this project carries its stable code."""
        self.assertEqual([], [i["message"] for i in self.check if not i.get("code")])

    def test_the_list_holds_together(self):
        ids = [e["id"] for e in self.expected]
        self.assertEqual(len(ids), len(set(ids)))
        for e in self.expected:
            self.assertIn(e["where"], ("check", "review"), e["id"])
            self.assertTrue(e["found"] or e.get("why"), e["id"] + ": a seeded error the program does not see says why")
        rules = {f["rule"] for f in self.review}
        from openpnid import design_rules as drc
        self.assertTrue(rules <= {r["id"] for r in drc.load(self.root)}, "every finding comes from a rule of the catalog")
        for e in self.expected:
            if e["where"] == "review" and e["found"]:
                self.assertIn(e["key"].split("|")[0], rules)


if __name__ == "__main__":
    unittest.main()
