"""Deleting an object with what names it (0.13.11).

Deleting a record of the PFD model used to remove the record and nothing else: the piping model went on naming the object,
the piping Load skipped those lines and the database kept them pointing at a deleted object. `Removal` finds every place of the
model files that names the objects being deleted and says what happens to each:

    lines ending at one of its nozzles   the line stays (number, DN, class); that end becomes 'open' — an orphan to connect again
    lines passing through it ('inline')  taken out of the list, the line stays
    taps carrying it                     the tap stays, empty; a tap placed 'after' it loses that position
    objects mounted on its nozzles       'mounted_on' cleared: they are 'to mount' again
    motors / drives that drive it        'drives' cleared
    signal and power connections         the connection is removed, the other end is orphan
    setpoints, alarms, thresholds        the rows are deleted with it
    loops and interlocks that use it     NOT touched (a logic cannot be rewritten by a program): listed, Check reports them
    PFD streams of a deleted equipment   the stream stays (number, values); that end becomes 'open' — to connect again (0.15.3)
    a PFD stream whose two ends go      deleted with its balance values and compositions; a line naming it loses 'stream' (0.15.19)
    balance: consumptions of an equipment  deleted with it (0.15.19)
    control: plant states of an equipment  deleted with it (0.15.19)
    P&ID sheets: its blocks; the TYP sheets of a deleted typical; the lines of a deleted typical   go with it (0.15.19)

Since 0.15.19 a PFD stream and a piping line can be deleted on their own too (add_stream, add_line), and Orphans finds what
the files still name although it is gone (objects deleted with an older program, files changed by hand): Clean orphans.
Everything taken away goes into the trash (Trash) and Restore puts it back.

Nothing is written here: `apply()` changes the dicts (PFD, piping, control, balance); saving and the Loads are the caller's.
"""
from __future__ import annotations

import copy
import re

from ..i18n import _
from ..piping import OPEN_END

ROWS = ("setpoints", "alarms", "thresholds")


class Target:
    """One object being deleted: the names the files may call it by.
    ids: valid everywhere (its tag, the tags of its instances, 'TYPICAL.role'); local: valid among the items of the same equipment
    or typical only (its name, its role)."""

    def __init__(self, item: dict, label: str, ids: set, local: set, scope: list):
        self.item, self.label, self.ids, self.local, self.scope = item, label, {str(i) for i in ids if i}, {str(i) for i in local if i}, scope


class Finding:
    """A place that names a deleted object. action: what apply() does there; fixed False = left as it is, to be fixed by hand."""

    def __init__(self, kind: str, where: str, action: str, fixed: bool = True):
        self.kind, self.where, self.action, self.fixed = kind, where, action, fixed


