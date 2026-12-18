-- Migration 0.8.1-ctrl -> 0.9
-- Balance recorded, not computed (level BAL): stream_property, substance, stream_composition (created by schema.sql).
-- Typicals and instances: typical, typical_port (schema.sql); equipment.typical_code / n, sub_equipment.role,
-- from_typical on the control tables.
ALTER TABLE equipment ADD COLUMN typical_code TEXT REFERENCES typical(code);
ALTER TABLE equipment ADD COLUMN n INTEGER;
ALTER TABLE sub_equipment ADD COLUMN role TEXT;
ALTER TABLE setpoint ADD COLUMN from_typical INTEGER NOT NULL DEFAULT 0;
ALTER TABLE alarm ADD COLUMN from_typical INTEGER NOT NULL DEFAULT 0;
ALTER TABLE threshold ADD COLUMN from_typical INTEGER NOT NULL DEFAULT 0;
ALTER TABLE control_loop ADD COLUMN from_typical INTEGER NOT NULL DEFAULT 0;
-- stream values only on PFD streams from 0.9: BFD values are removed by the first `load` of the balance
-- model with --prune (the migration patch saves them for reference first)
UPDATE diagram SET case_id = NULL;                 -- no stream table on the drawings since 0.9
DROP VIEW IF EXISTS v_tree;
DROP VIEW IF EXISTS v_sub_equipment;
INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.9');
