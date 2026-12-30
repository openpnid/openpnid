---
title: Interlocks
summary: The conditions that let a pump, a valve or a loop run: how to write the logic, the four kinds, the checks, the cause and effect workbook and the bubble drawing.
group: Building the project
---

An **interlock** states under which condition an object is allowed to work, and what it does when the condition is lost. It is the part of the [control model](help:control) that links the alarms, thresholds, switches, running states and plant states you already defined. OpenPnID stores the logic, checks that every term exists, and produces the documents the process engineer hands to the control engineer: the **cause and effect workbook** with the truth tables, and the **bubble drawing**. It does not run the logic.

::: quick
**Do this**

1. First define what the logic will point to: the alarms and thresholds of the probes, the switches ([Switches](help:switches)), the plant states ([Control](help:control)).
2. **Control model** page › section **Interlocks** › **+ New**. Give a **code** (`IL-PU-RUN`), the **target** (the pump, valve or loop), the **kind**, and the **logic**.
3. Write the logic as **the condition that lets the target run**, not as the cause that trips it: `NOT 30010LS002 AND NOT 30010HS001`, never `30010LS002 OR 30010HS001`. The target goes to its `safe_state` when it is false.
4. **Load** the control model, then **Check**.
5. Dashboard › **Interlocks** tile › **Generate**: it lists the interlocks and writes the workbook (`.ods`) and the drawing (`.drawio`).
:::

## What an interlock is

Each interlock has a target and a condition:

| Field | Meaning |
|---|---|
| `code` | `IL-` followed by capital letters, digits, `_` or `-`; unique (`IL-PU-RUN`, `IL-VAC-OK`) |
| `target` | the interlocked object: an item whose behaviour has `can_be_interlocked` (active devices such as pumps, motors on the machine they drive, automatic valves, and loops). The list of the form offers only these |
| `kind` | `permission`, `interlock`, `trip` or `absolute` (below) |
| `logic` | the **healthy** condition, in the notation below |
| `safe_state` | `off` (default) or `on`: where the target goes when the logic is false. `on` is for a fail-open valve |
| `delay_s` | a delay in seconds; it is stored and printed in the workbook (column *Delay [s]*) |
| `reset` | `auto` or `manual`. The default is `manual` for a `trip` and `auto` for the other kinds; the Check warns when kind and reset contradict each other |
| `description`, `note` | free text |

An interlock holds in **every plant state**. The key `states` is refused (`interlock {code}: 'states' is not allowed — an interlock holds in every plant state (a plant state can be a term: state:RUN)`). If a condition is valid in one state only, use the state as a term: `state:RUN`.

### The four kinds

| Kind | Meaning | Default reset | Drawn as |
|---|---|---|---|
| `permission` | checked when the command is given | auto | dashed arrows |
| `interlock` | continuous; the target comes back by itself when the condition returns | auto | plain arrows |
| `trip` | continuous and latched; the operator must reset | manual | red arrows |
| `absolute` | continuous and holds even with the PLC in manual | auto | red arrows, double link |

The kind is information for the cause and effect list and the drawing; the logic is written the same way for all four.

## Writing the logic

**The logic is the condition that lets the target run** (that lets it leave its safe state). It is not the list of the causes that trip it. A pump that must stop on the low-low level or on the emergency stop:

| | Logic | What it does |
|---|---|---|
| right | `NOT 30010LS002 AND NOT 30010HS001` | runs while neither is active; stops when either is |
| **wrong** | `30010LS002 OR 30010HS001` | would run **only** while the level is low-low or the emergency stop is pressed |

Whoever thinks in causes turns them round: every cause gets a NOT, and the OR between causes becomes AND. The operation `interlock_set` does it by itself with `trips_if`.

The logic is a text in the bubble notation: an **AND of groups**. A group is one term, or several terms with **OR** inside parentheses. A term can be preceded by **NOT**. The words are written in capitals or lower case.

```
NOT 30010LS002 AND NOT 30010TT001.HH AND (30010XV001.on OR state:EMPTYING)
```

