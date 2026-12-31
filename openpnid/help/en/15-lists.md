---
title: Lists and exports
summary: Stream list, utilities, tags, ODS export of the views, interlock lists, Gantt, views as lists, CSV, and which output goes in which folder.
group: Producing
---

Every list of the project is a **report of the database**: stream list, utility list, line list, equipment (tag) list, interlock lists, the whole set of views, the Gantt. They are written as ODF spreadsheets (`.ods`, open them with LibreOffice Calc) or, for the Gantt, as a ProjectLibre file. They are overwritten at every run with a fixed file name, and they are read-only by rule: to correct a list, correct the model and Load, then generate again. The folder `04_lists` carries the same warning in the project's `README.md`.

::: quick
**Dashboard, second row, tile *Lists***

- **Equipment**: the equipment list — every tagged item, and the groups of identical items with their quantity.
- **Datasheets**: one sheet per item to buy, with attributes, nozzles and control data.
- **I/O**: the signals to the PLC, the power connections and the cables.
- **Nozzles**: every nozzle with its size, connection and the line or the object on it.
- **Streams**: the stream list of the balance (also on screen in the output).
- **Utilities**: the utility demand per case and the sizing load.
- **Lines**: the line list (Lines, Cases, Networks, and Taps when the lines have any) ([Piping and lines](help:piping)).
- **C&E**: the cause and effect workbook of the interlocks, without the bubble diagram.
- **Export**: one workbook with every database view.
- **View / export**: the page **Lists** (below), to look at every list in the browser and download it as ODS or CSV.

All are `.ods` files in `04_lists`. Other tiles: *Interlocks* **Generate** (cause and effect workbook + bubble diagram), *Gantt* **Generate** (plan for ProjectLibre). From the command line only: the datasheets as a text document and PDF, and the **RFQ package** of an item (`openpnid datasheets --odt --pdf`, `openpnid rfq --tag …`).

A tile gets a red dot when its files are older than the models it depends on; the buttons load the changed models first. On the tile **Lists** each button has its own dot — green up to date, red older than the models that list is made from (the line list from the PFD and piping models, the stream list from the PFD and the balance, the I/O list from the PFD, control and piping models…), grey not made yet; the text of the tile names the red ones, and **Regenerate the red ones** makes only those, one after the other. Close a list in LibreOffice before you generate it again.
:::

## The page Lists: look at a list, download it as ODS or CSV

The menu **Lists** (or **View / export** on the tile *Lists*) opens one page with every list: equipment, motors, I/O (signal list), nozzles, lines, streams, utilities, tie-ins, safety parameters, cause and effect. Each list is made **at that moment from the database**, from the same sheets as its `.ods` document, so the three ways always show the same rows and columns:

- **View**: the list in the browser, one sheet at a time (tabs for the lists with several sheets, such as the I/O list with IO, Power and Cables). Filter and sort the columns as in every table of the dashboard; its own **CSV** button downloads only the rows you see.
- **ODS**: the whole document, as the button of the tile writes it.
- **CSV**: one file per sheet. A list with one sheet gives one `.csv`; a list with several gives a `.zip` with one `.csv` per sheet (the view of a sheet has a CSV button for that sheet alone). UTF-8 with BOM, separator `;`, decimal point; the first row is the header of the sheet (the title rows above it are left out); a text that begins with `=`, `+`, `-` or `@` gets a leading `'`, so that a spreadsheet does not take it as a formula (numbers, also negative, are written as they are).
- **Export all**: every list in one `.zip`, as ODS or as CSV.

Nothing is written in the project folder and nothing changes in the database: a person who may only read can look and download too, and completed documents stay as they are. The dot beside each list is the state of its file in the folder, as on the tile; to bring those files up to date use the buttons of the tile (**Regenerate the red ones**). The page also links the files of the datasheets and of the RFQ packages.

From the command line, `--csv` next to `--ods` writes the CSV of every sheet beside the `.ods`: `openpnid io --ods --csv`.

## Which output goes where

