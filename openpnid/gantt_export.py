"""GanttExport — Project Delivery Process Gantt for ProjectLibre (Microsoft Project XML, MSPDI).

Reads the PDP template (phases, deliverables with completion targets per phase, dependencies)
and the durations (working days) from openpnid/pdp/; a project can override the durations
with 00_management/gantt/pdp_durations.json. Writes an .xml that ProjectLibre opens with
File > Open (file type "Microsoft Project XML"); save it as .pod from there. Never edit the XML
by hand: regenerate it.

Structure: phase (summary) > category (summary) > deliverable (task, where the template gives
a target for that phase) + a gate milestone closing each phase.
Links (finish-to-start): gate of a phase -> every deliverable of the next phase (stage-gate:
nothing of phase n+1 starts before gate n); deliverable -> same deliverable in the next phase;
template dependencies inside a phase (e.g. PFD -> P&ID); every deliverable -> gate of its phase.
Dates are computed here (8 h/day, Monday-Friday) so the file opens with a consistent schedule;
ProjectLibre recomputes them anyway from the links.
"""

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

from .db import ProjectDB
from .i18n import _, ct, doc_lang, for_lang

PDP_DIR = Path(__file__).resolve().parent / "pdp"


def _add_workdays(d: date, days: int) -> date:
    """d + days working days (Mon-Fri); days=0 -> d itself (moved to a working day)."""
    while d.weekday() >= 5:
        d += timedelta(days=1)
    while days > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            days -= 1
    return d


