---
title: Concepts
summary: Model files, database and drawings; the levels; tags; attribute status; behaviours; what Load and Check do; the safety net.
group: Start here
---

This chapter explains the words the rest of the help uses. You do not need to learn it before you start: the [Quick start](help:quick-start) is enough for the first project. Come back here when a word is unclear or when you want to know exactly what happens when you press **Load**. What every action sets off, and why, is in [How OpenPnID behaves](help:how-it-behaves).

::: quick
**Five things to remember**

1. You edit **model files** (plain JSON) through the dashboard forms. They hold all the data.
2. **Load** reads a model file and rebuilds that part of the **database**. You never edit the database.
3. Drawings (**.drawio**) hold the *layout* only; the content comes from the database, and your manual layout is kept when a drawing is regenerated.
4. Every tagged item gets a **tag** such as `30010TK001` at its first Load. Tag numbers are never reused, even after you delete the item.
5. **Check** reports *errors* (fix them) and *warnings* (something is still incomplete). Every save from the dashboard keeps a `.bak` copy and is refused if the file changed meanwhile.
:::

## Model files, database, drawings

Three kinds of things live in a project folder, and each has one owner.

| What | Where | Who writes it | What it owns |
|---|---|---|---|
| **Model files** | `03_schematics/bfd/bfd_model.json`, `03_schematics/pfd/pfd_model.json`, `02_calculations/balances/balance_model.json`, `03_schematics/ctrl/ctrl_model.json`, `03_schematics/pid/piping_model.json`, `00_management/team_model.json` | You: the dashboard forms, the raw JSON editor, or any text editor | The data: cells, units, equipment, tagged items, attributes, streams, recorded balance, control model, pipe classes and lines, team |
| **Database** | a SQLite file in the data folder of each computer | Only the toolchain, at **Load** | A local copy of the model files, rebuilt from them; it decides the tags, ids and line numbers and the Load writes them into the files |
| **Drawings** | `.drawio` files in `03_schematics/bfd`, `pfd`, `pid`, `ctrl` | The toolchain creates and updates them; you arrange them in draw.io | The layout: positions, waypoints, labels you moved |

The default paths can be changed with `toolchain.models.<key>` in `project.json`. Lists and documents (`.ods` workbooks, the Gantt) are generated from the database and are not edited.

The flow goes in one direction:

```
model files  --Load-->  database  --Generate-->  drawings, lists, Gantt
```

When you change something, edit the model file, press **Load**, then **Generate** what you need. Nothing flows backwards, with two exceptions: when the PFD is loaded, the ids assigned to new equipment are written back into `pfd_model.json`; when the piping is loaded, the numbers of new lines and the values suggested by the balance are written back into `piping_model.json`.

::: warning
The database decides the identities — the **tag** of every item, the **id** of every equipment, the **number** of every line — and the Load writes each decision into the model file (`tag`, `tags`, `id`, `number`), together with what was retired (`retired`, `retired_lines`) and the counters (`tag_counters`, `line_next`: numbers used by objects that are not in the file never come back), the way KiCad writes the references into the schematic. So the files are complete: the database is a local copy that every computer builds from them with the same tags, and deleting it loses nothing (`openpnid verify` proves it on a copy of the folder). See [One project on two computers](help:team-projects).
:::

## The levels

The data is split into levels. Each level has its own model file, its own tile on the [Dashboard](help:dashboard) and its own Load. The file says which level it is with a `"level"` key.

| Level | File | Content | Chapter |
|---|---|---|---|
| **BFD** | `bfd_model.json` | Cells, units, battery limits, streams between units | [BFD model](help:bfd-model) |
| **PFD** | `pfd_model.json` | Equipment, tagged items with attributes and components, typicals, PFD streams, utilities, catalog models | [PFD model](help:pfd-model), [Typicals](help:typicals) |
| **BAL** | `balance_model.json` | Operating cases, properties, substances, recorded stream values and compositions, utility consumptions | [Balance](help:balance) |
| **CTRL** | `ctrl_model.json` | Plant states, setpoints, alarms, thresholds, interlocks, behaviour overrides | [Control](help:control), [Interlocks](help:interlocks) |
| **PIPING** | `piping_model.json` | Pipe classes, project line services, lines from nozzle to nozzle with their values per case | [Piping and lines](help:piping) |
| **TEAM** | `team_model.json` | Users and the RASCI matrix of the deliverables | [Team](help:team-projects) |

Load them in this order: BFD, PFD, Balance, Control, Piping, Team. Balance and Control refer to things defined in the PFD (equipment ids, tags), so the PFD must be loaded first; Piping refers to the nozzles of the PFD, the cases and consumptions of the balance, so it comes after both. BFD and PFD are independent of each other: nothing checks that the equipment of the PFD "fits" the BFD units, except that the unit of an equipment must exist.

