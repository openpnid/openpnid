"""ModelFile — read/write access to the JSON model files for the web editor.

The web editor edits the model FILES (bfd_model.json, pfd_model.json, balance_model.json, ctrl_model.json), never the database:
after an edit the user runs `load` from the dashboard. Every save keeps the previous version
as <file>.bak. Form values <-> JSON conversion follows webui/forms.json; multi-line fields
('lines' type) use the compact one-record-per-line formats below.
"""

import json
import re
import shutil
from datetime import datetime
from pathlib import Path

from ..i18n import _, ct

FORMS_FILE = Path(__file__).resolve().parent / "forms.json"
from ..db import ProjectDB

DEFAULT_MODELS = ProjectDB.DEFAULT_MODELS


def _num(txt: str):
    try:
        return int(txt)
    except ValueError:
        return float(txt)


# ------------------------------------------------------------ line formats
# each: (to_lines(value) -> list[str], from_lines(list[str]) -> value)

ATTR_STATUS = ("proposed", "wip", "confirmed")
ATTR_SOURCES = ("design", "vendor", "calc", "assumption", "blueprint")


def attrs_to_lines(d: dict) -> list[str]:
    out = []
    for k, v in (d or {}).items():
        if isinstance(v, dict):      # ranged: key = design uom [source] (status) target=.. min=.. max=..
            s = f"{k} = {v.get('design', v.get('value', ''))}" + (f" {v['uom']}" if v.get("uom") else "") + (f" [{v['source']}]" if v.get("source") else "") \
                + (f" ({v['status']})" if v.get("status") else "") + "".join(f" {q}={v[q]}" for q in ("target", "min", "max") if v.get(q) is not None)
            out.append(s)
        elif isinstance(v, list):
            v = list(v) + [None] * (4 - len(v))
            s = f"{k} = {v[0]}" + (f" {v[1]}" if v[1] else "") + (f" [{v[2]}]" if v[2] else "") + (f" ({v[3]})" if v[3] else "")
            out.append(s)
        else:
            out.append(f"{k} = {v}")
    return out


def attrs_from_lines(lines: list[str]) -> dict:
    """key = value [uom] [[source]] [(status)] [target=x] [min=x] [max=x]  — status: proposed | wip | confirmed (default wip)"""
    d = {}
    for ln in lines:
        if "=" not in ln:
            raise ValueError(_("attribute line without '=': {line!r}").format(line=ln))
        k, rest = ln.split("=", 1)
        rng = {}
        for tok in list(rest.split()):
            if tok.startswith(("target=", "min=", "max=")):
                q, val = tok.split("=", 1)
                rng[q] = _num(val) if val.lstrip("-").replace(".", "", 1).isdigit() else val
                rest = rest.replace(tok, "", 1)
        parts = rest.split()
        if not parts:
            raise ValueError(_("attribute without value: {line!r}").format(line=ln))
        source = status = None
        if parts[-1].startswith("(") and parts[-1].endswith(")"):
            status = parts.pop()[1:-1]
            if status not in ATTR_STATUS:
                raise ValueError(_("attribute {key}: status must be one of {allowed}: {line!r}").format(key=k.strip(), allowed=ATTR_STATUS, line=ln))
        if parts and parts[-1].startswith("[") and parts[-1].endswith("]"):
            source = parts.pop()[1:-1]
            if source not in ATTR_SOURCES:
                raise ValueError(_("attribute {key}: source must be one of {allowed}: {line!r}").format(key=k.strip(), allowed=ATTR_SOURCES, line=ln))
        if not parts:
            raise ValueError(_("attribute without value: {line!r}").format(line=ln))
        try:
            value = _num(parts[0])
            uom = " ".join(parts[1:]) or None
        except ValueError:
            value, uom = " ".join(parts), None
        if rng:
            spec = {"design": value, **rng}
            if uom:
                spec["uom"] = uom
            if source:
                spec["source"] = source
            if status:
                spec["status"] = status
            d[k.strip()] = spec
            continue
        spec = [value, uom, source, status]
        while spec and spec[-1] is None:
            spec.pop()
        d[k.strip()] = spec if len(spec) > 1 else value
    return d


def consumption_to_lines(d: dict) -> list[str]:
    return [f"{case} {ut} {v}" for case, uts in (d or {}).items() for ut, v in uts.items()]


