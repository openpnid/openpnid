"""ODF text (.odt) exports, no external libraries (0.11.12).

OdtDoc          a small document builder: headings, paragraphs, tables, page breaks -> .odt with A4 portrait pages,
                the letterhead as page header / footer text (0.15.117: the project's) and, when the project has one, a **letterhead image**
                as the background of the first page of every datasheet (project.json › "letterhead": {"background":
                "01_documents/letterhead.png", "header": "…", "footer": "…"}; texts: settings.letterhead_default).
DatasheetODT    the datasheets by group, from the same content as DatasheetODS (ods_export.datasheet_content):
                one chapter per item to buy, each starting on a new (letterhead) page.

Open with LibreOffice Writer; 'soffice --headless --convert-to pdf' gives the PDF for the RFQ package.
"""

import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from .db import ProjectDB
from .i18n import doc_lang, for_lang


NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
      'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
      'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
      'xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" '
      'xmlns:loext="urn:org:documentfoundation:names:experimental:office:xmlns:loext:1.0" office:version="1.3"')


def letterhead(config: dict, root: Path | None) -> dict:
    """{'header', 'footer', 'background': Path | None} from project.json › letterhead; the texts default to the 15P ones in a
    project of before 0.15.86, to the contacts and the company of the title block in a new one (0.15.117, settings.letterhead_default)."""
    from .settings import letterhead_default
    lh = config.get("letterhead") or {}
    default = letterhead_default(config)
    bg = lh.get("background")
    path = (root / bg) if bg and root is not None else None
    return {"header": lh.get("header") or default["header"], "footer": lh.get("footer") or default["footer"],
            "background": path if path and path.exists() else None, "background_missing": bg if path and not path.exists() else None}


class OdtDoc:
    """Blocks: ('h', level, text) | ('p', style, text) | ('table', widths_cm, header_row, rows, col_styles) | ('break',)
    Cell values are str; a cell may be (text, 'b' | 'o' | 'r') for bold / orange (proposed) / right-aligned."""

    def __init__(self, header: str, footer: str, background: Path | None = None, title: str = ""):
        self.header, self.footer, self.background, self.title = header, footer, background, title
        self.blocks = []
        self._tables = 0

    # --------------------------------------------------------------- build
    def heading(self, text: str, level: int = 1):
        self.blocks.append(("h", level, text))

    def para(self, text: str, style: str = "Text"):
        self.blocks.append(("p", style, text))

    def table(self, widths_cm: list[float], header: list[str] | None, rows: list[list], col_styles: list[str] | None = None):
        self.blocks.append(("table", widths_cm, header, rows, col_styles))

    def page_break(self):
        """The next block starts a new page with the letterhead (master page 'First', then 'Standard')."""
        self.blocks.append(("break",))

    # ------------------------------------------------------------------ xml
    @staticmethod
    def _cell_xml(v, col_style: str | None) -> str:
        style = "Cell"
        if isinstance(v, tuple):
            v, flag = v
            style = {"b": "CellB", "o": "CellO", "r": "CellR"}.get(flag, "Cell")
        elif col_style:
            style = col_style
        text = "" if v is None else str(v)
        paras = "".join(f'<text:p text:style-name="{style}">{escape(line)}</text:p>' for line in (text.split("\n") or [""]))
        return f'<table:table-cell office:value-type="string">{paras}</table:table-cell>'

    def _content(self) -> str:
        out, autos = [], []
        first = True                                 # the first block of the document / after a break takes master page 'First'
        for b in self.blocks:
            kind = b[0]
            if kind == "break":
                first = True
                continue
            if kind == "h":
                style = f"H{b[1]}"
                if first:
                    autos.append(f'<style:style style:name="{style}F" style:family="paragraph" style:parent-style-name="{style}" style:master-page-name="First"/>')
                    style += "F"
                out.append(f'<text:h text:style-name="{style}" text:outline-level="{b[1]}">{escape(b[2])}</text:h>')
            elif kind == "p":
                style = b[1]
                if first:
                    autos.append(f'<style:style style:name="{style}F" style:family="paragraph" style:parent-style-name="{style}" style:master-page-name="First"/>')
                    style += "F"
                out.append(f'<text:p text:style-name="{style}">{escape(b[2])}</text:p>')
            elif kind == "table":
                _k, widths, header, rows, col_styles = b
                self._tables += 1
                name = f"T{self._tables}"
                total = sum(widths)
                autos.append(f'<style:style style:name="{name}" style:family="table"><style:table-properties style:width="{total:.2f}cm" table:align="left" fo:margin-top="0.1cm" fo:margin-bottom="0.25cm"/></style:style>')
                for i, w in enumerate(widths):
                    autos.append(f'<style:style style:name="{name}.C{i}" style:family="table-column"><style:table-column-properties style:column-width="{w:.2f}cm"/></style:style>')
                if first:                             # a table as first block: a paragraph before it carries the master page
                    autos.append('<style:style style:name="TextF" style:family="paragraph" style:parent-style-name="Text" style:master-page-name="First"/>')
                    out.append('<text:p text:style-name="TextF"/>')
                x = [f'<table:table table:name="{name}" table:style-name="{name}">']
                x += [f'<table:table-column table:style-name="{name}.C{i}"/>' for i in range(len(widths))]
                if header:
                    x.append("<table:table-header-rows><table:table-row>")
                    x += [f'<table:table-cell table:style-name="HeadCell" office:value-type="string"><text:p text:style-name="Head">{escape(h)}</text:p></table:table-cell>' for h in header]
                    x.append("</table:table-row></table:table-header-rows>")
                for r in rows:
                    x.append("<table:table-row>")
                    for i, v in enumerate(r):
                        cs = col_styles[i] if col_styles and i < len(col_styles) else None
                        x.append(self._cell_xml(v, cs).replace("<table:table-cell ", '<table:table-cell table:style-name="BodyCell" ', 1))
                    x.append("</table:table-row>")
                x.append("</table:table>")
                out.append("".join(x))
            first = False
        autos_xml = "\n".join(dict.fromkeys(autos))   # unique, in order
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<office:document-content {NS}>
 <office:font-face-decls><style:font-face style:name="Liberation Sans" svg:font-family="'Liberation Sans'" style:font-family-generic="swiss"/></office:font-face-decls>
 <office:automatic-styles>
  <style:style style:name="HeadCell" style:family="table-cell"><style:table-cell-properties fo:background-color="#0369a3" fo:border="0.5pt solid #888888" fo:padding="0.08cm"/></style:style>
  <style:style style:name="BodyCell" style:family="table-cell"><style:table-cell-properties fo:border="0.5pt solid #bbbbbb" fo:padding="0.08cm" style:vertical-align="top"/></style:style>
  {autos_xml}
 </office:automatic-styles>
 <office:body><office:text>
{chr(10).join(out)}
 </office:text></office:body>
