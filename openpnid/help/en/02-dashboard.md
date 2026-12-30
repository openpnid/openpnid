---
title: Dashboard
summary: The home page: Virgil the guide, model tiles, production tiles, Check, counters, the last action, the tabs Status and Settings, the header and the Projects page.
group: Building the project
---

The Dashboard is the control panel of a project. It shows the six model files as a chain of tiles, lets you load them, shows what the toolchain has produced and whether it is up to date, and gives you the numbers of the project at a glance. Everything it does is a command of the toolchain (see [Commands](help:ref-commands)); the buttons run exactly those commands.

::: quick
**Reading the page, top to bottom**

1. **Chain of model files**: one tile per model file (BFD, PFD, Balance, Control, Piping, Team). **Edit** opens its forms, **Load** reads the file into the database. A dot on the tile says *loaded* (green), *changed, to be loaded* (orange) or *records SKIPPED at the last Load* (red).
2. **What the toolchain produces**: dashed tiles for drawings, lists and the Gantt. **Generate** produces them. A tile with a **red dot** is older than the models it depends on, or does not show what the database has: generate it again.
3. **Check**: runs the consistency checks. Warnings are normal while the project is incomplete; errors must be fixed.
4. **Last action**: the output of the last button you pressed (it stays until the next one, or until you clear it).
5. **State of the project**: counters; click one to see its table.
6. **History**: snapshots of the project files (git); take one when a step is done.

