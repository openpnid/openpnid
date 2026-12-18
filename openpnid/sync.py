"""DrawioSync — compare the DATA of a draw.io diagram (BFD or PFD) with the project database.

Ownership: the drawing owns the layout, the database owns the objects. So this check ignores
geometry completely and reports only data that differs from the database:
renamed blocks or lines, lines connected to other objects, PFD blocks dragged into another
unit, objects missing from the drawing, objects added in the drawing. Nothing is ever written
to the database: the next `bfd`/`pfd` update overwrites these differences with the database
data (fix the model file if the drawing was right).

Cells are matched through their generated ids: u-<cell><unit code> (0.11.9; the old u-<unit code> is still read), t-<terminal code>,
s-<stream number>, e-<equipment id>. Cells copied in draw.io get a random id: reported as NEW.
"""

import html
import re
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

from .db import ProjectDB
from .i18n import N_, _, doc_lang, for_lang

ID_RE = re.compile(r"^(u|t|s|e)-(.+)$")
KIND = {"u": "unit", "t": "terminal", "e": "equipment"}
IN_SYNC = N_("Drawing data and database are in sync")        # English constant; SyncReport.lines() gives it translated


def plain(label: str) -> str:
    """draw.io HTML label -> plain text."""
    text = re.sub(r"<br\s*/?>", " ", label or "")
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


@dataclass
class SyncReport:
    renamed: list = field(default_factory=list)       # (otype, code, db value, drawing value)
    moved_unit: list = field(default_factory=list)    # (equipment id, db unit, drawing unit)
    rerouted: list = field(default_factory=list)      # (stream, db (from,to), drawing (from,to))
    missing: list = field(default_factory=list)       # (otype, code, name) in DB, not in drawing
    new: list = field(default_factory=list)           # (kind, cell_id, label, details)

    @property
    def clean(self) -> bool:
        return not (self.renamed or self.moved_unit or self.rerouted or self.missing or self.new)

    def lines(self) -> list[str]:
        """Report lines: a fixed-width keyword (untranslated marker, keeps the columns aligned) + the message."""
        out = []
        for otype, code, old, new in self.renamed:
            out.append("RENAMED   " + _("{otype} {code}: database '{old}', drawing '{new}'").format(otype=otype, code=code, old=old, new=new))
        for eid, old, new in self.moved_unit:
            out.append("UNIT      " + _("equipment #{id}: database unit {old}, drawn inside {new}").format(id=eid, old=old, new=new))
        for num, old, new in self.rerouted:
            out.append("CONNECT   " + _("stream {number}: database {old_from} -> {old_to}, drawing {new_from} -> {new_to}")
                       .format(number=num, old_from=old[0], old_to=old[1], new_from=new[0], new_to=new[1]))
        for otype, code, name in self.missing:
            out.append("MISSING   " + _("{otype} {code} ({name}) — in the database, not in the drawing").format(otype=otype, code=code, name=name))
        for kind, cid, label, details in self.new:
            out.append("NEW       " + _("{kind} '{label}' (cell {cell}) {details} — not in the database")
                       .format(kind=kind, label=label, cell=cid, details=details))
        return out or [_("Drawing data and database are in sync")]


