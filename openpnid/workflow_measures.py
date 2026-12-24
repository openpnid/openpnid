"""0.14.6 — the measures of the workflow: how far each step of openpnid/workflow.json is, for the whole project and for every unit.

A measure is a function of a Ctx (the project read once) that returns a Result:
  done / total     the project as a whole (total 0: nothing to do there);
  units            {unit (cell + unit, e.g. 30010): (done, total, sample)} for the steps measured per unit;
  sample           a few references of what is still open (tags, lines, nozzles…);
  stale            the step was done but what it produced is older than the models (drawings, lists);
  known            False when it cannot be told here (e.g. the outputs were not given): the step shows no state;
  next             what the next step proposes when this one is the first open one in the order of the catalog
                   ({text, link} or {text, post}); None when it proposes nothing.
The catalog names a measure; a project reuses them, it does not write new ones (no SQL in JSON). Nothing is changed.
"""

from __future__ import annotations

import json

from dataclasses import dataclass, field
from pathlib import Path

from .i18n import _

LEVEL_OF = {"bfd": "BFD", "pfd": "PFD", "bal": "BAL", "ctrl": "CTRL", "team": "TEAM", "piping": "PIPING"}
LEVELS = ("bfd", "pfd", "bal", "ctrl", "piping", "team")


@dataclass
class Result:
    done: int = 0
    total: int = 0
    sample: list = field(default_factory=list)
    units: dict = field(default_factory=dict)
    stale: bool = False
    known: bool = True
    next: dict | None = None


class Ctx:
    """The project as the measures read it, each piece read once."""

    def __init__(self, db, root, files: dict | None = None, outputs: list | None = None):
        self.db = db
        self.root = Path(root)
        self.files = files or {}               # model key -> path
        self.outputs = outputs                 # cards.output_states(); None: not known here
        self._cache: dict = {}

    def once(self, key: str, fn):
        if key not in self._cache:
            self._cache[key] = fn()
        return self._cache[key]

    def n(self, sql: str, args=()) -> int:
        try:
            return int(self.db.scalar(sql, args) or 0)
        except Exception:                      # noqa: BLE001 — a table of a newer schema not there yet: nothing to count
            return 0

    def rows(self, sql: str, args=()) -> list:
        try:
            return self.db.rows(sql, args)
        except Exception:                      # noqa: BLE001
            return []

    @property
    def units(self) -> list[dict]:
        return self.once("units", lambda: [dict(r) for r in self.rows(
            "SELECT c.code || u.code AS unit, u.name FROM unit u JOIN cell c ON c.id = u.cell_id ORDER BY c.code, u.code")])

    @property
    def orphans(self) -> list[dict]:
        from .ops import connections as cn
        return self.once("orphans", lambda: cn.orphans(self.db))

    @property
    def issues(self) -> list[dict]:
        from .ops.read import issues
        return self.once("issues", lambda: issues(self.db))

    @property
    def review(self) -> dict:
        def run():
            from .ops.review import run_review
            try:
                return run_review(self.db, self.root)
            except Exception as e:             # noqa: BLE001 — a project file of rules that cannot be read
                return {"findings": [], "error": str(e)}
        return self.once("review", run)

    def output(self, key: str) -> dict | None:
        return next((o for o in self.outputs or [] if o["key"] == key), None)


# ------------------------------------------------------------------------------------------------------------- helpers
def _by_unit(ctx: Ctx, totals: dict, open_: dict) -> Result:
    """totals {unit: n}, open_ {unit: [refs]} -> a Result per unit and for the project."""
    units = {}
    for u in {r["unit"] for r in ctx.units} | set(totals) | set(open_):
        t = totals.get(u, 0)
        o = open_.get(u, [])
        units[u] = (max(t - len(o), 0), t, o[:6])
    done = sum(v[0] for v in units.values())
    total = sum(v[1] for v in units.values())
    sample = [s for u in sorted(open_) for s in open_[u]]
    return Result(done, total, sample[:6], units)


def _count_by_unit(ctx: Ctx, sql: str, args=()) -> dict:
    return {r[0]: int(r[1]) for r in ctx.rows(sql, args) if r[0] is not None}


def _group(rows, unit_key: str, ref) -> dict:
    out: dict = {}
    for r in rows:
        out.setdefault(r[unit_key] or "", []).append(ref(r))
    return out


def _flag(ok: bool, next_: dict | None = None, sample=None) -> Result:
    return Result(1 if ok else 0, 1, list(sample or []), next=None if ok else next_)


def _missing_text(n: int, what: str, sample: list) -> str:
    return _("{n} {what}: {sample}").format(n=n, what=what, sample=", ".join(sample[:3]) + (" …" if n > 3 else ""))


