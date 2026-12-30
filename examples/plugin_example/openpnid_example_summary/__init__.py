"""The example plugin of OpenPnID: a summary of the tagged items per class.

It offers one of each thing a plugin can offer with the rights read, extend and data — copy it and change what you need
(docs/PLUGINS.md, step by step):

    operations    example_summary.class_count   how many tagged items of each class (it reads; an AI can call it too)
    checks        a warning for every equipment without a description
    review_rules  one draft rule of good practice on the pumps
    help          the chapter help/90-example_summary-guide.md
    pages         /plugin/example_summary — the table of the classes, in the dashboard
    exports       class_count — the same table as plugins/example_summary/class_count.csv in the project
    importers     dexpi_file — the door of a reader: here it only takes a DEXPI file as it is; a real reader turns a PDF or an image
                  into DEXPI 2.0.1 at the same place, and OpenPnID proposes what it finds

Everything goes through the context the program gives: context.read(operation, params) for the operations that read. A plugin
never opens the database nor the model files.
"""

from __future__ import annotations

import csv
import html
from collections import Counter
from pathlib import Path

MANIFEST = {
    "name": "example_summary",                         # lower case letters, digits, _ — the operations are named example_summary.<name>
    "version": "1.0.0",
    "plugin_api": 1,                                   # the interface of OpenPnID this plugin speaks
    "core_min": "0.16.0",                              # the oldest OpenPnID it works with (core_max: the newest, when needed)
    "rights": ["read", "extend", "data"],              # read the project, add things, write in plugins/example_summary/ of the project
    "offers": ["operations", "checks", "review_rules", "help", "pages", "exports", "importers"],
    "licence": "AGPL-3.0-or-later",
    "author": "the OpenPnID project",
    "requires": [],
}


def _equipment(context) -> list[dict]:
    """The equipment of the project with their tagged items, through the operation equipment (it reads)."""
    r = context.read("equipment", {})
    if not r.get("ok"):
        return []
    return (r.get("data") or {}).get("equipment", [])


def _counts(context) -> list[tuple[str, int]]:
    """[(class, how many tagged items)], the most common class first."""
    c = Counter(it.get("class", "") for eq in _equipment(context) for it in eq.get("items", []))
    return sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))


# ------------------------------------------------------------------------------------------------ operations
def _class_count(context, params: dict) -> dict:
    """The operation example_summary.class_count: {data: {classes: [{class, items}], total}}; with unit=30010 only that unit."""
    unit = str(params.get("unit") or "")
    eqs = [e for e in _equipment(context) if not unit or str(e.get("unit")) == unit]
    c = Counter(it.get("class", "") for eq in eqs for it in eq.get("items", []))
    rows = [{"class": k, "items": n} for k, n in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))]
    return {"data": {"classes": rows, "total": sum(c.values())}}


def operations():
    return [{"name": "class_count", "summary": "how many tagged items of each class the project has (or one unit of it)",
             "params": {"unit": {"type": "string", "description": "cell + unit, e.g. 30010 (optional)"}}, "required": [],
             "fn": _class_count}]


# ------------------------------------------------------------------------------------------------ checks
def _check(context) -> list[str]:
    return [f"equipment {e.get('unit')} {e.get('name')}: no description" for e in _equipment(context) if not (e.get("description") or "").strip()]


def checks():
    return _check                                      # each message becomes a warning of the Check, shown as "[example_summary] …"


# ------------------------------------------------------------------------------------------------ review rules
def review_rules():
    """A level of design_rules.json: the ids start with the name of the plugin; draft until a person keeps them."""
    return {"classes": {"PU": {"example_summary.pump-spare": {
        "type": "text_only", "severity": "info", "draft": True, "title": "Is a spare pump needed?",
        "why": "a pump that stops the plant when it fails is often installed twice (duty and standby)"}}}}


# ------------------------------------------------------------------------------------------------ help
def help():
    return Path(__file__).resolve().parent / "help"   # chapters named 90-<plugin>-<topic>.md, with the front matter of the help


# ------------------------------------------------------------------------------------------------ pages
def _page(context, query: dict) -> str:
    rows = _counts(context)
    if not rows:
        return "<p>No tagged items yet.</p>"
    trs = "".join(f"<tr><td><b>{html.escape(k)}</b></td><td>{n}</td></tr>" for k, n in rows)
    return (f"<p>Tagged items per class: <b>{sum(n for _k, n in rows)}</b> in all.</p>"
            f"<table><tr><th>class</th><th>items</th></tr>{trs}</table>")


def pages():
    return [{"path": "", "title": "Items per class", "fn": _page}]      # the page /plugin/example_summary; it reads, it takes no form


# ------------------------------------------------------------------------------------------------ exports
def _export(context, folder: Path) -> list[str]:
    with open(folder / "class_count.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["class", "items"])
        w.writerows(_counts(context))
    return ["class_count.csv"]                         # names inside the folder plugins/example_summary/ — never outside it


def exports():
    return [{"name": "class_count", "title": "Items per class (CSV)", "fn": _export}]


# ------------------------------------------------------------------------------------------------ importers
def _import(context, source: Path, folder: Path) -> str:
    """An importer reads `source` and writes what it finds as DEXPI 2.0.1 in `folder` (plugins/example_summary/ of the project), then
    returns the name of that file. This example takes a DEXPI file as it is: a reader of PDF P&IDs would recognise the symbols, the
    tags and the lines here, and write them in the same format. OpenPnID does the rest: the person (or the AI) sees the proposal,
    and what is written in the project goes through the operations, every value proposed."""
    out = folder / (source.stem + ".reading.dexpi.xml")
    out.write_bytes(source.read_bytes())
    return out.name


def importers():
    return [{"name": "dexpi_file", "title": "A DEXPI file, as it is", "extensions": [".xml"], "fn": _import}]


class plugin:
    """The object the entry point names: the MANIFEST and a factory for each offer."""
    MANIFEST = MANIFEST
    operations = staticmethod(operations)
    checks = staticmethod(checks)
    review_rules = staticmethod(review_rules)
    help = staticmethod(help)
    pages = staticmethod(pages)
    exports = staticmethod(exports)
    importers = staticmethod(importers)
