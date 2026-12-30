"""0.16.15 (point 89, steps 1 and 3): a P&ID read from a file enters the project through the operations, every value proposed.

    dexpi_import   a DEXPI file (1.3 Proteus or 2.0.1) of the project folder: preview = what it would add; otherwise the PFD model
                   (one equipment per DEXPI equipment, one for the valves and instruments), the battery limits in the BFD model, the
                   lines in the piping model — saved under the name of the actor and loaded, a failed Load takes everything back
    importers      the importers of the active plugins (a plugin that reads a PDF, an image, the file of another tool)
    file_import    an importer of a plugin reads a file and writes its reading as DEXPI in plugins/<name>/; then as dexpi_import

Decided on 27/12: "DEXPI now, the package later" — a reader writes DEXPI 2.0.1, the open standard, and OpenPnID reads it.
A reading is never a decision: the attribute values it brings are written `proposed` whoever runs the operation (a person confirms
them in the dashboard), with the source `assumption` (a drawing read by a program is not a document of the design). The dashboard
keeps its page DEXPI (a person imports a file of another tool into the model files, as before); the command `openpnid dexpi
--import FILE --apply` too.
"""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

from ..i18n import _
from .core import OpError, op


def _source_file(ws, file: str) -> Path:
    """The file named: relative to the project folder, or absolute. An AI or a plugin names only files inside the project folder."""
    f = Path(str(file or "")).expanduser()
    f = f if f.is_absolute() else ws.root / f
    if ws.actor.restricted:
        try:
            f.resolve().relative_to(ws.root.resolve())
        except ValueError:
            raise OpError("outside_project", _("{file}: an AI or a plugin reads only files inside the project folder — copy the file there first").format(file=file)) from None
    if not f.is_file():
        raise OpError("no_file", _("{file}: no such file").format(file=file))
    return f


def _read(ws, path: Path):
    from .. import dexpi_import as di
    try:
        return di.read(path, ws.db.catalog)
    except (OSError, ValueError, ET.ParseError) as e:
        raise OpError("not_dexpi", _("{file} is not a DEXPI file this program reads (1.3 Proteus or 2.0.1): {error}").format(file=path.name, error=e)) from None


def _what(prop) -> tuple[list, dict]:
    sm = prop.summary()
    changes = [_("{equipment} equipment, {inline} in-line objects, {instruments} instruments, {lines} lines, {terminals} off-page ends").format(**sm)]
    changes += [f"{e['class']} {e['tag'] or e['name']}" + (" — " + _("nozzles {n}").format(n=", ".join(n["name"] for n in e["nozzles"])) if e.get("nozzles") else "")
                for e in prop.equipment]
    changes += [f"{e['class']} {e['tag'] or e['name']}" for e in prop.inline]
    changes += [f"{e['class']} {e.get('letters', '')} {e.get('number', '')}".rstrip() for e in prop.instruments]
    data = {"drawing": prop.drawing, "summary": sm, "notes": list(prop.notes)}
    return changes, data


def _proposed(ws, created: list, warnings: list) -> None:
    """The attribute values of the objects just written: proposed, source assumption — a reading is never confirmed."""
    from .write import merge_attrs
    pfd = ws.data("pfd")
    want = {(ename, cls, iname) for _id, ename, cls, iname in created}
    for e in pfd.get("equipment", []):
        for s in e.get("sub", []) or []:
            if (e.get("name"), s.get("class"), s.get("name")) not in want or not isinstance(s.get("attrs"), dict) or not s["attrs"]:
                continue
            raw = {k: v for k, v in s["attrs"].items() if not isinstance(v, dict)}
            try:
                attrs, _ch = merge_attrs(ws, str(s.get("class")), {}, raw, "assumption", "proposed")
                s["attrs"] = dict(s["attrs"], **attrs)
            except OpError as err:
                warnings.append(_("{cls} {name}: attributes kept as read ({error})").format(cls=s.get("class"), name=s.get("name"), error=err.message))


