"""0.14.3 — the tab Settings of the dashboard: every setting of the project in one form, saved through the operation
settings_set (the rules are in openpnid/settings.py)."""

from __future__ import annotations

import html
import json

from .. import settings as st
from ..i18n import _

E = html.escape


def tabs(active: str) -> str:
    """The tabs of the dashboard: Project, Workflow (0.14.7), Status (0.14.4), Settings."""
    out = ""
    for href, key, label in (("/", "project", _("Project")), ("/workflow", "workflow", _("Workflow")), ("/status", "status", _("Status")),
                             ("/settings", "settings", _("Settings"))):
        out += f"<a class='btn{'' if key == active else ' sec'}' href='{href}'>{E(label)}</a> "
    return f"<p class='tabs'>{out}</p>"


def _row(label: str, field: str, help_text: str = "") -> str:
    return (f"<span class='lbl'>{E(label)}</span><span>{field}"
            + (f" <span class='help'>{E(help_text)}</span>" if help_text else "") + "</span>")


def _text(name: str, value, width: int = 320, placeholder: str = "") -> str:
    return f"<input type='text' name='{name}' value='{E(str(value or ''))}' style='max-width:{width}px' placeholder='{E(placeholder)}'>"


def _select(name: str, value: str, options) -> str:
    opts = "".join(f"<option value='{E(v)}'{' selected' if v == value else ''}>{E(t)}</option>" for v, t in options)
    return f"<select name='{name}'>{opts}</select>"