class Removal:
    def __init__(self, pfd: dict, piping: dict, ctrl: dict, bal: dict | None = None):
        self.pfd, self.piping, self.ctrl = pfd, piping, ctrl
        self.bal = bal if bal is not None else {}       # 0.15.19: the balance model (consumptions, stream values)
        self.typical_codes: set[str] = set()         # 0.15.19: whole typicals being deleted (their lines, TYP sheets, plant states)
        self.stream_numbers: set[str] = set()        # 0.15.19: PFD streams deleted on their own
        self.lines_gone: list[dict] = []             # 0.15.19: piping lines deleted on their own
        self.targets: list[Target] = []
        self.equipment_ids: set[str] = set()         # whole equipment being deleted (streams)
        self.instance_ids: set[str] = set()          # 0.15.3: instances of a typical being deleted (their lines of the typical)
        self.changed: set[str] = set()               # model keys apply() changed: 'pfd', 'piping', 'ctrl', 'bal'
        self.undo: dict = {"ends": [], "rows": {}, "connections": [], "fields": []}      # 0.13.13: what apply() took away, for Restore
        self.comp_refs: set[str] = set()             # 0.13.18: 'OBJECT:component' ends that are going (a nozzle taken off an item that stays)
        self.port_refs: set[tuple] = set()           # 0.15.38: (typical, 'port:CODE') — the end of a line of that typical at a port that goes

    # ------------------------------------------------------------ what is being deleted
    def add_item(self, eq: dict, item: dict) -> None:
        """A tagged item of a plain equipment."""
        tag = item.get("tag")
        self.targets.append(Target(item, tag or item.get("name") or "?", {tag}, {item.get("name")}, eq.get("sub") or []))

    def add_typical_item(self, typ: dict, item: dict) -> None:
        """An item of a typical: every instance has one, named by role."""
        code, role = typ.get("code"), item.get("role")
        ids = {f"{code}.{role}"} if code and role else set()
        for eq in self.pfd.get("equipment", []) or []:
            if eq.get("typical") == code:
                ids.add((eq.get("tags") or {}).get(role))
        self.targets.append(Target(item, f"{code}.{role}", ids, {role, item.get("name")}, typ.get("sub") or []))

    def add_equipment(self, eq: dict) -> None:
        """A whole equipment with its items (a plain one, or an instance of a typical)."""
        if eq.get("id") is not None:
            self.equipment_ids.add(str(eq["id"]))
        if eq.get("typical"):
            if eq.get("id") is not None:
                self.instance_ids.add(str(eq["id"]))
            tags = {t for t in (eq.get("tags") or {}).values() if t}
            if tags:
                self.targets.append(Target(eq, eq.get("name") or "?", tags, set(), []))
            return
        for item in eq.get("sub") or []:
            self.add_item(eq, item)

    def add_components(self, ids: set, old: list, new: list) -> list[str]:
        """0.13.18: components (nozzles, signal or electrical connections) taken off an item that stays. ids: the names of the item
        (item_ids). A component counts as gone when its name is no longer among the new ones; a reference written by ROLE
        ('30010TK001:temperature_probe') goes with it only when no component left has that role. Returns the names gone."""
        left_names = {c.get("name") for c in new or []}
        left_roles = {c.get("role") for c in new or [] if c.get("role")}
        gone = [c for c in old or [] if c.get("name") and c.get("name") not in left_names]
        for c in gone:
            for i in ids:
                self.comp_refs.add(f"{i}:{c['name']}")
                if c.get("role") and c["role"] not in left_roles:
                    self.comp_refs.add(f"{i}:{c['role']}")
        return [c["name"] for c in gone]

    def item_ids(self, parent: dict, item: dict, typical: bool) -> set:
        """Every name the files may call an item by, without marking it as deleted."""
        n = len(self.targets)
        (self.add_typical_item if typical else self.add_item)(parent, item)
        ids = self.targets[n].ids
        del self.targets[n:]
        return ids

    def add_typical(self, typ: dict) -> None:
        if typ.get("code"):
            self.typical_codes.add(str(typ["code"]))
        for item in typ.get("sub") or []:
            self.add_typical_item(typ, item)

    def add_port(self, typ: dict, code: str) -> None:
        """0.15.38: a port taken off a typical. What names it goes like the end of a deleted object: inside, the line of the typical
        from or to 'port:CODE' gets an open end; outside, the line of the plant (or the connection) at '<instance id>:CODE' too."""
        tc = str(typ.get("code") or "")
        self.port_refs.add((tc, f"port:{code}"))
        self.comp_refs.add(f"{tc}.port:{code}")                # a connection of the control model inside the typical
        for eq in self.pfd.get("equipment", []) or []:
            if isinstance(eq, dict) and eq.get("typical") == tc and eq.get("id") is not None:
                self.comp_refs.add(f"{eq['id']}:{code}")

    def add_stream(self, st: dict) -> None:
        """0.15.19: a PFD stream deleted on its own: its balance values and compositions go with it, a line naming it loses 'stream'."""
        self.stream_numbers.add(str(st.get("number")))

    def add_line(self, ln: dict) -> None:
        """0.15.19: a piping line deleted on its own: nothing else names a line; what it carries (in-line objects, taps) is in its record."""
        self.lines_gone.append(ln)

    # ------------------------------------------------------------ matching
    def _gone(self, obj) -> bool:
        return any(obj is t.item for t in self.targets) or any(obj is s for t in self.targets if isinstance(t.item, dict)
                                                               for s in (t.item.get("sub") or []) if isinstance(s, dict))

    def _is(self, name, scope: list | None = None) -> Target | None:
        """The target a reference names: by id anywhere, by name / role when the reference lives in the target's own equipment or typical."""
        name = str(name or "").strip()
        if not name:
            return None
        for t in self.targets:
            if name in t.ids or (scope is not None and scope is t.scope and name in t.local):
                return t
        return None

    def _end(self, ref, scope: list | None = None):
        """'OBJECT:nozzle' -> the target OBJECT is; or True when that very component is going (0.13.18)."""
        ref = str(ref or "").strip()
        if ref in self.comp_refs:
            return True
        return self._is(ref.rsplit(":", 1)[0], scope) if ":" in ref else None

    def _all_ids(self) -> set[str]:
        return {i for t in self.targets for i in t.ids}

    # ------------------------------------------------------------ find / apply
    def find(self) -> list[Finding]:
        return self._walk(apply=False)

    def apply(self) -> list[Finding]:
        return self._walk(apply=True)

    def _walk(self, apply: bool) -> list[Finding]:
        out: list[Finding] = []
        self._header_tees(out, apply)
        self._lines(out, apply)
        self._pfd_items(out, apply)
        self._control(out, apply)
        self._streams(out, apply)
        self._balance(out, apply)
        self._sheets(out, apply)
        return out

    def _touch(self, key: str, apply: bool) -> None:
        if apply:
            self.changed.add(key)

    def _header_tees(self, out: list, apply: bool) -> None:
        """0.15.86 (point 65): the tee a header rule put in the header for an instance that goes — it goes too, and the two pieces of the
        header on its sides become one again (the piece after it keeps its number; the one before goes to the trash with the instance)."""
        if not self.instance_ids:
            return
        lines = [ln for ln in self.piping.get("lines", []) or [] if isinstance(ln, dict)]
        for e in self.pfd.get("equipment", []) or []:
            if not isinstance(e, dict) or e.get("typical"):
                continue
            for tee in list(e.get("sub") or []):
                mk = str(tee.get("rule") or "") if isinstance(tee, dict) else ""
                if tee.get("class") != "TEE" or not mk or mk.rsplit("#", 1)[-1] not in self.instance_ids:
                    continue
                t = tee.get("tag") or tee.get("name") or "?"
                before = next((ln for ln in lines if str(ln.get("to") or "") == f"{t}:N1"), None)
                after = next((ln for ln in lines if str(ln.get("from") or "") == f"{t}:N2"), None)
                out.append(Finding("tee", _("{tee}: tee of the header for the instance").format(tee=t),
                                   _("goes with the instance: the header is joined again") if before is not None and after is not None else _("goes with the instance")))
                if apply:
                    rec = {"equipment": e.get("id"), "record": copy.deepcopy(tee)}
                    if before is not None and after is not None:
                        rec.update(line=self.line_key(after), at=f"{t}:N2", joined=before.get("from"))
                        after["from"] = before.get("from")
                        self.undo.setdefault("lines_gone", []).append(copy.deepcopy(before))
                        before["_gone"] = True
                    self.undo.setdefault("header_tees", []).append(rec)
                    e["sub"] = [x for x in e.get("sub") or [] if x is not tee]
                self._touch("pfd", apply)
                self._touch("piping", apply)

    def _lines(self, out: list, apply: bool) -> None:
        for n, ln in enumerate(self.piping.get("lines", []) or []):
            if not isinstance(ln, dict):
                continue
            name = self._line_name(n, ln)
            if ln.get("typical") and str(ln["typical"]) in self.typical_codes:      # 0.15.19: the typical goes, its lines with it
                out.append(Finding("line", name, _("deleted with the typical")))
                if apply:
                    self.undo.setdefault("lines_gone", []).append(copy.deepcopy(ln))
                    ln["_gone"] = True
                self._touch("piping", apply)
                continue
            if ln.get("rule") and str(ln["rule"]).rsplit("#", 1)[-1] in self.instance_ids:     # 0.15.79: made by the rule of a port for it
                out.append(Finding("line", name, _("made by the rule of the port {port} for the instance: deleted with it").format(port=str(ln["rule"]).rsplit("#", 1)[0])))
                if apply:
                    self.undo.setdefault("lines_gone", []).append(copy.deepcopy(ln))
                    ln["_gone"] = True
                self._touch("piping", apply)
                continue
            nums = ln.get("numbers") if ln.get("typical") and isinstance(ln.get("numbers"), dict) else {}
            for eid in sorted(set(map(str, nums)) & self.instance_ids):      # 0.15.3: the line of the typical drawn for that instance
                num = nums.get(eid, nums.get(int(eid)) if eid.isdigit() else None)
                out.append(Finding("line", _("{line}: line {number} of instance #{id}").format(line=name, number=num, id=eid),
                                   _("goes with the instance: its number is retired")))
                if apply:
                    nums = {k: v for k, v in nums.items() if str(k) != eid}
                    if nums:
                        ln["numbers"] = nums
                    else:
                        ln.pop("numbers", None)
                self._touch("piping", apply)
            for side in ("from", "to"):
                t = self._end(ln.get(side)) or (str(ln.get("typical") or ""), str(ln.get(side) or "").strip()) in self.port_refs
                if t:
                    out.append(Finding("line", _("{line}: {side} {ref}").format(line=name, side=side, ref=ln[side]),
                                       _("the line stays, this end becomes open (orphan)")))
                    if apply:
                        self.undo["ends"].append({"line": self.line_key(ln), "side": side, "ref": ln[side]})
                        ln[side] = OPEN_END
                    self._touch("piping", apply)
            inl = ln.get("inline")
            if isinstance(inl, list):
                hit = [x for x in inl if self._is(x)]
                if hit:
                    out.append(Finding("inline", _("{line}: in-line {items}").format(line=name, items=", ".join(map(str, hit))),
                                       _("taken out of the line, the line stays")))
                    if apply:
                        ln["inline"] = [x for x in inl if not self._is(x)]
                        if not ln["inline"]:
                            del ln["inline"]
                    self._touch("piping", apply)
            for tp in ln.get("taps") or []:
                if not isinstance(tp, dict):
                    continue
                if self._is(tp.get("item")):
                    out.append(Finding("tap", _("{line}: tap {tap} carries {item}").format(line=name, tap=tp.get("name") or "?", item=tp["item"]),
                                       _("the tap stays, empty")))
                    if apply:
                        del tp["item"]
                    self._touch("piping", apply)
                if self._is(tp.get("after")):
                    out.append(Finding("tap", _("{line}: tap {tap} is placed after {item}").format(line=name, tap=tp.get("name") or "?", item=tp["after"]),
                                       _("the tap stays, its position along the line is cleared")))
                    if apply:
                        del tp["after"]
                    self._touch("piping", apply)

    def _drop_gone_lines(self) -> None:
        lines = self.piping.get("lines")
        if isinstance(lines, list) and any(isinstance(x, dict) and x.get("_gone") for x in lines):
            self.piping["lines"] = [x for x in lines if not (isinstance(x, dict) and x.get("_gone"))]

    @staticmethod
    def line_key(ln: dict) -> dict:
        """How a line of the file is found again later: its number; a line of a typical by the numbers of its instances."""
        if ln.get("typical"):
            nums = sorted(int(v) for v in (ln.get("numbers") or {}).values() if str(v).isdigit())
            return {"typical": ln["typical"], "first": nums[0] if nums else None}
        return {"number": ln.get("number")}

    @staticmethod
    def _line_name(n: int, ln: dict) -> str:
        if ln.get("typical"):
            if ln.get("local"):                      # 0.15.29: its number in the typical
                return _("line {local} of typical {typical}").format(local=ln["local"], typical=ln["typical"])
            return _("line of typical {typical} ({frm} → {to})").format(typical=ln["typical"], frm=ln.get("from"), to=ln.get("to"))
        num = ln.get("number")
        return _("line {number}").format(number=f"{int(num):04d}" if str(num).isdigit() else f"#{n + 1}")

    def _pfd_items(self, out: list, apply: bool) -> None:
        groups = [(e.get("name") or "?", e.get("sub") or []) for e in self.pfd.get("equipment", []) or [] if not self._gone(e)]
        groups += [(t.get("code") or "?", t.get("sub") or []) for t in self.pfd.get("typicals", []) or [] if not self._gone(t)]
        for owner, items in groups:
            for it in items:
                if not isinstance(it, dict) or self._gone(it):
                    continue
                who = it.get("tag") or it.get("role") or it.get("name") or "?"
                who = f"{who} ({owner})"
                if self._is(it.get("drives"), items):
                    out.append(Finding("drives", _("{item} drives {ref}").format(item=who, ref=it["drives"]), _("'drives' cleared: it drives nothing")))
                    if apply:
                        self.undo["fields"].append({"owner": owner, "item": it.get("tag") or it.get("role") or it.get("name"), "key": "drives", "value": it["drives"]})
                        del it["drives"]
                    self._touch("pfd", apply)
                if self._end(it.get("mounted_on"), items):
                    out.append(Finding("mounted", _("{item} is mounted on {ref}").format(item=who, ref=it["mounted_on"]),
                                       _("'mounted_on' cleared: it is to mount again")))
                    if apply:
                        self.undo["fields"].append({"owner": owner, "item": it.get("tag") or it.get("role") or it.get("name"), "key": "mounted_on", "value": it["mounted_on"]})
                        del it["mounted_on"]
                    self._touch("pfd", apply)
                for i in it.get("inputs") or []:        # 0.15.76 (point 65): a CALC of the typical reads a port taken away
                    if isinstance(i, dict) and (owner, str(i.get("source") or "").strip()) in self.port_refs:
                        out.append(Finding("calc", _("{item}: input {alias} from {ref}").format(item=who, alias=i.get("alias") or "?", ref=i["source"]),
                                           _("its source is cleared: choose another one")))
                        if apply:
                            self.undo.setdefault("calc_sources", []).append({"owner": owner, "item": it.get("tag") or it.get("role") or it.get("name"),
                                                                             "alias": i.get("alias"), "value": i["source"]})
                            del i["source"]
                        self._touch("pfd", apply)
                if (owner, str(it.get("pv") or "").strip()) in self.port_refs:      # 0.15.77: a LOOP of the typical reads a port taken away
                    out.append(Finding("loop", _("loop {item}: pv {ref}").format(item=who, ref=it["pv"]), _("'pv' cleared: choose another one")))
                    if apply:
                        self.undo["fields"].append({"owner": owner, "item": it.get("tag") or it.get("role") or it.get("name"), "key": "pv", "value": it["pv"]})
                        del it["pv"]
                    self._touch("pfd", apply)
                if self._is(it.get("pv"), items):
                    out.append(Finding("loop", _("loop {item}: pv {ref}").format(item=who, ref=it["pv"]), _("not touched — give the loop another pv, or delete it"), False))
                for o in it.get("outputs") or []:
                    ref = o.get("tag") if isinstance(o, dict) else o
                    if self._is(ref, items):
                        out.append(Finding("loop", _("loop {item}: output {ref}").format(item=who, ref=ref), _("not touched — correct the outputs of the loop"), False))
                if self._is(it.get("same_as"), items):
                    out.append(Finding("same_as", _("{item} is a copy of {ref}").format(item=who, ref=it["same_as"]), _("not touched — promote a copy to master first"), False))

    def _control(self, out: list, apply: bool) -> None:
        for sec in ROWS:
            rows = self.ctrl.get(sec)
            if not isinstance(rows, list):
                continue
            hit = [r for r in rows if isinstance(r, dict) and self._is(r.get("tag"))]
            if hit:
                by = {}
                for r in hit:
                    by[str(r.get("tag"))] = by.get(str(r.get("tag")), 0) + 1
                for tag, k in sorted(by.items()):
                    out.append(Finding(sec, _("{n} row(s) of {section} on {tag}").format(n=k, section=sec, tag=tag), _("deleted with the object")))
                if apply:
                    self.undo["rows"][sec] = hit
                    self.ctrl[sec] = [r for r in rows if not (isinstance(r, dict) and self._is(r.get("tag")))]
                self._touch("ctrl", apply)
        states = self.ctrl.get("equipment_states")             # 0.15.19: the plant states an equipment goes through
        if isinstance(states, list):
            hit = [r for r in states if isinstance(r, dict) and ((r.get("equipment") is not None and str(r["equipment"]) in self.equipment_ids)
                                                                 or (r.get("typical") and str(r["typical"]) in self.typical_codes))]
            for r in hit:
                ref = f"#{r['equipment']}" if r.get("equipment") is not None else r.get("typical")
                out.append(Finding("states", _("control: plant states of {ref} ({states})").format(ref=ref, states=", ".join(map(str, r.get("states") or []))),
                                   _("deleted with it")))
            if hit:
                if apply:
                    self.undo["states"] = hit
                    self.ctrl["equipment_states"] = [r for r in states if not any(r is h for h in hit)]
                self._touch("ctrl", apply)
        conns = self.ctrl.get("connections")
        if isinstance(conns, list):
            hit = [r for r in conns if isinstance(r, dict) and (self._end(r.get("from")) or self._end(r.get("to")))]
            for r in hit:
                out.append(Finding("connection", _("connection {frm} → {to}").format(frm=r.get("from"), to=r.get("to")), _("removed, the other end is orphan")))
            if hit:
                if apply:
                    self.undo["connections"] = hit
                    self.ctrl["connections"] = [r for r in conns if not any(r is h for h in hit)]
                self._touch("ctrl", apply)
        ids = self._all_ids()
        if ids:
            token = re.compile(r"(?<![\w.])(" + "|".join(re.escape(i) for i in sorted(ids, key=len, reverse=True)) + r")(?![\w])")
            for il in self.ctrl.get("interlocks") or []:
                if not isinstance(il, dict):
                    continue
                if self._is(il.get("target")):
                    out.append(Finding("interlock", _("interlock {code}: its target is {ref}").format(code=il.get("code"), ref=il["target"]),
                                       _("not touched — delete the interlock or give it another target"), False))
                elif token.search(str(il.get("logic") or "")):
                    out.append(Finding("interlock", _("interlock {code}: its logic uses {ref}").format(code=il.get("code"), ref=token.search(str(il["logic"]))[1]),
                                       _("not touched — correct the logic"), False))

    def _streams(self, out: list, apply: bool) -> None:
        """0.15.3: like a line — the stream stays with its number and recorded values, the end on the deleted equipment becomes open.
        0.15.19: a stream whose two ends go (both on deleted equipment, or one deleted and the other open already) is deleted with
        its balance values and compositions, and so is a stream deleted on its own; a line that names it loses its 'stream'."""
        if not self.equipment_ids and not self.stream_numbers:
            return
        streams = self.pfd.get("streams", []) or []
        gone_nums = []
        for s in streams:
            if not isinstance(s, dict):
                continue
            num = str(s.get("number"))
            sides = [side for side in ("from", "to") if str(s.get(side)) in self.equipment_ids]
            whole = num in self.stream_numbers or (sides and all(str(s.get(x)) in self.equipment_ids or is_open(s.get(x)) for x in ("from", "to")))
            if whole:
                gone_nums.append(num)
                if num not in self.stream_numbers:
                    out.append(Finding("stream", _("PFD stream {number} {name}: {frm} → {to}").format(number=s.get("number"), name=s.get("name") or "",
                                                                                                   frm=s.get("from"), to=s.get("to")),
                                       _("both its ends go: deleted with it, with its balance values and compositions")))
                vals = (self.bal.get("streams") or {}).get(num) if isinstance(self.bal.get("streams"), dict) else None
                if vals:
                    out.append(Finding("balance", _("balance: values of stream {number} ({cases})").format(number=num, cases=", ".join(map(str, vals))),
                                       _("deleted with the stream")))
                if apply:
                    if num in self.stream_numbers:          # the stream itself is the record of the trash: only its values here
                        if vals:
                            self.undo.setdefault("values", {})[num] = copy.deepcopy(vals)
                    else:
                        self.undo.setdefault("streams_gone", []).append({"record": copy.deepcopy(s), "values": copy.deepcopy(vals) if vals else None})
                    s["_gone"] = True
                    if vals:
                        del self.bal["streams"][num]
                        self.changed.add("bal")
                self._touch("pfd", apply)
                continue
            for side in sides:
                out.append(Finding("stream", _("PFD stream {number} {name}: {side} #{ref}").format(number=s.get("number"), name=s.get("name") or "",
                                                                                                side=side, ref=s.get(side)),
                                   _("the stream stays, this end becomes open (orphan)")))
                if apply:
                    self.undo.setdefault("streams", []).append({"number": s.get("number"), "side": side, "ref": s[side]})
                    s[side] = OPEN_END
                self._touch("pfd", apply)
        if apply and gone_nums:
            self.pfd["streams"] = [s for s in streams if not (isinstance(s, dict) and s.get("_gone"))]
        if gone_nums:
            self._stream_refs(set(gone_nums), out, apply)

    def _stream_refs(self, nums: set, out: list, apply: bool) -> None:
        """A piping line that names a stream that goes (its 'stream' field): cleared, the line stays."""
        for n, ln in enumerate(self.piping.get("lines", []) or []):
            if isinstance(ln, dict) and not ln.get("_gone") and ln.get("stream") is not None and str(ln["stream"]) in nums:
                out.append(Finding("line", _("{line}: stream {number}").format(line=self._line_name(n, ln), number=ln["stream"]),
                                   _("the line stays, its 'stream' is cleared")))
                if apply:
                    self.undo.setdefault("stream_refs", []).append({"line": self.line_key(ln), "stream": ln["stream"]})
                    del ln["stream"]
                self._touch("piping", apply)

    def _balance(self, out: list, apply: bool) -> None:
        """0.15.19: the utility consumptions of a deleted equipment (balance model, by equipment id) go with it."""
        cons = self.bal.get("consumptions")
        if not isinstance(cons, dict) or not self.equipment_ids:
            return
        for eid in sorted(set(map(str, cons)) & self.equipment_ids, key=lambda x: (len(x), x)):
            key = next(k for k in cons if str(k) == eid)
            out.append(Finding("balance", _("balance: consumptions of #{id} ({cases})").format(id=eid, cases=", ".join(map(str, cons[key] or {}))),
                               _("deleted with it")))
            if apply:
                self.undo.setdefault("consumptions", {})[eid] = cons.pop(key)
            self._touch("bal", apply)

    def _sheets(self, out: list, apply: bool) -> None:
        """0.15.19: the blocks of a deleted equipment on the P&ID sheets, the TYP sheets of a deleted typical; the lines deleted on
        their own (add_line). A sheet left empty is removed by the next Load of the piping model."""
        for s in self.piping.get("sheets") or []:
            if not isinstance(s, dict):
                continue
            hit = [b for b in s.get("blocks") or [] if isinstance(b, dict) and str(b.get("equipment")) in self.equipment_ids]
            for b in hit:
                out.append(Finding("sheet", _("P&ID sheet {sheet}: equipment #{id}").format(sheet=s.get("drawing_no") or s.get("id"), id=b.get("equipment")),
                                   _("taken off the sheet (a sheet left empty is removed)")))
            if hit:
                if apply:
                    self.undo.setdefault("sheet_blocks", []).extend({"sheet": s.get("id"), "block": b} for b in hit)
                    s["blocks"] = [b for b in s.get("blocks") or [] if not any(b is h for h in hit)]
                self._touch("piping", apply)
        ts = self.piping.get("typical_sheets")
        if isinstance(ts, dict):
            for code in sorted(set(ts) & self.typical_codes):
                out.append(Finding("sheet", _("TYP sheets of {typical}").format(typical=code), _("deleted with the typical")))
                if apply:
                    self.undo.setdefault("typical_sheets", {})[code] = ts.pop(code)
                self._touch("piping", apply)
        if apply:
            self._drop_gone_lines()
            if self.lines_gone:
                lines = self.piping.get("lines") or []
                self.piping["lines"] = [x for x in lines if not any(x is g for g in self.lines_gone)]
                self.changed.add("piping")


