"""Dashboard tiles and the side card of the Tree page (0.10.9).

Pure HTML builders: data comes from the database views, nothing is written here.
"""
from __future__ import annotations

import html
import json
import time

from ..i18n import _

E = html.escape

CSS = """
.flow{display:flex;align-items:stretch;gap:0;margin:6px 0 4px}
.flow .arr{width:26px;display:flex;align-items:center;justify-content:center;color:#8a99a4;font-size:22px}
.flow .tile{flex:1;min-width:150px;min-width:0;background:#fff;border:1px solid #d6dee3;border-top:5px solid var(--c);border-radius:6px;padding:12px 14px;display:flex;flex-direction:column}
.flow .tile.team{margin-left:14px}
.tile .lv{font-size:11px;color:#5a6a75;letter-spacing:.05em}.tile .nm{font-size:19px;font-weight:bold;margin:1px 0}
.tile .ds{color:#41515c;font-size:12px;min-height:32px}.tile .st{font-size:12px;margin:8px 0;color:#41515c}
.tile .dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:5px;background:#18a303}.tile .dot.dirty{background:#e08a00}
.tile .tb{display:flex;gap:6px;margin-top:auto}.tile .tb a,.tile .tb button{flex:1;text-align:center;padding:5px;border-radius:4px;border:1px solid var(--c);color:var(--c);background:#fff;font:inherit;font-size:12px;cursor:pointer;text-decoration:none}
.tile .tb .p{background:var(--c);color:#fff}.tile .sm{font-size:11px;margin-top:6px}
.tile form{display:contents}
.flow.res .tile{border-top-style:dashed;background:#fbfcfd}.tile .gen{display:flex;gap:6px;flex-wrap:wrap;margin-top:auto}
.tile .gen button,.tile .gen a{flex:1;min-width:70px;text-align:center;padding:5px;border-radius:4px;border:1px solid var(--c);color:var(--c);background:#fff;font:inherit;font-size:12px;cursor:pointer;text-decoration:none}
.tile .gen .p{background:var(--c);color:#fff}.tile .gen button .dot{margin-right:4px;vertical-align:middle}.tile .dot.old{background:#c0392b}.tile .dot.err{background:#c0392b}.tile .dot.none{background:#b5bec5}
.kpis{display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:10px}
.kpis a{background:#fff;border:1px solid #d6dee3;border-radius:6px;padding:10px;text-align:center;text-decoration:none;color:#17222a}
.kpis a:hover{border-color:#0369a3;background:#f0f8fd}.kpis b{font-size:22px;display:block}.kpis span{font-size:12px;color:#5a6a75}
.twocol{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:16px;align-items:start}
.twocol .tpanel{position:sticky;top:8px;background:#fff;border:1px solid #d6dee3;border-radius:6px;padding:14px;min-height:140px;max-height:92vh;overflow:auto}
a.tagl{font-family:Liberation Mono,monospace;font-weight:bold;text-decoration:none;border-radius:4px;padding:0 5px;background:#e9f3fa;color:#0369a3}
a.tagl.loop{background:#fdeee3;color:#a33e03}a.tagl.sw{background:#e8f7e5;color:#18a303}
a.tagl:hover,a.eql:hover{outline:1px solid #0369a3}a.tagl.sel,a.eql.sel{background:#fff6d6;outline:1px solid #e5c200;color:#17222a}
a.eql{color:inherit;text-decoration:none;border-radius:4px;padding:0 3px}
.tpanel h3{margin:0 0 6px;font-size:16px}.tpanel .tabs{margin:0 0 10px}.tpanel .tabs a{display:inline-block;padding:3px 10px;border-radius:4px;margin-right:4px;font-size:12px;background:#eef3f6;text-decoration:none;cursor:pointer}
.tpanel .tabs a.on{background:#0369a3;color:#fff}.tpanel .pane{display:none}.tpanel .pane.on{display:block}
.tpanel table{width:100%}.tpanel .r{display:flex;justify-content:space-between;gap:12px;border-bottom:1px solid #eef1f3;padding:3px 0;font-size:13px}.tpanel .r span:first-child{color:#5a6a75}
.tpanel .acts{margin-top:12px}.tpanel .none{color:#5a6a75}
"""

