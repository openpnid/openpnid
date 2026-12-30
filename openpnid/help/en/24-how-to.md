---
title: How do I…
summary: The everyday procedures, step by step — a new object, a line, a sensor on a line, mounting, caps, motors, identical valves in a typical — with links to the chapters that explain them in full.
group: Start here
---

Short answers to the questions that come up while building a project. Each one gives the clicks; the linked chapter gives the rules behind them.

## How do I add a new object to an equipment?

1. **PFD model** → **Equipment** → the button **N items** of the equipment → **+ New**.
2. Choose the **class** in the tree (it cannot be changed afterwards), give the **name**; fill service and the attributes you know.
3. Below the components, **+ required components of the class** adds the nozzles the catalog asks for (**+ also the usual ones** adds the usual ones too). Give each nozzle a **role** from the list of the field: the role decides where the nozzle is drawn on the symbol.
4. **Save and Load**: the item gets its tag (`30010PU002`), shown on top of the form.

The fields one by one: [PFD model](help:pfd-model#the-tagged-item-form). A second object almost the same as the first: the duplicate icon of its row ([PFD model](help:pfd-model#equipment)).

## How do I add an object to a typical?

**PFD model** → **Typicals** → **N items** of the typical → **+ New**: class, **role** (`feed_pump`; written lowercase with `_` by itself) and name (`Feed pump {n}`, `{n}` is the number of the instance). **Save**, then **Load PFD model**: every instance gets the object with its own tag. See [Typicals](help:typicals#the-master).

An assistant does the same with `item_add`, giving `typical` and `role` instead of the equipment ([Working with an AI](help:ai)).

## How do I connect two objects with a line?

1. Open the form of the first object (for a typical: its object in the typical). In the table of its components, on the free nozzle, press **Connect**.
2. The page lists what that nozzle can be joined to, object by object: click the nozzle of the other object. The line is made, the piping model is loaded and the **form of the line** opens: set class, DN and the values there, **Save**.
3. To go on along the process (tank → pump → valve…), press **go to the nozzles of …** at the top of the form of the line: you are on the object you just reached, press **Connect** on its next nozzle. **back to the items of …** takes you to the list instead.

Details, tees and battery limits: [Connections](help:connections#guided-connection-from-a-nozzle).

## How do I put a valve on a line?

A valve is **in** a line, not at its end. Make the line from nozzle to nozzle first; then, in the form of the line, **+ in-line object…** lists the valves and in-line instruments that are on no line: **add in-line**. Several valves: put them in order in the field `inline`. See [Piping and lines](help:piping).

## How do I put a valve that sits between two lines in-line?

A valve that was connected nozzle by nozzle — a line ends at its inlet, another starts at its outlet — splits one pipe into two lines. Check says it (`30010XV002 sits between lines 0012 and 0013 — they can be one line with it in-line`), the page **Connections** lists it under *Valves between two lines*, and the form of the valve and those of the two lines have the button **Join through the valve**:

1. Press **Join through the valve**. The page shows the two lines side by side with all their data: number, class, DN, service, fluid, process values per case, in-line objects, taps, the fields filled.
2. Choose the line to **keep**: it keeps its number and its data. Nothing is chosen for you — one of the two may be the one full of data.
3. Tick the confirmation and press **Join the two lines**.

The result is one line from the start of the first to the end of the second, with the in-line objects in order (those of the first, the valve, those of the second) and the taps of both; a tap of the other line gets the next free name of the kept line (`L0013:T1 → L0012:T3`, the message lists them). The other line leaves the piping model: its number is retired at the Load and never given again, and its whole record is kept in `joined_lines` of the piping model, to copy back what you need. In a typical the two lines have no number: the page names them by their ends. See [Connections](help:connections#a-valve-between-two-lines).

## How do I put a sensor on a line (a TT on a pipe)?

The sensor goes on a **tap** of the line — a small branch of the pipe, `T1`, `T2`…:

1. The line must exist and be loaded (it has its number).
2. In the form of the line, **+ tap with an object…** (under the field `taps`) lists the instruments, valves and caps that are on nothing: **new tap** on your TT. The tap is made with the TT on it, saved and loaded. A TT that has no process connection yet is listed too: its process connection and its signal are added when it goes on the tap (the size of the process connection is then yours to write: a tap has none).
3. Where along the line: the menu **after…** of the window (at the end by default), then ↑ ↓ in the table **Along the line** of the form ([Piping and lines](help:piping#the-order-along-the-line)).

In a typical it works the same way: the window lists the objects of the typical. From the page **Connections**: the TT in `from`, the line (`L0012`) in `to`, **Connect**. See [Piping and lines](help:piping#taps).

## How do I put valves, drains and sensors in order along a line?

In the form of the line the table **Along the line** shows everything from `from` to `to`: in-line objects and taps in the order of the flow.

1. Add the objects with **+ in-line object…** and **+ tap with an object…**; each asks **after…** (at the end by default), so it can be created in its place.
2. Press **↑** or **↓** on an element to move it by one place: a valve passes the taps (they keep their place), a tap that passes a valve is then after it. **⇄** exchanges an in-line object with the next one. Each click saves and loads the line.
3. **Generate**: the P&ID draws the line in that order, without a zig-zag — two objects that exchanged places exchange their places in the drawing; an object that moved further is placed again on the line between its new neighbours ([The order along a line in the drawing](help:pid#the-order-along-a-line-in-the-drawing)). Several clicks between two Generates are fine: ↑ then ↓ leaves the drawing as it was.

**Manoeuvres** (the box above *Along the line*): move an in-line object before / after an element or exchange it with another one, move it to **another line**, or **reconnect** the `from` or `to` end of the line to another free nozzle. Each shows a preview (the order before → after, what the drawing will do), then **Apply**. A mounted instrument or drain valve goes to another nozzle or tap with **Mount elsewhere…** beside *mounted on* in its form.

There is no dragging. The fields `inline` and `taps` (`after REF`) still say the same and can be written by hand ([Piping and lines](help:piping#the-order-along-the-line)).

## How do I replace a manual valve with an automatic one (another class)?

In the form of the item, **Replace with another class…** → choose the class (`XV`) → the preview says what happens: a new object of that class in the same equipment, with the name and description of the old one; its place in the line (or its tap, or its mount) and the lines on its nozzles of the same role pass to it; a nozzle without a match stays open (listed); the old one goes to the **trash** with its setpoints, alarms, thresholds, and the loops and interlocks that used it are listed **to redo**. **Apply**, then **Generate**: the new symbol is drawn where the old one was. A class changed is a new object, so it gets a **new tag**; Restore (PFD model › *Deleted objects*) puts the old one back. An AI asks it with `replace_item`, which waits for your approval. **An object of a typical** is replaced in the typical: `replace_item` with `EVAP_STAGE.steam_valve` (or the tag of one of its instances) gives the object of the typical the new class in the same place — the lines of the typical pass to the nozzles of the same role, and it is refused when one of them has no match — and at the Load every instance gets a new object with a new tag, the old tags retired.

## How do I fix a valve that ended up on a tap instead of in the line?

A tap is a branch: a valve on it is a drain or a vent, the line does not pass through it. When Check says `… is on the tap T2 of line 0012: a tap is a branch …`, or the P&ID shows the valve hanging from a dot of the line:

1. Open the line (the link in the message, or *Piping*).
2. In the table **Along the line**, on the row of the tap, press **put in line**: the tap goes and the valve is in the line at the same place.
3. **Generate**.

To take something off a line instead, use **Disconnect** on its row (the object stays, free) or **Delete tap** on a tap you do not need.

## What is the difference between mounted on a nozzle and on a line?

Both mean the object is **bolted on**, with no line of its own:

| | Mounted on a nozzle | On a tap of a line |
|---|---|---|
| Where | A nozzle of an equipment item: the thermowell of a tank, its drain, its level nozzle | A small branch of a pipe |
| How | **Mount** on the nozzle in the form of the item, or the field `mounted_on` = `HOST:nozzle` (in a typical: `role:nozzle`) | **+ tap with an object…** in the form of the line, or the field `taps` of the line |
| Size and connection | Both sides have their own; Check compares them | The tap has none: it takes those of the object |
| Typical examples | TT in a thermowell, level switch, drain valve on a tank, PSV, cap | TT, PT on a pipe, drain or vent valve of a line, sample valve |

An object is either mounted, or in-line, or the end of a line — never two of them. See [PFD model](help:pfd-model#mounted-objects).

## How do I mount an instrument on a nozzle of a tank?

Two ways, the same result:

- In the form of the **instrument**, at *mounted on*, press **Mount…**: the free nozzles of the role of its class (a TT: the thermowells) and the open taps of the lines of its unit come first, the others with *show all*; *mount here*.
- In the form of the **tank**, on the nozzle (`temperature_probe`, `level_switch_high`…), press **Mount** (on a tap nozzle) or **Connect** (on a main nozzle) and choose the instrument: those that go on a nozzle of this role first.

`mounted_on` is written and the PFD model loaded. An instrument without its process connection is listed too: the connection is added with the size of the nozzle and the thread or flange that mates with it, and the message says what was added. In a typical the same, by role (`separator:N5`): every instance follows. To take it off: **Disconnect** at *mounted on* (a page says what stays free).

## How do I close a free nozzle with a cap?

A nozzle with no line and nothing on it is an **orphan**. When it is closed by design, give it a cap:

1. In the form of the item (also an object of a typical), on the free nozzle, press **Cap**.
2. The page proposes the type from the connection of the nozzle — **blind flange** on a flange, **plug** in a thread, **cap** otherwise — change it if needed and press **Add the cap**.
3. A `CAP` item is added next to the object, mounted on the nozzle, with its size and the mating connection; the PFD model is loaded.

The cap is an **accessory**: it has a tag, it is never in the equipment list or in the RFQs, it is in the sheet **Accessories** of the equipment list. In the P&ID it is not drawn: the nozzle is shown **filled black** (closed). To draw the caps as a symbol (without a tag), tab **Settings** → *caps in the P&ID*. A valve on a drain with its outlet closed: mount the valve on the drain, then Cap on the outlet of the valve.

## How do I give a pump its motor and its drive?

Add a `MO` to the same equipment with `drives` = the pump, and a `VSD` with `drives` = the motor (in a typical: the roles). **Save and Load**. The motor list and the drive train follow, and the P&ID joins them: a thin line from the shaft of the motor to the pump, a dash-dot line from the VSD to the motor; the first time, the motor is put next to the shaft. See [PFD model](help:pfd-model#the-drive-train) and [P&ID](help:pid#drive-trains).

## How do I have two identical valves in a typical?

In the list of the objects of the typical, on the first valve press **Same as copy** (two blue figures). The copy has its own role (`feed_valve_2`), name and connections and its own setpoints, and takes everything else from the first one: they are the same physical object, bought twice. In every instance the copy follows the first valve of the same instance. See [Typicals](help:typicals#same-as-in-a-typical).

## Why is a nozzle drawn on the side of the symbol and not where it should be?

The place of a nozzle on a symbol comes from its **role**. A role the symbol does not know (`outlet_vap`, `LSH`) has no place: the nozzle goes on the left side (inlet) or next to the main outlet of the symbol (outlet). Give it a role from the list of the field — type a part of it (`level`, `lt`) and choose: `vent`, `outlet`, `level_switch_high`, `level_probe`, `jacket_in`… — and Generate again: a nozzle you never dragged goes to the place of its role. The form refuses a role the class does not have, and Check reports the ones written before as errors; the program never spreads such nozzles on the symbol by itself: the role must be chosen. The box **Preview** on the right of the form shows where the nozzle goes as soon as you type the role, before saving ([PFD model](help:pfd-model#the-preview-of-the-item)). Some roles exist only on a variant of the symbol (`light_out`, `heavy_out`: the *separator*): choose it in the box **Symbol**. A nozzle you dragged in draw.io stays where you put it. See [P&ID](help:pid#nozzles).

## How do I update the P&ID after a change?

**Load** the model you changed (the button on its tile, or **Save and Load** in the form), then **Generate** on the tile *P&ID*. What you placed by hand in draw.io is kept; new objects are placed automatically. See [P&ID](help:pid#what-is-regenerated-and-what-is-kept).
