-- Migration 0.11.1 -> 0.11.2 (0.11.10): a battery-limit terminal of kind 'utility' says which utility it carries (utility.code,
-- defined in the PFD model: STEAM, CW…) and the piping service of the lines that start from it (LS, SC, CWS…): the header of
-- a utility is a terminal, and the check follows the lines back to it.
BEGIN;
ALTER TABLE terminal ADD COLUMN utility TEXT;
ALTER TABLE terminal ADD COLUMN service TEXT;
INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.11.2');
COMMIT;