## The chain

OpenPnID follows the chain of documents of a process design, all made from one description of the plant: BOD (the basis of design, your input) → **BFD** → **PFD** → **P&ID** → **lists** → **datasheets and requests for quotation**. It generates:

| From | What |
|---|---|
| BFD and PFD models | the BFD and PFD drawings ([Drawings](help:drawings)) |
| PFD, control and piping models | the **P&ID**: symbols, nozzles, mounted instruments, the lines with their in-line objects and taps, loops and signal lines, legend and line list pages ([P&ID](help:pid)); the same P&ID as a **DEXPI** file ([DEXPI](help:dexpi)) |
| PFD model | the equipment list, the datasheets and the RFQ packages, the nozzle list |
| Balance | the stream list and the utility list |
| Piping model | the line list |
| Control model | the I/O list, the power list and the cable list; the interlock diagram, the cause and effect workbook |
| Team | the project Gantt |

They are all described in [Lists](help:lists). OpenPnID does not compute the balance, does not size equipment and does not make the 3D model.

## Tags

A **tag** is the identity of a tagged item (a tank, a pump, a valve, a probe, a loop). It is built from four parts, with no separators:

| Part | Digits or letters | Comes from | In `30010TK001` |
|---|---|---|---|
| Cell | 2 digits | the cell of the unit | `30` |
| Unit | 3 digits | the unit of the equipment | `010` |
| Letters | 2 to 6 capitals | the class code (`TK`, `PU`, `XV`, `LS`, `TT`...) | `TK` |
| Number | 3 digits | a counter per unit and class, starting at 1 | `001` |

So `30010TK001` is the first tank of unit 010 in cell 30. The database assigns the tag and the Load writes it into the item (`"tag": "30010TK001"` in `pfd_model.json`); you never type it.

::: detail
**Rules**

- The tag is **assigned at the first Load** of the item, in the order of the model file. Until then the item form says "assigned by the database at the next Load PFD model".
- **Numbers are never reused.** The counter of a unit and class only goes up. If you delete `30010XV001` and add a new valve, the new one is `30010XV002`. A deleted item is *retired*: it disappears from the Tree and from the lists, but its number stays taken. `tags --deleted` on the command line still lists retired tags.
- **Letters are the class code**, with two exceptions. A **loop** (class `LOOP`) takes its letters from the sensor it controls: a level transmitter gives `LIC`, a temperature transmitter `TIC`, a differential pressure transmitter `PDIC`. A calculated variable (`CALC`) and a loop on a calculated variable have their letters typed by hand in the field `letters` (`MOCALC`, `MOIC`).
- **Equipment has no tag.** An equipment (the PFD block, such as "Feed tank") has a numeric **id**, shown as `#1`. The id is assigned at the first Load, written back into the PFD file, and never reused. PFD streams connect equipment ids.
- **The tag follows the item.** Once loaded, an item carries its tag in the file: rename it or move it to another equipment and it keeps the tag. A tag is never changed by hand in the file (the Load refuses it). A change of **class** is a new item: a new tag, the old one retired, with a warning in the Load.
- **A deleted item that comes back is revived.** If you delete an item and later add one with the same class and name in the same equipment, it gets its old tag back.
- The field `tag_client` holds the client's own tag, if there is one. It is only a label; the 15P tag stays the key.
- The tag parser expects exactly 2 + 3 digits, so keep cell codes at 2 digits and unit codes at 3. Unit codes should also be **unique in the whole project**: BFD streams and PFD equipment name their unit by the 3-digit code alone.
:::

## Attribute status

Every attribute value (design pressure, flow, material...) carries a **status** that says how far you can trust it:

| Status | Meaning | Who sets it |
|---|---|---|
| `proposed` | Suggested, not validated. Values imported from a [blueprint](help:blueprints) are all `proposed`. | You (select it) or an import |
| `wip` | Entered by you, not final. This is the default. | The form, when you type a value |
| `confirmed` | Final. | **Only you, by hand**, in the status column. The software never sets it. |

If you change a `proposed` or `confirmed` value and leave its status as it was, the status goes back to `wip`. **Check** gives one warning per item that still has `proposed` values: "30010PU001: 1 proposed attribute(s) not validated: pump_type". On the command line, `tags --attrs` marks proposed values with `?` and wip values with `~`. The attribute table is described in the [PFD model](help:pfd-model) chapter.

## Behaviours

Every tagged item has a **behaviour**: what the automation expects from it. The behaviour sets which completeness checks apply and which lists the item appears in. It is chosen by the class (you can override it per item in the field `behaviour`).

