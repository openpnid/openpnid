"""Editable tables of the guided form for a tagged item: attributes and components.

Attributes: one row per catalog key of the item's class (attr_catalog.json: common keys + class keys,
grouped, with uom, level R/D/V and suggested options), plus the item's attributes not in the catalog,
plus empty rows for new keys. Columns: value, uom, source, status. An empty value = attribute not stored.

Status rules (decided with the engineer):
  proposed  = suggested (catalog default / Claude), not validated
  wip       = entered or changed by the engineer, not final — a changed 'proposed' value becomes wip
  confirmed = final, chosen BY HAND in the status column; a changed 'confirmed' value goes back to wip
The software never sets 'confirmed' by itself.

Components: rows name, kind, direction, description (+ empty rows; JS 'add row').
Field names: a.<i>.key / a.<i>.value / a.<i>.uom / a.<i>.source / a.<i>.status / a.<i>.old ;  c.<i>.name ...
"""

import html
import json
from pathlib import Path

from ..i18n import _, ct
from ..db import catalog_rules, variant_text

E = html.escape
CATALOG_FILE = Path(__file__).resolve().parents[1] / "attr_catalog.json"
COMPONENT_CATALOG_FILE = Path(__file__).resolve().parents[1] / "component_catalog.json"
SOURCES = ("design", "vendor", "calc", "assumption", "blueprint")
STATUS = ("proposed", "wip", "confirmed")
KINDS = ("nozzle", "shaft", "electrical", "signal", "internal", "spare_part", "other")
DIRS = ("", "in", "out", "bidir")
LEVEL_HELP = {"R": "needed for the RFQ", "D": "datasheet", "V": "filled by the vendor"}      # English source of catalog "label" level.*

JS = """<script>
function addRow(tid){var t=document.getElementById(tid).tBodies[0];var tpl=t.rows[t.rows.length-1];var n=tpl.cloneNode(true);
var i=0;t.querySelectorAll('input,select').forEach(function(e){var m=e.name.match(/\\.(\\d+)\\./);if(m)i=Math.max(i,parseInt(m[1])+1);});
n.querySelectorAll('input,select').forEach(function(e){e.name=e.name.replace(/\\.\\d+\\./,'.'+i+'.');if(e.tagName=='INPUT')e.value='';});n.querySelectorAll('a,span.help').forEach(function(e){e.remove();});t.appendChild(n);}
function delRow(b){var tr=b.closest('tr');var t=tr.parentNode;if(t.rows.length>1)t.removeChild(tr);else tr.querySelectorAll('input').forEach(function(e){e.value='';});}
</script>"""


def _x_cell() -> str:
    """Cell with the × button that removes the row (client side only)."""
    return f"<td><button type='button' class='x' title='{E(_('remove this row (not saved)'))}' onclick='delRow(this)'>&times;</button></td>"

CSS = """
input[readonly],textarea[readonly],input.sysval{background:#eef1f4;color:#4a5560;border-color:#d5dbe0;cursor:default}
input[readonly]:focus,textarea[readonly]:focus,input.sysval:focus{outline:none;box-shadow:none;border-color:#d5dbe0}input.sysval::placeholder{color:#8a97a3;font-style:italic}
.suggest{position:absolute;z-index:1000;background:#fff;border:1px solid #9aa7b0;box-shadow:0 2px 6px rgba(0,0,0,.15);max-height:280px;overflow:auto;font-size:12px}
.suggest .sg{padding:3px 8px;cursor:pointer;border-bottom:1px solid #eef2f5}.suggest .sg.on,.suggest .sg:hover{background:#e8f4fb}.suggest small{color:#5a6a75}
table.edit td{padding:1px 3px}table.edit input,table.edit select{width:100%;max-width:none;padding:2px;font-size:12px;box-sizing:border-box}
table.edit tr.grp td{background:#e8f4fb;font-weight:bold;color:#0369a3}table.edit td.key{font-family:Liberation Mono,monospace;font-size:12px;white-space:nowrap}
table.edit td.rng{white-space:nowrap}table.edit td.rng input{width:62px;max-width:62px;margin-right:2px}table.edit td.rng input.r{background:#f7fbfe}
table.edit tr.st-proposed input.v{color:#a33e03;font-style:italic}table.edit tr.st-confirmed input.v{color:#18a303;font-weight:bold}
table.edit button.x{border:0;background:none;color:#a33e03;font-weight:bold;cursor:pointer;font-size:14px;padding:0 4px}
.lvl{font-size:11px;font-weight:bold;padding:0 4px;border-radius:3px}.lvl.R{background:#a33e03;color:#fff}.lvl.D{background:#d6dee3}.lvl.V{background:#fff;border:1px solid #d6dee3}
"""


