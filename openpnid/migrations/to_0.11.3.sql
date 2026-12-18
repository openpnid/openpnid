-- Migration 0.11.2 -> 0.11.3 (0.11.11): terminals of kind 'control' (a PLC / DCS: its channels) and 'electrical' (an MCC /
-- switchboard: its feeders) — the systems the signals and the power connect to, as battery limits are for the fluids.
-- The CHECK of terminal.kind changes, so the table is rebuilt; the connection table is created by schema.sql.
PRAGMA foreign_keys = OFF;
PRAGMA legacy_alter_table = ON;
BEGIN;
CREATE TABLE terminal_new (
    id         INTEGER PRIMARY KEY,
    code       TEXT NOT NULL UNIQUE,
    name       TEXT NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('process', 'utility', 'control', 'electrical')),
    direction  TEXT NOT NULL CHECK (direction IN ('in', 'out', 'bidir')),
    utility    TEXT,
    service    TEXT
);
INSERT INTO terminal_new (id, code, name, kind, direction, utility, service) SELECT id, code, name, kind, direction, utility, service FROM terminal;
DROP TABLE terminal;
ALTER TABLE terminal_new RENAME TO terminal;
INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.11.3');
COMMIT;
PRAGMA legacy_alter_table = OFF;
