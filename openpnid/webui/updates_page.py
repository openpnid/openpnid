"""0.15.127 (point 83): the updates in the dashboard — the question at every start, the strip of a new version, the page /updates
(check, what's new, Update, Back), the answers. The logic is in openpnid/updates.py; nothing here runs by itself."""

from __future__ import annotations

import html
import re

from .. import __version__
from .. import updates as up
from ..i18n import _

E = html.escape
QUIET = "background:#eef5fb;border-color:#2c6fa8"


def _back_field(back: str) -> str:
    return f"<input type='hidden' name='back' value='{E(back or '/')}'>"


def safe_back(back: str) -> str:
    """A place of this dashboard to go back to (never another site)."""
    back = str(back or "/")
    back = re.sub(r"^https?://[^/]+", "", back)
    return back if back.startswith("/") and not back.startswith("//") else "/"


def banner(back: str = "/") -> str:
    """The lines at the top of every page: the question, the result of a check, a new version, an update done."""
    st = up.STATE
    out = []
    if st.updated_from and not st.updated_seen:                  # 0.15.128 (point 51): the notes since the version of before
        out.append(f"<div class='banner' style='background:#eaf6e6;border-color:#18a303'><form class='inline' method='post' action='/updates/answer'>{_back_field(back)}"
                   f"<b>{E(_('OpenPnID was updated from {old} to {new}').format(old=st.updated_from, new=__version__))}</b>: "
                   f"<a href='/updates#whats-new'>{E(_('what is new'))}</a> "
                   f"<button class='btn sec' name='answer' value='seen' title='{E(_('close'))}'>&times;</button></form></div>")
    if st.done:
        out.append(f"<div class='banner' style='background:#eaf6e6;border-color:#18a303'>{E(st.done)}</div>")
    if st.asking and st.answer is None:
        out.append(f"<div class='banner' style='{QUIET}'><form class='inline' method='post' action='/updates/answer'>{_back_field(back)}"
                   f"<b>{E(_('Check for updates?'))}</b> <span class='help'>{E(_('reads the list of releases on GitHub; nothing of your projects is sent'))}</span> "
                   f"<button class='btn' name='answer' value='yes'>{E(_('Yes'))}</button> "
                   f"<button class='btn sec' name='answer' value='no'>{E(_('No'))}</button> "
                   f"<button class='btn sec' name='answer' value='close' title='{E(_('close: no, for this time'))}'>&times;</button></form>"
                   f"<div class='help' style='margin-top:3px'>{E(_('Tired of answering? Choose once in Settings › This computer.'))}</div></div>")
    r = st.result
    if r and r.get("newer") and not st.done:
        out.append(f"<div class='banner' style='background:#fff6e0;border-color:#a37b03'><b>{E(_('Version {v} is out').format(v=r['latest']))}</b>: "
                   f"<a href='/updates'>{E(_('what is new'))}</a> · <a class='btn' href='/updates'>{E(_('Update'))}</a></div>")
    elif st.answer == "yes" and not st.checking and not st.said:
        if r and not r.get("newer"):
            out.append(f"<div class='banner' style='{QUIET}'>{E(_('OpenPnID is up to date ({v}).').format(v=__version__))}</div>")
            st.said = True
        elif st.error:
            out.append(f"<div class='banner' style='background:#fdecea;border-color:#a33e03'>{E(_('Update check: {error}').format(error=st.error))} "
                       f"<a href='/updates'>{E(_('Updates'))}</a></div>")
            st.said = True
    return "".join(out)


def _md(text: str) -> str:
    from . import help as helpmod
    try:
        return helpmod.render(text)[0]
    except Exception:  # noqa: BLE001 — the notes as plain text rather than an error
        return f"<pre style='white-space:pre-wrap'>{E(text)}</pre>"


def public_changelog() -> str:
    """The changelog for the user in the program folder: public/overlay/CHANGELOG.md of a clone of the development repository, else
    CHANGELOG.md (the public repository and its archives). '' when there is none."""
    folder = up.program_folder()
    for f in (folder / "public" / "overlay" / "CHANGELOG.md", folder / "CHANGELOG.md"):
        try:
            return f.read_text(encoding="utf-8")
        except OSError:
            continue
    return ""


def notes_between(old: str | None, new: str = __version__, text: str | None = None) -> list[tuple[str, str]]:
    """[(version, notes)] of the versions after `old` up to `new`, newest first (only `new` when old is None)."""
    text = public_changelog() if text is None else text
    out = []
    for m in re.finditer(r"^## +v?(\d+(?:\.\d+)+)\b[^\n]*\n(.*?)(?=^## |\Z)", text, re.M | re.S):
        v = m[1]
        if up.version_key(v) > up.version_key(new):
            continue
        if old is None and v != new:
            continue
        if old is not None and up.version_key(v) <= up.version_key(old):
            continue
        out.append((v, m[2].strip()))
    return out


def local_whats_new(version: str = __version__) -> str:
    """The notes of this version in the changelog for the user, '' when there is none."""
    rows = notes_between(None, version)
    return rows[0][1] if rows else ""


