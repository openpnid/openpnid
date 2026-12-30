-- 15P document chain — readable views (JOINs already done). Re-created at every `init`.
-- Read-only: generators and exports read them; nothing writes through them.

DROP VIEW IF EXISTS v_unit;
CREATE VIEW v_unit AS
    SELECT u.id AS unit_id, c.code AS cell, c.name AS cell_name, u.code AS unit, c.code || u.code AS unit_full,
           u.name, u.description, u.optional, u.in_bfd
    FROM unit u JOIN cell c ON c.id = u.cell_id;

DROP VIEW IF EXISTS v_equipment;
CREATE VIEW v_equipment AS
    SELECT e.id AS equipment_id, c.code || u.code AS unit_full, c.code AS cell, u.code AS unit, u.name AS unit_name,
           e.name, e.description, e.optional, e.status, e.typical_code AS typical, e.n,
           (SELECT COUNT(*) FROM sub_equipment se WHERE se.equipment_id = e.id AND se.status = 'active') AS tagged_items
    FROM equipment e JOIN unit u ON u.id = e.unit_id JOIN cell c ON c.id = u.cell_id;

DROP VIEW IF EXISTS v_sub_equipment;
CREATE VIEW v_sub_equipment AS
    SELECT se.id AS sub_equipment_id, t.tag15p, se.tag_client, se.class_code, se.name, se.service,
           e.id AS equipment_id, e.name AS equipment, c.code || u.code AS unit_full, u.name AS unit_name,
           se.behaviour, m.maker, m.model, se.optional, se.status, e.typical_code AS typical, se.role,
           (SELECT tag15p FROM v_tag WHERE sub_equipment_id = se.drives_id) AS drives,
           (SELECT GROUP_CONCAT(td.tag15p, ', ') FROM sub_equipment d JOIN v_tag td ON td.sub_equipment_id = d.id WHERE d.drives_id = se.id AND d.status = 'active') AS driven_by,
           (SELECT tag15p FROM v_tag WHERE sub_equipment_id = se.same_as_id) AS same_as, se.same_as_ctrl,
           (SELECT GROUP_CONCAT(tc.tag15p, ', ') FROM sub_equipment k JOIN v_tag tc ON tc.sub_equipment_id = k.id WHERE k.same_as_id = se.id AND k.status = 'active') AS copies
    FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id
    JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id
    LEFT JOIN equipment_model m ON m.id = se.model_id;

-- Same as (0.11.5): one row per group of identical items — the master and its copies (one datasheet, quantity)
DROP VIEW IF EXISTS v_same_as;
CREATE VIEW v_same_as AS
    SELECT tm.tag15p AS master, m.class_code, m.name AS master_name,
           1 + COUNT(k.id) AS quantity,
           tm.tag15p || ', ' || GROUP_CONCAT(tk.tag15p, ', ') AS tags,
           SUM(k.same_as_ctrl) AS linked_ctrl
    FROM sub_equipment m JOIN v_tag tm ON tm.sub_equipment_id = m.id
    JOIN sub_equipment k ON k.same_as_id = m.id AND k.status = 'active' JOIN v_tag tk ON tk.sub_equipment_id = k.id
    WHERE m.status = 'active'
    GROUP BY m.id;

-- Equipment groups (0.11.8): one row per item to buy — a master with its copies (same as) or a standalone item —
-- with the quantity and every tag of the group: the base of the equipment list by quantity and of one datasheet per group.
DROP VIEW IF EXISTS v_equipment_group;
CREATE VIEW v_equipment_group AS
    SELECT t.tag15p AS master, se.class_code, se.name, se.service, e.id AS equipment_id, e.name AS equipment,
           c.code || u.code AS unit_full, e.typical_code AS typical, se.role, m.maker, m.model, se.optional,
           1 + (SELECT COUNT(*) FROM sub_equipment k JOIN equipment ek ON ek.id = k.equipment_id
                WHERE k.same_as_id = se.id AND k.status = 'active' AND COALESCE(k.scope, ek.scope, 'new') = 'new') AS quantity,
           t.tag15p || COALESCE((SELECT ', ' || GROUP_CONCAT(tk.tag15p, ', ') FROM sub_equipment k JOIN v_tag tk ON tk.sub_equipment_id = k.id
                                 JOIN equipment ek ON ek.id = k.equipment_id
                                 WHERE k.same_as_id = se.id AND k.status = 'active' AND COALESCE(k.scope, ek.scope, 'new') = 'new'), '') AS tags,
           (SELECT COUNT(*) FROM sub_equipment k JOIN equipment ek ON ek.id = k.equipment_id
                WHERE k.same_as_id = se.id AND k.status = 'active' AND k.same_as_ctrl = 1 AND COALESCE(k.scope, ek.scope, 'new') = 'new') AS linked_ctrl
    FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id
    JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id
    LEFT JOIN equipment_model m ON m.id = se.model_id
    WHERE se.status = 'active' AND COALESCE(se.scope, e.scope, 'new') = 'new'      -- 0.16.55 (issue #31): only what is bought (new)
      AND (se.same_as_id IS NULL OR (SELECT COALESCE(ms.scope, me.scope, 'new') FROM sub_equipment ms JOIN equipment me ON me.id = ms.equipment_id
                                     WHERE ms.id = se.same_as_id) = 'existing');     -- a new copy of an existing master: a group of its own

-- Drive train (0.10.2): one row per driven machine: its motor (power, supply) and the motor's VSD
DROP VIEW IF EXISTS v_drive_train;
CREATE VIEW v_drive_train AS
    SELECT t.tag15p AS machine, se.name AS machine_name, se.class_code, e.name AS equipment, c.code || u.code AS unit_full,
           (SELECT value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = se.id AND key = 'shaft_power_abs') AS shaft_power,
           (SELECT value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = se.id AND key = 'vfd') AS vfd,
           tm.tag15p AS motor, m.name AS motor_name,
           (SELECT value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = m.id AND key = 'power_rated') AS motor_power,
           (SELECT value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = m.id AND key = 'supply') AS motor_supply,
           mm.maker || '/' || mm.model AS motor_model,
           tv.tag15p AS vsd, v.name AS vsd_name,
           (SELECT value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = v.id AND key = 'supply') AS vsd_supply
    FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id
    JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id
    LEFT JOIN sub_equipment m ON m.drives_id = se.id AND m.status = 'active' AND m.class_code = 'MO' LEFT JOIN v_tag tm ON tm.sub_equipment_id = m.id
    LEFT JOIN equipment_model mm ON mm.id = m.model_id
    LEFT JOIN sub_equipment v ON v.drives_id = m.id AND v.status = 'active' AND v.class_code = 'VSD' LEFT JOIN v_tag tv ON tv.sub_equipment_id = v.id
    WHERE se.status = 'active' AND (m.id IS NOT NULL OR se.class_code IN ('PU', 'CP', 'FN', 'AG', 'MX', 'CNV', 'CF', 'DF', 'DY', 'SCL'));

DROP VIEW IF EXISTS v_component;
CREATE VIEW v_component AS
    SELECT co.id AS component_id, t.tag15p, se.name AS item, co.name, co.kind, co.role, co.direction, co.description,
           e.name AS equipment, c.code || u.code AS unit_full,
           (SELECT COUNT(*) FROM attr a WHERE a.owner_kind = 'component' AND a.owner_id = co.id) AS attributes
    FROM component co JOIN sub_equipment se ON se.id = co.sub_equipment_id JOIN v_tag t ON t.sub_equipment_id = se.id
    JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id;

-- Nozzle schedule: one row per nozzle with the usual columns (from the component attributes)
DROP VIEW IF EXISTS v_nozzle;
CREATE VIEW v_nozzle AS
    SELECT t.tag15p, se.name AS item, se.class_code, co.name AS nozzle, co.role, co.direction, co.description AS service,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = co.id AND key = 'size') AS size,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = co.id AND key = 'rating') AS rating,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = co.id AND key = 'connection') AS connection,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = co.id AND key = 'facing') AS facing,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = co.id AND key = 'position') AS position,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = co.id AND key = 'elevation') AS elevation,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = co.id AND key = 'radius') AS radius,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = co.id AND key = 'orientation') AS orientation,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = co.id AND key = 'blind') AS blind,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = co.id AND key = 'material') AS material,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = co.id AND key = 'line_number') AS line_number,
           e.name AS equipment, c.code || u.code AS unit_full
    FROM component co JOIN sub_equipment se ON se.id = co.sub_equipment_id JOIN v_tag t ON t.sub_equipment_id = se.id
    JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id
    WHERE co.kind = 'nozzle' AND se.status = 'active';

