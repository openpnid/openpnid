"""What the logic of the interlocks says that is probably not meant (part of the Check; nothing is changed, nothing is simulated).

    suspicious()   a danger (HH / LL alarm, high-high / low-low switch, emergency stop) used without NOT: the logic is the condition
                   that LETS THE TARGET RUN, so the target would run only while the danger is there; and a trip / absolute target
                   that may run while one of its dangers is active, because an OR goes round it
    kind_reset()   a type and a reset that say two different things (a trip that comes back by itself)
    states()       the state table against the logic: a target commanded on in a state where its logic cannot be true (proven by the
                   commands of the state table, the plant state, the alarms not used in that state)
    start_up()     what waits for what at the start: circular waits (running states, liquid levels along the lines), and a low
                   temperature that is still low when the target has to start

Only what the data prove is stated; what depends on a value of the process, which the model does not know, says "possible".
Every finding has a `key` and what it `covers`: a person accepts it with a reason (operation review_decide), and it comes back when
the logic it was accepted for changes.
"""

from __future__ import annotations

from .i18n import _

DANGER_ALARMS = ("HH", "LL")
DANGER_SWITCH = ("high-high", "low-low")
LOW_SWITCH = ("low", "low-low")
VESSELS = ("TK", "SEP", "COL", "RX", "SIL")
NO_LIQUID = ("nitrogen", "air", "vacuum", "signal_electric", "signal_pneumatic", "signal_data", "mechanical", "electric_power")
REST_TEMPERATURE = 20.0            # °C: a plant at rest is at ambient temperature; a low trip above it is active before the start


class Term:
    __slots__ = ("neg", "kind", "tag", "sid", "code", "state", "il", "cls", "function")

    def __init__(self, **kw):
        for k in self.__slots__:
            setattr(self, k, kw.get(k))

    @property
    def ref(self) -> str:
        if self.kind == "state":
            return f"state:{self.state}"
        if self.kind == "interlock":
            return self.il or "?"
        return self.tag if self.kind == "switch" else f"{self.tag}.{self.code}"

    @property
    def text(self) -> str:
        return ("NOT " if self.neg else "") + self.ref

    def danger(self) -> str:
        """What the term means when it is a danger, in words; '' when it is not one."""
        if self.kind == "alarm" and self.code in DANGER_ALARMS:
            return _("the {type} alarm").format(type=self.code)
        if self.kind == "switch":
            if self.cls == "HS" and "emergency" in (self.function or "").lower():
                return _("the emergency stop")
            if (self.function or "").lower() in DANGER_SWITCH:
                return _("a {function} switch").format(function=self.function)
        return ""


class Interlock:
    __slots__ = ("id", "code", "kind", "reset", "safe", "tag", "sid", "eq", "groups")

    def __init__(self, **kw):
        for k in self.__slots__:
            setattr(self, k, kw.get(k))

    @property
    def logic(self) -> str:
        out = []
        for g in self.groups:
            s = " OR ".join(t.text for t in g)
            out.append(f"({s})" if len(g) > 1 else s)
        return " AND ".join(out)


class Finding:
    """One finding: the text (a warning of the Check), the key a decision is kept under, what it covers."""
    __slots__ = ("text", "key", "covers")

    def __init__(self, text: str, key: str, covers: dict):
        self.text, self.key, self.covers = text, key, covers


