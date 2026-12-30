"""Export of .drawio files to SVG / PDF through the draw.io desktop application (`drawio --export`),
the same program the drawings are edited with. Used by the `bfd`/`pfd` commands after updating a
drawing and by the dashboard (Drawings page: on demand, and automatically when the SVG is older
than the drawing). Executable: 'drawio' of this computer (Settings, the user's config.json), else toolchain.drawio in
project.json (older projects), else `drawio` on the PATH.

0.13.12 — the export was all the time a Generate took: draw.io (an Electron application, seconds to start) was started once
per page for the SVG and once more for the PDF. Now:
  * every exported SVG carries the fingerprint of its page (a comment at its end): a page that did not change is not exported again;
  * the pages to export are written as one-page files in a temporary folder and draw.io is started ONCE on the folder;
    what it does not give back that way is exported page by page as before (an older draw.io, a refusal);
  * the PDF is made on request only (`--pdf`, the button of the Drawings page): one more start, all pages.
"""

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from .i18n import N_, _

FORMATS = ("svg", "pdf")

def is_off() -> bool:
    """0.16.39 (issue #9, I-057): the export switched off on this computer — drawio_export: off (Settings › This computer). The .drawio
    files are still written; draw.io is never started, so no SVG and no PDF."""
    from .project import user_config
    return str(user_config().get("drawio_export") or "on").lower() == "off"


def find_exe(config: dict) -> str | None:
    """The draw.io given in the Settings (this computer) or in project.json, else the one found on the computer — not looked for when
    OPENPNID_DRAWIO_FIND=0 (0.16.39, issue #9: the test suite sets it, so that a draw.io installed on the computer is never started by
    a test unless OPENPNID_TEST_DRAWIO=1; a draw.io given by path, a fake one of a test, is still used)."""
    if is_off():
        return None
    from .project import user_config
    cfg = user_config().get("drawio") or config.get("toolchain", {}).get("drawio")      # 0.14.3: this computer (Settings) first
    if cfg:
        p = Path(cfg).expanduser()
        return str(p) if p.exists() else None
    if os.environ.get("OPENPNID_DRAWIO_FIND", "1").strip() == "0":
        return None
    for name in ("drawio", "draw.io", "drawio-desktop"):
        found = shutil.which(name)
        if found:
            return found
    import os as _os
    cands = [Path("/opt/drawio/drawio"), Path("/usr/bin/drawio"), Path("/snap/bin/drawio"),           # Linux: .deb, snap
             Path("/Applications/draw.io.app/Contents/MacOS/draw.io")]                               # macOS (0.12.0)
    for base in (_os.environ.get("ProgramFiles"), _os.environ.get("ProgramFiles(x86)"), _os.environ.get("LOCALAPPDATA") and
                 str(Path(_os.environ["LOCALAPPDATA"]) / "Programs")):                              # Windows (0.12.0)
        if base:
            cands.append(Path(base) / "draw.io" / "draw.io.exe")
    for p in cands:
        if p.exists():
            return str(p)
    return None


NOT_FOUND = N_("draw.io desktop executable not found: install draw.io desktop (Linux .deb / snap / AppImage, Windows installer, "
               "macOS app) or set toolchain.drawio in project.json to its path")       # marked here, translated at use with _(NOT_FOUND)
OFF = N_("export of the drawings switched off on this computer (Settings › This computer): the drawings are written, no SVG nor PDF")


def not_found_text() -> str:
    """Why there is no executable: switched off, or not found (0.16.39)."""
    return _(OFF) if is_off() else _(NOT_FOUND)


def snap_cannot_see(exe: str, drawing: Path) -> bool:
    """A draw.io installed as a snap has a /tmp of its own and does not read hidden folders: a drawing there is 'not found' for it."""
    try:
        real = str(Path(exe).resolve())
    except OSError:
        real = exe
    if not (str(exe).startswith("/snap/") or real.startswith("/snap/") or real == "/usr/bin/snap"):
        return False
    path = Path(drawing).absolute()
    return str(path).startswith("/tmp/") or any(x.startswith(".") for x in path.parts[1:-1])


def is_stale(drawing: Path, fmt: str = "svg") -> bool:
    out = drawing.with_suffix("." + fmt)
    return not out.exists() or out.stat().st_mtime < drawing.stat().st_mtime


def page_count(drawing: Path) -> int:
    try:
        return max(1, drawing.read_text(encoding="utf-8").count("<diagram "))
    except OSError:
        return 1


def page_svg(drawing: Path, index: int) -> Path:
    """SVG file of page `index` (0-based): <stem>.svg for the first page, <stem>.p2.svg, <stem>.p3.svg… for the others."""
    return drawing.with_suffix(".svg") if index == 0 else drawing.with_suffix(f".p{index + 1}.svg")