def _output(ctx: Ctx, key: str, next_none: dict | None = None, next_old: dict | None = None) -> Result:
    if ctx.outputs is None:
        return Result(known=False)
    o = ctx.output(key)
    if o is None:
        return Result(known=False)
    if o["cls"] == "none":
        return Result(0, 1, next=next_none)
    return Result(1, 1, stale=o["cls"] == "old", next=next_old if o["cls"] == "old" else None)


# ------------------------------------------------------------------------------------------------------------- setup
def project_named(ctx):
    rows = ctx.rows("SELECT * FROM project")
    name = (dict(rows[0]).get("name") if rows else "") or ""
    return _flag(bool(str(name).strip()))


def titleblock(ctx):
    from . import virgil as vg
    cfg = getattr(ctx.db, "config", {}) or {}
    tb = (cfg.get("drawings") or {}).get("title_block") or {}
    return _flag("titleblock" in vg.state(cfg).get("done", []) or any(str(v).strip() for v in tb.values() if not isinstance(v, (dict, list))))


def units_defined(ctx):
    return _flag(ctx.n("SELECT COUNT(*) FROM unit") > 0, {"text": _("No cells and units yet: define the structure of the plant"), "link": "/model/bfd"})


def cases_defined(ctx):
    return _flag(ctx.n("SELECT COUNT(*) FROM operating_case") > 0,
                 {"text": _("No operating cases: the balance and the line values need at least one"), "link": "/model/bal/cases"})


def states_defined(ctx):
    return _flag(ctx.n("SELECT COUNT(*) FROM plant_state WHERE code <> '*'") > 0)


def piping_defined(ctx):
    return _flag(ctx.n("SELECT COUNT(*) FROM pipe_class") > 0 and ctx.n("SELECT COUNT(*) FROM line_service") > 0)


def team_defined(ctx):
    return _flag(ctx.n("SELECT COUNT(*) FROM project_user") > 0)


def models_loaded(ctx):
    """Every model file loaded since its last change (everything else reads the database)."""
    changed = []
    for key in LEVELS:
        path = ctx.files.get(key)
        if path is not None and ctx.db.changed_since_load(LEVEL_OF[key], path):
            changed.append(key)
    total = sum(1 for k in LEVELS if ctx.files.get(k) is not None)
    nxt = None
    if changed:
        key = changed[0]
        name = key.upper() if key in ("bfd", "pfd") else key
        nxt = {"text": _("The {model} model changed since its last Load: load it").format(model=name), "post": f"/run/load_{key}"}
    return Result(total - len(changed), total, changed, next=nxt)


# ------------------------------------------------------------------------------------------------------------- BFD, PFD, balance
def bfd_streams(ctx):
    return _flag(ctx.n("SELECT COUNT(*) FROM stream WHERE level = 'BFD'") > 0)


def output_bfd(ctx):
    return _output(ctx, "bfd")


def equipment_exists(ctx):
    n = _count_by_unit(ctx, "SELECT c.code || u.code, COUNT(e.id) FROM unit u JOIN cell c ON c.id = u.cell_id "
                            "LEFT JOIN equipment e ON e.unit_id = u.id AND e.status = 'active' GROUP BY u.id")
    units = {r["unit"]: (1 if n.get(r["unit"]) else 0, 1, []) for r in ctx.units}
    empty = [u for u, v in units.items() if not v[0]]
    nxt = None
    if not ctx.n("SELECT COUNT(*) FROM equipment WHERE status = 'active'"):
        nxt = {"text": _("No equipment yet: add the first one to a unit in the PFD model"), "link": "/model/pfd/equipment/new"}
    return Result(len(units) - len(empty), len(units), empty[:6], units, next=nxt)


def pfd_streams(ctx):
    return _flag(ctx.n("SELECT COUNT(*) FROM stream WHERE level = 'PFD'") > 0)


def output_pfd(ctx):
    return _output(ctx, "pfd")


def stream_values(ctx):
    total = ctx.n("SELECT COUNT(*) FROM stream WHERE level = 'PFD'")
    empty = [r[0] for r in ctx.rows("SELECT s.number FROM stream s WHERE s.level = 'PFD' AND NOT EXISTS "
                                     "(SELECT 1 FROM stream_value v WHERE v.stream_id = s.id) ORDER BY s.number")]
    return Result(total - len(empty), total, empty[:6])


def utility_values(ctx):
    if not ctx.n("SELECT COUNT(*) FROM utility"):
        return Result(0, 0)
    return _flag(ctx.n("SELECT COUNT(*) FROM utility_consumption") > 0)