| Behaviour | Typical classes | What it gets |
|---|---|---|
| **passive** | `TK`, `EV`, `HE`, `HV`, `CV`, `PSV`... | Nothing: P&ID symbol, datasheet |
| **active** | `PU`, `AG`, `XV`, `TV`, `HT`... | An ON/OFF or command setpoint per plant state; I/O signals; can be the output of a loop and the target of an interlock |
| **probe** | `TT`, `PT`, `LT`, `FT`, `AT`... | Alarms LL, L, H, HH and thresholds per plant state; can be the process variable of a loop |
| **switch** | `LS`, `PS`, `TS`, `FS`, `PDS`, `ZS` | A digital sensor. The attribute `switch_function` says what it detects; its trip value is an alarm or a threshold; it is a term of the interlocks. See [Switches](help:switches) |
| **loop** | `LOOP` | One control loop: setpoint and mode per state, a process variable (pv) and one or more outputs. See [Control](help:control) |
| **calc** | `CALC` | A calculated variable ("soft sensor"): like a probe, with no hardware |
| **drive** | `MO`, `VSD` | A motor or variable speed drive. It serves a machine (field `drives`); the command and the interlocks belong to the machine |

The complete list of flags is in [Behaviours](help:ref-behaviours); the class defaults are in [Classes](help:ref-classes).

**Drawn or not.** An item is drawn in the P&ID when its behaviour shows it there and its field **drawn** (the box in its form, ticked by default) is ticked. Untick it for an object that belongs to the lists but not to the drawing — the instruments of a vendor's skid, a spare, an instrument there is no room to draw: it stays in the database, the equipment list, the I/O list, the RFQ, the Check, and it can still be mounted on a nozzle or a line (the lists say where it is); the Generate does not draw it and does not put it in the parking. Parked means *still to place*; not drawn means *a choice*. A project made only for the lists does not need it: its goal leaves the drawing out altogether.

## What Load and Check do

**Load** (the button on a tile, or `load FILE --prune` on the command line) reads one model file and updates the database:

- New records are inserted, existing ones updated. New equipment gets its id; new tagged items get their tags.
- The dashboard always loads with `--prune`: the file is taken as the *complete* content of its level. Records that are no longer in the file are removed from the database. Tagged items and equipment are only *retired* (soft delete), so their numbers stay taken; streams, unused terminals and unused units are removed.
- It prints a summary ("Loaded PFD: 1 equipment, 7 sub_equipment, 1 loops"), the new ids and tags, and warnings. The output appears in the **Last action** box of the dashboard.
- If a record of the file is wrong (an unknown tag, a wrong class, a loop whose pv is not a sensor, a stream value on an unknown property, a RASCI row with an unknown user...), that **record is skipped** and the rest of the file is loaded. This holds for every model: in the balance a record is a case, a property, a substance, one stream with all its cases, or the consumptions of one equipment; in the team model a user or a RASCI row. The output ends with `SKIPPED — n record(s) with errors were NOT loaded (the database keeps their previous version); everything else is loaded:` and one `ERROR:` line per record; the exit code is 2 and the tile stays orange. A skipped record keeps what the database had for it (an existing item is not retired, an existing alarm is not removed): fix the file and load again. Only an error of the whole file (a model that is not a level, a missing unit of the BFD, a broken JSON) stops the load with "Nothing was written to the database." Loading is always safe to repeat.

**Check** (the button on the dashboard, or `check`) reads the database, not the files, and looks for inconsistencies. Each line starts with `!`. Lines that start with `! warn:` are **warnings**: the project is incomplete or doubtful but nothing is broken. Other lines are **errors**: they must be fixed. The result says "OK" if there are no errors (even with warnings) and "FAILED" otherwise; on the command line the exit code is 1 only for errors. Check always runs on what was last *loaded*: the **Check** button of the dashboard first loads the models changed since their last Load (as every button does); `openpnid check` in a terminal does not, so load first there.

## The safety net

You can edit with confidence because the dashboard protects the model files.

