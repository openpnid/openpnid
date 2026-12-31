---
title: Worked example
summary: One tutorial from an empty project to a P&ID, a line list, an I/O list and an interlock, with the real labels and the real output of each step.
group: Help
---

This chapter builds a small project from nothing: a feed tank with its pump and motor, two valves, two instruments mounted on the tank, a temperature loop, an evaporator, the lines between them, a balance, alarms, one interlock and the signals to a PLC. At the end you have a P&ID, a line list, a stream list, a utility list, an I/O list, datasheets, an interlock matrix and a plan. Allow about one hour. The other chapters explain each part in depth; this one shows the order.

Everything below is done through the dashboard forms, and the outputs quoted are what the program prints: the steps of this chapter are run by the test suite on an empty project (`tests/test_worked_example.py`), so a change of the program that would make the chapter wrong is found before it is released.

::: quick
**The route, in thirteen moves**

1. **Projects** › **New project**.
2. **BFD model**: a cell, two units, three battery limits, four streams. **Load**.
3. **PFD model**: a utility, two equipment, their tagged items; then **Mount** the two instruments on the tank.
4. **PFD model** › *PFD streams*: four streams. **Load**.
5. **Balance**: a case, two substances, the stream values, two utility consumptions. **Load**.
6. **Control model**: a plant state, the equipment states, setpoints, alarms.
7. **Control model** › *Interlocks*: one interlock. **Load**.
8. **Piping**: the master case, two pipe classes, then the lines — **Connect** on a nozzle, click the other end.
9. **Connections**: the signals to the PLC and the power from the MCC.
10. **Team** (optional): two users and one RASCI row.
11. **Check**: no errors, four warnings explained.
12. Second row: **Generate** the P&ID, the lists, the interlocks, the Gantt.
13. Change something, **Check**, **Generate** again — and take a snapshot.
:::

## What we build

| What | Name | Code or tag |
|---|---|---|
| Project | Drying demo (client Demo client) | `15P-DRY` |
| Cell | Drying | `30` |
| Unit 1 | Feed | `010`, written `30010` |
| Unit 2 | Evaporation | `020`, written `30020` |
| Equipment 1 | Feed tank | id `#1` |
| Tagged items of equipment 1 | tank, pump, motor, feed valve, heating valve, level switch, temperature probe, loop | `30010TK001`, `30010PU001`, `30010MO001`, `30010XV001`, `30010TV001`, `30010LS001`, `30010TT001`, `30010TIC001` |
| Equipment 2 | Evaporator, with the evaporator | id `#2`, `30020EV001` |
| Battery limits | Raw material (in), Product (out), Vapour (out), Steam header (in) | `BL-RAW`, `BL-PROD`, `BL-VAP`, `BL-STM` |
| Systems | Skid PLC, Motor control centre | `PLC-01`, `MCC-01` |
| Operating case, plant state | Nominal, Running | `NOM`, `RUN` |

The tags are assigned by the database: the first digits are the cell and the unit, then the class, then a running number ([Tags and classes](help:tags-and-classes)). You never type them, except to refer to an item.

Two things to know before starting. Every form has **Save** and **Save and Load**: the second loads the model at once, so a new object has its tag or its id when the form reopens. And when a model was saved and not loaded, an orange banner on top of every page — `Changed since the last load: pfd` — carries a **Load** button: you never need to go back to the dashboard to load.

## 1. Create the project

