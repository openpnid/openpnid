"""0.15.131 (IDEA 75): the projects, for an assistant — project_fork (an independent copy in a new folder: the engine of Save as),
project_open (a project folder made known to this computer and described) and project_close (this computer no longer has the project
open). The dashboard does the same with its menu File."""

from __future__ import annotations

import json
from pathlib import Path

from .. import project as prj
from ..i18n import _
from .core import OpError, op


@op("project_fork", "write", "Creates a fork: an independent copy of this project in a new folder (missing or empty), with a new code and "
    "name if given (the files and drawing numbers renamed, its models loaded again); this project does not change. The menu File of the "
    "dashboard: Create a fork….", group="projects",
    params={"folder": {"type": "string", "description": "the new folder of the copy (absolute path; not the home folder, not inside the project)"},
            "code": {"type": "string", "description": "the code of the copy (default: the same)"},
            "name": {"type": "string", "description": "the name of the copy (default: the same — better another one)"},
            "client": {"type": "string"}}, required=("folder",))
def project_fork(ws, p, preview):
    from .. import project_copy
    folder = Path(str(p["folder"])).expanduser()
    cfg = json.loads((ws.root / prj.PROJECT_FILE).read_text(encoding="utf-8"))
    code = (p.get("code") or (cfg.get("project") or {}).get("code") or "").strip()
    try:
        project_copy.check(ws.root, folder, code)
    except ValueError as e:
        raise OpError("refused", str(e)) from None
    if preview:
        return {"changes": [_("a fork of this project would be made in {folder} (code {code})").format(folder=folder, code=code)]}
    ws.close()                                           # the copy reads the database of this project
    r = project_copy.save_as(ws.root, folder, p.get("code") or None, p.get("name"), p.get("client"), user=ws.actor.label)
    ws.open()
    return {"changes": [_("fork made: {folder} (code {code}, name {name})").format(folder=r["root"], code=r["code"], name=r["name"])],
            "data": {"root": str(r["root"]), "code": r["code"], "name": r["name"], "loads_ok": all(ld["ok"] for ld in r["loads"]),
                     "notes": list(r.get("notes") or [])},
            "warnings": [project_copy.summary(r)]}


@op("project_open", "read", "Describes the project in a folder (code, name, client, the schema of its database) so that the user can work "
    "on it; the folder or one of its parents must hold project.json. Work on it then with its folder (--root, or the server MCP started "
    "there). The menu File of the dashboard: Open project….", group="projects",
    params={"folder": {"type": "string", "description": "the folder of the project (absolute path)"}}, required=("folder",))
def project_open(ws, p, preview):
    try:
        root = prj.find_root(str(p["folder"]))
    except FileNotFoundError as e:
        raise OpError("not_a_project", str(e)) from None
    cfg = json.loads((root / prj.PROJECT_FILE).read_text(encoding="utf-8"))
    info = cfg.get("project") or {}
    other = prj.open_elsewhere(root)
    return {"data": {"root": str(root), "code": info.get("code", ""), "name": info.get("name", ""), "client": info.get("client", ""),
                     "schema": (cfg.get("toolchain") or {}).get("schema_version", ""), "fork_of": (cfg.get("fork_of") or {}).get("code", "") if isinstance(cfg.get("fork_of"), dict) else "",
                     "open_elsewhere": other or None}}


@op("project_close", "write", "This computer no longer has the project open (the mark the other computers of a synchronised folder see is "
    "taken away). Nothing of the project changes. The menu File of the dashboard: Close project.", group="projects", params={})
def project_close(ws, p, preview):
    if preview:
        return {"changes": [_("the project would be closed on this computer")]}
    prj.unmark_open(ws.root)
    return {"changes": [_("project closed on this computer")]}
