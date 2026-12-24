"""0.15.134 (prerequisite S10 of the AI operations) — the values of the recorded balance written into balance_model.json, one case
of one stream (or of one equipment) at a time: the one door for the page Balance of the dashboard and, later, for the operations
balance_set and consumption_set (plan of the missing AI operations, V5).

The file keeps a value as `v` when its source is the default (calc) and as `[v, source]` otherwise; a case left with no value is
taken away, a stream (or equipment) left with no case too. The database is written by the Load of the BAL model (db.py), never
here: the caller saves the file and loads it.
"""

from __future__ import annotations

from .db import CONSUMPTION_SOURCES, VALUE_SOURCES
from .i18n import _


def pack(value, source: str, default: str = "calc"):
    """The form of a value in the file: v for the default source, [v, source] otherwise."""
    return value if source == default else [value, source]


def _entry(section: dict, key: str, case: str, vals: dict) -> None:
    entry = section.setdefault(key, {})
    if vals:
        entry[case] = vals
    else:
        entry.pop(case, None)
    if not entry:
        section.pop(key, None)


def set_stream_case(data: dict, number, case: str, values: dict, composition: dict | None = None) -> list[str]:
    """The values of PFD stream `number` in `case`: values = {property: (value, source)}, composition = {substance: (mass fraction,
    source)}. They replace what the case had (a property not given is taken away). A fraction that is not a number between 0 and
    1 is not written (error); an unknown source becomes calc. Returns the errors."""
    errors = []
    vals = {}
    for prop, (v, src) in values.items():
        if v is None:
            continue
        vals[prop] = pack(v, src if src in VALUE_SOURCES else "calc")
    comp = {}
    for sub, (v, src) in (composition or {}).items():
        if v is None:
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1:
            errors.append(_("stream {number}: fraction of {substance} must be a number between 0 and 1").format(number=number, substance=sub))
            continue
        comp[sub] = pack(v, src if src in VALUE_SOURCES else "calc")
    if comp:
        vals["composition"] = comp
    _entry(data.setdefault("streams", {}), str(number), case, vals)
    return errors


def set_consumption_case(data: dict, equipment_id, case: str, values: dict) -> list[str]:
    """The utility consumptions of an equipment (by id) in `case`: values = {utility: (value, source)}, in the unit of the utility.
    They replace what the case had. A value that is not a number is not written (error); an unknown source becomes calc."""
    errors = []
    vals = {}
    for util, (v, src) in values.items():
        if v is None:
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            errors.append(_("equipment #{id}: consumption of {utility} must be a number").format(id=equipment_id, utility=util))
            continue
        vals[util] = pack(v, src if src in CONSUMPTION_SOURCES else "calc")
    _entry(data.setdefault("consumptions", {}), str(equipment_id), case, vals)
    return errors
