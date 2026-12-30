"""Piping (0.11, level PIPING) — pipe classes, lines, process values suggested by the balance, networks, checks.

Model file: 03_schematics/pid/piping_model.json
    {
      "level": "PIPING",
      "master_case": "DES",                      the case the line list and the sizing refer to (a line may name its own)
      "line_name": "DN{dn}-{service}-{number}-{pipe_class}",   speaking name template (text only, never a key)
      "line_label": "number" | "name",           what the P&ID writes on the lines
      "services": [{code, title, group}],        project's own line services (e.g. FEED / PROD), added to line_styles.json's
      "pipe_classes": [{code, description, material, ..., limits: [[T, P]...], services: [...], dn: {DN: {od_mm, wall_mm}}}],
      "lines": [
        {"number": 12,                            assigned by the load the first time (written back); the only key
         "from": "30010TK001:N5", "to": "30010PU001:suction",     TAG:nozzle (name or role) | BL-CODE | <equipment id>:PORT
         "service": "PROD", "pipe_class": "A1", "dn": 50, "rank": "main",
         "stream": "104", "fraction": 0.5,       values suggested from a PFD stream (flows x fraction)
         "utility": "STEAM",                     or from the consumption of the end equipment
         "inline": ["30010HV001"],              in-line objects crossed, in order
         "taps": [{"name": "T1", "role": "instrument", "item": "30010TT002", "after": "30010HV001"},     0.13.0: the minor nozzles of
                  {"name": "T2", "role": "drain", "item": "30010HV007"}],       the pipe — each carries ONE mounted object (or a CAP)
         "tap_next": 3,                          and no line; name given by the load (written back), never reused; 'after' = the
                                                 in-line object it follows (none: right after 'from'), then the order of the list
         "insulation": "H", "insulation_thickness": 50, "tracing": "electric",
         "design_pressure": 6, "design_temperature": 120, "test": "hydro 9 bar(g)", "master_case": "CIP",
         "fluid": "wet feed", "line_client": "", "note": "",
         "values": {"DES": {"mass_flow": [850, "kg/h", "manual"], "temperature": [60, "°C", "suggested", "stream 104"]}}},
        {"typical": "EVAP_TRAIN", "from": "EVAP_TRAIN.feed_pump:discharge", "to": "EVAP_TRAIN.evaporator:feed", ...,
         "local": "L7",                          0.15.29: the number of the line IN its typical (L1, L2…), given by the load, never reused
         "numbers": {"2": 21, "3": 22}}         one line per instance (equipment id -> number), written back
      ],
      "typical_line_next": {"EVAP_TRAIN": 8}     0.15.29: the counter of the L-numbers per typical (also in the database)
    }
Rules (decisions D1-D7 of 4/11/2026): the number is pure; a line goes from nozzle to nozzle (TEE / RED are objects
with a normal tag); in-line objects (catalog inline_classes) do not end a line; the balance suggests the process
values, the engineer decides (status suggested / manual / confirmed); no pressure drop or velocity is computed.
"""

import json
from datetime import datetime
import re
import sqlite3
from pathlib import Path

from .db import PKG_DIR, ProjectDB, TAG_RE, ROLE_REF_RE
from .db import scope_of as _scope_of
from .i18n import _
from .project import DATA_DIR

LIBRARY_FILE = PKG_DIR / "pipe_classes.json"
STYLES_FILE = PKG_DIR / "line_styles.json"
LINE_PROPS = ("mass_flow", "vol_flow", "temperature", "pressure", "density", "viscosity", "phase")
FLOW_PROPS = ("mass_flow", "vol_flow")
VALUE_STATUS = ("suggested", "manual", "confirmed", "proposed")        # 0.16.1 (D4): proposed = written by an AI
PROPOSED_FIELDS = ("service", "pipe_class", "dn", "design_pressure", "design_temperature", "insulation", "insulation_thickness")
# 0.17.1 (decision of 30/12): these fields of a line, written by an AI, are proposed (the list proposed of the line) until a person
# confirms them — in the form of the line, or writing them again


def proposed_fields(ln: dict) -> list[str]:
    """0.17.1: the fields of a line record an AI proposed that still have a value, in the order of PROPOSED_FIELDS."""
    have = ln.get("proposed") if isinstance(ln.get("proposed"), list) else []
    return [k for k in PROPOSED_FIELDS if k in have and ln.get(k) not in (None, "")]
RANKS = ("main", "secondary")
TAP_NAME_RE = re.compile(r"^T([1-9]\d{0,3})$")                 # 0.13.0: taps of a line T1, T2… (the nozzles of the objects are N1, N2…)
TAP_REF_RE = re.compile(r"^L(\d{1,6}):(T\d+)$")              # 0.13.0: a tap seen from outside: L0012:T1
OPEN_END = "open"            # 0.13.11: 'from' / 'to' of a line whose end object was deleted: the line is kept, the end is orphan
TAP_ROLE_RE = re.compile(r"^[a-z][a-z0-9_-]{0,29}$")
TYP_LINE_RE = re.compile(r"^L([1-9]\d{0,4})$")               # 0.15.29: the number of a line inside its typical: L1, L2…


def typical_end_fix(db, typical: str, ref) -> tuple:
    """0.15.57 (point 54): an end of a line of the typical `typical` written as in the plant -> (the way it is written
    in the typical, None); outside the typical -> (None, the error); right or not a matter of the typical -> (None, None).
    'TYPICAL:N10' -> 'TYPICAL.<role>:N10' (the one object of the typical that has N10); 'TAG:N3' of an object of an instance of
    the typical -> 'TYPICAL.<its role>:N3'; '12:HWS' (port of an instance of the typical) -> 'port:HWS'. Never applied silently:
    the form shows it to confirm."""
    ref = str(ref or "").strip()
    if not ref or ref.lower() == OPEN_END or ref.startswith(("BL-", "port:")) or ":" not in ref:
        return None, None
    left, right = ref.rsplit(":", 1)
    outside = _("'{ref}' is not of the typical {typical}: a line of the typical goes from an object of the typical to another, "
                "or to one of its ports (port:CODE)").format(ref=ref, typical=typical)
    m = ROLE_REF_RE.match(left)
    if m:
        return (None, None) if m[1] == typical else (None, outside)
    first = db.scalar("SELECT MIN(id) FROM equipment WHERE typical_code = ? AND status = 'active'", (typical,))
    if left == typical:
        roles = [r[0] for r in db.con.execute(
            "SELECT DISTINCT se.role FROM sub_equipment se JOIN component co ON co.sub_equipment_id = se.id WHERE se.equipment_id = ? "
            "AND se.status = 'active' AND co.kind = 'nozzle' AND (co.name = ? OR co.role = ?) AND se.role IS NOT NULL ORDER BY se.role",
            (first, right, right))] if first else []
        if len(roles) == 1:
            return f"{typical}.{roles[0]}:{right}", None
        msg = _("'{ref}': in a line of the typical an object is written {typical}.role:nozzle — {n} objects of the typical have "
                "the nozzle {nozzle}: {roles}").format(ref=ref, typical=typical, n=len(roles), nozzle=right, roles=", ".join(roles) or "—")
        return None, msg
    if left.isdigit():
        if db.scalar("SELECT typical_code FROM equipment WHERE id = ?", (int(left),)) == typical:
            return f"port:{right}", None
        return None, outside
    if TAG_RE.match(left):
        row = db.con.execute("SELECT se.role, e.typical_code FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id "
                             "JOIN equipment e ON e.id = se.equipment_id WHERE t.tag15p = ?", (left,)).fetchone()
        if row and row[1] == typical and row[0]:
            return f"{typical}.{row[0]}:{right}", None
        return None, outside
    return None, None


def is_open_line(ln: dict) -> bool:
    """0.16.35 (issue #23): a line of the plant left open by connect — from a nozzle or a terminal through in-line objects, no 'to' yet."""
    return bool(str(ln.get("from") or "").strip() and not str(ln.get("to") or "").strip() and ln.get("inline"))


def record_label(i: int, ln: dict) -> str:
    """0.16.35 (issue #23): how a message of the Load names a record of a plain line: its place in the file, then its number or its ends."""
    num = ln.get("number")
    what = f"{int(num):04d}" if str(num or "").isdigit() else f"{ln.get('from') or '?'} → {ln.get('to') or '…'}"
    return _("line {index} ({what})").format(index=i + 1, what=what)


def typ_line_label(ln: dict) -> str:
    """0.15.29 (point 21): how a line of a typical is named where its typical must be said: 'L7 (EVAP_TRAIN)'; before its first
    Load (no L-number yet) by its ends."""
    if ln.get("local"):
        return _("{local} ({typical})").format(local=ln["local"], typical=ln.get("typical") or "?")
    return _("line of {typical} ({frm} → {to})").format(typical=ln.get("typical") or "?", frm=ln.get("from"), to=ln.get("to"))
DEFAULT_NAME = "DN{dn}-{service}-{number}-{pipe_class}"
TAP_END_ROLES = ("drain", "vent", "sample", "flush")     # 0.16.34 (issue #5): a tap where the line ends in a valve — no "perhaps in the line"
SUGGESTION_TOL = 0.05                     # check: manual value against the suggestion
PROCESS_ROLES = ("suction", "discharge", "inlet", "outlet")   # 0.16.37 (issue #1, I-049): nozzles a machine needs on a line
CLASS_FIELDS = ("description", "material", "tube_standard", "joining", "connection", "gasket", "surface_finish_ra_um", "rating",
                "limits", "services", "hygienic", "note")


# ------------------------------------------------------------------ catalogs
def styles() -> dict:
    from .pid import colors                   # 0.14.6.1: signal groups write @instrument
    return colors.load_json(STYLES_FILE)


def seed_services(db: ProjectDB) -> None:
    """line_styles.json 'services' -> table line_service (project = 0); called by init."""
    for i, s in enumerate(styles().get("services", [])):
        db.con.execute("INSERT INTO line_service (code, title, grp, project, sort) VALUES (?, ?, ?, 0, ?) "
                       "ON CONFLICT(code) DO UPDATE SET title = excluded.title, grp = excluded.grp, sort = excluded.sort WHERE project = 0",
                       (s["code"], s["title"], s["group"], i))
    db.con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('line_next', '1')")


def style_of(service_group: str | None, rank: str = "main") -> tuple[str, float, str | None]:
    """(colour, width, dash) of a style group."""
    for g in styles().get("groups", []):
        if g["id"] == service_group:
            w = g.get("width", 1)
            if isinstance(w, dict):
                w = w.get(rank, w.get("main", 1))
            return g.get("color", "#000000"), float(w), g.get("dash")
    return "#000000", 1.0, None


def library_folders(config: dict | None = None) -> list[Path]:
    out = [LIBRARY_FILE, DATA_DIR / "pipe_classes"]
    extra = (config or {}).get("toolchain", {}).get("pipe_class_library")
    if extra:
        out.append(Path(extra).expanduser())
    return out


def library(config: dict | None = None) -> list[dict]:
    """Every class of the library files: the package file, ~/.local/share/openpnid/pipe_classes/*.json, toolchain.pipe_class_library."""
    out = []
    for folder in library_folders(config):
        files = [folder] if folder.is_file() else (sorted(folder.glob("*.json")) if folder.is_dir() else [])
        for f in files:
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            for c in data.get("classes", []):
                out.append(dict(c, origin=f.name, status=data.get("status", "")))
    return out


def import_classes(db: ProjectDB, codes: list[str]) -> dict:
    """Copy library classes into the project's piping model (its 'pipe_classes'); existing codes are refused."""
    lib = {c["code"]: c for c in library(db.config)}
    path = db.model_path("piping")
    model = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"level": "PIPING"}
    have = {c.get("code") for c in model.get("pipe_classes", [])}
    added, errors = [], []
    for code in codes:
        if code not in lib:
            errors.append(_("pipe class '{code}' is not in the library ({files})").format(code=code, files=", ".join(str(f) for f in library_folders(db.config))))
            continue
        if code in have:
            errors.append(_("pipe class '{code}' is already in the project — remove it from the piping model first").format(code=code))
            continue
        c = {k: v for k, v in lib[code].items() if k != "status"}
        model.setdefault("pipe_classes", []).append(c)
        added.append(code)
    if errors:
        raise ValueError("; ".join(errors))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(model, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"added": added, "file": path}


