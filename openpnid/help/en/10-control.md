---
title: Control
summary: Plant states, equipment x states, setpoints, alarms, thresholds, behaviours and control loops, and how the checks tell you what is still missing.
group: Building the project
---

The **control model** (`ctrl_model.json`, page **Control model**) says what the automation does with the tagged items: in which plant states each equipment works, which setpoints its machines and loops have in each state, at which values its probes alarm, which conditions trigger an action or a change of state. [Interlocks](help:interlocks) are in the same file and have their own chapter. The control loops are defined on the loop objects themselves, in the PFD model, and are described below.

::: quick
**Do this, in this order**

1. Define the **plant states** of the plant (`OFF`, `RUN`, `EMPTYING`…).
2. For each equipment choose the states it goes through (**Equipment × states**), one row for an equipment, or for a typical to cover all its instances.
3. Add **setpoints** for the items that need one (pumps, valves, loops), **alarms** for probes and switches, **thresholds** for conditions that trigger an action or a state change.
4. For a loop, fill **pv** and **outputs** in the PFD model, on the `LOOP` object.
5. Load the PFD model first (the forms pick the tags from the database), then the Control model. Press **Check**.
6. Read the warnings `setpoint missing…`, `no alarm defined…`: they list what you still have to decide.
:::

## Plant states

A **plant state** is a mode of the automation (`OFF`, `HEATING`, `RUN`, `CIP`). It is not an operating case of the balance, which is a scenario ([Balance](help:balance)). Section **Plant states**: `code`, `name`, `description`, `sort`.

The code `*` is reserved. It means "every state" and exists in every project; you never define it, and the load refuses it: `state '*' is reserved (every state): do not define it in the model`. It is allowed on **alarms** and **thresholds** only (`state '*' (every state) is allowed for alarms and thresholds only` otherwise). An alarm on `*` holds whatever the current state, which is what interlocks need.

::: note
The state selector of the **alarm** and **threshold** forms offers `* — every state` as its first entry, then the states you defined; the setpoint form does not offer it. In the raw JSON the row reads `"state": "*"`.
:::

::: note
**AI:** operation `states_add` (the plant states); the states of each equipment: `equipment_states_set` (below).
:::

**Take a state out** with the × of its row (or the operation `states_delete`, from the command line or your assistant): the state goes with what names it — its setpoints, alarms and thresholds, its place in *Equipment × states*, the *next state* of the thresholds that lead to it (those rows stay). A page (the preview of the operation) lists every row before anything is deleted; asked by an AI it waits for your approval; **Restore** (*PFD model › Deleted objects*) puts everything back. An interlock is not rewritten: while its logic reads the state (`state:CIP`) the delete is refused, and an interlock that reads an alarm or a threshold left without rows is listed, to correct by hand.

## Equipment × states

Section **Equipment × states** lists the states each equipment goes through. Choose an **equipment**, or leave it empty and choose a **typical** (every instance goes through these states). Write the **states** as codes separated by spaces: `OFF RUN EMPTYING`. The states of an equipment are what the completeness checks use: a setpoint or an alarm is expected only in these states, and one in a state the equipment does not go through is a warning.

