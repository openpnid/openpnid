"""0.14.2 — the sheets of the P&ID: which equipment is drawn on which sheet, and in which format.

Model (03_schematics/pid/piping_model.json — written by the dashboard tab Sheets and by the operation sheets_edit, completed
by the Load of the piping model, which writes back what it decided):

    "sheets": [
      {"id": "pid-30010", "drawing_no": "15P-DRY-30010-PID-001", "format": "A3", "title": "",
       "blocks": [{"equipment": 1}, {"equipment": 3, "part": 1}]}          an equipment (its id), or a part of an instance
    ],
    "sheet_next": 4,                                                       the counter of the sheets made by the program
    "typical_sheets": {"EVAP_TRAIN": [{"format": "A3", "drawing_no": "15P-DRY-TYP-EVAP_TRAIN"},
                                      {"format": "A2", "drawing_no": "15P-DRY-TYP-EVAP_TRAIN-2", "roles": ["separator"]}]}

Rules:
  * one sheet = one page of the P&ID drawing, in a format from A4 to A0 (landscape), A3 by default;
  * an equipment that is on no sheet gets a sheet of its own (one equipment per sheet is the default); sheets mix equipment of
    any unit, plain equipment and instances of typicals;
  * a typical is drawn on its own sheets (TYPICAL written on them), one per part; a role not listed in a later part is in part 1,
    and so is a port, unless the line of the typical that joins it starts or ends at a role of another part; every instance
    has one block per part of its typical;
  * the id of a sheet never changes and is never given again: the pages of the drawing (and what is drawn by hand on them) are
    tied to it, not to the drawing number; a new sheet gets 'pid-S<nnn>' and the drawing number '<project>-PID-<nnn>';
  * the first time (no 'sheets' in the file), every equipment gets a sheet: the first plain equipment of a unit keeps the page
    of the unit (id, drawing number, what was drawn by hand), an instance keeps its page; the others get new sheets;
  * a sheet with nothing on it is removed (its id is not given again).
The database keeps a copy (pid_sheet, pid_sheet_block, typical_sheet, typical_sheet_role): the generator reads it from there.
"""

from __future__ import annotations

import copy
import re
from xml.etree.ElementTree import ParseError as ET_ParseError

from ..i18n import _

FORMATS = {                # name: (width mm, height mm, zone columns, zone rows) — ISO 216, landscape
    "A4": (297, 210, 6, 4),
    "A3": (420, 297, 8, 6),
    "A2": (594, 420, 12, 8),
    "A1": (841, 594, 16, 12),
    "A0": (1189, 841, 24, 16),
}
DEFAULT_FORMAT = "A3"
NEW_ID = re.compile(r"^pid-S(\d+)$")
TYP_PAGE = re.compile(r"^typ-(.+?)(?:~(\d+))?$")
PAGE_ID = re.compile(r"^(pid|inst)-[A-Za-z0-9_.-]{1,40}$")


def typ_page_id(code: str, part: int = 1) -> str:
    """Page id of part `part` of the TYP sheets of a typical: typ-CODE, typ-CODE~2…"""
    return f"typ-{code}" if part == 1 else f"typ-{code}~{part}"


def typ_page(page_id: str) -> tuple[str, int] | None:
    """(typical code, part) of a TYP page id, else None."""
    m = TYP_PAGE.match(page_id or "")
    return (m[1], int(m[2] or 1)) if m else None


def format_size(fmt: str) -> tuple[float, float]:
    w, h, _c, _r = FORMATS[fmt]
    return float(w), float(h)


# ----------------------------------------------------------------------------------------------------- what the DB says
def drawn_equipment(db) -> list[dict]:
    """Active equipment with something drawn in the P&ID (an active tagged item of a behaviour shown in the P&ID), in the order
    of the plant: cell, unit, plain equipment before instances, then id / instance number."""
    rows = db.rows("SELECT e.id, e.name, e.typical_code, e.n, u.code AS unit, c.code AS cell FROM equipment e JOIN unit u ON u.id = e.unit_id "
                   "JOIN cell c ON c.id = u.cell_id WHERE e.status = 'active' AND EXISTS (SELECT 1 FROM sub_equipment se JOIN behaviour b "
                   "ON b.code = se.behaviour WHERE se.equipment_id = e.id AND se.status = 'active' AND b.in_pid = 1 AND se.drawn = 1)")
    out = [dict(r) for r in rows]
    out.sort(key=lambda e: (e["cell"], e["unit"], e["typical_code"] is not None, e["typical_code"] or "", e["n"] or 0, e["id"]))
    return out