def page(db) -> str:
    s = st.read(db.root)
    p, d, ln, g, c = s["project"], s["drawings"], s["lines"], s["program"], s["computer"]
    tb = d["title_block"]
    cases = [("", "—")] + [(r["code"], f"{r['code']} — {r['name'] or ''}") for r in db.rows("SELECT code, name FROM operating_case ORDER BY sort, code")] \
        if db.scalar("SELECT name FROM sqlite_master WHERE name = 'operating_case'") else [("", "—")]
    grid = "class='grid' style='grid-template-columns:190px 1fr'"
    out = tabs("settings")
    out += "<p class='help'>" + E(_("The settings of this project, in one place. Save writes them into project.json (and the line settings into the "
                                    "piping model, which is loaded); the drawings show them at the next Generate. The settings of this computer "
                                    "stay on this computer.")) + "</p>"
    out += f"<form method='post' action='/settings/save'><input type='hidden' name='settings_form' value='1'><h2>{E(_('Project'))}</h2><div {grid}>"
    out += _row(_("code"), f"<b>{E(p['code'])}</b>", _("cannot be changed: it is in the names of the files and in the drawing numbers — save as… (in the header) makes a copy with another code"))
    out += _row(_("name"), _text("project.name", p["name"], 420))
    out += _row(_("client"), _text("project.client", p["client"], 420))
    from . import project_colour as pc                      # 0.16.63 (issue #32)
    out += _row(_("colour in the dashboard"), _select("project.colour", p["colour"], [("auto", _("automatic"))] + list(pc.names().items())),
                _("the header and the background of the pages of this project, the dot on the Projects page and the icon of the tab; automatic: "
                  "a colour of its own when another project would look the same. A copy does not take it"))
    out += _row(_("language of the documents"), _select("project.language", p["language"], [(x, x) for x in s["languages"]]),
                _("lists, datasheets, drawings; the dashboard keeps its own language"))
    out += _row(_("start"), f"<input type='date' name='project.start' value='{E(p['start'])}'>", _("first day of the Gantt (empty: today)"))
    out += _row(_("revision"), _text("project.revision", p["revision"], 80), _("REV of the title blocks and the lists"))
    out += _row(_("goal"), f"<span id='goal'></span>" + _select("project.goal", p["goal"], [(g["id"], g["title"]) for g in s["goals"]]),   # 0.14.7
                _("what the project wants to get: what is outside it is not measured, not proposed, not checked — its data stays (tab Workflow)"))
    ticks = set(p["deliverables"]) if p["goal"] == "custom" else set(next((g["deliverables"] for g in s["goals"] if g["id"] == p["goal"]), []))
    boxes = "".join(f"<label class='inline' style='display:inline-block;font-weight:normal;margin-right:12px'><input type='checkbox' class='deliv' "
                    f"name='deliv.{E(d['id'])}'{' checked' if d['id'] in ticks else ''}> {E(d['title'])}</label>" for d in s["deliverables"])
    pre = json.dumps({g["id"]: g["deliverables"] for g in s["goals"]})
    out += _row(_("documents"), boxes + (f"<script>(function(){{var pre={pre};var sel=document.querySelector(\"select[name='project.goal']\");"
                                       "var bx=document.querySelectorAll('input.deliv');"
                                       "sel.addEventListener('change',function(){if(sel.value==='custom')return;var l=pre[sel.value]||[];"
                                       "bx.forEach(function(b){b.checked=l.indexOf(b.name.slice(6))>=0;});});"
                                       "bx.forEach(function(b){b.addEventListener('change',function(){sel.value='custom';});});})();</script>"),
                _("the documents the goal gives — a shortcut ticks them; ticking by hand makes the goal Custom (what they need is included by itself)"))      # 0.14.9
    out += _row(_("nozzles"), _select("project.nozzles", p["nozzles"], [("implicit", _("implicit — joined by role, details later")), ("named", _("named (by hand)")),
                                                                         ("detailed", _("detailed"))]),
                _("implicit: in Connections, join two items or mount an instrument without choosing the nozzle (one candidate: done; more: you choose); "
                  "the warnings on the details of the nozzles are not shown"))
    out += f"</div><h2>{E(_('Sheets and title block'))}</h2><div {grid}>"
    out += _row(_("format of the new sheets"), _select("drawings.sheet_format", d["sheet_format"], [(f, f) for f in s["formats"]]),
                _("a sheet that exists keeps its format: change it in the tab Sheets"))
    out += _row(_("caps in the P&ID"), _select("drawings.caps", d["caps"], [("hidden", _("not drawn — the nozzle is marked closed")),
                                                                             ("symbol", _("drawn — the symbol, without a tag"))]),
                _("a cap closes a free nozzle so that it is not an orphan; it is an accessory: never in the equipment list, always in the accessories list"))      # 0.15.12
    out += _row(_("layout of a new page of the P&ID"), _select("drawings.first_layout", d["first_layout"], [("topology", _("from how its objects are connected (as Reposition)")),
                                                                                                         ("grid", _("in rows, equipment by equipment"))]),
                _("only for a page drawn for the first time; a page drawn before keeps its places (Reposition in the tab Sheets lays one out again)"))      # 0.15.83
    out += _row(_("versions kept of every drawing"), _text("drawings.history_keep", d["history_keep"], 80),
                _("before every Generate the drawing as it was is kept, dated, in the folder _history next to it: the tab Drawings goes back to one (undo, redo)"))      # 0.15.33
    out += _row(_("document status"), _text("drawings.title_block.doc_status", tb["doc_status"], 260))
    out += _row(_("legal owner"), _text("drawings.title_block.legal_owner", tb["legal_owner"], 420))
    out += _row(_("company (logo)"), _text("drawings.title_block.company", tb["company"], 140) + " " + _text("drawings.title_block.company_2", tb["company_2"], 200),
                _("the two words of the logo column: the first bold green, the second blue"))
    out += _row(_("contacts"), f"<textarea name='drawings.title_block.contacts' rows='3' style='max-width:520px'>{E(chr(10).join(x for x in tb['contacts'] if x))}</textarea>",
                _("three lines at most"))
    out += _row(_("owner note"), f"<textarea name='drawings.title_block.owner_note' rows='2' style='max-width:520px'>{E(tb['owner_note'])}</textarea>")
    out += f"</div>" + pid_look_section(d["pid"]) + f"<h2>{E(_('Lines'))}</h2><div {grid}>"
    out += _row(_("master case"), _select("lines.master_case", ln["master_case"], cases), _("the case the line list and the sizing refer to (a line may name its own)"))
    out += _row(_("line name"), _text("lines.line_name", ln["line_name"], 420),
                _("speaking name composed from the attributes: {dn} {service} {number} {pipe_class} {insulation} — text only, the number is the key"))
    out += _row(_("P&ID label"), _select("lines.line_label", ln["line_label"], [("number", _("number")), ("name", _("speaking name"))]))
    out += f"</div><h2>{E(_('Program'))}</h2><div {grid}>"
    out += _row(_("automatic snapshot"), f"<label class='inline' style='display:inline;font-weight:normal'><input type='checkbox' name='program.auto_snapshot'"
                f"{' checked' if g['auto_snapshot'] else ''}> {E(_('before every Load, when something changed'))}</label>")
    out += _row(_("Check"), _select("program.check", g["check"], [("on_request", _("on request (button Check)")), ("after_load", _("also after every Load"))]),
                _("its findings are shown in the form of each object and in the lists of the items"))
    out += _row(_("pipe class library"), _text("program.pipe_class_library", g["pipe_class_library"], 420), _("an extra folder of pipe classes (*.json); empty: only the standard ones"))
    out += _row(_("blueprint libraries"), f"<textarea name='program.blueprints' rows='2' style='max-width:520px'>{E(chr(10).join(g['blueprints']))}</textarea>",
                _("extra folders, one per line"))
    out += _row(_("parts catalogs"), f"<textarea name='program.parts' rows='2' style='max-width:520px'>{E(chr(10).join(g.get('parts', [])))}</textarea>",
                _("folders of parts catalogs (a catalog, or a folder of catalogs), one per line; the tab Parts"))
    out += _row(_("roles library"), _text("program.roles_library", g.get("roles_library", ""), 420) + f" <a href='/roles'>{E(_('Roles…'))}</a> <a href='/design-rules'>{E(_('Design rules…'))}</a> <a href='/propose-class'>{E(_('Propose a new class…'))}</a>",
                _("the folder of your own roles and design rules (catalog/roles.json, catalog/design_rules.json in it), shared by your projects; empty: the standard and the project only"))
    out += f"</div><h2>{E(_('This computer'))}</h2><div {grid}>"
    found = c["drawio_found"] or (_("switched off") if c.get("drawio_export") == "off" else _("NOT FOUND"))
    out += _row(_("draw.io desktop"), _text("computer.drawio", c["drawio"], 420, _("found by itself")), _("now: {exe}").format(exe=found))
    out += _row(_("export of the drawings"), _select("computer.drawio_export", c.get("drawio_export", "on"), [("on", _("on")), ("off", _("off"))]),     # 0.16.39
                _("off: the drawings are written, draw.io is never started for the SVG and the PDF (a draw.io that cannot read the temporary folder, a slow computer)"))
    out += _row(_("reports of problems"), _text("computer.issue_repo", c.get("issue_repo", ""), 260, "openpnid/openpnid"),     # 0.16.59 (LISTA 92)
                _("empty: Report a problem opens the form of a new issue of the public repository in the browser, filled in. owner/name: with the GitHub command line gh signed in, it sends it there directly, after your yes"))
    from .. import updates as up                              # 0.15.127 (point 83): asked, never automatic
    out += _row(_("updates"), _select("computer.update_check", c.get("update_check", up.DEFAULT_CHOICE), [(k, up.choice_label(k)) for k in up.CHOICES])
                + f" <button class='btn sec' form='updcheck'>{E(_('Check for updates'))}</button> <a href='/updates'>{E(_('Updates…'))}</a>",
                _("ask: the question at every start of the dashboard; check at start: once, without asking; never: only with the button. A check reads the list of releases on GitHub and sends nothing of your projects"))
    out += f"<span></span><span><button class='btn'>{E(_('Save'))}</button></span></div></form>"
    out += "<form id='updcheck' method='post' action='/updates/check'></form>"
    out += units_section(db)                                  # 0.15.25
    out += plugins_section()                                  # 0.15.124
    return out


