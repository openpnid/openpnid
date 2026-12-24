"""0.15.130 (point 82 of the list): the proposal of a new class — everything a class of the catalog carries, asked in one place, so
that putting it in the standard catalog is almost mechanical for the maintainers.

A class of OpenPnID is not only a code: it comes with its attributes, its nozzles and components, a symbol drawn from the standards with
the places of its nozzles, its datasheet, its DEXPI class, design rules, texts to translate. A plugin never adds one (help *Plugins*);
a user who needs one fills this proposal — on the page *Propose a new class* of the dashboard, or with the operation `class_propose`
of an assistant — and attaches the file to an issue of the repository (template *New class*). Before that the page and the operation
show the classes of the catalog closest to it: often a type or variant of one of them, or the client tag, is enough.

The file (JSON, `openpnid_class_proposal: 1`) is written in the project folder, 00_management/class_proposals/<name>.json, never over
another one. The code is always decided by the maintainers (a code proposed is only a wish). `gen/class_proposal.py` turns a file into
draft rows of the catalogs and a draft stencil, reviewed before they enter.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

from . import __version__
from .i18n import _

FORMAT = 1
FOLDER = "00_management/class_proposals"
KINDS = ("equipment", "instrument", "valve or fitting")
PLACEMENTS = ("standalone", "in a line", "mounted on an equipment", "on a tap of a line")
DIRECTIONS = ("in", "out", "in/out", "none")
STANDARDS = ("ISO 10628-2", "ISO 14617", "ISA 5.1", "EN ISO 10628-1", "other")
CODE_RE = re.compile(r"^[A-Z]{2,4}$")
PKG = Path(__file__).resolve().parent

# The sections of the proposal, in the order of the page: key, title, what to write (shown under the title, read by an AI too).
SECTIONS = (
    ("identity", "What it is", "The name of the apparatus as an engineer of your field says it, one or two sentences of what it does, "
                               "whether it is an equipment, an instrument or a valve/fitting, and where it sits: on its own, in a line, mounted on an "
                               "equipment or on a tap of a line."),
    ("sector", "Your field", "The field you work in (water treatment, pharmaceutical, oil & gas, fine chemicals, food…) and the standards "
                             "your field uses for this apparatus: they decide the symbol and the datasheet."),
    ("why", "Why not a class there is", "The page shows the classes closest to yours. Say why none of them fits — often a type or a variant of "
                                        "one of them (a value of its attribute type), or your own name on an existing class (the client tag), is enough."),
    ("attributes", "Attributes", "The data the engineer fills in for it: one per line, key, unit, the choices if it has a list of values, "
                                 "whether it is required, a default; mark the safety values (set pressures, trips)."),
    ("nozzles", "Nozzles and components", "Its connections: one per line, the role (inlet, outlet, vent, drain, heating_in…), in or out, how many; "
                                          "and the components it carries (a motor, an agitator, a jacket)."),
    ("symbol", "Symbol", "The standard and figure the symbol comes from, its size (width × height), where each nozzle sits on it; a sketch or "
                         "a .drawio file attached to the issue helps."),
    ("datasheet", "Datasheet", "The fields of its datasheet in the order a supplier expects them; a typical datasheet of a supplier attached "
                               "to the issue (PDF, photo) helps more than a long list."),
    ("more", "DEXPI, rules, example", "The DEXPI class if you know it, design rules a reviewer should check on it, and an example of use: "
                                      "the plant, the stream, what it is connected to."),
)


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii").lower()


WORD_RE = re.compile(r"[a-z]{3,}")
STOP = {"the", "and", "for", "with", "from", "any", "type", "that", "this", "local", "into", "one", "its", "are", "not", "or"}


def words(text: str) -> set[str]:
    out = set()
    for w in WORD_RE.findall(_norm(text)):
        if w in STOP:
            continue
        out.add(w[:-1] if w.endswith("s") and not w.endswith(("ss", "us", "is")) and len(w) > 4 else w)      # pumps -> pump
    return out


def catalog() -> dict:
    """{code: {name, kind, family, dexpi, types}} of the classes there are (equipment, instruments, fittings)."""
    eq = json.loads((PKG / "equipment_catalog.json").read_text(encoding="utf-8"))
    try:
        dx = json.loads((PKG / "dexpi_map.json").read_text(encoding="utf-8")).get("equipment", {})
    except (OSError, ValueError):
        dx = {}
    family = {}
    for cat, fams in (eq.get("class_tree") or {}).items():
        if cat.startswith("_"):
            continue
        if isinstance(fams, list):
            for c in fams:
                family.setdefault(c, cat)
        elif isinstance(fams, dict):
            for fam, codes in fams.items():
                for c in codes or []:
                    family.setdefault(c, f"{cat} › {fam}")
    try:
        attrs = json.loads((PKG / "attr_catalog.json").read_text(encoding="utf-8")).get("classes", {})
    except (OSError, ValueError):
        attrs = {}
    out = {}
    for code, name in (eq.get("codes") or {}).items():
        out[code] = {"name": str(name), "kind": "equipment", "family": family.get(code, ""), "dexpi": (dx.get(code) or {}).get("class", "")}
    for code, name in (eq.get("instrument_codes") or {}).items():
        out.setdefault(code, {"name": str(name), "kind": "instrument", "family": family.get(code, "instruments"), "dexpi": ""})
    for code, rec in out.items():
        cls = attrs.get(code) if isinstance(attrs.get(code), dict) else {}
        types = []
        for at in cls.get("attrs") or []:                    # the values of its attributes …type (pump_type, filter_type, type)
            if isinstance(at, dict) and str(at.get("key", "")).endswith("type") and isinstance(at.get("options"), list):
                types += [str(o) for o in at["options"] if str(o) not in types]
        rec["types"] = types
        if cls.get("title") and _norm(cls["title"]) not in _norm(rec["name"]):
            rec["name"] = f"{rec['name']} ({cls['title']})"
    return out


def closest(name: str, description: str = "", family: str = "", dexpi: str = "", limit: int = 8) -> list[dict]:
    """The classes of the catalog closest to a proposal: the same words in the name, description and types, the same family, the same
    DEXPI class. [{code, name, family, types, score, why}] best first."""
    want = words(name) | words(description)
    fam = _norm(family)
    out = []
    for code, rec in catalog().items():
        why, score = [], 0
        have = words(rec["name"]) | words(" ".join(rec["types"]))
        common = sorted(want & have)
        if common:
            score += 3 * len(common)
            why.append(_("same words: {words}").format(words=", ".join(common)))
        typed = [t for t in rec["types"] if words(t) & want]
        if typed:
            score += 2
            why.append(_("a type of it: {types}").format(types=", ".join(typed[:4])))
        if fam and fam in _norm(rec["family"]):
            score += 2
            why.append(_("same family: {family}").format(family=rec["family"]))
        if dexpi and rec["dexpi"] and _norm(dexpi) == _norm(rec["dexpi"]):
            score += 4
            why.append(_("same DEXPI class: {cls}").format(cls=rec["dexpi"]))
        if name and _norm(name).strip() == _norm(code):
            score += 5
            why.append(_("the code itself"))
        if score:
            out.append({"code": code, "name": rec["name"], "family": rec["family"], "types": rec["types"], "score": score, "why": "; ".join(why)})
    out.sort(key=lambda r: (-r["score"], r["code"]))
    return out[:limit]


def _lines(value) -> list:
    if isinstance(value, list):
        return value
    return [x.strip() for x in str(value or "").splitlines() if x.strip()]


def _attr_row(x) -> dict:
    """'key; unit; choice1/choice2; required; default; safety' or a dict -> a dict."""
    if isinstance(x, dict):
        return {k: x.get(k) for k in ("key", "label", "unit", "options", "required", "default", "safety", "section") if x.get(k) not in (None, "", [])}
    parts = [p.strip() for p in str(x).split(";")]
    row = {"key": parts[0]}
    if len(parts) > 1 and parts[1]:
        row["unit"] = parts[1]
    if len(parts) > 2 and parts[2]:
        row["options"] = [o.strip() for o in parts[2].split("/") if o.strip()]
    flags = " ".join(parts[3:]).lower()
    if "required" in flags:
        row["required"] = True
    if "safety" in flags:
        row["safety"] = True
    m = re.search(r"default\s*=\s*([^;]+)", " ".join(parts[3:]))
    if m:
        row["default"] = m[1].strip()
    return row


def _nozzle_row(x) -> dict:
    """'role; in|out|in/out; count; description' or a dict -> a dict."""
    if isinstance(x, dict):
        return {k: x.get(k) for k in ("role", "direction", "count", "description") if x.get(k) not in (None, "")}
    parts = [p.strip() for p in str(x).split(";")]
    row = {"role": parts[0]}
    if len(parts) > 1 and parts[1]:
        row["direction"] = parts[1]
    if len(parts) > 2 and parts[2]:
        try:
            row["count"] = int(parts[2])
        except ValueError:
            row["count"] = parts[2]
    if len(parts) > 3 and parts[3]:
        row["description"] = parts[3]
    return row


def build(values: dict) -> dict:
    """The proposal from flat values (the form, or the parameters of the operation): the file as it is written."""
    v = dict(values or {})
    return {
        "openpnid_class_proposal": FORMAT,
        "written_with": f"OpenPnID {__version__}",
        "date": datetime.now().date().isoformat(),
        "identity": {"name": str(v.get("name") or "").strip(), "description": str(v.get("description") or "").strip(),
                     "code_proposed": str(v.get("code_proposed") or "").strip().upper(), "kind": str(v.get("kind") or "").strip(),
                     "placement": str(v.get("placement") or "").strip(), "family": str(v.get("family") or "").strip(),
                     "states": _lines(v.get("states")), "variants": _lines(v.get("variants"))},
        "sector": {"field": str(v.get("field") or "").strip(), "standards": _lines(v.get("standards"))},
        "why_not_existing": {"closest_seen": _lines(v.get("closest_seen")), "reason": str(v.get("why") or "").strip()},
        "attributes": [_attr_row(x) for x in _lines(v.get("attributes"))],
        "nozzles": [_nozzle_row(x) for x in _lines(v.get("nozzles"))],
        "components": _lines(v.get("components")),
        "symbol": {"standard": str(v.get("symbol_standard") or "").strip(), "reference": str(v.get("symbol_reference") or "").strip(),
                   "size": str(v.get("symbol_size") or "").strip(), "nozzle_places": _lines(v.get("nozzle_places")),
                   "sketch": str(v.get("sketch") or "").strip()},
        "datasheet": {"fields": _lines(v.get("datasheet_fields"))},
        "dexpi": {"class": str(v.get("dexpi") or "").strip()},
        "rules": _lines(v.get("rules")),
        "example": str(v.get("example") or "").strip(),
        "attachments": _lines(v.get("attachments")),
        "author_note": str(v.get("note") or "").strip(),
    }


def problems(p: dict) -> tuple[list[str], list[str]]:
    """(errors, warnings) of a proposal. An error stops the writing; a warning is said and written in the file."""
    err, warn = [], []
    idn = p.get("identity") or {}
    if not idn.get("name"):
        err.append(_("the name of the apparatus is missing"))
    if not idn.get("description"):
        err.append(_("say in one or two sentences what it does"))
    if idn.get("kind") not in KINDS:
        err.append(_("say whether it is {kinds}").format(kinds=", ".join(KINDS)))
    if idn.get("placement") and idn["placement"] not in PLACEMENTS:
        err.append(_("where it sits: one of {list}").format(list=", ".join(PLACEMENTS)))
    if not (p.get("sector") or {}).get("field"):
        err.append(_("say your field (water treatment, pharmaceutical, oil & gas…): the symbol and the datasheet depend on it"))
    code = idn.get("code_proposed") or ""
    if code:
        if not CODE_RE.match(code):
            warn.append(_("the code proposed {code} is not 2 to 4 capital letters: the maintainers choose the code anyway").format(code=code))
        elif code in catalog():
            warn.append(_("the code {code} is already a class of the catalog ({name}): the maintainers will choose another one").format(code=code, name=catalog()[code]["name"]))
    if not (p.get("why_not_existing") or {}).get("reason"):
        warn.append(_("say why none of the closest classes fits (a type, a variant or the client tag is often enough)"))
    if idn.get("kind") != "instrument" and not p.get("nozzles"):
        warn.append(_("no nozzles: the P&ID needs to know where the lines connect"))
    for n in p.get("nozzles") or []:
        if n.get("direction") and n["direction"] not in DIRECTIONS:
            warn.append(_("nozzle {role}: direction '{d}' — one of {list}").format(role=n.get("role"), d=n["direction"], list=", ".join(DIRECTIONS)))
    if not (p.get("symbol") or {}).get("standard"):
        warn.append(_("no standard for the symbol: the symbols of OpenPnID are drawn from ISO 10628-2, ISO 14617 or ISA 5.1"))
    return err, warn


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", _norm(text)).strip("_")
    return s[:40] or "class"


def write(root, proposal: dict) -> Path:
    """Writes the proposal in <project>/00_management/class_proposals/<name>.json (a new name if one is there). Raises ValueError
    with the errors."""
    err, warn = problems(proposal)
    if err:
        raise ValueError(_("the proposal is not complete: {errors}").format(errors="; ".join(err)))
    proposal = dict(proposal)
    if warn:
        proposal["warnings"] = warn
    folder = Path(root) / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    base = slug(proposal["identity"]["name"])
    path = folder / f"{base}.json"
    n = 2
    while path.exists():
        path = folder / f"{base}_{n}.json"
        n += 1
    path.write_text(json.dumps(proposal, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def listed(root) -> list[Path]:
    folder = Path(root) / FOLDER
    return sorted(folder.glob("*.json")) if folder.is_dir() else []


ISSUE_URL = "https://github.com/openpnid/openpnid/issues/new?template=new_class.yml"