-- Tree: one row per leaf, from the component up to the cell. Rows at every depth so that
-- cells/units/equipment/items without children still appear. `path` = full line for sorting.
DROP VIEW IF EXISTS v_tree;
CREATE VIEW v_tree AS
    SELECT 1 AS depth, 'cell' AS leaf_kind, c.code AS cell, c.name AS cell_name,
           NULL AS unit, NULL AS unit_name, NULL AS equipment_id, NULL AS equipment,
           NULL AS tag15p, NULL AS item, NULL AS class_code, NULL AS component, NULL AS component_kind,
           c.code AS path, NULL AS role
    FROM cell c
  UNION ALL
    SELECT 2, 'unit', c.code, c.name, u.code, u.name, NULL, NULL, NULL, NULL, NULL, NULL, NULL,
           c.code || '/' || u.code, NULL
    FROM unit u JOIN cell c ON c.id = u.cell_id
  UNION ALL
    SELECT 3, 'equipment', c.code, c.name, u.code, u.name, e.id, e.name, NULL, NULL, NULL, NULL, NULL,
           c.code || '/' || u.code || '/' || printf('%04d', e.id), e.typical_code
    FROM equipment e JOIN unit u ON u.id = e.unit_id JOIN cell c ON c.id = u.cell_id WHERE e.status = 'active'
  UNION ALL
    SELECT 4, 'sub_equipment', c.code, c.name, u.code, u.name, e.id, e.name, t.tag15p, se.name, se.class_code, NULL, NULL,
           c.code || '/' || u.code || '/' || printf('%04d', e.id) || '/' || t.tag15p, se.role
    FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id
    JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id WHERE se.status = 'active' AND e.status = 'active'
  UNION ALL
    SELECT 5, 'component', c.code, c.name, u.code, u.name, e.id, e.name, t.tag15p, se.name, se.class_code, co.name, co.kind,
           c.code || '/' || u.code || '/' || printf('%04d', e.id) || '/' || t.tag15p || '/' || co.name, se.role
    FROM component co JOIN sub_equipment se ON se.id = co.sub_equipment_id JOIN v_tag t ON t.sub_equipment_id = se.id
    JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id
    WHERE se.status = 'active' AND e.status = 'active';

DROP VIEW IF EXISTS v_attr;
CREATE VIEW v_attr AS
    SELECT a.owner_kind,
           CASE a.owner_kind
             WHEN 'sub_equipment' THEN (SELECT tag15p FROM v_tag WHERE sub_equipment_id = a.owner_id)
             WHEN 'equipment_model' THEN (SELECT maker || '/' || model FROM equipment_model WHERE id = a.owner_id)
             WHEN 'component' THEN (SELECT t.tag15p || '.' || co.name FROM component co JOIN v_tag t ON t.sub_equipment_id = co.sub_equipment_id WHERE co.id = a.owner_id)
           END AS owner,
           a.key, a.value, a.uom, a.source, a.status, a.target, a.vmin AS min, a.vmax AS max
    FROM attr a;

-- point 71: the safety parameters — every value with a safety requirement (marked by a person, with its reference), and every value of
-- a key the catalog calls a safety parameter (safety_ref empty: not marked yet)
DROP VIEW IF EXISTS v_safety;
CREATE VIEW v_safety AS
    SELECT t.tag15p AS tag, c.code || u.code AS unit, se.class_code AS class, se.name AS item, a.key, a.value, a.uom, a.status, a.source,
           a.safety_ref, a.safety_by, a.safety_on, a.safety_log
    FROM attr a JOIN sub_equipment se ON se.id = a.owner_id JOIN v_tag t ON t.sub_equipment_id = se.id
    JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id
    WHERE a.owner_kind = 'sub_equipment' AND se.status = 'active';

DROP VIEW IF EXISTS v_stream;
CREATE VIEW v_stream AS
    SELECT s.id AS stream_id, s.level, s.number, s.name, s.kind, s.fluid,
           COALESCE(fc.code || fu.code, ft.code, '#' || s.from_equipment_id || ' ' || fe.name, 'open') AS from_label,
           COALESCE(tc.code || tu.code, tt.code, '#' || s.to_equipment_id || ' ' || te.name, 'open') AS to_label,
           s.optional
    FROM stream s
    LEFT JOIN unit fu ON fu.id = s.from_unit_id LEFT JOIN cell fc ON fc.id = fu.cell_id
    LEFT JOIN terminal ft ON ft.id = s.from_terminal_id LEFT JOIN equipment fe ON fe.id = s.from_equipment_id
    LEFT JOIN unit tu ON tu.id = s.to_unit_id LEFT JOIN cell tc ON tc.id = tu.cell_id
    LEFT JOIN terminal tt ON tt.id = s.to_terminal_id LEFT JOIN equipment te ON te.id = s.to_equipment_id;

-- ---------------------------------------------------------------- balance (0.9: recorded, not computed)
DROP VIEW IF EXISTS v_stream_property;
CREATE VIEW v_stream_property AS
    SELECT code, name, uom, project, sort FROM stream_property;

DROP VIEW IF EXISTS v_substance;
CREATE VIEW v_substance AS
    SELECT id AS substance_id, code, name, sort FROM substance;

DROP VIEW IF EXISTS v_stream_value;
CREATE VIEW v_stream_value AS
    SELECT s.level, s.number, s.name AS stream, oc.code AS case_code, oc.name AS case_name,
           v.property, p.name AS property_name, v.value, v.uom, v.source
    FROM stream_value v JOIN stream s ON s.id = v.stream_id JOIN operating_case oc ON oc.id = v.case_id
    LEFT JOIN stream_property p ON p.code = v.property;

DROP VIEW IF EXISTS v_stream_composition;
CREATE VIEW v_stream_composition AS
    SELECT s.number, s.name AS stream, oc.code AS case_code, su.code AS substance, su.name AS substance_name,
           c.mass_fraction, c.source
    FROM stream_composition c JOIN stream s ON s.id = c.stream_id JOIN operating_case oc ON oc.id = c.case_id
    JOIN substance su ON su.id = c.substance_id;

-- Sum of the mass fractions per stream and case (must be 1)
DROP VIEW IF EXISTS v_composition_sum;
CREATE VIEW v_composition_sum AS
    SELECT s.number, oc.code AS case_code, SUM(c.mass_fraction) AS total, COUNT(*) AS substances
    FROM stream_composition c JOIN stream s ON s.id = c.stream_id JOIN operating_case oc ON oc.id = c.case_id
    GROUP BY c.stream_id, c.case_id;

-- Mass closure per equipment and case from the recorded mass_flow of its PFD streams (a check of what
-- was recorded, not a calculation): meaningful only when streams_with_flow = streams_total
DROP VIEW IF EXISTS v_mass_closure;
CREATE VIEW v_mass_closure AS
    SELECT x.*, x.mass_in - x.mass_out AS delta,
           CASE WHEN x.mass_in > 0 THEN ROUND((x.mass_in - x.mass_out) / x.mass_in * 100, 1) END AS delta_pct
    FROM (
      SELECT e.id AS equipment_id, c.code || u.code AS unit_full, e.name AS equipment, oc.code AS case_code,
             COALESCE(SUM(CASE WHEN s.to_equipment_id = e.id THEN CAST(v.value AS REAL) END), 0) AS mass_in,
             COALESCE(SUM(CASE WHEN s.from_equipment_id = e.id THEN CAST(v.value AS REAL) END), 0) AS mass_out,
             SUM(CASE WHEN s.to_equipment_id = e.id THEN 1 ELSE 0 END) AS streams_in,
             SUM(CASE WHEN s.from_equipment_id = e.id THEN 1 ELSE 0 END) AS streams_out,
             COUNT(*) AS streams_total, COUNT(v.value) AS streams_with_flow
      FROM equipment e JOIN unit u ON u.id = e.unit_id JOIN cell c ON c.id = u.cell_id
      CROSS JOIN operating_case oc
      JOIN stream s ON s.level = 'PFD' AND (s.from_equipment_id = e.id OR s.to_equipment_id = e.id)
      LEFT JOIN stream_value v ON v.stream_id = s.id AND v.case_id = oc.id AND v.property = 'mass_flow'
                               AND v.value NOT GLOB '*[^0-9.eE+-]*'        -- numeric values only (a range like '30-35' does not count)
      WHERE e.status = 'active'
      GROUP BY e.id, oc.id) x;

DROP VIEW IF EXISTS v_utility_consumption;
CREATE VIEW v_utility_consumption AS
    SELECT e.id AS equipment_id, c.code || u.code AS unit_full, e.name AS equipment,
           oc.code AS case_code, oc.name AS case_name, ut.code AS utility, ut.name AS utility_name,
           uc.value, ut.uom, uc.source
    FROM utility_consumption uc JOIN equipment e ON e.id = uc.equipment_id
    JOIN unit u ON u.id = e.unit_id JOIN cell c ON c.id = u.cell_id
    JOIN operating_case oc ON oc.id = uc.case_id JOIN utility ut ON ut.id = uc.utility_id
    WHERE e.status = 'active';

-- ---------------------------------------------------------------- typicals (0.9)
-- Master objects of each typical (table typical_object, written at load)
DROP VIEW IF EXISTS v_typical;
CREATE VIEW v_typical AS
    SELECT ty.code AS typical, ty.name AS typical_name, o.role, o.class_code, COALESCE(o.behaviour, '') AS behaviour, o.name, o.sort,
           (SELECT COUNT(*) FROM equipment i WHERE i.typical_code = ty.code AND i.status = 'active') AS instances,
           ty.origin_blueprint, ty.origin_version
    FROM typical ty JOIN typical_object o ON o.typical_code = ty.code;

DROP VIEW IF EXISTS v_typical_instance;
CREATE VIEW v_typical_instance AS
    SELECT ty.code AS typical, ty.name AS typical_name, e.n, e.id AS equipment_id, e.name AS equipment, c.code || u.code AS unit_full,
           (SELECT COUNT(*) FROM sub_equipment se WHERE se.equipment_id = e.id AND se.status = 'active') AS objects
    FROM equipment e JOIN typical ty ON ty.code = e.typical_code JOIN unit u ON u.id = e.unit_id JOIN cell c ON c.id = u.cell_id
    WHERE e.status = 'active';

