"""0.15.31 (point 22 of the list) — the look of the P&ID, set in the tab Settings of the project.

    project.json › drawings › pid = {
        "scale": {"equipment": 1.0, "inline": 1.0, "instrument": 1.0, "fitting": 1.0},     a factor per kind of symbol
        "color": {"equipment": "#0369a3", "inline": "#1a1a1a", "instrument": "#18a303", "fitting": "#1a1a1a"},
        "text":  {"tag": {"size": 8, "color": "#1a1a1a"}, "name": {...}, "line": {...}, "nozzle": {...}, "bubble": {...}, "note": {...}}
    }
Only what differs from the defaults is written. The defaults: the sizes of symbols.json, the colours
: lines black (their colour stays that of the style groups of the services), equipment 15P blue, instruments 15P green.

The factor of a kind multiplies the size of every symbol of that kind (proportions kept, nozzles and texts placed in proportion); a
symbol scaled by hand in draw.io keeps its size — the factor a symbol was drawn with is written on it (p15_scale), so that a symbol
still at its automatic size follows a new factor, on its centre, and one scaled by hand is left alone. The texts keep their own size
(read in print): they do not follow the factor. The texts of an instrument take the colour of the instruments.

    look(config)                      the whole look of a project (defaults + project)
    validate(values) -> look          the values of the form checked (ValueError with a sentence)
    apply(sym, look) -> sym           symbols.json with the look in its styles (colour of the instruments, texts, bubble size)
    kind(spec) / factor(look, spec)   the kind of a symbol and its factor
    sample(look) -> xml               a small drawing for the preview of the tab Settings (a tank, a valve, an instrument, a line)
"""
from __future__ import annotations

import copy
import html
import json
import re

from . import colors

KINDS = ("equipment", "inline", "instrument", "fitting", "existing")     # the colours: by kind (0.16.57: objects and lines already on site)
# 0.15.34 (point 25 of the list): the factor of size by CATEGORY of symbol; which
# class is in which category: symbols.json › scale_categories (a class, or CLASS.variant before its class)
CATEGORIES = ("vessels", "thermal", "machines", "drives", "packages", "valves", "line_accessories", "fittings", "instruments")
OLD_KIND = {"equipment": ("vessels", "thermal", "machines", "drives", "packages"), "inline": ("valves", "line_accessories"),
            "fitting": ("fittings",), "instrument": ("instruments",)}        # the factors of 0.15.31, by kind
TEXTS = ("tag", "name", "line", "nozzle", "bubble", "note")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
DEFAULT_COLORS = {"equipment": "#0369a3", "inline": "#1a1a1a", "instrument": colors.instrument_color(), "fitting": "#1a1a1a", "existing": "#9aa0a6"}
SCALE_RANGE = (0.25, 4.0)
SIZE_RANGE = (3, 30)


def style_get(style: str, key: str) -> str | None:
    m = re.search(rf"(?:^|;){re.escape(key)}=([^;]*)", style or "")
    return m[1] if m else None


def style_set(style: str, key: str, value) -> str:
    """The style with key=value (replaced where it is, else added at the end)."""
    style = style or ""
    if re.search(rf"(?:^|;){re.escape(key)}=[^;]*", style):
        return re.sub(rf"((?:^|;){re.escape(key)}=)[^;]*", lambda m: m[1] + str(value), style)
    return style + ("" if style.endswith(";") or not style else ";") + f"{key}={value};"


def _text_styles(sym: dict) -> dict:
    """Where every text of the drawing has its style in symbols.json (the note of a sheet is written by the generator)."""
    tl = sym.get("text_layers", {})
    return {"tag": tl.get("tag", {}).get("style", ""), "name": tl.get("name", {}).get("style", ""), "line": sym.get("line_style", ""),
            "nozzle": sym.get("nozzle_style", ""), "bubble": sym.get("bubble", {}).get("style", ""),
            "note": "fontSize=9;fontColor=#a33e03;"}


def defaults() -> dict:
    sym = colors.resolve(json.loads(colors.SYMBOLS_FILE.read_text(encoding="utf-8")), DEFAULT_COLORS["instrument"])
    text = {}
    for k, st in _text_styles(sym).items():
        try:
            size = float(style_get(st, "fontSize") or 8)
        except ValueError:
            size = 8.0
        col = style_get(st, "fontColor") or "#1a1a1a"
        text[k] = {"size": int(size) if size == int(size) else size, "color": col if COLOR_RE.match(col) else "#1a1a1a"}
    return {"scale": {k: 1.0 for k in CATEGORIES}, "color": dict(DEFAULT_COLORS), "text": text}


def look(config: dict | None) -> dict:
    out = defaults()
    own = ((config or {}).get("drawings") or {}).get("pid") or {}
    for k, v in _scales(own.get("scale") or {}):
        try:
            out["scale"][k] = float(v)
        except (TypeError, ValueError):
            pass
    for k, v in (own.get("color") or {}).items():
        if k in out["color"] and COLOR_RE.match(str(v)):
            out["color"][k] = str(v)
    for k, v in (own.get("text") or {}).items():
        if k in out["text"] and isinstance(v, dict):
            if "size" in v:
                try:
                    out["text"][k]["size"] = float(v["size"])
                except (TypeError, ValueError):
                    pass
            if COLOR_RE.match(str(v.get("color") or "")):
                out["text"][k]["color"] = str(v["color"])
    return out


