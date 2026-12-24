---
title: Blueprints
summary: Take a typical, a plain equipment or one item out of a project, keep it in a library as a .p15bp file and import it into another project — as a typical or as a plain copy — with its attributes and control data; compare and update a typical against its blueprint.
group: Building the project
---

A **blueprint** is a [typical](help:typicals), a plain equipment or a single tagged item detached from its project: the structure of the block (classes, roles, names), its components, its attributes, the control data written per role and the lines between its own nozzles. You make it once, keep it in a library on your computer and import it into the next project instead of drawing the same tank, pump and instruments again. It is a file with the extension `.p15bp`; its **kind** (`typical`, `equipment`, `item`) says what it was made from, and any kind can be imported either way. Importing does not touch the database: it writes the model files, then you load them as usual (the only exception: an import *as equipment* loads the PFD at once to give the new objects their tags).

::: quick
**Do this**

1. **Export.** In the project that has it: **Blueprints** page › *Typicals of this project* › **Export to the library**; or *Plain equipment* › **Export the equipment as a blueprint** (the equipment stays as it is), or *One tagged item* › **Export the item as a blueprint**. A plain equipment can also become a typical first (**Typicalize**).
2. **Import.** In the other project: **Blueprints** page › *Library* › choose the layers › **Import** (a new typical; use the field *as* when the code is already used), or **Import as equipment** in a unit (a plain copy, data expanded, nothing follows the blueprint afterwards), or **Add to it** (the objects go into an existing plain equipment).
3. In the new project, define the **plant states** before you import the control layer: control rows in a state that does not exist are dropped.
4. **Add the instances** in the PFD model: an equipment with `typical` = the code and `n` = 1, 2…
5. **Load** the PFD model, then the control model. **Check**.
6. Open the imported values and **confirm** them by hand: the import marks every attribute `proposed`.
:::

## What a blueprint holds

A blueprint holds what the **master** of the typical owns. The instances are not in it.

| Layer | What it carries |
|---|---|
| `structure` | the tagged items: class, role, name (with `{n}`), service, behaviour, optional, drives, loop letters, `pv` and `outputs` of the loops, the ports of the typical |
| `components` | the components of each item (name, role) |
| `attrs` | the attributes of the items and of the components, with value, unit, source and range |
| `ctrl` | the control rows written per role: equipment states, setpoints, alarms, thresholds and interlocks |

It carries **no** tags, units, streams, balance values or instances: those belong to the project. The P&ID page of the typical is not part of the blueprint yet; it is planned.