DROP VIEW IF EXISTS v_typical_port;
CREATE VIEW v_typical_port AS
    SELECT typical_code AS typical, code, name, direction, kind, service, size, description, sort FROM typical_port;

-- ---------------------------------------------------------------- control (0.8)
-- Tagged items with their behaviour flags
DROP VIEW IF EXISTS v_behaviour;
CREATE VIEW v_behaviour AS
    SELECT t.tag15p, se.name, se.class_code, e.id AS equipment_id, e.name AS equipment, c.code || u.code AS unit_full,
           se.behaviour, b.name AS behaviour_name, b.has_setpoint, b.has_alarm, b.has_threshold, b.has_uom, b.has_state,
           b.is_controller, b.can_be_pv, b.can_be_output, b.in_pid, b.has_io, b.has_datasheet, b.is_physical,
           b.can_be_interlocked, b.has_onoff, b.is_digital
    FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id
    JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id LEFT JOIN behaviour b ON b.code = se.behaviour
    WHERE se.status = 'active';

-- Equipment x plant states: which states each equipment goes through
DROP VIEW IF EXISTS v_equipment_state;
CREATE VIEW v_equipment_state AS
    SELECT e.id AS equipment_id, c.code || u.code AS unit_full, e.name AS equipment, ps.code AS state, ps.name AS state_name, ps.sort AS state_sort
    FROM equipment_state es JOIN equipment e ON e.id = es.equipment_id JOIN unit u ON u.id = e.unit_id
    JOIN cell c ON c.id = u.cell_id JOIN plant_state ps ON ps.id = es.state_id
    WHERE e.status = 'active';

-- Setpoints per object and state (loops: value + mode; active devices: ON/OFF)
DROP VIEW IF EXISTS v_setpoint;
CREATE VIEW v_setpoint AS
    SELECT t.tag15p, se.name AS item, se.class_code, se.behaviour, e.name AS equipment, c.code || u.code AS unit_full,
           ps.code AS state, ps.sort AS state_sort, sp.value, sp.uom, sp.mode, sp.forced, sp.starting_output, sp.starting_output_ref,
           (SELECT tag15p FROM v_tag WHERE sub_equipment_id = sp.cascade_from) AS cascade_from, sp.note, sp.from_typical, se.role
    FROM setpoint sp JOIN sub_equipment se ON se.id = sp.sub_equipment_id JOIN v_tag t ON t.sub_equipment_id = se.id
    JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id
    JOIN plant_state ps ON ps.id = sp.state_id
    WHERE se.status = 'active';

-- Alarms: one row per object, state and type
DROP VIEW IF EXISTS v_alarm;
CREATE VIEW v_alarm AS
    SELECT t.tag15p, se.name AS item, se.class_code, e.name AS equipment, c.code || u.code AS unit_full,
           ps.code AS state, ps.sort AS state_sort, a.type, a.value, a.uom, a.delay_s, a.used,
           a.sys_reaction, a.op_reaction, a.time_to_react, a.consequences, a.note, a.from_typical, se.role
    FROM alarm a JOIN sub_equipment se ON se.id = a.sub_equipment_id JOIN v_tag t ON t.sub_equipment_id = se.id
    JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id
    JOIN plant_state ps ON ps.id = a.state_id
    WHERE se.status = 'active';

-- Alarm matrix: one row per object and state, LL/L/H/HH in columns (NULL = not used in that state)
DROP VIEW IF EXISTS v_alarm_matrix;
CREATE VIEW v_alarm_matrix AS
    SELECT t.tag15p, se.name AS item, e.name AS equipment, c.code || u.code AS unit_full,
           ps.code AS state, ps.sort AS state_sort,
           MAX(CASE WHEN a.type = 'LL' AND a.used THEN a.value END) AS LL,
           MAX(CASE WHEN a.type = 'L'  AND a.used THEN a.value END) AS L,
           MAX(CASE WHEN a.type = 'H'  AND a.used THEN a.value END) AS H,
           MAX(CASE WHEN a.type = 'HH' AND a.used THEN a.value END) AS HH,
           MAX(a.uom) AS uom,
           SUM(CASE WHEN a.used = 0 THEN 1 ELSE 0 END) AS disabled
    FROM alarm a JOIN sub_equipment se ON se.id = a.sub_equipment_id JOIN v_tag t ON t.sub_equipment_id = se.id
    JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id
    JOIN plant_state ps ON ps.id = a.state_id
    WHERE se.status = 'active'
    GROUP BY se.id, ps.id;

-- Thresholds: conditions per object and state that trigger an action / a state change
DROP VIEW IF EXISTS v_threshold;
CREATE VIEW v_threshold AS
    SELECT t.tag15p, se.name AS item, e.name AS equipment, c.code || u.code AS unit_full,
           ps.code AS state, ps.sort AS state_sort, th.code, th.condition, th.value, th.value_ref, th.uom, th.delay_s, th.delay_ref, th.action,
           ns.code AS next_state, th.note, th.from_typical, se.role
    FROM threshold th JOIN sub_equipment se ON se.id = th.sub_equipment_id JOIN v_tag t ON t.sub_equipment_id = se.id
    JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id
    JOIN plant_state ps ON ps.id = th.state_id LEFT JOIN plant_state ns ON ns.id = th.next_state_id
    WHERE se.status = 'active';

-- Control loops: one row per output (split range = several rows per loop)
DROP VIEW IF EXISTS v_loop;
CREATE VIEW v_loop AS
    SELECT l.id AS loop_id, tc.tag15p AS controller, sc.name AS controller_name, e.name AS equipment, c.code || u.code AS unit_full,
           tp.tag15p || COALESCE(':' || l.pv_component, '') AS pv, sp.name AS pv_name, tout.tag15p AS output, so.name AS output_name,
           lo.range_low, lo.range_high, lo.action, l.description, l.from_typical
    FROM control_loop l JOIN sub_equipment sc ON sc.id = l.controller_id JOIN v_tag tc ON tc.sub_equipment_id = sc.id
    JOIN equipment e ON e.id = sc.equipment_id JOIN unit u ON u.id = sc.unit_id JOIN cell c ON c.id = u.cell_id
    LEFT JOIN sub_equipment sp ON sp.id = l.pv_id LEFT JOIN v_tag tp ON tp.sub_equipment_id = sp.id      -- 0.15.77: no pv while a port is open
    LEFT JOIN loop_output lo ON lo.loop_id = l.id
    LEFT JOIN sub_equipment so ON so.id = lo.sub_equipment_id LEFT JOIN v_tag tout ON tout.sub_equipment_id = so.id
    WHERE sc.status = 'active';

-- Completeness: objects with has_setpoint without a setpoint in a state of their equipment (loop outputs excluded)
DROP VIEW IF EXISTS v_setpoint_missing;
CREATE VIEW v_setpoint_missing AS
    SELECT t.tag15p, se.name AS item, se.behaviour, e.name AS equipment, ps.code AS state
    FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN behaviour b ON b.code = se.behaviour
    JOIN equipment e ON e.id = se.equipment_id JOIN equipment_state es ON es.equipment_id = e.id
    JOIN plant_state ps ON ps.id = es.state_id
    WHERE se.status = 'active' AND e.status = 'active' AND b.has_setpoint = 1 AND b.has_state = 1
      AND NOT EXISTS (SELECT 1 FROM setpoint sp WHERE sp.sub_equipment_id = se.id AND sp.state_id = ps.id)
      AND NOT EXISTS (SELECT 1 FROM loop_output lo WHERE lo.sub_equipment_id = se.id);   -- loop outputs are driven by their controller

-- Completeness: objects with has_alarm without any alarm row in a state of their equipment
DROP VIEW IF EXISTS v_alarm_missing;
CREATE VIEW v_alarm_missing AS
    SELECT t.tag15p, se.name AS item, se.behaviour, e.name AS equipment, ps.code AS state
    FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN behaviour b ON b.code = se.behaviour
    JOIN equipment e ON e.id = se.equipment_id JOIN equipment_state es ON es.equipment_id = e.id
    JOIN plant_state ps ON ps.id = es.state_id
    WHERE se.status = 'active' AND e.status = 'active' AND b.has_alarm = 1 AND b.has_state = 1
      AND NOT EXISTS (SELECT 1 FROM alarm a WHERE a.sub_equipment_id = se.id
                      AND (a.state_id = ps.id OR a.state_id = (SELECT id FROM plant_state WHERE code = '*')))
      -- 0.10.8 switches: a threshold is an equally good trip definition; open / closed (ZS) have no alarm levels at all
      AND NOT (b.is_digital = 1 AND EXISTS (SELECT 1 FROM threshold th WHERE th.sub_equipment_id = se.id
                      AND (th.state_id = ps.id OR th.state_id = (SELECT id FROM plant_state WHERE code = '*'))))
      AND NOT (b.is_digital = 1 AND EXISTS (SELECT 1 FROM attr fa WHERE fa.owner_kind = 'sub_equipment' AND fa.owner_id = se.id
                      AND fa.key = 'switch_function' AND fa.value IN ('open', 'closed')));