::: note
**AI:** the operation `equipment_states_set` (the list replaces the one there; it says which setpoints and alarms stay in states the equipment no longer has). What an AI writes stays *proposed* until you confirm it ([Rows written by an AI](#rows-written-by-an-ai)).
:::

## Behaviours

Every tagged item has a **behaviour**. It comes from the class and says what the control model expects of the item. You can change it for one item in the field *behaviour* of the PFD form; the default is in [Behaviours](help:ref-behaviours).

| Behaviour | Default for the classes | What the control model holds |
|---|---|---|
| `passive` | tanks, filters, exchangers, evaporators, manual and check valves, safety devices, hand switches, packages, the local indicators `TI`, `PI`, `LI`, `FI` | nothing |
| `active` | `PU`, `CP`, `FN`, `AG`, `MX`, `CNV`, `CF`, `DY`, `HT`, `HP`, `DF`, `XV`, `TV`, `PV`, `LV`, `FV` | an ON/OFF or command **setpoint** per state |
| `probe` | elements and transmitters (`TE`, `TT`, `PT`, `LT`, `FT`, `AT`…) | **alarms** `LL`, `L`, `H`, `HH` and **thresholds** per state |
| `switch` | `LS`, `PS`, `PDS`, `TS`, `FS`, `ZS` | an alarm or a threshold per state ([Switches](help:switches)) |
| `loop` | `LOOP` | a **setpoint** and a mode per state |
| `calc` | `CALC` | like a probe, with no hardware |
| `drive` | `MO`, `VSD` | nothing of its own: the command is on the machine it drives |

The flags of a behaviour decide what `check` accepts: a setpoint on an item whose behaviour has no setpoint, or an alarm on an item without alarms, is an error (`{tag}: has alarms but behaviour 'active' has no has_alarm`). The section **Behaviours (project additions / overrides)** lets the project add behaviours or change the flags of the standard ones (`has_setpoint`, `has_alarm`, `has_threshold`, `has_uom`, `has_state`, `is_controller`, `can_be_pv`, `can_be_output`, `in_pid`, `has_io`, `has_datasheet`, `is_physical`, `can_be_interlocked`, `has_onoff`, `is_digital`). An item whose behaviour does not exist is an error: `{tag}: behaviour '{behaviour}' not defined (behaviours.json or ctrl 'behaviours')`.

## Setpoints

Section **Setpoints**: one row per item and state. The **tag** list offers the items whose behaviour has a setpoint (and `TYPICAL.role` entries, see below).

| Field | Meaning |
|---|---|
| `tag`, `state` | the item and the plant state |
| `value` | loops: the process value; active devices: `1` = ON, `0` = OFF |
| `uom` | the unit; `ONOFF` for active devices |
| `mode` | `auto`, `fix_output`, `na`, `cascade` (default `auto`) |
| `forced` | a flag stored with the row (shown in the view `v_setpoint`) |
| `starting_output` | initial output of the controller, % |
| `cascade_from` | the master controller; required when the mode is `cascade` |
| `note` | free text |

With `mode = cascade` the load requires `cascade_from`: `setpoint {tag}/{state}: mode cascade needs 'cascade_from' (master controller tag)`. The loop that is the **output** of another loop (cascade, below) normally gets this mode in its states.

An item that is the output of a loop does not need a setpoint: the controller drives it, and `setpoint missing` leaves it out.

::: note
**AI:** the operation `setpoint_set` (tag or `TYPICAL.role` + state: added, or changed when the row is there). What an AI writes stays *proposed* until you confirm it ([Rows written by an AI](#rows-written-by-an-ai)).
:::

## Alarms

Section **Alarms**: one row per item, state and type. Types: `LL`, `L`, `H`, `HH`. Fields: `value`, `uom`, `delay_s`, `used`, `sys_reaction` (what the automation does), `op_reaction` (what the operator does), `time_to_react`, `consequences`, `note`.

- `used` (default on): switch it off and the row stays but the alarm is disabled in that state (the low-low alarm while the tank is emptied). The row still counts as a decision for the completeness check.
- The values must be in order `LL < L < H < HH` in each state; otherwise `check` gives the error `{tag} state {state}: alarms not in order LL < L < H < HH`.
- A switch has one alarm, of the type that matches its function ([Switches](help:switches)).
- The alarm list of the project is the view `v_alarm`; `v_alarm_matrix` shows one row per item and state with the four values in columns.

::: note
**AI:** the operation `alarm_set` (state `*` = every state; `used` false disables the alarm in that state). For a switch the type is left out: it follows from its `switch_function` (high-high → `HH`), and another type is refused. What an AI writes stays *proposed* until you confirm it ([Rows written by an AI](#rows-written-by-an-ai)).
:::

## Thresholds

A **threshold** is a condition on a probe (or switch, or `CALC`) in a state that triggers an action or a change of state. It is not an alarm level: the same value can be an alarm in `RUN` and a wanted event in `EMPTYING`. Section **Thresholds (actions / state changes)**:

| Field | Meaning |
|---|---|
| `tag`, `state` | the item and the state (`*` allowed) |
| `code` | the name of the threshold, in capitals: `EMPTY_DONE`, `READY`. Interlocks refer to it as `TAG.CODE` |
| `condition`, `value`, `uom` | `<`, `<=`, `>`, `>=` or `=` and the value |
| `delay_s` | delay in seconds |
| `action` | what happens: `stop feed pump` |
| `next_state` | the plant state to go to, when the action is a change of state (`*` not allowed) |
| `kind` | empty or `threshold`; **`parameter`** for a constant of a calculated variable (below) |

**Parameters of a calculated variable.** A constant that a `CALC` uses in its formula — a density, a factor — is not drawn on the P&ID and is programmed in the PLC: it is a row of the thresholds of that `CALC` with `kind` = `parameter`, `code` = the **alias** of the parameter, its `value` and `uom`, **no condition**; a value per state when it changes with the state (`*`: every state). Check warns `CALC {tag}: parameter {alias} has no value — …` when the row is missing. A threshold without its condition is still refused (`condition 'None' not in …`).

**A number written as a reference.** The `value` and the `delay_s` of a threshold and the `starting_output` of a setpoint can name what they come from instead of repeating a number: a **parameter** of the same object (`MOIST_DB`: a threshold of kind parameter, in that state or in `*`), its **setpoint** in that state (`SP`), the setpoint or a parameter of **another object** (`30010TIC001.SP`, `30010CALC001.DB`) — in a row of a **typical**, of another object of the same instance by its role (`temperature_control.SP`, or `EVAP_STAGE.temperature_control.SP`: every instance takes its own; never the tag of one instance, which would give that instance's value to all) — joined by **+** or **−** with numbers (`SP - MOIST_DB`, `30010TIC001.SP + 2`). The file keeps what you wrote; the database keeps the text and the number it gives, worked out at every Load of the control model — change `MOIST_DB` at start-up and every number that names it follows. A reference that names nothing is said by the Load and by the Check (`… MOIST_DB is not a parameter of …`), and the row keeps 0 until you correct it. The lists of setpoints and thresholds show both (columns `value_ref`, `delay_ref`, `starting_output_ref`). An AI writes the same with `threshold_set` and `setpoint_set`.

**The formula from the operations.** `calc_set` writes the formula, the inputs (alias, *signal* or *parameter*, source, unit) and the output of a `CALC` — by its tag or by `CODE.role` of a typical — as its form does: the formula is checked first (the output on the left, every name an input) and a wrong one writes nothing. An AI uses it: with *The AI proposes, I accept* on, it waits as a proposal whose preview shows the old and the new formula.

::: note
**AI:** the operation `threshold_set` (also a parameter of a CALC, kind `parameter`). What an AI writes stays *proposed* until you confirm it ([Rows written by an AI](#rows-written-by-an-ai)).
:::

## Control loops

All the controllers are of one class, **`LOOP`**, defined in the PFD model on the tagged item (*Tagged items*, class `LOOP`). Its fields:

| Field | Meaning |
|---|---|
| `pv` | the process variable: the sensor (`LT`, `TT`, `PT`…) or a `CALC`. A role, name or tag of an object of the same equipment, or the 15P tag of any object; in a typical, a role. A signal of an object, `TAG:signal` (`role:signal` in a typical: the speed feedback of a VSD); in a typical, a signal port `port:CODE`, resolved on every instance with the transmitter that reaches the port from outside |
| `outputs` | the actuated objects, one per line: `REF [range_low range_high] [direct or reverse] [note]`; a name with spaces goes in double quotes |
| `letters` | tag letters by hand, when the pv is a `CALC` (`MOIC`), a signal of an object (`SIC`) or a port |

The tag letters come from the pv ([Tags and classes](help:tags-and-classes#tag-letters-of-loops-and-calculated-variables)). Two loops can control the same sensor. The form of the loop shows, read-only, the loop as the database holds it after the last load (`pv → outputs`) and, next to *outputs*, the candidates: the active objects of the same unit that can be outputs.

- **Split range**: two or more outputs, each with the part of the controller output where it works. The ranges are in %, `0 <= low < high <= 100`. Example, one line per element: `30010TV002 0 50 reverse` and `30010TV001 50 100`.
- **Cascade**: write the slave loop as the output of the master. The master's output is the slave's setpoint; give the slave `mode = cascade` and `cascade_from` in its setpoints.
- **Speed control**: the pump (with its drive) as the output of the loop.
- **Action** is `direct` (default) or `reverse`.

The load writes the loop and its outputs (view `v_loop`, one row per output). The P&ID draws the signal lines pv → loop → each output; an output with a split range or a reverse action carries a label such as `0-50 % rev` ([P&ID](help:pid)).

::: detail
**Checks on loops**

| Message | Meaning | What to do |
|---|---|---|
| `{tag}: loop without process variable — fill the field pv (the sensor) of the LOOP object` | error: no pv | fill `pv` |
| `{tag}: loop without outputs — fill the field outputs (the actuated tag; two or more = split range)` | error: no outputs | fill `outputs` |
| `{tag}: PV cannot be a process variable (behaviour {behaviour})` | the pv is not a sensor or a `CALC` | choose a probe |
| `{tag}: output cannot be a loop output (behaviour {behaviour})` | the output is a passive item, a probe… | choose an active item or another loop |
| `{tag}: tag letters unknown — give the pv sensor (LT -> LIC) or, for a calculated pv, the field letters (e.g. MOIC)` | the letters cannot be derived | fill `letters` |
| `warn: {tag}: split range outputs do not cover 0-100 % exactly once ({lo}-{hi}, span {span})` | the ranges leave a gap or overlap | correct the ranges |
| `{name}: output '{ref}' twice` / `loop {controller}: output {tag} action '{action}' must be direct or reverse` | load refuses | fix the line |
| `{name}: pv '{ref}' — no such object (…). Candidates in the unit: …` | the reference does not resolve | use the tag or the name of an object of the equipment |

A control model of an old version with a `loops` section: [Projects of older versions](help:older-projects#loops-in-the-control-model).
:::

::: note
**AI:** `item_add` with class `LOOP` makes a loop already wired (pv, outputs, letters); the operation `loop_set` (pv, outputs with their split range and action, letters; the loop of a typical as `CODE.role`). The tag of a loop takes its letters from the pv: after `loop_set` a `…LOOP001` becomes, say, `…TIC001`.
:::

## Typicals

For the items of a [typical](help:typicals) the control rows use `TYPICAL.role` in place of the tag: `FEED_TANK.pu`. The load **expands the row on every instance** of the typical, so one row covers them all. The rows of the database that come from a typical are flagged `from_typical`; you change them by editing the one row with `TYPICAL.role`, never the single instance. The tag lists of the forms offer the `TYPICAL.role` entries ("every instance") and the tags of the items of plain equipment. A real tag on an item that belongs to an instance is refused: `'{ref}' belongs to an instance of typical {typical}: refer to it as {typical}.{role} (edit the typical)`. `TYPICAL.role` for a typical that does not exist yet or has no instance: `'{ref}': typical '{typical}' not found (load the PFD model first)` and `'{ref}': typical {typical} has no instance`.

## Identical items (same as)

An item that is the **same as** another one ([PFD model](help:pfd-model)) with `same_as_ctrl` = **linked** has no setpoints, alarms or thresholds of its own: the control Load copies the master's rows onto it (they are flagged like the master's). A row written on such a copy stops the Load: `{tag} follows the setpoints, alarms and thresholds of its master {master} (same_as, linked): remove its own rows from the control model, or set same_as_ctrl to 'no' on the item`. After changing `same_as` in the PFD model, **Load the control model** too: Check warns `{tag}: n alarm rows, its master … has m — Load the control model to align the copy`.

## Connections (signals and power)

The control model has a section **connections**: one row per signal or power connection, `{"from": "30010TT001:SG1", "to": "PLC-01:AI03", "type": "4-20mA", "cable": "C-001", "note": ""}`. An end is `TAG:component` (name or catalog role of a signal / electrical component of the item) or `SYSTEM:channel` (a BFD battery limit of kind `control` or `electrical`, the channel free text). The [Connections](help:connections) page writes the rows for you; Load fills the `connection` table, prunes the rows that left the file, skips a wrong row (`SKIPPED`) and keeps the others. From them: `v_io`, `v_power`, `v_connection` and the [I/O list](help:lists).

## Rows written by an AI

An assistant writes the rows of the control model with `equipment_states_set`, `setpoint_set`, `alarm_set` and `threshold_set`; `control` shows the rows of an object, an equipment or a typical (without parameters: every row still proposed), and `control_row_delete` takes one row out — asked by an AI, it waits for your approval on the page Requests. Every row an AI writes carries `status: proposed`: the Load takes it as any other row, and Check warns until a person has confirmed it. To confirm, open the row and set **status** to *confirmed* (or leave it empty): the word disappears from the file, the row is now yours. A row you change yourself is yours too. An AI can never confirm a row (`ai_cannot_confirm`).

**Values to confirm** (0.17.2; button on the page of the control model, address `/confirm-values`): every row still proposed in one table — setpoints, alarms, thresholds, plant states and interlocks — grouped by equipment and by typical, the **safety values first** (interlocks, alarms HH and LL, thresholds that trip or bring to a safe state, marked ⚠). Tick rows and **Confirm selected**, or **Confirm the group** on the line of an equipment or a typical, or **Confirm all shown**; a wrong value is corrected in its box before confirming and saved as yours. Filters: one kind, one unit, only the safety values; **ODS** gives the same table to read away from the dashboard. The summary of Check says how many are left beside OK (`OK — warnings only · 12 value(s) to confirm`). For an AI the operation is `control_confirm`, which only a person can run. The values of the balance and the attributes of the objects are confirmed in their own pages for now.

Interlocks are written with `interlock_set` (the logic structured, [Interlocks](help:interlocks#writing-the-logic)) and are proposed too; the process variable and the outputs of a loop with `loop_set`. `control_validate` gives what the Check says of the control model, for a unit or an equipment.

## Completeness and checks

The control model is never "complete" by itself; `check` compares it with the behaviours and the states of the equipment and lists what is missing, as warnings.

| Message | Meaning | What to do |
|---|---|---|
| `warn: setpoint missing for {n} object/state pairs ({sample}) — see view v_setpoint_missing` | an item with a setpoint has none in a state of its equipment | add the setpoints, or remove the state from the equipment |
| `warn: no alarm defined for {n} object/state pairs ({sample}) — one row with the state * and not used (used: false) says it for every state that has no row of its own; see view v_alarm_missing` | a probe or switch has no alarm (or, for a switch, threshold) in a state; state `*` counts for all | add alarms; for the states where none is wanted **one** row with the state `*` and *used* off is enough: it covers every state that has no row of its own |
| `warn: {tag}: its equipment has no plant states (ctrl 'equipment_states')` | an item that expects states sits in an equipment with none | fill *Equipment × states* |
| `warn: {tag}: setpoint in state {state} that its equipment does not go through` / `…alarm in state…` | a row in a state outside the equipment's states | fix the row or the states |
| `{tag}: has a setpoint but behaviour '{behaviour}' has no has_setpoint` (error) | wrong item for the section | use the right item or change the behaviour |
| `{tag} state {state}: alarms not in order LL < L < H < HH` (error) | inconsistent levels | correct the values |
| `warn: {n} control row(s) proposed by an AI, not confirmed yet: {sample} — read them and confirm them (status confirmed) in the control model` | rows an assistant wrote that nobody has confirmed (rows of a deleted object are not counted here: they are *still referenced*) | read each row; set *status* to confirmed, correct it, or delete it |
| `status '{status}': proposed or confirmed` (Load) | another word in the field `status` of a row | write `proposed`, `confirmed`, or nothing |
| `warn: control terminal PLC-01 has no connection yet` | a system with nothing connected | connect its signals in Connections |
| `warn: {n} required signal / power component(s) not connected: {sample}` | motors without power, transmitters without a signal end | Connections page, or rows in `connections` |

The views `v_setpoint_missing`, `v_alarm_missing` and `v_loop_missing` list the pairs one by one ([Views](help:ref-views)). The Tree shows for each tag the Control card (setpoints, alarms, thresholds, loops).

::: example
**Control of the Feed tank**

Unit 30010 "Feed", equipment #1 "Feed tank": tank `30010TK001`, pump `30010PU001`, valve `30010XV001`, level switches `30010LS001` (high) and `30010LS002` (low), probe `30010TT001`, steam valve `30010TV001` and the loop `30010TIC001` (pv `Feed temperature`, output `Steam valve`).

1. **Control model** › *Plant states*: `OFF` "Off", `RUN` "Running", `EMPTYING` "Emptying".
2. *Equipment × states* › **+ New**: equipment `#1 — Feed tank`, states `OFF RUN EMPTYING`.
3. *Setpoints*: `30010PU001` / `OFF` / `0` / `ONOFF`; `30010PU001` / `RUN` / `1` / `ONOFF`; `30010TIC001` / `RUN` / `60` / `°C`.
4. *Alarms*: `30010TT001` / `RUN` / `H` / `70` / `°C` / `delay_s 10`; and `HH` / `80` / `°C`.
5. *Thresholds*: `30010LS002` / `EMPTYING` / code `EMPTY_DONE` / `<=` / `10` / `%` / action `stop feed pump` / next state `OFF`.
6. **Load** on the Control tile, then **Check**. The warnings tell you what is left:

   ```
   ! warn: setpoint missing for 6 object/state pairs (30010PU001/EMPTYING, 30010TIC001/EMPTYING, 30010TIC001/OFF, 30010XV001/EMPTYING, ...) — see view v_setpoint_missing
   ! warn: no alarm defined for 7 object/state pairs (30010LS001/EMPTYING, 30010LS001/OFF, 30010LS001/RUN, 30010LS002/OFF, ...) — one row with the state * and not used (used: false) says it for every state that has no row of its own; see view v_alarm_missing
   ```

7. Open the view `v_setpoint_missing` (**Views** page) for the full list. Add the pump in `EMPTYING`, the valve in each state, the loop in `OFF` and `EMPTYING` (value `0`, mode `na`), and the alarms of the level switches on the state `*`. When the lists are empty the warnings disappear.
8. The loop: PFD model › the `LOOP` item. Change **outputs** to two lines, `30010TV002 0 50 reverse` and `30010TV001 50 100`, if you add a cooling valve `30010TV002`; **Load** PFD, then **Check**: no split-range warning, because the ranges cover 0–100 % once.
:::
