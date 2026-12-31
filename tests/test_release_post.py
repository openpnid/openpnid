"""0.16.11 (point 51: the post, semi-automatic) — the kit of a release from the public CHANGELOG: the notes of the version, the
draft of the post in English for its minor series (0.16.13: English only), the image; the workflow release-post of the public repository
makes it when a release is published and keeps it as an artifact (nothing is posted)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "gen"))
import release_post as rp   # noqa: E402

PUBLIC = """# Changelog

What changes for the user.

## 0.9.3

- **Notes** for the user,
  on two lines.

## 0.9.2 — First public release

- Written by hand.

## 0.8.7

- An older series.
"""


class Kit(unittest.TestCase):
    def test_notes_and_drafts(self):
        self.assertEqual(rp.release_notes(PUBLIC, "0.9.3"), "- **Notes** for the user,\n  on two lines.")
        self.assertIsNone(rp.release_notes(PUBLIC, "0.9.4"))
        en = rp.post_draft(PUBLIC, "0.9.3")
        self.assertIn("OpenPnID 0.9", en)
        self.assertIn("Written by hand", en)                    # every version of the series
        self.assertNotIn("older series", en)                    # not the series before
        self.assertIn("https://github.com/openpnid/openpnid/releases", en)
        self.assertIn("draft of the post", en)
        self.assertFalse(hasattr(rp, "post_draft_it"))          # 0.16.13: the post is in English only

    def test_since_the_release_before(self):
        """0.17.6: a public release after several private versions has the notes of every version since the release before."""
        notes = rp.release_notes(PUBLIC, "0.9.3", since="0.8.7")
        self.assertEqual(notes.count("### "), 2)
        self.assertLess(notes.index("### 0.9.3"), notes.index("### 0.9.2"))
        self.assertNotIn("older series", notes)
        self.assertEqual(rp.release_notes(PUBLIC, "0.9.3", since="0.9.2"), rp.release_notes(PUBLIC, "0.9.3"))
        sh = (REPO / "public" / "publish.sh")
        if sh.is_file():
            self.assertIn("--since", sh.read_text(encoding="utf-8"))

    def test_the_command(self):
        with tempfile.TemporaryDirectory() as t:
            src = Path(t) / "CHANGELOG.md"
            src.write_text(PUBLIC, encoding="utf-8")
            out = Path(t) / "kit"
            r = subprocess.run([sys.executable, str(REPO / "gen" / "release_post.py"), "v0.9.3", "--out", str(out), "--changelog", str(src)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual((out / "notes.md").read_text(encoding="utf-8"), "- **Notes** for the user,\n  on two lines.\n")
            self.assertTrue((out / "post_en.md").is_file())
            self.assertFalse((out / "post_it.md").exists())
            self.assertEqual((out / "image.png").is_file(), rp.IMAGE.is_file())
            r = subprocess.run([sys.executable, str(REPO / "gen" / "release_post.py"), "0.9.9", "--out", str(out), "--changelog", str(src)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("no section 0.9.9", r.stderr)
            r = subprocess.run([sys.executable, str(REPO / "gen" / "release_post.py")], capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)

    def test_the_workflow(self):
        """The workflow of the public repository (public/overlay in the development repository, the root in the public one)."""
        wf = next((p for p in (REPO / "public" / "overlay" / ".github" / "workflows" / "release-post.yml",
                               REPO / ".github" / "workflows" / "release-post.yml") if p.is_file()), None)
        self.assertIsNotNone(wf)
        text = wf.read_text(encoding="utf-8")
        self.assertIn("types: [published]", text)
        self.assertIn("gen/release_post.py", text)
        self.assertIn("contents: read", text)                   # it posts nothing and writes nothing to the release
        self.assertNotIn("gh release upload", text)


if __name__ == "__main__":
    unittest.main()