-- Completeness: controllers without a loop; loops whose PV/outputs have the wrong behaviour.
-- problem is a CODE (no_loop | pv_behaviour | output_behaviour): the readable sentence is built by check() / the dashboard
DROP VIEW IF EXISTS v_loop_missing;
CREATE VIEW v_loop_missing AS
    SELECT t.tag15p, se.name AS item, 'no_loop' AS problem, se.behaviour
    FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN behaviour b ON b.code = se.behaviour
    WHERE se.status = 'active' AND b.is_controller = 1
      AND NOT EXISTS (SELECT 1 FROM control_loop l WHERE l.controller_id = se.id)
  UNION ALL
    SELECT t.tag15p, se.name, 'pv_behaviour', COALESCE(se.behaviour, '?')
    FROM control_loop l JOIN sub_equipment se ON se.id = l.pv_id JOIN v_tag t ON t.sub_equipment_id = se.id
    LEFT JOIN behaviour b ON b.code = se.behaviour WHERE COALESCE(b.can_be_pv, 0) = 0 AND l.pv_component IS NULL   -- 0.15.77: a signal of a component is a pv
  UNION ALL
    SELECT t.tag15p, se.name, 'output_behaviour', COALESCE(se.behaviour, '?')
    FROM loop_output lo JOIN sub_equipment se ON se.id = lo.sub_equipment_id JOIN v_tag t ON t.sub_equipment_id = se.id
    LEFT JOIN behaviour b ON b.code = se.behaviour WHERE COALESCE(b.can_be_output, 0) = 0 AND se.class_code <> 'VSD';   -- 0.11.6: a VSD is an output (speed control)

-- ---------------------------------------------------------------- interlocks (0.10)
-- One row per term: the readable reference (tag.HH, tag.CODE, tag, tag.on, state:RUN, IL-code) and its label
DROP VIEW IF EXISTS v_interlock_term;
CREATE VIEW v_interlock_term AS
    SELECT il.id AS interlock_id, il.code AS interlock_code, tt.tag15p AS target, it.group_no, it.term_no, it.neg, it.ref_kind,
           COALESCE(t.tag15p, ps.code, ref.code) AS object,
           CASE it.ref_kind WHEN 'switch' THEN (SELECT value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = it.sub_equipment_id AND key = 'switch_function')
                            ELSE it.ref_code END AS ref_code,
           CASE it.ref_kind
             WHEN 'alarm'     THEN t.tag15p || '.' || it.ref_code
             WHEN 'threshold' THEN t.tag15p || '.' || it.ref_code
             WHEN 'switch'    THEN t.tag15p
             WHEN 'onoff'     THEN t.tag15p || '.' || it.ref_code
             WHEN 'state'     THEN 'state:' || ps.code
             WHEN 'interlock' THEN ref.code
           END AS ref,
           se.name AS object_name, se.class_code, se.role,
           (SELECT COUNT(*) FROM interlock_term g WHERE g.interlock_id = it.interlock_id AND g.group_no = it.group_no) AS group_size
    FROM interlock_term it JOIN interlock il ON il.id = it.interlock_id
    JOIN v_tag tt ON tt.sub_equipment_id = il.target_id
    LEFT JOIN sub_equipment se ON se.id = it.sub_equipment_id LEFT JOIN v_tag t ON t.sub_equipment_id = se.id
    LEFT JOIN plant_state ps ON ps.id = it.state_id LEFT JOIN interlock ref ON ref.id = it.ref_interlock_id;

-- One row per interlock with the logic rebuilt as text (AND of groups, OR inside parentheses, NOT on negated terms)
DROP VIEW IF EXISTS v_interlock;
CREATE VIEW v_interlock AS
    SELECT il.id AS interlock_id, il.code, t.tag15p AS target, se.name AS target_name, se.class_code, e.name AS equipment,
           c.code || u.code AS unit_full, il.kind, il.safe_state, il.delay_s, il.reset, il.description, il.note, il.from_typical, se.role,
           (SELECT GROUP_CONCAT(grp, ' AND ') FROM (
                SELECT CASE WHEN COUNT(*) > 1 THEN '(' || GROUP_CONCAT(CASE WHEN x.neg THEN 'NOT ' ELSE '' END || x.ref, ' OR ') || ')'
                            ELSE GROUP_CONCAT(CASE WHEN x.neg THEN 'NOT ' ELSE '' END || x.ref, ' OR ') END AS grp
                FROM (SELECT * FROM v_interlock_term WHERE interlock_id = il.id ORDER BY group_no, term_no) x GROUP BY x.group_no)) AS logic,
           (SELECT COUNT(*) FROM interlock_term x WHERE x.interlock_id = il.id) AS terms
    FROM interlock il JOIN sub_equipment se ON se.id = il.target_id JOIN v_tag t ON t.sub_equipment_id = se.id
    JOIN equipment e ON e.id = se.equipment_id JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id
    WHERE se.status = 'active';

-- Cause & effect: one row per (cause, effect): cause = the term's reference, effect = the target; NEG = negated term
DROP VIEW IF EXISTS v_cause_effect;
CREATE VIEW v_cause_effect AS
    SELECT x.ref AS cause, x.object AS cause_object, x.ref_code AS cause_code, x.ref_kind AS cause_kind, x.object_name AS cause_name, x.class_code AS cause_class,
           -- 0.11.12: the function of the cause in words — a switch: its switch_function (open / closed / high / low…), an alarm: type and
           -- value, a threshold: condition and value, an on/off object: its state, a plant state, another interlock
           CASE x.ref_kind
             WHEN 'switch'    THEN COALESCE(x.ref_code, '?') || CASE WHEN x.neg THEN ' (not)' ELSE '' END
             WHEN 'alarm'     THEN x.ref_code || COALESCE(' ' || (SELECT MAX(a.value) || COALESCE(' ' || a.uom, '') FROM alarm a JOIN v_tag ta ON ta.sub_equipment_id = a.sub_equipment_id
                                                                   WHERE ta.tag15p = x.object AND a.type = x.ref_code), '')
             WHEN 'threshold' THEN x.ref_code || COALESCE(' ' || (SELECT MAX(th.condition || ' ' || th.value || COALESCE(' ' || th.uom, '')) FROM threshold th JOIN v_tag tt ON tt.sub_equipment_id = th.sub_equipment_id
                                                                   WHERE tt.tag15p = x.object AND th.code = x.ref_code), '')
             WHEN 'onoff'     THEN x.ref_code
             WHEN 'state'     THEN 'plant state ' || x.object
             WHEN 'interlock' THEN 'interlock ' || x.object
           END AS cause_function,
           x.target AS effect, i.target_name AS effect_name, i.class_code AS effect_class, i.unit_full, i.code AS interlock, i.kind, i.safe_state,
           i.delay_s, i.reset, x.neg, x.group_no, x.group_size
    FROM v_interlock_term x JOIN v_interlock i ON i.interlock_id = x.interlock_id
    ORDER BY i.unit_full, i.code, x.group_no, x.term_no;

-- Completeness: interlockable objects (behaviour can_be_interlocked) without any interlock
DROP VIEW IF EXISTS v_interlock_missing;
CREATE VIEW v_interlock_missing AS
    SELECT t.tag15p, se.name AS item, se.behaviour, e.name AS equipment
    FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN behaviour b ON b.code = se.behaviour
    JOIN equipment e ON e.id = se.equipment_id
    WHERE se.status = 'active' AND e.status = 'active' AND b.can_be_interlocked = 1
      AND EXISTS (SELECT 1 FROM interlock)
      AND NOT EXISTS (SELECT 1 FROM interlock il WHERE il.target_id = se.id);

-- ---------------------------------------------------------------- team (0.10)
DROP VIEW IF EXISTS v_user;
CREATE VIEW v_user AS
    SELECT code, name, initials, email, organisation, active, sort,
           (SELECT COUNT(*) FROM rasci r WHERE r.user_code = pu.code AND r.role = 'R') AS responsible_for,
           (SELECT COUNT(*) FROM rasci r WHERE r.user_code = pu.code AND r.role = 'A') AS accountable_for
    FROM project_user pu;

-- RASCI matrix: one row per PDP deliverable, the initials of the users in the R / A / S / C / I columns
DROP VIEW IF EXISTS v_rasci;
CREATE VIEW v_rasci AS
    SELECT r.deliverable,
           GROUP_CONCAT(CASE WHEN r.role = 'R' THEN pu.initials END, ', ') AS R,
           GROUP_CONCAT(CASE WHEN r.role = 'A' THEN pu.initials END, ', ') AS A,
           GROUP_CONCAT(CASE WHEN r.role = 'S' THEN pu.initials END, ', ') AS S,
           GROUP_CONCAT(CASE WHEN r.role = 'C' THEN pu.initials END, ', ') AS C,
           GROUP_CONCAT(CASE WHEN r.role = 'I' THEN pu.initials END, ', ') AS I
    FROM rasci r JOIN project_user pu ON pu.code = r.user_code
    GROUP BY r.deliverable;