class GanttExport:
    def __init__(self, db: ProjectDB, start: date | None = None, template: dict | None = None, durations: dict | None = None):
        self.db = db
        self.t = template or json.loads((PDP_DIR / "pdp_template.json").read_text(encoding="utf-8"))
        override = db.root / "00_management" / "gantt" / "pdp_durations.json"
        self.d = durations or json.loads((override if override.exists() else PDP_DIR / "pdp_durations.json").read_text(encoding="utf-8"))
        p = db.rows("SELECT * FROM project")[0]
        self.name = f"{p['code']} — {p['name']}"
        self.lang = doc_lang(db.config)              # document language: task names, notes, titles
        cfg_start = db.config.get("project", {}).get("start")
        self.start = start or (date.fromisoformat(cfg_start) if cfg_start else date.today())
        self.tasks: list[dict] = []
        # RASCI (0.10): the Responsible users of a deliverable become ProjectLibre resources assigned to its tasks
        self.users = {r["code"]: dict(r) for r in db.rows("SELECT code, name, initials, email FROM project_user WHERE active = 1 ORDER BY sort, code")} \
            if db.scalar("SELECT name FROM sqlite_master WHERE name = 'project_user'") else {}
        self.responsible: dict[str, list[str]] = {}
        for r in (db.rows("SELECT deliverable, user_code FROM rasci WHERE role = 'R' ORDER BY user_code") if self.users else []):
            if r["user_code"] in self.users:
                self.responsible.setdefault(r["deliverable"], []).append(r["user_code"])

    # --------------------------------------------------------------- model
    def _days(self, did: str, phase: str) -> int:
        bd = self.d.get("by_deliverable", {}).get(did, {})
        return int(bd.get(phase, self.d.get("by_phase", {}).get(phase, self.d.get("default", 5))))

    def _add(self, name, level, outline, *, days=1, summary=False, milestone=False, preds=(), notes=""):
        uid = len(self.tasks) + 1
        self.tasks.append({"uid": uid, "name": name, "level": level, "outline": outline,
                           "days": 0 if milestone else days, "summary": summary, "milestone": milestone,
                           "preds": list(dict.fromkeys(preds)), "notes": notes, "children": []})
        return uid

    def build(self):
        t, lang = self.t, self.lang
        _d = for_lang(lang)
        ids = [x["id"] for x in t["phases"]]
        by_phase_deliv: dict[tuple[str, str], int] = {}
        prev_gate = None
        pi = 0
        for ph in t["phases"]:
            p = ph["id"]
            deliverables = [d for d in t["deliverables"] if p in d.get("targets", {})]
            if not deliverables:
                continue                                 # phases without targets yet (0, 4, 5)
            pi += 1
            phase_title = ct("pdp", f"phase.{p}", ph["title"], lang)
            puid = self._add(_d("Phase {id} – {title}").format(id=p, title=phase_title), 1, f"{pi}", summary=True)
            ci = 0
            for cat in t["categories"]:
                ds = [d for d in deliverables if d["category"] == cat]
                if not ds:
                    continue
                ci += 1
                cuid = self._add(ct("pdp", f"category.{cat}", cat, lang), 2, f"{pi}.{ci}", summary=True)
                self.tasks[puid - 1]["children"].append(cuid)
                for di, d in enumerate(ds, start=1):
                    prev = by_phase_deliv.get((ids[ids.index(p) - 1], d["id"])) if ids.index(p) else None
                    title = ct("pdp", f"deliverable.{d['id']}", d["title"], lang)
                    uid = self._add(_d("{title} ({target} %)").format(title=title, target=d["targets"][p]), 3, f"{pi}.{ci}.{di}",
                                    days=self._days(d["id"], p),
                                    preds=([prev_gate] if prev_gate else []) + ([prev] if prev else []),
                                    notes=_d("Deliverable {id} — target {target} % at the end of phase {phase}")
                                    .format(id=d["id"], target=d["targets"][p], phase=p))
                    self.tasks[cuid - 1]["children"].append(uid)
                    self.tasks[uid - 1]["resources"] = self.responsible.get(d["id"], [])
                    by_phase_deliv[(p, d["id"])] = uid
            for a, b in t.get("dependencies", []):          # dependencies inside the phase
                ua, ub = by_phase_deliv.get((p, a)), by_phase_deliv.get((p, b))
                if ua and ub and ua not in self.tasks[ub - 1]["preds"]:
                    self.tasks[ub - 1]["preds"].append(ua)
            gate = self._add(_d("Gate {phase}").format(phase=p), 2, f"{pi}.{ci + 1}", milestone=True,
                             preds=[u for (pp, _), u in by_phase_deliv.items() if pp == p])
            self.tasks[puid - 1]["children"].append(gate)
            prev_gate = gate
        self._schedule()
        return self

    def _schedule(self):
        """Forward pass: start = max(finish of predecessors) — recursive, so links may point to any
        task; summaries span their children."""
        start_of, finish_of = {}, {}

        def finish(uid, stack=()):
            if uid in finish_of:
                return finish_of[uid]
            if uid in stack:
                raise ValueError(_("circular dependency through task {uid}").format(uid=uid))
            k = self.tasks[uid - 1]
            s = self.start
            for p in k["preds"]:
                if not self.tasks[p - 1]["summary"]:
                    s = max(s, _add_workdays(finish(p, stack + (uid,)), 1 if self.tasks[p - 1]["days"] else 0))
            s = _add_workdays(s, 0)
            f = _add_workdays(s, max(k["days"] - 1, 0)) if k["days"] else s
            start_of[uid], finish_of[uid] = s, f
            return f

        for k in self.tasks:
            if not k["summary"]:
                finish(k["uid"])
        for k in reversed(self.tasks):               # summaries: span of children (children come after parents)
            if k["summary"]:
                ch = [c for c in k["children"] if c in start_of]
                if ch:
                    start_of[k["uid"]] = min(start_of[c] for c in ch)
                    finish_of[k["uid"]] = max(finish_of[c] for c in ch)
                else:
                    start_of[k["uid"]] = finish_of[k["uid"]] = self.start
        for k in self.tasks:
            k["start"], k["finish"] = start_of[k["uid"]], finish_of[k["uid"]]
            if k["summary"]:                          # duration of a summary = its span in working days
                d, n = k["start"], 0
                while d < k["finish"]:
                    d += timedelta(days=1)
                    n += d.weekday() < 5
                k["days"] = n + 1
        self.finish = max(finish_of.values()) if finish_of else self.start

    # ----------------------------------------------------------------- XML
    def xml(self) -> str:
        def ts(d: date, end=False) -> str:
            return d.isoformat() + ("T17:00:00" if end else "T08:00:00")
        now = datetime.now().replace(microsecond=0).isoformat()
        _d = for_lang(self.lang)
        title = escape(_d("{project} — Project Delivery Process").format(project=self.name))
        calendar = escape(_d("Standard"))
        out = [f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Project xmlns="http://schemas.microsoft.com/project">
  <SaveVersion>12</SaveVersion>
  <Name>{escape(self.name)}</Name>
  <Title>{title}</Title>
  <Author>15P solutions — OpenPnID</Author>
  <CreationDate>{now}</CreationDate>
  <LastSaved>{now}</LastSaved>
  <ScheduleFromStart>1</ScheduleFromStart>
  <StartDate>{ts(self.start)}</StartDate>
  <FinishDate>{ts(self.finish, True)}</FinishDate>
  <FYStartDate>1</FYStartDate>
  <CriticalSlackLimit>0</CriticalSlackLimit>
  <CurrencyDigits>2</CurrencyDigits>
  <CurrencySymbol>€</CurrencySymbol>
  <CurrencySymbolPosition>1</CurrencySymbolPosition>
  <CalendarUID>1</CalendarUID>
  <DefaultStartTime>08:00:00</DefaultStartTime>
  <DefaultFinishTime>17:00:00</DefaultFinishTime>
  <MinutesPerDay>480</MinutesPerDay>
  <MinutesPerWeek>2400</MinutesPerWeek>
  <DaysPerMonth>20</DaysPerMonth>
  <DefaultTaskType>0</DefaultTaskType>
  <DefaultFixedCostAccrual>3</DefaultFixedCostAccrual>
  <DefaultStandardRate>0</DefaultStandardRate>
  <DefaultOvertimeRate>0</DefaultOvertimeRate>
  <DurationFormat>7</DurationFormat>
  <WorkFormat>2</WorkFormat>
  <EditableActualCosts>0</EditableActualCosts>
  <HonorConstraints>0</HonorConstraints>
  <InsertedProjectsLikeSummary>1</InsertedProjectsLikeSummary>
  <MultipleCriticalPaths>0</MultipleCriticalPaths>
  <NewTasksEffortDriven>0</NewTasksEffortDriven>
  <NewTasksEstimated>1</NewTasksEstimated>
  <SplitsInProgressTasks>1</SplitsInProgressTasks>
  <SpreadActualCost>0</SpreadActualCost>
  <SpreadPercentComplete>0</SpreadPercentComplete>
  <TaskUpdatesResource>1</TaskUpdatesResource>
  <FiscalYearStart>0</FiscalYearStart>
  <WeekStartDay>1</WeekStartDay>
  <MoveCompletedEndsBack>0</MoveCompletedEndsBack>
  <MoveRemainingStartsBack>0</MoveRemainingStartsBack>
  <MoveRemainingStartsForward>0</MoveRemainingStartsForward>
  <MoveCompletedEndsForward>0</MoveCompletedEndsForward>
  <BaselineForEarnedValue>0</BaselineForEarnedValue>
  <AutoAddNewResourcesAndTasks>1</AutoAddNewResourcesAndTasks>
  <CurrentDate>{ts(date.today())}</CurrentDate>
  <MicrosoftProjectServerURL>1</MicrosoftProjectServerURL>
  <Autolink>0</Autolink>
  <NewTaskStartDate>0</NewTaskStartDate>
  <DefaultTaskEVMethod>0</DefaultTaskEVMethod>
  <ProjectExternallyEdited>0</ProjectExternallyEdited>
  <ExtendedCreationDate>1984-01-01T00:00:00</ExtendedCreationDate>
  <ActualsInSync>1</ActualsInSync>
  <RemoveFileProperties>0</RemoveFileProperties>
  <AdminProject>0</AdminProject>
  <Calendars>
    <Calendar>
      <UID>1</UID>
      <Name>{calendar}</Name>
      <IsBaseCalendar>1</IsBaseCalendar>
      <BaseCalendarUID>-1</BaseCalendarUID>
      <WeekDays>"""]
        for day in range(1, 8):                       # 1 = Sunday ... 7 = Saturday
            working = day not in (1, 7)
            out.append(f"""        <WeekDay>
          <DayType>{day}</DayType>
          <DayWorking>{1 if working else 0}</DayWorking>""")
            if working:
                out.append("""          <WorkingTimes>
            <WorkingTime><FromTime>08:00:00</FromTime><ToTime>12:00:00</ToTime></WorkingTime>
            <WorkingTime><FromTime>13:00:00</FromTime><ToTime>17:00:00</ToTime></WorkingTime>
          </WorkingTimes>""")
            out.append("        </WeekDay>")
        out.append("""      </WeekDays>
    </Calendar>
  </Calendars>
  <Tasks>""")
        for k in self.tasks:
            hours = k["days"] * 8
            out.append(f"""    <Task>   # i18n: skip — XML, no user text
      <UID>{k['uid']}</UID>
      <ID>{k['uid']}</ID>
      <Name>{escape(k['name'])}</Name>
      <Type>0</Type>
      <IsNull>0</IsNull>
      <CreateDate>{now}</CreateDate>
      <WBS>{k['outline']}</WBS>
      <OutlineNumber>{k['outline']}</OutlineNumber>
      <OutlineLevel>{k['level']}</OutlineLevel>
      <Priority>500</Priority>
      <Start>{ts(k['start'])}</Start>
      <Finish>{ts(k['finish'], True)}</Finish>
      <Duration>PT{hours}H0M0S</Duration>
      <DurationFormat>7</DurationFormat>
      <Work>PT0H0M0S</Work>
      <ResumeValid>0</ResumeValid>
      <EffortDriven>0</EffortDriven>
      <Recurring>0</Recurring>
      <OverAllocated>0</OverAllocated>
      <Estimated>{0 if k['milestone'] else 1}</Estimated>
      <Milestone>{1 if k['milestone'] else 0}</Milestone>
      <Summary>{1 if k['summary'] else 0}</Summary>
      <Critical>0</Critical>
      <IsSubproject>0</IsSubproject>
      <IsSubprojectReadOnly>0</IsSubprojectReadOnly>
      <ExternalTask>0</ExternalTask>
      <EarlyStart>{ts(k['start'])}</EarlyStart>
      <EarlyFinish>{ts(k['finish'], True)}</EarlyFinish>
      <LateStart>{ts(k['start'])}</LateStart>
      <LateFinish>{ts(k['finish'], True)}</LateFinish>
      <StartVariance>0</StartVariance>
      <FinishVariance>0</FinishVariance>
      <WorkVariance>0</WorkVariance>
      <FreeSlack>0</FreeSlack>
      <TotalSlack>0</TotalSlack>
      <FixedCost>0</FixedCost>
      <FixedCostAccrual>3</FixedCostAccrual>
      <PercentComplete>0</PercentComplete>
      <PercentWorkComplete>0</PercentWorkComplete>
      <Cost>0</Cost>
      <OvertimeCost>0</OvertimeCost>
      <OvertimeWork>PT0H0M0S</OvertimeWork>
      <ActualDuration>PT0H0M0S</ActualDuration>
      <ActualCost>0</ActualCost>
      <ActualOvertimeCost>0</ActualOvertimeCost>
      <ActualWork>PT0H0M0S</ActualWork>
      <ActualOvertimeWork>PT0H0M0S</ActualOvertimeWork>
      <RegularWork>PT0H0M0S</RegularWork>
      <RemainingDuration>PT{hours}H0M0S</RemainingDuration>
      <RemainingCost>0</RemainingCost>
      <RemainingWork>PT0H0M0S</RemainingWork>
      <RemainingOvertimeCost>0</RemainingOvertimeCost>
      <RemainingOvertimeWork>PT0H0M0S</RemainingOvertimeWork>
      <ACWP>0</ACWP>
      <CV>0</CV>
      <ConstraintType>0</ConstraintType>
      <CalendarUID>-1</CalendarUID>
      <LevelAssignments>1</LevelAssignments>
      <LevelingCanSplit>1</LevelingCanSplit>
      <LevelingDelay>0</LevelingDelay>
      <LevelingDelayFormat>8</LevelingDelayFormat>
      <IgnoreResourceCalendar>0</IgnoreResourceCalendar>
      <Notes>{escape(k['notes'])}</Notes>
      <HideBar>0</HideBar>
      <Rollup>0</Rollup>
      <BCWS>0</BCWS>
      <BCWP>0</BCWP>
      <PhysicalPercentComplete>0</PhysicalPercentComplete>
      <EarnedValueMethod>0</EarnedValueMethod>
      <Active>1</Active>
      <Manual>0</Manual>""")
            for p in k["preds"]:
                out.append(f"""      <PredecessorLink>
        <PredecessorUID>{p}</PredecessorUID>
        <Type>1</Type>
        <CrossProject>0</CrossProject>
        <LinkLag>0</LinkLag>
        <LagFormat>7</LagFormat>
      </PredecessorLink>""")
            out.append("    </Task>")
        out.append("  </Tasks>")
        codes = list(self.users)
        if codes:
            out.append("  <Resources>")
            for i, code in enumerate(codes, start=1):
                u = self.users[code]
                out.append(f"""    <Resource>
      <UID>{i}</UID>
      <ID>{i}</ID>
      <Name>{escape(u['name'])}</Name>
      <Type>1</Type>
      <Initials>{escape(u['initials'] or code)}</Initials>
      <EmailAddress>{escape(u['email'] or '')}</EmailAddress>
      <MaxUnits>1</MaxUnits>
      <CalendarUID>1</CalendarUID>
    </Resource>""")
            out.append("  </Resources>")
            out.append("  <Assignments>")
            n = 0
            for k in self.tasks:
                for code in k.get("resources", []):
                    n += 1
                    out.append(f"""    <Assignment>
      <UID>{n}</UID>
      <TaskUID>{k['uid']}</TaskUID>
      <ResourceUID>{codes.index(code) + 1}</ResourceUID>
      <Units>1</Units>
    </Assignment>""")
            out.append("  </Assignments>")
        else:
            out.append("  <Resources/>\n  <Assignments/>")
        out.append("</Project>\n")
        return "\n".join(out)

    def write(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.xml(), encoding="utf-8")
        return path