def is_open(ref) -> bool:
    return str(ref or "").strip().lower() == OPEN_END


def remove_state(ctrl: dict, code: str) -> tuple[dict, dict, list[str]]:
    """0.16.20: a plant state taken out of the control model (in place) with every row that names it: its setpoints, alarms, thresholds, its
    place in the states of the equipment and typicals, the 'next_state' of the thresholds that lead to it. An interlock is a logic and
    is not rewritten: one that reads the state must be changed first (ValueError); one that reads an alarm or a threshold left without
    rows is said. Returns (the record, what Restore puts back, the changes in words)."""
    from .control import logic_structure
    terms = [(str(r.get("code")), t) for r in ctrl.get("interlocks") or [] if isinstance(r, dict) for g in logic_structure(str(r.get("logic") or "")) for t in g["terms"]]
    used = sorted({il for il, t in terms if t["kind"] == "state" and code in (t["object"], t["code"])})
    if used:
        raise ValueError(_("plant state {code}: the logic of {list} reads it (state:{code}) and a logic is not rewritten by a program — change it "
                           "(interlock_set) or delete the interlock (control_row_delete) first").format(code=code, list=", ".join(used)))
    at = next(i for i, s in enumerate(ctrl["states"]) if isinstance(s, dict) and s.get("code") == code)
    record = ctrl["states"].pop(at)
    changes, undo, gone = [_("plant state {code} {name}: deleted").format(code=code, name=record.get("name") or "")], {}, []
    for sec, what, key in (("setpoints", _("setpoint"), None), ("alarms", _("alarm"), "type"), ("thresholds", _("threshold"), "code")):
        hit = [r for r in ctrl.get(sec) or [] if isinstance(r, dict) and r.get("state") == code]
        if hit:
            undo.setdefault("rows", {})[sec] = hit
            ctrl[sec] = [r for r in ctrl[sec] if not any(r is h for h in hit)]
        for r in hit:
            row = " / ".join(str(x) for x in (r.get("tag"), code, r.get(key) if key else None) if x)
            changes.append(_("{what} {row}: deleted with it").format(what=what, row=row))
            if key:
                gone.append((sec, str(r.get("tag")), str(r.get(key))))
    for r in ctrl.get("thresholds") or []:
        if isinstance(r, dict) and r.get("next_state") == code:
            undo.setdefault("next_states", []).append({"tag": r.get("tag"), "state": r.get("state"), "code": r.get("code"), "next_state": code})
            del r["next_state"]
            changes.append(_("threshold {row}: it led to {code} — the row stays, without a next state").format(
                row=" / ".join(str(r.get(k)) for k in ("tag", "state", "code")), code=code))
    keep = []
    for r in ctrl.get("equipment_states") or []:
        if not isinstance(r, dict) or code not in (r.get("states") or []):
            keep.append(r)
            continue
        ref = r.get("typical") or f"#{r.get('equipment')}"
        left = [s for s in r["states"] if s != code]
        undo.setdefault("state_lists", []).append({"equipment": r.get("equipment"), "typical": r.get("typical"), "at": r["states"].index(code), "code": code,
                                                   "row": None if left else dict(r)})
        if left:
            r["states"] = left
            keep.append(r)
            changes.append(_("plant states of {ref}: {list} stay").format(ref=ref, list=", ".join(left)))
        else:
            changes.append(_("plant states of {ref}: none is left, the row goes").format(ref=ref))
    if undo.get("state_lists"):
        ctrl["equipment_states"] = keep
    for sec, tag, key in dict.fromkeys(gone):
        if any(isinstance(r, dict) and r.get("tag") == tag and str(r.get("type" if sec == "alarms" else "code")) == key for r in ctrl.get(sec) or []):
            continue
        for il in sorted({il for il, t in terms if (t["object"], t["code"]) == (tag, key)}):
            changes.append(_("interlock {code}: {ref} — no row of it is left; the interlock is NOT touched: correct it by hand afterwards").format(code=il, ref=f"{tag}.{key}"))
    return record, undo, changes


