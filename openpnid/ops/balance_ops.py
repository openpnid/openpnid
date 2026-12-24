"""0.16.3 — version V5 of the plan of the missing AI operations: streams, utilities and the recorded balance.

    stream_set        a stream of the BFD (unit to unit, battery limits) or of the PFD (equipment to equipment): added, or changed
                      where its number is there
    utility_add       a utility of the PFD model (STEAM, CW, N2…: code, name, unit, basis)
    balance_set       the values of a PFD stream in an operating case (mass flow, temperature… and the composition)
    consumption_set   the utility consumptions of an equipment in an operating case

The values of the balance carry a source (BOD, calc, assumption; vendor for a consumption): what an AI writes without a document is
an assumption by default, as its attributes — and the Check counts the assumptions. Every operation saves its model and loads it;
a Load that refuses takes it back. Decision D6 of 24/12: the balance stays hourly (no batch basis yet).
"""

from __future__ import annotations

import copy
import json

from ..balance_values import set_consumption_case, set_stream_case
from ..db import CONSUMPTION_SOURCES, PKG_DIR, VALUE_SOURCES
from ..i18n import _
from .core import OpError, op


def _split(spec, default="calc") -> tuple:
    if isinstance(spec, list):
        return (spec[0] if spec else None), (spec[1] if len(spec) > 1 and spec[1] else default)
    return spec, default


def _cases(ws) -> list[str]:
    return [str(c.get("code")) for c in ws.data("bal").get("cases", []) or [] if isinstance(c, dict)]


def _source(ws, p: dict, allowed: tuple) -> str:
    src = str(p.get("source") or "").strip() or ("assumption" if ws.actor.is_ai else "calc")
    if src not in allowed:
        raise OpError("bad_source", _("source '{source}': {list}").format(source=src, list=", ".join(allowed)))
    return src


@op("stream_set", "write", "0.16.3: a stream of the BFD (between units and battery limits; kind process or utility) or of the PFD (between equipment, "
                           "by id, and battery limits) — added, or changed where its number is there — and loads that model. A stream with a "
                           "number already used is changed, never doubled.", group="build",
    params={"level": {"type": "string", "description": "BFD | PFD"}, "number": {"type": "string", "description": "the number of the stream (B01, 12…)"},
            "name": {"type": "string"}, "kind": {"type": "string", "description": "BFD: process | utility"}, "fluid": {"type": "string"},
            "from": {"type": "string", "description": "BFD: a unit (010) or a battery limit (BL-FEED); PFD: an equipment id or a battery limit"},
            "to": {"type": "string"}, "optional": {"type": "boolean"}},
    required=("level", "number"))
def stream_set(ws, p, preview):
    level = str(p["level"]).strip().upper()
    if level not in ("BFD", "PFD"):
        raise OpError("bad_option", _("level '{level}': BFD or PFD").format(level=p["level"]))
    key = level.lower()
    data = ws.data(key)
    if preview:
        data = copy.deepcopy(data)
    num = str(p["number"]).strip()
    streams = data.setdefault("streams", [])
    rec = next((s for s in streams if isinstance(s, dict) and str(s.get("number")) == num), None)
    new = rec is None
    if new:
        missing = [k for k in ("name", "from", "to") + (("kind",) if level == "BFD" else ()) if p.get(k) in (None, "")]
        if missing:
            raise OpError("missing_parameter", _("a new stream needs {names}").format(names=", ".join(missing)))
        rec = {"number": num}
        streams.append(rec)
    if p.get("kind") not in (None, "") and (level != "BFD" or p["kind"] not in ("process", "utility")):
        raise OpError("bad_option", _("kind '{kind}': process or utility, and only on a BFD stream").format(kind=p["kind"]))
    for k in ("name", "kind", "fluid", "from", "to"):
        if p.get(k) not in (None, ""):
            v = str(p[k]).strip()
            rec[k] = int(v) if level == "PFD" and k in ("from", "to") and v.isdigit() else v
    if p.get("optional") is not None:
        if p["optional"]:
            rec["optional"] = 1
        else:
            rec.pop("optional", None)
    change = _("{level} stream {number}: {what}").format(level=level, number=num, what=_("added") if new else _("changed"))
    if preview:
        return {"changes": [change]}
    ws.save(key, change)
    ws.load(key)
    return {"changes": [change], "data": {"stream": rec}}


