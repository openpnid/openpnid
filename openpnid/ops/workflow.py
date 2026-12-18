"""0.14.6 — the workflow through the operations: where every phase and step stands (for the project or one unit), and a person's
decisions on a step (a manual step ticked, a step not needed in this project). Rules in openpnid/workflow.py."""

from __future__ import annotations

from .. import workflow as wf
from ..i18n import _
from .core import OpError, op


def _engine(ws) -> wf.Workflow:
    from ..webui import cards
    files = ws.models.files
    outputs = cards.output_states(ws.db, files)
    try:
        return wf.Workflow(ws.db, ws.root, {k: mf.path for k, mf in files.items()}, outputs)
    except wf.CatalogError as e:
        raise OpError("bad_workflow", str(e)) from None


@op("workflow", "read", "The workflow of the project: its phases (setup, BFD, PFD, balance, P&ID objects, P&ID connections, lines, control, drawings "
                        "and review, lists and purchasing, 3D, management) in their order, each with its state (todo, doing, done, stale, blocked, "
                        "not_needed, unknown), % and steps; every step with how much is done of how much, examples of what is open, what blocks "
                        "it, the page of the dashboard and the operation that does it. next: the next step of the work. goal: what the project "
                        "wants to get (complete, lists, lists_rfq, study, pid_schematic — set with settings_set project.goal) and the steps it "
                        "leaves out (state out_of_scope: not proposed, not counted; started = they have data all the same). With unit: the same "
                        "for that unit (steps measured for the whole project are marked project_wide).", group="read",
    params={"unit": {"type": "string", "description": "only this unit (cell + unit, e.g. 30010)"},
            "phase": {"type": "string", "description": "only this phase (its id)"}})
def workflow(ws, p, preview):
    engine = _engine(ws)
    try:
        return {"data": engine.report(p.get("unit") or None, p.get("phase") or None)}
    except ValueError as e:
        raise OpError("refused", str(e.args[0] if e.args else e)) from None


@op("workflow_mark", "write", "A person's decision on a step of the workflow: what = done | undone (only for a manual step, ticked by hand) | "
                              "not_needed | needed (a step this project does not need, e.g. interlocks; it leaves the % and the next step) | "
                              "reviewed (a step red because the data of the phases before it changed: still valid). "
                              "Kept with who and when in 00_management/workflow_state.json. An AI asks the user first: on its own it is refused.",
    group="build",
    params={"step": {"type": "string", "description": "the id of the step (operation workflow)"},
            "what": {"type": "string", "enum": ["done", "undone", "not_needed", "needed", "reviewed"]},
            "unit": {"type": "string", "description": "only for this unit (a step measured per unit)"},
            "note": {"type": "string", "description": "why, in a few words"}},
    required=("step", "what"))
def workflow_mark(ws, p, preview):
    if ws.actor.restricted:
        raise OpError("needs_person", _("a step of the workflow is ticked or left out by a person: ask the user, then run it with their approval"))
    try:
        changes = wf.mark(ws.root, p["step"], p["what"], p.get("unit") or None, user=ws.actor.label, note=p.get("note", ""), preview=preview)
    except wf.CatalogError as e:
        raise OpError("bad_workflow", str(e)) from None
    return {"changes": changes}


@op("phase_complete", "write", "0.14.8: mark a phase of the workflow (for the project or one unit) or a document (equipment_list, motor_list, "
                               "nozzle_list, line_list, io_list, interlock_matrix, datasheets, rfq, bfd_drawing, pfd_drawing, pid, stream_list, "
                               "utility_list) as completed: a fingerprint of the data it is made of is kept; when they change it shows "
                               "'completed · changed' with what changed. what = complete | reviewed (the data changed but it is still valid: a new "
                               "fingerprint). Nothing is blocked. The answer proposes the next revision (propose_rev) to issue with settings_set. "
                               "A person decides: an AI on its own is refused.", group="build",
    params={"phase": {"type": "string", "description": "the id of a phase (operation workflow)"},
            "document": {"type": "string", "description": "the id of a document (operation workflow › documents)"},
            "what": {"type": "string", "enum": ["complete", "reviewed"]},
            "unit": {"type": "string", "description": "only for this unit"},
            "note": {"type": "string", "description": "why, in a few words"}})
def phase_complete(ws, p, preview):
    return _complete(ws, p, preview, p.get("what") or "complete")


@op("phase_reopen", "write", "0.14.8: drop the mark completed of a phase or a document (the data are not touched). A person decides: an AI on "
                             "its own is refused.", group="build",
    params={"phase": {"type": "string"}, "document": {"type": "string"}, "unit": {"type": "string"}, "note": {"type": "string"}})
def phase_reopen(ws, p, preview):
    return _complete(ws, p, preview, "reopen")


def _complete(ws, p, preview, what):
    if ws.actor.restricted:
        raise OpError("needs_person", _("a phase or a document is completed or reopened by a person: ask the user, then run it with their approval"))
    if bool(p.get("phase")) == bool(p.get("document")):
        raise OpError("refused", _("give a phase or a document (one of the two)"))
    engine = _engine(ws)
    kind, ident = ("phase", p["phase"]) if p.get("phase") else ("document", p["document"])
    try:
        res = wf.complete(engine, kind, ident, what, p.get("unit") or None, user=ws.actor.label, note=p.get("note", ""), preview=preview)
    except PermissionError as e:
        raise OpError("refused", str(e)) from None
    except ValueError as e:
        raise OpError("refused", str(e.args[0] if e.args else e)) from None
    return {"changes": res["changes"], "warnings": res["warnings"], "data": {"propose_rev": res["propose_rev"]}}
