"""Builds openpnid/component_catalog.json (PROVISIONAL): the standard components expected on every class
(nozzles, shaft, electrical / signal connections) and the attribute keys per component kind.

    python3 gen/build_component_catalog.py        rewrites openpnid/component_catalog.json from the tables below

This is the SOURCE of the first proposal; after the engineer's review (gen/component_proposal.py -> ODS,
gen/make_component_catalog.py -> JSON) the JSON is the reference and this script is history.

Levels of a class entry:  R = required (check warns when missing)   D = default (added when the object is
created, removable)   O = optional (offered in the "add component" list, not added).
Names: nozzles N1, N2… in catalog order, other kinds SH1 / EL1 / SG1 / IN1 / SP1; the role tells what it is.
"""

import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "openpnid" / "component_catalog.json"

# role -> (name, kind, direction)     direction: in | out | bidir | None
ROLES = {
    "inlet": ("Inlet", "nozzle", "in"), "outlet": ("Outlet", "nozzle", "out"), "vent": ("Vent", "nozzle", "out"),
    "overflow": ("Overflow", "nozzle", "out"), "drain": ("Drain", "nozzle", "out"), "manway": ("Manway", "nozzle", None),
    "handhole": ("Handhole", "nozzle", None), "sight_glass": ("Sight glass", "nozzle", None), "light_glass": ("Light glass", "nozzle", None),
    "level_probe": ("Level transmitter nozzle", "nozzle", None), "level_switch": ("Level switch nozzle", "nozzle", None),
    "level_switch_low": ("Low level switch nozzle", "nozzle", None), "level_switch_high": ("High level switch nozzle", "nozzle", None),
    "temperature_probe": ("Temperature probe nozzle", "nozzle", None), "pressure_tap": ("Pressure tap", "nozzle", None),
    "sample": ("Sample point", "nozzle", "out"), "cip_spray": ("CIP spray ball", "nozzle", "in"), "nitrogen": ("Nitrogen blanket", "nozzle", "in"),
    "psv": ("Safety valve nozzle", "nozzle", "out"), "agitator": ("Agitator nozzle", "nozzle", None),
    "jacket_in": ("Jacket inlet", "nozzle", "in"), "jacket_out": ("Jacket outlet", "nozzle", "out"),
    "coil_in": ("Coil inlet", "nozzle", "in"), "coil_out": ("Coil outlet", "nozzle", "out"),
    "suction": ("Suction", "nozzle", "in"), "discharge": ("Discharge", "nozzle", "out"), "seal_flush_in": ("Seal flush inlet", "nozzle", "in"),
    "seal_flush_out": ("Seal flush outlet", "nozzle", "out"), "casing_drain": ("Casing drain", "nozzle", "out"), "casing_vent": ("Casing vent", "nozzle", "out"),
    "relief": ("Relief connection", "nozzle", "out"), "shaft": ("Shaft", "shaft", "in"), "shaft_out": ("Shaft (driven)", "shaft", "out"),
    "power": ("Power supply", "electrical", "in"), "control_signal": ("Control signal", "signal", "in"),
    "feedback_signal": ("Feedback signal", "signal", "out"), "sensor_signal": ("Sensor signal", "signal", "out"),
    "thermistor": ("Thermistor leads", "signal", "out"), "heater": ("Anti-condensation heater supply", "electrical", "in"),
    "shell_in": ("Shell side inlet", "nozzle", "in"), "shell_out": ("Shell side outlet", "nozzle", "out"),
    "tube_in": ("Tube side inlet", "nozzle", "in"), "tube_out": ("Tube side outlet", "nozzle", "out"),
    "hot_in": ("Hot side inlet", "nozzle", "in"), "hot_out": ("Hot side outlet", "nozzle", "out"),
    "cold_in": ("Cold side inlet", "nozzle", "in"), "cold_out": ("Cold side outlet", "nozzle", "out"),
    "shell_vent": ("Shell side vent", "nozzle", "out"), "shell_drain": ("Shell side drain", "nozzle", "out"),
    "tube_vent": ("Tube side vent", "nozzle", "out"), "tube_drain": ("Tube side drain", "nozzle", "out"),
    "feed": ("Feed", "nozzle", "in"), "concentrate": ("Concentrate / product outlet", "nozzle", "out"), "vapour": ("Vapour outlet", "nozzle", "out"),
    "steam_in": ("Steam inlet", "nozzle", "in"), "condensate_out": ("Condensate outlet", "nozzle", "out"),
    "gas_in": ("Gas inlet", "nozzle", "in"), "gas_out": ("Gas outlet", "nozzle", "out"), "solids_out": ("Solids outlet", "nozzle", "out"),
    "underflow": ("Underflow", "nozzle", "out"), "air_in": ("Air inlet", "nozzle", "in"), "air_out": ("Air outlet", "nozzle", "out"),
    "water_in": ("Water inlet", "nozzle", "in"), "water_out": ("Water outlet", "nozzle", "out"), "make_up": ("Make-up water", "nozzle", "in"),
    "blowdown": ("Blowdown", "nozzle", "out"), "motive": ("Motive fluid inlet", "nozzle", "in"), "suction_gas": ("Suction (entrained gas)", "nozzle", "in"),
    "filtrate": ("Filtrate outlet", "nozzle", "out"), "cake_out": ("Cake / solids discharge", "nozzle", "out"), "backwash": ("Backwash inlet", "nozzle", "in"),
    "refrigerant_in": ("Refrigerant inlet", "nozzle", "in"), "refrigerant_out": ("Refrigerant outlet", "nozzle", "out"),
    "heavy_out": ("Heavy phase outlet", "nozzle", "out"), "light_out": ("Light phase outlet", "nozzle", "out"),
    "product_in": ("Product inlet", "nozzle", "in"), "product_out": ("Product outlet", "nozzle", "out"),
    "process_connection": ("Process connection", "nozzle", "bidir"), "impulse_line": ("Impulse line", "nozzle", "bidir"),
    "bypass": ("Bypass", "nozzle", "bidir"), "pilot": ("Pilot / sensing line", "nozzle", "in"), "actuator_air": ("Actuator air supply", "nozzle", "in"),
    "exhaust": ("Exhaust", "nozzle", "out"), "thermowell": ("Thermowell", "internal", None), "spray_nozzle": ("Spray nozzle", "internal", None),
    "demister": ("Demister", "internal", None), "vortex_breaker": ("Vortex breaker", "internal", None), "baffles": ("Baffles", "internal", None),
    "ladder": ("Ladder / platform", "other", None), "lifting_lugs": ("Lifting lugs", "other", None), "earthing": ("Earthing boss", "electrical", None),
    "spares": ("Spare parts set", "spare_part", None),
}

