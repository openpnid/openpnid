"""Blueprints (0.10) — a typical detached from its project, exported to a library and imported into another project.

A blueprint holds what the MASTER of a typical owns (ARCHITETTURA §10): structure (classes, roles, names with {n},
behaviour, ports), components with their attributes, attributes, and the control data written per role (setpoints,
alarms, thresholds, loops, interlocks, equipment states). Nothing of the instances: no tags, units, streams, balance.
From 0.11 the typical's P&ID page (layout layer) joins it.
0.11.9 (second part): a blueprint can also be made from a plain equipment or from one tagged item (kind: typical | equipment |
item); it can be imported as a plain equipment (a copy with the data expanded, no typical) or into an existing equipment;
the library has show / rename / delete; a typical that came from a blueprint can be compared with it (diff) and updated
from it (or the blueprint re-exported from the typical).

File: <CODE>.p15bp = a zip with
    blueprint.json   {format, code, name, description, version, hash, exported_at, origin_project, catalogs, language,
                      sub: [...], ports: [...]}
    ctrl.json        {equipment_states, setpoints, alarms, thresholds, loops, interlocks} with TYPICAL.role references
    README.md        human summary
Library: ~/.local/share/openpnid/blueprints (XDG) + toolchain.blueprints (project.json) + OPENPNID_BLUEPRINTS / P15_BLUEPRINTS (os.pathsep separated: ':' on Linux / macOS, ';' on Windows).

Import is layered — every layer needs the ones below it:
    structure (always) -> components -> attrs -> ctrl
and writes the MODEL FILES (pfd_model.json 'typicals', ctrl_model.json sections), never the database: then `load`.
Imported attribute values are all 'proposed' with source 'blueprint' (never confirmed). Attribute keys and component
roles unknown to this toolchain's catalogs are dropped with a list; control rows that refer to objects outside the
typical (real tags) are dropped with a list ("to connect").
"""

import hashlib
import json
import os
import re
import zipfile
from datetime import date, datetime
from pathlib import Path

from . import interlock_logic as L
from .db import PKG_DIR, ProjectDB
from .i18n import _
from .project import DATA_DIR

FORMAT = "p15bp-1"
LAYERS = ("structure", "components", "attrs", "ctrl", "lines")     # lines (0.11): the typical's internal lines of the piping model
SUFFIX = ".p15bp"
CTRL_SECTIONS = ("equipment_states", "setpoints", "alarms", "thresholds", "loops", "interlocks")
KINDS = ("typical", "equipment", "item")     # 0.11.9: what the blueprint was made from
PENDING = "ZZBPX"                           # 0.11.9: placeholder prefix of the object references of an equipment-mode import, until the PFD Load gives the tags


# --------------------------------------------------------------------- library
def library_folders(config: dict | None = None) -> list[Path]:
    out = [DATA_DIR / "blueprints"]
    for extra in (config or {}).get("toolchain", {}).get("blueprints", []) or []:
        out.append(Path(extra).expanduser())
    for extra in (os.environ.get("OPENPNID_BLUEPRINTS") or os.environ.get("P15_BLUEPRINTS", "")).split(os.pathsep):
        if extra.strip():
            out.append(Path(extra.strip()).expanduser())
    return out


def library(config: dict | None = None) -> list[dict]:
    """Blueprints found in the library folders: [{code, name, version, description, path, exported_at, origin_project}]."""
    out, seen = [], set()
    for folder in library_folders(config):
        if not folder.is_dir():
            continue
        for f in sorted(folder.glob("*" + SUFFIX)):
            try:
                meta = read(f)["blueprint"]
            except (OSError, KeyError, ValueError, zipfile.BadZipFile):
                continue
            key = (meta.get("code"), str(f))
            if key in seen:
                continue
            seen.add(key)
            out.append({"code": meta.get("code"), "name": meta.get("name", ""), "version": meta.get("version", ""),
                        "description": meta.get("description", ""), "path": str(f), "exported_at": meta.get("exported_at", ""),
                        "origin_project": meta.get("origin_project", ""), "objects": len(meta.get("sub", [])),
                        "kind": meta.get("kind", "typical"), "hash": meta.get("hash", ""),
                        "ports": [{"code": p_.get("code"), "direction": p_.get("direction", ""), "name": p_.get("name", "")} for p_ in meta.get("ports", [])]})
    return out