class Control:
    """The control model as the checks read it (from the database, once)."""

    def __init__(self, db):
        self.states = [r["code"] for r in db.rows("SELECT code FROM plant_state WHERE code <> '*' ORDER BY sort, id")]
        function = {r["owner_id"]: r["value"] for r in db.rows(
            "SELECT owner_id, value FROM attr WHERE owner_kind = 'sub_equipment' AND key IN ('switch_function', 'function') AND value IS NOT NULL")}
        self.command: dict[int, dict[str, bool]] = {}          # object -> {state: commanded on?}, only where the table says it
        for r in db.rows("SELECT sp.sub_equipment_id AS sid, ps.code, sp.value, sp.uom, sp.mode FROM setpoint sp JOIN plant_state ps ON ps.id = sp.state_id"):
            if r["uom"] == "ONOFF" or (r["uom"] == "%" and r["mode"] == "fix_output"):
                self.command.setdefault(r["sid"], {})[r["code"]] = bool(r["value"])
        self.alarm: dict[tuple, dict] = {}                     # (object, type) -> {state or '*': (value, uom, used)}
        for r in db.rows("SELECT a.sub_equipment_id AS sid, a.type, ps.code, a.value, a.uom, a.used FROM alarm a JOIN plant_state ps ON ps.id = a.state_id"):
            self.alarm.setdefault((r["sid"], r["type"]), {})[r["code"]] = (r["value"], r["uom"], bool(r["used"]))
        self.goes_through: dict[int, set] = {}
        for r in db.rows("SELECT es.equipment_id AS eq, ps.code FROM equipment_state es JOIN plant_state ps ON ps.id = es.state_id"):
            self.goes_through.setdefault(r["eq"], set()).add(r["code"])
        self.interlocks: list[Interlock] = []
        for r in db.rows("SELECT il.*, t.tag15p, se.equipment_id FROM interlock il JOIN sub_equipment se ON se.id = il.target_id "
                         "JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.status = 'active' ORDER BY il.sort, il.id"):
            groups: dict[int, list] = {}
            for x in db.rows("SELECT it.*, t.tag15p, se.class_code, ps.code AS pstate, ref.code AS ilref FROM interlock_term it "
                             "LEFT JOIN sub_equipment se ON se.id = it.sub_equipment_id LEFT JOIN v_tag t ON t.sub_equipment_id = se.id "
                             "LEFT JOIN plant_state ps ON ps.id = it.state_id LEFT JOIN interlock ref ON ref.id = it.ref_interlock_id "
                             "WHERE it.interlock_id = ? ORDER BY it.group_no, it.term_no", (r["id"],)):
                groups.setdefault(x["group_no"], []).append(Term(
                    neg=bool(x["neg"]), kind=x["ref_kind"], tag=x["tag15p"], sid=x["sub_equipment_id"], code=x["ref_code"], state=x["pstate"],
                    il=x["ilref"], cls=x["class_code"], function=function.get(x["sub_equipment_id"], "")))
            self.interlocks.append(Interlock(id=r["id"], code=r["code"], kind=r["kind"], reset=r["reset"], safe=r["safe_state"], tag=r["tag15p"],
                                             sid=r["target_id"], eq=r["equipment_id"], groups=list(groups.values())))
        self.by_code = {i.code: i for i in self.interlocks}

    def armed(self, sid: int, typ: str, state: str) -> tuple | None:
        """The alarm of the object in the state: (value, uom, used) — the row of the state, else the one of '*'; None: no row."""
        rows = self.alarm.get((sid, typ), {})
        return rows.get(state) or rows.get("*")

    def active_in(self, il: Interlock) -> list[str]:
        """The states, in their order, where the target is commanded out of its safe state (on; for a fail-open valve: closed)."""
        want = il.safe != "on"
        cmd, through = self.command.get(il.sid, {}), self.goes_through.get(il.eq)
        return [s for s in self.states if cmd.get(s) is want and (not through or s in through)]

    def first_start(self, il: Interlock) -> tuple[str | None, list[str]]:
        """(the first state the target is active in, the states before it)."""
        on = self.active_in(il)
        return (on[0], self.states[:self.states.index(on[0])]) if on else (None, [])

    def value(self, t: Term, state: str, seen: frozenset = frozenset()):
        """The term in a plant state: True / False when the data prove it, None when the process decides."""
        v = None
        if t.kind == "state":
            v = t.state == state
        elif t.kind == "onoff":
            v = self.command.get(t.sid, {}).get(state)
            if v is not None and t.code == "off":
                v = not v
        elif t.kind == "alarm":
            row = self.armed(t.sid, t.code, state)
            v = False if row is not None and not row[2] else None          # an alarm not used in the state is never active there
        elif t.kind == "interlock" and t.il in self.by_code and t.il not in seen:
            v = self.healthy(self.by_code[t.il], state, seen | {t.il})
        return v if v is None or not t.neg else not v

    def healthy(self, il: Interlock, state: str, seen: frozenset = frozenset()):
        out = True
        for g in il.groups:
            vals = [self.value(t, state, seen) for t in g]
            if any(v is True for v in vals):
                continue
            if all(v is False for v in vals):
                return False
            out = None
        return out


