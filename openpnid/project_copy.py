"""Save as (0.15.74): a copy of a project in a new folder, with its own database and its own history.

    save_as(src, dest, code=None, name=None, client=None)

What it does, in order:
  1. checks the new folder (missing or empty, not inside the project, not the home folder) and the new code;
  2. copies the project folder, without what belongs to this computer or to a running dashboard: the marker of an open dashboard,
     a database left next to project.json, SQLite journals, LibreOffice locks, .git, the folders of the sync tools;
  3. writes project.json of the copy: code, name, client, `copied_from` (code, name, folder, when); a database named with an absolute path
     (`toolchain.db: ~/…/x.db`) gets a plain name, or the two projects would share one database;
  4. copies the database of this computer into the place of the copy (SQLite backup: safe while the dashboard runs) and writes the
     new code, name and client in its project row. No database yet (a project never loaded here): the copy gets an empty one;
  5. a NEW CODE is in the names of the files and in the drawing numbers (`15P-DRY-PID-001.drawio`, `15P-DRY-30010-PID-001`), so:
     every file whose name starts with `<old code>-` is renamed, and in the text files of the copy (model files, drawings, their
     versions in _history, workflow_state.json, README…) `<old code>-` becomes `<new code>-` where it is a whole word; then the
     models are loaded again in the order of the chain, so the database has the new drawing numbers. ODS and PDF files are not
     rewritten (they are outputs: generate them again);
  6. records the copy in the registry, takes a first snapshot of the history of the copy, writes a line in its audit log.

The project of origin is never changed.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from . import project as prj
from .i18n import _

CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
TEXT_SUFFIXES = {".json", ".drawio", ".md", ".txt", ".csv", ".svg", ".xml", ".bak"}      # .bak: the versions of a drawing (_history)
IGNORE = (prj.OPEN_MARKER, ".git", "@eaDir", "#recycle", ".SynologyWorkingDirectory", ".stfolder", "__pycache__",
          "*.db-journal", "*.db-wal", "*.db-shm", ".~lock.*#", "~$*")
MODEL_ORDER = ("bfd", "pfd", "bal", "ctrl", "team", "piping")
MODEL_DEFAULTS = {"bfd": "03_schematics/bfd/bfd_model.json", "pfd": "03_schematics/pfd/pfd_model.json",
                  "bal": "02_calculations/balances/balance_model.json", "ctrl": "03_schematics/ctrl/ctrl_model.json",
                  "team": "00_management/team_model.json", "piping": "03_schematics/pid/piping_model.json"}


def default_destination(src: Path) -> Path:
    """The folder proposed for the copy: next to the project, `<folder>_copy` (then _copy2, _copy3…)."""
    src = Path(src).resolve()
    cand, i = src.with_name(src.name + "_copy"), 2
    while cand.exists():
        cand, i = src.with_name(f"{src.name}_copy{i}"), i + 1
    return cand


def check(src: Path, dest: Path, code: str) -> None:
    """Raises ValueError with the reason when the copy cannot be made there or with that code."""
    src, dest = Path(src).resolve(), Path(dest).expanduser().resolve()
    if not str(dest).strip() or dest in (Path.home().resolve(), Path("/")):
        raise ValueError(_("save as: choose a new folder for the copy (not the home folder)"))
    if dest == src or src in dest.parents:
        raise ValueError(_("save as: the new folder cannot be the project folder or a folder inside it"))
    if dest in src.parents:
        raise ValueError(_("save as: the new folder cannot contain the project folder"))
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        raise ValueError(_("save as: {folder} already exists and is not empty — choose a new folder").format(folder=dest))
    if not CODE_RE.match(code or ""):
        raise ValueError(_("save as: the code '{code}' — letters, digits, '-', '_' and '.', starting with a letter or a digit").format(code=code))


def _ignore(src_root: Path, config: dict):
    """The ignore function of copytree: the fixed patterns + a database left next to project.json (up to 0.12.4)."""
    pats = shutil.ignore_patterns(*IGNORE)
    old = prj.old_db_file(src_root, config)

    def ign(folder, names):
        out = set(pats(folder, names))
        if old is not None and Path(folder).resolve() == src_root:
            out |= {n for n in names if n in (old.name, old.name + "-wal", old.name + "-shm")}
        return out
    return ign


def _word_re(old: str) -> re.Pattern:
    """`<old>-` as a whole word: not after a letter, a digit or '_' (so `X15P-DRY-` is not touched)."""
    return re.compile(r"(?<![A-Za-z0-9_])" + re.escape(old) + r"(?=-)")


def _rename_code(dest: Path, old: str, new: str) -> tuple[int, int]:
    """Files named `<old>-…` renamed to `<new>-…`; `<old>-` → `<new>-` in the text files. Returns (renamed, rewritten)."""
    rx, renamed, rewritten = _word_re(old), 0, 0
    for p in sorted(dest.rglob("*"), key=lambda q: len(q.parts), reverse=True):     # deepest first: a renamed folder does not move what is left
        if not p.is_file():
            continue
        if p.suffix.lower() in TEXT_SUFFIXES and p.name != "audit.jsonl":
            try:
                text = p.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                text = None
            if text is not None:
                new_text = rx.sub(new, text)
                if new_text != text:
                    p.write_text(new_text, encoding="utf-8")
                    rewritten += 1
        if p.name.startswith(old + "-"):
            p.rename(p.with_name(new + p.name[len(old):]))
            renamed += 1
    return renamed, rewritten


def _copy_db(src_db: Path, dest_db: Path) -> bool:
    """SQLite backup of the database of the project into the place of the copy. False when there is no database yet."""
    if not src_db.exists() or src_db.stat().st_size == 0:
        return False
    dest_db.parent.mkdir(parents=True, exist_ok=True)
    if dest_db.exists():                   # a database of a folder that had the same path before (deleted since): put aside, never reused
        dest_db.rename(dest_db.with_name(dest_db.name + ".stale-" + datetime.now().strftime("%Y%m%d-%H%M%S")))
    s = sqlite3.connect(f"file:{src_db}?mode=ro", uri=True)
    d = sqlite3.connect(dest_db)
    try:
        s.backup(d)
    finally:
        s.close()
        d.close()
    return True


def _set_project_row(dest_db: Path, code: str, name: str, client: str) -> None:
    con = sqlite3.connect(dest_db)
    try:
        if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'project'").fetchone():
            con.execute("UPDATE project SET code = ?, name = ?, client = ? WHERE id = 1", (code, name, client))
            con.commit()
    finally:
        con.close()


def _reload(dest: Path, config: dict) -> list[dict]:
    """The models of the copy loaded again in the order of the chain (the new drawing numbers into the database).
    [{model, ok, out}] — stops at the first Load that fails; a model file that does not exist is skipped."""
    out = []
    models = (config.get("toolchain") or {}).get("models") or {}
    env = dict(os.environ)
    env.pop("OPENPNID_PROJECT", None)
    env.pop("P15_PROJECT", None)
    pkg_parent = str(Path(__file__).resolve().parent.parent)
    env["PYTHONPATH"] = pkg_parent + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    for key in MODEL_ORDER:
        f = dest / (models.get(key) or MODEL_DEFAULTS[key])
        if not f.exists():
            continue
        r = subprocess.run([sys.executable, "-m", "openpnid", "--project", str(dest), "load", str(f), "--prune"],
                           cwd=str(dest), env=env, capture_output=True, text=True, timeout=900)
        ok = r.returncode in (0, 2)                    # 2: loaded with warnings
        out.append({"model": key, "ok": ok, "out": (r.stdout + r.stderr).strip()[-2000:]})
        if not ok:
            break
    return out


def save_as(src: Path, dest: Path, code: str | None = None, name: str | None = None, client: str | None = None,
            user: str | None = None, reload: bool = True) -> dict:
    """Copy the project `src` into `dest` (see the module). Returns {root, key, code, name, db, db_copied, renamed, rewritten, loads,
    notes}. Raises ValueError (folder or code not valid) before anything is written."""
    src = Path(src).resolve()
    cfg_src = json.loads((src / prj.PROJECT_FILE).read_text(encoding="utf-8"))
    p_src = cfg_src.get("project") or {}
    old = str(p_src.get("code") or src.name)
    code = (code or old).strip()
    name = (name if name is not None else (p_src.get("name") or src.name)).strip() or (p_src.get("name") or src.name)
    client = (client if client is not None else (p_src.get("client") or "")).strip()
    dest = Path(dest).expanduser().resolve()
    check(src, dest, code)

    if dest.exists():                                  # an empty folder: copytree wants to create it
        dest.rmdir()
    shutil.copytree(src, dest, ignore=_ignore(src, cfg_src), symlinks=True)

    cfg = json.loads((dest / prj.PROJECT_FILE).read_text(encoding="utf-8"))
    p = cfg.setdefault("project", {})
    p.update({"code": code, "name": name, "client": client})
    p.pop("colour", None)                              # 0.16.63 (issue #32): a fork does not inherit the colour of its source
    p.pop("colour_auto", None)
    p["copied_from"] = {"code": old, "name": str(p_src.get("name") or src.name), "path": str(src),     # 0.15.108: the name too (the header)
                        "when": datetime.now().isoformat(timespec="seconds")}
    tc = cfg.setdefault("toolchain", {})
    dbname = str(tc.get("db") or "project.db")
    if dbname.startswith("~") or Path(dbname).is_absolute():   # an absolute database: the two projects would share it
        tc["db"] = prj.slugify(name) + ".db"
    (dest / prj.PROJECT_FILE).write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    notes = []
    src_db, dest_db = prj.db_file(src, cfg_src), prj.db_file(dest, cfg)
    copied = _copy_db(src_db, dest_db)
    if copied:
        _set_project_row(dest_db, code, name, client)
    else:
        notes.append(_("this project has no database on this computer yet: the copy starts with an empty one — Load the models"))

    renamed = rewritten = 0
    loads = []
    if code != old:
        renamed, rewritten = _rename_code(dest, old, code)
        if copied and reload:
            loads = _reload(dest, cfg)
            if loads and not loads[-1]["ok"]:
                notes.append(_("the Load of the {model} model of the copy stopped: open the copy and Load it (its message says why)")
                             .format(model=loads[-1]["model"].upper()))
        notes.append(_("ODS, PDF and other generated files keep the old code inside: generate them again in the copy"))

    if not copied:                                    # an empty database with the project row
        from .db import ProjectDB
        db = ProjectDB(dest)
        db.create()
        db.con.close()

    if copied:                                         # 0.17.2 (issue #45): who was who at the copy — requests_replay matches by it
        write_identity_map(dest, dest_db, old, code, str(src))
    key = prj.touch_registry(dest, cfg) or code
    try:
        f = dest / "00_management" / "audit.jsonl"
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), "user": user or prj.current_user(), "file": prj.PROJECT_FILE,
                                 "what": f"save as: copy of {old} ({src})"}, ensure_ascii=False) + "\n")
    except OSError:
        pass
    try:                                              # the history of the copy starts here (the one of the original stays with it)
        from . import snapshot as snap
        snap.snapshot(dest, _("Save as: copy of {code} ({folder})").format(code=old, folder=src), user=user)
    except Exception:  # noqa: BLE001 — no git on this computer: the copy works without a history
        notes.append(_("no snapshot of the copy (git not available): the history starts at the first snapshot"))
    return {"root": dest, "key": key, "code": code, "old_code": old, "name": name, "db": dest_db, "db_copied": copied,
            "renamed": renamed, "rewritten": rewritten, "loads": loads, "notes": notes}


IDENTITY_FILE = Path("00_management") / "identity_map.json"


def write_identity_map(dest: Path, dest_db: Path, old: str, code: str, src: str) -> None:
    """0.17.2 (issue #45): the objects and lines as they were when the project was copied — tag, class, name, equipment (name),
    and the line numbers with their ends — written in the copy. After the copy the same tag can be given to two different objects in
    the two projects: what is not in the map was made after the copy and is never matched by its tag alone."""
    try:
        con = sqlite3.connect(f"file:{dest_db}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        try:
            items = {r["tag15p"]: {"class": r["class_code"], "name": r["name"], "equipment": r["equipment"]}
                     for r in con.execute("SELECT t.tag15p, se.class_code, se.name, e.name AS equipment FROM v_tag t "
                                          "JOIN sub_equipment se ON se.id = t.sub_equipment_id JOIN equipment e ON e.id = se.equipment_id "
                                          "WHERE se.status = 'active'")}
            lines = {f"{r['number']:04d}": {"from": r["from_ref"], "to": r["to_ref"]}
                     for r in con.execute("SELECT number, from_ref, to_ref FROM line WHERE status = 'active'")}
            equipment = {str(r["id"]): r["name"] for r in con.execute("SELECT id, name FROM equipment WHERE status = 'active'")}
        finally:
            con.close()
    except sqlite3.Error:
        return
    f = dest / IDENTITY_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"copied_from": {"code": old, "path": src}, "copy": code, "when": datetime.now().isoformat(timespec="seconds"),
                             "items": items, "lines": lines, "equipment": equipment}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def summary(r: dict) -> str:
    """The message shown after a Save as (dashboard and command line)."""
    lines = [_("Saved as {code} — {name} in {folder}").format(code=r["code"], name=r["name"], folder=r["root"])]
    if r["db_copied"]:
        lines.append(_("database copied: {file}").format(file=r["db"]))
    if r["code"] != r["old_code"]:
        lines.append(_("code {old} → {new}: {n} file(s) renamed, {m} text file(s) updated").format(old=r["old_code"], new=r["code"],
                                                                                                    n=r["renamed"], m=r["rewritten"]))
        if r["loads"]:
            lines.append(_("loaded again: {models}").format(models=", ".join(ld["model"].upper() + ("" if ld["ok"] else " ✗") for ld in r["loads"])))
    lines += r["notes"]
    return "\n".join(lines)