JS = """<script>
(function(){
 var panel=document.getElementById('tpanel'); if(!panel)return;
 var base=location.pathname.replace(/\\/tree.*$/,''), cur=null;
 function open(kind,key,push){
  fetch(base+'/tree/card?'+kind+'='+encodeURIComponent(key)).then(function(r){return r.text()}).then(function(t){
   panel.innerHTML=t; if(cur)cur.classList.remove('sel');
   cur=document.querySelector('[data-'+kind+'="'+key.replace(/"/g,'')+'"]'); if(cur)cur.classList.add('sel');
   if(push)history.replaceState(null,'','#'+kind+'='+encodeURIComponent(key));
   panel.querySelectorAll('.tabs a').forEach(function(a){a.onclick=function(){
    panel.querySelectorAll('.tabs a,.pane').forEach(function(x){x.classList.remove('on')});
    a.classList.add('on'); panel.querySelector('#'+a.dataset.pane).classList.add('on');}});
  });}
 document.querySelectorAll('[data-tag],[data-eq]').forEach(function(a){a.addEventListener('click',function(ev){
  ev.preventDefault(); if(a.dataset.tag)open('tag',a.dataset.tag,1); else open('eq',a.dataset.eq,1);});});
 var m=location.hash.match(/^#(tag|eq)=(.+)$/); if(m)open(m[1],decodeURIComponent(m[2]),0);
})();
</script>"""


DRAWING_ACTIONS = ("bfd", "pfd", "pid", "interlocks")      # they rewrite a .drawio that may be open in draw.io


def close_first() -> str:
    """0.13.13: the confirmation of a button that rewrites a drawing — draw.io does not lock its file, so nothing can tell
    whether it is open: the user says so."""
    text = _("Close the drawing in draw.io (and its PDF) before generating: an open draw.io keeps its old copy and saves it over the new one.\n\nOK = they are closed.")
    arg = E(json.dumps(text, ensure_ascii=False))
    attr = f' onsubmit="return confirm({arg})"'        # markup, not a text for the user
    return attr


# 0.14.7: which steps of the workflow a tile of the dashboard serves — a tile whose steps are all outside the goal of the project
# is drawn faded, with a link to widen the goal (never hidden)
TILE_STEPS = {"bal": ("cases_defined", "stream_values", "utility_values"),
              "ctrl": ("states_defined", "setpoints", "alarms", "interlocks", "loops_complete"),
              "piping": ("piping_defined", "nozzles_on_line", "line_data", "line_values"),
              "team": ("team_defined",)}
OUTPUT_STEPS = {"bfd": ("bfd_drawing",), "pfd": ("pfd_drawing",), "pid": ("pid_drawing",), "ctrl": ("interlocks",),
                "lists": ("equipment_list",), "gantt": ("gantt",)}


def faded(key: str, table: dict, out: set | None) -> bool:
    steps = table.get(key)
    return bool(out and steps and all(s in out for s in steps))


def _outside(html_tile: str) -> str:
    note = (f"<div class='sm'><a href='/settings#goal' title='{E(_('outside the goal of the project: not measured, not proposed — the data stays'))}'>"
            f"{E(_('outside the goal · add it'))}</a></div>")
    return f"<div style='opacity:.45'>{html_tile[:-6]}{note}</div></div>" if html_tile.endswith("</div>") else html_tile