STAMP_RE = re.compile(r"<!-- openpnid-page:([0-9a-f]{16,64}) -->\s*$")
NOISE = ("Gtk-Message", "Gtk-WARNING", "Fontconfig", "libva", "MESA")                    # Electron / GTK chatter on stderr
NOISE_IN = ("ERROR:gpu/", "Persistent cache error", "ERROR:dbus/", "ERROR:viz_main_impl")


class Exporter:
    """The export of one drawing. pages(): the <diagram> elements with their fingerprints; run(): SVG of the pages that
    changed (one start of draw.io for all of them), PDF when asked."""

    def __init__(self, exe: str, drawing: Path, force: bool = False):
        self.exe, self.drawing, self.force = exe, drawing, force
        self.out: list[str] = []
        self.code = 0
        self.starts = 0                       # how many times draw.io was started
        try:
            self.root = ET.parse(drawing).getroot()
            self.diagrams = list(self.root.iter("diagram"))
        except (ET.ParseError, OSError):
            self.root, self.diagrams = None, []
        self.count = max(1, len(self.diagrams))

    # ------------------------------------------------------------ fingerprints
    def fingerprint(self, index: int) -> str:
        if not self.diagrams:                                    # not parsable: the whole file
            return hashlib.sha256(self.drawing.read_bytes()).hexdigest()[:32]
        data = re.sub(rb'(\d)\.0(?=")', rb"\1", ET.tostring(self.diagrams[index], encoding="utf-8"))     # x="80.0" is x="80": the same picture
        return hashlib.sha256(data).hexdigest()[:32]

    @staticmethod
    def stamp_of(svg: Path) -> str | None:
        try:
            with open(svg, "rb") as f:
                f.seek(0, os.SEEK_END)
                f.seek(max(0, f.tell() - 120))
                m = STAMP_RE.search(f.read().decode("utf-8", "replace"))
            return m[1] if m else None
        except OSError:
            return None

    def stamp(self, svg: Path, fp: str) -> None:
        with open(svg, "a", encoding="utf-8") as f:
            f.write(f"\n<!-- openpnid-page:{fp} -->\n")

    def stale_pages(self) -> list[int]:
        """Pages whose SVG is missing or was exported from another content; the others are touched (they are up to date)."""
        todo = []
        for i in range(self.count):
            svg = page_svg(self.drawing, i)
            if self.force or not svg.exists() or self.stamp_of(svg) != self.fingerprint(i):
                todo.append(i)
            else:
                try:
                    os.utime(svg)                                # newer than the drawing again: nothing asks for it any more
                except OSError:
                    pass
        return todo

    # ------------------------------------------------------------ draw.io
    def _call(self, args: list[str], timeout: float) -> tuple[int, str]:
        argv = [self.exe, *args]
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            argv.insert(1, "--no-sandbox")       # Electron refuses to run as root otherwise
        self.starts += 1
        r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=dict(os.environ))
        lines = [l for l in ((r.stdout or "") + (r.stderr or "")).splitlines()
                 if l.strip() and not l.lstrip().startswith(NOISE) and not any(n in l for n in NOISE_IN)]
        text = "\n".join(lines).strip()
        if (r.returncode != 0 or "not found" in text.lower()) and snap_cannot_see(self.exe, self.drawing):
            text += ("\n" if text else "") + _("draw.io is installed as a snap here: a snap does not see {folder} (nor /tmp, nor hidden folders) — keep the "
                                               "project in a normal folder of your home, or install draw.io as .deb or AppImage").format(folder=self.drawing.parent)
        return r.returncode, text

    def _workdir(self):
        """A temporary folder NEXT TO THE DRAWING: a draw.io installed as a snap or a flatpak has a /tmp of its own and does not
        see the system one ('input file/directory not found'), while it reads and writes the folder of the drawing. Falls back
        to the system folder when that one cannot be written."""
        try:
            return tempfile.TemporaryDirectory(dir=self.drawing.parent, prefix="_openpnid-export-")
        except OSError:
            return tempfile.TemporaryDirectory(prefix="openpnid-export-")

    def _page_file(self, folder: Path, index: int) -> Path:
        """Page `index` as a drawing of its own. No page number is passed to draw.io (its numbering changed with v27.0.2)."""
        one = ET.Element("mxfile", dict(self.root.attrib))
        one.append(self.diagrams[index])
        f = folder / f"p{index + 1:04d}.drawio"
        ET.ElementTree(one).write(f, encoding="utf-8", xml_declaration=False)
        return f

    def _one(self, fmt: str, target: Path, page: int | None) -> tuple[int, str]:
        """One start for one output: a page as SVG, or the whole drawing as PDF."""
        if page is not None and len(self.diagrams) > 1:
            with self._workdir() as tmp:
                return self._call(["--export", "--format", fmt, "--output", str(target), str(self._page_file(Path(tmp), page))], 120)
        extra = ["--all-pages"] if (fmt == "pdf" and self.count > 1) else []
        return self._call(["--export", "--format", fmt, *extra, "--output", str(target), str(self.drawing)], 120)

    def _batch(self, pages: list[int]) -> set[int]:
        """One start of draw.io on a folder of one-page files. Returns the pages it gave back."""
        done = set()
        if len(pages) < 2 or not self.diagrams:
            return done
        t0 = time.time()
        with self._workdir() as tmp:
            tmp = Path(tmp)
            for i in pages:
                self._page_file(tmp, i)
            try:
                rc, msg = self._call(["--export", "--format", "svg", str(tmp)], 120 + 20 * len(pages))
            except subprocess.TimeoutExpired:
                rc, msg = 1, _("Timeout exporting {format}").format(format="svg")
            for i in pages:
                got = tmp / f"p{i + 1:04d}.svg"
                if got.is_file() and got.stat().st_size > 0:
                    target = page_svg(self.drawing, i)
                    shutil.copyfile(got, target)
                    self.stamp(target, self.fingerprint(i))
                    done.add(i)
        if done:
            self.out.append(_("{file}: {n} page(s) -> svg in one start of draw.io: ok ({seconds:.1f} s)")
                            .format(file=self.drawing.name, n=len(done), seconds=time.time() - t0))
        elif msg:
            self.out.append(_("export of the pages in one start not available ({reason}): page by page").format(reason=msg.splitlines()[-1][:160]))
        return done

    def svg(self) -> None:
        todo = self.stale_pages()
        fresh = self.count - len(todo)
        if fresh:
            self.out.append(_("{file}: {n} page(s) unchanged, not exported again").format(file=self.drawing.name, n=fresh))
        done = self._batch(todo)
        for i in todo:
            if i in done:
                continue
            target, t0 = page_svg(self.drawing, i), time.time()
            rc, msg = self._one("svg", target, i)
            if rc == 0 and target.exists():
                self.stamp(target, self.fingerprint(i))
            self._line(target, rc, msg, t0)
        for old in self.drawing.parent.glob(self.drawing.stem + ".p*.svg"):        # pages the drawing no longer has
            m = re.fullmatch(re.escape(self.drawing.stem) + r"\.p(\d+)\.svg", old.name)
            if m and int(m[1]) > self.count:
                try:
                    old.unlink()
                except OSError:
                    pass

    def pdf(self) -> None:
        target, t0 = self.drawing.with_suffix(".pdf"), time.time()
        text = self.drawing.read_text(encoding="utf-8", errors="replace")
        if "ai_notes" in text or "AI:" in text:          # 0.17.2 (issue #43): the notes for the AI do not go to the client
            from .pid.notes import hide_for_print
            with self._workdir() as tmp:
                tree = ET.parse(self.drawing)
                hide_for_print(tree)
                copy_ = Path(tmp) / self.drawing.name
                tree.write(copy_, encoding="utf-8", xml_declaration=False)
                extra = ["--all-pages"] if self.count > 1 else []
                rc, msg = self._call(["--export", "--format", "pdf", *extra, "--output", str(target), str(copy_)], 120)
        else:
            rc, msg = self._one("pdf", target, None)
        self._line(target, rc, msg, t0)

    def _line(self, target: Path, rc: int, msg: str, t0: float) -> None:
        self.code = self.code or rc
        status = _("ok") if rc == 0 else _("FAILED")
        self.out.append(_("{file} -> {format}: {status} ({seconds:.1f} s)").format(file=self.drawing.name, format=target.name, status=status, seconds=time.time() - t0)
                        + (f"\n{msg}" if msg else ""))