def typical_roles(db, code: str) -> list[str]:
    rows = db.rows("SELECT role FROM typical_object WHERE typical_code = ? ORDER BY sort, role", (code,))
    if rows:
        return [r["role"] for r in rows]
    return [r["role"] for r in db.rows("SELECT DISTINCT se.role FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id "
                                       "WHERE e.typical_code = ? AND se.role IS NOT NULL ORDER BY se.role", (code,))]


def model_from_db(db) -> dict:
    """The sheets as the last Load stored them, in the shape of the model file (no 'sheets' key: never loaded)."""
    has = db.scalar("SELECT name FROM sqlite_master WHERE name = 'pid_sheet'")
    m: dict = {}
    if not has:
        return m
    if db.scalar("SELECT value FROM meta WHERE key = 'sheets_loaded'") == "1":
        sheets = []
        for s in db.rows("SELECT * FROM pid_sheet ORDER BY sort"):
            d = {"id": s["id"], "drawing_no": s["drawing_no"], "format": s["format"]}
            if s["title"]:
                d["title"] = s["title"]
            d["blocks"] = []
            for b in db.rows("SELECT equipment_id, part FROM pid_sheet_block WHERE sheet_id = ? ORDER BY sort", (s["id"],)):
                d["blocks"].append({"equipment": b["equipment_id"], "part": b["part"]})
            sheets.append(d)
        m["sheets"] = sheets
    nxt = db.scalar("SELECT value FROM meta WHERE key = 'sheet_next'")
    if nxt:
        m["sheet_next"] = int(nxt)
    typ: dict = {}
    for r in db.rows("SELECT * FROM typical_sheet ORDER BY typical_code, part"):
        typ.setdefault(r["typical_code"], []).append({"format": r["format"], "drawing_no": r["drawing_no"]})
    for r in db.rows("SELECT * FROM typical_sheet_role ORDER BY typical_code, role"):
        parts = typ.get(r["typical_code"]) or []
        if 1 < r["part"] <= len(parts):
            parts[r["part"] - 1].setdefault("roles", []).append(r["role"])
    if typ:
        m["typical_sheets"] = typ
    return m


# ------------------------------------------------------------------------------------------------------- completing
class _Counter:
    def __init__(self, model: dict, project_code: str):
        used = [int(m[1]) for s in model.get("sheets", []) or [] if isinstance(s, dict) and (m := NEW_ID.match(str(s.get("id", ""))))]
        dn = re.compile(rf"^{re.escape(project_code)}-PID-(\d+)$")
        used += [int(m[1]) for s in model.get("sheets", []) or [] if isinstance(s, dict) and (m := dn.match(str(s.get("drawing_no", ""))))]
        try:
            start = int(model.get("sheet_next") or 1)
        except (TypeError, ValueError):
            start = 1
        self.next = max([start] + [u + 1 for u in used])
        self.code = project_code

    def take(self) -> tuple[str, str]:
        n = self.next
        self.next += 1
        return f"pid-S{n:03d}", f"{self.code}-PID-{n:03d}"


