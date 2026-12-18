-- Migration 0.4-pfd -> 0.5-pfd
-- PFD blocks become equipment (not tagged sub_equipment): PFD streams and utility
-- consumptions now point to equipment.id, and equipment ids are never reused (AUTOINCREMENT).
-- The 0.4 PFD content was a placeholder test model only: ALL PFD data is cleared
-- (PFD streams, utilities, consumptions, equipment, tagged items, tag counters, attributes,
-- components, models). BFD data is kept untouched. Reload the PFD model afterwards.
-- Run with PRAGMA foreign_keys = OFF; tables are recreated afterwards by schema.sql.

DELETE FROM stream WHERE level = 'PFD';

CREATE TABLE stream_new (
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
    CHECK ((from_unit_id IS NOT NULL) + (from_terminal_id IS NOT NULL) + (from_equipment_id IS NOT NULL) = 1),
    CHECK ((to_unit_id IS NOT NULL) + (to_terminal_id IS NOT NULL) + (to_equipment_id IS NOT NULL) = 1)
);
INSERT INTO stream_new (id, level, number, name, kind, fluid, from_unit_id, from_terminal_id,
                        to_unit_id, to_terminal_id, optional)
    SELECT id, level, number, name, kind, fluid, from_unit_id, from_terminal_id,
           to_unit_id, to_terminal_id, optional FROM stream;
DELETE FROM stream_value WHERE stream_id NOT IN (SELECT id FROM stream_new);
DELETE FROM diagram_edge WHERE stream_id NOT IN (SELECT id FROM stream_new);
DROP TABLE stream;
ALTER TABLE stream_new RENAME TO stream;

DROP VIEW  IF EXISTS v_tag;
DROP TABLE IF EXISTS utility_consumption;
DROP TABLE IF EXISTS utility;
DROP TABLE IF EXISTS attr;
DROP TABLE IF EXISTS component;
DROP TABLE IF EXISTS tag_sequence;
DROP TABLE IF EXISTS sub_equipment;
DROP TABLE IF EXISTS equipment_model;
DROP TABLE IF EXISTS equipment;
DELETE FROM diagram_node WHERE object_type NOT IN ('unit', 'terminal');

CREATE TABLE diagram_node_new (
    diagram_id  INTEGER NOT NULL REFERENCES diagram(id) ON DELETE CASCADE,
    object_type TEXT NOT NULL CHECK (object_type IN ('unit', 'terminal', 'equipment', 'sub_equipment')),
    object_id   INTEGER NOT NULL,
    x REAL NOT NULL, y REAL NOT NULL,
    w REAL NOT NULL, h REAL NOT NULL,
    PRIMARY KEY (diagram_id, object_type, object_id)
);
INSERT INTO diagram_node_new SELECT * FROM diagram_node;
DROP TABLE diagram_node;
ALTER TABLE diagram_node_new RENAME TO diagram_node;

INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.5-pfd');
