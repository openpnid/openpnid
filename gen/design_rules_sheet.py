"""Point 71 — the design rules for a review by an engineer: design_rules.json -> .ods (one row per rule) and back.

    python3 gen/design_rules_sheet.py export 20261214_0900_design_rules_review.ods
    python3 gen/design_rules_sheet.py import 20261214_0900_design_rules_review.ods            shows what would change
    python3 gen/design_rules_sheet.py import 20261214_0900_design_rules_review.ods --write    writes openpnid/design_rules.json

Column 'keep': S = approved as it is, M = approved with the changes written in the row, N = take it out; empty = not reviewed yet
(the rule stays as it is, draft included). An approved rule (S or M) loses its mark 'draft'. 'other fields' is the JSON of the fields
of its type (expect, roles, where, unless, covers…). Rows added at the bottom (keep S or M, an id, a class, a type, a title) are new
rules. The texts stay in English: they are the source of the translations.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from openpnid.ods_export import Sheet   # noqa: E402
from gen.attr_proposal import write   # noqa: E402

RULES = ROOT / "openpnid" / "design_rules.json"
HEAD = ("keep", "id", "classes", "type", "severity", "draft", "title", "why", "asks", "exceptions", "see", "confidence", "source (JSON)",
        "other fields (JSON)", "notes")
WIDTHS = [1.2, 4.6, 2.6, 3.4, 1.8, 1.4, 6.5, 9.5, 6.5, 6.5, 3.4, 2.0, 6.0, 9.5, 5.0]
MAIN = ("type", "severity", "draft", "title", "why", "asks", "exceptions", "see", "confidence", "source")      # 0.15.105: exceptions … source
INSTRUCTIONS = [
    "Regole di buona progettazione dello standard di OpenPnID — da rivedere. Una riga per regola; l'id è il codice dell'osservazione e non cambia.",
    "Colonna 'keep': S = approvata così, M = approvata con le modifiche scritte nella riga, N = da togliere; vuota = non ancora rivista (resta com'è, draft compreso).",
    "Una regola approvata (S o M) perde il segno 'draft'. Nessuna soglia numerica nello standard: dove serve un numero la regola chiede di confermare (type confirm).",
    "classes: codici delle classi separati da spazi. other fields: JSON dei campi del tipo (expect, roles, where, unless, covers…), vedi il capitolo Design rules dell'help.",
    "exceptions: quando non si applica (in inglese). see: standard per numero, separati da ';'. confidence: medium dove la pratica cambia da azienda ad azienda. source: da dove viene la regola (JSON; per le regole adattate da AI-PID-Generator nome, autore, licenza MIT, id della regola, commit) — da lasciare.",
    "Testi in inglese (sono la sorgente delle traduzioni). Righe nuove in fondo: keep S o M, id, classes, type, title.",
    "Rientro: python3 gen/design_rules_sheet.py import <questo file> (mostra le differenze), poi con --write riscrive openpnid/design_rules.json.",
]


def rows_of(data: dict) -> list[list[str]]:
    out = []
    for key, rules in data.get("classes", {}).items():
        for rid, r in rules.items():
            other = {k: v for k, v in r.items() if k not in MAIN}
            see = r.get("see") or ""
            out.append(["", rid, key, r.get("type", ""), r.get("severity", "warning"), "yes" if r.get("draft") else "", r.get("title", ""),
                        r.get("why", ""), r.get("asks", ""), r.get("exceptions", ""), "; ".join(see) if isinstance(see, list) else see,
                        r.get("confidence", ""), json.dumps(r["source"], ensure_ascii=False) if r.get("source") else "",
                        json.dumps(other, ensure_ascii=False) if other else "", ""])
    return out


def export(out: Path) -> Path:
    data = json.loads(RULES.read_text(encoding="utf-8"))
    ins = Sheet("Istruzioni", [24.0])
    ins.add((f"OpenPnID — design rules — review sheet {date.today().isoformat()}", "title"))
    ins.add()
    for line in INSTRUCTIONS:
        ins.add((line, "textw"))
    sh = Sheet("Rules", WIDTHS)
    sh.add(*[(h, "head") for h in HEAD])
    styles = ("case", "text_b", "text", "text", "case", "case", "textw", "textw", "textw", "textw", "textw", "case", "textw", "textw", "note")
    for row in rows_of(data):
        sh.add(*[(v, st) for v, st in zip(row, styles)])
    for _ in range(5):
        sh.add(*[("", st) for st in styles])
    return write([ins, sh], out)


def merge(data: dict, rows: list[list[str]]) -> tuple[dict, list[str]]:
    """The file with the review applied, and what changed (sentences)."""
    head = [str(c).strip().lower() for c in rows[0]]
    col = {h.split(" (")[0]: i for i, h in enumerate(head)}
    new = {"_doc": data.get("_doc", []), "classes": {}}
    old = {rid: (key, r) for key, rules in data.get("classes", {}).items() for rid, r in rules.items()}
    seen, notes = set(), []
    for row in rows[1:]:
        cell = lambda name: str(row[col[name]]).strip() if col.get(name) is not None and col[name] < len(row) else ""      # noqa: E731
        rid, keep = cell("id"), cell("keep").upper()
        if not rid:
            continue
        seen.add(rid)
        if keep == "N":
            notes.append(f"{rid}: removed")
            continue
        if keep not in ("S", "M") and rid in old:
            key, r = old[rid]
            new["classes"].setdefault(key, {})[rid] = r
            continue
        if keep not in ("S", "M"):
            notes.append(f"{rid}: new row without keep S or M — left out")
            continue
        try:
            other = json.loads(cell("other fields")) if cell("other fields") else {}
        except ValueError as e:
            raise SystemExit(f"{rid}: other fields is not valid JSON: {e}")
        rule = {"type": cell("type"), "severity": cell("severity") or "warning"}
        for k in ("title", "why", "asks", "exceptions", "confidence"):
            if cell(k):
                rule[k] = cell(k)
        if cell("see"):
            rule["see"] = [x.strip() for x in cell("see").split(";") if x.strip()]
        if cell("source"):
            try:
                rule["source"] = json.loads(cell("source"))
            except ValueError as e:
                raise SystemExit(f"{rid}: source is not valid JSON: {e}")
        rule.update(other)
        key = " ".join(cell("classes").upper().split())
        if not key or not rule["type"] or not rule.get("title"):
            raise SystemExit(f"{rid}: classes, type and title are needed")
        before = old.get(rid, (None, None))
        if before[1] is None:
            notes.append(f"{rid}: new rule for {key}")
        elif before[1].get("draft") or {k: v for k, v in before[1].items() if k != "draft"} != rule or before[0] != key:
            notes.append(f"{rid}: approved" + (" with changes" if {k: v for k, v in before[1].items() if k != "draft"} != rule or before[0] != key else ""))
        new["classes"].setdefault(key, {})[rid] = rule
    for rid, (key, r) in old.items():
        if rid not in seen:
            new["classes"].setdefault(key, {})[rid] = r
            notes.append(f"{rid}: not in the sheet — kept as it is")
    return new, notes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("out")
    i = sub.add_parser("import")
    i.add_argument("sheet")
    i.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "export":
        print(f"Written: {export(Path(a.out))}")
        return 0
    from openpnid.sheet_read import read
    data = json.loads(RULES.read_text(encoding="utf-8"))
    new, notes = merge(data, read(Path(a.sheet), "Rules"))
    for n in notes or ["no change"]:
        print("  " + n)
    if a.write:
        RULES.write_text(json.dumps(new, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Written: {RULES}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