@op("utility_add", "write", "0.16.3: a utility of the PFD model (code in capitals, name, unit of its consumption, basis) — added, or its name, unit and "
                            "basis changed — and loads the PFD model. A battery limit of kind utility then names it (battery_limit_add).", group="build",
    params={"code": {"type": "string", "description": "STEAM, CW, N2…"}, "name": {"type": "string"}, "uom": {"type": "string", "description": "kg/h, kW, Nm3/h…"},
            "basis": {"type": "string"}},
    required=("code", "name", "uom"))
def utility_add(ws, p, preview):
    import re
    code = str(p["code"]).strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,11}", code):
        raise OpError("refused", _("utility '{code}': capital letters, digits or _, starting with a letter, 12 at most").format(code=code))
    data = ws.data("pfd")
    if preview:
        data = copy.deepcopy(data)
    utils = data.setdefault("utilities", [])
    rec = next((u for u in utils if isinstance(u, dict) and u.get("code") == code), None)
    new = rec is None
    if new:
        rec = {"code": code}
        utils.append(rec)
    rec.update({"name": str(p["name"]).strip(), "uom": str(p["uom"]).strip()})
    if p.get("basis"):
        rec["basis"] = str(p["basis"]).strip()
    change = _("utility {code} {name} ({uom}): {what}").format(code=code, name=rec["name"], uom=rec["uom"], what=_("added") if new else _("changed"))
    if preview:
        return {"changes": [change]}
    ws.save("pfd", change)
    ws.load("pfd")
    return {"changes": [change]}


def _props(ws) -> set:
    base = {x["code"] for x in json.loads((PKG_DIR / "stream_properties.json").read_text(encoding="utf-8"))["properties"]}
    return base | {str(x.get("code")) for x in ws.data("bal").get("properties", []) or [] if isinstance(x, dict)}


@op("balance_set", "write", "0.16.3: the recorded values of a PFD stream in an operating case — {property: value} (mass_flow, temperature… of the "
                            "balance) and the composition {substance: mass fraction} — merged with what the case has (null takes a value away), "
                            "and loads the balance. The source of the values: BOD, calc, assumption (an AI without a document: assumption).",
    group="build",
    params={"stream": {"type": "string", "description": "the number of a PFD stream"}, "case": {"type": "string"},
            "values": {"type": "object", "description": "{property: value}"}, "composition": {"type": "object", "description": "{substance: mass fraction 0…1}"},
            "source": {"type": "string", "description": "BOD | calc | assumption"}},
    required=("stream", "case"))
def balance_set(ws, p, preview):
    num, case = str(p["stream"]).strip(), str(p["case"]).strip()
    if case not in _cases(ws):
        raise OpError("refused", _("'{case}' is not an operating case of the balance — cases: {list}").format(case=case, list=", ".join(_cases(ws)) or "-"))
    if ws.db.scalar("SELECT 1 FROM stream WHERE level = 'PFD' AND number = ?", (num,)) is None:
        raise OpError("unknown_stream", _("there is no PFD stream {number} (load the PFD model first)").format(number=num))
    vals, comp = p.get("values") or {}, p.get("composition") or {}
    if not vals and not comp:
        raise OpError("missing_parameter", _("give values and/or composition"))
    bad = sorted(k for k in vals if k not in _props(ws))
    if bad:
        raise OpError("unknown_attribute", _("{names}: not a property of the balance (stream_properties, or the properties of the balance model)").format(names=", ".join(bad)))
    subs = {str(s.get("code")) for s in ws.data("bal").get("substances", []) or [] if isinstance(s, dict)}
    bad = sorted(k for k in comp if k not in subs)
    if bad:
        raise OpError("unknown_attribute", _("{names}: not a substance of the balance — substances: {list}").format(names=", ".join(bad), list=", ".join(sorted(subs)) or "-"))
    src = _source(ws, p, VALUE_SOURCES)
    data = ws.data("bal")
    if preview:
        data = copy.deepcopy(data)
    have = ((data.get("streams") or {}).get(num) or {}).get(case) or {}
    merged = {k: _split(v) for k, v in have.items() if k != "composition"}
    merged.update({k: (v, src) for k, v in vals.items()})
    mcomp = {k: _split(v) for k, v in (have.get("composition") or {}).items()}
    mcomp.update({k: (v, src) for k, v in comp.items()})
    errs = set_stream_case(data, num, case, merged, mcomp)
    if errs:
        raise OpError("refused", "; ".join(errs))
    changes = [_("stream {number} / {case}: {list} ({source})").format(number=num, case=case, list=", ".join(f"{k} = {v}" for k, v in {**vals, **comp}.items()), source=src)]
    if preview:
        return {"changes": changes}
    ws.save("bal", changes[0])
    ws.load("bal")
    return {"changes": changes, "data": {"values": ((data.get("streams") or {}).get(num) or {}).get(case)}}