# ------------------------------------------------------------------------------------------------------------- P&ID objects
def items_tagged(ctx):
    rows = ctx.rows("SELECT e.id, e.name, c.code || u.code AS unit, (SELECT COUNT(*) FROM sub_equipment se WHERE se.equipment_id = e.id "
                    "AND se.status = 'active') AS n FROM equipment e JOIN unit u ON u.id = e.unit_id JOIN cell c ON c.id = u.cell_id "
                    "WHERE e.status = 'active' ORDER BY e.id")
    totals: dict = {}
    open_: dict = {}
    for r in rows:
        totals[r["unit"]] = totals.get(r["unit"], 0) + 1
        if not r["n"]:
            open_.setdefault(r["unit"], []).append(f"#{r['id']} {r['name']}")
    res = _by_unit(ctx, totals, open_)
    first = next((r for r in rows if not r["n"]), None)
    if first:
        res.next = {"text": _("Equipment #{id} {name} has no tagged items yet: add its tank, pump, valves, instruments").format(id=first["id"], name=first["name"]),
                    "link": f"/goto-sub?eq={first['id']}"}
    return res


def loops_complete(ctx):
    rows = ctx.rows("SELECT t.tag15p, c.code || u.code AS unit, "
                    "(EXISTS (SELECT 1 FROM control_loop l WHERE l.controller_id = se.id) AND EXISTS (SELECT 1 FROM control_loop l "
                    "JOIN loop_output lo ON lo.loop_id = l.id WHERE l.controller_id = se.id)) AS ok "
                    "FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id "
                    "WHERE se.class_code = 'LOOP' AND se.status = 'active' ORDER BY t.tag15p")
    totals: dict = {}
    for r in rows:
        totals[r["unit"]] = totals.get(r["unit"], 0) + 1
    return _by_unit(ctx, totals, _group([r for r in rows if not r["ok"]], "unit", lambda r: r["tag15p"]))


# ------------------------------------------------------------------------------------------------------------- P&ID connections
def _orphans(ctx, *kinds):
    return [o for o in ctx.orphans if o["kind"] in kinds]


def nozzles_on_line(ctx):
    inline = tuple(ctx.db.catalog.get("inline_classes", []))
    totals = _count_by_unit(ctx, "SELECT c.code || u.code, COUNT(*) FROM component co JOIN sub_equipment se ON se.id = co.sub_equipment_id "
                                 "JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id "
                                 "WHERE co.kind = 'nozzle' AND co.direction IN ('in', 'out') AND se.status = 'active' AND e.status = 'active' "
                                 "AND se.class_code NOT IN (%s) GROUP BY u.id" % (",".join("?" * len(inline)) or "''"), inline)
    open_rows = _orphans(ctx, "nozzle")
    res = _by_unit(ctx, totals, _group(open_rows, "unit", lambda o: o["ref"]))
    if open_rows:
        res.next = {"text": _missing_text(len(open_rows), _("nozzles without a line"), [o["ref"] for o in open_rows]), "link": "/connections"}
    return res


def inline_on_line(ctx):
    inline = tuple(ctx.db.catalog.get("inline_classes", []))
    if not inline:
        return Result(0, 0)
    totals = _count_by_unit(ctx, "SELECT c.code || u.code, COUNT(*) FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id "
                                 "JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id WHERE se.status = 'active' AND e.status = 'active' "
                                 "AND se.class_code IN (%s) GROUP BY u.id" % ",".join("?" * len(inline)), inline)
    open_rows = _orphans(ctx, "inline")
    res = _by_unit(ctx, totals, _group(open_rows, "unit", lambda o: o["ref"]))
    if open_rows:
        res.next = {"text": _missing_text(len(open_rows), _("in-line objects (valves, in-line instruments) on no line"), [o["ref"] for o in open_rows]),
                    "link": "/connections"}
    return res


def items_mounted(ctx):
    unmounted = ctx.rows("SELECT tag15p, unit_full FROM v_unmounted")
    totals = _count_by_unit(ctx, "SELECT unit_full, COUNT(*) FROM v_unmounted GROUP BY unit_full")
    for u, n in _count_by_unit(ctx, "SELECT unit_full, COUNT(*) FROM v_mounted GROUP BY unit_full").items():
        totals[u] = totals.get(u, 0) + n
    res = _by_unit(ctx, totals, _group(unmounted, "unit_full", lambda r: r["tag15p"]))
    if unmounted:
        res.next = {"text": _missing_text(len(unmounted), _("instruments and caps on nothing"), [r["tag15p"] for r in unmounted]), "link": "/view/v_unmounted"}
    return res