TRASH = "_trash"            # key of the PFD model file: the records deleted from the dashboard, newest last (0.13.13)
TRASH_MAX = 50


class Trash:
    """0.13.13: what was deleted from the dashboard, kept in the PFD model file so that it can be put back: the record itself and
    what Removal.apply() took away for it. Restore puts back what still fits — the record (its tag comes back at the Load: same
    class and name in the same equipment), the ends of the lines and of the PFD streams that are still open, the control rows, 'drives' and 'mounted_on'
    of the other objects — and says what it could not. In-line places and taps are not put back.
    0.15.19: also the balance (consumptions, values and compositions of the streams that went), the plant states, the P&ID sheet
    blocks, the lines of a deleted typical; a PFD stream or a piping line deleted on its own; what Clean orphans took away."""

    def __init__(self, pfd: dict, piping: dict, ctrl: dict, bal: dict | None = None):
        self.pfd, self.piping, self.ctrl = pfd, piping, ctrl
        self.bal = bal if bal is not None else {}

    def entries(self) -> list[dict]:
        return [e for e in self.pfd.get(TRASH) or [] if isinstance(e, dict)]

    def put(self, what: str, section: str, parent: dict, record: dict, undo: dict, when: str, who: str | None) -> None:
        """section: 'equipment' / 'typicals' / 'streams' (PFD) / 'lines' (piping) (the whole record), 'sub' / 'tsub' (an item of
        `parent`), 'orphans' (no record: what Clean orphans took away, all in `undo`), 'states' (a plant state, control model: remove_state)."""
        key = {"sub": {"equipment": parent.get("id")}, "tsub": {"typical": parent.get("code")}, "tports": {"typical": parent.get("code")}}.get(section, {})
        rows = self.pfd.setdefault(TRASH, [])
        rows.append({"what": what, "date": when, "by": who or "", "section": section, "parent": key, "record": record, "undo": undo})
        del rows[:-TRASH_MAX]

    def _parent(self, e: dict) -> list | None:
        if e["section"] == "sub":
            eq = next((x for x in self.pfd.get("equipment", []) or [] if x.get("id") == e["parent"].get("equipment") and not x.get("typical")), None)
            return eq.setdefault("sub", []) if eq is not None else None
        if e["section"] in ("tsub", "tports"):                 # 0.15.38: a port of a typical
            ty = next((x for x in self.pfd.get("typicals", []) or [] if x.get("code") == e["parent"].get("typical")), None)
            return ty.setdefault("sub" if e["section"] == "tsub" else "ports", []) if ty is not None else None
        if e["section"] == "lines":
            return self.piping.setdefault("lines", [])
        if e["section"] == "orphans":
            return []
        if e["section"] == "states":                            # 0.16.20: a plant state (control model)
            return self.ctrl.setdefault("states", [])
        return self.pfd.setdefault(e["section"], [])

    @staticmethod
    def lost(e: dict) -> list[str]:
        """0.15.42: what a deleted entry would take with it for good when it leaves the trash: the record, and what went with it."""
        rec, undo = e.get("record") or {}, e.get("undo") or {}
        out = [_("{what} — it can no longer be restored").format(what=e.get("what") or "?")]
        if undo.get("ends"):
            out.append(_("the ends of {n} line(s): they stay open").format(n=len(undo["ends"])))
        if undo.get("rows"):
            out.append(_("{n} control row(s) (setpoints, alarms, thresholds…)").format(n=sum(len(v) for v in undo["rows"].values())))
        if undo.get("connections"):
            out.append(_("{n} signal / power connection(s)").format(n=len(undo["connections"])))
        if undo.get("lines_gone"):
            out.append(_("{n} line(s) of the typical").format(n=len(undo["lines_gone"])))
        if undo.get("streams_gone") or undo.get("values"):
            out.append(_("{n} PFD stream(s) and their balance values").format(n=len(undo.get("streams_gone") or []) + len(undo.get("values") or {})))
        if undo.get("consumptions"):
            out.append(_("the consumptions of {n} equipment").format(n=len(undo["consumptions"])))
        if undo.get("states") or undo.get("state_lists"):
            out.append(_("plant states"))
        if rec.get("tag") or rec.get("tags"):
            out.append(_("its tags stay retired: they are never given again"))
        return out

    def purge(self, index: int, what: str | None = None) -> dict:
        """0.15.42 (point 33 of the list): the entry leaves the
        trash for good. `what` (the text of the entry seen by the person) must still match: the list may have changed since."""
        rows = self.pfd.get(TRASH) or []
        if not 0 <= index < len(rows):
            raise IndexError(index)
        e = rows[index]
        if what is not None and e.get("what") != what:
            raise ValueError(_("the trash changed in the meantime: look at it again"))
        del rows[index]
        if not rows:
            self.pfd.pop(TRASH, None)
        return e

    def restore(self, index: int) -> tuple[set, list[str]]:
        """Puts entry `index` back. Returns (model keys changed, notes on what was not put back). ValueError when it cannot be."""
        rows = self.pfd.get(TRASH) or []
        e = rows[index]
        rec, where = e["record"], self._parent(e)
        if where is None:
            raise ValueError(_("{what}: the equipment or typical it belonged to is no longer in the model — restore that first").format(what=e["what"]))
        if e["section"] in ("sub", "tsub"):
            same = [x for x in where if x.get("class") == rec.get("class") and (x.get("name") == rec.get("name") or (rec.get("role") and x.get("role") == rec.get("role")))]
        elif e["section"] == "equipment":
            same = [x for x in where if x.get("id") is not None and x.get("id") == rec.get("id")]
        elif e["section"] == "streams":
            same = [x for x in where if isinstance(x, dict) and str(x.get("number")) == str(rec.get("number"))]
        elif e["section"] == "lines":
            same = [x for x in where if isinstance(x, dict) and rec.get("number") is not None and str(x.get("number")) == str(rec.get("number"))]
        elif e["section"] == "orphans":
            same = []
        else:
            same = [x for x in where if x.get("code") == rec.get("code")]
        if same:
            raise ValueError(_("{what}: an object with the same class and name (or the same id / code) is in the model again — nothing to restore").format(what=e["what"]))
        changed, notes = {"pfd"}, []
        if e["section"] == "lines":
            where.append(rec)
            changed.add("piping")
        elif e["section"] != "orphans":
            where.append(rec)
            if e["section"] == "states":
                changed.add("ctrl")
        undo = e.get("undo") or {}
        changed |= self._restore_more(undo, notes)
        lines = self.piping.get("lines", []) or []
        for u in undo.get("ends", []):
            ln = next((x for x in lines if isinstance(x, dict) and Removal.line_key(x) == u["line"]), None)
            if ln is not None and str(ln.get(u["side"]) or "").strip().lower() == OPEN_END:
                ln[u["side"]] = u["ref"]
                changed.add("piping")
            else:
                notes.append(_("the line that ended at {ref} has another end now (or is gone)").format(ref=u["ref"]))
        streams = self.pfd.get("streams", []) or []
        for u in undo.get("streams", []):            # 0.15.3
            st = next((x for x in streams if isinstance(x, dict) and str(x.get("number")) == str(u["number"])), None)
            if st is not None and str(st.get(u["side"]) or "").strip().lower() == OPEN_END:
                st[u["side"]] = u["ref"]
            else:
                notes.append(_("stream {number} has another '{side}' end now (or is gone)").format(number=u["number"], side=u["side"]))
        for sec, old in (undo.get("rows") or {}).items():
            have = self.ctrl.setdefault(sec, [])
            add = [r for r in old if r not in have]
            if add:
                have.extend(add)
                changed.add("ctrl")
        conns = self.ctrl.get("connections")
        for r in undo.get("connections", []):
            if conns is None:
                conns = self.ctrl.setdefault("connections", [])
            if r not in conns:
                conns.append(r)
                changed.add("ctrl")
        groups = [(x.get("name") or "?", x.get("sub") or []) for x in self.pfd.get("equipment", []) or []]
        groups += [(x.get("code") or "?", x.get("sub") or []) for x in self.pfd.get("typicals", []) or []]
        for u in undo.get("fields", []):
            it = next((i for owner, items in groups if owner == u["owner"] for i in items
                       if u["item"] in (i.get("tag"), i.get("role"), i.get("name"))), None)
            if it is not None and not it.get(u["key"]):
                it[u["key"]] = u["value"]
            else:
                notes.append(_("'{key}' of {item} was not put back").format(key=u["key"], item=u["item"]))
        for u in undo.get("calc_sources", []):                  # 0.15.76 (point 65)
            it = next((i for owner, items in groups if owner == u["owner"] for i in items
                       if u["item"] in (i.get("tag"), i.get("role"), i.get("name"))), None)
            inp = next((x for x in (it.get("inputs") or []) if isinstance(x, dict) and x.get("alias") == u["alias"]), None) if it else None
            if inp is not None and not inp.get("source"):
                inp["source"] = u["value"]
            else:
                notes.append(_("the source of input {alias} of {item} was not put back").format(alias=u["alias"], item=u["item"]))
        del rows[index]
        if not rows:
            self.pfd.pop(TRASH, None)
        return changed, notes

    def _restore_more(self, undo: dict, notes: list) -> set:
        """0.15.19: what went with it besides the PFD, piping and control references of before: the lines of a deleted typical, the
        streams whose two ends went (with their balance values), the balance, the plant states, the sheet blocks. Put back where
        nothing took its place; the rest is listed in `notes`."""
        changed = set()
        lines = self.piping.setdefault("lines", []) if undo.get("lines_gone") else (self.piping.get("lines") or [])
        for ln in undo.get("lines_gone", []):
            lines.append(ln)
            changed.add("piping")
        for u in undo.get("header_tees", []):                    # 0.15.86: the tee of a header rule, and the header cut again by it
            eq = next((e for e in self.pfd.get("equipment", []) or [] if isinstance(e, dict) and str(e.get("id")) == str(u.get("equipment"))), None)
            if eq is None:
                notes.append(_("the tee {tee}: its equipment is gone").format(tee=(u.get("record") or {}).get("tag") or "?"))
                continue
            if not any(isinstance(x, dict) and x.get("rule") == (u.get("record") or {}).get("rule") and x.get("class") == "TEE" for x in eq.get("sub") or []):
                eq.setdefault("sub", []).append(u["record"])
                changed.add("pfd")
            if u.get("line"):
                ln = next((x for x in lines if isinstance(x, dict) and Removal.line_key(x) == u["line"]), None)
                if ln is not None and str(ln.get("from") or "") == str(u.get("joined") or ""):
                    ln["from"] = u["at"]
                    changed.add("piping")
                else:
                    notes.append(_("the header was changed after: the tee {tee} is back, its pieces of line are to check").format(tee=u["record"].get("tag") or "?"))
        streams = self.pfd.setdefault("streams", []) if undo.get("streams_gone") else (self.pfd.get("streams") or [])
        for g in undo.get("streams_gone", []):
            rec = g.get("record") or {}
            if any(isinstance(x, dict) and str(x.get("number")) == str(rec.get("number")) for x in streams):
                notes.append(_("stream {number}: another stream has its number now").format(number=rec.get("number")))
                continue
            streams.append(rec)
            changed.add("pfd")
            if g.get("values"):
                self._put_values(str(rec.get("number")), g["values"], notes, changed)
        for num, vals in (undo.get("values") or {}).items():
            self._put_values(str(num), vals, notes, changed)
        for u in undo.get("stream_refs", []):
            ln = next((x for x in self.piping.get("lines") or [] if isinstance(x, dict) and Removal.line_key(x) == u["line"]), None)
            if ln is not None and not ln.get("stream"):
                ln["stream"] = u["stream"]
                changed.add("piping")
            else:
                notes.append(_("the line that named stream {number} is gone or names another stream").format(number=u["stream"]))
        cons = undo.get("consumptions") or {}
        if cons:
            have = self.bal.setdefault("consumptions", {})
            for eid, data in cons.items():
                if str(eid) in map(str, have):
                    notes.append(_("balance: equipment #{id} has consumptions again — the old ones were not put back").format(id=eid))
                    continue
                have[str(eid)] = data
                changed.add("bal")
        if undo.get("states"):
            have = self.ctrl.setdefault("equipment_states", [])
            for r in undo["states"]:
                if any(isinstance(x, dict) and x.get("equipment") == r.get("equipment") and x.get("typical") == r.get("typical") for x in have):
                    notes.append(_("plant states of {ref}: given again in the meantime").format(ref=r.get("typical") or f"#{r.get('equipment')}"))
                    continue
                have.append(r)
                changed.add("ctrl")
        for u in undo.get("state_lists", []):                   # 0.16.20: a plant state goes back into the lists it was in
            have = self.ctrl.setdefault("equipment_states", [])
            r = next((x for x in have if isinstance(x, dict) and x.get("equipment") == u.get("equipment") and x.get("typical") == u.get("typical")), None)
            if r is None and u.get("row"):
                have.append(u["row"])
            elif r is not None and u["code"] not in (r.get("states") or []):
                r["states"] = list(r.get("states") or [])
                r["states"].insert(min(int(u.get("at") or 0), len(r["states"])), u["code"])
            elif r is None:
                notes.append(_("plant states of {ref}: it has none any more").format(ref=u.get("typical") or f"#{u.get('equipment')}"))
                continue
            changed.add("ctrl")
        for u in undo.get("next_states", []):
            r = next((x for x in self.ctrl.get("thresholds") or [] if isinstance(x, dict) and all(x.get(k) == u.get(k) for k in ("tag", "state", "code"))), None)
            if r is not None and not r.get("next_state"):
                r["next_state"] = u["next_state"]
                changed.add("ctrl")
            else:
                notes.append(_("the threshold {row} is gone or leads to another state now").format(row=" / ".join(str(u.get(k)) for k in ("tag", "state", "code"))))
        placed = {(str(b.get("equipment")), str(b.get("part") or 1)) for sh in self.piping.get("sheets") or [] if isinstance(sh, dict)
                  for b in sh.get("blocks") or [] if isinstance(b, dict)}
        for u in undo.get("sheet_blocks", []):
            sh = next((x for x in self.piping.get("sheets") or [] if isinstance(x, dict) and x.get("id") == u["sheet"]), None)
            b = u["block"]
            if sh is not None and (str(b.get("equipment")), str(b.get("part") or 1)) not in placed:
                sh.setdefault("blocks", []).append(b)
                changed.add("piping")
            # else: the Load gives the equipment a sheet of its own
        for code, v in (undo.get("typical_sheets") or {}).items():
            ts = self.piping.setdefault("typical_sheets", {})
            if code not in ts:
                ts[code] = v
                changed.add("piping")
        return changed

    def _put_values(self, num: str, vals: dict, notes: list, changed: set) -> None:
        have = self.bal.setdefault("streams", {})
        if num in map(str, have):
            notes.append(_("balance: stream {number} has values again — the old ones were not put back").format(number=num))
            return
        have[num] = vals
        changed.add("bal")


