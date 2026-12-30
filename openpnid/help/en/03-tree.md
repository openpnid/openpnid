---
title: Tree
summary: Every cell, unit, equipment and tagged item in one tree, with a side card for each tag and a CSV download.
group: Building the project
---

The Tree is the quickest way to see what the project contains and to look at one item without opening a form. It shows the physical hierarchy of the last loaded database, and clicking a tag or an equipment opens a card next to the tree. The Tree only reads; to change something you go to the [PFD model](help:pfd-model) or the [Control](help:control) pages, and the Tree shows the change after the next Load.

::: quick
**Using the Tree**

1. Open **Tree** in the header. The tree is open on all levels: *Cell › Unit › Equipment › tagged items*.
2. Click a **tag** (`30010TK001`) or an **equipment** (`#1 Feed tank`): its card opens on the right. The tabs are *Card*, *Control*, *Interlocks*, *Drawing*.
3. The address of the open card is `/tree#tag=30010TK001` (or `/tree#eq=1`): copy it to send someone straight to that item.
4. **Download CSV** gives the whole tree as a table for a spreadsheet.
5. **Edit in the PFD model** at the bottom of a card takes you to the forms.
:::

## What the tree shows

The tree is built from the view `v_tree`, so it shows what was last **loaded**, not what is only saved in the model file. If an item is missing, load the PFD.

| Level | Line | Notes |
|---|---|---|
| Cell | **Cell 30** Drying | one per cell |
| Unit | **Unit 30010** Feed | cell code and unit code together. A unit with no equipment is shown as an empty line |
| Equipment | **#1** Feed tank, then the number of items | `#1` is the equipment id. The equipment is a link: it opens the equipment card |
| Tagged item | `30010TK001` Feed tank `[TK]` passive | the tag (a link), the item name, the class in brackets, the behaviour |
| Component | N1 (nozzle) | nozzles and other components, in a small list under the item, when the item has any |

After the behaviour a grey note summarises the control data of the item: how many setpoints, alarms and thresholds it has, and the word *loop* for the controller of a control loop. Items are sorted by tag inside their equipment.

Retired items (deleted from the model and loaded) do not appear. Instances of a [typical](help:typicals) appear like any other equipment: `#2 Train 1`, `#3 Train 2`, each with its own tags.

## Colours

The tag links are coloured by the kind of item, so you can find the instrumentation at a glance.

| Colour | What it is |
|---|---|
| Blue | Any item that is not one of the next two: tanks, pumps, valves, transmitters, motors... |
| Green | A **switch**: an item whose behaviour is `switch` (`LS`, `PS`, `TS`, `FS`, `PDS`, `ZS`) |
| Orange | A **loop** or a calculated variable (`LOOP`, `CALC`) |
| Yellow background | The item whose card is open |

## The side card

Clicking a tag opens a card titled *tag · name*, with four tabs and two buttons.

| Tab | Content |
|---|---|
| **Card** | Class, name, service, client tag, equipment, unit, behaviour, maker / model, typical and role (for the objects of a typical), what it *drives* and what it is *driven by*, status. Then the table of **Attributes** (attribute, value, unit, source, status) and the table of **Components** (name, kind, role) |
| **Control** | **Setpoints** (state, value, unit, mode), **Alarms** (state, type, value, unit, used), **Thresholds** (state, code, condition, value, action) and **Loops** (controller, PV, output) in which the item takes part |
| **Interlocks** | **Interlocks of this object** (code, kind, logic, safe state) and **Used as a cause in** (the interlocks that use the item as a term, what they act on, and how it appears in the logic) |
| **Drawing** | A reminder that the object is drawn in the P&ID of its unit, a link to the drawings, and its cell id in the drawing (`o:30010TK001`) |

At the bottom: **Edit in the PFD model** opens the list of tagged items of the equipment, and **Drawings** opens the list of drawings. A table that has no rows says *none*.

Clicking an **equipment** opens its own card: the table of its tagged items (tag, name, class, behaviour), the plant states it goes through (state, name), and the **Edit in the PFD model** button.

::: detail
**Things to know**

- The card reads the database. A value you changed in a form shows only after the Load; the Control tab shows only what the Control model load wrote.
- Attributes that are `proposed` or `confirmed` show their status in the last column; see [Attribute status](help:concepts#attribute-status).
- A tag that is not in the database (typed in the address, or retired) gives "not found: TAG".
- The card of an object of a typical shows the typical code and the role (see [Typicals](help:typicals)).
:::

## Deep links

Every card has an address. After you click an item the address of the page ends with `#tag=<TAG>` or `#eq=<ID>`:

```
/tree#tag=30010TK001
/tree#eq=1
```

Opening such an address loads the Tree and opens the card at once. The same works from a project address (`/p/15P-DRY/tree#tag=30010TK001`) and in a bookmark. The address changes as you click, so you can copy it from the browser at any time.

## New or existing

The button **New or existing…** opens the page of the scope: every equipment, tagged item and line with *new* or *existing* and where it comes from (written on it, from its equipment or instance, default), a filter *all / new / existing*, a box on each row, **Select all**, and **Mark existing** / **Mark new** for the rows ticked (operation `scope_set`). An object or a line of an instance has no box: it follows its instance — tick the instance. See [PFD model](help:pfd-model#existing-equipment).

## Download CSV

The **Download CSV** button next to the note at the top gives `<project code>-tree.csv`: one row per node of the tree (cell, unit, equipment, tagged item, component), in tree order. The file uses `;` as separator and UTF-8 with a byte-order mark, so a spreadsheet opens it directly.

| Column | Content |
|---|---|
| `depth`, `kind` | 1 cell, 2 unit, 3 equipment, 4 sub_equipment (tagged item), 5 component |
| `cell`, `cell_name`, `unit`, `unit_name` | the position in the plant |
| `equipment_id`, `equipment` | the equipment |
| `typical` | on the equipment rows of an instance, the typical code |
| `tag`, `item`, `class`, `role` | the tagged item; `role` is its role in a typical |
| `behaviour` | the behaviour of the item |
| `component`, `component_kind` | on component rows |
| `setpoints`, `alarms`, `thresholds`, `loops` | counts for the item |
| `path` | the sort key of the node, for example `30/010/0001/30010TK001` |

::: example
**Find a pump and check what is known about it**

The project has the feed tank with its pump, valve, level switch, temperature probe and loop.

1. Open **Tree**. Under *Unit 30010 Feed* you see `#1 Feed tank` with its items. `30010LS001` is green (a switch) and `30010TIC001` is orange (a loop).
2. Click `30010PU001`. The card shows class `PU`, behaviour `active`, the service text and the attributes you entered (for instance `flow 400 kg/h`, source `assumption`, status `wip`). In *Components* you see the nozzles N1 (suction) and N2 (discharge).
3. Open the **Control** tab. It says *none* for setpoints: the Control model has no setpoints yet. This is what the warning "its equipment has no plant states" of Check is about.
4. Copy the address `.../tree#tag=30010PU001` and paste it in a message to a colleague: the Tree opens with the same card.
5. Press **Edit in the PFD model** to correct the service text; **Save**, then **Load** the PFD tile on the Dashboard and come back to the Tree.
6. Press **Download CSV** and open the file: you have the equipment list skeleton of the whole plant, with counts of alarms and setpoints per item.
:::
