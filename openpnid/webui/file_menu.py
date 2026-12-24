"""0.15.131 (IDEA 75): the menu File of the dashboard — New project…, Open project…, Recent projects ▸, Create a fork…, Close project —
and the panel of the folders drawn by OpenPnID (the file picker of a browser does not give the server a path): it lists the folders of
the computer, marks those with project.json, makes a New folder, and chooses where a project is opened, created or forked."""

from __future__ import annotations

import html
import os
from pathlib import Path
from urllib.parse import quote

from .. import project as prj
from ..i18n import _

E = html.escape
PURPOSES = ("open", "new", "fork")
CSS = ("details.filemenu{position:relative;display:inline-block}details.filemenu>summary{list-style:none;cursor:pointer;font-weight:bold;"
       "border:1px solid rgba(255,255,255,.7);border-radius:3px;padding:0 7px}details.filemenu>summary::-webkit-details-marker{display:none}"
       "details.filemenu .fm{position:absolute;top:22px;left:0;z-index:50;background:#fff;color:#17222a;border:1px solid #9aa7b0;border-radius:4px;"
       "box-shadow:0 3px 8px rgba(0,0,0,.2);min-width:230px;padding:4px 0}details.filemenu .fm a,details.filemenu .fm button{display:block;width:100%;"
       "text-align:left;color:#17222a;font-weight:normal;padding:4px 12px;background:none;border:0;font:inherit;font-size:13px;cursor:pointer;"
       "text-decoration:none;box-sizing:border-box}details.filemenu .fm a:hover,details.filemenu .fm button:hover{background:#e8f4fb}"
       "details.filemenu .fm hr{border:0;border-top:1px solid #e1e8ec;margin:3px 0}details.filemenu .fm .sub{padding-left:10px;font-size:12px}"
       "details.filemenu .fm .lbl{color:#5a6a75;font-size:11px;padding:2px 12px;text-transform:uppercase;letter-spacing:.05em}")


def recent(limit: int = 8, skip: str = "") -> list[dict]:
    rows = [r for r in prj.list_projects() if r["exists"] and r["code"] != skip]
    rows.sort(key=lambda r: r.get("last_opened") or "", reverse=True)
    return rows[:limit]


def menu(code: str | None = None) -> str:
    """The menu File: in the header of every page of a project (code given) and of the page Projects."""
    items = [f"<a href='/folders?for=new'>{E(_('New project…'))}</a>", f"<a href='/folders?for=open'>{E(_('Open project…'))}</a>"]
    rec = recent(skip=code or "")
    if rec:
        items.append(f"<div class='lbl'>{E(_('Recent projects'))}</div>")
        items += [f"<a class='sub' href='/p/{quote(r['code'])}/' title='{E(r['path'])}'>{E(r['project_code'])} — {E(r['name'])}</a>" for r in rec]
    if code:
        items.append("<hr>")
        items.append(f"<a href='/p/{quote(code)}/save-as' title='{E(_('an independent copy of the project; the original does not change'))}'>{E(_('Create a fork…'))}</a>")
        items.append(f"<form method='post' action='/close-project' style='margin:0'><input type='hidden' name='code' value='{E(code)}'>"
                     f"<button title='{E(_('this computer no longer has it open; back to the projects'))}'>{E(_('Close project'))}</button></form>")
    return f"<style>{CSS}</style><details class='filemenu'><summary>{E(_('File'))}</summary><div class='fm'>{''.join(items)}</div></details>"


def _start() -> Path:
    return Path.home()


def listing(path: str | None) -> tuple[Path, list[dict], str]:
    """(folder, [{name, path, project}], error) — the subfolders of a folder (hidden ones left out), the folders with project.json marked."""
    err = ""
    folder = Path(path).expanduser() if path else _start()
    try:
        folder = folder.resolve()
        if not folder.is_dir():
            err = _("{folder} is not a folder").format(folder=folder)
            folder = _start()
    except OSError as e:
        err, folder = str(e), _start()
    rows = []
    try:
        for d in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            if d.name.startswith(".") or not d.is_dir():
                continue
            try:
                is_prj = (d / prj.PROJECT_FILE).is_file()
            except OSError:
                is_prj = False
            rows.append({"name": d.name, "path": d.as_posix(), "project": is_prj})
    except OSError as e:
        err = _("{folder} cannot be read: {error}").format(folder=folder, error=e)
    return folder, rows, err


def roots() -> list[Path]:
    """Where to start: the home folder, the drives of Windows."""
    out = [Path.home()]
    if os.name == "nt":
        for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
            p = Path(f"{letter}:/")
            if p.exists():
                out.append(p)
    else:
        out.append(Path("/"))
    return out


