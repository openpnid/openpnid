"""0.15.66 (point 60) — the extension point of the parts catalog for OpenPnID Corporate: bill of materials of a project, prices per
supplier with their history, quotes, budget requests to suppliers and their offers, the list of spares of a project, the cost of a
change. The core never imports the corporate package: it finds it through the entry point group `openpnid.parts_costing`, like
`phase_policy`. Without it the functions are shown grey, not clickable, with a box that says where they are (point 60); the licence check, when it comes, is the package's `available()` — one place.

What the package may offer (every method optional but available()):
    available() -> bool             licensed and usable
    box(what, ref) -> str           its own box for a place of the dashboard (bom, prices, offers) and what it is about (ref)
    get(db, path, q) -> tuple       a page under /corp/: ("page", title, body) | ("file", name, bytes, content type) | None
    post(db, path, form, user)      the same for a form: ("redirect", url) | ("page", title, body)
    help_dir() -> Path              a folder of help chapters (NN-slug.md), shown after those of the core
    register_ops()                  registers its operations in the registry of the core (openpnid.ops.core.op)
For development and tests the package can also be named by the variable OPENPNID_PARTS_COSTING = "module:factory".
"""

from __future__ import annotations

import html

from .i18n import _

E = html.escape
SITE = "https://openpnid.org"
WHAT = {
    "bom": ("Bill of materials", "Quote", "Spare parts list"),
    "prices": ("Prices per supplier", "Price history", "Supplier comparison"),
    "offers": ("Budget request", "Supplier offers"),
}

_pkg = None
_looked = False


def get():
    """The corporate package (an object with available(), routes(), menu(), documents(), part_fields()), or None."""
    global _pkg, _looked
    if not _looked:
        _looked = True
        try:
            import os
            named = os.environ.get("OPENPNID_PARTS_COSTING", "").strip()
            if named and ":" in named:
                import importlib
                mod, _sep, factory = named.partition(":")
                _pkg = getattr(importlib.import_module(mod), factory)()
            else:
                from importlib.metadata import entry_points
                for ep in entry_points(group="openpnid.parts_costing"):
                    _pkg = ep.load()()
                    break
                else:
                    from . import plugins             # 0.15.124: or an active plugin that offers it
                    _pkg = plugins.offered("parts_costing")
        except Exception:              # noqa: BLE001 — a broken extra package must not stop the program: the free version
            _pkg = None
    if _pkg is not None:
        try:
            if not _pkg.available():
                return None
        except Exception:              # noqa: BLE001
            return None
    return _pkg


def reset() -> None:
    """For the tests: look for the package again."""
    global _pkg, _looked
    _pkg, _looked = None, False


def grey_box(what: str = "bom", ref: str = "") -> str:
    """The functions of the corporate version for a place of the dashboard: the package's own box when it is installed, else grey.
    `ref` (0.15.71): what the place is about — the part of a part page (CATALOG:CODE), the supplier of a supplier page."""
    pkg = get()
    if pkg is not None and hasattr(pkg, "box"):
        try:
            try:
                return pkg.box(what, ref) or ""
            except TypeError:
                return pkg.box(what) or ""
        except Exception:              # noqa: BLE001
            return ""
    names = WHAT.get(what, WHAT["bom"])
    buttons = " ".join(f"<span class='btn' aria-disabled='true' title='{E(_('OpenPnID Corporate'))}'>{E(_(n))}</span>" for n in names)
    text = _("Automatic BOM, quotes and supplier offers from your parts catalog — OpenPnID Corporate")
    return f"<div class='corp'>{buttons}<br><span>{E(text)}</span> · <a href='{SITE}' target='_blank' rel='noopener'>{E(_('more'))}</a></div>"


def page(db, path: str, q: dict):
    """A page of the corporate version (/corp/…), or the grey box when it is not installed."""
    pkg = get()
    if pkg is None or not hasattr(pkg, "get"):
        return "page", _("OpenPnID Corporate"), grey_box("bom")
    try:
        return pkg.get(db, path, q) or ("page", _("OpenPnID Corporate"), grey_box("bom"))
    except Exception as e:              # noqa: BLE001
        return "page", _("OpenPnID Corporate"), f"<div class='banner'>{E(str(e))}</div>"


def post(db, path: str, form: dict, user: str):
    pkg = get()
    if pkg is None or not hasattr(pkg, "post"):
        return "page", _("OpenPnID Corporate"), grey_box("bom")
    return pkg.post(db, path, form, user) or ("redirect", "/parts")


def help_dirs() -> list:
    pkg = get()
    try:
        d = pkg.help_dir() if pkg is not None and hasattr(pkg, "help_dir") else None
    except Exception:                   # noqa: BLE001
        d = None
    return [d] if d else []


def register_ops() -> None:
    pkg = get()
    if pkg is not None and hasattr(pkg, "register_ops"):
        try:
            pkg.register_ops()
        except Exception:               # noqa: BLE001
            pass


def tile_buttons() -> str:
    """0.15.70: the buttons of the corporate version in the tile Lists of the dashboard — grey and not clickable without the package, its pages with it."""
    names = (("/corp/bom", _("BOM")), ("/corp/quote", _("Quote")), ("/corp/spares", _("Spares")))
    if get() is not None:
        return "".join(f"<form method='get' action='{h}'><button>{E(t)}</button></form>" for h, t in names)
    tip = _("OpenPnID Corporate: automatic BOM, quotes and supplier offers from your parts catalog")
    return ("".join(f"<form><button type='button' disabled aria-disabled='true' class='corpgrey' title='{E(tip)}'>{E(t)}</button></form>" for _h, t in names)
            + f"<a class='corpgrey' href='{SITE}' target='_blank' rel='noopener' title='{E(tip)}'>{E(_('Corporate'))}</a>")