def complete(db, model: dict) -> dict:
    """Puts the sheets of a model (a dict with the keys above, changed in place) in line with the database: the first time it makes
    them, then it drops what no longer exists, gives a sheet to every equipment (and part of an instance) that has none, and fills
    the drawing numbers. Returns {changed: bool, notes: [sentences]}."""
    proj = db.rows("SELECT code FROM project")
    code = proj[0]["code"] if proj else "P"
    notes: list[str] = []
    from ..settings import sheet_format
    new_fmt = sheet_format(db.config)                 # 0.14.3: the format of the new sheets (Settings); A3 unless the project says
    before = copy.deepcopy({k: model.get(k) for k in ("sheets", "sheet_next", "typical_sheets")})
    drawn = drawn_equipment(db)
    by_id = {e["id"]: e for e in drawn}
    active = {r["id"]: dict(r) for r in db.rows("SELECT id, typical_code FROM equipment WHERE status = 'active'")}
    counter = _Counter(model, code)

    # --- typicals: parts, their format, drawing number and roles
    typ_in = model.get("typical_sheets") if isinstance(model.get("typical_sheets"), dict) else {}
    typ_out: dict = {}
    codes = [r["code"] for r in db.rows("SELECT code FROM typical ORDER BY code")]
    for t in sorted(set(typ_in) - set(codes)):
        notes.append(_("typical_sheets: typical {code} does not exist — dropped").format(code=t))
    for t in codes:
        parts = typ_in.get(t) if isinstance(typ_in.get(t), list) and typ_in.get(t) else [{"format": new_fmt}]
        roles = set(typical_roles(db, t))
        seen: set = set()
        out = []
        for k, p in enumerate(parts, start=1):
            p = dict(p) if isinstance(p, dict) else {}
            fmt = str(p.get("format") or DEFAULT_FORMAT).upper()
            if fmt not in FORMATS:
                notes.append(_("typical {code}, part {part}: format '{format}' unknown (A4, A3, A2, A1, A0) — A3").format(code=t, part=k, format=p.get("format")))
                fmt = DEFAULT_FORMAT
            rec = {"format": fmt, "drawing_no": str(p.get("drawing_no") or "").strip() or (f"{code}-TYP-{t}" + (f"-{k}" if k > 1 else ""))}
            if k > 1:
                mine = []
                for r in p.get("roles") or []:
                    r = str(r)
                    if r not in roles:
                        notes.append(_("typical {code}, part {part}: role '{role}' is not a role of the typical — dropped").format(code=t, part=k, role=r))
                    elif r in seen:
                        notes.append(_("typical {code}: role '{role}' is in two parts — kept in the first").format(code=t, role=r))
                    else:
                        seen.add(r)
                        mine.append(r)
                rec["roles"] = mine
            out.append(rec)
        typ_out[t] = out
    if typ_out:
        model["typical_sheets"] = typ_out
    else:
        model.pop("typical_sheets", None)
    n_parts = {t: len(v) for t, v in typ_out.items()}

    def wanted(e) -> list[int]:
        return list(range(1, n_parts.get(e["typical_code"], 1) + 1)) if e["typical_code"] else [1]

    # --- the first time: one sheet per equipment, the pages of today kept where they can be
    if not isinstance(model.get("sheets"), list):
        sheets, taken_ids, taken_dn = [], set(), set()
        for e in drawn:
            for part in wanted(e):
                sid, dno = None, None
                if part == 1 and not e["typical_code"] and f"pid-{e['cell']}{e['unit']}" not in taken_ids:
                    sid, dno = f"pid-{e['cell']}{e['unit']}", f"{code}-{e['cell']}{e['unit']}-PID-001"
                elif part == 1 and e["typical_code"]:
                    sid, dno = f"inst-{e['id']}", f"{code}-{e['cell']}{e['unit']}-PID-{(e['n'] or 0):03d}"
                if sid is None or dno in taken_dn:
                    new_id, new_dn = counter.take()
                    sid, dno = sid or new_id, new_dn
                taken_ids.add(sid)
                taken_dn.add(dno)
                sheets.append({"id": sid, "drawing_no": dno, "format": new_fmt, "blocks": [_block(e, part)]})
        model["sheets"] = sheets
        if sheets:
            notes.append(_("{n} sheet(s) of the P&ID made: one per equipment (the first equipment of a unit keeps the page of the unit)").format(n=len(sheets)))
    else:
        # --- what the file says, checked
        sheets, ids, placed = [], set(), set()
        for i, s in enumerate(model["sheets"]):
            if not isinstance(s, dict):
                notes.append(_("entry {index} of the sheets is not an object — dropped").format(index=i + 1))
                continue
            s = dict(s)
            sid = str(s.get("id") or "").strip()
            if not sid or sid in ids or not (PAGE_ID.match(sid)):
                new_id, new_dn = counter.take()
                if sid:
                    notes.append(_("sheet '{id}': id used twice or not valid — given {new}").format(id=sid, new=new_id))
                sid = new_id
                s.setdefault("drawing_no", new_dn)
            ids.add(sid)
            s["id"] = sid
            fmt = str(s.get("format") or DEFAULT_FORMAT).upper()
            if fmt not in FORMATS:
                notes.append(_("sheet {id}: format '{format}' unknown (A4, A3, A2, A1, A0) — A3").format(id=sid, format=s.get("format")))
                fmt = DEFAULT_FORMAT
            s["format"] = fmt
            if not str(s.get("drawing_no") or "").strip():
                s["drawing_no"] = counter.take()[1]
            s["drawing_no"] = str(s["drawing_no"]).strip()
            if "title" in s and not str(s.get("title") or "").strip():
                s.pop("title")
            blocks = []
            for b in s.get("blocks") or []:
                try:
                    eid = int(b.get("equipment"))
                    part = int(b.get("part") or 1)
                except (AttributeError, TypeError, ValueError):
                    notes.append(_("sheet {id}: a block without a valid equipment id — dropped").format(id=s["drawing_no"]))
                    continue
                e = active.get(eid)
                if e is None:
                    notes.append(_("sheet {id}: equipment #{eid} no longer exists — taken off").format(id=s["drawing_no"], eid=eid))
                    continue
                if not e["typical_code"]:
                    part = 1
                elif part < 1 or part > n_parts.get(e["typical_code"], 1):
                    notes.append(_("sheet {id}: equipment #{eid} has no part {part} — taken off").format(id=s["drawing_no"], eid=eid, part=part))
                    continue
                if (eid, part) in placed:
                    notes.append(_("sheet {id}: equipment #{eid} is on another sheet already — taken off this one").format(id=s["drawing_no"], eid=eid))
                    continue
                placed.add((eid, part))
                blocks.append({"equipment": eid, "part": part} if e["typical_code"] else {"equipment": eid})
            s["blocks"] = blocks
            if not blocks:
                notes.append(_("sheet {id} removed: nothing is drawn on it any more").format(id=s["drawing_no"]))
                continue
            sheets.append(s)
        # --- every equipment (and part of an instance) on a sheet: a sheet of its own, after the last sheet of its unit
        for e in drawn:
            for part in wanted(e):
                if (e["id"], part) in placed:
                    continue
                sid, dno = counter.take()
                rec = {"id": sid, "drawing_no": dno, "format": new_fmt, "blocks": [_block(e, part)]}
                at = len(sheets)
                for k, s in enumerate(sheets):
                    if any((by_id.get(b["equipment"]) or {}).get("unit") == e["unit"] and (by_id.get(b["equipment"]) or {}).get("cell") == e["cell"]
                           for b in s["blocks"]):
                        at = k + 1
                for k, s in enumerate(sheets):           # a further part of an instance: right after the sheet of the part before
                    if part > 1 and any(b["equipment"] == e["id"] and (b.get("part") or 1) == part - 1 for b in s["blocks"]):
                        at = k + 1
                sheets.insert(at, rec)
                placed.add((e["id"], part))
                notes.append(_("new sheet {drawing} for {what}").format(drawing=dno, what=block_label(db, e["id"], part)))
        model["sheets"] = sheets
    model["sheet_next"] = counter.next
    dup: dict = {}
    for s in model["sheets"]:
        dup.setdefault(s["drawing_no"], []).append(s["id"])
    for t, v in typ_out.items():
        for k, p in enumerate(v, start=1):
            dup.setdefault(p["drawing_no"], []).append(typ_page_id(t, k))
    for dn, who in dup.items():
        if len(who) > 1:
            notes.append(_("drawing number {number} is given to {n} sheets — change it in the tab Sheets").format(number=dn, n=len(who)))
    after = {k: model.get(k) for k in ("sheets", "sheet_next", "typical_sheets")}
    return {"changed": after != before, "notes": notes}