def consumption_from_lines(lines: list[str]) -> dict:
    """CASE UTILITY value"""
    d = {}
    for ln in lines:
        p = ln.split()
        if len(p) != 3:
            raise ValueError(_("consumption line must be 'CASE UTILITY value': {line!r}").format(line=ln))
        d.setdefault(p[0], {})[p[1]] = _num(p[2])
    return d


def components_to_lines(lst: list) -> list[str]:
    out = []
    for c in lst or []:
        s = f"{c['name']} {c['kind']}"
        if c.get("direction"):
            s += f" {c['direction']}"
        if c.get("description"):
            s += f" {c['description']}"
        out.append(s)
    return out


KINDS = ("nozzle", "shaft", "electrical", "signal", "internal", "spare_part", "other")
DIRS = ("in", "out", "bidir")


def components_from_lines(lines: list[str]) -> list:
    """name kind [direction] [description...]"""
    out = []
    for ln in lines:
        p = ln.split()
        if len(p) < 2 or p[1] not in KINDS:
            raise ValueError(_("component line must be 'name kind [direction] [description]': {line!r}").format(line=ln))
        c = {"name": p[0], "kind": p[1]}
        rest = p[2:]
        if rest and rest[0] in DIRS:
            c["direction"] = rest.pop(0)
        if rest:
            c["description"] = " ".join(rest)
        out.append(c)
    return out


def codes_to_lines(lst: list) -> list[str]:
    return [" ".join(str(x) for x in (lst or []))]


def codes_from_lines(lines: list[str]) -> list:
    """codes separated by spaces (one or more lines)"""
    return [tok for ln in lines for tok in ln.split()]


def outputs_to_lines(lst: list) -> list[str]:
    out = []
    for o in lst or []:
        ref = o.get("tag") or o.get("to") or ""
        ref = f'"{ref}"' if " " in ref else ref                 # a name with spaces is quoted
        s = f"{ref} {o.get('range_low', 0)} {o.get('range_high', 100)} {o.get('action', 'direct')}"
        if o.get("note"):
            s += f" {o['note']}"
        out.append(s)
    return out


def outputs_from_lines(lines: list[str]) -> list:
    """REF [range_low range_high] [direct|reverse] [note...] — REF = tag, role, or a name in double quotes"""
    out = []
    for ln in lines:
        ln = ln.strip()
        if ln.startswith('"'):
            end = ln.find('"', 1)
            if end < 0:
                raise ValueError(_("missing closing quote: {line!r}").format(line=ln))
            ref, rest = ln[1:end].strip(), ln[end + 1:].split()
        else:
            p = ln.split()
            if not p:
                continue
            ref, rest = p[0], p[1:]
        o = {"tag": ref}
        if len(rest) >= 2:
            try:
                lo, hi = _num(rest[0]), _num(rest[1])
            except ValueError:                       # not two numbers: no range given, the tokens are action / note
                lo = hi = None
            if lo is not None:
                if not (0 <= lo < hi <= 100):
                    raise ValueError(_("range must be 0 <= low < high <= 100: {line!r}").format(line=ln))
                if (lo, hi) != (0, 100):
                    o["range_low"], o["range_high"] = lo, hi
                rest = rest[2:]
        if rest and rest[0] in ("direct", "reverse"):
            if rest[0] != "direct":
                o["action"] = rest[0]
            rest = rest[1:]
        if rest:
            o["note"] = " ".join(rest)
        out.append(o)
    return out


def ports_to_lines(lst: list) -> list[str]:
    return [f"{p['code']} {p.get('direction', 'in')} {p.get('name', '')}".rstrip() for p in lst or []]


def ports_from_lines(lines: list[str]) -> list:
    """CODE in|out|bidir [name...] (0.15.38: the form has a table now; this stays for older callers)"""
    out = []
    for ln in lines:
        p = ln.split()
        if len(p) < 2 or p[1] not in ("in", "out", "bidir"):
            raise ValueError(_("port line must be 'CODE in|out|bidir [name]': {line!r}").format(line=ln))
        out.append({"code": p[0], "direction": p[1], "name": " ".join(p[2:]) or p[0]})
    return out


def limits_to_lines(lst: list) -> list[str]:
    return [f"{t} {p}" for t, p in (lst or [])]


