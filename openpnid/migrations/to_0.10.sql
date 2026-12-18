-- Migration 0.9.1 -> 0.10: interlocks, team/RASCI, blueprint provenance, behaviour flags, reserved state '*'.
-- New tables (interlock, interlock_term, project_user, rasci) are created by schema.sql right after.
-- All or nothing: a failure leaves the database at 0.9.1.
BEGIN;
ALTER TABLE behaviour ADD COLUMN can_be_interlocked INTEGER NOT NULL DEFAULT 0;
ALTER TABLE behaviour ADD COLUMN has_onoff INTEGER NOT NULL DEFAULT 0;
ALTER TABLE behaviour ADD COLUMN is_digital INTEGER NOT NULL DEFAULT 0;
UPDATE behaviour SET can_be_interlocked = 1, has_onoff = 1 WHERE code = 'active';
UPDATE behaviour SET can_be_interlocked = 1 WHERE code = 'loop';
ALTER TABLE typical ADD COLUMN origin_blueprint TEXT;
ALTER TABLE typical ADD COLUMN origin_version TEXT;
ALTER TABLE typical ADD COLUMN origin_hash TEXT;
ALTER TABLE typical ADD COLUMN imported_at TEXT;
-- attr.source accepts 'blueprint': the CHECK constraint needs a table rebuild
CREATE TABLE attr_new (
    owner_kind TEXT NOT NULL CHECK (owner_kind IN ('sub_equipment', 'equipment_model', 'component')),
    owner_id   INTEGER NOT NULL,
    key        TEXT NOT NULL,
    value      TEXT NOT NULL,
    uom        TEXT,
    source     TEXT NOT NULL DEFAULT 'design' CHECK (source IN ('design', 'vendor', 'calc', 'assumption', 'blueprint')),
    status     TEXT NOT NULL DEFAULT 'wip' CHECK (status IN ('proposed', 'wip', 'confirmed')),
    target     TEXT,
    vmin       TEXT,
    vmax       TEXT,
    PRIMARY KEY (owner_kind, owner_id, key)
);
INSERT INTO attr_new SELECT owner_kind, owner_id, key, value, uom, source, status, target, vmin, vmax FROM attr;
DROP TABLE attr;
ALTER TABLE attr_new RENAME TO attr;
DROP VIEW IF EXISTS v_behaviour;
DROP VIEW IF EXISTS v_attr;
INSERT OR IGNORE INTO plant_state (code, name, description, sort) VALUES ('*', 'Any state', 'Reserved: holds in every plant state', -1);
INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.10');
COMMIT;