def _onoff(on: bool) -> str:
    return _("on") if on else _("off")


def _wait(tag: str, il: Interlock, t: Term, vessel: str | None, other: str) -> str:
    """One link of a circular wait, in words."""
    if vessel:
        return _("{tag} waits for a level in {vessel} ({code}: {ref}), which comes only through {other}").format(
            tag=tag, vessel=vessel, code=il.code, ref=t.text, other=other)
    return _("{tag} waits for {other} running or open ({code}: {ref})").format(tag=tag, other=other, code=il.code, ref=t.text)


def suspicious(ctl: Control) -> list[Finding]:
    out = []
    for il in ctl.interlocks:
        plain, round_it = [], []
        for g in il.groups:
            for t in g:
                what = t.danger()
                if what and not t.neg:
                    plain.append((t, what))
                elif what and len(g) > 1 and il.kind in ("trip", "absolute"):
                    round_it.append((t, what, " OR ".join(x.text for x in g if x is not t)))
        covers = {"logic": il.logic, "kind": il.kind, "safe_state": il.safe}
        if plain:
            terms = ", ".join(f"{t.ref} ({what})" for t, what in plain)
            out.append(Finding(_("interlock {code}: written without NOT: {terms} — the logic is the condition that lets {tag} leave its safe state ({safe}), not "
                                 "the cause that trips it, so it would do so only while they are active: write NOT before each, joined by AND, or give the "
                                 "causes in trips_if").format(code=il.code, terms=terms, tag=il.tag, safe=_onoff(il.safe == "on")),
                               f"check:interlock_logic:{il.code}", covers))
        for t, what, others in round_it:
            out.append(Finding(_("interlock {code} ({kind}): {tag} may leave its safe state while {ref} ({what}) is active, when {others} — put NOT {ref} in a "
                                 "group of its own if it must always stop it").format(code=il.code, kind=il.kind, tag=il.tag, ref=t.ref, what=what, others=others),
                               f"check:interlock_or:{il.code}:{t.ref}", covers))
    return out


def kind_reset(ctl: Control) -> list[Finding]:
    out = []
    for il in ctl.interlocks:
        key, covers = f"check:interlock_reset:{il.code}", {"kind": il.kind, "reset": il.reset}
        if il.kind == "trip" and il.reset == "auto":
            out.append(Finding(_("interlock {code}: a trip is latched and reset by hand, but its reset is auto — write reset manual, or kind interlock if {tag} "
                                 "may start again by itself").format(code=il.code, tag=il.tag), key, covers))
        elif il.kind in ("interlock", "permission") and il.reset == "manual":
            out.append(Finding(_("interlock {code}: the kind {kind} comes back by itself, but its reset is manual — write kind trip if {tag} must wait for a "
                                 "person, or reset auto").format(code=il.code, kind=il.kind, tag=il.tag), key, covers))
    return out


def states(ctl: Control) -> list[Finding]:
    """A target commanded out of its safe state where its logic cannot be true: proven, whatever the process does."""
    out = []
    for il in ctl.interlocks:
        bad, why = [], None
        for s in ctl.active_in(il):
            if ctl.healthy(il, s) is False:
                bad.append(s)
                if why is None:
                    why = next(" OR ".join(t.text for t in g) for g in il.groups if all(ctl.value(t, s) is False for t in g))
        if bad:
            out.append(Finding(_("interlock {code}: the state table commands {tag} {command} in {states}, but the logic cannot be true there ({why}) — correct the "
                                 "setpoint, the alarm or the logic").format(code=il.code, tag=il.tag, command=_onoff(il.safe != "on"),
                                                                            states=", ".join(bad), why=why),
                               f"check:interlock_state:{il.code}", {"logic": il.logic, "states": ", ".join(bad)}))
    return out


