# OpenPnID roadmap

One version at a time, each one closing a piece the next ones build on. Status: **0.17** (December 2026), the third public preview.

## Done

- **0.8 – 0.10** — the chain BFD → PFD → recorded balance → control model (states, setpoints, alarms, thresholds,
  loops with split range, interlocks with bubble diagram and cause & effect), tags and class catalog, typicals,
  blueprints, web dashboard, help, several projects and users.
- **0.11.0 – 0.11.10** — piping: pipe classes, lines from nozzle to nozzle with tees and in-line valves, networks,
  line list, lines on the P&ID; same-as groups, equipment list and datasheets by group, project history with git,
  the Connections page (orphans, connect, utility headers).
- **0.11.11 – 0.11.12** — connectivity complete: signals and power (PLC and MCC as systems, I/O list, power list,
  cable list), nozzle list, datasheets as ODT/PDF with letterhead, request-for-quotation packages, cause & effect
  list with the function of each cause.
- **0.11.13** — the P&ID made whole: generated legend and line list sheets, lines drawn by hand in the drawing
  proposed to the model and confirmed, the layout of a typical carried by its blueprint.
- **0.12.0** — OpenPnID: the new name, AGPL-3.0 licence, pip packaging and the `openpnid` command,
  Linux / Windows / macOS (user folders, external tools, CI on the three systems), optional login with roles for a
  dashboard shared on a small server, systemd service.
- **0.12.1 – 0.12.2** — DEXPI: the project exported as DEXPI P&IDs in Proteus XML (DEXPI 1.3, Proteus 4.1.1), one file per sheet
  or the whole plant, with a mapping table from the OpenPnID classes to the DEXPI classes and the OpenPnID data in its own
  attribute set; DEXPI files from other tools read back as a proposal (equipment, nozzles, valves and fittings,
  instruments, lines rebuilt from the segments) and applied to the model files. Checked on the 35 DEXPI training cases.
- **0.12.3 – 0.12.5** — first-use fixes (orphans filtered, standard components), one project on two computers: the model
  files record every tag, retired object, equipment id and line number, the database is a local copy that each computer
  rebuilds identical (`openpnid verify`).

- **0.12.6 – 0.12.11** — the history of the snapshots outside the project folder; flexible connections and sight glasses,
  local indicators, flow meters in-line, a motor on any object with a shaft.
- **0.13** — what is not joined by a line: instruments and valves **mounted** on a nozzle, **taps** of the lines for
  instruments, drains and vents, caps; the **guided connection** from a nozzle, with the tee made by itself; commands in the
  background with a status bar; deleting an object cleans what names it, and what was deleted can be restored; the export
  of the drawings only for the pages that changed; signals and lines between two P&ID pages; a rising wiped film
  evaporator; the review of the symbols and of the parts each variant of a class asks for.
- **0.14.0 – 0.14.1** — made to work with an AI assistant: the *operations* (one door for the command line, the MCP server
  and the approvals), requests a person approves, sessions of work undone as a whole, the review of the P&ID against rules
  of good practice; git optional.
- **0.14.2 – 0.14.5** — the sheets of the P&ID chosen by the user (A4 to A0, several equipment on a sheet, a typical on
  several sheets, instances side by side); the settings of the project in one place (title block, revision, format);
  the tab Status (alerts, progress, what is missing); *Virgil*, the guide that sets up a new project and then shows the next
  step.
- **0.14.6 – 0.14.9** — the workflow as data: a catalog of 12 phases and 36 measured steps, the tab Workflow (map, matrix
  units × phases); **the goal of a project** (complete, lists only, lists and RFQ, study, schematic P&ID, or the documents you
  tick): what is outside it is not measured nor proposed, its data stays; *completed* phases and documents with a fingerprint
  of their data (red when they change, nothing blocked), the red of the data on the steps, the Check by area, the motor list;
  nozzles joined by role; the instrumentation in its own colour.
- **0.15** — the items of a spreadsheet (.csv, .ods, .xlsx) into the project, with the hierarchy required and a preview; our own
  P&ID symbols drawn from the standards (ISO 10628-2, ISO 14617, ISA 5.1) with a preview in the forms; the trash for everything
  deleted; corrections proposed by the Check (*Fix…*); the order of the objects along a line; the look of the P&ID; units of
  measure; calculated variables; the ports of a typical as its boundary, with rules for every instance (a signal from one
  source, a nozzle on a tank, a branch from a header); the drawings in tabs of their own, their versions (undo, redo) and a sheet
  laid out again from how its objects are connected; a parts catalog matched to the items; installation guided by an AI; roles of
  the components on three levels (standard, your library, the project); unsaved changes said before leaving a form.
- **0.16** — the assistant on every step of the model: the control model (states, setpoints, alarms, thresholds, loops,
  interlocks with a structured logic), the data of the lines and of the nozzles, streams, utilities and the balance, objects
  moved between equipment and units, blueprints — what it writes stays proposed until a person confirms it; stable codes
  for the refusals and the findings of the Check; DEXPI 2.0.1 written as well as read; utilities made inside the plant
  (compressors, boilers, cooling towers) count as their source; the reliability data prepared for fault trees (not used yet).

- **0.17** — the assistant connected in one click and its proposals in groups; its work inside the typicals; new and existing objects;
  the CFIHOS 2.0 tables written and read; rotations, routes and free places kept on the P&ID; everything updated in one job; problems
  reported from every page; plugins that read drawings of other tools; a complete example plant.

## Next

- **0.18**: feedback from the first users and from the DEXPI community; the DEXPI fixes found with other tools;
  DEXPI 2.0.1 checked against the tools that adopt it.
- The dashboard on the operations (one set of rules for the forms, the command line and an AI).

## Later

- **Client tags and risk.** The tags of the client built from its own rules (the documents with both tags); fault trees with
  probabilities from the structured logic of the interlocks and failure frequencies from the literature, changed for special
  cases.
- **Project management and reuse.** Gantt with real criteria and durations, blueprints of a whole unit,
  translations of the user interface and of the help.
- **1.0 — a second real project** done end to end with OpenPnID: P&IDs issued, line list, datasheets and RFQ, I/O
  list, DEXPI delivered.
- **After 1.0 — 3D and pressure drops.** Nozzle positions and orientation, parametric envelopes per class, a layout model;
  FreeCAD macros that build the equipment, route the pipes between nozzles and dress them with fittings; lengths and
  fittings back into the piping model → pressure drop per line, velocity, DN check.

## Principles that do not change

- The model files are the source and record every decision of the database (tags, ids, numbers); the database is a local
  copy, rebuilt; the drawings own the layout.
- Tags never change unless the user asks.
- Standard library only; portable to Linux, Windows and macOS; every visible behaviour documented in the help.