def pdf_is_stale(drawing: Path) -> bool:
    pdf = drawing.with_suffix(".pdf")
    return pdf.exists() and pdf.stat().st_mtime < drawing.stat().st_mtime


def export(exe: str | None, drawing: Path, formats=("svg",), force: bool = False) -> tuple[int, str]:
    """Write <drawing>.svg (and .pdf when asked) next to the file. Returns (exit code, output).
    A multi-page drawing gives one SVG per page (<stem>.svg, <stem>.p2.svg…) and one PDF with every page. 0.13.12: only the
    pages that changed are exported, in one start of draw.io; force exports them all; the PDF only when 'pdf' is in formats."""
    if not exe:
        return 1, not_found_text()
    if drawing.suffix != ".drawio" or not drawing.is_file():
        return 1, _("not a drawing: {file}").format(file=drawing)
    ex = Exporter(exe, drawing, force)
    try:
        if "svg" in formats:
            ex.svg()
        if "pdf" in formats:
            ex.pdf()
    except subprocess.TimeoutExpired:
        return 1, "\n".join(ex.out) + "\n" + _("Timeout exporting {format}").format(format="/".join(formats))
    if not ex.out:
        ex.out.append(_("{file}: nothing to export").format(file=drawing.name))
    return ex.code, "\n".join(ex.out)
