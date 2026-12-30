"""0.15.66 (point 60) — Parts: the catalog of the components a skid builder buys (valves, motors, instruments…), kept OUTSIDE the
projects, in folders of the library, and shared by them.

A catalog is a folder:
    catalog.json        code, name, owner, currency, the fields of the user, the matching keys of the classes
    suppliers.json      the register of the suppliers (code, name, contacts, currency, notes)
    nodes/<ID>.json     one file per group, part or spare (a conflict of a synchronised folder touches one entry only)
    .trash/<ID>.json    what was deleted, restorable
No database in the shared folder: an index in memory, read again when a file changes (mtime).

The entries form a tree. A *group* is not bought: it carries what its parts have in common (class, attributes, components,
suppliers, fields…). A *part* is the code that is bought (a ball valve DN25 of a series) and inherits the rest, field by field: the
level nearest to the part wins, and every field of a resolved part says where it comes from. A *spare* is bought too, has no tag
and is not drawn: a part (or a group) lists its spares with the quantity per installed piece.

The class is fixed by the first level that writes it: the levels under it do not change it. Codes are given by the catalog and never
change: <CLASS>-<NNNN> for a part, SP-<NNNN> for a spare, G-<NNNN> for a group; the stock code of the customer is a field of its own.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
from pathlib import Path

from .i18n import _

FORMAT = "p15parts-1"
KINDS = ("group", "part", "spare")
STATUSES = ("active", "obsolete")
SPARE_KINDS = ("commissioning", "2 years", "capital")
FIELD_TYPES = ("text", "number", "uom", "choice", "date", "bool")
FIELD_LEVELS = ("any", "part")
OWN = ("id", "kind", "parent", "name", "stock_code", "updated")          # never inherited
DICTS = ("attrs", "fields")                                              # inherited key by key
ROWS = {"suppliers": "supplier", "spares": "spare"}                      # inherited row by row (the key of the row)
SCALARS = ("description", "class", "behaviour", "maker", "model", "purchase_description", "unit", "notes", "documents", "components",
           "price", "currency", "price_date", "price_supplier", "status")
NOT_HASHED = ("updated",)
PRICE_MAX_AGE_MONTHS = 12
CODE_RE = re.compile(r"^(?P<pre>[A-Z][A-Z0-9]{0,5})-(?P<n>\d{4,})$")
CATALOG_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")
PKG_DIR = Path(__file__).resolve().parent
DEFAULT_MATCH_KEYS = {
    "_valves": ["valve_type", "size", "rating", "body_material", "actuator_type", "fail_position", "connection"],
    "_instruments": ["principle", "measurement_type", "sensor_type", "range", "connection", "wetted_material"],
    "MO": ["power", "poles", "voltage", "efficiency_class", "frame_size"],
    "PU": ["pump_type", "capacity", "head", "casing_material"],
}


class PartsError(ValueError):
    """A write refused: a stable code and a sentence for a person."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


