-- Migration 0.11.3 -> 0.13.0: nozzle ranks, mounted objects, line taps.
-- Only additions, no existing data changes: the new columns (sub_equipment.mounted_on_id / mounted_on_nozzle, component.rank,
-- line.tap_next) are added by ProjectDB._ensure_columns right after schema.sql — the table line may not exist yet at this
-- point of an upgrade from before 0.11 — and the table line_tap is created by schema.sql. Here only the version.
BEGIN;
INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.13.0');
COMMIT;