def inside_diameter(cls: dict, dn) -> float | None:
    d = (cls.get("dn") or {}).get(str(dn))
    return round(d["od_mm"] - 2 * d["wall_mm"], 2) if d else None


def class_limit(limits, temperature) -> float | None:
    """Maximum pressure of a class at a temperature (linear interpolation; None outside the table)."""
    try:
        pts = sorted((float(t), float(p)) for t, p in (json.loads(limits) if isinstance(limits, str) else limits or []))
    except (ValueError, TypeError):
        return None
    if not pts or temperature is None:
        return None
    t = float(temperature)
    if t < pts[0][0] or t > pts[-1][0]:
        return None
    for (t1, p1), (t2, p2) in zip(pts, pts[1:]):
        if t1 <= t <= t2:
            return p1 if t2 == t1 else p1 + (p2 - p1) * (t - t1) / (t2 - t1)
    return pts[-1][1]


# ------------------------------------------------------------------ names
def line_name(row: dict, template: str | None = None) -> str:
    """Speaking name of a line from its attributes — text for the drawing and the lists, never a key."""
    class Safe(dict):
        def __missing__(self, k):
            return ""
    d = Safe({k: ("" if v is None else v) for k, v in dict(row).items()})
    d["number"] = f"{int(row['number']):04d}" if row.get("number") is not None else ""
    tpl = template or DEFAULT_NAME
    if row.get("insulation") and "{insulation}" not in tpl:
        tpl += "-{insulation}"
    name = tpl.format_map(d)
    return re.sub(r"-{2,}", "-", name).strip("-")


