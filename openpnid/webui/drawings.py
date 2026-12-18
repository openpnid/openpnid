"""Drawings page of the dashboard — read-only view of the project's .drawio files.

The drawing shown is the SVG exported next to the .drawio by the draw.io desktop application
(same renderer as the editor, works offline): exported by `bfd`/`pfd` after an update, by the
"Export SVG + PDF" button, and automatically when the page finds the SVG older than the drawing.
Without an SVG the page says so and offers the .drawio file to download (0.15.101: no online viewer, nothing from the internet).
"""

from __future__ import annotations

from pathlib import Path

from .. import drawio_export as dx
from ..i18n import _


class Drawings:
    def __init__(self, db):
        self.db = db
        self.root = db.root
        self.exe = dx.find_exe(db.config)

    def folders(self) -> list[tuple[str, Path]]:
        paths = self.db.config.get("paths", {})
        out = []
        for key in ("bfd", "pfd", "pid", "ctrl"):       # ctrl: the interlock bubble diagram (0.10)
            rel = paths.get(key)
            if rel and (self.root / rel).is_dir():
                out.append((key.upper(), self.root / rel))
        return out

    def list(self) -> list[dict]:
        """[{kind, rel, name, mtime, svg: rel|None, svg_stale, pdf: rel|None}]"""
        out = []
        for kind, folder in self.folders():
            for f in sorted(folder.glob("*.drawio")):
                svg, pdf = f.with_suffix(".svg"), f.with_suffix(".pdf")
                out.append({"kind": kind, "rel": str(f.relative_to(self.root).as_posix()), "name": f.stem, "mtime": f.stat().st_mtime,
                            "svg": str(svg.relative_to(self.root).as_posix()) if svg.exists() else None,
                            "svg_stale": svg.exists() and svg.stat().st_mtime < f.stat().st_mtime,
                            "pdf": str(pdf.relative_to(self.root).as_posix()) if pdf.exists() else None,
                            "pdf_stale": pdf.exists() and pdf.stat().st_mtime < f.stat().st_mtime})
        return out

    def resolve(self, rel: str) -> Path | None:
        """Project-relative path -> absolute, only inside the project and only drawing files."""
        p = (self.root / rel).resolve()
        try:
            p.relative_to(self.root)
        except ValueError:
            return None
        if p.suffix.lower() not in (".drawio", ".svg", ".pdf", ".png") or not p.is_file():
            return None
        return p

    def export(self, rel: str) -> tuple[int, str]:
        """Run the draw.io desktop export (SVG + PDF next to the file). (exit code, output)."""
        src = self.resolve(rel)
        if src is None or src.suffix != ".drawio":
            return 1, _("not a drawing: {file}").format(file=rel)
        return dx.export(self.exe, src, formats=("svg", "pdf"), force=True)      # the button: everything again, the PDF too

    def refresh(self, rel: str) -> tuple[int, str] | None:
        """Export when the SVG is missing or older than the drawing; None when nothing was done."""
        src = self.resolve(rel)
        if src is None or src.suffix != ".drawio" or not self.exe or not dx.is_stale(src):
            return None
        return dx.export(self.exe, src)                                           # 0.13.12: the SVG of the pages that changed

    # ------------------------------------------------------------------ 0.15.33: versions of the drawings (point 24)
    def drawing_path(self, rel: str) -> Path | None:
        """A drawing of the drawing folders by its project-relative path, even when the file is missing (it has versions)."""
        p = (self.root / rel).resolve()
        if p.suffix != ".drawio" or not any(p.parent == folder.resolve() for _k, folder in self.folders()):
            return None
        return p

    def missing(self) -> list[dict]:
        """Drawings that are gone but have versions: [{kind, rel, name, versions}]."""
        from .. import drawing_history as dh
        out = []
        for kind, folder in self.folders():
            hist = folder / dh.FOLDER
            if not hist.is_dir():
                continue
            for idx in sorted(hist.glob("*.drawio.json")):
                f = folder / idx.name[:-len(".json")]
                if not f.exists():
                    v = dh.versions(f)
                    if v:
                        out.append({"kind": kind, "rel": str(f.relative_to(self.root).as_posix()), "name": f.stem, "versions": len(v)})
        return out
