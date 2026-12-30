---
title: Connections
summary: What every nozzle, signal and power component is connected to, what is still orphan, and the tool that joins two ends — a line of the piping model (valves in line, tees made for you, utility headers as terminals) or a signal / power connection of the control model (PLC channel, MCC feeder).
group: Building the project
---

The **Connections** page answers one question per component: *what is it connected to?* It lists the nozzles and terminals that have no line yet and the signal / power components that have no connection yet (the **orphans**), lets you **connect** two of them, and shows every line and every signal / power connection. It writes the models (`piping_model.json` for lines, `ctrl_model.json` for signals and power), never the database: after connecting, **Load** the model to get the numbers and the lists.

::: quick
**Connect two ends**

1. Give the objects their nozzles (**+ required components of the class** in the item form) and load the PFD model: the orphans table fills up.
2. Make the utility headers: a BFD **battery limit** of kind `utility` with its `utility` and `service` (`BL-STEAM`: STEAM, LS). Load the BFD.
3. The quickest way for a pipe is from the object: **Connect** on a nozzle in the form of the item, then click the other end ([below](#guided-connection-from-a-nozzle)). On this page: **Connections** › *Connect*: type or pick `from` (an outlet, or a terminal that comes in) and `to` (an inlet, a terminal that goes out, or an in-line object), press **Connect**. The line is written with the service proposed; its form opens for class, DN, stream and values.
4. Valves do not end a line: `tank:outlet → 30010HV001` opens a line, `30010HV001 → pump:suction` closes it (the valve is in `inline`). Two valves in series: connect the first to the second.
5. A second branch from the same outlet: connect it again. A **tee** is created in the PFD model (TEE, with its tag after a PFD Load the page runs for you), the existing line is cut at the tee and the new branch starts from it.
6. **Load** the piping model; then **Check** and the P&ID.
:::

## Ends

An end is written the way lines write it: `TAG:nozzle` (the nozzle by name `N1` or by role `suction`), `BL-code` (a battery limit), or a bare **tag** for an in-line object — a valve, a check valve, a regulator, a flow instrument (`FE`, `FQ`, `FT`, `FI`: it changes neither the flow nor the product, so the line passes through it; the signal of a transmitter is connected on its own, `30010FT001:SG1`), a flexible connection, a sight glass (the classes of `inline_classes` in the equipment catalog: `HV`, `XV`, `TV`, `PV`, `LV`, `FV`, `CV`, `PCV`, `RO`, `STR`, `SR`, `SMP`, `FE`, `FQ`, `FT`, `FI`, `FX`, `SG`). The lists under the two fields offer the orphans: outlets and incoming terminals on the `from` side, inlets and outgoing terminals on the `to` side, the in-line objects on both. A line always goes from an outlet (or an incoming terminal) to an inlet (or an outgoing terminal): the page refuses the other way round and says so (`… is an inlet: a line starts from an outlet or a terminal — swap the two ends`). A `bidir` nozzle (a process connection of an instrument) fits either side.

## Open lines

When the `to` end is an in-line object, the line is **open**: the record in the piping model has `from`, `inline` and the service, no `to`. The page lists the open lines under *Open lines (to complete)*; the piping Load leaves them out with a warning that names them (`open line from 30010TK001:N2 through 30010HV001: connect its downstream end — it is loaded when it has one`) and loads everything else: an open line is a step, not an error, so the Load is not shown as failed. Connecting from that object (`30010HV001 → 30010PU001:suction`) closes it; connecting it to another in-line object appends it. The `from` of an open line must be the last object of an open line, otherwise: `no open line ends at 30010HV001: connect its upstream end first`.

## Lines with an open end

Not the same thing as the open lines above. When an object is **deleted** ([PFD model](help:pfd-model#deleting-renaming-and-retiring)) the lines that ended at its nozzles are kept — number, class, DN, in-line objects, values — and the end that pointed at it becomes `open` (the word `open` in `from` or `to` of the line). Such a line is loaded like any other: it is in the line list with `open` as its end, it is not drawn on the P&ID until it has two ends again, and Check says `warn: line 0007: the 'to' end is open`.

The page lists them under **Lines with an open end**. To attach one: open the form of the object it must reach, press **Connect** on the nozzle ([guided connection](#guided-connection-from-a-nozzle)); above the usual list a box shows the lines whose open end fits that nozzle (an inlet takes a line whose `to` is open, an outlet one whose `from` is open) with the button **attach this line here**. The line keeps its number; the piping model is loaded and the form of the line opens. A line of a typical is attached once, on the typical, for every instance. You may also type the end in the form of the line.

If an object was deleted with an old version of the program, its lines still name it and the piping Load skips them (`role 'evaporator' not in typical …`, `… is deleted`). The page says so on top: **Open these ends** turns those ends into `open` and loads the piping model.

## Tees

An inlet takes one line (`… is already on line 0004`). An outlet, or an incoming terminal, may feed several: the second connection makes a **tee**. The page adds a `TEE` object (`Tee at 30010TK001:outlet`, nozzles `N1` `port_1` in, `N2` `port_2` out, `N3` `port_3` the branch: a tee is a three-way component, like a three-way valve) to the equipment of the outlet — for a terminal, to the equipment of the object its line goes to — saves the PFD model, runs the PFD **Load** to get the tee's tag, then rewrites the piping model: the existing line now starts at `TEE:N2`, a short stub joins the outlet to `TEE:N1` with the same service and class, and the new branch starts at `TEE:N3`. The stub and the branch get their numbers at the piping Load. An outlet of an instance of a typical cannot get a tee this way: add the tee in the typical. The **taps** of the line that is cut stay on the piece that keeps the number ([Piping and lines](help:piping#taps)).

**One more branch into a line, anywhere along it.** An inlet already in use, or a header that needs one more branch in the middle, is joined through the **line** itself: the operation `connect` with the number of the line as one end (`from` `BL-RET`, `to` `L0119`, with `before` or `after` an in-line object or a tap of the line; also `from` `L0119` `to` an inlet or a battery limit out, for a branch that leaves it). A tee is placed there, the line is cut at that point — its in-line objects and taps stay on their side of the tee — the new piece gets the service, class, DN, insulation and design data of the line, and the branch joins the other end to the third port of the tee: one operation, one proposal for an AI. Without `before` / `after` a branch that comes in joins at the end of the line (right before its inlet) and one that goes out at its start. The number stays on the piece before the tee (after it, when the tee is at the start). Say where the tee goes with respect to the instruments of the line: a meter or a pressure transmitter that must see the whole flow stays downstream of it.

**A tee has the data of its line.** A tee, a reducer and a cap are *functional* objects: they have no pipe class, DN, insulation or design conditions of their own. Their form shows **From the line**, read-only: for a tee the line that enters it (`port_1`), with the DN of the branch from the line on its third nozzle; for a reducer the line upstream, with the DN downstream; for a cap the line of the tap it closes, or the size and connection of the nozzle it closes. Change the line and the fitting follows. The branch line a tee creates starts with the pipe class, insulation, tracing and design conditions of the line it leaves (the DN from the nozzles, as always): correct them in its form if the branch differs.

## The service proposed

The new line gets its `service` from, in this order: what you choose in the form; the terminal's `service`; the nozzle role's hint from the component catalog (`vent` → `VE`, `drain` → `DR`, `nitrogen` → `N2`, `actuator_air` → `IA`, `motive` → `LS`, `vapour` → `PV`, product nozzles → `PROD`…); the other end's hint. Process nozzles (`inlet`, `outlet`, `suction`, `discharge`, `feed`) and the heating medium of an evaporator or a dryer (`heating_in`, `heating_out`: steam, hot water or oil) have no hint: choose the service in the form, or leave the line without one and set it later. The column *service proposed* of the orphans table shows the hint of every end.

## Utility headers

A utility enters the plant through a **battery limit of kind utility** ([BFD model](help:bfd-model#battery-limits)): `BL-STEAM` carries `STEAM` with service `LS`, `BL-COND` takes the condensate out (`STEAM`, `SC`), `BL-CWS` and `BL-CWR` the cooling water. It is the header: connect it to the first consumer, then the others branch off through tees. A utility **made inside the plant** — vacuum from a compressor (`CP`) or an ejector (`EJ`), steam from a boiler (`BLR`), chilled water from a heat pump (`HP`), cooling water from a tower (`CT`) — needs no header: a utility line on a nozzle of that object leads back to its source (the classes are `utility_producer_classes` in `equipment_catalog.json`). A utility **in series** through several consumers (supply → exchanger A → exchanger B → return) is one circuit: the check follows it through the utility side of each consumer (shell or tube, jacket, coil, heating or steam nozzles) when its utility lines are of the same family (chilled water, steam…), so the line between two consumers is not reported. Check reports a utility terminal without its utility, a utility terminal with no line (the header is not connected to anything yet), and a network of utility lines (services of the groups steam, condensate, cooling water, chilled water, hot water, air, nitrogen, vacuum, water) with no utility terminal in it: `utility line(s) 0012, 0013 (LS, network 0003) do not lead back to a utility terminal`.

## Orphans and connected

*Orphans* lists every **main** `in` / `out` nozzle of an active object with neither a line nor a mounted object (the required nozzles of the catalog among them; the taps — thermowells, pressure taps, level probes, safety valve nozzles — and the connections of the instruments are never orphans: they carry or are mounted objects, see [PFD model](help:pfd-model#mounted-objects)), every in-line object on no line (a valve mounted on a nozzle or on a tap is not one), every process / utility terminal without a line and every **signal** and **electrical** component without a connection, with cell, unit, equipment, tag, item, class, nozzle, kind, role or utility, direction and the service or signal type proposed.

**Filters**: above the table, one list each for **cell**, **unit**, **equipment**, **class** (all the `TK`, all the `PU`…), **kind** (nozzle, in-line object, to mount, signal, power, terminal) and **service**; choosing a value reloads the page, and each list offers only the values the other filters leave. **clear filters** shows everything again. At the start of a project, when more than 40 ends are open and no filter is chosen, the table is a **summary**: one row per equipment with its classes and the number of open nozzles, in-line objects, signals, power connections and terminals; click an equipment to list its ends. In the detail table the buttons **from** and **to** of a row put that end in the `from` or `to` field of *Connect* (the filters stay). *Connected* lists every active line as `from → through → to` with service, network and unit; under it the **shafts**: machine ← motor ← VSD from the drive train (`drives`), which is not a line, and **Signals and power**: every connection of the control model with its type and cable, with links to the I/O list (`v_io`), the power list (`v_power`) and `v_connection`, the view that gives every component its other end (nozzle → line, shaft → drive train, signal / power → connection).

## By role: without choosing the nozzles

The box **By role** at the top of the page joins two items or mounts an instrument without naming the nozzles — the way to work when the nozzles are not detailed yet (*Settings* › *Project* › *nozzles*: **implicit**, the box is then open by itself).

- **Join** `30010HT001` → `30040PU001`: the free outlet of the first and the free inlet of the second are found by themselves (an in-line object, a valve, is its own end). One candidate on each side: the line is made, as with **Connect**. More than one (a tank with two free inlets): a page lists the possible pairs, those of the role first (*outlet*, *discharge*, *inlet*, *suction*…) — you choose; nothing is ever chosen at random. None: the message says which side has no free nozzle.
- **Mount** `30010TT001` on `30010TK001`: the free nozzle of the host with the role the instrument needs — temperature (`TT`, `TE`, `TI`, `TS`): *temperature_probe*; level (`LT`, `LI`): *level_probe*; level switch (`LS`): *level_switch_high* or *level_switch_low* by its `switch_function` (high, high-high → high; low, low-low → low; none → high); pressure (`PT`, `PI`, `PS`): *pressure_tap*; a safety valve or a rupture disc (`PSV`, `PSE`): *relief* on a pump or a compressor, *psv* on a tank (a tank may carry more than one), else a *pressure_tap*. One: mounted. More than one: you choose. **None: a nozzle with that role is added to the host** (`30010TK001: nozzle N14 added (temperature_probe) for 30010TT001 — its data to detail`) and the instrument is mounted on it. A flow transmitter is not mounted by role: it goes in line.

The nozzles found or added are real nozzles of the PFD model: detailing them later (size, connection, position) changes nothing else. With implicit nozzles the warnings of the Check on their details (*size of the object and of the nozzle*, *connection that does not mate*) are not shown in the tab Status. The operations `connect_by_role` and `mount_by_role` do the same for an AI; with more than one candidate they answer `choose` with the list.

## Guided connection, from a nozzle

The quickest way to make a line starts from a nozzle: the button **Connect** on every nozzle of the list of orphans of this page, or — the usual way — from the object. Open the **form of the item** (PFD model › equipment › its items): the table of its components has the column **joined to**, which says for every nozzle what it is joined to and, on the free ones, offers the buttons.

| In the column | Meaning |
|---|---|
| `line 0012 → 30020PU001:N1` | The nozzle is an end of that line: the number opens the form of the line, the tag is the other end. On an outlet, **+ branch** makes another line from it (a tee is placed, see [Tees](#tees)). **Disconnect** frees the nozzle: the line stays with its number and data and that end becomes *open* (a page shows it first) — connect it somewhere else (*Reconnect an end of the line*, or Connect from the open end), then the freed object can go in the line (Manoeuvres). The operation is `line_disconnect` |
| **Connect** · **Mount** · **Cap** | A free main nozzle: **Connect** opens the three ways (below), **Mount** only the objects to bolt on it (no line), **Cap** closes it with a cap — an accessory made and mounted in one click ([How do I…](help:how-to#how-do-i-close-a-free-nozzle-with-a-cap)) |
| **Mount** alone | A tap (thermowell, pressure tap, level probe, safety valve nozzle…): it carries an object, never a line — the objects to mount on it, the usual ones for its role first |
| `carries 30010HV003` | An object is mounted on the nozzle |
| `mounted on 30010TK001:N21` | The side by which this object sits on its host; its other nozzles are free for a line |
| `in-line on line 0012` | A valve crossed by a line: its two nozzles are the line's |
| `Load the PFD model first` | The item has no tag yet |

**Connect** on a free nozzle opens a page with the start on the left (object, nozzle, direction, size) and on the right **the three ways**, each in a table with its filter:

1. **Mount an object on it** — the instruments, caps and valves that are on nothing: first those that go on a nozzle of this role (a `TT` on a `temperature_probe`, a level switch on its switch nozzle; a valve or a cap of the same unit), the others with **show all** — the same choice as **Mount…** in the form of the object ([PFD model](help:pfd-model#mounted-objects)). *mount here* writes the mount and loads.
2. **Lines with an open end** — only those (lines left open by a deleted object): *attach this line here*.
3. **A new line from this nozzle** — to a free nozzle of another object or to a battery limit (each with its suitable nozzles as buttons: choose the object, click its nozzle). **No new tee** from this page: to branch from a line that is already there, the link *the Connect with tees…* opens the page described below, with the outlets that already feed a line.

On a tap only the first table is there. The page of before — reached by **+ branch**, by the link, or by **Connect** on the orphans of this page — has the candidates of a line only, tees included:

- From an **outlet** you see inlets and outgoing battery limits; from an **inlet**, outlets and incoming battery limits; a nozzle that goes both ways sees both.
- Only what is **free** is listed: an inlet already on a line is not there. An outlet that already feeds a line is, with a grey button: clicking it places a **tee**.
- The objects of the **same unit** come first; the filter box narrows the list. The filters of this table are not remembered: each start begins with every candidate shown (widths and sort are kept).
- Taps, the nozzles of the object itself and the valves are not ends: a valve is added to the line afterwards (or mounted).

One click makes the line, **loads the piping model** — the line has its number at once — and opens the **form of the line** with the DN of the nozzle and the service of the nozzle's role proposed: set class, DN and values there.

**Back to the items, or on to the next line.** Started from the form of an item (of an equipment or of a typical), the page remembers the **list of the items** it came from. The form of the line then has on top two buttons:

- **← back to the items of …** (or **← back to the objects of typical …**): the list, to choose another item and connect it;
- **go to the nozzles of … →**: the form of the object you clicked at the other end of the line, to press **Connect** on its next nozzle and go on along the process (tank → pump → valve → …). There is no such button when the other end is a port, a battery limit or a terminal.

**Save** keeps the form of the line open with both buttons, and so do *+ in-line object…* and *+ tap with an object…*. Mount goes back to the list by itself.

**What is on the line, without remembering the tags.** In the form of the line two buttons open a small window with the objects that are still free, the unit of the line first, with a filter:

- **+ in-line object…**, under the field `inline`: the valves and in-line instruments that are on no line, not mounted and not the end of a line. *add in-line* puts the object at the end of `inline` (put them in order in the field afterwards).
- **+ tap with an object…**, under the field `taps`: the instruments and caps that are on nothing, then the valves of a branch (drain, vent, sampling: `HV`, `XV`, `SMP`) on no line — a tap is a branch, the line does not pass through it; a check valve, a sight glass, a flow element go in the line with *+ in-line object…*. *new tap* makes a tap of the line with the object on it (its name `T1`, `T2`… comes with the Load); when the line has open taps, *on T3* puts the object there. *+ empty tap* makes a tap with nothing on it, to be closed by a cap later.

A valve that is already the **end of a line**, nozzle by nozzle (a line ends at its inlet, another starts at its outlet), is on its place: neither window offers it, nor does Mount. To have it in-line instead, see [How do I…](help:how-to#how-do-i-put-a-valve-that-sits-between-two-lines-in-line).

An **instrument without its process connection** (a TT, PT, LT or level switch created without components, or imported) is offered all the same, with the kind *to mount — its process connection is added*: when it goes on a tap or on a nozzle, the components its class requires and it does not have are added to it in the PFD model — the process connection and the signal — and the message says so (`… — added: process connection, sensor signal`). On a nozzle the new process connection takes the size and the rating of the nozzle and the connection that mates with it (a male thread in a female one); on a tap it has no size (a tap takes that of the object): set it in the form of the instrument.

Each click saves the piping model, loads it and comes back to the form; what was typed in the form and not saved is lost, so save first. The number next to each button says how many objects are free. A line that was never loaded has no such buttons. On a **line of a typical** the two windows list the items of the typical, by role (`EVAP_STAGE.feed_check_valve`): the valves that no line of the typical crosses, and for a tap the items with a connection of their own (instruments, caps) first; the Load then makes the tap or the in-line object on every instance.

**Mount** opens the same page with the objects that can go on the nozzle: instruments and caps that are on nothing (also those without their process connection yet: it is added), and valves that are on no line and end no line. *mount here* writes `mounted_on` of that object and loads the PFD model. This is how a **bottom valve bolted on the tank** is entered: Mount the valve on the tank outlet, then open the valve — its inlet says `mounted on 30010TK001:N11`, its outlet has **Connect** — and pipe its outlet to the pump. The tank nozzle has no line of its own.

**In a typical** the same column is in the form of an item of the typical (PFD model › typicals › its items). Connect lists the objects of the typical that are on nothing (to mount on the nozzle: its `mounted_on`, by role), the lines of the typical with an open end and the nozzles of the other items of the typical and its ports, and makes a **line of the typical**: one line per instance at the Load ([Piping and lines](help:piping#typicals)). There is no tee here (add a `TEE` item to the typical).

The page refuses what the Load would refuse and says why on top, without writing anything.

## A valve between two lines

When a valve (or another in-line object: a check valve, a flow meter) is the end of a line by one nozzle and the start of another line by its other nozzle, the pipe goes through it and the two lines can be one, with the valve **in-line**. The program does not decide which of the two survives — one may carry all the data — so it only says it:

- **Check**: `warn: 30010XV002 sits between lines 0012 and 0013 — they can be one line with it in-line: Join through the valve, in the form of 30010XV002` (in a typical, once for the role: `typical EVAP_STAGE: EVAP_STAGE.feed_cv sits between two lines of the typical — …`); not for a valve where the pipe class or the service of the two lines differ (a spec break: two lines indeed);
- the page **Connections**, section *Valves between two lines*, and the forms of the valve and of the two lines: the button **Join through the valve**.

The button opens a page with the two lines **side by side** — number (or, in a typical, the ends), class, DN, service, fluid, every field, the process values per case, in-line objects and taps; the rows that differ are coloured. Choose the line to **keep** and tick the confirmation: without both nothing is written (`Choose the line to keep: nothing was changed.`). Then the kept line runs from the start of the first to the end of the second through the valve, takes the in-line objects and the taps of both (a tap of the other line is renamed with the next free name of the kept one; one that was right after the start of the second line is now right after the valve), and the piping model is saved and loaded: the other line's number is retired, its record is kept in `joined_lines`. A text that named the other line or one of its taps in the model files (`L0013`, `L0013:T1`) is moved to the kept line, and the message says how many. A hand-drawn route of the line that goes is not carried over: draw it again in draw.io if you had moved it.

**Join all.** Under the list on the page **Connections**, tick the confirmation and press **Join all through their valves**: every valve of the list goes in-line at once, each pair becomes one line with the number and the data of the **first** line (the one that reaches the valve), the second line is deleted and its number retired, and the models are saved and loaded once (`3 valve(s) put in-line, their two lines joined:` and the message of every pair). A valve where the **pipe class** or the **service** changes is a spec break: it stays between its two lines (column *kept apart* of the list: `service LS → SC`; the message says `kept between two lines: …`). Without the confirmation nothing is written. To keep the second line of a pair instead, use **Join through the valve** on that row first.

## Between two P&ID pages

Nothing special is needed to join two units: a **line** whose ends are on different pages is one line of the piping model, and the P&ID draws an **off-page connector** on each page — the number of the line and the drawing number of the sheet the other end is on. Equipment drawn on the same sheet ([Sheets](help:pid#sheets)) need no connector.

- **From or to a train of a typical.** What crosses the border of a typical passes through one of its **ports** (`VAP`, `FEED`…: PFD model › typical). Inside the typical the line goes from the object to `port:VAP`, once for every instance. Outside, each instance has its own port, written `<equipment id>:VAP` (`2:VAP` is the port VAP of equipment #2): the guided page of a nozzle now lists the ports of the instances as *port of EVAP_STAGE*, after the objects — an **out** port can feed an inlet, an **in** port can be fed by an outlet. Example: the vapour of the two evaporators to the vacuum system = four lines `2:VAP → …`, `3:VAP → …` towards the condenser (through tees or a header when it has one inlet); the sheet of each train shows the connector to the sheet of the vacuum system, and that sheet the four connectors back.
- **Signals.** A control loop whose transmitter, controller or final element are on different pages (the pressure transmitter on an evaporator that commands the vacuum pump) is written as usual: the `pv` and the `outputs` of the loop are tags, wherever the objects are. On the P&ID each page shows a **dashed blue connector** with the tag of the object on the other page and its unit, joined to the local object by the signal line; drag it where you want, the place is kept. The page of a typical shows none: what one instance is wired to is on its own sheet.

## Mounting

An object that is **mounted** and not piped — an instrument, a cap — is listed among the orphans with the kind *to mount* until it is on something ([PFD model](help:pfd-model#mounted-objects)). *Connect* mounts it: its tag in `from`, and in `to`

- a **nozzle** of another object, `30010TK001:N7` or `30010TK001:temperature_probe` — the field `mounted_on` of the item is written in the PFD model;
- a **line**, `L0012` — a new tap is added to the line with the object on it (its name `T1`, `T2`… comes with the Load); or `L0012:T3`, an open tap of that line.

The list under `to` offers the free taps of the objects, the open taps and the lines. No line is made and nothing else is asked: the model is saved and **loaded at once**, and for a tap the form of the line opens (role, place along the line). The order of the two ends does not matter: from the nozzle to the instrument is the same mount. The page refuses what the Load would refuse — `… already carries 30010TT001: one object per nozzle`, `… is already on the tap T1 of line 0004: take it away from there first`, `… is an end of line 0002` — and writes nothing.

What decides between a mount and a line: the target is a tap (of a line, or a nozzle of rank tap) → a mount, whatever the object; the target is a main nozzle and the object has a connection of rank mount, or its class asks for one and it has no nozzle yet, and it is not an in-line class (an instrument, a cap) → a mount; everything else is a line. **The process connection of an instrument or a cap is never the end of a line**: towards a battery limit, a port, another instrument or the bare tag of a host the connection is refused, with what to write. The components the class requires and the object does not have are added at the mount, as on the guided page. A **valve on a main nozzle** (the drain valve of a tank) is therefore a line for this page: to mount it, type `mounted_on` in its form. The operation `mount` refuses it with the call to make: `… is a main nozzle of 30010TK001, and 30010HV002 (HV) has no connection made to be bolted on it, so a line goes between them — run connect with from=30010TK001:N5 to=30010HV002`. A new tap goes at the **end** of the line unless `after` says where, and the message says between which two elements it is. An object of a typical is mounted in the typical, for every instance: typed by role (`EVAP_STAGE.level` → `EVAP_STAGE.evaporator:N4`, or a tap of a line of the typical, `EVAP_STAGE:L1`) it is mounted there, like **Mount…** in its form; typed with the tag of one instance it is refused, with the form to type; an object of the plant goes on the nozzle of *one* instance (`30020TK001:N4`), not on the nozzle of the typical (`EVAP_STAGE.vessel:N4`). For the operations `connect`, `mount` and `mount_by_role` an object that is mounted elsewhere is not moved without a word: they refuse and name `mount_move`.

## Drawn in the P&ID

Lines can also be drawn by hand in the P&ID, from nozzle to nozzle: the section **Drawn in the P&ID** lists them as proposals with their status (`new`, `exists`, `differs`, `conflict`, `incomplete`, `branch`), the DN from the nozzle sizes and the service from the roles; **Accept** (or **Accept all new**) writes them to the piping model. Then Load the piping model and run the P&ID: the hand edge becomes the generated line and keeps its route. Details in [P&ID](help:pid).

When you connect two nozzles here, the line gets its **DN** from the `size` of the nozzles (the larger of the two; `DN50` or `50`; sizes in inches are not converted).

**Who is who, and deleting.** The note of each row starts with the ends in words — `from: Feed tank, N2 Outlet — to: Feed pump, N1 Suction` — because a tag and `N1` do not say what they are. The **×** of a row deletes those hand-drawn edges from the drawing file (close it in draw.io first, the button asks) and exports the page again.

## Signals and power

Instruments and motors have **signal** and **electrical** components (`sensor_signal`, `control_signal`, `thermistor`, `power`… — [classes](help:ref-classes) and the component catalog give the required ones). Their other end is a **system**: the PLC or the MCC, which are BFD **battery limits** of kind `control` (a PLC, a DCS, a local panel) or `electrical` (an MCC, a board) — see [the BFD model](help:bfd-model). The channel is free text after the colon: `PLC-01:AI03`, `MCC-01:F12`.

- *Connect* `from` `30010TT001:SG1` (or `30010TT001:sensor_signal`, by role) `to` `PLC-01:AI03`, type `4-20mA` (proposed from the component's `output_signal` / `signal` attribute): the row `{"from": "30010TT001:SG1", "to": "PLC-01:AI03", "type": "4-20mA"}` is written to the section **connections** of the control model and its form opens for the cable number and a note.
- *Connect* `MCC-01:F12` `to` `30010MO002:EL1` (or the motor first — the order is free), type `400V 3ph`: a power connection.
- Signal to signal between two items (`30030VSD001:SG1` ← `PLC-01:AO01`, or a transmitter feeding a local controller) and power from item to item (a VSD feeding its motor) are allowed; two terminals are not (one end must be a component of an item); a signal component on an electrical terminal is (the motor thermistor to the PTC relay of the MCC); power on a control terminal is not; two outputs or two inputs are not; an input takes one signal.
- **Load** the control model: the `connection` table fills, the orphans disappear, `v_io` / `v_power` and the [I/O list](help:lists) read them. A bad row is skipped with the usual `SKIPPED`, the others load.
- `TYPICAL.role:component` ends are expanded per instance only when both ends are in the same typical (a PLC channel is per instance: write those rows with the tag).

A **feedback signal** (role `feedback_signal`: running, open / closed, fault, speed) is in the I/O list but is not drawn and is never an orphan: it needs no connection row. Check warns for a `control` / `electrical` terminal with no connection and for the **required** signal / power components (level R in the component catalog: the `power` of a motor, the `sensor_signal` of a transmitter) that are not connected.

::: example
**The feed line, with its valve, and the steam to two evaporators**

1. `from` `30010TK001:outlet`, `to` `30010HV001` → *open line from 30010TK001:N2 through 30010HV001*.
2. `from` `30010HV001`, `to` `30010PU001:suction` → *line 30010TK001:N2 → 30010PU001:N1 closed through 30010HV001*. Open it, give `PROD`, `A1`, DN 50, stream `12`.
3. `from` `BL-STEAM`, `to` `30020EV001:heating_in` → *line BL-STEAM → 30020EV001:N4 created (LS)* (the service from the battery limit of the steam).
4. `from` `BL-STEAM`, `to` `30020EV002:heating_in` → *tee 30020TEE001 inserted on line BL-STEAM → 30020EV001:N4; line 30020TEE001:N3 → 30020EV002:N4 created (LS)*.
5. **Load** piping: the four lines get their numbers; **Check** no longer reports the steam header as unconnected.
:::
