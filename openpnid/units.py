"""0.15.25 — the table of the units of measure (point 13 of the list).

"le unità di misura non sono più libere ma puoi prenderle solo da voci della tabella. La tabella ha un ID, ha l'unità di misura
come sigla, ha il tipo di cosa che misura, ha la descrizione. La tabella viene modificata dall'utente nella tabella settings."

    uom_catalog.csv              the standard table of the program (100 units, 41 quantities;
                                 absolute and gauge pressure are different quantities, plus 'pressure difference'; no conversion)
    project.json › units         the table of the project, once it is changed in the tab Settings (absent: the standard one)
    database › uom               id, symbol (unique), quantity, description — written from those two at every opening (sync)

A unit is a symbol of the table: the forms offer only those (a select by quantity where the catalog gives the unit of a key,
else every unit by quantity); a value written before keeps its text — the association is by symbol, an empty unit is '-' —
and a text that is not in the table is reported by the Check and offered in Settings to be added (never lost, never changed by
itself). A unit in use cannot be taken out of the table (Settings shows where it is used). Nothing is converted: the quantity
says what can be compared (CALC, point 12).
"""
from __future__ import annotations

import csv
import html
import json
from pathlib import Path

from .i18n import _

CATALOG = Path(__file__).resolve().parent / "uom_catalog.csv"
NONE = "-"

# where the database writes a unit: (table, column, what, how to name the row)
USED_IN = (
    ("attr", "uom", "attributes", "SELECT DISTINCT uom AS u, owner_kind || ' ' || owner_id || ' ' || key AS w FROM attr WHERE uom IS NOT NULL AND uom <> ''"),
    ("alarm", "uom", "alarms", "SELECT DISTINCT a.uom AS u, t.tag15p AS w FROM alarm a JOIN v_tag t ON t.sub_equipment_id = a.sub_equipment_id WHERE a.uom IS NOT NULL AND a.uom <> ''"),
    ("threshold", "uom", "thresholds", "SELECT DISTINCT a.uom AS u, t.tag15p AS w FROM threshold a JOIN v_tag t ON t.sub_equipment_id = a.sub_equipment_id WHERE a.uom IS NOT NULL AND a.uom <> ''"),
    ("setpoint", "uom", "setpoints", "SELECT DISTINCT a.uom AS u, t.tag15p AS w FROM setpoint a JOIN v_tag t ON t.sub_equipment_id = a.sub_equipment_id WHERE a.uom IS NOT NULL AND a.uom <> ''"),
    ("stream_property", "uom", "stream properties", "SELECT DISTINCT uom AS u, code AS w FROM stream_property WHERE uom <> ''"),
    ("utility", "uom", "utilities", "SELECT DISTINCT uom AS u, code AS w FROM utility WHERE uom <> ''"),
)


def catalog() -> list[dict]:
    """The standard table: [{id, symbol, quantity, description}]."""
    with CATALOG.open(encoding="utf-8", newline="") as f:
        return [{"id": int(r["id"]), "symbol": r["symbol"], "quantity": r["quantity"], "description": r["description"]} for r in csv.DictReader(f)]


def project_units(config: dict) -> list[dict]:
    """The table of the project: project.json › units when Settings changed it, else the standard one. Ids: those written, the
    others after the highest."""
    own = config.get("units") if isinstance(config, dict) else None
    rows = own if isinstance(own, list) and own else catalog()
    out, seen, top = [], set(), max([int(r.get("id") or 0) for r in rows if isinstance(r, dict) and str(r.get("id") or "").isdigit()] + [0])
    for r in rows:
        if not isinstance(r, dict) or not str(r.get("symbol") or "").strip() or str(r["symbol"]).strip() in seen:
            continue
        sym = str(r["symbol"]).strip()
        seen.add(sym)
        rid = int(r["id"]) if str(r.get("id") or "").isdigit() else None
        if rid is None:
            top += 1
            rid = top
        out.append({"id": rid, "symbol": sym, "quantity": str(r.get("quantity") or "").strip(), "description": str(r.get("description") or "").strip()})
    return out


