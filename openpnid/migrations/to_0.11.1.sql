-- Migration 0.11 -> 0.11.1: 'same as' (0.11.5) — a tagged item identical to another one (its master): the copy keeps its own tag,
-- name, service and position, and takes class data, attributes and components from the master at every PFD Load.
-- same_as_ctrl = 1: the copy also follows the setpoints / alarms / thresholds of the master (control Load).
BEGIN;
ALTER TABLE sub_equipment ADD COLUMN same_as_id INTEGER REFERENCES sub_equipment(id);
ALTER TABLE sub_equipment ADD COLUMN same_as_ctrl INTEGER NOT NULL DEFAULT 0;
INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.11.1');
COMMIT;