- **`.bak`**: before every save from the dashboard, the previous version of the file is copied to `<file>.bak` (for instance `pfd_model.json.bak`). Only one previous version is kept. To undo a mistake, copy the `.bak` over the file.
- **`_meta`**: every model file saved from the dashboard carries a `_meta` block with `version` (counts the saves), `modified_by` and `modified_at`. The user is the one chosen in the [dashboard header](help:dashboard#the-header).
- **Audit log**: every save also appends a line (time, user, file, version, what changed) to `00_management/audit.jsonl`.
- **Snapshots**: the whole project folder, saved with a message whenever you decide (or before every Load), to compare and to bring a file back ([Dashboard](help:dashboard#history-snapshots)).
- **Deleted objects**: an equipment or an item deleted from the dashboard is kept in the PFD model file and can be restored with what named it ([PFD model](help:pfd-model#deleting-renaming-and-retiring)).
- **`openpnid verify`** rebuilds the database from the model files in a temporary folder and compares tags, equipment ids and line numbers with yours: the proof that the files are the whole project.
- **Optimistic lock**: every form carries a fingerprint of the file it was built from. If the file changed before you press **Save** (another browser tab, another user, a command-line write, or a Load of the PFD that wrote back new ids), the save is refused with "...changed since this page was opened (last saved by ... at ...): nothing saved — reload the page and redo the change". Reload the page and make the change again.

::: detail
**Details of the lock**

- It protects saves made from the dashboard. A text editor or a script can still overwrite a file; the next dashboard save will then notice the change.
- The raw JSON editor and the Balance page use the same lock.
- A refused save returns the page "Not saved" with a *back* button; nothing is written, not even a `.bak`.
- The "changed, to be loaded" state of a tile is a fact of the project, not of the running dashboard: every complete Load records a fingerprint of the file it read; see [Dashboard](help:dashboard#model-tiles).
:::

::: example
**Follow one change from the form to the database**

You add a level switch to the feed tank.

1. **PFD model** → pick "Feed tank" in *Tagged items* → **Open** → **+ New**. Choose the class *instruments › level › LS*, name it "High level", **Save**.
2. The file `pfd_model.json` is written (`_meta.version` goes up, `pfd_model.json.bak` is the previous version, a line is added to `audit.jsonl`). A banner appears on every page: "Changed since the last load: pfd".
3. On the **Dashboard** the PFD tile shows "changed, to be loaded". Press **Load** on it (or in the banner, on the page where you are). The output says "OK" and lists "New tags assigned: 30010LS001".
4. Press **Check**. Among the warnings: "30010LS001: switch without switch_function (what it detects: high, high-high, low, low-low)".
5. Edit the item again, set the attribute `switch_function` to `high`, **Save and Load**, **Check** again: the warning is gone.

The file now holds `"tag": "30010LS001"` on the item: the tag will not change if you later rename the item, and it will never be given to another item.
:::

## The words

| Word | Meaning |
|---|---|
| **Cell**, **unit** | The two levels of the plant structure: a cell (2 digits) is a line or an area, a unit (3 digits) a block of the BFD. Together they open every tag: `30010` |
| **Equipment** | A block of the PFD ("Feed tank", "Evaporator train 1"): a group of tagged items with an id (`#1`), no tag |
| **Tagged item** | One object with a tag: a tank, a pump, a motor, a valve, an instrument, a loop. In the database: `sub_equipment` |
| **Class** | What an item is, by a code that never changes: `TK`, `PU`, `XV`, `TT`… ([Tags and classes](help:tags-and-classes)) |
| **Component** | A part of an item that has no tag: a nozzle, a shaft, an electrical or signal connection ([PFD model](help:pfd-model#components)) |
| **Nozzle** | A component where fluid passes. A *main* nozzle is the end of a line; a *tap* (thermowell, pressure tap, level probe nozzle) carries one mounted object and never a line |
| **Line** | A pipe from one end to another — a nozzle, a battery limit, a tee — with one number, one DN, one class ([Piping and lines](help:piping)) |
| **In-line object** | A valve or an in-line instrument crossed by a line: it does not end the line |
| **Tap of a line** | A small nozzle on the pipe for one instrument, a drain valve, a vent, a cap |
| **Mounted** | An object bolted on a nozzle or on a tap, with no line between: a transmitter on its nozzle, a bottom valve on a tank outlet |
| **Tee**, **reducer**, **cap** | Fittings that are items (`TEE`, `RED`, `CAP`) because lines end at them; their data come from the line |
| **Battery limit** (terminal) | Where something crosses the border of the plant: a process stream, a utility **header**, or a **system** — a PLC, an MCC — that signals and power connect to |
| **Stream** | A flow of the BFD (between units) or of the PFD (between equipment): the balance is recorded on PFD streams |
| **Operating case** | One set of balance values: nominal, start-up, cleaning… |
| **Plant state** | A state of the automation (`RUN`, `CIP`…): setpoints, alarms and thresholds are per state |
| **Typical**, **instance** | A block of items defined once and used several times; each use is an instance and follows its master ([Typicals](help:typicals)) |
| **Blueprint** | A typical, an equipment or an item saved in a library to be imported in another project ([Blueprints](help:blueprints)) |
| **Load**, **Check**, **Generate** | Read a model file into the database; look for inconsistencies in the database; produce drawings and lists from the database |
