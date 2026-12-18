-- Migration 0.7-ctrl -> 0.8-ctrl
-- behaviour table + sub_equipment.behaviour; control tables (equipment_state, setpoint, alarm,
-- threshold, control_loop, loop_output) created by schema.sql; sensor_setting dropped
-- (its example content moves to ctrl_model.json: alarms on sensors, setpoints on loops).
ALTER TABLE sub_equipment ADD COLUMN behaviour TEXT;
DROP VIEW IF EXISTS v_sensor_setting;
DROP VIEW IF EXISTS v_alarm_matrix;
DROP TABLE IF EXISTS sensor_setting;
INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', '0.8-ctrl');