# ------------------------------------------------------------------ load
class PipingLoader:
    def __init__(self, db: ProjectDB, model: dict, prune: bool):
        self.db, self.model, self.prune = db, model, prune
        self.c = db.con
        self.n = {"pipe_classes": 0, "services": 0, "lines": 0, "taps": 0, "values": 0, "warnings": [], "new_lines": [], "write_back": False}
        self.tap_items = {}                          # 0.13.0: mounted object -> the tap that carries it, in this load
        cat = db.catalog
        self.inline_classes = set(cat.get("inline_classes", []))
        self.functional_classes = set(cat.get("functional_classes", []))

    # ----------------------------------------------------------- helpers
    def warn(self, msg: str) -> None:
        self.n["warnings"].append(msg)

    def next_number(self) -> int:
        n = int(self.db.scalar("SELECT value FROM meta WHERE key = 'line_next'") or 1)
        used = self.db.scalar("SELECT MAX(number) FROM line") or 0
        n = max(n, used + 1)
        self.c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('line_next', ?)", (str(n + 1),))
        return n

    def nozzle(self, sid: int, name: str, what: str) -> str:
        """Component name of a nozzle given by name (N1) or role (suction)."""
        rows = self.db.rows("SELECT name, kind, role FROM component WHERE sub_equipment_id = ? AND (name = ? OR role = ?) ORDER BY name = ? DESC",
                            (sid, name, name, name))
        if not rows:
            cands = ", ".join(r["name"] + (f" ({r['role']})" if r["role"] else "") for r in
                              self.db.rows("SELECT name, role FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' ORDER BY id", (sid,))) or "—"
            raise KeyError(_("{what}: {tag} has no nozzle '{nozzle}' (name or role). Nozzles: {candidates}")
                           .format(what=what, tag=self.db.tag(sid), nozzle=name, candidates=cands))
        if rows[0]["kind"] != "nozzle":
            raise ValueError(_("{what}: {tag}:{nozzle} is a {kind}, not a nozzle").format(what=what, tag=self.db.tag(sid), nozzle=name, kind=rows[0]["kind"]))
        return rows[0]["name"]

    def _port_hint(self, typical, code):
        """0.15.42: the ports the typical has, and the one meant when only the case differs (a port written 'Vent' in a line)."""
        have = [r[0] for r in self.db.con.execute("SELECT code FROM typical_port WHERE typical_code = ? ORDER BY code", (typical,))]
        same = [c for c in have if c.upper() == str(code).upper()]
        if same:
            return " " + _("(write {code}: the code of a port is in capitals)").format(code=same[0])
        return " " + _("(its ports: {ports})").format(ports=", ".join(have) or "—")

    def resolve_end(self, ref, what: str, typical: str | None = None, instance: int | None = None) -> dict:
        """Endpoint reference -> columns. Plain lines: 'TAG:nozzle' | 'BL-CODE' | '<eid>:PORT'. Typical lines: 'TYPICAL.role:nozzle' | 'port:CODE'."""
        ref = str(ref or "").strip()
        out = {"ref": ref, "sid": None, "nozzle": None, "terminal": None, "eid": None, "port": None}
        if not ref:
            raise ValueError(_("{what}: missing").format(what=what))
        if ref.lower() == OPEN_END:                  # 0.13.11: the object it ended at was deleted — the line stays, this end waits
            out["ref"] = ""
            return out
        if ref.startswith("BL-"):
            out["terminal"] = self.db._id("terminal", ref)
            return out
        if TAP_REF_RE.match(ref):                    # 0.13.0
            raise ValueError(_("{what}: '{ref}' is a tap of a line — a tap carries a mounted object, never a line: two lines join at a tee (TEE)")
                             .format(what=what, ref=ref))
        if ":" not in ref:
            raise ValueError(_("{what}: '{ref}' — write TAG:nozzle, BL-code, <equipment id>:PORT (or, in a typical, TYPICAL.role:nozzle / port:CODE)")
                             .format(what=what, ref=ref))
        left, right = ref.rsplit(":", 1)
        if typical:
            if left == "port":
                if not self.db.scalar("SELECT 1 FROM typical_port WHERE typical_code = ? AND code = ?", (typical, right)):
                    raise KeyError(_("{what}: typical {typical} has no port '{port}'").format(what=what, typical=typical, port=right) + self._port_hint(typical, right))
                out["eid"], out["port"] = instance, right
                out["ref"] = f"{instance}:{right}"
                return out
            m = ROLE_REF_RE.match(left)
            if not m or m[1] != typical:
                raise ValueError(_("{what}: '{ref}' — a typical line refers to its own objects as {typical}.role:nozzle").format(what=what, ref=ref, typical=typical))
            sid = self.db.scalar("SELECT id FROM sub_equipment WHERE equipment_id = ? AND role = ? AND status = 'active'", (instance, m[2]))
            if sid is None:
                raise KeyError(_("{what}: role '{role}' not in typical {typical}").format(what=what, role=m[2], typical=typical))
            out["sid"], out["nozzle"] = sid, self.nozzle(sid, right, what)
            out["ref"] = f"{self.db.tag(sid)}:{out['nozzle']}"
            return out
        if left.isdigit():
            eid = self.db.equipment_ref(left)
            typ = self.db.scalar("SELECT typical_code FROM equipment WHERE id = ?", (eid,))
            if not typ or not self.db.scalar("SELECT 1 FROM typical_port WHERE typical_code = ? AND code = ?", (typ, right)):
                raise KeyError(_("{what}: equipment #{id} has no port '{port}' (ports belong to the instances of a typical)").format(what=what, id=eid, port=right)
                               + (self._port_hint(typ, right) if typ else ""))
            out["eid"], out["port"] = eid, right
            return out
        if not TAG_RE.match(left):
            raise ValueError(_("{what}: '{ref}' is not a 15P tag, a BL- terminal or <equipment id>:PORT").format(what=what, ref=ref))
        sid = self.db.sub_equipment_id(left)
        if self.db.scalar("SELECT status FROM sub_equipment WHERE id = ?", (sid,)) != "active":
            raise KeyError(_("{what}: {tag} is deleted").format(what=what, tag=left))
        out["sid"], out["nozzle"] = sid, self.nozzle(sid, right, what)
        out["ref"] = f"{left}:{out['nozzle']}"
        return out

    def inline_ids(self, refs, what: str, typical: str | None, instance: int | None) -> list[int]:
        out = []
        for ref in refs or []:
            ref = str(ref).strip()
            m = ROLE_REF_RE.match(ref)
            if typical and m:
                sid = self.db.scalar("SELECT id FROM sub_equipment WHERE equipment_id = ? AND role = ? AND status = 'active'", (instance, m[2]))
                if sid is None:
                    raise KeyError(_("{what}: inline role '{role}' not in typical {typical}").format(what=what, role=m[2], typical=typical))
            else:
                sid = self.db.sub_equipment_id(ref)
            cls = self.db.scalar("SELECT class_code FROM sub_equipment WHERE id = ?", (sid,))
            if cls not in self.inline_classes:
                if self.db.scalar("SELECT 1 FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' AND rank = 'mount'", (sid,)):
                    raise ValueError(_("{what}: {tag} ({cls}) does not interrupt the pipe — mount it on a tap of the line ('taps'), not in 'inline'")
                                     .format(what=what, tag=self.db.tag(sid), cls=cls))
                raise ValueError(_("{what}: {tag} ({cls}) is not an in-line class (catalog inline_classes: {classes}) — end the line at its nozzle instead")
                                 .format(what=what, tag=self.db.tag(sid), cls=cls, classes=", ".join(sorted(self.inline_classes))))
            out.append(sid)
        return out

    # ----------------------------------------------------------- sections
    def load(self) -> dict:
        m, c = self.model, self.c
        # --- project services
        def service_rec(i, s):
            if not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,9}", s.get("code", "")):
                raise ValueError(_("service '{code}': 1 to 10 uppercase letters, digits, _ or -").format(code=s.get("code")))
            if not any(g["id"] == s.get("group") for g in styles()["groups"]):
                raise ValueError(_("service {code}: group '{group}' not in line_styles.json").format(code=s["code"], group=s.get("group")))
            c.execute("INSERT INTO line_service (code, title, grp, project, sort) VALUES (?, ?, ?, 1, ?) "
                      "ON CONFLICT(code) DO UPDATE SET title = excluded.title, grp = excluded.grp, project = 1, sort = excluded.sort",
                      (s["code"], s.get("title") or s["code"], s["group"], 1000 + i))
            self.n["services"] += 1
        from .db import SKIPPED
        for i, s in enumerate(m.get("services", [])):
            self.db._guard(_("service {code}").format(code=s.get("code")), service_rec, i, s)
        # --- pipe classes (the project's copy)
        seen = set()

        def class_rec(i, pc):
            code = str(pc.get("code", "")).strip()
            if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,7}", code):
                raise ValueError(_("pipe class '{code}': 1 to 8 uppercase letters, digits, _ or -").format(code=code))
            if code in seen:
                raise ValueError(_("pipe class {code}: code twice").format(code=code))
            seen.add(code)
            lim = pc.get("limits") or []
            for pt in lim:
                if not (isinstance(pt, (list, tuple)) and len(pt) == 2):
                    raise ValueError(_("pipe class {code}: limits are pairs [temperature °C, max pressure bar(g)]").format(code=code))
            c.execute("INSERT INTO pipe_class (code, description, material, tube_standard, joining, connection, gasket, surface_finish_ra_um, rating, "
                      "limits, services, hygienic, note, origin, sort) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                      "ON CONFLICT(code) DO UPDATE SET description = excluded.description, material = excluded.material, tube_standard = excluded.tube_standard, "
                      "joining = excluded.joining, connection = excluded.connection, gasket = excluded.gasket, surface_finish_ra_um = excluded.surface_finish_ra_um, "
                      "rating = excluded.rating, limits = excluded.limits, services = excluded.services, hygienic = excluded.hygienic, note = excluded.note, "
                      "origin = excluded.origin, sort = excluded.sort",
                      (code, pc.get("description") or code, pc.get("material"), pc.get("tube_standard"), pc.get("joining"), pc.get("connection"),
                       pc.get("gasket"), pc.get("surface_finish_ra_um"), pc.get("rating"), json.dumps(lim), json.dumps(pc.get("services") or []),
                       int(bool(pc.get("hygienic"))), pc.get("note"), pc.get("origin"), i))
            c.execute("DELETE FROM pipe_class_dn WHERE pipe_class = ?", (code,))
            for dn, t in (pc.get("dn") or {}).items():
                try:
                    c.execute("INSERT INTO pipe_class_dn (pipe_class, dn, od_mm, wall_mm) VALUES (?, ?, ?, ?)",
                              (code, int(dn), float(t["od_mm"]), float(t["wall_mm"])))
                except (KeyError, TypeError, ValueError):
                    raise ValueError(_("pipe class {code}: dn {dn} needs od_mm and wall_mm").format(code=code, dn=dn)) from None
            self.n["pipe_classes"] += 1
        for i, pc in enumerate(m.get("pipe_classes", [])):
            self.db._guard(_("pipe class {code}").format(code=pc.get("code")), class_rec, i, pc)
        # --- settings
        master = (m.get("master_case") or "").strip()
        if master and self.db.scalar("SELECT id FROM operating_case WHERE code = ?", (master,)) is None:
            raise KeyError(_("master_case '{case}' is not an operating case of the balance").format(case=master))
        c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('master_case', ?)", (master,))
        c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('line_name', ?)", (m.get("line_name") or DEFAULT_NAME,))
        label = m.get("line_label") or "number"
        if label not in ("number", "name"):
            raise ValueError(_("line_label must be 'number' or 'name'"))
        c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('line_label', ?)", (label,))
        if not master and m.get("lines"):
            self.warn(_("no master_case in the piping model: the line list shows no process values until one of the balance cases is named"))
        # --- 0.12.5: retired line numbers of the file, on a database that does not know them yet (another computer)
        for r in m.get("retired_lines", []) or []:
            try:
                num = int(r.get("number"))
            except (TypeError, ValueError):
                continue
            if not self.db.scalar("SELECT 1 FROM line WHERE number = ?", (num,)):
                c.execute("INSERT INTO line (number, status, from_ref, to_ref) VALUES (?, 'deleted', ?, ?)",
                          (num, str(r.get("from") or "?"), str(r.get("to") or "?")))
            nxt = int(self.db.scalar("SELECT value FROM meta WHERE key = 'line_next'") or 1)
            c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('line_next', ?)", (str(max(nxt, num + 1)),))
        # --- 0.12.5: no new line takes a number the file uses (a later line of the file, a number of the other computer)
        used = [int(ln["number"]) for ln in m.get("lines", []) if str(ln.get("number", "")).isdigit()]
        used += [int(v) for ln in m.get("lines", []) for v in (ln.get("numbers") or {}).values() if str(v).isdigit()]
        nxt = max([int(self.db.scalar("SELECT value FROM meta WHERE key = 'line_next'") or 1), int(m.get("line_next") or 0)] + [u + 1 for u in used])
        c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('line_next', ?)", (str(nxt),))
        # --- 0.15.29 (point 21): every line of a typical gets its number in the typical (L1, L2…), never given twice
        self.typical_locals()
        # --- lines
        self.file_numbers = set()
        self.touched = []
        for i, ln in enumerate(m.get("lines", [])):          # 0.11.7: a wrong line is skipped and keeps its previous version
            if not ln.get("typical") and is_open_line(ln):    # 0.16.35 (issue #23): left open by connect — a step, not an error
                self.warn(_("open line from {frm} through {inline}: connect its downstream end — it is loaded when it has one")
                          .format(frm=ln.get("from"), inline=", ".join(str(x) for x in ln.get("inline") or [])))
                continue
            fn = self.load_typical_line if ln.get("typical") else (lambda i_, ln_: self.load_line(i_, ln_, None, None))
            label = _("line {index}").format(index=i + 1) if ln.get("typical") else record_label(i, ln)
            if self.db._guard(label, fn, i, ln) is SKIPPED:
                nums = [ln.get("number")] if ln.get("number") is not None else list((ln.get("numbers") or {}).values())
                self.file_numbers.update(int(x) for x in nums if str(x).isdigit())
        # --- prune
        if self.prune:
            removed = []
            for r in self.db.rows("SELECT id, number FROM line WHERE status = 'active'"):
                if r["number"] not in self.file_numbers:
                    c.execute("UPDATE line SET status = 'deleted' WHERE id = ?", (r["id"],))
                    c.execute("DELETE FROM line_inline WHERE line_id = ?", (r["id"],))
                    c.execute("DELETE FROM line_tap WHERE line_id = ?", (r["id"],))
                    c.execute("DELETE FROM line_value WHERE line_id = ?", (r["id"],))
                    removed.append(_("line {number} (soft — number retired)").format(number=f"{r['number']:04d}"))
            keep = {str(pc.get("code", "")).strip() for pc in m.get("pipe_classes", [])}
            for r in self.db.rows("SELECT code FROM pipe_class"):
                if r["code"] not in keep:
                    c.execute("DELETE FROM pipe_class WHERE code = ?", (r["code"],)); removed.append(_("pipe class {code}").format(code=r["code"]))
            keep = {s["code"] for s in m.get("services", [])}
            for r in self.db.rows("SELECT code FROM line_service WHERE project = 1"):
                if r["code"] not in keep:
                    c.execute("DELETE FROM line_service WHERE code = ?", (r["code"],)); removed.append(_("service {code}").format(code=r["code"]))
            if removed:
                self.n["pruned"] = removed
        # --- 0.12.5: the retired line numbers written into the file (never given again, also by a rebuilt database)
        today = datetime.now().date().isoformat()
        when = {str(r.get("number")): r.get("date") for r in m.get("retired_lines", []) or []}
        ret = [{"number": r["number"], "from": r["from_ref"], "to": r["to_ref"], "date": when.get(str(r["number"])) or today}
               for r in self.db.rows("SELECT number, from_ref, to_ref FROM line WHERE status = 'deleted' ORDER BY number")]
        active_n = {r["number"] for r in self.db.rows("SELECT number FROM line WHERE status = 'active'")}
        mine = {r["number"] for r in ret}
        ret += [r for r in m.get("retired_lines", []) or [] if str(r.get("number", "")).isdigit() and int(r["number"]) not in mine | active_n]
        ret.sort(key=lambda r: int(r["number"]))
        nxt = int(self.db.scalar("SELECT value FROM meta WHERE key = 'line_next'") or 1)
        if int(m.get("line_next") or 0) != nxt:
            m["line_next"] = nxt
            self.n["write_back"] = True
        if ret != (m.get("retired_lines") or []):
            if ret:
                m["retired_lines"] = ret
            else:
                m.pop("retired_lines", None)
            self.n["write_back"] = True
        # --- 0.14.2: the sheets of the P&ID (completed: a sheet for every equipment that has none) — the file records the result
        from .pid import sheets as shm
        res = shm.load(self.db, m)
        self.n["sheets"] = len(m.get("sheets") or [])
        if res["changed"]:
            self.n["write_back"] = True
            self.n["sheets_written"] = True
        if res["notes"]:
            self.n["sheet_notes"] = res["notes"]
        # --- values suggested by the balance, networks
        self.suggest_all()
        self.networks()
        return self.n

    def typical_locals(self) -> None:
        """0.15.29 (point 21 of the list): 'local' of the lines of a typical — L1, L2… per typical, in the order of
        the file the first time; the counter is the largest of the file's 'typical_line_next', the database's and the numbers in
        use, so a number is never given twice (a line removed: its number stays retired), on any computer. Two lines with the
        same number (a line copied by hand): the second gets a new one."""
        m, c = self.model, self.c
        lines = [ln for ln in m.get("lines", []) or [] if isinstance(ln, dict) and ln.get("typical")]
        file_next = m.get("typical_line_next") if isinstance(m.get("typical_line_next"), dict) else {}
        out, changed = dict(file_next), False
        for code in dict.fromkeys(str(ln["typical"]) for ln in lines):
            mine = [ln for ln in lines if str(ln["typical"]) == code]
            used = [int(TYP_LINE_RE.match(str(ln.get("local") or ""))[1]) for ln in mine if TYP_LINE_RE.match(str(ln.get("local") or ""))]
            try:
                fn = int(file_next.get(code) or 1)
            except (TypeError, ValueError):
                fn = 1
            nxt = max([fn, int(self.db.scalar("SELECT value FROM meta WHERE key = ?", (f"typical_line_next:{code}",)) or 1)] + [u + 1 for u in used])
            seen = set()
            for ln in mine:
                cur = str(ln.get("local") or "")
                if not TYP_LINE_RE.match(cur) or cur in seen:
                    if cur and cur in seen:
                        self.warn(_("typical {typical}: two lines are {local} — the second one is now L{n}").format(typical=code, local=cur, n=nxt))
                    elif cur:
                        self.warn(_("typical {typical}: '{local}' is not a number of a line of a typical (L1, L2…) — now L{n}").format(typical=code, local=cur, n=nxt))
                    ln["local"] = f"L{nxt}"
                    nxt += 1
                    changed = True
                seen.add(ln["local"])
            c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"typical_line_next:{code}", str(nxt)))
            out[code] = nxt
        if lines and out != file_next:
            m["typical_line_next"] = {k: out[k] for k in sorted(out)}
            changed = True
        if changed:
            self.n["write_back"] = True

    def load_typical_line(self, i: int, ln: dict) -> None:
        typ = ln["typical"]
        if self.db.scalar("SELECT code FROM typical WHERE code = ?", (typ,)) is None:
            raise KeyError(_("line {index}: typical '{typical}' does not exist (load the PFD model first)").format(index=i + 1, typical=typ))
        instances = [r["id"] for r in self.db.rows("SELECT id FROM equipment WHERE typical_code = ? AND status = 'active' ORDER BY n, id", (typ,))]
        if not instances:
            if ln.get("numbers"):                    # 0.15.3: the instances were all deleted — their numbers are retired by the prune
                ln.pop("numbers")
                self.n["write_back"] = True
            self.warn(_("line {index} of typical {typical}: no instance yet — loaded with the first instance").format(index=i + 1, typical=typ))
            return
        numbers = {str(k): v for k, v in (ln.get("numbers") or {}).items() if str(k) in {str(e) for e in instances}}   # instances gone: their numbers are retired by the prune
        for eid in instances:
            num = numbers.get(str(eid))
            got = self.load_line(i, ln, typ, eid, number=num)
            if got != num:
                numbers[str(eid)] = got
        if numbers != {str(k): v for k, v in (ln.get("numbers") or {}).items()}:
            ln["numbers"] = {k: numbers[k] for k in sorted(numbers, key=int)}
            self.n["write_back"] = True

    def load_line(self, i: int, ln: dict, typical: str | None, instance: int | None, number=None) -> int:
        c = self.c
        what = _("line {index}").format(index=i + 1) + (f" ({typical} #{instance})" if typical else "")
        number = ln.get("number") if typical is None else number
        f = self.resolve_end(ln.get("from"), what + " from", typical, instance)
        t = self.resolve_end(ln.get("to"), what + " to", typical, instance)
        if f["ref"] == t["ref"] and f["ref"]:
            raise ValueError(_("{what}: from and to are the same nozzle ({ref})").format(what=what, ref=f["ref"]))
        for end in (f, t):                           # 0.13.0: a nozzle carries a line or a mounted object, not both
            if end["sid"] is not None:
                m = self.db.scalar("SELECT id FROM sub_equipment WHERE mounted_on_id = ? AND mounted_on_nozzle = ? AND status = 'active'", (end["sid"], end["nozzle"]))
                if m is not None:
                    raise ValueError(_("{what}: {ref} carries the mounted object {item} — a nozzle carries a line or a mounted object, not both")
                                     .format(what=what, ref=end["ref"], item=self.db.tag(m)))
        service = (ln.get("service") or "").strip() or None
        if service and self.db.scalar("SELECT code FROM line_service WHERE code = ?", (service,)) is None:
            codes = ", ".join(r["code"] for r in self.db.rows("SELECT code FROM line_service ORDER BY project, sort, code"))
            raise KeyError(_("{what}: service '{service}' not in line_styles.json nor in the model's 'services' — services: {codes}").format(what=what, service=service, codes=codes))
        pcls = (ln.get("pipe_class") or "").strip() or None
        if pcls and self.db.scalar("SELECT code FROM pipe_class WHERE code = ?", (pcls,)) is None:
            raise KeyError(_("{what}: pipe class '{code}' not in the model's 'pipe_classes' (import it: openpnid pipeclass import {code})").format(what=what, code=pcls))
        dn = ln.get("dn")
        if dn not in (None, ""):
            try:
                dn = int(dn)
            except (TypeError, ValueError):
                raise ValueError(_("{what}: dn must be an integer (nominal size, e.g. 50)").format(what=what)) from None
        else:
            dn = None
        rank = ln.get("rank") or "main"
        if rank not in RANKS:
            raise ValueError(_("{what}: rank '{rank}' must be main or secondary").format(what=what, rank=rank))
        stream_id = None
        if ln.get("stream") not in (None, ""):
            if typical:
                raise ValueError(_("{what}: 'stream' is not allowed on a typical line (each instance has its own streams): type the values").format(what=what))
            stream_id = self.db.stream_id(str(ln["stream"]), "PFD")
        fraction = float(ln.get("fraction", 1) or 1)
        if fraction <= 0 or fraction > 1:
            raise ValueError(_("{what}: fraction must be between 0 and 1").format(what=what))
        utility = (ln.get("utility") or "").strip() or None
        if utility and self.db.scalar("SELECT id FROM utility WHERE code = ?", (utility,)) is None:
            raise KeyError(_("{what}: utility '{code}' not in the PFD model's 'utilities'").format(what=what, code=utility))
        if stream_id and utility:
            raise ValueError(_("{what}: give either 'stream' or 'utility', not both").format(what=what))
        master_id = None
        if ln.get("master_case"):
            master_id = self.db._id("operating_case", ln["master_case"])
        inl = self.inline_ids(ln.get("inline"), what, typical, instance)

        def num(key):
            v = ln.get(key)
            if v in (None, ""):
                return None
            if isinstance(v, (list, tuple)):
                v = v[0]
            try:
                return float(v)
            except (TypeError, ValueError):
                raise ValueError(_("{what}: {key} must be a number").format(what=what, key=key)) from None
        cols = dict(line_client=ln.get("line_client"), service=service, fluid=ln.get("fluid"), pipe_class=pcls, dn=dn, rank=rank,
                    from_ref=f["ref"], from_sub_equipment_id=f["sid"], from_nozzle=f["nozzle"], from_terminal_id=f["terminal"],
                    from_equipment_id=f["eid"], from_port=f["port"],
                    to_ref=t["ref"], to_sub_equipment_id=t["sid"], to_nozzle=t["nozzle"], to_terminal_id=t["terminal"],
                    to_equipment_id=t["eid"], to_port=t["port"],
                    stream_id=stream_id, fraction=fraction, utility=utility, insulation=ln.get("insulation") or None,
                    insulation_thickness=num("insulation_thickness"), tracing=ln.get("tracing") or None,
                    design_pressure=num("design_pressure"), design_temperature=num("design_temperature"), test=ln.get("test") or None,
                    master_case_id=master_id, typical_code=typical, from_typical=1 if typical else 0, note=ln.get("note") or None, sort=i, status="active",
                    typical_local=(ln.get("local") or None) if typical else None,
                    scope=None if typical else _scope_of(ln.get("scope"), what, self.n["warnings"]),     # 0.16.55 (issue #31)
                    proposed=",".join(proposed_fields(ln)) or None)                                    # 0.17.1
        lid = None
        if number not in (None, ""):
            number = int(number)
            lid = self.db.scalar("SELECT id FROM line WHERE number = ?", (number,))
        fresh = lid is None or self.db.scalar("SELECT status FROM line WHERE id = ?", (lid,)) != "active"     # new, or restored with its number
        if lid is None:
            if number in (None, ""):
                number = self.next_number()
                if typical is None:
                    ln["number"] = number
                self.n["write_back"] = True
                self.n["new_lines"].append(f"{number:04d}")
            else:                                   # explicit number on a new line: keep the counter ahead of it
                nxt = int(self.db.scalar("SELECT value FROM meta WHERE key = 'line_next'") or 1)
                c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('line_next', ?)", (str(max(nxt, number + 1)),))
            keys = ["number"] + list(cols)
            c.execute(f"INSERT INTO line ({', '.join(keys)}) VALUES ({', '.join('?' * len(keys))})", [number] + list(cols.values()))
            lid = self.db.scalar("SELECT id FROM line WHERE number = ?", (number,))
        else:
            if number in self.file_numbers:
                raise ValueError(_("{what}: number {number} used twice in the file").format(what=what, number=f"{number:04d}"))
            sets = ", ".join(f"{k} = ?" for k in cols)
            c.execute(f"UPDATE line SET {sets} WHERE id = ?", list(cols.values()) + [lid])
        self.file_numbers.add(number)
        c.execute("DELETE FROM line_inline WHERE line_id = ?", (lid,))
        for k, sid in enumerate(inl):
            c.execute("INSERT OR REPLACE INTO line_inline (line_id, sub_equipment_id, sort) VALUES (?, ?, ?)", (lid, sid, k))
        self.load_taps(lid, number, ln, what, typical, instance, inl, fresh)
        self.load_values(lid, ln, what)
        self.touched.append((lid, ln))
        self.n["lines"] += 1
        return number

    def _tap_object(self, ref, what: str, typical: str | None, instance: int | None) -> int:
        """The object a tap names (its 'item', or the in-line object it comes 'after'): a 15P tag, or TYPICAL.role / role in a typical."""
        ref = str(ref).strip()
        if typical:
            m = ROLE_REF_RE.match(ref)
            role = m[2] if m and m[1] == typical else ref
            sid = self.db.scalar("SELECT id FROM sub_equipment WHERE equipment_id = ? AND role = ? AND status = 'active'", (instance, role))
            if sid is None:
                raise KeyError(_("{what}: role '{role}' not in typical {typical}").format(what=what, role=role, typical=typical))
            return sid
        sid = self.db.sub_equipment_id(ref)
        if self.db.scalar("SELECT status FROM sub_equipment WHERE id = ?", (sid,)) != "active":
            raise KeyError(_("{what}: {tag} is deleted").format(what=what, tag=ref))
        return sid

    def load_taps(self, lid: int, number: int, ln: dict, what: str, typical: str | None, instance: int | None, inl: list[int], fresh: bool = False) -> None:
        """0.13.0: taps of the line — [{name?, role?, item?, after?, note?}]. The names are given here (T1, T2…: the counter is
        the largest of the file's 'tap_next', the database's and the names in use, so a name is never given twice, on any computer)
        and written back; a typical line gives the same names to the taps of every instance."""
        c = self.c
        taps = ln.get("taps")
        if taps in (None, ""):
            taps = []
        if not isinstance(taps, list) or any(not isinstance(t, dict) for t in taps):
            raise ValueError(_("{what}: 'taps' is a list of records {{name, role, item, after}}").format(what=what))
        try:                                         # the counters: whole numbers from 1
            file_next = ln.get("tap_next")
            if isinstance(file_next, bool) or (file_next not in (None, "") and (int(file_next) != float(file_next) or int(file_next) < 1)):
                raise ValueError
            file_next = int(file_next or 1)
        except (TypeError, ValueError):
            raise ValueError(_("{what}: tap_next '{value}' — the counter of the tap names, a whole number written by the Load: remove it")
                             .format(what=what, value=ln.get("tap_next"))) from None
        db_next = int(self.db.scalar("SELECT tap_next FROM line WHERE id = ?", (lid,)) or 1)
        known = {r["name"] for r in self.db.rows("SELECT name FROM line_tap WHERE line_id = ?", (lid,))}
        used = set()
        for tp in taps:
            if tp.get("note") is not None and not isinstance(tp["note"], (str, int, float)):
                raise ValueError(_("{what}: the note of a tap is a text").format(what=what))
            name = str(tp.get("name") or "").strip()
            if name:
                if not TAP_NAME_RE.match(name):
                    raise ValueError(_("{what}: tap name '{name}' — the names are T1, T2… and are given by the Load: leave it empty for a new tap").format(what=what, name=name))
                if name in used:
                    raise ValueError(_("{what}: tap {name} twice").format(what=what, name=name))
                if not fresh and name not in known and int(TAP_NAME_RE.match(name)[1]) < db_next:
                    # the database gave this name on this line once, and the tap is gone: typed again by hand, or an old tap renamed
                    raise ValueError(_("{what}: tap name {name} was given on this line before and is retired — a name is never given again: leave it empty for a new tap "
                                       "(a tap is not renamed)").format(what=what, name=name))
                used.add(name)
        nxt = max([db_next, file_next] + [int(TAP_NAME_RE.match(x)[1]) + 1 for x in used])
        rows = []
        here = {}                                    # the objects of this line's taps: one object, one tap
        for k, tp in enumerate(taps):
            name = str(tp.get("name") or "").strip()
            label = _("{what} tap {tap}").format(what=what, tap=name or f"#{k + 1}")
            role = str(tp.get("role") or "").strip() or None
            if role and not TAP_ROLE_RE.match(role):
                raise ValueError(_("{label}: role '{role}' — a short lowercase word: instrument, drain, vent, sample, spare…").format(label=label, role=role))
            after = None
            if str(tp.get("after") or "").strip():
                after = self._tap_object(tp["after"], label + " after", typical, instance)
                if after not in inl:
                    raise ValueError(_("{label}: after '{ref}' — not an in-line object of this line (leave it empty for a tap before the first one)")
                                     .format(label=label, ref=tp["after"]))
            sid = None
            if str(tp.get("item") or "").strip() not in ("", "-"):
                sid = self._tap_object(tp["item"], label + " item", typical, instance)
                tag = self.db.tag(sid)
                if sid in inl:
                    raise ValueError(_("{label}: {tag} is in-line on this line — an object is either crossed by the line or mounted on a tap").format(label=label, tag=tag))
                if sid in here or sid in self.tap_items:
                    raise ValueError(_("{label}: {tag} is already on the tap {other} — one object, one place")
                                     .format(label=label, tag=tag, other=here.get(sid) or self.tap_items[sid]))
                here[sid] = f"L{number:04d}:{name or '#' + str(k + 1)}"
                host = self.db.rows("SELECT ht.tag15p AS tag, se.mounted_on_nozzle AS noz FROM sub_equipment se JOIN v_tag ht ON ht.sub_equipment_id = se.mounted_on_id "
                                    "WHERE se.id = ?", (sid,))
                if host:
                    raise ValueError(_("{label}: {tag} is already mounted on {host} (PFD model, field mounted_on) — one object, one place")
                                     .format(label=label, tag=tag, host=f"{host[0]['tag']}:{host[0]['noz']}"))
                other = self.db.scalar("SELECT l.number FROM line_inline li JOIN line l ON l.id = li.line_id WHERE li.sub_equipment_id = ? AND l.status = 'active' "
                                       "AND l.id <> ?", (sid, lid))
                if other is not None and not self._leaves_inline(other, tag):
                    raise ValueError(_("{label}: {tag} is in-line on line {line} — an object is either crossed by a line or mounted on a tap")
                                     .format(label=label, tag=tag, line=f"{other:04d}"))
            if not name:
                name = f"T{nxt}"
                nxt += 1
                tp["name"] = name                    # written back: the file records what the database decided
                self.n["write_back"] = True
            rows.append((name, role, (inl.index(after) + 1 if after is not None else 0) * 1000 + k, after, sid, tp.get("note") or None))
        for name, _role, _sort, _after, sid, _note in rows:      # nothing is claimed before the whole line is right
            if sid is not None:
                self.tap_items[sid] = f"L{number:04d}:{name}"
        c.execute("DELETE FROM line_tap WHERE line_id = ?", (lid,))
        for name, role, sort, after, sid, note in rows:
            c.execute("INSERT INTO line_tap (line_id, name, role, sort, after_sub_equipment_id, sub_equipment_id, note) VALUES (?, ?, ?, ?, ?, ?, ?)",
                      (lid, name, role, sort, after, sid, None if note is None else str(note)))
        c.execute("UPDATE line SET tap_next = ? WHERE id = ?", (nxt, lid))
        if (nxt > 1 or ln.get("tap_next") not in (None, "")) and ln.get("tap_next") != nxt:
            ln["tap_next"] = nxt                     # the counter in the file: a tap removed here is not named again on the other computer
            self.n["write_back"] = True
        self.n["taps"] += len(rows)

    def _leaves_inline(self, number: int, tag: str) -> bool:
        """The line `number` is in this file and no longer names `tag` in 'inline': the object is being moved in this very load
        (the database still has the old row when that line comes later in the file)."""
        for ln in self.model.get("lines", []) or []:
            if isinstance(ln, dict) and not ln.get("typical") and str(ln.get("number") or "").isdigit() and int(ln["number"]) == number:
                inl = ln.get("inline")
                return isinstance(inl, (list, type(None))) and tag not in [str(x).strip() for x in inl or []]
        return False

    def load_values(self, lid: int, ln: dict, what: str) -> None:
        """values: {CASE: {property: value | [value, uom?, status?, source?]}} — the file's values; the suggestions come after."""
        c = self.c
        c.execute("DELETE FROM line_value WHERE line_id = ?", (lid,))
        uoms = {r["code"]: r["uom"] for r in self.db.rows("SELECT code, uom FROM stream_property")}
        for case, props in (ln.get("values") or {}).items():
            cid = self.db.scalar("SELECT id FROM operating_case WHERE code = ?", (case,))
            if cid is None:
                raise KeyError(_("{what}: values on case '{case}', not an operating case of the balance").format(what=what, case=case))
            for prop, spec in (props or {}).items():
                if prop not in uoms:
                    raise KeyError(_("{what}: property '{property}' not in stream_property (base catalog or the balance model's 'properties')").format(what=what, property=prop))
                if isinstance(spec, (list, tuple)):
                    spec = list(spec) + [None] * (4 - len(spec))
                    value, uom, status, source = spec[:4]
                else:
                    value, uom, status, source = spec, None, None, None
                if value in (None, ""):
                    continue
                status = status or "manual"
                if status not in VALUE_STATUS:
                    raise ValueError(_("{what}: value status '{status}' not in {allowed}").format(what=what, status=status, allowed=VALUE_STATUS))
                c.execute("INSERT OR REPLACE INTO line_value (line_id, case_id, property, value, uom, status, source) VALUES (?, ?, ?, ?, ?, ?, ?)",
                          (lid, cid, prop, str(value), uom or uoms[prop], status, source))
                self.n["values"] += 1

    # ----------------------------------------------------------- suggestions (D4)
    def suggest_all(self) -> None:
        cases = [dict(r) for r in self.db.rows("SELECT id, code FROM operating_case ORDER BY sort, code")]
        if not cases:
            return
        uoms = {r["code"]: r["uom"] for r in self.db.rows("SELECT code, uom FROM stream_property")}
        lines = {r["id"]: dict(r) for r in self.db.rows("SELECT * FROM line WHERE status = 'active'")}
        util = {r["code"]: dict(r) for r in self.db.rows("SELECT code, uom FROM utility")}
        sugg = {}                                   # (line id, case id) -> {prop: (value, uom, source)}
        eff = {}                                    # (line id, case id) -> {prop: (value, uom)}: the engineer's values (manual / confirmed)
        for r in self.db.rows("SELECT line_id, case_id, property, value, uom FROM line_value WHERE status <> 'suggested'"):
            eff.setdefault((r["line_id"], r["case_id"]), {})[r["property"]] = (r["value"], r["uom"])
        for lid, l in lines.items():
            for oc in cases:
                s = {}
                if l["stream_id"]:
                    num = self.db.scalar("SELECT number FROM stream WHERE id = ?", (l["stream_id"],))
                    src = _("stream {number}").format(number=num) + (f" × {l['fraction']:g}" if l["fraction"] != 1 else "")
                    for r in self.db.rows("SELECT property, value, uom FROM stream_value WHERE stream_id = ? AND case_id = ?", (l["stream_id"], oc["id"])):
                        if r["property"] not in LINE_PROPS:
                            continue
                        v = r["value"]
                        if r["property"] in FLOW_PROPS:
                            try:
                                v = _fmt(float(v) * l["fraction"])
                            except ValueError:
                                continue
                        s[r["property"]] = (v, r["uom"], src)
                elif l["utility"] and l["utility"] in util:
                    eid = None
                    for side in ("to", "from"):
                        sid = l[f"{side}_sub_equipment_id"]
                        if sid:
                            eid = self.db.scalar("SELECT equipment_id FROM sub_equipment WHERE id = ?", (sid,))
                            cls = self.db.scalar("SELECT class_code FROM sub_equipment WHERE id = ?", (sid,))
                            if cls in self.functional_classes or cls in self.inline_classes:
                                eid = None              # a tee or a valve consumes nothing: the sum of the branches comes below
                            if eid:
                                break
                    if eid:
                        v = self.db.scalar("SELECT uc.value FROM utility_consumption uc JOIN utility u ON u.id = uc.utility_id "
                                           "WHERE uc.equipment_id = ? AND uc.case_id = ? AND u.code = ?", (eid, oc["id"], l["utility"]))
                        if v is not None:
                            uom = util[l["utility"]]["uom"]
                            prop = "mass_flow" if uom in ("kg/h", "t/h", "kg/s") else ("vol_flow" if uom in ("m3/h", "Nm3/h", "l/h", "l/min") else None)
                            if prop:
                                s[prop] = (_fmt(float(v)), uom, _("consumption #{id} {utility}").format(id=eid, utility=l["utility"]))
                if s:
                    sugg[(lid, oc["id"])] = s
        # headers and branches through fittings / in-line objects: the sum of what is connected beyond the object
        by_end = {}
        for lid, l in lines.items():
            for side in ("from", "to"):
                sid = l[f"{side}_sub_equipment_id"]
                if sid:
                    by_end.setdefault(sid, []).append(lid)
        passthrough = {sid for sid in by_end if self.db.scalar("SELECT class_code FROM sub_equipment WHERE id = ?", (sid,)) in (self.functional_classes | self.inline_classes)}
        for _round in range(len(lines) + 1):
            changed = False
            for lid, l in lines.items():
                if l["stream_id"] or (l["utility"] and any((lid, oc["id"]) in sugg for oc in cases)):
                    continue
                for oc in cases:
                    if (lid, oc["id"]) in sugg:
                        continue
                    for side in ("from", "to"):
                        sid = l[f"{side}_sub_equipment_id"]
                        if sid not in passthrough:
                            continue
                        others = [o for o in by_end[sid] if o != lid]
                        if not others or not all((o, oc["id"]) in sugg or (o, oc["id"]) in eff for o in others):
                            continue
                        total, best, best_flow = {}, None, -1.0
                        for o in others:
                            so = dict(sugg.get((o, oc["id"]), {}))
                            so.update({p: (v, u, "") for p, (v, u) in eff.get((o, oc["id"]), {}).items()})   # the engineer's values win
                            for p in FLOW_PROPS:
                                if p in so:
                                    try:
                                        total[p] = (total.get(p, (0.0, so[p][1]))[0] + float(so[p][0]), so[p][1])
                                    except ValueError:
                                        pass
                            fl = float(so["mass_flow"][0]) if "mass_flow" in so and _isnum(so["mass_flow"][0]) else 0.0
                            if fl > best_flow:
                                best, best_flow = so, fl
                        if not total and not best:
                            continue
                        src = _("sum of {lines}").format(lines=", ".join(f"{lines[o]['number']:04d}" for o in others))
                        s = {p: (_fmt(v), u, src) for p, (v, u) in total.items()}
                        for p in LINE_PROPS:
                            if p not in FLOW_PROPS and best and p in best:
                                s[p] = (best[p][0], best[p][1], src)
                        if s:
                            sugg[(lid, oc["id"])] = s
                            changed = True
                        break
            if not changed:
                break
        # apply: suggested rows follow the balance; manual / confirmed rows keep their value and record the suggestion
        file_lines = {lid: ln for lid, ln in self.touched}
        for (lid, cid), s in sugg.items():
            case = next(oc["code"] for oc in cases if oc["id"] == cid)
            ln = file_lines.get(lid)
            for prop, (value, uom, src) in s.items():
                row = self.db.rows("SELECT status, value FROM line_value WHERE line_id = ? AND case_id = ? AND property = ?", (lid, cid, prop))
                if row and row[0]["status"] != "suggested":
                    self.c.execute("UPDATE line_value SET suggested = ? WHERE line_id = ? AND case_id = ? AND property = ?", (str(value), lid, cid, prop))
                    continue
                self.c.execute("INSERT OR REPLACE INTO line_value (line_id, case_id, property, value, uom, status, source, suggested) VALUES (?, ?, ?, ?, ?, 'suggested', ?, ?)",
                               (lid, cid, prop, str(value), uom or uoms.get(prop, ""), src, str(value)))
                if ln is not None and not ln.get("typical"):
                    vals = ln.setdefault("values", {}).setdefault(case, {})
                    new = [float(value) if _isnum(value) else value, uom or uoms.get(prop, ""), "suggested", src]
                    if isinstance(new[0], float) and new[0].is_integer():
                        new[0] = int(new[0])
                    if vals.get(prop) != new:
                        vals[prop] = new
                        self.n["write_back"] = True
        # a suggested value in the file that the balance no longer gives: drop it from the file (it is not an engineer's value)
        for lid, ln in self.touched:
            if ln.get("typical"):
                continue
            for case, props in list((ln.get("values") or {}).items()):
                cid = self.db.scalar("SELECT id FROM operating_case WHERE code = ?", (case,))
                for prop, spec in list(props.items()):
                    st = spec[2] if isinstance(spec, (list, tuple)) and len(spec) > 2 else None
                    if st == "suggested" and prop not in sugg.get((lid, cid), {}):
                        del props[prop]
                        self.c.execute("DELETE FROM line_value WHERE line_id = ? AND case_id = ? AND property = ?", (lid, cid, prop))
                        self.n["write_back"] = True
                if not props:
                    del ln["values"][case]
            if "values" in ln and not ln["values"]:
                del ln["values"]

    # ----------------------------------------------------------- networks (D5)
    def networks(self) -> None:
        lines = {r["id"]: dict(r) for r in self.db.rows("SELECT id, number, from_sub_equipment_id, to_sub_equipment_id FROM line WHERE status = 'active'")}
        parent = {lid: lid for lid in lines}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra
        by_obj = {}
        pass_classes = self.functional_classes | self.inline_classes
        for lid, l in lines.items():
            for sid in (l["from_sub_equipment_id"], l["to_sub_equipment_id"]):
                if sid and self.db.scalar("SELECT class_code FROM sub_equipment WHERE id = ?", (sid,)) in pass_classes:
                    by_obj.setdefault(sid, []).append(lid)
        for sid, lids in by_obj.items():
            for other in lids[1:]:
                union(lids[0], other)
        low = {}
        for lid in lines:
            r = find(lid)
            low[r] = min(low.get(r, lines[lid]["number"]), lines[lid]["number"])
        for lid in lines:
            self.c.execute("UPDATE line SET network = ? WHERE id = ?", (low[find(lid)], lid))