def read(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        bp = json.loads(z.read("blueprint.json").decode("utf-8"))
        ctrl = json.loads(z.read("ctrl.json").decode("utf-8")) if "ctrl.json" in z.namelist() else {}
        lines = json.loads(z.read("lines.json").decode("utf-8")) if "lines.json" in z.namelist() else []
        layout = json.loads(z.read("layout.json").decode("utf-8")) if "layout.json" in z.namelist() else {}     # 0.11.13
    if bp.get("format") != FORMAT:
        raise ValueError(_("{file}: not a openpnid blueprint (format {format})").format(file=path, format=bp.get("format")))
    return {"blueprint": bp, "ctrl": ctrl, "lines": lines, "layout": layout}


def preview_objects(what: str, config: dict | None = None) -> dict:
    """0.15.49 (point 40): what an import would bring, before it is made — {code, name, kind, objects: [{index, class, role, name,
    service}]} in the order of the blueprint (the index is the one import_blueprint(edits=…) takes)."""
    data = read(find(what, config))
    bp = data["blueprint"]
    objs = [{"index": i, "class": s.get("class") or "", "role": s.get("role") or "", "name": s.get("name") or "", "service": s.get("service") or ""}
            for i, s in enumerate(bp.get("sub", []) or []) if isinstance(s, dict)]
    return {"code": bp.get("code"), "name": bp.get("name") or "", "kind": bp.get("kind") or "typical", "objects": objs}


def find(what: str, config: dict | None = None) -> Path:
    """A path, or a code looked up in the library."""
    p = Path(what).expanduser()
    if p.is_file():
        return p
    for b in library(config):
        if b["code"] == what:
            return Path(b["path"])
    raise FileNotFoundError(_("blueprint '{what}' not found (file or library code; see: openpnid blueprint list)").format(what=what))


# ---------------------------------------------------------------------- export
def _catalog_versions() -> dict:
    out = {}
    for name in ("equipment_catalog.json", "attr_catalog.json", "component_catalog.json", "behaviours.json"):
        f = PKG_DIR / name
        if f.exists():
            out[name] = hashlib.sha256(f.read_bytes()).hexdigest()[:12]
    return out


def _hash(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _refs(rec: dict) -> list[str]:
    """Every object reference in a control row (tag or TYPICAL.role)."""
    out = [rec.get(k) for k in ("tag", "controller", "pv", "cascade_from", "target") if rec.get(k)]
    out += [o.get("tag") for o in rec.get("outputs", []) if o.get("tag")]
    if rec.get("logic"):
        from . import interlock_logic as L
        try:
            out += [t.obj for t in L.refs(L.parse(rec["logic"])) if t.kind not in ("state", "interlock")]
        except L.LogicError:
            pass
    return out


def _is_role_ref(ref: str, code: str) -> bool:
    return ref.startswith(code + ".")


def _proposed_roles(subs: list) -> list[str]:
    """Roles proposed by class for objects without one: tk, pu, pu_2… (as typicalize does)."""
    counts, roles = {}, []
    for sub in subs:
        cls = str(sub.get("class", "x")).lower()
        counts[cls] = counts.get(cls, 0) + 1
        roles.append(cls if counts[cls] == 1 else f"{cls}_{counts[cls]}")
    return roles


def _rewrite_refs(text: str, mapping: dict[str, str]) -> str:
    for old, new in mapping.items():
        text = re.sub(rf"(?<![A-Z0-9_.]){re.escape(old)}(?![A-Z0-9_])", new, text)
    return text


def _ctrl_for(ctrl: dict, code: str, owned: set[str], mapping: dict[str, str], equipment_id=None, typical: str | None = None) -> tuple[dict, list[str]]:
    """Control rows owned by the objects (refs in `owned`, written as TYPICAL.role or real tags), with every reference rewritten
    through `mapping` (-> CODE.role). Rows that refer to objects outside are kept and listed as external."""
    ctrl_out, external = {}, []
    for sec in CTRL_SECTIONS:
        rows = []
        for rec in ctrl.get(sec, []):
            if sec == "equipment_states":
                if (typical and rec.get("typical") == typical) or (equipment_id is not None and rec.get("equipment") is not None
                                                                     and str(rec["equipment"]) == str(equipment_id)):
                    rows.append({"typical": code, "states": rec.get("states", [])})
                continue
            main = rec.get("tag") or rec.get("controller") or rec.get("target")
            if not main or main not in owned:
                continue
            for ref in _refs(rec):
                if ref not in owned:
                    external.append(f"{sec}: {main} -> {ref}")
            rows.append(json.loads(_rewrite_refs(json.dumps(rec, ensure_ascii=False), mapping)))
        if rows:
            ctrl_out[sec] = rows
    return ctrl_out, external


def _lines_for(piping: dict, code: str, owned: set[str], mapping: dict[str, str], typical: str | None = None) -> list[dict]:
    """Lines of the piping model whose two ends are nozzles of the objects (numbers and suggested values left out)."""
    out = []
    for ln in piping.get("lines", []):
        if typical:
            if ln.get("typical") != typical:
                continue
        else:
            ends = [str(ln.get(k, "")).split(":")[0] for k in ("from", "to")] + [str(x) for x in (ln.get("inline") or [])]
            if not all(e in owned for e in ends):
                continue
        d = {k: v for k, v in ln.items() if k not in ("numbers", "number", "typical")}
        if mapping:                                   # every tag of the objects (ends, in-line items) -> CODE.role
            d = json.loads(_rewrite_refs(json.dumps(d, ensure_ascii=False), mapping))
        if d.get("values"):
            d["values"] = {c: {k: v for k, v in props.items() if not (isinstance(v, (list, tuple)) and len(v) > 2 and v[2] == "suggested")}
                           for c, props in d["values"].items()}
            d["values"] = {c: v for c, v in d["values"].items() if v} or None
            if not d["values"]:
                del d["values"]
        out.append(d)
    return out


def _layout(db: ProjectDB, code: str) -> dict:
    """0.11.13: the layout layer of a typical — the geometry of its TYP page of the P&ID, if drawn."""
    from xml.etree import ElementTree as ET
    from .pid.extras import layout_for_typical
    pcode = db.scalar("SELECT code FROM project")
    drawing = db.root / db.config["paths"].get("pid", "03_schematics/pid") / f"{pcode}-PID-001.drawio"
    if not drawing.exists():
        return {}
    try:
        return layout_for_typical(ET.parse(drawing).getroot(), code)
    except ET.ParseError:
        return {}


def _write_blueprint(db: ProjectDB, code: str, name: str, description: str, sub: list, ports: list, ctrl_out: dict, lines_out: list,
                     external: list, kind: str, out: Path | None, force: bool, layout: dict | None = None) -> Path:
    p = db.rows("SELECT * FROM project")[0]
    today = date.today().isoformat()
    bp = {"format": FORMAT, "kind": kind, "code": code, "name": name, "description": description or "",
          "version": today.replace("-", "."), "exported_at": datetime.now().isoformat(timespec="seconds"),
          "origin_project": f"{p['code']} — {p['name']}", "language": db.config.get("project", {}).get("language", "en"),
          "catalogs": _catalog_versions(), "sub": sub, "ports": ports, "external_references": external}
    from . import role_catalog
    own_roles = role_catalog.used_layer(db.ccat or {}, sub)          # 0.15.89 (point 52): the roles of the library / project it uses travel with it
    if own_roles:
        bp["roles"] = own_roles
    bp["hash"] = _hash({"sub": sub, "ports": ports, "ctrl": ctrl_out, "lines": lines_out})
    if out is None:
        folder = library_folders(db.config)[0]
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / f"{code}{SUFFIX}"
    out = Path(out)
    if out.suffix != SUFFIX:
        out = out.with_suffix(SUFFIX)
    if out.exists() and not force:
        raise FileExistsError(_("{file} exists — use --force to overwrite").format(file=out))
    bp["n_lines"] = len(lines_out)
    bp["layout_cells"] = len((layout or {}).get("cells", {}))          # 0.11.13
    readme = _readme(bp, ctrl_out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("blueprint.json", json.dumps(bp, indent=2, ensure_ascii=False) + "\n")
        z.writestr("ctrl.json", json.dumps(ctrl_out, indent=2, ensure_ascii=False) + "\n")
        if lines_out:
            z.writestr("lines.json", json.dumps(lines_out, indent=2, ensure_ascii=False) + "\n")
        if layout:
            z.writestr("layout.json", json.dumps(layout, indent=1, ensure_ascii=False) + "\n")
        z.writestr("README.md", readme)
    return out


def _models(db: ProjectDB) -> tuple[dict, dict, dict]:
    pfd = json.loads(db.model_path("pfd").read_text(encoding="utf-8"))
    ctrl_path, piping_path = db.model_path("ctrl"), db.model_path("piping")
    ctrl = json.loads(ctrl_path.read_text(encoding="utf-8")) if ctrl_path.exists() else {}
    piping = json.loads(piping_path.read_text(encoding="utf-8")) if piping_path.exists() else {}
    return pfd, ctrl, piping


def export_typical(db: ProjectDB, code: str, out: Path | None = None, force: bool = False) -> Path:
    """Typical `code` of the PFD model file -> <library>/<code>.p15bp (or `out`)."""
    pfd, ctrl, piping = _models(db)
    typ = next((t for t in pfd.get("typicals", []) if t.get("code") == code), None)
    if typ is None:
        raise KeyError(_("typical '{code}' not in {file} — a plain equipment becomes a typical with: openpnid typicalize <id> --code {code}")
                       .format(code=code, file=db.model_path("pfd").name))
    owned = {f"{code}.{s.get('role')}" for s in typ.get("sub", [])}
    ctrl_out, external = _ctrl_for(ctrl, code, owned, {}, typical=code)
    lines_out = _lines_for(piping, code, owned, {}, typical=code)
    sub = json.loads(json.dumps(typ.get("sub", [])))
    return _write_blueprint(db, code, typ.get("name", code), typ.get("description", ""), sub, typ.get("ports", []), ctrl_out, lines_out,
                            external, "typical", out, force, layout=_layout(db, code))


def _equipment_objects(db: ProjectDB, pfd: dict, equipment_id: int) -> tuple[dict, list, dict]:
    """The plain equipment of the PFD model file with its objects and their current tags: (eq, subs, tag_by_index)."""
    eq = next((e for e in pfd.get("equipment", []) if e.get("id") is not None and int(e["id"]) == equipment_id), None)
    if eq is None:
        raise KeyError(_("equipment id {id} not in {file}").format(id=equipment_id, file=db.model_path("pfd").name))
    if eq.get("typical"):
        raise ValueError(_("equipment #{id} is an instance of {typical}: export the typical").format(id=equipment_id, typical=eq["typical"]))
    subs = eq.get("sub", []) or []
    if not subs:
        raise ValueError(_("equipment #{id} has no tagged items").format(id=equipment_id))
    tag_by_key = {(r["class_code"], r["name"]): r["tag15p"] for r in db.rows(
        "SELECT se.class_code, se.name, t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
        "WHERE se.equipment_id = ? AND se.status = 'active'", (equipment_id,))}
    tags = {i: tag_by_key.get((s.get("class"), s.get("name"))) for i, s in enumerate(subs)}
    return eq, subs, tags


def _objects_blueprint(db: ProjectDB, code: str, subs: list, tags: dict, ctrl: dict, piping: dict, equipment_id=None) -> tuple[list, dict, list, list]:
    """Objects of an equipment (or one of them) as blueprint objects: roles by class, same_as resolved into own data, references
    (pv, drives, outputs, control rows, lines) rewritten as CODE.role. Returns (sub, ctrl_out, lines_out, external)."""
    roles = _proposed_roles(subs)
    mapping, name_to_role = {}, {}
    for i, s in enumerate(subs):
        if tags.get(i):
            mapping[tags[i]] = f"{code}.{roles[i]}"
        name_to_role[s.get("name")] = roles[i]
    sub = []
    for i, s in enumerate(subs):
        x = json.loads(json.dumps(s))
        for k in ("seq", "tag", "tag_client", "id", "same_as_ctrl"):
            x.pop(k, None)
        if x.get("same_as"):                       # a copy keeps the master's data as its own in the blueprint
            sid = db.scalar("SELECT sub_equipment_id FROM v_tag WHERE tag15p = ?", (tags.get(i),)) if tags.get(i) else None
            if sid is not None:
                for k in ("attrs", "components", "behaviour", "model"):
                    x.pop(k, None)
                x.update(db.item_model_data(sid))
            x.pop("same_as", None)
        x["role"] = roles[i]
        for k in ("pv", "drives"):
            if isinstance(x.get(k), str):
                x[k] = mapping.get(x[k]) or (f"{code}.{name_to_role[x[k]]}" if x[k] in name_to_role else x[k])
        if isinstance(x.get("mounted_on"), str) and ":" in x["mounted_on"]:     # 0.13.0: HOST:nozzle — the host as CODE.role
            host, noz = (p.strip() for p in x["mounted_on"].rsplit(":", 1))
            x["mounted_on"] = (mapping.get(host) or (f"{code}.{name_to_role[host]}" if host in name_to_role else host)) + ":" + noz
        for o in x.get("outputs", []) or []:
            if isinstance(o, dict) and isinstance(o.get("tag"), str):
                o["tag"] = mapping.get(o["tag"]) or (f"{code}.{name_to_role[o['tag']]}" if o["tag"] in name_to_role else o["tag"])
        sub.append(x)
    owned = set(mapping)
    ctrl_out, external = _ctrl_for(ctrl, code, owned, mapping, equipment_id=equipment_id)
    lines_out = _lines_for(piping, code, owned, mapping)
    return sub, ctrl_out, lines_out, external


def export_equipment(db: ProjectDB, equipment_id: int, code: str, out: Path | None = None, force: bool = False) -> Path:
    """0.11.9: a plain equipment of the PFD model -> blueprint (kind equipment): its objects with roles proposed by class, its
    control rows and internal lines rewritten as CODE.role. The equipment itself stays as it is."""
    if not re.match(r"^[A-Z][A-Z0-9_]*$", code):
        raise ValueError(_("typical code '{code}': UPPERCASE letters, digits and _").format(code=code))
    pfd, ctrl, piping = _models(db)
    eq, subs, tags = _equipment_objects(db, pfd, equipment_id)
    sub, ctrl_out, lines_out, external = _objects_blueprint(db, code, subs, tags, ctrl, piping, equipment_id=equipment_id)
    return _write_blueprint(db, code, eq.get("name", code), eq.get("description", ""), sub, [], ctrl_out, lines_out, external, "equipment", out, force)


def export_item(db: ProjectDB, tag: str, code: str, out: Path | None = None, force: bool = False) -> Path:
    """0.11.9: one tagged item (by tag) -> blueprint (kind item) with its attributes, components and control rows."""
    if not re.match(r"^[A-Z][A-Z0-9_]*$", code):
        raise ValueError(_("typical code '{code}': UPPERCASE letters, digits and _").format(code=code))
    row = db.rows("SELECT se.equipment_id, se.class_code, se.name, e.typical_code FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                  "JOIN equipment e ON e.id = se.equipment_id WHERE t.tag15p = ? AND se.status = 'active'", (tag,))
    if not row:
        raise KeyError(_("tag '{tag}' not found (active items only)").format(tag=tag))
    if row[0]["typical_code"]:
        raise ValueError(_("{tag} is an object of typical {typical}: export the typical").format(tag=tag, typical=row[0]["typical_code"]))
    pfd, ctrl, piping = _models(db)
    eq, subs, tags = _equipment_objects(db, pfd, int(row[0]["equipment_id"]))
    idx = next((i for i, s in enumerate(subs) if s.get("class") == row[0]["class_code"] and s.get("name") == row[0]["name"]), None)
    if idx is None:
        raise KeyError(_("{tag}: its record is not in the PFD model file (Load first)").format(tag=tag))
    one = [subs[idx]]
    sub, ctrl_out, lines_out, external = _objects_blueprint(db, code, one, {0: tags.get(idx)}, ctrl, piping)
    for x in sub:                                   # alone: a loop's pv / outputs and a drive's machine are outside
        for k in ("pv", "drives", "mounted_on"):
            if isinstance(x.get(k), str) and not x[k].startswith(code + "."):
                external.append(f"{k}: {x[k]}"); del x[k]
        if x.get("outputs"):
            outs = [o for o in x["outputs"] if str(o.get("tag", "")).startswith(code + ".")]
            dropped = [o.get("tag") for o in x["outputs"] if o not in outs]
            external += [f"outputs: {d}" for d in dropped]
            if outs:
                x["outputs"] = outs
            else:
                del x["outputs"]
    return _write_blueprint(db, code, subs[idx].get("name", code), subs[idx].get("service", ""), sub, [], ctrl_out, lines_out, external, "item", out, force)


def _readme(bp: dict, ctrl: dict) -> str:
    lines = [f"# Blueprint {bp['code']} — {bp['name']}", "", bp.get("description") or "", "", f"- kind: {bp.get('kind', 'typical')}",
             f"- version {bp['version']}, exported {bp['exported_at']} from {bp['origin_project']}",
             f"- {len(bp['sub'])} objects, {len(bp.get('ports', []))} ports; control: " +
             (", ".join(f"{len(v)} {k}" for k, v in ctrl.items()) or "none") + f"; lines: {bp.get('n_lines', 0)}", "", "## Objects", "",
             "| role | class | name | behaviour | attrs | components |", "|---|---|---|---|---|---|"]
    for s in bp["sub"]:
        lines.append(f"| {s.get('role', '')} | {s.get('class', '')} | {s.get('name', '')} | {s.get('behaviour', '')} | "
                     f"{len(s.get('attrs', {}))} | {len(s.get('components', []))} |")
    if bp.get("layout_cells"):
        lines.append(f"- P&ID layout of the TYP page: {bp['layout_cells']} cells (applied to the TYP page at the next `pid` after an import as typical)")   # i18n: skip
    if bp.get("ports"):
        lines += ["", "## Ports", ""] + [f"- {p['code']} ({p.get('direction', '')}) {p.get('name', '')}" for p in bp["ports"]]
    if bp.get("external_references"):
        lines += ["", "## External references (to connect after import)", ""] + [f"- {x}" for x in bp["external_references"]]
    lines += ["", "Import: `openpnid blueprint import <file> [--as CODE] [--layers structure,components,attrs,ctrl]`", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------------- import
def _import_sub(db: ProjectDB, bp: dict, layers: list[str], pfd: dict) -> tuple[list, list[str]]:
    """The blueprint objects as typical objects (roles kept, refs CODE.role -> role), catalogs checked, imported values proposed."""
    warnings, dropped_attrs, dropped_roles = [], [], []
    roles_known = set((db.ccat or {}).get("roles", {}))
    bp_roles = {s.get("role") for s in bp.get("sub", [])}
    legacy = db.catalog.get("legacy_loop_classes", [])
    legacy_sw = db.legacy_switches()
    sub = []
    for s in bp.get("sub", []):
        if s.get("class") in legacy_sw:             # 0.10.8: blueprint of 0.10.7 with LSH / ZSO...: class LS / ZS + switch_function
            new_cls, fn = legacy_sw[s["class"]]
            s = dict(s, **{"class": new_cls}, attrs=dict(s.get("attrs") or {}))
            s["attrs"].setdefault("switch_function", fn)
        x = {k: s[k] for k in ("class", "role", "name") if k in s}
        if x.get("class") in legacy:
            x["class"] = "LOOP"
        for k in ("service", "behaviour", "optional", "model", "drives", "letters", "pv", "outputs"):
            if s.get(k) not in (None, "", 0, []):
                x[k] = json.loads(json.dumps(s[k]))
        local = lambda r: r.split(".", 1)[1] if isinstance(r, str) and r.startswith(bp["code"] + ".") else r
        if x.get("pv"):
            x["pv"] = local(x["pv"])
            if x["pv"] not in bp_roles:
                warnings.append(_("{role}: pv '{ref}' is outside the blueprint — connect it by hand").format(role=x.get("role"), ref=x["pv"]))
                del x["pv"]
        if x.get("outputs"):
            keep = []
            for o in x["outputs"]:
                o["tag"] = local(o.get("tag") or o.get("to"))
                if o["tag"] in bp_roles:
                    keep.append(o)
                else:
                    warnings.append(_("{role}: output '{ref}' is outside the blueprint — connect it by hand").format(role=x.get("role"), ref=o["tag"]))
            x["outputs"] = keep
            if not keep:
                del x["outputs"]
        if x.get("drives"):
            x["drives"] = local(x["drives"])
            if x["drives"] not in bp_roles:
                del x["drives"]
        if isinstance(s.get("mounted_on"), str) and ":" in s["mounted_on"]:     # 0.13.0: in a typical the host is a role of the same typical
            host, noz = (p.strip() for p in s["mounted_on"].rsplit(":", 1))
            if local(host) in bp_roles:
                x["mounted_on"] = f"{local(host)}:{noz}"
            else:
                warnings.append(_("{role}: mounted_on '{ref}' is outside the blueprint — mount it by hand").format(role=x.get("role"), ref=s["mounted_on"]))
        if "model" in x:
            if not any(f"{m.get('maker')}/{m.get('model')}" == x["model"] for m in pfd.get("models", [])):
                warnings.append(_("{role}: model '{model}' is not in this project's 'models' — dropped").format(role=x.get("role"), model=x["model"]))
                del x["model"]
        if "components" in layers and s.get("components"):
            comps = []
            for c in s["components"]:
                if c.get("role") and roles_known and c["role"] not in roles_known:
                    dropped_roles.append(f"{x.get('role')}.{c.get('name')}: {c['role']}")
                    c = {k: v for k, v in c.items() if k != "role"}
                c = json.loads(json.dumps(c))
                if "attrs" in layers and c.get("attrs"):
                    c["attrs"] = _proposed(c["attrs"])
                else:
                    c.pop("attrs", None)
                comps.append(c)
            x["components"] = comps
        if "attrs" in layers and s.get("attrs"):
            allowed = db.allowed_attr_keys(s.get("class", ""))
            attrs = {}
            for k, v in s["attrs"].items():
                if k in allowed:
                    attrs[k] = v
                else:
                    dropped_attrs.append(f"{x.get('role')}: {k}")
            if attrs:
                x["attrs"] = _proposed(attrs)
        sub.append(x)
    if dropped_attrs:
        warnings.append(_("{n} attribute(s) not in this toolchain's catalogs dropped: {items}").format(n=len(dropped_attrs), items="; ".join(dropped_attrs)))
    if dropped_roles:
        warnings.append(_("{n} component role(s) not in the component catalog dropped: {items}").format(n=len(dropped_roles), items="; ".join(dropped_roles)))
    return sub, warnings


def _import_ctrl(ctrl_in: dict, old: str, code: str, ctrl: dict, il_prefix: str | None = None, external: list | None = None) -> tuple[dict, list[str]]:
    """Control rows of the blueprint for this project: references OLD.role -> CODE.role, rows on missing states or on objects
    outside dropped (listed), interlock codes renamed and kept unique. Returns ({section: rows}, warnings)."""
    warnings = []
    states = {s.get("code") for s in ctrl.get("states", [])}
    to_connect, il_renamed, out = [], {}, {}
    il_prefix = il_prefix or code
    for sec, rows in (ctrl_in or {}).items():
        kept = []
        for rec in rows:
            rec = json.loads(json.dumps(rec).replace(f'"{old}.', f'"{code}.'))
            if rec.get("logic"):
                rec["logic"] = re.sub(rf"\b{re.escape(old)}\.", f"{code}.", rec["logic"])
            if sec == "equipment_states":
                rec["typical"] = code
                missing = [s for s in rec.get("states", []) if s not in states]
                if missing:
                    warnings.append(_("equipment_states: states {states} do not exist in this project — row dropped").format(states=", ".join(missing)))
                    continue
            else:
                ext = [r for r in _refs(rec) if not _is_role_ref(r, code)]
                if ext:
                    to_connect.append(f"{sec}: {rec.get('tag') or rec.get('controller') or rec.get('target')} -> {', '.join(ext)}")
                    if external is not None:
                        external.append((sec, rec))
                    continue
                st = rec.get("state")
                if st and st != "*" and st not in states:
                    warnings.append(_("{section}: state {state} does not exist in this project — row {ref} dropped").format(section=sec, state=st, ref=rec.get("tag")))
                    continue
                nxt = rec.get("next_state")          # 0.10.15: thresholds — the state the plant goes to
                if nxt and nxt not in states:
                    warnings.append(_("{section}: next_state {state} does not exist in this project — row {ref} dropped").format(section=sec, state=nxt, ref=rec.get("tag")))
                    continue
                if rec.get("logic"):                 # 0.10.15: interlock terms state:XXX — the load of the ctrl model would refuse them
                    bad = sorted({t.obj for t in L.refs(L.parse(rec["logic"])) if t.kind == "state" and t.obj not in states})
                    if bad:
                        warnings.append(_("{section}: {ref} uses the state(s) {states}, which do not exist in this project — row dropped "
                                          "(add the states to the control model, then import again or copy the row by hand)")
                                        .format(section=sec, ref=rec.get("code") or rec.get("target"), states=", ".join(bad)))
                        continue
                if sec == "interlocks":
                    first = rec["code"]
                    rec["code"] = re.sub(rf"^IL-{re.escape(old)}", f"IL-{il_prefix}", rec["code"]) if old != il_prefix else rec["code"]
                    if any(x.get("code") == rec["code"] for x in ctrl.get("interlocks", [])):
                        rec["code"] = f"{rec['code']}-{il_prefix}"
                    il_renamed[first] = rec["code"]
            kept.append(rec)
        if sec == "interlocks" and kept:            # 0.10.15: IL-x terms follow the renamed codes; a term to a missing interlock drops the row
            known = {x.get("code") for x in ctrl.get("interlocks", [])}
            for _pass in range(len(kept)):
                known_now = known | {r["code"] for r in kept}
                drop = []
                for rec in kept:
                    if not rec.get("logic"):
                        continue
                    rec["logic"] = re.sub(r"\bIL-[A-Z0-9][A-Z0-9_-]*", lambda m: il_renamed.get(m[0], m[0]), rec["logic"])
                    try:
                        miss = sorted({t.obj for t in L.refs(L.parse(rec["logic"])) if t.kind == "interlock" and t.obj not in known_now})
                    except L.LogicError:
                        miss = []
                    if miss:
                        warnings.append(_("interlocks: {ref} uses the interlock(s) {codes}, not in this project nor in the blueprint — row dropped")
                                        .format(ref=rec["code"], codes=", ".join(miss)))
                        drop.append(rec)
                if not drop:
                    break
                kept = [r for r in kept if r not in drop]
        if kept:
            out[sec] = kept
    if to_connect and external is None:          # with `external` the caller decides (update keeps the typical's own copies)
        warnings.append(_("{n} control row(s) refer to objects outside the typical and were dropped — to connect by hand: {items}")
                        .format(n=len(to_connect), items="; ".join(to_connect)))
    return out, warnings


def _import_lines(lines_in: list, old: str, code: str, piping: dict, typical: bool = True) -> tuple[list, list[str]]:
    """Lines of the blueprint for this project's piping model (codes rewritten, classes and services checked)."""
    warnings, out = [], []
    have_cls = {c.get("code") for c in piping.get("pipe_classes", [])}
    have_svc = {s["code"] for s in styles_services()} | {s.get("code") for s in piping.get("services", [])}
    for ln in lines_in or []:
        ln = json.loads(json.dumps(ln).replace(f'"{old}.', f'"{code}.'))
        if typical:
            ln["typical"] = code
        else:
            ln.pop("typical", None)
        if ln.get("pipe_class") and ln["pipe_class"] not in have_cls:
            warnings.append(_("line {frm} -> {to}: pipe class {cls} is not in this project — import it (openpnid pipeclass import {cls}) or change it")
                            .format(frm=ln.get("from"), to=ln.get("to"), cls=ln["pipe_class"]))
        if ln.get("service") and ln["service"] not in have_svc:
            warnings.append(_("line {frm} -> {to}: service {svc} is not in this project — add it to the piping model's 'services'")
                            .format(frm=ln.get("from"), to=ln.get("to"), svc=ln["service"]))
        out.append(ln)
    return out, warnings


def _layers(layers: list[str]) -> list[str]:
    for l in layers:
        if l not in LAYERS:
            raise ValueError(_("unknown layer '{layer}' (use {allowed})").format(layer=l, allowed=", ".join(LAYERS)))
    depth = max(LAYERS.index(l) for l in layers) if layers else 0
    return list(LAYERS[:depth + 1])              # lower layers are always included


def import_blueprint(db: ProjectDB, what: str, as_code: str | None, layers: list[str], mode: str = "typical",
                     unit: str | None = None, name: str | None = None, into: int | None = None, ports: dict | None = None,
                     edits: dict | None = None) -> dict:
    """Blueprint -> model files. mode 'typical' (default): a new typical in pfd_model.json (+ its control rows and lines).
    mode 'equipment' (0.11.9): a plain equipment (a copy with the data expanded, no typical) in `unit`, or its objects added
    to the equipment `into`; the control rows and lines come after the PFD Load gives the tags (returned as 'pending',
    written by connect_pending). Returns {code, mode, source, layers, files, warnings, pending?, equipment_index?}."""
    layers = _layers(layers)
    src = find(what, db.config)
    data = read(src)
    bp, ctrl_in, lines_in = data["blueprint"], data["ctrl"], data.get("lines", [])
    layout = data.get("layout") or {}
    from . import role_catalog
    roles_in = lambda: role_catalog.merge_into_project(db.root, db.config, db.ccat or {}, bp.get("roles") or {})     # noqa: E731 — 0.15.89 (point 52), once the import went through
    pfd_path = db.model_path("pfd")
    pfd = json.loads(pfd_path.read_text(encoding="utf-8"))
    old_loops = {}                                  # blueprints before 0.10.5: loops in ctrl.json -> fields of the LOOP object
    for lp in (ctrl_in or {}).pop("loops", []) if ctrl_in else []:
        ctl = str(lp.get("controller", ""))
        if ctl.startswith(bp["code"] + "."):
            old_loops[ctl.split(".", 1)[1]] = lp
    for s in bp.get("sub", []):
        if s.get("role") in old_loops:
            s.setdefault("pv", old_loops[s["role"]].get("pv"))
            s.setdefault("outputs", old_loops[s["role"]].get("outputs", []))
    sub, warnings = _import_sub(db, bp, layers, pfd)
    from .db import with_attr_defaults
    for x in sub:                                 # 0.15.58 (point 55): new objects take the defaults of their class (XV: FC)
        with_attr_defaults(x)
    for k, ch in (edits or {}).items():           # 0.15.49 (point 40): names and descriptions changed in the preview, by object
        if isinstance(k, int) and 0 <= k < len(sub):
            for key in ("name", "service"):
                v = str((ch or {}).get(key) or "").strip()
                if v:
                    sub[k][key] = v
                elif key == "service" and key in (ch or {}):
                    sub[k].pop("service", None)
    files = []
    if mode == "typical":
        code = as_code or bp["code"]
        if not re.match(r"^[A-Z][A-Z0-9_]*$", code):
            raise ValueError(_("typical code '{code}': UPPERCASE letters, digits and _").format(code=code))
        if any(t.get("code") == code for t in pfd.get("typicals", [])):
            raise ValueError(_("typical '{code}' already exists in {file} — import it with another code: --as CODE").format(code=code, file=pfd_path.name))
        typ = {"code": code, "name": bp.get("name", code), "description": bp.get("description", ""), "sub": sub,
               "ports": bp.get("ports", []),
               "origin": {"blueprint": bp["code"], "version": bp.get("version"), "hash": bp.get("hash"), "file": src.name,
                          "imported_at": datetime.now().isoformat(timespec="seconds"), "layers": layers}}
        pfd.setdefault("typicals", []).append(typ)
        _save(pfd_path, pfd)
        files.append(str(pfd_path.relative_to(db.root).as_posix()))
        if "ctrl" in layers and ctrl_in:
            ctrl_path = db.model_path("ctrl")
            ctrl = json.loads(ctrl_path.read_text(encoding="utf-8")) if ctrl_path.exists() else {"level": "CTRL"}
            rows, w = _import_ctrl(ctrl_in, bp["code"], code, ctrl)
            warnings += w
            for sec, kept in rows.items():
                ctrl.setdefault(sec, []).extend(kept)
            _save(ctrl_path, ctrl)
            files.append(str(ctrl_path.relative_to(db.root).as_posix()))
        if "lines" in layers and lines_in:
            piping_path = db.model_path("piping")
            piping = json.loads(piping_path.read_text(encoding="utf-8")) if piping_path.exists() else {"level": "PIPING"}
            lines, w = _import_lines(lines_in, bp["code"], code, piping)
            warnings += w
            piping.setdefault("lines", []).extend(lines)
            _save(piping_path, piping)
            files.append(str(piping_path.relative_to(db.root).as_posix()))
        if layout:                                   # 0.11.13: the TYP page of the P&ID gets the blueprint's layout at the next `pid`
            lpath = db.root / db.config["paths"].get("pid", "03_schematics/pid") / "layouts" / f"{code}.json"
            lpath.parent.mkdir(parents=True, exist_ok=True)
            lpath.write_text(json.dumps(layout, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            files.append(str(lpath.relative_to(db.root).as_posix()))
        return {"code": code, "mode": mode, "source": str(src), "layers": layers, "files": files, "warnings": roles_in() + warnings}
    if mode != "equipment":
        raise ValueError(_("mode '{mode}': use typical or equipment").format(mode=mode))
    # ---- equipment mode: objects without roles, names without {n}, refs by name; control rows and lines pending
    role_name = {}
    for x in sub:
        nm = re.sub(r"\s+", " ", str(x.get("name", "")).replace("{n}", "")).strip() or x.get("role")
        role_name[x["role"]] = nm
    objs = []
    for x in sub:
        o = {k: v for k, v in x.items() if k != "role"}
        o["name"] = role_name[x["role"]]
        for k in ("pv", "drives"):
            if isinstance(o.get(k), str) and o[k] in role_name:
                o[k] = role_name[o[k]]
        if isinstance(o.get("mounted_on"), str) and ":" in o["mounted_on"]:     # 0.13.0: role:nozzle -> name:nozzle (same equipment, no tag yet)
            host, noz = (p.strip() for p in o["mounted_on"].rsplit(":", 1))
            if host in role_name:
                o["mounted_on"] = f"{role_name[host]}:{noz}"
            else:
                o.pop("mounted_on")
        for out in o.get("outputs", []) or []:
            if isinstance(out, dict) and out.get("tag") in role_name:
                out["tag"] = role_name[out["tag"]]
        objs.append(o)
    eqs = pfd.setdefault("equipment", [])
    if into is not None:
        idx = next((i for i, e in enumerate(eqs) if e.get("id") is not None and int(e["id"]) == int(into)), None)
        if idx is None:
            raise KeyError(_("equipment id {id} not in {file}").format(id=into, file=pfd_path.name))
        if eqs[idx].get("typical"):
            raise ValueError(_("equipment #{id} is an instance of {typical}: add the object to the typical").format(id=into, typical=eqs[idx]["typical"]))
        have = {(s_.get("class"), s_.get("name")) for s_ in eqs[idx].get("sub", []) or []}
        for o in objs:
            while (o.get("class"), o["name"]) in have:
                o["name"] += " (bp)"
            have.add((o.get("class"), o["name"]))
        eqs[idx].setdefault("sub", []).extend(objs)
        eq_name = eqs[idx].get("name", "")
    else:
        if not unit:
            raise ValueError(_("a new equipment needs its unit (cell + unit, e.g. 30010)"))
        eq_name = (name or "").strip() or bp.get("name", bp["code"])
        if any(e.get("name") == eq_name and str(e.get("unit")) == str(unit) for e in eqs):
            raise ValueError(_("an equipment named '{name}' already exists in unit {unit}").format(name=eq_name, unit=unit))
        eqs.append({"name": eq_name, "unit": str(unit), "description": bp.get("description", ""), "sub": objs,
                    "origin": {"blueprint": bp["code"], "version": bp.get("version"), "hash": bp.get("hash"), "file": src.name,
                               "imported_at": datetime.now().isoformat(timespec="seconds"), "layers": layers, "mode": "equipment"}})
        idx = len(eqs) - 1
    _save(pfd_path, pfd)
    files.append(str(pfd_path.relative_to(db.root).as_posix()))
    pending = {"equipment_index": idx, "equipment_name": eq_name, "unit": str(eqs[idx].get("unit", "")),
               "objects": [{"class": o.get("class"), "name": o["name"], "role": x["role"]} for o, x in zip(objs, sub)],
               "ctrl": {}, "lines": [], "il_prefix": re.sub(r"[^A-Z0-9]", "", eq_name.upper())[:12] or "EQ"}
    if "ctrl" in layers and ctrl_in:
        ctrl_path = db.model_path("ctrl")
        ctrl = json.loads(ctrl_path.read_text(encoding="utf-8")) if ctrl_path.exists() else {"level": "CTRL"}
        rows, w = _import_ctrl(ctrl_in, bp["code"], PENDING, ctrl, il_prefix=pending["il_prefix"])
        rows.pop("equipment_states", None)          # per typical: an equipment gets them by hand (equipment id)
        warnings += w
        pending["ctrl"] = rows
    if "lines" in layers and lines_in:
        piping_path = db.model_path("piping")
        piping = json.loads(piping_path.read_text(encoding="utf-8")) if piping_path.exists() else {"level": "PIPING"}
        lines, w = _import_lines(lines_in, bp["code"], PENDING, piping, typical=False)
        warnings += w
        # 0.11.13: a port end becomes the end the user gives for that port (TAG:nozzle of this project, or a terminal BL-…);
        # lines to ports without an end are left out and listed
        ports = {k: v.strip() for k, v in (ports or {}).items() if v and v.strip()}
        kept, left = [], {}
        for ln in lines:
            for k in ("from", "to"):
                v = str(ln.get(k, ""))
                if v.startswith("port:"):
                    pc = v[5:]
                    if pc in ports:
                        ln[k] = ports[pc]
                    else:
                        left.setdefault(pc, 0)
                        left[pc] += 1
            if not any(str(ln.get(k, "")).startswith("port:") for k in ("from", "to")):
                kept.append(ln)
        pending["lines"] = kept
        if left:
            warnings.append(_("{n} line(s) from / to the ports {ports} left out: give each port its end in this project (--port {first}=TAG:nozzle) or draw them with Connections")
                            .format(n=sum(left.values()), ports=", ".join(sorted(left)), first=sorted(left)[0]))
        unknown = sorted(set(ports) - {p_.get("code") for p_ in bp.get("ports", [])})
        if unknown:
            warnings.append(_("ports not in the blueprint, ignored: {ports}").format(ports=", ".join(unknown)))
    return {"code": bp["code"], "mode": mode, "source": str(src), "layers": layers, "files": files, "warnings": roles_in() + warnings,
            "pending": pending, "equipment_index": idx}


def connect_pending(db: ProjectDB, pending: dict) -> dict:
    """0.11.9, after the PFD Load of an equipment-mode import: the control rows and lines kept aside get the real tags of the
    new objects (__BP__.role -> tag) and go into the model files. Returns {ctrl_rows, lines, files, warnings}."""
    pfd_path = db.model_path("pfd")
    pfd = json.loads(pfd_path.read_text(encoding="utf-8"))
    eqs = pfd.get("equipment", [])
    idx = pending["equipment_index"]
    eq = eqs[idx] if idx < len(eqs) and eqs[idx].get("name") == pending["equipment_name"] else \
        next((e for e in eqs if e.get("name") == pending["equipment_name"] and str(e.get("unit")) == pending["unit"]), None)
    warnings, files = [], []
    if eq is None or eq.get("id") is None:
        return {"ctrl_rows": 0, "lines": 0, "files": files, "warnings": [_("the new equipment has no id yet (the PFD Load failed): control rows and lines not written")]}
    mapping = {}
    for o in pending["objects"]:
        t = db.scalar("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.equipment_id = ? "
                      "AND se.class_code = ? AND se.name = ? AND se.status = 'active'", (int(eq["id"]), o["class"], o["name"]))
        if t:
            mapping[f"{PENDING}.{o['role']}"] = t
    n_rows = n_lines = 0
    if pending.get("ctrl"):
        ctrl_path = db.model_path("ctrl")
        ctrl = json.loads(ctrl_path.read_text(encoding="utf-8")) if ctrl_path.exists() else {"level": "CTRL"}
        for sec, rows in pending["ctrl"].items():
            for rec in rows:
                txt = json.dumps(rec, ensure_ascii=False)
                for k, v in mapping.items():
                    txt = txt.replace(k, v)
                if PENDING in txt:
                    warnings.append(_("{section}: a row still refers to an object without tag — dropped: {row}").format(section=sec, row=txt[:80]))
                    continue
                ctrl.setdefault(sec, []).append(json.loads(txt))
                n_rows += 1
        if n_rows:
            _save(ctrl_path, ctrl)
            files.append(str(ctrl_path.relative_to(db.root).as_posix()))
    if pending.get("lines"):
        piping_path = db.model_path("piping")
        piping = json.loads(piping_path.read_text(encoding="utf-8")) if piping_path.exists() else {"level": "PIPING"}
        for ln in pending["lines"]:
            txt = json.dumps(ln, ensure_ascii=False)
            for k, v in mapping.items():
                txt = txt.replace(k, v)
            if PENDING in txt:
                warnings.append(_("line {frm} -> {to}: an end has no tag — dropped").format(frm=ln.get("from"), to=ln.get("to")))
                continue
            piping.setdefault("lines", []).append(json.loads(txt))
            n_lines += 1
        if n_lines:
            _save(piping_path, piping)
            files.append(str(piping_path.relative_to(db.root).as_posix()))
    return {"ctrl_rows": n_rows, "lines": n_lines, "files": files, "warnings": warnings}


# -------------------------------------------------------------- library management (0.11.9)
def show(what: str, config: dict | None = None) -> dict:
    """Everything of a blueprint for a page or a listing: meta, objects, control rows, lines, README."""
    src = find(what, config)
    data = read(src)
    with zipfile.ZipFile(src) as z:
        readme = z.read("README.md").decode("utf-8") if "README.md" in z.namelist() else ""
    return {"path": str(src), "blueprint": data["blueprint"], "ctrl": data["ctrl"], "lines": data["lines"], "readme": readme}


def rename(what: str, new_code: str, config: dict | None = None) -> Path:
    """A library blueprint gets a new code: the file is rewritten (code, role references, interlock codes) and renamed."""
    if not re.match(r"^[A-Z][A-Z0-9_]*$", new_code):
        raise ValueError(_("typical code '{code}': UPPERCASE letters, digits and _").format(code=new_code))
    src = find(what, config)
    data = read(src)
    old = data["blueprint"]["code"]
    out = src.with_name(f"{new_code}{SUFFIX}")
    if out.exists() and out != src:
        raise FileExistsError(_("{file} exists").format(file=out))
    bp = json.loads(json.dumps(data["blueprint"]).replace(f'"{old}.', f'"{new_code}.'))
    bp["code"] = new_code
    ctrl = json.loads(json.dumps(data["ctrl"]).replace(f'"{old}.', f'"{new_code}.').replace(f'"IL-{old}', f'"IL-{new_code}'))
    for rows in ctrl.values():
        for rec in rows:
            if isinstance(rec, dict) and rec.get("logic"):
                rec["logic"] = re.sub(rf"\b{re.escape(old)}\.", f"{new_code}.", rec["logic"])
                rec["logic"] = re.sub(rf"\bIL-{re.escape(old)}", f"IL-{new_code}", rec["logic"])
    lines = json.loads(json.dumps(data["lines"]).replace(f'"{old}.', f'"{new_code}.'))
    bp["hash"] = _hash({"sub": bp["sub"], "ports": bp.get("ports", []), "ctrl": ctrl, "lines": lines})
    with zipfile.ZipFile(src) as z:
        others = {n: z.read(n) for n in z.namelist() if n not in ("blueprint.json", "ctrl.json", "lines.json", "README.md")}
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("blueprint.json", json.dumps(bp, indent=2, ensure_ascii=False) + "\n")
        z.writestr("ctrl.json", json.dumps(ctrl, indent=2, ensure_ascii=False) + "\n")
        if lines:
            z.writestr("lines.json", json.dumps(lines, indent=2, ensure_ascii=False) + "\n")
        z.writestr("README.md", _readme(dict(bp, n_lines=len(lines)), ctrl))
        for n, b in others.items():
            z.writestr(n, b)
    if out != src:
        src.unlink()
    tmp.replace(out)
    return out


def delete(what: str, config: dict | None = None) -> Path:
    """Remove a blueprint file from the library (the projects that imported it are not touched)."""
    src = find(what, config)
    src.unlink()
    return src


# ---------------------------------------------------------- compare and update (0.11.9)
def _typical_as_blueprint(db: ProjectDB, code: str) -> dict | None:
    """The typical of the project in blueprint form (sub, ports, ctrl, lines), to compare with the library."""
    pfd, ctrl, piping = _models(db)
    typ = next((t for t in pfd.get("typicals", []) if t.get("code") == code), None)
    if typ is None:
        return None
    owned = {f"{code}.{s.get('role')}" for s in typ.get("sub", [])}
    ctrl_out, _ext = _ctrl_for(ctrl, code, owned, {}, typical=code)
    return {"code": code, "name": typ.get("name", code), "description": typ.get("description", ""), "sub": typ.get("sub", []),
            "ports": typ.get("ports", []), "ctrl": ctrl_out, "lines": _lines_for(piping, code, owned, {}, typical=code), "origin": typ.get("origin")}


def _plain(v):
    """Attribute value without its status / source (for a comparison of the values only)."""
    if isinstance(v, dict):
        return (v.get("value"), v.get("uom"))
    if isinstance(v, list):
        return (v[0], v[1] if len(v) > 1 else None)
    return (v, None)


def diff(db: ProjectDB, code: str, what: str | None = None) -> dict:
    """Project typical vs library blueprint (the one it came from, or `what`). Returns {blueprint, path, same, items: [(kind, text)]}:
    objects added / removed / changed (fields, attribute values, components), ports, control rows, lines."""
    mine = _typical_as_blueprint(db, code)
    if mine is None:
        raise KeyError(_("typical '{code}' not in the PFD model").format(code=code))
    ref = what or (mine.get("origin") or {}).get("blueprint") or (code if any(b["code"] == code for b in library(db.config)) else None)
    if not ref:
        raise KeyError(_("typical {code} did not come from a blueprint and the library has none with its code: give the blueprint to compare with").format(code=code))
    src = find(ref, db.config)
    data = read(src)
    bp, bcode = data["blueprint"], data["blueprint"]["code"]
    items = []

    def norm_sub(sub, from_code):
        out = {}
        for s in sub:
            x = json.loads(json.dumps(s).replace(f'"{from_code}.', '"@.'))
            x.pop("origin", None)
            out[x.get("role")] = x
        return out
    a, b = norm_sub(mine["sub"], code), norm_sub(bp.get("sub", []), bcode)
    for role in sorted(set(b) - set(a)):
        items.append(("added_in_blueprint", _("object {role} ({cls} {name}) is in the blueprint, not in the typical").format(role=role, cls=b[role].get("class"), name=b[role].get("name", ""))))
    for role in sorted(set(a) - set(b)):
        items.append(("only_in_typical", _("object {role} ({cls} {name}) is in the typical, not in the blueprint").format(role=role, cls=a[role].get("class"), name=a[role].get("name", ""))))
    for role in sorted(set(a) & set(b)):
        x, y = a[role], b[role]
        for k in ("class", "name", "service", "behaviour", "model", "drives", "pv", "mounted_on", "letters", "optional"):
            if (x.get(k) or None) != (y.get(k) or None):
                items.append(("field", _("{role}.{field}: typical '{mine}', blueprint '{theirs}'").format(role=role, field=k, mine=x.get(k, ""), theirs=y.get(k, ""))))
        xo = [o.get("tag") for o in x.get("outputs", []) or []]
        yo = [o.get("tag") for o in y.get("outputs", []) or []]
        if xo != yo:
            items.append(("field", _("{role}.outputs: typical {mine}, blueprint {theirs}").format(role=role, mine=", ".join(map(str, xo)) or "—", theirs=", ".join(map(str, yo)) or "—")))
        xa, ya = x.get("attrs") or {}, y.get("attrs") or {}
        for k in sorted(set(xa) | set(ya)):
            if k not in ya:
                items.append(("attr", _("{role}.{key}: only in the typical ({value})").format(role=role, key=k, value=_plain(xa[k])[0])))
            elif k not in xa:
                items.append(("attr", _("{role}.{key}: only in the blueprint ({value})").format(role=role, key=k, value=_plain(ya[k])[0])))
            elif _plain(xa[k]) != _plain(ya[k]):
                items.append(("attr", _("{role}.{key}: typical {mine}, blueprint {theirs}").format(role=role, key=k, mine=_plain(xa[k])[0], theirs=_plain(ya[k])[0])))
        xc = {c.get("name"): c for c in x.get("components", []) or []}
        yc = {c.get("name"): c for c in y.get("components", []) or []}
        for n in sorted(set(xc) | set(yc)):
            if n not in yc:
                items.append(("component", _("{role}.{name}: component only in the typical").format(role=role, name=n)))
            elif n not in xc:
                items.append(("component", _("{role}.{name}: component only in the blueprint").format(role=role, name=n)))
            else:
                for k in ("kind", "role", "direction", "description"):
                    if (xc[n].get(k) or None) != (yc[n].get(k) or None):
                        items.append(("component", _("{role}.{name}.{field}: typical '{mine}', blueprint '{theirs}'").format(role=role, name=n, field=k, mine=xc[n].get(k, ""), theirs=yc[n].get(k, ""))))
                ca, cb = xc[n].get("attrs") or {}, yc[n].get("attrs") or {}
                for k in sorted(set(ca) | set(cb)):
                    if _plain(ca.get(k)) != _plain(cb.get(k)):
                        items.append(("component", _("{role}.{name}.{key}: typical {mine}, blueprint {theirs}").format(role=role, name=n, key=k, mine=_plain(ca.get(k))[0], theirs=_plain(cb.get(k))[0])))
    pa = {p_.get("code"): p_ for p_ in mine["ports"]}
    pb = {p_.get("code"): p_ for p_ in bp.get("ports", [])}
    for c in sorted(set(pa) ^ set(pb)):
        items.append(("port", _("port {code}: {where}").format(code=c, where=_("only in the typical") if c in pa else _("only in the blueprint"))))
    for c in sorted(set(pa) & set(pb)):                         # 0.15.38: the fields of a port
        for k in ("direction", "name", "kind", "service", "size", "description"):
            x, y = pa[c].get(k), pb[c].get(k)
            if k == "kind":
                x, y = x or "process", y or "process"
            if (x if x not in ("", None) else None) != (y if y not in ("", None) else None):
                items.append(("port", _("port {code}.{field}: typical '{mine}', blueprint '{theirs}'").format(code=c, field=k, mine=x or "", theirs=y or "")))

    def rows_set(ctrl, from_code):
        out = set()
        for sec, rows in ctrl.items():
            for rec in rows:
                r = json.loads(json.dumps(rec).replace(f'"{from_code}.', '"@.'))
                if r.get("logic"):
                    r["logic"] = re.sub(rf"\b{re.escape(from_code)}\.", "@.", r["logic"])
                if sec == "interlocks" and r.get("code"):
                    r["code"] = re.sub(rf"^IL-{re.escape(from_code)}", "IL-@", r["code"])
                r.pop("typical", None)
                out.add((sec, json.dumps(r, sort_keys=True, ensure_ascii=False)))
        return out
    ca, cb = rows_set(mine["ctrl"], code), rows_set(data["ctrl"], bcode)
    for sec, r in sorted(cb - ca):
        items.append(("ctrl", _("{section}: row only in the blueprint: {row}").format(section=sec, row=r[:120])))
    for sec, r in sorted(ca - cb):
        items.append(("ctrl", _("{section}: row only in the typical: {row}").format(section=sec, row=r[:120])))

    def lines_set(lines, from_code):
        return {json.dumps(json.loads(json.dumps(ln).replace(f'"{from_code}.', '"@.')), sort_keys=True, ensure_ascii=False) for ln in lines}
    la, lb = lines_set(mine["lines"], code), lines_set(data["lines"], bcode)
    for r in sorted(lb - la):
        items.append(("line", _("line only in the blueprint: {row}").format(row=r[:120])))
    for r in sorted(la - lb):
        items.append(("line", _("line only in the typical: {row}").format(row=r[:120])))
    return {"blueprint": bcode, "path": str(src), "version": bp.get("version"), "hash": bp.get("hash"),
            "imported": (mine.get("origin") or {}), "same": not items, "items": items}


def update_from_blueprint(db: ProjectDB, code: str, what: str | None, layers: list[str]) -> dict:
    """The project typical takes the blueprint's content for the layers asked (structure always): objects, ports, and — for the
    ctrl / lines layers — its control rows and lines replaced by the blueprint's. Values the typical already had with the
    same value keep their status; new values are proposed. The instances are untouched (they follow the typical at the
    PFD Load). Returns {code, blueprint, files, warnings}."""
    layers = _layers(layers)
    pfd_path = db.model_path("pfd")
    pfd = json.loads(pfd_path.read_text(encoding="utf-8"))
    typ = next((t for t in pfd.get("typicals", []) if t.get("code") == code), None)
    if typ is None:
        raise KeyError(_("typical '{code}' not in the PFD model").format(code=code))
    ref = what or (typ.get("origin") or {}).get("blueprint") or (code if any(b["code"] == code for b in library(db.config)) else None)
    if not ref:
        raise KeyError(_("typical {code} did not come from a blueprint and the library has none with its code: give the blueprint to update from").format(code=code))
    src = find(ref, db.config)
    data = read(src)
    bp, ctrl_in, lines_in = data["blueprint"], data["ctrl"], data.get("lines", [])
    sub, warnings = _import_sub(db, bp, layers, pfd)
    old = {s.get("role"): s for s in typ.get("sub", [])}
    for x in sub:                                   # a value the typical already had: its status stays (confirmed stays confirmed)
        o = old.get(x.get("role"))
        if not o:
            continue
        for k, v in (x.get("attrs") or {}).items():
            if k in (o.get("attrs") or {}) and _plain(v) == _plain(o["attrs"][k]):
                x["attrs"][k] = o["attrs"][k]
        for c in x.get("components", []) or []:
            oc = next((cc for cc in o.get("components", []) or [] if cc.get("name") == c.get("name")), None)
            if oc:
                for k, v in (c.get("attrs") or {}).items():
                    if k in (oc.get("attrs") or {}) and _plain(v) == _plain(oc["attrs"][k]):
                        c["attrs"][k] = oc["attrs"][k]
        if "attrs" not in layers and o.get("attrs"):
            x["attrs"] = o["attrs"]
        if "components" not in layers and o.get("components"):
            x["components"] = o["components"]
    gone = sorted(set(old) - {x.get("role") for x in sub})
    if gone:
        warnings.append(_("objects of the typical not in the blueprint, removed (their instances are retired at the PFD Load): {roles}").format(roles=", ".join(gone)))
    typ["sub"] = sub
    typ["ports"] = bp.get("ports", [])
    typ["name"] = bp.get("name", typ.get("name", code))
    typ["description"] = bp.get("description", typ.get("description", ""))
    typ["origin"] = {"blueprint": bp["code"], "version": bp.get("version"), "hash": bp.get("hash"), "file": src.name,
                     "imported_at": datetime.now().isoformat(timespec="seconds"), "layers": layers, "updated": True}
    _save(pfd_path, pfd)
    files = [str(pfd_path.relative_to(db.root).as_posix())]
    owned_prefix = f"{code}."
    if "ctrl" in layers:
        ctrl_path = db.model_path("ctrl")
        ctrl = json.loads(ctrl_path.read_text(encoding="utf-8")) if ctrl_path.exists() else {"level": "CTRL"}
        removed, removed_rows = 0, []
        for sec in CTRL_SECTIONS:
            keep = []
            for rec in ctrl.get(sec, []):
                if sec == "equipment_states":
                    mine = rec.get("typical") == code
                else:
                    main = rec.get("tag") or rec.get("controller") or rec.get("target") or ""
                    mine = str(main).startswith(owned_prefix)
                if mine:
                    removed += 1
                    removed_rows.append((sec, json.dumps(rec, sort_keys=True, ensure_ascii=False)))
                else:
                    keep.append(rec)
            if sec in ctrl:
                ctrl[sec] = keep
        external = []
        rows, w = _import_ctrl(ctrl_in, bp["code"], code, ctrl, external=external)
        kept_ext, dropped_ext = 0, []
        for sec, rec in external:                   # a row with references outside the typical (an interlock on real tags): the typical's own copy stays
            key = (sec, json.dumps(rec, sort_keys=True, ensure_ascii=False))
            if key in removed_rows:
                rows.setdefault(sec, []).append(rec)
                kept_ext += 1
            else:
                dropped_ext.append(f"{sec}: {rec.get('tag') or rec.get('controller') or rec.get('target')}")
        if kept_ext:
            warnings.append(_("{n} control row(s) with references outside the typical kept as they were").format(n=kept_ext))
        if dropped_ext:
            warnings.append(_("{n} control row(s) refer to objects outside the typical and were dropped — to connect by hand: {items}")
                            .format(n=len(dropped_ext), items="; ".join(dropped_ext)))
        warnings += w
        added = 0
        for sec, kept in rows.items():
            ctrl.setdefault(sec, []).extend(kept)
            added += len(kept)
        _save(ctrl_path, ctrl)
        files.append(str(ctrl_path.relative_to(db.root).as_posix()))
        warnings.append(_("control rows of {code}: {removed} replaced by {added} from the blueprint").format(code=code, removed=removed, added=added))
    if "lines" in layers:
        piping_path = db.model_path("piping")
        piping = json.loads(piping_path.read_text(encoding="utf-8")) if piping_path.exists() else {"level": "PIPING"}
        before = len(piping.get("lines", []))
        piping["lines"] = [ln for ln in piping.get("lines", []) if ln.get("typical") != code]
        lines, w = _import_lines(lines_in, bp["code"], code, piping)
        warnings += w
        piping["lines"].extend(lines)
        _save(piping_path, piping)
        files.append(str(piping_path.relative_to(db.root).as_posix()))
        warnings.append(_("lines of {code}: {removed} replaced by {added} from the blueprint (numbers assigned again at the piping Load)")
                        .format(code=code, removed=before - len(piping["lines"]) + len(lines), added=len(lines)))
    return {"code": code, "blueprint": bp["code"], "files": files, "warnings": warnings}


def styles_services() -> list[dict]:
    from .piping import styles
    return styles().get("services", [])


def _proposed(attrs: dict) -> dict:
    """Every imported value becomes proposed / blueprint (never confirmed)."""
    out = {}
    for k, v in attrs.items():
        if isinstance(v, dict):
            v = dict(v, source="blueprint", status="proposed")
        elif isinstance(v, list):
            v = list(v) + [None] * (4 - len(v))
            v = [v[0], v[1], "blueprint", "proposed"]
        else:
            v = [v, None, "blueprint", "proposed"]
        out[k] = v
    return out


def _save(path: Path, data: dict) -> None:
    import shutil
    if path.exists():
        shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# ------------------------------------------------------------------- typicalize
def typicalize(db: ProjectDB, equipment_id: int, code: str, name: str | None = None) -> dict:
    """A plain equipment (own 'sub') of the PFD model -> typical `code` + the equipment as its instance n = 1.
    Roles proposed from the class (tk, pu, pu_2…); names kept (no '{n}': warning). The control model's references to
    the equipment's objects (real tags) are rewritten as CODE.role so that `load` accepts them."""
    if not re.match(r"^[A-Z][A-Z0-9_]*$", code):
        raise ValueError(_("typical code '{code}': UPPERCASE letters, digits and _").format(code=code))
    pfd_path = db.model_path("pfd")
    pfd = json.loads(pfd_path.read_text(encoding="utf-8"))
    if any(t.get("code") == code for t in pfd.get("typicals", [])):
        raise ValueError(_("typical '{code}' already exists").format(code=code))
    eq = next((e for e in pfd.get("equipment", []) if e.get("id") is not None and int(e["id"]) == equipment_id), None)
    if eq is None:
        raise KeyError(_("equipment id {id} not in {file}").format(id=equipment_id, file=pfd_path.name))
    if eq.get("typical"):
        raise ValueError(_("equipment #{id} is already an instance of {typical}").format(id=equipment_id, typical=eq["typical"]))
    subs = eq.get("sub", [])
    if not subs:
        raise ValueError(_("equipment #{id} has no tagged items").format(id=equipment_id))
    warnings, roles, counts = [], [], {}
    tag_by_key = {(r["class_code"], r["name"]): r["tag15p"] for r in db.rows(
        "SELECT se.class_code, se.name, t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.equipment_id = ? AND se.status = 'active'", (equipment_id,))}
    tag_to_role = {}
    for s in subs:
        if s.get("same_as"):                # 0.11.5: an object of a typical is not a same_as copy — it keeps the master's data as its own
            tag = tag_by_key.get((s["class"], s["name"]))
            sid = db.scalar("SELECT sub_equipment_id FROM v_tag WHERE tag15p = ?", (tag,)) if tag else None
            if sid is not None:
                for k in ("attrs", "components", "behaviour", "model"):
                    s.pop(k, None)
                s.update(db.item_model_data(sid))
            warnings.append(_("{name}: was the same as {master} — it keeps a copy of the master's data in the typical").format(name=s.get("name"), master=s["same_as"]))
            s.pop("same_as", None)
            s.pop("same_as_ctrl", None)
    for s in subs:
        cls = s["class"].lower()
        counts[cls] = counts.get(cls, 0) + 1
        role = cls if counts[cls] == 1 else f"{cls}_{counts[cls]}"
        s["role"] = role
        s.pop("seq", None)
        s.pop("tag", None)                  # 0.12.5: the tags go to the instance ('tags' by role), the master has none
        roles.append(role)
        if "{n}" not in s.get("name", ""):
            warnings.append(_("{role}: name '{name}' has no '{{n}}' — every instance will have the same object name").format(role=role, name=s.get("name")))
        tag = tag_by_key.get((db.legacy_switches().get(s["class"], (s["class"],))[0], s["name"]))
        if tag:
            tag_to_role[tag] = f"{code}.{role}"
    role_of = {s.get("name"): s["role"] for s in subs}
    for tag, ref in tag_to_role.items():
        role_of[tag] = ref.split(".", 1)[1]
    for s in subs:                          # 'drives', 'pv', outputs written as a name or a tag become the role inside the typical
        if s.get("drives") in role_of:
            s["drives"] = role_of[s["drives"]]
        if s.get("pv") in role_of:
            s["pv"] = role_of[s["pv"]]
        if isinstance(s.get("mounted_on"), str) and ":" in s["mounted_on"]:     # 0.13.0: the host of a mounted object becomes its role too
            host, noz = (p.strip() for p in s["mounted_on"].rsplit(":", 1))
            if host in role_of:
                s["mounted_on"] = f"{role_of[host]}:{noz}"
            else:
                warnings.append(_("{role}: mounted_on '{ref}' is outside the equipment — removed (in a typical the host is an object of the same typical)")
                                .format(role=s.get("role"), ref=s["mounted_on"]))
                s.pop("mounted_on")
        for o in s.get("outputs", []) or []:
            if o.get("tag") in role_of:
                o["tag"] = role_of[o["tag"]]
    typ = {"code": code, "name": name or eq.get("name", code), "description": eq.get("description", ""), "sub": subs, "ports": []}
    pfd.setdefault("typicals", []).append(typ)
    eq.pop("sub", None)
    eq["typical"], eq["n"] = code, 1
    inst_tags = {ref.split(".", 1)[1]: tag for tag, ref in tag_to_role.items()}
    if inst_tags:
        eq["tags"] = dict(sorted(inst_tags.items()))
    _save(pfd_path, pfd)
    files = [str(pfd_path.relative_to(db.root).as_posix())]
    ctrl_path = db.model_path("ctrl")
    if ctrl_path.exists() and tag_to_role:
        ctrl = json.loads(ctrl_path.read_text(encoding="utf-8"))
        rewritten, external = 0, []

        def rewrite(text: str) -> str:               # 0.11.12: one rewrite for typicalize and the blueprint export
            return _rewrite_refs(text, tag_to_role)

        for sec in CTRL_SECTIONS:
            for i, rec in enumerate(ctrl.get(sec, [])):
                if sec == "equipment_states":
                    if rec.get("equipment") is not None and int(rec["equipment"]) == equipment_id:
                        rec.pop("equipment"); rec["typical"] = code; rewritten += 1
                    continue
                main = rec.get("tag") or rec.get("controller") or rec.get("target") or ""
                if main in tag_to_role:        # a row OWNED by the typical: every reference to its objects becomes CODE.role
                    ctrl[sec][i] = json.loads(rewrite(json.dumps(rec, ensure_ascii=False)))
                    rewritten += 1
                else:                          # a row of another object: its references to the instance stay real tags
                    for ref in _refs(rec):
                        if ref in tag_to_role:
                            external.append(f"{sec}: {main} -> {ref}")
        _save(ctrl_path, ctrl)
        files.append(str(ctrl_path.relative_to(db.root).as_posix()))
        if external:
            warnings.append(_("{n} control row(s) of other objects refer to objects of the new typical by real tag (kept; interlock terms accept them, "
                              "loops and cascades do not): {items}").format(n=len(external), items="; ".join(external)))
    return {"file": ", ".join(files), "roles": roles, "warnings": warnings}
