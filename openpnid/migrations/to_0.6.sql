-- Migration 0.5 / 0.5.1 -> 0.6-pfd
-- The .drawio file owns the layout: edge routing is no longer stored in the database and
-- the PFD layout saved by 0.5/0.5.1 is dropped (it is in the drawing). BFD diagram_node rows
-- stay: they are the initial layout from bfd_model.json.
DROP TABLE IF EXISTS diagram_edge;
DELETE FROM diagram_node WHERE diagram_id IN (SELECT id FROM diagram WHERE type = 'PFD');

-- equipment names unique among active equipment only (partial index created by schema.sql)
-- (when coming straight from 0.4 the table was dropped by to_0.5: create it empty first)
CREATE TABLE IF NOT EXISTS equipment (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    unit_id     INTEGER NOT NULL,
    name        TEXT NOT NULL,
    description TEXT,
    optional    INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'active'
);
CREATE TABLE equipment_new (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    unit_id     INTEGER NOT NULL REFERENCES unit(id),
    name        TEXT NOT NULL,
    description TEXT,
    optional    INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'deleted'))
);
INSERT INTO equipment_new (id, unit_id, name, description, optional, status)
    SELECT id, unit_id, name, description, optional, status FROM equipment;
DROP TABLE equipment;
ALTER TABLE equipment_new RENAME TO equipment;

INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.6-pfd');
