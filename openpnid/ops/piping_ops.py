"""0.16.1 — version V3 of the plan of the missing AI operations: the data of the lines and of the nozzles.

    line_set          the fields of one line or of several (service, pipe class, DN, rank, stream and fraction, utility, insulation,
                      tracing, design pressure and temperature, test, fluid, the client's number, note)
    line_values_set   the process values of a line in a case (flow, temperature, pressure…): decision D4 of 24/12 — an AI writes
                      them 'proposed' until a person confirms them; a value a person confirmed is never changed by an AI
    nozzle_attrs_set  the attributes of a nozzle (size, rating, connection, facing…: the catalog kinds.nozzle), proposed when an AI
                      writes them, as the attributes of an item

Every one saves the model it changes and loads it; a Load that refuses takes the operation back (ops/core.py).
"""

from __future__ import annotations

import copy
import json

from ..db import PKG_DIR
from ..i18n import _
from .core import OpError, op

LINE_FIELDS = {"service": "string", "pipe_class": "string", "dn": "integer", "rank": "string", "stream": "string", "fraction": "number",
               "utility": "string", "insulation": "string", "insulation_thickness": "number", "tracing": "string",
               "design_pressure": "number", "design_temperature": "number", "test": "string", "fluid": "string",
               "line_client": "string", "note": "string"}


def _lines(ws, p: dict, data: dict) -> list[tuple[int, dict]]:
    from .manoeuvres import _line_by_name
    names = p.get("lines") if p.get("lines") else ([p["line"]] if p.get("line") not in (None, "") else [])
    if not names:
        raise OpError("missing_parameter", _("give line (a number, L0012, CODE:L7) or lines (a list of them)"))
    out = []
    for n in names:
        i, _ln = _line_by_name(ws, str(n))
        out.append((i, data["lines"][i]))
    return out


@op("line_set", "write", "0.16.1: writes fields of a line, or of several lines at once (lines): service, pipe class (a class of the project), DN, rank, "
                         "stream and fraction, utility, insulation, tracing, design pressure and temperature, test, fluid, the client's number, "
                         "note — a field given as null is emptied — and loads the piping model. The values per case: line_values_set. "
                         "0.17.1: service, pipe class, DN, design pressure and temperature and insulation written by an AI are proposed "
                         "(the list proposed of the line, a warning of the Check) until a person confirms them: in the form of the line, "
                         "writing them again, or with confirm.",
    group="build",
    params={"line": {"type": "string", "description": "a number (12, 0012, L0012) or CODE:L7 for a line of a typical"},
            "lines": {"type": "array", "items": {"type": "string"}, "description": "several lines, the same fields for all"},
            **{k: {"type": v, "description": "null empties it"} for k, v in LINE_FIELDS.items()},
            "confirm": {"type": "boolean", "description": "a person only: the fields an AI proposed on these lines become theirs"}})
