"""0.15.130 (point 82): the proposal of a new class, for an assistant — class_closest (read: the classes of the catalog closest to an
apparatus) and class_propose (writes the proposal file in the project folder, the same file as the page Propose a new class of the
dashboard). Neither changes the catalog or the project: a class enters only the standard catalog, made by the maintainers."""

from __future__ import annotations

from .. import class_proposal as cp
from ..i18n import _
from .core import OpError, op

_TEXT = {"type": "string"}
_LIST = {"type": "array", "description": "one entry per line"}


@op("class_closest", "read", "The classes of the catalog closest to an apparatus (same words, same family, same DEXPI class), with why. "
    "Run it before class_propose: often a type or variant of a class there is, or the client tag, is enough.", group="classes",
    params={"name": {"type": "string", "description": "the apparatus as an engineer of the field says it"},
            "description": {"type": "string", "description": "what it does, one or two sentences"},
            "family": {"type": "string", "description": "the family if known (pumps, separation, heat transfer…)"},
            "dexpi": {"type": "string", "description": "the DEXPI class if known"}}, required=("name",))
def class_closest(ws, p, preview):
    rows = cp.closest(p.get("name") or "", p.get("description") or "", p.get("family") or "", p.get("dexpi") or "")
    return {"data": {"closest": rows, "hint": _("If one of these fits with a type or a variant, use it (or give your own name with the client tag): "
                                               "a new class is for an apparatus none of them describes.")}}


@op("class_propose", "write", "Writes the proposal of a new class (identity, field, why not a class there is, attributes, nozzles, symbol, "
    "datasheet, DEXPI, rules, example) in 00_management/class_proposals/ of the project, for the person to attach to an issue of the "
    "repository (template New class). It changes nothing else: the code is decided by the maintainers. Ask class_closest first.",
    group="classes",
    params={"name": _TEXT, "description": _TEXT, "kind": {"type": "string", "description": " | ".join(cp.KINDS)},
            "placement": {"type": "string", "description": " | ".join(cp.PLACEMENTS)}, "family": _TEXT,
            "code_proposed": {"type": "string", "description": "a wish only: 2 to 4 capital letters"},
            "field": {"type": "string", "description": "the field of the user (water treatment, pharmaceutical…)"}, "standards": _LIST,
            "closest_seen": _LIST, "why": {"type": "string", "description": "why none of the closest classes fits"},
            "attributes": {"type": "array", "description": "'key; unit; choice1/choice2; required; default=…; safety' or objects"},
            "nozzles": {"type": "array", "description": "'role; in|out|in/out; count; description' or objects"},
            "components": _LIST, "states": _LIST, "variants": _LIST,
            "symbol_standard": {"type": "string", "description": " | ".join(cp.STANDARDS)}, "symbol_reference": _TEXT, "symbol_size": _TEXT,
            "nozzle_places": _LIST, "sketch": _TEXT, "datasheet_fields": _LIST, "dexpi": _TEXT, "rules": _LIST, "example": _TEXT,
            "attachments": _LIST, "note": _TEXT},
    required=("name", "description", "kind", "field"))
def class_propose(ws, p, preview):
    prop = cp.build(p)
    err, warn = cp.problems(prop)
    if err:
        raise OpError("incomplete", _("the proposal is not complete: {errors}").format(errors="; ".join(err)))
    near = [r["code"] for r in cp.closest(prop["identity"]["name"], prop["identity"]["description"], prop["identity"]["family"], prop["dexpi"]["class"], 5)]
    if preview:
        return {"changes": [_("the proposal of the class {name} would be written in {folder}").format(name=prop["identity"]["name"], folder=cp.FOLDER)],
                "data": {"closest": near}, "warnings": warn}
    path = cp.write(ws.root, prop)
    rel = path.relative_to(ws.root).as_posix()
    return {"changes": [_("proposal of the class {name} written: {file}").format(name=prop["identity"]["name"], file=rel)],
            "data": {"file": rel, "closest": near, "issue": cp.ISSUE_URL}, "warnings": warn}