</office:document-content>"""

    def _styles(self) -> str:
        bg_layout = bg_image = bg_child = ""
        if self.background:                           # the first page of a chapter: the letterhead image fills the page, behind everything
            bg_image = '<draw:fill-image draw:name="Letterhead" xlink:href="Pictures/letterhead.png" xlink:type="simple" xlink:show="embed" xlink:actuate="onLoad"/>'
            bg_layout = 'draw:fill="bitmap" draw:fill-image-name="Letterhead" style:repeat="stretch" draw:fill-image-ref-point="center"'
            bg_child = '<style:background-image xlink:href="Pictures/letterhead.png" xlink:type="simple" xlink:actuate="onLoad" style:repeat="stretch"/>'
        page = 'fo:page-width="21.0cm" fo:page-height="29.7cm" style:print-orientation="portrait" fo:margin-top="1.2cm" fo:margin-bottom="1.2cm" fo:margin-left="2.0cm" fo:margin-right="1.6cm"'
        hf = ('<style:header-style><style:header-footer-properties fo:min-height="0.8cm" fo:margin-bottom="0.3cm"/></style:header-style>'
              '<style:footer-style><style:header-footer-properties fo:min-height="0.8cm" fo:margin-top="0.3cm"/></style:footer-style>')
        head_xml = f'<style:header><text:p text:style-name="Header">{escape(self.header)}</text:p></style:header>'
        foot_xml = (f'<style:footer><text:p text:style-name="Footer">{escape(self.footer)}'
                    '<text:tab/><text:page-number text:select-page="current">1</text:page-number> / <text:page-count>1</text:page-count></text:p></style:footer>')
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<office:document-styles {NS}>
 <office:font-face-decls><style:font-face style:name="Liberation Sans" svg:font-family="'Liberation Sans'" style:font-family-generic="swiss"/></office:font-face-decls>
 <office:styles>
  {bg_image}
  <style:default-style style:family="paragraph"><style:paragraph-properties style:tab-stop-distance="1.25cm"/><style:text-properties style:font-name="Liberation Sans" fo:font-size="10pt" fo:language="en" fo:country="GB"/></style:default-style>
  <style:style style:name="Standard" style:family="paragraph" style:class="text"/>
  <style:style style:name="Text" style:family="paragraph" style:parent-style-name="Standard"><style:paragraph-properties fo:margin-top="0cm" fo:margin-bottom="0.12cm"/></style:style>
  <style:style style:name="Note" style:family="paragraph" style:parent-style-name="Standard"><style:paragraph-properties fo:margin-top="0.1cm" fo:margin-bottom="0.2cm"/><style:text-properties fo:font-size="8pt" fo:font-style="italic" fo:color="#555555"/></style:style>
  <style:style style:name="Title" style:family="paragraph" style:parent-style-name="Standard"><style:paragraph-properties fo:margin-top="0.2cm" fo:margin-bottom="0.1cm"/><style:text-properties fo:font-size="14pt" fo:font-weight="bold" fo:color="#18a303"/></style:style>
  <style:style style:name="H1" style:family="paragraph" style:parent-style-name="Standard" style:default-outline-level="1" style:class="text"><style:paragraph-properties fo:margin-top="0.3cm" fo:margin-bottom="0.2cm" fo:keep-with-next="always"/><style:text-properties fo:font-size="13pt" fo:font-weight="bold" fo:color="#0369a3"/></style:style>
  <style:style style:name="H2" style:family="paragraph" style:parent-style-name="Standard" style:default-outline-level="2" style:class="text"><style:paragraph-properties fo:margin-top="0.35cm" fo:margin-bottom="0.12cm" fo:keep-with-next="always"/><style:text-properties fo:font-size="11pt" fo:font-weight="bold"/></style:style>
  <style:style style:name="Head" style:family="paragraph" style:parent-style-name="Standard"><style:paragraph-properties fo:text-align="center"/><style:text-properties fo:font-size="9pt" fo:font-weight="bold" fo:color="#ffffff"/></style:style>
  <style:style style:name="Cell" style:family="paragraph" style:parent-style-name="Standard"><style:text-properties fo:font-size="9pt"/></style:style>
  <style:style style:name="CellB" style:family="paragraph" style:parent-style-name="Cell"><style:text-properties fo:font-weight="bold"/></style:style>
  <style:style style:name="CellO" style:family="paragraph" style:parent-style-name="Cell"><style:text-properties fo:color="#e8832a"/></style:style>
  <style:style style:name="CellR" style:family="paragraph" style:parent-style-name="Cell"><style:paragraph-properties fo:text-align="end"/></style:style>
  <style:style style:name="Header" style:family="paragraph" style:parent-style-name="Standard"><style:paragraph-properties fo:text-align="end" fo:border-bottom="0.5pt solid #18a303" fo:padding-bottom="0.05cm"/><style:text-properties fo:font-size="8pt" fo:color="#18a303"/></style:style>
  <style:style style:name="Footer" style:family="paragraph" style:parent-style-name="Standard"><style:paragraph-properties fo:border-top="0.5pt solid #888888" fo:padding-top="0.05cm"><style:tab-stops><style:tab-stop style:position="17.4cm" style:type="right"/></style:tab-stops></style:paragraph-properties><style:text-properties fo:font-size="7.5pt" fo:color="#555555"/></style:style>
 </office:styles>
 <office:automatic-styles>
  <style:page-layout style:name="PLFirst"><style:page-layout-properties {page} {bg_layout}>{bg_child}</style:page-layout-properties>{hf}</style:page-layout>
  <style:page-layout style:name="PLStd"><style:page-layout-properties {page}/>{hf}</style:page-layout>
 </office:automatic-styles>
 <office:master-styles>
  <style:master-page style:name="Standard" style:page-layout-name="PLStd">{head_xml}{foot_xml}</style:master-page>
  <style:master-page style:name="First" style:page-layout-name="PLFirst" style:next-style-name="Standard">{head_xml}{foot_xml}</style:master-page>
 </office:master-styles>
</office:document-styles>"""

    def write(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        pic = ' <manifest:file-entry manifest:full-path="Pictures/letterhead.png" manifest:media-type="image/png"/>\n' if self.background else ""
        manifest = f"""<?xml version="1.0" encoding="UTF-8"?>
<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.3">
 <manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.text"/>
 <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>
 <manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>
 <manifest:file-entry manifest:full-path="meta.xml" manifest:media-type="text/xml"/>
{pic}</manifest:manifest>"""
        meta = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-meta {NS} xmlns:dc="http://purl.org/dc/elements/1.1/" '
                f'xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0"><office:meta><dc:title>{escape(self.title)}</dc:title>'
                '<meta:generator>OpenPnID</meta:generator></office:meta></office:document-meta>')
        with zipfile.ZipFile(path, "w") as z:
            z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.oasis.opendocument.text")      # stored, first
            z.writestr("META-INF/manifest.xml", manifest, compress_type=zipfile.ZIP_DEFLATED)
            z.writestr("content.xml", self._content(), compress_type=zipfile.ZIP_DEFLATED)
            z.writestr("styles.xml", self._styles(), compress_type=zipfile.ZIP_DEFLATED)
            z.writestr("meta.xml", meta, compress_type=zipfile.ZIP_DEFLATED)
            if self.background:
                z.write(self.background, "Pictures/letterhead.png", compress_type=zipfile.ZIP_DEFLATED)
        return path