def panel(path: str | None, purpose: str, code: str = "", error: str = "", made: str = "") -> str:
    """The panel of the folders. purpose: open (choose a folder with project.json), new (the folder of a new project), fork (the folder
    in which the copy is made: a new folder inside it, named after the code of the copy)."""
    purpose = purpose if purpose in PURPOSES else "open"
    folder, rows, err = listing(path)
    q = f"&for={purpose}" + (f"&code={quote(code)}" if code else "")
    head = {"open": _("Open project: go to the folder of the project (marked ★) and press Open."),
            "new": _("New project: go to the folder where the project goes, make a New folder for it, then Choose this folder."),
            "fork": _("Create a fork: an independent copy of the project, the original does not change. Go to the folder where the copy goes "
                      "and press Choose this folder: the copy is made in a new folder inside it, named after its code.")}[purpose]
    out = [f"<p class='help'>{E(head)}</p>"]
    for msg, ok in ((error or err, False), (made, True)):
        if msg:
            style = "background:#eaf6e6;border-color:#18a303" if ok else "background:#fdecea;border-color:#a33e03"
            out.append(f"<div class='banner' style='{style}'>{E(msg)}</div>")
    crumbs, acc = [], None
    for part in folder.parts:
        acc = Path(part) if acc is None else acc / part
        crumbs.append(f"<a href='/folders?path={quote(acc.as_posix())}{q}'>{E(part)}</a>")
    starts = " · ".join(f"<a href='/folders?path={quote(r.as_posix())}{q}'>{E(str(r))}</a>" for r in roots())
    out.append(f"<p><b>{' › '.join(crumbs)}</b> <span class='help'>({E(_('start from'))} {starts})</span></p>")
    up = folder.parent if folder.parent != folder else None
    trs = []
    if up:
        trs.append(f"<tr><td colspan='2'><a href='/folders?path={quote(up.as_posix())}{q}'>&uarr; {E(_('up'))}</a></td></tr>")
    for r in rows:
        star = " ★" if r["project"] else ""
        act = ""
        if r["project"] and purpose == "open":
            act = (f"<form class='inline' method='post' action='/open'><input type='hidden' name='path' value='{E(r['path'])}'>"
                   f"<button class='btn'>{E(_('Open'))}</button></form>")
        trs.append(f"<tr><td><a href='/folders?path={quote(r['path'])}{q}'>📁 {E(r['name'])}</a><b>{star}</b></td><td>{act}</td></tr>")
    if not rows:
        trs.append(f"<tr><td colspan='2' class='help'>{E(_('no folders here'))}</td></tr>")
    out.append(f"<table style='min-width:480px'>{''.join(trs)}</table>")
    out.append(f"<form method='post' action='/folders/new' style='margin-top:10px'><input type='hidden' name='parent' value='{E(folder.as_posix())}'>"
               f"<input type='hidden' name='for' value='{E(purpose)}'><input type='hidden' name='code' value='{E(code)}'>"
               f"<input type='text' name='name' placeholder='{E(_('name of the new folder'))}' style='max-width:260px'> "
               f"<button class='btn sec'>{E(_('New folder'))}</button></form>")
    if purpose == "open" and (folder / prj.PROJECT_FILE).is_file():
        out.append(f"<form method='post' action='/open' style='margin-top:10px'><input type='hidden' name='path' value='{E(folder.as_posix())}'>"
                   f"<button class='btn'>{E(_('Open this project'))}</button></form>")
    elif purpose == "new":
        out.append(f"<p style='margin-top:10px'><a class='btn' href='/projects?path={quote(folder.as_posix())}#new'>{E(_('Choose this folder'))}</a></p>")
    elif purpose == "fork" and code:
        out.append(f"<p style='margin-top:10px'><a class='btn' href='/p/{quote(code)}/save-as?parent={quote(folder.as_posix())}'>{E(_('Choose this folder'))}</a></p>")
    return "".join(out)


def new_folder(parent: str, name: str) -> Path:
    """Makes a folder inside `parent`. Raises ValueError with a sentence for a person."""
    name = (name or "").strip()
    if not name or name in (".", "..") or any(c in name for c in '/\\:*?"<>|') or name.startswith("."):
        raise ValueError(_("folder name '{name}': letters, digits, spaces, '-', '_' and '.', not starting with a dot").format(name=name))
    base = Path(parent).expanduser().resolve()
    if not base.is_dir():
        raise ValueError(_("{folder} is not a folder").format(folder=base))
    target = base / name
    if target.exists():
        raise ValueError(_("{folder} already exists").format(folder=target))
    target.mkdir()
    return target
