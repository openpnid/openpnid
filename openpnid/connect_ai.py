"""0.16.60 (LISTA 86, first part) — the AI through the server, the main way in and an easy one.

- **Connect your AI** (page of the dashboard): finds the configuration file of Claude Desktop on this computer, shows the entry it adds
  for OpenPnID (the other servers stay), writes it after a copy of the file as it was; for Claude Code and the other assistants, the
  command or the text to copy.
- **The server follows the project open in the dashboard**: `openpnid mcp --follow` (the entry written) has no fixed folder; at every
  call it works on the project of the last page the dashboard showed on this computer (a small file in the user data folder). A
  session of the AI stays on the project where it began until it is ended. Every answer says on which project it worked.
- **The AI proposes, I accept** is on in a new project (`openpnid new`); a project of before asks it once in the strip.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from . import project as prj
from .i18n import _

SERVER_NAME = "openpnid"


# ------------------------------------------------------------------------------------------------ the project open in the dashboard
def current_file() -> Path:
    return prj.user_dirs()[1] / "current_project.json"


_LAST: dict = {}


def set_current(root, code: str = "", name: str = "") -> None:
    """The dashboard showed a page of this project: the server of an AI started with --follow works on it from the next call."""
    root = str(Path(root).resolve())
    if _LAST.get("root") == root:
        return
    f = current_file()
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps({"root": root, "code": code, "name": name, "at": datetime.now().isoformat(timespec="seconds")},
                                  ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(f)
        _LAST["root"] = root
    except OSError:
        pass


def current() -> Path | None:
    """The project of the last page the dashboard showed on this computer (None: none yet, or the folder is gone)."""
    try:
        data = json.loads(current_file().read_text(encoding="utf-8"))
        p = Path(data.get("root") or "")
        return p if (p / prj.PROJECT_FILE).exists() else None
    except (OSError, ValueError):
        return None


def project_label(root) -> dict:
    """{code, name, folder} of a project, as every answer of the server says it."""
    try:
        cfg = json.loads((Path(root) / prj.PROJECT_FILE).read_text(encoding="utf-8"))
        p = cfg.get("project") or {}
        return {"code": p.get("code", ""), "name": p.get("name", ""), "folder": str(Path(root).resolve())}
    except (OSError, ValueError):
        return {"code": "", "name": "", "folder": str(root)}


# ------------------------------------------------------------------------------------------------ Claude Desktop
def claude_config_path() -> Path:
    """Where Claude Desktop keeps its configuration on this computer."""
    home = Path.home()
    if os.name == "nt":
        return Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming") / "Claude" / "claude_desktop_config.json"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    return Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "Claude" / "claude_desktop_config.json"


def _toolchain() -> Path:
    return Path(__file__).resolve().parent.parent


def server_entry() -> dict:
    """The entry of OpenPnID for mcpServers: this Python, the server that follows the dashboard (PYTHONPATH when the program is a
    folder, not an installed package)."""
    entry = {"command": sys.executable, "args": ["-m", "openpnid", "mcp", "--follow"]}
    here = Path(__file__).resolve()
    if not any(part in ("site-packages", "dist-packages") for part in here.parts):
        entry["env"] = {"PYTHONPATH": str(_toolchain())}
    return entry


def claude_code_command() -> str:
    e = server_entry()
    env = "".join(f" -e {k}={v}" for k, v in (e.get("env") or {}).items())
    return f"claude mcp add {SERVER_NAME}{env} -- {e['command']} {' '.join(e['args'])}"


def plan(path: Path | None = None) -> dict:
    """What Connect your AI would write: {path, exists, others: [names of the servers kept], before: entry or None, after: whole file}."""
    path = Path(path or claude_config_path())
    data: dict = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8") or "{}")
        except ValueError as e:
            raise ValueError(_("{file} does not read as JSON ({error}): correct it or move it away, then try again").format(file=path, error=e)) from None
        if not isinstance(data, dict):
            raise ValueError(_("{file} is not a JSON object: correct it or move it away, then try again").format(file=path))
    servers = dict(data.get("mcpServers") or {})
    before = servers.get(SERVER_NAME)
    servers[SERVER_NAME] = server_entry()
    after = dict(data, mcpServers=servers)
    return {"path": path, "exists": path.exists(), "others": sorted(k for k in servers if k != SERVER_NAME), "before": before, "after": after,
            "same": before == servers[SERVER_NAME]}


def write(path: Path | None = None) -> dict:
    """Writes the entry (the other servers stay), after a copy of the file as it was: {path, backup}."""
    p = plan(path)
    backup = None
    if p["exists"]:
        backup = p["path"].with_name(p["path"].name + ".bak-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
        shutil.copyfile(p["path"], backup)
    p["path"].parent.mkdir(parents=True, exist_ok=True)
    p["path"].write_text(json.dumps(p["after"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"path": p["path"], "backup": backup}


def last_ai_call(root) -> str:
    """When an AI last called the server on this project (the journal of the strip), or ''."""
    try:
        from .ops import assistant as asst
        rows = asst.activity(root, 1)
        return rows[0].get("ts", "") if rows else ""
    except Exception:                      # noqa: BLE001
        return ""
