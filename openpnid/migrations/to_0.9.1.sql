-- Migration 0.9 -> 0.9.1: ranged attributes (design / target / min / max) and component roles
ALTER TABLE attr ADD COLUMN target TEXT;
ALTER TABLE attr ADD COLUMN vmin TEXT;
ALTER TABLE attr ADD COLUMN vmax TEXT;
ALTER TABLE component ADD COLUMN role TEXT;
INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.9.1');