class AttrCatalog:
    def __init__(self):
        self.data = json.loads(CATALOG_FILE.read_text(encoding="utf-8")) if CATALOG_FILE.exists() else {}

    def rows(self, cls: str) -> list[dict]:
        if not self.data:
            return []
        base = self.base(cls)
        entry = self.data["classes"].get(base, {})
        own = entry.get("attrs", [])
        extra = [r for r in self.data.get("extra", {}).get(cls, []) if r["key"] not in {o["key"] for o in own}]   # 0.10.8: switch_function
        skip = set(self.data.get("extra_exclude", {}).get(cls, []))      # 0.10.8: the trip value of a switch is an alarm / threshold, not an attribute
        own = extra + [r for r in own if r["key"] not in skip]
        keys = {r["key"] for r in own} | set(entry.get("exclude_common", []))
        return own + [r for r in self.data.get("common", []) if r["key"] not in keys]

    def keys(self, cls: str) -> set:
        return {r["key"] for r in self.rows(cls)}

    def base(self, cls: str) -> str:
        """Catalog class of `cls` (aliases resolved)."""
        return self.data.get("alias", {}).get(cls, cls)

    def help_key(self, cls: str, key: str) -> str:
        """Key of the attribute help in the i18n catalog: CLASS.key for a class attribute, COMMON.key for a common one."""
        base = self.base(cls)
        own = {r["key"] for r in self.data.get("classes", {}).get(base, {}).get("attrs", [])}
        if key in {r["key"] for r in self.data.get("extra", {}).get(cls, [])}:
            return f"{cls}.{key}"                       # 0.10.8: switch_function of LS, PS, TS...
        return f"{base}.{key}" if key in own else f"COMMON.{key}"

    @property
    def provisional(self) -> bool:
        return self.data.get("status") == "provisional"


class ComponentCatalog:
    """component_catalog.json for the forms: roles per class, attribute keys per component kind (duck-typed like AttrCatalog)."""

    def __init__(self, db=None):
        if db is not None and getattr(db, "ccat", None) is not None:          # 0.15.89 (point 52): with the levels of the project
            self.data = db.ccat
        else:
            self.data = json.loads(COMPONENT_CATALOG_FILE.read_text(encoding="utf-8")) if COMPONENT_CATALOG_FILE.exists() else {}

    def rows(self, kind: str) -> list[dict]:
        return list(self.data.get("kinds", {}).get(kind, []))

    def help_key(self, kind: str, key: str) -> str:
        return f"{kind}.{key}"

    @property
    def provisional(self) -> bool:
        return self.data.get("status") == "provisional"

    def roles_for(self, cls: str, variant: str = "") -> list[tuple[str, str, str]]:
        """[(role, name, level)] expected on a class (alias resolved; 0.13.20: of its variant, when the words name one); every
        catalog role when the class has no entry."""
        rules = catalog_rules(self.data, cls, variant)
        roles = self.data.get("roles", {})
        if rules:
            return [(r["role"], roles.get(r["role"], {}).get("name", r["role"]), r["level"]) for r in rules]
        return [(code, r.get("name", code), "O") for code, r in roles.items()]

    def role(self, code: str) -> dict:
        return self.data.get("roles", {}).get(code, {})


