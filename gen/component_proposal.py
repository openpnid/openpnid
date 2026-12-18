"""component_catalog.json -> review spreadsheet (.ods) of the standard components per class and the attribute keys
per component kind.

    python3 gen/component_proposal.py [-o OUT.ods]

Sheets: Istruzioni · Ruoli (every role: keep, role, name, kind, direction) · one sheet per class (keep, role, level
R/D/O, multiple, notes) · one sheet per component kind "kind nozzle" … (keep, group, key, uom, level, source,
options / help, notes — same format as the attribute proposal).
The reviewed file goes back through gen/make_component_catalog.py.
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from openpnid.ods_export import Sheet   # noqa: E402
from gen.attr_proposal import write, attr_row, HEAD as ATTR_HEAD, WIDTHS as ATTR_WIDTHS   # noqa: E402

CATALOG = ROOT / "openpnid" / "component_catalog.json"
EQUIPMENT_CATALOG = ROOT / "openpnid" / "equipment_catalog.json"

INSTRUCTIONS = [
    "Proposta di dotazione standard dei componenti (bocchelli, albero, connessioni elettriche e di segnale, interni) per classe — da validare.",
    "Foglio 'Ruoli': tutti i ruoli disponibili (codice, nome, tipo, direzione). keep: S = tengo, N = togli, M = modificato (correggi nella riga). Puoi aggiungere ruoli.",
    "Un foglio per classe: i componenti attesi. level: R = obbligatorio (check avvisa se manca), D = di dotazione (inserito alla creazione dell'oggetto, si può togliere), O = opzionale (offerto, non inserito).",
    "multiple = S se l'oggetto può averne più di uno (es. più ingressi). I nomi sono N1, N2… per i bocchelli (SH1 albero, EL1 elettrico, SG1 segnale, IN1 interno, SP1 ricambi, OT1 altro): qui si decidono solo i ruoli.",
    "Fogli 'kind …': le chiavi attributo per tipo di componente (size, rating, connection, position… per i bocchelli), stesso formato della proposta attributi: keep, level R/D/V, options | help.",
    "Rientro: gen/make_component_catalog.py <questo file> rigenera openpnid/component_catalog.json (status validated).",
]


def build(cat: dict, names: dict) -> list[Sheet]:
    ins = Sheet("Istruzioni", [24.0])
    ins.add((f"15P OpenPnID — standard components per class — proposal {date.today().isoformat()} (status: {cat.get('status', '?')})", "title"))
    ins.add()
    for line in INSTRUCTIONS:
        ins.add((line, "textw"))
    roles = Sheet("Ruoli", [1.2, 4.0, 7.0, 2.4, 1.8, 6.0])
    roles.add(("Roles — every component role of the catalog", "subtitle"))
    roles.add(*[(h, "head") for h in ("keep", "role", "name", "kind", "direction", "notes")])
    for code, r in cat["roles"].items():
        roles.add(("S", "case"), (code, "text_b"), (r.get("name", ""), "textw"), (r.get("kind", ""), "text"), (r.get("direction", "") or "", "text"), ("", "textw"))
    for _ in range(5):
        roles.add(("", "case"), ("", "text_b"), ("", "textw"), ("", "text"), ("", "text"), ("", "textw"))
    sheets = [ins, roles]
    aliases = {}
    for alias, base in cat.get("alias", {}).items():
        aliases.setdefault(base, []).append(alias)
    for cls, rules in cat["classes"].items():
        al = aliases.get(cls, [])
        sh = Sheet(" ".join([cls] + al), [1.2, 4.0, 7.0, 1.4, 1.6, 6.0])
        sh.add((f"{cls} — {names.get(cls, '')}" + (f"  (also {', '.join(al)})" if al else ""), "subtitle"))
        sh.add(*[(h, "head") for h in ("keep", "role", "name", "level", "multiple", "notes")])
        for e in rules:
            r = cat["roles"].get(e["role"], {})
            sh.add(("S", "case"), (e["role"], "text_b"), (r.get("name", ""), "textw"), (e["level"], "case"), ("S" if e.get("multiple") else "", "case"), ("", "textw"))
        for _ in range(4):
            sh.add(("", "case"), ("", "text_b"), ("", "textw"), ("", "case"), ("", "case"), ("", "textw"))
        sheets.append(sh)
    for kind, attrs in cat["kinds"].items():
        sh = Sheet(f"kind {kind}", ATTR_WIDTHS)
        sh.add((f"kind {kind} — attribute keys of this component kind", "subtitle"))
        sh.add(("", "note"))
        sh.add(*[(h, "head") for h in ATTR_HEAD])
        for a in attrs:
            sh.add(*attr_row(a))
        for _ in range(3):
            sh.add(("", "case"), ("", "text"), ("", "text_b"), ("", "text"), ("", "case"), ("", "text"), ("", "textw"), ("", "textw"))
        sheets.append(sh)
    return sheets


def main():
    ap = argparse.ArgumentParser(description="component_catalog.json -> review .ods")
    ap.add_argument("-o", "--out", default="15P-p15chain-componenti-proposta.ods")
    a = ap.parse_args()
    cat = json.loads(CATALOG.read_text(encoding="utf-8"))
    ecat = json.loads(EQUIPMENT_CATALOG.read_text(encoding="utf-8"))
    names = dict(ecat.get("codes", {})) | dict(ecat.get("instrument_codes", {}))
    sheets = build(cat, names)
    out = write(sheets, Path(a.out))
    print(f"Written: {out} — {len(sheets)} sheets ({len(cat['classes'])} classes, {len(cat['roles'])} roles, {len(cat['kinds'])} kinds)")


if __name__ == "__main__":
    main()
