-- Migration 0.10.2 -> 0.10.5: control loops become one class LOOP with a single loop counter per unit; the tag
-- letters (LIC, TIC, MOIC...) come from the PV sensor or are written by hand (sub_equipment.tag_letters, used by
-- v_tag). The rows of the old classes TIC / PIC / LIC / FIC / AIC / WIC / SIC are converted by init() in Python
-- (_migrate_loops: tag numbers kept, renumbered only on a clash inside the unit).
BEGIN;
DROP VIEW IF EXISTS v_tag;
ALTER TABLE sub_equipment ADD COLUMN tag_letters TEXT;
UPDATE behaviour SET can_be_output = 1 WHERE code = 'loop';           -- cascade: a loop may be the output of another
UPDATE behaviour SET in_pid = 1 WHERE code = 'calc';                  -- the P&ID draws it (PLC function) and its line to the loop
INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.10.5');
COMMIT;