def _block(e: dict, part: int) -> dict:
    return {"equipment": e["id"], "part": part} if e["typical_code"] else {"equipment": e["id"]}


def block_label(db, eid: int, part: int = 1) -> str:
    r = db.rows("SELECT e.name, e.typical_code, e.n, c.code || u.code AS unit FROM equipment e JOIN unit u ON u.id = e.unit_id "
                "JOIN cell c ON c.id = u.cell_id WHERE e.id = ?", (eid,))
    if not r:
        return f"#{eid}"
    r = r[0]
    text = f"{r['unit']} {r['name']}"
    if r["typical_code"]:
        n = len(model_parts(db, r["typical_code"]))
        if n > 1:
            text += " " + _("(part {part} of {n})").format(part=part, n=n)
    return text


def model_parts(db, code: str) -> list:
    rows = db.rows("SELECT part FROM typical_sheet WHERE typical_code = ? ORDER BY part", (code,)) \
        if db.scalar("SELECT name FROM sqlite_master WHERE name = 'typical_sheet'") else []
    return [r["part"] for r in rows] or [1]


# ---------------------------------------------------------------------------------------------------------- the DB copy
def store(db, model: dict) -> None:
    """The sheets of the model (completed) into the database: the four tables are rewritten from the file."""
    c = db.con
    for t in ("pid_sheet_block", "pid_sheet", "typical_sheet_role", "typical_sheet"):
        c.execute(f"DELETE FROM {t}")
    for i, s in enumerate(model.get("sheets") or []):
        c.execute("INSERT INTO pid_sheet (id, sort, drawing_no, format, title) VALUES (?, ?, ?, ?, ?)",
                  (s["id"], i, s["drawing_no"], s["format"], s.get("title")))
        for k, b in enumerate(s["blocks"]):
            c.execute("INSERT OR IGNORE INTO pid_sheet_block (sheet_id, sort, equipment_id, part) VALUES (?, ?, ?, ?)",
                      (s["id"], k, b["equipment"], b.get("part") or 1))
    for t, parts in (model.get("typical_sheets") or {}).items():
        for k, p in enumerate(parts, start=1):
            c.execute("INSERT INTO typical_sheet (typical_code, part, format, drawing_no) VALUES (?, ?, ?, ?)", (t, k, p["format"], p["drawing_no"]))
            for r in p.get("roles") or []:
                if k > 1:
                    c.execute("INSERT OR IGNORE INTO typical_sheet_role (typical_code, role, part) VALUES (?, ?, ?)", (t, r, k))
    c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('sheets_loaded', '1')")
    c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('sheet_next', ?)", (str(model.get("sheet_next") or 1),))