# class -> [(role, level, multiple?)]
R, D, O = "R", "D", "O"
CLASSES = {
    "TK": [("inlet", R, True), ("outlet", R, True), ("vent", D, False), ("overflow", D, False), ("drain", D, False), ("level_probe", D, False),
           ("temperature_probe", D, False), ("level_switch", D, True), ("manway", O, False), ("sight_glass", O, False), ("light_glass", O, False),
           ("agitator", O, False), ("cip_spray", O, True), ("nitrogen", O, False), ("psv", O, False), ("sample", O, False), ("pressure_tap", O, False),
           ("jacket_in", O, False), ("jacket_out", O, False), ("coil_in", O, False), ("coil_out", O, False), ("vortex_breaker", O, False),
           ("lifting_lugs", D, False), ("earthing", D, False)],
    "SR": [("inlet", R, False), ("outlet", R, False), ("drain", D, False), ("vent", O, False), ("pressure_tap", O, True), ("spares", O, False)],
    "FLT": [("inlet", R, False), ("outlet", R, False), ("drain", D, False), ("vent", D, False), ("backwash", O, False), ("pressure_tap", D, True),
            ("spares", O, False)],
    "CY": [("gas_in", R, False), ("gas_out", R, False), ("solids_out", R, False), ("drain", O, False), ("pressure_tap", O, True), ("manway", O, False)],
    "PU": [("suction", R, False), ("discharge", R, False), ("shaft", R, False), ("seal_flush_in", O, False), ("seal_flush_out", O, False),
           ("casing_drain", O, False), ("casing_vent", O, False), ("relief", O, False), ("jacket_in", O, False), ("jacket_out", O, False),
           ("pressure_tap", O, True), ("spares", O, False)],
    "CP": [("suction", R, False), ("discharge", R, False), ("shaft", R, False), ("relief", D, False), ("casing_drain", O, False),
           ("water_in", O, False), ("water_out", O, False), ("spares", O, False)],
    "FN": [("inlet", R, False), ("outlet", R, False), ("shaft", R, False), ("drain", O, False)],
    "EJ": [("motive", R, False), ("suction_gas", R, False), ("discharge", R, False)],
    "AG": [("shaft_out", R, False), ("shaft", R, False), ("spares", O, False)],
    "MX": [("inlet", R, True), ("outlet", R, False), ("shaft", R, False), ("drain", O, False), ("cip_spray", O, False)],
    "HE": [("hot_in", R, False), ("hot_out", R, False), ("cold_in", R, False), ("cold_out", R, False), ("shell_vent", D, False), ("shell_drain", D, False),
           ("tube_vent", D, False), ("tube_drain", D, False), ("temperature_probe", O, True), ("pressure_tap", O, True)],
    "EV": [("feed", R, False), ("concentrate", R, False), ("vapour", R, False), ("steam_in", R, False), ("condensate_out", R, False), ("vent", D, False),
           ("drain", D, False), ("sight_glass", O, True), ("temperature_probe", D, True), ("pressure_tap", D, True), ("cip_spray", O, False),
           ("manway", O, False), ("lifting_lugs", D, False)],
    "HT": [("inlet", R, False), ("outlet", R, False), ("power", R, False), ("thermistor", D, False), ("temperature_probe", D, False), ("drain", O, False),
           ("vent", O, False), ("earthing", D, False)],
    "CT": [("water_in", R, False), ("water_out", R, False), ("make_up", D, False), ("blowdown", D, False), ("overflow", D, False), ("drain", D, False),
           ("shaft", O, False)],
    "HP": [("hot_in", R, False), ("hot_out", R, False), ("cold_in", R, False), ("cold_out", R, False), ("power", R, False), ("control_signal", D, False),
           ("feedback_signal", D, False)],
    "DY": [("product_in", R, False), ("product_out", R, False), ("air_in", R, False), ("air_out", R, False), ("steam_in", O, False), ("condensate_out", O, False),
           ("drain", D, False), ("manway", O, False), ("sight_glass", O, True), ("temperature_probe", D, True), ("pressure_tap", D, True),
           ("shaft", O, False)],
    "CF": [("feed", R, False), ("heavy_out", R, False), ("light_out", R, False), ("shaft", R, False), ("drain", D, False), ("water_in", O, False),
           ("cip_spray", O, False), ("spares", O, False)],
    "CNV": [("inlet", R, True), ("outlet", R, True), ("shaft", R, False), ("drain", O, False)],
    "SCL": [("sensor_signal", R, False), ("power", D, False)],
    "DF": [("product_in", R, False), ("product_out", R, False), ("power", D, False), ("actuator_air", O, False), ("drain", O, False)],
    "MO": [("shaft_out", R, False), ("power", R, False), ("thermistor", D, False), ("heater", O, False), ("earthing", D, False)],
    "VSD": [("power", R, False), ("control_signal", R, False), ("feedback_signal", D, False), ("earthing", D, False)],
    "PK": [("inlet", R, True), ("outlet", R, True), ("power", D, False), ("control_signal", D, False), ("drain", O, False), ("vent", O, False)],
    "HV": [("inlet", R, False), ("outlet", R, False)],
    "XV": [("inlet", R, False), ("outlet", R, False), ("actuator_air", D, False), ("control_signal", D, False), ("feedback_signal", D, False),
           ("exhaust", O, False)],
    "TV": [("inlet", R, False), ("outlet", R, False), ("actuator_air", D, False), ("control_signal", D, False), ("feedback_signal", D, False),
           ("exhaust", O, False)],
    "PSV": [("inlet", R, False), ("outlet", R, False), ("pilot", O, False)],
    "PSE": [("inlet", R, False), ("outlet", R, False), ("sensor_signal", O, False)],
    "PCV": [("inlet", R, False), ("outlet", R, False), ("pilot", D, False)],
    "RO": [("inlet", R, False), ("outlet", R, False)],
    "SMP": [("inlet", R, False), ("outlet", R, False), ("actuator_air", O, False)],
    "CV": [("inlet", R, False), ("outlet", R, False)],
    "STR": [("inlet", R, False), ("outlet", R, False), ("bypass", O, False)],
    "HS": [("control_signal", R, False)],
    "TT": [("process_connection", R, False), ("sensor_signal", R, False), ("thermowell", D, False)],
    "PT": [("process_connection", R, False), ("sensor_signal", R, False), ("impulse_line", O, False)],
    "LT": [("process_connection", R, False), ("sensor_signal", R, False)],
    "FT": [("inlet", R, False), ("outlet", R, False), ("sensor_signal", R, False), ("power", O, False)],
    "AT": [("process_connection", R, False), ("sensor_signal", R, False), ("sample", O, False), ("power", O, False)],
    "WT": [("sensor_signal", R, False), ("power", O, False)],
    "ST": [("sensor_signal", R, False)],
    "ZT": [("sensor_signal", R, False)],
    "CALC": [],
    "LOOP": [],
}

