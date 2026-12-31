"""0.15.127 (point 83 of the list): updates for the users — asked, never automatic.

What happens, and when
    At every start of the dashboard it asks *Check for updates? Yes / No* (one line, under it: tired of answering? Settings › This
    computer). Nothing runs by itself: no check in the background, no daily check. The choice of this computer is in the user's
    config.json › update_check:
        ask        (default) the question at every start of the dashboard; closed without an answer = no, for this time
        at_start   check once at the start of the dashboard, without asking
        never      no question and no check; the button Check for updates (Settings › This computer) still works, on request
    A check reads ONE public address, the latest release of OpenPnID on GitHub (RELEASES_API). It sends nothing of the projects: the
    request carries only the name and version of the program (User-Agent), as any download does.

Update — always on request
    A new version found → the strip *Version X is out: what's new · Update*. Update:
        a clone of the repository (the folder of the program has .git)   git pull --ff-only (git checks what it downloads)
        an unpacked archive (the folder has pyproject.toml, no .git)     the release archive (an asset .zip of the release),
                                                                         checked against its SHA-256 (the digest GitHub publishes
                                                                         for the asset, or a SHA256SUMS asset), unpacked, its
                                                                         version checked, then copied over the folder
    then a reinstallation in the same environment (sys.executable -m pip install -e FOLDER) when pyproject.toml changed, and a restart
    of the dashboard. The version of before is kept to go back (Back to X): the commit for a clone, a copy of the folder for an
    archive (<user data>/updates/previous-<version>/). An installation that is not run from a folder of the program (`pip install .`
    copies the package into the environment) is not updated here: the page says what to do (`pip install -e .` makes it updatable).

The projects
    Before the database of a project is upgraded to a newer schema (the automatic migration at the first opening with the new
    program), a safety copy of the database, of project.json and of the model files goes to <user data>/backups/<code>/<date>_schema_<old>/
    (ProjectDB.create → backup_before_upgrade). Nothing there is deleted by the program.

Everything that talks to the network goes through `fetch_json` / `fetch_bytes` (replaceable: the tests use a GitHub of their own) and
every command through `run` (replaceable too).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile
from datetime import datetime
from pathlib import Path

from . import __version__
from .i18n import _

CHOICES = ("ask", "at_start", "never")
DEFAULT_CHOICE = "ask"
RELEASES_API = os.environ.get("OPENPNID_UPDATE_URL") or "https://api.github.com/repos/openpnid/openpnid/releases/latest"
RELEASES_PAGE = "https://github.com/openpnid/openpnid/releases"
TIMEOUT = 8
RESTART_EXIT_CODE = 3            # start-windows.bat starts the dashboard again when it stops with this code
PKG_DIR = Path(__file__).resolve().parent


class UpdateError(Exception):
    """A check or an update that cannot be done: the message is a sentence for a person."""


# ------------------------------------------------------------------------------------------------------------ the choice
def choice(cfg: dict | None = None) -> str:
    """ask | at_start | never — config.json › update_check of this computer (ask when not set or unknown)."""
    from . import project as prj
    cfg = prj.user_config() if cfg is None else cfg
    v = str(cfg.get("update_check") or DEFAULT_CHOICE)
    return v if v in CHOICES else DEFAULT_CHOICE


def set_choice(value: str) -> None:
    from . import project as prj
    value = str(value or "").strip()
    if value not in CHOICES:
        raise ValueError(_("update check '{v}': one of {list}").format(v=value, list=", ".join(CHOICES)))
    cfg = prj.user_config()
    if value == DEFAULT_CHOICE:
        cfg.pop("update_check", None)
    else:
        cfg["update_check"] = value
    prj.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    prj.CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def choice_label(value: str) -> str:
    return {"ask": _("ask at every start"), "at_start": _("check at start without asking"), "never": _("never check")}.get(value, value)


# ------------------------------------------------------------------------------------------------------------ versions
def version_key(v: str) -> tuple:
    """'v0.15.127' -> (0, 15, 127); a part that is not a number counts 0 (0.16.0rc1 -> (0, 16, 0))."""
    v = str(v or "").strip().lstrip("vV")
    out = []
    for part in v.split("."):
        m = re.match(r"\d+", part)
        out.append(int(m[0]) if m else 0)
    while len(out) > 1 and out[-1] == 0:
        out.pop()
    return tuple(out)


def is_newer(latest: str, current: str = __version__) -> bool:
    return bool(latest) and version_key(latest) > version_key(current)


# ------------------------------------------------------------------------------------------------------------ the network
def _user_agent() -> str:
    return f"OpenPnID/{__version__} (update check)"


def fetch_json(url: str) -> dict:
    """GET a JSON document. Raises UpdateError with a sentence for a person."""
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": _user_agent()})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:          # noqa: S310 — a fixed https address
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError(_("no release of OpenPnID is published yet")) from None
        raise UpdateError(_("the release page answered {code}").format(code=e.code)) from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise UpdateError(_("the release page cannot be reached ({reason}): no internet, or a proxy that refuses it").format(
            reason=getattr(e, "reason", None) or e)) from None


def fetch_bytes(url: str) -> bytes:
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, headers={"Accept": "application/octet-stream", "User-Agent": _user_agent()})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:               # noqa: S310
            return r.read()
    except (urllib.error.URLError, OSError) as e:
        raise UpdateError(_("the download failed ({reason})").format(reason=getattr(e, "reason", None) or e)) from None


# ------------------------------------------------------------------------------------------------------------ the check
def check(fetch=None, current: str = __version__) -> dict:
    """Reads the latest release. {current, latest, newer, url, notes, published, zip (the asset, or None), sums (SHA256SUMS asset or
    None)}. Raises UpdateError."""
    data = (fetch or fetch_json)(RELEASES_API)
    if not isinstance(data, dict) or not data.get("tag_name"):
        raise UpdateError(_("the release page does not say which version is the latest"))
    latest = str(data["tag_name"]).lstrip("vV")
    assets = [a for a in data.get("assets") or [] if isinstance(a, dict)]
    zips = [a for a in assets if str(a.get("name", "")).lower().endswith(".zip")]
    zipa = next((a for a in zips if latest in str(a.get("name", ""))), zips[0] if zips else None)
    sums = next((a for a in assets if str(a.get("name", "")).upper() in ("SHA256SUMS", "SHA256SUMS.TXT")), None)
    return {"current": current, "latest": latest, "newer": is_newer(latest, current), "url": data.get("html_url") or RELEASES_PAGE,
            "notes": str(data.get("body") or "").strip(), "published": str(data.get("published_at") or "")[:10],
            "zip": zipa, "sums": sums}


class State:
    """What the dashboard knows about the updates since it started (one per process): asking (the question is shown), answer (yes |
    no | None), result (of the last check), error, checking, done (an update applied: the version it went to), restart (asked)."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.asking = False
        self.answer = None
        self.result = None
        self.error = ""
        self.checking = False
        self.done = None
        self.said = False            # the result of an answer Yes (up to date, or the error) shown once
        self.updated_from = None     # 0.15.128 (point 51): the version this computer ran before (config.json › seen_version)
        self.updated_seen = False
        self.lock = threading.Lock()

    def run_check(self, fetch=None) -> None:
        with self.lock:
            self.checking = True
            self.said = False
        try:
            r = check(fetch)
            self.result, self.error = r, ""
        except UpdateError as e:
            self.result, self.error = None, str(e)
        finally:
            self.checking = False

    def start(self, cfg: dict | None = None, fetch=None, background: bool = True) -> None:
        """At the start of the dashboard: the question (ask), one check (at_start), or nothing (never)."""
        self.reset()
        self.updated_from = note_version_seen(cfg)
        c = choice(cfg)
        if c == "ask":
            self.asking = True
        elif c == "at_start":
            self.answer = "yes"
            if background:
                threading.Thread(target=self.run_check, args=(fetch,), daemon=True).start()
            else:
                self.run_check(fetch)