def plugins_section() -> str:
    """0.15.124 (point 81): the plugins installed on this computer — version, rights (internet and programs in red), state, the reason
    when one cannot be used; Activate shows the rights first and asks, Switch off at once. Installed is not active."""
    from .. import plugins
    rows = plugins.discover()
    head = (f"<h2 id='plugins'>{E(_('Plugins'))}</h2><p class='help'>"
            + E(_("Python packages that add to OpenPnID (entry point openpnid.plugins). Installed is not active: you activate one on this computer after "
                  "seeing the rights it asks for. A plugin changes the project only through the operations, with the limits of an AI. Help: Plugins."))
            + "</p>")
    if not rows:
        return head + f"<p>{E(_('No plugins installed.'))}</p>"
    out = [f"<table><tr><th>{E(_('Plugin'))}</th><th>{E(_('Version'))}</th><th>{E(_('Rights'))}</th><th>{E(_('State'))}</th><th></th></tr>"]
    for pl in rows:
        d = pl.as_dict()
        rights = ", ".join(f"<b style='color:#c0392b'>{E(r)}</b>" if r in plugins.SHOWN_RED else E(r) for r in d["rights"]) or "—"
        if d["active"]:
            state, btn = _("active"), (f"<form method='post' action='/settings/plugins' style='display:inline'><input type='hidden' name='name' value='{E(pl.name)}'>"
                                         f"<button class='btn sec' name='do' value='disable'>{E(_('Switch off'))}</button></form>")
        elif not d["ok"]:
            state, btn = _("not usable: {error}").format(error=d["error"]), ""
        else:
            state, btn = _("installed, not active"), (f"<form method='post' action='/settings/plugins' style='display:inline'><input type='hidden' name='name' value='{E(pl.name)}'>"
                                                       f"<button class='btn' name='do' value='ask'>{E(_('Activate…'))}</button></form>")
        out.append(f"<tr><td>{E(pl.name)}</td><td>{E(str(d['version']))}</td><td>{rights}</td><td>{E(state)}</td><td>{btn}</td></tr>")
    return head + "".join(out) + "</table>"


