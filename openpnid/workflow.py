"""0.14.6 — the workflow of a project, explicit: phases and steps from openpnid/workflow.json (+ 00_management/workflow.json of the
project), each step measured by openpnid/workflow_measures.py for the whole project and for every unit.

  Workflow(db, root, files, outputs).report(unit)    phases with their state and %, each with its steps (what the tab Workflow draws)
  Workflow(…).next_step()                            the next thing to do (the box on top of the tab Project, operation status)

States of a step: blocked (a step it needs is not done) · todo · doing · done · stale (done, but what it produced is older than the
models) · not_needed (a person said so for this project) · out_of_scope (0.14.7: outside the goal of the project — "started" when it
has data all the same) · unknown (cannot be told here). A phase takes the worst state of its steps.
The goal of the project (0.14.7: complete, lists, lists_rfq, study, pid_schematic — catalog › goals) is in project.json ›
project.goal; the steps it leaves out are neither measured into the % nor proposed as the next step. Their data stays.
0.14.8: a phase (for the project or one unit) or a document can be marked *completed*: its data are fingerprinted (catalog ›
data, openpnid/fingerprint.py); when they change it shows *completed · changed* with what changed — Reviewed, still valid or
Reopen; nothing is blocked (openpnid/phase_policy.py: a corporate rule may freeze). A step done keeps the fingerprint of what its
earlier phases provide (catalog › provides): when that changes the step is red, *stale* with `stale_data`, until reviewed.
What a person decides — a manual step ticked, a step not needed — is kept in 00_management/workflow_state.json (not project.json:
the dashboard rewrites that one), with who and when.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

from . import workflow_measures as wm
from .i18n import _, ct

CATALOG_FILE = Path(__file__).resolve().parent / "workflow.json"
PROJECT_FILE = Path("00_management") / "workflow.json"
STATE_FILE = Path("00_management") / "workflow_state.json"
SCOPES = ("project", "unit")
DEFAULT_GOAL = "complete"
WORST = ("stale", "doing", "todo", "blocked", "done")          # the state of a phase: the first of these its steps have


class CatalogError(ValueError):
    pass


# ------------------------------------------------------------------------------------------------------------ the catalog
def load_catalog(root: Path | None = None) -> dict:
    """The standard catalog with the project's own changes: {phases: [...], steps: [...], next: [...]} (disabled steps left out)."""
    cat = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
    phases = {p["id"]: dict(p) for p in cat["phases"]}
    steps = {s["id"]: dict(s) for s in cat["steps"]}
    order = list(cat.get("next", []))
    f = Path(root) / PROJECT_FILE if root else None
    if f and f.exists():
        try:
            own = json.loads(f.read_text(encoding="utf-8"))
        except ValueError as e:
            raise CatalogError(_("{file} is not valid JSON: {error}").format(file=PROJECT_FILE.as_posix(), error=e)) from None
        for p in own.get("phases", []) or []:
            if not p.get("id") or not p.get("title"):
                raise CatalogError(_("{file}: a phase needs an id and a title").format(file=PROJECT_FILE.as_posix()))
            phases[p["id"]] = dict(phases.get(p["id"], {}), **p, origin="project")
        for s in own.get("steps", []) or []:
            if not s.get("id") or not s.get("phase") or not s.get("title"):
                raise CatalogError(_("{file}: a step needs an id, a phase and a title").format(file=PROJECT_FILE.as_posix()))
            steps[s["id"]] = dict(s, origin="project")
        for sid in own.get("disable", []) or []:
            steps.pop(sid, None)
        if own.get("next"):
            order = list(own["next"])
    for s in steps.values():
        s.setdefault("scope", "project")
        s.setdefault("measure", "manual")
        if s["phase"] not in phases:
            raise CatalogError(_("workflow step {step}: no phase {phase}").format(step=s["id"], phase=s["phase"]))
        if s["scope"] not in SCOPES:
            raise CatalogError(_("workflow step {step}: scope must be one of {list}").format(step=s["id"], list=", ".join(SCOPES)))
        if s["measure"] != "manual" and s["measure"] not in wm.MEASURES:
            raise CatalogError(_("workflow step {step}: no measure {measure} (the measures are: manual, {list})")
                               .format(step=s["id"], measure=s["measure"], list=", ".join(sorted(wm.MEASURES))))
        s["needs"] = [n for n in s.get("needs", []) if n in steps]        # a need switched off by the project: no longer a need
    for p in phases.values():
        p["after"] = [a for a in p.get("after", []) if a in phases]
    goals = {g["id"]: dict(g) for g in cat.get("goals", [])}
    if f and f.exists():
        for g in own.get("goals", []) or []:
            if not g.get("id") or not g.get("title"):
                raise CatalogError(_("{file}: a goal needs an id and a title").format(file=PROJECT_FILE.as_posix()))
            goals[g["id"]] = dict(g, origin="project")
    for g in goals.values():
        g["out"] = [s for s in g.get("out", []) if s in steps]
    goals.setdefault(DEFAULT_GOAL, {"id": DEFAULT_GOAL, "title": "Complete project", "text": "", "out": []})
    docs = {d["id"]: dict(d) for d in cat.get("documents", [])}
    if f and f.exists():
        for d in own.get("documents", []) or []:
            if d.get("id") and d.get("title"):
                docs[d["id"]] = dict(docs.get(d["id"], {}), **d, origin="project")
    return {"phases": list(phases.values()), "steps": list(steps.values()), "next": [s for s in order if s in steps],
            "goals": list(goals.values()), "documents": [d for d in docs.values() if d.get("phase") in phases],
            "deliverables": [dict(d, steps=[s for s in d.get("steps", []) if s in steps]) for d in cat.get("deliverables", [])],
            "always": [s for s in cat.get("always", []) if s in steps]}


