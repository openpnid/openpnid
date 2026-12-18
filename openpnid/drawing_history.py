"""Dated versions of the drawings the program rewrites, with undo and redo (0.15.33, point 24 of the list).

The layout of a drawing (positions, sizes, routes) lives only in its .drawio file: the database knows the objects, not where they
are. A user deleted the P&ID to have it generated again and every object was placed again from scratch. So, before the program
rewrites a drawing (Generate of the BFD, PFD, P&ID, interlocks), the file as it is goes into a folder next to it:

    03_schematics/pid/_history/15P-DRY-PID-001.20261206-092512.drawio.bak
    03_schematics/pid/_history/15P-DRY-PID-001.drawio.json      the list: [{file, when, by, why}] newest last

Only when the file changed since the last version; the last N are kept (project.json › drawings › history_keep, default 20).
`.bak`: the copies are not drawings of the project (no page, no Drawings tile, nothing looks for them); to open one in draw.io copy it
and drop the `.bak`.

    save(path, why, by, keep)     the file as it is, before it is rewritten -> the version written, or None (nothing to keep)
    versions(path)                the versions of a drawing, newest first: [{file, path, when, by, why, size}]
    restore(path, file, by)       a version becomes the drawing again; the drawing as it was is kept first as a version itself,
                                  so a restore is undone by restoring that one (redo)
    latest(path)                  the newest version (a drawing deleted by hand: the Generate starts from it, the layout kept)
"""
from __future__ import annotations

import json
import re
import shutil
from datetime import datetime
from pathlib import Path

from .i18n import _

FOLDER = "_history"
KEEP = 20
STAMP_RE = re.compile(r"\.(\d{8}-\d{6})(?:-(\d+))?\.drawio\.bak$")


def folder(path: Path) -> Path:
    return Path(path).parent / FOLDER


def _index(path: Path) -> Path:
    return folder(path) / (Path(path).name + ".json")


def _read(path: Path) -> list[dict]:
    try:
        data = json.loads(_index(path).read_text(encoding="utf-8"))
        return [x for x in data if isinstance(x, dict) and x.get("file")] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _write(path: Path, entries: list[dict]) -> None:
    _index(path).write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def keep_of(config: dict | None) -> int:
    """How many versions of a drawing are kept: project.json › drawings › history_keep (1…200), else 20."""
    try:
        n = int(((config or {}).get("drawings") or {}).get("history_keep") or KEEP)
    except (TypeError, ValueError):
        n = KEEP
    return max(1, min(200, n))


def versions(path: Path) -> list[dict]:
    """The versions of a drawing, newest first. A copy in the folder without a line in the list (copied by hand) is listed too."""
    path = Path(path)
    hist = folder(path)
    if not hist.is_dir():
        return []
    known = {x["file"]: x for x in _read(path)}
    out = []
    for f in hist.glob(f"{path.stem}.*{path.suffix}.bak"):
        m = STAMP_RE.search(f.name)
        if not m or f.name[:len(path.stem) + 1] != path.stem + ".":
            continue
        rec = known.get(f.name, {})
        when = rec.get("when") or datetime.strptime(m[1], "%Y%m%d-%H%M%S").isoformat(timespec="seconds")
        out.append({"file": f.name, "path": f, "when": when, "by": rec.get("by", ""), "why": rec.get("why", ""), "size": f.stat().st_size,
                    "order": (m[1], int(m[2] or 0))})
    return sorted(out, key=lambda x: x["order"], reverse=True)


def latest(path: Path) -> dict | None:
    v = versions(path)
    return v[0] if v else None


def save(path: Path, why: str = "", by: str = "", keep: int = KEEP) -> Path | None:
    """The drawing as it is goes into the history (before it is rewritten): nothing when it does not exist or is the same as the
    newest version. The oldest versions beyond `keep` are deleted."""
    path = Path(path)
    if not path.is_file():
        return None
    data = path.read_bytes()
    last = latest(path)
    if last is not None:
        try:
            if last["path"].read_bytes() == data:
                return None
        except OSError:
            pass
    hist = folder(path)
    hist.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target, k = hist / f"{path.stem}.{stamp}{path.suffix}.bak", 1
    while target.exists():                               # two versions in the same second
        target, k = hist / f"{path.stem}.{stamp}-{k}{path.suffix}.bak", k + 1
    shutil.copy2(path, target)
    entries = [x for x in _read(path) if (hist / x["file"]).exists()]
    entries.append({"file": target.name, "when": datetime.now().isoformat(timespec="seconds"), "by": by or "", "why": why or ""})
    _write(path, entries)
    for old in versions(path)[max(1, keep):]:
        try:
            old["path"].unlink()
        except OSError:
            pass
    _write(path, [x for x in _read(path) if (hist / x["file"]).exists()])
    return target


def restore(path: Path, file: str, by: str = "", keep: int = KEEP) -> dict:
    """A version becomes the drawing again. The drawing as it is is kept first (why: 'before going back to …'), so going back is
    undone by restoring that version. -> {restored, kept (the version of the drawing as it was, or None)}"""
    path = Path(path)
    v = next((x for x in versions(path) if x["file"] == file), None)
    if v is None:
        raise KeyError(_("{file}: no such version of {drawing}").format(file=file, drawing=path.name))
    data = v["path"].read_bytes()                        # first: keeping the drawing may delete the oldest version
    kept = save(path, why=_("before going back to the version of {when}").format(when=v["when"].replace("T", " ")), by=by, keep=keep)
    path.write_bytes(data)
    return {"restored": v, "kept": kept}


def before_write(db, path: Path, why: str) -> Path | None:
    """Called by the renderers right before they write a drawing: the file as it is into the history (never stops the Generate)."""
    try:
        from .project import current_user
        by = current_user()
    except Exception:                                    # noqa: BLE001 — who wrote it is a detail
        by = ""
    try:
        return save(path, why=why, by=by, keep=keep_of(getattr(db, "config", None)))
    except OSError:
        return None
