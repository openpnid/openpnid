"""0.16.59 (LISTA 92) — report a problem without copy and paste.

Whoever uses a project — the engineer in the dashboard, an AI through the operation `issue_report`, a script with `openpnid issue` —
writes what happens and what they expected; the program adds what it knows, visible before anything is sent: the version, the
system, the page and the object, the last Check. It always becomes a row of ISSUES.md in the project folder. Then, only after a yes:

- by default a link to the form of a new issue of the public repository, filled in, opened in the browser (no token, nothing sent by
  the program; the text can be changed there before pressing Submit);
- with the setting of this computer `issue_repo` (owner/name) and the GitHub command line `gh` signed in, the dashboard sends it
  directly to that repository and writes the number back in ISSUES.md.

What goes to GitHub carries no project code, project name or tag unless the person ticks it: those can be a client's data.
"""

from __future__ import annotations

import platform
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

from . import __version__
from .i18n import _

PUBLIC_REPO = "openpnid/openpnid"
AREAS = ("dashboard", "model", "check", "P&ID", "lists", "AI", "install", "other")
HEADER = "| Date | Area (editor/DB/lists/3D/...) | Description | Status |"


def context(root, page: str = "", obj: str = "", last: str = "") -> dict:
    """What the program knows, shown before anything is sent: version, Python, system, page, object, last Check, last command."""
    out = {"version": __version__, "python": platform.python_version(), "system": f"{platform.system()} {platform.release()}".strip(),
           "page": page or "", "object": obj or "", "last_command": last or "", "last_check": ""}
    try:
        from .db import ProjectDB
        from .ops.read import stored_issues
        db = ProjectDB(Path(root))
        try:
            rep = stored_issues(db)
            if rep is not None:
                found = rep.get("issues") or []
                errors = sum(1 for i in found if i.get("severity") == "error")
                out["last_check"] = _("{at}: {e} error(s), {w} warning(s)").format(at=rep.get("at", ""), e=errors, w=len(found) - errors)
        finally:
            db.con.close()
    except Exception:                       # noqa: BLE001 — a project without a database: what is known is enough
        pass
    return out


def _cell(text: str) -> str:
    return " ".join(str(text or "").replace("|", "/").split())


def _file(root) -> Path:
    return Path(root) / "ISSUES.md"


def rows(root) -> list[dict]:
    """The rows of the table of ISSUES.md: [{n, date, area, description, status}] (n counts from 1)."""
    f = _file(root)
    if not f.exists():
        return []
    out = []
    for line in f.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else []
        if len(cells) < 4 or cells[0] in ("Date", "") or set(cells[0]) <= {"-"}:
            continue
        out.append({"n": len(out) + 1, "date": cells[0], "area": cells[1], "description": cells[2], "status": cells[3]})
    return out


def similar(root, text: str) -> dict | None:
    """An open row of ISSUES.md that says the same (the first words alike): reported already."""
    key = lambda s: " ".join(re.findall(r"[a-z0-9]+", s.lower())[:8])      # noqa: E731
    k = key(text)
    for r in rows(root):
        if k and key(r["description"]).startswith(k[:40]) and not r["status"].lower().startswith(("fixed", "closed")):
            return r
    return None


def append(root, area: str, text: str, expected: str, ctx: dict, by: str) -> dict:
    """A row in ISSUES.md (created when missing): the description with what was expected and the data of the program."""
    f = _file(root)
    if not f.exists():
        f.write_text("# ISSUES — P&ID toolchain\n\n" + HEADER + "\n|---|---|---|---|\n", encoding="utf-8")
    body = _cell(text) + (f" — expected: {_cell(expected)}" if expected else "") + \
        f" [v{ctx.get('version')}, {ctx.get('system')}" + (f", page {ctx['page']}" if ctx.get("page") else "") + \
        (f", object {ctx['object']}" if ctx.get("object") else "") + (f", by {by}" if by else "") + "]"
    row = f"| {date.today().isoformat()} | {_cell(area or 'other')} | {body} | open |"
    lines = f.read_text(encoding="utf-8").splitlines()
    while lines and lines[-1].strip() in ("", "| | | | |"):
        lines.pop()
    lines.append(row)
    f.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return rows(root)[-1]


def mark(root, n: int, status: str) -> None:
    """The status of row n of ISSUES.md (reported #12, fixed in 0.16.60…)."""
    f = _file(root)
    lines, k = f.read_text(encoding="utf-8").splitlines(), 0
    for i, line in enumerate(lines):
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else []
        if len(cells) < 4 or cells[0] in ("Date", "") or set(cells[0]) <= {"-"}:
            continue
        k += 1
        if k == n:
            cells[3] = _cell(status)
            lines[i] = "| " + " | ".join(cells) + " |"
    f.write_text("\n".join(lines) + "\n", encoding="utf-8")


def github_text(text: str, expected: str, ctx: dict, with_object: bool = False) -> tuple[str, str]:
    """(title, body) for GitHub: what happens, what was expected, the data of the program — no project data unless asked."""
    title = _cell(text)[:90]
    body = [f"**What happens**\n\n{text.strip()}\n"]
    if expected:
        body.append(f"**What I expected**\n\n{expected.strip()}\n")
    data = [f"- OpenPnID {ctx.get('version')}", f"- Python {ctx.get('python')}, {ctx.get('system')}"]
    if ctx.get("page"):
        data.append(f"- page: {re.sub(r'/p/[^/]+', '', ctx['page'])}")
    if with_object and ctx.get("object"):
        data.append(f"- object: {ctx['object']}")
    if ctx.get("last_check"):
        data.append(f"- last Check: {ctx['last_check']}")
    body.append("**Program**\n\n" + "\n".join(data) + "\n")
    body.append("_Reported with Report a problem of OpenPnID._")
    return title, "\n".join(body)


def github_url(title: str, body: str, repo: str = PUBLIC_REPO) -> str:
    return f"https://github.com/{repo}/issues/new?" + urlencode({"title": title, "body": body})


def gh_ready(repo: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo or "")) and shutil.which("gh") is not None


def send(repo: str, title: str, body: str) -> dict:
    """Sends the issue with the GitHub command line (signed in on this computer): {number, url}. Raises ValueError with the reason."""
    if not gh_ready(repo):
        raise ValueError(_("sending needs the setting issue_repo (owner/name) and the GitHub command line gh signed in"))
    r = subprocess.run(["gh", "api", f"repos/{repo}/issues", "-f", f"title={title}", "-f", f"body={body}", "--jq", ".number,.html_url"],
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    if r.returncode != 0:
        raise ValueError(_("GitHub refused it: {error}").format(error=(r.stderr or r.stdout).strip()[:300]))
    parts = r.stdout.split()
    return {"number": int(parts[0]) if parts and parts[0].isdigit() else None, "url": parts[1] if len(parts) > 1 else ""}


def report(root, text: str, expected: str = "", area: str = "", page: str = "", obj: str = "", last: str = "", by: str = "") -> dict:
    """The row in ISSUES.md (or the open row that says the same) and the link for GitHub: {row, duplicate, context, title, body, url}."""
    text = str(text or "").strip()
    if not text:
        raise ValueError(_("write what happens"))
    ctx = context(root, page, obj, last)
    dup = similar(root, text)
    row = dup or append(root, area, text, expected, ctx, by)
    title, body = github_text(text, expected, ctx)
    return {"row": row, "duplicate": bool(dup), "context": ctx, "title": title, "body": body, "url": github_url(title, body)}


def system_line() -> str:
    return f"Python {sys.version.split()[0]} · {platform.system()}"