def tiles(db, dirty: set, files: dict, link_raw: bool = True, out_of_goal: set | None = None) -> str:
    """The chain of model files as clickable tiles, in loading order (+ the team file apart)."""
    def n(q):
        return db.scalar(q) or 0
    spec = [
        ("bfd", "#0369a3", _("LEVEL 1"), _("BFD"), _("Block flow: units and main streams of the plant"),
         _("{n} units · {m} streams").format(n=n("SELECT COUNT(*) FROM unit"), m=n("SELECT COUNT(*) FROM stream WHERE level='BFD'"))),
        ("pfd", "#0369a3", _("LEVEL 2"), _("PFD"), _("Equipment, typicals, tags and attributes"),
         _("{n} equipment · {m} tags").format(n=n("SELECT COUNT(*) FROM equipment WHERE status='active'"),
                                             m=n("SELECT COUNT(*) FROM sub_equipment WHERE status='active'"))),
        ("bal", "#18a303", _("LEVEL 3"), _("Balance"), _("Flows, compositions and utility consumptions per case"),
         _("{n} cases · {m} values").format(n=n("SELECT COUNT(*) FROM operating_case"), m=n("SELECT COUNT(*) FROM stream_value"))),
        ("ctrl", "#a33e03", _("LEVEL 4"), _("Control"), _("Setpoints, alarms, loops and interlocks"),
         _("{a} alarms · {l} loops · {i} interlocks").format(a=n("SELECT COUNT(*) FROM alarm"), l=n("SELECT COUNT(*) FROM control_loop"),
                                                          i=n("SELECT COUNT(*) FROM interlock"))),
        ("piping", "#0369a3", _("LEVEL 5"), _("Piping"), _("Pipe classes, lines from nozzle to nozzle, values per case"),
         _("{n} lines · {m} classes").format(n=n("SELECT COUNT(*) FROM line WHERE status='active'"), m=n("SELECT COUNT(*) FROM pipe_class"))),
        ("team", "#5a6a75", _("MANAGEMENT"), _("Team"), _("Users and RASCI of the deliverables"),
         _("{n} users").format(n=n("SELECT COUNT(*) FROM project_user"))),
    ]
    out = []
    for key, color, lv, name, desc, stat in spec:
        if key not in files:
            continue
        d = key in dirty
        state = _("changed, to be loaded") if d else _("loaded")
        skipped = db.skipped_at_load(key.upper(), files[key].path)                   # 0.13.13 (the level of a model file is its key)
        if skipped:
            state = _("{n} record(s) SKIPPED at the last Load: correct them and Load").format(n=skipped)
        raw = (f"<div class='sm'><a href='/model/{key}/raw'>{E(_('raw JSON'))}</a> · <span class='k'>{E(str(files[key].path.name))}</span></div>"
               if link_raw else "")
        t = (f"<div class='tile{' team' if key == 'team' else ''}' style='--c:{color}'><div class='lv'>{E(lv)}</div><div class='nm'>{E(name)}</div>"
             f"<div class='ds'>{E(desc)}</div><div class='st'><span class='dot{' err' if skipped else (' dirty' if d else '')}'></span>{E(state)} · {E(stat)}</div>"
             f"<div class='tb'><a class='p' href='/model/{key}'>{E(_('Edit'))}</a>"
             f"<form method='post' action='/run/load_{key}'><button title='{E(_('read the file into the database (safe to repeat)'))}'>{E(_('Load'))}</button></form></div>{raw}</div>")
        out.append(_outside(t) if faded(key, TILE_STEPS, out_of_goal) else t)
        if key not in ("piping", "team"):
            out.append("<div class='arr'>›</div>")
    return f"<div class='flow'>{''.join(out)}</div>"


def kpis(db) -> str:
    from .. import status as st                      # 0.14.4: the counters live in status.py (the tab Status shows them too)
    return "<div class='kpis'>" + "".join(
        f"<a href='{h['link']}'><b>{h['n']}</b><span>{E(h['label'])}</span></a>" for h in st.stats(db)) + "</div>"


def tag_kind(cls: str, beh: str) -> str:
    """Colour class of a tag link in the tree."""
    if cls in ("LOOP", "CALC"):
        return " loop"
    if beh == "switch":
        return " sw"
    return ""


def _rows(rows, cols) -> str:
    if not rows:
        return f"<p class='none'>{E(_('none'))}</p>"
    th = "".join(f"<th>{E(c[1])}</th>" for c in cols)
    tr = "".join("<tr>" + "".join(f"<td>{'' if r[c[0]] is None else E(str(r[c[0]]))}</td>" for c in cols) + "</tr>" for r in rows)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>"


