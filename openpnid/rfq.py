"""RFQ package per group (0.11.12) — everything a supplier needs to quote one item to buy, in one folder:

  05_procurement/rfq/<code>-RFQ-<master>/
    README.md                 scope (tags, quantity, class, maker / model), the documents, the connections, what to quote
    <code>-DS-<master>.odt    the datasheet of the group (text document, letterhead) + .ods, + .pdf when LibreOffice is installed
    <code>-NL-<master>.ods    the nozzle list of the group's items (every nozzle with its line and the other end)
    <code>-PID-<page>.svg     the P&ID pages of the units (and the typical) the items belong to, when they were exported

The master tag of the group (or any copy's tag) selects it: `python3 -m openpnid rfq --tag 30040PU001`.
"""

import re
import shutil
from datetime import date
from pathlib import Path

from .db import ProjectDB
from .i18n import _


def _pages(drawing: Path) -> list[str]:
    import html
    return [html.unescape(n) for n in re.findall(r'<diagram [^>]*name="([^"]*)"', drawing.read_text(encoding="utf-8"))]


def build(db: ProjectDB, tag: str, pdf: bool = True, existing: bool = False) -> tuple[Path, list[str]]:
    """Write the package of the group that `tag` belongs to; returns (folder, notes). Raises KeyError for an unknown tag."""
    from .ods_export import DatasheetODS, NozzleListODS, datasheet_content
    from .odt_export import DatasheetODT, letterhead, to_pdf
    items = {i["tag15p"]: i for i in db.equipment_list()}
    if tag not in items:
        raise KeyError(_("{tag}: no such tagged item (tees and reducers have no datasheet)").format(tag=tag))
    if items[tag].get("scope") == "existing" and not existing:       # 0.16.55 (issue #31): nobody buys it again — unless asked on purpose
        from .ods_export import ExistingTag
        raise ExistingTag(_("{tag}: existing (already on site, scope existing) — no RFQ; ask with --existing to make one anyway").format(tag=tag))
    master = items[tag].get("same_as") or tag
    if items.get(master, {}).get("scope") == "existing" and not existing:
        master = tag                                                  # its master is existing: this one alone
    content = datasheet_content(db, [master], existing)
    group = content["groups"][0]
    tags = group["tags"]
    code = db.scalar("SELECT code FROM project")
    folder = db.root / db.config["paths"].get("rfq", "05_procurement/rfq") / f"{code}-RFQ-{master}"
    folder.mkdir(parents=True, exist_ok=True)
    notes, docs = [], []
    # datasheet
    ods = DatasheetODS(db, [master], existing).write(folder / f"{code}-DS-{master}.ods")
    odt = DatasheetODT(db, [master], existing).write(folder / f"{code}-DS-{master}.odt")
    docs += [(odt.name, _("datasheet — identification, attributes, components, control (text document)")), (ods.name, _("the same datasheet as a spreadsheet"))]
    lh = letterhead(db.config, db.root)
    if lh["background_missing"]:
        notes.append(_("letterhead background {file} not found — header and footer text only").format(file=lh["background_missing"]))
    if pdf:
        out = to_pdf(odt)
        if out:
            docs.insert(0, (out.name, _("datasheet (PDF)")))
        else:
            notes.append(_("PDF not written: LibreOffice (soffice) not found — open the .odt and export it"))
    # nozzle list of the group
    nl = NozzleListODS(db, tags).write(folder / f"{code}-NL-{master}.ods")
    docs.append((nl.name, _("nozzle list of the items: size, rating, facing, position, the line and its other end")))
    # P&ID pages of the units / typical
    units = sorted({t[:5] for t in tags})
    typical = items[master].get("typical_code")
    pid_dir = db.root / db.config["paths"].get("pid", "03_schematics/pid")
    copied = 0
    for drawing in sorted(pid_dir.glob("*.drawio")) if pid_dir.exists() else []:
        from .drawio_export import page_svg
        for i, name in enumerate(_pages(drawing)):
            u = name.split(" ", 1)[0]
            if u in units or (typical and name.startswith("TYP ") and name.split(" ", 1)[1] == typical):
                src = page_svg(drawing, i)
                if src.exists():
                    dst = folder / f"{code}-PID-{re.sub(r'[^A-Za-z0-9_-]+', '_', name)}.svg"
                    shutil.copyfile(src, dst)
                    docs.append((dst.name, _("P&ID page '{page}'").format(page=name)))
                    copied += 1
                else:
                    notes.append(_("P&ID page '{page}' not exported yet ({file}) — run 'pid --svg' (draw.io needed)").format(page=name, file=src.name))
    if not copied and pid_dir.exists() and not any(pid_dir.glob("*.drawio")):
        notes.append(_("no P&ID drawing in {dir} — run 'pid' first").format(dir=pid_dir.relative_to(db.root).as_posix()))
    # README
    lines_ = db.rows("SELECT * FROM v_nozzle_list WHERE tag15p IN (%s) AND line IS NOT NULL ORDER BY tag15p, nozzle" % ",".join("?" * len(tags)), tuple(tags))
    conns = db.rows("SELECT * FROM v_connection_row WHERE from_tag IN (%s) OR to_tag IN (%s) ORDER BY kind, from_ref" % (",".join("?" * len(tags)), ",".join("?" * len(tags))), tuple(tags) * 2)
    p = db.rows("SELECT * FROM project")[0]
    md = [f"# RFQ — {code} — {master}" + (f" ×{group['qty']}" if group["qty"] > 1 else ""), "",
          f"{p['name']}" + (f" — {p['client']}" if p["client"] else "") + f" — rev. {p['revision'] or '0'} — {date.today().isoformat()}", "",
          "## Scope", "",
          f"- Item: **{group['class_code']} — {group['name']}**", f"- Quantity: **{group['qty']}** (tags: {', '.join(tags)})"]
    if group["model"]:
        md.append(f"- Maker / model (reference): {group['model']}")
    part = db.rows("SELECT p.* FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN part p ON p.id = se.part_id WHERE t.tag15p = ?", (master,))
    if part:                                       # 0.15.67 (point 60): the part of the catalog the item comes from
        pr = part[0]
        md.append(f"- Part of the catalog: {pr['catalog']}:{pr['code']}" + (f" — {pr['name']}" if pr["name"] else "")
                  + (f" — stock code {pr['stock_code']}" if pr["stock_code"] else ""))
        for r in db.rows("SELECT * FROM part_supplier WHERE part_id = ? ORDER BY preferred DESC, supplier", (pr["id"],)):
            bits = [f"code {r['supplier_code']}" if r["supplier_code"] else "", f"minimum order {r['moq']:g}" if r["moq"] else "",
                    f"lead time {r['lead_time_weeks']:g} weeks" if r["lead_time_weeks"] else "", "preferred" if r["preferred"] else ""]
            md.append(f"  - Supplier {r['supplier']}: " + ", ".join(b for b in bits if b))
    svc = next((v for k, v in group["ident"] if k in ("Service", "Servizio")), "")
    if svc:
        md.append(f"- Service: {svc}")
    if typical:
        md.append(f"- Objects of typical **{typical}**: one per instance, identical")
    md += ["", "## Documents", ""] + [f"- `{n}` — {d}" for n, d in docs]
    if lines_:
        md += ["", "## Connections (lines)", "", "| Tag | Nozzle | Role | Size | Line | Other end |", "|---|---|---|---|---|---|"]
        md += [f"| {r['tag15p']} | {r['nozzle']} | {r['role'] or ''} | {r['size'] or ''} | {r['line']} ({r['line_service'] or ''}) DN {r['line_dn'] or ''} | {r['other_end'] or ''} |" for r in lines_]
    if conns:
        md += ["", "## Connections (signals and power)", "", "| Kind | From | To | Type | Cable |", "|---|---|---|---|---|"]
        md += [f"| {r['kind']} | {r['from_ref']} | {r['to_ref']} | {r['type'] or ''} | {r['cable'] or ''} |" for r in conns]
    md += ["", "## To quote", "",
           "- Price and delivery time for the quantity above, DAP site unless agreed otherwise.",
           "- Compliance with the datasheet: every deviation listed explicitly (attribute, requested value, offered value).",
           "- Documentation with the offer: dimensional drawing with nozzle positions, materials, weight, electrical data (power, voltage, I/O) where applicable.",
           "- Validity of the offer: 60 days.", "",
           "_Generated by OpenPnID (`rfq --tag`) from the project database; the model files are the source — regenerate the package after a change._", ""]
    if notes:
        md += ["## Notes", ""] + [f"- {n}" for n in notes] + [""]
    (folder / "README.md").write_text("\n".join(md), encoding="utf-8")
    return folder, notes
