"""ProjectDB — access layer to the project SQLite database of the 15P document chain.

Four model levels, each loaded from its own JSON file ("level" key), in this order:
  BFD  — cells/units, terminals, streams between units/terminals
  PFD  — equipment (one PFD block each, referenced by its database id), tagged
         sub-equipment (behaviour, attributes, components), process streams between
         equipment/terminals, utilities; typicals (master blocks) and their instances
  BAL  — balance, recorded not computed: operating cases, stream properties, substances,
         stream values and compositions per case (PFD streams only), utility consumptions
         per equipment and case
  CTRL — control model: behaviours, plant states, equipment x states, setpoints,
         alarms, thresholds, control loops (objects referenced by 15P tag or by
         TYPICAL.role; loaded after PFD)
No cross-check between BFD and PFD.
"""

from datetime import datetime
import json
import re
import sqlite3
import unicodedata
from pathlib import Path

from .i18n import _
from . import ctrl_refs

PKG_DIR = Path(__file__).resolve().parent
SCHEMA_FILE = PKG_DIR / "schema.sql"
VIEWS_FILE = PKG_DIR / "views.sql"
MIGRATIONS_DIR = PKG_DIR / "migrations"
SCHEMA_VERSION = "0.17.1"            # the version schema.sql writes into meta: a database with another one is upgraded by init
CATALOG_FILE = PKG_DIR / "equipment_catalog.json"
COMPONENT_CATALOG_FILE = PKG_DIR / "component_catalog.json"
BEHAVIOURS_FILE = PKG_DIR / "behaviours.json"
PROPERTIES_FILE = PKG_DIR / "stream_properties.json"
BEHAVIOUR_FLAGS = ("has_setpoint", "has_alarm", "has_threshold", "has_uom", "has_state", "is_controller",
                   "can_be_pv", "can_be_output", "in_pid", "has_io", "has_datasheet", "is_physical",
                   "can_be_interlocked", "has_onoff", "is_digital")
INTERLOCK_KINDS = ("permission", "interlock", "trip", "absolute")
INTERLOCK_RESET_DEFAULT = {"permission": "auto", "interlock": "auto", "trip": "manual", "absolute": "auto"}
ANY_STATE = "*"                                                 # reserved plant state: holds in every state
RASCI_ROLES = ("R", "A", "S", "C", "I")
SETPOINT_MODES = ("auto", "fix_output", "na", "cascade")
ALARM_TYPES = ("LL", "L", "H", "HH")
CONDITIONS = ("<", "<=", ">", ">=", "=")

# 15P tag: 2-digit cell + 3-digit unit + 2-4 letters + 3-digit seq, e.g. '30020EV001'
TAG_RE = re.compile(r"^(\d{2})(\d{3})([A-Z]{2,6})(\d{3})$")
ROLE_RE = re.compile(r"^[a-z][a-z0-9_]*$")                       # role in a typical: 'feed_pump'
ROLE_REF_RE = re.compile(r"^([A-Z][A-Z0-9_]*)\.([a-z][a-z0-9_]*)$")   # 'EVAP_TRAIN.feed_pump'


PORT_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
PORT_RULE_MODES = ("same_source", "nozzle_each", "header")   # 0.15.78–79, 0.15.86 (point 65): the rules of a port outside (port_rules.py)
PORT_DIRECTIONS = ("in", "out", "bidir")
PORT_KINDS = ("process", "utility", "signal", "power")


def check_ports(code: str, ports) -> list:
    """0.15.38: the ports of a typical as the database takes them, or a ValueError that says what to write. Before, a code written
    twice (HW in and HW out) stopped the Load with "UNIQUE constraint failed", and 'Vent' was taken although the lines name ports
    in capitals."""
    out, seen = [], {}
    for pt in ports or []:
        if not isinstance(pt, dict):
            raise ValueError(_("typical {code}: a port must be a record (code, direction, name)").format(code=code))
        pc = str(pt.get("code") or "").strip()
        if not pc:
            raise ValueError(_("typical {code}: a port without its code").format(code=code))
        if not PORT_CODE_RE.match(pc):
            raise ValueError(_("typical {code}: port '{port}' — the code of a port is UPPERCASE letters, digits and _ (write {good})")
                             .format(code=code, port=pc, good=re.sub(r"[^A-Z0-9_]", "_", pc.upper()).lstrip("_0123456789") or "PORT"))
        if pc in seen:
            raise ValueError(_("typical {code}: port {port} written twice — each port needs its own code (e.g. {port}S in, {port}R out); "
                               "a port both ways is one port with direction bidir").format(code=code, port=pc))
        seen[pc] = True
        if pt.get("direction") not in PORT_DIRECTIONS:
            raise ValueError(_("typical {code}: port {port} — the direction is in, out or bidir").format(code=code, port=pc))
        if (pt.get("kind") or "process") not in PORT_KINDS:
            raise ValueError(_("typical {code}: port {port} — the kind is process, utility, signal or power").format(code=code, port=pc))
        size = pt.get("size")
        if size not in (None, ""):
            try:
                float(size)
            except (TypeError, ValueError):
                raise ValueError(_("typical {code}: port {port} — the DN is a number").format(code=code, port=pc)) from None
        rule = pt.get("rule")
        if rule not in (None, "", {}):                  # 0.15.78 (point 65): the rule of the port outside, for every instance
            if not isinstance(rule, dict) or rule.get("mode") not in PORT_RULE_MODES:
                raise ValueError(_("typical {code}: port {port} — the rule outside is a record with mode {modes}").format(
                    code=code, port=pc, modes=" / ".join(PORT_RULE_MODES)))
            kind = pt.get("kind") or "process"
            if rule["mode"] == "same_source" and kind not in ("signal", "power"):
                raise ValueError(_("typical {code}: port {port} — the rule same_source (one source for every instance) is for a signal or power port; "
                                   "a {kind} port carries a line").format(code=code, port=pc, kind=kind))
            if rule["mode"] == "same_source" and not str(rule.get("source") or "").strip():
                raise ValueError(_("typical {code}: port {port} — the rule same_source needs its source (TAG:signal)").format(code=code, port=pc))
            if rule["mode"] == "header" and kind not in ("process", "utility"):
                raise ValueError(_("typical {code}: port {port} — the rule {mode} makes lines: it is for a process or utility port").format(
                    code=code, port=pc, mode=rule["mode"]))
            if rule["mode"] == "header" and not str(rule.get("line") or "").strip():
                raise ValueError(_("typical {code}: port {port} — the rule header needs the number of the header line").format(code=code, port=pc))
            if rule["mode"] == "nozzle_each" and kind not in ("process", "utility"):
                raise ValueError(_("typical {code}: port {port} — the rule {mode} makes lines: it is for a process or utility port").format(
                    code=code, port=pc, mode=rule["mode"]))
            if rule["mode"] == "nozzle_each" and not (str(rule.get("host") or "").strip() and str(rule.get("role") or "").strip()):
                raise ValueError(_("typical {code}: port {port} — the rule nozzle_each needs the host (the tag of an object of the plant) and the role "
                                   "of its nozzles").format(code=code, port=pc))

        out.append(dict(pt, code=pc))
    return out


def norm_role(role, name="") -> str:
    """0.15.10: a role of a typical written as it must be — lowercase, no accents, anything else than a letter or a digit becomes
    '_' ('Drier Product-Valve' -> 'drier_product_valve'), 'role_' before a leading digit; empty: made from the name (without {n})."""
    s = str(role or "").strip() or str(name or "").replace("{n}", " ")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")
    if s[:1].isdigit():
        s = "role_" + s
    return s


def _rename_role_refs(subs: list, renamed: dict) -> None:
    """0.15.10: the references between the objects of one typical (drives, mounted_on 'role' or 'role:nozzle', same_as) follow a
    role written again by norm_role."""
    def fix(v):
        if isinstance(v, str):
            head, sep, tail = v.partition(":")
            return renamed.get(head, head) + sep + tail if head in renamed else v
        if isinstance(v, list):
            return [fix(x) for x in v]
        return v
    for se in subs:
        for k in ("drives", "mounted_on", "same_as", "pv", "outputs"):
            if k in se:
                se[k] = fix(se[k])
LEVELS = ("BFD", "PFD", "BAL", "CTRL", "TEAM", "PIPING")
MIGRATIONS = {"0.2-bfd": "to_0.4.sql", "0.3-pfd": "to_0.4.sql", "0.4-pfd": "to_0.5.sql", "0.5-pfd": "to_0.6.sql", "0.5.1-pfd": "to_0.6.sql",
              "0.6-pfd": "to_0.7.sql", "0.7-ctrl": "to_0.8.sql", "0.8-ctrl": "to_0.8.1.sql", "0.8.1-ctrl": "to_0.9.sql",
              "0.9": "to_0.9.1.sql", "0.9.1": "to_0.10.sql", "0.10": "to_0.10.2.sql", "0.10.2": "to_0.10.5.sql",
              "0.10.5": "to_0.10.8.sql", "0.10.8": "to_0.11.sql", "0.11": "to_0.11.1.sql", "0.11.1": "to_0.11.2.sql", "0.11.2": "to_0.11.3.sql", "0.11.3": "to_0.13.sql"}   # from -> script
SKIPPED = object()                    # 0.11.6: result of ProjectDB._guard when the record had an error (rolled back, reported)
LOOP_OUTPUT_CLASSES = ("VSD",)        # 0.11.6: actuators whose behaviour has no can_be_output but drive a loop (speed control)
IDENTITIES_NOTE = "0.12.5: every tag ('tag', 'tags') and every retired object ('retired') is recorded in this file by the Load"
SCOPES = ("new", "existing")                                    # 0.16.55 (issue #31)


def scope_of(value, what: str = "", warnings: list | None = None) -> str | None:
    """0.16.55 (issue #31): the field scope of a model record — 'new', 'existing' or None (not written). Another word: None, said in
    warnings."""
    v = str(value or "").strip().lower()
    if not v:
        return None
    if v in SCOPES:
        return v
    if warnings is not None:
        warnings.append(_("{what}: scope '{value}' is not new or existing — taken as not written").format(what=what, value=value))
    return None


COPY_FROM_MASTER = ("attrs", "components", "behaviour", "model")   # 0.11.5: what a same_as copy takes from its master
DRIVEN_CLASSES = ("PU", "CP", "FN", "AG", "MX", "CNV", "CF", "DF", "DY", "SCL")    # machines that normally have a motor (warning when none)
ATTR_STATUS = ("proposed", "wip", "confirmed")
VALUE_SOURCES = ("BOD", "calc", "assumption")                  # stream values and compositions
CONSUMPTION_SOURCES = ("BOD", "calc", "assumption", "vendor")
MASS_CLOSURE_TOL = 0.02                                        # warning above 2 % imbalance
OPEN_END = "open"                     # 0.13.11 lines, 0.15.3 PFD streams: 'from' / 'to' whose object was deleted — the end waits



VARIANT_KEYS = ("symbol", "type", "valve_type", "actuator_type", "filter_type", "quantity_type")     # 0.15.34: filter_type (bag, pressure leaf)
KIND_KEYS = ("pump_type", "exchanger_type", "evaporator_type", "impeller_type")   # 0.17.6 (issue #59): the kind of machine, when nothing above


def _attr_words(attrs: dict) -> str:
    """0.15.62: every word of the attributes that name a variant (symbol, type, valve_type, actuator_type…), lower case."""
    words = []
    for k in VARIANT_KEYS:
        v = (attrs or {}).get(k)
        if isinstance(v, dict):
            v = v.get("design", v.get("value"))
        elif isinstance(v, (list, tuple)):
            v = v[0] if v else None
        if v not in (None, ""):
            words.append(str(v).lower())
    return " ".join(words)


def attr_defaults(class_code: str, attrs: dict | None = None) -> dict:
    """0.15.58 (point 55): the values a NEW object of a class is born with — attr_catalog.json, key 'default' of an attribute of the
    class (aliases resolved), e.g. XV fail_position = FC (fail close). Never applied to an object that exists.
    0.15.62 (point 59.1): 'default_when' = [{words: [...], value}] — the first whose word is in the variant of the object (its
    symbol, valve_type, actuator_type…: `attrs`) wins over 'default' (an XV with a motor / an electric actuator: FL)."""
    f = PKG_DIR / "attr_catalog.json"
    if not f.exists():
        return {}
    acat = json.loads(f.read_text(encoding="utf-8"))
    base = acat.get("alias", {}).get(class_code, class_code)
    rows = list(acat.get("classes", {}).get(base, {}).get("attrs", [])) + list(acat.get("extra", {}).get(class_code, []))
    words = _attr_words(attrs or {})
    out = {}
    for r in rows:
        value = r.get("default")
        for w in r.get("default_when") or []:
            if any(x.lower() in words for x in w.get("words") or []):
                value = w.get("value")
                break
        if value not in (None, ""):
            out[r["key"]] = value
    return out


def attr_value(v):
    """The plain value of an attribute of a model file (text, [value, uom, …] or {value | design: …})."""
    if isinstance(v, list):
        return v[0] if v else None
    if isinstance(v, dict):
        return v.get("value", v.get("design"))
    return v


def with_attr_defaults(rec: dict, keep: set | frozenset = frozenset(), plain: dict | None = None) -> list:
    """0.15.58: give a new object record the default values of its class that it has not (an attribute in `keep` — shown in the
    form and left empty by the person — is not filled); returns the keys given. 0.15.62: the default of its variant (XV with a
    motor: FL); `plain` = {key: value} the form showed already filled by the class default — still that value, it takes the
    default of the variant chosen in the same form (an XV made electric in the form of a new item is born FL)."""
    if not isinstance(rec, dict):
        return []
    given = []
    attrs0 = rec.get("attrs") if isinstance(rec.get("attrs"), dict) else {}
    for key, value in attr_defaults(str(rec.get("class") or "").upper(), attrs0).items():
        attrs = rec.get("attrs") if isinstance(rec.get("attrs"), dict) else {}
        v = attr_value(attrs.get(key))
        if plain and key in plain and v == plain[key] and value != v:
            attrs[key] = value                     # the class default shown in the form: the variant's instead
            given.append(key)
            continue
        if key in keep or v not in (None, ""):
            continue
        attrs[key] = value
        rec["attrs"] = attrs
        given.append(key)
    return given


def safety_of_row(a) -> dict | None:
    """Point 71: the safety requirement of a row of attr as the model file writes it ({ref, by, on, log}), or None."""
    keys = a.keys() if hasattr(a, "keys") else []
    if "safety_ref" not in keys or not a["safety_ref"]:
        return None
    out = {"ref": a["safety_ref"]}
    for k in ("by", "on"):
        if a["safety_" + k]:
            out[k] = a["safety_" + k]
    if a["safety_log"]:
        try:
            out["log"] = json.loads(a["safety_log"])
        except ValueError:
            pass
    return out


def variant_text(attrs: dict) -> str:
    """0.13.20: the words that name the variant of an object — its attributes symbol, type, valve_type, actuator_type, lower
    case. A value may be the plain text of the database or the record of a model file ([value, uom, …] or {design: …})."""
    words = []
    for k in VARIANT_KEYS:
        if words and VARIANT_KEYS.index(k) == 1:
            break                                 # 0.13.23: a symbol chosen in the box 'Symbol' decides alone
        v = (attrs or {}).get(k)
        if isinstance(v, dict):
            v = v.get("design", v.get("value"))
        elif isinstance(v, (list, tuple)):
            v = v[0] if v else None
        if v not in (None, ""):
            words.append(str(v).lower())
    return " ".join(words)


def symbol_words(attrs: dict) -> str:
    """0.17.6 (issue #59): the words that choose the SYMBOL of an object — those of variant_text, else the kind of the machine (pump_type,
    exchanger_type, evaporator_type, impeller_type): a gear pump with only pump_type is drawn as a gear pump. Only the drawing: the parts
    the class asks for and the review still follow variant_text (their decisions keep their keys)."""
    words = variant_text(attrs)
    if words:
        return words
    out = []
    for k in KIND_KEYS:
        v = (attrs or {}).get(k)
        if isinstance(v, dict):
            v = v.get("design", v.get("value"))
        elif isinstance(v, (list, tuple)):
            v = v[0] if v else None
        if v not in (None, ""):
            out.append(str(v).lower())
    return " ".join(out)


def catalog_rules(ccat: dict, class_code: str, variant: str = ""):
    """The component list of a class in component_catalog.json (alias resolved): the list of the first VARIANT of the class
    whose name is among the words of `variant`, else the list of the class. None: the class has no list."""
    base = ccat.get("alias", {}).get(class_code, class_code)
    for name, rules in (ccat.get("variants", {}).get(base) or {}).items():
        if variant and name in variant:
            return rules
    return ccat.get("classes", {}).get(base)

ATTR_ROLES = {"jacket": ("jacket_in", "jacket_out")}      # 0.15.86 (point 69): an attribute that asks for nozzles when it is not 'none' / 'no'


def attr_on(v) -> bool:
    """The value of an attribute of ATTR_ROLES asks for its nozzles: anything but empty, 'no', 'none…'."""
    if isinstance(v, dict):
        v = v.get("design", v.get("value"))
    elif isinstance(v, (list, tuple)):
        v = v[0] if v else None
    text = str(v or "").strip().lower()
    return bool(text) and not (text == "no" or text.startswith("no ") or text.startswith("none") or text.startswith("no —"))


def attr_roles(attrs: dict) -> set:
    """0.15.98: the roles the attributes of an item ask for (a tank with a jacket: jacket_in, jacket_out) — the same rule that gives
    the nozzles to a new item (ops.write.attr_components) and that the Check accepts."""
    return {r for key, roles in ATTR_ROLES.items() if attr_on((attrs or {}).get(key)) for r in roles}


def class_roles(ccat: dict, class_code: str) -> set | None:
    """0.15.41: every role the catalog gives a class (alias resolved), in its own list and in the lists of all its variants; None
    when the class has no list (then no role is refused)."""
    base = (ccat or {}).get("alias", {}).get(class_code, class_code)
    lists = [(ccat or {}).get("classes", {}).get(base)] + list(((ccat or {}).get("variants", {}).get(base) or {}).values())
    lists = [x for x in lists if x]
    if not lists:
        return None
    return {r["role"] for x in lists for r in x if isinstance(r, dict) and r.get("role")}


def suggest_role(ccat: dict, class_code: str, role: str) -> str | None:
    """0.15.41: the role of the catalog a role written by hand probably means: a synonym of the catalog (lt -> level_probe,
    heating_coil_in -> coil_in), else the closest role of the class."""
    import difflib
    allowed = class_roles(ccat, class_code) or set()
    roles = (ccat or {}).get("roles", {})
    low = str(role or "").strip().lower()
    for r in sorted(allowed):
        if low in [str(s).lower().replace(" ", "_") for s in roles.get(r, {}).get("synonyms", [])] + [str(s).lower() for s in roles.get(r, {}).get("synonyms", [])]:
            return r
    hit = difflib.get_close_matches(low, sorted(allowed), n=1, cutoff=0.7)     # 0.15.43: 0.6 gave cooling_water_out -> light_out
    return hit[0] if hit else None


def role_problem(ccat: dict, class_code: str, role: str) -> str | None:
    """0.15.41 (point 35 of the list): None when `role` is a role of the
    class in the catalog (or the class has no list); else the message, with the role it probably means."""
    allowed = class_roles(ccat, class_code)
    if not role or allowed is None or role in allowed:
        return None
    hint = suggest_role(ccat, class_code, role)
    base = _("role '{role}' is not a role of {cls} in the catalog — choose one from the list").format(role=role, cls=class_code)
    return base + (" " + _("(did you mean {role}?)").format(role=hint) if hint else "")


class Issue(str):
    """0.14.8: a finding of the Check — the text (as before: 'warn: …' for a warning) and the areas it belongs to (ids of the phases
    of the workflow). A warning whose areas are all outside the goal of the project is not shown in the tab Status; an error always
    is. Still a str: whoever reads the Check as texts reads it as before.
    0.15.134 (prerequisite S3 of the AI operations): `code`, a stable name of the finding ('area.what', e.g. 'pfd.unit_mismatch'),
    empty until one is given; the corrections (Fix…) and an AI will then match the code instead of words of the text."""
    areas: tuple = ()
    code: str = ""
    key: str = ""             # a finding a person can accept with a reason (review_decide): the key of the decision…
    covers: dict = {}         # …and what it was accepted for: when that changes the finding comes back

    def __new__(cls, text: str, areas=(), code: str | None = None, key: str | None = None, covers: dict | None = None):
        obj = str.__new__(cls, text)
        obj.areas = tuple(areas)
        obj.code = code or getattr(text, "code", "") or ""
        obj.key = key or getattr(text, "key", "") or ""
        obj.covers = dict(covers or getattr(text, "covers", None) or {})
        return obj


CTRL_ROW_STATUSES = ("proposed", "confirmed")      # 0.15.139 (D1): a row of the control model an AI wrote is proposed


def _row_status(row: dict) -> str | None:
    """The status of a row of the control model in the database: 'proposed' (an AI wrote it, no person confirmed it yet) or NULL
    (written or confirmed by a person; 'confirmed' in the file is the same). Another word is refused."""
    s = str(row.get("status") or "").strip()
    if s and s not in CTRL_ROW_STATUSES:
        raise ValueError(_("status '{status}': proposed or confirmed").format(status=s))
    return "proposed" if s == "proposed" else None


def tag_areas(items, *areas) -> list:
    """The findings with `areas` given to those that have none yet (a code they have stays)."""
    return [i if isinstance(i, Issue) and i.areas else Issue(i, areas) for i in items]