def limits_from_lines(lines: list[str]) -> list:
    """temperature °C and maximum pressure bar(g), one pair per line"""
    out = []
    for ln in lines:
        p = ln.replace(",", " ").split()
        if len(p) != 2:
            raise ValueError(_("limit line must be 'temperature pressure': {line!r}").format(line=ln))
        out.append([float(p[0]), float(p[1])])
    return out


def dn_to_lines(d: dict) -> list[str]:
    return [f"{dn} {t.get('od_mm', '')} {t.get('wall_mm', '')}" for dn, t in sorted((d or {}).items(), key=lambda kv: int(kv[0]))]


def dn_from_lines(lines: list[str]) -> dict:
    """DN od_mm wall_mm, one size per line"""
    out = {}
    for ln in lines:
        p = ln.replace(",", " ").split()
        if len(p) != 3:
            raise ValueError(_("size line must be 'DN od_mm wall_mm': {line!r}").format(line=ln))
        out[str(int(p[0]))] = {"od_mm": float(p[1]), "wall_mm": float(p[2])}
    return out


def taps_to_lines(lst: list) -> list[str]:
    out = []
    for t in lst if isinstance(lst, list) else []:
        if not isinstance(t, dict):                  # written by hand: shown as it is, the Save says what is wrong
            out.append(str(t))
            continue
        s = f"{t.get('name') or 'new'} {t.get('role') or '-'} {t.get('item') or '-'}"
        if t.get("after"):
            s += f" after {t['after']}"
        if t.get("note"):
            s += f" # {t['note']}"
        out.append(s)
    return out


def taps_from_lines(lines: list[str]) -> list:
    """NAME ROLE ITEM [after REF] [# note], one tap per line (0.13.0); NAME 'new' (or '+') for a tap the Load will name"""
    out = []
    for ln in lines:
        body, _sep, note = ln.partition("#")
        p = body.split()
        if len(p) < 2 or (len(p) > 3 and (len(p) != 5 or p[3] != "after")):
            raise ValueError(_("tap line must be 'NAME ROLE ITEM [after REF]': {line!r}").format(line=ln))
        t = {}
        if p[0] not in ("new", "+", "-"):
            t["name"] = p[0]
        if p[1] != "-":
            t["role"] = p[1]
        if len(p) > 2 and p[2] != "-":
            t["item"] = p[2]
        if len(p) == 5:
            t["after"] = p[4]
        if note.strip():
            t["note"] = note.strip()
        out.append(t)
    return out


def calc_from_form(form: dict, t: str, errors: list):
    """0.15.26: ci.<i>.alias / kind / source / uom -> [{alias, kind, source?, uom?}] (rows without alias dropped);
    co.alias / co.uom -> {alias, uom}."""
    from ..calc_formula import ALIAS_RE
    if t == "calc_output":
        out = {k: (form.get(f"co.{k}") or "").strip() for k in ("alias", "uom")}
        if out["alias"] and not ALIAS_RE.match(out["alias"]):
            errors.append(_("output: alias '{alias}' — letters, digits and _, not starting with a digit").format(alias=out["alias"]))
        return {k: v for k, v in out.items() if v}
    rows = {}
    for k, v in form.items():
        m = re.fullmatch(r"ci\.(\d+)\.(alias|kind|source|uom)", k)
        if m:
            rows.setdefault(int(m[1]), {})[m[2]] = (v or "").strip()
    out = []
    for i in sorted(rows):
        r = rows[i]
        if not r.get("alias"):
            continue
        if not ALIAS_RE.match(r["alias"]):
            errors.append(_("input: alias '{alias}' — letters, digits and _, not starting with a digit").format(alias=r["alias"]))
        rec = {"alias": r["alias"], "kind": r.get("kind") if r.get("kind") in ("signal", "parameter") else "signal"}
        if rec["kind"] == "signal" and r.get("source"):
            rec["source"] = r["source"]
        if r.get("uom"):
            rec["uom"] = r["uom"]
        out.append(rec)
    return out