def plugin_confirm(name: str) -> str:
    """The rights a plugin asks for, before it is activated: Activate or Cancel."""
    from .. import plugins
    pl = plugins.find(name)
    if pl is None or not pl.ok:
        return f"<p>{E(_('There is no usable plugin {name}.').format(name=name))}</p>"
    red = " style='color:#c0392b'"
    items = "".join(f"<li{red if r in plugins.SHOWN_RED else ''}>{E(t)}</li>" for r, t in zip(pl.rights, plugins.rights_text(pl)))
    return (f"<p>{E(_('Plugin {name} {version} by {author} ({licence}) asks for these rights on this computer:').format(name=pl.name, version=pl.manifest.get('version', ''), author=pl.manifest.get('author', '?'), licence=pl.manifest.get('licence') or pl.manifest.get('license') or '?'))}</p>"
            f"<ul>{items or '<li>' + E(_('none')) + '</li>'}</ul>"
            f"<p class='help'>{E(_('Installing a plugin means trusting who wrote it, as for every program. It never touches the hierarchy, the tags, the classes or a confirmed value, and its removals wait for a person.'))}</p>"
            f"<form method='post' action='/settings/plugins'><input type='hidden' name='name' value='{E(pl.name)}'>"
            f"<button class='btn' name='do' value='enable'>{E(_('Activate'))}</button> <a class='btn sec' href='/settings#plugins'>{E(_('Cancel'))}</a></form>")