def _split(spec):
    """-> value, uom, source, status, (target, min, max)   — the range tuple is (None, None, None) for scalars."""
    if isinstance(spec, dict):
        return (spec.get("design", spec.get("value")), spec.get("uom"), spec.get("source") or "design", spec.get("status") or "wip",
                (spec.get("target"), spec.get("min"), spec.get("max")))
    if isinstance(spec, list):
        spec = list(spec) + [None] * (4 - len(spec))
        return spec[0], spec[1], spec[2] or "design", spec[3] or "wip", (None, None, None)
    return spec, None, "design", "wip", (None, None, None)


def attr_text(spec) -> str:
    """0.11.5: one attribute as read-only text ('50 DN', 'design 0 · target 0 · 0–0 bar(g)') — the master's data on a same_as copy."""
    v, uom, _src, status, (tgt, lo, hi) = _split(spec)
    txt = f"{'' if v is None else v} {uom or ''}".strip()
    if any(x is not None for x in (tgt, lo, hi)):
        txt = f"{v} · target {tgt} · {lo}–{hi} {uom or ''}".strip()
    return f"{txt} ({status})"


def _num(txt: str):
    try:
        return int(txt) if txt.lstrip("-").isdigit() else float(txt)
    except ValueError:
        return txt


def _sel(name, options, value, cls=""):
    return (f"<select name='{name}'{cls}>" + "".join(f"<option{' selected' if o == value else ''}>{E(o)}</option>" for o in options)
            + "</select>")


