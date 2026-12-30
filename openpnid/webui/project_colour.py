"""0.16.63 (issue #32): a colour for each project, to see at once in which project a page of the dashboard is — the header bar in a strong
tone, the page in a light tint of it, a dot of it on the Projects page and in the icon of the browser tab. Colour is never the only sign:
name, code and folder stay in the header.

project.json › project.colour = a key of PALETTE chosen in the Settings ("auto" or nothing: automatic); project.colour_auto = the
colour the program gave (kept, so it does not change when other projects are opened or closed). Automatic: a project keeps today's
look (blue) until another registered project would look the same — then the newer one (a fork always, before its source) takes the
first colour of the palette that no other registered project has. A fork does not inherit the colour of its source."""

from __future__ import annotations

import json
from pathlib import Path

from ..i18n import _

# key: (header, page tint) — white text on the header and dark text on the tint, both at least 4.5:1; no red, orange or green (they
# mean error, warning, OK) and tints light enough for the grey of the fields the program fills
PALETTE = {
    "blue": ("#0369a3", "#ffffff"),
    "teal": ("#0f766e", "#f0f9f8"),
    "purple": ("#6d28d9", "#f7f3fe"),
    "brown": ("#8a4b0f", "#fbf6f0"),
    "slate": ("#334155", "#f3f5f8"),
    "magenta": ("#a21caf", "#fcf3fd"),
    "navy": ("#1e3a8a", "#f2f5fc"),
    "plum": ("#7e2a5c", "#fbf3f7"),
}
DEFAULT = "blue"


def names() -> dict:
    return {"blue": _("blue (as before)"), "teal": _("teal"), "purple": _("purple"), "brown": _("brown"), "slate": _("slate"),
            "magenta": _("magenta"), "navy": _("navy"), "plum": _("plum")}


def _luminance(hexc: str) -> float:
    def ch(v):
        v = v / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def of_config(config: dict) -> str:
    """The colour key of a project: chosen, else given by the program, else the default."""
    p = (config or {}).get("project") or {}
    for k in (p.get("colour"), p.get("colour_auto")):
        if k in PALETTE:
            return k
    return DEFAULT


def _read(root: Path) -> dict:
    try:
        return json.loads((Path(root) / "project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ensure(root: Path) -> str:
    """The colour of the project at `root`, given now if it needs one (another registered project looks the same and this one is the
    newer, or it is a fork of it); written into project.json then. Never fails: a colour is a convenience."""
    from .. import project as prj
    root = Path(root).resolve()
    cfg = _read(root)
    p = cfg.get("project") or {}
    if p.get("colour") in PALETTE or p.get("colour_auto") in PALETTE:
        return of_config(cfg)
    others = {}
    try:
        for key, info in prj.registry().items():
            path = Path(str(info.get("path") or ""))
            if path.resolve() == root or not (path / "project.json").exists():
                continue
            ocfg = _read(path)
            others[str(path.resolve())] = (of_config(ocfg), str((ocfg.get("project") or {}).get("created") or ""), str(path.resolve()))
    except OSError:
        return DEFAULT
    src = str(Path(str((p.get("copied_from") or {}).get("path") or "")).resolve()) if (p.get("copied_from") or {}).get("path") else ""
    same = [o for o in others.values() if o[0] == DEFAULT]
    fork_of_same = src and src in others and others[src][0] == DEFAULT
    mine = str(p.get("created") or "")
    newer = bool(same) and all(mine > o[1] or (mine == o[1] and str(root) > o[2]) for o in same)
    if not (fork_of_same or newer):
        return DEFAULT
    used = {o[0] for o in others.values()}
    key = next((k for k in PALETTE if k not in used and k != DEFAULT), None) or next(k for k in PALETTE if k != DEFAULT)
    try:
        cfg.setdefault("project", {})["colour_auto"] = key
        (root / "project.json").write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError:
        return DEFAULT
    return key


def style(key: str) -> str:
    """The CSS of a page of the project: the header and the page in its colour (nothing for the default: the look of before)."""
    if key not in PALETTE or key == DEFAULT:
        return ""
    head, tint = PALETTE[key]
    css = f"<style>header,header.p15h{{background:{head}}}body{{background:{tint}}}</style>"      # i18n: skip
    return css


def favicon(key: str) -> str:
    head = PALETTE.get(key, PALETTE[DEFAULT])[0].replace("#", "%23")
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'><rect width='16' height='16' rx='3' fill='{head}'/>"
           "<path d='M3 11h10M5 5h6' stroke='white' stroke-width='2'/></svg>")
    link = f"<link rel='icon' href=\"data:image/svg+xml,{svg}\">"      # i18n: skip
    return link


def dot(key: str) -> str:
    head = PALETTE.get(key, PALETTE[DEFAULT])[0]
    span = (f"<span class='pdot' title='{names().get(key, key)}' style='display:inline-block;width:.8em;height:.8em;border-radius:50%;"      # i18n: skip
            f"background:{head};margin-right:.35em;vertical-align:baseline'></span>")
    return span
