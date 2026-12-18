-- Migration 0.6-pfd -> 0.7-ctrl: plant states and sensor settings (tables created by schema.sql);
-- views in views.sql are re-created at every init.
INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.7-ctrl');