def _kv(pairs) -> str:
    return "".join(f"<div class='r'><span>{E(k)}</span><span>{E(str(v))}</span></div>" for k, v in pairs if v not in (None, ""))


def _tabs(names) -> str:
    return "<div class='tabs'>" + "".join(
        f"<a data-pane='p{i}' class='{'on' if i == 0 else ''}'>{E(n)}</a>" for i, n in enumerate(names)) + "</div>"


def tag_card(db, tag: str) -> str:
    s = db.rows("SELECT * FROM v_sub_equipment WHERE tag15p = ?", (tag,))
    if not s:
        return f"<p class='none'>{E(_('not found'))}: {E(tag)}</p>"
    s = s[0]
    attrs = db.rows("SELECT key, value, uom, source, status FROM v_attr WHERE owner_kind = 'sub_equipment' AND owner = ? ORDER BY key", (tag,))
    comps = db.rows("SELECT name, kind, role FROM v_component WHERE tag15p = ? ORDER BY component_id", (tag,))
    info = _kv([(_("class"), s["class_code"]), (_("name"), s["name"]), (_("service"), s["service"]), (_("client tag"), s["tag_client"]),
                (_("equipment"), f"#{s['equipment_id']} {s['equipment']}"), (_("unit"), f"{s['unit_full']} {s['unit_name']}"),
                (_("behaviour"), s["behaviour"]), (_("maker / model"), " ".join(x for x in (s["maker"], s["model"]) if x)),
                (_("typical"), s["typical"]), (_("role"), s["role"]), (_("drives"), s["drives"]), (_("driven by"), s["driven_by"]),
                (_("same as"), (s["same_as"] + (" " + _("(control rows linked)") if s["same_as_ctrl"] else "")) if s["same_as"] else None),
                (_("copies"), s["copies"]),
                (_("status"), s["status"])])
    p0 = (info + f"<h2>{E(_('Attributes'))}</h2>"
          + _rows(attrs, [("key", _("attribute")), ("value", _("value")), ("uom", _("unit")), ("source", _("source")), ("status", _("status"))])
          + (f"<h2>{E(_('Components'))}</h2>" + _rows(comps, [("name", _("name")), ("kind", _("kind")), ("role", _("role"))]) if comps else ""))
    sp = db.rows("SELECT state, value, uom, mode FROM v_setpoint WHERE tag15p = ? ORDER BY state_sort", (tag,))
    al = db.rows("SELECT state, type, value, uom, used FROM v_alarm WHERE tag15p = ? ORDER BY state_sort, type", (tag,))
    th = db.rows("SELECT state, code, condition, value, uom, action FROM v_threshold WHERE tag15p = ? ORDER BY state_sort", (tag,))
    lp = db.rows("SELECT controller, pv, output FROM v_loop WHERE controller = ? OR pv = ? OR output = ?", (tag, tag, tag))
    p1 = (f"<h2>{E(_('Setpoints'))}</h2>" + _rows(sp, [("state", _("state")), ("value", _("value")), ("uom", _("unit")), ("mode", _("mode"))])
          + f"<h2>{E(_('Alarms'))}</h2>" + _rows(al, [("state", _("state")), ("type", _("type")), ("value", _("value")), ("uom", _("unit")), ("used", _("used"))])
          + f"<h2>{E(_('Thresholds'))}</h2>" + _rows(th, [("state", _("state")), ("code", _("code")), ("condition", _("condition")), ("value", _("value")), ("action", _("action"))])
          + f"<h2>{E(_('Loops'))}</h2>" + _rows(lp, [("controller", _("controller")), ("pv", "PV"), ("output", _("output"))]))
    own = db.rows("SELECT code, kind, logic, safe_state FROM v_interlock WHERE target = ? ORDER BY code", (tag,))
    used = db.rows("SELECT DISTINCT interlock_code AS code, target, ref FROM v_interlock_term WHERE object = ? ORDER BY interlock_code", (tag,))
    p2 = (f"<h2>{E(_('Interlocks of this object'))}</h2>" + _rows(own, [("code", _("code")), ("kind", _("kind")), ("logic", _("logic")), ("safe_state", _("safe state"))])
          + f"<h2>{E(_('Used as a cause in'))}</h2>" + _rows(used, [("code", _("interlock")), ("target", _("acts on")), ("ref", _("as"))]))
    p3 = (f"<p>{E(_('The object is drawn in the P&ID of its unit.'))} <a href='/drawings'>{E(_('Open the drawings'))}</a></p>"
          f"<p class='k'>{E(_('Cell id'))}: o:{E(tag)}</p>")
    acts = (f"<div class='acts'><a class='btn' href='/goto-sub?eq={s['equipment_id']}'>{E(_('Edit in the PFD model'))}</a> "
            f"<a class='btn sec' href='/drawings'>{E(_('Drawings'))}</a></div>")
    names = [_("Card"), _("Control"), _("Interlocks"), _("Drawing")]
    panes = "".join(f"<div class='pane{' on' if i == 0 else ''}' id='p{i}'>{p}</div>" for i, p in enumerate((p0, p1, p2, p3)))
    return f"<h3>{E(tag)} · {E(s['name'] or '')}</h3>{_tabs(names)}{panes}{acts}"