def load(db, model: dict) -> dict:
    """Called by the Load of the piping model: completes, stores; {'changed', 'notes'}."""
    res = complete(db, model)
    store(db, model)
    return res


# ------------------------------------------------------------------------------------------------------------- the plan
class Plan:
    """The sheets the generator draws, from the database (completed in memory with what a Load of the piping model would add: an
    equipment loaded with the PFD after the last Load of the piping model is drawn on its own sheet all the same)."""

    def __init__(self, db, model: dict | None = None):
        self.db = db
        m = copy.deepcopy(model) if model is not None else model_from_db(db)
        self.notes = complete(db, m)["notes"]
        self.model = m
        self.sheets: list[dict] = m.get("sheets") or []
        self.parts: dict[str, list[dict]] = m.get("typical_sheets") or {}
        for t in [r["code"] for r in db.rows("SELECT code FROM typical")]:
            self.parts.setdefault(t, [{"format": DEFAULT_FORMAT, "drawing_no": f"{self._code()}-TYP-{t}"}])
        self.by_id = {s["id"]: s for s in self.sheets}
        self.block_sheet = {(b["equipment"], b.get("part") or 1): s["id"] for s in self.sheets for b in s["blocks"]}
        self.role_part = {(t, r): k for t, ps in self.parts.items() for k, p in enumerate(ps, start=1) if k > 1 for r in p.get("roles") or []}
        self._port_part: dict = {}
        self._eq: dict = {}

    def _code(self) -> str:
        r = self.db.rows("SELECT code FROM project")
        return r[0]["code"] if r else "P"

    # --- parts of a typical
    def n_parts(self, code: str) -> int:
        return len(self.parts.get(code) or [{}])

    def part_of_role(self, code: str, role: str | None) -> int:
        return self.role_part.get((code, role), 1)

    def part_of_port(self, code: str, port: str) -> int:
        key = (code, port)
        if key not in self._port_part:
            part = 1
            for r in self.db.rows("SELECT from_port, to_port, from_sub_equipment_id AS fs, to_sub_equipment_id AS ts FROM line "
                                  "WHERE typical_code = ? AND status = 'active' ORDER BY number", (code,)):
                sid = r["ts"] if r["from_port"] == port else r["fs"] if r["to_port"] == port else None
                if sid:
                    role = self.db.scalar("SELECT role FROM sub_equipment WHERE id = ?", (sid,))
                    part = self.part_of_role(code, role)
                    break
            self._port_part[key] = part
        return self._port_part[key]

    def typ_format(self, code: str, part: int) -> str:
        ps = self.parts.get(code) or [{}]
        return (ps[part - 1] if part <= len(ps) else {}).get("format") or DEFAULT_FORMAT

    def typ_drawing_no(self, code: str, part: int) -> str:
        ps = self.parts.get(code) or [{}]
        return (ps[part - 1] if part <= len(ps) else {}).get("drawing_no") or f"{self._code()}-TYP-{code}"

    # --- where things are drawn
    def equipment(self, eid: int) -> dict | None:
        if eid not in self._eq:
            r = self.db.rows("SELECT e.id, e.name, e.typical_code, e.n, u.code AS unit, c.code AS cell FROM equipment e JOIN unit u ON u.id = e.unit_id "
                             "JOIN cell c ON c.id = u.cell_id WHERE e.id = ?", (eid,))
            self._eq[eid] = dict(r[0]) if r else None
        return self._eq[eid]

    def page_of_part(self, eid: int, part: int = 1) -> str | None:
        return self.block_sheet.get((eid, part))

    def page_of_object(self, sid: int) -> str | None:
        """The sheet where an object is drawn: the sheet of its equipment (of the part of its instance) — or, for an in-line object
        whose equipment is on a sheet where none of the ends of its line is (0.15.120), the sheet of its line."""
        return self.inline_guests().get(sid) or self._home_page(sid)

    def inline_guests(self) -> dict:
        """0.15.120: an in-line object of a plain equipment that is drawn on another
        sheet than both ends of its line is drawn on the sheet of its line, inside the line, once — on the sheet of the end the line
        starts from (else of its other end). Its equipment and its tag do not change. {object id: sheet id}."""
        if getattr(self, "_guests", None) is None:
            out: dict = {}
            for r in self.db.rows("SELECT li.sub_equipment_id AS sid, l.from_sub_equipment_id AS fs, l.to_sub_equipment_id AS ts, "
                                  "l.from_equipment_id AS fe, l.to_equipment_id AS te, l.from_port AS fp, l.to_port AS tp FROM line_inline li "
                                  "JOIN line l ON l.id = li.line_id JOIN sub_equipment se ON se.id = li.sub_equipment_id "
                                  "JOIN equipment e ON e.id = se.equipment_id WHERE l.status = 'active' AND se.status = 'active' "
                                  "AND COALESCE(e.typical_code, '') = '' AND COALESCE(l.typical_code, '') = '' ORDER BY l.number, li.sort"):
                if r["sid"] in out:
                    continue
                home = self._home_page(r["sid"])
                ends = [pg for pg in (self._end_home(r["fs"], r["fe"], r["fp"]), self._end_home(r["ts"], r["te"], r["tp"])) if pg]
                if home and ends and home not in ends:
                    out[r["sid"]] = ends[0]
            self._guests = out
        return self._guests

    def _end_home(self, sid, eid, port) -> str | None:
        if sid:
            return self._home_page(sid)
        if eid and port:
            return self.page_of_port(eid, port)
        return None

    def _home_page(self, sid: int) -> str | None:
        r = self.db.rows("SELECT se.equipment_id, se.role, e.typical_code FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id WHERE se.id = ?", (sid,))
        if not r:
            return None
        r = r[0]
        part = self.part_of_role(r["typical_code"], r["role"]) if r["typical_code"] else 1
        return self.block_sheet.get((r["equipment_id"], part))

    def page_of_port(self, eid: int, port: str) -> str | None:
        e = self.equipment(eid)
        if not e or not e["typical_code"]:
            return None
        return self.block_sheet.get((eid, self.part_of_port(e["typical_code"], port)))

    def sheet_of_page(self, page_id: str) -> dict | None:
        return self.by_id.get(page_id)

    def drawing_no(self, page_id: str) -> str:
        s = self.by_id.get(page_id)
        if s:
            return s["drawing_no"]
        t = typ_page(page_id)
        return self.typ_drawing_no(*t) if t else page_id

    def title(self, page_id: str) -> str:
        """Title of a sheet: its own, else what is on it ('30010 Feed buffer', '30030 Vapour condenser + Vacuum system')."""
        s = self.by_id.get(page_id)
        if not s:
            return page_id
        if s.get("title"):
            return s["title"]
        parts = []
        for b in s["blocks"]:
            parts.append(block_label(self.db, b["equipment"], b.get("part") or 1) if self.n_parts((self.equipment(b["equipment"]) or {}).get("typical_code") or "") > 1
                         else self._plain_label(b["equipment"]))
        return " + ".join(parts)

    def _plain_label(self, eid: int) -> str:
        e = self.equipment(eid)
        return f"{e['cell']}{e['unit']} {e['name']}" if e else f"#{eid}"

    def units_of(self, page_id: str) -> tuple[str, str]:
        """(cells, units) written in the title block of a sheet: '30', '30010 / 30030'."""
        s = self.by_id.get(page_id)
        if not s:
            return "", ""
        cells, units = [], []
        for b in s["blocks"]:
            e = self.equipment(b["equipment"])
            if e:
                if e["cell"] not in cells:
                    cells.append(e["cell"])
                if f"{e['cell']}{e['unit']}" not in units:
                    units.append(f"{e['cell']}{e['unit']}")
        return " / ".join(cells), " / ".join(units)