-- ---------------------------------------------------------------- piping (0.11)
-- Pipe classes of the project and their tubes per DN (inside diameter computed)
DROP VIEW IF EXISTS v_pipe_class;
CREATE VIEW v_pipe_class AS
    SELECT pc.code, pc.description, pc.material, pc.tube_standard, pc.joining, pc.connection, pc.gasket, pc.surface_finish_ra_um,
           pc.rating, pc.limits, pc.services, pc.hygienic, pc.note, pc.origin,
           (SELECT GROUP_CONCAT(dn, ', ') FROM (SELECT dn FROM pipe_class_dn d WHERE d.pipe_class = pc.code ORDER BY dn)) AS dns
    FROM pipe_class pc ORDER BY pc.sort, pc.code;

DROP VIEW IF EXISTS v_pipe_class_dn;
CREATE VIEW v_pipe_class_dn AS
    SELECT d.pipe_class, d.dn, d.od_mm, d.wall_mm, ROUND(d.od_mm - 2 * d.wall_mm, 2) AS id_mm, pc.material, pc.rating
    FROM pipe_class_dn d JOIN pipe_class pc ON pc.code = d.pipe_class ORDER BY d.pipe_class, d.dn;

DROP VIEW IF EXISTS v_line_service;
CREATE VIEW v_line_service AS
    SELECT code, title, grp AS style_group, project FROM line_service ORDER BY project, sort, code;

-- Lines: number (4 digits as text in number4), ends as labels, tube from the class, unit of the 'from' object
DROP VIEW IF EXISTS v_line;
CREATE VIEW v_line AS
    SELECT l.id AS line_id, l.number, printf('%04d', l.number) AS number4, l.line_client, l.status, l.service, ls.title AS service_name,
           ls.grp AS style_group, l.fluid, l.pipe_class, l.dn, d.od_mm, d.wall_mm, ROUND(d.od_mm - 2 * d.wall_mm, 2) AS id_mm, l.rank,
           l.from_ref, COALESCE(ft.tag15p || ':' || l.from_nozzle, fterm.code, '#' || l.from_equipment_id || ':' || l.from_port, 'open') AS from_label,
           ft.tag15p AS from_tag, l.from_nozzle, fse.name AS from_item, fterm.code AS from_terminal, l.from_port,
           l.to_ref, COALESCE(tt.tag15p || ':' || l.to_nozzle, tterm.code, '#' || l.to_equipment_id || ':' || l.to_port, 'open') AS to_label,
           tt.tag15p AS to_tag, l.to_nozzle, tse.name AS to_item, tterm.code AS to_terminal, l.to_port,
           COALESCE(fc.code || fu.code, tc.code || tu.code) AS unit_full,
           s.number AS stream, l.fraction, l.utility, l.insulation, l.insulation_thickness, l.tracing, l.design_pressure, l.design_temperature,
           l.test, mc.code AS master_case, printf('%04d', l.network) AS network, l.typical_code AS typical, l.typical_local, l.from_typical, l.note,
           (SELECT GROUP_CONCAT(ti.tag15p, ', ') FROM (SELECT li.sub_equipment_id FROM line_inline li WHERE li.line_id = l.id ORDER BY li.sort) x
             JOIN v_tag ti ON ti.sub_equipment_id = x.sub_equipment_id) AS inline_items
    FROM line l
    LEFT JOIN line_service ls ON ls.code = l.service
    LEFT JOIN pipe_class_dn d ON d.pipe_class = l.pipe_class AND d.dn = l.dn
    LEFT JOIN sub_equipment fse ON fse.id = l.from_sub_equipment_id LEFT JOIN v_tag ft ON ft.sub_equipment_id = fse.id
    LEFT JOIN unit fu ON fu.id = fse.unit_id LEFT JOIN cell fc ON fc.id = fu.cell_id
    LEFT JOIN terminal fterm ON fterm.id = l.from_terminal_id
    LEFT JOIN sub_equipment tse ON tse.id = l.to_sub_equipment_id LEFT JOIN v_tag tt ON tt.sub_equipment_id = tse.id
    LEFT JOIN unit tu ON tu.id = tse.unit_id LEFT JOIN cell tc ON tc.id = tu.cell_id
    LEFT JOIN terminal tterm ON tterm.id = l.to_terminal_id
    LEFT JOIN stream s ON s.id = l.stream_id
    LEFT JOIN operating_case mc ON mc.id = l.master_case_id;

-- Process values of the lines per case, with what the balance suggests
DROP VIEW IF EXISTS v_line_value;
CREATE VIEW v_line_value AS
    SELECT printf('%04d', l.number) AS line, l.number, oc.code AS case_code, v.property, v.value, v.uom, v.status, v.source, v.suggested
    FROM line_value v JOIN line l ON l.id = v.line_id JOIN operating_case oc ON oc.id = v.case_id
    WHERE l.status = 'active' ORDER BY l.number, oc.sort, v.property;

-- The line list: one row per active line with the values of its master case (the project's, or the line's own)
DROP VIEW IF EXISTS v_line_list;
CREATE VIEW v_line_list AS
    SELECT vl.number4 AS line, vl.line_client, vl.network, vl.unit_full, vl.service, vl.fluid, vl.from_label AS "from", vl.to_label AS "to",
           vl.inline_items, vl.dn, vl.pipe_class, vl.od_mm, vl.wall_mm, vl.id_mm, vl.rank,
           COALESCE(vl.master_case, (SELECT value FROM meta WHERE key = 'master_case')) AS master_case,
           (SELECT value FROM line_value v JOIN operating_case oc ON oc.id = v.case_id WHERE v.line_id = vl.line_id AND v.property = 'mass_flow'
              AND oc.code = COALESCE(vl.master_case, (SELECT value FROM meta WHERE key = 'master_case'))) AS mass_flow,
           (SELECT value FROM line_value v JOIN operating_case oc ON oc.id = v.case_id WHERE v.line_id = vl.line_id AND v.property = 'vol_flow'
              AND oc.code = COALESCE(vl.master_case, (SELECT value FROM meta WHERE key = 'master_case'))) AS vol_flow,
           (SELECT value FROM line_value v JOIN operating_case oc ON oc.id = v.case_id WHERE v.line_id = vl.line_id AND v.property = 'temperature'
              AND oc.code = COALESCE(vl.master_case, (SELECT value FROM meta WHERE key = 'master_case'))) AS temperature,
           (SELECT value FROM line_value v JOIN operating_case oc ON oc.id = v.case_id WHERE v.line_id = vl.line_id AND v.property = 'pressure'
              AND oc.code = COALESCE(vl.master_case, (SELECT value FROM meta WHERE key = 'master_case'))) AS pressure,
           (SELECT value FROM line_value v JOIN operating_case oc ON oc.id = v.case_id WHERE v.line_id = vl.line_id AND v.property = 'density'
              AND oc.code = COALESCE(vl.master_case, (SELECT value FROM meta WHERE key = 'master_case'))) AS density,
           (SELECT value FROM line_value v JOIN operating_case oc ON oc.id = v.case_id WHERE v.line_id = vl.line_id AND v.property = 'viscosity'
              AND oc.code = COALESCE(vl.master_case, (SELECT value FROM meta WHERE key = 'master_case'))) AS viscosity,
           (SELECT value FROM line_value v JOIN operating_case oc ON oc.id = v.case_id WHERE v.line_id = vl.line_id AND v.property = 'phase'
              AND oc.code = COALESCE(vl.master_case, (SELECT value FROM meta WHERE key = 'master_case'))) AS phase,
           vl.design_pressure, vl.design_temperature, vl.insulation, vl.insulation_thickness, vl.tracing, vl.test, vl.typical, vl.note
    FROM v_line vl WHERE vl.status = 'active' ORDER BY vl.number;

-- Lines that lack what the line list needs
DROP VIEW IF EXISTS v_line_missing;
CREATE VIEW v_line_missing AS
    SELECT number4 AS line, from_label AS "from", to_label AS "to",
           TRIM(CASE WHEN service IS NULL THEN 'service ' ELSE '' END || CASE WHEN pipe_class IS NULL THEN 'pipe_class ' ELSE '' END ||
                CASE WHEN dn IS NULL THEN 'dn ' ELSE '' END || CASE WHEN od_mm IS NULL AND pipe_class IS NOT NULL AND dn IS NOT NULL THEN 'dn-not-in-class ' ELSE '' END ||
                CASE WHEN design_pressure IS NULL THEN 'design_pressure ' ELSE '' END || CASE WHEN design_temperature IS NULL THEN 'design_temperature ' ELSE '' END) AS missing
    FROM v_line WHERE status = 'active'
      AND (service IS NULL OR pipe_class IS NULL OR dn IS NULL OR (od_mm IS NULL AND pipe_class IS NOT NULL AND dn IS NOT NULL)
           OR design_pressure IS NULL OR design_temperature IS NULL)
    ORDER BY number;