def import_proposal(ws, prop, unit: str, name: str | None, preview: bool, source: str) -> dict:
    """The proposal of a DEXPI reading into the project (shared by dexpi_import and file_import)."""
    from .. import dexpi_import as di
    unit = str(unit or "").strip()
    if not unit.isdigit() or len(unit) != 5:
        raise OpError("bad_request", _("the unit is cell + unit, five digits (30050)"))
    if not ws.db.rows("SELECT 1 FROM unit u JOIN cell c ON c.id = u.cell_id WHERE c.code || u.code = ?", (unit,)):
        raise OpError("unknown_unit", _("unit {unit} is not in the BFD model: add it there first (operation units_add)").format(unit=unit))
    changes, data = _what(prop)
    data["source"] = source
    if preview:
        return {"changes": changes, "data": data, "warnings": [_("every attribute value of the reading is written proposed: a person confirms it")]}
    for key in ("bfd", "pfd", "piping"):                         # what the files were, for the rollback of a failed Load
        mf = ws.models.files[key]
        ws._before.setdefault(key, mf.path.read_bytes() if mf.path.exists() else None)
    try:
        r = di.apply(ws.db, prop, unit, name)
    except (ValueError, KeyError) as e:
        ws.rollback()
        raise OpError("bad_request", str(e.args[0] if e.args else e)) from None
    ws.reopen()
    warnings = list(r.get("warnings") or [])
    _proposed(ws, r["created"], warnings)
    what = _("import of {file}").format(file=source)
    ws.save("pfd", what)
    if ws.models.files["bfd"].path.exists():
        ws.save("bfd", what)
    ws.load("bfd", "pfd")
    c = di.connect_lines(ws.db, prop, r["created"])
    warnings += c["warnings"]
    if c["lines"]:
        ws.reopen()
        ws.save("piping", what)
        ws.load("piping")
    data.update(objects=len(r["created"]), lines=c["lines"])
    changes.append(_("Imported {n} objects and {m} line(s) from {file}: their values are proposed").format(n=len(r["created"]), m=c["lines"], file=source))
    return {"changes": changes, "data": data, "warnings": warnings}


@op("dexpi_import", "write", "0.16.15: imports a DEXPI file (1.3 Proteus or 2.0.1) of the project folder into a unit: the PFD model (one equipment per "
                             "DEXPI equipment, one for the valves and instruments, with their nozzles), the battery limits in the BFD model and the lines "
                             "in the piping model, loaded. Every attribute value of the reading is proposed. Run it with preview first: it says what it "
                             "would add and the notes of the reading (loops to wire, what DEXPI did not carry).",
    group="build",
    params={"file": {"type": "string", "description": "the DEXPI file, relative to the project folder (an AI: only inside it)"},
            "unit": {"type": "string", "description": "cell + unit that receives the objects, e.g. 30050 (it must exist in the BFD model)"},
            "name": {"type": "string", "description": "a base name for the equipment of the valves and instruments (default: the drawing)"}},
    required=("file", "unit"))
def dexpi_import(ws, p, preview):
    path = _source_file(ws, p["file"])
    return import_proposal(ws, _read(ws, path), p["unit"], p.get("name"), preview, path.name)


@op("importers", "read", "0.16.15: the importers of the active plugins — each reads a kind of file (a PDF, an image…) into a proposal; "
                          "file_import runs one.", group="read")
def importers_op(ws, p, preview):
    from .. import plugins
    rows = [{"plugin": name, "importer": r["name"], "title": r["title"], "extensions": r["extensions"]}
            for name, specs in plugins.importers().items() for r in specs]
    return {"data": {"importers": rows}}


@op("file_import", "write", "0.16.15: an importer of an active plugin reads a file of the project folder (a PDF, an image, the file of another "
                            "tool) and writes its reading as DEXPI in plugins/<plugin>/; the reading is then imported as dexpi_import does, every value "
                            "proposed. Preview first: the plugin reads, and nothing of the model changes.",
    group="build",
    params={"plugin": {"type": "string", "description": "the plugin (operation importers)"},
            "importer": {"type": "string", "description": "the importer of the plugin"},
            "file": {"type": "string", "description": "the file to read, relative to the project folder (an AI: only inside it)"},
            "unit": {"type": "string", "description": "cell + unit that receives the objects, e.g. 30050"},
            "name": {"type": "string", "description": "a base name for the equipment of the valves and instruments"}},
    required=("plugin", "importer", "file", "unit"))