def rename_port(pfd: dict, piping: dict, ctrl: dict, code: str, old: str, new: str) -> set:
    """0.15.38: a port of the typical `code` got another code (HW -> HWR): the lines of the typical ('port:HW'), the lines of the plant
    at its instances ('<id>:HW'), the connections ('CODE.port:HW', '<id>:HW') follow (the typical remembers the old code in
    'renamed_ports', see renamed_ports(), for the drawing). Returns the model keys changed."""
    eids = {str(e.get("id")) for e in pfd.get("equipment", []) or [] if isinstance(e, dict) and e.get("typical") == code and e.get("id") is not None}
    outside = {f"{i}:{old}": f"{i}:{new}" for i in eids}
    changed = set()
    for ln in piping.get("lines", []) or []:
        if not isinstance(ln, dict):
            continue
        for side in ("from", "to"):
            v = str(ln.get(side) or "").strip()
            if ln.get("typical") == code and v == f"port:{old}":
                ln[side] = f"port:{new}"
                changed.add("piping")
            elif not ln.get("typical") and v in outside:
                ln[side] = outside[v]
                changed.add("piping")
    for r in ctrl.get("connections") or []:
        for side in ("from", "to"):
            v = str(r.get(side) or "").strip() if isinstance(r, dict) else ""
            if v == f"{code}.port:{old}":
                r[side] = f"{code}.port:{new}"
                changed.add("ctrl")
            elif v in outside:
                r[side] = outside[v]
                changed.add("ctrl")
    old_mark, new_mark = f"{code}.{old}#", f"{code}.{new}#"         # 0.15.91: the marks of what a rule made (nozzle_each, header)

    def remark(rec: dict, key: str) -> bool:
        v = str(rec.get(key) or "")
        if v.startswith(old_mark):
            rec[key] = new_mark + v[len(old_mark):]
            return True
        return False
    for ln in piping.get("lines", []) or []:
        if isinstance(ln, dict) and (remark(ln, "rule") | remark(ln, "header_of")):
            changed.add("piping")
    for e in pfd.get("equipment", []) or []:
        if not isinstance(e, dict) or e.get("typical"):
            continue
        for s_ in e.get("sub") or []:
            if not isinstance(s_, dict):
                continue
            if remark(s_, "rule"):                                     # a tee of a header rule
                changed.add("pfd")
            for c in s_.get("components") or []:
                if isinstance(c, dict) and remark(c, "rule"):           # a nozzle of a nozzle_each rule
                    changed.add("pfd")
    for t in pfd.get("typicals", []) or []:            # 0.15.76 (point 65): the inputs of the CALCs of the typical that read the port
        if not isinstance(t, dict) or t.get("code") != code:
            continue
        for s_ in t.get("sub") or []:
            for i in (s_.get("inputs") or []) if isinstance(s_, dict) else []:
                if isinstance(i, dict) and str(i.get("source") or "").strip() == f"port:{old}":
                    i["source"] = f"port:{new}"
                    changed.add("pfd")
            if isinstance(s_, dict) and str(s_.get("pv") or "").strip() == f"port:{old}":      # 0.15.77: the pv of a LOOP
                s_["pv"] = f"port:{new}"
                changed.add("pfd")
    return changed