@op("consumption_set", "write", "0.16.3: the utility consumptions of an equipment in an operating case — {UTILITY: value}, in the unit of the utility — "
                                "merged with what the case has (null takes one away), and loads the balance. Source: BOD, calc, assumption, vendor "
                                "(an AI without a document: assumption).", group="build",
    params={"equipment": {"type": "integer"}, "case": {"type": "string"}, "values": {"type": "object", "description": "{UTILITY: value}"},
            "source": {"type": "string", "description": "BOD | calc | assumption | vendor"}},
    required=("equipment", "case", "values"))
def consumption_set(ws, p, preview):
    eid, case = int(p["equipment"]), str(p["case"]).strip()
    if case not in _cases(ws):
        raise OpError("refused", _("'{case}' is not an operating case of the balance — cases: {list}").format(case=case, list=", ".join(_cases(ws)) or "-"))
    if ws.db.scalar("SELECT id FROM equipment WHERE id = ? AND status = 'active'", (eid,)) is None:
        raise OpError("unknown_equipment", _("there is no equipment with id {id} (operation equipment lists them)").format(id=eid))
    utils = {str(u.get("code")) for u in ws.data("pfd").get("utilities", []) or [] if isinstance(u, dict)}
    bad = sorted(k for k in p["values"] if k not in utils)
    if bad:
        raise OpError("unknown_utility", _("{names}: not a utility of the PFD model — utilities: {list} (utility_add adds one)").format(names=", ".join(bad), list=", ".join(sorted(utils)) or "-"))
    src = _source(ws, p, CONSUMPTION_SOURCES)
    data = ws.data("bal")
    if preview:
        data = copy.deepcopy(data)
    have = ((data.get("consumptions") or {}).get(str(eid)) or {}).get(case) or {}
    merged = {k: _split(v) for k, v in have.items()}
    merged.update({k: (v, src) for k, v in p["values"].items()})
    errs = set_consumption_case(data, eid, case, merged)
    if errs:
        raise OpError("refused", "; ".join(errs))
    changes = [_("equipment #{id} / {case}: {list} ({source})").format(id=eid, case=case, list=", ".join(f"{k} = {v}" for k, v in p["values"].items()), source=src)]
    if preview:
        return {"changes": changes}
    ws.save("bal", changes[0])
    ws.load("bal")
    return {"changes": changes}


@op("substances_add", "write", "0.16.3: substances of the balance (the components of the compositions: a code and a name) — added where the code is "
                               "new — and loads the balance.", group="build",
    params={"substances": {"type": "array", "items": {"type": "object"}, "description": "[{code, name?}]"}}, required=("substances",))
def substances_add(ws, p, preview):
    import re
    data = ws.data("bal")
    if preview:
        data = copy.deepcopy(data)
    lst = data.setdefault("substances", [])
    have = {str(s.get("code")) for s in lst if isinstance(s, dict)}
    changes = []
    for s in p["substances"]:
        code = str((s or {}).get("code") or "").strip()
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,23}", code):
            raise OpError("refused", _("substance '{code}': letters, digits, _ or -, starting with a letter, 24 at most").format(code=code))
        if code in have:
            continue
        rec = {"code": code}
        if (s or {}).get("name"):
            rec["name"] = str(s["name"]).strip()
        lst.append(rec)
        have.add(code)
        changes.append(_("substance {code}").format(code=code))
    if not changes:
        return {"changes": [_("nothing to change")]}
    if preview:
        return {"changes": changes}
    ws.save("bal", _("substances"))
    ws.load("bal")
    return {"changes": changes}
