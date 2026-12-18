"""0.15 — reading a spreadsheet without anything to install: .csv, .ods (LibreOffice) and .xlsx (Excel) as a list of rows of texts.

Only the values of the cells: no formulas (the value they show is read, as saved), no formats, no merged cells. The first sheet,
or the one named. A number is given back as the text of its value ("5.5"); a date as saved ("2026-11-29"). Empty rows at the end
are dropped. Used by the import of items (openpnid/ops/sheet_import.py)."""

from __future__ import annotations

import csv
import io
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .i18n import _

NS_ODS = {"table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0", "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
          "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0"}
NS_X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
NS_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
MAX_REPEAT = 200                         # a repeated empty cell or row at the end of an ODS sheet can count thousands: they are dropped


def read(path, sheet: str | None = None) -> list[list[str]]:
    """The rows of the sheet (first one, or `sheet`), each a list of texts. Raises ValueError with a sentence for a person."""
    path = Path(path)
    if not path.is_file():
        raise ValueError(_("there is no file {path}").format(path=path))
    ext = path.suffix.lower()
    try:
        if ext in (".csv", ".txt"):
            rows = _csv(path)
        elif ext == ".ods":
            rows = _ods(path, sheet)
        elif ext == ".xlsx":
            rows = _xlsx(path, sheet)
        else:
            raise ValueError(_("{name}: a .csv, .ods or .xlsx file is read (an old .xls: save it as .xlsx or .ods first)").format(name=path.name))
    except (zipfile.BadZipFile, ET.ParseError, KeyError) as e:
        raise ValueError(_("{name} cannot be read as a spreadsheet: {error}").format(name=path.name, error=e)) from None
    rows = [[c.strip() for c in r] for r in rows]
    while rows and not any(rows[-1]):
        rows.pop()
    width = max((len(r) for r in rows), default=0)
    return [r + [""] * (width - len(r)) for r in rows]


class _Semicolon(csv.excel):
    delimiter = ";"


def _csv(path: Path) -> list[list[str]]:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = _Semicolon if sample.count(";") > sample.count(",") else csv.excel      # the Italian (and much of Europe's) Excel writes ';'

    return [list(r) for r in csv.reader(io.StringIO(text), dialect)]


def _ods(path: Path, sheet: str | None) -> list[list[str]]:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("content.xml"))
    t = "{%s}" % NS_ODS["table"]
    o = "{%s}" % NS_ODS["office"]
    tables = root.findall(".//table:table", NS_ODS)
    if not tables:
        return []
    tab = next((x for x in tables if x.get(t + "name") == sheet), None) if sheet else tables[0]
    if tab is None:
        raise ValueError(_("no sheet '{sheet}' in {name}").format(sheet=sheet, name=path.name))
    rows = []
    for row in tab.iter(t + "table-row"):
        cells = []
        for c in row:
            if c.tag not in (t + "table-cell", t + "covered-table-cell"):
                continue
            n = int(c.get(t + "number-columns-repeated", "1"))
            vt = c.get(o + "value-type")
            if vt in ("float", "percentage", "currency"):
                val = c.get(o + "value") or ""
                val = re.sub(r"\.0+$", "", val) if re.fullmatch(r"-?\d+\.0+", val) else val
            elif vt == "date":
                val = c.get(o + "date-value") or ""
            elif vt == "boolean":
                val = c.get(o + "boolean-value") or ""
            else:
                val = "\n".join("".join(p.itertext()) for p in c.findall("text:p", NS_ODS))
            cells += [val] * min(n, MAX_REPEAT)
        while cells and not cells[-1]:
            cells.pop()
        rep = int(row.get(t + "number-rows-repeated", "1"))
        rows += [cells] * (min(rep, MAX_REPEAT) if cells else min(rep, 1))
    return rows


def _col(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def _xlsx(path: Path, sheet: str | None) -> list[list[str]]:
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(NS_X + "si"):
                shared.append("".join(x.text or "" for x in si.iter(NS_X + "t")))
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        sheets = [(s.get("name"), s.get(NS_R + "id")) for s in wb.iter(NS_X + "sheet")]
        rels = {}
        if "xl/_rels/workbook.xml.rels" in names:
            for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")):
                rels[r.get("Id")] = r.get("Target")
        pick = next((s for s in sheets if s[0] == sheet), None) if sheet else (sheets[0] if sheets else None)
        if pick is None:
            raise ValueError(_("no sheet '{sheet}' in {name}").format(sheet=sheet, name=path.name))
        target = rels.get(pick[1], "worksheets/sheet1.xml").lstrip("/")
        target = target if target.startswith("xl/") else "xl/" + target
        ws = ET.fromstring(z.read(target))
    rows: dict[int, dict[int, str]] = {}
    for r in ws.iter(NS_X + "row"):
        ri = int(r.get("r", len(rows) + 1)) - 1
        for c in r.iter(NS_X + "c"):
            ref, typ = c.get("r") or "", c.get("t")
            v = c.find(NS_X + "v")
            if typ == "s" and v is not None:
                val = shared[int(v.text)]
            elif typ == "inlineStr":
                val = "".join(x.text or "" for x in c.iter(NS_X + "t"))
            else:
                val = (v.text or "") if v is not None else ""
                if re.fullmatch(r"-?\d+\.0+", val):
                    val = val.split(".")[0]
            rows.setdefault(ri, {})[_col(ref) if ref else len(rows.get(ri, {}))] = val
    out = []
    for ri in range(max(rows, default=-1) + 1):
        cells = rows.get(ri, {})
        out.append([cells.get(ci, "") for ci in range(max(cells, default=-1) + 1)])
    return out
