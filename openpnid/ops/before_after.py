"""0.17.2 (issue #42, decided on 30/12: on request) — Before / after of a waiting proposal or request: on a copy of the
project made for it (the project does not change), Generate, the proposal carried out, Generate again; the pages of the P&ID that
change are drawn before and after, the new symbols in green, the removed ones as a red dashed box where they were, the moved ones
with a grey dashed box at their old place. When it cannot be made the reason is said, and the proposal can be approved as always."""

from __future__ import annotations

import copy
import json
import re
import shutil
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from ..i18n import _

OUT_DIR = Path(tempfile.gettempdir()) / "openpnid-sheet-images"
NEW, GONE, MOVED = "#1a9e3a", "#c62828", "#8a8a8a"
MAX_PAGES = 4


def _copy_project(root: Path, tmp: Path) -> Path:
    """The project into tmp/project with its database in tmp (nothing of this computer's registry or data folder is touched)."""
    from .. import project as prj
    from ..project_copy import _copy_db, _ignore
    cfg = json.loads((root / prj.PROJECT_FILE).read_text(encoding="utf-8"))
    dest = tmp / "project"
    base = _ignore(root, cfg)
    shutil.copytree(root, dest, ignore=lambda folder, names: set(base(folder, names)) | {n for n in names if n in ("_history", "sessions")},
                    symlinks=True)
    cfg2 = copy.deepcopy(cfg)
    cfg2.setdefault("toolchain", {})["db"] = str(tmp / "preview.db")
    (dest / prj.PROJECT_FILE).write_text(json.dumps(cfg2, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if not _copy_db(prj.db_file(root, cfg), tmp / "preview.db"):
        raise RuntimeError(_("the project has no database on this computer yet: Load it first"))
    return dest


def _pages(path: Path) -> dict:
    """{page id: root} of a drawing (geometry of the page)."""
    from ..pid.pid_drawio import diagram_root
    out = {}
    for d in ET.parse(path).getroot().iter("diagram"):
        r = diagram_root(d)
        if r is not None:
            out[str(d.get("id") or "")] = r
    return out


def _symbols(root) -> dict:
    from ..pid.placed import SYMBOL_PREFIXES
    from .sheet_image import geometry
    return {k: r for k, r in geometry(root)["objects"].items() if k.startswith(SYMBOL_PREFIXES)}


def _box(root, cid: str, r, colour: str) -> None:
    layer = next((c.get("id") for c in root if c.get("parent") == "0"), "1")
    c = ET.SubElement(root, "mxCell", id=cid, value="", vertex="1", parent=layer,
                      style=f"rounded=0;fillColor=none;dashed=1;strokeWidth=2;strokeColor={colour};")
    ET.SubElement(c, "mxGeometry", x=f"{r[0] - 3:.1f}", y=f"{r[1] - 3:.1f}", width=f"{r[2] + 6:.1f}", height=f"{r[3] + 6:.1f}", **{"as": "geometry"})


def _draw(root, out: Path) -> None:
    from .sheet_image import MAX_SIDE, _model_xml, geometry, render
    geo = geometry(root)
    xe = [r[0] + r[2] for r in geo["all"].values()] + [1.0]
    ye = [r[1] + r[3] for r in geo["all"].values()] + [1.0]
    big = max(max(xe), max(ye))
    layer = next((c.get("id") for c in root if c.get("parent") == "0"), None)
    if layer:
        m = ET.SubElement(root, "mxCell", id="p15-sheet-image-origin", value="", style="fillColor=none;strokeColor=none;", vertex="1", parent=layer)
        ET.SubElement(m, "mxGeometry", x="0", y="0", width="1", height="1", **{"as": "geometry"})
    render(_model_xml(root), out, min(1.0, MAX_SIDE / big) if big > MAX_SIDE else 1.0, None)


def make(root, request: dict) -> dict:
    """{pages: [{sheet, before, after, new, removed, moved}], error?} for a waiting request or proposal."""
    from . import run as ops_run
    root = Path(root).resolve()
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return {"pages": [], "error": _("no picture: Playwright with Chromium is not installed on this computer (pip install playwright, then "
                                         "playwright install chromium)")}
    tmp = Path(tempfile.mkdtemp(prefix="openpnid-before-after-"))
    try:
        try:
            copy_root = _copy_project(root, tmp)
        except (OSError, RuntimeError, ValueError) as e:
            return {"pages": [], "error": _("the copy of the project could not be made: {error}").format(error=e)}
        r = ops_run(copy_root, "generate", {"what": "pid"}, actor="before-after", journal=False)
        if not r.get("ok"):
            return {"pages": [], "error": _("Generate does not run on the copy: {error}").format(error=(r.get("error") or {}).get("message") or "?")}
        from .sheet_image import drawings
        files = drawings(copy_root, json.loads((copy_root / "project.json").read_text(encoding="utf-8")))
        drawing = files[0] if files else None
        if drawing is None:
            return {"pages": [], "error": _("the copy has no P&ID after Generate")}
        before = _pages(drawing)
        actor = str(request.get("actor") or "ai:assistant")
        r = ops_run(copy_root, request["op"], request.get("params") or {}, actor=actor, approved_by="before-after", journal=False)
        if not r.get("ok"):
            return {"pages": [], "error": _("on the copy it cannot be carried out: {error}").format(error=(r.get("error") or {}).get("message") or "?")}
        r = ops_run(copy_root, "generate", {"what": "pid"}, actor="before-after", journal=False)
        if not r.get("ok"):
            return {"pages": [], "error": _("Generate after it does not run on the copy: {error}").format(error=(r.get("error") or {}).get("message") or "?")}
        after = _pages(drawing)
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        pages = []
        for pid in [p for p in after if p in before] + [p for p in after if p not in before]:
            a, b = _symbols(after[pid]), _symbols(before.get(pid)) if pid in before else {}
            new = sorted(k for k in a if k not in b)
            gone = sorted(k for k in b if k not in a)
            moved = sorted(k for k in a if k in b and (abs(a[k][0] - b[k][0]) > 0.5 or abs(a[k][1] - b[k][1]) > 0.5))
            if not (new or gone or moved):
                continue
            safe = re.sub(r"[^A-Za-z0-9_-]+", "_", f"{request.get('id')}_{pid}")
            out_b, out_a = OUT_DIR / f"{stamp}_before_{safe}.png", OUT_DIR / f"{stamp}_after_{safe}.png"
            ra = after[pid]
            for k in new:                                  # new: green outline
                el = next((e for e in ra if e.get("id") == k), None)
                c = el.find("mxCell") if el is not None and el.tag == "object" else el
                if c is not None:
                    c.set("style", (c.get("style") or "") + f"strokeColor={NEW};strokeWidth=3;")
                _box(ra, f"p15-ba-new-{k}", a[k], NEW)
            for k in gone:
                _box(ra, f"p15-ba-gone-{k}", b[k], GONE)
            for k in moved:
                _box(ra, f"p15-ba-moved-{k}", b[k], MOVED)
            try:
                if pid in before:
                    _draw(before[pid], out_b)
                _draw(ra, out_a)
            except Exception as e:  # noqa: BLE001 — Chromium missing or not starting
                return {"pages": [], "error": _("no picture: the browser could not draw it ({error}) — playwright install chromium").format(error=str(e).splitlines()[0][:200])}
            pages.append({"sheet": pid, "before": out_b.as_posix() if pid in before else None, "after": out_a.as_posix(),
                          "new": [k.split(":", 1)[-1] for k in new], "removed": [k.split(":", 1)[-1] for k in gone], "moved": [k.split(":", 1)[-1] for k in moved]})
            if len(pages) >= MAX_PAGES:
                break
        return {"pages": pages}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