# ------------------------------------------------------------------------------------------------------------ helpers
def _now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: dict) -> None:
    """Atomic: a reader never sees half a file (a synchronised folder neither)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def equipment_catalog() -> dict:
    return _read_json(PKG_DIR / "equipment_catalog.json")


def class_codes() -> set[str]:
    cat = equipment_catalog()
    return {k for k in cat.get("codes", {}) if not k.startswith("_")} | {k for k in cat.get("instrument_codes", {}) if not k.startswith("_")}


def class_category(code: str) -> tuple[str, str]:
    """(category, family) of a class in the class tree of the catalog; ('other', '') when it is not listed."""
    for cat, fams in equipment_catalog().get("class_tree", {}).items():
        if cat.startswith("_"):
            continue
        if isinstance(fams, list):
            if code in fams:
                return cat, ""
            continue
        for fam, codes in fams.items():
            if code in codes:
                return cat, fam
    return "other", ""


def class_title(code: str) -> str:
    """The name of a class in the catalog (Pump, Temperature transmitter…), in the language of the program."""
    from .i18n import ct
    cat = equipment_catalog()
    raw = cat.get("codes", {}).get(code) or cat.get("instrument_codes", {}).get(code) or code
    return ct("class", code, str(raw))


def is_valve(code: str) -> bool:
    return class_category(code)[0] == "valves"


def is_instrument(code: str) -> bool:
    return code in equipment_catalog().get("instrument_codes", {})


def attr_specs(class_code: str) -> list[dict]:
    """The attributes the catalogs know for a class (as the operation class_info shows them)."""
    acat = _read_json(PKG_DIR / "attr_catalog.json")
    base = acat.get("alias", {}).get(class_code, class_code)
    cls = acat.get("classes", {}).get(base, {})
    skip = set(cls.get("exclude_common", []))
    rows = [r for r in acat.get("common", []) if r["key"] not in skip] + list(cls.get("attrs", [])) + list(acat.get("extra", {}).get(class_code, []))
    ecat = equipment_catalog().get("attr_keys", {})
    keys = set(ecat.get("common", [])) | set(ecat.get("by_code", {}).get(class_code, []))
    seen, out = set(), []
    for r in rows:
        if r["key"] in seen:
            continue
        seen.add(r["key"])
        out.append({k: r[k] for k in ("key", "uom", "level", "group", "options", "open", "help") if r.get(k) not in (None, "")})
    for k in sorted(keys - seen - skip):
        out.append({"key": k})
    return out


PROCESS_GROUPS = ("fluid", "process", "hazard")
PLANT_KEYS = ("io_channel", "io_type", "control_panel", "junction_box", "remarks", "weight_operating", "atex_zone", "where")
SCALAR_ATTRS = ("maker", "model")          # attributes of an item that are fields of a part


def process_keys(class_code: str) -> set[str]:
    """Keys that belong to the object in the plant (its fluid, its operating point, its hazards, its I/O channel and panel),
    never to the part bought."""
    return {r["key"] for r in attr_specs(class_code)
            if r.get("group") in PROCESS_GROUPS or r["key"].startswith("operating_") or r["key"] in PLANT_KEYS}


def part_specs(class_code: str) -> list[dict]:
    """The attributes a part of a class can write: those of the class, less what belongs to the plant and maker / model (fields
    of the part)."""
    plant = process_keys(class_code)
    return [r for r in attr_specs(class_code) if r["key"] not in plant and r["key"] not in SCALAR_ATTRS]


def attr_value(spec):
    """The value of an attribute written as value | [value, uom, …] | {value|design, uom, …}."""
    if isinstance(spec, list):
        return spec[0] if spec else None
    if isinstance(spec, dict):
        return spec.get("design", spec.get("value"))
    return spec


def attr_uom(spec):
    if isinstance(spec, list):
        return spec[1] if len(spec) > 1 else None
    if isinstance(spec, dict):
        return spec.get("uom")
    return None


def attr_text(spec) -> str:
    v, u = attr_value(spec), attr_uom(spec)
    if v in (None, ""):
        return ""
    return f"{v} {u}".strip() if u else str(v)


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    try:
        return float(str(v).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None


def price_is_old(price_date: str, months: int = PRICE_MAX_AGE_MONTHS, today: datetime.date | None = None) -> bool:
    """A price older than `months` (or without a date) is shown orange: ask again before quoting."""
    if not price_date:
        return True
    try:
        d = datetime.date.fromisoformat(str(price_date)[:10])
    except ValueError:
        return True
    today = today or datetime.date.today()
    return (today.year - d.year) * 12 + (today.month - d.month) - (1 if today.day < d.day else 0) >= months


# ------------------------------------------------------------------------------------------------------------ folders
def catalog_roots(config: dict | None = None) -> list[Path]:
    """Where catalogs are looked for: DATA_DIR/parts, the folders of Settings › parts catalogs (toolchain.parts), OPENPNID_PARTS.
    A folder is a catalog (it has a catalog.json) or holds catalogs (its subfolders that have one)."""
    from .project import DATA_DIR
    out = [DATA_DIR / "parts"]
    for extra in ((config or {}).get("toolchain", {}) or {}).get("parts", []) or []:
        out.append(Path(extra).expanduser())
    for extra in (os.environ.get("OPENPNID_PARTS") or "").split(os.pathsep):
        if extra.strip():
            out.append(Path(extra.strip()).expanduser())
    return out


def catalogs(config: dict | None = None) -> list["Catalog"]:
    """Every catalog found, once (a folder named twice counts once)."""
    out, seen = [], set()
    for root in catalog_roots(config):
        cands = [root] if (root / "catalog.json").is_file() else (sorted(p for p in root.iterdir() if (p / "catalog.json").is_file()) if root.is_dir() else [])
        for folder in cands:
            key = str(folder.resolve())
            if key in seen:
                continue
            seen.add(key)
            try:
                out.append(Catalog(folder))
            except (OSError, ValueError):
                continue
    return out


def project_settings(config: dict) -> dict:
    """project.json › parts: {catalogs: [codes] (empty = every catalog found), write_to: code, price_max_age_months}."""
    p = (config or {}).get("parts") or {}
    return {"catalogs": [str(c) for c in p.get("catalogs") or []], "write_to": str(p.get("write_to") or ""),
            "price_max_age_months": int(p.get("price_max_age_months") or PRICE_MAX_AGE_MONTHS)}


def active_catalogs(config: dict) -> list["Catalog"]:
    """The catalogs a project uses: those it chose, or every catalog found when it chose none."""
    want = project_settings(config)["catalogs"]
    found = catalogs(config)
    return [c for c in found if c.code in want] if want else found


def get_catalog(config: dict, code: str | None = None, write: bool = False) -> "Catalog":
    """One catalog by its code; without a code the one to write to (project.json › parts.write_to), or the only one there is."""
    found = catalogs(config)
    if code:
        for c in found:
            if c.code == code:
                return c
        raise PartsError("unknown_catalog", _("there is no parts catalog '{code}' (operation parts_catalogs lists them)").format(code=code))
    sett = project_settings(config)
    if sett["write_to"]:
        for c in found:
            if c.code == sett["write_to"]:
                return c
    act = active_catalogs(config)
    if len(act) == 1:
        return act[0]
    if not act:
        raise PartsError("no_catalog", _("no parts catalog yet: create one (openpnid parts new-catalog, or the tab Parts)"))
    raise PartsError("which_catalog", _("more than one parts catalog: say which one (catalog=…), or choose the one to write to in Settings"))


def create_catalog(folder: Path, code: str, name: str = "", currency: str = "EUR", owner: str = "") -> "Catalog":
    folder = Path(folder)
    if not CATALOG_CODE_RE.match(code or ""):
        raise PartsError("bad_code", _("a catalog code is letters, digits, - and _ (at most 32), e.g. ACME"))
    if (folder / "catalog.json").exists():
        raise PartsError("exists", _("{folder} is a parts catalog already").format(folder=folder))
    _write_json(folder / "catalog.json", {"format": FORMAT, "code": code, "name": name or code, "owner": owner, "currency": currency or "EUR",
                                          "fields": [], "match_keys": {}, "created": _now()})
    _write_json(folder / "suppliers.json", {"suppliers": []})
    (folder / "nodes").mkdir(parents=True, exist_ok=True)
    return Catalog(folder)


# ------------------------------------------------------------------------------------------------------------ catalog
_CACHE: dict[str, tuple[int, dict]] = {}


class Catalog:
    """One catalog folder. Reading is cheap (files read again only when their mtime changes); writing goes through write()."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.meta = _read_json(self.folder / "catalog.json")
        if not isinstance(self.meta, dict):
            raise ValueError("catalog.json")
        self.code = str(self.meta.get("code") or self.folder.name)
        self.name = str(self.meta.get("name") or self.code)
        self.currency = str(self.meta.get("currency") or "EUR")
        self.problems: list[str] = []

    # -------------------------------------------------------------------------------------------------- reading
    @property
    def nodes_dir(self) -> Path:
        return self.folder / "nodes"

    @property
    def trash_dir(self) -> Path:
        return self.folder / ".trash"

    def _files(self, folder: Path) -> dict[str, dict]:
        out = {}
        if not folder.is_dir():
            return out
        for f in sorted(folder.glob("*.json")):
            if f.name.startswith("."):
                continue
            key = str(f)
            try:
                mt = f.stat().st_mtime_ns
                hit = _CACHE.get(key)
                if hit and hit[0] == mt:
                    data = hit[1]
                else:
                    data = _read_json(f)
                    _CACHE[key] = (mt, data)
            except (OSError, ValueError):
                self.problems.append(_("{file}: cannot be read (not JSON?) — left out of the catalog").format(file=f.name))
                continue
            if isinstance(data, dict) and data.get("id"):
                out[str(data["id"])] = data
        return out

    def nodes(self) -> dict[str, dict]:
        self.problems = []
        return self._files(self.nodes_dir)

    def trashed(self) -> dict[str, dict]:
        return self._files(self.trash_dir)

    def node(self, ident: str) -> dict:
        n = self.nodes().get(str(ident))
        if n is None:
            raise PartsError("unknown_entry", _("{catalog} has no entry {id}").format(catalog=self.code, id=ident))
        return n

    def has(self, ident: str) -> bool:
        return str(ident) in self.nodes()

    def chain(self, ident: str, nodes: dict | None = None) -> list[dict]:
        """The entry and its parents, nearest first."""
        nodes = nodes if nodes is not None else self.nodes()
        out, seen, cur = [], set(), nodes.get(str(ident))
        while cur is not None and cur["id"] not in seen:
            out.append(cur)
            seen.add(cur["id"])
            cur = nodes.get(str(cur.get("parent") or ""))
        return out

    def children(self, ident: str | None, nodes: dict | None = None) -> list[dict]:
        nodes = nodes if nodes is not None else self.nodes()
        want = str(ident or "")
        kids = [n for n in nodes.values() if str(n.get("parent") or "") == want]
        return sorted(kids, key=lambda n: (KINDS.index(n.get("kind", "part")) if n.get("kind") in KINDS else 9, n.get("name", ""), n["id"]))

    def descendants(self, ident: str, nodes: dict | None = None) -> list[dict]:
        nodes = nodes if nodes is not None else self.nodes()
        out, todo = [], [ident]
        while todo:
            cur = todo.pop()
            for k in self.children(cur, nodes):
                out.append(k)
                todo.append(k["id"])
        return out

    def resolve(self, ident: str, nodes: dict | None = None) -> dict:
        """The entry with everything it inherits, and `origin`: {field (attrs.dn, suppliers.ACME…): id of the entry that wrote it}."""
        nodes = nodes if nodes is not None else self.nodes()
        chain = self.chain(ident, nodes)
        if not chain:
            raise PartsError("unknown_entry", _("{catalog} has no entry {id}").format(catalog=self.code, id=ident))
        me = chain[0]
        out = {k: me[k] for k in OWN if k in me}
        origin: dict[str, str] = {}
        for lvl in reversed(chain):                        # the root first: nearer levels write over
            for k in SCALARS:
                if k in lvl and lvl[k] not in (None, "", []):
                    out[k] = lvl[k]
                    origin[k] = lvl["id"]
            for k in DICTS:
                for key, val in (lvl.get(k) or {}).items():
                    out.setdefault(k, {})[key] = val
                    origin[f"{k}.{key}"] = lvl["id"]
            for k, rk in ROWS.items():
                rows = {str(r.get(rk)): r for r in out.get(k, [])}
                for r in lvl.get(k) or []:
                    if r.get(rk):
                        rows[str(r[rk])] = r
                        origin[f"{k}.{r[rk]}"] = lvl["id"]
                if rows:
                    out[k] = list(rows.values())
        if "class" in origin:                              # the class is the one of the FIRST level that wrote it
            first = next(lvl for lvl in reversed(chain) if lvl.get("class"))
            out["class"], origin["class"] = first["class"], first["id"]
        out["status"] = "obsolete" if any(lvl.get("status") == "obsolete" for lvl in chain) else "active"
        if any(lvl.get("status") == "obsolete" for lvl in chain):
            origin["status"] = next(lvl["id"] for lvl in chain if lvl.get("status") == "obsolete")
        out["catalog"] = self.code
        out["path"] = [lvl.get("name") or lvl["id"] for lvl in reversed(chain[1:])]
        out["origin"] = origin
        out["hash"] = self.hash_of(out)
        return out

    @staticmethod
    def hash_of(resolved: dict) -> str:
        """The fingerprint of a resolved part: changes when the part or any level above it changes what the part is."""
        data = {k: v for k, v in resolved.items() if k not in ("origin", "hash", "path", "catalog") + NOT_HASHED}
        return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]

    def tree(self, show_obsolete: bool = True) -> list[dict]:
        """The whole tree as nested data: [{id, kind, name, class, status, count (parts below), children: […]}]."""
        nodes = self.nodes()
        obsolete = {n["id"] for n in nodes.values() if n.get("status") == "obsolete"}

        def walk(parent):
            out = []
            for n in self.children(parent, nodes):
                if not show_obsolete and (n["id"] in obsolete or any(c["id"] in obsolete for c in self.chain(n["id"], nodes))):
                    continue
                kids = walk(n["id"]) if n.get("kind") == "group" else []
                count = (sum(k["count"] for k in kids) + sum(1 for k in kids if k["kind"] != "group")) if n.get("kind") == "group" else 0
                out.append({"id": n["id"], "kind": n.get("kind", "part"), "name": n.get("name", ""), "class": n.get("class", ""),
                            "status": n.get("status", "active"), "count": count, "children": kids})
            return out
        return walk(None)

    def parts(self, kinds=("part", "spare"), show_obsolete: bool = True) -> list[dict]:
        nodes = self.nodes()
        out = []
        for n in nodes.values():
            if n.get("kind") not in kinds:
                continue
            r = self.resolve(n["id"], nodes)
            if not show_obsolete and r["status"] == "obsolete":
                continue
            out.append(r)
        return sorted(out, key=lambda r: r["id"])

    def search(self, text: str = "", cls: str = "", category: str = "", status: str = "", supplier: str = "", under: str = "",
               kinds=("part", "spare")) -> list[dict]:
        """Parts (and spares) whose code, name, description, maker, model, stock code or supplier codes contain the text."""
        nodes = self.nodes()
        inside = {d["id"] for d in self.descendants(under, nodes)} if under else None
        words = [w.lower() for w in str(text or "").split() if w]
        out = []
        for r in self.parts(kinds):
            if inside is not None and r["id"] not in inside:
                continue
            if cls and r.get("class") != cls.upper():
                continue
            if category and class_category(r.get("class", ""))[0] != category:
                continue
            if status and r["status"] != status:
                continue
            sups = r.get("suppliers") or []
            if supplier and not any(s.get("supplier") == supplier for s in sups):
                continue
            hay = " ".join([r["id"], r.get("name", ""), r.get("description", ""), str(r.get("maker", "")), str(r.get("model", "")),
                            str(r.get("stock_code", "")), " ".join(r.get("path", []))] + [str(s.get("supplier_code", "")) for s in sups]
                           + [attr_text(v) for v in (r.get("attrs") or {}).values()]).lower()
            if all(w in hay for w in words):
                out.append(r)
        return out

    def where_children_use(self, ident: str) -> int:
        return sum(1 for d in self.descendants(ident) if d.get("kind") != "group")

    # ------------------------------------------------------------------------------------------------ the register
    def suppliers(self) -> list[dict]:
        f = self.folder / "suppliers.json"
        try:
            data = _read_json(f) if f.exists() else {}
        except (OSError, ValueError):
            return []
        return [s for s in data.get("suppliers", []) if isinstance(s, dict) and s.get("code")]

    def supplier(self, code: str) -> dict | None:
        return next((s for s in self.suppliers() if s["code"] == code), None)

    def supplier_save(self, rec: dict) -> dict:
        """Adds or changes a supplier of the register (the code is the key)."""
        code = str(rec.get("code") or "").strip()
        if not CATALOG_CODE_RE.match(code):
            raise PartsError("bad_code", _("a supplier code is letters, digits, - and _ (at most 32), e.g. VALVCO"))
        if not str(rec.get("name") or "").strip():
            raise PartsError("no_name", _("a supplier needs a name"))
        keep = {k: str(rec.get(k) or "").strip() for k in ("code", "name", "contact", "email", "phone", "currency", "notes", "website") if rec.get(k) not in (None, "")}
        rows = [s for s in self.suppliers() if s["code"] != code] + [keep]
        _write_json(self.folder / "suppliers.json", {"suppliers": sorted(rows, key=lambda s: s["code"])})
        return keep

    def supplier_parts(self, code: str) -> list[dict]:
        """The other side of many-to-many: the parts a supplier sells, with its row (code, MOQ, lead time)."""
        out = []
        for r in self.parts():
            row = next((s for s in r.get("suppliers") or [] if s.get("supplier") == code), None)
            if row:
                out.append({"part": r, "row": row})
        return out

    # ------------------------------------------------------------------------------------------------ fields of the user
    def fields(self) -> list[dict]:
        return [f for f in self.meta.get("fields", []) if isinstance(f, dict) and f.get("key")]

    def field_save(self, rec: dict) -> dict:
        key = str(rec.get("key") or "").strip().lower()
        if not re.match(r"^[a-z][a-z0-9_]{0,31}$", key):
            raise PartsError("bad_key", _("the key of a field is lower-case letters, digits and _, starting with a letter (e.g. warranty_years)"))
        if key in SCALARS or key in OWN or key in DICTS or key in ROWS:
            raise PartsError("reserved", _("'{key}' is a field of the program already").format(key=key))
        typ = str(rec.get("type") or "text")
        if typ not in FIELD_TYPES:
            raise PartsError("bad_type", _("the type of a field is one of {types}").format(types=", ".join(FIELD_TYPES)))
        level = str(rec.get("level") or "any")
        if level not in FIELD_LEVELS:
            raise PartsError("bad_level", _("a field is written at any level or on parts only"))
        f = {"key": key, "label": str(rec.get("label") or key.replace("_", " ")), "type": typ, "level": level,
             "group": "technical" if str(rec.get("group") or "") == "technical" else "commercial"}
        if typ == "choice":
            opts = rec.get("options") or []
            if isinstance(opts, str):
                opts = [o.strip() for o in opts.split("|") if o.strip()]
            if not opts:
                raise PartsError("no_options", _("a choice field needs its options (a | b | c)"))
            f["options"] = list(opts)
        if typ == "uom" and rec.get("quantity"):
            f["quantity"] = str(rec["quantity"])
        meta = _read_json(self.folder / "catalog.json")
        meta["fields"] = [x for x in meta.get("fields", []) if x.get("key") != key] + [f]
        _write_json(self.folder / "catalog.json", meta)
        self.meta = meta
        return f

    def match_keys(self, cls: str) -> list[str]:
        """The keys that say two objects of a class are the same thing to buy (catalog.json › match_keys, else the program's)."""
        own = (self.meta.get("match_keys") or {}).get(cls)
        if own:
            return list(own)
        return default_match_keys(cls)

    def match_keys_save(self, cls: str, keys: list[str]) -> list[str]:
        cls = cls.upper()
        if cls not in class_codes():
            raise PartsError("unknown_class", _("'{code}' is not a class of the catalog").format(code=cls))
        known = {r["key"] for r in attr_specs(cls)}
        bad = [k for k in keys if k not in known]
        if bad:
            raise PartsError("unknown_attribute", _("{cls} has no attribute(s) {names}").format(cls=cls, names=", ".join(bad)))
        meta = _read_json(self.folder / "catalog.json")
        mk = meta.setdefault("match_keys", {})
        if keys:
            mk[cls] = list(keys)
        else:
            mk.pop(cls, None)
        _write_json(self.folder / "catalog.json", meta)
        self.meta = meta
        return keys

    # ------------------------------------------------------------------------------------------------ writing
    def next_code(self, kind: str, cls: str = "") -> str:
        pre = {"group": "G", "spare": "SP"}.get(kind) or (cls or "").upper()
        if not pre:
            raise PartsError("no_class", _("a part needs a class (from itself or from a group above it)"))
        top = 0
        for ident in list(self.nodes()) + list(self.trashed()):
            m = CODE_RE.match(ident)
            if m and m.group("pre") == pre:
                top = max(top, int(m.group("n")))
        return f"{pre}-{top + 1:04d}"

    def class_above(self, parent: str | None, nodes: dict | None = None) -> str:
        """The class fixed by a level above (the first one that wrote it), '' when none did."""
        if not parent:
            return ""
        for lvl in reversed(self.chain(parent, nodes)):
            if lvl.get("class"):
                return lvl["class"]
        return ""

    def validate(self, rec: dict, nodes: dict | None = None) -> list[str]:
        """What is wrong with an entry before it is written (empty: it can be written)."""
        nodes = dict(nodes if nodes is not None else self.nodes())
        errs = []
        kind = rec.get("kind")
        if kind not in KINDS:
            errs.append(_("the kind of an entry is group, part or spare"))
            return errs
        if not str(rec.get("name") or "").strip() and kind == "group":
            errs.append(_("a group needs a name"))
        parent = str(rec.get("parent") or "")
        if parent:
            par = nodes.get(parent)
            if par is None:
                errs.append(_("the group {id} does not exist").format(id=parent))
            elif par.get("kind") != "group":
                errs.append(_("{id} is a {kind}: only a group holds other entries").format(id=parent, kind=par.get("kind")))
            elif rec.get("id") and rec["id"] in {c["id"] for c in self.chain(parent, nodes)}:
                errs.append(_("an entry cannot be put under itself"))
        if rec.get("status", "active") not in STATUSES:
            errs.append(_("the status of an entry is active or obsolete"))
        above = self.class_above(parent, nodes)
        own_cls = str(rec.get("class") or "").upper()
        if own_cls and own_cls not in class_codes():
            errs.append(_("'{code}' is not a class of the catalog").format(code=own_cls))
        if own_cls and above and own_cls != above:
            errs.append(_("the class is {cls}, fixed by a group above: an entry under it cannot be a {other}").format(cls=above, other=own_cls))
        cls = above or own_cls
        if kind == "part" and not cls:
            errs.append(_("a part needs a class (from itself or from a group above it)"))
        if kind == "spare" and (own_cls or above):
            errs.append(_("a spare has no class: it is not drawn and has no tag"))
        if cls and rec.get("attrs"):
            known = {r["key"]: r for r in attr_specs(cls)}
            bad = sorted(k for k in rec["attrs"] if k not in known)
            if bad:
                errs.append(_("{cls} has no attribute(s) {names}").format(cls=cls, names=", ".join(bad)))
            # a value outside the options of the class is accepted, as in a project (its Check warns): an object of a project
            # with an old value must be able to come into the catalog as it is
        elif rec.get("attrs") and kind != "spare":
            errs.append(_("attributes need a class: write the class first (here or on a group above)"))
        fdefs = {f["key"]: f for f in self.fields()}
        for k, v in (rec.get("fields") or {}).items():
            f = fdefs.get(k)
            if f is None:
                errs.append(_("'{key}' is not a field of this catalog (page Fields)").format(key=k))
                continue
            if f.get("level") == "part" and kind == "group":
                errs.append(_("the field {key} is written on parts only").format(key=k))
            if v in (None, ""):
                continue
            t = f.get("type")
            if t == "number" and _num(v) is None:
                errs.append(_("the field {key} is a number").format(key=k))
            elif t == "choice" and str(v) not in f.get("options", []):
                errs.append(_("the field {key}: '{value}' is not one of: {options}").format(key=k, value=v, options=" | ".join(f.get("options", []))))
            elif t == "date":
                try:
                    datetime.date.fromisoformat(str(v)[:10])
                except ValueError:
                    errs.append(_("the field {key} is a date (YYYY-MM-DD)").format(key=k))
            elif t == "bool" and not isinstance(v, bool) and str(v).lower() not in ("true", "false", "yes", "no", "1", "0"):
                errs.append(_("the field {key} is yes or no").format(key=k))
        regs = {s["code"] for s in self.suppliers()}
        seen = set()
        for row in rec.get("suppliers") or []:
            code = str(row.get("supplier") or "")
            if code not in regs:
                errs.append(_("the supplier {code} is not in the register of the catalog (page Suppliers)").format(code=code or "?"))
            if code in seen:
                errs.append(_("the supplier {code} is written twice").format(code=code))
            seen.add(code)
            if row.get("moq") not in (None, "") and (_num(row["moq"]) is None or _num(row["moq"]) <= 0):
                errs.append(_("the minimum order quantity of {code} is a number above 0").format(code=code))
            if row.get("lead_time_weeks") not in (None, "") and (_num(row["lead_time_weeks"]) is None or _num(row["lead_time_weeks"]) < 0):
                errs.append(_("the lead time of {code} is a number of weeks").format(code=code))
        for row in rec.get("spares") or []:
            sp = nodes.get(str(row.get("spare") or ""))
            if sp is None or sp.get("kind") != "spare":
                errs.append(_("{id} is not a spare of this catalog").format(id=row.get("spare") or "?"))
            if _num(row.get("qty")) is None or _num(row.get("qty")) <= 0:
                errs.append(_("the quantity of the spare {id} per installed piece is a number above 0").format(id=row.get("spare") or "?"))
            if row.get("kind") and row["kind"] not in SPARE_KINDS:
                errs.append(_("the kind of a spare is one of {kinds}").format(kinds=", ".join(SPARE_KINDS)))
        if rec.get("spares") and kind == "spare":
            errs.append(_("a spare has no spares of its own"))
        if rec.get("price") not in (None, "") and (_num(rec["price"]) is None or _num(rec["price"]) < 0):
            errs.append(_("the price is a number"))
        if rec.get("price_date"):
            try:
                datetime.date.fromisoformat(str(rec["price_date"])[:10])
            except ValueError:
                errs.append(_("the price date is a date (YYYY-MM-DD)"))
        sc = str(rec.get("stock_code") or "").strip()
        if sc:
            other = next((n for n in nodes.values() if n["id"] != rec.get("id") and str(n.get("stock_code") or "").strip() == sc), None)
            if other:
                errs.append(_("the stock code {code} is used by {id} already").format(code=sc, id=other["id"]))
        return errs

    def write(self, rec: dict) -> dict:
        """Creates (no id: the catalog gives one) or changes an entry. The class of a part under a group that fixes it is not
        written again; the entry is validated first. Returns the entry written."""
        nodes = self.nodes()
        rec = {k: v for k, v in dict(rec).items() if k not in ("origin", "hash", "path", "catalog")}
        for k in ("attrs", "fields"):
            if k in rec and not rec[k]:
                rec.pop(k)
        for k in ("suppliers", "spares", "components", "documents"):
            if k in rec and not rec[k]:
                rec.pop(k)
        new = not rec.get("id")
        if not new and rec["id"] not in nodes:
            raise PartsError("unknown_entry", _("{catalog} has no entry {id}").format(catalog=self.code, id=rec["id"]))
        if not new and nodes[rec["id"]].get("kind") != rec.get("kind", nodes[rec["id"]].get("kind")):
            raise PartsError("kind_fixed", _("the kind of an entry does not change"))
        if not new:
            rec.setdefault("kind", nodes[rec["id"]].get("kind"))
        if str(rec.get("class") or "").upper() == self.class_above(rec.get("parent"), nodes) and rec.get("class"):
            rec.pop("class")                                       # fixed above: not written again
        if rec.get("class"):
            rec["class"] = str(rec["class"]).upper()
        if not new and rec.get("class") and rec["class"] != nodes[rec["id"]].get("class") and nodes[rec["id"]].get("class"):
            if self.descendants(rec["id"], nodes):
                raise PartsError("class_fixed", _("the class of a group with entries under it does not change"))
        errs = self.validate(rec, nodes)
        if errs:
            raise PartsError("invalid", "; ".join(errs))
        if new:
            rec["id"] = self.next_code(rec["kind"], rec.get("class") or self.class_above(rec.get("parent"), nodes))
        rec["updated"] = _now()
        ordered = {k: rec[k] for k in ("id", "kind", "parent", "name") if k in rec}
        ordered.update({k: v for k, v in rec.items() if k not in ordered})
        if not ordered.get("parent"):
            ordered.pop("parent", None)
        _write_json(self.nodes_dir / f"{ordered['id']}.json", ordered)
        return ordered

    def duplicate(self, ident: str, changes: dict | None = None) -> dict:
        """Duplicate as…: a sister in the same group with the entry's own fields, a new code; `changes` written over them."""
        src = dict(self.node(ident))
        src.pop("id", None)
        src.pop("stock_code", None)
        src.pop("updated", None)
        for k, v in (changes or {}).items():
            if k in DICTS and isinstance(v, dict):
                src[k] = {**(src.get(k) or {}), **v}
            else:
                src[k] = v
        if src.get("kind") == "group":
            src["name"] = (changes or {}).get("name") or _("{name} (copy)").format(name=src.get("name", ""))
        return self.write(src)

    def affected(self, ident: str) -> int:
        """How many parts change when this entry changes (itself and the ones under it)."""
        n = self.node(ident)
        return (0 if n.get("kind") == "group" else 1) + self.where_children_use(ident)

    def delete(self, ident: str) -> dict:
        """To the trash of the catalog (restorable). A group with entries under it is not deleted: its entries first, or obsolete."""
        n = self.node(ident)
        if self.children(ident):
            raise PartsError("has_children", _("{id} has entries under it: delete them first, or make the whole branch obsolete").format(id=ident))
        users = [m["id"] for m in self.nodes().values() if any(str(r.get("spare")) == ident for r in m.get("spares") or [])]
        if users:
            raise PartsError("spare_used", _("{id} is the spare of {list}: take it away from them first").format(id=ident, list=", ".join(users)))
        self.trash_dir.mkdir(parents=True, exist_ok=True)
        n = dict(n)
        n["deleted"] = _now()
        _write_json(self.trash_dir / f"{ident}.json", n)
        (self.nodes_dir / f"{ident}.json").unlink(missing_ok=True)
        return n

    def restore(self, ident: str) -> dict:
        t = self.trashed().get(ident)
        if t is None:
            raise PartsError("not_in_trash", _("{id} is not in the trash of {catalog}").format(id=ident, catalog=self.code))
        if self.has(ident):
            raise PartsError("exists", _("{id} exists already").format(id=ident))
        if t.get("parent") and not self.has(t["parent"]):
            raise PartsError("no_parent", _("the group {id} it was in is not there any more: restore that first").format(id=t["parent"]))
        t = dict(t)
        t.pop("deleted", None)
        _write_json(self.nodes_dir / f"{ident}.json", t)
        (self.trash_dir / f"{ident}.json").unlink(missing_ok=True)
        return t

    def set_status(self, ident: str, status: str) -> dict:
        n = dict(self.node(ident))
        n["status"] = status
        return self.write(n)

    def start_from_class(self, cls: str) -> dict:
        """*Start from the class tree*: the groups category › family › class of a class, made when missing; returns the class group."""
        cls = cls.upper()
        if cls not in class_codes():
            raise PartsError("unknown_class", _("'{code}' is not a class of the catalog").format(code=cls))
        cat, fam = class_category(cls)
        from .i18n import ct
        names = [ct("category", cat, cat) if cat else ""] + ([ct("family", fam, fam)] if fam else [])
        parent = None
        nodes = self.nodes()
        for name in [n for n in names if n]:
            hit = next((n for n in self.children(parent, nodes) if n.get("kind") == "group" and n.get("name") == name and not n.get("class")), None)
            if hit is None:
                hit = self.write({"kind": "group", "parent": parent, "name": name})
                nodes = self.nodes()
            parent = hit["id"]
        title = class_title(cls)
        hit = next((n for n in self.children(parent, nodes) if n.get("kind") == "group" and n.get("class") == cls), None)
        return hit or self.write({"kind": "group", "parent": parent, "name": f"{cls} — {title}", "class": cls})


