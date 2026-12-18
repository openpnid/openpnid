"""The colour of the instrumentation (0.14.6.1): one value, `instrument_color` at the top of pid/symbols.json.

The styles of symbols.json (bubbles, signal lines, the line of a mounted instrument) and the signal groups of line_styles.json
write `@instrument` where the colour goes; whoever reads the two files gets the colour put in its place. To change the colour of
every instrument, bubble, signal and legend entry: change `instrument_color` only.
"""
from __future__ import annotations

import json
from pathlib import Path

DEFAULT = "#18a303"                     # 0.15.31: 15P green; 0.14.6.1: 15P blue — the old #1f3864 looked black
TOKEN = "@instrument"
SYMBOLS_FILE = Path(__file__).resolve().parent / "symbols.json"


def instrument_color() -> str:
    try:
        return json.loads(SYMBOLS_FILE.read_text(encoding="utf-8")).get("instrument_color") or DEFAULT
    except (OSError, ValueError):
        return DEFAULT


def resolve(data, color: str | None = None):
    """`data` with every `@instrument` in its strings replaced by the colour (a copy; dicts and lists walked)."""
    if color is None:
        color = (data.get("instrument_color") if isinstance(data, dict) else None) or instrument_color()
    if isinstance(data, str):
        return data.replace(TOKEN, color)
    if isinstance(data, dict):
        return {k: resolve(v, color) for k, v in data.items()}
    if isinstance(data, list):
        return [resolve(v, color) for v in data]
    return data


def load_symbols() -> dict:
    """pid/symbols.json with the colour of the instrumentation in its styles."""
    return resolve(json.loads(SYMBOLS_FILE.read_text(encoding="utf-8")))


def load_json(path: Path) -> dict:
    """Any catalog that writes `@instrument` (line_styles.json), with the colour in place."""
    return resolve(json.loads(Path(path).read_text(encoding="utf-8")), instrument_color())
