"""Project history with git (0.11.8): `openpnid snapshot "message"` commits the project folder.

The model files are the master and the database is rebuilt from them, so the history of a project is the history
of its files: git gives undo, diff and "who changed what" for free, next to audit.jsonl.
0.12.6: the repository is NOT in the project folder but in the user data folder of each computer (project.history_dir),
used with --git-dir / --work-tree: a sync tool copying a .git folder between two computers corrupts it. The ignore rules are in
the repository (info/exclude), so nothing is written into the project folder. A .git of an older version found in the project
folder is moved there at the first use (when it is sound; a broken one is set aside and a new history starts).
Nothing is pushed anywhere.
"""

import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from .i18n import _

GITIGNORE = """# OpenPnID: the database is rebuilt from the model files, the .bak is the previous version of a file
*.db
*.db-wal
*.db-shm
*.db-journal
*.bak
__pycache__/
.~lock.*#
.openpnid_open.json
_history/
"""


def git_dir(root: Path) -> Path:
    from . import project as prj
    try:
        cfg = json.loads((Path(root) / "project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cfg = {}
    return prj.history_dir(root, cfg)


class GitMissing(ValueError):
    """git is not on this computer: snapshots cannot be taken (everything else works)."""


def _raw(args: list, cwd: Path) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    except FileNotFoundError:
        raise GitMissing(_("git is not installed (snapshots need it; everything else works without)")) from None


def adopt_old(root: Path) -> str | None:
    """0.12.6: a .git in the project folder (snapshots of 0.11.8 – 0.12.5) goes to the history folder of this computer. A sound one
    becomes the history; a broken one (an empty object left by the synchronisation) is set aside next to it and a new history
    starts. Returns a message, or None when there was nothing to do."""
    root = Path(root)
    old, gd = root / ".git", git_dir(root)
    if not old.is_dir():
        return None
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    gd.parent.mkdir(parents=True, exist_ok=True)
    if gd.exists():                                  # this computer has its history already: the folder copy is set aside
        aside = gd.with_name(gd.stem + f".from-project-folder-{stamp}.git")
        shutil.move(str(old), str(aside))
        return _("the .git of the project folder was set aside in {path} (this computer has its own history)").format(path=aside)
    sound = _raw(["--git-dir", str(old), "rev-parse", "--verify", "HEAD"], root).returncode == 0 and \
        _raw(["--git-dir", str(old), "fsck", "--connectivity-only", "--no-dangling"], root).returncode == 0
    if sound:
        shutil.move(str(old), str(gd))
        _raw(["--git-dir", str(gd), "config", "--unset", "core.worktree"], root)
        return _("snapshot history moved out of the project folder to {path}").format(path=gd)
    aside = gd.with_name(gd.stem + f".broken-{stamp}.git")
    shutil.move(str(old), str(aside))
    return _("the .git of the project folder was damaged (set aside in {path}): a new history starts").format(path=aside)


def _git(root: Path, *args, check: bool = True) -> subprocess.CompletedProcess:
    gd = git_dir(root)
    try:
        r = subprocess.run(["git", "--git-dir", str(gd), "--work-tree", str(Path(root).resolve()), *args], cwd=root,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    except FileNotFoundError:
        raise GitMissing(_("git is not installed (snapshots need it; everything else works without)")) from None
    if check and r.returncode != 0:
        raise ValueError(_("git {args} failed: {error}").format(args=" ".join(args), error=(r.stderr or r.stdout).strip()))
    return r


def has_history(root: Path) -> bool:
    adopt_old(root)
    return git_dir(root).is_dir()


def author(db, user: str | None) -> tuple[str, str]:
    """Name and e-mail for the commit: the team user (team_model.json) when the current user is one, else the code."""
    user = (user or "").strip() or "user"
    if db is not None:
        try:
            r = db.rows("SELECT name, email FROM project_user WHERE code = ?", (user,))
        except Exception:  # noqa: BLE001  (a database without the team tables)
            r = []
        if r:
            return r[0]["name"] or user, r[0]["email"] or f"{user}@openpnid"
    return user, f"{user}@openpnid"


def snapshot(root: Path, message: str | None, db=None, user: str | None = None) -> dict:
    """Commit the project folder. Returns {'init': bool, 'hash': str | None, 'message': str, 'files': n, 'nothing': bool}."""
    root = Path(root)
    out = {"init": False, "hash": None, "message": "", "files": 0, "nothing": False, "moved": adopt_old(root)}
    gd = git_dir(root)
    if not gd.is_dir():
        gd.parent.mkdir(parents=True, exist_ok=True)
        _raw(["init", "-q", "--bare", str(gd)], root)
        _raw(["--git-dir", str(gd), "config", "core.bare", "false"], root)
        out["init"] = True
    exclude = gd / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    if not exclude.exists() or ".openpnid_open.json" not in exclude.read_text(encoding="utf-8"):
        exclude.write_text(GITIGNORE, encoding="utf-8")       # the ignore rules live in the repository, not in the project folder
    _git(root, "add", "-A")
    staged = [ln for ln in _git(root, "diff", "--cached", "--name-only").stdout.splitlines() if ln.strip()]
    if not staged:
        out["nothing"] = True
        return out
    msg = (message or "").strip() or _("snapshot {when}").format(when=datetime.now().strftime("%Y-%m-%d %H:%M"))
    name, email = author(db, user)
    _git(root, "-c", f"user.name={name}", "-c", f"user.email={email}", "commit", "-q", "-m", msg)
    out.update(hash=_git(root, "rev-parse", "--short", "HEAD").stdout.strip(), message=msg, files=len(staged))
    return out


def log(root: Path, n: int = 10) -> list[dict]:
    """The last n snapshots: [{hash, when, author, message}], newest first; [] without a history."""
    root = Path(root)
    if not has_history(root):
        return []
    r = _git(root, "log", f"-{n}", "--date=format:%Y-%m-%d %H:%M", "--pretty=format:%h%x1f%ad%x1f%an%x1f%s", check=False)
    rows = []
    for ln in r.stdout.splitlines():
        parts = ln.split("\x1f")
        if len(parts) == 4:
            rows.append(dict(zip(("hash", "when", "author", "message"), parts)))
    return rows


def changed(root: Path) -> list[str]:
    """Files changed since the last snapshot (git status --porcelain); [] without a history."""
    root = Path(root)
    if not has_history(root):
        return []
    r = _git(root, "status", "--porcelain", check=False)
    return [ln[3:] for ln in r.stdout.splitlines() if ln.strip()]


def diff_stat(root: Path, ref: str = "HEAD") -> str:
    """What changed since a snapshot, as `git diff --stat` text."""
    root = Path(root)
    if not has_history(root):
        return ""
    return _git(root, "diff", "--stat", ref, check=False).stdout.strip()


def restore(root: Path, ref: str, files: list[str]) -> list[str]:
    """Bring files back as they were in a snapshot (git checkout <ref> -- <file>); the working copy changes, nothing is
    committed: take a snapshot after, and Load the model files you restored. Returns the files restored."""
    root = Path(root)
    if not has_history(root):
        raise ValueError(_("No snapshots yet"))
    rel = []
    for f in files:
        p = Path(f)
        p = p.resolve().relative_to(root.resolve()) if p.is_absolute() else p
        rel.append(p.as_posix())                    # 0.12.7: git wants '/' (a Windows path 03_schematics\pfd\… is not in the snapshot)
    r = _git(root, "cat-file", "-t", ref, check=False)
    if r.returncode != 0:
        raise ValueError(_("'{ref}' is not a snapshot (openpnid snapshot --log lists them)").format(ref=ref))
    for f in rel:
        if _git(root, "cat-file", "-e", f"{ref}:{f}", check=False).returncode != 0:
            raise ValueError(_("{file} is not in snapshot {ref}").format(file=f, ref=ref))
    _git(root, "checkout", ref, "--", *rel)
    return rel


def auto_enabled(config: dict) -> bool:
    """project.json › toolchain.auto_snapshot (0.11.9): a snapshot before every Load, when something changed."""
    return bool((config.get("toolchain") or {}).get("auto_snapshot", False))


def set_auto(root: Path, on: bool) -> None:
    import json
    path = Path(root) / "project.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    cfg.setdefault("toolchain", {})["auto_snapshot"] = bool(on)
    path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def before_load(root: Path, config: dict, level: str, db=None, user: str | None = None) -> dict | None:
    """The automatic snapshot before a Load: only when enabled; the first one creates the history."""
    if not auto_enabled(config):
        return None
    try:
        return snapshot(root, _("before load {level}").format(level=level), db, user)
    except GitMissing:                       # 0.14.1: a project that travels to a computer without git still loads
        return {"nothing": True, "skipped": _("no snapshot before this Load: git is not installed on this computer (the automatic snapshot is on in project.json)")}