def _scales(scale: dict):
    """(category, value) of a 'scale' of project.json or of the form: a factor of 0.15.31 by kind (equipment, inline, instrument,
    fitting) goes to every category of its kind, a factor of a category wins over the one of its kind."""
    out = {}
    for k, v in scale.items():
        for c in OLD_KIND.get(k, ()):
            out.setdefault(c, v)
    for k, v in scale.items():
        if k in CATEGORIES:
            out[k] = v
        elif k not in OLD_KIND:
            out.setdefault(k, v)                         # unknown: validate() says it
    return list(out.items())


def validate(values: dict) -> dict:
    """The look from the values of the form (missing values: the defaults). Raises ValueError with a sentence for a person."""
    from ..i18n import _
    out = defaults()
    for k, v in _scales(values.get("scale") or {}):
        if k not in CATEGORIES:
            raise ValueError(_("unknown setting drawings.pid.scale.{key}").format(key=k))
        try:
            f = float(str(v).replace(",", "."))
        except ValueError:
            raise ValueError(_("scale of {kind}: a number, e.g. 0.8 or 1.5").format(kind=k)) from None
        if not SCALE_RANGE[0] <= f <= SCALE_RANGE[1]:
            raise ValueError(_("scale of {kind}: between {lo} and {hi}").format(kind=k, lo=SCALE_RANGE[0], hi=SCALE_RANGE[1]))
        out["scale"][k] = f
    for k, v in (values.get("color") or {}).items():
        if k not in KINDS:
            raise ValueError(_("unknown setting drawings.pid.color.{key}").format(key=k))
        if not COLOR_RE.match(str(v)):
            raise ValueError(_("colour of {kind}: #rrggbb, e.g. #0369a3").format(kind=k))
        out["color"][k] = str(v).lower()
    for k, v in (values.get("text") or {}).items():
        if k not in TEXTS or not isinstance(v, dict):
            raise ValueError(_("unknown setting drawings.pid.text.{key}").format(key=k))
        if "size" in v:
            try:
                s = float(str(v["size"]).replace(",", "."))
            except ValueError:
                raise ValueError(_("size of the texts {text}: a number of points, e.g. 8").format(text=k)) from None
            if not SIZE_RANGE[0] <= s <= SIZE_RANGE[1]:
                raise ValueError(_("size of the texts {text}: between {lo} and {hi} points").format(text=k, lo=SIZE_RANGE[0], hi=SIZE_RANGE[1]))
            out["text"][k]["size"] = int(s) if s == int(s) else s
        if "color" in v:
            if not COLOR_RE.match(str(v["color"])):
                raise ValueError(_("colour of the texts {text}: #rrggbb, e.g. #1a1a1a").format(text=k))
            out["text"][k]["color"] = str(v["color"]).lower()
    return out


def stored(lk: dict) -> dict:
    """What differs from the defaults (what project.json keeps)."""
    d = defaults()
    out = {}
    for sec in ("scale", "color"):
        diff = {k: v for k, v in lk[sec].items() if v != d[sec][k]}
        if diff:
            out[sec] = diff
    text = {}
    for k, v in lk["text"].items():
        diff = {a: b for a, b in v.items() if b != d["text"][k][a]}
        if diff:
            text[k] = diff
    if text:
        out["text"] = text
    return out


def kind(spec: dict | None, instrument: bool = False) -> str:
    if spec is None:
        return "instrument"
    if spec.get("fitting"):
        return "fitting"
    if spec.get("inline"):
        return "inline"
    return "instrument" if instrument else "equipment"


_CAT_OF: dict | None = None


def category(spec: dict | None, instrument: bool = False) -> str:
    """0.15.34: the category of a symbol for its factor of size: symbols.json › scale_categories by CLASS.variant, then by class;
    a class in no list goes by its kind (equipment: packages, in-line: line accessories, fitting: fittings)."""
    global _CAT_OF
    if spec is None or instrument:
        return "instruments"
    if _CAT_OF is None:
        raw = json.loads(colors.SYMBOLS_FILE.read_text(encoding="utf-8")).get("scale_categories") or {}
        _CAT_OF = {cls: cat for cat, lst in raw.items() if cat in CATEGORIES for cls in lst}
    cls, var = spec.get("cls"), spec.get("variant")
    for key in ((f"{cls}.{var}" if var else None), cls, spec.get("base")):
        if key and key in _CAT_OF:
            return _CAT_OF[key]
    return {"fitting": "fittings", "inline": "line_accessories"}.get(kind(spec), "packages")


def factor(lk: dict, spec: dict | None, instrument: bool = False) -> float:
    return float(lk["scale"].get(category(spec, instrument), 1.0))


