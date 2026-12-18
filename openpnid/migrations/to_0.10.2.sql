-- Migration 0.10 -> 0.10.2: drive train relation (sub_equipment.drives_id). The text attribute 'drives' of the
-- motors (0.9 catalog) is converted into the relation by init() in Python (it needs the tags); MO / VSD rows get
-- the behaviour 'drive' (the command belongs to the driven machine).
BEGIN;
ALTER TABLE sub_equipment ADD COLUMN drives_id INTEGER REFERENCES sub_equipment(id);
UPDATE sub_equipment SET behaviour = 'drive' WHERE class_code IN ('MO', 'VSD') AND behaviour IN ('passive', 'active');
INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.10.2');
COMMIT;
