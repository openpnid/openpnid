"""PIDRenderer — the P&ID drawing: the tagged objects of the database placed on sheets with frame and title block.

Pages of one .drawio file (03_schematics/pid/<code>-PID-001.drawio):
  * 0.14.2: one page per SHEET of the piping model ('sheets', see pid/sheets.py): the user chooses what goes on each sheet
    (equipment of any unit, parts of instances of typicals) and its format, A4 to A0; by default one equipment per sheet;
  * one page per part of a typical ("TYPICAL <CODE>", ids typ-CODE, typ-CODE~2…) drawn from the master objects, labels = roles,
    frame in orange with TYPICAL written on it — the pages the user lays out;
  * the blocks of the instances on the sheets are ALWAYS regenerated from the layout of the typical pages with the real tags
    (editing them has no effect); several instances on one sheet are put side by side, in the order of the sheet.
Symbols per class from pid/symbols.json, tag labels, nozzles from the DB components as child cells, instruments as ISA bubbles.
Piping lines (0.11): from the line table, nozzle to nozzle through the in-line objects (one edge per segment), with the style
of the service and the number or the speaking name as label; battery-limit terminals ('b:<page>:<code>') and off-page
connectors ('x:<number>:<side>', naming the drawing number of the sheet of the other end) where a line needs them.
Layout: the drawing owns it (cell ids 'o:<tag>' and 't:<CODE>:<role>' keep their geometry at every update, whatever sheet they
are on); an equipment moved onto a sheet where it would cover what is there goes to a free place, with its layout. New objects
get an automatic grid position. What is drawn by hand is kept (cells, pages added by hand, title-block data typed in draw.io);
the hand cells of a sheet that no longer exists go to a page 'REMOVED …', kept like a page added by hand.
"""

import copy
import hashlib
import html
import json
import math
import re
import sqlite3
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

from ..db import symbol_words, variant_text
from ..db import PKG_DIR, ProjectDB, TAG_RE
from ..i18n import _, doc_lang, for_lang
from . import colors
from . import sheet as sh
from . import sheets as shm
from . import textsize
from .newplace import NewPlaces, obj_of
from .relayout import Relayout

SYMBOLS_FILE = Path(__file__).resolve().parent / "symbols.json"
GENERATED_ID = re.compile(r"^(0|equipment|lines|instrumentation|tags|names|nozzle_descriptions|reducer_sizes|notes|ai_notes|parking|sheet|sh\d+|note-sh\d+|[otisblxgpmd]:.*|xs:.*|tg:.*|nm:.*|nd:.*|rs:.*|lw:.*|ex:.*|pk:.*|dg:.*)$")
LAYER_IDS = {"equipment", "lines", "instrumentation", "tags", "names", "nozzle_descriptions", "reducer_sizes", "notes", "ai_notes", "parking", "sheet"}
HIDDEN_LAYERS = {"nozzle_descriptions"}        # 0.15.46 (point 48): off until the user turns it on in draw.io; then it stays on
# 0.15.46 (point 48): the data of a shape, readable in draw.io (Edit Data) — written from the database at every Generate, never read back
DATA_KEYS = ("tag", "client_tag", "name", "description", "role", "class", "typical", "nozzle", "service", "size")
TEXT_LAYERS = {"tags", "names"}                  # 0.15.1: the tag and the name of a symbol, texts of their own
DB_FIELDS = {"client", "project", "cell", "unit", "drawing_no", "pagenumber", "pagecount", "p15_blocks", "p15_auto", "p15_routes", "p15_ends"}     # title-block data owned by the database
AUTO_FIELDS = ("title", "rev", "legal_owner", "doc_status")   # 0.14.3: written by the program, kept only when changed by hand in draw.io
GENERATED_PAGE = re.compile(r"^(pid-|typ-|inst-|leg-|lst-)")         # 0.11.13: legend and line list pages
DRAWN_LAYERS = {"equipment", "lines", "instrumentation"}
GAP = 40                                         # px between the blocks of a sheet


def diagram_root(diag: ET.Element) -> ET.Element | None:
    """<root> of a draw.io page, also when the page is saved compressed (deflate + base64). 0.15.82: the groups of the drive trains
    are taken apart for the reader (ungroup_chains): every reader sees the geometry of the page, never one relative to a group."""
    root = diag.find("./mxGraphModel/root")
    if root is not None or not (diag.text or "").strip():
        if root is not None:
            ungroup_chains(root)
        return root
    import base64
    import urllib.parse
    import zlib
    try:
        xml = urllib.parse.unquote(zlib.decompress(base64.b64decode(diag.text.strip()), -15).decode("utf-8"))
        model = ET.fromstring(xml)
    except (ValueError, zlib.error, ET.ParseError):
        return None
    diag.text = None
    diag.append(model)
    root = model.find("root")
    if root is not None:
        ungroup_chains(root)
    return root


CHAIN_GROUP = "dg:"                              # 0.15.82 (point 67): the id of the group of a drive train is dg:<first member>


def _shift_geometry(g: ET.Element | None, dx: float, dy: float) -> None:
    """Moves a geometry by (dx, dy): x and y of a vertex, the points of an edge (waypoints, source and target points)."""
    if g is None:
        return
    if g.get("relative") != "1":
        for k, d in (("x", dx), ("y", dy)):
            g.set(k, f"{float(g.get(k, 0)) + d:.2f}".rstrip("0").rstrip("."))
    for pt in g.iter("mxPoint"):
        for k, d in (("x", dx), ("y", dy)):
            if pt.get(k) is not None:
                pt.set(k, f"{float(pt.get(k)) + d:.2f}".rstrip("0").rstrip("."))


def ungroup_chains(root: ET.Element) -> int:
    """0.15.82 (point 67): the members of the groups of the drive trains back on the layer of their group, at the coordinates of
    the page (in a group they are relative to it); the group cells taken away. Only the groups the program makes (dg:): a group made
    by hand stays as it is. Returns how many groups were taken apart."""
    groups = {}
    for e in list(root):
        c = e if e.tag == "mxCell" else e.find("mxCell")
        if c is not None and (e.get("id") or "").startswith(CHAIN_GROUP) and "group" in (c.get("style") or ""):
            g = c.find("mxGeometry")
            groups[e.get("id")] = (e, c.get("parent"), float(g.get("x", 0)) if g is not None else 0.0, float(g.get("y", 0)) if g is not None else 0.0)
    if not groups:
        return 0
    for e in root:
        c = e if e.tag == "mxCell" else e.find("mxCell")
        if c is None or c.get("parent") not in groups:
            continue
        _el, layer, gx, gy = groups[c.get("parent")]
        c.set("parent", layer or "equipment")
        _shift_geometry(c.find("mxGeometry"), gx, gy)
    for el, *_rest in groups.values():
        root.remove(el)
    return len(groups)


def group_chains(root: ET.Element) -> int:
    """0.15.82 (point 67; decision A: tags, names and descriptions of the nozzles stay
    on their layers): every drive train of the page — machine, motor, VSD joined by the drive links (d:) — becomes one group of
    draw.io on the layer Equipment, with its links. The members keep their place on the page; inside the group their geometry is
    relative to it. Made again at every Generate (a group taken apart by hand is grouped again). Returns how many groups."""
    order = list(root)
    pos = {id(e): i for i, e in enumerate(order)}
    cells = {}
    for e in order:
        c = e if e.tag == "mxCell" else e.find("mxCell")
        if c is not None and e.get("id"):
            cells[e.get("id")] = (e, c)
    links = [(cid, c) for cid, (e, c) in cells.items() if cid.startswith("d:") and c.get("edge") == "1" and c.get("parent") == "equipment"
             and c.get("source") in cells and c.get("target") in cells]
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            x = parent[x]
        return x
    for _cid, c in links:
        a, b = c.get("source"), c.get("target")
        if all(cells[x][1].get("parent") == "equipment" and cells[x][1].get("vertex") == "1" for x in (a, b)):
            parent[find(a)] = find(b)
    comps = {}
    for x in list(parent):
        comps.setdefault(find(x), set()).add(x)
    n = 0
    for members in comps.values():
        if len(members) < 2:
            continue
        geos = []
        for m in members:
            g = cells[m][1].find("mxGeometry")
            if g is None:
                break
            geos.append((float(g.get("x", 0)), float(g.get("y", 0)), float(g.get("width", 0)), float(g.get("height", 0))))
        else:
            x0, y0 = min(g[0] for g in geos), min(g[1] for g in geos)
            x1, y1 = max(g[0] + g[2] for g in geos), max(g[1] + g[3] for g in geos)
            first = min(members, key=lambda m: pos[id(cells[m][0])])
            gid = CHAIN_GROUP + sorted(members)[0]
            grp = ET.Element("mxCell", id=gid, value="", style="group", vertex="1", connectable="0", parent="equipment")
            ET.SubElement(grp, "mxGeometry", x=f"{x0:.1f}", y=f"{y0:.1f}", width=f"{x1 - x0:.1f}", height=f"{y1 - y0:.1f}", **{"as": "geometry"})
            root.insert(list(root).index(cells[first][0]), grp)
            for m in members:
                cells[m][1].set("parent", gid)
                _shift_geometry(cells[m][1].find("mxGeometry"), -x0, -y0)
            for _cid, c in links:
                if c.get("source") in members and c.get("target") in members:
                    c.set("parent", gid)
                    _shift_geometry(c.find("mxGeometry"), -x0, -y0)
            n += 1
    return n



def nozzle_xy(prev, default: tuple, before, tol: float = 1.5) -> tuple:
    """Where a nozzle goes on its symbol at an update. No previous drawing: the default. A nozzle that was dragged by hand
    (it is not where the program used to put it, `before` — one place or a list of them, one per older rule) stays where it is;
    one never moved follows the default."""
    if not prev:
        return default
    befores = before if isinstance(before, list) else [before]
    if any(abs(prev[0] - b[0]) <= tol and abs(prev[1] - b[1]) <= tol for b in befores):
        return default
    return prev[0], prev[1]


def moved_by(mark: str, at: tuple) -> str:
    """0.17.3: the mark of a moved nozzle read again: 'ai:x,y' while it is where an operation of an assistant put it, else '1' (a person)."""
    try:
        x, y = (float(v) for v in mark[3:].split(",")) if mark.startswith("ai:") else (None, None)
    except ValueError:
        return "1"
    return mark if x is not None and abs(at[0] - x) <= 0.5 and abs(at[1] - y) <= 0.5 else "1"


def nozzle_moved(prev, auto: tuple, default: tuple, marked: bool, tol: float = 0.5) -> bool:
    """0.17.3: was a nozzle moved on purpose? The drawing carries the place the program gave it last (p15_auto) and, once it was moved,
    a mark (p15_moved). A nozzle that is neither there nor at its place of now was moved, also when it was put on an older place of
    the program or on the mirror image of one."""
    def at(p):
        return abs(prev[0] - p[0]) <= tol and abs(prev[1] - p[1]) <= tol
    return marked or not (at(auto) or at(default))


def turn(p, deg: float, w: float, h: float):
    """0.16.45 (issue #2, I-050): a place on a symbol (fractions of its width and height) turned with the symbol by `deg` degrees
    clockwise about its centre, as draw.io turns a shape with style rotation=…; still fractions of the (unturned) box."""
    if not deg or not w or not h:
        return p
    a = math.radians(deg)
    dx, dy = (p[0] - 0.5) * w, (p[1] - 0.5) * h
    return (0.5 + (dx * math.cos(a) - dy * math.sin(a)) / w, 0.5 + (dx * math.sin(a) + dy * math.cos(a)) / h)


ROTATION_RE = re.compile(r"(?:^|;)rotation=(-?[0-9.]+)")


def mirror(p, fh: bool, fv: bool):
    """0.15.13: a place (fx, fy) on a symbol flipped horizontally and/or vertically."""
    if p is None:
        return p
    return (1 - p[0] if fh else p[0], 1 - p[1] if fv else p[1])


MAIN_OUT_ROLES = ("outlet", "heavy_out", "discharge", "liquid_out")
MAIN_OUT_SERVICES = ("OUT", "LIQUID", "DISCHARGE", "OUTLET_2P", "BOTTOM")