def calc_migrate_and_check(rec: dict, old: dict) -> list[str]:
    """0.15.26: a CALC of before keeps its formula and its inputs in the text attributes 'formula' and 'inputs': they move into the
    fields (nothing lost: every word of 'inputs' becomes an input, its source when it is a tag). Then the formula is checked
    (calc_formula.check): an error stops the save when the formula was changed; a formula left as it was (or just moved) is saved
    and the Check reports it."""
    from ..calc_formula import ALIAS_RE, check
    attrs = rec.get("attrs") if isinstance(rec.get("attrs"), dict) else {}
    if "formula" in attrs:
        val = attrs.pop("formula")
        val = val[0] if isinstance(val, list) and val else val
        if val not in (None, "") and not str(rec.get("formula") or "").strip():
            rec["formula"] = str(val)
    if "inputs" in attrs:
        val = attrs.pop("inputs")
        val = val[0] if isinstance(val, list) and val else val
        have = {i.get("alias") for i in rec.get("inputs") or []} | {i.get("source") for i in rec.get("inputs") or []}
        ins = list(rec.get("inputs") or [])
        for k, word in enumerate(re.findall(r"[^\s,;]+", str(val or "")), start=1):
            if word in have:
                continue
            alias = word if ALIAS_RE.match(word) else f"IN{len(ins) + 1}"
            ins.append({"alias": alias, "kind": "signal", "source": word})
            have |= {alias, word}
        if ins:
            rec["inputs"] = ins
    if not attrs and "attrs" in rec:
        rec.pop("attrs")
    formula = str(rec.get("formula") or "").strip()
    if not formula:
        rec.pop("formula", None)
        return []
    rec["formula"] = formula
    errors, _warnings = check(formula, (rec.get("output") or {}).get("alias", ""), [i["alias"] for i in rec.get("inputs") or []])
    old_formula = str(old.get("formula") or "").strip() or _old_attr(old)
    if formula == old_formula:                 # unchanged, or just moved from the attribute: saved, the Check reports it
        return []
    return errors


def _old_attr(old: dict) -> str:
    v = (old.get("attrs") or {}).get("formula") if isinstance(old.get("attrs"), dict) else None
    v = v[0] if isinstance(v, list) and v else v
    return str(v or "").strip()


LINE_FORMATS = {
    "taps": (taps_to_lines, taps_from_lines),
    "limits": (limits_to_lines, limits_from_lines),
    "dn_table": (dn_to_lines, dn_from_lines),
    "attrs": (attrs_to_lines, attrs_from_lines),
    "ports": (ports_to_lines, ports_from_lines),
    "consumption": (consumption_to_lines, consumption_from_lines),
    "components": (components_to_lines, components_from_lines),
    "codes": (codes_to_lines, codes_from_lines),
    "outputs": (outputs_to_lines, outputs_from_lines),
}


