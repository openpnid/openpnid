# Changelog

The changes of OpenPnID that a user sees, newest first. The program is a preview: until 1.0 the format of the files can still
change, and every change of a file comes with its own migration (the chapter *Older projects* of the help).

## 0.16.10

- For contributors: the tests of the public repository pass when they are run by a normal user (one test wrote outside the temporary folder).

## 0.16.9

- For contributors: when the tests stop the export of the public repository (`gen/make_public.py --test`), it prints each failing
  test with its traceback, and keeps the whole output in `openpnid_public_tests.log` in the temporary folder.

## 0.16.8

- **The arrow of an off-page connector and of a battery limit points the way the line flows** (what goes out was always drawn
  mirrored). One you flip in draw.io (*Arrange › Flip*) stays flipped. A port flipped on the page of a typical is flipped on its instances.
- **A line between two sheets keeps its own bends on each sheet**: before, each Generate copied those of one sheet to the other.
- **The tap of an instrument on such a line is drawn once, on the sheet of the instrument**, no longer on both. Generate the P&ID
  again: the extra tap and the bends that came with it go away by themselves.

## 0.16.7

- **Known limits** no longer says that an assistant cannot change the control, the lines, the balance or move an object: it says
  what stays with a person (confirming, approving a removal, the decisions of the review, the safety parameters). The same in
  the README, with its roadmap brought to 0.16.
- **The guide for an AI** has four new recipes: the control of an equipment (states, setpoints, alarms, loops, an interlock with
  its logic structured), the data of a line, the balance, an object moved to another equipment. The instructions the MCP server
  gives an assistant say that its control rows, line values and nozzle attributes are proposed too.

## 0.16.6

- **Tested at every version**: an assistant can build the whole project of the *Worked example* through the operations alone —
  units, battery limits, streams, equipment and nozzles, mounts, balance, control model, interlock, loop, lines with their data,
  signals. The result has the tags, the 8 lines and the interlock of the chapter, and a Check without errors (it says what still
  waits for a person: the rows proposed by the AI, the assumptions of the balance).

## 0.16.5

- **Every message of the Check has a stable code** (for example `control.setpoint_missing_object_state_pairs`), the same in every
  language: an assistant or a script can act on the code instead of the words.

## 0.16.4