# ------------------------------------------------------------------------------------------------ the project side
COPY_KEYS = ("catalog", "code", "hash", "kind", "name", "description", "class", "behaviour", "maker", "model", "purchase_description", "unit",
             "stock_code", "attrs", "fields", "components", "suppliers", "spares", "price", "currency", "price_date", "price_supplier", "status", "path")


def plain_attr(spec):
    """The value of an attribute as a part keeps it: value or [value, uom] (no source, no status, no range)."""
    v, u = attr_value(spec), attr_uom(spec)
    if v in (None, ""):
        return None
    return [v, u] if u else v


def item_maker_model(item: dict, pfd: dict | None = None) -> tuple[str, str]:
    """(maker, model) of an item: its attributes maker / model, else the record of 'models' it names (maker/model)."""
    a = item.get("attrs") or {}
    maker, model = attr_value(a.get("maker")), attr_value(a.get("model"))
    if (not maker or not model) and item.get("model") and "/" in str(item["model"]):
        mk, md = str(item["model"]).split("/", 1)
        maker, model = maker or mk, model or md
    return str(maker or ""), str(model or "")


def item_part_data(item: dict, pfd: dict | None = None) -> dict:
    """What an object of a project says about the thing to buy: its class, the attributes that are not of the plant, its
    components (names, kinds, roles, their attributes), behaviour, maker and model. Tag, name, service and process values stay out."""
    cls = str(item.get("class") or "").upper()
    keep = {r["key"] for r in part_specs(cls)} if cls else set()
    attrs = {}
    for k, v in (item.get("attrs") or {}).items():
        if k in keep:
            pv = plain_attr(v)
            if pv is not None:
                attrs[k] = pv
    comps = []
    for c in item.get("components") or []:
        cc = {k: c[k] for k in ("name", "kind", "role", "direction", "description") if c.get(k)}
        ca = {k: plain_attr(v) for k, v in (c.get("attrs") or {}).items() if plain_attr(v) is not None}
        if ca:
            cc["attrs"] = ca
        comps.append(cc)
    out = {"class": cls, "attrs": attrs}
    if comps:
        out["components"] = comps
    if item.get("behaviour"):
        out["behaviour"] = item["behaviour"]
    maker, model = item_maker_model(item, pfd)
    if maker:
        out["maker"] = maker
    if model:
        out["model"] = model
    return out


