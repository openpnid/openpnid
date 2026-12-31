"""0.17.4 (point 97 of the list): the page Lists — every list of the project to look at in the browser and to download as .ods or .csv,
one at a time or all together in a .zip. Reached from the menu and from the tile Lists of the dashboard.

Everything here is made at that moment from the database (lists_export.py, the same sheets as the .ods documents): nothing is written
in the project folder and the database is not touched, so a person who may only read can look and download too. The files of the
folder are made by the buttons of the tile Lists (Regenerate the red ones); their dot and date are shown here as there.
"""

from __future__ import annotations

from html import escape
from urllib.parse import quote

from .. import lists_export as lx
from ..i18n import _

E = lambda s: escape(str(s if s is not None else ""), quote=True)        # noqa: E731
FILE_SUFFIXES = (".ods", ".odt", ".pdf", ".csv", ".zip", ".json", ".xml", ".txt")
ODS_TYPE = "application/vnd.oasis.opendocument.spreadsheet"
CSV_TYPE = "text/csv; charset=utf-8"


def _states(db) -> dict:
    from . import cards
    from .models import Models
    return cards.list_states(db, Models(db).files)


def page(db) -> str:
    states = _states(db)
    tips = {"old": _("the file in the project folder is older than its models (Regenerate on the tile Lists)"),
            "none": _("no file in the project folder yet"), "": _("the file in the project folder is up to date")}
    rows = []
    for lid in lx.IDS:
        cls, when = states.get(lid, ("none", ""))
        rows.append(f"<tr><td><span class='dot {cls}' title='{E(tips.get(cls, ''))}'></span> <a href='/lists/{lid}'>{E(lx.label(lid))}</a></td>"
                    f"<td class='k'>{E(when)}</td>"
                    f"<td><a class='btn' href='/lists/{lid}'>{E(_('View'))}</a> <a class='btn sec' href='/lists/{lid}.ods'>ODS</a> "
                    f"<a class='btn sec' href='/lists/{lid}.csv'>CSV</a></td></tr>")
    files = []
    for fid, _lb, _key, _default in lx.FILES_ONLY:
        folder = lx.file_folder(db, fid)
        found = [p for p in sorted(folder.rglob("*")) if p.is_file() and p.suffix.lower() in FILE_SUFFIXES
                 and not p.name.startswith((".", "~"))] if folder.is_dir() else []
        links = " · ".join(f"<a href='/lists/file/{quote(p.relative_to(db.root).as_posix())}'>{E(p.relative_to(folder).as_posix())}</a>"
                           for p in found[:40]) or E(_("none yet: the buttons Datasheets and RFQ of the tile Lists write them"))
        more = f" {E(_('… and {n} more').format(n=len(found) - 40))}" if len(found) > 40 else ""
        files.append(f"<tr><td>{E(lx.label(fid))}</td><td colspan='2'>{links}{more}</td></tr>")
    return (f"<p class='help'>{E(_('Every list of the project, made now from the database: View shows it in the browser (filter and sort the columns), ODS and CSV download it. A list with several sheets gives one CSV per sheet, together in a .zip. Nothing is written in the project folder: the files there are made by the buttons of the tile Lists, and the dot says whether they are up to date. CSV: UTF-8, separator ; and decimal point.'))}</p>"
            f"<p>{E(_('Export all:'))} <a class='btn' href='/lists/all-ods.zip'>{E(_('ODS (.zip)'))}</a> "
            f"<a class='btn' href='/lists/all-csv.zip'>{E(_('CSV (.zip)'))}</a> · <a href='/'>{E(_('tile Lists of the dashboard'))}</a></p>"
            f"<table class='stick1'><thead><tr><th>{E(_('List'))}</th><th>{E(_('File in the folder'))}</th><th></th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table>"
            f"<h2>{E(_('Datasheets and RFQ packages'))}</h2><table><tbody>{''.join(files)}</tbody></table>")


def view(app, db, lid: str, sheet: str = "") -> str:
    sheets = lx.book(db, lid).build()
    if not sheets:
        return f"<p>{E(_('This list has no sheet.'))}</p>"
    i = int(sheet) if sheet.isdigit() and int(sheet) < len(sheets) else 0
    tabs = " ".join((f"<b>{E(sh.name)}</b>" if n == i else f"<a href='/lists/{lid}?sheet={n}'>{E(sh.name)}</a>") for n, sh in enumerate(sheets))
    head, rows = lx.table(sheets[i])
    shown = [[lx._text(v) for v in r] for r in rows]
    csvs = " ".join(f"<a class='btn sec' href='/lists/{lid}.csv?sheet={n}'>{E(_('CSV {sheet}').format(sheet=sh.name))}</a>" for n, sh in enumerate(sheets))
    zipped = f" <a class='btn sec' href='/lists/{lid}.csv'>{E(_('every sheet as CSV (.zip)'))}</a>" if len(sheets) > 1 else ""
    top = (f"<p><a href='/lists'>{E(_('Lists'))}</a> · {E(_('sheets:'))} {tabs}</p>"
           f"<p><a class='btn' href='/lists/{lid}.ods'>ODS</a> {csvs}{zipped}</p>")
    if not head and not shown:
        return top + f"<p class='k'>{E(_('Nothing in this sheet yet.'))}</p>"
    return top + f"<p class='k'>{E(_('{n} row(s)').format(n=len(shown)))}</p>" + app.table("lst", head or [""] * len(shown[0]), shown)


def download(db, lid: str, kind: str, sheet: str = "") -> tuple[bytes, str, str] | None:
    """(data, content type, file name) of one list as .ods, or as .csv (one sheet: ?sheet=n, or the only one; else a .zip of all)."""
    if lid not in lx.IDS:
        return None
    b = lx.book(db, lid)
    sheets = b.build()
    stem = lx.ods_path(db, lid).stem
    if kind == "ods":
        return b.to_bytes(sheets), ODS_TYPE, f"{stem}.ods"
    files = lx.csv_files(db, lid, sheets)
    if sheet.isdigit() and int(sheet) < len(sheets):
        name = list(files)[int(sheet)]
        return files[name], CSV_TYPE, name
    if len(files) == 1:
        name = next(iter(files))
        return files[name], CSV_TYPE, name
    return lx.zip_bytes(files), "application/zip", f"{stem}-csv.zip"


def download_all(db, kind: str) -> tuple[bytes, str, str]:
    code = db.scalar("SELECT code FROM project") or "PRJ"
    files = {}
    for lid in lx.IDS:
        b = lx.book(db, lid)
        sheets = b.build()
        if kind == "ods":
            files[lx.ods_path(db, lid).name] = b.to_bytes(sheets)
        else:
            files.update(lx.csv_files(db, lid, sheets))
    return lx.zip_bytes(files), "application/zip", f"{code}-lists-{kind}.zip"


def project_file(db, rel: str):
    """A file of the datasheets or the RFQ packages, only inside their folders (else None)."""
    p = (db.root / rel).resolve()
    for fid, _lb, _key, _default in lx.FILES_ONLY:
        folder = lx.file_folder(db, fid).resolve()
        try:
            p.relative_to(folder)
        except ValueError:
            continue
        if p.is_file() and p.suffix.lower() in FILE_SUFFIXES:
            return p
    return None
