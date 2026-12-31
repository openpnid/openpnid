"""ODF spreadsheet (.ods) exports, no external libraries.

OdsBook        base: list of Sheet -> .ods (styles, A4 landscape, formulas with cached values)
UtilityListODS utility consumption list
StreamListODS  stream list of the PFD: recorded values and compositions, one sheet per operating case
ViewsODS       read-only dump of every database view, one sheet per view (+ index)
InterlockODS   interlocks (0.10): list, cause & effect matrix, truth tables
LineListODS    line list (0.11): Lines (one row per line, values of the master case), Cases (line x case), Networks

UtilityListODS sheets:
  Sizing   one row per utility: total per case (formulas reading the case sheets),
           sizing load = MAX over the cases, and the case that gives it
  <CASE>   one sheet per operating case: consumption of every equipment per utility,
           totals as SUM formulas; assumptions in orange with '*'

Values come from the project database (recorded by the balance model); the sheets are reports:
edit balance_model.json (Balance page of the dashboard), not these files.
"""

import html
import json
import re
import zipfile
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from .db import ProjectDB
from .i18n import ct, doc_lang, for_lang

STYLE_FILE = Path(__file__).resolve().parent / "drawio_styles.json"


def _col(n: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA."""
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


class Sheet:
    """Rows of cells: each cell is (value, style) or None; value str/float or ('=', formula)."""

    def __init__(self, name: str, widths_cm: list[float]):
        self.name, self.widths, self.rows = name, widths_cm, []

    def add(self, *cells):
        self.rows.append(list(cells))
        return len(self.rows)            # 1-based row number


class OdsBook:
    """Base writer: subclasses implement build() -> list[Sheet]."""

    def __init__(self, db: ProjectDB):
        self.db = db
        self.colors = json.loads(STYLE_FILE.read_text(encoding="utf-8"))["colors"]

    def build(self) -> list[Sheet]:
        raise NotImplementedError

    # ----------------------------------------------------------------- ODF
    def _content(self, sheets: list[Sheet]) -> str:  # noqa: C901
        return _content(self, sheets)

    PORTRAIT = False                 # 0.11.9: a book may ask for A4 portrait and its own page header / footer
    HEADER = None                    # None = the sheet name
    FOOTER = None                    # None = "<company> – page / count" (0.15.117: the company of the project, settings.letterhead_default)

    def _styles(self) -> str:
        from .settings import letterhead_default
        company = letterhead_default(self.db.config)["company"] if self.db is not None else ""
        return _styles(self.PORTRAIT, self.HEADER, self.FOOTER, company)

    def write(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._zip(path)
        return path

    def to_bytes(self, sheets: list | None = None) -> bytes:
        """0.17.4 (point 97): the same document in memory (a download made from the database, nothing written); sheets: already built."""
        import io
        buf = io.BytesIO()
        self._zip(buf, sheets)
        return buf.getvalue()

    def _zip(self, target, sheets: list | None = None) -> None:
        manifest = """<?xml version="1.0" encoding="UTF-8"?>
<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">
 <manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>
 <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>
 <manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>
</manifest:manifest>"""
        with zipfile.ZipFile(target, "w") as z:
            z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.oasis.opendocument.spreadsheet")  # stored, first
            z.writestr("META-INF/manifest.xml", manifest, compress_type=zipfile.ZIP_DEFLATED)
            z.writestr("content.xml", self._content(self.build() if sheets is None else sheets), compress_type=zipfile.ZIP_DEFLATED)
            z.writestr("styles.xml", self._styles(), compress_type=zipfile.ZIP_DEFLATED)


class UtilityListODS(OdsBook):

    # ---------------------------------------------------------------- data
    def build(self) -> list[Sheet]:
        db = self.db
        p = db.rows("SELECT * FROM project")[0]
        cases = db.rows("SELECT * FROM operating_case ORDER BY sort, code")
        utils = db.rows("SELECT * FROM utility ORDER BY sort, code")
        equipment = db.rows("SELECT e.id, e.name, c.code || u.code AS unit FROM equipment e "
                            "JOIN unit u ON u.id = e.unit_id JOIN cell c ON c.id = u.cell_id "
                            "WHERE e.status = 'active' ORDER BY c.code, u.code, e.id")
        old_eq = db.existing()["equipment"]                  # 0.16.55 (issue #31): an existing equipment still consumes
        cons = {}
        for r in db.rows("SELECT uc.equipment_id, oc.code AS case_code, ut.code AS ucode, uc.value, uc.source "
                         "FROM utility_consumption uc JOIN operating_case oc ON oc.id = uc.case_id "
                         "JOIN utility ut ON ut.id = uc.utility_id"):
            cons[(r["equipment_id"], r["case_code"], r["ucode"])] = (r["value"], r["source"])
        _d = for_lang(doc_lang(db.config))
        title = f"{p['code']} — {p['name']}"
        today = date.today().isoformat()
        note = _d("Values in orange (*) are assumptions. Source: project database "
                  "(utility consumptions recorded in the balance model). Generated {date} by OpenPnID.").format(date=today)

        first_util_col = 3                                    # A unit, B #, C equipment, D.. utilities
        total_row = {}                                        # case -> row of the totals
        totals = {}                                           # (case, utility) -> cached total
        case_sheets = []
        for oc in cases:
            sh = Sheet(oc["code"], [1.8, 1.0, 6.5] + [2.6] * len(utils) + [1.6])
            sh.add((title, "title"))
            sh.add((_d("Utility consumptions — case {code}: {name}").format(code=oc["code"], name=oc["name"]), "subtitle"))
            sh.add((oc["description"] or "", "text"))
            sh.add()
            sh.add((_d("Unit"), "head"), ("#", "head"), (_d("Equipment"), "head"),
                   *[(f"{u['code']} [{u['uom']}]", "head") for u in utils], (_d("Scope"), "head"))      # 0.16.55 (issue #31)
            first = len(sh.rows) + 1
            for e in equipment:
                row = [(e["unit"], "text"), (float(e["id"]), "int"), (e["name"], "text")]
                for u in utils:
                    v = cons.get((e["id"], oc["code"], u["code"]))
                    row.append(None if v is None else (float(v[0]), "num_ass" if v[1] == "assumption" else "num"))
                row.append((_d("existing") if e["id"] in old_eq else _d("new"), "text"))
                sh.add(*row)
            last = len(sh.rows)
            tot = [(_d("Total"), "total_text"), None, None]
            for j, u in enumerate(utils):
                col = _col(first_util_col + j)
                t = sum(cons[(e["id"], oc["code"], u["code"])][0] for e in equipment
                        if (e["id"], oc["code"], u["code"]) in cons)
                totals[(oc["code"], u["code"])] = t
                tot.append((("=", f"SUM([.{col}{first}:.{col}{last}])", t), "total_num"))
            total_row[oc["code"]] = sh.add(*tot)
            sh.add()
            sh.add((note, "note"))
            case_sheets.append(sh)

        # Sizing sheet: totals per case read from the case sheets, MAX, case of the MAX
        sz = Sheet(_d("Sizing"), [2.6, 1.8, 4.5] + [2.4] * len(cases) + [2.4, 2.4])
        sz.add((title, "title"))
        sz.add((_d("Utility consumptions — sizing loads (maximum over the operating cases, no margin)"), "subtitle"))
        sz.add((_d("Cases: {cases}").format(cases="; ".join(f"{c['code']} = {c['name']}" for c in cases)), "text"))
        sz.add()
        head_row = sz.add((_d("Utility"), "head"), (_d("uom"), "head"), (_d("Basis"), "head"),
                          *[(c["code"], "head") for c in cases], (_d("Sizing"), "head"), (_d("Case"), "head"))
        c0, cN = _col(3), _col(3 + len(cases) - 1)
        for j, u in enumerate(utils):
            r = len(sz.rows) + 1
            ucol = _col(first_util_col + j)
            row = [(u["code"], "text_b"), (u["uom"], "text"), (u["basis"] or "", "text")]
            vals = [totals[(c["code"], u["code"])] for c in cases]
            for c, v in zip(cases, vals):
                row.append((("=", f"[$'{c['code']}'.{ucol}{total_row[c['code']]}]", v), "num"))
            vmax = max(vals) if vals else 0.0
            row.append((("=", f"MAX([.{c0}{r}:.{cN}{r}])", vmax), "total_num"))
            row.append((("=", f"INDEX([.{c0}${head_row}:.{cN}${head_row}];MATCH([.{_col(3 + len(cases))}{r}];"
                              f"[.{c0}{r}:.{cN}{r}];0))", cases[vals.index(vmax)]["code"] if vals else ""), "case"))
            sz.add(*row)
        sz.add()
        sz.add((note, "note"))
        return [sz] + case_sheets

class StreamListODS(OdsBook):
    """Stream list: one sheet per operating case — number, name, from, to, fluid, the recorded properties in
    columns (uom in the header), the mass fractions per substance, then one sheet 'Closure' with the mass
    closure per equipment and case (from view v_mass_closure). Assumptions in orange with '*'."""

    def build(self) -> list[Sheet]:
        db = self.db
        p = db.rows("SELECT * FROM project")[0]
        d = db.balance_data()
        lang = doc_lang(db.config)
        _d = for_lang(lang)
        title = f"{p['code']} — {p['name']}"
        today = date.today().isoformat()
        note = _d("Values in orange (*) are assumptions. Recorded in the balance model (balance_model.json), never computed "
                  "by the toolchain. Generated {date} by OpenPnID.").format(date=today)
        sheets = []
        for oc in d["cases"]:
            props = [x for x in d["properties"] if any((s["number"], oc["code"], x["code"]) in d["values"] for s in d["streams"])]
            subs = [x for x in d["substances"] if any((s["number"], oc["code"], x["code"]) in d["compositions"] for s in d["streams"])]
            names = {x["code"]: ct("property", x["code"], x["name"], lang) for x in props}
            sh = Sheet(oc["code"], [1.4, 5.0, 3.2, 3.2, 3.0] + [2.2] * len(props) + [2.0] * len(subs))
            sh.add((title, "title"))
            sh.add((_d("Stream list (PFD) — case {code}: {name}").format(code=oc["code"], name=oc["name"]), "subtitle"))
            sh.add((oc["description"] or "", "text"))
            sh.add()
            sh.add((_d("No."), "head"), (_d("Stream"), "head"), (_d("From"), "head"), (_d("To"), "head"), (_d("Fluid"), "head"),
                   *[(f"{names[x['code']]}\n[{x['uom']}]" if x["uom"] else names[x["code"]], "head") for x in props],
                   *[(f"x {x['code']}\n[kg/kg]", "head") for x in subs])
            for s in d["streams"]:
                row = [(s["number"], "text_b"), (_d("{name} (opt.)").format(name=s["name"]) if s["optional"] else s["name"], "text"),
                       (s["from_label"], "text"), (s["to_label"], "text"), (s["fluid"] or "", "text")]
                for x in props:
                    v = d["values"].get((s["number"], oc["code"], x["code"]))
                    if v is None:
                        row.append(None)
                        continue
                    try:
                        row.append((float(v[0]), "num_ass" if v[1] == "assumption" else "num"))
                    except ValueError:
                        row.append((str(v[0]) + ("*" if v[1] == "assumption" else ""), "textw"))
                for x in subs:
                    v = d["compositions"].get((s["number"], oc["code"], x["code"]))
                    row.append(None if v is None else (float(v[0]), "frac_ass" if v[1] == "assumption" else "frac"))
                sh.add(*row)
            sh.add()
            sh.add((note, "note"))
            sheets.append(sh)
        cl = Sheet(_d("Closure"), [2.0, 1.2, 6.0, 1.8, 2.4, 2.4, 2.4, 1.8, 2.6])
        cl.add((title, "title"))
        cl.add((_d("Mass closure per equipment and case — from the recorded mass flows of the PFD streams (check, not calculation)"), "subtitle"))
        cl.add()
        cl.add((_d("Unit"), "head"), ("#", "head"), (_d("Equipment"), "head"), (_d("Case"), "head"), (_d("In [kg/h]"), "head"),
               (_d("Out [kg/h]"), "head"), ("Δ [kg/h]", "head"), ("Δ %", "head"), (_d("Streams with flow"), "head"))
        for r in db.rows("SELECT * FROM v_mass_closure ORDER BY unit_full, equipment_id, case_code"):
            cl.add((r["unit_full"], "text"), (float(r["equipment_id"]), "int"), (r["equipment"], "text"), (r["case_code"], "text"),
                   (float(r["mass_in"]), "num"), (float(r["mass_out"]), "num"), (float(r["delta"]), "num"),
                   (None if r["delta_pct"] is None else (float(r["delta_pct"]), "num")), (f"{r['streams_with_flow']} / {r['streams_total']}", "text"))
        cl.add()
        cl.add((note, "note"))
        sheets.append(cl)
        return sheets


class LineListODS(OdsBook):
    """Line list (0.11, D7): three sheets. Lines — one row per active line, every unit together (column unit), the tube from
    the pipe class, the process values of the master case with their status; Cases — line x case for every property;
    Networks — the lines connected through fittings and in-line objects. Suggested values (from the balance) in orange
    with '*'; manual / confirmed values plain. No velocity, no pressure drop (decided: computed apart)."""

    PROPS = ("mass_flow", "vol_flow", "temperature", "pressure", "density", "viscosity", "phase")

    def build(self) -> list[Sheet]:
        from . import piping
        db = self.db
        p = db.rows("SELECT * FROM project")[0]
        lang = doc_lang(db.config)
        _d = for_lang(lang)
        title = f"{p['code']} — {p['name']}"
        today = date.today().isoformat()
        master = db.scalar("SELECT value FROM meta WHERE key = 'master_case'") or ""
        lines = piping.line_rows(db)
        gone = db.existing()["lines"]                  # 0.16.55 (issue #31): pipes already on site — sheet Existing, not to buy
        old_lines = [l for l in lines if l["number"] in gone]
        lines = [l for l in lines if l["number"] not in gone]
        cases = [dict(r) for r in db.rows("SELECT * FROM operating_case ORDER BY sort, code")]
        props = {r["code"]: dict(r) for r in db.rows("SELECT * FROM stream_property")}
        vals = {}
        for r in db.rows("SELECT * FROM v_line_value"):
            vals[(r["number"], r["case_code"], r["property"])] = (r["value"], r["uom"], r["status"], r["source"])
        used_props = [x for x in self.PROPS if x in props] + sorted({k[2] for k in vals} - set(self.PROPS))
        names = {x: ct("property", x, props[x]["name"], lang) if x in props else x for x in used_props}
        note = _d("Values in orange (*) are suggested by the balance (stream x fraction, utility consumption, sum of the branches); "
                  "plain values were typed or confirmed by the engineer. Recorded in the piping model (piping_model.json), never computed. "
                  "No velocity nor pressure drop: they are calculated apart. Generated {date} by OpenPnID.").format(date=today)

        def cell(v):
            if v is None:
                return None
            value, uom, status, source = v
            sugg = status == "suggested"
            try:
                return (float(value), "num_ass" if sugg else "num")
            except ValueError:
                return (str(value) + ("*" if sugg else ""), "textw")

        # --- Lines
        heads = [_d("Line"), _d("Client no."), _d("Name"), _d("Network"), _d("Unit"), _d("Service"), _d("Fluid"), _d("From"), _d("To"),
                 _d("In-line items"), "DN", _d("Class"), "OD\n[mm]", _d("Wall\n[mm]"), "ID\n[mm]", _d("Rank"), _d("Case")]
        heads += [f"{names[x]}\n[{props[x]['uom']}]" if x in props and props[x]["uom"] else names[x] for x in used_props]
        heads += [_d("Design P\n[bar(g)]"), _d("Design T\n[°C]"), _d("Class limit\n[bar(g)]"), _d("Insulation"), _d("Ins. thk\n[mm]"), _d("Tracing"),
                  _d("Test"), _d("Typical"), _d("Note")]
        widths = [1.4, 2.0, 4.2, 1.6, 1.4, 1.6, 2.6, 3.4, 3.4, 3.4, 1.0, 1.4, 1.4, 1.4, 1.4, 1.6, 1.4] + [2.0] * len(used_props) + [1.6, 1.6, 1.8, 1.8, 1.4, 1.8, 2.6, 2.2, 4.0]
        sh = Sheet(_d("Lines"), widths)
        sh.add((title, "title"))
        sh.add((_d("Line list — values of the master case ({case})").format(case=master or "—"), "subtitle"))
        sh.add()
        sh.add(*[(h, "head") for h in heads])
        classes = {r["code"]: dict(r) for r in db.rows("SELECT * FROM pipe_class")}
        for l in lines:
            mc = l["master_case"] or master
            limit = None
            if l["pipe_class"] in classes and l["design_temperature"] is not None:
                limit = piping.class_limit(classes[l["pipe_class"]]["limits"], l["design_temperature"])
            row = [(l["number4"], "text_b"), (l["line_client"] or "", "text"), (l["name"], "text"), (l["network"] or "", "text"), (l["unit_full"] or "", "text"),
                   (l["service"] or "", "text"), (l["fluid"] or "", "text"), (l["from_label"], "text"), (l["to_label"], "text"), (l["inline_items"] or "", "textw"),
                   (None if l["dn"] is None else (float(l["dn"]), "int")), (l["pipe_class"] or "", "text"),
                   (None if l["od_mm"] is None else (float(l["od_mm"]), "num")), (None if l["wall_mm"] is None else (float(l["wall_mm"]), "num")),
                   (None if l["id_mm"] is None else (float(l["id_mm"]), "num")), (l["rank"], "text"), (mc or "", "text")]
            row += [cell(vals.get((l["number"], mc, x))) for x in used_props]
            over = limit is not None and l["design_pressure"] is not None and l["design_pressure"] > limit + 1e-9
            row += [(None if l["design_pressure"] is None else (float(l["design_pressure"]), "num_ass" if over else "num")),
                    (None if l["design_temperature"] is None else (float(l["design_temperature"]), "num")),
                    (None if limit is None else (float(limit), "num")),
                    (l["insulation"] or "", "text"), (None if l["insulation_thickness"] is None else (float(l["insulation_thickness"]), "num")),
                    (l["tracing"] or "", "text"), (l["test"] or "", "text"), (l["typical"] or "", "text"), (l["note"] or "", "textw")]
            sh.add(*row)
        sh.add()
        sh.add((note, "note"))
        sh.add((_d("Design pressure in orange: above the class limit at the design temperature. Class limit empty: no data at that temperature."), "note"))
        sheets = [sh]
        # --- Cases
        cs = Sheet(_d("Cases"), [1.4, 1.6, 1.6, 3.4, 3.4, 1.6] + [2.0] * len(used_props) + [3.0])
        cs.add((title, "title"))
        cs.add((_d("Process values of the lines per operating case (master case marked)"), "subtitle"))
        cs.add()
        cs.add((_d("Line"), "head"), (_d("Service"), "head"), (_d("Case"), "head"), (_d("From"), "head"), (_d("To"), "head"), ("DN", "head"),
               *[(f"{names[x]}\n[{props[x]['uom']}]" if x in props and props[x]["uom"] else names[x], "head") for x in used_props], (_d("Source"), "head"))
        for l in lines:
            mc = l["master_case"] or master
            for oc in cases:
                if not any((l["number"], oc["code"], x) in vals for x in used_props):
                    continue
                srcs = sorted({vals[(l["number"], oc["code"], x)][3] or "" for x in used_props if (l["number"], oc["code"], x) in vals} - {""})
                cs.add((l["number4"], "text_b"), (l["service"] or "", "text"), (oc["code"] + (" ★" if oc["code"] == mc else ""), "case" if oc["code"] == mc else "text"),
                       (l["from_label"], "text"), (l["to_label"], "text"), (None if l["dn"] is None else (float(l["dn"]), "int")),
                       *[cell(vals.get((l["number"], oc["code"], x))) for x in used_props], ("; ".join(srcs), "textw"))
        cs.add()
        cs.add((note, "note"))
        sheets.append(cs)
        # --- Networks
        nw = Sheet(_d("Networks"), [1.6, 1.2, 1.6, 2.4, 8.0])
        nw.add((title, "title"))
        nw.add((_d("Networks — lines connected through tees, reducers and in-line objects (number = smallest line of the network)"), "subtitle"))
        nw.add()
        nw.add((_d("Network"), "head"), (_d("Lines"), "head"), (_d("Unit"), "head"), (_d("Services"), "head"), (_d("Line numbers"), "head"))
        for r in db.rows("SELECT * FROM v_network"):
            nw.add((f"{int(r['network']):04d}", "text_b"), (float(r["lines"]), "int"), (r["unit_full"] or "", "text"), (r["services"] or "", "text"), (r["line_numbers"], "textw"))
        nw.add()
        nw.add((note, "note"))
        sheets.append(nw)
        if old_lines:                                  # 0.16.55 (issue #31)
            ex = Sheet(_d("Existing"), [1.4, 2.0, 4.2, 1.4, 1.6, 3.4, 3.4, 3.4, 1.0, 1.4, 4.0])
            ex.add((title, "title")); ex.add((_d("Existing lines — pipes already on site: in the P&ID and the networks, not to buy"), "subtitle")); ex.add()
            ex.add(*[(h, "head") for h in (_d("Line"), _d("Client no."), _d("Name"), _d("Unit"), _d("Service"), _d("From"), _d("To"), _d("In-line items"), "DN", _d("Class"), _d("Note"))])
            for l in old_lines:
                ex.add((l["number4"], "text_b"), (l["line_client"] or "", "text"), (l["name"], "text"), (l["unit_full"] or "", "text"), (l["service"] or "", "text"),
                       (l["from_label"], "text"), (l["to_label"], "text"), (l["inline_items"] or "", "textw"),
                       (None if l["dn"] is None else (float(l["dn"]), "int")), (l["pipe_class"] or "", "text"), (l["note"] or "", "textw"))
            sheets.append(ex)
        # --- Taps (0.13.2): the minor nozzles of the lines with the object each carries
        taps = db.rows("SELECT * FROM v_tap")
        if taps:
            tp = Sheet(_d("Taps"), [1.4, 1.2, 2.0, 2.4, 2.4, 4.0, 1.2, 1.4, 3.2, 1.6, 1.2, 1.4, 1.4, 2.2, 4.0])
            tp.add((title, "title"))
            tp.add((_d("Taps — the minor nozzles of the lines (instrument, drain, vent, sample) and the object mounted on each"), "subtitle"))
            tp.add()
            tp.add(*[(h, "head") for h in (_d("Line"), _d("Tap"), _d("Role"), _d("After"), _d("Mounted item"), _d("Item"), _d("Class"), _d("Size"), _d("Tap connection"),
                                           _d("Service"), _d("Line DN"), _d("Class"), _d("Unit"), _d("Typical"), _d("Note"))])
            for r in taps:
                tp.add((r["line"], "text_b"), (r["tap"], "text_b"), (r["role"] or "", "text"), (r["after_item"] or "", "text"),
                       (r["item"] or (_d("open") if r["state"] == "open" else ""), "text"), (r["item_name"] or "", "text"), (r["class_code"] or "", "text"),
                       (r["size"] or "", "text"), (db.mating(r["connection"]) or "", "text"), (r["service"] or "", "text"),
                       (None if r["line_dn"] is None else (float(r["line_dn"]), "int")), (r["pipe_class"] or "", "text"), (r["unit_full"] or "", "text"),
                       (r["typical"] or "", "text"), (r["note"] or "", "textw"))
            tp.add()
            tp.add((_d("A tap has no data of its own: the size is that of the object mounted on it, the connection the one that mates with it "
                       "(a male thread on the object, a female one on the tap). An open tap has neither: mount an object or a cap."), "note"))
            sheets.append(tp)
        return sheets


# --------------------------------------------------------------------- ODF
def _content(book: OdsBook, sheets: list[Sheet]) -> str:  # noqa: C901
    c = book.colors
    styles = f"""
  <number:number-style style:name="N1"><number:number number:decimal-places="1" number:min-decimal-places="1" number:min-integer-digits="1" number:grouping="false"/></number:number-style>
  <number:number-style style:name="N0"><number:number number:decimal-places="0" number:min-integer-digits="1"/></number:number-style>
  <style:style style:name="title" style:family="table-cell"><style:text-properties fo:font-size="14pt" fo:font-weight="bold" style:font-name="Liberation Sans" fo:color="{c['green']}"/></style:style>
  <style:style style:name="subtitle" style:family="table-cell"><style:text-properties fo:font-size="11pt" fo:font-weight="bold" style:font-name="Liberation Sans"/></style:style>
  <style:style style:name="text" style:family="table-cell"><style:text-properties style:font-name="Liberation Sans" fo:font-size="10pt"/></style:style>
  <style:style style:name="case" style:family="table-cell"><style:table-cell-properties fo:background-color="#eef5fa"/><style:paragraph-properties fo:text-align="center"/><style:text-properties style:font-name="Liberation Sans" fo:font-size="10pt" fo:font-weight="bold"/></style:style>
  <style:style style:name="textw" style:family="table-cell"><style:table-cell-properties fo:border="0.5pt solid #dddddd" fo:wrap-option="wrap"/><style:text-properties style:font-name="Liberation Sans" fo:font-size="9pt"/></style:style>
  <style:style style:name="text_b" style:family="table-cell"><style:text-properties style:font-name="Liberation Sans" fo:font-size="10pt" fo:font-weight="bold"/></style:style>
  <style:style style:name="note" style:family="table-cell"><style:text-properties style:font-name="Liberation Sans" fo:font-size="8pt" fo:font-style="italic" fo:color="#555555"/></style:style>
  <style:style style:name="head" style:family="table-cell"><style:table-cell-properties fo:background-color="{c['blue']}" fo:border="0.5pt solid #888888" fo:wrap-option="wrap"/><style:paragraph-properties fo:text-align="center"/><style:text-properties style:font-name="Liberation Sans" fo:font-size="10pt" fo:font-weight="bold" fo:color="#ffffff"/></style:style>
  <style:style style:name="int" style:family="table-cell" style:data-style-name="N0"><style:table-cell-properties fo:border="0.5pt solid #bbbbbb"/><style:paragraph-properties fo:text-align="center"/><style:text-properties style:font-name="Liberation Sans" fo:font-size="10pt"/></style:style>
  <style:style style:name="num" style:family="table-cell" style:data-style-name="N1"><style:table-cell-properties fo:border="0.5pt solid #bbbbbb"/><style:text-properties style:font-name="Liberation Sans" fo:font-size="10pt"/></style:style>
  <style:style style:name="num_ass" style:family="table-cell" style:data-style-name="N1A"><style:table-cell-properties fo:border="0.5pt solid #bbbbbb"/><style:text-properties style:font-name="Liberation Sans" fo:font-size="10pt" fo:color="{c['orange']}"/></style:style>
  <style:style style:name="total_text" style:family="table-cell"><style:table-cell-properties fo:background-color="#eef5fa" fo:border-top="1.2pt solid {c['blue']}"/><style:text-properties style:font-name="Liberation Sans" fo:font-size="10pt" fo:font-weight="bold"/></style:style>
  <style:style style:name="total_num" style:family="table-cell" style:data-style-name="N1"><style:table-cell-properties fo:background-color="#eef5fa" fo:border-top="1.2pt solid {c['blue']}"/><style:text-properties style:font-name="Liberation Sans" fo:font-size="10pt" fo:font-weight="bold"/></style:style>
  <number:number-style style:name="N1A"><number:number number:decimal-places="1" number:min-decimal-places="1" number:min-integer-digits="1" number:grouping="false"/><number:text>*</number:text></number:number-style>
  <number:number-style style:name="N3"><number:number number:decimal-places="3" number:min-decimal-places="3" number:min-integer-digits="1"/></number:number-style>
  <number:number-style style:name="N3A"><number:number number:decimal-places="3" number:min-decimal-places="3" number:min-integer-digits="1"/><number:text>*</number:text></number:number-style>
  <style:style style:name="frac" style:family="table-cell" style:data-style-name="N3"><style:table-cell-properties fo:border="0.5pt solid #bbbbbb"/><style:text-properties style:font-name="Liberation Sans" fo:font-size="10pt"/></style:style>
  <style:style style:name="frac_ass" style:family="table-cell" style:data-style-name="N3A"><style:table-cell-properties fo:border="0.5pt solid #bbbbbb"/><style:text-properties style:font-name="Liberation Sans" fo:font-size="10pt" fo:color="{c['orange']}"/></style:style>"""
    colstyles, body = [], []
    for si, sh in enumerate(sheets):
        cols = []
        for ci, w in enumerate(sh.widths):
            name = f"co{si}_{ci}"
            colstyles.append(f'<style:style style:name="{name}" style:family="table-column">'
                             f'<style:table-column-properties style:column-width="{w}cm"/></style:style>')
            cols.append(f'<table:table-column table:style-name="{name}"/>')
        rows = []
        for row in sh.rows:
            cells = []
            for cell in row:
                if cell is None:
                    cells.append("<table:table-cell/>")
                    continue
                v, st = cell
                if isinstance(v, tuple):                      # formula + cached result
                    f = escape(v[1], {'"': "&quot;", "'": "&apos;"})
                    if isinstance(v[2], str):
                        cells.append(f'<table:table-cell table:style-name="{st}" table:formula="of:={f}" '
                                     f'office:value-type="string" office:string-value="{escape(v[2])}">'
                                     f'<text:p>{escape(v[2])}</text:p></table:table-cell>')
                    else:
                        cells.append(f'<table:table-cell table:style-name="{st}" table:formula="of:={f}" '
                                     f'office:value-type="float" office:value="{v[2]}"/>')
                elif isinstance(v, float):
                    cells.append(f'<table:table-cell table:style-name="{st}" office:value-type="float" office:value="{v}"/>')
                else:
                    cells.append(f'<table:table-cell table:style-name="{st}" office:value-type="string">'
                                 f'<text:p>{escape(str(v))}</text:p></table:table-cell>')
            rows.append("<table:table-row>" + "".join(cells) + "</table:table-row>")
        body.append(f'<table:table table:name="{escape(sh.name)}" table:style-name="ta1">' + "".join(cols) + "".join(rows) + "</table:table>")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
 xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0"
 xmlns:number="urn:oasis:names:tc:opendocument:xmlns:datastyle:1.0" xmlns:of="urn:oasis:names:tc:opendocument:xmlns:of:1.2"
 office:version="1.2">
<office:automatic-styles>{styles}
  <style:style style:name="ta1" style:family="table" style:master-page-name="P15"><style:table-properties table:display="true"/></style:style>
  {''.join(colstyles)}
</office:automatic-styles>
<office:body><office:spreadsheet>{''.join(body)}</office:spreadsheet></office:body>
</office:document-content>"""


def _styles(portrait: bool = False, header: str | None = None, footer: str | None = None, company: str = "") -> str:
    """Page: A4 landscape, 1.5 cm margins, fit to one page wide; header = sheet name, footer = company and page.
    0.11.9: portrait (A4, 2 cm margins — the datasheets) and custom header / footer texts (two lines with \\n)."""
    if portrait:
        layout = ('fo:page-width="21cm" fo:page-height="29.7cm" style:print-orientation="portrait" '
                  'fo:margin-top="2cm" fo:margin-bottom="2cm" fo:margin-left="2cm" fo:margin-right="2cm"')
    else:
        layout = ('fo:page-width="29.7cm" fo:page-height="21cm" style:print-orientation="landscape" '
                  'fo:margin-top="1.5cm" fo:margin-bottom="1.5cm" fo:margin-left="1.5cm" fo:margin-right="1.5cm"')
    head = ("<text:p><text:sheet-name>???</text:sheet-name></text:p>" if header is None else
            "".join(f"<text:p>{escape(ln)}</text:p>" for ln in header.split("\n")))
    pages = "<text:page-number>1</text:page-number> / <text:page-count>1</text:page-count>"
    foot = (f"<text:p>{escape(company) + ' – ' if company else ''}{pages}</text:p>" if footer is None else
            "".join(f"<text:p>{escape(ln)}</text:p>" for ln in footer.split("\n")) + "<text:p><text:page-number>1</text:page-number> / <text:page-count>1</text:page-count></text:p>")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<office:document-styles xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
 xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" office:version="1.2">
<office:styles>
  <style:style style:name="Header" style:family="paragraph"><style:paragraph-properties fo:text-align="center"/><style:text-properties style:font-name="Liberation Serif" fo:font-size="10pt" fo:color="#0369a3"/></style:style>
  <style:style style:name="Footer" style:family="paragraph"><style:paragraph-properties fo:text-align="center"/><style:text-properties style:font-name="Liberation Serif" fo:font-size="9pt" fo:color="#555555"/></style:style>
</office:styles>
<office:automatic-styles>
  <style:page-layout style:name="pm1">
<style:page-layout-properties {layout}
  style:scale-to-X="1" style:scale-to-Y="0"/>
<style:header-style><style:header-footer-properties fo:min-height="0.9cm" fo:margin-bottom="0.3cm"/></style:header-style>
<style:footer-style><style:header-footer-properties fo:min-height="0.9cm" fo:margin-top="0.3cm"/></style:footer-style>
  </style:page-layout>
</office:automatic-styles>
<office:master-styles>
  <style:master-page style:name="P15" style:page-layout-name="pm1">
<style:header>{head}</style:header>
<style:footer>{foot}</style:footer>
  </style:master-page>
</office:master-styles>
</office:document-styles>"""



VIEW_DOC = {        # English = source text of the catalog (ct("view", name, …)); translations in i18n/<lang>/catalog.json
    "v_tree": "Full tree: one row per node, from the cell down to the component (sortable path)",
    "v_unit": "Units with their cell",
    "v_equipment": "Equipment (PFD blocks) with unit and number of tagged objects",
    "v_sub_equipment": "Tagged objects: class, equipment, unit, model",
    "v_component": "Untagged parts (internals, spare parts, nozzles) with their object",
    "v_nozzle": "Nozzle schedule: one row per nozzle with size, rating, connection, position (from the component attributes)",
    "v_tag": "15P tag and client tag of every object",
    "v_attr": "Project attributes with readable owner, source and status (proposed / wip / confirmed)",
    "v_safety": "Attributes of the tagged items with their safety requirement (reference, who, when, changes since); the safety list reads it",
    "v_stream": "BFD and PFD streams with readable origin and destination",
    "v_stream_property": "Stream properties: base catalog + project additions/overrides (uom per property)",
    "v_substance": "Project substances (stream components)",
    "v_stream_value": "Recorded values of the PFD streams per operating case (recorded balance, not computed)",
    "v_stream_composition": "Stream compositions: mass fraction per substance, stream and case",
    "v_composition_sum": "Sum of the mass fractions per stream and case (must be 1)",
    "v_mass_closure": "Mass closure per equipment and case from the recorded mass flows (check, not calculation)",
    "v_typical": "Master objects of every typical: role, class, name with {n}, behaviour, number of instances",
    "v_typical_instance": "Typical instances: equipment, n, number of expanded objects",
    "v_typical_port": "Typical ports (connection points to the outside, for the P&ID)",
    "v_utility_consumption": "Utility consumptions per equipment and case",
    "v_behaviour": "Tagged objects with their behaviour and its flags (setpoint, alarms, thresholds, loop, P&ID, I/O, datasheet)",
    "v_equipment_state": "Plant states passed through by every equipment",
    "v_setpoint": "Setpoints per object and state (loops: value and mode; actuators: ON/OFF)",
    "v_alarm": "LL/L/H/HH alarms per object and state with reactions and consequences",
    "v_alarm_matrix": "Alarm matrix: one row per object and state, LL L H HH in columns (empty = not used)",
    "v_threshold": "Thresholds: conditions per object and state that trigger actions or state changes",
    "v_loop": "Control loops: controller, process variable, outputs with range (split range = several rows)",
    "v_setpoint_missing": "Completeness: objects with has_setpoint without a setpoint in a state of their equipment",
    "v_alarm_missing": "Completeness: objects with has_alarm without alarms in a state of their equipment",
    "v_loop_missing": "Completeness: controllers without loop, PV or outputs with an incompatible behaviour",
    "v_interlock": "Interlocks: target, kind (permission / interlock / trip / absolute), safe state, reset, logic rebuilt as text",
    "v_interlock_term": "Interlock terms: one row per term (alarm, threshold, switch, on/off state, plant state, other interlock), NEG, OR group",
    "v_cause_effect": "Cause & effect: one row per (cause, target) with the interlock, its kind, the NEG flag and the function of the cause in words — switch function, alarm type and value, threshold condition",
    "v_interlock_missing": "Completeness: interlockable objects (active devices, loops) without any interlock",
    "v_drive_train": "Drive train: one row per machine with its motor (rated power, supply) and the motor's VSD (relation drives)",
    "v_same_as": "Same as: one row per group of identical items — master, quantity, all the tags (one datasheet), copies with linked control rows",
    "v_equipment_group": "Equipment groups: one row per item to buy — master or standalone item — with quantity and every tag (same as copies included; existing objects left out)",
    "v_nozzle_list": "Nozzle list: every nozzle of an active item with its attributes and the line it is on (number, service, DN, pipe class, other end); rank, the object it carries and, for a mounted object, what it is on",
    "v_connection_row": "Signal and power connections: from, to, type, cable — components of items and channels of control / electrical terminals",
    "v_io": "I/O list: every signal connected to a PLC — tag, component, AI / AO / DI / DO, type, PLC, channel, alarms of the item",
    "v_power": "Power list: every electrical connection — consumer, board, feeder, type, cable, power and voltage from the attributes",
    "v_connection": "Every component with its other end: nozzles -> lines, shafts -> drive train, signals / power -> connections",
    "v_component_unconnected": "Signal / electrical components without a connection (the orphans of the Connections page)",
    "v_user": "Users of the project (team model) with the number of deliverables they are responsible / accountable for",
    "v_rasci": "RASCI matrix: one row per PDP deliverable, initials of the users in the R / A / S / C / I columns",
    "v_pipe_class": "Pipe classes of the project (the copy of the library): material, rating, limits, services, sizes",
    "v_pipe_class_dn": "Tubes of the pipe classes per DN: outside diameter, wall, inside diameter (computed)",
    "v_line_service": "Line services: the base codes of line_styles.json and the project's own, with their style group",
    "v_line": "Lines: number, ends (tag:nozzle, terminal, port), service, class, DN, tube, references for the suggested values, network, in-line objects",
    "v_line_value": "Process values of the lines per operating case: value, status (suggested / manual / confirmed), source, what the balance suggests",
    "v_line_list": "The line list: one row per active line with the values of its master case",
    "v_line_missing": "Lines that lack service, class, DN (or a DN not in the class) or the design conditions",
    "v_nozzle_unconnected": "Main in / out nozzles of active objects with neither a line nor a mounted object: lines still to draw",
    "v_tap": "Taps of the lines: place along the line, the object each carries, the size and connection that object brings",
    "v_mounted": "Mounted objects: every object carried by a nozzle of another object or by a tap of a line, with the connection of both sides",
    "v_unmounted": "Objects made to be mounted (instruments, caps) that are on no nozzle, no tap and no line yet",
    "v_inline_item": "In-line objects (valves, in-line instruments) with the line they belong to and its DN / class",
    "v_network": "Networks: the lines connected through tees, reducers and in-line objects (number = the smallest line of the network)",
    "v_pid_sheet": "Sheets of the P&ID: page, drawing number, format, and what is drawn on each (equipment, or part of an instance)",
    "v_scope": "New or existing (already on site): every equipment, tagged item and line with its scope and where it comes from (own, equipment, default)",
}


def existing_sheet(db, _d, title: str, items: list) -> list:
    """0.16.55 (issue #31): sheet Existing of the equipment list — the tagged items already on site, out of the purchase (nothing
    disappears without a trace); none when nothing is existing."""
    if not items:
        return []
    src = {r["ref"]: r["scope_from"] for r in db.rows("SELECT ref, scope_from FROM v_scope WHERE kind = 'item'")}
    sh = Sheet(_d("Existing"), [2.2, 2.0, 1.2, 4.0, 3.0, 1.6, 3.6, 3.0, 2.6])
    sh.add((title, "title"))
    sh.add((_d("Existing — tagged items already on site: in the model, the P&ID, the I/O list and the interlocks, not to buy"), "subtitle"))
    sh.add()
    sh.add(*[(h, "head") for h in (_d("Tag"), _d("Client tag"), _d("Class"), _d("Name"), _d("Service"), _d("Unit"), _d("Equipment"), _d("Maker / model"), _d("Marked on"))])
    for i in items:
        sh.add((i["tag15p"], "text_b"), (i["tag_client"] or "", "text"), (i["class_code"], "text"), (i["name"], "text"), (i["service"] or "", "text"),
               (i["tag15p"][:5], "text"), (f"#{i['equipment_id']} {i['equipment']}", "text"), (i["model"] or "", "text"),
               ({"own": _d("the item"), "equipment": _d("its equipment")}.get(src.get(i["tag15p"]), ""), "text"))
    return [sh]


class EquipmentListODS(OdsBook):
    """Equipment list (0.11.8): two sheets. Items — one row per tagged item (the functional fittings TEE / RED left out),
    with the master it is the same as and, on a master, the quantity of its group; Groups — one row per item to buy
    (master or standalone item): quantity, every tag of the group and the master's attributes — the base of one
    datasheet per group. Attributes 'proposed' are marked '?', 'wip' '~'."""

    def build(self) -> list[Sheet]:
        db = self.db
        p = db.rows("SELECT * FROM project")[0]
        lang = doc_lang(db.config)
        _d = for_lang(lang)
        title = f"{p['code']} — {p['name']}"
        today = date.today().isoformat()
        every = db.equipment_list()
        items = [i for i in every if i["scope"] != "existing"]     # 0.16.55 (issue #31): existing objects are not bought — sheet Existing
        old_items = [i for i in every if i["scope"] == "existing"]
        by_tag = {i["tag15p"]: i for i in items}
        groups = {i["tag15p"]: [] for i in items if not i.get("same_as")}
        for i in items:
            if i.get("same_as") and i["same_as"] in groups:
                groups[i["same_as"]].append(i["tag15p"])
            elif i.get("same_as"):                    # its master is existing: this one is bought alone
                groups[i["tag15p"]] = []
        mark = {"proposed": " ?", "wip": " ~", "confirmed": ""}

        def attr_lines(i):
            out = []
            for k, (v, uom, status, _t, _mn, _mx) in sorted(i["attrs"].items()):
                out.append(f"{k} = {v}{(' ' + uom) if uom else ''}{mark.get(status, '')}")
            return "\n".join(out)

        # --- Items
        sh = Sheet(_d("Items"), [2.2, 2.0, 1.2, 4.0, 3.0, 1.6, 3.6, 3.0, 2.2, 1.2, 3.6, 2.6, 1.4, 5.0])
        on = {r["item"]: r["host"] for r in db.rows("SELECT item, host FROM v_mounted")}       # 0.13.2
        marks: dict = {}                                                                         # point 71: the safety requirements
        for r in db.rows("SELECT tag, key, value, uom, safety_ref FROM v_safety WHERE safety_ref IS NOT NULL ORDER BY tag, key"):
            marks.setdefault(r["tag"], []).append(f"{r['key']} = {r['value']}{(' ' + r['uom']) if r['uom'] else ''} ({r['safety_ref']})")
        sh.add((title, "title"))
        sh.add((_d("Equipment list — one row per tagged item; 'same as' = the master this item is identical to; quantity on the master"), "subtitle"))
        sh.add()
        sh.add(*[(h, "head") for h in (_d("Tag"), _d("Client tag"), _d("Class"), _d("Name"), _d("Service"), _d("Unit"), _d("Equipment"),
                                       _d("Maker / model"), _d("Same as"), _d("Qty"), _d("Tags of the group"), _d("Mounted on"), _d("Optional"),
                                       _d("Safety requirements"))])
        for i in items:
            qty = (1 + len(groups[i["tag15p"]])) if i["tag15p"] in groups else None
            tags = ", ".join([i["tag15p"]] + groups[i["tag15p"]]) if qty and qty > 1 else ""
            unit = i["tag15p"][:5]
            sh.add((i["tag15p"], "text_b"), (i["tag_client"] or "", "text"), (i["class_code"], "text"), (i["name"], "text"), (i["service"] or "", "text"),
                   (unit, "text"), (f"#{i['equipment_id']} {i['equipment']}", "text"), (i["model"] or "", "text"),
                   (("= " + i["same_as"]) if i.get("same_as") else "", "text"), (None if qty is None else (float(qty), "int")), (tags, "textw"),
                   (on.get(i["tag15p"], ""), "text"), (_d("yes") if i["optional"] else "", "text"), ("\n".join(marks.get(i["tag15p"], [])), "textw"))
        sh.add()
        sh.add((_d("Generated {date} by OpenPnID from the database (openpnid tags --ods). Edit the model files, not this spreadsheet.").format(date=today), "note"))
        # --- Groups
        gs = Sheet(_d("Groups"), [1.0, 2.2, 1.2, 4.0, 3.0, 3.6, 3.0, 5.0, 1.4, 9.0])
        gs.add((title, "title"))
        gs.add((_d("Equipment by group — one row per item to buy: a master with its same-as copies, or a standalone item (one datasheet per row)"), "subtitle"))
        gs.add()
        gs.add(*[(h, "head") for h in (_d("Qty"), _d("Master"), _d("Class"), _d("Name"), _d("Service"), _d("Equipment"), _d("Maker / model"),
                                       _d("Tags"), _d("Linked ctrl"), _d("Attributes of the master"))])
        for master, copies in sorted(groups.items(), key=lambda kv: (by_tag[kv[0]]["class_code"], kv[0])):
            i = by_tag[master]
            linked = sum(1 for t in copies if db.scalar("SELECT same_as_ctrl FROM sub_equipment WHERE id = ?", (by_tag[t]["id"],)))
            gs.add((float(1 + len(copies)), "int"), (master, "text_b"), (i["class_code"], "text"), (i["name"], "text"), (i["service"] or "", "text"),
                   (f"#{i['equipment_id']} {i['equipment']}", "text"), (i["model"] or "", "text"), (", ".join([master] + copies), "textw"),
                   (float(linked), "int") if copies else None, (attr_lines(i), "textw"))
        gs.add()
        gs.add((_d("Objects of a typical are listed per instance (not grouped): a typical is a template, 'same as' is the identity of two items. "
                   "Attributes: ? = proposed, ~ = work in progress, plain = confirmed."), "note"))
        return [sh, gs] + existing_sheet(db, _d, title, old_items) + self.accessories(title, _d)

    def accessories(self, title: str, _d) -> list[Sheet]:
        """0.15.12: the accessories — the caps, plugs and blind flanges that close the free nozzles and taps (never in the equipment
        list): one row each with what it closes, its size and connection (its own, else those the nozzle asks for)."""
        db = self.db
        rows = db.rows("SELECT se.id, t.tag15p, se.name, e.name AS equipment, se.equipment_id, m.host, m.unit_full, m.item_size, m.item_connection, "
                       "m.host_size, m.host_connection FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                       "JOIN equipment e ON e.id = se.equipment_id LEFT JOIN v_mounted m ON m.item = t.tag15p "
                       "WHERE se.class_code = 'CAP' AND se.status = 'active' ORDER BY t.tag15p")
        if not rows:
            return []

        def attr(owner_kind, owner_id, key):
            r = db.rows("SELECT value, uom FROM attr WHERE owner_kind = ? AND owner_id = ? AND key = ?", (owner_kind, owner_id, key))
            return (r[0]["value"] + (f" {r[0]['uom']}" if r[0]["uom"] and r[0]["uom"] != "DN" else "")) if r else ""
        acc = Sheet(_d("Accessories"), [2.2, 2.4, 3.6, 3.0, 1.6, 1.4, 1.6, 3.4, 2.4, 2.0])
        acc.add((title, "title"))
        acc.add((_d("Accessories — caps, plugs and blind flanges that close the free nozzles and taps (not in the equipment list)"), "subtitle"))
        acc.add()
        acc.add(*[(h, "head") for h in (_d("Tag"), _d("Type"), _d("Closes"), _d("Equipment"), _d("Unit"), _d("DN"), _d("Rating"), _d("Connection"),
                                         _d("Material"), _d("Seal"))])
        for r in rows:
            comp = db.scalar("SELECT id FROM component WHERE sub_equipment_id = ? AND kind = 'nozzle' ORDER BY (rank IS 'mount') DESC, id LIMIT 1", (r["id"],))
            size = r["item_size"] or r["host_size"] or ""
            conn = r["item_connection"] or (db.mating(r["host_connection"]) if r["host_connection"] else "")
            acc.add((r["tag15p"], "text_b"), (attr("sub_equipment", r["id"], "type"), "text"), (r["host"] or _d("(on nothing)"), "text"),
                    (f"#{r['equipment_id']} {r['equipment']}", "text"), (r["unit_full"] or r["tag15p"][:5], "text"), (str(size), "text"),
                    (attr("component", comp, "rating") if comp else "", "text"), (conn or "", "text"),
                    (attr("sub_equipment", r["id"], "material"), "text"), (attr("sub_equipment", r["id"], "seal_material"), "text"))
        acc.add()
        acc.add((_d("Size and connection: those of the cap, else the ones of the nozzle it closes (the mating connection)."), "note"))
        return [acc]




def _fmt(v) -> str:
    """A number as the datasheets print it (1 decimal when not integer), else the text."""
    if v is None:
        return ""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    return str(int(f)) if f == int(f) else f"{f:.1f}".rstrip("0").rstrip(".") if abs(f) >= 100 else f"{f:g}"


class ExistingTag(ValueError):
    """0.16.55 (issue #31): a datasheet or an RFQ asked for an object marked existing (already on site)."""


def datasheet_content(db: ProjectDB, tags: list[str] | None = None, existing: bool = False) -> dict:
    """The datasheets by group (0.11.9 / 0.11.12), format-free: {code, title, note, groups: [{tag, sheet, qty, tags, class_code,
    name, model, title, ident: [(k, v)], attrs: [{name, value, proposed, uom, status, target, min, max, source}], comps: [...],
    setpoints / alarms / thresholds: rows of str}]} — read by DatasheetODS and DatasheetODT so the two say the same."""
    p = db.rows("SELECT * FROM project")[0]
    lang = doc_lang(db.config)
    _d = for_lang(lang)
    today = date.today().isoformat()
    only = set(tags or [])
    items = db.equipment_list()
    old = sorted(t for t in only if any(i["tag15p"] == t and i["scope"] == "existing" for i in items))
    if old and not existing:                    # 0.16.55 (issue #31): nobody buys it again — unless asked on purpose
        raise ExistingTag(_("{tags}: existing (already on site, scope existing) — no datasheet; ask with --existing to make one anyway")
                          .format(tags=", ".join(old)))
    if not existing:
        items = [i for i in items if i["scope"] != "existing"]
    by_tag = {i["tag15p"]: i for i in items}
    groups = {i["tag15p"]: [] for i in items if not i.get("same_as")}
    for i in items:
        if i.get("same_as") and i["same_as"] in groups:
            groups[i["same_as"]].append(i["tag15p"])
        elif i.get("same_as"):                       # 0.16.55: its master is existing — this one alone
            groups[i["tag15p"]] = []
    if only:
        groups = {m: c for m, c in groups.items() if m in only or set(c) & only}
    codes = dict(db.catalog.get("codes", {})) | dict(db.catalog.get("instrument_codes", {}))
    mark = {"proposed": _d("proposed"), "wip": _d("work in progress"), "confirmed": _d("confirmed")}
    order = sorted(groups, key=lambda t: (by_tag[t]["class_code"], t))
    used = set()
    names = {m: DatasheetODS._sheet_name(m, used) for m in order}
    client = p["client"] or (db.config.get("project") or {}).get("client") or ""
    rev = p["revision"] or "0"
    setp, alarms, thr = {}, {}, {}
    for r in db.rows("SELECT * FROM v_setpoint ORDER BY state_sort, state"):
        setp.setdefault(r["tag15p"], []).append(r)
    for r in db.rows("SELECT * FROM v_alarm ORDER BY state_sort, state, type"):
        alarms.setdefault(r["tag15p"], []).append(r)
    for r in db.rows("SELECT * FROM v_threshold ORDER BY state_sort, state, code"):
        thr.setdefault(r["tag15p"], []).append(r)
    attr_rows = {}
    for a in db.rows("SELECT owner_kind, owner_id, key, value, uom, status, target, vmin, vmax, source, safety_ref FROM attr ORDER BY key"):
        attr_rows.setdefault((a["owner_kind"], a["owner_id"]), []).append(a)
    out = []
    for m in order:
        i = by_tag[m]
        copies = groups[m]
        cls_name = ct("class", i["class_code"], codes.get(i["class_code"], i["class_code"]), lang)
        ident = [(_d("Tag"), m + (("  " + _d("and copies:") + " " + ", ".join(copies)) if copies else "")),
                 (_d("Quantity"), str(1 + len(copies))), (_d("Client tag"), i["tag_client"] or ""),
                 (_d("Class"), f"{i['class_code']} — {cls_name}"), (_d("Name"), i["name"]), (_d("Service"), i["service"] or ""),
                 (_d("Equipment"), f"#{i['equipment_id']} {i['equipment']}"), (_d("Unit"), m[:5]),
                 (_d("Maker / model"), i["model"] or ""), (_d("Optional"), _d("yes") if i["optional"] else _d("no"))]
        if i.get("typical_code"):
            ident.append((_d("Typical"), f"{i['typical_code']}.{i['role']}"))
        attrs = [{"name": ct("attr", a["key"], a["key"], lang), "value": a["value"], "proposed": a["status"] == "proposed", "uom": a["uom"] or "",
                  "status": mark.get(a["status"], a["status"] or "") + ((" · " + _d("SAFETY: {ref}").format(ref=a["safety_ref"])) if a["safety_ref"] else ""),
                  "target": a["target"], "min": a["vmin"], "max": a["vmax"], "source": a["source"] or "", "safety": a["safety_ref"] or ""}
                 for a in attr_rows.get(("sub_equipment", i["id"]), [])]
        comps = [{"name": co["name"], "kind": co["kind"], "direction": co["direction"] or "", "role": co["role"] or "",
                  "description": co["description"] or "", "attrs": co["attrs"] or ""} for co in i["components"]]
        out.append({"tag": m, "sheet": names[m], "qty": 1 + len(copies), "tags": [m] + copies, "class_code": i["class_code"], "name": i["name"],
                    "model": i["model"] or "", "title": _d("DATASHEET — {cls} — {tag}").format(cls=cls_name, tag=m) + (f"  ×{1 + len(copies)}" if copies else ""),
                    "ident": ident, "attrs": attrs, "comps": comps,
                    "setpoints": [[r["state"], _fmt(r["value"]), r["uom"] or "", r["mode"] or "", r["note"] or ""] for r in setp.get(m, [])],
                    "alarms": [[r["state"], r["type"], _fmt(r["value"]), r["uom"] or "", _fmt(r["delay_s"]), r["sys_reaction"] or r["op_reaction"] or ""] for r in alarms.get(m, [])],
                    "thresholds": [[r["state"], r["code"], r["condition"] or "", _fmt(r["value"]), r["uom"] or "", r["action"] or ""] for r in thr.get(m, [])]})
    return {"code": p["code"], "title": f"{p['code']} — {p['name']}", "groups": out,
            "note": _d("Client: {client} · Datasheets rev. {rev} · {date} · generated by OpenPnID (edit the model files, not this sheet)")
            .format(client=client or "—", rev=rev, date=today)}


class DatasheetODS(OdsBook):
    """Datasheets by group (0.11.9): A4 portrait with the letterhead of the project in the page header and footer (0.15.117:
    odt_export.letterhead, the same texts as the text document); sheet 'Index' + one
    sheet per item to buy (a master with its same-as copies, or a standalone item; the functional fittings left out).
    Each sheet: project block, identification (tags, quantity, class, service, equipment, unit, maker / model), the
    attributes of the master (value, uom, status, target / min / max, source), its components (nozzles, shaft, signals…)
    with their attributes, and its setpoints, alarms and thresholds per state — what a request for quotation describes once.
    `tags` restricts to some groups. The content comes from datasheet_content(), shared with DatasheetODT (0.11.12)."""
    PORTRAIT = True

    def __init__(self, db: ProjectDB, tags: list[str] | None = None, existing: bool = False):
        super().__init__(db)
        self.only = list(tags or [])
        self.existing = existing                     # 0.16.55 (issue #31): existing objects only when asked
        from .odt_export import letterhead
        lh = letterhead(db.config, db.root)
        self.HEADER, self.FOOTER = lh["header"], lh["footer"]

    @staticmethod
    def _sheet_name(tag: str, used: set) -> str:
        name = re.sub(r"[\\/*?:\[\]]", "_", tag)[:31] or "DS"
        base, i = name, 2
        while name in used:
            name = f"{base[:28]}_{i}"; i += 1
        used.add(name)
        return name

    def build(self) -> list[Sheet]:
        db = self.db
        _d = for_lang(doc_lang(db.config))
        c = datasheet_content(db, self.only, self.existing)

        def head(sh, title):
            sh.add((c["title"], "title"))
            sh.add((c["note"], "note"))
            sh.add()
            sh.add((title, "subtitle"))
            sh.add()

        def num(v):
            try:
                return (float(v), "num")
            except (TypeError, ValueError):
                return (str(v) if v is not None else "", "text")

        idx = Sheet(_d("Index"), [1.0, 2.6, 1.4, 4.6, 4.0, 2.6])
        head(idx, _d("Datasheets — one sheet per item to buy (master with its same-as copies, or standalone item)"))
        idx.add(*[(h, "head") for h in (_d("Qty"), _d("Sheet / master"), _d("Class"), _d("Name"), _d("Tags"), _d("Maker / model"))])
        for g in c["groups"]:
            idx.add((float(g["qty"]), "int"), (g["sheet"], "text_b"), (g["class_code"], "text"), (g["name"], "text"), (", ".join(g["tags"]), "textw"), (g["model"], "text"))
        sheets = [idx]
        for g in c["groups"]:
            sh = Sheet(g["sheet"], [3.0, 3.6, 1.6, 2.6, 2.4, 2.6, 1.4, 1.6])
            head(sh, g["title"])
            for k, v in g["ident"]:
                sh.add((k, "text_b"), (v, "textw"))
            sh.add()
            sh.add((_d("Attributes"), "subtitle"))
            sh.add(*[(h, "head") for h in (_d("Attribute"), _d("Value"), _d("Uom"), _d("Status"), _d("Target"), _d("Min"), _d("Max"), _d("Source"))])
            if not g["attrs"]:
                sh.add((_d("(no attributes yet)"), "note"))
            for a in g["attrs"]:
                sh.add((a["name"], "textw"), num(a["value"]) if not a["proposed"] else
                       ((float(a["value"]), "num_ass") if str(a["value"]).replace(".", "", 1).lstrip("-").isdigit() else (str(a["value"]) + " ?", "textw")),
                       (a["uom"], "text"), (a["status"], "text"),
                       num(a["target"]) if a["target"] is not None else None, num(a["min"]) if a["min"] is not None else None,
                       num(a["max"]) if a["max"] is not None else None, (a["source"], "text"))
            sh.add()
            sh.add((_d("Components (nozzles, shaft, connections, internals)"), "subtitle"))
            sh.add(*[(h, "head") for h in (_d("Name"), _d("Kind"), _d("Direction"), _d("Role"), _d("Description"), _d("Attributes"))])
            if not g["comps"]:
                sh.add((_d("(no components yet)"), "note"))
            for co in g["comps"]:
                sh.add((co["name"], "text_b"), (co["kind"], "text"), (co["direction"], "text"), (co["role"], "text"), (co["description"], "textw"), (co["attrs"], "textw"))
            sh.add()
            if g["setpoints"] or g["alarms"] or g["thresholds"]:
                sh.add((_d("Control (setpoints, alarms, thresholds of the master; linked copies follow it)"), "subtitle"))
                if g["setpoints"]:
                    sh.add(*[(h, "head") for h in (_d("Setpoint — state"), _d("Value"), _d("Uom"), _d("Mode"), _d("Note"))])
                    for r in g["setpoints"]:
                        sh.add((r[0], "text"), num(r[1]), (r[2], "text"), (r[3], "text"), (r[4], "textw"))
                if g["alarms"]:
                    sh.add(*[(h, "head") for h in (_d("Alarm — state"), _d("Type"), _d("Value"), _d("Uom"), _d("Delay s"), _d("Reaction"))])
                    for r in g["alarms"]:
                        sh.add((r[0], "text"), (r[1], "text"), num(r[2]), (r[3], "text"), num(r[4]) if r[4] != "" else None, (r[5], "textw"))
                if g["thresholds"]:
                    sh.add(*[(h, "head") for h in (_d("Threshold — state"), _d("Code"), _d("Condition"), _d("Value"), _d("Uom"), _d("Action"))])
                    for r in g["thresholds"]:
                        sh.add((r[0], "text"), (r[1], "text"), (r[2], "text"), num(r[3]), (r[4], "text"), (r[5], "textw"))
                sh.add()
            sh.add((_d("Values in orange are still proposed (not validated by the engineer). Objects of a typical are listed per instance."), "note"))
            sheets.append(sh)
        return sheets


class NozzleListODS(OdsBook):
    """Nozzle list (0.11.12): one row per nozzle of an active item (fittings TEE / RED left out) with its attributes and the line
    it is on (number, service, DN, pipe class, other end). Optional tag filter for the RFQ package (one group)."""

    def __init__(self, db, tags: list[str] | None = None):
        super().__init__(db)
        self.tags = tags

    def build(self) -> list[Sheet]:
        db = self.db
        p = db.rows("SELECT * FROM project")[0]
        _d = for_lang(doc_lang(db.config))
        title = f"{p['code']} — {p['name']}"
        today = date.today().isoformat()
        sh = Sheet(_d("Nozzles"), [2.2, 3.6, 1.1, 1.3, 2.2, 1.1, 2.4, 1.2, 1.4, 1.8, 1.2, 1.6, 1.4, 1.6, 1.2, 1.4, 1.3, 1.4, 2.6, 2.4, 2.6, 1.4])
        sh.add((title, "title")); sh.add((_d("Nozzle list — every nozzle of a tagged item with its line"), "subtitle")); sh.add()
        sh.add(*[(h, "head") for h in (_d("Tag"), _d("Item"), _d("Class"), _d("Nozzle"), _d("Role"), _d("Dir."), _d("Service"), _d("Size"), _d("Rating"), _d("Connection"),
                                       _d("Facing"), _d("Position"), _d("Elevation"), _d("Orientation"), _d("Blind"), _d("Material"), _d("Line"), _d("Line DN"), _d("Other end"), _d("Carries"), _d("Mounted on"), _d("Unit"))])
        rows = db.rows("SELECT * FROM v_nozzle_list")
        if self.tags:
            rows = [r for r in rows if r["tag15p"] in self.tags]
        gone = db.existing()["items"]                  # 0.16.55 (issue #31): the nozzles of what is on site — sheet Existing
        ex = Sheet(_d("Existing"), sh.widths) if any(r["tag15p"] in gone for r in rows) else None
        if ex is not None:
            ex.add((title, "title")); ex.add((_d("Nozzles of the existing items — already on site: not to buy, their lines still to connect"), "subtitle")); ex.add()
            ex.add(*sh.rows[3])
        for r in rows:
            (ex if r["tag15p"] in gone else sh).add((r["tag15p"], "text_b"), (r["item"], "text"), (r["class_code"], "text"), (r["nozzle"], "text_b"), (r["role"] or "", "text"), (r["direction"] or "", "text"),
                   (r["service"] or "", "text"), (r["size"] or "", "text"), (r["rating"] or "", "text"), (r["connection"] or "", "text"), (r["facing"] or "", "text"),
                   (r["position"] or "", "text"), (r["elevation"] or "", "text"), (r["orientation"] or "", "text"), (r["blind"] or "", "text"), (r["material"] or "", "text"),
                   ((r["line"] + (f" ({r['line_service']})" if r["line_service"] else "")) if r["line"] else "", "text"), (str(r["line_dn"] or ""), "text"),
                   (r["other_end"] or "", "text"), (r["carries"] or "", "text"), (r["mounted_on"] or "", "text"), (r["unit_full"] or "", "text"))
        sh.add(); sh.add((_d("Generated {date} by OpenPnID from the database (openpnid nozzles --ods). A nozzle without a line is still to connect (Connections page). "
                             "Carries: the object mounted on the nozzle (an instrument, a valve, a cap); Mounted on: for the connection of a mounted object, the nozzle "
                             "or the tap of a line (L0012:T1) that carries it.").format(date=today), "note"))
        return [sh] + ([ex] if ex is not None else [])


class TieInsODS(OdsBook):
    """Tie-in list (0.15.40, point 31.E of the list): one row per port of every instance of a typical — where the line of the
    plant (or the connection) arrives at the block, what joins it inside, and the service and DN proposed on the port."""

    def build(self) -> list[Sheet]:
        from .piping import tie_ins
        db = self.db
        p = db.rows("SELECT * FROM project")[0]
        _d = for_lang(doc_lang(db.config))
        title = f"{p['code']} — {p['name']}"
        today = date.today().isoformat()
        sh = Sheet(_d("Tie-ins"), [3.2, 1.2, 2.2, 1.4, 2.8, 1.1, 1.3, 1.4, 1.0, 3.2, 3.6])
        sh.add((title, "title")); sh.add((_d("Tie-in list — the ports of the instances of the typicals and what joins them"), "subtitle")); sh.add()
        sh.add(*[(h, "head") for h in (_d("Instance"), _d("Unit"), _d("Typical"), _d("Port"), _d("Name"), _d("Dir."), _d("Kind"), _d("Service"), _d("DN"),
                                       _d("Inside the typical"), _d("Outside"))])
        for r in tie_ins(db):
            sh.add((r["instance"], "text_b"), (r["unit"], "text"), (r["typical"], "text"), (r["port"], "text_b"), (r["name"] or "", "text"), (r["direction"], "text"),
                   (r["kind"], "text"), (r["service"], "text"), (r["size"], "text"), (r["inside"] or _d("open"), "text"), (r["outside"] or _d("open"), "text"))
        sh.add(); sh.add((_d("Generated {date} by OpenPnID from the database (openpnid tieins --ods). Service and DN of a port are proposals; "
                             "open: nothing joins the port yet (Connect from the table of the ports of the typical).").format(date=today), "note"))
        return [sh]


class SafetyListODS(OdsBook):
    """Point 71: the list of the safety parameters — every value marked as a safety requirement (with its reference, who, when, the
    changes since) and every value of a key the catalog calls a safety parameter, not marked yet."""

    def build(self) -> list[Sheet]:
        from . import safety as sf
        db = self.db
        p = db.rows("SELECT * FROM project")[0]
        _d = for_lang(doc_lang(db.config))
        today = date.today().isoformat()
        sh = Sheet(_d("Safety parameters"), [3.2, 1.2, 4.0, 3.4, 2.0, 1.6, 1.6, 5.0, 3.0, 2.4, 1.8, 5.0])
        sh.add((f"{p['code']} — {p['name']}", "title")); sh.add((_d("Safety parameters — values a safety study asks for, and the safety keys of the catalog"), "subtitle")); sh.add()
        sh.add(*[(h, "head") for h in (_d("Tag"), _d("Unit"), _d("Item"), _d("Parameter"), _d("Value"), _d("UoM"), _d("Status"), _d("Reference"),
                                       _d("Marked by"), _d("Marked on"), _d("Listed as"), _d("Changes since the mark"))])
        for r in sf.rows(db):
            log = "; ".join(f"{x.get('on', '')} {x.get('from')} → {x.get('to')} ({x.get('by', '')}: {x.get('reason', '')})" for x in r["log"])
            sh.add((r["tag"], "text_b"), (r["unit"], "text"), (r["item"], "text"), (r["key"], "text_b"), (r["value"], "text_b"), (r["uom"], "text"),
                   (r["status"], "text"), (r["ref"] or _d("not marked"), "text"), (r["by"], "text"), (r["on"], "text"),
                   (_d("marked") if r["ref"] else _d("catalog"), "text"), (log, "text"))
        sh.add(); sh.add((_d("Generated {date} by OpenPnID from the database (openpnid safety --ods). A value is marked by a person on the form of its "
                             "object, with its reference; changing it asks for the reason, written in the log of the mark.").format(date=today), "note"))
        return [sh]


class MotorListODS(OdsBook):
    """Motor list (0.14.8): the package for the electrical engineering — sheet Motors (every MO: the machine it drives, its drive, what
    feeds it (0.17.3: a motor with a VSD takes its power from the VSD),
    power, voltage, frequency, poles, speed, starting, efficiency class, protection, ATEX, supply) and sheet Drives (every VSD:
    the motor it drives, power, voltage, current, control mode, braking, fieldbus, safe torque off). The values are those of the
    attributes; a value not yet confirmed is marked (proposed / work in progress)."""

    MOTOR_KEYS = ("power_rated", "voltage", "frequency", "poles", "speed", "starting", "efficiency_class", "protection_class", "atex_marking", "supply")
    DRIVE_KEYS = ("power_rated", "voltage", "current_rated", "control_mode", "braking", "fieldbus", "safe_torque_off", "supply")

    def build(self) -> list[Sheet]:
        db = self.db
        p = db.rows("SELECT * FROM project")[0]
        _d = for_lang(doc_lang(db.config))
        title = f"{p['code']} — {p['name']}"
        today = date.today().isoformat()
        items = {i["tag15p"]: i for i in db.equipment_list()}
        rel = {r["tag15p"]: dict(r) for r in db.rows("SELECT tag15p, drives, driven_by FROM v_sub_equipment WHERE status = 'active'")}
        feeds = db.power_feeds()                                              # 0.17.3: the board and feeder, or the drive
        mark = {"proposed": _d("proposed"), "wip": _d("work in progress")}
        old = [i for i in items.values() if i["scope"] == "existing" and i["class_code"] in ("MO", "VSD")]     # 0.16.55 (issue #31)

        def val(i, key):
            a = (i.get("attrs") or {}).get(key)
            if not a or a[0] in (None, ""):
                return ("", "text")
            text = f"{a[0]}" + (f" {a[1]}" if a[1] else "")
            return (text + (f" ({mark[a[2]]})" if a[2] in mark else ""), "text")

        def name(tag):
            return f"{tag} {items[tag]['name']}" if tag in items else (tag or "")
        sheets = []
        for cls, sname, sub, keys, heads in (
                ("MO", _d("Motors"), _d("Motor list — every motor with the machine it drives and its drive"), self.MOTOR_KEYS,
                 (_d("Power"), _d("Voltage"), _d("Frequency"), _d("Poles"), _d("Speed"), _d("Starting"), _d("Efficiency"), _d("Protection"), _d("ATEX"), _d("Supply"))),
                ("VSD", _d("Drives"), _d("Drive list — every variable speed drive with the motor it drives"), self.DRIVE_KEYS,
                 (_d("Power"), _d("Voltage"), _d("Current"), _d("Control"), _d("Braking"), _d("Fieldbus"), _d("STO"), _d("Supply")))):
            sh = Sheet(sname, [2.2, 3.6, 3.6, *([2.6] if cls == "MO" else []), 2.6, 1.4] + [1.6] * len(keys))
            sh.add((title, "title")); sh.add((sub, "subtitle")); sh.add()
            sh.add(*[(h, "head") for h in (_d("Tag"), _d("Item"), _d("Drives"), *([_d("Driven by")] if cls == "MO" else []), _d("Fed by"), _d("Unit"), *heads)])
            for tag, i in items.items():
                if i["class_code"] != cls or i["scope"] == "existing":
                    continue
                r = rel.get(tag) or {}
                sh.add((tag, "text_b"), (i["name"] or "", "text"), (name(r.get("drives")), "text"), *([(name(r.get("driven_by")), "text")] if cls == "MO" else []),
                       (feeds.get(tag, ""), "text"), (i["unit"] or "", "text"), *[val(i, k) for k in keys])
            sheets.append(sh)
        sheets[0].add(); sheets[0].add((_d("Generated {date} by OpenPnID from the database (openpnid motors --ods). The values are the attributes of the items: "
                                            "change them in the PFD model, not in this sheet.").format(date=today), "note"))
        if old:                                       # 0.16.55 (issue #31): on site already — still wired, not bought
            ex = Sheet(_d("Existing"), [2.2, 3.6, 1.2, 3.6, 3.6, 1.4, 1.6, 1.6])
            ex.add((title, "title")); ex.add((_d("Existing motors and drives — already on site: still fed and wired, not to buy"), "subtitle")); ex.add()
            ex.add(*[(h, "head") for h in (_d("Tag"), _d("Item"), _d("Class"), _d("Drives"), _d("Driven by"), _d("Unit"), _d("Power"), _d("Voltage"))])
            for i in old:
                r = rel.get(i["tag15p"]) or {}
                ex.add((i["tag15p"], "text_b"), (i["name"] or "", "text"), (i["class_code"], "text"), (name(r.get("drives")), "text"),
                       (name(r.get("driven_by")), "text"), (i["unit"] or "", "text"), val(i, "power_rated"), val(i, "voltage"))
            sheets.append(ex)
        return sheets


class IOListODS(OdsBook):
    """I/O list (0.11.11): sheet IO (every signal to a PLC: tag, item, class, component, AI/AO/DI/DO, type, PLC, channel, alarms,
    cable), sheet Power (every electrical connection: consumer, component, board, feeder, type, power, voltage, cable) and sheet
    Cables (every connection with a cable number, or without: to number)."""

    def build(self) -> list[Sheet]:
        db = self.db
        p = db.rows("SELECT * FROM project")[0]
        _d = for_lang(doc_lang(db.config))
        title = f"{p['code']} — {p['name']}"
        today = date.today().isoformat()
        gone = db.existing()["items"]                  # 0.16.55 (issue #31): column Scope — an existing object is still wired
        scope = lambda tag: (_d("existing") if tag in gone else _d("new"), "text")      # noqa: E731
        io = Sheet(_d("IO"), [2.2, 4.0, 1.2, 1.8, 1.2, 2.6, 2.0, 1.8, 2.0, 2.0, 1.2, 1.8, 1.6, 3.0, 1.6])
        io.add((title, "title")); io.add((_d("I/O list — every signal connected to a control system (PLC / DCS)"), "subtitle")); io.add()
        io.add(*[(h, "head") for h in (_d("Tag"), _d("Item"), _d("Class"), _d("Component"), _d("I/O"), _d("Signal type"), _d("PLC"), _d("Channel"),
                                       _d("Panel"), _d("Junction box"), _d("Alarms"), _d("Cable"), _d("Unit"), _d("Note"), _d("Scope"))])
        # 0.15.49 (point 43): the attributes of panel and I/O of the instruments — the panel and the junction box; the I/O type and the
        # channel written on the item before its signal is connected in the control model
        panel = {}
        for a in db.rows("SELECT owner, key, value FROM v_attr WHERE owner_kind = 'sub_equipment' AND key IN ('control_panel', 'junction_box', 'io_type', 'io_channel')"):
            panel.setdefault(a["owner"], {})[a["key"]] = a["value"]
        short = {"analog input": "AI", "analog output": "AO", "digital input": "DI", "digital output": "DO"}
        for r in db.rows("SELECT * FROM v_io"):
            at = panel.get(r["tag15p"], {})
            io.add((r["tag15p"], "text_b"), (r["item"], "text"), (r["class_code"], "text"), (r["component"], "text"), (r["io_type"], "text_b"), (r["type"] or "", "text"),
                   (r["plc"] or "", "text"), (r["channel"] or at.get("io_channel") or "", "text"), (at.get("control_panel") or "", "text"),
                   (at.get("junction_box") or "", "text"), (float(r["alarms"]), "int"), (r["cable"] or "", "text"), (r["unit_full"] or "", "text"), (r["note"] or "", "textw"),
                   scope(r["tag15p"]))
        done = {r["tag15p"] for r in db.rows("SELECT DISTINCT tag15p FROM v_io")}
        for tag, at in sorted(panel.items()):                    # not connected yet, with its I/O written on the item
            if tag in done or not (at.get("io_type") or at.get("io_channel")):
                continue
            it = db.rows("SELECT se.name, se.class_code, u.unit_full FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id "
                         "JOIN v_unit u ON u.unit_id = se.unit_id WHERE t.tag15p = ? AND se.status = 'active'", (tag,))
            if not it:
                continue
            io.add((tag, "text_b"), (it[0]["name"], "text"), (it[0]["class_code"], "text"), ("", "text"), (short.get(str(at.get("io_type") or "").lower(), at.get("io_type") or ""), "text_b"),
                   ("", "text"), ("", "text"), (at.get("io_channel") or "", "text"), (at.get("control_panel") or "", "text"), (at.get("junction_box") or "", "text"),
                   (0.0, "int"), ("", "text"), (it[0]["unit_full"] or "", "text"), (_d("signal not connected yet in the control model"), "textw"), scope(tag))
        io.add(); io.add((_d("Generated {date} by OpenPnID from the database (openpnid io --ods). Edit the control model (connections), not this sheet.").format(date=today), "note"))
        pw = Sheet(_d("Power"), [2.2, 4.0, 1.2, 1.8, 2.6, 2.0, 1.8, 1.4, 1.6, 2.6, 1.8, 1.6, 1.6])
        pw.add((title, "title")); pw.add((_d("Power list — every electrical connection (consumer ← board / feeder, or item ← item)"), "subtitle")); pw.add()
        pw.add(*[(h, "head") for h in (_d("Tag"), _d("Item"), _d("Class"), _d("Component"), _d("Type"), _d("Board"), _d("Feeder"), _d("kW"), _d("V"), _d("Fed by"), _d("Cable"), _d("Unit"), _d("Scope"))])
        for r in db.power_rows():                      # 0.17.3: and the motors fed by their drive
            def num(v):
                try:
                    return (float(v), "num")
                except (TypeError, ValueError):
                    return (str(v or ""), "text")
            pw.add((r["tag15p"], "text_b"), (r["item"], "text"), (r["class_code"], "text"), (r["component"], "text"), (r["type"] or "", "text"), (r["board"] or "", "text"),
                   (r["feeder"] or "", "text"), num(r["power_kw"]), num(r["voltage"]), (r["fed_by"] or "", "text"), (r["cable"] or "", "text"), (r["unit_full"] or "", "text"),
                   scope(r["tag15p"]))
        cb = Sheet(_d("Cables"), [2.2, 1.4, 4.0, 4.0, 2.6, 3.4])
        cb.add((title, "title")); cb.add((_d("Cable list — one row per connection; a connection without a cable number is still to number"), "subtitle")); cb.add()
        cb.add(*[(h, "head") for h in (_d("Cable"), _d("Kind"), _d("From"), _d("To"), _d("Type"), _d("Note"))])
        for r in db.rows("SELECT * FROM v_connection_row ORDER BY cable IS NULL, cable, kind, from_ref"):
            cb.add((r["cable"] or "", "text_b"), (r["kind"], "text"), (r["from_ref"], "text"), (r["to_ref"], "text"), (r["type"] or "", "text"), (r["note"] or "", "textw"))
        return [io, pw, cb]


class ViewsODS(OdsBook):
    """Read-only dump of the database views: sheet 'Index' + one sheet per view."""

    def build(self) -> list[Sheet]:
        db = self.db
        lang = doc_lang(db.config)
        _d = for_lang(lang)
        p = db.rows("SELECT * FROM project")[0]
        version = db.scalar("SELECT value FROM meta WHERE key = 'schema_version'")
        today = date.today().isoformat()
        views = db.view_names()
        idx = Sheet(_d("Index"), [5.5, 12.0, 2.0])
        idx.add((f"{p['code']} — {p['name']}", "title"))
        idx.add((_d("Database export — schema {version} — {date}. READ ONLY: edit the model files, not this spreadsheet.")
                 .format(version=version, date=today), "subtitle"))
        idx.add()
        idx.add((_d("View"), "head"), (_d("Content"), "head"), (_d("Rows"), "head"))
        sheets = []
        for v in views:
            cols, rows = db.view_rows(v)
            doc = ct("view", v, VIEW_DOC.get(v, ""), lang)
            idx.add((v, "text_b"), (doc, "text"), (float(len(rows)), "int"))
            widths = []
            for ci, cname in enumerate(cols):
                longest = max([len(cname)] + [len(str(r[ci])) for r in rows if r[ci] is not None][:500])
                widths.append(min(9.0, max(1.6, 0.22 * longest + 0.6)))
            sh = Sheet(v, widths)
            sh.add((f"{v} — {doc}", "subtitle"))
            sh.add()
            sh.add(*[(cname, "head") for cname in cols])
            for r in rows:
                cells = []
                for val in r:
                    if val is None:
                        cells.append(None)
                    elif isinstance(val, (int, float)) and not isinstance(val, bool):
                        cells.append((float(val), "num" if isinstance(val, float) and val != int(val) else "int"))
                    else:
                        cells.append((str(val), "textw"))
                sh.add(*cells)
            sheets.append(sh)
        return [idx] + sheets


class InterlockODS(OdsBook):
    """Interlocks: sheet 'Interlocks' (one row per interlock), 'Cause-effect' (matrix causes x targets: kind letter,
    N = negated, group number when in an OR), 'Truth' (truth table of every interlock with at most 8 terms:
    1 = term true, result 1 = the target may run)."""

    MAX_TRUTH_TERMS = 8

    def build(self) -> list[Sheet]:
        from .interlock_drawio import interlock_data, term_label
        from . import interlock_logic as L
        db = self.db
        p = db.rows("SELECT * FROM project")[0]
        lang = doc_lang(db.config)
        _d = for_lang(lang)
        title = f"{p['code']} — {p['name']}"
        today = date.today().isoformat()
        note = _d("Logic = the condition that lets the target run (NOT = negated term; OR inside parentheses; groups in AND). "
                  "Interlocks hold in every plant state. Generated {date} by OpenPnID from the control model.").format(date=today)
        data = interlock_data(db)
        ils = [il for u in data for il in u["interlocks"]]
        kind_letter = {"permission": "P", "interlock": "I", "trip": "T", "absolute": "A"}

        gone = db.existing()["items"]                  # 0.16.55 (issue #31): column Scope of the target
        lst = Sheet(_d("Interlocks"), [3.2, 1.8, 2.4, 4.0, 2.2, 1.6, 1.6, 1.4, 9.0, 7.0, 1.6])
        lst.add((title, "title"))
        lst.add((_d("Interlocks — list"), "subtitle"))
        lst.add((_d("Kind: permission = checked at the command; interlock = continuous, automatic return; trip = continuous, latched, "
                    "manual reset; absolute = holds even with the PLC in manual."), "text"))
        lst.add()
        lst.add(*[(h, "head") for h in (_d("Code"), _d("Unit"), _d("Target"), _d("Target name"), _d("Kind"), _d("Safe state"),
                                        _d("Reset"), _d("Delay [s]"), _d("Logic"), _d("Description"), _d("Scope"))])
        for il in ils:
            lst.add((il["code"], "text_b"), (il["unit_full"], "text"), (il["target"], "text"), (il["target_name"] or "", "text"),
                    (il["kind"], "text"), (il["safe_state"], "text"), (il["reset"], "text"),
                    (float(il["delay_s"]), "num") if il["delay_s"] is not None else None, (il["logic"] or "", "textw"), (il["description"] or "", "textw"),
                    (_d("existing") if il["target"] in gone else _d("new"), "text"))
        lst.add()
        lst.add((note, "note"))

        causes = {}
        for il in ils:
            for g in il["groups"]:
                for t in g:
                    causes.setdefault(t["ref"], t)
        ce = Sheet(_d("Cause-effect"), [3.4, 4.0] + [2.2] * max(1, len(ils)))
        ce.add((title, "title"))
        ce.add((_d("Cause & effect matrix — rows: causes (terms), columns: interlocks / targets"), "subtitle"))
        ce.add((_d("Cell: kind letter (P permission, I interlock, T trip, A absolute) + N when the term is negated + 'or' + group number when the term is in an OR group"), "text"))
        ce.add()
        ce.add((_d("Cause"), "head"), (_d("Condition"), "head"), *[(il["code"], "head") for il in ils])
        ce.add((_d("Target"), "head"), ("", "head"), *[(il["target"], "head") for il in ils])
        for ref, t in causes.items():
            cond = html.unescape(re.sub(r"<[^>]+>", "", term_label(t, _d).replace("<br>", " — ")))
            row = [(ref, "text_b"), (cond, "text")]
            for il in ils:
                cell = None
                for gi, g in enumerate(il["groups"]):
                    for x in g:
                        if x["ref"] == ref:
                            cell = kind_letter[il["kind"]] + ("N" if x["neg"] else "") + (f" or{gi + 1}" if len(g) > 1 else "")
                row.append((cell, "case") if cell else None)
            ce.add(*row)
        ce.add()
        ce.add((note, "note"))

        tr = Sheet(_d("Truth"), [3.2] + [2.0] * 9)
        tr.add((title, "title"))
        tr.add((_d("Truth tables — one block per interlock with at most {n} terms (1 = term true, result 1 = the target may run)").format(n=self.MAX_TRUTH_TERMS), "subtitle"))
        tr.add()
        for il in ils:
            terms = [t for g in il["groups"] for t in g]
            tr.add((f"{il['code']} → {il['target']} ({il['kind']}):  {il['logic'] or ''}", "text_b"))
            if len(terms) > self.MAX_TRUTH_TERMS:
                tr.add((_d("{n} terms: no truth table (max {max})").format(n=len(terms), max=self.MAX_TRUTH_TERMS), "note"))
                tr.add()
                continue
            tr.add((_d("Row"), "head"), *[(t["ref"], "head") for t in terms], (_d("Result"), "head"))
            try:
                groups = L.parse(il["logic"] or "")
            except L.LogicError:
                groups = None
            n = len(terms)
            for i in range(2 ** n):
                values = {t["ref"]: bool((i >> (n - 1 - j)) & 1) for j, t in enumerate(terms)}
                res = L.evaluate(groups, values) if groups else False
                tr.add((float(i + 1), "int"), *[(float(values[t["ref"]]), "int") for t in terms], ("1", "case") if res else ("0", "text"))
            tr.add()
        tr.add((note, "note"))
        # 0.11.12: the cause & effect list — one row per (cause, effect) with the function of the cause in words (switch function,
        # alarm type and value, threshold condition), for the PLC programmer and the HAZOP table
        cl = Sheet(_d("C&E list"), [2.4, 2.6, 3.4, 1.2, 2.4, 3.4, 1.2, 1.4, 1.6, 1.4, 1.2])
        cl.add((title, "title"))
        cl.add((_d("Cause & effect list — one row per cause and effect: what the cause means (switch function, alarm value, threshold) and what the effect does"), "subtitle"))
        cl.add()
        cl.add(*[(h, "head") for h in (_d("Cause"), _d("Cause object"), _d("Function"), _d("Kind"), _d("Effect"), _d("Effect name"), _d("Interlock kind"), _d("Safe state"), _d("Interlock"), _d("Delay s"), _d("OR group"))])
        for r in self.db.rows("SELECT * FROM v_cause_effect"):
            cl.add((r["cause"], "text_b"), (r["cause_name"] or r["cause_object"] or "", "text"), (("NOT " if r["neg"] and r["cause_kind"] != "switch" else "") + (r["cause_function"] or ""), "textw"),
                   (r["cause_kind"], "text"), (r["effect"], "text_b"), (r["effect_name"] or "", "text"), (kind_letter.get(r["kind"], r["kind"]) + " " + r["kind"], "text"),
                   (r["safe_state"] or "", "text"), (r["interlock"], "text"), (float(r["delay_s"]), "num") if r["delay_s"] is not None else None,
                   (f"or{r['group_no']}" if r["group_size"] > 1 else "", "text"))
        cl.add()
        cl.add((note, "note"))
        return [lst, ce, cl, tr]
