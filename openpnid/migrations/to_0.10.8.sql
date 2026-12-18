-- Migration 0.10.5 -> 0.10.8: one class per switch variable (LS, PS, TS, FS, PDS, ZS) with the attribute switch_function.
-- The rows of the old classes (LSH, LSLL, PSH, ZSO...) are converted by init() in Python (_migrate_switches: letters change,
-- the number is kept unless taken in the unit; every change is recorded in tag_rename). Here: the new table and the behaviour
-- 'switch', which now carries alarms / thresholds / state: the trip value of a switch is an alarm or a threshold of the control model.
BEGIN;
CREATE TABLE IF NOT EXISTS tag_rename (
    id               INTEGER PRIMARY KEY,
    sub_equipment_id INTEGER NOT NULL REFERENCES sub_equipment(id),
    old_tag          TEXT NOT NULL,
    new_tag          TEXT NOT NULL,
    why              TEXT NOT NULL,
    status           TEXT NOT NULL,
    migrated_at      TEXT NOT NULL DEFAULT (date('now'))
);
UPDATE behaviour SET has_alarm = 1, has_threshold = 1, has_uom = 1, has_state = 1 WHERE code = 'switch' AND has_alarm = 0 AND has_threshold = 0;
INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.10.8');
COMMIT;
