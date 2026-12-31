"""0.16.44 (point 96 of the list, Update all): everything again from the model files, in one go — the Load of every model in the order of
the chain, then every drawing, then every list and the datasheets, and a Check at the end. The same steps for the button of the
dashboard (a background job), the command `openpnid update-all` and the operation `update_all`.

  * A Load that fails stops everything: nothing is drawn from a model that did not load. A Load that skips records goes on (the
    drawings and lists are made without them; the end says so), as the other buttons do.
  * The BFD or the PFD of a new project has no entry `diagrams` yet: its command writes it (diagrams.py). A drawing with nothing to draw
    is named at the end and not counted as done.
  * A drawing or a list that fails does not stop the others: it is named at the end.
  * Not included: the RFQ packages (one per group of items to buy: on their own button) and the export of the views (Export views).
  * Every list is made again, not only those older than their models (that is Regenerate the red ones), each as its own button
    makes it.
"""

from __future__ import annotations

from .diagrams import NOTHING_DRAWN
from .i18n import _

LOAD_ORDER = ("bfd", "pfd", "bal", "ctrl", "team", "piping")        # the chain (ops/core.py)
DRAWINGS = ("bfd", "pfd", "pid", "interlocks")
LISTS = ("equipment", "datasheets", "motors", "io", "nozzles", "tieins", "safety", "ce", "streams", "utilities", "lines")
NOT_IN_LISTS = ("rfq", "export")                                     # 0.17.4 (issue #57): on their own buttons, said at the end
JOB_TIMEOUT = 3600                                                   # seconds for the whole job: a large plant takes a while


def _forms() -> dict:
    import json
    from .webui.models import FORMS_FILE
    return json.loads(FORMS_FILE.read_text(encoding="utf-8"))


def model_paths(db) -> dict:
    """{model key: its file, relative to the project folder} — read from project.json, the files are not opened (one that is not valid
    JSON fails at its own Load, with its message)."""
    cfg = db.config.get("toolchain", {}).get("models", {})
    return {k: cfg.get(k, v) for k, v in db.DEFAULT_MODELS.items()}


def steps(db) -> list[tuple[str, list[str]]]:
    """[(label, command)] in order: the Loads of the models whose file exists, the drawings, the lists (actions of forms.json)."""
    acts = {a["id"]: a for a in _forms()["actions"]}
    paths = model_paths(db)
    out = [(acts[f"load_{k}"]["label"], acts[f"load_{k}"]["cmd"]) for k in LOAD_ORDER
           if f"load_{k}" in acts and k in paths and (db.root / paths[k]).exists()]
    out += [(acts[a]["label"], acts[a]["cmd"]) for a in DRAWINGS + LISTS if a in acts
            and not (a == "ce" and "interlocks" in acts)]          # the drawing of the interlocks writes the workbook too
    return out


def check_step() -> tuple[str, list[str]]:
    a = next(a for a in _forms()["actions"] if a["id"] == "check")
    return a["label"], a["cmd"]


def is_load(cmd: list[str]) -> bool:
    return bool(cmd) and cmd[0] == "load"


def summary(results: list[tuple[str, list[str], int]]) -> list[str]:
    """The lines at the end: what was loaded and written, what failed, what was skipped."""
    ok = [lb for lb, _c, rc in results if rc == 0]
    partial = [lb for lb, _c, rc in results if rc == 2]
    empty = [lb for lb, _c, rc in results if rc == NOTHING_DRAWN]
    failed = [lb for lb, _c, rc in results if rc not in (0, 2, NOTHING_DRAWN)]
    out = [_("Update all: {ok} of {n} steps done").format(ok=len(ok) + len(partial), n=len(results))]
    if partial:
        out.append(_("with records skipped (see above): {list}").format(list=", ".join(partial)))
    if empty:
        out.append(_("nothing to draw: {list}").format(list=", ".join(empty)))
    if failed:
        out.append(_("failed: {list}").format(list=", ".join(failed)))
    return out


def run(db, say=print) -> tuple[int, list[tuple[str, list[str], int]]]:
    """Runs the steps one after the other, each a command of the program (as the buttons run them), then the Check; say(line) gets the
    output. Returns (exit code: 0, 2 = records skipped, 1 = something failed; the results [(label, command, code)])."""
    from .webui import actions
    paths = model_paths(db)
    check = check_step()
    results, failed, partial = [], False, False
    for label, cmd in steps(db) + [check]:
        say(f"== {label}")
        code, text, _secs = actions.run(db, cmd, paths)
        for line in (text or "").splitlines():
            say(line)
        results.append((label, cmd, code))
        if code == 2:
            partial = True
        elif code not in (0, NOTHING_DRAWN):
            if is_load(cmd):
                say(_("{step} failed: nothing more is written").format(step=label))
                failed = True
                break
            if cmd != check[1]:
                failed = True
        say("")
    for line in summary(results):
        say(line)
    return (1 if failed else 2 if partial else 0), results


def stale_lists(db, every: bool = False) -> list[tuple[str, list[str]]]:
    """0.16.62 (#38): [(label, command)] of the lists older than their models (every=True: all the lists of Update all), the same choice
    as Regenerate the red ones of the tile Lists."""
    from .webui import cards
    from .webui.models import Models
    acts = {a["id"]: a for a in _forms()["actions"]}
    if every:
        ids = [a for a in LISTS if a in acts]
    else:
        states = cards.list_states(db, Models(db).files)
        ids = [a for a in LISTS if a in acts and states.get(a, ("", ""))[0] == "old"]
    return [(acts[a]["label"], acts[a]["cmd"]) for a in ids]


def run_lists(db, every: bool = False, say=print) -> tuple[int, list[tuple[str, list[str], int]]]:
    """0.16.62 (#38): the lists older than their models (every: all), one after the other, as their buttons make them. No Load, no
    drawing. Returns (0, or 1 when a list failed; [(label, command, code)])."""
    from .webui import actions
    paths = model_paths(db)
    todo = stale_lists(db, every)
    if not todo:
        say(_("All the lists are up to date."))
        return 0, []
    results = []
    for label, cmd in todo:
        say(f"== {label}")
        code, text, _secs = actions.run(db, cmd, paths)
        for line in (text or "").splitlines():
            say(line)
        results.append((label, cmd, code))
    failed = [lb for lb, _c, rc in results if rc not in (0, 2)]
    say(_("Lists: {n} written").format(n=len(results) - len(failed)) + ("; " + _("failed: {list}").format(list=", ".join(failed)) if failed else ""))
    acts = {a["id"]: a for a in _forms()["actions"]}
    say(_("Not included (their own buttons): {list}").format(list=", ".join(acts[a]["label"] for a in NOT_IN_LISTS if a in acts)))
    return (1 if failed else 0), results
