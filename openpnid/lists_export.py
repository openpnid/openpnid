"""0.17.4 (point 97 of the list): the lists of a project to look at and to take away — in the browser, as .ods and as .csv.

One source of rows and columns: the sheets of the .ods books (ods_export.py). The view of the page Lists, the .csv files and the
.ods documents are made from the same `build()`, so they cannot disagree.

  LISTS            the lists, in the order of the page: id (the action of the tile Lists that writes its .ods), label, book
  book(db, lid)    the OdsBook of a list
  ods_path(...)    where its .ods is written (the same place as the commands openpnid tags --ods, io --ods …)
  table(sheet)     (header, rows) of a sheet: the rows from the first header row on (the title rows above it are left out)
  csv_bytes(...)   a sheet as CSV: UTF-8 with BOM, separator ';', raw values (cached results of formulas), decimal point '.';
                   a text that begins with = + - @ (or a tab / carriage return) gets a leading ' so that a spreadsheet does
                   not run it as a formula — numbers, also negative, are written as they are
  csv_files(...)   {file name: bytes} of every sheet of a list; zip_bytes({name: bytes}) packs them

Looking at a list or exporting it never writes to the database: the fingerprints of completed documents do not change.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path

from .i18n import N_, _

# id, label, book class in ods_export, folder key in project.json paths (default), file name after the project code
LISTS = (
    ("equipment", N_("Equipment"), "EquipmentListODS", "equipment_list", "04_lists/equipment_list", "EL-001"),
    ("motors", N_("Motors"), "MotorListODS", "motor_list", "04_lists/motor_list", "ML-001"),
    ("io", N_("I/O (signal list)"), "IOListODS", "io_list", "04_lists/io_list", "IO-001"),
    ("nozzles", N_("Nozzles"), "NozzleListODS", "nozzle_list", "04_lists/nozzle_list", "NL-001"),
    ("lines", N_("Lines"), "LineListODS", "line_list", "04_lists/line_list", "LL-001"),
    ("streams", N_("Streams"), "StreamListODS", "stream_list", "04_lists/stream_list", "STR-001"),
    ("utilities", N_("Utilities"), "UtilityListODS", "utility_list", "04_lists/utility_list", "UTL-001"),
    ("tieins", N_("Tie-ins"), "TieInsODS", "tie_ins", "04_lists/tie_ins", "TI-001"),
    ("safety", N_("Safety parameters"), "SafetyListODS", "lists/safety", "04_lists/safety", "SP-001"),
    ("ce", N_("Cause & effect (interlocks)"), "InterlockODS", "interlock_list", "04_lists/interlock_list", "CE-001"),
)
IDS = tuple(x[0] for x in LISTS)
FILES_ONLY = (("datasheets", N_("Datasheets"), "datasheets", "04_lists/datasheets"), ("rfq", N_("RFQ packages"), "rfq", "04_lists/rfq"))
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
NUMBER = re.compile(r"^[+-]?(\d+([.,]\d*)?|[.,]\d+)([eE][+-]?\d+)?$")


def label(lid: str) -> str:
    names = {x[0]: x[1] for x in LISTS + FILES_ONLY}
    name = names.get(lid, lid)                          # marked with N_ above
    return _(name)


def spec(lid: str) -> tuple:
    for x in LISTS:
        if x[0] == lid:
            return x
    raise KeyError(lid)


def book(db, lid: str):
    from . import ods_export
    return getattr(ods_export, spec(lid)[2])(db)


def _folder(db, key: str, default: str) -> Path:
    paths = db.config.get("paths", {})
    if "/" in key:                                    # 'lists/safety': a folder under the folder of the lists
        base, sub = key.split("/", 1)
        return db.root / paths.get(base, "04_lists") / sub
    return db.root / paths.get(key, default)


def ods_path(db, lid: str) -> Path:
    _id, _lb, _cls, key, default, stem = spec(lid)
    code = db.scalar("SELECT code FROM project") or "PRJ"
    return _folder(db, key, default) / f"{code}-{stem}.ods"


def file_folder(db, lid: str) -> Path:
    """The folder of the files of a list without a book (datasheets, RFQ packages)."""
    for fid, _lb, key, default in FILES_ONLY:
        if fid == lid:
            return _folder(db, key, default)
    raise KeyError(lid)


def _value(cell):
    if cell is None:
        return ""
    v = cell[0]
    if isinstance(v, tuple):                          # formula: its cached result
        v = v[2] if len(v) > 2 else ""
    return v


def _text(v) -> str:
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() and abs(v) < 1e15 else repr(v)
    return "" if v is None else str(v)


def table(sheet) -> tuple[list[str], list[list]]:
    """(header, rows) of a sheet: the header is the first row with a header cell; the rows below it as they are (raw values)."""
    rows = sheet.rows
    start = next((i for i, r in enumerate(rows) if any(c is not None and c[1] == "head" for c in r)), None)
    if start is None:
        body = [[_value(c) for c in r] for r in rows]
        return [], [r for r in body if any(_text(v) for v in r)]
    head = [_text(_value(c)) for c in rows[start]]
    body = [[_value(c) for c in r] for r in rows[start + 1:]]
    body = [r for r in body if any(_text(v) for v in r)]
    width = max([len(head)] + [len(r) for r in body]) if body or head else 0
    head += [""] * (width - len(head))
    return head, [r + [""] * (width - len(r)) for r in body]


def safe(v) -> str:
    """A value for a CSV cell: numbers as they are, a text that a spreadsheet would run as a formula with a leading '."""
    s = _text(v)
    if not isinstance(v, (int, float)) and s.startswith(FORMULA_START) and not NUMBER.match(s.strip()) and s.strip() not in ("-", "—"):
        return "'" + s
    return s


def csv_bytes(sheet) -> bytes:
    head, rows = table(sheet)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    if head:
        w.writerow([safe(h) for h in head])
    for r in rows:
        w.writerow([safe(v) for v in r])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("_") or "sheet"


def csv_files(db, lid: str, sheets=None) -> dict[str, bytes]:
    """{file name: CSV} of every sheet of a list (sheets: the built sheets, when the caller has them already)."""
    sheets = book(db, lid).build() if sheets is None else sheets
    stem = ods_path(db, lid).stem
    return {f"{stem}-{_slug(sh.name)}.csv": csv_bytes(sh) for sh in sheets}


def zip_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def write_csv(db, lid: str, folder: Path | None = None) -> list[Path]:
    """The command line (--csv): the CSV of every sheet next to the .ods of the list (or into folder). Returns the files."""
    folder = folder or ods_path(db, lid).parent
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for name, data in csv_files(db, lid).items():
        p = folder / name
        p.write_bytes(data)
        out.append(p)
    return out