def renamed_ports(before: dict | None, renamed: dict, codes: set) -> dict:
    """0.15.38: the old codes of the ports of a typical -> their code now, kept in the typical ('renamed_ports') for the drawing:
    HW -> HWR, then HWR -> HWS gives HW -> HWS; a code that is a port again (a new port named HW) leaves the map."""
    mapping = dict(before or {})
    for old, new in renamed.items():
        mapping = {k: (new if v == old else v) for k, v in mapping.items()}
        mapping[old] = new
    return {k: v for k, v in mapping.items() if k != v and k not in codes}


def rename_component(pfd: dict, piping: dict, ctrl: dict, ids: set, old: str, new: str) -> set:
    """0.13.18: a component of an item got another name (N3 -> N5): what names it follows. Returns the model keys changed."""
    refs = {f"{i}:{old}": f"{i}:{new}" for i in ids}
    changed = set()
    for ln in piping.get("lines", []) or []:
        for side in ("from", "to"):
            if isinstance(ln, dict) and str(ln.get(side) or "") in refs:
                ln[side] = refs[str(ln[side])]
                changed.add("piping")
    for group in (pfd.get("equipment", []) or []) + (pfd.get("typicals", []) or []):
        for it in group.get("sub") or []:
            if isinstance(it, dict) and str(it.get("mounted_on") or "") in refs:
                it["mounted_on"] = refs[str(it["mounted_on"])]
                changed.add("pfd")
    for r in ctrl.get("connections") or []:
        for side in ("from", "to"):
            if isinstance(r, dict) and str(r.get(side) or "") in refs:
                r[side] = refs[str(r[side])]
                changed.add("ctrl")
    return changed