reads: the level is not low, **and** the temperature is not at HH, **and** (the feed valve is open **or** the plant is in `EMPTYING`).

A term is always a **reference**, never a value. The values (levels, temperatures) live in the alarms and thresholds of the control model, so that they are written once.

| Term | Is true when | Needs |
|---|---|---|
| `30010TT001.HH` | the alarm `HH` of the probe is active. Types `LL`, `L`, `H`, `HH` | an alarm of that type defined on the probe |
| `30010LT001.EMPTY_DONE` | the threshold with that code (capital letters) is reached | a threshold with that code |
| `30010LS001` | the switch is activated ([Switches](help:switches)) | a class with `is_digital` (`LS`, `PS`, `PDS`, `TS`, `FS`, `ZS`, and the hand switch `HS`: operator consent, local/remote selector, emergency stop) |
| `30010PU001.on` | the active object is running, or open for a valve | behaviour with `has_onoff` (active devices) |
| `30010PU001.off` | the active object is stopped, or closed | the same |
| `state:RUN` | the plant is in that state | the state defined in the control model |
| `IL-VAC-OK` | the condition of another interlock is healthy | the interlock exists |
| `FEED_TANK.pu.on` | like the above, with `TYPICAL.role` instead of the tag | see *Interlocks of a typical* |

The suffix `.on` has the synonyms `.running` and `.open`; `.off` has `.stopped` and `.closed`. They are the same thing: pick the word that fits the object. The drawing writes "open" and "closed" for valves, "running" and "stopped" for the others.

::: detail
**Rules of the notation**

- Groups are joined by `AND`. Inside parentheses only `OR` is allowed. Deeper logic goes in **another interlock** used as a term (`IL-xxx`).
- `A OR B` with no `AND` at all is accepted as one group. `A OR B AND C` without parentheses is refused: write `A AND (B OR C)`.
- The same term cannot appear twice in the same logic.
- The suffix is case sensitive: `30010TT001.hh` is refused.
- An interlock cannot be a term of itself. A cycle between several interlocks is allowed and only warned.
- The logic of an object of another unit is allowed: the term is just a tag. The cause is drawn on the page of the target's unit.

| Message | Meaning | What to do |
|---|---|---|
| `interlock {code}: mixed AND / OR without parentheses in '{text}': write A AND (B OR C)` | `OR` and `AND` mixed | add the parentheses |
| `interlock {code}: AND inside parentheses in '{text}': only OR is allowed in a group — deeper logic goes in another interlock used as a term` | `(A AND B)` | make a second interlock and use its code as a term |
| `interlock {code}: term expected at position {n} of '{text}'` | a keyword or a parenthesis where a term should be, for instance nested parentheses | simplify |
| `interlock {code}: '{ref}' appears twice in '{text}'` | the same term twice | remove one |
| `interlock {code}: '{ref}': not a 15P tag, a TYPICAL.role, state:CODE or IL-code` | a word that is not a reference | write the tag |
| `interlock {code}: '{ref}': suffix '{suffix}' is not an alarm type (LL L H HH), a threshold code (UPPERCASE) or on/off` | a wrong suffix | use one of the forms in the table |
| `plant_state '{code}' not found` | `state:XXX` with an unknown state | define the state in the control model |
| `interlock term '{ref}': interlock not found` | `IL-xxx` that does not exist | check the code |
| `interlock {code} refers to itself` | an interlock as its own term | remove the term |

These are errors of the **load**: nothing is written to the database. The messages of the **check** follow below.
:::