-- Nozzles (in / out) of active objects that no line reaches — the lines still to draw (not an error: ports of blind nozzles, spares)
DROP VIEW IF EXISTS v_nozzle_unconnected;
CREATE VIEW v_nozzle_unconnected AS
    SELECT t.tag15p, se.name AS item, se.class_code, co.name AS nozzle, co.role, co.direction, co.description AS service
    FROM component co JOIN sub_equipment se ON se.id = co.sub_equipment_id JOIN v_tag t ON t.sub_equipment_id = se.id
    JOIN equipment e ON e.id = se.equipment_id
    WHERE co.kind = 'nozzle' AND se.status = 'active' AND e.status = 'active' AND co.direction IN ('in', 'out')
      AND COALESCE(co.rank, 'main') = 'main'                 -- 0.13.0: a tap carries a mounted object, never a line
      AND NOT EXISTS (SELECT 1 FROM line l WHERE l.status = 'active'
                      AND ((l.from_sub_equipment_id = se.id AND l.from_nozzle = co.name) OR (l.to_sub_equipment_id = se.id AND l.to_nozzle = co.name)))
      AND NOT EXISTS (SELECT 1 FROM sub_equipment m WHERE m.status = 'active' AND m.mounted_on_id = se.id AND m.mounted_on_nozzle = co.name)   -- 0.13.0: a main nozzle is settled by a line OR a mounted object (a drain valve, a cap)
      -- 0.15.98: the connection of a MOUNTED object that mates with its host (a relief valve on a nozzle of a tank, an object on a tap) is
      -- settled too — the same nozzle as v_nozzle_list.mounted_on and v_mounted (mounted_side, else rank mount, inlet, first 'in')
      AND NOT (co.name = COALESCE(se.mounted_side, (SELECT c2.name FROM component c2 WHERE c2.sub_equipment_id = se.id AND c2.kind = 'nozzle'
                                  ORDER BY (c2.rank IS 'mount') DESC, (c2.role IS 'inlet') DESC, (c2.direction IS 'in') DESC, c2.id LIMIT 1))
               AND (EXISTS (SELECT 1 FROM sub_equipment h WHERE h.id = se.mounted_on_id AND h.status = 'active')
                    OR EXISTS (SELECT 1 FROM line_tap lt JOIN line l ON l.id = lt.line_id WHERE lt.sub_equipment_id = se.id AND l.status = 'active')))
    ORDER BY t.tag15p, co.name;

-- In-line objects (valves, in-line instruments) with the line they belong to and its DN / class
DROP VIEW IF EXISTS v_inline_item;
CREATE VIEW v_inline_item AS
    SELECT t.tag15p, se.name AS item, se.class_code, vl.number4 AS line, vl.service, vl.dn AS line_dn, vl.pipe_class, li.sort
    FROM line_inline li JOIN sub_equipment se ON se.id = li.sub_equipment_id JOIN v_tag t ON t.sub_equipment_id = se.id
    JOIN v_line vl ON vl.line_id = li.line_id WHERE vl.status = 'active' ORDER BY vl.number, li.sort;

-- Signal and power connections (0.11.11): readable rows
DROP VIEW IF EXISTS v_connection_row;
CREATE VIEW v_connection_row AS
    SELECT cn.id, cn.kind, cn.from_ref, cn.to_ref, cn.type, cn.cable, cn.note, cn.from_typical,
           tf.tag15p AS from_tag, sf.name AS from_item, cn.from_component, trf.code AS from_terminal, cn.from_channel,
           tt.tag15p AS to_tag, st.name AS to_item, cn.to_component, trt.code AS to_terminal, cn.to_channel,
           COALESCE(cf.code || uf.code, ct.code || ut.code) AS unit_full
    FROM connection cn
    LEFT JOIN sub_equipment sf ON sf.id = cn.from_sub_equipment_id LEFT JOIN v_tag tf ON tf.sub_equipment_id = sf.id
    LEFT JOIN unit uf ON uf.id = sf.unit_id LEFT JOIN cell cf ON cf.id = uf.cell_id
    LEFT JOIN sub_equipment st ON st.id = cn.to_sub_equipment_id LEFT JOIN v_tag tt ON tt.sub_equipment_id = st.id
    LEFT JOIN unit ut ON ut.id = st.unit_id LEFT JOIN cell ct ON ct.id = ut.cell_id
    LEFT JOIN terminal trf ON trf.id = cn.from_terminal_id LEFT JOIN terminal trt ON trt.id = cn.to_terminal_id;

-- I/O list (0.11.11): every signal connection with a control terminal (PLC) — the item side and the channel side; the I/O
-- type from the direction of the item's component and its type (switch contact = digital): AI / AO / DI / DO
DROP VIEW IF EXISTS v_io;
CREATE VIEW v_io AS
    SELECT r.id, COALESCE(r.from_tag, r.to_tag) AS tag15p, COALESCE(r.from_item, r.to_item) AS item, se.class_code,
           COALESCE(r.from_component, r.to_component) AS component, co.role, co.direction,
           CASE WHEN LOWER(COALESCE(r.type, '')) LIKE '%contact%' OR LOWER(COALESCE(r.type, '')) LIKE '%digital%' OR LOWER(COALESCE(r.type, '')) LIKE '%24 v%'
                THEN CASE WHEN co.direction = 'in' THEN 'DO' ELSE 'DI' END
                ELSE CASE WHEN co.direction = 'in' THEN 'AO' ELSE 'AI' END END AS io_type,
           r.type, COALESCE(r.from_terminal, r.to_terminal) AS plc, COALESCE(r.from_channel, r.to_channel) AS channel, r.cable, r.note, r.unit_full,
           (SELECT COUNT(*) FROM alarm a WHERE a.sub_equipment_id = se.id) AS alarms
    FROM v_connection_row r
    JOIN sub_equipment se ON se.id = COALESCE((SELECT sub_equipment_id FROM v_tag WHERE tag15p = r.from_tag), (SELECT sub_equipment_id FROM v_tag WHERE tag15p = r.to_tag))
    LEFT JOIN component co ON co.sub_equipment_id = se.id AND co.name = COALESCE(r.from_component, r.to_component)
    WHERE r.kind = 'signal' AND (r.from_terminal IS NOT NULL OR r.to_terminal IS NOT NULL) AND se.status = 'active'
  UNION ALL
    -- 0.15.80 (point 65): a signal through a port of an instance — the component of an object of the typical joined to the port inside,
    -- the port joined to the channel of the PLC outside: one row, the object inside and the channel outside
    SELECT cin.id, t.tag15p, se.name, se.class_code, co.name, co.role, co.direction,
           CASE WHEN LOWER(COALESCE(cout.type, cin.type, '')) LIKE '%contact%' OR LOWER(COALESCE(cout.type, cin.type, '')) LIKE '%digital%'
                     OR LOWER(COALESCE(cout.type, cin.type, '')) LIKE '%24 v%'
                THEN CASE WHEN co.direction = 'in' THEN 'DO' ELSE 'DI' END
                ELSE CASE WHEN co.direction = 'in' THEN 'AO' ELSE 'AI' END END,
           COALESCE(cout.type, cin.type), trm.code, COALESCE(cout.from_channel, cout.to_channel), COALESCE(cout.cable, cin.cable), COALESCE(cout.note, cin.note),
           c.code || u.code, (SELECT COUNT(*) FROM alarm a WHERE a.sub_equipment_id = se.id)
    FROM connection cin
    JOIN sub_equipment se ON se.id = COALESCE(cin.from_sub_equipment_id, cin.to_sub_equipment_id) JOIN v_tag t ON t.sub_equipment_id = se.id
    JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id
    LEFT JOIN component co ON co.sub_equipment_id = se.id AND co.name = COALESCE(cin.from_component, cin.to_component)
    JOIN connection cout ON cout.from_typical = 0 AND cout.kind = 'signal'
         AND (cout.from_ref = CASE WHEN cin.from_sub_equipment_id IS NOT NULL THEN cin.to_ref ELSE cin.from_ref END
              OR cout.to_ref = CASE WHEN cin.from_sub_equipment_id IS NOT NULL THEN cin.to_ref ELSE cin.from_ref END)
    JOIN terminal trm ON trm.id = COALESCE(cout.from_terminal_id, cout.to_terminal_id)
    WHERE cin.from_typical = 1 AND cin.kind = 'signal' AND se.status = 'active'
      AND (CASE WHEN cin.from_sub_equipment_id IS NOT NULL THEN cin.to_ref ELSE cin.from_ref END) GLOB '[0-9]*:*'
    ORDER BY plc, channel, tag15p;