def file_import(ws, p, preview):
    from .. import plugins
    src = _source_file(ws, p["file"])
    try:
        reading = plugins.run_importer(ws.root, p["plugin"], p["importer"], src)
    except ValueError as e:
        raise OpError("importer_failed", str(e)) from None
    out = import_proposal(ws, _read(ws, reading), p["unit"], p.get("name"), preview, src.name)
    out["data"]["reading"] = reading.relative_to(ws.root).as_posix()
    return out


@op("cfihos_export", "read", "0.16.41: the project as tables of CFIHOS 2.0 (by name only) — CSV files in 04_lists/cfihos: "
                             "master_tag_equipment_register.csv (tagged objects with their tag class name), piping_line_list.csv (lines), "
                             "tag_property_value.csv (values with a CFIHOS property name), tag_alias.csv (client tags) and cfihos_report.txt (what has no CFIHOS name, values "
                             "not confirmed). No CFIHOS code or definition is written; nothing in the model changes.", group="read")
def cfihos_export(ws, p, preview):
    from .. import cfihos_export as cfx
    ex = cfx.CfihosExporter(ws.db)
    files = ex.write(cfx.default_folder(ws.db))       # a read operation: the files are an output, the model is not touched
    return {"data": {"files": [f.relative_to(ws.root).as_posix() for f in files], **ex.counts,
                     "without_class": dict(sorted(ex.unmapped_classes.items())), "not_exported": dict(sorted(ex.unmapped_attrs.items())),
                     "not_confirmed": ex.not_confirmed}}


@op("cfihos_import", "write", "0.16.61: tables of CFIHOS 2.0 (by name only) into the project — the folder of CSV files the export writes, or those of "
                              "another system: master_tag_equipment_register.csv (required), tag_property_value.csv, piping_line_list.csv, "
                              "tag_alias.csv. The tag of the file is the client tag; an object that has it (or whose 15P tag it is) is updated, "
                              "the others are made in an equipment 'Imported from CFIHOS' of their unit. Everything proposed; nothing deleted; "
                              "lines are updated, not made. Units the project has not: refused (confirm_hierarchy) unless create_missing. "
                              "Preview first.", group="build",
    params={"folder": {"type": "string", "description": "the folder of the CSV tables (relative to the project, or absolute)"},
            "create_missing": {"type": "boolean", "description": "create the cells and units the file names and the project has not"}},
    required=("folder",))