# ------------------------------------------------------------------------------------------------------------ the goal (0.14.7)
def goal_id(config: dict) -> str:
    """The goal of the project: project.json › project.goal (complete when not set)."""
    return str(((config or {}).get("project") or {}).get("goal") or DEFAULT_GOAL)


def deliverables_of(config: dict) -> list[str]:
    """0.14.9: the deliverables ticked for a goal of the project's own (project.json › project.deliverables)."""
    v = ((config or {}).get("project") or {}).get("deliverables") or []
    return [str(x) for x in v] if isinstance(v, list) else []


def custom_goal(cat: dict, ticked: list[str]) -> dict:
    """0.14.9: the goal made of the deliverables a person ticked — what each needs (its steps, the deliverables it requires, the
    steps those need) is inside, everything else outside. {id: custom, title, text, out, deliverables, included}."""
    dl = {d["id"]: d for d in cat.get("deliverables", [])}
    ticked = [d for d in ticked if d in dl]
    chosen, todo = set(), list(ticked)
    while todo:
        d = todo.pop()
        if d in chosen:
            continue
        chosen.add(d)
        todo += dl[d].get("requires", [])
    steps = {s["id"]: s for s in cat["steps"]}
    inside, todo = set(cat.get("always", [])), [s for d in chosen for s in dl[d]["steps"]]
    todo += list(inside)
    while todo:
        s = todo.pop()
        if s in inside and s not in cat.get("always", []):
            continue
        inside.add(s)
        todo += [n for n in steps.get(s, {}).get("needs", []) if n not in inside]
    included = [d for d in dl if d in chosen and d not in ticked]
    title = lambda d: ct("workflow", "deliv." + d, dl[d]["title"])     # noqa: E731
    return {"id": "custom", "title": "Custom", "label": ", ".join(title(d) for d in ticked) or _("nothing ticked"),
            "text": (_("also: {list}, needed by what is ticked").format(list=", ".join(title(d) for d in included)) if included else ""),
            "out": sorted(set(steps) - inside), "deliverables": ticked, "included": included}


