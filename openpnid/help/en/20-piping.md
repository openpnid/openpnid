---
title: Piping and lines
summary: Pipe classes, lines from nozzle to nozzle with a pure number, tees and reducers, process values suggested by the balance, networks, the line list and the lines on the P&ID.
group: Building the project
---

The piping model (`03_schematics/pid/piping_model.json`, level **PIPING**) describes the pipes between the objects of the PFD model: every **line** goes from a nozzle to a nozzle, has a pure **number**, a service, a pipe class and a DN, and carries process values per operating case that the balance suggests and you decide. From it the toolchain draws the lines on the P&ID and writes the **line list**. It is the fifth tile of the dashboard chain, loaded last.

::: quick
**Lines in ten lines**

1. **Piping** › *Pipe classes from the library*: copy the classes you use (`A1`, `A2`, `B1`, `B2`, `B3`) into the project. Edit the copy if the project needs other sizes or limits.
2. Dashboard › tab **Settings** › *Lines*: choose the **master case** (the balance case the line list and the sizing refer to).
3. Make a line **from a nozzle**: open the item in the PFD model and press **Connect** on the nozzle, then click what it is joined to — a nozzle of another object or a battery limit. The line is made and loaded and its form opens ([Connections](help:connections#guided-connection-from-a-nozzle)). An outlet that already feeds a line gives a **tee** by itself.
4. In the form of the line: service, pipe class, DN; **+ in-line object…** for the valves it crosses, **+ tap with an object…** for instruments, drains and vents on the pipe. Give `stream` (a PFD stream) or `utility` so that the balance can suggest the flows. A change of size is a **RED** item between two lines (class under *piping fittings* in the PFD model).
5. You can also write a line by hand — *Piping* › *Lines* › **+ New**, `from` and `to` as `TAG:nozzle` — or pick two ends on the **Connections** page. Each new line gets its number at the Load of the piping model, which the buttons above run for you.
6. **Check**: nozzles used twice, DN not in the class, design pressure above the class limit, values that drifted from the balance.
7. Open a line and type the values the balance cannot know (a pump's capacity, a vendor's figure): they become *manual* and are kept.
8. **P&ID → Generate**: the lines appear between the nozzles, through the valves, with the style of their service.
9. **Lists → Lines**: the line list (`04_lists/line_list/<code>-LL-001.ods`).
10. Changed the balance? **Load** balance, then piping: the suggested values follow, yours stay, and Check tells you where they differ by more than 5 %.
:::

## What a line is

A line is a piece of pipe between two **nozzles**: of an equipment (tank, pump, exchanger), of a valve, of a **tee** or a **reducer**, or a battery-limit **terminal** (`BL-RAW`) or a **port** of a typical. Like a wire in KiCad goes from pin to pin, a line goes from nozzle to nozzle, and nothing else: a line never ends "on" another line. Where a pipe branches there is a `TEE`, where its size changes there is a `RED`; both are ordinary tagged items of the PFD model (`30010TEE001`, `30010RED001`), drawn on the P&ID, left out of the equipment list and of the RFQs (behaviour `fitting`).

The rules, decided for the 15P system:

- **In-line objects do not end a line.** A manual valve, an automatic valve, a check valve, a flow instrument (element, totaliser, transmitter, local indicator), a flexible connection, a sight glass (the classes of `inline_classes` in the catalog: `HV XV TV PV LV FV CV PCV RO STR SR SMP FE FQ FT FI FX SG`) belong to the line that crosses them: write them in the line's `inline` field, in order. A line may well end at a valve's nozzle — that is how you say that the **class or the service changes** there (a pressure reducing station, a steam trap: the line of the steam ends at the trap's inlet, the line of the condensate starts at its outlet).
- **One DN per line.** A change of DN is a `RED` with a line on each side, so that every line has one flow and one tube.
- **A tee cuts the main line too.** A header with six branches is six pieces of header plus six branches: each piece carries its own flow. The pieces connected through tees, reducers and in-line objects form a **network** (the column `network` of the line list: the smallest number of the group), so you can find the header again.
- **A change of size is another line.** One line has one DN, because size, wall, insulation and what is bought are of the line. A flowmeter or a control valve smaller than its pipe makes three lines with a reducer between each two. You do not build them by hand: in the form of the line, box *Manoeuvres* › **Another size around**, choose the object (or the first and the last) and its DN; for an assistant the operation `reducer_add`, which also puts a single reducer after or before an element. It makes the reducers with their tags and DN, cuts the line there, and every in-line object, tap and value stays on its part. The number stays on the first part; service, class, insulation, design and process values are the same on all. What you had confirmed on the line is *proposed* on the new parts: nobody confirmed it there yet.
- **Drains, vents, sample points and instrument connections are taps** of the line, not lines: a small nozzle on the pipe that carries one object ([Taps](#taps)). **Bypasses** of a valve or an instrument are part of the line.
- **Two lines join at a tee, never at a tap.** A tap carries an object; if a pipe leaves from there, it is a branch: a `TEE` and a line.

A line whose end object was **deleted** keeps everything and gets `open` as that end: see [Lines with an open end](help:connections#lines-with-an-open-end).

## The number

The number of a line is **pure**: it identifies the line and nothing else. The database assigns it at the first Load (`0001`, `0002`…, four digits, unique in the project), writes it back into `piping_model.json`, and never gives it again — a deleted line keeps its number retired, like a tag (the retired numbers are written at the end of `piping_model.json`, `retired_lines`, so a database rebuilt on another computer does not give them again either). DN, service, class, insulation are **attributes**: a change of DN or of class never changes the number.

A **speaking name** can be composed from the attributes, for example `DN50-PROD-0012-A1-H`; it is text only — never a key, never stored. The template is in the dashboard, tab *Settings* › *Lines* (`line_name`: `{dn}`, `{service}`, `{number}`, `{pipe_class}`, `{insulation}`), the P&ID writes on each line either the number or the name (`line_label`), and the line list has both.

The client's own line number, when there is one, goes in `line_client`, free text, like `tag_client` for the objects.

## Taps

A line has its two ends, and it may have **taps**: the minor nozzles of the pipe, where a thermowell, a pressure transmitter, a drain or vent valve, a sample valve is mounted. A tap is to the line what a thermowell nozzle is to a tank ([PFD model](help:pfd-model#mounted-objects)).

- The quickest way to make a line is from the nozzle it starts at: **Connect** in the form of the item ([Connections](help:connections#guided-connection-from-a-nozzle)).
- In the form of a line, **+ in-line object…** and **+ tap with an object…** list the objects that are still free: no tag to remember ([Connections](help:connections#guided-connection-from-a-nozzle)).
- **The line comes first.** Make the line, Load, then add its taps in the field `taps` of the line form, one per row: `NAME ROLE ITEM [after REF] [# note]` — or from the **Connections** page: object in `from`, `L0012` in `to` ([Connections](help:connections#mounting)).
- **NAME** is `T1`, `T2`… and is given by the Load, like the number of the line: write `new` for a new tap. The name is written back into the file, never changes and is never given again on that line (the counter `tap_next` is in the file too, so the other computer agrees). The reference of a tap is `L0012:T1` — the tag of something that has no tag of its own.
- **ROLE** is one lowercase word of yours: `instrument`, `drain`, `vent`, `sample`, `spare`.
- **ITEM** is the tag of the **one** object mounted on the tap: an instrument, a valve, a cap. `-` leaves the tap open.
- **A tap is a branch: the line does not pass through what is on it.** The valves that go on a tap are those of a branch — a drain, a vent, a sampling point: the classes of `tap_valve_classes` in the equipment catalog, `HV`, `XV`, `SMP`. A check valve, a sight glass, a flow element or transmitter, a strainer, a control valve go **in the line** (`inline`): the windows do not offer them for a tap, and Check says when one sits on a tap. A valve on a tap with nothing after it (no line from its other nozzle, nothing mounted on it) on a tap that is not a `drain`, `vent` or `sample` is reported too: perhaps it belongs in the line.
- **after REF** says where along the line: after that in-line object (none: before the first one).

### The order along the line

The order is written in two fields — `inline` lists the in-line objects in the order of the flow, from `from` to `to`; each tap says with `after` after which in-line object it sits, and the taps of the same stretch follow the order of their rows — and the form of the line shows it as **one sequence**: the table **Along the line**, above the form. Its first row is the `from` end, then the in-line objects and the taps as they come along the flow (a tap with its name, role and the object on it, or *open*), the last row is the `to` end; the columns are tag or tap, class, type (*in-line* or *tap*) and description.

- **↑** and **↓** move one element by one place. Only that element moves: an **in-line object passes the taps**, which keep their place (a tap that was *after* it is then after the object before, or at the start); a **tap that passes an in-line object** is then *after* it, or *after* the one before. The program rewrites `inline`, the `after` of the taps and the order of the rows of `taps`, saves the piping model and loads it: the P&ID follows at the next Generate. The ends do not move.
- **+ in-line object…** and **+ tap with an object…** ask **after…**: at the start (right after `from`), after any element of the sequence, or at the end (right before `to`, the default). The object is created in its place.
- **+ tap with an object…** also asks the **role of the tap**: empty for an instrument or a cap (the object gives it), **drain**, **vent**, **sample** or **flush** for a valve where the line ends — the Check then does not say *perhaps it belongs in the line*. The same as `tap_role` of the operation `mount`.
- There is no dragging: only the arrows. The fields `inline` and `taps` stay editable by hand, with the same meaning.
- **Every tag opens the form of its object** (the start and the end: the table of its nozzles); a form opened from here has a button back to the line, and **Save** goes back to it.
- **Disconnect** on an in-line object takes it out of the line: the line closes over it (the taps keep their place) and the object stays in the PFD model, free — *+ in-line object…* offers it again. On a tap with an object, **Disconnect** empties the tap: the object is free, the tap stays, open. Both after a page that says what changes.
- **Delete tap** removes a tap from the line, with the object on it if there is one (the object stays in the model, free). Its name is not given again (`tap_next`). On the P&ID the tap disappears at the next Generate and the two pieces of line that met there become one: the route drawn by hand of both is kept, through the place of the tap.
- **put in line**, on a tap that carries a valve or another in-line object, moves it **into** the line at the same place: the tap goes, the line now passes through the object. That is how a valve put on a tap by mistake is set right in one click.

For example a feed line with one automatic valve, three manual ones, two drains and three sensors: add them in any order, then press ↑ on each until it is in its place — `T1 PT, HV101, T2 drain, XV101, T3 TT, HV102, HV103, T4 drain, T5 PT` gives `"inline": ["…HV101", "…XV101", "…HV102", "…HV103"]` and the taps `T1` (no `after`), `T2 after …HV101`, `T3 after …XV101`, `T4` and `T5 after …HV103` — the same as written by hand.

```json
{"number": 12, "from": "30010PU001:N2", "to": "30010TEE001:N1", "inline": ["30010HV001"],
 "taps": [{"name": "T1", "role": "instrument", "item": "30010PT001"},
          {"name": "T2", "role": "drain", "item": "30010HV002", "after": "30010HV001", "note": "low point"}],
 "tap_next": 3}
```

**A tap has no data of its own.** Its size is the size of the connection of the object mounted on it, its connection is the mating one (a `thread BSP male` transmitter makes a `thread BSP female` tap): change the object and the tap follows. The table under the field shows them. A tap that must exist before its object is known carries a **cap** (class `CAP`, a tagged fitting of the PFD model with `size` and `connection` on its nozzle): the cap holds the data, and is replaced by the object later. A tap left open is reported by Check.

In a **typical** the taps are written once on the typical's line, with the item by role (`EVAP_STAGE.t_out`); every instance gets a tap with the same name and its own object. The table *Along the line* of a typical line works the same way, by role: its links open the forms of the objects of the typical.

When a line is cut by a **tee** ([Connections](help:connections#tees)) the taps stay on the piece that keeps the number; move by hand those that belong to the new stub. On the P&ID a tap is a dot on the line, joined to its object ([P&ID](help:pid#taps-and-mounted-objects)).

| Message | Meaning |
|---|---|
| `tap name 'X1' — the names are T1, T2… and are given by the Load` / `tap T1 twice` | Leave the name empty (`new`) for a new tap |
| `tap name T1 was given on this line before and is retired` | A name removed is never typed again, and a tap is not renamed: `new` for a new tap |
| `tap_next '…' — the counter of the tap names` | The counter is written by the Load: remove what was typed |
| `… is already on the tap L0002:T1` / `is already mounted on 30010TK001:N7` | One object, one place |
| `… is in-line on this line — an object is either crossed by the line or mounted on a tap` | A valve in `inline` cannot be on a tap too |
| `after '…' — not an in-line object of this line` | `after` names an object the line crosses |
| `L0012:T1 is a tap of a line: a tap carries a mounted object … two lines join at a tee` | A line cannot start or end at a tap |
| `…:N21 carries the mounted object 30010HV003` | A line cannot end at a nozzle that carries an object |
| `30010PT001 (PT) does not interrupt the pipe — mount it on a tap of the line ('taps')` | A pressure or temperature instrument written in `inline` |
| `tap L0012:T1 carries 30010PT001, which is deleted` | Mount another object, or a cap |
| `warn: N open tap(s): L0012:T3…` | A tap with no object: mount one, or a cap |

## Pipe classes

A pipe class says what the pipe is made of and how it is joined: material, tube standard, joining, connection (flanges, clamps), gasket, surface finish, rating, the **pressure limit per temperature** (`limits`: pairs of °C and bar(g), interpolated), the **services** it may carry, whether it is hygienic, and the **tube for every DN** (`dn`: outside diameter and wall). The code is short and means nothing by itself (`A1`, `B1`); the description says what it is.

The classes live in a **library**: the toolchain's `pipe_classes.json` (five provisional 15P classes: `A1` stainless 304 PN10, `A2` stainless 304 PN16, `B1` carbon steel PN40 for steam and condensate, `B2` carbon steel PN16 for flammable solvents and vacuum, `B3` carbon steel PN16 for water circuits; `B2` and `B3` from DN15 to DN400), the folder `~/.local/share/openpnid/pipe_classes/` for your own files, and `toolchain.pipe_class_library` in `project.json` for a shared one. A project **copies** the classes it uses into its piping model (*Pipe classes from the library* on the Piping page, or `openpnid pipeclass import A1 B1`): the copy is the project's, later changes of the library do not touch it, and a class the client imposes is added only to the project (*Pipe classes* › **+ New**).

::: warning
The five library classes are **provisional**: typical commercial tube dimensions (for carbon steel the normal walls of DIN 2448) and typical flange deratings. No wall is calculated for your project: an engineer verifies it with EN 13480-3 (pressure, vacuum, corrosion, loads) and the limits with EN ISO 1127 / EN 10220 and EN 1092-1 before a document is issued, and correct the project's copy.
:::

::: detail
**The inside diameter** is never typed: it is `od_mm - 2 × wall_mm` of the class at that DN (column `id_mm` of the views and the line list). A DN the class does not list is an error of Check: `line 0012: DN 65 is not in pipe class A1 (sizes: 15, 20, 25, …)`.

**Service against class.** A class with a `services` list refuses other services with a warning (`service LS is not among the services of pipe class A1`). A project service (`SYR`, see below) of the same style group as a listed one (`PROD`, group *process*) is accepted. An empty list accepts everything.

**Design pressure against the class.** With `design_pressure` and `design_temperature` on the line, Check interpolates the class limit at that temperature and warns when the design pressure is above it; outside the table it says `pipe class A1 has no pressure limit at 250 °C`.
:::

## Services

The **service** of a line is the fluid or utility code: `PROD`, `PV`, `LS`, `SC`, `CWS`, `N2`… the list of `line_styles.json`, each with a **style group** that gives the colour and the width on the P&ID (process lines: `rank` main 2 px / secondary 1 px). A project adds its own codes in *Project line services* — `SYR` syrup, `OIL` vegetable oil, with the group `process` — when "product" is not precise enough. The field `fluid` is free text for what actually flows (`raw material`, `saturated steam 3 bar(g)`).

## Where the values come from

The balance is made elsewhere and **recorded** in the balance model, on the PFD streams between equipment and in the utility consumptions of each equipment. A line is finer than a PFD stream (a stream becomes a suction line, a discharge line, two branches…), so the toolchain does not compute anything: it **suggests**, and the line decides.

At every Load of the piping model, for every line and every operating case:

- a line with a **`stream`** takes the values of that PFD stream (mass flow, volume flow, temperature, pressure, density, viscosity, phase); the flows are multiplied by **`fraction`** (default 1: `stream 104 × 0.5` for a line that carries half of it);
- a line with a **`utility`** that ends on an equipment takes that equipment's consumption of the utility in the case (`consumption #2 STEAM`); on a typical line this gives each instance its own figure;
- a line with neither, which ends at a tee, a reducer or an in-line object, takes the **sum of the lines beyond it** (`sum of 0005, 0006`): a header gets the sum of its branches, the pipe after a reducer the value of the pipe before it. The sum uses your values where you typed them.

The suggestions are written into the file with the status **`suggested`** (orange in the form and in the line list) and follow the balance at every Load. A value you type becomes **`manual`** and is kept; set it to `confirmed` in the raw JSON when it is final. Check compares manual and confirmed values with the current suggestion and warns above **5 %**: `line 0019/DES: mass_flow 1200 (manual), the balance suggests 1000 (+20%)`. Clear a manual value to go back to the suggestion.

The **master case** (Settings; `piping_setup` with `master_case` for an AI or the command line; a line may name its own in `master_case`, e.g. the CIP case for the CIP lines) is the case the line list's *Lines* sheet shows and the sizing refers to: until it is named the list has no process values and Check says *no master case*. No margin is added anywhere: what the balance says is what you get.

::: note
Velocity and pressure drop are **not** computed by the toolchain (decided on 4/11/2026): they are calculated apart, with the pressure-drop workbook, and will come with the 3D model when lengths and fittings exist. The line list gives the tube (inside diameter) and the flows you need for that.
:::

::: note
**AI:** the operations `line_set` (the fields of one line or of several: service, pipe class of the project, DN, insulation, design conditions…), `line_values_set` (the values of a case) and `nozzle_attrs_set` (size, rating, connection of a nozzle). The values an AI writes are *proposed* — purple in the table of the values — until you confirm them: tick *Confirm the values proposed by an AI* in the form of the line, or type your own; Check counts them until then. An AI never changes a value you confirmed. The same holds for the fields of a line an AI writes with `line_set` — service, pipe class, DN, design pressure and temperature, insulation: the form marks them *proposed by an AI* until you tick *Confirm the fields proposed by an AI* or change them, and Check warns *line(s) with fields proposed by an AI* until then. The other fields (note, rank, tracing…) are not proposed.
:::

## Typicals

A line inside a typical is written once, with `typical` set and the ends as `TYPICAL.role:nozzle` (or `port:CODE` for the typical's ports), and the Load makes **one line per instance**, each with its own number (`numbers`: instance equipment id → number, written back). Its values are the same for every instance (instances are identical by design); `utility` works per instance, `stream` is not allowed (each instance has its own streams: type the values). The TYP page of the P&ID draws these lines by role, the instance pages copy their layout. A blueprint exports the typical's lines (layer `lines`) and the import brings them back under the new code ([Blueprints](help:blueprints)).

A line from the outside to an instance uses the real tags (`30010TEE001:N3` → `30020PU001:N1`) or the instance's port (`2:STEAM` = port STEAM of equipment #2).

## Check and the views

| Message | Meaning | What to do |
|---|---|---|
| `nozzle {tag}:{nozzle} is the end of 2 lines (0005, 0006) — one line per nozzle (a branch needs a TEE)` | two lines on one nozzle | add a TEE, or correct one of the ends |
| `line {n}: nozzle {tag}:{nozzle} no longer exists` / `{side} object {tag} is deleted` | the PFD changed under the line | correct the end, or delete the line |
| `{tag} is in-line on 2 lines` / `is in-line on line {n} and the end of another line` | an object cannot belong to two lines | one or the other |
| `line {n}: in-line object {tag} ({cls}) is not an in-line class` | a pump cannot be crossed | end the line at its nozzle |
| `line {n}: DN {dn} is not in pipe class {code}` | the class has no such tube | another DN, or add the size to the class |
| `warn: line {n}: service … is not among the services of pipe class …` | class / service mismatch | another class, or add the service to the class |
| `warn: line {n}: design pressure … above the limit of pipe class … at … °C` | the class is too weak | another class, or lower design conditions |
| `warn: line {n}: DN {dn} differs from nozzle {tag}:{nozzle} (DN …)` | the nozzle `size` attribute says otherwise | a RED, or correct the nozzle |
| `warn: {tag} (TEE): 2 of 3 nozzles connected` | a free nozzle on a fitting | add the missing line |
| `warn: {tag} (PU): process nozzle(s) N2 (discharge) with no line, no mounted object and no cap` | a suction, discharge, inlet or outlet left free (once per typical for an object of a typical) | connect it, or a cap if it stays closed |
| `warn: line {n}/{case}: {property} … (manual), the balance suggests …` | your value drifted from the balance | decide, then update or confirm |
| `warn: piping: no master case` | Settings not filled | choose the master case |
| `warn: {n} line(s) with missing data … see view v_line_missing` | service, class, DN or design conditions missing | fill them |

Views: `v_line` (every line with its ends, tube and references), `v_line_value` (values per case with status and source), `v_line_list` (the line list as a table), `v_line_missing`, `v_nozzle_unconnected` (the lines still to draw), `v_inline_item` (every valve with its line: the DN of the valve is the DN of the line), `v_tap` (every tap with its line, place, object, size and connection), `v_mounted` and `v_unmounted` (the mounted objects and those still on nothing), `v_network`, `v_pipe_class`, `v_pipe_class_dn`, `v_line_service`. See [Views](help:ref-views).

## The line list

**Lists → Lines** (or `openpnid lines --ods`) writes `04_lists/line_list/<code>-LL-001.ods` with these sheets:

- **Lines**: one row per line, every unit together (column *Unit*, from the `from` object, to filter): number, client number, speaking name, network, service, fluid, from, to, in-line items, DN, class, OD, wall, inside diameter, rank, the master case and its values (suggested in orange with `*`), design pressure and temperature with the class limit at that temperature (design pressure in orange when above it), insulation, tracing, test, note.
- **Cases**: line × case, every property, with the source of the suggestion.
- **Networks**: the networks with their lines.
- **Taps** (only when the lines have taps): line, tap, role, the in-line object it follows, the mounted item with its name and class, the size and the connection of the tap (those of the object: the mating connection), service, DN and class of the line, note. An open tap says *open*.

`openpnid lines` prints the same on the screen, `--network 0004` one network only.

## The lines on the P&ID

**P&ID → Generate** draws every line of the database on the page(s) of its ends: from the nozzle of the first object, through the in-line objects (one segment per stretch, the label on the first), to the nozzle of the last. The style comes from the service (colour, width, dash of `line_styles.json`), the label is the number or the speaking name (Settings). A line whose other end is on another sheet gets an **off-page connector** (`0005 → 15P-DRY-30020-PID-001`, the drawing number of that sheet); a line from a battery limit gets a **terminal** symbol; both are placed on the margin and keep the position you give them. Tees and reducers are symbols on the *Lines* layer with their tag. Waypoints are kept at every regeneration; the TYP page's waypoints are copied to the instance pages. Details in [P&ID](help:pid).

::: example
**The feed of two evaporation stages**

The feed tank `30010TK001` feeds two evaporation stages (typical `EVAP_STAGE`) through a transfer pump. The pump suction is DN40, the tank outlet DN50; the discharge splits to the stages.

1. PFD model, equipment #1 *Feed tank*: nozzle `N11` (`outlet`, DN50) on the tank; a manual valve `HV` "Tank outlet valve"; a `RED` "Pump suction reducer" (nozzles N1 DN50, N2 DN40); a `TEE` "Feed distribution tee" (N1 port_1, N2 port_2, N3 port_3, the branch). Load PFD: `30010HV001`, `30010RED001`, `30010TEE001`.
2. Settings › Lines: master case `DES`. Pipe classes: copy `A1` and `A2`. Project service `SYR` (group *process*).
3. Lines:
   - `BL-RAW` → `30010TK001:N1`, SYR, A1, DN50, `stream` 11, design 6 bar(g) / 90 °C, insulation H 50 mm, electric tracing;
   - `30010TK001:N11` → `30010RED001:N1`, SYR, A1, DN50, inline `30010HV001`; values typed by hand: 500 kg/h at 60 °C in `DES` (the pump's capacity, which the balance does not know);
   - `30010RED001:N2` → `30010PU001:N1`, SYR, A1, DN40 — no reference: the Load gives it the values of the line before the reducer (`sum of 0002`);
   - `30010PU001:N2` → `30010TEE001:N1`, SYR, A2, DN40 — the Load gives it the sum of the two branches;
   - `30010TEE001:N3` → `30020PU001:N1`, `stream` 12, and `30010TEE001:N2` → `30020PU002:N1`, `stream` 15.
   - In the typical: `EVAP_STAGE.feed_pump:N2` → `EVAP_STAGE.evaporator:N1` (values typed: 250 kg/h); `port:STEAM` → `EVAP_STAGE.evaporator:N4`, service LS, class B1, DN25, `utility` STEAM (each stage gets its own consumption: 42.9 kg/h in DES).
4. Load piping: `New line numbers (written back to the model file): 0001 … 0010`. `openpnid lines` shows the flows: 500 kg/h on the suction, 250 on each branch, 42.9 kg/h of steam per stage.
5. Check: `30010TEE001 (TEE): 3 of 3 nozzles connected`, no warning; change the design pressure of a line to 16 bar(g) and Check says the class A2 limit at 90 °C is 13.7 bar(g).
6. P&ID → Generate: the sheet of the feed tank shows the tank, the valve, the reducer, the pump and the tee joined by the lines, two off-page connectors to the stages; the sheet of each stage shows its feed line from the tank's sheet and its steam line from the port.
7. Lists → Lines: the line list.
:::

::: detail
**The piping model file.** `piping_model.json` has `master_case`, `line_name`, `line_label`, `services`, `pipe_classes` and `lines`. A line: `from`, `to` (`TAG:nozzle` — the nozzle by name `N1` or by role `suction`; `BL-CODE`; `<equipment id>:PORT`; in a typical `TYPICAL.role:nozzle` or `port:CODE`), `service`, `fluid`, `pipe_class`, `dn`, `rank` (`main` | `secondary`), `stream` + `fraction`, or `utility`, `inline` (list of tags, or `TYPICAL.role`), `insulation` (`H` heat conservation, `C` cold, `P` personnel protection, or text), `insulation_thickness` (mm), `tracing`, `design_pressure` (bar(g)), `design_temperature` (°C), `test`, `master_case`, `line_client`, `note`, `values` (`{CASE: {property: [value, uom, status, source]}}`), `number` (written by the Load) or `numbers` (typical lines: `{"<equipment id>": number}`). Properties are those of the balance (`mass_flow`, `vol_flow`, `temperature`, `pressure`, `density`, `viscosity`, `phase`, plus the project's own).

**Numbers by hand.** A line may be given a `number` before its first Load (an old project's numbering): the counter moves past it. A number used twice in the file is refused.

**Joined lines.** `joined_lines` keeps, whole, the records of the lines that left the model when two lines were joined through a valve ([Connections](help:connections#a-valve-between-two-lines)): date, user, the line it went into, the valve. Nothing reads them: they are there to copy back a value.

**Prune.** With `--prune` (the dashboard's Load) a line no longer in the file is soft-deleted: its number is retired, its values and in-line objects are removed. Pipe classes and project services no longer in the file are removed.

**Recovery.** `gen/dump_models.py` writes the piping model back from the database (typical lines once, with their `numbers`), suggested values left out — the next Load gives them again.

**Where the values are stored.** Table `line_value` (one row per line, case and property) with `status`, `source` and `suggested` (what the balance says, for the comparison). Tables `line`, `line_inline`, `pipe_class`, `pipe_class_dn`, `line_service`; the master case, the name template and the label mode in `meta`.
:::
