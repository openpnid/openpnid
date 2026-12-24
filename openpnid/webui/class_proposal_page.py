"""0.15.130 (point 82): the page Propose a new class — first the classes closest to the apparatus (a type, a variant or the client tag
may be enough), then everything a class of the catalog carries, explained field by field; Write proposal saves the file in the
project (00_management/class_proposals/) to attach to an issue of the repository. The logic is in openpnid/class_proposal.py."""

from __future__ import annotations

import html
import json
from urllib.parse import quote

from .. import class_proposal as cp
from ..i18n import _

E = html.escape

# field name, label, kind (text | area | select:<list>), placeholder or the help under it
FIELDS = {
    "identity": [("name", "name of the apparatus", "text", "e.g. lamella clarifier"),
                 ("description", "what it does", "area", "one or two sentences: what goes in, what comes out, how"),
                 ("kind", "it is", "select:kinds", ""), ("placement", "it sits", "select:placements", ""),
                 ("family", "family", "text", "pumps, separation, heat transfer, vessels… (the tree of the classes)"),
                 ("code_proposed", "code you would like", "text", "2 to 4 capital letters — a wish: the maintainers choose the code"),
                 ("states", "states", "area", "one per line: the states it can be in (running, stopped, cleaning…)"),
                 ("variants", "types or variants", "area", "one per line: the kinds of it your field uses")],
    "sector": [("field", "your field", "text", "water treatment, pharmaceutical, oil & gas, fine chemicals, food…"),
               ("standards", "standards of your field", "area", "one per line: standards for this apparatus (design, symbol, datasheet)")],
    "why": [("closest_seen", "classes you looked at", "area", "one per line: the codes shown above that come close"),
            ("why", "why none of them fits", "area", "what it does that a type, a variant or the client tag of those cannot say")],
    "attributes": [("attributes", "attributes", "area", "one per line:  key; unit; choice1/choice2; required; default=…; safety\n"
                                                         "e.g.  plate_area; m2; ; required\n       sludge_removal; ; scraper/hopper/pump\n"
                                                         "       overflow_level_trip; m; ; safety")],
    "nozzles": [("nozzles", "nozzles", "area", "one per line:  role; in|out|in/out; how many; description\n"
                                               "e.g.  inlet; in; 1; raw water\n       overflow; out; 1; clarified water\n       sludge_out; out; 1"),
                ("components", "components", "area", "one per line: what it carries (motor, scraper drive, agitator, jacket…)")],
    "symbol": [("symbol_standard", "standard of the symbol", "select:standards", ""),
               ("symbol_reference", "figure or number in the standard", "text", "e.g. ISO 10628-2, symbol X-123"),
               ("symbol_size", "size", "text", "width × height on the sheet, e.g. 20 × 30 mm"),
               ("nozzle_places", "where the nozzles sit", "area", "one per line: role and place (inlet left middle, overflow right top…)"),
               ("sketch", "sketch attached", "text", "the name of the file you attach to the issue (.drawio, .svg, a photo)")],
    "datasheet": [("datasheet_fields", "fields of the datasheet", "area", "one per line, in the order a supplier expects them")],
    "more": [("dexpi", "DEXPI class", "text", "if you know it, e.g. GravitySeparator"),
             ("rules", "design rules", "area", "one per line: what a reviewer should check on it"),
             ("example", "example of use", "area", "the plant, the stream, what it is connected to"),
             ("attachments", "files attached to the issue", "area", "one per line: datasheets, photos, sketches"),
             ("note", "anything else", "area", "")],
}
CHOICES = {"kinds": cp.KINDS, "placements": cp.PLACEMENTS, "standards": cp.STANDARDS}


def _field(name: str, label: str, kind: str, hint: str, values: dict) -> str:
    v = values.get(name, "")
    if kind.startswith("select:"):
        opts = "".join(f"<option{' selected' if o == v else ''}>{E(o)}</option>" for o in CHOICES[kind[7:]])
        inp = f"<select name='{name}'><option value=''>—</option>{opts}</select>"
    elif kind == "area":
        rows = max(2, min(6, hint.count("\n") + 2))
        inp = f"<textarea name='{name}' rows='{rows}' placeholder='{E(_(hint))}'>{E(v)}</textarea>"
    else:
        inp = f"<input type='text' name='{name}' value='{E(v)}' placeholder='{E(_(hint)) if hint else ''}'>"
    return f"<label>{E(_(label))}</label>{inp}"