- **An assistant can now use the library of blueprints**: list and read them, import one (as a typical, as an equipment, or into an
  equipment — its attributes arrive *proposed*), make a typical of a plain equipment, and export into the library (shared between
  projects: an assistant's export waits for your approval).

## 0.16.3

- **An assistant can now write the streams of the BFD and the PFD, the utilities, the substances, the values of the balance and
  the utility consumptions.** What it writes without a document has the source *assumption*, and Check counts the assumptions.
  The chapter *Known limits* no longer lists steps an assistant cannot do: what stays with a person is confirming, approving a
  removal, the decisions of the review and the safety parameters.

## 0.16.2

- **An assistant can move objects**: a pump with its motor, drive and mounted instruments to another equipment, a few objects into a
  new equipment of the same unit, which machine a motor drives. In the same unit the tags stay; in another unit the objects get new
  tags of that unit and the old ones are retired — an assistant's move to another unit waits for your approval (page Requests).

## 0.16.1

- **An assistant can now fill in the lines**: service, pipe class, DN, insulation, design conditions (one line or several at once),
  the values of each case (flow, temperature, pressure…) and the attributes of the nozzles (size, rating, connection). The values of a
  line it writes are *proposed* — purple in the form of the line — until you confirm them (tick *Confirm the values proposed by an
  AI*, or type your own); Check counts them. It never changes a value you confirmed.
- The database is upgraded by itself at the first opening (a safety copy of the project is made first).

## 0.16.0

- **Second public release.** What is new since 0.15.116, in short (the CHANGELOG says more, version by version):
- **Your assistant does much more**: it writes the control model — the plant states of each equipment, setpoints, alarms,
  thresholds, interlocks (the logic in a structured form) and control loops. Everything it writes stays *proposed* until you
  confirm it; it never confirms on its own. Every refusal has a code and a remedy in its guide, and the examples of the guide are
  tested.
- **About 40 new classes** (columns, reactors, silos, feeders, boilers and burners, separators, mills, homogenizers, breathing
  valves, self-acting regulators, furnaces, flares, turbines… and new instruments), with symbols, nozzles and datasheets; and a page
  to **propose a new class** for your field.
- **Plugins**: a way to add operations, checks, chapters of the help, design rules, pages and exports, with rights you see before
  turning them on.
- **Updates**: the dashboard asks whether to check for a new version (you choose once in Settings › This computer), updates on
  request, can go one step back, and copies your project before upgrading its database; *What is new* tells what changed.
- **Menu File**: new project, open, recent projects, create a fork, close.
- **DEXPI 2.0.1** is written too, beside DEXPI 1.3; the **JSON Schema** of every model file is published in `docs/schemas`.
- Corrections: Reposition says *fits* only when everything fits; objects left in the parking count as not done; the power list
  follows the ports of a typical; an object moved to another unit gets a new tag of that unit; a utility made inside the plant (vacuum
  from a compressor…) needs no battery limit; the box *Design rules that apply here* reads clearly.
- The old command `python3 -m p15chain` is gone: use `openpnid`.

## 0.15.142

- **An assistant can now write interlocks and control loops**: the logic of an interlock as groups and terms (the program writes the
  usual text in the file), the process variable and the outputs of a loop. An interlock it writes is *proposed* until you confirm
  it, like the other rows of the control model.
- The database is upgraded by itself at the first opening (a safety copy of the project is made first).

## 0.15.141

- **Vacuum from a compressor, steam from a boiler…**: a utility line that ends on a nozzle of an object that makes that utility —
  a compressor or an ejector (vacuum), a boiler, a heat pump, a cooling tower — now leads back to its source: Check no longer asks
  for a utility battery limit there.

## 0.15.140

- Nothing changes in the dashboard yet: this prepares the operation that will move an object (and what drives it or is mounted
  on it) to another equipment, also of another unit.

## 0.15.139

- **An assistant can now write the control model**: the plant states of an equipment or a typical, setpoints, alarms and
  thresholds. Every row it writes carries *status proposed* and Check warns until you confirm it (set *status* to confirmed, or
  leave it empty); it never confirms a row itself. Taking a row out waits for your approval.
- The database is upgraded by itself at the first opening (a safety copy of the project is made first).

## 0.15.138

- The class codes FRM, TUR, GEN, ENG, FUR, TOX, FLR, PIG, ACL, UVU, OZG, CRN, SSH, SLN, FNL, DSI, DSH, BBS and the instruments MT,
  QT / QI, KT, RT are confirmed: they will not change.

## 0.15.137

- **The old command `python3 -m p15chain …` no longer answers**: write `openpnid …` (or `python3 -m openpnid …`). The old
  environment variables `P15_*`, the copy of the old user folders and the names `p15_*` inside the files stay as they were.

## 0.15.136

- **JSON Schema of the model files** in `docs/schemas/` (one per file: BFD, PFD, balance, control, team, piping), made from the
  forms of the dashboard: an AI or a script can read the shape of a file before writing it. The Load does not apply them.

## 0.15.135

- **DEXPI 2.0.1 export**: the DEXPI page has **Export DEXPI 2.0** (one file per sheet) and **DEXPI 2.0, whole plant**; on the command
  line `openpnid dexpi --format 2.0 [--plant]`. The files (`<sheet>.dexpi2.xml`) sit beside the DEXPI 1.3 ones: equipment with
  their nozzles, lines with their valves and fittings, battery limits, actuated valves with their fail action, instruments and
  loops. Positions, signal lines, interlocks and taps are not written in this format yet.

## 0.15.134

- **Guide for an AI**: the table *When something is refused* lists every code an operation can give (74 were missing), each with
  what to do. The example of `item_add` names the equipment of the tutorial (`equipment=1`).

## 0.15.133

- **Power list through a port**: a consumer inside a typical joined to a power port, and the port of the instance joined to a feeder
  of a board outside, make one row of the power list — the consumer of that instance with its board, feeder and cable. The database
  is upgraded by itself at the first opening (a safety copy of the project is made first).

## 0.15.132

- **Reposition** (preview): *it fits its format* now means that every object it places — in-line, mounted, the bubbles of the loops —
  stays inside the frame; otherwise it says how many would be outside. A long row of bubbles goes on in a row above.
- **Workflow**: objects left in the parking of the P&ID count as not done in the step *Generate the P&ID*, with what to do.

## 0.15.131

- **Menu File** at the left of the header of every page and of the page Projects: New project…, Open project…, the recent projects,
  Create a fork… (an independent copy; the original does not change) and Close project. Opening and creating go through a **panel of
  the folders** drawn by OpenPnID: projects marked ★, New folder, Choose this folder.

## 0.15.130

- **Propose a new class** (Settings › *Propose a new class…*): the page first shows the classes closest to your apparatus — a type, a
  variant or the client tag is often enough — then asks, box by box and with explanations, everything a class needs (what it is, your
  field and its standards, attributes, nozzles, symbol, datasheet, DEXPI, rules, an example). **Write proposal** saves a file in the
  project to attach to an issue of the repository (template *New class*). Your assistant can fill it with you. The code is decided by
  the maintainers.

## 0.15.129

- **Plugins can add pages and exports**: an active plugin with pages has a link with its name in the menu of every page of a project;
  its exports write files only in the folder `plugins/<name>/` of the project (**Export** on its page, or `openpnid plugins export NAME
  EXPORT`), and the message names the files.

## 0.15.128

- **What is new, in the dashboard**: the first start after an update says *OpenPnID was updated from X to Y: what is new*, and the page
  Updates lists the notes of every version since the one your computer ran before.

## 0.15.127

- **Updates, asked and never automatic**: at every start the dashboard asks *Check for updates? Yes / No* (it reads the list of
  releases on GitHub; nothing of your projects is sent). Settings › This computer chooses once: ask at every start, check at start
  without asking, or never. A newer version shows *Version X is out: what is new · Update*; **Update** runs only when you press it
  (`git pull` for a clone, the release archive checked against its SHA-256 for an unpacked folder), starts the dashboard again and
  keeps the version of before to go back. Also `openpnid update`.
- **A safety copy of each project** (database, `project.json`, model files) is made before its database is upgraded by a new version.

## 0.15.126

- **Plugins** can add design rules of their own (named after the plugin), between the standard rules and your library; they never
  change or switch off a rule of OpenPnID.

## 0.15.125

- **Plugins** can now add operations that read the project (`<plugin>.<name>`, listed by `openpnid ops` and given to an assistant),
  warnings of the Check (each starts with the name of the plugin) and chapters of the help.

## 0.15.124

- **Plugins**: Python packages that add to OpenPnID through one door (entry point `openpnid.plugins`). Installed is not active: you
  activate one on your computer after seeing the rights it asks for (Settings › Plugins, `openpnid plugins enable NAME`). A plugin
  changes a project only through the operations, with the limits of an AI, and never adds classes. Help chapter *Plugins*.

## 0.15.123

- **More classes, codes still to be confirmed**: forming machine `FRM`, turbine `TUR`, generator `GEN`, combustion engine `ENG`, furnace
  `FUR`, thermal oxidizer `TOX`, flare `FLR`, pig trap `PIG`, autoclave `ACL`, UV unit `UVU`, ozone generator `OZG`, crane `CRN`, safety
  shower `SSH`, silencer `SLN`, drain funnel `FNL`, steam injector `DSI`, desuperheater `DSH`, big bag station `BBS`; instruments `MT`,
  `QT`, `QI`, `KT`, `RT`.

## 0.15.122

- **More types and symbols for the classes there are**: air-cooled exchanger, metering / screw / vane pumps, ejector or eductor
  (steam, liquid, air), freeze dryer, kneader, hydrocyclone, chain conveyor, filter press, bag house and membrane filters, spectacle
  blind, foot valve, orifice / venturi / nozzle / turbine / variable area flow elements, more analysers, spherical and deaerator
  vessels, bioreactor, CIP / pasteurizer / dosing packages.

## 0.15.121

- **New classes in the catalog**, each with its attributes, nozzles, a symbol drawn from the standards and its DEXPI class: `COL`
  column, `RX` reactor (agitation and jacket as a tank, plus the reaction), `SIL` silo / hopper / bin, `FDR` solids feeder, `BLR`
  boiler, `BRN` burner, `SEP` separator (gravity, scrubber, knock-out, electrostatic, clarifier…), `MIL` mill / crusher, `SCR`
  screen, `HOM` homogenizer; valves `PVRV` breather, `FA` flame arrester, `VB` vacuum breaker, `TCV` and `FCV` self-acting
  temperature and flow regulators; instruments `PDI`, `DT` / `DE` density, `VT` / `VE` / `VS` vibration, `BE` / `BS` flame.
- The help *Tags and classes* says which class to use for a reactor, a column, a separator.

## 0.15.120

- **An AI working on a terminal says who it is**: `export OPENPNID_ACTOR="ai:<its name>"` (PowerShell:
  `$env:OPENPNID_ACTOR = "ai:<its name>"`), now in the installation guides for an AI, the help and the guide for an AI. An operation
  that removes something, asked by a program (not typed on your own terminal) without `--actor` or `OPENPNID_ACTOR`, is refused
  (`actor_missing`) — before, an AI on a terminal counted as you and deleted without asking. A script of yours that deletes passes
  `--actor <your user code>`.
- **Check** says first when a model file was never loaded, or changed since its last Load: it no longer answers `OK — no issues` on
  an empty database.
- **P&ID**: a new motor put next to its pump no longer stays marked as parked (empty PARKING frame, false warning); an in-line
  object whose equipment is on another sheet is drawn on the sheet of its line, inside the line, once.
- **BFD and PFD**: the title block shows the company of your project, no longer a fixed name.
- **The guide for an AI**: before saying a plant is finished, check that it is complete — every material in and every product,
  by-product and waste out has its battery limit, every utility is connected, the purpose is served — and report `review` with
  `check`.

## 0.15.119

- **An object moved to another unit gets a new tag.** The tag carries the unit (`30010…`), so an item moved into an equipment of
  another unit, or an equipment or an instance of a typical moved to another unit, becomes at the Load a new object with a tag of
  the new unit; the old tag is retired, as for a change of class. Before, it kept the old tag and Check said the unit differed.
  The control and piping models still name the old tag: Check lists them.

## 0.15.118

- **Design rules that apply here**, on the form of an object, wrote the text of a rule that is met with its slots still in it
  (`no {role} nozzle`, `Safety value {key} changed after {ref}…`). A rule met has no finding to fill them: the box now uses the
  rule's own words (`no vent / drain nozzle`, `no fail_position`) and `…` where only a finding could say it.
- **The guide for an AI** (`openpnid ai-guide`, `docs/AI_GUIDE.md`) and the instructions of the MCP server say that the hierarchy
  cell → unit → equipment → item is fixed: an assistant fills it through the operations, but never adds, removes, renames or
  skips a level, never invents a default cell, unit or equipment, and never changes the structure of the files or the format of
  the tags — when a plant does not seem to fit, it stops and explains. The help *Working with an AI* says the same.
- Help *Installation* › *Install on Windows*: the program has been installed on a real office PC.
- `tests/test_own_symbols.py` is in this repository (the test of a drawing of the private reference project went to a file of its
  own).

## 0.15.116 — First public release

The first public version of OpenPnID: free software under the GNU Affero General Public License v3.0 or later. A preview — it
works, it is not perfect yet; the help has a chapter *Known limits*.

- **One description of the plant, many documents.** BFD, PFD, balances, control and piping are written once in plain model files
  (JSON); the program draws the P&ID in draw.io and makes from the same data the equipment list, the line list, the I/O list,
  the utility and stream lists, the interlocks and the datasheets.
- **Stable tags** — cell + unit + class + number, never renumbered behind your back.
- **The dashboard** in the browser: the project, its sheets, the tables to fill in, the checks with the corrections they
  propose, the drawings in their own tabs, the history of every drawing; a bar that says when a form has changes not yet saved.
  The name of the project, its code and its folder are in the middle of the header of every page and in the title of the browser
  tab, and a copy made with *Save as* says what it is a fork of.
- **Typicals and blueprints**: a pump with its valves and instruments drawn once and placed many times; the P&ID laid out again
  from how its objects are connected (*Reposition*); off-page connectors that name the sheet and the zone of the other end.
- **Piping**: pipe classes, lines from nozzle to nozzle with tees and in-line valves, networks between pages.
- **Design rules and review**: the P&ID reviewed against rules of good practice (a check valve after a pump, a relief device on a
  positive displacement pump, a steam trap on a condensate, a strainer on a suction…), each with its reason, its exceptions and
  the standards it points to. The rules live on three levels — the standard, your own or your company's library, the project —
  and an engineer accepts an observation with a reason or confirms it; a change afterwards opens it again. Several rules are
  adapted from AI-PID-Generator by Scott Duncan (MIT); the new ones are marked *draft* until reviewed.
- **Safety parameters**: a value that a safety study asked for (a set pressure, a burst pressure) carries its reference; changing
  it needs a reason and opens the observation again.
- **Roles of the nozzles on three levels** — the standard, your library, the project: the names you use, kept apart from the
  program's.
- **Parts catalog** — the codes that are bought, matched to the items of the project.
- **DEXPI**: the project exported as DEXPI 1.3 (Proteus XML), and DEXPI files read back as a proposal — DEXPI 1.3 from the
  engineering tools, and DEXPI 2.0.1 as written for example by AI-PID-Generator, so a P&ID drawn there can become a project here.
- **Working with an AI**: every operation of the program is described in `docs/AI_GUIDE.md`, so an AI assistant can read and
  change a project through the same checks as the dashboard; what it proposes waits for you. The assistant strip of the dashboard
  and the views of OpenPnID inside the chat of an assistant are **experimental**. `INSTALL_AI.md` lets an assistant guide the
  installation, and `TOUR_AI.md` a first tour of the program fitted to your work, on a practice project.
- Help in the program (English), with a worked example and a troubleshooting chapter.
- **Windows**: double-click `install-windows.bat` — it installs everything and puts an *OpenPnID* shortcut on the Desktop.
- **Safety of the dashboard**: it answers only its own address and refuses requests from other sites (stricter request checks,
  safety headers, a size limit); serving a network needs a login (`--auth`); removing or changing a password ends that user's
  sessions. How to report a security problem: `SECURITY.md`.
- **Nothing from the internet**: the program loads nothing from outside and sends nothing anywhere.