def _same(a, b) -> bool:
    return json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)


def own_of(data: dict, above: dict) -> dict:
    """What a part must write itself under a group whose resolved data is `above`: only what differs (attributes key by key)."""
    out = {}
    for k, v in data.items():
        if k == "attrs":
            mine = {a: x for a, x in v.items() if not _same(attr_value(x), attr_value((above.get("attrs") or {}).get(a))) or
                    not _same(attr_uom(x) or "", attr_uom((above.get("attrs") or {}).get(a)) or "")}
            if mine:
                out["attrs"] = mine
        elif k == "class":
            if not above.get("class"):
                out[k] = v
        elif not _same(v, above.get(k)):
            out[k] = v
    return out


def conflicts(data: dict, above: dict) -> list[str]:
    """Attributes the group above gives with another value than the object has (the part would override them)."""
    out = []
    for a, x in (data.get("attrs") or {}).items():
        up = (above.get("attrs") or {}).get(a)
        if up is not None and not _same(attr_value(up), attr_value(x)):
            out.append(f"{a}: {attr_text(up)} → {attr_text(x)}")
    if above.get("class") and data.get("class") and above["class"] != data["class"]:
        out.append(f"class: {above['class']} → {data['class']}")
    return out


def group_candidates(cat: "Catalog", cls: str, data: dict | None = None) -> list[dict]:
    """The groups where a part of the class can go, best first: groups of that class (the more attributes in common the better),
    then groups without a class. [{id, name, path, class, common, differ}]"""
    nodes = cat.nodes()
    out = []
    for n in nodes.values():
        if n.get("kind") != "group":
            continue
        r = cat.resolve(n["id"], nodes)
        rc = r.get("class") or ""
        if rc and rc != cls:
            continue
        common = differ = 0
        for a, x in ((data or {}).get("attrs") or {}).items():
            up = (r.get("attrs") or {}).get(a)
            if up is None:
                continue
            if _same(attr_value(up), attr_value(x)):
                common += 1
            else:
                differ += 1
        out.append({"id": n["id"], "name": n.get("name", ""), "path": " › ".join(r["path"] + [n.get("name", "")]), "class": rc,
                    "common": common, "differ": differ, "status": r["status"]})
    out.sort(key=lambda g: (g["class"] != cls, g["differ"] > 0, -g["common"], g["differ"], g["path"]))
    return out


