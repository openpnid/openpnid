"""The kit of a release: its notes and a draft of the post, from the public CHANGELOG.md (point 51 of the list, 0.16.11; English only since 0.16.13).

The CHANGELOG of the public repository has one section per version, newest first, written for the user (in the development
repository it is public/overlay/CHANGELOG.md, made by gen/make_release_notes.py). For a version V this script writes, in DIR:

    notes.md     the section of V: the body of the GitHub release
    post_en.md   a draft of the post for the minor version of V (0.16 for 0.16.x): what is new in every version of the series
    image.png    the picture of the post: docs/img/pid.png (the example project 15P-DRY), when it is there

    python3 gen/release_post.py V --out DIR [--changelog FILE]      (FILE: default CHANGELOG.md of this tree)

Nothing is published: the workflow `release-post` of the public repository runs this when a release is published and keeps the
kit as an artifact of its run; a person reads it again and publishes the post. Standard library only.
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
IMAGE = REPO / "docs" / "img" / "pid.png"
HEAD_RE = re.compile(r"^## +v?(\d+(?:\.\d+)+)\b[^\n]*$", re.M)
LINKS = "https://github.com/openpnid/openpnid/releases — https://openpnid.org"


def entries(text: str, heads_too: bool = False) -> list:
    """[(version, body)] newest first, as written; heads_too: [(version, body, heading line)]."""
    heads = list(HEAD_RE.finditer(text))
    out = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        body = text[m.end():end].strip("\n")
        out.append((m[1], body, m[0].rstrip()) if heads_too else (m[1], body))
    return out


def _key(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v))


def release_notes(public: str, version: str, since: str | None = None) -> str | None:
    """The section of `version` (None: the CHANGELOG has none). since (0.17.6): the version of the release before — then every version
    after it up to `version`, newest first, each under its own heading (a release that comes after several private versions)."""
    every = dict(entries(public))
    if version not in every:
        return None
    if not since:
        return every[version]
    picked = [(v, b) for v, b in entries(public) if _key(since) < _key(v) <= _key(version)]
    if len(picked) <= 1:
        return every[version]
    return "\n\n".join(f"### {v}\n\n{b.strip()}" for v, b in picked)


def series(public: str, version: str) -> tuple[str, str]:
    """(minor, the notes of every version of the minor series of `version`, newest first)."""
    minor = ".".join(version.split(".")[:2])
    items = [body.strip() for v, body in entries(public) if v.startswith(minor + ".") or v == minor]
    return minor, "\n".join(items)


def post_draft(public: str, version: str) -> str:
    """A draft of the post for the minor version of `version`, in English."""
    minor, bullets = series(public, version)
    return (f"# OpenPnID {minor} — draft of the post (to read again before publishing)\n\n"
            f"OpenPnID {version} is out: free, open-source P&IDs, lists and datasheets from one model of the plant.\n\n"
            f"What is new in {minor}:\n\n{bullets}\n\n"
            f"Download and notes: {LINKS}\n\n"
            "Image: image.png (the example project 15P-DRY). No data of clients, no other project.\n")


def write_kit(public: str, version: str, out: Path, image: Path = IMAGE, since: str | None = None) -> list[str]:
    """Writes the kit of `version` in `out`; the names of the files written. ValueError: no section of that version."""
    notes = release_notes(public, version, since)
    if notes is None:
        raise ValueError(f"no section {version} in the CHANGELOG")
    out.mkdir(parents=True, exist_ok=True)
    (out / "notes.md").write_text(notes + "\n", encoding="utf-8")
    (out / "post_en.md").write_text(post_draft(public, version), encoding="utf-8")
    names = ["notes.md", "post_en.md"]
    if image.exists():
        shutil.copy2(image, out / "image.png")
        names.append("image.png")
    return names


def main(argv: list[str]) -> int:
    args = list(argv)
    if not args or args[0].startswith("-") or "--out" not in args:
        print("usage: python3 gen/release_post.py V --out DIR [--changelog FILE]", file=sys.stderr)
        return 2
    version = args[0].lstrip("vV")
    out = Path(args[args.index("--out") + 1])
    src = Path(args[args.index("--changelog") + 1]) if "--changelog" in args else REPO / "CHANGELOG.md"
    try:
        names = write_kit(src.read_text(encoding="utf-8"), version, out)
    except (OSError, ValueError) as e:
        print(f"{src}: {e}", file=sys.stderr)
        return 1
    print(f"Written in {out}: " + ", ".join(names))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