| Output | Dashboard | Command | File |
|---|---|---|---|
| Stream list | *Lists* › **Streams** | `streams [--case CODE] [--ods]` | `04_lists/stream_list/<code>-STR-001.ods` |
| Utility list | *Lists* › **Utilities** | `utilities [--detail] [--ods]` | `04_lists/utility_list/<code>-UTL-001.ods` |
| Line list | *Lists* › **Lines** | `lines [--ods] [--network N]` | `04_lists/line_list/<code>-LL-001.ods` |
| Equipment list | *Lists* › **Equipment** | `tags [--attrs] [--deleted] [--fittings] [--ods]` | `04_lists/equipment_list/<code>-EL-001.ods` (tees and reducers left out unless `--fittings`) |
| Datasheets by group | *Lists* › **Datasheets** | `datasheets [--tag TAG…]` | `04_lists/datasheets/<code>-DS-001.ods` (a selection: `<code>-DS-<tags>.ods`) |
| Nozzle list | *Lists* › **Nozzles** | `nozzles [--ods] [--tag TAG…]` | `04_lists/nozzle_list/<code>-NL-001.ods` |
| Tie-in list | *Lists* › **Tie-ins** | `tieins [--ods]` | `04_lists/tie_ins/<code>-TI-001.ods` |
| Safety parameters | *Lists* › **Safety** | `safety [--ods]` | `04_lists/safety/<code>-SP-001.ods` |
| Datasheets as text / PDF | — | `datasheets --odt [--pdf]` | `04_lists/datasheets/<code>-DS-001.odt` (+ `.pdf` with LibreOffice) |
| RFQ package of a group | *Lists* › **RFQ** (every group) | `rfq --tag TAG… \| --all [--no-pdf]` | `05_procurement/rfq/<code>-RFQ-<tag>/` (datasheet .odt/.ods/.pdf, nozzle list, P&ID pages, README) |
| Motor list | *Lists* › **Motors** | `motors [--ods]` | `04_lists/motor_list/<code>-ML-001.ods` (sheets Motors, Drives) |
| The lists older than their models | *Lists* › **Regenerate the red ones** | `lists [--all]` | each list in its folder, as its own button writes it, the cause and effect workbook included (`--all`: every list; the operation `lists_update` for an assistant); the RFQ packages and the export of the views are not included, and the end of the output says so |
| A list as CSV | page **Lists** › **CSV** | the command of the list with `--csv` | beside its `.ods`: `<code>-IO-001-IO.csv`, one per sheet |
| Items **from** a spreadsheet | tab Project › **Import items** | `import-items FILE [--create] [--existing overwrite\|skip] [--preview]` | into the PFD model ([below](#import-items-from-a-spreadsheet)) |
| I/O list, power list, cable list | *Lists* › **I/O** | `io [--ods]` | `04_lists/io_list/<code>-IO-001.ods` (sheets IO, Power, Cables) |
| All database views | *Lists* › **Export** | `export` | `04_lists/db_export/<code>-DB-001.ods` |
| Interlock list, cause and effect | *Lists* › **C&E**, or *Interlocks* › **Generate** | `interlocks --ods` | `04_lists/interlock_list/<code>-CE-001.ods` |
| Interlock bubble diagram | same button | `interlocks --drawio` | `03_schematics/ctrl/<code>-IL-001.drawio` (see [Drawings](help:drawings)) |
| Gantt | *Gantt* › **Generate** | `gantt [--start YYYY-MM-DD]` | `00_management/gantt/<code>-PDP-gantt.xml` |

`<code>` is the project code. The dashboard buttons run exactly these commands; the buttons for the equipment list, the I/O list, the nozzle list, the tie-in list, the stream list and the utilities always add `--ods` (the utilities with `--detail`), and the *Interlocks* button adds both `--ods` and `--drawio`. The folders are the names `equipment_list`, `io_list`, `nozzle_list`, `tie_ins`, `rfq`, `stream_list`, `utility_list`, `line_list`, `db_export`, `interlock_list`, `gantt` in `project.json` (see [Files and folders](help:ref-files)).

### Existing objects in the lists

Equipment, items and lines marked **existing** (already on site, field *scope*: [PFD model](help:pfd-model#existing-equipment)) are not bought again:

- **Out of the purchase**: the equipment list (sheets Items and Groups: quantities count only new objects; a new copy of an existing master is a group of its own), the motor list, the line list (and its cases), the nozzle list, the datasheets and the RFQ packages (`rfq --all` skips them). Each of the four lists gets a sheet **Existing** with what was left out, so nothing disappears without a trace.
- **Asked on purpose**: a datasheet or an RFQ for an existing tag is refused with a message; `datasheets --existing` and `rfq --existing` make it anyway.
- **Still there, with a column Scope**: the I/O list (sheets IO and Power), the utility list (an existing equipment still consumes), the interlock list (scope of the target). The database export has the view `v_scope`. The stream list does not change (a stream has no scope), nor the cause and effect matrix.

The views `v_sub_equipment`, `v_attr` and `v_component`, the **Download CSV** of the Tree page or the view export give what the lists above do not.

The texts of the spreadsheets (headers, sheet names, notes) are in the **document language** of the project (`project.language` in `project.json`, see [Languages](help:languages)); the codes and your own names are not translated.

## Stream list

`openpnid streams` prints, for each operating case, a table with one row per PFD stream: number, name, from, to, and a column per recorded property, then one column `x_<SUBSTANCE>` per substance with the mass fraction. A value that is an assumption is marked `*`. `--case NOM` restricts it to one case; `--ods` also writes the file.

In the spreadsheet there is **one sheet per operating case** (named with the case code), with the unit of every property in its header and the assumptions in orange. The last sheet, **Closure**, gives for every equipment and case the mass in, the mass out, the difference in kg/h and in %, and how many of its streams have a recorded flow. Nothing is computed by the toolchain: the values are the ones you recorded in the [Balance](help:balance); the closure is a check, not a calculation.

Without recorded values you get `No recorded values — load a balance model (balance_model.json, level BAL)`; without PFD streams, `No PFD streams — load a PFD model first`.

## Utility list

`utilities` prints, for each utility, the demand per operating case and the **sizing** value, which is the maximum over the cases with the case that gives it, with no margin added. A negative value is a production. `--detail` lists the consumers under each utility and marks the assumptions.

The `.ods` has a **Sizing** sheet (one row per utility, the total per case and the maximum) and **one sheet per case** (every equipment against every utility, with totals). The totals and the maximum are spreadsheet formulas that read the case sheets, so if you correct a consumption by hand in the sheet the sizing follows; the next generation overwrites the sheet anyway.

## Line list

`lines` prints one row per line: number, network, service, DN, class, from, to, the mass flow, temperature and pressure of the master case, and the speaking name; `--ods` writes the workbook (Lines, Cases, Networks and **Taps** when the lines have taps), `--network N` keeps one network. What the columns mean, where the values come from and how the suggested ones are marked: [Piping and lines](help:piping#the-line-list).

## Equipment list

`openpnid tags` prints one line per tagged item: the 15P tag, the client tag in brackets if there is one, the name, the equipment (`#id name`), the model, for objects of a typical `[TYPICAL.role]`, for a copy `= <master>` and for a master `×n (<tags of its copies>)` ([same as](help:pfd-model)). `--attrs` adds the attributes (a `?` marks a value still *proposed*, a `~` a *wip* one; ranged values show target, min and max in brackets) and the components. `--deleted` includes the retired tags, marked `[DELETED]`; `--fittings` includes the tees and reducers, which are left out by default (they are connection points of the lines, not items to buy).

`tags --ods` (the dashboard button *Lists* › **Equipment**) writes `04_lists/equipment_list/<code>-EL-001.ods` (the sheet *Items* has the column **Mounted on**: the nozzle or the tap of a line that carries the item) with two sheets:

- **Items** — one row per tagged item: tag, client tag, class, name, service, unit, equipment, maker/model, **Same as** (`= <master>` on a copy), **Qty** (on a master: the size of its group, 1 on a standalone item, empty on a copy), the tags of the group, optional.
- **Accessories** (when the project has caps) — the caps, plugs and blind flanges that close the free nozzles and taps, never in the other sheets: tag, type, what it closes (`30010TK001:N21`, `L0012:T3`), equipment, unit, DN, rating, connection (the cap's own, else the mating one of the nozzle), material, seal.
- **Groups** — one row per **item to buy**: a master with its same-as copies, or a standalone item. Quantity, master tag, class, name, service, equipment, maker/model, every tag of the group, how many copies follow the master's control rows (*linked*), and the **attributes of the master** one per line (`key = value uom`, `?` proposed, `~` wip). Sorted by class, then tag: a row is what a datasheet or a request for quotation describes once, with its quantity.

Objects of a typical are listed per instance, not grouped: a typical is a template for equipment that repeat, *same as* is the identity of two items wherever they are. The same data are in the views `v_equipment_group` (one row per group) and `v_same_as` (the groups with copies only).

## Datasheets by group

`openpnid datasheets` (the dashboard button *Lists* › **Datasheets**) writes `04_lists/datasheets/<code>-DS-001.ods`: A4 portrait with the **letterhead of the project**: the contacts of its title block in the page header, its company and the page number in the footer (Dashboard › tab **Settings** › *Sheets and title block*; empty until you write them there — a project of older versions keeps the 15P texts it always had; `letterhead` in `project.json` replaces both, below), a sheet **Index** and **one sheet per item to buy** — a master with its same-as copies, or a standalone item; the functional fittings TEE and RED are left out. The sheet is named by the master tag and holds:

- the project block (code, name, client, revision, date) and the title `DATASHEET — <class> — <tag>` with `×n` when the item has copies;
- **identification**: tag and the tags of the copies, quantity, client tag, class, name, service, equipment, unit, maker / model, optional, and for an object of a typical its `TYPICAL.role`;
- **attributes** of the master: value, uom, status (proposed values in orange), target / min / max, source;
- **components**: nozzles, shaft, connections, internals, with their attributes;
- **control**: the setpoints, alarms and thresholds of the master per state (a linked copy follows them).

`--tag 30010TT001 30040PU001` writes only those groups (a copy's tag selects its group) to `<code>-DS-<tags>.ods`. Objects of a typical get one sheet per instance. The datasheet is generated from the database, so Load first; it is the document to attach to a request for quotation, one row of the sheet *Groups* of the equipment list made whole.

## I/O list, power list, cable list

`openpnid io --ods` (the dashboard button *Lists* › **I/O**) writes `04_lists/io_list/<code>-IO-001.ods` from the **connections** of the control model ([Connections](help:connections)):

- sheet **IO**: every signal connected to a system — tag, item, class, component, **AI / AO / DI / DO** (from the component direction and the type: `contact`, `digital`, `24 V` make it digital; a connection made without a type gets it from the channel: AI / AO `4-20mA`, DI / DO `24 VDC`), signal type, PLC, channel, **panel** and **junction box** (the attributes `control_panel` and `junction_box` of the item), number of alarms of the item, cable, unit, note. An instrument whose signal is not connected yet but has `io_type` (*analog input*, *analog output*, *digital input*, *digital output*) or `io_channel` written on it is listed too, with the note *signal not connected yet in the control model*; the channel of a connection wins over `io_channel`;
- sheet **Power**: every electrical connection — consumer, component, type, board and feeder (or the item that feeds it: a VSD its motor, also when that cable is not connected yet), kW and V from the attributes `power` or `power_rated` / `voltage`, cable;
- sheet **Cables**: one row per connection with its cable number first; a connection without a number is still to number (give it in the row's form).

Without `--ods` the command prints the same. The list reads the database: Load the control model after connecting. Check names the outputs of the loops and the targets of the interlocks that nothing commands — no `control_signal` on them nor on the motor or drive that moves them — since their output would be missing from the list; a motor started direct on line takes the component `control_signal` (its start command, a DO), a motor driven by a VSD is fed by it.

## Import items from a spreadsheet

An equipment list made elsewhere — in Excel, in LibreOffice, from a client — comes into the project once, through the page **Import** (button **Import items** on the tab Project) or `openpnid import-items FILE`. **.csv** (with `,` or `;`), **.ods** and **.xlsx** are read without anything to install (an old `.xls`: save it as `.xlsx` or `.ods` first); the first sheet, or the one named.

| Column (any order; Italian names too) | |
|---|---|
| `cell`, `unit`, `equipment`, `class`, `name` | **required**: the hierarchy of the project — `30`, `010` (or `30010` in the unit column), the name of the equipment, a class of the catalog (`PU`, `TK`, `MO`…), the name of the item |
| `tag` / `client tag` | the client tag (a 15P tag written there is never taken: the tags are given by the Load) |
| `service` | the service of the item |
| any attribute of the catalog, by its key | `design_pressure [bar(g)]`, `power_rated (kW)`: the unit of measure in the header, or in the cell (`5,5 kW`, decimal comma accepted); converted when the catalog wants another one (W → kW, kPa → bar, l/h → m3/h…); a text of the options as written |

**Download the template (CSV)** gives the columns and three example rows (`openpnid import-items --template FOLDER`).

1. Write the path of the file and press **Preview**: nothing is written yet.
2. **Missing hierarchy**: the cells, units and equipment the sheet names and the project has not are listed; tick **create them**, or correct the sheet.
3. **Items already in the project** (same unit, equipment, class and name): *reimport and overwrite, or skip?* — for each one, and **apply to all the others** for the rest. Overwrite: the values of the sheet replace those of the item (also those confirmed: they come back as *proposed*); the values the sheet does not have stay.
4. The preview says what will be done (`3 new item(s), 1 overwritten, 0 skipped, 2 row(s) left out`) and every note: a row without the hierarchy (`row 5: cell '3' and unit '010': two and three digits`), a class not in the catalog, a value that cannot be read (`'3 hp': hp cannot be turned into kW`), a column that is no attribute — each left out, never guessed. **Import** writes it, and the PFD model is loaded once.

Every value comes in **proposed**; the new items get the required components of their class (nozzles, shaft, signals), as when they are made in the dashboard. Motor–machine links, typicals, lines and mounting are made afterwards in the dashboard. The operation `items_import` does the same for an AI (`confirm_hierarchy` and `choose` say what to ask the user).

## Motor list

`openpnid motors --ods` (*Lists* › **Motors**) writes `04_lists/motor_list/<code>-ML-001.ods`, the package for the electrical engineering: sheet **Motors**, one row per motor (`MO`) with the machine it drives, its drive, **what feeds it** (the board and feeder; with a drive, the drive), the unit, power, voltage, frequency, poles, speed, starting, efficiency class, protection, ATEX marking and supply; sheet **Drives**, one row per variable speed drive (`VSD`) with the motor it drives, the board and feeder it is on, power, voltage, current, control mode, braking, fieldbus, safe torque off and supply. The values are the attributes of the items ([PFD model](help:pfd-model)); one not yet confirmed says *(proposed)* or *(work in progress)*. Marked *completed* in the tab Workflow, the list turns red when a motor changes ([Dashboard](help:dashboard#completed-phases-and-documents)).

## Nozzle list

`openpnid nozzles --ods` (*Lists* › **Nozzles**) writes `04_lists/nozzle_list/<code>-NL-001.ods`: one row per nozzle of an active tagged item (tees and reducers left out) with role, direction, service, size, rating, connection, facing, position, elevation, orientation, blind, material, and the **line** it is on with its service, DN and the **other end** (from the piping model). A nozzle without a line is still to connect ([Connections](help:connections)). Two more columns: **Carries**, the object mounted on the nozzle (the transmitter in the thermowell, the valve on the drain), and **Mounted on**, on the connection of a mounted object, the nozzle or the tap of a line (`L0012:T1`) that carries it ([PFD model](help:pfd-model#mounted-objects)). `--tag 30040PU001 …` restricts to those items and writes `<code>-NL-<tags>.ods`. The view behind it is `v_nozzle_list`.

## Safety parameters

`openpnid safety --ods` (*Lists* › **Safety**) writes `04_lists/safety/<code>-SP-001.ods`: every value marked as a safety requirement, with its reference, who and when and the changes since, and every value of a key the catalog calls a safety parameter, not marked yet. See [Safety parameters](help:safety-parameters).

## Tie-in list

`openpnid tieins --ods` (*Lists* › **Tie-ins**) writes `04_lists/tie_ins/<code>-TI-001.ods`: one row per port of every instance of a [typical](help:typicals#ports) — the instance and its unit, the typical, the port with its name, direction and kind, the service and DN proposed on the port, what joins it **inside the typical** (the line of the typical by its number in the typical, `L7 LS DN25`, or a connection) and **outside** (the line of the plant, `0036 LS DN25`, or the connection, `PLC-01:AI07 (4-20 mA)`); *open* where nothing does. It is the list for whoever mounts the skid in the field and makes the connections to the plant. Without `--ods` the rows are printed.

## Datasheets as a text document, and the RFQ package

`datasheets --odt` also writes `<code>-DS-001.odt`: the same content as the spreadsheet — index, then one chapter per item to buy on a new page with identification, attributes, components and control — as a LibreOffice Writer document on A4 portrait with the same header and footer. When the project has a **letterhead image**, it fills the first page of every chapter: in `project.json`

```json
"letterhead": {"background": "01_documents/letterhead.png", "header": "www.example.com – +1 555 0100", "footer": "ACME Engineering – Main Street 1"}
```

(`background` is a PNG of the whole A4 page, relative to the project folder; `header` and `footer`, when given, replace the texts taken from the title block, in the spreadsheet too). `--pdf` converts the .odt to PDF with LibreOffice (`soffice --headless`; found on the PATH, or in the default install folder on Windows and macOS) — without LibreOffice the .odt is written and the message says so.

`openpnid rfq --tag 30040PU001` (or `--all`: one package for every group of items to buy, loops and PLC functions left out — the button **RFQ** of the tile *Lists*) writes the **request-for-quotation package** of the group that tag belongs to (master or copy), in `05_procurement/rfq/<code>-RFQ-<master>/`: the datasheet as .odt, .ods and .pdf (when LibreOffice is installed), the nozzle list of the items of the group, the P&ID pages (SVG) of their units and of their typical when they were exported (`pid --svg`), and a `README.md` with the scope (class, quantity, tags, service, reference model), the list of documents, the lines and the signal / power connections of the items, and what to quote. `--no-pdf` skips LibreOffice. Several tags make several packages. Regenerate the package after a change: the model files are the source.

## The views as lists

A **view** (`v_…`) is a ready-made table of the database with the joins done. The top bar **Views** lists all of them with a one-line description and the number of rows; click a name to open it. From the command line, `openpnid views` lists them with their columns and `openpnid view v_alarm_matrix` prints one. The commonly used ones:

| Need | View |
|---|---|
| Every item of the plant | `v_tree`, `v_sub_equipment` |
| Nozzle schedule | `v_nozzle` (one row per nozzle, attributes as columns) |
| Alarms, setpoints, thresholds | `v_alarm_matrix`, `v_alarm`, `v_setpoint`, `v_threshold` |
| Control loops | `v_loop` |
| Interlocks | `v_interlock`, `v_interlock_term`, `v_cause_effect` |
| Streams and recorded values | `v_stream`, `v_stream_value`, `v_stream_composition`, `v_mass_closure` |
| Team | `v_user`, `v_rasci` |
| What is still missing | `v_setpoint_missing`, `v_alarm_missing`, `v_loop_missing`, `v_interlock_missing` |

All of them are described in [Views](help:ref-views). **Export** writes them all to one workbook: a sheet `Index` (view, content, rows) and one sheet per view, with the note *Database export — schema … READ ONLY: edit the model files, not this spreadsheet.*

## CSV from the tables

Every table of the dashboard (views, model lists, the Tree) has a toolbar above it: a filter box, the number of rows shown, **reset**, **CSV**. A second row under the headers has one filter box per column. Click a header to sort (again to reverse, a third click removes the sort; Shift + click adds a second key); drag the edge of a header to resize, double-click to restore the width. Widths, sort and filters are remembered per table in your browser; **reset** clears them.

| Filter | Shows the rows where the cell… |
|---|---|
| `text` | contains the text (any case) |
| `!text` | does not contain it |
| `=text` | is exactly the text |
| `>5`, `>=5`, `<5`, `<=5` | is a number in that relation |
| `10..20` | is a number from 10 to 20 |

The column filters and the global box are combined (AND). **CSV** downloads exactly the rows you see, filtered and sorted: separator `;`, UTF-8 with a byte-order mark, so LibreOffice and Excel open it with the accents right. The file is named after the table (a view page gives `v.csv`). The Tree page has its own **Download CSV**: one row per node (cell, unit, equipment, tagged item, component) with the behaviour and the number of setpoints, alarms, thresholds and loops, named `<code>-tree.csv`.

## Interlock lists

`interlocks` with no option prints each unit and its interlocks (`code`, kind, target, logic). `--ods` writes the workbook with three sheets: **Interlocks** (one row per interlock: code, unit, target, kind, safe state, reset, delay, logic, description), **Cause-effect** (the matrix of causes against interlocks, each cell a kind letter P, I, T or A, with `N` for a negated term and `or<group>` for terms of an OR) and **Truth** (the truth table of every interlock with at most 8 terms, result 1 = the target may run). `--drawio` writes the bubble diagram. How to define interlocks and read the notation is in [Interlocks](help:interlocks). Without any interlock: `No interlocks — add an 'interlocks' section to the control model (ctrl_model.json) and load it`.

## Gantt

`openpnid gantt --start 2027-01-11` writes `00_management/gantt/<code>-PDP-gantt.xml`, the Project Delivery Process of the project. It reads the PDP template (phases, deliverables with a completion target per phase, dependencies) and the working days per deliverable and phase. Open it in **ProjectLibre**: *File > Open*, file type *Microsoft Project XML*, then save it as a `.pod`. Do not edit the XML; regenerate it.

- **Start date**: `--start`, else `project.start` in `project.json`, else today. Work days are Monday to Friday, 8 hours.
- **Structure**: phase > category > deliverable (with its target %), and a gate milestone closing each phase. The template gives targets for the phases 1, 2A, 2B and 3. Nothing of phase *n+1* starts before gate *n*.
- **Durations**: from `openpnid/pdp/pdp_durations.json`. To override them for one project, put a file with the same structure (`default`, `by_phase`, `by_deliverable`) in `00_management/gantt/pdp_durations.json`.
- **Resources**: every active user of the [team model](help:team-projects) becomes a resource; the users with the role **R** (Responsible) on a deliverable are assigned to its tasks.

::: detail
**Freshness of the tiles.** Each tile compares the oldest of its output files with the newest of the model files it depends on: *Lists* (all `.ods` under `04_lists`) with the PFD and balance models; *Interlocks* (the `.drawio` in the ctrl folder) with PFD and control; *Gantt* (the `.xml`) with the team model. It compares file times, not what was loaded, so saving a model in the dashboard makes the tiles orange before you Load. Orange means *regenerate*; it does not say that anything is wrong.

**Spreadsheet layout.** A4 landscape, 1.5 cm margins, fit to one page wide, the sheet name in the header and, in the footer, the company of the title block (Settings › *Sheets and title block*) and the page number. Numbers are numbers (not text), assumptions are orange.

**What `--ods` adds.** Without it, `streams` and `utilities` only print; the dashboard buttons always write the file as well.
:::

::: example
**Lists of the 30010 "Feed" / 30020 "Evaporation" project**

1. The balance has the case `NOM` with four PFD streams (11 raw material to the feed tank, 12 feed to the evaporator, 13 product, 14 vapour) and a steam consumption of 75 kg/h on the evaporator. Press **Streams**. The *Last action* box shows:

   `11  Raw material to feed tank  BL-RAW  #1 Feed tank  100  20  0.600  0.400` and, at the end, `Written: 04_lists/stream_list/15P-DRY-STR-001.ods`.

   Open it: sheets `NOM` and `Closure`; the temperatures of streams 12 to 14 are orange, they are assumptions.
2. Press **Utilities**: `STEAM  kg/h  75.0  75.0  NOM`, with the consumer `#2 30020 Evaporator (assumption)` below. The file is `04_lists/utility_list/15P-DRY-UTL-001.ods`, sheets `Sizing` and `NOM`.
3. Press **Export**: `04_lists/db_export/15P-DRY-DB-001.ods`, a sheet `Index` plus one sheet per view.
4. In the **Views** page open `v_alarm_matrix` and type `30010TT` in the filter box of the `tag15p` column: only the temperature probe is left, with H 70.0 and HH 80.0 in °C. Press **CSV** to take the rows away.
5. Press **Generate** on the *Gantt* tile. With `"start": "2027-01-11"` under `project` in `project.json` the last action shows `Written: 00_management/gantt/15P-DRY-PDP-gantt.xml — 143 tasks, 2027-01-11 -> 2027-08-10` (the end date depends on the durations file). Open the file in ProjectLibre.
:::