def equality_key(data: dict, without: tuple = ()) -> str:
    """Two objects are the same thing to buy when class, attributes (less `without`) and components are equal."""
    a = {k: attr_value(v) for k, v in (data.get("attrs") or {}).items() if k not in without}
    comps = sorted((c.get("kind", ""), c.get("role", "")) for c in data.get("components") or [])
    return json.dumps([data.get("class"), a, comps, data.get("maker", ""), data.get("model", "")], sort_keys=True, ensure_ascii=False)


def project_copy(cat: "Catalog", code: str) -> dict:
    """The copy of a part kept in a project (pfd_model.json › parts): the part resolved, flat, with its catalog, code and hash."""
    r = cat.resolve(code)
    out = {k: r[k] for k in COPY_KEYS if k in r and k not in ("code",)}
    out["code"] = r["id"]
    out["catalog"] = cat.code
    out["copied"] = _now()[:10]
    return out


def part_ref(cat_code: str, code: str) -> str:
    return f"{cat_code}:{code}"


def split_ref(ref: str) -> tuple[str, str]:
    cat, _sep, code = str(ref or "").partition(":")
    return (cat, code) if code else ("", cat)


def item_from_part(copy: dict, status: str = "confirmed") -> dict:
    """What an object of the project receives from a part: attributes (source vendor), components, behaviour; maker / model as
    attributes. The caller keeps tag, name, service, process values and connections."""
    attrs = {}
    for k, v in (copy.get("attrs") or {}).items():
        val, uom = attr_value(v), attr_uom(v)
        attrs[k] = [val, uom, "vendor", status]
    for k in SCALAR_ATTRS:
        if copy.get(k):
            attrs[k] = [copy[k], None, "vendor", status]
    out = {"attrs": attrs}
    if copy.get("components"):
        out["components"] = [dict(c) for c in copy["components"]]
    if copy.get("behaviour"):
        out["behaviour"] = copy["behaviour"]
    return out


