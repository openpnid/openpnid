"""Pictures of the P&ID symbols for the dashboard (0.13.23): the box 'Symbol' of a tagged item shows what each variant of
its class looks like. The pictures are drawn by draw.io itself, once per computer and per version of symbols.json: one drawing
with a page per symbol, exported in one start, kept in the data folder of the user (symbol_previews/<fingerprint>/).
draw.io installed as a snap does not see hidden folders or /tmp, so the drawing is made in a folder of the project and removed.
0.15.16: when the drawing library is in the program (webui/static/mxgraph since 0.15.18) the browser draws the pictures itself
(pid/preview.py, static/symprev.js); these pictures made by draw.io are only the fallback."""
from __future__ import annotations

import hashlib
import json
import shutil
import threading
import xml.etree.ElementTree as ET
from pathlib import Path

from .. import drawio_export
from ..db import PKG_DIR
from ..project import user_dirs

SYMBOLS = PKG_DIR / "pid" / "symbols.json"
SCALE = 2
_lock = threading.Lock()
_failed: set = set()                      # fingerprints that could not be drawn: not tried again until the dashboard restarts


def _data() -> dict:
    from .colors import resolve
    return resolve(json.loads(SYMBOLS.read_text(encoding="utf-8")))


def fingerprint() -> str:
    return hashlib.sha1(SYMBOLS.read_bytes()).hexdigest()[:12]


def cache_dir() -> Path:
    return user_dirs()[1] / "symbol_previews" / fingerprint()


def key_of(cls: str, variant: str) -> str:
    return (cls + ("." + variant if variant else "")).replace(" ", "_").replace("/", "_")


def choices(cls: str) -> list:
    """[(variant, words)] of a class that has more than one symbol: '' (the default) first; [] when there is nothing to choose."""
    classes = _data()["classes"]
    entry = classes.get(cls) or {}
    if entry.get("alias"):
        entry = classes.get(entry["alias"]) or {}
    if not entry.get("variants") or not entry.get("style"):
        return []
    return [("", str(entry.get("symbol", "")).split(".")[-1].replace("_", " "))] + [(name, name) for name in entry["variants"]]


def classes_with_choices() -> list:
    return [c for c in sorted(_data()["classes"]) if choices(c)]


def picked(cls: str, words: str) -> str:
    """The variant the words name — the same rule the P&ID uses (the first variant whose name is among the words)."""
    for name, _label in choices(cls)[1:]:
        if words and name in words:
            return name
    return ""


def _all() -> list:
    sym = _data()
    out = []
    for cls in sorted(sym["classes"]):
        entry = sym["classes"][cls]
        if entry.get("alias") or not entry.get("style") or not entry.get("variants"):
            continue
        for name, var in [("", {})] + list(entry["variants"].items()):
            spec = {"style": entry["style"], "size": entry.get("size") or [40, 40]}
            spec.update({k: v for k, v in var.items() if k in ("style", "size")})
            out.append((key_of(cls, name), sym["style_common"] + spec["style"], spec["size"]))
    return out


def drawing(path: Path) -> list:
    """Write the drawing with a page per symbol; returns the keys in page order."""
    mxfile = ET.Element("mxfile", host="openpnid")
    keys = []
    for i, (key, style, (w, h)) in enumerate(_all()):
        diag = ET.SubElement(mxfile, "diagram", id=f"s{i}", name=key)
        model = ET.SubElement(diag, "mxGraphModel", page="0", grid="0")
        root = ET.SubElement(model, "root")
        ET.SubElement(root, "mxCell", id="0")
        ET.SubElement(root, "mxCell", id="1", parent="0")
        c = ET.SubElement(root, "mxCell", id="2", vertex="1", parent="1", style=style)
        ET.SubElement(c, "mxGeometry", x="10", y="10", width=str(w * SCALE), height=str(h * SCALE), **{"as": "geometry"})
        keys.append(key)
    path.write_text(ET.tostring(mxfile, encoding="unicode"), encoding="utf-8")
    return keys


def build(exe: str | None, root: Path) -> bool:
    """Draw every picture into the cache. False when draw.io is not there or did not make them."""
    out = cache_dir()
    work = root / "_openpnid-symbols"
    try:
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        d = work / "symbols.drawio"
        keys = drawing(d)
        code, _msg = drawio_export.export(exe, d, formats=("svg",), force=True)
        if code != 0:
            return False
        out.mkdir(parents=True, exist_ok=True)
        done = 0
        for i, key in enumerate(keys):
            src = work / ("symbols.svg" if i == 0 else f"symbols.p{i + 1}.svg")
            if src.is_file():
                shutil.copyfile(src, out / f"{key}.svg")
                done += 1
        return done > 0
    except OSError:
        return False
    finally:
        shutil.rmtree(work, ignore_errors=True)


def picture(key: str, exe: str | None, root: Path) -> Path | None:
    """The file of a picture; the first call on a computer draws them all (a few seconds)."""
    fp = fingerprint()
    f = cache_dir() / f"{key}.svg"
    if f.is_file():
        return f
    with _lock:
        if f.is_file():
            return f
        if fp in _failed or not exe:
            return None
        if not build(exe, root):
            _failed.add(fp)
            return None
    return f if f.is_file() else None