def soffice() -> str | None:
    """LibreOffice's command line, if installed (Linux 'soffice' / 'libreoffice', Windows and macOS default install paths)."""
    import shutil
    for name in ("soffice", "libreoffice"):
        if shutil.which(name):
            return shutil.which(name)
    for cand in (Path("C:/Program Files/LibreOffice/program/soffice.exe"), Path("C:/Program Files (x86)/LibreOffice/program/soffice.exe"),
                 Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")):
        if cand.exists():
            return str(cand)
    return None


def to_pdf(path: Path) -> Path | None:
    """Convert an ODF file to PDF next to it with LibreOffice headless; None when LibreOffice is not installed or fails."""
    import subprocess
    exe = soffice()
    if not exe:
        return None
    r = subprocess.run([exe, "--headless", "--convert-to", "pdf", "--outdir", str(path.parent), str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    out = path.with_suffix(".pdf")
    return out if r.returncode == 0 and out.exists() else None


class DatasheetODT:
    """Datasheets by group as a text document (0.11.12): the content of DatasheetODS, one chapter per item to buy on a new
    letterhead page: identification, attributes, components, control. `tags` restricts to some groups."""

    def __init__(self, db: ProjectDB, tags: list[str] | None = None, existing: bool = False):
        self.db, self.tags, self.existing = db, tags, existing          # 0.16.55 (issue #31): existing objects only when asked

    def build(self) -> OdtDoc:
        from .ods_export import datasheet_content
        db = self.db
        _d = for_lang(doc_lang(db.config))
        c = datasheet_content(db, self.tags, self.existing)
        lh = letterhead(db.config, db.root)
        doc = OdtDoc(lh["header"], lh["footer"], lh["background"], title=_d("Datasheets {code}").format(code=c["code"]))
        doc.para(c["title"], "Title")
        doc.para(c["note"], "Note")
        doc.heading(_d("Datasheets — one per item to buy (master with its same-as copies, or standalone item)"), 1)
        doc.table([1.0, 2.8, 1.4, 5.2, 4.6, 2.4], [_d("Qty"), _d("Datasheet"), _d("Class"), _d("Name"), _d("Tags"), _d("Maker / model")],
                  [[str(g["qty"]), (g["tag"], "b"), g["class_code"], g["name"], ", ".join(g["tags"]), g["model"]] for g in c["groups"]])
        for g in c["groups"]:
            doc.page_break()
            doc.para(c["title"], "Title")
            doc.heading(g["title"], 1)
            doc.table([3.4, 14.0], None, [[(k, "b"), v] for k, v in g["ident"]])
            doc.heading(_d("Attributes"), 2)
            if g["attrs"]:
                doc.table([4.2, 2.6, 1.4, 2.0, 1.6, 1.6, 1.6, 2.4], [_d("Attribute"), _d("Value"), _d("Uom"), _d("Status"), _d("Target"), _d("Min"), _d("Max"), _d("Source")],
                          [[a["name"], (a["value"], "o") if a["proposed"] else a["value"], a["uom"], a["status"], a["target"], a["min"], a["max"], a["source"]] for a in g["attrs"]])
            else:
                doc.para(_d("(no attributes yet)"), "Note")
            doc.heading(_d("Components (nozzles, shaft, connections, internals)"), 2)
            if g["comps"]:
                doc.table([2.0, 1.8, 1.6, 2.8, 4.0, 5.2], [_d("Name"), _d("Kind"), _d("Direction"), _d("Role"), _d("Description"), _d("Attributes")],
                          [[(co["name"], "b"), co["kind"], co["direction"], co["role"], co["description"], co["attrs"]] for co in g["comps"]])
            else:
                doc.para(_d("(no components yet)"), "Note")
            if g["setpoints"] or g["alarms"] or g["thresholds"]:
                doc.heading(_d("Control (setpoints, alarms, thresholds of the master; linked copies follow it)"), 2)
                if g["setpoints"]:
                    doc.table([3.0, 2.2, 1.6, 2.4, 8.2], [_d("Setpoint — state"), _d("Value"), _d("Uom"), _d("Mode"), _d("Note")], g["setpoints"])
                if g["alarms"]:
                    doc.table([3.0, 1.6, 2.2, 1.6, 1.8, 7.2], [_d("Alarm — state"), _d("Type"), _d("Value"), _d("Uom"), _d("Delay s"), _d("Reaction")], g["alarms"])
                if g["thresholds"]:
                    doc.table([3.0, 2.0, 2.4, 2.2, 1.6, 6.2], [_d("Threshold — state"), _d("Code"), _d("Condition"), _d("Value"), _d("Uom"), _d("Action")], g["thresholds"])
            doc.para(_d("Values in orange are still proposed (not validated by the engineer). Objects of a typical are listed per instance."), "Note")
        return doc

    def write(self, path: Path) -> Path:
        return self.build().write(path)