def attrs_table(cat: AttrCatalog, cls: str, attrs: dict, help_section: str = "attr_help", units: list | None = None) -> str:
    """units (0.15.25): the table of the units of the project (units.table); the unit of a row is chosen from it — those of the
    quantity of the unit the catalog gives to the key; a key of the catalog without a unit offers none; a new key every unit."""
    from .. import units as un
    units = units if units is not None else un.project_units({})
    attrs = dict(attrs or {})
    rows, i, group = [], 0, None
    lists = []

    def uom_cell(i, uom, meta):
        cur = uom or (meta or {}).get("uom", "") or ""
        if meta is not None and not meta.get("uom") and not uom:      # a key without a unit (a text, a choice)
            return f"<select name='a.{i}.uom' class='uom'><option value=''></option></select>"
        q = un.quantity_of(units, (meta or {}).get("uom")) if meta and meta.get("uom") else None
        return f"<select name='a.{i}.uom' class='uom'>{un.options(units, cur, q)}</select>"

    from .. import safety as sf
    safety_any = []

    def line(key, value, uom, source, status, editable_key=False, meta=None, rng=(None, None, None), mark=None):
        nonlocal i
        v = "" if value is None else str(value)
        shield = ""                                    # point 71: a safety parameter in evidence; its mark kept through the Save
        if mark:
            tip = _("safety requirement: {ref} — {by}, {on}").format(ref=mark.get("ref", ""), by=mark.get("by", ""), on=mark.get("on", ""))
            shield = (f" <span class='safety' title='{E(tip)}' style='color:#a33e03'>&#128737;</span>"
                      f"<input type='hidden' name='a.{i}.safety' value='{E(json.dumps(mark, ensure_ascii=False))}'>")
        elif key and sf.is_catalog_safety(cls, key, cat_safety):
            shield = f" <span class='safety' title='{E(_('a safety parameter (catalog): changing it asks for the reason'))}' style='color:#888'>&#128737;</span>"
        if shield and v:
            safety_any.append(key)
        ranged = bool(meta and meta.get("range")) or any(x is not None for x in rng)
        lvl = f"<span class='lvl {meta['level']}' title='{E(ct('label', 'level.' + meta['level'], LEVEL_HELP.get(meta['level'], '')))}'>{meta['level']}</span>" if meta else ""
        dl = ""
        if meta and meta.get("options"):
            dl = f" list='dl{i}'"
            lists.append(f"<datalist id='dl{i}'>" + "".join(f"<option value='{E(o)}'>" for o in meta["options"]) + "</datalist>")
        keycell = (f"<input name='a.{i}.key' value='{E(key)}' placeholder='{E(_('new key'))}'>" if editable_key
                   else f"{E(key)}<input type='hidden' name='a.{i}.key' value='{E(key)}'>") + shield
        help_ = E(ct(help_section, cat.help_key(cls, key), meta.get("help", ""))) if meta else ""
        if ranged:      # design / target / min / max in one cell
            t, lo, hi = ("" if x is None else str(x) for x in rng)
            vcell = (f"<td class='rng'><input class='v' name='a.{i}.value' value='{E(v)}' placeholder='{E(_('design'))}' title='{E(_('design (sizing) value'))}'>"
                     f"<input class='v r' name='a.{i}.target' value='{E(t)}' placeholder='{E(_('target'))}' title='{E(_('normal operating value'))}'>"
                     f"<input class='v r' name='a.{i}.min' value='{E(lo)}' placeholder='{E(_('min'))}' title='{E(_('minimum operating value'))}'>"
                     f"<input class='v r' name='a.{i}.max' value='{E(hi)}' placeholder='{E(_('max'))}' title='{E(_('maximum operating value'))}'>"
                     f"<input type='hidden' name='a.{i}.old' value='{E(v)}|{E(status if (v or t or lo or hi) else '')}'></td>")
        else:
            vcell = (f"<td><input class='v' name='a.{i}.value' value='{E(v)}'{dl} title='{help_}'>"
                     f"<input type='hidden' name='a.{i}.old' value='{E(v)}|{E(status if v else '')}'></td>")
        rowstyle = " style='background:#fdecea'" if mark else ""
        rows.append(f"<tr class='st-{status if v else ''}'{rowstyle}><td class='key' title='{help_}'>{keycell}</td><td>{lvl}</td>{vcell}"
                    f"<td>{uom_cell(i, uom, meta)}</td>"
                    f"<td>{_sel(f'a.{i}.source', SOURCES, source or (meta or {}).get('source', 'design'))}</td>"
                    f"<td>{_sel(f'a.{i}.status', STATUS, status if v else 'wip')}</td>{x}</tr>")
        i += 1

    x = _x_cell()
    cat_safety = sf.catalog_keys()
    for meta in cat.rows(cls):
        if meta["group"] != group:
            group = meta["group"]
            rows.append(f"<tr class='grp'><td colspan='7'>{E(ct('attr_group', group, group))}</td></tr>")
        raw = attrs.pop(meta["key"], None)
        value, uom, source, status, rng = _split(raw)
        line(meta["key"], value, uom, source if value is not None else None, status, meta=meta, rng=rng, mark=sf.mark_of(raw))
    if attrs:
        rows.append(f"<tr class='grp'><td colspan='7'>{_('not in the catalog')}</td></tr>")
        for k, spec in attrs.items():
            value, uom, source, status, rng = _split(spec)
            line(k, value, uom, source, status, editable_key=True, rng=rng, mark=sf.mark_of(spec))
    rows.append(f"<tr class='grp'><td colspan='7'>{_('new keys')}</td></tr>")
    for _n in range(3):
        line("", None, None, None, "wip", editable_key=True)
    note = "<p class='help'>" + (_("Catalog keys are PROVISIONAL (from the proposal ODS, to be validated).") + " " if cat.provisional else "") + \
           _("Empty value = not stored. Status: <b>proposed</b> suggested, not validated · <b>wip</b> yours, not final "
             "(a changed proposed/confirmed value becomes wip) · <b>confirmed</b> final — choose it by hand. × removes a row. "
             "Level: <span class='lvl R'>R</span> RFQ <span class='lvl D'>D</span> datasheet <span class='lvl V'>V</span> vendor. "
             "Process quantities have four cells: design (sizing), target (normal), min, max.") + "</p>"
    if not cat.rows(cls):
        note += "<p class='warn'>" + _("No catalog keys for class '{cls}': use the new-key rows.").format(cls=E(cls or "?")) + "</p>"
    if safety_any:                                    # point 71: changing a safety value asks for the reason
        note += ("<p class='banner' style='background:#fdecea;border-color:#a33e03'>&#128737; " + E(_("Safety parameters here: {keys}. Changing one of them needs the reason:").format(keys=", ".join(safety_any)))
                 + f" <input name='safety_reason' size='50' placeholder='{E(_('reason, e.g. HAZOP action 12 closed, new set pressure'))}'></p>")
    return (f"{note}<div class='wrap'><table class='edit' id='attrs'><thead><tr><th>{_('key')}</th><th></th><th>{_('value')}</th><th>{_('uom')}</th>"
            f"<th>{_('source')}</th><th>{_('status')}</th><th></th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
            f"<p><button type='button' class='btn sec' onclick=\"addRow('attrs')\">{_('+ row')}</button></p>{''.join(lists)}")


