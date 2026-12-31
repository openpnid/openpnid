"""openpnid web dashboard — local web app (Python standard library only, no Flask).

    python3 -m openpnid web [--port 8015]     then open http://127.0.0.1:8015

Pages: dashboard (project, actions, last output), tree (v_tree), views (every database view
with a filter box), model editor (sections of bfd_model.json / pfd_model.json / balance_model.json / ctrl_model.json,
forms generated from webui/forms.json), raw JSON editor, balance page (recorded stream values, compositions and
utility consumptions per case — webui/balance.py), database schema (tables from sqlite_master + ER diagram),
drawings (read-only .drawio viewer).
No logic here: data comes from the database views, edits go to the model files, actions run the CLI commands.
Binds to 127.0.0.1 only. Plain styling on purpose: it will be made nice later.

0.10 — several projects on one server: every project lives under /p/<code>/… (one App per project, one database
connection per request); / is the project chooser (registry, open a folder, new project). The current user (cookie,
else P15_USER / config) is written in the _meta of the model files saved here and in 00_management/audit.jsonl;
every model form carries the fingerprint of its file and a save is refused when the file changed meanwhile.
"""

import html
import json
import mimetypes
import re
import secrets
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, parse_qsl, urlparse, quote, unquote

from ..db import ProjectDB
from ..diagrams import NOTHING_DRAWN
from ..i18n import _, ct
from .. import project as prj
from . import actions, chooser
from .. import units as units_mod
from ..piping import set_line_values, typ_line_label
from .drawings import Drawings
from .models import Models
from .balance import BalancePage
from . import balance as balance_mod
from . import tables
from . import cards
from ..ops import duplicate as dup
from ..ops.removal import Removal, Trash, rename_component
from ..pid import previews
from ..db import catalog_rules

SYMBOL_CSS = """<style>.symbox{display:flex;flex-wrap:wrap;gap:8px;margin:4px 0}.symbox[hidden]{display:none}
.symcard{display:flex;flex-direction:column;align-items:center;gap:4px;border:1px solid #ccc;border-radius:6px;padding:6px 8px;min-width:92px;cursor:pointer;font-weight:normal}
.symcard img{height:84px;max-width:150px}.symcard:has(input:checked){border-color:#0369a3;background:#eef6fb}
.symdraw{display:flex;align-items:center;justify-content:center;height:84px;min-width:60px;max-width:150px}.symdraw svg{max-height:84px;max-width:150px}</style>"""

LIB_DIR = Path(__file__).resolve().parent / "static" / "mxgraph"
LIB_FILES = ("mxClient.min.js",)


def drawing_lib() -> bool:
    """Is the drawing library in the program (static/mxgraph: mxGraph 4.2.2, 0.15.18; the viewer of draw.io in 0.15.16)? Without
    it the box Symbol falls back on the pictures made by draw.io, and the form of an item has no preview."""
    return all((LIB_DIR / f).is_file() for f in LIB_FILES)


def stencils_js() -> bytes:
    """0.15.18: /static/symbol-stencils.js — the stencils of our symbols, read from symbols.json, for mxGraph to register by the
    name the styles give them (shape=stencil(...)). Made again when symbols.json changes."""
    from ..pid import own_symbols
    fp = previews.fingerprint()
    if _STENCILS_JS.get("fp") != fp:
        _STENCILS_JS.update(fp=fp, js=own_symbols.stencils_js(json.loads(previews.SYMBOLS.read_text(encoding="utf-8"))).encode("utf-8"))
    return _STENCILS_JS["js"]


_STENCILS_JS: dict = {}


def drawing_scripts() -> str:
    """The drawing library (mxGraph), the stencils of our symbols and the script that draws with them. mxGraph is told not to
    load its resources and style sheets: nothing is fetched, not even from the dashboard."""
    if not drawing_lib():
        return ""
    cfg = ("<script>window.mxBasePath='/static/mxgraph';window.mxImageBasePath='/static/mxgraph/images';"
           "window.mxLoadResources=false;window.mxLoadStylesheets=false;</script>")
    return (cfg + "".join(f"<script defer src='/static/mxgraph/{f}'></script>" for f in LIB_FILES)
            + f"<script defer src='/static/symbol-stencils.js?v={previews.fingerprint()}'></script><script defer src='/static/symprev.js'></script>")


SYMPREV_CSS = """<style>.symprev{position:fixed;right:16px;top:96px;width:260px;max-height:calc(100vh - 120px);overflow:auto;background:#fff;
border:1px solid #d0d7de;border-radius:6px;padding:8px 10px;z-index:5;box-shadow:0 1px 4px rgba(0,0,0,.08)}
.symprev .g{display:flex;justify-content:center;min-height:120px;align-items:center}.symprev .g svg{max-width:100%;height:auto}
body.has-symprev main{margin-right:296px}
.nozlist{font-size:12px}.nozlist li{margin:3px 0}.nozlist .help{font-size:11px}
@media (max-width:1000px){.symprev{position:static;width:auto;max-height:none;margin:8px 0}body.has-symprev main{margin-right:0}}</style>"""


def agitator_candidates(lst: list, tank: dict) -> tuple:
    """0.13.26: what an agitated vessel can use of what its equipment already has — ((choices, proposed), …) for the nozzle
    (name), the agitator and the motor (index in the items of the equipment). Nozzles of the vessel that carry no mounted
    object; agitators mounted on nothing; motors that drive nothing. Proposed: the nozzle with the role agitator, the first
    free agitator, the motor whose name speaks of an agitator."""
    hosts = {str(h) for h in (tank.get("role"), tank.get("tag"), tank.get("name")) if h}
    busy = {str(s.get("mounted_on")).rsplit(":", 1)[1] for s in lst if ":" in str(s.get("mounted_on") or "")
            and str(s.get("mounted_on")).rsplit(":", 1)[0] in hosts}
    noz = [(c["name"], f"{c['name']} — {c.get('description') or c.get('role') or ''}".rstrip(" —")) for c in tank.get("components") or []
           if c.get("name") and c.get("kind", "nozzle") == "nozzle" and c["name"] not in busy and (c.get("role") in (None, "", "agitator"))]
    noz_now = next((c["name"] for c in tank.get("components") or [] if c.get("role") == "agitator" and c.get("name") not in busy), None)

    def label(s):
        return f"{s.get('tag') or s.get('role') or ''} {s.get('name') or ''}".strip()
    ags = [(i, label(s)) for i, s in enumerate(lst) if s.get("class") == "AG" and not s.get("mounted_on") and s is not tank]
    mos = [(i, label(s)) for i, s in enumerate(lst) if s.get("class") == "MO" and not s.get("drives")]
    mo_now = next((i for i, _l in mos if "agitat" in str(lst[i].get("name") or "").lower()), None)
    for i, _l in ags:                                         # a free agitator that has its motor already: that motor, with it
        d = agitator_driver(lst, lst[i])
        if d is not None:
            mos.append((d, _("{motor} — it drives {agitator}").format(motor=label(lst[d]), agitator=lst[i].get("name", ""))))
            if i == ags[0][0]:
                mo_now = d
    return (noz, noz_now), (ags, ags[0][0] if ags else None), (mos, mo_now)


def agitator_driver(lst: list, ag: dict):
    """Index of the motor that already drives this agitator (its 'drives' is the role, the name or the tag of the agitator)."""
    names = {str(x) for x in (ag.get("role"), ag.get("name"), ag.get("tag")) if x}
    return next((i for i, s in enumerate(lst) if s.get("class") == "MO" and str(s.get("drives") or "") in names), None)

def symbol_box(rec: dict) -> str:
    """0.13.23: the symbols a class can be drawn with, as pictures to choose from. Saved as the attribute 'symbol'; the same
    choice decides which parts the class asks for. A new item has no class yet: the box of every class is in the page and
    the script shows the one of the class chosen."""
    cls = str(rec.get("class") or "")
    now = previews.picked(cls, tables.variant_text(rec.get("attrs"))) if cls else ""
    boxes = []
    for c in ([cls] if cls else previews.classes_with_choices()):
        ch = previews.choices(c)
        if not ch:
            continue
        if drawing_lib():                            # 0.15.16: drawn by the browser, at once (0.15.18: with mxGraph and our stencils)
            from ..pid.preview import box_symbols
            pics = {v: f"<span class='symdraw' data-style='{E(st)}' data-w='{w}' data-h='{h}'></span>" for v, _l, st, w, h in box_symbols(c)}
        else:                                       # the pictures made by draw.io (once per computer)
            pics = {}
        cards = "".join(
            f"<label class='symcard'><input type='radio' name='symbol_variant__{E(c)}' value='{E(v)}'{' checked' if v == (now if c == cls else '') else ''}>"
            + (pics.get(v) or f"<img loading='lazy' src='/symbol/{E(previews.key_of(c, v))}.svg' alt=''>") + f"<span>{E(label)}</span></label>" for v, label in ch)
        boxes.append(f"<div class='symbox' data-cls='{E(c)}'{'' if cls else ' hidden'}>{cards}</div>")
    if not boxes:
        return ""
    help_ = _("How the item is drawn on the P&ID, and which parts its class asks for. Saved as the attribute symbol. Parts already there "
              "are not touched: after changing it, use + required components of the class.")
    return (f"<label>{E(_('Symbol'))}</label>{''.join(boxes)}<div class='help'>{E(help_)}</div>{SYMBOL_CSS}")


from . import help as helpmod
from . import parts_page
from . import assistant_strip

STATIC_DIR = Path(__file__).resolve().parent / "static"

E = html.escape


class Raw(str):
    """A cell value that is already HTML (App.table does not escape it) — 0.11.9: the tag / key of a list row is a link to its form."""


_req = threading.local()          # per-request data (the current user, the path, the session id) for page()

PICKER_ASSETS = """<style>details.ct{margin:4px 0}details.ct.top>summary{font-size:15px;cursor:pointer;padding:3px 0}details.ct.sub{margin-left:22px}
details.ct.sub>summary{cursor:pointer;color:#0369a3}details.ct>p{margin:2px 0 6px 22px}details.ct.top>p{margin-left:22px}</style>
<script>
function ctAll(o){document.querySelectorAll('#cttree details').forEach(function(d){d.open=o;});}
document.getElementById('ctq').addEventListener('input',function(){var q=this.value.trim().toLowerCase();
 document.querySelectorAll('#cttree a.cl').forEach(function(a){a.style.display=(!q||a.dataset.s.indexOf(q)>=0)?'':'none';});
 document.querySelectorAll('#cttree details.sub').forEach(function(d){var any=!q||Array.prototype.some.call(d.querySelectorAll('a.cl'),function(a){return a.style.display!=='none';});d.style.display=any?'':'none';if(q)d.open=any;});
 document.querySelectorAll('#cttree details.top').forEach(function(d){var any=!q||Array.prototype.some.call(d.querySelectorAll('a.cl'),function(a){return a.style.display!=='none';});d.style.display=any?'':'none';if(q)d.open=any;});});
</script>"""

CSS = """
body{font-family:Liberation Sans,Arial,sans-serif;font-size:14px;margin:0;background:#f6f8f9;color:#17222a}
header{background:#0369a3;color:#fff;padding:8px 16px;display:flex;gap:18px;align-items:center;flex-wrap:wrap}
header a{color:#fff;text-decoration:none;font-weight:bold}header a:hover{text-decoration:underline}
header .proj{margin-left:auto;font-size:12px;opacity:.9}
header .menu{display:flex;gap:6px 18px;align-items:center;flex-wrap:wrap;flex:0 1 auto;min-width:0}
header .ptitle{flex:1 1 auto;min-width:12em;max-width:36%;text-align:center;line-height:1.15;overflow:hidden}
header .ptitle>div{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
header .ptitle .pname{font-size:19.5px;font-weight:bold}header .ptitle .pwhere,header .ptitle .pfork{font-size:11.5px;opacity:.9}
header .ptitle .pfork a{font-weight:normal;text-decoration:underline}header .proj{flex:0 0 auto;margin-left:0}header.p15h{flex-wrap:nowrap}
main{padding:14px 16px;max-width:1400px}
h1{font-size:20px;margin:0 0 10px}h2{font-size:16px;margin:18px 0 8px;color:#0369a3}
table{border-collapse:collapse;background:#fff;font-size:13px}th,td{border:1px solid #d6dee3;padding:3px 7px;vertical-align:top}
th{background:#e8f4fb;text-align:left;position:sticky;top:0}tr:nth-child(even) td{background:#f7fbfe}
.wrap{overflow:auto;max-height:calc(100vh - 120px)}.wrap>table>thead tr:first-child>th{z-index:2;top:-1px;box-shadow:0 -4px 0 #e8f4fb}
table.stick1 tr>:first-child{position:sticky;left:-1px;z-index:1;background:#fff;box-shadow:-4px 0 0 #fff}table.stick1 tr:nth-child(even)>td:first-child{background:#f7fbfe;box-shadow:-4px 0 0 #f7fbfe}table.stick1 thead tr>th:first-child{z-index:3;background:#e8f4fb;box-shadow:-4px -4px 0 #e8f4fb}table.stick1 thead tr.dtf>th:first-child{background:#f7fbfe;box-shadow:-4px 0 0 #f7fbfe}
a{color:#0369a3}.btn{display:inline-block;background:#0369a3;color:#fff;border:0;padding:5px 10px;border-radius:3px;cursor:pointer;text-decoration:none;font-size:13px}
.btn.sec{background:#fff;color:#0369a3;border:1px solid #0369a3}.btn.del{background:#a33e03}
a.rowlink{color:#a33e03;font-weight:bold;text-decoration:none;border-bottom:1px dotted #a33e03}a.rowlink:hover{color:#18a303;border-bottom-color:#18a303}
a.rowlink.tag{color:#a33e03;white-space:nowrap}td.acts{white-space:nowrap}td.acts form{display:inline;margin:0}
button.ico{border:0;background:none;cursor:pointer;padding:0 3px;vertical-align:middle;line-height:0}button.ico:hover svg{filter:drop-shadow(0 0 1px #0369a3)}
.startbox{border:1px solid #c9d6de;border-left:4px solid #0369a3;background:#fff;padding:8px 12px;border-radius:3px}.startbox>div{margin:4px 0 8px}
dialog.picker{width:min(900px,92vw);max-height:86vh;border:1px solid #0369a3;border-radius:5px;padding:14px 18px}dialog.picker::backdrop{background:rgba(0,0,0,.35)}
td.joined{white-space:nowrap;font-size:12px}td.joined a.btn{padding:1px 7px;font-size:12px}
a.rowedit{color:#0369a3;text-decoration:none;font-size:15px;padding:0 5px;vertical-align:middle}a.rowedit:hover{color:#fff;background:#0369a3;border-radius:3px}
table#existing a{color:inherit;text-decoration:none;display:block}table#existing tr:hover td{background:#eef6fb;cursor:pointer}
button.rowx{border:0;background:none;color:#a33e03;font-weight:bold;cursor:pointer;font-size:16px;padding:0 4px;vertical-align:middle}button.rowx:hover{color:#fff;background:#a33e03;border-radius:3px}
form.inline{display:inline}
pre.out{background:#17222a;color:#e3eaee;padding:10px;border-radius:4px;max-height:420px;overflow:auto;font-size:12px;white-space:pre-wrap}
.ok{color:#18a303;font-weight:bold}.err{color:#a33e03;font-weight:bold}.warn{color:#a33e03}
.card{background:#fff;border:1px solid #d6dee3;border-radius:4px;padding:10px 14px;margin:0 0 12px}
.cards{display:flex;gap:12px;flex-wrap:wrap}.cards .card{min-width:220px}
label{display:block;margin:8px 0 2px;font-weight:bold}input[type=text],input[type=number],select,textarea{width:100%;max-width:640px;padding:4px;font:inherit;box-sizing:border-box}
textarea{font-family:Liberation Mono,monospace;font-size:12px;min-height:90px}.help{color:#5a6a75;font-size:12px}
ul.tree,ul.tree ul{list-style:none;padding-left:18px;margin:2px 0}ul.tree li{margin:1px 0}ul.tree>li{margin:4px 0}
.tag{font-family:Liberation Mono,monospace;font-weight:bold;color:#0369a3}.k{font-family:Liberation Mono,monospace;font-size:12px;color:#5a6a75}
details summary{cursor:pointer}.banner{background:#fff3e6;border:1px solid #a33e03;padding:8px 12px;border-radius:4px;margin-bottom:12px}
.p15dirtybar{position:sticky;top:0;z-index:30;background:#fbe9df;border:1px solid #a33e03;border-radius:4px;padding:6px 10px;margin:0 0 10px;box-shadow:0 2px 4px rgba(0,0,0,.12)}.p15dirtybar .btn{padding:2px 10px}.p15dirty{border-color:#a33e03 !important;box-shadow:0 0 0 1px #a33e03}
.job{position:sticky;top:0;z-index:20}.job.run{background:#eef6fb;border-color:#0369a3}.job.ok{background:#eaf6e6;border-color:#18a303}.job.err{background:#fdecea;border-color:#a33e03}.job .jb-row{display:flex;gap:10px;align-items:center}.job .jb-ico{font-size:18px}.job .jb-state{flex:1}.job .jb-stripe{display:none}.job.run .jb-stripe{display:block;height:4px;margin-top:6px;border-radius:2px;background:repeating-linear-gradient(45deg,#0369a3 0 10px,#9cc9e6 10px 20px);background-size:28px 28px;animation:jbm 1s linear infinite}@keyframes jbm{to{background-position:28px 0}}.job pre{max-height:10em;overflow:auto;margin:6px 0 0;font-size:11px;white-space:pre-wrap}.job pre:empty{display:none}
input.filter{width:100%;max-width:420px;padding:5px;margin:6px 0}
.cellbar{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:4px 0 10px;padding:8px 10px;border:2px solid #0369a3;border-radius:6px;background:#eef6fb}
.cellbar .cur{font-size:15px;font-weight:bold;color:#0369a3;margin-right:10px}.cellbar select{font-size:14px;font-weight:bold;padding:3px 6px}
.cellbar .u{padding:3px 9px;border:1px solid #0369a3;border-radius:12px;color:#0369a3;text-decoration:none;background:#fff;font-size:13px}
.cellbar .u.on{background:#0369a3;color:#fff}.cellbar .lbl{color:#555;margin:0 4px 0 8px}
table.params td input{width:110px;max-width:110px}table.params td select{width:130px}
.grid{display:grid;grid-template-columns:260px 160px 1fr;gap:4px 10px;align-items:center;max-width:1100px}
.grid .lbl{font-family:Liberation Mono,monospace;font-size:12px}.grid input,.grid select{max-width:160px}
.er{overflow:auto;background:#fff;border:1px solid #d6dee3;padding:8px}.er svg{min-width:1600px;height:auto}
.crumbs{font-size:13px;margin:0 0 10px;padding:6px 10px;background:#fff;border:1px solid #d6dee3;border-radius:4px}.crumbs .sep{color:#8a99a4;margin:0 3px}.crumbs a{text-decoration:none}.crumbs a:hover{text-decoration:underline}
.viewer{background:#fff;border:1px solid #d6dee3;min-height:60vh}
""" + tables.CSS + balance_mod.CSS + cards.CSS + helpmod.CSS + parts_page.CSS + assistant_strip.CSS + """
.dtbar{display:flex;gap:8px;align-items:center;margin:6px 0}.dtbar input.filter{margin:0}.dtbar .btn{padding:3px 8px}
th.dth{cursor:pointer;position:sticky;top:0;user-select:none;padding-right:14px}th.dth .dts{color:#a33e03;font-size:11px}
th.dth .dtr{position:absolute;right:0;top:0;width:7px;height:100%;cursor:col-resize}th.dth .dtr:hover{background:#0369a3}
tr.dtf th{background:#f7fbfe;padding:1px 3px;position:sticky;top:26px}tr.dtf input{width:100%;min-width:28px;max-width:none;padding:1px 3px;font-size:11px;box-sizing:border-box}
table td{overflow-wrap:anywhere}
.zoombox{overflow:auto;background:#fff;border:1px solid #d6dee3;height:72vh;cursor:grab;user-select:none;position:relative}.zoombox img{display:block}
.dt-hit{position:absolute;border:2px solid #a33e03;border-radius:3px;pointer-events:none}.dt-hit.dt-cur{background:rgba(163,62,3,.18)}
.dtbar{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:6px 0}.dtbar input[type=search]{width:170px}
header .dwgs{margin-left:10px}header .dwgs a{font-weight:600}
.zoombar{margin:4px 0}.zoombar .btn{padding:2px 10px;min-width:34px}
dl.schema{display:grid;grid-template-columns:max-content 1fr;gap:2px 12px;font-size:13px}dl.schema dt{font-family:Liberation Mono,monospace;font-weight:bold}
"""



JOB_JS = """<script>
(function(){
var bar=document.getElementById('jobbar'); if(!bar) return;
var T=window.P15J||{}, url=document.getElementById('jobbar-url').getAttribute('href'), base=document.title;
var st=bar.querySelector('.jb-state'), tail=bar.querySelector('.jb-tail'), ico=bar.querySelector('.jb-ico'), full=bar.querySelector('.jb-full'),
    det=bar.querySelector('.jb-det'), clr=bar.querySelector('.jb-clear');
function fmt(s,n){return s.replace('{s}',n);}
function lock(on){document.querySelectorAll("form[action*='/run/'] button").forEach(function(b){b.disabled=on; b.title=on?(T.busy||''):b.title;});}
function paint(d){
  var s=Math.round(d.secs), ok=(d.code===0);
  if(d.running){bar.className='banner job run'; ico.textContent='\u23F3'; st.textContent=fmt(T.running,s); document.title='\u23F3 '+d.label+' \u2014 '+base; lock(true);}
  else{bar.className='banner job '+(ok?'ok':'err'); ico.textContent=ok?'\u2714':'\u2718'; st.textContent=fmt(ok?T.done:T.failed,s); document.title=ico.textContent+' '+d.label+' \u2014 '+base; lock(false); if(clr) clr.style.display='';}
  tail.textContent=d.running?d.tail.join('\\n'):'';
  if(!d.running){full.textContent=d.output||T.nooutput; if(det) det.style.display=''; var fx=bar.querySelector('.jb-fixes'); if(fx) fx.innerHTML=d.fixes||'';}
}
function poll(){
  fetch(url,{cache:'no-store',credentials:'same-origin'}).then(function(r){return r.json();}).then(function(d){
    if(d.none) return;
    var was=bar.className.indexOf('run')>=0; paint(d);
    if(d.running){setTimeout(poll,1000);}
    else if(was){var p=document.body.dataset.path; if(p==='/'||p==='/drawings') location.reload();
      else if(p.indexOf('/drawing/')===0){if(window.drawingRefresh) window.drawingRefresh(); else location.reload();}}
  }).catch(function(){setTimeout(poll,3000);});
}
if(bar.className.indexOf('run')>=0){lock(true); poll();}
})();
</script>"""

ZOOM_JS = """<script>
function zoomInit(id){var box=document.getElementById(id),img=box.querySelector('img'),z=1,drag=null;  /* 0.15.81: zoom_id(number) sets it */
 function set(v){z=Math.min(8,Math.max(0.1,v));img.style.width=(img.naturalWidth*z)+'px';img.style.maxWidth='none';img.style.minWidth='0';
  document.getElementById(id+'-z').textContent=Math.round(z*100)+'%';}
 function fit(){set(box.clientWidth/img.naturalWidth);}
 window['zoom_'+id]=function(c){if(typeof c=='number')set(c);else if(c=='+')set(z*1.25);else if(c=='-')set(z/1.25);else if(c=='1')set(1);else fit();};
 box.addEventListener('wheel',function(e){if(!e.ctrlKey)return;e.preventDefault();var r=box.getBoundingClientRect(),
  x=(box.scrollLeft+e.clientX-r.left)/z,y=(box.scrollTop+e.clientY-r.top)/z;set(e.deltaY<0?z*1.15:z/1.15);
  box.scrollLeft=x*z-(e.clientX-r.left);box.scrollTop=y*z-(e.clientY-r.top);},{passive:false});
 box.addEventListener('mousedown',function(e){drag=[e.clientX,e.clientY,box.scrollLeft,box.scrollTop];box.style.cursor='grabbing';e.preventDefault();});
 window.addEventListener('mouseup',function(){drag=null;box.style.cursor='grab';});
 window.addEventListener('mousemove',function(e){if(drag){box.scrollLeft=drag[2]-(e.clientX-drag[0]);box.scrollTop=drag[3]-(e.clientY-drag[1]);}});
 if(img.complete)fit();else img.onload=fit;}
</script>"""


def project_identity(root: Path, row: dict, config: dict) -> dict:
    """0.15.108: which project a page belongs to, for the header and the title of the browser tab — two projects with the same code
    and name (a Save as that kept them) are told apart by their folder, a copy says what it is a fork of.
    {'html': the centre of the header, 'tab': '<name> · <folder>', 'fork': (name, folder, path, key or None) or None}"""
    root = Path(root)
    name = str(row.get("name") or config.get("project", {}).get("name") or root.name)
    code = str(row.get("code") or "")
    folder = root.name
    where_tip = f"{code} · {root.as_posix()}" if code else root.as_posix()
    where = (f"{E(code)} · " if code else "") + E(folder)
    fork = None
    src = (config.get("project") or {}).get("copied_from")
    if isinstance(src, dict) and src.get("path"):
        spath = Path(str(src["path"]))
        sname = str(src.get("name") or "")
        if not sname:                                   # a copy made before 0.15.108: the name from the original, when it is still there
            try:
                sname = str((json.loads((spath / prj.PROJECT_FILE).read_text(encoding="utf-8")).get("project") or {}).get("name") or "")
            except (OSError, ValueError):
                sname = ""
        sname = sname or str(src.get("code") or spath.name)
        key = next((k for k, info in prj.registry().items() if info.get("path") == str(spath)
                    and (spath / prj.PROJECT_FILE).exists()), None)
        fork = (sname, spath.name, spath.as_posix(), key)
    rows = [f"<div class='pname' title='{E(name)}'>" + (f"<b class='pcode'>{E(code)}</b> · " if code else "") + f"{E(name)}</div>",
            f"<div class='pwhere' title='{E(where_tip)}'>{where}</div>"]
    if fork:
        text = _("fork of {name} ({folder})").format(name=fork[0], folder=fork[1])
        tip = _("this project is a copy (save as…) of {name} in {path}").format(name=fork[0], path=fork[2])
        inner = f"<a href='/p/{quote(fork[3])}/' title='{E(tip)}'>{E(text)}</a>" if fork[3] else f"<span title='{E(tip)}'>{E(text)}</span>"
        rows.append(f"<div class='pfork'>{inner}</div>")
    tab = f"{code} · {name} · {folder}" if code else f"{name} · {folder}"      # 0.16.62 (#47): the code first, a fork is told apart at once
    return {"html": f"<span class='ptitle'>{''.join(rows)}</span>", "tab": tab, "fork": fork}


def tab_name(code: str, rel: str | None = None) -> str:
    """0.15.81 (point 66): the name of the browser tab of the dashboard of a project, or of one of its drawings — a second click on the
    same drawing goes to the same tab."""
    base = "openpnid-" + re.sub(r"[^A-Za-z0-9_-]", "_", str(code))
    return base if rel is None else base + "-" + re.sub(r"[^A-Za-z0-9_-]", "_", rel)


_DWG_LINK_RE = re.compile(r"<a (?![^>]*\btarget=)([^>]*?)href=(['\"])/drawing/([^'\"?#]+?\.drawio)\2")
_OTHER_LINK_RE = re.compile(r"<a (?![^>]*\btarget=)([^>]*?)href=(['\"])/(?!drawing/|file/)([^'\"]*)\2")


def drawing_targets(html_: str, code: str, on_drawing: bool) -> str:
    """0.15.81: every link to a drawing opens in the tab of that drawing; on the page of a drawing, the links to the other pages open
    in the tab of the dashboard."""
    out = _DWG_LINK_RE.sub(lambda m: f"<a {m[1]}target='{tab_name(code, m[3])}' href={m[2]}/drawing/{m[3]}{m[2]}", html_)
    if on_drawing:
        out = _OTHER_LINK_RE.sub(lambda m: f"<a {m[1]}target='{tab_name(code)}' href={m[2]}/{m[3]}{m[2]}", out)
    return out


def zoomable(zid: str, src: str, alt: str = "", sheet: str = "") -> str:
    """Image with zoom buttons (+ − 100% fit), Ctrl+wheel zoom on the cursor, drag to pan. 0.15.81: `sheet` names the page for Find."""
    return (f"<p class='zoombar'><button type='button' class='btn sec' onclick=\"zoom_{zid}('-')\">−</button> "
            f"<button type='button' class='btn sec' onclick=\"zoom_{zid}('+')\">+</button> "
            f"<button type='button' class='btn sec' onclick=\"zoom_{zid}('1')\">100%</button> "
            f"<button type='button' class='btn sec' onclick=\"zoom_{zid}('fit')\">{_('fit')}</button> "
            f"<span class='k' id='{zid}-z'></span> <span class='help'>{_('Ctrl + wheel = zoom on the cursor · drag = move')}</span></p>"
            f"<div id='{zid}' class='zoombox'" + (f" data-sheet='{E(sheet)}'" if sheet else "") + f"><img src='{E(src)}' alt='{E(alt)}' draggable='false'></div>"
            f"<script>zoomInit('{zid}')</script>")


def _stickman(x: int, fill: str, stroke: str) -> str:
    return (f"<circle cx='{x}' cy='4' r='2.6' fill='{fill}' stroke='{stroke}' stroke-width='1.2'/>"
            f"<path d='M{x - 4} 17 v-6 a4 4 0 0 1 8 0 v6 z' fill='{fill}' stroke='{stroke}' stroke-width='1.2' stroke-linejoin='round'/>")


ICON_SAME_AS = ("<svg width='22' height='18' viewBox='0 0 22 18' aria-hidden='true'>" + _stickman(6, "#0369a3", "#0369a3") + _stickman(16, "#0369a3", "#0369a3") + "</svg>")
ICON_DUPLICATE = ("<svg width='22' height='18' viewBox='0 0 22 18' aria-hidden='true'>" + _stickman(6, "#333333", "#333333") + _stickman(16, "#ffffff", "#333333") + "</svg>")


class State:
    """What one browser session sees between requests (0.11.8: one per session cookie, not one per server):
    the last action output, the current cell, the unit filters, the one-time message.
    'Changed since the last load' is NOT here: it is a fact of the project, read from the database (App.dirty)."""
    def __init__(self):
        self.last = None          # (label, code, output, seconds)
        self.cell = None          # 0.11.1: current cell of the lists that have a unit / cell column (chosen in the cell bar)
        self.unit = {}            # 0.11.1: (file, section) -> unit filter of that list, kept across edit / save
        self.flash = None         # 0.11.2: one-time message shown on the next page (duplicate)
        self.seen = time.time()   # 0.11.8: last request of this session (idle sessions are dropped)


SESSION_COOKIE = "p15_sid"
SESSION_IDLE = 7 * 24 * 3600      # a session state not touched for a week is forgotten
LEVEL_OF = {"bfd": "BFD", "pfd": "PFD", "bal": "BAL", "ctrl": "CTRL", "team": "TEAM", "piping": "PIPING"}
LOAD_ORDER = ["bfd", "pfd", "bal", "ctrl", "piping", "team"]


def by_role_box(db, orph: list) -> str:
    """0.14.9: join two items, or mount an instrument, without choosing the nozzles (the role decides; more than one way: you choose)."""
    from ..ops import by_role
    implicit = str((db.config.get("project") or {}).get("nozzles") or "named") == "implicit"
    items = db.rows("SELECT t.tag15p, se.name, se.class_code FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                    "WHERE se.status = 'active' ORDER BY t.tag15p")
    outs = sorted({o["tag"] for o in orph if o["kind"] == "nozzle" and o["direction"] in ("out", "bidir")} | {o["tag"] for o in orph if o["kind"] == "inline"})
    ins = sorted({o["tag"] for o in orph if o["kind"] == "nozzle" and o["direction"] in ("in", "bidir")} | {o["tag"] for o in orph if o["kind"] == "inline"})
    names = {r["tag15p"]: r["name"] for r in items}
    mountable = [o["tag"] for o in orph if o["kind"] == "mount" and by_role.mount_roles(o["class"])]

    def opts(tags):
        return "".join(f"<option value='{E(x)}'>{E(x)} {E(names.get(x) or '')}</option>" for x in tags)
    hosts = "".join(f"<option value='{E(r['tag15p'])}'>{E(r['tag15p'])} {E(r['name'] or '')}</option>" for r in items if r["class_code"] not in ("LOOP", "CALC"))
    head = _("By role") + (" " + _("(the nozzles of this project are implicit)") if implicit else "")
    return (f"<details{' open' if implicit else ''}><summary><b>{E(head)}</b></summary><p class='help'>"
            + E(_("Join two items or mount an instrument without choosing the nozzles: the free outlet and inlet, or the nozzle with the role "
                  "the instrument needs, are found by themselves. One candidate: done. More than one: you choose. A nozzle the host does not "
                  "have is added, its data to detail later.")) + "</p>"
            f"<form class='inline' method='post' action='/connections/by-role'><select name='from'>{opts(outs)}</select> → "
            f"<select name='to'>{opts(ins)}</select> <button class='btn'>{E(_('Join'))}</button></form> &nbsp; "
            + (f"<form class='inline' method='post' action='/connections/by-role'><select name='item'>{opts(mountable)}</select> {E(_('on'))} "
               f"<select name='host'>{hosts}</select> <button class='btn'>{E(_('Mount'))}</button></form>" if mountable else "")
            + "</details>")


class App:
    def __init__(self, root):
        self.root = Path(root).resolve()   # 0.12.7: like ProjectDB.root (macOS /var → /private/var, Windows 8.3 short names)
        self._states: dict[str, State] = {}     # 0.11.8: session id (cookie p15_sid) -> State
        self._states_lock = threading.Lock()
        self.project_code = json.loads((self.root / "project.json").read_text(encoding="utf-8")).get("project", {}).get("code", self.root.name)
        self.code = prj.registry_key(self.root, self.project_code)      # 0.11.12: '/p/<key>/' — the code, or code~folder for a second copy
        prj.mark_open(self.root, prj.current_user())   # 0.12.4: 'open on <computer>' for the other computer of a synchronised folder
        from . import project_colour
        project_colour.ensure(self.root)              # 0.16.63 (issue #32): a colour of its own when another project looks the same
        self.notice = self.prepare_db()           # 0.12.5: (message, ok, full output) for the first page, or None

    def prepare_db(self):
        """0.12.5: the database is a local copy on each computer (prj.db_file). The first opening moves an old database out of the
        project folder and records its tags in the model files; on a computer without a database the dashboard builds it: init,
        then Load of every model file in order — unless the files do not record the tags yet (a project of before 0.12.5 whose
        database is on another computer). Returns (message, ok, output) for the first page shown, or None."""
        db = ProjectDB(self.root)
        try:
            old = db.scalar("SELECT value FROM meta WHERE key = 'schema_version'") if db.needs_upgrade() else None
            moved, empty, where, recorded = db.moved_from or db.needs_capture(), db.is_empty(), db.path, db.files_record_identities()
        finally:
            db.con.close()
        out, ok, msg = [], True, []
        if old and not empty:                       # 0.13.0: a database of an older program — upgraded here, nothing to type
            db = ProjectDB(self.root)
            try:
                code, text, _secs = actions.run(db, ["init"], {})
                new = db.scalar("SELECT value FROM meta WHERE key = 'schema_version'")
            finally:
                db.con.close()
            out.append(text)
            ok = code == 0
            if old == new:                          # 0.15.4: an upgrade that had stopped half way (views missing), done again
                msg.append(_("Database repaired ({file}): an upgrade had stopped half way, its views are back").format(file=where))
            else:
                msg.append(_("Database upgraded from schema {old} to {new} ({file}): the model files are not touched — Load them to fill what is new")
                           .format(old=old, new=new, file=where))
            head = _("Safety copy of the project before the upgrade of the database: {folder}").split("{folder}")[0]     # 0.15.127
            kept = re.search("^" + re.escape(head) + "(.+)$", text, re.M)
            if kept:
                msg.append(_("A safety copy of the project as it was is in {folder}").format(folder=kept[1].strip()))
        if moved:
            msg.append(_("The model files now record every tag of the database ({file}, a local copy on this computer): the other computer "
                         "builds the same database from them").format(file=where))
            db = ProjectDB(self.root)
            try:
                for key in ("pfd", "piping"):
                    act_cmd = ["load", str(db.model_path(key).relative_to(self.root).as_posix())]
                    if db.model_path(key).exists():
                        code, text, _secs = actions.run(db, act_cmd, {})
                        out.append(text)
                        ok = ok and code == 0
            finally:
                db.con.close()
        if empty and not moved:
            if not recorded:
                db = ProjectDB(self.root)
                try:
                    actions.run(db, ["init"], {})          # the pages need the schema; nothing is loaded
                finally:
                    db.con.close()
                return (_("This computer has no database for this project yet, and the model files do not record every tag (a project of "
                          "before 0.12.5, or an item whose Load was skipped on the other computer). Open the project first on the computer that "
                          "has its database, with OpenPnID 0.12.5, Load the PFD model there without errors, wait for the synchronisation, then "
                          "open it here again."), False, "")
            db = ProjectDB(self.root)
            try:
                code, text, _secs = actions.run(db, ["init"], {})
                out.append(text)
                ok = code == 0
                if ok:
                    models = Models(db)
                    paths = {k: str(mf.path.relative_to(self.root).as_posix()) for k, mf in models.files.items()}
                    for fk in LOAD_ORDER:
                        act = next((a for a in models.forms["actions"] if a["id"] == f"load_{fk}"), None)
                        if act is None or fk not in models.files or not models.files[fk].path.exists():
                            continue
                        code, text, _secs = actions.run(db, act["cmd"], paths)
                        out.append(f"== {act['label']}\n{text}")
                        ok = ok and code == 0
            finally:
                db.con.close()
            msg.append(_("Database built on this computer from the model files ({file}): init and Load of every model").format(file=where)
                       + ("" if ok else " — " + _("some records were skipped: see the output on the dashboard")))
        if not msg:
            return None
        return "\n".join(msg), ok, "\n\n".join(out)

    @property
    def state(self) -> State:
        """The State of the session of the current request (a request without a session cookie gets a fresh one)."""
        sid = getattr(_req, "sid", "") or "-"
        with self._states_lock:
            st = self._states.get(sid)
            if st is None:
                now = time.time()
                for k in [k for k, s in self._states.items() if now - s.seen > SESSION_IDLE]:
                    del self._states[k]
                st = self._states[sid] = State()
                if self.notice:                       # 0.12.5: the first session sees how the database was prepared
                    st.flash = (self.notice[0], self.notice[1])
                    if self.notice[2]:
                        st.last = (_("Database prepared on this computer"), 0 if self.notice[1] else 2, self.notice[2], 0.0)
                    self.notice = None
            st.seen = time.time()
            return st

    def dirty(self, db: ProjectDB, models: "Models") -> list[str]:
        """Model files changed since their last complete load (hash recorded by the load in meta), in loading order."""
        return [k for k in LOAD_ORDER if k in models.files and db.changed_since_load(LEVEL_OF[k], models.files[k].path)]

    def db(self) -> ProjectDB:
        return ProjectDB(self.root)        # one connection per request (threads)

    # ------------------------------------------------------------ breadcrumbs (0.10.13)
    def crumbs(self, db, models: Models, path: str) -> str:
        """Where you are in the model files: Dashboard > PFD model > Equipment > #1 Feed tank (cell, unit) > item > component."""
        m = re.fullmatch(r"/model/(bfd|pfd|bal|ctrl|team|piping)(?:/(\w+))?(?:/(\d+))?(?:/(\w+))?(?:/(\d+))?(?:/(edit|new|comp/\d+/edit))?(?:/(edit|new))?", path)
        if not m:
            return ""
        fk, sec, pi, csec, ci, tail, tail2 = m.groups()
        mf = models.files[fk]
        parts = [(f"<a href='/'>{E(_('Dashboard'))}</a>", None), (f"<a href='/model/{fk}'>{E(ct('form_title', fk, mf.spec['title']))}</a>", None)]
        if sec and sec in mf.spec["sections"]:
            spec = mf.spec["sections"][sec]
            parts.append((f"<a href='/model/{fk}/{sec}'>{E(ct('form_title', fk + '.' + sec, spec['title']))}</a>", None))
            if pi is not None and int(pi) < len(mf.section(sec)):
                prec = mf.section(sec)[int(pi)]
                if sec == "equipment":
                    u = db.rows("SELECT c.code AS cc, c.name AS cn, u.code AS uc, u.name AS un FROM unit u JOIN cell c ON c.id = u.cell_id WHERE u.code = ?", (str(prec.get("unit", "")),))
                    if u:
                        parts.insert(2, (f"{E(_('Cell {code}').format(code=u[0]['cc']))} <span class='k'>{E(u[0]['cn'] or '')}</span>", None))
                        parts.insert(3, (f"{E(_('Unit {code}').format(code=u[0]['cc'] + u[0]['uc']))} <span class='k'>{E(u[0]['un'] or '')}</span>", None))
                    label = f"#{prec.get('id') if prec.get('id') is not None else '—'} {E(prec.get('name', ''))}"
                    if prec.get("typical"):
                        label += f" <span class='k'>{E(str(prec['typical']))} n={E(str(prec.get('n', '?')))}</span>"
                else:
                    label = E(str(prec.get("code") or prec.get("name") or pi))
                if csec and csec in mf.spec["sections"]:
                    parts.append((f"<a href='/model/{fk}/{sec}/{pi}/{csec}'>{label}</a>", None))
                    if ci is not None:
                        kids = mf.children(sec, int(pi))
                        if int(ci) < len(kids):
                            it = kids[int(ci)]
                            tag = self._tags_of(db, models, csec, prec, it)
                            nm = E(str(it.get("name") or it.get("role") or ci))
                            cls = f" <span class='k'>[{E(str(it.get('class', '')))}]</span>" if it.get("class") else ""
                            parts.append((f"<a href='/model/{fk}/{sec}/{pi}/{csec}/{ci}/edit'>" + (f"<span class='tag'>{E(tag)}</span> " if tag else "") + f"{nm}{cls}</a>", None))
                            if tail and tail.startswith("comp/"):
                                comps = it.get("components", [])
                                k = int(tail.split("/")[1])
                                parts.append((E(f"{comps[k].get('name', '?')} {comps[k].get('role', '')}".strip()) if k < len(comps) else "", None))
                            elif tail == "edit":
                                parts.append((E(_("edit")), None))
                    elif tail2 == "new" or tail == "new":
                        parts.append((E(_("new")), None))
                elif tail == "edit":
                    parts.append((label, None))
                    parts.append((E(_("edit")), None))
            elif pi is not None and tail == "edit":
                pass
            if pi is None and tail in ("new", "edit") or (pi is None and tail2 in ("new", "edit")):
                pass
        return "<nav class='crumbs'>" + " <span class='sep'>›</span> ".join(p for p, _x in parts if p) + "</nav>"

    # ------------------------------------------------------------ layout
    FORM_RE = re.compile(r"""(<form\b[^>]*method=['"]post['"][^>]*action=['"](?:/model/(\w+)|(/balance))[^'"]*['"][^>]*>)""")

    def page(self, title: str, body: str, db: ProjectDB, user: str | None = None) -> str:
        user = getattr(_req, "user", "") if user is None else user
        p = db.rows("SELECT * FROM project")[0]
        from .. import connect_ai                               # 0.16.60 (LISTA 86): the server of an AI (--follow) works on this project
        connect_ai.set_current(self.root, p["code"] or "", p["name"] or "")
        ver = db.scalar("SELECT value FROM meta WHERE key = 'schema_version'")
        nav = " ".join(f'<a href="{h}">{t}</a>' for h, t in
                       [("/", _("Dashboard")), ("/tree", _("Tree")), ("/views", _("Views")), ("/lists", _("Lists")), ("/model/bfd", _("BFD model")),
                        ("/model/pfd", _("PFD model")), ("/balance", _("Balance")), ("/model/ctrl", _("Control model")),
                        ("/model/piping", _("Piping")), ("/connections", _("Connections")), ("/sheets", _("Sheets")), ("/model/team", _("Team")), ("/blueprints", _("Blueprints")), ("/parts", _("Parts")), ("/schema", _("DB schema")), ("/help", _("Help")),
                        (f"/report?from={quote(getattr(_req, 'path', '/') or '/')}", _("Report a problem"))])
        from . import updates_page                              # 0.15.127 (point 83): the question at every start, a new version
        banner = updates_page.banner(f"/p/{self.code}{getattr(_req, 'path', '/')}")
        if self.state.flash:                                    # 0.11.2; 0.11.6: (text, ok) — red when a Load stopped or skipped records
            msg, ok = self.state.flash if isinstance(self.state.flash, tuple) else (self.state.flash, True)
            style = "background:#eaf6e6;border-color:#18a303" if ok else "background:#fdecea;border-color:#a33e03"
            fixes = "" if ok else self._last_fixes(db, None, msg)   # 0.15.51: the Fix… of a Load started from a model page
            banner += f"<div class='banner' style='{style};white-space:pre-line'>{E(msg)}</div>{fixes}"
            self.state.flash = None
        banner += self.jobbar()                                 # 0.13.10: a command running in the background, or just finished
        from ..ops import requests as ai_rq                     # 0.14.0: what an AI asked and waits for a person
        waiting = ai_rq.pending(self.root)
        if waiting and getattr(_req, "path", "") != "/requests":
            banner += ("<div class='banner' style='background:#fff6e0;border-color:#a33e03'>"
                       + E(_("{n} request(s) of an AI are waiting for your approval.").format(n=len(waiting)))
                       + f" <a class='btn' href='/requests'>{E(_('Requests'))}</a></div>")
        banner += self.waiting_elsewhere()                     # 0.16.62 (#47): another project open on this server has some
        disk = version_on_disk()                                # 0.13.17: the program was updated, this process is still the old one
        if disk and disk != RUNNING_VERSION:
            banner += ("<div class='banner' style='background:#fdecea;border-color:#c0392b'><b>"
                       + E(_("OpenPnID was updated to {new}, but this dashboard is still running {old}.").format(new=disk, old=RUNNING_VERSION)) + "</b> "
                       + E(_("Stop it and start it again: until then the pages are the old ones (the commands it runs — Load, Generate — are already the new ones).")) + "</div>")
        other = prj.open_elsewhere(self.root)                   # 0.12.4: the folder is synchronised and open on another computer
        if other:
            here = E(getattr(_req, "path", "/"))
            banner += ("<div class='banner' style='background:#fdecea;border-color:#a33e03'>"
                       + E(_("This project is open on the computer {host} too ({user}, since {since}). The model files travel with the project "
                             "folder: close the dashboard there and wait for the synchronisation before you change anything here, or the changes "
                             "made on the two computers will collide.").format(host=other.get("host", "?"), user=other.get("user") or "?",
                                                                               since=str(other.get("since", "?")).replace("T", " ")[:16]))
                       + f" <form class='inline' method='post' action='/open-marker'><input type='hidden' name='back' value='{here}'>"
                       + f"<button class='btn sec' title='{E(_('when the dashboard there was not closed properly'))}'>{E(_('It is closed there'))}</button></form></div>")
        models = Models(db)
        dirty = self.dirty(db, models)                          # 0.11.8: from the database, the same for every session
        if dirty:                                               # 0.11.6: Load from any page, back to the same page
            here = E(getattr(_req, "path", "/"))
            btns = " ".join(f"<form class='inline' method='post' action='/run/load_{k}'><input type='hidden' name='back' value='{here}'>"
                            f"<button class='btn'>{E(_('Load {model}').format(model=k.upper() if k in ('bfd', 'pfd') else k))}</button></form>"
                            for k in dirty)
            banner += (f'<div class="banner"><b class="pcode">{E(p["code"] or self.code)}</b> · ' + _("Changed since the last load: <b>{models}</b> — Load in this order: BFD, PFD, balance, control, piping.").format(models=", ".join(dirty))
                       + f" {btns}</div>")
        # every model form carries the fingerprint of its file: a save is refused when the file changed meanwhile (0.10)
        fps = {k: mf.fingerprint() for k, mf in models.files.items()}

        def inject(m):
            fk = m[2] or "bal"
            return m[1] + f"<input type='hidden' name='_version' value='{fps.get(fk, '')}'>"
        body = self.FORM_RE.sub(inject, body)
        users = "".join(f"<option value='{E(u['code'])}' {'selected' if u['code'] == user else ''}>{E(u['initials'] or u['code'])} — {E(u['name'])}</option>"
                        for u in db.rows("SELECT code, name, initials FROM project_user WHERE active = 1 ORDER BY sort, code"))
        if user and not any(u["code"] == user for u in db.rows("SELECT code FROM project_user")):
            users += f"<option value='{E(user)}' selected>{E(user)}</option>"
        who = (f"<form class='inline' method='post' action='/user' title='{E(_('current user: written in the _meta of the saved model files and in the audit log'))}'>"
               f"<select name='user' onchange='this.form.submit()' style='width:auto;font-size:12px;padding:1px'>{users}</select>"
               f"<input type='text' name='other' placeholder='{E(_('other…'))}' style='width:70px;font-size:12px;padding:1px'></form>")
        if Handler.auth:                                  # 0.12.0: the logged user, not switchable; read-only marked
            from . import auth as au
            ro = "" if au.can_write(db, user) else f" <b title='{E(_('no R or A role in the RASCI of this project: pages only, no changes'))}'>{_('read-only')}</b>"
            who = (f"<span>{E(user)}{ro}</span> <form class='inline' method='post' action='/logout'>"
                   f"<button class='btn sec' style='padding:1px 6px;font-size:12px'>{_('log out')}</button></form>")
        try:
            body = self.crumbs(db, models, getattr(_req, "path", "")) + body
        except (KeyError, IndexError, ValueError):        # a path that does not match the files: no breadcrumb rather than an error page
            pass
        on_drawing = getattr(_req, "path", "").startswith("/drawing/")
        dwgs = drawing_targets(self.drawing_shortcuts(db, p["code"]), p["code"], False)
        body = drawing_targets(body, p["code"], on_drawing)
        nav = drawing_targets(nav, p["code"], on_drawing)
        name_js = ("" if on_drawing else f"<script>try{{window.name={json.dumps(tab_name(p['code']))};}}catch(e){{}}</script>")   # 0.15.81
        nav += f" <a href='#' class='as-link' data-as-link='1' title='{E(_('the assistant strip: what an AI does on this project'))}'>{_('AI')}</a>"
        from . import plugin_pages                              # 0.15.129: a link per active plugin with pages or exports
        nav += plugin_pages.nav_links()
        from . import file_menu                                 # 0.15.131 (IDEA 75): the menu File
        ident = project_identity(self.root, dict(p), db.config)          # 0.15.108: which project this is — name, code, folder, fork of
        center = drawing_targets(ident["html"], p["code"], on_drawing)
        from . import project_colour                            # 0.16.63 (issue #32): the colour of the project
        colour = project_colour.of_config(db.config)
        return (f"<!doctype html><html><head><meta charset='utf-8'><title>{E(ident['tab'])} — {E(title)} — OpenPnID</title>{project_colour.favicon(colour)}"
                f"<style>{CSS}</style>{project_colour.style(colour)}{self.dt_texts()}<script src='/static/tables.js'></script><script src='/static/chooser.js'></script><script src='/static/suggest.js'></script><script src='/static/dirty.js'></script><style>{chooser.CSS}</style>{tables.JS}{balance_mod.JS}{ZOOM_JS}</head><body data-path='{E(getattr(_req, 'path', '/'))}'>{name_js}<header class='p15h'><span class='menu'>{file_menu.menu(self.code)} {nav}{dwgs}</span>{center}"
                f"<span class='proj'><a class='helpq' href='{helpmod.help_url(getattr(_req, 'path', '/'))}' title='{E(_('help for this page'))}'>?</a> "
                f"<a href='/projects' title='{E(_('projects'))}'>&#9776;</a> "
                f"<a href='/save-as' title='{E(_('a copy of this project in a new folder'))}'>{_('save as…')}</a> · "
                f"{_('schema {version}').format(version=E(ver or ''))} · {who}</span></header>"
                f"<main>{banner}<h1>{E(title)}</h1>{body}</main>{assistant_strip.strip(self.root)}</body></html>")

    def waiting_elsewhere(self) -> str:
        """0.16.62 (#47): one line for each other project open on this dashboard server with proposals or requests of an AI waiting — the
        user who accepted the proposals of one project believed that those of the other were done too."""
        from ..ops import requests as ai_rq
        out = []
        for code, app in sorted((getattr(Handler, "apps", None) or {}).items()):
            if app is self or Path(app.root) == Path(self.root):
                continue
            try:
                n = len(ai_rq.pending(app.root))
            except Exception:          # noqa: BLE001 — a project that does not read is not counted
                n = 0
            if n:
                out.append("<div class='banner' style='background:#fff6e0;border-color:#a33e03'>"
                           + E(_("{n} proposal(s) or request(s) of an AI are waiting in another project: {code} ({folder})").format(
                               n=n, code=code, folder=Path(app.root).name))
                           + f" <a class='btn sec' href='/p/{quote(code)}/requests'>{E(_('Requests of {code}').format(code=code))}</a></div>")
        return "".join(out)

    def drawing_shortcuts(self, db: ProjectDB, code: str) -> str:
        """0.15.81 (point 66): BFD · PFD · P&ID in the header of every page — the first drawing of each kind the project has, each in its
        own tab of the browser."""
        try:
            items = Drawings(db).list()
        except Exception:          # noqa: BLE001 — no shortcuts rather than a page that does not open
            return ""
        out = []
        for kind, lbl in (("BFD", "BFD"), ("PFD", "PFD"), ("PID", "P&amp;ID")):
            d = next((x for x in items if x["kind"] == kind), None)
            if d:
                out.append(f"<a href='/drawing/{E(d['rel'])}' title='{E(_('{name} in its own tab').format(name=d['name']))}'>{lbl}</a>")
        return f"<span class='dwgs'>{' · '.join(out)}</span>" if out else ""

    def drawing_mismatch(self, db: ProjectDB) -> dict:
        """0.13.13: tiles of the drawings whose file does not show what the database has (whatever the dates say): the P&ID by
        the objects it shows (PIDRenderer.gaps), BFD and PFD by the comparison the update itself makes (DrawioSync). Kept until a
        drawing or the database changes. {tile key: message}"""
        out = {}
        paths = db.config.get("paths", {})
        stamp = []
        files = {}
        for key in ("bfd", "pfd", "pid"):
            folder = self.root / paths[key] if paths.get(key) else None
            files[key] = sorted(folder.glob("*.drawio")) if folder and folder.is_dir() else []
            stamp += [(f.name, f.stat().st_mtime) for f in files[key]]
        try:
            stamp.append(Path(db.path).stat().st_mtime)
        except OSError:
            pass
        if getattr(self, "_mismatch", (None, None))[0] == stamp:
            return self._mismatch[1]
        try:
            from ..pid.pid_drawio import PIDRenderer
            for f in files["pid"]:
                gone, missing = PIDRenderer(db).gaps(f)
                if gone or missing:
                    out["pid"] = _("the drawing does not match the database ({gone} object(s) no longer exist, {missing} not drawn): regenerate").format(gone=len(gone), missing=len(missing))
            from ..sync import DrawioSync
            for key in ("bfd", "pfd"):
                for f in files[key]:
                    if db.rows("SELECT 1 FROM diagram WHERE code = ?", (f.stem,)) and not DrawioSync(db, f.stem, f).compare().clean:
                        out[key] = _("the drawing does not match the database: regenerate")
        except Exception:      # noqa: BLE001 — a tile without this note rather than a dashboard that does not open
            pass
        self._mismatch = (stamp, out)
        return out

    def job_json(self) -> dict:
        """0.13.10: the state of the background job, polled by the bar of every page (GET /job)."""
        job = actions.current(self.root)
        if job is None:
            return {"none": True, "running": False}
        d = {"running": job.running, "label": job.label, "secs": round(job.secs, 1), "code": job.code, "tail": job.tail(6)}
        if not job.running:
            d["output"] = job.output()
            d["fixes"] = self._job_fixes(job)                 # 0.15.47 (point 50)
        return d

    def _job_fixes(self, job) -> str:
        """0.15.47: under the output of a finished Load or Check, the Fix… of the messages that have a remedy."""
        if job.running or not job.output():
            return ""
        try:
            from . import fixes_page as fxp
            db = self.db()
            try:
                return fxp.for_output(fxp.find(db, Models(db).files), job.output())
            finally:
                db.con.close()
        except Exception:          # noqa: BLE001 — never in the way of the bar
            return ""

    def _last_fixes(self, db, models, text: str) -> str:
        """0.15.51: the Fix… of the messages of the box 'Last action' too (a Load started from a tile writes there, not in the bar
        on top: 0.15.47 showed them only in the bar and in Status, and on the pilot nobody saw them)."""
        if not text:
            return ""
        try:
            from . import fixes_page as fxp
            html = fxp.for_output(fxp.find(db, (models or Models(db)).files), text)
        except Exception:          # noqa: BLE001 — never in the way of the dashboard
            return ""
        return f"<div class='jb-fixes'>{html}</div>" if html else ""

    def jobbar(self) -> str:
        """0.13.10: the bar on top of every page for the command running in the background (label, seconds, the last lines of its
        output, a moving stripe), then the verdict and the whole output until it is dismissed. A page that is open while it ends
        updates by itself (script JOB_JS); the dashboard and the Drawings page reload to show what was produced."""
        job = actions.current(self.root)
        if job is None:
            return ""
        st = "run" if job.running else ("ok" if job.code == 0 else "err")
        s = str(round(job.secs))
        texts = {"running": _("in progress — {s} s"), "done": _("finished in {s} s"), "failed": _("ended with an error after {s} s — see the output"),
                 "nooutput": _("(no output)"), "busy": _("a command is running: wait for it to finish")}
        state = texts["running" if st == "run" else ("done" if st == "ok" else "failed")].replace("{s}", s)
        ico = {"run": "\u23f3", "ok": "\u2714", "err": "\u2718"}[st]
        show = "" if not job.running else "display:none"
        return (f"<div id='jobbar' class='banner job {st}'><a id='jobbar-url' href='/job' hidden></a>"
                f"<div class='jb-row'><span class='jb-ico'>{ico}</span><b>{E(job.label)}</b><span class='jb-state'>{E(state)}</span>"
                f"<form class='inline jb-clear' method='post' action='/job/clear' style='{show}'>"
                f"<button class='btn sec' title='{E(_('dismiss'))}'>&times;</button></form></div><div class='jb-stripe'></div>"
                f"<pre class='jb-tail'>{E(chr(10).join(job.tail(6))) if job.running else ''}</pre>"
                f"<details class='jb-det' style='{show}'><summary>{E(_('Output'))}</summary>"
                f"<pre class='jb-full'>{E(job.output() or texts['nooutput']) if not job.running else ''}</pre></details>"
                f"<div class='jb-fixes'>{self._job_fixes(job)}</div></div>"
                f"<script>window.P15J = {json.dumps(texts, ensure_ascii=False)};</script>{JOB_JS}")

    @staticmethod
    def table(tid: str, cols, rows, links=None, keep_filters: bool = True) -> str:
        """rows: iterables of values; links: optional list of extra html cells per row. keep_filters False (0.15.10): the browser
        remembers widths and sort of the table but not its filters (the candidates of Connect / Mount: same page, other start)."""
        th = "".join(f"<th>{E(str(c))}</th>" for c in cols) + ("<th></th>" if links else "")
        trs = []
        for i, r in enumerate(rows):
            tds = "".join(f"<td>{'' if v is None else (v if isinstance(v, Raw) else E(str(v)))}</td>" for v in r)
            if links:
                tds += f"<td class='acts'>{links[i]}</td>"
            trs.append(f"<tr>{tds}</tr>")
        return (f"<input class='filter' placeholder='{E(_('filter…'))}' data-dt='{tid}'> "
                f"<div class='wrap'><table id='{tid}' class='stick1'{'' if keep_filters else ' data-nofilter=1'}><thead><tr>{th}</tr></thead><tbody>{''.join(trs)}</tbody></table></div>")

    @staticmethod
    def dt_texts() -> str:
        """Texts of static/tables.js (resizable, sortable, filterable tables), translated."""
        texts = {"filter": _("filter…"), "reset": _("reset"), "csv": _("CSV"),
                 "reset_help": _("clear filters, sort and column widths of this table"),
                 "csv_help": _("download the visible rows (filtered, sorted) as CSV"),
                 "filter_help": _("text = contains · !text = excludes · =text · >5 <=5 · 10..20 · click a header to sort, Shift+click for a second column, drag its edge to resize, double-click to reset the width")}
        dirty = {"save": _("Save"), "discard": _("Discard"), "unsaved": _("Unsaved changes"), "fields": _("{n} field(s)"),
                 "leave": _("Unsaved changes: leave without saving?")}          # 0.15.88 (point 29): static/dirty.js
        return (f"<script>window.P15T = {json.dumps(texts, ensure_ascii=False)};window.P15D = {json.dumps(dirty, ensure_ascii=False)};</script>")

    # ------------------------------------------------------------- pages
    def dashboard(self, db: ProjectDB) -> str:
        models = Models(db)
        out = ""
        if self.state.last:
            label, code, text, secs = self.state.last
            cls = "ok" if code == 0 else "err"
            verdict = _("OK") if code == 0 else (_("PARTIAL — records skipped") if code == 2 and "SKIPPED" in (text or "") else
                                                       _("NOTHING TO DRAW") if code == NOTHING_DRAWN else _("FAILED"))
            out = (f"<h2>{_('Last action: {label}').format(label=E(label))} <span class='{cls}'>{verdict}</span> "
                   f"<span class='k'>{_('{seconds:.1f} s').format(seconds=secs)}</span> "
                   f"<form class='inline' method='post' action='/last/clear'><button class='btn sec' style='padding:1px 8px' title='{E(_('clear this output'))}'>&times; {E(_('clear'))}</button></form></h2>"
                   f"<pre class='out'>{E(text) or _('(no output)')}</pre>{self._last_fixes(db, models, text)}")
        wf = ("<ol><li>" + _("Edit the model files (BFD / PFD / Balance / Control / Team pages) → <b>Load</b> (BFD, PFD, balance, control, team) → <b>Check</b>") + "</li>"
              "<li>" + _("Record the balance in the <b>Balance</b> page (stream values, compositions, utility consumptions per case) → <b>Load balance</b>") + "</li>"
              "<li>" + _("Interlocks in the <b>Control model</b> page (bubble notation: AND of terms, OR in parentheses, NOT) → <b>Load control model</b> → <b>Interlocks</b> (cause & effect ODS + drawing)") + "</li>"
              "<li>" + _("<b>Stream list</b>, <b>Utilities</b>, <b>Update PFD/BFD drawing</b> (layout kept; see them in <b>Drawings</b>), <b>Export</b>, <b>Gantt</b>; typicals to and from the library in <b>Blueprints</b>") + "</li></ol>")
        produce = "".join(
            f"<form class='inline' method='post' action='/run/{a['id']}'><button class='btn{'' if a['id'] == 'check' else ' sec'}' "
            f"title='{E(ct('form_help', 'action.' + a['id'], a.get('help', '')))}'>{E(ct('form_title', 'action.' + a['id'], a['label']))}</button></form> "
            for a in models.forms["actions"] if a["id"] == "check")
        from .settings_tab import tabs
        from .virgil_tab import next_box
        mismatch = self.drawing_mismatch(db)
        nxt = next_box(db, self.root, {k: mf.path for k, mf in models.files.items()}, cards.output_states(db, models.files, mismatch))
        from .. import workflow as wfl
        outside = wfl.out_of_goal(self.root, db.config)                # 0.14.7: tiles outside the goal of the project, faded
        return (tabs("project") + nxt + f"<h2>{_('1 · The chain of model files (click a tile to edit it)')}</h2>{cards.tiles(db, self.dirty(db, models), models.files, out_of_goal=outside)}"
                f"<h2>{_('2 · What the toolchain produces (a red dot: regenerate — Generate loads the changed models first)')}</h2>{cards.results(db, models.files, mismatch, out_of_goal=outside)}"
                f"<p>{produce} {Handler.update_all_button()} <a class='btn sec' href='/blueprints'>{E(_('Blueprints'))}</a> <a class='btn sec' href='/import'>{E(_('Import items'))}</a> <a class='btn sec' href='/connect-ai'>{E(_('Connect your AI'))}</a></p>{out}"
                f"<h2>{_('3 · State of the project (click a number to see the table)')}</h2>{cards.kpis(db)}"
                f"{self.history(db)}"
                f"<details><summary><b>{_('How it works')}</b></summary>{wf}</details>")

    def requests_page(self) -> str:
        """0.14.0: what an AI asked through the operations and a person approves or rejects (ops/requests.py)."""
        import json as _json
        from ..ops import requests as ai_rq
        allr = ai_rq.all_requests(self.root)                  # 0.16.36 (point 90): those waiting first, the oldest on top; then the rest, newest first
        waiting = [r for r in allr if r.get("status") == "pending"]
        rest = list(reversed([r for r in allr if r.get("status") != "pending"]))
        rows = waiting + rest
        out = "<p class='help'>" + E(_("An AI that works on this project through the operations (openpnid mcp, openpnid do) cannot remove anything by "
                                      "itself: what it asks to delete or undo waits here. Approve carries it out, in the AI's name and yours; "
                                      "Reject closes it. Nothing changes until you choose.")) + "</p>"
        out = (f"<p class='rq-project'>" + _("Project <b>{code}</b> · {folder} — what you approve here changes this project only.")   # 0.16.62 (#47)
               .format(code=E(self.code), folder=E(Path(self.root).name)) + "</p>") + out
        if not rows:
            return out + "<p>" + E(_("No requests.")) + "</p>"
        from ..ops import assistant as asst
        from .assistant_strip import batch_bar, select_box
        dismiss = (f"<button class='btn sec' title='{E(_('it is closed as rejected: nothing is changed'))}'>{E(_('Dismiss'))}</button>")
        out += batch_bar("rq-batch", "/requests/batch", len(waiting) + sum(1 for r in rest if r.get("status") == "failed"))   # 0.16.36 (point 90bis)
        for k, r in enumerate(rows):
            if k == len(waiting) and rest:
                out += f"<h2>{E(_('Failed and closed'))}</h2>"
            head = _("Request {n} — {actor}, {when}: {op}").format(n=r["id"], actor=r.get("actor", "?"), when=str(r.get("asked", "")).replace("T", " "), op=r["op"])
            v = asst.view(self.root, r) if r.get("status") == "pending" else {}
            grey = r.get("status") == "failed" or bool(v.get("error"))       # 0.15.99: it cannot be carried out (any more)
            out += (f"<div class='req-failed' style='color:#6b7780' data-failed='1'>" if grey else "<div>")
            box = select_box(int(r["id"]), "rq-batch") if r.get("status") in ("pending", "failed") else ""
            out += f"<h3>{box}{E(head)}</h3><p><code>{E(_json.dumps(r.get('params', {}), ensure_ascii=False))}</code></p>"
            if v.get("changed"):
                out += "<p class='k'>" + E(_("The project changed since it was asked: these are the changes it makes now.")) + "</p>"
            out += "<ul>" + "".join(f"<li>{E(line)}</li>" for line in (v.get("summary") or r.get("summary", []))) + "</ul>"
            if grey:
                if r.get("status") == "failed":
                    why = _("Could not be carried out: {error}. The project changed after it was proposed.").format(error=(r.get("error") or {}).get("message") or "?")
                else:
                    why = _("It can no longer be carried out: {error}. The project changed after it was proposed.").format(error=v["error"])
                out += (f"<p style='color:#a33e03'>{E(why)}</p>"
                        f"<form class='inline' method='post' action='/requests/{int(r['id'])}/reject'>{dismiss}</form>")
            elif r.get("status") == "pending":
                seen = f"<input type='hidden' name='seen' value='{E(v.get('stamp') or '')}'>" if v.get("changed") else ""
                out += (f"<form class='inline' method='post' action='/requests/{int(r['id'])}/approve'>{seen}<button class='btn del'>{E(_('Approve and carry out'))}</button></form> "
                        f"<form class='inline' method='post' action='/requests/{int(r['id'])}/reject'><button class='btn sec'>{E(_('Reject'))}</button></form> "
                        f"<a class='btn sec' href='/requests/{int(r['id'])}/before-after' title='{E(_('the P&ID before and after, drawn on a copy of the project (it takes some seconds; the project does not change)'))}'>{E(_('Before / after'))}</a>")     # 0.17.2 (issue #42)
            else:
                closed = _("{status} by {user}, {when}").format(status=r.get("status"), user=r.get("closed_by") or "?", when=str(r.get("closed", "")).replace("T", " "))
                if r.get("note"):
                    closed += " — " + r["note"]
                out += f"<p class='k'>{E(closed)}</p>"
                for rp in r.get("replayed") or []:              # 0.17.2 (issue #45): where it was proposed too
                    out += "<p class='k'>" + E(_("also proposed in {project} (request {n}, {when})").format(project=rp.get("project"), n=rp.get("request"),
                                                                                                         when=str(rp.get("when", "")).replace("T", " "))) + "</p>"
                if r.get("status") == "done":
                    lab = _("Offer it to the other projects again") if r.get("only_here") else _("Only for this project")
                    out += ((f"<p class='k'>{E(_('only for this project: not offered to the projects made from it'))}</p>" if r.get("only_here") else "")
                            + f"<form class='inline' method='post' action='/requests/{int(r['id'])}/only-here'><input type='hidden' name='on' value='{'0' if r.get('only_here') else '1'}'>"
                            f"<button class='btn sec' style='padding:1px 8px'>{E(lab)}</button></form>")
            out += "</div>"
        return out

    def before_after_page(self, n: int) -> str:
        """0.17.2 (issue #42): the pages of the P&ID that a waiting proposal changes, before and after, drawn on a copy."""
        from ..ops import requests as ai_rq
        from ..ops.before_after import make
        r = next((x for x in ai_rq.all_requests(self.root) if int(x.get("id", 0)) == n and x.get("status") == "pending"), None)
        back = f"<p><a href='/requests'>&larr; {E(_('Requests'))}</a></p>"
        if r is None:
            return back + "<p>" + E(_("There is no request {n} waiting.").format(n=n)) + "</p>"
        res = make(self.root, r)
        head = back + f"<h2>{E(_('Request {n}: {op}').format(n=n, op=r['op']))}</h2><ul>" + "".join(f"<li>{E(x)}</li>" for x in r.get("summary", [])) + "</ul>"
        if res.get("error"):
            return head + f"<div class='banner'>{E(_('Before / after could not be made: {why}. The request can be approved as always.').format(why=res['error']))}</div>"
        if not res["pages"]:
            return head + "<p>" + E(_("Nothing changes on the sheets of the P&ID.")) + "</p>"
        out = [head, "<p class='help'>" + E(_("Drawn on a copy of the project: Generate, the request carried out, Generate again. Green: new; red dashed: removed; grey dashed: the old place of what moved.")) + "</p>"]
        for p in res["pages"]:
            what = "; ".join(x for x in (_("new: {list}").format(list=", ".join(p["new"])) if p["new"] else "",
                                         _("removed: {list}").format(list=", ".join(p["removed"])) if p["removed"] else "",
                                         _("moved: {list}").format(list=", ".join(p["moved"])) if p["moved"] else "") if x)
            imgs = "".join(f"<div style='display:inline-block;vertical-align:top;margin:4px'><div class='k'>{E(lab)}</div>"
                           f"<img src='/sheet-image/{E(Path(src).name)}' style='max-width:46vw;border:1px solid #ccc'></div>"
                           for lab, src in ((_("before"), p["before"]), (_("after"), p["after"])) if src)
            out.append(f"<h3>{E(p['sheet'])}</h3><p class='k'>{E(what)}</p>{imgs}")
        out.append(f"<form class='inline' method='post' action='/requests/{n}/approve'><button class='btn del'>{E(_('Approve and carry out'))}</button></form> "
                   f"<form class='inline' method='post' action='/requests/{n}/reject'><button class='btn sec'>{E(_('Reject'))}</button></form>")
        return "".join(out)

    def history(self, db: ProjectDB) -> str:
        """0.11.8: snapshots of the project folder (git): take one, see the last ones and what changed since."""
        from .. import snapshot as snap
        rows = snap.log(db.root, 8)
        changed = snap.changed(db.root) if rows else []
        form = (f"<form class='inline' method='post' action='/snapshot'><input type='text' name='message' placeholder='{E(_('what changed (optional)'))}' "
                f"style='width:260px'> <button class='btn sec'>{E(_('Take a snapshot'))}</button></form>")
        auto = snap.auto_enabled(db.config)                      # 0.11.9; 0.14.3: switched in the tab Settings
        form += (f" <a class='btn sec' href='/settings' title='{E(_('a snapshot before every Load, when something changed'))}'>"
                 f"{E(_('Automatic before every Load: ON') if auto else _('Automatic before every Load: off'))}</a>")
        if not rows:
            body = f"<p class='k'>{E(_('No snapshots yet: the first one starts the history, a git repository kept on this computer outside the project folder (the .bak files are ignored).'))}</p><p>{form}</p>"
        else:
            since = (_("{n} file(s) changed since the last snapshot: {files}").format(n=len(changed), files=", ".join(changed[:8]) + (" …" if len(changed) > 8 else ""))
                     if changed else _("nothing changed since the last snapshot"))
            trs = "".join(f"<tr><td><code>{E(r['hash'])}</code></td><td>{E(r['when'])}</td><td>{E(r['author'])}</td><td>{E(r['message'])}</td></tr>" for r in rows)
            body = (f"<p>{form} <span class='k'>{E(since)}</span></p>"
                    f"<table class='nodt'><thead><tr><th>{E(_('snapshot'))}</th><th>{E(_('when'))}</th><th>{E(_('who'))}</th><th>{E(_('message'))}</th></tr></thead><tbody>{trs}</tbody></table>"
                    f"<p class='k'>{E(_('To compare or go back: openpnid snapshot --log, --diff, --restore HASH FILE (then Load), or git in the project folder.'))}</p>")
        return f"<h2>{_('4 · History (snapshots of the project files)')}</h2>{body}"

    def tree(self, db: ProjectDB) -> str:
        rows = db.rows("SELECT * FROM v_tree ORDER BY path")
        # nested dict: cell -> unit -> equipment -> item -> components
        tree = {}
        for r in rows:
            c = tree.setdefault(r["cell"], {"name": r["cell_name"], "units": {}})
            if r["depth"] < 2:
                continue
            u = c["units"].setdefault(r["unit"], {"name": r["unit_name"], "eq": {}})
            if r["depth"] < 3:
                continue
            e = u["eq"].setdefault(r["equipment_id"], {"name": r["equipment"], "items": {}})
            if r["depth"] < 4:
                continue
            it = e["items"].setdefault(r["tag15p"], {"name": r["item"], "cls": r["class_code"], "comp": []})
            if r["depth"] == 5:
                it["comp"].append((r["component"], r["component_kind"]))
        extras = {}
        for label, q in ((_("{n} setpoints"), "SELECT tag15p, COUNT(*) AS n FROM v_setpoint GROUP BY tag15p"),
                         (_("{n} alarms"), "SELECT tag15p, COUNT(*) AS n FROM v_alarm GROUP BY tag15p"),
                         (_("{n} thresholds"), "SELECT tag15p, COUNT(*) AS n FROM v_threshold GROUP BY tag15p"),
                         (_("loop"), "SELECT controller AS tag15p, COUNT(DISTINCT loop_id) AS n FROM v_loop GROUP BY controller")):
            for r in db.rows(q):
                extras.setdefault(r["tag15p"], []).append(label.format(n=r["n"]))
        beh = {r["tag15p"]: r["behaviour"] for r in db.rows("SELECT tag15p, behaviour FROM v_behaviour")}
        out = ["<ul class='tree'>"]
        for cc, c in tree.items():
            out.append(f"<li><details open><summary><b>{_('Cell {code}').format(code=E(cc))}</b> {E(c['name'])}</summary><ul>")
            for uc, u in c["units"].items():
                out.append(f"<li><details open><summary><b>{_('Unit {code}').format(code=E(cc) + E(uc))}</b> {E(u['name'])}</summary><ul>")
                for eid, e in u["eq"].items():
                    out.append(f"<li><details open><summary><a class='eql' data-eq='{eid}' href='#eq={eid}'><b>#{eid}</b> {E(e['name'])}</a> <span class='k'>{_('{n} items').format(n=len(e['items']))}</span></summary><ul>")
                    for tag, it in e["items"].items():
                        extra = f" <span class='k'>{E(beh.get(tag, ''))}</span>" + (f" <span class='k'>· {', '.join(extras[tag])}</span>" if tag in extras else "")
                        comps = "".join(f"<li><span class='k'>{E(n)} ({E(ct('label', 'kind.' + k, k))})</span></li>" for n, k in it["comp"])
                        tcls = cards.tag_kind(it["cls"], beh.get(tag, ""))
                        out.append(f"<li><a class='tagl{tcls}' data-tag='{E(tag)}' href='#tag={E(tag)}'>{E(tag)}</a> {E(it['name'])} <span class='k'>[{E(it['cls'])}]</span>{extra}"
                                   + (f"<ul>{comps}</ul>" if comps else "") + "</li>")
                    out.append("</ul></details></li>")
                out.append("</ul></details></li>")
            out.append("</ul></details></li>")
        out.append("</ul>")
        note = _("From the database view <code>v_tree</code> ({n} rows); behaviour and control data from <code>v_behaviour</code>, "
                 "<code>v_setpoint</code>, <code>v_alarm</code>, <code>v_threshold</code>, <code>v_loop</code>. Edits: PFD / Control model.").format(n=len(rows))
        return (f"<p class='k'>{note} <a class='btn sec' href='/tree.csv'>{E(_('Download CSV'))}</a> <a class='btn sec' href='/scope'>{E(_('New or existing…'))}</a> "
                f"<span class='help'>{E(_('one row per node of the tree, with behaviour and control data'))}</span></p>"
                f"<div class='twocol'><div>{''.join(out)}</div><div class='tpanel' id='tpanel'><p class='none'>{E(_('Click a tag or an equipment: its card opens here.'))}</p></div></div>{cards.JS}")

    def tree_csv(self, db: ProjectDB) -> bytes:
        """The tree as CSV (';' separated, UTF-8 BOM): one row per node of v_tree + behaviour and control counts."""
        import csv
        import io
        beh = {r["tag15p"]: r for r in db.rows("SELECT * FROM v_behaviour")}
        counts = {}
        for label, q in (("setpoints", "SELECT tag15p, COUNT(*) AS n FROM v_setpoint GROUP BY tag15p"),
                         ("alarms", "SELECT tag15p, COUNT(*) AS n FROM v_alarm GROUP BY tag15p"),
                         ("thresholds", "SELECT tag15p, COUNT(*) AS n FROM v_threshold GROUP BY tag15p"),
                         ("loops", "SELECT controller AS tag15p, COUNT(DISTINCT loop_id) AS n FROM v_loop GROUP BY controller")):
            for r in db.rows(q):
                counts.setdefault(r["tag15p"], {})[label] = r["n"]
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";", quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
        w.writerow(["depth", "kind", "cell", "cell_name", "unit", "unit_name", "equipment_id", "equipment", "typical", "tag", "item", "class",
                    "role", "behaviour", "component", "component_kind", "setpoints", "alarms", "thresholds", "loops", "path"])
        for r in db.rows("SELECT * FROM v_tree ORDER BY path"):
            b = beh.get(r["tag15p"]) if r["tag15p"] else None
            c = counts.get(r["tag15p"], {}) if r["tag15p"] else {}
            typical = r["role"] if r["depth"] == 3 else ""     # the equipment row carries the typical code in the role column of v_tree
            w.writerow([r["depth"], r["leaf_kind"], r["cell"], r["cell_name"], r["unit"] or "", r["unit_name"] or "", r["equipment_id"] or "",
                        r["equipment"] or "", typical, r["tag15p"] or "", r["item"] or "", r["class_code"] or "",
                        r["role"] if r["depth"] >= 4 else "", b["behaviour"] if b else "", r["component"] or "", r["component_kind"] or "",
                        c.get("setpoints", ""), c.get("alarms", ""), c.get("thresholds", ""), c.get("loops", ""), r["path"]])
        return ("\ufeff" + buf.getvalue()).encode("utf-8")

    def connect_ai_page(self, db: ProjectDB) -> str:
        """0.16.60 (LISTA 86): Connect your AI — the entry for Claude Desktop (the other servers stay, a copy of the file first), the
        command for Claude Code, the text for the others; when an AI last called."""
        from .. import connect_ai as ca
        try:
            p = ca.plan()
            err = ""
        except ValueError as e:
            p, err = None, str(e.args[0])
        entry = json.dumps({"mcpServers": {ca.SERVER_NAME: ca.server_entry()}}, indent=2, ensure_ascii=False)
        last = ca.last_ai_call(self.root)
        out = [f"<p>{E(_('Your AI works on the project through the OpenPnID server: its changes wait for your Accept in the strip at the bottom (when the switch is on), a session takes them back in one go, and it can never delete without you. The server follows the project open in this dashboard: open a project, then talk to your AI.'))}</p>",
               f"<h2>{E(_('Claude Desktop'))}</h2>"]
        if err:
            out.append(f"<p class='warn'>{E(err)}</p>")
        else:
            state = (_("OpenPnID is already there, as it should be.") if p["same"] else
                     _("OpenPnID is there with another entry: it will be replaced.") if p["before"] else
                     _("OpenPnID is not there yet.") if p["exists"] else _("The file is not there yet (Claude Desktop not installed, or never opened): it will be created."))
            kept = (" " + _("The other servers stay: {names}.").format(names=", ".join(p["others"]))) if p["others"] else ""
            out.append(f"<p>{E(_('File: {file}').format(file=p['path']))}<br>{E(state + kept)}</p>"
                       f"<pre style='max-width:760px;white-space:pre-wrap'>{E(entry)}</pre>")
            if not p["same"]:
                out.append(f"<form method='post' action='/connect-ai/write'><button class='btn'>{E(_('Write it in Claude Desktop'))}</button> "
                           f"<span class='k'>{E(_('a copy of the file as it is now is kept beside it (.bak-date)'))}</span></form>")
            out.append(f"<p class='k'>{E(_('Then quit Claude Desktop completely and start it again: OpenPnID appears among its tools.'))}</p>")
        out.append(self._other_ais(ca))
        works = (_("Last call of an AI on this project: {when}").format(when=last) if last
                 else _("No AI has called the server on this project on this computer yet. Ask your AI: 'status of the project'."))
        out.append(f"<h2>{E(_('Does it work?'))}</h2><p>{E(works)}</p>")
        return "".join(out)

    @staticmethod
    def _other_ais(ca) -> str:
        """0.17.4 (point 98, first part): one box per assistant with a program on this computer — the text to copy, with the full path of
        the program here; OpenPnID never writes into their files. Each says whether it was tried or only read in the vendor's guide."""
        status = {"tested": _("tested"), "documented": _("from the vendor's documentation, not tested yet")}
        pre = "<pre style='max-width:760px;white-space:pre-wrap;user-select:all'>{}</pre>"
        out = [f"<h2>{E(_('Claude Code, Copilot, ChatGPT, Grok, DeepSeek'))}</h2>",
               f"<p>{E(_('These programs run on your computer and start the OpenPnID server themselves. Copy the text into the place said (OpenPnID does not write in their files), then start the program again. The chats in a browser (chatgpt.com, grok.com, Microsoft 365 Copilot) reach only servers on the internet: not this one. Give your assistant also the guide: openpnid ai-guide.'))}</p>"]
        for c in ca.clients():
            t = ca.client_text(c)
            box = [f"<details class='card' style='max-width:800px;margin:6px 0'><summary><b>{E(c['name'])}</b> <span class='k'>· {E(status.get(c['status'], c['status']))} · "
                   f"{E(_('checked {date}').format(date=c['checked']))}</span></summary>",
                   f"<p>{E(_('Where: {where}').format(where=c['where']))}</p>"]
            if t["text"]:
                box.append(pre.format(E(t["text"])))
            else:
                box.append(f"<p class='warn'>{E(_('On Windows this command cannot pass the folder of the program (PYTHONPATH): install OpenPnID with pip, or set PYTHONPATH in the environment of the program, then use: {cmd}').format(cmd='openpnid mcp --follow'))}</p>")
            if t["cli"] and t["kind"] != "cli":
                box.append(f"<p class='k'>{E(_('Or in a terminal:'))}</p>" + pre.format(E(t["cli"])))
            if c.get("note"):
                box.append(f"<p class='k'>{E(c['note'])}</p>")
            box.append(f"<p class='k'><a href='{E(c['guide'])}' target='_blank' rel='noopener'>{E(_('guide of the vendor'))}</a></p></details>")
            out.append("".join(box))
        out.append(f"<p class='k'>{E(_('Another assistant that speaks MCP over standard input and output: the entry of Claude Desktop above, in its own file of servers. With The AI proposes, I accept on, the changes of every assistant wait for your Accept, whichever it is.'))}</p>")
        return "".join(out)

    def report_page(self, db: ProjectDB, frm: str = "", obj: str = "") -> str:
        """0.16.59 (LISTA 92): Report a problem — what happens, what was expected, and what the program adds, visible before sending."""
        from .. import issue_report as ir
        last = self.state.last[0] if self.state.last else ""
        ctx = ir.context(self.root, frm, obj, last)
        names = {"version": _("version"), "python": "Python", "system": _("system"), "page": _("page"), "object": _("object"),
                 "last_command": _("last command"), "last_check": _("last Check")}
        data = "".join(f"<tr><td>{E(names[k])}</td><td>{E(str(v))}</td></tr>" for k, v in ctx.items() if v)
        areas = "".join(f"<option>{E(a)}</option>" for a in ir.AREAS)
        return (f"<p>{E(_('Something does not work as it should — a wrong result, a refusal, a message that does not say what to do? Write it here: it becomes a row of ISSUES.md of this project. Then you choose whether to send it to the developers.'))}</p>"
                f"<form method='post' action='/report'><input type='hidden' name='from' value='{E(frm)}'><input type='hidden' name='obj' value='{E(obj)}'>"
                f"<p><b>{E(_('What happens'))}</b><br><textarea name='text' rows='4' style='width:100%;max-width:720px' required></textarea></p>"
                f"<p><b>{E(_('What you expected'))}</b><br><textarea name='expected' rows='2' style='width:100%;max-width:720px'></textarea></p>"
                f"<p><b>{E(_('Area'))}</b> <select name='area'>{areas}</select></p>"
                f"<p><b>{E(_('Added by the program'))}</b></p><table>{data}</table>"
                f"<p class='k'>{E(_('Nothing is sent now. GitHub gets no project code, project name or tag unless you tick it on the next page.'))}</p>"
                f"<p><button class='btn'>{E(_('Write it in ISSUES.md'))}</button></p></form>")

    def scope_page(self, db: ProjectDB, show: str = "") -> str:
        """0.16.57 (issue #31): new or existing — every equipment, tagged item and line with its scope, a box each, a filter (all / new /
        existing) and the buttons Mark existing / Mark new (operation scope_set, with the rights of the person)."""
        try:
            rows = db.rows("SELECT * FROM v_scope ORDER BY kind = 'line', unit_full, kind DESC, ref")
        except Exception:                          # noqa: BLE001 — a database of before 0.16.55: the next start upgrades it
            return f"<p>{E(_('Restart the dashboard: the database is upgraded at the start.'))}</p>"
        if show in ("new", "existing"):
            rows = [r for r in rows if r["scope"] == show]
        kinds = {"equipment": _("equipment"), "item": _("item"), "line": _("line")}
        froms = {"own": _("written on it"), "equipment": _("from its equipment or instance"), "default": _("default")}
        typ = {r["id"] for r in db.rows("SELECT id FROM equipment WHERE typical_code IS NOT NULL")}
        trs = []
        for r in rows:
            target = r["ref"] if r["kind"] != "line" else f"line:{int(r['ref'])}"
            fixed = (r["kind"] == "item" and r["equipment_id"] in typ) or (r["kind"] == "line" and r["scope_from"] == "equipment")
            box = "" if fixed else f"<input type='checkbox' name='sel' value='{E(target)}'>"
            trs.append(f"<tr class='{'k' if r['scope'] == 'new' else 'warn'}'><td>{box}</td><td>{E(kinds.get(r['kind'], r['kind']))}</td><td><b>{E(r['ref'])}</b></td>"
                       f"<td>{E(r['name'] or '')}</td><td>{E(r['unit_full'] or '')}</td><td><b>{E(r['scope'])}</b></td><td class='k'>{E(froms.get(r['scope_from'], ''))}</td></tr>")
        sel = "".join(f"<option value='{v}'{' selected' if show == v else ''}>{E(t)}</option>" for v, t in (("", _("all")), ("new", _("new")), ("existing", _("existing"))))
        intro = _("Existing = already on site: it stays in the model, the P&ID (in grey), the I/O list and the interlocks, and leaves the purchasing lists. "
                  "An item takes the scope of its equipment unless it has its own; an object or a line of an instance follows its instance (no box: mark the instance).")
        return (f"<p>{E(intro)}</p><form method='get' action='/scope' class='dtbar'><label>{E(_('show'))} <select name='show' onchange='this.form.submit()'>{sel}</select></label></form>"      # i18n: skip (markup; the texts are translated)
                f"<form method='post' action='/scope/set'><p><label><input type='checkbox' onclick=\"document.querySelectorAll('input[name=sel]').forEach(b=>b.checked=this.checked)\"> {E(_('Select all'))}</label> "
                f"<button class='btn' name='scope' value='existing'>{E(_('Mark existing'))}</button> <button class='btn sec' name='scope' value='new'>{E(_('Mark new'))}</button></p>"
                f"<input class='filter' placeholder='{E(_('filter…'))}' data-dt='scope'><div class='wrap'><table id='scope' class='stick1'><thead><tr><th></th><th>{E(_('kind'))}</th>"
                f"<th>{E(_('tag / line / equipment'))}</th><th>{E(_('name'))}</th><th>{E(_('unit'))}</th><th>{E(_('scope'))}</th><th>{E(_('from'))}</th></tr></thead>"
                f"<tbody>{''.join(trs)}</tbody></table></div></form>")

    def views(self, db: ProjectDB) -> str:
        from ..ods_export import VIEW_DOC
        items = "".join(f"<tr><td><a href='/view/{E(v)}'>{E(v)}</a></td><td>{E(ct('view', v, VIEW_DOC.get(v, '')))}</td>"
                        f"<td>{db.scalar(f'SELECT COUNT(*) FROM {v}')}</td></tr>" for v in db.view_names())
        return f"<table><thead><tr><th>{_('View')}</th><th>{_('Content')}</th><th>{_('Rows')}</th></tr></thead><tbody>{items}</tbody></table>"

    def view(self, db: ProjectDB, name: str) -> str:
        cols, rows = db.view_rows(name)
        return self.table("v", cols, rows)

    # ------------------------------------------------------- model editor
    def model_overview(self, db, models: Models, fk: str) -> str:
        mf = models.files[fk]
        out = [f"<p class='k'>{E(str(mf.path.relative_to(db.root).as_posix()))} · <a href='/model/{fk}/raw'>{_('raw JSON')}</a></p>"]
        if fk == "pfd":
            eqs = mf.data.get("equipment", [])
            opts = "".join(f"<option value='{i}'>{_('#{id} {name} ({n} items)').format(id=e.get('id', '?'), name=E(e.get('name', '')), n=len(e.get('sub', [])))}</option>"
                           for i, e in enumerate(eqs))
            out.append(f"<h2>{_('Tagged items (sub-equipment)')}</h2><form method='get' action='/goto-sub'>"
                       f"<select name='eq' style='max-width:420px'>{opts}</select> <button class='btn'>{_('Open')}</button></form>")
        if fk == "bal":
            out.append("<p>" + _("Stream values, compositions and utility consumptions per case:") + f" <a class='btn' href='/balance'>{_('Balance page')}</a></p>")
        if fk == "piping":
            out.append(self._piping_settings(db, models))
        if fk == "ctrl":                                  # 0.17.2 (issue #44): what an AI proposed, confirmed from one table
            from ..ops.confirm import proposed as proposed_rows
            n_ = len(proposed_rows(db, mf.data))
            out.append("<p>" + E(_("{n} value(s) proposed by an AI wait to be confirmed:").format(n=n_) if n_ else _("Nothing proposed by an AI waits to be confirmed:"))
                       + f" <a class='btn{'' if n_ else ' sec'}' href='/confirm-values'>{E(_('Values to confirm'))}</a></p>")
        for sec, spec in mf.spec["sections"].items():
            if spec.get("parent"):
                continue
            n = len(mf.data.get(sec, []))
            out.append(f"<h2><a href='/model/{fk}/{sec}'>{E(ct('form_title', fk + '.' + sec, spec['title']))}</a> <span class='k'>{n}</span></h2>")
        if fk == "pfd":                                   # 0.15.42 (point 33): the trash is the last part of the page
            out.append(self._deleted_section(models))
        return "".join(out)

    def _fitting_box(self, models: Models, sec: str, eq: dict, rec: dict) -> str:
        """0.13.16: a tee, a reducer or a cap has no data of its own — what it takes from its line, read-only, in its form."""
        db = models.db
        if rec.get("class") not in set(db.catalog.get("functional_classes", [])):
            return ""
        from .. import piping
        head = f"<div class='card'><b>{E(_('From the line'))}</b> "
        if sec != "sub":
            return head + f"<span class='help'>{E(_('each instance takes pipe class, DN, insulation and design conditions from its own line: see the item of an instance'))}</span></div>"
        tag = self.rec_tag(db, eq, rec)
        sid = db.scalar("SELECT sub_equipment_id FROM v_tag WHERE tag15p = ? AND status = 'active'", (tag,)) if tag else None
        d = piping.fitting_data(db, sid) if sid else None
        if d is None:
            return head + f"<span class='help'>{E(_('after the first Load: a fitting takes its data from the line it is on'))}</span></div>"
        names = {"service": _("service"), "fluid": _("fluid"), "pipe_class": _("pipe class"), "dn": _("DN"), "insulation": _("insulation"),
                 "insulation_thickness": _("insulation thickness (mm)"), "tracing": _("tracing"), "design_pressure": _("design pressure (bar g)"),
                 "design_temperature": _("design temperature (°C)"), "rating": _("rating"), "connection": _("connection"), "facing": _("facing")}
        rows = [(names.get(k, k), v) for k, v in d["values"].items()]
        if d.get("dn_branch"):
            rows.append((_("DN of the branch"), d["dn_branch"]))
        if d.get("dn_out"):
            rows.append((_("DN downstream"), d["dn_out"]))
        on = ", ".join(f"{n} {r}: {num}".replace("  ", " ") for n, r, num in d["lines"])
        body = "".join(f"<tr><td class='k'>{E(str(k))}</td><td>{E(str(v))}</td></tr>" for k, v in rows)
        note = d["note"] + ((" — " + _("lines") + ": " + on) if on else "") + " · " + _("read-only: change the line and the fitting follows")
        table = f"<table class='nodt' style='margin-top:6px'>{body}</table>" if body else ""
        return f"{head}<span class='help'>{E(note)}</span>{table}</div>"

    @staticmethod
    def _orphans_of(models: Models, db):
        from ..ops.removal import Orphans, live_tags
        f = models.files
        return Orphans(f["pfd"].data, f["piping"].data, f["ctrl"].data, f["bal"].data, live_tags(db))

    def _orphans_page(self, db) -> str:
        """0.15.19: what the model files still name although it is gone, with what Clean orphans does to each — confirmation first."""
        found = self._orphans_of(Models(db), db).find()
        if not found:
            return (f"<p>{E(_('Nothing to clean: the model files name nothing that is gone.'))}</p>"
                    f"<p><a class='btn sec' href='/status'>{E(_('back'))}</a></p>")
        rows = "".join(f"<tr><td>{E(f.where)}</td><td>{E(f.action)}</td></tr>" for f in found)
        return (f"<p>{E(_('The model files still name {n} thing(s) that are gone (deleted with an older program, or a file changed by hand). Clean orphans takes them out:').format(n=len(found)))}</p>"
                f"<div class='wrap'><table><thead><tr><th>{E(_('Where'))}</th><th>{E(_('Why'))}</th></tr></thead><tbody>{rows}</tbody></table></div>"
                f"<p class='help'>{E(_('Everything taken out goes into the trash as one entry (PFD model › Deleted objects): Restore puts it back. The PFD, balance, control and piping models are saved and loaded at once.'))}</p>"
                f"<form class='inline' method='post' action='/orphans'><input type='hidden' name='confirm' value='1'>"
                f"<button class='btn del'>{E(_('Clean orphans'))}</button></form> <a class='btn sec' href='/status'>{E(_('Cancel'))}</a>")

    def _deleted_section(self, models: Models) -> str:
        """0.13.13: what was deleted from the dashboard and can be put back (Trash, in the PFD model file), newest first."""
        tr = Trash(models.files["pfd"].data, models.files["piping"].data, models.files["ctrl"].data)
        rows = []
        for i, e in reversed(list(enumerate(tr.entries()))):
            rec, undo = e.get("record") or {}, e.get("undo") or {}
            back = [_("{n} line end(s)").format(n=len(undo.get("ends", []))) if undo.get("ends") else "",
                    _("{n} control row(s)").format(n=sum(len(v) for v in (undo.get("rows") or {}).values())) if undo.get("rows") else "",
                    _("consumptions of {n} equipment").format(n=len(undo.get("consumptions") or {})) if undo.get("consumptions") else "",
                    _("{n} stream(s) with their values").format(n=len(undo.get("streams_gone") or [])) if undo.get("streams_gone") else "",
                    _("values of {n} stream(s)").format(n=len(undo.get("values") or {})) if undo.get("values") else "",
                    _("{n} line(s)").format(n=len(undo.get("lines_gone") or [])) if undo.get("lines_gone") else "",
                    _("plant states") if undo.get("states") or undo.get("state_lists") else "",
                    _("{n} connection(s)").format(n=len(undo.get("connections", []))) if undo.get("connections") else "",
                    ", ".join(sorted({u["key"] for u in undo.get("fields", [])}))]
            rows.append(f"<tr><td class='tag'>{E(e.get('what', ''))}</td><td>{E(str(rec.get('class') or ''))}</td><td>{E(str(rec.get('name') or ''))}</td>"
                        f"<td class='k'>{E(str(e.get('date', '')))} {E(str(e.get('by', '')))}</td><td class='k'>{E(', '.join(b for b in back if b))}</td>"
                        f"<td style='white-space:nowrap'><form class='inline' method='post' action='/model/pfd/deleted/{i}/restore'><button class='btn sec'>{E(_('Restore'))}</button></form> "
                        f"<form class='inline' method='post' action='/model/pfd/deleted/{i}/purge'><input type='hidden' name='what' value='{E(e.get('what', ''))}'>"
                        f"<button class='rowx' title='{E(_('delete for good: it leaves the trash and can no longer be restored (a page says what is lost first)'))}'>&times;</button></form></td></tr>")
        if not rows:
            return ""
        return (f"<h2 id='deleted'>{_('Deleted objects')} <span class='k'>{len(rows)}</span></h2>"
                f"<p class='help'>{E(_('Deleted from the dashboard (the last 50). Restore puts the object back with its data and its tag, and what was taken away with it where it still fits: the ends of the lines that are still open, its control rows and plant states, its consumptions and the streams that went with it (with their balance values), the drives and mountings that pointed at it. In-line places and taps are attached again by hand.'))}</p>"
                f"<table class='nodt'><thead><tr><th>{_('object')}</th><th>{_('class')}</th><th>{_('name')}</th><th>{_('deleted')}</th><th>{_('comes back with it')}</th><th></th></tr></thead>"
                f"<tbody>{''.join(rows)}</tbody></table>")

    def _object_form(self, db, ref: str) -> str:
        """0.15.70 (point 62): the form of what a correction names — a tag, CODE.role (an object of a typical), typical:CODE,
        equipment:<id>, line:<index of the piping model>; the PFD page when it is not found."""
        ref = (ref or "").strip()
        pfd = Models(db).files["pfd"].data
        kind, _sep, val = ref.partition(":")
        if kind == "line":
            val = val.split("=", 1)[0]
            if val.isdigit():
                return "/model/piping/lines/%d/edit" % int(val)  # i18n: skip (an address)
            return "/model/piping"  # i18n: skip (an address)
        if kind == "equipment":
            for i, e in enumerate(pfd.get("equipment", []) or []):
                if str(e.get("id")) == val:
                    return "/model/pfd/equipment/%d/edit" % i  # i18n: skip (an address)
            return "/model/pfd"  # i18n: skip (an address)
        if kind == "typical":
            for i, t in enumerate(pfd.get("typicals", []) or []):
                if t.get("code") == val:
                    return "/model/pfd/typicals/%d/edit" % i  # i18n: skip (an address)
            return "/model/pfd"  # i18n: skip (an address)
        if "." in ref and not ref.startswith("/"):
            code, _dot, role = ref.partition(".")
            for i, t in enumerate(pfd.get("typicals", []) or []):
                if t.get("code") == code:
                    for j, sub in enumerate(t.get("sub", []) or []):
                        if sub.get("role") == role:
                            return "/model/pfd/typicals/%d/tsub/%d/edit" % (i, j)  # i18n: skip (an address)
                    return "/model/pfd/typicals/%d/edit" % i  # i18n: skip (an address)
        for i, e in enumerate(pfd.get("equipment", []) or []):          # a plain item by tag or by name (an object not yet loaded)
            for j, sub in enumerate(e.get("sub", []) or []):
                if ref and ref in (sub.get("tag"), sub.get("name")):
                    return "/model/pfd/equipment/%d/sub/%d/edit" % (i, j)  # i18n: skip (an address)
        return self._tag_form(db, ref)

    def _tag_form(self, db, tag: str) -> str:
        """0.14.4: the address of the form of a tagged item (the master of an object of an instance), else the PFD page."""
        r = db.rows("SELECT se.role, se.equipment_id, e.typical_code FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id "
                    "JOIN equipment e ON e.id = se.equipment_id WHERE t.tag15p = ?", (tag,))
        if not r:
            return "/model/pfd"
        pfd = Models(db).files["pfd"].data
        if r[0]["typical_code"]:
            for ti, t in enumerate(pfd.get("typicals", [])):
                if t.get("code") == r[0]["typical_code"]:
                    for ci, sub in enumerate(t.get("sub", []) or []):
                        if sub.get("role") == r[0]["role"]:
                            url = "/model/pfd/typicals/%d/tsub/%d/edit" % (ti, ci)
                            return url
        for pi, e in enumerate(pfd.get("equipment", [])):
            if str(e.get("id")) == str(r[0]["equipment_id"]):
                for ci, sub in enumerate(e.get("sub", []) or []):
                    if sub.get("tag") == tag:
                        url = "/model/pfd/equipment/%d/sub/%d/edit" % (pi, ci)
                        return url
                url = "/model/pfd/equipment/%d/sub" % pi
                return url
        return "/model/pfd"

    def _piping_settings(self, db, models: Models) -> str:
        """0.11: master case, speaking-name template and P&ID label of the piping model (changed in the tab Settings since 0.14.3);
        import of library pipe classes."""
        from .. import piping
        mf = models.files["piping"]
        d = mf.data
        have = {c.get("code") for c in d.get("pipe_classes", [])}
        lib = [c for c in piping.library(db.config) if c["code"] not in have]
        opts = "".join(f"<option value='{E(c['code'])}'>{E(c['code'])} — {E(c.get('description', ''))} [{E(c['origin'])}]</option>" for c in lib)
        n_lines = len(d.get("lines", []))
        copy_note = E(_("the copy is the project's: later changes of the library do not touch it"))
        labels_now = {"number": _("number"), "name": _("speaking name")}.get(d.get("line_label") or "number", "")
        summary = _("master case {case} · line name {name} · P&ID label {label}").format(case=d.get("master_case") or "—", name=d.get("line_name") or piping.DEFAULT_NAME, label=labels_now)
        return (f"<h2>{_('Settings')}</h2><p>{E(summary)} <a class='btn sec' href='/settings'>{E(_('Change in Settings'))}</a></p>"
                f"<h2>{_('Pipe classes from the library')}</h2>"
                + (f"<form method='post' action='/model/piping/import-classes'><select name='codes' multiple size='{min(6, max(2, len(lib)))}' style='max-width:620px'>{opts}</select>"
                   f" <button class='btn'>{_('Copy into the project')}</button> <span class='help'>{copy_note}</span></form>"
                   if lib else f"<p class='k'>{E(_('every library class is already in the project'))}</p>")
                + f"<p class='k'>{E(_('{n} lines; the numbers and the suggested values are written by Load').format(n=n_lines))} · <a href='/view/v_line_list'>{_('line list')}</a> · <a href='/view/v_line_missing'>{_('missing data')}</a> · <a href='/view/v_nozzle_unconnected'>{_('unconnected nozzles')}</a> · <a href='/view/v_network'>{_('networks')}</a></p>")

    def _cell_bar(self, models: Models, fk: str, sec: str, recs: list, query: dict):
        """0.11.1: lists with a unit (PFD equipment) or a cell (BFD units) column get a bar on top: the current cell (select,
        remembered by the server) and, for unit lists, one button per unit of the cell with its count. Returns (html, keep, unit)."""
        names = [f["name"] for f in models.files[fk].spec["sections"][sec]["fields"]]
        if "unit" not in names and "cell" not in names:
            return "", (lambda rec: True), None
        bfd = models.files["bfd"].data
        cells = bfd.get("cells", [])
        if not cells:
            return "", (lambda rec: True), None
        codes = [str(c.get("code")) for c in cells]
        want = query.get("cell", [None])[0]
        if want in codes or want == "*":
            self.state.cell = want
        if self.state.cell not in codes and self.state.cell != "*":
            self.state.cell = codes[0]
        cur = self.state.cell
        units = [u for u in bfd.get("units", []) if cur == "*" or str(u.get("cell")) == cur]
        unit_codes = {f"{u.get('cell')}{u.get('code')}" for u in units}                  # 0.11.3: cell + unit
        if "unit" in query:                                     # '?unit=*' = all units
            self.state.unit[(fk, sec)] = query["unit"][0]
        if want is not None and want != cur:
            self.state.unit.pop((fk, sec), None)
        unit = self.state.unit.get((fk, sec))
        if unit not in unit_codes:
            unit = None
        base = f"/model/{fk}/{sec}"
        opts = "".join(f"<option value='{E(c)}' {'selected' if c == cur else ''}>{E(_('Cell {code} — {name}').format(code=c, name=next(x.get('name', '') for x in cells if str(x.get('code')) == c)))}</option>" for c in codes)
        if len(codes) > 1:
            opts += f"<option value='*' {'selected' if cur == '*' else ''}>{E(_('all cells'))}</option>"
        label = (_("all cells") if cur == "*" else _("Cell {code} — {name}").format(code=cur, name=next(x.get("name", "") for x in cells if str(x.get("code")) == cur)))
        out = [f"<div class='cellbar'><span class='cur'>{E(label)}</span>"
               f"<form method='get' action='{base}' class='inline'><select name='cell' onchange='this.form.submit()' title='{E(_('change cell'))}'>{opts}</select></form>"]
        if "unit" in names:
            count = {}
            for r in recs:
                full = self._unit_full(models, r.get("unit"))
                count[full] = count.get(full, 0) + 1
            out.append(f"<span class='lbl'>{E(_('units:'))}</span><a class='u {'on' if unit is None else ''}' href='{base}?unit=*'>{E(_('all'))} ({sum(count.get(c, 0) for c in unit_codes)})</a>")
            for u in sorted(units, key=lambda u: f"{u.get('cell')}{u.get('code')}"):
                c = f"{u.get('cell')}{u.get('code')}"
                out.append(f"<a class='u {'on' if unit == c else ''}' href='{base}?unit={quote(c)}'>{E(c)} {E(u.get('name', ''))} ({count.get(c, 0)})</a>")
            keep = ((lambda rec: self._unit_full(models, rec.get("unit")) == unit) if unit
                    else (lambda rec: self._unit_full(models, rec.get("unit")) in unit_codes))
        else:
            keep = lambda rec: cur == "*" or str(rec.get("cell")) == cur
        out.append("</div>")
        return "".join(out), keep, unit

    @staticmethod
    def _unit_full(models: Models, ref) -> str:
        """Unit of an equipment as cell + unit ('30010'); an old '010' is completed when one cell only has it (0.11.3)."""
        ref = str(ref or "")
        units = models.files["bfd"].data.get("units", [])
        if any(f"{u.get('cell')}{u.get('code')}" == ref for u in units):
            return ref
        hit = [f"{u.get('cell')}{u.get('code')}" for u in units if str(u.get("code")) == ref]
        return hit[0] if len(hit) == 1 else ref

    def section_list(self, db, models: Models, fk: str, sec: str, parent: int | None = None, query: dict | None = None) -> str:
        mf = models.files[fk]
        spec = mf.spec["sections"][sec]
        keep, new_q = (lambda rec: True), ""
        if parent is None:
            recs = mf.section(sec)
            base = f"/model/{fk}/{sec}"
            head, keep, unit = self._cell_bar(models, fk, sec, recs, query or {})
            if unit:
                new_q = f"?unit={quote(unit)}"
            elif "cell" in [f["name"] for f in spec["fields"]] and self.state.cell not in (None, "*"):
                new_q = f"?cell={quote(self.state.cell)}"
        else:
            prec = mf.section(spec["parent"])[parent]
            recs = mf.children(spec["parent"], parent)
            base = f"/model/{fk}/{spec['parent']}/{parent}/{sec}"
            ptitle = ct("form_title", fk + "." + spec["parent"], mf.spec["sections"][spec["parent"]]["title"])
            parent_lbl = _("parent: <b>#{id} {name}</b>").format(id=prec.get("id"), name=E(prec.get("name", prec.get("code", ""))))
            head = f"<p><a href='/model/{fk}/{spec['parent']}'>&larr; {E(ptitle)}</a> · {parent_lbl}</p>"
            if sec == "sub" and prec.get("typical"):
                ti = next((i for i, t in enumerate(mf.data.get("typicals", [])) if t.get("code") == prec["typical"]), None)
                link = (f"<a class='btn' href='/model/{fk}/typicals/{ti}/tsub'>{_('edit the typical {code}').format(code=E(prec['typical']))}</a>" if ti is not None
                        else _("typical {code} not found in the file").format(code=E(prec["typical"])))
                return head + ("<p class='warn'>" + _("This equipment is instance n = {n} of typical <b>{code}</b>: "
                               "its tagged items come from the master and cannot be edited here.").format(n=E(str(prec.get("n", "?"))), code=E(prec["typical"]))
                               + f" {link}</p>")
        fields = [f for f in spec["fields"] if f["type"] not in ("lines", "attrs_table", "components_table", "line_values", "ports_table")]
        rows, links = [], []
        tag_col = sec in ("sub", "tsub")
        from ..ops.read import issues_of, stored_issues                # 0.15.49 (point 38): what the last Check found, per item
        check = stored_issues(db) if tag_col else None
        for i, rec in enumerate(recs):
            if not keep(rec):                                   # 0.11.1: other cell / unit (the index i stays the file's)
                continue
            cells = ([self._tags_of(db, models, sec, prec if parent is not None else {}, rec)] if tag_col else []) + \
                    [models.label(f, fk, rec.get(f["name"])) if f["type"] == "choice" else
                     (_("yes") if rec.get(f["name"], f.get("default", False)) else "") if f["type"] == "bool" else rec.get(f["name"], "") for f in fields]
            # 0.11.9: the tag (or, without a tag yet, the first field) is the link to the form — no edit button
            edit = f"{base}/{i}/edit"
            title = E(_("open the form"))
            if tag_col and cells[0]:
                cells[0] = Raw(f"<a class='rowlink tag' href='{edit}' title='{title}'>{E(str(cells[0]))}</a>")
            else:                                               # the name / code when the section has one, else the first field
                names = [f["name"] for f in fields]
                k = (1 if tag_col else 0) + next((names.index(n) for n in ("name", "code") if n in names), 0)
                txt = str(cells[k]) if k < len(cells) and cells[k] not in (None, "") else _("(edit)")
                cells[k] = Raw(f"<a class='rowlink' href='{edit}' title='{title}'>{E(txt)}</a>")
                k0 = 1 if tag_col else 0                        # 0.13.4: the key in the first column (number, code) opens the form too
                if k != k0 and k0 < len(cells) and cells[k0] not in (None, ""):
                    cells[k0] = Raw(f"<a class='rowlink' href='{edit}' title='{title}'>{E(str(cells[k0]))}</a>")
            if check is not None:
                found = issues_of(check, [t.strip() for t in str(self._tags_of(db, models, sec, prec if parent is not None else {}, rec)).split(",")])
                ne = sum(1 for x in found if x["severity"] == "error")
                cells.append(Raw(f"<a href='{edit}' title='{E(_('findings of the Check: open the form'))}'>{'⛔' if ne else '⚠'} {len(found)}</a>") if found else "")
            rows.append(cells)
            l = f"<a class='rowedit' href='{edit}' title='{E(_('edit this record'))}'>&#9998;</a>"      # 0.13.4: and a button that says so
            if spec.get("children") and rec.get("typical"):
                l += f"<a class='btn sec' href='{base}/{i}/{spec['children']}'>{_('typical {code} n={n}').format(code=E(str(rec['typical'])), n=E(str(rec.get('n', '?'))))}</a> "
            elif spec.get("children"):
                l += f"<a class='btn sec' href='{base}/{i}/{spec['children']}'>{_('{n} items').format(n=len(rec.get(mf.child_key(sec), [])))}</a> "
            if fk == "pfd" and sec in ("equipment", "sub", "tsub"):           # 0.11.2; 0.11.9: icon — two figures, one white: a copy you then change
                l += (f"<form method='post' action='{base}/{i}/duplicate'>"
                      f"<button class='ico' title='{E(_('Duplicate: a copy with the attributes proposed and the control rows (no interlocks) — then change what differs'))}'>{ICON_DUPLICATE}</button></form>")
            if fk == "pfd" and ((sec == "sub" and not prec.get("typical")) or sec == "tsub"):   # 0.11.8; 0.11.9: two identical figures; 0.15.10: typicals
                l += (f"<form method='post' action='{base}/{i}/duplicate'><input type='hidden' name='same' value='1'>"
                      f"<button class='ico' title='{E(_('Same as copy: an identical item that follows this one (data from the master at every load, control rows linked)') if sec == 'sub' else _('Same as copy: the same physical object, connected elsewhere (data from the master at every load; its control rows copied once, then its own)'))}'>{ICON_SAME_AS}</button></form>")
            l += (f"<form method='post' action='{base}/{i}/delete' onsubmit=\"return confirm('{E(_('Delete?'))}')\">"
                  f"<button class='rowx' title='{E(_('delete this record'))}'>&times;</button></form>")
            links.append(l)
        if fk == "pfd" and sec in ("sub", "tsub") and parent is not None:     # 0.15.68 (point 60): a new object from a parts catalog
            from . import parts_project
            head += parts_project.new_from_catalog_link(models.db, spec["parent"], parent)
        return (head + f"<p><a class='btn' href='{base}/new{new_q}'>{_('+ New')}</a></p>"
                + self.table("s", ([_("tag")] if tag_col else []) + [self._field_label(fk, sec, f) for f in fields] + ([_("check")] if check is not None else []), rows, links))

    @staticmethod
    def _field_label(fk: str, sec: str, f: dict) -> str:
        """0.12.11: the text of a field in the column header and in the form — its 'label' of forms.json (unit name, equipment
        name…), translated through the catalog section form_label; the field name itself when it has none."""
        return ct("form_label", f"{fk}.{sec}.{f['name']}", f["label"]) if f.get("label") else f["name"]

    def _existing_records(self, models: Models, fk: str, sec: str) -> str:
        """0.12.11: what the file already holds, shown above the form of a NEW record of a section whose key is typed by hand
        (a unit, a cell, a typical, a stream…): the keys already used with their names, so the next code can be chosen."""
        mf = models.files[fk]
        spec = mf.spec["sections"][sec]
        typed = [f for f in spec["fields"] if f["name"] in spec.get("key", []) and not f.get("readonly")
                 and f["type"] in ("text", "int", "float", "choice")]
        if spec.get("parent") or not typed or not any(f["name"] in ("code", "number") for f in typed):
            return ""
        cols = typed + [f for f in spec["fields"] if f["name"] == "name" and f not in typed]
        recs = sorted(enumerate(mf.section(sec)), key=lambda ir: [str(ir[1].get(f["name"], "")) for f in typed])
        if not recs:
            return ""
        th = "".join(f"<th>{E(self._field_label(fk, sec, f))}</th>" for f in cols)
        tip = E(_("open the form of this record (what you typed here is not saved)"))

        def cell(i, r, f):                           # 0.13.4: every row opens its record — who sees it in the list wants to change it
            text = E(str(models.label(f, fk, r.get(f["name"])) if f["type"] == "choice" else r.get(f["name"], "")))
            return f"<td><a href='/model/{fk}/{sec}/{i}/edit' title='{tip}'>{text or '&nbsp;'}</a></td>"
        trs = "".join("<tr>" + "".join(cell(i, r, f) for f in cols) + "</tr>" for i, r in recs)
        title = _("Already in the file ({n}) — choose a key that is not used, or click a record to edit it").format(n=len(recs))
        return (f"<details class='existing' open><summary>{E(title)}</summary>"
                f"<div class='wrap'><table id='existing'><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table></div></details>")

    def _item_issues(self, models: Models, tags: list) -> str:
        """0.15.49 (point 38): on top of the form of an object, what the last Check found about it (errors first), each with its
        Fix… when the program knows the remedy (point 50) and the way to the help; nothing when the Check found nothing."""
        from ..ops.read import issues_of, stored_issues
        from . import fixes_page as fxp
        rep = stored_issues(models.db)
        mine = sorted(issues_of(rep, tags), key=lambda i: i["severity"] != "error")
        if not mine:
            return ""
        fixes = fxp.find(models.db, models.files)
        rows = "".join(f"<li><b style='color:{'#c0392b' if i['severity'] == 'error' else '#e08a00'}'>{E(_('error') if i['severity'] == 'error' else _('warning'))}</b> "
                       f"{E(i['message'])} {fxp.buttons_for(fixes, i['message'], i.get('code') or None)}</li>" for i in mine)
        when = _("Check of {when}").format(when=str(rep.get("at") or "").replace("T", " "))
        return (f"<div class='banner issues' style='background:#fff4e0'><b>{E(_('{n} finding(s) of the Check about this object').format(n=len(mine)))}</b> "
                f"<span class='help'>({E(when)} — <a href='/help/troubleshooting'>{E(_('what they mean'))}</a>)</span><ul>{rows}</ul></div>")

    def _tags_of(self, db, models: Models, sec: str, prec: dict, rec: dict) -> str:
        """15P tag(s) of a model record, from the DATABASE (assigned at load): the tag of the object of a plain equipment,
        the tags of every instance for an object of a typical; empty when not loaded yet."""
        if sec == "tsub":
            rows = db.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
                           "WHERE e.typical_code = ? AND se.role = ? AND se.status = 'active' AND e.status = 'active' ORDER BY e.n", (prec.get("code"), rec.get("role")))
        else:
            if rec.get("tag"):                         # 0.12.5: written in the file by the Load — it follows renames and moves
                return str(rec["tag"])
            if prec.get("id") is None:
                return ""
            if rec.get("seq") is not None:
                rows = db.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                               "WHERE se.equipment_id = ? AND se.class_code = ? AND se.seq = ?", (int(prec["id"]), rec.get("class"), rec["seq"]))
            else:
                rows = db.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                               "WHERE se.equipment_id = ? AND se.class_code = ? AND se.name = ? AND se.status = 'active'", (int(prec["id"]), rec.get("class"), rec.get("name")))
        return ", ".join(r["tag15p"] for r in rows)

    def form(self, models: Models, fk: str, sec: str, rec: dict, action: str, errors=(), back="", ret="", nxt="") -> str:
        mf = models.files[fk]
        spec = mf.spec["sections"][sec]
        vals = mf.to_form(spec["fields"], rec)
        out = [f"<p><a href='{back}'>&larr; {_('back')}</a></p>"]
        ret = ret if Handler._ret_q(ret) else ""
        nxt = nxt if Handler._ret_q("", nxt) else ""
        nav = []
        if ret:                                            # 0.15.10: the way back to the items where Connect was pressed
            nav.append(f"<a class='btn' href='{E(ret)}'>&larr; {E(self._ret_label(models, ret))}</a>")
        label = self._next_label(models, nxt) if nxt else ""
        if label:                                          # 0.15.11: on from the object just reached, with the next line
            nav.append(f"<a class='btn' href='{E(nxt)}' title='{E(_('its nozzles: Connect on the next one'))}'>{E(label)} &rarr;</a>")
        if nav:
            out.append("<p>" + " ".join(nav) + "</p>")
        if errors:
            out.append("<div class='banner'>" + "<br>".join(E(e) for e in errors) + "</div>")
        if action.endswith("/new"):
            out.append(self._existing_records(models, fk, sec))
        m = re.fullmatch(r"/model/pfd/(equipment|typicals)/(\d+)/edit", action)          # 0.13.14: its items, one click away
        if m:
            child = "sub" if m[1] == "equipment" else "tsub"
            items = rec.get("sub") or []
            out.append(f"<p><a class='btn' href='/model/pfd/{m[1]}/{m[2]}/{child}'>{E(_('Its tagged items ({n}) →').format(n=len(items)))}</a> "
                       f"<span class='help'>{E(', '.join(str(s.get('tag') or s.get('role') or s.get('name') or '') for s in items[:12]) + (' …' if len(items) > 12 else ''))}</span></p>")
        if fk == "pfd" and sec == "sub":
            out.append(self._stream_reference(models, back))
        if fk == "pfd" and sec in ("sub", "tsub"):
            m = re.fullmatch(r"/model/pfd/(equipment|typicals)/(\d+)/(sub|tsub)", back)
            parent = models.files["pfd"].data.get(m[1], []) if m else []
            prec = parent[int(m[2])] if m and int(m[2]) < len(parent) else {}
            tags = self._tags_of(models.db, models, sec, prec, rec) if rec.get("name") else ""
            label = _("Tags of the instances") if sec == "tsub" else _("Tag")
            out.append(f"<p class='k'>{label}: <span class='tag'>{E(tags)}</span></p>" if tags else
                       f"<p class='k'>{label}: <i>{_('assigned by the database at the next Load PFD model')}</i></p>")
            if tags:
                out.insert(1, self._item_issues(models, [t.strip() for t in tags.split(",")]))      # 0.15.49 (point 38): on top
            out.append(self._driven_by(models, back, rec))
            if sec == "sub" and tags and "," not in tags and action.endswith("/edit") and rec.get("class"):      # point 71: the design rules here
                from . import design_rules_page
                out.append(design_rules_page.rules_here(models.db, self.root, tags, str(rec["class"])))
                from . import safety_page                                            # point 71: safety requirements of its values
                out.append(safety_page.box(rec, tags, action))
            if sec == "sub" and tags and "," not in tags and action.endswith("/edit"):      # 0.15.50 (point 49c)
                from . import manoeuvres_page as mp
                out.append(f"<p>{mp.replace_link(tags, action)}</p>")
            out.append(self._mounted_lines(models, sec, rec))
            if rec.get("class") == "LOOP":
                out.append(self._loop_line(models, back, rec))
            if sec == "sub":
                out.append(self._same_as_box(models, prec, rec, action))
            if sec == "tsub":
                out.append(self._typ_same_as_box(prec, rec))
            out.append(self._fitting_box(models, sec, prec, rec))
            from . import parts_project                                          # 0.15.67 (point 60): the part of the catalog
            out.append(parts_project.item_box(models.db, sec, rec, action))
            if action.endswith("/edit"):
                out.append(self._join_box(models, sec, prec, rec, action))       # 0.15.15
        if fk == "piping" and sec == "lines" and action.endswith("/edit") and rec.get("typical"):
            out.append(self._typ_line_head(models, rec))                         # 0.15.29: L7 and the numbers of its instances
        if fk == "piping" and sec == "lines" and action.endswith("/edit"):
            out.append(self._join_box_line(models, action))                      # 0.15.15
            out.append(self._along_table(models, rec, action, ret, nxt))          # 0.15.23: the order along the line
        symprev = fk == "pfd" and sec in ("sub", "tsub") and drawing_lib()         # 0.15.16: the preview, fixed on the right
        if symprev:
            out.append(f"<aside id='symprev' class='symprev'><b>{E(_('Preview'))}</b> <span class='help'>{E(_('as in the P&ID, not saved'))}</span>"
                       f"<div class='g' id='symprev-g'></div><div class='help' id='symprev-note'>{E(_('Changes with the form: nozzles, roles, the symbol. No lines, no mounted objects; a new item has no tag yet.'))}</div>"
                       f"<h4 style='margin:10px 0 4px'>{E(_('Nozzles of the class'))}</h4><div id='symprev-noz' class='nozlist'>"
                       + tables.nozzle_list(models.db.ccat or {}, str(rec.get("class") or ""), tables.variant_text(rec.get("attrs")), rec.get("components")) + "</div></aside>"
                       + SYMPREV_CSS + drawing_scripts())
        out.append(f"<form method='post' action='{action}'" + (" data-symprev='1'" if symprev else "") + ">"
                   + (f"<input type='hidden' name='_ret' value='{E(ret)}'>" if ret else "")
                   + (f"<input type='hidden' name='_next' value='{E(nxt)}'>" if nxt else ""))
        cls = rec.get("class")
        inline_extra = ""
        is_copy = fk == "pfd" and sec in ("sub", "tsub") and bool(rec.get("same_as"))
        by_ai = set()
        if fk == "piping" and sec == "lines":            # 0.17.1: the fields an AI proposed, in purple until a person confirms them
            from ..piping import proposed_fields
            by_ai = set(proposed_fields(rec))
        for f in spec["fields"]:
            n, t = f["name"], f["type"]
            if cls and ((f.get("classes") and cls not in f["classes"]) or cls in f.get("skip_classes", [])):
                continue                                   # field of other classes (pv on a pump, drives on a loop…)
            if is_copy and n in dup.COPY_FROM_MASTER:
                if n == "components" and action.endswith("/edit"):      # 0.15.10: the nozzles of the master, with Connect / Mount
                    out.append(self._copy_nozzles(models, sec, rec, action, back))
                continue                                   # 0.11.5: a same_as copy shows the master's data above, read-only
            req = " *" if f.get("required") else ""
            ai_ = f" <span style='color:#7a3fb0;font-style:italic'>{E(_('proposed by an AI'))}</span>" if n in by_ai else ""
            out.append(f"<label for='f-{n}'>{E(self._field_label(fk, sec, f))}{req}{ai_}</label>")
            v = vals[n]
            ro = " readonly" if f.get("readonly") else ""
            if t == "bool":
                out.append(f"<input type='checkbox' id='f-{n}' name='{n}' {'checked' if v else ''}>")
            elif t == "choice" and n == "class" and sec in ("sub", "tsub") and action.endswith("/edit") and v and models.db.class_known(str(v)):
                # 0.10.13: the class of a saved item is its identity (a tank does not become a pump): shown, not editable
                out.append(f"<div id='f-{n}'><b>{E(str(v))}</b> <span class='k'>{E(ct('class', str(v), ''))}</span></div>"
                           f"<input type='hidden' name='{n}' value='{E(str(v))}'>")
                out.append(f"<div class='help'>{E(_('The class cannot be changed after the item is created: delete it and add a new one (its tag is retired).'))}</div>")
                continue
            elif t == "choice":
                groups = models.choice_groups(f)
                if groups:                          # 0.10.8: class select by category (optgroup)
                    known = {val for _g, items in groups for val, _lab in items}
                    if v and str(v) not in known:    # a class no longer in the catalog (LSH...): kept visible, not blanked on save
                        legacy_new = models.db.legacy_switches().get(str(v))
                        hint = _("{code} — obsolete, use {new}").format(code=v, new=legacy_new[0]) if legacy_new else _("{code} — not in the catalog").format(code=v)
                        groups = [(_("obsolete"), [(str(v), hint)])] + list(groups)
                    opts = "".join(f"<optgroup label='{E(g)}'>" + "".join(f"<option value='{E(val)}' {'selected' if str(v) == val else ''}>{E(lab)}</option>"
                                                                           for val, lab in items) + "</optgroup>" for g, items in groups)
                else:
                    items = models.choices(f, fk)
                    if v not in (None, "") and str(v) not in {val for val, _lab in items}:
                        items = [(str(v), _("{value} — not in the list").format(value=v))] + items   # 0.10.15: never blanked on save
                    opts = "".join(f"<option value='{E(val)}' {'selected' if str(v) == val else ''}>{E(lab)}</option>"
                                   for val, lab in items)
                out.append(f"<select id='f-{n}' name='{n}'><option value=''>—</option>{opts}</select>")
            elif t == "lines" and not (n == "outputs" and sec in ("sub", "tsub")):
                out.append(f"<textarea id='f-{n}' name='{n}'>{E(v)}</textarea>")
            elif t == "attrs_table":
                if sec in ("sub", "tsub"):
                    out.append(symbol_box(rec))
                shown_attrs = rec.get(n)
                if action.endswith("/new") and sec in ("sub", "tsub") and rec.get("class"):     # 0.15.58 (point 55): the defaults of the class
                    from ..db import with_attr_defaults
                    tmp = {"class": rec.get("class"), "attrs": dict(shown_attrs) if isinstance(shown_attrs, dict) else {}}
                    with_attr_defaults(tmp)
                    shown_attrs = tmp["attrs"] or shown_attrs
                out.append(tables.attrs_table(tables.AttrCatalog(), rec.get("class", ""), shown_attrs, units=units_mod.table(models.db)))
                continue
            elif t == "ports_table":                      # 0.15.38: the ports of a typical, with where each is joined
                status = self._port_status(models, rec, action) if action.endswith("/edit") else None
                svc = models.choices({"source": "services"}, "piping")
                out.append(tables.ports_table(rec.get(n), status, svc, units=units_mod.table(models.db)))
                continue
            elif t == "components_table":
                edit_base = action[:-5] + "/comp" if action.endswith("/edit") else None
                status = self._nozzle_status(models, sec, rec, action, back) if action.endswith("/edit") and sec in ("sub", "tsub") else None
                out.append(tables.components_table(rec.get(n), rec.get("class", ""), edit_base, rec.get("_saved_components"), status,
                                                       tables.variant_text(rec.get("attrs")), db=models.db))
                if action.endswith("/edit"):
                    agit = ""
                    if sec in ("sub", "tsub") and any(r["role"] == "agitator" for r in (catalog_rules(models.db.ccat or {}, str(rec.get("class") or "")) or [])):
                        agit = f"<a class='btn sec' href='{action[:-5]}/agitator'>{E(_('+ agitator with its motor'))}</a> "     # 0.13.25
                    out.append(f"<p><a class='btn sec' href='{action}?std=1'>{E(_('+ required components of the class'))}</a> "
                               f"<a class='btn sec' href='{action}?std=all'>{E(_('+ also the usual ones'))}</a> " + agit +
                               f"<span class='help'>{E(_('adds what the catalog requires and the item does not have yet — a nozzle with the same direction counts (then Save); the second button also adds the usual extras (vent, drain…)'))}</span></p>")
                continue
            elif t == "line_values":
                out.append(self._line_values_table(models, rec))
                continue
            elif fk == "piping" and sec == "lines" and n in ("from", "to"):
                # 0.15.57 (point 54): one datalist for the plant and one per typical; the typical chosen above picks the list
                typ_ = str(rec.get("typical") or "")
                lists = self._end_datalists(models) if n == "from" else ""
                lid = f"dl-ends-typ-{typ_}" if typ_ else "dl-ends-plant"
                out.append(f"<input type='text' id='f-{n}' name='{n}' value='{E(v)}' list='{E(lid)}' data-ends='1'>{lists}")
                if n == "to":
                    note = _("In a typical: an object of the typical as TYPICAL.role:nozzle, or a port of the typical as port:CODE — never a tag or a port of an instance.")
                    hid = "" if typ_ else " style='display:none'"
                    out.append(f"<div class='help' id='ends-note'{hid}>{E(note)}</div>"
                               "<script src='/static/lineends.js'></script>")
            elif n == "same_as" and sec in ("sub", "tsub"):        # 0.15.10 (typical: its roles of the same class); 0.15.21: the chooser
                cands = self._typ_same_as_candidates(prec, rec) if sec == "tsub" else self._same_as_candidates(models, rec)
                out.append(f"<input type='text' id='f-{n}' name='{n}' value='{E(v)}'>")
                btn, dlg = chooser.chooser("ch-same_as", _("choose…"), _("Master of {item} (same class, not a copy)").format(item=rec.get("tag") or rec.get("name") or rec.get("role") or "?"),
                                           self._ref_head(False), self._cand_rows(models, back, rec, cands), field="f-same_as",
                                           note=_("Click a row: this object becomes a copy of it (same data)."), empty=_("No other object of this class that is not a copy."))
                out.append(btn)
                inline_extra += dlg
            elif n == "drives" and sec in ("sub", "tsub"):         # 0.15.21: the chooser
                out.append(f"<input type='text' id='f-{n}' name='{n}' value='{E(v)}'>")
                btn, dlg = chooser.chooser("ch-drives", _("choose…"), _("What {item} drives (same equipment)").format(item=rec.get("tag") or rec.get("name") or rec.get("role") or "?"),
                                           self._ref_head(False) + [_("note")], self._cand_rows(models, back, rec, self._drives_candidates(models, back, rec), note=True), field="f-drives",
                                           note=_("Click a row: it becomes what this object drives. Only objects of the same equipment."),
                                           empty=_("Nothing to drive in this equipment."))
                out.append(btn)
                inline_extra += dlg
            elif n == "pv" and sec in ("sub", "tsub"):            # 0.15.21: the candidates in a table (the chooser)
                out.append(f"<input type='text' id='f-{n}' name='{n}' value='{E(v)}'>")
                if sec == "tsub":                  # 0.15.64 (point 59.4): in a typical as the sources of a CALC; 0.15.77 (point 65 and 59.3): its
                    head_pv = [_("source"), _("what"), _("name"), _("class"), _("equipment"), _("unit")]     # signal ports first, its objects
                    rows_pv = self._calc_sources(models, back, rec)            # by role, the signals of its objects; never the plant, never an instance
                    note_pv = _("Click a row: it becomes the process variable. The signal ports of the typical first (port:CODE — each instance reads what "
                                "reaches its own port from outside: a pressure common to every instance comes in through a port), then the objects of "
                                "the typical by role and the signals of its objects as role:signal (each instance its own). The field stays editable for "
                                "a particular case.")
                else:
                    head_pv, rows_pv = self._ref_head(False), self._ref_rows(models, back, rec, "can_be_pv")
                    for r_ in self._calc_sources(models, back, rec):          # 0.15.77 (point 59.3): the signals of the objects, TAG:signal
                        if ":" in r_.value and not any(x.value == r_.value for x in rows_pv):
                            rows_pv.append(chooser.Row(r_.value, [r_.cells[0], r_.cells[2], r_.cells[3], r_.cells[4], r_.cells[5]], more=r_.more))
                    note_pv = _("Click a row: it becomes the process variable — a sensor, a calculated variable, or TAG:signal for a signal of an object "
                                "(the speed feedback of a VSD; give the loop its letters). The field stays editable for a particular case.")
                btn, dlg = chooser.chooser("ch-pv", _("choose…"), _("Process variable of {loop}").format(loop=rec.get("tag") or rec.get("name") or rec.get("role") or "?"),
                                           head_pv, rows_pv, field="f-pv", mode="replace",
                                           note=note_pv,
                                           empty=_("No sensor nor calculated variable in the project yet."))
                out.append(btn)
                inline_extra += dlg
            elif n == "mounted_on" and sec in ("sub", "tsub"):        # 0.15.22: read-only, Mount… and Disconnect (points 9 and 11)
                html_, dlg = self._mount_field(models, sec, prec, rec, action, v)
                out.append(html_)
                inline_extra += dlg
            elif n == "mounted_side" and sec in ("sub", "tsub"):      # 0.15.55: which nozzle of this object sits on the host
                out.append(self._mount_side_field(models, sec, prec, rec, v))
            elif n == "outputs" and sec in ("sub", "tsub"):
                out.append(f"<textarea id='f-{n}' name='{n}'>{E(v)}</textarea>")
                btn, dlg = chooser.chooser("ch-outputs", _("+ output…"), _("Outputs of {loop}").format(loop=rec.get("tag") or rec.get("name") or rec.get("role") or "?"),
                                           self._ref_head(True), self._ref_rows(models, back, rec, "can_be_output", same_unit=True), field="f-outputs", mode="append",
                                           note=_("Click a row: it is added as a line of the outputs (two or more outputs = split range: write the range after the tag, "
                                                  "e.g. 30010TV002 0 50 reverse). The column 'output of' says which loop drives it already and with which range. The field stays editable."),
                                           empty=_("No valve, motor or other final element in this unit yet."))
                out.append(btn)
                inline_extra += dlg
            elif t in ("calc_inputs", "calc_output", "formula"):      # 0.15.26: the calculated variable (CALC)
                html_, dlg = self._calc_field(models, back, rec, t, v)
                out.append(html_)
                inline_extra += dlg
            elif t == "uom":                                       # 0.15.25: a unit of the table of the units, never typed
                out.append(f"<select id='f-{n}' name='{n}' class='uom'>{units_mod.options(units_mod.table(models.db), v)}</select>")
            elif f.get("readonly"):                                # 0.15.42 (point 34): a value the system gives — grey, not editable,
                ph = _("assigned at Load") if f["name"] in ("id", "number", "local") else ""     # out of the Tab order, no arrows
                out.append(f"<input type='text' class='sysval' id='f-{n}' name='{n}' value='{E(v)}' readonly tabindex='-1'"
                           + (f" placeholder='{E(ph)}'" if ph else "") + f" title='{E(_('given by the program, not typed'))}'>")
            elif t in ("int", "float"):
                out.append(f"<input type='number' step='any' id='f-{n}' name='{n}' value='{E(v)}'{ro}>")
            elif t == "float_or_ref":                          # 0.16.52 (issue #19): a number, or MOIST_DB, SP - DB, 30010TIC001.SP + 2
                out.append(f"<input type='text' id='f-{n}' name='{n}' value='{E(v)}'{ro} placeholder='{E(_('a number, or a parameter / SP, with + or -'))}'>")
            else:
                out.append(f"<input type='text' id='f-{n}' name='{n}' value='{E(v)}'{ro}>")
            if f.get("help"):
                out.append(f"<div class='help'>{E(ct('form_help', fk + '.' + sec + '.' + n, f['help']))}</div>")
            if fk == "piping" and sec == "lines" and n == "taps":
                out.append(self._taps_table(models, rec))
            if fk == "piping" and sec == "lines" and n == "to" and action.endswith("/edit") and rec.get("number") and self._in_header(models, rec):
                conf = _("Close the drawing in draw.io first: an open draw.io saves its old copy over the new one. Space the header?")
                inline_extra += (f"<form method='post' action='/line/header-space' onsubmit=\"return confirm('{E(conf)}')\" style='margin:6px 0'>"
                                 f"<input type='hidden' name='line' value='{E(str(rec.get('number')))}'><input type='hidden' name='back' value='{E(action)}'>"
                                 f"<button class='btn sec'>{E(_('Space the header'))}</button> <span class='help'>{E(_('the tees of the header evenly between its ends, the end boxes of the branches under them — what a person placed stays (header_space); then Generate'))}</span></form>")     # 0.17.2 (issue #41)
            if fk == "piping" and sec == "lines" and n in ("inline", "taps") and action.endswith("/edit"):
                btn, dlg = self._line_picker(models, rec, action, n, ret, nxt)    # 0.13.7: a button at the field, a small window with what is free
                out.append(btn)
                inline_extra += dlg                                            # after the form: a form cannot be inside a form
        if by_ai:                                        # 0.17.1
            out.append(f"<p><label><input type='checkbox' name='lf_confirm'> {E(_('Confirm the fields proposed by an AI (purple): {fields} — they become yours').format(fields=', '.join(sorted(by_ai))))}</label></p>")
        load_btn = (f" <button class='btn sec' name='_load' value='1'>{E(_('Save and Load'))}</button>"
                    if any(a["id"] == f"load_{fk}" for a in models.forms["actions"]) else "")      # 0.11.6
        out.append(f"<p style='margin-top:14px'><button class='btn'>{_('Save')}</button>{load_btn}</p></form>")
        out.append(inline_extra)
        if action.endswith("/edit"):       # existing record: remove it from the model file
            what = _("tagged item") if sec == "sub" else (sec[:-1] if sec.endswith("s") else sec)
            confirm = _("Delete this {what}?").format(what=what) + (" " + _("Its tag is retired and never reused.") if sec == "sub" else "")
            out.append(f"<form method='post' action='{action[:-5]}/delete' onsubmit=\"return confirm('{E(confirm)}')\" "
                       f"style='margin-top:30px'><button class='btn del'>{_('Delete this {what}').format(what=what)}</button></form>")
        return "".join(out)

    # ------------------------------------------------------------ guided connection (0.13.5)
    def _guide(self, models: Models):
        from ..ops.guided import ConnectGuide
        return ConnectGuide(models.db, models.files["pfd"].data, models.files["piping"].data)

    @staticmethod
    def _ret_label(models: Models, ret: str) -> str:
        """0.15.10: the text of the button back: the objects of a typical, the items of an equipment, or just 'back to where you were'."""
        pfd = models.files["pfd"].data
        m = re.fullmatch(r"/model/pfd/typicals/(\d+)/tsub", ret)
        if m and int(m[1]) < len(pfd.get("typicals", [])):
            return _("back to the objects of typical {code}").format(code=pfd["typicals"][int(m[1])].get("code", ""))
        m = re.fullmatch(r"/model/pfd/equipment/(\d+)/sub", ret)
        if m and int(m[1]) < len(pfd.get("equipment", [])):
            return _("back to the items of {name}").format(name=pfd["equipment"][int(m[1])].get("name", ""))
        if ret.startswith("/connections"):
            return _("back to Connections")
        m = re.fullmatch(r"/model/piping/lines/(\d+)/edit", ret)            # 0.15.28: opened from the table Along the line
        lines = models.files["piping"].data.get("lines", []) or []
        if m and int(m[1]) < len(lines):
            num = lines[int(m[1])].get("number")
            what = _("line {number}").format(number=f"{int(num):04d}") if str(num or "").isdigit() else typ_line_label(lines[int(m[1])])
            return _("back to {line}").format(line=what)
        return _("back to where you were")

    @staticmethod
    def _next_label(models: Models, nxt: str) -> str:
        """0.15.11: the text of the button towards the object at the other end of the line."""
        pfd = models.files["pfd"].data
        m = re.fullmatch(r"/model/pfd/(equipment|typicals)/(\d+)/t?sub/(\d+)/edit", nxt)
        if not m:
            return ""
        lst = pfd.get(m[1], []) or []
        subs = (lst[int(m[2])].get("sub", []) or []) if int(m[2]) < len(lst) else []
        if int(m[3]) >= len(subs):
            return ""
        s = subs[int(m[3])]
        who = f"{lst[int(m[2])].get('code', '')}.{s.get('role', '')}" if m[1] == "typicals" else (s.get("tag") or s.get("name") or "")
        return _("go to the nozzles of {item}").format(item=who)

    def _copy_nozzles(self, models: Models, sec: str, rec: dict, action: str, back: str) -> str:
        """0.15.10: a same_as copy has the nozzles of its master but connections of its own: their state and the buttons Connect /
        Mount, read-only otherwise."""
        status = self._nozzle_status(models, sec, rec, action, back)
        if not status:
            return ""
        rows = [[name, Raw(html_)] for name, html_ in status.items()]
        label = _("Nozzles (of the master; the connections are this object's)")
        return f"<label>{E(label)}</label>" + self.table("copynz", [_("nozzle"), _("connection")], rows)

    def _port_status(self, models: Models, rec: dict, action: str) -> dict:
        """0.15.38: for the table of the ports of a typical — {code: (inside, outside)}: inside, the line of the typical (L7 → its
        other end) or the connection of the control model that names the port; outside, on every instance, the line of the plant
        (or the connection) that ends at it; 'open' with a link to Connect where nothing does. Links, not buttons (inside the form)."""
        code = str(rec.get("code") or "")
        if not code:
            return {}
        here = quote(action, safe="")
        lines = [ln for ln in models.files["piping"].data.get("lines", []) or [] if isinstance(ln, dict)]
        conns = [r for r in models.files["ctrl"].data.get("connections", []) or [] if isinstance(r, dict)]
        insts = [e for e in models.files["pfd"].data.get("equipment", []) or [] if isinstance(e, dict) and e.get("typical") == code]
        open_ = f"<span class='warn'>{E(_('open'))}</span>"

        def ends(rows, a, b, keep):
            hits = []
            for r in rows:
                if keep(r) and a in (str(r.get("from") or ""), str(r.get("to") or "")):
                    out_ = str(r.get("from") or "") == a
                    hits.append((r, "→" if out_ else "←", str(r.get("to") if out_ else r.get("from") or "")))
            return hits
        out = {}
        for p in rec.get("ports") or []:
            pc = str(p.get("code") or "")
            if not pc:
                continue
            ins = []
            for ln, arrow, other in ends(lines, f"port:{pc}", None, lambda r: r.get("typical") == code):
                ins.append(f"{E(ln.get('local') or _('line'))} {arrow} {E(other.replace(code + '.', '', 1))}")
            for r, arrow, other in ends(conns, f"{code}.port:{pc}", None, lambda r: True):
                ins.append(f"{E(_('connection'))} {arrow} {E(other.replace(code + '.', '', 1))}")
            for s_ in rec.get("sub") or []:                  # 0.15.76 (point 65): a CALC of the typical that reads the port
                for i in (s_.get("inputs") or []) if isinstance(s_, dict) else []:
                    if isinstance(i, dict) and str(i.get("source") or "").strip() == f"port:{pc}":
                        ins.append(E(_("{role} reads it ({alias})").format(role=s_.get("role") or s_.get("name") or "?", alias=i.get("alias") or "")))
                if isinstance(s_, dict) and str(s_.get("pv") or "").strip() == f"port:{pc}":       # 0.15.77: the pv of a LOOP
                    ins.append(E(_("{role} reads it ({alias})").format(role=s_.get("role") or s_.get("name") or "?", alias="pv")))
            signal = (p.get("kind") or "process") in ("signal", "power")
            if not ins:
                ins.append(open_ + ("" if signal else f" <a href='/connect?from={quote(code + '.port:' + pc, safe='')}&amp;back={here}'>{E(_('Connect'))}</a>"))
            outs = []
            rule = p.get("rule") if isinstance(p.get("rule"), dict) else None
            rlink = f"/port-rule?typical={quote(code, safe='')}&amp;port={quote(pc, safe='')}&amp;back={here}"
            if rule:                                       # 0.15.78–79 (point 65): the rule of the port, for every instance
                what_r = (_("one source for every instance, {source}").format(source=rule.get("source") or "?") if rule.get("mode") == "same_source" else
                          _("a nozzle {role} on {host} for every instance").format(role=rule.get("role") or "?", host=rule.get("host") or "?"))
                outs.append(f"<b>{E(_('rule'))}</b>: {E(what_r)} <a href='{rlink}'>{E(_('change…'))}</a>")
            elif insts:
                outs.append(f"<a href='{rlink}'>{E(_('Connect all instances…'))}</a>")
            for e in insts:
                name = E(str(e.get("name") or ""))
                if e.get("id") is None:
                    outs.append(f"{name}: <span class='help'>{E(_('Load the PFD model first'))}</span>")
                    continue
                er = f"{e['id']}:{pc}"
                hit = ends(lines, er, None, lambda r: not r.get("typical")) + ends(conns, er, None, lambda r: True)
                if signal and rule and not hit:
                    outs.append(f"#{e['id']} {name}: {E(_('connection'))} ← {E(rule.get('source') or '?')} <span class='help'>{E(_('(by the rule)'))}</span>")
                    continue
                if signal and rule and hit:
                    r, arrow, other = hit[0]
                    outs.append(f"#{e['id']} {name}: {E(_('connection'))} {arrow} {E(other)} <span class='help'>{E(_('(by hand, not by the rule)'))}</span>")
                    continue
                if hit:
                    r, arrow, other = hit[0]
                    num = r.get("number")
                    lab = (_("line {number}").format(number=f"{int(num):04d}") if str(num).isdigit()
                           else _("connection") if r in conns else _("new line (Load the piping model)"))
                    outs.append(f"#{e['id']} {name}: {E(lab)} {arrow} {E(other)}")
                else:
                    outs.append(f"#{e['id']} {name}: {open_}" + ("" if signal else f" <a href='/connect?from={quote(er, safe='')}&amp;back={here}'>{E(_('Connect'))}</a>"))
            out[pc] = ("<br>".join(ins), "<br>".join(outs) or f"<span class='help'>{E(_('no instance yet'))}</span>")
        return out

    def _nozzle_status(self, models: Models, sec: str, rec: dict, action: str, back: str) -> dict:
        """0.13.5: for the component table of an item — what every nozzle is joined to, and the buttons Connect / Mount on the
        free ones. {component name: html}. Links, not buttons: the table is inside the form of the item."""
        g = self._guide(models)
        here = quote(back or action, safe="")            # 0.15.10: back to the list of the items, to take the next one
        if sec == "tsub":
            m = re.fullmatch(r"/model/pfd/typicals/(\d+)/tsub", back)
            typs = models.files["pfd"].data.get("typicals", [])
            code = typs[int(m[1])].get("code") if m and int(m[1]) < len(typs) else None
            if not code or not rec.get("role"):
                return {}
            st, base = g.typical_status(code, rec["role"]), f"{code}.{rec['role']}"
            links = g.typ_links(code, rec["role"])
        else:
            if not rec.get("tag"):
                return {c.get("name"): f"<span class='help'>{E(_('Load the PFD model first'))}</span>" for c in rec.get("components") or [] if c.get("kind", "nozzle") == "nozzle"}
            st, base = g.status(str(rec["tag"])), str(rec["tag"])
            links = g.links(str(rec["tag"]))
        out = self._link_cells(links)
        for name, s in st.items():
            url = f"/connect?from={quote(base + ':' + name, safe='')}&back={here}"
            every = f"/connect?from={quote(base + ':' + name, safe='')}&all=1&back={here}"          # 0.15.22: the three ways
            connect = f"<a class='btn sec' href='{every}' title='{E(_('mount an object on this nozzle, attach a line left open, or start a new line'))}'>{E(_('Connect'))}</a>"
            mount_t = f"<a class='btn sec' href='{every}' title='{E(_('choose the object mounted on this tap: the usual ones for its role first'))}'>{E(_('Mount'))}</a>"
            mount = f"<a class='btn sec' href='{url}&mount=1' title='{E(_('choose the object bolted on this nozzle (a valve, an instrument, a cap): no line'))}'>{E(_('Mount'))}</a>"
            k = s["state"]
            if k == "line":
                line = (f"<a href='/model/piping/lines/{s['index']}/edit'>{E(_('line {n}').format(n=s['line']))}</a>" if s.get("index") is not None
                        else E(_("line {n}").format(n=s["line"])))
                end = self._line_end_at(models, g, s, base, name, sec)
                off = (f" <a class='btn sec' href='/manoeuvre?op=line_disconnect&amp;line=%23{s['index']}&amp;end={end}&amp;back={here}' "
                       f"title='{E(_('the line stays (number, data), its end here becomes open: connect it elsewhere, put this object in the line…'))}'>{E(_('Disconnect'))}</a>"
                       if end else "")                                           # 0.15.55
                out[name] = f"{line} → <span class='tag'>{E(str(s.get('other') or '…'))}</span>" + \
                    (f" <a class='btn sec' href='{url}' title='{E(_('another line from this outlet: a tee is made'))}'>{E(_('+ branch'))}</a>" if s.get("can_branch") else "") + off
            elif k == "carries":
                out[name] = E(_("carries")) + f" <span class='tag'>{E(s['item'])}</span>"
            elif k == "mounted":
                out[name] = E(_("mounted on")) + f" <span class='tag'>{E(str(s.get('host') or ''))}</span>"
            elif k == "inline":
                if s.get("line") and s.get("index") is not None:      # 0.15.32: a line of a typical, by its number L7
                    out[name] = (f"<a href='/model/piping/lines/{s['index']}/edit'>{E(_('in-line on line {n}').format(n=s['line']))}</a>")
                else:
                    out[name] = E(_("in-line on line {n}").format(n=s["line"])) if s.get("line") else f"<span class='help'>{E(_('in-line object on no line yet'))}</span>"
            elif k == "free":
                cap = (f"<a class='btn sec' href='/cap?from={quote(base + ':' + name, safe='')}&back={here}' "
                       f"title='{E(_('close this nozzle with a cap, plug or blind flange: an accessory, not in the equipment list'))}'>{E(_('Cap'))}</a>")
                port = (f" <a class='btn sec' href='/typical-port?from={quote(base + ':' + name, safe='')}&back={here}' "
                        f"title='{E(_('this nozzle goes out of the typical: a port of the typical with its line, in one step'))}'>{E(_('→ port'))}</a>"
                        if sec == "tsub" and s.get("rank") != "tap" else "")            # 0.15.38
                out[name] = (mount_t if s.get("rank") == "tap" else connect + ("" if s.get("typical") else " " + mount) + " " + cap + port)      # 0.15.12: Cap
            elif k == "tap_typical":                          # 0.15.22: a tap nozzle of a typical: mount on it from here too
                out[name] = mount_t
            else:
                out[name] = ""
        return out

    @staticmethod
    def _line_end_at(models: Models, g, s: dict, base: str, name: str, sec: str) -> str | None:
        """0.15.55: which end ('from' / 'to') of the line s['index'] is the nozzle base:name — written by its name or by its role."""
        lines = models.files["piping"].data.get("lines", []) or []
        i = s.get("index")
        if i is None or not (0 <= i < len(lines)) or not isinstance(lines[i], dict):
            return None
        ln, me = lines[i], f"{base}:{name}"
        for end in ("from", "to"):
            v = str(ln.get(end) or "").strip()
            if v == me:
                return end
            try:
                if sec == "tsub" and ln.get("typical"):
                    if g._typ_norm(ln["typical"], v) == me:
                        return end
                else:
                    from ..ops import connections as cn
                    if cn.parse_end(models.db, v).get("ref") == me:
                        return end
            except Exception:          # noqa: BLE001 — another end, a port, an open end
                continue
        return None

    @staticmethod
    def _link_cells(links: dict) -> dict:
        """0.15.32: the cell 'joined to' of a shaft, a power or a signal component (ConnectGuide.links / typ_links)."""
        texts = {"drives": _("drives {item}"), "driven": _("driven by {item}"), "fed": _("fed by {item}"), "feeds": _("feeds {item}"),
                 "commanded": _("commanded by {item}"), "pv": _("measured value of {item}"), "wired": _("wired to {item}")}
        out = {}
        for name, s in links.items():
            text = texts.get(s["state"], "{item}")
            who = s.get("item") or s.get("other") or ""
            out[name] = E(text.split("{item}")[0]) + f"<span class='tag'>{E(who)}</span>" + E(text.split("{item}")[1] if "{item}" in text else "")
        return out

    def _along_info(self, models: Models, rec: dict) -> dict:
        """{ref: (class, name)} of what can be on the line: the tags of the database; on a line of a typical, its roles."""
        code = rec.get("typical")
        if code:
            typ = next((t for t in models.files["pfd"].data.get("typicals", []) or [] if t.get("code") == code), {})
            out = {}
            for x in typ.get("sub", []) or []:
                if x.get("role"):
                    out[x["role"]] = out[f"{code}.{x['role']}"] = (x.get("class") or "", x.get("name") or "")
            return out
        return {r["tag15p"]: (r["class_code"], r["name"]) for r in models.db.rows(
            "SELECT t.tag15p, se.class_code, se.name FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.status = 'active'")}

    @staticmethod
    def _typ_line_head(models: Models, rec: dict) -> str:
        """0.15.29 (point 21): a line of a typical — its number in the typical (L7, the one on the TYP page) and the real numbers of
        its instances (instance 2 → 0022…), so that the line drawn on an instance page is found here."""
        by_id = {str(e.get("id")): e.get("n") for e in models.files["pfd"].data.get("equipment", []) or [] if e.get("typical") == rec.get("typical")}
        nums = sorted(((by_id.get(str(k)), v) for k, v in (rec.get("numbers") or {}).items() if str(v).isdigit()),
                      key=lambda x: (x[0] is None, x[0] if isinstance(x[0], int) else 0))
        inst = ", ".join(_("instance {n} → {number}").format(n=n if n is not None else "?", number=f"{int(v):04d}") for n, v in nums)
        head = (_("Line {local} of typical {typical}").format(local=rec["local"], typical=rec["typical"]) if rec.get("local")
                else _("Line of typical {typical} — its number L1, L2… comes with the Load of the piping model").format(typical=rec["typical"]))
        return f"<p class='startbox'><b>{E(head)}</b>" + (f"<br><span class='help'>{E(_('on the instances: {list}').format(list=inst))}</span>" if inst else "") + "</p>"

    def _along_url(self, models: Models, ref: str, code: str | None, action: str) -> str:
        """0.15.28 (point 20): the form of what a row of Along the line names — a tag, or the role of an object of the typical — with
        the way back to the line (?ret=). '' when it is not an object (a battery limit, an open end, a port)."""
        ref = (ref or "").strip()
        if not ref or ref.lower() == "open" or ref.startswith("BL-"):
            return ""
        pfd = models.files["pfd"].data
        url = ""
        if code:
            role = ref.split(".", 1)[1] if ref.startswith(code + ".") else ("" if "." in ref else ref)
            for ti, t in enumerate(pfd.get("typicals", []) or []):
                if t.get("code") == code:
                    for ci, x in enumerate(t.get("sub", []) or []):
                        if role and x.get("role") == role:
                            url = "/model/pfd/typicals/%d/tsub/%d/edit" % (ti, ci)
        else:
            url = self._tag_form(models.db, ref)
            url = "" if url in ("/model/pfd",) or not url.endswith("/edit") else url
        return url + "?ret=" + quote(action, safe="") if url else ""

    def _along_end(self, models: Models, rec: dict, side: str, action: str) -> str:
        """The start or the end of the line, as a link to the nozzles of its object."""
        ref = str(rec.get(side) or "")
        if not ref:
            return "—"
        obj = ref.rsplit(":", 1)[0] if ":" in ref else ref
        url = self._along_url(models, obj, rec.get("typical"), action)
        tag = f"<span class='tag'>{E(ref)}</span>"
        return f"<a href='{E(url)}#comps' title='{E(_('open its nozzles'))}'>{tag}</a>" if url else tag

    def _along_table(self, models: Models, rec: dict, action: str, ret: str = "", nxt: str = "") -> str:
        """0.15.23 (point 15): the line from its start to its end — the 'from' end, the in-line objects and the taps in the order of
        the flow, the 'to' end — with ↑ ↓ on every element in between (only arrows, no dragging). A move rewrites
        'inline', the 'after' of the taps and the order of the rows of 'taps' (piping_order.py), saves and loads; an in-line object
        that moves passes the taps, which keep their place. 0.15.28 (point 20): every tag opens the form of its object; Disconnect
        (a tap: emptied; an in-line object: out of the line), Delete tap, and 'put in line' for a valve on a tap (point 19)."""
        from .. import piping_order as po
        seq = po.sequence(rec)
        info = self._along_info(models, rec)
        code = rec.get("typical")
        inline_cls = set(models.db.catalog.get("inline_classes", []))
        hid = (f"<input type='hidden' name='line' value='{E(action)}'>" + (f"<input type='hidden' name='_ret' value='{E(ret)}'>" if ret else "")
               + (f"<input type='hidden' name='_next' value='{E(nxt)}'>" if nxt else ""))
        q = f"line={quote(action, safe='')}" + (f"&_ret={quote(ret, safe='')}" if ret else "") + (f"&_next={quote(nxt, safe='')}" if nxt else "")
        back = action + Handler._ret_q(ret, nxt)

        def link(ref: str) -> str:
            url = self._along_url(models, ref, code, back)
            tag = f"<span class='tag'>{E(ref)}</span>"
            return f"<a href='{E(url)}' title='{E(_('open its form'))}'>{tag}</a>" if url else tag

        rows = [f"<tr><td class='k'>{E(_('start'))}</td><td>{self._along_end(models, rec, 'from', back)}</td><td></td><td class='k'>{E(_('from'))}</td><td></td><td></td></tr>"]
        for k, e in enumerate(seq):
            acts = []
            if e["kind"] == "inline":
                ref = str(e["ref"])
                cls, name = info.get(ref, ("", ""))
                what, kind = link(ref), _("in-line")
                desc = name
                acts.append(f"<a class='btn sec' href='{E(f'/line/element?{q}&k={k}&op=unline')}' title='{E(_('take it out of the line: the line closes over it, the object stays, free'))}'>{E(_('Disconnect'))}</a>")
            else:
                t = e["ref"] if isinstance(e["ref"], dict) else {}
                item = str(t.get("item") or "").strip()
                item = "" if item == "-" else item
                cls, name = info.get(item, ("", "")) if item else ("", "")
                what = f"<b>{E(t.get('name') or _('new'))}</b>" + (f" {link(item)}" if item else f" <span class='help'>{E(_('open'))}</span>")
                kind = _("tap") + (f" ({t['role']})" if t.get("role") else "")
                desc = " — ".join(x for x in (name, t.get("note") or "") if x)
                if item:
                    full = item if not code or "." in item else f"{code}.{item}"
                    dis = f"/disconnect?item={quote(full, safe='')}&back={quote(back, safe='')}"
                    acts.append(f"<a class='btn sec' href='{E(dis)}' "
                                f"title='{E(_('empty the tap: the object stays, free; the tap stays, open'))}'>{E(_('Disconnect'))}</a>")
                    if cls in inline_cls:                      # 0.15.28 (point 19): a valve on a tap -> in the line, same place
                        acts.append(f"<form method='post' action='/line/element' class='inline'>{hid}<input type='hidden' name='k' value='{k}'>"
                                    f"<input type='hidden' name='op' value='inline'><button class='btn sec' title='{E(_('the tap goes, the object enters the line at this place: the line passes through it'))}'>"
                                    f"{E(_('put in line'))}</button></form>")
                if t.get("name") or not item:
                    acts.append(f"<a class='btn sec del' href='{E(f'/line/element?{q}&k={k}&op=deltap')}' title='{E(_('remove the tap from the line (its name is not given again)'))}'>{E(_('Delete tap'))}</a>")
            btns = "".join(
                f"<form method='post' action='/line/order' class='inline'>{hid}<input type='hidden' name='k' value='{k}'><input type='hidden' name='step' value='{st}'>"
                f"<button class='btn sec' title='{E(tip)}'{' disabled' if dis else ''}>{lab}</button></form> "
                for st, lab, tip, dis in ((-1, "↑", _("one place towards the start of the line"), k == 0), (1, "↓", _("one place towards the end of the line"), k == len(seq) - 1),
                                          ("swap", "⇄", _("exchange places with the next in-line object (the drawing exchanges their places too)"),
                                           e["kind"] != "inline" or not any(x["kind"] == "inline" for x in seq[k + 1:])))
                if st != "swap" or e["kind"] == "inline")
            rows.append(f"<tr><td class='k'>{k + 1}</td><td>{what}</td><td>{E(cls)}</td><td>{E(kind)}</td><td>{E(desc)}</td><td class='acts'>{btns}{' '.join(acts)}</td></tr>")
        rows.append(f"<tr><td class='k'>{E(_('end'))}</td><td>{self._along_end(models, rec, 'to', back)}</td><td></td><td class='k'>{E(_('to'))}</td><td></td><td></td></tr>")
        if not seq:
            note = _("Nothing along the line yet: + in-line object… and + tap with an object… (under the fields) put them here, at the place you choose.")
        else:
            note = _("In the order of the flow, from 'from' to 'to'. ↑ ↓ move one element: an in-line object passes the taps, which keep their place; a tap that passes an in-line object is then after the other one. Each move saves and loads the line.")
            note += " " + _("A tag opens the form of its object. Disconnect takes an object off the line (it stays in the model, free); Delete tap removes the tap; "
                            "'put in line' moves a valve from a tap (a branch) into the line, at the same place.")
        from . import manoeuvres_page as mp                       # 0.15.49 (point 49b): the box Manoeuvres
        m_idx = re.fullmatch(r"/model/piping/lines/(\d+)/edit", action)
        box = mp.line_box([po.labels({"inline": [e["ref"]]})[0] if e["kind"] == "inline" else "tap:" + str((e["ref"] or {}).get("name") or "") for e in seq],
                          [str(e["ref"]) for e in seq if e["kind"] == "inline"], int(m_idx[1]), "", action) if m_idx else ""
        return (box + f"<h3 id='along'>{E(_('Along the line'))}</h3><p class='help'>{E(note)}</p>"
                f"<table class='nodt'><thead><tr><th>#</th><th>{E(_('tag / tap'))}</th><th>{E(_('class'))}</th><th>{E(_('type'))}</th><th>{E(_('description'))}</th><th></th></tr></thead>"
                f"<tbody>{''.join(rows)}</tbody></table>")

    def line_element_page(self, db, q: dict) -> str:
        """0.15.28 (point 20): /line/element?line=…&k=…&op=unline|deltap — what taking the element off the line does, then the confirmation."""
        from .. import piping_order as po
        models = Models(db)
        line = (q.get("line", [""])[0] or "")
        ret, nxt = q.get("_ret", [""])[0] or "", q.get("_next", [""])[0] or ""
        op = q.get("op", [""])[0] or ""
        m = re.fullmatch(r"/model/piping/lines/(\d+)/edit", line)
        lines = models.files["piping"].data.get("lines", []) or []
        back = line + Handler._ret_q(ret, nxt) + "#along"
        out = f"<p><a href='{E(back)}'>&larr; {_('back to the line')}</a></p>"
        if not m or int(m[1]) >= len(lines) or op not in ("unline", "deltap"):
            return out + f"<p>{E(_('Nothing to do: the line or the element is not there any more.'))}</p>"
        ln = lines[int(m[1])]
        try:
            k = int(q.get("k", [""])[0])
        except ValueError:
            k = -1
        seq = po.sequence(ln)
        if not (0 <= k < len(seq)) or (op == "unline") != (seq[k]["kind"] == "inline"):
            return out + f"<p>{E(_('Nothing to do: the line or the element is not there any more.'))}</p>"
        lab = po.labels(ln)[k]
        num = ln.get("number")
        lname = _("line {number}").format(number=f"{int(num):04d}") if str(num or "").isdigit() else typ_line_label(ln)
        if op == "unline":
            title = _("Take {what} out of {line}?").format(what=lab, line=lname)
            rows = [(_("the line"), _("It closes over the object: the two pieces of the line become one again; the taps keep their place.")),
                    (_("the object"), _("{what} stays in the PFD model, free: + in-line object… offers it again.").format(what=lab))]
        else:
            t = seq[k]["ref"] if isinstance(seq[k]["ref"], dict) else {}
            item = str(t.get("item") or "").strip()
            title = _("Delete the tap {tap} of {line}?").format(tap=t.get("name") or _("new"), line=lname)
            rows = [(_("the tap"), _("It leaves the line, and the P&ID at the next Generate; its name is not given again."))]
            if item not in ("", "-"):
                rows.append((_("the object"), _("{item} is taken off with it: it stays in the PFD model, free, to mount again.").format(item=item)))
        if ln.get("typical"):
            rows.append((_("instances"), _("Every instance of {typical} follows at the Load.").format(typical=ln["typical"])))
        body = "".join(f"<tr><td class='k'>{E(a)}</td><td>{E(b)}</td></tr>" for a, b in rows)
        hid = (f"<input type='hidden' name='line' value='{E(line)}'><input type='hidden' name='k' value='{k}'><input type='hidden' name='op' value='{E(op)}'>"
               f"<input type='hidden' name='confirm' value='1'>" + (f"<input type='hidden' name='_ret' value='{E(ret)}'>" if ret else "")
               + (f"<input type='hidden' name='_next' value='{E(nxt)}'>" if nxt else ""))
        button = _("Disconnect") if op == "unline" else _("Delete tap")
        return (out + f"<p>{E(title)}</p><table class='nodt'>{body}</table>"
                f"<form class='inline' method='post' action='/line/element' style='margin-top:12px'>{hid}<button class='btn del'>{E(button)}</button></form> "
                f"<a class='btn sec' href='{E(back)}'>{E(_('Cancel'))}</a>")

    def _line_picker(self, models: Models, rec: dict, action: str, field: str, ret: str = "", nxt: str = "") -> tuple[str, str]:
        """0.13.7: nobody remembers the tags. At the fields 'inline' and 'taps' of a line a button opens a small window
        (<dialog>) with the objects that are still free — in-line objects on no line; instruments, caps and valves on nothing
        for a tap — and one click puts the chosen one on this line (saved and loaded). (button html, dialog html)"""
        g = self._guide(models)
        from .. import piping_order as po
        db_cat = models.db.catalog
        did = f"pick-{field}"
        hidden = f"<input type='hidden' name='line' value='{E(action)}'>"
        hidden += (f"<input type='hidden' name='_ret' value='{E(ret)}'>" if ret else "") + (f"<input type='hidden' name='_next' value='{E(nxt)}'>" if nxt else "")
        hidden += f"<input type='hidden' name='pos' value='' data-pos='{did}-pos'>"          # 0.15.23: after… (the menu on top, copied at submit)
        labs = po.labels(rec)
        pos_menu = (f"<p><label class='k' for='{did}-pos'>{E(_('after…'))}</label> <select id='{did}-pos'>"
                    f"<option value='-1'>{E(_('at the start, right after {ref}').format(ref=rec.get('from') or 'from'))}</option>"
                    + "".join(f"<option value='{k}'>{E(_('after {what}').format(what=lab))}</option>" for k, lab in enumerate(labs))
                    + f"<option value='' selected>{E(_('at the end, right before {ref}').format(ref=rec.get('to') or 'to'))}</option></select></p>")
        if field == "inline":
            cands = g.inline_candidates(rec)
            rows = [[Raw(f"<span class='tag'>{E(c['tag'])}</span>"), c["item"], c["cls"], c["unit"]] for c in cands]
            links = [f"<form method='post' action='/connections/inline'>{hidden}<input type='hidden' name='tag' value='{E(c['tag'])}'>"
                     f"<button class='btn'>{E(_('add in-line'))}</button></form>" for c in cands]
            head = [_("tag"), _("item"), _("class"), _("unit")]
            label, title = _("+ in-line object…"), _("In-line objects on no line yet")
            note = _("The object goes where 'after…' says (at the end by default), then ↑ ↓ in the table Along the line move it. "
                     "What you typed in the form and did not save is lost: save first.")
            empty = _("Every valve and in-line instrument is already on a line or mounted. Add the object in the PFD model first.")
            extra = ""
        else:
            hidden += f"<input type='hidden' name='tap_role' value='' data-copy='{did}-role'>"      # 0.16.40 (issue #5): the menu below
            cands = g.tap_candidates(rec)
            open_taps = [t.get("name") for t in rec.get("taps") or [] if isinstance(t, dict) and t.get("name") and str(t.get("item") or "").strip() in ("", "-")]
            rows = [[Raw(f"<span class='tag'>{E(c['tag'])}</span>"), c["item"], c["cls"], c["kind"], c["unit"]] for c in cands]
            links = []
            for c in cands:
                item = f"<input type='hidden' name='tag' value='{E(c['tag'])}'>"
                links.append(f"<form method='post' action='/connections/tap' class='inline'>{hidden}{item}<button class='btn'>{E(_('new tap'))}</button></form>"
                             + "".join(f" <form method='post' action='/connections/tap' class='inline'>{hidden}{item}<input type='hidden' name='tap' value='{E(t)}'>"
                                       f"<button class='btn sec'>{E(_('on {tap}').format(tap=t))}</button></form>" for t in open_taps))
            head = [_("tag"), _("item"), _("class"), _("kind"), _("unit")]
            from ..piping import TAP_END_ROLES                  # 0.16.40 (issue #5): the role of the tap, as tap_role of the operation mount
            pos_menu += (f"<p><label class='k' for='{did}-role'>{E(_('role of the tap'))}</label> <select id='{did}-role'>"
                         f"<option value='' selected>{E(_('— (an instrument, a cap: given by the object)'))}</option>"
                         + "".join(f"<option value='{r}'>{E(r)}</option>" for r in TAP_END_ROLES)
                         + f"</select> <span class='help'>{E(_('a drain, vent, sampling or flush valve: the line ends in it, the Check does not ask to put it in the line'))}</span></p>")
            label, title = _("+ tap with an object…"), _("Objects that can go on a tap of this line")
            note = _("A new tap of the line is made with the object on it (its name T1, T2… comes with the Load) where 'after…' says (at the end by default), "
                     "or the object goes on an open tap. Then ↑ ↓ in the table Along the line. What you typed in the form and did not save is lost: save first.")
            note += " " + _("A tap is a branch: a valve on it (a drain, a vent, a sampling point: {classes}) is not crossed by the line. "
                            "To put a valve, a check valve, a sight glass or a flow element in the line use + in-line object….").format(
                classes=", ".join(db_cat.get("tap_valve_classes", [])))
            empty = _("Every instrument, cap and valve is already on a nozzle, a tap or a line. Add the object in the PFD model first.")
            extra = (f"<form method='post' action='/connections/tap' style='margin-top:10px'>{hidden}<input type='hidden' name='tag' value=''>"
                     f"<button class='btn sec'>{E(_('+ empty tap (to be closed by a cap or used later)'))}</button></form>")
        if rec.get("number") in (None, "") and not rec.get("typical"):       # a line of a typical is read from the files: no number needed
            return f"<p class='help'>{E(_('Load the piping model to add objects from a list (the line has no number yet).'))}</p>", ""
        body = self.table(did + "-t", head, rows, links) if rows else f"<p class='help'>{E(empty)}</p>"
        btn = (f"<p style='margin:4px 0 12px'><button type='button' class='btn sec' onclick=\"document.getElementById('{did}').showModal()\">{E(label)}</button> "
               f"<span class='help'>{E(_('{n} free').format(n=len(cands)))}</span></p>")
        dlg = (f"<dialog id='{did}' class='picker'><form method='dialog' style='float:right'><button class='btn sec'>{E(_('close'))}</button></form>"
               f"<h3>{E(title)}</h3><p class='help'>{E(note)}</p>{pos_menu}{body}{extra}</dialog>")
        return btn, dlg

    CAP_TYPES = ("cap", "plug", "blind flange")

    @staticmethod
    def cap_type_for(connection: str) -> str:
        """0.15.12: what closes a nozzle by its connection: a blind flange on a flange, a plug in a thread, else a cap."""
        c = (connection or "").lower()
        return "blind flange" if "flange" in c else ("plug" if "thread" in c else "cap")

    def _host_nozzle(self, models: Models, st: dict) -> tuple:
        """0.15.12: (owner record, item record, component record) in the PFD model file of the nozzle `st` (guided start)."""
        pfd = models.files["pfd"].data
        if st.get("typical"):
            from ..ops.guided import ConnectGuide
            typ = next((x for x in pfd.get("typicals", []) or [] if x.get("code") == st["typical"]), None)
            item = next((s for s in (typ or {}).get("sub", []) or [] if s.get("role") == st["role"]), None)
            comps = ConnectGuide.typ_components(typ, item) if item else []
        else:
            eid = models.db.scalar("SELECT equipment_id FROM sub_equipment WHERE id = ?", (st["sid"],))
            typ = next((x for x in pfd.get("equipment", []) or [] if str(x.get("id")) == str(eid)), None)
            if typ is not None and typ.get("typical"):
                raise ValueError(_("{tag} is an object of an instance of typical {code}: add the cap in the typical").format(tag=st["tag"], code=typ["typical"]))
            item = next((s for s in (typ or {}).get("sub", []) or [] if str(s.get("tag") or "") == st["tag"]), None)
            comps = (item or {}).get("components") or []
        if typ is None or item is None:
            raise ValueError(_("{ref}: the item is not in the PFD model file — Load the PFD model first").format(ref=st["ref"]))
        comp = next((c for c in comps if isinstance(c, dict) and c.get("name") == st["nozzle"]), {})
        return typ, item, comp

    def typical_port_page(self, db, q: dict) -> str:
        """0.15.38: /typical-port?from=TYPICAL.role:N3 — the nozzle of an object of a typical goes out of the typical: a port with
        its line (inside), in one step. Code, direction, kind, service and DN proposed from the nozzle; everything can be changed."""
        models = Models(db)
        ref = (q.get("from", [""])[0] or "").strip()
        back = q.get("back", ["/model/pfd/typicals"])[0] or "/model/pfd/typicals"
        if not back.startswith("/"):
            back = "/model/pfd/typicals"
        out = [f"<p><a href='{E(back)}'>&larr; {_('back')}</a></p>"]
        if q.get("error", [None])[0]:
            out.append(f"<div class='banner'>{E(q['error'][0])}</div>")
        try:
            st = self._guide(models).start(ref)
            if not st.get("typical") or st.get("port"):
                raise ValueError(_("{ref} is not a nozzle of an object of a typical").format(ref=ref))
        except (KeyError, ValueError) as e:
            return "".join(out) + f"<div class='banner'>{E(str(e.args[0] if e.args else e))}</div>"
        typ = next((t for t in models.files["pfd"].data.get("typicals", []) or [] if t.get("code") == st["typical"]), {})
        p = self.port_proposal(db, typ, st)
        dirs = "".join(f"<option{' selected' if d == p['direction'] else ''}>{d}</option>" for d in tables.PORT_DIRS)
        kinds = "".join(f"<option{' selected' if k == p['kind'] else ''}>{k}</option>" for k in ("process", "utility"))
        out.append(f"<h2>{E(_('{ref} goes out of the typical {code}').format(ref=st['ref'], code=st['typical']))}</h2>")
        out.append(self._existing_ports(models, typ, st, back))       # 0.15.54: the ports the typical has, first
        out.append(f"<h3>{E(_('A new port'))}</h3>")
        out.append(f"<p class='help'>{E(_('A port is added to the typical and a line of the typical joins it to this nozzle. On every instance the port is then the point where the line of the plant arrives (Connect from the port). Service and DN are proposals: change them or leave them empty.'))}</p>")
        out.append(f"<form method='post' action='/typical-port'><input type='hidden' name='from' value='{E(st['ref'])}'><input type='hidden' name='back' value='{E(back)}'>"
                   f"<label>{E(_('code'))}</label><input name='code' value='{E(p['code'])}' style='text-transform:uppercase'>"
                   f"<label>{E(_('direction'))}</label><select name='direction'>{dirs}</select>"
                   f"<label>{E(_('name'))}</label><input name='name' value='{E(p['name'])}'>"
                   f"<label>{E(_('kind'))}</label><select name='kind'>{kinds}</select>"
                   f"<label>{E(_('service'))}</label><input name='service' value='{E(p['service'])}'>"
                   f"<label>DN</label><input name='size' value='{E(p['size'])}'>"
                   f"<p><button class='btn'>{E(_('Make the port and its line'))}</button></p></form>")
        return "".join(out)

    def _existing_ports(self, models: Models, typ: dict, st: dict, back: str) -> str:
        """0.15.54 (seen on a pilot project: no list of the available ports when connecting to a port):
        the process / utility ports the typical already has, with what joins them inside; a port the nozzle can take (its
        direction fits, nothing inside yet) has a button that only makes the line."""
        ports = [p for p in typ.get("ports", []) or [] if isinstance(p, dict) and p.get("kind", "process") in ("process", "utility")]
        if not ports:
            return f"<p class='help'>{E(_('The typical has no process or utility port yet.'))}</p>"
        inside = {}
        for ln in models.files["piping"].data.get("lines", []) or []:
            if isinstance(ln, dict) and ln.get("typical") == typ.get("code"):
                for side in ("from", "to"):
                    v = str(ln.get(side) or "")
                    if v.startswith("port:"):
                        other = ln.get("to" if side == "from" else "from")
                        inside.setdefault(v[5:], []).append(f"{ln.get('local') or _('line')} → {other}")
        ndir = st.get("direction")
        ok_dirs = {"in": ("in", "bidir"), "out": ("out", "bidir")}.get(ndir, ("in", "out", "bidir"))
        rows = []
        for p in ports:
            code, pdir = p.get("code"), p.get("direction") or "in"
            joined = inside.get(code)
            if joined:
                act = f"<span class='help'>{E(_('already joined inside: {what}').format(what='; '.join(joined)))}</span>"
            elif pdir not in ok_dirs:
                act = f"<span class='help'>{E(_('direction {port} does not fit a nozzle {nozzle}').format(port=pdir, nozzle=ndir or '—'))}</span>"
            else:
                act = (f"<form class='inline' method='post' action='/typical-port'><input type='hidden' name='from' value='{E(st['ref'])}'>"
                       f"<input type='hidden' name='back' value='{E(back)}'><input type='hidden' name='existing' value='{E(code)}'>"
                       f"<button class='btn'>{E(_('Join to {port}').format(port=code))}</button></form>")
            rows.append(f"<tr><td><b>{E(code)}</b></td><td>{E(pdir)}</td><td>{E(p.get('name') or '')}</td><td>{E(p.get('service') or '')}</td>"
                        f"<td>{E(str(p.get('size') or ''))}</td><td>{act}</td></tr>")
        return (f"<h3>{E(_('A port the typical has'))}</h3><div class='wrap'><table class='nodt'><thead><tr><th>{E(_('code'))}</th><th>{E(_('direction'))}</th>"
                f"<th>{E(_('name'))}</th><th>{E(_('service'))}</th><th>DN</th><th></th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>")

    @staticmethod
    def port_proposal(db, typ: dict, st: dict) -> dict:
        """0.15.38: what the port of a nozzle is proposed to be: its code from the role of the nozzle (free in the typical), its direction
        from the nozzle's, the service the role suggests (kind utility for a utility service), the DN of the nozzle."""
        import re as re_
        from ..ops import connections as cn
        from .. import piping as pp
        taken = {x.get("code") for x in typ.get("ports", []) or [] if isinstance(x, dict)}
        base = re_.sub(r"[^A-Z0-9_]", "_", str(st.get("nrole") or st.get("nozzle") or "PORT").upper()).strip("_") or "PORT"
        if not re_.match(r"^[A-Z]", base):
            base = "P_" + base
        code, k = base, 2
        while code in taken:
            code, k = f"{base}_{k}", k + 1
        svc = cn._hint(db, st.get("nrole")) or ""
        group = db.scalar("SELECT grp FROM line_service WHERE code = ?", (svc,)) if svc else None
        kind = "utility" if group in getattr(pp, "UTILITY_GROUPS", ()) else "process"
        return {"code": code, "direction": st.get("direction") if st.get("direction") in ("in", "out", "bidir") else "bidir",
                "name": str(st.get("nrole") or st.get("nozzle") or code).replace("_", " "), "kind": kind, "service": svc,
                "size": "" if st.get("size") in (None, "") else str(st["size"])}

    def cap_page(self, db, q: dict) -> str:
        """0.15.12: /cap?from=TAG:N10 — close a free nozzle with a cap: the type proposed from its connection, one button."""
        models = Models(db)
        ref = (q.get("from", [""])[0] or "").strip()
        back = q.get("back", ["/connections"])[0] or "/connections"
        if not back.startswith("/"):
            back = "/connections"
        out = [f"<p><a href='{E(back)}'>&larr; {_('back')}</a></p>"]
        if q.get("error", [None])[0]:
            out.append(f"<div class='banner'>{E(q['error'][0])}</div>")
        try:
            st = self._guide(models).start(ref)
            _owner, item, comp = self._host_nozzle(models, st)
        except (KeyError, ValueError) as e:
            return "".join(out) + f"<div class='banner'>{E(str(e.args[0] if e.args else e))}</div>"
        a = comp.get("attrs") if isinstance(comp.get("attrs"), dict) else {}
        size = a.get("size")
        size = f"DN{size[0]}" if isinstance(size, list) and size else (f"DN{size}" if size else "—")
        conn = str(a.get("connection") or "")
        pick = self.cap_type_for(conn)
        opts = "".join(f"<option{' selected' if v == pick else ''}>{E(v)}</option>" for v in self.CAP_TYPES)
        out.append(f"<h2>{E(_('Close {ref} with a cap').format(ref=st['ref']))}</h2>")
        out.append(f"<p>{E(_('object'))}: <span class='tag'>{E(st['tag'])}</span> {E(st['item'])} — {E(_('nozzle'))} {E(st['nozzle'])} {E(st['nrole'])} — "
                   f"{E(size)} {E(conn)}</p>")
        out.append(f"<p class='help'>{E(_('The cap is an accessory: an item of class CAP with its own tag, mounted on the nozzle (the nozzle is no longer an orphan). It is never in the equipment list; it is in the accessories list. Size and connection come from the nozzle.'))}</p>")
        out.append(f"<form method='post' action='/connections/cap'><input type='hidden' name='guide' value='{E(st['ref'])}'>"
                   f"<input type='hidden' name='back' value='{E(back)}'><label>{E(_('type'))}</label><select name='type'>{opts}</select> "
                   f"<button class='btn'>{E(_('Add the cap'))}</button></form>")
        return "".join(out)

    def connect_page(self, db, q: dict) -> str:
        """0.13.5: /connect?from=TAG:N1 — the start on the left, what it can be joined to on the right."""
        models = Models(db)
        g = self._guide(models)
        ref = (q.get("from", [""])[0] or "").strip()
        back = q.get("back", ["/connections"])[0] or "/connections"
        if not back.startswith("/"):
            back = "/connections"
        out = [f"<p><a href='{E(back)}'>&larr; {_('back')}</a></p>"]
        if q.get("error", [None])[0]:
            out.append(f"<div class='banner'>{E(q['error'][0])}</div>")
        try:
            st = g.start(ref)
        except (KeyError, ValueError) as e:
            return "".join(out) + f"<div class='banner'>{E(str(e.args[0] if e.args else e))}</div>"
        mount = bool(q.get("mount", [None])[0])
        every = bool(q.get("all", [None])[0]) and not mount           # 0.15.22: the three ways from a free nozzle on one page
        dirs = {"in": _("inlet"), "out": _("outlet"), "bidir": _("both ways")}
        facts = [(_("object"), f"<span class='tag'>{E(st['tag'])}</span> {E(st['item'])} ({E(str(st['cls']))})"),
                 (_("port") if st.get("port") else _("nozzle"), E(f"{st['nozzle']} {st['nrole']}".strip())),
                 (_("direction"), E(str(dirs.get(st["direction"] or "bidir", st["direction"])))),
                 (_("size"), E(f"DN{st['size']}" if st.get("size") else "—")),
                 (_("equipment / unit"), E(f"{st['equipment']} {st['unit']}".strip()))]
        left = (f"<div class='startbox'><div class='k'>{E(_('start'))}</div>"
                + "".join(f"<div><span class='k'>{E(k)}</span><br>{v}</div>" for k, v in facts) + "</div>")
        hidden = f"<input type='hidden' name='back' value='{E(back)}'><input type='hidden' name='guide' value='{E(st['ref'])}'>"
        if every:
            return "".join(out) + self._connect_all(g, st, back, hidden, left)
        if mount:
            cands = g.mountable(st)
            rows, links = [], []
            for c in cands:
                rows.append([Raw(f"<span class='tag'>{E(c['tag'])}</span>"), c["item"], c["cls"], c["kind"], c["equipment"], c["unit"]])
                links.append(f"<form method='post' action='/connections/mount'>{hidden}<input type='hidden' name='item' value='{E(c['tag'])}'>"
                             f"<button class='btn'>{E(_('mount here'))}</button></form>")
            right = (self.table("cands", [_("tag"), _("item"), _("class"), _("kind"), _("equipment"), _("unit")], rows, links, keep_filters=False) if rows
                     else f"<p class='help'>{E(_('Nothing to mount: every instrument, cap and valve is already on a nozzle, a tap or a line. Add the object in the PFD model first.'))}</p>")
            title = _("Mount on {ref}").format(ref=st["ref"])
            note = _("The object is bolted on this nozzle: no line is made. Its other side stays free for a line (the outlet of a bottom valve).")
        else:
            cands = g.candidates(st)
            opened = g.open_lines(st)                            # 0.13.11: lines left with an open end by a deleted object
            if opened:
                orow = []
                for o in opened:
                    way = _("{other} → here").format(other=o["other"]) if o["side"] == "to" else _("here → {other}").format(other=o["other"])
                    orow.append([o["label"], way, o["service"], f"DN{o['dn']}" if o["dn"] else "",
                                 Raw(f"<form method='post' action='/connections/attach' class='inline'>{hidden}<input type='hidden' name='line' value='{o['index']}'>"
                                     f"<input type='hidden' name='side' value='{o['side']}'><button class='btn'>{E(_('attach this line here'))}</button></form>")])
                out.append(f"<div class='card'><b>{E(_('Lines with an open end'))}</b> <span class='help'>{E(_('the object they ended at was deleted: attach one here and it keeps its number, class and DN'))}</span>"
                           + self.table("openl", [_("line"), _("runs"), _("service"), _("DN"), ""], orow) + "</div>")
            rows = []
            for c in cands:
                btns = "".join(
                    f"<form method='post' action='/connections/connect' class='inline'>{hidden}<input type='hidden' name='load' value='1'>"
                    f"<input type='hidden' name='from' value='{E(e['from'])}'><input type='hidden' name='to' value='{E(e['to'])}'>"
                    f"<button class='btn{'' if not e['note'] else ' sec'}' title='{E(e['from'] + ' → ' + e['to'] + (' — ' + e['note'] if e['note'] else ''))}'>{E(e['label'])}</button></form> "
                    for e in c["ends"])
                rows.append([Raw(f"<span class='tag'>{E(c['tag'])}</span>"), c["item"], c["cls"], c["equipment"], c["unit"], Raw(btns)])
            right = (self.table("cands", [_("tag"), _("item"), _("class"), _("equipment"), _("unit"), _("nozzle — click to connect")], rows, keep_filters=False) if rows
                     else f"<p class='help'>{E(_('No free nozzle to join it to: the inlets and outlets of the other objects are all on a line (or the objects have no nozzles yet: add them in the item form).'))}</p>")
            title = _("Connect {ref}").format(ref=st["ref"])
            note = _("Choose the object, then its nozzle: the line is made, the piping model is loaded and its form opens (service, class, DN). "
                     "The in-line objects (valves, flow meters) are added afterwards, in the form of the line. A grey button means a tee is made.")
            if st.get("state", {}).get("state") == "line":
                note = _("This outlet already feeds line {n}: a tee is placed on it and the new line starts from the tee.").format(n=st["state"]["line"]) + " " + note
        return ("".join(out) + f"<h2>{E(title)}</h2><p class='help'>{E(note)}</p>"
                f"<div style='display:flex;gap:24px;align-items:flex-start;flex-wrap:wrap'><div style='min-width:260px'>{left}</div>"
                f"<div style='flex:1;min-width:420px'>{right}</div></div>")

    def _connect_all(self, g, st: dict, back: str, hidden: str, left: str) -> str:
        """0.15.22 (point 11): from a free nozzle of the nozzle page, on one page and each with a filter: the objects to mount on it
        (the usual ones for its role first, the others with 'show all' — the same logic as Mount… of the object, ConnectGuide.fits),
        the lines with an open end (only those), a new line to another free nozzle or to a battery limit.
        No new tee from here: to branch from a line that is already there, the Connect of before (link)."""
        typ = st.get("typical")
        parts = []
        if st["rank"] not in ("mount", "none"):
            rows = []
            for o in g.mountable_rows(st):
                if typ:
                    form = (f"<form method='post' action='/connections/mount-typ' class='inline'><input type='hidden' name='back' value='{E(back)}'>"
                            f"<input type='hidden' name='typical' value='{E(typ)}'><input type='hidden' name='item' value='{E(o['tag'].split('.', 1)[-1])}'>"
                            f"<input type='hidden' name='on' value='{E(st['role'] + ':' + st['nozzle'])}'><button class='btn'>{E(_('mount here'))}</button></form>")
                else:
                    form = (f"<form method='post' action='/connections/mount' class='inline'>{hidden}<input type='hidden' name='item' value='{E(o['tag'])}'>"
                            f"<button class='btn'>{E(_('mount here'))}</button></form>")
                rows.append(chooser.Row(o["tag"], [o["tag"], o["item"], o["cls"], o["kind"], o["equipment"], o["unit"]], form=form, more=not o["pertinent"]))
            parts.append(f"<div class='card chooser'><h3>{E(_('Mount an object on it'))}</h3><p class='help'>{E(_('Instruments, caps and valves on nothing yet: those that go on a nozzle of this role first (a TT on a thermowell), the others with show all. The object is bolted on the nozzle: no line.'))}</p>"
                         + chooser.body("cmount", [_("tag"), _("item"), _("class"), _("kind"), _("equipment"), _("unit")], rows,
                                        empty=_("Nothing to mount: every instrument, cap and valve is already on a nozzle, a tap or a line. Add the object in the PFD model first.")) + "</div>")
        if st["rank"] != "tap":
            orow = []
            for o in g.open_lines(st):
                way = _("{other} → here").format(other=o["other"]) if o["side"] == "to" else _("here → {other}").format(other=o["other"])
                orow.append([o["label"], way, o["service"], f"DN{o['dn']}" if o["dn"] else "",
                             Raw(f"<form method='post' action='/connections/attach' class='inline'>{hidden}<input type='hidden' name='line' value='{o['index']}'>"
                                 f"<input type='hidden' name='side' value='{o['side']}'><button class='btn'>{E(_('attach this line here'))}</button></form>")])
            parts.append(f"<div class='card'><h3>{E(_('Lines with an open end'))}</h3><p class='help'>{E(_('the object they ended at was deleted: attach one here and it keeps its number, class and DN'))}</p>"
                         + (self.table("openl", [_("line"), _("runs"), _("service"), _("DN"), ""], orow, keep_filters=False) if orow
                            else f"<p class='help'>{E(_('No line with an open end that fits this nozzle.'))}</p>") + "</div>")
            rows = []
            for c in g.candidates(st):
                ends = [e for e in c["ends"] if not e["note"]]                # no new tee from here
                if not ends:
                    continue
                btns = "".join(
                    f"<form method='post' action='/connections/connect' class='inline'>{hidden}<input type='hidden' name='load' value='1'>"
                    f"<input type='hidden' name='from' value='{E(e['from'])}'><input type='hidden' name='to' value='{E(e['to'])}'>"
                    f"<button class='btn' title='{E(e['from'] + ' → ' + e['to'])}'>{E(e['label'])}</button></form> " for e in ends)
                rows.append([Raw(f"<span class='tag'>{E(c['tag'])}</span>"), c["item"], c["cls"], c["equipment"], c["unit"], Raw(btns)])
            tee = f"/connect?from={quote(st['ref'], safe='')}&back={quote(back, safe='')}"
            parts.append(f"<div class='card'><h3>{E(_('A new line from this nozzle'))}</h3><p class='help'>{E(_('To a free nozzle of another object or to a battery limit: the line is made, the piping model is loaded and its form opens.'))} "
                         f"<a href='{E(tee)}'>{E(_('To branch from a line that is already there (a tee): the Connect with tees…'))}</a></p>"
                         + (self.table("cands", [_("tag"), _("item"), _("class"), _("equipment"), _("unit"), _("nozzle — click to connect")], rows, keep_filters=False) if rows
                            else f"<p class='help'>{E(_('No free nozzle to join it to: the inlets and outlets of the other objects are all on a line (or the objects have no nozzles yet: add them in the item form).'))}</p>")
                         + "</div>")
        title = _("Connect {ref}").format(ref=st["ref"])
        return (f"<h2>{E(title)}</h2><p class='help'>{E(_('Three ways from this nozzle: mount an object on it, attach a line left open, or start a new line. Each table has its filter.'))}</p>"
                f"<div style='display:flex;gap:24px;align-items:flex-start;flex-wrap:wrap'><div style='min-width:260px'>{left}</div>"
                f"<div style='flex:1;min-width:420px'>{''.join(parts)}</div></div>")

    def _end_datalists(self, models: Models) -> str:
        """0.15.57 (point 54): the datalists of the ends of a line — 'dl-ends-plant' (nozzles, terminals, ports of the instances)
        and 'dl-ends-typ-<CODE>' for every typical (its roles and ports); static/lineends.js gives the fields the one of the typical
        chosen in the form."""
        def dl(lid, cands):
            opts = "".join(f"<option value='{E(val)}'>{E(lab)}</option>" for val, lab in cands)
            return f"<datalist id='{E(lid)}'>{opts}</datalist>"
        out = [dl("dl-ends-plant", self._nozzle_candidates(models, {}))]
        for t in models.files["pfd"].section("typicals"):
            code = str(t.get("code") or "")
            if code:
                out.append(dl(f"dl-ends-typ-{code}", self._nozzle_candidates(models, {"typical": code})))
        return "".join(out)

    def _nozzle_candidates(self, models: Models, rec: dict) -> list[tuple[str, str]]:
        """Datalist of the ends a line may have: nozzles TAG:name (role), terminals, ports of the instances; in a typical, its roles."""
        db, out = models.db, []
        typ = rec.get("typical")
        if typ:
            for r in db.rows("SELECT se.role, co.name, co.role AS crole FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id "
                             "JOIN component co ON co.sub_equipment_id = se.id WHERE e.typical_code = ? AND se.status = 'active' AND co.kind = 'nozzle' "
                             "AND e.id = (SELECT MIN(id) FROM equipment WHERE typical_code = ? AND status = 'active') ORDER BY se.role, co.name", (typ, typ)):
                out.append((f"{typ}.{r['role']}:{r['name']}", f"{typ}.{r['role']}:{r['name']} ({r['crole'] or ''})"))
            if not out:                                   # 0.15.57: a typical without instances yet: from the model file
                for t in models.files["pfd"].section("typicals"):
                    if str(t.get("code") or "") == typ:
                        for o in t.get("sub") or []:
                            for c in o.get("components") or [] if isinstance(o, dict) else []:
                                if isinstance(c, dict) and c.get("name") and o.get("role") and (c.get("kind") or "nozzle") == "nozzle":
                                    out.append((f"{typ}.{o['role']}:{c['name']}", f"{typ}.{o['role']}:{c['name']} ({c.get('role') or ''})"))
            for r in db.rows("SELECT code, name FROM typical_port WHERE typical_code = ? ORDER BY sort", (typ,)):
                out.append((f"port:{r['code']}", f"port:{r['code']} — {r['name']}"))
            return out
        for r in db.rows("SELECT t.tag15p, co.name, co.role, se.name AS item FROM component co JOIN sub_equipment se ON se.id = co.sub_equipment_id "
                         "JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
                         "WHERE co.kind = 'nozzle' AND se.status = 'active' AND e.status = 'active' ORDER BY t.tag15p, co.name"):
            out.append((f"{r['tag15p']}:{r['name']}", f"{r['tag15p']}:{r['name']} — {r['item']} ({r['role'] or ''})"))
        for r in db.rows("SELECT code, name FROM terminal ORDER BY code"):
            out.append((r["code"], f"{r['code']} — {r['name']}"))
        for r in db.rows("SELECT e.id, e.name, p.code FROM equipment e JOIN typical_port p ON p.typical_code = e.typical_code "
                         "WHERE e.status = 'active' ORDER BY e.id, p.sort"):
            out.append((f"{r['id']}:{r['code']}", f"{r['id']}:{r['code']} — #{r['id']} {r['name']}"))
        return out

    @staticmethod
    def _in_header(models: Models, rec: dict) -> bool:
        """0.17.2 (issue #41): the line runs through a tee (N1 / N2 of a TEE): part of a header."""
        tees = {r["tag15p"] for r in models.db.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                                                     "WHERE se.class_code = 'TEE' AND se.status = 'active'")}
        return any(str(rec.get(side) or "").rpartition(":")[0] in tees and str(rec.get(side) or "").endswith((":N1", ":N2")) for side in ("from", "to"))

    def _line_values_table(self, models: Models, rec: dict) -> str:
        """Cases x properties of a line: inputs named lv:<case>:<property>; status and source shown (0.11, D4)."""
        from .. import piping
        db = models.db
        cases = [c["code"] for c in models.files["bal"].data.get("cases", [])]
        props = [p for p in piping.LINE_PROPS]
        uoms = {r["code"]: r["uom"] for r in db.rows("SELECT code, uom FROM stream_property")}
        vals = rec.get("values") or {}
        if not cases:
            return f"<div class='help'>{E(_('No operating cases yet: define them in the balance model.'))}</div>"
        head = "".join(f"<th>{E(p)}<br><span class='k'>{E(uoms.get(p, ''))}</span></th>" for p in props)
        rows = []
        for case in cases:
            cells = []
            for p in props:
                spec = (vals.get(case) or {}).get(p)
                value, status, source = "", "", ""
                if isinstance(spec, (list, tuple)):
                    value = "" if spec[0] is None else str(spec[0])
                    status = spec[2] if len(spec) > 2 and spec[2] else "manual"
                    source = spec[3] if len(spec) > 3 and spec[3] else ""
                elif spec not in (None, ""):
                    value, status = str(spec), "manual"
                color = " style='color:#e08a00'" if status == "suggested" else (" style='color:#7a3fb0;font-style:italic'" if status == "proposed" else "")
                title = f" title='{E(status)}{(': ' + E(source)) if source else ''}'" if status else ""
                cells.append(f"<td><input type='text' name='lv:{E(case)}:{E(p)}' value='{E(value)}' style='width:90px'{color}{title}></td>")
            rows.append(f"<tr><td><b>{E(case)}</b></td>{''.join(cells)}</tr>")
        proposed = any(isinstance(s, (list, tuple)) and len(s) > 2 and s[2] == "proposed" for c in vals.values() for s in (c or {}).values())
        ok = (f"<label><input type='checkbox' name='lv_confirm'> {E(_('Confirm the values proposed by an AI (purple): they become yours'))}</label>"
              if proposed else "")                                          # 0.16.1 (D4)
        return (f"<div class='wrap'><table><thead><tr><th>{E(_('case'))}</th>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>{ok}"
                f"<div class='help'>{E(_('Orange: suggested by the balance (rewritten at every Load). A value you type becomes manual and is kept; the check warns when it drifts more than 5 % from the suggestion. Empty a manual value to go back to the suggestion. Purple: proposed by an AI, until you confirm it.'))}</div>")

    def component_form(self, models: Models, item: dict, comp: dict, action: str, back: str, errors=()) -> str:
        """Edit form of one component (nozzle, shaft, …): identity fields + the attribute table of its kind."""
        ccat = tables.ComponentCatalog(models.db)
        kind = comp.get("kind", "nozzle")
        roles = ccat.roles_for(item.get("class", ""), tables.variant_text(item.get("attrs")))
        out = [f"<p><a href='{back}'>&larr; {_('back to the tagged item')}</a> · <span class='k'>{E(item.get('class', ''))} {E(item.get('name', ''))}</span></p>"]
        if errors:
            out.append("<div class='banner'>" + "<br>".join(E(e) for e in errors) + "</div>")
        out.append(f"<form method='post' action='{action}'>")
        out.append(f"<label>{_('name')} *</label><input type='text' name='name' value='{E(comp.get('name', ''))}'>")
        out.append(f"<label>{_('kind')}</label>" + tables._sel("kind", tables.KINDS, kind) + f"<div class='help'>{E(_('changing the kind changes the attribute table: save, then edit again'))}</div>")
        dl = "".join(f"<option value='{E(code)}'>{E(ct('comp_role', code, name))} ({lvl})</option>" for code, name, lvl in roles)
        out.append(f"<label>{_('role')}</label><input type='text' name='role' value='{E(comp.get('role', ''))}' list='dlrole'><datalist id='dlrole'>{dl}</datalist>")
        out.append(f"<label>{_('direction')}</label>" + tables._sel("direction", tables.DIRS, comp.get("direction", "")))
        out.append(f"<label>{_('description')}</label><input type='text' name='description' value='{E(comp.get('description', ''))}'>")
        out.append(f"<h2>{_('Attributes')} <span class='k'>{E(kind)}</span></h2>")
        out.append(tables.attrs_table(ccat, kind, comp.get("attrs"), help_section="comp_attr_help", units=units_mod.table(models.db)))
        out.append(f"<p style='margin-top:14px'><button class='btn'>{_('Save')}</button></p></form>")
        return "".join(out)

    # ------------------------------------------------------------ same as (0.11.5)
    @staticmethod
    def locate_tag(models: Models, tag: str):
        """Where the object of a 15P tag lives in the PFD model file: (section, index, child section, child index, record), or None.
        An object of an instance is found in its typical (the record of the master object)."""
        rows = models.db.rows("SELECT se.equipment_id, se.class_code, se.name, se.role, e.typical_code FROM v_tag t "
                              "JOIN sub_equipment se ON se.id = t.sub_equipment_id JOIN equipment e ON e.id = se.equipment_id "
                              "WHERE t.tag15p = ? ORDER BY se.status = 'active' DESC LIMIT 1", (tag,))
        if not rows:
            return None
        r, pfd = rows[0], models.files["pfd"].data
        if r["typical_code"]:
            for ti, t in enumerate(pfd.get("typicals", [])):
                if t.get("code") == r["typical_code"]:
                    for si, s_ in enumerate(t.get("sub", [])):
                        if s_.get("role") == r["role"]:
                            return ("typicals", ti, "tsub", si, s_)
            return None
        for pi, e in enumerate(pfd.get("equipment", [])):
            if str(e.get("id")) == str(r["equipment_id"]):
                for si, s_ in enumerate(e.get("sub", []) or []):
                    if s_.get("class") == r["class_code"] and s_.get("name") == r["name"]:
                        return ("equipment", pi, "sub", si, s_)
        return None

    @staticmethod
    def rec_tag(db, eq: dict, rec: dict) -> str | None:
        """Current 15P tag of a tagged item of the model file (None before its first Load)."""
        if eq.get("id") is None or not rec.get("name"):
            return None
        r = db.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.equipment_id = ? "
                    "AND se.class_code = ? AND se.name = ? AND se.status = 'active'", (int(eq["id"]), rec.get("class"), rec.get("name")))
        return r[0]["tag15p"] if r else None

    def _same_as_candidates(self, models: Models, rec: dict) -> list[tuple[str, str]]:
        """Masters a same_as may point to: the active items of the same class that are not copies themselves."""
        rows = models.db.rows("SELECT t.tag15p, se.name, e.name AS equipment FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                              "JOIN equipment e ON e.id = se.equipment_id WHERE se.status = 'active' AND se.class_code = ? AND se.same_as_id IS NULL "
                              "ORDER BY t.tag15p", (rec.get("class") or "",))
        return [(r["tag15p"], f"{r['tag15p']} — {r['name']} ({r['equipment']})") for r in rows if r["name"] != rec.get("name")]

    @staticmethod
    def _typ_same_as_candidates(typ: dict, rec: dict) -> list[tuple[str, str]]:
        """0.15.10: masters an object of a typical may be the same as: the objects of the typical of its class that are not copies."""
        return [(str(s.get("role")), f"{s.get('role')} — {s.get('name', '')}") for s in typ.get("sub", []) or []
                if s.get("role") and s.get("role") != rec.get("role") and s.get("class") == rec.get("class") and not s.get("same_as")]

    @staticmethod
    def _typ_same_as_box(typ: dict, rec: dict) -> str:
        """0.15.10: what a copy in a typical takes from its master — or, on a master, its copies."""
        if rec.get("same_as"):
            text = _("Same as {ref}: attributes, components (nozzles), behaviour and model come from the master at every Load PFD model; "
                     "role, name, service, connections, setpoints, alarms and thresholds are this object's. In every instance it follows the "
                     "master of the same instance.").format(ref=rec["same_as"])
            body = f"<p class='help'>{E(text)}</p>"
            return f"<div class='card'><p class='k'>{E(_('Same as'))} <b>{E(str(rec['same_as']))}</b></p>{body}</div>"
        copies = [str(s.get("role")) for s in typ.get("sub", []) or [] if rec.get("role") and s.get("same_as") == rec.get("role")]
        if not copies:
            return ""
        head = _("Copies (same as this object)")
        return f"<p class='k'>{E(head)}: " + " ".join(f"<span class='tag'>{E(c)}</span>" for c in copies) + "</p>"

    def _same_as_box(self, models: Models, eq: dict, rec: dict, action: str) -> str:
        """On a copy: the master's data, read-only, with its link and the Promote button. On a master: its copies."""
        db = models.db
        if rec.get("same_as"):
            ref = str(rec["same_as"])
            loc = self.locate_tag(models, ref)
            link = (f"<a href='/model/pfd/{loc[0]}/{loc[1]}/{loc[2]}/{loc[3]}/edit'>{E(ref)}</a>" if loc else f"<b>{E(ref)}</b>")
            mode = {"linked": _("setpoints, alarms and thresholds too (linked)")}.get(rec.get("same_as_ctrl"), _("control rows: its own"))
            out = [f"<div class='card'><p class='k'>{_('Same as')} {link} — {E(mode)}</p>",
                   f"<p class='help'>{E(_('Attributes, components, behaviour and model come from the master at every Load PFD model: edit the master, every copy follows. To change one value only, clear same_as (the item keeps a copy of the data) or duplicate the master.'))}</p>"]
            if not loc:
                out.append(f"<p class='warn'>{E(_('The master is not in the model file (removed, renamed, or not loaded yet).'))}</p>")
            else:
                m = loc[4]
                out.append("<table><tbody>" + "".join(f"<tr><td class='k'>{E(k)}</td><td>{E(tables.attr_text(v))}</td></tr>"
                                                      for k, v in (m.get("attrs") or {}).items()) + "</tbody></table>")
                comps = ", ".join(f"{c.get('name')} ({c.get('kind')})" for c in m.get("components", []) or [])
                if comps:
                    out.append(f"<p class='k'>{_('Components')}: {E(comps)}</p>")
            if action.endswith("/edit"):
                out.append(f"<form method='post' action='{action[:-5]}/promote' onsubmit=\"return confirm('{E(_('Make this item the master? The other copies will follow it; the old master becomes a copy of it.'))}')\">"
                           f"<button class='btn sec'>{_('Promote to master')}</button></form>")
            return "".join(out) + "</div>"
        tag = self.rec_tag(db, eq, rec)
        if not tag:
            return ""
        copies = [r["tag15p"] for r in db.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                                               "JOIN v_tag m ON m.sub_equipment_id = se.same_as_id WHERE m.tag15p = ? AND se.status = 'active' ORDER BY t.tag15p", (tag,))]
        btn = ""
        if action.endswith("/edit") and not eq.get("typical"):     # 0.11.8
            btn = (f"<form class='inline' method='post' action='{action[:-5]}/duplicate'><input type='hidden' name='same' value='1'>"
                   f"<button class='btn sec' title='{E(_('a new item identical to this one: same as {tag}, control rows linked').format(tag=tag))}'>{_('Duplicate as same as')}</button></form>")
        head = (f"{_('Copies (same as this item)')}: " + " ".join(f"<span class='tag'>{E(c)}</span>" for c in copies)) if copies else ""
        return f"<p class='k'>{head} {btn}</p>" if (copies or btn) else ""

    def _mount_field(self, models: Models, sec: str, prec: dict, rec: dict, action: str, v) -> tuple[str, str]:
        """0.15.22: 'mounted on' of an item, read-only: the nozzle of its
        field mounted_on, or the tap of a line that carries it (written in the piping model). Not mounted: **Mount…** opens the
        places in a table (the chooser, post mode): the usual ones first — the nozzle of the role of its class, the open taps of the
        lines of its unit — the other free ones under 'show all'. Mounted: **Disconnect**, with a page of confirmation. The value of
        the file goes back unchanged with the form (hidden)."""
        g = self._guide(models)
        typ = sec == "tsub"
        code, role, tag = (prec.get("code") if typ else None), rec.get("role"), rec.get("tag")
        where = (g.mounted_where(code=code, role=role) if typ and code and role else g.mounted_where(tag=tag) if tag else None)
        if where is None and str(v or "").strip():
            where = {"kind": "nozzle", "ref": str(v).strip()}
        if where and where["kind"] == "tap":
            shown = f"<a href='/model/piping/lines/{where['line']}/edit'>{E(where['label'])}</a>, " + E(_("tap {tap}").format(tap=where["tap"]))
        elif where:
            shown = f"<span class='tag'>{E(where['ref'])}</span>"
        else:
            shown = f"<span class='help'>{E(_('not mounted'))}</span>"
        out = (f"<input type='hidden' name='mounted_on' value='{E(str(v or ''))}'>"
               f"<div id='f-mounted_on' style='padding:4px 0'>{shown}</div>")
        ref = f"{code}.{role}" if typ else tag
        if not action.endswith("/edit") or not ref:
            return out + f"<div class='help'>{E(_('Save the item (and Load the PFD model) first: then Mount.'))}</div>", ""
        if not self._mountable_class(models, rec):
            return out, ""
        use = self._line_use(models, rec, ref, code if typ else None)       # 0.15.59 (point 56): its nozzles on lines
        if not where and use["inline"]:
            i, label = use["inline"]
            text = _("in line on {line} — take it out of the line first (Disconnect in Along the line) to mount it")
            return out + (f"<p style='margin:4px 0 12px'><a href='/model/piping/lines/{i}/edit'>{E(label)}</a> "
                          f"<span class='help'>{E(text.format(line=label))}</span></p>"), ""
        nz_all = [c for c in rec.get("components") or [] if isinstance(c, dict) and c.get("kind", "nozzle") == "nozzle" and c.get("name")]
        if not where and nz_all and len(use["ends"]) >= len(nz_all):
            text = _("every nozzle is the end of a line ({list}) — Disconnect one of them (column joined to) to mount it")
            return out + f"<p class='help' style='margin:4px 0 12px'>{E(text.format(list=', '.join(f'{k} {v[1]}' for k, v in use['ends'].items())))}</p>", ""
        if where:
            url = f"/disconnect?item={quote(ref, safe='')}&back={quote(action, safe='')}"
            from . import manoeuvres_page as mp                   # 0.15.49 (point 49b): another nozzle or a tap in one step
            more = (mp.move_link(ref, action) + " ") if not typ else ""
            return out + (f"<p style='margin:4px 0 12px'>{more}<a class='btn sec' href='{E(url)}'>{E(_('Disconnect'))}</a> "
                          f"<span class='help'>{E(_('frees the mount: the nozzle or the tap stays free, the object is to mount again'))}</span></p>"), ""
        places = g.typ_mount_places(code, role) if typ else g.mount_places(tag)
        rows = [chooser.Row(pl["value"], [pl["host"], pl["place"], pl["item"], pl["cls"], pl["equipment"], pl["unit"]],
                            form=self._mount_form(pl, ref, action, typ, code, role), more=not pl["pertinent"]) for pl in places]
        ends_note = ""
        if use["ends"]:
            ends_note = "<div class='help'>" + E(_("{list}: end of a line — the side on the host will be one of the free nozzles").format(
                list=", ".join(f"{k} ({v[1]})" for k, v in use["ends"].items()))) + "</div>"
        btn, dlg = chooser.chooser("ch-mount", _("Mount…"), _("Mount {item} on…").format(item=ref),
                                   [_("on"), _("place"), _("item"), _("class"), _("equipment"), _("unit")], rows,
                                   note=_("The usual places first: the nozzle of the role of its class (a TT on the thermowell, a level switch on the high "
                                          "or low switch nozzle) and the open taps of the lines of its unit; the other free nozzles and taps with 'show all'. "
                                          "Mounting saves and loads at once: save what you typed in the form first. Which side of the object sits on the "
                                          "nozzle is proposed from the flow (on an inlet of the host its outlet, on an outlet its inlet): change it in mounted_side."),
                                   empty=_("No free nozzle nor open tap: add one to the object that must carry it (its nozzles), or a tap on the line (+ tap with an object…)."))
        return out + btn + ends_note, dlg

    def _line_use(self, models: Models, rec: dict, ref: str | None, typical: str | None) -> dict:
        """0.15.59 (point 56): what the lines of the piping model do with this object (connections.line_use): in line, nozzles that
        are ends of lines."""
        from ..ops.connections import line_use
        if not ref:
            return {"inline": None, "ends": {}}
        comps = [c for c in rec.get("components") or [] if isinstance(c, dict) and c.get("kind", "nozzle") == "nozzle"]
        try:
            return line_use(models.files["piping"].data, comps, ref, typical)
        except Exception:          # noqa: BLE001 — a piping model in a shape not known: nothing said
            return {"inline": None, "ends": {}}

    def _mount_side_field(self, models: Models, sec: str, prec: dict, rec: dict, v) -> str:
        """0.15.55: the nozzle of a mounted object that sits on its host — a menu of its nozzles, empty = the side
        proposed from the flow (said in the first option). Only for an object mounted on a nozzle; otherwise the value of the file
        goes back unchanged."""
        nz = [c for c in rec.get("components") or [] if isinstance(c, dict) and c.get("kind", "nozzle") == "nozzle" and c.get("name")]
        keep = f"<input type='hidden' name='mounted_side' value='{E(str(v or ''))}'>"
        on = str(rec.get("mounted_on") or "").strip()
        if ":" not in on or not nz:
            return keep + f"<div class='help' style='padding:4px 0'>{E(_('only for an object mounted on a nozzle'))}</div>"
        g = self._guide(models)
        proposed = None
        try:
            if sec == "tsub" and prec.get("code") and rec.get("role"):
                proposed = g._typ_mount_side(prec["code"], rec["role"]) if not str(v or "").strip() else None
            elif rec.get("tag"):
                sid = models.db.scalar("SELECT sub_equipment_id FROM v_tag WHERE tag15p = ?", (rec["tag"],))
                proposed = models.db.scalar("SELECT mounted_side FROM sub_equipment WHERE id = ?", (sid,)) if sid and not str(v or "").strip() else None
        except Exception:          # noqa: BLE001 — the menu stays without the proposal
            proposed = None
        label = (lambda c: f"{c['name']}" + (f" {c.get('role')}" if c.get("role") else "") + (f" ({c.get('direction')})" if c.get("direction") else ""))
        typ = sec == "tsub"
        ends = self._line_use(models, rec, f"{prec.get('code')}.{rec.get('role')}" if typ else rec.get("tag"), prec.get("code") if typ else None)["ends"]
        first = _("proposed from the flow") + (f": {proposed}" if proposed else "")
        opts = f"<option value=''>{E(first)}</option>"
        for c in nz:                                   # 0.15.59 (point 56): a nozzle that is the end of a line cannot sit on the host
            if c["name"] in ends:
                opts += f"<option value='{E(c['name'])}' disabled>{E(label(c))} — {E(_('end of {line}').format(line=ends[c['name']][1]))}</option>"
            else:
                sel = " selected" if str(v or "") in (c["name"], c.get("role")) and str(v or "") else ""
                opts += f"<option value='{E(c['name'])}'{sel}>{E(label(c))}</option>"
        return f"<select id='f-mounted_side' name='mounted_side'>{opts}</select>"

    def _calc_field(self, models: Models, back: str, rec: dict, t: str, v) -> tuple[str, str]:
        """0.15.26 (point 12): the inputs of a CALC as a table — alias, kind (signal | parameter), source (choose… opens the
        sensors and CALCs in a table, the chooser), unit (the table of the units) — the output (alias, unit) and the formula in a
        big box. A CALC of before shows the text attributes 'formula' and 'inputs' here: Save moves them."""
        rows_u = units_mod.table(models.db)
        attrs = rec.get("attrs") if isinstance(rec.get("attrs"), dict) else {}

        def old(key):
            x = attrs.get(key)
            return str(x[0] if isinstance(x, list) and x else x or "")
        if t == "formula":
            text = str(v or "") or old("formula")
            note = (f"<div class='help'>{E(_('moved here from the attribute formula: Save keeps it here'))}</div>" if not v and old("formula") else "")
            return (f"<textarea id='f-formula' name='formula' rows='5' cols='60' spellcheck='false' "
                    f"style='font-family:Liberation Mono,monospace;width:100%;max-width:640px' placeholder='MO = (W_IN - W_OUT) / W_IN * 100'>{E(text)}</textarea>{note}"), ""
        if t == "calc_output":
            o = v if isinstance(v, dict) else {}
            return (f"<span style='display:inline-flex;gap:8px;align-items:center'><input name='co.alias' value='{E(o.get('alias', ''))}' placeholder='{E(_('alias'))}' style='width:140px'> "
                    f"<select name='co.uom' class='uom'>{units_mod.options(rows_u, o.get('uom'))}</select></span>"), ""
        ins = [dict(i) for i in (v if isinstance(v, list) else []) if isinstance(i, dict)]
        if not ins and old("inputs"):                      # a CALC of before: its words, to be saved
            ins = [{"alias": w if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,31}", w) else f"IN{k}", "kind": "signal", "source": w}
                   for k, w in enumerate(re.findall(r"[^\s,;]+", old("inputs")), start=1)]
        pick = ("var o=document.getElementById('calcsrc-target');if(o)o.removeAttribute('id');"
                "this.closest('tr').querySelector('input.src').id='calcsrc-target';document.getElementById('ch-calcsrc').showModal();")
        trs = []
        for k, i in enumerate(ins + [{}, {}]):
            kind = i.get("kind") or "signal"
            trs.append(f"<tr><td><input name='ci.{k}.alias' value='{E(i.get('alias', ''))}' placeholder='{E(_('alias'))}'></td>"
                       f"<td><select name='ci.{k}.kind'>" + "".join(f"<option value='{x}'{' selected' if x == kind else ''}>{E(lab)}</option>"
                                                                   for x, lab in (("signal", _("signal")), ("parameter", _("parameter")))) + "</select></td>"
                       f"<td style='white-space:nowrap'><input class='src' name='ci.{k}.source' value='{E(i.get('source', ''))}' placeholder='{E(_('tag (a signal)'))}' style='width:150px'> "
                       f"<button type='button' class='btn sec' onclick=\"{pick}\">{E(_('choose…'))}</button></td>"
                       f"<td><select name='ci.{k}.uom' class='uom'>{units_mod.options(rows_u, i.get('uom'))}</select></td>{tables._x_cell()}</tr>")
        typ_ = re.fullmatch(r"/model/pfd/typicals/\d+/tsub", back) is not None
        btn, dlg = chooser.chooser("ch-calcsrc", "", _("Source of the input: a sensor, another calculated variable or a signal of an object"),
                                   [_("source"), _("what"), _("name"), _("class"), _("equipment"), _("unit")],
                                   self._calc_sources(models, back, rec), field="calcsrc-target", mode="replace",
                                   note=(_("Click a row: it becomes the source of the input. In a typical: its signal ports first (port:CODE — every instance "
                                           "reads what reaches its own port from outside: a pressure common to every instance comes in through a port), "
                                           "then its objects by role and the signals of its objects as role:signal (every instance reads its own). "
                                           "The unit of the input must measure the same quantity as the signal (the Check warns).") if typ_ else
                                         _("Click a row: it becomes the source of the input — a tag, or TAG:signal for a signal of an object (a feedback of a "
                                           "drive). Those of the same equipment first. The unit of the input must measure the same quantity as the signal (the Check warns).")),
                                   empty=_("No sensor nor calculated variable in the project yet."))
        table = (f"<table class='edit' id='calcin'><thead><tr><th>{E(_('alias'))}</th><th>{E(_('kind'))}</th><th>{E(_('source'))}</th><th>{E(_('unit'))}</th><th></th></tr></thead>"
                 f"<tbody>{''.join(trs)}</tbody></table><p><button type='button' class='btn sec' onclick=\"addRow('calcin')\">{E(_('+ row'))}</button> "
                 f"<span class='help'>{E(_('a parameter has no source: its value goes in the thresholds of this CALC, a row of kind parameter with its alias as code (a value per state)'))}</span></p>")
        return table, dlg

    def _calc_sources(self, models: Models, back: str, rec: dict, plant: bool = False) -> list:
        """0.15.61 (point 58): the sources of an input of
        a CALC, as rows of the chooser [source, what, name, class, equipment, unit]. In a typical: every object of the typical that
        sends a measurement (its behaviour, or the default of its class: probe, calc) by role, then the signals going out of its
        objects (feedbacks of a VSD, limit switches of a valve, outputs of a package) as role:signal; the tags of the plant outside
        the typicals under 'show all' (never a tag of an instance: each instance reads its own). For an equipment: its objects first,
        then its signals as TAG:signal, then the measurements of the plant; the signals of the others under 'show all'.
        0.15.76 (point 65): in a typical the signal ports that enter it come first (port:CODE, each instance reads what
        reaches its own port from outside), and the tags of the plant are no longer offered (plant=True keeps them: the pv of a loop)."""
        m = re.fullmatch(r"/model/pfd/(equipment|typicals)/(\d+)/(sub|tsub)", back)
        if not m:
            return []
        parent = models.files["pfd"].data.get(m[1], [])
        if int(m[2]) >= len(parent):
            return []
        prec, db = parent[int(m[2])], models.db
        typ = m[3] == "tsub"
        pv = {r["code"]: bool(r["can_be_pv"]) for r in db.rows("SELECT code, can_be_pv FROM behaviour")}
        what_obj = _("object")
        rows, seen = [], set()

        def add(value, cells, more=False):
            if value and value not in seen:
                seen.add(value)
                rows.append(chooser.Row(value, cells, more=more))
        if typ:                                         # 0) 0.15.76: the signal ports entering the typical
            for pt in prec.get("ports") or []:
                if isinstance(pt, dict) and pt.get("kind") == "signal" and pt.get("direction", "in") in ("in", "bidir") and pt.get("code"):
                    add(f"port:{pt['code']}", [f"port:{pt['code']}", _("port (signal {direction})").format(direction=pt.get("direction", "in")),
                                               pt.get("name") or "", "", prec.get("code") or "", pt.get("uom") or ""])
        others = [s_ for s_ in prec.get("sub", []) or [] if isinstance(s_, dict) and not (s_ is rec or (s_.get("class") == rec.get("class") and s_.get("name") == rec.get("name")))]
        first = db.scalar("SELECT MIN(id) FROM equipment WHERE typical_code = ? AND status = 'active'", (prec.get("code"),)) if typ else prec.get("id")
        tags = {}
        if not typ and prec.get("id"):
            tags = {(r["class_code"], r["name"]): r["tag15p"] for r in db.rows(
                "SELECT se.class_code, se.name, t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.equipment_id = ? AND se.status = 'active'", (prec["id"],))}
        where = prec.get("code") if typ else prec.get("name")
        loaded_beh = {}                                 # the behaviour the database holds (what the list of the tags shows)
        if first:
            for r in db.rows("SELECT se.role, se.behaviour, t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                             "WHERE se.equipment_id = ? AND se.status = 'active'", (first,)):
                loaded_beh[r["role"] if typ else r["tag15p"]] = r["behaviour"]
        for s_ in others:                               # 1) the objects that send a measurement
            key_ = s_.get("role") if typ else tags.get((s_.get("class"), s_.get("name")))
            beh = loaded_beh.get(key_) or str(s_.get("behaviour") or "").strip().lower() or db.default_behaviour(s_.get("class", ""))
            if not pv.get(beh):
                continue
            ref = s_.get("role") if typ else (tags.get((s_.get("class"), s_.get("name"))) or s_.get("name"))
            add(ref, [ref, f"{what_obj} ({beh})", s_.get("name") or "", s_.get("class") or "", where or "", prec.get("unit") or ""])
        for s_ in others:                               # 2) the signals going out of its objects
            ref = s_.get("role") if typ else tags.get((s_.get("class"), s_.get("name")))
            if not ref:
                continue
            if first:
                sid = db.scalar("SELECT id FROM sub_equipment WHERE equipment_id = ? AND status = 'active' AND " + ("role = ?" if typ else "id IN (SELECT sub_equipment_id FROM v_tag WHERE tag15p = ?)"),
                                (first, ref))
                comps = [dict(r) for r in db.rows("SELECT name, role FROM component WHERE sub_equipment_id = ? AND kind = 'signal' AND direction = 'out' ORDER BY id", (sid,))] if sid else []
            else:
                comps = []
            if not comps:
                comps = [c for c in s_.get("components") or [] if isinstance(c, dict) and c.get("kind") == "signal" and c.get("direction", "out") == "out"]
            for c in comps:
                if c.get("role") == "sensor_signal":
                    continue                            # the measurement of the object itself: the object is the source
                add(f"{ref}:{c.get('role') or c.get('name')}", [f"{ref}:{c.get('role') or c.get('name')}", _("signal {name}").format(name=c.get("name") or ""),
                                                                    s_.get("name") or "", s_.get("class") or "", where or "", prec.get("unit") or ""])
        # 3) the measurements of the plant (in a typical: outside the typicals, under 'show all'; never a tag of an instance)
        for r in db.rows("SELECT t.tag15p, se.name, se.class_code, e.name AS equipment, e.id AS eid, c.code || u.code AS unit FROM sub_equipment se "
                         "JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id "
                         "JOIN cell c ON c.id = u.cell_id JOIN behaviour b ON b.code = se.behaviour WHERE se.status = 'active' AND e.status = 'active' "
                         "AND b.can_be_pv = 1" + (" AND e.typical_code IS NULL" if typ else "") + " ORDER BY (e.id = ?) DESC, t.tag15p", (prec.get("id") or -1,)):
            if typ and not plant:
                break                                   # 0.15.76: a CALC of a typical reads the plant through a port
            if r["name"] == rec.get("name") and r["eid"] == prec.get("id"):
                continue
            add(r["tag15p"], [r["tag15p"], what_obj, r["name"], r["class_code"], r["equipment"], r["unit"]], more=typ)
        if not typ:                                     # 4) the signals of the other objects of the plant: under 'show all'
            for r in db.rows("SELECT t.tag15p, co.name, co.role, se.name AS item, se.class_code, e.name AS equipment, c.code || u.code AS unit FROM component co "
                             "JOIN sub_equipment se ON se.id = co.sub_equipment_id JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
                             "JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id WHERE co.kind = 'signal' AND co.direction = 'out' "
                             "AND COALESCE(co.role, '') <> 'sensor_signal' AND se.status = 'active' AND e.status = 'active' ORDER BY t.tag15p, co.id"):
                v = f"{r['tag15p']}:{r['role'] or r['name']}"
                add(v, [v, _("signal {name}").format(name=r["name"]), r["item"], r["class_code"], r["equipment"], r["unit"]], more=True)
        return rows

    def _mountable_class(self, models: Models, rec: dict) -> bool:
        """An object that can be mounted at all: made to be mounted (instruments, caps…), an in-line object (a valve bolted on a
        tank) or one with a nozzle of rank mount. Not a loop, a tank, a pump."""
        cls = str(rec.get("class") or "")
        if cls in set(models.db.catalog.get("inline_classes", [])) or rec.get("mounted_on"):
            return True
        if any(models.db.nozzle_rank(c.get("role")) == "mount" for c in rec.get("components") or [] if isinstance(c, dict)):
            return True
        try:
            return bool(models.db.made_to_mount(cls, tables.variant_text(rec.get("attrs"))))
        except Exception:      # noqa: BLE001 — a class unknown to the catalog
            return False

    @staticmethod
    def _mount_form(pl: dict, ref: str, back: str, typ: bool, code, role) -> str:
        """The button of one place of Mount…: a nozzle (/connections/mount, or /connections/mount-typ in a typical) or a tap of a line
        (/connections/tap)."""
        hb = f"<input type='hidden' name='back' value='{E(back)}'>"
        if pl["kind"] == "tap":
            return (f"<form method='post' action='/connections/tap' class='inline'>{hb}<input type='hidden' name='line' value='/model/piping/lines/{pl['line']}/edit'>"
                    f"<input type='hidden' name='tag' value='{E(ref)}'><input type='hidden' name='tap' value='{E(pl['tap'])}'>"
                    f"<button class='btn'>{E(_('mount here'))}</button></form>")
        if typ:
            return (f"<form method='post' action='/connections/mount-typ' class='inline'>{hb}<input type='hidden' name='typical' value='{E(code)}'>"
                    f"<input type='hidden' name='item' value='{E(role)}'><input type='hidden' name='on' value='{E(pl['value'])}'>"
                    f"<button class='btn'>{E(_('mount here'))}</button></form>")
        return (f"<form method='post' action='/connections/mount' class='inline'>{hb}<input type='hidden' name='guide' value='{E(pl['guide'])}'>"
                f"<input type='hidden' name='item' value='{E(ref)}'><button class='btn'>{E(_('mount here'))}</button></form>")

    def disconnect_page(self, db, q: dict) -> str:
        """0.15.22: /disconnect?item=REF — what Disconnect frees, then the confirmation (decision: with a page of
        confirmation that says what stays free)."""
        models = Models(db)
        g = self._guide(models)
        ref = (q.get("item", [""])[0] or "").strip()
        back = q.get("back", ["/connections"])[0] or "/connections"
        back = back if back.startswith("/") else "/connections"
        code, role = self._typ_ref(models, ref)
        where = g.mounted_where(code=code, role=role) if code else g.mounted_where(tag=ref)
        out = f"<p><a href='{E(back)}'>&larr; {_('back')}</a></p>"
        if not where:
            return out + f"<p>{E(_('{item} is not mounted on anything.').format(item=ref))}</p>"
        if where["kind"] == "tap":
            on = _("{line}, tap {tap}").format(line=where["label"], tap=where["tap"])
            stays = _("The tap {tap} stays on the line, open: mount another object on it, or close it with a cap.").format(tap=where["tap"])
        else:
            on = where["ref"]
            stays = _("The nozzle {ref} stays free: Connect, Mount or Cap from the form of its object.").format(ref=where["ref"])
        rows = [(_("object"), ref), (_("mounted on"), on), (_("after"), stays),
                (_("the object"), _("{item} is to mount again (Mount… in its form); its own nozzles keep their lines.").format(item=ref))]
        if code:
            rows.append((_("instances"), _("Every instance of {typical} follows at the Load.").format(typical=code)))
        body = "".join(f"<tr><td class='k'>{E(k)}</td><td>{E(v_)}</td></tr>" for k, v_ in rows)
        return (out + f"<p>{E(_('Disconnect {item} from {on}?').format(item=ref, on=on))}</p><table class='nodt'>{body}</table>"
                f"<form class='inline' method='post' action='/disconnect' style='margin-top:12px'><input type='hidden' name='item' value='{E(ref)}'>"
                f"<input type='hidden' name='back' value='{E(back)}'><input type='hidden' name='confirm' value='1'>"
                f"<button class='btn del'>{E(_('Disconnect'))}</button></form> <a class='btn sec' href='{E(back)}'>{E(_('Cancel'))}</a>")

    @staticmethod
    def _typ_ref(models: Models, ref: str) -> tuple:
        """'CODE.role' of an object of a typical -> (code, role); else (None, None)."""
        code, dot, role = ref.partition(".")
        if dot and any(t.get("code") == code for t in models.files["pfd"].data.get("typicals", []) or []):
            return code, role
        return None, None

    def _drives_candidates(self, models: Models, back: str, rec: dict) -> list[tuple[str, str]]:
        """0.11.4: suggestions of 'drives' — objects of the SAME equipment only (the Load accepts nothing else).
        A VSD drives a motor: the motors (MO) of the equipment. A motor (or another driver) drives a machine: the objects
        whose behaviour has on/off and, 0.12.8, every object with a shaft to be driven (a component of kind shaft that is
        not the driver's own output: an evaporator with a rotor) — marked when its behaviour is not active, because Check
        wants an active machine. Typical master: the roles; equipment: the tag when loaded, else the name."""
        m = re.fullmatch(r"/model/pfd/(equipment|typicals)/(\d+)/(sub|tsub)", back)
        if not m:
            return []
        parent = models.files["pfd"].data.get(m[1], [])
        if int(m[2]) >= len(parent):
            return []
        prec, db = parent[int(m[2])], models.db
        objs = prec.get("sub", [])
        tags = {}
        if m[3] == "sub" and prec.get("id"):
            tags = {(r["class_code"], r["name"]): r["tag15p"] for r in db.rows(
                "SELECT se.class_code, se.name, t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                "WHERE se.equipment_id = ? AND se.status = 'active'", (prec["id"],))}
        vsd = rec.get("class") == "VSD"
        out = []
        for s_ in objs:
            if s_ is rec or (s_.get("class") == rec.get("class") and s_.get("name") == rec.get("name")):
                continue
            note = ""
            if vsd:
                if s_.get("class") != "MO":
                    continue
            else:
                beh = s_.get("behaviour") or db.default_behaviour(s_.get("class", ""))
                onoff = bool(db.scalar("SELECT has_onoff FROM behaviour WHERE code = ?", (beh,)))
                if not onoff and not self._has_driven_shaft(s_):
                    continue
                if not onoff:
                    note = " — " + _("has a shaft, behaviour {behaviour}: set it to active").format(behaviour=beh)
            if m[3] == "tsub":
                val = s_.get("role", "")
            else:
                val = tags.get((s_.get("class"), s_.get("name"))) or s_.get("name", "")
            if val:
                out.append((val, f"{val} — {s_.get('class', '')} {s_.get('name', '')}{note}"))
        return out

    @staticmethod
    def _has_driven_shaft(item: dict) -> bool:
        """0.12.8: the item has a shaft to be driven — a component of kind shaft that is not an output (a motor's own
        shaft, role shaft_out / direction out, does not count)."""
        return any(c.get("kind") == "shaft" and c.get("role") != "shaft_out" and c.get("direction") != "out"
                   for c in item.get("components") or [])

    @staticmethod
    def _ref_head(outputs: bool) -> list[str]:
        return [_("tag"), _("name"), _("class"), _("equipment"), _("unit")] + ([_("output of")] if outputs else [])

    def _ref_rows(self, models: Models, back: str, rec: dict, flag: str, same_unit: bool = False) -> list:
        """0.15.21: the candidates of pv / outputs as rows of the chooser; for outputs also the loops that drive it already, with
        their range (split range)."""
        return self._cand_rows(models, back, rec, self._ref_candidates(models, back, rec, flag, same_unit), outputs=flag == "can_be_output")

    def _cand_rows(self, models: Models, back: str, rec: dict, cands: list[tuple[str, str]], outputs: bool = False, note: bool = False) -> list:
        """0.15.21: candidates (value, label) of a reference field as rows of the chooser: tag (or role, or name not loaded yet),
        name, class, equipment, unit — the value looked up among the tags of the database, else among the items of the same
        equipment or typical."""
        db = models.db
        flag = "can_be_output" if outputs else ""
        info = {r["tag15p"]: r for r in db.rows("SELECT t.tag15p, se.name, se.class_code, e.name AS equipment, c.code || u.code AS unit FROM sub_equipment se "
                                                 "JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
                                                 "JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id WHERE se.status = 'active'")}
        used: dict = {}
        if flag == "can_be_output":
            for r in db.rows("SELECT tc.tag15p AS loop, tt.tag15p AS out, lo.range_low, lo.range_high, lo.action FROM loop_output lo "
                             "JOIN control_loop l ON l.id = lo.loop_id JOIN v_tag tc ON tc.sub_equipment_id = l.controller_id "
                             "JOIN v_tag tt ON tt.sub_equipment_id = lo.sub_equipment_id"):
                rng = "" if (r["range_low"], r["range_high"], r["action"]) == (0, 100, "direct") else f" {r['range_low']:g}-{r['range_high']:g} %{' rev' if r['action'] == 'reverse' else ''}"
                if r["loop"] != rec.get("tag"):
                    used.setdefault(r["out"], []).append(f"{r['loop']}{rng}")
        m = re.fullmatch(r"/model/pfd/(equipment|typicals)/(\d+)/(sub|tsub)", back)
        parent = (models.files["pfd"].data.get(m[1], []) if m else [])
        prec = parent[int(m[2])] if m and int(m[2]) < len(parent) else {}
        local = {s_.get("role") or s_.get("name"): s_ for s_ in prec.get("sub", []) or [] if isinstance(s_, dict)}
        rows = []
        for val, lab in cands:
            r = info.get(val)
            if r is not None:
                cells = [val, r["name"], r["class_code"], r["equipment"], r["unit"]]
            else:                                       # a role of the typical, or an item of this equipment not loaded yet
                s_ = local.get(val) or {}
                cells = [val, s_.get("name") or "", s_.get("class") or "", prec.get("name") or prec.get("code") or "", prec.get("unit") or ""]
            if outputs:
                cells.append(", ".join(used.get(val, [])))
            if note:                                    # what the label says after 'value — class name — '
                cells.append(lab.split(" — ", 2)[2] if lab.count(" — ") >= 2 else "")
            rows.append(chooser.Row(val, cells))
        return rows

    def _ref_candidates(self, models: Models, back: str, rec: dict, flag: str, same_unit: bool = False) -> list[tuple[str, str]]:
        """Suggestions of a reference field (drives, pv, outputs): roles of the typical's objects (typical master) or
        names of the same equipment, then the active tags of the database whose behaviour has `flag` (drives: every
        machine with on/off, no check of those already driven; pv: sensors and calculated variables; outputs: same unit)."""
        m = re.fullmatch(r"/model/pfd/(equipment|typicals)/(\d+)/(sub|tsub)", back)
        if not m:
            return []
        parent = models.files["pfd"].data.get(m[1], [])
        if int(m[2]) >= len(parent):
            return []
        prec = parent[int(m[2])]
        db, out = models.db, []
        from ..db import LOOP_OUTPUT_CLASSES
        extra = LOOP_OUTPUT_CLASSES if flag == "can_be_output" else ()
        loaded = set()
        if m[3] == "sub" and prec.get("id"):
            loaded = {(r["class_code"], r["name"]) for r in db.rows("SELECT class_code, name FROM sub_equipment WHERE equipment_id = ? AND status = 'active'", (prec["id"],))}
        for s_ in prec.get("sub", []):
            if s_ is rec or (s_.get("class") == rec.get("class") and s_.get("name") == rec.get("name")):
                continue
            beh = s_.get("behaviour") or db.default_behaviour(s_.get("class", ""))
            if not db.scalar(f"SELECT {flag} FROM behaviour WHERE code = ?", (beh,)) and s_.get("class") not in extra:
                continue
            if m[3] == "tsub":
                out.append((s_.get("role", ""), f"{s_.get('role', '')} — {s_.get('class', '')} {s_.get('name', '')}"))
            elif (s_.get("class"), s_.get("name")) not in loaded:      # 0.11.6: an item of this equipment not loaded yet, by name
                out.append((s_.get("name", ""), f"{s_.get('name', '')} — {s_.get('class', '')} ({_('not loaded yet')})"))
        unit = None
        if m[1] == "equipment" and same_unit:
            unit = prec.get("unit")
        sql = (f"SELECT t.tag15p, se.name, e.name AS equipment, u.code AS unit, c.code || u.code AS unit_full FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
               f"JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id "
               f"JOIN behaviour b ON b.code = se.behaviour WHERE se.status = 'active' AND (b.{flag} = 1 OR se.class_code IN ({','.join('?' * len(extra)) or 'NULL'})) "
               f"ORDER BY (e.id = ?) DESC, t.tag15p")
        for r in db.rows(sql, (*extra, prec.get("id") or -1)):
            if unit and str(unit) not in (r["unit"], r["unit_full"]):          # outputs: same unit only (the list would be the whole plant)
                continue
            if r["name"] == rec.get("name"):
                continue
            out.append((r["tag15p"], f"{r['tag15p']} — {r['name']} ({r['equipment']})"))
        return out

    def _loop_line(self, models: Models, back: str, rec: dict) -> str:
        """'Loop' line of a LOOP form: the loop as the database holds it after the last load (pv -> outputs), read-only."""
        db = models.db
        m = re.fullmatch(r"/model/pfd/(equipment|typicals)/(\d+)/(sub|tsub)", back)
        if not m or not rec.get("name"):
            return ""
        if m[3] == "tsub":
            typs = models.files["pfd"].data.get("typicals", [])
            code = typs[int(m[2])].get("code") if int(m[2]) < len(typs) else None
            ids = [r["id"] for r in db.rows("SELECT se.id FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id "
                                            "WHERE e.typical_code = ? AND se.role = ? AND se.status = 'active' ORDER BY e.n LIMIT 1", (code, rec.get("role")))]
        else:
            eqs = models.files["pfd"].data.get("equipment", [])
            eid = eqs[int(m[2])].get("id") if int(m[2]) < len(eqs) else None
            ids = [r["id"] for r in db.rows("SELECT id FROM sub_equipment WHERE equipment_id = ? AND class_code = 'LOOP' AND name = ? AND status = 'active'",
                                            (eid, rec.get("name")))]
        if not ids:
            return ""
        rows = db.rows("SELECT COALESCE(t.tag15p || COALESCE(':' || l.pv_component, ''), '?') || COALESCE(' ← port ' || l.pv_port, '') AS pv, "
                       "o.tag15p AS out, lo.range_low, lo.range_high, lo.action FROM control_loop l "
                       "LEFT JOIN v_tag t ON t.sub_equipment_id = l.pv_id LEFT JOIN loop_output lo ON lo.loop_id = l.id "
                       "LEFT JOIN v_tag o ON o.sub_equipment_id = lo.sub_equipment_id WHERE l.controller_id = ? ORDER BY lo.range_low", (ids[0],))
        if not rows:
            return f"<p class='k'>{_('Loop')}: <i>{_('no pv yet — fill pv and outputs, save, then Load PFD model')}</i></p>"
        outs = ", ".join(f"{r['out']} {r['range_low']:g}–{r['range_high']:g} % {r['action']}" for r in rows if r["out"]) or "—"
        return (f"<p class='k'>{_('Loop')}: <b>{E(rows[0]['pv'])}</b> → <b>{E(outs)}</b> "
                f"<span class='help'>{_('(from the database, last load; in a typical: first instance)')}</span></p>")

    def _mount_candidates(self, models: Models, back: str, rec: dict) -> list[tuple[str, str]]:
        """0.13.0: suggestions of 'mounted_on' — the nozzles of the other objects of the same equipment that can carry an object
        and carry nothing yet (no line, no mounted object): the taps first. Typical master: ROLE:nozzle; equipment: TAG:nozzle
        when loaded, else NAME:nozzle."""
        m = re.fullmatch(r"/model/pfd/(equipment|typicals)/(\d+)/(sub|tsub)", back)
        if not m:
            return []
        parent = models.files["pfd"].data.get(m[1], [])
        if int(m[2]) >= len(parent):
            return []
        prec, db = parent[int(m[2])], models.db
        tags, busy = {}, set()
        if m[3] == "sub" and prec.get("id"):
            tags = {(r["class_code"], r["name"]): r["tag15p"] for r in db.rows(
                "SELECT se.class_code, se.name, t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                "WHERE se.equipment_id = ? AND se.status = 'active'", (prec["id"],))}
            busy = {(r["host"], r["noz"]) for r in db.rows(
                "SELECT ht.tag15p AS host, se.mounted_on_nozzle AS noz FROM sub_equipment se JOIN v_tag ht ON ht.sub_equipment_id = se.mounted_on_id WHERE se.status = 'active'")}
            busy |= {(r["tag"], r["noz"]) for r in db.rows(
                "SELECT t.tag15p AS tag, l.from_nozzle AS noz FROM line l JOIN v_tag t ON t.sub_equipment_id = l.from_sub_equipment_id WHERE l.status = 'active' "
                "UNION SELECT t.tag15p, l.to_nozzle FROM line l JOIN v_tag t ON t.sub_equipment_id = l.to_sub_equipment_id WHERE l.status = 'active'")}
        mine = str(rec.get("mounted_on") or "")
        taps, mains = [], []
        for s_ in prec.get("sub", []):
            if s_ is rec or (s_.get("class") == rec.get("class") and s_.get("name") == rec.get("name")):
                continue
            host = s_.get("role", "") if m[3] == "tsub" else (tags.get((s_.get("class"), s_.get("name"))) or s_.get("name", ""))
            if not host:
                continue
            for c in s_.get("components") or []:
                rank = db.nozzle_rank(c.get("role"))
                if c.get("kind") != "nozzle" or rank in ("mount", "none"):
                    continue
                ref = f"{host}:{c.get('name')}"
                if (host, c.get("name")) in busy and ref != mine:
                    continue
                lab = f"{ref} — {s_.get('class', '')} {s_.get('name', '')} ({c.get('role') or c.get('direction') or ''})"
                (taps if rank == "tap" else mains).append((ref, lab))
        return taps + mains

    # ------------------------------------------------------------ a valve between two lines (0.15.15)
    def _join_link(self, valve: str, back: str) -> str:
        link = f"/join?valve={quote(valve, safe='')}&back={quote(back, safe='')}"
        return link

    def _join_note(self, models: Models, pair: dict, back: str) -> str:
        from ..ops.join import line_label
        lines = models.files["piping"].data.get("lines", [])
        text = _("{valve} sits between {a} and {b}: they can be one line with it in-line.").format(
            valve=pair["valve"], a=line_label(lines[pair["a"]]), b=line_label(lines[pair["b"]]))
        return (f"<div class='card' style='border-left:4px solid #d08700'><b>{E(text)}</b> "
                f"<a class='btn' href='{E(self._join_link(pair['valve'], back))}'>{E(_('Join through the valve'))}</a> "
                f"<span class='help'>{E(_('you see both lines side by side and choose the one to keep; nothing is deleted before you confirm'))}</span></div>")

    def _join_box(self, models: Models, sec: str, prec: dict, rec: dict, action: str) -> str:
        """0.15.15: in the form of a valve that ends a line and starts another: the button that joins them through it."""
        from ..ops import join as jn
        if rec.get("class") not in set(models.db.catalog.get("inline_classes", [])):
            return ""
        ref = str(rec.get("tag") or "") if sec == "sub" else (f"{prec.get('code')}.{rec.get('role')}" if prec.get("code") and rec.get("role") else "")
        if not ref:
            return ""
        pair = jn.pair_of(models.db, models.files["pfd"].data, models.files["piping"].data, ref)
        return self._join_note(models, pair, action) if pair else ""

    def _join_box_line(self, models: Models, action: str) -> str:
        """0.15.15: in the form of a line that ends (or starts) at a valve with another line on its other side."""
        from ..ops import join as jn
        m = re.fullmatch(r"/model/piping/lines/(\d+)/edit", action)
        if not m:
            return ""
        i = int(m[1])
        pair = next((p for p in jn.pairs(models.db, models.files["pfd"].data, models.files["piping"].data) if i in (p["a"], p["b"])), None)
        return self._join_note(models, pair, action) if pair else ""

    def port_rule_page(self, db, q: dict) -> str:
        """0.15.78 (point 65): /port-rule?typical=&port=
        — the rule of a signal or power port outside, for every instance (the future ones too): the source chosen in a table (the signal
        or power components of the objects of the plant, outside the typicals), what each instance gets, Save; Remove the rule."""
        models = Models(db)
        typ_code = (q.get("typical", [""])[0] or "").strip()
        pc = (q.get("port", [""])[0] or "").strip()
        back = q.get("back", ["/model/pfd/typicals"])[0] or "/model/pfd/typicals"
        if not back.startswith("/"):
            back = "/model/pfd/typicals"
        out = [f"<p><a href='{E(back)}'>&larr; {_('back')}</a></p>"]
        if q.get("error", [None])[0]:
            out.append(f"<div class='banner'>{E(q['error'][0])}</div>")
        typ = next((t for t in models.files["pfd"].data.get("typicals", []) or [] if isinstance(t, dict) and t.get("code") == typ_code), None)
        port = next((x for x in (typ or {}).get("ports", []) or [] if isinstance(x, dict) and x.get("code") == pc), None)
        if port is None:
            return "".join(out) + f"<div class='banner'>{E(_('{typical}: no port {port}.').format(typical=typ_code, port=pc))}</div>"
        rule = port.get("rule") if isinstance(port.get("rule"), dict) else {}
        if (port.get("kind") or "process") in ("process", "utility"):
            return "".join(out) + self._port_rule_process_form(db, typ_code, pc, port, rule, back, q)
        kind = "signal" if port.get("kind") == "signal" else "electrical"
        out.append(f"<p>{E(_('Port {port} of the typical {typical} ({kind}, {direction}): one source for every instance. The Load joins each instance to the source chosen here — also the instances added later — except where a connection is written by hand (the hand wins).').format(port=pc, typical=typ_code, kind=port.get('kind'), direction=port.get('direction') or 'in'))}</p>")
        rows = []
        for r in db.rows("SELECT t.tag15p, co.name, co.role, co.direction, se.name AS item, se.class_code, e.name AS equipment FROM component co "
                         "JOIN sub_equipment se ON se.id = co.sub_equipment_id JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
                         "WHERE co.kind = ? AND se.status = 'active' AND e.status = 'active' AND e.typical_code IS NULL ORDER BY (co.direction = 'out') DESC, t.tag15p, co.id", (kind,)):
            v = f"{r['tag15p']}:{r['name']}"
            rows.append(chooser.Row(v, [v, r["role"] or "", r["direction"] or "", r["item"], r["class_code"], r["equipment"]], more=(r["direction"] == "in")))
        btn, dlg = chooser.chooser("ch-rulesrc", _("choose…"), _("Source of the port {port} for every instance").format(port=pc),
                                   [_("source"), _("role"), _("direction"), _("name"), _("class"), _("equipment")], rows, field="f-rulesrc", mode="replace",
                                   note=_("Click a row: the signal (or power) component of an object of the plant that feeds every instance."),
                                   empty=_("No signal component on the objects of the plant yet."))
        out.append(f"<form method='post' action='/port-rule'><input type='hidden' name='typical' value='{E(typ_code)}'><input type='hidden' name='port' value='{E(pc)}'>"
                   f"<input type='hidden' name='back' value='{E(back)}'><input type='hidden' name='mode' value='same_source'>"
                   f"<p><label>{E(_('source'))} <input type='text' id='f-rulesrc' name='source' value='{E(rule.get('source') or '')}' placeholder='30010PT004:SG1' style='width:220px'></label> {btn} "
                   f"<label>{E(_('type'))} <input type='text' name='type' value='{E(rule.get('type') or port.get('service') or '')}' placeholder='4-20 mA'></label></p>"
                   f"<p><button class='btn' name='go' value='preview'>{E(_('Preview'))}</button> <button class='btn' name='go' value='save'>{E(_('Save the rule'))}</button>"
                   + (f" <button class='btn del' name='go' value='delete'>{E(_('Remove the rule'))}</button>" if rule else "") + "</p></form>" + dlg)
        prev = q.get("preview", [None])[0]
        if prev:
            out.append("<h3>" + E(_("What each instance gets")) + "</h3><ul>" + "".join(f"<li>{E(x)}</li>" for x in prev.split("\n")) + "</ul>")
        return "".join(out)

    def _port_rule_process_form(self, db, typ_code: str, pc: str, port: dict, rule: dict, back: str, q: dict) -> str:
        """0.15.79 (point 65, decision 2): a process or utility port — a nozzle on an object of the plant for every instance (nozzle_each),
        or (0.15.86) a branch from a header line for every instance, through a tee in the header (header)."""
        mode = rule.get("mode") or "nozzle_each"
        out = [f"<p>{E(_('Port {port} of the typical {typical} ({kind}, {direction}): the same for every instance — also the instances added later. Written in the model files like a nozzle, a tap and a line made by hand (they keep their number); a line written by hand at the port of one instance wins.').format(port=pc, typical=typ_code, kind=port.get('kind') or 'process', direction=port.get('direction') or 'in'))}</p>"]
        hosts = "".join(f"<option value='{E(r['tag15p'])}'>{E(r['class_code'] + ' ' + r['name'])}</option>" for r in db.rows(
            "SELECT t.tag15p, se.class_code, se.name FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
            "WHERE se.status = 'active' AND e.status = 'active' AND e.typical_code IS NULL AND se.class_code IN ('TK', 'RX', 'VE', 'HE', 'COL', 'FLT', 'SEP', 'SIL', 'BLR') ORDER BY t.tag15p"))
        chk = lambda m: " checked" if mode == m else ""
        lines = "".join(f"<option value='{E(r['n4'])}'>{E(r['label'])}</option>" for r in db.rows(
            "SELECT printf('%04d', number) AS n4, printf('%04d', number) || ' ' || coalesce(service, '') AS label FROM line "
            "WHERE status = 'active' AND coalesce(from_typical, 0) = 0 ORDER BY number"))
        out.append(f"<form method='post' action='/port-rule'><input type='hidden' name='typical' value='{E(typ_code)}'><input type='hidden' name='port' value='{E(pc)}'>"
                   f"<input type='hidden' name='back' value='{E(back)}'>"
                   f"<p><label><input type='radio' name='mode' value='nozzle_each'{chk('nozzle_each')}> {E(_('a nozzle for every instance on'))}</label> "
                   f"<input type='text' name='host' list='dl-rulehost' value='{E(rule.get('host') or '')}' placeholder='30010TK001' style='width:140px'> "
                   f"<label>{E(_('role'))} <input type='text' name='role' value='{E(rule.get('role') or ('inlet' if port.get('direction') == 'out' else 'outlet'))}' style='width:110px'></label></p>"
                   f"<datalist id='dl-rulehost'>{hosts}</datalist>"
                   f"<p><label><input type='radio' name='mode' value='header'{chk('header')}> {E(_('a branch for every instance from the header line'))}</label> "
                   f"<input type='text' name='line' list='dl-ruleline' value='{E(rule.get('line') or '')}' placeholder='0012' style='width:80px'> "
                   f"<label>{E(_('tees in the equipment'))} <input type='text' name='equipment' value='{E(str(rule.get('equipment') or ''))}' placeholder='{E(_('id, optional'))}' style='width:90px'></label></p>"
                   f"<datalist id='dl-ruleline'>{lines}</datalist>"
                   f"<p class='help'>{E(_('Header: a tee (TEE, with its tag) is put in the header line for every instance and the branch goes from it to the port; the tees go in the equipment of the object at an end of the header, unless you give another one. Deleting an instance takes its tee and its branch to the trash and joins the header again.'))}</p>"
                   f"<p><button class='btn' name='go' value='preview'>{E(_('Preview'))}</button> <button class='btn' name='go' value='save'>{E(_('Save the rule'))}</button>"
                   + (f" <button class='btn del' name='go' value='delete'>{E(_('Remove the rule'))}</button>" if rule else "") + "</p></form>")
        prev = q.get("preview", [None])[0]
        if prev:
            out.append("<h3>" + E(_("What each instance gets")) + "</h3><ul>" + "".join(f"<li>{E(x)}</li>" for x in prev.split("\n")) + "</ul>")
        return "".join(out)

    def join_page(self, db, q: dict) -> str:
        """0.15.15: /join?valve=…: the two lines on the sides of a valve, side by side with all their data; the user chooses the line
        to keep and confirms. Nothing is written by this page."""
        from ..ops import join as jn
        models = Models(db)
        valve = (q.get("valve", [""])[0] or "").strip()
        back = q.get("back", ["/connections"])[0] or "/connections"
        if not back.startswith("/"):
            back = "/connections"
        out = [f"<p><a href='{E(back)}'>&larr; {_('back')}</a></p>"]
        if q.get("error", [None])[0]:
            out.append(f"<div class='banner'>{E(q['error'][0])}</div>")
        piping = models.files["piping"].data
        pair = jn.pair_of(db, models.files["pfd"].data, piping, valve)
        if pair is None:
            return "".join(out) + f"<div class='banner'>{E(_('{valve} does not sit between two lines (any more): nothing to join.').format(valve=valve))}</div>"
        lines = piping.get("lines", [])
        a, b = lines[pair["a"]], lines[pair["b"]]
        la, lb = jn.line_label(a), jn.line_label(b)
        out.append(f"<p>{E(_('{valve} ({cls}, {item}) is the end of {a} and the start of {b}. The two can be one line, from the start of the first to the end of the second, with {valve} in-line.').format(valve=valve, cls=pair['cls'], item=pair['item'] or '—', a=la, b=lb))}</p>")
        out.append(f"<p class='help'>{E(_('Choose the line to KEEP: it keeps its number and its data (class, DN, service, values, notes). The other one is deleted: its number is retired and never given again; its record is kept in the piping model (joined_lines). Its in-line objects and its taps go on the kept line.'))}</p>")
        skip = {"from", "to", "inline", "taps", "values", "number", "numbers", "tap_next", "typical"}
        keys = [k for k in dict.fromkeys(list(a) + list(b)) if k not in skip]

        def cell(v):
            if v in (None, "", [], {}):
                return "<span class='k'>—</span>"
            return E(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))

        def values(ln):
            vals = ln.get("values") if isinstance(ln.get("values"), dict) else {}
            if not vals:
                return "<span class='k'>—</span>"
            return "<br>".join(f"<b>{E(case)}</b>: " + ", ".join(f"{E(prop)} {cell(v[0] if isinstance(v, list) and v else v)}{(' ' + E(v[1])) if isinstance(v, list) and len(v) > 1 and v[1] else ''}"
                                                                for prop, v in (props or {}).items()) for case, props in vals.items())

        def taps(ln):
            tp = [t for t in ln.get("taps") or [] if isinstance(t, dict)]
            return ", ".join(E(f"{t.get('name') or '?'} {t.get('item') or _('(open)')}") for t in tp) or "<span class='k'>—</span>"

        def filled(ln):
            return sum(1 for k, v in ln.items() if k not in ("from", "to", "number", "numbers", "tap_next", "typical") and v not in (None, "", [], {}))
        rows = [(_("line"), E(la), E(lb)),
                (_("from"), cell(a.get("from")), cell(b.get("from"))),
                (_("to"), cell(a.get("to")), cell(b.get("to")))]
        rows += [(k, cell(a.get(k)), cell(b.get(k))) for k in keys]
        rows += [(_("process values"), values(a), values(b)), (_("in-line"), cell(", ".join(map(str, a.get("inline") or []))), cell(", ".join(map(str, b.get("inline") or [])))),
                 (_("taps"), taps(a), taps(b)), (_("fields filled"), str(filled(a)), str(filled(b)))]
        body = "".join(f"<tr><th>{E(k)}</th><td>{va}</td><td>{vb}</td></tr>" if va == vb else
                       f"<tr><th>{E(k)}</th><td style='background:#fff6e0'>{va}</td><td style='background:#fff6e0'>{vb}</td></tr>" for k, va, vb in rows)
        out.append(f"<div class='wrap'><table class='nodt'><thead><tr><th></th><th>{E(_('first line (reaches {valve})').format(valve=valve))}</th>"
                   f"<th>{E(_('second line (leaves {valve})').format(valve=valve))}</th></tr></thead><tbody>{body}</tbody></table></div>")
        inl = [str(x) for x in a.get("inline") or []] + [valve] + [str(x) for x in b.get("inline") or []]
        out.append(f"<p><b>{E(_('The line that results'))}</b>: {E(str(a.get('from')))} → {E(str(b.get('to')))} · {E(_('in-line'))}: {E(', '.join(inl))}</p>")
        out.append(f"<form method='post' action='/join'><input type='hidden' name='valve' value='{E(valve)}'><input type='hidden' name='back' value='{E(back)}'>"
                   f"<p><label><input type='radio' name='keep' value='a'> {E(_('keep {line} (the first)').format(line=la))}</label><br>"
                   f"<label><input type='radio' name='keep' value='b'> {E(_('keep {line} (the second)').format(line=lb))}</label></p>"
                   f"<p><label><input type='checkbox' name='confirm' value='1'> {E(_('I have compared the two lines: the one I do not keep is deleted and its number retired'))}</label></p>"
                   f"<p><button class='btn'>{E(_('Join the two lines'))}</button></p></form>")
        return "".join(out)

    def _mounted_lines(self, models: Models, sec: str, rec: dict) -> str:
        """0.13.0: 'Mounted on' and 'Carries' lines of an item's form, from the database (read-only): where the object sits — a
        nozzle (its field mounted_on) or a tap of a line (written in the piping model) — and what its own nozzles carry."""
        db, tag = models.db, rec.get("tag")
        if sec != "sub" or not tag or not db.scalar("SELECT 1 FROM sqlite_master WHERE name = 'v_mounted'"):
            return ""
        out = []
        on = db.rows("SELECT host, host_kind, item_size, item_connection FROM v_mounted WHERE item = ?", (tag,))
        for r in on:
            what = _("tap of line {line} (piping model)").format(line=r["host"].split(":")[0][1:]) if r["host_kind"] == "tap" else _("nozzle")
            mate = db.mating(r["item_connection"])
            extra = " — " + _("it needs {size} {connection}").format(size=E(str(r["item_size"] or "?")), connection=E(mate or "?")) if r["host_kind"] == "tap" and (r["item_size"] or mate) else ""
            out.append(f"<p class='k'>{_('Mounted on')}: <b>{E(r['host'])}</b> <span class='help'>({E(what)}){extra}</span></p>")
        carries = db.rows("SELECT item, item_name, host FROM v_mounted WHERE host_tag = ? ORDER BY host", (tag,))
        if carries:
            out.append(f"<p class='k'>{_('Carries')}: " + ", ".join(f"<b>{E(r['item'])}</b> {E(r['item_name'])} {_('on')} {E(r['host'].split(':')[-1])}" for r in carries) + "</p>")
        return "".join(out)

    def _taps_table(self, models: Models, rec: dict) -> str:
        """0.13.0: the taps of a line as the database sees them — the object each carries and the size and connection that object
        brings (the tap has no data of its own: it takes the mating connection of what is mounted on it)."""
        db = models.db
        if not db.scalar("SELECT 1 FROM sqlite_master WHERE name = 'v_tap'"):
            return ""
        nums = [rec.get("number")] if rec.get("number") is not None else list((rec.get("numbers") or {}).values())[:1]
        if not nums or not str(nums[0]).isdigit():
            return ""
        rows = db.rows("SELECT * FROM v_tap WHERE line = ? ORDER BY sort, tap", (f"{int(nums[0]):04d}",))
        if not rows:
            return ""
        trs = "".join(f"<tr><td><b>{E(r['ref'])}</b></td><td>{E(r['role'] or '')}</td><td>{E(r['after_item'] or _('(start)'))}</td>"
                      f"<td>{E(r['item'] or '—')}</td><td>{E(r['item_name'] or '')}</td><td>{E(r['state'])}</td>"
                      f"<td>{E(str(r['size'] or ''))}</td><td>{E(db.mating(r['connection']))}</td></tr>" for r in rows)
        th = "".join(f"<th>{E(h)}</th>" for h in (_("tap"), _("role"), _("after"), _("item"), _("item name"), _("state"), _("size"), _("connection of the tap")))
        return (f"<div class='wrap'><table id='taps'><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table></div>"
                f"<div class='help'>{E(_('From the database (last Load). Size and connection come from the mounted object: the tap takes the mating connection.'))}</div>")

    def _driven_by(self, models: Models, back: str, rec: dict) -> str:
        """'Driven by' line of a machine's form, from the database (relation drives), read-only."""
        db = models.db
        m = re.fullmatch(r"/model/pfd/(equipment|typicals)/(\d+)/(sub|tsub)", back)
        if not m or not rec.get("name"):
            return ""
        if m[3] == "tsub":
            typs = models.files["pfd"].data.get("typicals", [])
            code = typs[int(m[2])].get("code") if int(m[2]) < len(typs) else None
            rows = db.rows("SELECT GROUP_CONCAT(DISTINCT d.class_code || ' ' || d.role) AS who FROM sub_equipment d JOIN sub_equipment se ON se.id = d.drives_id "
                           "JOIN equipment e ON e.id = se.equipment_id WHERE se.role = ? AND e.typical_code = ? AND d.status = 'active' AND se.status = 'active'",
                           (rec.get("role"), code))
        else:
            rows = db.rows("SELECT GROUP_CONCAT(td.tag15p || ' ' || d.name, ', ') AS who FROM sub_equipment d JOIN v_tag td ON td.sub_equipment_id = d.id "
                           "JOIN sub_equipment se ON se.id = d.drives_id WHERE se.class_code = ? AND se.name = ? AND d.status = 'active' AND se.status = 'active'",
                           (rec.get("class"), rec.get("name")))
        who = rows[0]["who"] if rows else None
        return f"<p class='k'>{_('Driven by')}: <b>{E(who)}</b> <span class='help'>{_('(relation drives of the driver, from the database)')}</span></p>" if who else ""

    def _stream_reference(self, models: Models, back: str) -> str:
        """PFD streams of the parent equipment with their recorded values — reference only, never copied into attributes."""
        m = re.fullmatch(r"/model/pfd/equipment/(\d+)/sub", back)
        if not m:
            return ""
        eqs = models.files["pfd"].data.get("equipment", [])
        if int(m[1]) >= len(eqs) or eqs[int(m[1])].get("id") is None:
            return ""
        eid = int(eqs[int(m[1])]["id"])
        db = models.db
        streams = db.rows("SELECT * FROM v_stream WHERE level = 'PFD' AND (from_label LIKE ? OR to_label LIKE ?) ORDER BY number", (f"#{eid} %", f"#{eid} %"))
        if not streams:
            return ""
        vals = {}
        for r in db.rows("SELECT number, case_code, property, value, uom, source FROM v_stream_value WHERE level = 'PFD'"):
            vals.setdefault((r["number"], r["case_code"]), []).append(f"{r['property']} {r['value']} {r['uom']}" + ("*" if r["source"] == "assumption" else ""))
        cases = [r["code"] for r in db.rows("SELECT code FROM operating_case ORDER BY sort, code")]
        rows = []
        for s_ in streams:
            arrow = _("→ in") if s_["to_label"].startswith(f"#{eid} ") else _("out →")
            cells = "".join(f"<td>{E('; '.join(vals.get((s_['number'], c), [])) or '—')}</td>" for c in cases)
            rows.append(f"<tr><td><b>{E(s_['number'])}</b> {E(s_['name'])}<br><span class='k'>{E(s_['from_label'])} → {E(s_['to_label'])}</span></td><td>{arrow}</td>{cells}</tr>")
        th = "".join(f"<th>{E(c)}</th>" for c in cases)
        return (f"<details><summary>{_('Process reference: {n} PFD streams of this equipment (recorded balance — not copied into the attributes)').format(n=len(streams))}</summary>"
                f"<div class='wrap'><table><thead><tr><th>{_('Stream')}</th><th></th>{th}</tr></thead><tbody>{''.join(rows)}</tbody></table></div></details>")

    def class_picker(self, db, models: Models, base: str, back: str) -> str:
        """Step 1 of a new tagged item: choose the class in the tree category > family > class (details that open into details)."""
        def link(c, d):
            d = ct("class", c, d)
            return (f"<a class='btn sec cl' style='margin:2px' href='{base}?class={E(c)}' title='{E(d)}' data-s='{E((c + ' ' + d).lower())}'>"
                    f"<b>{E(c)}</b> {E(d[:38])}</a>")
        out = [f"<p><a href='{back}'>&larr; {_('back')}</a></p><p class='help'>{_('Step 1: choose the class. Step 2: name, service and the attribute table of that class.')}</p>",
               f"<p><input type='search' id='ctq' placeholder='{E(_('search a class (code or words)'))}' style='max-width:320px' autofocus> "
               f"<button type='button' class='btn sec' onclick='ctAll(true)'>{_('open all')}</button> <button type='button' class='btn sec' onclick='ctAll(false)'>{_('close all')}</button></p>",
               "<div id='cttree'>"]
        for cat, fams in db.class_tree():
            n = sum(len(items) for _f, items in fams)
            body = []
            for fam, items in fams:
                links = " ".join(link(c, d) for c, d in items)
                if fam is None:
                    body.append(f"<p>{links}</p>")
                else:
                    body.append(f"<details class='ct sub'><summary>{E(ct('family', fam, fam))} <span class='k'>({len(items)})</span></summary><p>{links}</p></details>")
            out.append(f"<details class='ct top'><summary><b>{E(ct('category', cat, cat))}</b> <span class='k'>({n})</span></summary>{''.join(body)}</details>")
        out.append("</div>")
        out.append(PICKER_ASSETS)
        return "".join(out)

    def raw(self, db, models: Models, fk: str, text=None, error=None) -> str:
        mf = models.files[fk]
        txt = text if text is not None else mf.path.read_text(encoding="utf-8")
        err = f"<div class='banner'>{E(error)}</div>" if error else ""
        return (f"<p class='k'>{_('{file} — whole file. Previous version kept as .bak').format(file=E(str(mf.path.relative_to(db.root).as_posix())))}</p>{err}"
                f"<form method='post' action='/model/{fk}/raw'><textarea name='text' style='max-width:none;min-height:70vh'>{E(txt)}</textarea>"
                f"<p><button class='btn'>{_('Save')}</button></p></form>")


    # ---------------------------------------------------------- balance page
    def balance(self, db, case: str | None, errors=()) -> str:
        models = Models(db)
        mf = models.files["bal"]
        return BalancePage(db, mf).render(case, str(mf.path.relative_to(db.root).as_posix()), errors)

    # ---------------------------------------------------------- blueprints
    def blueprints(self, db, msg: str | None = None, error: str | None = None) -> str:
        from .. import blueprint as bpm
        out = []
        if error:
            out.append(f"<div class='banner'>{E(error)}</div>")
        if msg:
            out.append(f"<pre class='out'>{E(msg)}</pre>")
        out.append("<p class='help'>" + _("A blueprint is a typical, a plain equipment or a single item detached from its project (structure, components, attributes, "
                                           "control data per role, internal lines): a .p15bp file in the library. Import writes the model files (then Load PFD and Load "
                                           "control model); imported attribute values are all 'proposed' (source blueprint).") + "</p>")
        lib = bpm.library(db.config)
        lib_codes = {b["code"] for b in lib}
        out.append(f"<h2>{_('Typicals of this project')}</h2>")
        typs = db.rows("SELECT DISTINCT typical, typical_name, instances, origin_blueprint, origin_version FROM v_typical ORDER BY typical")
        if typs:
            rows = []
            for t in typs:
                ref = t["origin_blueprint"] or (t["typical"] if t["typical"] in lib_codes else None)
                cmp_ = (f"<a class='btn sec' href='/blueprints/diff/{quote(t['typical'])}'>{_('Compare with the library')}</a> " if ref else "")
                rows.append(f"<tr><td><b>{E(t['typical'])}</b></td><td>{E(t['typical_name'])}</td><td>{t['instances']}</td>"
                            f"<td class='k'>{E(t['origin_blueprint'] or '')} {E(t['origin_version'] or '')}</td>"
                            f"<td>{cmp_}<form class='inline' method='post' action='/blueprints/export'><input type='hidden' name='code' value='{E(t['typical'])}'>"
                            f"<label class='inline' style='display:inline;font-weight:normal'><input type='checkbox' name='force'> {_('overwrite')}</label> "
                            f"<button class='btn sec'>{_('Export to the library')}</button></form></td></tr>")
            out.append(f"<table class='nodt'><thead><tr><th>{_('Code')}</th><th>{_('Name')}</th><th>{_('Instances')}</th><th>{_('Origin')}</th><th></th></tr></thead><tbody>{''.join(rows)}</tbody></table>")
        else:
            out.append("<p>" + _("No typicals (load a PFD model with a 'typicals' section, or make one: openpnid typicalize <equipment id> --code CODE).") + "</p>")
        eqs = db.rows("SELECT equipment_id, unit_full, name, tagged_items FROM v_equipment WHERE status = 'active' AND typical IS NULL AND tagged_items > 0 ORDER BY equipment_id")
        if eqs:
            opts = "".join(f"<option value='{e['equipment_id']}'>#{e['equipment_id']} {E(e['unit_full'])} {E(e['name'])} ({e['tagged_items']})</option>" for e in eqs)
            out.append(f"<h2>{_('Plain equipment')}</h2><p><form method='post' action='/blueprints/typicalize' class='inline'>"
                       f"<select name='equipment' style='max-width:420px'>{opts}</select> {_('code')} <input type='text' name='code' placeholder='VAC_SYS' style='max-width:160px'> "
                       f"<button class='btn sec'>{_('Typicalize')}</button> <span class='help'>{_('roles proposed by class (rename them in the PFD model), tags kept; then Load PFD')}</span></form></p>")
            out.append(f"<p><form method='post' action='/blueprints/export' class='inline'><select name='equipment' style='max-width:420px'>{opts}</select> {_('code')} "
                       f"<input type='text' name='code' placeholder='BUFFER' style='max-width:160px'> <label class='inline' style='display:inline;font-weight:normal'><input type='checkbox' name='force'> {_('overwrite')}</label> "
                       f"<button class='btn sec'>{_('Export the equipment as a blueprint')}</button> <span class='help'>{_('the equipment stays as it is; its objects, control rows and internal lines go to the library (kind equipment)')}</span></form></p>")
        tags = db.rows("SELECT t.tag15p, se.name FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id "
                       "WHERE se.status = 'active' AND e.typical_code IS NULL ORDER BY t.tag15p")
        if tags:
            out.append(f"<p><form method='post' action='/blueprints/export' class='inline'>{_('One tagged item')}: <input type='text' name='item' list='dl-bp-tags' placeholder='30010TT001' style='max-width:160px'>"
                       f"<datalist id='dl-bp-tags'>{''.join(f'<option value=' + chr(39) + E(r['tag15p']) + chr(39) + '>' + E(r['name']) + '</option>' for r in tags)}</datalist> "
                       f"{_('code')} <input type='text' name='code' placeholder='TT_STD' style='max-width:160px'> <label class='inline' style='display:inline;font-weight:normal'><input type='checkbox' name='force'> {_('overwrite')}</label> "
                       f"<button class='btn sec'>{_('Export the item as a blueprint')}</button></form></p>")
        out.append(f"<h2>{_('Library')}</h2><p class='k'>{E(', '.join(str(f) for f in bpm.library_folders(db.config)))}</p>")
        ends = [f"{r['tag15p']}:{r['nozzle']}" for r in db.rows("SELECT tag15p, nozzle FROM v_nozzle ORDER BY tag15p, nozzle")] + \
               [r["code"] for r in db.rows("SELECT code FROM terminal WHERE kind IN ('process', 'utility') ORDER BY code")]
        out.append("<datalist id='dl-conn-ends'>" + "".join(f"<option value='{E(x)}'>" for x in ends) + "</datalist>")     # 0.11.13: ports -> ends
        if lib:
            units = db.rows("SELECT c.code || u.code AS full, u.name FROM unit u JOIN cell c ON c.id = u.cell_id ORDER BY full")
            uopts = "".join(f"<option value='{E(u['full'])}'>{E(u['full'])} {E(u['name'])}</option>" for u in units)
            eopts = "".join(f"<option value='{e['equipment_id']}'>#{e['equipment_id']} {E(e['name'])}</option>" for e in eqs)
            rows = []
            for b in lib:
                layers = " ".join(f"<label style='display:inline;font-weight:normal'><input type='checkbox' name='layers' value='{l}' checked> {l}</label>" for l in bpm.LAYERS)
                imp = (f"<form class='inline' method='post' action='/blueprints/import'><input type='hidden' name='what' value='{E(b['path'])}'>{layers}<br>"
                       f"{_('as typical')} <input type='text' name='as_code' placeholder='{E(b['code'])}' style='max-width:120px'> <button class='btn'>{_('Import')}</button> · "
                       f"{_('as equipment in')} <select name='unit' style='width:auto'>{uopts}</select> <input type='text' name='name' placeholder='{E(_('name (optional)'))}' style='max-width:140px'> "
                       + ((f"<br><span class='k'>{_('ports → ends in this project (as equipment)')}:</span> " + " ".join(
                           f"{E(pt['code'])} <input type='text' name='port.{E(pt['code'])}' list='dl-conn-ends' placeholder='{'TAG:N2' if pt['direction'] == 'in' else 'TAG:N1'}' style='max-width:130px'>"
                           for pt in b.get("ports", [])) + "<br>") if b.get("ports") else "")
                       + f"<button class='btn sec' name='mode' value='equipment'>{_('Import as equipment')}</button>"
                       + (f" · {_('into')} <select name='into' style='width:auto'><option value=''>—</option>{eopts}</select> <button class='btn sec' name='mode' value='into'>{_('Add to it')}</button>" if eopts else "")
                       + "</form>")
                mgmt = (f"<a class='btn sec' href='/blueprints/show/{quote(b['code'])}'>{_('details')}</a> "
                        f"<form class='inline' method='post' action='/blueprints/rename'><input type='hidden' name='what' value='{E(b['path'])}'>"
                        f"<input type='text' name='new_code' placeholder='{E(_('new code'))}' style='max-width:110px'> <button class='btn sec'>{_('rename')}</button></form> "
                        f"<form class='inline' method='post' action='/blueprints/delete' onsubmit=\"return confirm('{E(_('Delete this blueprint from the library?'))}')\">"
                        f"<input type='hidden' name='what' value='{E(b['path'])}'><button class='btn del'>{_('delete')}</button></form>")
                rows.append(f"<tr><td><b>{E(b['code'])}</b><br><span class='k'>{E(b.get('kind', 'typical'))}</span></td><td>{E(b['name'])}</td><td>{E(b['version'])}</td><td>{b['objects']}</td>"
                            f"<td class='k'>{E(b['origin_project'])}</td><td>{imp}</td><td>{mgmt}</td></tr>")
            out.append(f"<table class='nodt'><thead><tr><th>{_('Code')}</th><th>{_('Name')}</th><th>{_('Version')}</th><th>{_('Objects')}</th><th>{_('From')}</th><th>{_('Import')}</th><th></th></tr></thead><tbody>{''.join(rows)}</tbody></table>")
        else:
            out.append("<p>" + _("The library is empty.") + "</p>")
        out.append(f"<p><form method='post' action='/blueprints/import' class='inline'>{_('Import a file')}: <input type='text' name='what' placeholder='/path/to/CODE.p15bp' style='max-width:420px'> "
                   f"{_('as')} <input type='text' name='as_code' style='max-width:140px'> <button class='btn sec'>{_('Import')}</button></form></p>")
        return "".join(out)

    def _bp_import_preview(self, db, form: dict, multi: dict) -> str:
        """0.15.49 (point 40, as the assemblies of OpenPlant): before an import, the objects that will arrive — class, role, name and
        description editable, where they go — then Import (the attributes arrive 'proposed', as always)."""
        from .. import blueprint as bpm
        try:
            pv = bpm.preview_objects(form.get("what", ""), db.config)
        except (OSError, ValueError, KeyError) as e:
            return f"<div class='banner'>{E(str(e))}</div><p><a class='btn sec' href='/blueprints'>{E(_('back'))}</a></p>"
        mode = form.get("mode") or "typical"
        if mode == "typical":
            where = _("as the typical {code}").format(code=(form.get("as_code") or "").strip() or pv["code"])
        elif mode == "into":
            where = _("into the equipment #{id}").format(id=form.get("into") or "?")
        else:
            where = _("as a new equipment in unit {unit}").format(unit=form.get("unit") or "?") + (f" — {form.get('name')}" if form.get("name") else "")
        hidden = "".join(f"<input type='hidden' name='{E(k)}' value='{E(v)}'>" for k, vs in multi.items() for v in vs if k not in ("confirm",) and not k.startswith(("bp_name.", "bp_service.")))
        rows = "".join(f"<tr><td>{E(o['class'])}</td><td class='k'>{E(o['role'])}</td>"
                       f"<td><input name='bp_name.{o['index']}' value='{E(o['name'])}' style='min-width:260px'></td>"
                       f"<td><input name='bp_service.{o['index']}' value='{E(o['service'])}' style='min-width:260px'></td></tr>" for o in pv["objects"])
        note = _("Change the names and descriptions now if you want: they are written so. In a typical, {n} in a name is the number of the instance. "
                 "Attribute values arrive 'proposed' (source blueprint); tags come from the Load.")
        return (f"<p><b>{E(pv['code'])}</b> {E(pv['name'])} — {E(where)}</p><form method='post' action='/blueprints/import'>{hidden}"
                f"<input type='hidden' name='confirm' value='1'><table class='nodt' data-nofilter='1'><thead><tr><th>{E(_('class'))}</th><th>{E(_('role'))}</th>"
                f"<th>{E(_('name'))}</th><th>{E(_('description'))}</th></tr></thead><tbody>{rows}</tbody></table><p class='help'>{E(note)}</p>"
                f"<button class='btn'>{E(_('Import'))}</button> <a class='btn sec' href='/blueprints'>{E(_('Cancel'))}</a></form>")

    def blueprint_show(self, db, code: str) -> str:
        """0.11.9: one blueprint of the library, in full."""
        from .. import blueprint as bpm
        r = bpm.show(code, db.config)
        bp = r["blueprint"]
        head = (f"<p><a href='/blueprints'>← {_('Blueprints')}</a></p><p class='k'>{E(r['path'])} · {_('kind')} {E(bp.get('kind', 'typical'))} · "
                f"{_('version')} {E(str(bp.get('version', '')))} · hash <code>{E(str(bp.get('hash', '')))}</code> · {E(str(bp.get('origin_project', '')))}</p>")
        rows = "".join(f"<tr><td><b>{E(str(s.get('role', '')))}</b></td><td>{E(str(s.get('class', '')))}</td><td>{E(str(s.get('name', '')))}</td><td>{E(str(s.get('behaviour', '')))}</td>"
                       f"<td>{E(', '.join(f'{k} = {tables.attr_text(v)}' for k, v in (s.get('attrs') or {}).items()))}</td>"
                       f"<td>{E(', '.join(str(c.get('name')) for c in s.get('components', []) or []))}</td>"
                       f"<td>{E(str(s.get('pv', '')))} {E(', '.join(str(o.get('tag')) for o in s.get('outputs', []) or []))} {E(str(s.get('drives', '')))}</td></tr>"
                       for s in bp.get("sub", []))
        objs = (f"<h2>{_('Objects')}</h2><table class='nodt'><thead><tr><th>{_('role')}</th><th>{_('class')}</th><th>{_('name')}</th><th>{_('behaviour')}</th>"
                f"<th>{_('attributes')}</th><th>{_('components')}</th><th>{_('pv / outputs / drives')}</th></tr></thead><tbody>{rows}</tbody></table>")
        ctrl = "".join(f"<h3>{E(sec)} ({len(rows_)})</h3><pre class='out'>{E(json.dumps(rows_, indent=1, ensure_ascii=False)[:6000])}</pre>" for sec, rows_ in r["ctrl"].items())
        lines = f"<h2>{_('Lines')} ({len(r['lines'])})</h2><pre class='out'>{E(json.dumps(r['lines'], indent=1, ensure_ascii=False)[:6000])}</pre>" if r["lines"] else ""
        return head + objs + (f"<h2>{_('Control rows')}</h2>" + ctrl if ctrl else "") + lines + f"<h2>README</h2><pre class='out'>{E(r['readme'])}</pre>"

    def blueprint_diff(self, db, code: str, what: str | None, msg: str | None = None, error: str | None = None) -> str:
        """0.11.9: the project typical against its library blueprint, with the two ways to align them."""
        from .. import blueprint as bpm
        out = [f"<p><a href='/blueprints'>← {_('Blueprints')}</a></p>"]
        if error:
            out.append(f"<div class='banner'>{E(error)}</div>")
        if msg:
            out.append(f"<pre class='out'>{E(msg)}</pre>")
        try:
            r = bpm.diff(db, code, what)
        except (KeyError, FileNotFoundError, ValueError) as e:
            return "".join(out) + f"<div class='banner'>{E(str(e.args[0] if e.args else e))}</div>"
        imp = r["imported"]
        out.append(f"<p class='k'>{_('typical')} <b>{E(code)}</b> · {_('blueprint')} <b>{E(r['blueprint'])}</b> {E(str(r['version'] or ''))} — {E(r['path'])}<br>"
                   f"{_('imported')}: {_('version')} {E(str(imp.get('version', '?')))}, hash <code>{E(str(imp.get('hash', '?')))}</code> · {_('blueprint hash')} <code>{E(str(r['hash']))}</code></p>")
        if r["same"]:
            out.append(f"<p class='ok'><b>{_('No differences')}</b></p>")
        else:
            rows = "".join(f"<tr><td class='k'>{E(k)}</td><td>{E(t)}</td></tr>" for k, t in r["items"])
            out.append(f"<table class='nodt'><thead><tr><th>{_('what')}</th><th>{_('difference')}</th></tr></thead><tbody>{rows}</tbody></table>")
        layers = " ".join(f"<label style='display:inline;font-weight:normal'><input type='checkbox' name='layers' value='{l}' checked> {l}</label>" for l in bpm.LAYERS)
        out.append(f"<h2>{_('Align them')}</h2>"
                   f"<form method='post' action='/blueprints/update' class='inline'><input type='hidden' name='code' value='{E(code)}'><input type='hidden' name='what' value='{E(what or '')}'>"
                   f"{layers} <button class='btn' onclick=\"return confirm('{E(_('Replace the typical with the blueprint for these layers? Its instances follow at the PFD Load.'))}')\">{_('Update the typical from the blueprint')}</button></form> · "
                   f"<form method='post' action='/blueprints/export' class='inline'><input type='hidden' name='code' value='{E(code)}'><input type='hidden' name='force' value='1'><input type='hidden' name='back' value='/blueprints/diff/{quote(code)}'>"
                   f"<button class='btn sec'>{_('Update the blueprint from the typical (overwrite)')}</button></form>"
                   f"<p class='help'>{_('A typical corrected from its blueprint corrects its instances at the next PFD Load; an equipment imported as a copy does not follow the blueprint.')}</p>")
        return "".join(out)

    # ------------------------------------------------------- connections (0.11.10)
    def _drawn_proposals(self, db, piping: dict) -> list[dict]:
        from ..pid import drawn
        code = db.scalar("SELECT code FROM project")
        target = db.root / db.config["paths"].get("pid", "03_schematics/pid") / f"{code}-PID-001.drawio"
        if not target.exists():
            return []
        try:
            return drawn.proposals(db, ET.parse(target).getroot(), piping)
        except ET.ParseError:
            return []

    def _drawn_section(self, db, piping: dict) -> str:
        props = self._drawn_proposals(db, piping)
        if not props:
            return ""
        cls = {"new": "", "exists": "k", "accepted": "k"}
        rows = "".join(
            f"<tr><td>{p_['n']}</td><td><b class='{cls.get(p_['status'], 'warn')}'>{E(p_['status'])}</b></td><td>{E(p_['from'])}</td><td>{E(', '.join(p_['through']))}</td>"
            f"<td>{E(p_['to'])}</td><td>{E(p_['typical'] or '')}</td><td>{E(str(p_['dn'] or ''))}</td><td>{E(p_['service'] or '')}</td><td class='k'>{E(p_['page_name'])}</td>"
            f"<td class='k'>{E(p_['note'])}</td><td class='acts'>"
            + f"<form class='inline' method='post' action='/connections/drawn/delete'{cards.close_first()}><input type='hidden' name='n' value='{p_['n']}'>"
              f"<button class='rowx' title='{E(_('delete these hand-drawn edges from the drawing'))}'>&times;</button></form> "
            + (f"<form class='inline' method='post' action='/connections/drawn'><input type='hidden' name='n' value='{p_['n']}'>"
                                                         f"<button class='btn sec'>{_('Accept')}</button></form>" if p_["status"] == "new" else "") + "</td></tr>"
            for p_ in props)
        n_new = sum(1 for p_ in props if p_["status"] == "new")
        all_btn = (f"<form class='inline' method='post' action='/connections/drawn'><input type='hidden' name='n' value='all'>"
                   f"<button class='btn'>{_('Accept all new ({n})').format(n=n_new)}</button></form>") if n_new > 1 else ""
        return (f"<h2>{_('Drawn in the P&ID')} <span class='k'>{len(props)}</span></h2>"
                f"<p class='help'>{E(_('Edges drawn by hand between nozzles on the unit and typical pages of the P&ID. Accept writes the line to the piping model; Load the piping model, then the P&ID: the hand edge becomes the generated line and keeps its route.'))}</p>"
                f"{all_btn}<table class='nodt'><thead><tr><th>#</th><th>{_('status')}</th><th>{_('from')}</th><th>{_('through')}</th><th>{_('to')}</th><th>{_('typical')}</th>"
                f"<th>DN</th><th>{_('service')}</th><th>{_('page')}</th><th>{_('note')}</th><th></th></tr></thead><tbody>{rows}</tbody></table>")

    def dexpi_page(self, db, q: dict, proposal=None, path: str = "", error: str | None = None) -> str:
        """0.12.1 / 0.12.2: the DEXPI files of the project, the export button, the import (proposal, then apply)."""
        folder = db.root / db.config["paths"].get("dexpi", "03_schematics/dexpi")
        files = sorted(folder.glob("*.xml")) if folder.is_dir() else []
        out = [f"<p class='help'>{E(_('DEXPI is the standard exchange format of intelligent P&IDs (Proteus XML). The export writes one file per P&ID sheet; the import reads a DEXPI file from another tool (DEXPI 1.3 Proteus or DEXPI 2.0.1) and proposes equipment, nozzles, valves, instruments and lines for the model files.'))}</p>"]
        if error:
            out.append(f"<div class='banner'>{E(error)}</div>")
        for k in ("msg",):
            if q.get(k):
                out.append(f"<div class='banner ok'>{E(q[k][0])}</div>")
                from . import parts_project                       # 0.15.68 (point 60): after the import, the catalog
                out.append(parts_project.match_banner(db))
        out.append(f"<h2>{_('Export')}</h2><form class='inline' method='post' action='/run/dexpi'><button class='btn'>{_('Export DEXPI (one file per sheet)')}</button></form> "
                   f"<form class='inline' method='post' action='/run/dexpi_plant'><button class='btn sec'>{_('Whole plant in one file')}</button></form>"
                   f"<p class='help'>{E(_('DEXPI 2.0.1 (the XML of the newer tools), beside the files above:'))} "      # 0.15.135
                   f"<form class='inline' method='post' action='/run/dexpi2'><button class='btn sec'>{_('Export DEXPI 2.0 (one file per sheet)')}</button></form> "
                   f"<form class='inline' method='post' action='/run/dexpi2_plant'><button class='btn sec'>{_('DEXPI 2.0, whole plant')}</button></form></p>")
        cf = db.root / db.config.get("paths", {}).get("lists", "04_lists") / "cfihos"          # 0.16.41 (point 94): CFIHOS 2.0 tables
        out.append(f"<h2>{_('CFIHOS 2.0 tables')}</h2><p class='help'>{E(_('The tags, the lines and the values with a CFIHOS name as CSV files in {folder}, for the handover to the owner — by name only: no code of the CFIHOS library; what has no CFIHOS name is counted in cfihos_report.txt.').format(folder=cf.relative_to(db.root).as_posix()))}</p>"
                   f"<form class='inline' method='post' action='/run/cfihos'><input type='hidden' name='back' value='/dexpi'><button class='btn sec'>{_('Export CFIHOS 2.0 tables')}</button></form>"
                   + ("".join(f" <a class='k' href='/file/{E(f.relative_to(db.root).as_posix())}'>{E(f.name)}</a>" for f in sorted(cf.glob('*')) if f.is_file()) if cf.is_dir() else ""))
        out.append(f"<p class='help'>{E(_('Import: a folder with the same CSV tables (from another system, or exported here). The tag of the file becomes the client tag; an object that has it is updated, the others are made in an equipment Imported from CFIHOS of their unit — everything proposed, nothing deleted, lines updated (not made).'))}</p>"     # 0.16.61
                   f"<form method='post' action='/cfihos/import'><input type='text' name='folder' placeholder='{E(_('folder of the CSV tables'))}' style='max-width:420px'> "
                   f"<label class='inline' style='display:inline;font-weight:normal'><input type='checkbox' name='create_missing'> {E(_('create the units it names'))}</label> "
                   f"<button class='btn sec' name='go' value='preview'>{E(_('Preview'))}</button> <button class='btn' name='go' value='import'>{E(_('Import'))}</button></form>")
        if files:
            rows = "".join(f"<tr><td>{E(f.name)}</td><td class='k'>{f.stat().st_size // 1024 + 1} kB</td>"
                           f"<td class='k'>{E(datetime.fromtimestamp(f.stat().st_mtime).strftime('%d/%m %H:%M'))}</td></tr>" for f in files)
            out.append(f"<p class='k'>{E(str(folder.relative_to(db.root).as_posix()))}</p><table class='nodt'><thead><tr><th>{_('file')}</th><th>{_('size')}</th><th>{_('written')}</th></tr></thead><tbody>{rows}</tbody></table>")
        units = db.rows("SELECT c.code || u.code AS full, u.name FROM unit u JOIN cell c ON c.id = u.cell_id ORDER BY full")
        uopts = "".join(f"<option value='{E(u['full'])}'>{E(u['full'])} {E(u['name'])}</option>" for u in units)
        out.append(f"<h2>{_('Import')}</h2><p class='help'>{E(_('A drawing that is not DEXPI (a PDF, an image) is read by an importer of a plugin:'))} "      # 0.16.15
                   f"<a href='/import-file'>{E(_('Import from a file'))}</a></p>")
        out.append(f"<form method='post' action='/dexpi/read'>{_('DEXPI file on this computer')} "
                   f"<input type='text' name='path' value='{E(path)}' placeholder='/home/…/plant.xml' style='max-width:520px'> <button class='btn'>{_('Read')}</button></form>")
        if proposal is not None:
            sm = proposal.summary()
            out.append(f"<p><b>{E(proposal.drawing)}</b> — " + E(_("{equipment} equipment, {inline} in-line objects, {instruments} instruments, {lines} lines, {terminals} off-page ends").format(**sm)) + "</p>")
            rows = "".join(f"<tr><td>{E(e['class'])}</td><td>{E(e['tag'])}</td><td class='k'>{E(e['dexpi_class'])}</td><td>{E(', '.join(n['name'] for n in e['nozzles']))}</td></tr>" for e in proposal.equipment)
            rows += "".join(f"<tr><td>{E(e['class'])}</td><td>{E(e['tag'])}</td><td class='k'>{E(e['dexpi_class'])}</td><td></td></tr>" for e in proposal.inline)
            rows += "".join(f"<tr><td>{E(e['class'])}</td><td>{E(e['letters'])} {E(e['number'])}</td><td class='k'>ProcessInstrumentationFunction</td><td></td></tr>" for e in proposal.instruments)
            out.append(f"<table class='nodt'><thead><tr><th>{_('class')}</th><th>{_('DEXPI tag')}</th><th>{_('DEXPI class')}</th><th>{_('nozzles')}</th></tr></thead><tbody>{rows}</tbody></table>")
            if proposal.notes:
                out.append("<ul>" + "".join(f"<li class='k'>{E(n)}</li>" for n in proposal.notes) + "</ul>")
            out.append(f"<form method='post' action='/dexpi/apply'><input type='hidden' name='path' value='{E(path)}'>{_('import into unit')} "
                       f"<select name='unit' style='width:auto'>{uopts}</select> <button class='btn'>{_('Import into the model files')}</button> "
                       f"<span class='help'>{E(_('Writes the PFD model (one equipment per DEXPI equipment, one for the valves and instruments), the battery limits in the BFD model, loads them, then writes the lines into the piping model: Load the piping model afterwards.'))}</span></form>")
        return "".join(out)

    def connections(self, db, q: dict) -> str:
        from ..ops import connections as cn
        models = Models(db)
        piping = models.files["piping"].data
        orph = cn.orphans(db)
        used = set()                                             # ends already used by lines of the FILE (loaded or not, drafts included)
        for ln in piping.get("lines", []):
            if ln.get("typical"):
                continue
            used |= {str(ln.get("from") or ""), str(ln.get("to") or "")} | {str(x) for x in (ln.get("inline") or [])}
        for ln in models.files["ctrl"].data.get("connections", []):                  # 0.11.11: signal / power rows of the file
            used |= {str(ln.get("from") or ""), str(ln.get("to") or "")}
        pending = [o for o in orph if o["ref"] in used]
        orph = [o for o in orph if o["ref"] not in used]
        sysl = cn.systems(db)
        # 0.12.3: filters on cell, unit, equipment, class (category), kind, service — all server side, kept in the links
        fq = {k: (q.get(k) or [""])[0] for k in ("cell", "unit", "equipment", "class", "kind", "service")}
        for o in orph:
            o["cell"] = (o["unit"] or "")[:2]
        def keep(o, skip=None):
            for k, v in fq.items():
                if not v or k == skip:
                    continue
                if k == "service" and o["service"] != v:
                    return False
                if k != "service" and str(o.get(k) or "") != v:
                    return False
            return True
        shown = [o for o in orph if keep(o)]
        msg, err = (q.get("msg") or [None])[0], (q.get("error") or [None])[0]
        out = []
        if err:
            out.append(f"<div class='banner'>{E(err)}</div>")
        if msg:
            out.append(f"<div class='banner' style='background:#eaf6e6;border-color:#18a303;white-space:pre-line'>{E(msg)}</div>")
        out.append("<p class='help'>" + _("What each component is connected to. Fluids: a line goes from an outlet or a battery-limit terminal to an inlet, an in-line object "
                                           "(valve, in-line instrument: it does not end the line) or a terminal; it is written in the piping model with the service proposed "
                                           "(class, DN and values in its form, the number at the piping Load); the header of a utility is a terminal of kind utility (BL-STEAM…). "
                                           "Signals and power (0.11.11): a signal / electrical component connects to a channel of a control terminal (PLC-01:AI03), a feeder of an "
                                           "electrical terminal (MCC-01:F12) or a component of another item (VSD → motor); written in the control model, section connections.") + "</p>")
        if sysl:
            out.append(f"<p class='k'>{_('Systems')}: " + " · ".join(f"<b>{E(x['code'])}</b> {E(x['name'])} ({E(x['kind'])}, {x['n']})" for x in sysl)
                       + f" — <span class='help'>{E(_('channels are free text after the colon: PLC-01:AI03, MCC-01:F12'))}</span></p>")
        else:
            out.append(f"<p class='k'>{E(_('No PLC or MCC yet: add a BFD terminal of kind control (PLC-01) or electrical (MCC-01) to connect signals and power.'))}</p>")
        out.append(by_role_box(db, orph))                        # 0.14.9: join and mount by role
        # --- connect form
        dl_from = "".join(f"<option value='{E(o['ref'])}'>{E(o['item'])} · {E(o['role'] or o['direction'])}{(' · ' + E(o['service'])) if o['service'] else ''}</option>"
                          for o in orph if o["direction"] in ("out", "bidir") or (o["kind"] == "terminal" and o["direction"] == "in"))
        dl_to = "".join(f"<option value='{E(o['ref'])}'>{E(o['item'])} · {E(o['role'] or o['direction'])}{(' · ' + E(o['service'])) if o['service'] else ''}</option>"
                        for o in orph if o["direction"] in ("in", "bidir") or (o["kind"] == "terminal" and o["direction"] == "out"))
        dl_sys = "".join(f"<option value='{E(x['code'])}:'>{E(x['name'])} ({E(x['kind'])}: {_('add the channel')})</option>" for x in sysl)
        dl_from += dl_sys
        dl_to += dl_sys
        dl_to += "".join(f"<option value='{E(t['ref'])}'>{E(t['label'])}</option>" for t in cn.mount_targets(db))      # 0.13.1
        inl_cls = tuple(db.catalog.get("inline_classes", []))
        inl = db.rows("SELECT t.tag15p, se.name FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.status = 'active' AND se.class_code IN (%s) ORDER BY t.tag15p"
                      % ",".join("?" * len(inl_cls)), inl_cls) if inl_cls else []
        dl_inl = "".join(f"<option value='{E(r['tag15p'])}'>{E(r['name'])} ({_('in-line')})</option>" for r in inl)
        services = "".join(f"<option value='{E(r['code'])}'>{E(r['title'])}</option>" for r in db.rows("SELECT code, title FROM line_service ORDER BY project, sort, code"))
        out.append(f"<h2>{_('Connect')}</h2><form method='post' action='/connections/connect' class='inline'>"
                   f"{_('from')} <input type='text' name='from' list='dl-from' value='{E((q.get('from') or [''])[0])}' placeholder='30010TK001:outlet · BL-STEAM · 30010HV001' style='width:300px'>"
                   f"<datalist id='dl-from'>{dl_from}{dl_inl}</datalist> "
                   f"{_('to')} <input type='text' name='to' list='dl-to' value='{E((q.get('to') or [''])[0])}' placeholder='30010PU001:suction · 30010HV001' style='width:300px'>"
                   f"<datalist id='dl-to'>{dl_to}{dl_inl}</datalist> "
                   f"{_('service / type')} <input type='text' name='service' list='dl-svc' placeholder='{E(_('(proposed)'))}' style='width:170px'>"
                   f"<datalist id='dl-svc'>{services}<option value='4-20 mA'><option value='4-20 mA HART'><option value='PROFINET'><option value='switch contact'><option value='24 V DC'><option value='400 V 3ph'></datalist> "
                   f"<button class='btn'>{_('Connect')}</button></form>"
                   f"<p class='help'>{E(_('An outlet that already feeds a line gets a tee (the existing line is cut, the new branch starts from the tee). A bare tag is an in-line object: tank:outlet -> valve opens a line, valve -> pump closes it.'))} {E(_('An object that is mounted, not piped (an instrument, a cap): its tag in from, and in to the nozzle that carries it (30010TK001:N7) or a line — L0012 for a new tap, L0012:T3 for that open tap; no line is made, the model is loaded at once.'))}</p>")
        # --- drafts
        dr = cn.drafts(piping)
        if dr:
            rows = "".join(f"<tr><td><a class='rowlink' href='/model/piping/lines/{i}/edit'>{E(str(ln.get('from')))}</a></td><td>{E(', '.join(ln.get('inline') or []))}</td>"
                           f"<td>{E(str(ln.get('service') or ''))}</td><td class='k'>{E(_('connect {tag} to its downstream end').format(tag=(ln.get('inline') or ['?'])[-1]))}</td></tr>" for i, ln in dr)
            out.append(f"<h2>{_('Open lines (to complete)')} <span class='k'>{len(dr)}</span></h2><table class='nodt'><thead><tr><th>{_('from')}</th><th>{_('through')}</th><th>{_('service')}</th><th></th></tr></thead><tbody>{rows}</tbody></table>")
        # --- 0.15.15: valves between two lines
        from ..ops import join as jn
        prs = jn.pairs(db, models.files["pfd"].data, piping)
        if prs:
            lines_ = piping.get("lines", [])
            rows = [[Raw(f"<span class='tag'>{E(p_['valve'])}</span>"), p_["item"] or "", p_["cls"], jn.line_label(lines_[p_["a"]]), jn.line_label(lines_[p_["b"]])] for p_ in prs]
            links = [f"<a class='btn sec' href='{E(self._join_link(p_['valve'], '/connections'))}'>{E(_('Join through the valve'))}</a>" for p_ in prs]
            apart = {p_["valve"]: jn.differs(piping, p_) for p_ in prs}
            rows = [r + [apart[p_["valve"]] or ""] for r, p_ in zip(rows, prs)]
            n_ok = sum(1 for v in apart.values() if not v)
            every = ""
            if n_ok:                                         # 0.15.32: all of them at once, the first line kept
                every = (f"<form method='post' action='/join-all'><p class='help'>{E(_('Join all: every valve of the list goes in-line, each pair becomes one line with the number and the data of the FIRST line (the one that reaches the valve); the second line is deleted and its number retired. A valve where the pipe class or the service changes stays between its two lines (a spec break).'))}</p>"
                         f"<p><label><input type='checkbox' name='confirm' value='1'> {E(_('Join {n} pair(s): the second lines are deleted and their numbers retired').format(n=n_ok))}</label> "
                         f"<button class='btn'>{E(_('Join all through their valves'))}</button></p></form>")
            out.append(f"<h2>{_('Valves between two lines')} <span class='k'>{len(prs)}</span></h2>"
                       f"<p class='help'>{E(_('Each of these objects ends a line and starts another: the two can be one line with the object in-line. You choose which line keeps its number and data.'))}</p>"
                       + self.table("joinv", [_("tag"), _("item"), _("class"), _("line in"), _("line out"), _("kept apart")], rows, links) + every)
        # --- lines drawn by hand in the P&ID (0.11.13): the drawing proposes, the database confirms
        out.append(self._drawn_section(db, piping))
        # --- orphans: filter bar (options from the rows the other filters leave), summary by equipment until something is chosen
        labels = {"cell": _("cell"), "unit": _("unit"), "equipment": _("equipment"), "class": _("class"), "kind": _("kind"), "service": _("service")}
        kinds = {"nozzle": _("nozzle"), "inline": _("in-line object"), "mount": _("to mount"), "signal": _("signal"), "electrical": _("power"), "terminal": _("terminal")}
        sels = []
        for k, lab in labels.items():
            vals = sorted({str(o.get(k) or "") for o in orph if keep(o, skip=k)} - {""})
            if k == "service":
                vals = sorted({o["service"] for o in orph if keep(o, skip=k) and o["service"]})
            opts = "".join(f"<option value='{E(v)}' {'selected' if v == fq[k] else ''}>{E(kinds.get(v, v) if k == 'kind' else v)}</option>" for v in vals)
            sels.append(f"{E(lab)} <select name='{k}' style='width:auto;max-width:220px' onchange='this.form.submit()'><option value=''>{_('all')}</option>{opts}</select>")
        clear = f" <a class='btn sec' href='/connections'>{_('clear filters')}</a>" if any(fq.values()) else ""
        filt = f"<form method='get' action='/connections' class='inline'>{' '.join(sels)}{clear}</form>"

        def keep_q(**extra):
            d = {k: v for k, v in fq.items() if v}
            d.update(extra)
            return "&".join(f"{k}={quote(str(v))}" for k, v in d.items() if v)
        note = (f"<p class='k'>{E(_('{n} end(s) are on lines written in the piping model but not loaded yet: Load the piping model.').format(n=len(pending)))}</p>" if pending else "")
        dead = self._guide(models).dead_ends()                                        # 0.13.11: deleted before the clean-up existed
        if dead:
            out.append("<div class='banner'>" + E(_("{n} end(s) of the lines name an object that was deleted ({refs}): the piping Load skips those lines. "
                                                   "Open those ends — the lines stay, to be attached again.")
                                                 .format(n=len(dead), refs=", ".join(sorted({d["ref"] for d in dead})[:6]) + (" …" if len({d["ref"] for d in dead}) > 6 else "")))
                       + f" <form class='inline' method='post' action='/connections/open-ends'><button class='btn'>{E(_('Open these ends'))}</button></form></div>")
        opened = db.rows("SELECT number4, from_label, to_label, service, dn, from_ref, to_ref, typical AS typical_code FROM v_line WHERE status = 'active' "
                         "AND (from_ref = '' OR to_ref = '') ORDER BY number")           # 0.13.11
        if opened:
            g = self._guide(models)
            orow = []
            for r in opened:
                i = g._line_index(r["number4"])
                if i is None and r["typical_code"]:
                    i = next((k for k, ln in enumerate(piping.get("lines", [])) if ln.get("typical") == r["typical_code"]
                              and int(r["number4"]) in {int(v) for v in (ln.get("numbers") or {}).values() if str(v).isdigit()}), None)
                link = Raw(f"<a class='rowlink' href='/model/piping/lines/{i}/edit'>{E(r['number4'])}</a>") if i is not None else r["number4"]
                orow.append([link, r["from_label"], r["to_label"], r["service"] or "", f"DN{r['dn']}" if r["dn"] else "", r["typical_code"] or ""])
            out.append(f"<h2>{_('Lines with an open end')} <span class='k'>{len(opened)}</span></h2>"
                       f"<p class='help'>{E(_('The object these lines ended at was deleted. Open the form of the object they must reach, press Connect on its nozzle and choose “attach this line here”; or write the end in the form of the line. A line of a typical is attached once, on the typical.'))}</p>"
                       + self.table("openends", [_("line"), _("from"), _("to"), _("service"), _("DN"), _("typical")], orow))
        head = f"<h2>{_('Orphans — what has no line / connection yet')} <span class='k'>{len(shown)} / {len(orph)}</span></h2>{note}<p>{filt}</p>"
        if not orph:
            out.append(head + f"<p class='ok'>{_('Nothing orphan: every required nozzle and every terminal has its line.')}</p>")
        elif not any(fq.values()) and len(orph) > 40:            # the start of a project: everything is orphan — a summary first
            groups = {}
            for o in orph:
                g = groups.setdefault((o["cell"], o["unit"], o["equipment"] or _("(battery limits)")), {"nozzle": 0, "inline": 0, "mount": 0, "signal": 0, "electrical": 0, "terminal": 0, "classes": set()})
                g[o["kind"]] = g.get(o["kind"], 0) + 1
                g["classes"].add(o["class"])
            rows = []
            for (cell, un, eq), g in sorted(groups.items(), key=lambda kv: (kv[0][1] or "~", kv[0][2])):
                link = f"/connections?{keep_q(equipment=eq)}" if eq != _("(battery limits)") else f"/connections?{keep_q(kind='terminal')}"
                rows.append([cell, un, Raw(f"<a class='rowlink' href='{link}'>{E(eq)}</a>"), ", ".join(sorted(g["classes"])),
                             g["nozzle"] or "", g["inline"] or "", g["mount"] or "", g["signal"] or "", g["electrical"] or "", g["terminal"] or ""])
            out.append(head + f"<p class='help'>{E(_('Many open ends: choose a cell, unit, equipment, class or kind above, or click an equipment, to list its ends one by one.'))}</p>"
                       + self.table("orphsum", [_("cell"), _("unit"), _("equipment"), _("classes"), _("nozzles"), _("in-line"), _("to mount"), _("signals"), _("power"), _("terminals")], rows))
        else:
            rows = []
            for o in shown:
                pick = (f"<a class='btn sec' href='/connections?{keep_q(**{'from': o['ref']})}' title='{E(_('put it in the from field'))}'>{_('from')}</a> "
                        f"<a class='btn sec' href='/connections?{keep_q(to=o['ref'])}' title='{E(_('put it in the to field'))}'>{_('to')}</a>")
                if o["kind"] == "nozzle":                      # 0.13.6: the guided connection, from this nozzle
                    pick += (f" <a class='btn' href='/connect?from={quote(o['ref'], safe='')}&back={quote('/connections', safe='')}' "
                             f"title='{E(_('choose what this nozzle is piped to, among what is free'))}'>{E(_('Connect'))}</a>")
                rows.append([o["cell"], o["unit"], o["equipment"], o["tag"] if o["kind"] != "terminal" else "", o["item"], o["class"] if o["kind"] != "terminal" else _("terminal ({kind})").format(kind=o["class"]),
                             o["nozzle"] if o["kind"] != "terminal" else o["ref"], kinds.get(o["kind"], o["kind"]), o["role"], o["direction"], o["service"], Raw(pick)])
            out.append(head + self.table("orph", [_("cell"), _("unit"), _("equipment"), _("tag"), _("item"), _("class"), _("nozzle / end"), _("kind"),
                                                  _("role / utility"), _("direction"), _("service / type proposed"), ""], rows))
        # --- connected
        con = cn.connected(db)
        rows = [[r["number4"], r["from_label"], r["inline_items"] or "", r["to_label"], r["service"] or "", r["network"] or "", r["unit_full"] or ""] for r in con]
        drives = db.rows("SELECT machine, motor, vsd FROM v_drive_train WHERE motor IS NOT NULL ORDER BY machine")
        out.append(f"<h2>{_('Connected')} <span class='k'>{len(con)}</span></h2>"
                   + (self.table("conn", [_("line"), _("from"), _("through"), _("to"), _("service"), _("network"), _("unit")], rows) if rows else f"<p class='k'>{_('No lines yet.')}</p>"))
        if drives:
            out.append(f"<h3>{_('Shafts (drive trains)')}</h3><p class='k'>" + " · ".join(f"{E(d['machine'])} ← {E(d['motor'])}" + (f" ← {E(d['vsd'])}" if d["vsd"] else "") for d in drives) + "</p>")
        sig = db.rows("SELECT kind, from_ref, to_ref, type, cable, unit_full FROM v_connection_row ORDER BY kind, from_ref")
        if sig:
            rows = [[r["kind"], r["from_ref"], r["to_ref"], r["type"] or "", r["cable"] or "", r["unit_full"] or ""] for r in sig]
            tbl = self.table("sigs", [_("kind"), _("from"), _("to"), _("type"), _("cable"), _("unit")], rows)
            links = "<a href='/view/v_io'>v_io</a> · <a href='/view/v_power'>v_power</a> · <a href='/view/v_connection'>v_connection</a>"   # i18n: skip
            out.append(f"<h3>{_('Signals and power')} <span class='k'>{len(sig)}</span></h3>{tbl}<p class='k'>{links} — {E(_('I/O list: Lists › I/O (io --ods)'))}</p>")
        return "".join(out)

    # ------------------------------------------------------------- schema
    def schema(self, db) -> str:
        from ..ods_export import VIEW_DOC
        ver = db.scalar("SELECT value FROM meta WHERE key = 'schema_version'")
        intro = _("schema {version} — tables read from the database itself (sqlite_master / PRAGMA); "
                  "the diagram is <code>webui/static/schema_er.svg</code> (Mermaid, crow's foot: dashed = polymorphic reference without FK).").format(version=E(ver or ""))
        out = [f"<p class='k'>{intro}</p>",
               zoomable("er", "/static/schema_er.svg", _("ER diagram")),
               f"<p><a href='/static/schema_er.svg' target='_blank'>{_('open the diagram alone')}</a> {_('(browser zoom)')} · "
               f"<a href='#tables'>{_('tables')}</a> · <a href='#views'>{_('views')}</a></p><h2 id='tables'>{_('Tables')}</h2>"]
        tables = [r["name"] for r in db.rows("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        out.append("<p>" + " · ".join(f"<a href='#t-{E(t)}'>{E(t)}</a>" for t in tables) + "</p>")
        for t in tables:
            fks = {}
            for fk in db.rows(f"PRAGMA foreign_key_list({t})"):
                fks[fk["from"]] = f"{fk['table']}.{fk['to'] or 'id'}" + (" " + _("(cascade)") if fk["on_delete"] == "CASCADE" else "")
            n = db.scalar(f"SELECT COUNT(*) FROM {t}")
            rows = []
            for c in db.rows(f"PRAGMA table_info({t})"):
                flags = ("PK " if c["pk"] else "") + ("NOT NULL " if c["notnull"] else "") + (f"default {c['dflt_value']}" if c["dflt_value"] is not None else "")
                rows.append(f"<tr><td class='k'>{E(c['name'])}</td><td>{E(c['type'] or '')}</td><td>{E(flags.strip())}</td><td>{E(fks.get(c['name'], ''))}</td></tr>")
            out.append(f"<h2 id='t-{E(t)}'>{E(t)} <span class='k'>{_('{n} rows').format(n=n)}</span></h2>"
                       f"<div class='wrap'><table><thead><tr><th>{_('column')}</th><th>{_('type')}</th><th>{_('constraints')}</th><th>{_('references')}</th></tr></thead>"
                       f"<tbody>{''.join(rows)}</tbody></table></div>")
        out.append(f"<h2 id='views'>{_('Views')}</h2><dl class='schema'>")
        for v in db.view_names():
            out.append(f"<dt><a href='/view/{E(v)}'>{E(v)}</a></dt><dd>{E(ct('view', v, VIEW_DOC.get(v, '')))}</dd>")
        out.append("</dl>")
        return "".join(out)

    # ----------------------------------------------------------- drawings
    def drawings(self, db, dr: Drawings) -> str:
        from .. import drawing_history as dh
        items = dr.list()
        if not items and not dr.missing():
            return "<p>" + _("No .drawio files in the bfd / pfd / pid folders of project.json.") + "</p>"
        out = [f"<nav class='crumbs'><a href='/'>{E(_('Dashboard'))}</a> <span class='sep'>›</span> {E(_('Drawings'))}</nav>"
               "<p class='k'>" + _("Read-only. Shown: the SVG exported by draw.io desktop next to each file (same renderer as the editor; "
                                   "exported by bfd/pfd, by the button, or automatically when older than the drawing). Executable: {exe}.")
               .format(exe=E(dr.exe or _("NOT FOUND — install the drawio .deb or set toolchain.drawio in project.json"))) + "</p>"]
        rows = []
        for d in items:
            stale = f" <span class='warn'>{_('(older than the drawing)')}</span>" if d["svg_stale"] else ""
            svg = (f"<a href='/file/{E(d['svg'])}' target='_blank'>svg</a>" + stale) if d["svg"] else "—"
            pdf = (f"<a href='/file/{E(d['pdf'])}' target='_blank'>pdf</a>" + (f" <span class='warn'>{_('(older than the drawing)')}</span>" if d.get("pdf_stale") else "")) if d["pdf"] else "—"
            nv = len(dh.versions(dr.root / d["rel"]))
            vers = f"<a href='/versions/{E(d['rel'])}'>{E(_('{n} version(s)').format(n=nv))}</a>" if nv else "—"
            rows.append(f"<tr><td>{E(d['kind'])}</td><td><a href='/drawing/{E(d['rel'])}'><b>{E(d['name'])}</b></a></td>"
                        f"<td class='k'>{E(d['rel'])}</td><td>{svg}</td><td>{pdf}</td><td>{vers}</td>"
                        f"<td><form class='inline' method='post' action='/drawing/{E(d['rel'])}/export'><button class='btn sec'>{_('Export SVG + PDF')}</button></form></td></tr>")
        for d in dr.missing():                             # 0.15.33: deleted by hand, its versions are there
            rows.append(f"<tr><td>{E(d['kind'])}</td><td><b>{E(d['name'])}</b> <span class='warn'>{E(_('(missing)'))}</span></td><td class='k'>{E(d['rel'])}</td>"
                        f"<td>—</td><td>—</td><td><a href='/versions/{E(d['rel'])}'>{E(_('{n} version(s)').format(n=d['versions']))}</a></td><td></td></tr>")
        out.append(f"<table><thead><tr><th>{_('level')}</th><th>{_('drawing')}</th><th>{_('file')}</th><th>SVG</th><th>PDF</th><th>{_('versions')}</th><th></th></tr></thead>"
                   f"<tbody>{''.join(rows)}</tbody></table>")
        if self.state.last and self.state.last[0].startswith(_("Export {name}").format(name="")):     # last action was an export (label set in _post)
            label, code, text, secs = self.state.last
            out.append(f"<h2>{E(label)} <span class='{'ok' if code == 0 else 'err'}'>{_('OK') if code == 0 else _('FAILED')}</span></h2><pre class='out'>{E(text)}</pre>")
        return "".join(out)

    def versions_page(self, db, dr: Drawings, rel: str) -> str:
        """0.15.33 (point 24): the dated versions of a drawing, kept before every Generate; going back to one keeps the drawing as it
        is as a version itself, so going back is undone by going back to that one (redo)."""
        from .. import drawing_history as dh
        p = dr.drawing_path(rel)
        if p is None:
            return "<p>" + E(_("Not a drawing: {file}").format(file=rel)) + "</p>"
        out = [f"<nav class='crumbs'><a href='/'>{E(_('Dashboard'))}</a> <span class='sep'>›</span> <a href='/drawings'>{E(_('Drawings'))}</a> "
               f"<span class='sep'>›</span> <b>{E(p.stem)}</b> <span class='sep'>›</span> {E(_('versions'))}</nav>"]
        out.append("<p class='help'>" + E(_("The layout of a drawing (positions, sizes, routes) is only in its .drawio file. Before every Generate the file as it was "
                                           "is kept here, with its date (the last {n}: drawings › history_keep in project.json). Going back to a version keeps the "
                                           "drawing as it is first, as a version too: going back is undone by going back to that one. Close the drawing in draw.io "
                                           "first. A deleted drawing starts from its newest version at the next Generate (from scratch:  openpnid pid --from-scratch).")
                                         .format(n=dh.keep_of(db.config))) + "</p>")
        if not p.exists():
            out.append(f"<div class='banner'>{E(_('The drawing is missing: go back to a version, or Generate (it starts from the newest version).'))}</div>")
        vs = dh.versions(p)
        if not vs:
            out.append("<p>" + E(_("No versions yet: they are kept from the next Generate.")) + "</p>")
            return "".join(out)
        rows = []
        for k, v in enumerate(vs):
            size = f"{v['size'] / 1024:.0f} kB"
            form = (f"<form class='inline' method='post' action='/versions/{E(rel)}/restore'><input type='hidden' name='file' value='{E(v['file'])}'>"
                    f"<label><input type='checkbox' name='confirm' value='1'> {E(_('closed in draw.io'))}</label> "
                    f"<button class='btn{' sec' if k else ''}'>{E(_('Undo: go back to this one') if k == 0 else _('Go back to this one'))}</button></form>")
            rows.append(f"<tr><td>{E(v['when'].replace('T', ' '))}</td><td>{E(v['by'])}</td><td>{E(v['why'])}</td><td class='k'>{E(v['file'])}</td>"
                        f"<td class='k'>{E(size)}</td><td>{form}</td></tr>")
        out.append(f"<table class='nodt'><thead><tr><th>{E(_('when'))}</th><th>{E(_('who'))}</th><th>{E(_('what came after'))}</th><th>{E(_('file'))}</th>"
                   f"<th>{E(_('size'))}</th><th></th></tr></thead><tbody>{''.join(rows)}</tbody></table>")
        return "".join(out)

    @staticmethod
    def drawing_stamp(p: Path) -> dict:
        """0.15.81 (point 66): the dates of a drawing and of its picture — what GET /drawing/<rel>/stamp answers (no export, nothing
        computed): the tab of the drawing asks it once when it is shown again."""
        import time as _t
        try:
            m = p.stat().st_mtime
        except OSError:
            return {"stamp": "", "when": ""}
        svg = p.with_suffix(".svg")
        sm = svg.stat().st_mtime if svg.exists() else 0
        return {"stamp": f"{m:.3f}|{sm:.3f}", "when": _t.strftime("%H:%M", _t.localtime(m))}

    def _drawing_tab_bar(self, db, rel: str, p: Path, me: dict | None) -> str:
        """0.15.81 (point 66): the bar of the page of a drawing in its own tab — Refresh (zoom and scroll kept), Generate of
        its kind (the same as the dashboard: changed models loaded first), Find in the texts of the pictures, and the note that the
        drawing changed (asked once when the tab is shown again; never a reload by itself, never a timer)."""
        code = db.rows("SELECT code FROM project")[0]["code"]
        act = {"BFD": ("bfd", _("Generate BFD")), "PFD": ("pfd", _("Generate PFD")), "PID": ("pid", _("Generate P&ID")),
               "CTRL": ("interlocks", _("Generate interlocks"))}.get(me["kind"] if me else "")
        gen = (f"<form class='inline' method='post' action='/run/{act[0]}'{cards.close_first()}><input type='hidden' name='back' value='/drawing/{E(rel)}'>"
               f"<button class='btn'>{E(act[1])}</button></form>") if act else ""
        texts = json.dumps({"of": _("{k} of {n}"), "none": _("not found"), "searching": _("searching…"), "open": _("open"),
                            "notag": _("not found: no such tag"),
                            "undrawn": _("{tag}: not drawn (yet), or the picture is older than the drawing — Generate, or export it again")})
        st = self.drawing_stamp(p)
        return (f"<div id='drawingtab' data-stamp='{E(st['stamp'])}' data-texts='{E(texts)}' data-dashboard='{E(tab_name(code))}'>"
                f"<a id='dt-stamp' href='/drawing/{E(rel)}/stamp' hidden></a><a id='dt-known' href='/tag-known' hidden></a><a id='dt-goto' href='/goto-object' hidden></a>"
                f"<div class='banner' id='dt-changed' style='display:none'>{E(_('The drawing changed (saved at'))} <span class='dt-when'></span>) — "
                f"<button type='button' class='btn' onclick='drawingRefresh()'>{E(_('Refresh'))}</button></div>"
                f"<div class='dtbar'><button type='button' class='btn sec' onclick='drawingRefresh()' title='{E(_('reload the picture; zoom and scroll stay'))}'>{E(_('Refresh'))}</button> "
                f"{gen} <input type='search' id='dt-find' placeholder='{E(_('Find a tag, a name, a line…'))}'> "
                f"<button type='button' class='btn sec' id='dt-prev' title='{E(_('previous'))}'>↑</button>"
                f"<button type='button' class='btn sec' id='dt-next' title='{E(_('next'))}'>↓</button> <span class='k' id='dt-found'></span></div></div>"
                f"<script src='/static/drawingtab.js' defer></script>")

    def drawing(self, db, dr: Drawings, rel: str) -> str:
        p = dr.resolve(rel)
        if p is None or p.suffix != ".drawio":
            return "<p>" + _("Not a drawing: {file}").format(file=E(rel)) + "</p>"
        auto = dr.refresh(rel)                      # SVG missing or older than the drawing -> export now
        svg = p.with_suffix(".svg")
        me = next((d for d in dr.list() if d["rel"] == rel), None)
        sibs = [d for d in dr.list() if me and d["kind"] == me["kind"]]
        tabs = "".join(f"<a class='btn{'' if d['rel'] == rel else ' sec'}' href='/drawing/{E(d['rel'])}'>{E(d['name'])}</a> " for d in sibs) if len(sibs) > 1 else ""
        kind_lbl = {"BFD": _("BFD drawing"), "PFD": _("PFD drawing"), "PID": _("P&ID"), "CTRL": _("Interlocks")}.get(me["kind"] if me else "", _("Drawings"))
        head = (f"<nav class='crumbs'><a href='/'>{E(_('Dashboard'))}</a> <span class='sep'>›</span> <a href='/drawings'>{E(_('Drawings'))}</a> "
                f"<span class='sep'>›</span> {E(kind_lbl)} <span class='sep'>›</span> <b>{E(p.stem)}</b></nav>" + (f"<p>{tabs}</p>" if tabs else "") +
                f"<p><span class='k'>{E(rel)}</span> · "
                f"<form class='inline' method='post' action='/drawing/{E(rel)}/export'><button class='btn sec'>{_('Export SVG + PDF')}</button></form>"
                + (f" · <a href='/file/{E(str(p.with_suffix('.pdf').relative_to(db.root).as_posix()))}' target='_blank'>PDF</a>" if p.with_suffix(".pdf").exists() else "") + "</p>")
        head += self._drawing_tab_bar(db, rel, p, me)       # 0.15.81 (point 66): Refresh, Generate, Find, "the drawing changed"
        if auto:
            code, text = auto
            status = _("Automatic export ({status})").format(status=_("done") if code == 0 else _("FAILED"))
            head += f"<p class='{'ok' if code == 0 else 'err'}'>{status}</p><pre class='out'>{E(text)}</pre>"
        if svg.exists():
            from .. import drawio_export as dx
            ex = dx.Exporter(dr.exe or "", p)

            def old(i):                                     # 0.13.15: the picture is not this page as it is in the drawing now
                if ex.stamp_of(dx.page_svg(p, i)) == ex.fingerprint(i):
                    return ""
                return ("<div class='banner' style='background:#fdecea;border-color:#c0392b'><b>" + E(_("This picture is OLD: it does not show the page as it is in the drawing now."))
                        + "</b> " + E(_("The export did not succeed, or was not done after the last Generate: press Export SVG + PDF and read its output, or open the .drawio in draw.io to see the real page.")) + "</div>")
            body = (old(0) + f"<p class='k'>{E(str(svg.relative_to(db.root).as_posix()))} · <a href='/file/{E(str(svg.relative_to(db.root).as_posix()))}' target='_blank'>{_('open alone')}</a> "
                    f"{_('(browser zoom)')}</p>"
                    + zoomable("dwg", "/file/" + str(svg.relative_to(db.root).as_posix()), p.stem, _("page {n}").format(n=1)))
            for i in range(1, dx.page_count(p)):            # multi-page drawing (interlocks): one SVG per page
                extra = dx.page_svg(p, i)
                if extra.exists():
                    body += (old(i) + f"<p class='k'>{_('page {n}').format(n=i + 1)} · {E(str(extra.relative_to(db.root).as_posix()))}</p>"
                             + zoomable(f"dwg{i}", "/file/" + str(extra.relative_to(db.root).as_posix()), p.stem, _("page {n}").format(n=i + 1)))
        else:                                           # 0.15.101: no online viewer any more — nothing is fetched from the internet
            body = (f"<p class='warn'>{_('No exported SVG: {reason}').format(reason=E(dr.exe and _('press Export SVG + PDF') or dx_not_found()))}</p>"
                    f"<p>{_('The picture of a drawing is the SVG that draw.io desktop exports. Without it, download the file and open it in draw.io:')} "
                    f"<a href='/file/{E(str(p.relative_to(db.root).as_posix()))}' download>{E(p.name)}</a></p>")
        return head + body


from .. import __version__ as RUNNING_VERSION          # the version this process loaded when it started
_DISK_VERSION = [None, None]                           # (mtime of openpnid/__init__.py, version written in it)


def version_on_disk() -> str | None:
    """0.13.17: the version of the program as it is on disk now — after a `git pull` it is newer than the one this process runs."""
    from ..db import PKG_DIR
    f = PKG_DIR / "__init__.py"
    try:
        mt = f.stat().st_mtime
        if _DISK_VERSION[0] != mt:
            m = re.search(r"__version__\s*=\s*[\"']([^\"']+)", f.read_text(encoding="utf-8"))
            _DISK_VERSION[:] = [mt, m[1] if m else None]
    except OSError:
        return None
    return _DISK_VERSION[1]


def dx_not_found() -> str:
    from .. import drawio_export
    return drawio_export.not_found_text()


GLOBAL_PATHS = ("/projects", "/open", "/new-project", "/user", "/forget", "/login", "/logout", "/updates", "/folders", "/close-project")
LINK_RE = re.compile(r"""((?:href|action|src)=['"])/(?!p/|projects\b|open\b|new-project\b|forget\b|updates\b|folders\b|close-project\b)""")


NEXT_RE = re.compile(r"/model/pfd/(equipment|typicals)/\d+/t?sub/\d+/edit")     # 0.15.11: the form of an item

class Handler(BaseHTTPRequestHandler):
    apps: dict = {}            # project code -> App (one per opened project)
    default_code: str | None = None
    auth: bool = False         # 0.12.0: `web --auth` — login required, roles from the RASCI
    app: App = None            # the App of the current request
    prefix: str = ""           # '/p/<code>' of the current request

    policy = None              # 0.15.98: guard.Policy — the Host / Origin a request may come with (serve() sets it)

    def log_message(self, fmt, *args):      # quieter log
        pass

    def end_headers(self):                  # 0.15.98: the same safety headers on every response
        from .guard import HEADERS
        for k, v in HEADERS:
            self.send_header(k, v)
        super().end_headers()

    def _guard(self, method: str) -> bool:
        """0.15.98: a request for another host (DNS rebinding), a POST from another site, a body without length or too large
        — answered 403 / 411 / 413 / 400 before anything is read or written. True = refused (already answered)."""
        from . import guard
        pol = type(self).policy or guard.Policy()
        port = self.server.server_address[1]
        host = self.headers.get("Host")
        code, msg = 0, ""
        if not pol.host_ok(host, port):
            code, msg = 403, _("Refused: the request names the host {host}, not this dashboard. Behind a proxy, declare the name: openpnid web --allowed-host NAME").format(host=host or "-")
        elif method == "POST" and not pol.same_origin(self.headers, host, port):
            code, msg = 403, _("Refused: the request comes from another site ({origin}).").format(origin=self.headers.get("Origin") or self.headers.get("Referer") or "-")
        elif method == "POST":
            code = guard.body_status(self.headers)
            msg = {411: _("Refused: a request body must say its length (Content-Length)."),
                   413: _("Refused: the request is larger than {mb} MB.").format(mb=guard.MAX_BODY // (1024 * 1024)),
                   400: _("Refused: Content-Length is not a valid number.")}.get(code, "")
        if not code:
            return False
        data = msg.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)
        self.close_connection = True
        return True

    # ------------------------------------------------------------ helpers
    def send_json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_html(self, text: str, code=200, cookies=()):
        if self.prefix:        # every root-absolute link of the page lives under the project prefix
            text = LINK_RE.sub(lambda m: m[1] + self.prefix + "/", text)
        data = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        for c in (*cookies, *self.session_cookie()):
            self.send_header("Set-Cookie", c)
        self.end_headers()
        self.wfile.write(data)

    def back_code(self) -> str | None:
        """Project to return to from the chooser: the one in the Referer, else the one the server was started on."""
        m = re.search(r"/p/([^/?#]+)", self.headers.get("Referer") or "")
        code = unquote(m[1]) if m else self.default_code
        return code if code and (code in self.apps or open_app(self.apps, code)) else None

    def cookie(self, name: str) -> str:
        raw = self.headers.get("Cookie") or ""
        for part in raw.split(";"):
            k, _sep, v = part.strip().partition("=")
            if k == name and v:
                return v
        return ""

    def user(self) -> str:
        """Current user: the logged one with --auth; else cookie p15_user, else OPENPNID_USER / config.json / login name."""
        if self.auth:
            from . import auth as au
            return au.who(self.cookie(au.COOKIE)) or ""
        return self.cookie("p15_user")[:40] or prj.current_user()

    def _auth_gate(self, method: str) -> bool:
        """0.12.0, with --auth: the login / logout routes, and the redirect to the login page. True = the request is answered."""
        from . import auth as au
        path = urlparse(self.path).path
        if path.startswith("/static/"):
            return False
        if path == "/login":
            if method == "GET":
                nxt = parse_qs(urlparse(self.path).query).get("next", ["/"])[0]
                self.send_html(login_page(nxt))
                return True
            form = self.form_data()
            user, pw = (form.get("user") or "").strip(), form.get("password") or ""
            nxt = form.get("next") or "/"
            if not nxt.startswith("/") or nxt.startswith("//"):
                nxt = "/"
            if au.check(user, pw):
                tok = au.login(user)
                self.redirect(nxt, cookies=(f"{au.COOKIE}={tok}; Path=/; HttpOnly; SameSite=Lax",))     # i18n: skip (a cookie header)
            else:
                import time as _t
                _t.sleep(1)
                self.send_html(login_page(nxt, _("wrong user or password")), 401)
            return True
        if path == "/logout":
            au.logout(self.cookie(au.COOKIE))
            self.redirect("/login", cookies=(f"{au.COOKIE}=; Path=/; Max-Age=0",))     # i18n: skip (a cookie header)
            return True
        if not au.who(self.cookie(au.COOKIE)):
            if method == "GET":
                self.redirect("/login?next=" + quote(self.path))
            else:
                self.send_html(login_page("/", _("your session has expired: log in again")), 401)
            return True
        return False

    def session(self) -> None:
        """0.11.8: the session id of this browser (cookie p15_sid) — what the cell bar, the unit filters, the one-time
        messages and the Last action are kept by. A request without it gets a new id, set on the response."""
        sid = re.fullmatch(r"[0-9a-f]{32}", self.cookie(SESSION_COOKIE))
        _req.sid = sid[0] if sid else secrets.token_hex(16)
        _req.new_sid = not sid

    def session_cookie(self) -> tuple:
        if getattr(_req, "new_sid", False):
            _req.new_sid = False                 # once per response
            return (f"{SESSION_COOKIE}={_req.sid}; Path=/; Max-Age=31536000; SameSite=Lax",)      # i18n: skip (a cookie header)
        return ()

    def resolve(self, raw_path: str):
        """'/p/<code>/rest' -> (App, '/rest'); '/rest' -> (default App, '/rest') when the server was started on a project;
        None when the path is a global route or no project applies."""
        path = urlparse(raw_path).path
        m = re.match(r"^/p/([^/]+)(/.*)?$", path)
        if m:
            code = m[1]
            app = self.apps.get(code) or open_app(self.apps, code)
            if app is None:
                return None, path
            self.prefix = f"/p/{code}"
            return app, (m[2] or "/")
        self.prefix = ""
        return None, path

    def send_file(self, path, cache: bool = False):
        if path is None:
            return self.send_html(_("not found"), 404)
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if path.suffix == ".drawio":
            ctype = "application/xml"
        if path.suffix == ".js":
            ctype = "text/javascript; charset=utf-8"
        return self.send_bytes(path.read_bytes(), ctype, cache)

    def send_download(self, data: bytes, ctype: str, name: str):
        """0.17.4: a file to save (Content-Disposition attachment), made in memory."""
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Disposition", f"attachment; filename=\"{re.sub(r'[^A-Za-z0-9._-]', '_', name)}\"")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_bytes(self, data: bytes, ctype: str, cache: bool = False):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        if cache:                                  # the library, the same until the program changes (stencils: ?v=)
            self.send_header("Cache-Control", "max-age=86400")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def redirect(self, url: str, cookies=()):
        self.send_response(303)
        self.send_header("Location", (self.prefix + url) if self.prefix and url.startswith("/") and not url.startswith(GLOBAL_PATHS) else url)
        for c in (*cookies, *self.session_cookie()):
            self.send_header("Set-Cookie", c)
        self.end_headers()

    def form_data(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        ctype = self.headers.get("Content-Type") or ""
        self.uploads = {}
        if ctype.lower().startswith("multipart/form-data"):   # 0.17.1: a form with a file (Import from a file › Choose file)
            fields, self.uploads = parse_multipart(ctype, self.rfile.read(n))
            self.last_raw = ""
            return fields
        raw = self.rfile.read(n).decode("utf-8")
        self.last_raw = raw                        # multi-valued fields (checkbox groups) read it again
        return {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}

    # ------------------------------------------------------------- routes
    def do_GET(self):
        try:
            if self._guard("GET"):
                return
            if self.auth and self._auth_gate("GET"):
                return
            _req.user = self.user()
            self.session()
            app, path = self.resolve(self.path)
            if path == "/static/symbol-stencils.js":                      # 0.15.18: our stencils, from symbols.json (?v= its fingerprint)
                return self.send_bytes(stencils_js(), "text/javascript; charset=utf-8", cache=True)
            m = re.fullmatch(r"/static/([\w.-]+)", path)
            if m:
                return self.send_file(STATIC_DIR / m[1] if (STATIC_DIR / m[1]).is_file() else None)
            m = re.fullmatch(r"/static/mxgraph/([\w.-]+)", path)         # the drawing library, kept by the browser (0.15.18: mxGraph)
            if m:
                return self.send_file(LIB_DIR / m[1] if m[1] in LIB_FILES and (LIB_DIR / m[1]).is_file() else None, cache=True)
            if app is None:
                if path.rstrip("/") == "/folders":                        # 0.15.131 (IDEA 75): the panel of the folders
                    from . import file_menu, updates_page
                    if not self._may_update():
                        return self.send_html("<p>" + _("Only an administrator may open, create or forget projects (openpnid passwd USER --admin).") + "</p>", 403)
                    q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                    body = file_menu.panel(q.get("path"), q.get("for", "open"), q.get("code", ""), made=q.get("made", ""))
                    return self.send_html(updates_page.wrap(body, _("Folders")))
                if path.rstrip("/") == "/updates":                        # 0.15.127 (point 83)
                    from . import updates_page
                    return self.send_html(updates_page.wrap(updates_page.page(self._may_update()), _("Updates")))
                if path.rstrip("/") in ("", "/projects") or path == "/":
                    if path == "/" and self.default_code and self.default_code in self.apps and "projects" not in self.path:
                        return self.redirect(f"/p/{self.default_code}/")
                    prefill = parse_qs(urlparse(self.path).query).get("path", [""])[0]      # 0.15.131: from the panel of the folders
                    return self.send_html(chooser_page(self.apps, self.user(), back=self.back_code(), prefill=prefill))
                return self.send_html(chooser_page(self.apps, self.user(), back=self.back_code(), error=_("unknown project in {path}").format(path=E(path))), 404)
            self.app = app
            _req.path = path.rstrip("/") or "/"
            self._get(_req.path)
        except Exception as e:  # noqa: BLE001
            self.send_html("<pre>" + _("Error: {message}").format(message=E(str(e))) + "</pre>", 500)

    def do_POST(self):
        try:
            if self._guard("POST"):
                return
            if self.auth and self._auth_gate("POST"):
                return
            _req.user = self.user()
            self.session()
            app, path = self.resolve(self.path)
            path = path.rstrip("/") or "/"
            if self.auth and path not in ("/symbol-preview", "/symbol-nozzles", "/settings/pid-preview", "/assistant/screen"):    # 0.12.0: roles — R / A in the RASCI writes, others read (0.15.16: the preview writes nothing)
                from . import auth as au
                if app is None:
                    if not au.is_admin(_req.user):
                        return self.send_html("<p>" + _("Only an administrator may open, create or forget projects (openpnid passwd USER --admin).") + "</p>", 403)
                else:
                    dbw = ProjectDB(app.root)
                    try:
                        ok = au.can_write(dbw, _req.user)
                    finally:
                        dbw.con.close()
                    if not ok:
                        return self.send_html("<p>" + _("Read-only: {user} has no R or A role in the RASCI of this project (team model).").format(user=E(_req.user)) + "</p>", 403)
            if path == "/user" and self.auth:
                return self.redirect(self.headers.get("Referer") or "/")
            if path == "/user":                       # current user (cookie), from any project page
                form = self.form_data()
                user = (form.get("other") or form.get("user") or "").strip()[:40]
                cookie = f"p15_user={quote(user)}; Path=/; Max-Age=31536000; SameSite=Lax" if user else "p15_user=; Path=/; Max-Age=0"
                return self.redirect(self.headers.get("Referer") or "/", cookies=(cookie,))
            if app is None:
                return self._post_global(path)
            self.app = app
            _req.path = self.headers.get("Referer", "")            # a form re-shown after a POST: the banner's Load comes back here
            _req.path = re.sub(r"^https?://[^/]+", "", _req.path).replace(self.prefix, "", 1) if _req.path else "/"
            self._post(path)
        except Exception as e:  # noqa: BLE001
            self.send_html("<pre>" + _("Error: {message}").format(message=E(str(e))) + "</pre>", 500)

    def _may_update(self) -> bool:
        """0.15.127: Update and Back — anybody on a dashboard without login, an administrator with --auth."""
        if not self.auth:
            return True
        from . import auth as au
        return au.is_admin(getattr(_req, "user", "") or "")

    restarter = None           # 0.15.127: what starts the dashboard again after an update (the tests replace it)

    def _restart_soon(self) -> None:
        """Stop serving in a moment (after this answer is sent) and let serve() start the program again."""
        if type(self).restarter is not None:
            return type(self).restarter()
        srv = self.server

        def later():
            import time as _t
            _t.sleep(1.0)
            type(self).restart_requested = True
            srv.shutdown()
        threading.Thread(target=later, daemon=True).start()

    restart_requested = False

    def _post_updates(self, path: str, form: dict):
        """0.15.127 (point 83): the answer to the question, Check for updates, Update, Back."""
        from .. import updates as up
        from . import updates_page
        back = updates_page.safe_back(form.get("back") or self.headers.get("Referer") or "/")
        st = up.STATE
        if path == "/updates/answer":
            ans = form.get("answer")
            if ans == "seen":                                    # 0.15.128: the line "OpenPnID was updated from … to …" closed
                st.updated_seen = True
                return self.redirect(back)
            st.answer = "yes" if ans == "yes" else "no"          # closed without an answer = no, for this time
            if st.answer == "yes":
                st.run_check()
            return self.redirect(back)
        if path == "/updates/check":
            st.answer = "yes"
            st.run_check()
            return self.redirect(back)
        if not self._may_update():
            return self.send_html("<p>" + _("Only an administrator may update OpenPnID (openpnid passwd USER --admin).") + "</p>", 403)
        try:
            if path == "/updates/apply":
                if not st.result or not st.result.get("newer"):
                    raise up.UpdateError(_("check for updates first: no newer version is known"))
                res = up.apply(st.result)
            elif path == "/updates/back":
                res = up.go_back()
            else:
                return self.send_html(_("not found"), 404)
        except up.UpdateError as e:
            st.error = str(e)
            return self.redirect("/updates")
        st.done = res["message"]
        self._restart_soon()                                 # it waits a second: this answer goes out first
        self.send_html(updates_page.restarting_page(res["message"], res.get("output") or ""))

    def _post_global(self, path: str):
        form = self.form_data()
        if path.startswith("/updates/"):                     # 0.15.127 (point 83)
            return self._post_updates(path, form)
        if path == "/folders/new":                           # 0.15.131 (IDEA 75): New folder in the panel of the folders
            from . import file_menu
            purpose, code = form.get("for") or "open", form.get("code") or ""
            try:
                made = file_menu.new_folder(form.get("parent") or "", form.get("name") or "")
            except (ValueError, OSError) as e:
                from . import updates_page
                return self.send_html(updates_page.wrap(file_menu.panel(form.get("parent"), purpose, code, error=str(e)), _("Folders")))
            q = f"path={quote(made.as_posix())}&for={quote(purpose)}" + (f"&code={quote(code)}" if code else "")
            return self.redirect(f"/folders?{q}&made=" + quote(_("Folder {folder} made.").format(folder=made)))
        if path == "/close-project":                         # 0.15.131 (IDEA 75): Close project
            code = form.get("code") or ""
            app = self.apps.pop(code, None)
            if app is not None:
                prj.unmark_open(app.root)
            return self.redirect("/projects")
        if path == "/open":
            folder = (form.get("path") or "").strip()
            try:
                root = prj.find_root(folder)
            except FileNotFoundError as e:
                return self.send_html(chooser_page(self.apps, self.user(), error=str(e), back=self.back_code()))
            app = open_app(self.apps, root=root)
            return self.redirect(f"/p/{app.code}/")
        if path == "/new-project":
            try:
                r = prj.create_project(Path(form.get("path") or ""), (form.get("code") or "").strip(), (form.get("name") or "").strip() or None,
                                       (form.get("client") or "").strip(), (form.get("language") or "en").strip() or "en")
                db = ProjectDB(r["root"]); db.create(); db.con.close()
                app = open_app(self.apps, root=r["root"])
            except (ValueError, OSError, KeyError) as e:
                return self.send_html(chooser_page(self.apps, self.user(), error=str(e), back=self.back_code()))
            return self.redirect(f"/p/{app.code}/")
        if path == "/forget":
            prj.forget(form.get("code") or "")
            self.apps.pop(form.get("code") or "", None)
            return self.redirect("/projects")
        self.send_html(_("not found"), 404)

    def _get(self, path: str):
        app = self.app
        db = app.db()
        try:
            if path == "/":
                from .. import virgil as vg
                if vg.state(db.config).get("open"):                # 0.14.5: a new project: Virgil opens by itself, once
                    return self.redirect("/virgil")
                return self.send_html(app.page(_("Dashboard"), app.dashboard(db), db))
            m = re.fullmatch(r"/symbol/([\w.-]+)\.svg", path)         # 0.13.23: the picture of a symbol
            if m:
                from .. import drawio_export as dxs
                return self.send_file(previews.picture(m[1], dxs.find_exe(db.config), app.root))
            if path == "/job":                               # 0.13.10
                return self.send_json(app.job_json())
            if path == "/assistant/strip":                   # 0.15.92 (point 70): the content of the assistant strip, polled while it is open
                from . import assistant_strip
                db.con.close()
                return self.send_html(assistant_strip.fragment(app.root))
            if path == "/tree":
                return self.send_html(app.page(_("Tree"), app.tree(db), db))
            if path == "/connect-ai":                        # 0.16.60 (LISTA 86): Connect your AI
                return self.send_html(app.page(_("Connect your AI"), app.connect_ai_page(db), db))
            if path == "/report":                            # 0.16.59 (LISTA 92): Report a problem
                q = parse_qs(urlparse(self.path).query)
                return self.send_html(app.page(_("Report a problem"), app.report_page(db, (q.get("from") or [""])[0], (q.get("obj") or [""])[0]), db))
            if path == "/scope":                             # 0.16.57 (issue #31): new or existing
                show = (parse_qs(urlparse(self.path).query).get("show") or [""])[0]
                return self.send_html(app.page(_("New or existing"), app.scope_page(db, show), db))
            if path in ("/propose-class", "/propose-class/file"):      # 0.15.130 (point 82): the proposal of a new class
                from . import class_proposal_page as cpp
                q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                if path.endswith("/file"):
                    data = cpp.file_bytes(app.root, q.get("name", ""))
                    if data is None:
                        return self.send_html(app.page(_("Propose a new class"), f"<p>{E(_('not found'))}</p>", db), 404)
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Disposition", f"attachment; filename=\"{re.sub(r'[^A-Za-z0-9._-]', '_', q.get('name', 'proposal.json'))}\"")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                return self.send_html(app.page(_("Propose a new class"), cpp.page(app.root, q), db))
            m = re.fullmatch(r"/plugin/([a-z][a-z0-9_]{1,30})(?:/([a-z0-9][a-z0-9_-]{0,40}))?", path)
            if m:                                            # 0.15.129 (point 81): a page of an active plugin
                from . import plugin_pages
                q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                res = plugin_pages.page(app.root, m[1], m[2] or "", q)
                if res is None:
                    return self.send_html(app.page(_("Plugin"), f"<p>{E(_('No page {path} of an active plugin {name}.').format(path=m[2] or '', name=m[1]))}</p>", db), 404)
                return self.send_html(app.page(res[0], res[1], db))
            if path == "/help" or path.startswith("/help/"):
                q = parse_qs(urlparse(self.path).query).get("q", [""])[0]
                res = helpmod.index_page(q) if path == "/help" else helpmod.chapter_page(path[6:])
                if res is None:
                    return self.send_html(app.page(_("Help"), f"<p>{E(_('not found'))}</p>", db), 404)
                return self.send_html(app.page(res[1], res[0], db))
            if path == "/tree/card":
                q = parse_qs(urlparse(self.path).query)
                if q.get("tag"):
                    return self.send_html(cards.tag_card(db, q["tag"][0]))
                if q.get("eq", [""])[0].isdigit():
                    return self.send_html(cards.eq_card(db, int(q["eq"][0])))
                return self.send_html("", 404)
            if path == "/tree.csv":
                data = app.tree_csv(db)
                code = db.scalar("SELECT code FROM project")
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{code}-tree.csv"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                return self.wfile.write(data)
            if path == "/views":
                return self.send_html(app.page(_("Database views"), app.views(db), db))
            if path == "/lists" or path.startswith("/lists/"):        # 0.17.4 (point 97): look at the lists, download them
                from . import lists_page
                q = parse_qs(urlparse(self.path).query)
                sheet = q.get("sheet", [""])[0]
                if path == "/lists":
                    return self.send_html(app.page(_("Lists"), lists_page.page(db), db))
                m = re.fullmatch(r"/lists/all-(csv|ods)\.zip", path)
                if m:
                    return self.send_download(*lists_page.download_all(db, m[1]))
                m = re.fullmatch(r"/lists/(\w+)\.(csv|ods)", path)
                if m:
                    got = lists_page.download(db, m[1], m[2], sheet)
                    return self.send_download(*got) if got else self.send_html(_("unknown list"), 404)
                m = re.fullmatch(r"/lists/file/(.+)", path)
                if m:
                    return self.send_file(lists_page.project_file(db, unquote(m[1])))
                m = re.fullmatch(r"/lists/(\w+)", path)
                if m and m[1] in lists_page.lx.IDS:
                    return self.send_html(app.page(lists_page.lx.label(m[1]), lists_page.view(app, db, m[1], sheet), db))
                return self.send_html(_("unknown list"), 404)
            if path == "/goto-tag":                               # 0.14.4: the form of a tagged item from its tag (tab Status)
                return self.redirect(app._tag_form(db, parse_qs(urlparse(self.path).query).get("tag", [""])[0]))
            if path == "/tag-known":                              # 0.15.109: Find of a drawing found nothing — is it a tag of the database?
                q = re.sub(r"\s+", "", parse_qs(urlparse(self.path).query).get("q", [""])[0]).lower()
                tags = []
                if q:
                    for r in db.rows("SELECT tag15p, tag_client FROM v_tag ORDER BY tag15p"):
                        if any(t and q in re.sub(r"\s+", "", str(t)).lower() for t in (r["tag15p"], r["tag_client"])):
                            tags.append(r["tag15p"])
                return self.send_json({"tags": tags[:5], "more": max(0, len(tags) - 5)})
            if path == "/goto-object":                            # 0.15.70 (point 62): an object named by a correction
                return self.redirect(app._object_form(db, parse_qs(urlparse(self.path).query).get("o", [""])[0]))
            if path == "/goto-sub":
                eq = parse_qs(urlparse(self.path).query).get("eq", ["0"])[0]
                return self.redirect(f"/model/pfd/equipment/{int(eq)}/sub")
            if path == "/balance":
                case = parse_qs(urlparse(self.path).query).get("case", [None])[0]
                return self.send_html(app.page(_("Balance (recorded)"), app.balance(db, case), db))
            if path == "/schema":
                return self.send_html(app.page(_("Database schema"), app.schema(db), db))
            if path == "/requests":                               # 0.14.0
                return self.send_html(app.page(_("Requests of an AI"), app.requests_page(), db))
            if path == "/safety":                                 # point 71: the safety parameters
                from . import safety_page
                return self.send_html(app.page(_("Safety parameters"), safety_page.page(db), db))
            if path == "/design-rules":                           # point 71: the design rules on three levels
                from . import design_rules_page
                return self.send_html(app.page(_("Design rules"), design_rules_page.page(db, app.root, db.config, parse_qs(urlparse(self.path).query)), db))
            if path == "/roles":                                  # 0.15.89 (point 52): the roles on three levels
                from . import roles_page
                return self.send_html(app.page(_("Roles"), roles_page.page(db, app.root, db.config, parse_qs(urlparse(self.path).query)), db))
            if path in ("/import", "/import/template.csv"):     # 0.15: items from a spreadsheet
                from . import import_tab
                if path == "/import":
                    return self.send_html(app.page(_("Import"), import_tab.page(), db))
                from ..ops.sheet_import import template_csv
                data = template_csv(db)
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="items_template.csv"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                return self.wfile.write(data)
            if path.startswith("/corp/"):                                   # 0.15.69: the pages of OpenPnID Corporate (or the grey box)
                from .. import parts_costing
                q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                res = parts_costing.page(db, path, q)
                if res[0] == "file":
                    self.send_response(200)
                    self.send_header("Content-Type", res[3])
                    self.send_header("Content-Disposition", f'attachment; filename="{res[1]}"')
                    self.send_header("Content-Length", str(len(res[2])))
                    self.end_headers()
                    return self.wfile.write(res[2])
                return self.send_html(app.page(res[1], res[2], db), 200 if parts_costing.get() else 404)
            if path == "/parts" or path.startswith("/parts/"):              # 0.15.66 (point 60): the parts catalogs
                q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                res = parts_page.get(db, path, q, self.user())
                if res is not None:
                    return self.send_html(app.page(res[0], res[1], db))
            if path == "/blueprints":
                q = parse_qs(urlparse(self.path).query)
                return self.send_html(app.page(_("Blueprints"), app.blueprints(db, q.get("msg", [None])[0], q.get("error", [None])[0]), db))
            m = re.fullmatch(r"/blueprints/show/([^/]+)", path)
            if m:                                                   # 0.11.9
                try:
                    return self.send_html(app.page(_("Blueprint {code}").format(code=unquote(m[1])), app.blueprint_show(db, unquote(m[1])), db))
                except (FileNotFoundError, ValueError, KeyError) as e:
                    return self.redirect("/blueprints?error=" + quote(str(e.args[0] if e.args else e)))
            m = re.fullmatch(r"/blueprints/diff/([^/]+)", path)
            if m:                                                   # 0.11.9
                q = parse_qs(urlparse(self.path).query)
                return self.send_html(app.page(_("Typical {code} vs blueprint").format(code=unquote(m[1])),
                                               app.blueprint_diff(db, unquote(m[1]), q.get("what", [None])[0], q.get("msg", [None])[0], q.get("error", [None])[0]), db))
            if path == "/import-file":                            # 0.16.15 (point 89): an importer of a plugin reads a file into a proposal
                from . import import_page
                return self.send_html(app.page(_("Import from a file"), import_page.page(db), db))
            m_ba = re.fullmatch(r"/requests/(\d+)/before-after", path)
            if m_ba:                                              # 0.17.2 (issue #42): Before / after of a waiting proposal, on a copy
                return self.send_html(app.page(_("Before / after"), app.before_after_page(int(m_ba[1])), db))
            m_si = re.fullmatch(r"/sheet-image/([A-Za-z0-9_.-]+\.png)", path)
            if m_si:                                              # 0.17.2: the pictures of Before / after (temporary folder of the computer)
                from ..ops.before_after import OUT_DIR
                f_ = OUT_DIR / m_si[1]
                return self.send_file(f_ if f_.is_file() else None)
            if path in ("/confirm-values", "/confirm-values.ods"):    # 0.17.2 (issue #44): the values of the control model to confirm
                from . import confirm_page
                q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                ctrl = Models(db).files["ctrl"].data
                if path.endswith(".ods"):
                    import tempfile
                    with tempfile.TemporaryDirectory() as tmp:
                        out = confirm_page.ods(db, ctrl, q, Path(tmp) / "values_to_confirm.ods")
                        return self.send_bytes(out.read_bytes(), "application/vnd.oasis.opendocument.spreadsheet")
                return self.send_html(app.page(_("Values to confirm"), confirm_page.page(db, ctrl, q), db))
            if path == "/dexpi":                                  # 0.12.1
                return self.send_html(app.page("DEXPI", app.dexpi_page(db, parse_qs(urlparse(self.path).query)), db))
            if path == "/join":                                   # 0.15.15: a valve between two lines
                return self.send_html(app.page(_("Join through the valve"), app.join_page(db, parse_qs(urlparse(self.path).query)), db))
            if path == "/port-rule":                              # 0.15.78 (point 65): the rule of a port outside, for every instance
                return self.send_html(app.page(_("Connect all instances"), app.port_rule_page(db, parse_qs(urlparse(self.path).query)), db))
            if path == "/typical-port":                           # 0.15.38: a free nozzle of a typical becomes a port of it
                return self.send_html(app.page(_("Port of the typical"), app.typical_port_page(db, parse_qs(urlparse(self.path).query)), db))
            if path == "/cap":                                    # 0.15.12: close a free nozzle with a cap
                return self.send_html(app.page(_("Cap"), app.cap_page(db, parse_qs(urlparse(self.path).query)), db))
            if path == "/disconnect":                             # 0.15.22: what Disconnect frees, then the confirmation
                return self.send_html(app.page(_("Disconnect"), app.disconnect_page(db, parse_qs(urlparse(self.path).query)), db))
            if path == "/line/element":                           # 0.15.28: Disconnect / Delete tap from Along the line, the confirmation
                return self.send_html(app.page(_("Along the line"), app.line_element_page(db, parse_qs(urlparse(self.path).query)), db))
            if path == "/connect":                                # 0.13.5: guided connection from a nozzle
                return self.send_html(app.page(_("Connect"), app.connect_page(db, parse_qs(urlparse(self.path).query)), db))
            if path == "/connections":                            # 0.11.10
                q = parse_qs(urlparse(self.path).query)
                return self.send_html(app.page(_("Connections"), app.connections(db, q), db))
            if path == "/virgil" or path.startswith("/virgil/"):     # 0.14.5: Virgil, the setup of the project step by step
                from . import virgil_tab
                from .. import virgil as vg
                step = path[len("/virgil/"):] if path.startswith("/virgil/") else ""
                if vg.state(db.config).get("open"):
                    vg.set_state(app.root, open=False)              # it opened by itself once: from now on, from its button
                if step not in vg.STEP_IDS:
                    done = set(vg.state(db.config).get("done", []))
                    return self.redirect("/virgil/" + next((s_ for s_ in vg.STEP_IDS if s_ not in done), vg.STEP_IDS[0]))
                return self.send_html(app.page(_("Virgil"), virgil_tab.page(ProjectDB(app.root), step), db))
            if path in ("/workflow", "/workflow.svg", "/workflow.csv"):     # 0.14.7: the tab Workflow — map, steps, exports
                from . import workflow_tab
                q = parse_qs(urlparse(self.path).query)
                unit, phase = q.get("unit", [""])[0], q.get("phase", [""])[0]
                files = Models(db).files
                outputs = cards.output_states(db, files, app.drawing_mismatch(db))
                view = q.get("view", ["map"])[0]
                if path == "/workflow":
                    return self.send_html(app.page(_("Workflow"), workflow_tab.page(db, app.root, files, outputs, unit, phase, q.get("rev", [""])[0], view,
                                                                                   q.get("sort", ["code"])[0], q.get("open", [""])[0] == "1"), db))
                try:
                    if path.endswith(".csv") and view == "matrix":                    # 0.14.9
                        data = workflow_tab.matrix_csv(workflow_tab.engine(db, app.root, files, outputs))
                    else:
                        data = (workflow_tab.svg_bytes if path.endswith(".svg") else workflow_tab.csv_bytes)(db, app.root, files, outputs, unit)
                except (ValueError, KeyError) as e:
                    return self.send_html(app.page(_("Workflow"), f"<p class='err'>{E(str(e))}</p>", db), 400)
                code = db.scalar("SELECT code FROM project") or "project"
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml; charset=utf-8" if path.endswith(".svg") else "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{code}-workflow{("-" + unit) if unit else ""}.{path.rsplit(".", 1)[1]}"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                return self.wfile.write(data)
            if path == "/orphans":                                # 0.15.19: Clean orphans — the list, then the confirmation
                return self.send_html(app.page(_("Clean orphans"), app._orphans_page(db), db))
            if path == "/fix":                                    # 0.15.47 (point 50): a correction the program proposes
                return self._fix_page(db, app, self.user())
            if path == "/manoeuvre":                              # 0.15.49 (point 49b): the preview of a manoeuvre
                return self._manoeuvre_page(db, app, self.user())
            if path == "/status":                                 # 0.14.4: the tab Status of the dashboard
                from . import status_tab
                rv = parse_qs(urlparse(self.path).query).get("rv", ["open"])[0]
                return self.send_html(app.page(_("Status"), status_tab.page(db, app.root, Models(db).files, app.drawing_mismatch(db), rv=rv), db))
            if path == "/save-as":                                # 0.15.74: Save as (0.15.131: Create a fork…, the folder from the panel)
                parent = parse_qs(urlparse(self.path).query).get("parent", [""])[0]
                return self.send_html(app.page(_("Create a fork"), save_as_form(app.root, db, parent=parent, code=app.code), db))
            if path == "/settings":                               # 0.14.3: the tab Settings of the dashboard
                from . import settings_tab
                return self.send_html(app.page(_("Settings"), settings_tab.page(db) + drawing_scripts(), db))      # 0.15.31: the preview of the look
            if path == "/sheets":                                 # 0.14.2: the sheets of the P&ID
                from . import sheets as sheets_tab
                return self.send_html(app.page(_("Sheets of the P&ID"), sheets_tab.page(db), db))
            if path == "/drawings":
                return self.send_html(app.page(_("Drawings"), app.drawings(db, Drawings(db)), db))
            m = re.fullmatch(r"/drawing/(.+\.drawio)/stamp", path)         # 0.15.81 (point 66): the dates only, no export
            if m:
                dp = Drawings(db).resolve(m[1])
                data = json.dumps(app.drawing_stamp(dp) if dp is not None else {"stamp": "", "when": ""}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                return self.wfile.write(data)
            m = re.fullmatch(r"/drawing/(.+\.drawio)", path)
            if m:
                return self.send_html(app.page(Path(m[1]).stem, app.drawing(db, Drawings(db), m[1]), db))
            m = re.fullmatch(r"/versions/(.+\.drawio)", path)           # 0.15.33
            if m:
                return self.send_html(app.page(_("Versions of {name}").format(name=Path(m[1]).stem), app.versions_page(db, Drawings(db), m[1]), db))
            m = re.fullmatch(r"/file/(.+)", path)
            if m:
                return self.send_file(Drawings(db).resolve(m[1]))
            m = re.fullmatch(r"/static/([\w.-]+)", path)
            if m:
                return self.send_file(STATIC_DIR / m[1] if (STATIC_DIR / m[1]).is_file() else None)
            m = re.fullmatch(r"/view/(v_\w+)", path)
            if m:
                return self.send_html(app.page(m[1], app.view(db, m[1]), db))
            m = re.fullmatch(r"/model/(bfd|pfd|bal|ctrl|team|piping)", path)
            if m:
                models = Models(db)
                return self.send_html(app.page(ct("form_title", m[1], models.files[m[1]].spec["title"]), app.model_overview(db, models, m[1]), db))
            m = re.fullmatch(r"/model/(bfd|pfd|bal|ctrl|team|piping)/raw", path)
            if m:
                return self.send_html(app.page(_("{model} — raw JSON").format(model=m[1]), app.raw(db, Models(db), m[1]), db))
            m = re.fullmatch(r"/model/(bfd|pfd|bal|ctrl|team|piping)/(\w+)", path)
            if m:
                models = Models(db)
                spec = models.files[m[1]].spec["sections"][m[2]]
                if spec.get("parent"):
                    return self.redirect(f"/model/{m[1]}/{spec['parent']}")
                return self.send_html(app.page(ct("form_title", m[1] + "." + m[2], spec["title"]),
                                               app.section_list(db, models, m[1], m[2], query=parse_qs(urlparse(self.path).query)), db))
            m = re.fullmatch(r"/model/(bfd|pfd|bal|ctrl|team|piping)/(\w+)/new", path)
            if m:
                models = Models(db)
                if models.files[m[1]].spec["sections"][m[2]].get("parent"):
                    return self.redirect(f"/model/{m[1]}/{models.files[m[1]].spec['sections'][m[2]]['parent']}")
                q = parse_qs(urlparse(self.path).query)               # 0.11.1: unit / cell preset from the list's filter
                preset = {k: q[k][0] for k in ("unit", "cell") if q.get(k) and q[k][0] != "*"}
                back = f"/model/{m[1]}/{m[2]}" + (f"?unit={quote(preset['unit'])}" if "unit" in preset else "")
                return self.send_html(app.page(_("New {section}").format(section=m[2]), app.form(models, m[1], m[2], preset, path, back=back), db))
            m = re.fullmatch(r"/model/(bfd|pfd|bal|ctrl|team|piping)/(\w+)/(\d+)/edit", path)
            if m:
                models = Models(db)
                rec = models.files[m[1]].section(m[2])[int(m[3])]
                q = parse_qs(urlparse(self.path).query)
                ret, nxt = q.get("ret", [""])[0], q.get("next", [""])[0]        # 0.15.10 / 0.15.11: where Connect was pressed, what it reached
                return self.send_html(app.page(_("Edit {section}").format(section=m[2]), app.form(models, m[1], m[2], rec, path, back=f"/model/{m[1]}/{m[2]}", ret=ret, nxt=nxt), db))
            m = re.fullmatch(r"/model/(bfd|pfd|bal|ctrl|team|piping)/(\w+)/(\d+)/(\w+)", path)
            if m:
                models = Models(db)
                spec = models.files[m[1]].spec["sections"][m[4]]
                return self.send_html(app.page(ct("form_title", m[1] + "." + m[4], spec["title"]), app.section_list(db, models, m[1], m[4], int(m[3])), db))
            m = re.fullmatch(r"/model/(bfd|pfd|bal|ctrl|team|piping)/(\w+)/(\d+)/(\w+)/new", path)
            if m:
                models = Models(db)
                back = f"/model/{m[1]}/{m[2]}/{m[3]}/{m[4]}"
                cls = parse_qs(urlparse(self.path).query).get("class", [""])[0]
                if m[4] in ("sub", "tsub") and not cls:
                    return self.send_html(app.page(_("New tagged item — class"), app.class_picker(db, models, path, back), db))
                rec = {"class": cls} if cls else {}
                if cls and m[4] in ("sub", "tsub"):
                    rec["components"] = db.standard_components(cls, [])        # 0.12.3: the required roles only (R), removable
                    rec["behaviour"] = db.default_behaviour(cls)              # catalog default by class, changeable
                return self.send_html(app.page(_("New {section}").format(section=m[4]) + (f" — {cls}" if cls else ""), app.form(models, m[1], m[4], rec, path, back=back), db))
            m = re.fullmatch(r"/model/(bfd|pfd|bal|ctrl|team|piping)/(\w+)/(\d+)/(\w+)/(\d+)/edit", path)
            if m:
                models = Models(db)
                rec = models.files[m[1]].children(m[2], int(m[3]))[int(m[5])]
                errors = ()
                std = parse_qs(urlparse(self.path).query).get("std", [""])[0]
                if m[4] in ("sub", "tsub") and not rec.get("same_as") and (std or not rec.get("components")):
                    rec = json.loads(json.dumps(rec))          # required set on request (std=1, std=all also the defaults), or automatically when the item has no components yet
                    added = db.standard_components(rec.get("class", ""), rec.get("components", []), ("R", "D") if std == "all" else ("R",),
                                                      variant=tables.variant_text(rec.get("attrs")))
                    if added:
                        rec["_saved_components"] = len(rec.get("components", []))      # the proposed rows have no component page yet
                        rec["components"] = rec.get("components", []) + added
                        errors = (_("{n} standard component(s) added below — not saved yet: check them and press Save").format(n=len(added)),)
                    elif std:
                        errors = (_("Nothing to add: the item already has the components the catalog asks for"),)
                if m[4] in ("sub", "tsub") and not rec.get("behaviour") and not rec.get("same_as"):
                    rec = dict(rec, behaviour=db.default_behaviour(rec.get("class", "")))
                ret = parse_qs(urlparse(self.path).query).get("ret", [""])[0]      # 0.15.28: opened from Along the line: the way back to it
                ret = ret if re.fullmatch(r"/model/piping/lines/\d+/edit", ret) else ""
                return self.send_html(app.page(_("Edit {section}").format(section=m[4]), app.form(models, m[1], m[4], rec, path, errors, back=f"/model/{m[1]}/{m[2]}/{m[3]}/{m[4]}", ret=ret), db))
            m = re.fullmatch(r"/model/pfd/(\w+)/(\d+)/(sub|tsub)/(\d+)/agitator", path)       # 0.13.25: what the button will add
            if m:
                lst = Models(db).files["pfd"].children(m[1], int(m[2]))
                item = lst[int(m[4])]
                edit = f"/model/pfd/{m[1]}/{m[2]}/{m[3]}/{m[4]}/edit"
                noz, ags, mos = agitator_candidates(lst, item)

                def pick(name, rows, chosen, new):
                    opts = "".join(f"<option value='{E(str(v))}'{' selected' if v == chosen else ''}>{E(lab)}</option>" for v, lab in rows)
                    return f"<select name='{name}'>{opts}<option value=''{'' if chosen is not None else ' selected'}>{E(new)}</option></select>"
                intro = _("{name} gets an agitator as an object of its own, and the motor that drives it. What is already there is proposed: "
                          "choose it, or leave 'a new one' and it is created.").format(name=item.get("name", ""))
                rows = [(_("Nozzle of the vessel that carries the agitator"), pick("nozzle", noz[0], noz[1], _("a new nozzle, role agitator"))),
                        (_("Agitator (AG), mounted on that nozzle"), pick("agitator", ags[0], ags[1], _("a new agitator"))),
                        (_("Motor (MO) that drives the agitator"), pick("motor", mos[0], mos[1], _("a new motor")))]
                note = _("Proposed: the nozzles of the vessel that carry nothing, the agitators of this equipment that are mounted on nothing, the motors "
                         "that drive nothing. Tags are given by the database at the Load that follows. On the P&ID the vessel is then drawn without the "
                         "agitator of its symbol. A VSD, if there is one, is added by hand: it drives the motor.")
                body = (f"<p>{E(intro)}</p><form method='post' action='{E(path)}'><div class='wrap'><table><tbody>"
                        + "".join(f"<tr><td>{E(lab)}</td><td>{sel}</td></tr>" for lab, sel in rows)
                        + f"</tbody></table></div><p class='help'>{E(note)}</p><button class='btn'>{E(_('Add agitator and motor'))}</button> "
                        f"<a class='btn sec' href='{E(edit)}'>{E(_('Cancel'))}</a></form>")
                return self.send_html(app.page(_("Agitator of {name}").format(name=item.get("name", "")), body, db))
            m = re.fullmatch(r"/model/pfd/(\w+)/(\d+)/(sub|tsub)/(\d+)/comp/(\d+)/edit", path)
            if m:
                models = Models(db)
                item = models.files["pfd"].children(m[1], int(m[2]))[int(m[4])]
                comps = item.get("components", [])
                if int(m[5]) >= len(comps):
                    return self.send_html(app.page(_("Not found"), f"<p>{E(path)}</p>", db), 404)
                back = f"/model/pfd/{m[1]}/{m[2]}/{m[3]}/{m[4]}/edit"
                return self.send_html(app.page(_("Component {name} of {item}").format(name=comps[int(m[5])].get("name", "?"), item=item.get("name", "")),
                                               app.component_form(models, item, comps[int(m[5])], path, back), db))
            self.send_html(app.page(_("Not found"), f"<p>{E(path)}</p>", db), 404)
        finally:
            db.con.close()

    def _post(self, path: str):
        app = self.app
        db = app.db()
        user = self.user()
        try:
            form = self.form_data()
            # optimistic lock (0.10): a save on a model file that changed since the page was opened is refused
            mk = re.match(r"/model/(\w+)/", path + "/")
            fk = mk[1] if mk and mk[1] in Models(db).files else ("bal" if path == "/balance" else None)
            if fk and "_version" in form:
                msg = Models(db).files[fk].conflict(form)
                if msg:
                    back = self.headers.get("Referer") or f"/model/{fk}"
                    return self.send_html(app.page(_("Not saved"), f"<div class='banner'>{E(msg)}</div><p><a class='btn' href='{E(back)}'>{_('back')}</a></p>", db, user), 409)
            if path == "/assistant/screen":                # 0.15.92 (point 70): what the user has in front of them (static/assistant.js)
                from ..ops import assistant as asst
                db.con.close()
                try:
                    data = json.loads(getattr(self, "last_raw", "") or "{}")
                except ValueError:
                    data = {}
                asst.set_screen(app.root, data if isinstance(data, dict) else {}, app.state.last)
                return self.send_json({"ok": True})
            if path.startswith("/assistant/"):             # 0.15.92 (point 70): the forms of the assistant strip
                from . import assistant_strip
                db.con.close()
                try:
                    form = dict(form, sel_list=parse_qs(getattr(self, "last_raw", "") or "").get("sel", []))     # 0.16.36: the boxes ticked
                    res = assistant_strip.post(app, user, path, form)
                except ValueError as e:
                    res = (str(e.args[0] if e.args else e), False)
                if res:
                    app.state.flash = res
                return self.redirect(self.headers.get("Referer") or "/")
            if path == "/save-as":                         # 0.15.74: Save as — the copy opens in its own dashboard
                from .. import project_copy
                try:
                    r = project_copy.save_as(app.root, Path((form.get("folder") or "").strip()), (form.get("code") or "").strip() or None,
                                             form.get("name"), form.get("client"), user=user)
                except (ValueError, OSError) as e:
                    return self.send_html(app.page(_("Create a fork"), save_as_form(app.root, db, form, str(e), code=app.code), db, user), 400)
                new = open_app(self.apps, root=r["root"])
                new.state.flash = (project_copy.summary(r), all(ld["ok"] for ld in r["loads"]))
                self.send_response(303)
                self.send_header("Location", f"/p/{quote(new.code)}/")
                for c in self.session_cookie():
                    self.send_header("Set-Cookie", c)
                self.end_headers()
                return
            if path == "/symbol-nozzles":                  # 0.15.24: the list of the nozzles under the preview, from the same fields
                return self._symbol_preview(db, form, nozzles=True)
            if path == "/symbol-preview":                  # 0.15.16
                return self._symbol_preview(db, form)
            if path == "/settings/pid-preview":            # 0.15.31: the look of the P&ID, not saved: a small drawing
                from . import settings_tab
                from ..pid import look as lookm
                try:
                    lk = lookm.validate(settings_tab.look_values(form) if settings_tab.look_values(form) != "standard" else {})
                except ValueError as e:
                    return self.send_text(str(e), 400)
                data = lookm.sample(lk).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/xml; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                return self.wfile.write(data)
            m = re.fullmatch(r"/run/(\w+)", path)
            if m and m[1] == "update_all":                      # 0.16.44 (point 96): everything again, in one job
                return self._update_all(app, Models(db), "/")
            if m and m[1] == "lists_stale":                     # 0.15.53: the lists older than their models, one after the other
                models = Models(db)
                stale = [a for a, (c, _w) in cards.list_states(db, models.files).items() if c == "old"]
                acts = {a["id"]: a for a in models.forms["actions"]}
                todo = [acts[a] for a in stale if a in acts]
                if not todo:
                    app.state.flash = (_("All the lists are up to date."), True)
                    return self.redirect("/")
                if actions.running(app.root) is not None:
                    app.state.flash = (_("{label} is still running: wait for it to finish").format(label=actions.running(app.root).label), False)
                    return self.redirect("/")
                act = dict(todo[-1], id="lists_stale", label=_("Lists: {names}").format(names=", ".join(a["label"] for a in todo)))
                return self._start_job(app, models, act, "/", also=[(a["label"], a["cmd"]) for a in todo[:-1]])
            if m:
                models = Models(db)
                act = next((a for a in models.forms["actions"] if a["id"] == m[1]), None)
                if not act:
                    return self.send_html(_("unknown action"), 404)
                back = form.get("back") or ""
                busy = actions.running(app.root)
                if busy is not None:                                # 0.13.10: one command at a time
                    app.state.flash = (_("{label} is still running: wait for it to finish").format(label=busy.label), False)
                    return self.redirect(back if back.startswith("/") else "/")
                if not act["id"].startswith("load_"):               # 0.13.10: drawings, lists, exports… run in the background
                    return self._start_job(app, models, act, back)
                db.con.close()
                paths = {k: str(mf.path.relative_to(app.root).as_posix()) for k, mf in models.files.items()}
                code, out, secs = actions.run(models.db, act["cmd"], paths)
                app.state.last = (act["label"], code, out, secs)
                if back.startswith("/") and back != "/":          # 0.11.6: Load from a model page: stay there, short result on top
                    app.state.flash = load_summary(act["label"], code, out)
                    return self.redirect(back)
                return self.redirect("/")
            m = re.fullmatch(r"/model/pfd/deleted/(\d+)/restore", path)      # 0.13.13
            if m:
                return self._restore_deleted(db, app, user, int(m[1]))
            m = re.fullmatch(r"/model/pfd/deleted/(\d+)/purge", path)        # 0.15.42: out of the trash for good
            if m:
                return self._purge_deleted(db, app, user, int(m[1]), form)
            if path == "/last/clear":                        # 0.13.15: the output box of the dashboard is emptied (and the bar with it)
                app.state.last = None
                actions.dismiss(app.root)
                return self.redirect("/")
            if path == "/job/clear":                         # 0.13.10: the bar of a finished command is dismissed
                actions.dismiss(app.root)
                return self.redirect(self.headers.get("Referer") or "/")
            if path == "/workflow/mark":                       # 0.14.7: a person's decision on a step, through workflow_mark
                from .. import ops
                params = {"step": form.get("step", ""), "what": form.get("what", "")}
                if form.get("unit"):
                    params["unit"] = form["unit"]
                db.con.close()
                res = ops.run(app.root, "workflow_mark", params, actor=user or None)
                app.state.flash = ("\n".join(res.get("changes", [])), True) if res.get("ok") else (res["error"]["message"], False)
                back = "/workflow?phase=" + quote(form.get("back", "")) + (("&unit=" + quote(form["unit"])) if form.get("unit") else "") + "#steps"
                return self.redirect(back)
            if path == "/review/decide":                       # point 71: accept / confirm / remove a decision on a finding of the review
                from .. import ops
                params = {k: form[k] for k in ("key", "what", "text") if form.get(k)}
                db.con.close()
                res = ops.run(app.root, "review_decide", params, actor=user or None)
                app.state.flash = (("\n".join(list(res.get("changes", [])) + list(res.get("warnings", []))) if res.get("ok") else res["error"]["message"]), bool(res.get("ok")))
                return self.redirect("/status#review")
            if path == "/workflow/complete":                   # 0.14.8: completed / reviewed / reopen, through the operations
                from .. import ops
                kind, what = form.get("kind", ""), form.get("what", "complete")
                params = {("phase" if kind == "phase" else "document"): form.get("id", "")}
                if form.get("unit"):
                    params["unit"] = form["unit"]
                if what != "reopen":
                    params["what"] = what
                db.con.close()
                res = ops.run(app.root, "phase_reopen" if what == "reopen" else "phase_complete", params, actor=user or None)
                rev = ""
                if res.get("ok"):
                    app.state.flash = ("\n".join(list(res.get("changes", [])) + list(res.get("warnings", []))), True)
                    rev = (res.get("data") or {}).get("propose_rev", "") if what == "complete" else ""
                else:
                    app.state.flash = (res["error"]["message"], False)
                back = form.get("back", "")
                q_ = []
                if kind == "phase" and back:
                    q_.append("phase=" + quote(back))
                if form.get("unit"):
                    q_.append("unit=" + quote(form["unit"]))
                if rev:
                    q_.append("rev=" + quote(rev))
                return self.redirect("/workflow" + ("?" + "&".join(q_) if q_ else "") + ("#documents" if kind != "phase" else "#steps"))
            if path == "/virgil/hide-next":                   # 0.14.5
                from .. import virgil as vg
                vg.set_state(app.root, hide_next=form.get("on") == "1")
                return self.redirect("/")
            m = re.fullmatch(r"/virgil/(\w+)", path)
            if m:                                            # 0.14.5: a step of Virgil, saved through its operation
                from . import virgil_tab
                from .. import ops
                from .. import virgil as vg
                step, go = m[1], form.get("go") or "next"
                if step not in vg.STEP_IDS:                  # 0.15.2: a step no longer in Virgil (an old form)
                    return self.redirect("/virgil")
                if go == "back":
                    return self.redirect("/virgil/" + vg.prev_of(step))
                if go == "skip":
                    return self.redirect("/virgil/" + vg.next_of(step))
                if go == "close":
                    vg.set_state(app.root, open=False)
                    return self.redirect("/")
                if go == "finish":
                    vg.set_state(app.root, done="done")
                    return self.redirect("/")
                call = virgil_tab.params(step, form)
                if step == "goal" and call:                  # 0.14.7: a narrower goal on a project with data — ask first
                    from . import workflow_tab
                    from .. import workflow as wfl
                    try:
                        eng = workflow_tab.engine(db, app.root, Models(db).files)
                        ticks = call[1]["values"]["project"].get("deliverables")
                        impact = wfl.goal_impact(eng, form["goal"], ticks) if (form["goal"] != eng.goal["id"] or form["goal"] == "custom") else []
                        if impact:
                            title = wfl.goal_title(wfl.goal_of(eng.cat, form["goal"], ticks))
                            hidden = {"project.goal": form["goal"], **({"goal_form": "1", **{f"deliv.{d}": "on" for d in ticks}} if ticks is not None else {})}
                            return self.send_html(app.page(_("Virgil"), workflow_tab.goal_confirm(hidden, impact, title), db))
                    except (wfl.CatalogError, ValueError):
                        pass
                if call:
                    db.con.close()
                    res = ops.run(app.root, call[0], call[1], actor=user or None)
                    if not res.get("ok"):
                        app.state.flash = (res["error"]["message"], False)
                        return self.redirect("/virgil/" + step)
                    app.state.flash = ("\n".join(res.get("changes", [])), True)
                vg.set_state(app.root, done=step)
                return self.redirect("/virgil/" + vg.next_of(step))
            if path == "/settings/save":                     # 0.14.3: through the operation settings_set
                from . import settings_tab
                from .. import ops
                values = settings_tab.values_from_form(form)
                new_goal = (values.get("project") or {}).get("goal")
                if new_goal and not form.get("confirm_goal"):     # 0.14.7: a narrower goal leaves data outside — ask first
                    from . import workflow_tab
                    from .. import workflow as wfl
                    try:
                        eng = workflow_tab.engine(db, app.root, Models(db).files)
                        ticks = (values.get("project") or {}).get("deliverables")        # 0.14.9: a goal of the project's own
                        impact = wfl.goal_impact(eng, new_goal, ticks) if (new_goal != eng.goal["id"] or new_goal == "custom") else []
                        title = wfl.goal_title(wfl.goal_of(eng.cat, new_goal, ticks))
                    except (wfl.CatalogError, ValueError):
                        impact, title = [], new_goal
                    if impact:
                        return self.send_html(app.page(_("Settings"), workflow_tab.goal_confirm(form, impact, title), db))
                db.con.close()
                res = ops.run(app.root, "settings_set", {"values": values}, actor=user or None)
                if res.get("ok"):
                    app.state.flash = ("\n".join(list(res.get("changes", [])) + list(res.get("warnings", []))), True)
                else:
                    app.state.flash = (res["error"]["message"], False)
                return self.redirect("/settings")
            if path == "/settings/units":                    # 0.15.25: the table of the units of the project
                return self._settings_units(db, app, user, form)
            if path == "/propose-class":                     # 0.15.130 (point 82): the proposal of a new class, written in the project
                from . import class_proposal_page as cpp
                from .. import class_proposal as cp
                values = {n: form.get(n, "") for fields in cpp.FIELDS.values() for n, *_rest in fields}     # every field, empty ones too
                prop = cp.build(values)                      # the same file as the operation class_propose
                err, warn = cp.problems(prop)
                if err:
                    msg = _("the proposal is not complete: {errors}").format(errors="; ".join(err))
                    return self.send_html(app.page(_("Propose a new class"), cpp.page(app.root, values, [msg]), db))
                rel = cp.write(app.root, prop).relative_to(app.root).as_posix()
                from ..settings import _audit
                _audit(app.root, user, rel, _("proposal of a new class: {name}").format(name=values.get("name", "")))
                return self.send_html(app.page(_("Propose a new class"), cpp.written(rel, warn, values.get("name", "")), db))
            m = re.fullmatch(r"/plugin/([a-z][a-z0-9_]{1,30})/export", path)
            if m:                                            # 0.15.129 (point 81): an export of a plugin, in plugins/<name>/ of the project
                from .. import plugins
                db.con.close()
                try:
                    r = plugins.run_export(app.root, m[1], (form.get("export") or "").strip(), user)
                    app.state.flash = (_("Export {export} of the plugin {name}: {n} file(s) in {folder}").format(
                        export=form.get("export"), name=m[1], n=len(r["files"]), folder=r["folder"]) + ("\n" + "\n".join(r["files"]) if r["files"] else ""), True)
                except ValueError as exc:
                    app.state.flash = (str(exc), False)
                return self.redirect(f"/plugin/{m[1]}")
            if path == "/settings/plugins":                  # 0.15.124 (point 81): activate (after the rights) or switch off a plugin
                from . import settings_tab
                from .. import plugins
                name, do = (form.get("name") or "").strip(), form.get("do") or ""
                if do == "ask":
                    return self.send_html(app.page(_("Activate a plugin"), settings_tab.plugin_confirm(name), db))
                try:
                    plugins.set_active(name, do == "enable")
                    app.state.flash = ((_("Plugin {name} active on this computer: restart the dashboard to use all it offers.") if do == "enable"
                                        else _("Plugin {name} switched off on this computer.")).format(name=name), True)
                except ValueError as exc:
                    app.state.flash = (str(exc), False)
                return self.redirect("/settings")
            if path == "/sheets/relayout":                   # 0.15.83 (point 68): Reposition — preview, then the confirmation
                from .. import ops
                sheet = (form.get("relayout") or "").strip()
                go = form.get("go") == "apply"
                db.con.close()
                res = ops.run(app.root, "sheet_relayout", {"sheet": sheet}, actor=user or None, preview=not go)
                if not res.get("ok"):
                    app.state.flash = (res["error"]["message"], False)
                    return self.redirect("/sheets")
                if go:
                    app.state.flash = ("\n".join(list(res.get("changes", [])) + [_("The P&ID is generated; the version before is in the tab Drawings › versions.")]), True)
                    return self.redirect("/sheets")
                body = (f"<p>{E(_('Reposition lays the sheet out again from how its objects are connected: the flow from left to right, the process on top and the utilities below, the in-line objects on their stretch, the mounted objects above what carries them, the motors at their machine.'))}</p>"
                        f"<div class='banner'>{E(chr(10).join(res.get('changes', [])))}</div>"
                        f"<p class='warn'>{E(_('The places drawn by hand on this sheet are lost: its objects, the nozzles moved by hand, the texts moved against their symbols, the waypoints of its lines. The other sheets, the notes and the blocks of the instances do not change. The drawing as it is now is kept as a version (tab Drawings › versions). Close the drawing in draw.io first.'))}</p>"
                        f"<form method='post' action='/sheets/relayout'{cards.close_first()}><input type='hidden' name='relayout' value='{E(sheet)}'><input type='hidden' name='go' value='apply'>"
                        f"<button class='btn'>{E(_('Reposition and generate'))}</button> <a class='btn sec' href='/sheets'>{E(_('Cancel'))}</a></form>")
                return self.send_html(app.page(_("Reposition {sheet}").format(sheet=sheet), body, ProjectDB(app.root)))
            if path in ("/sheets/save", "/sheets/typical"):  # 0.14.2: through the operation sheets_edit (the same rules as an AI)
                from . import sheets as sheets_tab
                from .. import ops
                params = sheets_tab.edits_from_form(db, form) if path == "/sheets/save" else sheets_tab.typical_from_form(db, form)
                if not params:
                    app.state.flash = (_("Nothing changed."), True)
                    return self.redirect("/sheets")
                db.con.close()
                res = ops.run(app.root, "sheets_edit", params, actor=user or None)
                if res.get("ok"):
                    app.state.flash = ("\n".join(list(res.get("changes", [])) + list(res.get("warnings", []))
                                                 + [_("Generate the P&ID to see it.")]), True)
                else:
                    app.state.flash = (res["error"]["message"], False)
                return self.redirect("/sheets")
            if path == "/cfihos/import":                      # 0.16.61 (point 94): the CFIHOS tables in, preview then import
                from .. import ops
                db.con.close()
                params = {"folder": (form.get("folder") or "").strip(), "create_missing": bool(form.get("create_missing"))}
                res = ops.run(app.root, "cfihos_import", params, actor=user or None, preview=form.get("go") != "import")
                if res.get("ok"):
                    head = _("Preview — nothing written yet:") if res.get("preview") else _("Imported:")
                    app.state.flash = ("\n".join([head] + list(res.get("changes", [])) + list(res.get("warnings", [])[:30])), True)
                else:
                    app.state.flash = (res["error"]["message"], False)
                return self.redirect("/dexpi")
            if path == "/import":                             # 0.15: preview, then import, through items_import
                from . import import_tab
                from .. import ops
                params = import_tab.params_from_form(form)
                if not params["file"]:
                    return self.send_html(app.page(_("Import"), import_tab.page(form, {"ok": False, "error": {"code": "refused", "message": _("give the path of the file")}}), db))
                go = form.get("go") or "preview"
                db.con.close()
                res = ops.run(app.root, "items_import", params, actor=user or None, preview=(go != "import"))
                db2 = ProjectDB(app.root)
                extra = ""
                if go == "import" and res.get("ok"):                 # 0.15.68 (point 60): after the import, the catalog
                    from . import parts_project
                    extra = parts_project.match_banner(db2, user)
                return self.send_html(app.page(_("Import"), extra + import_tab.page(form, res), db2))
            if path == "/connections/by-role":               # 0.14.9
                return self._by_role(db, app, user, form)
            if path == "/connections/connect":               # 0.11.10
                return self._connect(db, app, user, form)
            if path == "/join":                              # 0.15.15
                return self._join(db, app, user, form)
            if path == "/join-all":                          # 0.15.32
                return self._join_all(db, app, user, form)
            if path == "/typical-port":                      # 0.15.38
                return self._typical_port(db, app, user, form)
            if path == "/port-rule":                         # 0.15.78
                return self._port_rule(db, app, user, form)
            if path == "/connections/cap":                   # 0.15.12
                return self._guided_cap(db, app, user, form)
            if path == "/connections/mount":                 # 0.13.5
                return self._guided_mount(db, app, user, form)
            if path == "/connections/mount-typ":             # 0.15.22: an object of a typical on a nozzle of the typical
                return self._mount_typ(db, app, user, form)
            if path == "/disconnect":                        # 0.15.22
                return self._disconnect(db, app, user, form)
            if path == "/connections/attach":                # 0.13.11
                return self._guided_attach(db, app, user, form)
            if path == "/connections/open-ends":             # 0.13.11
                return self._open_dead_ends(db, app, user)
            if path == "/orphans":                           # 0.15.19
                return self._clean_orphans(db, app, user, form)
            if path == "/fix":                               # 0.15.47 (point 50): Apply of a correction
                return self._fix_apply(db, app, user, form)
            if path == "/manoeuvre":                         # 0.15.49 (point 49b): Apply of a manoeuvre
                return self._manoeuvre_apply(db, app, user, form)
            if path == "/line/order":                        # 0.15.23: ↑ ↓ along the line
                return self._line_order(db, app, user, form)
            if path == "/line/header-space":                 # 0.17.2 (issue #41): space the tees of the header of a line
                return self._header_space(db, app, user, form)
            if path == "/line/element":                      # 0.15.28: Disconnect, Delete tap, put in line
                return self._line_element(db, app, user, form)
            if path == "/connections/inline":                # 0.13.5
                return self._guided_inline(db, app, user, form)
            if path == "/connections/tap":                   # 0.13.7
                return self._guided_tap(db, app, user, form)
            if path == "/confirm-values":                     # 0.17.2 (issue #44): Confirm selected / the group / all shown
                from . import confirm_page
                form["sel"] = parse_qs(getattr(self, "last_raw", "") or "").get("sel", [])
                msg, ok, back = confirm_page.post(app, user, form)
                app.state.flash = (msg, ok)
                return self.redirect(back)
            if path == "/import-file":                        # 0.16.15 (point 89): Read (preview of file_import) and Import
                from . import import_page
                db.con.close()
                html_, url = import_page.post(app, user, form, getattr(self, "uploads", {}) or {})
                if url:
                    return self.redirect(url)
                db = ProjectDB(app.root)
                return self.send_html(app.page(_("Import from a file"), html_, db))
            if path in ("/dexpi/read", "/dexpi/apply"):        # 0.12.2: DEXPI import — read (proposal), apply
                from .. import dexpi_import as di
                fpath = (form.get("path") or "").strip()
                try:
                    prop = di.read(Path(fpath).expanduser(), db.catalog)
                except (OSError, ValueError, ET.ParseError) as e:
                    return self.send_html(app.page("DEXPI", app.dexpi_page(db, {}, path=fpath, error=str(e)), db))
                if path == "/dexpi/read":
                    return self.send_html(app.page("DEXPI", app.dexpi_page(db, {}, prop, fpath), db))
                try:
                    r = di.apply(db, prop, (form.get("unit") or "").strip())
                except (ValueError, KeyError) as e:
                    return self.send_html(app.page("DEXPI", app.dexpi_page(db, {}, prop, fpath, error=str(e.args[0] if e.args else e)), db))
                models = Models(db)
                self._run_load(models, "bfd")
                code = self._run_load(models, "pfd")
                app.state.flash = None
                db2 = ProjectDB(app.root)
                try:
                    c = di.connect_lines(db2, prop, r["created"])
                finally:
                    db2.con.close()
                msg = _("Imported {n} objects from {file} (PFD loaded, code {code}); {m} line(s) written to the piping model — Load it").format(
                    n=len(r["created"]), file=Path(fpath).name, code=code, m=c["lines"])
                return self.redirect("/dexpi?msg=" + quote(msg + "".join(" · " + w for w in c["warnings"])))
            if path == "/connections/drawn/delete":          # 0.13.14: a proposal that is not wanted leaves the drawing
                from ..pid import drawn
                from .. import drawio_export as dxp
                models = Models(db)
                code = db.scalar("SELECT code FROM project")
                target = db.root / db.config["paths"].get("pid", "03_schematics/pid") / f"{code}-PID-001.drawio"
                pick = next((p_ for p_ in app._drawn_proposals(db, models.files["piping"].data) if str(p_["n"]) == (form.get("n") or "")), None)
                if pick is None:
                    return self.redirect("/connections?msg=" + quote(_("That proposal is no longer in the drawing")))
                n = drawn.delete(target, pick["edges"])
                rc, out = dxp.export(dxp.find_exe(db.config), target)          # the page that changed, so that the picture follows
                msg = _("{n} hand-drawn edge(s) removed from the P&ID ({frm} → {to}, page {page})").format(n=n, frm=pick["from"], to=pick["to"], page=pick["page_name"])
                return self.redirect("/connections?msg=" + quote(msg + ("" if rc == 0 else " — " + _("the picture is exported at the next Generate"))))
            if path == "/connections/drawn":                 # 0.11.13: accept lines drawn by hand in the P&ID
                from ..pid import drawn
                models = Models(db)
                pmf = models.files["piping"]
                props = app._drawn_proposals(db, pmf.data)
                which = None if form.get("n") == "all" else [int(form.get("n") or 0)]
                msgs = drawn.accept(pmf.data, props, which)
                if any(p_["status"] == "accepted" for p_ in props):
                    pmf.data.setdefault("level", "PIPING")
                    pmf.save(user, _("lines drawn in the P&ID"))
                    msgs.append(_("Load the piping model, then the P&ID"))
                return self.redirect("/connections?msg=" + quote(" · ".join(msgs) or _("nothing to accept")))
            if path == "/safety/mark":                         # point 71: a safety mark put or removed
                from . import safety_page
                db.con.close()
                return self.redirect(safety_page.post(app, user, form))
            if path == "/design-rules":                        # point 71
                from . import design_rules_page
                db.con.close()
                return self.redirect(design_rules_page.post(app, user, form))
            if path in ("/roles", "/roles/reset"):            # 0.15.89 (point 52)
                from . import roles_page
                db.con.close()
                return self.redirect(roles_page.post(app, user, form, path == "/roles/reset"))
            if path == "/open-marker":                        # 0.12.4: the other computer's marker was left behind: this one takes it
                prj.mark_open(app.root, self.user())
                back = form.get("back") or "/"
                return self.redirect(back if back.startswith("/") else "/")
            if path == "/snapshot/auto":                      # 0.11.9
                from .. import snapshot as snap
                snap.set_auto(app.root, form.get("on") == "1")
                app.state.flash = _("Automatic snapshot before every Load: {state}").format(state=_("on") if form.get("on") == "1" else _("off"))
                return self.redirect("/")
            if path == "/connect-ai/write":                   # 0.16.60 (LISTA 86): the entry in the configuration of Claude Desktop
                from .. import connect_ai as ca
                db.con.close()
                try:
                    w = ca.write()
                    app.state.flash = (_("Written: {file}").format(file=w["path"]) + ("\n" + _("The file as it was: {file}").format(file=w["backup"]) if w["backup"] else "")
                                       + "\n" + _("Quit Claude Desktop completely and start it again."), True)
                except (ValueError, OSError) as e:
                    app.state.flash = (str(e.args[0] if e.args else e), False)
                return self.redirect("/connect-ai")
            if path in ("/report", "/report/send"):         # 0.16.59 (LISTA 92): the row in ISSUES.md, then GitHub only after a yes
                from .. import issue_report as ir
                from ..settings import computer as computer_values
                import subprocess
                db.con.close()
                repo = computer_values().get("issue_repo", "")
                if path == "/report/send":
                    try:
                        sent = ir.send(repo, form.get("title") or "", form.get("body") or "")
                        if (form.get("row") or "").isdigit():
                            ir.mark(app.root, int(form["row"]), f"reported #{sent['number']} {sent['url']}")
                        app.state.flash = (_("Sent to {repo}: issue #{n} {url} (written in ISSUES.md)").format(repo=repo, n=sent["number"], url=sent["url"]), True)
                    except (ValueError, OSError, subprocess.SubprocessError) as e:
                        app.state.flash = (str(e.args[0] if e.args else e), False)
                    return self.redirect("/report")
                try:
                    r = ir.report(app.root, form.get("text") or "", form.get("expected") or "", form.get("area") or "other",
                                  form.get("from") or "", form.get("obj") or "", app.state.last[0] if app.state.last else "", user or "")
                except ValueError as e:
                    app.state.flash = (str(e.args[0] if e.args else e), False)
                    return self.redirect("/report")
                title, body = ir.github_text(form.get("text") or "", form.get("expected") or "", r["context"], with_object=False)
                title_o, body_o = ir.github_text(form.get("text") or "", form.get("expected") or "", r["context"], with_object=True)
                head = (_("Row {n} of ISSUES.md already says it: nothing was written again.") if r["duplicate"]
                        else _("Written in ISSUES.md, row {n}.")).format(n=r["row"]["n"])
                body_html = (f"<div class='banner' style='background:#eaf6e6;border-color:#18a303'>{E(head)}</div>"
                             f"<p>{E(_('To send it to the developers, read the text below: it goes as it is (you can still change it on GitHub).'))}</p>"
                             f"<pre style='white-space:pre-wrap;max-width:760px'>{E(title)}\n\n{E(body)}</pre>"
                             f"<p><a class='btn' target='_blank' rel='noopener' href='{E(ir.github_url(title, body))}'>{E(_('Open the form on GitHub, filled in'))}</a> "
                             + (f"<a class='btn sec' target='_blank' rel='noopener' href='{E(ir.github_url(title_o, body_o))}'>{E(_('…with the object'))}</a>" if r["context"].get("object") else "")
                             + "</p>")
                if ir.gh_ready(repo):
                    body_html += (f"<form method='post' action='/report/send'><input type='hidden' name='row' value='{r['row']['n']}'>"
                                  f"<input type='hidden' name='title' value='{E(title)}'><input type='hidden' name='body' value='{E(body)}'>"
                                  f"<p><button class='btn'>{E(_('Send it to {repo} now').format(repo=repo))}</button> "
                                  f"<span class='k'>{E(_('with the GitHub command line of this computer'))}</span></p></form>")
                return self.send_html(app.page(_("Report a problem"), body_html, db))
            if path == "/scope/set":                          # 0.16.57 (issue #31): Mark existing / Mark new of the boxes ticked
                from .. import ops
                db.con.close()
                picked = parse_qs(getattr(self, "last_raw", "") or "").get("sel", [])
                if not picked:
                    app.state.flash = (_("Tick at least one box."), False)
                    return self.redirect("/scope")
                res = ops.run(app.root, "scope_set", {"targets": picked, "scope": form.get("scope") or ""}, actor=user or None)
                app.state.flash = (("\n".join(res.get("changes", [])) or _("nothing to change")) if res.get("ok") else res["error"]["message"], bool(res.get("ok")))
                return self.redirect("/scope")
            if path == "/requests/batch":                     # 0.16.36 (point 90bis): Approve selected / Discard selected
                from .assistant_strip import batch
                db.con.close()
                try:
                    app.state.flash = batch(app.root, user, form.get("do") or "", parse_qs(getattr(self, "last_raw", "") or "").get("sel", []))
                except ValueError as e:
                    app.state.flash = (str(e.args[0] if e.args else e), False)
                return self.redirect("/requests")
            m_oh = re.fullmatch(r"/requests/(\d+)/only-here", path)
            if m_oh:                                          # 0.17.2 (issue #45): a request valid only for this project
                from ..ops import run as ops_run
                res = ops_run(app.root, "request_only_here", {"requests": [int(m_oh[1])], "on": form.get("on") != "0"}, actor=user or None)
                app.state.flash = ("; ".join(res.get("changes") or []) if res.get("ok") else res["error"]["message"], bool(res.get("ok")))
                return self.redirect("/requests")
            m = re.fullmatch(r"/requests/(\d+)/(approve|reject)", path)
            if m:                                             # 0.14.0: a request of an AI is carried out, or closed
                from ..ops import requests as ai_rq
                try:
                    if m[2] == "reject":
                        closed = ai_rq.reject(app.root, int(m[1]), user)
                        app.state.flash = (_("Proposal or request {n} dismissed.").format(n=m[1]) if closed.get("note")
                                           else _("Request {n} rejected: nothing was changed.").format(n=m[1]))
                    else:
                        db.con.close()
                        from ..ops import assistant as asst            # 0.15.99: checked first, as the Accept of the strip
                        res = asst.accept(app.root, int(m[1]), user or "user", seen=form.get("seen") or "")
                        if res.get("refreshed"):
                            app.state.flash = (_("Request {n}: the project changed since it was asked and it would now do something else. Its new "
                                                 "changes are below: check them and approve again.").format(n=m[1]), False)
                        elif res.get("failed"):
                            from .assistant_strip import failed_text
                            app.state.flash = (failed_text(int(m[1]), res), False)
                        elif res.get("ok"):
                            lines = [_("Request {n} carried out.").format(n=m[1])] + list(res.get("changes", [])) + list(res.get("warnings", []))
                            app.state.flash = ("\n".join(lines), True)
                        else:
                            app.state.flash = (res["error"]["message"], False)
                except ValueError as e:
                    app.state.flash = (str(e.args[0] if e.args else e), False)
                return self.redirect("/requests")
            if path == "/snapshot":                           # 0.11.8: git commit of the project folder, as the CLI does
                db.con.close()
                msg = (form.get("message") or "").strip().replace("{", "{{").replace("}", "}}")
                code, out, secs = actions.run(db, ["snapshot", *([msg] if msg else [])], {})
                app.state.flash = (out.strip() or _("(no output)"), code == 0)
                return self.redirect("/")
            if path == "/balance":
                models = Models(db)
                mf = models.files["bal"]
                page = BalancePage(db, mf)
                errors = page.apply(form)
                if errors:   # nothing saved; the page shows the typed values (in memory), invalid cells dropped
                    return self.send_html(app.page(_("Balance (recorded)"), page.render(form.get("case"), str(mf.path.relative_to(db.root).as_posix()), errors), db))
                mf.save(user, _("balance case {case}").format(case=form.get("case", "")))
                return self.redirect(f"/balance?case={quote(form.get('case', ''))}")
            if path.startswith("/corp/"):                                   # 0.15.69: a form of OpenPnID Corporate
                from .. import parts_costing
                res = parts_costing.post(db, path, form, user)
                if res[0] == "redirect":
                    return self.redirect(res[1])
                return self.send_html(app.page(res[1], res[2], db, user), 200 if parts_costing.get() else 404)
            if path.startswith("/parts/"):                                  # 0.15.66 (point 60): the parts catalogs
                res = parts_page.post(db, path, form, getattr(self, "last_raw", ""), user)
                if res[0] == "redirect":
                    return self.redirect(res[1])
                return self.send_html(app.page(res[1], res[2], db, user), res[3] if len(res) > 3 else 400)
            m = re.fullmatch(r"/blueprints/(export|import|typicalize|rename|delete|update)", path)
            if m:
                from .. import blueprint as bpm
                back = form.get("back") or "/blueprints"
                try:
                    if m[1] == "export":
                        code = (form.get("code") or "").strip()
                        if form.get("item"):                                          # 0.11.9
                            out = bpm.export_item(db, form["item"].strip(), code, None, force=bool(form.get("force")))
                        elif form.get("equipment") and not db.rows("SELECT 1 FROM typical WHERE code = ?", (code,)):
                            out = bpm.export_equipment(db, int(form["equipment"]), code, None, force=bool(form.get("force")))
                        else:
                            out = bpm.export_typical(db, code, None, force=bool(form.get("force")))
                        msg = _("Written: {file}").format(file=out)
                    elif m[1] == "import":
                        layers = [v for v in parse_qs(self.last_raw, keep_blank_values=True).get("layers", [])] or list(bpm.LAYERS)
                        mode = form.get("mode") or "typical"
                        if form.get("confirm") != "1":                                 # 0.15.49 (point 40): what arrives, first
                            return self.send_html(app.page(_("Import a blueprint"), app._bp_import_preview(db, form, parse_qs(self.last_raw, keep_blank_values=True)), db))
                        edits = {}
                        for k, v in form.items():
                            if k.startswith(("bp_name.", "bp_service.")) and k.split(".", 1)[1].isdigit():
                                edits.setdefault(int(k.split(".", 1)[1]), {})["name" if k.startswith("bp_name.") else "service"] = v
                        if mode in ("equipment", "into"):                              # 0.11.9: a plain equipment, or into one; Load PFD, then the rows
                            into = int(form["into"]) if mode == "into" and form.get("into") else None
                            if mode == "into" and into is None:
                                raise ValueError(_("choose the equipment to add the objects to"))
                            pmap = {k[5:]: v for k, v in form.items() if k.startswith("port.") and v.strip()}      # 0.11.13
                            r = bpm.import_blueprint(db, form.get("what", ""), None, layers, mode="equipment", unit=form.get("unit"), name=form.get("name"), into=into, ports=pmap, edits=edits)
                            msg = _("Imported {bp} as objects of equipment '{name}' (unit {unit}) from {source}: {layers}").format(
                                bp=r["code"], name=r["pending"]["equipment_name"], unit=r["pending"]["unit"], source=r["source"], layers=", ".join(r["layers"]))
                            msg += "".join("\n" + _("written: {file}").format(file=f) for f in r["files"]) + "".join("\n" + _("warn: {message}").format(message=w) for w in r["warnings"])
                            models = Models(db)
                            code = self._run_load(models, "pfd")
                            fl = app.state.flash
                            app.state.flash = None
                            msg += "\n" + (fl[0] if isinstance(fl, tuple) else str(fl or ""))
                            if code in (0, 2) and (r["pending"].get("ctrl") or r["pending"].get("lines")):
                                db2 = ProjectDB(app.root)
                                try:
                                    c = bpm.connect_pending(db2, r["pending"])
                                finally:
                                    db2.con.close()
                                msg += "".join("\n" + _("written: {file}").format(file=f) for f in c["files"]) + "".join("\n" + _("warn: {message}").format(message=w) for w in c["warnings"])
                                msg += "\n" + _("{n} control row(s) and {m} line(s) written on the new tags — Load the control model and the piping model").format(n=c["ctrl_rows"], m=c["lines"])
                        else:
                            r = bpm.import_blueprint(db, form.get("what", ""), (form.get("as_code") or "").strip() or None, layers, edits=edits)
                            msg = _("Imported typical {code} from {source}: {layers}").format(code=r["code"], source=r["source"], layers=", ".join(r["layers"]))
                            msg += "".join("\n" + _("written: {file}").format(file=f) for f in r["files"]) + "".join("\n" + _("warn: {message}").format(message=w) for w in r["warnings"])
                            msg += "\n" + _("Next: add equipment rows with typical = {code} and n (PFD model), then Load the PFD model, then Load the control model and the piping model").format(code=r["code"])
                    elif m[1] == "rename":                                            # 0.11.9
                        out = bpm.rename(form.get("what", ""), (form.get("new_code") or "").strip(), db.config)
                        msg = _("Renamed: {file}").format(file=out)
                    elif m[1] == "delete":
                        msg = _("Deleted: {file}").format(file=bpm.delete(form.get("what", ""), db.config))
                    elif m[1] == "update":
                        layers = [v for v in parse_qs(self.last_raw, keep_blank_values=True).get("layers", [])] or list(bpm.LAYERS)
                        r = bpm.update_from_blueprint(db, form.get("code", ""), (form.get("what") or "").strip() or None, layers)
                        msg = _("Typical {code} updated from blueprint {bp}").format(code=r["code"], bp=r["blueprint"])
                        msg += "".join("\n" + _("written: {file}").format(file=f) for f in r["files"]) + "".join("\n" + _("warn: {message}").format(message=w) for w in r["warnings"])
                        msg += "\n" + _("Next: Load the PFD model (the instances follow the typical), then the control model and the piping model")
                        back = f"/blueprints/diff/{quote(form.get('code', ''))}"
                    else:
                        r = bpm.typicalize(db, int(form.get("equipment", "0")), (form.get("code") or "").strip())
                        msg = _("Typical {code} written to {file}: roles {roles}").format(code=form.get("code"), file=r["file"], roles=", ".join(r["roles"]))
                        msg += "".join("\n" + _("warn: {message}").format(message=w) for w in r["warnings"])
                    return self.redirect(back + ("&" if "?" in back else "?") + "msg=" + quote(msg))
                except (ValueError, KeyError, FileNotFoundError, FileExistsError) as e:
                    return self.redirect(back + ("&" if "?" in back else "?") + "error=" + quote(str(e.args[0] if e.args else e)))
            m = re.fullmatch(r"/versions/(.+\.drawio)/restore", path)   # 0.15.33: undo / redo of a drawing
            if m:
                from .. import drawing_history as dh
                dr = Drawings(db)
                p = dr.drawing_path(m[1])
                back = "/versions/" + m[1]
                if p is None:
                    return self.redirect("/drawings")
                if not form.get("confirm"):
                    app.state.flash = (_("Close the drawing in draw.io and tick 'closed in draw.io': nothing was changed."), False)
                    return self.redirect(back)
                try:
                    r = dh.restore(p, form.get("file", ""), by=user or "", keep=dh.keep_of(db.config))
                except KeyError as e:
                    app.state.flash = (str(e.args[0]), False)
                    return self.redirect(back)
                msg = _("{drawing} is back to its version of {when}").format(drawing=p.name, when=r["restored"]["when"].replace("T", " "))
                if r["kept"] is not None:
                    msg += " — " + _("the drawing as it was is kept as a version: going back to it undoes this")
                app.state.flash = (msg, True)
                return self.redirect(back)
            m = re.fullmatch(r"/drawing/(.+\.drawio)/export", path)
            if m:
                code, out = Drawings(db).export(m[1])
                app.state.last = (_("Export {name}").format(name=Path(m[1]).stem), code, out, 0.0)
                return self.redirect("/drawings")
            if path == "/model/piping/settings":              # 0.11
                models = Models(db)
                mf = models.files["piping"]
                if (msg := mf.conflict(form)):
                    return self.send_html(app.page(_("Piping model"), f"<div class='banner'>{E(msg)}</div>" + app.model_overview(db, models, "piping"), db))
                for k in ("master_case", "line_name", "line_label"):
                    v = (form.get(k) or "").strip()
                    if v:
                        mf.data[k] = v
                    else:
                        mf.data.pop(k, None)
                mf.data.setdefault("level", "PIPING")
                mf.save(user, _("piping settings"))
                return self.redirect("/model/piping")
            if path == "/model/piping/import-classes":        # 0.11
                from .. import piping
                codes = parse_qs(self.last_raw, keep_blank_values=True).get("codes", [])
                try:
                    r = piping.import_classes(db, codes) if codes else {"added": []}
                except ValueError as e:
                    return self.send_html(app.page(_("Piping model"), f"<div class='banner'>{E(str(e))}</div>" + app.model_overview(db, Models(db), "piping"), db))
                return self.redirect("/model/piping")
            m = re.fullmatch(r"/model/(bfd|pfd|bal|ctrl|team|piping)/raw", path)
            if m:
                models = Models(db)
                try:
                    data = json.loads(form.get("text", ""))
                except json.JSONDecodeError as e:
                    err = _("Invalid JSON: {error}").format(error=e)
                    return self.send_html(app.page(_("{model} — raw JSON").format(model=m[1]), app.raw(db, models, m[1], form.get("text"), err), db))
                mf = models.files[m[1]]
                mf.data = data
                mf.save(user, _("raw JSON"))
                return self.redirect(f"/model/{m[1]}")
            # section records
            m = re.fullmatch(r"/model/(bfd|pfd|bal|ctrl|team|piping)/(\w+)/new", path)
            if m:
                return self._save(db, m[1], m[2], None, None, form, path)
            m = re.fullmatch(r"/model/(bfd|pfd|bal|ctrl|team|piping)/(\w+)/(\d+)/edit", path)
            if m:
                return self._save(db, m[1], m[2], None, int(m[3]), form, path)
            m = re.fullmatch(r"/model/pfd/equipment/(\d+)/sub/(\d+)/promote", path)
            if m:                                                   # 0.11.5
                return self._promote(db, int(m[1]), int(m[2]))
            m = re.fullmatch(r"/model/pfd/(equipment|typicals)/(\d+)(?:/(sub|tsub)/(\d+))?/duplicate", path)
            if m:                                                   # 0.11.2
                if form.get("same") and m[1] == "equipment" and m[3] == "sub":   # 0.11.8: duplicate as a same-as copy
                    return self._duplicate_same_as(db, app, user, int(m[2]), int(m[4]))
                if form.get("same") and m[1] == "typicals" and m[3] == "tsub":   # 0.15.10
                    return self._duplicate_typ_same_as(db, app, user, int(m[2]), int(m[4]))
                return self._duplicate(db, app, user, m[1], int(m[2]), m[3], int(m[4]) if m[4] else None)
            m = re.fullmatch(r"/model/(bfd|pfd|bal|ctrl|team|piping)/(\w+)/(\d+)/delete", path)
            if m:
                models = Models(db)
                mf = models.files[m[1]]
                gone = mf.section(m[2])[int(m[3])]
                if m[1] == "pfd" and m[2] == "equipment" and (msg := self._masters_in_use(models, gone, gone.get("sub", []) or [])):
                    return self.send_html(app.page(_("Not deleted"), f"<div class='banner'>{E(msg)}</div><p><a class='btn' href='/model/pfd/equipment'>{_('back')}</a></p>", db), 409)
                if (m[1] == "pfd" and m[2] in ("equipment", "typicals", "streams")) or (m[1] == "piping" and m[2] == "lines"):   # 0.13.11, 0.15.19
                    return self._delete_pfd(db, app, user, form, models, path, m[2], int(m[3]), None)
                if m[1] == "ctrl" and m[2] == "states" and gone.get("code") and sum(1 for x in mf.section("states") if x.get("code") == gone["code"]) == 1:
                    return self._delete_state(db, app, user, form, path, str(gone["code"]))          # 0.16.22: with its rows
                del mf.section(m[2])[int(m[3])]
                mf.save(user, _("delete {section} {key}").format(section=m[2], key=models.key_of(m[1], m[2], gone)))
                return self.redirect(f"/model/{m[1]}/{m[2]}")
            m = re.fullmatch(r"/model/(bfd|pfd|bal|ctrl|team|piping)/(\w+)/(\d+)/(\w+)/new", path)
            if m:
                return self._save(db, m[1], m[4], int(m[3]), None, form, path, parent_sec=m[2])
            m = re.fullmatch(r"/model/pfd/(\w+)/(\d+)/(sub|tsub)/(\d+)/agitator", path)       # 0.13.25
            if m:
                return self._add_agitator(db, app, m[1], int(m[2]), m[3], int(m[4]), form)
            m = re.fullmatch(r"/model/pfd/(\w+)/(\d+)/(sub|tsub)/(\d+)/comp/(\d+)/edit", path)
            if m:
                models = Models(db)
                mf = models.files["pfd"]
                item = mf.children(m[1], int(m[2]))[int(m[4])]
                comps = item.setdefault("components", [])
                j = int(m[5])
                if j >= len(comps):
                    return self.send_html(_("not found"), 404)
                comp = dict(comps[j])
                errors = []
                name = (form.get("name") or "").strip()
                if not name:
                    errors.append(_("name: required"))
                if any(i != j and c.get("name") == name for i, c in enumerate(comps)):
                    errors.append(_("component '{name}' twice").format(name=name))
                comp["name"] = name
                comp["kind"] = form.get("kind") if form.get("kind") in tables.KINDS else "other"
                for k in ("role", "direction", "description"):
                    v = (form.get(k) or "").strip()
                    if v:
                        comp[k] = v
                    else:
                        comp.pop(k, None)
                if comp.get("role") and " " in comp["role"]:
                    errors.append(_("role '{role}' — no spaces (use _)").format(role=comp["role"]))
                elif comp.get("role"):                                 # 0.15.41: a role of the class
                    from ..db import role_problem
                    problem = role_problem(db.ccat or {}, str(item.get("class") or ""), comp["role"])
                    if problem:
                        errors.append(problem)
                attrs, errs = tables.attrs_from_form(form)
                errors += errs
                if attrs:
                    comp["attrs"] = attrs
                else:
                    comp.pop("attrs", None)
                back = f"/model/pfd/{m[1]}/{m[2]}/{m[3]}/{m[4]}/edit"
                if errors:
                    return self.send_html(app.page(_("Component {name} of {item}").format(name=name or "?", item=item.get("name", "")),
                                                   app.component_form(models, item, comp, path, back, errors), db))
                was = comps[j].get("name")
                follow = set()
                if was and was != name:                       # 0.13.18: renamed on its own page — what names it follows
                    parent_rec = mf.section(m[1])[int(m[2])]
                    rm = Removal(mf.data, models.files["piping"].data, models.files["ctrl"].data)
                    follow = rename_component(mf.data, models.files["piping"].data, models.files["ctrl"].data,
                                              rm.item_ids(parent_rec, item, m[1] == "typicals"), was, name)
                comps[j] = comp
                mf.save(user, _("component {name} of {item}").format(name=name, item=item.get("name", "")))
                for key_ in ("ctrl", "piping"):
                    if key_ in follow:
                        models.files[key_].save(user, _("component {name} of {item}").format(name=name, item=item.get("name", "")))
                if follow:
                    note, good = [_("{old} is now {new}: what named it follows").format(old=was, new=name)], True
                    for key_ in ("pfd", "ctrl", "piping"):
                        if key_ == "pfd" or key_ in follow:
                            code = self._run_load(models, key_)
                            text, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
                            note.append(text)
                            good = good and ok and code == 0
                    app.state.flash = ("\n".join(x for x in note if x), good)
                return self.redirect(back)
            m = re.fullmatch(r"/model/(bfd|pfd|bal|ctrl|team|piping)/(\w+)/(\d+)/(\w+)/(\d+)/edit", path)
            if m:
                return self._save(db, m[1], m[4], int(m[3]), int(m[5]), form, path, parent_sec=m[2])
            m = re.fullmatch(r"/model/(bfd|pfd|bal|ctrl|team|piping)/(\w+)/(\d+)/(\w+)/(\d+)/delete", path)
            if m:
                models = Models(db)
                mf = models.files[m[1]]
                gone = mf.children(m[2], int(m[3]))[int(m[5])]
                if m[1] == "pfd" and m[4] == "sub" and (msg := self._masters_in_use(models, mf.section("equipment")[int(m[3])], [gone])):
                    return self.send_html(app.page(_("Not deleted"), f"<div class='banner'>{E(msg)}</div><p><a class='btn' href='/model/pfd/{m[2]}/{m[3]}/sub/{m[5]}/edit'>{_('back')}</a></p>", db), 409)
                if m[1] == "pfd" and m[4] in ("sub", "tsub"):                    # 0.13.11
                    return self._delete_pfd(db, app, user, form, models, path, m[2], int(m[3]), int(m[5]))
                del mf.children(m[2], int(m[3]))[int(m[5])]
                mf.save(user, _("delete {section} {key}").format(section=m[4], key=models.key_of(m[1], m[4], gone)))
                return self.redirect(f"/model/{m[1]}/{m[2]}/{m[3]}/{m[4]}")
            self.send_html(_("not found"), 404)
        finally:
            try:
                db.con.close()
            except sqlite3.ProgrammingError:
                pass

    def _duplicate(self, db, app, user, parent_sec: str, pi: int, sec: str | None, si: int | None):
        """0.11.2: copy of an equipment, of a tagged item, or of an object of a typical (see webui/duplicate.py)."""
        models = Models(db)
        pfd, ctrl = models.files["pfd"], models.files["ctrl"]
        if parent_sec == "typicals":
            if sec != "tsub":
                return self.send_html(_("not found"), 404)
            typ = pfd.section("typicals")[pi]
            subs = typ.setdefault("sub", [])
            orig = subs[si]
            role = dup.free_role({x.get("role") for x in subs}, orig.get("role", ""))
            subs.insert(si + 1, dup.copy_item(orig, role=role))
            pfd.save(user, _("duplicate {name} of typical {code}").format(name=orig.get("name", ""), code=typ.get("code")))
            n = dup.copy_ctrl_rows(ctrl.data, {f"{typ['code']}.{orig.get('role')}": f"{typ['code']}.{role}"})
            if n:
                ctrl.save(user, _("control rows of {ref}").format(ref=f"{typ['code']}.{role}"))
            app.state.flash = _("Copied as {ref} (attributes proposed), {n} control row(s) copied. Correct the name, then Load PFD and control.").format(ref=f"{typ['code']}.{role}", n=n)
            return self.redirect(f"/model/pfd/typicals/{pi}/tsub/{si + 1}/edit")
        eqs = pfd.section("equipment")
        eq = eqs[pi]
        if sec is None:                                           # a whole equipment
            if eq.get("typical"):
                new = dup.copy_equipment(eq, {})
                new["n"] = 1 + max((int(e.get("n") or 0) for e in eqs if e.get("typical") == eq["typical"]), default=0)
                new["name"] = re.sub(r"\d+$", "", eq.get("name", "")).strip() + f" {new['n']}" if re.search(r"\d+$", eq.get("name", "")) else new["name"]
            else:
                tags = {}
                if eq.get("id") is not None:
                    for i, s in enumerate(eq.get("sub", []) or []):
                        r = db.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.equipment_id = ? "
                                    "AND se.class_code = ? AND se.name = ? AND se.status = 'active'", (int(eq["id"]), s.get("class"), s.get("name")))
                        if r:
                            tags[i] = r[0]["tag15p"]
                new = dup.copy_equipment(eq, tags)
            at = pi + 1
            if eq.get("typical"):                                  # a new instance goes after the last instance of its typical
                at = 1 + max(i for i, e in enumerate(eqs) if e.get("typical") == eq["typical"])
            eqs.insert(at, new)
            pfd.save(user, _("duplicate equipment {name}").format(name=eq.get("name", "")))
            target = f"/model/pfd/equipment/{at}/edit"
        else:
            if eq.get("typical"):
                return self.send_html(_("This equipment is an instance of a typical: duplicate the object in the typical."), 400)
            subs = eq.setdefault("sub", [])
            orig = subs[si]
            subs.insert(si + 1, dup.copy_item(orig))
            pfd.save(user, _("duplicate {name}").format(name=orig.get("name", "")))
            target = f"/model/pfd/equipment/{pi}/sub/{si + 1}/edit"
        # the tags exist only after the PFD Load: run it, then copy the control rows onto the new tags
        act = next(a for a in models.forms["actions"] if a["id"] == "load_pfd")
        paths = {k: str(mf.path.relative_to(app.root).as_posix()) for k, mf in models.files.items()}
        db.con.close()
        code, out, secs = actions.run(models.db, act["cmd"], paths)
        app.state.last = (act["label"], code, out, secs)
        if code not in (0, 2):                                    # 2 (0.11.6): records skipped elsewhere, the copy itself may be in
            app.state.flash = (_("Copy saved, but the PFD Load failed (see the dashboard): the control rows were not copied. Fix the model, Load, and copy them by hand if needed."), False)
            return self.redirect(target)
        db2 = ProjectDB(app.root)
        try:
            models = Models(db2)
            pfd, ctrl = models.files["pfd"], models.files["ctrl"]
            eqs = pfd.section("equipment")
            mapping, n_states = {}, 0
            if sec is None:
                new = eqs[at]
                if new.get("id") is not None and eq.get("id") is not None and not eq.get("typical"):
                    for s in eq.get("sub", []) or []:
                        old_t = db2.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.equipment_id = ? "
                                         "AND se.class_code = ? AND se.name = ? AND se.status = 'active'", (int(eq["id"]), s.get("class"), s.get("name")))
                        new_t = db2.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.equipment_id = ? "
                                         "AND se.class_code = ? AND se.name = ? AND se.status = 'active'", (int(new["id"]), s.get("class"), s.get("name")))
                        if old_t and new_t:
                            mapping[old_t[0]["tag15p"]] = new_t[0]["tag15p"]
                if new.get("id") is not None and eq.get("id") is not None:
                    n_states = dup.copy_equipment_states(ctrl.data, eq["id"], new["id"])
                what = _("equipment #{id}").format(id=new.get("id"))
            else:
                copy_rec = eqs[pi]["sub"][si + 1]
                if eq.get("id") is not None:
                    old_t = db2.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.equipment_id = ? "
                                     "AND se.class_code = ? AND se.name = ? AND se.status = 'active'", (int(eq["id"]), orig.get("class"), orig.get("name")))
                    new_t = db2.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.equipment_id = ? "
                                     "AND se.class_code = ? AND se.name = ? AND se.status = 'active'", (int(eq["id"]), copy_rec.get("class"), copy_rec.get("name")))
                    if old_t and new_t:
                        mapping[old_t[0]["tag15p"]] = new_t[0]["tag15p"]
                what = ", ".join(mapping.values()) or copy_rec.get("name", "")
            n = dup.copy_ctrl_rows(ctrl.data, mapping) if mapping else 0
            if n or n_states:
                ctrl.save(user, _("control rows copied to {what}").format(what=what))
            app.state.flash = _("Copied: {what} (attributes proposed); {n} control row(s) and {s} plant-state row(s) copied, interlocks not. "
                                "Correct the copy, then Load the control model.").format(what=what, n=n, s=n_states)
            if code == 2:
                app.state.flash = (app.state.flash + "\n" + load_summary(act["label"], code, out)[0], False)
        finally:
            db2.con.close()
        return self.redirect(target)

    def _by_role(self, db, app, user, form):
        """0.14.9: the form of the box By role: one candidate → the operation; more → a page to choose (the candidates of the role first)."""
        from .. import ops
        from ..ops import by_role
        mount = bool(form.get("item"))
        try:
            if mount:
                cands, _roles = by_role.mount_candidates(db, form["item"].strip(), form.get("host", "").strip())
                many = len(cands) > 1
            else:
                outs, ins = by_role.connect_candidates(db, form.get("from", "").strip(), form.get("to", "").strip())
                many = len(outs) > 1 or len(ins) > 1
        except ValueError as e:
            return self.redirect("/connections?error=" + quote(str(e)))
        if many:                                                     # the person chooses
            if mount:
                pairs = [(form["item"].strip(), c) for c in cands]
                text = _("More than one nozzle of {host} can carry {item}: choose.").format(host=form.get("host"), item=form["item"])
            else:
                pairs = [(a, b) for a in outs for b in ins]
                text = _("More than one way from {frm} to {to}: choose the nozzles (those of the role first).").format(frm=form.get("from"), to=form.get("to"))
            btns = "".join(f"<form method='post' action='/connections/connect' style='margin:4px 0'><input type='hidden' name='from' value='{E(a)}'>"
                           f"<input type='hidden' name='to' value='{E(b)}'><input type='hidden' name='load' value='1'>"
                           f"<button class='btn sec'>{E(a)} → {E(b)}</button></form>" for a, b in pairs[:24])
            return self.send_html(app.page(_("Choose"), f"<h2>{E(_('Choose'))}</h2><p>{E(text)}</p>{btns}<p><a class='btn sec' href='/connections'>{E(_('Cancel'))}</a></p>", db))
        params = {"item": form["item"].strip(), "host": form.get("host", "").strip()} if mount else {"from": form["from"].strip(), "to": form["to"].strip()}
        db.con.close()
        res = ops.run(app.root, "mount_by_role" if mount else "connect_by_role", params, actor=user or None)
        if res.get("ok"):
            return self.redirect("/connections?msg=" + quote("\n".join(res.get("changes", []))))
        return self.redirect("/connections?error=" + quote(res["error"]["message"]))

    def _port_rule(self, db, app, user, form):
        """0.15.78: POST /port-rule — preview, save or remove the rule of a port (operations port_rule_set / port_rule_delete)."""
        typ, pc, back = (form.get("typical") or "").strip(), (form.get("port") or "").strip(), form.get("back") or "/model/pfd/typicals"
        page = f"/port-rule?typical={quote(typ, safe='')}&port={quote(pc, safe='')}&back={quote(back, safe='')}"
        from .. import ops
        go = form.get("go") or "preview"
        db.con.close()
        if go == "delete":
            res = ops.run(app.root, "port_rule_delete", {"typical": typ, "port": pc}, actor=user or None)
        else:
            mode = form.get("mode") if form.get("mode") in ("same_source", "nozzle_each", "header") else "same_source"
            params = {"typical": typ, "port": pc, "mode": mode}
            for k in (("source", "type", "host", "role") if mode != "header" else ("line",)):
                if (form.get(k) or "").strip():
                    params[k] = form[k].strip()
            if mode == "header" and (form.get("equipment") or "").strip().isdigit():
                params["equipment"] = int(form["equipment"].strip())
            res = ops.run(app.root, "port_rule_set", params, actor=user or None, preview=(go != "save"))
        if not res.get("ok"):
            return self.redirect(page + "&error=" + quote(str((res.get("error") or {}).get("message") or "?")))
        if go == "preview":
            return self.redirect(page + "&preview=" + quote("\n".join(res.get("changes") or [])))
        app.state.flash = ("\n".join(res.get("changes") or []), True)
        return self.redirect(back)

    def _typical_port(self, db, app, user, form):
        """0.15.38: POST /typical-port — the port and the line of the typical from (or to) the nozzle, in one step; PFD then piping saved
        and loaded. Errors go back to the page."""
        from ..db import check_ports
        models = Models(db)
        ref, back = (form.get("from") or "").strip(), form.get("back") or "/model/pfd/typicals"
        page = f"/typical-port?from={quote(ref, safe='')}&back={quote(back, safe='')}"
        try:
            g = self.app._guide(models)
            st = g.start(ref)
            if not st.get("typical") or st.get("port"):
                raise ValueError(_("{ref} is not a nozzle of an object of a typical").format(ref=ref))
            pfd = models.files["pfd"]
            typ = next(t for t in pfd.data.get("typicals", []) or [] if t.get("code") == st["typical"])
            if (form.get("existing") or "").strip():               # 0.15.54: a port the typical has: only the line
                code = form["existing"].strip()
                port = next((x for x in typ.get("ports", []) or [] if isinstance(x, dict) and x.get("code") == code), None)
                if port is None:
                    raise ValueError(_("typical {code} has no port {port}").format(code=typ["code"], port=code))
                pdir = port.get("direction") or "in"
                frm, to = (f"port:{code}", st["ref"]) if (st.get("direction") == "in" or (pdir == "in" and st.get("direction") != "out")) else (st["ref"], f"port:{code}")
                g.connect_typical(frm, to)
                piping_mf = models.files["piping"]
                piping_mf.data.setdefault("level", "PIPING")
                piping_mf.save(user, _("connect {frm} -> {to}").format(frm=frm, to=to))
                code_l = self._run_loads(models, ("piping",))
                msg, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
                app.state.flash = (_("line {frm} → {to} added to the typical {code}").format(frm=frm, to=to, code=typ["code"])
                                   + ("\n" + msg if msg else ""), ok and code_l in (0, 2))
                return self.redirect(back)
            code = (form.get("code") or "").strip().upper()
            port = {"code": code, "direction": form.get("direction") if form.get("direction") in tables.PORT_DIRS else "bidir",
                    "name": (form.get("name") or "").strip() or code}
            if form.get("kind") in ("utility",):
                port["kind"] = "utility"
            if (form.get("service") or "").strip():
                port["service"] = form["service"].strip()
            if (form.get("size") or "").strip():
                try:
                    v = float(form["size"].replace(",", "."))
                except ValueError:
                    raise ValueError(_("port {port}: the DN is a number ({value})").format(port=code, value=form["size"])) from None
                port["size"] = int(v) if v == int(v) else v
            ports = [dict(x) for x in typ.get("ports", []) or [] if isinstance(x, dict)] + [port]
            check_ports(typ["code"], ports)
            # the line of the typical: inlet nozzle <- port, outlet nozzle -> port; a nozzle both ways: from the nozzle
            frm, to = (f"port:{code}", st["ref"]) if st.get("direction") == "in" else (st["ref"], f"port:{code}")
            typ["ports"] = ports
            g.connect_typical(frm, to)                     # the port is in the file data already: the guide reads it there
            pfd.save(user, _("port {port} of typical {code} from {ref}").format(port=code, code=typ["code"], ref=ref))
            piping_mf = models.files["piping"]
            piping_mf.data.setdefault("level", "PIPING")
            piping_mf.save(user, _("connect {frm} -> {to}").format(frm=frm, to=to))
            code_l = self._run_loads(models, ("pfd", "piping"))
            msg, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
            app.state.flash = (_("port {port} added to the typical {code}, with its line {frm} → {to}").format(port=code, code=typ["code"], frm=frm, to=to)
                               + ("\n" + msg if msg else ""), ok and code_l in (0, 2))
            return self.redirect(back)
        except (KeyError, ValueError, StopIteration) as e:
            return self.redirect(page + "&error=" + quote(str(e.args[0] if e.args else e)))

    def _connect(self, db, app, user, form):
        """0.11.10: two ends -> a line in the piping model (a tee when the outlet already feeds a line: PFD Load in between)."""
        from ..ops import connections as cn
        models = Models(db)
        back = "/connections"
        if form.get("guide"):                                  # 0.13.5: from the guided page — errors go back there
            back = f"/connect?from={quote(form['guide'], safe='')}&back={quote(form.get('back') or '/connections', safe='')}"
        sep = "&" if "?" in back else "?"
        db3 = None
        nxt = self._next_of(db, models, form)                 # 0.15.11: before the Loads close the request's connection
        try:
            from ..ops.guided import TYP_REF_RE
            m = cn.mount_or_line(db, models.files["pfd"].data, form.get("from", ""), form.get("to", ""))      # 0.16.18: an instrument is mounted, never a line
            if not m and any(TYP_REF_RE.match((form.get(k) or "").strip()) for k in ("from", "to")) and \
                    not any(cn.TAG_RE.match((form.get(k) or "").strip().partition(":")[0]) for k in ("from", "to")):
                piping_mf = models.files["piping"]             # 0.13.5: a line of a typical
                r = self.app._guide(models).connect_typical((form.get("from") or "").strip(), (form.get("to") or "").strip())
                piping_mf.data.setdefault("level", "PIPING")
                piping_mf.save(user, _("connect {frm} -> {to}").format(frm=form.get("from"), to=form.get("to")))
                return self._after_line(models, r, bool(form.get("load")), form.get("back") or "", nxt)
            if m:                                              # 0.13.1: an object on a nozzle or on a tap of a line — no line is made
                r = cn.mount(db, models.files["pfd"].data, models.files["piping"].data, m)
                mf = models.files[r["model"]]
                if r["model"] == "piping":
                    mf.data.setdefault("level", "PIPING")
                if r.get("pfd_changed"):                   # 0.15.15: the components the object was missing, in the PFD model
                    models.files["pfd"].save(user, _("components of {tag} for the mount").format(tag=m["item"]["tag"]))
                mf.save(user, _("mount {tag}").format(tag=m["item"]["tag"]))
                code = self._run_loads(models, ("pfd", "piping") if r.get("pfd_changed") else (r["model"],))
                msg, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
                app.state.flash = (r["message"] + ("\n" + msg if msg else ""), ok and code in (0, 2))
                ret = form.get("back") or ""
                if r["model"] == "piping":
                    return self.redirect(f"/model/piping/lines/{r['index']}/edit" + self._ret_q(ret))
                return self.redirect(ret if self._ret_q(ret) else back)   # 0.15.10: back to the items
            a = cn.parse_end(db, form.get("from", ""))
            b = cn.parse_end(db, form.get("to", ""))
            if a["kind"] in ("signal", "electrical") or b["kind"] in ("signal", "electrical"):     # 0.11.11: to the control model
                ctrl_mf = models.files["ctrl"]
                r = cn.connect_signal(db, ctrl_mf.data, a, b, form.get("service"))
                ctrl_mf.data.setdefault("level", "CTRL")
                ctrl_mf.save(user, _("connect {frm} -> {to}").format(frm=a["ref"], to=b["ref"]))
                app.state.flash = r["message"]
                return self.redirect(f"/model/ctrl/connections/{r['index']}/edit" + self._ret_q(form.get("back") or ""))
            piping_mf = models.files["piping"]
            piping = piping_mf.data
            tee_tag = None
            if a["kind"] != "inline" and cn._taken(piping, a["ref"]) is not None:
                pfd_mf = models.files["pfd"]
                tee = cn.prepare_tee(db, pfd_mf.data, piping, a)
                if tee is None:
                    raise ValueError(_("{ref} already feeds a line and no tee can be placed").format(ref=a["ref"]))
                pfd_mf.save(user, _("tee {name}").format(name=tee["name"]))
                code = self._run_load(models, "pfd")
                db2 = ProjectDB(app.root)
                try:
                    tee_tag = cn.tee_tag(db2, tee)
                finally:
                    db2.con.close()
                if code not in (0, 2) or not tee_tag:
                    raise ValueError(_("the tee was written to the PFD model but has no tag (the Load failed: see the dashboard) — fix and connect again"))
                db3 = ProjectDB(app.root)                      # the Load closed the request's connection
                models = Models(db3)
                piping_mf = models.files["piping"]
                piping = piping_mf.data
            r = cn.connect(db3 or db, piping, a, b, form.get("service"), tee_tag)
            piping.setdefault("level", "PIPING")
            piping_mf.save(user, _("connect {frm} -> {to}").format(frm=a["ref"], to=b["ref"]))
            if r["action"] in ("line", "tee", "close"):        # a complete line: its form, for class, DN and values
                return self._after_line(models, r, bool(form.get("load")), form.get("back") or "", nxt)
            return self.redirect(back + sep + "msg=" + quote(r["message"]))
        except (ValueError, KeyError) as e:
            return self.redirect(back + sep + "error=" + quote(str(e.args[0] if e.args else e)))
        finally:
            if db3 is not None:
                db3.con.close()

    @staticmethod
    def _ret_q(ret: str, nxt: str = "") -> str:
        """0.15.10: '?ret=…' — the page the work started from (the list of the items where Connect was pressed), carried by the form
        of the line so that its button 'back' goes there. 0.15.11: '&next=…' — the form of the object at the other end of the line,
        to go on from there with the next line."""
        q = []
        if ret and re.fullmatch(r"/model/[\w/]+", ret):                  # from the items only
            q.append("ret=" + quote(ret, safe=""))
        if nxt and NEXT_RE.fullmatch(nxt):
            q.append("next=" + quote(nxt, safe=""))
        return "?" + "&".join(q) if q else ""

    def _next_of(self, db, models: Models, form) -> str:
        """0.15.11: the form of the object at the other end of the line just made from the guided page (the one clicked there) —
        an object of a typical or a tagged item; '' for a port, a battery limit or a terminal."""
        guide = (form.get("guide") or "").strip()
        if not guide:
            return ""
        start = guide.partition(":")[0]
        other = next((e for e in ((form.get("to") or "").strip(), (form.get("from") or "").strip()) if e and e.partition(":")[0] != start), "")
        obj = other.partition(":")[0]
        if not obj:
            return ""
        m = re.fullmatch(r"([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)", obj)
        if m:                                                   # CODE.role: an object of a typical
            for ti, typ in enumerate(models.files["pfd"].data.get("typicals", []) or []):
                if typ.get("code") == m[1]:
                    for ci, s in enumerate(typ.get("sub", []) or []):
                        if s.get("role") == m[2]:
                            url = "/model/pfd/typicals/%d/tsub/%d/edit" % (ti, ci)
                            return url
            return ""
        url = self.app._tag_form(db, obj)
        return url if NEXT_RE.fullmatch(url) else ""

    def _after_line(self, models: Models, r: dict, load: bool, ret: str = "", nxt: str = ""):
        """A line was written: its form opens; from the guided page (0.13.5) the piping model is loaded first, so that the line
        has its number at once. 0.15.10: with the way back to where Connect was pressed."""
        app = self.app
        if not load:
            app.state.flash = r["message"]
            return self.redirect(f"/model/piping/lines/{r['index']}/edit" + self._ret_q(ret, nxt))
        code = self._run_load(models, "piping")
        msg, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
        app.state.flash = (r["message"] + ("\n" + msg if msg else ""), ok and code in (0, 2))
        return self.redirect(f"/model/piping/lines/{r['index']}/edit" + self._ret_q(ret, nxt))

    def _guided_cap(self, db, app, user, form):
        """0.15.12: a cap on a free nozzle — an item of class CAP added next to the host (in its equipment, or in the typical by role),
        mounted on the nozzle, with the size and the mating connection of the nozzle; the PFD model is loaded."""
        from ..ops.guided import ConnectGuide
        from ..db import norm_role
        models = Models(db)
        ref, back = (form.get("guide") or "").strip(), form.get("back") or "/connections"
        page = f"/cap?from={quote(ref, safe='')}&back={quote(back, safe='')}"
        try:
            g = self.app._guide(models)
            st = g.start(ref)
            state = (g.typical_status(st["typical"], st["role"]) if st.get("typical") else g.status(st["tag"])).get(st["nozzle"], {})
            if state.get("state") != "free" or (state.get("rank") or "main") == "tap":
                raise ValueError(_("{ref} is not a free nozzle: it has a line or carries an object").format(ref=st["ref"]))
            owner, item, comp = self.app._host_nozzle(models, st)
            a = comp.get("attrs") if isinstance(comp.get("attrs"), dict) else {}
            kind = form.get("type") if form.get("type") in App.CAP_TYPES else App.cap_type_for(str(a.get("connection") or ""))
            ca = {k: a[k] for k in ("size", "rating") if a.get(k) not in (None, "")}
            if a.get("connection"):
                ca["connection"] = ProjectDB.mating(a["connection"])
            cap = {"class": "CAP", "name": "", "mounted_on": "", "attrs": {"type": kind},
                   "components": [{"name": "N1", "kind": "nozzle", "role": "process_connection", "direction": "bidir", **({"attrs": ca} if ca else {})}]}
            host_name = str(item.get("name") or item.get("role") or st["tag"])
            names = {str(s.get("name") or "") for s in owner.get("sub", []) or []}
            name = _("Cap {nozzle} {item}").format(nozzle=st["nozzle"], item=host_name)
            k = 2
            while name in names:
                name, k = _("Cap {nozzle} {item}").format(nozzle=st["nozzle"], item=host_name) + f" {k}", k + 1
            cap["name"] = name
            if st.get("typical"):
                roles = {str(s.get("role") or "") for s in owner.get("sub", []) or []}
                role = norm_role(f"cap_{item['role']}_{st['nozzle']}")
                cap = {"class": "CAP", "role": role if role not in roles else dup.free_role(roles, role), **{k_: v for k_, v in cap.items() if k_ != "class"}}
                cap["mounted_on"] = f"{item['role']}:{st['nozzle']}"
            else:
                cap["mounted_on"] = f"{st['tag']}:{st['nozzle']}"
            owner.setdefault("sub", []).append(cap)
            models.files["pfd"].save(user, _("cap on {ref}").format(ref=st["ref"]))
        except (KeyError, ValueError) as e:
            return self.redirect(page + "&error=" + quote(str(e.args[0] if e.args else e)))
        code = self._run_load(models, "pfd")
        msg, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
        app.state.flash = (_("{kind} on {ref}: {name}").format(kind=kind, ref=st["ref"], name=cap["name"]) + ("\n" + msg if msg else ""), ok and code in (0, 2))
        return self.redirect(back if back.startswith("/") else "/connections")

    def _guided_mount(self, db, app, user, form):
        """0.13.5: the object chosen on the guided page goes on the nozzle — mounted_on in the PFD model, loaded at once."""
        from ..ops import connections as cn
        models = Models(db)
        ret = form.get("back") or "/connections"
        guide = f"/connect?from={quote(form.get('guide', ''), safe='')}&mount=1&back={quote(ret, safe='')}"
        try:
            g = self.app._guide(models)
            m = g.mount_request(form.get("item", ""), g.start(form.get("guide", "")))
            r = cn.mount(db, models.files["pfd"].data, models.files["piping"].data, m)
            models.files["pfd"].save(user, _("mount {tag}").format(tag=m["item"]["tag"]))
            code = self._run_load(models, "pfd")
            msg, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
            app.state.flash = (r["message"] + ("\n" + msg if msg else ""), ok and code in (0, 2))
            return self.redirect(ret if ret.startswith("/") else "/connections")
        except (ValueError, KeyError) as e:
            return self.redirect(guide + "&error=" + quote(str(e.args[0] if e.args else e)))

    def _settings_units(self, db, app, user, form):
        """0.15.25: add or change a unit (the same symbol), remove one that nothing uses, go back to the standard table. Writes
        project.json › units (the whole table of the project) and the table uom of the database."""
        from .. import units as un
        back = "/settings#units"
        rows = un.project_units(db.config)
        do, sym = form.get("do"), (form.get("symbol") or "").strip()
        if do == "standard":
            cfg_path = db.root / "project.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg.pop("units", None)
            cfg_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            db.config.pop("units", None)
            msg = _("The standard table of the units is back.")
        elif do == "add":
            q = (form.get("quantity") or "").strip()
            if not sym or not q or len(sym) > 20:
                app.state.flash = (_("A unit needs its symbol (20 characters at most) and its quantity."), False)
                return self.redirect(back)
            old = next((r for r in rows if r["symbol"] == sym), None)
            if old:
                old["quantity"], old["description"] = q, (form.get("description") or "").strip() or old["description"]
                msg = _("Unit {unit} changed: {quantity}.").format(unit=sym, quantity=q)
            else:
                rows.append({"id": max([r["id"] for r in rows] + [0]) + 1, "symbol": sym, "quantity": q, "description": (form.get("description") or "").strip()})
                msg = _("Unit {unit} added to the table ({quantity}).").format(unit=sym, quantity=q)
            un.write_project_units(db.root, rows)
            db.config["units"] = rows
        elif do == "remove":
            where = un.used(db).get(sym, [])
            if where:
                app.state.flash = (_("{unit} is used ({n}: {where}): it stays in the table.").format(unit=sym, n=len(where), where="; ".join(where[:5])), False)
                return self.redirect(back)
            rows = [r for r in rows if r["symbol"] != sym]
            un.write_project_units(db.root, rows)
            db.config["units"] = rows
            msg = _("Unit {unit} removed from the table.").format(unit=sym)
        else:
            return self.redirect(back)
        un.sync(db)
        db.con.commit()
        app.state.flash = (msg, True)
        return self.redirect(back)

    def _mount_typ(self, db, app, user, form):
        """0.15.22: an object of a typical goes on a free nozzle of another object of the typical — its field mounted_on (ROLE:N) in the
        file; the PFD model is saved and loaded (every instance follows)."""
        models = Models(db)
        back = form.get("back") or "/model/pfd/typicals"
        back = back if back.startswith("/") else "/model/pfd/typicals"
        code, role, on = (form.get("typical") or "").strip(), (form.get("item") or "").strip(), (form.get("on") or "").strip()
        g = self.app._guide(models)
        typ = next((t for t in models.files["pfd"].data.get("typicals", []) or [] if t.get("code") == code), None)
        rec = next((x for x in (typ or {}).get("sub", []) or [] if x.get("role") == role), None)
        if rec is None or str(rec.get("mounted_on") or "").strip() or g.mounted_where(code=code, role=role):
            app.state.flash = (_("{item} is not an object of {typical} free to mount (already mounted, or gone).").format(item=f"{code}.{role}", typical=code), False)
            return self.redirect(back)
        use = self.app._line_use(models, rec, f"{code}.{role}", code)        # 0.15.59 (point 56): not an object in line
        if use["inline"]:
            app.state.flash = (_("{tag} is in-line on {line}: a mounted object hangs on one nozzle, an in-line one sits between two pieces of line — take it off the line first")
                               .format(tag=f"{code}.{role}", line=use["inline"][1]), False)
            return self.redirect(back)
        if on not in {p_["value"] for p_ in g.typ_mount_places(code, role) if p_["kind"] == "nozzle"}:
            app.state.flash = (_("{on} is not a free nozzle of {typical} for {item} (taken meanwhile?).").format(on=on, typical=code, item=role), False)
            return self.redirect(back)
        rec["mounted_on"] = on
        rec.pop("mounted_side", None)                   # 0.15.55: a new place: the side is proposed again from the flow
        models.files["pfd"].save(user, _("mount {item} on {on}").format(item=f"{code}.{role}", on=on))
        code_ = self._run_load(models, "pfd")
        msg, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
        app.state.flash = (_("{item} mounted on {on}: every instance follows.").format(item=f"{code}.{role}", on=f"{code}.{on}") + ("\n" + msg if msg else ""), ok and code_ in (0, 2))
        return self.redirect(back)

    def _disconnect(self, db, app, user, form):
        """0.15.22: Disconnect confirmed — 'mounted_on' cleared, or the tap of the line that carries the object emptied (the tap
        stays, open); saved and loaded."""
        models = Models(db)
        ref, back = (form.get("item") or "").strip(), form.get("back") or "/connections"
        back = back if back.startswith("/") else "/connections"
        if form.get("confirm") != "1":
            return self.redirect(f"/disconnect?item={quote(ref, safe='')}&back={quote(back, safe='')}")
        g = self.app._guide(models)
        code, role = self.app._typ_ref(models, ref)
        where = g.mounted_where(code=code, role=role) if code else g.mounted_where(tag=ref)
        if not where:
            app.state.flash = (_("{item} is not mounted on anything.").format(item=ref), False)
            return self.redirect(back)
        pfd, piping = models.files["pfd"], models.files["piping"]
        if where["kind"] == "tap":
            ln = piping.data["lines"][where["line"]]
            names = {ref, role} if code else {ref}
            for tp in ln.get("taps") or []:
                if isinstance(tp, dict) and str(tp.get("item") or "") in names:
                    tp.pop("item", None)
            piping.save(user, _("{item} disconnected from {on}").format(item=ref, on=f"{where['label']} {where['tap']}"))
            keys, on = ["piping"], _("{line}, tap {tap}").format(line=where["label"], tap=where["tap"])
        else:
            groups = ([t for t in pfd.data.get("typicals", []) or [] if t.get("code") == code] if code
                      else [e for e in pfd.data.get("equipment", []) or [] if not e.get("typical")])
            for grp in groups:
                for x in grp.get("sub", []) or []:
                    if isinstance(x, dict) and ((code and x.get("role") == role) or (not code and x.get("tag") == ref)):
                        x.pop("mounted_on", None)
                        x.pop("mounted_side", None)                 # 0.15.55
            pfd.save(user, _("{item} disconnected from {on}").format(item=ref, on=where["ref"]))
            keys, on = ["pfd"], where["ref"]
        code_ = self._run_loads(models, keys)
        msg, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
        app.state.flash = (_("{item} disconnected from {on}: {on} is free, {item} is to mount again.").format(item=ref, on=on) + ("\n" + msg if msg else ""), ok and code_ in (0, 2))
        return self.redirect(back)

    def _guided_tap(self, db, app, user, form):
        """0.13.7: the object chosen in the small window of the line form goes on a tap of the line — a new one, or the open
        one named; without an object, an empty tap. Saved and loaded."""
        from ..ops import connections as cn
        models = Models(db)
        back = form.get("line") or ""
        m = re.fullmatch(r"/model/piping/lines/(\d+)/edit", back)
        mf = models.files["piping"]
        lines = mf.data.get("lines", [])
        if not m or int(m[1]) >= len(lines):
            return self.redirect("/model/piping/lines")
        ln, tag = lines[int(m[1])], (form.get("tag") or "").strip()
        from ..piping import TAP_END_ROLES
        tap_role = (form.get("tap_role") or "").strip() or None             # 0.16.40 (issue #5)
        if tap_role and tap_role not in TAP_END_ROLES:
            app.state.flash = (_("tap_role '{role}': {list}").format(role=tap_role, list=", ".join(TAP_END_ROLES)), False)
            return self.redirect(back + self._ret_q(form.get("_ret") or "", form.get("_next") or ""))
        pfd_changed = False
        n_taps = len(ln.get("taps") or []) if isinstance(ln.get("taps") or [], list) else 0
        try:
            if not ln.get("typical") and not str(ln.get("number") or "").isdigit():
                raise ValueError(_("the line has no number yet: Load the piping model first"))
            if ln.get("typical") and tag:                      # 0.13.8: an item of the typical, by role — written in the file, the Load checks it
                if not isinstance(ln.get("taps") or [], list):
                    raise ValueError(_("'taps' of this line is not a list — correct it in the field"))
                c = next((c for c in self.app._guide(models).tap_candidates(ln) if c["tag"] == tag), None)
                if c is None:
                    raise ValueError(_("{tag} is not an item of the typical free for a tap (already on a tap, in-line or mounted)").format(tag=tag))
                name = (form.get("tap") or "").strip()
                if name:
                    tp = next((t for t in ln.get("taps") or [] if isinstance(t, dict) and t.get("name") == name), None)
                    if tp is None or str(tp.get("item") or "").strip() not in ("", "-"):
                        raise ValueError(_("tap {tap} is not an open tap of this line").format(tap=name))
                    tp["item"] = tag
                    if tap_role:
                        tp["role"] = tap_role
                    message = _("{tag} mounted on the tap {tap} of the typical line").format(tag=tag, tap=name)
                else:
                    role = tap_role or ("instrument" if c["cls"] in db.catalog.get("instrument_codes", {}) else "spare" if c["cls"] == "CAP" else None)
                    ln.setdefault("taps", []).append({k: v for k, v in (("role", role), ("item", tag)) if v})
                    message = _("a new tap on the typical line carries {tag}: one on every instance").format(tag=tag)
                if c["cls"] in set(db.catalog.get("inline_classes", [])):                      # 0.15.28 (point 19)
                    message += " — " + _("a branch: the line does not pass through it (to put it in the line: 'put in line' in the table Along the line)")
                added = self._typ_complete_for_mount(models, ln["typical"], tag)        # 0.15.15: its process connection…
                if added:
                    message += " — " + _("added: {what}").format(what=", ".join(added))
                    pfd_changed = True
            elif not tag:
                if not isinstance(ln.get("taps") or [], list):
                    raise ValueError(_("'taps' of this line is not a list — correct it in the field"))
                ln.setdefault("taps", []).append({"role": tap_role or "spare"})
                message = _("an empty tap added to the line — its name comes with the Load")
            else:
                it = db.rows("SELECT se.id, se.class_code, se.name FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE t.tag15p = ? AND se.status = 'active'", (tag,))
                if not it:
                    raise KeyError(_("'{tag}' is not the tag of a loaded item").format(tag=tag))
                req = {"item": {"tag": tag, "sid": it[0]["id"], "class": it[0]["class_code"], "name": it[0]["name"]}, "kind": "tap",
                       "number": int(ln["number"]), "tap": (form.get("tap") or "").strip() or None}
                r = cn.mount(db, models.files["pfd"].data, mf.data, req, tap_role=tap_role)
                message, pfd_changed = r["message"], bool(r.get("pfd_changed"))
                if it[0]["class_code"] in set(db.catalog.get("inline_classes", [])):          # 0.15.28 (point 19)
                    message += " — " + _("a branch: the line does not pass through it (to put it in the line: 'put in line' in the table Along the line)")
        except (ValueError, KeyError) as e:
            app.state.flash = (str(e.args[0] if e.args else e), False)
            if str(form.get("back") or "").startswith("/model/"):    # 0.15.22: from the form of the object
                return self.redirect(form["back"])
            return self.redirect(back + self._ret_q(form.get("_ret") or "", form.get("_next") or ""))
        if isinstance(ln.get("taps"), list) and len(ln["taps"]) > n_taps:       # 0.15.23: a new tap where 'after…' says (default: at the end)
            from .. import piping_order as po
            po.place(ln, "tap", len(ln["taps"]) - 1, self._pos(form))
        if pfd_changed:
            models.files["pfd"].save(user, _("components of {tag} for the tap").format(tag=tag))
        mf.save(user, _("tap on line {n}").format(n=ln.get("number")))
        code = self._run_loads(models, ("pfd", "piping") if pfd_changed else ("piping",))
        msg, good = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
        app.state.flash = (message + ("\n" + msg if msg else ""), good and code in (0, 2))
        if str(form.get("back") or "").startswith("/model/"):        # 0.15.22: Mount… from the form of the object: back there
            return self.redirect(form["back"])
        return self.redirect(back + self._ret_q(form.get("_ret") or "", form.get("_next") or ""))

    def _join(self, db, app, user, form):
        """0.15.15: POST /join — only with the line to keep chosen and the confirmation ticked; saved and loaded."""
        from datetime import datetime
        from ..ops import join as jn
        models = Models(db)
        valve, back = (form.get("valve") or "").strip(), form.get("back") or "/connections"
        page = f"/join?valve={quote(valve, safe='')}&back={quote(back, safe='')}"
        if form.get("keep") not in ("a", "b"):
            return self.redirect(page + "&error=" + quote(_("Choose the line to keep: nothing was changed.")))
        if not form.get("confirm"):
            return self.redirect(page + "&error=" + quote(_("Tick the confirmation: a line is never deleted without it. Nothing was changed.")))
        files = models.files
        pair = jn.pair_of(db, files["pfd"].data, files["piping"].data, valve)
        if pair is None:
            return self.redirect(page + "&error=" + quote(_("{valve} does not sit between two lines (any more): nothing to join.").format(valve=valve)))
        others = {k: files[k].data for k in ("pfd", "ctrl", "bal", "team") if k in files}
        r = jn.join(db, files["pfd"].data, files["piping"].data, others, pair, form["keep"],
                    when=datetime.now().isoformat(timespec="minutes"), who=user or "")
        for k in ("pfd", "bal", "ctrl", "team", "piping"):
            if k in r["changed"]:
                files[k].save(user, _("join {gone} into {kept} through {valve}").format(gone=r["gone"], kept=r["kept"], valve=valve))
        code = self._run_loads(models, [k for k in ("pfd", "bal", "ctrl", "piping") if k in r["changed"]])
        msg, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
        app.state.flash = (r["message"] + ("\n" + msg if msg else ""), ok and code in (0, 2))
        return self.redirect(f"/model/piping/lines/{r['index']}/edit")

    def _join_all(self, db, app, user, form):
        """0.15.32: POST /join-all — every valve between two lines in-line, the first line kept; only with the confirmation ticked."""
        from datetime import datetime
        from ..ops import join as jn
        models = Models(db)
        if not form.get("confirm"):
            app.state.flash = (_("Tick the confirmation: a line is never deleted without it. Nothing was changed."), False)
            return self.redirect("/connections")
        files = models.files
        others = {k: files[k].data for k in ("pfd", "ctrl", "bal", "team") if k in files}
        r = jn.join_all(db, files["pfd"].data, files["piping"].data, others, when=datetime.now().isoformat(timespec="minutes"), who=user or "")
        if not r["joined"]:
            app.state.flash = (_("No valve to join: nothing was changed."), True)
            return self.redirect("/connections")
        for k in ("pfd", "bal", "ctrl", "team", "piping"):
            if k in r["changed"]:
                files[k].save(user, _("{n} valve(s) put in-line: their two lines joined").format(n=len(r["joined"])))
        code = self._run_loads(models, [k for k in ("pfd", "bal", "ctrl", "piping") if k in r["changed"]])
        text = _("{n} valve(s) put in-line, their two lines joined:").format(n=len(r["joined"])) + "\n" + "\n".join(x["message"] for x in r["joined"])
        if r["kept_apart"]:
            text += "\n" + _("kept between two lines: {list}").format(list=", ".join(f"{v} ({why})" for v, why in r["kept_apart"]))
        msg, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
        app.state.flash = (text + ("\n" + msg if msg else ""), ok and code in (0, 2))
        return self.redirect("/connections")

    def _symbol_preview(self, db, form, nozzles: bool = False):
        """0.15.16: POST /symbol-preview — the fields of the form of an item (not saved) and _action, the address of the form; answers
        the mxGraphModel XML of the object alone, drawn by the browser. Reads the model files, writes nothing."""
        from ..ops.guided import ConnectGuide
        from ..pid.preview import object_model
        models = Models(db)
        action = re.sub(r"^/p/[^/]+", "", form.get("_action") or "")
        m = re.fullmatch(r"/model/pfd/(equipment|typicals)/(\d+)/(sub|tsub)/(?:(\d+)/edit|new)", action)
        if not m:
            return self.send_text(_("not the form of an item"), 400)
        mf = models.files["pfd"]
        parents = mf.data.get(m[1], []) or []
        parent = parents[int(m[2])] if int(m[2]) < len(parents) else {}
        lst = parent.get("sub", []) or []
        old = lst[int(m[4])] if m[4] is not None and int(m[4]) < len(lst) else {}
        if old.get("class") and db.class_known(str(old["class"])):
            form = dict(form, **{"class": old["class"]})
        rec, _errors = mf.from_form(mf.spec["sections"][m[3]]["fields"], form, old)
        cls = str(rec.get("class") or "")
        attrs = rec.get("attrs") if isinstance(rec.get("attrs"), dict) else {}
        pick = form.get(f"symbol_variant__{cls}")
        if pick is not None:                                  # the box Symbol, as at the save
            attrs = dict(attrs)
            if pick and pick in dict(previews.choices(cls)):
                attrs["symbol"] = pick
            else:
                attrs.pop("symbol", None)
        comps = rec.get("components") if isinstance(rec.get("components"), list) else []
        ref = str(rec.get("same_as") or "").strip()
        if ref and m[3] == "tsub":                            # a copy: the nozzles of its master
            comps = ConnectGuide.typ_components(parent, rec)
        elif ref:
            master = next((x for e in mf.data.get("equipment", []) or [] for x in e.get("sub", []) or [] if str(x.get("tag") or "") == ref), None)
            comps = (master or {}).get("components") or comps
        if nozzles:                                           # 0.15.24: the list under the preview
            return self.send_text(tables.nozzle_list(db.ccat or {}, cls, tables.variant_text(attrs), comps), 200, "text/html; charset=utf-8")
        label = str(rec.get("tag") or "") if m[3] == "sub" else (f"{parent.get('code')}.{rec.get('role')}" if rec.get("role") else str(parent.get("code") or ""))
        xml = object_model(cls, attrs, comps, str(rec.get("name") or ""), label, db.catalog.get("instrument_codes", {}))
        return self.send_text(xml, 200, "application/xml; charset=utf-8")

    def send_text(self, text: str, code: int = 200, ctype: str = "text/plain; charset=utf-8"):
        data = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _typ_complete_for_mount(self, models: Models, code: str, ref: str) -> list[str]:
        """0.15.15: the item of a typical ('CODE.role') put on a tap gets the components its class requires and does not have yet."""
        from ..ops import connections as cn
        typ = next((t for t in models.files["pfd"].data.get("typicals", []) or [] if t.get("code") == code), None)
        role = ref.split(".", 1)[1] if ref.startswith(code + ".") else ref
        rec = next((s for s in (typ or {}).get("sub", []) or [] if s.get("role") == role), None)
        return cn.complete_for_mount(models.db, rec, str((rec or {}).get("class") or "")) if rec else []

    def _fix_page(self, db, app, user):
        """0.15.47 (point 50): the page of a correction — what it answers, the choices, the exact changes, Apply."""
        from ..ops import run as ops_run
        from . import fixes_page as fxp
        fid = parse_qs(urlparse(self.path).query).get("id", [""])[0]
        f = next((x for x in fxp.find(db, Models(db).files) if x["id"] == fid), None)
        if f is None:
            body = f"<p>{E(_('This correction is no longer needed (or the file changed): look at the tab Status.'))}</p><p><a class='btn sec' href='/status'>{E(_('Status'))}</a></p>"
            return self.send_html(app.page(_("Correction"), body, db))
        if f.get("link"):
            return self.redirect(f["link"])
        p = {"id": f["id"]}
        if f["kind"] == "roles":
            p["rows"] = {r["row"]: r["proposed"] for r in f["rows"] if r["proposed"]}
        pv = ops_run(app.root, "fix", p, actor=user or None, preview=True) if (f["kind"] != "roles" or p["rows"]) else {"ok": True, "changes": []}
        return self.send_html(app.page(_("Correction"), fxp.page(f, pv), db))

    def _manoeuvre_page(self, db, app, user):
        """0.15.49 (point 49b): the preview of a manoeuvre (the operation with preview), then Apply."""
        from ..ops import run as ops_run
        from . import manoeuvres_page as mp
        q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        back = q.get("back") if str(q.get("back") or "").startswith("/") else "/"
        name, p = mp.params(q)
        if name is None:                                  # a link without its manoeuvre: a page, not a redirect (test_crawl_every_page)
            body = f"<p>{E(_('Choose a manoeuvre in the form of a line (box Manoeuvres) or of an item.'))}</p><p><a class='btn sec' href='{E(back)}'>{E(_('back'))}</a></p>"
            return self.send_html(app.page(_("Manoeuvre"), body, db))
        if name == "mount_move" and not p.get("on"):
            return self.send_html(app.page(_("Manoeuvre"), mp.ask_page(name, p, back), db))
        if name == "replace_item" and not p.get("class"):                      # 0.15.50 (point 49c)
            codes = dict(db.catalog.get("codes", {})) | dict(db.catalog.get("instrument_codes", {}))
            return self.send_html(app.page(_("Manoeuvre"), mp.ask_class_page(p, back, sorted(codes.items())), db))
        pv = ops_run(app.root, name, p, actor=user or None, preview=True)
        return self.send_html(app.page(_("Manoeuvre"), mp.page(name, p, pv, back), db))

    def _manoeuvre_apply(self, db, app, user, form):
        """0.15.49: Apply of a manoeuvre — the operation, saved and loaded; back to the page it came from, with what was done."""
        from ..ops import run as ops_run
        from . import manoeuvres_page as mp
        back = form.get("back") if str(form.get("back") or "").startswith("/") else "/"
        name, p = mp.params(form)
        if name is None:
            return self.redirect(back)
        res = ops_run(app.root, name, p, actor=user or None)
        if not res.get("ok"):
            app.state.flash = (res["error"]["message"], False)
        else:
            bad = [ld for ld in res.get("loads", []) if ld["code"] != 0]
            app.state.flash = ("\n".join(res.get("changes", [])) + "\n" + _("Generate the P&ID to see it in the drawing."), not bad)
        return self.redirect(back)

    def _fix_apply(self, db, app, user, form):
        """0.15.47: Apply — the operation fix with the choices of the page; the files saved and loaded; the result."""
        from ..ops import run as ops_run
        from . import fixes_page as fxp
        f = next((x for x in fxp.find(db, Models(db).files) if x["id"] == form.get("id")), None)
        if f is None:
            app.state.flash = (_("This correction is no longer needed (or the file changed): look at the tab Status."), False)
            return self.redirect("/status")
        multi = parse_qs(getattr(self, "last_raw", "") or "", keep_blank_values=True)
        res = ops_run(app.root, "fix", fxp.params(form, f, multi), actor=user or None)
        return self.send_html(app.page(_("Correction"), fxp.result(res), db))

    def _clean_orphans(self, db, app, user, form):
        """0.15.19: Clean orphans confirmed — taken out into the trash, the files saved and loaded."""
        if form.get("confirm") != "1":
            return self.redirect("/orphans")
        models = Models(db)
        orph = app._orphans_of(models, db)
        found = orph.apply()
        if not found:
            app.state.flash = (_("Nothing to clean: the model files name nothing that is gone."), True)
            return self.redirect("/status")
        f = models.files
        what = _("orphans cleaned ({n})").format(n=len(found))
        Trash(f["pfd"].data, f["piping"].data, f["ctrl"].data, f["bal"].data).put(what, "orphans", {}, {}, orph.undo, time.strftime("%Y-%m-%d %H:%M"), user)
        keys = ["pfd"] + [k for k in ("bal", "ctrl", "piping") if k in orph.changed]
        for k in keys:
            f[k].save(user, what)
        code = self._run_loads(models, keys)
        msg, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
        head = _("{n} orphan reference(s) taken out into the trash: {list}").format(n=len(found), list="; ".join(x.where for x in found[:6]) + (" …" if len(found) > 6 else ""))
        app.state.flash = (head + ("\n" + msg if msg else ""), ok and code in (0, 2, None))
        return self.redirect("/status")

    def _open_dead_ends(self, db, app, user):
        """0.13.11: the ends of the lines that name a deleted object become 'open' (a project where objects were deleted with an
        older program); saved and loaded."""
        from ..piping import OPEN_END
        models = Models(db)
        mf = models.files["piping"]
        dead = self.app._guide(models).dead_ends()
        if dead:
            for d in dead:
                mf.data["lines"][d["index"]][d["side"]] = OPEN_END
            mf.save(user, _("{n} end(s) of deleted objects opened").format(n=len(dead)))
            code = self._run_load(models, "piping")
            msg, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
            app.state.flash = (_("{n} end(s) opened: {refs}").format(n=len(dead), refs=", ".join(d["ref"] for d in dead[:8])) + ("\n" + msg if msg else ""), ok and code == 0)
        return self.redirect("/connections")

    def _guided_attach(self, db, app, user, form):
        """0.13.11: a line with an open end is attached to the nozzle of the guided page; saved, loaded, its form opens."""
        models = Models(db)
        g = self.app._guide(models)
        ref, back = (form.get("guide") or "").strip(), form.get("back") or "/connections"
        page = f"/connect?from={quote(ref)}&back={quote(back)}"
        try:
            st = g.start(ref)
            pick = next(o for o in g.open_lines(st) if str(o["index"]) == (form.get("line") or "") and o["side"] == form.get("side"))
        except (KeyError, ValueError, StopIteration):
            return self.redirect(page + "&error=" + quote(_("That line cannot be attached to {ref}: its end is no longer open, or the nozzle is taken.").format(ref=ref)))
        mf = models.files["piping"]
        mf.data["lines"][pick["index"]][pick["side"]] = st["ref"]
        mf.save(user, _("{line} attached to {ref}").format(line=pick["label"], ref=st["ref"]))
        return self._after_line(models, {"index": pick["index"], "message": _("{line}: its open end is now {ref}").format(line=pick["label"], ref=st["ref"])}, True, back)

    @staticmethod
    def _pos(form):
        """0.15.23: the menu after… of the pickers: '' = at the end, -1 = at the start, k = after element k."""
        v = str(form.get("pos") or "").strip()
        return int(v) if re.fullmatch(r"-?\d+", v) else None

    def _line_order(self, db, app, user, form):
        """0.15.23: ↑ ↓ of the table Along the line — piping_order.move, saved and loaded, back to the line."""
        from .. import piping_order as po
        models = Models(db)
        back = form.get("line") or ""
        m = re.fullmatch(r"/model/piping/lines/(\d+)/edit", back)
        mf = models.files["piping"]
        lines = mf.data.get("lines", [])
        if not m or int(m[1]) >= len(lines):
            return self.redirect("/model/piping/lines")
        ln = lines[int(m[1])]
        dest = back + self._ret_q(form.get("_ret") or "", form.get("_next") or "") + "#along"
        try:
            k = int(form.get("k") or "")
            step = 0 if form.get("step") == "swap" else int(form.get("step") or "")
        except ValueError:
            return self.redirect(dest)
        seq = po.sequence(ln)
        if 0 <= k < len(seq) and seq[k]["kind"] == "inline":     # 0.15.48 (point 49a): an in-line object moves through the operation
            return self._inline_move(app, user, seq, k, step, int(m[1]), dest)
        if step == 0 or not po.move(ln, k, step):
            app.state.flash = (_("That element cannot move further: it is already the first or the last along the line."), False)
            return self.redirect(dest)
        lab = po.labels({"inline": [seq[k]["ref"]]} if seq[k]["kind"] == "inline" else {"taps": [seq[k]["ref"]]})[0]
        mf.save(user, _("{what} moved along the line").format(what=lab))
        code = self._run_load(models, "piping")
        msg, good = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
        app.state.flash = (_("{what}: one place {way} along the line").format(what=lab, way=_("up") if step < 0 else _("down")) + ("\n" + msg if msg else ""), good and code in (0, 2))
        return self.redirect(dest)

    def _inline_move(self, app, user, seq, k, step, index, dest):
        """0.15.48: ↑ ↓ ⇄ of an in-line object — the operation inline_move (the same an AI calls): before / after the element next
        to it, or swapped with the next in-line object; the next Generate adjusts the drawing without a zig-zag."""
        from .. import piping_order as po
        from ..ops import run as ops_run
        from ..ops.manoeuvres import _key
        me = _key(seq[k])
        if step == 0:
            nxt = next((e for e in seq[k + 1:] if e["kind"] == "inline"), None)
            if nxt is None:
                app.state.flash = (_("There is no in-line object after it to exchange places with."), False)
                return self.redirect(dest)
            params = {"tag": me, "swap_with": _key(nxt)}
        else:
            j = k + step
            if not 0 <= j < len(seq):
                app.state.flash = (_("That element cannot move further: it is already the first or the last along the line."), False)
                return self.redirect(dest)
            other = _key(seq[j]) if seq[j]["kind"] == "inline" else "tap:" + str((seq[j]["ref"] or {}).get("name") or "")
            params = {"tag": me, ("before" if step < 0 else "after"): other}
        params["line_index"] = index
        res = ops_run(app.root, "inline_move", params, actor=user or None)
        lab = po.labels({"inline": [seq[k]["ref"]]})[0]
        if not res.get("ok"):
            app.state.flash = (res["error"]["message"], False)
            return self.redirect(dest)
        way = _("exchanged with the next one") if step == 0 else (_("one place up") if step < 0 else _("one place down"))
        bad = [ld for ld in res.get("loads", []) if ld["code"] != 0]
        app.state.flash = (_("{what}: {way} along the line").format(what=lab, way=way) + " — " + (res.get("data") or {}).get("drawing", ""), not bad)
        return self.redirect(dest)

    def _header_space(self, db, app, user, form):
        """0.17.2 (issue #41): the button of the form of a line that is part of a header — the operation header_space, back to the line."""
        from ..ops import run as ops_run
        back = form.get("back") or ""
        if not re.fullmatch(r"/model/piping/lines/\d+/edit", back):
            back = "/model/piping/lines"
        res = ops_run(app.root, "header_space", {"line": form.get("line") or "", "closed_in_drawio": True}, actor=user or None)
        if not res.get("ok"):
            app.state.flash = (res["error"]["message"], False)
        else:
            app.state.flash = ("; ".join(res.get("changes") or []) + ("" if not res.get("warnings") else " — " + "; ".join(res["warnings"])),
                               not (res.get("data") or {}).get("no_room"))
        return self.redirect(back)

    def _line_element(self, db, app, user, form):
        """0.15.28 (points 19 and 20): an element of Along the line — 'unline' (an in-line object out of the line), 'deltap' (a tap
        removed, with what it carries) after the confirmation page; 'inline' (the valve of a tap put in the line at the same place)
        at once. Saved and loaded, back to the line."""
        from .. import piping_order as po
        models = Models(db)
        back = form.get("line") or ""
        m = re.fullmatch(r"/model/piping/lines/(\d+)/edit", back)
        mf = models.files["piping"]
        lines = mf.data.get("lines", [])
        if not m or int(m[1]) >= len(lines):
            return self.redirect("/model/piping/lines")
        ln, op = lines[int(m[1])], form.get("op") or ""
        dest = back + self._ret_q(form.get("_ret") or "", form.get("_next") or "") + "#along"
        try:
            k = int(form.get("k") or "")
        except ValueError:
            return self.redirect(dest)
        seq = po.sequence(ln)
        if not (0 <= k < len(seq)) or op not in ("unline", "deltap", "inline"):
            app.state.flash = (_("Nothing to do: the line or the element is not there any more."), False)
            return self.redirect(dest)
        if op in ("unline", "deltap") and form.get("confirm") != "1":
            return self.redirect(f"/line/element?line={quote(back, safe='')}&k={k}&op={op}")
        lab = po.labels(ln)[k]
        e = seq[k]
        if op == "unline":
            if e["kind"] != "inline":
                return self.redirect(dest)
            po.remove(ln, k)
            message = _("{what} taken out of the line: it stays in the model, free").format(what=lab)
        elif op == "deltap":
            if e["kind"] != "tap":
                return self.redirect(dest)
            po.remove(ln, k)
            message = _("{what} removed from the line").format(what=lab)
        else:
            item = str((e["ref"] or {}).get("item") or "").strip() if e["kind"] == "tap" and isinstance(e["ref"], dict) else ""
            code = ln.get("typical")
            if code:
                role = item.split(".", 1)[1] if item.startswith(code + ".") else item
                typ = next((t for t in models.files["pfd"].data.get("typicals", []) or [] if t.get("code") == code), {})
                cls = next((x.get("class") for x in typ.get("sub", []) or [] if x.get("role") == role), None)
            else:
                cls = db.scalar("SELECT se.class_code FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE t.tag15p = ?", (item,))
            if not item or cls not in set(db.catalog.get("inline_classes", [])):
                app.state.flash = (_("{what}: only a valve or an in-line object goes in the line (an instrument or a cap stays on its tap)").format(what=lab), False)
                return self.redirect(dest)
            po.to_inline(ln, k)
            message = _("{item} is now in the line, at the place of its tap: the line passes through it").format(item=item)
        mf.save(user, message)
        code_ = self._run_load(models, "piping")
        msg, good = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
        app.state.flash = (message + ("\n" + msg if msg else ""), good and code_ in (0, 2))
        return self.redirect(dest)

    def _guided_inline(self, db, app, user, form):
        """0.13.5: an in-line object on no line yet, added at the end of 'inline' of this line; saved and loaded."""
        models = Models(db)
        back = form.get("line") or ""
        m = re.fullmatch(r"/model/piping/lines/(\d+)/edit", back)
        mf = models.files["piping"]
        lines = mf.data.get("lines", [])
        if not m or int(m[1]) >= len(lines):
            return self.redirect("/model/piping/lines")
        ln, tag = lines[int(m[1])], (form.get("tag") or "").strip()
        ok = any(c["tag"] == tag for c in self.app._guide(models).inline_candidates(ln))
        if not ok:
            app.state.flash = (_("{tag} is not an in-line object free for this line (already on a line, mounted, or not loaded)").format(tag=tag), False)
            return self.redirect(back + self._ret_q(form.get("_ret") or "", form.get("_next") or ""))
        ln.setdefault("inline", []).append(tag)
        from .. import piping_order as po
        pos = self._pos(form)
        po.place(ln, "inline", len(ln["inline"]) - 1, pos)        # 0.15.23: where 'after…' says (default: at the end)
        mf.save(user, _("{tag} in-line on the line").format(tag=tag))
        code = self._run_load(models, "piping")
        msg, good = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
        where = _("at the end of the line") if pos is None else _("at the start of the line") if pos < 0 else _("after element {n} of the line").format(n=pos + 1)
        app.state.flash = (_("{tag} added in-line, {where}").format(tag=tag, where=where) + ("\n" + msg if msg else ""), good and code in (0, 2))
        return self.redirect(back + self._ret_q(form.get("_ret") or "", form.get("_next") or ""))

    def _duplicate_same_as(self, db, app, user, pi: int, si: int):
        """0.11.8: a new tagged item that is the same as this one (or as its master): no data of its own, control rows
        linked. The copy gets its tag at the PFD Load, run at once."""
        models = Models(db)
        pfd = models.files["pfd"]
        eqs = pfd.section("equipment")
        eq = eqs[pi]
        if eq.get("typical"):
            return self.send_html(_("This equipment is an instance of a typical: duplicate the object in the typical."), 400)
        subs = eq.setdefault("sub", [])
        orig = subs[si]
        master = str(orig.get("same_as") or "").strip() or App.rec_tag(db, eq, orig)
        if not master:
            app.state.flash = (_("Load the PFD model first: the item has no tag yet, so nothing can be the same as it."), False)
            return self.redirect(f"/model/pfd/equipment/{pi}/sub")
        new = dup.copy_item(orig)
        dup.strip_master_data(new)
        new.pop("drives", None)
        new["same_as"] = master
        new["same_as_ctrl"] = "linked"
        subs.insert(si + 1, new)
        pfd.save(user, _("same as copy of {name}").format(name=orig.get("name", "")))
        target = f"/model/pfd/equipment/{pi}/sub/{si + 1}/edit"
        code = self._run_load(models, "pfd")
        note = _("New item, the same as {master}: its data come from the master at every load, its control rows follow the master's (linked). "
                 "Correct the name; clear same_as_ctrl to give it rows of its own.").format(master=master)
        msg, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
        app.state.flash = (note + ("\n" + msg if msg else ""), ok and code in (0, 2))
        return self.redirect(target)

    def _save(self, db, fk, sec, parent, index, form, action, parent_sec=None):
        app = self.app
        models = Models(db)
        mf = models.files[fk]
        spec = mf.spec["sections"][sec]
        if bool(spec.get("parent")) != (parent is not None) or (parent is not None and spec.get("parent") != parent_sec):
            return self.send_html(_("section/parent mismatch"), 400)
        lst = mf.children(parent_sec, parent) if parent is not None else mf.section(sec)
        old = lst[index] if index is not None else {}
        if fk == "pfd" and sec in ("sub", "tsub") and old.get("class") and db.class_known(str(old["class"])):
            form = dict(form, **{"class": old["class"]})        # 0.10.13: the class of a saved item cannot be changed
        role_note = ""
        if fk == "pfd" and sec == "tsub":                         # 0.15.10: the role written as it must be (empty: from the name)
            from ..db import norm_role
            typed = (form.get("role") or "").strip()
            role = norm_role(typed, form.get("name"))
            if role != typed:
                form = dict(form, role=role)
                role_note = _("role written as '{role}'").format(role=role)
        form = dict(form, _who=self.user() or "")                 # point 71: who changed a safety value (log of its mark)
        rec, errors = mf.from_form(spec["fields"], form, old)
        if fk == "pfd" and sec == "tsub" and rec.get("class") in ("CALC", "LOOP"):     # 0.15.78 (point 65, decision 3): a sensor of the plant
            code_t = mf.section(parent_sec)[parent].get("code") if parent is not None else None      # is read through a port of the typical
            old_src = {str(i.get("source") or "").strip() for i in old.get("inputs") or [] if isinstance(i, dict)} | {str(old.get("pv") or "").strip()}
            new_src = [str(i.get("source") or "").strip() for i in rec.get("inputs") or [] if isinstance(i, dict)] + [str(rec.get("pv") or "").strip()]
            for v_ in new_src:
                if v_ and v_ not in old_src and db.scalar(
                        "SELECT 1 FROM v_tag t JOIN sub_equipment se ON se.id = t.sub_equipment_id JOIN equipment e ON e.id = se.equipment_id "
                        "WHERE t.tag15p = ? AND (e.typical_code IS NULL OR e.typical_code <> ?)", (v_.split(":")[0], code_t or "")):
                    errors.append(_("{source} is an object outside the typical: a signal from outside comes in through a signal port of the typical — "
                                    "add the port (kind signal, direction in), write port:CODE here, and give the port its source (Connect all instances…)").format(source=v_))
        if fk == "pfd" and sec in ("sub", "tsub") and isinstance(rec.get("components"), list):
            role_note = "\n".join(x for x in [role_note] + self._component_roles(db, rec) if x)      # 0.15.12
            kept = {c.get("name"): c.get("role") for c in old.get("components") or [] if isinstance(c, dict)}
            for e_, (name_, role_) in self._role_errors(db, rec, pairs=True):   # 0.15.41: a role must be one of the class
                if kept.get(name_) == role_:                      # written before: said (Check: an error), the Save goes on
                    role_note = "\n".join(x for x in (role_note, e_) if x)
                else:                                             # typed now: chosen from the list, or the Save is refused
                    errors.append(e_)
        side_ = str(rec.get("mounted_side") or "").strip()
        if fk == "pfd" and sec in ("sub", "tsub") and side_ and str(rec.get("mounted_on") or "").strip():     # 0.15.59 (point 56)
            code_ = mf.section(parent_sec)[parent].get("code") if sec == "tsub" and parent is not None else None
            ends_ = self.app._line_use(models, rec, f"{code_}.{rec.get('role')}" if code_ else rec.get("tag"), code_)["ends"]
            names_ = {str(c.get("role")): str(c.get("name")) for c in rec.get("components") or [] if isinstance(c, dict) and c.get("role")}
            if names_.get(side_, side_) in ends_:
                errors.append(_("mounted_side {side} is the end of {line}: the side on the host must be a free nozzle").format(
                    side=side_, line=ends_[names_.get(side_, side_)][1]))
        pick = form.get(f"symbol_variant__{rec.get('class')}") if fk == "pfd" and sec in ("sub", "tsub") else None
        if pick is not None:                                      # 0.13.23: the box 'Symbol'
            attrs = rec.get("attrs") if isinstance(rec.get("attrs"), dict) else {}
            if pick and pick in dict(previews.choices(str(rec.get("class") or ""))):
                attrs["symbol"] = pick
            else:
                attrs.pop("symbol", None)
            if attrs or "attrs" in rec:
                rec["attrs"] = attrs
        if fk == "pfd" and sec in ("sub", "tsub") and index is None:      # 0.15.58 (point 55): a new XV is born FC (0.15.62: FL with a motor)
            from ..db import attr_defaults, with_attr_defaults
            shown = {str(v).strip() for k, v in form.items() if re.fullmatch(r"a\.\d+\.key", str(k))}
            given = with_attr_defaults(rec, keep=shown, plain=attr_defaults(str(rec.get("class") or "").upper()))
            if given:
                role_note = "\n".join(x for x in [role_note, _("default of the class: {attrs}").format(
                    attrs=", ".join(f"{k} = {rec['attrs'][k]}" for k in given))] if x)
        if fk == "piping" and sec == "lines":                 # 0.11: values per case — a typed value becomes manual, a cleared one goes back to the suggestion
            errors += self._line_values_from_form(rec, old, form)
            from ..piping import PROPOSED_FIELDS              # 0.17.1: a field the person changes, or all with the box, is no longer proposed

            def same_(a, b):
                try:
                    return float(a) == float(b)
                except (TypeError, ValueError):
                    return str(a).strip() == str(b).strip()
            keep = [k for k in (rec.get("proposed") if isinstance(rec.get("proposed"), list) else [])
                    if k in PROPOSED_FIELDS and rec.get(k) not in (None, "") and same_(rec.get(k), old.get(k))]
            if form.get("lf_confirm") in ("on", "1", True):
                keep = []
            if keep:
                rec["proposed"] = keep
            else:
                rec.pop("proposed", None)
        if fk == "piping" and sec == "lines" and rec.get("typical"):     # 0.15.57 (point 54): the ends of a line of the typical
            from ..piping import typical_end_fix
            for end in ("from", "to"):
                fix, err = typical_end_fix(db, str(rec["typical"]), rec.get(end))
                if fix:
                    errors.append(_("{end}: '{ref}' is written as in the plant — in a line of the typical it is {fix} (put in the field: check it and Save again)")
                                  .format(end=end, ref=rec.get(end), fix=fix))
                    rec[end] = fix
                elif err:
                    errors.append(_("{end}: {error}").format(end=end, error=err))
        if fk == "pfd" and sec == "equipment" and rec.get("typical") and rec.get("sub"):
            errors.append(_("an instance of a typical has no tagged items of its own: remove the {n} items of this equipment "
                            "first (or move them into the typical), then set 'typical'").format(n=len(rec["sub"])))
        if fk == "pfd" and sec == "equipment" and rec.get("typical") and rec.get("n") is None:
            errors.append(_("n (instance number) is required with a typical"))
        # key uniqueness inside the list
        key = spec.get("key", [])
        if fk == "pfd" and sec == "equipment" and not errors:    # 0.10.15: the database refuses two active equipment with one name in a unit
            for i, other in enumerate(lst):
                if i != index and other.get("name") == rec.get("name") and App._unit_full(models, other.get("unit")) == App._unit_full(models, rec.get("unit")):
                    errors.append(_("an equipment named '{name}' already exists in unit {unit}").format(name=rec.get("name"), unit=rec.get("unit")))
        # 0.10.15: a record whose key is still empty (a new equipment: the id comes from the Load) is not compared —
        # several new equipment can wait for the same Load
        if key and not errors and any(rec.get(k) not in (None, "") for k in key):
            for i, other in enumerate(lst):
                if i != index and all(str(other.get(k)) == str(rec.get(k)) for k in key):
                    errors.append(_("duplicate {key}: {value}").format(key="/".join(key), value="/".join(str(rec.get(k)) for k in key)))
        port_ren = rec.pop("_renamed_ports", None) or {}          # 0.15.38: codes changed in the table of the ports
        if fk == "pfd" and sec == "typicals":
            codes = {p_.get("code") for p_ in rec.get("ports") or []}
            if index is None:
                port_ren = {}
            for o_, n_ in port_ren.items():
                if o_ in codes:
                    errors.append(_("ports: {old} is renamed {new} and a port {old} is added in the same Save — save the rename first, then add the new port").format(old=o_, new=n_))
        if fk == "pfd" and sec == "tsub" and not errors:         # 0.15.10: same as in a typical
            errors += self._typ_same_as_prepare(mf.section(parent_sec)[parent], rec)
        plan = None
        if fk == "pfd" and sec == "sub" and not errors:         # 0.11.5: same as
            errs, plan = self._same_as_prepare(models, mf.section("equipment")[parent], old, rec)
            errors += errs
        back = f"/model/{fk}/{parent_sec}/{parent}/{sec}" if parent is not None else f"/model/{fk}/{sec}"
        ret = (form.get("_ret") or "") if parent is None and self._ret_q(form.get("_ret") or "") else ""    # 0.15.10
        line_ret = (form.get("_ret") or "") if parent is not None else ""                                     # 0.15.28: from Along the line
        line_ret = line_ret if re.fullmatch(r"/model/piping/lines/\d+/edit", line_ret) else ""
        nxt = (form.get("_next") or "") if parent is None and self._ret_q("", form.get("_next") or "") else ""    # 0.15.11
        if errors:
            return self.send_html(app.page((_("Edit {section}") if index is not None else _("New {section}")).format(section=sec),
                                           app.form(models, fk, sec, rec, action, errors, back, ret=ret or line_ret, nxt=nxt), db))
        follow = set()                                            # 0.13.18: a nozzle taken off (or renamed): what names it follows
        if fk == "pfd" and sec in ("sub", "tsub") and index is not None:
            res0 = self._variant_roles(db, models, parent_sec, parent, old, rec, form, action)
            if not isinstance(res0, set):
                return res0                                       # 0.13.24: another symbol, other parts: which nozzle becomes what
            res = self._components_changed(db, models, parent_sec, parent, old, rec, form, action, back)
            if not isinstance(res, set):
                return res                                        # the page that says what happens, before anything is saved
            follow = res | res0
        if fk == "pfd" and sec == "typicals" and index is not None:
            res = self._ports_changed(db, models, index, old, rec, port_ren, form, action)
            if not isinstance(res, set):
                return res                                        # 0.15.38: what names a port taken away, before anything is saved
            follow = res
        if index is None:
            lst.append(rec)
        else:
            lst[index] = rec
        mf.save(self.user(), (_("new {section} {key}") if index is None else _("edit {section} {key}")).format(section=sec, key=models.key_of(fk, sec, rec)))
        if role_note:
            app.state.flash = role_note
        for key_ in ("ctrl", "piping"):
            if key_ in follow:
                models.files[key_].save(self.user(), _("components of {key} changed").format(key=models.key_of(fk, sec, rec)))
        idx = len(lst) - 1 if index is None else index
        edit = (f"/model/{fk}/{parent_sec}/{parent}/{sec}/{idx}/edit" if parent is not None else f"/model/{fk}/{sec}/{idx}/edit")
        and_load = bool(form.get("_load"))
        if plan:
            return self._same_as_ctrl(db, models, parent, idx, plan, edit if and_load else back, and_load)
        if follow:                                                # the other models changed with it: the database follows at once
            note, msgs, good = app.state.flash, [], True
            for key_ in ("pfd", "ctrl", "piping"):
                if key_ == "pfd" or key_ in follow:
                    code = self._run_load(models, key_)
                    text, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
                    msgs.append(text)
                    good = good and ok and code == 0
            head = note[0] if isinstance(note, tuple) else (note or "")
            app.state.flash = ("\n".join([head] + [m_ for m_ in msgs if m_]), good)
            return self.redirect(edit)
        if and_load:                                              # 0.11.6: Save and Load — stay on the record, see its tag / id
            self._run_load(models, fk)
            return self.redirect(edit + self._ret_q(ret, nxt))
        if ret or nxt:                                            # 0.15.10: opened from Connect — stay on the form, the buttons go on
            if not app.state.flash:
                app.state.flash = _("Saved.")
            return self.redirect(edit + self._ret_q(ret, nxt))
        if line_ret:                                              # 0.15.28: opened from Along the line — back to the line
            if not app.state.flash:
                app.state.flash = _("Saved.")
            return self.redirect(line_ret + "#along")
        self.redirect(back)

    @staticmethod
    def _component_roles(db, rec: dict) -> list:
        """0.15.12: the roles of the components written as they must be (lowercase, no spaces or signs); a nozzle whose role is not
        in the library of the class is said — the symbol has no place for it, it is drawn on the side."""
        from ..db import norm_role
        notes = []
        for c in rec["components"]:
            old = str(c.get("role") or "").strip() if isinstance(c, dict) else ""
            if not old:
                continue
            new = norm_role(old)
            if new != c["role"]:
                c["role"] = new
                notes.append(_("{name}: role written as '{role}'").format(name=c.get("name"), role=new))
        return notes                                              # 0.15.41: a role the class does not have is an error (_role_errors)

    @staticmethod
    def _role_errors(db, rec: dict, pairs: bool = False) -> list:
        """0.15.41 (point 35 of the list): a component whose role is not a role
        of the class in the catalog (any of its variants) is refused, with the role it probably means. A class without a list in the
        catalog takes any role."""
        from ..db import role_problem
        out = []
        for c in rec.get("components") or []:
            if isinstance(c, dict) and c.get("role"):
                problem = role_problem(db.ccat or {}, str(rec.get("class") or ""), str(c["role"]))
                if problem:
                    text = _("{name}: {problem}").format(name=c.get("name"), problem=problem)
                    out.append((text, (c.get("name"), c["role"])) if pairs else text)
        return out

    def _add_agitator(self, db, app, psec: str, pi: int, sec: str, j: int, form):
        """0.13.25: a vessel is passive and a motor drives a machine — so an agitated vessel is three objects: the vessel, the
        agitator (AG) mounted on its nozzle 'agitator', the motor (MO) that drives the agitator. 0.13.26: what is already there
        (a free nozzle, an agitator mounted on nothing, a motor that drives nothing) is used when chosen; the rest is created."""
        models = Models(db)
        mf = models.files["pfd"]
        lst = mf.children(psec, pi)
        tank = lst[j]
        edit = f"/model/pfd/{psec}/{pi}/{sec}/{j}/edit"
        typical = sec == "tsub"
        noz_c, ag_c, mo_c = agitator_candidates(lst, tank)
        comps = tank.setdefault("components", [])
        done = []
        hosts = {str(h) for h in (tank.get("role"), tank.get("tag"), tank.get("name")) if h}
        there = next((s for s in lst if s.get("class") == "AG" and str(s.get("mounted_on") or "").rsplit(":", 1)[0] in hosts), None)
        if there is not None:
            app.state.flash = (_("{name} already has an agitator: {ag} on {ref}").format(name=tank.get("name", ""), ag=there.get("name", ""), ref=there["mounted_on"]), False)
            return self.redirect(edit)
        noz = next((c for c in comps if c.get("name") == form.get("nozzle") and form.get("nozzle") in dict(noz_c[0])), None)
        if noz is None:
            names, n = {c.get("name") for c in comps}, 1
            while f"N{n}" in names:
                n += 1
            noz = {"name": f"N{n}", "kind": "nozzle", "role": "agitator", "description": "Agitator nozzle"}
            comps.append(noz)
            done.append(_("nozzle {name} added").format(name=noz["name"]))
        elif not noz.get("role"):
            noz["role"] = "agitator"
        host = tank.get("role") if typical else (tank.get("tag") or tank.get("name"))
        ref = f"{host}:{noz['name']}"
        base = str(tank.get("name") or "vessel")
        used = {s.get("name") for s in lst}

        def chosen(field, cands):
            v = form.get(field) or ""
            return lst[int(v)] if v.isdigit() and int(v) in dict(cands[0]) else None

        def new(cls, name, suffix):
            rec, k = {"class": cls, "name": name}, 2
            while rec["name"] in used:
                rec["name"] = f"{name} {k}"
                k += 1
            used.add(rec["name"])
            if typical:
                rec["role"] = f"{tank.get('role') or 'vessel'}_{suffix}"
            rec["behaviour"] = db.default_behaviour(cls)
            rec["components"] = db.standard_components(cls, [], ("R",))
            lst.append(rec)
            done.append(_("{cls} {name} added").format(cls=cls, name=rec["name"]))
            return rec
        ag = chosen("agitator", ag_c) or new("AG", f"{base} agitator", "agitator")
        ag["mounted_on"] = ref
        drv = agitator_driver(lst, ag)
        if drv is not None:
            mo = lst[drv]                                         # the agitator has its motor: whatever was chosen, a machine has one driver
        else:
            mo = chosen("motor", mo_c)
            if mo is None or mo.get("drives"):
                mo = new("MO", f"{base} agitator motor", "agitator_motor")
            mo["drives"] = (ag.get("role") if typical else None) or ag.get("tag") or ag["name"]
        mf.save(self.user(), _("agitator and motor of {name}").format(name=base))
        code = self._run_load(models, "pfd")
        text, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
        head = _("{name}: {ag} mounted on {ref}, driven by {mo}").format(name=base, ag=ag["name"], ref=ref, mo=mo["name"])
        app.state.flash = ("\n".join([head + (" — " + "; ".join(done) if done else "")] + ([text] if text else [])), ok and code == 0)
        return self.redirect(edit)

    def _variant_roles(self, db, models: Models, parent_sec: str, pi: int, old: dict, rec: dict, form, action: str):
        """0.13.24: the item is saved with another symbol (plate exchanger -> shell and tube) and the new variant asks for other
        parts. The parts whose role the new variant does not have are listed first: for each the engineer says what it becomes
        (hot_in -> tube_in: name, lines and position stay), that it stays as it is, or that it goes (then _components_changed
        cleans what names it). The required parts still missing are added at the end. Returns the model keys changed, or the page."""
        cls = str(rec.get("class") or "")
        ov, nv = tables.variant_text(old.get("attrs")), tables.variant_text(rec.get("attrs"))
        new_rules = catalog_rules(db.ccat or {}, cls, nv)
        if ov == nv or not new_rules or new_rules is catalog_rules(db.ccat or {}, cls, ov):
            return set()
        meta = (db.ccat or {}).get("roles", {})
        allowed = [r["role"] for r in new_rules]
        comps = rec.get("components") or []
        odd = [c for c in comps if c.get("name") and c.get("role") and c["role"] not in allowed]
        if not odd:
            return set()
        what = old.get("tag") or old.get("name") or old.get("role") or "?"
        if form.get("rolemap") != "1":
            taken = {c.get("role") for c in comps}
            rows = []
            for c in odd:
                kind = meta.get(c["role"], {}).get("kind") or c.get("kind")
                opts = "".join(f"<option value='{E(r)}'>{E(meta.get(r, {}).get('name', r))} — {E(r)}</option>"
                               for r in allowed if meta.get(r, {}).get("kind") == kind and r not in taken)
                sel = (f"<select name='role_for__{E(c['name'])}'><option value=''>{E(_('stays as it is'))}</option>{opts}"
                       f"<option value='-'>{E(_('remove it'))}</option></select>")
                rows.append(f"<tr><td><b>{E(c['name'])}</b></td><td>{E(meta.get(c['role'], {}).get('name', c['role']))} — {E(c['role'])}</td><td>{sel}</td></tr>")
            keep = "".join(f"<input type='hidden' name='{E(k)}' value='{E(v)}'>" for k, v in parse_qsl(self.last_raw, keep_blank_values=True)
                           if k != "rolemap" and not k.startswith("role_for__"))
            intro = _("{what}: with the new symbol the class asks for other parts. These {n} have a role the new symbol does not have: say what each becomes.").format(what=what, n=len(odd))
            note = _("A part that gets another role keeps its name, its lines and its place on the drawing. The required parts still missing are added when you save.")
            body = (f"<p>{E(intro)}</p><form method='post' action='{E(action)}'>{keep}<input type='hidden' name='rolemap' value='1'>"
                    f"<div class='wrap'><table><thead><tr><th>{E(_('Part'))}</th><th>{E(_('Role now'))}</th><th>{E(_('Becomes'))}</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
                    f"<p class='help'>{E(note)}</p><button class='btn'>{E(_('Save'))}</button> <a class='btn sec' href='{E(action)}'>{E(_('Cancel'))}</a></form>")
            return self.send_html(self.app.page(_("Save {what}?").format(what=what), body, db))
        pfd, piping, ctrl = models.files["pfd"], models.files["piping"], models.files["ctrl"]
        rm = Removal(pfd.data, piping.data, ctrl.data)
        ids = rm.item_ids(pfd.section(parent_sec)[pi], old, parent_sec == "typicals")
        changed, used = set(), set()
        for c in odd:
            to = form.get(f"role_for__{c['name']}", "")
            if to == "-":
                comps.remove(c)
            elif to in allowed and to not in used:
                was = c["role"]
                used.add(to)
                c["role"] = to
                if not any(x is not c and x.get("role") == was for x in comps):     # what named it by its role now names it by its name
                    changed |= rename_component(pfd.data, piping.data, ctrl.data, ids, was, c["name"])
        rec["components"] = comps + db.standard_components(cls, comps, ("R",), variant=nv)
        return changed

    def _ports_changed(self, db, models: Models, index: int, old: dict, rec: dict, renamed: dict, form, action: str):
        """0.15.38: the table of the ports of a typical is saved. A port with another code is renamed: the lines and connections that
        name it follow (inside 'port:HW', outside '<instance id>:HW'). A port taken off (× and Save) is deleted everywhere, like an
        object: what names it is listed first; on confirmation the lines keep their number with an open end, the connections go,
        and each port goes into the trash (PFD model › Deleted objects), where Restore puts it back. Returns the model keys
        changed, or the page that asks."""
        from ..ops.removal import Removal, Trash, rename_port, renamed_ports
        pfd, piping, ctrl, bal = models.files["pfd"], models.files["piping"], models.files["ctrl"], models.files["bal"]
        code = str(old.get("code") or rec.get("code") or "")
        before = {p_.get("code"): p_ for p_ in old.get("ports") or [] if isinstance(p_, dict) and p_.get("code")}
        codes = {p_.get("code") for p_ in rec.get("ports") or []}
        renamed = {o_: n_ for o_, n_ in (renamed or {}).items() if o_ in before}
        gone = [c for c in before if c not in codes and c not in renamed]
        parent = pfd.section("typicals")[index]
        found = []
        for c in gone:
            rm = Removal(pfd.data, piping.data, ctrl.data, bal.data)
            rm.add_port(parent, c)
            found += rm.find()
        if gone and found and form.get("confirm") != "1":
            rows = "".join(f"<tr><td>{E(f.where)}</td><td{'' if f.fixed else ' class=warn'}>{E(f.action)}</td></tr>" for f in found)
            keep = "".join(f"<input type='hidden' name='{E(k)}' value='{E(v)}'>" for k, v in parse_qsl(self.last_raw, keep_blank_values=True) if k != "confirm")
            body = (f"<p>{E(_('typical {code}: port(s) {ports} taken off. They are named in {n} place(s); saving does this:').format(code=code, ports=', '.join(gone), n=len(found)))}</p>"
                    f"<div class='wrap'><table><thead><tr><th>{E(_('Where'))}</th><th>{E(_('What happens'))}</th></tr></thead><tbody>{rows}</tbody></table></div>"
                    f"<p class='help'>{E(_('The lines stay, with an open end to attach again. Each port goes into the trash (PFD model › Deleted objects): Restore puts it back with its ends. The PFD, control and piping models are saved and loaded at once.'))}</p>"
                    f"<form class='inline' method='post' action='{E(action)}'>{keep}<input type='hidden' name='confirm' value='1'>"
                    f"<button class='btn del'>{E(_('Save and clean up'))}</button></form> <a class='btn sec' href='{E(action)}'>{E(_('Cancel'))}</a>")
            return self.send_html(self.app.page(_("Save typical {code}?").format(code=code), body, db))
        changed, notes = set(), []
        for c in gone:
            rm = Removal(pfd.data, piping.data, ctrl.data, bal.data)
            rm.add_port(parent, c)
            done = rm.apply()
            changed |= rm.changed
            Trash(pfd.data, piping.data, ctrl.data, bal.data).put(_("port {port} of typical {code}").format(port=c, code=code), "tports", parent,
                                                                  before[c], rm.undo, time.strftime("%Y-%m-%d %H:%M"), self.user())
            changed.add("pfd")
            notes.append(_("port {port} deleted (in the trash){more}").format(port=c, more=(": " + "; ".join(f.where for f in done[:4])) if done else ""))
        for o_, n_ in renamed.items():
            changed |= rename_port(pfd.data, piping.data, ctrl.data, code, o_, n_)
            rename_port({"typicals": [rec]}, {}, {}, code, o_, n_)     # 0.15.76: the CALCs of the record being saved too
            notes.append(_("port {old} is now {new}: the lines and connections that name it follow").format(old=o_, new=n_))
        mapping = renamed_ports(old.get("renamed_ports"), renamed, codes)
        if mapping:
            rec["renamed_ports"] = mapping
        else:
            rec.pop("renamed_ports", None)
        if notes:
            self.app.state.flash = ("\n".join(notes), True)
        if changed:
            changed.add("pfd")
        return changed

    def _components_changed(self, db, models: Models, parent_sec: str, pi: int, old: dict, rec: dict, form, action: str, back: str):
        """0.13.18: an item is saved with a component less (or with another name). What names the component — a line that ends at
        it, an object mounted on it, a signal or power connection — is treated as when the whole object is deleted: listed first,
        then the line keeps its number and gets an open end, the mounted object is to mount again, the connection is removed. A
        component that only changed its name takes its references with it. Returns the model keys changed (a set), or the page."""
        pfd, piping, ctrl = models.files["pfd"], models.files["piping"], models.files["ctrl"]
        oc, nc = old.get("components") or [], rec.get("components") or []
        if [c.get("name") for c in oc] == [c.get("name") for c in nc]:
            return set()
        parent = pfd.section(parent_sec)[pi]
        rm = Removal(pfd.data, piping.data, ctrl.data)
        ids = rm.item_ids(parent, old, parent_sec == "typicals")
        on, nn = {c.get("name") for c in oc}, {c.get("name") for c in nc}
        renamed = {}
        if len(oc) == len(nc):                                    # same rows, other names: renamed, not removed
            renamed = {o.get("name"): n.get("name") for o, n in zip(oc, nc)
                       if o.get("name") != n.get("name") and o.get("name") not in nn and n.get("name") not in on and o.get("kind") == n.get("kind")}
        gone = rm.add_components(ids, [c for c in oc if c.get("name") not in renamed], nc)
        found = rm.find() if gone else []
        what = old.get("tag") or f"{parent.get('code')}.{old.get('role')}" if parent_sec == "typicals" else (old.get("tag") or old.get("name") or "?")
        if found and form.get("confirm") != "1":
            rows = "".join(f"<tr><td>{E(f.where)}</td><td{'' if f.fixed else ' class=warn'}>{E(f.action)}</td></tr>" for f in found)
            keep = "".join(f"<input type='hidden' name='{E(k)}' value='{E(v)}'>" for k, v in parse_qsl(self.last_raw, keep_blank_values=True) if k != "confirm")
            body = (f"<p>{E(_('{what}: {names} taken off. They are named in {n} place(s); saving does this:').format(what=what, names=', '.join(gone), n=len(found)))}</p>"
                    f"<div class='wrap'><table><thead><tr><th>{E(_('Where'))}</th><th>{E(_('What happens'))}</th></tr></thead><tbody>{rows}</tbody></table></div>"
                    f"<p class='help'>{E(_('The lines stay, with an open end to attach again. The PFD, control and piping models are saved and loaded at once.'))}</p>"
                    f"<form class='inline' method='post' action='{E(action)}'>{keep}<input type='hidden' name='confirm' value='1'>"
                    f"<button class='btn del'>{E(_('Save and clean up'))}</button></form> <a class='btn sec' href='{E(action)}'>{E(_('Cancel'))}</a>")
            return self.send_html(self.app.page(_("Save {what}?").format(what=what), body, db))
        changed = set()
        notes = []
        if found:
            done = rm.apply()
            changed |= rm.changed
            notes.append(_("{names} taken off: {n} reference(s) cleaned — {list}").format(names=", ".join(gone), n=len(done), list="; ".join(f.where for f in done[:6])))
        for o, n in renamed.items():
            ch = rename_component(pfd.data, piping.data, ctrl.data, ids, o, n)
            if ch:
                changed |= ch
                notes.append(_("{old} is now {new}: what named it follows").format(old=o, new=n))
        if changed:
            self.app.state.flash = ("\n".join(notes), True)
            changed.add("pfd")
        return changed

    def _delete_pfd(self, db, app: "App", user, form, models: Models, path: str, sec: str, pi: int, si: int | None):
        """0.13.11: deleting an equipment, a typical or one of their items. Whatever names it in the PFD, piping and control models
        is listed first (webui/removal.py); on confirmation the record goes, the references are cleaned (a line keeps its number and
        gets an open end), the three files are saved and loaded — PFD, control, piping — so that the database follows at once."""
        pfd, piping, ctrl, bal = models.files["pfd"], models.files["piping"], models.files["ctrl"], models.files["bal"]
        parent = (piping if sec == "lines" else pfd).section(sec)[pi]
        rm = Removal(pfd.data, piping.data, ctrl.data, bal.data)
        if sec in ("streams", "lines"):                     # 0.15.19: a PFD stream (its balance values) or a piping line, into the trash
            gone, back = parent, f"/model/{'piping' if sec == 'lines' else 'pfd'}/{sec}"
            if sec == "streams":
                rm.add_stream(parent)
                what = _("PFD stream {number}").format(number=parent.get("number"))
            else:
                rm.add_line(parent)
                what = Removal._line_name(pi, parent)
        elif si is None:
            gone, back = parent, f"/model/pfd/{sec}"
            what = _("equipment {name}").format(name=parent.get("name") or "") if sec == "equipment" else _("typical {code}").format(code=parent.get("code") or "")
            (rm.add_equipment if sec == "equipment" else rm.add_typical)(parent)
        else:
            child = "sub" if sec == "equipment" else "tsub"
            gone, back = pfd.children(sec, pi)[si], f"/model/pfd/{sec}/{pi}/{child}"
            if sec == "equipment":
                rm.add_item(parent, gone)
                what = gone.get("tag") or gone.get("name") or "?"
            else:
                rm.add_typical_item(parent, gone)
                what = f"{parent.get('code')}.{gone.get('role')}"
        found = rm.find()
        if found and form.get("confirm") != "1":
            rows = "".join(f"<tr><td>{E(f.where)}</td><td{'' if f.fixed else ' class=warn'}>{E(f.action)}</td></tr>" for f in found)
            left = sum(1 for f in found if not f.fixed)
            body = (f"<p>{E(_('{what} is named in {n} place(s). Deleting it does this:').format(what=what, n=len(found)))}</p>"
                    f"<div class='wrap'><table><thead><tr><th>{E(_('Where'))}</th><th>{E(_('What happens'))}</th></tr></thead><tbody>{rows}</tbody></table></div>"
                    + (f"<p class='warn'>{E(_('{n} of them are not touched: correct them by hand afterwards (Check lists them).').format(n=left))}</p>" if left else "")
                    + f"<p class='help'>{E(_('The tag is retired and never given again. The PFD, balance, control and piping models are saved and loaded at once; everything taken away goes into the trash (PFD model › Deleted objects) and Restore puts it back. The drawings and the lists are regenerated when you ask (Generate).'))}</p>"
                    f"<form class='inline' method='post' action='{E(path)}'><input type='hidden' name='confirm' value='1'>"
                    f"<button class='btn del'>{E(_('Delete and clean up'))}</button></form> <a class='btn sec' href='{E(back)}'>{E(_('Cancel'))}</a>")
            return self.send_html(app.page(_("Delete {what}?").format(what=what), body, db))
        done = rm.apply()
        if sec in ("streams", "lines"):
            rm.changed.add("piping" if sec == "lines" else "pfd")    # taken out of its list by apply()
        elif si is None:
            del pfd.section(sec)[pi]
        else:
            del pfd.children(sec, pi)[si]
        Trash(pfd.data, piping.data, ctrl.data, bal.data).put(what, sec if si is None else ("sub" if sec == "equipment" else "tsub"), parent, gone, rm.undo,
                                                              time.strftime("%Y-%m-%d %H:%M"), user)       # 0.13.13: Restore
        note = _("delete {what}").format(what=what)
        pfd.save(user, note)
        for key in ("bal", "ctrl", "piping"):
            if key in rm.changed:
                models.files[key].save(user, note)
        msgs, good = [], True
        for key in ("pfd", "bal", "ctrl", "piping"):                # the database follows at once: PFD first (the tag is retired there)
            if key != "pfd" and key not in rm.changed:
                continue
            code = self._run_load(models, key)
            text, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
            msgs.append(text)
            good = good and ok and code == 0
        fixed, left = [f for f in done if f.fixed], [f for f in done if not f.fixed]
        head = [_("{what} deleted.").format(what=what)]
        if fixed:
            head.append(_("{n} reference(s) cleaned: {list}").format(n=len(fixed), list="; ".join(f.where for f in fixed[:6]) + (" …" if len(fixed) > 6 else "")))
        if left:
            head.append(_("To correct by hand: {list}").format(list="; ".join(f.where for f in left[:6]) + (" …" if len(left) > 6 else "")))
            good = False
        head.append(_("The drawings and the lists are now older than the models: Generate them when you have finished."))
        app.state.flash = ("\n".join(head + [m_ for m_ in msgs if m_]), good)
        return self.redirect(back)

    def _delete_state(self, db, app: "App", user, form, path: str, code: str):
        """0.16.22 (decision of 28/12: a state taken out takes all its alarms and setpoints): the × of a plant state does what the operation
        states_delete does — a page with every row that names it, then, confirmed, state and rows go into the trash, saved and loaded."""
        from .. import ops
        back = "/model/ctrl/states"
        sure = form.get("confirm") == "1"
        res = ops.run(app.root, "states_delete", {"states": [code]}, actor=user or "user", preview=True)
        if res["ok"] and (sure or len(res["changes"]) == 1):
            res = ops.run(app.root, "states_delete", {"states": [code]}, actor=user or "user")
            if res["ok"]:
                head = res["changes"] + [_("It is in the trash (PFD model › Deleted objects): Restore puts everything back.")]
                app.state.flash = ("\n".join(head), True)
                return self.redirect(back)
        if not res["ok"]:
            return self.send_html(app.page(_("Not deleted"), f"<div class='banner'>{E(res['error']['message'])}</div><p><a class='btn' href='{back}'>{_('back')}</a></p>", db), 409)
        rows = "".join(f"<li>{E(c)}</li>" for c in res["changes"])
        body = (f"<p>{E(_('Deleting the plant state {code} does this:').format(code=code))}</p><ul>{rows}</ul>"
                f"<p class='help'>{E(_('The control model is saved and loaded at once; everything taken away goes into the trash (PFD model › Deleted objects) and Restore puts it back.'))}</p>"
                f"<form class='inline' method='post' action='{E(path)}'><input type='hidden' name='confirm' value='1'>"
                f"<button class='btn del'>{E(_('Delete and clean up'))}</button></form> <a class='btn sec' href='{back}'>{E(_('Cancel'))}</a>")
        return self.send_html(app.page(_("Delete {what}?").format(what=_("plant state {code}").format(code=code)), body, db))

    def _purge_deleted(self, db, app: "App", user, index: int, form):
        """0.15.42 (point 33): the red × of a deleted object — first the page that says what is lost for good, then, confirmed, the
        entry leaves the trash (the PFD model is saved; nothing else changes: the object is already gone from the models)."""
        models = Models(db)
        pfd = models.files["pfd"]
        tr = Trash(pfd.data, models.files["piping"].data, models.files["ctrl"].data, models.files["bal"].data)
        entries = tr.entries()
        what = form.get("what")
        if not 0 <= index < len(entries) or (what is not None and entries[index].get("what") != what):
            app.state.flash = (_("the trash changed in the meantime: look at it again"), False)
            return self.redirect("/model/pfd#deleted")
        e = entries[index]
        if form.get("confirm") != "1":
            rows = "".join(f"<li>{E(x)}</li>" for x in Trash.lost(e))
            body = (f"<p>{E(_('Delete {what} for good? It leaves the trash: Restore will no longer be possible.').format(what=e.get('what') or '?'))}</p>"
                    f"<p>{E(_('What is lost:'))}</p><ul>{rows}</ul>"
                    f"<form class='inline' method='post' action='/model/pfd/deleted/{index}/purge'><input type='hidden' name='what' value='{E(e.get('what') or '')}'>"
                    f"<input type='hidden' name='confirm' value='1'><button class='btn del'>{E(_('Delete for good'))}</button></form> "
                    f"<a class='btn sec' href='/model/pfd#deleted'>{E(_('Cancel'))}</a>")
            return self.send_html(app.page(_("Delete for good?"), body, db))
        try:
            tr.purge(index, what)
        except (IndexError, ValueError) as err:
            app.state.flash = (str(err.args[0] if err.args else err), False)
            return self.redirect("/model/pfd#deleted")
        pfd.save(user, _("deleted for good: {what}").format(what=e.get("what") or "?"))
        app.state.flash = _("{what} deleted for good (out of the trash).").format(what=e.get("what") or "?")
        return self.redirect("/model/pfd#deleted")

    def _restore_deleted(self, db, app: "App", user, index: int):
        """0.13.13: an object deleted from the dashboard is put back (Trash.restore), the files saved and loaded: PFD, control, piping."""
        models = Models(db)
        pfd, piping, ctrl = models.files["pfd"], models.files["piping"], models.files["ctrl"]
        tr = Trash(pfd.data, piping.data, ctrl.data, models.files["bal"].data)
        try:
            what = tr.entries()[index]["what"]
            changed, notes = tr.restore(index)
        except (IndexError, KeyError):
            return self.redirect("/model/pfd")
        except ValueError as e:
            app.state.flash = (str(e.args[0] if e.args else e), False)
            return self.redirect("/model/pfd")
        note = _("restore {what}").format(what=what)
        for key in ("pfd", "bal", "ctrl", "piping"):
            if key in changed:
                models.files[key].save(user, note)
        msgs, good = [], True
        for key in ("pfd", "bal", "ctrl", "piping"):
            if key not in changed:
                continue
            code = self._run_load(models, key)
            text, ok = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash or "", True)
            msgs.append(text)
            good = good and ok and code == 0
        head = [_("{what} restored.").format(what=what)] + ([_("Not put back: {list}").format(list="; ".join(notes))] if notes else [])
        head.append(_("The drawings and the lists are now older than the models: Generate them when you have finished."))
        app.state.flash = ("\n".join(head + [m_ for m_ in msgs if m_]), good and not notes)
        return self.redirect("/model/pfd")

    @staticmethod
    def _locked_outputs(db) -> list[str]:
        """0.13.13: documents of the project open in LibreOffice — it leaves '.~lock.<name>#' next to an open file."""
        out = []
        for rel in sorted(set(db.config.get("paths", {}).values())):
            folder = db.root / str(rel)
            if folder.is_dir():
                for lock in folder.rglob(".~lock.*#"):
                    name = lock.name[len(".~lock."):-1]
                    if (lock.parent / name).is_file():
                        out.append((lock.parent / name).relative_to(db.root).as_posix())
        return sorted(set(out))

    @staticmethod
    def update_all_button() -> str:
        """0.16.44 (point 96): one button for everything — every Load, every drawing, every list and the datasheets, a Check at the end."""
        import json as _json
        text = _("Update all: Load every model in the order of the chain, then write every drawing, every list and the datasheets, then Check. "
                 "A Load that fails stops it.\n\nClose the drawings in draw.io and the lists in LibreOffice first.\n\nOK = they are closed.")
        return (f"<form class='inline' method='post' action='/run/update_all' onsubmit=\"return confirm({E(_json.dumps(text, ensure_ascii=False))})\">"
                f"<button class='btn' title='{E(_('Load everything, then generate everything: drawings, lists, datasheets — one summary at the end'))}'>"
                f"{E(_('Update all'))}</button></form>")

    def _update_all(self, app: "App", models: Models, back: str):
        """0.16.44 (point 96): the steps of update_all.steps as one background job; a drawing or a list that fails does not stop the others."""
        from .. import update_all as ua
        if actions.running(app.root) is not None:
            app.state.flash = (_("{label} is still running: wait for it to finish").format(label=actions.running(app.root).label), False)
            return self.redirect(back)
        locked = self._locked_outputs(models.db)
        if locked:
            app.state.flash = (_("Close these files first (they are open in LibreOffice): {files}").format(files=", ".join(locked[:8])), False)
            return self.redirect(back)
        paths = ua.model_paths(models.db)
        sid, label = getattr(_req, "sid", ""), _("Update all")

        def done(job):
            with app._states_lock:
                st = app._states.get(sid)
            if st is not None:
                st.last = (label, job.code, job.output(), job.secs)
        before = ua.steps(models.db)
        models.db.con.close()
        actions.start(app.root, label, ua.check_step()[1], paths, on_done=done, before=before, keep_going=True, timeout=ua.JOB_TIMEOUT)
        return self.redirect(back)

    def _start_job(self, app: "App", models: Models, act: dict, back: str, also: list | None = None):
        """0.13.10: the command runs in the background; the page comes back at once with the bar on top (App.jobbar)."""
        paths = {k: str(mf.path.relative_to(app.root).as_posix()) for k, mf in models.files.items()}
        sid, label = getattr(_req, "sid", ""), act["label"]
        locked = self._locked_outputs(models.db) if act["id"] not in ("check", *cards.DRAWING_ACTIONS) else []
        if locked:                                              # 0.13.13: open in LibreOffice — it could not be written over
            app.state.flash = (_("Close these files first (they are open in LibreOffice): {files}").format(files=", ".join(locked[:8])), False)
            return self.redirect(back if back.startswith("/") and back != "/" else "/")
        loads = {a["id"]: a for a in models.forms["actions"]}
        before = [(loads[f"load_{k}"]["label"], loads[f"load_{k}"]["cmd"]) for k in app.dirty(models.db, models) if f"load_{k}" in loads]     # 0.13.13
        before += list(also or [])                              # 0.15.53: other commands of the same job (the stale lists)

        def done(job):                                          # the box 'Last action' of the session that started it
            with app._states_lock:
                st = app._states.get(sid)
            if st is not None:
                st.last = (label, job.code, job.output(), job.secs)
        models.db.con.close()
        actions.start(app.root, label, act["cmd"], paths, on_done=done, before=before)
        return self.redirect(back if back.startswith("/") and back != "/" else "/")

    def _run_loads(self, models: Models, keys) -> int | None:
        """0.15.15: the Loads of several models in a row (the PFD model before the piping model); the messages of all of them go on top
        of the next page; stops at the first Load that fails. Returns the exit code of the last one run."""
        msgs, good, code = [], True, None
        for k in keys:
            code = self._run_load(models, k)
            msg, ok = self.app.state.flash if isinstance(self.app.state.flash, tuple) else (self.app.state.flash or "", True)
            msgs.append(msg or "")
            good = good and ok and code in (0, 2)
            if code not in (0, 2, None):
                break
        self.app.state.flash = ("\n".join(m for m in msgs if m), good)
        return code

    def _run_load(self, models: Models, fk: str) -> int | None:
        """0.11.6: runs the Load of one model from a form or a model page; the result goes on top of the next page."""
        app = self.app
        act = next((a for a in models.forms["actions"] if a["id"] == f"load_{fk}"), None)
        if act is None:
            return None
        paths = {k: str(mf.path.relative_to(app.root).as_posix()) for k, mf in models.files.items()}
        models.db.con.close()
        code, out, secs = actions.run(models.db, act["cmd"], paths)
        app.state.last = (act["label"], code, out, secs)
        app.state.flash = load_summary(act["label"], code, out)
        return code

    # ------------------------------------------------------------ same as (0.11.5)
    @staticmethod
    def _typ_same_as_prepare(typ: dict, rec: dict) -> list[str]:
        """0.15.10: the same_as of an object of a typical being saved — the role of another object of the typical, same class; a copy
        of a copy points to the real master; the copy keeps no data of its own (attributes, components, behaviour, model)."""
        ref = str(rec.get("same_as") or "").strip()
        if not ref:
            rec.pop("same_as", None)
            return []
        by_role = {s.get("role"): s for s in typ.get("sub", []) or [] if s.get("role") != rec.get("role")}
        seen = {rec.get("role")}
        while ref in by_role and str(by_role[ref].get("same_as") or "").strip() and ref not in seen:
            seen.add(ref)
            ref = str(by_role[ref]["same_as"]).strip()
        if ref == rec.get("role"):
            return [_("same_as: an object cannot be the same as itself")]
        master = by_role.get(ref)
        if master is None:
            return [_("same_as: '{ref}' is not the role of another object of this typical").format(ref=ref)]
        if master.get("class") != rec.get("class"):
            return [_("same_as: {ref} is a {mcls}, this object is a {cls} — same class only").format(ref=ref, mcls=master.get("class"), cls=rec.get("class"))]
        rec["same_as"] = ref
        for k in dup.COPY_FROM_MASTER:
            rec.pop(k, None)
        return []

    def _duplicate_typ_same_as(self, db, app, user, pi: int, si: int):
        """0.15.10: a new object of a typical that is the same physical thing as this one (or as its master): role of its own, no data
        of its own, the control rows of the master copied once (then they are its own)."""
        models = Models(db)
        pfd, ctrl = models.files["pfd"], models.files["ctrl"]
        typ = pfd.section("typicals")[pi]
        subs = typ.setdefault("sub", [])
        orig = subs[si]
        master = str(orig.get("same_as") or "").strip() or str(orig.get("role") or "")
        role = dup.free_role({x.get("role") for x in subs}, master)
        new = {"class": orig.get("class"), "role": role, "name": orig.get("name", ""), "same_as": master}
        for k in ("service", "optional"):
            if orig.get(k) not in (None, ""):
                new[k] = orig[k]
        subs.insert(si + 1, new)
        pfd.save(user, _("same as copy of {name}").format(name=orig.get("name", "")))
        n = dup.copy_ctrl_rows(ctrl.data, {f"{typ['code']}.{master}": f"{typ['code']}.{role}"})
        if n:
            ctrl.save(user, _("control rows of {ref}").format(ref=f"{typ['code']}.{role}"))
        app.state.flash = _("New object {ref}, the same as {master}: its data come from the master at every load; {n} control row(s) copied "
                            "(its own from now on). Correct the name and connect it.").format(ref=f"{typ['code']}.{role}", master=master, n=n)
        return self.redirect(f"/model/pfd/typicals/{pi}/tsub/{si + 1}/edit")

    def _same_as_prepare(self, models: Models, eq: dict, old: dict, rec: dict) -> tuple[list[str], dict | None]:
        """Checks the same_as of a tagged item being saved and makes it a strict copy (no data of its own).
        Returns (errors, plan of the control rows: {'mode': copy | linked | detach_linked, 'master': tag} or None)."""
        db = models.db
        ref = str(rec.get("same_as") or "").strip()
        mode = rec.pop("same_as_ctrl", None) or ""
        was = str(old.get("same_as") or "").strip()
        if not ref:
            rec.pop("same_as", None)
            if was:                                         # detached: the item keeps a copy of the master's data
                loc = App.locate_tag(models, was)
                data = loc[4] if loc else self._db_item_data(db, App.rec_tag(db, eq, old))
                if data:
                    dup.take_master_data(rec, data)
                if old.get("same_as_ctrl") == "linked":
                    return [], {"mode": "detach_linked", "master": was}
            return [], None
        try:
            msid = db.sub_equipment_id(ref)
        except KeyError:
            return [_("same_as: '{ref}' is not the tag of a loaded item").format(ref=ref)], None
        m = db.rows("SELECT class_code, same_as_id FROM sub_equipment WHERE id = ?", (msid,))[0]
        if m["class_code"] != rec.get("class"):
            return [_("same_as: {ref} is a {mcls}, this item is a {cls} — same class only").format(ref=ref, mcls=m["class_code"], cls=rec.get("class"))], None
        if m["same_as_id"]:                                  # a copy of a copy points to the real master
            ref = db.tag(m["same_as_id"])
        if ref == App.rec_tag(db, eq, old or rec):
            return [_("same_as: an item cannot be the same as itself")], None
        if not App.locate_tag(models, ref):
            return [_("same_as: the master {ref} is not in the model file").format(ref=ref)], None
        rec["same_as"] = ref
        dup.strip_master_data(rec)
        if mode == "linked":
            rec["same_as_ctrl"] = "linked"
            if old.get("same_as_ctrl") != "linked" or was != ref:
                return [], {"mode": "linked", "master": ref}
            return [], None
        if mode == "copy":
            return [], {"mode": "copy", "master": ref}
        if old.get("same_as_ctrl") == "linked":              # linked -> no: the item keeps the master's rows as its own
            return [], {"mode": "detach_linked", "master": ref}
        return [], None

    @staticmethod
    def _db_item_data(db, tag: str | None) -> dict | None:
        sid = db.scalar("SELECT sub_equipment_id FROM v_tag WHERE tag15p = ?", (tag,)) if tag else None
        return db.item_model_data(sid) if sid is not None else None

    def _load_pfd_now(self, models: Models) -> bool:
        """Runs the PFD Load (the tag of a new item exists only after it), as the Load button does."""
        app = self.app
        act = next(a for a in models.forms["actions"] if a["id"] == "load_pfd")
        paths = {k: str(mf.path.relative_to(app.root).as_posix()) for k, mf in models.files.items()}
        models.db.con.close()
        code, out, secs = actions.run(models.db, act["cmd"], paths)
        app.state.last = (act["label"], code, out, secs)
        if code == 2:                                            # records skipped elsewhere: the item itself may have its tag
            app.state.flash = load_summary(act["label"], code, out)
        return code in (0, 2)

    def _same_as_ctrl(self, db, models: Models, pi: int, si: int, plan: dict, back: str, and_load: bool = False):
        """Control rows of a copy after its same_as was set: copy = the master's rows replace its own (then they are its own),
        linked = its own rows removed (the control Load gives it the master's), detach_linked = the master's rows become its own."""
        app, user = self.app, self.user()
        eqs = models.files["pfd"].section("equipment")
        tag = App.rec_tag(db, eqs[pi], eqs[pi]["sub"][si])
        db2, partial = None, None
        try:
            if tag is None:                                  # a new item: Load PFD first, to have its tag
                if not self._load_pfd_now(models):
                    app.state.flash = _("Saved, but the PFD Load failed (see the dashboard): the control rows were not changed. Fix the model, Load, and set same_as_ctrl again.")
                    return self.redirect(back)
                db2 = ProjectDB(app.root)
                models = Models(db2)
                eqs = models.files["pfd"].section("equipment")
                tag = App.rec_tag(db2, eqs[pi], eqs[pi]["sub"][si])
                partial = app.state.flash                        # (message, False) of a partial Load, or None
                if tag is None:
                    app.state.flash = (_("Saved; the item has no tag yet (its Load had errors, see the dashboard), so the control rows were not changed."), False)
                    return self.redirect(back)
            ctrl, master = models.files["ctrl"], plan["master"]
            loc = App.locate_tag(models, master)
            ref = None
            if loc and loc[0] == "typicals":                  # the master's rows may be written TYPICAL.role
                ref = f"{models.files['pfd'].data['typicals'][loc[1]]['code']}.{loc[4].get('role')}"
            dropped, added = dup.same_as_ctrl_rows(ctrl.data, tag, master, plan["mode"], ref)      # 0.15.134: the rule lives there
            if dropped or added:
                ctrl.save(user, _("control rows of {tag} (same as {master})").format(tag=tag, master=master))
            app.state.flash = {
                "copy": _("{tag} is the same as {master}: {added} control row(s) copied from the master, {dropped} of its own removed. Load PFD and control."),
                "linked": _("{tag} is the same as {master} and follows its control rows: {dropped} of its own removed. Load PFD and control."),
                "detach_linked": _("{tag} no longer follows the control rows of {master}: {added} row(s) copied as its own. Load PFD and control."),
            }[plan["mode"]].format(tag=tag, master=master, added=added, dropped=dropped)
            if partial:
                app.state.flash = (app.state.flash + "\n" + partial[0], False)
            if and_load and "pfd" in app.dirty(models.db, models):
                note, ok0 = app.state.flash if isinstance(app.state.flash, tuple) else (app.state.flash, True)
                self._run_load(models, "pfd")
                msg, ok = app.state.flash
                app.state.flash = (note + "\n" + msg, ok and ok0)
            return self.redirect(back)
        finally:
            if db2 is not None:
                db2.con.close()

    def _promote(self, db, pi: int, si: int):
        """A copy becomes the master: it takes the master's data, the other copies follow it, the old master becomes its copy."""
        app, user = self.app, self.user()
        models = Models(db)
        pfd, ctrl = models.files["pfd"], models.files["ctrl"]
        eq = pfd.section("equipment")[pi]
        rec = eq["sub"][si]
        old_master = str(rec.get("same_as") or "")
        tag = App.rec_tag(db, eq, rec)
        if not old_master or not tag:
            return self.send_html(app.page(_("Not promoted"), f"<div class='banner'>{E(_('Only a loaded copy (same_as) can be promoted: Load the PFD model first.'))}</div>", db), 400)
        loc = App.locate_tag(models, old_master)
        data = loc[4] if loc else self._db_item_data(db, tag)        # master gone from the file: the copy's data of the last Load
        was_linked = rec.get("same_as_ctrl") == "linked"
        dup.take_master_data(rec, data or {})
        rec.pop("same_as", None)
        rec.pop("same_as_ctrl", None)
        moved = 0
        for e in pfd.section("equipment"):
            for s_ in e.get("sub", []) or []:
                if s_ is not rec and str(s_.get("same_as") or "") == old_master:
                    s_["same_as"] = tag
                    moved += 1
        became = ""
        if loc and loc[0] == "equipment":
            loc[4]["same_as"] = tag
            dup.strip_master_data(loc[4])
            became = old_master
        pfd.save(user, _("promote {tag} to master (was {old})").format(tag=tag, old=old_master))
        if was_linked:                                   # the rows it followed become its own: the linked copies keep them
            mapping = {old_master: tag}
            if loc and loc[0] == "typicals":
                mapping[f"{pfd.data['typicals'][loc[1]]['code']}.{loc[4].get('role')}"] = tag
            if dup.copy_ctrl_rows(ctrl.data, mapping):
                ctrl.save(user, _("control rows of {tag} (promoted)").format(tag=tag))
        app.state.flash = (_("{tag} is now the master; {n} other copies follow it.").format(tag=tag, n=moved)
                           + (" " + _("The old master {old} is now a copy of it (delete it if it is no longer needed).").format(old=became) if became else "")
                           + " " + _("Load PFD and control."))
        return self.redirect(f"/model/pfd/equipment/{pi}/sub/{si}/edit")

    def _masters_in_use(self, models: Models, eq: dict, items: list) -> str | None:
        """Delete guard: a master that copies still point to cannot be removed."""
        refs = {}
        for e in models.files["pfd"].section("equipment"):
            for s_ in e.get("sub", []) or []:
                if s_.get("same_as"):
                    refs.setdefault(str(s_["same_as"]), []).append(s_)
        for it in items:
            tag = App.rec_tag(models.db, eq, it)
            if tag and tag in refs:
                users = [c.get("name", "") for c in refs[tag] if not any(c is x for x in items)]      # copies deleted together do not count
                if users:
                    return _("{tag} is the master of {copies}: promote one of them to master first (button on its form), then delete.").format(tag=tag, copies=", ".join(users))
        return None


    @staticmethod
    def _line_values_from_form(rec: dict, old: dict, form: dict) -> list[str]:
        """The fields lv:<case>:<property> of the form of a line → piping.set_line_values (0.15.134: the rule lives there)."""
        written = {}
        for key, raw in form.items():
            if key.startswith("lv:"):
                _lv, case, prop = key.split(":", 2)
                written[(case, prop)] = raw
        set_line_values(rec, old.get("values"), written, confirm_proposed=form.get("lv_confirm") in ("on", "1", True))
        return []


def parse_multipart(ctype: str, body: bytes) -> tuple[dict, dict]:
    """0.17.1: a multipart/form-data body → ({field: text}, {field: (file name, bytes)}); the last value of a field wins."""
    from email.parser import BytesParser
    from email.policy import default as email_default
    msg = BytesParser(policy=email_default).parsebytes(b"Content-Type: " + ctype.encode("latin-1") + b"\r\nMIME-Version: 1.0\r\n\r\n" + body)
    fields, files = {}, {}
    if not msg.is_multipart():
        return fields, files
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        data = part.get_payload(decode=True) or b""
        fname = part.get_filename()
        if fname is not None:
            if fname or data:
                files[name] = (fname, data)
        else:
            fields[name] = data.decode(part.get_content_charset() or "utf-8", errors="replace")
    return fields, files


def load_summary(label: str, code: int, out: str) -> tuple[str, bool]:
    """0.11.6: the result of a Load in a few lines for the top of the page (the dashboard keeps the full output)."""
    lines = [ln.strip() for ln in (out or "").splitlines() if ln.strip()]
    errors = [ln for ln in lines if ln.startswith(("ERROR", "error", "SKIPPED", "skipped")) or " ERROR" in ln]
    head = [ln for ln in lines if ln.startswith(("Loaded", "New ", "Units", "Suggested", "Values", "Retired"))]
    warns = [ln for ln in lines if ln.lstrip("! ").startswith("warn")]
    if code == 0:
        msg = "\n".join([f"{label}: OK"] + head[:3] + ([_("{n} warning(s) — details on the dashboard").format(n=len(warns))] if warns else []))
        return msg, True
    shown = errors[:6] or lines[-3:]
    more = len(errors) - len(shown)
    msg = "\n".join([f"{label}:"] + head[:2] + shown + ([_("… and {n} more — details on the dashboard").format(n=more)] if more > 0 else []))
    return msg, False


def open_app(apps: dict, code: str | None = None, root=None) -> App | None:
    """App of a project: by registry code or by folder. Registered projects whose folder is gone give None."""
    if root is None:
        info = prj.registry().get(code or "")
        if not info or not (Path(info.get("path", "")) / "project.json").exists():
            return None
        root = Path(info["path"])
    app = App(root)
    apps[app.code] = app
    return app


def save_as_form(root: Path, db, form: dict | None = None, error: str | None = None, parent: str = "", code: str = "") -> str:
    """0.15.74: the page Save as — new folder, code, name, client of the copy. 0.15.131: Create a fork… (menu File); `parent` = the
    folder chosen in the panel of the folders (the copy goes in a new folder inside it)."""
    from .. import project_copy
    p = db.config.get("project", {})
    f = form or {}
    if parent and not f.get("folder"):
        base = Path(parent).expanduser()
        cand, i = base / f"{Path(root).name}_fork", 2
        while cand.exists():
            cand, i = base / f"{Path(root).name}_fork{i}", i + 1
        f = dict(f, folder=cand.as_posix())
    val = {"folder": f.get("folder") or project_copy.default_destination(root).as_posix(), "code": f.get("code") or p.get("code") or "",
           "name": f.get("name") if f.get("name") is not None else (p.get("name") or ""), "client": f.get("client") if f.get("client") is not None else (p.get("client") or "")}
    err = f"<div class='banner' style='background:#fdecea;border-color:#a33e03'>{E(error)}</div>" if error else ""
    rows = "".join(f"<span class='lbl'>{E(lab)}</span><input type='text' name='{k}' value='{E(val[k])}'{wide}>"
                   for k, lab, wide in (("folder", _("new folder"), " style='max-width:620px'"), ("code", _("code"), " style='max-width:200px'"),
                                        ("name", _("name"), ""), ("client", _("client"), "")))
    note = _("A copy of this project in a new folder (missing or empty): the files, a copy of the database of this computer and a history "
             "of its own; this project does not change. A new code is in the names of the files and in the drawing numbers: the copy "
             "renames them and loads its models again; generate the lists and the drawings of the copy again. The copy opens when it is ready.")
    same = val["code"].strip() == str(p.get("code") or "") and val["name"].strip() == str(p.get("name") or "")
    warn = (f"<span></span><span id='sa-same' class='warn' data-code='{E(str(p.get('code') or ''))}' data-name='{E(str(p.get('name') or ''))}'"
            f"{'' if same else ' hidden'}>{E(_('the copy will look the same as the original: give it another name'))}</span>")
    js = ("<script>(function(){var w=document.getElementById('sa-same'),f=w&&w.closest('form');if(!f)return;"
          "function up(){var c=f.elements['code'].value.trim(),n=f.elements['name'].value.trim();"
          "w.hidden=!(c===w.getAttribute('data-code')&&n===w.getAttribute('data-name'));}"
          "f.addEventListener('input',up);up();})();</script>")
    choose = (f"<p><a href='/folders?for=fork&amp;code={quote(code)}'>{E(_('Choose the folder in the panel of the folders…'))}</a></p>" if code else "")
    return (f"{err}<p class='help'>{E(note)}</p>{choose}<form method='post' action='/save-as' class='grid' style='grid-template-columns:140px 1fr'>{rows}"
            f"{warn}<span></span><span><button class='btn'>{E(_('Save as'))}</button> <a class='btn sec' href='/'>{E(_('Cancel'))}</a></span></form>{js}")


def chooser_page(apps: dict, user: str, error: str | None = None, back: str | None = None, prefill: str = "") -> str:
    """The project chooser (/, /projects): known projects, open a folder, new project."""
    rows = []
    from . import project_colour                     # 0.16.63 (issue #32): the colour of each project
    for r in prj.list_projects():
        link = f"<a class='btn' href='/p/{quote(r['code'])}/'>{_('open')}</a>" if r["exists"] else f"<span class='warn'>{_('folder missing')}</span>"
        colour = project_colour.of_config(project_colour._read(Path(r["path"]))) if r["exists"] else project_colour.DEFAULT
        rows.append(f"<tr><td>{project_colour.dot(colour)}<b>{E(r['project_code'])}</b>{(' <span class=k>' + E(r['code']) + '</span>') if r['code'] != r['project_code'] else ''}</td><td>{E(r['name'])}</td><td class='k'>{E(r['path'])}</td><td>{E(r['schema'] or '')}</td>"
                    f"<td class='k'>{E(r['last_opened'][:16].replace('T', ' '))}</td><td>{link} "
                    f"<form class='inline' method='post' action='/forget' onsubmit=\"return confirm('{E(_('Forget this project? (the folder is not touched)'))}')\">"
                    f"<input type='hidden' name='code' value='{E(r['code'])}'><button class='btn sec'>{_('forget')}</button></form></td></tr>")
    from . import updates_page                       # 0.15.127 (point 83): the question at every start, a new version
    from . import file_menu                          # 0.15.131 (IDEA 75)
    err = updates_page.banner("/projects") + (f"<div class='banner'>{E(error)}</div>" if error else "")
    table = (f"<table><thead><tr><th>{_('Code')}</th><th>{_('Name')}</th><th>{_('Folder')}</th><th>{_('Schema')}</th><th>{_('Last opened')}</th><th></th></tr></thead>"
             f"<tbody>{''.join(rows)}</tbody></table>") if rows else f"<p>{_('No known projects yet.')}</p>"
    body = (f"{err}<h2>{_('Known projects')}</h2>{table}"
            f"<h2>{_('Open a folder')}</h2><form method='post' action='/open'><input type='text' name='path' placeholder='/home/…/project' style='max-width:520px'> "
            f"<a href='/folders?for=open'>{_('Choose…')}</a> "
            f"<button class='btn'>{_('Open')}</button> <span class='help'>{_('a folder with project.json (or a subfolder of it)')}</span></form>"
            f"<h2 id='new'>{_('New project')}</h2><form method='post' action='/new-project' class='grid' style='grid-template-columns:140px 1fr'>"
            f"<span class='lbl'>{_('folder')}</span><span><input type='text' name='path' value='{E(prefill)}' placeholder='/home/…/new_project' style='max-width:520px'> "
            f"<a href='/folders?for=new'>{_('Choose…')}</a></span>"
            f"<span class='lbl'>{_('code')}</span><input type='text' name='code' placeholder='15P-XXX'>"
            f"<span class='lbl'>{_('name')}</span><input type='text' name='name'>"
            f"<span class='lbl'>{_('client')}</span><input type='text' name='client'>"
            f"<span class='lbl'>{_('document language')}</span><input type='text' name='language' value='en' style='max-width:60px'>"
            f"<span></span><span><button class='btn'>{_('Create')}</button> <span class='help'>{_('standard 15P tree + project.json + empty database')}</span></span></form>"
            f"<p class='help'>{_('Current user: {user} (P15_USER, ~/.config/openpnid/config.json, or the login name; changeable in the header of a project)').format(user=E(user))}</p>")
    back_link = (f"<a href='/p/{quote(back)}/'>&larr; {_('Dashboard')} {E(back)}</a>" if back else "")
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>{_('Projects')} — OpenPnID</title><style>{CSS}</style></head>"
            f"<body><header>{file_menu.menu(None)} {back_link}<b>{_('Projects')}</b><span class='proj'>OpenPnID</span></header><main><h1>{_('Projects')}</h1>{body}</main></body></html>")


def login_page(nxt: str, error: str | None = None) -> str:
    err = f"<div class='banner'>{E(error)}</div>" if error else ""
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>{_('Log in')} — OpenPnID</title><style>{CSS}</style></head>"
            f"<body><header><b>OpenPnID</b></header><main style='max-width:420px'><h1>{_('Log in')}</h1>{err}"
            f"<form method='post' action='/login' class='grid' style='grid-template-columns:110px 1fr'>"
            f"<input type='hidden' name='next' value='{E(nxt)}'>"
            f"<span class='lbl'>{_('user')}</span><input type='text' name='user' autofocus autocomplete='username'>"
            f"<span class='lbl'>{_('password')}</span><input type='password' name='password' autocomplete='current-password'>"
            f"<span></span><button class='btn'>{_('Log in')}</button></form>"
            f"<p class='help'>{E(_('The user code of the team model; the password is set on the server with  openpnid passwd CODE.'))}</p></main></body></html>")


def serve(root, port: int = 8015, host: str = "127.0.0.1", use_auth: bool = False, allowed_hosts=(), network_without_login: bool = False):
    """root: the project to open first (its pages under /p/<code>/), or None for the chooser only. host 0.0.0.0 serves the
    network (0.12.0); use_auth turns the login on (webui/auth.py). 0.15.98: allowed_hosts = names of a reverse proxy
    (guard.Policy); an address that is not loopback needs use_auth, or network_without_login (warned at every start)."""
    from . import guard
    Handler.apps = {}
    Handler.default_code = None
    Handler.auth = bool(use_auth)
    if use_auth:
        from . import auth as au
        if not au.users():
            print(_("warn: --auth but no passwords yet: set one with  openpnid passwd CODE --admin  (nobody can log in)"))
    elif not guard.is_loopback(host):
        if not network_without_login:
            raise SystemExit(_("ERROR: {message}").format(message=_(
                "openpnid web --host {host} without --auth: anybody on the network could change the projects. "
                "Add --auth (passwords: openpnid passwd CODE --admin), or --network-without-login on a network you trust.").format(host=host)))
        print(_("warn: serving {host} without --auth: anybody on the network can change the projects").format(host=host))
    Handler.policy = guard.Policy(host, allowed_hosts)
    if root is not None:
        app = open_app(Handler.apps, root=Path(root))
        Handler.default_code = app.code
    srv = ThreadingHTTPServer((host, port), Handler)
    shown = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    url = f"http://{shown}:{port}" + (f"/p/{Handler.default_code}/" if Handler.default_code else "/")
    print(_("openpnid web: {url}   (Ctrl+C to stop; other projects: /projects)").format(url=url))
    from .. import updates as up
    up.STATE.start()                                    # 0.15.127 (point 83): the question, one check (at_start) or nothing (never)
    Handler.restart_requested = False
    import signal

    def _stop(_signum, _frame):                         # systemd / kill: stop like Ctrl+C, so the markers are removed
        raise KeyboardInterrupt
    try:
        signal.signal(signal.SIGTERM, _stop)
    except (ValueError, AttributeError):                # not the main thread / no SIGTERM
        pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n" + _("stopped"))
    finally:
        for a in list(Handler.apps.values()):            # 0.12.4: the project is no longer open on this computer
            prj.unmark_open(a.root)
    if Handler.restart_requested:                       # 0.15.127: after Update / Back, the same command with the program now on disk
        srv.server_close()
        print(_("restarting with the program now on disk…"))
        up.restart_process()