def signals_wired(ctx):
    totals = _count_by_unit(ctx, "SELECT c.code || u.code, COUNT(*) FROM component co JOIN sub_equipment se ON se.id = co.sub_equipment_id "
                                 "JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id "
                                 "WHERE co.kind IN ('signal', 'electrical') AND co.direction IN ('in', 'out', 'bidir') AND se.status = 'active' "
                                 "AND e.status = 'active' GROUP BY u.id")
    open_rows = _orphans(ctx, "signal", "electrical")
    res = _by_unit(ctx, totals, _group(open_rows, "unit", lambda o: o["ref"]))
    if open_rows:
        res.next = {"text": _missing_text(len(open_rows), _("signals and power not wired"), [o["ref"] for o in open_rows]), "link": "/connections"}
    return res


def battery_limits(ctx):
    total = ctx.n("SELECT COUNT(*) FROM terminal WHERE kind IN ('process', 'utility')")
    open_rows = _orphans(ctx, "terminal")
    return Result(total - len(open_rows), total, [o["ref"] for o in open_rows][:6])


# ------------------------------------------------------------------------------------------------------------- lines
def _lines(ctx) -> list:
    return ctx.once("lines", lambda: ctx.rows("SELECT line_id, number4, unit_full FROM v_line WHERE status = 'active' ORDER BY number"))


def line_data(ctx):
    lines = _lines(ctx)
    unit_of = {r["number4"]: r["unit_full"] for r in lines}
    totals: dict = {}
    for r in lines:
        totals[r["unit_full"] or ""] = totals.get(r["unit_full"] or "", 0) + 1
    missing = ctx.rows("SELECT line, missing FROM v_line_missing")
    res = _by_unit(ctx, totals, _group([dict(r) | {"unit": unit_of.get(r["line"]) or ""} for r in missing], "unit", lambda r: r["line"]))
    if missing:
        res.next = {"text": _missing_text(len(missing), _("lines without service, class, DN or design conditions"),
                                          [f"{r['line']}: {r['missing']}" for r in missing]), "link": "/view/v_line_missing"}
    return res


def line_values(ctx):
    lines = _lines(ctx)
    with_values = {r[0] for r in ctx.rows("SELECT DISTINCT line_id FROM line_value")}
    totals: dict = {}
    for r in lines:
        totals[r["unit_full"] or ""] = totals.get(r["unit_full"] or "", 0) + 1
    return _by_unit(ctx, totals, _group([r for r in lines if r["line_id"] not in with_values], "unit_full", lambda r: r["number4"]))


# ------------------------------------------------------------------------------------------------------------- control
def _needs(ctx, flag: str, missing_view: str) -> Result:
    rows = ctx.rows(f"SELECT t.tag15p, c.code || u.code AS unit FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                    f"JOIN behaviour b ON b.code = se.behaviour JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id "
                    f"JOIN cell c ON c.id = u.cell_id WHERE se.status = 'active' AND e.status = 'active' AND b.{flag} = 1 AND b.has_state = 1 "
                    f"AND EXISTS (SELECT 1 FROM equipment_state es WHERE es.equipment_id = e.id)"
                    + (" AND NOT EXISTS (SELECT 1 FROM loop_output lo WHERE lo.sub_equipment_id = se.id)" if flag == "has_setpoint" else ""))
    open_tags = {r[0] for r in ctx.rows(f"SELECT DISTINCT tag15p FROM {missing_view}")}
    totals: dict = {}
    for r in rows:
        totals[r["unit"]] = totals.get(r["unit"], 0) + 1
    return _by_unit(ctx, totals, _group([r for r in rows if r["tag15p"] in open_tags], "unit", lambda r: r["tag15p"]))


def setpoints(ctx):
    return _needs(ctx, "has_setpoint", "v_setpoint_missing")


def alarms(ctx):
    return _needs(ctx, "has_alarm", "v_alarm_missing")


def interlocks(ctx):
    return _flag(ctx.n("SELECT COUNT(*) FROM interlock") > 0)


# ------------------------------------------------------------------------------------------------------------- drawings and review
def check_clean(ctx):
    errors = [i for i in ctx.issues if i["severity"] == "error"]
    return _flag(not errors, {"text": _("The Check finds {n} error(s): correct them first").format(n=len(errors)), "link": "/status"},
                 [i["message"] for i in errors][:6])