-- Power list (0.11.11): every electrical connection — consumer, feeder, type, cable
DROP VIEW IF EXISTS v_power;
CREATE VIEW v_power AS
    SELECT r.id, COALESCE(r.to_tag, r.from_tag) AS tag15p, COALESCE(r.to_item, r.from_item) AS item, se.class_code,
           COALESCE(r.to_component, r.from_component) AS component, r.type,
           COALESCE(r.from_terminal, r.to_terminal) AS board, COALESCE(r.from_channel, r.to_channel) AS feeder,
           CASE WHEN r.from_terminal IS NULL AND r.to_terminal IS NULL THEN r.from_ref END AS fed_by, r.cable, r.note, r.unit_full,
           (SELECT value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = se.id AND key IN ('power', 'power_rated') ORDER BY key LIMIT 1) AS power_kw,
           (SELECT value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = se.id AND key = 'voltage' LIMIT 1) AS voltage
    FROM v_connection_row r
    JOIN sub_equipment se ON se.id = COALESCE((SELECT sub_equipment_id FROM v_tag WHERE tag15p = r.to_tag), (SELECT sub_equipment_id FROM v_tag WHERE tag15p = r.from_tag))
    WHERE r.kind = 'electrical' AND se.status = 'active'
      -- 0.15.133: the half inside a typical whose port is joined outside is the row of the branch below
      AND NOT (r.from_typical = 1 AND (CASE WHEN r.from_tag IS NOT NULL THEN r.to_ref ELSE r.from_ref END) GLOB '[0-9]*:*'
               AND EXISTS (SELECT 1 FROM connection co2 WHERE co2.from_typical = 0 AND co2.kind = 'electrical'
                           AND (co2.from_ref = (CASE WHEN r.from_tag IS NOT NULL THEN r.to_ref ELSE r.from_ref END)
                                OR co2.to_ref = (CASE WHEN r.from_tag IS NOT NULL THEN r.to_ref ELSE r.from_ref END))))
  UNION ALL
    -- 0.15.133 (point 65.3): power through a port of an instance — the consumer inside the typical joined to the port, the port joined
    -- outside to a feeder of a board (or to the object that feeds it): one row, the consumer inside and the board and feeder outside
    SELECT cin.id, t.tag15p, se.name, se.class_code, COALESCE(cin.from_component, cin.to_component), COALESCE(cout.type, cin.type),
           trm.code, COALESCE(cout.from_channel, cout.to_channel),
           CASE WHEN trm.code IS NULL THEN (CASE WHEN cout.from_ref = (CASE WHEN cin.from_sub_equipment_id IS NOT NULL THEN cin.to_ref ELSE cin.from_ref END)
                                                 THEN cout.to_ref ELSE cout.from_ref END) END,
           COALESCE(cout.cable, cin.cable), COALESCE(cout.note, cin.note), c.code || u.code,
           (SELECT value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = se.id AND key IN ('power', 'power_rated') ORDER BY key LIMIT 1),
           (SELECT value FROM attr WHERE owner_kind = 'sub_equipment' AND owner_id = se.id AND key = 'voltage' LIMIT 1)
    FROM connection cin
    JOIN sub_equipment se ON se.id = COALESCE(cin.from_sub_equipment_id, cin.to_sub_equipment_id) JOIN v_tag t ON t.sub_equipment_id = se.id
    JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id
    JOIN connection cout ON cout.from_typical = 0 AND cout.kind = 'electrical'
         AND (cout.from_ref = CASE WHEN cin.from_sub_equipment_id IS NOT NULL THEN cin.to_ref ELSE cin.from_ref END
              OR cout.to_ref = CASE WHEN cin.from_sub_equipment_id IS NOT NULL THEN cin.to_ref ELSE cin.from_ref END)
    LEFT JOIN terminal trm ON trm.id = COALESCE(cout.from_terminal_id, cout.to_terminal_id)
    WHERE cin.from_typical = 1 AND cin.kind = 'electrical' AND se.status = 'active'
      AND (CASE WHEN cin.from_sub_equipment_id IS NOT NULL THEN cin.to_ref ELSE cin.from_ref END) GLOB '[0-9]*:*'
    ORDER BY board, feeder, tag15p;

-- Every component with its other end (0.11.11): nozzles -> lines, shafts -> drive train, signals / power -> connections
DROP VIEW IF EXISTS v_connection;
CREATE VIEW v_connection AS
    SELECT t.tag15p, se.name AS item, se.class_code, co.name AS component, co.kind, co.role, co.direction,
           CASE co.kind
             WHEN 'nozzle' THEN (SELECT 'line ' || vl.number4 || ' -> ' || CASE WHEN vl.from_label = t.tag15p || ':' || co.name THEN vl.to_label ELSE vl.from_label END
                                 FROM v_line vl WHERE vl.status = 'active' AND (vl.from_label = t.tag15p || ':' || co.name OR vl.to_label = t.tag15p || ':' || co.name) LIMIT 1)
             WHEN 'shaft' THEN COALESCE((SELECT 'driven by ' || td.tag15p FROM sub_equipment d JOIN v_tag td ON td.sub_equipment_id = d.id WHERE d.drives_id = se.id AND d.status = 'active' LIMIT 1),
                                        (SELECT 'drives ' || tm.tag15p FROM v_tag tm WHERE tm.sub_equipment_id = se.drives_id))
             ELSE (SELECT CASE WHEN cn.from_sub_equipment_id = se.id AND cn.from_component = co.name THEN cn.to_ref ELSE cn.from_ref END
                   FROM connection cn WHERE (cn.from_sub_equipment_id = se.id AND cn.from_component = co.name) OR (cn.to_sub_equipment_id = se.id AND cn.to_component = co.name) LIMIT 1)
           END AS connected_to
    FROM component co JOIN sub_equipment se ON se.id = co.sub_equipment_id JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id
    WHERE se.status = 'active' AND e.status = 'active' AND co.kind IN ('nozzle', 'shaft', 'signal', 'electrical')
    ORDER BY t.tag15p, co.kind, co.name;

-- Signal / electrical components without a connection (0.11.11), like v_nozzle_unconnected for the nozzles
DROP VIEW IF EXISTS v_component_unconnected;
CREATE VIEW v_component_unconnected AS
    SELECT t.tag15p, se.name AS item, se.class_code, co.name AS component, co.kind, co.role, co.direction
    FROM component co JOIN sub_equipment se ON se.id = co.sub_equipment_id JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id
    WHERE co.kind IN ('signal', 'electrical') AND se.status = 'active' AND e.status = 'active' AND co.direction IN ('in', 'out', 'bidir')
      AND COALESCE(co.rank, '') <> 'io'          -- 0.15.27: a feedback signal: in the I/O list, never an orphan
      AND NOT EXISTS (SELECT 1 FROM connection cn WHERE (cn.from_sub_equipment_id = se.id AND cn.from_component = co.name) OR (cn.to_sub_equipment_id = se.id AND cn.to_component = co.name))
    ORDER BY t.tag15p, co.name;

-- Nozzle list (0.11.12): every nozzle of an active item with the line it is on (number, service, DN, pipe class, other end)
DROP VIEW IF EXISTS v_nozzle_list;
CREATE VIEW v_nozzle_list AS
    SELECT n.*, vl.number4 AS line, vl.service AS line_service, vl.dn AS line_dn, vl.pipe_class,
           CASE WHEN vl.from_label = n.tag15p || ':' || n.nozzle THEN vl.to_label ELSE vl.from_label END AS other_end,
           e.typical_code AS typical,
           (SELECT co.rank FROM component co WHERE co.sub_equipment_id = se.id AND co.kind = 'nozzle' AND co.name = n.nozzle) AS rank,
           -- 0.13.2: the object this nozzle carries; for the connection of a mounted object, what it is on
           (SELECT GROUP_CONCAT(mt.tag15p, ', ') FROM sub_equipment m JOIN v_tag mt ON mt.sub_equipment_id = m.id
             WHERE m.mounted_on_id = se.id AND m.mounted_on_nozzle = n.nozzle AND m.status = 'active') AS carries,
           (SELECT vm.host FROM v_mounted vm WHERE vm.item = n.tag15p
             AND n.nozzle = COALESCE(se.mounted_side, (SELECT c2.name FROM component c2 WHERE c2.sub_equipment_id = se.id AND c2.kind = 'nozzle'
                             ORDER BY (c2.rank IS 'mount') DESC, (c2.role IS 'inlet') DESC, (c2.direction IS 'in') DESC, c2.id LIMIT 1))) AS mounted_on
    FROM v_nozzle n
    JOIN v_tag t ON t.tag15p = n.tag15p JOIN sub_equipment se ON se.id = t.sub_equipment_id JOIN equipment e ON e.id = se.equipment_id
    LEFT JOIN v_line vl ON vl.status = 'active' AND (vl.from_label = n.tag15p || ':' || n.nozzle OR vl.to_label = n.tag15p || ':' || n.nozzle)
    WHERE e.status = 'active' AND n.class_code NOT IN ('TEE', 'RED')
    ORDER BY n.tag15p, n.nozzle;

-- Networks: the lines connected through fittings and in-line objects (the number of the network = its smallest line number)
DROP VIEW IF EXISTS v_network;
CREATE VIEW v_network AS
    SELECT network, COUNT(*) AS lines, GROUP_CONCAT(number4, ', ') AS line_numbers,
           GROUP_CONCAT(DISTINCT service) AS services, MIN(unit_full) AS unit_full
    FROM (SELECT * FROM v_line WHERE status = 'active' ORDER BY number) GROUP BY network ORDER BY network;

-- 0.13.0 — mounted objects and line taps ------------------------------------------------------------------------------
-- The connection of an object that mates with its host: 0.15.55: sub_equipment.mounted_side (chosen, or proposed from the flow
-- at Load: ProjectDB.mount_side); on a tap: its nozzle of rank 'mount' (process_connection), else its inlet, else its first 'in'. Size and connection of a line tap are those of the object it carries (the tap has no data).