Start the dashboard (`openpnid web`; outside a project folder it opens the **Projects** page — [Installation](help:installation)). Under **New project** fill `folder` (an empty folder, for instance `/home/me/projects/dry`), `code` `15P-DRY`, `name` `Drying demo`, `client` `Demo client`, `document language` `en`, and press **Create**. The standard folder tree, `project.json` and an empty database are created and the project opens on **Virgil**, the guide of the setup ([Dashboard](help:dashboard#virgil-the-guide)): it asks the goal, the project data and the title block; the plant is built page by page, as the next sections do. Here we keep the defaults, so press **Close Virgil**. The dashboard shows six tiles, all `loaded` with zero counts, and the production tiles say `not generated yet`. The same from the command line: `openpnid new /home/me/projects/dry --code 15P-DRY --name "Drying demo" --client "Demo client"`, then `openpnid init` inside the folder.

## 2. The units (BFD model)

Press **Edit** on the *BFD* tile. The page lists four sections, each with a count: *Cells*, *Units*, *Battery limits*, *BFD streams*. Open each and press **+ New**, fill the form, **Save**.

| Section | Fields |
|---|---|
| Cells | `code` `30`, `name` `Drying` |
| Units | `cell` `30 — Drying`, `code` `010`, `name` `Feed`; then `020`, `Evaporation`. Leave `in_bfd` on |
| Battery limits | `BL-RAW` "Raw material", kind `process`, direction `in`; `BL-PROD` "Product", `process`, `out`; `BL-VAP` "Vapour", `process`, `out` |
| BFD streams | `1` "Raw material", kind `process`, from `BL-RAW`, to `30010 — Feed`; `2` "Feed to evaporation", from `30010` to `30020`; `3` "Product" from `30020` to `BL-PROD`; `4` "Vapour" from `30020` to `BL-VAP` |

The banner reads `Changed since the last load: bfd`. Press its **Load** button: you stay on the page and a green box on top reads `Load BFD model: OK — Loaded BFD: 1 cells, 2 units, 3 terminals, 4 streams`.

## 3. The equipment and the tagged items (PFD model)

**Edit** on the *PFD* tile. First *Utilities* › **+ New**: `code` `STEAM`, `name` `Steam 6 bar`, `uom` `kg/h`, **Save**.

Then *Equipment (PFD blocks)* › **+ New**: `unit` `30010 — Feed`, `equipment name` `Feed tank`, **Save and Load**. The form reopens and the box on top says `Loaded PFD: 1 utilities, 1 equipment — New equipment ids (written back to the model file): 1 Feed tank`. Again **+ New**: `unit` `30020 — Evaporation`, name `Evaporator`, **Save and Load**: id `2`.

Now the items of the feed tank. In the form of the equipment press **Its tagged items (0) →** (or, on the PFD page, choose `#1 Feed tank` in the box *Tagged items* and press **Open**), then **+ New**. Step 1 is the class, picked in the tree; step 2 is the form.

**The tank first**, because the instruments will sit on it. Class *vessels › TK*, `item name` `Feed tank`. The table **components** already holds the two nozzles a tank must have, `N1` inlet and `N2` outlet. Add three rows with **+ row**:

| name | kind | role (pick it in the list) | direction | description |
|---|---|---|---|---|
| `N3` | nozzle | `level_switch_high` — *High level switch nozzle* | | |
| `N4` | nozzle | `temperature_probe` — *Temperature probe nozzle* | | |
| `N5` | nozzle | `inlet` — *Inlet* | in | `Heating steam` |

**Save and Load**: `New tags assigned: 30010TK001`. The role says what a nozzle is for, and that decides what it can carry: `N3` and `N4` are **taps** — an instrument is mounted on them, no line ever starts there — while `N1`, `N2` and `N5` are main nozzles, the ends of lines.

Go back to the list of the items and add the others, **Save** on each:

| Class (pick it in the tree) | `item name` | Other fields |
|---|---|---|
| *machines › pumps › PU* | `Feed pump` | |
| *electrical › MO* | `Feed pump motor` | `drives` = `Feed pump` |
| *valves › automatic on/off valves › XV* | `Feed valve` | |
| *valves › control valves › TV* | `Heating valve` | |
| *instruments › level › LS* | `High level feed tank` | in the attribute table, `switch_function` = `high` |
| *instruments › temperature › TT* | `Feed tank temperature` | |
| *control › LOOP* | `Feed tank temperature control` | `pv` = `Feed tank temperature`; `outputs` = `"Heating valve"` (with the double quotes) |

Each form opens with the standard components of its class already in the table (the two nozzles of a valve, the process connection and the signal of an instrument, the shaft and the power supply of the motor): leave them. For the evaporator: open the items of `#2 Evaporator`, **+ New**, class *heat transfer › evaporators › EV*, name `Evaporator`, **Save**. It comes with five nozzles: feed, concentrate, vapour, steam inlet, condensate outlet.

Press **Load** in the banner:

```
Loaded PFD: 1 utilities, 2 equipment, 9 sub_equipment, 1 loops
New tags assigned: 30010PU001, 30010MO001, 30010XV001, 30010TV001, 30010LS001, 30010TT001, 30010TIC001, 30020EV001
```

The loop took its letters from its sensor: a `TT` gives `TIC`. The motor is not *mounted* on the pump: the link between a machine and its driver is `drives` ([PFD model](help:pfd-model#the-drive-train)).

**Mount the two instruments.** Open the tank (`30010TK001`). The table of its components has a column **joined to**: `N1`, `N2` and `N5` offer **Connect** and **Mount**, `N3` and `N4` only **Mount**. Press **Mount** on `N3`: the page *Mount on 30010TK001:N3* lists what can go there — the two instruments, marked *to mount*, and the two valves. Press **mount here** on `30010LS001`. You are back on the tank: `30010LS001 mounted on 30010TK001:N3 — Load PFD model: OK`, and under the tag the form says `Carries: 30010LS001 High level feed tank on N3`. The same on `N4` with `30010TT001`. No line was made: a mounted object sits on its nozzle.

::: detail
**Why the quotes in `outputs`.** A line of `outputs` is `REF [range_low range_high] [direct|reverse] [note]`. Without quotes, `Heating valve` is read as the reference `Heating` plus the note `valve`, and the Load skips the loop with `ERROR: Feed tank temperature control: output 'Heating' — no such object (role, name or tag in the same equipment, or the tag of any object)`. With a tag you need no quotes (`30010TV001`), but the tag exists only after the first Load.

**An instrument left on nothing** is reported by Check: `1 object(s) made to be mounted are on nothing: 30010TT001 — field mounted_on of the item (a nozzle of an equipment) or a tap of a line (piping model)`. An instrument on a pipe goes on a **tap of the line** instead ([Piping and lines](help:piping#taps)).
:::

## 4. The PFD streams

*PFD model* › *PFD streams* › **+ New**, four times; `from` and `to` are equipment (`#1 — Feed tank (30010)`) or battery limits:

| number | stream name | fluid | from | to |
|---|---|---|---|---|
| `11` | Raw material to feed tank | Raw material | `BL-RAW` | `#1` |
| `12` | Feed to evaporator | Raw material | `#1` | `#2` |
| `13` | Product | Product | `#2` | `BL-PROD` |
| `14` | Vapour | Water vapour | `#2` | `BL-VAP` |

**Load**: `Loaded PFD: 1 utilities, 2 equipment, 9 sub_equipment, 1 loops, 2 mounted, 4 streams`. Open the **Tree**: cell 30, units 010 and 020, the two equipment and their items with the tags.

## 5. The balance

**Edit** on the *Balance* tile, then the links *Cases* and *Substances*: add the case `NOM` "Nominal" and the substances `WATER` "Water" and `SOLIDS` "Solids" (**+ New**, **Save**). Back on the **Balance** page, case `NOM`: fill the table *Stream values*, the table *Composition* and *Utility consumptions*, and press **Save**:

| Stream | mass_flow (kg/h) | temperature (°C) | x WATER | x SOLIDS | source |
|---|---|---|---|---|---|
| 11 | 100 | 20 | 0.6 | 0.4 | BOD |
| 12 | 100 | 60 | 0.6 | 0.4 | assumption |
| 13 | 50 | 70 | 0.2 | 0.8 | assumption |
| 14 | 50 | 70 | 1 | 0 | assumption |

In *Utility consumptions*: the row `#1 Feed tank`, `STEAM` `6`, and the row `#2 Evaporator`, `STEAM` `60`, both with source `assumption`. The balance is not computed by OpenPnID: you bring the numbers from your own calculation ([Balance](help:balance)). **Load**: `Loaded BAL: 1 cases, 2 substances, 8 stream_values, 8 compositions, 2 consumptions`.

## 6. Control: states, setpoints and alarms

**Edit** on the *Control* tile. Add, in this order:

1. *Plant states*: `RUN` "Running".
2. *Equipment × states*: equipment `#1 — Feed tank`, states `RUN`; and the same for `#2`.
3. *Setpoints* (`state` `RUN`): `30010PU001` value `1` uom `ONOFF`; `30010XV001` `1` `ONOFF`; `30010TIC001` `60` `°C`.
4. *Alarms* (`state` `RUN`): `30010TT001` type `H` value `70` `°C`; `30010TT001` type `HH` value `80` `°C`; `30010LS001` type `H` (a switch has no value). Leave `used` ticked. The state `* — every state` makes an alarm valid in all of them.

## 7. The interlock

*Interlocks* › **+ New**: `code` `IL-XV-FEED`, `target` `30010XV001 — Feed valve`, `kind` `interlock`, `logic`

```
NOT 30010LS001 AND NOT 30010TT001.HH
```

and the description "Close the feed valve on high level or very high temperature". **Save**. The terms are the high-level switch and the very-high temperature alarm; the feed valve may open only when neither is active ([Interlocks](help:interlocks) explains the notation). Press **Load** in the banner: `Loaded CTRL: 1 states, 2 equipment_states, 3 setpoints, 3 alarms, 1 interlocks`.

## 8. The lines (piping model)

On the dashboard, tab **Settings** › *Lines*: `master case` `NOM`, **Save** (the banner says `lines master_case: NOM`; the piping model is saved and loaded). Then **Edit** on the *Piping* tile. *Pipe classes from the library*: select `A1` and `B1`, **Copy into the project**, then **Load** in the banner: `Loaded PIPING: 2 pipe_classes`.

A line is made from a nozzle. Open the tank again (PFD model › `#1 Feed tank` › `30010TK001`) and press **Connect** on `N1`. The page *Connect 30010TK001:N1* shows the start on the left and, on the right, what an inlet can be fed by: the outlets that are still free and the incoming battery limits. Click **BL-RAW**. The line is made, the piping model is loaded and the **form of the line** opens:

```
line BL-RAW → 30010TK001:N1 created
Loaded PIPING: 2 pipe_classes, 1 lines
New line numbers (written back to the model file): 0001
```

Fill `service` `PROD`, `pipe_class` `A1`, `dn` `50`, `stream` `11` and press **Save and Load**. Then, under the field `inline`, press **+ in-line object…**: the window lists the valves that are on no line. **add in-line** on `30010XV001` (the menu **after…** says *at the end*): `30010XV001 added in-line, at the end of the line`. A valve does not end a line: tank, valve and battery limit are one line.

The other lines the same way — **Connect** on the nozzle, click the other end, complete the form, **Save and Load**:

| Start (Connect on) | Click | In the form of the line |
|---|---|---|
| `30010TK001:N2` (tank outlet) | `30010PU001` › `N1 suction` | `PROD`, `A1`, DN `50`, stream `12` |
| `30010PU001:N2` (pump discharge) | `30020EV001` › `N1 feed` | `PROD`, `A1`, DN `40`, stream `12` |
| `30020EV001:N2` (concentrate) | `BL-PROD` | service already `PROD`; `A1`, DN `40`, stream `13` |
| `30020EV001:N3` (vapour) | `BL-VAP` | service already `PV`; `A1`, DN `100`, stream `14` |

On the last two the message says `created (PROD)` and `created (PV)`: the role of the nozzle proposed the service.

**The steam.** A utility enters the plant through a battery limit of kind `utility`, its **header**. *BFD model* › *Battery limits* › **+ New**: `code` `BL-STM`, `name` `Steam header`, `kind` `utility`, `direction` `in`, `utility` `STEAM`, `service` `LS`; **Save and Load**. Now:

- **Connect** on `30010TK001:N5` (the heating steam nozzle) and click **BL-STM**: line `0006`, service `LS` proposed by the header. Set `pipe_class` `B1`, `dn` `25`, **Save and Load**, then **+ in-line object…** › `30010TV001`.
- **Connect** on `30020EV001:N4` (steam inlet) and click **BL-STM** again. Its button is grey: the header already feeds a line, so a **tee** is made.

```
tee 30010TEE001 inserted on line 0006; line 30010TEE001:N3 → 30020EV001:N4 created (LS)
```

The header now reaches the tee with line `0007`, line `0006` goes on from the tee to the tank, and the branch `0008` — which started with the pipe class of the line it leaves — goes to the evaporator. Set `dn` `25` on it. *Piping* › *Lines* shows the eight lines; `0002`, opened again, has `100 kg/h` and `60 °C` in orange for `NOM`: suggested by stream 12. The condensate outlet of the evaporator is still free: it is left as an exercise.

## 9. Signals and power

The transmitter and the switch send a signal to a PLC, the motor takes its power from an MCC. These **systems** are battery limits too: *BFD model* › *Battery limits* › **+ New** — `PLC-01` "Skid PLC", kind `control`, direction `bidir` — and `MCC-01` "Motor control centre", kind `electrical`, direction `out`; **Save and Load** on the second.

Open **Connections** in the header. The first line of the page names the systems; in the form **Connect**, `from` lists what is still free:

| from | to (type the channel after the colon) | service / type |
|---|---|---|
| `30010TT001:SG1` — Feed tank temperature · sensor_signal | `PLC-01:AI01` | `4-20mA` |
| `30010LS001:SG1` — High level feed tank · sensor_signal | `PLC-01:DI01` | `24 VDC` |
| `30010MO001:EL1` — Feed pump motor · power | `MCC-01:F01` | `400V 3ph` |

Each **Connect** answers `signal connection 30010TT001:SG1 → PLC-01:AI01 written to the control model (4-20mA) — Load the control model`. Press **Load** in the banner: `Loaded CTRL: 1 states, 2 equipment_states, 3 setpoints, 3 alarms, 1 interlocks, 3 connections`. More in [Connections](help:connections#signals-and-power).

## 10. The team (optional)

*Team* › *Users*: `fm` "Filippo Marcuzzi", initials `FM`, and `ab` "Anna Bianchi", `AB`. *RASCI matrix*: deliverable `pid`, R `fm`, A `fm`, C `ab`. **Load**: `Loaded TEAM: 2 users, 3 rasci`. The initials will sign the P&ID title block ([Team and projects](help:team-projects)).

## 11. Check

Press **Check** on the dashboard. The model is consistent:

```
  ! warn: terminal BL-STM is not connected
  ! warn: 2 object(s) commanded by a loop or an interlock without a control signal (they miss from the I/O list): 30010TV001, 30010XV001 — add the component control_signal (on the object, or on the motor / drive that moves it), then connect it
  ! warn: 1 motor(s) started direct on line without a start command (their machine has ON/OFF setpoints; it misses from the I/O list): 30010MO001 — add the component control_signal to the motor, then connect it to the PLC
  ! warn: 8 balance value(s) are assumptions
  ! warn: 3 interlockable object(s) without any interlock (30010PU001, 30010TIC001, 30010TV001) — see view v_interlock_missing
  ! warn: 8 line(s) with missing data (0001: design_pressure design_temperature; 0002: design_pressure design_temperature; 0003: design_pressure design_temperature) — see view v_line_missing
OK — warnings only
```

These are the honest remaining work:

- `BL-STM is not connected` speaks of the **block flow diagram**: no BFD stream uses the steam header (its lines are there). Add a BFD stream of kind `utility` from `BL-STM` to each unit if you want the steam on the block diagram, or leave the warning.
- the control valve of the loop and the valve of the interlock have no `control_signal` yet, so their outputs would be missing from the I/O list: give each the component (*+ component* in the form, role `control_signal`) and connect it to a channel of the PLC (`PLC-01:AO01`, `PLC-01:DO01`) as in step 9;
- the motor of the pump is fed from the MCC and the pump is switched on and off in the states, but nothing starts it: give the motor its `control_signal` too and connect it to a digital output (`PLC-01:DO02`);
- the assumptions are to be replaced by real values;
- three objects could have an interlock;
- the lines have no design pressure and temperature yet: type them in the form of each line, or look at the view `v_line_missing`.

Open **Views** › `v_loop` to see the loop (`30010TIC001`, pv `30010TT001`, output `30010TV001`, 0–100 % direct), and `v_cause_effect` for the two causes of the interlock. Check reads the database, so it knows nothing about an edit you have not loaded.

## 12. Generate

In the second row of the dashboard. A button that rewrites a drawing first asks you to close it in draw.io; a command that takes time shows a bar on top of the page ([Dashboard](help:dashboard#a-command-that-takes-long-the-status-bar)).

| Tile | Press | The output shows |
|---|---|---|
| P&ID | **Generate** | `Written: 03_schematics/pid/15P-DRY-PID-001.drawio — 4 page(s), layout kept for 0 objects, 10 placed automatically` and `0 tap(s) of the lines and 2 mounted object(s) joined to what carries them` |
| Lists | **Equipment** | the nine items and `Written: 04_lists/equipment_list/15P-DRY-EL-001.ods` |
| Lists | **Datasheets** | `Written: 04_lists/datasheets/15P-DRY-DS-001.ods — 9 datasheet(s): …` |
| Lists | **I/O** | the two signals, the power connection, `Written: 04_lists/io_list/15P-DRY-IO-001.ods` |
| Lists | **Nozzles** | every nozzle with its line, `Written: 04_lists/nozzle_list/15P-DRY-NL-001.ods` |
| Lists | **Streams** | the table of the case (below) and `Written: 04_lists/stream_list/15P-DRY-STR-001.ods` |
| Lists | **Utilities** | the steam (below) and `Written: 04_lists/utility_list/15P-DRY-UTL-001.ods` |
| Lists | **Lines** | the eight lines (below) and `Written: 04_lists/line_list/15P-DRY-LL-001.ods` |
| Interlocks | **Generate** | the interlock, `Written: 04_lists/interlock_list/15P-DRY-CE-001.ods` and `Written: 03_schematics/ctrl/15P-DRY-IL-001.drawio — 1 page(s), layout kept for 0 objects, 4 placed automatically` |
| Lists | **Export** | `Written: 04_lists/db_export/15P-DRY-DB-001.ods` |
| Gantt | **Generate** | `Written: 00_management/gantt/15P-DRY-PDP-gantt.xml — 143 tasks, <start> -> <end>` |

The stream list of the case, the utilities and the lines:

```
No.    Stream                       from           to               mass_flow temperature     x_WATER    x_SOLIDS
                                                                         kg/h          °C       kg/kg       kg/kg
11     Raw material to feed tank    BL-RAW         #1 Feed tank           100          20       0.600       0.400
12     Feed to evaporator           #1 Feed tank   #2 Evaporator         100*         60*      0.600*      0.400*
13     Product                      #2 Evaporator  BL-PROD                50*         70*      0.200*      0.800*
14     Vapour                       #2 Evaporator  BL-VAP                 50*         70*      1.000*      0.000*

Utility    uom            NOM    SIZING  case
STEAM      kg/h          66.0      66.0  NOM
                          6.0            #1 30010 Feed tank  (assumption)
                         60.0            #2 30020 Evaporator  (assumption)

Line   Network  Service    DN Class  From                 To                         kg/h      °C     bar  Name
0001   0001     PROD       50 A1     BL-RAW               30010TK001:N1               100      20       -  DN50-PROD-0001-A1
0002   0002     PROD       50 A1     30010TK001:N2        30010PU001:N1               100      60       -  DN50-PROD-0002-A1
0003   0003     PROD       40 A1     30010PU001:N2        30020EV001:N1               100      60       -  DN40-PROD-0003-A1
0004   0004     PROD       40 A1     30020EV001:N2        BL-PROD                      50      70       -  DN40-PROD-0004-A1
0005   0005     PV        100 A1     30020EV001:N3        BL-VAP                       50      70       -  DN100-PV-0005-A1
0006   0006     LS         25 B1     30010TEE001:N2       30010TK001:N5                 -       -       -  DN25-LS-0006-B1
0007   0006     LS         25 B1     BL-STM               30010TEE001:N1                -       -       -  DN25-LS-0007-B1
0008   0006     LS         25 B1     30010TEE001:N3       30020EV001:N4                 -       -       -  DN25-LS-0008-B1
```

The three steam lines are one **network**, `0006`: what a tee joins belongs together. They have no flow yet: give line `0008` the `utility` `STEAM` in its form and the Load suggests the consumption of the evaporator ([Piping and lines](help:piping#where-the-values-come-from)).

If draw.io desktop is not installed, each drawing generation adds `Export skipped: draw.io desktop executable not found: …`; the `.drawio` files are complete anyway, and the dashboard cannot show their picture ([Installation](help:installation#draw-io-desktop)). A BFD or PFD drawing needs a `diagrams` entry in the model ([Drawings](help:drawings)); we leave them out here.

## 13. Look at the results

- **Open** on the *P&ID* tile shows the drawing, page 1 and then the other pages below it (the pictures need draw.io desktop). `15P-DRY-PID-001` has four pages: `30010 Feed tank`, `30020 Evaporator` (one sheet per equipment: [Sheets](help:pid#sheets) groups them when you want), `LEGEND` and `LINE LIST`. On the first: the tank with the level switch and the temperature transmitter joined to it, the pump and its motor, the feed valve on line `0001`, the heating valve on the steam line, the tee, the loop `TIC 001` with its two dashed signal lines, and lines `0003` and `0008`, which go to the other unit, ending on off-page connectors. In the title block, CREATED BY reads `FM`. To arrange it, open the `.drawio` file in draw.io desktop: see [P&ID](help:pid).
- Open the `.ods` files with LibreOffice Calc: `15P-DRY-EL-001.ods` (sheets `Items`, `Groups`), `15P-DRY-DS-001.ods` (`Index` and one sheet per item), `15P-DRY-IO-001.ods` (`IO`, `Power`, `Cables`), `15P-DRY-NL-001.ods` (`Nozzles`), `15P-DRY-STR-001.ods` (`NOM`, `Closure`), `15P-DRY-UTL-001.ods` (`Sizing`, `NOM`), `15P-DRY-LL-001.ods` (`Lines`, `Cases`, `Networks`), `15P-DRY-CE-001.ods` (`Interlocks`, `Cause-effect`, `C&E list`, `Truth`). Where each file is and how to read it: [Lists](help:lists).
- The **Views** page, filtered with the boxes under the column titles, answers questions that the files do not: `v_alarm_matrix` shows `30010TT001` with H 70 and HH 80; `v_nozzle_unconnected` the nozzles still free; `v_mounted` what sits on what.
- `openpnid verify` rebuilds the database from the model files in a temporary folder and compares: `verify: OK — a database rebuilt from the model files has the same 10 tags, 2 equipment ids and 8 line numbers`. The files are the project; the database can always be made again.

::: example
**Change one thing and regenerate**

1. Arrange the P&ID page `30010 Feed tank` in draw.io: drag the tank to the middle, the pump to its right. Save and **close** draw.io.
2. The client wants the very-high temperature at 85 °C. **Control model** › *Alarms* › open the row `30010TT001` / `RUN` / `HH` (the ✎ at its end), value `85`, **Save**. On the dashboard the *Control* tile turns orange (`changed, to be loaded`) and the *P&ID* and *Interlocks* tiles get a red dot (`older than the models: regenerate`); the audit line reads `edit alarms 30010TT001/RUN/HH`.
3. Press **Generate** on the *Interlocks* tile. It loads the control model first — the output begins with `== Load control model` — then: `Updated: 03_schematics/ctrl/15P-DRY-IL-001.drawio — 1 page(s), layout kept for 4 objects, 0 placed automatically`.
4. Press **Generate** on the *P&ID* tile: `Updated: … — 4 page(s), layout kept for 10 objects, 0 placed automatically`. The tank and the pump stay where you put them; the alarm itself is not drawn on the P&ID.
5. **Check**: still `OK — warnings only`, the same four warnings.
6. **Views** › `v_alarm_matrix`: HH `85.0`.
7. Scroll to **4 · History**, type `alarm HH 85 and P&ID layout` and press **Take a snapshot**: `History started: git repository in … (on this computer, outside the project folder)`, then `Snapshot 587bf94: alarm HH 85 and P&ID layout (49 files)` (your code will differ). From now on `openpnid snapshot --diff` tells what changed since, and `openpnid snapshot --restore <code> <file>` brings a file back.

That is the whole cycle: **edit, Check, Generate** — Generate loads what you changed — and a snapshot when a step is done. Never edit the database; never keep a correction only in a drawing or a list.
:::

## Where to go next

- Connect the condensate of the evaporator: a second utility header `BL-COND` (direction `out`, service `SC`) and **Connect** on `30020EV001:N5`.
- Put a pressure gauge on the pump discharge: a `PI` item, then in the form of line `0003` **+ tap with an object…** ([Piping and lines](help:piping#taps)).
- Add a second feed line by defining the tank, pump and valves once as a [typical](help:typicals) and using it twice.
- Add the interlocks that protect the pump and its motor ([Interlocks](help:interlocks)).
- Keep a good typical in the [blueprint](help:blueprints) library for the next project.
- Make the RFQ package of the pump: `openpnid rfq --tag 30010PU001` ([Lists](help:lists#datasheets-as-a-text-document-and-the-rfq-package)).
- When something goes wrong, [Troubleshooting](help:troubleshooting) explains the messages.
- See a larger plant built the same way: the folder `examples/evaporator` of the program has a script that builds a whole forced-recirculation evaporator — two units, three loops, interlocks, balance, lines, signals, the P&ID, the lists, datasheets and requests for quotation — through the operations (`python3 examples/evaporator/build_evaporator.py <folder>`); its README walks through what it does.