class _Start:
    """What can start from a plant at rest: nothing runs, the vessels are empty. The least set of objects that can run, given what
    their interlocks ask of the others and of the liquid that reaches a vessel along the lines."""

    def __init__(self, ctl: Control, db):
        self.ctl = ctl
        self.targets: dict[str, list[Interlock]] = {}
        for il in ctl.interlocks:
            if il.safe != "on":                                  # a fail-open valve can always be open
                self.targets.setdefault(il.tag, []).append(il)
        self.into: dict[str, list] = {}                          # tag -> [(from tag or None, [in-line tags])] of the lines that can carry a liquid
        group = {r["code"]: r["grp"] for r in db.rows("SELECT code, grp FROM line_service")}
        self.cls = {r["tag15p"]: r["class_code"] for r in db.rows(
            "SELECT t.tag15p, se.class_code FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.status = 'active'")}
        for ln in db.rows("SELECT from_tag, to_tag, inline_items, service FROM v_line WHERE status = 'active'"):
            if ln["to_tag"] and group.get(ln["service"]) not in NO_LIQUID:
                inline = [x.strip() for x in (ln["inline_items"] or "").split(",") if x.strip()]
                self.into.setdefault(ln["to_tag"], []).append((ln["from_tag"], inline))
        self.host = {r["item"]: r["host_tag"] for r in db.rows("SELECT item, host_tag FROM v_mounted WHERE host_tag IS NOT NULL")}
        self.run: set[str] = set()                               # the targets that can run
        self.wet: set[str] = set()                               # the vessels a liquid can reach
        self._solve()

    def _solve(self) -> None:
        vessels = [t for t, c in self.cls.items() if c in VESSELS]
        while True:
            n = len(self.run) + len(self.wet)
            self.wet |= {v for v in vessels if v not in self.wet and self._fed(v)}
            self.run |= {t for t, ils in self.targets.items() if t not in self.run and all(self.unmet(il) is None for il in ils)}
            if len(self.run) + len(self.wet) == n:
                return

    def can(self, tag: str) -> bool:
        return tag not in self.targets or tag in self.run

    def _fed(self, vessel: str, blocked: set | None = None) -> bool:
        """Does a liquid reach the vessel? From a battery limit, an open end or a vessel with liquid, through objects that can run.
        With `blocked`: collects the targets that stop it."""
        lines = self.into.get(vessel)
        if not lines:
            return True                                          # nothing is known of how it is filled: no claim
        seen, todo, ok = {vessel}, list(lines), False
        while todo:
            src, inline = todo.pop()
            stop = [x for x in inline if not self.can(x)]
            if stop:
                if blocked is not None:
                    blocked.update(stop)
                continue
            if src is None:
                ok = True
                continue
            if src in seen:
                continue
            seen.add(src)
            if not self.can(src):
                if blocked is not None:
                    blocked.add(src)
                continue
            if self.cls.get(src) in VESSELS:
                ok = ok or src in self.wet
                if blocked is not None and src not in self.wet:
                    self._fed(src, blocked)
                continue
            more = self.into.get(src)
            if not more:
                ok = True
            todo += more or []
        return ok

    def level_of(self, t: Term, il: Interlock) -> str | None:
        """The vessel whose liquid the term waits for (NOT low level), None when it does not wait for one."""
        if not t.neg or t.sid is None:
            return None
        low = (t.kind == "alarm" and t.code in ("L", "LL") and (t.cls or "").startswith("L")) or \
              (t.kind == "switch" and t.cls == "LS" and (t.function or "") in LOW_SWITCH)
        if not low:
            return None
        if t.kind == "alarm":
            first, _before = self.ctl.first_start(il)
            row = self.ctl.armed(t.sid, t.code, first) if first else None
            if row is not None and not row[2]:
                return None                                      # not used in the state the target starts in
        host = self.host.get(t.tag)
        return host if self.cls.get(host) in VESSELS else None

    def _open(self, t: Term, il: Interlock, seen: frozenset) -> bool:
        if t.kind == "onoff" and (t.code == "on") != bool(t.neg):
            return self.can(t.tag)
        if t.kind == "interlock" and not t.neg and t.il in self.ctl.by_code and t.il not in seen:
            other = self.ctl.by_code[t.il]
            return all(any(self._open(x, other, seen | {t.il}) for x in g) for g in other.groups)
        vessel = self.level_of(t, il)
        return vessel is None or vessel in self.wet

    def unmet(self, il: Interlock):
        """The first group of the interlock that cannot be true yet, or None."""
        return next((g for g in il.groups if not any(self._open(t, il, frozenset({il.code})) for t in g)), None)

    def waits(self, tag: str) -> tuple[Interlock, Term, str | None, list[str]] | None:
        """Why a target cannot start: (interlock, term, vessel, the targets it waits for)."""
        for il in self.targets.get(tag, []):
            g = self.unmet(il)
            if g is None:
                continue
            t = g[0]
            vessel = self.level_of(t, il)
            if vessel:
                blocked: set = set()
                self._fed(vessel, blocked)
                return il, t, vessel, sorted(blocked)
            if t.kind == "onoff":
                return il, t, None, [t.tag]
            return il, t, None, []
        return None


