-- 15P document chain — project database schema
-- Two independent levels, no cross-check between them:
--   BFD: cells/units structure, streams between units and battery limits (clarifies the structure)
--   PFD: equipment (main items, e.g. an evaporator with its feed pump), process streams between
--        equipment and battery limits, utility consumptions per equipment and case
--        (base of the preliminary mass & energy balances and of utility sizing)
-- Tagged sub_equipment: equipment list and (later) P&ID; not drawn in the PFD.
-- Control (level CTRL, file ctrl_model.json): behaviours with flags, plant states, equipment x states,
-- setpoints, alarms, thresholds, control loops with outputs (split range).
-- Balance (level BAL, file balance_model.json): operating cases, stream properties, substances, recorded
-- values and compositions of the PFD streams per case, utility consumptions per equipment and case.
-- The toolchain records the balance, it never computes it.
-- Typicals (0.9): a master block defined once (typical + its sub_equipment with a role) and instantiated by
-- equipment rows with typical_code + n; the instances' objects are ordinary sub_equipment rows expanded at load.
-- Readable views (JOINs done) are in views.sql, re-created at every init.
-- Piping (0.11, level PIPING, file 03_schematics/pid/piping_model.json): pipe classes (project copy of a library),
-- lines from nozzle to nozzle with a pure number, process values per case suggested by the balance, networks.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS project (
    id        INTEGER PRIMARY KEY CHECK (id = 1),   -- one project per database
    code      TEXT NOT NULL,
    name      TEXT NOT NULL,
    client    TEXT,
    revision  TEXT NOT NULL DEFAULT '0'
);

-- Physical hierarchy (15P standard): Cell -> Unit -> Equipment (group) -> SubEquipment (tagged) -> Component
CREATE TABLE IF NOT EXISTS cell (
    id    INTEGER PRIMARY KEY,
    code  TEXT NOT NULL UNIQUE,          -- e.g. '30'
    name  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS unit (
    id          INTEGER PRIMARY KEY,
    cell_id     INTEGER NOT NULL REFERENCES cell(id),
    code        TEXT NOT NULL,           -- e.g. '020'
    name        TEXT NOT NULL,
    description TEXT,
    optional    INTEGER NOT NULL DEFAULT 0,   -- 1 = optional module
    in_bfd      INTEGER NOT NULL DEFAULT 1,   -- 0 = not a process block (e.g. control panel)
    UNIQUE (cell_id, code)
);

-- Typical: a block defined once and instantiated N times (KiCad hierarchical sheet). The master owns
-- the objects (sub_equipment with a role, attributes, components, behaviour) and the control data per
-- role; an instance (equipment.typical_code + n) owns only its identity, tags, streams and consumptions.
-- Instances are always identical to the master: no per-instance deviation (make another typical).
CREATE TABLE IF NOT EXISTS typical (
    code        TEXT PRIMARY KEY,        -- 'EVAP_TRAIN'
    name        TEXT NOT NULL,
    description TEXT,
    origin_blueprint TEXT,               -- 0.10: imported from a library blueprint (code), its version and hash, when
    origin_version   TEXT,
    origin_hash      TEXT,
    imported_at      TEXT
);

-- Master objects of a typical (what the instances are expanded from): role, class, name template with '{n}'
CREATE TABLE IF NOT EXISTS typical_object (
    typical_code TEXT NOT NULL REFERENCES typical(code) ON DELETE CASCADE,
    role         TEXT NOT NULL,          -- 'feed_pump'
    class_code   TEXT NOT NULL,
    name         TEXT NOT NULL,          -- 'Evaporator {n} feed pump'
    behaviour    TEXT,
    sort         INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (typical_code, role)
);

-- Ports: the typical's connection points towards the outside (sheet-symbol pins of the P&ID page). 0.15.38: bidir (a vent that
-- breathes both ways), kind (process / utility lines, signal / power connections), service and DN proposed, a description
CREATE TABLE IF NOT EXISTS typical_port (
    typical_code TEXT NOT NULL REFERENCES typical(code) ON DELETE CASCADE,
    code         TEXT NOT NULL,          -- 'FEED'
    name         TEXT NOT NULL,
    direction    TEXT NOT NULL CHECK (direction IN ('in', 'out', 'bidir')),
    kind         TEXT NOT NULL DEFAULT 'process' CHECK (kind IN ('process', 'utility', 'signal', 'power')),
    service      TEXT,                   -- line service (PROD, LS…) or the signal type (4-20mA…)
    size         REAL,                   -- DN of a process / utility port
    description  TEXT,
    sort         INTEGER NOT NULL DEFAULT 0,
    uom          TEXT,                   -- 0.15.76 (point 65): the unit of a signal port (optional)
    rule         TEXT,                   -- 0.15.78 (point 65): the rule outside, JSON {mode: same_source, source: TAG:signal}
    PRIMARY KEY (typical_code, code)
);

-- Equipment: main item drawn as one PFD block (e.g. 'Evaporator train 1' = evaporator +
-- separator + feed pump + motor). No tag of its own (tags live on sub_equipment).
-- The id is the reference used by PFD streams and is written into the PFD model file:
-- AUTOINCREMENT = an id is never reused. Soft delete: status='deleted'.
-- typical_code + n: this equipment is instance n of a typical (its sub_equipment come from the master).
CREATE TABLE IF NOT EXISTS equipment (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    unit_id      INTEGER NOT NULL REFERENCES unit(id),
    name         TEXT NOT NULL,          -- e.g. 'Evaporator train 1'
    description  TEXT,
    optional     INTEGER NOT NULL DEFAULT 0,
    status       TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'deleted')),
    typical_code TEXT REFERENCES typical(code),
    n            INTEGER,                -- instance number, used in the names of its objects ('{n}')
    scope        TEXT                    -- 0.16.55 (issue #31): 'existing' = already on site (in the model, out of the purchasing lists); NULL = new
);
-- names unique among ACTIVE equipment of a unit (a deleted name can be reused by a new equipment)
CREATE UNIQUE INDEX IF NOT EXISTS equipment_active_name ON equipment (unit_id, name) WHERE status = 'active';