def sheets_assigned(ctx):
    rows = ctx.rows("SELECT e.id, e.name, c.code || u.code AS unit, EXISTS (SELECT 1 FROM pid_sheet_block b WHERE b.equipment_id = e.id) AS ok "
                    "FROM equipment e JOIN unit u ON u.id = e.unit_id JOIN cell c ON c.id = u.cell_id WHERE e.status = 'active' "
                    "AND EXISTS (SELECT 1 FROM sub_equipment se WHERE se.equipment_id = e.id AND se.status = 'active')")
    totals: dict = {}
    for r in rows:
        totals[r["unit"]] = totals.get(r["unit"], 0) + 1
    return _by_unit(ctx, totals, _group([r for r in rows if not r["ok"]], "unit", lambda r: f"#{r['id']} {r['name']}"))


def output_pid(ctx):
    r = _output(ctx, "pid", {"text": _("Generate the P&ID"), "post": "/run/pid"},
                {"text": _("The P&ID is older than the models: generate it again"), "post": "/run/pid"})
    if not r.known or not r.done:
        return r
    try:                                       # 0.15.132 (GAP-08): objects left in the parking are not drawn where they belong
        parked = json.loads(ctx.db.scalar("SELECT value FROM meta WHERE key = 'pid_parked'") or "[]")
    except Exception:                          # noqa: BLE001 — no meta of the parking: nothing to count
        parked = []
    if not parked:
        return r
    total = max(ctx.n("SELECT COUNT(*) FROM sub_equipment WHERE status = 'active'"), len(parked))
    return Result(total - len(parked), total, sample=list(parked[:8]), stale=r.stale,
                  next={"text": _("{n} object(s) in the parking of the P&ID: move them where they belong in draw.io, then Generate").format(n=len(parked)),
                        "link": "/drawings"})


def review_clean(ctx):
    found = [f for f in ctx.review.get("findings", []) if f.get("severity") in ("warning", "error") and f.get("state") != "decided"]   # point 71: a person's decision closes it
    totals = _count_by_unit(ctx, "SELECT c.code || u.code, COUNT(*) FROM sub_equipment se JOIN unit u ON u.id = se.unit_id "
                                 "JOIN cell c ON c.id = u.cell_id WHERE se.status = 'active' GROUP BY u.id")
    open_: dict = {}
    for f in found:
        refs = open_.setdefault(f.get("unit") or "", [])
        if f["tag"] not in refs:
            refs.append(f["tag"])
    return _by_unit(ctx, totals, open_)


# ------------------------------------------------------------------------------------------------------------- lists and purchasing
def output_lists(ctx):
    return _output(ctx, "lists", {"text": _("Make the equipment list"), "post": "/run/equipment"})


def values_validated(ctx):
    rows = ctx.rows("SELECT t.tag15p, c.code || u.code AS unit, MAX(a.status = 'proposed') AS proposed FROM attr a "
                    "JOIN sub_equipment se ON se.id = a.owner_id JOIN v_tag t ON t.sub_equipment_id = se.id JOIN unit u ON u.id = se.unit_id "
                    "JOIN cell c ON c.id = u.cell_id WHERE a.owner_kind = 'sub_equipment' AND se.status = 'active' GROUP BY se.id ORDER BY t.tag15p")
    totals: dict = {}
    for r in rows:
        totals[r["unit"]] = totals.get(r["unit"], 0) + 1
    open_rows = [r for r in rows if r["proposed"]]
    res = _by_unit(ctx, totals, _group(open_rows, "unit", lambda r: r["tag15p"]))
    if open_rows:
        res.next = {"text": _("{n} item(s) with values proposed and not validated: confirm them").format(n=len(open_rows)), "link": "/view/v_attr"}
    return res


def _files(ctx, key: str, pattern: str) -> list:
    rel = (getattr(ctx.db, "config", {}) or {}).get("paths", {}).get(key)
    d = ctx.root / rel if rel else None
    return sorted(d.rglob(pattern)) if d and d.is_dir() else []


def datasheets(ctx):
    return _flag(bool(_files(ctx, "datasheets", "*-DS-*")) or bool(_files(ctx, "procurement", "*-DS-*")),
                 {"text": _("Make the datasheets of the items"), "post": "/run/datasheets"})        # 0.14.7: proposed as the next step


def rfq(ctx):
    return _flag(bool(_files(ctx, "procurement", "*-RFQ-*")) or bool(_files(ctx, "rfq", "*-RFQ-*")),
                 {"text": _("Make the requests for quotation (one package per group of items)"), "post": "/run/rfq"})


def output_gantt(ctx):
    return _output(ctx, "gantt")


MEASURES = {name: fn for name, fn in globals().items() if callable(fn) and not name.startswith("_")
            and getattr(fn, "__module__", "") == __name__ and name not in ("Result", "Ctx", "field", "dataclass")}
