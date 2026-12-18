-- Migration 0.8-ctrl -> 0.8.1-ctrl: attribute validation status
ALTER TABLE attr ADD COLUMN status TEXT NOT NULL DEFAULT 'wip' CHECK (status IN ('proposed', 'wip', 'confirmed'));
INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.8.1-ctrl');
