"""Projects (0.10): which project a command works on, the registry of known projects, the current user,
and the creation of a new project tree.

A project is the folder that holds project.json. Resolution order of the current project:
  1. --root / --project PATH on the command line
  2. the environment variable OPENPNID_PROJECT (or the old P15_PROJECT)
  3. the current directory or one of its parents that holds project.json
  4. otherwise an error listing the known projects (registry)

Registry  ~/.config/openpnid/projects.json   {code: {path, name, last_opened}} — updated by every command that
          opens a project (ProjectDB), used by the dashboard's project chooser and by the error message.
Database  0.12.5: a local copy, in the user data folder of each computer (db_file) — the model files record every decision of the
          database (tags, retired objects, ids, line numbers), so each computer rebuilds the same database from them.
Open      0.12.4: the dashboard writes OPEN_MARKER in the project folder while it runs (computer, user, since) and removes it when
          it stops: a project folder synchronised between two computers (Synology Drive, Nextcloud) carries it, and the other
          computer warns before anyone edits there (two computers changing the same model files at once make a sync conflict).
User      OPENPNID_USER (or P15_USER), else "user" in ~/.config/openpnid/config.json, else the login name — groundwork for the
          multi-user version: written in the audit log and in the _meta of the model files saved by the dashboard.
"""

import getpass
import hashlib
import json
import os
import socket
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path

from .i18n import _

PROJECT_FILE = "project.json"
APP = "openpnid"


def env(name: str, default: str | None = None) -> str | None:
    """0.12.0: OPENPNID_<NAME>, else the old P15_<NAME> (kept for the scripts that set it), else `default`."""
    return os.environ.get(f"OPENPNID_{name}") or os.environ.get(f"P15_{name}") or default