STATE = State()


def note_version_seen(cfg: dict | None = None) -> str | None:
    """0.15.128 (point 51): the version this computer ran the last time (config.json › seen_version), when it is older than this one —
    the dashboard then says *OpenPnID was updated from X to Y: what is new*. The version of now is written; None the first time and
    when nothing changed. `cfg` given (the tests): read from it, nothing written."""
    from . import project as prj
    write = cfg is None
    cfg = prj.user_config() if cfg is None else cfg
    seen = str(cfg.get("seen_version") or "")
    if seen == __version__:
        return None
    if write:
        try:
            cfg["seen_version"] = __version__
            prj.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            prj.CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        except OSError:
            pass
    return seen if seen and version_key(seen) < version_key(__version__) else None


# ------------------------------------------------------------------------------------------------------------ the installation
def program_folder() -> Path:
    """The folder of the program: the one that holds the package openpnid (and pyproject.toml when it is a clone or an archive)."""
    return PKG_DIR.parent


def install_kind(folder: Path | None = None) -> str:
    """clone (a git repository), folder (an unpacked archive: pyproject.toml next to the package) or package (installed by pip into the
    environment: not updated here)."""
    folder = Path(folder or program_folder())
    if (folder / ".git").exists():
        return "clone"
    if (folder / "pyproject.toml").is_file() and (folder / "openpnid" / "__init__.py").is_file():
        return "folder"
    return "package"


