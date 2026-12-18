"""Balance page of the dashboard — data entry of the RECORDED balance (balance_model.json, level BAL).

One operating case at a time, three editable tables (same mechanics as the attribute tables):
  1. PFD streams x properties   — value cells; one source (BOD / calc / assumption) per row
  2. PFD streams x substances   — mass fractions; the sum of the row is shown (red when not 1)
  3. equipment x utilities      — consumptions of the case; one source per row (also vendor)
The streams and the equipment come from the DATABASE (load the PFD first); the values come from the FILE,
which the page writes back (a .bak is kept). Cases, project properties and substances are ordinary
sections of the file (generic forms). The toolchain never computes anything here.
The row source applies to NEW or CHANGED cells only: an unchanged cell keeps the source it has in the file (hidden
field o.<name> = "value|source"), so a file with one source per value is not rewritten by a save.
Field names: v.<stream>.<property>, src.<stream>, x.<stream>.<substance>, xsrc.<stream>, u.<equipment>.<utility>, usrc.<equipment>
0.11.12 — a source per cell: a marker after the value sets that cell's source whatever the row says — `120*` assumption,
`120!` BOD, `120~` vendor (consumptions), `120=` calc; the page shows the marker on the cells whose source differs from the row.
"""

import html
import json
from pathlib import Path

from ..i18n import _, ct

E = html.escape
VALUE_SOURCES = ("calc", "BOD", "assumption")
CONSUMPTION_SOURCES = ("calc", "BOD", "assumption", "vendor")
PROPERTIES_FILE = Path(__file__).resolve().parents[1] / "stream_properties.json"

JS = """<script>
function xsum(tr){var s=0,n=0;tr.querySelectorAll('input.x').forEach(function(e){var v=parseFloat(e.value);if(!isNaN(v)){s+=v;n++;}});
var c=tr.querySelector('.xs');if(c){c.textContent=n?s.toFixed(3):'';c.className='xs '+(n&&Math.abs(s-1)>0.005?'bad':'');}}
function xinit(){document.querySelectorAll('table#comp tbody tr').forEach(function(tr){xsum(tr);tr.querySelectorAll('input.x').forEach(function(e){e.addEventListener('input',function(){xsum(tr);});});});}
</script>"""
CSS = """
table.bal td{padding:1px 3px;white-space:nowrap}table.bal input{width:72px;max-width:72px;padding:2px;font-size:12px;box-sizing:border-box}
table.bal input.wide{width:120px;max-width:120px}table.bal select{padding:2px;font-size:12px}table.bal th small{font-weight:normal;color:#5a6a75}
table.bal td.lab{font-size:12px}table.bal td.lab b{font-family:Liberation Mono,monospace;color:#0369a3}
.xs{font-family:Liberation Mono,monospace;font-size:12px}.xs.bad{color:#a33e03;font-weight:bold}
.casebar a{margin-right:6px}.casebar a.cur{background:#18a303}
"""


def _split(spec, default="calc"):
    if isinstance(spec, list):
        v = spec[0] if spec else None
        src = spec[1] if len(spec) > 1 and spec[1] else default
        return v, src
    return spec, default


MARKERS = {"*": "assumption", "!": "BOD", "~": "vendor", "=": "calc"}      # 0.11.12: per-cell source, typed after the value
MARK_OF = {v: k for k, v in MARKERS.items()}


def _num(txt: str):
    t = txt.strip()
    if t == "":
        return None
    try:
        return int(t) if t.lstrip("-").isdigit() else float(t)
    except ValueError:
        return t


def _num_src(txt: str) -> tuple:
    """'120*' -> (120, 'assumption'); '120' -> (120, None): the marker is the cell's own source."""
    t = txt.strip()
    if t and t[-1] in MARKERS:
        return _num(t[:-1]), MARKERS[t[-1]]
    return _num(t), None


def _pack(v, src, default="calc"):
    return v if src == default else [v, src]


def _source_for(form: dict, name: str, value, row_src: str, own: str | None = None) -> str:
    """Source of a cell: its own marker when typed, else the one it had in the file when its value is unchanged, else the row source."""
    if own:
        return own
    old = form.get(f"o.{name}")
    if old is not None and "|" in old:
        old_v, old_s = old.rsplit("|", 1)
        if old_v != "" and old_s and _num(old_v) == value:
            return old_s
    return row_src


