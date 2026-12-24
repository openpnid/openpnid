"""0.15.129 (point 81, step 2): the pages and the exports of the active plugins in the dashboard — /plugin/<name>/<path>, a link with
the name of the plugin in the menu, the exports listed on the first page of the plugin (POST /plugin/<name>/export). The logic is in
openpnid/plugins.py."""

from __future__ import annotations

import html

from .. import plugins
from ..i18n import _

E = html.escape


def nav_links() -> str:
    """The links of the menu: one per active plugin that offers pages or exports."""
    try:
        names = sorted(set(plugins.pages()) | set(plugins.exports()))
    except Exception:  # noqa: BLE001 — a menu without them rather than a page that does not open
        return ""
    return "".join(f" <a href='/plugin/{E(n)}' title='{E(_('pages of the plugin {name}').format(name=n))}'>{E(n)}</a>" for n in names)


def exports_html(name: str) -> str:
    rows = plugins.exports().get(name) or []
    if not rows:
        return ""
    out = [f"<h2>{E(_('Exports'))}</h2><p class='help'>{E(_('Each export writes its files in the folder plugins/{name}/ of the project, and only there.').format(name=name))}</p><table>"]
    for r in rows:
        out.append(f"<tr><td>{E(r['title'])}</td><td><form class='inline' method='post' action='/plugin/{E(name)}/export'>"
                   f"<input type='hidden' name='export' value='{E(r['name'])}'><button class='btn'>{E(_('Export'))}</button></form></td></tr>")
    return "".join(out) + "</table>"


def page(root, name: str, path: str, query: dict) -> tuple[str, str] | None:
    """(title, body) of /plugin/<name>/<path>, or None (not found)."""
    p = plugins.find(name)
    if p is None or not p.active:
        return None
    res = plugins.render_page(root, name, path, query)
    if res is None:
        if path or not plugins.exports().get(name):
            return None
        res = (f"[{name}]", "")
    title, body = res
    return title, body + (exports_html(name) if not path else "")