# attribute keys per component kind: (group, key, uom, level, source, options|None, help)
KIND_ATTRS = {
    "nozzle": [
        ("connection", "size", "DN", R, "design", None, "nominal size, e.g. 50 (DN) — or inch in the uom"),
        ("connection", "rating", "", R, "design", ["PN6", "PN10", "PN16", "PN25", "PN40", "150#", "300#", "n/a"], "PN6 | PN10 | PN16 | PN25 | PN40 | 150# | 300# | n/a"),
        ("connection", "connection", "", R, "design", ["flange EN 1092-1", "flange ASME B16.5", "clamp ISO 2852", "DIN 11851", "SMS 1145", "tri-clamp",
                                                     "thread BSP", "thread NPT", "weld", "socket weld", "coupling"],
         "flange EN 1092-1 | flange ASME B16.5 | clamp ISO 2852 | DIN 11851 | SMS 1145 | tri-clamp | thread BSP | thread NPT | weld | socket weld | coupling"),
        ("connection", "facing", "", "D", "design", ["RF", "FF", "RTJ", "n/a"], "RF | FF | RTJ | n/a"),
        ("connection", "blind", "", "D", "design", ["no", "yes"], "no | yes"),
        ("location", "position", "", "D", "design", ["top", "side", "bottom", "top-side", "bottom-side", "end", "front", "back"],
         "top | side | bottom | top-side | bottom-side | end | front | back"),
        ("location", "elevation", "mm", "D", "design", None, "from the tangent line / base, for vessels"),
        ("location", "orientation", "°", "D", "design", None, "angle from the drawing reference (0° = front), clockwise seen from above"),
        ("location", "projection", "mm", "V", "vendor", None, "face of flange to shell"),
        ("construction", "material", "", "D", "design", None, "default: the body material"),
        ("construction", "reinforcement", "", "V", "vendor", ["none", "pad", "self-reinforced"], "none | pad | self-reinforced"),
        ("construction", "internal", "", "D", "design", None, "internal extension: dip pipe, spray ball, vortex breaker…"),
        ("process", "line_number", "", "D", "design", None, "line connected (from the line list, when it exists)"),
        ("process", "note", "", "D", "design", None, ""),
    ],
    "shaft": [
        ("connection", "shaft_diameter", "mm", "V", "vendor", None, ""),
        ("connection", "coupling", "", "D", "design", ["direct", "flexible", "belt", "gearbox", "magnetic"], "direct | flexible | belt | gearbox | magnetic"),
        ("connection", "key", "", "V", "vendor", None, "key / keyway standard"),
        ("connection", "guard", "", "D", "design", ["yes", "no"], "yes | no"),
        ("process", "note", "", "D", "design", None, ""),
    ],
    "electrical": [
        ("electrical", "voltage", "V", R, "design", ["400", "230", "230/400", "690", "24 DC"], "400 | 230 | 230/400 | 690 | 24 DC"),
        ("electrical", "phases", "", "D", "design", ["3", "1", "DC"], "3 | 1 | DC"),
        ("electrical", "power", "kW", R, "design", None, "installed power"),
        ("electrical", "current", "A", "V", "vendor", None, "rated current"),
        ("electrical", "terminal_box", "", "D", "design", None, "position / type of the terminal box"),
        ("electrical", "cable_entry", "", "D", "design", None, "e.g. M25, 2 x M32"),
        ("electrical", "protection_class", "", "D", "design", ["IP54", "IP55", "IP65", "IP66", "IP67"], "IP54 | IP55 | IP65 | IP66 | IP67"),
        ("electrical", "atex", "", "D", "design", None, "Ex marking when in a zone"),
        ("process", "note", "", "D", "design", None, ""),
    ],
    "signal": [
        ("signal", "signal_type", "", R, "design", ["4-20 mA", "4-20 mA HART", "0-10 V", "Pt100", "PNP 24 V", "NPN 24 V", "dry contact", "Modbus RTU", "Profinet", "IO-Link", "pulse"],
         "4-20 mA | 4-20 mA HART | 0-10 V | Pt100 | PNP 24 V | NPN 24 V | dry contact | Modbus RTU | Profinet | IO-Link | pulse"),
        ("signal", "wires", "", "D", "design", ["2", "3", "4", "bus"], "2 | 3 | 4 | bus"),
        ("signal", "loop_powered", "", "D", "design", ["yes", "no"], "yes | no"),
        ("signal", "connector", "", "D", "design", ["M12", "terminal box", "cable gland", "plug"], "M12 | terminal box | cable gland | plug"),
        ("signal", "io_type", "", "D", "design", ["AI", "AO", "DI", "DO", "bus"], "AI | AO | DI | DO | bus"),
        ("process", "note", "", "D", "design", None, ""),
    ],
    "internal": [
        ("construction", "type", "", "D", "design", None, "e.g. demister pad, spray ball 360°, anchor impeller"),
        ("construction", "material", "", "D", "design", None, ""),
        ("construction", "removable", "", "D", "design", ["yes", "no"], "yes | no"),
        ("process", "note", "", "D", "design", None, ""),
    ],
    "spare_part": [
        ("spares", "scope", "", "D", "design", ["commissioning", "2 years operation", "capital"], "commissioning | 2 years operation | capital"),
        ("spares", "quantity", "", "D", "design", None, ""),
        ("process", "note", "", "D", "design", None, ""),
    ],
    "other": [
        ("process", "note", "", "D", "design", None, ""),
    ],
}


