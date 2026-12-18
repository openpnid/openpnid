"""Optional login of the dashboard (0.12.0) — for a dashboard shared on a NAS or a small server.

Off by default: `openpnid web` on 127.0.0.1 works as before (the user is chosen in the header). With `openpnid web --auth`:

* every page asks for a login (user code + password); the users are the codes of the team models (00_management/
  team_model.json) and their passwords live in the user's config folder, auth.json (PBKDF2-SHA256, salted), set with
  `openpnid passwd CODE` (`--admin` for who may open / create / forget projects, `--delete` to remove);
* the user of the session is the logged one (the header shows it, it cannot be switched);
* a project is **read-only** for a user without an R or A row in its RASCI (team model) — unless the project has no
  team yet; POSTs are refused with 403. The project chooser's actions (open a folder, new project, forget) need an admin.

Sessions are kept in memory: restarting the server logs everybody out. 0.15.98: removing a user's password, or setting it
again (`openpnid passwd`, also from another terminal), ends every session of that user at the next request. Use it on a trusted network or behind a reverse
proxy with HTTPS: the password crosses the network as typed in the form.
"""

import hashlib
import hmac
import json
import os
import secrets
import threading
import time

from ..i18n import _
from ..project import CONFIG_DIR

AUTH_FILE = CONFIG_DIR / "auth.json"
COOKIE = "opn_auth"
ITER = 200_000
_sessions: dict[str, tuple[str, float, float]] = {}  # token -> (user, last seen, logged in at)
_lock = threading.Lock()
IDLE = 12 * 3600                                    # a session unused for 12 h expires


def _load() -> dict:
    try:
        return json.loads(AUTH_FILE.read_text(encoding="utf-8")) if AUTH_FILE.exists() else {"users": {}}
    except (OSError, ValueError):
        return {"users": {}}


def _save(data: dict) -> None:
    AUTH_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = AUTH_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)                         # no effect on Windows: the folder is the user's own
    except OSError:
        pass
    tmp.replace(AUTH_FILE)


def _hash(password: str, salt: bytes, iterations: int = ITER) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations).hex()


def set_password(user: str, password: str, admin: bool | None = None) -> None:
    if len(password) < 8:
        raise ValueError(_("password: at least 8 characters"))
    data = _load()
    salt = secrets.token_bytes(16)
    old = data["users"].get(user, {})
    data["users"][user] = {"salt": salt.hex(), "hash": _hash(password, salt), "iter": ITER,
                           "admin": bool(old.get("admin")) if admin is None else bool(admin),
                           "since": time.time()}       # 0.15.98: sessions opened before this moment are no longer valid
    _save(data)
    drop_sessions(user)


def delete_user(user: str) -> bool:
    data = _load()
    if user not in data["users"]:
        return False
    del data["users"][user]
    _save(data)
    drop_sessions(user)
    return True


def drop_sessions(user: str) -> None:
    """0.15.98: every session of the user ends (this process; other processes see it through who())."""
    with _lock:
        for tok in [t for t, rec in _sessions.items() if rec[0] == user]:
            _sessions.pop(tok, None)


def users() -> dict:
    return {k: {"admin": bool(v.get("admin"))} for k, v in _load()["users"].items()}


def check(user: str, password: str) -> bool:
    rec = _load()["users"].get(user)
    if not rec:
        _hash(password, b"0" * 16, ITER)              # 0.15.98: the same time for an unknown user (as many iterations)
        return False
    return hmac.compare_digest(rec["hash"], _hash(password, bytes.fromhex(rec["salt"]), int(rec.get("iter", ITER))))


def is_admin(user: str) -> bool:
    return bool(_load()["users"].get(user, {}).get("admin"))


def login(user: str) -> str:
    token = secrets.token_hex(32)
    now = time.time()
    with _lock:
        _sessions[token] = (user, now, now)
    return token


def logout(token: str) -> None:
    with _lock:
        _sessions.pop(token, None)


def who(token: str) -> str | None:
    """The user of a session, or None. 0.15.98: a session of a user whose password was removed, or set again after the
    login (auth.json, also written by `openpnid passwd` in another process), is no longer valid."""
    if not token:
        return None
    with _lock:
        rec = _sessions.get(token)
    if not rec:
        return None
    urec = _load()["users"].get(rec[0])
    with _lock:
        if time.time() - rec[1] > IDLE or not urec or rec[2] < float(urec.get("since") or 0):
            _sessions.pop(token, None)
            return None
        _sessions[token] = (rec[0], time.time(), rec[2])
        return rec[0]


def can_write(db, user: str) -> bool:
    """R or A of any deliverable in the project's RASCI, or a project without a team yet."""
    try:
        if not db.scalar("SELECT name FROM sqlite_master WHERE name = 'rasci'"):
            return True
        if not db.scalar("SELECT COUNT(*) FROM project_user"):
            return True
        return bool(db.scalar("SELECT 1 FROM rasci WHERE user_code = ? AND role IN ('R', 'A') LIMIT 1", (user,)))
    except Exception:  # noqa: BLE001
        return False