def set_line_values(rec: dict, old_values: dict | None, written: dict, status: str = "manual", confirm_proposed: bool = False) -> None:
    """0.15.134 (prerequisite S1 of the AI operations): the values of a line written by a person (the form of the line, later the
    operation line_values_set) — `written` = {(case, property): text}. A value written is 'manual'; an empty text takes the value
    away (the next suggest writes the suggested one again); a value equal to the one there keeps its status (a suggested value
    stays suggested). The unit of a value written is the one of the value it replaces. Writes rec['values'] (or takes it away
    when nothing is left)."""
    values = json.loads(json.dumps(old_values or {}))
    if confirm_proposed:                              # 0.16.1 (D4): a person confirms what an AI proposed — it becomes manual
        for props in values.values():
            for k, v in (props or {}).items():
                if isinstance(v, list) and len(v) > 2 and v[2] == "proposed":
                    v[2] = "manual"
    for (case, prop), raw in written.items():
        raw = (raw or "").strip() if isinstance(raw, str) else raw
        cur = (values.get(case) or {}).get(prop)
        cur_val = cur[0] if isinstance(cur, (list, tuple)) else cur
        if raw in ("", None):
            if cur is not None:
                del values[case][prop]
            continue
        val = raw
        if isinstance(raw, str):
            try:
                val = float(raw)
                if val.is_integer():
                    val = int(val)
            except ValueError:
                val = raw
        if cur is not None and str(cur_val) == str(val) and status in ("manual", "proposed"):
            continue                                      # unchanged: keeps its status (suggested stays suggested)
        uom = cur[1] if isinstance(cur, (list, tuple)) and len(cur) > 1 else ""
        values.setdefault(case, {})[prop] = [val, uom, status, ""]        # 0.16.1: an AI writes proposed (D4)
    for case in list(values):
        if not values[case]:
            del values[case]
    if values:
        rec["values"] = values
    else:
        rec.pop("values", None)