# ------------------------------------------------------------------------------------------------ 0.15.67: matching
def _pn(v) -> int | None:
    m = re.match(r"^\s*(?:PN|CL|CLASS)?\s*(\d+)", str(v or ""), re.I)
    return int(m[1]) if m else None


def default_match_keys(cls: str) -> list[str]:
    """The matching keys of the program for a class (a catalog can have its own: catalog.json › match_keys)."""
    if cls in DEFAULT_MATCH_KEYS:
        return list(DEFAULT_MATCH_KEYS[cls])
    if is_valve(cls):
        return list(DEFAULT_MATCH_KEYS["_valves"])
    if is_instrument(cls):
        known = {r["key"] for r in attr_specs(cls)}
        return [k for k in DEFAULT_MATCH_KEYS["_instruments"] if k in known]
    return [r["key"] for r in part_specs(cls) if r.get("level") == "R"][:6]


def compare_key(key: str, want, have) -> str:
    """How the value of a part (`have`) answers the value of an object (`want`) for one key: equal, conflict (the part is LESS
    than the object asks: another size, a lower rating, another material, another connection, the opposite fail position) or
    differ. The same reading of sizes, ratings, materials and connections as the review of the P&ID against the line class."""
    from .ops.review import _connection, _dn, _grades, _rating
    w, h = attr_value(want), attr_value(have)
    if str(w).strip().lower() == str(h).strip().lower():
        return "equal"
    if key in ("size", "line_size"):
        a, b = _dn(w), _dn(h)
        return "equal" if a and a == b else "conflict"
    if key == "rating":
        if _rating(w) == _rating(h):
            return "equal"
        a, b = _pn(w), _pn(h)
        if a and b and str(_rating(w))[:2] == str(_rating(h))[:2]:
            return "conflict" if b < a else "differ"
        return "conflict"
    if key in ("body_material", "material", "wetted_material", "casing_material"):
        def grades(v):
            g = _grades(v) or _grades(re.sub(r"(?i)\b(?:AISI|SS|INOX)\s*", " ", str(v or "")).replace("-", " "))
            g |= {x.lower() for x in re.findall(r"(?i)(?<!\d)(304L?|316L?|316Ti|904L)(?!\d)", str(v or ""))}
            return g
        a, b = grades(w), grades(h)
        if a and b and (a & b or any(x.rstrip("l") == y.rstrip("l") for x in a for y in b)):
            return "equal" if a == b else "differ"
        return "conflict"
    if key == "connection":
        a, b = _connection(w), _connection(h)
        return "equal" if a and a == b else "conflict"
    if key == "fail_position":
        return "conflict"
    return "differ"