def goal_of(cat: dict, gid: str, deliverables: list[str] | None = None) -> dict:
    """The goal `gid` of the catalog (the complete project for an id the catalog does not know); custom: from the ticks."""
    if gid == "custom":
        return custom_goal(cat, deliverables or [])
    goals = {g["id"]: g for g in cat.get("goals", [])}
    return goals.get(gid) or goals.get(DEFAULT_GOAL) or {"id": DEFAULT_GOAL, "title": "Complete project", "text": "", "out": []}


def goal_title(g: dict) -> str:
    if g["id"] == "custom":
        return _("Custom: {list}").format(list=g.get("label", ""))
    return ct("workflow", "goal." + g["id"], g["title"]) if g.get("origin") != "project" else g["title"]


def goal_text(g: dict) -> str:
    return (ct("workflow", "goaltext." + g["id"], g["text"]) if g.get("origin") != "project" else g["text"]) if g.get("text") else ""


def goals(root: Path | None = None) -> list[dict]:
    """[{id, title, text, out}] in the order of the catalog, titles in the language of the program."""
    return [dict(g, title=goal_title(g), text=goal_text(g)) for g in load_catalog(root)["goals"]] + \
        [{"id": "custom", "title": _("Custom (tick the documents)"), "text": _("what you tick, and what it needs"), "out": [], "deliverables": []}]