class DrawioSync:
    def __init__(self, db: ProjectDB, diagram_code: str, path: Path):
        self.db = db
        rows = db.rows("SELECT * FROM diagram WHERE code = ?", (diagram_code,))
        if not rows:
            raise KeyError(_("diagram '{code}' not found in the database").format(code=diagram_code))
        self.diagram = rows[0]
        self.level = self.diagram["type"]
        self.tree = ET.parse(path)

    def _objects(self):
        for obj in self.tree.iter("object"):
            cell = obj.find("mxCell")
            if cell is not None:
                yield obj, cell

    def _unit(self, code: str):
        """Unit rows for a drawn unit id: 'u-30010' (cell + unit, 0.11.9) or the old 'u-010' when one cell has it."""
        rows = self.db.rows("SELECT u.name, c.code || u.code AS full FROM unit u JOIN cell c ON c.id = u.cell_id WHERE c.code || u.code = ?", (code,))
        if not rows:
            rows = self.db.rows("SELECT u.name, c.code || u.code AS full FROM unit u JOIN cell c ON c.id = u.cell_id WHERE u.code = ?", (code,))
            if len(rows) != 1:
                return []
        return rows

    def _ref_of(self, cell_id: str) -> str:
        """Graph cell id -> endpoint ref: unit/terminal code, '#<id>' for equipment, '?<id>' unknown."""
        if not cell_id or (cell_id or "").startswith("o-"):          # 0.15.3: the marker of an open end (or no cell at all)
            return "open"
        m = ID_RE.match(cell_id or "")
        if not m or m.group(1) == "s":
            return f"?{cell_id}"
        if m.group(1) == "u":
            u = self._unit(m.group(2))
            return u[0]["full"] if u else m.group(2)
        return f"#{m.group(2)}" if m.group(1) == "e" else m.group(2)

    def compare(self) -> SyncReport:
        r, db = SyncReport(), self.db
        _d = for_lang(doc_lang(db.config))           # the drawing carries the "(optional)" marker in the DOCUMENT language
        optional_mark = _d("(optional)")
        seen = {"unit": set(), "terminal": set(), "equipment": set(), "stream": set()}
        labels = {obj.get("id"): plain(obj.get("label")) for obj, _ in self._objects()}

        for obj, cell in self._objects():
            cid, ptype = obj.get("id"), obj.get("p15_type")
            m = ID_RE.match(cid or "")
            label = plain(obj.get("label"))

            if ptype in ("unit", "terminal", "equipment"):
                if not m or KIND.get(m.group(1)) != ptype:
                    r.new.append((ptype, cid, label, _("(copied from {ref}?)").format(ref=obj.get("p15_ref"))))
                    continue
                code = m.group(2)
                seen[ptype].add(code)
                if ptype == "unit":
                    row = self._unit(code)                                  # 0.11.9: u-30010 (cell + unit); u-010 still read
                    if row:
                        code = row[0]["full"]
                        seen["unit"].add(code)
                    name = re.sub(r"^\d+\s*", "", label).replace(optional_mark, "").strip()
                elif ptype == "terminal":
                    row = db.rows("SELECT name FROM terminal WHERE code = ?", (code,))
                    name = label
                else:
                    row = db.rows("SELECT e.name, c.code || u.code AS unit FROM equipment e JOIN unit u ON u.id = e.unit_id "
                                  "JOIN cell c ON c.id = u.cell_id WHERE e.id = ?", (int(code),))
                    name = re.sub(r"^#\d+\s*", "", label).replace(optional_mark, "").strip()
                    pm = ID_RE.match(cell.get("parent") or "")
                    drawn_unit = _("(no unit)")
                    if pm and pm.group(1) == "u":
                        pu = self._unit(pm.group(2))
                        drawn_unit = pu[0]["full"] if pu else pm.group(2)
                    if row and row[0]["unit"] != drawn_unit:
                        r.moved_unit.append((code, row[0]["unit"], drawn_unit))
                if row and row[0]["name"] != name:
                    r.renamed.append((ptype, code, row[0]["name"], name))

            elif ptype == "stream":
                src, tgt = self._ref_of(cell.get("source")), self._ref_of(cell.get("target"))
                src_l = labels.get(cell.get("source"), src) if src.startswith("?") else src
                tgt_l = labels.get(cell.get("target"), tgt) if tgt.startswith("?") else tgt
                if not m:
                    details = _("{source} -> {target} (copied from {ref}?)").format(source=src_l, target=tgt_l, ref=obj.get("p15_ref"))
                    r.new.append(("stream", cid, label, details))
                    continue
                num = m.group(2)
                seen["stream"].add(num)
                row = db.rows("SELECT COALESCE(fc.code || fu.code, ft.code, '#' || s.from_equipment_id, 'open') AS f, "
                              "COALESCE(tc.code || tu.code, tt.code, '#' || s.to_equipment_id, 'open') AS t FROM stream s "
                              "LEFT JOIN unit fu ON fu.id = s.from_unit_id LEFT JOIN cell fc ON fc.id = fu.cell_id LEFT JOIN terminal ft ON ft.id = s.from_terminal_id "
                              "LEFT JOIN unit tu ON tu.id = s.to_unit_id LEFT JOIN cell tc ON tc.id = tu.cell_id LEFT JOIN terminal tt ON tt.id = s.to_terminal_id "
                              "WHERE s.number = ? AND s.level = ?", (num, self.level))
                if row and (row[0]["f"], row[0]["t"]) != (src, tgt):
                    r.rerouted.append((num, (row[0]["f"], row[0]["t"]), (src_l, tgt_l)))
                if label != num:
                    r.renamed.append(("stream label", num, num, label))

        # objects in the database that the drawing should show
        if self.level == "BFD":
            units = db.rows("SELECT c.code || u.code AS code, u.name FROM unit u JOIN cell c ON c.id = u.cell_id WHERE in_bfd = 1")
        else:
            units = db.rows("SELECT DISTINCT c.code || u.code AS code, u.name FROM unit u JOIN cell c ON c.id = u.cell_id "
                            "JOIN equipment e ON e.unit_id = u.id WHERE e.status = 'active'")
            for e in db.rows("SELECT id, name FROM equipment WHERE status = 'active'"):
                if str(e["id"]) not in seen["equipment"]:
                    r.missing.append(("equipment", f"#{e['id']}", e["name"]))
        for u in units:
            if u["code"] not in seen["unit"]:
                r.missing.append(("unit", u["code"], u["name"]))
        for t in db.rows("SELECT DISTINCT t.code, t.name FROM terminal t JOIN stream s ON s.level = ? AND "
                         "(s.from_terminal_id = t.id OR s.to_terminal_id = t.id)", (self.level,)):
            if t["code"] not in seen["terminal"]:
                r.missing.append(("terminal", t["code"], t["name"]))
        for s in db.rows("SELECT number, name FROM stream WHERE level = ?", (self.level,)):
            if s["number"] not in seen["stream"]:
                r.missing.append(("stream", s["number"], s["name"]))
        return r