def _isnum(v) -> bool:
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


def _fmt(v: float) -> str:
    return f"{v:.6g}"


def load_piping(db: ProjectDB, model: dict, prune: bool) -> dict:
    return PipingLoader(db, model, prune).load()


# ------------------------------------------------------------------ checks
UTILITY_GROUPS = ("steam", "condensate", "cooling_water", "chilled_water", "hot_water", "air", "nitrogen", "vacuum", "water")   # service groups fed by a header


UTILITY_THROUGH_ROLES = {"shell_in", "shell_out", "tube_in", "tube_out", "hot_in", "hot_out", "cold_in", "cold_out", "jacket_in", "jacket_out",
                         "coil_in", "coil_out", "heating_in", "heating_out", "steam_in", "steam_out", "condensate_out"}   # 0.16.49 (issue #29)


def utility_services() -> set[str]:
    """Service codes of the utility kind (line_styles.json groups): their lines must lead back to a utility terminal (0.11.10)."""
    return {x["code"] for x in styles().get("services", []) if x.get("group") in UTILITY_GROUPS}


def check_utility_sources(db: ProjectDB, lines: list[dict]) -> list[str]:
    """0.11.10: a utility reaches the plant through a battery-limit terminal of kind utility (the header). Every network with
    a utility line must contain one; a utility terminal must carry its utility and be connected."""
    issues = []
    util_codes = {r["code"] for r in db.rows("SELECT code FROM utility")}
    svc_codes = {r["code"] for r in db.rows("SELECT code FROM line_service")}
    for t in db.rows("SELECT * FROM terminal WHERE kind = 'utility' ORDER BY code"):
        if not t["utility"]:
            issues.append("warn: " + _("terminal {code} is a utility terminal without its utility — set 'utility' (PFD utilities: {codes})")
                          .format(code=t["code"], codes=", ".join(sorted(util_codes)) or "—"))
        elif util_codes and t["utility"] not in util_codes:
            issues.append("warn: " + _("terminal {code}: utility '{utility}' is not in the PFD model's 'utilities'").format(code=t["code"], utility=t["utility"]))
        if t["service"] and svc_codes and t["service"] not in svc_codes:
            issues.append("warn: " + _("terminal {code}: service '{service}' is not a line service").format(code=t["code"], service=t["service"]))
        if not db.scalar("SELECT 1 FROM line WHERE status = 'active' AND (from_terminal_id = ? OR to_terminal_id = ?)", (t["id"], t["id"])):
            issues.append("warn: " + _("utility terminal {code} ({utility}) has no line — the header is not connected to anything yet")
                          .format(code=t["code"], utility=t["utility"] or "?"))
    usvc = utility_services()
    nets = {}
    for l in lines:
        nets.setdefault(l["network"], []).append(l)
    # networks joined through a port of an instance (the header line ends at <eid>:PORT, the typical's line starts at port:PORT)
    parent = {n: n for n in nets}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    by_port = {}
    for net, ls in nets.items():
        for l in ls:
            raw = db.rows("SELECT from_equipment_id, from_port, to_equipment_id, to_port FROM line WHERE id = ?", (l["line_id"],))[0]
            for eid, port in ((raw["from_equipment_id"], raw["from_port"]), (raw["to_equipment_id"], raw["to_port"])):
                if eid is not None and port:
                    other = by_port.setdefault((eid, port), net)
                    parent[find(net)] = find(other)
    # 0.16.49 (issue #29): a utility goes on through a consumer — a utility in series through two exchangers (supply → HE1 → HE2 →
    # return): the networks of the utility lines of the same family (style group: chilled water, steam…) on one object are joined
    group_of = {x["code"]: x.get("group") for x in styles().get("services", [])}
    at_object = {}
    for net, ls in nets.items():
        for l in ls:
            fam = group_of.get(l["service"]) if l["service"] in usvc else None
            if not fam:
                continue
            raw = db.rows("SELECT from_sub_equipment_id AS f, from_nozzle AS fn, to_sub_equipment_id AS t, to_nozzle AS tn FROM line WHERE id = ?", (l["line_id"],))[0]
            for sid, noz in ((raw["f"], raw["fn"]), (raw["t"], raw["tn"])):
                role = db.scalar("SELECT role FROM component WHERE sub_equipment_id = ? AND name = ?", (sid, noz)) if sid and noz else None
                if role in UTILITY_THROUGH_ROLES:          # the utility side of an exchanger, a jacket, a coil — not a vessel full of it
                    other = at_object.setdefault((sid, fam), net)
                    parent[find(net)] = find(other)
    groups = {}
    for net in nets:
        groups.setdefault(find(net), []).append(net)
    for root, members in sorted(groups.items()):
        ls = [l for n in members for l in nets[n]]
        ul = [l for l in ls if l["service"] in usvc]
        if not ul:
            continue
        has_terminal = any(db.scalar("SELECT 1 FROM line l JOIN terminal t ON t.id IN (l.from_terminal_id, l.to_terminal_id) WHERE l.id = ? AND t.kind = 'utility'", (l["line_id"],)) for l in ls)
        # 0.15.141 (D7 = b): a utility made inside the plant — a utility line on a nozzle of a producer (equipment_catalog ›
        # utility_producer_classes: compressor or ejector for vacuum, boiler, heat pump, cooling tower) leads back to its source
        producers = set(db.catalog.get("utility_producer_classes", []))
        made_here = producers and any(db.scalar("SELECT 1 FROM line l JOIN sub_equipment se ON se.id IN (l.from_sub_equipment_id, l.to_sub_equipment_id) "
                                                f"WHERE l.id = ? AND se.class_code IN ({','.join('?' * len(producers))})", (l["line_id"], *sorted(producers)))
                                      for l in ul)
        if not has_terminal and not made_here:
            issues.append("warn: " + _("utility line(s) {numbers} ({services}, network {net}) do not lead back to a utility terminal — connect the header "
                                       "(a BFD terminal of kind utility, e.g. BL-STEAM) or the object that makes that utility (compressor, ejector, boiler, heat pump, cooling tower)")
                          .format(numbers=", ".join(l["number4"] for l in ul[:6]) + (" …" if len(ul) > 6 else ""), services=", ".join(sorted({l["service"] for l in ul})),
                                  net=", ".join(sorted(members))))
    return issues


