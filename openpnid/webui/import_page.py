"""0.16.15 (point 89, step 3): the page Import from a file — an importer of an active plugin reads a file of this computer (a PDF, an
image, the file of another tool) into a proposal; Read shows what it would add, Import writes it through the operation file_import,
every value proposed. The file is named by its path on this computer, or (0.17.1, decision of 30/12) chosen in the browser and uploaded:
the copy goes into 01_documents/imports of the project, with the date in front of its name, and is read from there."""

from __future__ import annotations

import re
import time
from html import escape as E
from pathlib import Path
from urllib.parse import quote

from .. import ops, plugins
from ..i18n import _


def page(db, values: dict | None = None, result: dict | None = None, error: str = "") -> str:
    values = values or {}
    rows = [(name, r) for name, specs in plugins.importers().items() for r in specs]
    out = [f"<p class='help'>{E(_('An importer is a plugin that reads a drawing — a PDF, an image, the file of another tool — and writes what it finds as DEXPI 2.0.1, the open exchange standard. OpenPnID reads that DEXPI as a proposal: Read shows what it would add, Import writes it into the model files of a unit. Every value it brings is proposed, until a person confirms it. A DEXPI file of another tool is read on the page DEXPI.'))} "
           f"<a href='/dexpi'>DEXPI</a> · <a href='/help/plugins'>{E(_('Plugins'))}</a></p>"]
    if error:
        out.append(f"<div class='banner' style='background:#fdecea;border-color:#a33e03'>{E(error)}</div>")
    if not rows:
        out.append(f"<p>{E(_('No active plugin offers an importer on this computer. Install one and activate it in Settings › Plugins (the help, chapter Plugins, says how); then restart the dashboard.'))}</p>")
        return "".join(out)
    sel = values.get("importer", "")
    iopts = "".join(f"<option value='{E(name)}:{E(r['name'])}'{' selected' if sel == name + ':' + r['name'] else ''}>[{E(name)}] {E(r['title'])}"
                    f"{(' — ' + E(', '.join(r['extensions']))) if r['extensions'] else ''}</option>" for name, r in rows)
    units = db.rows("SELECT c.code || u.code AS full, u.name FROM unit u JOIN cell c ON c.id = u.cell_id ORDER BY full")
    uopts = "".join(f"<option value='{E(u['full'])}'{' selected' if values.get('unit') == u['full'] else ''}>{E(u['full'])} {E(u['name'])}</option>" for u in units)
    if not units:
        out.append(f"<p>{E(_('The project has no unit yet: add one in the BFD model first — the objects read go into a unit.'))}</p>")
    out.append(f"<form method='post' action='/import-file' enctype='multipart/form-data'><table class='nodt'>"
               f"<tr><td>{E(_('importer'))}</td><td><select name='importer' style='width:auto'>{iopts}</select></td></tr>"
               f"<tr><td>{E(_('file on this computer'))}</td><td><input type='text' name='file' value='{E(values.get('file', ''))}' placeholder='/home/…/drawing.pdf' style='max-width:560px'></td></tr>"
               f"<tr><td>{E(_('or upload it'))}</td><td><input type='file' name='upload'> <span class='help'>{E(_('a copy goes into 01_documents/imports of the project and is read from there'))}</span></td></tr>"
               f"<tr><td>{E(_('into the unit'))}</td><td><select name='unit' style='width:auto'>{uopts}</select></td></tr></table>"
               f"<button class='btn' name='go' value='read'>{E(_('Read'))}</button> "
               f"<span class='help'>{E(_('the importer reads the file; nothing of the project changes'))}</span>")
    if result is not None:
        data = result.get("data") or {}
        out.append(f"<h2>{E(_('What it would add'))}</h2>")
        if data.get("reading"):
            out.append(f"<p class='k'>{E(_('the reading of the plugin'))}: {E(data['reading'])}</p>")
        out.append("<ul>" + "".join(f"<li>{E(c)}</li>" for c in result.get("changes") or []) + "</ul>")
        notes = list(data.get("notes") or []) + list(result.get("warnings") or [])
        if notes:
            out.append("<ul>" + "".join(f"<li class='k'>{E(n)}</li>" for n in notes) + "</ul>")
        out.append(f"<p><button class='btn' name='go' value='import'>{E(_('Import into the model files'))}</button> "
                   f"<span class='help'>{E(_('writes the PFD model of the unit, the battery limits and the lines, and loads them; every value is proposed'))}</span></p>")
    out.append("</form>")
    return "".join(out)


def save_upload(root, name: str, data: bytes) -> Path:
    """0.17.1: an uploaded file kept in 01_documents/imports of the project, as AAAAMMGG_HHMM_<name> (never over another)."""
    import json
    cfg = json.loads((Path(root) / "project.json").read_text(encoding="utf-8"))
    folder = Path(root) / (cfg.get("paths") or {}).get("documents", "01_documents") / "imports"
    folder.mkdir(parents=True, exist_ok=True)
    clean = re.sub(r"[^\w.\- ]+", "_", Path(name.replace("\\", "/")).name).strip(" ._") or "upload"
    target, n = folder / f"{time.strftime('%Y%m%d_%H%M')}_{clean}", 2
    while target.exists():
        target, n = folder / f"{time.strftime('%Y%m%d_%H%M')}_{n}_{clean}", n + 1
    target.write_bytes(data)
    return target


def post(app, user: str, form: dict, uploads: dict | None = None) -> tuple[str | None, str]:
    """(html of the page, '') to show it again, or (None, url) to go to after an import."""
    from ..db import ProjectDB
    values = {k: (form.get(k) or "").strip() for k in ("importer", "file", "unit")}
    up = (uploads or {}).get("upload")
    if up and up[1]:                                     # 0.17.1: the file chosen in the browser wins over the path
        values["file"] = save_upload(app.root, up[0] or "upload", up[1]).as_posix()
    plugin, _sep, importer = values["importer"].partition(":")
    params = {"plugin": plugin, "importer": importer, "file": values["file"], "unit": values["unit"]}
    go = form.get("go") or "read"
    res = ops.run(app.root, "file_import", params, actor=user or None, preview=(go != "import"))
    db = ProjectDB(app.root)
    try:
        if not res.get("ok"):
            return page(db, values, error=str((res.get("error") or {}).get("message") or "?")), ""
        if go != "import":
            return page(db, values, res), ""
    finally:
        db.con.close()
    app.state.flash = ("\n".join(list(res.get("changes") or [])[-1:] + list(res.get("warnings") or [])), True)
    url = "/import-file?done=" + quote(values["file"])    # i18n: skip
    return None, url