-- Taps of the lines: place along the line, the object each carries and the size / connection that object brings
DROP VIEW IF EXISTS v_tap;
CREATE VIEW v_tap AS
    SELECT vl.number4 AS line, lt.name AS tap, 'L' || vl.number4 || ':' || lt.name AS ref, lt.role, lt.sort,
           ta.tag15p AS after_item, ti.tag15p AS item, se.name AS item_name, se.class_code,
           CASE WHEN lt.sub_equipment_id IS NULL THEN 'open' WHEN se.status = 'active' THEN 'mounted' ELSE 'retired item' END AS state,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = (SELECT c2.id FROM component c2 WHERE c2.sub_equipment_id = lt.sub_equipment_id AND c2.kind = 'nozzle' ORDER BY (c2.rank IS 'mount') DESC, (c2.role IS 'inlet') DESC, (c2.direction IS 'in') DESC, c2.id LIMIT 1) AND key = 'size') AS size,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = (SELECT c2.id FROM component c2 WHERE c2.sub_equipment_id = lt.sub_equipment_id AND c2.kind = 'nozzle' ORDER BY (c2.rank IS 'mount') DESC, (c2.role IS 'inlet') DESC, (c2.direction IS 'in') DESC, c2.id LIMIT 1) AND key = 'connection') AS connection,
           vl.service, vl.dn AS line_dn, vl.pipe_class, vl.unit_full, vl.typical, lt.note
    FROM line_tap lt JOIN v_line vl ON vl.line_id = lt.line_id
    LEFT JOIN sub_equipment se ON se.id = lt.sub_equipment_id LEFT JOIN v_tag ti ON ti.sub_equipment_id = se.id
    LEFT JOIN v_tag ta ON ta.sub_equipment_id = lt.after_sub_equipment_id
    WHERE vl.status = 'active'
    ORDER BY vl.number, lt.sort, lt.name;

-- Mounted objects: every object carried by a nozzle of another object (PFD model, mounted_on) or by a tap of a line
-- (piping model, taps), with what the two sides say about the connection
DROP VIEW IF EXISTS v_mounted;
CREATE VIEW v_mounted AS
    SELECT t.tag15p AS item, se.name AS item_name, se.class_code, 'nozzle' AS host_kind,
           ht.tag15p || ':' || se.mounted_on_nozzle AS host, ht.tag15p AS host_tag, hse.name AS host_item, NULL AS line,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = COALESCE((SELECT c2.id FROM component c2 WHERE c2.sub_equipment_id = se.id AND c2.kind = 'nozzle' AND c2.name = se.mounted_side), (SELECT c2.id FROM component c2 WHERE c2.sub_equipment_id = se.id AND c2.kind = 'nozzle' ORDER BY (c2.rank IS 'mount') DESC, (c2.role IS 'inlet') DESC, (c2.direction IS 'in') DESC, c2.id LIMIT 1)) AND key = 'size') AS item_size,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = COALESCE((SELECT c2.id FROM component c2 WHERE c2.sub_equipment_id = se.id AND c2.kind = 'nozzle' AND c2.name = se.mounted_side), (SELECT c2.id FROM component c2 WHERE c2.sub_equipment_id = se.id AND c2.kind = 'nozzle' ORDER BY (c2.rank IS 'mount') DESC, (c2.role IS 'inlet') DESC, (c2.direction IS 'in') DESC, c2.id LIMIT 1)) AND key = 'connection') AS item_connection,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = hco.id AND key = 'size') AS host_size,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = hco.id AND key = 'connection') AS host_connection,
           COALESCE(hco.rank, 'main') AS host_rank, c.code || u.code AS unit_full
    FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id
    JOIN sub_equipment hse ON hse.id = se.mounted_on_id JOIN v_tag ht ON ht.sub_equipment_id = hse.id
    LEFT JOIN component hco ON hco.sub_equipment_id = hse.id AND hco.name = se.mounted_on_nozzle
    JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id
    WHERE se.status = 'active' AND hse.status = 'active'
    UNION ALL
    SELECT ti.tag15p, se.name, se.class_code, 'tap', 'L' || vl.number4 || ':' || lt.name, NULL, NULL, vl.number4,
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = (SELECT c2.id FROM component c2 WHERE c2.sub_equipment_id = lt.sub_equipment_id AND c2.kind = 'nozzle' ORDER BY (c2.rank IS 'mount') DESC, (c2.role IS 'inlet') DESC, (c2.direction IS 'in') DESC, c2.id LIMIT 1) AND key = 'size'),
           (SELECT value FROM attr WHERE owner_kind = 'component' AND owner_id = (SELECT c2.id FROM component c2 WHERE c2.sub_equipment_id = lt.sub_equipment_id AND c2.kind = 'nozzle' ORDER BY (c2.rank IS 'mount') DESC, (c2.role IS 'inlet') DESC, (c2.direction IS 'in') DESC, c2.id LIMIT 1) AND key = 'connection'),
           NULL, NULL, 'tap', c.code || u.code
    FROM line_tap lt JOIN v_line vl ON vl.line_id = lt.line_id AND vl.status = 'active'
    JOIN sub_equipment se ON se.id = lt.sub_equipment_id JOIN v_tag ti ON ti.sub_equipment_id = se.id
    JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id
    WHERE se.status = 'active';

-- Objects made to be mounted (they have a connection of rank 'mount': instruments, caps) that are on nothing yet
DROP VIEW IF EXISTS v_unmounted;
CREATE VIEW v_unmounted AS
    SELECT t.tag15p, se.name AS item, se.class_code, e.name AS equipment, c.code || u.code AS unit_full
    FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id
    JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id
    WHERE se.status = 'active' AND e.status = 'active' AND se.mounted_on_id IS NULL
      AND EXISTS (SELECT 1 FROM component co WHERE co.sub_equipment_id = se.id AND co.kind = 'nozzle' AND co.rank = 'mount')
      AND NOT EXISTS (SELECT 1 FROM line_tap lt JOIN line l ON l.id = lt.line_id WHERE lt.sub_equipment_id = se.id AND l.status = 'active')
      AND NOT EXISTS (SELECT 1 FROM line_inline li JOIN line l ON l.id = li.line_id WHERE li.sub_equipment_id = se.id AND l.status = 'active')
      AND NOT EXISTS (SELECT 1 FROM line l WHERE l.status = 'active' AND (l.from_sub_equipment_id = se.id OR l.to_sub_equipment_id = se.id))
    ORDER BY t.tag15p;

-- 0.14.2: the sheets of the P&ID and what is drawn on each (equipment, or part of an instance of a typical)
DROP VIEW IF EXISTS v_pid_sheet;
CREATE VIEW v_pid_sheet AS
    SELECT s.sort + 1 AS page, s.drawing_no, s.format, s.title, s.id AS sheet_id, b.sort + 1 AS block, e.id AS equipment_id,
           c.code || u.code AS unit_full, e.name AS equipment, e.typical_code, e.n AS instance, b.part
    FROM pid_sheet s LEFT JOIN pid_sheet_block b ON b.sheet_id = s.id LEFT JOIN equipment e ON e.id = b.equipment_id
    LEFT JOIN unit u ON u.id = e.unit_id LEFT JOIN cell c ON c.id = u.cell_id
    ORDER BY s.sort, b.sort;

-- 0.16.55 (issue #31): what is already on site. One row per active equipment, tagged item and line with its scope ('new' / 'existing')
-- and where it comes from: own (written on it), equipment (an item takes the one of its equipment; a line of an instance the one of its
-- instance), default (new). Existing objects stay in the model, the P&ID, the I/O list, the interlocks; out of the purchasing lists.
DROP VIEW IF EXISTS v_scope;
CREATE VIEW v_scope AS
    SELECT 'equipment' AS kind, 'equipment:' || e.id AS ref, e.id AS equipment_id, NULL AS sub_equipment_id, NULL AS line_id,
           c.code || u.code AS unit_full, e.name, COALESCE(e.scope, 'new') AS scope, CASE WHEN e.scope IS NULL THEN 'default' ELSE 'own' END AS scope_from
    FROM equipment e JOIN unit u ON u.id = e.unit_id JOIN cell c ON c.id = u.cell_id WHERE e.status = 'active'
    UNION ALL
    SELECT 'item', t.tag15p, se.equipment_id, se.id, NULL, c.code || u.code, se.name, COALESCE(se.scope, e.scope, 'new'),
           CASE WHEN se.scope IS NOT NULL THEN 'own' WHEN e.scope IS NOT NULL THEN 'equipment' ELSE 'default' END
    FROM sub_equipment se JOIN v_tag t ON t.sub_equipment_id = se.id JOIN equipment e ON e.id = se.equipment_id
    JOIN unit u ON u.id = se.unit_id JOIN cell c ON c.id = u.cell_id WHERE se.status = 'active'
    UNION ALL
    SELECT 'line', printf('%04d', l.number), NULL, NULL, l.id, x.unit_full, NULL, COALESCE(l.scope, x.inst_scope, 'new'),
           CASE WHEN l.scope IS NOT NULL THEN 'own' WHEN x.inst_scope IS NOT NULL THEN 'equipment' ELSE 'default' END
    FROM line l JOIN (
        SELECT l2.id AS lid,
               (SELECT c2.code || u2.code FROM sub_equipment s2 JOIN unit u2 ON u2.id = s2.unit_id JOIN cell c2 ON c2.id = u2.cell_id
                WHERE s2.id = COALESCE(l2.from_sub_equipment_id, l2.to_sub_equipment_id)) AS unit_full,
               CASE WHEN l2.typical_code IS NOT NULL THEN
                   (SELECT e2.scope FROM sub_equipment s2 JOIN equipment e2 ON e2.id = s2.equipment_id
                    WHERE s2.id IN (l2.from_sub_equipment_id, l2.to_sub_equipment_id) AND e2.typical_code = l2.typical_code AND e2.scope IS NOT NULL LIMIT 1)
               END AS inst_scope
        FROM line l2) x ON x.lid = l.id
    WHERE l.status = 'active';