def match(cat: "Catalog", data: dict, part: dict) -> dict:
    """How well a part answers an object (item_part_data of the object, the part resolved):
    {outcome: sure | probable | none | conflict, equal: [keys], differ: [...], missing: [...], conflicts: [...], score}.
    sure = maker and model equal, or every matching key of the class equal; probable = the first keys equal and none in conflict;
    conflict = the part is less than the object asks on some key (never accepted in bulk)."""
    cls = data.get("class")
    if part.get("class") != cls:
        return {"outcome": "none", "equal": [], "differ": [], "missing": [], "conflicts": [], "score": -1}
    keys = cat.match_keys(cls) if cat is not None else default_match_keys(cls)
    a, b = data.get("attrs") or {}, part.get("attrs") or {}
    eq, diff, miss, conf = [], [], [], []
    for k in keys:
        if a.get(k) in (None, "") and b.get(k) in (None, ""):
            continue
        if a.get(k) in (None, "") or b.get(k) in (None, ""):
            miss.append(k)
            continue
        how = compare_key(k, a[k], b[k])
        (eq if how == "equal" else conf if how == "conflict" else diff).append(k)
    mm = bool(data.get("maker") and data.get("model") and str(data["maker"]).lower() == str(part.get("maker", "")).lower()
              and str(data["model"]).lower() == str(part.get("model", "")).lower())
    main = [k for k in keys[:3] if a.get(k) not in (None, "") or b.get(k) not in (None, "")]
    if conf:
        outcome = "conflict"
    elif mm or (eq and not diff and not miss):
        outcome = "sure"
    elif eq and not any(k in diff for k in main):
        outcome = "probable"
    else:
        outcome = "none"
    score = len(eq) * 10 - len(diff) * 3 - len(miss) - len(conf) * 20 + (50 if mm else 0)
    return {"outcome": outcome, "equal": eq, "differ": diff, "missing": miss, "conflicts": conf, "score": score, "maker_model": mm}


def candidates(cats: list["Catalog"], data: dict, limit: int = 20) -> list[dict]:
    """The parts of the catalogs (active, of the class) ordered by how well they answer the object: [{catalog, part, match}]."""
    out = []
    for cat in cats:
        for r in cat.search("", data.get("class", ""), "", "active", "", "", ("part",)):
            out.append({"catalog": cat.code, "part": r, "match": match(cat, data, r)})
    order = {"sure": 0, "probable": 1, "conflict": 2, "none": 3}
    out.sort(key=lambda x: (order[x["match"]["outcome"]], -x["match"]["score"], x["part"]["id"]))
    return out[:limit] if limit else out
