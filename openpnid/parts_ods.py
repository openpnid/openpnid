"""0.15.69 (point 60) — a parts catalog as a spreadsheet: export (to read, to send, to change prices and codes in a tool people
know) and import of the changes.

Export: an Index, one sheet per group at the top of the catalog (its groups, parts and spares under it, depth first), a sheet of
the spares at the top, a sheet of the supplier rows. A value an entry inherits is written in grey; the attributes are read only.
Import: the code is the key. Only what a spreadsheet can safely carry changes: description, purchase description, unit, notes,
stock code, price, currency, price date, price from, the fields of the user, the supplier rows. A cell left as it was is no change;
an empty cell takes the value written on that entry away (it is inherited again). A row with no code is a new part only when its
column *create* says yes and its *parent* is a group of the catalog. Nothing is written before the preview of the differences.
"""

from __future__ import annotations

import datetime
from pathlib import Path

from . import parts as pt
from .i18n import _
from .ods_export import OdsBook, Sheet

EDITABLE = ("description", "purchase_description", "unit", "notes", "stock_code", "price", "currency", "price_date", "price_supplier")
FIXED = ("code", "kind", "parent", "path", "name", "class", "maker", "model", "status")
SUP_COLS = ("code", "supplier", "supplier_code", "moq", "lead_time_weeks", "preferred")


class _Book(OdsBook):
    def __init__(self, sheets: list[Sheet]):
        super().__init__(None)
        self._sheets = sheets

    def build(self) -> list[Sheet]:
        return self._sheets


def _cell(v, own: bool):
    if v in (None, ""):
        return None
    if isinstance(v, bool):
        return (_("yes") if v else _("no"), "text" if own else "note")
    if isinstance(v, (int, float)):
        return (float(v), ("num" if own else "note")) if own else (str(v), "note")
    return (str(v), "textw" if own else "note")


def columns(cat: pt.Catalog) -> list[str]:
    return list(FIXED) + list(EDITABLE) + [f"field:{f['key']}" for f in cat.fields()] + ["attributes", "create"]


def export(cat: pt.Catalog, path: Path) -> Path:
    nodes = cat.nodes()
    cols = columns(cat)
    today = datetime.date.today().isoformat()
    idx = Sheet(_("Index"), [6.0, 14.0])
    idx.add((f"{cat.code} — {cat.name}", "title"))
    idx.add((_("Parts catalog — {date}. Grey: inherited from a group above. Change in a column of: {cols}, the fields of the user and the "
               "sheet of the supplier rows; then import the file (tab Parts › Import ODS): a preview shows every change first.")
             .format(date=today, cols=", ".join(EDITABLE)), "note"))
    idx.add()
    idx.add((_("Sheet"), "head"), (_("Content"), "head"))
    sheets = []
    used = set()

    def sheet_for(title: str, entries: list[dict]) -> Sheet:
        name = (title or "?")[:28]
        base, n = name, 2
        while name in used:
            name = f"{base[:25]} {n}"
            n += 1
        used.add(name)
        sh = Sheet(name, [2.6, 1.6, 2.2, 6.0, 7.0, 6.0, 1.4] + [3.0] * (len(cols) - 7))
        sh.add((title, "subtitle"))
        sh.add(*[(c, "head") for c in cols])
        for n_ in entries:
            r = cat.resolve(n_["id"], nodes)
            row = []
            for c in cols:
                if c == "code":
                    row.append((r["id"], "text_b"))
                elif c == "path":
                    row.append((" › ".join(r["path"]), "note"))
                elif c == "attributes":
                    row.append((", ".join(f"{k} {pt.attr_text(v)}" for k, v in (r.get("attrs") or {}).items()), "note") if r.get("attrs") else None)
                elif c == "create":
                    row.append(None)
                elif c.startswith("field:"):
                    k = c[6:]
                    row.append(_cell((r.get("fields") or {}).get(k), r["origin"].get(f"fields.{k}") == r["id"]))
                elif c in ("kind", "parent", "name"):
                    row.append(_cell(n_.get(c), True))
                else:
                    row.append(_cell(r.get(c), r["origin"].get(c) == r["id"] or c in ("stock_code",)))
            sh.add(*row)
        return sh

    for top in cat.children(None, nodes):
        if top.get("kind") == "group":
            entries = [top] + [d for d in _depth_first(cat, top["id"], nodes)]
            sheets.append(sheet_for(top.get("name") or top["id"], entries))
            idx.add((sheets[-1].name, "text_b"), (_("{n} entries").format(n=len(entries)), "text"))
    loose = [n for n in cat.children(None, nodes) if n.get("kind") != "group"]
    if loose:
        sheets.append(sheet_for(_("Spares and loose parts"), loose))
        idx.add((sheets[-1].name, "text_b"), (_("{n} entries").format(n=len(loose)), "text"))
    sup = Sheet(_("Supplier rows"), [2.6, 2.6, 3.4, 1.6, 2.0, 1.6])
    sup.add((_("One row per supplier row written on an entry (a group: for every part under it). Empty supplier = the row is taken away."), "note"))
    sup.add(*[(c, "head") for c in SUP_COLS])
    for n_ in sorted(nodes.values(), key=lambda x: x["id"]):
        for s in n_.get("suppliers") or []:
            sup.add((n_["id"], "text_b"), _cell(s.get("supplier"), True), _cell(s.get("supplier_code"), True), _cell(s.get("moq"), True),
                    _cell(s.get("lead_time_weeks"), True), _cell(_("yes") if s.get("preferred") else "", True))
    idx.add((sup.name, "text_b"), (_("the supplier rows"), "text"))
    return _Book([idx] + sheets + [sup]).write(Path(path))