def attrs_from_form(form: dict) -> tuple[dict, list]:
    out, errors, i = {}, [], 0
    idx = sorted({int(k.split(".")[1]) for k in form if k.startswith("a.") and k.count(".") == 2})
    for i in idx:
        g = lambda f: (form.get(f"a.{i}.{f}") or "").strip()
        key, value = g("key"), g("value")
        target, vmin, vmax = g("target"), g("min"), g("max")
        if not value and not (target or vmin or vmax):
            continue
        if not value:          # ranged attribute without a design value: the design cell takes the first of target / max / min
            value = target or vmax or vmin
        if not key:
            errors.append(_("attribute value '{value}' without a key").format(value=value))
            continue
        if " " in key:
            errors.append(_("attribute key '{key}': no spaces (use _)").format(key=key))
            continue
        old_value, _sep, old_status = g("old").rpartition("|")
        status = g("status") or "wip"
        if status not in STATUS:
            status = "wip"
        if old_status in ("proposed", "confirmed") and value != old_value and status == old_status:
            status = "wip"                                   # changed value: no longer proposed / confirmed
        source = g("source") or "design"
        try:
            v = int(value) if value.lstrip("-").isdigit() else float(value)
        except ValueError:
            v = value
        if key in out:
            errors.append(_("attribute '{key}' twice").format(key=key))
        mark = None
        if g("safety"):                     # point 71: the safety mark of the value comes back with it
            try:
                mark = json.loads(g("safety"))
            except ValueError:
                mark = None
        if target or vmin or vmax or mark:  # ranged (or marked): dict form
            d = {"design": v}
            if mark:
                d["safety"] = mark
            if target:
                d["target"] = _num(target)
            if vmin:
                d["min"] = _num(vmin)
            if vmax:
                d["max"] = _num(vmax)
            if g("uom"):
                d["uom"] = g("uom")
            if source != "design":
                d["source"] = source
            if status != "wip":
                d["status"] = status
            out[key] = d
            continue
        spec = [v, g("uom") or None, source, status]
        if spec[3] == "wip":
            spec[3] = None
            if spec[2] == "design":
                spec[2] = None
        while len(spec) > 1 and spec[-1] is None:
            spec.pop()
        out[key] = spec if len(spec) > 1 else spec[0]
    return out, errors