# ------------------------------------------------------------------------------------------------------------- editing
def _find_sheet(model: dict, ref) -> dict | None:
    ref = str(ref or "").strip()
    return next((s for s in model.get("sheets") or [] if s.get("id") == ref or s.get("drawing_no") == ref), None)


def apply_edits(db, model: dict, moves=None, sheets=None, order=None, typicals=None) -> list[str]:
    """The changes of the tab Sheets (and of the operation sheets_edit) on a piping model in memory. Raises ValueError with a
    sentence for a person when something asked cannot be done; returns the changes, one sentence each.
      moves:    [{equipment: id, part: k (instances), to: sheet id | drawing number | 'new'}]
      sheets:   [{sheet: id | drawing number, format?, title?, drawing_no?}]
      order:    [sheet id | drawing number, …] — these sheets first, in this order (the others keep theirs, after them)
      typicals: [{typical: code, parts?: n, formats?: [..], drawing_nos?: [..], roles?: {role: part}}]"""
    changes: list[str] = []
    complete(db, model)
    code = (db.rows("SELECT code FROM project") or [{"code": "P"}])[0]["code"]
    counter = _Counter(model, code)
    # --- typicals first: the number of parts decides which blocks exist
    for t in typicals or []:
        tc = str(t.get("typical") or "").strip()
        if not db.scalar("SELECT 1 FROM typical WHERE code = ?", (tc,)):
            raise ValueError(_("'{code}' is not a typical of this project").format(code=tc))
        parts = model.setdefault("typical_sheets", {}).setdefault(tc, [{"format": DEFAULT_FORMAT, "drawing_no": f"{code}-TYP-{tc}"}])
        if t.get("parts") not in (None, ""):
            try:
                n = int(t["parts"])
            except (TypeError, ValueError):
                raise ValueError(_("typical {code}: the number of parts must be a whole number from 1 to 9").format(code=tc)) from None
            if not 1 <= n <= 9:
                raise ValueError(_("typical {code}: the number of parts must be a whole number from 1 to 9").format(code=tc))
            if n != len(parts):
                from ..settings import sheet_format
                while len(parts) < n:
                    parts.append({"format": sheet_format(db.config), "drawing_no": f"{code}-TYP-{tc}-{len(parts) + 1}", "roles": []})
                del parts[n:]
                changes.append(_("typical {code}: {n} part(s)").format(code=tc, n=n))
        for k, f in enumerate(t.get("formats") or [], start=1):
            f = str(f or "").upper()
            if k <= len(parts) and f and f != parts[k - 1].get("format"):
                if f not in FORMATS:
                    raise ValueError(_("format '{format}' unknown: A4, A3, A2, A1 or A0").format(format=f))
                parts[k - 1]["format"] = f
                changes.append(_("typical {code}, part {part}: format {format}").format(code=tc, part=k, format=f))
        for k, d in enumerate(t.get("drawing_nos") or [], start=1):
            d = str(d or "").strip()
            if k <= len(parts) and d and d != parts[k - 1].get("drawing_no"):
                parts[k - 1]["drawing_no"] = d
                changes.append(_("typical {code}, part {part}: drawing number {number}").format(code=tc, part=k, number=d))
        roles = set(typical_roles(db, tc))
        for role, k in (t.get("roles") or {}).items():
            if role not in roles:
                raise ValueError(_("typical {code} has no role '{role}'").format(code=tc, role=role))
            try:
                k = int(k)
            except (TypeError, ValueError):
                raise ValueError(_("typical {code}: role {role} — the part must be a number from 1 to {n}").format(code=tc, role=role, n=len(parts))) from None
            if not 1 <= k <= len(parts):
                raise ValueError(_("typical {code}: role {role} — the part must be a number from 1 to {n}").format(code=tc, role=role, n=len(parts)))
            now = next((j for j, p in enumerate(parts, start=1) if j > 1 and role in (p.get("roles") or [])), 1)
            if now != k:
                for j, p in enumerate(parts, start=1):
                    if j > 1:
                        p["roles"] = [r for r in p.get("roles") or [] if r != role]
                if k > 1:
                    parts[k - 1].setdefault("roles", []).append(role)
                changes.append(_("typical {code}: {role} on part {part}").format(code=tc, role=role, part=k))
    if typicals:
        complete(db, model)          # blocks of parts that no longer exist go, new parts get their sheets
        counter = _Counter(model, code)
    # --- moves
    removed: set = set()
    for mv in moves or []:
        try:
            eid = int(mv.get("equipment"))
        except (AttributeError, TypeError, ValueError):
            raise ValueError(_("a move needs the id of the equipment")) from None
        part = int(mv.get("part") or 1)
        src = next((s for s in model["sheets"] for b in s["blocks"] if b["equipment"] == eid and (b.get("part") or 1) == part), None)
        if src is None:
            raise ValueError(_("equipment #{eid} (part {part}) is on no sheet of the P&ID").format(eid=eid, part=part))
        to = str(mv.get("to") or "").strip()
        if to.lower() == "new":
            if len(src["blocks"]) == 1:
                continue                                  # alone on its sheet already
            sid, dno = counter.take()
            dest = {"id": sid, "drawing_no": dno, "format": src.get("format") or DEFAULT_FORMAT, "blocks": []}
            model["sheets"].insert(model["sheets"].index(src) + 1, dest)
        else:
            dest = _find_sheet(model, to)
            if dest is None:
                raise ValueError(_("'{sheet}' is not a sheet of the P&ID (an id like pid-S004, a drawing number, or new)").format(sheet=to))
            if dest is src:
                continue
        blk = next(b for b in src["blocks"] if b["equipment"] == eid and (b.get("part") or 1) == part)
        src["blocks"].remove(blk)
        dest["blocks"].append(blk)
        changes.append(_("{what} moved to sheet {drawing}").format(what=block_label(db, eid, part), drawing=dest["drawing_no"]))
        if not src["blocks"]:
            model["sheets"].remove(src)
            removed |= {src["id"], src["drawing_no"]}
            changes.append(_("sheet {drawing} removed: nothing is left on it").format(drawing=src["drawing_no"]))
    # --- sheet data
    for sd in sheets or []:
        if str(sd.get("sheet") or "").strip() in removed:
            continue                                     # emptied by a move of this same change
        s = _find_sheet(model, sd.get("sheet"))
        if s is None:
            raise ValueError(_("'{sheet}' is not a sheet of the P&ID (an id like pid-S004, a drawing number, or new)").format(sheet=sd.get("sheet")))
        if sd.get("format") not in (None, ""):
            f = str(sd["format"]).upper()
            if f not in FORMATS:
                raise ValueError(_("format '{format}' unknown: A4, A3, A2, A1 or A0").format(format=sd["format"]))
            if f != s.get("format"):
                s["format"] = f
                changes.append(_("sheet {drawing}: format {format}").format(drawing=s["drawing_no"], format=f))
        if "title" in sd and sd["title"] is not None and str(sd["title"]).strip() != (s.get("title") or ""):
            t = str(sd["title"]).strip()
            if t:
                s["title"] = t
            else:
                s.pop("title", None)
            changes.append(_("sheet {drawing}: title '{title}'").format(drawing=s["drawing_no"], title=t or _("(automatic)")))
        if sd.get("drawing_no") not in (None, "") and str(sd["drawing_no"]).strip() != s["drawing_no"]:
            new = str(sd["drawing_no"]).strip()
            others = {x["drawing_no"] for x in model["sheets"] if x is not s}
            others |= {p["drawing_no"] for ps in (model.get("typical_sheets") or {}).values() for p in ps}
            if new in others:
                raise ValueError(_("drawing number {number} is already the number of another sheet").format(number=new))
            changes.append(_("sheet {old}: drawing number {new}").format(old=s["drawing_no"], new=new))
            s["drawing_no"] = new
    # --- order
    if order:
        first = []
        for ref in order:
            if str(ref or "").strip() in removed:
                continue
            s = _find_sheet(model, ref)
            if s is None:
                raise ValueError(_("'{sheet}' is not a sheet of the P&ID (an id like pid-S004, a drawing number, or new)").format(sheet=ref))
            if s not in first:
                first.append(s)
        new = first + [s for s in model["sheets"] if s not in first]
        if [s["id"] for s in new] != [s["id"] for s in model["sheets"]]:
            model["sheets"] = new
            changes.append(_("order of the sheets changed"))
    model["sheet_next"] = max(counter.next, int(model.get("sheet_next") or 1))
    complete(db, model)
    return changes