def page(admin: bool = True) -> str:
    """GET /updates: this version, the choice of this computer, Check now, the new version with its notes, Update, Back."""
    st = up.STATE
    kind = up.install_kind()
    kinds = {"clone": _("a clone of the repository (Update runs git pull)"),
             "folder": _("a folder unpacked from an archive (Update downloads the release archive and checks it)"),
             "package": _("a package installed by pip (Update is not done here)")}
    out = [f"<p>{E(_('This program: OpenPnID {v}, {kind} — {folder}').format(v=__version__, kind=kinds.get(kind, kind), folder=up.program_folder()))}</p>",
           f"<p>{E(_('On this computer: {choice}.').format(choice=up.choice_label(up.choice())))} <a href='/projects'>{E(_('Projects'))}</a> · "
           f"{E(_('change it in Settings › This computer of a project'))}</p>"]
    out.append(f"<form method='post' action='/updates/check'>{_back_field('/updates')}<button class='btn'>{E(_('Check for updates'))}</button> "
               f"<span class='help'>{E(_('reads the latest release on GitHub; nothing of your projects is sent'))}</span></form>")
    if st.checking:
        out.append(f"<p>{E(_('Checking…'))}</p>")
    if st.error:
        out.append(f"<div class='banner' style='background:#fdecea;border-color:#a33e03'>{E(_('Update check: {error}').format(error=st.error))}</div>")
    r = st.result
    if r:
        if r.get("newer"):
            out.append(f"<h2>{E(_('Version {v} is out').format(v=r['latest']))}</h2>")
            if r.get("published"):
                out.append(f"<p class='help'>{E(_('published {date}').format(date=r['published']))} — <a href='{E(r['url'])}' target='_blank' rel='noopener'>{E(r['url'])}</a></p>")
            out.append(f"<h3>{E(_('What is new'))}</h3>" + (_md(r["notes"]) if r.get("notes") else f"<p>{E(_('The release has no notes.'))}</p>"))
            if admin and kind != "package":
                out.append(f"<form method='post' action='/updates/apply' onsubmit=\"return confirm('{E(_('Update OpenPnID to {v} and restart the dashboard? The version of now is kept to go back.').format(v=r['latest']))}')\">"
                           f"<input type='hidden' name='version' value='{E(r['latest'])}'><button class='btn'>{E(_('Update'))}</button> "
                           f"<span class='help'>{E(_('the projects are not touched; a project whose database needs an upgrade is copied first, at its next opening'))}</span></form>")
            elif kind == "package":
                out.append(f"<p>{E(_('This installation is a copy of the package (pip install .): update the folder it was installed from and run  pip install .  there again; installed with  pip install -e .  it is updated from here.'))}</p>")
        else:
            out.append(f"<p><b>{E(_('OpenPnID is up to date ({v}).').format(v=__version__))}</b> {E(_('The latest release is {v}.').format(v=r['latest']))}</p>")
    prev = up.previous()
    if prev and admin:
        out.append(f"<h2>{E(_('Version of before'))}</h2><form method='post' action='/updates/back' onsubmit=\"return confirm('{E(_('Go back to {v} and restart the dashboard?').format(v=prev['version']))}')\">"
                   f"<button class='btn sec'>{E(_('Back to {v}').format(v=prev['version']))}</button> "
                   f"<span class='help'>{E(_('kept by the update of {when}').format(when=str(prev.get('when', '')).replace('T', ' ')[:16]))}</span></form>")
    rows = notes_between(st.updated_from, __version__)          # 0.15.128 (point 51): since the version this computer ran before
    if rows:
        title = (_("What is new since {v}").format(v=st.updated_from) if st.updated_from and len(rows) > 1
                 else _("What is new in {v}").format(v=__version__))
        out.append(f"<h2 id='whats-new'>{E(title)}</h2>" + "".join(
            (f"<h3>{E(v)}</h3>" if len(rows) > 1 else "") + _md(notes) for v, notes in rows))
    return "".join(out)


def restarting_page(message: str, output: str = "") -> str:
    """The page shown while the dashboard starts again: it reloads by itself when the dashboard answers."""
    from .server import CSS
    js = ("<script>setTimeout(function poll(){fetch('/projects',{cache:'no-store'}).then(function(r){if(r.ok){location.href='/projects';}"
          "else{setTimeout(poll,1000);}}).catch(function(){setTimeout(poll,1000);});},2500);</script>")
    more = f"<pre style='white-space:pre-wrap'>{E(output.strip())}</pre>" if output.strip() else ""
    doc = (f"<!doctype html><html><head><meta charset='utf-8'><title>{E(_('Restarting'))} — OpenPnID</title><style>{CSS}</style></head>"
           f"<body><header><b>OpenPnID</b></header><main><h1>{E(_('Restarting'))}</h1>"
           f"<div class='banner' style='background:#eaf6e6;border-color:#18a303'>{E(message)}</div>"
           f"<p>{E(_('The dashboard starts again with the new program: this page reloads by itself in a few seconds.'))}</p>{more}{js}</main></body></html>")
    return doc


def wrap(body: str, title: str) -> str:
    from .server import CSS
    doc = (f"<!doctype html><html><head><meta charset='utf-8'><title>{E(title)} — OpenPnID</title><style>{CSS}</style></head>"
           f"<body><header><a href='/projects'>&larr; {E(_('Projects'))}</a> <b>{E(title)}</b><span class='proj'>OpenPnID</span></header>"
           f"<main>{banner('/updates')}<h1>{E(title)}</h1>{body}</main></body></html>")
    return doc

