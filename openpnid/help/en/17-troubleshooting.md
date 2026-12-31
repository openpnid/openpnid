---
title: Checks and troubleshooting
summary: What Check prints, the messages by area and what to do, load errors, what the dashboard says, drawings that are out of date, recovery and a short FAQ.
group: Help
---

Most problems show up in one of three places: the answer of **Check** (the model is incomplete or inconsistent), the answer of a **Load** (a model file cannot be read into the database) and the colour of a tile (something is out of date). This chapter explains each and lists the messages you are most likely to meet. The messages are quoted as the program prints them; `{…}` stands for the value in your project. Why the program behaves as it does — and the most common surprises, symptom by symptom — is in [How OpenPnID behaves](help:how-it-behaves).

::: quick
1. A button failed? Read the **Last action** box on the Dashboard: the heading says `FAILED` and the text under it says why.
2. **Check** prints one line per problem, each starting with `!`. A line with `warn:` is a warning and does not stop anything. A line without it is an **error**: the answer ends with exit code 1 and the project is not consistent.
3. Fix the **model file** (never the database), **Load** the changed file, **Check** again.
4. A **Load** that fails as a whole writes nothing: the database stays as it was. A Load that **skips records** loads everything else and lists what it refused.
5. A red dot on a production tile is not an error: it says the output is older than the models, or does not show what the database has. **Generate** again.
6. Lost a file? Look for `<file>.bak` first (see [Recovery](#recovery)).
:::

## Report a problem

When OpenPnID does something it should not — a wrong result, a refusal that should not be, a message that does not say what to do — press **Report a problem** at the end of the menu of any page (or `openpnid issue "what happens" [--expected …] [--area …]`; an AI uses the operation `issue_report`).

1. Write **what happens** and **what you expected**, choose the area. The page shows what the program adds: the version, Python and the system, the page you came from, the object, the last command, the result of the last Check.
2. **Write it in ISSUES.md**: a row of the table in `ISSUES.md` of the project, with the date, the area, the text, those data and *open*. A row still open that says the same is not written twice.
3. Then you choose. **Open the form on GitHub, filled in** opens the form of a new issue of the public repository in the browser with the text you read on the page (no project code, project name or tag; *…with the object* adds the tag) — change it there if you like, and press *Submit* yourself. With a repository in **Settings › This computer › reports of problems** (`owner/name`) and the GitHub command line `gh` signed in, the button **Send it to … now** sends it directly and writes *reported #N* with the link in the row.

Nothing leaves the computer before your click. An AI that reports a problem gets the link back, sends nothing and tells you.

## What Check prints

`openpnid check` (the **Check** button) tests the database, which means the model files **as you last loaded them**; a model file never loaded, or changed since its last Load, is its first warning ([Changed since the last load](help:troubleshooting#changed-since-the-last-load)). It ends with one of three answers:

| Last line | Meaning | Exit code |
|---|---|---|
| `OK — no issues` | nothing to report | 0 |
| `OK — warnings only` | the project is consistent, but incomplete or unusual somewhere | 0 |
| (the list only, no `OK`) | at least one error | 1 |

The findings that only say that a value is *proposed* and nobody confirmed it yet come last and are counted apart: `Proposed, not confirmed yet ({n} finding(s)):`. More than five objects with proposed attributes are one line (`openpnid check --proposed` lists them all).

Each problem is printed as `  ! <message>`. A **warning** starts with `warn:` after the `!`. Warnings are normal while you build: *required components missing*, *balance values are assumptions*, *interlockable objects without any interlock* are the usual ones. An **error** means that a rule is broken: an unknown class, a loop without a process variable, alarms in the wrong order. Errors do not block the buttons, but what you generate from an inconsistent database is not reliable, so fix them before you issue anything.

For a typical broken project the output looks like this:

```
  ! 30010ZZ001: class code 'ZZ' not in the catalog
  ! warn: 4 balance value(s) are assumptions
  ! 30010TIC001: loop without process variable — fill the field pv (the sensor) of the LOOP object
  ! 30010TT001 state *: alarms not in order LL < L < H < HH
  ! warn: 3 interlockable object(s) without any interlock (30010PU001, 30010TIC001, 30010TV001) — see view v_interlock_missing
```

Several warnings have a view with the full list (`v_setpoint_missing`, `v_alarm_missing`, `v_loop_missing`, `v_interlock_missing`, see [Views](help:ref-views)): the message gives a sample, the view gives all.

## Common messages

### Tagged items and attributes

| Message | Meaning | What to do |
|---|---|---|
| `{tag}: class code '{class_code}' not in the catalog` | the class of the item is not a class of OpenPnID | Fix the `class` in the PFD model; the codes are in [Classes](help:ref-classes) |
| `warn: {tag}: attribute '{key}' not in the catalog for {class}` | an attribute that the class does not know | Check the spelling of the key; keep it if you really want an extra attribute (it is only a warning) |
| `warn: {tag}: {n} proposed attribute(s) not validated: {keys}` | values still in status *proposed* | Set their status to confirmed when the values are agreed |
| `warn: required components (nozzles, shaft, connections) missing on {n} object(s): …` | items without the nozzles and connections their class needs | In the tagged-item form use **+ required components of the class**; the nozzles are what the P&ID draws |
| `warn: {tag}: switch without switch_function (what it detects: …)` | a switch (LS, PS, TS, FS…) that does not say what it detects | Set `switch_function`, see [Switches](help:switches) |
| `{tag}: switch_function '{function}' not allowed for {class} (…)` | a value that does not exist for that class | Use one of the values listed in the message |
| `warn: {tag}: alarm {type} on a switch with switch_function '{function}' (expected {want})` | an alarm of another type than the switch detects | Align the alarm type with the function |
| `{tag}: unit differs from its equipment group's unit` | an item whose unit is not that of its equipment — a database loaded before the move to another unit gave a new tag | Load the PFD model again (with prune): the item gets a tag of its unit and the old one is retired ([Tags](help:tags-and-classes#retired-tags-and-renames-of-items)) |
| `{name}: now in unit {unit} but the tag in the file is {tag} — a new object with a new tag of unit {unit}; {tag} is retired at the Load with prune …` | the item, or its equipment, was moved to another unit: the tag carries the unit | Nothing to undo if the move is what you wanted; write the new tag in the control and piping models where they name {tag} (Check lists them). To keep the old tag, move it back before the next Load with prune |
| `{tag}: active tagged item inside a deleted equipment` | an active item in a retired equipment | Retire the item too, or bring the equipment back |
| `warn: equipment {equipment} has no PFD streams` | equipment that is not connected by any stream | Add its streams, or ignore it if it is auxiliary |
| `{key} is a safety parameter: it is not removed — change its value, with the reason` | `attrs_set` with `null` on a value marked as a safety requirement, or a safety key of the catalog | Change the value in the form of the object, with the reason; remove the mark first if it is no longer a requirement ([Safety parameters](help:safety-parameters)) |
| `'{ref}' names a role: only a row of a typical can (here write the tag)` / `the typical {code} has no object with the role {role}` | a reference `role.SP` in a row that is not of a typical, or a role that the typical does not have | Write the tag of the object outside a typical; inside, a role of the same typical (`describe` of the typical lists them) |
| `unknown list` (page Lists) | the address names a list that the page Lists does not have | Open the page from the menu **Lists**: equipment, motors, io, nozzles, lines, streams, utilities, tieins, safety, ce |
| `Not included (their own buttons): RFQ packages, Export views (ODS)` (`openpnid lists`) | the lists command does not write the RFQ packages nor the workbook of every view | Run them on their own: **RFQ** and **Export** on the tile *Lists*, or `openpnid rfq --all`, `openpnid export` |

### Streams, balance and utilities

| Message | Meaning | What to do |
|---|---|---|
| `PFD stream {number}: endpoint on a unit (PFD uses equipment)` | a PFD stream ends on a unit code | Use an equipment id or a terminal code |
| `PFD stream {number}: kind '{kind}' — utilities go in utility_consumption` | a utility written as a stream | Remove the stream and record the consumption in the Balance page |
| `BFD stream {number}: endpoint on an equipment (BFD uses units)` | the opposite error at BFD level | Use unit codes |
| `BFD stream {number}: has values — balances are recorded on PFD streams only` | a value recorded on a BFD stream | Record it on the PFD stream |
| `warn: stream {number} case {case}: mass fractions sum to {total}, not 1` | the composition does not add up | Correct the fractions in your balance and record them again |
| `warn: {n} balance value(s) are assumptions` | values with the source *assumption* | Information; replace them when you have the real value |
| `stream values: property '{property}' not in stream_property` | an unknown property in the balance | Use a property of the list, or declare it in `properties` of the balance model |
| `{n} value(s) of the balance are in the database and not in the file ({sample}) — Load with prune to remove them` (a Load) / `warn: … — Load the balance model with prune` (Check) | values removed from the balance file are still counted by the lists (a Load from the command line without `--prune`) | Load the balance model again from the Dashboard (it prunes) or with `openpnid load … --prune`: the report names what went |
| `warn: {equipment} (#{id}) case {case}: mass in {x} vs out {y} kg/h ({pct} %) — check the recorded flows` | the recorded flows around an equipment do not close | Correct the flows in your balance; the sheet *Closure* of the stream list shows all equipment ([Lists](help:lists)) |

### Control

| Message | Meaning | What to do |
|---|---|---|
| `{tag}: loop without process variable — fill the field pv (the sensor) of the LOOP object` | a loop with no `pv` | Give the sensor in the field `pv` of the loop |
| `{tag}: loop without outputs — fill the field outputs (the actuated tag; two or more = split range)` | a loop that actuates nothing | Fill `outputs` |
| `{tag}: tag letters unknown — give the pv sensor (LT -> LIC) or, for a calculated pv, the field letters (e.g. MOIC)` | the loop cannot name itself | Give the sensor, or the `letters` (2 to 6 capitals) |
| `warn: {tag}: split range outputs do not cover 0-100 % exactly once (…)` | the ranges of the outputs leave a gap or overlap | Correct the ranges of the outputs |
| `{tag} state {state}: alarms not in order LL < L < H < HH` | an alarm threshold out of order | Correct the values: LL lowest, HH highest |
| `warn: {tag}: setpoint in state {state} that its equipment does not go through` | a setpoint for a state the equipment never has | Add the state to `equipment_states` of that equipment, or remove the row |
| `warn: {tag}: its equipment has no plant states (ctrl 'equipment_states')` | alarms and setpoints with no state to hang on | Add the equipment to `equipment_states` |
| `{tag}: {class} without 'drives' — which machine does it serve? …` | a motor or drive that does not name its machine | Fill `drives` with a role, name or tag of an object of the same equipment |
| `{tag}: drives {dtag} which is in another equipment` | the driven machine is elsewhere | A driver and its machine are in the same equipment |
| `warn: {tag}: {class} without a motor (no MO drives it) — fine if hand / pneumatic / integrated drive` | a machine with no motor | Add the motor, or ignore |
| `warn: {motor}: rated power {p} kW below the absorbed power {q} kW of {machine}` | undersized motor | Check the power |
| `{tag}: behaviour '{behaviour}' not defined (behaviours.json or ctrl 'behaviours')` | a behaviour name that does not exist | Use a behaviour of [Behaviours](help:ref-behaviours) |
| `CALC {tag}: formula: …` (an error) / `formula: … not defined — add them to the inputs …` / `formula: the left of '=' is X, the alias of the output is MO` | the formula of a calculated variable cannot be read, names what is not an input, or its left side is not the output | Correct the formula or the inputs in the form of the CALC ([PFD model](help:pfd-model#loops-and-calculated-variables)) |
| `warn: CALC {tag}: formula: input(s) not used: …` / `… the output has no unit` / `… input {alias} has no unit` / `… has no source …` / `… no formula yet …` | the definition of the CALC is not complete | Complete the inputs, the output or the formula |
| `warn: CALC {tag}: input {alias} in {unit} ({quantity}), its signal {source} in {unit2} ({quantity2}) — different quantities, nothing is converted` | the unit of the input does not measure what the transmitter sends (`bar(a)` against `bar(g)` too) | Give the input the unit of the signal, or correct the range of the transmitter |
| `warn: CALC {tag}: parameter {alias} has no value — thresholds of {tag}: a row of kind parameter, code {alias}` | a parameter without its row | Add the row in the thresholds of the CALC ([Control](help:control#thresholds)) |
| `warn: CALC {tag}: formula or inputs still written as text attributes — …` | a CALC written before | Open its form and Save: they move into the fields |
| `warn: CALC {tag}: input {alias} reads the port {port} of #{id} {instance}, joined to no transmitter outside — …` | The `CALC` of a typical reads a signal port (`port:VAC`), and on that instance nothing reaches the port from outside (or only a channel of a PLC) | Join `<id>:VAC` to the signal of the transmitter in the connections of the control model ([Typicals](help:typicals#ports)) |
| `warn: LOOP {tag}: the pv reads the port {port} of #{id} {instance}, joined to no transmitter outside — …` | The pv of a `LOOP` of a typical is a signal port (`port:VAC`), and on that instance nothing reaches the port from outside | Join `<id>:VAC` to the signal of the transmitter in the connections of the control model |
| `{name}: pv {tag}:{component} — {tag} has no signal '{component}' (signals: …)` | The pv names a signal the object has not | Choose one of the signals listed, or add the component in the form of the object |
| `warn: CALC {tag}: input {alias} in {unit}, the port {port} of the typical in {unit2} — different quantities` | The unit of the input and the unit of the port measure different things | Correct one of the two units |
| `{name}: input {alias} from port:{port} — a port belongs to a typical: only a CALC of a typical reads one …` | `port:CODE` written as the source of a `CALC` of the plant | Write the tag of the transmitter |
| `{name}: input {alias} from port:{port} — the typical {typical} has no port {port} …` / `… a {kind} port: a CALC reads a port of kind signal` / `… the port goes out of the typical: a CALC reads a port in or bidir` | The port does not exist, is not a signal port, or goes out | Add the port (kind `signal`, direction `in`) in the table of the ports, or choose another source |
| `{name}: input {alias} from {tag}, which is not a measurement …` / `input alias '{alias}' twice` / `input {n} without an alias` (Load) | the source of a signal is not a sensor nor a CALC, or two inputs have one alias | Choose a sensor or a CALC; give each input its alias |
| `No sensor nor calculated variable in the project yet.` / `No valve, motor or other final element in this unit yet.` (the table of **choose…** / **+ output…** of a loop) | nothing in the project can be the pv, or nothing in the unit can be an output | Add the sensor or the actuator in the PFD model and Load it; until then write the name of an item of the same equipment by hand |
| `{typical}.{role}: {what} reads {tag}, outside the typical — a signal from outside comes in through a signal port of the typical (Fix… …)` | A CALC input or the pv of a LOOP of a typical on a sensor of the plant, written before the ports could carry it | **Fix…**: a signal port of the typical, `port:CODE` in every reader, and the rule *one source for every instance* with that sensor ([Typicals](help:typicals#ports)) |
| `{source} is an object outside the typical: a signal from outside comes in through a signal port of the typical — …` | The form of a `CALC` or `LOOP` of a typical: a tag of the plant typed as a source | Add a signal port `in` to the typical, write `port:CODE`, and give the port its source with **Connect all instances…** |
| `typical {code}: port {port} — the rule same_source (one source for every instance) is for a signal or power port; …` / `… the rule same_source needs its source (TAG:signal)` / `… the rule outside is a record with mode same_source` | The rule of a port written by hand in the model, wrong | Give the port the kind signal or power, or take the rule away (**change…** › **Remove the rule**) |
| `rule of the port {port}: {from} -> {to}: …` | The Load could not make the connection of the rule on one instance (the source is gone, its component renamed, two outputs…) | Choose the source again with **change…** |
| `rule of the port {typical}.{port}: {host} is not an object of the plant (outside the typicals) — choose the host again` | The host of a rule *a nozzle for every instance* is gone, or is an object of a typical | **change…** and choose the host again |
| `{host}: the host is the tag of an object of the plant, outside the typicals (a tank)` / `{host}: role '…' …` | Connect all instances… on a process port: a host that is not of the plant, or a role its class has not | Choose a tank of the plant and a role of its class (`outlet`, `inlet`) |
| `'{line}' is not the number of a line of the plant (the header): …` | the header of the rule *a branch for every instance* is not a line of the plant (a line of a typical, a number that does not exist) | Give the number of the header line (the line list gives it) |
| `the header {line} joins no object of the plant: give the equipment that holds its tees` / `rule of the port {typical}.{port}: the header {line} joins no object of the plant …` | the header goes from a battery limit to a battery limit: the tees need an equipment to belong to | Give the id of an equipment of the plant in *tees in the equipment* (`equipment=` for the operation) |
| `rule of the port {typical}.{port}: there is no line {line} of the plant — choose the header again` | the header line of a rule was deleted or joined | Open **Connect all instances…** on the port and give the header again, or **Remove the rule** |
| `typical {code}: port {port} — the rule nozzle_each makes lines: it is for a process or utility port` / `… needs the host … and the role of its nozzles` / `… the rule header needs the number of the header line` | The rule of a port written by hand in the model, wrong | Correct it, or **Remove the rule** |
| `the header was changed after: the tee {tee} is back, its pieces of line are to check` | Restore of an instance whose header was edited after the delete | Open the header in the line list: join or cut its pieces by hand where the tee is |
| `{source}: the source of a rule is a signal or power component of an object of the plant (TAG:signal)` / `{source} is a {kind} component: the port {port} is a {pkind} port` | Connect all instances… with a port, a terminal or a component of the other kind | Choose a row of the table |
| `warn: {typical}.{role}: {what} reads {tag}, an object of the instance {n} of {typical} — every instance reads that one, not its own: write {own} (the role) …` | The source was written as the tag of one instance | **Fix…** writes the role: every instance reads its own |
| `{name}: input {alias} from {tag}:{component} — {tag} has no signal '{component}' (signals: {list})` | The source of an input of a CALC names a signal its object does not have | Choose the source again (**choose…**), or add the signal to the object (its components) |

### Interlocks

| Message | Meaning | What to do |
|---|---|---|
| `interlock {code}: target {tag} cannot be interlocked (behaviour '{behaviour}' has no can_be_interlocked)` | the target is not something that can be switched | Choose an on/off machine or valve |
| `interlock {code}: {tag}.{ref} — no such {kind} defined (alarms / thresholds of the control model)` | a term that refers to an alarm or threshold that does not exist | Define it in the control model first |
| `interlock {code}: term {tag} ({kind}) — behaviour '{behaviour}' has no {flag}` | the term object cannot give that signal | Use another object |
| `{ref}: {obj} is a switch — write the tag alone ({obj}, or NOT {obj}); .on and .off are for pumps, valves and motors` | `interlock_set` with a level, pressure or flow switch written `TAG.on` | Write the tag alone, `NOT 30010LS001` (in a typical `EVAP_STAGE.low_level`) |
| `{ref}: the behaviour of {obj} has no {flag} — …` | `interlock_set` with a term the object cannot have (an alarm on a pump, `.on` on a transmitter) | An alarm or a threshold of a transmitter (`30010TT001.HH`), a switch alone, `.on` / `.off` of a pump, a valve or a motor; nothing is written |
| `warn: interlocks form a cycle: {path}` | interlocks that refer to each other | Allowed, but check it is wanted |
| `warn: {n} interlockable object(s) without any interlock (…)` | information only | See `v_interlock_missing`; ignore what needs none |
| load errors `interlock '{code}': the code must be IL- followed by uppercase letters, digits, _ or -`, `interlock {code}: code twice`, `interlock {code}: reset must be auto or manual`, `interlock {code}: safe_state must be off or on` | the interlock does not follow the rules | See [Interlocks](help:interlocks) |

### Drive trains

| Message | Meaning | What to do |
|---|---|---|
| `warn: {tag}: {class} without a motor (no MO drives it) — fine if hand / pneumatic / integrated drive` | a machine that no motor drives | Add an `MO` item with `drives` = the machine, or leave it ([PFD model](help:pfd-model#the-drive-train)) |
| `{tag}: {class} without 'drives' — which machine does it serve?` | a motor or a VSD that drives nothing | Fill `drives` with the role, name or tag of the machine of the same equipment. A motor is not *mounted* on its pump: the link is `drives` |
| `{first} and {second} both drive {target} — a machine has one driver` | two motors on one machine, or a VSD written on the machine | A VSD drives the motor, the motor drives the machine |
| `{tag}: a VSD drives a motor (MO), not {target}` | `drives` of a VSD names something that is not a motor | Point it to the `MO` |
| `{tag}: drives {target} which is in another equipment` | driver and machine are in two equipment | Put them in the same equipment |

### Lines and pipe classes

| Message | Meaning | What to do |
|---|---|---|
| `warn: open line from {frm} through {inline}: connect its downstream end — it is loaded when it has one` | a line left open by Connect at an in-line object (a valve): a normal step | Connect the in-line object to the nozzle downstream (`30010HV001 → 30010PU001:N1`); the line is loaded and numbered then |
| `warn: piping: no master case — set 'master_case' in the piping model` | the line list does not know which balance case to show | Dashboard › tab *Settings* › *Lines* › `master case`, or `openpnid do piping_setup master_case=DES` |
| `'{case}' is not an operating case of the balance — cases: {list} (cases_add adds one)` | `piping_setup` with a case the balance does not have | One of the cases listed; a new one first with `cases_add` (or in the Balance model) |
| `ERROR: master_case '{code}' is not an operating case of the balance` (a Load error) | the balance was not loaded, or the case was renamed | Load the balance first; or correct the master case |
| `warn: {n} line(s) with missing data ({sample}) — see view v_line_missing` | lines without service, pipe class, DN, design pressure or temperature | Complete the form of each line; the view lists them all |
| `line {number}: pipe class {code} is not in the project` | the line names a class that was not copied from the library | *Piping* › *Pipe classes from the library* › **Copy into the project** |
| `line {number}: DN {dn} is not in pipe class {code} (sizes: …)` | a size the class does not have | Choose a size of the class, or another class |
| `warn: line {number}: service {service} is not among the services of pipe class {code}` | the class is not made for that fluid | Another class, or add the service to the class |
| `warn: line {number}: design pressure {p} bar(g) above the limit of pipe class {code} at {t} °C` | the class does not stand the design conditions | A class with a higher rating; `… has no pressure limit at {t} °C` means the limits table of the class stops before that temperature |
| `warn: line {number}: DN {dn} differs from nozzle {tag}:{nozzle} (DN {size}) — a reducer (RED) or the nozzle size?` | pipe and nozzle have two sizes | Correct one of them, or put a `RED` item between ([Piping and lines](help:piping)) |
| `nozzle {tag}:{nozzle} is the end of {n} lines — one line per nozzle (a branch needs a TEE)` | two lines written by hand on the same nozzle | Use **+ branch** on the nozzle: it makes the tee ([Connections](help:connections#tees)) |
| `line {number}: in-line object {tag} ({class}) is not an in-line class` | a tank or a pump written in `inline` | A line ends at such an object: make two lines |
| `{tag} is in-line on {n} lines` / `{tag} is in-line on line {number} and the end of another line` | one valve used twice | An object belongs to one line, in one way |
| `warn: {tag} sits between lines {a} and {b} — they can be one line with it in-line: …` / `warn: typical {code}: {code}.{role} sits between two lines of the typical — …` | a valve connected nozzle by nozzle splits a pipe into two lines | **Join through the valve** in its form, or leave it so if the two lines are really different ([Connections](help:connections#a-valve-between-two-lines)) |
| `Choose the line to keep: nothing was changed.` / `Tick the confirmation: a line is never deleted without it. Nothing was changed.` (Join through the valve) | the page needs both | Choose the line, tick the box, press **Join the two lines** again |
| `The drawing was missing: started from its newest version, {file} — the layout is kept …` | the P&ID was deleted (or moved) and has versions in `_history` | Nothing: the layout is back. To draw it from scratch: `openpnid pid --from-scratch` |
| `Close the drawing in draw.io and tick 'closed in draw.io': nothing was changed.` | *Go back to this one* without the tick | Close the drawing in draw.io (it would write its own copy over), tick, press again |
| `{file}: no such version of {drawing}` | the version was deleted meanwhile (only the last N are kept) | Choose another one in the list |
| `versions kept '{value}': a whole number from 1 to 200` | tab Settings, *versions kept of every drawing* | Write a whole number |
| `No valve to join: nothing was changed.` | *Join all* pressed when every valve left between two lines is a spec break, or none is left | Nothing; the list *Valves between two lines* says why each one is kept apart |
| `kept between two lines: {list}` | *Join all*: these valves have a different pipe class or service on their two sides | Nothing, if the change is real; otherwise make the two lines equal and press again, or **Join through the valve** on the row |
| `{valve} does not sit between two lines (any more): nothing to join.` | the lines were changed meanwhile (joined, deleted, reconnected) | Nothing; open the lines to see where the valve is |
| `{gone} and {kept} are one line now, through {valve}: {kept} kept, {gone} deleted (its number is retired)` | the join was made and loaded; `taps renamed: …` and `references moved: …` say what else changed | Check the kept line; the record of the other is in `joined_lines` of the piping model |
| `warn: {tag} ({class}): {n} of {need} nozzles connected` | a tee or a reducer with a free side | Connect it, or delete the fitting |
| `warn: {tag} ({class}): process nozzle(s) {nozzles} with no line, no mounted object and no cap` | a suction, discharge, inlet or outlet of a machine or a vessel joined to nothing — often after line_reconnect or Disconnect moved its lines away | Connect it (Connect on the nozzle), or mount a cap (CAP) on it if it stays closed |
| `warn: typical {code}: {code}.{role} ({class}) has process nozzle(s) … with no line, no mounted object and no cap ({tags})` | the same in a typical: told once, the tags of every instance in brackets | Connect it in the typical (its page) or through a port, or a cap in the typical |
| `warn: line {number}/{case}: {property} {value} ({status}), the balance suggests {suggested}` | a value typed by hand that the balance now contradicts | Take the suggested value again (empty the cell and Load) or keep yours ([Piping and lines](help:piping#where-the-values-come-from)) |
| `warn: line {number}: the '{side}' end is open (the object it ended at was deleted)` | the line lost one end with a deletion | *Connections* › *Lines with an open end*, or **Connect** on the nozzle it must reach ([Connections](help:connections#lines-with-an-open-end)) |
| `line {number}: {side} object {tag} is deleted` / `line {number}: nozzle {tag}:{nozzle} no longer exists` | the line still names something that was removed by hand from the file | *Connections* › **Open these ends**, then attach the line again |
| `warn: {n} orphan reference(s) in the model files, of what is gone: {sample} — tab Status › Clean orphans (operation clean_orphans)` | the files still name an equipment, an instance or a stream that is gone (deleted with an older program, or a file changed by hand) | tab *Status* › **Clean orphans…**: check the list, **Clean orphans**; all of it goes into the trash ([Deleting](help:pfd-model#deleting-renaming-and-retiring)) |
| `Nothing to clean: the model files name nothing that is gone.` | Clean orphans found nothing | Nothing to do |
| `{n} orphan reference(s) taken out into the trash: …` | Clean orphans was done and the models loaded | Nothing; *PFD model* › *Deleted objects* has the entry to put them back |

### Utility headers

| Message | Meaning | What to do |
|---|---|---|
| `warn: terminal {code} is a utility terminal without its utility` | a battery limit of kind `utility` with the field `utility` empty | Choose the utility (it must exist in *PFD model* › *Utilities*) |
| `warn: terminal {code}: utility '{utility}' is not in the PFD model's 'utilities'` | the utility was renamed or never added | Add it to the PFD model, or correct the terminal |
| `warn: utility terminal {code} ({utility}) has no line — the header is not connected to anything yet` | a header no line starts from | **Connect** on the nozzle of the first consumer and click the header |
| `warn: utility line(s) {numbers} ({services}, network {net}) do not lead back to a utility terminal` | steam, water or air lines that start from nowhere | Connect the network to its header, or to the object that makes the utility inside the plant (a compressor or an ejector for vacuum, a boiler, a heat pump, a cooling tower); add the header if it does not exist ([Connections](help:connections#utility-headers)) |
| `warn: terminal {code} is not connected`, on a header that **has** its lines | this check looks at the BFD streams only | Add a BFD stream of kind `utility` from the header, or accept the warning ([BFD model](help:bfd-model#battery-limits)) |

### Roles of the components

| Message | Meaning | What to do |
|---|---|---|
| `{name}: role '{role}' is not a role of {cls} in the catalog — choose one from the list (did you mean …?)` (Save of the form) | a role typed by hand that the class does not have | Type a part of it in the box and choose from the list; the suggestion is the role it probably means |
| `warn: {item}: component {name}: role '{role}' is not a role of {cls} in the catalog …` (Load) | a role written in the file (by hand, or by an older program) | The Load goes on; open the item and choose the role — or **Fix…** beside the message ([Corrections](help:dashboard#corrections-the-program-proposes)) |
| `{where}: component {name}: role '{role}' is not a role of {cls} in the catalog …` (Check, an error) | the same, until it is corrected | Choose the role in the form of the item: the nozzle then goes to its place on the symbol — or **Fix…** beside the message ([Corrections](help:dashboard#corrections-the-program-proposes)) |

### Ports of the typicals

| Message | Meaning | What to do |
|---|---|---|
| `typical {code}: port {port} written twice — each port needs its own code …` (Load) | two rows of the ports with one code (`HW in` and `HW out`) | Give each its code (`HWS`, `HWR`); a port both ways is one port with direction `bidir` ([Typicals](help:typicals#ports)) — or **Fix…** beside the message ([Corrections](help:dashboard#corrections-the-program-proposes)) |
| `typical {code}: port '{port}' — the code of a port is UPPERCASE letters, digits and _ (write {good})` (Load) | a code written by hand in small letters (`Vent`) | Open the typical and Save: the table writes it in capitals, and the lines follow — or **Fix…** beside the message ([Corrections](help:dashboard#corrections-the-program-proposes)) |
| `{what}: typical {typical} has no port '{port}' …` (Load of the piping model) | a line names a port the typical has not (a code written another way, a port renamed by hand) | **Fix…** beside the message: the port in capitals, or choose among the ports of the typical |
| `{name} (typical {code} #{n}): {k} line(s) of the typical not in the database — Load the piping model` (Status, Generate) | the instance was born after the last Load of the piping model | **Fix…** (or Load the piping model) |
| `the Load of the {model} model still skipped records (see its output): the Status says what is left` (Apply of a correction) | the model had other errors, not touched by the correction | Look at the Status: other corrections, or the message to correct by hand |
| `there is no correction '{id}' now …` / `This correction is no longer needed (or the file changed)` | the file changed since the list was made, or the problem is gone | Open the tab Status again |
| `typical {code}: port {port} — the direction is in, out or bidir` / `— the kind is process, utility, signal or power` / `— the DN is a number` (Load) | a field of the port written by hand | Correct it in the table of the ports |
| `warn: port {port}: nothing joins it inside the typical — …` | no line (or connection) of the typical reaches the port | **Connect** in the column *inside the typical* of the table, or take the port away |
| `warn: port {port} is open outside on {instances} — …` | on those instances no line of the plant (or connection) arrives at the port | **Connect** in the column *outside*, or leave it for later: only a warning |
| `{end}: '{ref}' is written as in the plant — in a line of the typical it is {fix} (put in the field: check it and Save again)` | An end of a line of the typical written as the tag of an object of an instance, the code of the typical without the role, or a port of an instance | Check the proposal in the field (`TYPICAL.role:nozzle`, `port:CODE`) and Save again |
| `{end}: '{ref}' is not of the typical {typical}: a line of the typical goes from an object of the typical to another, or to one of its ports (port:CODE)` | An end of a line of the typical on an object outside the typical (another typical, an equipment of the plant, a port of another typical) | Join it inside the typical; a line to the plant goes from a port of an instance (`<id>:CODE`), with `typical` empty |
| `{end}: '{ref}': in a line of the typical an object is written {typical}.role:nozzle — {n} objects of the typical have the nozzle {nozzle}: {roles}` | The code of the typical without the role, and the nozzle is on more objects (or none) | Write the role: `TYPICAL.role:nozzle` |
| `warn: port {port} of #{id}: service {inside} inside the typical, {outside} outside` / `DN … inside …, DN … outside` | the line of the typical and the line of the plant at the port do not agree | Correct one of the two lines |
| `warn: port {port}: its service is {svc}, its lines have {lines}` | the service written on the port differs from that of its lines | Correct the port or the lines (the service of a port is only a proposal: you may also empty it) |
| `warn: port {port} is a {kind} port but {what} ends there — …` | a line at a signal / power port, or a connection at a process / utility port | Give the port the kind of what reaches it |
| `{obj}:{part}: a {kind} port carries a line, not a signal or power connection — …` (Load of the control model) | a connection of the control model at a process or utility port | Give the port the kind signal or power, or connect a component instead |
| `{frm} -> {to}: two ports of the typical — one end must be a component of an object of the typical` | a connection inside a typical between two of its ports | Connect the component of the object to the port |

### Taps and mounted objects

| Message | Meaning | What to do |
|---|---|---|
| `{tag} is in-line on {line}: a mounted object hangs on one nozzle, an in-line one sits between two pieces of line — take it off the line first` | Mount of an object that is in a line | Take it out of the line (*Along the line* › Disconnect, or `inline_transfer`), then mount it |
| `{tag}: every nozzle is the end of a line ({list}) — nothing is left to sit on a host: Disconnect one of them first` | Mount of an object whose nozzles all carry lines | Free one nozzle (Disconnect in the column *joined to*), or leave it where it is |
| `{name}: mounted_side {side} is the end of line {line} — the side on the host must be a free nozzle` / `mounted_side {side} is the end of {line}: …` | The side chosen for a mounted object carries a line | Choose another nozzle in *mounted_side*, or leave it empty for the proposal |
| `{ref} is mounted on {host} — Disconnect it first, then put it in the line` | `inline_add` of a mounted object | Disconnect it, then put it in the line |
| `{item} is mounted on {host} and in-line on line {line} — an object is either crossed by a line or mounted` | A model made before: both | **Fix…** takes the mount away (the line stays), or take it out of the line |
| `{ref} is already on line {other}: an inlet takes one line — to join one more branch into it, connect to the line: to = L{other} …` | `connect` to an inlet that already has its line | `connect` with `to` = the line (`L0119`), `before` / `after` an element of it: the tee is placed there ([Connections](help:connections#tees)) |
| `two lines: one end of the branch is a nozzle or a battery limit` / `{ref}: a branch into a line starts or ends on a nozzle or a battery limit` / `before / after are for a line as one end of connect (to = L0119)` | `connect` with a line as one end, written the wrong way | One end is the line (`L0119`), the other a free nozzle or a battery limit; `before` / `after` only with a line |
| `{line} joins no object of the plant: no equipment to put the tee in` / `{line} ends on {tag}, an object of an instance of a typical: add the tee in the typical` | the tee of `connect` to a line goes in the equipment of an object at an end of the line | Add a `TEE` item yourself where it belongs (in the typical), then connect its nozzles |
| `the tap {tap} of {line}, left empty, is removed (keep_tap: true keeps it)` (`mount_move`) | the object moved away from a tap made for it | Nothing to do; `keep_tap: true` keeps the tap open; a tap with a role of its own (drain, vent, sample, flush) always stays |
| `{object} is mounted on the tap {tap} of {line}: mount_move it elsewhere or Disconnect it first` (`tap_delete`) | only an empty tap is removed | Move or disconnect the object first |
| `That element cannot move further: it is already the first or the last along the line.` | ↑ on the first element or ↓ on the last of *Along the line* | The ends `from` and `to` do not move: change them in the fields |
| `warn: {n} object(s) in the parking of the sheet, their lines not drawn: move them where they belong, then Generate — {tags}` | New objects the P&ID could not place next to what they are connected to | In draw.io drag them out of the dashed frame *Parking* to their place, save, Generate ([P&ID](help:pid#where-a-new-object-is-born)) |
| `warn: P&ID: {n} object(s) in the parking of the sheet at the last Generate, their lines not drawn — …` | The same, said by Check | The same; Check stops saying it after a Generate with the parking empty |
| `warn: P&ID: the off-page connector of line {number} on {here} has no partner on {there} at the last Generate — …` | The other end of the line is not drawn on the sheet the connector names (a drawing saved from an old copy, or an end the Generate could not place) | Generate again; if it stays, look at that sheet: the line and its end there ([P&ID](help:pid)) |
| `{n} new equipment in the parking with their objects ({tags}): drag each one to its place in draw.io (the body is enough), save, then Generate again — its lines are drawn then` | New equipment that came with their lines (the parking in three times) | Drag each body out of the parking in draw.io, save, Generate |
| `{n} line(s) waiting for the parking, not drawn: {lines} — each is drawn when all its ends are out of the parking` / `warn: P&ID: {n} line(s) not drawn at the last Generate, waiting for objects in the parking: {lines}` | An end of those lines, or an object on them, is in the parking | Drag it out, save, Generate |
| `scale of {kind}: between 0.25 and 4` / `colour of {kind}: #rrggbb, e.g. #0369a3` / `size of the texts {text}: between 3 and 30 points` | A value of *P&ID drawing* (tab Settings) out of range | Correct the field; *standard values* puts back the look of the program |
| `look of the P&ID: …` | The look was changed and saved | Generate the P&ID to see it |
| `{n} new object(s) placed where they belong: …` | New objects put on their line, next to what carries them, or out of their nozzle | Nothing; move them in draw.io if you prefer another place |
| `{what}: one place up along the line` / `… down …` | A move of *Along the line*, saved and loaded | Generate when the line is in order |
| `line {line}: {a} and {b} exchanged their places` (Generate) | the order of the line changed in the model: two objects exchanged places | Nothing: they exchanged their places in the drawing too |
| `line {line}: {items} placed again on the line (the order changed), the pieces that changed rerouted` (Generate) | an object moved along its line further than one exchange | Look at the line: drag the object if you want it elsewhere; the next Generate keeps it |
| `{ref} is not on {line}, where {other} is: they are not on the same line` / `not_same_line` | `inline_move` between two objects of different lines | Move it within its line; to another line, take it off (Disconnect) and put it in the other one |
| `{tag} is an object of the instance of the typical {code}: change the typical — {code}.{role}` | `inline_move` on a line of an instance | Move it on the line of the typical (`CODE.role`): every instance follows |
| `There is no in-line object after it to exchange places with.` | ⇄ on the last in-line object of the line | Nothing |
| `line {line}: {item} came from another line: placed again on it` (Generate) | the object was moved to another line (`inline_transfer`, *Manoeuvres*) | Nothing; drag it if you want it elsewhere |
| `{item} is mounted elsewhere now: placed again next to what carries it` (Generate) | the object was mounted on another nozzle or tap | Nothing |
| `line {line}: {new} takes the place of {old}` (Generate) | the old object was replaced by one of another class | Nothing |
| `{tag} is a {cls} already: change its attributes (attrs_set) — replacing is for another class` | `replace_item` with the same class | Change its attributes or its variant instead |
| `… no nozzle of the same role on a {cls}: left open, to connect again` (preview of a replace) | the new class has no nozzle of that role | After Apply, connect that line end again (Connections) |
| `{ref} is already an end of a line: connect makes a tee there` / `… carries a mounted object …` | `line_reconnect` to a nozzle that is not free | Choose a free nozzle; for a branch from an outlet that has a line, Connect (a tee) |
| `{ref} is already on {line}: inline_transfer moves it to another line` | `inline_add` of an object that is on a line | `inline_transfer` |
| `{tag} ({cls}) is not an in-line class: connect it with its nozzles, or mount it` | `inline_add` of an equipment or an instrument made to be mounted | Connect it, or Mount it |
| `an object of a typical moves only between lines of the same typical, a plain one between plain lines` | `inline_transfer` across a typical | Change the typical, or the plain lines |
| `{tag} is not mounted on anything: use mount` | `mount_move` of an object that is free | Mount… |
| `{tag} is already mounted on {was}: mount_move (item, on) moves it to {on}` | `connect`, `mount` or `mount_by_role` of an object that is mounted elsewhere | `mount_move` if it really goes there; or it was another object |
| `{tag} cannot be joined to {host}: its process connection is mounted on a nozzle (HOST:nozzle) or on a tap of a line (L0012), never the end of a line` | An instrument or a cap joined to a battery limit or a port | Give a nozzle of its host, or a line |
| `{tag} is mounted on a nozzle: write it, {host}:nozzle (describe lists the nozzles), or use mount_by_role` | The host without its nozzle | Add the nozzle |
| `{frm} -> {to}: both are objects that are mounted — …` | Two instruments (or caps) joined to each other | Mount each one on its host |
| `{ref} belongs to the typical {code}: no line is made — it is mounted once in the typical, for every instance: mount item={name} on=…` | An object of one instance of a typical, mounted by its tag | Mount the object of the typical, as the message writes it (`EVAP_STAGE.level:N1` on `EVAP_STAGE.evaporator:N4`), or the typical › the object › **Mount…**: every instance follows |
| `{ref} belongs to the typical {code}: it is mounted inside the typical, once for every instance — on a nozzle of another of its objects or on a tap of one of its lines (…) — not on {on}` | An object of a typical (`EVAP_STAGE.role`) mounted on an object of the plant, a port or another typical | One of the places listed: `EVAP_STAGE.evaporator:N4`, or a tap of a line of the typical, `EVAP_STAGE:L1` |
| `the typical {code} has no line {local} (its lines: …)` | A tap on a line of the typical that is not there (or not loaded yet: its L-name comes with the piping Load) | One of the lines listed; Load the piping model first |
| `{ref} is an end of line {line}: a nozzle carries a line or a mounted object, not both` / `{ref} already carries {other}: one object per nozzle` | A mount inside a typical on a nozzle that is not free | Another nozzle of the object (`describe` of an instance lists them), or `mount_by_role` |
| `{host} is a nozzle of the typical {code}, the same in every instance, and {tag} is one object of the plant: …` | An object of the plant on `CODE.role:nozzle` | The nozzle of one instance (`30020TK001:N4`); one for every instance: add the instrument to the typical |
| `warn: {tag} ({cls}) is on the tap {tap} of line {number}: a tap is a branch, the line does not pass through it — perhaps it belongs in the line …` | A check valve, a sight glass, a flow element… on a tap; or a drain-type valve on a tap with nothing after it | *Along the line* of the line › **put in line**; a real drain: give the tap the role `drain`, `vent` or `sample` |
| `warn: typical {code}: {code}.{role} ({cls}) is on a tap of a line of the typical: …` | The same in a typical | The same, on the line of the typical |
| `tap_role '{role}': drain, vent, sample, flush` | `mount` with a role of the tap that is not one of these | One of them, or none (the role can be changed later in the taps of the line) |
| `tap_role is the role of a tap of a line: {ref} is a nozzle` | `mount` on a nozzle with `tap_role` | Leave `tap_role` out: a nozzle has its own role |
| `{tag} ({cls}) does not go on a tap: a tap is a branch and the line does not pass through it — put it in the line with + in-line object… (only {classes} go on a tap: drain, vent, sampling)` | A mount on a tap of a class that goes in the line | *+ in-line object…* in the form of the line |
| `… — a branch: the line does not pass through it (to put it in the line: 'put in line' in the table Along the line)` | A drain-type valve was put on a tap: said so you know | Nothing if it is a drain, vent or sampling point; else **put in line** |
| `{item} is now in the line, at the place of its tap: the line passes through it` | **put in line** was done and loaded | Generate |
| `{what}: only a valve or an in-line object goes in the line (an instrument or a cap stays on its tap)` | **put in line** on an instrument or a cap | Nothing: it stays on its tap |
| `{what} taken out of the line: it stays in the model, free` | **Disconnect** on an in-line object, confirmed | *+ in-line object…* puts it on a line again |
| `{what} removed from the line` | **Delete tap**, confirmed | Generate: the dot goes, the two pieces of line join |
| `typical {typical}: two lines are {local} — the second one is now L{n}` | A line of a typical copied by hand with its number in the typical | Nothing: the copy has its own number now |
| `typical {typical}: '{local}' is not a number of a line of a typical (L1, L2…) — now L{n}` | The field `local` of a line of a typical written by hand | Nothing: the Load gave it a number; do not write `local` by hand |
| `Nothing to do: the line or the element is not there any more.` | The page of *Along the line* was old (the line changed meanwhile) | Open the line again |
| `{tag} added in-line, at the end of the line` / `…, after element {n} of the line` | + in-line object…, at the place of *after…* | ↑ ↓ to move it |
| `{item} disconnected from {on}: {on} is free, {item} is to mount again.` | Disconnect was confirmed and loaded | Mount… in the form of the object, when it goes elsewhere |
| `{item} is not mounted on anything.` | Disconnect of an object that is on nothing (disconnected meanwhile) | Nothing |
| `{item} is not an object of {typical} free to mount (already mounted, or gone).` / `{on} is not a free nozzle of {typical} for {item} (taken meanwhile?).` | Mount in a typical: the object or the nozzle is no longer free | Open the form again: the table shows what is free now |
| `Save the item (and Load the PFD model) first: then Mount.` | A new item, or one without its tag | Save, Load the PFD model, open the form again |
| `No free nozzle nor open tap: …` (Mount…) | Every nozzle that can carry it is taken | Add a nozzle to the host (its components) or a tap to the line |
| `warn: {n} object(s) made to be mounted are on nothing: {sample}` | instruments or caps that sit nowhere | Open the host and press **Mount** on its nozzle; for an instrument on a pipe, **+ tap with an object…** in the form of the line ([Connections](help:connections#mounting)) |
| `warn: {n} open tap(s): {sample} — mount an object, or a cap` | taps of a line with nothing on them | Mount the object, or a `CAP` that says how the tap is closed |
| `{tag}:{nozzle} already carries {other}` (a Load error) | a second object on the same nozzle | One object per nozzle: choose another nozzle, or take the first one off |
| `{tag}:{nozzle} is an end of line {number}` (a Load error) | mounting on a nozzle that has a line | A nozzle carries a line **or** a mounted object |
| `{item} is mounted on {n} places` / `{item} is mounted on {host} and in-line on line {number}` | one object in two places | Leave it in one: clear `mounted_on`, or take it out of the line |
| `warn: {item} on {host}: size {a} of the object, {b} of the nozzle` | the two sides have two sizes | Correct the `size` of the nozzle or of the connection of the object |
| `warn: {item} on {host}: connection '{a}' of the object does not mate with '{b}' of the nozzle (expected '{c}')` | two female threads, a flange on a clamp… | Correct the `connection` of one side |
| `warn: line {number} ends at {tag}:{nozzle} ({role}), a tap` | a line drawn to a thermowell or a pressure tap | A tap carries an object, never a line: mount the object; two lines join at a tee |
| `tap {ref} carries {item}, which is deleted` | the object of a tap of a line was removed | Mount another object or a cap, then Load the piping model |
| `{name}: already mounted on the tap L{line}:{tap} (piping model)` | the item is on a tap and also has `mounted_on` | Remove one of the two |
| `… — added: process connection, sensor signal` (Mount, + tap with an object…) | the object had no process connection (or no signal): the components its class requires were added to it in the PFD model | Nothing; on a tap, write the `size` of the new process connection in the form of the object |
| `{tag} is not an in-line object free for this line (already on a line, mounted, or not loaded)` | the object is in-line, mounted, or already the end of a line nozzle by nozzle | Choose another object; a valve between two lines: [How do I…](help:how-to#how-do-i-put-a-valve-that-sits-between-two-lines-in-line) |

### Signals and power

| Message | Meaning | What to do |
|---|---|---|
| `warn: {n} required signal / power component(s) not connected: {sample} — Connections page` | transmitters without a PLC channel, motors without a feeder (a motor driven by a VSD is fed by it: not counted) | *Connections*: `from` the component, `to` the system and its channel (`PLC-01:AI01`, `MCC-01:F01`) |
| `warn: {motor} is fed by its drive {drive}, and its power is connected to {board} too — …` | the drive has a power output, and the motor is wired to the board as well | Connections: take the motor off the board, connect the `power_out` of the drive to the motor and the board to the drive; leave both only for a bypass |
| `warn: {n} object(s) commanded by a loop or an interlock without a control signal (they miss from the I/O list): {sample} — …` | the output of a loop or the target of an interlock has no `control_signal`, nor has the motor or drive that moves it | Add the component `control_signal` (on the valve; on the motor of a pump started direct on line; a VSD has it), then connect it to the PLC |
| `warn: {n} motor(s) started direct on line without a start command (their machine has ON/OFF setpoints; it misses from the I/O list): {sample} — …` | a motor fed from a board, without a VSD, whose machine (or the vessel it is mounted on) is switched ON / OFF in the states, and nothing connects its start | Add the component `control_signal` to the motor and connect it to a digital output of the PLC (Connections page, or `component_add` and `connect`); then it is in the I/O list |
| `{frm} → {to} … ({type}, type from the channel)` (`connect`) | a signal connected without its type: the type comes from the channel (AI / AO 4-20mA, DI / DO 24 VDC) | Change it in the form of the connection, or give `type` to `connect` |
| `warn: control terminal {code} has no connection yet` / `electrical terminal {code} has no connection yet` | a PLC or an MCC nothing is connected to | Connect something to it, or delete it from the battery limits |
| `ERROR: connection {from} -> {to}: '{system}' is not a valid 15P tag` (a Load error of the control model) | the system named after the arrow is not in the database | Add it in *BFD model* › *Battery limits* (kind `control` or `electrical`) and Load the BFD model, then the control model again |
| `No signal connected to a control terminal yet` (the I/O list) | the list is empty | The same: add the system and connect the signals |

### Nozzle roles and caps

| Message | Meaning | What to do |
|---|---|---|
| `warn: {item}: component {name}: role '{old}' is now '{new}' (component catalog) — renamed in the model file` | the catalog renamed that role for the class (heating medium, gas of a dryer, ports of a tee, bypass of a steam trap) | Nothing: the Load did it. A line that names the nozzle by the old role is corrected by hand |
| `The catalog has no list of components for this class.` (under the preview) | the class has no standard components in `component_catalog.json` | Nothing: add the components by hand in the table |
| `warn: {item}: component {name}: role '{old}' written as '{new}' (lowercase, no spaces or signs) in the model file` (Load) | a role of a nozzle had capitals, spaces or signs: it was put right; a `mounted_on` naming the old role follows | Correct the references to the old role in the piping and control models, if any |
| `{name}: role written as '{role}'` (when you save an item) | the same, in the form | Nothing |
| `not in the library of class {cls}: {nozzles} — the symbol has no place for them (drawn on its side); pick a role from the list of the field` | the role is your own: the P&ID puts the nozzle on the side, or next to the main outlet | Choose a role of the list (`vent`, `outlet`, `level_switch_high`…), or keep it if the place does not matter |
| `{ref} is not a free nozzle: it has a line or carries an object` (Cap) | the nozzle is taken | Nothing to close |
| `{tag} is an object of an instance of typical {code}: add the cap in the typical` | an instance has no objects of its own | Press **Cap** in the object of the typical |
| `{ref}: the item is not in the PFD model file — Load the PFD model first` | the item has no tag in the file yet | **Load PFD model**, then Cap |
| `{kind} on {ref}: {name}` | the cap was added, mounted and loaded | Nothing; it is in the sheet *Accessories* of the equipment list |
| `caps '{value}' unknown: hidden or symbol` (Settings) | `drawings.caps` takes only these two values | Choose one |
| `caps in the P&ID: {value}` (Settings) | the setting changed | **Generate** the P&ID |

### Drive trains in the P&ID

| Message | Meaning | What to do |
|---|---|---|
| `{n} link(s) of the drive trains (machine - motor - VSD); {moved} motor(s) / VSD(s) put next to what they drive` (Generate) | the links of `drives` were drawn; the motors and VSDs whose link is new were placed next to their machine (once) | Move them in draw.io if you want them elsewhere: the place is kept |
| A motor is drawn without a line to its pump | it has no `drives`, or the pump is on another page | Fill `drives` (Check asks for it); keep motor and machine in the same equipment |
| I moved the pump and its tag stayed behind | the drive train is a group on the layer *Equipment*; tags and names are on their own layers, outside the group | **Generate**: the texts come back next to their symbols ([Drive trains move together](help:pid#drive-trains-move-together)) |
| The motor moves with the pump, I want it elsewhere | pump, motor and VSD are one group | Click the group, then click the motor again: it is selected alone; move it, the place is kept |
| I ungrouped a drive train and Generate grouped it again | every Generate makes the groups of the drive trains | Nothing to do: the places you gave stay; move one object alone with the second click |

### Typicals: roles and same as

| Message | Meaning | What to do |
|---|---|---|
| `role written as '{role}'` (when you save an object of a typical) | the role typed had capitals, spaces, accents or signs, or was empty: it was put right | Nothing |
| `warn: typical {code}: role '{old}' written as '{new}' (lowercase, no spaces or signs) in the model file` | the same, at the Load of a file written by hand; drives, mounted_on and same_as of the typical follow | Correct references to the old role in the control and piping models, if any |
| `typical {code}: an object without role and name — give it a role (lowercase, no spaces, e.g. feed_pump)` | an object of the typical has neither | Give it a role or a name |
| `typical {code}: object '{role}' same_as '{ref}' — no object with that role in the typical` | the master named is not in the typical | Write the role of an object of the typical, or clear `same_as` |
| `typical {code}: '{role}' same_as '{ref}' is a {mcls}, this object is a {cls} — same class only` | a copy is the same physical thing as its master | Choose a master of its class |
| `typical {code}: same_as of '{role}' goes round in a circle — one of them must be the master (no same_as)` | A same as B, B same as A | Clear `same_as` on the master |
| `warn: typical {code}: '{role}' same as '{ref}' — its own attrs… removed from the model file (the data come from the master)` | a copy had data of its own | Nothing: edit the master |
| `same_as: '{ref}' is not the role of another object of this typical` / `same_as: an object cannot be the same as itself` / `same_as: {ref} is a …, this object is a … — same class only` (form) | the field of the form | Pick one of the list of the field |
| `{tag}: same_as '{role}' — no such object in its instance` | the master of a copy is missing in that instance (it was not loaded) | Load the PFD model again; see the errors above it |
| `equipment {id} is an instance of the typical {code}: its items belong to the typical — item_add with typical={code} and a role adds one to every instance` | the operation `item_add` on one instance: instances are identical | Add the object to the typical |
| `the typical {code} already has an object with the role {role}` | `item_add`: a role is unique in its typical | Another role (`drain_valve_2`), or change the object that is there (`item_set`, `attrs_set`) |
| `the typical {code} has no object with the role {role} — roles: {list}` | `drives`, `pv` or an output of the new object names a role that is not there | One of the roles listed; a machine before its motor |
| `loop= gives the number of the loop to one tag: in a typical every instance has its own number — leave it out` | `loop` with `typical` | Leave `loop` out |
| `{names}: only for a loop (class LOOP; letters also for a CALC)` | `pv`, `outputs` or `letters` given for an object of another class | Leave them out, or give the class `LOOP` |
| `the number {n} is of the instance '{name}' of {code} already — the next free one is {next}` | `equipment_add` with `typical`: two instances cannot have the same number | Leave `n` out, or use the free one |
| `n is the number of the instance: 1, 2, 3…` | `n` is zero or negative | A number from 1 |
| `the port {port} has a rule still to apply on this instance: port_rules_sync makes its nozzle or tee and its line` | a warning: the instance is there, that port is open outside | `port_rules_sync`, or the Fix… of the Check |

### Sheets of the P&ID

The Load of the piping model puts the sheets of the P&ID in line with the database and says what it did, on lines that start with `sheets:`; the operation `sheets_edit` (and the tab Sheets) refuses what cannot be done and changes nothing.

| Message | Meaning | What to do |
|---|---|---|
| `{n} in-line object(s) drawn on the sheet of their line, inside the line (their equipment is on another sheet; equipment and tag unchanged): …` | Generate: an in-line object whose equipment is on another sheet than both ends of its line | Nothing to do: it is drawn once, in its line ([P&ID](help:pid#what-is-regenerated-and-what-is-kept)); to draw it with its equipment, move the equipment to the sheet of the line (tab Sheets) |
| `no page '{sheet}' in the P&ID — pages: …` / `the P&ID has not been generated yet: generate first` / `{tag} is not drawn on {sheet}` (`sheet_image`) | the page or the object named is not in the drawing | Use an id or a drawing number of the list (`sheets`); Generate first |
| `no picture: Playwright with Chromium is not installed on this computer …` / `no picture: the browser could not draw it (…)` (`sheet_image`) | the picture needs a browser the program drives | `pip install playwright`, then `playwright install chromium`; the list of overlaps comes anyway |
| `the page is large: drawn at the scale {scale}` (`sheet_image`) | a large page drawn smaller | Give `tag` and `size` for a closer look |
| `close the drawing in draw.io first and say so with closed_in_drawio: true …` (`sheet_place`, `line_route`, `placed_reset`, `header_space`) | these write the drawing; an open draw.io would save its old copy over it | Close the drawing, then run it again with `closed_in_drawio: true` |
| `placed by a person, left where they are …` (`sheet_place`) | the object or route was moved by hand in draw.io | Move it only when the user asks: `also_placed: true` |
| `routed by a person, left as they are …` (`line_route`) | the corners of the line were drawn by hand in draw.io | Route it again only when the user asks: `also_placed: true` |
| `no free way for … : left without corners …` (`line_route`, Reposition) | a symbol, a text or the title block closes every way out of an end | Make room round that end (`sheet_place`, or by hand in draw.io), then route it again |
| `… : a nozzle stays on its symbol …` (`sheet_place`) | the place asked for the nozzle is outside the box of its symbol | Give `side` and `at`, or a point inside the box the message names |
| `a job is authorised already: withdraw it first` / `an authorisation lasts from 0.25 to 12 hours` / `only a person authorises a job …` (*Accept the whole job*, `openpnid authorise`) | one job at a time, for a working day at most, given by you | Withdraw the one that is active; choose the hours again |
| `authorise asks a person for confirmation: run it on a terminal …` | `openpnid authorise` was started by a script or by the assistant | Run it yourself on a terminal, or use the assistant strip |
| `the size is DN… on both sides: no reducer to put there` / `… has no DN yet: line_set gives it its size first` / `… joins no plain object of the plant …` (`reducer_add`, *Another size around*) | a reducer joins two sizes, and it needs an equipment to belong to | Give another DN; give the line its DN first; in a typical add the `RED` to the typical and connect it there |
| `an AI does not confirm a row of the control model: a person does (page Values to confirm)` (`control_confirm`) | an assistant asked to confirm | Confirm the rows yourself on the page Values to confirm |
| `… : no proposed row with this key` (`control_confirm`) | the row was confirmed or changed meanwhile | Open Values to confirm again |
| `the two projects have no map of the copy …` (`requests_replay`) | the copy was made before 0.17.2 | Nothing can be matched safely: make the change in the other project by hand, or a new copy |
| `… was made after the copy: in the other project the same tag may be another object …` (`requests_replay`) | the request names an object that did not exist at the copy | Tell which object it is in the other project and make the change there |
| `not a note for the AI on …` (`sheet_note_done`) | the id is not a text that starts with AI: on that page | Read the ids with `sheet_notes` |
| `header of line … : no room — nothing moved` (`header_space`) | the tees would be closer than the room for a tee and a line number | Move an end of the header further (`sheet_place`, or by hand), or a larger format |
| `… : not drawn on … (in the parking, or on another page): place them first` (`header_space`) | a tee of the header is on another page | Put the tees on one page (`sheets_edit`), Generate |
| `sheets: {n} sheet(s) of the P&ID made: one per equipment (the first equipment of a unit keeps the page of the unit)` | the first Load with this version: every equipment got a sheet | Group them in the tab Sheets when you want |
| `Reposition of {sheet}: {n} object(s) placed from the topology (…); what overlaps {before} → {after}` (a new page: only what overlaps after) | `openpnid pid --relayout`, Reposition… in the tab Sheets, or a page drawn for the first time | Look at the sheet; touch it up in draw.io; the version before is in the tab Drawings › versions |
| `{n} line(s) and signal(s) routed again: their symbols were moved` (Generate) | on a sheet laid out by the program you moved symbols in draw.io: their lines were given new corners | Nothing; a route you draw by hand is never changed |
| Workflow: `{n} object(s) in the parking of the P&ID: move them where they belong in draw.io, then Generate` | the step *Generate the P&ID* counts the objects left in the parking as not done | Drag them out of the parking in draw.io, save, **Generate** |
| `{n} object(s) would be outside the frame` / `it does not fit its format: A2 would do …` / `it does not fit even on A0 …` (Reposition, a first drawing) | what is on the sheet needs more paper than its format has, with everything apart and no line through a symbol | Choose that format in the tab Sheets, or put part of the equipment on another sheet; then Reposition |
| `no sheet '{sheet}' — the sheets: …` | `--relayout` or `sheet_relayout` with a name that is no sheet | Use the id (`pid-30010`), the drawing number or `typ-CODE` |
| `first layout '{value}' unknown: topology or grid` | `project.json` › `drawings` › `first_layout` written by hand | `topology` or `grid` |
| `Sheets of the P&ID written back to the model file` | the Load completed the sheets (`sheets`, `sheet_next`, `typical_sheets` of the piping model) and recorded the result in the file | Nothing: the file records what the database decided |
| `sheets: new sheet {drawing} for {what}` | an equipment (or a part of an instance) was on no sheet | Nothing, or move it onto another sheet |
| `sheets: sheet {id}: equipment #{eid} no longer exists — taken off` | the equipment was deleted | Nothing |
| `sheets: sheet {id} removed: nothing is drawn on it any more` | its last equipment was deleted | Nothing: the number is not given again |
| `sheets: sheet {id}: equipment #{eid} is on another sheet already — taken off this one` | the same block written on two sheets in the file | Nothing: the first one counts |
| `sheets: sheet {id}: equipment #{eid} has no part {part} — taken off` | the typical has fewer parts now | Nothing: the block of each part that exists has its sheet |
| `sheets: sheet {id}: format '{format}' unknown (A4, A3, A2, A1, A0) — A3` | a format written by hand in the file | Choose the format in the tab Sheets |
| `sheets: drawing number {number} is given to {n} sheets — change it in the tab Sheets` | two sheets (or a sheet and a page of a typical) with the same number | Give one of them another number |
| `sheets: typical {code}, part {part}: role '{role}' is not a role of the typical — dropped` | a role written by hand, or removed from the typical | Nothing |
| `sheets: typical {code}: role '{role}' is in two parts — kept in the first` | the same role listed in two parts in the file | Choose its part in the tab Sheets |
| `sheets: typical_sheets: typical {code} does not exist — dropped` | the typical was deleted | Nothing |
| `format '{format}' unknown: A4, A3, A2, A1 or A0` | a format that does not exist | Use one of the five |
| `drawing number {number} is already the number of another sheet` | two sheets cannot have the same number | Choose another number |
| `'{sheet}' is not a sheet of the P&ID (an id like pid-S004, a drawing number, or new)` | the sheet named in a move or a change does not exist | Use the id or the drawing number the operation `sheets` lists |
| `equipment #{eid} (part {part}) is on no sheet of the P&ID` | a move of an equipment without anything to draw, or of a part the typical does not have | Check the equipment id and the part |
| `typical {code} has no role '{role}'` / `typical {code}: role {role} — the part must be a number from 1 to {n}` | a role or a part that does not exist | Use the roles and parts the operation `sheets` lists |
| `typical {code}: the number of parts must be a whole number from 1 to 9` | a typical is drawn on one to nine sheets | Write a number from 1 to 9 |
| `'{code}' is not a typical of this project` | a typical named in the parts of the typicals that does not exist | Use a code the operation `sheets` lists |
| `a move needs the id of the equipment` | a move without the number of the equipment (an AI or a script) | Give `equipment` as the id the operation `sheets` lists |
| `sheets: sheet '{id}': id used twice or not valid — given {new}` | an id written by hand in the file, or copied from another sheet | Nothing: the sheet keeps its blocks under the new id |
| `sheets: sheet {id}: a block without a valid equipment id — dropped` | a block written by hand without a number | Move the equipment onto the sheet in the tab Sheets |
| `sheets: entry {index} of the sheets is not an object — dropped` | the file has something else than a sheet in `sheets` | Nothing, or correct the file by hand |
| `sheet {drawing} removed: nothing is left on it` (after a move) | its last equipment was moved to another sheet | Nothing: the number is not given again |
| `does not fit: {format} or larger` / `does not fit even on A0: move something to another sheet` (the column *Fits*) | what is drawn on the sheet goes past its drawing area | Choose the format shown, or move equipment to another sheet |

### Virgil and the operations of the setup

| Message | Meaning | What to do |
|---|---|---|
| `cell '{code}': two digits (30)` / `unit '{code}': three digits (010)` | the codes of the tags: 2 digits for the cell, 3 for the unit | Write them so: `30`, `010` |
| `unit {code}: cell '{cell}' does not exist — add it first` | a unit in a cell that is not there | Add the cell in the same call, or write an existing one |
| `cell {code}: it needs a name` / `unit {cell}{code}: it needs a name` / `{what} {code}: it needs a name` | a row without a name | Give the name, or leave the row empty |
| `{what} '{code}': capital letters, digits, _ or -, starting with a letter, 12 at most` | the code of an operating case or of a plant state | `DES`, `RUN`, `CIP_2` |
| `pipe class '{code}' is not in the library` | a class that none of the libraries has | One of the list of *Pipe classes from the library* (page Piping) |
| `user '{code}': code must be lowercase (letters, digits, _ . -)` | the code of a user | `fm`, `a.rossi` |
| `'{code}' is not a user of the team` | the responsible named is not among the users | Add the user in the same call |
| `plant state {code}: the logic of {list} reads it (state:{code}) and a logic is not rewritten by a program — …` | The × of a plant state, or `states_delete`, when an interlock names the state | Change the logic of those interlocks, or delete them; then the state |
| `'{code}' is not a plant state of the control model — states: {list}` | `states_delete` of a state that is not there | One of the states listed |
| `state '*' is reserved (every state): do not define it in the model` | `*` means "in every state" and is always there | Give the state another code |
| `service '{code}': 1 to 10 uppercase letters, digits, _ or -` | the code of a line service | `SYR`, `VAC`, `CW_2` |
| `service {code}: group '{group}' not in line_styles.json` | the style group of a service (colour and line style on the P&ID) does not exist | One of the style groups: `process`, `steam`, `cooling_water`, `vacuum`… |
| `'{key}' must be a list of objects` | an AI or a script gave something else than a list of rows | Write it as `[{code, name}, …]` (`openpnid ops --json` has the format) |
| `every library class is already in the project` | nothing left to copy | Nothing; the project's own classes are in the piping model |
| The dashboard opens on Virgil | a new project: Virgil opens once by itself | Follow the steps, or **Close Virgil** |
| The box *Virgil — next step* says something you have already done | it reads the database: the model was changed and not loaded, or the change is in a model the step does not look at | **Load** the model; the box follows at the next page |
| The box *Virgil — next step* is gone | it was hidden with **hide** | The button **Virgil** on top of the tab Project, then **show the next step** |

### Status

| Message | Meaning | What to do |
|---|---|---|
| `the {model} model changed since its last Load` | the file was changed (in the dashboard without Load, by hand, by the other computer) | **Load** it (the banner on top of every page has the button) |
| `the last Load of the {model} model SKIPPED {n} record(s): they are not in the database` | records with an error stayed out | Open the model, correct what the Load said, Load again |
| `… The library of roles is shared between projects, so a person has to approve this: request {n} is waiting …` | an AI asked to write in your library of roles | Page **Requests**: approve or reject |
| `no folder of the roles library is set: Settings › Program › roles library` | a difference asked for the library, and no folder is chosen | Choose the folder in **Settings › Program › roles library**, or write it in the project |
| `roles library: the folder {path} does not exist` | the folder typed in the Settings is not there on this computer | Create it, or correct the path |
| `{role} is a new role: give its kind (nozzle, shaft, signal, electrical…) and a name` | a role the catalog does not know, without its kind | Give the kind (and a name); or use a role of the list |
| `a role is written in lowercase letters, digits and _: {role}` | a role code with capitals or spaces | Use the code proposed |
| `library: …` / `project: …` (red, on the page **Roles**) — `the role {role} is not in the catalog`, `{role} to switch off is not one of its roles`, `… is not valid JSON` | a file of a level written by hand, or a role of the library the project switches off after the library dropped it | Correct the file of that level, or **back to the level below** on the row |
| `The standard has a role {role} too: the one of your {level} wins …` | a role you added as new, and a newer program has one with the same code | Keep yours, or **back to the level below** to take the standard's |
| `role {role} of the blueprint written in the roles of the project` / `{cls} offers {role} (from the blueprint) in the roles of the project` | the imported blueprint uses a role of another library or project | Nothing to do; the page **Roles** shows it with *from: project* |
| `there is no chapter '{slug}' — chapters: …` / `the chapter {slug} has no section '{section}' …` | the operation `help` asked for a chapter or section that is not there | Use a slug of the list, or a section id that a query returned |
| `Unsaved changes: leave without saving?` | a field of the form was changed and not saved, and you clicked a link or a button of another form | **Cancel**, then **Save** in the bar at the top; or **OK** to leave and lose the change |
| `{n} request(s) of an AI waiting for your approval` | an AI asked to remove something | Page *Requests*: approve or reject |
| `{op} removes something and was not asked from the terminal of a person: say who asks. …` (`actor_missing`) | `openpnid do` / `openpnid parts` of an operation that removes something, run by a program (an AI, a script, a pipe) without `--actor` and without `OPENPNID_ACTOR` | An AI: `export OPENPNID_ACTOR="ai:<its name>"` in its terminal ([Installation](help:installation#an-ai-that-works-on-a-terminal)); your script: `--actor <your user code>` |
| `Nothing was changed yet. The user wants to accept the changes of an AI one by one: proposal {n} waits in the assistant strip …` | **The AI proposes, I accept** is on (the answer an AI gets) | In the assistant strip at the bottom of the page: **Accept** or **Reject** |
| `Proposal {n}: the project changed since it was proposed and it would now do something else …` | the model files changed after the proposal | Read the new changes in the strip; **Accept** again or **Reject** |
| `Proposal {n} carried out.` / `Proposal {n} rejected: nothing was changed.` / `Request {n} rejected: nothing was changed.` | what you chose in the strip | Nothing to do |
| `Session {n} undone.` | **Undo the session** in the strip: the files are as they were when it started | If it was a mistake: the `.bak` of each file is the version before, or History |
| `Undo the whole session? …` | the question before **Undo the session** | **OK** to take it back, **Cancel** to keep it |
| `The AI proposes, I accept: on …` / `… off …` | the switch of the strip | Nothing to do |
| `step {k} ({name}): {message} — nothing was changed` | a step of a `batch` did not pass: the whole batch was taken back | correct that step and send the batch again |
| `step {k} ({name}) removes something, so a person approves it: leave it out of the batch, or send it by itself — nothing was changed` | an assistant put a removal in a `batch` | ask for the removal by itself: it waits on the page Requests |
| `Nothing was changed. This group removes something, so a person has to approve it: request {n} is waiting …` / `this group removes something (…): a person approves it in the dashboard …, not in the chat` | a group of steps of an AI (`propose_group`) with a removal among them | Page **Requests** (or the strip): **Approve and carry out**, or reject; in the chat it cannot be accepted |
| `there is no request {n}` / `request {n} is not waiting any more (it is {status})` | the proposal was already accepted, rejected or carried out (another tab, the page Requests) | Open the page again |
| `Proposal or request {n} could not be carried out: {error}. …` / `Could not be carried out: {error}. …` / `It can no longer be carried out: {error}. …` | what the proposal or request names was deleted or changed after it was asked (a line deleted with the tap of the instrument it moves) | **Dismiss**; ask the AI again for what is still needed |
| `request {n} could not be carried out ({error}): dismiss it` | Accept or Approve of a proposal or request already closed as failed | **Dismiss** |
| `Proposal or request {n} dismissed.` | Dismiss of a greyed proposal or request | Nothing to do |
| `Approved {ok} of {all}: {list}.` then `Not carried out ({n}):` and one line each | **Approve selected**: some could not be carried out (the project changed, another one had done it already) | Read each reason: a greyed one is Dismissed; one that "would now do something else" waits again with its new changes — check it and accept it |
| `Nothing was selected: tick the proposals first.` | **Approve selected** or **Discard selected** with no box ticked | Tick the proposals (or **Select all**) |
| `{n} rejected or dismissed: {list}. Nothing was changed.` | **Discard selected** done | Nothing to do |
| `Request {n}: the project changed since it was asked and it would now do something else …` | Approve on the page Requests after the model files changed | Read its new changes on the page; approve again or reject |
| `waiting proposal {n} names {what} and may no longer apply` / `waiting request {n} names …` | in the list of a delete: a waiting proposal names what is deleted | Reject that proposal, or ask the AI for the right one after the delete |
| `{item} (tap {tap}) will be left not mounted: mount it again` | in the list of the delete of a line: an object mounted on one of its taps | After the delete, mount it again (Mount…) |
| `could not be carried out: {error} (openpnid reject {n} dismisses it)` / `Request {n} could not be carried out: …` | `openpnid requests` / `openpnid approve` on a request that failed | `openpnid reject N` |
| `The project changed since it was asked and it would now do something else — nothing was changed. …` | `openpnid approve` after the model files changed | Read the new changes; `openpnid approve N` again |
| `there is no suggestion {n}` / `suggestion {n} is not open any more` | the suggestion was already closed | Open the page again |
| `suggest: the text is empty` / `there is no waiting request {n}: suggest without it, or make the proposal first` | an AI called `suggest` without a text, or with the number of a proposal that does not wait | The AI corrects the call |
| `no drawing of this project has an exported SVG yet …` (the P&ID sheet in the chat) | no SVG next to the drawings | **Generate** in the dashboard, or **Export SVG + PDF** on the page Drawings, then ask again |
| `the SVG of this drawing is too big to show here: open it in the dashboard` | an exported SVG over 6 MB | Open it on the page Drawings |
| `request {n} removes or takes back something: a person approves it in the dashboard (strip or page Requests)` | **Accept** in the chat on a removal or an undo | Approve it in the dashboard: assistant strip or page *Requests* |
| `Refused: …` (a card in the chat) | the operation was refused; the message says why, as everywhere | The row of that message in this chapter |
| `… (accepted by the user in the chat)` (who changed a file, in the audit and the strip) | a change accepted on a card in the chat | Nothing to do |
| `the dashboard has not been opened on this computer since the program started …` (in `screen`) | the dashboard is not open here, so the AI cannot see the page | Open the dashboard, or tell the AI the tag or the page |
| `{n} error(s) of the Check` / `{n} warning(s) of the Check` | what the Check finds now (open the line to read every message) | The rows of [What Check prints](#what-check-prints) and of the sections above |
| `{output}: older than the models: regenerate` (and the other states of a drawing or a list) | the file was made before the last change of a model | **Generate** on the tab Project |
| A progress bar does not move | the measure counts objects of the database: the model was not loaded | Load the model, open the tab again |

### Settings

The tab Settings (and the operation `settings_set`) refuses a value it cannot take and saves nothing.

| Message | Meaning | What to do |
|---|---|---|
| `colour '{v}': auto or one of {list}` | a colour that is not in the palette | Choose one of the list, or `auto` |
| `warn: unit '{unit}' is not in the table of the units ({n} use(s): …) — Settings › Units: add it, or choose a unit of the table` | a unit written by hand or by a project of before | Settings › *Units of measure*: **add to the table** with its quantity, or choose a unit of the table in the forms named |
| `{unit} is used ({n}: …): it stays in the table.` | Remove of a unit in use | Choose another unit where it is used first |
| `A unit needs its symbol (20 characters at most) and its quantity.` | Add without symbol or quantity | Fill both |
| `Unit {unit} added to the table ({quantity}).` / `Unit {unit} changed: …` / `Unit {unit} removed from the table.` / `The standard table of the units is back.` | the table of the project changed | Nothing |
| `{unit} — not in the table of the units` (in a menu of a unit) | the value written before is not a unit of the table | Choose a unit of the menu, or add it in Settings |
| `the proposal is not complete: …` (page Propose a new class, operation `class_propose`) | the name, what it does, the kind or your field is missing | Fill what the message lists ([Propose a new class](help:tags-and-classes#propose-a-new-class)) |
| `the code {code} is already a class of the catalog ({name}): the maintainers will choose another one` / `the code proposed {code} is not 2 to 4 capital letters …` / `no nozzles …` / `no standard for the symbol …` | said under the proposal and written in the file, for the maintainers | Correct it if you can; the proposal is written all the same |
| `the project code cannot be changed: it is in the names of the files and in the drawing numbers` | the code is not a setting | **save as…** with the new code: a copy with its files and drawing numbers renamed ([Save as](help:team-projects#save-as)) |
| `save as: choose a new folder for the copy (not the home folder)` | the folder was empty or the home folder | Write a new folder |
| `save as: the new folder cannot be the project folder or a folder inside it` / `… cannot contain the project folder` | the copy would copy itself | A folder next to the project (the one proposed) |
| `save as: {folder} already exists and is not empty — choose a new folder` | the copy never writes over files | Another folder, or empty that one first |
| `save as: the code '{code}' — letters, digits, '-', '_' and '.', starting with a letter or a digit` | a space or another character in the code | `15P-DRY2` |
| `this project has no database on this computer yet: the copy starts with an empty one — Load the models` | the project was never loaded here | Open the copy and Load its models in order |
| `the Load of the {model} model of the copy stopped: open the copy and Load it (its message says why)` | a Load of the copy found an error (the same one the project has) | In the copy: Load that model, read the message, fix, Load again |
| `ODS, PDF and other generated files keep the old code inside: generate them again in the copy` | after a Save as with a new code | Generate the lists and the drawings in the copy |
| `no snapshot of the copy (git not available): the history starts at the first snapshot` | git is not installed | Nothing, or install git |
| `the project needs a name` | the name was left empty | Give it a name |
| `start date '{date}': write it YYYY-MM-DD` | a date written otherwise | `2027-01-11` |
| `language '{lang}': the documents can be written in {langs}` | a language without a translation | Choose one of the list ([Languages](help:languages)) |
| `format '{format}' unknown: A4, A3, A2, A1 or A0` | a format that does not exist | Choose one of the five |
| `the title block has room for three lines of contacts` | more than three lines | Put two things on one line |
| `pipe class library: the folder {path} does not exist` / `blueprint library: the folder {path} does not exist` | a folder that is not there (on this computer) | Check the path |
| `draw.io: there is no file {path}` | the path of draw.io of this computer is wrong | Write the path of the program (or of the AppImage), or leave it empty |
| `the settings of this computer are changed by a person, in the dashboard` | an AI asked to change the path of draw.io | Change it yourself in the tab Settings |
| `unknown setting {section}.{key}` / `unknown section(s) of the settings: …` | a name the settings do not have (an AI or a script) | Use the names the operation `settings` returns |
| `line_label must be 'number' or 'name'` | the P&ID label of the lines: the line number or the speaking name | One of the two |
| `the settings of the lines need the piping model` | a script changed the settings of the lines without giving the piping model | Change them in the tab Settings or with the operation `settings_set`, which open the model themselves |
| A value changed in Settings does not show on one sheet of the P&ID | that field was typed by hand in draw.io on that sheet: what you typed wins | Delete it in draw.io (*Edit > Edit Data*) or type the new value there |

### BFD, drawings and team

| Message | Meaning | What to do |
|---|---|---|
| `BFD: unit {code} {name} has no streams` | a unit that no BFD stream touches | Connect it, or turn off its *in_bfd* flag |
| `warn: terminal {code} is not connected` | a battery-limit terminal without a stream | Connect it or delete it (`battery_limit_delete`, or *BFD model* › *Battery limits*) |
| `battery limit(s) still in use, nothing removed: {code} is named by … — disconnect the lines … and remove the streams first` | `battery_limit_delete` of a terminal still used | Reconnect or disconnect the lines, remove the streams (`delete stream:N`, `bfd_stream_delete`), then delete it |
| `{level} diagram(s) no longer in the model removed from the database: {codes} — they are not drawn again (their drawing stays in the folder …)` | the code of a diagram changed in the model (a forked project) | Nothing to do; delete the old drawing file by hand when it is not needed. When only the code changed, the old drawing was copied to the new name (layout kept) |
| `{diagram}: unit {code} has no position` | a BFD diagram that places no block for the unit | Generate the BFD drawing: new units are placed by the program; or add the unit to `nodes` of the diagram entry ([Drawings](help:drawings)) |
| `{diagram}: terminal {code} has no position` | the terminal has no place in the BFD diagram | Add it to `nodes` of the diagram entry |
| `rasci {id}: user '{user}' not in 'users'` | a code in the RASCI that is not a user (a Load error) | Add the user, or correct the code |
| `warn: rasci: deliverable '{id}' is not in the PDP template` | a deliverable id that does not exist | Choose it from the list in the Team page |
| `warn: rasci {id}: {n} Accountable (one expected)` | more than one A | Keep one |

### Parts catalog

| Message | Meaning | What to do |
|---|---|---|
| `no parts catalog yet: create one (openpnid parts new-catalog, or the tab Parts)` | no catalog in the folders where OpenPnID looks | Tab **Parts** › **New catalog**; see [Parts catalog](help:parts#where-the-catalogs-are) |
| `more than one parts catalog: say which one (catalog=…), or choose the one to write to in Settings` | a write without the catalog, and more than one is found | Tab **Parts** › *This project uses* › *new entries go to*, or give `catalog=` |
| `the class is {cls}, fixed by a group above: an entry under it cannot be a {other}` | the first group that writes a class fixes it for everything under it | Put the entry under a group of its class, or make a group of its own |
| `a part needs a class (from itself or from a group above it)` | a part under groups without a class | Write the class on the part, or on its series group |
| `the kind of an entry does not change` | a group was to become a part (or the other way) | Make a new entry of the right kind and move what is under the old one, or **Duplicate as…** a part |
| `the class of a group with entries under it does not change` | the class fixes everything under the group | Make a new group of the other class and move the entries that belong there |
| `{catalog} has no entry {id}` | a code that is not in this catalog (another catalog, a typing error, in the trash) | Tab **Parts** › search, or **Trash** to restore it |
| `the supplier {code} is written twice` | two supplier rows of one entry name the same supplier | Keep one row per supplier: its code, MOQ, lead time |
| `the minimum order quantity of {code} is a number above 0` / `the lead time of {code} is a number of weeks` | a text or zero in those cells | Write a number, or leave the cell empty |
| `the quantity of the spare {id} per installed piece is a number above 0` / `a spare has no spares of its own` | a spare row without a quantity, or a spare listing spares | Write the quantity per installed piece; a spare's own spares are not tracked |
| `the price is a number` / `the price date is a date (YYYY-MM-DD)` | a price written with a currency in it (`120 EUR`), or a date in another form | The currency has its own field; dates are `2026-12-09` |
| `{code}: not an entry of the catalog {catalog} (a new part: leave the code empty, write create = yes and the parent)` (Import ODS) | a row of the spreadsheet with a code the catalog has not | For a new part: no code, `create` = yes and the `parent` group |
| `new row '{name}': the parent {parent} is not a group of the catalog` (Import ODS) | a new row under a part, or a parent written wrongly | Write the code of a group (`G-0004`) in `parent` |
| `supplier rows of {code}: not an entry of the catalog` (Import ODS) | the sheet *Supplier rows* names an entry the catalog has not | Correct the code, or take the row away |
| `{cls} has no attribute(s) {names}` | an attribute the class does not have | The attributes of a class are in [Attributes](help:ref-attributes) |
| `the supplier {code} is not in the register of the catalog (page Suppliers)` | a supplier row names a supplier that is not registered | Add it on the page **Suppliers** first |
| `the stock code {code} is used by {id} already` | stock codes are unique in a catalog | Check the two entries: one of them has the wrong code |
| `{id} has entries under it: delete them first, or make the whole branch obsolete` | a group is deleted only when empty | Delete its entries first, or **Obsolete** the group |
| `{id} is the spare of {list}: take it away from them first` | a spare in use is not deleted | Take it away from the parts that list it |
| `{file}: cannot be read (not JSON?) — left out of the catalog` | a file of the catalog folder is broken (a synchronisation conflict, an edit by hand) | Open the file and correct it, or take it out of `nodes/`; the rest of the catalog works |
| `the catalog was made in {folder}, but that folder is not one where OpenPnID looks: …` | a new catalog in a folder of your choice | Add the folder that holds it in **Settings › Program › parts catalogs** |
| `… The parts catalog is shared between projects, so a person has to approve this: request {n} is waiting …` | an AI asked to write in a catalog | Page **Requests**: approve or reject |
| `Nothing was changed. The same request {n} is already waiting for a person to approve it …` | an AI asked the same removal twice | Nothing to do twice: page **Requests**, approve or reject request {n} |
| `'{service}' is not a line service of this project — services: …` | a service code that neither the program nor the project knows (`product` for `PROD`) | Use one of the codes listed (operation `services` gives their titles), or add the project's own code on the page **Piping** |
| `{what}: service '{service}' not in line_styles.json nor in the model's 'services' — services: …` | the Load of the piping model met a service code nobody knows | Correct the service of that line to one of the codes listed, or add it to the project's services on the page **Piping** |
| `{tag} already has its {role} ({name}): the catalog gives a {cls} only one` | `component_add` of a role the item has already, and the catalog allows one | Use the component it has; a second one only for the roles that can be many (inlet, outlet, spare…) |
| `{tag} already has a component named {name}` | `component_add` with a name the item uses | Leave the name out: the next free one is proposed |
| `there is a battery limit {code} already` | `battery_limit_add` with a code in use | Choose another code, or use the one that exists |
| `'{code}' is not a utility of the PFD model — utilities: …` | a utility terminal names a utility the PFD model does not have | Add the utility on the page **PFD model › Utilities** first, or leave `utility` out |
| `PFD diagram {code} added to the PFD model (a new project has none yet)` | the first `generate` of a new project | Nothing to do: the PFD drawing has its entry now |
| `warn: the part {ref} named by an object is not in the section parts of the PFD model: …` | an object names a part (field `part`) the PFD model has no copy of — the section was edited by hand | Open the object, **Unlink**, then **From catalog…** again |
| `the part {ref} is a {cls}, the object a {other}: a class does not change` | a part of another class | Choose a part of the class of the object |
| `the part {ref} is not in a catalog this project can reach` | the catalog is not in the folders of this computer, and the project has no copy of the part | Add the folder of the catalog in **Settings › Program › parts catalogs** |
| `{what} is a copy (same as): link its master, the copies follow it` | a *same as* copy takes its data from the master | Open the master |
| `warn: part {ref} changed in its catalog since the project took it ({n} object(s)): …` | the part, or a group above it, was changed in the catalog | **Fix…**: *update* the objects, or *keep* the project's data |
| `warn: {item}: {keys} not as its part {ref} says (changed after it was taken)` | an attribute of an object from the catalog was changed in the project | **Fix…**: *restore* the part's values, or *unlink* the object |
| `warn: part {ref} is not in its catalog any more ({n} object(s)): the project uses its copy` | the part was deleted from the catalog (it may be in its trash) | Restore it in the catalog, or choose another part |
| `warn: part {ref} is obsolete in its catalog ({n} object(s))` | the part is not to be used for new work | Keep it, or choose another part (**From catalog…**) |
| `warn: the parts catalog {catalog} is not reachable from this computer: the project uses its copies of {refs}` | the catalog folder is not among the folders of this computer | Add it in **Settings › Program › parts catalogs**, or ignore it on this computer |
| `{what} ← {ref}: the part is less than the object asks ({keys}) — accepted only one by one, with force and the reason` | a conflict in Match to catalog | Accept it alone with the reason, or choose another part |

## When Load fails

A Load that finds an error in a record **skips that record only** and loads everything else; the record keeps its previous version in the database. The output ends with:

```
SKIPPED — 1 record(s) with errors were NOT loaded (the database keeps their previous version); everything else is loaded:
  ERROR: interlock IL-TV01-TEMP: interlock term '30010LS999': sub_equipment '30010LS999' not found
```

In the dashboard the Last action box shows `FAILED` (or `PARTIAL — records skipped` when only some records were refused) with the full text, the box on top of the page you loaded from shows the errors in red, and the tile stays orange until a Load has no error. A partial Load is possible for every model, the balance and the team included: a skipped stream keeps its previous values, a skipped RASCI row its previous rows. Read the message, correct the model file, Load again. A record of a plain line is named by its place in the file and by its number, or its ends when it has none yet (`line 4 (30010TK001:N9 → 30010PU001:N1) from: …`). An error of the whole file (broken JSON, unknown level) stops the load with "Nothing was written to the database." Typical causes:

| Message | Cause |
|---|---|
| `ERROR: Expecting property name enclosed in double quotes: line 1 column 3 (char 2)` | the file is not valid JSON (a missing quote or a trailing comma): the line and column are in the message |
| `ERROR: [Errno 2] No such file or directory: '…'` | wrong file name |
| `ERROR: {table} '{code}' not found`, `ERROR: sub_equipment '{tag}' not found`, `ERROR: equipment id {id} not found` | a row refers to something that is not in the database: load the models in order (BFD, PFD, Balance, Control, Piping, Team) |
| `ERROR: '{ref}': typical '{typical}' not found (load the PFD model first)` | the control model was loaded before the PFD |

::: detail
**What `--prune` means.** Without it Load only adds and updates. With it, what is in the database and not in the file is removed (units, equipment, alarms, users…). That is the normal way: the file is the whole truth.

**The database cannot be opened.** `ERROR: cannot open the database {file}: {error} — the folder must exist and be writable by you; it is chosen by OPENPNID_DB_DIR=…, XDG_DATA_HOME=…, XDG_CONFIG_HOME=…`: the database of a project lives in the user data folder of this computer, not in the project folder. Create that folder or make it writable, or point `OPENPNID_DB_DIR` (or `XDG_DATA_HOME`) to a folder of yours, then `openpnid init` again.

**Errors that name a missing project.** `project.json not found in {root} — run the command from the project folder …` or `no project.json in {here} or its parents — …`: go to the project folder, or pass `--root <folder>`, or set `OPENPNID_PROJECT` ([Team and projects](help:team-projects)).
:::

## "Changed since the last load"

The orange banner on every page, `Changed since the last load: pfd — Load in this order: BFD, PFD, balance, control, piping.`, says that a model file was saved and not loaded: the numbers on the tiles, the Tree, the views and Check still show the old database. Press the **Load** button of the banner (it has one per model, in order). The state is a fact of the project — the file on disk differs from the one last loaded — so the banner also appears for a file changed with a text editor or by a command, and it is the same on every computer that opens the project.

**Generate** loads the changed models before it runs; **Check** does not, but it says so first, as warnings:

| You see | What to do |
|---|---|
| `warn: the {model} model changed since its last Load: the Check sees the database, not the file — Load it first ({file})` | **Load** that model (the button of the banner, or `openpnid load {file}`), then Check again |
| `warn: the {model} model was never loaded: the Check sees only the database — Load it first ({file})` | the file was written (by hand, by a script, by an AI editing it) and never loaded: **Load** it, then Check again |

## The dashboard

| What you see | Why | What to do |
|---|---|---|
| A red box on every page: *OpenPnID was updated to …, but this dashboard is still running …* | the program was updated and the dashboard was not restarted: its pages are the old ones | Stop it (Ctrl+C in its terminal) and start it again ([Installation](help:installation#update)) |
| A button of a new version is "missing" | the same | The same |
| `folder name '{name}': letters, digits, spaces, '-', '_' and '.', not starting with a dot` / `{folder} already exists` (panel of the folders, **New folder**) | the name cannot be a folder, or the folder is there | Another name; an existing folder is entered by clicking it |
| `{folder} is not a folder` / `{folder} cannot be read: …` (panel of the folders) | the address names a file or a folder you may not read | The panel starts again from your home folder: go from there |
| *Check for updates? Yes / No* on top of the first page | the dashboard asks at every start (the choice of this computer) | *Yes* checks once, *No* or **×** does nothing this time; to stop the question choose *check at start without asking* or *never check* in Settings › This computer ([Update](help:installation#update)) |
| `Version {v} is out` | a newer release of OpenPnID is published | **what is new** reads its notes; **Update** when you want it ([Update](help:installation#update)) |
| `OpenPnID is up to date ({v}).` | the latest release is the one you run | Nothing |
| `OpenPnID was updated from {old} to {new}: what is new` | the first start with a new version on this computer | **what is new** lists what changed since {old}; **×** closes the line |
| `Update check: the release page cannot be reached ({reason}): no internet, or a proxy that refuses it` | the check could not read GitHub | Check the connection; behind a company proxy set the variables `HTTPS_PROXY` / `https_proxy` before starting the dashboard, or update by hand |
| `Update check: no release of OpenPnID is published yet` / `the release page answered {code}` | GitHub has no release, or refused the request | Try later, or update by hand from the repository |
| `check for updates first: no newer version is known` | **Update** pressed before a check found a newer version | **Check for updates** first |
| `git pull refused the update (local changes, or another branch): …` | the folder of the program is a clone with files you changed, or on a branch with no upstream | Keep your changes somewhere (`git stash`) or go back to the branch `main`, then **Update** again; nothing was changed |
| `the release {v} publishes no checksum (SHA-256) of its archive: nothing was changed — download it by hand from {url}` / `the release {v} has no archive to download (.zip): …` | the release cannot be checked, so it is not installed by itself | Download the archive from the page named, replace the folder by hand ([Update](help:installation#update)) |
| `the archive downloaded does not match its checksum (SHA-256 …, the release says …): nothing was changed` | the download is broken or not the one published | Press **Update** again; if it repeats, download by hand and report it |
| `the archive holds version {found}, the release says {want}: nothing was changed` / `the archive is not a folder of OpenPnID …` / `the archive holds a path outside its folder …` / `the archive downloaded is not a valid .zip …` | the archive is not what the release says | Nothing was changed: report it, update by hand |
| `OpenPnID is installed here as a package, not run from a folder of the program: …` | it was installed with `pip install .` (a copy in the environment) | Update the folder it came from and `pip install .` again, or install once with `pip install -e .` |
| `warn: the reinstallation failed: run  pip install -e .  in the folder of the program` | the program was updated, but `pip` could not install it again (offline, a proxy) | Run that command in the folder of the program, then start the dashboard again |
| `no version of before is kept on this computer` / `the copy of version {v} is no longer there ({folder})` / `git refused to go back to {v}: …` | **Back** cannot find the version of before | Install that version by hand (the releases page keeps every one) |
| `Only an administrator may update OpenPnID (openpnid passwd USER --admin).` | a dashboard with `--auth`: Update and Back are for an administrator | Ask the administrator |
| `Safety copy of the project before the upgrade of the database: {folder}` / `A safety copy of the project as it was is in {folder}` | the database of the project was upgraded by a new version; the project as it was is kept there | Nothing; to go back, copy the files from that folder ([Update](help:installation#update)) |
| `warn: the safety copy before the upgrade failed: {error}` | the copy could not be written (disk full, no rights) | The upgrade went on; make a copy of the project folder by hand if you want one, and check the space in the user data folder |
| Find on the page of a drawing: `{tag}: not drawn (yet), or the picture is older than the drawing — Generate, or export it again` | the tag is in the database but in none of the pictures of this drawing | Generate the drawing (a new object may be in the parking area of its sheet), or press **Export SVG + PDF**; an object of another drawing is found on that drawing |
| Find on the page of a drawing: `not found: no such tag` | the text is in no picture and is not a tag of the project | Check the spelling; a name or a line number is found only where the picture writes it |
| *the copy will look the same as the original: give it another name* (Save as) | the code and the name of the copy are those of the project | Change the name (or the code), or go on: only the folder will tell the two apart — under the name in the header and in the title of the browser tab |
| Two tabs or two headers that look the same | two projects with the same code and name (a Save as that kept them) | Look at the folder under the name, and at *fork of …* on the copy; give the copy another name in Settings |
| The box **Symbol** of an item shows names without pictures | the drawing library is not in the installation (`openpnid/webui/static/mxgraph`), and draw.io was not found or could not draw them: the pictures are then made by draw.io the first time, in a folder `_openpnid-symbols` of the project that is removed afterwards | Install the program again (the library comes with it); or check that the drawings can be exported (**Generate** writes the SVG files) and restart the dashboard |
| The box **Preview** is not on the right of the form of an item | the drawing library is not in the installation, or the browser blocks scripts | Install the program again; allow scripts for the dashboard |
| The box **Preview** or **Symbol** shows plain boxes instead of the symbols | the browser kept an old copy of the symbols, or did not get them (`/static/symbol-stencils.js`) | Reload the page (Ctrl+F5); if it stays, restart the dashboard |
| The box **Preview** shows `—` | the dashboard did not answer the preview (stopped, or an error in the form) | Reload the page; if it stays, restart the dashboard |
| `… drives … (TK) whose behaviour has no has_onoff — a driver serves an active machine` on the motor of an agitated tank | the motor was tied to the vessel | A motor drives the **agitator**, not the tank: in the form of the vessel press **+ agitator with its motor**, then delete the old motor or set its `drives` to the agitator |
| The box **Symbol** is not there | the class has one symbol only | Nothing to choose |
| A bar on top that stays blue: *in progress — … s* | a command is running in the background | Wait: the other buttons are disabled until it ends (the limit is 600 s). **Output** on the bar shows what it prints |
| `{label} is still running: wait for it to finish` | a second command was asked while the first runs | One at a time per project |
| *Close the drawing in draw.io (and its PDF) before generating* | asked before every drawing is rewritten | Close it, then **OK**: an open draw.io would save its old copy over the new drawing |
| `Close these files first (they are open in LibreOffice): …` | a list or a datasheet that would be rewritten is open | Close the document and press the button again |
| `ERROR: cannot write <file> — it is open in another program…` | a PDF or a spreadsheet locked by its viewer | Close it and repeat the command |
| `ERROR: the database of this project is not built on this computer (no such table: …)` | a command typed in a project folder that came from another computer (copied, synchronised, cloned with git) before its database was built here | `openpnid init`, then `openpnid load` of each model file in the order BFD, PFD, balance, control, team, piping — or open the project once in the dashboard, which does the same by itself ([Team and projects](help:team-projects#one-project-on-two-computers)) |
| `the database of this project is missing or cannot be read ({error}). It is outside the project folder…` | the same, answered to an operation of an AI: the folder was copied by hand, and the database is not in it | `openpnid init` and the Loads, or open it in the dashboard. To copy a project use `openpnid save-as` |
| `draw.io is installed as a snap here: a snap does not see {folder} (nor /tmp, nor hidden folders)…` | the export of a drawing failed because draw.io cannot read that folder | keep the project in a normal folder of your home, or install draw.io as .deb or AppImage |
| `{item} on {on} is not a mount: {nozzle} is a main nozzle of {host}…` | `mount` of a valve on a nozzle of a vessel: a line goes between them | the `connect` written in the message |
| `{tag} is a switch with switch_function {function}: its alarm is {want}, not {type}…` | `alarm_set` with a type that is not the one of the switch | leave the type out |
| *This project is open on the computer … too* | the dashboard is running on another computer on the same folder, or was not closed properly there | Close it there; if it crashed, **It is closed there** ([Team and projects](help:team-projects#one-project-on-two-computers)) |
| `…changed since this page was opened (last saved by … at …): nothing saved` | the file changed between opening the form and pressing Save | Reload the page and make the change again ([Concepts](help:concepts#the-safety-net)) |
| A tile with a **red dot** and *N record(s) SKIPPED at the last Load* | the last Load of that model refused some records | Read the errors in the output, correct them, Load again |
| `Refused: the request names the host {host}, not this dashboard. …` | the browser used a name the dashboard does not know as its own (a reverse proxy, a name of the computer it could not find), or a web page tried to reach it under its own name | Open the dashboard as `http://127.0.0.1:<port>`; behind a proxy, start it with `--allowed-host NAME` (or `allowed_hosts` in `config.json`) — [Team and projects](help:team-projects#a-dashboard-for-the-team-login-and-roles) |
| `Refused: the request comes from another site ({origin}).` | a form or a script of another site (or of another address of the same dashboard) tried to change the project | Nothing was changed. Work from the pages of the dashboard; behind a proxy that rewrites the name, declare the name the browser uses with `--allowed-host` |
| `Refused: the request is larger than 64 MB.` / `… must say its length (Content-Length).` | a request too large, or sent without its length (not a browser) | Split the import; a script must send `Content-Length` |
| `ERROR: openpnid web --host … without --auth: anybody on the network could change the projects. …` | an address that is not loopback was asked without a login | Add `--auth` (and passwords with `openpnid passwd CODE --admin`), or `--network-without-login` on a network you trust |
| Logged out right after `openpnid passwd` | removing a password or setting it again ends the sessions of that user | Log in again with the new password |
| `Address already in use` when the dashboard starts | another dashboard is running on that port | Use the one that is running, stop it, or start this one with `--port 8020` |
| Error 500 on the pages of a model | the model file is not valid JSON (edited by hand) | Open the file in a text editor and correct it, or copy its `.bak` over it |

## Drawings that are out of date or wrong

| What you see | Why | What to do |
|---|---|---|
| A production tile with a red dot, *older than the models: regenerate* | its files are older than the model files it depends on (file times) | **Generate** |
| A drawing tile with a red dot, *the drawing does not match the database (2 object(s) no longer exist, 1 not drawn): regenerate* | the drawing was saved from an old copy left open in draw.io, or was not generated after a deletion | Close draw.io and **Generate** |
| A red box above a picture: **This picture is OLD** | the SVG was not exported from the page as it is now: the export failed, or was not done after the last Generate | **Export SVG + PDF** on the page of the drawing; if it fails, read the next rows |
| `Export skipped: draw.io desktop executable not found: …`, or *Executable: NOT FOUND* on the Drawings page | draw.io desktop is not installed, or not where the program looks | [Installation](help:installation#draw-io-desktop) |
| The export ends with an error of draw.io | draw.io could not start or could not read the file | Open the `.drawio` file in draw.io by hand: if it opens, press **Export SVG + PDF** again; details in [Drawings](help:drawings#export-through-draw-io-desktop) |
| An object deleted from the model is still in the picture | the picture is old (the red box says so), or the drawing was not generated since | **Generate**, then look again |
| What you drew by hand in a BFD or PFD drawing is gone | only what OpenPnID draws is carried over there | Keep notes in the P&ID, where hand-drawn shapes on the sheets are kept ([P&ID](help:pid#what-is-regenerated-and-what-is-kept)) |
| A change of the model is not in the drawing | the model was not loaded when the drawing was made from a terminal | `openpnid load …`, then the command again; the buttons of the dashboard load by themselves |
| A symbol is not the one you expect | the symbol follows the attributes `symbol`, `type`, `valve_type`, `actuator_type` of the item; without them, `pump_type`, `exchanger_type`, `evaporator_type` or `impeller_type` | Set the attribute, Load, Generate ([P&ID](help:pid#symbols)) |
| `warn: sheet {sheet}: what is drawn does not fit {format} — {needs} would do` | what is on a sheet of the P&ID goes past its drawing area, or onto the title block | Choose a larger format in the tab Sheets, move an equipment to another sheet, or arrange the page in draw.io ([P&ID](help:pid#sheets)) |
| `warn: sheet {sheet}: what is drawn does not fit even on A0 — move something to another sheet` | too much on one sheet for any format | Move equipment to other sheets; for a typical, give it more parts ([P&ID](help:pid#sheets)) |
| `warn: the sheet '{name}' is no longer in the P&ID: what was drawn on it by hand is on the page 'REMOVED {name}'` | everything on that sheet went to other sheets (or was deleted) and you had drawn on it by hand | Open the page `REMOVED …` in draw.io, copy what you need to the right sheets, then delete the page |
| `warn: typical {code} has no instance: its page is kept as it was (nothing new drawn on it); restore an instance or add one to draw it again` | every instance of the typical was deleted: the page `TYPICAL <CODE>` has no objects to be drawn from, so the program leaves it as it was (your layout included) | Restore an instance on the page *Deleted objects*, or add one in the PFD model; Load and Generate. To drop the typical for good, delete it (`typical:<CODE>`) |
| In draw.io the tag (or the name) does not follow the symbol you drag | tags and names are texts on their own layers (*Tags*, *Names*), so that they can be hidden; a text on another layer cannot be attached to the symbol | Leave it: Generate puts it back against the symbol. Or select the symbol and its texts together and move them as one |
| `data of N shape(s) changed in draw.io (Edit Data) is not read back …` | a field of *Edit Data* (`name`, `description`, `tag`…) was changed in draw.io; the drawing only shows the data of the database | Change the value in the dashboard (or the model file), Load, Generate. The value typed in draw.io has been replaced already |
| `the number {n} of the loop {loop} is taken by {tag}: the next free number of the counter is given …` | `item_add` with `loop`: an object of the same class already has the number of the loop in that unit | Decide: keep the number given, or delete the new item; never a suffix A/B |
| `{equipment} already has a {cls} named '{name}'` | `item_add` or `item_set` with the name of another object of the same class in that equipment | Another name: it says which one it is |
| `the name has no '{n}': every instance will have the same object name` | `item_set` on an object of a typical with a name without `{n}` | Write `{n}` where the number of the instance goes (`Feed pump {n}`) |
| `'{tag}' is not the tag of a loop` | `item_add` with `loop` naming something that is not a LOOP | The tag of the loop (`30010TIC003`) |
| `{title} — not verifiable: {what} missing` (review) | a design rule needs a datum the model does not have yet: a line from the outlet, the set pressure of a PSV, the attribute of a limit | Give the datum (draw the line, fill in the attribute): the rule then checks by itself. It is never counted as passed |
| `accepting a finding needs its reason (text): what makes it right as it is` | **Accept…** (or `review_decide what=accept`) without a reason | Write why it is right as it is |
| `{key} is not a question to confirm (rule of type confirm): accept it with a reason instead` | **Confirm** on an observation that is not a *checked?* | Accept it with a reason, or correct the plant |
| `no finding of the review has the key {key} now — review lists them` | the observation is gone (the plant was corrected) or the key is written wrong | `openpnid review --json` gives the keys |
| `Nothing was decided. An AI does not accept or confirm a finding of the review: proposal {n} waits for the user in the assistant strip …` | an AI asked `review_decide` | Accept or Reject the proposal in the assistant strip |
| An observation is grey and says `then changed: …` (state *reopened*) | it was confirmed or accepted, then one of the values it covered changed (an attribute of the rule, the class, the variant) | Look again: confirm it again, accept it again, or correct the plant |
| `the id of a rule is lower case letters, digits and -: {id}` | **Add a rule** (or `design_rule_set`) with an id with spaces or capitals | `filter-dp`, `pump-pressure-gauge` |
| `a new rule needs class, and in fields a type among … and a title` | **Add a rule** without the class, the type or the title | Fill them in |
| `fields not known in a design rule: {names}` | a field the design rules do not have, in *other fields* | The chapter Design rules lists the fields |
| `other fields: not valid JSON (…)` | the box *other fields* of **Add a rule** | Write a JSON record: `{"expect": ["PDT"]}` |
| `Nothing was changed. The library of design rules is shared between projects, so a person has to approve this: request {n} …` | an AI wrote in the library of the design rules | Approve or reject request n (page Requests) |
| `{keys} of {tag} is a safety parameter: changing it needs the reason (safety_reason) …` | `attrs_set` on a safety parameter without `safety_reason` | Give the reason; it goes into the log of the value and the audit |
| `{keys}: a safety parameter — write the reason for the change (box at the top of the attributes)` | the form of an object saved with a safety value changed and no reason | Write the reason in the box *Safety parameters here*, Save again |
| `Nothing was changed. {keys} of {tag}: a safety parameter — an AI does not change it. Request {n} waits for a person …` | an AI tried to change a safety value | Approve or reject the request (page Requests) |
| `Nothing was changed. A safety mark is put or removed by a person: request {n} waits …` | an AI asked `safety_mark` | Approve or reject the request |
| `removing a safety mark needs the reason (reason): it goes into the audit` | **Remove the mark** without a reason | Write why the requirement no longer holds |
| `{tag} has no value for {key}: write the value first, then mark it` | `safety_mark` on an empty attribute | Write the value, then mark it |
| `Safety value {key} changed after {ref} (… → …: …) — checked against the requirement?` (review) | a value with a safety requirement was changed | Check it against the study; **Confirm…** (tab Status) |
| `library: rule {id} — a new rule needs a title and a type among …` (also `project:`) | a level of the design rules writes a rule the standard does not have, without `type` or `title` | Add them (chapter Design rules); the rest of the file is applied |
| `library: rule {id} to switch off is not a rule` (also `project:`) | `disable` names an id that no level has | Correct the id (`openpnid review --rules` lists them) |
| `…/design_rules.json is not valid JSON: …` (in the rules of the review) | a level file of the design rules is broken | Correct the file; meanwhile the other levels are applied |
| `not as the line: DN 40 on line 0002 of DN 50` (and `rating …`, `connection …`, `material …`; review) | an in-line object whose data are not those of its line or its pipe class (rule `inline-line-spec`) | Change the object (or the line), or accept it: a valve of a higher rating is often wanted. To switch the rule off: `disable` in `00_management/design_rules.json` (chapter Design rules) |
| `Check after the Load: {e} error(s), {w} warning(s) — the forms of the objects show theirs` | *Settings › Program › Check* is *also after every Load* | Open the form of an object: its findings are on top; the tab Status lists them all |
| `program.check is one of: on_request, after_load` | a value of the setting that does not exist (operation settings_set) | One of the two |
| The nozzles have no description in draw.io | the layer *Nozzle descriptions* is off (it is off in a new drawing) | *View › Layers* (Ctrl+Shift+L): turn it on; it stays on at the next Generate. A nozzle without description shows the name of its role |
| The page `TYPICAL <CODE>` is empty and the sheets of its instances are gone | the typical has no instance; a drawing made before this was fixed wrote the page empty and lost its layout | Restore the instances and Generate: the page is drawn again, its layout from scratch (or from a copy of the `.drawio` of before, if you have one) |
| Too many pages in the P&ID, one per equipment | every equipment has a sheet of its own until you group them | Tab **Sheets**: move equipment onto the same sheet, Save, Generate ([P&ID](help:pid#sheets)) |
| An instance of a typical moved in draw.io comes back where it was | the blocks of the instances are drawn from the page of their typical, side by side in the order of the sheet | Arrange the page of the typical (`TYPICAL <CODE>`); change the order of the blocks in the tab Sheets |
| An object moved in draw.io from one page of a typical to the other comes back | the database decides which part of the typical an object is on | Tab Sheets › Typicals: choose the part of its role, Save, Generate |

## Recovery

| What happened | What to do |
|---|---|
| You saved a wrong change in the dashboard | Copy `<file>.bak` over the model file (it is the version before your last save), then Load |
| You deleted an equipment or an item by mistake | *PFD model* › **Deleted objects** › **Restore**: the record comes back with its tag and with what named it — setpoints, alarms, connections, `drives`, `mounted_on` ([PFD model](help:pfd-model#deleting-renaming-and-retiring)) |
| You want a file as it was some days ago | `openpnid snapshot --log` lists the snapshots; `openpnid snapshot --restore <code> <file>` brings the file back as it was in that one; then Load it. Only if snapshots were taken ([Dashboard](help:dashboard#history-snapshots)) |
| The database is wrong or damaged | Never repair it: delete it (its place is printed by `openpnid init`) and open the dashboard, which builds it again from the model files — or run `init` and Load the six files in order with `--prune`. The files record every tag, so the tags are the same. `openpnid verify` checks it without touching anything |
| The model files are lost but the database is fine | `python3 gen/dump_models.py <project folder> -o <outdir>` writes the models from the database (a recovery tool: tag numbers are written as explicit `seq`, so a reload gives the same tags). It never writes over the real files |
| After an update of the program the dashboard says *Database upgraded from schema 0.11.3 to 0.13.0* | Nothing to do: a new version that needs new tables or columns adds them at the first opening, and so does any command (`openpnid load`, `check`…: the same as `openpnid init`). Tags, numbers and data are untouched; `openpnid verify` confirms it |
| After an update of the program the dashboard says *Database repaired (…): an upgrade had stopped half way, its views are back* | Nothing to do: an earlier upgrade of the database was interrupted (the database was busy) and has been done again at this opening. Nothing in the model files is touched |
| A page shows only `Error: no such table: v_…` | the database lost its views in an upgrade that stopped half way (a bug of two versions, now repaired by itself) | Restart the dashboard: at the opening it does the upgrade again. From the command line: `openpnid init` in the project folder |
| Load of the PFD: `PFD stream N: CHECK constraint failed: (to_unit_id IS NOT NULL) + … = 1` | the database still has the table of the streams of before, which refuses an open end (its upgrade had failed on projects begun with a very old version) | Restart the dashboard (it upgrades the database at the opening), or `openpnid init`; then Load the PFD model again |
| `the table stream has a definition this upgrade does not recognise — nothing changed` / `the table stream was rebuilt but still refuses an open end` | the upgrade of the table of the streams could not be done; the database is as before and still works, but a stream with an open end is refused | Send the output of `openpnid init` to the developers |
| A drawing was ruined in draw.io | The `.drawio` file is the only owner of the layout. Bring it back from a snapshot (`openpnid snapshot --restore <code> 03_schematics/pid/<file>.drawio`) or from your backup; Generate rebuilds everything else |
| You are not sure the files and the database agree | `openpnid verify`: it rebuilds the database from the model files in a temporary folder and compares tags, equipment ids and line numbers. `verify: OK` means that deleting the database would lose nothing |
| You want to know who changed what | `00_management/audit.jsonl` ([Team and projects](help:team-projects)) |

## FAQ

The everyday procedures — a new object, a line, a sensor on a line, a cap, a motor — are step by step in [How do I…](help:how-to).

**Why do I lose what I draw by hand in the BFD or the PFD?** Because those files are rebuilt from the database and only the positions of the objects OpenPnID knows are put back: notes, extra shapes and hand-drawn lines are not ([Drawings](help:drawings)). The **P&ID** is different: what you add by hand on its sheets — lines, notes, shapes, whole pages — is kept ([P&ID](help:pid#what-is-regenerated-and-what-is-kept)).

**Why does my P&ID have no pipes?** The pipes come from the piping model: make the lines — **Connect** on a nozzle and click the other end ([Connections](help:connections#guided-connection-from-a-nozzle)) — and Generate the P&ID again. Lines whose ends are not on the page are drawn to off-page connectors.

**Why are the numbers on the tiles different from my file?** The counts come from the database, so they show the last Load.

**Why does Check say nothing is wrong, and the P&ID is empty?** The P&ID shows the tagged items of the PFD: an equipment without items draws nothing. Add the items, then Generate.

**My instrument is on the P&ID but floats next to the tank.** It is not mounted: Check says `made to be mounted are on nothing`. **Mount** it on a nozzle of the tank, or put it on a tap of a line.

**How do I move a project to another computer?** Copy or synchronise the project folder: the files are the project. The other computer builds its own database from them, with the same tags ([Team and projects](help:team-projects#one-project-on-two-computers)).

**`No module named p15chain`**: an old script still calls the program by its old name. Write `openpnid …` (or `python3 -m openpnid …`) instead ([Projects of older versions](help:older-projects)).

**Can I edit the database?** No. The next Load overwrites it. Edit the model file, Load.

**Where do I report a bug?** Note it in `ISSUES.md` at the root of the project (Date, Area, Description, Status), the file made by `new` for this.

::: example
**A failed Load, a Check with errors, and the repair**

1. You edit the control model in a text editor and add an alarm row for `30010TT001`, type `L`, value `90`, state `*`, and also a typing error in the logic of the interlock: `NOT 30010LS999`. On the Dashboard the *Control* tile turns orange (*changed, to be loaded*): press **Load** on it.
2. The Last action box shows `Load control model PARTIAL — records skipped`, the counts of what was loaded (the new alarm is in), then `SKIPPED — 1 record(s)…` and `ERROR: interlock IL-xxx: interlock term '30010LS999': sub_equipment '30010LS999' not found`. The tag does not exist: the level switch is `30010LS001`. The interlock kept its previous logic in the database.
3. Correct the logic to `NOT 30010LS001 AND NOT 30010TT001.HH`, Load again: `Loaded CTRL: 1 states, 2 equipment_states, 4 setpoints, 4 alarms, 1 interlocks`, no SKIPPED line.
4. Press **Check**. Among the warnings it prints an error: `! 30010TT001 state *: alarms not in order LL < L < H < HH`. The new alarm L at 90 °C is above the existing H at 70 and HH at 80.
5. In the Control model page open the alarm and put the L value below 70 (say 10). **Load control model**, **Check**: `OK — warnings only`.
6. If you had saved a wrong value from the **Control model** page, `ctrl_model.json.bak` would hold the file as it was before that save. A file edited only with a text editor has no `.bak`: keep your own copy.
:::
