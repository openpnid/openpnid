-- Migration 0.2-bfd / 0.3-pfd -> 0.4-pfd
-- Rebuilds stream (level column, sub_equipment endpoints, no component endpoints,
-- kind process|utility only) and diagram_node. Uses only the columns common to
-- 0.2 and 0.3, so the same script serves both. Existing streams become level BFD;
-- 0.3 test streams on components (mechanical/electrical) are dropped.
-- Run with PRAGMA foreign_keys = OFF; new tables are created afterwards by schema.sql.

CREATE TABLE stream_new (
    id                    INTEGER PRIMARY KEY,
    level                 TEXT NOT NULL DEFAULT 'BFD' CHECK (level IN ('BFD', 'PFD')),
    number                TEXT NOT NULL,
    name                  TEXT NOT NULL,
    kind                  TEXT NOT NULL CHECK (kind IN ('process', 'utility')),
    fluid                 TEXT,
    from_unit_id          INTEGER REFERENCES unit(id),
    from_terminal_id      INTEGER REFERENCES terminal(id),
    from_sub_equipment_id INTEGER REFERENCES sub_equipment(id),
    to_unit_id            INTEGER REFERENCES unit(id),
    to_terminal_id        INTEGER REFERENCES terminal(id),
    to_sub_equipment_id   INTEGER REFERENCES sub_equipment(id),
    optional              INTEGER NOT NULL DEFAULT 0,
    UNIQUE (level, number),
    CHECK ((from_unit_id IS NOT NULL) + (from_terminal_id IS NOT NULL) + (from_sub_equipment_id IS NOT NULL) = 1),
    CHECK ((to_unit_id IS NOT NULL) + (to_terminal_id IS NOT NULL) + (to_sub_equipment_id IS NOT NULL) = 1)
);
INSERT INTO stream_new (id, level, number, name, kind, fluid, from_unit_id, from_terminal_id,
                        to_unit_id, to_terminal_id, optional)
    SELECT id, 'BFD', number, name, kind, fluid, from_unit_id, from_terminal_id,
           to_unit_id, to_terminal_id, optional FROM stream
    WHERE kind IN ('process', 'utility')
      AND (from_unit_id IS NOT NULL OR from_terminal_id IS NOT NULL)
      AND (to_unit_id IS NOT NULL OR to_terminal_id IS NOT NULL);
DELETE FROM stream_value WHERE stream_id NOT IN (SELECT id FROM stream_new);
DELETE FROM diagram_edge WHERE stream_id NOT IN (SELECT id FROM stream_new);
DROP TABLE stream;
ALTER TABLE stream_new RENAME TO stream;

CREATE TABLE diagram_node_new (
    diagram_id  INTEGER NOT NULL REFERENCES diagram(id) ON DELETE CASCADE,
    object_type TEXT NOT NULL CHECK (object_type IN ('unit', 'terminal', 'sub_equipment')),
    object_id   INTEGER NOT NULL,
    x REAL NOT NULL, y REAL NOT NULL,
    w REAL NOT NULL, h REAL NOT NULL,
    PRIMARY KEY (diagram_id, object_type, object_id)
);
INSERT INTO diagram_node_new SELECT * FROM diagram_node;
DROP TABLE diagram_node;
ALTER TABLE diagram_node_new RENAME TO diagram_node;

INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.4-pfd');