def closest_table(values: dict) -> str:
    name = values.get("name") or ""
    if not name.strip():
        return ""
    rows = cp.closest(name, values.get("description", ""), values.get("family", ""), values.get("dexpi", ""))
    if not rows:
        return f"<p>{E(_('No class of the catalog comes close: a proposal is the way.'))}</p>"
    trs = "".join(f"<tr><td><b>{E(r['code'])}</b></td><td>{E(r['name'])}</td><td>{E(r['family'])}</td><td>{E(', '.join(r['types'][:8]))}</td><td>{E(r['why'])}</td></tr>"
                  for r in rows)
    return (f"<h2>{E(_('The closest classes there are'))}</h2>"
            f"<p class='help'>{E(_('Look at these first: a type or variant of one of them (its attribute type), or your own name on it with the client tag, is often enough — then no new class is needed.'))}</p>"
            f"<table><tr><th>{E(_('Code'))}</th><th>{E(_('Name'))}</th><th>{E(_('Family'))}</th><th>{E(_('Types'))}</th><th>{E(_('Why'))}</th></tr>{trs}</table>")


def page(root, values: dict | None = None, errors: list | None = None) -> str:
    values = values or {}
    out = [f"<p class='help'>{E(_('A class of OpenPnID comes with its attributes, nozzles, a symbol drawn from the standards, its datasheet and its DEXPI class, and enters only the standard catalog. Fill in what you know — the explanations under each field say what is meant — then Write proposal and attach the file to an issue of the repository (template New class). An assistant can fill it with you (operation class_propose).'))}</p>"]
    out.append(f"<form method='get' action='/propose-class'><b>{E(_('1. First: is it really missing?'))}</b> "
               f"<input type='text' name='name' value='{E(values.get('name', ''))}' placeholder='{E(_('name of the apparatus'))}' style='max-width:260px'> "
               f"<input type='text' name='description' value='{E(values.get('description', ''))}' placeholder='{E(_('what it does'))}' style='max-width:360px'> "
               f"<button class='btn sec'>{E(_('Find the closest classes'))}</button></form>")
    out.append(closest_table(values))
    if errors:
        out.append("<div class='banner' style='background:#fdecea;border-color:#a33e03'>" + "<br>".join(E(x) for x in errors) + "</div>")
    out.append(f"<h2>{E(_('2. The proposal'))}</h2><form method='post' action='/propose-class'>")
    for key, title, text in cp.SECTIONS:
        out.append(f"<div class='card'><h3 style='margin:4px 0'>{E(_(title))}</h3><p class='help'>{E(_(text))}</p>")
        out.extend(_field(n, lbl, k, h, values) for n, lbl, k, h in FIELDS[key])
        out.append("</div>")
    out.append(f"<button class='btn'>{E(_('Write proposal'))}</button></form>")
    files = cp.listed(root)
    if files:
        out.append(f"<h2>{E(_('Proposals written in this project'))}</h2><ul>" + "".join(
            f"<li><a href='/propose-class/file?name={quote(f.name)}'>{E(f.name)}</a></li>" for f in files) + "</ul>")
    return "".join(out)


def written(rel: str, warnings: list, name: str) -> str:
    warn = ("<ul>" + "".join(f"<li>{E(w)}</li>" for w in warnings) + "</ul>") if warnings else ""
    fname = rel.rsplit("/", 1)[-1]
    return (f"<div class='banner' style='background:#eaf6e6;border-color:#18a303'>{E(_('Proposal of the class {name} written: {file}').format(name=name, file=rel))}</div>"
            + (f"<p>{E(_('Said in the file, for the maintainers:'))}</p>{warn}" if warn else "")
            + f"<p><a class='btn' href='/propose-class/file?name={quote(fname)}'>{E(_('Download the file'))}</a> "
              f"<a class='btn sec' href='{E(cp.ISSUE_URL)}' target='_blank' rel='noopener'>{E(_('Open an issue (template New class)'))}</a></p>"
              f"<p class='help'>{E(_('Attach the file and the sketches, datasheets or photos you named. The issue stays public: other users of your field can comment. The code of the class is decided by the maintainers.'))}</p>"
              f"<p><a href='/propose-class'>{E(_('Propose another class'))}</a></p>")


def file_bytes(root, name: str) -> bytes | None:
    """The bytes of a proposal of this project, by file name (never a path outside the folder)."""
    for f in cp.listed(root):
        if f.name == name:
            data = json.loads(f.read_text(encoding="utf-8"))
            return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    return None
