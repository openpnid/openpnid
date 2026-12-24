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
| A tagged item that is not in-line and not an instrument | a `TaggedPlantItem` of the class of `dexpi_map.json` (`Plant/ProcessEquipment.CentrifugalPump`…), `TagName` = the tag, `EquipmentDescription` = the name; its nozzles as `ProcessNozzle` (`SubTagName` = `N1`…) |
| A line | a `PipingNetworkSystem` (`LineNumber` = the 4-digit number, `FluidCode` = the service, `NominalDiameterRepresentation` = `DN50`, `PipingClassCode`) with one segment: its in-line objects as `Items` (`PipingComponentNumber` = the tag) and the `Pipe`s from end to end in flow order |
| A tee, a reducer | an `Item` of the first line that reaches it; the other lines end on its nodes |
| A battery limit, an end on another sheet | a `FlowInPipeOffPageConnector` / `FlowOutPipeOffPageConnector` whose `PipeConnectorDescription` names the other end |
| An actuated valve (XV, FV, TV, PV, LV) | its body (`GlobeValve`, `BallValve`… from `valve_type`) with an `ActuatingSystem`: `ActuatingSystemNumber` = the tag, `FailAction` from `fail_position` |
| An instrument, a loop | a `ProcessInstrumentationFunction` (category, functions, number = the tag; a `ProcessSignalGeneratingFunction` for transmitters and elements; an `ActuatingFunction` for each valve a controller moves) and an `InstrumentationLoopFunction` with the measurement and the controller |

Not written in DEXPI 2.0.1: the positions and the graphics, the signal lines, the interlocks, the taps of a line and what is mounted on them, the OpenPnID data with no DEXPI property (attributes with units, roles, same-as — the Proteus export carries them). `openpnid dexpi --format 2.0` checks every file (unique ids, every reference resolves, every pipe has its two ends); there is no XSD of DEXPI 2.0.1 in the program. A file written so is read back by the import of this page with the same equipment, valves, instruments and lines.

## Import a DEXPI file

On the **DEXPI** page type the path of a DEXPI file and press **Read**: the page lists what it found — equipment with their nozzles, valves and fittings, instruments, lines — mapped to OpenPnID classes, and **notes** for what it does not take. Nothing is written yet. Choose the **unit** and press **Import into the model files**:

- each DEXPI equipment becomes an equipment of the unit with one tagged item (the DEXPI tag is kept as the client tag), its nozzles as components with their DN;
- the valves, tees, reducers and instruments go into one equipment *… — piping and instruments*;
- an off-page connector becomes a battery limit `BL-DX1`, `BL-DX2`… in the BFD model (a battery limit of an OpenPnID export keeps its code);
- the BFD and PFD models are loaded (the new tags), then the lines are written into the piping model on the new tags: **Load the piping model** to number them.

On the command line: `openpnid dexpi --import FILE` (the proposal), `openpnid dexpi --import FILE --apply --unit 30050`.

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