def components_table(components: list, cls: str = "", edit_base: str | None = None, saved: int | None = None, status: dict | None = None, variant: str = "",
                     db=None) -> str:
    """Rows name / kind / role / direction / description (+ edit link to the component form for the SAVED rows:
    saved = how many of `components` are in the file — the standard components proposed by the form have no page yet)."""
    rows, x = [], _x_cell()
    ccat = ComponentCatalog(db)
    roles = ccat.roles_for(cls, variant)
    # 0.15.41 (point 35): suggestions while typing — the roles of the class, filtered by what is typed in the code, the name, the
    # description and the synonyms (static/suggest.js); the Save refuses a role that is not among them
    sug = [{"v": code, "l": ct("comp_role", code, name), "lvl": lvl, "d": ccat.role(code).get("description", ""), "s": ccat.role(code).get("synonyms", [])}
           for code, name, lvl in roles]
    dl = "<script type='application/json' id='sugroles'>" + json.dumps(sug, ensure_ascii=False).replace("</", "<\\/") + "</script>"
    existing = list(components or [])
    linkable = len(existing) if saved is None else min(saved, len(existing))
    lst = existing or [{}]                     # 0.12.3: no blank rows after the saved ones (they came back after every Save): '+ row' adds one
    for i, c in enumerate(lst):
        na = len(c.get("attrs") or {})
        if edit_base and i < linkable:
            link = (f"<a class='btn sec' href='{edit_base}/{i}/edit' title='{E(_('attributes of the component (size, connection, position…)'))}'>{E(_('edit'))}"
                    + (f" <span class='k'>{na}</span>" if na else "") + "</a>")
        elif edit_base and i < len(existing):
            link = f"<span class='help'>{E(_('save first'))}</span>"
        else:
            link = ""
        rows.append(f"<tr><td><input name='c.{i}.name' value='{E(c.get('name', ''))}' placeholder='N1'></td>"
                    f"<td>{_sel(f'c.{i}.kind', KINDS, c.get('kind', 'nozzle'))}</td>"
                    f"<td><input name='c.{i}.role' value='{E(c.get('role', ''))}' data-suggest='sugroles' autocomplete='off' placeholder='{E(_('role: type to see the list'))}'></td>"
                    f"<td>{_sel(f'c.{i}.direction', DIRS, c.get('direction', ''))}</td>"
                    f"<td><input name='c.{i}.description' value='{E(c.get('description', ''))}' placeholder='{E(_('feed inlet DN50 clamp'))}'></td>"
                    f"<td>{link}</td>"
                    + (f"<td class='joined'>{status.get(c.get('name'), '') if i < linkable else ''}</td>" if status is not None else "") + f"{x}</tr>")
    note = ("<p class='help'>" + _("Parts without a tag: nozzles (N1, N2…), shaft, electrical / signal connections, internals, spare parts. "
            "The role (catalog: R required, D default, O optional) tells what the part is; 'edit' opens its attributes "
            "(size, rating, connection, position…). Empty name = row ignored; × removes the row, '+ row' adds one.") + "</p>")
    if ccat.provisional:
        note += "<p class='help'>" + _("The component catalog (roles per class, attribute keys per kind) is PROVISIONAL, to be validated.") + "</p>"
    return (f"{note}<div class='wrap'><table class='edit' id='comps'><thead><tr><th>{_('name')}</th><th>{_('kind')}</th><th>{_('role')}</th>"
            f"<th>{_('direction')}</th><th>{_('description')}</th><th></th>" + (f"<th>{_('joined to')}</th>" if status is not None else "") + f"<th></th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
            f"<p><button type='button' class='btn sec' onclick=\"addRow('comps')\">{_('+ row')}</button></p>{dl}")


PORT_DIRS = ("in", "out", "bidir")
PORT_KINDS = ("process", "utility", "signal", "power")
SIGNAL_SUGGESTIONS = ("4-20 mA", "4-20 mA HART", "24 V DC digital", "switch contact", "IO-Link", "PROFINET", "400 V AC", "230 V AC")


