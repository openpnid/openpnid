"""OpenPnID CLI — run from the project root (the folder with project.json).

    python3 -m openpnid init                   create/upgrade the project database
    python3 -m openpnid load <model.json>      load/update a BFD, PFD, BAL or CTRL model ("level" key in the file);
                                               new PFD equipment ids are written back into the file;
                                               BAL (balance: cases, stream values, compositions, consumptions) and
                                               CTRL (setpoints, alarms, thresholds, loops) after the PFD
                        [--prune]              the file is the full source for its level
    python3 -m openpnid check                  consistency checks
    python3 -m openpnid tags [--attrs]         equipment list (15P tags, groups, models, attributes)
                        [--deleted] [--ods]    --ods (0.11.8): Items + Groups by quantity (04_lists/equipment_list)
    python3 -m openpnid gantt [--start DATE]   PDP Gantt for ProjectLibre (MS Project XML, 00_management/gantt)
    python3 -m openpnid web [--port 8015] [--host H] [--auth] [--allowed-host NAME]   web dashboard (0.12.0: --host 0.0.0.0 and --auth for a team server),
                                               drawings (read-only), database schema, actions
    python3 -m openpnid passwd CODE [--admin]  dashboard password of a user for web --auth (0.12.0)
    python3 -m openpnid service --systemd|--install   the dashboard as a systemd user service (0.12.0)
    python3 -m openpnid views                  list the readable views (JOINs done) of the database
    python3 -m openpnid view <name>            print one view (e.g. v_tree, v_alarm_matrix, v_loop, v_setpoint_missing)
    python3 -m openpnid export                 read-only .ods with every view (04_lists/db_export)
    python3 -m openpnid utilities [--detail]   utility demand per case and sizing load (max over cases)
                        [--ods]                also as .ods: one sheet per case + Sizing (04_lists/utility_list)
    python3 -m openpnid streams [--case CODE]  recorded stream values (PFD) per case, compositions
                        [--ods]                also as .ods: one sheet per case (04_lists/stream_list)
    python3 -m openpnid bfd [DIAGRAM]          create/update the BFD .drawio (bfd path of project.json)
    python3 -m openpnid pfd [DIAGRAM]          create/update the PFD .drawio (pfd path of project.json)
                                               the drawing keeps its layout; objects and data come from the DB
    python3 -m openpnid sync <file.drawio>     report drawing data that differs from the database
                                               (geometry ignored; nothing is written)
    python3 -m openpnid interlocks [--ods]     interlocks (0.10): list; --ods cause & effect + truth tables
    python3 -m openpnid pid                    P&ID (0.11): 03_schematics/pid/<code>-PID-001.drawio, layout kept; LEGEND and LINE LIST pages (0.11.13)
    python3 -m openpnid pid --proposals | --accept N,M|all   lines drawn by hand between nozzles -> piping model (0.11.13)
                        [--drawio]             (04_lists/interlock_list); --drawio bubble diagram, one page per unit
                                               (03_schematics/ctrl, layout kept, SVG/PDF export)
    python3 -m openpnid blueprint export CODE  typical -> library blueprint (.p15bp); import FILE [--as CODE]
                        / import / list        [--layers structure,components,attrs,ctrl]; list the library
                        export CODE --equipment ID | --item TAG      (0.11.9) blueprint from a plain equipment / one item
                        import FILE --as-equipment --unit U [--name N] | --into ID    as a plain equipment / into one
                        show | rename OLD NEW | delete              the library; diff TYP [BP] | update TYP [BP] [--layers]
    python3 -m openpnid typicalize ID --code C make a typical out of a plain equipment (roles proposed by class)
    python3 -m openpnid new FOLDER --code C    create the standard 15P project tree (project.json, folders)
    python3 -m openpnid projects               known projects (registry ~/.config/openpnid/projects.json)
    python3 -m openpnid save-as FOLDER [--code C] [--name N]  copy of this project, own database and history (0.15.74)
    python3 -m openpnid dexpi [--plant]        DEXPI P&IDs, Proteus XML (0.12.1): 03_schematics/dexpi/<drawing number>.dexpi.xml
    python3 -m openpnid dexpi --format 2.0     DEXPI 2.0.1 XML (0.15.135): 03_schematics/dexpi/<drawing number>.dexpi2.xml
    python3 -m openpnid rfq --tag T… [--no-pdf]  RFQ package per group (0.11.12): 05_procurement/rfq/<code>-RFQ-<tag>/
    python3 -m openpnid nozzles [--ods] [--tag T…] nozzle list (0.11.12): 04_lists/nozzle_list/<code>-NL-001.ods
    python3 -m openpnid tieins [--ods]             tie-in list (0.15.40): 04_lists/tie_ins/<code>-TI-001.ods
    python3 -m openpnid safety [--ods]             safety parameters (point 71): 04_lists/safety/<code>-SP-001.ods
    python3 -m openpnid io [--ods]             I/O list, power list, cable list (0.11.11): 04_lists/io_list/<code>-IO-001.ods
    python3 -m openpnid datasheets [--tag T…] [--odt] [--pdf]  datasheets by group (0.11.9, .odt / .pdf 0.11.12): 04_lists/datasheets/<code>-DS-001.ods, one sheet per
                                               item to buy (master + same-as copies), A4 with the letterhead of the project
    python3 -m openpnid lines [--ods]          line list (0.11): lines of the piping model, values of the master case;
                        [--network N]          --ods writes 04_lists/line_list/<code>-LL-001.ods (Lines, Cases, Networks)
    python3 -m openpnid pipeclass list         pipe classes (0.11): the project's and the library's
    python3 -m openpnid pipeclass import A1 B1 copy library classes into the piping model
    python3 -m openpnid snapshot [MESSAGE]     history (0.11.8): commit the project folder with git (init the first time)
                        [--log N] [--diff]     the last N snapshots; what changed since the last one
                        [--restore HASH FILE…] bring files back as in a snapshot (0.11.9); [--auto on|off] snapshot before every Load

Project: --project/--root PATH, else P15_PROJECT, else the current folder or a parent with project.json.
"""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from . import drawio_export
from .bfd_drawio import BFDRenderer
from .db import ProjectDB
from .gantt_export import GanttExport
from .ods_export import StreamListODS, UtilityListODS, ViewsODS
from .pfd_drawio import PFDRenderer
from .sync import DrawioSync
from .i18n import _
from . import project as prj