def eq_card(db, eid: int) -> str:
    items = db.rows("SELECT tag15p, name, class_code, behaviour FROM v_sub_equipment WHERE equipment_id = ? AND status = 'active' ORDER BY tag15p", (eid,))
    name = db.scalar("SELECT name FROM equipment WHERE id = ?", (eid,)) or ""
    head = f"<h3>#{eid} · {E(name)}</h3>"
    body = _rows(items, [("tag15p", _("tag")), ("name", _("name")), ("class_code", _("class")), ("behaviour", _("behaviour"))])
    states = db.rows("SELECT state, state_name FROM v_equipment_state WHERE equipment_id = ? ORDER BY state_sort", (eid,))
    st = f"<h2>{E(_('Plant states'))}</h2>" + _rows(states, [("state", _("state")), ("state_name", _("name"))])
    acts = f"<div class='acts'><a class='btn' href='/goto-sub?eq={eid}'>{E(_('Edit in the PFD model'))}</a></div>"
    return head + f"<h2>{E(_('Tagged items'))}</h2>" + body + st + acts



def _newest(paths):
    ts = [p.stat().st_mtime for p in paths if p.is_file()]
    return max(ts) if ts else None


def _oldest(paths):
    ts = [p.stat().st_mtime for p in paths if p.is_file()]
    return min(ts) if ts else None


# 0.15.53: each list of the tile Lists
# with its own file(s) and the models it is made from — a dot on each button says which ones are older than their models.
LIST_OUTPUTS = {   # action id: (folder key in project.json paths, or a folder under 'lists'; pattern; models it is made from)
    "equipment": ("equipment_list", "*.ods", ("pfd",)),
    "datasheets": ("datasheets", "*.ods", ("pfd",)),
    "rfq": ("rfq", "*", ("pfd",)),
    "motors": ("motor_list", "*.ods", ("pfd", "ctrl")),
    "io": ("io_list", "*.ods", ("pfd", "ctrl", "piping")),
    "nozzles": ("nozzle_list", "*.ods", ("pfd", "piping")),
    "tieins": ("lists/tie_ins", "*.ods", ("pfd", "ctrl", "piping")),
    "safety": ("lists/safety", "*.ods", ("pfd",)),                         # point 71
    "ce": ("interlock_list", "*.ods", ("pfd", "ctrl")),                     # 0.17.4 (issue #57): the cause & effect workbook
    "streams": ("stream_list", "*.ods", ("pfd", "bal")),
    "utilities": ("utility_list", "*.ods", ("pfd", "bal")),
    "lines": ("line_list", "*.ods", ("pfd", "piping")),
    "export": ("db_export", "*.ods", ("bfd", "pfd", "bal", "ctrl", "piping", "team")),
}


