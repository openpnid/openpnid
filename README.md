# OpenPnID

**An open-source P&ID toolchain for Linux, Windows and macOS — from block flow diagram to equipment list, datasheets
and 3D.**

OpenPnID treats a P&ID the way KiCad treats a schematic: not as a drawing, but as a **structured model of the plant**
from which everything downstream is generated. A few plain model files — block flow diagram, process flow diagram,
balance, control, piping, team — become a project database, and the database becomes the drawings (BFD, PFD, P&ID in
draw.io), the lists (equipment, line, nozzle, I/O, utility, stream, interlock cause & effect), the datasheets and the
request-for-quotation packages. Always consistent, never maintained twice.

**It works upstream of your plant CAD.** OpenPnID is where the process engineer builds and checks the plant: units,
equipment, lines, instruments, control. What comes out is clean, consistent data — tags, lists, datasheets, P&IDs and
DEXPI — ready for the 3D plant design tools and for the EPC contractors that take the project on. It does not replace
them; it gives them better data to start from.

> **Status: first public release — preview (0.15.107).** The chain from the plant model to the drawings, the lists, the
> datasheets and the control model works today; it is not perfect yet, and until 1.0 the files can still change (each change
> comes with its migration). Tested automatically on Linux and macOS, and on Windows in the continuous integration; a first
> installation on a real Windows office PC is still pending. What it does not do yet: [Known limits](#known-limits). Follow the
> project at [15p.solutions/openpnid](https://www.15p.solutions/openpnid/).

![The dashboard](docs/img/dashboard.png)

## Why

Free process-engineering software has good simulators (DWSIM), a good 3D CAD (FreeCAD) and good diagram editors
(draw.io). What it does not have is the glue: a free tool where the P&ID *is* the database, and lists, datasheets and
3D are views of it rather than documents kept in sync by hand. OpenPnID aims to be that glue.

## The workflow

```
BOD ─▶ BFD (units, battery limits, streams) ─▶ PFD (equipment, tagged items, typicals, streams)
     ─▶ balance (recorded per operating case) ─▶ control (states, setpoints, alarms, loops, interlocks, signals)
     ─▶ piping (classes, lines nozzle to nozzle, networks) ─▶ P&ID ─▶ lists, datasheets, RFQ ─▶ 3D (planned)
```

- **Model files own the data.** `bfd_model.json`, `pfd_model.json`, `balance_model.json`, `ctrl_model.json`,
  `piping_model.json`, `team_model.json` — edited in the web dashboard or by hand, versioned with git.
- **The database is rebuilt** from them (SQLite, `init` + `load`, a local copy on each computer: the Load writes every tag,
  id and line number it assigns back into the files, like KiCad's annotation); every list and drawing is generated from it, and
  `check` tells what is missing or inconsistent (a pump without power, an inlet without a line, a setpoint missing
  in a plant state…).
- **Drawings own the layout.** Regenerating a BFD, PFD or P&ID keeps every position, waypoint and hand-drawn note.
- **Tags are stable**: `30010PU001` = cell + unit + class + number, never renumbered behind your back.

## What it does

- **Model-driven P&ID** — equipment, lines, instruments and control loops are objects with tags, attributes,
  components and connections, not just symbols on a sheet. Sheets from A4 to A0 that you arrange (one equipment per
  sheet, or several together; a typical on more than one sheet), with the project's title block, legend and line list;
  lines drawn by hand in the drawing are proposed to the model and confirmed.
- **Plant hierarchy and control model** — Cell → Unit → Equipment → tagged items, with plant states, setpoints,
  alarms, thresholds, split-range loops and interlocks (bubble diagram and cause & effect).
- **Piping and connectivity** — pipe classes, lines from nozzle to nozzle with tees and in-line valves, networks;
  every nozzle, signal and power connection has its other end or shows up as an orphan (I/O list, cable list).
- **Reusable blocks** — typicals and instances (like hierarchical sheets in KiCad), same-as groups, and a library of
  blueprints that carry structure, data, control and layout to the next project.
- **Generated documents** — lists as ODS, datasheets as ODT/PDF with letterhead, RFQ packages — open ODF formats.
- **Browser dashboard** — a local web interface to enter and review the model, with tree, tables, help and exports;
  a guide (*Virgil*) that sets up a new project step by step and then says what to do next, a status page with alerts,
  progress and what is missing, the settings of the project in one place; several projects and users, optional login for a
  dashboard shared on a small server.
- **DEXPI in and out** — the project as DEXPI P&IDs (Proteus XML), one file per sheet, and DEXPI files from other
  tools read back as a proposal for the model: DEXPI 1.3 (Proteus) and DEXPI 2.0.1 (as written, for example, by
  AI-PID-Generator).
- **Use it for what you need** — a project says its goal: the complete chain, *lists only*, *lists and RFQ* (no drawing at
  all), a *study* (BFD, PFD, balance), a *schematic P&ID*, or the documents you tick. What is outside the goal is not
  measured, not proposed, not checked — and widening the goal later redoes nothing: one model, filled as far as you need.
  Nozzles can stay implicit (joined by role) until you detail them; an equipment list made in Excel comes in once.
- **The workflow on one page** — a map of the phases and a matrix units × phases, measured from the project; phases and
  lists marked *completed* turn red when their data change (the motor list for the electrical engineers, the equipment
  list for purchasing).
- **Made to work with your AI assistant** — no AI inside and nothing sent anywhere: a small set of *operations* (also as
  MCP tools, `openpnid mcp`) lets your own assistant build and review the project with the same checks as the dashboard.
  It proposes, you confirm; it cannot delete without your approval; a session of work can be undone as a whole. A review
  of the P&ID against a catalog of good-practice rules you can extend. See [the guide for an AI](docs/AI_GUIDE.md).
- **3D hand-off** — FreeCAD macros that place equipment and route pipes from the model (planned).

## Platforms

OpenPnID is a Python application and runs on **Linux, Windows and macOS**. It uses the Python standard library only
and builds on cross-platform open-source tools: SQLite, draw.io desktop (SVG/PDF export of the drawings), LibreOffice
(PDF of the datasheets; the .ods/.odt files open in it), git (project history) and, later, FreeCAD — all optional.
The tests run on the three systems by continuous integration.

## Who it is for

Process engineers, small engineering offices, plant owners and students who need a complete P&ID workflow and do not
have — or do not want — a six-figure engineering suite.

## Install

Python 3.11 or newer, nothing else from PyPI.

**Windows:** unpack the archive in your user folder and double-click **`install-windows.bat`**: it installs everything and puts an
*OpenPnID* shortcut on the Desktop (help, chapter *Installation*).

```
pip install .                    # from a clone of this repository: gives the command `openpnid`
openpnid new ~/projects/my_skid --code ACME-01 --name "My skid"
cd ~/projects/my_skid && openpnid init && openpnid web
```

**Let your AI guide you:** paste [`INSTALL_AI.md`](INSTALL_AI.md) (or, on a free plan with few messages,
[`INSTALL_AI_short.md`](INSTALL_AI_short.md)) into the AI assistant you already use and ask it to guide you: one step
at a time, with the commands of the help and a check at the end.

On a system whose Python refuses `pip install` outside a virtual environment, and for everything else about installing, updating and the optional programs, see [Installation](openpnid/help/en/005-installation.md). Without installing: `python3 -m openpnid …` from the repository folder (or with it on `PYTHONPATH`). The dashboard
runs on `http://127.0.0.1:8015`; on a NAS or a small server it can serve a team (`openpnid web --host 0.0.0.0
--auth`, `openpnid service --systemd`).

The full user documentation is the help, inside the dashboard (the **?** on every page) and in
[`openpnid/help/en`](openpnid/help/en/00-quick-start.md); the [worked example](openpnid/help/en/18-worked-example.md) goes from an
empty project to a P&ID, the lists and an interlock in about an hour. Developers: [docs/DEVELOPER.md](docs/DEVELOPER.md),
[CHANGELOG.md](CHANGELOG.md).

## Known limits

OpenPnID is a preview. The dashboard is made for one person on the local computer; on a network use `--auth` behind HTTPS, on a
network you trust (every user who can log in sees every project of that dashboard). An AI assistant cannot yet change the
control model (states of the equipment, setpoints, alarms, thresholds, loops, interlocks), the data of the lines (DN, pipe
class, conditions), streams, utilities and the balance, nor move an item to another equipment: it asks you to do these in the
dashboard. Without draw.io desktop no PDF or SVG is exported. The full list is in the help, chapter *Known limits*;
how to report a security problem is in [SECURITY.md](SECURITY.md).

## Roadmap

| Stage | Scope |
|---|---|
| Today (0.15) | The chain from block flow to RFQ: plant model, BFD/PFD/P&ID in draw.io, lists (motor list too), datasheets, control model, piping, connectivity of nozzles, signals and power, instruments mounted on nozzles and on taps of the lines, guided connection from a nozzle or by role, blueprints, dashboard; DEXPI export (1.3) and import (1.3 and 2.0.1); operations for an AI assistant (MCP), review of the P&ID against design rules on three levels (standard, your library, the project) with the decisions of the engineer — several rules adapted from AI-PID-Generator; safety parameters marked with their reference; roles of the nozzles on three levels; sheets A4–A0, settings, status page, guided setup; the workflow (map, matrix, completed phases and documents); **use it in pieces** — the goal of a project; items imported from a spreadsheet; the assistant strip and the views inside the chat (experimental); an installer for Windows; nothing loaded from the internet |
| Next | Feedback from the first users, DEXPI fixes, the dashboard on the operations; Gantt, blueprints of a whole unit, translations |
| 1.0 | A second full client project delivered with OpenPnID |
| After 1.0 | 3D: nozzle coordinates and equipment geometry, FreeCAD macros for placement and pipe routing; pressure drops from 3D lengths |

Details: [docs/ROADMAP.md](docs/ROADMAP.md).

## Contributing

Bug reports, ideas and discussions are welcome — the most useful today are **use cases, sample P&IDs and feedback on
the data model**. **Code contributions are not accepted for now.** How to report a bug (version, system, a small example
without your clients' data): [CONTRIBUTING.md](CONTRIBUTING.md); and the [Code of Conduct](CODE_OF_CONDUCT.md).

## Engineering responsibility

OpenPnID is a tool, not an engineer. What it generates or proposes — drawings, lists, sizes, nozzle data, alarms,
interlocks, datasheets, requests for quotation, and the proposals of an AI assistant working through it — is a draft that
a qualified engineer must check. The design, and its compliance with the rules that apply to the plant (pressure
equipment, explosive atmospheres, machinery, functional safety…), remain the responsibility of whoever uses it.
OpenPnID is not designed or certified to perform safety functions or to control a plant. As the licence says, it comes
with no warranty (sections 15 and 16 of the AGPL).

## Licence

OpenPnID is free software, released under the [GNU Affero General Public License v3.0 or later](LICENSE).
Copyright © 2025-2026 15P Solutions (Filippo Marcuzzi). Commercial licences for integration into proprietary products
or white-label distribution are available from 15P Solutions.

**15P** and its logo are trademarks of 15P Solutions ([TRADEMARKS.md](TRADEMARKS.md)). The licence covers the code, not the
names: forks are welcome, but please give them a name of their own. The library shipped inside the program:
[THIRD_PARTY.md](THIRD_PARTY.md).

---

**OpenPnID is a project by [15P Solutions](https://www.15p.solutions)** — process engineering
consultancy, Maserà di Padova, Italy. Contact: info@15p.solutions
