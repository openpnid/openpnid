---
title: Quick start
summary: The whole system on one page: what it is, the order of work, where things are.
group: Start here
---

OpenPnID turns a few **model files** (plain JSON, edited with this dashboard) into a project **database**, and from the database into drawings, lists and documents. You describe the plant once; the P&ID, the equipment list, the stream list, the alarm list, the interlock matrix and the Gantt all come from the same data.

::: quick
**The order of work, in ten lines**

1. **BFD** — the units of the plant and the main streams between them (*BFD model*).
2. **PFD** — the equipment inside each unit, the tagged items (pumps, tanks, probes, valves…), their attributes and components (*PFD model*).
3. **Balance** — flows, compositions and utility consumptions per operating case, *recorded* from your spreadsheet or simulator (*Balance*).
4. **Control** — plant states, setpoints, alarms, thresholds, control loops and interlocks (*Control model*).
5. **Piping** — pipe classes, then the lines: on a nozzle press **Connect** and click what it is joined to (*Piping*, *Connections*). Instruments are **mounted** on a nozzle or on a tap of a line.
6. **Signals and power** — every transmitter to its PLC channel, every motor to its feeder (*Connections*).
7. **Team** — who is responsible for which deliverable (*Team*).
8. Press **Check** on the Dashboard: errors must be fixed, warnings tell you what is still incomplete.
9. In the second row press **Generate** for the drawings and lists you need. A tile gets a red dot when its output is older than the models it depends on. Generate loads the models you changed before it runs.
10. Press **Open** on the tile of the drawing to look at it; arrange the P&ID by hand in draw.io: the layout is kept at every regeneration. Change something? Edit the model → **Generate** again. Never edit the database.
:::

## Install and start

```
openpnid web
```

starts the dashboard and prints its address (`http://127.0.0.1:8015/`): open it in the browser and create a project on the **Projects** page. **Virgil**, the guide, opens by itself and takes you through the setup — the goal, the project and the title block — then keeps saying, on top of the dashboard, what to do next, beginning with the cells and units ([Dashboard](help:dashboard#virgil-the-guide)). OpenPnID needs **Python 3.11 or newer** and nothing else; three optional programs add features when they are installed: **draw.io desktop** (the pictures of the drawings), **LibreOffice** (it opens every list; PDF of the datasheets), **git** (the project history). How to install the program and these three, how to update and where your data is kept: [Installation](help:installation). A team on one server: [Team and projects](help:team-projects).

**A first tour with your AI.** The folder of the program has `TOUR_AI.md`, a guide written for an AI assistant: give it to the assistant you use and write *Give me the OpenPnID tour*. It asks about your role and what you need, proposes a route of a few stops on a practice project and takes you through it one step at a time, with the help as its only source ([Working with an AI](help:ai)).

## Loading

The forms save into the **model files**; **Load** reads a model file into the database, from which everything is generated. You rarely need the Load buttons of the tiles:

- every form has **Save and Load**, which loads at once and reopens the record with its new tag or number;
- when a model was saved and not loaded, an orange banner on top of every page — `Changed since the last load: pfd` — has a **Load** button for it;
- **Generate** loads what changed before it runs;
- the guided **Connect** and **Mount** load by themselves.

Loading only reads the file and rebuilds that part of the database: it is always safe to repeat. When several models changed, the order is the order of the tiles: BFD, PFD, Balance, Control, Piping, Team.

## The five rules

1. **The model files own the data.** Edit them through the dashboard forms (or by hand); never the database.
2. **The database is rebuilt** from the model files every time you press Load. Lists, drawings and exports are generated from it.
3. **The draw.io files own the layout.** Regenerating a drawing keeps the positions you gave, the waypoints and the labels.
4. **The balance is recorded, not computed.** Make it in your spreadsheet or simulator; OpenPnID stores it and checks it.
5. **Codes never change, texts do.** `MO`, `mass_flow`, `RUN` are the same in every language; descriptions are translated.

When a step is done, take a **snapshot** (Dashboard › History, or `openpnid snapshot "message"`): the project files are committed with git (the history is kept on this computer, outside the project folder), so you can compare and go back.

## A tool, not an engineer

::: warning
Everything OpenPnID generates or proposes — drawings, lists, sizes, nozzle data, alarms, interlocks, datasheets, requests for quotation, and what an AI assistant does through it — is a draft that a qualified engineer must check. The design and its compliance with the rules that apply to the plant (pressure equipment, explosive atmospheres, machinery, functional safety…) remain your responsibility. OpenPnID is not designed or certified to perform safety functions or to control a plant, and it comes with no warranty (sections 15 and 16 of the licence, the GNU AGPL).
:::

## Where things are

| You want to… | Go to |
|---|---|
| See the state of the project and run things | **Dashboard** ([Dashboard](help:dashboard)) |
| See every tagged item and open its card | **Tree** ([Tree](help:tree)) |
| Add a unit, an equipment, a pump, a probe | **PFD model** ([PFD model](help:pfd-model)) |
| Add alarms, setpoints, interlocks | **Control model** ([Control](help:control), [Interlocks](help:interlocks)) |
| Record flows and compositions | **Balance** ([Balance](help:balance)) |
| Add pipe classes and lines, get the line list | **Piping** ([Piping and lines](help:piping)) |
| Join two nozzles, mount an instrument, connect a signal | **Connections**, or **Connect** / **Mount** in the form of the item ([Connections](help:connections)) |
| Get the equipment list, the datasheets, the I/O list | the **Lists** tile of the Dashboard ([Lists](help:lists)) |
| Look at the drawings | **Open** on the drawing tiles of the Dashboard ([Drawings](help:drawings), [P&ID](help:pid)) |
| Reuse a block in another project | **Blueprints** ([Blueprints](help:blueprints)) |
| Understand a message from Check | [Checks and troubleshooting](help:troubleshooting) |

::: example
**Your first ten minutes on an empty project**

1. Projects → **New project**: folder, code (`15P-XXX`), name. The standard folder tree and an empty database are created.
2. **BFD model** → *Cells*: add the cell `30`; *Units*: add the unit `010` "Feed" in it.
3. **PFD model** → *Equipment*: add "Feed tank" in that unit (`30010 — Feed`) and press **Save and Load**: the equipment gets its id `#1`. Press **Its tagged items (0) →** and add a tank: pick the class in the tree *vessels › TK*, **Save and Load**: the form reopens with the tag `30010TK001`.
4. Add a level switch to the same equipment: class *instruments › level › LS*, set its `switch_function` to `high`, **Save and Load**: `30010LS001`.
5. Open the tank again: add a row to its components — `N3`, role `level_switch_high` — and **Save and Load**; then press **Mount** on `N3` and **mount here** on the switch.
6. Dashboard: **Check**. The Tree shows your two items.
7. Second row: **P&ID → Generate**, then **Open**: the tank with the switch on it.
8. Later, the pipes: **Piping** › copy a pipe class from the library; then **Connect** on a nozzle of the tank and click the other end ([Connections](help:connections#guided-connection-from-a-nozzle)).

The whole route, with every output, is the [Worked example](help:worked-example).
:::

::: note
Everything you see in the dashboard exists as a command too (`openpnid <command>`); the [Commands](help:ref-commands) chapter lists them all. The dashboard buttons run exactly those commands.
:::