def apply(sym: dict, lk: dict) -> dict:
    """symbols.json (raw, with @instrument) with the look: the colour of the instruments everywhere, the texts, the bubble size."""
    out = copy.deepcopy(sym)
    out["instrument_color"] = lk["color"]["instrument"]
    out = colors.resolve(out, lk["color"]["instrument"])
    t = lk["text"]

    def fix(style, key):
        style = style_set(style, "fontSize", t[key]["size"])
        return style_set(style, "fontColor", t[key]["color"])
    tl = out.setdefault("text_layers", {})
    for key in ("tag", "name"):
        if key in tl:
            tl[key]["style"] = fix(tl[key].get("style", ""), key)
    out["line_style"] = fix(out.get("line_style", ""), "line")
    out["nozzle_style"] = fix(out.get("nozzle_style", ""), "nozzle")
    b = out.setdefault("bubble", {})
    for key in ("style", "style_plc", "style_loop"):
        if key in b:
            b[key] = fix(b[key], "bubble")
    f = lk["scale"]["instruments"]
    if b.get("size"):
        b["size"] = [round(b["size"][0] * f, 1), round(b["size"][1] * f, 1)]
    out["note_style"] = f"fontSize={t['note']['size']};fontColor={t['note']['color']};"
    out["look"] = lk
    return out


def symbol_colour(style: str, lk: dict, spec: dict | None, instrument: bool) -> str:
    """The stroke of a symbol in the colour of its kind (an instrument keeps the colour of the instruments)."""
    if instrument:
        return style
    return style_set(style, "strokeColor", lk["color"][kind(spec)])


def sample(lk: dict) -> str:
    """A small drawing with the look: a tank with its tag and name, a manual valve on a line with its label, a temperature
    transmitter on the tank, for the preview of the tab Settings (drawn by the browser with mxGraph)."""
    from .pid_drawio import symbol_spec, symbol_style, place_nozzles
    raw = json.loads(colors.SYMBOLS_FILE.read_text(encoding="utf-8"))
    sym = apply(raw, lk)
    cells = []

    def obj(cid, style, x, y, w, h, label="", parent="1"):
        cells.append(f"<mxCell id='{cid}' value='{html.escape(label, quote=True)}' style='{html.escape(style, quote=True)}' vertex='1' parent='{parent}'>"
                      f"<mxGeometry x='{x:.1f}' y='{y:.1f}' width='{w:.1f}' height='{h:.1f}' as='geometry'/></mxCell>")

    def texts(cid, x, y, w, h, tag, name):
        dy = h + 2
        for key, text in (("tag", f"<b>{html.escape(tag)}</b>"), ("name", html.escape(name))):
            st = sym["text_layers"][key]
            from . import textsize
            tw, th = textsize.style_box(tag if key == "tag" else name, st["style"]), st.get("h", 10)     # 0.15.63: as Generate
            obj(f"{key}{cid}", st["style"], x + w / 2 - tw / 2, y + dy, tw, th, text)
            dy += th

    out_pts = {}
    x0 = 30
    for cid, cls, tag, name in (("tk", "TK", "30010TK001", "Feed tank"), ("hv", "HV", "30010HV001", "Feed valve")):
        spec = symbol_spec(sym, cls, {})
        f = factor(lk, spec)
        w, h = spec["size"][0] * f, spec["size"][1] * f
        y = 40 if cls == "TK" else (out_pts.get(("tk", "N2"), (0, 40 + h))[1] - h / 2)          # the valve on the level of the outlet of the tank
        style = symbol_colour(symbol_style(sym, spec, False), lk, spec, False)
        obj(cid, style, x0, y, w, h)
        texts(cid, x0, y, w, h, tag, name)
        comps = [{"name": "N1", "role": "inlet", "direction": "in", "description": ""}, {"name": "N2", "role": "outlet", "direction": "out", "description": ""}]
        ns = sym["nozzle_size"]
        for c, (fx, fy) in place_nozzles(sym, spec, comps):
            obj(f"{cid}{c['name']}", sym["nozzle_style"], fx * w - ns / 2, fy * h - ns / 2, ns, ns, c["name"], parent=cid)
            out_pts[(cid, c["name"])] = (x0 + fx * w, y + fy * h)
        x0 += w + 170
    a, b = out_pts.get(("tk", "N2")), out_pts.get(("hv", "N1"))
    if a and b:
        cells.append(f"<mxCell id='ln' value='0001 DN50 PROD' style='{html.escape(sym['line_style'], quote=True)}strokeColor=#000000;strokeWidth=1.5;' edge='1' parent='1' "
                     f"source='tkN2' target='hvN1'><mxGeometry relative='1' as='geometry'/></mxCell>")
    bw, bh = sym["bubble"]["size"]
    obj("tt", sym["bubble"]["style"], 40, 0, bw, bh, "TT<br>001")
    cells.append(f"<mxCell id='mt' style='{html.escape(sym.get('mount_style_instrument', ''), quote=True)}' edge='1' parent='1' source='tt' target='tk'>"
                 f"<mxGeometry relative='1' as='geometry'/></mxCell>")
    return ("<mxGraphModel><root><mxCell id='0'/><mxCell id='1' parent='0'/>" + "".join(cells) + "</root></mxGraphModel>")