def pid_look_section(lk: dict) -> str:
    """0.15.31 (point 22): the look of the P&ID — a factor of size per kind of symbol, their colours, size and colour of the texts —
    with a small drawing that follows the fields (the drawing library of the dashboard draws it) and 'standard values'."""
    from ..pid import look as lookm
    kinds = {"equipment": _("equipment"), "inline": _("valves and in-line objects"), "instrument": _("instruments (bubbles)"), "fitting": _("fittings (tee, reducer, cap)"),
             "existing": _("existing objects and lines (already on site)")}
    texts = {"tag": _("tag"), "name": _("name"), "line": _("label of the lines"), "nozzle": _("names of the nozzles (N1…)"), "bubble": _("text of the bubbles"),
             "note": _("notes of the sheet")}
    cats = {"vessels": _("vessels and columns (TK, RX, COL, SIL, SEP, EV, EW, CY, leaf filter)"), "thermal": _("heat exchangers and thermal (HE, HT, HP, CT, DY, BLR, BRN)"),
            "machines": _("machines (pumps, fans, compressors, mixers…)"), "drives": _("motors and drives (MO, VSD)"),
            "packages": _("packages and stations (PK, DF, SCL, filters, bag filter)"), "valves": _("valves (safety valves, breathers, flame arresters, regulators too)"),
            "line_accessories": _("line accessories (SG, FX, SR, STR, RO, SMP, FE)"), "fittings": _("fittings (tee, reducer, cap)"),
            "instruments": _("instrumentation and control (bubbles)")}
    srows = "".join(f"<tr><td>{E(cats[k])}</td><td><input type='number' step='0.05' min='{lookm.SCALE_RANGE[0]}' max='{lookm.SCALE_RANGE[1]}' "
                    f"name='drawings.pid.scale.{k}' value='{lk['scale'][k]:g}' style='width:80px'></td></tr>" for k in lookm.CATEGORIES)     # 0.15.34
    rows = "".join(f"<tr><td>{E(kinds[k])}</td>"
                   f"<td><input type='color' name='drawings.pid.color.{k}' value='{E(lk['color'][k])}'></td></tr>" for k in lookm.KINDS)
    trows = "".join(f"<tr><td>{E(texts[k])}</td><td><input type='number' step='0.5' min='{lookm.SIZE_RANGE[0]}' max='{lookm.SIZE_RANGE[1]}' "
                    f"name='drawings.pid.text.{k}.size' value='{lk['text'][k]['size']:g}' style='width:80px'> pt</td>"
                    f"<td><input type='color' name='drawings.pid.text.{k}.color' value='{E(lk['text'][k]['color'])}'></td></tr>" for k in lookm.TEXTS)
    js = ("<script>(function(){var box=document.getElementById('pidlook');if(!box)return;var form=box.closest('form');var seq=0;"
          "function draw(){var n=++seq;var fd=new URLSearchParams();box.querySelectorAll('input').forEach(function(i){fd.append(i.name,i.value);});"
          "var m=window.location.pathname.match(/^\\/p\\/[^\\/]+/);fetch((m?m[0]:'')+'/settings/pid-preview',{method:'POST',body:fd}).then(function(r){return r.ok?r.text():Promise.reject(r.status);})"
          ".then(function(xml){paint(n,xml,0);}).catch(function(){});}"
          "function paint(n,xml,k){if(n!==seq)return;var D=window.OpenPnIDDraw;if(!D||!D.ready()){if(k<40)setTimeout(function(){paint(n,xml,k+1);},150);return;}"
          "var g=document.getElementById('pidlook-g');g.innerHTML='';g.appendChild(D.svgOf(xml,460,220,2.5));}"
          "box.addEventListener('input',function(){clearTimeout(box._t);box._t=setTimeout(draw,250);});"
          "if(document.readyState==='complete')draw();else window.addEventListener('load',draw);})();</script>")
    return (f"<h2 id='pid-look'>{E(_('P&ID drawing'))}</h2><p class='help'>"
            + E(_("The size of the symbols: a factor per category (1 = the size of the library; less for a denser drawing). A symbol scaled by hand in draw.io "
                  "keeps its size; one still at its automatic size follows the factor at the next Generate, on its centre. The colours of the symbols "
                  "by kind (the lines keep the colours of their services). The texts keep their size whatever the factor; the texts of an instrument "
                  "take the colour of the instruments."))
            + f"</p><div id='pidlook' style='display:flex;gap:24px;flex-wrap:wrap;align-items:flex-start'><div>"
            f"<table class='nodt'><thead><tr><th>{E(_('symbols'))}</th><th>{E(_('scale'))}</th></tr></thead><tbody>{srows}</tbody></table>"
            f"<table class='nodt' style='margin-top:8px'><thead><tr><th>{E(_('symbols'))}</th><th>{E(_('colour'))}</th></tr></thead><tbody>{rows}</tbody></table>"
            f"<table class='nodt' style='margin-top:8px'><thead><tr><th>{E(_('texts'))}</th><th>{E(_('size'))}</th><th>{E(_('colour'))}</th></tr></thead><tbody>{trows}</tbody></table>"
            f"<p><button class='btn sec' name='drawings.pid' value='standard' onclick=\"return confirm('{E(_('Back to the standard look of the P&ID?'))}')\">"
            f"{E(_('standard values'))}</button></p></div>"
            f"<div><b>{E(_('Preview'))}</b> <span class='help'>{E(_('not saved'))}</span><div id='pidlook-g' style='min-width:300px;min-height:140px;border:1px solid #d6dee3;background:#fff'></div></div></div>"
            + js)