def out_of_goal(root: Path, config: dict | None = None) -> set:
    """The step ids outside the goal of the project (empty for the complete project) — without measuring anything."""
    root = Path(root)
    if config is None:
        try:
            config = json.loads((root / "project.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            config = {}
    try:
        cat = load_catalog(root)
    except CatalogError:
        return set()
    return set(goal_of(cat, goal_id(config), deliverables_of(config))["out"])


# ------------------------------------------------------------------------------------------------------------ what a person decided
def _key(step: str, unit: str | None) -> str:
    return f"{step}@{unit}" if unit else step


def read_state(root: Path) -> dict:
    f = Path(root) / STATE_FILE
    try:
        st = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except ValueError:
        st = {}
    for k in ("manual", "not_needed", "completed", "fp"):      # 0.14.8: completed phases / documents, fingerprints of the steps
        st.setdefault(k, {})
    st.setdefault("log", [])
    return st


def mark(root: Path, step: str, what: str, unit: str | None = None, user: str = "", note: str = "", preview: bool = False) -> list[str]:
    """A person's decision on a step: done | undone (manual steps only) | not_needed | needed. Returns the changes, in words."""
    cat = load_catalog(root)
    s = next((x for x in cat["steps"] if x["id"] == step), None)
    if s is None:
        raise ValueError(_("no workflow step {step} (operation workflow lists them)").format(step=step))
    if unit and s["scope"] != "unit":
        raise ValueError(_("workflow step {step} is measured for the whole project, not per unit").format(step=step))
    if what in ("done", "undone") and s["measure"] != "manual":
        raise ValueError(_("workflow step {step} is measured from the project: only a manual step is ticked by hand").format(step=step))
    if what not in ("done", "undone", "not_needed", "needed", "reviewed"):
        raise ValueError(_("what must be one of: done, undone, not_needed, needed, reviewed"))
    st = read_state(root)
    key = _key(step, unit)
    if what == "reviewed":                         # 0.14.8: red because the earlier phases changed — still valid: a new fingerprint
        if key not in st["fp"]:
            return [_("nothing to change")]
        if preview:
            return [_("{step}: reviewed, still valid").format(step=s["title"])]
        now = datetime.now().isoformat(timespec="seconds")
        del st["fp"][key]                          # taken again from the data of now at the next look
        st["log"].append({"at": now, "by": user, "step": step, **({"unit": unit} if unit else {}), "what": "reviewed", **({"note": note} if note else {})})
        _write_state(root, st)
        return [_("{step}: reviewed, still valid").format(step=s["title"])]
    table = st["manual"] if what in ("done", "undone") else st["not_needed"]
    on = what in ("done", "not_needed")
    where = f" ({unit})" if unit else ""
    if on == (key in table):
        return [_("nothing to change")]
    change = {"done": _("{step}{where}: marked done"), "undone": _("{step}{where}: no longer done"),
              "not_needed": _("{step}{where}: not needed in this project"), "needed": _("{step}{where}: needed again")}[what]\
        .format(step=s["title"], where=where)
    if preview:
        return [change]
    now = datetime.now().isoformat(timespec="seconds")
    if on:
        table[key] = {"by": user, "at": now, **({"note": note} if note else {})}
    else:
        table.pop(key, None)
    st["log"].append({"at": now, "by": user, "step": step, **({"unit": unit} if unit else {}), "what": what, **({"note": note} if note else {})})
    f = Path(root) / STATE_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    if f.exists():
        shutil.copy2(f, f.with_suffix(".json.bak"))
    f.write_text(json.dumps(st, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return [change]


# ------------------------------------------------------------------------------------------------------------ the engine
class Workflow:
    def __init__(self, db, root, files: dict | None = None, outputs: list | None = None, catalog: dict | None = None):
        self.root = Path(root)
        self.ctx = wm.Ctx(db, root, files, outputs)
        self.cat = catalog or load_catalog(self.root)
        self.steps = {s["id"]: s for s in self.cat["steps"]}
        self.phases = {p["id"]: p for p in self.cat["phases"]}
        self.state = read_state(self.root)
        cfg = getattr(db, "config", None)
        if cfg is None:
            try:
                cfg = json.loads((self.root / "project.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                cfg = {}
        self.goal = goal_of(self.cat, goal_id(cfg), deliverables_of(cfg))
        self.out = set(self.goal["out"])               # 0.14.7: the steps outside the goal of the project
        self.db = db
        self.docs = {d["id"]: d for d in self.cat.get("documents", [])}
        self._fp: dict = {}                            # (datasets, unit) -> fingerprints (0.14.8)
        self._dirty = False                            # fingerprints of steps to write into workflow_state.json
        self._stale_data: dict = {}                    # step key -> the datasets of earlier phases that changed
        self._results: dict = {}
        self._states: dict = {}

    # ------------------------------------------------------------------ measuring
    def result(self, sid: str) -> wm.Result:
        if sid not in self._results:
            s = self.steps[sid]
            if s["measure"] == "manual":
                self._results[sid] = None
            else:
                try:
                    self._results[sid] = wm.MEASURES[s["measure"]](self.ctx)
                except Exception:              # noqa: BLE001 — a measure that cannot run on this project (older schema): no state
                    self._results[sid] = wm.Result(known=False)
        return self._results[sid]

    def _counts(self, sid: str, unit: str | None) -> tuple[int, int, list, bool, bool]:
        """(done, total, sample, stale, known) of a step, for a unit or the project."""
        s = self.steps[sid]
        if s["measure"] == "manual":
            ticked = _key(sid, unit if s["scope"] == "unit" else None) in self.state["manual"]
            return (1 if ticked else 0), 1, [], False, True
        r = self.result(sid)
        if not r.known:
            return 0, 0, [], False, False
        if unit and s["scope"] == "unit":
            d, t, sample = r.units.get(unit, (0, 0, []))
            return d, t, list(sample), r.stale, True
        return r.done, r.total, list(r.sample), r.stale, True

    def step_state(self, sid: str, unit: str | None = None) -> str:
        key = (sid, unit)
        if key in self._states:
            return self._states[key]
        s = self.steps[sid]
        nn = self.state["not_needed"]
        if sid in nn or (unit and _key(sid, unit) in nn):
            st = "not_needed"
        elif sid in self.out:
            st = "out_of_scope"
        else:
            done, total, _s, stale, known = self._counts(sid, unit)
            if not known:
                st = "unknown"
            elif done >= total:
                st = "stale" if stale else "done"
                if st == "done" and self._data_changed(sid, unit):
                    st = "stale"                       # 0.14.8: what the earlier phases provide changed since it was done
            elif done > 0:
                st = "doing"
                self._forget_fp(sid, unit)
            else:
                st = "todo"
                self._forget_fp(sid, unit)
                self._states[key] = st                     # a cycle in the needs ends here
                blocked = [n for n in s["needs"] if self.step_state(n, unit if self.steps[n]["scope"] == "unit" else None)
                           in ("todo", "blocked")]
                if blocked:
                    st = "blocked"
        self._states[key] = st
        return st

    def step(self, sid: str, unit: str | None = None) -> dict:
        s = self.steps[sid]
        done, total, sample, _stale, _known = self._counts(sid, unit)
        state = self.step_state(sid, unit)
        blocked_by = [n for n in s["needs"] if self.step_state(n, unit if self.steps[n]["scope"] == "unit" else None)
                      in ("todo", "blocked")] if state == "blocked" else []
        decided = self.state["not_needed"].get(sid) or self.state["not_needed"].get(_key(sid, unit)) or \
            self.state["manual"].get(_key(sid, unit if s["scope"] == "unit" else None))
        started = state == "out_of_scope" and done > 0          # 0.14.7: outside the goal, but there is data
        stale_data = self._stale_data.get(_key(sid, unit if s["scope"] == "unit" else None), [])
        return {"id": sid, "phase": s["phase"], "title": ct("workflow", "step." + sid, s["title"]), "scope": s["scope"], "started": started,
                "project_wide": bool(unit) and s["scope"] == "project", "manual": s["measure"] == "manual", "state": state,
                "done": done, "total": total, "pct": _pct(done, total, state), "open": max(total - done, 0) if state not in ("not_needed", "out_of_scope") else 0,
                "sample": sample, "needs": list(s["needs"]), "blocked_by": blocked_by, "link": s.get("link", ""), "op": s.get("op", ""),
                "hint": ct("workflow", "hint." + sid, s["hint"]) if s.get("hint") else "", "map": s.get("map", True),
                **({"stale_data": [self.phase_title(p) for p in stale_data]} if stale_data else {}),
                **({"decided": decided} if decided else {})}

    # ------------------------------------------------------------------ phases and the whole
    def phase(self, pid: str, unit: str | None = None) -> dict:
        p = self.phases[pid]
        steps = [self.step(s["id"], unit) for s in self.cat["steps"] if s["phase"] == pid and s.get("map", True)]
        if p.get("available", True) is False:
            state, pct = "unavailable", None
        else:
            counted = [s for s in steps if s["state"] not in ("not_needed", "unknown", "out_of_scope")]
            if unit:                                         # a unit: its own steps decide; project-wide ones only for a phase without any
                own = [s for s in counted if not s["project_wide"]]
                counted = own or counted
            if not steps:
                state = "unknown"
            elif not counted:
                if all(s["state"] in ("not_needed", "out_of_scope") for s in steps):
                    state = "out_of_scope" if any(s["state"] == "out_of_scope" for s in steps) else "not_needed"
                else:
                    state = "unknown"
            else:
                states = {s["state"] for s in counted}
                state = next((w for w in WORST if w in states), "done")
                if state == "todo" and "done" in states:
                    state = "doing"
            pct = round(sum(s["pct"] for s in counted) / len(counted)) if counted else None
        return {"id": pid, "title": ct("workflow", "phase." + pid, p["title"]), "after": list(p.get("after", [])), "state": state, "pct": pct,
                "open": sum(s["open"] for s in steps if not s["project_wide"]), "pdp": p.get("pdp", ""), "steps": steps,
                "started": state == "out_of_scope" and any(s["started"] for s in steps), "row": p.get("row", 0),
                **({"completed": c} if (c := self.completed_info("phase", pid, unit)) else {}),
                "available": p.get("available", True) is not False}

    def report(self, unit: str | None = None, phase: str | None = None) -> dict:
        if unit and unit not in {u["unit"] for u in self.ctx.units}:
            raise ValueError(_("no unit {unit} (operation units lists them)").format(unit=unit))
        if phase and phase not in self.phases:
            raise ValueError(_("no workflow phase {phase}: {list}").format(phase=phase, list=", ".join(self.phases)))
        phases = [self.phase(pid, unit) for pid in self.phases if not phase or pid == phase]
        nxt = self.next_step()
        if nxt:
            nxt = dict(nxt, phase=self.steps[nxt["step"]]["phase"] if nxt.get("step") in self.steps else "")
        docs = self.documents(unit)
        self.save_fingerprints()
        return {"unit": unit or "", "units": self.ctx.units, "phases": phases, "next": nxt, "documents": docs,
                "goal": {"id": self.goal["id"], "title": goal_title(self.goal), "text": goal_text(self.goal), "out": sorted(self.out)}}

    # ------------------------------------------------------------------ fingerprints, completed (0.14.8)
    def phase_title(self, pid: str) -> str:
        p = self.phases.get(pid) or {"title": pid}
        return ct("workflow", "phase." + pid, p["title"])

    def fingerprint(self, datasets, unit: str | None = None) -> dict:
        key = (tuple(sorted(set(datasets))), unit or "")
        if key not in self._fp:
            from . import fingerprint as fpm
            self._fp[key] = fpm.of(self.db, key[0], unit) if self.db is not None and key[0] else {}
        return self._fp[key]

    def upstream(self, pid: str) -> dict:
        """{dataset: the earlier phase that provides it} — every phase before `pid` along the arrows (not `pid` itself)."""
        seen, todo, out = set(), list(self.phases.get(pid, {}).get("after", [])), {}
        while todo:
            a = todo.pop()
            if a in seen or a not in self.phases:
                continue
            seen.add(a)
            for d in self.phases[a].get("provides", []) or []:
                out.setdefault(d, a)
            todo += self.phases[a].get("after", [])
        return out

    NO_DATA_RED = ("drawings", "lists", "management", "model3d")       # their red comes from the products (older than the models)

    def _data_changed(self, sid: str, unit: str | None) -> bool:
        s = self.steps[sid]
        if s["phase"] in self.NO_DATA_RED or s["measure"] == "manual":
            return False
        up = self.upstream(s["phase"])
        if not up:
            return False
        u = unit if s["scope"] == "unit" else None
        key = _key(sid, u)
        now = self.fingerprint(up, u)
        before = (self.state["fp"].get(key) or {}).get("fp")
        if before is None:                             # done for the first time: what it was built on
            self.state["fp"][key] = {"fp": now, "at": datetime.now().isoformat(timespec="seconds")}
            self._dirty = True
            return False
        changed = [d for d in now if before.get(d) != now[d]]
        if changed:
            self._stale_data[key] = sorted({up[d] for d in changed}, key=lambda p: list(self.phases).index(p))
            return True
        return False

    def _forget_fp(self, sid: str, unit: str | None) -> None:
        """A step no longer done: it will take the fingerprint again when it is done."""
        key = _key(sid, unit if self.steps[sid]["scope"] == "unit" else None)
        if key in self.state["fp"]:
            del self.state["fp"][key]
            self._dirty = True

    def save_fingerprints(self) -> None:
        if self._dirty:
            _write_state(self.root, self.state)
            self._dirty = False

    def data_of(self, kind: str, ident: str) -> list:
        if kind == "phase":
            return list(self.phases[ident].get("data", []) or [])
        return list(self.docs[ident].get("data", []) or [])

    def completed_info(self, kind: str, ident: str, unit: str | None = None) -> dict | None:
        """{by, at, note, state, changed: [datasets]} of a phase / document marked completed, None when it is not."""
        info = self.state["completed"].get(_ckey(kind, ident, unit))
        if not info:
            return None
        now = self.fingerprint(self.data_of(kind, ident), unit)
        changed = [d for d in now if (info.get("fp") or {}).get(d) != now[d]]
        return {"by": info.get("by", ""), "at": info.get("at", ""), "note": info.get("note", ""), "rev": info.get("rev", ""),
                "state": info.get("state", "completed"), "changed": changed}

    def documents(self, unit: str | None = None) -> list[dict]:
        out = []
        for d in self.docs.values():
            title = ct("workflow", "doc." + d["id"], d["title"]) if d.get("origin") != "project" else d["title"]
            out.append({"id": d["id"], "title": title, "phase": d["phase"], "data": list(d.get("data", [])),
                        "outside": all(s["id"] in self.out for s in self.cat["steps"] if s["phase"] == d["phase"]),
                        **({"completed": c} if (c := self.completed_info("document", d["id"], unit)) else {})})
        return out

    def next_step(self) -> dict | None:
        """The first step of the order of the catalog that proposes something: {text, link | post, step}. At the end: the review."""
        try:
            return self._next_step()
        finally:
            self.save_fingerprints()

    def _next_step(self) -> dict | None:
        nn = self.state["not_needed"]
        for sid in self.cat["next"]:
            if sid in nn or sid in self.out:             # 0.14.7: nor a step outside the goal of the project
                continue
            s = self.steps[sid]
            if s["measure"] == "manual":
                if sid not in self.state["manual"]:
                    return {"text": ct("workflow", "step." + sid, s["title"]), "link": s.get("link") or "/status", "step": sid}
                continue
            r = self.result(sid)
            if r is not None and r.known and r.next:
                return dict(r.next, step=sid)
        return {"text": _("Everything is in place. Read the review of the P&ID in the tab Status, then issue the documents."), "link": "/status", "step": ""}


def _ckey(kind: str, ident: str, unit: str | None) -> str:
    return f"{kind}:{ident}" + (f"@{unit}" if unit else "")


def _write_state(root: Path, st: dict) -> None:
    f = Path(root) / STATE_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    if f.exists():
        shutil.copy2(f, f.with_suffix(".json.bak"))
    f.write_text(json.dumps(st, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def complete(engine: "Workflow", kind: str, ident: str, what: str, unit: str | None = None, user: str = "", note: str = "",
             preview: bool = False) -> dict:
    """0.14.8: mark a phase or a document completed (what = complete), take a new fingerprint of a completed one whose data
    changed (reviewed: still valid), or drop the mark (reopen). Nothing is ever blocked by the free rule; the warnings say what is
    not finished. Returns {changes: [...], warnings: [...], propose_rev: next revision or ''}."""
    from . import phase_policy
    if kind not in ("phase", "document"):
        raise ValueError(_("kind must be phase or document"))
    if kind == "phase" and ident not in engine.phases:
        raise ValueError(_("no workflow phase {phase}: {list}").format(phase=ident, list=", ".join(engine.phases)))
    if kind == "document" and ident not in engine.docs:
        raise ValueError(_("no document {doc}: {list}").format(doc=ident, list=", ".join(engine.docs)))
    if what not in ("complete", "reviewed", "reopen"):
        raise ValueError(_("what must be one of: complete, reviewed, reopen"))
    if unit and unit not in {u["unit"] for u in engine.ctx.units}:
        raise ValueError(_("no unit {unit} (operation units lists them)").format(unit=unit))
    pol = phase_policy.get()
    ok, why = (pol.can_reopen if what == "reopen" else pol.can_complete)(engine.root, kind, ident, unit, user)
    if not ok:
        raise PermissionError(why)
    title = engine.phase_title(ident) if kind == "phase" else (ct("workflow", "doc." + ident, engine.docs[ident]["title"]))
    where = f" ({unit})" if unit else ""
    key = _ckey(kind, ident, unit)
    st = engine.state
    warnings, propose = [], ""
    if what == "reopen":
        if key not in st["completed"]:
            return {"changes": [_("nothing to change")], "warnings": [], "propose_rev": ""}
        change = _("{what}{where}: reopened").format(what=title, where=where)
    elif what == "reviewed":
        if key not in st["completed"]:
            raise ValueError(_("{what}{where} is not marked completed").format(what=title, where=where))
        change = _("{what}{where}: reviewed, still valid").format(what=title, where=where)
    else:
        change = _("{what}{where}: completed").format(what=title, where=where)
        if kind == "phase":
            ph = engine.phase(ident, unit)
            if ph["pct"] is not None and ph["pct"] < 100:
                warnings.append(_("{phase} is at {pct} %: marked completed all the same").format(phase=title, pct=ph["pct"]))
            for a in engine.phases[ident].get("after", []):
                if _ckey("phase", a, unit) not in st["completed"] and _ckey("phase", a, None) not in st["completed"]:
                    warnings.append(_("the phase before, {phase}, is not marked completed").format(phase=engine.phase_title(a)))
        rev = str(((getattr(engine.db, "config", None) or {}).get("project") or {}).get("revision") or "0")
        propose = next_revision(rev)
    if preview:
        return {"changes": [change], "warnings": warnings, "propose_rev": propose}
    now = datetime.now().isoformat(timespec="seconds")
    if what == "reopen":
        st["completed"].pop(key, None)
    else:
        rec = dict(st["completed"].get(key) or {})
        rec.update({"state": rec.get("state", "completed"), "fp": engine.fingerprint(engine.data_of(kind, ident), unit)})
        if what == "complete":
            rec.update({"by": user, "at": now, "state": "completed", **({"note": note} if note else {})})
            rec["rev"] = str(((getattr(engine.db, "config", None) or {}).get("project") or {}).get("revision") or "0")
        else:
            rec.update({"reviewed_by": user, "reviewed_at": now})
        st["completed"][key] = rec
    st["log"].append({"at": now, "by": user, kind: ident, **({"unit": unit} if unit else {}), "what": what, **({"note": note} if note else {})})
    _write_state(engine.root, st)
    return {"changes": [change], "warnings": warnings, "propose_rev": propose}


def next_revision(rev: str) -> str:
    """The revision after `rev`: 0 → 1, 3 → 4, A → B, Z → AA, B2 → B3; '' when it cannot be told."""
    rev = (rev or "0").strip()
    if rev.isdigit():
        return str(int(rev) + 1)
    if rev.isalpha() and rev.isupper():
        return rev[:-1] + chr(ord(rev[-1]) + 1) if rev[-1] != "Z" else rev + "A"
    import re as _re
    m = _re.match(r"^(.*?)(\d+)$", rev)
    return f"{m[1]}{int(m[2]) + 1}" if m else ""


def phases_out_of_goal(root: Path, config: dict | None = None) -> set:
    """0.14.8: the phases whose steps are all outside the goal of the project (a warning of the Check only in those is not shown)."""
    out = out_of_goal(root, config)
    if not out:
        return set()
    try:
        cat = load_catalog(Path(root))
    except CatalogError:
        return set()
    by_phase: dict = {}
    for s in cat["steps"]:
        by_phase.setdefault(s["phase"], []).append(s["id"])
    return {p for p, steps in by_phase.items() if steps and all(s in out for s in steps)}


def goal_impact(engine: "Workflow", new_goal: str, deliverables: list[str] | None = None) -> list[dict]:
    """0.14.7: what a change of goal leaves outside — the steps that come out of the goal and already have data:
    [{step, title, done, total}]. Their data stays; it is no longer measured nor checked (the dashboard asks to confirm)."""
    new_out = set(goal_of(engine.cat, new_goal, deliverables)["out"]) - engine.out
    out = []
    for s in engine.cat["steps"]:
        if s["id"] not in new_out or s["measure"] == "manual":
            continue
        done, total, _sample, _stale, known = engine._counts(s["id"], None)
        if known and done > 0:
            out.append({"step": s["id"], "title": ct("workflow", "step." + s["id"], s["title"]), "done": done, "total": total})
    return out


def _pct(done: int, total: int, state: str) -> int:
    if state in ("done", "stale"):
        return 100
    return round(100 * done / total) if total else 0