def list_states(db, files: dict) -> dict:
    """0.15.53: {action id: (cls '' | 'old' | 'none', when 'dd/mm HH:MM' or '')} of each list of the tile Lists."""
    root, cfg = db.root, db.config.get("paths", {})
    mt = {k: mf.path for k, mf in files.items()}
    out = {}
    for aid, (key, pattern, deps) in LIST_OUTPUTS.items():
        if "/" in key:
            base, sub = key.split("/", 1)
            d = root / cfg[base] / sub if cfg.get(base) else None
        else:
            d = root / cfg[key] if cfg.get(key) else None
        outs = [p for p in sorted(d.rglob(pattern)) if p.is_file() and not p.name.startswith((".", "~"))] if d and d.is_dir() else []
        newest_dep, oldest = _newest([mt[k] for k in deps if k in mt]), _oldest(outs)
        if not outs:
            out[aid] = ("none", "")
            continue
        when = time.strftime("%d/%m %H:%M", time.localtime(_newest(outs)))
        out[aid] = ("old" if newest_dep and oldest and oldest < newest_dep else "", when)
    return out


def results(db, files: dict, mismatch: dict | None = None, out_of_goal: set | None = None) -> str:
    """Second row: what the toolchain produces from the models (drawings, lists, Gantt), with its freshness."""
    root = db.root
    out = []
    for o in output_states(db, files, mismatch):
        each = o.get("each") or {}
        tips = {"old": _("older than its models: regenerate"), "none": _("not generated yet"), "": _("up to date")}

        def one(i, a, lbl):
            if a in each:                    # 0.15.53: a list: its own dot, no button looks pressed
                cls, when = each[a]
                tip = tips[cls] + (f" · {when}" if when else "")
                return (f"<form method='post' action='/run/{a}'><button title='{E(tip)}'><span class='dot {cls}'></span>{E(lbl)}</button></form>")
            return (f"<form method='post' action='/run/{a}'{close_first() if a in DRAWING_ACTIONS else ''}>"
                    f"<button class='{'p' if i == 0 else ''}'>{E(lbl)}</button></form>")
        btn = "".join(one(i, a, lbl) for i, (a, lbl) in enumerate(o["actions"]))
        stale = [a for a, (cls, _w) in each.items() if cls == "old"]
        if stale:
            btn += (f"<form method='post' action='/run/lists_stale'><button class='p' style='flex-basis:100%' "
                    f"title='{E(', '.join(stale))}'>{E(_('Regenerate the red ones ({n})').format(n=len(stale)))}</button></form>")
        if o["key"] == "lists":                      # 0.17.4 (point 97): look at the lists, download them as ODS or CSV
            btn += f"<a href='/lists' style='flex-basis:100%'>{E(_('View / export'))}</a>"
        if o["key"] == "lists":                      # 0.15.70: BOM, quote, spares — OpenPnID Corporate (grey without it)
            from .. import parts_costing
            btn += parts_costing.tile_buttons()
        link = o["link"]
        if link:
            first = next((x for x in o["outputs"] if x.suffix == ".drawio"), None)
            link = f"/drawing/{first.relative_to(root).as_posix()}" if first else link        # straight to the first drawing of that kind
            btn += f"<a href='{link}'>{E(_('Open'))}</a>"
        tile = (f"<div class='tile' style='--c:{o['color']}'><div class='lv'>{E(o['kind'])}</div><div class='nm'>{E(o['name'])}</div>"
                f"<div class='ds'>{E(o['description'])}</div><div class='st'><span class='dot {o['cls']}'></span>{E(o['state'])}{E(o['stat'])}</div>"
                f"<div class='gen'>{btn}</div></div>")
        out.append(_outside(tile) if faded(o["key"], OUTPUT_STEPS, out_of_goal) else tile)
    return "<div class='flow res' style='flex-wrap:wrap;gap:10px'>" + "".join(out) + "</div>"