def cfihos_import(ws, p, preview):
    from .. import cfihos_import as cfi
    from ..db import with_attr_defaults
    from .setup import units_add
    from .write import merge_attrs
    folder = Path(p["folder"]).expanduser()
    if not folder.is_absolute():
        folder = ws.root / folder
    try:
        tables = cfi.read_tables(folder)
    except ValueError as e:
        raise OpError("refused", str(e.args[0])) from None
    pfd, piping = ws.data("pfd"), ws.data("piping")
    pl = cfi.plan(ws.db, pfd, piping, tables)
    if pl["missing_units"] and not p.get("create_missing"):
        raise OpError("confirm_hierarchy", _("the file names units the project has not: {list} — confirm to create them (create_missing)").format(
            list=", ".join(pl["missing_units"])), {"missing": {"units": pl["missing_units"]}})
    changes, warnings = [], list(pl["unknown"]) + list(pl["warnings"])
    if pl["missing_units"]:
        cells = {r["code"] for r in ws.db.rows("SELECT code FROM cell")}
        res = units_add(ws, {"cells": [{"code": c, "name": _("Cell {code}").format(code=c)} for c in sorted({u[:2] for u in pl["missing_units"]} - cells)],
                             "units": [{"cell": u[:2], "code": u[2:], "name": _("Unit {code}").format(code=u)} for u in pl["missing_units"]]}, preview)
        changes += res.get("changes", [])
        pfd, piping = ws.data("pfd"), ws.data("piping")      # the Load of the BFD model opened the files again
    eqs = {(str(e.get("unit")), e.get("name")): e for e in pfd.get("equipment", []) or []}
    made = updated = 0
    for it in pl["items"]:
        try:
            if it["match"]:
                if it["typical"]:
                    warnings.append(_("{tag}: an object of an instance of {code} — its data belong to the typical: left out").format(tag=it["match"], code=it["typical"]))
                    continue
                rec, _parent, _typ = ws.item_record(it["match"])
                if it["attrs"]:
                    rec["attrs"], _ch = merge_attrs(ws, it["class"], rec.get("attrs") if isinstance(rec.get("attrs"), dict) else {}, it["attrs"], None, "proposed")
                if it["client"] and not rec.get("tag_client"):
                    rec["tag_client"] = it["client"]
                elif it["client"] and rec.get("tag_client") != it["client"]:
                    warnings.append(_("{tag}: client tag {old} kept (the file says {new})").format(tag=it["match"], old=rec["tag_client"], new=it["client"]))
                updated += 1
                changes.append(_("{tag}: {n} value(s) written, proposed").format(tag=it["match"], n=len(it["attrs"])))
                continue
            key = (it["unit"], cfi.EQUIPMENT_NAME)
            e = eqs.get(key)
            if e is None:
                e = {"unit": it["unit"], "name": cfi.EQUIPMENT_NAME, "sub": []}
                pfd.setdefault("equipment", []).append(e)
                eqs[key] = e
                changes.append(_("new equipment '{name}' in unit {unit}").format(name=cfi.EQUIPMENT_NAME, unit=it["unit"]))
            name = it["name"]
            if any(s.get("class") == it["class"] and s.get("name") == name for s in e.get("sub", []) or []):
                name = f"{name} ({it['tag']})"
            rec = {"class": it["class"], "name": name}
            if it["client"]:
                rec["tag_client"] = it["client"]
            if it["attrs"]:
                rec["attrs"], _ch = merge_attrs(ws, it["class"], {}, it["attrs"], None, "proposed")
            with_attr_defaults(rec)
            comps = ws.db.standard_components(it["class"], [], ("R",))
            if comps:
                rec["components"] = comps
            e.setdefault("sub", []).append(rec)
            made += 1
            changes.append(_("{client}: new {cls} '{name}' in unit {unit} (its tag comes at the Load)").format(client=it["client"] or it["tag"], cls=it["class"], name=name, unit=it["unit"]))
        except OpError as err:
            warnings.append(_("{tag}: {why} — left out").format(tag=it["tag"], why=err.message))
    classes = {r["code"] for r in ws.db.rows("SELECT code FROM pipe_class")}
    services = {r["code"] for r in ws.db.rows("SELECT code FROM line_service")}
    lines_done = 0
    for ln in pl["lines"]:
        rec = next((x for x in piping.get("lines", []) or [] if str(x.get("number")) == str(ln["number"]) and not x.get("typical")), None)
        if rec is None:
            warnings.append(_("line {name}: a line of an instance — its data belong to the typical: left out").format(name=ln["name"]))
            continue
        f = dict(ln["fields"])
        if f.get("pipe_class") and f["pipe_class"] not in classes:
            warnings.append(_("line {name}: piping class {c} is not a class of the project — left out").format(name=ln["name"], c=f.pop("pipe_class")))
        if f.get("service") and f["service"] not in services:
            warnings.append(_("line {name}: service code {c} is not a service of the project — left out").format(name=ln["name"], c=f.pop("service")))
        if f:
            rec.update(f)
            lines_done += 1
            changes.append(_("line {n:04d}: {fields}").format(n=ln["number"], fields=", ".join(f"{k} = {v}" for k, v in f.items())))
    changes.append(_("{made} new object(s), {updated} updated, {lines} line(s) updated; {left} left out; {missing} object(s) of the project not in "
                     "the file (nothing deleted)").format(made=made, updated=updated, lines=lines_done, left=len(pl["unknown"]), missing=pl["not_in_file"]))
    if preview:
        return {"changes": changes, "warnings": warnings, "data": {"made": made, "updated": updated, "lines": lines_done}}
    if made or updated:
        ws.save("pfd", _("import of the CFIHOS tables {folder}").format(folder=folder.name))
    if lines_done:
        ws.save("piping", _("import of the CFIHOS tables {folder}").format(folder=folder.name))
    ws.load(*[k for k in ("pfd", "piping") if (k == "pfd" and (made or updated)) or (k == "piping" and lines_done)])
    return {"changes": changes, "warnings": warnings, "data": {"made": made, "updated": updated, "lines": lines_done, "left_out": len(pl["unknown"])}}