def _depth_first(cat, ident, nodes):
    out = []
    for k in cat.children(ident, nodes):
        out.append(k)
        if k.get("kind") == "group":
            out += _depth_first(cat, k["id"], nodes)
    return out


def _num(v: str):
    v = str(v or "").strip()
    try:
        f = float(v.replace(",", "."))
    except ValueError:
        return v
    return int(f) if f.is_integer() and "." not in v and "," not in v else f


def _yes(v: str) -> bool:
    return str(v or "").strip().lower() in ("yes", "y", "true", "1", "x", "sì", "si", _("yes").lower())


def read_changes(cat: pt.Catalog, path: Path) -> dict:
    """What importing the file would change: {changes: [{code, field, before, after}], new: [{parent, name, …}], records: {code: rec},
    problems: [sentences]}. Nothing is written."""
    from . import sheet_read
    import zipfile
    from xml.etree import ElementTree as ET
    path = Path(path)
    names = _sheet_names(path) if path.suffix.lower() == ".ods" else [None]
    nodes = cat.nodes()
    fdefs = {f["key"]: f for f in cat.fields()}
    out = {"changes": [], "new": [], "records": {}, "problems": []}
    sup_rows: dict[str, list] = {}
    for name in names:
        try:
            rows = sheet_read.read(path, name)
        except (ValueError, zipfile.BadZipFile, ET.ParseError) as e:
            out["problems"].append(str(e))
            continue
        head_i = next((i for i, r in enumerate(rows) if r and r[0].strip().lower() == "code"), None)
        if head_i is None:
            continue
        head = [c.strip() for c in rows[head_i]]
        if "supplier" in head and "supplier_code" in head:
            for r in rows[head_i + 1:]:
                d = dict(zip(head, r))
                if d.get("code"):
                    sup_rows.setdefault(d["code"].strip(), []).append(d)
            continue
        for r in rows[head_i + 1:]:
            d = dict(zip(head, r))
            code = (d.get("code") or "").strip()
            if not code:
                if _yes(d.get("create")) and (d.get("name") or "").strip():
                    parent = (d.get("parent") or "").strip()
                    if parent not in nodes or nodes[parent].get("kind") != "group":
                        out["problems"].append(_("new row '{name}': the parent {parent} is not a group of the catalog").format(name=d.get("name"), parent=parent or "?"))
                        continue
                    rec = {"kind": (d.get("kind") or "part").strip() or "part", "parent": parent, "name": d["name"].strip()}
                    for k in EDITABLE:
                        if (d.get(k) or "").strip():
                            rec[k] = _num(d[k]) if k == "price" else d[k].strip()
                    if (d.get("class") or "").strip():
                        rec["class"] = d["class"].strip().upper()
                    out["new"].append(rec)
                continue
            if code not in nodes:
                out["problems"].append(_("{code}: not an entry of the catalog {catalog} (a new part: leave the code empty, write create = yes and the parent)").format(code=code, catalog=cat.code))
                continue
            own = dict(nodes[code])
            res = cat.resolve(code, nodes)
            changed = False
            for k in EDITABLE:
                if k not in d:
                    continue
                v = d[k].strip()
                cur_own = own.get(k)
                if v == "":
                    if cur_own not in (None, ""):
                        out["changes"].append({"code": code, "field": k, "before": cur_own, "after": ""})
                        own.pop(k, None)
                        changed = True
                    continue
                val = _num(v) if k == "price" else v
                if str(val) == str(res.get(k) if res.get(k) is not None else ""):
                    continue
                out["changes"].append({"code": code, "field": k, "before": cur_own if cur_own is not None else res.get(k, ""), "after": val})
                own[k] = val
                changed = True
            for col in [c for c in d if c.startswith("field:")]:
                k = col[6:]
                if k not in fdefs:
                    continue
                v = d[col].strip()
                f_own = dict(own.get("fields") or {})
                if v == "":
                    if k in f_own:
                        out["changes"].append({"code": code, "field": col, "before": f_own.pop(k), "after": ""})
                        own["fields"] = f_own
                        changed = True
                    continue
                t = fdefs[k].get("type")
                val = _num(v) if t == "number" else (_yes(v) if t == "bool" else v)
                if str(val) == str((res.get("fields") or {}).get(k, "")):
                    continue
                out["changes"].append({"code": code, "field": col, "before": (res.get("fields") or {}).get(k, ""), "after": val})
                f_own[k] = val
                own["fields"] = f_own
                changed = True
            if changed:
                out["records"][code] = own
    for code, srows in sup_rows.items():
        if code not in nodes:
            out["problems"].append(_("supplier rows of {code}: not an entry of the catalog").format(code=code))
            continue
        own = out["records"].get(code) or dict(nodes[code])
        new_rows = []
        for d in srows:
            if not (d.get("supplier") or "").strip():
                continue
            row = {"supplier": d["supplier"].strip()}
            if (d.get("supplier_code") or "").strip():
                row["supplier_code"] = d["supplier_code"].strip()
            for k in ("moq", "lead_time_weeks"):
                if (d.get(k) or "").strip():
                    row[k] = _num(d[k])
            if _yes(d.get("preferred")):
                row["preferred"] = True
            new_rows.append(row)
        if pt._same(sorted(new_rows, key=lambda r: r["supplier"]), sorted(own.get("suppliers") or [], key=lambda r: r.get("supplier", ""))):
            continue
        out["changes"].append({"code": code, "field": "suppliers", "before": ", ".join(r.get("supplier", "") for r in own.get("suppliers") or []),
                               "after": ", ".join(r["supplier"] for r in new_rows)})
        own["suppliers"] = new_rows
        out["records"][code] = own
    for code, rec in out["records"].items():
        errs = cat.validate(rec, nodes)
        if errs:
            out["problems"].append(f"{code}: " + "; ".join(errs))
    return out


def apply_changes(cat: pt.Catalog, found: dict) -> list[str]:
    """Writes what read_changes found (only when it found no problem)."""
    if found["problems"]:
        raise pt.PartsError("invalid", "; ".join(found["problems"]))
    done = []
    for code, rec in found["records"].items():
        cat.write(rec)
        done.append(code)
    for rec in found["new"]:
        done.append(cat.write(rec)["id"])
    return done


def _sheet_names(path: Path) -> list[str]:
    import zipfile
    from xml.etree import ElementTree as ET
    ns = {"table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0"}
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("content.xml"))
    return [t.get(f"{{{ns['table']}}}name") for t in root.iter(f"{{{ns['table']}}}table")]