def tie_ins(db: ProjectDB) -> list[dict]:
    """0.15.40 (point 31.E of the list): the tie-in list — one row per port of every instance of a typical: instance, unit,
    typical, port, direction, kind, service and DN of the port, and what joins it inside the typical (the line of the typical L7,
    or a connection) and outside (the line of the plant with its number, service and DN, or a connection; 'open' when nothing)."""
    out = []
    try:
        rows = db.rows("SELECT e.id, e.name, e.n, e.typical_code, c.code || u.code AS unit_full, tp.code, tp.name AS pname, tp.direction, tp.kind, "
                       "tp.service, tp.size FROM equipment e JOIN typical_port tp ON tp.typical_code = e.typical_code JOIN unit u ON u.id = e.unit_id "
                       "JOIN cell c ON c.id = u.cell_id WHERE e.status = 'active' ORDER BY c.code || u.code, e.typical_code, e.n, e.id, tp.sort, tp.code")
    except sqlite3.OperationalError:
        return out
    for r in rows:
        inside, outside = [], []
        for ln in db.rows("SELECT number, service, dn, from_typical, typical_local, from_equipment_id AS fe, from_port AS fp FROM line WHERE status = 'active' "
                          "AND ((from_equipment_id = ? AND from_port = ?) OR (to_equipment_id = ? AND to_port = ?)) ORDER BY number",
                          (r["id"], r["code"], r["id"], r["code"])):
            more = "".join(f" {x}" for x in (ln["service"], f"DN{ln['dn']}" if ln["dn"] else None) if x)
            if ln["from_typical"]:                        # the line of the typical: its number in the typical (L7), the same on every instance
                inside.append((ln["typical_local"] or f"{ln['number']:04d}") + more)
            else:
                outside.append(f"{ln['number']:04d}" + more)
        ref = f"{r['id']}:{r['code']}"
        for cn_ in db.rows("SELECT from_ref, to_ref, from_typical, type FROM connection WHERE from_ref = ? OR to_ref = ?", (ref, ref)):
            other = cn_["to_ref"] if cn_["from_ref"] == ref else cn_["from_ref"]
            (inside if cn_["from_typical"] else outside).append(other + (f" ({cn_['type']})" if cn_["type"] else ""))
        out.append({"instance": f"#{r['id']} {r['name']}", "equipment_id": r["id"], "unit": r["unit_full"], "typical": r["typical_code"], "port": r["code"],
                    "name": r["pname"], "direction": r["direction"], "kind": r["kind"] or "process", "service": r["service"] or "",
                    "size": "" if r["size"] is None else f"{r['size']:g}", "inside": ", ".join(inside), "outside": ", ".join(outside)})
    return out


def check_ports(db: ProjectDB) -> list[str]:
    """0.15.39 (point 31.D of the list): the ports of the typicals that have an instance, on every instance — a port
    joined to nothing inside the typical, a port of an instance joined to nothing outside, a port whose lines inside and outside
    have another service or DN (only when both are written), a process / utility port named by a connection or a signal / power port
    named by a line. Warnings only: a typical needs no port, and a port may stay open for a while."""
    out = []
    try:
        ports = db.rows("SELECT typical_code, code, direction, kind, service, size FROM typical_port ORDER BY typical_code, sort, code")
    except sqlite3.OperationalError:              # a database of before 0.15.38, not upgraded yet
        return out
    for p in ports:
        insts = db.rows("SELECT id, name FROM equipment WHERE typical_code = ? AND status = 'active' ORDER BY n, id", (p["typical_code"],))
        if not insts:
            continue
        name = f"{p['typical_code']}.port:{p['code']}"
        signal = p["kind"] in ("signal", "power")
        inside, outside, wrong = [], {}, []
        for e in insts:
            ref = f"{e['id']}:{p['code']}"
            for ln in db.rows("SELECT number, service, dn, from_typical FROM line WHERE status = 'active' AND ((from_equipment_id = ? AND from_port = ?) "
                              "OR (to_equipment_id = ? AND to_port = ?))", (e["id"], p["code"], e["id"], p["code"])):
                (inside if ln["from_typical"] else outside.setdefault(e["id"], [])).append(dict(ln))
                if signal:
                    wrong.append(_("line {number}").format(number=f"{ln['number']:04d}"))
            for c in db.rows("SELECT from_typical FROM connection WHERE from_ref = ? OR to_ref = ?", (ref, ref)):
                (inside if c["from_typical"] else outside.setdefault(e["id"], [])).append({"connection": True})
                if not signal:
                    wrong.append(_("a connection of the control model"))
        try:                                                 # 0.15.76 (point 65): a CALC of the typical that reads the port joins it inside
            if signal and db.scalar("SELECT 1 FROM calc_input ci JOIN sub_equipment se ON se.id = ci.calc_id JOIN equipment e ON e.id = se.equipment_id "
                                    "WHERE e.typical_code = ? AND ci.source_port = ? AND se.status = 'active' LIMIT 1", (p["typical_code"], p["code"])) or \
                    db.scalar("SELECT 1 FROM control_loop l JOIN sub_equipment se ON se.id = l.controller_id JOIN equipment e ON e.id = se.equipment_id "
                              "WHERE e.typical_code = ? AND l.pv_port = ? AND se.status = 'active' LIMIT 1", (p["typical_code"], p["code"])):
                inside.append({"calc": True})                # 0.15.77: the pv of a LOOP too
        except sqlite3.OperationalError:
            pass
        if wrong:
            out.append("warn: " + _("port {port} is a {kind} port but {what} ends there — give the port the kind of what reaches it").format(
                port=name, kind=p["kind"], what=", ".join(sorted(set(wrong)))))
        if not inside:
            out.append("warn: " + _("port {port}: nothing joins it inside the typical — Connect from the port (table of the ports of the typical), or take the port away").format(port=name))
        open_ = [f"#{e['id']} {e['name']}" for e in insts if not outside.get(e["id"])]
        if open_:
            out.append("warn: " + _("port {port} is open outside on {instances} — Connect from the port of the instance (table of the ports), or leave it for later").format(
                port=name, instances=", ".join(open_)))
        if signal:
            continue
        svc_in = {ln["service"] for ln in inside if ln.get("service")}
        dn_in = {ln["dn"] for ln in inside if ln.get("dn")}
        for e in insts:
            svc_out = {ln["service"] for ln in outside.get(e["id"], []) if ln.get("service")}
            dn_out = {ln["dn"] for ln in outside.get(e["id"], []) if ln.get("dn")}
            if svc_in and svc_out and not svc_in & svc_out:
                out.append("warn: " + _("port {port} of #{id}: service {inside} inside the typical, {outside} outside").format(
                    port=name, id=e["id"], inside="/".join(sorted(svc_in)), outside="/".join(sorted(svc_out))))
            if dn_in and dn_out and not dn_in & dn_out:
                out.append("warn: " + _("port {port} of #{id}: DN {inside} inside the typical, DN {outside} outside").format(
                    port=name, id=e["id"], inside="/".join(map(str, sorted(dn_in))), outside="/".join(map(str, sorted(dn_out)))))
        lines_all = [ln for ln in inside if ln.get("service")] + [ln for v in outside.values() for ln in v if ln.get("service")]
        if p["service"] and lines_all and p["service"] not in {ln["service"] for ln in lines_all}:
            out.append("warn: " + _("port {port}: its service is {svc}, its lines have {lines}").format(
                port=name, svc=p["service"], lines="/".join(sorted({ln["service"] for ln in lines_all}))))
    return out