class ProjectDB:
    """One project = one SQLite file at the project root (named in project.json)."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        cfg_path = self.root / "project.json"
        if not cfg_path.exists():
            msg = _("project.json not found in {root} — run the command from the project folder (the one with project.json) or pass --root <folder>")
            raise FileNotFoundError(msg.format(root=self.root))
        self.config = json.loads(cfg_path.read_text(encoding="utf-8"))
        from . import project as _project
        self.path = _project.db_file(self.root, self.config)   # 0.12.5: a local copy in the user data folder of this computer
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.moved_from = self._move_old_db(_project.old_db_file(self.root, self.config))
        self.con = sqlite3.connect(self.path, timeout=10)      # busy timeout: several dashboard requests / users at once
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA foreign_keys = ON")
        try:                                                    # 0.12.4: a database made before (WAL) goes back to the rollback journal
            if str(self.con.execute("PRAGMA journal_mode").fetchone()[0]).lower() == "wal":
                self.con.execute("PRAGMA journal_mode = DELETE")
        except sqlite3.OperationalError:                        # another connection is open: next time
            pass
        self.catalog = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
        from . import role_catalog                            # 0.15.89 (point 52): standard, the user's library, the project
        self.ccat = role_catalog.load(self.root, self.config)
        _project.touch_registry(self.root, self.config)         # known projects (~/.config/openpnid/projects.json)
        try:                                                    # 0.14.3: the project row follows project.json (tab Settings)
            from .settings import sync_project_row
            sync_project_row(self)
        except sqlite3.Error:
            pass

    def _move_old_db(self, old: Path | None) -> Path | None:
        """0.12.5: a database still next to project.json (up to 0.12.4) is copied to the new place with SQLite's backup (it takes a
        -wal file too) and removed from the project folder with its -wal / -shm — only when the new place is still empty."""
        if old is None or not old.exists() or self.path.exists() or old.resolve() == self.path.resolve():
            return None
        try:                                       # an empty file or a placeholder of a sync tool is not a database to move
            probe = sqlite3.connect(f"file:{old}?mode=ro", uri=True)
            try:
                real = old.stat().st_size > 0 and probe.execute("SELECT 1 FROM sqlite_master WHERE name = 'sub_equipment'").fetchone()
            finally:
                probe.close()
        except sqlite3.Error:
            real = False
        if not real:
            import sys as _sys
            print(_("warn: {old} is not a complete database (empty, or a placeholder of the synchronisation): left where it is, not used").format(old=old), file=_sys.stderr)
            return None
        src = sqlite3.connect(old, timeout=10)
        dst = sqlite3.connect(self.path)
        try:
            src.backup(dst)
            count = "SELECT (SELECT COUNT(*) FROM sqlite_master), (SELECT COUNT(*) FROM sqlite_master WHERE name = 'sub_equipment')"
            same = src.execute(count).fetchone() == dst.execute(count).fetchone()
            if same and src.execute(count).fetchone()[1]:
                q = "SELECT (SELECT COUNT(*) FROM equipment), (SELECT COUNT(*) FROM sub_equipment)"
                same = src.execute(q).fetchone() == dst.execute(q).fetchone()
            ok = same and dst.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            dst.close()
            src.close()
        if not ok:                                # the copy is not the same: nothing is moved, the old place stays in use
            self.path.unlink(missing_ok=True)
            raise RuntimeError(_("the database {old} could not be copied to {new} intact: nothing was moved — tell the developer").format(old=old, new=self.path))
        keep = self.path.with_name(self.path.stem + ".from-project-folder.db")      # the original is kept, outside the synchronised folder
        try:
            import shutil
            shutil.move(str(old), str(keep))
        except OSError:
            pass
        for f in (old.with_name(old.name + "-wal"), old.with_name(old.name + "-shm"), old.with_name(old.name + "-journal")):
            try:
                f.unlink()
            except OSError:                       # gone already, or still open elsewhere (Windows): the new copy is used anyway
                pass
        return old

    def files_record_identities(self) -> bool:
        """0.12.5: False for a PFD model of before 0.12.5 that was loaded somewhere (equipment ids) but does not record its tags:
        a database built from it here would number the tags again — the project must first be opened where its database is."""
        try:
            pfd = json.loads(self.model_path("pfd").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return True
        return bool(pfd.get("_identities")) or not any(e.get("id") is not None for e in pfd.get("equipment", []))

    def needs_capture(self) -> bool:
        """0.12.5: the database knows objects but the PFD model records no tag at all (a project of before 0.12.5, opened for the first
        time with 0.12.5 on the computer that has its database): the tags must be written into the files now."""
        if self.is_empty() or not self.scalar("SELECT 1 FROM sub_equipment LIMIT 1"):
            return False
        try:
            pfd = json.loads(self.model_path("pfd").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if pfd.get("_identities") or pfd.get("tag_counters"):
            return False
        return not any(se.get("tag") for e in pfd.get("equipment", []) for se in e.get("sub", []) or []) and \
            not any(e.get("tags") for e in pfd.get("equipment", []))

    def needs_upgrade(self) -> bool:
        """0.13.0: the database has a schema, and it is not the one of this program — init upgrades it (the dashboard does it at
        the opening: after a `git pull` the pages would otherwise read views of tables and columns that are not there yet)."""
        if not self.scalar("SELECT name FROM sqlite_master WHERE name = 'meta'"):
            return False
        def key(v):
            return tuple(int(x) if x.isdigit() else 0 for x in str(v or "0").split("."))
        if key(self.scalar("SELECT value FROM meta WHERE key = 'schema_version'")) < key(SCHEMA_VERSION):
            return True
        if self.missing_views():                         # 0.15.4: an upgrade stopped half way (views dropped, number already new)
            return True
        sql = self.scalar("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'stream'") or ""
        return "from_equipment_id" in sql and "<= 1" not in sql      # 0.15.5: the table stream of 0.15.3 not made yet

    def missing_views(self) -> list[str]:
        """0.15.4: the views of views.sql that the database does not have."""
        want = re.findall(r"^CREATE VIEW (?:IF NOT EXISTS )?(\w+)", VIEWS_FILE.read_text(encoding="utf-8"), re.M)
        have = set(self.view_names())
        return [v for v in want if v not in have]

    def is_empty(self) -> bool:
        """0.12.5: nothing loaded yet (no schema, or no unit and no equipment) — a computer that opens the project for the first time."""
        if not self.scalar("SELECT name FROM sqlite_master WHERE name = 'meta'"):
            return True
        return not self.scalar("SELECT 1 FROM unit LIMIT 1") and not self.scalar("SELECT 1 FROM equipment LIMIT 1")

    # ---------------------------------------------------------------- schema
    def create(self) -> None:
        """Create a new database or upgrade an existing one to the current schema."""
        version = None
        if self.scalar("SELECT name FROM sqlite_master WHERE name = 'meta'"):
            version = self.scalar("SELECT value FROM meta WHERE key = 'schema_version'")
        if version and version != SCHEMA_VERSION:       # 0.15.127 (point 83): a safety copy of the project before the upgrade
            from .updates import backup_before_upgrade
            kept = backup_before_upgrade(self, version)
            if kept:
                print(_("Safety copy of the project before the upgrade of the database: {folder}").format(folder=kept))
        while version in MIGRATIONS:
            old = version
            for v in self.view_names():        # views are re-created below: drop them so tables can be rebuilt
                if v != "v_tag":
                    self.con.execute(f"DROP VIEW IF EXISTS {v}")
            self.con.execute("PRAGMA foreign_keys = OFF")
            self.con.executescript((MIGRATIONS_DIR / MIGRATIONS[version]).read_text(encoding="utf-8"))
            self.con.execute("PRAGMA foreign_keys = ON")
            version = self.scalar("SELECT value FROM meta WHERE key = 'schema_version'")
            print(_("Migrated schema {old} -> {new}").format(old=old, new=version))
        self.con.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
        if version and version != SCHEMA_VERSION:       # 0.15.4: schema.sql wrote the new number; keep the old one until the upgrade
            self.con.execute("UPDATE meta SET value = ? WHERE key = 'schema_version'", (version,))     # is complete (end of create):
            self.con.commit()                           # an upgrade that stops half way is taken again at the next opening
        self._relax_stream_ends()                                           # 0.15.3: a stream end may be open
        self._parameter_thresholds()                                        # 0.15.26: rows of kind parameter (CALC)
        self._typical_ports_bidir()                                         # 0.15.38: bidir ports, kind, service, DN
        self._loop_pv_ports()                                               # 0.15.77: pv of a loop on a port or a signal
        self._line_value_proposed()                                         # 0.16.1 (D4): a line value written by an AI is proposed
        self._ensure_columns()                                              # 0.13.0: columns added to tables that already exist
        self.con.executescript(VIEWS_FILE.read_text(encoding="utf-8"))     # views always re-created
        self._migrate_drives_attr()
        self._migrate_loops()
        self._migrate_switches()
        self.con.commit()                                                   # journal_mode cannot change inside a transaction
        self.con.execute("PRAGMA journal_mode = DELETE")    # 0.12.4: no -wal file: the .db is complete between two requests, so a
                                                            # project folder synchronised between computers carries a whole database
        self._seed_behaviours()
        self._default_behaviours()
        self._default_ranks()
        self._seed_properties()
        from . import units
        units.sync(self)                                                    # 0.15.25: the table of the units
        from . import piping
        piping.seed_services(self)                                          # 0.11: line services of line_styles.json
        self.con.execute("INSERT OR IGNORE INTO plant_state (code, name, description, sort) VALUES (?, ?, ?, -1)",
                         (ANY_STATE, "Any state", "Reserved: holds in every plant state"))
        p = self.config["project"]
        self.con.execute("INSERT OR IGNORE INTO project (id, code, name, client) VALUES (1, ?, ?, ?)",
                         (p["code"], p["name"], p["client"]))
        self.con.commit()
        self.con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', ?)", (SCHEMA_VERSION,))   # 0.15.4: complete
        self.con.commit()
        from .settings import sync_project_row
        sync_project_row(self)
        self._update_project_json(self.scalar("SELECT value FROM meta WHERE key = 'schema_version'"))

    NEW_COLUMNS = (("sub_equipment", "mounted_on_id", "INTEGER REFERENCES sub_equipment(id)"),          # 0.13.0
                   ("sub_equipment", "mounted_on_nozzle", "TEXT"),
                   ("component", "rank", "TEXT"),
                   ("line", "tap_next", "INTEGER NOT NULL DEFAULT 1"),
                   ("line", "typical_local", "TEXT"),                                             # 0.15.29
                   ("sub_equipment", "drawn", "INTEGER NOT NULL DEFAULT 1"),                      # 0.15.49 (point 37)
                   ("sub_equipment", "mounted_side", "TEXT"),                                     # 0.15.55
                   ("calc_input", "source_component", "TEXT"),                                    # 0.15.61 (point 58)
                   ("sub_equipment", "part_id", "INTEGER REFERENCES part(id)"),                   # 0.15.67 (point 60)
                   ("calc_input", "source_port", "TEXT"),                                         # 0.15.76 (point 65)
                   ("typical_port", "uom", "TEXT"),                                               # 0.15.76 (point 65)
                   ("typical_port", "rule", "TEXT"),                                              # 0.15.78 (point 65)
                   ("connection", "rule", "TEXT"),                                                # 0.15.78 (point 65)
                   ("attr", "safety_ref", "TEXT"),                                                # point 71: safety requirement on a value
                   ("attr", "safety_by", "TEXT"),
                   ("attr", "safety_on", "TEXT"),
                   ("attr", "safety_log", "TEXT"),
                   ("setpoint", "status", "TEXT"),                                                # 0.15.139 (D1): a row an AI wrote = proposed
                   ("alarm", "status", "TEXT"),
                   ("threshold", "status", "TEXT"),
                   ("equipment_state", "status", "TEXT"),
                   ("interlock", "status", "TEXT"),                                               # 0.15.142
                   ("setpoint", "starting_output_ref", "TEXT"),                                   # 0.16.52 (issue #19)
                   ("threshold", "value_ref", "TEXT"),
                   ("threshold", "delay_ref", "TEXT"),
                   ("equipment", "scope", "TEXT"),                                                # 0.16.55 (issue #31)
                   ("sub_equipment", "scope", "TEXT"),
                   ("line", "scope", "TEXT"),
                   ("line", "proposed", "TEXT"))                                                  # 0.17.1: fields of a line an AI wrote

    def _relax_stream_ends(self) -> None:
        """0.15.3: the table stream of an older database requires exactly one end object per side; an open end (the equipment it
        reached was deleted) needs none. SQLite cannot change a CHECK: the table is rebuilt with the same rows (values,
        compositions and diagram edges keep their stream ids). Run after schema.sql, before the views are created again."""
        sql = self.scalar("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'stream'") or ""
        if "<= 1" in sql or "from_equipment_id" not in sql:
            return
        self.con.commit()
        self.con.execute("PRAGMA foreign_keys = OFF")    # dropping the old table must not cascade to the values
        # 0.15.5: a table once renamed by a migration (to_0.5) is stored as CREATE TABLE "stream": the name may be quoted
        new, n_head = re.subn(r'^\s*CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?["`\[]?stream["`\]]?\s*\(', "CREATE TABLE stream_new (", sql, count=1)
        new, n_check = re.subn(r"IS\s+NOT\s+NULL\s*\)\s*=\s*1\s*\)", "IS NOT NULL) <= 1)", new)
        if n_head != 1 or n_check != 2:
            self.con.execute("PRAGMA foreign_keys = ON")
            raise sqlite3.OperationalError(_("the table stream has a definition this upgrade does not recognise — nothing changed"))
        cols = ", ".join(r["name"] for r in self.rows("PRAGMA table_info(stream)"))
        drops = "".join(f"DROP VIEW IF EXISTS {v}; " for v in self.view_names() if v != "v_tag")     # a view on the table stops the rename
        try:                                             # 0.15.4: all in one transaction — it is done whole or not at all
            self.con.executescript(f"BEGIN IMMEDIATE; {drops}DROP TABLE IF EXISTS stream_new; {new}; "
                                   f"INSERT INTO stream_new ({cols}) SELECT {cols} FROM stream; DROP TABLE stream; "
                                   f"ALTER TABLE stream_new RENAME TO stream; COMMIT;")
        except sqlite3.Error:
            if self.con.in_transaction:
                self.con.rollback()
            self.con.executescript(VIEWS_FILE.read_text(encoding="utf-8"))     # never leave the database without its views
            raise
        finally:
            self.con.execute("PRAGMA foreign_keys = ON")
        if "<= 1" not in (self.scalar("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'stream'") or ""):
            raise sqlite3.OperationalError(_("the table stream was rebuilt but still refuses an open end"))     # never silent
        print(_("Streams: an end may now be open (table rebuilt)"))

    def _parameter_thresholds(self) -> None:
        """0.15.26: the table threshold of an older database has no column kind and requires a condition; a parameter of a CALC
        (decision: the parameters are rows of the table of the thresholds) has none. The table is rebuilt with the
        same rows, in one transaction, like the table stream in 0.15.3 (views dropped, created again by create())."""
        sql = self.scalar("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'threshold'") or ""
        if not sql or "kind" in {r["name"] for r in self.rows("PRAGMA table_info(threshold)")}:
            return
        new = re.search(r"CREATE TABLE IF NOT EXISTS threshold \((.*?)\n\);", SCHEMA_FILE.read_text(encoding="utf-8"), re.S)
        if not new:
            raise sqlite3.OperationalError(_("schema.sql has no table threshold — nothing changed"))
        cols = ", ".join(r["name"] for r in self.rows("PRAGMA table_info(threshold)"))
        self.con.commit()
        self.con.execute("PRAGMA foreign_keys = OFF")
        drops = "".join(f"DROP VIEW IF EXISTS {v}; " for v in self.view_names() if v != "v_tag")
        try:
            self.con.executescript(f"BEGIN IMMEDIATE; {drops}DROP TABLE IF EXISTS threshold_new; CREATE TABLE threshold_new ({new[1]}\n); "
                                   f"INSERT INTO threshold_new ({cols}) SELECT {cols} FROM threshold; DROP TABLE threshold; "
                                   f"ALTER TABLE threshold_new RENAME TO threshold; COMMIT;")
        except sqlite3.Error:
            if self.con.in_transaction:
                self.con.rollback()
            self.con.executescript(VIEWS_FILE.read_text(encoding="utf-8"))     # never leave the database without its views
            raise
        finally:
            self.con.execute("PRAGMA foreign_keys = ON")
        print(_("Thresholds: a row may be a parameter of a calculated variable (table rebuilt)"))

    def _line_value_proposed(self) -> None:
        """0.16.1 (decision D4 of 24/12): a value of a line written by an AI has the status 'proposed' until a person confirms it. The
        table line_value of an older database refuses that word in its CHECK: it is rebuilt with the same rows, in one transaction,
        like the table threshold in 0.15.26 (views dropped, created again by create())."""
        sql = self.scalar("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'line_value'") or ""
        if not sql or "'proposed'" in sql:
            return
        new = re.search(r"CREATE TABLE IF NOT EXISTS line_value \((.*?)\n\);", SCHEMA_FILE.read_text(encoding="utf-8"), re.S)
        if not new:
            raise sqlite3.OperationalError(_("schema.sql has no table line_value — nothing changed"))
        body = re.sub(r"--[^\n]*", "", new[1])
        cols = ", ".join(r["name"] for r in self.rows("PRAGMA table_info(line_value)"))
        self.con.commit()
        self.con.execute("PRAGMA foreign_keys = OFF")
        drops = "".join(f"DROP VIEW IF EXISTS {v}; " for v in self.view_names() if v != "v_tag")
        try:
            self.con.executescript(f"BEGIN IMMEDIATE; {drops}DROP TABLE IF EXISTS line_value_new; CREATE TABLE line_value_new ({body}\n); "
                                   f"INSERT INTO line_value_new ({cols}) SELECT {cols} FROM line_value; DROP TABLE line_value; "
                                   f"ALTER TABLE line_value_new RENAME TO line_value; COMMIT;")
        except sqlite3.Error:
            if self.con.in_transaction:
                self.con.rollback()
            self.con.executescript(VIEWS_FILE.read_text(encoding="utf-8"))     # never leave the database without its views
            raise
        finally:
            self.con.execute("PRAGMA foreign_keys = ON")

    def _typical_ports_bidir(self) -> None:
        """0.15.38: the table typical_port of an older database refuses a 'bidir' port and has no kind, service, DN, description.
        SQLite cannot change a CHECK: the table is rebuilt with the same rows (the Load of the PFD writes them again anyway), in
        one transaction, like the table threshold in 0.15.26 (views dropped, created again by create())."""
        if not self.scalar("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'typical_port'"):
            return
        have = [r["name"] for r in self.rows("PRAGMA table_info(typical_port)")]
        if "kind" in have:
            return
        new = re.search(r"CREATE TABLE IF NOT EXISTS typical_port \((.*?)\n\);", SCHEMA_FILE.read_text(encoding="utf-8"), re.S)
        if not new:
            raise sqlite3.OperationalError(_("schema.sql has no table typical_port — nothing changed"))
        cols = ", ".join(have)
        self.con.commit()
        self.con.execute("PRAGMA foreign_keys = OFF")
        drops = "".join(f"DROP VIEW IF EXISTS {v}; " for v in self.view_names() if v != "v_tag")
        try:
            self.con.executescript(f"BEGIN IMMEDIATE; {drops}DROP TABLE IF EXISTS typical_port_new; CREATE TABLE typical_port_new ({new[1]}\n); "
                                   f"INSERT INTO typical_port_new ({cols}) SELECT {cols} FROM typical_port; DROP TABLE typical_port; "
                                   f"ALTER TABLE typical_port_new RENAME TO typical_port; COMMIT;")
        except sqlite3.Error:
            if self.con.in_transaction:
                self.con.rollback()
            self.con.executescript(VIEWS_FILE.read_text(encoding="utf-8"))     # never leave the database without its views
            raise
        finally:
            self.con.execute("PRAGMA foreign_keys = ON")
        print(_("Typical ports: a port may be bidir, with a kind, a service and a DN (table rebuilt)"))

    def _loop_pv_ports(self) -> None:
        """0.15.77 (point 65 and 59.3 of the list): the pv of a loop may be a port of its typical (pv_port, the object NULL while
        nothing reaches the port) or a signal of a component (pv_component). SQLite cannot drop a NOT NULL: the table control_loop is
        rebuilt with the same rows, in one transaction (views dropped, created again by create(); the outputs keep their loop id)."""
        if not self.scalar("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'control_loop'"):
            return
        have = [r["name"] for r in self.rows("PRAGMA table_info(control_loop)")]
        if "pv_port" in have:
            return
        new = re.search(r"CREATE TABLE IF NOT EXISTS control_loop \((.*?)\n\);", SCHEMA_FILE.read_text(encoding="utf-8"), re.S)
        if not new:
            raise sqlite3.OperationalError(_("schema.sql has no table control_loop — nothing changed"))
        cols = ", ".join(have)
        self.con.commit()
        self.con.execute("PRAGMA foreign_keys = OFF")     # dropping the old table must not cascade to the outputs
        drops = "".join(f"DROP VIEW IF EXISTS {v}; " for v in self.view_names() if v != "v_tag")
        try:
            self.con.executescript(f"BEGIN IMMEDIATE; {drops}DROP TABLE IF EXISTS control_loop_new; CREATE TABLE control_loop_new ({new[1]}\n); "
                                   f"INSERT INTO control_loop_new ({cols}) SELECT {cols} FROM control_loop; DROP TABLE control_loop; "
                                   f"ALTER TABLE control_loop_new RENAME TO control_loop; COMMIT;")
        except sqlite3.Error:
            if self.con.in_transaction:
                self.con.rollback()
            self.con.executescript(VIEWS_FILE.read_text(encoding="utf-8"))     # never leave the database without its views
            raise
        finally:
            self.con.execute("PRAGMA foreign_keys = ON")
        print(_("Control loops: the pv may be a port of the typical or a signal of a component (table rebuilt)"))

    def _ensure_columns(self) -> None:
        """0.13.0: the columns a newer schema adds to tables that already exist (CREATE TABLE IF NOT EXISTS does not add them).
        Run after schema.sql, so that every table is there whatever the version the database comes from, and before the views."""
        for table, column, ddl in self.NEW_COLUMNS:
            if column not in {r["name"] for r in self.rows(f"PRAGMA table_info({table})")}:
                self.con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    def nozzle_rank(self, role: str | None) -> str | None:
        """0.13.0: rank of a nozzle from its role (component_catalog.json roles.<role>.rank): 'tap' carries a mounted object and
        no line, 'mount' is the connection of a mounted object, 'none' is not a process connection; None = main, the end of a line."""
        return ((self.ccat or {}).get("roles", {}).get(role or "", {}) or {}).get("rank")

    def _default_ranks(self) -> None:
        """component.rank of every nozzle from the catalog (init: the catalog may have changed, or the column is new)."""
        for r in self.rows("SELECT DISTINCT role FROM component WHERE kind = 'nozzle'"):
            self.con.execute("UPDATE component SET rank = ? WHERE kind = 'nozzle' AND role IS ?", (self.nozzle_rank(r["role"]), r["role"]))
        for r in self.rows("SELECT DISTINCT role FROM component WHERE kind <> 'nozzle' AND role IS NOT NULL"):     # 0.15.27: a signal only for the I/O list
            rk = self.nozzle_rank(r["role"])
            self.con.execute("UPDATE component SET rank = ? WHERE kind <> 'nozzle' AND role IS ?", (rk if rk == "io" else None, r["role"]))

    def _migrate_drives_attr(self) -> None:
        """0.10.2: the old text attribute 'drives' (tag of the driven machine on a MO / VSD) becomes the relation."""
        for a in self.rows("SELECT a.owner_id, a.value FROM attr a WHERE a.owner_kind = 'sub_equipment' AND a.key = 'drives'"):
            try:
                target = self.sub_equipment_id(a["value"].strip())
            except KeyError:
                continue
            self.con.execute("UPDATE sub_equipment SET drives_id = ? WHERE id = ? AND drives_id IS NULL", (target, a["owner_id"]))
            self.con.execute("DELETE FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = ? AND key = 'drives'", (a["owner_id"],))

    def _migrate_loops(self) -> None:
        """0.10.5: rows of the old controller classes (TIC, LIC...) become LOOP with the old letters (tag unchanged); one loop
        counter per unit — a number already used by another loop of the unit is renumbered (reported)."""
        legacy = self.catalog.get("legacy_loop_classes", [])
        if not legacy:
            return
        q = ",".join("?" * len(legacy))
        for r in self.rows(f"SELECT id, unit_id, class_code, seq FROM sub_equipment WHERE class_code IN ({q}) ORDER BY status = 'active' DESC, id", legacy):
            seq = r["seq"]
            if self.scalar("SELECT 1 FROM sub_equipment WHERE unit_id = ? AND class_code = 'LOOP' AND seq = ?", (r["unit_id"], seq)):
                old = self.tag(r["id"])
                seq = (self.scalar("SELECT MAX(seq) FROM sub_equipment WHERE unit_id = ? AND class_code IN ('LOOP', " + q + ")",
                                   (r["unit_id"], *legacy)) or 0) + 1
                print(_("Loop {old}: tag number already used by another loop of the unit -> {seq:03d}").format(old=old, seq=seq))
            self.con.execute("UPDATE sub_equipment SET class_code = 'LOOP', tag_letters = ?, seq = ? WHERE id = ?", (r["class_code"], seq, r["id"]))
        self.con.execute(f"UPDATE typical_object SET class_code = 'LOOP' WHERE class_code IN ({q})", legacy)
        for u in self.rows("SELECT unit_id, MAX(seq) AS m FROM sub_equipment WHERE class_code = 'LOOP' GROUP BY unit_id"):
            self.con.execute("INSERT OR IGNORE INTO tag_sequence (unit_id, class_code, next_seq) VALUES (?, 'LOOP', 1)", (u["unit_id"],))
            self.con.execute("UPDATE tag_sequence SET next_seq = MAX(next_seq, ?) WHERE unit_id = ? AND class_code = 'LOOP'", (u["m"] + 1, u["unit_id"]))
        self.con.execute(f"DELETE FROM tag_sequence WHERE class_code IN ({q})", legacy)

    def _migrate_switches(self) -> None:
        """0.10.8: one class per switch variable (LS, PS, TS, FS, PDS, ZS) — rows of the old classes (LSH, LSLL, PSH, ZSO...) change
        LETTERS, keep their number unless it is taken in the unit (then the next free number); the old high / low / open meaning
        becomes the attribute switch_function. Everything is recorded in tag_rename (old tag, new tag, why). Ids, alarms,
        interlock terms and drawings' db_id are untouched: only the tag text changes (apply to files: openpnid renames --apply)."""
        legacy = self.legacy_switches()
        if not legacy:
            return
        q = ",".join("?" * len(legacy))
        rows = self.rows(f"SELECT id, unit_id, class_code, seq, status FROM sub_equipment WHERE class_code IN ({q})", tuple(legacy))
        if not rows:
            return
        by_target: dict = {}
        for r in rows:
            by_target.setdefault((r["unit_id"], legacy[r["class_code"]][0]), []).append(r)
        for (unit_id, new_cls), cands in sorted(by_target.items()):
            taken = {x["seq"] for x in self.rows("SELECT seq FROM sub_equipment WHERE unit_id = ? AND class_code = ?", (unit_id, new_cls))}
            cands.sort(key=lambda r: (r["status"] != "active", r["seq"], r["id"]))     # active first; same number: the older object keeps it
            plan, pending = {}, []
            for r in cands:
                if r["seq"] in taken:
                    pending.append(r)
                else:
                    plan[r["id"]] = r["seq"]; taken.add(r["seq"])
            nxt = max(taken | {0}) + 1
            for r in pending:
                plan[r["id"]] = nxt; taken.add(nxt); nxt += 1
            for r in cands:
                old_tag = self.tag(r["id"])
                fn = legacy[r["class_code"]][1]
                self.con.execute("UPDATE sub_equipment SET class_code = ?, seq = ? WHERE id = ?", (new_cls, plan[r["id"]], r["id"]))
                new_tag = self.tag(r["id"])
                why = "letters" if plan[r["id"]] == r["seq"] else "letters+number"
                self.con.execute("INSERT INTO tag_rename (sub_equipment_id, old_tag, new_tag, why, status) VALUES (?, ?, ?, ?, ?)",
                                 (r["id"], old_tag, new_tag, why, r["status"]))
                if not self.scalar("SELECT 1 FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = ? AND key = 'switch_function'", (r["id"],)):
                    self.con.execute("INSERT INTO attr (owner_kind, owner_id, key, value, uom, source, status) VALUES ('sub_equipment', ?, 'switch_function', ?, '', 'design', 'wip')",
                                     (r["id"], fn))
                print(_("Switch {old} -> {new}").format(old=old_tag, new=new_tag) + ("  (" + _("number changed: already taken") + ")" if why != "letters" else ""))
            self.con.execute("INSERT OR IGNORE INTO tag_sequence (unit_id, class_code, next_seq) VALUES (?, ?, 1)", (unit_id, new_cls))
            self.con.execute("UPDATE tag_sequence SET next_seq = MAX(next_seq, ?) WHERE unit_id = ? AND class_code = ?", (nxt, unit_id, new_cls))
        print(_("Tags changed: now run  openpnid renames --apply  (model files and drawings still carry the old tags; do not run pid / interlocks --drawio before)"))
        self.con.execute("UPDATE typical_object SET class_code = CASE class_code " +
                         " ".join(f"WHEN '{k}' THEN '{v[0]}'" for k, v in legacy.items()) + f" END WHERE class_code IN ({q})", tuple(legacy))
        self.con.execute(f"DELETE FROM tag_sequence WHERE class_code IN ({q})", tuple(legacy))

    def class_known(self, code: str) -> bool:
        """True when the class code is in the catalog (equipment or instrument): the class of such an item is not editable once saved."""
        return code in self.catalog.get("codes", {}) or code in self.catalog.get("instrument_codes", {})

    def legacy_switches(self) -> dict:
        """{old class: (new class, switch_function)} — the old switch classes (LSH, PSL, ZSO...) of equipment_catalog.json."""
        return {k: tuple(v) for k, v in self.catalog.get("legacy_switch_classes", {}).items() if not k.startswith("_")}

    def switch_functions(self, class_code: str) -> list[str]:
        """Allowed values of switch_function for a switch class (empty for other classes)."""
        sf = self.catalog.get("switch_functions", {})
        kind = sf.get("by_code", {}).get(class_code)
        return list(sf.get(kind, [])) if kind else []

    def class_tree(self) -> list[tuple[str, list[tuple[str | None, list[tuple[str, str]]]]]]:
        """Class picker tree: [(category, [(family | None, [(code, description)])])]; a category with a plain list has the family None.
        Classes of the catalogs that the tree does not list are gathered under the category 'other'."""
        codes = dict(self.catalog["codes"]) | dict(self.catalog.get("instrument_codes", {}))
        out, seen = [], set()
        for cat, body in self.catalog.get("class_tree", {}).items():
            if cat.startswith("_"):
                continue
            fams = [(None, body)] if isinstance(body, list) else list(body.items())
            sub = []
            for fam, lst in fams:
                items = [(c, codes[c]) for c in lst if c in codes]
                seen |= {c for c, _d in items}
                if items:
                    sub.append((fam, items))
            if sub:
                out.append((cat, sub))
        rest = [(c, d) for c, d in codes.items() if c not in seen]
        if rest:
            out.append(("other", [(None, rest)]))
        return out

    def _seed_behaviours(self) -> None:
        """Default behaviours from behaviours.json — added if missing, never overwritten (a project may edit them)."""
        for b in json.loads(BEHAVIOURS_FILE.read_text(encoding="utf-8"))["behaviours"]:
            self._upsert_behaviour(b, replace=False)

    def _upsert_behaviour(self, b: dict, replace: bool = True) -> None:
        cols = ["code", "name", "description", *BEHAVIOUR_FLAGS]
        vals = [b["code"], b["name"], b.get("description"), *[int(bool(b.get(f, 0))) for f in BEHAVIOUR_FLAGS]]
        verb = "INSERT OR REPLACE" if replace else "INSERT OR IGNORE"
        self.con.execute(f"{verb} INTO behaviour ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals)

    def _seed_properties(self) -> None:
        """Base stream properties from stream_properties.json — added if missing; project rows (project = 1) untouched."""
        for p in json.loads(PROPERTIES_FILE.read_text(encoding="utf-8"))["properties"]:
            self.con.execute("INSERT OR IGNORE INTO stream_property (code, name, uom, project, sort) VALUES (?, ?, ?, 0, ?)",
                             (p["code"], p["name"], p.get("uom", ""), p.get("sort", 0)))

    def variant_of(self, sid: int) -> str:
        """The words that name the variant of an object in the database (its attributes symbol / type / valve_type / actuator_type)."""
        return variant_text({r["key"]: r["value"] for r in self.rows(
            "SELECT key, value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = ? AND key IN (%s)" % ",".join("?" * len(VARIANT_KEYS)), (*VARIANT_KEYS, sid))})

    def component_rules(self, class_code: str, variant: str = "") -> list[dict]:
        """Standard components of a class from component_catalog.json: [{role, level R|D|O, multiple?, name, kind, direction}].
        0.13.20: the list of the variant the words name (catalog_rules), when the class has one."""
        if not self.ccat:
            return []
        out = []
        for e in catalog_rules(self.ccat, class_code, variant) or []:
            r = self.ccat["roles"].get(e["role"], {})
            out.append({**e, "name": r.get("name", e["role"]), "kind": r.get("kind", "other"), "direction": r.get("direction")})
        return out

    def made_to_mount(self, class_code: str, variant: str = "") -> bool:
        """0.15.15: is the class made to be mounted — does the catalog give it a connection of rank mount (the process_connection of
        a TT, a PT, a level switch, a cap)? Then it is offered on a nozzle or a tap even before it has that connection."""
        if class_code in set(self.catalog.get("inline_classes", [])):
            return False
        return any(self.nozzle_rank(r["role"]) == "mount" for r in self.component_rules(class_code, variant))

    def missing_rules(self, class_code: str, existing: list[dict], levels=("R",), variant: str = "") -> list[dict]:
        """0.12.3: the catalog rules of `levels` that the existing components do not satisfy. A rule is satisfied by a component with
        its role, or else by a component of the same kind and direction (bidir fits both) that has no role, or a role foreign to the
        class — a pump with N1 'in' and N2 'out' without roles has its suction and discharge. Each component satisfies one rule."""
        rules = [r for r in self.component_rules(class_code, variant) if r["level"] in levels]
        class_roles = {r["role"] for r in self.component_rules(class_code, variant)}
        free = list(existing or [])
        missing = []
        for rule in rules:                                   # first by role
            hit = next((c for c in free if c.get("role") == rule["role"]), None)
            if hit is not None:
                free.remove(hit)
                if rule.get("multiple"):                     # every component with that role is the same rule
                    free = [c for c in free if c.get("role") != rule["role"]]
            else:
                missing.append(rule)
        still = []
        for rule in missing:                                 # then by kind and direction, among the components without a role of the class
            def fits(c):
                if c.get("role") in class_roles or (c.get("kind") or "nozzle") != rule["kind"]:
                    return False
                d = rule.get("direction")
                return not d or c.get("direction") in (d, "bidir")
            hit = next((c for c in free if fits(c)), None)
            if hit is not None:
                free.remove(hit)
            else:
                still.append(rule)
        return still

    def standard_components(self, class_code: str, existing: list[dict], levels=("R",), variant: str = "") -> list[dict]:
        """Components to ADD to `existing` for the catalog rules of `levels` it does not satisfy (missing_rules): names N1, N2…
        (nozzles) or SH1 / EL1 / SG1 / IN1 / SP1, continuing after the existing names. 0.12.3: the required ones (R) by default;
        the defaults (D) only when asked."""
        names = {c.get("name") for c in existing}
        prefix = self.ccat.get("name_prefix", {})
        added = []
        for rule in self.missing_rules(class_code, existing, levels, variant):
            pre = prefix.get(rule["kind"], "C")
            n = 1
            while f"{pre}{n}" in names:
                n += 1
            comp = {"name": f"{pre}{n}", "kind": rule["kind"], "role": rule["role"]}
            if rule.get("direction"):
                comp["direction"] = rule["direction"]
            comp["description"] = rule["name"]
            names.add(comp["name"]); added.append(comp)
        return added

    def default_behaviour(self, class_code: str) -> str:
        d = self.catalog.get("behaviour_defaults", {})
        return d.get("by_code", {}).get(class_code, d.get("default", "passive"))

    def _default_behaviours(self) -> None:
        """Items without behaviour (e.g. after the 0.7 -> 0.8 migration) get the catalog default."""
        for r in self.rows("SELECT id, class_code FROM sub_equipment WHERE behaviour IS NULL"):
            self.con.execute("UPDATE sub_equipment SET behaviour = ? WHERE id = ?", (self.default_behaviour(r["class_code"]), r["id"]))

    def _update_project_json(self, version: str) -> None:
        cfg_path = self.root / "project.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        changed = cfg["toolchain"].get("schema_version") != version
        cfg["toolchain"]["schema_version"] = version
        models = cfg["toolchain"].setdefault("models", {})
        if "piping" not in models:                                          # 0.11: the piping model joins the chain
            models["piping"] = self.DEFAULT_MODELS["piping"]; changed = True
        if "line_list" not in cfg.get("paths", {}):
            cfg.setdefault("paths", {})["line_list"] = "04_lists/line_list"; changed = True
        if "equipment_list" not in cfg.get("paths", {}):                   # 0.11.8
            cfg.setdefault("paths", {})["equipment_list"] = "04_lists/equipment_list"; changed = True
        if "io_list" not in cfg.get("paths", {}):                          # 0.11.11
            cfg.setdefault("paths", {})["io_list"] = "04_lists/io_list"; changed = True
        for k, v in (("nozzle_list", "04_lists/nozzle_list"), ("rfq", "05_procurement/rfq"), ("dexpi", "03_schematics/dexpi"), ("motor_list", "04_lists/motor_list")):   # 0.11.12, 0.12.1
            if k not in cfg.get("paths", {}):
                cfg.setdefault("paths", {})[k] = v; changed = True
        if changed:
            cfg_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            self.config = cfg

    # --------------------------------------------------------------- helpers
    DEFAULT_MODELS = {"bfd": "03_schematics/bfd/bfd_model.json", "pfd": "03_schematics/pfd/pfd_model.json",
                      "bal": "02_calculations/balances/balance_model.json", "ctrl": "03_schematics/ctrl/ctrl_model.json",
                      "team": "00_management/team_model.json", "piping": "03_schematics/pid/piping_model.json"}

    def model_path(self, key: str) -> Path:
        """Path of a model file: toolchain.models.<key> in project.json, else the standard location."""
        return self.root / self.config.get("toolchain", {}).get("models", {}).get(key, self.DEFAULT_MODELS[key])

    def allowed_attr_keys(self, class_code: str) -> set[str]:
        """Attribute keys the catalogs allow for a class (equipment_catalog + attr_catalog), common keys included."""
        allowed = set(self.catalog["attr_keys"]["common"]) | set(self.catalog["attr_keys"]["by_code"].get(class_code, []))
        acat_file = PKG_DIR / "attr_catalog.json"
        if acat_file.exists():
            acat = json.loads(acat_file.read_text(encoding="utf-8"))
            allowed |= {r["key"] for r in acat.get("common", [])}
            base = acat.get("alias", {}).get(class_code, class_code)
            allowed |= {r["key"] for r in acat.get("classes", {}).get(base, {}).get("attrs", [])}
            allowed |= {r["key"] for r in acat.get("extra", {}).get(class_code, [])}
            allowed -= set(acat.get("classes", {}).get(base, {}).get("exclude_common", []))
        return allowed

    def scalar(self, sql: str, args=()):
        row = self.con.execute(sql, args).fetchone()
        return row[0] if row else None

    def rows(self, sql: str, args=()):
        return self.con.execute(sql, args).fetchall()

    def _id(self, table: str, code: str, col: str = "code") -> int:
        rid = self.scalar(f"SELECT id FROM {table} WHERE {col} = ?", (code,))
        if rid is None:
            raise KeyError(_("{table} '{code}' not found").format(table=table, code=code))
        return rid

    def _unit_ref(self, ref: str) -> int:
        """Unit of a BFD diagram node: its code ('010'), or cell + code ('30010') when two cells use the same code."""
        rows = self.rows("SELECT u.id FROM unit u JOIN cell c ON c.id = u.cell_id WHERE u.code = ? OR c.code || u.code = ?", (ref, ref))
        if not rows:
            raise KeyError(_("{table} '{code}' not found").format(table="unit", code=ref))
        if len(rows) > 1:
            raise ValueError(_("unit '{code}' exists in more than one cell — write it as cell + unit (e.g. 30{code})").format(code=ref))
        return rows[0]["id"]

    def stream_id(self, number: str, level: str = "BFD") -> int:
        sid = self.scalar("SELECT id FROM stream WHERE number = ? AND level = ?", (number, level))
        if sid is None:
            raise KeyError(_("{level} stream '{number}' not found").format(level=level, number=number))
        return sid

    def sub_equipment_id(self, tag: str) -> int:
        """15P tag ('30020EV001') -> sub_equipment id."""
        m = TAG_RE.match(tag)
        if not m:
            raise KeyError(_("'{tag}' is not a valid 15P tag").format(tag=tag))
        sid = self.scalar("SELECT sub_equipment_id FROM v_tag WHERE tag15p = ? ORDER BY status = 'active' DESC LIMIT 1", (tag,))   # letters may differ from the class (LOOP)
        if sid is None and self.scalar("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'tag_rename'"):
            sid = self.scalar("SELECT sub_equipment_id FROM tag_rename WHERE old_tag = ? ORDER BY status = 'active' DESC, id LIMIT 1", (tag,))
            if sid is not None:                      # 0.10.8: a model file that still carries the tag from before the migration
                self._old_tags_seen = getattr(self, "_old_tags_seen", set()) | {tag}
        if sid is None:
            raise KeyError(_("sub_equipment '{tag}' not found").format(tag=tag))
        if self.scalar("SELECT status FROM sub_equipment WHERE id = ?", (sid,)) != "active":
            self._deleted_refs = getattr(self, "_deleted_refs", set()) | {tag}     # 0.10.15: reported by load and check
        return sid

    def equipment_ref(self, ref) -> int:
        """PFD equipment reference = its database id (int, or digits as text). Must exist and be active."""
        try:
            eid = int(ref)
        except (TypeError, ValueError):
            raise KeyError(_("'{ref}' is not an equipment id").format(ref=ref)) from None
        row = self.rows("SELECT status FROM equipment WHERE id = ?", (eid,))
        if not row:
            raise KeyError(_("equipment id {id} not found").format(id=eid))
        if row[0]["status"] != "active":
            raise KeyError(_("equipment id {id} is deleted").format(id=eid))
        return eid

    def endpoint(self, ref, level: str):
        """Stream endpoint reference -> (unit_id, terminal_id, equipment_id).

        Both levels: 'BL-*' -> terminal; 'open' -> no end object (0.15.3).  BFD: other refs are unit codes.
        PFD: other refs are equipment ids (int).
        """
        if isinstance(ref, str) and ref.strip().lower() == OPEN_END:     # 0.15.3: the equipment it reached was deleted
            return None, None, None
        if isinstance(ref, str) and ref.startswith("BL-"):
            return None, self._id("terminal", ref), None
        if level == "PFD":
            return None, None, self.equipment_ref(ref)
        return self._id("unit", ref), None, None

    def next_seq(self, unit_id: int, class_code: str) -> int:
        """Assign the next tag number for unit+class — monotonic, never reused."""
        self.con.execute("INSERT OR IGNORE INTO tag_sequence (unit_id, class_code, next_seq) VALUES (?, ?, 1)",
                         (unit_id, class_code))
        seq = self.scalar("SELECT next_seq FROM tag_sequence WHERE unit_id = ? AND class_code = ?",
                          (unit_id, class_code))
        self.con.execute("UPDATE tag_sequence SET next_seq = ? WHERE unit_id = ? AND class_code = ?",
                         (seq + 1, unit_id, class_code))
        return seq

    def _load_parts(self, parts: list, warnings: list) -> None:
        """0.15.67: the section parts of the PFD model (the copies of the parts of the catalogs) into the tables part, part_supplier,
        part_spare. A part no object names any more and no other record uses is taken away."""
        c = self.con
        seen = set()
        for prt in parts:
            if not isinstance(prt, dict) or not prt.get("catalog") or not prt.get("code"):
                warnings.append(_("a part of the section parts without catalog or code is left out"))
                continue
            key = (str(prt["catalog"]), str(prt["code"]))
            if key in seen:
                warnings.append(_("the part {catalog}:{code} is written twice in the section parts: the first one counts").format(catalog=key[0], code=key[1]))
                continue
            seen.add(key)
            price = prt.get("price")
            try:
                price = None if price in (None, "") else float(price)
            except (TypeError, ValueError):
                price = None
            c.execute("INSERT INTO part (catalog, code, class_code, name, description, maker, model, stock_code, price, currency, price_date, hash, status, copied) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(catalog, code) DO UPDATE SET class_code = excluded.class_code, "
                      "name = excluded.name, description = excluded.description, maker = excluded.maker, model = excluded.model, "
                      "stock_code = excluded.stock_code, price = excluded.price, currency = excluded.currency, price_date = excluded.price_date, "
                      "hash = excluded.hash, status = excluded.status, copied = excluded.copied",
                      (key[0], key[1], prt.get("class"), prt.get("name"), prt.get("description"), prt.get("maker"), prt.get("model"), prt.get("stock_code"),
                       price, prt.get("currency"), prt.get("price_date"), prt.get("hash"), prt.get("status") or "active", prt.get("copied")))
            pid = self.scalar("SELECT id FROM part WHERE catalog = ? AND code = ?", key)
            c.execute("DELETE FROM part_supplier WHERE part_id = ?", (pid,))
            c.execute("DELETE FROM part_spare WHERE part_id = ?", (pid,))
            for r in prt.get("suppliers") or []:
                if r.get("supplier"):
                    c.execute("INSERT OR REPLACE INTO part_supplier (part_id, supplier, supplier_code, moq, lead_time_weeks, preferred) VALUES (?, ?, ?, ?, ?, ?)",
                              (pid, r["supplier"], r.get("supplier_code"), r.get("moq"), r.get("lead_time_weeks"), 1 if r.get("preferred") else 0))
            for r in prt.get("spares") or []:
                if r.get("spare"):
                    c.execute("INSERT OR REPLACE INTO part_spare (part_id, spare_code, qty, kind, recommended) VALUES (?, ?, ?, ?, ?)",
                              (pid, r["spare"], r.get("qty"), r.get("kind"), 1 if r.get("recommended") else 0))
        for r in self.rows("SELECT id, catalog, code FROM part"):
            if (r["catalog"], r["code"]) not in seen:
                c.execute("UPDATE sub_equipment SET part_id = NULL WHERE part_id = ?", (r["id"],))
                c.execute("DELETE FROM part_supplier WHERE part_id = ?", (r["id"],))
                c.execute("DELETE FROM part_spare WHERE part_id = ?", (r["id"],))
                c.execute("DELETE FROM part WHERE id = ?", (r["id"],))
        self._parts_missing = []

    def _part_id(self, ref) -> int | None:
        """0.15.67: the id of the part an object names ('ACME:HV-0001'); a part the section parts does not have: none, and the Check says so."""
        if not ref:
            return None
        cat, _sep, code = str(ref).partition(":")
        pid = self.scalar("SELECT id FROM part WHERE catalog = ? AND code = ?", (cat, code)) if code else None
        if pid is None:
            getattr(self, "_parts_missing", []).append(str(ref))
        return pid

    def _set_attrs(self, owner_kind: str, owner_id: int, attrs: dict) -> None:
        """attrs: {key: value | [value, uom] | [value, uom, source] | [value, uom, source, status]
                        | {design|value, target?, min?, max?, uom?, source?, status?}}   (ranged attribute)
        — REPLACES the owner's attributes (the model file is the source: an attribute absent from the file is removed).
        status: proposed (suggested, not validated) | wip (default: written by the engineer) | confirmed (final, by hand)."""
        new = {}
        for key, spec in (attrs or {}).items():
            target = vmin = vmax = None
            safety = spec.get("safety") if isinstance(spec, dict) and isinstance(spec.get("safety"), dict) else {}     # point 71
            if isinstance(spec, dict):
                value = spec.get("design", spec.get("value"))
                target, vmin, vmax = spec.get("target"), spec.get("min"), spec.get("max")
                uom, source, status = spec.get("uom"), spec.get("source"), spec.get("status")
                if value is None:
                    value = next((x for x in (target, vmax, vmin) if x is not None), None)
                if value is None:
                    raise ValueError(_("attribute {key}: a ranged attribute needs at least one of design, target, min, max").format(key=key))
            elif isinstance(spec, list):
                spec = list(spec) + [None] * (4 - len(spec))
                value, uom, source, status = spec[:4]
            else:
                value, uom, source, status = spec, None, None, None
            status = status or "wip"
            if status not in ATTR_STATUS:
                raise ValueError(_("attribute {key}: status '{status}' not in {allowed}").format(key=key, status=status, allowed=ATTR_STATUS))
            new.pop(key, None)
            new[key] = (key, str(value), uom, source or "design", status,
                        None if target is None else str(target), None if vmin is None else str(vmin), None if vmax is None else str(vmax),
                        safety.get("ref") if safety else None, safety.get("by") if safety else None, safety.get("on") if safety else None,
                        json.dumps(safety["log"], ensure_ascii=False) if safety.get("log") else None)
        cols = "key, value, uom, source, status, target, vmin, vmax, safety_ref, safety_by, safety_on, safety_log"
        have = [tuple(r) for r in self.con.execute(f"SELECT {cols} FROM attr WHERE owner_kind = ? AND owner_id = ? ORDER BY rowid", (owner_kind, owner_id))]
        if have == list(new.values()):                 # nothing changed (almost every owner, at a Load after one change): nothing written
            return
        self.con.execute("DELETE FROM attr WHERE owner_kind = ? AND owner_id = ?", (owner_kind, owner_id))
        self.con.executemany(f"INSERT INTO attr (owner_kind, owner_id, {cols}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                             [(owner_kind, owner_id, *v) for v in new.values()])

    # ----------------------------------------------------------- model load
    def _guard(self, what: str, fn, *args):
        """0.11.6: runs one record of a Load in a savepoint. An error in it (KeyError, ValueError, IntegrityError) rolls
        back that record only — the database keeps its previous version — and is reported in self._skipped; the
        rest of the file is loaded. Returns fn's result, or SKIPPED."""
        if not self.con.in_transaction:
            self.con.execute("BEGIN")
        self._sp = getattr(self, "_sp", 0) + 1
        name = f"rec{self._sp}"
        self.con.execute(f"SAVEPOINT {name}")
        try:
            r = fn(*args)
        except (KeyError, ValueError, sqlite3.IntegrityError) as e:
            self.con.execute(f"ROLLBACK TO {name}")
            self.con.execute(f"RELEASE {name}")
            msg = str(e.args[0] if e.args else e)
            self._skipped.append(msg if not what or msg.startswith(what) else f"{what}: {msg}")
            return SKIPPED
        self.con.execute(f"RELEASE {name}")
        return r

    def load_model(self, model: dict, prune: bool = False) -> dict:
        """Upsert a BFD or PFD model ('level' key, default BFD).

        prune=True treats the file as the complete source FOR ITS LEVEL ONLY.
        """
        level = model.get("level", "BFD").upper()
        if level not in LEVELS:
            raise ValueError(_("unknown level '{level}' (use BFD, PFD, BAL, CTRL or TEAM)").format(level=level))
        c, n = self.con, {"level": level, "warnings": []}
        self._skipped = []                    # 0.11.6: records not loaded (errors), reported by the CLI
        try:
            return self._load_level(model, prune, level, c, n)
        finally:
            if self._skipped:
                n["skipped"] = list(self._skipped)

    def _load_level(self, model: dict, prune: bool, level: str, c, n: dict) -> dict:
        if level == "CTRL":
            self._old_tags_seen = set()
            self._deleted_refs = set()
            self._no_instance = set()
            n.update(self._load_ctrl(model, prune))
            if self._no_instance:
                n.setdefault("warnings", []).append(_("typical(s) without an instance yet: {typicals} — their control rows stay in the file and are loaded with the first instance (add equipment rows with 'typical' and 'n')")
                                                    .format(typicals=", ".join(sorted(self._no_instance))))
            if self._deleted_refs:                  # 0.10.15: the file refers to retired objects (a fresh database would refuse the load)
                n.setdefault("warnings", []).append(_("{n} reference(s) to deleted objects ({sample}) — remove or retarget them: a database rebuilt from the files has no such objects")
                                                    .format(n=len(self._deleted_refs), sample=", ".join(sorted(self._deleted_refs)[:4])))
            if self._old_tags_seen:                 # 0.10.8: the file still carries tags from before the migration (resolved through tag_rename)
                n.setdefault("warnings", []).append(_("{n} tag(s) of the file are from before the 0.10.8 migration ({sample}) — run: openpnid renames --apply")
                                                    .format(n=len(self._old_tags_seen), sample=", ".join(sorted(self._old_tags_seen)[:4])))
            c.commit()
            return n
        if level == "TEAM":
            n.update(self._load_team(model, prune))
            c.commit()
            return n
        if level == "PIPING":                   # 0.11: after the PFD (nozzles by tag), the balance (cases, values) and the control model
            from . import piping
            n.update(piping.load_piping(self, model, prune))
            c.commit()
            return n
        if level == "BAL":
            n.update(self._load_bal(model, prune))
            c.commit()
            return n
        if model.get("operating_cases"):
            n["warnings"].append(_("'operating_cases' ignored: since 0.9 the operating cases live in the balance model (balance_model.json 'cases')"))

        def cell_rec(cell):
            c.execute("INSERT INTO cell (code, name) VALUES (?, ?) "
                      "ON CONFLICT(code) DO UPDATE SET name = excluded.name", (cell["code"], cell["name"]))
        for cell in model.get("cells", []):
            self._guard(_("cell {code}").format(code=cell.get("code")), cell_rec, cell)
        n["cells"] = len(model.get("cells", []))

        def unit_rec(u):
            cell_id = self._id("cell", u["cell"])
            c.execute("INSERT INTO unit (cell_id, code, name, description, optional, in_bfd) VALUES (?, ?, ?, ?, ?, ?) "
                      "ON CONFLICT(cell_id, code) DO UPDATE SET name = excluded.name, description = excluded.description, "
                      "optional = excluded.optional, in_bfd = excluded.in_bfd",
                      (cell_id, u["code"], u["name"], u.get("description"), u.get("optional", 0), u.get("in_bfd", 1)))
        for u in model.get("units", []):
            self._guard(_("unit {code}").format(code=f"{u.get('cell', '')}{u.get('code', '')}"), unit_rec, u)
        n["units"] = len(model.get("units", []))

        def terminal_rec(t):
            c.execute("INSERT INTO terminal (code, name, kind, direction, utility, service) VALUES (?, ?, ?, ?, ?, ?) "
                      "ON CONFLICT(code) DO UPDATE SET name = excluded.name, kind = excluded.kind, direction = excluded.direction, "
                      "utility = excluded.utility, service = excluded.service",
                      (t["code"], t["name"], t["kind"], t["direction"], (t.get("utility") or "").strip() or None, (t.get("service") or "").strip() or None))
        for t in model.get("terminals", []):
            self._guard(_("terminal {code}").format(code=t.get("code")), terminal_rec, t)
        n["terminals"] = len(model.get("terminals", []))

        if level == "PFD":
            n.update(self._load_pfd(model, n["warnings"]))

        # with --prune the file is the full PFD: streams may only reach equipment listed in it
        in_file = {int(e["id"]) for e in model.get("equipment", []) if e.get("id") is not None}

        opened = []                           # 0.15.3: ends on a deleted equipment, opened by this Load

        def open_deleted_ends(s):
            """0.15.3: an end on an equipment the database has deleted (the file still names it: deleted before 0.15.3, or by hand)
            becomes 'open' in the file — the stream stays with its number and values. A trash entry of that equipment learns it,
            so that Restore connects it again."""
            for side in ("from", "to"):
                ref = s.get(side)
                if isinstance(ref, bool) or not str(ref).strip().isdigit():
                    continue
                if self.scalar("SELECT status FROM equipment WHERE id = ?", (int(ref),)) not in (None, "active"):
                    s[side] = OPEN_END
                    opened.append(f"{s.get('number')} {side} #{ref}")
                    for t in reversed(model.get("_trash") or []):
                        if isinstance(t, dict) and t.get("section") == "equipment" and str((t.get("record") or {}).get("id")) == str(ref):
                            t.setdefault("undo", {}).setdefault("streams", []).append({"number": s.get("number"), "side": side, "ref": ref})
                            break

        def stream_rec(s):
            if level == "PFD":
                open_deleted_ends(s)
            fu, ft, fs = self.endpoint(s["from"], level)
            tu, tt, ts = self.endpoint(s["to"], level)
            if level == "PFD" and prune:
                for eid in (fs, ts):
                    if eid is not None and eid not in in_file:
                        msg = _("PFD stream {number}: equipment id {id} is not in the model file (removed?) — fix the stream or restore the equipment")
                        raise KeyError(msg.format(number=s["number"], id=eid))
            c.execute("INSERT INTO stream (level, number, name, kind, fluid, from_unit_id, from_terminal_id, "
                      "from_equipment_id, to_unit_id, to_terminal_id, to_equipment_id, optional) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                      "ON CONFLICT(level, number) DO UPDATE SET name = excluded.name, kind = excluded.kind, "
                      "fluid = excluded.fluid, from_unit_id = excluded.from_unit_id, from_terminal_id = excluded.from_terminal_id, "
                      "from_equipment_id = excluded.from_equipment_id, to_unit_id = excluded.to_unit_id, "
                      "to_terminal_id = excluded.to_terminal_id, to_equipment_id = excluded.to_equipment_id, "
                      "optional = excluded.optional",
                      (level, s["number"], s["name"], s.get("kind", "process"), s.get("fluid"),
                       fu, ft, fs, tu, tt, ts, s.get("optional", 0)))
        for s in model.get("streams", []):
            self._guard(_("{level} stream {number}").format(level=level, number=s.get("number")), stream_rec, s)
        n["streams"] = len(model.get("streams", []))
        if opened:
            n["write_back"] = True
            n["warnings"].append(_("{n} stream end(s) on deleted equipment are now open ({sample}): the streams stay — connect them again "
                                   "(PFD model › Streams) or delete them").format(n=len(opened), sample=", ".join(opened[:4]) + (" …" if len(opened) > 4 else "")))

        def node_rec(did, bfd_diagram, ref, box):
            x, y, w, h = box
            if ref.startswith("BL-"):
                otype, oid = "terminal", self._id("terminal", ref)
            elif ref.isdigit() and bfd_diagram:  # 0.10.15: a BFD has units, never equipment — '010' or '30010' (cell + unit)
                otype, oid = "unit", self._unit_ref(ref)
            elif ref.isdigit():
                otype, oid = "equipment", int(ref)
            elif TAG_RE.match(ref):
                otype, oid = "sub_equipment", self.sub_equipment_id(ref)
            else:
                otype, oid = "unit", self._id("unit", ref)
            c.execute("INSERT OR REPLACE INTO diagram_node (diagram_id, object_type, object_id, x, y, w, h) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?)", (did, otype, oid, x, y, w, h))
        before = {r[0] for r in c.execute("SELECT code FROM diagram")}
        for d in model.get("diagrams", []):
            c.execute("INSERT INTO diagram (code, type, title) VALUES (?, ?, ?) "
                      "ON CONFLICT(code) DO UPDATE SET type = excluded.type, title = excluded.title",
                      (d["code"], d["type"], d["title"]))      # 'case' (0.8 stream table) is ignored
            did = self._id("diagram", d["code"])
            bfd_diagram = str(d.get("type", "")).upper() == "BFD"
            if bfd_diagram:                       # 0.10.15: rows written by the old reading of '010' as equipment id 10
                c.execute("DELETE FROM diagram_node WHERE diagram_id = ? AND object_type = 'equipment'", (did,))
            for ref, box in d.get("nodes", {}).items():
                self._guard(_("diagram {code} node {ref}").format(code=d["code"], ref=ref), node_rec, did, bfd_diagram, ref, box)
        n["diagrams"] = len(model.get("diagrams", []))
        if isinstance(model.get("diagrams"), list):   # 0.16.62 (#51): a code no longer in the model
            listed = [d for d in model["diagrams"] if isinstance(d, dict) and d.get("code")]
            for kind in sorted({str(d.get("type", "")).upper() for d in listed} & {"BFD", "PFD"}):
                self._withdraw_diagrams([d for d in listed if str(d.get("type", "")).upper() == kind], kind, before, n)
        if prune:
            n["pruned"] = self._prune(model, level)
        if level == "PFD":                        # 0.12.5: the file records every decision of the database (tags, retired)
            self._write_identities(model, n)
        c.commit()
        return n

    load_bfd_model = load_model   # backward compatibility

    def _withdraw_diagrams(self, diagrams: list, level: str, before: set, n: dict) -> None:
        """0.16.62 (#51): the diagrams of a type that the loaded model lists, but not with that code any more, leave the
        database (with their initial layout), so that `openpnid bfd` / `pfd` do not draw them again. A model that lists
        no diagram of a type removes nothing of that type. Their drawing file stays
        in the folder and is named in the report. When only the code changed (one diagram out, one new in), the
        old drawing is copied to the new name, so that its layout is kept."""
        c = self.con
        keep = {str(d.get("code")) for d in diagrams}
        gone = [r for r in c.execute("SELECT id, code FROM diagram WHERE type = ? ORDER BY code", (level,)) if r[1] not in keep]
        if not gone:
            return
        for did, _code in gone:
            c.execute("DELETE FROM diagram_node WHERE diagram_id = ?", (did,))
            c.execute("DELETE FROM diagram WHERE id = ?", (did,))
        codes = [r[1] for r in gone]
        n["diagrams_removed"] = codes
        folder = self.root / str((self.config.get("paths") or {}).get(level.lower(), ""))
        files = [(folder / f"{code}.drawio") for code in codes]
        left = [f.relative_to(self.root).as_posix() for f in files if f.is_file()]
        new_codes = sorted(keep - before)
        if len(gone) == 1 and len(new_codes) == 1 and files[0].is_file():
            target = folder / f"{new_codes[0]}.drawio"
            if not target.exists():
                import shutil
                shutil.copy2(files[0], target)
                n["warnings"].append(_("{level} diagram {old} renamed {new} in the model: its drawing was copied to {file} (layout kept)")
                                     .format(level=level, old=codes[0], new=new_codes[0], file=target.relative_to(self.root).as_posix()))
        text = _("{level} diagram(s) no longer in the model removed from the database: {codes} — they are not drawn again")
        msg = text.format(level=level, codes=", ".join(codes))
        if left:
            msg += " " + _("(their drawing stays in the folder, delete it by hand if it is not needed: {files})").format(files=", ".join(left))
        n["warnings"].append(msg)

    def _load_pfd(self, model: dict, warnings: list | None = None) -> dict:
        """Load 'utilities', 'models', 'typicals' and 'equipment' sections.

        typicals:  [{code, name, description?, sub: [{class, role, name (with '{n}'), service?, tag_client?, model?,
                     behaviour?, optional?, components?, attrs?}], ports?: [{code, name, direction}]}]
        equipment: [{id?, unit, name, description?, optional?,
                     sub?: [{class, name, seq?, service?, tag_client?, model?: 'Maker/Model', optional?,
                             components?: [{name, kind, direction?, description?}],
                             attrs?: {key: value | [value, uom] | [value, uom, source, status]},
                             behaviour?: 'passive' | 'active' | 'probe' | 'loop' | 'calc' | ...  (default: catalog by class)}]
                     — or, for an instance of a typical: typical: CODE, n: N and NO 'sub' (the master's objects are
                     expanded here, names with {n} replaced, matched by (equipment, class, role))}]
        drives?:  'role / name / tag' of the machine a MO / VSD serves (same equipment) — 0.10.2
        LOOP objects (0.10.5): pv?: reference of the process variable, outputs?: [{tag, range_low?, range_high?,
                  action? (direct|reverse), note?}] (split range = 2+ outputs), letters?: tag letters by hand (needed when
                  the pv is a CALC: 'MOIC'), otherwise from the pv class (LT -> LIC). References: role / name / tag in the
                  same equipment, or the 15P tag of any object. One loop counter per unit.
                  CALC objects: letters? by hand (MOCALC); one counter per unit for the class CALC.
        'states' (0.7) and 'consumption' (0.8) are no longer loaded here: states belong to the CTRL model,
        consumptions to the BAL model (warning).

        Equipment without 'id' gets a new one from the DB (never reused); it is added to the
        model dict so the caller can write it back to the file.

        Tag numbers: assigned by the DB (tag_sequence) on first load; existing items are
        matched by (equipment, class, role) for instances, by (equipment group, class, name) otherwise,
        or by explicit 'seq' (rename keeping the tag). A first load of a typical over equipment that
        already had the same objects (migration) matches them by name and writes the role.
        """
        c, n = self.con, {"utilities": 0, "models": 0, "typicals": 0, "equipment": 0, "instances": 0, "sub_equipment": 0}
        warnings = warnings if warnings is not None else []
        new_tags, new_eq, loops, mounts, calcs = [], [], [], [], []
        self._touched_subs = set()

        if model.get("states"):
            warnings.append(_("'states' ignored: plant states belong to the CTRL model (ctrl_model.json)"))
        for i, u in enumerate(model.get("utilities", [])):
            c.execute("INSERT INTO utility (code, name, uom, basis, sort) VALUES (?, ?, ?, ?, ?) "
                      "ON CONFLICT(code) DO UPDATE SET name = excluded.name, uom = excluded.uom, "
                      "basis = excluded.basis, sort = excluded.sort",
                      (u["code"], u["name"], u["uom"], u.get("basis"), u.get("sort", i)))
            n["utilities"] += 1

        for m in model.get("models", []):
            c.execute("INSERT INTO equipment_model (maker, model, description) VALUES (?, ?, ?) "
                      "ON CONFLICT(maker, model) DO UPDATE SET description = excluded.description",
                      (m["maker"], m["model"], m.get("description")))
            mid = self.scalar("SELECT id FROM equipment_model WHERE maker = ? AND model = ?", (m["maker"], m["model"]))
            self._set_attrs("equipment_model", mid, m.get("attrs"))
            n["models"] += 1

        self._load_parts(model.get("parts") or [], warnings)          # 0.15.67 (point 60): the parts of the catalogs this project uses

        typicals = {}
        def typical_rec(t):
            code = t["code"]
            if not re.match(r"^[A-Z][A-Z0-9_]*$", code):
                raise ValueError(_("typical '{code}': code must be UPPERCASE letters, digits and _ (it prefixes the roles: {code}.role)").format(code=code))
            roles = set()
            renamed = {}
            for se in t.get("sub", []):                    # 0.15.10: a role written by hand is put right, in the file too
                old_role, new_role = se.get("role"), norm_role(se.get("role"), se.get("name"))
                if new_role and new_role != old_role:
                    se["role"] = new_role
                    renamed[str(old_role or "")] = new_role
                    self._roles_fixed += 1
                    warnings.append(_("typical {code}: role '{old}' written as '{new}' (lowercase, no spaces or signs) in the model file")
                                    .format(code=code, old=old_role or "", new=new_role))
            if renamed:
                _rename_role_refs(t.get("sub", []), renamed)
            for se in t.get("sub", []):
                role = se.get("role")
                if not role or not ROLE_RE.match(role):
                    raise ValueError(_("typical {code}: an object without role and name — give it a role (lowercase, no spaces, e.g. feed_pump)")
                                     .format(code=code))
                if role in roles:
                    raise ValueError(_("typical {code}: role '{role}' twice").format(code=code, role=role))
                roles.add(role)
                if "{n}" not in se.get("name", ""):
                    warnings.append(_("typical {code}: name '{name}' has no '{{n}}' — every instance will have the same object name")
                                    .format(code=code, name=se.get("name")))
                if "seq" in se or "tag" in se:
                    raise ValueError(_("typical {code}: 'seq' / 'tag' are not allowed in a master object (tags belong to the instances: 'tags' of each instance)").format(code=code))
            self._typical_same_as(code, t.get("sub", []), warnings)       # 0.15.10: two objects of one typical the same physical thing
            o = t.get("origin") or {}
            c.execute("INSERT INTO typical (code, name, description, origin_blueprint, origin_version, origin_hash, imported_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
                      "ON CONFLICT(code) DO UPDATE SET name = excluded.name, description = excluded.description, origin_blueprint = excluded.origin_blueprint, "
                      "origin_version = excluded.origin_version, origin_hash = excluded.origin_hash, imported_at = excluded.imported_at",
                      (code, t["name"], t.get("description"), o.get("blueprint"), o.get("version"), o.get("hash"), o.get("imported_at")))
            c.execute("DELETE FROM typical_object WHERE typical_code = ?", (code,))
            t = dict(t, sub=[self._legacy_loop(se, warnings) for se in t.get("sub", [])])
            for i, se in enumerate(t.get("sub", [])):
                c.execute("INSERT INTO typical_object (typical_code, role, class_code, name, behaviour, sort) VALUES (?, ?, ?, ?, ?, ?)",
                          (code, se["role"], se["class"], se["name"], se.get("behaviour"), i))
            c.execute("DELETE FROM typical_port WHERE typical_code = ?", (code,))
            for i, pt in enumerate(check_ports(code, t.get("ports", []))):          # 0.15.38: clear errors before the database
                size = pt.get("size")
                c.execute("INSERT INTO typical_port (typical_code, code, name, direction, kind, service, size, description, sort, uom, rule) "
                          "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                          (code, pt["code"], pt.get("name") or pt["code"], pt["direction"], pt.get("kind") or "process",
                           pt.get("service") or None, float(size) if size not in (None, "") else None, pt.get("description") or None,
                           pt.get("sort", i), pt.get("uom") or None, json.dumps(pt["rule"], sort_keys=True) if pt.get("rule") else None))
            ren = t.get("renamed_ports") if isinstance(t.get("renamed_ports"), dict) else {}      # 0.15.38: for the drawing
            ren = {str(k): str(v) for k, v in ren.items() if re.match(r"^\w+$", str(k)) and PORT_CODE_RE.match(str(v))}
            if ren:
                c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"port_renamed:{code}", json.dumps(ren, sort_keys=True)))
            else:
                c.execute("DELETE FROM meta WHERE key = ?", (f"port_renamed:{code}",))
            typicals[code] = t
            n["typicals"] += 1
        self._failed_typicals = set()
        self._roles_fixed = 0
        self._roles_fixed += self._norm_component_roles(model, warnings)      # 0.15.12
        self._warn_component_roles(model, warnings)                          # 0.15.41
        for t in model.get("typicals", []):
            if self._guard(_("typical {code}").format(code=t.get("code")), typical_rec, t) is SKIPPED:
                self._failed_typicals.add(t.get("code"))

        self._prepare_identities(model, warnings, typicals)   # 0.12.5: retired objects, equipment ids, counters and tags of the file
        seen_instances = {}
        self._units_fixed = 0
        self._kept_subs = set()                              # 0.11.6: items of skipped records — kept as the database had them
        copies = []                                          # 0.11.5: (sid, file record) of the items with same_as
        for e in model.get("equipment", []):
            had_id = e.get("id") is not None
            ctx = {"new_tags": [], "new_eq": [], "loops": [], "calcs": [], "copies": [], "retired": [], "subs": 0, "instance": 0, "mounts": []}
            r = self._guard(_("equipment '{name}'").format(name=e.get("name", "?")), self._load_one_equipment, e, typicals, seen_instances, warnings, ctx, n)
            if r is SKIPPED:                                  # 0.11.6: the equipment keeps what the database had; nothing of it is retired
                if not had_id:
                    e.pop("id", None)
                elif str(e.get("id", "")).isdigit():
                    for x in self.rows("SELECT id FROM sub_equipment WHERE equipment_id = ? AND status = 'active'", (int(e["id"]),)):
                        self._touched_subs.add(x["id"])
                        self._kept_subs.add(x["id"])
                continue
            new_tags += ctx["new_tags"]
            new_eq += ctx["new_eq"]
            loops += ctx["loops"]
            calcs += ctx["calcs"]
            copies += ctx["copies"]
            mounts += ctx["mounts"]
            n["equipment"] += 1
            n["instances"] += ctx["instance"]
            n["sub_equipment"] += ctx["subs"]
            if ctx["retired"]:
                n.setdefault("retired", []).extend(ctx["retired"])
        n["same_as"] = self._load_same_as(copies)   # 0.11.5: after every object — the master may come later in the file
        if any(rec.get("_root_rewritten") for _sid, rec in copies):
            n["write_back"] = True
            for _sid, rec in copies:
                rec.pop("_root_rewritten", None)
        n["loops"] = self._load_loops(loops)        # after every object: PV and outputs may be in other equipment
        n["calcs"] = self._load_calcs(calcs)        # 0.15.26: the inputs may be in other equipment too
        n["mounted"] = self._load_mounts(mounts)    # 0.13.0: after every object and its components — the host may be anywhere
        self.apply_port_rules()                     # 0.15.78 (point 65): the rules of the ports follow the instances
        for ref in sorted(set(getattr(self, "_parts_missing", []))):       # 0.15.67: an object that names a part the section parts has not
            warnings.append("warn: " + _("the part {ref} named by an object is not in the section parts of the PFD model: the object is "
                                         "loaded without it (link it again from the catalog)").format(ref=ref))
        if new_tags:
            n["new_tags"] = [t for t in (self.tag(sid) for sid in new_tags) if t]
        if new_eq:
            n["new_equipment"] = new_eq
        if self._units_fixed:
            n["write_back"] = True
            n["units_rewritten"] = self._units_fixed
        if self._roles_fixed:                                # 0.15.10
            n["write_back"] = True
        return n

    # 0.15.27 (review): roles that the catalog renamed for a class — the Load renames them on the objects that exist
    # (same nozzle names, lines and places on the symbol) and says so; a mounted_on that names the old role follows
    ROLE_RENAMES = {
        "EV": {"steam_in": "heating_in", "condensate_out": "heating_out"},
        "EW": {"steam_in": "heating_in", "condensate_out": "heating_out"},
        "DY": {"steam_in": "heating_in", "condensate_out": "heating_out", "air_in": "gas_in", "air_out": "gas_out"},
        "TEE": {"run_a": "port_1", "run_b": "port_2", "branch": "port_3"},
        "STR": {"bypass": "bypass_in"},
    }

    def _warn_component_roles(self, model: dict, warnings: list) -> None:
        """0.15.41: a role of a component that is not a role of its class in the catalog — loaded as it is (the project goes on
        loading), said with the role it probably means; Check reports it as an error until it is chosen from the list."""
        owners = [o for o in list(model.get("equipment", []) or []) + list(model.get("typicals", []) or []) if isinstance(o, dict)]
        for owner in owners:
            for s in owner.get("sub", []) or []:
                if not isinstance(s, dict):
                    continue
                for comp in s.get("components", []) or []:
                    role = str(comp.get("role") or "").strip() if isinstance(comp, dict) else ""
                    problem = role_problem(self.ccat or {}, str(s.get("class") or ""), role) if role else None
                    if problem:
                        who = s.get("tag") or (f"{owner.get('code')}.{s.get('role')}" if owner.get("code") else s.get("name")) or "?"
                        warnings.append(_("{item}: component {name}: {problem}").format(item=who, name=comp.get("name"), problem=problem))

    @staticmethod
    def _norm_component_roles(model: dict, warnings: list) -> int:
        """0.15.12: the roles of the components (nozzles…) of every item and of every object of a typical written as they must be
        (lowercase, no spaces or signs: 'SIght_glass' -> 'sight_glass'); a mounted_on that names the old role follows."""
        fixed, renamed, renamed_on = 0, {}, {}
        owners = [o for o in list(model.get("equipment", []) or []) + list(model.get("typicals", []) or []) if isinstance(o, dict)]
        for owner in owners:
            for s in owner.get("sub", []) or []:
                if not isinstance(s, dict):
                    continue
                for comp in s.get("components", []) or []:
                    old = str(comp.get("role") or "").strip() if isinstance(comp, dict) else ""
                    if not old:
                        continue
                    new = norm_role(old)
                    cls_new = ProjectDB.ROLE_RENAMES.get(str(s.get("class") or ""), {}).get(new)
                    if cls_new:                                    # 0.15.27: a role the catalog renamed for the class
                        warnings.append("warn: " + _("{item}: component {name}: role '{old}' is now '{new}' (component catalog) — renamed in the model file")
                                        .format(item=s.get("tag") or s.get("role") or s.get("name") or "?", name=comp.get("name"), old=old, new=cls_new))
                        comp["role"] = cls_new
                        for key in filter(None, (s.get("tag"), s.get("role"), s.get("name"))):
                            renamed_on[(str(key), old)] = cls_new
                        fixed += 1
                        continue
                    if new != comp["role"]:
                        warnings.append("warn: " + _("{item}: component {name}: role '{old}' written as '{new}' (lowercase, no spaces or signs) in the model file")
                                        .format(item=s.get("tag") or s.get("role") or s.get("name") or "?", name=comp.get("name"), old=old, new=new))
                        comp["role"] = new
                        renamed[old] = new
                        fixed += 1
        if renamed or renamed_on:
            for owner in owners:
                for s in owner.get("sub", []) or []:
                    ref = str(s.get("mounted_on") or "") if isinstance(s, dict) else ""
                    host, sep, noz = ref.rpartition(":")
                    if sep and (host, noz) in renamed_on:
                        s["mounted_on"] = f"{host}:{renamed_on[(host, noz)]}"
                    elif sep and noz in renamed:
                        s["mounted_on"] = f"{host}:{renamed[noz]}"
        return fixed

    def _load_one_equipment(self, e: dict, typicals: dict, seen_instances: dict, warnings: list, ctx: dict, n: dict) -> None:
        """One equipment of the PFD model with its tagged items (0.11.6: run in a savepoint — an error skips this equipment
        only; an error of one item skips that item only)."""
        c = self.con
        unit_id = self._unit_ref(str(e["unit"]))            # 0.11.3: '30010' (cell + unit); an old '010' is accepted when unambiguous
        full = self.scalar("SELECT c.code || u.code FROM unit u JOIN cell c ON c.id = u.cell_id WHERE u.id = ?", (unit_id,))
        if str(e["unit"]) != full:
            e["unit"] = full                                # written back into the file by the load
            self._units_fixed += 1
        typical = e.get("typical")
        inst_n = e.get("n")
        if typical:
            if typical in self._failed_typicals:
                raise ValueError(_("equipment '{name}': typical {typical} has errors (above) — the instance keeps what the database had").format(name=e["name"], typical=typical))
            if typical not in typicals:
                raise KeyError(_("equipment '{name}': typical '{typical}' not in the model's 'typicals'").format(name=e["name"], typical=typical))
            if e.get("sub"):
                raise ValueError(_("equipment '{name}' is an instance of {typical} and must not have its own 'sub' — edit the typical")
                                 .format(name=e["name"], typical=typical))
            if inst_n is None:
                raise ValueError(_("equipment '{name}' (typical {typical}) needs 'n' (instance number)").format(name=e["name"], typical=typical))
            inst_n = int(inst_n)
            if (typical, inst_n) in seen_instances:
                warnings.append(_("typical {typical}: instance n = {n} used by '{first}' and '{second}'")
                                .format(typical=typical, n=inst_n, first=seen_instances[(typical, inst_n)], second=e["name"]))
            seen_instances[(typical, inst_n)] = e["name"]
            subs = []
            for se in typicals[typical].get("sub", []):
                x = json.loads(json.dumps(se))
                x.pop("scope", None)          # 0.16.55 (issue #31): an object of an instance takes the scope of its instance
                x["name"] = x["name"].replace("{n}", str(inst_n))
                subs.append(x)
            ctx["instance"] = 1
            self._inst_roles[id(e)] = {x.get("role") for x in subs if x.get("role")}
        else:
            subs = [self._legacy_loop(se, warnings) for se in e.get("sub", [])]
            if e.get("consumption"):
                warnings.append(_("equipment '{name}': 'consumption' ignored — utility consumptions belong to the balance model (balance_model.json)")
                                .format(name=e["name"]))
        escope = scope_of(e.get("scope"), e["name"], warnings)       # 0.16.55 (issue #31): 'existing' or nothing (new)
        escope = escope if escope == "existing" else None
        if e.get("id") is not None:          # known equipment: update in place (rename/move allowed)
            eid = int(e["id"])
            if self.scalar("SELECT id FROM equipment WHERE id = ?", (eid,)) is None:
                c.execute("INSERT INTO equipment (id, unit_id, name, description, optional, typical_code, n) VALUES (?, ?, ?, ?, ?, ?, ?)",
                          (eid, unit_id, e["name"], e.get("description"), e.get("optional", 0), typical, inst_n))
            else:
                c.execute("UPDATE equipment SET unit_id = ?, name = ?, description = ?, optional = ?, typical_code = ?, n = ?, "
                          "status = 'active' WHERE id = ?",
                          (unit_id, e["name"], e.get("description"), e.get("optional", 0), typical, inst_n, eid))
        else:                                 # new equipment: the DB assigns the id, written back to the file
            c.execute("INSERT INTO equipment (unit_id, name, description, optional, typical_code, n) VALUES (?, ?, ?, ?, ?, ?)",
                      (unit_id, e["name"], e.get("description"), e.get("optional", 0), typical, inst_n))
            eid = self.scalar("SELECT last_insert_rowid()")
            e["id"] = eid
            ctx["new_eq"].append(f"{eid} {e['name']}")
        c.execute("UPDATE equipment SET scope = ? WHERE id = ?", (escope, eid))

        mine, done = set(), []                # done: (model record, sid) of the items loaded
        for i, se in enumerate(subs):
            label = _("{equipment} › {item}").format(equipment=e["name"], item=se.get("name", "?"))
            if se.get("same_as") and typical:         # 0.15.10: an object of a typical the same as another: no data of its own
                se = {k: v for k, v in se.items() if k not in COPY_FROM_MASTER}
            if se.get("same_as") and not typical:     # 0.11.5: strict copy — its data come from the master
                own = [k for k in COPY_FROM_MASTER if k in e["sub"][i]]
                if own:
                    warnings.append(_("{name}: same as {master} — its own {keys} removed from the model file (the data come from the master)")
                                    .format(name=se.get("name"), master=se["same_as"], keys=", ".join(own)))
                    for k in own:
                        e["sub"][i].pop(k)
                    n["write_back"] = True
                se = {k: v for k, v in se.items() if k not in COPY_FROM_MASTER}
            ftag = (e.get("tags") or {}).get(se.get("role")) if typical else e["sub"][i].get("tag")      # 0.12.5: the tag written in the file
            r = self._guard(label, self._upsert_sub, eid, unit_id, se, se.get("role") if typical else None, bool(se.get("same_as")), ftag)
            if r is SKIPPED:                  # 0.11.6: the item keeps what the database had (not retired)
                for x in self.rows("SELECT id FROM sub_equipment WHERE equipment_id = ? AND status = 'active' AND (name = ? OR (role IS NOT NULL AND role = ?))",
                                   (eid, se.get("name"), se.get("role"))):
                    self._touched_subs.add(x["id"])
                    self._kept_subs.add(x["id"])
                    mine.add(x["id"])
                continue
            sid, is_new = r
            self._tag_refs.append((e, se.get("role"), sid) if typical else (e["sub"][i], None, sid))
            if se.get("same_as") and not typical:
                ctx["copies"].append((sid, e["sub"][i]))
            elif se.get("same_as") and typical:      # 0.15.10: resolved after the load, in this instance (role of the master)
                ctx["copies"].append((sid, {"same_as": se["same_as"], "_master_role": se["same_as"]}))
            if is_new:
                ctx["new_tags"].append(sid)          # tags read at the end: a LOOP gets its letters from its PV
            self._touched_subs.add(sid)
            mine.add(sid)
            done.append((se, sid))
            ctx["subs"] += 1
        # drive train: 'drives' = role / name / tag of an object of the SAME equipment.
        # 0.10.15: targets resolved first, then cleared and set — a motor replaced (old one removed from the file,
        # new one added) or two drivers swapped in the same load no longer hit the UNIQUE index on drives_id.
        # 0.11.6: a 'drives' that does not resolve is skipped (the item keeps the driven machine it had).
        targets, by_target = {}, {}
        for se, sid in done:
            t = None
            if se.get("drives"):
                t = self._guard(_("{equipment} › {item}").format(equipment=e["name"], item=se.get("name")), self._drives_target, eid, se, sid)
                if t is SKIPPED:
                    t = self.scalar("SELECT drives_id FROM sub_equipment WHERE id = ?", (sid,))
            if t is not None and t in by_target:
                self._skipped.append(_("{first} and {second} both drive {target} — a machine has one driver (a VSD drives the motor, not the machine)")
                                     .format(first=by_target[t], second=se.get("name"), target=self.tag(t)))
                t = None
            if t is not None:
                by_target[t] = se.get("name")
            targets[sid] = t
        sids = [sid for _se, sid in done]
        if sids:
            marks = ",".join("?" * len(sids))
            c.execute(f"UPDATE sub_equipment SET drives_id = NULL WHERE id IN ({marks})", sids)
            if by_target:                         # stale drivers (removed from the file, still active until --prune)
                tmarks = ",".join("?" * len(by_target))
                c.execute(f"UPDATE sub_equipment SET drives_id = NULL WHERE drives_id IN ({tmarks}) AND id NOT IN ({marks})",
                          list(by_target) + sids)
        for se, sid in done:
            ctx["mounts"].append((eid, e["name"], se, sid, typical))           # 0.13.0: resolved after every equipment (_load_mounts)
            if targets[sid] is not None:
                c.execute("UPDATE sub_equipment SET drives_id = ? WHERE id = ?", (targets[sid], sid))
            if se["class"] == "LOOP":
                ctx["loops"].append((eid, unit_id, se, sid, typical))
            elif se["class"] == "CALC":                # calculated variable: letters by hand (MOCALC = moisture), default CALC
                letters = str(se.get("letters") or "").strip().upper() or None
                if letters and not re.fullmatch(r"[A-Z]{2,6}", letters):
                    self._skipped.append(_("{name}: letters '{letters}' must be 2 to 6 capital letters (e.g. MOCALC)").format(name=se["name"], letters=letters))
                    continue
                c.execute("UPDATE sub_equipment SET tag_letters = ? WHERE id = ?", (letters, sid))
                ctx["calcs"].append((eid, unit_id, se, sid, typical))              # 0.15.26: output, inputs, formula
        if typical:   # the master is the whole content of an instance: objects no longer in it are retired (prune or not)
            for r in self.rows("SELECT id FROM sub_equipment WHERE equipment_id = ? AND status = 'active'", (eid,)):
                if r["id"] not in mine:
                    c.execute("UPDATE sub_equipment SET status = 'deleted' WHERE id = ?", (r["id"],))
                    c.execute("DELETE FROM diagram_node WHERE object_type = 'sub_equipment' AND object_id = ?", (r["id"],))
                    ctx["retired"].append(self.tag(r["id"]))

    def _typical_same_as(self, code: str, subs: list, warnings: list) -> None:
        """0.15.10: 'same_as' between the objects of one typical — the role of the master, same class; the copy has no data of its
        own (they are taken out of the file); a copy of a copy points to the real master; no circle. Control rows stay its own."""
        by_role = {se.get("role"): se for se in subs}
        for se in subs:
            ref = str(se.get("same_as") or "").strip()
            if not ref:
                se.pop("same_as", None)
                continue
            seen = [se.get("role")]
            while True:
                master = by_role.get(ref)
                if master is None:
                    raise ValueError(_("typical {code}: object '{role}' same_as '{ref}' — no object with that role in the typical")
                                     .format(code=code, role=se.get("role"), ref=ref))
                if ref in seen:
                    raise ValueError(_("typical {code}: same_as of '{role}' goes round in a circle — one of them must be the master (no same_as)")
                                     .format(code=code, role=se.get("role")))
                if not str(master.get("same_as") or "").strip():
                    break
                seen.append(ref)
                ref = str(master["same_as"]).strip()
            if master.get("class") != se.get("class"):
                raise ValueError(_("typical {code}: '{role}' same_as '{ref}' is a {mcls}, this object is a {cls} — same class only")
                                 .format(code=code, role=se.get("role"), ref=ref, mcls=master.get("class"), cls=se.get("class")))
            if ref != se["same_as"]:
                se["same_as"] = ref                          # copy of a copy: points to the real master
                self._roles_fixed += 1
            own = [k for k in COPY_FROM_MASTER if k in se]
            if own:
                warnings.append(_("typical {code}: '{role}' same as '{ref}' — its own {keys} removed from the model file (the data come from the master)")
                                .format(code=code, role=se.get("role"), ref=ref, keys=", ".join(own)))
                for k in own:
                    se.pop(k)
                self._roles_fixed += 1

    def _load_same_as(self, copies: list) -> int:
        """0.11.5: items with 'same_as' (tag of the master). A copy of a copy points to the real master (the file is
        rewritten); the master must be in the model (a master removed from the file stops the Load: promote a copy first);
        same class only. The copy takes behaviour, model, attributes and components of the master; its tag, name, service,
        drives, pv / outputs and position stay its own. same_as_ctrl 'linked': the control Load gives it the master's
        setpoints, alarms and thresholds."""
        c = self.con
        by_sid = {sid: rec for sid, rec in copies}
        for sid in self._touched_subs - getattr(self, "_kept_subs", set()):
            if sid not in by_sid:
                c.execute("UPDATE sub_equipment SET same_as_id = NULL, same_as_ctrl = 0 WHERE id = ? AND same_as_id IS NOT NULL", (sid,))
        def one(sid, rec):
            me, ref, seen = self.tag(sid), str(rec["same_as"]).strip(), [sid]
            while rec.get("_master_role"):               # 0.15.10: a copy in an instance of a typical: the master of the same instance
                msid = self.scalar("SELECT m.id FROM sub_equipment m JOIN sub_equipment k ON k.equipment_id = m.equipment_id "
                                   "WHERE k.id = ? AND m.role = ? AND m.status = 'active'", (sid, rec["_master_role"]))
                if msid is None:
                    raise KeyError(_("{tag}: same_as '{role}' — no such object in its instance").format(tag=me, role=rec["_master_role"]))
                break
            while not rec.get("_master_role"):
                try:
                    msid = self.sub_equipment_id(ref)
                except KeyError:
                    # 0.11.9: the NAME of an object of the same equipment (a duplicated equipment: its copies point to its own master)
                    same_eq = self.rows("SELECT m.id FROM sub_equipment m JOIN sub_equipment k ON k.equipment_id = m.equipment_id "
                                        "WHERE k.id = ? AND m.name = ? AND m.status = 'active' AND m.id != ?", (sid, ref, sid))
                    if len(same_eq) != 1:
                        raise KeyError(_("{tag}: same_as '{ref}' — no such tag (the master must be loaded: Load the PFD model once without same_as)")
                                       .format(tag=me, ref=ref)) from None
                    msid = same_eq[0]["id"]
                if msid == sid:
                    raise ValueError(_("{tag}: same_as points to itself").format(tag=me))
                if msid in seen:
                    raise ValueError(_("{tag}: same_as '{ref}' goes round in a circle — one of them must be the master (no same_as)").format(tag=me, ref=rec["same_as"]))
                if msid not in self._touched_subs or self.scalar("SELECT status FROM sub_equipment WHERE id = ?", (msid,)) != "active":
                    others = sorted(self.tag(s_) for s_, r_ in copies if str(r_["same_as"]).strip() == ref)
                    raise ValueError(_("{master}, the master of {copies}, is no longer in the model — promote one of the copies to master "
                                       "(button on its form) or restore it").format(master=ref, copies=", ".join(others)))
                if msid not in by_sid:
                    break
                seen.append(msid)
                ref = str(by_sid[msid]["same_as"]).strip()
            mcls, cls = (self.scalar("SELECT class_code FROM sub_equipment WHERE id = ?", (x,)) for x in (msid, sid))
            if mcls != cls:
                raise ValueError(_("{tag}: same_as {master} is a {mcls}, this item is a {cls} — same class only").format(tag=me, master=self.tag(msid), mcls=mcls, cls=cls))
            if not rec.get("_master_role") and self.tag(msid) != str(rec["same_as"]).strip():
                rec["same_as"] = self.tag(msid)                 # copy of a copy: points to the real master
                rec["_root_rewritten"] = True
            linked = 1 if rec.get("same_as_ctrl") == "linked" else 0
            c.execute("UPDATE sub_equipment SET same_as_id = ?, same_as_ctrl = ?, behaviour = (SELECT behaviour FROM sub_equipment WHERE id = ?), "
                      "model_id = (SELECT model_id FROM sub_equipment WHERE id = ?) WHERE id = ?", (msid, linked, msid, msid, sid))
            self._copy_owner_attrs("sub_equipment", msid, sid)
            mine = {r["name"]: r["id"] for r in self.rows("SELECT id, name FROM component WHERE sub_equipment_id = ?", (sid,))}
            for comp in self.rows("SELECT * FROM component WHERE sub_equipment_id = ?", (msid,)):
                c.execute("INSERT INTO component (sub_equipment_id, name, kind, direction, description, role, rank) VALUES (?, ?, ?, ?, ?, ?, ?) "
                          "ON CONFLICT(sub_equipment_id, name) DO UPDATE SET kind = excluded.kind, direction = excluded.direction, "
                          "description = excluded.description, role = excluded.role, rank = excluded.rank",
                          (sid, comp["name"], comp["kind"], comp["direction"], comp["description"], comp["role"], comp["rank"]))
                cid = self.scalar("SELECT id FROM component WHERE sub_equipment_id = ? AND name = ?", (sid, comp["name"]))
                self._copy_owner_attrs("component", comp["id"], cid)
                mine.pop(comp["name"], None)
            for cid in mine.values():
                c.execute("DELETE FROM attr WHERE owner_kind = 'component' AND owner_id = ?", (cid,))
                c.execute("DELETE FROM component WHERE id = ?", (cid,))
        ok = 0
        for sid, rec in copies:
            if self._guard("", one, sid, rec) is not SKIPPED:
                ok += 1
        return ok

    def item_model_data(self, sid: int) -> dict:
        """0.11.5: behaviour, attributes and components of a tagged item as the database holds them (last Load), in the
        model file format — the data a same_as copy gets when it is detached, promoted or typicalized."""
        def num(txt):
            if txt is None:
                return None
            try:
                return int(txt) if str(txt).lstrip("-").isdigit() else float(txt)
            except ValueError:
                return txt

        def attrs(kind, oid):
            out = {}
            for a in self.rows("SELECT * FROM attr WHERE owner_kind = ? AND owner_id = ? ORDER BY key", (kind, oid)):
                safety = safety_of_row(a)                          # point 71: a safety requirement travels with its value
                if any(a[k] is not None for k in ("target", "vmin", "vmax")) or safety:
                    out[a["key"]] = {k: v for k, v in (("design", num(a["value"])), ("target", num(a["target"])), ("min", num(a["vmin"])),
                                                       ("max", num(a["vmax"])), ("uom", a["uom"]), ("source", a["source"]), ("status", a["status"]),
                                                       ("safety", safety))
                                     if v is not None}
                else:
                    out[a["key"]] = [num(a["value"]), a["uom"], a["source"], a["status"]]
            return out
        data = {"behaviour": self.scalar("SELECT behaviour FROM sub_equipment WHERE id = ?", (sid,))}
        model = self.scalar("SELECT m.maker || '/' || m.model FROM sub_equipment se JOIN equipment_model m ON m.id = se.model_id WHERE se.id = ?", (sid,))
        if model:
            data["model"] = model
        a = attrs("sub_equipment", sid)
        if a:
            data["attrs"] = a
        comps = []
        for c in self.rows("SELECT * FROM component WHERE sub_equipment_id = ? ORDER BY id", (sid,)):
            comp = {k: c[k] for k in ("name", "kind", "direction", "description", "role") if c[k] is not None}
            ca = attrs("component", c["id"])
            if ca:
                comp["attrs"] = ca
            comps.append(comp)
        if comps:
            data["components"] = comps
        return data

    def _copy_owner_attrs(self, kind: str, src: int, dst: int) -> None:
        self.con.execute("DELETE FROM attr WHERE owner_kind = ? AND owner_id = ?", (kind, dst))
        self.con.execute("INSERT INTO attr (owner_kind, owner_id, key, value, uom, source, status, target, vmin, vmax, safety_ref, safety_by, safety_on, safety_log) "
                         "SELECT owner_kind, ?, key, value, uom, source, status, target, vmin, vmax, safety_ref, safety_by, safety_on, safety_log "
                         "FROM attr WHERE owner_kind = ? AND owner_id = ?", (dst, kind, src))

    # ------------------------------------------------------------ identities in the file (0.12.5)
    def _unit_of_tag(self, cell: str, unit: str) -> int | None:
        return self.scalar("SELECT u.id FROM unit u JOIN cell c ON c.id = u.cell_id WHERE c.code = ? AND u.code = ?", (cell, unit))

    def _match_file_tag(self, eid: int, unit_id: int, se: dict, role: str | None, ftag: str):
        """The tag written in the model file for this item -> (sid or None, seq, unit id, letters). None/None when the tag is not
        usable as the identity (a class changed: the item becomes a new object — decision D3, with a warning). Errors (the
        item is skipped): wrong format, the same tag twice in the file, a tag of the 0.10.8 migration, a retired tag of another
        object, a tag changed by hand on an object the database knows under another tag (decision D2: tags change only on request)."""
        cls = se["class"]
        m = TAG_RE.match(ftag)
        if not m:
            raise ValueError(_("{name}: tag '{tag}' is not a 15P tag (cell + unit + letters + number, e.g. 30010PU001)").format(name=se["name"], tag=ftag))
        if ftag in self._dup_tags:                 # the same tag on two records (a record copied in the JSON): the object the database knows
            known = self.scalar("SELECT name FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id WHERE t.tag15p = ?", (ftag,))
            if (known is not None and known != se["name"]) or (known is None and ftag in self._dup_claimed):    # under that name keeps it
                raise ValueError(_("{name}: tag {tag} twice in the file — remove 'tag' from the copy to get a new one").format(name=se["name"], tag=ftag))
            self._dup_claimed.add(ftag)
        if self.scalar("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'tag_rename'") and \
                self.scalar("SELECT 1 FROM tag_rename WHERE old_tag = ? AND old_tag <> new_tag", (ftag,)):
            raise ValueError(_("{name}: tag {tag} is from before a migration — run: openpnid renames --apply").format(name=se["name"], tag=ftag))
        letters = m[3]
        codes = set(self.catalog.get("codes", {})) | set(self.catalog.get("instrument_codes", {}))
        if (cls not in ("LOOP", "CALC") and letters != cls) or (cls in ("LOOP", "CALC") and letters in codes - {cls}):
            self._identity_warn.append(_("{name}: the class is now {cls} but the tag in the file is {tag} — a new object with a new tag; {tag} is retired at the Load with prune")
                                       .format(name=se["name"], cls=cls, tag=ftag))
            return None, None, unit_id, None
        tunit = self._unit_of_tag(m[1], m[2])
        if tunit is None:
            raise KeyError(_("{name}: tag {tag} — unit {cell}{unit} does not exist").format(name=se["name"], tag=ftag, cell=m[1], unit=m[2]))
        if unit_id is not None and tunit != unit_id:   # 0.15.119: the tag carries the unit — moved to another unit = a new object
            now = self.scalar("SELECT c.code || u.code FROM unit u JOIN cell c ON c.id = u.cell_id WHERE u.id = ?", (unit_id,)) or "?"
            self._identity_warn.append(_("{name}: now in unit {unit} but the tag in the file is {tag} — a new object with a new tag of unit {unit}; "
                                         "{tag} is retired at the Load with prune (write the new tag where the other files name {tag})")
                                       .format(name=se["name"], unit=now, tag=ftag))
            return None, None, unit_id, None
        seq = int(m[4])
        row = self.rows("SELECT id, status, name, equipment_id FROM sub_equipment WHERE unit_id = ? AND class_code = ? AND seq = ?", (tunit, cls, seq))
        if row:
            r = row[0]
            if r["id"] in self._claimed:
                raise ValueError(_("{name}: tag {tag} is already taken by another record of the file").format(name=se["name"], tag=ftag))
            if r["status"] == "deleted" and r["name"] != se["name"]:
                raise ValueError(_("{name}: tag {tag} was retired ({old}) and is never given to another object — remove 'tag' to get a new one")
                                 .format(name=se["name"], tag=ftag, old=r["name"]))
            other = self._file_name_tag.get((eid, r["name"])) if r["name"] != se["name"] and r["equipment_id"] == eid else None
            if other and other != ftag:            # the tags of two items exchanged by hand
                raise ValueError(_("{name}: tag {tag} belongs to '{other}' in the database, and '{other}' has {otag} in the file — tags are not exchanged by hand: put them back")
                                 .format(name=se["name"], tag=ftag, other=r["name"], otag=other))
            self._claimed.add(r["id"])
            return r["id"], seq, tunit, letters
        # not in the database: a database built from the files (another computer) — or a tag changed by hand
        if role:
            known = self.rows("SELECT id FROM sub_equipment WHERE equipment_id = ? AND role = ? AND class_code = ? AND status = 'active'", (eid, role, cls))
        else:
            known = self.rows("SELECT id FROM sub_equipment WHERE equipment_id = ? AND class_code = ? AND name = ? AND status = 'active'", (eid, cls, se["name"]))
        known = [k for k in known if self.tag(k["id"]) not in self._file_tags]
        if known:
            raise ValueError(_("{name}: tag {tag} in the file, {db} in the database — a tag is not changed by hand in the model file: put back {db}")
                             .format(name=se["name"], tag=ftag, db=self.tag(known[0]["id"])))
        self.con.execute("INSERT OR IGNORE INTO tag_sequence (unit_id, class_code) VALUES (?, ?)", (tunit, cls))
        self.con.execute("UPDATE tag_sequence SET next_seq = MAX(next_seq, ?) WHERE unit_id = ? AND class_code = ?", (seq + 1, tunit, cls))
        return None, seq, tunit, letters

    def _prepare_identities(self, model: dict, warnings: list, typicals: dict | None = None) -> None:
        """Before the equipment of the PFD model: (1) tags written twice in the file; (2) on a database that does not know them
        yet (another computer, a rebuilt database) the equipment ids of the file and the retired objects ('retired') are put in
        first, so that ids, tag counters and the return of a retired object by its name work as on the computer that made them."""
        c = self.con
        self._tag_refs, self._identity_warn, self._inst_roles = [], [], {}
        seen, self._dup_tags, self._dup_claimed = set(), set(), set()
        self._claimed = set()                     # sub_equipment ids taken by a tag of the file in this load
        self._file_tags = set()                   # every tag written in the file: name / role matching never takes their objects
        for e in model.get("equipment", []):
            tags = list((e.get("tags") or {}).values()) if e.get("typical") else [se.get("tag") for se in e.get("sub", []) or []]
            for t in tags:
                if t:
                    (self._dup_tags if t in seen else seen).add(t)
        self._file_tags = seen | self._dup_tags
        self._file_name_tag = {(int(e["id"]), se.get("name")): se.get("tag") for e in model.get("equipment", [])
                               if str(e.get("id", "")).isdigit() and not e.get("typical") for se in e.get("sub", []) or [] if se.get("tag")}
        reserve = []                                   # (tag, class) of every tag of the file
        for e in model.get("equipment", []):
            if e.get("typical"):
                roles = {x.get("role"): x.get("class") for x in ((typicals or {}).get(e["typical"]) or {}).get("sub", [])}
                reserve += [(t, roles.get(r)) for r, t in (e.get("tags") or {}).items() if t]
            else:
                reserve += [(se.get("tag"), se.get("class")) for se in e.get("sub", []) or [] if se.get("tag")]
        reserve += [(r.get("tag"), r.get("class")) for r in (model.get("retired") or {}).get("items", []) or [] if r.get("tag")]
        bumps = []
        for t, cls in reserve:
            m = TAG_RE.match(str(t))
            if not m or not cls:
                continue
            if cls not in ("LOOP", "CALC") and m[3] != cls:
                cls = m[3]                             # a class changed (decision D3): the number belongs to the old class
            bumps.append((m[1], m[2], cls, int(m[4]) + 1))
        for key, nxt in (model.get("tag_counters") or {}).items():      # numbers used on another computer by objects not in the file
            mk = re.fullmatch(r"(\d{2})(\d{3})([A-Z]+)", str(key))
            if mk and str(nxt).isdigit():
                bumps.append((mk[1], mk[2], mk[3], int(nxt)))
        for cell, unit, cls, nxt in bumps:             # 0.12.5: no new tag can take a number the file already uses
            uid = self._unit_of_tag(cell, unit)
            if uid is None:
                continue
            c.execute("INSERT OR IGNORE INTO tag_sequence (unit_id, class_code) VALUES (?, ?)", (uid, cls))
            c.execute("UPDATE tag_sequence SET next_seq = MAX(next_seq, ?) WHERE unit_id = ? AND class_code = ?", (nxt, uid, cls))
        for e in model.get("equipment", []):           # equipment ids first: the retired objects may belong to them
            if e.get("id") is None or not str(e["id"]).isdigit() or self.scalar("SELECT 1 FROM equipment WHERE id = ?", (int(e["id"]),)):
                continue
            try:
                uid = self._unit_ref(str(e["unit"]))
            except (KeyError, ValueError):
                continue                                   # reported by the equipment itself
            typ = e.get("typical") if e.get("typical") and self.scalar("SELECT 1 FROM typical WHERE code = ?", (e.get("typical"),)) else None
            c.execute("INSERT INTO equipment (id, unit_id, name, description, optional, typical_code, n) VALUES (?, ?, ?, ?, ?, ?, ?)",
                      (int(e["id"]), uid, e.get("name", ""), e.get("description"), e.get("optional", 0), typ, e.get("n") if typ else None))
        ret = model.get("retired") or {}
        for r in ret.get("equipment", []) or []:
            if r.get("id") is None or self.scalar("SELECT 1 FROM equipment WHERE id = ?", (int(r["id"]),)):
                continue
            try:
                uid = self._unit_ref(str(r.get("unit", "")))
            except (KeyError, ValueError):
                warnings.append(_("retired equipment {id} {name}: unit {unit} not found — not restored").format(id=r["id"], name=r.get("name", ""), unit=r.get("unit")))
                continue
            c.execute("INSERT INTO equipment (id, unit_id, name, optional, status) VALUES (?, ?, ?, 0, 'deleted')", (int(r["id"]), uid, r.get("name", "")))
        for r in ret.get("items", []) or []:
            m = TAG_RE.match(str(r.get("tag", "")))
            cls = r.get("class")
            if not m or not cls:
                warnings.append(_("retired item {tag}: tag or class missing — not restored").format(tag=r.get("tag")))
                continue
            uid = self._unit_of_tag(m[1], m[2])
            if uid is None or not self.scalar("SELECT 1 FROM equipment WHERE id = ?", (r.get("equipment"),)):
                warnings.append(_("retired item {tag}: its unit or equipment {id} is not known — not restored").format(tag=r["tag"], id=r.get("equipment")))
                continue
            seq = int(m[4])
            if not self.scalar("SELECT 1 FROM sub_equipment WHERE unit_id = ? AND class_code = ? AND seq = ?", (uid, cls, seq)):
                c.execute("INSERT INTO sub_equipment (equipment_id, unit_id, class_code, seq, name, behaviour, role, tag_letters, status) "
                          "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'deleted')",
                          (int(r["equipment"]), uid, cls, seq, r.get("name", ""), self.default_behaviour(cls), r.get("role"),
                           m[3] if m[3] != cls else None))
            c.execute("INSERT OR IGNORE INTO tag_sequence (unit_id, class_code) VALUES (?, ?)", (uid, cls))
            c.execute("UPDATE tag_sequence SET next_seq = MAX(next_seq, ?) WHERE unit_id = ? AND class_code = ?", (seq + 1, uid, cls))

    @staticmethod
    def _put_after(d: dict, key: str, value, after: str = "name") -> None:
        """Sets d[key] = value keeping the key right after `after` (readable model files)."""
        if key in d and d[key] == value:
            return
        items = [(k, v) for k, v in d.items() if k != key]
        d.clear()
        placed = False
        for k, v in items:
            d[k] = v
            if k == after:
                d[key] = value
                placed = True
        if not placed:
            d[key] = value

    def _write_identities(self, model: dict, n: dict) -> None:
        """0.12.5, after a PFD load: the tag of every item ('tag'; 'tags' by role on an instance of a typical) and the retired
        equipment and items ('retired') written into the model — the file then holds every decision of the database, and a
        database rebuilt from the files (another computer) has the same tags."""
        changed = False
        inst = {}
        for rec, role, sid in getattr(self, "_tag_refs", []):
            tag = self.tag(sid)
            if not tag:
                continue
            if role is None:
                if rec.get("tag") != tag or "seq" in rec:
                    rec.pop("seq", None)
                    self._put_after(rec, "tag", tag)
                    changed = True
            else:
                inst.setdefault(id(rec), (rec, {}))[1][role] = tag
        for rec, tags in inst.values():
            roles = getattr(self, "_inst_roles", {}).get(id(rec), set(tags))
            keep = {k: v for k, v in (rec.get("tags") or {}).items() if k in roles and k not in tags}   # objects skipped by this load keep theirs
            tags = {r: (tags.get(r) or keep.get(r)) for r in sorted(roles) if tags.get(r) or keep.get(r)}
            if rec.get("tags") != tags:
                self._put_after(rec, "tags", tags, after="n")
                changed = True
        today = datetime.now().date().isoformat()
        old = model.get("retired") or {}
        when_e = {str(r.get("id")): r.get("date") for r in old.get("equipment", []) or []}
        when_i = {r.get("tag"): r.get("date") for r in old.get("items", []) or []}
        req = [{"id": r["id"], "name": r["name"], "unit": r["unit_full"], "date": when_e.get(str(r["id"])) or today} for r in self.rows(
            "SELECT e.id, e.name, c.code || u.code AS unit_full FROM equipment e JOIN unit u ON u.id = e.unit_id JOIN cell c ON c.id = u.cell_id "
            "WHERE e.status = 'deleted' ORDER BY e.id")]
        rit = []
        for r in self.rows("SELECT se.id, se.name, se.class_code, se.equipment_id, se.role, t.tag15p FROM sub_equipment se "
                           "JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.status = 'deleted' ORDER BY t.tag15p"):
            x = {"tag": r["tag15p"], "name": r["name"], "class": r["class_code"], "equipment": r["equipment_id"]}
            if r["role"]:
                x["role"] = r["role"]
            x["date"] = when_i.get(r["tag15p"]) or today
            rit.append(x)
        # retired on another computer and not known here as deleted: kept, unless this database has the object active (it came back)
        active_tags = {r["tag15p"] for r in self.rows("SELECT tag15p FROM v_tag WHERE status = 'active'")}
        mine = {x["tag"] for x in rit}
        rit += [x for x in old.get("items", []) or [] if x.get("tag") and x["tag"] not in mine and x["tag"] not in active_tags]
        rit.sort(key=lambda x: str(x.get("tag")))
        active_eq = {r["id"] for r in self.rows("SELECT id FROM equipment WHERE status = 'active'")}
        mine_e = {x["id"] for x in req}
        req += [x for x in old.get("equipment", []) or [] if x.get("id") is not None and int(x["id"]) not in mine_e and int(x["id"]) not in active_eq]
        req.sort(key=lambda x: int(x["id"]))
        new = {k: v for k, v in (("equipment", req), ("items", rit)) if v} or None
        if new != (old or None):
            if new:
                model["retired"] = new
            else:
                model.pop("retired", None)
            changed = True
        # the counters of the tags: numbers used by objects that are not (or not yet) in the file are not given again elsewhere
        counters = dict(model.get("tag_counters") or {})
        for r in self.rows("SELECT c.code || u.code || ts.class_code AS k, ts.next_seq FROM tag_sequence ts JOIN unit u ON u.id = ts.unit_id "
                           "JOIN cell c ON c.id = u.cell_id"):
            counters[r["k"]] = max(int(counters.get(r["k"]) or 0), int(r["next_seq"]))
        counters = dict(sorted(counters.items()))
        if counters != (model.get("tag_counters") or {}):
            model["tag_counters"] = counters
            changed = True
        # '_identities' only when every item of the file carries its tag: then another computer may build its database from the file
        complete = True
        for e in model.get("equipment", []):
            if e.get("typical"):
                roles = getattr(self, "_inst_roles", {}).get(id(e))
                if roles is None or not roles <= set(e.get("tags") or {}):
                    complete = False
            elif any(not se.get("tag") for se in e.get("sub", []) or []):
                complete = False
        if complete and model.get("_identities") != IDENTITIES_NOTE:
            model["_identities"] = IDENTITIES_NOTE
            changed = True
        elif not complete and "_identities" in model:
            model.pop("_identities")
            changed = True
        if getattr(self, "_identity_warn", None):
            n.setdefault("warnings", []).extend(self._identity_warn)
        if changed:
            n["write_back"] = True
            n["identities_written"] = True

    def _drives_target(self, eid: int, se: dict, sid: int) -> int:
        """'drives' of a driver (MO, VSD): the role (typical), the name or the 15P tag of an object of the same equipment."""
        ref = str(se["drives"]).strip()
        rows = self.rows("SELECT se.id, se.role, se.name, t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                         "WHERE se.equipment_id = ? AND se.status = 'active' AND se.id <> ?", (eid, sid))
        hit = [r["id"] for r in rows if ref in (r["role"], r["name"], r["tag15p"])]
        if not hit:
            cands = ", ".join(r["tag15p"] + (f" ({r['role']})" if r["role"] else f" {r['name']}") for r in rows) or "—"
            raise KeyError(_("{name}: drives '{ref}' — no such object in the same equipment (role, name or tag of the driven machine). "
                             "Objects of this equipment: {candidates}").format(name=se.get("name"), ref=ref, candidates=cands))
        if len(hit) > 1:
            raise ValueError(_("{name}: drives '{ref}' matches {n} objects of the equipment — use the tag").format(name=se.get("name"), ref=ref, n=len(hit)))
        return hit[0]

    # ------------------------------------------------------------ mounted objects (0.13.0)
    def _load_mounts(self, items: list) -> int:
        """0.13.0: 'mounted_on' of the items — the nozzle of another object that carries this one (an instrument on a nozzle of
        a tank, a drain valve or a cap on a nozzle). items: (equipment id, equipment name, model record, sub_equipment id, typical).
        Every item loaded is cleared first, then set: an object moved from a nozzle to another, or two objects swapped in the
        same load, do not meet. An error skips that mount only (the item is loaded, it is on nothing)."""
        sids = [sid for _e, _n, _se, sid, _t in items]
        for i in range(0, len(sids), 500):
            part = sids[i:i + 500]
            self.con.execute("UPDATE sub_equipment SET mounted_on_id = NULL, mounted_on_nozzle = NULL, mounted_side = NULL WHERE id IN (%s)" % ",".join("?" * len(part)), part)
        n = 0
        for eid, ename, se, sid, typical in items:
            if str(se.get("mounted_on") or "").strip():
                label = _("{equipment} › {item}").format(equipment=ename, item=se.get("name", "?"))
                if self._guard(label, self._mount_one, eid, se, sid, typical) is not SKIPPED:
                    n += 1
        return n

    def mount_host(self, eid: int, sid: int, ref: str, typical: str | None, name: str) -> tuple[int, str]:
        """'mounted_on' -> (host sub_equipment id, nozzle name). ref = HOST:nozzle — HOST: a 15P tag, or the name of an object
        of the same equipment (not loaded yet: no tag), or in a typical the role (also TYPICAL.role) of an object of the same
        instance; nozzle: its name (N7) or its role (temperature_probe)."""
        if ":" not in ref:
            raise ValueError(_("{name}: mounted_on '{ref}' — write HOST:nozzle (the tag of the object and the name or role of its nozzle, e.g. 30010TK001:N7)")
                             .format(name=name, ref=ref))
        left, noz = (x.strip() for x in ref.rsplit(":", 1))
        hid = None
        if typical:
            m = ROLE_REF_RE.match(left)
            role = m[2] if m and m[1] == typical else left
            hid = self.scalar("SELECT id FROM sub_equipment WHERE equipment_id = ? AND role = ? AND status = 'active'", (eid, role))
            if hid is None:
                raise KeyError(_("{name}: mounted_on '{ref}' — role '{role}' not in typical {typical} (in a typical the host is a role of the same typical)")
                               .format(name=name, ref=ref, role=role, typical=typical))
        elif TAG_RE.match(left):
            hid = self.sub_equipment_id(left)
            if self.scalar("SELECT status FROM sub_equipment WHERE id = ?", (hid,)) != "active":
                raise KeyError(_("{name}: mounted_on '{ref}' — {tag} is deleted").format(name=name, ref=ref, tag=left))
        else:
            hit = [r["id"] for r in self.rows("SELECT id FROM sub_equipment WHERE equipment_id = ? AND name = ? AND status = 'active' AND id <> ?", (eid, left, sid))]
            if len(hit) != 1:
                raise KeyError(_("{name}: mounted_on '{ref}' — '{host}' is neither a 15P tag nor the name of one object of the same equipment")
                               .format(name=name, ref=ref, host=left))
            hid = hit[0]
        if hid == sid:
            raise ValueError(_("{name}: mounted_on '{ref}' — an object is not mounted on itself").format(name=name, ref=ref))
        rows = self.rows("SELECT name, kind, role, rank FROM component WHERE sub_equipment_id = ? AND (name = ? OR role = ?) ORDER BY name = ? DESC, id", (hid, noz, noz, noz))
        if not rows:
            cands = ", ".join(r["name"] + (f" ({r['role']})" if r["role"] else "") for r in
                              self.rows("SELECT name, role FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' ORDER BY id", (hid,))) or "—"
            raise KeyError(_("{name}: mounted_on '{ref}' — {tag} has no nozzle '{nozzle}' (name or role). Nozzles: {candidates}")
                           .format(name=name, ref=ref, tag=self.tag(hid), nozzle=noz, candidates=cands))
        if rows[0]["kind"] != "nozzle":
            raise ValueError(_("{name}: mounted_on '{ref}' — {tag}:{nozzle} is a {kind}, not a nozzle")
                             .format(name=name, ref=ref, tag=self.tag(hid), nozzle=rows[0]["name"], kind=rows[0]["kind"]))
        if rows[0]["rank"] in ("mount", "none"):
            raise ValueError(_("{name}: mounted_on '{ref}' — {tag}:{nozzle} ({role}) is not a nozzle that carries an object")
                             .format(name=name, ref=ref, tag=self.tag(hid), nozzle=rows[0]["name"], role=rows[0]["role"]))
        return hid, rows[0]["name"]

    def _mount_one(self, eid: int, se: dict, sid: int, typical: str | None) -> None:
        name = se.get("name", "?")
        hid, noz = self.mount_host(eid, sid, str(se["mounted_on"]).strip(), typical, name)
        host = f"{self.tag(hid)}:{noz}"
        other = self.scalar("SELECT id FROM sub_equipment WHERE mounted_on_id = ? AND mounted_on_nozzle = ? AND status = 'active' AND id <> ?", (hid, noz, sid))
        if other is not None:
            raise ValueError(_("{name}: {host} already carries {other} — one object on a nozzle").format(name=name, host=host, other=self.tag(other)))
        if self.scalar("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'line'"):
            ln = self.scalar("SELECT number FROM line WHERE status = 'active' AND ((from_sub_equipment_id = ? AND from_nozzle = ?) OR "
                             "(to_sub_equipment_id = ? AND to_nozzle = ?))", (hid, noz, hid, noz))
            if ln is not None:
                raise ValueError(_("{name}: {host} is an end of line {line} — a nozzle carries a line or a mounted object, not both")
                                 .format(name=name, host=host, line=f"{ln:04d}"))
            tap = self.rows("SELECT l.number, lt.name FROM line_tap lt JOIN line l ON l.id = lt.line_id WHERE lt.sub_equipment_id = ? AND l.status = 'active'", (sid,))
            if tap:
                raise ValueError(_("{name}: already mounted on the tap L{line}:{tap} (piping model) — remove it there, or remove mounted_on here")
                                 .format(name=name, line=f"{tap[0]['number']:04d}", tap=tap[0]["name"]))
            inl = self.scalar("SELECT l.number FROM line_inline li JOIN line l ON l.id = li.line_id WHERE li.sub_equipment_id = ? AND l.status = 'active'", (sid,))
            if inl is not None:
                raise ValueError(_("{name}: is in-line on line {line} — an object is either crossed by a line or mounted on a nozzle")
                                 .format(name=name, line=f"{inl:04d}"))
        side = self.mount_side(sid, hid, noz, se.get("mounted_side"), name)
        self.con.execute("UPDATE sub_equipment SET mounted_on_id = ?, mounted_on_nozzle = ?, mounted_side = ? WHERE id = ?", (hid, noz, side, sid))

    def mount_side(self, sid: int, hid: int, noz: str, chosen=None, name: str = "?") -> str | None:
        """0.15.55: the nozzle of the mounted
        object that sits on the host nozzle. Chosen (field mounted_side: a name or a role of its nozzles) → that one; else its
        mount connection (rank mount, an instrument's process connection); else by the flow — on a host nozzle that lets in
        (direction in: a feed, a coil inlet) its outlet, on one that lets out (a drain, a bottom outlet) its inlet; else its inlet,
        its first 'in', its first nozzle. None: no nozzle (a bubble)."""
        nz = [dict(r) for r in self.rows("SELECT name, role, direction, rank FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' ORDER BY id", (sid,))]
        if not nz:
            return None
        ends = self.line_end_nozzles(sid)               # 0.15.59 (point 56): a nozzle that is the end of a line does not sit on a host
        if str(chosen or "").strip():
            c = str(chosen).strip()
            hit = next((r for r in nz if r["name"] == c), None) or next((r for r in nz if r["role"] == c), None)
            if hit is None:
                raise KeyError(_("{name}: mounted_side '{side}' — not a nozzle of this object (nozzles: {list})")
                               .format(name=name, side=c, list=", ".join(r["name"] + (f" ({r['role']})" if r["role"] else "") for r in nz)))
            if hit["name"] in ends:
                raise ValueError(_("{name}: mounted_side {side} is the end of line {line} — the side on the host must be a free nozzle")
                                 .format(name=name, side=hit["name"], line=ends[hit["name"]]))
            return hit["name"]
        free = [r for r in nz if r["name"] not in ends] or nz
        return self.proposed_side(free, self.scalar("SELECT direction FROM component WHERE sub_equipment_id = ? AND name = ?", (hid, noz)))

    def line_end_nozzles(self, sid: int) -> dict:
        """0.15.59: the nozzles of an object that are an end of an active line: {nozzle name: line number (0012)}."""
        out = {}
        for r in self.rows("SELECT from_nozzle AS noz, number FROM line WHERE status = 'active' AND from_sub_equipment_id = ? "
                           "UNION ALL SELECT to_nozzle, number FROM line WHERE status = 'active' AND to_sub_equipment_id = ?", (sid, sid)):
            if r["noz"]:
                out.setdefault(r["noz"], f"{int(r['number']):04d}" if str(r["number"] or "").isdigit() else str(r["number"] or "?"))
        return out

    @staticmethod
    def proposed_side(nozzles: list, host_direction: str | None) -> str | None:
        """0.15.55: the side proposed for a mounted object — its nozzles [{name, role, direction, rank}] and the direction of the
        host nozzle (in, out, bidir or None). The same rule for the plant and the typicals (ops.guided)."""
        if not nozzles:
            return None
        for r in nozzles:
            if r.get("rank") == "mount":
                return r["name"]
        want = {"in": ("out", "outlet"), "out": ("in", "inlet")}.get(host_direction or "")
        if want:
            hit = next((r for r in nozzles if r.get("role") == want[1]), None) or next((r for r in nozzles if r.get("direction") == want[0]), None)
            if hit:
                return hit["name"]
        hit = next((r for r in nozzles if r.get("role") == "inlet"), None) or next((r for r in nozzles if r.get("direction") == "in"), None)
        return (hit or nozzles[0])["name"]

    @staticmethod
    def mating(connection: str | None) -> str:
        """0.13.0: the connection that mates with `connection` — a male thread takes a female one; everything else takes its like."""
        text = str(connection or "")
        low = text.lower()
        if "female" in low:
            return re.sub("female", "male", text, flags=re.I)
        if "male" in low:
            return re.sub("male", "female", text, flags=re.I)
        return text

    def _check_mounts(self) -> list[str]:
        """0.13.0: mounted objects and line taps — one object on one place, sizes and connections that fit, nothing left open
        without a word."""
        if not self.scalar("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'line_tap'"):
            return []
        issues = []
        places = {}                                  # item tag -> the places it is mounted on
        for r in self.rows("SELECT item, host, host_kind, item_size, item_connection, host_size, host_connection FROM v_mounted"):
            places.setdefault(r["item"], []).append(r["host"])
            if r["host_kind"] != "nozzle":
                continue                             # a line tap has no data of its own: nothing to compare
            a, b = str(r["item_size"] or "").strip(), str(r["host_size"] or "").strip()
            if a and b and a.upper().replace("DN", "").strip() != b.upper().replace("DN", "").strip():
                issues.append(Issue("warn: " + _("{item} on {host}: size {a} of the object, {b} of the nozzle").format(item=r["item"], host=r["host"], a=a, b=b),
                                    ("nozzle_detail",)))          # 0.14.9: not shown when the nozzles are implicit
            ca, cb = str(r["item_connection"] or "").strip(), str(r["host_connection"] or "").strip()
            if ca and cb and self.mating(ca).lower() != cb.lower():
                issues.append(Issue("warn: " + _("{item} on {host}: connection '{a}' of the object does not mate with '{b}' of the nozzle (expected '{c}')")
                              .format(item=r["item"], host=r["host"], a=ca, b=cb, c=self.mating(ca)), ("nozzle_detail",)))
        for item, where in sorted(places.items()):
            if len(where) > 1:
                issues.append(_("{item} is mounted on {n} places ({places}) — one object, one place").format(item=item, n=len(where), places=", ".join(where)))
        for r in self.rows("SELECT m.item, m.host, v.line FROM v_mounted m JOIN v_inline_item v ON v.tag15p = m.item"):
            issues.append(_("{item} is mounted on {host} and in-line on line {line} — an object is either crossed by a line or mounted")
                          .format(item=r["item"], host=r["host"], line=r["line"]))
        for r in self.rows("SELECT t.tag15p AS item, ht.tag15p AS host, se.mounted_on_nozzle AS noz, l.number FROM sub_equipment se "
                           "JOIN v_tag t ON t.sub_equipment_id = se.id JOIN v_tag ht ON ht.sub_equipment_id = se.mounted_on_id "
                           "JOIN line l ON l.status = 'active' AND ((l.from_sub_equipment_id = se.mounted_on_id AND l.from_nozzle = se.mounted_on_nozzle) "
                           "OR (l.to_sub_equipment_id = se.mounted_on_id AND l.to_nozzle = se.mounted_on_nozzle)) WHERE se.status = 'active'"):
            issues.append(_("{host}:{nozzle} carries {item} and is an end of line {line} — a nozzle carries a line or a mounted object, not both")
                          .format(host=r["host"], nozzle=r["noz"], item=r["item"], line=f"{r['number']:04d}"))
        for r in self.rows("SELECT t.tag15p AS item, ht.tag15p AS host FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                           "JOIN sub_equipment hs ON hs.id = se.mounted_on_id JOIN v_tag ht ON ht.sub_equipment_id = hs.id "
                           "WHERE se.status = 'active' AND (hs.status <> 'active' OR NOT EXISTS (SELECT 1 FROM component co WHERE co.sub_equipment_id = hs.id "
                           "AND co.name = se.mounted_on_nozzle AND co.kind = 'nozzle'))"):
            issues.append(_("{item} is mounted on {host}, which is deleted or no longer has that nozzle — reload the PFD model").format(item=r["item"], host=r["host"]))
        for r in self.rows("SELECT ref, item FROM v_tap WHERE state = 'retired item'"):
            issues.append(_("tap {ref} carries {item}, which is deleted — mount another object or a cap, then reload the piping model").format(ref=r["ref"], item=r["item"]))
        opened = [r["ref"] for r in self.rows("SELECT ref FROM v_tap WHERE state = 'open'")]
        if opened:
            issues.append("warn: " + _("{n} open tap(s): {sample} — mount an object, or a cap (class CAP) that says its size and connection")
                          .format(n=len(opened), sample=", ".join(opened[:5]) + (", …" if len(opened) > 5 else "")))
        loose = [r["tag15p"] for r in self.rows("SELECT tag15p FROM v_unmounted")]
        if loose:
            issues.append("warn: " + _("{n} object(s) made to be mounted are on nothing: {sample} — field mounted_on of the item (a nozzle of an equipment) "
                                       "or a tap of a line (piping model)").format(n=len(loose), sample=", ".join(loose[:5]) + (", …" if len(loose) > 5 else "")))
        for r in self.rows("SELECT l.number, t.tag15p, co.name, co.role FROM line l JOIN component co ON co.kind = 'nozzle' AND co.rank = 'tap' AND "
                           "((co.sub_equipment_id = l.from_sub_equipment_id AND co.name = l.from_nozzle) OR (co.sub_equipment_id = l.to_sub_equipment_id AND co.name = l.to_nozzle)) "
                           "JOIN v_tag t ON t.sub_equipment_id = co.sub_equipment_id WHERE l.status = 'active' ORDER BY l.number"):
            issues.append("warn: " + _("line {line} ends at {tag}:{nozzle} ({role}), a tap: a tap carries a mounted object — two lines join at a tee")
                          .format(line=f"{r['number']:04d}", tag=r["tag15p"], nozzle=r["name"], role=r["role"]))
        return issues

    def _legacy_loop(self, se: dict, warnings: list) -> dict:
        """0.10.5: the old controller classes (TIC, LIC...) are read as LOOP — the letters now come from the PV.
        0.10.8: the old switch classes (LSH, LSLL, PSH, ZSO...) are read as LS / PS / ... with the attribute switch_function."""
        legacy_sw = self.legacy_switches()
        if se.get("class") in legacy_sw:
            new_cls, fn = legacy_sw[se["class"]]
            warnings.append(_("{name}: class {old} is now {new} with switch_function '{function}' — run: openpnid renames --apply (tags and model files)")
                            .format(name=se.get("name"), old=se["class"], new=new_cls, function=fn))
            attrs = dict(se.get("attrs") or {})
            attrs.setdefault("switch_function", [fn, "", "design", "wip"])
            return dict(se, **{"class": new_cls, "attrs": attrs})
        if se.get("class") in self.catalog.get("legacy_loop_classes", []):
            warnings.append(_("{name}: class {cls} is now LOOP (the tag letters come from the pv sensor) — save the object again or run the 0.10.5 patch")
                            .format(name=se.get("name"), cls=se["class"]))
            return dict(se, **{"class": "LOOP"})
        return se

    def loop_letters(self, pv_id: int) -> str | None:
        """Tag letters of a LOOP from the class of its PV: LT -> LIC, PDT -> PDIC; None for a PV without a letter (CALC)."""
        cls = self.scalar("SELECT class_code FROM sub_equipment WHERE id = ?", (pv_id,))
        m = self.catalog.get("loop_letters", {})
        return m[cls] + "IC" if cls in m and cls != "_doc" else None

    def _loop_ref(self, eid: int, sid: int, ref: str, owner: str, what: str) -> int:
        """pv / output of a LOOP: role, name or tag of an object of the same equipment, TYPICAL.role of its own typical,
        or the 15P tag of any active object (another equipment, another unit)."""
        ref = str(ref).strip()
        m = ROLE_REF_RE.match(ref)
        key = m[2] if m else ref
        same = self.rows("SELECT se.id, se.role, se.name, t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                         "WHERE se.equipment_id = ? AND se.status = 'active' AND se.id <> ?", (eid, sid))
        hit = [r["id"] for r in same if key in (r["role"], r["name"], r["tag15p"])]
        if not hit and not m:
            hit = [r["sub_equipment_id"] for r in self.rows("SELECT sub_equipment_id FROM v_tag WHERE tag15p = ? AND status = 'active'", (ref,))]
        if len(hit) == 1:
            return hit[0]
        cands = self._loop_candidates(sid, what)
        if hit:
            raise ValueError(_("{name}: {what} '{ref}' matches {n} objects of the equipment — use the tag").format(name=owner, what=what, ref=ref, n=len(hit)))
        raise KeyError(_("{name}: {what} '{ref}' — no such object (role, name or tag in the same equipment, or the tag of any object). "
                         "Candidates in the unit: {candidates}").format(name=owner, what=what, ref=ref, candidates=", ".join(cands) or "—"))

    def _loop_candidates(self, sid: int, what: str) -> list[str]:
        """Tags a loop of sid may use in the unit: pv = sensors and calculated variables (can_be_pv); output = actuators
        (can_be_output: valves, pumps, heaters, other loops) and VSDs (speed control)."""
        unit = self.scalar("SELECT unit_id FROM sub_equipment WHERE id = ?", (sid,))
        cond = "b.can_be_pv = 1" if what == "pv" else f"(b.can_be_output = 1 OR se.class_code IN ({','.join('?' * len(LOOP_OUTPUT_CLASSES))}))"
        args = (unit, sid) if what == "pv" else (unit, sid, *LOOP_OUTPUT_CLASSES)
        return [r["tag15p"] + (f" ({r['role']})" if r["role"] else "") for r in self.rows(
            f"SELECT t.tag15p, se.role FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN behaviour b ON b.code = se.behaviour "
            f"WHERE se.unit_id = ? AND se.status = 'active' AND se.id <> ? AND {cond} ORDER BY t.tag15p", args)]

    def _loop_fit(self, oid: int, what: str) -> bool:
        """0.11.6: the pv of a loop is a sensor or a calculated variable; an output acts on the process (valve, pump, heater,
        VSD, another loop)."""
        r = self.rows("SELECT se.class_code, b.can_be_pv, b.can_be_output FROM sub_equipment se LEFT JOIN behaviour b ON b.code = se.behaviour WHERE se.id = ?", (oid,))[0]
        if what == "pv":
            return bool(r["can_be_pv"])
        return bool(r["can_be_output"]) or r["class_code"] in LOOP_OUTPUT_CLASSES

    def _load_loops(self, items: list) -> int:
        """LOOP objects of the PFD model: tag letters (from the PV or the field 'letters'), control_loop + loop_output.
        items: [(equipment id, unit id, model record, sub_equipment id, typical code or None)]."""
        c, done = self.con, []

        def letters_rec(eid, unit_id, se, sid, typ):
            pv, comp, port = self._loop_pv(eid, sid, se, typ)
            if pv is not None and comp is None and not self._loop_fit(pv, "pv"):
                raise ValueError(_("{name}: pv {tag} is not a measurement (behaviour '{behaviour}') — the pv of a loop is a sensor (TT, PT, LT…) "
                                   "or a calculated variable (CALC). Candidates in the unit: {candidates}")
                                 .format(name=se["name"], tag=self.tag(pv), behaviour=self.scalar("SELECT behaviour FROM sub_equipment WHERE id = ?", (pv,)),
                                         candidates=", ".join(self._loop_candidates(sid, "pv")) or "—"))
            letters = str(se.get("letters") or "").strip().upper() or None
            if letters and not re.fullmatch(r"[A-Z]{2,6}", letters):
                raise ValueError(_("{name}: letters '{letters}' must be 2 to 6 capital letters (e.g. LIC, PDIC, MOIC)").format(name=se["name"], letters=letters))
            letters = letters or (self.loop_letters(pv) if pv and comp is None else None)
            if letters:                                 # otherwise keep the letters it had (tag stable while the PV is missing)
                c.execute("UPDATE sub_equipment SET tag_letters = ? WHERE id = ?", (letters, sid))
            done.append((eid, se, sid, typ, (pv, comp, port)))
        for eid, unit_id, se, sid, typ in items:      # 1) letters: needed before the outputs, which may be other loops (cascade)
            self._guard("", letters_rec, eid, unit_id, se, sid, typ)   # 0.11.6: a wrong loop keeps its old data

        def loop_rec(eid, se, sid, typ, pvs):
            pv, comp, port = pvs
            c.execute("DELETE FROM control_loop WHERE controller_id = ?", (sid,))      # cascades to loop_output
            if pv is None and port is None:
                return                                  # check(): loop without pv
            c.execute("INSERT INTO control_loop (controller_id, pv_id, description, from_typical, pv_component, pv_port) VALUES (?, ?, ?, ?, ?, ?)",
                      (sid, pv, se.get("service"), 1 if typ else 0, comp, port))
            lid = self.scalar("SELECT last_insert_rowid()")
            seen = set()
            for o in se.get("outputs", []):
                ref = o.get("tag") or o.get("to")
                action = o.get("action", "direct")
                if action not in ("direct", "reverse"):
                    raise ValueError(_("loop {controller}: output {tag} action '{action}' must be direct or reverse")
                                     .format(controller=se["name"], tag=ref, action=action))
                out = self._loop_ref(eid, sid, ref, se["name"], "output")
                if not self._loop_fit(out, "output"):
                    raise ValueError(_("{name}: output {tag} does not act on the process (behaviour '{behaviour}') — an output is a valve, a pump, "
                                       "a heater, a VSD or another loop. Candidates in the unit: {candidates}")
                                     .format(name=se["name"], tag=self.tag(out), behaviour=self.scalar("SELECT behaviour FROM sub_equipment WHERE id = ?", (out,)),
                                             candidates=", ".join(self._loop_candidates(sid, "output")) or "—"))
                if out in seen:
                    raise ValueError(_("{name}: output '{ref}' twice").format(name=se["name"], ref=ref))
                seen.add(out)
                c.execute("INSERT INTO loop_output (loop_id, sub_equipment_id, range_low, range_high, action, note) VALUES (?, ?, ?, ?, ?, ?)",
                          (lid, out, o.get("range_low", 0), o.get("range_high", 100), action, o.get("note")))
        for eid, se, sid, typ, pv in done:            # 2) the loop itself
            self._guard("", loop_rec, eid, se, sid, typ, pv)
        c.execute("DELETE FROM control_loop WHERE controller_id IN (SELECT id FROM sub_equipment WHERE status = 'deleted' OR class_code <> 'LOOP')")
        return len(done)

    def _load_calcs(self, items: list) -> int:
        """0.15.26: the CALC objects of the PFD model — output {alias, uom}, inputs [{alias, kind signal | parameter, source, uom}],
        formula — into calc and calc_input. The source of a signal is found as the pv of a loop (role, name or tag in the same
        equipment, or any tag) and must be a measurement (a sensor or another CALC). The formula is checked by the Check, not here
        (a wrong formula is still recorded: it is the engineer's text). A CALC of before 0.15.26 keeps its formula in the attribute
        'formula': it is read from there until the form moves it."""
        c, n = self.con, 0

        def calc_rec(eid, se, sid, typ):
            c.execute("DELETE FROM calc WHERE sub_equipment_id = ?", (sid,))
            c.execute("DELETE FROM calc_input WHERE calc_id = ?", (sid,))
            out = se.get("output") if isinstance(se.get("output"), dict) else {}
            formula = se.get("formula")
            if formula in (None, ""):
                old = (se.get("attrs") or {}).get("formula")
                formula = (old[0] if isinstance(old, list) and old else old) if old not in (None, "") else None
            c.execute("INSERT INTO calc (sub_equipment_id, output_alias, output_uom, formula, from_typical) VALUES (?, ?, ?, ?, ?)",
                      (sid, out.get("alias") or None, out.get("uom") or None, formula, 1 if typ else 0))
            seen = set()
            for k, i in enumerate(se.get("inputs") or []):
                if not isinstance(i, dict) or not str(i.get("alias") or "").strip():
                    raise ValueError(_("{name}: input {n} without an alias").format(name=se["name"], n=k + 1))
                alias, kind = str(i["alias"]).strip(), i.get("kind") or "signal"
                if alias in seen:
                    raise ValueError(_("{name}: input alias '{alias}' twice").format(name=se["name"], alias=alias))
                seen.add(alias)
                if kind not in ("signal", "parameter"):
                    raise ValueError(_("{name}: input {alias}: kind '{kind}' — signal or parameter").format(name=se["name"], alias=alias, kind=kind))
                src, comp, port = None, None, None
                pm = re.fullmatch(r"port:([A-Za-z][A-Za-z0-9_]*)", str(i.get("source") or "").strip())
                if kind == "signal" and pm:                   # 0.15.76 (point 65): a signal port of its typical, resolved per instance
                    port = self._calc_port(se["name"], alias, typ, pm[1])
                    src, comp = self.port_source(eid, port)
                elif kind == "signal" and str(i.get("source") or "").strip():
                    ref, sep, cref = str(i["source"]).strip().rpartition(":")
                    if not sep:
                        ref = cref
                    src = self._loop_ref(eid, sid, ref, se["name"], "input")
                    if sep:                                   # 0.15.61 (point 58): a signal component of the object (TAG:feedback_signal)
                        hit = self.rows("SELECT name FROM component WHERE sub_equipment_id = ? AND kind = 'signal' AND (name = ? OR role = ?) "
                                        "ORDER BY (name = ?) DESC", (src, cref, cref, cref))
                        if not hit:
                            have = [r["name"] + (f" ({r['role']})" if r["role"] else "") for r in self.rows(
                                "SELECT name, role FROM component WHERE sub_equipment_id = ? AND kind = 'signal' ORDER BY id", (src,))]
                            raise KeyError(_("{name}: input {alias} from {tag}:{component} — {tag} has no signal '{component}' (signals: {list})")
                                           .format(name=se["name"], alias=alias, tag=self.tag(src), component=cref, list=", ".join(have) or "—"))
                        comp = hit[0]["name"]
                    elif not self._loop_fit(src, "pv"):
                        raise ValueError(_("{name}: input {alias} from {tag}, which is not a measurement (behaviour '{behaviour}') — a signal comes from a "
                                           "sensor or another CALC").format(name=se["name"], alias=alias, tag=self.tag(src),
                                                                            behaviour=self.scalar("SELECT behaviour FROM sub_equipment WHERE id = ?", (src,))))
                c.execute("INSERT INTO calc_input (calc_id, sort, alias, kind, source_id, source_component, uom, source_port) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                          (sid, k, alias, kind, src, comp, i.get("uom") or None, port))
        for eid, unit_id, se, sid, typ in items:
            if self._guard("", calc_rec, eid, se, sid, typ) is not SKIPPED:
                n += 1
        c.execute("DELETE FROM calc WHERE sub_equipment_id IN (SELECT id FROM sub_equipment WHERE status = 'deleted' OR class_code <> 'CALC')")
        return n

    def _loop_pv(self, eid: int, sid: int, se: dict, typ: str | None) -> tuple[int | None, str | None, str | None]:
        """0.15.77 (point 65 and 59.3 of the list): the pv of a LOOP -> (object, signal component or None, port or None):
        a role, name or tag as always; TAG:signal / role:signal, a signal of a component of that object (the speed feedback of a VSD);
        port:CODE in a typical, a signal port of the typical, resolved per instance with what reaches it from outside (None while
        nothing does)."""
        raw = str(se.get("pv") or "").strip()
        if not raw:
            return None, None, None
        pm = re.fullmatch(r"port:([A-Za-z][A-Za-z0-9_]*)", raw)
        if pm:
            port = self._calc_port(se["name"], "pv", typ, pm[1], what="LOOP")
            src, comp = self.port_source(eid, port)
            return src, comp, port
        ref, sep, cref = raw.rpartition(":")
        if not sep:
            return self._loop_ref(eid, sid, raw, se["name"], "pv"), None, None
        src = self._loop_ref(eid, sid, ref, se["name"], "pv")
        hit = self.rows("SELECT name FROM component WHERE sub_equipment_id = ? AND kind = 'signal' AND (name = ? OR role = ?) ORDER BY (name = ?) DESC",
                        (src, cref, cref, cref))
        if not hit:
            have = [r["name"] + (f" ({r['role']})" if r["role"] else "") for r in self.rows(
                "SELECT name, role FROM component WHERE sub_equipment_id = ? AND kind = 'signal' ORDER BY id", (src,))]
            raise KeyError(_("{name}: pv {tag}:{component} — {tag} has no signal '{component}' (signals: {list})")
                           .format(name=se["name"], tag=self.tag(src), component=cref, list=", ".join(have) or "—"))
        role = self.scalar("SELECT role FROM component WHERE sub_equipment_id = ? AND name = ?", (src, hit[0]["name"]))
        return src, (None if role == "sensor_signal" else hit[0]["name"]), None

    def _calc_port(self, owner: str, alias: str, typ: str | None, code: str, what: str = "CALC") -> str:
        """0.15.76 (point 65): the source port:CODE of an input of a CALC — only in a typical, a port of that typical, kind signal, entering it
        (in or bidir). Returns the code of the port."""
        if not typ:
            raise ValueError(_("{name}: input {alias} from port:{port} — a port belongs to a typical: only a {what} of a typical reads one "
                               "(outside a typical write the tag of the transmitter)").format(name=owner, alias=alias, port=code, what=what))
        r = self.rows("SELECT kind, direction FROM typical_port WHERE typical_code = ? AND code = ?", (typ, code))
        if not r:
            have = [x["code"] for x in self.rows("SELECT code FROM typical_port WHERE typical_code = ? AND kind = 'signal' AND direction <> 'out' "
                                                 "ORDER BY sort, code", (typ,))]
            raise KeyError(_("{name}: input {alias} from port:{port} — the typical {typical} has no port {port} (its signal ports in: {list}; add "
                             "the port in the table of the ports of the typical, kind signal, direction in)").format(
                name=owner, alias=alias, port=code, typical=typ, list=", ".join(have) or "—"))
        if r[0]["kind"] != "signal":
            raise ValueError(_("{name}: input {alias} from port:{port} — a {kind} port: a {what} reads a port of kind signal").format(
                name=owner, alias=alias, port=code, kind=r[0]["kind"], what=what))
        if r[0]["direction"] == "out":
            raise ValueError(_("{name}: input {alias} from port:{port} — the port goes out of the typical: a {what} reads a port in or bidir").format(
                name=owner, alias=alias, port=code, what=what))
        return code

    def port_source(self, eid: int, port: str) -> tuple[int | None, str | None]:
        """0.15.76 (point 65): what reaches the signal port of the instance eid from outside — the object (and its signal component, when it
        is not the measurement of the object itself: sensor_signal) at the other end of the connection of the control model that ends at
        <eid>:PORT. (None, None): nothing joined outside yet, or only a channel of a PLC."""
        ref = f"{eid}:{port}"
        for r in self.rows("SELECT from_ref, from_sub_equipment_id, from_component, to_sub_equipment_id, to_component FROM connection "
                           "WHERE from_typical = 0 AND (from_ref = ? OR to_ref = ?) ORDER BY from_ref = ? DESC, id", (ref, ref, ref)):
            sid, comp = (r["to_sub_equipment_id"], r["to_component"]) if r["from_ref"] == ref else (r["from_sub_equipment_id"], r["from_component"])
            if sid is None:
                continue
            role = self.scalar("SELECT role FROM component WHERE sub_equipment_id = ? AND name = ?", (sid, comp)) if comp else None
            if comp is None or role == "sensor_signal":
                return sid, None
            return sid, comp
        return None, None

    def resolve_port_sources(self) -> int:
        """0.15.76 (point 65): the inputs of the CALCs that read a port of their typical, resolved again from the connections outside (the
        control model may be loaded after the PFD model, and a connection may change). Returns how many changed."""
        n = 0
        try:
            rows = self.rows("SELECT ci.calc_id, ci.alias, ci.source_id, ci.source_component, ci.source_port, se.equipment_id FROM calc_input ci "
                             "JOIN sub_equipment se ON se.id = ci.calc_id WHERE ci.source_port IS NOT NULL")
        except sqlite3.Error:
            return 0
        for r in rows:
            src, comp = self.port_source(r["equipment_id"], r["source_port"])
            if (src, comp) != (r["source_id"], r["source_component"]):
                self.con.execute("UPDATE calc_input SET source_id = ?, source_component = ? WHERE calc_id = ? AND alias = ?",
                                 (src, comp, r["calc_id"], r["alias"]))
                n += 1
        try:                                            # 0.15.77: the pv of the loops that read a port
            loops = self.rows("SELECT l.id, l.pv_id, l.pv_component, l.pv_port, se.equipment_id FROM control_loop l "
                              "JOIN sub_equipment se ON se.id = l.controller_id WHERE l.pv_port IS NOT NULL")
        except sqlite3.Error:
            return n
        for r in loops:
            src, comp = self.port_source(r["equipment_id"], r["pv_port"])
            if (src, comp) != (r["pv_id"], r["pv_component"]):
                self.con.execute("UPDATE control_loop SET pv_id = ?, pv_component = ? WHERE id = ?", (src, comp, r["id"]))
                n += 1
        return n

    def _upsert_sub(self, eid: int, unit_id: int, se: dict, role: str | None, keep_data: bool = False, ftag: str | None = None) -> tuple[int, bool]:
        """Insert or update one tagged item of equipment eid. Returns (sub_equipment id, is_new).

        Matching order: explicit 'seq' (rename keeping the tag) → (equipment, class, role) for instances →
        (equipment, class, name) → new tag from the unit+class counter. An active item wins over a
        soft-deleted one with the same key; a deleted match is revived (its tag number comes back).
        """
        c, cls = self.con, se["class"]
        behaviour = se.get("behaviour") or self.default_behaviour(cls)
        mid = None
        if se.get("model"):
            maker, mdl = se["model"].split("/", 1)
            mid = self.scalar("SELECT id FROM equipment_model WHERE maker = ? AND model = ?", (maker, mdl))
            if mid is None:
                raise KeyError(_("model '{model}' not found (define it in 'models')").format(model=se["model"]))
        sid, seq = None, None
        letters, from_file = None, False
        if ftag:                                   # 0.12.5: the tag of the file is the identity (like a reference in KiCad)
            sid, seq, unit_id, letters = self._match_file_tag(eid, unit_id, se, role, str(ftag).strip())
            from_file = sid is None and seq is not None
        if seq is None and "seq" in se:   # explicit tag number -> rename allowed
            sid = self.scalar("SELECT id FROM sub_equipment WHERE unit_id = ? AND class_code = ? AND seq = ?", (unit_id, cls, se["seq"]))
            seq = se["seq"]
        taken = getattr(self, "_file_tags", set())

        def free(x):                               # 0.12.5: an object whose tag another record of the file carries is that record's
            return x is not None and x not in getattr(self, "_claimed", set()) and (self.tag(x) not in taken or self.tag(x) == ftag)
        if sid is None and role and not from_file:
            r = self.rows("SELECT id, class_code FROM sub_equipment WHERE equipment_id = ? AND role = ? "
                          "ORDER BY status = 'active' DESC, id LIMIT 1", (eid, role))
            if r and not free(r[0]["id"]):
                r = []
            other_unit = bool(r) and self.scalar("SELECT unit_id FROM sub_equipment WHERE id = ?", (r[0]["id"],)) != unit_id
            if r and r[0]["class_code"] == cls and not other_unit:
                sid = r[0]["id"]
            elif r:   # same role, other class (or 0.15.119 other unit): the old object is retired (its tag is never reused), the new one gets a new tag
                c.execute("UPDATE sub_equipment SET status = 'deleted', role = NULL WHERE equipment_id = ? AND role = ?", (eid, role))
                c.execute("DELETE FROM diagram_node WHERE object_type = 'sub_equipment' AND object_id = ?", (r[0]["id"],))
        if sid is None and seq is None:
            cands = [r["id"] for r in self.rows("SELECT id FROM sub_equipment WHERE equipment_id = ? AND class_code = ? AND name = ? "
                                                 "AND unit_id = ? ORDER BY status = 'active' DESC, id", (eid, cls, se["name"], unit_id))]
            sid = next((x for x in cands if free(x)), None)
        if sid is None:
            if seq is None:
                seq = self.next_seq(unit_id, cls)
            else:   # explicit seq on a new item: keep the counter ahead of it
                c.execute("INSERT OR IGNORE INTO tag_sequence (unit_id, class_code) VALUES (?, ?)", (unit_id, cls))
                c.execute("UPDATE tag_sequence SET next_seq = MAX(next_seq, ?) WHERE unit_id = ? AND class_code = ?", (seq + 1, unit_id, cls))
            c.execute("INSERT INTO sub_equipment (equipment_id, unit_id, class_code, seq, name, service, tag_client, model_id, "
                      "behaviour, optional, role, tag_letters) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                      (eid, unit_id, cls, seq, se["name"], se.get("service"), se.get("tag_client"), mid, behaviour, se.get("optional", 0), role,
                       letters if letters and letters != cls else None))
            sid = self.scalar("SELECT id FROM sub_equipment WHERE unit_id = ? AND class_code = ? AND seq = ?", (unit_id, cls, seq))
            is_new = not from_file                 # a tag that comes from the file is not new (another computer, a rebuilt database)
            if hasattr(self, "_claimed"):
                self._claimed.add(sid)
        else:
            if hasattr(self, "_claimed"):
                self._claimed.add(sid)
            c.execute("UPDATE sub_equipment SET equipment_id = ?, name = ?, service = ?, tag_client = ?, model_id = ?, behaviour = ?, "
                      "optional = ?, role = ?, status = 'active' WHERE id = ?",
                      (eid, se["name"], se.get("service"), se.get("tag_client"), mid, behaviour, se.get("optional", 0), role, sid))
            is_new = False
        c.execute("UPDATE sub_equipment SET drawn = ? WHERE id = ?", (0 if se.get("drawn") in (0, False, "0", "false", "no") else 1, sid))   # 0.15.49 (point 37)
        c.execute("UPDATE sub_equipment SET part_id = ? WHERE id = ?", (self._part_id(se.get("part")), sid))              # 0.15.67 (point 60)
        c.execute("UPDATE sub_equipment SET scope = ? WHERE id = ?", (scope_of(se.get("scope")), sid))                    # 0.16.55 (issue #31)
        if keep_data:            # 0.11.5: a same_as copy — attributes and components come from the master afterwards
            return sid, is_new
        comps = se.get("components", [])
        gone = "SELECT id FROM component WHERE sub_equipment_id = ?" + (" AND name NOT IN (%s)" % ",".join("?" * len(comps)) if comps else "")
        for r in self.rows(gone, (sid, *[comp["name"] for comp in comps])):
            c.execute("DELETE FROM attr WHERE owner_kind = 'component' AND owner_id = ?", (r["id"],))
            c.execute("DELETE FROM component WHERE id = ?", (r["id"],))
        for comp in comps:
            c.execute("INSERT INTO component (sub_equipment_id, name, kind, direction, description, role, rank) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(sub_equipment_id, name) DO UPDATE SET "
                      "kind = excluded.kind, direction = excluded.direction, description = excluded.description, role = excluded.role, rank = excluded.rank",
                      (sid, comp["name"], comp["kind"], comp.get("direction"), comp.get("description"), comp.get("role"),
                       self.nozzle_rank(comp.get("role")) if comp["kind"] == "nozzle" or self.nozzle_rank(comp.get("role")) == "io" else None))   # 0.15.27: io
            cid = self.scalar("SELECT id FROM component WHERE sub_equipment_id = ? AND name = ?", (sid, comp["name"]))
            self._set_attrs("component", cid, comp.get("attrs"))
        self._set_attrs("sub_equipment", sid, se.get("attrs"))
        if se.get("settings"):
            raise ValueError(_("{name}: 'settings' (0.7) are no longer accepted — move setpoints, alarms and thresholds to the CTRL model (ctrl_model.json)")
                             .format(name=se["name"]))
        return sid, is_new


    # ------------------------------------------------------------ CTRL level
    def ctrl_targets(self, ref: str) -> list[tuple[int, int]]:
        """Object reference of the control model -> [(sub_equipment id, from_typical)].

        'TYPICAL.role' -> the object with that role in EVERY active instance of the typical (from_typical = 1);
        a 15P tag -> that object (from_typical = 0), refused if it belongs to an instance (edit the typical).
        """
        m = ROLE_REF_RE.match(ref or "")
        if m:
            typ, role = m[1], m[2]
            if self.scalar("SELECT code FROM typical WHERE code = ?", (typ,)) is None:
                raise KeyError(_("'{ref}': typical '{typical}' not found (load the PFD model first)").format(ref=ref, typical=typ))
            rows = self.rows("SELECT se.id FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id "
                             "WHERE e.typical_code = ? AND se.role = ? AND se.status = 'active' AND e.status = 'active' ORDER BY e.n, e.id", (typ, role))
            if not rows:
                if self.scalar("SELECT COUNT(*) FROM equipment WHERE typical_code = ? AND status = 'active'", (typ,)) == 0:
                    if not self.scalar("SELECT 1 FROM typical_object WHERE typical_code = ? AND role = ?", (typ, role)):
                        raise KeyError(_("'{ref}': role '{role}' not in typical {typical}").format(ref=ref, role=role, typical=typ))
                    self._no_instance = getattr(self, "_no_instance", set()) | {typ}     # 0.10.15: rows kept in the file, loaded with the first instance
                    return []
                raise KeyError(_("'{ref}': role '{role}' not in typical {typical}").format(ref=ref, role=role, typical=typ))
            return [(r["id"], 1) for r in rows]
        sid = self.sub_equipment_id(ref)
        typ = self.scalar("SELECT e.typical_code FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id WHERE se.id = ?", (sid,))
        if typ:
            role = self.scalar("SELECT role FROM sub_equipment WHERE id = ?", (sid,))
            raise ValueError(_("'{ref}' belongs to an instance of typical {typical}: refer to it as {typical}.{role} (edit the typical)")
                             .format(ref=ref, typical=typ, role=role))
        return [(sid, 0)]

    def _ctrl_targets_copies(self, ref: str) -> list[tuple[int, int]]:
        """0.11.5: targets of a setpoint / alarm / threshold row plus the copies that follow their master (same_as_ctrl).
        A row written on such a copy is refused: its control data are the master's."""
        out = []
        for sid, ft in self.ctrl_targets(ref):
            m = self.rows("SELECT same_as_id FROM sub_equipment WHERE id = ? AND same_as_ctrl = 1 AND same_as_id IS NOT NULL", (sid,))
            if m:
                raise ValueError(_("{tag} follows the setpoints, alarms and thresholds of its master {master} (same_as, linked): "
                                   "remove its own rows from the control model, or set same_as_ctrl to 'no' on the item")
                                 .format(tag=self.tag(sid), master=self.tag(m[0]["same_as_id"])))
            out.append((sid, ft))
            out += [(r["id"], ft) for r in self.rows("SELECT id FROM sub_equipment WHERE same_as_id = ? AND same_as_ctrl = 1 AND status = 'active' ORDER BY id", (sid,))]
        return out

    def _instance_member(self, sid: int, ref: str, same_typical: str | None):
        """Resolve pv / output / cascade reference for the instance that owns sub_equipment sid.
        'TYPICAL.role' of the same typical -> the object of that instance; a real tag -> external object."""
        m = ROLE_REF_RE.match(ref or "")
        if not m:
            return self.ctrl_targets(ref)[0][0]
        eid, typ = self.rows("SELECT se.equipment_id, e.typical_code FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id WHERE se.id = ?", (sid,))[0]
        if typ is None:
            msg = _("'{ref}': a TYPICAL.role reference is only allowed from an object of the same typical ({tag} is not in a typical: use the real tag)")
            raise ValueError(msg.format(ref=ref, tag=self.tag(sid)))
        if m[1] != typ:
            raise ValueError(_("'{ref}': {tag} belongs to typical {typical} and can only use roles of {typical} (or real tags of external objects)")
                             .format(ref=ref, tag=self.tag(sid), typical=typ))
        oid = self.scalar("SELECT id FROM sub_equipment WHERE equipment_id = ? AND role = ? AND status = 'active'", (eid, m[2]))
        if oid is None:
            raise KeyError(_("'{ref}': role '{role}' not in typical {typical}").format(ref=ref, role=m[2], typical=typ))
        return oid

    def _load_ctrl(self, model: dict, prune: bool) -> dict:
        """Control model (level CTRL) — objects referenced by 15P tag or by TYPICAL.role, so it is loaded AFTER the PFD.

        behaviours?:      [{code, name, description?, has_setpoint?, has_alarm?, ... (flags 0/1)}]  adds/overrides defaults
        states:           [{code, name, description?, sort?}]
        equipment_states: [{equipment: id, states: [CODE, ...]} | {typical: CODE, states: [...]}]   states each equipment goes through
        setpoints:        [{tag, state, value, uom?, mode?, forced?, starting_output?, cascade_from?, note?}]
        alarms:           [{tag, state, type (LL|L|H|HH), value?, uom?, delay_s?, sys_reaction?, op_reaction?,
                            time_to_react?, consequences?, used?, note?}]
        thresholds:       [{tag, state, code, condition (<,<=,>,>=,=), value, uom?, delay_s?, action?, next_state?, note?}]
        loops:            no longer here (0.10.5): pv / outputs / letters are fields of the LOOP object in the PFD model
        interlocks:       [{code, target: tag, kind (permission|interlock|trip|absolute), logic: text, safe_state? (off|on),
                            delay_s?, reset? (auto|manual), description?, note?}]   (0.10, see interlock_logic.py)
        connections:      [{from, to, type?, cable?, note?}]   (0.11.11) signal / power: TAG:component <-> TERMINAL:channel or TAG:component
        A 'TYPICAL.role' reference is expanded on every instance (rows marked from_typical = 1); a real tag on an
        object of an instance is refused. Alarms and thresholds accept the state '*' (every state).
        With --prune the file is the full control model.
        """
        c = self.con
        n = {k: 0 for k in ("behaviours", "states", "equipment_states", "setpoints", "alarms", "thresholds", "interlocks", "connections")}
        # 0.11.6: every row runs in a savepoint — a wrong row is reported and skipped, the database keeps its previous
        # version (with --prune too: the rows of a skipped object are protected), everything else is loaded.
        done = {"setpoint": set(), "alarm": set(), "threshold": set(), "equipment_state": set()}
        keep_sids = {"setpoint": set(), "alarm": set(), "threshold": set()}
        keep_eids = set()

        def protect(table, ref):
            try:
                keep_sids[table].update(sid for sid, _ft in self.ctrl_targets(ref))
            except (KeyError, ValueError):
                pass                                   # the object itself is unknown: nothing of it to keep

        for b in model.get("behaviours", []):
            if self._guard(_("behaviour {code}").format(code=b.get("code")), self._upsert_behaviour, b) is not SKIPPED:
                n["behaviours"] += 1

        def state_rec(i, st):
            if st["code"] == ANY_STATE:
                raise ValueError(_("state '*' is reserved (every state): do not define it in the model"))
            c.execute("INSERT INTO plant_state (code, name, description, sort) VALUES (?, ?, ?, ?) "
                      "ON CONFLICT(code) DO UPDATE SET name = excluded.name, description = excluded.description, sort = excluded.sort",
                      (st["code"], st["name"], st.get("description"), st.get("sort", i)))
        for i, st in enumerate(model.get("states", [])):
            if self._guard(_("state {code}").format(code=st.get("code")), state_rec, i, st) is not SKIPPED:
                n["states"] += 1

        def es_rec(es):
            if es.get("typical"):
                eids = [r["id"] for r in self.rows("SELECT id FROM equipment WHERE typical_code = ? AND status = 'active'", (es["typical"],))]
                if not eids:
                    if self.scalar("SELECT code FROM typical WHERE code = ?", (es["typical"],)) is None:
                        raise KeyError(_("equipment_states: typical '{typical}' does not exist (load the PFD model first)").format(typical=es["typical"]))
                    self._no_instance = getattr(self, "_no_instance", set()) | {es["typical"]}      # 0.10.15: no instance yet — a warning
            else:
                eids = [self.equipment_ref(es["equipment"])]
            keys = set()
            for eid in eids:
                c.execute("DELETE FROM equipment_state WHERE equipment_id = ?", (eid,))
                for code in es.get("states", []):
                    st = self._state_id(code, False)
                    c.execute("INSERT OR IGNORE INTO equipment_state (equipment_id, state_id, status) VALUES (?, ?, ?)", (eid, st, _row_status(es)))
                    keys.add((eid, st))
            return keys
        for es in model.get("equipment_states", []):
            r = self._guard(_("equipment_states {ref}").format(ref=es.get("typical") or es.get("equipment")), es_rec, es)
            if r is SKIPPED:
                try:
                    keep_eids.update([r_["id"] for r_ in self.rows("SELECT id FROM equipment WHERE typical_code = ?", (es["typical"],))]
                                     if es.get("typical") else [self.equipment_ref(es["equipment"])])
                except (KeyError, ValueError):
                    pass
                continue
            done["equipment_state"] |= r
            n["equipment_states"] += 1

        def sp_rec(sp):
            mode = sp.get("mode", "auto")
            if mode not in SETPOINT_MODES:
                raise ValueError(_("setpoint {tag}/{state}: mode '{mode}' not in {allowed}")
                                 .format(tag=sp["tag"], state=sp["state"], mode=mode, allowed=SETPOINT_MODES))
            if mode == "cascade" and not sp.get("cascade_from"):
                raise ValueError(_("setpoint {tag}/{state}: mode cascade needs 'cascade_from' (master controller tag)")
                                 .format(tag=sp["tag"], state=sp["state"]))
            keys = set()
            for sid, ft in self._ctrl_targets_copies(sp["tag"]):
                cf = self._instance_member(sid, sp["cascade_from"], None) if sp.get("cascade_from") else None
                st = self._state_id(sp["state"], False)
                so = sp.get("starting_output")
                so_ref = str(so).strip() if ctrl_refs.is_ref(so) else None      # 0.16.52 (issue #19): a reference, worked out after the rows
                if so_ref:
                    ctrl_refs.parse(so_ref)
                c.execute("INSERT OR REPLACE INTO setpoint (sub_equipment_id, state_id, value, uom, mode, forced, starting_output, cascade_from, note, from_typical, status, "
                          "starting_output_ref) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                          (sid, st, float(sp["value"]), sp.get("uom"), mode,
                           int(bool(sp.get("forced", 0))), None if so_ref else so, cf, sp.get("note"), ft, _row_status(sp), so_ref))
                keys.add((sid, st))
            return keys

        def al_rec(a):
            if a["type"] not in ALARM_TYPES:
                raise ValueError(_("alarm {tag}/{state}: type '{type}' not in {allowed}")
                                 .format(tag=a["tag"], state=a["state"], type=a["type"], allowed=ALARM_TYPES))
            keys = set()
            for sid, ft in self._ctrl_targets_copies(a["tag"]):
                st = self._state_id(a["state"], True)
                c.execute("INSERT OR REPLACE INTO alarm (sub_equipment_id, state_id, type, value, uom, delay_s, sys_reaction, op_reaction, "
                          "time_to_react, consequences, used, note, from_typical, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                          (sid, st, a["type"],
                           None if a.get("value") is None else float(a["value"]), a.get("uom"), a.get("delay_s"),
                           a.get("sys_reaction"), a.get("op_reaction"), a.get("time_to_react"), a.get("consequences"),
                           int(bool(a.get("used", 1))), a.get("note"), ft, _row_status(a)))
                keys.add((sid, st, a["type"]))
            return keys

        def th_rec(th):
            kind = th.get("kind") or "threshold"            # 0.15.26: a parameter of a CALC — a constant, no condition
            if kind not in ("threshold", "parameter"):
                raise ValueError(_("threshold {tag}/{state}/{code}: kind '{kind}' — threshold or parameter").format(tag=th["tag"], state=th["state"], code=th["code"], kind=kind))
            if kind == "parameter":
                cond = None
            elif th.get("condition") not in CONDITIONS:
                raise ValueError(_("threshold {tag}/{state}/{code}: condition '{condition}' not in {allowed}")
                                 .format(tag=th["tag"], state=th["state"], code=th["code"], condition=th.get("condition"), allowed=CONDITIONS))
            else:
                cond = th["condition"]
            keys = set()
            for sid, ft in self._ctrl_targets_copies(th["tag"]):
                st = self._state_id(th["state"], True)
                v_ref = str(th["value"]).strip() if ctrl_refs.is_ref(th.get("value")) else None       # 0.16.52 (issue #19)
                d_ref = str(th["delay_s"]).strip() if ctrl_refs.is_ref(th.get("delay_s")) else None
                for ref in (v_ref, d_ref):
                    if ref:
                        ctrl_refs.parse(ref)
                c.execute("INSERT OR REPLACE INTO threshold (sub_equipment_id, state_id, code, kind, condition, value, uom, delay_s, action, next_state_id, note, from_typical, status, "
                          "value_ref, delay_ref) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                          (sid, st, th["code"], kind, cond, 0.0 if v_ref else float(th["value"]),
                           th.get("uom"), None if d_ref else th.get("delay_s"), th.get("action"),
                           self._state_id(th["next_state"], False) if th.get("next_state") else None, th.get("note"), ft, _row_status(th), v_ref, d_ref))
                keys.add((sid, st, th["code"]))
            return keys

        for sec, table, fn, label in (("setpoints", "setpoint", sp_rec, lambda r: _("setpoint {tag}/{state}").format(tag=r.get("tag"), state=r.get("state"))),
                                      ("alarms", "alarm", al_rec, lambda r: _("alarm {tag}/{state}/{type}").format(tag=r.get("tag"), state=r.get("state"), type=r.get("type"))),
                                      ("thresholds", "threshold", th_rec, lambda r: _("threshold {tag}/{state}/{code}").format(tag=r.get("tag"), state=r.get("state"), code=r.get("code")))):
            for row in model.get(sec, []):
                r = self._guard(label(row), fn, row)
                if r is SKIPPED:
                    protect(table, row.get("tag"))
                    continue
                done[table] |= r
                n[sec] += 1
        n["warnings"] = n.get("warnings", []) + ctrl_refs.resolve_all(self)     # 0.16.52 (issue #19): the references
        if model.get("loops"):
            n["warnings"] = n.get("warnings", []) + [_("'loops' in the control model are no longer loaded (0.10.5): pv and outputs are fields of the LOOP "
                                                       "object in the PFD model — run the 0.10.5 patch")]
        n["interlocks"], il_done, il_keep = self._load_interlocks(model.get("interlocks", []))
        n["connections"], cn_done, cn_keep = self._load_connections(model.get("connections", []))
        self.resolve_port_sources()                    # 0.15.76 (point 65): a CALC that reads a port of its typical
        if prune:    # the file is the whole control model: rows neither loaded nor protected go
            removed = []
            for r in self.rows("SELECT id, from_ref, to_ref FROM connection"):
                if r["id"] not in cn_done and (r["from_ref"], r["to_ref"]) not in cn_keep:
                    c.execute("DELETE FROM connection WHERE id = ?", (r["id"],))
            for table, cols in (("setpoint", ("sub_equipment_id", "state_id")), ("alarm", ("sub_equipment_id", "state_id", "type")),
                                ("threshold", ("sub_equipment_id", "state_id", "code"))):
                for r in self.rows(f"SELECT rowid, {', '.join(cols)} FROM {table}"):
                    if tuple(r[k] for k in cols) not in done[table] and r["sub_equipment_id"] not in keep_sids[table]:
                        c.execute(f"DELETE FROM {table} WHERE rowid = ?", (r["rowid"],))
            for r in self.rows("SELECT equipment_id, state_id FROM equipment_state"):
                if (r["equipment_id"], r["state_id"]) not in done["equipment_state"] and r["equipment_id"] not in keep_eids:
                    c.execute("DELETE FROM equipment_state WHERE equipment_id = ? AND state_id = ?", (r["equipment_id"], r["state_id"]))
            kept_ids = {r["id"] for r in self.rows("SELECT id, code FROM interlock")
                        if r["code"] in il_keep or (re.fullmatch(r"(.+)-\d+", r["code"]) and re.fullmatch(r"(.+)-\d+", r["code"])[1] in il_keep)}
            kept_ids |= {r["ref_interlock_id"] for r in self.rows("SELECT ref_interlock_id, interlock_id FROM interlock_term WHERE ref_interlock_id IS NOT NULL")
                         if r["interlock_id"] in kept_ids}          # an interlock a kept one refers to stays too
            for r in self.rows("SELECT id FROM interlock"):
                if r["id"] not in il_done and r["id"] not in kept_ids:
                    c.execute("DELETE FROM interlock_term WHERE interlock_id = ?", (r["id"],))
                    c.execute("DELETE FROM interlock WHERE id = ?", (r["id"],))
            keep = {st["code"] for st in model.get("states", [])} | {ANY_STATE}
            for st in self.rows("SELECT id, code FROM plant_state"):
                if st["code"] not in keep and not self.scalar("SELECT 1 FROM setpoint WHERE state_id = ? UNION SELECT 1 FROM alarm WHERE state_id = ? "
                                                              "UNION SELECT 1 FROM threshold WHERE state_id = ?", (st["id"],) * 3):
                    c.execute("DELETE FROM plant_state WHERE id = ?", (st["id"],)); removed.append(_("state {code}").format(code=st["code"]))
            defaults = {b["code"] for b in json.loads(BEHAVIOURS_FILE.read_text(encoding="utf-8"))["behaviours"]}
            keep = {b["code"] for b in model.get("behaviours", [])} | defaults
            for b in self.rows("SELECT code FROM behaviour WHERE code NOT IN (SELECT DISTINCT behaviour FROM sub_equipment WHERE behaviour IS NOT NULL)"):
                if b["code"] not in keep:
                    c.execute("DELETE FROM behaviour WHERE code = ?", (b["code"],)); removed.append(_("behaviour {code}").format(code=b["code"]))
            n["pruned"] = removed
        return n

    def _state_id(self, code: str, allow_any: bool) -> int:
        if code == ANY_STATE and not allow_any:
            raise ValueError(_("state '*' (every state) is allowed for alarms and thresholds only"))
        return self._id("plant_state", code)

    def _term_object(self, target_sid: int, ref: str) -> int:
        """Object of an interlock term: 'TYPICAL.role' -> the object of the target's own instance (the target must be in that
        typical); a real tag -> that object, instance objects included (cross-instance logic like 'any feed pump running'
        has no typical-level expression)."""
        if ROLE_REF_RE.match(ref or ""):
            return self._instance_member(target_sid, ref, None)
        return self.sub_equipment_id(ref)

    # ------------------------------------------------------------- signal / power connections (0.11.11)
    CONNECTION_END_RE = re.compile(r"^(?P<obj>[A-Z0-9][A-Za-z0-9_.-]*):(?P<part>[A-Za-z0-9_./ -]+)$")

    def connection_end(self, ref: str) -> dict:
        """'TAG:component' | 'TYPICAL.role:component' | 'TERMINAL:channel' -> {kind: signal|electrical, sid?, component?, terminal_id?,
        channel?, direction?, targets: [(sid, from_typical)]} — the component by name or by catalog role, kind signal / electrical."""
        m = self.CONNECTION_END_RE.match((ref or "").strip())
        if not m:
            raise ValueError(_("'{ref}': write TAG:component or TERMINAL:channel").format(ref=ref))
        obj, part = m["obj"], m["part"].strip()
        port = self._port_connection_end(obj, part)                # 0.15.39: a signal / power port of a typical or of an instance
        if port is not None:
            return port
        t = self.rows("SELECT id, kind, code FROM terminal WHERE code = ?", (obj,))
        if t:
            if t[0]["kind"] not in ("control", "electrical"):
                raise ValueError(_("{code} is a {kind} terminal: signals go to a control terminal (PLC), power to an electrical one (MCC)")
                                 .format(code=obj, kind=t[0]["kind"]))
            return {"kind": "signal" if t[0]["kind"] == "control" else "electrical", "terminal_id": t[0]["id"], "channel": part, "direction": "bidir",
                    "targets": [], "ref": f"{obj}:{part}"}
        if ROLE_REF_RE.match(obj):
            targets = self.ctrl_targets(obj)
            if not targets:
                return {"kind": None, "targets": [], "ref": ref, "pending": True}
        else:
            targets = [(self.sub_equipment_id(obj), 0)]     # a real tag, an object of an instance included: a channel is per instance
        sid0 = targets[0][0]
        co = self.rows("SELECT * FROM component WHERE sub_equipment_id = ? AND (name = ? OR role = ?) AND kind IN ('signal', 'electrical')", (sid0, part, part))
        if not co:
            raise KeyError(_("{obj} has no signal / electrical component '{part}' (name or role) — add it in the item form").format(obj=obj, part=part))
        return {"kind": co[0]["kind"], "component": co[0]["name"], "role": co[0]["role"], "direction": co[0]["direction"], "targets": targets,
                "ref": f"{obj}:{co[0]['name']}", "typical": bool(ROLE_REF_RE.match(obj))}

    def _port_connection_end(self, obj: str, part: str) -> dict | None:
        """0.15.39: 'TYPICAL.port:CODE' — a signal or power port seen from inside the typical (expanded on every instance, like
        TYPICAL.role) — or '<instance id>:CODE' — the same port seen from outside, on one instance. Its kind is the kind of the port
        (signal -> signal, power -> electrical); inside, a port 'out' takes the signal (an input), outside it gives it. None: not a port."""
        pm = re.match(r"^([A-Z][A-Z0-9_]*)\.port$", obj)
        if not pm and not obj.isdigit():
            return None
        flip = {"in": "out", "out": "in"}
        if pm:
            typ = pm[1]
            r = self.rows("SELECT direction, kind FROM typical_port WHERE typical_code = ? AND code = ?", (typ, part))
            if not r:
                raise KeyError(_("{obj}:{part}: the typical {typical} has no port '{part}'").format(obj=obj, part=part, typical=typ))
            if r[0]["kind"] not in ("signal", "power"):
                raise ValueError(_("{obj}:{part}: a {kind} port carries a line, not a signal or power connection — give the port the kind signal or power").format(obj=obj, part=part, kind=r[0]["kind"]))
            eids = [x["id"] for x in self.rows("SELECT id FROM equipment WHERE typical_code = ? AND status = 'active' ORDER BY n, id", (typ,))]
            if not eids:
                return {"kind": None, "targets": [], "ref": f"{obj}:{part}", "pending": True}
            return {"kind": "signal" if r[0]["kind"] == "signal" else "electrical", "direction": flip.get(r[0]["direction"], "bidir"),
                    "targets": [(None, 1)] * len(eids), "port_refs": [f"{e}:{part}" for e in eids], "ref": f"{obj}:{part}", "typical": True, "port": True}
        r = self.rows("SELECT tp.direction, tp.kind FROM equipment e JOIN typical_port tp ON tp.typical_code = e.typical_code "
                      "WHERE e.id = ? AND e.status = 'active' AND tp.code = ?", (int(obj), part))
        if not r:
            raise KeyError(_("equipment #{id} has no port '{port}' (ports belong to the instances of a typical)").format(id=obj, port=part))
        if r[0]["kind"] not in ("signal", "power"):
            raise ValueError(_("{obj}:{part}: a {kind} port carries a line, not a signal or power connection — give the port the kind signal or power").format(obj=obj, part=part, kind=r[0]["kind"]))
        return {"kind": "signal" if r[0]["kind"] == "signal" else "electrical", "direction": r[0]["direction"], "targets": [(None, 0)],
                "port_refs": [f"{obj}:{part}"], "ref": f"{obj}:{part}", "port": True}

    def _load_connections(self, items: list) -> tuple[int, set, set]:
        """Signal and power connections of the control model (0.11.11). A 'TYPICAL.role:component' end is expanded per instance only when
        the other end is in the same typical (a PLC channel is per instance: write those rows per tag). Returns (loaded, ids, refs skipped)."""
        c = self.con
        done, keep, n = set(), set(), 0
        try:
            c.execute("DELETE FROM connection WHERE rule IS NOT NULL")     # 0.15.78: the rows of the rules are made again below
        except sqlite3.OperationalError:
            pass

        def one(rec):
            a, b = self.connection_end(rec.get("from", "")), self.connection_end(rec.get("to", ""))
            if a.get("pending") or b.get("pending"):
                return 0                                   # typical without instances yet: the row stays in the file
            if a["kind"] != b["kind"]:
                # one exception: a signal component on an electrical terminal (motor thermistor to the PTC relay of the MCC) — kind stays 'signal'
                term, comp = (a, b) if a.get("terminal_id") else (b, a)
                if not (term.get("terminal_id") and term["kind"] == "electrical" and comp.get("component") and comp["kind"] == "signal"):
                    raise ValueError(_("{frm} -> {to}: a {ka} end and a {kb} end — signals connect to signals / a control terminal (or a board), power to power / an electrical terminal")
                                     .format(frm=a["ref"], to=b["ref"], ka=a["kind"], kb=b["kind"]))
            kind = a["kind"] if a.get("component") else b["kind"]
            if a.get("port") and b.get("port") and (a.get("typical") or b.get("typical")):
                raise ValueError(_("{frm} -> {to}: two ports of the typical — one end must be a component of an object of the typical").format(frm=a["ref"], to=b["ref"]))
            if a.get("terminal_id") and b.get("terminal_id"):
                raise ValueError(_("{frm} -> {to}: two terminals — one end must be a component of an item").format(frm=a["ref"], to=b["ref"]))
            if a.get("direction") == b.get("direction") and a.get("direction") in ("in", "out"):
                raise ValueError(_("{frm} -> {to}: both ends are '{d}' — a signal goes from an output to an input").format(frm=a["ref"], to=b["ref"], d=a["direction"]))
            ta, tb = a.get("typical"), b.get("typical")
            if ta or tb:
                if not (ta and tb) or len(a["targets"]) != len(b["targets"]):
                    raise ValueError(_("{frm} -> {to}: a TYPICAL.role end needs the other end in the same typical (a channel is per instance: write the row with the tag)")
                                     .format(frm=a["ref"], to=b["ref"]))
                pairs = list(zip(a["targets"], b["targets"]))
            else:
                pairs = [((a["targets"][0] if a["targets"] else (None, 0)), (b["targets"][0] if b["targets"] else (None, 0)))]
            written = 0
            for k, ((sa, fa), (sb, fb)) in enumerate(pairs):
                fref = self.tag(sa) + ":" + a["component"] if sa is not None else (a["port_refs"][k] if a.get("port_refs") else a["ref"])
                tref = self.tag(sb) + ":" + b["component"] if sb is not None else (b["port_refs"][k] if b.get("port_refs") else b["ref"])
                c.execute("INSERT INTO connection (kind, from_ref, to_ref, from_sub_equipment_id, from_component, from_terminal_id, from_channel, "
                          "to_sub_equipment_id, to_component, to_terminal_id, to_channel, type, cable, note, from_typical) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                          "ON CONFLICT(from_ref, to_ref) DO UPDATE SET kind = excluded.kind, from_sub_equipment_id = excluded.from_sub_equipment_id, "
                          "from_component = excluded.from_component, from_terminal_id = excluded.from_terminal_id, from_channel = excluded.from_channel, "
                          "to_sub_equipment_id = excluded.to_sub_equipment_id, to_component = excluded.to_component, to_terminal_id = excluded.to_terminal_id, "
                          "to_channel = excluded.to_channel, type = excluded.type, cable = excluded.cable, note = excluded.note, from_typical = excluded.from_typical",
                          (kind, fref, tref, sa, a.get("component"), a.get("terminal_id"), a.get("channel"), sb, b.get("component"), b.get("terminal_id"), b.get("channel"),
                           (rec.get("type") or "").strip() or None, (rec.get("cable") or "").strip() or None, (rec.get("note") or "").strip() or None, int(bool(fa or fb))))
                done.add(self.scalar("SELECT id FROM connection WHERE from_ref = ? AND to_ref = ?", (fref, tref)))
                written += 1
            return written

        for rec in items:
            r = self._guard(_("connection {frm} -> {to}").format(frm=rec.get("from", "?"), to=rec.get("to", "?")), one, rec)
            if r is SKIPPED:
                keep.add((str(rec.get("from", "")), str(rec.get("to", ""))))
            else:
                n += r
        for rec, rule, ref in self._port_rule_rows():          # 0.15.78 (point 65): the rules of the ports, on every instance
            r = self._guard(_("rule of the port {port}: {frm} -> {to}").format(port=rule, frm=rec["from"], to=rec["to"]), one, rec)
            if r is not SKIPPED:
                n += r
                c.execute("UPDATE connection SET rule = ? WHERE from_typical = 0 AND (from_ref = ? OR to_ref = ?)", (rule, ref, ref))
        return n, done, keep

    def _port_rule_rows(self) -> list[tuple[dict, str, str]]:
        """0.15.78 (point 65; decision 1: a rule
        that follows the instances, the future ones too): the connections the rules of the ports make — for a rule same_source, one
        connection source -> <instance id>:PORT (the other way for a port 'out') on every active instance of the typical, except where a
        connection written by hand already ends at that port (the hand wins). [(record, 'TYPICAL.PORT', '<id>:PORT')]."""
        out = []
        try:
            ports = self.rows("SELECT typical_code, code, direction, rule FROM typical_port WHERE rule IS NOT NULL ORDER BY typical_code, sort, code")
        except sqlite3.OperationalError:
            return out
        for p in ports:
            try:
                rule = json.loads(p["rule"])
            except ValueError:
                continue
            if rule.get("mode") != "same_source" or not str(rule.get("source") or "").strip():
                continue
            for e in self.rows("SELECT id FROM equipment WHERE typical_code = ? AND status = 'active' ORDER BY n, id", (p["typical_code"],)):
                ref = f"{e['id']}:{p['code']}"
                if self.scalar("SELECT 1 FROM connection WHERE rule IS NULL AND from_typical = 0 AND (from_ref = ? OR to_ref = ?)", (ref, ref)):
                    continue
                src = str(rule["source"]).strip()
                rec = {"from": ref, "to": src} if p["direction"] == "out" else {"from": src, "to": ref}
                if rule.get("type"):
                    rec["type"] = rule["type"]
                out.append((rec, f"{p['typical_code']}.{p['code']}", ref))
        return out

    def apply_port_rules(self) -> None:
        """0.15.78: the connections of the rules of the ports made again (after a Load of the PFD model: instances and rules may have
        changed), and the sources that read the ports resolved again."""
        self._load_connections([])
        self.resolve_port_sources()

    def _load_interlocks(self, items: list) -> tuple[int, set, set]:
        """Interlocks (0.10): two passes — rows first (so an interlock can be a term of another), then the terms.
        The target decides the expansion: a TYPICAL.role target gives one interlock per instance (code + '-n',
        from_typical = 1) whose TYPICAL.role terms resolve inside the same instance; real tags are external objects.
        0.11.6: each interlock in a savepoint — a wrong one is reported and keeps its previous version (row and logic).
        Returns (interlocks loaded, ids loaded, codes skipped)."""
        from . import interlock_logic as L
        c = self.con
        codes, rows, done, keep = set(), [], set(), set()   # rows: (interlock id, target sid, parsed groups, typical code or None, instance n, new?, code)

        def row_rec(i, il):
            code = il.get("code") or ""
            if not L.INTERLOCK_CODE_RE.match(code):
                raise ValueError(_("interlock '{code}': the code must be IL- followed by uppercase letters, digits, _ or -").format(code=code))
            if code in codes:
                raise ValueError(_("interlock {code}: code twice").format(code=code))
            codes.add(code)
            kind = il.get("kind", "interlock")
            if kind not in INTERLOCK_KINDS:
                raise ValueError(_("interlock {code}: kind '{kind}' not in {allowed}").format(code=code, kind=kind, allowed=INTERLOCK_KINDS))
            reset = il.get("reset") or INTERLOCK_RESET_DEFAULT[kind]
            if reset not in ("auto", "manual"):
                raise ValueError(_("interlock {code}: reset must be auto or manual").format(code=code))
            safe = il.get("safe_state", "off")
            if safe not in ("off", "on"):
                raise ValueError(_("interlock {code}: safe_state must be off or on").format(code=code))
            if il.get("states"):
                raise ValueError(_("interlock {code}: 'states' is not allowed — an interlock holds in every plant state "
                                   "(a plant state can be a term: state:RUN)").format(code=code))
            try:
                groups = L.parse(il.get("logic", ""))
            except L.LogicError as e:
                raise ValueError(_("interlock {code}: {message}").format(code=code, message=e)) from None
            out = []
            for sid, ft in self.ctrl_targets(il["target"]):
                typ, inst_n = (self.rows("SELECT e.typical_code, e.n FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id WHERE se.id = ?", (sid,))[0]
                               if ft else (None, None))
                full = f"{code}-{inst_n}" if ft else code
                vals = (sid, kind, safe, il.get("delay_s"), reset, il.get("description"), il.get("note"), ft, i, _row_status(il))
                old = self.scalar("SELECT id FROM interlock WHERE code = ?", (full,))
                if old is not None:               # 0.10.15: the row is updated (same id: IL-x terms of others stay valid)
                    c.execute("UPDATE interlock SET target_id = ?, kind = ?, safe_state = ?, delay_s = ?, reset = ?, description = ?, note = ?, "
                              "from_typical = ?, sort = ?, status = ? WHERE id = ?", vals + (old,))
                    out.append((old, sid, groups, typ, inst_n, False, code))
                    continue
                c.execute("INSERT INTO interlock (code, target_id, kind, safe_state, delay_s, reset, description, note, from_typical, sort, status) "
                          "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (full,) + vals)
                out.append((self.scalar("SELECT last_insert_rowid()"), sid, groups, typ, inst_n, True, code))
            return out
        for i, il in enumerate(items):
            r = self._guard(_("interlock {code}").format(code=il.get("code")), row_rec, i, il)
            if r is SKIPPED:
                keep.add(il.get("code"))
                continue
            rows += r

        def terms_rec(iid, sid, groups, typ, inst_n):
            c.execute("DELETE FROM interlock_term WHERE interlock_id = ?", (iid,))
            for g, group in enumerate(groups):
                for t, term in enumerate(group):
                    oid = state_id = ref_il = None
                    if term.kind == "state":
                        state_id = self._state_id(term.obj, False)
                    elif term.kind == "interlock":
                        ref_il = self.scalar("SELECT id FROM interlock WHERE code = ?", (f"{term.obj}-{inst_n}" if typ else term.obj,)) \
                            or self.scalar("SELECT id FROM interlock WHERE code = ?", (term.obj,))
                        if ref_il is None:
                            raise KeyError(_("interlock term '{ref}': interlock not found").format(ref=term.ref))
                        if ref_il == iid:
                            raise ValueError(_("interlock {code} refers to itself").format(code=self.scalar("SELECT code FROM interlock WHERE id = ?", (iid,))))
                    else:
                        oid = self._term_object(sid, term.obj)
                    c.execute("INSERT INTO interlock_term (interlock_id, group_no, term_no, neg, ref_kind, sub_equipment_id, ref_code, state_id, ref_interlock_id) "
                              "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (iid, g, t, int(term.neg), term.kind, oid, term.code, state_id, ref_il))
        for iid, sid, groups, typ, inst_n, new, code in rows:
            label = _("interlock {code}").format(code=self.scalar("SELECT code FROM interlock WHERE id = ?", (iid,)))
            if self._guard(label, terms_rec, iid, sid, groups, typ, inst_n) is SKIPPED:
                if new:                           # a new interlock with a wrong logic is not written at all
                    c.execute("DELETE FROM interlock WHERE id = ?", (iid,))
                keep.add(code)                    # an existing one keeps its previous logic
                continue
            done.add(iid)
        return len(items) - len(keep), done, keep

    # ------------------------------------------------------------ TEAM level
    def _load_team(self, model: dict, prune: bool) -> dict:
        """Team model (level TEAM, 00_management/team_model.json) — users and the RASCI matrix on the PDP deliverables.

        users: [{code, name, initials?, email?, organisation?, active?}]
        rasci: [{deliverable: PDP id, R?: [code...] | code, A?: ..., S?: ..., C?: ..., I?: ...}]   (the same person may be R and A)
        With --prune the file is the whole team: users and rows not in it are removed.
        0.11.8: one user or one rasci row with an error is skipped (the database keeps its previous rows), the rest is loaded.
        """
        c = self.con
        n = {"users": 0, "rasci": 0}
        warnings = []
        deliverables = {d["id"] for d in json.loads((PKG_DIR / "pdp" / "pdp_template.json").read_text(encoding="utf-8"))["deliverables"]}
        before = {(r["deliverable"], r["user_code"], r["role"]) for r in self.rows("SELECT deliverable, user_code, role FROM rasci")}
        done, keep_del = set(), set()

        def one_user(i, u):
            code = u.get("code") or ""
            if not re.match(r"^[a-z][a-z0-9_.-]*$", code):
                raise ValueError(_("user '{code}': code must be lowercase (letters, digits, _ . -)").format(code=code))
            c.execute("INSERT INTO project_user (code, name, initials, email, organisation, active, sort) VALUES (?, ?, ?, ?, ?, ?, ?) "
                      "ON CONFLICT(code) DO UPDATE SET name = excluded.name, initials = excluded.initials, email = excluded.email, "
                      "organisation = excluded.organisation, active = excluded.active, sort = excluded.sort",
                      (code, u["name"], u.get("initials") or "".join(w[0] for w in u["name"].split()).upper(), u.get("email"),
                       u.get("organisation"), int(bool(u.get("active", 1))), u.get("sort", i)))

        def one_row(row):
            did = row.get("deliverable") or ""
            if did not in deliverables:
                warnings.append(_("rasci: deliverable '{id}' is not in the PDP template (pdp_template.json)").format(id=did))
            written = set()
            for role in RASCI_ROLES:
                users = row.get(role) or []
                users = [users] if isinstance(users, str) else list(users)
                for ucode in users:
                    if self.scalar("SELECT code FROM project_user WHERE code = ?", (ucode,)) is None:
                        raise KeyError(_("rasci {id}: user '{user}' not in 'users'").format(id=did, user=ucode))
                    c.execute("INSERT OR REPLACE INTO rasci (deliverable, user_code, role) VALUES (?, ?, ?)", (did, ucode, role))
                    written.add((did, ucode, role))
            if "A" in row and len([row["A"]] if isinstance(row["A"], str) else row["A"]) > 1:
                warnings.append(_("rasci {id}: more than one Accountable").format(id=did))
            return written

        for i, u in enumerate(model.get("users", [])):
            if self._guard(_("user {code}").format(code=u.get("code") or f"#{i + 1}"), one_user, i, u) is not SKIPPED:
                n["users"] += 1
        for row in model.get("rasci", []):
            r = self._guard("", one_row, row)
            if r is SKIPPED:
                keep_del.add(row.get("deliverable") or "")      # its previous rows stay
            else:
                done |= r
                n["rasci"] += len(r)
        if prune:
            for did, ucode, role in before - done:              # per key: rows of a skipped deliverable are kept
                if did not in keep_del:
                    c.execute("DELETE FROM rasci WHERE deliverable = ? AND user_code = ? AND role = ?", (did, ucode, role))
            keep = {u.get("code") for u in model.get("users", [])}
            removed = []
            for u in self.rows("SELECT code FROM project_user"):
                if u["code"] not in keep:
                    c.execute("DELETE FROM project_user WHERE code = ?", (u["code"],)); removed.append(_("user {code}").format(code=u["code"]))
            n["pruned"] = removed
        if warnings:
            n["warnings"] = warnings
        return n

    # ------------------------------------------------------------- BAL level
    def _load_bal(self, model: dict, prune: bool) -> dict:
        """Balance model (level BAL) — recorded values, loaded AFTER the PFD (streams by number, equipment by id).

        cases:        [{code, name, description?, sort?}]                       the operating cases (only here)
        properties?:  [{code, name?, uom?, sort?}]                              project additions / uom overrides
        substances?:  [{code, name?, sort?}]                                    components for the compositions
        streams:      {NUMBER: {CASE: {property: value | [value, source], ..., composition?: {SUBSTANCE: fraction | [fraction, source]}}}}
        consumptions: {EQUIPMENT_ID: {CASE: {UTILITY: value | [value, source]}}}
        value sources: BOD | calc | assumption (consumptions also vendor); default calc.
        With --prune (the normal way) the file is the whole balance: cases, substances, project properties,
        values, compositions and consumptions not in the file are removed.
        0.11.8: a case, property, substance, one stream (all its cases) or one equipment's consumptions with an
        error is skipped — the database keeps its previous values — and the rest is loaded.
        """
        c = self.con
        n = {k: 0 for k in ("cases", "properties", "substances", "stream_values", "compositions", "consumptions")}
        warnings = []
        base = {p["code"]: p for p in json.loads(PROPERTIES_FILE.read_text(encoding="utf-8"))["properties"]}

        def one_case(i, oc):
            c.execute("INSERT INTO operating_case (code, name, description, sort) VALUES (?, ?, ?, ?) "
                      "ON CONFLICT(code) DO UPDATE SET name = excluded.name, description = excluded.description, sort = excluded.sort",
                      (oc["code"], oc["name"], oc.get("description"), oc.get("sort", i)))

        def one_property(i, pr):
            code = pr["code"]
            if not ROLE_RE.match(code):
                raise ValueError(_("property '{code}': lowercase letters, digits and _ only").format(code=code))
            b = base.get(code, {})
            c.execute("INSERT OR REPLACE INTO stream_property (code, name, uom, project, sort) VALUES (?, ?, ?, 1, ?)",
                      (code, pr.get("name") or b.get("name") or code, pr.get("uom", b.get("uom", "")) or "", pr.get("sort", b.get("sort", 1000 + i))))

        def one_substance(i, su):
            c.execute("INSERT INTO substance (code, name, sort) VALUES (?, ?, ?) "
                      "ON CONFLICT(code) DO UPDATE SET name = excluded.name, sort = excluded.sort",
                      (su["code"], su.get("name", su["code"]), su.get("sort", i)))

        for i, oc in enumerate(model.get("cases", [])):
            if self._guard(_("case {code}").format(code=oc.get("code") or f"#{i + 1}"), one_case, i, oc) is not SKIPPED:
                n["cases"] += 1
        for i, pr in enumerate(model.get("properties", [])):
            if self._guard(_("property {code}").format(code=pr.get("code") or f"#{i + 1}"), one_property, i, pr) is not SKIPPED:
                n["properties"] += 1
        for i, su in enumerate(model.get("substances", [])):
            if self._guard(_("substance {code}").format(code=su.get("code") or f"#{i + 1}"), one_substance, i, su) is not SKIPPED:
                n["substances"] += 1
        uoms = {r["code"]: r["uom"] for r in self.rows("SELECT code, uom FROM stream_property")}
        before_v = {(r["stream_id"], r["case_id"], r["property"]) for r in self.rows("SELECT stream_id, case_id, property FROM stream_value")}
        before_c = {(r["stream_id"], r["case_id"], r["substance_id"]) for r in self.rows("SELECT stream_id, case_id, substance_id FROM stream_composition")}
        before_u = {(r["equipment_id"], r["case_id"], r["utility_id"]) for r in self.rows("SELECT equipment_id, case_id, utility_id FROM utility_consumption")}
        done_v, done_c, done_u, keep_sids, keep_eids = set(), set(), set(), set(), set()

        def split(spec, allowed, what):
            if isinstance(spec, list):
                value, source = (list(spec) + [None])[:2]
            else:
                value, source = spec, None
            source = source or "calc"
            if source not in allowed:
                raise ValueError(_("{what}: source '{source}' not in {allowed}").format(what=what, source=source, allowed=allowed))
            return value, source

        def one_stream(number, cases):
            sid = self.stream_id(number, "PFD")
            wv, wc = set(), set()
            for case, props in (cases or {}).items():
                cid = self._id("operating_case", case)
                for prop, spec in (props or {}).items():
                    if prop == "composition":
                        for sub, cspec in (spec or {}).items():
                            frac, source = split(cspec, VALUE_SOURCES, _("stream {number}/{case} composition {substance}")
                                                                       .format(number=number, case=case, substance=sub))
                            subid = self._id("substance", sub)
                            c.execute("INSERT OR REPLACE INTO stream_composition (stream_id, case_id, substance_id, mass_fraction, source) VALUES (?, ?, ?, ?, ?)",
                                      (sid, cid, subid, float(frac), source))
                            wc.add((sid, cid, subid))
                        continue
                    if prop not in uoms:
                        raise KeyError(_("stream {number}/{case}: property '{property}' not in stream_property (base catalog or the model's 'properties')")
                                       .format(number=number, case=case, property=prop))
                    value, source = split(spec, VALUE_SOURCES, _("stream {number}/{case} {property}").format(number=number, case=case, property=prop))
                    if value is None or value == "":
                        continue
                    c.execute("INSERT OR REPLACE INTO stream_value (stream_id, case_id, property, value, uom, source) VALUES (?, ?, ?, ?, ?, ?)",
                              (sid, cid, prop, str(value), uoms[prop], source))
                    wv.add((sid, cid, prop))
            return sid, wv, wc

        def one_equipment(eref, cases):
            try:
                eid = self.equipment_ref(eref)
            except KeyError as e:                    # 0.15.45: consumptions left behind by an equipment deleted before 0.15.19
                gone = str(eref).isdigit() and self.scalar("SELECT status FROM equipment WHERE id = ?", (int(eref),)) not in (None, "active")
                if not gone:
                    raise
                name = self.scalar("SELECT name FROM equipment WHERE id = ?", (int(eref),)) or ""
                raise KeyError(_("equipment id {id} ({name}) is deleted, but its consumptions are still in the balance model — "
                                 "Status › Clean orphans takes them out (into the trash), or Restore the equipment")
                               .format(id=eref, name=name)) from e
            wu = set()
            for case, utils in (cases or {}).items():
                for ucode, spec in (utils or {}).items():
                    value, source = split(spec, CONSUMPTION_SOURCES, _("equipment {id}/{case} {utility}").format(id=eref, case=case, utility=ucode))
                    if value is None or value == "":
                        continue
                    self.set_consumption(eid, case, ucode, float(value), source)
                    wu.add((eid, self._id("operating_case", case), self._id("utility", ucode)))
            return eid, wu

        for number, cases in (model.get("streams") or {}).items():
            r = self._guard(_("stream {number}").format(number=number), one_stream, number, cases)
            if r is SKIPPED:
                try:
                    keep_sids.add(self.stream_id(number, "PFD"))     # its previous values stay
                except (KeyError, ValueError):
                    pass
            else:
                done_v |= r[1]; done_c |= r[2]
                n["stream_values"] += len(r[1]); n["compositions"] += len(r[2])
        for eref, cases in (model.get("consumptions") or {}).items():
            r = self._guard(_("equipment {id}").format(id=eref), one_equipment, eref, cases)
            if r is SKIPPED:
                try:
                    keep_eids.add(self.equipment_ref(eref))
                except (KeyError, ValueError):
                    pass
            else:
                done_u |= r[1]
                n["consumptions"] += len(r[1])
        stale_v = sorted(k for k in before_v - done_v if k[0] not in keep_sids)       # 0.16.62 (#38): in the database, not in the file
        stale_c = sorted(k for k in before_c - done_c if k[0] not in keep_sids)
        stale_u = sorted(k for k in before_u - done_u if k[1] is not None and k[0] not in keep_eids)
        stale = self._bal_stale_text(stale_v, stale_c, stale_u)
        if not prune and stale:
            warnings.append(_("{n} value(s) of the balance are in the database and not in the file ({sample}) — Load with prune to remove them "
                              "(the Dashboard Load does)").format(n=len(stale_v) + len(stale_c) + len(stale_u), sample="; ".join(stale[:4]) + (" …" if len(stale) > 4 else "")))
            c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('bal_stale', ?)",
                      (json.dumps({"n": len(stale_v) + len(stale_c) + len(stale_u), "sample": stale[:6]}),))
        else:
            c.execute("DELETE FROM meta WHERE key = 'bal_stale'")
        if prune:                                                  # per key (0.11.8): the values of a skipped stream / equipment are kept
            for sid, cid, prop in stale_v:
                c.execute("DELETE FROM stream_value WHERE stream_id = ? AND case_id = ? AND property = ?", (sid, cid, prop))
            for sid, cid, subid in stale_c:
                c.execute("DELETE FROM stream_composition WHERE stream_id = ? AND case_id = ? AND substance_id = ?", (sid, cid, subid))
            for eid, cid, uid in stale_u:
                c.execute("DELETE FROM utility_consumption WHERE equipment_id = ? AND case_id = ? AND utility_id = ?", (eid, cid, uid))
            removed = list(stale)                                  # 0.16.62 (#38): the report says which values went
            keep = {oc.get("code") for oc in model.get("cases", [])}
            c.execute("UPDATE diagram SET case_id = NULL")     # unused since 0.9
            for oc in self.rows("SELECT id, code FROM operating_case"):
                if oc["code"] not in keep:
                    c.execute("DELETE FROM operating_case WHERE id = ?", (oc["id"],)); removed.append(_("case {code}").format(code=oc["code"]))
            keep = {su.get("code") for su in model.get("substances", [])}
            for su in self.rows("SELECT id, code FROM substance"):
                if su["code"] not in keep:
                    c.execute("DELETE FROM substance WHERE id = ?", (su["id"],)); removed.append(_("substance {code}").format(code=su["code"]))
            keep = {pr.get("code") for pr in model.get("properties", [])}
            for pr in self.rows("SELECT code FROM stream_property WHERE project = 1"):
                if pr["code"] not in keep:
                    if pr["code"] in base:      # back to the catalog definition
                        b = base[pr["code"]]
                        c.execute("UPDATE stream_property SET name = ?, uom = ?, project = 0, sort = ? WHERE code = ?", (b["name"], b.get("uom", ""), b.get("sort", 0), pr["code"]))
                    else:
                        c.execute("DELETE FROM stream_property WHERE code = ?", (pr["code"],))
                    removed.append(_("property {code}").format(code=pr["code"]))
            n["pruned"] = removed
        if warnings:
            n["warnings"] = warnings
        return n

    def _uncommanded(self) -> list[str]:
        """0.16.62 (#46): the outputs of the loops and the targets of the interlocks that nothing commands: neither they nor a motor or drive
        that moves them (drives, also in a chain VSD → MO → machine) has a control_signal component — when one of them could have it."""
        rows = self.rows("SELECT DISTINCT se.id, t.tag15p, se.class_code FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                         "WHERE se.status = 'active' AND (se.id IN (SELECT sub_equipment_id FROM loop_output) OR se.id IN (SELECT target_id FROM interlock)) "
                         "ORDER BY t.tag15p")
        if not rows:
            return []
        drivers: dict[int, list[tuple[int, str]]] = {}
        for d in self.con.execute("SELECT id, class_code, drives_id FROM sub_equipment WHERE drives_id IS NOT NULL AND status = 'active'"):
            drivers.setdefault(d[2], []).append((d[0], d[1]))
        with_signal = {r[0] for r in self.con.execute("SELECT DISTINCT sub_equipment_id FROM component WHERE role = 'control_signal'")}
        offers: dict[str, bool] = {}

        def offered(cls):
            if cls not in offers:
                offers[cls] = any(rule["role"] == "control_signal" for rule in self.component_rules(cls or ""))
            return offers[cls]
        out = []
        for r in rows:
            chain, todo, seen = [(r["id"], r["class_code"])], [r["id"]], {r["id"]}
            while todo:
                for d in drivers.get(todo.pop(), []):
                    if d[0] not in seen:
                        seen.add(d[0]); chain.append(d); todo.append(d[0])
            if any(i in with_signal for i, _c in chain):
                continue
            if any(offered(c) for _i, c in chain):
                out.append(r["tag15p"])
        return out

    def _no_start_command(self) -> list[str]:
        """0.17.6 (issue #54): the motors started direct on line — fed from a board (a power connection), no VSD drives them, no connected
        control_signal — whose machine (or the object it is mounted on) has an ON/OFF setpoint in some state: their start command misses from
        the I/O list. A machine that a loop or an interlock commands is left to _uncommanded."""
        out = []
        for r in self.rows(
                "SELECT t.tag15p, m.id, mm.id AS machine, mm.mounted_on_id AS host FROM sub_equipment m JOIN v_tag t ON t.sub_equipment_id = m.id "
                "JOIN sub_equipment mm ON mm.id = m.drives_id "
                "WHERE m.class_code = 'MO' AND m.status = 'active' AND mm.status = 'active' "
                "AND EXISTS (SELECT 1 FROM connection c WHERE c.kind = 'electrical' AND (c.from_sub_equipment_id = m.id OR c.to_sub_equipment_id = m.id)) "
                "AND NOT EXISTS (SELECT 1 FROM sub_equipment v WHERE v.drives_id = m.id AND v.class_code = 'VSD' AND v.status = 'active') "
                "ORDER BY t.tag15p"):
            ids = [i for i in (r["machine"], r["host"]) if i]
            q = ",".join("?" * len(ids))
            if not self.scalar(f"SELECT 1 FROM setpoint WHERE uom = 'ONOFF' AND sub_equipment_id IN ({q}) LIMIT 1", ids):
                continue
            if self.scalar(f"SELECT 1 FROM loop_output WHERE sub_equipment_id IN (?, {q}) LIMIT 1", (r["id"], *ids)) or \
                    self.scalar(f"SELECT 1 FROM interlock WHERE target_id IN (?, {q}) LIMIT 1", (r["id"], *ids)):
                continue
            signals = [x[0] for x in self.con.execute("SELECT name FROM component WHERE sub_equipment_id = ? AND role = 'control_signal'", (r["id"],))]
            wired = any(self.scalar("SELECT 1 FROM connection WHERE kind = 'signal' AND ((from_sub_equipment_id = ? AND from_component = ?) "
                                    "OR (to_sub_equipment_id = ? AND to_component = ?)) LIMIT 1", (r["id"], n, r["id"], n)) for n in signals)
            if not wired:
                out.append(r["tag15p"])
        return out

    def _bal_stale_text(self, values, comps, cons) -> list[str]:
        """0.16.62 (#38): values of the balance named for a person, one entry per stream or equipment: 'stream 0012: N/flow, N/temperature',
        'equipment 19 (Dryer): N/EL, N/CW'."""
        case = {r[0]: r[1] for r in self.con.execute("SELECT id, code FROM operating_case")}
        out: dict[str, list[str]] = {}
        names = {r[0]: r[1] for r in self.con.execute("SELECT id, number FROM stream")}
        for sid, cid, prop in values:
            out.setdefault(_("stream {number}").format(number=names.get(sid, sid)), []).append(f"{case.get(cid, cid)}/{prop}")
        subs = {r[0]: r[1] for r in self.con.execute("SELECT id, code FROM substance")}
        for sid, cid, subid in comps:
            out.setdefault(_("stream {number}").format(number=names.get(sid, sid)), []).append(f"{case.get(cid, cid)}/{subs.get(subid, subid)}")
        eq = {r[0]: r[1] for r in self.con.execute("SELECT id, name FROM equipment")}
        util = {r[0]: r[1] for r in self.con.execute("SELECT id, code FROM utility")}
        for eid, cid, uid in cons:
            out.setdefault(_("equipment {id} ({name}) consumption").format(id=eid, name=eq.get(eid, "?")), []).append(f"{case.get(cid, cid)}/{util.get(uid, uid)}")
        return [f"{k}: {', '.join(v)}" for k, v in out.items()]

    def _prune(self, model: dict, level: str) -> list[str]:
        """Remove what is absent from the model — only within the model's level.

        Streams of this level: deleted. PFD tagged items: soft-deleted (tag retired).
        Terminals and units: deleted only if absent from the model AND no longer used anywhere.
        """
        removed, c = [], self.con
        keep = {s["number"] for s in model.get("streams", [])}
        for s in self.rows("SELECT id, number FROM stream WHERE level = ?", (level,)):
            if s["number"] not in keep:
                c.execute("DELETE FROM stream WHERE id = ?", (s["id"],)); removed.append(_("{level} stream {number}").format(level=level, number=s["number"]))

        if level == "PFD":
            keep_eq = {int(e["id"]) for e in model.get("equipment", []) if e.get("id") is not None}
            for r in self.rows("SELECT id, name FROM equipment WHERE status = 'active'"):
                if r["id"] not in keep_eq:
                    c.execute("UPDATE equipment SET status = 'deleted' WHERE id = ?", (r["id"],))
                    c.execute("DELETE FROM utility_consumption WHERE equipment_id = ?", (r["id"],))
                    c.execute("DELETE FROM diagram_node WHERE object_type = 'equipment' AND object_id = ?", (r["id"],))
                    removed.append(_("equipment {id} {name} (soft)").format(id=r["id"], name=r["name"]))
            touched = getattr(self, "_touched_subs", set())
            for r in self.rows("SELECT se.id FROM sub_equipment se WHERE se.status = 'active'"):
                if r["id"] not in touched:
                    c.execute("UPDATE sub_equipment SET status = 'deleted' WHERE id = ?", (r["id"],))
                    c.execute("DELETE FROM diagram_node WHERE object_type = 'sub_equipment' AND object_id = ?", (r["id"],))
                    c.execute("DELETE FROM control_loop WHERE controller_id = ? OR pv_id = ?", (r["id"], r["id"]))
                    c.execute("DELETE FROM loop_output WHERE sub_equipment_id = ?", (r["id"],))
                    removed.append(_("sub_equipment {tag} (soft — tag number retired)").format(tag=self.tag(r["id"])))
            for r in self.rows("SELECT se.id, se.mounted_on_id AS host, se.mounted_on_nozzle AS noz FROM sub_equipment se JOIN sub_equipment h ON h.id = se.mounted_on_id "
                               "WHERE se.status = 'active' AND h.status <> 'active'"):       # 0.13.0: the host went away in this load
                c.execute("UPDATE sub_equipment SET mounted_on_id = NULL, mounted_on_nozzle = NULL WHERE id = ?", (r["id"],))
                removed.append(_("mount of {tag} on {host}:{nozzle} (the host is deleted: correct 'mounted_on' of the item)")
                               .format(tag=self.tag(r["id"]), host=self.tag(r["host"]), nozzle=r["noz"]))
            keep_t = {t["code"] for t in model.get("typicals", [])}
            for t in self.rows("SELECT code FROM typical WHERE code NOT IN (SELECT DISTINCT typical_code FROM equipment "
                               "WHERE typical_code IS NOT NULL)"):
                if t["code"] not in keep_t:
                    c.execute("DELETE FROM typical WHERE code = ?", (t["code"],)); removed.append(_("typical {code}").format(code=t["code"]))
            keep = {u["code"] for u in model.get("utilities", [])}
            for u in self.rows("SELECT id, code FROM utility"):
                if u["code"] not in keep:
                    c.execute("DELETE FROM utility WHERE id = ?", (u["id"],)); removed.append(_("utility {code}").format(code=u["code"]))

        # 0.13.22: only the model that lists the terminals may remove one. A PFD model has no 'terminals': its Load used to delete
        # every terminal that no stream and no line used yet — a PLC or an MCC (no stream ends on a system), a utility header
        # without a BFD stream — and the signal connections and the lines that named it were then skipped.
        keep = {t["code"] for t in model.get("terminals", [])}
        for t in self.rows("SELECT id, code FROM terminal t WHERE NOT EXISTS (SELECT 1 FROM stream s "
                           "WHERE s.from_terminal_id = t.id OR s.to_terminal_id = t.id) AND NOT EXISTS (SELECT 1 FROM line l "
                           "WHERE l.from_terminal_id = t.id OR l.to_terminal_id = t.id)") if "terminals" in model else []:      # 0.11: lines end at terminals too
            if t["code"] not in keep:
                c.execute("DELETE FROM diagram_node WHERE object_type = 'terminal' AND object_id = ?", (t["id"],))
                c.execute("DELETE FROM terminal WHERE id = ?", (t["id"],)); removed.append(_("terminal {code}").format(code=t["code"]))

        if model.get("units"):   # a level file without units does not own the structure
            keep = {(u["cell"], u["code"]) for u in model["units"]}
            for u in self.rows("SELECT u.id, u.code, c.code AS cell FROM unit u JOIN cell c ON c.id = u.cell_id "
                               "WHERE NOT EXISTS (SELECT 1 FROM equipment e WHERE e.unit_id = u.id) "
                               "AND NOT EXISTS (SELECT 1 FROM stream s WHERE s.from_unit_id = u.id OR s.to_unit_id = u.id)"):
                if (u["cell"], u["code"]) not in keep:
                    c.execute("DELETE FROM diagram_node WHERE object_type = 'unit' AND object_id = ?", (u["id"],))
                    c.execute("DELETE FROM tag_sequence WHERE unit_id = ?", (u["id"],))
                    c.execute("DELETE FROM unit WHERE id = ?", (u["id"],)); removed.append(_("unit {code}").format(code=u["code"]))
        return removed

    # ------------------------------------------------------- values per case
    def set_stream_value(self, stream: str, case: str, prop: str, value, uom: str | None = None,
                         source: str = "calc", level: str = "PFD") -> None:
        """Record one stream value (PFD streams only). The uom comes from stream_property unless given."""
        if level != "PFD":
            raise ValueError(_("stream values are recorded on PFD streams only (the BFD is structure)"))
        if uom is None:
            uom = self.scalar("SELECT uom FROM stream_property WHERE code = ?", (prop,))
            if uom is None:
                raise KeyError(_("property '{property}' not in stream_property").format(property=prop))
        self.con.execute("INSERT OR REPLACE INTO stream_value (stream_id, case_id, property, value, uom, source) "
                         "VALUES (?, ?, ?, ?, ?, ?)",
                         (self.stream_id(stream, level), self._id("operating_case", case), prop, str(value), uom, source))

    def set_consumption(self, equipment_id: int, case: str, utility: str, value: float, source: str = "calc") -> None:
        """Utility consumption of an equipment (PFD block, by id) in one case, in the utility's uom."""
        eid = self.equipment_ref(equipment_id)
        self.con.execute("INSERT OR REPLACE INTO utility_consumption (equipment_id, case_id, utility_id, value, source) "
                         "VALUES (?, ?, ?, ?, ?)",
                         (eid, self._id("operating_case", case), self._id("utility", utility), float(value), source))

    def commit(self) -> None:
        self.con.commit()

    # ------------------------------------------------------------- loaded files (0.11.8)
    @staticmethod
    def file_sha(path: Path) -> str:
        """Short hash of a model file as it is on disk ('new' when it does not exist) — the same the forms carry as _version."""
        import hashlib
        try:
            return hashlib.sha1(Path(path).read_bytes()).hexdigest()[:12] if Path(path).exists() else "new"
        except OSError:
            return "new"

    def mark_loaded(self, level: str, path: Path) -> None:
        """Records in meta the hash of the file a complete load came from: the dashboard compares it with the file on disk
        to tell 'changed since the last load' (per project, not per dashboard session; survives a restart)."""
        self.con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"loaded_sha:{level.upper()}", self.file_sha(path)))
        self.con.execute("DELETE FROM meta WHERE key = ?", (f"load_skipped:{level.upper()}",))
        self.con.commit()

    def mark_skipped(self, level: str, path: Path, n: int) -> None:
        """0.13.13: a Load that skipped n records of this file — the dashboard keeps saying so until the file is loaded whole."""
        self.con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"load_skipped:{level.upper()}", f"{n}|{self.file_sha(path)}"))
        self.con.commit()

    def skipped_at_load(self, level: str, path: Path) -> int:
        """Records the last Load of this file skipped (0 when it was complete, or when the file changed since: then it is 'to be loaded')."""
        v = self.scalar("SELECT value FROM meta WHERE key = ?", (f"load_skipped:{level.upper()}",)) or ""
        n, _sep, sha = v.partition("|")
        return int(n) if n.isdigit() and sha == self.file_sha(path) else 0

    def loaded_sha(self, level: str) -> str | None:
        return self.scalar("SELECT value FROM meta WHERE key = ?", (f"loaded_sha:{level.upper()}",))

    def changed_since_load(self, level: str, path: Path) -> bool:
        """True when the model file differs from the one of its last complete load (or was never loaded: no hash recorded)."""
        if not Path(path).exists():
            return False
        return self.loaded_sha(level) != self.file_sha(path)

    # ------------------------------------------------------------- queries
    def tag(self, sub_equipment_id: int) -> str:
        return self.scalar("SELECT tag15p FROM v_tag WHERE sub_equipment_id = ?", (sub_equipment_id,))

    def balance_data(self):
        """Everything the stream list needs: cases, properties (used ones first), substances, PFD streams with
        from/to labels, values {(number, case, prop): (value, source)}, compositions {(number, case, substance): (fraction, source)}."""
        cases = [dict(r) for r in self.rows("SELECT * FROM operating_case ORDER BY sort, code")]
        props = [dict(r) for r in self.rows("SELECT * FROM stream_property ORDER BY sort, code")]
        subs = [dict(r) for r in self.rows("SELECT * FROM substance ORDER BY sort, code")]
        streams = [dict(r) for r in self.rows("SELECT * FROM v_stream WHERE level = 'PFD' ORDER BY number")]
        values = {(r["number"], r["case_code"], r["property"]): (r["value"], r["source"]) for r in self.rows("SELECT * FROM v_stream_value")}
        comps = {(r["number"], r["case_code"], r["substance"]): (r["mass_fraction"], r["source"]) for r in self.rows("SELECT * FROM v_stream_composition")}
        used = {k[2] for k in values}
        props.sort(key=lambda p: (p["code"] not in used, p["sort"], p["code"]))
        return {"cases": cases, "properties": props, "substances": subs, "streams": streams, "values": values, "compositions": comps}

    def typical_roles(self) -> dict[str, list[dict]]:
        """{typical code: [{role, class_code, name (template), behaviour}]} from the master objects of any instance."""
        out = {}
        for r in self.rows("SELECT * FROM v_typical ORDER BY typical, role"):
            out.setdefault(r["typical"], []).append(dict(r))
        return out

    def equipment_list(self, include_deleted: bool = False, include_fittings: bool = False):
        """Tagged items with tag, group, model and attributes — the equipment list (0.11: the functional fittings TEE / RED
        are left out unless asked: they are connection points of the lines, not items to buy)."""
        conds = [] if include_deleted else ["se.status = 'active'"]
        functional = self.catalog.get("functional_classes", [])
        if functional and not include_fittings:
            conds.append("se.class_code NOT IN (%s)" % ",".join(f"'{c}'" for c in functional))
        where = ("WHERE " + " AND ".join(conds)) if conds else ""
        items = self.rows(
            f"SELECT se.id, t.tag15p, se.tag_client, se.class_code, se.name, se.service, se.optional, se.status, se.role, "
            f"e.typical_code, e.n, u.code AS unit, e.id AS equipment_id, e.name AS equipment, m.maker || '/' || m.model AS model, "
            f"(SELECT tag15p FROM v_tag WHERE sub_equipment_id = se.same_as_id) AS same_as "
            f"FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
            f"JOIN unit u ON u.id = se.unit_id JOIN equipment e ON e.id = se.equipment_id "
            f"LEFT JOIN equipment_model m ON m.id = se.model_id {where} "
            f"ORDER BY t.tag15p")
        attrs = {}
        for a in self.rows("SELECT owner_id, key, value, uom, status, target, vmin, vmax FROM attr WHERE owner_kind = 'sub_equipment'"):
            attrs.setdefault(a["owner_id"], {})[a["key"]] = (a["value"], a["uom"], a["status"], a["target"], a["vmin"], a["vmax"])
        comps = {}
        for co in self.rows("SELECT co.*, (SELECT GROUP_CONCAT(key || '=' || value || COALESCE(' ' || uom, ''), ', ') FROM attr a "
                            "WHERE a.owner_kind = 'component' AND a.owner_id = co.id) AS attrs FROM component co ORDER BY co.id"):
            comps.setdefault(co["sub_equipment_id"], []).append(dict(co))
        old = self.existing()["items"]                    # 0.16.55 (issue #31)
        return [(dict(i) | {"attrs": attrs.get(i["id"], {}), "components": comps.get(i["id"], []), "scope": "existing" if i["tag15p"] in old else "new"})
                for i in items]

    def existing(self) -> dict:
        """0.16.55 (issue #31): what is marked existing — {'items': {tag}, 'lines': {number}, 'equipment': {id}} (empty on a database
        of before 0.16.55, not upgraded yet)."""
        out = {"items": set(), "lines": set(), "equipment": set()}
        try:
            rows = self.rows("SELECT kind, ref, equipment_id FROM v_scope WHERE scope = 'existing'")
        except sqlite3.OperationalError:
            return out
        for r in rows:
            if r["kind"] == "item":
                out["items"].add(r["ref"])
            elif r["kind"] == "line":
                out["lines"].add(int(r["ref"]))
            else:
                out["equipment"].add(r["equipment_id"])
        return out

    def equipment_label(self, eid: int) -> str:
        r = self.rows("SELECT e.id, e.name, c.code || u.code AS cu FROM equipment e JOIN unit u ON u.id = e.unit_id "
                      "JOIN cell c ON c.id = u.cell_id WHERE e.id = ?", (eid,))[0]
        return f"#{r['id']} {r['cu']} {r['name']}"

    def utility_summary(self):
        """Utility demand: per utility, per case total, plus sizing load (max over cases) and
        the consumers. Returns (cases, [{code, name, uom, basis, totals{case: v}, design,
        design_case, consumers: [(label, {case: (value, source)})]}])."""
        cases = [r["code"] for r in self.rows("SELECT code FROM operating_case ORDER BY sort, code")]
        out = []
        for u in self.rows("SELECT * FROM utility ORDER BY sort, code"):
            cons = {}
            for r in self.rows("SELECT uc.equipment_id, oc.code AS case_code, uc.value, uc.source "
                               "FROM utility_consumption uc JOIN equipment e ON e.id = uc.equipment_id "
                               "JOIN operating_case oc ON oc.id = uc.case_id "
                               "WHERE uc.utility_id = ? AND e.status = 'active' ORDER BY uc.equipment_id", (u["id"],)):
                cons.setdefault(r["equipment_id"], {})[r["case_code"]] = (r["value"], r["source"])
            totals = {c: sum(v[c][0] for v in cons.values() if c in v) for c in cases}
            design_case = max(totals, key=totals.get) if totals else None
            out.append({"code": u["code"], "name": u["name"], "uom": u["uom"], "basis": u["basis"],
                        "totals": totals, "design": totals.get(design_case, 0.0), "design_case": design_case,
                        "consumers": [(self.equipment_label(eid), v) for eid, v in sorted(cons.items())]})
        return cases, out

    def view_names(self) -> list[str]:
        return [r["name"] for r in self.rows("SELECT name FROM sqlite_master WHERE type = 'view' ORDER BY name")]

    def view_rows(self, view: str):
        """(columns, rows) of a view — read only; the name is checked against sqlite_master."""
        if view not in self.view_names():
            raise KeyError(_("view '{view}' not found").format(view=view))
        cur = self.con.execute(f"SELECT * FROM {view}")
        return [d[0] for d in cur.description], cur.fetchall()

    # -------------------------------------------------------------- power of the motors behind a drive (0.17.3)
    def power_rows(self) -> list[dict]:
        """The rows of the power list: the power connections (v_power), and every motor fed by the VSD that drives it whose power
        is not connected in the control model — 'fed_by' says the drive (its power_out when it has one), without a cable yet."""
        rows = [dict(r) for r in self.rows("SELECT * FROM v_power")]
        done = {(r["tag15p"], r["component"]) for r in rows}
        for r in self.rows(
                "SELECT t.tag15p, m.name AS item, m.class_code, c.name AS component, dt.tag15p AS drive, u.unit_full, "
                "(SELECT o.name FROM component o WHERE o.sub_equipment_id = d.id AND o.role = 'power_out' ORDER BY o.id LIMIT 1) AS out, "
                "(SELECT value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = m.id AND key IN ('power', 'power_rated') ORDER BY key LIMIT 1) AS power_kw, "
                "(SELECT value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = m.id AND key = 'voltage' LIMIT 1) AS voltage "
                "FROM sub_equipment d JOIN sub_equipment m ON m.id = d.drives_id JOIN v_tag t ON t.sub_equipment_id = m.id "
                "JOIN v_tag dt ON dt.sub_equipment_id = d.id JOIN component c ON c.sub_equipment_id = m.id AND c.role = 'power' "
                "LEFT JOIN v_unit u ON u.unit_id = m.unit_id "
                "WHERE d.class_code = 'VSD' AND d.status = 'active' AND m.status = 'active' ORDER BY t.tag15p"):
            if (r["tag15p"], r["component"]) not in done:
                rows.append({"id": None, "tag15p": r["tag15p"], "item": r["item"], "class_code": r["class_code"], "component": r["component"], "type": None,
                             "board": None, "feeder": None, "fed_by": r["drive"] + (f":{r['out']}" if r["out"] else ""), "cable": None, "note": None,
                             "unit_full": r["unit_full"], "power_kw": r["power_kw"], "voltage": r["voltage"]})
        return sorted(rows, key=lambda r: (r["tag15p"] or "", r["component"] or ""))

    def power_feeds(self) -> dict:
        """{tag: what feeds it}: 'MCC-01:F01', or the object (a motor: its drive)."""
        out = {}
        for r in self.power_rows():
            text = f"{r['board']}:{r['feeder'] or ''}".rstrip(":") if r["board"] else (r["fed_by"] or "")
            if text and text not in out.setdefault(r["tag15p"], []):
                out[r["tag15p"]].append(text)
        return {k: ", ".join(v) for k, v in out.items() if v}

    # -------------------------------------------------------------- checks
    def check(self) -> list[str]:
        """Consistency checks — returns a list of problems (empty = OK). 'warn:' items don't fail."""
        issues = []
        # BFD level
        for u in self.rows("SELECT code, name FROM unit u WHERE in_bfd = 1 "
                           "AND EXISTS (SELECT 1 FROM stream WHERE level = 'BFD') AND NOT EXISTS "
                           "(SELECT 1 FROM stream s WHERE s.level = 'BFD' AND (s.from_unit_id = u.id OR s.to_unit_id = u.id))"):
            issues.append(_("BFD: unit {code} {name} has no streams").format(code=u["code"], name=u["name"]))
        for t in self.rows("SELECT code FROM terminal t WHERE kind IN ('process', 'utility') AND NOT EXISTS "
                           "(SELECT 1 FROM stream s WHERE s.from_terminal_id = t.id OR s.to_terminal_id = t.id)"):
            issues.append("warn: " + _("terminal {code} is not connected").format(code=t["code"]))
        for t in self.rows("SELECT code, kind FROM terminal t WHERE kind IN ('control', 'electrical') AND NOT EXISTS "   # 0.11.11
                           "(SELECT 1 FROM connection c WHERE c.from_terminal_id = t.id OR c.to_terminal_id = t.id)"):
            issues.append(Issue("warn: " + _("{kind} terminal {code} has no connection yet — Connections page, or 'connections' in the control model ({code}:channel)")
                          .format(kind=t["kind"], code=t["code"]), ("pid_connect",)))
        unc = self.rows("SELECT tag15p, component, kind, role, class_code FROM v_component_unconnected")
        fed = {r[0] for r in self.con.execute(       # 0.16.62 (#46): a motor fed by the VSD that drives it — its power is the VSD's
            "SELECT t.tag15p FROM sub_equipment d JOIN sub_equipment m ON m.id = d.drives_id JOIN v_tag t ON t.sub_equipment_id = m.id "
            "WHERE d.class_code = 'VSD' AND d.status = 'active'")}
        req = {(r["tag15p"], r["component"], r["kind"]) for r in unc
               if any(rule["role"] == r["role"] and rule["level"] == "R" for rule in self.component_rules(r["class_code"] or ""))
               and not (r["role"] == "power" and r["tag15p"] in fed)}
        if req:
            sample = ", ".join(f"{t}:{c}" for t, c, _k in sorted(req)[:5]) + (", …" if len(req) > 5 else "")
            issues.append(Issue("warn: " + _("{n} required signal / power component(s) not connected: {sample} — Connections page").format(n=len(req), sample=sample),
                                ("pid_connect",)))
        two = self.rows("SELECT DISTINCT t.tag15p, dt.tag15p AS drive, trm.code AS board FROM sub_equipment d JOIN sub_equipment m ON m.id = d.drives_id "
                        "JOIN v_tag t ON t.sub_equipment_id = m.id JOIN v_tag dt ON dt.sub_equipment_id = d.id "
                        "JOIN component o ON o.sub_equipment_id = d.id AND o.role = 'power_out' "       # 0.17.3: only a drive with its output
                        "JOIN component c ON c.sub_equipment_id = m.id AND c.role = 'power' "
                        "JOIN connection cn ON (cn.to_sub_equipment_id = m.id AND cn.to_component = c.name) OR (cn.from_sub_equipment_id = m.id AND cn.from_component = c.name) "
                        "JOIN terminal trm ON trm.id = COALESCE(cn.from_terminal_id, cn.to_terminal_id) "
                        "WHERE d.class_code = 'VSD' AND d.status = 'active' AND m.status = 'active' ORDER BY t.tag15p")
        for r in two:
            issues.append(Issue("warn: " + _("{motor} is fed by its drive {drive}, and its power is connected to {board} too — connect the power output of the drive "
                                             "to the motor and the drive to the board; leave both only for a bypass").format(motor=r["tag15p"], drive=r["drive"], board=r["board"]),
                                ("pid_connect",)))
        uncommanded = self._uncommanded()
        if uncommanded:
            issues.append(Issue("warn: " + _("{n} object(s) commanded by a loop or an interlock without a control signal (they miss from the I/O list): {sample} "
                                             "— add the component control_signal (on the object, or on the motor / drive that moves it), then connect it")
                                .format(n=len(uncommanded), sample=", ".join(uncommanded[:6]) + (", …" if len(uncommanded) > 6 else "")), ("pid_connect",)))
        no_start = self._no_start_command()
        if no_start:
            issues.append(Issue("warn: " + _("{n} motor(s) started direct on line without a start command (their machine has ON/OFF setpoints; it misses from "
                                             "the I/O list): {sample} — add the component control_signal to the motor, then connect it to the PLC")
                                .format(n=len(no_start), sample=", ".join(no_start[:6]) + (", …" if len(no_start) > 6 else "")), ("pid_connect",)))
        for s in self.rows("SELECT number FROM stream WHERE level = 'BFD' AND "
                           "(from_equipment_id IS NOT NULL OR to_equipment_id IS NOT NULL)"):
            issues.append(_("BFD stream {number}: endpoint on an equipment (BFD uses units)").format(number=s["number"]))
        # 0.13.3: a unit or a battery limit without a position in 'nodes' of a BFD diagram is no longer an issue — the drawing places it
        issues = tag_areas(issues, "bfd")                                     # 0.14.8: the areas of the findings
        issues += tag_areas(self._check_pfd(), "pfd", "pid_items")
        from . import piping
        issues += tag_areas(piping.check(self), "pid_connect", "lines")      # 0.11
        issues += tag_areas(self._check_mounts(), "pid_connect")             # 0.13.0
        issues += tag_areas(self._check_orphans(), "pfd", "bal")             # 0.15.19
        from . import units
        issues += tag_areas(units.check(self), "pfd", "balance", "control")  # 0.15.25
        issues += tag_areas(self._check_calc(), "control")                  # 0.15.26
        issues += tag_areas(self._check_typical_sources(), "control")       # 0.15.64 (point 59.4)
        issues += tag_areas(self._check_loop_ports(), "control")            # 0.15.77 (point 65)
        issues += tag_areas(self._check_parts(), "pfd")                       # 0.15.68 (point 60)
        issues += tag_areas(self._check_scope(), "pfd")                       # 0.16.55 (issue #31)
        return issues

    def _check_scope(self) -> list:
        """0.16.55 (issue #31): one line, for information, when something is marked existing: how many equipment, items and lines."""
        try:
            n = {r["kind"]: r["n"] for r in self.rows("SELECT kind, COUNT(*) AS n FROM v_scope WHERE scope = 'existing' GROUP BY kind")}
        except sqlite3.OperationalError:                # a database of before 0.16.55, not upgraded yet
            return []
        if not n:
            return []
        return ["warn: " + _("for information: existing (already on site, out of the purchasing lists): {e} equipment, {i} items, {l} lines")
                .format(e=n.get("equipment", 0), i=n.get("item", 0), l=n.get("line", 0))]

    def part_findings(self) -> list[dict]:
        """0.15.68 (point 60): the parts of the catalogs this project uses against their catalogs, and the objects against their part.
        [{kind: changed | missing | unreachable | obsolete | modified, ref, catalog, code, items: [labels], keys?, hash?}]"""
        from . import parts as pt
        try:
            pfd = json.loads(self.model_path("pfd").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        copies = {(c.get("catalog"), c.get("code")): c for c in pfd.get("parts", []) or [] if isinstance(c, dict)}
        if not copies:
            return []
        users: dict = {}
        objs = []
        for e in pfd.get("equipment", []) or []:
            if e.get("typical"):
                continue
            for srec in e.get("sub", []) or []:
                if srec.get("part"):
                    objs.append((str(srec.get("tag") or srec.get("name") or ""), srec))
        for t in pfd.get("typicals", []) or []:
            for srec in t.get("sub", []) or []:
                if srec.get("part"):
                    objs.append((f"{t.get('code', '')}.{srec.get('role') or srec.get('name', '')}", srec))
        for label, srec in objs:
            users.setdefault(tuple(pt.split_ref(srec["part"])), []).append(label)
        cats = {c.code: c for c in pt.catalogs(self.config)}
        out, unreachable = [], {}
        for key, copy in sorted(copies.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1]))):
            ref = pt.part_ref(*key)
            items = users.get(key, [])
            cat = cats.get(key[0])
            if cat is None:
                unreachable.setdefault(key[0], []).append(ref)
                continue
            if not cat.has(key[1]):
                out.append({"kind": "missing", "ref": ref, "catalog": key[0], "code": key[1], "items": items})
                continue
            if not items:
                continue
            r = cat.resolve(key[1])
            if r["hash"] != copy.get("hash") and r["hash"] != copy.get("hash_kept"):
                out.append({"kind": "changed", "ref": ref, "catalog": key[0], "code": key[1], "items": items, "hash": r["hash"]})
            if r.get("status") == "obsolete":
                out.append({"kind": "obsolete", "ref": ref, "catalog": key[0], "code": key[1], "items": items})
        for code, refs in unreachable.items():
            out.append({"kind": "unreachable", "ref": ", ".join(refs), "catalog": code, "code": "", "items": []})
        for label, srec in objs:
            key = tuple(pt.split_ref(srec["part"]))
            copy = copies.get(key)
            if copy is None:
                continue
            mine = srec.get("attrs") or {}
            keys = sorted(k for k, v in (copy.get("attrs") or {}).items() if k in mine and not pt._same(pt.attr_value(mine[k]), pt.attr_value(v)))
            if keys:
                out.append({"kind": "modified", "ref": srec["part"], "catalog": key[0], "code": key[1], "items": [label], "keys": keys})
        return out

    def _check_parts(self) -> list[str]:
        """0.15.68: the warnings of part_findings (the Fix… is in ops/fixes.py)."""
        out = []
        for f in self.part_findings():
            n = len(f["items"])
            if f["kind"] == "changed":
                out.append("warn: " + _("part {ref} changed in its catalog since the project took it ({n} object(s)): update from the catalog, or keep "
                                        "the project's data").format(ref=f["ref"], n=n))
            elif f["kind"] == "missing":
                out.append("warn: " + _("part {ref} is not in its catalog any more ({n} object(s)): the project uses its copy").format(ref=f["ref"], n=n))
            elif f["kind"] == "obsolete":
                out.append("warn: " + _("part {ref} is obsolete in its catalog ({n} object(s))").format(ref=f["ref"], n=n))
            elif f["kind"] == "unreachable":
                out.append("warn: " + _("the parts catalog {catalog} is not reachable from this computer: the project uses its copies of {refs}").format(
                    catalog=f["catalog"], refs=f["ref"]))
            elif f["kind"] == "modified":
                out.append("warn: " + _("{item}: {keys} not as its part {ref} says (changed after it was taken)").format(
                    item=f["items"][0], keys=", ".join(f["keys"]), ref=f["ref"]))
        return out

    def signal_uom(self, sid: int, component: str | None = None) -> str | None:
        """0.15.26: the unit of the signal an object sends — the output of a CALC, else the unit of its measuring range (range_max,
        range_min, range) or of its flow, as recorded; None when nothing says it. 0.15.61: a signal component of the object (a
        feedback of a VSD) — the unit of its own attributes (range, uom) when recorded, else None (nothing to compare)."""
        if component:
            co = self.scalar("SELECT id FROM component WHERE sub_equipment_id = ? AND name = ?", (sid, component))
            for key in ("range_max", "range_min", "range", "uom"):
                u = self.scalar("SELECT uom FROM attr WHERE owner_kind = 'component' AND owner_id = ? AND key = ? AND uom IS NOT NULL AND uom <> ''", (co, key))
                if u:
                    return u
            return None
        r = self.rows("SELECT output_uom FROM calc WHERE sub_equipment_id = ?", (sid,))
        if r:
            return r[0]["output_uom"]
        for key in ("range_max", "range_min", "range", "flow"):
            u = self.scalar("SELECT uom FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = ? AND key = ? AND uom IS NOT NULL AND uom <> ''", (sid, key))
            if u:
                return u
        return None

    def typical_source_findings(self) -> list[dict]:
        """0.15.64 (point 59.4): the input of a CALC or the pv of a LOOP of a typical that
        is an object outside its own instance — accepted (a sensor common to every instance), said once per object of the typical:
        [{typical, role, what (alias of the input, or 'pv'), source (tag), instance (n of the instance it belongs to, when it is an
        object of an instance of the same typical), own (then its role: what the typical should read)}]."""
        try:
            rows = [dict(r) for r in self.rows(
                "SELECT e.typical_code AS typ, se.role, se.equipment_id AS eid, ci.alias AS what, ci.source_id AS src, ci.source_component AS comp FROM calc_input ci "
                "JOIN sub_equipment se ON se.id = ci.calc_id JOIN equipment e ON e.id = se.equipment_id WHERE se.status = 'active' "
                "AND e.status = 'active' AND e.typical_code IS NOT NULL AND ci.kind = 'signal' AND ci.source_id IS NOT NULL "
                "AND ci.source_port IS NULL")]
            rows += [dict(r) for r in self.rows(
                "SELECT e.typical_code AS typ, se.role, se.equipment_id AS eid, 'pv' AS what, l.pv_id AS src, l.pv_component AS comp FROM control_loop l "
                "JOIN sub_equipment se ON se.id = l.controller_id JOIN equipment e ON e.id = se.equipment_id WHERE se.status = 'active' "
                "AND e.status = 'active' AND e.typical_code IS NOT NULL AND l.pv_id IS NOT NULL AND l.pv_port IS NULL")]
        except sqlite3.Error:
            return []
        uniq = {}
        for r in rows:
            src = self.rows("SELECT se.equipment_id, se.role, e.typical_code, e.n FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id "
                            "WHERE se.id = ?", (r["src"],))
            if not src or src[0]["equipment_id"] == r["eid"]:
                continue                                     # its own object (a role of the typical): nothing to say
            s_ = src[0]
            inst = s_["typical_code"] == r["typ"]
            uniq.setdefault((r["typ"], r["role"], r["what"], r["src"]), {
                "typical": r["typ"], "role": r["role"], "what": r["what"], "source": self.tag(r["src"]), "source_id": r["src"],
                "component": r["comp"], "instance": s_["n"] if inst else None, "own": s_["role"] if inst else None})
        return list(uniq.values())

    def _check_loop_ports(self) -> list[str]:
        """0.15.77 (point 65): a LOOP of a typical whose pv is a port that nothing reaches from outside on its instance."""
        try:
            rows = self.rows("SELECT t.tag15p, l.pv_port, e.id, e.name FROM control_loop l JOIN sub_equipment se ON se.id = l.controller_id "
                             "JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
                             "WHERE l.pv_port IS NOT NULL AND l.pv_id IS NULL AND se.status = 'active' ORDER BY t.tag15p")
        except sqlite3.Error:
            return []
        return ["warn: " + _("LOOP {tag}: the pv reads the port {port} of #{id} {instance}, joined to no transmitter outside — connect #{id}:{port} "
                             "to the signal of the transmitter (table of the ports of the typical, or the control model)").format(
            tag=r["tag15p"], port=r["pv_port"], id=r["id"], instance=r["name"]) for r in rows]

    def _check_typical_sources(self) -> list[str]:
        """0.15.64: the warnings of typical_source_findings."""
        out = []
        for f in self.typical_source_findings():
            what = _("input {alias}").format(alias=f["what"]) if f["what"] != "pv" else "pv"
            if f["own"]:
                out.append("warn: " + _("{typical}.{role}: {what} reads {tag}, an object of the instance {n} of {typical} — every instance reads that "
                                        "one, not its own: write {own} (the role) to read its own").format(
                    typical=f["typical"], role=f["role"], what=what, tag=f["source"], n=f["instance"], own=f["own"]))
            else:                                   # 0.15.78 (point 65, decision 3): an error now, the Fix… makes a port
                out.append(_("{typical}.{role}: {what} reads {tag}, outside the typical — a signal from outside comes in through a signal port of "
                             "the typical (Fix… makes the port, with the rule 'one source for every instance')").format(
                    typical=f["typical"], role=f["role"], what=what, tag=f["source"]))
        return out

    def _check_calc(self) -> list[str]:
        """0.15.26: every calculated variable — its formula (calc_formula.check: an error is an error, an input not used a warning),
        the unit of its output, the source of each signal, the value of each parameter (thresholds, kind parameter), and the unit of
        each input against the unit of its signal: different quantities are a warning (bar(a) against bar(g) too: no conversion)."""
        from .calc_formula import check as fcheck
        from . import units as un
        try:
            calcs = self.rows("SELECT c.*, t.tag15p FROM calc c JOIN v_tag t ON t.sub_equipment_id = c.sub_equipment_id "
                              "JOIN sub_equipment se ON se.id = c.sub_equipment_id WHERE se.status = 'active' ORDER BY t.tag15p")
        except sqlite3.Error:
            return []
        rows_u = un.table(self)
        out = []
        for c in calcs:
            tag, sid = c["tag15p"], c["sub_equipment_id"]
            ins = self.rows("SELECT * FROM calc_input WHERE calc_id = ? ORDER BY sort", (sid,))
            if not str(c["formula"] or "").strip():
                out.append("warn: " + _("CALC {tag}: no formula yet (its form: OUTPUT = expression)").format(tag=tag))
            else:
                errors, warnings = fcheck(c["formula"], c["output_alias"] or "", [i["alias"] for i in ins])
                out += [_("CALC {tag}: {message}").format(tag=tag, message=e) for e in errors]
                out += ["warn: " + _("CALC {tag}: {message}").format(tag=tag, message=w) for w in warnings]
            if not c["output_uom"]:
                out.append("warn: " + _("CALC {tag}: the output has no unit").format(tag=tag))
            for i in ins:
                port = i["source_port"] if "source_port" in i.keys() else None
                if i["kind"] == "signal" and port:                     # 0.15.76 (point 65): through a port of its typical
                    e = self.rows("SELECT e.id, e.name, e.typical_code FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id "
                                  "WHERE se.id = ?", (sid,))[0]
                    pu = self.scalar("SELECT uom FROM typical_port WHERE typical_code = ? AND code = ?", (e["typical_code"], port))
                    if pu and i["uom"] and un.quantity_of(rows_u, pu) != un.quantity_of(rows_u, i["uom"]):
                        out.append("warn: " + _("CALC {tag}: input {alias} in {unit}, the port {port} of the typical in {unit2} — different quantities").format(
                            tag=tag, alias=i["alias"], unit=i["uom"], port=port, unit2=pu))
                    if i["source_id"] is None:
                        out.append("warn: " + _("CALC {tag}: input {alias} reads the port {port} of #{id} {instance}, joined to no transmitter outside — "
                                                "connect #{id}:{port} to the signal of the transmitter (table of the ports of the typical, or the control model)")
                                   .format(tag=tag, alias=i["alias"], port=port, id=e["id"], instance=e["name"]))
                if i["kind"] == "signal" and port and i["source_id"] is None:
                    pass                                                # said above
                elif i["kind"] == "signal" and i["source_id"] is None:
                    out.append("warn: " + _("CALC {tag}: input {alias} has no source (the tag of the transmitter that sends it)").format(tag=tag, alias=i["alias"]))
                elif i["kind"] == "signal":
                    su = self.signal_uom(i["source_id"], i["source_component"] if "source_component" in i.keys() else None)
                    q1, q2 = un.quantity_of(rows_u, i["uom"]), un.quantity_of(rows_u, su)
                    if i["uom"] and su and q1 != q2:
                        out.append("warn: " + _("CALC {tag}: input {alias} in {unit} ({quantity}), its signal {source} in {unit2} ({quantity2}) — different quantities, nothing is converted")
                                   .format(tag=tag, alias=i["alias"], unit=i["uom"], quantity=q1 or "?", source=self.tag(i["source_id"]), unit2=su, quantity2=q2 or "?"))
                elif not self.scalar("SELECT 1 FROM threshold WHERE sub_equipment_id = ? AND kind = 'parameter' AND code = ?", (sid, i["alias"])):
                    out.append("warn: " + _("CALC {tag}: parameter {alias} has no value — thresholds of {tag}: a row of kind parameter, code {alias}").format(tag=tag, alias=i["alias"]))
                if not i["uom"]:
                    out.append("warn: " + _("CALC {tag}: input {alias} has no unit").format(tag=tag, alias=i["alias"]))
        for r in self.rows("SELECT DISTINCT t.tag15p FROM attr a JOIN sub_equipment se ON se.id = a.owner_id JOIN v_tag t ON t.sub_equipment_id = se.id "
                           "WHERE a.owner_kind = 'sub_equipment' AND se.class_code = 'CALC' AND se.status = 'active' AND a.key IN ('formula', 'inputs')"):
            out.append("warn: " + _("CALC {tag}: formula or inputs still written as text attributes — open its form and Save: they move into the table of the inputs and the formula").format(tag=r["tag15p"]))
        return out

    def _check_orphans(self) -> list[str]:
        """0.15.19: what the model files still name although it is gone (ops/removal.py Orphans): Clean orphans takes it away."""
        from .ops.removal import Orphans, live_tags
        data = {}
        for key in ("pfd", "piping", "ctrl", "bal"):
            try:
                data[key] = json.loads(self.model_path(key).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data[key] = {}
        found = Orphans(data["pfd"], data["piping"], data["ctrl"], data["bal"], live_tags(self)).find()
        if not found:
            return []
        sample = "; ".join(f.where for f in found[:4]) + ("; …" if len(found) > 4 else "")
        return ["warn: " + _("{n} orphan reference(s) in the model files, of what is gone: {sample} — tab Status › Clean orphans (operation clean_orphans)").format(n=len(found), sample=sample)]

    ALARM_FOR_FUNCTION = {"high": "H", "high-high": "HH", "low": "L", "low-low": "LL"}

    def _check_switches(self) -> list[str]:
        """0.10.8: every switch (LS, PS, TS, FS, PDS, ZS) says what it detects (switch_function: high, high-high, low, low-low /
        open, closed); an alarm on a switch should have the type of that function."""
        issues = []
        for cls in self.catalog.get("switch_functions", {}).get("by_code", {}):
            allowed = self.switch_functions(cls)
            for r in self.rows("SELECT t.tag15p, se.id AS sid, (SELECT value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = se.id AND key = 'switch_function') AS fn "
                               "FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.status = 'active' AND se.class_code = ?", (cls,)):
                if not r["fn"]:
                    issues.append("warn: " + _("{tag}: switch without switch_function (what it detects: {allowed})").format(tag=r["tag15p"], allowed=", ".join(allowed)))
                    continue
                if r["fn"] not in allowed:
                    issues.append(_("{tag}: switch_function '{function}' not allowed for {cls} ({allowed})").format(tag=r["tag15p"], function=r["fn"], cls=cls, allowed=", ".join(allowed)))
                    continue
                want = self.ALARM_FOR_FUNCTION.get(r["fn"])
                for a in self.rows("SELECT DISTINCT type FROM alarm WHERE sub_equipment_id = ?", (r["sid"],)):
                    if want and a["type"] != want:
                        issues.append("warn: " + _("{tag}: alarm {type} on a switch with switch_function '{function}' (expected {want})")
                                      .format(tag=r["tag15p"], type=a["type"], function=r["fn"], want=want))
        return issues

    def _check_pfd(self) -> list[str]:
        issues = []
        codes = set(self.catalog["codes"]) | set(self.catalog.get("instrument_codes", {}))
        allowed_common = set(self.catalog["attr_keys"]["common"])
        by_code = {k: set(v) for k, v in self.catalog["attr_keys"]["by_code"].items()}
        acat_file = PKG_DIR / "attr_catalog.json"
        if acat_file.exists():                      # guided-form catalog (keys per class): also allowed
            acat = json.loads(acat_file.read_text(encoding="utf-8"))
            allowed_common |= {r["key"] for r in acat.get("common", [])}
            for code in set(codes) | set(acat.get("alias", {})):
                base = acat.get("alias", {}).get(code, code)
                by_code.setdefault(code, set()).update(r["key"] for r in acat.get("classes", {}).get(base, {}).get("attrs", []))
                by_code[code].update(r["key"] for r in acat.get("extra", {}).get(code, []))
        active = "se.status = 'active'"
        for r in self.rows(f"SELECT t.tag15p, se.class_code FROM sub_equipment se "
                           f"JOIN v_tag t ON t.sub_equipment_id = se.id WHERE {active}"):
            if r["class_code"] not in codes:
                issues.append(_("{tag}: class code '{class_code}' not in the catalog").format(tag=r["tag15p"], class_code=r["class_code"]))
        issues += tag_areas(self._check_switches(), "pid_items")
        for r in self.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                           "JOIN equipment e ON e.id = se.equipment_id WHERE se.unit_id <> e.unit_id AND se.status = 'active'"):   # 0.15.119: a retired tag keeps its unit
            issues.append(_("{tag}: unit differs from its equipment group's unit").format(tag=r["tag15p"]))
        for r in self.rows("SELECT e.id FROM equipment e WHERE e.status = 'active' "
                           "AND EXISTS (SELECT 1 FROM stream WHERE level = 'PFD') AND NOT EXISTS "
                           "(SELECT 1 FROM stream s WHERE s.level = 'PFD' AND e.id IN (s.from_equipment_id, s.to_equipment_id))"):
            issues.append("warn: " + _("equipment {equipment} has no PFD streams").format(equipment=self.equipment_label(r["id"])))
        for r in self.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                           "JOIN equipment e ON e.id = se.equipment_id WHERE se.status = 'active' AND e.status = 'deleted'"):
            issues.append(_("{tag}: active tagged item inside a deleted equipment").format(tag=r["tag15p"]))
        for a in self.rows(f"SELECT a.key, t.tag15p, se.class_code FROM attr a "
                           f"JOIN sub_equipment se ON se.id = a.owner_id JOIN v_tag t ON t.sub_equipment_id = se.id "
                           f"WHERE a.owner_kind = 'sub_equipment' AND {active}"):
            if a["key"] == "symbol":
                continue                          # 0.13.23: the choice of the box 'Symbol' of the item
            if a["key"] not in allowed_common and a["key"] not in by_code.get(a["class_code"], set()):
                issues.append("warn: " + _("{tag}: attribute '{key}' not in the catalog for {class_code}")
                                         .format(tag=a["tag15p"], key=a["key"], class_code=a["class_code"]))
        for r in self.rows("SELECT t.tag15p, COUNT(*) AS n, GROUP_CONCAT(a.key, ', ') AS keys FROM attr a "
                           "JOIN sub_equipment se ON se.id = a.owner_id JOIN v_tag t ON t.sub_equipment_id = se.id "
                           "WHERE a.owner_kind = 'sub_equipment' AND a.status = 'proposed' AND se.status = 'active' "      # 0.16.17 (I-045): not a retired one
                           "GROUP BY a.owner_id ORDER BY t.tag15p"):
            issues.append(Issue("warn: " + _("{tag}: {n} proposed attribute(s) not validated: {keys}").format(tag=r["tag15p"], n=r["n"], keys=r["keys"]),
                                ("lists",)))
        for kind, table in (("sub_equipment", "sub_equipment"), ("equipment_model", "equipment_model"), ("component", "component")):
            for a in self.rows(f"SELECT DISTINCT owner_id FROM attr WHERE owner_kind = ? AND owner_id NOT IN "
                               f"(SELECT id FROM {table})", (kind,)):
                issues.append(_("attr: orphan owner {kind} id {id}").format(kind=kind, id=a["owner_id"]))
        issues += tag_areas(self._check_components(), "pid_items")
        issues += tag_areas(self._check_file_identities(), "setup")
        issues += tag_areas(self._check_typical(), "pid_items")
        issues += tag_areas(self._check_bal(), "balance")
        issues += tag_areas(self._check_ctrl(), "control")
        # PFD streams: process only, between tagged items / terminals
        for s in self.rows("SELECT number, kind, from_unit_id, to_unit_id FROM stream WHERE level = 'PFD'"):
            if s["kind"] != "process":
                issues.append(_("PFD stream {number}: kind '{kind}' — utilities go in utility_consumption").format(number=s["number"], kind=s["kind"]))
            if s["from_unit_id"] or s["to_unit_id"]:
                issues.append(_("PFD stream {number}: endpoint on a unit (PFD uses equipment)").format(number=s["number"]))
        for s in self.rows("SELECT number, from_unit_id IS NULL AND from_terminal_id IS NULL AND from_equipment_id IS NULL AS f, "
                           "to_unit_id IS NULL AND to_terminal_id IS NULL AND to_equipment_id IS NULL AS t FROM stream WHERE level = 'PFD' ORDER BY number"):
            for side in ("from", "to"):
                if s[side[0]]:                    # 0.15.3
                    issues.append("warn: " + _("PFD stream {number}: the '{side}' end is open (the equipment it reached was deleted) — "
                                               "give it another end or delete the stream (PFD model › Streams)").format(number=s["number"], side=side))
        for s in self.rows("SELECT s.number, e.id FROM stream s JOIN equipment e "
                           "ON e.id IN (s.from_equipment_id, s.to_equipment_id) "
                           "WHERE s.level = 'PFD' AND e.status = 'deleted'"):
            issues.append(_("PFD stream {number}: endpoint on deleted equipment {equipment}")
                          .format(number=s["number"], equipment=self.equipment_label(s["id"])))
        return issues

    def _check_file_identities(self) -> list[str]:
        """0.12.5: the tags written in the PFD model are those of the database (they differ when the file was changed by hand or
        synchronised from the other computer and not loaded yet)."""
        try:
            pfd = json.loads(self.model_path("pfd").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not self.scalar("SELECT 1 FROM sub_equipment LIMIT 1"):
            return []
        db_tags = {(r["equipment_id"], r["name"]): r["tag15p"] for r in self.rows(
            "SELECT se.equipment_id, se.name, t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.status = 'active'")}
        by_role = {(r["equipment_id"], r["role"]): r["tag15p"] for r in self.rows(
            "SELECT se.equipment_id, se.role, t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.status = 'active' AND se.role IS NOT NULL")}
        bad, missing = [], 0
        for e in pfd.get("equipment", []):
            if e.get("id") is None:
                continue
            eid = int(e["id"])
            if e.get("typical"):
                pairs = [(by_role.get((eid, role)), t, f"{e.get('name')} › {role}") for role, t in (e.get("tags") or {}).items()]
            else:
                pairs = [(db_tags.get((eid, s.get("name"))), s.get("tag"), f"{e.get('name')} › {s.get('name')}") for s in e.get("sub", []) or []]
            for in_db, in_file, where in pairs:
                if in_file is None:
                    missing += 1
                elif in_db is not None and in_db != in_file:
                    bad.append(f"{where}: {in_file} ≠ {in_db}")
        out = []
        if bad:
            out.append(_("tag(s) of the PFD model different from the database: {sample} — Load the PFD model (a tag is not changed by hand)")
                       .format(sample="; ".join(bad[:4]) + ("; …" if len(bad) > 4 else "")))
        if missing and pfd.get("_identities"):
            out.append("warn: " + _("{n} tagged item(s) of the PFD model without their tag yet: Load the PFD model").format(n=missing))
        elif not pfd.get("_identities"):
            out.append("warn: " + _("the PFD model does not record the tags yet (a file of before 0.12.5): Load the PFD model once, on this computer"))
        return out

    def _check_components(self) -> list[str]:
        """Standard components (component_catalog.json): required roles missing, roles / attribute keys not in the catalog."""
        issues = []
        if not self.ccat:
            return issues
        roles_known = set(self.ccat.get("roles", {}))
        kinds = {k: {a["key"] for a in v} for k, v in self.ccat.get("kinds", {}).items()}
        comps, missing = {}, []
        for r in self.rows("SELECT co.id, co.sub_equipment_id, co.name, co.kind, co.direction, co.role FROM component co JOIN sub_equipment se ON se.id = co.sub_equipment_id "
                           "WHERE se.status = 'active'"):
            comps.setdefault(r["sub_equipment_id"], []).append(r)
        for se in self.rows("SELECT se.id, se.class_code, t.tag15p, e.typical_code, e.n FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                            "JOIN equipment e ON e.id = se.equipment_id WHERE se.status = 'active' AND (e.typical_code IS NULL OR e.n = "
                            "(SELECT MIN(n) FROM equipment i WHERE i.typical_code = e.typical_code AND i.status = 'active'))"):
            mine = comps.get(se["id"], [])
            where = _("{tag}").format(tag=se["tag15p"]) if not se["typical_code"] else _("typical {typical} (e.g. {tag})").format(typical=se["typical_code"], tag=se["tag15p"])
            variant = self.variant_of(se["id"])
            miss = [rule["role"] for rule in self.missing_rules(se["class_code"], [dict(c) for c in mine], variant=variant)]
            if miss:
                missing.append(f"{where}: {', '.join(miss)}")
            allowed = {r["role"] for r in self.component_rules(se["class_code"], variant)}
            if allowed:                                  # 0.15.98: the nozzles an attribute asks for (jacket) are expected too
                allowed |= attr_roles({a["key"]: a["value"] for a in self.rows(
                    "SELECT key, value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = ? AND key IN (%s)" % ",".join("?" * len(ATTR_ROLES)),
                    (se["id"], *ATTR_ROLES))})
            of_class = class_roles(self.ccat, se["class_code"])
            for c in mine:
                instead = (self.ccat["roles"].get(c["role"]) or {}).get("replaced_by") if c["role"] else None
                if c["role"] and of_class is not None and c["role"] not in of_class and not (instead and instead in of_class):
                    issues.append(_("{where}: component {name}: {problem}").format(where=where, name=c["name"],      # 0.15.41: an error
                                                                                    problem=role_problem(self.ccat, se["class_code"], c["role"])))
                elif c["role"] and c["role"] not in roles_known:
                    issues.append("warn: " + _("{where}: component {name}: role '{role}' not in the component catalog").format(where=where, name=c["name"], role=c["role"]))
                elif c["role"] and allowed and c["role"] not in allowed:
                    instead = self.ccat["roles"][c["role"]].get("replaced_by")
                    if instead and instead in allowed:          # 0.15.6: e.g. level_switch -> level_switch_high (one high nozzle, one low)
                        issues.append("warn: " + _("{where}: component {name}: role '{role}' is replaced by '{instead}' on class {cls}: change the role of the nozzle").format(
                            where=where, name=c["name"], role=c["role"], instead=instead, cls=se["class_code"]))
                    else:
                        issues.append("warn: " + _("{where}: component {name}: role '{role}' is not expected on class {cls}").format(where=where, name=c["name"], role=c["role"], cls=se["class_code"]))
                if c["role"] in roles_known and c["kind"] == "nozzle" and self.ccat["roles"][c["role"]].get("kind") not in (None, "nozzle"):
                    issues.append("warn: " + _("{where}: component {name}: a {role} is not a connection: make it of kind '{kind}' (it is drawn as a nozzle until then)").format(
                        where=where, name=c["name"], role=c["role"], kind=self.ccat["roles"][c["role"]]["kind"]))        # 0.15.6: manway, sight glass
                for a in self.rows("SELECT key FROM attr WHERE owner_kind = 'component' AND owner_id = ?", (c["id"],)):
                    if c["kind"] in kinds and a["key"] not in kinds[c["kind"]]:
                        issues.append("warn: " + _("{where}: component {name}: attribute '{key}' not in the catalog for kind {kind}").format(where=where, name=c["name"], key=a["key"], kind=c["kind"]))
        if missing:
            sample = "; ".join(missing[:4]) + ("; …" if len(missing) > 4 else "")
            issues.append("warn: " + _("required components (nozzles, shaft, connections) missing on {n} object(s): {sample} — add them in the "
                                       "tagged-item form ('+ required components of the class')").format(n=len(missing), sample=sample))
        return issues

    def _check_typical(self) -> list[str]:
        issues = []
        for r in self.rows("SELECT e.id, e.name, e.typical_code FROM equipment e WHERE e.status = 'active' AND e.typical_code IS NOT NULL "
                           "AND e.typical_code NOT IN (SELECT code FROM typical)"):
            issues.append(_("equipment #{id} {name}: typical '{typical}' not defined").format(id=r["id"], name=r["name"], typical=r["typical_code"]))
        for r in self.rows("SELECT typical_code, n, COUNT(*) AS k, GROUP_CONCAT(name, ', ') AS names FROM equipment "
                           "WHERE status = 'active' AND typical_code IS NOT NULL GROUP BY typical_code, n HAVING k > 1"):
            issues.append("warn: " + _("typical {typical}: instance n = {n} used {k} times ({names})")
                                     .format(typical=r["typical_code"], n=r["n"], k=r["k"], names=r["names"]))
        for r in self.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
                           "WHERE se.status = 'active' AND e.typical_code IS NOT NULL AND se.role IS NULL"):
            issues.append(_("{tag}: object of an instance without a role — reload the PFD model").format(tag=r["tag15p"]))
        for r in self.rows("SELECT t.tag15p, se.role FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
                           "WHERE se.status = 'active' AND e.typical_code IS NULL AND se.role IS NOT NULL"):
            issues.append("warn: " + _("{tag}: role '{role}' on an object outside a typical — reload the PFD model").format(tag=r["tag15p"], role=r["role"]))
        # every instance has exactly the (class, role) set of its master
        for typ in self.rows("SELECT code FROM typical"):
            master = {f"{r['class_code']}:{r['role']}" for r in self.rows("SELECT class_code, role FROM typical_object WHERE typical_code = ?", (typ["code"],))}
            for r in self.rows("SELECT e.id, e.n, GROUP_CONCAT(se.class_code || ':' || se.role, ',') AS objs FROM equipment e "
                               "LEFT JOIN sub_equipment se ON se.equipment_id = e.id AND se.status = 'active' "
                               "WHERE e.typical_code = ? AND e.status = 'active' GROUP BY e.id", (typ["code"],)):
                have = set((r["objs"] or "").split(",")) - {""}
                if have != master:
                    msg = _("typical {typical}: instance #{id} (n = {n}) differs from the master (missing {missing}, extra {extra}) — reload the PFD model")
                    issues.append(msg.format(typical=typ["code"], id=r["id"], n=r["n"],
                                             missing=sorted(master - have) or "-", extra=sorted(have - master) or "-"))
            sets = {}
            for r in self.rows("SELECT e.id, e.n, GROUP_CONCAT(se.class_code || ':' || se.role, ',') AS objs FROM equipment e "
                               "LEFT JOIN sub_equipment se ON se.equipment_id = e.id AND se.status = 'active' "
                               "WHERE e.typical_code = ? AND e.status = 'active' GROUP BY e.id", (typ["code"],)):
                sets.setdefault(tuple(sorted((r["objs"] or "").split(","))), []).append(f"#{r['id']} n={r['n']}")
            if len(sets) > 1:
                issues.append(_("typical {typical}: instances differ ({instances}) — reload the PFD model")
                              .format(typical=typ["code"], instances="; ".join(", ".join(v) for v in sets.values())))
        return issues

    def _check_bal(self) -> list[str]:
        issues = []
        try:                                       # 0.16.62 (#38): values left in the database by a Load without prune
            stale = json.loads(self.scalar("SELECT value FROM meta WHERE key = 'bal_stale'") or "null")
        except ValueError:
            stale = None
        if stale and stale.get("n"):
            issues.append("warn: " + _("{n} value(s) of the balance are in the database and not in the file ({sample}) — Load the balance model with prune "
                                       "(the Dashboard Load does): the lists count them").format(n=stale["n"], sample="; ".join(stale.get("sample") or [])))
        for r in self.rows("SELECT s.number FROM stream_value v JOIN stream s ON s.id = v.stream_id WHERE s.level = 'BFD'"):
            issues.append(_("BFD stream {number}: has values — balances are recorded on PFD streams only").format(number=r["number"]))
        for r in self.rows("SELECT DISTINCT v.property FROM stream_value v WHERE v.property NOT IN (SELECT code FROM stream_property)"):
            issues.append(_("stream values: property '{property}' not in stream_property").format(property=r["property"]))
        for r in self.rows("SELECT * FROM v_composition_sum WHERE ABS(total - 1) > 0.005"):
            issues.append("warn: " + _("stream {number} case {case}: mass fractions sum to {total:.3f}, not 1")
                                     .format(number=r["number"], case=r["case_code"], total=r["total"]))
        for r in self.rows("SELECT * FROM v_mass_closure WHERE streams_with_flow = streams_total AND mass_in > 0"):
            if r["streams_in"] and r["streams_out"] and abs(r["delta"]) / r["mass_in"] > MASS_CLOSURE_TOL:
                msg = _("{equipment} (#{id}) case {case}: mass in {mass_in:g} vs out {mass_out:g} kg/h ({pct:+.1f} %) — check the recorded flows")
                issues.append("warn: " + msg.format(equipment=r["equipment"], id=r["equipment_id"], case=r["case_code"], mass_in=r["mass_in"],
                                                    mass_out=r["mass_out"], pct=r["delta"] / r["mass_in"] * 100))
        k = self.scalar("SELECT COUNT(*) FROM stream_value WHERE source = 'assumption'") + \
            self.scalar("SELECT COUNT(*) FROM utility_consumption WHERE source = 'assumption'")
        if k:
            issues.append("warn: " + _("{n} balance value(s) are assumptions").format(n=k))
        return issues

    def _check_ctrl(self) -> list[str]:
        """Control model against the behaviour flags; completeness as warnings."""
        issues = []
        # 0.10.15: control rows on retired objects (the file still names them; a database rebuilt from the files has none)
        dead = set()
        for table, col in (("setpoint", "sub_equipment_id"), ("alarm", "sub_equipment_id"), ("threshold", "sub_equipment_id"),
                           ("interlock", "target_id"), ("interlock_term", "sub_equipment_id")):
            for r in self.rows(f"SELECT DISTINCT t.tag15p FROM {table} x JOIN sub_equipment se ON se.id = x.{col} "
                               f"JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.status <> 'active'"):
                dead.add(r["tag15p"])
        if dead:
            issues.append(_("control model: {n} deleted object(s) still referenced ({sample}) — remove or retarget the rows (setpoints, alarms, thresholds, interlocks)")
                          .format(n=len(dead), sample=", ".join(sorted(dead)[:5])))
        try:                                            # 0.16.52 (issue #19): a value written as a reference that names nothing
            for prob in ctrl_refs.resolve_all(self, write=False):
                issues.append(_("control model: {problem} — write the parameter or the setpoint it names, or a number").format(problem=prob))
        except sqlite3.OperationalError:                # a database of before 0.16.52, not upgraded yet
            pass
        proposed = []                                    # 0.15.139 (D1): rows an AI wrote, that no person has confirmed yet; 0.16.17 (I-045): of active objects only
        for table, label in (("setpoint", "setpoint"), ("alarm", "alarm"), ("threshold", "threshold")):
            for r in self.rows(f"SELECT DISTINCT t.tag15p FROM {table} x JOIN sub_equipment se ON se.id = x.sub_equipment_id "
                               "JOIN v_tag t ON t.sub_equipment_id = se.id WHERE x.status = 'proposed' AND se.status = 'active' ORDER BY t.tag15p"):
                proposed.append(f"{r['tag15p']} {label}")
        for r in self.rows("SELECT DISTINCT e.name FROM equipment_state x JOIN equipment e ON e.id = x.equipment_id "
                           "WHERE x.status = 'proposed' AND e.status = 'active' ORDER BY e.name"):
            proposed.append(_("{equipment} states").format(equipment=r["name"]))
        for r in self.rows("SELECT i.code FROM interlock i JOIN sub_equipment se ON se.id = i.target_id "
                           "WHERE i.status = 'proposed' AND se.status = 'active' ORDER BY i.code"):          # 0.15.142
            proposed.append(r["code"])
        if proposed:
            issues.append("warn: " + _("{n} control row(s) proposed by an AI, not confirmed yet: {sample} — read them and confirm them (status confirmed) in the control model")
                          .format(n=len(proposed), sample=", ".join(proposed[:6]) + (" …" if len(proposed) > 6 else "")))
        for r in self.rows("SELECT t.tag15p, se.behaviour FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                           "WHERE se.status = 'active' AND se.behaviour NOT IN (SELECT code FROM behaviour)"):
            issues.append(_("{tag}: behaviour '{behaviour}' not defined (behaviours.json or ctrl 'behaviours')")
                          .format(tag=r["tag15p"], behaviour=r["behaviour"]))
        for table, flag, msg in (("setpoint", "has_setpoint", _("{tag}: has a setpoint but behaviour '{behaviour}' has no has_setpoint")),
                                 ("alarm", "has_alarm", _("{tag}: has alarms but behaviour '{behaviour}' has no has_alarm")),
                                 ("threshold", "has_threshold", _("{tag}: has thresholds but behaviour '{behaviour}' has no has_threshold"))):
            for r in self.rows(f"SELECT DISTINCT t.tag15p, se.behaviour FROM {table} x JOIN sub_equipment se ON se.id = x.sub_equipment_id "
                               f"JOIN v_tag t ON t.sub_equipment_id = se.id LEFT JOIN behaviour b ON b.code = se.behaviour "
                               f"WHERE COALESCE(b.{flag}, 0) = 0"):
                issues.append(msg.format(tag=r["tag15p"], behaviour=r["behaviour"]))
        for r in self.rows("SELECT t.tag15p, se.behaviour FROM control_loop l JOIN sub_equipment se ON se.id = l.controller_id "
                           "JOIN v_tag t ON t.sub_equipment_id = se.id LEFT JOIN behaviour b ON b.code = se.behaviour "
                           "WHERE COALESCE(b.is_controller, 0) = 0"):
            issues.append(_("{tag}: is the controller of a loop but behaviour '{behaviour}' is not is_controller")
                          .format(tag=r["tag15p"], behaviour=r["behaviour"]))
        for r in self.rows("SELECT * FROM v_loop_missing WHERE problem <> 'no_loop'"):
            text = _("{tag}: PV cannot be a process variable (behaviour {behaviour})") if r["problem"] == "pv_behaviour" else \
                _("{tag}: output cannot be a loop output (behaviour {behaviour})")
            issues.append(text.format(tag=r["tag15p"], behaviour=r["behaviour"]))
        for r in self.rows("SELECT * FROM v_loop_missing WHERE problem = 'no_loop'"):
            issues.append(_("{tag}: loop without process variable — fill the field pv (the sensor) of the LOOP object").format(tag=r["tag15p"]))
        for r in self.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                           "WHERE se.class_code = 'LOOP' AND se.status = 'active' AND se.tag_letters IS NULL"):
            issues.append(_("{tag}: tag letters unknown — give the pv sensor (LT -> LIC) or, for a calculated pv, the field letters (e.g. MOIC)")
                          .format(tag=r["tag15p"]))
        for r in self.rows("SELECT tag15p, COUNT(*) AS n FROM v_tag WHERE status = 'active' GROUP BY tag15p HAVING n > 1"):
            issues.append(_("tag {tag} used by {n} objects (loop letters equal to another class?)").format(tag=r["tag15p"], n=r["n"]))
        for r in self.rows("SELECT tc.tag15p, COUNT(*) AS n, MIN(lo.range_low) AS lo, MAX(lo.range_high) AS hi, SUM(lo.range_high - lo.range_low) AS span "
                           "FROM control_loop l JOIN loop_output lo ON lo.loop_id = l.id JOIN v_tag tc ON tc.sub_equipment_id = l.controller_id "
                           "GROUP BY l.id HAVING n > 1 AND (lo <> 0 OR hi <> 100 OR span <> 100)"):
            issues.append("warn: " + _("{tag}: split range outputs do not cover 0-100 % exactly once ({lo}-{hi}, span {span})")
                          .format(tag=r["tag15p"], lo=r["lo"], hi=r["hi"], span=r["span"]))
        for r in self.rows("SELECT tc.tag15p FROM control_loop l JOIN v_tag tc ON tc.sub_equipment_id = l.controller_id "
                           "WHERE NOT EXISTS (SELECT 1 FROM loop_output lo WHERE lo.loop_id = l.id)"):
            issues.append(_("{tag}: loop without outputs — fill the field outputs (the actuated tag; two or more = split range)").format(tag=r["tag15p"]))
        for r in self.rows("SELECT tag15p, state FROM v_alarm_matrix WHERE (L IS NOT NULL AND H IS NOT NULL AND L >= H) "
                           "OR (LL IS NOT NULL AND L IS NOT NULL AND LL >= L) OR (HH IS NOT NULL AND H IS NOT NULL AND HH <= H)"):
            issues.append(_("{tag} state {state}: alarms not in order LL < L < H < HH").format(tag=r["tag15p"], state=r["state"]))
        for r in self.rows("SELECT t.tag15p, ps.code AS state FROM setpoint sp JOIN sub_equipment se ON se.id = sp.sub_equipment_id "
                           "JOIN v_tag t ON t.sub_equipment_id = se.id JOIN plant_state ps ON ps.id = sp.state_id "
                           "WHERE EXISTS (SELECT 1 FROM equipment_state WHERE equipment_id = se.equipment_id) "
                           "AND NOT EXISTS (SELECT 1 FROM equipment_state es WHERE es.equipment_id = se.equipment_id AND es.state_id = sp.state_id)"):
            issues.append("warn: " + _("{tag}: setpoint in state {state} that its equipment does not go through").format(tag=r["tag15p"], state=r["state"]))
        for r in self.rows("SELECT DISTINCT t.tag15p, ps.code AS state FROM alarm a JOIN sub_equipment se ON se.id = a.sub_equipment_id "
                           "JOIN v_tag t ON t.sub_equipment_id = se.id JOIN plant_state ps ON ps.id = a.state_id "
                           "WHERE ps.code <> '*' AND EXISTS (SELECT 1 FROM equipment_state WHERE equipment_id = se.equipment_id) "
                           "AND NOT EXISTS (SELECT 1 FROM equipment_state es WHERE es.equipment_id = se.equipment_id AND es.state_id = a.state_id)"):
            issues.append("warn: " + _("{tag}: alarm in state {state} that its equipment does not go through").format(tag=r["tag15p"], state=r["state"]))
        for view, msg in (("v_setpoint_missing", _("setpoint missing for {n} object/state pairs ({sample}) — see view v_setpoint_missing")),
                          ("v_alarm_missing", _("no alarm defined for {n} object/state pairs ({sample}) — one row with the state * and not used (used: false) says it for every state that has no row of its own; see view v_alarm_missing"))):
            rows = self.rows(f"SELECT tag15p, state FROM {view} ORDER BY tag15p, state")
            if rows:
                sample = ", ".join(f"{r['tag15p']}/{r['state']}" for r in rows[:4]) + (", ..." if len(rows) > 4 else "")
                issues.append("warn: " + msg.format(n=len(rows), sample=sample))
        for r in self.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN behaviour b ON b.code = se.behaviour "
                           "WHERE se.status = 'active' AND b.has_state = 1 AND EXISTS (SELECT 1 FROM plant_state) "
                           "AND NOT EXISTS (SELECT 1 FROM equipment_state es WHERE es.equipment_id = se.equipment_id)"):
            issues.append("warn: " + _("{tag}: its equipment has no plant states (ctrl 'equipment_states')").format(tag=r["tag15p"]))
        issues += tag_areas(self._check_interlock(), "control")
        issues += tag_areas(self._check_team(), "management")
        issues += tag_areas(self._check_drives(), "pid_items")
        issues += tag_areas(self._check_same_as(), "pid_items")
        return issues

    def _check_same_as(self) -> list[str]:
        """0.11.5: a copy whose master is gone; a linked copy whose control rows differ from the master's (control model not reloaded)."""
        issues = []
        for r in self.rows("SELECT se.id, se.same_as_id, se.same_as_ctrl, m.status AS mstatus FROM sub_equipment se JOIN sub_equipment m ON m.id = se.same_as_id "
                           "WHERE se.status = 'active'"):
            if r["mstatus"] != "active":
                issues.append(_("{tag}: same as {master}, which is deleted — promote a copy to master").format(tag=self.tag(r["id"]), master=self.tag(r["same_as_id"])))
            elif r["same_as_ctrl"]:
                for t in ("setpoint", "alarm", "threshold"):
                    a, b = (self.scalar(f"SELECT COUNT(*) FROM {t} WHERE sub_equipment_id = ?", (x,)) for x in (r["id"], r["same_as_id"]))
                    if a != b:
                        issues.append("warn: " + _("{tag}: {n} {what} rows, its master {master} has {m} — Load the control model to align the copy")
                                      .format(tag=self.tag(r["id"]), n=a, what=t, master=self.tag(r["same_as_id"]), m=b))
        return issues

    def _check_drives(self) -> list[str]:
        """Drive train (0.10.2): MO / VSD must drive something of the right kind in the same equipment; machines without a
        motor, drivers with a behaviour other than 'drive', rated power below the absorbed power = warnings."""
        issues = []
        for r in self.rows("SELECT t.tag15p, se.class_code, se.behaviour FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                           "WHERE se.status = 'active' AND se.class_code IN ('MO', 'VSD') AND se.drives_id IS NULL"):
            issues.append(_("{tag}: {cls} without 'drives' — which machine does it serve? (role / name / tag of an object of the same equipment)")
                          .format(tag=r["tag15p"], cls=r["class_code"]))
        for r in self.rows("SELECT t.tag15p, se.class_code, d.class_code AS dcls, td.tag15p AS dtag, se.equipment_id, d.equipment_id AS deq, "
                           "COALESCE(b.has_onoff, 0) AS onoff FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                           "JOIN sub_equipment d ON d.id = se.drives_id JOIN v_tag td ON td.sub_equipment_id = d.id LEFT JOIN behaviour b ON b.code = d.behaviour "
                           "WHERE se.status = 'active'"):
            if r["equipment_id"] != r["deq"]:
                issues.append(_("{tag}: drives {dtag} which is in another equipment").format(tag=r["tag15p"], dtag=r["dtag"]))
            elif r["class_code"] == "VSD" and r["dcls"] != "MO":
                issues.append(_("{tag}: a VSD drives a motor (MO), not {dtag} ({dcls})").format(tag=r["tag15p"], dtag=r["dtag"], dcls=r["dcls"]))
            elif r["class_code"] != "VSD" and not r["onoff"]:
                issues.append(_("{tag}: drives {dtag} ({dcls}) whose behaviour has no has_onoff — a driver serves an active machine: set the behaviour of {dtag} to active")
                              .format(tag=r["tag15p"], dtag=r["dtag"], dcls=r["dcls"]))
        for r in self.rows("SELECT t.tag15p, se.class_code, se.behaviour FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                           "WHERE se.status = 'active' AND se.class_code IN ('MO', 'VSD') AND se.behaviour <> 'drive'"):
            issues.append("warn: " + _("{tag}: {cls} with behaviour '{behaviour}' — the command belongs to the driven machine; use 'drive'")
                                     .format(tag=r["tag15p"], cls=r["class_code"], behaviour=r["behaviour"]))
        placeholders = ",".join("?" * len(DRIVEN_CLASSES))
        for r in self.rows(f"SELECT t.tag15p, se.class_code FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                           f"WHERE se.status = 'active' AND se.class_code IN ({placeholders}) AND NOT EXISTS "
                           f"(SELECT 1 FROM sub_equipment m WHERE m.drives_id = se.id AND m.status = 'active' AND m.class_code = 'MO')", DRIVEN_CLASSES):
            issues.append("warn: " + _("{tag}: {cls} without a motor (no MO drives it) — fine if hand / pneumatic / integrated drive").format(tag=r["tag15p"], cls=r["class_code"]))
        for r in self.rows("SELECT * FROM v_drive_train WHERE motor IS NOT NULL AND motor_power IS NOT NULL AND shaft_power IS NOT NULL "
                           "AND CAST(motor_power AS REAL) < CAST(shaft_power AS REAL)"):
            issues.append("warn: " + _("{motor}: rated power {p} kW below the absorbed power {q} kW of {machine}")
                                     .format(motor=r["motor"], p=r["motor_power"], q=r["shaft_power"], machine=r["machine"]))
        return issues

    def _check_interlock(self) -> list[str]:
        """Interlocks (0.10): target and terms against the behaviour flags, referenced alarms/thresholds exist (and cover
        every state: warning), cycles between interlocks (warning), interlockable objects without interlocks (warning)."""
        issues = []
        for r in self.rows("SELECT il.code, t.tag15p, se.behaviour FROM interlock il JOIN sub_equipment se ON se.id = il.target_id "
                           "JOIN v_tag t ON t.sub_equipment_id = se.id LEFT JOIN behaviour b ON b.code = se.behaviour WHERE COALESCE(b.can_be_interlocked, 0) = 0"):
            issues.append(_("interlock {code}: target {tag} cannot be interlocked (behaviour '{behaviour}' has no can_be_interlocked)")
                          .format(code=r["code"], tag=r["tag15p"], behaviour=r["behaviour"]))
        flags = {"alarm": "has_alarm", "threshold": "has_threshold", "switch": "is_digital", "onoff": "has_onoff"}
        for r in self.rows("SELECT il.code, it.ref_kind, it.ref_code, t.tag15p, se.behaviour, se.id AS sid, se.equipment_id, b.* FROM interlock_term it "
                           "JOIN interlock il ON il.id = it.interlock_id JOIN sub_equipment se ON se.id = it.sub_equipment_id "
                           "JOIN v_tag t ON t.sub_equipment_id = se.id LEFT JOIN behaviour b ON b.code = se.behaviour"):
            flag = flags[r["ref_kind"]]
            if not r[flag]:
                issues.append(_("interlock {code}: term {tag} ({kind}) — behaviour '{behaviour}' has no {flag}")
                              .format(code=r["code"], tag=r["tag15p"], kind=r["ref_kind"], behaviour=r["behaviour"], flag=flag))
                continue
            if r["ref_kind"] in ("alarm", "threshold"):
                table, col = ("alarm", "type") if r["ref_kind"] == "alarm" else ("threshold", "code")
                states = {x["code"] for x in self.rows(f"SELECT ps.code FROM {table} x JOIN plant_state ps ON ps.id = x.state_id "
                                                       f"WHERE x.sub_equipment_id = ? AND x.{col} = ?", (r["sid"], r["ref_code"]))}
                if not states:
                    issues.append(_("interlock {code}: {tag}.{ref} — no such {kind} defined (alarms / thresholds of the control model)")
                                  .format(code=r["code"], tag=r["tag15p"], ref=r["ref_code"], kind=r["ref_kind"]))
                    continue
                if ANY_STATE not in states:
                    eq_states = {x["code"] for x in self.rows("SELECT ps.code FROM equipment_state es JOIN plant_state ps ON ps.id = es.state_id "
                                                              "WHERE es.equipment_id = ?", (r["equipment_id"],))}
                    missing = sorted(eq_states - states)
                    if missing:
                        issues.append("warn: " + _("interlock {code}: {tag}.{ref} is defined in {have} but not in {missing} — an interlock holds in every "
                                                   "state: define it on state '*' or on every state").format(code=r["code"], tag=r["tag15p"], ref=r["ref_code"],
                                                                                                             have=", ".join(sorted(states)), missing=", ".join(missing)))
        from . import interlock_check                      # the meaning of the logic: dangers without NOT, waits at the start-up…
        issues += [Issue("warn: " + f.text, key=f.key, covers=f.covers) for f in interlock_check.findings(self)]
        # cycles between interlocks used as terms
        edges = {}
        for r in self.rows("SELECT il.code AS a, ref.code AS b FROM interlock_term it JOIN interlock il ON il.id = it.interlock_id "
                           "JOIN interlock ref ON ref.id = it.ref_interlock_id"):
            edges.setdefault(r["a"], []).append(r["b"])
        seen_cycles = set()
        for start in edges:
            stack, path = [(start, [start])], None
            while stack:
                node, trail = stack.pop()
                for nxt in edges.get(node, []):
                    if nxt == start:
                        path = trail + [nxt]; stack = []; break
                    if nxt not in trail:
                        stack.append((nxt, trail + [nxt]))
            if path:
                key = tuple(sorted(path[:-1]))
                if key not in seen_cycles:
                    seen_cycles.add(key)
                    issues.append("warn: " + _("interlocks form a cycle: {path} (allowed, but check it is wanted)").format(path=" -> ".join(path)))
        rows = self.rows("SELECT tag15p FROM v_interlock_missing ORDER BY tag15p")
        if rows:
            sample = ", ".join(r["tag15p"] for r in rows[:5]) + (", ..." if len(rows) > 5 else "")
            issues.append("warn: " + _("{n} interlockable object(s) without any interlock ({sample}) — see view v_interlock_missing").format(n=len(rows), sample=sample))
        return issues

    def _check_team(self) -> list[str]:
        issues = []
        deliverables = {d["id"] for d in json.loads((PKG_DIR / "pdp" / "pdp_template.json").read_text(encoding="utf-8"))["deliverables"]}
        for r in self.rows("SELECT DISTINCT deliverable FROM rasci"):
            if r["deliverable"] not in deliverables:
                issues.append("warn: " + _("rasci: deliverable '{id}' is not in the PDP template").format(id=r["deliverable"]))
        for r in self.rows("SELECT deliverable, COUNT(*) AS n FROM rasci WHERE role = 'A' GROUP BY deliverable HAVING n > 1"):
            issues.append("warn: " + _("rasci {id}: {n} Accountable (one expected)").format(id=r["deliverable"], n=r["n"]))
        return issues