def output_states(db, files: dict, mismatch: dict | None = None) -> list[dict]:
    """0.14.4: what the toolchain produces, with its freshness (the tiles of the dashboard and the tab Status): [{key, name, kind,
    description, color, outputs, cls ('' up to date | 'old' | 'none'), state, stat, actions, link}]."""
    root = db.root
    cfg = db.config.get("paths", {})

    def folder(key, pattern):
        rel = cfg.get(key)
        d = root / rel if rel else None
        return sorted(d.rglob(pattern)) if d and d.is_dir() else []
    mt = {k: mf.path for k, mf in files.items()}
    mismatch = mismatch or {}
    spec = [  # id, colour, kind label, title, description, outputs, depends on, actions, open link
        ("bfd", "#0369a3", _("DRAWING"), _("BFD drawing"), _("Block flow diagram of the plant"), folder("bfd", "*.drawio"), ("bfd",),
         [("bfd", _("Generate"))], "/drawings"),
        ("pfd", "#0369a3", _("DRAWING"), _("PFD drawing"), _("Process flow diagram with the streams"), folder("pfd", "*.drawio"), ("bfd", "pfd", "bal"),
         [("pfd", _("Generate"))], "/drawings"),
        ("pid", "#0369a3", _("DRAWING"), _("P&ID"), _("One page per sheet (tab Sheets) and per typical; lines from the piping model"), folder("pid", "*.drawio"), ("pfd", "ctrl", "piping"),
         [("pid", _("Generate")), ("dexpi", _("DEXPI"))], "/drawings"),
        ("ctrl", "#a33e03", _("DRAWING + ODS"), _("Interlocks"), _("Bubble diagram and cause & effect"), folder("ctrl", "*.drawio"), ("pfd", "ctrl"),
         [("interlocks", _("Generate"))], "/drawings"),
        ("lists", "#18a303", _("LISTS"), _("Lists"), _("Equipment list, datasheets, I/O list, nozzle list, streams, utilities, lines, views to ODS"), folder("lists", "*.ods"), ("pfd", "bal", "piping"),
         [("equipment", _("Equipment")), ("datasheets", _("Datasheets")), ("rfq", _("RFQ")), ("motors", _("Motors")), ("io", _("I/O")), ("nozzles", _("Nozzles")), ("tieins", _("Tie-ins")), ("safety", _("Safety")), ("ce", _("C&E")), ("streams", _("Streams")), ("utilities", _("Utilities")), ("lines", _("Lines")), ("export", _("Export"))], None),
        ("gantt", "#5a6a75", _("MANAGEMENT"), _("Gantt"), _("Project plan for ProjectLibre, resources from the team"), folder("gantt", "*.xml"), ("team",),
         [("gantt", _("Generate"))], None),
    ]
    out = []
    for key, color, kind, name, desc, outs, deps, acts, link in spec:
        newest_dep = _newest([mt[d] for d in deps if d in mt])
        oldest_out = _oldest(outs)
        if not outs:
            cls, state = "none", _("not generated yet")
        elif newest_dep and oldest_out and oldest_out < newest_dep:
            cls, state = "old", _("older than the models: regenerate")
        else:
            cls, state = "", _("up to date")
        if outs and key in mismatch:                 # 0.13.13: the drawing does not show what the database has
            cls, state = "old", mismatch[key]
        each = None
        if key == "lists":                           # 0.15.53: the state of the tile from each list, not from the oldest file
            each = list_states(db, files)
            old = [a for a, (c, _w) in each.items() if c == "old"]
            made = [a for a, (c, _w) in each.items() if c != "none"]
            if not made:
                cls, state = "none", _("not generated yet")
            elif old:
                names = dict(acts)
                cls, state = "old", _("{n} of {m} older than their models: {names} (red dot)").format(
                    n=len(old), m=len(made), names=", ".join(names.get(a, a) for a in old))
            else:
                cls, state = "", _("up to date")
        when = time.strftime("%d/%m %H:%M", time.localtime(_newest(outs))) if outs else ""
        stat = (" · " + _("{n} file(s)").format(n=len(outs)) + f" · {when}") if outs else ""
        out.append({"key": key, "name": name, "kind": kind, "description": desc, "color": color, "outputs": outs, "cls": cls, "state": state,
                    "stat": stat, "actions": acts, "link": link, "each": each})
    return out