def cmd_load(db: ProjectDB, model_path: Path, prune: bool, say=print) -> int:
    """The `load` command (0.11.9: also run by an equipment-mode blueprint import). Prints the report; returns 0, or 2 when
    records were skipped. `say` gets the lines: the operations run it in their own process (ops/core.py)."""
    model = json.loads(model_path.read_text(encoding="utf-8"))
    from . import snapshot as snap
    auto = snap.before_load(db.root, db.config, str(model.get("level", "BFD")).upper(), db, prj.current_user())   # 0.11.9
    if auto and not auto["nothing"]:
        say(_("Snapshot {hash} taken before the load ({n} files changed)").format(hash=auto["hash"], n=auto["files"]))
    elif auto and auto.get("skipped"):
        say("  ! warn: " + auto["skipped"])
    n = db.load_model(model, prune=prune)
    level = n.pop("level")
    pruned = n.pop("pruned", [])
    new_tags = n.pop("new_tags", [])
    new_eq = n.pop("new_equipment", [])
    warnings = n.pop("warnings", [])
    retired = n.pop("retired", [])
    new_lines = n.pop("new_lines", [])
    write_back = n.pop("write_back", False)
    identities = n.pop("identities_written", False)       # 0.12.5: tags / retired / line numbers recorded in the file
    units_rewritten = n.pop("units_rewritten", 0)
    skipped = n.pop("skipped", [])
    sheet_notes = n.pop("sheet_notes", [])               # 0.14.2
    sheets_written = n.pop("sheets_written", False)
    say(_("Loaded {level}: {summary}").format(level=level, summary=", ".join(f"{v} {k}" for k, v in n.items() if v)))
    if retired:
        say(_("Retired (no longer in the typical): {tags}").format(tags=", ".join(retired)))
    for w in warnings:
        say("  " + _("warn: {message}").format(message=w))
    for w in sheet_notes:
        say("  " + _("sheets: {message}").format(message=w))
    if new_eq or write_back:   # write the ids / line numbers / suggested values assigned by the DB back into the model file
        model_path.write_text(json.dumps(model, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if new_eq:
        say(_("New equipment ids (written back to the model file): {ids}").format(ids=", ".join(new_eq)))
    if new_lines:
        say(_("New line numbers (written back to the model file): {numbers}").format(numbers=", ".join(new_lines)))
    elif units_rewritten:
        say(_("Units of {n} equipment rewritten as cell + unit (e.g. 30010) in the model file").format(n=units_rewritten))
    elif identities:
        say(_("Tags and retired objects written back to the model file (the file records what the database decided)"))
    elif write_back and not sheets_written:
        say(_("Suggested values written back to the model file"))
    if sheets_written:
        say(_("Sheets of the P&ID written back to the model file"))
    if new_tags:
        say(_("New tags assigned: {tags}").format(tags=", ".join(new_tags)))
    if pruned:
        say(_("Pruned: {items}").format(items=", ".join(pruned)))
    if skipped:                # 0.11.6: records with an error were not loaded — the rest is in the database
        say(_("SKIPPED — {n} record(s) with errors were NOT loaded (the database keeps their previous version); everything else is loaded:").format(n=len(skipped)))
        for s_ in skipped:
            say("  ERROR: " + s_)
        db.mark_skipped(level, model_path, len(skipped))      # 0.13.13: the tile of the model stays red until a complete Load
        return 2
    db.mark_loaded(level, model_path)      # 0.11.8: the dashboard tells 'changed since the last load' from this hash (a partial load does not count)
    return 0


def load_command(db: ProjectDB, model_path: Path, prune: bool, force: bool = False, say=print) -> int:
    """`openpnid load`: the guard against a second numbering, the Load, the Check after it when the settings ask for it."""
    if not force and not prj.env("ALLOW_RENUMBER") and not db.scalar("SELECT 1 FROM sqlite_master WHERE name = 'sub_equipment'") is None \
            and not db.scalar("SELECT 1 FROM sub_equipment LIMIT 1") and not db.files_record_identities():
        try:
            level = str(json.loads(model_path.read_text(encoding="utf-8")).get("level", "")).upper()
        except (OSError, ValueError):
            level = ""
        if level == "PFD":                       # 0.12.5: the tags of this project are in a database on another computer
            say(_("ERROR: this database has no tagged item yet and the PFD model does not record the tags (a project of before 0.12.5, "
                    "or an item without its tag): loading it here would number the tags again. Load the project first on the computer that "
                    "has its database (OpenPnID 0.12.5), wait for the synchronisation, then load here — or add --force for a new numbering."))
            return 1
    rc = cmd_load(db, model_path, prune, say)
    if (db.config.get("toolchain") or {}).get("check") == "after_load":       # 0.15.49 (point 38): Settings › Program › Check
        from .ops.read import issues as _issues, split_proposed, store_issues
        found = _issues(db)
        store_issues(db, found)
        say(_("Check after the Load: {e} error(s), {w} warning(s) — the forms of the objects show theirs").format(
            e=sum(1 for i in found if i["severity"] == "error"), w=sum(1 for i in split_proposed(found)[0] if i["severity"] == "warning"))
              + (" · " + _("{n} proposed, not confirmed yet").format(n=len(split_proposed(found)[1])) if split_proposed(found)[1] else ""))
    return rc


def identities(con) -> dict:
    """Tags (with status, name, equipment), equipment ids and line numbers of a database: what must be the same on every computer."""
    q = lambda sql: sorted(tuple(r) for r in con.execute(sql).fetchall())      # noqa: E731
    has = lambda table: bool(con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchone())      # noqa: E731
    return {"tags": q("SELECT t.tag15p, se.status, se.name, se.equipment_id FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id"),
            "equipment": q("SELECT id, status, name FROM equipment"),
            "lines": q("SELECT number, status FROM line") if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'line'").fetchone() else [],
            "counters": q("SELECT c.code || u.code || ts.class_code, ts.next_seq FROM tag_sequence ts JOIN unit u ON u.id = ts.unit_id "
                          "JOIN cell c ON c.id = u.cell_id WHERE ts.next_seq > 1")
            + q("SELECT 'line_next', CAST(value AS INTEGER) FROM meta WHERE key = 'line_next' AND CAST(value AS INTEGER) > 1")
            + (q("SELECT 'tap_next ' || number, tap_next FROM line WHERE tap_next > 1 AND status = 'active'") if has("line_tap") else []),
            # 0.13.0: the taps of the lines with the object each carries, and the objects mounted on a nozzle
            "taps": q("SELECT l.number, lt.name, COALESCE(lt.role, ''), COALESCE(t.tag15p, ''), COALESCE(a.tag15p, '') FROM line_tap lt JOIN line l ON l.id = lt.line_id "
                      "LEFT JOIN v_tag t ON t.sub_equipment_id = lt.sub_equipment_id LEFT JOIN v_tag a ON a.sub_equipment_id = lt.after_sub_equipment_id "
                      "WHERE l.status = 'active'") if has("line_tap") else [],
            "mounted": q("SELECT t.tag15p, h.tag15p, se.mounted_on_nozzle FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                         "JOIN v_tag h ON h.sub_equipment_id = se.mounted_on_id WHERE se.status = 'active'") if has("line_tap") else []}


def cmd_verify(db: ProjectDB) -> int:
    """0.12.5: a copy of the project folder in a temporary folder, a database built there from the model files only (init + Load of
    every model, as another computer does), its identities compared with this database. The project folder is not touched."""
    import os
    import shutil
    import subprocess
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="openpnid-verify-"))
    try:
        copy = tmp / db.root.name
        shutil.copytree(db.root, copy, ignore=shutil.ignore_patterns(".git", "*.db", "*.db-wal", "*.db-shm", "*.db-journal", "__pycache__", prj.OPEN_MARKER))
        prj.mark_temporary(copy)                                  # 0.17.6 (issue #53): never in the registry, no safety copy
        env = dict(os.environ, OPENPNID_DB_DIR=str(tmp / "db"), PYTHONIOENCODING="utf-8")
        pkg_parent = str(Path(__file__).resolve().parent.parent)
        env["PYTHONPATH"] = pkg_parent + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        env.pop("OPENPNID_PROJECT", None)
        env.pop("P15_PROJECT", None)
        run = lambda *args: subprocess.run([sys.executable, "-m", "openpnid", "--root", str(copy), *args], cwd=copy, env=env,   # noqa: E731
                                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        r = run("init")
        if r.returncode:
            print(r.stdout + r.stderr)
            return 1
        cfg = json.loads((copy / "project.json").read_text(encoding="utf-8"))
        for key in ("bfd", "pfd", "bal", "ctrl", "piping", "team"):
            f = cfg.get("toolchain", {}).get("models", {}).get(key) or ProjectDB.DEFAULT_MODELS[key]
            if (copy / f).exists():
                r = run("load", f, "--prune")
                if r.returncode not in (0, 2):
                    print(_("verify: load of {file} failed:").format(file=f))
                    print(r.stdout + r.stderr)
                    return 1
        old = os.environ.get("OPENPNID_DB_DIR")
        os.environ["OPENPNID_DB_DIR"] = str(tmp / "db")
        try:
            other = prj.db_file(copy, cfg)
        finally:
            if old is None:
                os.environ.pop("OPENPNID_DB_DIR", None)
            else:
                os.environ["OPENPNID_DB_DIR"] = old
        con = sqlite3.connect(other)
        try:
            theirs = identities(con)
        finally:
            con.close()
        mine = identities(db.con)
        diffs = []
        for k in ("tags", "equipment", "lines", "counters", "taps", "mounted"):
            a_, b_ = set(mine[k]), set(theirs[k])
            diffs += [f"{k}: {_('only here')} {x}" for x in sorted(a_ - b_)] + [f"{k}: {_('only in the rebuilt database')} {x}" for x in sorted(b_ - a_)]
        n = {k: len(mine[k]) for k in mine}
        if diffs:
            print(_("verify: DIFFERENT — a database rebuilt from the model files would not have the same identities ({n} difference(s)):").format(n=len(diffs)))
            for d in diffs[:20]:
                print("  " + d)
            return 1
        print(_("verify: OK — a database rebuilt from the model files has the same {tags} tags, {eq} equipment ids and {lines} line numbers")
              .format(tags=n["tags"], eq=n["equipment"], lines=n["lines"]))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def capture_identities(db: ProjectDB) -> None:
    """0.12.5: right after the database of a project was moved out of the project folder (first run of 0.12.5 on a computer), the
    PFD and piping models are loaded (without prune) so that the files record every tag, retired object and line number of THIS
    database before a synchronisation can take the old database away from the other computer."""
    print(_("Recording the tags of the database in the model files (first run of 0.12.5)…"))
    for key in ("pfd", "piping"):
        path = db.model_path(key)
        if path.exists():
            try:
                cmd_load(db, path, False)
            except Exception as ex:                   # noqa: BLE001 — a model that does not load yet: its records stay as they are
                db.con.rollback()
                print(_("  {file}: not recorded now ({error}) — Load it from the dashboard").format(file=path.name, error=ex))


def _fmt(v: float) -> str:
    return f"{v:,.1f}".replace(",", " ")


def _console_safe():
    """0.12.7: a Windows console or pipe in a legacy code page (cp1252, cp850…) cannot encode → — · ✓: print a '?' for
    those characters instead of stopping the command with 'charmap' (UTF-8 consoles and Linux/macOS are untouched)."""
    for stream in (sys.stdout, sys.stderr):
        enc = (getattr(stream, "encoding", None) or "").lower().replace("-", "").replace("_", "")
        if enc and enc != "utf8" and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="replace")
            except (ValueError, OSError):
                pass


def main():
    _console_safe()
    ap = argparse.ArgumentParser(prog="openpnid", description=_("OpenPnID — intelligent P&IDs and lists from model files (BFD → PFD → balance → control → piping)"))
    ap.add_argument("--root", "--project", dest="root", default=None,
                    help=_("project folder (default: OPENPNID_PROJECT or P15_PROJECT, else the current folder or a parent with project.json)"))
    from . import __version__
    ap.add_argument("--version", action="version", version="openpnid " + __version__,  # i18n: skip
                    help=_("print the version of the program and stop"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help=_("create or upgrade the project database"))
    ld = sub.add_parser("load", help=_("load a model file (BFD, PFD, BAL, CTRL, TEAM or PIPING) into the database")); ld.add_argument("model")
    ld.add_argument("--prune", action="store_true", help=_("delete records of this level not present in the model"))
    ld.add_argument("--force", action="store_true", help=_("load a PFD model of an older version (no tags in the file) into an empty database: the tags are numbered again"))
    ck = sub.add_parser("check", help=_("consistency checks"))
    ck.add_argument("--proposed", action="store_true", help=_("list every object whose proposed attributes are not validated, not only how many"))
    ck.add_argument("--json", action="store_true", help=_("the issues as data (severity, message, the tags and lines named), in English"))
    from .ops import cli as ops_cli
    ops_cli.add_parsers(sub)
    sub.add_parser("verify", help=_("rebuild the database from the model files in a temporary folder and compare tags, equipment ids and line numbers with this one"))
    tg = sub.add_parser("tags", help=_("equipment list: 15P tags, groups, models, attributes"))
    tg.add_argument("--deleted", action="store_true", help=_("include soft-deleted (retired) tags"))
    tg.add_argument("--attrs", action="store_true", help=_("print attributes too"))
    tg.add_argument("--fittings", action="store_true", help=_("include the functional fittings (TEE, RED), left out of the equipment list"))
    tg.add_argument("--ods", action="store_true", help=_("also as .ods: Items and Groups (quantity, same as) — 04_lists/equipment_list/<code>-EL-001.ods"))
    rq = sub.add_parser("rfq", help=_("RFQ package of one group: datasheet .odt/.ods/.pdf, nozzle list, P&ID pages, README — 05_procurement/rfq/<code>-RFQ-<tag>/"))
    rq.add_argument("--tag", nargs="+", metavar="TAG", help=_("the master tag (or a copy's tag) of each group to package"))
    rq.add_argument("--all", action="store_true", help=_("one package for every group of items to buy"))
    rq.add_argument("--no-pdf", action="store_true", help=_("do not call LibreOffice for the PDF"))
    rq.add_argument("--existing", action="store_true", help=_("also for an object marked existing (already on site): refused otherwise"))
    dx = sub.add_parser("dexpi", help=_("DEXPI P&IDs (Proteus XML 4.1, DEXPI 1.3) — one file per P&ID sheet in 03_schematics/dexpi; --plant: one file"))
    dx.add_argument("--plant", action="store_true", help=_("the whole plant in one file (no positions)"))
    dx.add_argument("--format", choices=("1.3", "2.0"), default="1.3", help=_("1.3: Proteus XML 4.1 (<sheet>.dexpi.xml); 2.0: DEXPI 2.0.1 XML (<sheet>.dexpi2.xml)"))
    dx.add_argument("--import", dest="import_file", metavar="FILE", help=_("read a DEXPI file (1.3 Proteus or 2.0.1) and propose its objects for the model files"))
    dx.add_argument("--apply", action="store_true", help=_("with --import: write the proposal into the model files (as a new unit / equipment)"))
    dx.add_argument("--unit", help=_("with --import --apply: the unit (cell + unit, e.g. 30050) that receives the imported equipment"))
    iss = sub.add_parser("issue", help=_("report a problem of OpenPnID: a row in ISSUES.md and the link to a new issue on GitHub, filled in (nothing is sent)"))
    iss.add_argument("text", help=_("what happens"))
    iss.add_argument("--expected", default="", help=_("what should have happened"))
    iss.add_argument("--area", default="other", help=_("dashboard | model | check | P&ID | lists | AI | install | other"))
    sub.add_parser("update-all", help=_("Load every model in the order of the chain, then write every drawing, every list and the datasheets, then Check"))
    s = sub.add_parser("lists", help=_("Write the lists older than their models (as Regenerate the red ones); --all: every list"))   # 0.16.62 (#38)
    s.add_argument("--all", dest="every", action="store_true", help=_("every list, also those up to date"))
    cf = sub.add_parser("cfihos", help=_("export as tables of CFIHOS 2.0 (by name only): tag register, line list, property values — CSV in 04_lists/cfihos"))
    cf.add_argument("--out", metavar="FOLDER", help=_("another folder for the CSV files"))
    cf.add_argument("--import", dest="import_folder", metavar="FOLDER", help=_("import the CSV tables of this folder (preview; --apply writes, everything proposed)"))
    cf.add_argument("--apply", action="store_true", help=_("with --import: write it"))
    cf.add_argument("--create-missing", action="store_true", help=_("with --import: create the units the file names"))
    im = sub.add_parser("import-items", help=_("tagged items from a spreadsheet (.csv, .ods, .xlsx): cell, unit, equipment, class, name, client tag, attributes"))
    im.add_argument("file", help=_("the spreadsheet"))
    im.add_argument("--sheet", help=_("the sheet to read (default: the first)"))
    im.add_argument("--create", action="store_true", help=_("create the cells, units and equipment the sheet names and the project has not"))
    im.add_argument("--existing", choices=("overwrite", "skip"), help=_("what to do with the items already in the project"))
    im.add_argument("--preview", action="store_true", help=_("say what would be done, write nothing"))
    im.add_argument("--template", action="store_true", help=_("write the template of the sheet (items_template.csv) instead"))
    mt = sub.add_parser("motors", help=_("motor list: every motor and drive with the machine it drives and its electrical data — printed, or .ods with --ods"))
    mt.add_argument("--ods", action="store_true", help=_("write 04_lists/motor_list/<code>-ML-001.ods"))
    nz = sub.add_parser("nozzles", help=_("nozzle list: every nozzle with its line — printed, or .ods with --ods"))
    nz.add_argument("--ods", action="store_true", help=_("write 04_lists/nozzle_list/<code>-NL-001.ods"))
    nz.add_argument("--tag", nargs="*", help=_("only these tags (the file is <code>-NL-<tags>.ods)"))
    sp = sub.add_parser("safety", help=_("safety parameters: the values marked as safety requirements and the safety keys of the catalog — printed, or .ods with --ods"))
    sp.add_argument("--ods", action="store_true")
    ti = sub.add_parser("tieins", help=_("tie-in list: the ports of the instances of the typicals and what joins them — printed, or .ods with --ods"))
    ti.add_argument("--ods", action="store_true", help=_("write 04_lists/tie_ins/<code>-TI-001.ods"))
    io_ = sub.add_parser("io", help=_("I/O list: signals to the PLC, power connections, cables — printed, or .ods with --ods"))
    io_.add_argument("--ods", action="store_true", help=_("write 04_lists/io_list/<code>-IO-001.ods (sheets IO, Power, Cables)"))
    ds = sub.add_parser("datasheets", help=_("datasheets by group: one sheet per item to buy, on the letterhead of the project — 04_lists/datasheets/<code>-DS-001.ods"))
    ds.add_argument("--tag", nargs="*", metavar="TAG", help=_("only the groups of these tags (master or copy)"))
    ds.add_argument("--odt", action="store_true", help=_("also the text document: <code>-DS-001.odt, one chapter per item on a letterhead page (project.json › letterhead.background)"))
    ds.add_argument("--pdf", action="store_true", help=_("also convert the .odt to PDF with LibreOffice (soffice --headless), when installed"))
    ds.add_argument("--existing", action="store_true", help=_("also the objects marked existing (already on site): left out otherwise"))
    ln = sub.add_parser("lines", help=_("line list: the lines of the piping model with their values on the master case"))
    ln.add_argument("--ods", action="store_true", help=_("also write the line list as .ods (Lines, Cases, Networks) into 04_lists/line_list"))
    ln.add_argument("--network", help=_("one network only (its number)"))
    pc = sub.add_parser("pipeclass", help=_("pipe classes: list the library and the project's classes, import library classes into the project"))
    pc.add_argument("action", choices=["list", "import"])
    pc.add_argument("codes", nargs="*", help=_("import: class codes to copy into the piping model"))
    ut = sub.add_parser("utilities", help=_("utility demand per case and sizing load"))
    ut.add_argument("--detail", action="store_true", help=_("list consumers per utility"))
    ut.add_argument("--ods", action="store_true",
                    help=_("also write the utility list as .ods (one sheet per case + Sizing) into 04_lists/utility_list"))
    ga = sub.add_parser("gantt", help=_("PDP Gantt for ProjectLibre (MS Project XML) into 00_management/gantt"))
    ga.add_argument("--start", help=_("project start date YYYY-MM-DD (default: project.start in project.json, else today)"))
    st = sub.add_parser("streams", help=_("recorded stream values per operating case (PFD streams)"))
    st.add_argument("--case", help=_("one operating case (default: all)"))
    st.add_argument("--ods", action="store_true", help=_("also write the stream list as .ods (one sheet per case) into 04_lists/stream_list"))
    wb = sub.add_parser("web", help=_("local web dashboard (http://127.0.0.1:PORT)"))
    wb.add_argument("--port", type=int, default=8015)
    wb.add_argument("--host", default="127.0.0.1", help=_("address to listen on (0.0.0.0 = the whole network: use it with --auth)"))
    wb.add_argument("--auth", action="store_true", help=_("login required (passwords: openpnid passwd), read-only without an R / A role in the RASCI"))
    wb.add_argument("--allowed-host", dest="allowed_host", action="append", default=[], metavar="NAME",
                    help=_("another host name the browser may use for the dashboard (a reverse proxy with HTTPS); repeatable, NAME or NAME:PORT"))
    wb.add_argument("--network-without-login", dest="network_without_login", action="store_true",
                    help=_("serve an address that is not loopback without --auth (a network you trust only)"))
    up_ = sub.add_parser("update", help=_("check for a newer version of OpenPnID on GitHub; --apply updates, --back returns to the version of before"))
    up_.add_argument("--apply", action="store_true", help=_("update to the newest release (git pull for a clone; the release archive, checked, for an unpacked folder)"))
    up_.add_argument("--back", action="store_true", help=_("return to the version kept by the last update"))
    up_.add_argument("--choice", choices=["ask", "at_start", "never"], help=_("what the dashboard does at every start on this computer (config.json update_check)"))
    pw = sub.add_parser("passwd", help=_("set the dashboard password of a user (team model code) for web --auth"))
    pw.add_argument("user", nargs="?", help=_("user code (as in the team model)"))
    pw.add_argument("--admin", action="store_true", help=_("may open, create and forget projects on the chooser"))
    pw.add_argument("--no-admin", dest="no_admin", action="store_true", help=_("remove the admin right"))
    pw.add_argument("--delete", action="store_true", help=_("remove the user's password"))
    pw.add_argument("--stdin", action="store_true", help=_("read the password from the standard input (scripts)"))
    pw.add_argument("--list", action="store_true", help=_("list the users with a password"))
    sv = sub.add_parser("service", help=_("the dashboard as a service (Linux systemd user unit): print it, or --install it"))
    sv.add_argument("--systemd", action="store_true", help=_("print the systemd user unit"))
    sv.add_argument("--install", action="store_true", help=_("write it to ~/.config/systemd/user/openpnid.service"))
    sv.add_argument("--port", type=int, default=8015)
    sv.add_argument("--host", default="0.0.0.0")
    sv.add_argument("--no-auth", dest="no_auth", action="store_true", help=_("without --auth (trusted network only)"))
    sub.add_parser("views", help=_("list the readable database views"))
    vw = sub.add_parser("view", help=_("print a database view")); vw.add_argument("name")
    sub.add_parser("export", help=_("read-only .ods with every database view (04_lists/db_export)"))
    for name in ("bfd", "pfd"):
        g = sub.add_parser(name, help=_("create or update the drawing (layout kept)")); g.add_argument("diagram", nargs="?")
        g.add_argument("--pdf", action="store_true", help=_("export the PDF too (one more start of draw.io); the SVG is always exported"))
    sy = sub.add_parser("sync", help=_("compare a .drawio with the database"))
    sy.add_argument("drawio"); sy.add_argument("--diagram")
    il = sub.add_parser("interlocks", help=_("interlocks: list, cause & effect .ods, bubble diagram"))
    il.add_argument("--ods", action="store_true", help=_("write the cause & effect workbook (04_lists/interlock_list)"))
    il.add_argument("--drawio", action="store_true", help=_("create or update the bubble diagram, one page per unit (layout kept), and export it"))
    for sp_ in (tg, mt, nz, sp, ti, io_, ln, ut, st, il):          # 0.17.4 (point 97): the same list as CSV, one file per sheet
        sp_.add_argument("--csv", action="store_true", help=_("also write every sheet of the list as .csv next to its .ods (UTF-8, separator ;)"))
    il.add_argument("--pdf", action="store_true", help=_("export the PDF too (one more start of draw.io); the SVG is always exported"))
    pd = sub.add_parser("pid", help=_("P&ID: the sheets of the piping model (A4 to A0, title block), one equipment per sheet unless chosen otherwise, the pages of the typicals; symbols from the database (layout kept)"))
    pd.add_argument("--no-export", action="store_true", help=_("do not run the draw.io export"))
    pd.add_argument("--pdf", action="store_true", help=_("export the PDF too (one more start of draw.io); the SVG is always exported"))
    pd.add_argument("--proposals", action="store_true", help=_("list the lines drawn by hand between nozzles in the P&ID (proposals for the piping model); nothing is written"))
    pd.add_argument("--accept", metavar="N|all", help=_("add the proposed lines (numbers from --proposals, comma separated, or all) to the piping model"))
    pd.add_argument("--no-legend", action="store_true", help=_("no LEGEND page"))
    pd.add_argument("--no-line-list", action="store_true", help=_("no LINE LIST page"))
    pd.add_argument("--relayout", metavar="SHEET", help=_("Reposition: lay out again the sheet (its id, drawing number or name; a TYP page: typ-CODE) "
                                                          "from how its objects are connected — the places drawn by hand on that sheet are lost (the version before is kept); "
                                                          "comma-separated for several"))
    pd.add_argument("--from-scratch", action="store_true", help=_("when the drawing is missing, draw it from scratch (by default it starts from its newest version in _history: the layout is kept)"))
    bp = sub.add_parser("blueprint", help=_("library blueprints: export a typical (or an equipment, an item), import one as a typical or as an equipment, "
                                            "list / show / rename / delete the library, diff and update a typical against its blueprint"))
    bp.add_argument("action", choices=["export", "import", "list", "show", "rename", "delete", "diff", "update"])
    bp.add_argument("what", nargs="?", help=_("typical code (export, diff, update) or blueprint file / library name (import, show, rename, delete)"))
    bp.add_argument("second", nargs="?", help=_("rename: the new code; diff / update: the blueprint to compare with (default: the one the typical came from)"))
    bp.add_argument("--out", help=_("export: output file (default: the library folder)"))
    bp.add_argument("--as", dest="as_code", help=_("import: code of the new typical (default: the blueprint's)"))
    bp.add_argument("--layers", default="structure,components,attrs,ctrl,lines",
                    help=_("import / update: layers, lower layers are always included (structure,components,attrs,ctrl,lines)"))
    bp.add_argument("--force", action="store_true", help=_("export: overwrite an existing blueprint file"))
    bp.add_argument("--equipment", type=int, metavar="ID", help=_("export: a plain equipment instead of a typical, `what` = the blueprint code"))
    bp.add_argument("--item", metavar="TAG", help=_("export: one tagged item, `what` = the blueprint code"))
    bp.add_argument("--as-equipment", dest="as_equipment", action="store_true",
                    help=_("import: a plain equipment (copy with the data expanded, no typical) — with --unit, optional --name; the PFD is loaded to give the tags"))
    bp.add_argument("--unit", help=_("import --as-equipment: unit of the new equipment (cell + unit, e.g. 30010)"))
    bp.add_argument("--name", help=_("import --as-equipment: name of the new equipment (default: the blueprint's)"))
    bp.add_argument("--into", type=int, metavar="ID", help=_("import: add the objects to this existing plain equipment"))
    bp.add_argument("--port", action="append", default=[], metavar="PORT=END",
                    help=_("import --as-equipment / --into: the end in this project of a port of the blueprint (IN1=30010TK001:N2, OUT=BL-PROD); repeatable"))
    tz = sub.add_parser("typicalize", help=_("turn a plain equipment into a typical (instance n = 1), roles proposed by class"))
    tz.add_argument("equipment", type=int, help=_("equipment id"))
    tz.add_argument("--code", required=True, help=_("typical code (UPPERCASE)"))
    tz.add_argument("--name", help=_("typical name (default: the equipment name)"))
    nw = sub.add_parser("new", help=_("create the standard 15P project tree in a folder"))
    nw.add_argument("folder"); nw.add_argument("--code", required=True); nw.add_argument("--name"); nw.add_argument("--client", default="")
    nw.add_argument("--language", default="en", help=_("language of the generated documents"))
    sub.add_parser("projects", help=_("known projects"))
    sa = sub.add_parser("save-as", help=_("copy this project into a new folder, with its own database and history (a new code renames the files)"))
    sa.add_argument("folder", help=_("the new folder (missing or empty)")); sa.add_argument("--code", help=_("the code of the copy (default: the same)"))
    sa.add_argument("--name", help=_("the name of the copy (default: the same)")); sa.add_argument("--client", help=_("the client of the copy (default: the same)"))
    sn = sub.add_parser("snapshot", help=_("history of the project with git: commit the project folder (init the first time)"))
    sn.add_argument("message", nargs="?", help=_("what this snapshot is (default: date and time)"))
    sn.add_argument("--log", type=int, nargs="?", const=10, metavar="N", help=_("list the last N snapshots (10) instead of taking one"))
    sn.add_argument("--diff", action="store_true", help=_("files changed since the last snapshot, instead of taking one"))
    sn.add_argument("--restore", nargs="+", metavar=("HASH", "FILE"), help=_("bring FILE(s) back as in snapshot HASH (then Load them); nothing is committed"))
    sn.add_argument("--auto", choices=["on", "off"], help=_("a snapshot before every Load when something changed (project.json toolchain.auto_snapshot)"))
    rn = sub.add_parser("renames", help=_("tags changed by a migration (the switches): list, write a JSON, carry them into the project files"))
    rn.add_argument("--apply", action="store_true", help=_("rewrite model files and drawings with the new tags (a .pre-renames copy is kept)"))
    rn.add_argument("--json", help=_("write the list to this JSON file"))
    a = ap.parse_args()

    if a.cmd == "new":
        r = prj.create_project(Path(a.folder), a.code, a.name, a.client, a.language)
        print(_("Project {root}").format(root=r["root"]))
        print(_("Created ({n}): {items}").format(n=len(r["created"]), items=", ".join(r["created"])))
        if r["skipped"]:
            print(_("Already present, untouched ({n}): {items}").format(n=len(r["skipped"]), items=", ".join(r["skipped"])))
        how = "python3 -m openpnid" if Path(sys.argv[0]).name == "__main__.py" else "openpnid"   # the command the user typed
        print(_("Next: cd {root} && {cmd} init").format(root=r["root"], cmd=how))
        return
    if a.cmd == "projects":
        rows = prj.list_projects()
        if not rows:
            print(_("No known projects yet — run any command inside a project folder, or: openpnid new <folder> --code <code>"))
        for r in rows:
            flag = "" if r["exists"] else "  [" + _("missing") + "]"
            print(f"{r['code']:<12} {r['schema'] or '-':<7} {r['path']}  {r['name']}{flag}" + (f"  ({r['project_code']})" if r["code"] != r["project_code"] else ""))
        return

    if a.cmd == "update":                         # 0.15.127 (point 83): asked, never automatic
        from . import updates as up
        if a.choice:
            up.set_choice(a.choice)
            print(_("Updates on this computer: {choice}").format(choice=up.choice_label(a.choice)))
            return
        try:
            if a.back:
                r = up.go_back()
                print(r["message"])
                print(_("Start the dashboard again (openpnid web) to use it."))
                return
            res = up.check()
            if not res["newer"]:
                print(_("OpenPnID is up to date ({v}).").format(v=res["current"]) + " " + _("The latest release is {v}.").format(v=res["latest"]))
                return
            print(_("Version {v} is out").format(v=res["latest"]) + f" — {res['url']}")
            if res["notes"]:
                print(res["notes"])
            if not a.apply:
                print(_("Update with  openpnid update --apply"))
                return
            r = up.apply(res)
            print(r["message"])
            if r.get("output", "").strip():
                print(r["output"].strip())
            print(_("Start the dashboard again (openpnid web) to use it."))
        except up.UpdateError as e:
            sys.exit(_("ERROR: {message}").format(message=e))
        return
    if a.cmd == "web":
        from .webui.server import serve
        try:
            root = prj.find_root(a.root)
        except FileNotFoundError:
            root = None                           # no project here: the dashboard opens on the project chooser
        serve(root, a.port, a.host, a.auth, a.allowed_host, a.network_without_login)
        return
    if a.cmd == "save-as":                        # 0.15.74: Save as
        from . import project_copy
        try:
            r = project_copy.save_as(prj.find_root(a.root), Path(a.folder), a.code, a.name, a.client)
        except ValueError as e:
            sys.exit(_("ERROR: {message}").format(message=e))
        print(project_copy.summary(r))
        print(_("Open it: openpnid web --project {folder}").format(folder=r["root"]))
        return
    if a.cmd == "passwd":                         # 0.12.0
        from .webui import auth as au
        if a.list or not a.user:
            us = au.users()
            if not us:
                print(_("No dashboard passwords yet ({file})").format(file=au.AUTH_FILE))
            for k, v in sorted(us.items()):
                print(f"{k:<16} {'admin' if v['admin'] else ''}")
            return
        if a.delete:
            print(_("Password of {user} removed").format(user=a.user) if au.delete_user(a.user) else _("{user} has no password").format(user=a.user))
            return
        if a.stdin:
            pw1 = sys.stdin.readline().rstrip("\n")
        else:
            import getpass
            pw1 = getpass.getpass(_("New password for {user}: ").format(user=a.user))
            if getpass.getpass(_("Again: ")) != pw1:
                sys.exit(_("ERROR: {message}").format(message=_("the two passwords differ")))
        au.set_password(a.user, pw1, admin=True if a.admin else (False if a.no_admin else None))
        print(_("Password of {user} set ({file}){admin}").format(user=a.user, file=au.AUTH_FILE, admin=" — admin" if au.is_admin(a.user) else ""))
        return
    if a.cmd == "service":                        # 0.12.0
        root = prj.find_root(a.root)
        toolchain = Path(__file__).resolve().parents[1]
        unit = (f"[Unit]\nDescription=OpenPnID dashboard ({root.name})\nAfter=network-online.target\n\n[Service]\nType=simple\n"
                f"WorkingDirectory={root}\nEnvironment=PYTHONPATH={toolchain}\nEnvironment=PYTHONUNBUFFERED=1\n"
                f"ExecStart={sys.executable} -m openpnid web --host {a.host} --port {a.port}{' --network-without-login' if a.no_auth else ' --auth'}\n"
                f"Restart=on-failure\n\n[Install]\nWantedBy=default.target\n")
        if not a.install:
            print(unit)
            print(_("# Install: openpnid service --install, then  systemctl --user daemon-reload && systemctl --user enable --now openpnid ;"
                    " to keep it running after logout:  loginctl enable-linger $USER  (Linux with systemd; on Windows / macOS use the task scheduler / launchd)"))
            return
        target = Path.home() / ".config" / "systemd" / "user" / "openpnid.service"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(unit, encoding="utf-8")
        print(_("Written: {file} — now:  systemctl --user daemon-reload && systemctl --user enable --now openpnid  (and  loginctl enable-linger $USER  to run without a login)").format(file=target))
        return

    rc = ops_cli.handle(a)                         # 0.14.0: the operations (ops, do, status, describe, review, requests, approve, mcp…)
    if rc is not None:
        if rc:
            sys.exit(rc)
        return

    root = prj.find_root(a.root)
    try:
        db = ProjectDB(root)
        if a.cmd == "init":
            db.create()
    except (sqlite3.Error, OSError) as e:          # 0.15.98: say which file, and the folders that choose it
        sys.exit(_("ERROR: {message}").format(message=prj.db_open_problem(root, e)))
    if a.cmd != "init" and db.needs_upgrade():       # 0.13.0: a database of an older program — upgraded here, as the dashboard does
        old = db.scalar("SELECT value FROM meta WHERE key = 'schema_version'")
        db.create()
        print(_("Database upgraded from schema {old} to {new} (nothing is renumbered)").format(old=old, new=db.scalar("SELECT value FROM meta WHERE key = 'schema_version'")), file=sys.stderr)
    if a.cmd != "init" and db.needs_capture():       # 0.12.5: the files of a project of before 0.12.5 record their tags now
        capture_identities(db)
    other = prj.open_elsewhere(db.root) if a.cmd in ("init", "load", "renames", "dexpi", "pid", "snapshot", "blueprint", "typicalize") else None
    if other:                                                   # 0.12.4: synchronised folder open on another computer
        print(_("warn: this project is open in the dashboard on the computer {host} ({user}, since {since}): close it there and wait "
                "for the synchronisation, or one of the two databases will overwrite the other").format(
                    host=other.get("host", "?"), user=other.get("user") or "?", since=str(other.get("since", "?")).replace("T", " ")[:16]))
    csv_list = {"tags": "equipment", "motors": "motors", "nozzles": "nozzles", "safety": "safety", "tieins": "tieins", "io": "io",
                "lines": "lines", "utilities": "utilities", "streams": "streams", "interlocks": "ce"}.get(a.cmd)
    if csv_list and getattr(a, "csv", False):                    # 0.17.4 (point 97): the CSV of the list, from the same sheets as the .ods
        from . import lists_export
        for f in lists_export.write_csv(db, csv_list):
            print(_("Written: {file}").format(file=f.relative_to(db.root).as_posix()))
    if a.cmd == "init":
        if db.needs_capture():
            capture_identities(db)
        version = db.scalar("SELECT value FROM meta WHERE key = 'schema_version'")
        if db.moved_from:
            print(_("Database moved out of the project folder: {old} -> {new} (0.12.5: a local copy on each computer, rebuilt from the model files)").format(old=db.moved_from.name, new=db.path))
        print(_("Database ready: {file} (schema {version})").format(file=db.path, version=version))
    elif a.cmd == "load":
        rc = load_command(db, Path(a.model), a.prune, a.force)
        if rc:
            sys.exit(rc)
    elif a.cmd == "verify":
        sys.exit(cmd_verify(db))
    elif a.cmd == "check" and a.json:              # 0.14.0
        from . import i18n as _i18n
        from .ops.read import issues as _issues
        _i18n.set_ui_lang("en")
        print(json.dumps({"issues": _issues(db)}, ensure_ascii=False, indent=2))
    elif a.cmd == "check":
        from .ops.read import issues as _issues, store_issues
        found = _issues(db)
        store_issues(db, found)                      # 0.15.49 (point 38): the forms of the objects show what concerns them
        from .ops.read import split_proposed
        look, wait = split_proposed(found)
        issues = ["warn: " + i["message"] if i["severity"] == "warning" else i["message"] for i in look]
        errors = [i for i in issues if not i.startswith("warn:")]
        try:                                         # 0.17.2 (issue #44): what is left to confirm, beside OK
            from .ops.confirm import proposed as _proposed
            from .webui.models import Models as _Models
            left = len(_proposed(db, _Models(db).files["ctrl"].data))
        except Exception:                            # noqa: BLE001 — a control model that cannot be read: the Check says why
            left = 0
        more = (" · " + _("{n} value(s) to confirm (page Values to confirm)").format(n=left)) if left else ""
        if issues or not wait:
            print("\n".join(f"  ! {i}" for i in issues) if issues else _("OK — no issues") + more)
        if wait:                                     # apart, after the others: only a confirmation is missing
            print(_("Proposed, not confirmed yet ({n} finding(s)):").format(n=len(wait)))
            attrs = [i for i in wait if i["code"] == "pfd.proposed_attribute_validated"]
            short = len(attrs) > 5 and not a.proposed
            for i in wait:
                if not (short and i in attrs):
                    print("  ! warn: " + i["message"])
            if short:
                print("  ! warn: " + _("{n} object(s) with proposed attributes not validated: {sample} … (openpnid check --proposed lists them)").format(
                    n=len(attrs), sample=", ".join(i["tags"][0] for i in attrs[:4] if i["tags"])))
        if (issues or wait) and not errors:
            print(_("OK — warnings only") + more)
        sys.exit(1 if errors else 0)
    elif a.cmd == "tags":
        items = db.equipment_list(include_deleted=a.deleted, include_fittings=a.fittings)
        if not items:
            print(_("No tagged items — load a PFD model with an 'equipment' section"))
        copies = {}
        for i in items:
            if i.get("same_as"):
                copies.setdefault(i["same_as"], []).append(i["tag15p"])
        for i in items:
            flag = "  [" + _("DELETED") + "]" if i["status"] == "deleted" else ("  [" + _("optional") + "]" if i["optional"] else "")
            client = f"  ({i['tag_client']})" if i["tag_client"] else ""
            model = f"  <{i['model']}>" if i["model"] else ""
            role = f"  [{i['typical_code']}.{i['role']}]" if i["typical_code"] else ""
            same = f"  = {i['same_as']}" if i.get("same_as") else ""                      # 0.11.5: a copy of its master
            group = copies.get(i["tag15p"])
            qty = f"  ×{1 + len(group)} ({', '.join(group)})" if group else ""           # 0.11.8: a master with its copies
            print(f"{i['tag15p']}{client}  {i['name']} — #{i['equipment_id']} {i['equipment']}{model}{role}{same}{qty}{flag}")
            if a.attrs:
                for k, (v, uom, status, target, vmin, vmax) in sorted(i["attrs"].items()):
                    mark = {"proposed": " ?", "wip": " ~", "confirmed": ""}[status]
                    rng = ""
                    if target is not None or vmin is not None or vmax is not None:
                        rng = "  (" + ", ".join(x for x in (
                            _("target {value}").format(value=target) if target is not None else "",
                            _("min {value}").format(value=vmin) if vmin is not None else "",
                            _("max {value}").format(value=vmax) if vmax is not None else "") if x) + ")"
                    print(f"    {k} = {v} {uom or ''}{rng}{mark}".rstrip())
                for co in i["components"]:
                    role = f" [{co['role']}]" if co["role"] else ""
                    direction = f" {co['direction']}" if co["direction"] else ""
                    print(f"    {co['name']} ({co['kind']}{direction}){role} {co['description'] or ''}".rstrip() + (f"  {co['attrs']}" if co["attrs"] else ""))
        if copies:
            print("\n" + _("{n} group(s) of identical items (same as): quantity on the master — v_equipment_group, v_same_as").format(n=len(copies)))
        if a.ods:                                                                            # 0.11.8: equipment list by item and by group
            from .ods_export import EquipmentListODS
            code = db.scalar("SELECT code FROM project")
            out = db.root / db.config["paths"].get("equipment_list", "04_lists/equipment_list") / f"{code}-EL-001.ods"
            print(_("Written: {file}").format(file=EquipmentListODS(db).write(out).relative_to(db.root).as_posix()))
    elif a.cmd == "issue":                             # 0.16.59 (LISTA 92)
        from .ops import run as op_run
        res = op_run(db.root, "issue_report", {"text": a.text, "expected": a.expected, "area": a.area})
        if not res.get("ok"):
            print(_("ERROR: {msg}").format(msg=res["error"]["message"]), file=sys.stderr)
            sys.exit(1)
        print("\n".join(res["changes"]))
        print(_("To send it to the developers, open (you can change the text there): {url}").format(url=res["data"]["github_url"]))
    elif a.cmd == "rfq":                               # 0.11.12
        from . import rfq
        if not a.tag and not a.all:
            print(_("ERROR: {msg}").format(msg=_("give --tag TAG… or --all")), file=sys.stderr)
            sys.exit(1)
        tags = list(a.tag or [])
        if a.all:                                      # 0.14.7: every group, by its master (the dashboard button)
            items = db.equipment_list()
            tags += [i["tag15p"] for i in items if not i.get("same_as") and i["tag15p"] not in tags
                     and i["class_code"] not in ("LOOP", "CALC") and (i["scope"] != "existing" or a.existing)]    # functions of the PLC, what is on site: nothing to buy
            if not tags:
                print(_("Nothing to package: no tagged item to buy yet."))
        for t in tags:
            try:
                folder, notes = rfq.build(db, t, pdf=not a.no_pdf, existing=a.existing)
            except (KeyError, ValueError) as e:
                print(_("ERROR: {msg}").format(msg=e.args[0]), file=sys.stderr)
                sys.exit(1)
            print(_("Written: {folder}/ ({n} files)").format(folder=folder.relative_to(db.root).as_posix(), n=len(list(folder.iterdir()))))
            for n in notes:
                print("  " + _("warn: {msg}").format(msg=n))
    elif a.cmd == "dexpi" and not a.import_file:          # 0.12.1
        from . import dexpi
        if a.format == "2.0":                             # 0.15.135: DEXPI 2.0.1, beside the 1.3 files
            from . import dexpi2_export as dexpi
            ex = dexpi.Dexpi2Exporter(db)
        else:
            ex = dexpi.DexpiExporter(db)
        folder = db.root / db.config["paths"].get("dexpi", "03_schematics/dexpi")
        files = ex.write(folder, plant=a.plant)
        from xml.etree import ElementTree as ET
        bad = 0
        for f in files:
            issues = dexpi.check(ET.parse(f).getroot())
            bad += len(issues)
            print(_("Written: {file}").format(file=f.relative_to(db.root).as_posix()) + ("" if not issues else "  — " + _("{n} structural problem(s): {first}").format(n=len(issues), first=issues[0])))
        for w in ex.warnings:
            print("  " + _("warn: {message}").format(message=w))
        if bad:
            sys.exit(1)
    elif a.cmd == "lists":                             # 0.16.62 (#38): the lists older than their models, in one go
        from . import update_all as ua
        code, _results = ua.run_lists(db, every=a.every, say=lambda line: print(line, flush=True))
        sys.exit(code)
    elif a.cmd == "update-all":                        # 0.16.44 (point 96): everything again, in one go
        from . import update_all as ua
        code, _results = ua.run(db, say=lambda line: print(line, flush=True))
        sys.exit(code if code == 1 else 0)
    elif a.cmd == "cfihos" and a.import_folder:         # 0.16.61 (point 94): the tables in
        from .ops import run as op_run
        res = op_run(db.root, "cfihos_import", {"folder": a.import_folder, "create_missing": a.create_missing}, preview=not a.apply)
        if not res.get("ok"):
            print(_("ERROR: {msg}").format(msg=res["error"]["message"]), file=sys.stderr)
            sys.exit(1)
        print("\n".join(([_("Preview — nothing written (--apply writes it):")] if not a.apply else []) + list(res["changes"])))
        for w in res.get("warnings", []):
            print("  " + _("warn: {msg}").format(msg=w))
    elif a.cmd == "cfihos":                            # 0.16.41 (point 94): CFIHOS 2.0 tables, by name only
        from . import cfihos_export as cfx
        folder = Path(a.out).expanduser() if a.out else cfx.default_folder(db)
        ex = cfx.CfihosExporter(db)
        for f in ex.write(folder):
            try:
                shown = f.relative_to(db.root).as_posix()
            except ValueError:
                shown = str(f)
            print(_("Written: {file}").format(file=shown))
        print(_("{tags} tagged objects, {lines} lines, {values} property values").format(**ex.counts)
              + ("" if not ex.unmapped_classes else " — " + _("{n} object(s) without a CFIHOS tag class name: see the report").format(n=sum(ex.unmapped_classes.values()))))
    elif a.cmd == "dexpi":                             # 0.12.2: --import FILE [--apply --unit U]
        from . import dexpi_import as di
        prop = di.read(Path(a.import_file), db.catalog)
        sm = prop.summary()
        print(_("DEXPI {file}: {drawing}").format(file=Path(a.import_file).name, drawing=prop.drawing))
        print("  " + _("{equipment} equipment, {inline} in-line objects, {instruments} instruments, {lines} lines, {terminals} off-page ends").format(**sm))
        for e in prop.equipment:
            print(f"    {e['class']:<4} {e['tag']:<14} {e['dexpi_class']:<24} " + _("nozzles {n}").format(n=", ".join(n["name"] for n in e["nozzles"]) or "—"))
        for e in prop.inline:
            print(f"    {e['class']:<4} {e['tag']:<14} {e['dexpi_class']}")
        for e in prop.instruments:
            print(f"    {e['class']:<4} {e['letters']} {e['number']}")
        for n in prop.notes:
            print("  " + _("note: {message}").format(message=n))
        if not a.apply:
            print(_("Nothing written. To import:  openpnid dexpi --import FILE --apply --unit 30050"))
        else:
            r = di.apply(db, prop, a.unit)
            for f in r["files"]:
                print("  " + _("written: {file}").format(file=f))
            print(_("Loading the BFD and PFD models to give the new objects their tags:"))
            cmd_load(db, db.model_path("bfd"), False)
            rc = cmd_load(db, db.model_path("pfd"), False)          # no prune: the new battery limits have no PFD stream yet
            db2 = ProjectDB(db.root)
            c = di.connect_lines(db2, prop, r["created"])
            for w in c["warnings"]:
                print("  " + _("warn: {message}").format(message=w))
            print(_("{n} line(s) written to {file} — Load the piping model, then check").format(n=c["lines"], file=c["file"] or "—"))
            if rc:
                sys.exit(rc)
    elif a.cmd == "import-items":                      # 0.15: through the operation items_import, the same as the dashboard
        from . import ops
        from .ops.sheet_import import template_csv
        if a.template:
            out = Path(a.file)
            out = out / "items_template.csv" if out.is_dir() else out
            out.write_bytes(template_csv(db))
            print(_("Written: {file}").format(file=out))
            return
        db.con.close()
        params = {"file": str(Path(a.file).resolve()), "create_missing": a.create}
        if a.sheet:
            params["sheet"] = a.sheet
        if a.existing:
            params["existing"] = {"*": a.existing}
        res = ops.run(db.root, "items_import", params, preview=a.preview)
        if not res.get("ok"):
            print(_("ERROR: {msg}").format(msg=res["error"]["message"]), file=sys.stderr)
            sys.exit(1)
        for c in res.get("changes", []):
            print(c)
        for w in res.get("warnings", []):
            print("  " + _("warn: {msg}").format(msg=w))
    elif a.cmd == "motors":                            # 0.14.8
        feeds = db.power_feeds()                       # 0.17.3
        for r in db.rows("SELECT tag15p, class_code, name, drives, driven_by FROM v_sub_equipment WHERE class_code IN ('MO', 'VSD') "
                         "AND status = 'active' ORDER BY class_code DESC, tag15p"):
            print(f"{r['tag15p']:<12} {r['class_code']:<4} {r['name'] or '':<34} -> {r['drives'] or '-':<12} <- {r['driven_by'] or '-':<12} {_('fed by')} {feeds.get(r['tag15p'], '-')}")
        if a.ods:
            from .ods_export import MotorListODS
            code = db.scalar("SELECT code FROM project")
            out = db.root / db.config["paths"].get("motor_list", "04_lists/motor_list") / f"{code}-ML-001.ods"
            print(_("Written: {file}").format(file=MotorListODS(db).write(out).relative_to(db.root).as_posix()))
    elif a.cmd == "nozzles":                           # 0.11.12
        rows = db.rows("SELECT * FROM v_nozzle_list")
        if a.tag:
            rows = [r for r in rows if r["tag15p"] in a.tag]
        for r in rows:
            print(f"{r['tag15p']:<12} {r['nozzle']:<5} {r['role'] or '':<16} {r['size'] or '':<8} {r['rating'] or '':<8} {('line ' + r['line'] + ' -> ' + (r['other_end'] or '')) if r['line'] else '-':<32} {r['item']}")
        if a.ods:
            from .ods_export import NozzleListODS
            code = db.scalar("SELECT code FROM project")
            name = f"{code}-NL-" + ("-".join(a.tag) if a.tag else "001") + ".ods"
            out = db.root / db.config["paths"].get("nozzle_list", "04_lists/nozzle_list") / name
            print(_("Written: {file}").format(file=NozzleListODS(db, a.tag).write(out).relative_to(db.root).as_posix()))
    elif a.cmd == "safety":                            # point 71
        from . import safety as sf
        rows = sf.rows(db)
        if not rows:
            print(_("No safety parameter yet: mark a value on the form of its object (box Safety requirements), or operation safety_mark"))
        for r in rows:
            print(f"{r['tag']:<14} {r['key']:<22} {str(r['value']) + ' ' + r['uom']:<16} {r['ref'] or '(' + _('not marked') + ')'}")
        if a.ods:
            from .ods_export import SafetyListODS
            code = db.scalar("SELECT code FROM project")
            out = db.root / db.config["paths"].get("lists", "04_lists") / "safety" / f"{code}-SP-001.ods"
            print(_("Written: {file}").format(file=SafetyListODS(db).write(out).relative_to(db.root).as_posix()))
    elif a.cmd == "tieins":                            # 0.15.40
        from .piping import tie_ins
        rows = tie_ins(db)
        if not rows:
            print(_("No port on an instance of a typical yet — the table of the ports of a typical (PFD model › Typicals)"))
        for r in rows:
            print(f"{r['instance']:<28} {r['port']:<10} {r['direction']:<5} {r['kind']:<8} {r['service']:<8} {r['size']:<5} "
                  f"{_('inside')}: {r['inside'] or _('open')} | {_('outside')}: {r['outside'] or _('open')}")
        if a.ods:
            from .ods_export import TieInsODS
            code = db.scalar("SELECT code FROM project")
            out = db.root / db.config["paths"].get("tie_ins", "04_lists/tie_ins") / f"{code}-TI-001.ods"
            print(_("Written: {file}").format(file=TieInsODS(db).write(out).relative_to(db.root).as_posix()))
    elif a.cmd == "io":                                # 0.11.11
        rows = db.rows("SELECT * FROM v_io")
        if not rows:
            print(_("No signal connected to a control terminal yet — Connections page, or 'connections' in the control model (PLC-01:AI03)"))
        for r in rows:
            print(f"{r['tag15p']:<12} {r['component']:<6} {r['io_type']:<3} {r['type'] or '':<14} {r['plc'] or ''}:{r['channel'] or ''}  {r['item']}" + (f"  [{r['alarms']} alarms]" if r["alarms"] else ""))
        pw = db.power_rows()                                  # 0.17.3: and the motors fed by their drive
        if pw:
            print("\n" + _("Power ({n}):").format(n=len(pw)))
            for r in pw:
                print(f"{r['tag15p']:<12} {r['component']:<6} {r['type'] or '':<14} {(r['board'] or '') + ':' + (r['feeder'] or '') if r['board'] else (r['fed_by'] or '')}  {r['item']}")
        if a.ods:
            from .ods_export import IOListODS
            code = db.scalar("SELECT code FROM project")
            out = db.root / db.config["paths"].get("io_list", "04_lists/io_list") / f"{code}-IO-001.ods"
            print(_("Written: {file}").format(file=IOListODS(db).write(out).relative_to(db.root).as_posix()))
    elif a.cmd == "datasheets":                        # 0.11.9
        from .ods_export import DatasheetODS
        code = db.scalar("SELECT code FROM project")
        from .ods_export import ExistingTag
        book = DatasheetODS(db, a.tag, a.existing)
        try:
            sheets = book.build()
        except ExistingTag as e:                      # 0.16.55 (issue #31)
            print(_("ERROR: {msg}").format(msg=e.args[0]), file=sys.stderr)
            sys.exit(1)
        if len(sheets) < 2:
            print(_("No tagged items (or none of the tags given) — load a PFD model with an 'equipment' section"))
        else:
            suffix = ("-" + "_".join(a.tag)[:40]) if a.tag else "-001"            # a selection gets its own file
            out = db.root / db.config["paths"].get("datasheets", "04_lists/datasheets") / f"{code}-DS{suffix}.ods"
            print(_("Written: {file} — {n} datasheet(s): {names}").format(file=book.write(out).relative_to(db.root).as_posix(), n=len(sheets) - 1,
                                                                        names=", ".join(sh.name for sh in sheets[1:9]) + (" …" if len(sheets) > 9 else "")))
            if a.odt or a.pdf:                                                      # 0.11.12
                from .odt_export import DatasheetODT, letterhead, to_pdf
                lh = letterhead(db.config, db.root)
                if lh["background_missing"]:
                    print("  " + _("warn: letterhead background {file} not found — the datasheets have header and footer text only").format(file=lh["background_missing"]))
                odt = DatasheetODT(db, a.tag, a.existing).write(out.with_suffix(".odt"))
                print(_("Written: {file}").format(file=odt.relative_to(db.root).as_posix()))
                if a.pdf:
                    pdf = to_pdf(odt)
                    print(_("Written: {file}").format(file=pdf.relative_to(db.root).as_posix()) if pdf else _("PDF not written: LibreOffice (soffice) not found — open the .odt and export it"))
    elif a.cmd == "pipeclass":
        from . import piping
        if a.action == "list":
            prj_classes = {r["code"]: dict(r) for r in db.rows("SELECT * FROM v_pipe_class")}
            print(_("Project ({n}):").format(n=len(prj_classes)))
            for code, r in prj_classes.items():
                print(f"  {code:<6} {r['description']}  [{r['material'] or ''} {r['rating'] or ''}]  DN {r['dns'] or '—'}")
            lib = piping.library(db.config)
            print(_("Library ({n}, {files}):").format(n=len(lib), files=", ".join(str(f) for f in piping.library_folders(db.config))))
            for c in lib:
                mark = "  (" + _("in the project") + ")" if c["code"] in prj_classes else ""
                print(f"  {c['code']:<6} {c.get('description', '')}  [{c.get('material', '')} {c.get('rating', '')}]  {c['origin']}{mark}")
        else:
            if not a.codes:
                sys.exit(_("ERROR: {message}").format(message=_("class codes required (openpnid pipeclass list shows the library)")))
            r = piping.import_classes(db, a.codes)
            print(_("Added to {file}: {codes} — then Load the piping model").format(file=r["file"].relative_to(db.root).as_posix(), codes=", ".join(r["added"])))
    elif a.cmd == "lines":
        from . import piping
        rows = piping.line_rows(db)
        if a.network:
            rows = [r for r in rows if r["network"] == f"{int(a.network):04d}"]
        if not rows:
            print(_("No lines — add a 'lines' section to the piping model (piping_model.json) and load it"))
            return
        master = db.scalar("SELECT value FROM meta WHERE key = 'master_case'") or ""
        vals = {(r["number"], r["case_code"], r["property"]): r["value"] for r in db.rows("SELECT * FROM v_line_value")}
        print(f"{_('Line'):<6} {_('Network'):<8} {_('Service'):<8} {'DN':>4} {_('Class'):<6} {_('From'):<20} {_('To'):<20} "
              f"{_('kg/h'):>10} {'°C':>7} {_('bar'):>7}  {_('Name')}")
        for r in rows:
            mc = r["master_case"] or master
            fl = vals.get((r["number"], mc, "mass_flow"), "-")
            tt = vals.get((r["number"], mc, "temperature"), "-")
            pp = vals.get((r["number"], mc, "pressure"), "-")
            print(f"{r['number4']:<6} {r['network']:<8} {r['service'] or '-':<8} {str(r['dn'] or '-'):>4} {r['pipe_class'] or '-':<6} "
                  f"{r['from_label'][:20]:<20} {r['to_label'][:20]:<20} {str(fl):>10} {str(tt):>7} {str(pp):>7}  {r['name']}")
        print("\n" + _("Values of the master case {case}; suggested by the balance unless typed by hand (see v_line_value).").format(case=master or "—"))
        if a.ods:
            from .ods_export import LineListODS
            code = db.scalar("SELECT code FROM project")
            out = db.root / db.config["paths"].get("line_list", "04_lists/line_list") / f"{code}-LL-001.ods"
            print(_("Written: {file}").format(file=LineListODS(db).write(out).relative_to(db.root).as_posix()))
    elif a.cmd == "utilities":
        cases, util = db.utility_summary()
        if not util:
            print(_("No utilities — load a PFD model with a 'utilities' section"))
            return
        w = max(10, *(len(c) for c in cases))
        print(f"{_('Utility'):<10} {_('uom'):<8}" + "".join(f"{c:>{w}}" for c in cases) + f"{_('SIZING'):>{w}}  " + _("case"))
        for u in util:
            print(f"{u['code']:<10} {u['uom']:<8}" + "".join(f"{_fmt(u['totals'][c]):>{w}}" for c in cases)
                  + f"{_fmt(u['design']):>{w}}  {u['design_case'] or ''}")
            if a.detail:
                for label, vals in u["consumers"]:
                    srcs = {v[1] for v in vals.values()}
                    note = "  (" + _("assumption") + ")" if srcs == {"assumption"} else ("  (" + _("partly assumption") + ")" if "assumption" in srcs else "")
                    print(f"  {'':<17}" + "".join(f"{_fmt(vals[c][0]) if c in vals else '-':>{w}}" for c in cases)
                          + f"{'':>{w}}  {label}{note}")
        print("\n" + _("Sizing = max over operating cases (no extra margin). Negative = production."))
        if a.ods:
            code = db.scalar("SELECT code FROM project")
            out = db.root / db.config["paths"].get("utility_list", "04_lists/utility_list") / f"{code}-UTL-001.ods"
            print(_("Written: {file}").format(file=UtilityListODS(db).write(out).relative_to(db.root).as_posix()))
    elif a.cmd == "streams":
        d = db.balance_data()
        if not d["streams"]:
            print(_("No PFD streams — load a PFD model first"))
            return
        if not d["values"] and not d["compositions"]:
            print(_("No recorded values — load a balance model (balance_model.json, level BAL)"))
        cases = [c for c in d["cases"] if not a.case or c["code"] == a.case]
        if a.case and not cases:
            print(_("ERROR: {message}").format(message=_("case '{case}' not found").format(case=a.case)), file=sys.stderr); sys.exit(1)
        for oc in cases:
            props = [p for p in d["properties"] if any((s["number"], oc["code"], p["code"]) in d["values"] for s in d["streams"])]
            subs = [su for su in d["substances"] if any((s["number"], oc["code"], su["code"]) in d["compositions"] for s in d["streams"])]
            print("\n" + _("Case {code} — {name}").format(code=oc["code"], name=oc["name"]))
            w = 12
            print(f"{_('No.'):<6} {_('Stream'):<28} {_('from'):<14} {_('to'):<14}" + "".join(f"{p['code'][:w]:>{w}}" for p in props) + "".join(f"{'x_' + su['code'][:w - 2]:>{w}}" for su in subs))
            print(f"{'':<6} {'':<28} {'':<14} {'':<14}" + "".join(f"{p['uom'][:w]:>{w}}" for p in props) + "".join(f"{'kg/kg':>{w}}" for _ in subs))
            for s in d["streams"]:
                cells = []
                for p in props:
                    v = d["values"].get((s["number"], oc["code"], p["code"]))
                    cells.append(f"{(str(v[0]) + ('*' if v[1] == 'assumption' else '')) if v else '-':>{w}}")
                for su in subs:
                    v = d["compositions"].get((s["number"], oc["code"], su["code"]))
                    cells.append(f"{(f'{v[0]:.3f}' + ('*' if v[1] == 'assumption' else '')) if v else '-':>{w}}")
                print(f"{s['number']:<6} {s['name'][:28]:<28} {s['from_label'][:14]:<14} {s['to_label'][:14]:<14}" + "".join(cells))
        print("\n" + _("* = assumption. Values recorded in the balance model, never computed by the toolchain."))
        if a.ods:
            code = db.scalar("SELECT code FROM project")
            out = db.root / db.config["paths"].get("stream_list", "04_lists/stream_list") / f"{code}-STR-001.ods"
            print(_("Written: {file}").format(file=StreamListODS(db).write(out).relative_to(db.root).as_posix()))
    elif a.cmd == "gantt":
        from datetime import date
        start = date.fromisoformat(a.start) if a.start else None
        g = GanttExport(db, start).build()
        code = db.scalar("SELECT code FROM project")
        out = db.root / db.config["paths"].get("gantt", "00_management/gantt") / f"{code}-PDP-gantt.xml"
        g.write(out)
        print(_("Written: {file} — {n} tasks, {start} -> {finish}").format(file=out.relative_to(db.root).as_posix(), n=len(g.tasks), start=g.start, finish=g.finish))
        print(_("Open it in ProjectLibre: File > Open, file type 'Microsoft Project XML'; then save as .pod."))
    elif a.cmd == "views":
        for v in db.view_names():
            cols, rows = db.view_rows(v)
            print(f"{v:<24} {len(rows):>5} " + _("rows") + f"   {', '.join(cols)}")
    elif a.cmd == "view":
        cols, rows = db.view_rows(a.name)
        w = [max(len(c), *(len(str(r[i])) if r[i] is not None else 0 for r in rows)) if rows else len(c) for i, c in enumerate(cols)]
        w = [min(x, 40) for x in w]
        print("  ".join(c.ljust(w[i]) for i, c in enumerate(cols)))
        for r in rows:
            print("  ".join(("" if r[i] is None else str(r[i]))[:40].ljust(w[i]) for i in range(len(cols))))
    elif a.cmd == "export":
        code = db.scalar("SELECT code FROM project")
        out = db.root / db.config["paths"].get("db_export", "04_lists/db_export") / f"{code}-DB-001.ods"
        print(_("Written: {file}").format(file=ViewsODS(db).write(out).relative_to(db.root).as_posix()))
    elif a.cmd == "sync":
        code = a.diagram or Path(a.drawio).stem
        s = DrawioSync(db, code, Path(a.drawio))
        print("\n".join(s.compare().lines()))
    elif a.cmd == "renames":
        from . import renames as rnm
        rnm.report(db, a.apply, a.json)
    elif a.cmd == "snapshot":                      # 0.11.8
        from . import snapshot as snap
        if a.auto:
            snap.set_auto(db.root, a.auto == "on")
            print(_("Automatic snapshot before every Load: {state}").format(state=a.auto))
        elif a.restore:
            if len(a.restore) < 2:
                sys.exit(_("ERROR: {message}").format(message=_("--restore needs the snapshot hash and at least one file")))
            files = snap.restore(db.root, a.restore[0], a.restore[1:])
            print(_("Restored from {ref}: {files} — Load the model files you restored; take a snapshot to keep this state").format(ref=a.restore[0], files=", ".join(files)))
        elif a.log is not None:
            rows = snap.log(db.root, a.log)
            if not rows:
                print(_("No snapshots yet — openpnid snapshot \"message\" takes the first one (the history is kept on this computer, outside the project folder)"))
            for r in rows:
                print(f"{r['hash']}  {r['when']}  {r['author']:<20} {r['message']}")
        elif a.diff:
            if not snap.has_history(db.root):
                print(_("No snapshots yet — openpnid snapshot \"message\" takes the first one (the history is kept on this computer, outside the project folder)"))
            else:
                files = snap.changed(db.root)
                if not files:
                    print(_("Nothing changed since the last snapshot"))
                else:
                    print(_("Changed since the last snapshot ({n} files):").format(n=len(files)))
                    print("\n".join(f"  {f}" for f in files))
                    print(snap.diff_stat(db.root))
        else:
            r = snap.snapshot(db.root, a.message, db, prj.current_user())
            if r.get("moved"):
                print(r["moved"])
            if r["init"]:
                print(_("History started: git repository in {folder} (on this computer, outside the project folder)").format(folder=snap.git_dir(db.root)))
            if r["nothing"]:
                print(_("Nothing changed since the last snapshot"))
            else:
                print(_("Snapshot {hash}: {message} ({n} files)").format(hash=r["hash"], message=r["message"], n=r["files"]))
    elif a.cmd == "interlocks":
        from .interlock_drawio import InterlockRenderer, interlock_data
        data = interlock_data(db)
        if not data:
            print(_("No interlocks — add an 'interlocks' section to the control model (ctrl_model.json) and load it"))
            return
        for u in data:
            print(_("Unit {unit} {name}").format(unit=u["unit_full"], name=u["unit_name"]))
            for il in u["interlocks"]:
                print(f"  {il['code']:<18} {il['kind']:<10} {il['target']} ({il['target_name']})  ←  {il['logic']}")
                if il["description"]:
                    print(f"  {'':<18} {il['description']}")
        if a.ods:
            from .ods_export import InterlockODS
            code = db.scalar("SELECT code FROM project")
            out = db.root / db.config["paths"].get("interlock_list", "04_lists/interlock_list") / f"{code}-CE-001.ods"
            print(_("Written: {file}").format(file=InterlockODS(db).write(out).relative_to(db.root).as_posix()))
        if a.drawio:
            code = db.scalar("SELECT code FROM project")
            target = db.root / db.config["paths"].get("ctrl", "03_schematics/ctrl") / f"{code}-IL-001.drawio"
            r = InterlockRenderer(db)
            path = r.write(target)
            text = _("Updated: {file} — {pages} page(s), layout kept for {kept} objects, {placed} placed automatically") if r.prev_v else \
                _("Written: {file} — {pages} page(s), layout kept for {kept} objects, {placed} placed automatically")
            print(text.format(file=path.relative_to(db.root).as_posix(), pages=r.pages, kept=r.kept, placed=r.placed))
            rc, msg = drawio_export.export(drawio_export.find_exe(db.config), path, formats=("svg", "pdf") if a.pdf else ("svg",))
            print((_("Exported: {details}") if rc == 0 else _("Export skipped: {details}")).format(details=msg.replace("\n", "\n  ")))
    elif a.cmd == "pid":
        from .pid.pid_drawio import PIDRenderer
        code = db.scalar("SELECT code FROM project")
        target = db.root / db.config["paths"].get("pid", "03_schematics/pid") / f"{code}-PID-001.drawio"
        if a.proposals or a.accept:                                                   # 0.11.13: the drawing proposes, the database confirms
            from xml.etree import ElementTree as ET
            from .pid import drawn
            if not target.exists():
                sys.exit(_("ERROR: {message}").format(message=_("no P&ID drawing yet ({file}): run  openpnid pid  first").format(file=target.relative_to(db.root).as_posix())))
            ppath = db.model_path("piping")
            piping = json.loads(ppath.read_text(encoding="utf-8")) if ppath.exists() else {"level": "PIPING", "lines": []}
            props = drawn.proposals(db, ET.parse(target).getroot(), piping)
            if not props:
                print(_("No lines drawn by hand between P&ID objects (unit and typical pages)"))
            for p_ in props:
                thr = (" → " + " → ".join(p_["through"])) if p_["through"] else ""
                print(f"#{p_['n']:<3} {p_['status']:<10} {p_['from']}{thr} → {p_['to']}" + (f"  [{p_['typical']}]" if p_["typical"] else "") +
                      (f"  DN {p_['dn']}" if p_["dn"] else "") + (f"  {p_['service']}" if p_["service"] else "") + f"  ({p_['page_name']})" +
                      (f"\n      {p_['note']}" if p_["note"] else ""))
            if a.accept:
                which = None if a.accept.strip().lower() == "all" else [int(x) for x in a.accept.replace(" ", "").split(",") if x.isdigit()]
                msgs = drawn.accept(piping, props, which)
                for m in msgs:
                    print("  " + m)
                if any(p_["status"] == "accepted" for p_ in props):
                    piping.setdefault("level", "PIPING")
                    bak = ppath.with_suffix(ppath.suffix + ".bak")
                    if ppath.exists():
                        bak.write_bytes(ppath.read_bytes())
                    ppath.parent.mkdir(parents=True, exist_ok=True)
                    ppath.write_text(json.dumps(piping, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                    print(_("Written: {file} — Load the piping model, then  openpnid pid : the hand edges become the generated lines (waypoints kept)")
                          .format(file=ppath.relative_to(db.root).as_posix()))
                elif not msgs:
                    print(_("Nothing to accept (only 'new' proposals are added)"))
            return
        r = PIDRenderer(db)
        r.legend, r.line_list = not a.no_legend, not a.no_line_list
        if a.relayout:                                                             # 0.15.83 (point 68): Reposition
            from .pid import reposition, sheets as shm_
            plan_ = shm_.Plan(db)
            for ref in a.relayout.split(","):
                pid_ = reposition.resolve(plan_, ref)
                if pid_ is None:
                    sys.exit(_("ERROR: {message}").format(message=_("no sheet '{sheet}' — the sheets: {list}").format(
                        sheet=ref.strip(), list=", ".join(f"{s_['id']} ({s_.get('drawing_no') or ''})" for s_ in plan_.sheets))))
                r.relayout_pages.add(pid_)
            r.history_why = _("before Reposition of {sheets}").format(sheets=", ".join(sorted(r.relayout_pages)))
        from . import drawing_history as dh                                        # 0.15.33 (point 24)
        last = dh.latest(target) if not target.exists() and not a.from_scratch else None
        if last is not None:                                                       # deleted by hand: the layout is not lost
            target.write_bytes(last["path"].read_bytes())
            r.history_why = _("before Generate (the drawing was missing: started from its version of {when})").format(when=last["when"].replace("T", " "))
            print(_("The drawing was missing: started from its newest version, {file} — the layout is kept (to draw it from scratch:  openpnid pid --from-scratch)")
                  .format(file=last["path"].relative_to(db.root).as_posix()))
        existed = target.exists()
        path = r.write(target)
        text = _("Updated: {file} — {pages} page(s), layout kept for {kept} objects, {placed} placed automatically") if existed else \
            _("Written: {file} — {pages} page(s), layout kept for {kept} objects, {placed} placed automatically")
        print(text.format(file=path.relative_to(db.root).as_posix(), pages=r.pages, kept=r.kept, placed=r.placed))
        if r.history is not None:
            print("  " + _("the drawing as it was is kept in {file} (tab Drawings › versions: go back to it)").format(file=r.history.relative_to(db.root).as_posix()))
        if r.relayout_report:
            from .pid import reposition
        for pid_, rep_ in sorted(r.relayout_report.items()):                            # 0.15.83 (point 68): Reposition
            print("  " + _("Reposition of {sheet}: {moved} object(s) placed from the topology ({nodes} nodes, {edges} lines between them); what overlaps {before}{after}{fits}").format(
                sheet=pid_, moved=rep_["moved"], nodes=rep_.get("nodes", 0), edges=rep_.get("edges", 0),
                before="" if rep_.get("overlaps_before") is None else f"{rep_['overlaps_before']} → ", after=rep_.get("overlaps_after", 0),
                fits="" if rep_["fits"] else " — " + _("warn: {message}").format(message=reposition.proposal(rep_))))
            if rep_.get("no_way"):                                                      # 0.17.3
                print("    " + _("warn: {message}").format(message=_("no free way for {list}: left without corners").format(list=", ".join(rep_["no_way"]))))
        if r.rerouted:                                                                  # 0.17.3
            print("  " + _("{n} line(s) and signal(s) routed again: their symbols were moved").format(n=sum(map(len, r.rerouted.values()))))
        for m_ in r.relayouts:                                                           # 0.15.48 (point 49a): the order along a line changed
            print("  " + m_)
        if r.placed_near:                                                                # 0.15.30 (point 18)
            print("  " + _("{n} new object(s) placed where they belong: on their line, next to what carries them, out of the nozzle they are connected to").format(n=r.placed_near))
        if r.inline_moved:                                                               # 0.15.120: drawn inside their line
            print("  " + _("{n} in-line object(s) drawn on the sheet of their line, inside the line (their equipment is on another sheet; "
                           "equipment and tag unchanged): {list}").format(n=len(r.inline_moved), list=", ".join(r.inline_moved)))
        if r.parked_tags:
            print("  " + _("warn: {message}").format(message=_("{n} object(s) in the parking of the sheet, their lines not drawn: move them where they belong, then Generate — {tags}")
                                                             .format(n=len(r.parked_tags), tags=", ".join(r.parked_tags))))
        if r.groups_parked:                                                               # 0.15.100: the parking in three times
            print("  " + _("{n} new equipment in the parking with their objects ({tags}): drag each one to its place in draw.io (the body is "
                           "enough), save, then Generate again — its lines are drawn then").format(n=len(r.groups_parked), tags=", ".join(r.groups_parked)))
        if r.lines_waiting:
            print("  " + _("{n} line(s) waiting for the parking, not drawn: {lines} — each is drawn when all its ends are out of the parking")
                  .format(n=len(r.lines_waiting), lines=", ".join(r.lines_waiting)))
        if r.drives_drawn:
            print("  " + _("{n} link(s) of the drive trains (machine - motor - VSD); {moved} motor(s) / VSD(s) put next to what they drive").format(n=r.drives_drawn, moved=r.drives_aligned))
        if r.taps_drawn or r.mounts_drawn:
            print("  " + _("{taps} tap(s) of the lines and {mounts} mounted object(s) joined to what carries them — drag a tap along its line").format(taps=r.taps_drawn, mounts=r.mounts_drawn))
        if r.registered:
            print("  " + _("{n} line segment(s) drawn by hand are lines of the piping model now: hand edges replaced, waypoints kept").format(n=r.registered))
        if r.layouts:
            print("  " + _("layout of imported typicals applied to {n} cell(s)").format(n=r.layouts))
        if r.hand or r.prev_extra:
            print("  " + _("kept from the drawing: {cells} cell(s) drawn by hand, {pages} page(s) added by hand, title-block data typed in draw.io")
                  .format(cells=r.hand, pages=len(r.prev_extra)))
        try:                                                                         # 0.15.47 (point 50, case 7)
            from .ops.fixes import find_in
            for f_ in find_in(db.root):
                if f_["kind"] == "piping_load":
                    print("  " + _("warn: {message}").format(message=f_["title"] + " " + _("(tab Status › Fix…)")))
        except Exception:          # noqa: BLE001 — the drawing is written: a hint that cannot be made is no error
            pass
        if r.data_edited:                                                            # 0.15.46 (point 48)
            print("  " + _("warn: {message}").format(message=_("data of {n} shape(s) changed in draw.io (Edit Data) is not read back — the database is the master, "
                                                               "change it in the dashboard; written again from the database: {tags}").format(n=len(r.data_edited), tags=", ".join(sorted(set(r.data_edited))[:12]))))
        for d in r.dangling:
            print("  " + _("warn: {message}").format(message=_("hand line no longer connected (its end object is gone): {line}").format(line=d)))
        for code in r.kept_typ:                                                      # 0.15.7
            print("  " + _("warn: {message}").format(message=_("typical {code} has no instance: its page is kept as it was (nothing new drawn on it); restore an instance or add one to draw it again").format(code=code)))
        for name in r.removed:                                                       # 0.14.2
            print("  " + _("warn: {message}").format(message=_("the sheet '{name}' is no longer in the P&ID: what was drawn on it by hand is on the page 'REMOVED {name}'").format(name=name)))
        for pid_, f in r.fit.items():
            if not f["fits"]:
                where = r.plan.drawing_no(pid_)
                print("  " + _("warn: {message}").format(message=(_("sheet {sheet}: what is drawn does not fit {format} — {needs} would do").format(sheet=where, format=f["format"], needs=f["needs"])
                                                                   if f["needs"] else _("sheet {sheet}: what is drawn does not fit even on A0 — move something to another sheet").format(sheet=where))))
        if not a.no_export:
            rc, msg = drawio_export.export(drawio_export.find_exe(db.config), path, formats=("svg", "pdf") if a.pdf else ("svg",))
            print((_("Exported: {details}") if rc == 0 else _("Export skipped: {details}")).format(details=msg.replace("\n", "\n  ")))
    elif a.cmd == "blueprint":
        from . import blueprint as bpm
        if a.action == "list":
            items = bpm.library()
            if not items:
                print(_("No blueprints in the library ({folders})").format(folders=", ".join(str(f) for f in bpm.library_folders(db.config))))
            for b in items:
                print(f"{b['code']:<16} {b['version']:<8} {b['name']}  [{b['path']}]")
        elif a.action == "export":
            if not a.what:
                sys.exit(_("ERROR: {message}").format(message=_("typical code required")))
            if a.equipment is not None:                                                   # 0.11.9
                out = bpm.export_equipment(db, a.equipment, a.what, Path(a.out) if a.out else None, force=a.force)
            elif a.item:
                out = bpm.export_item(db, a.item, a.what, Path(a.out) if a.out else None, force=a.force)
            else:
                out = bpm.export_typical(db, a.what, Path(a.out) if a.out else None, force=a.force)
            print(_("Written: {file}").format(file=out))
        elif a.action == "show":                                                           # 0.11.9
            if not a.what:
                sys.exit(_("ERROR: {message}").format(message=_("blueprint file or library name required")))
            r = bpm.show(a.what, db.config)
            print(r["readme"].rstrip())
            print("\n" + _("file: {path} · hash {hash}").format(path=r["path"], hash=r["blueprint"].get("hash", "")))
        elif a.action == "rename":
            if not a.what or not a.second:
                sys.exit(_("ERROR: {message}").format(message=_("rename needs the blueprint and the new code")))
            print(_("Renamed: {file}").format(file=bpm.rename(a.what, a.second, db.config)))
        elif a.action == "delete":
            if not a.what:
                sys.exit(_("ERROR: {message}").format(message=_("blueprint file or library name required")))
            print(_("Deleted: {file}").format(file=bpm.delete(a.what, db.config)))
        elif a.action == "diff":
            if not a.what:
                sys.exit(_("ERROR: {message}").format(message=_("typical code required")))
            r = bpm.diff(db, a.what, a.second)
            imp = r["imported"]
            print(_("Typical {code} vs blueprint {bp} {version} ({path}); imported: version {iv}, hash {ih}; blueprint hash {h}")
                  .format(code=a.what, bp=r["blueprint"], version=r["version"] or "", path=r["path"], iv=imp.get("version", "?"), ih=imp.get("hash", "?"), h=r["hash"]))
            if r["same"]:
                print(_("No differences"))
            for kind, text in r["items"]:
                print(f"  {kind:<18} {text}")
            if not r["same"]:
                print(_("Update the typical from the blueprint: openpnid blueprint update {code} — or the blueprint from the typical: openpnid blueprint export {code} --force").format(code=a.what))
        elif a.action == "update":
            if not a.what:
                sys.exit(_("ERROR: {message}").format(message=_("typical code required")))
            layers = [x.strip() for x in a.layers.split(",") if x.strip()]
            r = bpm.update_from_blueprint(db, a.what, a.second, layers)
            print(_("Typical {code} updated from blueprint {bp}").format(code=r["code"], bp=r["blueprint"]))
            for f in r["files"]:
                print("  " + _("written: {file}").format(file=f))
            for w in r["warnings"]:
                print("  " + _("warn: {message}").format(message=w))
            print(_("Next: Load the PFD model (the instances follow the typical), then the control model and the piping model"))
        else:
            if not a.what:
                sys.exit(_("ERROR: {message}").format(message=_("blueprint file or library name required")))
            layers = [x.strip() for x in a.layers.split(",") if x.strip()]
            if a.as_equipment or a.into is not None:                                      # 0.11.9: a plain equipment, or into one
                pmap = dict(x.split("=", 1) for x in a.port if "=" in x)
                r = bpm.import_blueprint(db, a.what, None, layers, mode="equipment", unit=a.unit, name=a.name, into=a.into, ports=pmap)
                print(_("Imported {bp} as objects of equipment '{name}' (unit {unit}) from {source}: {layers}")
                      .format(bp=r["code"], name=r["pending"]["equipment_name"], unit=r["pending"]["unit"], source=r["source"], layers=", ".join(r["layers"])))
                for f in r["files"]:
                    print("  " + _("written: {file}").format(file=f))
                for w in r["warnings"]:
                    print("  " + _("warn: {message}").format(message=w))
                print(_("Loading the PFD model to give the new objects their tags:"))
                rc = cmd_load(db, db.model_path("pfd"), True)
                if r["pending"].get("ctrl") or r["pending"].get("lines"):
                    db2 = ProjectDB(db.root)
                    c = bpm.connect_pending(db2, r["pending"])
                    for f in c["files"]:
                        print("  " + _("written: {file}").format(file=f))
                    for w in c["warnings"]:
                        print("  " + _("warn: {message}").format(message=w))
                    print(_("{n} control row(s) and {m} line(s) written on the new tags — Load the control model and the piping model").format(n=c["ctrl_rows"], m=c["lines"]))
                if rc:
                    sys.exit(rc)
            else:
                r = bpm.import_blueprint(db, a.what, a.as_code, layers)
                print(_("Imported typical {code} from {source}: {layers}").format(code=r["code"], source=r["source"], layers=", ".join(r["layers"])))
                for f in r["files"]:
                    print("  " + _("written: {file}").format(file=f))
                for w in r["warnings"]:
                    print("  " + _("warn: {message}").format(message=w))
                print(_("Next: add equipment rows with \"typical\": \"{code}\" and \"n\" to the PFD model, then load the PFD model, then the control model and the piping model").format(code=r["code"]))
    elif a.cmd == "typicalize":
        from . import blueprint as bpm
        r = bpm.typicalize(db, a.equipment, a.code, a.name)
        print(_("Typical {code} written to {file}: {n} objects, roles {roles} — rename the roles in the dashboard if needed, then load the PFD model")
              .format(code=a.code, file=r["file"], n=len(r["roles"]), roles=", ".join(r["roles"])))
        for w in r["warnings"]:
            print("  " + _("warn: {message}").format(message=w))
    elif a.cmd in ("bfd", "pfd"):
        kind = a.cmd.upper()
        renderer = BFDRenderer if kind == "BFD" else PFDRenderer
        codes = [a.diagram] if a.diagram else [r["code"] for r in db.rows("SELECT code FROM diagram WHERE type = ?", (kind,))]
        if not codes:                                    # a new project has no 'diagrams' entry: it is written, as `generate` does
            from . import diagrams as dg
            said = dg.ensure(db, kind, prj.current_user())
            if said:
                print(said)
                cmd_load(db, db.model_path(a.cmd), False)
                codes = [r["code"] for r in db.rows("SELECT code FROM diagram WHERE type = ?", (kind,))]
        if not codes:
            print(_("No {kind} diagram: there is nothing to draw yet, or the model changed since its last Load — Load it, then Generate again").format(kind=kind))
            sys.exit(dg.NOTHING_DRAWN)
        out_dir = db.root / db.config["paths"][a.cmd]
        exe = drawio_export.find_exe(db.config)
        for code in codes:
            target = out_dir / f"{code}.drawio"
            if target.exists():
                report = DrawioSync(db, code, target).compare()
                if not report.clean:
                    print(_("{file}: drawing data replaced by the database data:").format(file=target.relative_to(db.root).as_posix()))
                    print("\n".join(f"  {l}" for l in report.lines()))
            r = renderer(db, code)
            path = r.write(target)
            text = _("Updated: {file} — layout kept for {kept} objects, {placed} placed automatically") if r.prev_v else \
                _("Written: {file} — layout kept for {kept} objects, {placed} placed automatically")
            print(text.format(file=path.relative_to(db.root).as_posix(), kept=r.kept, placed=r.placed))
            if getattr(r, "auto", None):   # 0.13.3: BFD blocks that had no position
                print("  " + _("{n} new block(s) had no position: placed in a row below the drawing — move them in draw.io, the place is kept").format(n=len(r.auto)))
            if r.migrated_units:           # 0.11.9: u-010 -> u-30010, geometry carried over
                print(_("Unit nodes renamed to cell + unit (layout kept): {units}").format(units=", ".join(r.migrated_units)))
            rc, msg = drawio_export.export(exe, path, formats=("svg", "pdf") if a.pdf else ("svg",))
            print((_("Exported: {details}") if rc == 0 else _("Export skipped: {details}")).format(details=msg.replace("\n", "\n  ")))


def run():
    """Entry point of the `openpnid` command (pyproject) and of `python3 -m openpnid`."""
    from .project import migrate_user_dirs
    for m in migrate_user_dirs():                                            # 0.12.0: p15chain user folders -> openpnid
        print(_("User folder copied for OpenPnID: {move}").format(move=m), file=sys.stderr)
    try:
        main()
    except BrokenPipeError:        # output piped into head & co.
        sys.exit(0)
    except PermissionError as e:   # 0.13.13: a document open in another program (Windows locks it), or a folder that is not ours
        print(_("ERROR: cannot write {file} — it is open in another program (draw.io, a PDF reader, LibreOffice) or protected: close it and repeat the command.")
              .format(file=e.filename or e), file=sys.stderr)
        sys.exit(1)
    except (FileNotFoundError, FileExistsError) as e:
        print(_("ERROR: {message}").format(message=e), file=sys.stderr)
        sys.exit(1)
    except (KeyError, ValueError, sqlite3.IntegrityError) as e:   # model/data errors: clear message, nothing committed
        msg = e.args[0] if e.args else e
        print(_("ERROR: {message}").format(message=msg) + "\n" + _("Nothing was written to the database."), file=sys.stderr)
        sys.exit(1)
    except sqlite3.OperationalError as e:
        if "no such table" not in str(e):
            raise
        # 0.15.116: a project folder whose database was never built on this computer (copied, synchronised, cloned) — the
        # dashboard builds it at the first opening; the command line says what to do instead of a traceback
        print(_("ERROR: the database of this project is not built on this computer ({detail}): run openpnid init, then openpnid load "
                "of each model file — or open the project in the dashboard, which builds it by itself. The database is outside the project folder: to copy a "
                "project use openpnid save-as, which copies both.").format(detail=e), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    run()