-- Catalog model: one maker+model shared by many tagged items (one datasheet/RFQ, qty N)
-- 0.15.67 (point 60): the parts of a catalog this project uses — the copy kept in the PFD model (section parts), loaded here.
-- The catalog itself is outside the project (a folder of the library); the project keeps the part as it was when it was taken.
CREATE TABLE IF NOT EXISTS part (
    id          INTEGER PRIMARY KEY,
    catalog     TEXT NOT NULL,
    code        TEXT NOT NULL,
    class_code  TEXT,
    name        TEXT,
    description TEXT,
    maker       TEXT,
    model       TEXT,
    stock_code  TEXT,
    price       REAL,
    currency    TEXT,
    price_date  TEXT,
    hash        TEXT,
    status      TEXT,
    copied      TEXT,
    UNIQUE (catalog, code)
);

CREATE TABLE IF NOT EXISTS part_supplier (
    part_id         INTEGER NOT NULL REFERENCES part(id),
    supplier        TEXT NOT NULL,
    supplier_code   TEXT,
    moq             REAL,
    lead_time_weeks REAL,
    preferred       INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (part_id, supplier)
);

CREATE TABLE IF NOT EXISTS part_spare (
    part_id     INTEGER NOT NULL REFERENCES part(id),
    spare_code  TEXT NOT NULL,
    qty         REAL,
    kind        TEXT,
    recommended INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (part_id, spare_code)
);

CREATE TABLE IF NOT EXISTS equipment_model (
    id          INTEGER PRIMARY KEY,
    maker       TEXT NOT NULL,
    model       TEXT NOT NULL,
    description TEXT,
    UNIQUE (maker, model)
);

-- Behaviour of a tagged object: what the automation expects from it. Flags drive the
-- completeness checks and the future lists (I/O list, datasheets, 3D). Defaults seeded from
-- behaviours.json; a project may add/override behaviours in ctrl_model.json.
CREATE TABLE IF NOT EXISTS behaviour (
    code          TEXT PRIMARY KEY,      -- 'passive', 'active', 'probe', 'loop', 'calc', ...
    name          TEXT NOT NULL,
    description   TEXT,
    has_setpoint  INTEGER NOT NULL DEFAULT 0,
    has_alarm     INTEGER NOT NULL DEFAULT 0,
    has_threshold INTEGER NOT NULL DEFAULT 0,
    has_uom       INTEGER NOT NULL DEFAULT 0,
    has_state     INTEGER NOT NULL DEFAULT 0,
    is_controller INTEGER NOT NULL DEFAULT 0,
    can_be_pv     INTEGER NOT NULL DEFAULT 0,
    can_be_output INTEGER NOT NULL DEFAULT 0,
    in_pid        INTEGER NOT NULL DEFAULT 1,
    has_io        INTEGER NOT NULL DEFAULT 0,
    has_datasheet INTEGER NOT NULL DEFAULT 0,
    is_physical   INTEGER NOT NULL DEFAULT 1,
    can_be_interlocked INTEGER NOT NULL DEFAULT 0,   -- 0.10: may be the target of an interlock (active devices, loops)
    has_onoff     INTEGER NOT NULL DEFAULT 0,        -- 0.10: has a running/stopped (open/closed) state usable as an interlock term
    is_digital    INTEGER NOT NULL DEFAULT 0         -- 0.10: switch (LS, PS, ZS...): true/false, usable as an interlock term
);

-- SubEquipment: the tagged object. 15P tag is DERIVED (view v_tag), never stored:
-- cell.code + unit.code + class_code + seq as %03d  ->  '30020EV001'.
-- unit_id is denormalized from equipment.unit_id so tag uniqueness is enforced
-- by SQLite; check() verifies it matches the parent equipment.
-- Soft delete: status='deleted' keeps the row so seq is NEVER reused (gaps are fine).
CREATE TABLE IF NOT EXISTS sub_equipment (
    id           INTEGER PRIMARY KEY,
    equipment_id INTEGER NOT NULL REFERENCES equipment(id),
    unit_id      INTEGER NOT NULL REFERENCES unit(id),
    class_code   TEXT NOT NULL,          -- 'PU', 'MO', 'EV'... validated against the catalog by check()
    seq          INTEGER NOT NULL,       -- assigned by the DB via tag_sequence, monotonic
    name         TEXT NOT NULL,
    service      TEXT,
    tag_client   TEXT,                   -- optional client tag, e.g. '260PU_02'
    model_id     INTEGER REFERENCES equipment_model(id),
    behaviour    TEXT,                   -- behaviour.code: from the model or the catalog default; check() verifies it exists
    optional     INTEGER NOT NULL DEFAULT 0,
    status       TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'deleted')),
    role         TEXT,                   -- role in the typical ('feed_pump') when the equipment is an instance
    drives_id    INTEGER REFERENCES sub_equipment(id),   -- 0.10.2: the object this driver serves (MO -> machine, VSD -> MO), same equipment
    tag_letters  TEXT,                   -- 0.10.5: letters of the tag when they differ from class_code: LOOP -> LIC / TIC / MOIC (from the PV or by hand)
    same_as_id   INTEGER REFERENCES sub_equipment(id),   -- 0.11.5: master of an identical item (data and components come from it)
    same_as_ctrl INTEGER NOT NULL DEFAULT 0,             -- 0.11.5: 1 = the copy follows the setpoints / alarms / thresholds of the master
    mounted_on_id     INTEGER REFERENCES sub_equipment(id),   -- 0.13.0: the object whose nozzle carries this one (PFD model, field mounted_on)
    mounted_on_nozzle TEXT,                                   -- 0.13.0: component name of that nozzle (N7) — resolved by name at every use, like a line end
    mounted_side      TEXT,                                   -- 0.15.55: the nozzle of THIS object that sits on it (chosen, or proposed from the flow)
    drawn        INTEGER NOT NULL DEFAULT 1,                 -- 0.15.49 (point 37): 0 = in the lists, not in the P&ID by choice (not parked)
    part_id      INTEGER REFERENCES part(id),                -- 0.15.67 (point 60): the part of a catalog the object comes from (PFD model, field part)
    scope        TEXT,                                       -- 0.16.55 (issue #31): its own 'new' / 'existing'; NULL = the one of its equipment
    UNIQUE (unit_id, class_code, seq)
);
-- a machine has one motor, a motor one VSD (1:1 along the drive train; twin motors share a model, not the relation)
CREATE UNIQUE INDEX IF NOT EXISTS sub_equipment_drives ON sub_equipment (drives_id) WHERE drives_id IS NOT NULL AND status = 'active';
-- one object per role in an instance (among active items)
CREATE UNIQUE INDEX IF NOT EXISTS sub_equipment_role ON sub_equipment (equipment_id, role) WHERE role IS NOT NULL AND status = 'active';