def ports_table(ports: list, status: dict | None = None, services: list | None = None, units: list | None = None) -> str:
    """0.15.38 (point 31 of the list): the ports of a
    typical, one row each — code, direction, name, kind, service, DN, description — and, for the saved ones, where each is joined
    inside the typical and outside on every instance (status: {code: (inside html, outside html)}). A saved row keeps its old code
    in p.i.was: a code changed in the table renames the port, and what names it follows. 0.15.76 (point 65): the unit of a signal port
    (units: the table of the units; optional), compared by the Check with the inputs of the CALCs that read the port."""
    from .. import units as units_mod
    rows, x = [], _x_cell()
    lst = list(ports or []) or [{}]
    for i, p in enumerate(lst):
        code = str(p.get("code") or "")
        size = p.get("size")
        st = (status or {}).get(code) if code else None
        rows.append(f"<tr><td><input name='p.{i}.code' value='{E(code)}' placeholder='FEED' style='text-transform:uppercase'>"
                    + (f"<input type='hidden' name='p.{i}.was' value='{E(code)}'>" if code else "")
                    + (f"<input type='hidden' name='p.{i}.rule' value='{E(json.dumps(p['rule'], sort_keys=True))}'>" if p.get("rule") else "") + "</td>"
                    f"<td>{_sel(f'p.{i}.direction', PORT_DIRS, p.get('direction') or 'in')}</td>"
                    f"<td><input name='p.{i}.name' value='{E(p.get('name') or '')}' placeholder='{E(_('Product feed'))}'></td>"
                    f"<td>{_sel(f'p.{i}.kind', PORT_KINDS, p.get('kind') or 'process')}</td>"
                    f"<td><input name='p.{i}.service' value='{E(p.get('service') or '')}' list='dlportsvc' placeholder='PROD'></td>"
                    f"<td><input name='p.{i}.size' value='{E('' if size in (None, '') else f'{float(size):g}')}' placeholder='50' inputmode='decimal'></td>"
                    f"<td><select name='p.{i}.uom' class='uom'>{units_mod.options(units or [], p.get('uom'))}</select></td>"
                    f"<td><input name='p.{i}.description' value='{E(p.get('description') or '')}'></td>"
                    + (f"<td class='joined'>{st[0]}</td><td class='joined'>{st[1]}</td>" if status is not None else "") + f"{x}</tr>")
    opts = "".join(f"<option value='{E(code)}'>{E(label)}</option>" for code, label in (services or []))
    opts += "".join(f"<option value='{E(s)}'></option>" for s in SIGNAL_SUGGESTIONS)
    note = ("<p class='help'>" + _("The connection points of the typical towards the outside: what enters (in), what leaves (out), what goes both "
            "ways (bidir: a vent that breathes). Kind: process and utility ports carry a line, signal and power ports a connection of the "
            "control model (optional) — a signal port entering the typical is a source for its CALCs (port:CODE), with its unit if you know it. "
            "Service and DN are proposed: leave them empty if you do not know them yet. Code in capitals; "
            "change it here and the lines and connections that name the port follow; × and Save takes a port away (what names it is "
            "listed first, everything goes into the trash).") + "</p>")
    head = (f"<th>{_('code')}</th><th>{_('direction')}</th><th>{_('name')}</th><th>{_('kind')}</th><th>{_('service')}</th><th>DN</th><th>{_('unit')}</th>"
            f"<th>{_('description')}</th>" + (f"<th>{_('inside the typical')}</th><th>{_('outside, on each instance')}</th>" if status is not None else "") + "<th></th>")
    return (f"{note}<div class='wrap'><table class='edit' id='ports'><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
            f"<p><button type='button' class='btn sec' onclick=\"addRow('ports')\">{_('+ port')}</button></p><datalist id='dlportsvc'>{opts}</datalist>")


def ports_from_form(form: dict) -> tuple[list, list, dict]:
    """0.15.38: the rows of the table of the ports -> (ports, errors, renamed {old code: new code}). The code is written in capitals."""
    import re
    out, errors, seen, renamed = [], [], set(), {}
    idx = sorted({int(k.split(".")[1]) for k in form if k.startswith("p.") and k.count(".") == 2 and k.split(".")[1].isdigit()})
    for i in idx:
        g = lambda f: (form.get(f"p.{i}.{f}") or "").strip()
        code, was = g("code").upper(), g("was")
        if not code:
            if any(g(f) for f in ("name", "service", "size", "description")):
                errors.append(_("a port without its code ({name})").format(name=g("name") or g("description") or g("service")))
            continue
        if not re.match(r"^[A-Z][A-Z0-9_]*$", code):
            errors.append(_("port '{port}': the code is capital letters, digits and _ (FEED, HWS, VENT_1)").format(port=code))
            continue
        if code in seen:
            errors.append(_("port {port} written twice — each port needs its own code (e.g. {port}S in, {port}R out); a port both ways is one port with direction bidir").format(port=code))
            continue
        seen.add(code)
        p = {"code": code, "direction": g("direction") if g("direction") in PORT_DIRS else "in", "name": g("name") or code}
        if g("kind") in PORT_KINDS and g("kind") != "process":
            p["kind"] = g("kind")
        if g("service"):
            p["service"] = g("service")
        if g("size"):
            try:
                v = float(g("size").replace(",", "."))
                p["size"] = int(v) if v == int(v) else v
            except ValueError:
                errors.append(_("port {port}: the DN is a number ({value})").format(port=code, value=g("size")))
        if g("description"):
            p["description"] = g("description")
        if g("uom"):
            p["uom"] = g("uom")                    # 0.15.76 (point 65)
        if g("rule"):                              # 0.15.78 (point 65): the rule outside, kept as it is (set by Connect all instances…)
            try:
                rule = json.loads(g("rule"))
                if isinstance(rule, dict) and rule:
                    p["rule"] = rule
            except ValueError:
                pass
        if was and was != code:
            renamed[was] = code
        out.append(p)
    return out, errors, renamed


