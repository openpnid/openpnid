"""0.14.5 — Virgil, the guide of the dashboard.

  * the setup of a project, step by step (it opens by itself after a new project; the button Virgil opens it again): goal (0.14.7:
    what the project wants to get — complete preselected), project,
    title block and sheets, cells and units, operating cases, plant states, pipe classes and line services, team. Each step can
    be skipped and taken again; each saves through the operations (settings_set, units_add, cases_add, states_add, piping_setup,
    users_add), so the same rules hold as everywhere else;
  * then, on top of the tab Project, the next step of the work (from the state of the project: openpnid/status.py) with the
    page where it is done. It can be hidden.
Its own state is in project.json › virgil: {open: the setup opens at the next visit of the dashboard, done: [steps], hide_next}.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from .i18n import _, N_

STEPS = (("goal", N_("Goal")), ("project", N_("Project")), ("titleblock", N_("Title block and sheets")), ("done", N_("Done")))
# 0.15.2: only the setup of the project. The pieces of the process (cells and units, operating cases, plant states, pipe classes
# and services) and the team are built on their own pages; the next step and the tab Workflow lead there. The operations
# units_add, cases_add, states_add, piping_setup, users_add stay (command line, AI).
PAGES = (("units", N_("Cells and units"), "/model/bfd"), ("cases", N_("Operating cases"), "/model/bal/cases"),
         ("states", N_("Plant states"), "/model/ctrl/states"), ("piping", N_("Pipe classes and line services"), "/model/piping"),
         ("team", N_("Team"), "/model/team/users"))
STEP_IDS = [s for s, _t in STEPS]


def state(config: dict) -> dict:
    v = config.get("virgil")
    return dict(v) if isinstance(v, dict) else {}


def set_state(root: Path, **changes) -> dict:
    """Merges `changes` into project.json › virgil (done: a step to add to the list)."""
    path = Path(root) / "project.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    st = state(cfg)
    for k, v in changes.items():
        if k == "done":
            st["done"] = sorted(set(st.get("done", [])) | {v}, key=lambda s: STEP_IDS.index(s) if s in STEP_IDS else 99)
        else:
            st[k] = v
    if st != state(cfg):
        cfg["virgil"] = st
        shutil.copy2(path, path.with_suffix(".json.bak"))
        path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return st


def next_of(step: str) -> str:
    i = STEP_IDS.index(step) if step in STEP_IDS else 0
    return STEP_IDS[min(i + 1, len(STEP_IDS) - 1)]


def prev_of(step: str) -> str:
    i = STEP_IDS.index(step) if step in STEP_IDS else 0
    return STEP_IDS[max(i - 1, 0)]


# --------------------------------------------------------------------------------------------------------------- next step
def next_step(db, root: Path, files: dict, outputs: list | None = None) -> dict | None:
    """The next thing to do in the project, in the order of the work: {text, link | post (action of a button), step}. None: nothing.
    0.14.6: the order and the measures are those of the workflow (openpnid/workflow.json › next, openpnid/workflow_measures.py)."""
    from .workflow import CatalogError, Workflow
    try:
        return Workflow(db, root, files, outputs).next_step()
    except CatalogError as e:                          # the project's own workflow.json is broken: say so where the next step goes
        return {"text": str(e), "link": "/status", "step": ""}