def user_dirs(app: str = APP) -> tuple[Path, Path]:
    """(config dir, data dir) of the user for this platform (0.12.0):
    Linux / BSD  $XDG_CONFIG_HOME/<app> (~/.config/<app>),  $XDG_DATA_HOME/<app> (~/.local/share/<app>)
    Windows      %APPDATA%\\<app>,                         %LOCALAPPDATA%\\<app> (else %APPDATA%)
    macOS        ~/Library/Application Support/<app> for both (XDG variables win when set: the tests use them)."""
    home = Path.home()
    if os.environ.get("XDG_CONFIG_HOME") or os.environ.get("XDG_DATA_HOME"):
        return (Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / app,
                Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share") / app)
    if os.name == "nt":
        roaming = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
        local = Path(os.environ.get("LOCALAPPDATA") or roaming)
        return roaming / app, local / app
    import sys
    if sys.platform == "darwin":
        base = home / "Library" / "Application Support" / app
        return base, base
    return home / ".config" / app, home / ".local" / "share" / app


CONFIG_DIR, DATA_DIR = user_dirs()
REGISTRY_FILE = CONFIG_DIR / "projects.json"
CONFIG_FILE = CONFIG_DIR / "config.json"
TREE_FILE = Path(__file__).resolve().parent / "project_tree.json"


def migrate_user_dirs() -> list[str]:
    """0.12.0: the first run copies the user folders of p15chain (registry, config, blueprint and pipe-class libraries) into the
    OpenPnID ones, when those do not exist yet. The old folders are left in place. Returns what was copied."""
    import shutil
    old_cfg, old_data = user_dirs("p15chain")
    done = []
    for old, new in ((old_cfg, CONFIG_DIR), (old_data, DATA_DIR)):
        try:
            if old.is_dir() and not new.exists() and old != new:
                shutil.copytree(old, new)
                done.append(f"{old} -> {new}")
        except OSError:
            pass
    return done


# ------------------------------------------------------------------ resolution
def db_file(root: Path, config: dict) -> Path:
    """0.12.5: the database of a project on THIS computer. toolchain.db is a bare name by default (`gum_drying_skid.db`): the file is
    then <user data>/db/<code>~<folder>-<hash>.db (the hash of the absolute folder path keeps two copies of a project apart), outside
    the project folder that a sync tool copies between computers. OPENPNID_DB_DIR changes that folder. A toolchain.db that is an
    absolute path or starts with ~ is used as it is."""
    name = str((config.get("toolchain") or {}).get("db") or "project.db")
    if name.startswith("~") or Path(name).is_absolute():
        return Path(name).expanduser()
    root = Path(root).resolve()
    code = str((config.get("project") or {}).get("code") or "project")
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{code}~{root.name}")
    h = hashlib.sha1(str(root).encode("utf-8")).hexdigest()[:8]
    return Path(env("DB_DIR") or user_dirs()[1] / "db") / f"{stem}-{h}.db"


def db_open_problem(root: Path, err: Exception) -> str:
    """0.15.98: why the database of a project could not be opened or created — the file it tried, the folders that decide it
    (OPENPNID_DB_DIR, XDG_DATA_HOME, XDG_CONFIG_HOME) and the error."""
    try:
        cfg = json.loads((Path(root) / "project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cfg = {}
    try:
        where = str(db_file(root, cfg))
    except Exception:  # noqa: BLE001
        where = "?"
    unset = "(" + "not set" + ")"         # i18n: skip (a placeholder in a list of variables)
    shown = ", ".join(f"{k}={os.environ.get(k) or unset}" for k in ("OPENPNID_DB_DIR", "XDG_DATA_HOME", "XDG_CONFIG_HOME"))
    from .i18n import _
    return _("cannot open the database {file}: {error} — the folder must exist and be writable by you; it is chosen by {vars} "
             "(see the help, Troubleshooting › When Load fails)").format(file=where, error=err, vars=shown)


def history_dir(root: Path, config: dict) -> Path:
    """0.12.6: the git repository of the project snapshots on THIS computer, next to its database: <user data>/history/<code>~<folder>-
    <hash>.git (OPENPNID_HISTORY_DIR changes the folder). Not in the project folder: a sync tool (Synology Drive) breaks a .git
    folder copied between two computers. Each computer keeps its own history of the same files."""
    root = Path(root).resolve()
    code = str((config.get("project") or {}).get("code") or "project")
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{code}~{root.name}")
    h = hashlib.sha1(str(root).encode("utf-8")).hexdigest()[:8]
    return Path(env("HISTORY_DIR") or user_dirs()[1] / "history") / f"{stem}-{h}.git"


def old_db_file(root: Path, config: dict) -> Path | None:
    """Where the database was up to 0.12.4 (next to project.json), when toolchain.db is a bare name; else None."""
    name = str((config.get("toolchain") or {}).get("db") or "")
    if not name or name.startswith("~") or Path(name).is_absolute():
        return None
    return Path(root) / name


OPEN_MARKER = ".openpnid_open.json"


def host() -> str:
    """The name of this computer (shown in the 'open on' warning)."""
    return socket.gethostname() or "?"


def read_open(root: Path) -> dict | None:
    """The marker of a dashboard that has the project open: {host, user, since, pid}, or None."""
    try:
        return json.loads((Path(root) / OPEN_MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def open_elsewhere(root: Path) -> dict | None:
    """0.12.4: the marker when the project is open in a dashboard on ANOTHER computer (or a live one of another process here
    is not a problem: SQLite locks the file on one computer). A marker of this computer whose process is gone is stale: None."""
    m = read_open(root)
    if not m or m.get("host") == host():
        return None
    return m


def mark_open(root: Path, user: str = "") -> None:
    """Writes the marker of this dashboard (this computer, this process)."""
    m = {"host": host(), "user": user, "since": datetime.now().isoformat(timespec="seconds"), "pid": os.getpid()}
    try:
        (Path(root) / OPEN_MARKER).write_text(json.dumps(m, indent=1) + "\n", encoding="utf-8")
    except OSError:
        pass


def unmark_open(root: Path) -> None:
    """Removes the marker if it is ours (this computer and this process)."""
    m = read_open(root)
    if m and m.get("host") == host() and m.get("pid") == os.getpid():
        try:
            (Path(root) / OPEN_MARKER).unlink()
        except OSError:
            pass


def find_root(arg: str | None = None) -> Path:
    """The project root for a command: see the module docstring. Raises FileNotFoundError with the known projects."""
    if arg:
        p = Path(arg).expanduser().resolve()
        for q in (p, *p.parents):
            if (q / PROJECT_FILE).exists():
                return q
        raise FileNotFoundError(_("{file} not found in {root} or its parents").format(file=PROJECT_FILE, root=p) + known_projects_hint())
    envp = env("PROJECT")
    if envp:
        p = Path(envp).expanduser().resolve()
        if (p / PROJECT_FILE).exists():
            return p
        raise FileNotFoundError(_("OPENPNID_PROJECT / P15_PROJECT = {path}: {file} not found there").format(path=p, file=PROJECT_FILE) + known_projects_hint())
    here = Path.cwd().resolve()
    for p in (here, *here.parents):
        if (p / PROJECT_FILE).exists():
            return p
    raise FileNotFoundError(_("no {file} in {here} or its parents — run the command inside a project folder, or pass "
                              "--project <folder>, or set OPENPNID_PROJECT").format(file=PROJECT_FILE, here=here) + known_projects_hint())


def known_projects_hint() -> str:
    reg = registry()
    if not reg:
        return ""
    lines = [f"  {code:<12} {info.get('path', '')}" for code, info in sorted(reg.items())]
    return "\n" + _("Known projects:") + "\n" + "\n".join(lines)


# -------------------------------------------------------------------- registry
TEMP_MARKER = ".openpnid-temporary-copy"     # 0.17.6 (issue #53): a copy the program makes for a moment (preview of a group, verify)


def is_temporary(root) -> bool:
    """0.17.6 (issue #53): a temporary copy of a project made by the program: it never enters the registry, no safety copy is made of it."""
    try:
        return (Path(root) / TEMP_MARKER).exists()
    except OSError:
        return False


def mark_temporary(root) -> None:
    (Path(root) / TEMP_MARKER).write_text("a temporary copy made by OpenPnID: it is deleted when the work is done\n", encoding="utf-8")


def registry() -> dict:
    try:
        return _read_registry()
    except (ValueError, OSError):
        return {}


def _read_registry() -> dict:
    """The registry; ValueError when the file is there but does not read (then it is never written over)."""
    if not REGISTRY_FILE.exists():
        return {}
    data = json.loads(REGISTRY_FILE.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("projects.json is not an object")      # i18n: skip (never shown: the registry is left as it is)
    return data


class _RegistryLock:
    """0.17.6 (issue #53): one writer of the registry at a time (a dashboard and commands run together); a lock left behind is taken
    after a few seconds."""

    def __init__(self):
        self.path = REGISTRY_FILE.with_name(REGISTRY_FILE.name + ".lock")

    def __enter__(self):
        import os
        import time
        end = time.time() + 5
        self.path.parent.mkdir(parents=True, exist_ok=True)
        while True:
            try:
                os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return self
            except FileExistsError:
                try:
                    if time.time() - self.path.stat().st_mtime > 10:
                        self.path.unlink(missing_ok=True)
                        continue
                except OSError:
                    continue
                if time.time() > end:
                    raise OSError("the registry of the projects is busy")      # i18n: skip (never shown: touch_registry gives up)
                time.sleep(0.05)

    def __exit__(self, *exc):
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def _write_registry(reg: dict) -> None:
    """Through a temporary file and os.replace: a reader never sees half a file."""
    import os
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = REGISTRY_FILE.with_name(f"{REGISTRY_FILE.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(reg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, REGISTRY_FILE)


def registry_key(root: Path, code: str, reg: dict | None = None) -> str:
    """The key of a project folder in the registry (0.11.12): its code, or 'code~folder' when another folder already holds that
    code — two copies of a project (a backup, a branch) no longer overwrite each other; the dashboard URL is /p/<key>/."""
    reg = registry() if reg is None else reg
    path = str(Path(root).resolve())
    for k, info in reg.items():
        if info.get("path") == path:
            return k
    cur = reg.get(code)
    if not cur or not (Path(cur.get("path", "")) / PROJECT_FILE).exists():
        return code                                             # free, or its folder is gone: take the code
    key, i = f"{code}~{Path(root).name}", 2
    while key in reg and reg[key].get("path") != path:
        key = f"{code}~{Path(root).name}~{i}"; i += 1
    return key


def touch_registry(root: Path, config: dict) -> str | None:
    """Record / refresh the project in the registry; returns its key. Never fails: the registry is a convenience."""
    if is_temporary(root):                                      # 0.17.6 (issue #53): a copy of a moment is not a known project
        return None
    try:
        p = config.get("project", {})
        code = p.get("code") or Path(root).name
        now = datetime.now().isoformat(timespec="seconds")
        reg = _read_registry()
        key = registry_key(root, code, reg)
        cur = reg.get(key)
        if cur and cur.get("path") == str(Path(root).resolve()) and cur.get("last_opened", "")[:16] == now[:16]:
            return key                                          # refreshed less than a minute ago (dashboard: one DB per request)
        with _RegistryLock():
            reg = _read_registry()                              # again, under the lock: another process may have written meanwhile
            key = registry_key(root, code, reg)
            reg[key] = {"path": str(Path(root).resolve()), "name": p.get("name", ""), "code": code, "last_opened": now}
            _write_registry(reg)
        return key
    except (OSError, ValueError):                               # unreadable: left as it is, never replaced by an empty one
        return None


def forget(code: str) -> bool:
    with _RegistryLock():
        reg = _read_registry()
        if code not in reg:
            return False
        del reg[code]
        _write_registry(reg)
    return True


def list_projects() -> list[dict]:
    """Known projects with their current state: [{code, name, path, exists, schema, last_opened}]."""
    out = []
    for code, info in sorted(registry().items(), key=lambda kv: kv[1].get("last_opened", ""), reverse=True):
        root = Path(info.get("path", ""))
        cfg = root / PROJECT_FILE
        schema = None
        if cfg.exists():
            try:
                schema = json.loads(cfg.read_text(encoding="utf-8")).get("toolchain", {}).get("schema_version")
            except (json.JSONDecodeError, OSError):
                pass
        out.append({"code": code, "project_code": info.get("code") or code.split("~")[0], "name": info.get("name", ""), "path": str(root),
                    "exists": cfg.exists(), "schema": schema, "last_opened": info.get("last_opened", "")})
    return out


# ------------------------------------------------------------------------ user
def user_config() -> dict:
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8")) if CONFIG_FILE.exists() else {}
    except (json.JSONDecodeError, OSError):
        return {}


def current_user() -> str:
    """OPENPNID_USER / P15_USER, else config.json 'user', else the login name."""
    u = (env("USER") or "").strip() or user_config().get("user", "")
    if u:
        return u
    try:
        return getpass.getuser()
    except Exception:  # noqa: BLE001
        return "user"


def set_current_user(user: str) -> None:
    cfg = user_config()
    cfg["user"] = user
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# ----------------------------------------------------------------- new project
def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^\w]+", "_", text.lower())
    return text.strip("_") or "project"


def create_project(root: Path, code: str, name: str | None = None, client: str = "", language: str = "en") -> dict:
    """Create the standard 15P tree in `root` (created if missing). Never overwrites: returns {created, skipped}.
    Same tree as scripts/init_project.py of the script library (project_tree.json)."""
    tree = json.loads(TREE_FILE.read_text(encoding="utf-8"))
    root = Path(root).expanduser().resolve()
    if root in (Path.home().resolve(), Path("/")):
        raise ValueError(_("refusing to create a project in {root}").format(root=root))
    root.mkdir(parents=True, exist_ok=True)
    name = name or root.name
    slug = slugify(name)
    meta = {"name": name, "slug": slug, "code": code, "client": client, "date": date.today().isoformat(), "db": f"{slug}.db"}
    created, skipped = [], []
    for rel in tree.get("directories", []):
        d = root / rel
        if d.exists():
            skipped.append(rel + "/")
        else:
            d.mkdir(parents=True); created.append(rel + "/")
        keep = d / ".gitkeep"
        if tree.get("gitkeep", True) and not any(x.name != ".gitkeep" for x in d.iterdir()) and not keep.exists():
            keep.touch()
    for rel, template in tree.get("files", {}).items():
        f = root / rel
        if f.exists():
            skipped.append(rel); continue
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(template.format(**meta), encoding="utf-8"); created.append(rel)
    cfg = root / PROJECT_FILE
    if cfg.exists():
        skipped.append(PROJECT_FILE)
    else:
        data = {"project": {"name": name, "slug": slug, "code": code, "client": client, "created": meta["date"], "language": language},
                "paths": tree.get("paths", {}),
                "toolchain": {"db": meta["db"], "schema_version": None,
                              "models": {"bfd": "03_schematics/bfd/bfd_model.json", "pfd": "03_schematics/pfd/pfd_model.json",
                                         "bal": "02_calculations/balances/balance_model.json", "ctrl": "03_schematics/ctrl/ctrl_model.json",
                                         "team": "00_management/team_model.json", "piping": "03_schematics/pid/piping_model.json"}},
                "virgil": {"open": True},                 # 0.14.5: the guide opens at the first visit of the dashboard
                "drawings": {"title_block": {"base": "neutral"}}}      # 0.15.86: an empty title block, filled in the Settings
        cfg.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        created.append(PROJECT_FILE)
        touch_registry(root, data)
    return {"root": root, "created": created, "skipped": skipped}
