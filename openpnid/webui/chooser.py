"""0.15.21 — the chooser: the candidates of a field in a table .

A button at the field opens a <dialog> with a table of the candidates — tag, name, class, equipment, unit and what else the
field needs — filtered and sorted like every table of the dashboard (static/tables.js); a click on a row chooses it
(static/chooser.js). One component for every reference to choose:

    field mode    the choice goes into a field of the form: 'replace' (pv, drives, same_as, the source of an input of a CALC)
                  or 'append' (outputs: a line more = split range). The field stays editable by hand for the particular cases.
    post mode     each row has its own small form (Mount here, attach this line…): the choice is saved at once.

Rows of class 'more' (Row.more) are hidden until the box 'show all' is ticked: the other free candidates, not the usual ones
for this object (Mount: the nozzles of the right role first, then every free nozzle).
"""
from __future__ import annotations

import html

from ..i18n import _

E = html.escape


class Row:
    """One candidate: `value` (what is chosen), `cells` (the columns, texts), `form` (post mode: the html of its form), `more`."""

    def __init__(self, value: str, cells: list, form: str = "", more: bool = False):
        self.value, self.cells, self.form, self.more = str(value), list(cells), form, more


def body(cid: str, head: list[str], rows: list[Row], *, field: str | None = None, empty: str = "") -> str:
    """The filter box, 'show all' and the table of the candidates (inside the dialog, or on a page in <div class='chooser'>)."""
    if not rows:
        return f"<p class='help'>{E(empty or _('No candidates.'))}</p>"
    n_more = sum(1 for r in rows if r.more)
    th = "".join(f"<th>{E(str(h))}</th>" for h in head) + ("<th></th>" if field is None else "")
    trs = []
    for r in rows:
        cls = " class='more'" if r.more else ""
        tds = "".join(f"<td>{E('' if c is None else str(c))}</td>" for c in r.cells)
        if field is None:
            trs.append(f"<tr{cls}>{tds}<td class='acts'>{r.form}</td></tr>")
        else:
            trs.append(f"<tr{cls} data-pick='{E(r.value)}' title='{E(_('click to choose'))}'>{tds}</tr>")
    more = (f"<label class='help' style='display:block;margin:6px 0'><input type='checkbox' data-more> "
            f"{E(_('show all: {n} more, not the usual ones for this object').format(n=n_more))}</label>") if n_more else ""
    return (f"<input class='filter' placeholder='{E(_('filter…'))}' data-dt='{cid}-t'> {more}"
            f"<div class='wrap'><table id='{cid}-t' data-nofilter=1><thead><tr>{th}</tr></thead><tbody>{''.join(trs)}</tbody></table></div>")


def chooser(cid: str, label: str, title: str, head: list[str], rows: list[Row], *, field: str | None = None, mode: str = "replace",
            note: str = "", empty: str = "", after: str = "", inline_button: bool = False) -> tuple[str, str]:
    """(button html, dialog html). The dialog goes after the form of the page (a form cannot be inside a form); the button goes
    next to the field. field: the id of the input or textarea (field mode); None = post mode (each Row has its form)."""
    n_main = sum(1 for r in rows if not r.more)
    n_more = len(rows) - n_main
    attrs = f" data-field='{E(field)}' data-mode='{E(mode)}'" if field else ""
    count = _("{n} candidate(s)").format(n=n_main) + (" " + _("(+{n} more)").format(n=n_more) if n_more else "")
    btn = (f"<button type='button' class='btn sec' onclick=\"document.getElementById('{cid}').showModal()\">{E(label)}</button>"
           f" <span class='help'>{E(count)}</span>")
    if not inline_button:
        btn = f"<p style='margin:4px 0 12px'>{btn}</p>"
    dlg = (f"<dialog id='{cid}' class='picker chooser'{attrs}><form method='dialog' style='float:right'><button class='btn sec'>{E(_('close'))}</button></form>"
           f"<h3>{E(title)}</h3>" + (f"<p class='help'>{E(note)}</p>" if note else "") + body(cid, head, rows, field=field, empty=empty) + f"{after}</dialog>")
    return btn, dlg


CSS = (".chooser tr[data-pick]{cursor:pointer}.chooser tr[data-pick]:hover td{background:#e3eef5}"
       ".chooser tr.more{display:none}.chooser.all tr.more{display:table-row}")