def _cell(name, v, src, cls="", row_src=None):
    """Input + hidden old value|source of one cell; the value carries its source marker when it differs from the row's."""
    txt = "" if v is None else str(v)
    shown = txt + (MARK_OF.get(src, "") if txt and row_src and src != row_src else "")
    title = f" title='{E(src)}'" if txt and row_src and src != row_src else ""
    return (f"<input name='{name}' value='{E(shown)}'{cls}{title}><input type='hidden' name='o.{name}' value='{E(txt)}|{E(src)}'>")


def _sel(name, options, value):
    return f"<select name='{name}'>" + "".join(f"<option{' selected' if o == value else ''}>{E(o)}</option>" for o in options) + "</select>"


def _row_source(specs, default="calc") -> str:
    """Most common source among the values of a row (the page keeps one source per row)."""
    srcs = [_split(s, default)[1] for s in specs if s is not None]
    return max(set(srcs), key=srcs.count) if srcs else default


class BalancePage:
    def __init__(self, db, mf):
        """mf: the ModelFile of the balance model (Models(db).files['bal'])."""
        self.db, self.mf = db, mf
        self.data = mf.data
        self.cases = [c["code"] for c in self.data.get("cases", [])]
        base = {p["code"]: p for p in json.loads(PROPERTIES_FILE.read_text(encoding="utf-8"))["properties"]}
        props = {}
        for code, p in base.items():
            props[code] = {"code": code, "name": ct("property", code, p["name"]), "uom": p.get("uom", ""), "sort": p.get("sort", 0)}
        for p in self.data.get("properties", []):      # project properties: the project's own names, never translated
            b = base.get(p["code"], {})
            props[p["code"]] = {"code": p["code"], "name": p.get("name") or ct("property", p["code"], b.get("name") or p["code"]), "uom": p.get("uom", b.get("uom", "")),
                                "sort": p.get("sort", b.get("sort", 1000))}
        used = {prop for cs in (self.data.get("streams") or {}).values() for v in cs.values() for prop in v if prop != "composition"}
        self.props = sorted(props.values(), key=lambda p: (p["code"] not in used, p["sort"], p["code"]))
        self.subs = [s["code"] for s in self.data.get("substances", [])]
        self.streams = [dict(r) for r in db.rows("SELECT * FROM v_stream WHERE level = 'PFD' ORDER BY number")]
        self.equipment = [dict(r) for r in db.rows("SELECT equipment_id, unit_full, name FROM v_equipment WHERE status = 'active' ORDER BY unit_full, equipment_id")]
        self.utilities = [dict(r) for r in db.rows("SELECT code, name, uom FROM utility ORDER BY sort, code")]

    # ------------------------------------------------------------------ page
    def render(self, case: str | None, rel: str, errors=()) -> str:
        if not self.cases:
            return (f"<p class='k'>{E(rel)}</p><p class='warn'>" + _("No operating cases yet: add them in "
                    "<a href='/model/bal/cases'>Cases</a> (they live only in the balance model since 0.9), then come back.") + "</p>" + self._links())
        case = case if case in self.cases else self.cases[0]
        intro = _("{file} — RECORDED balance: the toolchain never computes these values. Streams and equipment "
                  "from the database (load the PFD first); values from the file. Empty cell = not recorded. Previous version kept as .bak").format(file=E(rel))
        out = [f"<p class='k'>{intro}</p>",
               self._links(),
               f"<p class='casebar'>{_('Case:')} " + " ".join(f"<a class='btn{' cur' if c == case else ''}' href='/balance?case={E(c)}'>{E(c)}</a>" for c in self.cases)
               + "</p>"]
        if errors:
            out.append("<div class='banner'>" + "<br>".join(E(e) for e in errors) + "</div>")
        if not self.streams:
            out.append("<p class='warn'>" + _("No PFD streams in the database: load the PFD model first.") + "</p>")
        out.append(f"<form method='post' action='/balance'><input type='hidden' name='case' value='{E(case)}'>")
        out.append(self._values_table(case))
        out.append(self._composition_table(case))
        out.append(self._consumption_table(case))
        out.append(f"<p style='margin-top:14px'><button class='btn'>{_('Save')}</button> <span class='help'>{_('then Load balance on the dashboard')}</span></p></form>")
        out.append("<script>xinit()</script>")
        return "".join(out)

    def _links(self) -> str:
        return (f"<p><a class='btn sec' href='/model/bal/cases'>{_('Cases ({n})').format(n=len(self.cases))}</a> "
                f"<a class='btn sec' href='/model/bal/properties'>{_('Project properties ({n})').format(n=len(self.data.get('properties', [])))}</a> "
                f"<a class='btn sec' href='/model/bal/substances'>{_('Substances ({n})').format(n=len(self.subs))}</a> "
                f"<a class='btn sec' href='/model/bal/raw'>{_('raw JSON')}</a></p>")

    def _stream_cells(self, s) -> str:
        return (f"<td class='lab'><b>{E(s['number'])}</b></td><td class='lab' title='{E(s['from_label'])} → {E(s['to_label'])}'>{E(s['name'])}"
                f"<br><span class='k'>{E(s['from_label'])} → {E(s['to_label'])}</span></td>")

    def _values_table(self, case: str) -> str:
        th = "".join(f"<th title='{E(p['code'])}'>{E(p['name'])}<br><small>{E(p['uom'] or '—')}</small></th>" for p in self.props)
        rows = []
        streams_file = self.data.get("streams") or {}
        for s in self.streams:
            vals = (streams_file.get(s["number"]) or {}).get(case) or {}
            specs = {k: v for k, v in vals.items() if k != "composition"}
            src = _row_source(list(specs.values()))
            tds = ""
            for p in self.props:
                v, vs = _split(specs.get(p["code"]))
                cls = " class='wide'" if p["code"] == "phase" else ""
                name = "v." + s["number"] + "." + p["code"]
                tds += f"<td>{_cell(name, v, vs, cls, src)}</td>"
            rows.append(f"<tr>{self._stream_cells(s)}{tds}<td>{_sel('src.' + s['number'], VALUE_SOURCES, src)}</td></tr>")
        orphans = [n for n in streams_file if n not in {s["number"] for s in self.streams}]
        warn = f"<p class='warn'>{_('Streams in the file but not in the database (kept as they are): {streams}').format(streams=E(', '.join(orphans)))}</p>" if orphans else ""
        return (f"<h2>{_('Stream values — case {case}').format(case=E(case))}</h2><p class='help'>" + _("One source per row (the JSON may hold one per value). "
                "Properties: base catalog + <a href='/model/bal/properties'>project properties</a>; the uom is per property. "
                "A cell of its own: type the source after the value — <code>120*</code> assumption, <code>120!</code> BOD, <code>120=</code> calc.") + f"</p>{warn}"
                f"<div class='wrap'><table class='bal' id='vals'><thead><tr><th>{_('No.')}</th><th>{_('Stream')}</th>{th}<th>{_('source')}</th></tr></thead>"
                f"<tbody>{''.join(rows)}</tbody></table></div>")

    def _composition_table(self, case: str) -> str:
        if not self.subs:
            return (f"<h2>{_('Composition')}</h2><p class='help'>" + _("No substances yet: add them in <a href='/model/bal/substances'>Substances</a> "
                    "(e.g. WATER, SOLIDS) to record mass fractions.") + "</p>")
        th = "".join(f"<th>x {E(c)}<br><small>kg/kg</small></th>" for c in self.subs)
        rows = []
        streams_file = self.data.get("streams") or {}
        for s in self.streams:
            comp = ((streams_file.get(s["number"]) or {}).get(case) or {}).get("composition") or {}
            src = _row_source(list(comp.values()))
            tds = ""
            for c in self.subs:
                v, vs = _split(comp.get(c))
                name = "x." + s["number"] + "." + c
                tds += "<td>" + _cell(name, v, vs, " class='x'", src) + "</td>"
            rows.append(f"<tr>{self._stream_cells(s)}{tds}<td><span class='xs'></span></td><td>{_sel('xsrc.' + s['number'], VALUE_SOURCES, src)}</td></tr>")
        return (f"<h2>{_('Composition — case {case}').format(case=E(case))}</h2><p class='help'>{_('Mass fractions; the sum of a row must be 1 (check warns otherwise).')}</p>"
                f"<div class='wrap'><table class='bal' id='comp'><thead><tr><th>{_('No.')}</th><th>{_('Stream')}</th>{th}<th>Σ</th><th>{_('source')}</th></tr></thead>"
                f"<tbody>{''.join(rows)}</tbody></table></div>")

    def _consumption_table(self, case: str) -> str:
        if not self.utilities:
            return f"<h2>{_('Utility consumptions')}</h2><p class='help'>{_('No utilities in the database: define them in the PFD model (Utilities).')}</p>"
        th = "".join(f"<th>{E(u['code'])}<br><small>{E(u['uom'])}</small></th>" for u in self.utilities)
        rows = []
        cons_file = self.data.get("consumptions") or {}
        for e in self.equipment:
            vals = (cons_file.get(str(e["equipment_id"])) or {}).get(case) or {}
            src = _row_source(list(vals.values()))
            tds = ""
            for u in self.utilities:
                v, vs = _split(vals.get(u["code"]))
                name = "u." + str(e["equipment_id"]) + "." + u["code"]
                tds += f"<td>{_cell(name, v, vs, '', src)}</td>"
            rows.append(f"<tr><td class='lab'><b>#{e['equipment_id']}</b></td><td class='lab'>{E(e['name'])}<br><span class='k'>{E(e['unit_full'])}</span></td>"
                        f"{tds}<td>{_sel('usrc.' + str(e['equipment_id']), CONSUMPTION_SOURCES, src)}</td></tr>")
        return (f"<h2>{_('Utility consumptions — case {case}').format(case=E(case))}</h2><p class='help'>" + _("Per equipment, in the utility's uom; negative = production. "
                "Sum per case and sizing: <code>openpnid utilities</code>.") + "</p>"
                f"<div class='wrap'><table class='bal' id='cons'><thead><tr><th>#</th><th>{_('Equipment')}</th>{th}<th>{_('source')}</th></tr></thead>"
                f"<tbody>{''.join(rows)}</tbody></table></div>")

    # ------------------------------------------------------------------ save
    def apply(self, form: dict) -> list[str]:
        """Write the form of ONE case into the file data (other cases untouched). Returns errors."""
        case = form.get("case", "")
        errors = []
        if case not in self.cases:
            return [_("unknown case '{case}'").format(case=case)]
        streams = self.data.setdefault("streams", {})
        for s in self.streams:
            num = s["number"]
            src = form.get(f"src.{num}", "calc")
            if src not in VALUE_SOURCES:
                src = "calc"
            vals = {}
            for p in self.props:
                name = f"v.{num}.{p['code']}"
                v, own = _num_src(form.get(name, ""))
                if v is not None:
                    vals[p["code"]] = _pack(v, _source_for(form, name, v, src, own if own in VALUE_SOURCES else None))
            xsrc = form.get(f"xsrc.{num}", "calc")
            if xsrc not in VALUE_SOURCES:
                xsrc = "calc"
            comp = {}
            for c in self.subs:
                v, own = _num_src(form.get(f"x.{num}.{c}", ""))
                if v is None:
                    continue
                if not isinstance(v, (int, float)) or not 0 <= v <= 1:
                    errors.append(_("stream {number}: fraction of {substance} must be a number between 0 and 1").format(number=num, substance=c))
                    continue
                comp[c] = _pack(v, _source_for(form, f"x.{num}.{c}", v, xsrc, own if own in VALUE_SOURCES else None))
            if comp:
                vals["composition"] = comp
            entry = streams.setdefault(num, {})
            if vals:
                entry[case] = vals
            else:
                entry.pop(case, None)
            if not entry:
                streams.pop(num, None)
        cons = self.data.setdefault("consumptions", {})
        for e in self.equipment:
            eid = str(e["equipment_id"])
            src = form.get(f"usrc.{eid}", "calc")
            if src not in CONSUMPTION_SOURCES:
                src = "calc"
            vals = {}
            for u in self.utilities:
                v, own = _num_src(form.get(f"u.{eid}.{u['code']}", ""))
                if v is None:
                    continue
                if not isinstance(v, (int, float)):
                    errors.append(_("equipment #{id}: consumption of {utility} must be a number").format(id=eid, utility=u["code"]))
                    continue
                vals[u["code"]] = _pack(v, _source_for(form, f"u.{eid}.{u['code']}", v, src, own))
            entry = cons.setdefault(eid, {})
            if vals:
                entry[case] = vals
            else:
                entry.pop(case, None)
            if not entry:
                cons.pop(eid, None)
        return errors
