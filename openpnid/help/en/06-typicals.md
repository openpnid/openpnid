---
title: Typicals
summary: Define a block once and use it many times: the typical master, its roles, instances, ports and references from the Control model.
group: Building the project
---

A **typical** is an equipment that exists several times in the plant, identical each time: two evaporation stages, four filling lines, three identical vacuum systems. You describe it **once** (the master) and then create **instances**. At Load the toolchain expands every instance into real equipment with its own tags, so the lists, the tree and the P&ID show each train as a normal equipment. You never copy and edit the same block twice, and the instances cannot drift apart.

::: quick
**Make a typical in six steps**

1. **PFD model** → **Typicals** → **+ New**: `code` = `EVAP_STAGE` (uppercase), `name`, optional ports (a row each). **Save**.
2. In the list press **N items** (the typical's objects) → **+ New**: choose the class, give a `role` (`feed_pump`) and a `name` with `{n}` ("Feed pump {n}"). Repeat for every object of the block.
3. **Equipment (PFD blocks)** → **+ New**: choose the `unit`, a `name` ("Stage 1"), set `typical` = `EVAP_STAGE` and `n` = `1`. **Save**.
4. Do the same for "Stage 2" with `n` = `2`. The block is not copied: each instance is only a name, a unit and a number.
5. Dashboard → **Load** the PFD tile: each instance gets its own tags (`30020EV001`, `30020EV002`...).
6. In the [Control](help:control) model refer to the objects as `EVAP_STAGE.level_high`, then **Load** the Control tile. Each reference works on every instance.

Already have a finished equipment that you now need twice? Use [Typicalize](help:typicals#typicalize-an-existing-equipment) instead of rebuilding it.
:::

## The master

The master is a `typicals` record plus its objects. Both are in the PFD model file; the objects of a typical have the same form as the [tagged items](help:pfd-model#the-tagged-item-form) of an equipment.

**Typicals** (the block itself)

| Field | What it is | Notes |
|---|---|---|
| `code` | The typical code | Required. Key. Uppercase letters, digits and `_` (`EVAP_STAGE`). It is the prefix of the roles: `EVAP_STAGE.feed_pump` |
| `name` | The name | Required |
| `description` | A free description | |
| `ports` | The connection points of the block towards the outside | A table, a row per port: code, direction, name, kind, service, DN, description. See [Ports](help:typicals#ports) |

**Typical objects** (the items of the master). In the list of typicals the button **N items** opens them.

| Field | What it is | Notes |
|---|---|---|
| `class` | The class | Required. Same class tree as in the PFD model |
| `role` | The role of the object inside the typical | Required. Key. Lowercase letters, digits and `_`, no spaces, starting with a letter (`feed_pump`). Unique in the typical. The Control model refers to the object as `TYPICAL.role`. Written as you like, it is put right when you save (and at the Load, in the file): `Product Outlet-Valve` becomes `product_outlet_valve`, accents go (`è` → `e`), a leading digit gets `role_`; left empty, it is made from the name |
| `name` | The object name | Required. Use `{n}` for the instance number: "Feed pump {n}" becomes "Feed pump 1" in Stage 1 |
| `service`, `model`, `behaviour`, `optional` | As for any tagged item | See [PFD model](help:pfd-model#the-tagged-item-form) |
| `drives` | The machine this driver serves | Only for `MO` and `VSD`. Use the **role** of the machine in this typical |
| `pv`, `outputs`, `letters` | The loop (`LOOP`) and the calculated variable (`CALC`) | Use **roles**. A real tag is accepted only for an object outside the typical |
| `components`, `attrs` | Components and attributes | The same tables as for a normal item. Every instance gets the same values |
| `same_as` | Another object of this typical that this one is identical to | The **role** of the master, same class. See [Same as in a typical](help:typicals#same-as-in-a-typical) |

The form of a master object has no `tag` and no `tag_client`: tags belong to the instances. The Load writes them on each instance, by role (`"tags": {"evaporator": "30020EV001", "feed_pump": "30020PU001", …}`); a `tag` or `seq` on a master object is refused at Load with "'seq' / 'tag' are not allowed in a master object (tags belong to the instances: 'tags' of each instance)". When you add an object to the master, every instance gets a new tag for it in its `tags`; when you remove one, its tags go to `retired`.

## Instances

An instance is a row of **Equipment (PFD blocks)** with two extra fields.

| Field | What it is | Notes |
|---|---|---|
| `typical` | The typical this equipment is an instance of | Chosen from the typicals of the file |
| `n` | The instance number | Required with `typical`. Replaces `{n}` in the names. It should be different for each instance of the same typical |

The instance has its own `unit` and `name` ("Stage 1"). Its list row has the button **typical EVAP_STAGE n=1** instead of the item count; pressing it shows a note saying that the equipment is instance n of the typical and that its items come from the master and cannot be edited there, with a button **edit the typical EVAP_STAGE**.

An instance can only be created from an equipment that holds **no tagged items of its own**. Otherwise the form is refused:

| Message | Meaning |
|---|---|
| `an instance of a typical has no tagged items of its own: remove the N items of this equipment first (or move them into the typical), then set 'typical'` | The equipment already has items. Delete them, or use Typicalize |
| `n (instance number) is required with a typical` | `n` is empty |

::: detail
An assistant adds an instance with the operation `equipment_add`, giving `typical` ([Working with an AI](help:ai)).

**Instances are always identical to the master**

You cannot change one object of one instance. This is the point of a typical, and it has two consequences:

- A difference between stages (a bigger pump on Stage 2) means that Stage 2 is **not** an instance of that typical: make a second typical, or keep it as a normal equipment.
- When you edit the master, every instance changes at the next Load. If you edit a value and one instance still shows the old one, that instance has not been loaded yet; Check reports it (see below).

Instances may be in different units: the unit of the instance decides the unit digits of its tags, so Stage 1 in unit 020 and Stage 3 in unit 030 give `30020EV001` and `30030EV001`.
:::

## What the Load does

The Load of the PFD model expands each instance, in this order of ideas:

1. For each instance it looks at the objects of the master.
2. It matches them with the objects the instance already has **by role** (not by name). An object that exists keeps its tag; a new object gets the next number of its class in the instance's unit (`tag_sequence`, never reused); the name is the master name with `{n}` replaced.
3. An object that is no longer in the master is **retired**: it leaves the tree and the lists, and its tag is not reused. The Last action box says "Retired (no longer in the typical): 30020LS002, ...".
4. The instance gets the attributes, components, drives and loops of the master.

Because the match is by role, you can **rename an object** freely ("Feed pump {n}" to "Charge pump {n}"): the tag stays. If you rename the **role**, the old object is retired and a new one with a new tag is created. Choose roles once and keep them.

The Load reports, as warnings, the things it noticed:

| Message | Meaning |
|---|---|
| `typical EVAP_STAGE: name 'Feed pump' has no '{n}' — every instance will have the same object name` | Add `{n}` to the name, otherwise the instances show the same name (their tags still differ) |
| `typical EVAP_STAGE: instance n = 1 used by 'Stage 1' and 'Stage 2'` | Two instances have the same number |
| `typical X: role 'feed_pump' twice` (stops the Load) | Two objects of the master have the same role |
| `typical X: object 'name' needs a role (lowercase, no spaces, e.g. feed_pump)` (stops the Load) | A master object has no role |
| `typical 'X': code must be UPPERCASE letters, digits and _ (it prefixes the roles: X.role)` (stops the Load) | The code has lowercase letters or spaces |
| `equipment 'Stage 1': typical 'X' not in the model's 'typicals'` (stops the Load) | The instance points to a typical that is not in the file |
| `equipment 'Stage 1' is an instance of X and must not have its own 'sub' — edit the typical` (stops the Load) | The file has both `typical` and items in the same equipment (only possible by editing the raw JSON) |
| `equipment 'Stage 1' (typical X) needs 'n' (instance number)` (stops the Load) | `n` is missing |

## References from the Control model

The [Control](help:control) model refers to objects by tag. An object inside a typical has a different tag in every instance, so you refer to it by its **role**: `EVAP_STAGE.level_high`. The same row then works on every instance. Where a tag is accepted (an alarm, a setpoint or a threshold on an object, the target or a term of an interlock...), `TYPICAL.role` is accepted too, and the choice lists of the forms offer the roles with the note "(every instance)".

- **Expansion.** At the Load of the Control model each `TYPICAL.role` row is expanded into one row per instance that exists at that time. The rows are marked as coming from the typical in the database (`from_typical`) and are replaced on every Load.
- **After adding an instance, load the Control model again.** The Control model is loaded after the PFD model. Stage 3 gets its alarms and setpoints only at the next Load of the Control tile.
- **Real tags are refused for instance objects.** A row that names a tag of an instance object (`30020LS001`) stops the Load with "`30020LS001` belongs to an instance of typical EVAP_STAGE: refer to it as EVAP_STAGE.role (edit the typical)". Use the role.
- **From inside the typical you may use only its own roles** (or real tags of objects outside it): "can only use roles of EVAP_STAGE (or real tags of external objects)". A reference to a role that does not exist stops the Load with "role 'x' not in typical EVAP_STAGE".
- **Plant states** can be given for every instance at once: a row of `equipment_states` takes `typical` = `EVAP_STAGE` instead of an equipment number. If the typical has no instance the Load says "equipment_states: typical 'EVAP_STAGE' has no instance (or does not exist)".
- Inside the master, the loop fields `pv`, `outputs` and `drives` also use roles; the Load turns them into the tags of each instance.

## Lines of a typical

A line between two objects of a typical is written once, in the piping model, with `"typical": "EVAP_STAGE"` and its ends by role (`EVAP_STAGE.feed_pump:N2`); the Load makes one line per instance, each with its own number (`numbers`: instance → number). Besides, every line of a typical has a **number in the typical**: `L1`, `L2`… (`"local": "L7"`), given by the Load of the piping model in the order of the file, written back, never given twice in that typical (a line removed: its number is not used again; the counter `typical_line_next` is in the file and in the database). It is what the TYP page writes on the line (`L7 DN40 PROD`), and how the dashboard names the line where it must be told apart from the others — `L7 (EVAP_STAGE)` — in the list of the lines (column *in the typical*), in the windows *Mount…* and *Disconnect*, on the nozzles of the objects; the form of the line says `Line L7 of typical EVAP_STAGE` and the numbers of its instances (`instance 2 → 0022`). Two lines with the same number (one copied by hand) are told at the Load: the second gets the next number.

## Ports

Ports are the connection points of the block towards the outside. They are used for the sheet symbols of the P&ID, so that the drawing of an instance shows where the process lines enter and leave it (see [P&ID](help:pid)). A port does not create a stream: the streams between equipment are still entered in the [PFD streams](help:pfd-model#streams).

The ports are a **table** in the form of the typical, a row per port (**+ port** adds one, × takes one away):

| Column | What it is | Notes |
|---|---|---|
| `code` | The code of the port | Required. Capitals, digits and `_` (`FEED`, `HWS`, `VENT_1`): written in capitals when you save. One code per port: a port both ways is one port with direction `bidir`, not two |
| `direction` | `in`: what enters the typical; `out`: what leaves it; `bidir`: both ways | A vent that breathes, a balance line: `bidir` |
| `name` | What flows there | Without a name the code is used |
| `kind` | `process`, `utility`: a line arrives there; `signal`, `power`: a connection of the control model | Signal and power ports are optional: a typical needs none |
| `service`, `DN` | The service of the line (`PROD`, `LS`, `HWS`) or the type of the signal (`4-20 mA`), the DN of the line | Proposed, never required: leave them empty if you do not know them yet. The list of the field offers the services of the project |
| `unit` | The unit of a signal port (`mbar(a)`), from the table of the units | Optional. The Check compares it with the unit of the inputs of the `CALC`s that read the port |
| `description` | Free text | |

On the form of a saved typical two more columns say where each port is joined: **inside the typical** (the line of the typical, `L3 → feed_valve:N1`) and **outside, on each instance** (`#12 Store 1: line 0036 ← 30040PU001:N2`). Where nothing is joined it says *open*, with **Connect**: the page of [Connections](help:connections) starts from the port and lists the nozzles it can be joined to.

- **From a nozzle**: in the table of the components of an object of the typical, a free nozzle has the button **→ port**: a port with its line in one step. Code (from the role of the nozzle), direction, service and DN are proposed; change them and press *Make the port and its line*. Above that form the page lists the ports the typical **already has**: a port whose direction fits the nozzle and that nothing joins inside yet has the button **Join to …**, which only adds the line (no second port with another name); the others say why they do not fit (already joined inside, direction).
- **Change a code** in the table and Save: the port is renamed, and what names it follows — the lines of the typical (`port:HW` → `port:HWR`), the lines of the plant at its instances (`12:HW` → `12:HWR`), the connections. The P&ID keeps the place of its symbol and of its lines (the typical remembers the old code, `renamed_ports`).
- **Take a port away** with × and Save: it is deleted everywhere, like an object. What names it is listed first; on **Save and clean up** the lines keep their number and get an open end, the connections go, a `CALC` that reads the port loses that source, and the port goes into the trash (PFD model › *Deleted objects*), where **Restore** puts it back with its ends.

**A line of the typical.** Two ways:

- **From a nozzle** (the shortest): in the form of an object of the typical, a free nozzle has **Connect** (a line to a nozzle of another object of the typical) and **→ port** (a port and its line in one step, or **Join to CODE** for a port the typical already has).
- **From the form of a line** (Piping › Lines › *+ new*): choose the typical in the field `typical` **first**: the suggestions of *from* and *to* become the objects of the typical (`EVAP_STAGE.feed_pump:N2`) and its ports (`port:FEED`); with `—` they are those of the plant again. A line of the typical goes from an object of the typical to another, or to one of its ports: an end written as in the plant — the tag of an object of an instance (`30010PU001:N2`), the code of the typical without the role (`EVAP_STAGE:N2`), a port of an instance (`12:FEED`) — is not saved: the Save puts the way it is written in the typical in the field (`EVAP_STAGE.feed_pump:N2`, `port:FEED`) and asks you to check it and Save again. An end outside the typical is refused.

**Signal and power ports** (optional: a typical needs none). The evaporation system sends its pressure to the vacuum pump outside the typical: a port `P_VAC` of kind `signal`, direction `out`, and two rows in the connections of the [Control model](help:control):

```
{"from": "EVAP_STAGE.vac_pressure:SG1", "to": "EVAP_STAGE.port:P_VAC", "type": "4-20 mA"}     inside, every instance
{"from": "12:P_VAC", "to": "30040VSD001:SG2"}                                                   outside, instance #12
```

Inside the typical the port is written `TYPICAL.port:CODE` (the row is made on every instance, like `TYPICAL.role`); outside, on one instance, `<id>:CODE`. A process or utility port takes no connection, a signal or power port no line. The **I/O list follows a signal through a port**: the transmitter inside the typical joined to the port, the port of the instance joined to a channel of the PLC outside — one row, the transmitter of that instance on that channel. The **power list** does the same through a power port: the consumer inside the typical joined to the port (`TYPICAL.port:PWR` → `TYPICAL.heater:PW1`), the port of the instance joined to a feeder of a board outside (`MCC-01:F12` → `<id>:PWR`) — one row, the consumer of that instance with its board, feeder and cable.

**A signal that enters the typical is a source of its calculated variables.** Every stage of `EVAP_STAGE` needs the pressure of the vacuum system, measured by one transmitter outside the typical. Give the typical a port `VAC`, kind `signal`, direction `in` (unit `mbar(a)` if you know it), and in the inputs of the `CALC` of the typical write the source `port:VAC` — **choose…** lists the signal ports of the typical first. Outside, on every instance, join the port to the transmitter in the connections of the control model:

```
{"from": "30010PT004:SG1", "to": "12:VAC", "type": "4-20 mA"}                                outside, instance #12
```

The Load gives each instance the source that reaches its own port: the `CALC` of instance #12 reads `30010PT004`. The `pv` of a `LOOP` of the typical may be a port too (`port:VAC`). Where nothing reaches the port yet the input has no source, and the Check says it (`CALC … input P reads the port VAC of #13 …, joined to no transmitter outside`). The port counts as joined inside the typical: the column *inside the typical* of the table of the ports says which object reads it. `port:CODE` is refused outside a typical, on a port the typical has not, on a process, utility or power port, and on a port `out`. The tags of the plant are no longer offered as sources of a `CALC` or as the `pv` of a `LOOP` of a typical: a signal from outside comes in through a port. A tag of the plant written there before is still loaded, but the Check gives an error with **Fix…**: it adds a signal port to the typical (its code from the tag: `PT004`), writes `port:PT004` in every `CALC` and `LOOP` of the typical that read that sensor, and gives the port the rule *one source for every instance* with the signal of the sensor. The form of the object refuses a new tag of the plant as a source.

**Outside rules: one source for every instance.** The pressure of the vacuum system reaches every stage: instead of a connection per instance, give the port a **rule**. In the table of the ports, column *outside, on each instance*, a signal or power port has **Connect all instances…**: choose the source (the signal component of an object of the plant, `30010PT004:SG1`), **Preview** lists what each instance gets, **Save the rule**. The rule is kept in the port (`"rule": {"mode": "same_source", "source": "30010PT004:SG1"}`) and every Load of the PFD or of the control model makes the connection `30010PT004:SG1 → <id>:VAC` on every active instance — also on an instance added later; for a port `out` the other way. A connection written by hand on one instance wins over the rule (instance #13 reads another transmitter): the table says *by hand, not by the rule* there and *by the rule* elsewhere. **change…** opens the same page, with **Remove the rule**: its connections go at the next Load. The operations `port_rule_set` and `port_rule_delete` do the same. A rule is for a signal or power port; the source must be a component of the same kind (signal, or power for a power port) of an object outside the typicals. 

**Outside rules: a nozzle for every instance.** The feed tank feeds every stage of the train: the port `FEED` (process, in) gets the rule *a nozzle for every instance*. **Connect all instances…** on a process or utility port asks the **host** — an object of the plant outside the typicals (`30010TK001`) — and the **role** of its nozzles, from the catalog of its class (`outlet`; `inlet` for a port `out`, when the outlets of every instance go into one tank). **Save the rule** writes, for every instance, a nozzle of that role on the host (`N7`, `N8`…) and a line from it to the port (`30010TK001:N7 → 12:FEED`, the service and DN of the port), in the model files like a nozzle and a line made by hand, marked with the rule (`"rule": "EVAP_STAGE.FEED#12"`): the Load gives the lines their numbers, the P&ID draws them, they can be edited like the others, and they are never made twice. An instance added later is *open outside* at its port: the Check says so and **Fix…** makes its nozzle and line (also `openpnid do port_rules_sync`). A line written by hand at the port of one instance wins over the rule. Deleting an instance puts its line of the rule into the trash with it; the nozzle stays on the host, free. **Remove the rule** leaves what it made where it is.

**Outside rules: a branch from a header for every instance.** Steam comes to every stage from one steam header: the port `STEAM` (utility, in) gets the rule *a branch for every instance from the header line*, with the number of the header (`0012`). **Save the rule** puts, for every instance, a **tee** (`TEE`, with its own tag from the database) in the header and a branch from its third nozzle to the port (`30010TEE004:N3 → 12:STEAM`); for a port `out` the branch goes from the port into the tee (the condensate of every stage into one collector). It is done in two steps — the tees first, which the Load of the PFD model tags, then the lines, which the Load of the piping model numbers — all by the one button. The header keeps its number on its last piece; the pieces before each tee are new lines with the data of the header (`"header_of": "EVAP_STAGE.STEAM#12"`). The tees go into the equipment of the object at an end of the header (a header between two battery limits: give the equipment, a number, in the field *tees in the equipment*). An instance added later: **Fix…**, as above. **Deleting an instance** takes its tee and its branch to the trash and joins the two pieces of the header on the sides of the tee again; **Restore** cuts the header again and puts them back.

**Check** looks at the ports of the typicals that have an instance (warnings only: a port may stay open for a while): a port joined to nothing inside the typical, a port open outside on some instances, another service or DN inside and outside, a service of the port that its lines do not have, a kind that does not fit what reaches the port ([Troubleshooting](help:troubleshooting#ports-of-the-typicals)).

The operations `port_set`, `port_rename` and `delete target=port:<TYPICAL>.<PORT>` do the same from the command line or for an AI ([Working with an AI](help:ai)).

In the model file the ports are records: `{"code": "VENT", "direction": "bidir", "name": "Vent to the collector", "kind": "process", "service": "VE", "size": 50}`; only `code` and `direction` are required. The Load refuses, with a clear message, a code written twice ("typical STORE: port HW written twice — each port needs its own code (e.g. HWS in, HWR out); a port both ways is one port with direction bidir"), a code not in capitals ("port 'Vent' — the code of a port is UPPERCASE letters, digits and _ (write VENT)"), a direction other than in, out, bidir, a kind other than process, utility, signal, power, a DN that is not a number.

## Typicalize an existing equipment

If you already described an equipment and then discover that it exists twice, you do not have to rebuild it. **Typicalize** turns it into a typical and makes the equipment its first instance.

- On the **Blueprints** page, under *Make a typical out of a plain equipment*: choose the equipment, type a `code` (`FEED_SKID`), press **Typicalize**.
- On the command line: `openpnid typicalize 1 --code FEED_SKID` (the id of the equipment is the number in `#1`).

What it does:

- Creates the typical `FEED_SKID` with all the objects of the equipment. The **role** of each object is proposed from its class, lowercase (`tk`, `pu`, `xv`); a second object of the same class gets `_2` (`ls`, `ls_2`). Rename the roles afterwards in the typical, **before the first Load** after typicalizing: the tags are kept now, but a role renamed later retires the object.
- Removes the items from the equipment and sets `typical` = the code and `n` = `1`. The tags stay the same.
- Writes the `drives`, `pv` and `outputs` of the objects as roles.
- In the Control model, rewrites the rows that belong to the objects (`30010LS001` becomes `FEED_SKID.ls`) and turns an `equipment_states` row of the equipment into one for the typical. A row of **another** object that refers to one of them by real tag is left as it is, and a warning lists it: loops and cascades need the role form, interlock terms accept both.
- Names are kept as they are, so a warning "name '...' has no '{n}'" appears for each object: edit the names to add `{n}` before you add the second instance.

Then Load the PFD tile and the Control tile. After that, add the second instance as above.

## Same as in a typical

Two objects of a typical can be the same physical thing — two identical valves, bought together, each on its own line. Make the second one a **copy**: in the list of the objects of the typical, the icon *Same as copy* (two blue figures) next to *Duplicate* makes it — a new object with its own role (`feed_valve_2`) and `same_as` = the role of the master. Or write the role of the master in the field `same_as` of an object of the same class.

- The copy has **no data of its own**: attributes, components (so its nozzles), behaviour and model come from the master at every Load PFD model. Its form shows them as the master's, read-only, and lists the nozzles with **Connect** / **Mount**: its **connections are its own**.
- Its role, name and service are its own, and so are its **setpoints, alarms and thresholds**: *Same as copy* copies those of the master once, then they are edited on their own.
- In every **instance** the copy is the same as the master **of the same instance**: stage 2's second valve follows stage 2's first valve.
- A copy of a copy points to the real master; same class only; no circle. Clear `same_as` to make it independent (it keeps no data: give it its own).

## Checks on typicals

Check compares every instance with its master in the database.

| Message | Meaning |
|---|---|
| `typical EVAP_STAGE: instance #3 (n = 2) differs from the master (missing ..., extra ...) — reload the PFD model` | The model was changed and the instance was not loaded yet, or an object was edited in the database. Load the PFD again |
| `warn: typical EVAP_STAGE: instance n = 1 used 2 times (Stage 1, Stage 2)` | Two instances share the number |
| `warn: 30020LS001: role 'level_high' on an object outside a typical — reload the PFD model` | An object has a role but is not in an instance |

The tree and the lists mark the objects of a typical with its code and role; the tree CSV has the `typical` and `role` columns. See [Tree](help:tree).

::: example
**A second evaporation stage**

Unit 30020 *Evaporation* exists (see [BFD model](help:bfd-model)). The feed tank is in unit 30010 and is not part of the typical. We want two identical stages, each with an evaporator, a feed pump, a level switch, a temperature probe and a temperature loop.

1. **PFD model** → **Typicals** → **+ New**: `code` = `EVAP_STAGE`, `name` = `Evaporation stage`, ports `FEED` (in, *Product feed*) and `CONC` (out, *Concentrate*), a row each. **Save**.
2. Press **N items** on the new typical → **+ New** five times:

   | class | role | name |
   |---|---|---|
   | EV | evaporator | Evaporator {n} |
   | PU | feed_pump | Feed pump {n} |
   | LS | level_high | High level {n} (`switch_function` = `high`) |
   | TT | temperature | Temperature {n} |
   | LOOP | temp_loop | Temperature controller {n} (`pv` = `temperature`, `outputs` = line `feed_pump 0 100 direct`) |

3. **Equipment (PFD blocks)** → **+ New**: `unit` = `020 — Evaporation`, `name` = `Stage 1`, `typical` = `EVAP_STAGE`, `n` = `1`. **Save**. Again with `name` = `Stage 2` and `n` = `2`.
4. Dashboard → **Load** on the PFD tile. The Last action box lists the tags of both stages: `30020EV001`, `30020PU001`, `30020LS001`, `30020TT001`, `30020TIC001` for Stage 1, and the same with `002` for Stage 2. In the Tree the two equipment appear as `#2 Stage 1` and `#3 Stage 2`, each with five items.
5. **Control model** → **Alarms** → **+ New**: `tag` = `EVAP_STAGE.level_high`, `state` = `*` (every state), `type` = `H` (see [Control](help:control)). **Save**, then **Load** the Control tile. Both `30020LS001` and `30020LS002` now have the alarm.
6. **Check**. No message about the typical: both instances equal the master.

Now the client asks for a third stage.

7. **Equipment** → **+ New**: `unit` = `020`, `name` = `Stage 3`, `typical` = `EVAP_STAGE`, `n` = `3`. **Save**.
8. **Load** the PFD tile: the tags `30020EV003`, `30020PU003`... are assigned. The control rows and the lines written `EVAP_STAGE.role` reach the new instance only at the Load of their own model ([How OpenPnID behaves](help:how-it-behaves)): that is the next step.
9. **Load** the Control tile again: the alarm of `EVAP_STAGE.level_high` is now on `30020LS003` too.
10. Later you rename the pump in the master to "Charge pump {n}" and Load: the three pumps are renamed and keep their tags. If instead you had changed the role `feed_pump` to `charge_pump`, the three pumps would have been retired and three new tags created.
:::