def line_set(ws, p, preview):
    data = ws.data("piping")
    if preview:
        data = copy.deepcopy(data)
    fields = {k: p[k] for k in LINE_FIELDS if k in p}
    for k, v in list(fields.items()):                 # from the command line every value is a text
        if LINE_FIELDS[k] == "number" and isinstance(v, str) and v.strip():
            try:
                fields[k] = float(v)
            except ValueError:
                raise OpError("wrong_type", _("line_set: parameter '{name}' must be number").format(name=k)) from None
        if LINE_FIELDS[k] in ("number", "integer") and isinstance(fields[k], float) and fields[k].is_integer():
            fields[k] = int(fields[k])
    confirm = p.get("confirm") in (True, "true", "1", "yes", 1)
    if confirm and ws.actor.is_ai:
        raise OpError("ai_cannot_confirm", _("an AI never confirms a value: it proposes, a person confirms"))
    if not fields and not confirm:
        raise OpError("missing_parameter", _("give at least one field of the line: {list}").format(list=", ".join(LINE_FIELDS)))
    if fields.get("pipe_class"):
        have = [str(c.get("code")) for c in data.get("pipe_classes", []) or [] if isinstance(c, dict)]
        if fields["pipe_class"] not in have:
            raise OpError("refused", _("pipe class '{code}' is not a class of the project — classes: {list}; piping_setup copies one from the library")
                          .format(code=fields["pipe_class"], list=", ".join(have) or "-"))
    if fields.get("rank") not in (None, "main", "secondary"):
        raise OpError("bad_option", _("rank '{rank}': main or secondary").format(rank=fields["rank"]))
    from ..piping import PROPOSED_FIELDS, proposed_fields
    changes = []
    for i, ln in _lines(ws, p, data):
        before = set(proposed_fields(ln))
        for k, v in fields.items():
            if v is None or v == "":
                ln.pop(k, None)
            else:
                ln[k] = v
        now = set(proposed_fields(ln))
        if ws.actor.is_ai:                    # 0.17.1 (decision of 30/12): what an AI writes stays proposed until a person confirms it
            now |= {k for k, v in fields.items() if k in PROPOSED_FIELDS and v not in (None, "")}
        else:                                 # a person who writes a field makes it theirs
            now -= set(fields)
        if confirm:
            now = set()
        now = [k for k in PROPOSED_FIELDS if k in now and ln.get(k) not in (None, "")]
        if now:
            ln["proposed"] = now
        else:
            ln.pop("proposed", None)
        name = ln.get("number") or (f"{ln.get('typical')}:{ln.get('local')}" if ln.get("typical") else f"#{i}")
        text = ", ".join(f"{k} = {'—' if v in (None, '') else v}" for k, v in fields.items())
        if now:
            text += " " + _("(proposed: {fields})").format(fields=", ".join(now))
        if before - set(now):
            text += ("; " if text else "") + _("confirmed: {fields}").format(fields=", ".join(k for k in PROPOSED_FIELDS if k in before - set(now)))
        changes.append(_("line {line}: {fields}").format(line=name, fields=text))
    if preview:
        return {"changes": changes}
    ws.save("piping", _("data of the lines"))
    ws.load("piping")
    return {"changes": changes}


@op("line_values_set", "write", "0.16.1: the process values of a line in an operating case — {property: value} (mass_flow, temperature, pressure…: "
                                "the properties of the balance) — and loads the piping model. An empty value takes it away (the balance suggests it "
                                "again). Written by an AI the values are proposed until a person confirms them; a value a person confirmed is not "
                                "changed by an AI.", group="build",
    params={"line": {"type": "string", "description": "a number (12, 0012, L0012) or CODE:L7"},
            "case": {"type": "string", "description": "an operating case of the balance (NOM, DES…)"},
            "values": {"type": "object", "description": "{property: value}; the unit is the one of the property (stream_property)"},
            "status": {"type": "string", "description": "a person only: confirmed"}},
    required=("line", "case", "values"))
def line_values_set(ws, p, preview):
    from ..piping import LINE_PROPS, set_line_values
    data = ws.data("piping")
    if preview:
        data = copy.deepcopy(data)
    case = str(p["case"]).strip()
    cases = [c["code"] for c in ws.data("bal").get("cases", []) or [] if isinstance(c, dict)]
    if case not in cases:
        raise OpError("refused", _("'{case}' is not an operating case of the balance — cases: {list}").format(case=case, list=", ".join(cases) or "-"))
    if not isinstance(p["values"], dict) or not p["values"]:
        raise OpError("wrong_type", _("values: {property: value}"))
    bad = sorted(k for k in p["values"] if k not in LINE_PROPS)
    if bad:
        raise OpError("unknown_attribute", _("{names}: not a property of a line — properties: {list}").format(names=", ".join(bad), list=", ".join(LINE_PROPS)))
    want = str(p.get("status") or "").strip()
    if want and want not in ("confirmed", "proposed", "manual"):
        raise OpError("bad_status", _("status '{status}': confirmed, manual or proposed").format(status=want))
    if ws.actor.is_ai and want == "confirmed":
        raise OpError("ai_cannot_confirm", _("an AI never confirms a value: it proposes, a person confirms"))
    status = "proposed" if ws.actor.is_ai else (want or "manual")
    (i, ln), = _lines(ws, {"line": p["line"]}, data)
    old = ln.get("values") or {}
    if ws.actor.is_ai:
        locked = sorted(k for k in p["values"] if isinstance((old.get(case) or {}).get(k), list) and len(old[case][k]) > 2 and old[case][k][2] == "confirmed")
        if locked:
            raise OpError("confirmed_value", _("{names}: confirmed by a person — an AI does not change a confirmed value. Tell the user what you would change and why.")
                          .format(names=", ".join(locked)))
    written = {(case, k): ("" if v is None else (v if not isinstance(v, (int, float)) or isinstance(v, bool) else repr(v))) for k, v in p["values"].items()}
    set_line_values(ln, old, written, status=status)
    now = (ln.get("values") or {}).get(case) or {}
    changes = [_("line {line} / {case}: {key} = {value} ({status})").format(line=ln.get("number") or p["line"], case=case, key=k,
                                                                           value=(now.get(k) or ["—"])[0], status=(now.get(k) or [None, None, "—"])[2])
               for k in p["values"]]
    if preview:
        return {"changes": changes}
    ws.save("piping", _("values of line {line}").format(line=ln.get("number") or p["line"]))
    ws.load("piping")
    return {"changes": changes, "data": {"values": now}}


