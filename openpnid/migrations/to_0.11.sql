-- Migration 0.10.8 -> 0.11: piping (pipe classes, line services, lines, line values, in-line objects).
-- The tables are created by schema.sql (CREATE TABLE IF NOT EXISTS); here only the version and the line counter.
BEGIN;
INSERT OR IGNORE INTO meta (key, value) VALUES ('line_next', '1');
INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.11');
COMMIT;