# ------------------------------------------------------------------ files
class ModelFile:
    def __init__(self, root: Path, key: str, path: Path, spec: dict):
        self.root, self.key, self.path, self.spec = root, key, path, spec
        self.data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"level": key.upper()}

    def section(self, name: str) -> list:
        if name not in self.spec["sections"]:
            raise KeyError(_("section '{name}' not in {model}").format(name=name, model=self.key))
        return self.data.setdefault(name, [])

    def child_key(self, section: str) -> str:
        """JSON key of the children list in a record of `section` (the child section's list_key, else its name)."""
        child = self.spec["sections"][section].get("children")
        return self.spec["sections"][child].get("list_key", child)

    def children(self, section: str, index: int) -> list:
        return self.section(section)[index].setdefault(self.child_key(section), [])

    # ------------------------------------------------------ version / audit
    @property
    def version(self) -> int:
        """Version of the file as last read: _meta.version (0 for a file never saved by the dashboard)."""
        return int((self.data.get("_meta") or {}).get("version", 0))

    def version_on_disk(self) -> int:
        try:
            return int((json.loads(self.path.read_text(encoding="utf-8")).get("_meta") or {}).get("version", 0)) if self.path.exists() else 0
        except (json.JSONDecodeError, OSError, ValueError):
            return 0

    def fingerprint(self) -> str:
        """Short hash of the file on disk — what the forms carry as _version (a CLI write changes it too)."""
        import hashlib
        try:
            return hashlib.sha1(self.path.read_bytes()).hexdigest()[:12] if self.path.exists() else "new"
        except OSError:
            return "new"

    def conflict(self, form: dict) -> str | None:
        """Optimistic lock (0.10): the form carries the fingerprint of the file it was built from (_version); when the
        file on disk changed since (another user, another tab, a CLI write) the save is refused. Returns the message, or None."""
        sent = (form.get("_version") or "").strip()
        if not sent or sent == self.fingerprint():
            return None
        meta = {}
        if self.path.exists():
            try:
                meta = json.loads(self.path.read_text(encoding="utf-8")).get("_meta") or {}
            except (json.JSONDecodeError, OSError):
                pass
        return _("{file} changed since this page was opened (last saved by {user} at {when}): nothing saved — reload the page and redo the change")\
            .format(file=self.path.name, user=meta.get("modified_by") or "?", when=meta.get("modified_at") or "?")

    def save(self, user: str | None = None, what: str = "") -> None:
        """Write the file (previous version kept as .bak), bump _meta.version, record who/when, append the audit line.
        0.14.8: the rule of the phases is asked first (openpnid/phase_policy.py — the free one never refuses; a corporate one
        refuses a change to frozen data) — the dashboard and the operations of an AI save through here alike."""
        from ..phase_policy import get as policy
        ok, why = policy().can_save(self.root, self.key, self.data, user or "")
        if not ok:
            raise PermissionError(why)
        if self.path.exists():
            shutil.copy2(self.path, self.path.with_suffix(self.path.suffix + ".bak"))
        meta = dict(self.data.get("_meta") or {})
        meta.update({"version": self.version_on_disk() + 1, "modified_by": user or "", "modified_at": datetime.now().isoformat(timespec="seconds")})
        self.data["_meta"] = meta
        self.path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self._audit(user, what, meta["version"])

    def _audit(self, user, what, version) -> None:
        """00_management/audit.jsonl: one line per save from the dashboard (in the project, not in the database)."""
        try:
            f = self.root / "00_management" / "audit.jsonl"
            f.parent.mkdir(parents=True, exist_ok=True)
            with f.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), "user": user or "", "file": str(self.path.relative_to(self.root).as_posix()),
                                     "version": version, "what": what}, ensure_ascii=False) + "\n")
        except OSError:
            pass

    # --------------------------------------------------- form <-> record
    @staticmethod
    def to_form(fields: list, rec: dict) -> dict:
        out = {}
        for f in fields:
            v = rec.get(f["name"])
            if f["type"] in ("attrs_table", "components_table", "line_values", "ports_table", "calc_inputs", "calc_output"):
                out[f["name"]] = v                         # 0.15.65: the inputs / output of a CALC as they are (not a text: shown empty)
            elif f["type"] == "lines":
                out[f["name"]] = "\n".join(LINE_FORMATS[f["format"]][0](v))
            elif f["type"] == "bool":
                out[f["name"]] = bool(v) if v is not None else bool(f.get("default", False))
            else:
                out[f["name"]] = "" if v is None else str(v)
        return out

    @staticmethod
    def from_form(fields: list, form: dict, old: dict | None = None) -> dict:
        """Validate and convert; keeps keys of `old` that the form does not know (e.g. 'sub', 'id')."""
        rec = dict(old or {})
        errors = []
        for f in fields:
            name, t = f["name"], f["type"]
            raw = (form.get(name) or "").strip() if t not in ("bool", "attrs_table", "components_table", "ports_table") else form.get(name)
            if f.get("readonly") or t == "line_values":
                continue
            if t in ("calc_inputs", "calc_output"):         # 0.15.26: the inputs and the output of a CALC
                val = calc_from_form(form, t, errors)
                if val:
                    rec[name] = val
                else:
                    rec.pop(name, None)
                continue
            if t == "ports_table":                         # 0.15.38: the ports of a typical, a row each
                from .tables import ports_from_form
                val, errs, renamed = ports_from_form(form)
                errors += [_("{field}: {message}").format(field=name, message=e) for e in errs]
                if val:
                    rec[name] = val
                else:
                    rec.pop(name, None)
                rec["_renamed_ports"] = renamed            # read and taken off by the Save of the typical
                continue
            if t in ("attrs_table", "components_table"):
                from .tables import attrs_from_form, components_from_form
                val, errs = (attrs_from_form if t == "attrs_table" else components_from_form)(form)
                errors += [_("{field}: {message}").format(field=name, message=e) for e in errs]
                if t == "attrs_table":                # point 71: a safety value changed needs the reason, written in the log of its mark
                    from .. import safety as sf
                    before = (old or {}).get(name) if isinstance((old or {}).get(name), dict) else {}
                    touched = sf.changed(str(form.get("class") or (old or {}).get("class") or ""), before, val)
                    reason = (form.get("safety_reason") or "").strip()
                    if touched and not reason:
                        errors.append(_("{keys}: a safety parameter — write the reason for the change (box at the top of the attributes)").format(keys=", ".join(touched)))
                    for k in touched if reason else []:
                        val[k] = sf.log_change(before.get(k), val[k], str(form.get("_who") or ""), reason)
                if t == "components_table":          # the row table knows nothing of the components' attributes: keep them by name
                    old_attrs = {c.get("name"): c.get("attrs") for c in (old or {}).get(name, []) if c.get("attrs")}
                    for c in val:
                        if c["name"] in old_attrs:
                            c["attrs"] = old_attrs[c["name"]]
                if val:
                    rec[name] = val
                else:
                    rec.pop(name, None)
                continue
            try:
                if t == "bool":
                    val = 1 if raw in ("on", "1", "true", True) else 0
                    if val == (0 if f.get("default") else 1):      # differs from the default: store it
                        rec[name] = val
                    else:                                           # equals the default: omit the key
                        rec.pop(name, None)
                    continue
                if raw == "":
                    if f.get("required"):
                        errors.append(_("{field}: required").format(field=name))
                    rec.pop(name, None)
                    continue
                if t == "int":
                    val = int(raw)
                elif t == "float":
                    val = float(raw)
                elif t == "lines":
                    lines = [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("#")]
                    val = LINE_FORMATS[f["format"]][1](lines)
                elif t == "choice" and f.get("source") in ("endpoints:PFD", "equipment"):
                    val = int(raw) if raw.isdigit() else raw        # equipment id; terminals stay text
                else:
                    val = raw
                rec[name] = val
            except ValueError as e:
                errors.append(_("{field}: {message}").format(field=name, message=e))
        cls = rec.get("class")
        if cls == "CALC" and any(f["type"] == "formula" for f in fields):
            errors += calc_migrate_and_check(rec, old or {})
        for f in fields:              # fields of other classes are dropped (pv on a pump, drives on a loop…)
            if cls and ((f.get("classes") and cls not in f["classes"]) or cls in f.get("skip_classes", [])):
                rec.pop(f["name"], None)
        return rec, errors