def look_values(form: dict) -> dict | str:
    """drawings.pid.* of the form -> {scale, color, text}; 'standard' for the button."""
    if form.get("drawings.pid") == "standard":
        return "standard"
    out: dict = {"scale": {}, "color": {}, "text": {}}
    for k, v in form.items():
        parts = k.split(".")
        if parts[:2] != ["drawings", "pid"] or len(parts) < 4:
            continue
        if parts[2] in ("scale", "color") and len(parts) == 4:
            out[parts[2]][parts[3]] = v
        elif parts[2] == "text" and len(parts) == 5:
            out["text"].setdefault(parts[3], {})[parts[4]] = v
    return out


def values_from_form(form: dict) -> dict:
    """The form -> the values of settings_set (every field: what did not change is not reported)."""
    out: dict = {"project": {}, "drawings": {"title_block": {}}, "lines": {}, "program": {}, "computer": {}}
    if any(k.startswith("drawings.pid") for k in form):          # 0.15.31: the look of the P&ID
        out["drawings"]["pid"] = look_values(form)
    for k, v in form.items():
        parts = k.split(".")
        if parts[0] not in out or len(parts) < 2 or k.startswith("drawings.pid"):
            continue
        if parts[0] == "drawings" and parts[1] == "title_block" and len(parts) == 3:
            out["drawings"]["title_block"][parts[2]] = v.splitlines() if parts[2] == "contacts" else v
        elif len(parts) == 2:
            out[parts[0]][parts[1]] = v.splitlines() if k in ("program.blueprints", "program.parts") else v
    if ("settings_form" in form or "goal_form" in form) and form.get("project.goal") == "custom":      # 0.14.9: the ticks of a goal of its own
        out["project"]["deliverables"] = [k[6:] for k in form if k.startswith("deliv.")]
    if "settings_form" in form or "program.auto_snapshot" in form:     # an unticked box sends nothing: only the whole form turns it off (0.14.7)
        out["program"]["auto_snapshot"] = "program.auto_snapshot" in form
    return {k: v for k, v in out.items() if v and (k != "drawings" or v.get("title_block") or len(v) > 1)}