def _beside(p: tuple, k: int) -> tuple:
    """0.15.12: the k-th nozzle next to the place `p` (alternately on either side): along the edge the place is on."""
    fx, fy = p
    off = 0.12 * ((k + 1) // 2) * (1 if k % 2 else -1)
    if fx <= 0.01 or fx >= 0.99:
        return (fx, round(min(0.95, max(0.05, fy + off)), 3))
    return (round(min(0.95, max(0.05, fx + off)), 3), fy)


def place_nozzles(sym: dict, spec: dict, comps: list, legacy: bool = False, rule_15_12: bool = False) -> list:
    """Where the nozzles of an object start on its symbol: [(component, (fx, fy))], fractions of width and height.
    0.13.19: 'roles' of the symbol ({role: [fx, fy]}, from the symbol review sheet) decides first; then the symbol's own
    services when the role matches one, then a free service, then spread on the left (in) or right (out) side.
    0.15.12: a second nozzle of the same role goes next to the first one; an outlet whose role the symbol does not know goes
    next to the main outlet of the symbol (or along the bottom). `legacy` = the rule before, to tell a nozzle moved by hand.
    0.15.13: along the bottom only on a vessel or machine with places of its own; on an in-line item (valve, flowmeter, sight
    glass…) or a symbol without places the outlet goes on the right side again, as before 0.15.12 (a check valve had its outlet
    at the bottom). `rule_15_12` = the bottom of 0.15.12 everywhere, to tell a nozzle the program put there."""
    roles = spec.get("roles") or {}
    services = {s[0]: (s[1], s[2]) for s in spec.get("nozzles", [])}
    free = [s for s in spec.get("nozzles", [])]
    placed, used = [], set()
    first, dup = {}, {}
    for c in comps:
        role = c["role"] or ""
        svc = sym["role_service"].get(role, "")
        pos = services.get(svc)
        if role in roles and role not in used:
            pos = tuple(roles[role])
            used.add(role)
            free = [f for f in free if f[0] != svc]
        elif pos and svc in [f[0] for f in free]:
            free = [f for f in free if f[0] != svc]
        elif not legacy and role and role in first:
            key = tuple(first[role])                     # one count per place: duplicates and strangers do not overlap
            dup[key] = dup.get(key, 0) + 1
            pos = _beside(first[role], dup[key])
        elif free and not roles:
            pos = (free[0][1], free[0][2]); free = free[1:]
        else:
            pos = None
        if pos is not None and role and role not in first:
            first[role] = pos
        placed.append((c, pos))
    if not legacy:
        main = next((tuple(roles[r]) for r in MAIN_OUT_ROLES if r in roles), None) or \
            next((services[s] for s in MAIN_OUT_SERVICES if s in services), None)
        rest = [i for i, (c, pos) in enumerate(placed) if pos is None and c["direction"] == "out"]
        for j, i in enumerate(rest):
            if main is not None:
                key = tuple(main)
                dup[key] = dup.get(key, 0) + 1
                placed[i] = (placed[i][0], _beside(main, dup[key]))
            elif rule_15_12 or not (spec.get("inline") or spec.get("fitting") or not (roles or services)):
                placed[i] = (placed[i][0], (round(0.15 + 0.7 * (j + 0.5) / len(rest), 3), 1))
    for side in ("in", "out"):
        rest = [i for i, (c, pos) in enumerate(placed) if pos is None and ("out" if c["direction"] == "out" else "in") == side]
        for j, i in enumerate(rest):
            placed[i] = (placed[i][0], (0 if side == "in" else 1, round(0.15 + 0.7 * (j + 0.5) / len(rest), 3)))
    return placed


NO_TAG_TEXT = ("CAP", "TEE", "RED")     # classes drawn without their tag text (the tag stays in the tooltip and the lists); 0.16.43: RED too
REDUCER_TEXT_FONT = 5                    # 0.16.43 (point 95): the small text of the two sizes of a reducer, '80x50', on its own layer


NOZZLE_TEXT_FONT = 5                    # 0.15.46: the size of the font of the nozzle descriptions


def nozzle_text_default(side: str, tw: float, th: float, ns: float) -> tuple:
    """0.15.56 (point 53): the place by default of the description of a nozzle against the corner of the nozzle, and its
    alignment, for a box `tw` x `th`: on the left of a nozzle on the left of its symbol (aligned right, the right edge 2 px from
    the nozzle), on the right of the others, above a nozzle at the top, under one at the bottom."""
    if side == "left":
        return (-tw - 2, (ns - th) / 2), "right"
    if side == "right":
        return (ns + 2, (ns - th) / 2), "left"
    if side == "top":
        return (ns + 2, -th - 1), "left"
    return (ns + 2, ns + 1), "left"


def nozzle_text_kept(rel: tuple, was: tuple, default: tuple, tw: float, th: float, ns: float) -> tuple:
    """0.15.56 (point 53): the place of a nozzle description drawn before in a box of width was[0] aligned was[1]: still at a
    place by default of that box (any side: the nozzle may have gone to another side) -> the place by default of now; moved by
    hand -> kept, the box taking the new width from the side of its alignment (aligned right: the right edge stays)."""
    pw, palign = was
    for side in ("left", "right", "top", "bottom"):
        d = nozzle_text_default(side, pw, th, ns)[0]
        if abs(rel[0] - d[0]) < 0.6 and abs(rel[1] - d[1]) < 0.6:
            return default
    if palign == "right":
        return (rel[0] + pw - tw, rel[1])
    if palign == "center":
        return (rel[0] + (pw - tw) / 2, rel[1])
    return rel


def symbol_spec(sym: dict, cls: str, attrs: dict) -> dict | None:
    """Symbol spec of a class in symbols.json: the default, or the variant named by the attribute 'symbol' / matched by 'type'
    (0.13.20: symbol, type, valve_type, actuator_type). None: a bubble, or a class without a symbol. 0.15.16: a function of its
    own, so that the preview of the dashboard draws what Generate draws."""
    classes = sym["classes"]
    entry = classes.get(cls)
    if entry and entry.get("alias"):
        entry = classes.get(entry["alias"])
    if not entry or entry.get("bubble"):
        return None
    spec = {k: entry[k] for k in ("symbol", "style", "size", "old_sizes", "nozzles", "roles", "inline", "fitting") if k in entry}
    spec["cls"] = cls                                    # 0.15.34: the category of its factor of size (look.category)
    if classes.get(cls, {}).get("alias"):
        spec["base"] = classes[cls]["alias"]
    want = symbol_words(attrs or {})                    # 0.17.6 (issue #59): else the kind of the machine (pump_type…)
    chosen = next((name for name in entry.get("variants", {}) if want and name in want), "")
    if (attrs or {}).get("_agitator"):
        want = " ".join(want.replace("agitated", " ").split())
        if entry.get("agitator_object"):                 # 0.15.121: RX — its symbol draws the agitator: with an AG object, the variant without it
            want = entry["agitator_object"].get(chosen, want)
    for name, var in entry.get("variants", {}).items():
        if want and name in want:
            spec.update(var)
            spec["symbol"] = f"{entry['symbol'].split('.')[0]}.{name}"
            spec["variant"] = name
            break
    return spec


def reducer_dns(db, sid: int) -> tuple | None:
    """0.16.43 (issue #27): (DN on the first nozzle, DN on the second) of a reducer — the DN of the line on each nozzle, else the size of
    the nozzle; None for a side with neither. The first is the inlet, drawn on the large end of the symbol."""
    comps = db.rows("SELECT co.id, co.name, co.role FROM component co WHERE co.sub_equipment_id = ? AND co.kind = 'nozzle' "
                    "ORDER BY (co.role IS 'inlet') DESC, (co.role IS 'outlet') DESC, co.id", (sid,))       # the inlet sits on the large end
    if len(comps) < 2:
        return None
    out = []
    for c in comps[:2]:
        dn = db.scalar("SELECT dn FROM line WHERE status = 'active' AND dn IS NOT NULL AND ((from_sub_equipment_id = ? AND from_nozzle = ?) "
                       "OR (to_sub_equipment_id = ? AND to_nozzle = ?)) LIMIT 1", (sid, c["name"], sid, c["name"]))
        if dn is None:
            v = db.scalar("SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = ? AND key = 'size'", (c["id"],))
            try:
                dn = float(str(v).replace("DN", "").strip()) if v not in (None, "") else None
            except ValueError:
                dn = None
        out.append(float(dn) if dn is not None else None)
    return tuple(out)


def symbol_style(sym: dict, spec: dict, instrument: bool, flip: tuple = (False, False)) -> str:
    """The draw.io style of a symbol (0.15.16: shared with the preview of the dashboard)."""
    style = sym["style_common"] + spec["style"] + ";" + sym["label_below"]
    style += ("flipH=1;" if flip[0] else "") + ("flipV=1;" if flip[1] else "")
    if instrument:                                   # 0.14.6.1: an instrument with a symbol of its own (FE in line…): its colour
        c = sym.get("instrument_color", colors.DEFAULT)
        style += f"strokeColor={c};fontColor={c};"
    return style


SHIFT_TOLERANCE = 0.5      # px, 0.16.30 (issue #26): two shifts of the ends of an edge closer than this are the same shift; one below it is none


def _no_jitter(d):
    """A shift of an end (dx, dy) with what is below SHIFT_TOLERANCE taken as zero: the block offset is written with one decimal in the
    drawing, so an instance block moves by a few hundredths at every Generate — that is no move, and the waypoints must not creep.
    None (shift not known) stays None."""
    if d is None:
        return None
    return tuple(0.0 if abs(v) < SHIFT_TOLERANCE else v for v in d)


def _blocks_text(offsets: dict) -> str:
    return ";".join(f"{eid}:{dx:.1f},{dy:.1f}" for eid, (dx, dy) in sorted(offsets.items()))


def _blocks_parse(text: str) -> dict:
    out = {}
    for item in (text or "").split(";"):
        try:
            eid, xy = item.split(":")
            dx, dy = xy.split(",")
            out[int(eid)] = (float(dx), float(dy))
        except ValueError:
            continue
    return out


PROGRAM_ENDS = ((0.0, 0.5), (1.0, 0.5), (0.5, 0.0), (0.5, 1.0))     # 0.17.3: where the program ends a line on a connector


def line_end(style: str | None, which: str):
    """0.17.3: the point of a shape an edge is fixed to ('exit' or 'entry' of its style, fractions of the box); None: a floating end."""
    m = [re.search(rf"(?:^|;){which}{a}=(-?[0-9.]+)", style or "") for a in "XY"]
    return (float(m[0][1]), float(m[1][1])) if all(m) else None


CONNECTORS = ("offpage", "offpage_signal", "terminal")     # 0.16.8: the arrows whose way round follows the flow


def data_sig(attrs: dict) -> str:
    """0.15.46 (point 48): a short fingerprint of the data fields of a shape (DATA_KEYS) as written: a field changed in draw.io is told."""
    text = json.dumps({k: str(attrs.get(k)) for k in DATA_KEYS if attrs.get(k) not in (None, "")}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


def data_attrs(values: dict) -> dict:
    """0.15.46: the data fields that have a value (no empty ones), with their fingerprint p15_data."""
    out = {k: str(values[k]) for k in DATA_KEYS if values.get(k) not in (None, "")}
    out["p15_data"] = data_sig(out)
    return out


def tip_text(lines) -> str:
    """0.15.46: the tooltip of a shape — one line per datum that is there (no '?'); draw.io shows it as HTML."""
    return "\n".join(html.escape(str(x)) for x in lines if x not in (None, ""))


def _overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


class PIDRenderer(NewPlaces, Relayout):
    def __init__(self, db: ProjectDB):
        self.db = db
        self.history, self.history_why = None, ""        # 0.15.33: the version of the drawing kept before it was rewritten
        self.started_from = None                         # 0.15.33: the drawing was missing: started from its newest version
        self._init_newplace()                            # 0.15.30 (point 18): where a new object is born
        self._init_relayout()                            # 0.15.48 (point 49a): the order along a line changed
        from . import look as lookm                      # 0.15.31 (point 22): the look of the project (tab Settings)
        self.look = lookm.look(db.config)
        self.sym = lookm.apply(json.loads(colors.SYMBOLS_FILE.read_text(encoding="utf-8")), self.look)     # @instrument -> its colour
        self.prev_scale = {}      # 0.15.31: cell id of a symbol -> the factor it was drawn with (p15_scale)
        self.rescaled = {}        # 0.15.31: geometry id -> (rw, rh, old w, old h) of a symbol that followed a new factor
        self.cfg = sh.with_project(json.loads(sh.CONFIG_FILE.read_text(encoding="utf-8")), db.config)     # 0.14.3: the project's title block
        self.builder = sh.SheetBuilder(self.cfg)            # A3: legend and line list pages
        self.frame = self.builder.build()
        self.k = self.cfg["sheet"]["px_per_mm"]
        self._d = for_lang(doc_lang(db.config))
        self._builders = {}       # (format, typical?) -> (config, SheetBuilder, frame primitives)     (0.14.2)
        self.page_fmt = {}        # page id -> (format, typical?)
        self.prev = {}            # cell id -> (x, y, w, h) px, from the existing drawing
        self.prev_page = {}       # 0.14.2: cell id -> the page it was on
        self.prev_blocks = {}     # 0.14.2: page id -> {instance id: (dx, dy)} offsets of the instance blocks last time
        self.prev_edges = {}      # signal line id -> its mxGeometry (waypoints kept)
        self.prev_edge_target = {}   # 0.15.28: line piece id -> the cell it ended at (a tap removed: the pieces joined again)
        self.prev_drive = set()   # 0.15.11: ids of the drive links (machine - motor - VSD) of the previous drawing
        self.relayout_pages = set()   # 0.15.83 (point 68): pages laid out again from the topology (Reposition)
        from ..settings import first_layout
        self.auto_layout_new = first_layout(db.config) == "topology"   # 0.15.83: a page drawn for the first time too (Settings: or the grid)
        self.relayout_report = {}     # 0.15.83: page id -> {moved, fits, crossings_before, crossings_after}
        self.topology_geo = set()     # 0.15.83: geometry ids placed by Reposition (counted as placed automatically)
        self.prev_page_edges = {}     # 0.15.83: page id -> ids of the edges drawn on it last time
        self.prev_sym = {}        # 0.15.12: cell id of a symbol -> the symbol it was drawn with (another one: its nozzles start again)
        self.prev_flip = {}       # 0.15.13: cell id of a symbol -> (flipH, flipV) given to it in draw.io: kept
        self.prev_tsize = {}      # 0.17.3: text id -> (width, height) in the previous drawing
        self.prev_rs = {}         # 0.16.43: cell id of the sizes of a reducer -> its place against the corner of the symbol
        self.prev_rot = {}        # 0.16.45 (issue #2): cell id of a symbol -> the rotation given to it in draw.io (degrees): kept
        self.hand_flip = {}       # 0.16.8: connector or port id -> its way round, turned by hand in draw.io: kept
        self.hand_rot = {}        # 0.16.54: connector, battery limit or port id -> the rotation given to it in draw.io (degrees): kept
        self.prev_line_view = {}  # 0.16.8: line number -> {page id: {"geo": {tap id: rect}, "edges": {piece id: (geometry, target)}}}
        self.page_spec = {}       # 0.15.11: page id -> {sub_equipment id: symbol spec (None = bubble)}
        self.drives_drawn = self.drives_aligned = 0
        self.guests = {}                # 0.15.120: in-line object id -> the sheet of its line (its equipment is on another sheet)
        self.inline_moved = []          # 0.15.120: 'TAG → sheet' of the in-line objects moved there by this Generate
        from ..settings import caps_drawn
        self.caps = caps_drawn(db.config)                   # 0.15.12: 'hidden' (default) or 'symbol'
        self._capped = None                                # (host id, nozzle name) -> tag of the cap that closes it (caps hidden)
        self.prev_rel, self.typ_rel, self.prev_hidden = {}, {}, {}      # 0.15.1: texts of tag and name; hidden layers
        self.prev_tbox = {}            # 0.15.56 (point 53): width and alignment a nozzle description was drawn with
        self.typ_tw = {}               # 0.15.63 (point 59.2): width of a tag / name on the TYP page (its instances keep its centre)
        self.prev_pages = {}      # page id -> {"data": title-block data, "hand": [hand-drawn elements], "name"}   (0.10.15)
        self.prev_extra = []      # pages added by hand (whole <diagram>)
        self.hand = 0             # hand-drawn cells carried over
        self.dangling = []        # hand lines whose end object is gone
        self.removed = []         # 0.14.2: names of the sheets that no longer exist and had cells drawn by hand
        self.prev_typ = {}        # 0.15.7: page id of a typical page -> its whole <diagram> of the previous drawing
        self.kept_typ = []        # 0.15.7: codes of the typicals without instances whose page was kept as it was
        self.kept_pages = set()   # 0.15.7: their page ids (not carried over a second time)
        self.prev_nauto = {}      # 0.15.37: nozzle cell id -> (x, y) the program gave it at the last Generate (p15_auto)
        self.prev_nmoved = {}     # 0.17.3: nozzle cell id -> its mark (p15_moved: 1, or ai:x,y): moved on purpose, it stays where it is
        self.prev_ends = {}       # 0.17.3: (page id, edge id) -> {'exit'/'entry': (x, y)}: a line end put by hand on another side of a connector
        self.placed_prev = {}     # 0.17.2 (issue #39): symbol id -> (auto | ai | person, x, y) of the previous drawing (pid/placed.py)
        self.route_ends = {}      # 0.17.3: page id -> (p15_ends, p15_routes, the routes read) of a page the program laid out
        self.rerouted = {}        # 0.17.3: page id -> the lines and signals looked for again: their symbols were moved
        self.routes_prev = {}     # 0.17.2: edge id of a line or signal -> (auto | ai | person, waypoints)
        self.prev_nrole = {}      # 0.15.37: nozzle cell id -> its role in the drawing
        self.prev_layers = {}     # 0.15.46: page id -> the ids of the layers the drawing had (a layer new to it starts as HIDDEN_LAYERS says)
        self.data_edited = []     # 0.15.46: shapes whose data fields were changed in draw.io (not read back: the database is the master)
        self._role_names = None   # 0.15.46: role -> its readable name in the component catalog
        self.kept = self.placed = self.pages = 0
        self.lines_drawn = 0      # 0.11: line segments drawn
        self.instruments = set(db.catalog.get("instrument_codes", {}))
        self.page_objs = {}       # page id -> {sub_equipment id: (cell id, geometry id)}   (0.11: where every object is drawn)
        self.page_ports = {}      # page id -> {(instance id, port code): (cell id, geometry id)}
        self.page_info = {}       # page id -> (kind, record, DrawioPage)
        self._slots = {}          # (page id, left?) -> connectors placed on that margin
        self._taken = {}          # 0.14.2: page id -> {(x, y)} of the connectors and terminals of the last drawing on it
        self._signal_connectors = set()     # 0.13.14: off-page connectors of the signals already drawn
        self.styles = colors.resolve(json.loads((PKG_DIR / "line_styles.json").read_text(encoding="utf-8")), self.look["color"]["instrument"])
        self.legend = True        # 0.11.13: LEGEND and LINE LIST pages after the others
        self.line_list = True
        self.hand_geo = {}        # 0.11.13: waypoints of hand-drawn edges now registered as lines (drawn.registered)
        self.hand_drop = set()    # their ids: not carried over
        self.registered = 0
        self.page_taps = {}       # 0.13.1: page id -> {mounted sub_equipment id: (tap cell id, geometry id)}
        self.page_pos = {}        # 0.13.1: page id -> {sub_equipment id: (x, y, w, h)} — where a tap of a line starts, under its object
        self.taps_drawn = self.mounts_drawn = 0
        self.layout_codes = set()     # 0.17.3: the typicals whose layout came with them
        self.prev_measure = {}    # 0.17.3: page id -> (overlaps, {symbol id: place}) of a page asked for Reposition, before it
        self.layouts = 0          # cells / edges seeded from the layout layer of imported typicals
        self.typ_geo = {}         # 0.14.2: geometry id of a TYP page cell -> (x, y, w, h) as drawn this time
        self.cell_off = {}        # 0.14.2: page id -> {cell id: (dx, dy)} the cell is its TYP geometry moved by this
        self.cell_move = {}       # 0.14.2: page id -> {cell id: (dx, dy) | None} the cell moved by this since the last drawing
        self.block_off = {}       # 0.14.2: page id -> {instance id: (dx, dy)}
        self.fit = {}             # 0.14.2: page id -> {format, fits, needs}
        self.typ_geo_page = {}    # 0.14.2: geometry id of a TYP page cell -> that page
        self.plan = None

    # ------------------------------------------------------------ previous
    def _port_renames(self, root) -> int:
        """0.15.38: a port of a typical renamed in the dashboard (meta port_renamed:<CODE>, from 'renamed_ports' of the typical):
        the cells of the drawing that carry its old code — the port symbol of the TYP page and of each instance, the lines that end
        at it — take the new one, so that their places and waypoints are kept. Returns the number of attributes changed."""
        n = 0
        subs = []
        for r in self.db.rows("SELECT key, value FROM meta WHERE key LIKE 'port_renamed:%'"):
            code = r["key"].split(":", 1)[1]
            try:
                mp = json.loads(r["value"] or "{}")
            except ValueError:
                continue
            eids = [str(x["id"]) for x in self.db.rows("SELECT id FROM equipment WHERE typical_code = ?", (code,))]
            heads = [re.escape(f"t:{code}")] + [re.escape(f"i:{e}") for e in eids]
            for old, new in mp.items():
                subs.append((re.compile(r"((?:" + "|".join(heads) + r"):port:)" + re.escape(old) + r"(?=$|[>:])"), r"\g<1>" + new))
        if not subs:
            return 0
        for el in root.iter():
            for a in ("id", "source", "target", "parent"):
                v = el.get(a)
                if v and ":port:" in v:
                    w = v
                    for rx, rp in subs:
                        w = rx.sub(rp, w)
                    if w != v:
                        el.set(a, w)
                        n += 1
            if el.get("p15_type") == "port" and el.get("id") and el.get("p15_ref") != el.get("id").rsplit(":", 1)[-1]:
                el.set("p15_ref", el.get("id").rsplit(":", 1)[-1])
        return n

    def load_previous(self, path: Path):
        self.load_tree(ET.parse(path))

    def load_tree(self, tree: ET.ElementTree):
        """What a drawing says about the places, the routes and what was drawn by hand (0.17.3: also of a drawing not written yet)."""
        self._port_renames(tree.getroot())                       # 0.15.38: renamed ports keep their places
        from . import drawn
        reg = drawn.registered(self.db, tree.getroot())          # 0.11.13: hand lines that are lines of the database now
        self.hand_drop, self.hand_geo = reg["drop"], reg["geo"]
        text_raw = {}                                   # 0.15.8: text id -> (x, y, anchor x, anchor y, rel drawn)
        for diag in tree.getroot().iter("diagram"):
            root = diagram_root(diag)
            if root is None:
                continue
            pid = diag.get("id") or ""
            if not GENERATED_PAGE.match(pid):
                self.prev_extra.append(copy.deepcopy(diag))
                continue
            cell0 = root.find("./object[@id='0']")
            data = dict(cell0.attrib) if cell0 is not None else {}
            data.pop("id", None); data.pop("label", None)
            self.prev_blocks[pid] = _blocks_parse(data.get("p15_blocks", ""))
            if pid.startswith("typ-") and any((e.get("id") or "").startswith("t:") for e in root):
                self.prev_typ[pid] = copy.deepcopy(diag)           # 0.15.7: kept whole if the typical has no instance now
            hand = [copy.deepcopy(e) for e in root if not GENERATED_ID.match(e.get("id") or "") and self._parent(e) != "sheet"
                    and (e.get("id") or "") not in self.hand_drop]
            self.prev_pages[pid] = {"data": data, "hand": hand, "name": diag.get("name") or pid}
            self.prev_hidden[pid] = {c.get("id") for c in root.findall("mxCell") if c.get("id") in LAYER_IDS and c.get("visible") == "0"}
            self.prev_layers[pid] = {c.get("id") for c in root.findall("mxCell") if c.get("id") in LAYER_IDS}
            self.prev_line_edges[pid] = {c.get("id"): (c.get("source") or "", c.get("target") or "") for c in root.iter("mxCell")      # 0.15.30
                                         if c.get("edge") == "1" and (c.get("id") or "").startswith("l:")}
            if pid in self.relayout_pages:                          # 0.17.3: Reposition says what it changed
                from . import firstlayout
                self.prev_measure[pid] = firstlayout.state_of(root, diag, self.db.config)
            self.prev_page_edges[pid] = {c.get("id") for c in root.iter("mxCell") if c.get("edge") == "1" and c.get("id")}       # 0.15.83
            self._read_line_views(pid, root)
            for c in root.iter("mxCell"):                # 0.17.3: per page: the same line has a piece of the same id on its two sheets
                if c.get("edge") == "1" and (c.get("id") or "").startswith(("s:", "l:")):
                    self.prev_ends[pid, c.get("id")] = {k: v for k, v in ((k, line_end(c.get("style"), k)) for k in ("exit", "entry")) if v}
            self._read_flips(root)
            self._read_marks(pid, root)                  # 0.16.53: texts and lines, kept free by the new objects
            from . import placed as placed_mod            # 0.17.2 (issue #39): who placed each symbol and route
            syms_, routes_ = placed_mod.read_page(root)
            self.placed_prev.update(syms_)
            self.routes_prev.update(routes_)
            ends_ = placed_mod.ends_of(root)
            if ends_ is not None:
                self.route_ends[pid] = (ends_, placed_mod._routes_of(cell0), routes_)
            for obj in root.iter("object"):
                cid = obj.get("id") or ""
                if obj.get("p15_data") and obj.get("p15_data") != data_sig(dict(obj.attrib)):     # 0.15.46: data typed in draw.io
                    self.data_edited.append(obj.get("p15_ref") or cid)
                c = obj.find("mxCell")
                g = c.find("mxGeometry") if c is not None else None
                if g is None or c.get("vertex") != "1" or g.get("relative") == "1":
                    continue                       # relative = nozzle of 0.10.4 (not draggable): placed again
                if cid.startswith(("tg:", "nm:", "nd:", "rs:")):      # 0.15.1: where the text is against the corner of its symbol (0.15.46: of its nozzle)
                    try:
                        ax, ay = (float(v) for v in (obj.get("p15_anchor") or "").split(","))
                        rd = tuple(float(v) for v in obj.get("p15_rel").split(",")) if obj.get("p15_rel") else None
                        text_raw[cid] = (float(g.get("x", 0)), float(g.get("y", 0)), ax, ay, rd)
                        self.prev_tsize[cid] = (float(g.get("width", 0)), float(g.get("height", 0)))
                    except ValueError:
                        pass
                    if cid.startswith(("nd:", "tg:", "nm:")):  # 0.15.56 (point 53): the box it had (0.15.63: tags and names too)
                        try:
                            al = re.search(r"(?:^|;)align=(\w+)", c.get("style") or "")
                            self.prev_tbox[cid] = (float(g.get("width", 80)), al[1] if al else "left")
                        except ValueError:
                            pass
                    continue
                if cid.startswith(("o:", "i:", "t:", "x:", "b:", "xs:")) and c.get("parent") in DRAWN_LAYERS:
                    self.prev_page[cid] = pid
                    if cid.startswith(("x:", "b:", "xs:")):        # connectors kept where they are: a new one does not go on top
                        self._taken.setdefault(pid, set()).add((round(float(g.get("x", 0))), round(float(g.get("y", 0)))))
                if not cid.startswith(("o:", "t:", "b:", "x:", "xs:", "p:")):
                    continue
                if obj.get("p15_parked"):                  # 0.15.30: put in the parking by the program
                    self.prev_parked.add(cid)
                if obj.get("p15_scale"):                   # 0.15.31: the factor it was drawn with
                    try:
                        self.prev_scale[cid] = float(obj.get("p15_scale"))
                    except ValueError:
                        pass
                if obj.get("symbol"):
                    self.prev_sym[cid] = obj.get("symbol")
                    st = c.get("style") or ""
                    flip = ("flipH=1" in st, "flipV=1" in st)
                    if obj.get("p15_dnflip") == "1":          # 0.16.43 (issue #27): the mirror given for the DN is not a flip by hand
                        flip = (not flip[0], flip[1])
                    if any(flip):
                        self.prev_flip[cid] = flip
                    rot = ROTATION_RE.search(st)
                    if rot:                                    # 0.16.45 (issue #2, I-050): a turn given in draw.io is kept, like a flip
                        try:
                            deg = float(rot[1]) % 360
                        except ValueError:
                            deg = 0.0
                        if deg:
                            self.prev_rot[cid] = deg
                self.prev[cid] = (float(g.get("x", 0)), float(g.get("y", 0)), float(g.get("width", 0)), float(g.get("height", 0)))
                if obj.get("p15_type") == "nozzle":
                    self.prev_nrole[cid] = obj.get("role") or ""
                    if obj.get("p15_auto"):                # 0.15.37: where the program put it
                        try:
                            self.prev_nauto[cid] = tuple(float(v) for v in obj.get("p15_auto").split(","))[:2]
                        except ValueError:
                            pass
                    if obj.get("p15_moved"):
                        self.prev_nmoved[cid] = moved_by(obj.get("p15_moved"), self.prev[cid])
        for tid, (tx, ty, ax, ay, rd) in text_raw.items():      # 0.15.8: the place of a text against its symbol
            sym = self._anchor_prev(tid)
            if rd is None and sym is not None and tid.startswith("rs:"):     # 0.17.3: the sizes of a reducer had no p15_rel: by default above it
                tw, th = self.prev_tsize[tid]
                rd = (sym[2] / 2 - tw / 2, -th - 1)
            rel = (tx - ax, ty - ay)                     # its own move kept, and it follows its symbol wherever that went
            if rd is not None and sym is not None:
                sx, sy = sym[0] - ax, sym[1] - ay        # how far the symbol was moved in draw.io
                if abs(sx) > 0.5 or abs(sy) > 0.5:
                    if abs(tx - ax - rd[0]) < 0.5 and abs(ty - ay - rd[1]) < 0.5:
                        rel = rd                         # 0.15.44: the symbol moved alone: the text follows it
                    else:
                        # both moved: its own move added to the symbol's (a text nudged by hand, a symbol dragged alone), or its place
                        # against the symbol now (dragged with the symbol, then on) — the one that keeps the text nearer its symbol
                        here = (tx - sym[0], ty - sym[1])
                        if math.hypot(*here) < math.hypot(*rel):
                            rel = here
            if tid.startswith("rs:"):                    # 0.17.3: like a tag: it follows its reducer, moved alone or with it
                self.prev_rs[tid] = rel
            else:
                self.prev_rel[tid] = rel
        for c in tree.iter("mxCell"):
            if c.get("edge") == "1" and (c.get("id") or "").startswith(("s:", "l:", "m:", "d:")) and c.find("mxGeometry") is not None:
                self.prev_edges[c.get("id")] = copy.deepcopy(c.find("mxGeometry"))
                if (c.get("id") or "").startswith("l:"):
                    self.prev_edge_target[c.get("id")] = c.get("target") or ""
            if c.get("edge") == "1" and (c.get("id") or "").startswith("m:"):         # 0.15.49: where the link of a mounted object ended
                self.prev_mount_target[c.get("id")[2:]] = c.get("target") or ""
            if c.get("edge") == "1" and (c.get("id") or "").startswith("d:"):
                self.prev_drive.add(c.get("id"))
                if "orthogonalEdgeStyle" in (c.get("style") or ""):        # 0.15.14: drawn with the style that curled: started again
                    self.prev_edges.pop(c.get("id"), None)

    # ------------------------------------------------------------ 0.16.8: lines on two sheets, connectors the right way round
    def _read_line_views(self, pid: str, root) -> None:
        """A line between two sheets is drawn on both, its pieces and taps with the same ids: what the drawing had is kept by page."""
        def view(cid):
            return self.prev_line_view.setdefault(cid.split(":")[1], {}).setdefault(pid, {"geo": {}, "edges": {}})
        for o in root.iter("object"):
            cid, g = o.get("id") or "", o.find("mxCell/mxGeometry")
            if re.match(r"p:\d+:", cid) and g is not None:
                view(cid)["geo"][cid] = tuple(float(g.get(a, 0)) for a in ("x", "y", "width", "height"))
        for c in root.iter("mxCell"):
            cid, g = c.get("id") or "", c.find("mxGeometry")
            if c.get("edge") == "1" and re.match(r"l:\d+:", cid) and g is not None:
                view(cid)["edges"][cid] = (copy.deepcopy(g), c.get("target") or "")

    def _read_flips(self, root) -> None:
        """The connectors, terminals and ports turned by hand: their way round is not the one the program gave them (p15_flip; before
        0.16.8 it was not written, and what a line goes out to was always mirrored)."""
        targets = {c.get("target") for c in root.iter("mxCell") if c.get("edge") == "1"}
        for o in root.iter("object"):
            kind, cid, c = o.get("p15_type"), o.get("id") or "", o.find("mxCell")
            if kind not in CONNECTORS + ("port",) or c is None:
                continue
            st = c.get("style") or ""
            rot = ROTATION_RE.search(st)
            if rot:                                            # 0.16.54: a turn given in draw.io is kept, like on the symbols (0.16.45)
                try:
                    deg = float(rot[1]) % 360
                except ValueError:
                    deg = 0.0
                if deg:
                    self.hand_rot[cid] = deg
            now = ("flipH=1" in st) != ("direction=west" in st)
            if o.get("p15_flip") is not None:
                auto = o.get("p15_flip") == "1"
            else:
                auto = {"offpage": cid.endswith(":to"), "offpage_signal": cid.endswith(":out"), "terminal": cid in targets}.get(kind, False)
            if now != auto:
                self.hand_flip[cid] = now

    def _tap_prev(self, page_id: str, cid: str):
        """The place a tap had on this page (its line may be on two), else the only one known."""
        seen = self.prev_line_view.get(cid.split(":")[1], {}).get(page_id, {}).get("geo", {})
        return seen.get(cid) or self.prev.get(cid)

    def _line_view(self, page_id: str, l: dict) -> None:
        """What the previous drawing had of a line is what THIS page had of it: before 0.16.8 the page read last gave its waypoints
        and the places of its taps to the other one, at every Generate."""
        num = l["number4"]
        views = self.prev_line_view.get(num, {})
        across = self._end_page(l, "from") != self._end_page(l, "to") and None not in (self._end_page(l, "from"), self._end_page(l, "to"))
        if not views or (len(views) == 1 and (page_id in views or not across)):
            return
        for v in views.values():
            for cid in v["geo"]:
                self.prev.pop(cid, None)
            for eid in v["edges"]:
                self.prev_edges.pop(eid, None)
                self.prev_edge_target.pop(eid, None)
        mine = views.get(page_id)
        if mine is None:
            return

        def points(g):
            return [(p.get("x"), p.get("y")) for p in g.findall("./Array[@as='points']/mxPoint")]
        last = list(views)[-1]
        self.prev.update(mine["geo"])
        for eid, (g, target) in mine["edges"].items():
            other = views[last]["edges"].get(eid)
            if page_id != last and other and points(g) and points(g) == points(other[0]):      # copied from the other page: not its route
                continue
            self.prev_edges[eid], self.prev_edge_target[eid] = copy.deepcopy(g), target

    def _tap_here(self, page_id: str, l: dict, tp: dict, typ: bool) -> bool:
        """A tap of a line between two pages is drawn once: where its object is; an open one (or its object elsewhere) where the
        line starts."""
        ends = [self._typ_end_page(l, s) if typ else self._end_page(l, s) for s in ("from", "to")]
        pages = {p for p in ends if p}
        if len(pages) < 2:
            return True
        if tp["sid"]:
            role = self.db.scalar("SELECT role FROM sub_equipment WHERE id = ?", (tp["sid"],)) if typ else None
            home = shm.typ_page_id(l["typical"], self.plan.part_of_role(l["typical"], role)) if typ else self.plan.page_of_object(tp["sid"])
            if home in pages:
                return page_id == home
        return page_id == ends[0]

    def _orient_connectors(self, mxfile: ET.Element) -> None:
        """The arrow of a connector or of a battery limit points the way the line flows: away from what the line leaves, towards what
        it reaches; one joined to a port of an instance goes on in the direction of the port. Turned by hand in draw.io: kept."""
        for d in mxfile.iter("diagram"):
            root = diagram_root(d)
            if root is None:
                continue
            conns = [o for o in root.findall("object") if o.get("p15_type") in CONNECTORS]
            if not conns:
                continue
            cells, kinds, edges = {}, {}, {}
            for o in root:
                c = o if o.tag == "mxCell" else o.find("mxCell")
                if c is None:
                    continue
                cells[o.get("id")] = c
                kinds[o.get("id")] = o
                if c.get("edge") == "1":
                    for side in ("source", "target"):
                        if c.get(side):
                            edges.setdefault(c.get(side), []).append((c, side))

            def centre(cid):
                g = cells[cid].find("mxGeometry")
                if g is None:
                    return None
                x, y = float(g.get("width", 0)) / 2, float(g.get("height", 0)) / 2
                while cid in cells and cells[cid].find("mxGeometry") is not None:
                    x += float(cells[cid].find("mxGeometry").get("x", 0))
                    y += float(cells[cid].find("mxGeometry").get("y", 0))
                    cid = cells[cid].get("parent")
                return x, y

            def centre_x(cid):
                p = centre(cid)
                return None if p is None else p[0]
            for o in conns:
                cid, auto = o.get("id"), False
                c = cells[cid]
                if cid in edges:
                    for e_, side_ in edges[cid]:
                        self._stop_at_the_edge(d.get("id"), e_, side_, cid, cells, centre)
                    e, side = edges[cid][0]
                    far = e.get("source" if side == "target" else "target")
                    port = kinds.get(far)
                    if port is not None and port.get("p15_type") == "port" and port.get("direction") != "bidir":
                        auto = "flipH=1" in (cells[far].get("style") or "")
                    else:
                        way = [float(p.get("x", 0)) for p in e.findall("./mxGeometry/Array[@as='points']/mxPoint")]
                        near = way[-1:] if side == "target" else way[:1]
                        if far in cells and centre_x(far) is not None:
                            near.append(centre_x(far))
                        x, half = centre_x(cid), float(c.find("mxGeometry").get("width", 0)) / 2
                        dx = next((n - x for n in near if abs(n - x) > half), 0.0)
                        auto = dx > 0 if side == "target" else dx < 0
                o.set("p15_flip", "1" if auto else "0")
                c.set("style", (c.get("style") or "") + ("flipH=1;" if self.hand_flip.get(cid, auto) else ""))

    def _grey_existing(self, mxfile: ET.Element) -> None:
        """0.16.57 (issue #31): what is already on site in the colour of the existing objects (Settings, grey by default) — the symbols
        of the existing items with their nozzles and texts, the pieces of the existing lines — and the text EXISTING above an existing
        object (not on instruments, fittings, caps). Nothing moves: only colours, and a text on the layer Names placed from its symbol."""
        from . import look as lookm
        old = self.db.existing()
        self.existing_drawn = False
        if not old["items"] and not old["lines"]:
            return
        grey = self.look["color"].get("existing", "#9aa0a6")
        lines = {f"{n:04d}" for n in old["lines"]}

        def paint(c, font=True):
            st = lookm.style_set(c.get("style") or "", "strokeColor", grey)
            c.set("style", lookm.style_set(st, "fontColor", grey) if font else st)
        for d in mxfile.iter("diagram"):
            root = diagram_root(d)
            if root is None:
                continue
            cells = {}
            for o in root:
                if o.get("id"):
                    cells[o.get("id")] = o
            mine = {}                                            # symbol cell id -> tag, for the existing items on this page
            for cid, o in cells.items():
                if o.tag == "object" and o.get("p15_type") == "sub_equipment" and o.get("p15_ref") in old["items"]:
                    mine[cid] = o.get("p15_ref")
            for cid, o in cells.items():
                c = o if o.tag == "mxCell" else o.find("mxCell")
                if c is None:
                    continue
                if cid in mine or (cid.rsplit(":", 1)[0] in mine and o.get("p15_type") == "nozzle"):
                    paint(c)
                    self.existing_drawn = True
                elif o.tag == "object" and o.get("p15_type") == "label" and o.get("p15_ref") in old["items"]:
                    c.set("style", lookm.style_set(c.get("style") or "", "fontColor", grey))
                elif c.get("edge") == "1" and cid.startswith("l:") and cid.split(":")[1] in lines:
                    paint(c)
                    self.existing_drawn = True
            covered = self._existing_covered(set(mine.values()))       # 0.17.6 (issue #52): one EXISTING per drive train and host
            taken, paths = self._page_obstacles(cells)
            for cid, tag in mine.items():                        # the text EXISTING beside the symbol, where nothing is drawn
                o = cells[cid]
                if tag in covered:
                    continue
                cls = o.get("pid_class") or self.db.scalar("SELECT class_code FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE t.tag15p = ?", (tag,))
                if cls in NO_TAG_TEXT or self.is_instrument(cls or "") or (self.symbol(cls, {}) or {}).get("fitting"):
                    continue
                g = o.find("mxCell/mxGeometry")
                if g is None or o.find("mxCell").get("parent") not in DRAWN_LAYERS:
                    continue
                x, y, w, h = (float(g.get(a, 0)) for a in ("x", "y", "width", "height"))
                word = self._d("EXISTING")
                tw = max(30.0, textsize.text_width(word, 7, True) + 4)
                spots = [(x + w / 2 - tw / 2, y - 12), (x + w / 2 - tw / 2, y + h + 2), (x + w + 3, y + h / 2 - 5), (x - tw - 3, y + h / 2 - 5)]
                free = next((r for r in ((sx, sy, tw, 10) for sx, sy in spots) if not self._hits(r, taken, paths)), None)
                if free is None:                                 # no free place: in the name of the object
                    nm = cells.get(f"nm:{cid}")
                    if nm is not None and nm.get("value") is not None:
                        nm.set("value", nm.get("value") + " · " + html.escape(word))
                        continue
                    free = (x + w / 2 - tw / 2, y - 12, tw, 10)
                taken.append(free)
                ex = ET.SubElement(root, "mxCell", id=f"ex:{cid}", value=html.escape(word), vertex="1", parent="names",
                                   style=f"text;html=1;align=center;verticalAlign=middle;fontSize=7;fontStyle=1;fontColor={grey};")
                ET.SubElement(ex, "mxGeometry", x=f"{free[0]:.1f}", y=f"{free[1]:.1f}", width=f"{tw:.1f}", height="10", **{"as": "geometry"})

    def _existing_covered(self, tags: set) -> set:
        """0.17.6 (issue #52): the existing objects whose EXISTING another one says — a motor or a drive whose machine (at the end of the
        chain) is existing too, an object mounted on an existing host."""
        rows = self.db.rows("SELECT t.tag15p, dt.tag15p AS drives, ht.tag15p AS host FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                            "LEFT JOIN v_tag dt ON dt.sub_equipment_id = se.drives_id LEFT JOIN v_tag ht ON ht.sub_equipment_id = se.mounted_on_id "
                            "WHERE se.status = 'active'")
        drives = {r["tag15p"]: r["drives"] for r in rows if r["drives"]}
        host = {r["tag15p"]: r["host"] for r in rows if r["host"]}
        out = set()
        for t in tags:
            seen, cur = {t}, t
            while drives.get(cur) and drives[cur] not in seen:
                cur = drives[cur]
                seen.add(cur)
            if (cur != t and cur in tags) or host.get(cur) in tags:
                out.add(t)
        return out

    @staticmethod
    def _page_obstacles(cells: dict) -> tuple[list, list]:
        """0.17.6 (issue #52): what is drawn on a page — the boxes of the symbols, nozzles and texts (absolute) and the lines as polylines."""
        from .newplace import obj_of
        boxes, paths, abspos = [], [], {}

        def pos(cid, depth=0):
            if cid in abspos:
                return abspos[cid]
            o = cells.get(cid)
            c = None if o is None else (o if o.tag == "mxCell" else o.find("mxCell"))
            g = None if c is None else c.find("mxGeometry")
            if g is None or c.get("vertex") != "1" or depth > 5:
                return None
            try:
                x, y, w, h = (float(g.get(a, 0)) for a in ("x", "y", "width", "height"))
            except ValueError:
                return None
            par = c.get("parent")
            if g.get("relative") == "1":
                return None
            if par in cells and par not in LAYER_IDS:
                base = pos(par, depth + 1)
                if base is not None:
                    x, y = x + base[0], y + base[1]
            abspos[cid] = (x, y, w, h)
            return abspos[cid]
        for cid, o in cells.items():
            c = o if o.tag == "mxCell" else o.find("mxCell")
            if c is None:
                continue
            if c.get("vertex") == "1" and c.get("parent") not in ("0", None) and cid not in LAYER_IDS and not cid.startswith(("pk:", "sheet", "sh")):
                r = pos(cid)
                if r and r[2] > 0 and r[3] > 0 and r[2] < 600 and r[3] < 400:
                    boxes.append(r)
            elif c.get("edge") == "1":
                g = c.find("mxGeometry")
                ends = []
                for side in ("source", "target"):
                    r = pos(c.get(side) or "") or pos(obj_of(c.get(side)))
                    q = g.find(f"./mxPoint[@as='{side}Point']") if g is not None else None
                    ends.append((r[0] + r[2] / 2, r[1] + r[3] / 2) if r else ((float(q.get("x", 0)), float(q.get("y", 0))) if q is not None else None))
                way = [(float(q.get("x", 0)), float(q.get("y", 0))) for q in g.findall("./Array[@as='points']/mxPoint")] if g is not None else []
                poly = ([ends[0]] if ends[0] else []) + way + ([ends[1]] if ends[1] else [])
                if len(poly) >= 2:
                    paths.append(poly)
        return boxes, paths

    @staticmethod
    def _hits(r, boxes, paths, gap: float = 2.0) -> bool:
        from .newplace import _rect_overlap, _seg_hits
        g = (r[0] - gap, r[1] - gap, r[2] + 2 * gap, r[3] + 2 * gap)
        return any(_rect_overlap(g, b) for b in boxes) or any(_seg_hits(p[i], p[i + 1], g) for p in paths for i in range(len(p) - 1))

    def _stop_at_the_edge(self, page_id: str, e, side: str, cid: str, cells: dict, centre) -> None:
        """0.17.3: a line or a signal ends on the edge of its connector, on the side it comes from, not at the centre across the text:
        the end is written in the style of the edge (exitX / entryX), again at every Generate. An end put by hand in draw.io on
        another point of the connector stays there; a connector turned by hand keeps its floating end."""
        which = "exit" if side == "source" else "entry"
        if not (e.get("id") or "").startswith(("s:", "l:")) or self.hand_rot.get(cid) or line_end(e.get("style"), which) is not None:
            return
        at = self.prev_ends.get((page_id, e.get("id")), {}).get(which)
        if at is None or at in PROGRAM_ENDS:
            box, mid = cells[cid].find("mxGeometry"), centre(cid)
            if box is None or mid is None:
                return
            near = [(float(p.get("x", 0)), float(p.get("y", 0))) for p in e.findall("./mxGeometry/Array[@as='points']/mxPoint")]
            near = near[:1] if side == "source" else near[-1:]
            far = e.get("target" if side == "source" else "source")
            if not near and far in cells and centre(far) is not None:
                near = [centre(far)]
            if not near:
                return
            dx, dy = near[0][0] - mid[0], near[0][1] - mid[1]
            if abs(dx) > float(box.get("width", 0)) / 2 or abs(dy) <= float(box.get("height", 0)) / 2:
                at = (1.0, 0.5) if dx > 0 else (0.0, 0.5)
            else:                                        # straight above or below it
                at = (0.5, 1.0) if dy > 0 else (0.5, 0.0)
        st = e.get("style") or ""
        e.set("style", st + ("" if not st or st.endswith(";") else ";") + f"{which}X={at[0]:g};{which}Y={at[1]:g};{which}Dx=0;{which}Dy=0;")

    def _keep_turns(self, mxfile: ET.Element) -> None:
        """0.16.54: a connector, a battery limit or a port turned in draw.io (Arrange › Rotate, or the rotation handle) keeps its turn at
        every Generate, as a symbol does (0.16.45). A port of an instance takes the turn of the port on the TYP page, as its flip does."""
        if not self.hand_rot:
            return
        typ_of = {cid: gid for here in self.page_ports.values() for cid, gid in here.values()}
        for d in mxfile.iter("diagram"):
            root = diagram_root(d)
            if root is None:
                continue
            for o in root.findall("object"):
                kind, cid, c = o.get("p15_type"), o.get("id") or "", o.find("mxCell")
                if kind not in CONNECTORS + ("port",) or c is None:
                    continue
                deg = self.hand_rot.get(typ_of.get(cid, cid)) if kind == "port" else self.hand_rot.get(cid)
                if not deg:
                    continue
                st = ROTATION_RE.sub("", c.get("style") or "")
                c.set("style", st + ("" if not st or st.endswith(";") else ";") + f"rotation={deg:g};")

    def _anchor_prev(self, tid: str):
        """The top-left corner, in the previous drawing, of what a text belongs to: its symbol (tg:, nm:) or, for the description
        of a nozzle (nd:, 0.15.46), the nozzle — the corner of its symbol plus its place inside it."""
        key = tid.split(":", 1)[1]
        if tid.startswith("nd:"):
            s, n = self.prev.get(key.rsplit(":", 1)[0]), self.prev.get(key)
            return (s[0] + n[0], s[1] + n[1]) if s and n else None
        return self.prev.get(key)

    # ------------------------------------------------------------- symbols
    def symbol(self, cls: str, attrs: dict) -> dict | None:
        """Symbol spec of a class: default variant, or the variant named by the attribute 'symbol' / matched by 'type'."""
        return symbol_spec(self.sym, cls, attrs)

    # ------------------------------------------------------------- formats
    def _fmt(self, fmt: str, typical: bool = False):
        key = (fmt, typical)
        if key not in self._builders:
            cfg = sh.config_for(self.cfg, fmt, typical)
            b = sh.SheetBuilder(cfg)
            self._builders[key] = (cfg, b, b.build())
        return self._builders[key]

    def _area(self, page_id: str):
        """Drawing area (mm) of a page: (x1, y1, x2, y2, reserved title-block corner)."""
        fmt = self.page_fmt.get(page_id)
        return (self._fmt(*fmt)[1] if fmt else self.builder).drawing_area()

    def _new_page(self, mxfile, page_id: str, name: str, fmt: str, typical: bool, data: dict) -> sh.DrawioPage:
        cfg, _b, frame = self._fmt(fmt, typical)
        page = sh.DrawioPage(mxfile, page_id, name, cfg["sheet"], data)
        page.frame(frame)
        self.page_fmt[page_id] = (fmt, typical)
        for c in page.root.findall("mxCell"):               # 0.15.1: a layer hidden in draw.io stays hidden
            if c.get("id") in self.prev_hidden.get(page_id, ()):
                c.set("visible", "0")
            elif c.get("id") in HIDDEN_LAYERS and c.get("id") in self.prev_layers.get(page_id, ()):
                c.attrib.pop("visible", None)               # 0.15.46: off by default (sheet.DrawioPage); turned on in draw.io, it stays on
        return page

    # --------------------------------------------------------------- pages
    LAST = ("fit", "parked_tags", "groups_parked", "lines_waiting", "lone_connectors", "page_info", "page_objs", "page_pos", "page_spec", "page_taps",
            "page_ports", "page_fmt", "typ_geo", "block_off", "taps_drawn", "mounts_drawn", "lines_drawn", "drives_drawn")

    def build(self) -> ET.Element:
        """The drawing. 0.17.3: a page drawn for the first time, or asked for Reposition, is then laid out as a P&ID is drawn by hand
        (firstlayout.py), and the drawing is made again with those places as if they had been there: first the pages of the typicals,
        then the sheets, so that the instance blocks follow. What this returns is what the next Generate finds and keeps."""
        mxfile = self._build_once()
        if self.relayout_pages:
            mxfile = self._first_layout(mxfile)
        return self._follow_symbols(mxfile)

    def _built_again(self, mxfile: ET.Element) -> ET.Element:
        """The drawing made again from this one, as the next Generate would."""
        again = PIDRenderer(self.db)
        again.legend, again.line_list, again.auto_layout_new = self.legend, self.line_list, False
        again.load_tree(ET.ElementTree(mxfile))
        mxfile = again._build_once()
        for k in self.LAST:
            if hasattr(again, k):
                setattr(self, k, getattr(again, k))
        return mxfile

    def _follow_symbols(self, mxfile: ET.Element) -> ET.Element:
        """0.17.3: a symbol moved in draw.io leaves the corners of its lines where they were. On the pages the program laid out, the routes
        of the program whose ends moved are looked for again round what is there; those of a person or of an AI stay."""
        from . import placed, router
        for d in mxfile.iter("diagram"):
            pid = d.get("id")
            if pid not in self.route_ends or pid in self.relayout_pages or pid in self.kept_pages:
                continue
            probe = diagram_root(copy.deepcopy(d))
            if probe is None or not placed.left_behind(probe, *self.route_ends[pid]):
                continue
            root = diagram_root(d)
            again = placed.left_behind(root, *self.route_ends[pid])
            page = router.PageGeometry(root)
            frame, corner = router.area_of(d, self.db.config)
            router.Router(page, frame, corner).run(again, keep=[e for e in page.edges if router.kind_of(e) != router.OTHER and e not in again])
            router.place_labels(page, frame, set(again))
            placed.set_placed(root, set(again), "auto")
            self.rerouted[pid] = again
        return self._built_again(mxfile) if self.rerouted else mxfile

    def _first_layout(self, mxfile: ET.Element) -> ET.Element:
        from . import firstlayout
        pages = {p for p in self.relayout_pages if not (self.relayout_report.get(p) or {}).get("failed")}
        for typical in (True, False):
            todo = [d for d in mxfile.iter("diagram") if d.get("id") in pages and bool(shm.typ_page(d.get("id"))) == typical]
            if not any([firstlayout.lay_page(self, d) for d in todo]):
                continue
            mxfile = self._built_again(mxfile)
        for d in mxfile.iter("diagram"):
            if d.get("id") in pages:
                firstlayout.report_page(self, d)
        return mxfile

    def _build_once(self) -> ET.Element:
        mxfile = ET.Element("mxfile", host="openpnid", type="device")
        p = self.db.rows("SELECT * FROM project")[0]
        self.project = p
        self.created_by = self._initials()
        self.plan = plan = shm.Plan(self.db)
        self.guests = plan.inline_guests()               # 0.15.120: in-line objects drawn on the sheet of their line
        for sid_, pid_ in sorted(self.guests.items()):
            tag_ = self.db.tag(sid_)
            if tag_ and self.prev_page.get(f"o:{tag_}") not in (None, pid_):      # drawn on the sheet of its equipment before: moved
                self.inline_moved.append(f"{tag_} → {plan.drawing_no(pid_)}")
                self.prev.pop(f"o:{tag_}", None)
                self.prev_page.pop(f"o:{tag_}", None)
        if self.auto_layout_new:                         # 0.15.83 (point 68): a page drawn for the first time is laid out from the topology
            for s_ in plan.sheets:
                if s_["id"] not in self.prev_pages:
                    self.relayout_pages.add(s_["id"])
            for t_ in self.db.rows("SELECT code FROM typical ORDER BY code"):
                if t_["code"] in self.layout_codes:      # 0.17.3: the layout imported with the typical is its first layout
                    continue
                for k_ in range(1, plan.n_parts(t_["code"]) + 1):
                    if shm.typ_page_id(t_["code"], k_) not in self.prev_pages and shm.typ_page_id(t_["code"], k_) not in self.prev_typ:
                        self.relayout_pages.add(shm.typ_page_id(t_["code"], k_))
        if self.relayout_pages:                          # 0.15.83 (point 68): Reposition — the places come from the topology
            from .reposition import apply as reposition_apply
            reposition_apply(self, plan)
        self._rows = self._line_rows()
        if self.prev_line_edges or self.prev_mount_target:
            self._relayout_plan(self._rows)              # 0.15.48 (point 49a): the order drawn against the order of the model
        typs = []
        for t in self.db.rows("SELECT * FROM typical ORDER BY code"):
            for k in range(1, plan.n_parts(t["code"]) + 1):
                typs.append((t, k))
        order = [s["id"] for s in plan.sheets] + [shm.typ_page_id(t["code"], k) for t, k in typs]
        from . import extras
        n_ll = extras.line_pages_needed(self) if self.line_list else 0
        gone = [pid for pid, v in self.prev_pages.items() if pid not in order and v["hand"] and not pid.startswith(("leg-", "lst-"))]
        self.total = len(order) + (1 if self.legend else 0) + n_ll + len(self.prev_extra) + len(gone)
        number = {pid: i for i, pid in enumerate(order, start=1)}
        for t, k in typs:                                   # the typical pages first: the instance blocks follow their layout
            self._page_typical(mxfile, t, k, number[shm.typ_page_id(t["code"], k)])
            self.pages += 1
        for s in plan.sheets:
            self._page_sheet(mxfile, s, number[s["id"]])
            self.pages += 1
        pos = {pid: i for i, pid in enumerate(order)}       # the pages in their order: sheets, then the typicals
        diags = sorted(mxfile.findall("diagram"), key=lambda d: pos.get(d.get("id"), len(pos)))
        for d in mxfile.findall("diagram"):
            mxfile.remove(d)
        mxfile.extend(diags)
        self._lines(mxfile)
        self._mounts()
        self._orient_connectors(mxfile)                          # 0.16.8
        self._keep_turns(mxfile)                                 # 0.16.54
        self._grey_existing(mxfile)                              # 0.16.57 (issue #31)
        for _pid, (_kind, _rec, page) in list(self.page_info.items()):      # 0.15.30: the frame of the parking where something is parked
            self._parking_frame(page)
        from . import placed as placed_mod
        for d in mxfile.findall("diagram"):                     # 0.15.82 (point 67): the drive trains move together in draw.io
            r_ = d.find("./mxGraphModel/root")
            if r_ is not None:
                if d.get("id") not in self.kept_pages:          # 0.17.2 (issue #39): who placed what, on the geometry of the page
                    placed_mod.mark_page(r_, self.placed_prev, self.routes_prev)
                    if d.get("id") in self.route_ends:
                        placed_mod.write_ends(r_, self.route_ends[d.get("id")][2])
                group_chains(r_)
        n = len(order)
        if self.legend:                                          # 0.11.13
            extras.legend_page(self, mxfile, n + 1)
            self.pages += 1
            n += 1
        if self.line_list:
            self.pages += len(extras.line_list_pages(self, mxfile, n + 1))
        self._carry_over(mxfile)
        self._removed_pages(mxfile, gone)
        self._connector_zones(mxfile)
        self._fit_connectors(mxfile)
        self._fit_title_blocks(mxfile)
        self._fit(mxfile)
        return mxfile

    ARROW = (7.0, 6.5, 6.0, 5.5, 5.0, 4.5, 4.0)       # 0.17.3: the sizes of the text of a connector

    def _fit_connectors(self, mxfile: ET.Element) -> None:
        """0.17.3: the text of a sheet connector or of a battery limit stays inside its arrow. A new one is as large as its text needs, up to
        120 x 40 px; one that is in the drawing keeps its size and its text gets smaller."""
        def inner(w):
            return w * 0.74 - 6                          # between the notch and the point of the arrow
        for d in mxfile.iter("diagram"):
            root = d.find("./mxGraphModel/root")
            if root is None or d.get("id") in self.kept_pages:
                continue
            width = float(d.find("mxGraphModel").get("pageWidth") or 0)
            for o in root.findall("object"):
                c = o.find("mxCell")
                g = c.find("mxGeometry") if c is not None else None
                if o.get("p15_type") not in CONNECTORS or g is None:
                    continue
                parts = [(html.unescape(re.sub(r"<[^>]+>", "", x)).strip(), "<b>" in x) for x in re.split(r"<br\s*/?>", o.get("label") or "")]
                parts = [x for x in parts if x[0]]
                w, h = float(g.get("width", 72)), float(g.get("height", 24))
                if o.get("id") not in self.prev:
                    for nw, nh in ((w, h), (84, 26), (96, 28), (108, 30), (120, 32), (120, 40)):
                        if nw >= w and nh >= h and textsize.fitting_size(parts, inner(nw), nh - 2, self.ARROW[:1])[1]:
                            break
                    x = float(g.get("x", 0))
                    if x + w / 2 > width / 2:
                        g.set("x", f"{x + w - nw:.1f}")
                    g.set("y", f"{float(g.get('y', 0)) + (h - nh) / 2:.1f}")
                    g.set("width", f"{nw:.1f}")
                    g.set("height", f"{nh:.1f}")
                    w, h = nw, nh
                size = textsize.fitting_size(parts, inner(w), h - 1, self.ARROW)[0]
                st = re.sub(r"spacing(Left|Right)=[0-9.]+;?", "", c.get("style") or "")
                st = re.sub(r"(^|;)fontSize=[0-9.]+", rf"\g<1>fontSize={size:g}", st)
                side = (w - inner(w)) / 2
                c.set("style", st + ("" if st.endswith(";") else ";") + f"spacingLeft={side:.0f};spacingRight={side:.0f};")

    def _fit_title_blocks(self, mxfile: ET.Element) -> None:
        """0.17.3: a long title, project or client name is not cut by its box in the title block: smaller, or on two lines."""
        for d in mxfile.iter("diagram"):
            root = d.find("./mxGraphModel/root")
            cell0 = root.find("./object[@id='0']") if root is not None else None
            if cell0 is None or d.get("id") in self.kept_pages:
                continue
            for o in root.findall("UserObject"):
                keys = re.findall(r"%(\w+)%", o.get("label") or "")
                c = o.find("mxCell")
                g = c.find("mxGeometry") if c is not None else None
                if g is None or not keys or any(cell0.get(k) is None for k in keys):
                    continue
                text = re.sub(r"%(\w+)%", lambda m: cell0.get(m[1]), o.get("label"))
                st = c.get("style") or ""
                m = re.search(r"fontSize=([0-9.]+)", st)
                size, bold = float(m[1]) if m else 8.0, "fontStyle=1" in st
                w, h = float(g.get("width")), float(g.get("height"))
                if textsize.text_width(text, size, bold) <= w:
                    continue
                sizes = [size - 0.5 * k for k in range(int((size - 4) * 2) + 1)]
                one = next((s for s in sizes if textsize.text_width(text, s, bold) <= w), sizes[-1])
                two, n = textsize.fitting_size([(text, bold)], w, h, sizes, 1.15)
                best = two if n and two > one else one
                st = re.sub(r"fontSize=[0-9.]+", f"fontSize={best:g}", st)
                c.set("style", st.replace("whiteSpace=nowrap", "whiteSpace=wrap") if n and two > one else st)

    def _connector_zones(self, mxfile: ET.Element):
        """0.15.104: an off-page connector says the zone of the frame where its partner is, on the sheet it names: '→ <drawing no>
        (C4)' (a signal: its unit, then '<drawing no> (C4)'). The partner of the connector of a line is the connector of the other end of the same line on that sheet; for a
        signal, the object at its other end. A partner not drawn (its object in the parking) leaves the drawing number alone; a
        connector whose partner is missing on the sheet it names is kept for the Check (meta pid_lone_connectors)."""
        geo, fmt_of = {}, {}
        for d in mxfile.iter("diagram"):
            pid = d.get("id") or ""
            root = d.find("./mxGraphModel/root")
            if root is None or pid not in self.page_fmt:
                continue
            fmt_of[pid] = self.page_fmt[pid]
            for o in root:
                c = o if o.tag == "mxCell" else o.find("mxCell")
                g = c.find("mxGeometry") if c is not None else None
                if g is not None and o.get("id"):
                    geo[(pid, o.get("id"))] = tuple(float(g.get(a, 0)) for a in ("x", "y", "width", "height"))
        self.lone_connectors = []
        for d in mxfile.iter("diagram"):
            pid = d.get("id") or ""
            root = d.find("./mxGraphModel/root")
            if root is None:
                continue
            for o in root.findall("object"):
                kind, oid, other = o.get("p15_type"), o.get("id") or "", o.get("to_page") or ""
                if kind not in ("offpage", "offpage_signal") or not other or other not in fmt_of:
                    continue
                if kind == "offpage":
                    head, _sep, side = oid.rpartition(":")
                    mate = f"{head}:{'to' if side == 'from' else 'from'}"
                else:
                    mate = f"o:{o.get('p15_ref')}"
                g = geo.get((other, mate))
                zone = ""
                if g is not None:
                    zone = self._fmt(*fmt_of[other])[1].zone_of((g[0] + g[2] / 2) / self.k, (g[1] + g[3] / 2) / self.k)
                elif kind == "offpage" and o.get("p15_ref") not in set(map(str, self.lines_waiting)):
                    self.lone_connectors.append(f"{o.get('p15_ref')}@{self.plan.drawing_no(pid)}>{o.get('drawing_no')}")
                dno = html.escape(o.get("drawing_no") or "")
                label = o.get("label") or ""
                if zone and dno and kind == "offpage" and label.endswith(dno):
                    o.set("label", f"{label} ({zone})")
                elif zone and dno and kind == "offpage_signal":       # the unit stays; the sheet and the zone under it
                    o.set("label", f"{label}<br>{dno} ({zone})")
                if zone:
                    o.set("zone", zone)
                else:
                    o.attrib.pop("zone", None)

    # ------------------------------------------------------------ by hand
    @staticmethod
    def _parent(e: ET.Element) -> str | None:
        c = e if e.tag == "mxCell" else e.find("mxCell")
        return c.get("parent") if c is not None else None

    def _carry_over(self, mxfile: ET.Element):
        """0.10.15: title-block data typed in draw.io, hand-drawn cells and hand-added pages of the previous drawing."""
        for diag in mxfile.iter("diagram"):
            prev = self.prev_pages.get(diag.get("id"))
            if not prev or diag.get("id") in self.kept_pages:     # 0.15.7: a kept page has its hand cells already
                continue
            root = diag.find("./mxGraphModel/root")
            cell0 = root.find("./object[@id='0']")
            auto = self._auto_before(prev["data"])
            for k, v in prev["data"].items():
                if k in AUTO_FIELDS and (auto is None or v == auto.get(k)):
                    continue                       # 0.14.3: still what the program wrote: the new value (Settings, tab Sheets) goes in
                if k not in DB_FIELDS and v not in (None, "") and not (k == "created_by" and self.created_by):
                    cell0.set(k, v)                # created_by: the RASCI (R of the deliverable pid) wins when it is set
            self._append_hand(diag, root, prev["hand"])
        mxfile.extend(self.prev_extra)

    def _auto_before(self, data: dict) -> dict | None:
        """What the program wrote last time in the automatic fields of a page (p15_auto). A drawing of before 0.14.3 has no record:
        a field still at the value of the package (rev 0, PRELIMINARY, the legal owner of 15P) or the title is taken as the
        program's; any other value of those fields was typed in draw.io (None for that key = keep)."""
        raw = data.get("p15_auto")
        if raw:
            try:
                return json.loads(raw)
            except ValueError:
                return None
        pkg = json.loads(sh.CONFIG_FILE.read_text(encoding="utf-8"))["defaults"]
        return {"title": data.get("title"), "rev": "0", "legal_owner": pkg.get("legal_owner"), "doc_status": pkg.get("doc_status")}

    def _append_hand(self, diag, root, hand: list):
        ids = {e.get("id") for e in root}
        ids |= {e.get("id") for e in hand}
        for e in hand:
            c = e if e.tag == "mxCell" else e.find("mxCell")
            if c is not None:
                if c.get("parent") and c.get("parent") not in ids:     # its group / object is gone: onto the Notes layer
                    c.set("parent", "notes")
                from .notes import is_ai_note
                if c.get("parent") in LAYER_IDS and is_ai_note(e):     # 0.17.2 (issue #43): a note for the AI, on its layer (not printed)
                    c.set("parent", "ai_notes")
                for end in ("source", "target"):
                    if c.get(end) and c.get(end) not in ids:
                        self.dangling.append(f"{diag.get('name')}: {e.get('id')} ({end} {c.get(end)})")
                        del c.attrib[end]
            root.append(e)
            self.hand += 1

    def _removed_pages(self, mxfile, gone: list):
        """0.14.2: a sheet that no longer exists (its equipment moved to other sheets, or deleted) but had cells drawn by hand: they
        go to a page 'REMOVED <name>' (not generated: kept as it is from then on, delete it in draw.io when it is of no use)."""
        n = self.total - len(gone)
        for pid in gone:
            prev = self.prev_pages[pid]
            n += 1
            data = self.builder.field_keys()
            data.update({"title": prev["data"].get("title", ""), "pagenumber": str(n), "pagecount": str(self.total)})
            name = self._d("REMOVED {name}").format(name=prev["name"])
            page = sh.DrawioPage(mxfile, f"removed-{pid}", name, self.cfg["sheet"], data)
            c = ET.SubElement(page.root, "mxCell", id="note-removed", style="text;html=1;align=left;verticalAlign=top;fontFamily=Liberation Sans;fontSize=11;fontColor=#a33e03;",
                              value=html.escape(self._d("This sheet is no longer in the P&ID: what was drawn on it by hand is here. Move it to the sheets where it belongs, then delete this page.")),
                              vertex="1", parent="notes")
            ET.SubElement(c, "mxGeometry", x="80", y="40", width="1200", height="20", **{"as": "geometry"})
            diag = next(d for d in mxfile.findall("diagram") if d.get("id") == f"removed-{pid}")
            self._append_hand(diag, page.root, prev["hand"])
            self.removed.append(prev["name"])

    def _initials(self) -> str:
        r = self.db.rows("SELECT pu.initials FROM rasci r JOIN project_user pu ON pu.code = r.user_code WHERE r.deliverable = 'pid' AND r.role = 'R' LIMIT 1") \
            if self.db.scalar("SELECT name FROM sqlite_master WHERE name = 'rasci'") else []
        return r[0]["initials"] if r else ""

    def _page_data(self, cell, unit, title, drawing_no, n):
        data = self.builder.field_keys()
        data.update({"client": self.project["client"] or "", "project": f"{self.project['code']} — {self.project['name']}",
                     "cell": cell, "unit": unit, "title": title, "drawing_no": drawing_no, "rev": self.project["revision"] or "0",
                     "created_by": self.created_by, "issue_date": date.today().isoformat(), "pagenumber": str(n), "pagecount": str(self.total),
                     "rev0_rev": "0", "rev0_date": date.today().isoformat(), "rev0_desc": self._d("Generated by OpenPnID"), "rev0_by": self.created_by})
        data["p15_auto"] = json.dumps({k: data.get(k, "") for k in AUTO_FIELDS}, ensure_ascii=False)
        return data

    def _objects(self, eid: int):
        # 0.15.12: the caps are accessories — not drawn unless the setting drawings.caps says 'symbol'
        return self.db.rows("SELECT se.*, t.tag15p, e.id AS eid FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                            "JOIN equipment e ON e.id = se.equipment_id JOIN behaviour b ON b.code = se.behaviour "
                            "WHERE se.equipment_id = ? AND se.status = 'active' AND e.status = 'active' AND b.in_pid = 1 AND se.drawn = 1 "
                            "AND (se.class_code <> 'CAP' OR ? = 'symbol') "
                            "ORDER BY se.class_code, se.seq", (eid, self.caps))

    def _plain_objects(self, eid: int):
        """0.15.120: the objects of a plain equipment drawn with it — not its in-line objects drawn on the sheet of their line."""
        return [o for o in self._objects(eid) if o["id"] not in self.guests]

    def capped(self) -> dict:
        """0.15.12: the nozzles closed by a cap that is not drawn: (host id, nozzle name) -> tag of the cap."""
        if self._capped is None:
            self._capped = {} if self.caps == "symbol" else {
                (r["host"], r["noz"]): r["tag15p"] for r in self.db.rows(
                    "SELECT se.mounted_on_id AS host, se.mounted_on_nozzle AS noz, t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                    "WHERE se.class_code = 'CAP' AND se.status = 'active' AND se.mounted_on_id IS NOT NULL AND se.mounted_on_nozzle IS NOT NULL")}
        return self._capped

    def _page_typical(self, mxfile, t, part: int, n):
        """A page of a typical: the master objects of the part (those of the first instance, labelled by role)."""
        plan = self.plan
        code = t["code"]
        parts = plan.n_parts(code)
        first = self.db.rows("SELECT e.*, u.code AS unit, c.code AS cell FROM equipment e JOIN unit u ON u.id = e.unit_id JOIN cell c ON c.id = u.cell_id "
                             "WHERE e.typical_code = ? AND e.status = 'active' ORDER BY e.n LIMIT 1", (code,))
        pid = shm.typ_page_id(code, part)
        name = f"TYPICAL {code}" + (f" {part}/{parts}" if parts > 1 else "")
        title = f"TYPICAL — {t['name'].upper()}" + (f" ({part}/{parts})" if parts > 1 else "")
        if not first and pid in self.prev_typ:     # 0.15.7: no instance to draw it from: the page stays as it was, layout and all
            diag = copy.deepcopy(self.prev_typ[pid])
            cell0 = diag.find("./mxGraphModel/root/object[@id='0']")
            if cell0 is not None:
                cell0.set("pagenumber", str(n))
                cell0.set("pagecount", str(self.total))
            mxfile.append(diag)
            self.kept_pages.add(pid)
            if code not in self.kept_typ:
                self.kept_typ.append(code)
            return
        page = self._new_page(mxfile, pid, name, plan.typ_format(code, part), True,
                              self._page_data(first[0]["cell"] if first else "", f"TYP {code}", title, plan.typ_drawing_no(code, part), n))
        self._note(page, self._d("Typical {code}: lay out this page; the instance blocks on the sheets are regenerated from it").format(code=code))
        if not first:
            return
        self.page_info[page.id] = ("typical", dict(t) | {"first": first[0]["id"], "part": part}, page)
        objs = [o for o in self._objects(first[0]["id"]) if plan.part_of_role(code, o["role"]) == part]
        self._place(page, [(f"t:{code}:{o['role']}", o, f"{code}.{o['role']}", o["eid"]) for o in objs], ports=True)
        self._ports(page, code, first[0]["id"], part, typ=True)
        self._signals(page, self.page_objs.get(page.id, {}))
        self._drives(page)

    def _page_sheet(self, mxfile, s: dict, n):
        """0.14.2: one sheet — its blocks: instances of typicals side by side with the layout of their typical page, then the
        plain equipment with the layout of the drawing (moved to a free place when it comes from another sheet and would cover
        what is here)."""
        plan = self.plan
        cells, units = plan.units_of(s["id"])
        title = plan.title(s["id"])
        page = self._new_page(mxfile, s["id"], title, s["format"], False, self._page_data(cells, units, title.upper(), s["drawing_no"], n))
        self.page_info[page.id] = ("sheet", s, page)
        x1, y1, x2, y2, _res = self._area(page.id)
        k = self.k
        ax, ay, bx = x1 * k + 20, y1 * k + 30, x2 * k - 20
        inst = [(b, plan.equipment(b["equipment"])) for b in s["blocks"] if (plan.equipment(b["equipment"]) or {}).get("typical_code")]
        plain = [(b, plan.equipment(b["equipment"])) for b in s["blocks"] if not (plan.equipment(b["equipment"]) or {}).get("typical_code")]
        offsets = {}
        cx, cy, row_bottom = ax, ay, ay
        for b, e in inst:
            code, part = e["typical_code"], b.get("part") or 1
            box = self._typ_box(code, part)
            if len(s["blocks"]) == 1 or box is None:
                off = (0.0, 0.0)                               # alone on its sheet: exactly where the typical page has it
                if box:
                    row_bottom = max(row_bottom, box[3])
            else:
                bw, bh = box[2] - box[0], box[3] - box[1]
                if cx > ax and cx + bw > bx:                   # next row
                    cx, cy = ax, row_bottom + GAP
                off = (cx - box[0], cy - box[1])
                cx += bw + GAP
                row_bottom = max(row_bottom, cy + bh)
            offsets[e["id"]] = off
            self._instance_block(page, e, part, off)
        self.block_off[page.id] = offsets
        top = row_bottom + GAP if inst else ay
        moved = []
        for b, e in plain:                                     # first the equipment already drawn here
            if self._came_from_elsewhere(page.id, e["id"]):
                moved.append((b, e))
            else:
                self._plain_block(page, e, self._below(page.id, top), (0.0, 0.0))
        for b, e in moved:
            self._plain_block(page, e, self._below(page.id, top), self._free_place(page.id, e["id"]))
        guests = [sid for sid, pid in sorted(self.guests.items()) if pid == page.id]       # 0.15.120: in-line objects of other sheets
        for sid in guests:
            o = self.db.rows("SELECT se.*, t.tag15p, e.id AS eid FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                             "JOIN equipment e ON e.id = se.equipment_id JOIN behaviour b ON b.code = se.behaviour WHERE se.id = ? "
                             "AND se.status = 'active' AND b.in_pid = 1 AND se.drawn = 1", (sid,))
            if o:
                self._place(page, [(f"o:{o[0]['tag15p']}", o[0], o[0]["tag15p"], o[0]["eid"])], y_start=self._below(page.id, top))
        self._signals(page, self.page_objs.get(page.id, {}))
        self._drives(page)

    def _below(self, page_id: str, top: float) -> float:
        """Where the objects of a block placed automatically start: under everything already on the sheet."""
        here = self.page_pos.get(page_id, {}).values()
        return max([top] + [r[1] + r[3] + GAP for r in here])

    def _typ_box(self, code: str, part: int):
        """Bounding box (px) of a part of a typical on its page: objects and ports, as drawn this time."""
        pref = f"t:{code}:"
        pid = shm.typ_page_id(code, part)
        parked = tuple(getattr(self, "typ_parked", ()) or ())        # 0.16.62 (#30): an object in the parking of the TYP page is not
        rects = [g for gid, g in self.typ_geo.items() if gid.startswith(pref) and self.typ_geo_page.get(gid) == pid   # part of the block
                 and not any(gid == q or gid.startswith(q + ":") for q in parked)]
        if not rects:
            return None
        return (min(r[0] for r in rects), min(r[1] for r in rects), max(r[0] + r[2] for r in rects), max(r[1] + r[3] for r in rects))

    def _instance_block(self, page, e: dict, part: int, off: tuple):
        code = e["typical_code"]
        old = self.prev_blocks.get(page.id, {}).get(e["id"])
        if old is None and any(v == page.id for c, v in self.prev_page.items() if c.startswith(f"i:{e['id']}:")):
            old = (0.0, 0.0)                                   # a page of an instance of before 0.14.2: drawn without an offset
        move = (off[0] - old[0], off[1] - old[1]) if old is not None else None
        objs = [o for o in self._objects(e["id"]) if self.plan.part_of_role(code, o["role"]) == part]
        items = [(f"t:{code}:{o['role']}", o, o["tag15p"], o["eid"], f"i:{e['id']}:{o['role']}") for o in objs]
        self._place(page, items, ports=True, off=off, move=move)
        self._ports(page, code, e["id"], part, off=off, move=move)

    def _plain_block(self, page, e: dict, y_start: float, shift: tuple):
        objs = self._plain_objects(e["id"])
        self._place(page, [(f"o:{o['tag15p']}", o, o["tag15p"], o["eid"]) for o in objs], y_start=y_start, move=shift)

    def _came_from_elsewhere(self, page_id: str, eid: int) -> bool:
        tags = [o["tag15p"] for o in self._plain_objects(eid)]
        pages = {self.prev_page.get(f"o:{t}") for t in tags} - {None}
        return bool(pages) and page_id not in pages

    def _free_place(self, page_id: str, eid: int) -> tuple:
        """An equipment that comes from another sheet keeps its layout; when it would cover what is drawn here, it goes to the right
        of it (or below, when there is no room on the right)."""
        rects = [self.prev[f"o:{o['tag15p']}"] for o in self._plain_objects(eid) if f"o:{o['tag15p']}" in self.prev]
        here = list(self.page_pos.get(page_id, {}).values())
        if not rects or not here:
            return (0.0, 0.0)
        box = (min(r[0] for r in rects), min(r[1] for r in rects), max(r[0] + r[2] for r in rects), max(r[1] + r[3] for r in rects))
        occ = (min(r[0] for r in here), min(r[1] for r in here), max(r[0] + r[2] for r in here), max(r[1] + r[3] for r in here))
        if not any(_overlap(box, (r[0], r[1], r[0] + r[2], r[1] + r[3])) for r in here):
            return (0.0, 0.0)
        for o in self._plain_objects(eid):              # 0.17.3: and its tags and names, which may stand beside their symbol
            sym = self.prev.get(f"o:{o['tag15p']}")
            for tid in (f"tg:o:{o['tag15p']}", f"nm:o:{o['tag15p']}"):
                rel, tw = self.prev_rel.get(tid), (self.prev_tbox.get(tid) or (0,))[0] or 0
                if sym and rel:
                    rects.append((sym[0] + rel[0], sym[1] + rel[1], tw, 10))
        box = (min(r[0] for r in rects), min(r[1] for r in rects), max(r[0] + r[2] for r in rects), max(r[1] + r[3] for r in rects))
        x1, y1, x2, y2, _res = self._area(page_id)
        k = self.k
        if occ[2] + GAP + (box[2] - box[0]) <= x2 * k - 20:
            return (occ[2] + GAP - box[0], occ[1] - box[1])
        return (x1 * k + 20 - box[0], occ[3] + GAP - box[1])

    def _note(self, page, note: str):
        x1, y1, _x2, _y2, _r = self._area(page.id)
        k = self.k
        typ = self.page_fmt.get(page.id, ("", False))[1]
        c = ET.SubElement(page.root, "mxCell", id=f"note-{page._id()}", value=html.escape(note),
                          style="text;html=1;align=left;verticalAlign=top;fontFamily=Liberation Sans;" + self.sym.get("note_style", "fontSize=9;fontColor=#a33e03;"), vertex="1", parent="notes")
        ET.SubElement(c, "mxGeometry", x=f"{x1 * k + 20:.1f}", y=f"{y1 * k + (36 if typ else 2):.1f}", width="900", height="16", **{"as": "geometry"})

    # --------------------------------------------------------------- layout
    def _place(self, page: sh.DrawioPage, items, ports: bool = False, y_start: float | None = None, off: tuple = (0.0, 0.0), move=(0.0, 0.0)):
        x1, y1, x2, y2, reserved = self._area(page.id)
        k = self.k
        px = 100 if ports else 0                   # a column for the port symbols on both sides
        ax, ay, aw = x1 * k + 20 + px, y1 * k + 30, (x2 - x1) * k - 40 - 2 * px
        if self.page_fmt.get(page.id, ("", False))[1]:
            ay += 40                               # under TYPICAL and the note of a typical page
        slot_w, slot_h, gap = 120, 190, 20
        bub_w = bub_h = self.sym["bubble"]["size"][0] + 34      # 0.15.1: the slot follows the bubble (was 70)
        per_row = max(1, int(aw // (slot_w + gap)))
        per_row_b = max(1, int(aw // bub_w))
        objmap = self.page_objs.setdefault(page.id, {})     # sub_equipment id -> (cell id, geometry id) on this page
        groups = []                                # automatic layout, equipment by equipment: a row of bubbles (each sensor
        for it in items:                           # next to its loop) above the row(s) of the equipment symbols
            if not groups or groups[-1][0] != it[3]:
                groups.append((it[3], []))
            groups[-1][1].append(it)
        y_cur = ay if y_start is None else y_start
        for eid, its in groups:
            bubbles, symbols = [], []
            for it in its:
                o = it[1]
                attrs = {a["key"]: a["value"] for a in self.db.rows("SELECT key, value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = ?", (o["id"],))}
                cls = o["class_code"]
                is_bubble = cls in self.instruments or (self.sym["classes"].get(cls) or {}).get("bubble")
                if not is_bubble and self.db.scalar("SELECT 1 FROM sub_equipment WHERE mounted_on_id = ? AND class_code = 'AG' AND status = 'active'", (o["id"],)):
                    attrs = dict(attrs, _agitator="object")     # 0.13.25: the agitator is an object of its own, not a part of the symbol
                spec = None if is_bubble else self.symbol(cls, attrs)
                (bubbles if spec is None else symbols).append((it, spec))
            bubbles = self._loop_order(bubbles)
            rows_used = 0
            for n_, (it, spec) in enumerate(bubbles):
                w, h = self.sym["bubble"]["size"]
                c_, r_ = n_ % per_row_b, n_ // per_row_b
                rows_used = max(rows_used, r_ + 1)
                self._put(page, it, None, ax + c_ * bub_w + (bub_w - w) / 2, y_cur + r_ * bub_h + (bub_h - h) / 2, w, h, objmap, off, move)
            y_cur += rows_used * bub_h
            rows_used = 0
            for n_, (it, spec) in enumerate(symbols):
                w, h = self._size(spec, it[1]["class_code"])           # 0.15.31: the factor of its kind
                c_, r_ = n_ % per_row, n_ // per_row
                rows_used = max(rows_used, r_ + 1)
                self._put(page, it, spec, ax + c_ * (slot_w + gap) + (slot_w - w) / 2, y_cur + r_ * (slot_h + gap) + (slot_h - 20 - h) / 2, w, h, objmap, off, move)
            y_cur += rows_used * (slot_h + gap) + (gap if bubbles or symbols else 0)
        self._place_new()                                  # 0.15.30 (point 18): the new objects, where they belong or in the parking
        if not any(len(it) > 4 and it[4] != it[0] for it in items):
            self._align_drives(page, [it[1]["id"] for it in items])

    def _put(self, page, it, spec, x, y, w, h, objmap, off=(0.0, 0.0), move=(0.0, 0.0)):
        """One object. A plain object: the geometry of the existing drawing wins over the automatic position (moved by `move` when it
        comes from another sheet). An object of an instance block: the geometry of its typical page, moved by the block offset."""
        gid, o, label = it[0], it[1], it[2]
        cid = it[4] if len(it) > 4 else gid
        if self._defer(page, it, spec, w, h, objmap, off, move):        # 0.15.30: a new object on a page drawn before: placed after the others
            return
        if cid != gid:                                    # an instance: the TYP page decides
            g = self.typ_geo.get(gid) or self.prev.get(gid)
            if g:
                x, y, w, h = g
                self.kept += 1
            else:
                self.placed += 1
            x, y = x + off[0], y + off[1]
            self.cell_off.setdefault(page.id, {})[cid] = off
            self.cell_move.setdefault(page.id, {})[cid] = move
        else:
            if gid in self.prev and gid not in self.replaced and not self._relaid(gid, page.id):     # 0.15.37: a page left all in the parking is laid out again; 0.15.100: the parking too
                x, y, w, h = self.prev[gid]
                x, y = x + move[0], y + move[1]
                if spec is not None:                      # 0.15.31: at its automatic size it follows a new factor, on its centre
                    x, y, w, h = self._rescale(gid, spec, o["class_code"], x, y, w, h)
                if gid in self.topology_geo:              # 0.15.83: a place of Reposition, not one kept from the drawing
                    self.placed += 1
                else:
                    self.kept += 1
                self.cell_move.setdefault(page.id, {})[cid] = move
            else:
                self.placed += 1
            if gid.startswith("t:"):
                self.typ_geo[gid] = (x, y, w, h)
                self.typ_geo_page[gid] = page.id
        if spec is None:
            # 0.14.6.1: a bubble always has the size of symbols.json, kept on its centre (also one drawn before, or resized
            # by hand); the wider bubble of MOCALC & co. is made by _bubble from the standard size
            bw, bh = self.sym["bubble"]["size"]
            x, y, w, h = x + (w - bw) / 2, y + (h - bh) / 2, bw, bh
            self._bubble(page, cid, o, label, x, y, w, h, gid)
        else:
            self._symbol(page, cid, o, label, spec, x, y, w, h, gid)
        objmap[o["id"]] = (cid, gid)
        self.page_pos.setdefault(page.id, {})[o["id"]] = (x, y, w, h)
        self._check_parked(page.id, o["id"], gid, cid, (x, y, w, h), label)      # 0.15.30
        if cid == gid and gid in self.park_cells:
            hit = page.root.find(f"./object[@id='{cid}']")
            if hit is not None:
                hit.set("p15_parked", "1")
        self.page_spec.setdefault(page.id, {})[o["id"]] = spec

    def _loop_order(self, bubbles: list) -> list:
        """Bubbles of one equipment ordered loop by loop: the sensor, then its loop(s); the rest after."""
        by_id = {it[1]["id"]: (it, spec) for it, spec in bubbles}
        out, seen = [], set()
        for it, spec in bubbles:
            if it[1]["class_code"] != "LOOP":
                continue
            pv = self.db.scalar("SELECT pv_id FROM control_loop WHERE controller_id = ?", (it[1]["id"],))
            for k in (pv, it[1]["id"]):
                if k in by_id and k not in seen:
                    out.append(by_id[k]); seen.add(k)
        out += [(it, spec) for it, spec in bubbles if it[1]["id"] not in seen]
        return out

    def _symbol(self, page, cid, o, label, spec, x, y, w, h, gid=None):
        # 0.15.13: a symbol flipped in draw.io stays flipped (the layout is draw.io's); an instance follows its TYP page. Its
        # nozzles start at the mirror image of their places in the library
        fh, fv = self.prev_flip.get(gid or cid, (False, False))
        from . import look as lookm
        inst = self.is_instrument(o["class_code"])
        dns = reducer_dns(self.db, o["id"]) if o["class_code"] == "RED" else None
        dnflip = bool(dns and dns[0] and dns[1] and dns[0] < dns[1])   # 0.16.43 (issue #27): the large end on the nozzle of the larger DN
        style = lookm.symbol_colour(symbol_style(self.sym, spec, inst, (fh != dnflip, fv)), self.look, spec, inst)       # 0.15.31: the colour of its kind
        rot = self.prev_rot.get(gid or cid, 0.0)                     # 0.16.45 (issue #2): kept, on the TYP page and its instances
        if rot:
            style += f"rotation={rot:g};"
        data, tip = self._item_data(o, cid, gid or cid, label)         # 0.15.46 (point 48): its data, readable in draw.io
        obj = ET.SubElement(page.root, "object", id=cid, label="", p15_type="sub_equipment", p15_ref=o["tag15p"],
                            pid_class=o["class_code"], symbol=spec["symbol"], db_id=str(o["id"]), tooltip=tip,
                            **({"p15_role": o["role"]} if o["role"] else {}), p15_scale=f"{lookm.factor(self.look, spec, inst):g}",
                            **({"p15_dnflip": "1"} if dnflip else {}), **data)
        cell = ET.SubElement(obj, "mxCell", style=style, vertex="1", parent="lines" if spec.get("inline") or spec.get("fitting") else "equipment")
        ET.SubElement(cell, "mxGeometry", x=f"{x:.1f}", y=f"{y:.1f}", width=f"{w:.1f}", height=f"{h:.1f}", **{"as": "geometry"})
        self._texts(page, cid, gid or cid, o, label, spec, x, y, w, h)
        if dns and dns[0] and dns[1] and dns[0] != dns[1]:
            self._reducer_sizes(page, cid, gid or cid, dns, x, y, w, h)
        # nozzles: the DB components (kind nozzle) on the symbol perimeter; the symbol's own services place them when the role matches
        comps = self.db.rows("SELECT name, role, direction, description FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' ORDER BY id", (o["id"],))
        placed = [(c, turn(mirror(p, fh, fv), rot, w, h)) for c, p in place_nozzles(self.sym, spec, comps)]     # 0.16.45: turned with it
        ns = self.sym["nozzle_size"]
        resym = self.prev_sym.get(gid or cid) not in (None, spec["symbol"])     # 0.15.12: another symbol: the nozzles go to its places
        # 0.13.27: where the nozzles were put before the symbol had positions by role. A nozzle still exactly there was never
        # moved by hand: it follows the symbol to its reviewed position; one that was dragged stays where it was put
        olds = [{c["name"]: mirror(p, fh, fv) for c, p in place_nozzles(self.sym, spec, comps, legacy=True)}]      # 0.15.12: the rule before
        if spec.get("roles"):
            olds.append({c["name"]: mirror(p, fh, fv) for c, p in place_nozzles(self.sym, {k: v for k, v in spec.items() if k != "roles"}, comps, legacy=True)})
        olds.append({c["name"]: mirror(p, fh, fv) for c, p in place_nozzles(self.sym, spec, comps, rule_15_12=True)})          # 0.15.13
        # 0.15.13: a nozzle exactly at the mirror image of its place was not dragged: it is left from a flip that the symbol lost
        # (before 0.15.13 Generate dropped the flip of draw.io and kept the nozzles mirrored)
        here = [{c["name"]: p for c, p in placed}] + olds
        olds += [{k: mirror(v, mh, mv) for k, v in m.items()} for m in here for mh, mv in ((True, False), (False, True), (True, True))]
        if rot:                                     # 0.16.45: a nozzle still at its place before the turn was not dragged: it turns too
            olds += [{c["name"]: mirror(p, fh, fv) for c, p in place_nozzles(self.sym, spec, comps)}]
        for c, (fx, fy) in placed:
            # absolute geometry INSIDE the symbol (x, y from its top-left corner): draggable on its own, moves with the
            # symbol; a relative geometry (fractions of the parent) cannot be dragged in draw.io
            nx, ny = fx * w - ns / 2, fy * h - ns / 2
            prev = None if resym or (gid or cid) in self.relaid else self._nozzle_prev(gid or cid, c["name"], ns)
            befores = [(o.get(c["name"], (fx, fy))[0] * w - ns / 2, o.get(c["name"], (fx, fy))[1] * h - ns / 2) for o in olds]
            auto = self._nozzle_auto(gid or cid, c["name"], ns)     # 0.15.37: where the program put it last time (not moved by hand
            if auto is not None:                                    # since: it follows a new role or a new rule)
                befores.append(auto)
            elif prev is not None and self.prev_nrole.get(f"{gid or cid}:{c['name']}", c["role"] or "") not in ("", c["role"] or ""):
                befores.append((prev[0], prev[1]))       # a drawing made before 0.15.37: the role changed since then, it follows it
            default, moved, mark = (nx, ny), False, self.prev_nmoved.get(f"{gid or cid}:{c['name']}")
            if prev is not None and auto is not None:                # 0.17.3: the drawing says where the program put it: only that counts, not
                moved = nozzle_moved(prev, auto, default, bool(mark))     # the older rules nor their mirror
                nx, ny = (prev[0], prev[1]) if moved else default
            else:
                nx, ny = nozzle_xy(prev, (nx, ny), befores)
            cap = self.capped().get((o["id"], c["name"]))            # 0.15.12: closed by a cap that is not drawn
            ndata, tip = self._nozzle_data(o, c, cap, cid != (gid or cid) or not (gid or cid).startswith("t:"))     # 0.15.46 (point 48)
            nobj = ET.SubElement(page.root, "object", id=f"{cid}:{c['name']}", label=c["name"], p15_type="nozzle", p15_ref=c["name"],
                                 tooltip=tip, **({"p15_cap": cap} if cap else {}), p15_auto=f"{default[0]:.1f},{default[1]:.1f}",
                                 **({"p15_moved": mark or "1"} if moved else {}), **ndata)
            ncell = ET.SubElement(nobj, "mxCell", style=self.sym["nozzle_style"] + (self.sym.get("nozzle_closed", "") if cap else ""), vertex="1", parent=cid)
            ET.SubElement(ncell, "mxGeometry", x=f"{nx:.1f}", y=f"{ny:.1f}", width=f"{ns}", height=f"{ns}", **{"as": "geometry"})
            self._nozzle_text(page, cid, gid or cid, c, (x, y, w, h), (nx, ny), ns)
        self._fail_position(page, cid, gid, o, w, h)

    # ------------------------------------------------------------ data of the shapes (0.15.46, point 48)
    def role_name(self, role: str | None) -> str:
        """The readable name of a role in the component catalog ('Vent'), else the role with spaces."""
        if self._role_names is None:
            cat = getattr(self.db, "ccat", None) or json.loads((PKG_DIR / "component_catalog.json").read_text(encoding="utf-8"))     # 0.15.89: with the levels
            self._role_names = {k: v.get("name") or "" for k, v in cat.get("roles", {}).items() if isinstance(v, dict)}
        return self._role_names.get(role or "") or (role or "").replace("_", " ")

    def _item_data(self, o, cid: str, gid: str, label: str) -> tuple[dict, str]:
        """0.15.46 (point 48): the data of an object as attributes of its shape (Edit
        Data in draw.io: tag, client_tag, name, description, role, class, typical) and its tooltip — tag (and client tag), name,
        description, class and variant, role and typical (an instance: its number), what it is mounted on; only what there is.
        On a TYP page the tag of the first instance is not written: the shape stands for the role of every instance."""
        typ_page = cid == gid and gid.startswith("t:")
        e = self.db.rows("SELECT typical_code, n FROM equipment WHERE id = ?", (o["eid"],))
        typical, n = (e[0]["typical_code"], e[0]["n"]) if e else (None, None)
        attrs = {a["key"]: a["value"] for a in self.db.rows("SELECT key, value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = ?", (o["id"],))}
        variant = variant_text(attrs)
        loops = []
        if self.is_instrument(o["class_code"]):
            loops = [r["tag15p"] for r in self.db.rows("SELECT t.tag15p FROM control_loop cl JOIN v_tag t ON t.sub_equipment_id = cl.controller_id "
                                                       "WHERE cl.pv_id = ? OR cl.controller_id = ? ORDER BY t.tag15p", (o["id"], o["id"]))]
        on = ""
        if o["mounted_on_id"]:
            host = self.db.scalar("SELECT tag15p FROM v_tag WHERE sub_equipment_id = ?", (o["mounted_on_id"],))
            on = self._d("mounted on {where}").format(where=" ".join(x for x in (host if not typ_page else "", o["mounted_on_nozzle"] or "") if x))
        values = {"tag": None if typ_page else o["tag15p"], "client_tag": None if typ_page else o["tag_client"], "name": o["name"],
                  "description": o["service"], "role": o["role"], "class": o["class_code"], "typical": typical}
        head = (self._d("typical {code}").format(code=typical) + f" · {o['role'] or label}") if typ_page else \
            o["tag15p"] + (f" ({o['tag_client']})" if o["tag_client"] else "")
        lines = [head, o["name"], o["service"], o["class_code"] + (f" · {variant}" if variant else "")]
        if typical and not typ_page:
            lines.append(" · ".join(x for x in (self._d("role {role}").format(role=o["role"]) if o["role"] else "",
                                                self._d("typical {code} #{n}").format(code=typical, n=n) if n is not None else self._d("typical {code}").format(code=typical)) if x))
        elif o["role"] and not typ_page:
            lines.append(self._d("role {role}").format(role=o["role"]))
        loops = [t for t in loops if t != o["tag15p"]]
        if loops:
            lines.append(self._d("loop {tags}").format(tags=", ".join(loops)))
        lines.append(on)
        return data_attrs(values), tip_text(lines)

    def _nozzle_data(self, o, c, cap: str | None, real: bool) -> tuple[dict, str]:
        """0.15.46: the data of a nozzle (nozzle, description, role, service, size) and its tooltip — 'N7 — level_probe', the
        description, the service, the DN, the direction, what it is connected to (the line, the object mounted on it)."""
        size = self.db.scalar("SELECT a.value FROM attr a JOIN component co ON co.id = a.owner_id WHERE a.owner_kind = 'component' "
                              "AND co.sub_equipment_id = ? AND co.name = ? AND a.key = 'size'", (o["id"], c["name"]))
        ln = self.db.rows("SELECT number, service, typical_local, from_typical FROM line WHERE status = 'active' AND ((from_sub_equipment_id = ? AND from_nozzle = ?) "
                          "OR (to_sub_equipment_id = ? AND to_nozzle = ?)) ORDER BY from_typical DESC, number", (o["id"], c["name"], o["id"], c["name"]))
        mounted = [r["tag15p"] for r in self.db.rows("SELECT t.tag15p FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id WHERE se.mounted_on_id = ? "
                                                     "AND se.mounted_on_nozzle = ? AND se.status = 'active' ORDER BY t.tag15p", (o["id"], c["name"]))]
        cat_role = ((getattr(self.db, "ccat", None) or {}).get("roles", {}) or {}).get(c["role"] or "")
        role_svc = cat_role.get("service") if isinstance(cat_role, dict) else None
        service = (ln[0]["service"] if ln and ln[0]["service"] else None) or role_svc
        values = {"nozzle": c["name"], "description": c["description"], "role": c["role"], "service": service,
                  "size": (f"DN{size}" if str(size).strip().isdigit() else size) if size not in (None, "") else None}
        way = {"in": self._d("in"), "out": self._d("out"), "bidir": self._d("both ways")}.get(c["direction"] or "", "")
        lines = [" — ".join(x for x in (c["name"], c["role"]) if x), c["description"], " · ".join(x for x in (service, values["size"], way) if x)]
        for r in ln:
            num = r["typical_local"] if r["from_typical"] and not real and r["typical_local"] else f"{r['number']:04d}"
            lines.append(self._d("line {line}").format(line=num) + (f" {r['service']}" if r["service"] else ""))
            if r["from_typical"] and real:
                break
        if mounted and real:
            lines.append(self._d("carries {tags}").format(tags=", ".join(mounted)))
        if cap:
            lines.append(self._d("closed by {cap}").format(cap=cap))
        return data_attrs(values), tip_text(lines)

    def _nozzle_text(self, page, cid: str, gid: str, c, box: tuple, at: tuple, ns: float) -> None:
        """0.15.46 (point 48.3): the description of a nozzle (else the readable name of its role) as a small text on the layer
        'Nozzle descriptions' (off by default), beside the nozzle and out of the symbol. It follows the nozzle; moved by hand it keeps
        its place against the nozzle (p15_anchor / p15_rel, like the tag); on an instance it follows the TYP page.
        0.15.56 (point 53): its box is as long as the text (short for a short text), and the place by default is worked out on that
        width, so the box touches the nozzle from its side; a text still at the place by default of the box it had (80 px before)
        takes the place by default of the new box, one moved by hand keeps its place (a text aligned right keeps its right edge)."""
        text = (c["description"] or "").strip() or self.role_name(c["role"])
        if not text:
            return
        x, y, w, h = box
        nx, ny = at
        tw, th = textsize.box_width(text, NOZZLE_TEXT_FONT), 8
        fx, fy = (nx + ns / 2) / w if w else 0.5, (ny + ns / 2) / h if h else 0.5
        side = "left" if fx <= 0.2 else "right" if fx >= 0.8 else "top" if fy < 0.5 else "bottom"
        default, align = nozzle_text_default(side, tw, th, ns)
        tid, master = f"nd:{cid}:{c['name']}", f"nd:{gid}:{c['name']}"
        key = master if cid != gid else tid
        rel = (self.typ_rel.get(master) if cid != gid else None)
        if rel is None:
            rel = self.prev_rel.get(key)
            if rel is not None and key in self.prev_tbox:
                rel = nozzle_text_kept(rel, self.prev_tbox[key], default, tw, th, ns)
        rel = rel or default
        if cid == gid and gid.startswith("t:"):
            self.typ_rel[tid] = rel
        ax, ay = round(x, 1) + round(nx, 1), round(y, 1) + round(ny, 1)      # as written: the same sum when the drawing is read again
        obj = ET.SubElement(page.root, "object", id=tid, label=html.escape(text), p15_type="nozzle_description", p15_ref=c["name"],
                            p15_anchor=f"{ax:.1f},{ay:.1f}", p15_rel=f"{rel[0]:.1f},{rel[1]:.1f}")
        cell = ET.SubElement(obj, "mxCell", style=f"text;html=1;align={align};verticalAlign=middle;fontSize={NOZZLE_TEXT_FONT};fontFamily=Liberation Sans;"
                                                   "fontColor=#555555;strokeColor=none;fillColor=none;whiteSpace=nowrap;", vertex="1", parent="nozzle_descriptions")
        ET.SubElement(cell, "mxGeometry", x=f"{ax + rel[0]:.1f}", y=f"{ay + rel[1]:.1f}", width=f"{tw:g}", height=f"{th}", **{"as": "geometry"})

    def _reducer_sizes(self, page, cid, gid, dns, x, y, w, h):
        """0.16.43 (point 95: "at most a small text with the two sizes, like 80X50"): the two DN of a reducer, the
        larger first, small, above the symbol on the layer Reducer sizes (it can be hidden in draw.io); moved by hand it keeps its place
        against the corner of the symbol; an instance follows its TYP page."""
        text = f"{max(dns):g}x{min(dns):g}"
        tw, th = len(text) * 3.2 + 2, 7
        rel = self.prev_rs.get(f"rs:{gid}") or self.prev_rs.get(f"rs:{cid}") or (w / 2 - tw / 2, -th - 1)
        obj = ET.SubElement(page.root, "object", id=f"rs:{cid}", label=text, p15_type="reducer_sizes", p15_anchor=f"{x:.1f},{y:.1f}",
                            p15_rel=f"{rel[0]:.1f},{rel[1]:.1f}")
        cell = ET.SubElement(obj, "mxCell", style=f"text;html=1;align=center;verticalAlign=middle;fontSize={REDUCER_TEXT_FONT};fontFamily=Liberation Sans;"
                                                   "fontColor=#555555;strokeColor=none;fillColor=none;whiteSpace=nowrap;", vertex="1", parent="reducer_sizes")
        ET.SubElement(cell, "mxGeometry", x=f"{x + rel[0]:.1f}", y=f"{y + rel[1]:.1f}", width=f"{tw:g}", height=f"{th}", **{"as": "geometry"})

    def _size(self, spec: dict, cls: str) -> tuple:
        """0.15.31: the size of a symbol: that of symbols.json times the factor of its kind (Settings › P&ID drawing)."""
        from . import look as lookm
        f = lookm.factor(self.look, spec, self.is_instrument(cls))
        return (spec["size"][0] * f, spec["size"][1] * f)

    def _rescale(self, gid: str, spec: dict, cls: str, x, y, w, h) -> tuple:
        """0.15.31: a symbol still at the size of the factor it was drawn with (no p15_scale: 1) takes the size of the factor of
        now, on its centre; one scaled by hand keeps its size."""
        from . import look as lookm
        old = self.prev_scale.get(gid, 1.0)
        new = lookm.factor(self.look, spec, self.is_instrument(cls))
        bw, bh = spec["size"]
        was = next(((ow, oh) for ow, oh in spec.get("old_sizes") or [] if abs(w - ow * old) <= 0.6 and abs(h - oh * old) <= 0.6), None)
        if was is not None:                                 # 0.16.43: drawn at the size the symbol had before (a reducer at 30 x 30)
            nw, nh = bw * new, bh * new
            self.rescaled[gid] = (nw / w if w else 1.0, nh / h if h else 1.0, w, h)
            return x + (w - nw) / 2, y + (h - nh) / 2, nw, nh
        if abs(old - new) < 1e-9 or abs(w - bw * old) > 0.6 or abs(h - bh * old) > 0.6:
            return x, y, w, h
        nw, nh = bw * new, bh * new
        self.rescaled[gid] = (nw / w if w else 1.0, nh / h if h else 1.0, w, h)
        return x + (w - nw) / 2, y + (h - nh) / 2, nw, nh

    def _nozzle_auto(self, gid: str, name: str, ns: float):
        """0.15.37: the place the program gave a nozzle at the last Generate (attribute p15_auto), in proportion when the symbol
        followed a new factor; None in a drawing made before."""
        a = self.prev_nauto.get(f"{gid}:{name}")
        r = self.rescaled.get(gid)
        if a is None or r is None:
            return a
        return ((a[0] + ns / 2) * r[0] - ns / 2, (a[1] + ns / 2) * r[1] - ns / 2)

    def _nozzle_prev(self, gid: str, name: str, ns: float):
        """The place of a nozzle in the drawing; for a symbol that followed a new factor, the same place in proportion."""
        prev = self.prev.get(f"{gid}:{name}")
        r = self.rescaled.get(gid)
        if prev is None or r is None:
            return prev
        return ((prev[0] + prev[2] / 2) * r[0] - ns / 2, (prev[1] + prev[3] / 2) * r[1] - ns / 2, prev[2], prev[3])

    def _text_rel(self, gid: str, rel, w: float, h: float):
        """The place of a text against its symbol; for a symbol that followed a new factor, still centred under it."""
        r = self.rescaled.get(gid)
        if rel is None or r is None:
            return rel
        return (rel[0] + (w - r[2]) / 2, rel[1] + (h - r[3]) if rel[1] >= r[3] - 1 else rel[1])

    def _fail_position(self, page, cid, gid, o, w, h):
        """0.15.27: an actuated valve shows how it is configured — FC, FO, FL from its attribute fail_position —
        as a small text that belongs to the symbol (it moves with it; dragged by hand, it stays where it was put)."""
        v = self.db.scalar("SELECT value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = ? AND key = 'fail_position'", (o["id"],))
        code = str(v or "").strip().split(" ")[0].upper()
        if code not in ("FC", "FO", "FL", "FI"):
            return
        fw, fh = 16, 8
        prev = self.prev.get(f"{gid or cid}:fp")
        fx, fy = (prev[0], prev[1]) if prev else (w + 1, -fh)
        obj = ET.SubElement(page.root, "object", id=f"{cid}:fp", label=code, p15_type="fail_position", tooltip=str(v))
        cell = ET.SubElement(obj, "mxCell", style="text;html=1;align=left;verticalAlign=middle;fontSize=6;fontFamily=Liberation Sans;fontStyle=1;"
                                                  "strokeColor=none;fillColor=none;", vertex="1", parent=cid)
        ET.SubElement(cell, "mxGeometry", x=f"{fx:.1f}", y=f"{fy:.1f}", width=f"{fw}", height=f"{fh}", **{"as": "geometry"})

    def is_instrument(self, cls: str) -> bool:
        """0.14.6.1: a class drawn in the colour of the instrumentation — the ISA instruments, loops and calculated values."""
        return cls in self.instruments

    def _texts(self, page, cid, gid, o, label, spec, x, y, w, h):
        """0.15.1: the tag (layer Tags) and the name (layer Names; not for fittings) of a symbol as texts of their own, so that each
        can be hidden. By default under the symbol, the name under the tag. A text moved in draw.io keeps its place against the
        corner of its symbol (p15_anchor = the corner it was drawn for), so it follows the symbol at the next Generate; the texts
        of an instance follow those of the TYP page."""
        ts = self.sym.get("text_layers", {})
        colour = self.sym.get("instrument_color", colors.DEFAULT) if self.is_instrument(o["class_code"]) else None
        # 0.15.12: a cap is an accessory; 0.15.35: a tee is a point of the lines — neither writes its tag on the P&ID
        items = [] if o["class_code"] in NO_TAG_TEXT else [("tg", "tags", f"<b>{html.escape(label)}</b>", ts.get("tag", {}))]
        if (o["name"] or "").strip() and not spec.get("fitting"):
            items.append(("nm", "names", html.escape(o["name"].strip()), ts.get("name", {})))
        dy = h + 2
        for pre, layer, text, st in items:
            style0 = st.get("style", "text;html=1;align=center;verticalAlign=top;fontSize=8;")
            # 0.15.63 (point 59.2): the box as long as the text, its centre where it was (by default under the symbol)
            tw, th = textsize.style_box(html.unescape(re.sub(r"<[^>]+>", "", text)), style0), st.get("h", 10)
            tid, master = f"{pre}:{cid}", f"{pre}:{gid}"
            if cid != gid:                                    # an instance: the TYP page decides (the same centre)
                rel, was = self.typ_rel.get(master), self.typ_tw.get(master)
                if rel is None:
                    rel, was = self.prev_rel.get(master), (self.prev_tbox.get(master) or (None,))[0]
            else:
                rel, was = self._text_rel(gid, self.prev_rel.get(tid), w, h), (self.prev_tbox.get(tid) or (None,))[0]
            if rel is not None and was:
                rel = (rel[0] + (was - tw) / 2, rel[1])
            rel = rel or (w / 2 - tw / 2, dy)
            rel = (round(rel[0], 1), round(rel[1], 1))       # 0.15.63: as written, so that the next Generate reads the same place
            if cid == gid and gid.startswith("t:"):
                self.typ_rel[tid] = rel
                self.typ_tw[tid] = tw
            style = style0 + (f"fontColor={colour};" if colour else "")
            xr, yr = round(x, 1), round(y, 1)                # 0.15.63: the corner as written (the same sum when read again)
            tobj = ET.SubElement(page.root, "object", id=tid, label=text, p15_type="label", p15_ref=o["tag15p"], p15_anchor=f"{xr:.1f},{yr:.1f}",
                                 p15_rel=f"{rel[0]:.1f},{rel[1]:.1f}")     # 0.15.8: where it was drawn, to tell a hand move
            tc = ET.SubElement(tobj, "mxCell", style=style, vertex="1", parent=layer)
            ET.SubElement(tc, "mxGeometry", x=f"{xr + rel[0]:.1f}", y=f"{yr + rel[1]:.1f}", width=f"{tw:g}", height=f"{th}", **{"as": "geometry"})
            dy += th

    def _bubble(self, page, cid, o, label, x, y, w, h, gid=None):
        m = TAG_RE.match(o["tag15p"])
        letters, number = (m[3], m[4]) if m else (o["class_code"], "")
        if ":" in label and not label.startswith(o["tag15p"]):
            text = html.escape(label)
        else:
            text = f"{letters}<br>{number}" if number else html.escape(label)
        if label != o["tag15p"]:
            text = f"{letters}<br>{html.escape(label.split('.')[-1])}"
        kind = {"CALC": "style_plc", "LOOP": "style_loop"}.get(o["class_code"], "style")
        style = self.sym["bubble"][kind]
        if len(letters) > 4:                         # MOCALC, MOIC…: a wider bubble (0.15.1: from the standard size)
            ww = self.sym["bubble"]["size"][0] + 8
            x, w = x - (ww - w) / 2, ww
        data, tip = self._item_data(o, cid, gid or cid, label)     # 0.15.46 (point 48)
        obj = ET.SubElement(page.root, "object", id=cid, label=text, p15_type="sub_equipment", p15_ref=o["tag15p"], pid_class=o["class_code"],
                            symbol={"style_plc": "INSTRUMENT.PLC", "style_loop": "INSTRUMENT.SHARED"}.get(kind, "INSTRUMENT.DISCRETE.FIELD"), db_id=str(o["id"]), tooltip=tip,
                            **({"p15_role": o["role"]} if o["role"] else {}), **data)
        cell = ET.SubElement(obj, "mxCell", style=style, vertex="1", parent="instrumentation")
        ET.SubElement(cell, "mxGeometry", x=f"{x:.1f}", y=f"{y:.1f}", width=f"{w:.1f}", height=f"{h:.1f}", **{"as": "geometry"})

    # ------------------------------------------------------------ edges kept (0.14.2: blocks moved)
    def _delta(self, page_id: str, cid: str, which: str):
        """How much the cell `cid` (or the object it is a nozzle of) is moved on this page: against its TYP geometry ('off') or
        against the last drawing ('move'); None = not known. A cell the generator did not move: (0, 0)."""
        m = (self.cell_off if which == "off" else self.cell_move).get(page_id, {})
        c = cid or ""
        while c:
            if c in m:
                return m[c]
            if ":" not in c:
                break
            c = c.rsplit(":", 1)[0]
        return (0.0, 0.0)

    def _kept_edge(self, cell, page_id: str, eid: str, gkey: str, ends: tuple) -> bool:
        """The geometry of an edge from the drawing (waypoints kept): the one of the TYP page for a cell of an instance block (moved
        with the block), else its own. The waypoints are moved with the ends when both moved alike, dropped when they did not."""
        if gkey != eid and gkey in self.prev_edges:
            src, which = self.prev_edges[gkey], "off"
        elif eid in self.prev_edges:
            src, which = self.prev_edges[eid], "move"
        elif gkey in self.prev_edges:
            src, which = self.prev_edges[gkey], "move"
        else:
            return False
        g = copy.deepcopy(src)
        ds = [_no_jitter(self._delta(page_id, c, which)) for c in ends]
        same = None not in ds and all(abs(a[0] - b[0]) <= SHIFT_TOLERANCE and abs(a[1] - b[1]) <= SHIFT_TOLERANCE for a in ds for b in ds)
        if ds and same:                              # 0.16.30 (issue #26): alike within SHIFT_TOLERANCE, not to the last decimal
            dx, dy = ds[0]
            if dx or dy:
                for pt in g.iter("mxPoint"):
                    pt.set("x", f"{float(pt.get('x', 0)) + dx:.1f}")
                    pt.set("y", f"{float(pt.get('y', 0)) + dy:.1f}")
        else:
            for arr in g.findall("./Array[@as='points']"):
                g.remove(arr)
        cell.append(g)
        return True

    def _signals(self, page, objmap: dict):
        """Signal lines of the loops from the database: pv -> loop -> every output (split range: one line per element),
        drawn when both ends are on this page; waypoints of an existing line are kept (instance blocks: those of the TYP page)."""
        if not objmap:
            return
        q = ",".join("?" * len(objmap))
        style = self.sym["signal_style"]
        ids = tuple(objmap)                          # 0.13.14: every loop that has its controller, its PV or an output on this page
        every, seen = [], set()
        try:
            loops = self.db.rows(f"SELECT l.id, l.controller_id, l.pv_id, l.pv_port, se.equipment_id FROM control_loop l JOIN sub_equipment se ON se.id = l.controller_id "
                                 f"WHERE l.controller_id IN ({q}) OR l.pv_id IN ({q}) "
                                 f"OR l.id IN (SELECT loop_id FROM loop_output WHERE sub_equipment_id IN ({q})) ORDER BY l.id", ids * 3)
        except sqlite3.Error:                        # a database of before 0.15.77
            loops = [dict(r, pv_port=None, equipment_id=None) for r in self.db.rows(
                f"SELECT id, controller_id, pv_id FROM control_loop WHERE controller_id IN ({q}) OR pv_id IN ({q}) "
                f"OR id IN (SELECT loop_id FROM loop_output WHERE sub_equipment_id IN ({q})) ORDER BY id", ids * 3)]
        for lp in loops:
            if lp["pv_port"]:                        # 0.15.80 (point 65): the pv comes in through the port of the instance
                every.append((("port", lp["equipment_id"], lp["pv_port"]), lp["controller_id"], ""))
            elif lp["pv_id"] is not None:            # 0.15.77: no pv while the port it reads is open
                every.append((lp["pv_id"], lp["controller_id"], ""))
            every += [(lp["controller_id"], o["sub_equipment_id"], self._range_label(o))
                      for o in self.db.rows("SELECT * FROM loop_output WHERE loop_id = ? ORDER BY range_low", (lp["id"],))]
        try:                                         # 0.15.26: the inputs of a calculated variable, from the signal that feeds it
            every += [(r["source_id"], r["calc_id"], "") for r in self.db.rows(
                f"SELECT DISTINCT source_id, calc_id FROM calc_input WHERE kind = 'signal' AND source_id IS NOT NULL AND source_port IS NULL "
                f"AND (calc_id IN ({q}) OR source_id IN ({q})) ORDER BY calc_id, sort", ids * 2)]
            every += [(("port", r["equipment_id"], r["source_port"]), r["calc_id"], "") for r in self.db.rows(     # 0.15.80 (point 65):
                f"SELECT DISTINCT ci.source_port, ci.calc_id, se.equipment_id FROM calc_input ci JOIN sub_equipment se ON se.id = ci.calc_id "   # from the port
                f"WHERE ci.kind = 'signal' AND ci.source_port IS NOT NULL AND ci.calc_id IN ({q}) ORDER BY ci.calc_id, ci.sort", ids)]
        except sqlite3.Error:                        # a database of before 0.15.26 / 0.15.76
            pass
        if True:
            pairs = []
            for pr in every:
                if (pr[0], pr[1]) not in seen:
                    seen.add((pr[0], pr[1]))
                    pairs.append(pr)
            ports_here = self.page_ports.get(page.id, {})
            for src, dst, label in pairs:
                if isinstance(src, tuple):           # 0.15.80: from the connector of the port, on the page of the instance only
                    pc = ports_here.get((src[1], src[2]))
                    if pc is None or dst not in objmap:
                        continue
                    (scid, sgid), (dcid, dgid) = pc, objmap[dst]
                    eid, gkey = f"s:{scid}>{dcid}", f"s:{sgid}>{dgid}"
                    cell = ET.SubElement(page.root, "mxCell", id=eid, value=label, style=style, edge="1", parent="instrumentation", source=scid, target=dcid)
                    if not self._kept_edge(cell, page.id, eid, gkey, (scid, dcid)):
                        ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})
                    continue
                if src not in objmap and dst not in objmap:
                    continue
                if src not in objmap or dst not in objmap:        # 0.13.14: the other end is on another page — a connector that names it
                    here, far, incoming = (dst, src, True) if dst in objmap else (src, dst, False)
                    xc = self._signal_offpage(page, objmap[here], far, incoming)
                    if xc is None:
                        continue
                    (scid, sgid), (dcid, dgid) = (xc, objmap[here]) if incoming else (objmap[here], xc)
                else:
                    (scid, sgid), (dcid, dgid) = objmap[src], objmap[dst]
                eid, gkey = f"s:{scid}>{dcid}", f"s:{sgid}>{dgid}"
                cell = ET.SubElement(page.root, "mxCell", id=eid, value=label, style=style, edge="1", parent="instrumentation", source=scid, target=dcid)
                if not self._kept_edge(cell, page.id, eid, gkey, (scid, dcid)):
                    ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})

    # ------------------------------------------------------------- drive train (0.15.11)
    @staticmethod
    def _point(spec, role: str, svc: str):
        """Where a connection of the drive train is on a symbol (fractions): its role in 'roles', else the service in 'nozzles'."""
        if not spec:
            return None
        roles = spec.get("roles") or {}
        if role in roles:
            return tuple(roles[role])
        for n in spec.get("nozzles", []) or []:
            if n[0] == svc:
                return (n[1], n[2])
        return None

    @staticmethod
    def _centre(g) -> tuple:
        return (g[0] + g[2] / 2, g[1] + g[3] / 2)

    @staticmethod
    def _at(g, f) -> tuple:
        return (g[0] + f[0] * g[2], g[1] + f[1] * g[3])

    @staticmethod
    def _facing(g, target) -> tuple:
        """0.15.14: the middle of the side of the box g (x, y, w, h) that faces the point `target`."""
        cx, cy = g[0] + g[2] / 2, g[1] + g[3] / 2
        dx, dy = target[0] - cx, target[1] - cy
        if abs(dy) * g[2] >= abs(dx) * g[3]:
            return (0.5, 1) if dy > 0 else (0.5, 0)
        return (1, 0.5) if dx > 0 else (0, 0.5)

    def _driven(self, ids) -> dict:
        """{driver id: (driven id, driver class)} of the drivers among `ids` (MO -> machine, VSD -> motor: the relation drives)."""
        ids = tuple(ids)
        if not ids:
            return {}
        q = ",".join("?" * len(ids))
        return {r["id"]: (r["drives_id"], r["class_code"]) for r in self.db.rows(
            f"SELECT id, class_code, drives_id FROM sub_equipment WHERE id IN ({q}) AND drives_id IS NOT NULL", ids)}

    def _align_drives(self, page, ids: list):
        """0.15.11: a motor goes next to the shaft of the machine it drives, a VSD next to its motor — once: when their drive link is
        drawn for the first time (a new object, or a drawing made before the links existed). Afterwards the place given by hand wins."""
        objmap, pos, specs = self.page_objs.get(page.id, {}), self.page_pos.get(page.id, {}), self.page_spec.get(page.id, {})
        drv = self._driven(i for i in ids if i in objmap)
        for sid, (tid, cls) in sorted(drv.items(), key=lambda kv: kv[1][0] in drv):     # the motors first, then their VSDs
            if tid not in objmap or tid not in pos or sid not in pos or specs.get(sid) is None:
                continue
            if f"d:{objmap[sid][0]}>{objmap[tid][0]}" in self.prev_drive:
                continue
            mx, my, mw, mh = pos[tid]
            _x, _y, dw, dh = pos[sid]
            if tid in drv:                                  # a VSD: beside its motor, on the side away from the machine
                far = pos.get(drv[tid][0])
                left = far is not None and mx + mw / 2 < far[0] + far[2] / 2
                x = mx - 45 - dw if left else mx + mw + 45
                y = my + mh / 2 - dh / 2
            else:                                           # a motor: at the shaft of the machine
                fx, fy = self._point(specs.get(tid), "shaft", "SHAFT") or (1.0, 0.5)
                sx, sy = mx + fx * mw, my + fy * mh
                if fy >= 0.95:                              # shaft below: under the tag and name of the machine
                    x, y = sx + 20, my + mh + 30
                elif fy <= 0.05:
                    x, y = sx + 20, my - 30 - dh
                elif fx <= 0.05:
                    x, y = mx - 40 - dw, sy - dh / 2
                else:
                    x, y = mx + mw + 40, sy - dh / 2
            self._move_obj(page, sid, x, y)
            if tid not in self.parked.get(page.id, set()):   # 0.15.120 (point 80.2): parked a moment ago, now next to a drawn machine
                self._unpark(page, sid)
            self.drives_aligned += 1

    def _move_obj(self, page, sid: int, x: float, y: float):
        """Moves an object already put on the page — the symbol (its nozzles go with it), its tag and name."""
        cid, gid = self.page_objs[page.id][sid]
        ox, oy, w, h = self.page_pos[page.id][sid]
        dx, dy = x - ox, y - oy
        el = page.root.find(f"./object[@id='{cid}']")
        g = el.find("mxCell/mxGeometry") if el is not None else None
        if g is None:
            return
        g.set("x", f"{x:.1f}")
        g.set("y", f"{y:.1f}")
        for pre in ("tg", "nm", "rs"):
            tobj = page.root.find(f"./object[@id='{pre}:{cid}']")
            tg = tobj.find("mxCell/mxGeometry") if tobj is not None else None
            if tg is not None:
                tg.set("x", f"{float(tg.get('x', 0)) + dx:.1f}")
                tg.set("y", f"{float(tg.get('y', 0)) + dy:.1f}")
                tobj.set("p15_anchor", f"{x:.1f},{y:.1f}")
        self.page_pos[page.id][sid] = (x, y, w, h)
        if cid == gid and gid.startswith("t:"):
            self.typ_geo[gid] = (x, y, w, h)
        self.cell_move.setdefault(page.id, {})[cid] = None          # the waypoints of its old edges no longer fit

    def _drives(self, page):
        """0.15.11: the drive train from the relation drives — a thin line from the shaft of the motor to the shaft of the machine,
        an electrical line from the VSD to the motor; joined to the symbols, so they follow them in draw.io."""
        objmap, specs = self.page_objs.get(page.id, {}), self.page_spec.get(page.id, {})
        pos = self.page_pos.get(page.id, {})
        for sid, (tid, cls) in self._driven(objmap).items():
            if tid not in objmap:
                continue
            power = cls == "VSD"
            style = self.sym["power_style" if power else "drive_style"]
            a = self._point(specs.get(sid), "power_out" if power else "shaft", "POWER_OUT" if power else "SHAFT")
            b = self._point(specs.get(tid), "power" if power else "shaft", "POWER" if power else "SHAFT")
            # 0.15.14: the motor and the VSD are round or square boxes put right next to what they drive: they connect on the side
            # that faces the other end (the shaft of the machine is where the library says; the motor faces the VSD), with ONE
            # elbow, so that a line between two symbols that touch cannot curl round them (the side of the library did: a motor
            # above the drier had its shaft on its left side)
            if sid in pos and tid in pos:
                if power:
                    b = self._facing(pos[tid], self._centre(pos[sid]))
                end = self._at(pos[tid], b) if b else self._centre(pos[tid])
                a = self._facing(pos[sid], end)
            if a:
                elbow = "vertical" if a[1] in (0, 1) and a[0] not in (0, 1) else "horizontal"
                style = style.replace("orthogonalEdgeStyle", "elbowEdgeStyle") + f"elbow={elbow};"
            if a:
                style += f"exitX={a[0]};exitY={a[1]};exitDx=0;exitDy=0;"
            if b:
                style += f"entryX={b[0]};entryY={b[1]};entryDx=0;entryDy=0;"
            (scid, sgid), (tcid, tgid) = objmap[sid], objmap[tid]
            eid, gkey = f"d:{scid}>{tcid}", f"d:{sgid}>{tgid}"
            cell = ET.SubElement(page.root, "mxCell", id=eid, value="", style=style, edge="1", parent="equipment", source=scid, target=tcid)
            if not self._kept_edge(cell, page.id, eid, gkey, (scid, tcid)):
                ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})
            self.drives_drawn += 1

    def _signal_offpage(self, page, here: tuple, far_sid: int, incoming: bool):
        """0.13.14: the connector of a signal whose other end (the PV, the controller or the final element of a loop) is drawn on
        another page: its tag and the unit it is in. One per object and direction on a page; its position is kept."""
        r = self.db.rows("SELECT t.tag15p, c.code || u.code AS unit_full FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                         "JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id WHERE se.id = ? AND se.status = 'active'", (far_sid,))
        if not r or shm.typ_page(page.id):               # the TYP page is every instance: what one of them is wired to is on its own page
            return None
        r = r[0]
        cid = f"xs:{page.id}:{r['tag15p']}:{'in' if incoming else 'out'}"
        if cid not in self._signal_connectors:
            to_page = self.plan.page_of_object(far_sid) or ""
            x, y, w, h = self.prev.get(cid) or (*self._edge_slot(page.id, incoming), 72, 24)
            arrow = "&larr; " if incoming else "&rarr; "
            obj = ET.SubElement(page.root, "object", id=cid, label=f"<b>{r['tag15p']}</b><br>{arrow}{html.escape(r['unit_full'])}", p15_type="offpage_signal",
                                p15_ref=r["tag15p"], to_page=to_page, drawing_no=self.plan.drawing_no(to_page) if to_page else "")
            style = (self.sym.get("terminal_style", "shape=step;html=1;")
                     + "dashed=1;dashPattern=6 3;strokeColor={c};fontColor={c};".format(c=self.sym.get("instrument_color", colors.DEFAULT)))
            c = ET.SubElement(obj, "mxCell", style=style, vertex="1", parent="instrumentation")
            ET.SubElement(c, "mxGeometry", x=f"{x:.1f}", y=f"{y:.1f}", width=f"{w:.1f}", height=f"{h:.1f}", **{"as": "geometry"})
            self._signal_connectors.add(cid)
        return cid, cid

    @staticmethod
    def _range_label(o) -> str:
        """Label of a split range output: '0-50 % rev' (nothing for a plain 0-100 direct output)."""
        if (o["range_low"], o["range_high"]) == (0, 100) and o["action"] == "direct":
            return ""
        txt = f"{o['range_low']:g}-{o['range_high']:g} %"
        return txt + (" rev" if o["action"] == "reverse" else "")

    def _ports(self, page, typical: str, eid: int, part: int = 1, typ: bool = False, off=(0.0, 0.0), move=(0.0, 0.0)):
        """Ports of the typical (those of this part) as off-page connector symbols, on the left (in) / right (out) edge of the
        drawing area of the typical page; on a sheet, where the typical page has them, moved with the block."""
        x1, y1, x2, y2, reserved = self._area(page.id)
        k = self.k
        ports = [p for p in self.db.rows("SELECT * FROM typical_port WHERE typical_code = ? ORDER BY sort", (typical,))
                 if self.plan.part_of_port(typical, p["code"]) == part]
        ins = [p for p in ports if p["direction"] in ("in", "bidir")]      # 0.15.38: a port both ways on the left, drawn without a point
        outs = [p for p in ports if p["direction"] == "out"]
        ports_here = self.page_ports.setdefault(page.id, {})
        for side, lst in (("in", ins), ("out", outs)):
            for i, p in enumerate(lst):
                gid = f"t:{typical}:port:{p['code']}"
                cid = gid if typ else f"i:{eid}:port:{p['code']}"
                ports_here[(eid, p["code"])] = (cid, gid)
                g = (self.typ_geo.get(gid) if not typ else None) or self.prev.get(gid)
                if g:
                    x, y, w, h = g
                else:
                    w, h = 96, 24                          # 0.15.40: room for the code and the line (FEED ← 0021 PROD)
                    x = x1 * k + 20 if side == "in" else x2 * k - 20 - w
                    y = y1 * k + 40 + i * 40
                if typ:
                    self.typ_geo[gid] = (x, y, w, h)
                    self.typ_geo_page[gid] = page.id
                else:
                    x, y = x + off[0], y + off[1]
                    self.cell_off.setdefault(page.id, {})[cid] = off
                    self.cell_move.setdefault(page.id, {})[cid] = move
                way = {"in": self._d("in"), "out": self._d("out"), "bidir": self._d("both ways")}.get(p["direction"], "")
                tip = tip_text([f"{p['code']} — {p['name']}", p["description"], " · ".join(str(x) for x in (way, p["kind"], p["service"], f"DN{p['size']:g}" if p["size"] else "") if x),
                                self._d("port of the typical {code}").format(code=typical)])      # 0.15.46 (point 48)
                obj = ET.SubElement(page.root, "object", id=cid, label=self._port_label(p, eid, typ), p15_type="port",
                                    p15_ref=p["code"], direction=p["direction"], tooltip=tip, p15_flip="0")
                shape = ("shape=hexagon;perimeter=hexagonPerimeter2;size=0.15;" if p["direction"] == "bidir"
                         else "shape=step;perimeter=stepPerimeter;size=0.2;")
                if p["kind"] in ("signal", "power"):           # 0.15.80 (point 65): a signal (or power) port, dashed like the signal lines
                    shape += "dashed=1;dashPattern=4 2;"
                style = (shape + "html=1;whiteSpace=wrap;fontFamily=Liberation Sans;fontSize=7;"
                         "strokeColor=#1a1a1a;fillColor=#ffffff;spacingLeft=4;" + ("flipH=1;" if self.hand_flip.get(gid) else ""))     # 0.16.8: as on the TYP page
                cell = ET.SubElement(obj, "mxCell", style=style, vertex="1", parent="lines")
                ET.SubElement(cell, "mxGeometry", x=f"{x:.1f}", y=f"{y:.1f}", width=f"{w:.1f}", height=f"{h:.1f}", **{"as": "geometry"})

    def _port_label(self, p, eid: int, typ: bool) -> str:
        """0.15.40 (point 31.E): the text of a port — its code, then what joins it: on the page of an instance the number of the line
        of the plant that arrives (FEED ← 0021 PROD), on the TYP page the line of the typical (FEED → L1 PROD); the service of the
        line, else of the port; only what there is (no '?'). The name of the port under it."""
        arrow = {"in": "←", "out": "→"}.get(p["direction"], "↔")
        if typ:
            arrow = {"in": "→", "out": "←"}.get(p["direction"], "↔")      # inside: what enters goes on into the typical
        keys_ = p.keys() if hasattr(p, "keys") else []
        if "kind" in keys_ and p["kind"] in ("signal", "power"):          # 0.15.80 (point 65): what reaches a signal port
            if typ:
                who = [r["role"] for r in self.db.rows(
                    "SELECT DISTINCT se.role FROM calc_input ci JOIN sub_equipment se ON se.id = ci.calc_id WHERE se.equipment_id = ? AND ci.source_port = ? "
                    "UNION SELECT se.role FROM control_loop l JOIN sub_equipment se ON se.id = l.controller_id WHERE se.equipment_id = ? AND l.pv_port = ? ORDER BY 1",
                    (eid, p["code"], eid, p["code"])) if r["role"]]
                more = f"{arrow} {', '.join(who)}" if who else ""
            else:
                ref = f"{eid}:{p['code']}"
                c = self.db.rows("SELECT from_ref, to_ref FROM connection WHERE from_typical = 0 AND (from_ref = ? OR to_ref = ?) ORDER BY id LIMIT 1", (ref, ref))
                more = f"{arrow} {(c[0]['to_ref'] if c[0]['from_ref'] == ref else c[0]['from_ref'])}" if c else ""
            return f"<b>{html.escape(p['code'])}</b>" + (f" {html.escape(more)}" if more else "") + f"<br>{html.escape(p['name'])}"
        ln = self.db.rows("SELECT number, service, typical_local FROM line WHERE status = 'active' AND from_typical = ? "
                          "AND ((from_equipment_id = ? AND from_port = ?) OR (to_equipment_id = ? AND to_port = ?)) ORDER BY number LIMIT 1",
                          (1 if typ else 0, eid, p["code"], eid, p["code"]))
        keys = p.keys() if hasattr(p, "keys") else []
        svc = (ln[0]["service"] if ln and ln[0]["service"] else None) or (p["service"] if "service" in keys else None)
        num = (ln[0]["typical_local"] or f"{ln[0]['number']:04d}") if ln and typ else (f"{ln[0]['number']:04d}" if ln else None)
        more = " ".join(x for x in (f"{arrow} {num}" if num else None, svc) if x)
        return f"<b>{html.escape(p['code'])}</b>" + (f" {html.escape(more)}" if more else "") + f"<br>{html.escape(p['name'])}"

    # ----------------------------------------------------------------- lines (0.11)
    def _end_page(self, l: dict, side: str):
        """Page id where an end of a line lives: the sheet of its object (of the part of the instance it is in) or of the port of an
        instance; None for a terminal (drawn wherever the other end is)."""
        sid = l[f"{side}_sid"]
        if sid:
            return self.plan.page_of_object(sid)
        if l[f"{side}_eid"] and l[f"{side}_port"]:
            return self.plan.page_of_port(l[f"{side}_eid"], l[f"{side}_port"])
        return None

    def _typ_end_page(self, l: dict, side: str) -> str | None:
        """The typical page (part) of an end of a line of a typical (drawn for its first instance)."""
        code = l["typical"]
        sid = l[f"{side}_sid"]
        if sid:
            return shm.typ_page_id(code, self.plan.part_of_role(code, self.db.scalar("SELECT role FROM sub_equipment WHERE id = ?", (sid,))))
        if l[f"{side}_port"]:
            return shm.typ_page_id(code, self.plan.part_of_port(code, l[f"{side}_port"]))
        return None

    def _end_cell(self, page_id: str, l: dict, side: str, typ_page: bool = False):
        """(cell id, geometry id) of an end on a page, or None when it is not on this page."""
        sid, noz = l[f"{side}_sid"], l[f"{side}_nozzle"]
        if sid:
            hit = self.page_objs.get(page_id, {}).get(sid)
            if not hit:
                return None
            cid, gid = hit
            if noz and not self.db.scalar("SELECT 1 FROM component WHERE sub_equipment_id = ? AND name = ?", (sid, noz)):
                noz = None
            return (f"{cid}:{noz}", f"{gid}:{noz}") if noz else (cid, gid)
        if l[f"{side}_port"]:
            return self.page_ports.get(page_id, {}).get((l[f"{side}_eid"], l[f"{side}_port"]))
        return None

    def _inline_cells(self, page_id: str, sid: int):
        """(in cell, out cell) of an in-line object on a page: its first in / out nozzle, else the symbol itself."""
        hit = self.page_objs.get(page_id, {}).get(sid)
        if not hit:
            return None
        cid, gid = hit
        ins = self.db.rows("SELECT name FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' AND direction = 'in' ORDER BY id LIMIT 1", (sid,))
        outs = self.db.rows("SELECT name FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' AND direction = 'out' ORDER BY id LIMIT 1", (sid,))
        root = self.page_info[page_id][2].root if page_id in self.page_info else None

        def drawn(noz):                                  # 0.15.107: an in-line FT drawn as a bubble has no nozzle cells: the line ends on it
            return root is None or root.find(f"./object[@id='{cid}:{noz}']") is not None
        a = (f"{cid}:{ins[0]['name']}", f"{gid}:{ins[0]['name']}") if ins and drawn(ins[0]["name"]) else (cid, gid)
        b = (f"{cid}:{outs[0]['name']}", f"{gid}:{outs[0]['name']}") if outs and drawn(outs[0]["name"]) else (cid, gid)
        return a, b

    def _line_style(self, l: dict) -> str:
        """0.15.19: no arrowhead on a process line: the
        style of symbols.json says endArrow=none; the signal lines of the instruments and the off-page connectors keep theirs."""
        color, width, dash = "#000000", 1.0, None
        for g in self.styles.get("groups", []):
            if g["id"] == l["style_group"]:
                color = g.get("color", color)
                w = g.get("width", 1)
                width = float(w.get(l["rank"], w.get("main", 1)) if isinstance(w, dict) else w)
                dash = g.get("dash")
        style = self.sym.get("line_style", "edgeStyle=orthogonalEdgeStyle;html=1;") + f"strokeColor={color};strokeWidth={width:g};"
        if dash:
            style += f"dashed=1;dashPattern={dash};"
        return style

    def _lines(self, mxfile):
        """Every active line on every page where one of its ends is: nozzle -> in-line objects -> nozzle. The end on another
        page becomes an off-page connector; a terminal end becomes a terminal symbol. The pages of a typical get the lines of
        its first instance drawn by role (label without the number) — drawn first: the instance blocks follow their layout."""
        self._lines_draw(self._rows if getattr(self, "_rows", None) is not None else self._line_rows())

    def _line_rows(self) -> list:
        """The active lines with their ends, in-line objects and taps (0.15.48: read once, for the relayout and the drawing)."""
        from .. import piping
        rows = []
        for r in self.db.rows("SELECT * FROM v_line WHERE status = 'active' ORDER BY number"):
            raw = self.db.rows("SELECT from_sub_equipment_id, to_sub_equipment_id, from_equipment_id, to_equipment_id, from_terminal_id, to_terminal_id, "
                               "typical_code FROM line WHERE id = ?", (r["line_id"],))[0]
            d = dict(r)
            d.update(from_sid=raw["from_sub_equipment_id"], to_sid=raw["to_sub_equipment_id"], from_eid=raw["from_equipment_id"], to_eid=raw["to_equipment_id"],
                     from_term=raw["from_terminal_id"], to_term=raw["to_terminal_id"])
            d["name"] = piping.line_name(d, self.db.scalar("SELECT value FROM meta WHERE key = 'line_name'"))
            d["label"] = piping.line_label(self.db, d)
            d["inline"] = [x["sub_equipment_id"] for x in self.db.rows("SELECT sub_equipment_id FROM line_inline WHERE line_id = ? ORDER BY sort", (r["line_id"],))]
            d["taps"] = [dict(x) for x in self.db.rows("SELECT name, role, after_sub_equipment_id AS after, sub_equipment_id AS sid, note FROM line_tap "
                                                       "WHERE line_id = ? ORDER BY sort, name", (r["line_id"],))]
            rows.append(d)
        return rows

    def _lines_draw(self, rows):
        for l in rows:                    # the TYP pages: the lines of the first instance, drawn by role
            if not l["typical"]:
                continue
            first = self.db.scalar("SELECT id FROM equipment WHERE typical_code = ? AND status = 'active' ORDER BY n LIMIT 1", (l["typical"],))
            owners = {self.db.scalar("SELECT equipment_id FROM sub_equipment WHERE id = ?", (sid,)) for sid in (l["from_sid"], l["to_sid"]) if sid}
            owners |= {eid for eid in (l["from_eid"], l["to_eid"]) if eid}
            if first and owners == {first}:
                for pid in {self._typ_end_page(l, "from"), self._typ_end_page(l, "to")} - {None}:
                    if pid in self.page_info:
                        self._draw_line(pid, l, False, typ=True)
        for l in rows:
            pages = {self._end_page(l, "from"), self._end_page(l, "to")} - {None}
            for pid in pages:
                if pid in self.page_info:
                    self._draw_line(pid, l, bool(l["typical"]))

    def _draw_line(self, page_id: str, l: dict, instance: bool, typ: bool = False):
        page = self.page_info[page_id][2]
        num = l["number4"]
        here = self.parked.get(page_id, set())
        waiting = self._parked_line(page_id, l)        # 0.15.30 (point 18): an end in the parking: drawn when it is moved out
        if waiting:
            self.lines_parked += 1
            # 0.16.46 (issue #4, I-052): only the pieces that touch a parked object wait; the others stay drawn
            if all(s_ in here for s_ in (l["from_sid"], l["to_sid"]) if s_) and not any(s_ not in here for s_ in l["inline"]) \
                    and (l["from_sid"] or l["to_sid"]):
                return
        taps = [t for t in l.get("taps", []) if self._tap_here(page_id, l, t, typ)]      # 0.16.8
        if not typ:
            self._line_view(page_id, l)
            for t in l.get("taps", []):                 # a tap this page had and does not draw any more: the piece that ended there starts again
                if t not in taps:
                    for eid in [k_ for k_, v in self.prev_edge_target.items() if v == f"p:{num}:{t['name']}"]:
                        self.prev_edges.pop(eid, None)
        ends = []
        for side in ("from", "to"):
            cell = self._end_cell(page_id, l, side, typ)
            if cell is None:
                if l[f"{side}_term"]:
                    cell = self._terminal(page, page_id, l, side)
                else:
                    cell = self._offpage(page, page_id, l, side, instance, typ)
            ends.append(cell)
        chain = [ends[0]]
        owner = [l["from_sid"]]                      # 0.16.46: the object of each element of the chain (None: a terminal, a connector)
        seg_of = {None: 0}                           # in-line object -> the piece of line that leaves it (0.13.1: where its taps are)
        for sid in l["inline"]:
            pair = self._inline_cells(page_id, sid)
            if pair:
                chain += [pair[0], pair[1]]
                owner += [sid, sid]
            seg_of[sid] = len(chain) // 2
        chain.append(ends[1])
        owner.append(l["to_sid"])
        style = self._line_style(l)
        local = l.get("typical_local") or ""
        if typ:              # 0.15.29 (point 21): 'L7', then the DN only when there is one, then the service — never 'DN?'
            label = " ".join(x for x in (local, f"DN{l['dn']}" if l["dn"] else "", l["service"] or "") if x)
        else:
            label = l["label"]
            if local and instance:                   # the line of the typical it comes from, for whoever reads the file (not drawn)
                style += f"p15typline={local};"
        pieces = []                                  # (id, geometry key, source, target, segment, first piece of it, ends at a tap, segment without taps)
        keys = []                                    # 0.15.48: (object before, object after) of each piece
        stubs = []                                   # 0.16.46: (cell of the placed end, tag of the parked object) of a piece that waits
        for k in range(0, len(chain) - 1, 2):
            (scid, sgid), (dcid, dgid) = chain[k], chain[k + 1]
            seg = k // 2
            if waiting and (owner[k] in here or owner[k + 1] in here):      # 0.16.46: this piece waits for an object in the parking
                for mine_, other in ((k, k + 1), (k + 1, k)):
                    if owner[mine_] not in here and owner[other] in here:
                        stubs.append((chain[mine_][0], self.db.tag(owner[other])))
                continue
            eid = f"l:{num}:{seg}" if not typ else f"l:t:{l['typical']}:{sgid}>{dgid}:{seg}"
            gkey = f"l:t:{l['typical']}:{sgid}>{dgid}:{seg}" if l["typical"] and (instance or typ) else eid
            # a tap is a point of the line: the piece up to the first tap keeps the id (and the route) of the whole segment,
            # every piece that leaves a tap is named after it — a tap added later moves no other id
            src, first, prev_tap = scid, True, None
            sg = sgid                                # 0.15.48: what the piece joins, as on the TYP page for an instance (the relayout)
            mine = [t for t in taps if seg_of.get(t["after"], 0) == seg and (typ or not self._tap_waits(page_id, t, num))]   # 0.15.100
            for n_, tp in enumerate(mine):
                tcid = self._tap(page, page_id, l, tp, typ, instance, f"{sgid}>{dgid}", n_)
                tg = f"p:t:{l['typical']}:{sgid}>{dgid}:{tp['name']}" if l["typical"] and (instance or typ) else tcid
                pieces.append((eid if first else f"{eid}:{prev_tap}", gkey if first else f"{gkey}:{prev_tap}", src, tcid, seg, first, True, False))
                keys.append((obj_of(sg), obj_of(tg)))
                src, first, prev_tap, sg = tcid, False, tp["name"], tg
            pieces.append((eid if first else f"{eid}:{prev_tap}", gkey if first else f"{gkey}:{prev_tap}", src, dcid, seg, first, False, not mine))
            keys.append((obj_of(sg), obj_of(dgid)))
        live = {tp["name"] for tp in l.get("taps", [])}
        for cid_, tag_ in stubs:
            self._waiting_stub(page, page_id, l, cid_, tag_, style)
        labelled = False
        for (eid, gkey, scid, dcid, seg, first, to_tap, whole), pkeys in zip(pieces, keys):
            self._join_removed_taps(((eid, eid if first else eid.rsplit(":", 1)[0]), (gkey, gkey if first else gkey.rsplit(":", 1)[0])), live)    # 0.15.28
            cell = ET.SubElement(page.root, "mxCell", id=eid, value=html.escape(label) if first and not labelled else "", style=style,
                                 edge="1", parent="lines", source=scid, target=dcid)
            labelled = labelled or first
            hk = ("t", page_id, l["from_ref"], l["to_ref"]) if typ else ("u", page_id, l["number"])
            hand = self.hand_geo.get(hk)
            if self._route_plan(cell, page_id, eid, gkey, scid, dcid, pkeys, instance and not typ):     # 0.15.30: a new object in the line, its route cut
                pass
            elif self._kept_edge(cell, page_id, eid, gkey, (scid, dcid)):
                pass
            elif whole and hand and seg < len(hand) and hand[seg][0] is not None:       # 0.11.13: the waypoints of the line drawn by hand
                g = copy.deepcopy(hand[seg][0])
                pts = g.find("./Array[@as='points']")
                if hand[seg][1] and pts is not None:
                    kids = list(pts)
                    for k_ in kids:
                        pts.remove(k_)
                    pts.extend(reversed(kids))
                for k_ in list(g):
                    if k_.get("as") in ("sourcePoint", "targetPoint"):
                        g.remove(k_)
                cell.append(g)
                self.registered += 1
            else:
                ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})
            self.lines_drawn += 1

    def _waiting_stub(self, page, page_id: str, l: dict, cid: str, tag: str, style: str) -> None:
        """0.16.46 (issue #4, I-052): the piece of a line that waits for an object in the parking is not drawn; on the side that is
        drawn a short dashed stub leaves the object, outwards, with the tag of the parked object ('→ 30010TEE003') — the line is
        not missing, it waits. Written again at every Generate; gone when the object is moved out of the parking."""
        node = page.root.find(f"./object[@id='{cid}']")
        if node is None:
            return
        ng = node.find("mxCell/mxGeometry")
        parent = page.root.find(f"./object[@id='{node.find('mxCell').get('parent')}']")
        pg = parent.find("mxCell/mxGeometry") if parent is not None else None
        if ng is None:
            return
        nx, ny = float(ng.get("x", 0)) + float(ng.get("width", 0)) / 2, float(ng.get("y", 0)) + float(ng.get("height", 0)) / 2
        dx, dy = 1.0, 0.0
        if pg is not None:                                   # a nozzle: absolute, and outwards from the side of its symbol it is on
            px, py, pw, ph = (float(pg.get(k_, 0)) for k_ in ("x", "y", "width", "height"))
            fx, fy = (nx / pw if pw else 0.5), (ny / ph if ph else 0.5)
            side = min((("l", fx), ("r", 1 - fx), ("t", fy), ("b", 1 - fy)), key=lambda t: t[1])[0]
            dx, dy = {"l": (-1, 0), "r": (1, 0), "t": (0, -1), "b": (0, 1)}[side]
            nx, ny = px + nx, py + ny
        sid, ex, ey = f"lw:{l['number4']}:{cid}", nx + dx * 30, ny + dy * 30
        cell = ET.SubElement(page.root, "mxCell", id=sid, value="", style=style + "dashed=1;dashPattern=3 3;endArrow=none;", edge="1",
                             parent="lines", source=cid)
        g = ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})
        ET.SubElement(g, "mxPoint", x=f"{ex:.1f}", y=f"{ey:.1f}", **{"as": "targetPoint"})
        text = f"→ {tag}"                                     # beyond the end of the stub, away from the object
        tw, th = len(text) * 3.4 + 4, 8
        tx = ex + 2 if dx > 0 else ex - 2 - tw if dx < 0 else ex - tw / 2
        ty = ey + 2 if dy > 0 else ey - 2 - th if dy < 0 else ey - th / 2
        align = "left" if dx > 0 else "right" if dx < 0 else "center"
        obj = ET.SubElement(page.root, "object", id=f"{sid}:t", label=html.escape(text), p15_type="line_waiting", p15_ref=l["number4"])
        tc = ET.SubElement(obj, "mxCell", style=f"text;html=1;align={align};verticalAlign=middle;fontSize=6;fontFamily=Liberation Sans;fontColor=#555555;"
                                                "strokeColor=none;fillColor=none;whiteSpace=nowrap;", vertex="1", parent="lines")
        ET.SubElement(tc, "mxGeometry", x=f"{tx:.1f}", y=f"{ty:.1f}", width=f"{tw:.1f}", height=f"{th}", **{"as": "geometry"})

    def _join_removed_taps(self, keys: tuple, live: set) -> None:
        """0.15.28 (point 20): a piece of line that ended at a tap now removed (Delete tap) keeps its route and takes on that of the
        piece that left the removed tap — through the place of the tap — so the line drawn by hand is still the line drawn by hand.
        The pieces after a tap are named '<segment>:<tap>' (_draw_line): the piece that left tap T of this segment is '<base>:T'."""
        for key, base in dict.fromkeys(keys):
            if key not in self.prev_edges:
                continue
            g = self.prev_edges[key]
            target, joined = self.prev_edge_target.get(key, ""), False
            while target.startswith("p:"):
                tap = target.rsplit(":", 1)[1]
                nxt = f"{base}:{tap}"
                if tap in live or nxt not in self.prev_edges:
                    break
                g = copy.deepcopy(g)
                pts = g.find("./Array[@as='points']")
                if pts is None:
                    pts = ET.SubElement(g, "Array", **{"as": "points"})
                where = self.prev.get(target)
                if where:
                    ET.SubElement(pts, "mxPoint", x=f"{where[0] + where[2] / 2:.1f}", y=f"{where[1] + where[3] / 2:.1f}")
                after = self.prev_edges[nxt].find("./Array[@as='points']")
                for pt in list(after) if after is not None else []:
                    pts.append(copy.deepcopy(pt))
                target, joined = self.prev_edge_target.get(nxt, ""), True
            if joined:
                self.prev_edges[key] = g
            return

    def _tap(self, page, page_id: str, l: dict, tp: dict, typ: bool, instance: bool, ends: str, n: int) -> str:
        """0.13.1: a tap of a line — a small dot the line passes through, named T1, T2…; the object mounted on it is joined to
        it by a thin line (_mounts). Placed under its object the first time, then where the user drags it (on a typical: the
        place on the TYP page is the place on every instance block, moved with the block)."""
        num = l["number4"]
        key = f"p:t:{l['typical']}:{ends}:{tp['name']}"
        cid = key if typ else f"p:{num}:{tp['name']}"
        gid = key if l["typical"] and (instance or typ) else cid
        s = self.sym.get("tap_size", 6)
        off = (0.0, 0.0)
        if instance and l["typical"] and not typ:      # moved with the block of its instance
            sid0 = l["from_sid"] or l["to_sid"]
            hit = self.page_objs.get(page_id, {}).get(sid0)
            off = self._delta(page_id, hit[0], "off") if hit else (0.0, 0.0)
            off = off or (0.0, 0.0)
        g = (self.typ_geo.get(gid) if instance and not typ else None) or self.prev.get(gid) or self.prev.get(cid)
        if g and not (instance or typ) and self._in_parking(page_id, g):     # 0.15.100: a tap left in the parking: on its object again
            g = None
        if g:
            x, y = g[0] + off[0], g[1] + off[1]
        else:
            pos = self.page_pos.get(page_id, {}).get(tp["sid"])
            if pos:                                  # under its object
                x, y = pos[0] + pos[2] / 2 - s / 2, pos[1] + pos[3] + 34
            else:                                    # open, or its object is on another page: a row at the top of the drawing area
                x1, y1, _x2, _y2, _res = self._area(page_id)
                k_ = self._slots.setdefault((page_id, "tap"), 0)
                self._slots[(page_id, "tap")] = k_ + 1
                x, y = x1 * self.k + 140 + k_ * 26, y1 * self.k + 236
        if typ:
            self.typ_geo[key] = (x, y, s, s)
        elif instance and l["typical"]:
            self.cell_off.setdefault(page_id, {})[cid] = off
        item = self.db.tag(tp["sid"]) if tp["sid"] else ""
        ref = f"L{num}:{tp['name']}"
        on_page = tp["sid"] in self.page_objs.get(page_id, {})
        text = tp["name"] if on_page or not item else f"{tp['name']} {item}"         # the object is elsewhere: the tap names it
        obj = ET.SubElement(page.root, "object", id=cid, label=html.escape(text if not typ else tp["name"]), p15_type="tap", p15_ref=ref if not typ else tp["name"],
                            role=tp["role"] or "", item=item if not typ else "", tooltip=" ".join(x for x in (ref if not typ else "", tp["role"] or "", item if not typ else "", tp["note"] or "") if x))
        c = ET.SubElement(obj, "mxCell", style=self.sym.get("tap_style", "ellipse;aspect=fixed;fillColor=#000000;"), vertex="1", parent="lines")
        ET.SubElement(c, "mxGeometry", x=f"{x:.1f}", y=f"{y:.1f}", width=f"{s}", height=f"{s}", **{"as": "geometry"})
        self.taps_drawn += 1
        self.page_taps.setdefault(page_id, {})[tp["sid"]] = (cid, gid)
        return cid

    def _mount_cell(self, page_id: str, sid: int):
        """The side of a mounted object that goes on the nozzle: its connection (rank mount), else its inlet, else the symbol —
        a bubble has no nozzle cells: the bubble itself."""
        cid, gid = self.page_objs[page_id][sid]
        if self.db.scalar("SELECT class_code FROM sub_equipment WHERE id = ?", (sid,)) in self.instruments:
            return cid, gid
        side = self.db.scalar("SELECT mounted_side FROM sub_equipment WHERE id = ?", (sid,))      # 0.15.55: chosen or proposed at Load
        noz = [{"name": side}] if side else self.db.rows("SELECT name FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' "
                                                          "ORDER BY (rank IS 'mount') DESC, (direction IS 'in') DESC, id LIMIT 1", (sid,))
        if noz and page_id in self.page_info and self.page_info[page_id][2].root.find(f"./object[@id='{cid}:{noz[0]['name']}']") is not None:
            return f"{cid}:{noz[0]['name']}", f"{gid}:{noz[0]['name']}"
        return cid, gid

    def _mounts(self):
        """0.13.1: the thin line from a mounted object to what carries it — a nozzle of another object on the same page, or a
        tap of a line. Nothing when the two are on different pages (the tap then names its object)."""
        style = self.sym.get("mount_style", "edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;endArrow=none;strokeWidth=0.75;")
        # 0.14.6.1: an instrument goes on its nozzle or tap with an instrumentation line (dashed, its colour, layer
        # Instrumentation); a drain valve, a PSV, a cap keep the thin black line on the layer Lines
        style_inst = self.sym.get("mount_style_instrument", style)
        cls_of = {r["id"]: r["class_code"] for r in self.db.rows("SELECT id, class_code FROM sub_equipment WHERE mounted_on_id IS NOT NULL "
                                                                  "OR id IN (SELECT sub_equipment_id FROM line_tap WHERE sub_equipment_id IS NOT NULL)")}
        for page_id, objs in self.page_objs.items():
            if page_id not in self.page_info:
                continue
            root = self.page_info[page_id][2].root
            targets = {}
            for sid, (cid, gid) in self.page_taps.get(page_id, {}).items():
                if sid in objs:
                    targets[sid] = (cid, gid)
            for sid in objs:
                r = self.db.rows("SELECT mounted_on_id AS host, mounted_on_nozzle AS noz FROM sub_equipment WHERE id = ?", (sid,))
                if r and r[0]["host"] in objs and sid not in targets:
                    hcid, hgid = objs[r[0]["host"]]
                    if root.find(f"./object[@id='{hcid}:{r[0]['noz']}']") is not None:
                        targets[sid] = (f"{hcid}:{r[0]['noz']}", f"{hgid}:{r[0]['noz']}")
                    else:                            # the host is a bubble or the nozzle is not drawn: the object itself
                        targets[sid] = (hcid, hgid)
            parked = self.parked.get(page_id, set())
            for sid, (tcid, _tgid) in targets.items():
                host = self.db.scalar("SELECT mounted_on_id FROM sub_equipment WHERE id = ?", (sid,))
                if sid in parked or host in parked:            # 0.15.30: in the parking, its link is drawn when it is moved out
                    continue
                scid, sgid = self._mount_cell(page_id, sid)
                eid, gkey = f"m:{objs[sid][0]}", f"m:{objs[sid][1]}"
                inst = self.is_instrument(cls_of.get(sid) or "")
                cell = ET.SubElement(root, "mxCell", id=eid, value="", style=style_inst if inst else style, edge="1",
                                     parent="instrumentation" if inst else "lines", source=scid, target=tcid)
                if not self._kept_edge(cell, page_id, eid, gkey, (scid, tcid)):
                    ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})
                self.mounts_drawn += 1

    def _edge_slot(self, page_id: str, side_in: bool) -> tuple[float, float]:
        """Next free slot on the left (in) or right (out) margin of the drawing area for a terminal / off-page connector."""
        x1, y1, x2, y2, reserved = self._area(page_id)
        k = self.k
        n = self._slots.setdefault((page_id, side_in), 0)
        w = 72
        x = x1 * k + 20 if side_in else x2 * k - 20 - w
        taken = self._taken.setdefault(page_id, set())
        while (round(x), round(y1 * k + 260 + n * 40)) in taken:
            n += 1
        self._slots[(page_id, side_in)] = n + 1
        y = y1 * k + 260 + n * 40
        taken.add((round(x), round(y)))
        return x, y

    def _terminal(self, page, page_id: str, l: dict, side: str):
        tid = l[f"{side}_term"]
        t = self.db.rows("SELECT code, name, direction FROM terminal WHERE id = ?", (tid,))[0]
        gid = cid = f"b:{page_id}:{t['code']}"           # one symbol per terminal and page, its position kept per page
        root = page.root
        if root.find(f"./object[@id='{cid}']") is not None:
            return cid, gid
        x, y, w, h = self.prev.get(cid) or (*self._edge_slot(page_id, side == "from"), 72, 24)
        obj = ET.SubElement(root, "object", id=cid, label=f"<b>{html.escape(t['code'])}</b><br>{html.escape(t['name'])}", p15_type="terminal", p15_ref=t["code"])
        style = self.sym.get("terminal_style", "shape=step;html=1;")
        c = ET.SubElement(obj, "mxCell", style=style, vertex="1", parent="lines")
        ET.SubElement(c, "mxGeometry", x=f"{x:.1f}", y=f"{y:.1f}", width=f"{w:.1f}", height=f"{h:.1f}", **{"as": "geometry"})
        return cid, gid

    def _role_ref(self, l: dict, side: str) -> str:
        """An end of a line of a typical by role: 'separator:N1', 'port:VAP'."""
        sid = l[f"{side}_sid"]
        if sid:
            role = self.db.scalar("SELECT role FROM sub_equipment WHERE id = ?", (sid,)) or str(sid)
            return f"{role}:{l[f'{side}_nozzle']}" if l[f"{side}_nozzle"] else role
        return f"port:{l[f'{side}_port']}" if l[f"{side}_port"] else "?"

    def _offpage(self, page, page_id: str, l: dict, side: str, instance: bool, typ: bool = False):
        """The other end of the line is on another page: a connector that names the drawing number of that sheet. A line of a
        typical between two parts: on the typical pages it names the other part; on the sheets it follows their layout."""
        other = self._typ_end_page(l, side) if typ else self._end_page(l, side)
        dno = self.plan.drawing_no(other) if other else ""
        tkey = f"x:t:{l['typical']}:{self._role_ref(l, 'from')}>{self._role_ref(l, 'to')}:{side}" if l["typical"] else None
        cid = tkey if typ else f"x:{l['number4']}:{side}"
        root = page.root
        if root.find(f"./object[@id='{cid}']") is not None:
            return cid, cid
        off = (0.0, 0.0)
        g = None
        if instance and tkey and not typ:                        # the place it has on the typical page, moved with the block
            near = l["to_sid"] if side == "from" else l["from_sid"]
            hit = self.page_objs.get(page_id, {}).get(near)
            off = (self._delta(page_id, hit[0], "off") if hit else None) or (0.0, 0.0)
            g = self.typ_geo.get(tkey) or self.prev.get(tkey)
            if g:
                self.cell_off.setdefault(page_id, {})[cid] = off
        if g is None and self.prev_page.get(cid) in (None, page_id):       # a connector that was on another sheet gets a free slot here
            g = self.prev.get(cid)
        x, y, w, h = g if g else (*self._edge_slot(page_id, side == "from"), 72, 24)
        x, y = x + off[0], y + off[1]
        if typ:
            self.typ_geo[cid] = (x, y, w, h)
        arrow = "&larr; " if side == "from" else "&rarr; "
        head = html.escape(self._role_ref(l, "to" if side == "from" else "from")) if typ else l["number4"]
        obj = ET.SubElement(root, "object", id=cid, label=f"<b>{head}</b><br>{arrow}{html.escape(dno)}", p15_type="offpage", p15_ref=l["number4"] if not typ else head,
                            to_page=other or "", drawing_no=dno)
        style = self.sym.get("terminal_style", "shape=step;html=1;")
        c = ET.SubElement(obj, "mxCell", style=style, vertex="1", parent="lines")
        ET.SubElement(c, "mxGeometry", x=f"{x:.1f}", y=f"{y:.1f}", width=f"{w:.1f}", height=f"{h:.1f}", **{"as": "geometry"})
        return cid, cid

    # ---------------------------------------------------------------- fit (0.14.2)
    def _fit(self, mxfile):
        """Does what is drawn on each sheet stay inside the drawing area of its format, off the title-block corner? Else the
        smallest format where it would. Hand-drawn cells count; nozzles and cells of the frame do not."""
        for diag in mxfile.iter("diagram"):
            pid = diag.get("id") or ""
            if pid not in self.page_fmt:
                continue
            rects = []
            for e in diag.find("./mxGraphModel/root"):
                c = e if e.tag == "mxCell" else e.find("mxCell")
                g = c.find("mxGeometry") if c is not None else None
                if g is None or c.get("vertex") != "1" or c.get("parent") not in DRAWN_LAYERS | TEXT_LAYERS | {"notes"} or (e.get("id") or "").startswith("note-"):
                    continue
                x, y, w, h = (float(g.get(a, 0)) for a in ("x", "y", "width", "height"))
                rects.append((x, y, x + w, y + h))
            fmt, typical = self.page_fmt[pid]
            self.fit[pid] = {"format": fmt, "fits": self._fits(rects, fmt, typical), "needs": None, "typical": typical}
            if not self.fit[pid]["fits"]:
                self.fit[pid]["needs"] = next((f for f in shm.FORMATS if self._fits(rects, f, typical)), None)
        for pid, off in self.block_off.items():           # the offsets of the instance blocks: the next update moves their edges
            diag = next((d for d in mxfile.iter("diagram") if d.get("id") == pid), None)
            cell0 = diag.find("./mxGraphModel/root/object[@id='0']") if diag is not None else None
            if cell0 is not None and off:
                cell0.set("p15_blocks", _blocks_text(off))

    def _fits(self, rects, fmt: str, typical: bool) -> bool:
        x1, y1, x2, y2, res = self._fmt(fmt, typical)[1].drawing_area()
        k = self.k
        area = (x1 * k, y1 * k, x2 * k, y2 * k)
        corner = (res[0] * k, res[1] * k, res[2] * k, res[3] * k)
        return all(r[0] >= area[0] - 1 and r[1] >= area[1] - 1 and r[2] <= area[2] + 1 and r[3] <= area[3] + 1 and not _overlap(r, corner) for r in rects)

    # ---------------------------------------------------------------- write
    OBJECT_ID = re.compile(r"^[oit]:")           # objects of the unit pages, of the instance pages, of the typical pages (and their nozzles)

    def gaps(self, path: Path) -> tuple[list[str], list[str]]:
        """0.13.13: (ids the drawing shows and the database no longer has, ids the database has and the drawing does not show).
        Nothing is written. A drawing saved from an old copy left open in draw.io, or not generated again after a change of
        the models, is found this way — whatever the dates of the files say."""
        from . import extras
        try:
            shown = {e.get("id") for e in ET.parse(path).getroot().iter() if e.get("id") and self.OBJECT_ID.match(e.get("id"))}
        except (ET.ParseError, OSError):
            return [], []
        self.layouts = extras.load_layouts(self)
        wanted = {e.get("id") for e in self.build().iter() if e.get("id") and self.OBJECT_ID.match(e.get("id"))}
        return sorted(shown - wanted), sorted(wanted - shown)

    def dry_run(self, path: Path | None) -> ET.Element:
        """0.14.2: the drawing as `write` would make it, nothing written (the tab Sheets asks it whether every sheet fits)."""
        from . import extras
        if path is not None and path.exists():
            self.load_previous(path)
        self.layouts = extras.load_layouts(self)
        return self.build()

    def write(self, path: Path) -> Path:
        if path.exists():
            from ..renames import pending           # 0.10.8: old tags still in the drawing -> its hand layout would be lost
            left = pending(self.db)
            if left:
                raise ValueError(_("tags were changed by the migration and these files still carry the old ones: {files} — run  openpnid renames --apply  first (otherwise the hand layout of the drawing is lost)").format(files=", ".join(left)))
            self.load_previous(path)
        from . import extras
        self.layouts = extras.load_layouts(self)                   # 0.11.13: layout layer of imported typicals
        tree = ET.ElementTree(self.build())
        try:                                                       # 0.15.30: what is in the parking, for the Check
            self.db.con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('pid_parked', ?)", (json.dumps(self.parked_tags),))
            self.db.con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('pid_lines_waiting', ?)", (json.dumps(self.lines_waiting),))
            self.db.con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('pid_lone_connectors', ?)", (json.dumps(getattr(self, "lone_connectors", [])),))
            self.db.con.commit()
        except sqlite3.Error:
            pass
        ET.indent(tree)
        path.parent.mkdir(parents=True, exist_ok=True)
        from ..drawing_history import before_write          # 0.15.33: the drawing as it was, into its history
        self.history = before_write(self.db, path, self.history_why or _("before Generate"))
        tree.write(path, encoding="utf-8", xml_declaration=False)
        return path
