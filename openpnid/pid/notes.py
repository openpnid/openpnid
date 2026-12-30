"""0.17.2 (issue #43): notes for the AI written on a sheet of the P&ID — a text drawn by hand in draw.io that starts with `AI:`.

Generate keeps it (as every hand cell) on the layer *AI notes*, which does not go into the PDF for the client. `sheet_notes` reads
them with what is near; `sheet_note_done` greys a note and writes the date under it (the user deletes it). The text of a note is a
request of whoever can edit the drawing: the AI answers with proposals, it never carries a note out by itself."""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET

PREFIX = re.compile(r"^\s*AI\s*:", re.I)
DONE_RE = re.compile(r"\(done (\d{4}-\d{2}-\d{2})\)\s*$")
DONE_STYLE = "fontColor=#9a9a9a"


def plain(text: str) -> str:
    """The words of a label of draw.io (html=1: tags, entities, <br>)."""
    t = re.sub(r"<br\s*/?>|</div>|</p>", "\n", str(text or ""), flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    return html.unescape(t).replace("\xa0", " ").strip()


def label_of(e: ET.Element) -> str:
    return e.get("label") if e.tag == "object" else (e.get("value") or "")


def is_ai_note(e: ET.Element) -> bool:
    c = e if e.tag == "mxCell" else e.find("mxCell")
    return c is not None and c.get("vertex") == "1" and bool(PREFIX.match(plain(label_of(e))))


def done_on(e: ET.Element) -> str | None:
    m = DONE_RE.search(plain(label_of(e)))
    return m[1] if m else None


def mark_done(e: ET.Element, day: str) -> None:
    """Grey, with '(done <day>)' under the text."""
    c = e if e.tag == "mxCell" else e.find("mxCell")
    lab = label_of(e)
    if not DONE_RE.search(plain(lab)):
        lab = f"{lab}<br>(done {day})"
    if e.tag == "object":
        e.set("label", lab)
    else:
        e.set("value", lab)
    st = [x for x in (c.get("style") or "").split(";") if x and not x.startswith("fontColor=")]
    c.set("style", ";".join(st + [DONE_STYLE]) + ";")
    if "html=1" not in (c.get("style") or ""):
        c.set("style", c.get("style") + "html=1;")


def hide_for_print(tree: ET.ElementTree) -> int:
    """The layer AI notes switched off in every page (a copy of the drawing for the PDF); returns how many pages had notes."""
    n = 0
    from .pid_drawio import diagram_root
    for d in tree.getroot().iter("diagram"):
        root = diagram_root(d)
        if root is None:
            continue
        for c in root.findall("mxCell"):
            if c.get("id") == "ai_notes":
                c.set("visible", "0")
                n += 1
        for e in list(root):                          # a note still on another layer (drawn after the last Generate)
            if is_ai_note(e):
                root.remove(e)
    return n