def start_up(ctl: Control, db) -> list[Finding]:
    out = []
    st = _Start(ctl, db)
    used = {il.tag for il in ctl.interlocks if ctl.active_in(il) or il.sid not in ctl.command}
    seen_cycles: set = set()
    for start in sorted(t for t in st.targets if t in used and t not in st.run):
        trail, at = [], start
        while at is not None and at not in [x[0] for x in trail]:
            w = st.waits(at)
            if w is None:
                break
            trail.append((at, w))
            nexts = [x for x in w[3] if x not in st.run]
            back = [x for x in nexts if x in [y[0] for y in trail[:-1]]]            # the shortest way round: back to one already met
            at = (back or [x for x in nexts if x != at] or nexts or [None])[0]
        else:
            if at is None:
                continue
            cycle = trail[[x[0] for x in trail].index(at):]
            names = tuple(sorted(x[0] for x in cycle))
            if names in seen_cycles:
                continue
            seen_cycles.add(names)
            parts, possible = [], False
            for tag, (il, t, vessel, _names) in cycle:
                nxt = cycle[([x[0] for x in cycle].index(tag) + 1) % len(cycle)][0]
                possible = possible or bool(vessel)
                parts.append(_wait(tag, il, t, vessel, nxt))
            chain = "; ".join(parts)
            text = (_("possible circular wait at the start-up: {chain} — nothing can start first, if the vessel is empty: take one of the conditions out, or "
                      "let it hold only once running (state:CODE)") if possible else
                    _("circular wait at the start-up: {chain} — nothing can start first: take one of the conditions out, or let it hold only once running "
                      "(state:CODE)")).format(chain=chain)
            out.append(Finding(text, "check:interlock_wait:" + "+".join(names), {"chain": chain}))
    for il in ctl.interlocks:
        first, before = ctl.first_start(il)
        if not first or not before:
            continue
        for g in il.groups:
            t = g[0]
            if len(g) > 1 or not t.neg or t.kind != "alarm" or t.code not in ("L", "LL") or not (t.cls or "").startswith("T"):
                continue
            row = ctl.armed(t.sid, t.code, first)
            if row is None or not row[2] or row[0] is None or (row[1] or "").replace("°", "").strip().upper() not in ("C", "") or row[0] <= REST_TEMPERATURE:
                continue
            out.append(Finding(_("interlock {code}: possible block at the start-up — {ref} is active below {value:g} °C, so also with the plant at rest, and it is "
                                 "in use in {state}, the first state where {tag} is commanded: it cannot start unless something else heats first. Set the alarm "
                                 "not used until the temperature is reached (used=false), or use it only once running").format(
                                     code=il.code, ref=t.ref, value=row[0], state=first, tag=il.tag),
                               f"check:interlock_rest:{il.code}:{t.ref}", {"logic": il.logic, "value": f"{row[0]:g}", "state": first}))
    return out


def findings(db) -> list[Finding]:
    ctl = Control(db)
    if not ctl.interlocks:
        return []
    return suspicious(ctl) + kind_reset(ctl) + states(ctl) + start_up(ctl, db)
