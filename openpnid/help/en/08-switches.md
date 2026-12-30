---
title: Switches
summary: Level, pressure, temperature, flow and position switches: one class per variable, what they detect, where the trip value lives, and how they enter the interlocks.
group: Building the project
---

A **switch** is a digital sensor: it is true or false. There is **one class per measured variable** (`LS`, `PS`, `PDS`, `TS`, `FS`, `ZS`); what a particular switch detects (high level, low pressure, valve open…) is an attribute, `switch_function`. The value at which it trips is not an attribute: it is an alarm or a threshold of the control model, like for a transmitter. A switch is also one of the terms you can use in an [interlock](help:interlocks).

::: quick
**Do this**

1. Add the item with the class of the variable (*instruments › level › `LS`*, …). In the attribute table the first row is **switch_function**: choose what the switch detects (`high`, `high-high`, `low`, `low-low`; `open`, `closed` for `ZS`).
2. In the **Control model** define where it trips: an **alarm** of the matching type (`high` → `H`, `high-high` → `HH`, `low` → `L`, `low-low` → `LL`) with the value, or a **threshold**. A `ZS` needs neither.
3. A limit switch with two contacts (open and closed) is **two** `ZS` objects.
4. In an interlock write the switch by its tag alone: `30010LS001` is true while the switch is activated; `NOT 30010LS001` while it is not.
5. **Check**: a switch without `switch_function` or with an alarm of the wrong type is reported.
:::

## One class per variable

| Class | Variable | `switch_function` allowed |
|---|---|---|
| `LS` | level | `high`, `high-high`, `low`, `low-low` |
| `PS` | pressure | `high`, `high-high`, `low`, `low-low` |
| `PDS` | differential pressure | `high`, `high-high`, `low`, `low-low` |
| `TS` | temperature | `high`, `high-high`, `low`, `low-low` |
| `FS` | flow | `high`, `high-high`, `low`, `low-low` |
| `ZS` | position (limit switch) | `open`, `closed` |

All six have the behaviour **switch**: no setpoint, but alarms, thresholds, a unit of measure and plant states (`has_alarm`, `has_threshold`, `has_uom`, `has_state`), I/O signals and a datasheet, and the flag `is_digital` that makes them usable as interlock terms. Their tag is `cell + unit + class + number`, with a counter per class: `30010LS001`, `30010LS002`, `30010PS001` ([Tags and classes](help:tags-and-classes)).

`switch_function` is a required attribute (level *R*, needed for the RFQ) and comes first in the attribute table. The transmitter attribute `switch_point` is not shown on the switch classes, because the trip value is in the control model. The checks are:

| Message | Meaning | What to do |
|---|---|---|
| `warn: {tag}: switch without switch_function (what it detects: high, high-high, low, low-low)` | the attribute is empty | choose the function in the item |
| `{tag}: switch_function '{function}' not allowed for {cls} ({allowed})` (error) | for instance `open` on an `LS` | pick a value allowed for the class |

## Where the trip value lives

The point at which the switch changes state is defined in the control model, in one of two ways.

- **An alarm** of the type that matches the function: `high` → `H`, `high-high` → `HH`, `low` → `L`, `low-low` → `LL`. Give the value and the unit (`90 %`). Use this for a switch that is an alarm or a protection. `check` warns when the type does not match: `warn: {tag}: alarm {type} on a switch with switch_function '{function}' (expected {want})`.
- **A threshold** (a condition that triggers an action or a state change), for a switch that is part of the sequence and not an alarm. See [Control](help:control).

The switch behaves like a probe for the completeness views. `check` expects, in **each plant state of its equipment**, an alarm or a threshold (state `*` counts for all states): otherwise it adds to `no alarm defined for {n} object/state pairs ({sample}) — one row with the state * and not used (used: false) says it for every state that has no row of its own; see view v_alarm_missing`. A **`ZS` with `open` or `closed` needs none**: it has no level to trip at.

::: detail
**Rules**

- The alarm of a switch can be disabled in a state with `used: 0` (the row stays, the alarm is off); the row still counts as defined.
- The same switch can have an alarm in one state and a threshold in another.
- The state selector of the alarm and threshold forms offers `*` (every state) as its first entry ([Control](help:control)).
- An alarm of the wrong type does not stop the load: it only produces the warning above.
:::

## Two contacts, two objects

A limit switch with two contacts (one proves the valve is open, the other that it is closed) is **two `ZS` objects**: one with `switch_function = open`, one with `closed`. Each has its own tag (`30010ZS001`, `30010ZS002`), its own signal and its own place in the logic. Name them so that the link to the valve is readable ("Feed valve open", "Feed valve closed"); the relation is not stored.

## In the interlocks and on the drawings

- **Interlock term.** The switch is written by its tag, with no suffix: `30010LS002` is true while the switch is activated, that is, while it detects what `switch_function` says (low level detected, valve open…). Use `NOT` to require that it is not activated: `NOT 30010LS002` = "level not low". The check requires the behaviour flag `is_digital`: any other tag (`30010TT001`, `30010PU001`) is refused with `interlock {code}: term {tag} (switch) — behaviour '{behaviour}' has no is_digital`.
- **Interlock list.** The cause & effect workbook and the view `v_interlock_term` show the switch with its function (`30010LS002 — low`).
- **Bubble diagram.** The cause bubble of a switch has two lines: the tag and the function (`30010LS003` / `high-high`).
- **P&ID.** The switch is an instrument bubble with the letters and the number (`LS` above `001`); the function is not drawn ([P&ID](help:pid)).

::: example
**Level switches of the Feed tank**

1. **PFD model** › *Equipment* › **Feed tank** › *N items* › **+ New** › *instruments › level* › `LS`. Name "High level switch". In the attribute table choose **switch_function** `high`. **Save**. Add a second `LS` "Low level switch" with `low`.
2. Press **Load** on the PFD tile: `New tags assigned: 30010LS001, 30010LS002`.
3. **Control model** › *Alarms* › **+ New** (the plant states `OFF`, `RUN` and `EMPTYING` of the Feed tank are defined as in [Control](help:control)): tag `30010LS001`, state `RUN`, type `H`, value `90`, uom `%`. A second alarm: tag `30010LS002`, state `RUN`, type `L`, value `10`, uom `%`. Repeat for the other states of the equipment, or write the alarms on the state `*` (first entry of the state selector); in the raw JSON they look like this:

   ```
   {"tag": "30010LS001", "state": "*", "type": "H", "value": 90, "uom": "%"},
   {"tag": "30010LS002", "state": "*", "type": "L", "value": 10, "uom": "%"}
   ```

4. **Load** the control model and press **Check**. Nothing about the switches appears. If you had written type `H` on `30010LS002` you would read `warn: 30010LS002: alarm H on a switch with switch_function 'low' (expected L)`. If the alarm existed only in `RUN`, the switch would be listed in `no alarm defined for … (30010LS001/OFF, …)` for the other states of the equipment.
5. In *Interlocks* add `IL-PU-LOW` on the pump `30010PU001`, kind `trip`, logic `NOT 30010LS002`: the pump may run while the low-level switch is not activated.
6. For the feed valve, add two `ZS` objects, "Feed valve open" with `open` and "Feed valve closed" with `closed`: `30010ZS001`, `30010ZS002`. They need no alarm; the interlock `NOT 30010ZS002` can use them.
:::
