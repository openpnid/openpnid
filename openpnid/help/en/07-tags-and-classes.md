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
- **Another unit**: the tag carries the unit, so an item moved into an equipment of another unit — or an equipment, or an instance of a typical, moved to another unit with its items — becomes a new item with a tag of the new unit (`30010HV001` moved to unit 30020 takes the next number of the HV counter of 30020, e.g. `30020HV004`); the old tag is retired (the Load says "now in unit … a new object with a new tag"). Inside the same unit an item moves to another equipment and keeps its tag.
- **A record copied in the JSON with its tag**: the object the database knows under that name keeps the tag, the copy is refused ("tag … twice in the file — remove 'tag' from the copy"). The dashboard's *duplicate* removes the tag for you.
- **A tag changed by hand** in the file: refused ("a tag is not changed by hand in the model file: put back …"); two tags **exchanged** by hand: refused ("tags are not exchanged by hand"). **A retired tag** given to another object: refused.
- A **loop** keeps its number when its pv changes class: only the letters change (`TIC001` → `LIC001`), on every computer.

::: detail
**Rules and exceptions**

- `tag` (and the older `seq`, still read and replaced by `tag` at the next Load) belongs to the items of a plain equipment and to the `tags` of an instance, never to the master objects of a [typical](help:typicals): the load refuses it with `typical {code}: 'seq' / 'tag' are not allowed in a master object (tags belong to the instances: 'tags' of each instance)`.
- In an instance of a typical the objects are matched by role. If you remove an object from the master, the instances retire it at the next load of the PFD model, with or without prune (`Retired (no longer in the typical): …`). If a role changes class, the old object is retired and the new one gets a new tag.
- An item that you move to another equipment of the same unit keeps its tag. Moved to **another unit** it is a new item with a new tag (above): the attributes come along in the file, but the other files — the control model (setpoints, alarms, interlocks, loops), the lines of the piping model — still name the old tag, and Check lists them as references to a deleted object. Write the new tag there.
- Deleting an equipment retires its items at the next load with prune.
:::

**AI:** the operation `item_move` moves an item to another equipment with the motor and the drive that drive it and what is mounted on it; `equipment_split` makes a new equipment of the same unit and moves the items named into it; `drives_set` says which machine a motor or a drive drives. In another unit the tags change as above, and an assistant's move waits for your approval on the page Requests; the answer lists what still names an old tag.

## The class tree

The class picker of a new tagged item is a tree **category › family › class**. Each level opens into the next; the search box accepts a code or words (`level`, `pump`). The class selector of the form groups the same classes by category.

