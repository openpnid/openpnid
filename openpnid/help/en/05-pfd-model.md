---
title: PFD model
summary: Equipment, tagged items with attributes and components, drive chains, loops and PFD streams: every field of the PFD forms.
group: Building the project
---

The PFD (process flow diagram) level describes what the plant is made of. You define **equipment** (a block of the PFD, such as "Feed tank"), and inside each equipment the **tagged items** (the tank, the pump, the valve, the probes, the loop), each with its attributes and components. This is the largest model file, `03_schematics/pfd/pfd_model.json`, and the one the other levels refer to. Identical blocks are defined once as a [typical](help:typicals).

::: quick
**Add a piece of equipment with its items**

1. **Dashboard** → PFD tile → **Edit**. The page offers *Utilities*, *Catalog models*, *Typicals*, *Equipment (PFD blocks)* and *PFD streams*.
2. **Equipment (PFD blocks)** → **+ New**: choose the `unit`, give a `name` ("Feed tank") → **Save**. Press **Load** on the PFD tile: the equipment gets its id (`#1`).
3. Open the items: in the *Tagged items* box at the top of the PFD page choose the equipment and press **Open** (or press **N items** in the equipment list). **+ New**.
4. **Step 1**: find the class in the tree (*vessels › TK*) or search for it. **Step 2**: give the `name`, then fill the attributes you know and check the components. **Save**.
5. Repeat for every item. **Load** the PFD tile: each item gets its tag (`30010TK001`...). **Check**.

Fill only what you know; the empty attribute rows cost nothing. Warnings tell you what is still missing.
:::

## How the pages are organised

| Page | Address | What it holds |
|---|---|---|
| PFD model | `/model/pfd` | The *Tagged items* box (equipment drop-down and **Open**), then the five sections with their number of records |
| Equipment list | `/model/pfd/equipment` | One row per equipment: the pencil **✎**, the id and the name open its form; **N items** (or **typical CODE n=N** for an instance), the duplicate icon, the red **×** |
| Tagged items list | `/model/pfd/equipment/<n>/sub` | One row per item: the pencil **✎** and its tag open its form; the duplicate and same-as icons, the red **×**, **+ New** |
| Item form | | Class, name, attributes, components: see below |
| Component form | | One nozzle, shaft or connection with its own attributes |

The lists and forms work as described in [BFD model](help:bfd-model#how-the-pages-work). The list of items has the extra column `tag`, which shows the tag taken from the database (empty before the first Load). The **raw JSON** link opens the whole file.

## Equipment

An equipment is one block of the PFD: a tank with its pump and instruments, an evaporator train. It has no tag; it has a number, the **id**, assigned by the database at the first Load and written back into the file.

**Duplicate.** Every row of the equipment list, of the tagged items of an equipment and of the objects of a typical has a **duplicate** icon — two figures, one dark and one white: a copy you then change — for the second and third sensor that are almost the same as the first (hover it for the description):

- *a tagged item*: the copy is placed right after the original, named `… (copy)`, with the same class, behaviour, components and attributes — every attribute set back to **proposed** (a value confirmed for one object is not confirmed for its copy). A copied motor loses `drives` (one driver per machine). The server runs the PFD **Load** to give the copy its tag, then copies the original's **setpoints, alarms and thresholds** onto the new tag in the control model; **interlocks are not copied**. The form of the copy opens, with a green message saying what was copied.
- *an equipment*: the copy (`… (copy)`) has all the tagged items (attributes proposed), its loops, drive trains and same-as copies point to the copy's own objects (a copy inside the duplicated equipment follows the duplicated master, not the original's; the Load writes its new tag), and gets the control rows and the plant states of the original. An **instance** of a typical becomes the next instance (`n` + 1).
- *an object of a typical*: copied with a new role (`feed_pump_2`), and its `TYPICAL.role` rows are copied at once.

If the automatic Load reports errors elsewhere in the model, the copy is loaded anyway (its tag exists) and the red box lists what was skipped; only when the whole Load fails are the control rows not copied. After a duplicate, Load the control model.

**Same as (identical items).** When several items are really **the same piece** — four manual valves of a bypass, the twin of a pump in another train — make one of them the **master** and write its tag in the `same_as` field of the others (**choose…** next to the field lists the items of the same class that are not copies, in a table: click one). Each copy keeps its **own tag**, name, service, `drives` / `pv` and position on the P&ID; **attributes, components, behaviour and model come from the master** at every **Load PFD model**: change the master, Load, and every copy changes with it.