class Orphans:
    """0.15.19: what the model files still name although it is gone — an equipment, an instance or a stream deleted with an older
    program, or a file changed by hand. find() lists it, apply() takes it away into `undo` (the same shape as Removal's: Trash puts
    it back). Clean orphans asks for confirmation with the list first; nothing goes without passing through the trash.

        balance: consumptions of an equipment id that is not in the PFD model
        balance: values and compositions of a stream number that is not in the PFD model
        PFD: a stream with both ends open (the decision of 0.15.19: a stream whose two ends went is deleted) — with its values
        piping: a line whose 'stream' names a stream that is not in the PFD model
        control: plant states of an equipment id or a typical that is not in the PFD model
        control: setpoints, alarms, thresholds on a tag that no object has (only when the PFD file records the tags, 0.12.5)

    live_tags: tags known elsewhere (the active tags of the database), added to those of the PFD file."""

    def __init__(self, pfd: dict, piping: dict, ctrl: dict, bal: dict, live_tags: set | None = None):
        self.pfd, self.piping, self.ctrl, self.bal = pfd, piping, ctrl, bal
        self.live_tags = {str(t) for t in live_tags or ()}
        self.undo: dict = {}
        self.changed: set[str] = set()

    def _ids(self) -> tuple[set, set]:
        eids = {str(e.get("id")) for e in self.pfd.get("equipment", []) or [] if isinstance(e, dict) and e.get("id") is not None}
        typs = {str(t.get("code")) for t in self.pfd.get("typicals", []) or [] if isinstance(t, dict) and t.get("code")}
        return eids, typs

    def _tags(self) -> set | None:
        if not self.pfd.get("_identities"):
            return None                          # a file that does not record the tags: no judgement on the control rows
        tags = set(self.live_tags)
        for e in self.pfd.get("equipment", []) or []:
            if not isinstance(e, dict):
                continue
            tags |= {str(t) for t in (e.get("tags") or {}).values() if t}
            tags |= {str(s.get("tag")) for s in e.get("sub") or [] if isinstance(s, dict) and s.get("tag")}
        for t in self.pfd.get("typicals", []) or []:
            if isinstance(t, dict):
                tags |= {f"{t.get('code')}.{s.get('role')}" for s in t.get("sub") or [] if isinstance(s, dict) and s.get("role")}
        return tags

    def find(self) -> list[Finding]:
        return self._walk(False)

    def apply(self) -> list[Finding]:
        return self._walk(True)

    def _walk(self, apply: bool) -> list[Finding]:
        out: list[Finding] = []
        eids, typs = self._ids()
        cons = self.bal.get("consumptions")
        if isinstance(cons, dict):
            for k in sorted((k for k in list(cons) if str(k) not in eids), key=lambda x: (len(str(x)), str(x))):
                out.append(Finding("balance", _("balance: consumptions of #{id} ({cases})").format(id=k, cases=", ".join(map(str, cons[k] or {}))),
                                   _("equipment #{id} is not in the PFD model").format(id=k)))
                if apply:
                    self.undo.setdefault("consumptions", {})[str(k)] = cons.pop(k)
                    self.changed.add("bal")
        streams = self.pfd.get("streams", []) or []
        dead = [s for s in streams if isinstance(s, dict) and is_open(s.get("from")) and is_open(s.get("to"))]
        vals = self.bal.get("streams") if isinstance(self.bal.get("streams"), dict) else {}
        for s in dead:
            num = str(s.get("number"))
            out.append(Finding("stream", _("PFD stream {number} {name}: open → open").format(number=num, name=s.get("name") or ""),
                               _("both its ends are open: deleted, with its balance values")))
            if apply:
                v = vals.pop(num, None) if vals else None
                self.undo.setdefault("streams_gone", []).append({"record": copy.deepcopy(s), "values": v})
                self.changed.add("pfd")
                if v is not None:
                    self.changed.add("bal")
        if apply and dead:
            self.pfd["streams"] = [s for s in streams if not any(s is d for d in dead)]
        live_nums = {str(s.get("number")) for s in streams if isinstance(s, dict) and not any(s is d for d in dead)}
        for num in sorted((k for k in list(vals) if str(k) not in live_nums and str(k) not in {str(d.get("number")) for d in dead}), key=str):
            out.append(Finding("balance", _("balance: values of stream {number} ({cases})").format(number=num, cases=", ".join(map(str, vals[num] or {}))),
                               _("stream {number} is not in the PFD model").format(number=num)))
            if apply:
                self.undo.setdefault("values", {})[str(num)] = vals.pop(num)
                self.changed.add("bal")
        for n, ln in enumerate(self.piping.get("lines", []) or []):
            if isinstance(ln, dict) and ln.get("stream") not in (None, "") and str(ln["stream"]) not in live_nums:
                out.append(Finding("line", _("{line}: stream {number}").format(line=Removal._line_name(n, ln), number=ln["stream"]),
                                   _("stream {number} is not in the PFD model: 'stream' cleared").format(number=ln["stream"])))
                if apply:
                    self.undo.setdefault("stream_refs", []).append({"line": Removal.line_key(ln), "stream": ln["stream"]})
                    del ln["stream"]
                    self.changed.add("piping")
        states = self.ctrl.get("equipment_states")
        if isinstance(states, list):
            hit = [r for r in states if isinstance(r, dict) and ((r.get("equipment") is not None and str(r["equipment"]) not in eids)
                                                                 or (r.get("typical") and str(r["typical"]) not in typs))]
            for r in hit:
                ref = r.get("typical") or f"#{r.get('equipment')}"
                out.append(Finding("states", _("control: plant states of {ref} ({states})").format(ref=ref, states=", ".join(map(str, r.get("states") or []))),
                                   _("{ref} is not in the PFD model").format(ref=ref)))
            if apply and hit:
                self.undo["states"] = hit
                self.ctrl["equipment_states"] = [r for r in states if not any(r is h for h in hit)]
                self.changed.add("ctrl")
        tags = self._tags()
        if tags is not None:
            for sec in ROWS:
                rows = self.ctrl.get(sec)
                if not isinstance(rows, list):
                    continue
                hit = [r for r in rows if isinstance(r, dict) and r.get("tag") and str(r["tag"]) not in tags]
                by: dict = {}
                for r in hit:
                    by[str(r["tag"])] = by.get(str(r["tag"]), 0) + 1
                for tag, k in sorted(by.items()):
                    out.append(Finding(sec, _("{n} row(s) of {section} on {tag}").format(n=k, section=sec, tag=tag), _("no object has the tag {tag}").format(tag=tag)))
                if apply and hit:
                    self.undo.setdefault("rows", {})[sec] = hit
                    self.ctrl[sec] = [r for r in rows if not any(r is h for h in hit)]
                    self.changed.add("ctrl")
        return out


def live_tags(db) -> set:
    """The active tags of the database (Orphans: a tag the PFD file does not write yet still counts)."""
    try:
        return {r["tag15p"] for r in db.rows("SELECT tag15p FROM v_tag WHERE status = 'active'")}
    except Exception:          # noqa: BLE001 — a database not created yet
        return set()
