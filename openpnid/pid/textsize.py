"""0.15.56 (point 53): the width of a one-line text of the P&ID, estimated from its characters.

The P&ID writes its texts in Liberation Sans, which has the same advance widths as Helvetica / Arial: the table below holds
those widths (thousandths of the font size) for the printable ASCII characters; any other character counts as a digit.
draw.io measures the text again when it draws it, so the estimate only has to be close: it sizes the box of a text so that the
box is about as long as the text — short for a short text, long for a long one."""

_W = {
    " ": 278, "!": 278, '"': 355, "#": 556, "$": 556, "%": 889, "&": 667, "'": 191, "(": 333, ")": 333, "*": 389, "+": 584,
    ",": 278, "-": 333, ".": 278, "/": 278, ":": 278, ";": 278, "<": 584, "=": 584, ">": 584, "?": 556, "@": 1015,
    "A": 667, "B": 667, "C": 722, "D": 722, "E": 667, "F": 611, "G": 778, "H": 722, "I": 278, "J": 500, "K": 667, "L": 556,
    "M": 833, "N": 722, "O": 778, "P": 667, "Q": 778, "R": 722, "S": 667, "T": 611, "U": 722, "V": 667, "W": 944, "X": 667,
    "Y": 667, "Z": 611, "[": 278, "\\": 278, "]": 278, "^": 469, "_": 556, "`": 333,
    "a": 556, "b": 556, "c": 500, "d": 556, "e": 556, "f": 278, "g": 556, "h": 556, "i": 222, "j": 222, "k": 500, "l": 222,
    "m": 833, "n": 556, "o": 556, "p": 556, "q": 556, "r": 333, "s": 500, "t": 278, "u": 556, "v": 500, "w": 722, "x": 500,
    "y": 500, "z": 500, "{": 334, "|": 260, "}": 334, "~": 584, "°": 400, "µ": 556, "²": 333, "³": 333, "·": 278, "–": 556,
    "—": 1000, "→": 1000, "←": 1000,
}
_DIGIT = 556
_W.update({ch: _DIGIT for ch in "0123456789"})


# 0.15.63 (point 59.2): Liberation Sans Bold (Helvetica-Bold metrics) where it differs from the regular — the tags are bold
_B = dict(_W)
_B.update({"A": 722, "B": 722, "C": 722, "D": 722, "E": 667, "F": 611, "G": 778, "H": 722, "I": 278, "J": 556, "K": 722, "L": 611,
           "M": 833, "N": 722, "O": 778, "P": 667, "Q": 778, "R": 722, "S": 667, "T": 611, "U": 722, "V": 667, "W": 944, "X": 667,
           "Y": 667, "Z": 611, "a": 556, "b": 611, "c": 556, "d": 611, "e": 556, "f": 333, "g": 611, "h": 611, "i": 278, "j": 278,
           "k": 556, "l": 278, "m": 889, "n": 611, "o": 611, "p": 611, "q": 611, "r": 389, "s": 556, "t": 333, "u": 611, "v": 556,
           "w": 778, "x": 556, "y": 556, "z": 500, "-": 333, ".": 278, ":": 333, "(": 333, ")": 333, " ": 278, "_": 556})


def text_width(text: str, font_size: float, bold: bool = False) -> float:
    """The width, in px, of `text` on one line at `font_size` (Liberation Sans, regular or bold)."""
    table = _B if bold else _W
    return sum(table.get(ch, _DIGIT) for ch in text or "") * font_size / 1000.0


def box_width(text: str, font_size: float, margin: float = 4.0, lo: float = 10.0, hi: float = 120.0, bold: bool = False) -> float:
    """The width of the box of a one-line text: the text, a small margin (draw.io keeps 2 px each side), at least `lo`, at most
    `hi` (a longer text runs out of its box, like before), rounded up to half a pixel."""
    w = text_width(text, font_size, bold) + margin
    w = min(max(w, lo), hi)
    return int(w * 2 + 0.999) / 2


def style_box(text: str, style: str, hi: float = 400.0) -> float:
    """0.15.63 (point 59.2): the width of the box of a text of the P&ID drawn with `style` (its fontSize, bold when fontStyle has
    bit 1): the tag and the name of a symbol. `text` is plain (no html)."""
    import re
    m = re.search(r"(?:^|;)fontSize=([\d.]+)", style or "")
    fs = float(m[1]) if m else 8.0
    b = re.search(r"(?:^|;)fontStyle=(\d+)", style or "")
    return box_width(text, fs, hi=hi, bold=bool(b and int(b[1]) & 1))


def wrapped(text: str, font_size: float, width: float, bold: bool = False) -> list | None:
    """0.17.3: the lines of a text in a box `width` px wide, broken where a browser breaks it (at a space, after a hyphen); None: a
    word alone is wider than the box."""
    import re
    lines, now = [], ""
    for part in re.findall(r"[^\s-]*-+|[^\s-]+|\s+", text or ""):
        if text_width((now + part).strip(), font_size, bold) <= width:
            now += part
            continue
        if part.strip() and text_width(part, font_size, bold) > width:
            return None
        lines.append(now.strip())
        now = part.lstrip()
    if now.strip():
        lines.append(now.strip())
    return lines


def fitting_size(paragraphs: list, width: float, height: float, sizes, line: float = 1.2):
    """0.17.3: the first of `sizes` at which the paragraphs [(text, bold)] fit a box of width x height px, wrapped: (size, lines) — the
    last one when none does (lines None)."""
    for size in sizes:
        out = []
        for text, bold in paragraphs:
            got = wrapped(text, size, width, bold)
            if got is None:
                break
            out += got
        else:
            if len(out) * size * line <= height:
                return size, len(out)
    return sizes[-1], None