Three tabs on top: **Project** (this page), **Status** — where the project stands, what needs attention and what is missing ([The tab Status](#the-tab-status)) — and **Settings**, every setting of the project in one place ([The tab Settings](#the-tab-settings)).

Daily routine: edit → **Check** → **Generate** what is red. Generate works from the database and **loads the changed models first**, in the order of the chain; so do **Save and Load** in a form and the **Load** button of the banner. The Load buttons of the tiles are there for a file changed outside the dashboard.
:::

**After an update of the program** the dashboard must be stopped and started again ([Installation](help:installation#update)): it is a program that stays running and keeps the pages it loaded at its start. A red box on top of every page says so — *OpenPnID was updated to 0.13.17, but this dashboard is still running 0.13.13* — until you restart it. The commands it runs (Load, Generate) are separate programs and are already the new ones, which is why a Generate may behave as new while a page still looks old.

## The header

The bar at the top is on every page. It is blue, or **the colour of the project**: when another project of the Projects page would look the same (a copy made with Save as, two projects open side by side), the newer one — a copy always — gets a colour of its own, for the bar, a light tint of the page and the icon of the browser tab, and keeps it. Change it in the tab Settings (*colour in the dashboard*: one of the palette, or *automatic*); a copy never takes the colour of its source. The colour is a help, never the only sign: name, code and folder stay in the bar.

- **Which project**: in the middle of the bar, in large letters, the **name** of the project; under it, smaller, its **code** and its **folder** (the whole path in the tooltip). The folder is always there: it is what tells apart two projects with the same code and name — a [Save as](help:team-projects#save-as) that kept them. A copy also says **fork of** *name (folder)* of the project it was made from, a link to its dashboard when that project is in the [Projects page](help:dashboard#the-projects-page). A long name is cut with dots: the whole of it is in the tooltip. The **title of the browser tab** says the same, the code first — *code · name · folder — page — OpenPnID* — so two copies open side by side are two different tabs.

- **Fields filled by the program** — the `id` of an equipment, the `number` of a line, its number in the typical — are grey in the forms and cannot be edited or reached with Tab; empty (a new record), they say *assigned at Load*.
- **Navigation**: Dashboard, Tree, Views, BFD model, PFD model, Balance, Control model, Piping, Connections, Sheets (what is drawn on each sheet of the P&ID: [P&ID](help:pid#sheets)), Team, Blueprints, DB schema, Help. There is no Drawings entry: drawings open from the tiles of the second row. After the navigation, **BFD · PFD · P&ID** open the drawings the project has, each **in its own tab of the browser**.
- **Drawings in their own tabs**: every link to a drawing (the tiles, the Drawings page, the header) opens it in a tab of its own, named after the drawing: a second click on the same drawing goes back to that tab instead of opening another. On the page of a drawing, the links to the other pages (the breadcrumb, the header) open in the tab of the dashboard. Change a model in the dashboard tab, Generate, and look at the result in the tab of the drawing ([The page of a drawing](help:drawings#the-page-of-a-drawing)).
- **?** opens the help chapter — and where there is one, the section — that matches the page you are on.
- **☰** (the menu icon) opens the [Projects page](help:dashboard#the-projects-page).
- **save as…**, on the right, makes a copy of the project in a new folder: [Save as](help:team-projects#save-as).
- **Schema**: the schema version of the database of the project (for instance `schema 0.13.11`).
- **User**: a drop-down with the active users of the Team model (initials and name) and a field **other...** where you can type any name. The user you select is written in the `_meta` block of every model file you save and in `00_management/audit.jsonl`. The choice is kept in a browser cookie for one year. If you have not chosen, the user is the environment variable `OPENPNID_USER`, or the user in `~/.config/openpnid/config.json`, or your login name.

When a model has been saved and not yet loaded, a **banner** appears under the header on every page:

> 15P-DRY · Changed since the last load: pfd — Load in this order: BFD, PFD, balance, control, piping. [Load PFD]

It lists the models by key (`bfd`, `pfd`, `bal`, `ctrl`, `piping`, `team`) with a **Load button for each**: you load from the page you are on and stay there; the result (the summary, the new tags, or the records with errors) appears in a box on top of the page, green when everything was loaded and red when some records were skipped. The full output is in the Last action box of the dashboard. Every form also has **Save and Load**: it saves the record and loads its model at once, then reopens the record — a new tagged item shows its tag right away.

## Model tiles

The first row is the chain of model files, in loading order: **BFD** (level 1), **PFD** (level 2), **Balance** (level 3), **Control** (level 4), **Piping** (level 5), and **Team** (management) apart on the right. Each tile shows:

| Part | Meaning |
|---|---|
| Name and description | What the file is for ("Block flow: units and main streams of the plant") |
| State | A green dot and *loaded*, an orange dot and *changed, to be loaded*, or a **red dot** and *N record(s) SKIPPED at the last Load: correct them and Load* |
| Counts | BFD: units and streams. PFD: equipment and tags. Balance: cases and values. Control: alarms, loops and interlocks. Piping: lines and classes. Team: users. They come from the database, so they show the last Load |
| **Edit** | Opens the model page: the forms of that file ([BFD model](help:bfd-model), [PFD model](help:pfd-model), [Balance](help:balance), [Control](help:control), [Piping and lines](help:piping), [Team](help:team-projects)) |
| **Load** | Reads the file and rebuilds that level of the database. Safe to repeat |
| *raw JSON* and the file name | Opens the raw JSON editor of the file |

::: detail
**How the dashboard knows a file changed**

Every complete Load records in the database a fingerprint of the file it read (after the write-back of ids and numbers). A tile is orange when the file on disk differs from that fingerprint, so the state is a fact of the **project**, not of the dashboard. Consequences:

- A file edited with a text editor, or changed by a command-line write, lights the tile too, and a Load from the command line turns it green.
- A Load that fails or skips records ("FAILED", or `PARTIAL — records skipped` with a `SKIPPED` list) leaves the tile orange: what was loaded is in the database, what was skipped is still to fix. Only a Load without errors records the fingerprint.
- Restarting the dashboard, or opening it from another computer on the same project, shows the same state. Everyone who opens the project sees the same banner "Changed since the last load".
- A file never loaded since the project exists is orange until its first Load.

The tile **Load** buttons run `load <file> --prune`. The file is read, never changed, except that new equipment ids are written back into `pfd_model.json`, and new line numbers and the values suggested by the balance into `piping_model.json`.

**Why the order matters.** Balance and Control refer to equipment ids and tags that exist only after the PFD is loaded. After you add an instance of a [typical](help:typicals), Load the Control model and the Piping model again as well: their rows written for `TYPICAL.role` are expanded on the instances that exist at the time of that Load. Piping comes after the Balance (cases, consumptions) and the Control model.
:::

## Production tiles

The second row (dashed tiles) is what the toolchain produces from the models. Each tile has the form *state, number of files, date and time of the newest file*, and one or more buttons.

| Tile | Buttons | Command it runs | Goes red when its files are older than |
|---|---|---|---|
| **BFD drawing** | Generate, Open | `bfd` | the BFD file |
| **PFD drawing** | Generate, Open | `pfd` | the BFD, PFD and Balance files |
| **P&ID** | Generate, DEXPI, Open | `pid`; DEXPI opens the [DEXPI](help:dexpi) page | the PFD, Control and Piping files |
| **Interlocks** (bubble diagram and cause and effect) | Generate, Open | `interlocks --ods --drawio` | the PFD and Control files |
| **Lists** | Equipment, Datasheets, I/O, Nozzles, Streams, Utilities, Lines, Export | `tags --ods`, `datasheets`, `io --ods`, `nozzles --ods`, `streams --ods`, `utilities --detail --ods`, `lines --ods`, `export` | the PFD, Balance and Piping files |
| **Gantt** | Generate | `gantt` | the Team file |

The dot and the text under the name tell you what to do:

| Dot | Text | Meaning |
|---|---|---|
| Grey | *not generated yet* | There is no output file |
| Red | *older than the models: regenerate* | The oldest output file is older than the newest model file it depends on. On the tile **Lists**: *n of m older than their models: …* — each button has its own dot; **Regenerate the red ones** makes only those |
| Red | *the drawing does not match the database…: regenerate* | A drawing tile only: the drawing shows objects that no longer exist, or lacks some — whatever the dates say ([below](#generate-what-it-does-before-and-what-it-asks)) |
| Green | *up to date* | The outputs are newer than the models |

**Update all** (under the tiles, beside **Check**) does everything again in one go: the **Load** of every model in the order of the chain (BFD, PFD, balance, control, team, piping — those that have a file), then every **drawing** (BFD, PFD, P&ID, interlocks), every **list** and the **datasheets**, then the **Check**. It asks first to close the drawings in draw.io and the lists in LibreOffice, and runs in the background like the other buttons, with one summary at the end (*Update all: 20 of 20 steps done*, what failed). A Load that **fails** stops it — nothing is drawn from a model that did not load; a Load that skips records goes on, and the end says so. A drawing or a list that fails does not stop the others. The RFQ packages and *Export views* are not part of it (their own buttons). The same from the command line: `openpnid update-all`; an AI uses the operation `update_all`.

**Open** opens the first drawing of that kind (the viewer has a tab for each other drawing of the same kind, and a breadcrumb back to the Dashboard); with no drawing yet it opens the list of drawings. The Lists and Gantt tiles have no Open button; the files are in `04_lists` and `00_management/gantt`. The tile Lists also shows the buttons **BOM**, **Quote** and **Spares** of OpenPnID Corporate: grey, with a link
**Corporate** to what it is, when the package is not installed; with it, they open its pages (see [Parts](help:parts)).

::: detail
**What the colour does and does not tell you**

- The comparison is between **file dates**. A model turns the tile red as soon as you *save* it, before any Load: the **Generate** buttons of the dashboard load the changed models first, so what they produce is current. A command typed in a terminal does not load: there, Load first.
- The Lists tile looks at **all** `.ods` files under `04_lists`, including the line list, the interlock cause and effect workbook and the database export. Its colour is therefore decided by the oldest of them.
- The Interlocks tile checks only the `.drawio` in the control folder, not its workbook.
- Generating a drawing keeps your layout (positions, waypoints, labels): see [Drawings](help:drawings).
:::

## Check and Blueprints

Under the production row there are two buttons.

- **Check** first loads the models changed since their last Load (in the chain order, like every button), then runs the consistency checks on the database and prints the result in the *Last action* box. See [Concepts](help:concepts#what-load-and-check-do) for how to read it, and [Troubleshooting](help:troubleshooting) for the messages.
- **Blueprints** opens the [Blueprints](help:blueprints) page, where typicals are exported to and imported from the library.

**The findings on the objects.** The last Check is kept with its time (the button Check, the tab Status, or every Load when *Settings › Program › Check* says *also after every Load*): the form of a tagged item shows on top what it found about that object — errors first, each with **Fix…** when the program knows the remedy ([Corrections](#corrections-the-program-proposes)) — and the list of the items of an equipment has a column **check** (⛔ with an error, ⚠ with warnings only, and how many), which the filter row of the table filters like any other. They are only findings: nothing is blocked. Run Check again to see the newest.

## Generate: what it does before and what it asks

- **It loads first.** When a model file changed since its last Load, the button loads it before it runs, in the order of the chain (BFD, PFD, balance, control, piping, team): the output shows `== Load PFD model` and its result, then the command. A Load that **fails** stops everything (`Load PFD model failed: P&ID was not run`). A Load that **skips records** lets the command run, but the bar ends red with `NOTE: a Load skipped some records…` and the tile of that model stays red until the file is loaded whole.
- **It asks you to close the drawing.** The four buttons that rewrite a `.drawio` (BFD, PFD, P&ID, Interlocks) ask: *Close the drawing in draw.io (and its PDF) before generating*. draw.io does not lock its file, so the program cannot know that it is open; an open draw.io keeps its old copy in memory and saves it over the new one at the next Ctrl+S. **OK** means they are closed.
- **It refuses documents open in LibreOffice.** A spreadsheet or a datasheet open in LibreOffice has a lock file next to it: the buttons of the lists say `Close these files first (they are open in LibreOffice): …` and do not start.
- **Afterwards the tile tells the truth.** Whatever the dates of the files say, the tiles of the drawings compare the drawing with the database: `the drawing does not match the database (2 object(s) no longer exist, 1 not drawn): regenerate`. This is what you see when a drawing was saved from an old copy left open, or was not generated again after a deletion.
- A file that cannot be written (on Windows a PDF or a spreadsheet open elsewhere is locked) ends the command with `ERROR: cannot write <file> — it is open in another program…: close it and repeat the command.`

## A command that takes long: the status bar

The buttons that produce something — **Generate** and **Update … drawing** on the production tiles, **Check**, **Stream list**,
**Export**, **Gantt**, the lists — run **in the background**. The page comes back at once and a **bar on top of every page**
shows what is happening:

| Bar | Meaning |
|---|---|
| blue, ⏳ **in progress — 23 s**, a moving stripe, the last lines of the output | the command is working; the seconds count up |
| green, ✔ **finished in 41 s** | it ended well; **Output** opens the whole text |
| red, ✘ **ended with an error after 12 s** | it stopped with an error; **Output** says why |

The **title of the browser tab** follows (⏳, ✔, ✘), so you see the result from another tab. While a command runs the buttons of the
dashboard are disabled, and a Load or a second command says that the first is **still running** — one at a time per project.
When it ends, the Dashboard and the [Drawings](help:drawings) page reload by themselves to show what was produced; on another
page the bar changes and stays. Close the bar with **×**. The command runs on the server: if you reload or close the page it keeps
working and the bar is there when you come back. The limit is 600 s. **Load** buttons are not affected: they are quick and their
result appears at once.

## The last action

Every button of the dashboard shows its result in a box titled **Last action: <name>**, followed by **OK** (green) or **FAILED** (red), the duration, and the text the command printed. For a Load this is the summary, the new ids and tags, the warnings, or the `ERROR: ...` line. For Check it is the list of problems. For a Generate it is the files written.

The box shows the last action **of your browser session** (see below) and is lost when the dashboard is restarted. "OK" means the command finished without error; a Check with only warnings is OK; `PARTIAL — records skipped` is a Load with some records refused.

The **× clear** next to the title empties the box (and closes the status bar of a finished command).

## Unsaved changes

Every form with a **Save** — Settings, the form of an equipment, of an item, of a typical and its objects, of a component, of a line, the forms and tables of the models — watches its fields. As soon as one differs from what the page showed, a bar appears **at the top** of the page, and stays there while you scroll: **Unsaved changes (n field(s)) — Save / Discard**. **Save** is the Save of the form (the same as the button at the bottom, which is still there); **Discard** opens the page again as it was saved. The fields you changed have an orange border. Put a field back as it was and the bar goes away.

Leaving the page with unsaved changes asks first: closing the tab, reloading, going back, a link of the dashboard (the menu, the breadcrumb, *Connect*, *Mount…*, a link of the table *Along the line*), and a button that sends **another** form of the same page (*+ in-line object…*, ↑ ↓, *Reposition…*: that form would not carry the fields of this one) — *Unsaved changes: leave without saving?*. The Save of the form itself never asks. What saves by itself (the table of the units, the standard values, the arrows of *Along the line*, Connect, Mount…) does not count as a change.

## Sessions: what is yours and what is shared

The dashboard gives every browser a session cookie (`p15_sid`, one year). What depends on **you** is kept per session: the current cell and the unit filters of the lists, the one-time messages on top of a page (the result of a Load, a duplicate, a same-as change), the Last action box. Two people on the same project, or two browsers, do not see each other's messages or filters. Sessions idle for a week are forgotten. What depends on the **project** is shared and read from the files and the database: the orange tiles and the "Changed since the last load" banner, the data in the forms, the counters, the history.

## History (snapshots)

The fourth block takes and lists **snapshots** of the project files with git, the same thing the command `openpnid snapshot "message"` does:

- The first snapshot creates the git repository of the history. It is **not in the project folder** but in the data folder of this computer (`~/.local/share/openpnid/history/` on Linux; `OPENPNID_HISTORY_DIR` changes it), like the database: a synchronisation tool that copies a `.git` folder between two computers breaks it. The `.bak` copies, the LibreOffice lock files and the "open on" marker are left out. Each computer keeps its own history of the same files. Nothing is sent anywhere.
- **Take a snapshot** commits every file of the project; the message is optional (default: date and time). The author is the current user: the name and e-mail of the Team model when the user is one of its users. "Nothing changed since the last snapshot" means every file is as in the last one.
- The table lists the last snapshots (hash, when, who, message), and the line above it says how many files changed since the last one.
- To compare or go back: `openpnid snapshot --log` (the list), `--diff` (what changed since the last one), **`--restore HASH FILE…`** (the files come back as they were in that snapshot; nothing is committed — Load them, then take a snapshot to keep the state), or git itself with the repository of this computer (`git --git-dir <history folder> --work-tree . log`, `… diff`, `… checkout <hash> -- 03_schematics/pfd/pfd_model.json`, from the project folder). A snapshot is not a Load: after going back to an older file, Load it.
- **Automatic before every Load** (the second button shows it and opens the tab Settings, where it is switched; `openpnid snapshot --auto on|off`, `toolchain.auto_snapshot` in `project.json`, off by default): when it is on, every Load — from the dashboard or the command line — first takes a snapshot `before load PFD` if something changed since the last one (the first one starts the history). The Load output begins with `Snapshot … taken before the load`. It costs a few tenths of a second and gives a way back from every load.

git is optional: on a computer without it there are no snapshots and everything else works — a Load of a project with the automatic snapshot switched on goes through and says `no snapshot before this Load`.

Take a snapshot when a step is done (a unit tagged, the balance recorded, a line list issued): `audit.jsonl` tells who saved what, the snapshots let you read and restore the file as it was.

## Counters

The third block, **State of the project**, is a row of numbers. Each is a link.

| Counter | Opens |
|---|---|
| units, equipment, tagged items, typicals | the views `v_unit`, `v_equipment`, `v_sub_equipment`, `v_typical` |
| BFD streams, PFD streams | the view `v_stream` (both levels) |
| operating cases | the [Balance](help:balance) page |
| stream values | the view `v_stream_value` |
| plant states | the Control model page |
| setpoints, alarms, thresholds | the views `v_setpoint`, `v_alarm`, `v_threshold` |
| control loops, interlocks | the views `v_loop`, `v_interlock` |
| users | the view `v_user` |

The counters of equipment and tagged items count *active* ones: retired items are not counted. The *plant states* counter includes the reserved state `*` ("any state"), so an empty project shows 1. The views are tables with a filter, sorting and a CSV download; they are described in [Views](help:ref-views).

**Long and wide tables.** A table longer than the window scrolls inside its own box, as high as the window: its head (and the row of the filters) stays on top, its horizontal scroll bar stays at the bottom of the screen — no need to go down to the last row to move left or right (Shift + the mouse wheel moves sideways too). In the views and the lists of the models the first column (the tag) stays on the left while you scroll sideways. A short table looks as before.

The folded **How it works** block under the counters is a short reminder of the workflow.

## Virgil, the guide

**The setup.** A new project opens on Virgil (once: after that the dashboard opens as usual; the button **Setup** of the box below — **Virgil** when the box is hidden — or the address `/virgil`, opens it again — also on a project of before). Virgil sets up the project, not the plant: four steps, each with its form, the bar on top says which are done (✓):

| Step | What it asks | Saved by |
|---|---|---|
| Goal | what the project wants to get — the [goal of the project](#the-goal-of-the-project); *Complete project* is ticked | the tab Settings (operation `settings_set`) |
| Project | name, client, language of the documents, revision, start of the Gantt | the tab Settings (operation `settings_set`) |
| Title block and sheets | company and contacts of the logo column, legal owner, document status, owner note, format of the sheets | the same |
| Done | where the rest is made, with how many there are | |

**Save and go on** saves the step and opens the next one; what was saved is in the banner on top. A value that cannot be taken is refused, nothing is saved and the step stays open with the reason. **Skip** goes on without saving; **Back**; **Close Virgil** goes to the dashboard.

**The pieces of the plant are not in Virgil.** They are made on their own pages, where the next step and the tab Workflow lead:

| What | Where |
|---|---|
| Cells and units | BFD model, sections *Cells* and *Units* |
| Operating cases | balance model, section *Operating cases* |
| Plant states | control model, section *Plant states* |
| Pipe classes and line services | page *Piping*: *Pipe classes from the library* and the section *Project line services* |
| Team | page *Team*, section *Users* (and the RASCI) |

**The next step.** On top of the tab Project a blue box says what to do next and has the button that goes there (**Go**) or does it (**Do it**): define the cells and units, load a model that changed, add the first equipment, give an equipment its tagged items, correct the errors of the Check, join the nozzles to their lines, put the valves on a line, mount the instruments, complete the data of the lines, wire signals and power, make an operating case, generate the P&ID, make the equipment list, confirm the proposed values, make the datasheets, make the requests for quotation — in this order, leaving out what is outside the [goal of the project](#the-goal-of-the-project); when nothing is left it points to the review of the P&ID. **hide** hides the box (the button Virgil stays; **show the next step** brings it back).

## The goal of the project

Not every project needs everything. The **goal** says what this one wants to get; what is outside it is not measured into the %, not proposed as the next step, not shown among the things that are missing, and its tiles on the tab Project are faded with **outside the goal · add it**. Nothing is removed: the data stays, and widening the goal brings it back. The structure of the plant — cells, units, equipment, tagged items — is the same in every goal.

| Goal | What it gives | What is outside it |
|---|---|---|
| **Complete project** (the default) | everything, from the setup to the requests for quotation | nothing |
| **Lists only** | equipment list, nozzle list and I/O list from the tagged items | title block, operating cases, plant states, pipe classes, BFD and PFD streams and drawings, balance, loops, nozzles and lines, mounting, signals, control, sheets and P&ID, confirmed values, datasheets, RFQ |
| **Lists and RFQ** | the lists, the values confirmed, the datasheets and the requests for quotation (button **RFQ** on the tile *Lists*: one package per group of items) | the same, except values, datasheets and RFQ |
| **Study (BFD, PFD, balance)** | a feasibility study: units, equipment, streams, the balance, the utilities | plant states, pipe classes and everything from the tagged items on |
| **Schematic P&ID** | the P&ID with its lines and the line list | line data and values per case, setpoints, alarms, operating cases, plant states, balance, confirmed values, datasheets, RFQ |

**Custom: tick the documents.** Under the goal, the tab [Settings](#the-tab-settings) shows the documents — BFD, PFD, balance and utilities, P&ID, equipment list (with nozzle list), line list, I/O list, control and interlocks, datasheets, requests for quotation, Gantt. A shortcut ticks its own; ticking one by hand makes the goal **Custom** (`Custom: Requests for quotation`). What a ticked document needs comes in by itself and is said (`also: Equipment list, Datasheets, needed by what is ticked`): the requests for quotation need the datasheets, which need the equipment list; the line list needs the nozzles joined to their lines. Cells, units, equipment, the Load of the models, the Check and the team are inside every goal.

Choose it in Virgil (the first step) or in the tab [Settings](#the-tab-settings) (*Project* › *goal*). A **narrower** goal on a project that has data outside it asks first: `These steps come out of the goal and already have data…` with the list (`Nozzles joined to a line: 26 / 42`) — **OK, change the goal** or **Cancel**. A step outside the goal that has data all the same is shown *outside the goal · started* on the map. A project can add goals of its own in `00_management/workflow.json` (`"goals": [{"id": …, "title": …, "out": [step ids]}]`); the operation `workflow` returns the goal and the steps it leaves out.

## The tab Workflow

The work of the project as a **map**: one block per phase — setup, BFD, PFD, balance, P&ID objects, P&ID connections, lines, control, drawings and review, lists and purchasing, 3D (after 1.0), management — joined by arrows in their order, each with its %, its state and how many things are open; **▼ next step** marks the phase of the next step. Colours: green done, amber in progress, grey to do (dashed: blocked by a step before it), red to be redone (a product older than the models), faded: not needed in this project or outside the goal.

- The selector on top shows the whole project or **one unit**: then each phase counts the steps of that unit (the steps measured once for the project are marked *project-wide*).
- **Click a block**: its steps below, one per line — state, how much is done of how much, examples of what is open, what blocks it, and the buttons: **Go** (the page where it is done), **Mark as done** (a manual step, ticked by a person), **Not needed in this project** (it leaves the % and the next step; **Needed again** brings it back), **Change the goal** for a step outside the goal. Who decided and when is written next to the step.
- **Export the map (SVG)** for a report, **Export the steps (CSV)**.
- **Matrix units × phases** (the button next to *Map*): one row per unit, grouped by cell, one column per phase measured per unit (PFD, P&ID objects, P&ID connections, lines, control, drawings, lists), each cell with its % and colour, ✓ when completed, **!** when completed and changed; hover a cell to read what is open, click it for the steps of that phase in that unit. **furthest behind first** sorts by the total; **only units with something open**; **Export the matrix (CSV)**. The last row is the whole project.

The phases and steps are those of the catalog `openpnid/workflow.json`; a project adds, replaces or switches off steps in `00_management/workflow.json`. The operations `workflow` and `workflow_mark` give an AI the same ([Working with an AI](help:ai)).

## Completed phases and documents

When a phase is finished — for the whole project or, with a unit chosen on top, for one unit — or a document is ready to be passed on (the equipment list to the purchasing, the motor list to the electrical engineering), mark it **completed**: **Mark as completed** in the steps of the phase, or in the table **Documents** at the bottom of the tab Workflow (equipment list, motor list, nozzle list, line list, I/O list, interlocks, datasheets, RFQ packages, BFD, PFD, P&ID, stream list, utility list). OpenPnID keeps who, when, the revision and a **fingerprint of the data** the phase or the document is made of (the table says which: *tagged items, attributes of the items…*).

- Nothing is blocked: the data can still be changed. When they change, the phase or the document shows **completed · changed** in red, with what changed (`changed since: attributes of the items`). **Reviewed, still valid** takes a new fingerprint; **Reopen** drops the mark.
- A phase not at 100 %, or after a phase that is not completed, can be completed all the same: the banner says so.
- After **Mark as completed** a box proposes the next revision of the documents (`Issue REV 1`): one click writes it in the tab Settings; **Not now** leaves it.
- The fingerprint reads the data with the names a person reads (tags, line numbers, codes), not the ids of the database: on another computer, where the database is rebuilt from the same files, it is the same.

**The red of the data.** A step done remembers what the phases before it provided when it was done (the cells and units, the equipment, the structure of the tagged items, the lines, the stream values). When that changes the step turns red, *to be redone*, with `the data of PFD changed since it was done`, in that unit only; **Reviewed, still valid** on the step clears it. A step in progress never turns red (it is being done), and the red does not spread to the steps after it. The drawings and the lists have their own red: older than the models.

**Warnings outside the goal.** Every finding of the Check belongs to the phases it is about. In the tab Status a warning only about phases outside the [goal of the project](#the-goal-of-the-project) is not shown (one line says how many); an **error** is always shown. The command `check` and the operation `check` list everything.

The free version is for one engineer: *completed* only marks and measures. A version for organisations may freeze a phase with the approvals of the team (the rule is in `openpnid/phase_policy.py`; the team and the RASCI matrix are kept in the project already, with no effect here). The operations `phase_complete` and `phase_reopen` give an AI the same, with the user's approval.

## The tab Status

Where the project stands, in one page, every line a link to the page where it is done. Nothing is changed here.

| Section | What it shows |
|---|---|
| **Alerts** | the errors and the warnings of the Check (open a line to read them), the requests of an AI waiting for you, a model changed since its last Load or whose last Load skipped records, a drawing or a list older than the models (*regenerate*), a sheet of the P&ID whose drawing does not fit its format. With nothing of the kind: `Nothing needs attention` |
| **Corrections** | the messages whose remedy the program knows — a port written in small letters, a line that names a port its typical has not, a port written twice, roles outside the catalog, a role the catalog renamed, orphan references, an instance without the lines of its typical — each with **Fix…** (see [Corrections the program proposes](#corrections-the-program-proposes)) |
| **Progress** | nozzles joined to a line, signals and power wired, lines with service, class, DN and design conditions, instruments and caps mounted, attribute values confirmed — done / total, with a bar (what is outside the [goal](#the-goal-of-the-project) is left out, here and in the next section) |
| **What is missing** | how many and which: nozzles without a line, in-line objects on no line, signals and power not wired, battery limits without a line, lines without their data, instruments and caps on nothing, items with values proposed and not validated, loops without process variable or outputs, objects without a setpoint in a plant state, equipment without tagged items |
| **Review of the P&ID** | the observations of the rules of good practice ([Working with an AI](help:ai#the-review-of-the-p-id)): check valve after a pump, isolation valves, vents and drains… — for a person to judge; a tag opens the form of the item |
| **Statistics** | the counters of the project (also at the bottom of the tab Project) |

The operation `status` returns the same, without the review (operation `review`): an AI starts there.

## Corrections the program proposes

When a message of a Load, of the Check or of the tab Status has a remedy that the program is sure of — or a short list of
candidates — it shows **Fix…** beside it: under the output of the Load or the Check in the status bar, beside the line of the
Check in *Alerts*, and in the section *Corrections* of the tab Status. Nothing is changed by itself:

1. **Fix…** opens the page of the correction: what it answers, and the **exact changes**, file by file, before → after
   (`piping_model.json · line L1 of the typical PRODUCT_TANK · to: port:HW → port:HWR`), with what follows (the lines and
   connections that name a renamed port).
2. Where the remedy is not one, choose: the port of a line (those of the right direction first, the most similar first), the
   codes of a port written twice (`HWS` / `HWR` when those services exist, else `HW_IN` / `HW_OUT` — change them in the boxes),
   the role of each component in a table — **only the ticked rows change**; a row without a proposal is chosen from the list of
   its class.
3. **Apply**: the model files are saved (their previous version is kept, as for every change) and loaded again; the page shows
   the result of the Loads and what is still left. An AI does the same with the operations `fixes` and `fix`, and takes it back
   with its session.

A finding of the Check finds its **Fix…** by its stable code (the `code` of the operation `check`) and by the tags and names it
names — not by its words, which change when the program speaks another language. The operation `check` gives each finding the
ids of the corrections that answer it (`fixes`), so an AI goes from the finding to `fix` without guessing. The messages of a
Load and of the tab Status have no code: their **Fix…** follows the words.

| Message | What Fix… does |
|---|---|
| a port written in small letters (`Vent`) | the code in capitals (`VENT`); the lines of the typical, the lines of the plant at its instances and the connections that name it follow |
| a line to a port the typical has not (`port:HW`) | the same port in capitals, or a choice among the ports of the typical |
| a port written twice (`HW` in and out) | two codes; the lines that name it follow by their direction (a line that leaves the typical takes the out port) |
| a role outside the catalog of the class | the table of the roles, with the proposal where there is one; a line that named the nozzle by the old role follows |
| a line naming a nozzle by a role the catalog renamed (`…:steam_in`) | the role of now (`…:heating_in`) |
| the consumptions (or values) of a deleted equipment | opens **Clean orphans**, with its own confirmation |
| an instance without the lines of its typical | **Load the piping model** |

**The objects of a correction are links.** Under each correction, in the tab Status and on its page, *object(s):* names what it
is about — the typical, the line (by its name), the equipment, a component of a typical (`EVAP_TRAIN.evaporator`) or a tagged
item — and each name opens the form of that object **in a new tab**: look at it, change it there, and come back to the
correction, which is still open.

The program never proposes a tag, a line number or a value of the process, nor an engineering choice without candidates.

## The tab Settings

Every setting of the project in one form: **Save** at the bottom writes what changed and says it in the banner on top (`project revision: B`, `new sheets of the P&ID: A2`…). The drawings and lists show it at the next **Generate**.

| Section | Settings | Kept in |
|---|---|---|
| Project | name, client, language of the documents ([Languages](help:languages)), start of the Gantt, revision (REV of title blocks and lists), the [goal](#the-goal-of-the-project) and its documents, how far the **nozzles** are detailed (*implicit*: joined by role, [Connections](help:connections#by-role-without-choosing-the-nozzles); *named*, the default; *detailed*). The **code** is shown, not changed: it is in the names of the files and in the drawing numbers | `project.json` › `project` |
| Sheets and title block | format of the new sheets of the P&ID (a sheet that exists keeps its own: tab [Sheets](help:pid#sheets)); caps in the P&ID (not drawn — the default, the nozzle is marked closed — or drawn as a symbol without a tag: [How do I…](help:how-to#how-do-i-close-a-free-nozzle-with-a-cap)); versions kept of every drawing (20; [Versions of the drawing](help:pid#versions-of-the-drawing-undo-and-redo)); layout of a new page of the P&ID (from how its objects are connected — the default — or in rows: [Sheets](help:pid#sheets)); document status; legal owner; company (the two words of the logo), three lines of contacts, owner note — a project made with `openpnid new` starts with an empty title block, to fill in here; a project of before without settings of its own shows the 15P title block. The company and the contacts are also the page header and footer of the datasheets and the company in the footer of the lists ([Lists](help:lists#datasheets-by-group)) | `project.json` › `drawings` |
| P&ID drawing | the size of the symbols (a factor per kind: equipment, in-line, instruments, fittings), their colours, size and colour of the texts, with a preview and *standard values* ([The look of the P&ID](help:pid#the-look-of-the-p-id)) | `project.json` › `drawings` › `pid` |
| Lines | master case, speaking name, P&ID label ([Piping](help:piping)): saved into the piping model, which is loaded at once | piping model |
| Program | when the Check runs (on request, or also after every Load: its findings on the forms of the objects), automatic snapshot before every Load, an extra folder of pipe classes, extra blueprint libraries (one per line) | `project.json` › `toolchain` |
| This computer | the path of draw.io desktop, when it is not found by itself; the box says what is used now; **export of the drawings**: *on*, or *off* to never start draw.io (drawings written without SVG and PDF); **updates**: *ask at every start* (the default: *Check for updates? Yes / No* on the first page after every start), *check at start without asking*, *never check* — and the button **Check for updates**, whatever the choice ([Update](help:installation#update)) | the user folder (`config.json`), not the project: the project folder travels between computers |
| Units of measure | the table of the units (below): add, change, remove, back to the standard one | `project.json` › `units` (absent: the standard table of the program) |
| Plugins | the plugins installed on this computer: version, rights (the internet and other programs in red), state, the reason when one cannot be used; **Activate…** shows the rights and asks, **Switch off** stops it ([Plugins](help:plugins)) | the user folder (`config.json` › `plugins`) |

A value that cannot be taken is refused and nothing is saved: the banner says why (`start date '1/2/2027': write it YYYY-MM-DD`, `the project code cannot be changed: …`). The previous `project.json` is kept as `project.json.bak` and the change goes into `00_management/audit.jsonl`. An AI changes the same settings with the operations `settings` and `settings_set` ([Working with an AI](help:ai)), except those of this computer.

### Units of measure

Under the form, the **table of the units** the project uses: id, **symbol** (`bar(g)`, `°C`, `kg/h`, `-` for no unit), **quantity** (what it measures: `temperature`, `pressure (gauge)`, `pressure (absolute)`, `pressure difference`, `mass flow`…) and description. The program brings a standard table of 100 units in 41 quantities (`openpnid/uom_catalog.csv`); the project uses it until you change something here, then the whole table of the project is written into `project.json` › `units`. The database keeps a copy (table `uom`), written again at every opening.

- **A unit is chosen, never typed.** In the attributes of an item and of its components the unit of a row is a menu with the units of the **same quantity** as the unit the catalog gives to that key (a volume: mL, L, m3); a key without a unit has none; a new key offers every unit, by quantity. Setpoints, alarms, thresholds, utilities and stream properties have a menu with every unit, grouped by quantity.
- **Add or change**: symbol, quantity (one of the list or a new one), description; the same symbol again changes its quantity and description.
- **Remove**: only a unit that nothing uses; for one in use the table says *used: n* (where, on the pointer) and the program refuses (`… is used (…): it stays in the table.`).
- **Units used that are not in the table** (a value written by hand, a project of before): listed on top with where they are used and **add to the table** (give the quantity). Nothing is changed by itself: the value keeps its text, the Check warns until the unit is in the table or another one is chosen.
- **Back to the standard table**: `project.json` › `units` is removed.
- Nothing is converted: two values are compared only when their units have the same quantity (`bar(g)` and `bar(a)` are different quantities). The calculated variables use it to warn when an input does not match its signal.

## The Projects page

One dashboard server can show several projects. The **☰** icon (or the address `/projects`) opens the Projects page, which has four parts.

| Part | What you do |
|---|---|
| **Known projects** | A table of the projects the toolchain has seen: the dot of its colour, code, name, folder, schema, last opened. **open** goes to its dashboard; **forget** removes it from the list after a confirmation ("the folder is not touched"). A project whose folder has gone shows "folder missing" |
| **Open a folder** | Type the path of a folder that contains `project.json`, or any folder inside it, and press **Open** |
| **New project** | Fill *folder*, *code* (for example `15P-DRY`), *name*, *client*, *document language* (default `en`) and press **Create**. The standard 15P folder tree, `project.json` and an empty database are created. Files that already exist are never overwritten |
| **Current user** | A reminder of where the user name comes from |

When you arrive from a project, a link **← Dashboard <code>** at the top brings you back to it.

::: detail
**Rules of the Projects page**

- Each project is served under its own address, `/p/<code>/`, so several can be open in different browser tabs. The server listens on `127.0.0.1` unless you start it with `--host` (a team server: `--host 0.0.0.0 --auth`, see [Team projects](help:team-projects)).
- If you start the server inside a project folder (`openpnid web`), it opens that project. Outside a project folder it opens the Projects page.
- The list of known projects is kept in `projects.json` in the user folder (`~/.config/openpnid` on Linux), **by project code** (a second folder with the same code gets the key `code~folder`).
- A project is created in a folder you name; the page refuses your home folder and `/`.
- Every command that opens a project, in the dashboard or on the command line, refreshes its entry in the list.
:::

::: example
**From an edit to a fresh P&ID**

The project has the feed tank `30010TK001` with the pump and valve. You add the temperature probe and want it on the P&ID.

1. **PFD model** → pick "Feed tank" in *Tagged items* → **Open** → **+ New** → class *instruments › temperature › TT*, name "Tank temperature", **Save**.
2. A banner appears on every page: "Changed since the last load: pfd". Go to the **Dashboard**. The PFD tile says *changed, to be loaded*, and the **P&ID** tile has a red dot (*older than the models: regenerate*) because the PFD file is now newer than the drawing.
3. Press **Load** in the banner. The box on top says "Load PFD model: OK" and "New tags assigned: 30010TT001". The tile is green again.
4. Press **Check**. The result ends with "OK — warnings only". Among the warnings is "1 object(s) made to be mounted are on nothing: 30010TT001": open the tank, press **Mount** on its temperature nozzle and **mount here** on the probe ([Connections](help:connections#mounting)).
5. On the P&ID tile press **Generate** (close the drawing in draw.io first, as it asks), then **Open**. The probe is on the page of unit 30010, joined to the tank; the symbols you moved by hand are where you left them.
:::
