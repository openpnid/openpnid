"""attr_catalog.json -> review spreadsheet (.ods) of the attribute keys per class.

    python3 gen/attr_proposal.py [-o OUT.ods] [--catalog openpnid/attr_catalog.json]

One sheet per base class (aliases named in the title), plus:
  Istruzioni   how to review (keep column S / N / M, level, source, options)
  Classi       index of the classes: keep at class level, family, default behaviour, number of keys
  COMMON       keys valid for every class

Row format (same for every class sheet), one row per key:
  keep | group | key | uom | level | source | options / help | notes
'options / help' = allowed values separated by ' | ' (become a drop-down in the web form) or a free help text.
The reviewed file goes back through gen/make_attr_catalog.py, which rebuilds attr_catalog.json.
Standard library only; the ODF writer is the one of openpnid/ods_export.py.
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from openpnid.ods_export import Sheet, _content, _styles   # noqa: E402

CATALOG = ROOT / "openpnid" / "attr_catalog.json"
EQUIPMENT_CATALOG = ROOT / "openpnid" / "equipment_catalog.json"
STYLES = ROOT / "openpnid" / "drawio_styles.json"
WIDTHS = [1.2, 2.6, 4.6, 1.8, 1.2, 2.2, 9.5, 5.0]
HEAD = ("keep", "group", "key", "uom", "level", "source", "options / help", "notes")

INSTRUCTIONS = [
    "Proposta di attributi per classe — da validare. Un foglio per classe base; gli alias (es. TE, TI → TT) usano il foglio della classe base. Il foglio COMMON vale per tutte le classi.",
    "Colonna 'keep': S = tengo, N = togli, M = modificato (correggi direttamente nella riga). Righe aggiunte: lascia keep vuoto o S. Nel foglio 'Classi' keep = N toglie tutta la classe.",
    "level: R = serve per la richiesta d'offerta (check lo segnala se manca), D = completa la datasheet, V = lo compila il fornitore.",
    "source: chi di norma mette il valore (design = tu, calc = calcolo, vendor = fornitore, assumption = ipotesi).",
    "options / help: valori ammessi separati da ' | ' diventano una tendina nella maschera; altrimenti è un testo di aiuto.",
    "key: minuscolo, senza spazi (usa _). Una chiave di COMMON ripetuta in un foglio di classe vale come override per quella classe (es. operating_temperature livello R per le pompe).",
    "I valori di processo (portate, fluido…) NON vengono scritti dal bilancio: la maschera li mostra solo come riferimento.",
    "Lo stato (proposed / wip / confirmed) è per VALORE, non per chiave: qui si decidono solo le chiavi.",
    "notes: commenti liberi per la discussione; non entrano nel catalogo.",
    "Rientro: gen/make_attr_catalog.py <questo file> rigenera openpnid/attr_catalog.json (status validated).",
]


class Book:
    """Minimal stand-in for OdsBook: the ODF writer only needs .colors."""

    def __init__(self):
        self.colors = json.loads(STYLES.read_text(encoding="utf-8"))["colors"]


def families_of(ecat: dict) -> dict:
    """class code -> 'category / family' from the class tree of equipment_catalog.json (0.10.8)."""
    out = {}
    for cat, body in ecat.get("class_tree", {}).items():
        if cat.startswith("_"):
            continue
        for fam, codes in ([(None, body)] if isinstance(body, list) else body.items()):
            for c in codes:
                out.setdefault(c, f"{cat} / {fam}" if fam else cat)
    return out


def attr_row(a: dict) -> list:
    opts = " | ".join(a["options"]) if a.get("options") else (a.get("help") or "")
    return [("S", "case"), (a.get("group", ""), "text"), (a["key"], "text_b"), (a.get("uom", "") or "", "text"),
            (a.get("level", "D"), "case"), (a.get("source", "design"), "text"), (opts, "textw"),
            ("range: design / target / min / max" if a.get("range") else "", "note")]


def class_sheet(code: str, cls: dict, aliases: list[str], common_keys: set) -> Sheet:
    name = " ".join([code] + aliases)
    sh = Sheet(name, WIDTHS)
    title = f"{code} — {cls.get('title', '')}" + (f"  (also {', '.join(aliases)})" if aliases else "")
    sh.add((title, "subtitle"))
    sh.add(("Keys of the COMMON sheet apply too; a COMMON key listed here overrides it for this class (level / uom / help).", "note"))
    sh.add(*[(h, "head") for h in HEAD])
    for a in cls.get("attrs", []):
        row = attr_row(a)
        if a["key"] in common_keys:          # class-specific override of a COMMON key (level / uom / help)
            row[-1] = ("overrides COMMON", "note")
        sh.add(*row)
    for _ in range(3):   # empty rows for additions
        sh.add(("", "case"), ("", "text"), ("", "text_b"), ("", "text"), ("", "case"), ("", "text"), ("", "textw"), ("", "textw"))
    return sh


def build(acat: dict, ecat: dict) -> list[Sheet]:
    aliases = {}
    for alias, base in acat.get("alias", {}).items():
        aliases.setdefault(base, []).append(alias)
    fam = families_of(ecat)
    names = dict(ecat.get("codes", {})) | dict(ecat.get("instrument_codes", {}))
    beh = ecat.get("behaviour_defaults", {}).get("by_code", {})
    beh_default = ecat.get("behaviour_defaults", {}).get("default", "passive")
    common_keys = {a["key"] for a in acat.get("common", [])}

    ins = Sheet("Istruzioni", [24.0])
    ins.add((f"15P OpenPnID — attribute keys per class — proposal {date.today().isoformat()} (status: {acat.get('status', '?')})", "title"))
    ins.add()
    for line in INSTRUCTIONS:
        ins.add((line, "textw"))

    idx = Sheet("Classi", [1.2, 1.8, 7.5, 4.0, 2.6, 1.6, 4.0, 6.0])
    idx.add(("Classes in the catalog — keep = N removes the whole class (its sheet is then ignored)", "subtitle"))
    idx.add(*[(h, "head") for h in ("keep", "class", "title", "family", "behaviour", "keys", "aliases (same sheet)", "notes")])
    sheets = []
    for code, cls in acat["classes"].items():
        al = aliases.get(code, [])
        n = len(cls.get("attrs", []))
        idx.add(("S", "case"), (code, "text_b"), (cls.get("title") or names.get(code, ""), "textw"), (fam.get(code, ""), "text"),
                (beh.get(code, beh_default), "text"), (float(n), "int"), (", ".join(al), "textw"), ("", "textw"))
        sheets.append(class_sheet(code, cls, al, common_keys))

    com = Sheet("COMMON", WIDTHS)
    com.add(("COMMON — keys valid for every class", "subtitle"))
    com.add(("", "note"))
    com.add(*[(h, "head") for h in HEAD])
    for a in acat.get("common", []):
        com.add(*attr_row(a))
    for _ in range(3):
        com.add(("", "case"), ("", "text"), ("", "text_b"), ("", "text"), ("", "case"), ("", "text"), ("", "textw"), ("", "textw"))
    return [ins, idx, com] + sheets


def write(sheets: list[Sheet], out: Path) -> Path:
    import zipfile
    manifest = """<?xml version="1.0" encoding="UTF-8"?>
<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">
 <manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>
 <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>
 <manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>
</manifest:manifest>"""
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.oasis.opendocument.spreadsheet")
        z.writestr("META-INF/manifest.xml", manifest, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("content.xml", _content(Book(), sheets), compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("styles.xml", _styles(), compress_type=zipfile.ZIP_DEFLATED)
    return out


def main():
    ap = argparse.ArgumentParser(description="attr_catalog.json -> review .ods")
    ap.add_argument("-o", "--out", default="15P-p15chain-attributi-proposta.ods")
    ap.add_argument("--catalog", default=str(CATALOG))
    a = ap.parse_args()
    acat = json.loads(Path(a.catalog).read_text(encoding="utf-8"))
    ecat = json.loads(EQUIPMENT_CATALOG.read_text(encoding="utf-8"))
    sheets = build(acat, ecat)
    out = write(sheets, Path(a.out))
    nkeys = sum(len(s.rows) - 6 for s in sheets[2:])    # title, note, head, 3 empty
    print(f"Written: {out} — {len(sheets)} sheets ({len(sheets) - 3} classes + COMMON), {nkeys} keys")


if __name__ == "__main__":
    main()