def components_from_form(form: dict) -> tuple[list, list]:
    out, errors, names = [], [], set()
    idx = sorted({int(k.split(".")[1]) for k in form if k.startswith("c.") and k.count(".") == 2})
    for i in idx:
        g = lambda f: (form.get(f"c.{i}.{f}") or "").strip()
        name = g("name")
        if not name:
            continue
        if name in names:
            errors.append(_("component '{name}' twice").format(name=name))
            continue
        names.add(name)
        c = {"name": name, "kind": g("kind") if g("kind") in KINDS else "other"}
        if g("role"):
            if " " in g("role"):
                errors.append(_("component '{name}': role '{role}' — no spaces (use _)").format(name=name, role=g("role")))
            c["role"] = g("role")
        if g("direction") in ("in", "out", "bidir"):
            c["direction"] = g("direction")
        if g("description"):
            c["description"] = g("description")
        out.append(c)
    return out, errors


def nozzle_list(ccat: dict, class_code: str, variant: str, comps: list | None) -> str:
    """0.15.24 (point 10 of the list): under the preview of an item, the components of its class / variant in the
    catalog — first the required (R), then the recommended (D, added when the object is created), then the others (O) — each
    with its name and its description (component_catalog.json roles.<role>.description); the parts that are not nozzles
    (manway, lifting lugs, shaft, signals…: kind other than nozzle) in a group of their own at the bottom; ✓ where the object
    has a component with that role already."""
    rules = catalog_rules(ccat or {}, class_code or "", variant or "")
    if not rules:
        return f"<div class='help'>{E(_('The catalog has no list of components for this class.'))}</div>"
    meta = (ccat or {}).get("roles", {})
    have = {c.get("role") for c in comps or [] if isinstance(c, dict) and c.get("role")}
    groups = {"R": [], "D": [], "O": [], "other": []}
    for r in rules:
        m = meta.get(r["role"], {})
        key = r.get("level", "O") if m.get("kind", "nozzle") == "nozzle" else "other"
        groups.setdefault(key, []).append((r, m))
    titles = (("R", _("Required")), ("D", _("Recommended")), ("O", _("Others"))) + (("other", _("Not nozzles")),)
    out = []
    for key, title in titles:
        rows = groups.get(key) or []
        if not rows:
            continue
        lis = []
        for r, m in rows:
            mark = "<span style='color:#18a303' title='" + E(_("the object has it")) + "'>✓</span> " if r["role"] in have else "<span style='display:inline-block;width:1em'></span> "
            lvl = f" <span class='k'>[{E(r.get('level', ''))}]</span>" if key == "other" else ""
            desc = ct("comp_role_help", r["role"], m.get("description") or "")
            lis.append(f"<li>{mark}<b>{E(ct('comp_role', r['role'], m.get('name') or r['role']))}</b> <span class='k'>{E(r['role'])}</span>{lvl}"
                       + (f"<br><span class='help'>{E(desc)}</span>" if desc else "") + "</li>")
        out.append(f"<div class='nozgrp'><b>{E(title)}</b><ul style='margin:2px 0 6px;padding-left:4px;list-style:none'>{''.join(lis)}</ul></div>")
    return "".join(out)