::: note
**AI:** the operation `interlock_set`. An assistant writes the logic **structured** — a list of groups (ANDed), each a list of terms (ORed), every term a reference with `not` when negated: `[[{"ref": "30010LS002", "not": true}], [{"ref": "30010XV001.on"}, {"ref": "state:RUN"}]]` — and the program writes the text of this section in the file; the answer gives the terms with their ids (`g1t1`, `g2t1`…) and says the logic in words: *30010PU001 may run only while: …*, *30010PU001 stops if any of: …*, and the safe state. Instead of `groups` it can give **`trips_if`**, the causes, any one of which stops the target — `[{"ref": "30010LS002"}, {"ref": "30010HS001"}]`; a cause made of conditions that must hold together is a list, `[[{"ref": "30010LS002"}, {"ref": "30010XV001.off"}]]` — and the program writes the condition. Both together are refused. The interlock it writes stays *proposed* until you confirm it ([Rows written by an AI](help:control#rows-written-by-an-ai)); `control_row_delete` with `section interlocks` takes one out (with your approval).
:::

## What the check says

`check` compares every term with the object it refers to, and the interlockable objects with the interlocks.

| Message | Meaning | What to do |
|---|---|---|
| `interlock {code}: target {tag} cannot be interlocked (behaviour '{behaviour}' has no can_be_interlocked)` | the target is a tank, a probe… | choose an active device or a loop |
| `interlock {code}: term {tag} (switch) — behaviour '{behaviour}' has no is_digital` | a bare tag that is not a switch (`30010PU001` instead of `30010PU001.on`) | add `.on` or use a switch; an object whose behaviour is wrong for it: `item_set` with `behaviour`, or the field *behaviour* of its form |
| `interlock {code}: term {tag} (onoff) — behaviour '{behaviour}' has no has_onoff` | `.on` or `.off` on an item that is not an active device | use another term |
| `interlock {code}: term {tag} (alarm) — behaviour '{behaviour}' has no has_alarm` | an alarm of an item without alarms | choose a probe or switch |
| `interlock {code}: {tag}.{ref} — no such alarm defined (alarms / thresholds of the control model)` | the alarm type is not defined on that probe (the same with *threshold*) | add the alarm or threshold to the control model |
| `warn: interlock {code}: {tag}.{ref} is defined in {have} but not in {missing} — an interlock holds in every state: define it on state '*' or on every state` | the alarm exists, but not in every state of its equipment | define it on `*` or in the missing states |
| `warn: interlocks form a cycle: {path} (allowed, but check it is wanted)` | interlocks that use each other | check that it is intended |
| `warn: {n} interlockable object(s) without any interlock ({sample}) — see view v_interlock_missing` | active devices or loops that are the target of no interlock. The warning appears as soon as the model has at least one interlock | write interlocks for them, or accept the warning |

### Logic that is probably not meant

The Check also reads what the logic **means**. Nothing is simulated and nothing is changed; it says only what the data prove, and *possible* when it depends on a value of the process.

| Message | Meaning | What to do |
|---|---|---|
| `warn: interlock {code}: written without NOT: {terms} — the logic is the condition that lets {tag} leave its safe state ({safe}), not the cause that trips it…` | an `HH` or `LL` alarm, a high-high or low-low switch or an emergency stop is a condition to run: the logic is probably written backwards | write NOT before each and join them with AND, or accept it |
| `warn: interlock {code} ({kind}): {tag} may leave its safe state while {ref} ({what}) is active, when {others}…` | a `trip` or an `absolute` with an OR that goes round one of its dangers | give the danger a group of its own, or accept it |
| `warn: interlock {code}: a trip is latched and reset by hand, but its reset is auto…` and `…the kind {kind} comes back by itself, but its reset is manual…` | the kind and the reset say two different things | change one of the two, or accept it |
| `warn: interlock {code}: the state table commands {tag} {command} in {states}, but the logic cannot be true there ({why})…` | the setpoints, the plant state or the alarms not used in that state make the logic false for certain | correct the setpoint, the alarm or the logic |
| `warn: circular wait at the start-up: {chain}…`, `warn: possible circular wait at the start-up: {chain}…` | A waits for B and B for A: a valve that needs the pump running, a pump that needs a level that only that valve brings | take one of the conditions out, or let it hold only once running: `(30010PU001.on OR NOT state:RUN)` |
| `warn: interlock {code}: possible block at the start-up — {ref} is active below {value} °C, so also with the plant at rest…` | a low temperature trip above 20 °C is already active before the start | set the alarm *not used* in the states before the temperature is reached |

Levels are followed along the lines, from the battery limits to the vessel that carries the level switch or transmitter; flows and pressures are not followed.

**Accept it with a reason.** A permission that really waits for a high-high level is legitimate. Project › *Status* › **Interlocks to read again** › **Accept…** asks for the reason and keeps it with the name and the date (operation `review_decide` with the `key` of the finding; an AI only proposes it). The finding stays there in grey and is no longer counted. When the logic it was accepted for changes, it comes back.

The views `v_interlock` (one row per interlock, with the logic rebuilt as text), `v_interlock_term` (one row per term), `v_cause_effect` and `v_interlock_missing` are on the Views page ([Views](help:ref-views)). The Tree shows on the card of a tag the interlocks of the object and the ones in which it is a cause (*Interlocks of this object*, *Used as a cause in*).

## Interlocks of a typical

A typical ([Typicals](help:typicals)) can carry its interlocks, written once. Use `TYPICAL.role` as the **target**, for instance `FEED_TANK.pu`: the load creates **one interlock per instance**, with the instance number added to the code (`IL-PU-RUN-1`, `IL-PU-RUN-2`). The terms written as `TYPICAL.role` (`FEED_TANK.lt.LL`) are resolved inside the **same instance**; a real tag stays a real tag, it is an external object. A term `IL-xxx` of an interlock expanded from a typical points to the interlock of the same instance. A real tag as target on an object of an instance is refused with `'{ref}' belongs to an instance of typical {typical}: refer to it as {typical}.{role} (edit the typical)`.

## What comes out

Dashboard › tile **Interlocks** (*Bubble diagram and cause & effect*) › **Generate**, or on the command line `openpnid interlocks [--ods] [--drawio]`. The command prints the list by unit (`code`, `kind`, `target (name) ← logic`); the two options write the files.

### The cause and effect workbook

`04_lists/interlock_list/<project code>-CE-001.ods` (`--ods`) has four sheets:

- **Interlocks**: one row per interlock with code, unit, target, kind, safe state, reset, delay, logic and description.
- **Cause-effect**: the matrix. The rows are the causes (every distinct term), the columns the interlocks, with their target under the code. A cell holds the kind letter (`P` permission, `I` interlock, `T` trip, `A` absolute), `N` when the term is negated, and `or` plus the group number when the term is in an OR group.
- **C&E list**: one row per cause and effect, with the **function of the cause in words** — a switch: its `switch_function` (`open`, `closed`, `high`, `low`…), an alarm: its type and value (`HH 120 °C`), a threshold: its condition and value, an on/off object: its state — the effect, the interlock kind and safe state, the delay and the OR group: the list for the PLC programmer and the HAZOP table. The view behind it is `v_cause_effect` (column `cause_function`).
- **Truth**: one block per interlock with the **truth table**. The columns are the terms and the result. `1` in a term column means the term is true; the result `1` means the target may run. An interlock with more than 8 terms has no table: `{n} terms: no truth table (max {max})`.

### The bubble drawing

`03_schematics/ctrl/<project code>-IL-001.drawio` (`--drawio`) is written like the other drawings: **you own the layout, the database owns the objects**. Each update keeps the position of the bubbles and the shape of the arrows you moved; the objects that are new are placed automatically. The result says `Written` the first time and `Updated` afterwards, with `layout kept for {n} objects, {m} placed automatically`. If the draw.io desktop program is installed, the command also exports the image; without it the message is `Export skipped: draw.io desktop executable not found…` and the drawing is written all the same. The drawing is also on the **Drawings** page ([Drawings](help:drawings)).

Reading the drawing:

- **One page per unit**: the unit of the targets (`30010 Feed`). Causes that belong to other units are bubbles on the same page.
- **Cause bubbles** (the grid at the top) have two lines: the object and the condition (`30010TT001` / `HH alarm`, `30010XV001` / `open`, `30010LS002` / `low`, *state* / `EMPTYING`, `IL-VAC-OK` / `healthy`).
- **Target bubbles** (below) have the tag and the name of the object.
- **One arrow** from every cause to the target. The label **NEG** marks a negated term. The style tells the kind: dashed for `permission`, plain for `interlock`, red for `trip`, red double for `absolute`.
- **A blue arc labelled OR** joins the arrows of the terms in the same OR group. Arrows with no arc are in AND.
- **The legend** in the corner repeats the code of the kinds and states the rule: the arrow is the condition that lets the target run; the target goes to its safe state when the logic is false.

When the project still carries tags that a migration of an older version changed, the drawing is not updated, to protect the hand layout: run `openpnid renames --apply` first ([Projects of older versions](help:older-projects#old-switch-classes-and-their-tags)).

::: example
**Protect the feed pump of the Feed tank**

Unit 30010 "Feed", tank `30010TK001`, pump `30010PU001`, feed valve `30010XV001`, level switches `30010LS001` (high) and `30010LS002` (low), temperature probe `30010TT001`, loop `30010TIC001`. The plant states `OFF`, `RUN`, `EMPTYING` and the equipment states exist; the alarms `HH 80 °C` on `30010TT001` and the switch alarms `H` and `L` are written on the state `*` ([Control](help:control)). The pump must not run when the tank is low, when the temperature is at HH, or when the feed valve is closed, unless the tank is being emptied.

1. **Control model** › *Interlocks* › **+ New**. Code `IL-PU-RUN`. Target `30010PU001`. Kind `trip`. Logic:

   ```
   NOT 30010LS002 AND NOT 30010TT001.HH AND (30010XV001.on OR state:EMPTYING)
   ```

   Description "Feed pump: no dry run, no overheating". Leave the safe state `off` and the reset empty (a `trip` is reset by hand). **Save**.
2. Press **Load** on the Control tile: `Loaded CTRL: 3 states, 1 equipment_states, 3 alarms, 1 interlocks`.
3. Press **Check**. The interlock itself is clean, because every alarm it uses exists. The rest of the model is reported:

   ```
   ! warn: 2 interlockable object(s) without any interlock (30010TIC001, 30010XV001) — see view v_interlock_missing
   ```

   The warning invites you to decide on the loop and the valve. If you now write the term `30010PU001.hh`, the load refuses it (`suffix 'hh' is not an alarm type`); if you write the bare `30010PU001`, the check says `term 30010PU001 (switch) — behaviour 'active' has no is_digital`.
4. Dashboard › **Interlocks** › **Generate**. The result lists the interlock:

   ```
   Unit 30010 Feed
     IL-PU-RUN          trip       30010PU001 (Feed pump)  ←  NOT 30010LS002 AND NOT 30010TT001.HH AND (30010XV001.on OR state:EMPTYING)
                        Feed pump: no dry run, no overheating
   Written: 04_lists/interlock_list/<project code>-CE-001.ods
   Written: 03_schematics/ctrl/<project code>-IL-001.drawio — 1 page(s), layout kept for 0 objects, 6 placed automatically
   ```

5. Open the workbook. In *Cause-effect* the four causes are the rows (`30010LS002 — low`, `30010TT001 — HH alarm`, `30010XV001 — open`, `state — EMPTYING`) and the column `IL-PU-RUN` has `TN` for the first two (trip, negated) and `T or3` for the last two (trip, in the OR group, the third group of the logic). In *Truth* the block has four term columns and 16 rows; the result is `1` only where the first two terms are false and at least one of the last two is true.
6. Open the drawing: four cause bubbles, one pump bubble, four arrows to the pump in the colour of the kind `trip`, two of them labelled NEG, and a blue OR arc between the arrows of the valve and of the state. Move the bubbles where you want them. When you add an interlock and press **Generate** again, the message says `Updated` and `layout kept for 6 objects`.
:::