def units_section(db) -> str:
    """0.15.25 (point 13): the table of the units of the project — symbol, quantity, description, where it is used — with
    add / change (the same symbol again) and remove (refused for a unit in use: where it is used is listed); the units used that
    are not in the table, with 'add to the table'. Every change writes project.json › units and the table uom of the database."""
    from .. import units as un
    rows = un.table(db)
    used = un.used(db)
    quantities = sorted({r["quantity"] for r in rows})
    trs = []
    for r in sorted(rows, key=lambda x: (x["quantity"], x["id"])):
        where = used.get(r["symbol"], [])
        rm = (f"<span class='help' title='{E('; '.join(where[:20]))}'>{E(_('used: {n}').format(n=len(where)))}</span>" if where else
              f"<form method='post' action='/settings/units' class='inline' onsubmit=\"return confirm('{E(_('Remove {unit} from the table?').format(unit=r['symbol']))}')\">"
              f"<input type='hidden' name='do' value='remove'><input type='hidden' name='symbol' value='{E(r['symbol'])}'><button class='btn sec'>{E(_('remove'))}</button></form>")
        trs.append(f"<tr><td class='k'>{r['id']}</td><td><b>{E(r['symbol'])}</b></td><td>{E(r['quantity'])}</td><td>{E(r['description'])}</td><td class='acts'>{rm}</td></tr>")
    unknown = un.unknown(db)
    extra = ""
    if unknown:
        items = "".join(
            f"<tr><td><b>{E(u)}</b></td><td class='k'>{E('; '.join(w[:3]) + (' …' if len(w) > 3 else ''))}</td><td>"
            f"<form method='post' action='/settings/units' class='inline'><input type='hidden' name='do' value='add'><input type='hidden' name='symbol' value='{E(u)}'>"
            f"<input type='text' name='quantity' list='dl-quantities' placeholder='{E(_('quantity'))}' style='width:170px' required> "
            f"<input type='text' name='description' placeholder='{E(_('description'))}' style='width:200px'> <button class='btn'>{E(_('add to the table'))}</button></form></td></tr>"
            for u, w in sorted(unknown.items()))
        extra = (f"<p class='warn'>{E(_('Units used in the project that are not in the table: add them (with their quantity), or choose a unit of the table where they are used. Nothing is changed by itself.'))}</p>"
                 f"<table class='nodt'><thead><tr><th>{E(_('unit'))}</th><th>{E(_('used in'))}</th><th></th></tr></thead><tbody>{items}</tbody></table>")
    dl = "<datalist id='dl-quantities'>" + "".join(f"<option value='{E(q)}'>" for q in quantities) + "</datalist>"
    add = (f"<form method='post' action='/settings/units' style='margin:8px 0'><input type='hidden' name='do' value='add'>"
           f"<input type='text' name='symbol' placeholder='{E(_('symbol, e.g. Nm3/h'))}' style='width:130px' required> "
           f"<input type='text' name='quantity' list='dl-quantities' placeholder='{E(_('quantity'))}' style='width:190px' required> "
           f"<input type='text' name='description' placeholder='{E(_('description'))}' style='width:280px'> "
           f"<button class='btn'>{E(_('add or change'))}</button> <span class='help'>{E(_('the same symbol again changes its quantity and description'))}</span></form>")
    own = "units" in (db.config or {})
    reset = (f" <form method='post' action='/settings/units' class='inline' onsubmit=\"return confirm('{E(_('Go back to the standard table of the program? The units in use stay.'))}')\">"
             f"<input type='hidden' name='do' value='standard'><button class='btn sec'>{E(_('back to the standard table'))}</button></form>") if own else ""
    return (f"<h2 id='units'>{E(_('Units of measure'))}</h2><p class='help'>"
            + E(_("The units the forms offer: a unit is chosen from this table, never typed. Units of different quantities are never compared nor converted "
                  "(bar(g) and bar(a) are different quantities). {n} units, {q} quantities; {src}.").format(
                n=len(rows), q=len(quantities), src=_("the table of this project (project.json)") if own else _("the standard table of the program")))
            + f"{reset}</p>{extra}{add}{dl}<div class='wrap'><table id='uomt'><thead><tr><th>id</th><th>{E(_('symbol'))}</th><th>{E(_('quantity'))}</th>"
            f"<th>{E(_('description'))}</th><th></th></tr></thead><tbody>{''.join(trs)}</tbody></table></div>")