# ------------------------------------------------------------------------------------------------------------- report
def drawing_path(db):
    code = db.scalar("SELECT code FROM project")
    return db.root / db.config["paths"].get("pid", "03_schematics/pid") / f"{code}-PID-001.drawio"


def report(db, fit: bool = True) -> dict:
    """The sheets as data (the tab Sheets and the operation 'sheets'): every sheet with its blocks and whether what is drawn on it
    fits its format — from a run of the generator that writes nothing, on the drawing as it is now; the parts of the typicals."""
    plan = Plan(db)
    fits = {}
    if fit:
        from .pid_drawio import PIDRenderer
        r = PIDRenderer(db)
        r.legend = r.line_list = False
        try:
            r.dry_run(drawing_path(db))
            fits = r.fit
        except (OSError, ValueError, ET_ParseError):
            fits = {}
    out = []
    for i, s in enumerate(plan.sheets, start=1):
        blocks = []
        for b in s["blocks"]:
            e = plan.equipment(b["equipment"]) or {}
            blocks.append({"equipment": b["equipment"], "part": b.get("part") or 1, "unit": f"{e.get('cell', '')}{e.get('unit', '')}",
                           "name": e.get("name", ""), "typical": e.get("typical_code"), "instance": e.get("n"),
                           "parts": plan.n_parts(e["typical_code"]) if e.get("typical_code") else 1, "label": block_label(db, b["equipment"], b.get("part") or 1)})
        f = fits.get(s["id"], {})
        out.append({"page": i, "id": s["id"], "drawing_no": s["drawing_no"], "format": s["format"], "title": plan.title(s["id"]),
                    "own_title": s.get("title") or "", "blocks": blocks, "fits": f.get("fits"), "needs": f.get("needs")})
    typs = []
    for t in db.rows("SELECT code, name FROM typical ORDER BY code"):
        parts = []
        for k in range(1, plan.n_parts(t["code"]) + 1):
            f = fits.get(typ_page_id(t["code"], k), {})
            parts.append({"part": k, "page_id": typ_page_id(t["code"], k), "format": plan.typ_format(t["code"], k),
                          "drawing_no": plan.typ_drawing_no(t["code"], k), "fits": f.get("fits"), "needs": f.get("needs")})
        roles = [{"role": r, "part": plan.part_of_role(t["code"], r)} for r in typical_roles(db, t["code"])]
        typs.append({"code": t["code"], "name": t["name"], "parts": parts, "roles": roles})
    return {"sheets": out, "typicals": typs, "formats": list(FORMATS), "notes": plan.notes}
