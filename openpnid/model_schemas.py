"""0.15.134 (prerequisite S7 of the AI operations) — JSON Schema of the model files, made from webui/forms.json.

The forms of the dashboard already say, section by section, which fields a record has, of which type, which are required and
which choices they take. This module turns that into one JSON Schema (draft 2020-12) per model file, written to docs/schemas/ by
gen/make_model_schemas.py, so that an AI or a script knows the shape of a file before writing it.

The schemas are NOT applied at the Load: the Load validates the files as before (and much more: tags, roles, references). They
describe, they do not refuse. Every object admits fields that are not listed (`additionalProperties: true`): the Load writes some
of its own (tag, id, the local number of a line of a typical…), older files carry fields the forms no longer show.
`validate()` is a small checker of the part of JSON Schema used here (type, enum, required, properties, items), so that the tests
need no other package.
"""

from __future__ import annotations

import json
from pathlib import Path

PKG = Path(__file__).resolve().parent
FORMS = PKG / "webui" / "forms.json"
FILES = {"bfd": "bfd_model.json", "pfd": "pfd_model.json", "bal": "balance_model.json", "ctrl": "ctrl_model.json",
         "team": "team_model.json", "piping": "piping_model.json"}
OBJ = {"type": "object"}
OBJS = {"type": "array", "items": {"type": "object"}}
TEXTS = {"type": "array", "items": {"type": "string"}}
# the 'lines' fields of the forms: a text in the form, this in the file (webui/models.py › LINE_FORMATS)
LINES = {"codes": TEXTS, "attrs": OBJ, "dn_table": OBJ, "consumption": OBJ, "limits": {"type": "array"}, "taps": OBJS,
         "outputs": OBJS, "ports": OBJS, "components": OBJS}
TYPES = {"text": {"type": "string"}, "uom": {"type": "string"}, "formula": {"type": "string"}, "int": {"type": "integer"},
         "float": {"type": "number"}, "float_or_ref": {"type": ["number", "string"]}, "bool": {"type": ["boolean", "integer"]}, "attrs_table": OBJ, "components_table": OBJS,
         "ports_table": OBJS, "line_values": OBJ, "calc_inputs": OBJS, "calc_output": OBJ}
# the values of the balance are not in the forms (page Balance): written here from db.ProjectDB._load_bal
BAL_VALUES = {
    "streams": {"type": "object", "description": "values of the PFD streams: {number: {CASE: {property: value | [value, source], "
                "composition: {substance: fraction | [fraction, source]}}}} — sources BOD, calc (default), assumption",
                "additionalProperties": {"type": "object"}},
    "consumptions": {"type": "object", "description": "utility consumptions: {equipment id: {CASE: {UTILITY: value | [value, source]}}} "
                     "— sources BOD, calc (default), assumption, vendor", "additionalProperties": {"type": "object"}},
}


def _field(f: dict) -> dict:
    t = f["type"]
    if t == "lines":
        out = dict(LINES.get(f.get("format"), {}))
    elif t == "choice":
        if f.get("source", "static") == "static" and f.get("options"):
            out = {"type": "string", "enum": list(f["options"])}
        else:
            out = {"type": ["string", "integer"]}
    else:
        out = dict(TYPES.get(t, {}))
    if out.get("type") and "array" not in out["type"] and "object" not in out["type"]:      # a value may be null: empty, as in the form
        ty = out["type"]
        out["type"] = (ty if isinstance(ty, list) else [ty]) + ["null"]
        if "enum" in out:
            out["enum"] = out["enum"] + [None]
    words = [f.get("help") or ""]
    if f.get("readonly"):
        words.append("written by the Load")
    if f.get("classes"):
        words.append("only for the classes " + ", ".join(f["classes"]))
    if t == "choice" and f.get("source") not in (None, "static"):
        words.append("one of " + f["source"])
    text = "; ".join(w for w in words if w)
    if text:
        out["description"] = text
    if "default" in f:
        out["default"] = f["default"]
    return out


def _record(sections: dict, name: str) -> dict:
    sec = sections[name]
    props = {f["name"]: _field(f) for f in sec.get("fields", [])}
    req = [f["name"] for f in sec.get("fields", []) if f.get("required") and not f.get("readonly")]
    child = sec.get("children")
    if child:
        key = sections[child].get("list_key", child)
        props[key] = {"type": "array", "description": sections[child].get("title", ""), "items": _record(sections, child)}
    out = {"type": "object", "description": sec.get("title", ""), "properties": props, "additionalProperties": True}
    if sec.get("key"):
        out["description"] += " — key: " + " + ".join(sec["key"])
    if req:
        out["required"] = req
    return out


def schemas() -> dict[str, dict]:
    """{file name: JSON Schema} of every model file."""
    spec = json.loads(FORMS.read_text(encoding="utf-8"))["files"]
    out = {}
    for key, fname in FILES.items():
        f = spec[key]
        secs = f["sections"]
        props = {"level": {"type": "string"}, "_meta": {"type": "object", "description": "version and history of the dashboard's saves"}}
        for name, sec in secs.items():
            if sec.get("parent"):
                continue
            props[name] = {"type": "array", "description": sec.get("title", ""), "items": _record(secs, name)}
        if key == "bal":
            props.update(BAL_VALUES)
        out[fname] = {"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": f"https://openpnid.org/schemas/{fname[:-5]}.schema.json",
                      "title": f"OpenPnID — {f.get('title', key)} ({fname})",
                      "description": "Made from the forms of the dashboard (webui/forms.json). Not applied at the Load: it describes the file; "
                                     "the Load validates it. Fields not listed are allowed (some are written by the Load).",
                      "type": "object", "properties": props, "additionalProperties": True}
    return out


def text_of(schema: dict) -> str:
    return json.dumps(schema, indent=2, ensure_ascii=False) + "\n"


JSON_TYPES = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool, "null": type(None)}


def validate(data, schema: dict, where: str = "$") -> list[str]:
    """The problems of `data` against `schema` (the subset used by schemas(): type, enum, required, properties, items,
    additionalProperties as a schema). [] = it fits."""
    probs = []
    types = schema.get("type")
    if types:
        types = [types] if isinstance(types, str) else types
        ok = False
        for t in types:
            py = JSON_TYPES[t]
            if isinstance(data, py) and not (t in ("integer", "number") and isinstance(data, bool)):
                ok = True
        if not ok:
            return [f"{where}: {type(data).__name__} where {'/'.join(types)} is expected"]
    if "enum" in schema and data not in schema["enum"]:
        probs.append(f"{where}: {data!r} is not one of {schema['enum']}")
    if isinstance(data, dict):
        for k in schema.get("required", []):
            if k not in data:
                probs.append(f"{where}: '{k}' is missing")
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties")
        for k, v in data.items():
            if k in props:
                probs += validate(v, props[k], f"{where}.{k}")
            elif isinstance(extra, dict):
                probs += validate(v, extra, f"{where}.{k}")
    if isinstance(data, list) and isinstance(schema.get("items"), dict):
        for i, v in enumerate(data):
            probs += validate(v, schema["items"], f"{where}[{i}]")
    return probs
