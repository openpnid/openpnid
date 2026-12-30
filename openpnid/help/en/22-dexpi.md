---
title: DEXPI
summary: Exchange intelligent P&IDs with other tools: export the project as DEXPI (Proteus XML, or DEXPI 2.0.1), one file per P&ID sheet, and import a DEXPI file from another tool — DEXPI 1.3 Proteus or DEXPI 2.0.1 — as a proposal for the model files.
group: Producing
---

**DEXPI** is the standard way P&ID tools exchange *intelligent* P&IDs — not a picture, but the equipment with its nozzles, the pipes from nozzle to nozzle with their valves, the instruments and their signals. Most engineering tools read and write it in the **Proteus XML** form (Comos, SmartPlant P&ID, AVEVA, P&ID Toolbox, pyDEXPI…). OpenPnID writes DEXPI 1.3 in Proteus Schema 4.1.1, and reads it back; it also **reads DEXPI 2.0.1**, the XML of the new DEXPI model (`<Model>` with the classes of `data.dexpi.org/models/2.0.1`), as written for example by AI-PID-Generator — so a P&ID drawn by such a tool can become an OpenPnID project — and **writes DEXPI 2.0.1** too, beside the Proteus files ([below](#write-dexpi-2-0-1)).

::: quick
**Send a P&ID to another tool**

1. Generate the P&ID (*P&ID* › **Generate**): the positions of the objects come from it.
2. *P&ID* › **DEXPI**, or the **DEXPI** page › **Export DEXPI**: one file per sheet in `03_schematics/dexpi/` (`15P-DRY-30010.dexpi.xml`, `15P-DRY-30020-EVAP_STAGE-1.dexpi.xml`…). **Whole plant in one file** writes `15P-DRY-PLANT.dexpi.xml`.
3. Send the files. The other tool shows the equipment, the lines and the bubbles with their tags; the OpenPnID data it has no place for travels along in an attribute set it ignores.
:::

## What is exported

| OpenPnID | DEXPI (Proteus) |
|---|---|
| A tagged item that is not in-line and not an instrument | `Equipment` with the DEXPI class of `openpnid/dexpi_map.json` (`PU` → `CentrifugalPump`, or `RotaryPump` when its `type` says *gear*, *lobe*…), the tag as `TagName`, position from the P&ID |
| Its nozzles | `Nozzle` children, `SubTagName` = `N1`, `N2`…, a process node with the DN of the nozzle `size` |
| A line of the piping model | a `PipingNetworkSystem` (`LineNumber` = the 4-digit number, `FluidCode` = the service, nominal diameter, piping class) with one `PipingNetworkSegment`: the valves and in-line objects as `PipingComponent`s in flow order, a `Connection` from nozzle to nozzle |
| A tee, a reducer | `PipeTee` / `PipeReducer` inside the segment that runs through it; the branch starts from its node 3 |
| A tap of a line, a mounted object | The taps of a line are listed in `OpenPnIDTaps` of its segment (`T2 instrument 30010PT001; T1 drain 30010HV002 after 30010HV001`). A valve or a cap mounted on a tap is a `PipingComponent` in a **branch segment** of the same `PipingNetworkSystem` (`SegmentNumber` = the tap, `OpenPnIDTap` = `L0012:T1`), with a `Connection` that ends at it. Every mounted object carries `OpenPnIDMountedOn` (`30010TK001:N7` or `L0012:T1`); an instrument stays a `ProcessInstrumentationFunction`. DEXPI has no item for the tap itself |
| A battery limit, an end on another sheet | a `PipeOffPageConnector` (*FlowIn* for a source, *FlowOut* for a destination) that names the other end |
| An instrument, a loop | a `ProcessInstrumentationFunction` (category = first letter, functions = the others: `TT` → `T` + `T`, `TIC` → `T` + `IC`), a `ProcessSignalGeneratingFunction` for transmitters and elements; the loop as `InstrumentationLoopFunction` with a signal from the measurement to the controller, and an `ActuatingSystem` for each control valve it moves |
| Project data | `MetaData`: drawing name and number, project, revision, client |

Everything DEXPI has no attribute for — class code, name, service, every attribute with its unit, the same-as master, the typical role, the PLC channels of the signals, the line's fluid and design data — goes into a second attribute set, `OpenPnIDAttributes`. Other tools ignore it; the OpenPnID import reads it back, so an export imported into another OpenPnID project keeps its classes and data.

`openpnid dexpi` checks every file it writes: unique ids, every reference resolves, connection points consistent; a problem is printed and the command ends with an error. There is no XSD of Proteus 4.1 in the program; to read the files with an independent DEXPI library, install pyDEXPI (`pip install pydexpi`) and load them with its `ProteusSerializer`.

## Write DEXPI 2.0.1

The **DEXPI** page › **Export DEXPI 2.0** (one file per sheet) or **DEXPI 2.0, whole plant**; on the command line `openpnid dexpi --format 2.0` (with `--plant` for one file). The files go in the same folder as the Proteus ones, ending in `.dexpi2.xml` (`15P-DRY-PID-001.dexpi2.xml`, `15P-DRY-PLANT.dexpi2.xml`): the two formats live side by side.

| OpenPnID | DEXPI 2.0.1 |
|---|---|
| The file itself | the `EngineeringModel` with the four data DEXPI 2.0.1 requires: `ExportDateTime` (the time of the export, with its zone: it changes at every export), `OriginatingSystemName` = OpenPnID, `OriginatingSystemVendorName` = 15P Solutions, `OriginatingSystemVersion` = the version of the program |
| A tagged item that is not in-line and not an instrument | a `TaggedPlantItem` of the class of `dexpi_map.json` (`Plant/ProcessEquipment.CentrifugalPump`…), `TagName` = the tag, `EquipmentDescription` = the name; its nozzles as `ProcessNozzle` (`SubTagName` = `N1`…) |
| A line | a `PipingNetworkSystem` (`LineNumber` = the 4-digit number, `FluidCode` = the service, `NominalDiameterRepresentation` = `DN50`, `PipingClassCode`) with one segment: its in-line objects as `Items` (`PipingComponentNumber` = the tag) and the `Pipe`s from end to end in flow order |
| A tee, a reducer | an `Item` of the first line that reaches it; the other lines end on its nodes |
| A battery limit, an end on another sheet | a `FlowInPipeOffPageConnector` / `FlowOutPipeOffPageConnector` whose `PipeConnectorDescription` names the other end |
| An actuated valve (XV, FV, TV, PV, LV) | its body (`GlobeValve`, `BallValve`… from `valve_type`) with an `ActuatingSystem`: `ActuatingSystemNumber` = the tag, `FailAction` from `fail_position` |
| An instrument, a loop | a `ProcessInstrumentationFunction` (category, functions, number = the tag; a `ProcessSignalGeneratingFunction` for transmitters and elements; an `ActuatingFunction` for each valve a controller moves) and an `InstrumentationLoopFunction` with the measurement and the controller |

Not written in DEXPI 2.0.1: the positions and the graphics, the signal lines, the interlocks, the taps of a line and what is mounted on them, the OpenPnID data with no DEXPI property (attributes with units, roles, same-as — the Proteus export carries them). `openpnid dexpi --format 2.0` checks every file (ids and model name of letters, digits and `_`, unique ids, descriptions with their language, every reference resolves, every pipe has its two ends, the four data of the file once each); there is no XSD of DEXPI 2.0.1 in the program. pyDEXPI 2.3 (`pip install pydexpi`) loads the files without errors. A class DEXPI 2.0 does not have is written with a general one (`ProcessEquipment`, `PipeFitting`); the import of this page reads the class back from the letters of the tag, so a file written so comes back with the same equipment, valves, instruments and lines.

## Import a DEXPI file

On the **DEXPI** page type the path of a DEXPI file and press **Read**: the page lists what it found — equipment with their nozzles, valves and fittings, instruments, lines — mapped to OpenPnID classes, and **notes** for what it does not take. Nothing is written yet. Choose the **unit** and press **Import into the model files**:

- each DEXPI equipment becomes an equipment of the unit with one tagged item (the DEXPI tag is kept as the client tag), its nozzles as components with their DN;
- the valves, tees, reducers and instruments go into one equipment *… — piping and instruments*;
- an off-page connector becomes a battery limit `BL-DX1`, `BL-DX2`… in the BFD model (a battery limit of an OpenPnID export keeps its code);
- the BFD and PFD models are loaded (the new tags), then the lines are written into the piping model on the new tags: **Load the piping model** to number them.

On the command line: `openpnid dexpi --import FILE` (the proposal), `openpnid dexpi --import FILE --apply --unit 30050`.

**Through the operations** (an AI, a script, a plugin): `dexpi_import` with `file` (a DEXPI file inside the project folder — an AI reads nothing outside it) and `unit` does the same — with `preview` it only says what it would add; otherwise it writes, loads the BFD and PFD models, writes **and loads** the lines. Every attribute value it brings is **proposed** with the source `assumption`, whoever runs it: a reading is never a decision, a person confirms the values on the form of each object. Each file it saves carries the name of who ran it.

## Import from a file (a PDF, an image)

A drawing that is not DEXPI is read by an **importer**: a [plugin](help:plugins) that reads a PDF, an image or the file of another tool and writes what it finds as DEXPI 2.0.1. The page [Import from a file](page:/import-file) (linked from the page DEXPI) lists the importers of the active plugins: choose one, type the path of the file on this computer — or choose it with **or upload it** (the browser sends a copy, kept in `01_documents/imports` of the project with the date in front of its name, and read from there: the way when the dashboard runs on another computer of the network) — and the unit, press **Read** — the importer reads the file and the page shows what would be added, nothing of the project changes — then **Import into the model files**, as above, every value proposed. The reading of the plugin stays in `plugins/<name>/` of the project. An AI uses the operations `importers` and `file_import` (preview first).

| You see | What to do |
|---|---|
| `No active plugin offers an importer on this computer` | install a plugin that reads your kind of drawing and activate it in Settings › Plugins; a DEXPI file is read on the page DEXPI |
| `…: an AI or a plugin reads only files inside the project folder — copy the file there first` | copy the drawing into the project folder (any subfolder), then ask again |
| `… is not a DEXPI file this program reads (1.3 Proteus or 2.0.1): …` | the file (or the reading of the importer) is not DEXPI: open it, or tell the author of the plugin |
| `the importer … of the plugin … reads .pdf, not .png` | choose a file of the kind the importer reads, or another importer |
| `the importer … of the plugin … failed: …` / `… gave no reading inside its folder plugins/…/` | the plugin broke or wrote nowhere: the message is its error; tell its author |
| `the plugin … offers no importer … (or it is not active on this computer)` | check the name with the operation `importers`, or activate the plugin |
| `unit … is not in the BFD model: add it there first` | add the unit in the BFD model, then import |

**A DEXPI 2.0.1 file** is recognised by itself (its root and the address of the DEXPI model it imports) and goes the same way, with these differences:

- the equipment are the *TaggedPlantItems*: the `TagName` becomes the client tag (`P-001`), the `EquipmentDescription` up to its first `;` the name, the nozzles keep their `SubTagName` (`suction`, `N1`) and take the DN of the line that reaches them;
- a valve of an *ActuatingSystem* takes the letters of its number as class (`FV-101` → FV; others XV) and its *FailAction* as `fail_position`; the body (*BallValve*, *GlobeValve*…) becomes `valve_type`;
- the DN is read from `NominalDiameterRepresentation` (`2"` → 50, `DN50` → 50), with the pipe class, the fluid code and the line number (kept as the client line number);
- flanges, line blinds and spec breaks are passed through; a **pair of off-page connectors** that reference each other (two sheets of the same file) is one line, not two battery limits;
- a pipe **open at one end** (a vent to the atmosphere, a drain to a hub, a hose) ends at a battery limit of its own `BL-DX…`: give it its service;
- the **loops and the interlocks** are listed in the notes with what they join (`loop F-101: FT-101, FIC-101 → FV-101`, `interlock I-101: LSLL-102 → …`): the bubbles come in, the wiring is done in the PFD and control models.

Not taken from a DEXPI 2.0.1 file: a safety valve in the pipe (in OpenPnID it sits on a nozzle), a valve at the end of a vent or a drain closed by a cap (the valve comes in, not connected: mount it), instruments whose letters have no class (a vibration switch `VSHH`), equipment classes OpenPnID does not have (a steam generator, a stack: `PK` with a note).

**What the import does not take** (listed in the notes): graphics; loops and actuating systems as such (the bubbles come in, the loop wiring is redone in the PFD model); a segment with a free end; a line that ends at a valve or at a blind flange (OpenPnID ends lines at nozzles, tees, reducers and battery limits); a line with a safety valve in the pipe (in OpenPnID a PSV sits on a nozzle); fluid codes and piping classes the project does not have (kept as text in the line's note); a DEXPI class without an OpenPnID class becomes `PK` (equipment) or `HV` (valve) with a note — change the class after the import.

::: detail
**How the lines are rebuilt.** A DEXPI segment runs in the drawing direction from its `FromID` through the components it contains to its `ToID`; a component that is the `ToID` and lies inside the segment is passed through. OpenPnID joins the segments into a graph — a valve is a point in the line, each node of a tee or reducer is an end — and takes the paths between two ends through valves as lines. The direction comes from the flow: the `FlowIn` node of a fitting and a *FlowOut* connector are where a line arrives.

**Classes.** `openpnid/dexpi_map.json` maps both ways: the export uses `equipment` / `piping` (with the variants), the import their reverse plus a few synonyms (`Vessel`, `ProcessColumn` → `TK`, `GlobeValve` → `HV`…). Edit the file to change a mapping; it is part of the program.

**DEXPI 2.0.1, tested with** the four example outputs of AI-PID-Generator (a hold tank, a column, a cooling tower, a package boiler): every equipment of their models is found, the instruments but one vibration switch, the loops all listed, and 5 of 5, 12 of 13, 24 of 27 and 40 of 43 of their line numbers come in as lines (the rest end in a safety valve in the pipe). The reader is `openpnid/dexpi2_import.py`; it produces the same proposal as the DEXPI 1.3 reader, so the page and the command are the same.

**Tested with** the 35 DEXPI training test cases (DEXPI Forum, as distributed with pyDEXPI): all are read; the reference case C01 gives 5 equipment, 17 valves and fittings, 4 instruments and 13 lines.
:::

## CFIHOS 2.0 tables

**CFIHOS** (IOGP JIP36) is the specification many owners ask for at the handover of a plant: not the drawing — that is DEXPI — but the **tags and their data** in tables. The page DEXPI › **Export CFIHOS 2.0 tables** (or `openpnid cfihos`, or the operation `cfihos_export`) writes five files in `04_lists/cfihos/`, CSV in UTF-8, with the column names of the specification:

| File | What is in it |
|---|---|
| `master_tag_equipment_register.csv` | every active tagged object: *tag name*, *plant code* (the project code), *area code* (the cell), *process unit code* (cell + unit), *parent tag name* (what a motor drives, the host of a mounted object), *tag description* (the name), *tag class name*, *manufacturer company name* and *model part name* (the attributes `maker` and `model`) |
| `piping_line_list.csv` | every active line: its name, *from tag name*, *to tag name* (or the battery limit), *piping class*, *service code*, *nominal diameter*, *upper limit design pressure* and *temperature*, insulation, *remarks* |
| `tag_property_value.csv` | one row per value: *tag name*, *property name*, *property value*, *unit of measure* — only the attributes that have a CFIHOS property name (design pressure and temperature, rated output power of a motor, shaft power, dry weight, nominal size, tank capacity, mass flow, heat transfer area) |
| `tag_alias.csv` | the **client tag** of every object and line that has one: *tag name*, *client tag name* — a layout of OpenPnID (the CFIHOS pages read have no column for a second name of a tag) |
| `cfihos_report.txt` | the classes with no CFIHOS name (their *tag class name* is empty), the attributes left out, the values not confirmed |

**By name only.** The CFIHOS reference data library is not an open licence, so OpenPnID writes **no code, definition or picklist** of it: only the names of classes, properties and columns, from a short map (`cfihos_map.json`). What has no safe name is **not invented**: the tag class name stays empty and the report counts it. *Tag status*, *equipment class name* and the critical item indicators are left empty. The units are those of OpenPnID (bar(g), °C, kg, kW, DN). The status of a value (*proposed*, *wip*, *confirmed*) has no column in these tables: the report says how many exported values are not confirmed — confirm them before a handover. `--out FOLDER` writes the files elsewhere.

### Import of CFIHOS 2.0 tables

The same tables come back in — from another system that hands over its data this way, or exported from another OpenPnID project: page DEXPI › **Import** with the folder of the CSV files (**Preview** first), or `openpnid cfihos --import FOLDER` (a preview; `--apply` writes), or the operation `cfihos_import`.

- `master_tag_equipment_register.csv` is required; `tag_property_value.csv`, `piping_line_list.csv` and `tag_alias.csv` are read when they are there.
- The **tag of the file becomes the client tag**; the 15P tag is given by OpenPnID at the Load. An object that has that client tag already — or whose 15P tag it is, a file exported from this project — is **updated**, not made again. The others are made in an equipment *Imported from CFIHOS* of their unit (*process unit code*, cell + unit: `30010`), with the class of their *tag class name* read back through `cfihos_map.json` (a rule that chose the class by an attribute writes it: *centrifugal pump* → PU with `pump_type` centrifugal) and their standard nozzles.
- The values come by their *property name*, with their *unit of measure*: a value in another unit than the one OpenPnID writes is left out and said (convert it in the file). Every value is **proposed**.
- **Lines are not made** (they need nozzles): the data of a line already in the project — found by its name, number or client number — are written (piping class and service code when the project has them, DN, design pressure and temperature, insulation, remarks); the others are listed.
- **Nothing is deleted**: the objects of the project that the file has not are only counted. A class the map has not, a tag twice, a unit of OpenPnID missing are said, never guessed; units the project has not wait for *create the units it names* (`create_missing`).
- Never a drawing: after the import, **Generate** places the new objects (in the parking when they have no line).
