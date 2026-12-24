"""0.16.4 — version V6 of the plan of the missing AI operations: blueprints and typicals (decision D10 of 24/12: yes — an import in
the project brings its attributes as proposed, an export into the shared library is a request a person approves).

    blueprints              the blueprints of the libraries (read)
    blueprint_show          one blueprint: its objects, control rows, lines, README (read)
    blueprint_import        a blueprint into the project, as a new typical or as a plain equipment (or into one); attributes proposed
    blueprint_export        a typical, an equipment or an item into the shared library — asked by an AI, a person approves first
    typical_from_equipment  a plain equipment made a typical, the equipment its instance 1 (openpnid typicalize)

They use the same functions as the dashboard and the command line (openpnid/blueprint.py), which write the model files themselves:
the operation takes a copy of those files first, so that a Load that refuses puts everything back.
"""

from __future__ import annotations

from ..i18n import _
from .core import OpError, op

FILES = ("pfd", "ctrl", "piping")


def _snapshot(ws, keys=FILES) -> None:
    """The files a function of blueprint.py is going to write: copied first (rollback), counted as saved by the operation."""
    for k in keys:
        mf = ws.models.files[k]
        if k not in ws._before:                                    # noqa: SLF001 — the workspace's own record of the files before
            ws._before[k] = mf.path.read_bytes() if mf.path.exists() else None      # noqa: SLF001
        if k not in ws.saved:
            ws.saved.append(k)


def _bp_error(e: Exception, what: str) -> OpError:
    if isinstance(e, FileNotFoundError):
        return OpError("unknown_entry", _("there is no blueprint '{what}' in the libraries (operation blueprints lists them)").format(what=what))
    return OpError("refused", str(e).strip("'\""))


@op("blueprints", "read", "0.16.4: the blueprints of the libraries (the shared ones of Settings and the project's): code, name, kind (typical, "
                          "equipment, item), objects, ports, where they come from.", group="build")
def blueprints(ws, p, preview):
    from .. import blueprint as bpm
    return {"data": {"blueprints": bpm.library(ws.db.config)}}


@op("blueprint_show", "read", "0.16.4: one blueprint: its objects (classes, roles, attributes), control rows, lines and README.", group="build",
    params={"what": {"type": "string", "description": "the code of a blueprint of the libraries, or a .p15bp file"}}, required=("what",))
def blueprint_show(ws, p, preview):
    from .. import blueprint as bpm
    try:
        d = bpm.show(p["what"], ws.db.config)
    except (FileNotFoundError, KeyError, ValueError) as e:
        raise _bp_error(e, p["what"]) from None
    return {"data": d}


@op("blueprint_import", "write", "0.16.4: a blueprint into the project — as a new typical (code: as_code, or the blueprint's), or as a plain equipment "
                                 "in a unit (as_equipment), or its objects into an equipment (into) — then the Loads. Its attributes arrive as "
                                 "proposed. Layers: structure, components, attrs, ctrl, lines (the lower ones always come).", group="build",
    params={"what": {"type": "string", "description": "the code of a blueprint, or a .p15bp file"},
            "as_code": {"type": "string", "description": "the code of the new typical (default: the blueprint's)"},
            "as_equipment": {"type": "boolean", "description": "a plain equipment instead of a typical"},
            "unit": {"type": "string", "description": "with as_equipment: cell + unit"}, "name": {"type": "string", "description": "with as_equipment: the name of the equipment"},
            "into": {"type": "integer", "description": "the objects into this equipment instead"},
            "layers": {"type": "array", "items": {"type": "string"}, "description": "default: all"},
            "ports": {"type": "object", "description": "with as_equipment / into: {PORT: TAG:nozzle} the ends in the project"}},
    required=("what",))
def blueprint_import(ws, p, preview):
    from .. import blueprint as bpm
    layers = p.get("layers") or list(bpm.LAYERS)
    equipment = bool(p.get("as_equipment")) or p.get("into") is not None
    if equipment and p.get("into") is None and not (p.get("unit") and p.get("name")):
        raise OpError("missing_parameter", _("as_equipment needs unit and name (or give into: an equipment id)"))
    try:
        meta = bpm.show(p["what"], ws.db.config)["blueprint"]
    except (FileNotFoundError, KeyError, ValueError) as e:
        raise _bp_error(e, p["what"]) from None
    what = _("blueprint {code}: {n} object(s)").format(code=meta.get("code"), n=len(meta.get("sub", [])))
    target = (_("into equipment #{id}").format(id=p["into"]) if p.get("into") is not None
              else _("as equipment '{name}' in unit {unit}").format(name=p.get("name"), unit=p.get("unit")) if equipment
              else _("as typical {code}").format(code=p.get("as_code") or meta.get("code")))
    changes = [f"{what} → {target}", _("layers: {list}").format(list=", ".join(bpm._layers(layers))), _("attributes: proposed")]     # noqa: SLF001
    if preview:
        return {"changes": changes}
    _snapshot(ws)
    try:
        if equipment:
            r = bpm.import_blueprint(ws.db, p["what"], None, layers, mode="equipment", unit=p.get("unit"), name=p.get("name"), into=p.get("into"),
                                     ports=p.get("ports") or {})
        else:
            r = bpm.import_blueprint(ws.db, p["what"], p.get("as_code"), layers)
    except (FileNotFoundError, KeyError, ValueError) as e:
        raise _bp_error(e, p["what"]) from None
    ws.reopen()
    ws.load("pfd")
    if equipment and (r.get("pending", {}).get("ctrl") or r.get("pending", {}).get("lines")):
        c = bpm.connect_pending(ws.db, r["pending"])
        r["warnings"] = list(r.get("warnings", [])) + list(c.get("warnings", []))
        ws.reopen()
    keys = [k for k in ("ctrl", "piping") if ws.models.files[k].path.exists()]
    if keys:
        ws.load(*keys)
    return {"changes": changes, "data": {"code": r.get("code"), "mode": r.get("mode"), "files": r.get("files", [])}, "warnings": list(r.get("warnings", []))}