-- Monotonic per unit+class tag counter. Never MAX(seq)+1: deleted items keep their number.
CREATE TABLE IF NOT EXISTS tag_sequence (
    unit_id    INTEGER NOT NULL REFERENCES unit(id),
    class_code TEXT NOT NULL,
    next_seq   INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (unit_id, class_code)
);

CREATE VIEW IF NOT EXISTS v_tag AS
    SELECT se.id AS sub_equipment_id,
           c.code || u.code || COALESCE(se.tag_letters, se.class_code) || printf('%03d', se.seq) AS tag15p,
           se.tag_client, se.status
    FROM sub_equipment se
    JOIN unit u ON u.id = se.unit_id
    JOIN cell c ON c.id = u.cell_id;

-- Component: untagged part of a sub_equipment — internals, spare parts, and
-- (from the P&ID level on) nozzles. Not a stream endpoint at PFD level.
CREATE TABLE IF NOT EXISTS component (
    id               INTEGER PRIMARY KEY,
    sub_equipment_id INTEGER NOT NULL REFERENCES sub_equipment(id) ON DELETE CASCADE,
    name             TEXT NOT NULL,
    kind             TEXT NOT NULL CHECK (kind IN ('nozzle', 'shaft', 'electrical', 'signal', 'internal', 'spare_part', 'other')),
    direction        TEXT CHECK (direction IN ('in', 'out', 'bidir')),
    description      TEXT,
    role             TEXT,                -- standard role of the component catalog ('inlet', 'shaft', ...) — 0.9.1
    rank             TEXT,                -- 0.13.0, nozzles: NULL / 'main' = end of a line | 'tap' = carries a mounted object | 'mount' = the connection
                                          -- of a mounted object | 'none' — derived from the role (component_catalog.json roles.<role>.rank) at the Load and at init
    UNIQUE (sub_equipment_id, name)
);

-- Design attributes (case-independent): one row per attribute; allowed keys per
-- class in equipment_catalog.json / attr_catalog.json, enforced by check().
-- status: proposed = default from the catalog / suggested, NOT validated; wip = edited by the
-- engineer, not final; confirmed = definitive — set BY HAND only, never by the software.
-- Ranged attributes (catalog "range": process quantities): value = design (sizing) value, plus
-- target (normal operating point), vmin / vmax (operating envelope) — same uom, source and status.
CREATE TABLE IF NOT EXISTS attr (
    owner_kind TEXT NOT NULL CHECK (owner_kind IN ('sub_equipment', 'equipment_model', 'component')),
    owner_id   INTEGER NOT NULL,
    key        TEXT NOT NULL,
    value      TEXT NOT NULL,            -- scalar value, or the DESIGN value of a ranged attribute
    uom        TEXT,
    source     TEXT NOT NULL DEFAULT 'design' CHECK (source IN ('design', 'vendor', 'calc', 'assumption', 'blueprint')),   -- blueprint (0.10): imported from a library typical, always 'proposed'
    status     TEXT NOT NULL DEFAULT 'wip' CHECK (status IN ('proposed', 'wip', 'confirmed')),
    target     TEXT,                     -- normal operating value (ranged attributes)
    vmin       TEXT,                     -- minimum operating value
    vmax       TEXT,                     -- maximum operating value
    safety_ref TEXT,                     -- point 71: a safety requirement on this value — its reference (HAZOP 2027-03, node 4, rec. 12)
    safety_by  TEXT,                     --   who marked it
    safety_on  TEXT,                     --   when
    safety_log TEXT,                     --   JSON: the changes of the value since the mark [{from, to, by, on, reason}]
    PRIMARY KEY (owner_kind, owner_id, key)
);

-- Battery-limit terminals (shared by both levels, no cross-check)
CREATE TABLE IF NOT EXISTS terminal (
    id         INTEGER PRIMARY KEY,
    code       TEXT NOT NULL UNIQUE,     -- e.g. 'BL-FEED'
    name       TEXT NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('process', 'utility', 'control', 'electrical')),   -- 0.11.3: control = PLC / DCS (channels), electrical = MCC / switchboard (feeders)
    direction  TEXT NOT NULL CHECK (direction IN ('in', 'out', 'bidir')),                       -- 0.11.3: bidir for a PLC / MCC
    utility    TEXT,                      -- 0.11.2: utility.code carried by a utility terminal (the header: STEAM, CW…)
    service    TEXT                       -- 0.11.2: piping service of its lines (LS, SC, CWS…), proposed when connecting
);

-- Signal and power connections (0.11.3 / 0.11.11): a component of kind signal / electrical of an item, connected to a
-- channel of a control terminal (PLC-01:AI03), a feeder of an electrical terminal (MCC-01:F12) or a component of another
-- item (VSD -> motor). The textual refs are what the control model file writes; the ids are resolved at the load.
CREATE TABLE IF NOT EXISTS connection (
    id                    INTEGER PRIMARY KEY,
    kind                  TEXT NOT NULL CHECK (kind IN ('signal', 'electrical')),
    from_ref              TEXT NOT NULL,
    to_ref                TEXT NOT NULL,
    from_sub_equipment_id INTEGER REFERENCES sub_equipment(id) ON DELETE CASCADE,
    from_component        TEXT,
    from_terminal_id      INTEGER REFERENCES terminal(id) ON DELETE CASCADE,
    from_channel          TEXT,
    to_sub_equipment_id   INTEGER REFERENCES sub_equipment(id) ON DELETE CASCADE,
    to_component          TEXT,
    to_terminal_id        INTEGER REFERENCES terminal(id) ON DELETE CASCADE,
    to_channel            TEXT,
    type                  TEXT,              -- 4-20 mA, PROFINET, 400 V 3ph…
    cable                 TEXT,              -- cable number
    note                  TEXT,
    from_typical          INTEGER NOT NULL DEFAULT 0,
    rule                  TEXT,              -- 0.15.78 (point 65): made by the rule of this port of a typical (TYPICAL.PORT), not written by hand
    UNIQUE (from_ref, to_ref)
);