class Models:
    """All model files of a project + the form definitions."""

    def __init__(self, db):
        self.db = db
        self.forms = json.loads(FORMS_FILE.read_text(encoding="utf-8"))
        cfg = db.config.get("toolchain", {}).get("models", {})
        self.files = {}
        for key, spec in self.forms["files"].items():
            path = db.root / cfg.get(key, DEFAULT_MODELS[key])
            self.files[key] = ModelFile(db.root, key, path, spec)

    def reload(self):
        self.__init__(self.db)

    def choice_groups(self, field: dict) -> list[tuple[str, list[tuple[str, str]]]] | None:
        """0.10.8: option groups (category > family) for the class select; None for the other choice fields."""
        if field.get("source") != "catalog:classes":
            return None
        out = []
        for cat, fams in self.db.class_tree():
            items = []
            for fam, lst in fams:
                prefix = f"{ct('family', fam, fam)}: " if fam else ""
                items += [(c, f"{c} — {prefix}{ct('class', c, d)}") for c, d in lst]
            out.append((ct("category", cat, cat), items))
        return out

    def choices(self, field: dict, file_key: str) -> list[tuple[str, str]]:
        """(value, label) options for a choice field."""
        src = field.get("source", "static")
        if src == "static":
            return [(o, o) for o in field.get("options", [])]
        if src.startswith("section:"):
            sec = src.split(":", 1)[1]
            mf = self.files[field.get("file", file_key)]
            key = mf.spec["sections"][sec]["key"]
            out = [("*", _("* — every state"))] if field.get("any_state") else []     # 0.10.15: alarms, thresholds
            for rec in mf.data.get(sec, []):
                code = "".join(str(rec.get(k, "")) for k in key) if field.get("full_key") else str(rec.get(key[-1], ""))   # 0.11.3: unit = cell + unit
                if code != "*":
                    out.append((code, f"{code} — {rec.get('name', '')}"))
            return out
        if src == "catalog:classes":
            cat = self.db.catalog
            return [(c, f"{c} — {ct('class', c, d)}") for c, d in cat["codes"].items()] + \
                   [(c, _("{code} — {description} (instrument)").format(code=c, description=ct("class", c, d))) for c, d in cat.get("instrument_codes", {}).items()]
        if src == "catalog:behaviours":
            return [(r["code"], f"{r['code']} — {ct('behaviour', r['code'], r['name'])}") for r in self.db.rows("SELECT code, name FROM behaviour ORDER BY code")]
        if src == "equipment":
            return [(str(e["id"]), f"#{e['id']} — {e.get('name', '')} ({e.get('unit', '')})")
                    for e in self.files["pfd"].data.get("equipment", []) if e.get("id") is not None]
        if src.startswith("tags"):          # tags[:flag] — tagged items from the DATABASE (load the PFD first) + TYPICAL.role entries
            flag = src.split(":", 1)[1] if ":" in src else None
            flag = flag if flag in ("has_setpoint", "has_alarm", "has_threshold", "is_controller", "can_be_pv", "can_be_output", "can_be_interlocked") else None
            roles = []
            for r in self.db.rows("SELECT typical, role, class_code, behaviour, name FROM v_typical ORDER BY typical, sort"):
                beh = r["behaviour"] or self.db.default_behaviour(r["class_code"])
                if flag and not self.db.scalar(f"SELECT {flag} FROM behaviour WHERE code = ?", (beh,)):
                    continue
                roles.append((f"{r['typical']}.{r['role']}", _("{role} — {name} (every instance)").format(role=f"{r['typical']}.{r['role']}", name=r["name"])))
            where = ("WHERE e.typical_code IS NULL" + (f" AND b.{flag} = 1" if flag else ""))   # instance objects: only through TYPICAL.role
            tags = [(r["tag15p"], f"{r['tag15p']} — {r['name']} ({r['equipment']})")
                    for r in self.db.rows(f"SELECT b.tag15p, b.name, b.equipment FROM v_behaviour b JOIN equipment e ON e.id = b.equipment_id {where} ORDER BY b.tag15p")]
            return roles + tags
        if src == "catalog:deliverables":
            from ..gantt_export import PDP_DIR
            t = json.loads((PDP_DIR / "pdp_template.json").read_text(encoding="utf-8"))
            return [(d["id"], f"{d['id']} — {ct('pdp', 'deliverable.' + d['id'], d['title'])}") for d in t["deliverables"]]
        if src == "services":                     # 0.11: line services (base catalog + the project's)
            return [(r["code"], f"{r['code']} — {r['title']}" + (" (" + _("project") + ")" if r["project"] else ""))
                    for r in self.db.rows("SELECT code, title, project FROM line_service ORDER BY project, sort, code")]
        if src == "catalog:models":
            return [(f"{m['maker']}/{m['model']}", f"{m['maker']}/{m['model']}") for m in self.files["pfd"].data.get("models", [])]
        if src.startswith("endpoints:"):
            level = src.split(":", 1)[1]
            terms = [(t["code"], f"{t['code']} — {t.get('name', '')}") for t in self.files["bfd"].data.get("terminals", [])]
            if level == "BFD":
                units = [(u["code"], f"{u['cell']}{u['code']} — {u.get('name', '')}") for u in self.files["bfd"].data.get("units", [])]
                return units + terms
            eqs = [(str(e["id"]), f"#{e['id']} — {e.get('name', '')} ({e.get('unit', '')})")
                   for e in self.files["pfd"].data.get("equipment", []) if e.get("id") is not None]
            return eqs + terms + [("open", _("open — not connected (the equipment it reached was deleted)"))]   # 0.15.3
        return []

    def key_of(self, file_key: str, section: str, rec: dict) -> str:
        """Readable key of a record (the 'key' fields of its section) for the audit log."""
        key = self.files[file_key].spec["sections"].get(section, {}).get("key", [])
        return "/".join(str(rec.get(k, "")) for k in key) if key else str(rec.get("name") or rec.get("code") or "")

    def label(self, field: dict, file_key: str, value) -> str:
        if field["type"] != "choice" or value in (None, ""):
            return "" if value is None else str(value)
        for v, lab in self.choices(field, file_key):
            if v == str(value):
                return lab
        return str(value)