def check(db: ProjectDB) -> list[str]:
    issues = []
    cat = db.catalog
    inline = set(cat.get("inline_classes", []))
    functional = set(cat.get("functional_classes", []))
    lines = [dict(r) for r in db.rows("SELECT * FROM v_line WHERE status = 'active' ORDER BY number")]
    issues += check_utility_sources(db, lines)
    issues += check_ports(db)                                 # 0.15.39: the ports of the typicals (only warnings: no port is required)
    prop = db.rows("SELECT l.number, oc.code AS case_code, v.property FROM line_value v JOIN line l ON l.id = v.line_id "      # 0.16.1 (D4)
                   "JOIN operating_case oc ON oc.id = v.case_id WHERE l.status = 'active' AND v.status = 'proposed' ORDER BY l.number, oc.sort, v.property")
    if prop:
        sample = ", ".join(f"{r['number']:04d}/{r['case_code']} {r['property']}" for r in prop[:5]) + (" …" if len(prop) > 5 else "")
        issues.append("warn: " + _("{n} line value(s) proposed by an AI, not confirmed yet: {sample} — read them and confirm them in the form of the line")
                      .format(n=len(prop), sample=sample))
    pf = db.rows("SELECT number, proposed FROM line WHERE status = 'active' AND proposed IS NOT NULL AND proposed <> '' ORDER BY number")     # 0.17.1
    if pf:
        sample = ", ".join(f"{r['number']:04d} {r['proposed'].replace(',', '/')}" for r in pf[:5]) + (" …" if len(pf) > 5 else "")
        issues.append("warn: " + _("{n} line(s) with fields proposed by an AI, not confirmed yet: {sample} — read them and confirm them in the form of the line")
                      .format(n=len(pf), sample=sample))
    if not lines:
        return issues
    # ends: deleted objects, missing nozzles, nozzle used twice, from == to
    ends = {}
    for l in lines:
        for side in ("from", "to"):
            if not l[f"{side}_ref"]:                 # 0.13.11
                issues.append("warn: " + _("line {number}: the '{side}' end is open (the object it ended at was deleted) — connect it: Connections page, "
                                           "or Connect on the nozzle it must reach").format(number=l["number4"], side=side))
                continue
            raw = db.rows("SELECT from_sub_equipment_id AS f, to_sub_equipment_id AS t FROM line WHERE id = ?", (l["line_id"],))[0]
            sid = raw["f"] if side == "from" else raw["t"]
            noz = l[f"{side}_nozzle"]
            if sid:
                st = db.scalar("SELECT status FROM sub_equipment WHERE id = ?", (sid,))
                if st != "active":
                    issues.append(_("line {number}: {side} object {tag} is deleted").format(number=l["number4"], side=side, tag=db.tag(sid)))
                elif noz and not db.scalar("SELECT 1 FROM component WHERE sub_equipment_id = ? AND name = ? AND kind = 'nozzle'", (sid, noz)):
                    issues.append(_("line {number}: nozzle {tag}:{nozzle} no longer exists").format(number=l["number4"], tag=db.tag(sid), nozzle=noz))
                ends.setdefault((sid, noz), []).append(l["number4"])
    for (sid, noz), nums in ends.items():
        if len(nums) > 1:
            issues.append(_("nozzle {tag}:{nozzle} is the end of {n} lines ({lines}) — one line per nozzle (a branch needs a TEE)")
                          .format(tag=db.tag(sid), nozzle=noz, n=len(nums), lines=", ".join(nums)))
    # in-line objects
    seen = {}
    for r in db.rows("SELECT li.sub_equipment_id, l.number, se.class_code FROM line_inline li JOIN line l ON l.id = li.line_id "
                     "JOIN sub_equipment se ON se.id = li.sub_equipment_id WHERE l.status = 'active' ORDER BY l.number"):
        seen.setdefault(r["sub_equipment_id"], []).append(f"{r['number']:04d}")
        if r["class_code"] not in inline:
            issues.append(_("line {number}: in-line object {tag} ({cls}) is not an in-line class").format(number=f"{r['number']:04d}", tag=db.tag(r["sub_equipment_id"]), cls=r["class_code"]))
        if any(k[0] == r["sub_equipment_id"] for k in ends):
            issues.append(_("{tag} is in-line on line {number} and the end of another line — one or the other").format(tag=db.tag(r["sub_equipment_id"]), number=f"{r['number']:04d}"))
    for sid, nums in seen.items():
        if len(nums) > 1:
            issues.append(_("{tag} is in-line on {n} lines ({lines}) — an object belongs to one line").format(tag=db.tag(sid), n=len(nums), lines=", ".join(nums)))
    # 0.15.28 (point 19): an in-line object on a tap — a branch, the line does not pass through it. A check valve, a sight glass, a
    # flow element… always; a valve that may go on a tap (tap_valve_classes: drain, vent, sampling) when nothing goes on from it
    # (no line on its nozzles, nothing mounted on it) and the tap is not a drain, a vent or a sampling point.
    if inline:
        allowed = set(cat.get("tap_valve_classes", inline))
        ends_here = set(cat.get("tap_end_classes", []))      # 0.15.98: a sample point empties into a bottle — nothing goes on from it
        told = set()
        for r in db.rows("SELECT lt.sub_equipment_id AS sid, lt.name AS tap, lt.role AS tap_role, l.number, l.typical_code AS typ, se.class_code, se.role "
                         "FROM line_tap lt JOIN line l ON l.id = lt.line_id JOIN sub_equipment se ON se.id = lt.sub_equipment_id "
                         "WHERE l.status = 'active' AND se.status = 'active' AND se.class_code IN (%s) ORDER BY l.number, lt.sort"
                         % ",".join("?" * len(inline)), tuple(sorted(inline))):
            if r["class_code"] in allowed:
                if (r["tap_role"] or "") in TAP_END_ROLES or r["class_code"] in ends_here:
                    continue
                busy = db.scalar("SELECT COUNT(*) FROM line WHERE status = 'active' AND (from_sub_equipment_id = ? OR to_sub_equipment_id = ?)", (r["sid"], r["sid"]))
                busy = busy or db.scalar("SELECT COUNT(*) FROM sub_equipment WHERE mounted_on_id = ? AND status = 'active'", (r["sid"],))
                if busy:
                    continue
            if r["typ"] and r["role"]:
                if (r["typ"], r["role"]) in told:
                    continue
                told.add((r["typ"], r["role"]))
                issues.append("warn: " + _("typical {code}: {code}.{role} ({cls}) is on a tap of a line of the typical: a tap is a branch, the line does not pass "
                                           "through it — perhaps it belongs in the line (+ in-line object…, or 'put in line' in the table Along the line)")
                              .format(code=r["typ"], role=r["role"], cls=r["class_code"]))
            else:
                issues.append("warn: " + _("{tag} ({cls}) is on the tap {tap} of line {number}: a tap is a branch, the line does not pass through it — perhaps "
                                           "it belongs in the line (+ in-line object…, or 'put in line' in the table Along the line)")
                              .format(tag=db.tag(r["sid"]), cls=r["class_code"], tap=r["tap"], number=f"{r['number']:04d}"))
    # 0.15.15: an in-line object that ends a line and starts another by its other nozzle: the two can be one line through it
    if inline:
        told = set()
        for r in db.rows("SELECT a.number AS na, b.number AS nb, a.typical_code AS typ, se.id AS sid, se.role, a.pipe_class AS ca, b.pipe_class AS cb, "
                         "a.service AS sa, b.service AS sb FROM line a "
                         "JOIN line b ON b.from_sub_equipment_id = a.to_sub_equipment_id AND b.id <> a.id AND b.status = 'active' "
                         "JOIN sub_equipment se ON se.id = a.to_sub_equipment_id "
                         "WHERE a.status = 'active' AND se.status = 'active' AND a.to_nozzle IS NOT b.from_nozzle AND se.class_code IN (%s) "
                         "ORDER BY a.number" % ",".join("?" * len(inline)), tuple(sorted(inline))):
            if any(x and y and x != y for x, y in ((r["ca"], r["cb"]), (r["sa"], r["sb"]))):
                continue                                 # 0.15.34: a spec break (pipe class or service changes): two lines indeed
            if r["typ"] and r["role"]:
                if (r["typ"], r["role"]) in told:
                    continue
                told.add((r["typ"], r["role"]))
                issues.append("warn: " + _("typical {code}: {code}.{role} sits between two lines of the typical — they can be one line with it in-line: "
                                           "Join through the valve, in the form of the object").format(code=r["typ"], role=r["role"]))
            else:
                issues.append("warn: " + _("{tag} sits between lines {a} and {b} — they can be one line with it in-line: Join through the valve, "
                                           "in the form of {tag}").format(tag=db.tag(r["sid"]), a=f"{r['na']:04d}", b=f"{r['nb']:04d}"))
    # classes, services, DN
    classes = {r["code"]: dict(r) for r in db.rows("SELECT * FROM pipe_class")}
    for l in lines:
        if l["pipe_class"] and l["pipe_class"] not in classes:
            issues.append(_("line {number}: pipe class {code} is not in the project").format(number=l["number4"], code=l["pipe_class"]))
        elif l["pipe_class"] and l["dn"] is not None and l["od_mm"] is None:
            issues.append(_("line {number}: DN {dn} is not in pipe class {code} (sizes: {sizes})").format(
                number=l["number4"], dn=l["dn"], code=l["pipe_class"],
                sizes=db.scalar("SELECT dns FROM v_pipe_class WHERE code = ?", (l["pipe_class"],)) or "—"))
        if l["pipe_class"] in classes and l["service"]:
            allowed = json.loads(classes[l["pipe_class"]]["services"] or "[]")
            groups = {r["grp"] for r in db.rows("SELECT grp FROM line_service WHERE code IN (%s)" % ",".join("?" * len(allowed)), tuple(allowed))} if allowed else set()
            if allowed and l["service"] not in allowed and l["style_group"] not in groups:    # a project service of the same family (FEED ~ PROD) is fine
                issues.append("warn: " + _("line {number}: service {service} is not among the services of pipe class {code} ({allowed})")
                              .format(number=l["number4"], service=l["service"], code=l["pipe_class"], allowed=", ".join(allowed)))
        if l["pipe_class"] in classes and l["design_pressure"] is not None and l["design_temperature"] is not None:
            pmax = class_limit(classes[l["pipe_class"]]["limits"], l["design_temperature"])
            if pmax is None:
                issues.append("warn: " + _("line {number}: pipe class {code} has no pressure limit at {t} °C (limits table)").format(
                    number=l["number4"], code=l["pipe_class"], t=f"{l['design_temperature']:g}"))
            elif l["design_pressure"] > pmax + 1e-9:
                issues.append("warn: " + _("line {number}: design pressure {p} bar(g) above the limit of pipe class {code} at {t} °C ({pmax} bar(g))").format(
                    number=l["number4"], p=f"{l['design_pressure']:g}", code=l["pipe_class"], t=f"{l['design_temperature']:g}", pmax=f"{pmax:g}"))
        for side in ("from", "to"):
            if l[f"{side}_tag"] and l["dn"] is not None:
                size = db.scalar("SELECT a.value FROM attr a JOIN component co ON co.id = a.owner_id JOIN v_tag t ON t.sub_equipment_id = co.sub_equipment_id "
                                 "WHERE a.owner_kind = 'component' AND a.key = 'size' AND t.tag15p = ? AND co.name = ?", (l[f"{side}_tag"], l[f"{side}_nozzle"]))
                if size and _isnum(size) and int(float(size)) != l["dn"]:
                    issues.append("warn: " + _("line {number}: DN {dn} differs from nozzle {tag}:{nozzle} (DN {size}) — a reducer (RED) or the nozzle size?")
                                  .format(number=l["number4"], dn=l["dn"], tag=l[f"{side}_tag"], nozzle=l[f"{side}_nozzle"], size=size))
    # fittings with free nozzles
    fittings = db.rows("SELECT se.id, t.tag15p, se.class_code FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                       "WHERE se.status = 'active' AND se.class_code IN (%s)" % ",".join("?" * len(functional)), tuple(functional)) if functional else []
    for r in fittings:
        if r["class_code"] == "CAP":                 # 0.13.0: a cap closes a nozzle or a tap (mounted) or ends a line — v_unmounted says when it is on nothing
            continue
        n = db.scalar("SELECT COUNT(*) FROM line WHERE status = 'active' AND (from_sub_equipment_id = ? OR to_sub_equipment_id = ?)", (r["id"], r["id"]))
        need = 3 if r["class_code"] == "TEE" else 2
        if n < need:
            issues.append("warn: " + _("{tag} ({cls}): {n} of {need} nozzles connected").format(tag=r["tag15p"], cls=r["class_code"], n=n, need=need))
    issues += check_free_process_nozzles(db, inline, functional)     # 0.16.37 (issue #1, I-049)
    # values against the balance (D4)
    for r in db.rows("SELECT l.number, oc.code AS case_code, v.property, v.value, v.suggested, v.status FROM line_value v JOIN line l ON l.id = v.line_id "
                     "JOIN operating_case oc ON oc.id = v.case_id WHERE l.status = 'active' AND v.status <> 'suggested' AND v.suggested IS NOT NULL"):
        if _isnum(r["value"]) and _isnum(r["suggested"]):
            a, b = float(r["value"]), float(r["suggested"])
            if b and abs(a - b) / abs(b) > SUGGESTION_TOL:
                issues.append("warn: " + _("line {number}/{case}: {property} {value} ({status}), the balance suggests {suggested} ({delta:+.0%})")
                              .format(number=f"{r['number']:04d}", case=r["case_code"], property=r["property"], value=r["value"], status=r["status"],
                                      suggested=r["suggested"], delta=(a - b) / b))
    try:                                                   # 0.15.30 (point 18): the parking of the P&ID, at the last Generate
        parked = json.loads(db.scalar("SELECT value FROM meta WHERE key = 'pid_parked'") or "[]")
    except ValueError:
        parked = []
    if parked:
        issues.append("warn: " + _("P&ID: {n} object(s) in the parking of the sheet at the last Generate, their lines not drawn — move them where they belong "
                                   "in draw.io, then Generate: {tags}").format(n=len(parked), tags=", ".join(parked)))
        try:                                               # 0.15.100: the lines that wait for them
            waiting = json.loads(db.scalar("SELECT value FROM meta WHERE key = 'pid_lines_waiting'") or "[]")
        except ValueError:
            waiting = []
        if waiting:
            issues.append("warn: " + _("P&ID: {n} line(s) not drawn at the last Generate, waiting for objects in the parking: {lines}")
                          .format(n=len(waiting), lines=", ".join(map(str, waiting))))
    try:                                                   # 0.15.104: off-page connectors without their partner on the sheet they name
        lone = json.loads(db.scalar("SELECT value FROM meta WHERE key = 'pid_lone_connectors'") or "[]")
    except ValueError:
        lone = []
    for ref in lone:
        number, _at, rest = str(ref).partition("@")
        here, _gt, there = rest.partition(">")
        issues.append("warn: " + _("P&ID: the off-page connector of line {number} on {here} has no partner on {there} at the last Generate — "
                                   "Generate again; if it stays, the line is not drawn on {there}").format(number=number, here=here, there=there))
    master = db.scalar("SELECT value FROM meta WHERE key = 'master_case'")
    if not master:
        issues.append("warn: " + _("piping: no master case — set 'master_case' in the piping model (one of the balance cases)"))
    missing = db.rows("SELECT line, missing FROM v_line_missing")
    if missing:
        issues.append("warn: " + _("{n} line(s) with missing data ({sample}) — see view v_line_missing")
                      .format(n=len(missing), sample="; ".join(f"{m['line']}: {m['missing']}" for m in missing[:3])))
    return issues


# ------------------------------------------------------------------ data for the outputs
def line_rows(db: ProjectDB) -> list[dict]:
    """Active lines with everything the drawing and the lists need (v_line + name)."""
    tpl = db.scalar("SELECT value FROM meta WHERE key = 'line_name'") or DEFAULT_NAME
    out = []
    for r in db.rows("SELECT * FROM v_line WHERE status = 'active' ORDER BY number"):
        d = dict(r)
        d["name"] = line_name(d, tpl)
        out.append(d)
    return out


def line_label(db: ProjectDB, row: dict) -> str:
    mode = db.scalar("SELECT value FROM meta WHERE key = 'line_label'") or "number"
    return row["name"] if mode == "name" else row["number4"]


# ---------------------------------------------------------------------------------------------- fittings (0.13.16)
FITTING_KEYS = ("service", "fluid", "pipe_class", "dn", "insulation", "insulation_thickness", "tracing", "design_pressure", "design_temperature")


def fitting_data(db: ProjectDB, sid: int) -> dict | None:
    """What a functional fitting (TEE, RED, CAP) takes from the line it is on: it has no data of its own — pipe class, DN, service,
    insulation, tracing, design pressure and temperature are those of the line, and follow it.
        TEE   the main line is the one that ENTERS it (nozzle role port_1; else port_2, else port_3, the branch); the DN of the branch
              from the line on its third nozzle ('dn_branch')
        RED   the line upstream (inlet); the other size from the line downstream ('dn_out')
        CAP   the line of the tap it closes; on a nozzle of an object: the size, rating and connection of that nozzle
    Returns {class, line, values {key: value}, dn_branch | dn_out, lines [(nozzle, role, number4)], host, note} or None for other classes."""
    cls = db.scalar("SELECT class_code FROM sub_equipment WHERE id = ?", (sid,))
    if cls not in set(db.catalog.get("functional_classes", [])):
        return None
    out = {"class": cls, "line": None, "values": {}, "lines": [], "host": None, "note": ""}
    roles = {r["name"]: r["role"] for r in db.rows("SELECT name, role FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle'", (sid,))}
    by_role = {}
    for l in db.rows("SELECT * FROM line WHERE status = 'active' AND (from_sub_equipment_id = ? OR to_sub_equipment_id = ?) ORDER BY number", (sid, sid)):
        for side in ("from", "to"):
            if l[f"{side}_sub_equipment_id"] == sid:
                noz = l[f"{side}_nozzle"]
                by_role.setdefault(roles.get(noz) or noz, dict(l))
                out["lines"].append((noz, roles.get(noz) or "", f"{l['number']:04d}"))
    main = None
    if cls == "CAP":
        tap = db.rows("SELECT l.* FROM line_tap lt JOIN line l ON l.id = lt.line_id WHERE lt.sub_equipment_id = ? AND l.status = 'active'", (sid,))
        host = db.rows("SELECT se.mounted_on_id AS hid, se.mounted_on_nozzle AS noz, t.tag15p FROM sub_equipment se LEFT JOIN v_tag t ON t.sub_equipment_id = se.mounted_on_id "
                       "WHERE se.id = ?", (sid,))
        if tap:
            main = dict(tap[0])
        elif host and host[0]["hid"]:
            out["host"] = f"{host[0]['tag15p']}:{host[0]['noz']}"
            for a in db.rows("SELECT a.key, a.value FROM attr a JOIN component co ON co.id = a.owner_id WHERE a.owner_kind = 'component' "
                             "AND co.sub_equipment_id = ? AND co.name = ? AND a.key IN ('size', 'rating', 'connection', 'facing')", (host[0]["hid"], host[0]["noz"])):
                out["values"]["dn" if a["key"] == "size" else a["key"]] = a["value"]
            out["note"] = _("from the nozzle {ref} it closes").format(ref=out["host"])
        else:
            out["note"] = _("on nothing yet: mount it on the nozzle or the tap it closes")
    else:
        order = ("port_1", "port_2", "port_3", "run_a", "run_b", "branch") if cls == "TEE" else ("inlet", "outlet")     # 0.15.27: ports
        main = next((by_role[r] for r in order if r in by_role), None) or next(iter(by_role.values()), None)
        other = (by_role.get("port_3") or by_role.get("branch")) if cls == "TEE" else by_role.get("outlet")
        if other is not None and main is not None and other["id"] != main["id"]:
            out["dn_branch" if cls == "TEE" else "dn_out"] = other["dn"]
        if main is None:
            out["note"] = _("on no line yet: connect it (Connections)")
    if main is not None:
        out["line"] = f"{main['number']:04d}"
        out["values"] = {k: main[k] for k in FITTING_KEYS if main[k] not in (None, "")}
        out["note"] = out["note"] or _("from line {number}").format(number=out["line"])
    return out


def check_free_process_nozzles(db: ProjectDB, inline: set, functional: set) -> list[str]:
    """0.16.37 (issue #1, I-049): a machine or a vessel with a process nozzle (suction, discharge, inlet, outlet) that has no
    line, no mounted object and no cap — two line_reconnect can leave a pump with both sides free and the Check said nothing.
    One warning per object with all its free nozzles; an object of a typical once per typical (the instances are identical).
    Not here: in-line objects (their nozzles are never line ends), fittings (their own warning), objects mounted on a nozzle or
    on a tap (their free side empties to the open: a drain valve)."""
    out, typ = [], {}
    rows = db.rows("SELECT n.tag15p, n.class_code, n.nozzle, n.role, se.id AS sid, se.role AS typ_role, e.typical_code "
                   "FROM v_nozzle_unconnected n JOIN v_tag t ON t.tag15p = n.tag15p JOIN sub_equipment se ON se.id = t.sub_equipment_id "
                   "JOIN equipment e ON e.id = se.equipment_id WHERE n.role IN (%s) AND se.mounted_on_id IS NULL "
                   "AND NOT EXISTS (SELECT 1 FROM line_tap lt WHERE lt.sub_equipment_id = se.id) ORDER BY n.tag15p, n.nozzle"
                   % ",".join("?" * len(PROCESS_ROLES)), PROCESS_ROLES)
    plain = {}
    for r in rows:
        if r["class_code"] in inline or r["class_code"] in functional:
            continue
        what = f"{r['nozzle']} ({r['role']})"
        if r["typical_code"] and r["typ_role"]:
            typ.setdefault((r["typical_code"], r["typ_role"], r["class_code"]), {}).setdefault(what, set()).add(r["tag15p"])
        else:
            plain.setdefault((r["tag15p"], r["class_code"]), []).append(what)
    for (tag, cls), free in plain.items():
        out.append("warn: " + _("{tag} ({cls}): process nozzle(s) {nozzles} with no line, no mounted object and no cap — connect them, "
                                "or close them with a cap").format(tag=tag, cls=cls, nozzles=", ".join(free)))
    for (code, role, cls), free in typ.items():
        tags = sorted({t for ts in free.values() for t in ts})
        out.append("warn: " + _("typical {code}: {code}.{role} ({cls}) has process nozzle(s) {nozzles} with no line, no mounted object and no cap "
                                "({tags}) — connect them in the typical, or close them with a cap").format(
            code=code, role=role, cls=cls, nozzles=", ".join(free), tags=", ".join(tags)))
    return out