| Category | Families and classes |
|---|---|
| **machines** | pumps `PU` (any type; the motor is a separate `MO`), `HOM` homogenizer; compressors and fans `CP` compressor/blower, `FN` fan; ejectors `EJ` steam ejector; agitators and mixers `AG`, `MX`; conveyors `CNV`; feeders `FDR` solids feeder (screw, loss-in-weight, belt, vibratory, rotary valve); size reduction `MIL` mill / crusher; forming machines `FRM` (extruder, pelletizer, granulator, tablet or briquetting press); turbines and engines `TUR` turbine (steam, gas), `ENG` combustion engine |
| **vessels** | tanks `TK` tank / vessel; reactors `RX` reactor; columns `COL` column (distillation, absorption, stripping, extraction, scrubbing); silos and hoppers `SIL` silo / hopper / bin; autoclaves `ACL` autoclave / sterilizer |
| **separation** | cyclones `CY`; filters and strainers `FLT` filter, `SR` strainer; centrifuges `CF`; separators `SEP` (gravity, coalescer, scrubber, knock-out, electrostatic, clarifier…); screens `SCR` screen / sieve |
| **heat transfer** | heat exchangers `HE` (any type); evaporators `EV` (separate vapour and concentrate outlets) and `EW` (rising wiped film: one outlet for product and vapour, rotor shaft); dryers `DY`; electric heaters `HT`; cooling towers `CT`; heat pumps `HP` (chiller or heat recovery); boilers and burners `BLR` boiler / steam generator, `BRN` burner (mounted on its boiler, as an agitator on its tank); furnaces and oxidizers `FUR` furnace / fired heater, `TOX` thermal oxidizer / incinerator; steam injection and desuperheating `DSI` direct steam injector, `DSH` desuperheater (in line) |
| **valves** | manual and check valves `HV`, `CV`; automatic on/off valves `XV`; control valves `TV` temperature, `PV` pressure, `LV` level, `FV` flow; safety devices `PSV` pressure safety valve, `PSE` rupture disc, `PVRV` pressure / vacuum relief valve (breather, mounted on a vent nozzle), `FA` flame arrester (in line, or at the end of a vent), `VB` vacuum breaker; regulators and restrictions `PCV` self-acting pressure regulator, `TCV` self-acting temperature regulator (2-way or 3-way), `FCV` self-acting flow regulator, `RO` restriction orifice; steam traps and sampling `STR`, `SMP` |
| **instruments** | temperature `TE` element, `TT` transmitter, `TI` local indicator, `TS` switch; pressure `PE`, `PT`, `PI` local gauge, `PDT` differential transmitter, `PS` switch, `PDS` differential switch, `PDI` local differential gauge; level `LE`, `LT`, `LI` local indicator, `LS`; flow `FE`, `FT`, `FI` local indicator, `FQ` totalizer, `FS`; analysis `AE`, `AT`, `DE`, `DT` density, `MT` moisture; quantity, time and radiation `QT`, `QI` local counter, `KT` timer, `RT` radiation; weight and speed `WT`, `ST`; position `ZT` transmitter, `ZS` limit switch; machine monitoring `VE`, `VT`, `VS` vibration; combustion `BE` flame detector, `BS` flame switch (`switch_function` flame on or flame failure); operator devices `HS` hand switch |
| **control** | `LOOP` control loop (letters from the PV), `CALC` calculated variable (soft sensor, no hardware) |
| **electrical** | `MO` motor, `VSD` variable speed drive, `GEN` electric generator |
| **utilities and safety** | flares `FLR`; water treatment `UVU` UV unit, `OZG` ozone generator; safety equipment `SSH` safety shower / eye wash; lifting `CRN` crane / hoist |
| **packages and filling** | `PK` package unit / skid, `DF` drum / can filling station, `SCL` weighing scale, `BBS` big bag discharge station |
| **piping fittings** | `TEE` tee (branch point of the lines), `RED` reducer (change of DN), `CAP` cap / plug / blind flange (closes a free nozzle or a tap of a line and holds its size and connection: [PFD model](help:pfd-model#mounted-objects)) — functional objects with a normal tag, behaviour *fitting*: drawn in the P&ID, left out of the equipment list and the RFQs ([Piping and lines](help:piping)); `FX` flexible connection (a hose, a vibration damper at a pump or a fan, an expansion bellows: one class, the attribute `type` says which) and `SG` sight glass (the in-line flow indicator) — real in-line items like the valves: passive, with a datasheet, in the equipment list; `SLN` silencer (in line), `FNL` tundish / drain funnel, `PIG` pig launcher / receiver |

The list with the default [behaviour](help:control#behaviours) of each class is in [Classes](help:ref-classes). The class decides the tag letters, the default behaviour (what the control model expects: nothing, a setpoint, alarms…), the attributes of the form and the standard components. A class that is in the catalog but not in the tree appears under *other*. A class that is not in the catalog at all is an error of `check`: `{tag}: class code '{class_code}' not in the catalog`.

**Which class for a reactor, a column, a separator.** A vessel where a reaction happens is a reactor `RX`, not a tank: it has the attributes and the nozzles of a tank for agitation and jacket (same keys: `jacket`, `jacket_fluid`, the roles `agitator`, `jacket_in`, `jacket_out`), the reaction on top (`reactor_type`, `exothermic`…) and the design rules of a vessel; its symbol is the jacketed agitated vessel, or *agitated*, *jacketed*, *plain* in the box Symbol — with an agitator `AG` mounted on it, the symbol without its own agitator. A separator is `SEP` (its `type` chooses the symbol: gravity drum, scrubber, knock-out, electrostatic, clarifier); the tank with the symbol *separator* stays for the projects that use it. Motor current, power and voltage are attributes of the motor `MO`, not instruments. The codes of the forming machines, turbines, engines, furnaces, oxidizers, flares, pig traps, autoclaves, UV units, ozone generators, cranes, safety showers, silencers, funnels, steam injectors, desuperheaters, big bag stations and of `MT`, `QT`, `QI`, `KT`, `RT` are a proposal still to be confirmed: an object made with one of them may have to change class if the code changes.

::: detail
**Class and behaviour are different things.** Switches (`LS`, `PS`, `PDS`, `TS`, `FS`, `ZS`) have the behaviour *switch*, transmitters the behaviour *probe*, `PU`, `XV` and the other devices that can be started or opened the behaviour *active*. You can change the behaviour of one item in the field **behaviour** of its form; leave it empty for the catalog default. Changing the class in an existing item changes the attribute table: save, then edit again.

**Which class for an electric power meter, a gas detector.** Both are a `QT` (`QI` with its reading on the spot): the attribute `quantity_type` says which — *counter / totalizer*, *electric power meter*, *gas detector* — and the values of each are in the form: the measured gas, the principle, the range (% LEL, ppm, % vol) and the two alarm levels of a detector (safety parameters); the network, the voltage, the current transformers and the accuracy class of a meter. An analyser on a process stream (pH, O2, moisture) is an `AT`.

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

## Propose a new class

Your field may use an apparatus OpenPnID does not know. First look for a class that is close: often a **type** or **variant** of one of them (the attribute *type* of the class) says it, and the client tag gives it your own name. A new class enters only the standard catalog, made by the maintainers, with everything a class carries — attributes, nozzles, a symbol drawn from the standards, its datasheet, its DEXPI class.

Tab **Settings** › *Propose a new class…* ([the page](page:/propose-class)):

1. **Is it really missing?** Write the name and what it does, **Find the closest classes**: the table shows the classes closest to it and why (the same words, a type of it, the same family, the same DEXPI class).
2. **The proposal**: eight boxes, each with what is meant — *What it is* (name, what it does, equipment / instrument / valve or fitting, where it sits, family, a code you would like, states, types), *Your field* (and its standards), *Why not a class there is*, *Attributes* (one per line: `key; unit; choice1/choice2; required; default=…; safety`), *Nozzles and components* (one per line: `role; in|out|in/out; how many; description`), *Symbol* (standard, figure, size, where the nozzles sit, a sketch), *Datasheet*, *DEXPI, rules, example*.
3. **Write proposal**: the file goes to `00_management/class_proposals/<name>.json` of the project (never over another one): **Download the file** and **Open an issue** — the template *New class* of the repository asks for it, with the sketches and datasheets it names.

Nothing in the catalog or in the project changes. The code is always decided by the maintainers: the one you write is a wish. The issue stays public, so users of the same field can comment. An assistant can do the same with you: operation `class_closest` first, then `class_propose`, which writes the same file.

::: example
**New items in the Feed tank**

1. **PFD model** › *Equipment* › **Feed tank** (unit 010) › *N items* › **+ New**: open *machines › pumps* and click `PU`. Name "Feed pump", **Save**.
2. Again **+ New**: *vessels* `TK` "Feed tank", *valves › automatic on/off valves* `XV` "Feed valve", *instruments › level* `LS` "High level switch" with `switch_function = high`, *instruments › temperature* `TT` "Feed temperature", *valves › control valves* `TV` "Steam valve".
3. Press **Load** on the PFD tile. The output says `New tags assigned: 30010PU001, 30010TK001, 30010XV001, 30010LS001, 30010TT001, 30010TV001`.
4. Add a loop: class `LOOP` "Feed temperature control", **pv** `Feed temperature` (the name of an object of the same equipment, or the tag), **outputs** `Steam valve`. The tag after Load is `30010TIC001`: `T` from the `TT` pv.
5. Delete "High level switch" in the form (**Delete this tagged item**), then **Load**. `tags --deleted` shows `30010LS001 … [DELETED]`. If you create a level switch with another name now, it is `30010LS002`; with exactly the name "High level switch" the old `30010LS001` is revived.
:::