-- Streams, two independent levels; numbers unique per level. Any number of streams
-- may enter or leave a block.
--   BFD: unit/terminal endpoints, process or utility
--   PFD: equipment/terminal endpoints, process only (utilities = consumptions)
--   0.15.3: an end may be open (all three NULL, 'open' in the model file): the equipment it reached was deleted, the stream
--   stays with its number and values and waits to be connected again (Check warns).
-- Level rules are enforced by check().
CREATE TABLE IF NOT EXISTS stream (
    id                    INTEGER PRIMARY KEY,
    level                 TEXT NOT NULL DEFAULT 'BFD' CHECK (level IN ('BFD', 'PFD')),
    number                TEXT NOT NULL,
    name                  TEXT NOT NULL,
    kind                  TEXT NOT NULL CHECK (kind IN ('process', 'utility')),
    fluid                 TEXT,
    from_unit_id          INTEGER REFERENCES unit(id),
    from_terminal_id      INTEGER REFERENCES terminal(id),
    from_equipment_id     INTEGER REFERENCES equipment(id),
    to_unit_id            INTEGER REFERENCES unit(id),
    to_terminal_id        INTEGER REFERENCES terminal(id),
    to_equipment_id       INTEGER REFERENCES equipment(id),
    optional              INTEGER NOT NULL DEFAULT 0,
    UNIQUE (level, number),
    CHECK ((from_unit_id IS NOT NULL) + (from_terminal_id IS NOT NULL) + (from_equipment_id IS NOT NULL) <= 1),   -- 0.15.3: none = open end
    CHECK ((to_unit_id IS NOT NULL) + (to_terminal_id IS NOT NULL) + (to_equipment_id IS NOT NULL) <= 1)
);

CREATE TABLE IF NOT EXISTS operating_case (
    id          INTEGER PRIMARY KEY,
    code        TEXT NOT NULL UNIQUE,    -- e.g. 'DES'
    name        TEXT NOT NULL,
    description TEXT,
    sort        INTEGER NOT NULL DEFAULT 0
);

-- Stream properties: base catalog (stream_properties.json, project = 0) plus the project's own
-- additions / uom overrides (balance_model.json 'properties', project = 1). One uom per property.
CREATE TABLE IF NOT EXISTS stream_property (
    code    TEXT PRIMARY KEY,            -- 'mass_flow'
    name    TEXT NOT NULL,
    uom     TEXT NOT NULL DEFAULT '',
    project INTEGER NOT NULL DEFAULT 0,  -- 1 = defined or overridden by the project
    sort    INTEGER NOT NULL DEFAULT 0
);

-- Recorded stream values per operating case — PFD streams only (the BFD is structure, the P&ID has
-- no balance). Written by `load` of the balance model, never computed.
CREATE TABLE IF NOT EXISTS stream_value (
    stream_id  INTEGER NOT NULL REFERENCES stream(id) ON DELETE CASCADE,
    case_id    INTEGER NOT NULL REFERENCES operating_case(id) ON DELETE CASCADE,
    property   TEXT NOT NULL,            -- stream_property.code (checked by check())
    value      TEXT NOT NULL,            -- numeric or text ('liquid', '35-80')
    uom        TEXT NOT NULL,            -- copied from stream_property at load
    source     TEXT NOT NULL DEFAULT 'BOD' CHECK (source IN ('BOD', 'calc', 'assumption')),
    PRIMARY KEY (stream_id, case_id, property)
);

