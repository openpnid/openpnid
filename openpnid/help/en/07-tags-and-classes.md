---
title: Tags and classes
summary: How a 15P tag is built and assigned, the class tree, loop and calculated-variable letters, retired tags, and the renames after a migration.
group: Building the project
---

Every tagged item of the plant (a tank, a pump, a valve, a probe, a loop) has a **class** and a **15P tag**. You choose the class; the database assigns the tag the first time the PFD model is loaded. The tag is derived from the cell, the unit, the class letters and a counter, it is never typed by hand, and it is the name every other part of the project uses: the control model, the interlocks, the lists and the drawings refer to the object by its tag.

::: quick
**Do this**

1. **PFD model** › *Equipment* › the button *N items* of an equipment › **+ New**. Choose the class in the tree *category › family › class* (there is a search box), then give a name and save.
2. Press **Load** on the PFD tile: the database assigns the tag (for instance `30010PU001`) and writes it into the item in the file (`tag`). Until then the form says the tag is assigned at the next Load.
3. Refer to the item by this tag in the control model. The pickers of the Control model list the tags from the database, so load the PFD model first.
4. Removing an item retires its tag for ever: the number is never reused (the file keeps it in `retired`). **Renaming** an item or moving it to another equipment keeps its tag.
5. A project made with a version of years ago may carry tags that a later version changed: [Projects of older versions](help:older-projects).
:::

## The 15P tag

A tag is `cell + unit + letters + number`:

