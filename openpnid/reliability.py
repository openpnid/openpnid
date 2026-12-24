"""0.15.142 — reliability data, PREPARED, NOT USED YET (decision of 24/12: "prepare, do not do yet — failure frequencies, by default
from the literature but changeable for special cases, so that fault trees with probabilities can be built").

What is here: the place of the data (openpnid/reliability.json: modes, units, defaults by class and mode, each value with its source;
project.json › reliability › overrides for a special case, each with its source and reason), a reader and a check of its shape, and
the bridge to the structured logic of an interlock (ops/control.logic_structure): the basic events of a logic are its terms, by
their stable reference. What is not here: any number (the defaults are empty until a source is chosen) and any computation.
"""

from __future__ import annotations

import json
from pathlib import Path

from .i18n import _

FILE = Path(__file__).resolve().parent / "reliability.json"
VALUE_KEYS = ("rate_per_h", "pfd_avg", "test_interval_h")


def catalog() -> dict:
    return json.loads(FILE.read_text(encoding="utf-8"))


def problems(data: dict | None = None, overrides: dict | None = None) -> list[str]:
    """What is wrong in the defaults (or in the overrides of a project): an unknown mode, a value without its source, an override
    without its reason, a value that is not a positive number."""
    data = data or catalog()
    modes = set(data.get("modes", {}))
    out = []

    def one(where: str, entry: dict, need_reason: bool):
        for mode, v in (entry or {}).items():
            if mode not in modes:
                out.append(_("{where}: unknown failure mode '{mode}'").format(where=where, mode=mode))
                continue
            if not isinstance(v, dict):
                out.append(_("{where} {mode}: write {{rate_per_h, source}}").format(where=where, mode=mode))
                continue
            vals = [k for k in VALUE_KEYS if k in v]
            if not vals:
                out.append(_("{where} {mode}: no value (rate_per_h, pfd_avg or test_interval_h)").format(where=where, mode=mode))
            for k in vals:
                if isinstance(v[k], bool) or not isinstance(v[k], (int, float)) or v[k] <= 0:
                    out.append(_("{where} {mode}: {key} must be a positive number").format(where=where, mode=mode, key=k))
            if not str(v.get("source") or "").strip():
                out.append(_("{where} {mode}: every value needs its source").format(where=where, mode=mode))
            if need_reason and not str(v.get("reason") or "").strip():
                out.append(_("{where} {mode}: a value changed for a special case needs its reason").format(where=where, mode=mode))
    for cls, entry in (data.get("defaults") or {}).items():
        one(cls, entry, False)
    for ref, entry in (overrides or {}).items():
        one(ref, entry, True)
    return out


def value(class_code: str, mode: str, tag: str | None = None, overrides: dict | None = None) -> dict | None:
    """The data of a failure mode for an object: the override of its tag, else of its class, else the default of its class —
    {rate_per_h…, source, reason?, origin: override|default} or None when nothing is known (today: always, the defaults are empty)."""
    for key in (tag, class_code):
        v = ((overrides or {}).get(key) or {}).get(mode) if key else None
        if v:
            return dict(v, origin="override")
    v = (catalog().get("defaults", {}).get(class_code) or {}).get(mode)
    return dict(v, origin="default") if v else None


def basic_events(groups: list[dict]) -> list[dict]:
    """The basic events of the structured logic of an interlock (ops/control.logic_structure): one per term, by its stable reference —
    {id, ref, object, kind, negated} — where a fault tree will hang the failure data of the object. No computation."""
    return [{"id": t["id"], "ref": t["ref"], "object": t.get("object"), "kind": t.get("kind"), "negated": bool(t.get("not"))}
            for g in groups for t in g.get("terms", [])]