def updates_dir() -> Path:
    from . import project as prj
    return prj.DATA_DIR / "updates"


STATE_FILE_NAME = "previous.json"


def previous(base: Path | None = None) -> dict | None:
    """The version kept to go back: {version, kind, commit | copy, folder, when} or None."""
    f = (base or updates_dir()) / STATE_FILE_NAME
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("version") else None
    except (OSError, ValueError):
        return None


def _save_previous(rec: dict, base: Path | None = None) -> None:
    d = base or updates_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / STATE_FILE_NAME).write_text(json.dumps(rec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def run(cmd: list, cwd: Path | None = None) -> tuple[int, str]:
    """A command, its exit code and output (stdout and stderr)."""
    try:
        p = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def _version_in(folder: Path) -> str:
    m = re.search(r"__version__\s*=\s*[\"']([^\"']+)", (Path(folder) / "openpnid" / "__init__.py").read_text(encoding="utf-8"))
    return m[1] if m else ""


def _reinstall(folder: Path, runner) -> tuple[bool, str]:
    code, out = runner([sys.executable, "-m", "pip", "install", "--quiet", "-e", str(folder)], None)
    return code == 0, out


def _digest_of(release: dict, fetch_b) -> str:
    """The SHA-256 the release publishes for its archive: the asset's digest, else its line in SHA256SUMS. '' when none."""
    zipa = release.get("zip") or {}
    dg = str(zipa.get("digest") or "")
    if dg.lower().startswith("sha256:"):
        return dg.split(":", 1)[1].strip().lower()
    sums = release.get("sums")
    if sums and sums.get("browser_download_url"):
        text = fetch_b(sums["browser_download_url"]).decode("utf-8", "replace")
        for line in text.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[-1].lstrip("*") == zipa.get("name"):
                return parts[0].lower()
    return ""


SKIP_COPY = shutil.ignore_patterns(".git", "__pycache__", "*.egg-info", ".venv", "venv", "*.pyc")


def _copy_over(src: Path, dst: Path) -> None:
    """The tree src copied over dst: every top-level folder of src replaces the one of dst (its old files are in the copy kept to go
    back), every file is overwritten; what dst has and src has not is left alone."""
    for item in sorted(src.iterdir()):
        if item.name in (".git", "__pycache__") or item.name.endswith(".egg-info"):
            continue
        target = dst / item.name
        if item.is_dir():
            if target.is_dir():
                shutil.rmtree(target)
            shutil.copytree(item, target, ignore=SKIP_COPY)
        else:
            shutil.copy2(item, target)


def apply(release: dict, folder: Path | None = None, runner=None, fetch_b=None, base: Path | None = None) -> dict:
    """Updates the program to `release` (a result of check()). Returns {ok, version, previous, message, output}. Raises UpdateError
    when nothing was changed."""
    folder = Path(folder or program_folder())
    runner = runner or run
    fetch_b = fetch_b or fetch_bytes
    base = base or updates_dir()
    kind = install_kind(folder)
    old = _version_in(folder) if kind != "package" else __version__
    when = datetime.now().isoformat(timespec="seconds")
    if kind == "package":
        raise UpdateError(_("OpenPnID is installed here as a package, not run from a folder of the program: update the folder it was installed "
                            "from (git pull, or the new archive from {url}) and run  pip install .  there again — or install it with  pip install -e .  "
                            "and Update works from then on").format(url=release.get("url") or RELEASES_PAGE))
    if kind == "clone":
        code, head = runner(["git", "rev-parse", "HEAD"], folder)
        if code:
            raise UpdateError(_("git does not answer in {folder}: {output}").format(folder=folder, output=head.strip()))
        head = head.strip()
        code, out = runner(["git", "pull", "--ff-only"], folder)
        if code:
            raise UpdateError(_("git pull refused the update (local changes, or another branch): {output}").format(output=out.strip()[-400:]))
        new = _version_in(folder)
        rc, _o = runner(["git", "diff", "--quiet", head, "HEAD", "--", "pyproject.toml"], folder)
        output = out
        if rc:                                            # the installation itself changed: reinstall in this environment
            ok, out2 = _reinstall(folder, runner)
            output += "\n" + out2
            if not ok:
                output += "\n" + _("warn: the reinstallation failed: run  {cmd}  in the folder of the program").format(cmd="pip install -e .")
        _save_previous({"version": old, "kind": "clone", "commit": head, "folder": str(folder), "when": when, "to": new}, base)
        msg = _("Updated from {old} to {new} (git pull).").format(old=old, new=new)
        return {"ok": True, "version": new, "previous": old, "message": msg, "output": output}
    # an unpacked archive
    zipa = release.get("zip")
    if not zipa or not zipa.get("browser_download_url"):
        raise UpdateError(_("the release {v} has no archive to download (.zip): download it by hand from {url}").format(
            v=release.get("latest", "?"), url=release.get("url") or RELEASES_PAGE))
    want = _digest_of(release, fetch_b)
    if not want:
        raise UpdateError(_("the release {v} publishes no checksum (SHA-256) of its archive: nothing was changed — download it by hand from {url}").format(
            v=release.get("latest", "?"), url=release.get("url") or RELEASES_PAGE))
    data = fetch_b(zipa["browser_download_url"])
    got = hashlib.sha256(data).hexdigest()
    if got != want:
        raise UpdateError(_("the archive downloaded does not match its checksum (SHA-256 {got}, the release says {want}): nothing was changed").format(
            got=got[:12], want=want[:12]))
    base.mkdir(parents=True, exist_ok=True)
    archive = base / Path(str(zipa.get("name") or "openpnid.zip")).name
    archive.write_bytes(data)
    with tempfile.TemporaryDirectory(prefix="openpnid-update-") as tmp:
        try:
            with zipfile.ZipFile(archive) as zf:
                for n in zf.namelist():                    # no path outside the folder
                    if n.startswith("/") or ".." in Path(n).parts:
                        raise UpdateError(_("the archive holds a path outside its folder ({name}): nothing was changed").format(name=n))
                zf.extractall(tmp)
        except zipfile.BadZipFile:
            raise UpdateError(_("the archive downloaded is not a valid .zip: nothing was changed")) from None
        roots = [p.parent.parent for p in Path(tmp).rglob("openpnid/__init__.py") if (p.parent.parent / "pyproject.toml").is_file()]
        if not roots:
            raise UpdateError(_("the archive is not a folder of OpenPnID (no pyproject.toml with the package openpnid): nothing was changed"))
        src = min(roots, key=lambda p: len(p.parts))
        new = _version_in(src)
        if version_key(new) != version_key(release.get("latest", new)):
            raise UpdateError(_("the archive holds version {found}, the release says {want}: nothing was changed").format(found=new, want=release.get("latest")))
        keep = base / f"previous-{old}"
        n = 2
        while keep.exists():
            keep = base / f"previous-{old}-{n}"
            n += 1
        shutil.copytree(folder, keep, ignore=SKIP_COPY)      # the version of before, to go back
        same_install = (src / "pyproject.toml").read_bytes() == (folder / "pyproject.toml").read_bytes()
        _copy_over(src, folder)
    output = ""
    if not same_install:
        ok, output = _reinstall(folder, runner)
        if not ok:
            output += "\n" + _("warn: the reinstallation failed: run  {cmd}  in the folder of the program").format(cmd="pip install -e .")
    _save_previous({"version": old, "kind": "folder", "copy": str(keep), "folder": str(folder), "when": when, "to": new}, base)
    msg = _("Updated from {old} to {new} (archive checked, SHA-256 {sha}); the version of before is kept in {keep}.").format(
        old=old, new=new, sha=got[:12], keep=keep)
    return {"ok": True, "version": new, "previous": old, "message": msg, "output": output}


def go_back(folder: Path | None = None, runner=None, base: Path | None = None) -> dict:
    """Back to the version kept by the last update. Returns {ok, version, message}. Raises UpdateError."""
    folder = Path(folder or program_folder())
    runner = runner or run
    base = base or updates_dir()
    prev = previous(base)
    if not prev:
        raise UpdateError(_("no version of before is kept on this computer"))
    now = _version_in(folder) if install_kind(folder) != "package" else __version__
    if prev.get("kind") == "clone":
        code, out = runner(["git", "reset", "--keep", str(prev["commit"])], folder)
        if code:
            raise UpdateError(_("git refused to go back to {v}: {output}").format(v=prev["version"], output=out.strip()[-400:]))
    else:
        copy = Path(str(prev.get("copy") or ""))
        if not (copy / "openpnid" / "__init__.py").is_file():
            raise UpdateError(_("the copy of version {v} is no longer there ({folder})").format(v=prev["version"], folder=copy))
        _copy_over(copy, folder)
    _ok, out = _reinstall(folder, runner)
    back = _version_in(folder)
    (base / STATE_FILE_NAME).unlink(missing_ok=True)          # one step back; the archive and the copy stay in the folder
    msg = _("Back from {now} to {old}.").format(now=now, old=back)
    return {"ok": True, "version": back, "message": msg, "output": out}


def restart_process(exit_code: int = RESTART_EXIT_CODE) -> None:
    """Start the dashboard again with the program now on disk: started by start-windows.bat (OPENPNID_LAUNCHER=bat) it stops with
    RESTART_EXIT_CODE and the .bat starts it again; otherwise the process replaces itself with the same command."""
    if os.environ.get("OPENPNID_LAUNCHER") == "bat":
        os._exit(exit_code)
    args = [sys.executable, "-m", "openpnid", *sys.argv[1:]]
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except (OSError, ValueError):
        pass
    env = dict(os.environ)                       # the folder of the program first: `-m openpnid` finds the program now on disk
    env["PYTHONPATH"] = os.pathsep.join(x for x in (str(program_folder()), env.get("PYTHONPATH", "")) if x)
    os.execve(sys.executable, args, env)


# ------------------------------------------------------------------------------------------------------------ the projects
def backup_before_upgrade(db, old_version: str) -> Path | None:
    """A safety copy of a project before its database is upgraded from `old_version`: the database (SQLite backup, consistent),
    project.json and the model files, in <user data>/backups/<code>/<date>_schema_<old>/. Returns the folder, or None when there is
    nothing to copy. Never raises: a copy that fails is said, the upgrade goes on (it runs in one transaction anyway)."""
    import sqlite3
    from . import project as prj
    if prj.is_temporary(db.root):                                # 0.17.6 (issue #53): a copy of a moment needs no safety copy
        return None
    try:
        code = re.sub(r"[^A-Za-z0-9._-]+", "_", str((db.config.get("project") or {}).get("code") or db.root.name))
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = prj.DATA_DIR / "backups" / code / f"{stamp}_schema_{re.sub(r'[^0-9.]', '', str(old_version)) or 'old'}"
        n = 2
        while dest.exists():
            dest = dest.with_name(dest.name.split("~")[0] + f"~{n}")
            n += 1
        dest.mkdir(parents=True)
        target = sqlite3.connect(str(dest / Path(db.path).name))
        try:
            db.con.backup(target)
        finally:
            target.close()
        files = [db.root / "project.json"] + [db.model_path(k) for k in db.DEFAULT_MODELS]
        for f in files:
            if f.is_file():
                rel = f.relative_to(db.root) if f.is_relative_to(db.root) else Path(f.name)
                (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dest / rel)
        return dest
    except Exception as e:  # noqa: BLE001 — the upgrade itself must not stop for the copy
        print(_("warn: the safety copy before the upgrade failed: {error}").format(error=e), file=sys.stderr)
        return None