| Part | Example | Where it comes from |
|---|---|---|
| Cell | `30` | the code of the cell in the BFD model (2 digits) |
| Unit | `010` | the code of the unit in the BFD model (3 digits) |
| Letters | `PU` | the class code; for loops and calculated variables see [Tag letters of loops and calculated variables](help:tags-and-classes#tag-letters-of-loops-and-calculated-variables) |
| Number | `001` | the counter of the unit, 3 digits |

So `30010PU001` is the first pump of unit 010 "Feed" in cell 30 "Drying". The tag is never stored: it is built on the fly (view `v_tag`) from the cell, the unit, the letters and the number. The format is checked wherever a tag is read: 2 digits, 3 digits, 2 to 6 capital letters, 3 digits. Keep the cell codes at two digits and the unit codes at three, or the control model will not accept the tags.

You see the tags in the [Tree](help:tree) (every tag opens its card), in the command `openpnid tags` (equipment list; `--attrs` adds the attributes, `--deleted` the retired tags), and in every table that has a *tag* column. In the Tree the tag links are blue for equipment and instruments, green for switches and orange for loops and calculated variables.

## Counters

The number comes from a counter **per unit and class**. It starts at 001, only goes up and is never recycled.

- The first pump of unit 30010 is `30010PU001`, the second `30010PU002`; the first tank is `30010TK001` (a different class, a different counter); the first pump of unit 30020 "Evaporation" is `30020PU001`.
- Each switch class counts on its own: `30010LS001` and `30010PS001` can both exist.
- All the loops of a unit share **one** counter, whatever their letters: `30010TIC001`, `30010LIC002`, `30010MOIC003`.
- All the calculated variables of a unit share one counter too (`30010MOCALC001`).
- Two loops on the same sensor are allowed; they just get two numbers.
- **An instrument of an existing loop** can take the number of the loop: the operation `item_add` with `loop` (an AI, or `openpnid do item_add … loop=30010TIC003`) writes that number into the new item when it is free for its class in its unit (`30010PT003` for a pressure transmitter of the loop `30010TIC003`), and the Load gives it. When it is taken (the same letters in the same loop) nothing is chosen for you: the next number of the counter, and a warning — no suffix A/B. An existing tag is never renumbered. A duplicate or a *same as* copy gets the next number of the counter.

The tag is assigned when an item is new in a loaded PFD model, in the order of the file. The counter is advanced at that moment, so a number that was used once is gone even if the item is deleted a moment later.

## Retired tags and renames of items

When you delete an item and load the PFD model (the dashboard loads with **--prune**: the file is the complete PFD), the item is not erased: it is marked deleted and its tag is **retired**. `openpnid tags --deleted` lists it with `[DELETED]`; the load reports `sub_equipment 30010LS002 (soft — tag number retired)`. Its number is never given to another object.

The Load writes the tag into each item (`"tag"`), into each instance of a typical (`"tags"`, by role) and the retired ones into `"retired"` at the end of `pfd_model.json`. The database finds an item by the **tag of the file** first, then (for an item without a tag yet) by (equipment, class, name), or by role in a typical. So:

- **Another name, another equipment**: the same item, the same tag.
- **Same class, same name again** (an item deleted and added again without its tag): the retired item is revived and gets its old tag back.
- **Another class**: a new item with a new tag; the old tag is retired (the Load says "the class is now … a new object with a new tag").
- **A record copied in the JSON with its tag**: the object the database knows under that name keeps the tag, the copy is refused ("tag … twice in the file — remove 'tag' from the copy"). The dashboard's *duplicate* removes the tag for you.
- **A tag changed by hand** in the file: refused ("a tag is not changed by hand in the model file: put back …"); two tags **exchanged** by hand: refused ("tags are not exchanged by hand"). **A retired tag** given to another object: refused.
- A **loop** keeps its number when its pv changes class: only the letters change (`TIC001` → `LIC001`), on every computer.

::: detail
**Rules and exceptions**

- `tag` (and the older `seq`, still read and replaced by `tag` at the next Load) belongs to the items of a plain equipment and to the `tags` of an instance, never to the master objects of a [typical](help:typicals): the load refuses it with `typical {code}: 'seq' / 'tag' are not allowed in a master object (tags belong to the instances: 'tags' of each instance)`.
- In an instance of a typical the objects are matched by role. If you remove an object from the master, the instances retire it at the next load of the PFD model, with or without prune (`Retired (no longer in the typical): …`). If a role changes class, the old object is retired and the new one gets a new tag.
- An item that you move to another equipment keeps its tag (and its unit: the tag does not change when the equipment moves to another unit).
- Deleting an equipment retires its items at the next load with prune.
:::

## The class tree

The class picker of a new tagged item is a tree **category › family › class**. Each level opens into the next; the search box accepts a code or words (`level`, `pump`). The class selector of the form groups the same classes by category.

| Category | Families and classes |
|---|---|
| **machines** | pumps `PU` (any type; the motor is a separate `MO`); compressors and fans `CP` compressor/blower, `FN` fan; ejectors `EJ` steam ejector; agitators and mixers `AG`, `MX`; conveyors `CNV` |
| **vessels** | `TK` tank / vessel |
| **separation** | cyclones `CY`; filters and strainers `FLT` filter, `SR` strainer; centrifuges `CF` |
| **heat transfer** | heat exchangers `HE` (any type); evaporators `EV` (separate vapour and concentrate outlets) and `EW` (rising wiped film: one outlet for product and vapour, rotor shaft); dryers `DY`; electric heaters `HT`; cooling towers `CT`; heat pumps `HP` (chiller or heat recovery) |
| **valves** | manual and check valves `HV`, `CV`; automatic on/off valves `XV`; control valves `TV` temperature, `PV` pressure, `LV` level, `FV` flow; safety devices `PSV` pressure safety valve, `PSE` rupture disc; regulators and restrictions `PCV` self-acting pressure regulator, `RO` restriction orifice; steam traps and sampling `STR`, `SMP` |
| **instruments** | temperature `TE` element, `TT` transmitter, `TI` local indicator, `TS` switch; pressure `PE`, `PT`, `PI` local gauge, `PDT` differential transmitter, `PS` switch, `PDS` differential switch; level `LE`, `LT`, `LI` local indicator, `LS`; flow `FE`, `FT`, `FI` local indicator, `FQ` totalizer, `FS`; analysis `AE`, `AT`; weight and speed `WT`, `ST`; position `ZT` transmitter, `ZS` limit switch; operator devices `HS` hand switch |
| **control** | `LOOP` control loop (letters from the PV), `CALC` calculated variable (soft sensor, no hardware) |
| **electrical** | `MO` motor, `VSD` variable speed drive |
| **packages and filling** | `PK` package unit / skid, `DF` drum / can filling station, `SCL` weighing scale |
| **piping fittings** | `TEE` tee (branch point of the lines), `RED` reducer (change of DN), `CAP` cap / plug / blind flange (closes a free nozzle or a tap of a line and holds its size and connection: [PFD model](help:pfd-model#mounted-objects)) — functional objects with a normal tag, behaviour *fitting*: drawn in the P&ID, left out of the equipment list and the RFQs ([Piping and lines](help:piping)); `FX` flexible connection (a hose, a vibration damper at a pump or a fan, an expansion bellows: one class, the attribute `type` says which) and `SG` sight glass (the in-line flow indicator) — real in-line items like the valves: passive, with a datasheet, in the equipment list |

The list with the default [behaviour](help:control#behaviours) of each class is in [Classes](help:ref-classes). The class decides the tag letters, the default behaviour (what the control model expects: nothing, a setpoint, alarms…), the attributes of the form and the standard components. A class that is in the catalog but not in the tree appears under *other*. A class that is not in the catalog at all is an error of `check`: `{tag}: class code '{class_code}' not in the catalog`.

::: detail
**Class and behaviour are different things.** Switches (`LS`, `PS`, `PDS`, `TS`, `FS`, `ZS`) have the behaviour *switch*, transmitters the behaviour *probe*, `PU`, `XV` and the other devices that can be started or opened the behaviour *active*. You can change the behaviour of one item in the field **behaviour** of its form; leave it empty for the catalog default. Changing the class in an existing item changes the attribute table: save, then edit again.

The motor `MO` and the drive `VSD` belong to the *drive* behaviour: they have no setpoint of their own; the command is on the machine they serve (field **drives**).

**I indicates, T transmits.** `TI`, `PI`, `LI` and `FI` are **local indicators**: a thermometer, a pressure gauge, a level glass, a rotameter — mechanical or digital, read in the field and unknown to the PLC. Their behaviour is *passive*: a bubble in the P&ID, a tag and a datasheet, but no signal component (so nothing to connect in Connections and no row in the I/O list), no alarms or thresholds, and they cannot be the pv of a loop. Their attribute `indicator_type` says what they are (`Bourdon tube`, `bimetal`, `digital (battery)`…). An instrument that shows the value **and** sends it is a transmitter (`TT`, `PT`, `LT`, `FT`) with the attribute `local_display` = `yes`. For a customer who writes `PG` and `TG`, use the client tag.
:::

## Tag letters of loops and calculated variables

For most classes the letters are the class code. Two classes are different.

**LOOP** — the letters come from the **pv** (the sensor the loop controls) plus `IC`:

| Class of the pv | Letters of the loop |
|---|---|
| `TT`, `TE` | `TIC` |
| `PT`, `PE` | `PIC` |
| `PDT` | `PDIC` |
| `LT`, `LE` | `LIC` |
| `FT`, `FE`, `FQ` | `FIC` |
| `AT`, `AE` | `AIC` |
| `WT` | `WIC` |
| `ST` | `SIC` |
| `ZT` | `ZIC` |

If the pv is a calculated variable (`CALC`) there is no letter to derive: fill the field **letters** of the loop by hand (`MOIC` for a moisture loop). Without them the load assigns the plain class letters (`30010LOOP003`) and `check` says `{tag}: tag letters unknown — give the pv sensor (LT -> LIC) or, for a calculated pv, the field letters (e.g. MOIC)`. The letters are 2 to 6 capital letters; anything else is refused with `{name}: letters '{letters}' must be 2 to 6 capital letters (e.g. LIC, PDIC, MOIC)`.

**CALC** — the letters are by default `CALC`; give the measured variable in **letters** (`MOCALC` for the calculated moisture) to get `30010MOCALC001`.

::: warning
The letters are part of the tag. If you change the pv of a loop to a sensor of another class, or edit **letters**, the **tag changes** (the number stays: `30010LOOP003` becomes `30010MOIC003`). No rename is recorded for such a change, and the rows of the control model that carry the old tag stop loading with `sub_equipment '30010LOOP003' not found`. Give the pv and the letters of a loop before you use its tag in the control model.
:::

## Client tag

The field **tag_client** of a tagged item holds the tag your client uses (`260PU_02`). It is shown in `openpnid tags` (in brackets after the 15P tag), in the card of the item and in the views `v_sub_equipment` and `v_tag`. It is only a label: it is not checked, not used for lookups and never replaces the 15P tag. The master objects of a typical do not offer it (the instances would share one client tag).

::: example
**New items in the Feed tank**

1. **PFD model** › *Equipment* › **Feed tank** (unit 010) › *N items* › **+ New**: open *machines › pumps* and click `PU`. Name "Feed pump", **Save**.
2. Again **+ New**: *vessels* `TK` "Feed tank", *valves › automatic on/off valves* `XV` "Feed valve", *instruments › level* `LS` "High level switch" with `switch_function = high`, *instruments › temperature* `TT` "Feed temperature", *valves › control valves* `TV` "Steam valve".
3. Press **Load** on the PFD tile. The output says `New tags assigned: 30010PU001, 30010TK001, 30010XV001, 30010LS001, 30010TT001, 30010TV001`.
4. Add a loop: class `LOOP` "Feed temperature control", **pv** `Feed temperature` (the name of an object of the same equipment, or the tag), **outputs** `Steam valve`. The tag after Load is `30010TIC001`: `T` from the `TT` pv.
5. Delete "High level switch" in the form (**Delete this tagged item**), then **Load**. `tags --deleted` shows `30010LS001 … [DELETED]`. If you create a level switch with another name now, it is `30010LS002`; with exactly the name "High level switch" the old `30010LS001` is revived.
:::
