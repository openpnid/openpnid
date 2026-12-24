"""0.14.8 — the rule that says what a person may do with the phases and documents of a project: complete them, reopen them, save
data that a phase owns. The free version (this file) is for one engineer: everything is allowed, nothing is ever blocked — a phase
or a document marked *completed* only keeps a fingerprint of its data, and turns red when they change.

A corporate version (freeze with the approvals of the RASCI matrix, gates between phases and disciplines) replaces this rule from
a package of its own, found through the entry point group `openpnid.phase_policy`. The core never imports it: without it the
program works in full, for a single user. The state file is the same for both (00_management/workflow_state.json, `completed`:
the free version writes `state: completed`; a `frozen` written by the corporate one is read here as completed, with no block).
"""

from __future__ import annotations

from pathlib import Path


class Policy:
    """The free rule: one user, no blocks."""
    name = "single user"
    blocks = False

    def can_complete(self, root: Path, kind: str, ident: str, unit: str | None, user: str) -> tuple[bool, str]:
        return True, ""

    def can_reopen(self, root: Path, kind: str, ident: str, unit: str | None, user: str) -> tuple[bool, str]:
        return True, ""

    def can_save(self, root: Path, model: str, data: dict, user: str) -> tuple[bool, str]:
        """Called before every save of a model file (dashboard and operations alike): the free rule never refuses."""
        return True, ""

    def signers(self, root: Path, kind: str, ident: str, unit: str | None) -> list[str]:
        """Who must approve before a phase or a document is frozen (corporate: the A of the RASCI). Free: nobody."""
        return []


_policy: Policy | None = None


def get() -> Policy:
    """The rule in force: the one of an installed package (entry point `openpnid.phase_policy`), else the free one."""
    global _policy
    if _policy is None:
        _policy = Policy()
        try:
            from importlib.metadata import entry_points
            for ep in entry_points(group="openpnid.phase_policy"):
                _policy = ep.load()()
                break
            else:
                from . import plugins                 # 0.15.124: or an active plugin that offers it (with the right policy)
                _policy = plugins.offered("phase_policy") or _policy
        except Exception:              # noqa: BLE001 — a broken extra package must not stop the program: the free rule
            _policy = Policy()
    return _policy