def build() -> dict:
    roles = {code: {"name": n, "kind": k, **({"direction": d} if d else {})} for code, (n, k, d) in ROLES.items()}
    classes = {}
    for cls, items in CLASSES.items():
        lst = []
        for role, level, multiple in items:
            assert role in ROLES, role
            e = {"role": role, "level": level}
            if multiple:
                e["multiple"] = True
            lst.append(e)
        classes[cls] = lst
    kinds = {}
    for kind, attrs in KIND_ATTRS.items():
        kinds[kind] = []
        for group, key, uom, level, source, options, help_ in attrs:
            a = {"group": group, "key": key, "uom": uom, "level": level, "source": source}
            if options:
                a["options"] = options
            if help_:
                a["help"] = help_
            kinds[kind].append(a)
    alias = json.loads((OUT.parent / "attr_catalog.json").read_text(encoding="utf-8")).get("alias", {})
    return {
        "_doc": ["Standard components per class (nozzles, shaft, electrical and signal connections, internals) and attribute keys",
                 "per component kind, for the guided forms and check().",
                 "PROVISIONAL: generated by gen/build_component_catalog.py, not yet validated by the engineer (review ODS: gen/component_proposal.py).",
                 "classes: [{role, level R (required: check warns if missing) | D (default: added when the object is created) | O (optional: offered), multiple?}]",
                 "roles: role code -> name, kind (nozzle | shaft | electrical | signal | internal | spare_part | other), direction.",
                 "kinds: attribute keys per component kind (same format as attr_catalog.json). alias: classes sharing another class's list.",
                 "Names: nozzles N1, N2… in catalog order; shaft SH1, electrical EL1, signal SG1, internal IN1, spare parts SP1, other OT1."],
        "status": "provisional",
        "name_prefix": {"nozzle": "N", "shaft": "SH", "electrical": "EL", "signal": "SG", "internal": "IN", "spare_part": "SP", "other": "OT"},
        "roles": roles, "classes": classes, "kinds": kinds, "alias": alias}


if __name__ == "__main__":
    cat = build()
    OUT.write_text(json.dumps(cat, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    n = sum(len(v) for v in cat["classes"].values())
    print(f"Written: {OUT} — {len(cat['classes'])} classes, {n} component entries, {len(cat['roles'])} roles, "
          f"{sum(len(v) for v in cat['kinds'].values())} attribute keys in {len(cat['kinds'])} kinds")