The file is a zip with `blueprint.json` (the structure, with code, name, description, version, a hash, the date, the origin project and the version of the catalogs), `ctrl.json` (the control rows), `lines.json` (its lines), `layout.json` (the layout of its TYP page in the P&ID, when there is one — see [P&ID](help:pid)) and `README.md` (a table of the objects, to read without OpenPnID). The **version** is the date of the export (`2026.11.04`). When its objects use roles of your **library** or of the **project** (not of the standard catalog), `blueprint.json` carries them too (`roles`); the import writes into the roles of the receiving project those it does not know yet, and says so — what it knows already is not touched ([PFD model](help:pfd-model#nozzles)).

## The library

The library is a set of folders. `OpenPnID` looks for `*.p15bp` files in:

| Folder | How it is set |
|---|---|
| `blueprints` in the data folder of the user (`~/.local/share/openpnid/blueprints` on Linux; Windows and macOS: see [Files](help:ref-files)) | always |
| the folders in `toolchain.blueprints` | the list `"blueprints": ["/path/one", "/path/two"]` in the `toolchain` section of `project.json` |
| the folders in `OPENPNID_BLUEPRINTS` | an environment variable, several folders separated by `:` (`;` on Windows) |

Put a folder on the network and list it in every project to share the library with the team ([Team projects](help:team-projects)). A file that is not a valid blueprint is skipped without a message. An export always goes to the first folder, the one of the user, unless you give a file on the command line.

## Make a typical

Export needs a typical. If you have the items in a plain equipment, the page *Make a typical out of a plain equipment* does it for you: choose the equipment, write the **code** (capital letters, digits and `_`: `FEED_TANK`) and press **Typicalize** (`openpnid typicalize ID --code CODE [--name NAME]`).

What it does:

- the items of the equipment move into the typical; the equipment stays and becomes **instance 1**;
- a role is proposed from the class: `tk`, `pu`, `xv`, `ls`, `ls_2`… (rename them in the PFD model);
- `drives`, `pv` and `outputs` written as a name or a tag become the role;
- in the control model the rows whose object is one of these items change from the tag to `CODE.role` (`FEED_TANK.pu`), and the references to the other items of the typical in their logic too;
- the tags do not change: load the PFD model and the same tags are kept.

The names are kept. A name without `{n}` gives `{role}: name '{name}' has no '{n}' — every instance will have the same object name`: write `Feed tank {n}` in the PFD model if you want the instances to have different names. A row of **another** object that refers to an item of the new typical by its real tag stays as it is, and the warning says `{n} control row(s) of other objects refer to objects of the new typical by real tag (kept; interlock terms accept them, loops and cascades do not)`.

| Message | What to do |
|---|---|
| `equipment id {id} not in pfd_model.json` | choose an equipment that is in the file; save the PFD model first |
| `equipment #{id} is already an instance of {typical}` | it is a typical already |
| `equipment #{id} has no tagged items` | add the items first |
| `typical '{code}' already exists` | use another code |
| `typical code '{code}': UPPERCASE letters, digits and _` | correct the code |

## Export

The page lists the typicals of the project with their code, name, number of instances and **origin** (the blueprint it came from, if any). **Export to the library** writes `<code>.p15bp` in the library. If the file exists, tick *overwrite* before pressing the button (`--force` on the command line).

**From a plain equipment or one item**. *Plain equipment* › choose the equipment, give the blueprint a code › **Export the equipment as a blueprint**: its objects get roles proposed by class (`tk`, `pu`, `pu_2`…, as Typicalize does), the references between them (`pv`, `drives`, outputs), their setpoints, alarms, thresholds and interlocks and the lines between their own nozzles are written as `CODE.role`; the equipment itself is not changed (unlike Typicalize). A same-as copy inside it is written with the master's data as its own. *One tagged item* › tag and code › **Export the item as a blueprint**: a one-object blueprint with its attributes, components and control rows; a loop's pv and outputs, a drive's machine and the rows of other objects are left out and listed as external. On the command line: `openpnid blueprint export CODE --equipment ID` and `openpnid blueprint export CODE --item TAG`.

Export reads the **model files**, not the database. Save the forms first; there is no need to load. The control rows that go in are the ones whose object or target is `CODE.role`. A row that points outside the typical, for instance an interlock with the real tag of another unit in its logic, is exported and written in the list *External references (to connect after import)* of the README. The command line has `openpnid blueprint export CODE [--out FILE] [--force]` and `openpnid blueprint list`.

| Message | What to do |
|---|---|
| `typical '{code}' not in pfd_model.json — a plain equipment becomes a typical with: openpnid typicalize <id> --code {code}` | the code is not a typical of the file |
| `{file} exists — use --force to overwrite` | tick *overwrite*, or use another code |

## Import

The *Library* table shows code, name, version, number of objects and the project it comes from, with one **Import** button per row. Next to the button:

- **as**: the code of the new typical. Empty means the code of the blueprint. Use it when the project has a typical with that code: an existing typical is never overwritten (`typical '{code}' already exists in pfd_model.json — import it with another code: --as CODE`).
- **layers**: five boxes, all ticked. *Every layer needs the ones below it*: `structure`, then `components`, then `attrs`, then `ctrl`, then `lines` (the typical's lines of the piping model). If you tick only `attrs`, you also get `structure` and `components`. On the command line `--layers structure,components,attrs,ctrl,lines`.

**Before anything is written**, every import of the dashboard shows what will arrive: a table of the objects — class, role, **name** and **description** — and where they go (the typical code, the unit, the equipment). Change a name or a description there and it is written so (as the assemblies of other plant tools, which are edited before they are placed); **Import** writes the model files, **Cancel** writes nothing. Attribute values arrive *proposed* as always. The command line imports at once.

A third form, *Import a file*, takes the path of a `.p15bp` file that is not in the library. On the command line `openpnid blueprint import FILE_OR_CODE [--as CODE] [--layers …]`.

**Import as equipment** makes a **plain equipment** instead of a typical: choose the unit (and a name; default the blueprint's), press **Import as equipment**. The objects lose their roles, `{n}` disappears from the names, their references point to each other by name; the equipment carries its `origin` (blueprint, version, hash) for the record only — **a copy does not follow the blueprint**. Because the control rows and the lines need tags, the dashboard (and the command) **loads the PFD model at once**, then writes the rows on the new tags (`… control row(s) and … line(s) written on the new tags — Load the control model and the piping model`); a line from or to a typical **port** needs the end it has in this project: give it next to the button (*ports → ends*, e.g. `STEAM` → `BL-STM`, `FEED` → `30010PU001:N2`) or `--port STEAM=BL-STM` on the command line; a port without an end leaves its lines out, and the result lists them (`… line(s) from / to the ports VAP left out`). **Add to it** puts the objects into an existing plain equipment instead (a name already there gets ` (bp)`). On the command line `openpnid blueprint import FILE_OR_CODE --as-equipment --unit 30040 [--name N] [--port PORT=END …]` and `… --into ID`. Use the typical when the block repeats in the project (one change corrects every instance), the copy when it is a one-off you will change freely.

The import writes the typical into `pfd_model.json` (section *Typicals*), the control rows into `ctrl_model.json` and the typical's lines into `piping_model.json` (with a warning for a pipe class or a service the project does not have). The previous versions stay as `.bak`. The new typical carries its origin (blueprint code, version, hash, file, date and layers), which the page shows in the column *Origin*. The result lists the files written, the warnings, and `Next: …`.

::: detail
**What the import changes or drops**

| Message | Meaning |
|---|---|
| `{n} attribute(s) not in this toolchain's catalogs dropped: {items}` | the blueprint comes from a toolchain with other attributes; only the keys allowed for the class are kept |
| `{n} component role(s) not in the component catalog dropped: {items}` | the component stays, without its role |
| `{role}: model '{model}' is not in this project's 'models' — dropped` | the make and model of a machine must be in the project's list of models |
| `{role}: pv '{ref}' is outside the blueprint — connect it by hand` | a loop whose sensor is not in the typical loses it |
| `{role}: output '{ref}' is outside the blueprint — connect it by hand` | the same for an output |
| `equipment_states: states {states} do not exist in this project — row dropped` | the plant states of the row are not defined here |
| `{section}: state {state} does not exist in this project — row {ref} dropped` | the same for a setpoint, alarm or threshold; the state `*` is always accepted |
| `{n} control row(s) refer to objects outside the typical and were dropped — to connect by hand: {items}` | a control row with a real tag of another object: add it by hand in the new project |

An interlock code that starts with `IL-` and the old typical code follows the new code. When the interlock code already exists in the control model, the new typical code is appended (`IL-PU-RUN` becomes `IL-PU-RUN-FEED_LINE` if you import as `FEED_LINE` into a project that has `IL-PU-RUN`). The terms `state:XXX` of an interlock and the `next_state` of a threshold are checked at import like the `state` of the other rows: a row that names a state the project does not have is dropped with a warning (`… uses the state(s) XXX, which do not exist in this project — row dropped`). The `IL-…` terms that name another interlock of the same blueprint follow its renamed code; a term that names an interlock neither in the project nor in the blueprint drops the row with a warning.

A blueprint made with an older version is converted while it is read ([Projects of older versions](help:older-projects#old-blueprints)).
:::

## After the import

The import changes only the model files. To get the tags:

1. In the PFD model › *Equipment (PFD blocks)* add an equipment in the right unit, with the field **typical** set to the new code and **n** to the number of the instance (it replaces `{n}` in the names).
2. **Load** the PFD model: the tags are assigned to the instance (`New tags assigned: …`).
3. **Load** the control model. The control rows are written on `CODE.role` and the load expands them on every instance, interlocks included (`IL-PU-RUN-1`).

The order matters and the import says it: `Next: add equipment rows with "typical": "{code}" and "n" to the PFD model, then load the PFD model, then the control model`. If you load the control model before the PFD, the load stops with `equipment_states: typical '{code}' does not exist (load the PFD model first)`. If the typical is loaded but has no instance yet, the load goes through and warns `typical(s) without an instance yet: {code} — their control rows stay in the file and are loaded with the first instance`.

Every attribute that came with the blueprint is `proposed`, with the source `blueprint`. **Check** gives one warning per item: `30020LS001: 1 proposed attribute(s) not validated: switch_function`. The status `confirmed` is set only by you, in the attribute table of the item ([Attribute status](help:concepts#attribute-status)).

**AI:** an assistant reads the library (`blueprints`, `blueprint_show`), imports a blueprint (`blueprint_import`: as a typical, as an equipment, or into one — the attributes arrive *proposed*), makes a typical of a plain equipment (`typical_from_equipment`) and exports into the library (`blueprint_export`: the library is shared between projects, so its export waits for your approval on the page Requests).

## Compare and update

A typical that came from a blueprint (or that has a blueprint of the same code in the library) has a **Compare with the library** button on the Blueprints page. The page it opens lists the differences, object by object: objects only in one side, fields (`class`, `name`, `behaviour`, `pv`, `outputs`…), attribute **values** (statuses are ignored: a confirmed value equal to the blueprint's is no difference), components and their attributes, ports, control rows and lines. The header shows the version and hash imported and the blueprint's current hash. On the command line: `openpnid blueprint diff TYPICAL [BLUEPRINT]`.

Two buttons align them:

- **Update the typical from the blueprint** (`openpnid blueprint update TYPICAL [BLUEPRINT] [--layers …]`): the typical's objects, ports, name and description become the blueprint's for the layers chosen (structure always); with the `ctrl` layer its control rows are replaced by the blueprint's, with `lines` its lines. A value the typical already had with the same value keeps its status (confirmed stays confirmed); new values are proposed. An interlock with references outside the typical that the typical already had is kept as it was. Objects not in the blueprint are removed, and their instances' items are **retired at the next PFD Load** — so read the differences first. Then Load the PFD model (the instances follow), the control model and the piping model.
- **Update the blueprint from the typical (overwrite)**: the export with *overwrite*, when the project's typical is the right one.

An equipment imported as a copy has no Compare button: it is yours, independent of the library.

## Managing the library

Each row of the *Library* table has **details** (every object with attributes, components and references, the control rows, the lines, the README), **rename** (the file and the code inside it, references and interlock codes included) and **delete** (the file only: the projects that imported it keep what they have). On the command line: `openpnid blueprint show CODE`, `blueprint rename OLD NEW`, `blueprint delete CODE`.

::: example
**Reuse the Feed tank in a new project**

The first project has cell 30 "Drying", unit 30010 "Feed" with the equipment "Feed tank" (tank `30010TK001`, pump `30010PU001`, valve `30010XV001`, level switches `30010LS001` and `30010LS002`, probe `30010TT001`, loop `30010TIC001`) and a control model with the states `OFF`, `RUN`, `EMPTYING`, three alarms and the interlock `IL-PU-RUN` on the pump.

1. **Blueprints** › *Make a typical out of a plain equipment*: select `#1 30010 Feed tank`, code `FEED_TANK`, **Typicalize**. The result reads `Typical FEED_TANK written to 03_schematics/pfd/pfd_model.json, 03_schematics/ctrl/ctrl_model.json: 7 objects, roles tk, pu, xv, ls, ls_2, tt, loop` and one warning per name without `{n}`.
2. Open the PFD model, change the names to `Feed tank {n}` and so on, and **Save**. Press **Load** on the PFD tile: the tags are the same as before. In the control model the alarms are now on `FEED_TANK.tt`, `FEED_TANK.ls`, and the interlock target is `FEED_TANK.pu`.
3. Back on **Blueprints**: in *Typicals of this project* the row `FEED_TANK` has 1 instance. Press **Export to the library**: `Written: ~/.local/share/openpnid/blueprints/FEED_TANK.p15bp`.
4. Open the **new project**. In its control model define the states `OFF`, `RUN`, `EMPTYING`. On **Blueprints** the library shows `FEED_TANK`, version `2026.11.04`, 7 objects. Leave *as* empty, keep the layers ticked, press **Import**:

   ```
   Imported typical FEED_TANK from ...FEED_TANK.p15bp: structure, components, attrs, ctrl
     written: 03_schematics/pfd/pfd_model.json
     written: 03_schematics/ctrl/ctrl_model.json
   Next: add equipment rows with "typical": "FEED_TANK" and "n" to the PFD model, then load the PFD model, then the control model
   ```

5. PFD model › *Equipment (PFD blocks)* › **+ New**: unit 30020 "Evaporation", name "Evaporator feed tank", typical `FEED_TANK`, n `1`. **Save**, then **Load** the PFD: `New tags assigned: 30020TK001, 30020PU001, 30020XV001, 30020LS001, 30020LS002, 30020TT001, 30020TIC001`.
6. **Load** the control model: the alarms and the interlock come out on `30020…` (`IL-PU-RUN-1` with the logic written on the tags of the new instance). **Check** reports what is left to confirm:

   ```
   ! warn: 30020LS001: 1 proposed attribute(s) not validated: switch_function
   ! warn: 30020LS002: 1 proposed attribute(s) not validated: switch_function
   ```

7. Open the two switches, check `high` and `low`, and set the status to `confirmed`. Add the setpoints and the other control data the new unit needs ([Control](help:control)).

If the new project had only the state `OFF`, step 4 would add `warn: equipment_states: states RUN, EMPTYING do not exist in this project — row dropped`. Define the states, then import again under another code (`as` `FEED_TANK_2`) or write the row by hand.
:::