@op("blueprint_export", "write", "0.16.4: a typical (typical), a plain equipment (equipment) or one item (tag) of the project into the shared library of "
                                 "the blueprints, under a code. Asked by an AI it waits for a person (the library is shared between projects). "
                                 "force replaces a blueprint with the same code.", group="build",
    params={"code": {"type": "string", "description": "the code of the blueprint"}, "typical": {"type": "string"}, "equipment": {"type": "integer"},
            "tag": {"type": "string"}, "force": {"type": "boolean"}},
    required=("code",))
def blueprint_export(ws, p, preview):
    from .. import blueprint as bpm
    given = [k for k in ("typical", "equipment", "tag") if p.get(k) not in (None, "")]
    if len(given) != 1:
        raise OpError("missing_parameter", _("give one of typical, equipment or tag"))
    src = given[0]
    change = _("blueprint {code} from {what} {ref} → the shared library").format(code=p["code"], what=src, ref=p[src])
    if preview:
        return {"changes": [change]}
    if ws.actor.restricted:
        from . import requests as rq
        req = rq.add(ws.root, "blueprint_export", p, ws.actor.name, [change])
        return {"changes": [], "data": {"needs_approval": True, "request": req["id"], "would": [change]},
                "warnings": [_("Nothing was changed. The library of the blueprints is shared between projects: request {n} waits for a person "
                               "(the page Requests, or: openpnid approve {n}).").format(n=req["id"])]}
    try:
        if src == "typical":
            out = bpm.export_typical(ws.db, p["typical"], None, force=bool(p.get("force")))
        elif src == "equipment":
            out = bpm.export_equipment(ws.db, int(p["equipment"]), p["code"], None, force=bool(p.get("force")))
        else:
            out = bpm.export_item(ws.db, p["tag"], p["code"], None, force=bool(p.get("force")))
    except FileExistsError as e:
        raise OpError("exists", str(e)) from None
    except (KeyError, ValueError) as e:
        raise OpError("refused", str(e).strip("'\"")) from None
    return {"changes": [change], "data": {"file": str(out)}}


@op("typical_from_equipment", "write", "0.16.4: makes a plain equipment a typical (code, name): its objects become the master objects with roles "
                                       "proposed from their class, the equipment its instance 1; the control rows that named its tags are written "
                                       "CODE.role. Then the Loads. The tags of the objects stay.", group="build",
    params={"equipment": {"type": "integer"}, "code": {"type": "string", "description": "UPPERCASE letters, digits and _"}, "name": {"type": "string"}},
    required=("equipment", "code"))
def typical_from_equipment(ws, p, preview):
    from .. import blueprint as bpm
    change = _("equipment #{id} → typical {code}, instance 1").format(id=p["equipment"], code=p["code"])
    if preview:
        eq = next((e for e in ws.data("pfd").get("equipment", []) or [] if str(e.get("id")) == str(p["equipment"])), None)
        if eq is None:
            raise OpError("unknown_equipment", _("there is no equipment with id {id} (operation equipment lists them)").format(id=p["equipment"]))
        return {"changes": [change]}
    _snapshot(ws, ("pfd", "ctrl"))
    try:
        r = bpm.typicalize(ws.db, int(p["equipment"]), p["code"], p.get("name"))
    except KeyError as e:
        raise OpError("unknown_equipment", str(e).strip("'\"")) from None
    except ValueError as e:
        raise OpError("refused", str(e)) from None
    ws.reopen()
    ws.load("pfd", "ctrl") if ws.models.files["ctrl"].path.exists() else ws.load("pfd")
    return {"changes": [change, _("roles: {list}").format(list=", ".join(r.get("roles", [])))], "data": {"roles": r.get("roles", [])},
            "warnings": list(r.get("warnings", []))}