-- Substances of the project (components of the streams): mass fractions per stream and case
CREATE TABLE IF NOT EXISTS substance (
    id    INTEGER PRIMARY KEY,
    code  TEXT NOT NULL UNIQUE,          -- 'WATER', 'PRODUCT'
    name  TEXT NOT NULL,
    sort  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS stream_composition (
    stream_id     INTEGER NOT NULL REFERENCES stream(id) ON DELETE CASCADE,
    case_id       INTEGER NOT NULL REFERENCES operating_case(id) ON DELETE CASCADE,
    substance_id  INTEGER NOT NULL REFERENCES substance(id) ON DELETE CASCADE,
    mass_fraction REAL NOT NULL,         -- 0..1, the fractions of a stream/case sum to 1 (check() warns)
    source        TEXT NOT NULL DEFAULT 'calc' CHECK (source IN ('BOD', 'calc', 'assumption')),
    PRIMARY KEY (stream_id, case_id, substance_id)
);

-- Utilities of the project (per project: steam pressure, CW temperatures... differ)
-- One fixed uom per utility so consumptions can be summed safely.
CREATE TABLE IF NOT EXISTS utility (
    id    INTEGER PRIMARY KEY,
    code  TEXT NOT NULL UNIQUE,          -- 'STEAM', 'CW', 'CHW', 'IA', 'N2', 'EL'
    name  TEXT NOT NULL,                 -- 'LP steam 3 barg sat.'
    uom   TEXT NOT NULL,                 -- 'kg/h', 'm3/h', 'Nm3/h', 'kW'
    basis TEXT,                          -- e.g. 'CW 28/33 °C', 'cos phi 0.85'
    sort  INTEGER NOT NULL DEFAULT 0
);

-- Utility consumption of each equipment (PFD block) per operating case — recorded in the balance
-- model. Negative value = production (e.g. heat recovery). Sum per case = total demand; max over
-- cases = sizing load.
CREATE TABLE IF NOT EXISTS utility_consumption (
    equipment_id     INTEGER NOT NULL REFERENCES equipment(id) ON DELETE CASCADE,
    case_id          INTEGER NOT NULL REFERENCES operating_case(id) ON DELETE CASCADE,
    utility_id       INTEGER NOT NULL REFERENCES utility(id) ON DELETE CASCADE,
    value            REAL NOT NULL,      -- in utility.uom
    source           TEXT NOT NULL DEFAULT 'calc' CHECK (source IN ('BOD', 'calc', 'assumption', 'vendor')),
    PRIMARY KEY (equipment_id, case_id, utility_id)
);

-- Plant states (operating states of the control system: OFF, HEATING, RUN, CIP...).
-- Different from operating_case (balance scenarios): a state is a mode of the automation.
-- The reserved state '*' (0.10, seeded at init, never pruned) means "every state": alarms and
-- thresholds defined on it hold whatever the current state (what interlocks usually refer to).
CREATE TABLE IF NOT EXISTS plant_state (
    id          INTEGER PRIMARY KEY,
    code        TEXT NOT NULL UNIQUE,    -- 'RUN'
    name        TEXT NOT NULL,
    description TEXT,
    sort        INTEGER NOT NULL DEFAULT 0
);

-- Which plant states each equipment goes through (setpoints/alarms are expected only in these)
CREATE TABLE IF NOT EXISTS equipment_state (
    equipment_id INTEGER NOT NULL REFERENCES equipment(id) ON DELETE CASCADE,
    state_id     INTEGER NOT NULL REFERENCES plant_state(id) ON DELETE CASCADE,
    status       TEXT,                    -- 0.15.139: 'proposed' = written by an AI, not yet confirmed by a person; NULL = a person's
    PRIMARY KEY (equipment_id, state_id)
);

-- Setpoint of an object (behaviour has_setpoint) in a state: ON/OFF for active devices,
-- value + mode for loops.
CREATE TABLE IF NOT EXISTS setpoint (
    sub_equipment_id INTEGER NOT NULL REFERENCES sub_equipment(id) ON DELETE CASCADE,
    state_id         INTEGER NOT NULL REFERENCES plant_state(id) ON DELETE CASCADE,
    value            REAL NOT NULL,
    uom              TEXT,                -- 'ONOFF' for active devices
    mode             TEXT NOT NULL DEFAULT 'auto' CHECK (mode IN ('auto', 'fix_output', 'na', 'cascade')),
    forced           INTEGER NOT NULL DEFAULT 0,
    starting_output  REAL,               -- initial controller output, %
    cascade_from     INTEGER REFERENCES sub_equipment(id),   -- master controller when mode = cascade
    note             TEXT,
    from_typical     INTEGER NOT NULL DEFAULT 0,   -- 1 = expanded from a typical role (edit the typical)
    status           TEXT,                -- 0.15.139: 'proposed' (an AI wrote it) until a person confirms; NULL = a person's
    starting_output_ref TEXT,             -- 0.16.52 (issue #19): written as a reference (ctrl_refs.py); starting_output is its number
    PRIMARY KEY (sub_equipment_id, state_id)
);

-- Alarm of a probe/calc in a state: one row per type; used = 0 keeps the row but the alarm is
-- disabled in that state (e.g. LL while emptying).
CREATE TABLE IF NOT EXISTS alarm (
    sub_equipment_id INTEGER NOT NULL REFERENCES sub_equipment(id) ON DELETE CASCADE,
    state_id         INTEGER NOT NULL REFERENCES plant_state(id) ON DELETE CASCADE,
    type             TEXT NOT NULL CHECK (type IN ('LL', 'L', 'H', 'HH')),
    value            REAL,
    uom              TEXT,
    delay_s          REAL,
    sys_reaction     TEXT,               -- what the automation does
    op_reaction      TEXT,               -- what the operator must do
    time_to_react    TEXT,
    consequences     TEXT,
    used             INTEGER NOT NULL DEFAULT 1,
    note             TEXT,
    from_typical     INTEGER NOT NULL DEFAULT 0,
    status           TEXT,                -- 0.15.139: as setpoint.status
    PRIMARY KEY (sub_equipment_id, state_id, type)
);

-- Threshold: a condition on a probe/calc in a state that triggers an action or a state change
-- (not an alarm level). The same value can be an alarm in RUN and a wanted event in EMPTYING.
CREATE TABLE IF NOT EXISTS threshold (
    sub_equipment_id INTEGER NOT NULL REFERENCES sub_equipment(id) ON DELETE CASCADE,
    state_id         INTEGER NOT NULL REFERENCES plant_state(id) ON DELETE CASCADE,
    code             TEXT NOT NULL,      -- 'EMPTY_DONE', 'TANK_FULL', 'READY'; a parameter: its alias
    kind             TEXT NOT NULL DEFAULT 'threshold' CHECK (kind IN ('threshold', 'parameter')),   -- 0.15.26: a parameter of a CALC
    condition        TEXT CHECK (condition IN ('<', '<=', '>', '>=', '=')),                        -- (a constant value, by state): no condition
    value            REAL NOT NULL,
    uom              TEXT,
    delay_s          REAL,
    action           TEXT,               -- what happens: 'stop transfer pump', 'open XV001'
    next_state_id    INTEGER REFERENCES plant_state(id),   -- when the action is a state change
    note             TEXT,
    from_typical     INTEGER NOT NULL DEFAULT 0,
    status           TEXT,                -- 0.15.139: as setpoint.status
    value_ref        TEXT,                -- 0.16.52 (issue #19): value written as a reference (ctrl_refs.py); value is its number
    delay_ref        TEXT,                --   the same for delay_s
    PRIMARY KEY (sub_equipment_id, state_id, code),
    CHECK (kind = 'parameter' OR condition IS NOT NULL)
);

-- 0.15.26: a calculated variable (CALC, a soft sensor) — its output (alias, unit), its formula (spreadsheet notation, checked by
-- calc_formula.py) and its inputs: signals (the tag that sends it) and parameters (constants; their values per state are rows of
-- kind 'parameter' of the table threshold of the CALC, code = alias). Written by the PFD load from the CALC object.
CREATE TABLE IF NOT EXISTS calc (
    sub_equipment_id INTEGER PRIMARY KEY REFERENCES sub_equipment(id) ON DELETE CASCADE,
    output_alias     TEXT,
    output_uom       TEXT,
    formula          TEXT,
    from_typical     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS calc_input (
    calc_id          INTEGER NOT NULL REFERENCES sub_equipment(id) ON DELETE CASCADE,
    sort             INTEGER NOT NULL DEFAULT 0,
    alias            TEXT NOT NULL,
    kind             TEXT NOT NULL CHECK (kind IN ('signal', 'parameter')),
    source_id        INTEGER REFERENCES sub_equipment(id),    -- a signal: the object that sends it (a transmitter, another CALC)
    source_component TEXT,                                    -- 0.15.61: a signal component of that object (feedback_signal of a VSD)
    uom              TEXT,
    source_port      TEXT,                                    -- 0.15.76 (point 65): read through this port of its typical (source resolved per instance)
    PRIMARY KEY (calc_id, alias)
);

-- Control loop: one controller (behaviour is_controller), one process variable (can_be_pv),
-- one or more outputs (can_be_output) each with its working range: split range = 2+ rows.
-- 0.10.5: written by the PFD load from the LOOP object (fields pv / outputs), no longer from the control model.
CREATE TABLE IF NOT EXISTS control_loop (
    id            INTEGER PRIMARY KEY,
    controller_id INTEGER NOT NULL UNIQUE REFERENCES sub_equipment(id) ON DELETE CASCADE,
    pv_id         INTEGER REFERENCES sub_equipment(id),     -- 0.15.77: NULL while nothing reaches the port pv_port
    description   TEXT,
    from_typical  INTEGER NOT NULL DEFAULT 0,
    pv_component  TEXT,                                     -- 0.15.77 (point 59.3): a signal component of pv_id (feedback_signal of a VSD)
    pv_port       TEXT                                      -- 0.15.77 (point 65): read through this port of its typical (pv resolved per instance)
);

CREATE TABLE IF NOT EXISTS loop_output (
    loop_id          INTEGER NOT NULL REFERENCES control_loop(id) ON DELETE CASCADE,
    sub_equipment_id INTEGER NOT NULL REFERENCES sub_equipment(id),
    range_low        REAL NOT NULL DEFAULT 0,     -- controller output %, start of this element's range
    range_high       REAL NOT NULL DEFAULT 100,
    action           TEXT NOT NULL DEFAULT 'direct' CHECK (action IN ('direct', 'reverse')),
    note             TEXT,
    PRIMARY KEY (loop_id, sub_equipment_id)
);

-- Diagrams. The .drawio file OWNS the layout (positions, sizes, waypoints, labels); the database
-- owns the objects. Generators update an existing drawing keeping its layout.
CREATE TABLE IF NOT EXISTS diagram (
    id        INTEGER PRIMARY KEY,
    code      TEXT NOT NULL UNIQUE,      -- e.g. '15P-DRY-BFD-001'
    type      TEXT NOT NULL CHECK (type IN ('BFD', 'PFD', 'PID')),
    title     TEXT NOT NULL,
    revision  TEXT NOT NULL DEFAULT '0',
    case_id   INTEGER REFERENCES operating_case(id)   -- unused since 0.9 (no stream table on the drawings)
);

-- Initial layout only, from the model file ('nodes' of a diagram), used for objects that are
-- not yet in the drawing. Never written back from the drawing.
CREATE TABLE IF NOT EXISTS diagram_node (
    diagram_id  INTEGER NOT NULL REFERENCES diagram(id) ON DELETE CASCADE,
    object_type TEXT NOT NULL CHECK (object_type IN ('unit', 'terminal', 'equipment', 'sub_equipment')),
    object_id   INTEGER NOT NULL,
    x REAL NOT NULL, y REAL NOT NULL,
    w REAL NOT NULL, h REAL NOT NULL,
    PRIMARY KEY (diagram_id, object_type, object_id)
);


-- ---------------------------------------------------------------- interlocks (0.10)
-- An interlock is a HEALTHY CONDITION on a target (behaviour can_be_interlocked): when the logic is true the
-- target may be in its active state (running / open); when it is false the target goes to its safe state.
-- Interlocks hold in EVERY plant state (no state scope: that would be plain automation).
--   permission  evaluated at the command: the command is refused while the condition is false
--   interlock   continuous: target to safe state, automatic return (reset auto)
--   trip        continuous: target to safe state, latched, manual reset
--   absolute    continuous, holds even with the PLC in manual (e.g. two chemicals that must never mix)
-- Several interlocks on the same target are ANDed. The logic is an AND of groups; a group is one term or an OR
-- of terms; a term may be negated (NEG). Terms are REFERENCES to things that exist (never hard-coded values):
-- an alarm (TAG.HH), a threshold (TAG.CODE), a switch (TAG, behaviour is_digital), the running state of an object
-- (TAG.on / TAG.off, behaviour has_onoff), a plant state (state:RUN), another interlock (IL-xxx).
CREATE TABLE IF NOT EXISTS interlock (
    id           INTEGER PRIMARY KEY,
    code         TEXT NOT NULL UNIQUE,   -- 'IL-PU01-RUN' (an instance of a typical gets '-n' appended)
    target_id    INTEGER NOT NULL REFERENCES sub_equipment(id) ON DELETE CASCADE,
    kind         TEXT NOT NULL CHECK (kind IN ('permission', 'interlock', 'trip', 'absolute')),
    safe_state   TEXT NOT NULL DEFAULT 'off' CHECK (safe_state IN ('off', 'on')),   -- on = fail-open valve
    delay_s      REAL,
    reset        TEXT NOT NULL DEFAULT 'auto' CHECK (reset IN ('auto', 'manual')),
    description  TEXT,
    note         TEXT,
    from_typical INTEGER NOT NULL DEFAULT 0,
    sort         INTEGER NOT NULL DEFAULT 0,
    status       TEXT                    -- 0.15.142: 'proposed' = written by an AI, not yet confirmed by a person; NULL = a person's
);

CREATE TABLE IF NOT EXISTS interlock_term (
    interlock_id     INTEGER NOT NULL REFERENCES interlock(id) ON DELETE CASCADE,
    group_no         INTEGER NOT NULL,   -- groups are ANDed
    term_no          INTEGER NOT NULL,   -- terms of a group are ORed
    neg              INTEGER NOT NULL DEFAULT 0,
    ref_kind         TEXT NOT NULL CHECK (ref_kind IN ('alarm', 'threshold', 'switch', 'onoff', 'state', 'interlock')),
    sub_equipment_id INTEGER REFERENCES sub_equipment(id) ON DELETE CASCADE,   -- alarm, threshold, switch, onoff
    ref_code         TEXT,               -- alarm type (LL/L/H/HH), threshold code, 'on' | 'off'
    state_id         INTEGER REFERENCES plant_state(id) ON DELETE CASCADE,     -- state
    ref_interlock_id INTEGER REFERENCES interlock(id) ON DELETE CASCADE,       -- interlock
    PRIMARY KEY (interlock_id, group_no, term_no)
);

-- ---------------------------------------------------------------- team (0.10, level TEAM: 00_management/team_model.json)
-- Users of the project and the RASCI matrix on the PDP deliverables. Groundwork only: no login, no permissions.
CREATE TABLE IF NOT EXISTS project_user (
    code         TEXT PRIMARY KEY,       -- 'fm'
    name         TEXT NOT NULL,
    initials     TEXT,
    email        TEXT,
    organisation TEXT,
    active       INTEGER NOT NULL DEFAULT 1,
    sort         INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS rasci (
    deliverable  TEXT NOT NULL,          -- PDP deliverable id (pdp_template.json), checked by check()
    user_code    TEXT NOT NULL REFERENCES project_user(code) ON DELETE CASCADE,
    role         TEXT NOT NULL CHECK (role IN ('R', 'A', 'S', 'C', 'I')),
    PRIMARY KEY (deliverable, user_code, role)        -- the same person may be R and A (one-man teams)
);


-- 0.10.8: record of tag changes made by the migrations (old switch classes LSH, LSL, ZSO... -> LS, ZS...): the engineer's manuals,
-- I/O lists and drawings still carry the old tags. Rebuilt only by the migration; `openpnid renames` lists / applies it.
CREATE TABLE IF NOT EXISTS tag_rename (
    id               INTEGER PRIMARY KEY,
    sub_equipment_id INTEGER NOT NULL REFERENCES sub_equipment(id),
    old_tag          TEXT NOT NULL,
    new_tag          TEXT NOT NULL,
    why              TEXT NOT NULL,           -- letters | letters+number (the number was taken)
    status           TEXT NOT NULL,           -- active | deleted (retired tag) at the time of the migration
    migrated_at      TEXT NOT NULL DEFAULT (date('now'))
);


-- ---------------------------------------------------------------- piping (0.11, level PIPING)
-- Pipe classes: the project's copy of the library classes (piping_model.json 'pipe_classes'); the code is short and
-- has no meaning of its own, everything else is an attribute. dn rows give the tube of every nominal size (the inside
-- diameter is computed: od - 2 wall, never stored). limits = JSON [[T °C, P max bar(g)], ...]; services = JSON list of
-- the line services the class may carry.
CREATE TABLE IF NOT EXISTS pipe_class (
    code                 TEXT PRIMARY KEY,   -- 'A1'
    description          TEXT NOT NULL,
    material             TEXT,
    tube_standard        TEXT,
    joining              TEXT,
    connection           TEXT,
    gasket               TEXT,
    surface_finish_ra_um REAL,
    rating               TEXT,               -- 'PN16'
    limits               TEXT,               -- JSON [[T, P], ...]
    services             TEXT,               -- JSON ['PROD', 'CWS', ...]
    hygienic             INTEGER NOT NULL DEFAULT 0,
    note                 TEXT,
    origin               TEXT,               -- library file the class was imported from
    sort                 INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS pipe_class_dn (
    pipe_class TEXT NOT NULL REFERENCES pipe_class(code) ON DELETE CASCADE,
    dn         INTEGER NOT NULL,
    od_mm      REAL NOT NULL,
    wall_mm    REAL NOT NULL,
    PRIMARY KEY (pipe_class, dn)
);

-- Line services: the base catalog (line_styles.json 'services', project = 0: code, title, style group) plus the
-- project's own codes (piping_model.json 'services', project = 1, e.g. FEED / PROD for the process fluids).
CREATE TABLE IF NOT EXISTS line_service (
    code    TEXT PRIMARY KEY,                -- 'PROD', 'LS', 'CWS'
    title   TEXT NOT NULL,
    grp     TEXT NOT NULL,                   -- style group of line_styles.json: colour and width
    project INTEGER NOT NULL DEFAULT 0,
    sort    INTEGER NOT NULL DEFAULT 0
);

-- A line goes from a nozzle to a nozzle (KiCad: pin to pin), of any tagged object: equipment, valves and the
-- fittings TEE / RED (functional objects with a normal tag) — or from / to a battery-limit terminal, or a port of a
-- typical. The NUMBER is pure: assigned by the database at the first load (meta line_next, monotonic, never reused),
-- written back into the file, the only key of the line; everything else is an attribute. A speaking name (DN, service,
-- number, class...) is text composed on demand (piping.line_name), never stored. Soft delete keeps the number retired.
-- Typical lines: one row per instance (from_typical = 1, typical_code), expanded at load like the objects.
CREATE TABLE IF NOT EXISTS line (
    id                    INTEGER PRIMARY KEY,
    number                INTEGER NOT NULL UNIQUE,
    line_client           TEXT,              -- the client's own line number, free text
    status                TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'deleted')),
    service               TEXT,              -- line_service.code
    fluid                 TEXT,
    pipe_class            TEXT,              -- pipe_class.code (checked, not a FK: the class may come later)
    dn                    INTEGER,
    rank                  TEXT NOT NULL DEFAULT 'main' CHECK (rank IN ('main', 'secondary')),
    from_ref              TEXT NOT NULL,     -- as resolved: 'TAG:NOZZLE' | 'BL-CODE' | 'EQID:PORT'
    from_sub_equipment_id INTEGER REFERENCES sub_equipment(id),
    from_nozzle           TEXT,              -- component name (N1) — resolved by name at every use
    from_terminal_id      INTEGER REFERENCES terminal(id),
    from_equipment_id     INTEGER REFERENCES equipment(id),   -- port of an instance
    from_port             TEXT,
    to_ref                TEXT NOT NULL,
    to_sub_equipment_id   INTEGER REFERENCES sub_equipment(id),
    to_nozzle             TEXT,
    to_terminal_id        INTEGER REFERENCES terminal(id),
    to_equipment_id       INTEGER REFERENCES equipment(id),
    to_port               TEXT,
    stream_id             INTEGER REFERENCES stream(id) ON DELETE SET NULL,   -- PFD stream the values are suggested from
    fraction              REAL NOT NULL DEFAULT 1,                            -- share of the stream's flow carried by this line
    utility               TEXT,              -- utility.code: values suggested from the consumption of the end equipment
    insulation            TEXT,              -- 'H' heat conservation | 'C' cold | 'P' personnel protection | free text
    insulation_thickness  REAL,              -- mm
    tracing               TEXT,              -- 'electric', 'steam', ...
    design_pressure       REAL,              -- bar(g)
    design_temperature    REAL,              -- °C
    test                  TEXT,              -- 'hydro 9 bar(g)'
    master_case_id        INTEGER REFERENCES operating_case(id) ON DELETE SET NULL,   -- when it differs from the project's
    network               INTEGER,           -- smallest line number of the lines connected through fittings / in-line objects
    typical_code          TEXT REFERENCES typical(code) ON DELETE SET NULL,
    from_typical          INTEGER NOT NULL DEFAULT 0,
    note                  TEXT,
    sort                  INTEGER NOT NULL DEFAULT 0,
    tap_next              INTEGER NOT NULL DEFAULT 1,     -- 0.13.0: number of the next tap of this line (T1, T2…): a tap name is never given twice
    typical_local         TEXT,                           -- 0.15.29: a line of a typical: its number in the typical (L7), the same on every instance
    scope                 TEXT,                           -- 0.16.55 (issue #31): 'existing' / 'new' of a line of the plant; NULL = new (a line of an instance: its instance)
    proposed              TEXT                            -- 0.17.1: the fields an AI wrote and no person confirmed yet (service,dn,…); NULL = none
);
CREATE INDEX IF NOT EXISTS line_from ON line (from_sub_equipment_id, from_nozzle);
CREATE INDEX IF NOT EXISTS line_to ON line (to_sub_equipment_id, to_nozzle);

-- Process values of a line per operating case: the balance SUGGESTS (status suggested, the load rewrites them every time),
-- the engineer DECIDES (manual / confirmed: kept, compared with the suggestion by check: warning above 5 %).
CREATE TABLE IF NOT EXISTS line_value (
    line_id   INTEGER NOT NULL REFERENCES line(id) ON DELETE CASCADE,
    case_id   INTEGER NOT NULL REFERENCES operating_case(id) ON DELETE CASCADE,
    property  TEXT NOT NULL,                 -- stream_property.code
    value     TEXT NOT NULL,
    uom       TEXT NOT NULL,
    status    TEXT NOT NULL DEFAULT 'suggested' CHECK (status IN ('suggested', 'manual', 'confirmed', 'proposed')),   -- 0.16.1: proposed = an AI wrote it
    source    TEXT,                          -- 'stream 104 x 0.5', 'consumption #2 STEAM', 'sum of 0012, 0013', or free text
    suggested TEXT,                          -- what the balance suggests, for the comparison (manual / confirmed rows)
    PRIMARY KEY (line_id, case_id, property)
);

-- In-line objects of a line (valves, in-line instruments: catalog inline_classes), in order from 'from' to 'to'.
CREATE TABLE IF NOT EXISTS line_inline (
    line_id          INTEGER NOT NULL REFERENCES line(id) ON DELETE CASCADE,
    sub_equipment_id INTEGER NOT NULL REFERENCES sub_equipment(id) ON DELETE CASCADE,
    sort             INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (line_id, sub_equipment_id)
);

-- 0.13.0: taps of a line — the minor nozzles of a pipe (an instrument in the line, a drain or a vent valve, a sample point).
-- A tap carries ONE mounted object (or a CAP) and no line: two lines join at a TEE. It has no data of its own: size and
-- connection are those of the object it carries (v_tap). The name (T1, T2…) is given by the Load and written into the piping
-- model; the place along the line = after an in-line object (NULL = right after 'from'), then the order of the file (sort).
CREATE TABLE IF NOT EXISTS line_tap (
    id                     INTEGER PRIMARY KEY,
    line_id                INTEGER NOT NULL REFERENCES line(id) ON DELETE CASCADE,
    name                   TEXT NOT NULL,                 -- T1, T2… unique in the line, never reused (line.tap_next)
    role                   TEXT,                          -- what it is for: instrument | drain | vent | sample | spare | free text
    sort                   INTEGER NOT NULL DEFAULT 0,
    after_sub_equipment_id INTEGER REFERENCES sub_equipment(id) ON DELETE SET NULL,   -- the in-line object it follows
    sub_equipment_id       INTEGER REFERENCES sub_equipment(id) ON DELETE SET NULL,   -- the mounted object (NULL = open tap)
    note                   TEXT,
    UNIQUE (line_id, name)
);
CREATE INDEX IF NOT EXISTS line_tap_item ON line_tap (sub_equipment_id);

-- 0.14.2: the sheets of the P&ID (piping model 'sheets' / 'typical_sheets', completed and stored by the Load of the piping
-- model): one page of the drawing per sheet. A block is an equipment, or a part of an instance; the id of a sheet never changes.
CREATE TABLE IF NOT EXISTS pid_sheet (
    id         TEXT PRIMARY KEY,                -- 'pid-30010' (the page of a unit before 0.14.2), 'inst-5', 'pid-S004'
    sort       INTEGER NOT NULL DEFAULT 0,      -- order of the pages
    drawing_no TEXT NOT NULL,
    format     TEXT NOT NULL DEFAULT 'A3' CHECK (format IN ('A4', 'A3', 'A2', 'A1', 'A0')),
    title      TEXT                             -- NULL: made from what is on the sheet
);
CREATE TABLE IF NOT EXISTS pid_sheet_block (
    sheet_id     TEXT NOT NULL REFERENCES pid_sheet(id) ON DELETE CASCADE,
    sort         INTEGER NOT NULL DEFAULT 0,
    equipment_id INTEGER NOT NULL REFERENCES equipment(id),
    part         INTEGER NOT NULL DEFAULT 1,    -- part of the typical (instances); 1 for a plain equipment
    PRIMARY KEY (equipment_id, part)
);
CREATE TABLE IF NOT EXISTS typical_sheet (
    typical_code TEXT NOT NULL,
    part         INTEGER NOT NULL,              -- 1, 2… : one TYP sheet per part
    format       TEXT NOT NULL DEFAULT 'A3',
    drawing_no   TEXT NOT NULL,
    PRIMARY KEY (typical_code, part)
);
CREATE TABLE IF NOT EXISTS typical_sheet_role (
    typical_code TEXT NOT NULL,
    role         TEXT NOT NULL,                 -- a role not listed here is in part 1
    part         INTEGER NOT NULL,
    PRIMARY KEY (typical_code, role)
);

-- 0.15.25: the table of the units of measure (point 13): written from project.json › units, or from uom_catalog.csv, at every
-- opening (units.py). The other tables keep the unit as its symbol (text): the Check reports a symbol that is not here.
CREATE TABLE IF NOT EXISTS uom (
    id          INTEGER PRIMARY KEY,
    symbol      TEXT NOT NULL UNIQUE,     -- 'bar(g)', '°C', 'kg/h', '-' (no unit)
    quantity    TEXT NOT NULL,            -- what it measures: 'pressure (gauge)', 'temperature'… — units of different quantities are not compared
    description TEXT NOT NULL DEFAULT ''
);

INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.16.1');
