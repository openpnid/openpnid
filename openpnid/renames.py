"""Tag renames made by a migration (0.10.8: LSH / LSL / ZSO... -> LS / ZS...): list them and carry them into the project files.

The database already holds the new tags (init -> tag_rename). The files still carry the old ones: the model files (ctrl, pfd:
alarms, setpoints, interlock logic, loop pv / outputs, drives...) and the .drawio drawings (cell ids o:<tag>, p15_ref). `apply` rewrites
the tag text in ONE pass (swaps are safe: LSH001 -> LS001 while another object moves LS001 -> LS003 cannot chain), converts the old
switch classes in the PFD model (class LS + attribute switch_function) and writes 00_management/tag_renames.json for the manuals,
I/O lists and anything outside the toolchain. Idempotent: the old tags no longer appear after the first run. A copy of every
changed file is kept once as <file>.pre-renames.
"""

import json
import re
from pathlib import Path

from .i18n import _


def rows(db) -> list[dict]:
    if not db.scalar("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'tag_rename'"):
        return []
    return [dict(r) for r in db.rows("SELECT old_tag, new_tag, why, status, migrated_at, sub_equipment_id FROM tag_rename WHERE old_tag <> new_tag ORDER BY id")]


def _pattern(mapping: dict):
    olds = sorted(mapping, key=len, reverse=True)
    return re.compile(r"(?<![0-9A-Za-z])(" + "|".join(re.escape(o) for o in olds) + r")(?![0-9A-Za-z])")


def _backup(path: Path) -> None:
    bak = path.with_name(path.name + ".pre-renames")
    if not bak.exists():
        bak.write_bytes(path.read_bytes())


def _convert_classes(model: dict, legacy: dict) -> int:
    """Old switch classes in the PFD model -> new class + attribute switch_function (value from the old letters, status wip)."""
    n = 0
    lists = [t.get("sub", []) for t in model.get("typicals", [])] + [e.get("sub", []) for e in model.get("equipment", [])]
    for subs in lists:
        for se in subs:
            if se.get("class") in legacy:
                new_cls, fn = legacy[se["class"]]
                se["class"] = new_cls
                attrs = se.setdefault("attrs", {})
                attrs.setdefault("switch_function", [fn, "", "design", "wip"])
                n += 1
    return n


def pending(db) -> list[str]:
    """Project files (model files, drawings) that still carry an OLD tag of tag_rename: `renames --apply` has not been run yet."""
    mapping = {r["old_tag"]: r["new_tag"] for r in rows(db)}
    if not mapping:
        return []
    pat = _pattern(mapping)
    targets = [db.model_path(k) for k in db.DEFAULT_MODELS] + sorted((db.root / "03_schematics").rglob("*.drawio"))
    return [str(p.relative_to(db.root).as_posix()) for p in targets if p.exists() and pat.search(p.read_text(encoding="utf-8"))]


def apply(db) -> dict:
    """Rewrite the project files. Returns {'files': [changed relative paths], 'tags': n renames, 'classes': n converted objects}."""
    mapping = {r["old_tag"]: r["new_tag"] for r in rows(db)}
    out = {"files": [], "tags": len(mapping), "classes": 0}
    legacy = db.legacy_switches()
    pfd_path = db.model_path("pfd")
    if legacy and pfd_path.exists():
        model = json.loads(pfd_path.read_text(encoding="utf-8"))
        out["classes"] = _convert_classes(model, legacy)
        if out["classes"]:
            _backup(pfd_path)
            pfd_path.write_text(json.dumps(model, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            out["files"].append(str(pfd_path.relative_to(db.root).as_posix()))
    if mapping:
        pat = _pattern(mapping)
        targets = [db.model_path(k) for k in db.DEFAULT_MODELS] + sorted((db.root / "03_schematics").rglob("*.drawio"))
        for path in targets:
            if not path.exists():
                continue
            text = path.read_text(encoding="utf-8")
            new = pat.sub(lambda m: mapping[m.group(1)], text)
            if new != text:
                _backup(path)
                path.write_text(new, encoding="utf-8")
                rel = str(path.relative_to(db.root).as_posix())
                if rel not in out["files"]:
                    out["files"].append(rel)
        dest = db.root / "00_management" / "tag_renames.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps({"_doc": "Tags changed by the migration to 0.10.8 (switches: one class per variable). Old tags still "
                           "appear in manuals, I/O lists and documents made outside the toolchain.",
                           "renames": rows(db)}, indent=2, ensure_ascii=False) + "\n"
        if not dest.exists() or dest.read_text(encoding="utf-8") != text:
            dest.write_text(text, encoding="utf-8")
            out["files"].append(str(dest.relative_to(db.root).as_posix()))
    return out


def report(db, do_apply: bool, json_path: str | None) -> None:
    rs = rows(db)
    if not rs:
        print(_("No tag renames recorded in this database."))
    for r in rs:
        extra = "  (" + _("number changed: already taken") + ")" if r["why"] != "letters" else ""
        retired = "  [" + _("retired tag") + "]" if r["status"] == "deleted" else ""
        print(f"  {r['old_tag']:<14} -> {r['new_tag']}{extra}{retired}")
    if json_path:
        Path(json_path).write_text(json.dumps(rs, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(_("Written: {file}").format(file=json_path))
    if do_apply:
        res = apply(db)
        print(_("Applied: {tags} tags, {classes} objects converted, files changed: {files}")
              .format(tags=res["tags"], classes=res["classes"], files=", ".join(res["files"]) or "—"))
    else:
        print(_("Nothing changed in the files. To carry the new tags into the model files and drawings: openpnid renames --apply"))