- The copy is **strict**: it has no data of its own (its form shows the master's attributes read-only, with a link to the master). If a single value must differ — a DN 40 among DN 50 valves — it is not the same item: **duplicate** the master (a plain, independent copy) and change the value.
- The master may be in **any equipment** (or an object of an instance), but must have the **same class**. A copy of a copy points to the real master: the Load writes the master's tag into the file.
- Typing `same_as` asks what to do with the **setpoints, alarms and thresholds** (`same_as_ctrl`): empty = the item keeps its own; **copy** = the master's rows replace its own once, then they are its own and editable; **linked** = always the master's — the item has no rows of its own in the control model, and the control Load gives it the master's (a row written on it is refused). Interlocks are never copied.
- **Clear `same_as`** to make the item independent again: it keeps a copy of the master's data (and, if it was linked, of the master's control rows).
- **Promote to master** (button on the copy's form): the copy takes the master's data, the other copies follow it, and the old master becomes a copy of it. A master that copies point to **cannot be deleted** (the dashboard says so); a master removed from the file by hand stops the Load: `…, the master of …, is no longer in the model — promote one of the copies to master`.
- **Duplicate as same as** (button on the master's form; in the list of items the icon with **two identical blue figures**): a new item right after this one, `… (copy)`, that is the same as it — `same_as` set to the master (to the real master when you press it on a copy), no data of its own, `same_as_ctrl` = **linked**. The PFD Load runs at once, so the copy has its tag; correct its name, and clear `same_as_ctrl` if it must have control rows of its own. This replaces "duplicate, then write same_as by hand" when the items are identical.
- The view `v_same_as` lists every group with copies: master, **quantity** and all the tags — one datasheet for the group; `v_equipment_group` lists every item to buy (masters and standalone items) with its quantity. The master's form lists its copies. The **equipment list** (*Lists* › **Equipment**, `tags --ods`) has the same-as column and a sheet by group, see [Lists](help:lists#equipment-list).

**Cell and unit bar.** On top of the equipment list a blue bar says which **cell** you are in (`Cell 30 — Drying`); the selector next to it changes cell (or *all cells*), and the dashboard remembers the choice. The buttons after it are the **units** of the cell (`30010 Feed (4)`) with the number of equipment in each: click one to see only its equipment, *all* to see the whole cell. The unit filter stays while you edit and save, and **+ New** starts with that unit already chosen. The BFD *Units* list has the same cell selector.

| Field | What it is | Notes |
|---|---|---|
| `id` | The database id | Read-only. Empty until the first Load, then `1`, `2`... Never reused. PFD streams refer to equipment by this id |
| `unit` | The unit the equipment is in | Required. Chosen from the units of the BFD model and stored as **cell + unit** (`30010 — Feed`), so two cells with a unit `010` each are never confused. It gives the cell and unit digits of every tag inside. |
| `name` | The equipment name | Required. Must be unique among the equipment of the same unit |
| `description` | A free description | |
| `optional` | The equipment is optional | Shown dashed and marked "(optional)" in the PFD drawing |
| `typical` | Makes the equipment an instance of a typical | Chosen from the typicals of the file. An instance has **no items of its own**; see [Typicals](help:typicals) |
| `n` | The instance number | Required with `typical`. Replaces `{n}` in the names of the master objects |

The utility consumptions of an equipment are not entered here: they belong to the [Balance](help:balance) page.

::: warning
**Several new equipment before one Load.** The key of an equipment is its id, which a new equipment does not have yet; the form does not compare empty ids, so you can add as many new equipment as you like and press **Load** once: each gets its id. What the form refuses is a second equipment with the **same name in the same unit** (`an equipment named '…' already exists in unit …`), because the database keeps one active equipment per name and unit.
:::

The form of an equipment (and of a typical) has the button **Its tagged items (n) →** on top, with their tags: one click to the list of its items.

::: note
**AI:** the operations `item_move` (with the motor, the drive and what is mounted on it; in another unit the tags change, and an assistant's move waits for your approval), `equipment_split` and `drives_set` ([Tags](help:tags-and-classes#retired-tags-and-renames-of-items)).
:::

## Choosing the class

When you press **+ New** in the list of items, the first page asks for the **class**: what kind of item it is. The class decides the tag letters, the default behaviour, the attributes and the standard components.

The classes are in a tree. Open a **category**, then a **family**, and press the class: *machines › pumps › PU*. Above the tree there is a **search** box ("search a class (code or words)"): type a code (`xv`) or a word (`valve`, `level`) and only the matching classes stay visible; **open all** and **close all** open or close the whole tree.

| Category | Families and classes |
|---|---|
| machines | pumps `PU`; compressors and fans `CP` `FN`; ejectors `EJ`; agitators and mixers `AG` `MX`; conveyors `CNV` |
| vessels | `TK` |
| separation | cyclones `CY`; filters and strainers `FLT` `SR`; centrifuges `CF` |
| heat transfer | heat exchangers `HE`; evaporators `EV` and `EW`; dryers `DY`; electric heaters `HT`; cooling towers `CT`; heat pumps `HP` |
| valves | manual and check valves `HV` `CV`; automatic on/off valves `XV`; control valves `TV` `PV` `LV` `FV`; safety devices `PSV` `PSE`; regulators and restrictions `PCV` `RO`; steam traps and sampling `STR` `SMP` |
| instruments | temperature `TE` `TT` `TI` `TS`; pressure `PE` `PT` `PI` `PDT` `PS` `PDS`; level `LE` `LT` `LI` `LS`; flow `FE` `FT` `FI` `FQ` `FS`; analysis `AE` `AT`; weight and speed `WT` `ST`; position `ZT` `ZS`; operator devices `HS` |
| control | `LOOP`, `CALC` |
| electrical | `MO` motor, `VSD` variable speed drive |
| packages and filling | `PK`, `DF`, `SCL` |
| piping fittings | `TEE`, `RED`, `CAP` (cap, plug or blind flange); `FX` flexible connection, `SG` sight glass |

The full list with descriptions is in [Classes](help:ref-classes). All switches of one variable share a class: one `LS` for every level switch, whether it detects high, high-high, low or low-low (see [Switches](help:switches)).

## The tagged item form

The second page is the form of the item. At the top, a line shows the **tag** (or "assigned by the database at the next Load PFD model"), and, when they apply, three lines from the database:

- **Driven by**: for a machine, the motor that drives it.
- **Loop**: for a `LOOP`, its process variable and outputs as last loaded ("30010TT001 → 30010XV001 0–100 % direct"), or "no pv yet — fill pv and outputs, save, then Load PFD model".
- **Process reference** (a folded box): the PFD streams that start or end at this equipment, with the values recorded for each case. They are for reading only and are never copied into the attributes.

Then the fields. Fields marked *only for...* appear only for those classes; fields of another class are dropped when you save.

| Field | What it is | Notes |
|---|---|---|
| `class` | The class | Required, chosen in the tree when you create the item. **It cannot be changed afterwards** (a tank does not become a pump): the form shows it as text; to change it, delete the item and add a new one, the old tag is retired. Only an obsolete class of an old project (not in the catalog any more) stays editable, to move it to the new one |
| `name` | The item name | Required. Unique within the equipment together with the class. Renaming keeps the tag |
| (`tag`) | The 15P tag | Not in the form: the Load writes it into the item in the file (`"tag": "30010PU001"`) and the form shows it at the top. It is the identity of the item: it follows renames and moves, and it is never changed by hand ([Tags](help:tags-and-classes#retired-tags-and-renames-of-items)) |
| `service` | What the item does in the plant | Free text, as the vendor reads it in the equipment list ("Product transfer to the evaporator") |
| `tag_client` | The client's own tag | A label only |
| `model` | A catalog model | Chosen from the *Catalog models* section. Only for identical items that share one datasheet; leave empty otherwise |
| `behaviour` | The behaviour | Leave empty for the default of the class: `active`, `calc`, `drive`, `loop`, `passive`, `probe`, `switch`. A new item shows the default already filled in. See [Concepts](help:concepts#behaviours) |
| `drives` | The machine this driver serves | Only for `MO` and `VSD`. See [The drive train](help:pfd-model#the-drive-train) |
| `pv` | The process variable of the loop | Only for `LOOP`. See [Loops and calculated variables](help:pfd-model#loops-and-calculated-variables) |
| `outputs` | The actuated objects of the loop | Only for `LOOP`. One per line |
| `letters` | Tag letters typed by hand | Only for `LOOP` and `CALC` |
| `optional` | The item is optional | Marked `[optional]` in the equipment list |
| `components` | The components table | Not for `LOOP` and `CALC`. See [Components](help:pfd-model#components) |
| `attrs` | The attributes table | See [Attributes](help:pfd-model#attributes) |

Under the form, **Delete this tagged item** removes the item after a confirmation, with what names it ([Deleting](#deleting-renaming-and-retiring)); its tag is retired and never reused.

## Attributes

The attribute table lists the properties of the item: one row for each key of the catalog for its class, in groups (fluid, process, hazard, geometry, construction, insulation, design, requirements, final...), then the keys you added.

| Column | What it is |
|---|---|
| **key** | The attribute name (`design_pressure`). Hover over it to read the catalog help |
| level | `R` needed for the RFQ, `D` goes on the datasheet, `V` filled by the vendor. It is information; Check does not require attribute values |
| **value** | The value. Empty means *not stored*. A ranged attribute has four boxes (see below) |
| **uom** | The unit, chosen from the table of the units ([Settings](help:dashboard#units-of-measure)): the catalog unit is filled in for you; the menu offers the units of the same quantity (a volume: mL, L, m3) |
| **source** | `design`, `vendor`, `calc`, `assumption` or `blueprint`. The default is `design` |
| **status** | `proposed`, `wip` or `confirmed`; see [Attribute status](help:concepts#attribute-status) |
| × | Removes the row (nothing is saved until you press **Save**) |

**Suggested values.** Many keys have a list of usual values (for `rating`: PN6, PN10, PN16...). Click the value box to see them, or type your own: the list is a suggestion, not a restriction.

**Ranged attributes.** Process quantities (flow, temperature, pressure, density, viscosity, power...) are not one number. Their value cell has four boxes:

| Box | Meaning |
|---|---|
| `design` | The sizing value |
| `target` | The normal operating value |
| `min` | The minimum operating value |
| `max` | The maximum operating value |

If you fill only some of them and leave `design` empty, the design box takes the first one filled, in the order target, max, min.

**Your own keys.** Rows under *not in the catalog* are keys already in the file that the catalog does not know. Under *new keys* there are three empty rows; **+ row** adds more. A key has no spaces (use `_`). Check warns about a key the catalog does not know ("attribute 'my_key' not in the catalog for PU"), so use this for notes and special cases, not for what the catalog already covers.

::: detail
**How an attribute is stored**

In the model file the shape follows what you filled in; the Load accepts all of them.

```
"material":        "AISI 316L"                                    value only
"design_pressure": [6, "bar(g)", "design", "confirmed"]           value, uom, source, status
"flow":            {"design": 400, "target": 350, "min": 20, "max": 400,
                    "uom": "kg/h", "source": "assumption"}        ranged
```

Trailing empty parts are dropped, `design` as source and `wip` as status are not written, and a plain `[value, uom, source, status]` is the same as a ranged attribute with only the design value.

**The line format.** The *Catalog models* section edits attributes as one line each, the same text that the command `tags --attrs` prints:

```
key = value [uom] [source] (status) target=T min=L max=H
flow = 400 kg/h [assumption] (wip) target=350 min=20 max=400
design_pressure = 6 bar(g) [design] (confirmed)
material = AISI 316L
```

The source goes in square brackets, the status in round brackets, and the three range parts are optional. A wrong source or status is refused with a message that lists the allowed words. Lines that start with `#` are ignored.

**Status rules in the form.** A value you change while its status is `proposed` or `confirmed` and which you leave at that status becomes `wip`. A catalog class that has no entry shows "No catalog keys for class ...: use the new-key rows."

**Catalog.** The attribute catalog is marked *provisional*: the keys are a proposal still to be validated. Class aliases share keys: the switches `LS`, `PS`, `TS`, `FS`, `PDS`, `ZS` use the attributes of the transmitter of the same variable, plus `switch_function` (first, required) and without `switch_point`.
:::

## Components

A tagged item can have **components**: parts that have no tag of their own, such as nozzles, the shaft, electrical and signal connections, internals and spare parts. The component table is under the attributes. It shows the saved components and nothing else (an item without components shows one empty row); **+ row** adds an empty row, × removes a row.

| Column | What it is | Notes |
|---|---|---|
| `name` | The component name | `N1`, `N2` for nozzles; `SH1` shaft, `EL1` electrical, `SG1` signal, `IN1` internal, `SP1` spare part, `OT1` other. Unique inside the item. An empty name makes the row ignored. It is only a label |
| `kind` | The kind | `nozzle`, `shaft`, `electrical`, `signal`, `internal`, `spare_part` or `other` |
| `role` | What the part is | A role of the class in the component catalog (`inlet`, `outlet`, `vent`, `suction`, `discharge`, `shaft`, `power`, `sensor_signal`...). Type in the box: the roles of the class that contain what you typed — in their code, name, description or the usual abbreviations (`lt` gives `level_probe`, `tt` `temperature_probe`, `lsh` `level_switch_high`) — appear under it, with their level; arrows and Enter or a click choose. A role the class does not have is refused when you save, with the role it probably means ("N7: role 'lt' is not a role of TK in the catalog — choose one from the list (did you mean level_probe?)"); a role written before (in an older file) does not stop the Save, it is said, and Check reports it as an error until you choose it. A tank (`TK`) also has `recycle` (a return line at the top) and `spare` (a nozzle for later, several allowed) |
| `direction` | Flow direction | Empty, `in`, `out` or `bidir` |
| `description` | A free description | For example "feed inlet DN50 clamp" |
| **edit** | Opens the component form | Only for components already saved. The number beside it counts the attributes |

**Standard sets.** The component catalog says which components an item of each class is expected to have, each with a level:

| Level | Meaning | What happens |
|---|---|---|
| **R** | Required | Check warns when it is missing |
| **D** | Default | The usual extras (vent, drain, probe nozzles…): added only by **+ also the usual ones** |
| **O** | Optional | Offered as a suggestion in the `role` box |

When you create an item, its R components are already in the table: for a pump `suction` (in), `discharge` (out) and `shaft`. When you open an existing item that has no components, the same set is added to the table with the note "N standard component(s) added below — not saved yet: check them and press Save". On the edit form, **+ required components of the class** adds the R components that are still missing, and **+ also the usual ones** adds the missing D components too; neither adds the optional ones, and with nothing missing the form says "Nothing to add: the item already has the components the catalog asks for". Nothing is saved until you press **Save**.

A required component counts as present when a component has its role, or, failing that, when a component of the same kind and direction has no role of the class: a pump with `N1` nozzle `in` and `N2` nozzle `out` has its suction and discharge, and only the shaft is missing. A `bidir` nozzle fits either direction. Each component counts once. Check uses the same rule.

The component form (**edit**) has `name`, `kind`, `role`, `direction` and `description`, followed by the attributes of the kind. If you change the kind, **Save** and edit again to get the attribute list of the new kind. The attributes of a component are kept by its name: to rename a component and keep its attributes, rename it in the component form, not in the item table.

::: detail
**What Check says about components**

| Message | Meaning |
|---|---|
| `warn: required components (nozzles, shaft, connections) missing on N object(s): ...` | One line for all objects: items that lack an R component, with the missing roles. Add them with **+ required components of the class** |
| `warn: <where>: component N1: role 'x' not in the component catalog` | A role the catalog does not know |
| `warn: <where>: component N1: role 'x' is not expected on class PU` | A catalog role that does not belong to the class |
| `warn: <where>: component N1: attribute 'x' not in the catalog for kind nozzle` | An unknown attribute key |

For the objects of a typical only the first instance is checked and the text names the typical. `LOOP` and `CALC` have no components. The component catalog is also provisional.
:::

### Nozzles

The attributes of a component of kind `nozzle` are the data of the nozzle schedule (view `v_nozzle`). No coordinates are stored for now; the position fields describe the nozzle for the 3D model, which is not yet generated. In the P&ID the nozzles are drawn as small circles on the symbol, and the **lines** of the piping model end at them (`30010TK001:N1`, by name or by role: [Piping and lines](help:piping)); `size` is compared with the DN of the line by Check. A `TEE` has the nozzles `port_1`, `port_2`, `port_3` (the third is the branch); a `RED` `inlet` and `outlet` (**+ required components of the class**).

| Key | Unit | Level | What it is |
|---|---|---|---|
| `size` | DN | R | Nominal size, for example 50 (or inch in the unit) |
| `rating` | | R | PN6, PN10, PN16, PN25, PN40, 150#, 300#, n/a |
| `connection` | | R | Flange EN 1092-1, flange ASME B16.5, clamp ISO 2852, DIN 11851, SMS 1145, tri-clamp, thread BSP, thread NPT (also `male` / `female`, for what is screwed into what), weld, socket weld, coupling |
| `facing` | | D | Flange face: raised face, flat face, ring joint, tongue and groove, male/female, n/a |
| `blind` | | D | `no` or `yes`: the nozzle is blanked |
| `position` | | D | top, side, bottom, top-side, bottom-side, end, front, back |
| `elevation` | mm | D | From the tangent line or base, for vessels |
| `radius` | mm | D | For top and bottom nozzles: distance from the vessel axis (0 on the axis) |
| `orientation` | ° | D | Angle from the drawing reference (0° is the front), clockwise seen from above |
| `projection` | mm | V | Face of the flange to the shell |
| `material` | | D | Default is the body material |
| `reinforcement` | | V | none, pad, self-reinforced |
| `internal` | | D | Internal extension: dip pipe, spray ball, vortex breaker... |
| `line_number` | | D | Free text; the lines connected to a nozzle are in the piping model (view `v_line`, [Piping and lines](help:piping)) |
| `note` | | D | Free text |

The other kinds have shorter lists. `shaft`: `shaft_diameter`, `coupling`, `key`, `guard`, `note`. `electrical`: `voltage`, `phases`, `power`, `current`, `terminal_box`, `cable_entry`, `protection_class`, `atex`, `note`. `signal`: `signal_type`, `wires`, `loop_powered`, `connector`, `io_type`, `note`. `internal`: `type`, `material`, `removable`, `note`. `spare_part`: `scope`, `quantity`, `note`. `other`: `note`.

### The symbol of an item

When the class of an item can be drawn in more than one way — a tank (plain, agitated, jacketed, jacketed and agitated, horizontal, separator), a heat exchanger (shell and tube, plate, condenser), pumps, valves, flow meters — the form of the item has a box **Symbol** above its attributes, with a picture of each one. Pick one and save: it is written as the attribute `symbol`, the P&ID draws that symbol at the next Generate, and the class asks for the parts of that variant (a separator: a light and a heavy outlet). When the new symbol asks for other parts than the item has (a plate exchanger has a hot and a cold side, a shell and tube one a shell and a tube side), saving first shows the parts whose role the new symbol does not have and asks what each **becomes**: another role (the hot inlet becomes the tube side inlet — the part keeps its name, its lines and its place on the drawing), *stays as it is*, or *remove it* (its lines get an open end, as when a nozzle is taken off). The required parts still missing are then added (not when the item has parts without a role, which may be the missing ones: give them their role). Only you know which side is which: nothing is converted by itself. In a new item the box appears as soon as the class is chosen. The first picture, the default, removes the attribute.

The pictures are drawn by the browser, at once, with the drawing library that comes with the program (mxGraph, the library draw.io is built on) and the program's own symbols — the same symbols Generate writes into the P&ID, so they look as on the drawing. Nothing is fetched from the internet. If the library is missing from the installation, the pictures are made by draw.io the first time the box is opened on a computer (a few seconds), and without draw.io the box shows the names only.

### The preview of the item

On the right of the form of a tagged item — in an equipment or in a typical, new or existing — a box **Preview** shows the item as it will be on the P&ID: its symbol (the variant chosen in the box Symbol), its nozzles with their names where Generate puts them (by their role, the same rule), the tag and the name under it. It changes while you change the form, before saving: add or remove a row of the components, change a role, pick another symbol, and the drawing follows. The box stays in place while the page scrolls (on a narrow window it goes above the form). Not in the preview: the lines, the objects mounted on the item, a flip made in draw.io, nozzles dragged by hand in the drawing (the P&ID keeps them). A new item has no tag yet; an item of a typical shows its role (`EVAP_STAGE.feed_pump`). A copy (*same as*) shows the nozzles of its master. The preview needs the drawing library of the installation: without it the box is not there.

**The nozzles of the class.** Under the drawing the box lists the components the catalog gives to the class (or to its variant): first the **Required** ones (R, always added), then the **Recommended** ones (D, added when the object is created with its defaults), then the **Others** (O, offered), each with its name, its role and a short **description** of what it is for; what is **not a nozzle** — a manway, a sight glass, the lifting lugs, the shaft, the signals and the power supply — comes last in a group of its own, with its level in brackets. A **✓** marks the roles the object already has. The list follows the form like the drawing (another symbol, another variant: other parts). The descriptions are in `component_catalog.json` (`roles.<role>.description`) and are translated like the names.

**Variants of a class.** Some classes ask for different parts according to what the object is: a **separator** tank has a light and a heavy outlet and neither vent nor overflow; an on-off valve with a **motor** or a **solenoid** has no air supply; a **three-way** valve — manual, or pneumatic (`XV` with `valve_type` = `three-way ball` or `three-way globe`) — has `port_1`, `port_2`, `port_3` (the manual one also the attribute `bore_pattern`, L or T); a **three-way control valve** (`TV`, `PV`, `FV`, `LV` with `valve_type` = `three-way mixing` or `three-way diverting`) and a three-way thermostatic one (`TCV`, `type` = `3-way mixing` or `3-way diverting`) have `inlet`, `outlet` and the **third port** `outlet_2`, which takes a line in either direction: the second inlet of a mixing valve, the second outlet of a diverting one (two lines entering the same valve are right); a **liquid ring** pump needs its ring water; a **plate** exchanger has a hot and a cold side while the shell-and-tube one has shell and tube sides; a **Coriolis** flow meter also gives density, temperature and viscosity. The variant is read from the attributes `symbol`, `type`, `valve_type` and `actuator_type` of the object — the same words that pick its symbol on the P&ID. Set the attribute and save, then *add the required parts*: nothing is added or taken off by itself, and the check tells what a variant still misses.

**Your own roles: the library and the project.** The roles come from three levels, one above the other: the **standard** catalog of the program, your own **library** — a folder chosen in Settings › Program › *roles library* (the file `catalog/roles.json` in it), shared by all your projects, synchronised like a blueprint library, a company library too — and the **project** (`00_management/roles.json` in its folder, it travels with it). A level writes only what it changes: a **new role** (code, name, kind, direction, description, synonyms), new fields of a role that exists (a better description, more synonyms, never its code: a role is not renamed, a synonym is added), a role **offered by a class** or by one of its variants (level R, D or O, *more than one*), a role a class **no longer offers**. The level above wins, field by field; the standard is never changed. The page **Roles** (Settings › Program › *Roles…*) shows the roles of a class with where each one comes from — *standard*, *library*, *project* — writes a difference in the project or in your library (*Preview*, then *Save*) and takes one back (*back to the level below*). What a level writes that cannot be applied (a class without that role, a new role without its kind, a file that is not JSON) is said on that page and changes nothing else. Example on 15P-DRY: a tank with an electric heater — `electric_heater`, kind `electrical`, direction `in`, offered by `TK` as optional — written once in your library, and every project gets it in the `role` box of its tanks. An AI assistant uses the operations `roles`, `role_set` and `role_reset`; what it writes in your library waits for your approval (page Requests).

**Roles that the catalog renamed.** When a role of a class changes name in the component catalog, the **Load** renames it on the objects that exist and says so (`warn: 30020EV001: component N4: role 'steam_in' is now 'heating_in' (component catalog) — renamed in the model file`): the nozzle keeps its name, its lines and its place on the symbol, and a `mounted_on` that names the old role follows. The renames: on evaporators (`EV`, `EW`) and dryers (`DY`) `steam_in` / `condensate_out` → `heating_in` / `heating_out` (any heating medium: steam, hot water, oil), on dryers `air_in` / `air_out` → `gas_in` / `gas_out` (air or nitrogen); on tees (`TEE`) `run_a` / `run_b` / `branch` → `port_1` / `port_2` / `port_3`; on steam traps (`STR`) `bypass` → `bypass_in` (with `bypass_out`). A line written by hand with the old role after the colon (`…:steam_in`) is corrected by hand: the Load says which.

**Taking a nozzle off, or renaming it.** A component that something names is treated like an object that is deleted ([Deleting](#deleting-renaming-and-retiring)). Remove the row of a nozzle and press Save: when a line ends at it, an object is mounted on it or a signal is connected to it, a page lists those places first — **Save and clean up** then saves the item, gives the line an **open end** (it keeps its number: attach it again from Connections), puts the mounted object back *to mount*, removes the connection, and loads the PFD, control and piping models. Give a nozzle **another name** (`N2` → `N9`, in the table or on its own page) and the lines, mountings and connections that named it take the new name: nothing to confirm. Adding a nozzle changes nothing else.

## Mounted objects

Not everything is joined by a line. A temperature transmitter sits in a thermowell nozzle of the tank; a drain valve is bolted on the drain nozzle; a safety valve stands on its own nozzle. These objects are **mounted**: the field `mounted_on` of the item names the nozzle that carries it, as `HOST:nozzle` — the tag of the host and the name (`N7`) or the role (`temperature_probe`) of its nozzle. In a typical it is the role of the master (`evaporator:temperature_probe`), and every instance gets its own.

**Which side of the object sits on the nozzle** (`mounted_side`). An instrument sits by its process connection. A valve has two sides: the program **proposes** one from the flow — on a host nozzle that lets in (a feed, a coil inlet, direction `in`) the **outlet** of the valve, on one that lets out (a drain, a bottom outlet, direction `out`) its **inlet**; when the host nozzle has no direction, its inlet. The field **mounted_side** of the form shows the proposal (*proposed from the flow: N2*) and a menu of the nozzles of the object: choose another when it is not right (a name or a role). The side is the same in the P&ID, the nozzle list and the Connect pages; mounted somewhere else, the object gets a new proposal. A nozzle that is the **end of a line** cannot be the side on the host: the menu shows it greyed (*end of 0012*), the proposal skips it and the Load refuses it.

**An object in a line is not mounted.** A mounted object hangs on one nozzle; an in-line object sits between two pieces of line. The form of an object in a line has no *Mount…*: it says *in line on 0012 — take it out of the line first* with the link to the line (*Along the line* › Disconnect). An object whose nozzles are all ends of lines (a valve between two lines) cannot be mounted either; with one nozzle on a line (a valve at the end of a line) it can, by its free nozzle. The other way round, a mounted object is not put in a line (*+ in-line object…*, `inline_add`): Disconnect it first. A model made before with an object both mounted and in a line: the Check says so as an error, and **Fix…** takes the mount away (the line stays).

**In the form the field is read-only** — it shows the nozzle, or the **tap of a line** that carries the object (`line 0005, tap T2`: a tap is written in the line, see [Piping and lines](help:piping#taps)), or *not mounted*:

- **Mount…** (an object on nothing) opens the free places in a table, with a filter: first the **usual** ones — the nozzle of the role of its class (a `TT` on the `temperature_probe` / `thermowell`, a level switch on `level_switch_high` or `level_switch_low` by its `switch_function`, a `PT` on the `pressure_tap`; a valve or a cap: the nozzles of its own equipment) and the open taps of the lines of its unit — then, with **show all**, every other free nozzle and open tap. *mount here* writes the mount, saves and loads at once (save what you typed first).
- **Disconnect** (a mounted object) opens a page that says what stays free — the nozzle (to Connect, Mount or Cap from the form of its object), or the tap of the line (it stays, open) — and the object is to mount again; **Disconnect** there clears it and loads.
- In a **typical** the same, by role: the free nozzles of its other objects (not the end of one of its lines, nothing on them) and the open taps of its lines; every instance follows at the Load.
- The same mount seen from the host: **Connect** on a free nozzle of the host ([Connections](help:connections#guided-connection-from-a-nozzle)).

The item must be saved (and, for a plain item, loaded: it needs its tag) before Mount. The value can still be written in the model file by hand (`Feed tank:N7` names an item of the same equipment before its first Load).

Every nozzle has a **rank**, which comes from its role (component catalog) and is never typed:

| Rank | Roles | What it is for |
|---|---|---|
| **main** | `inlet`, `outlet`, `suction`, `discharge`, `feed`, `vent`, `drain`, `heating_in`… — every role not listed below | The end of a **line**. A drain or a vent of a tank is a main nozzle: a line starts there, or a valve or a cap is mounted on it. Listed among the orphans of [Connections](help:connections) until one of the two is there |
| **tap** | `temperature_probe`, `pressure_tap`, `level_probe`, `level_switch_high`, `level_switch_low`, `sample`, `psv`, `relief`, `agitator` | Carries **one mounted object**. Never the end of a line, never an orphan |
| **mount** | `process_connection` — the connection of an instrument, of a cap | The side of the object that goes **on** a nozzle or a tap. An object with such a nozzle is *made to be mounted* |
| **none** | `manway`, `handhole` | Nothing is connected |

The rules:

- **One object per nozzle, one place per object.** A second object on the same nozzle, an object mounted and in-line at the same time, a nozzle with a line and a mounted object: the Load refuses the record and says which one is already there.
- **The data stay in the object.** On the nozzle of an **equipment** both sides have their own `size` and `connection`, and Check compares them (a male thread goes into a female one; flange on flange, clamp on clamp). A **tap of a line** has no data at all: it takes the size of the object and the mating connection ([Piping and lines](help:piping#taps)).
- **A free nozzle that must be closed gets a cap**: class `CAP` (cap, plug or blind flange, attribute `type`), an accessory with a tag — it says the size and the connection of what closes the nozzle, is left out of the equipment list and is in its sheet *Accessories*. The button **Cap** on the free nozzle makes it and mounts it in one click, also in a typical ([How do I…](help:how-to#how-do-i-close-a-free-nozzle-with-a-cap)).
- A valve mounted on a drain is still a valve with two nozzles: its inlet is on the tank, its outlet is free for a line (or a cap).

The item form shows *Mounted on* and, for a host, *Carries*, with the tags; in its table of components the column **joined to** has the buttons **Connect** (the three ways: mount an object, attach a line left open, a new line) and **Mount** on every free nozzle ([Connections](help:connections#guided-connection-from-a-nozzle)). It also says what is joined to the parts that are not nozzles: the shaft of a machine `driven by` its motor, the shaft of a motor that `drives` the machine, the power of a motor `fed by` its VSD, a signal `commanded by` the controller of its loop or the `measured value of` a loop, a signal or power part `wired to` a channel or a feeder of the control model. On an object of a typical a valve crossed by a line of the typical says `in-line on line L1` (a link to the line) and an object on a tap says `mounted on tap T1 of line L4`: no Connect nor Cap on them. The views: `v_mounted` (every mounted object with its host, nozzle or tap), `v_unmounted` (objects made to be mounted that are on nothing).

| Message | Meaning |
|---|---|
| `mounted_on '…' — write HOST:nozzle` / `… not found` / `… has no nozzle 'N9'` | The reference is wrong: the item is loaded, on nothing |
| `mounted_side 'N9' — not a nozzle of this object` | The side chosen is not one of its nozzles: choose one in the menu, or leave it empty for the proposal |
| `…:N7 already carries 30010TT001` | One object per nozzle |
| `…:N11 is an end of line 0002` | The nozzle has a line: a nozzle carries a line or a mounted object |
| `Pruned: mount of 30010LT002 on 30010TK002:N1 (the host is deleted…)` | The host was removed from the file in this Load: the object is on nothing, correct its `mounted_on` |
| `… is not a nozzle that carries an object` | The nozzle named is the connection of another instrument (rank mount) or a manway |
| `warn: 30010TT001 on 30010TK001:N7: size 15 of the object, 25 of the nozzle` | Sizes differ (equipment nozzles only) |
| `warn: … connection 'thread BSP female' of the object does not mate with 'thread BSP female' of the nozzle (expected 'thread BSP male')` | Two female threads; a flange on a clamp… |
| `… is mounted on 2 places` / `is mounted on … and in-line on line …` | One object, one place |
| `warn: N object(s) made to be mounted are on nothing: …` | Instruments and caps with a `process_connection` and no `mounted_on` and no tap |
| `warn: line 0007 ends at 30010TK001:N7 (temperature_probe), a tap` | A line drawn to a tap nozzle: mount the object instead |

## Insulation

Insulation is not a separate form: it is a **group of four attributes** in the table of the classes that can be insulated (pumps, tanks, heat exchangers, evaporators, dryers, heaters, filters, valves and others; the class table shows which). Look for the group named *insulation*:

| Key | What it is | Suggested values |
|---|---|---|
| `insulation` | The purpose | none, heat conservation, cold conservation, personnel protection, traced and insulated |
| `insulation_material` | The material | mineral wool, glass wool, calcium silicate, PIR/PUR foam, foam glass, elastomeric foam, aerogel |
| `insulation_thickness` | The thickness, in mm | |
| `insulation_cladding` | The cover | aluminium sheet, stainless steel sheet, galvanized steel sheet, PVC jacket, none |

`insulation` is a required (R) key on tanks, vessels and other process equipment; the other three are datasheet keys. The common attribute `tracing` (in the group *requirements*) is the place to say that the item has trace heating.

## The drive train

A machine (pump, fan, agitator...) and its electric drive are separate items in separate classes. The chain is **machine ← motor ← variable speed drive**:

- a **motor** (`MO`) has the field `drives` = the machine it turns;
- a **variable speed drive** (`VSD`) has the field `drives` = the motor it feeds. Its component `power_out` is the power to the motor: wire the board to the `power` of the drive and the `power_out` of the drive to the `power` of the motor (tab Connections). A drive made with an earlier version does not have it: add a component with that role in the form of the drive.

`drives` takes the **name** or the **tag** of the other item in the **same equipment** (in a typical, its role). **choose…** next to the box opens the candidates in a table (tag, name, class, equipment, unit, note; filter, sort, click a row) — only objects of that equipment: for a **VSD** its motors (`MO`), for a motor the machines with an on/off state (pump, agitator, fan...) and every other object that has a **shaft** among its components (a component of kind `shaft` that is not an output: an evaporator with a rotor, a tank with a built-in agitator). An object of the second kind has the note "has a shaft, behaviour passive: set it to active": a motor has no command of its own, start and stop belong to the machine it turns, so that machine must be **active** — set its `behaviour` to `active` in its form (in a typical, in the master: every instance follows). An item not loaded yet is suggested by name, a loaded one by tag. After the Load, the machine's form shows "Driven by: 30010MO001 Feed pump motor". The behaviour of `MO` and `VSD` is `drive`: they have signals and a datasheet, while the command and the interlocks belong to the machine.

A machine has at most one motor and a motor has at most one VSD. On the P&ID the train is one group that moves together ([Drive trains move together](help:pid#drive-trains-move-together)).

::: detail
**What Check says about the drive train**

| Message | Kind |
|---|---|
| `30010MO001: MO without 'drives' — which machine does it serve? ...` | error |
| `30010MO001: drives 30020PU001 which is in another equipment` | error |
| `30010VSD001: a VSD drives a motor (MO), not 30010PU001 (PU)` | error |
| `30010MO001: drives 30010TK001 (TK) whose behaviour has no has_onoff — a driver serves an active machine: set the behaviour of 30010TK001 to active` | error |
| `30010MO001: MO with behaviour 'passive' — the command belongs to the driven machine; use 'drive'` | warning |
| `30010PU001: PU without a motor (no MO drives it) — fine if hand / pneumatic / integrated drive` | warning, for `PU`, `CP`, `FN`, `AG`, `MX`, `CNV`, `CF`, `DF`, `DY`, `SCL` |
| `30010MO001: rated power 2.2 kW below the absorbed power 3 kW of 30010PU001` | warning, from the motor attribute `power_rated` and the machine attribute `shaft_power_abs` |

At Load, a `drives` that matches nothing stops the load with "...no such object in the same equipment (role, name or tag of the driven machine). Objects of this equipment: ...". Two drivers on the same item stop it with `{first} and {second} both drive {target} — a machine has one driver (a VSD drives the motor, not the machine)`.

**Replacing a motor.** Delete the old motor, add the new one with the same `drives`, press **Load** once: the load resolves every `drives` of the equipment first and only then writes them, so the new motor does not meet the old one. The new motor gets the next number (`30010MO002`); the old tag is retired.
:::

### An agitated vessel

A vessel is passive and a motor drives a machine, so a motor is never tied to a tank. An agitated vessel is three objects: the **vessel**, the **agitator** (`AG`) mounted on the nozzle of the vessel that has the role `agitator`, and the **motor** (`MO`) that `drives` the agitator; a VSD, if there is one, drives the motor. Start, stop, alarms and interlocks then belong to the agitator and its motor.

In the form of the vessel, next to the buttons of the components, **+ agitator with its motor** opens a page with three choices — the nozzle, the agitator, the motor — and proposes what the equipment already has: the nozzles of the vessel that carry nothing (the one with the role `agitator` first), the agitators mounted on nothing, the motors that drive nothing (and, for an agitator that has its motor already, that motor: it stays with it). Choose one and it is used (the agitator gets its `mounted_on`, the motor its `drives`); leave *a new one* and it is created. Then the PFD model is loaded, so the tags are there at once. It works in a typical too (new roles `<vessel>_agitator` and `<vessel>_agitator_motor`). A vessel that already has its agitator gets nothing more.

On the P&ID a vessel that carries an agitator object is drawn **without** the agitator of its symbol (an *agitated* vessel as a plain one, a *jacketed agitated* one as *jacketed*): agitator and motor are drawn as objects with their own tags, the agitator on top of the vessel. The *agitated* symbols with everything inside remain for a vessel whose agitator is not managed as an object.

## Loops and calculated variables

A control loop is one item of class `LOOP`. It has no components. Its fields:

| Field | What it is | Notes |
|---|---|---|
| `pv` | The process variable: the sensor the loop measures | A transmitter (`LT`, `TT`, `PT`...) or a `CALC`. The name or tag of an object of the same equipment, or the tag of any object. In a typical, a role. It gives the tag letters: `LT` gives `LIC`, `TT` gives `TIC`, `PDT` gives `PDIC`. Also a **signal of an object**, `TAG:signal` (in a typical `role:signal`): the speed feedback of a drive, `30010VSD001:feedback_signal` — then give the `letters` (`SIC`). In a typical, a **signal port** of the typical, `port:VAC`: each instance reads what reaches its own port from outside ([Typicals](help:typicals#ports)) |
| `outputs` | The actuated objects | One per line, see the format below |
| `letters` | Tag letters by hand | Needed when the `pv` is a `CALC` (`MOIC`), a signal of an object or a port; otherwise they come from the `pv` |

Format of an output line:

```
REF [range_low range_high] [direct or reverse] [note]
```

`REF` is a tag, a name or a role; a name with spaces goes in double quotes. The range is in percent of the controller output and defaults to `0 100`; the action defaults to `direct`. For a **split range** write one line per element: `30010TV002 0 50 reverse` and `30010TV001 50 100`. For a **cascade** the output is the slave loop; for **speed control** it is the **VSD** of the pump (or the pump, when it has no VSD in the model). The Load checks both ends: the `pv` must be a **measurement** — a sensor (behaviour `probe`: TT, PT, LT, FT…) or a calculated variable (`calc`); an output must **act on the process** — behaviour `active` (control valve, pump, heater, fan…), another `loop`, or a `VSD`. Otherwise it stops with `…: pv 30010PU001 is not a measurement …` or `…: output 30010TK001 does not act on the process …`, with the candidates of the unit. In the form, **choose…** at the `pv` opens the candidates in a table — tag, name, class, equipment, unit, those of this equipment first, also the ones not loaded yet (by name); filter and sort it like any table and **click a row**: it becomes the `pv`. **+ output…** at `outputs` opens the actuators of the unit the same way, with the column *output of* (the loops that drive it already, with their range: a split range in the making); a click adds the row as a line. Both fields stay editable by hand for the particular cases (a range, an action, a note).

A `CALC` (calculated variable, a soft sensor) has the field `letters` too: the measured variable plus `CALC`, for example `MOCALC`; the default is `CALC`. Its definition is in three fields:

- **inputs** — a table, one row per input: **alias** (the name in the formula: letters, digits, `_`), **kind** — *signal* (a value measured: its **source** is the tag of the transmitter or of another `CALC` that sends it, or a **signal of an object** written `TAG:signal` — the feedback of a drive, `30010VSD001:feedback_signal`, a limit switch of a valve; **choose…** opens them in a table, those of the same equipment first, the signals of the other objects under *show all*; a click writes the source. In a **typical** the table lists first the signal ports that enter the typical (`port:VAC`: each instance reads what reaches its own port from outside, [Typicals](help:typicals#ports)), then every object of the typical that sends a measurement, by role (`vacuum`), and the signals of its objects as `role:signal` (`feed_vsd:feedback_signal`): each instance reads its own; the tags of the instances never). A sensor of the plant common to every instance — the dryers of a typical that all read the pressure of the vacuum system — comes in through a signal port. A tag of the plant written as the source is still loaded, and the Check reminds it with a warning; the tag of an object of one instance is a warning with **Fix…**, which writes the role instead (each instance its own). The same for the **pv of a LOOP** of a typical: its **choose…** lists the signal ports of the typical first, then its objects and the signals of its objects or *parameter* (a constant: no source, its value is a row of kind *parameter* in the thresholds of the `CALC`, [Control](help:control#thresholds)) — and the **unit**, from the table of the units. **+ row** adds one, × takes it off.
- **output** — its **alias** (the left of the formula) and its **unit**. There is one output: it is the signal of the `CALC` itself, its tag — the `pv` of a loop, alarms, thresholds, interlocks, like a sensor.
- **formula** — one line `OUTPUT = expression`, written as in a spreadsheet: numbers (`0.5`, `0,5`, `1e-3`), the aliases, `+ - * / ^` (power), parentheses, `sqrt exp ln log10 min max abs` and `if(condition; a; b)` with `< <= > >= = <>`; arguments separated by `;` or `,`. Example: `MO = (W_IN - W_OUT) / W_IN * 100`.

**Save** checks the formula with a parser of the program (nothing is executed): a mistake stops the save with its position (`formula: a number, an alias or '(' expected at position 12, found 'the end'`), and so does a name that is not an input (`formula: RHO not defined — add them to the inputs …`) or a left side that is not the output. **Check** says the rest: an input not used, an input or an output without unit, a signal without source, a parameter without value, and an input whose unit measures **another quantity** than its signal — the unit of the signal is that of the measuring range of the transmitter (`range_max`, `range_min`, `range`, or `flow`) or the output of the other `CALC`: `°C` against `bar(g)`, and also `bar(a)` against `bar(g)`, is a warning; nothing is converted. On the P&ID every signal input is a signal line from its transmitter to the bubble of the `CALC` (an off-page connector when it is on another page); parameters are not drawn.

A `CALC` written before has its formula and its inputs as two text attributes (`formula`, `inputs`): the form shows them in the new fields — every word of `inputs` becomes an input, the source when it is a tag — and **Save** moves them there; until then the Load still reads the formula from the attribute and Check says `… still written as text attributes — open its form and Save …`.

The meaning of setpoints, modes and alarms of loops is in [Control](help:control). If a reference cannot be resolved, or the pv / output has the wrong kind, the Load **skips that loop** (it keeps its previous pv and outputs in the database) and reports it with the candidates in the unit; the rest of the file is loaded.

## Streams

The **PFD streams** connect equipment and battery limits. They are where the recorded balance lives: values and compositions are recorded on PFD streams only, in the [Balance](help:balance) page.

| Field | What it is | Notes |
|---|---|---|
| `number` | The stream number | Required. Key. Unique among the PFD streams |
| `name` | The name | Required |
| `fluid` | The fluid, free text | |
| `from` | The start | Required. An equipment (`#1 — Feed tank (30010)`) or a battery limit from the BFD model (`BL-FEED — ...`) |
| `to` | The end | Required. The same choice as `from` |
| `from` / `to` = `open` | An end not connected | Written by the program when the equipment the stream reached is deleted: the stream keeps its number and values until you give it another end. Check warns |
| `optional` | The stream is optional | Shown dashed in the drawing |

The lists offer an equipment only **after it has been loaded once** and has an id. A PFD stream is always a process stream; utilities are recorded as consumptions of equipment, not as streams.

Check reports `warn: equipment #3 30020 Train 2 has no PFD streams` for equipment left out when at least one stream exists. If you delete an equipment that a stream uses, the next Load skips that stream and reports "PFD stream S101: equipment id 1 is not in the model file (removed?) — fix the stream or restore the equipment" (the stream keeps its previous ends in the database).

::: note
**AI:** the operation `stream_set` with `level` PFD (the ends by equipment id or battery limit).
:::

## Utilities and catalog models

Two small sections complete the file.

| Section | Fields | Use |
|---|---|---|
| **Utilities** | `code`*, `name`*, `uom`* (the fixed unit: all consumptions are summed in it), `basis`, `sort` | The list of utilities (steam, cooling water, electricity...) whose consumption per equipment and case you record in the [Balance](help:balance) page |
| **Catalog models** | `maker`*, `model`*, `description`, `attrs` (line format) | A maker and model shared by several identical items. The item field `model` points to it (`Maker/Model`); all items with the same model share one datasheet |

::: note
**AI:** the operations `utility_add` (a utility of the PFD model) and `consumption_set` (the consumptions of an equipment in a case; source `assumption` when an assistant has no document).
:::

## Existing equipment

A skid added to a plant that is already there: the machines on site must stay in the model — the P&ID, the interlocks and the I/O list need them — but nobody must buy them again. Mark them **existing** with the field **scope** (`new` or `existing`; empty = new). It is a field of the model, not an attribute.

- **On an equipment**: every item of it is existing, unless the item has its own scope. **On an item**: its own scope wins, both ways — an existing pump with a new motor, a new transmitter on an existing tank.
- **On one instance of a typical** (four new trains and two existing ones): mark the instance; its objects and the lines of the instance follow it. An object of an instance has no scope of its own.
- **On a line** of the piping model (field `scope` of the line): a pipe already on site. A line is never marked by itself: a line between a new and an existing object is new until you mark it.
- **How to mark**: the field *scope* in the form of the equipment, of the item or of the line; the page **New or existing** (Tree › *New or existing…*, several at once, with a filter); the operation `scope_set` (`targets`: tags, `equipment:<id>`, `line:<number>`; `scope`: new or existing), with its preview, also for an AI (a proposal). `describe` says the scope of an item and where it comes from (`own`, `equipment`, `default`); the view `v_scope` lists every equipment, item and line with its scope.
- The Check counts what is existing in one line for information (`for information: existing … 2 equipment, 7 items, 3 lines`); connections, interlocks, setpoints and alarms of existing objects are checked as for new ones.
- On the P&ID existing objects and lines are grey, with the text EXISTING ([P&ID](help:pid#existing-objects-on-the-p-id)); the lists leave them out of the purchase ([Lists](help:lists#existing-objects-in-the-lists)).
- The scope is kept by Load, `verify`, a fork, a snapshot, delete and restore. A blueprint does not carry it (it is a template for a new plant). Projects without it work as before.

::: note
**AI:** separate the existing objects with `equipment_split` first (the tags stay), then mark the whole equipment with `scope_set`, then Generate. Do not delete an existing machine that an interlock or a loop uses: mark it. Mark before writing lists and RFQs.
:::

## Deleting, renaming and retiring

- **Delete** an equipment, a typical or one of their items (list button or the button at the end of the form). The dashboard first shows **what names the object** in the PFD, balance, control and piping models and what happens to each place; **Delete and clean up** then removes the record, cleans the references, saves the files and **loads them at once** (PFD, balance, control, piping). Deleting is deleting everywhere: nothing of it stays behind in a model file, and nothing goes without passing through the trash (**Restore**, below). The equipment or item is *retired*: it leaves the tree and the lists, its tag and id stay taken. When nothing names the object there is no page in between.

  | What names it | What happens |
  |---|---|
  | A line that ends at one of its nozzles | The line **stays** with its number, class and DN; that end becomes `open` — attach it again from [Connections](help:connections#lines-with-an-open-end) |
  | A line that passes through it (`inline`) | Taken out of the list; the line stays |
  | A tap that carries it; a tap placed `after` it | The tap stays, empty; the position is cleared |
  | An object mounted on one of its nozzles (`mounted_on`) | Cleared: the object is *to mount* again |
  | A motor or drive that drives it (`drives`) | Cleared |
  | A signal or power connection | Removed; the other end is orphan |
  | Setpoints, alarms, thresholds on it | Deleted with it |
  | A loop that uses it as `pv` or output; an interlock that targets it or names it in its logic; a copy (`same_as`) | **Not touched**, shown in red: correct them by hand, Check reports them |
  | A PFD stream that starts or ends at a deleted equipment | The stream **stays** with its number, fluid and recorded values; that end becomes `open` — give it another end in *PFD model* › **Streams** (choose the equipment or battery limit in `from` / `to`) or delete it. The PFD drawing hangs it on a small red *open* marker; Check warns |
  | A PFD stream whose **two** ends go (both on deleted equipment, or one deleted and the other already `open`) — for example a stream between two equipment of the same instance | **Deleted** with its balance values and compositions; a line that names it in `stream` loses it. All in the trash: Restore puts them back |
  | Its utility consumptions in the balance model | Deleted with it (in the trash) |
  | The plant states it goes through (control model, `equipment_states`) | Deleted with it (in the trash) |
  | Its place on a sheet of the P&ID; the TYP sheets and the lines of a deleted typical | Taken off; a sheet left empty is removed at the Load |
  | The lines of a typical drawn for a deleted instance | They go with the instance: their numbers are retired |

  The drawings and the lists are **not** regenerated: their tiles get a red dot, press Generate when you have finished. To replace an object by one of another class: add the new one, connect it, then delete the old one — or delete first and attach the open lines to the new nozzles.
- **Delete a PFD stream** (*PFD model* › *Streams*, Delete) or **a line** (*Piping* › *Lines*, Delete): the stream goes with its balance values and compositions, and a line that names it loses its `stream`; a line goes with what it carries (its in-line objects and taps are free again). Both go into the trash.
- **Restore**: what you delete from the dashboard is kept in the PFD model file (the last 50). *PFD model* › **Deleted objects** lists it with what comes back with it; **Restore** puts back the record with all its data — its tag returns at the Load — and what was taken away with it where it still fits: the ends of the lines and of the PFD streams that are still open, its setpoints, alarms, thresholds and plant states, its consumptions and the streams that went with it (with their values), the signal connections, the `drives` and `mounted_on` that pointed at it. What no longer fits is listed (`Not put back: the line that ended at … has another end now`); in-line places and taps are attached again by hand. Restore is refused when an object with the same class and name is in the model again. *Deleted objects* is the last part of the page *PFD model*. The red **×** next to Restore deletes an entry **for good**: a page says first what is lost (the object, the line ends that stay open, its control rows, its streams and values…), then **Delete for good** takes it out of the trash — Restore is no longer possible; its tags stay retired and are never given again. The operation `purge index=<n>` does the same.
- **Rename** an item: it keeps its tag (written in the file).
- **Revive**: adding an item with the same class and name in the same equipment gives the old tag back.
- Deleting an equipment retires all its items.
- **Clean orphans**: a project where objects were deleted with an older program (or a file changed by hand) may still name them — consumptions of an equipment that is gone, values of a stream that is gone, a stream with both ends `open`, a line whose `stream` is gone, plant states and control rows of what no object is. **Check** warns (`{n} orphan reference(s) in the model files, of what is gone: …`) and the tab **Status** shows **Clean orphans…**: the page lists each one and what happens; **Clean orphans** takes them out into the trash as one entry (`orphans cleaned (n)`), saves and loads the models. Restore of that entry puts them back as they were (orphans again). The operation `clean_orphans` does the same for an AI or the command line.
- A PFD model that still names a deleted equipment in a stream (a project of before 0.15.3, or a file changed by hand) is opened by the next **Load**: those ends become `open`, the Load says how many, and *Restore* of that equipment still connects them again. An id that never existed stays an error.
- A rename or a new item is local to the file until you press **Load**; a deletion is loaded at once.

::: example
**The feed tank, step by step**

Project 15P-DRY, cell 30 *Drying*, units 010 *Feed* and 020 *Evaporation* are loaded (see [BFD model](help:bfd-model)). Equipment *Feed tank* is created in unit 30010 and loaded: it is `#1`.

1. **PFD model** → choose `#1 Feed tank` in *Tagged items* → **Open** → **+ New**. In the tree open *vessels* and press **TK**.
2. `name` = `Feed tank`, `service` = `Feed buffer before the evaporator`. In the attributes fill `volume_total` = 5 (m3), `operating_temperature`: design 60, target 50, min 40, max 60 (°C), `shell_material` = `AISI 316L`, `insulation` = `heat conservation`. The inlet, outlet and other default components are already in the table. **Save**.
3. **+ New** → *machines › pumps › PU*: `name` = `Feed pump`, `service` = `Product transfer to the evaporator`. For `flow` fill design 400, target 350, min 20, max 400, source `assumption`; for `pump_type` choose `lobe`. In *components* the `suction` and `discharge` nozzles are suggested. **Save**.
4. **+ New** → *valves › automatic on/off valves › XV*: `name` = `Feed valve`. **Save**.
5. **+ New** → *instruments › level › LS*: `name` = `High level`; in the attributes, the first row is `switch_function`: choose `high`. **Save**.
6. **+ New** → *instruments › temperature › TT*: `name` = `Tank temperature`. **Save**.
7. **+ New** → *control › LOOP*: `name` = `Tank temperature controller`, `pv` = `Tank temperature`, and in `outputs` the line `"Feed valve" 0 100 direct` (the quotes because of the space). **Save**.
8. Dashboard → **Load** on the PFD tile. The Last action box lists the new tags: `30010TK001`, `30010PU001`, `30010XV001`, `30010LS001`, `30010TT001`, `30010TIC001`. The loop took its letters from the temperature transmitter.
9. Add a motor: **+ New** → *electrical › MO*: `name` = `Pump motor`, `drives` = `Feed pump`. **Save**, **Load**: `30010MO001`. Open the pump: the form says "Driven by: 30010MO001 Pump motor".
10. **Check**. Typical warnings: the required components (nozzles) missing on some items, and "its equipment has no plant states" until the Control model is filled in.

The pump in the file looks like this:

```
{"class": "PU", "name": "Feed pump", "service": "Product transfer to the evaporator",
 "components": [{"name": "N1", "kind": "nozzle", "role": "suction", "direction": "in"},
                {"name": "N2", "kind": "nozzle", "role": "discharge", "direction": "out"}],
 "attrs": {"flow": {"design": 400, "target": 350, "min": 20, "max": 400,
                    "uom": "kg/h", "source": "assumption"},
           "pump_type": "lobe"}}
```

An on/off valve (`XV`) is used as the loop output only to keep the example short; a real temperature loop would drive a control valve (`TV`).
:::

::: note
**Where you are.** Every model page has a path at the top (*Dashboard › PFD model › Cell 30 › Unit 30010 › Equipment › #1 Feed tank › 30010PU001 Feed pump › edit*): each part is a link to that level, so you can go up without losing your place.
:::