def sync(db) -> None:
    """The table uom of the database from the table of the project (inside the caller's transaction)."""
    rows = project_units(db.config)
    db.con.execute("DELETE FROM uom")
    db.con.executemany("INSERT INTO uom (id, symbol, quantity, description) VALUES (?, ?, ?, ?)",
                       [(r["id"], r["symbol"], r["quantity"], r["description"]) for r in rows])


def table(db) -> list[dict]:
    try:
        return [dict(r) for r in db.rows("SELECT id, symbol, quantity, description FROM uom ORDER BY quantity, id")]
    except Exception:          # noqa: BLE001 — a database of before 0.15.25, not upgraded yet
        return [dict(r) for r in project_units(getattr(db, "config", {}) or {})]


def quantity_of(rows: list[dict], symbol) -> str | None:
    s = NONE if symbol in (None, "") else str(symbol).strip()
    return next((r["quantity"] for r in rows if r["symbol"] == s), None)


def options(rows: list[dict], selected, quantity: str | None = None) -> str:
    """The <option>s of a select of a unit: those of `quantity` when given (the unit the catalog gives to the key), else every unit
    grouped by quantity; the value written before stays first when it is not in the table (marked, never lost)."""
    E = html.escape
    sel = "" if selected is None else str(selected).strip()
    out = []
    known = {r["symbol"] for r in rows}
    if sel and sel not in known:
        out.append(f"<option value='{E(sel)}' selected>{E(_('{unit} — not in the table of the units').format(unit=sel))}</option>")
    mine = [r for r in rows if quantity and r["quantity"] == quantity]
    if mine:
        out.append("<option value=''></option>")
        out += [f"<option value='{E(r['symbol'])}' title='{E(r['description'])}'{' selected' if r['symbol'] == sel else ''}>{E(r['symbol'])}</option>" for r in mine]
        return "".join(out)
    out.append("<option value=''></option>")
    by: dict[str, list] = {}
    for r in rows:
        by.setdefault(r["quantity"], []).append(r)
    for q in sorted(by):
        out.append(f"<optgroup label='{E(q)}'>" + "".join(
            f"<option value='{E(r['symbol'])}' title='{E(r['description'])}'{' selected' if r['symbol'] == sel else ''}>{E(r['symbol'])}</option>" for r in by[q]) + "</optgroup>")
    return "".join(out)


def used(db) -> dict[str, list[str]]:
    """{symbol: ['alarms: 30010TT001', …]} — where every unit is used in the database."""
    out: dict[str, list[str]] = {}
    for _t, _c, what, sql in USED_IN:
        try:
            for r in db.rows(sql):
                out.setdefault(str(r["u"]).strip(), []).append(f"{what}: {r['w']}")
        except Exception:      # noqa: BLE001 — a table of an older database
            continue
    return out


def unknown(db) -> dict[str, list[str]]:
    """The units used in the database that are not in the table (an empty unit is '-')."""
    have = {r["symbol"] for r in table(db)}
    return {u: w for u, w in used(db).items() if u and u not in have}


def check(db) -> list[str]:
    out = []
    for u, where in sorted(unknown(db).items()):
        out.append("warn: " + _("unit '{unit}' is not in the table of the units ({n} use(s): {where}) — Settings › Units: add it, or choose a unit of the table")
                   .format(unit=u, n=len(where), where="; ".join(where[:3]) + ("; …" if len(where) > 3 else "")))
    return out


def write_project_units(root: Path, rows: list[dict]) -> None:
    """project.json › units = the whole table of the project (Settings)."""
    p = root / "project.json"
    cfg = json.loads(p.read_text(encoding="utf-8"))
    cfg["units"] = [{"id": r["id"], "symbol": r["symbol"], "quantity": r["quantity"], "description": r.get("description") or ""} for r in rows]
    p.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