def _nozzle_specs() -> dict:
    cat = json.loads((PKG_DIR / "component_catalog.json").read_text(encoding="utf-8"))
    return {r["key"]: r for r in (cat.get("kinds", {}).get("nozzle") or [])}


@op("nozzle_attrs_set", "write", "0.16.1: writes attributes of a nozzle of an item (size, rating, connection, facing…: the catalog of the nozzles) and "
                                 "loads the PFD model. The nozzle by its name (N3) or its role (outlet). An AI's values are proposed until a "
                                 "person confirms them, as the attributes of an item.", group="build",
    params={"tag": {"type": "string"}, "nozzle": {"type": "string", "description": "N3, or the role: outlet"},
            "attrs": {"type": "object", "description": "{key: value} or {key: [value, uom]}"},
            "source": {"type": "string", "description": "design | vendor | calc | assumption | blueprint"},
            "status": {"type": "string", "description": "proposed | wip | confirmed — a person only"}},
    required=("tag", "nozzle", "attrs"))
def nozzle_attrs_set(ws, p, preview):
    from .write import merge_attrs
    tag = str(p["tag"]).strip()
    rec, parent, in_typ = ws.item_record(tag)
    if preview:
        rec = copy.deepcopy(rec)
    noz = str(p["nozzle"]).strip()
    comps = [c for c in rec.get("components", []) or [] if isinstance(c, dict) and c.get("kind", "nozzle") == "nozzle"]
    hit = [c for c in comps if c.get("name") == noz] or [c for c in comps if c.get("role") == noz]
    if not hit:
        names = ", ".join(f"{c.get('name')} ({c.get('role') or '-'})" for c in comps) or "-"
        raise OpError("not_a_nozzle", _("{tag} has no nozzle '{nozzle}' — nozzles: {list}").format(tag=tag, nozzle=noz, list=names))
    if len(hit) > 1:
        raise OpError("choose", _("{tag}: more nozzles have the role {role} — give the name: {list}").format(tag=tag, role=noz, list=", ".join(c.get("name") for c in hit)))
    comp = hit[0]
    attrs, changes = merge_attrs(ws, "nozzle", comp.get("attrs") if isinstance(comp.get("attrs"), dict) else {}, p["attrs"], p.get("source"), p.get("status"),
                                 specs=_nozzle_specs())
    changes = [f"{tag}:{comp.get('name')}: {c}" for c in changes]
    warnings = [_("{tag} is an object of the typical {code}: the values are written in the typical and are the same in every instance")
                .format(tag=tag, code=parent.get("code"))] if in_typ else []
    if preview:
        return {"changes": changes, "warnings": warnings}
    comp["attrs"] = attrs
    ws.save("pfd", _("attributes of {tag}:{nozzle}").format(tag=tag, nozzle=comp.get("name")))
    ws.load("pfd")
    return {"changes": changes, "warnings": warnings, "data": {"tag": tag, "nozzle": comp.get("name")}}
