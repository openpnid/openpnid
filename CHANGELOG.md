# Changelog

The changes of OpenPnID that a user sees, newest first. The program is a preview: until 1.0 the format of the files can still
change, and every change of a file comes with its own migration (the chapter *Older projects* of the help).

## 0.17.6

- **The kind of a machine chooses its symbol**: a pump with only `pump_type` = gear is drawn as a gear pump; so do
  `exchanger_type` (plate, air cooled), `evaporator_type` (thin film) and `impeller_type` (anchor), when neither the box *Symbol* nor
  `type` says otherwise. Only the drawing: the parts the class asks for and the review still follow `symbol` and `type`.
- **An attribute can be removed, a side of a range emptied**: `attrs_set` with `{"min": null}` empties that side (a side not
  named keeps its value) and `{key: null}` removes the attribute, also one that is not in the catalog of the class. An assistant proposes
  it as every other change; a confirmed value and a safety parameter are never removed this way.
- **A motor started direct on line without its start command** is named by the Check: fed from a board, no drive, no connected
  control signal, while its machine (or the vessel it is mounted on) is switched on and off in the states.
- **A threshold of a typical names another object of the same train**: `temperature_control.SP - MOIST_DB` (or
  `EVAP_STAGE.temperature_control.SP`) in a row of a typical takes, in every instance, the setpoint of its own controller.
- **EXISTING in a free place**: the word goes above, below, right or left of the object, wherever no text, symbol or line is;
  with no free place it is written after the name. One EXISTING for a machine with its motor and drive, and none on what is mounted on
  an existing vessel. Nothing already placed moves.
- **The list of the known projects stays whole**: the temporary copies the program makes (the preview of a group of proposals,
  `openpnid verify`) no longer enter it nor leave safety copies behind; two commands at the same moment no longer lose entries, and a file
  that does not read is never replaced by an empty one.

## 0.17.5

- **Connect your AI** gives the text to copy for **GitHub Copilot** (VS Code and the CLI), the **ChatGPT** desktop app and **Codex**,
  **Grok Build** and **DeepSeek** through **OpenCode**, besides Claude Desktop and Claude Code: a file entry or a command, already with the
  full path of the program on this computer (Linux, macOS, Windows). OpenPnID does not write in their files. Each one says whether it was
  tested or comes from the vendor's documentation only, and when that was read; for DeepSeek, that it needs a DeepSeek API key. The chats in
  a browser cannot reach this server, and the page says so.
- **Any assistant is treated the same way**: it works under its own name (`ai:visual-studio-code`, `ai:codex-mcp-client`…), with *The AI
  proposes, I accept* on nothing of it is written before your Accept, and the server answers with a version of the protocol the client
  knows.

## 0.17.4

- **The page Lists** (menu *Lists*, or *View / export* on the tile *Lists*): every list of the project — equipment, motors, I/O (signal
  list), nozzles, lines, streams, utilities, tie-ins, safety parameters, cause and effect — to look at in the browser, one sheet at a time
  (filter and sort the columns), and to download as **ODS** or **CSV**. A list with several sheets gives one CSV per sheet in a `.zip`;
  **Export all** puts every list in one `.zip`. Everything is made at that moment from the database, from the same sheets as the `.ods`
  documents, and nothing is written in the project folder: a person who may only read can download too. CSV: UTF-8, separator `;`, decimal
  point; a text that begins with `=`, `+`, `-` or `@` is kept as text. The datasheets and the RFQ packages are linked there too.
- **`--csv`** next to `--ods` on the commands of the lists (`openpnid io --ods --csv`) writes the CSV of every sheet beside the `.ods`.
- **The cause and effect workbook is a list**: a button **C&E** on the tile *Lists* with its own dot; `openpnid lists` counts it
  among the lists older than their models and `openpnid lists --all` writes it. The end of `openpnid lists` says what it does not write (the
  RFQ packages, the export of the views).

## 0.17.3

- **The meaning of an interlock** is said everywhere it is written: the logic is the condition that *lets the target run*, never the cause
  that trips it. `interlock_set` also takes the causes (`trips_if`) and turns them round by itself, and answers in words: *may run only
  while…*, *stops if any of…*, the safe state.
- **The Check reads the logic**: an HH / LL alarm, a high-high / low-low switch or an emergency stop used without NOT; a trip that an OR
  goes round; a kind and a reset that contradict each other; a state that commands a target that cannot run there; a start-up that
  waits for itself; a low temperature trip already active at rest. A legitimate one is accepted with a reason (tab Status, *Interlocks
  to read again*) and comes back when the logic changes.
- **A new tap** put on a line without saying where goes at the end of the line (it went before the first valve), and the answer says
  between which two elements it is. Taps already there do not move.
- **The BFD and the PFD of a new project** are drawn by *Update all* and by their own button: the entry `diagrams` is written by itself; a
  drawing with nothing to draw is no longer counted as done.
- **The alarm of a switch** takes its type from what the switch detects; a wrong type is refused.
- **What only waits for your confirmation** (*proposed*) is counted and shown apart in the Check, in Status and for an assistant: it no longer
  hides the other findings.
- **An assistant builds a plant several times faster**: the operation `batch` takes up to 1000 steps in one call, all or nothing, with one undo; a
  step uses the tag an earlier one gave (`$tank.tag`). It never goes round your approval. A single operation is faster too.
- **The first drawing of a sheet** is laid out as by hand: the valves, meters and taps of a line on one row at a pitch, from left to right;
  vessels beside their lines, instruments over their tap or beside their nozzle, controllers between what they read and move; connectors on
  the borders at the height of their line; routes round the symbols and off the texts. It piled everything up in a corner. *Reposition* does
  the same on a sheet you ask for, counts what overlaps before and after and names the format that would do when the sheet is too small.
- **Move a symbol and its lines follow**: on a sheet laid out this way, Generate routes the lines and signals of the symbols you moved in draw.io
  again. The routes you drew stay, and so do those of every sheet drawn before.
- **Accept a whole job**: with *The AI proposes, I accept* on, you can accept a large job of an assistant as a whole — in the assistant strip
  or with `openpnid authorise` — for this project, for one working session and until an hour. Every page shows it while it lasts, you
  withdraw it at once, and it leaves the list of what was written. Removals, safety parameters and confirmations still wait for you.
- **A smaller meter in a line** takes one step: *Manoeuvres › Another size around* (operation `reducer_add`) puts a reducer on each side, cuts the
  line and gives each part its size; valves, taps and values stay on their part.
- **Texts in their place**: the text of a sheet connector or of a battery limit stays inside its arrow (a new one is as large as it needs,
  one already drawn keeps its size); a long sheet title or project name is made smaller or goes on two lines in the title block; the
  labels NEG and OR of an interlock with many terms no longer cover one another.
- **The BFD and the PFD** take the page their content needs (A3 to A0): they printed on several sheets when they were larger than an A3.
- **Generate keeps what you moved**: a nozzle put on the other side of its symbol stays there (it went back when its new place was the
  mirror image of the old one); lines and signals stop at the edge of the sheet connectors instead of crossing their text; the two sizes
  of a reducer follow it when it is moved.
- **Routes and small places on a sheet**: an assistant routes a line or a signal again round what is in the way (`line_route`), moves a
  nozzle on its symbol and the texts of a symbol (`sheet_place`); `sheet_image` says where every object and nozzle is.
- **What the catalogs did not have**: a `QT` says whether it is a counter, an **electric power meter** or a **gas detector** (measured gas,
  principle, range in % LEL or ppm, alarm levels); carbon steel for tanks, columns and reactors; the usual **ATEX markings** of the
  instruments, and any other written as on the certificate; the **nitrogen** nozzle of evaporators and separators; the hazards of a flow
  meter. Nothing new is asked of the objects you have.
- **A motor with a drive is fed by the drive**: a VSD has a power output; the motor list and the power list say what feeds each motor, and the
  Check tells when a motor is wired to the board as well.
- **Carbon steel pipe classes** from DN15 to DN400: `B2` for flammable solvents, `B3` for water circuits. Walls and limits are for an engineer
  to verify.
- Clearer messages: alarms missing in many states (one row with state `*` is enough), a drain valve on a vessel (the `connect` to
  run), a project folder copied by hand (`openpnid save-as`), draw.io installed as a snap, the short form of an option.

## 0.17.2

- **Who placed what**: every symbol of a sheet of the P&ID and every route with waypoints remembers who placed it — *auto*
  (Generate), *ai* (an operation of an assistant) or *person* (moved in draw.io); everything drawn before counts as the person's.
  Generate never moves what a person placed; an assistant reads it (`sheet_geometry`) and asks before touching it; `placed_reset` gives
  a selection back to the program.
- **Placing on a sheet**: `sheet_place` moves only the objects and routes it lists — by coordinates or by relation (on a line
  between two of its objects, between two objects, left of / right of / above / below an object with a gap, the nozzles aligned);
  never onto another symbol or text (the nearest free place, and the answer says what was in the way); what a person placed only when
  asked. The drawing must be closed in draw.io; the version before is kept and the session of an assistant can undo it (the Undo of a
  session now takes the drawings back too).
- **Space the header**: a button of the form of a line that runs through a tee (operation `header_space`) spreads the tees of the
  header evenly between its ends and puts the boxes at the ends of the branches under them, on two rows when they do not fit; a tee
  placed by a person stays; without room nothing moves and the message says it. Only when asked, never by itself at Generate.
- **Notes for the AI**: a text drawn on a sheet that starts with `AI:` is a note for the assistant — on the layer *AI notes*, not
  printed in the PDF; `sheet_notes` reads it with what is near and what its arrow points to; once the proposals are accepted
  `sheet_note_done` greys it with the date. Status counts the open notes.
- **Values to confirm**: a page (button on the page of the control model) with every row of the control model still proposed —
  setpoints, alarms, thresholds, plant states, interlocks — by equipment and typical, safety values first; *Confirm selected*, *Confirm
  the group*, *Confirm all shown*, a value corrected on the way; filters; ODS. Check says how many are left beside OK.
- **Before / after**: a button of each waiting request on the page Requests — the pages of the P&ID it would change, drawn on a
  copy of the project before and after (new in green, removed in red, the old place of what moved in grey). The project does not change.
- **Changes for two projects**: save-as writes the map of the copy (`00_management/identity_map.json`); `requests_replay` offers
  requests accepted in one project to the other, previewed there first — applicable, already there, not applicable with the reason; an
  object made after the copy is never matched by its tag alone. *Only for this project* marks a request that is not offered.
- Fixed: the layer *AI notes* was copied as a hand cell at every Generate (found by Before / after before the release).

## 0.17.1

- **A safety valve on a tank** (`mount_by_role`, Connect by role): a PSV or PSE goes on the safety valve nozzle of the tank (role
  `psv`) — a free one, or a new one — and a tank may have more than one; before, it took a pressure tap.
- **A group of steps of an AI may remove something** (`propose_group` with a delete, a disconnect, a dismount…): the preview names the
  steps that remove, and the group waits as a request that a person approves in the dashboard (Requests) — it is never accepted in the
  chat. A group of a person runs as before.
- **Import from a file** takes the file from the browser too (*or upload it*): it is kept in `01_documents/imports/` with the date and
  time in front of its name, and read from there.
- **The fields of a line written by an AI** — service, pipe class, DN, design pressure and temperature, insulation — are *proposed*:
  the form of the line marks them, the Check warns *line(s) with fields proposed by an AI*, until a person ticks *Confirm the fields
  proposed by an AI*, changes them, writes them again, or runs `line_set` with `confirm`. An AI cannot confirm.
- **Codes of the Check**: five codes that were given to pieces of a message (`component.typical`, `component.finding`, `port.line`,
  `typical.input`, `control.states`) are retired and never given again; the finding of a component of an object of a typical has the
  code of the same finding on a plain object, so a fix that knows it applies there too.
- The database gets the column `line.proposed` (schema 0.17.1: `init` adds it, with the safety copy of the project).

## 0.17.0

- **Third public release.** What is new since 0.16.10, in short (the CHANGELOG says more, version by version):
- **Connect your AI** in one click: the Dashboard writes the entry for Claude Desktop (a copy of your file is kept), and the server
  follows the project you have open. In a new project *The AI proposes, I accept* is on.
- **Proposals easier to handle**: a group of steps is one proposal, to accept or undo as a whole; approve many at once; two accepts at the
  same moment never lose a change; every waiting request is kept.
- **Your assistant does more**: it adds, mounts and replaces objects inside a typical, adds one more instance, joins a branch into a line,
  writes the formula of a calculated variable, and looks at a sheet of the P&ID as an image.
- **New or existing**: mark what is already on site. It is drawn in grey, stays out of the purchase lists, datasheets and requests for
  quotation, and is still wired, interlocked and on the P&ID.
- **CFIHOS 2.0 tables**, out and back in: tag register, line list, property values and client tags as CSV. New, and not tried yet with the
  files of another company: tell us how yours read.
- **A P&ID that keeps your work**: rotations and hand-drawn routes stay; a new object or tee goes on a free place of its line instead of
  the parking; small reducers with their two sizes; a three-way control valve.
- **Update all**: every model loaded, every drawing and list made again, then the Check, in one job.
- **Report a problem** on every page: you see what is written before anything is sent, and GitHub is opened only if you say yes.
- **A colour for each project**, so that a copy is never taken for the original.
- **Plugins** can read drawings of other tools (a new page *Import from a file*); a step by step guide and an example to copy.
- **A complete example plant**, a sugar evaporator under vacuum, built by one script: `examples/evaporator`.
- **DEXPI 2.0.1** files follow the standard more strictly, so that other tools read every object.
- The database of a project is upgraded by itself at the first opening (a safety copy of the project is made first).

## 0.16.63

- **`sheet_image`**: an AI looks at a sheet of the P&ID — a PNG of the page, or of the area around a tag, drawn as the dashboard
  draws it, and the list of what overlaps (a symbol on a symbol, a text on a text, a line through a box). Nothing in the project
  changes; through the server the picture itself is in the answer. Without Playwright and Chromium it lists the overlaps and says what
  to install.
- **A colour for each project**: when two projects of the Projects page would look the same (a copy, two projects side by side),
  the newer one gets a colour of its own — the bar, a light tint of the page, the icon of the tab, the dot on the Projects page — and
  keeps it; Settings › *colour in the dashboard* (palette or automatic); a copy never takes the colour of its source. The banner of the
  models to Load names the project.

## 0.16.62

- **Two accepts at the same moment** (a double click, two tabs, Approve selected while another tab accepts) are carried out one after
  the other: a proposal runs once, and an operation reads the model files again when it is its turn to write — a change accepted in
  between is never lost. **Every waiting request is kept**, however many; of the closed ones the last hundred.
- **Another project open on the same dashboard** with proposals waiting is named on every page, with a link to its Requests; the code of
  the project comes first in the tab and on the page Requests.
- **`connect` of a signal** takes `type`, `cable` and `note`; without a type it comes from the channel (AI / AO 4-20mA, DI / DO 24 VDC),
  so the I/O list says AI / DI / AO / DO.
- **One more branch into a line**: `connect` with a line as one end (`to` = `L0119`, `before` / `after` an element of it) places a
  tee there, cuts the line with its objects and taps on their side, gives the new piece the data of the line and joins the branch — one
  operation, one proposal. An inlet in use says so. **A tee born on a line that is drawn** sits on the route of the old line at
  the next Generate, between its neighbours, and the pieces of the line are drawn — no more parking. **A new object of a typical** not
  mounted yet waits in the parking without moving the instance blocks of a sheet, so the routes at their ports stay.
- **Mount elsewhere** removes the tap it leaves empty when it was made for the object (`keep_tap` keeps it; drain, vent, sample and flush
  taps stay); **`tap_delete`** removes an empty tap.
- **`battery_limit_delete`** and **`bfd_stream_delete`**: unused battery limits and BFD streams removed in one request, approved by a
  person; refused while something still names them.
- **A diagram whose code changed** in the model (a fork) leaves the database at the Load and is not drawn again; its drawing stays and,
  when only the code changed, is copied to the new name with its layout.
- **Balance values removed from the file** and loaded without prune: the Load and the Check say how many and which; with prune the report
  names what went. **`openpnid lists [--all]`** (operation `lists_update`) writes the lists older than their models.
- **Three-way control valve**: `TV` / `PV` / `FV` / `LV` with `valve_type` = `three-way mixing` or `three-way diverting` — inlet,
  outlet and the third port `outlet_2` (either direction), its own symbol. A second inlet asked as `inlet_2` names the third port.
- **I/O list**: a motor started direct on line takes `control_signal` (its start command); a motor driven by a VSD is not "not connected"
  for its power; Check names the outputs of loops and targets of interlocks that nothing commands.

## 0.16.61

- **Import** (page DEXPI, `openpnid cfihos --import FOLDER [--apply] [--create-missing]`, operation `cfihos_import`), preview first:
  the tag register (required), the property values, the line list, the client tags.
- **The tag of the file is the client tag**; an object that has it (or whose 15P tag it is) is updated, the others are made in an
  equipment *Imported from CFIHOS* of their unit, with their class read back by name and their standard nozzles. Every value proposed.
- **Never guessed, never deleted**: an unknown class, a value in another unit, a tag twice are said; lines are updated, not made; the
  objects of the project not in the file are only counted; units the project has not wait for *create_missing*.

## 0.16.60

- **Connect your AI** (Dashboard and the strip of the assistant): finds the configuration of Claude Desktop on this computer, shows the
  entry it adds (the other servers stay) and writes it after a copy of the file as it was; the command for Claude Code; the entry for
  another assistant; when an AI last called the server.
- **The server follows the project open in the dashboard** (`openpnid mcp --follow`, the entry written; also `openpnid mcp` outside a
  project folder): every call works on the project of the last page shown, every answer says which; a session stays on its project
  until it is ended.
- **The AI proposes, I accept** is on in a new project; a project of before asks once in the strip, the first time an AI works on it.

## 0.16.59

- **Report a problem** at the end of the menu of every page: what happens, what you expected, the area; the page shows what the
  program adds (version, Python and system, page, object, last command, last Check) before anything is written.
- **Always a row in ISSUES.md** of the project; an open row that says the same is not written twice.
- **GitHub only after a yes**: a link to the form of a new issue of the public repository, filled in, with the text you read (no
  project code, name or tag unless you choose *…with the object*). With a repository in Settings › This computer › *reports of
  problems* and the GitHub command line signed in, **Send it … now** sends it and writes *reported #N* in the row.
- `openpnid issue "…" [--expected …] [--area …]`; the operation `issue_report` for an AI (never a proposal, sends nothing).

## 0.16.58

- **One proposal for a group of steps** (`propose_group`: a title and up to 30 steps in order): its preview runs the steps for real on
  a copy of the project, each on the result of the ones before, and lists them under the title (*step 1 (line_reconnect): …*).
- **Accept** runs them in order in a session of their own: **Undo the session** takes the whole group back. A step that fails takes
  back the ones before; the proposal is closed as failed with the step and its error. **Reject** is a no to the whole group;
  **Approve selected** treats it as one row; in the chat it is one card.
- An AI's group is always a proposal, even with *The AI proposes, I accept* off. Not in a group: generate, removals, sessions.

## 0.16.57

- **P&ID**: existing objects (symbol, nozzles, tag, name) and existing lines in the colour of the existing objects — grey by default,
  a setting of the tab Settings › the look of the P&ID; the text **EXISTING** above an existing object (not on instruments and
  fittings); an entry in the LEGEND. Marking moves nothing: same places, same routes.
- **Page New or existing** (Tree › *New or existing…*): every equipment, item and line with its scope and where it comes from, a
  filter all / new / existing, a box on each row, Select all, **Mark existing** / **Mark new**.
- **AI guide**: the recipe for machines already on site (equipment_split, scope_set, generate; mark, do not delete).

## 0.16.56

- **Out of the purchase**: the equipment list (Items, Groups; quantities count only new objects, a new copy of an existing master is a
  group of its own), the motor list, the line list, the nozzle list, the datasheets and the RFQ packages (`rfq --all` skips them).
  Each of the four lists has a sheet **Existing** with what was left out.
- **On purpose**: a datasheet or an RFQ asked for an existing tag is refused with a message; `--existing` makes it anyway.
- **Still there, column Scope**: the I/O list (IO, Power), the utility list (an existing equipment still consumes), the interlock list
  (scope of the target); the database export has `v_scope`.

## 0.16.55

- **Field scope** (`new` / `existing`) on an equipment, a tagged item and a line of the piping model; empty = new. An item takes the
  scope of its equipment unless it has its own, which wins both ways. One instance of a typical can be existing: its objects and the
  lines of the instance follow it. A line between new and existing stays new unless marked.
- **How**: the field in the forms of the equipment, the item and the line; the operation `scope_set` (tags, `equipment:<id>`,
  `line:<number>`) with preview, also for an AI; `describe` tells the scope of an item and where it comes from; the view `v_scope`.
- **Check**: one line for information with how many equipment, items and lines are existing.
- Projects without the field work as before (and documents marked completed do not turn red).

## 0.16.54

- **Turned stays turned**: a connector, a battery limit or a port turned in draw.io (*Arrange › Rotate*, or the rotation handle) keeps
  its turn at every Generate, with its flip and its place.
- **On every instance**: a port turned on the TYP page is turned on the pages of all the instances, as its flip.

## 0.16.53

- **Clear of texts and lines**: an object mounted on a nozzle or on a tap, and one born out of the nozzle of its only line, goes on the
  first place that covers no symbol, no text (tags, names, reducer sizes, notes, your own texts) and no line (lines, signal lines,
  your own lines) of the drawing.
- **Never the parking for that**: when every place there covers a text or a line, the first that covers no symbol, as before.

## 0.16.52

- **References instead of repeated numbers**: the value and the delay of a threshold and the starting output of a setpoint can name a
  parameter of the object (`MOIST_DB`), its setpoint (`SP`), the setpoint or a parameter of another object (`30010TIC001.SP`), joined
  by + or − with numbers (`SP - MOIST_DB`). The number is worked out at every Load: change the parameter and the threshold follows.
- **Said when it names nothing**: the Load and the Check say which reference is wrong; the lists show the reference and its number.

## 0.16.51

- **`calc_set`**: the formula, the inputs (alias, signal or parameter, source, unit) and the output of a CALC, by tag or by CODE.role of a
  typical — checked before it is written, as the form does; a wrong formula writes nothing. Asked by an AI with *The AI proposes,
  I accept* on, it waits as a proposal whose preview shows the old and the new formula.

## 0.16.50

- **Replace an object of a typical**: `replace_item` with `CODE.role` (or the tag of one of its instances) gives the object of the typical
  the new class in its place; the lines and mounts of the typical pass to the nozzles of the same role (refused, with the list, when one
  has no match); at the Load every instance gets a new object with a new tag, the old tags retired. Attributes are not passed (listed).

## 0.16.49

- **Utilities in series**: the Check follows a utility through a consumer whose utility lines are of the same family (chilled water,
  steam…), so the line between two consumers in series is no longer reported. A utility line that really leads nowhere still is.

## 0.16.48

- **Hand switches in the interlocks**: an `HS` is now a digital contact like a level switch — behaviour *switch*, its signal to the PLC
  an output — and its tag alone is a term of an interlock (operator consent, local/remote selector, emergency stop). An HS loaded
  before takes the new behaviour at its next Load unless its form gives one.
- **`item_set` with `behaviour`**: another behaviour than the default of the class, for an AI too; empty goes back to the default.

## 0.16.47

- **New in-line objects on a free place of their line**: the middle of the longest stretch unless a symbol is drawn there, then other
  places along the route; nowhere free, the parking. The same for a line never drawn before.
- **Mounted objects next to their nozzle**: out from the side of the host the nozzle is on (under a tank for a valve on its bottom
  outlet), not above the host.

## 0.16.46

- **Only the pieces that reach a parked object wait**: the other pieces of the same line (between objects already placed) stay drawn.
- **A dashed stub where a piece waits**: on the side that is drawn, a short dashed stub with the tag of the parked object
  (`→ 30010PU002`); gone when the object leaves the parking. The summary of Generate names the lines that wait, as before.

## 0.16.45

- **Rotations are kept**: a symbol turned in draw.io (Arrange › Rotate, or its handle) keeps its turn at every Generate, like a flip; on
  the page of a typical the turn goes to every instance. Its nozzles turn with it; a nozzle dragged by hand stays where it was put.

## 0.16.44

- **Update all** on the Dashboard (beside Check): the Load of every model in the order of the chain, then the BFD, PFD, P&ID and
  interlock drawings, every list and the datasheets, then the Check — one background job with one summary at the end. A Load that
  fails stops it; a drawing or a list that fails does not stop the others. Not included: RFQ packages and Export views.
- The same from the command line, `openpnid update-all`, and for an AI, the operation `update_all` (preview lists the steps).

## 0.16.43

- **Small reducers**: 14 × 14 (the eccentric 14 × 10) instead of 30 × 30, times the factor of the fittings; no tag and no name on the
  P&ID (the tag stays in the tooltip). A drawing made before takes the new size on the centre of the reducer at the next Generate.
- **The two sizes, small**: `100x80` above the reducer when both sides have a DN, on a layer *Reducer sizes* that can be hidden.
- **The large end on the larger DN**: the shape is mirrored when the line on the outlet is larger; the nozzles stay on their
  lines, and a mirror made by hand in draw.io is still kept.

## 0.16.42

- **Client tags in the CFIHOS export**: a fifth file `tag_alias.csv` lists the client tag of every object and every line that has one
  (tag name, client tag name). Its layout is OpenPnID's, said in the report.

## 0.16.41

- **CFIHOS 2.0 tables**: the page DEXPI › *Export CFIHOS 2.0 tables* (or `openpnid cfihos`) writes in `04_lists/cfihos/` the tag
  register (tag, plant, area, process unit, parent, description, tag class name, manufacturer, model), the line list (from and to tag,
  piping class, service, DN, design pressure and temperature) and the values that have a CFIHOS property name, as CSV.
- **By name only**: no code of the CFIHOS library is written; what has no CFIHOS name is left empty or out and counted in
  `cfihos_report.txt`, with the values not confirmed yet.

## 0.16.40

- **Role of the tap in + tap with an object…**: empty (an instrument, a cap), drain, vent, sample or flush — for a new tap, an open tap
  or an empty tap, on a plain line and on a line of a typical.

## 0.16.39

- **Export of the drawings on or off** (Settings › This computer): off writes the drawings and never starts draw.io — no SVG, no PDF;
  the messages say it is switched off, not "not found". For a draw.io that cannot work on this computer, or a slow one.

## 0.16.38

- **The review reads the outlet line of a relief valve**: `relief-discharge-safe` asks `discharge_to` only while the outlet of the PSV
  has no line; with a line, the line says where it goes.

## 0.16.37

- **A machine or a vessel with a free process nozzle is named by the Check**: every suction, discharge, inlet or outlet with no line,
  no mounted object and no cap gives one warning per object with its free nozzles ("30010PU001 (PU): process nozzle(s) N1 (suction),
  N2 (discharge) …"). An object of a typical is named once for the typical, with the tags of its instances.

## 0.16.36

- **The proposals and requests of an AI come in the order they were made**: the oldest on top, so the next to accept is always the first.
  The ones that can no longer be carried out come after them.
- **Approve many at once**: with two or more waiting, each has a box; **Select all**, **Approve selected** (carried out in the order of the
  list, one at a time, each checked as its own Accept; one that fails stays there with its reason and the others go on; a summary at the
  end) and **Discard selected** (one confirmation, nothing changed) — in the assistant strip and on the page Requests.

## 0.16.35

- **An open line no longer makes the Load look failed**: a line connected up to a valve and waiting for its downstream end is said as a
  warning that names it ("open line from 30010TK001:N2 through 30010XV001"); everything else loads as usual.
- **Errors in the lines say which line**: a wrong record of the piping model is named by its number, or by its ends when it has none yet.

## 0.16.34

- **No more false warning on drain and flush valves**: an assistant mounting a valve on a tap can say what the tap is — drain, vent,
  sample or flush — and the Check no longer asks to put that valve in the line. A flush point counts like a drain.

## 0.16.33

- **Proposals no longer show tags that will change**: with *The AI proposes, I accept* on, a proposal that adds objects says "tag given on
  acceptance"; the tags appear when you accept it. A preview of your own, carried out at once, still lists them.

## 0.16.32

- **An assistant can no longer write an interlock the Check would reject**: a switch written with `.on`, an alarm on a pump, `.on` on a
  transmitter are refused at once, with the form to write (a switch: its tag alone). Nothing is written.

## 0.16.31

- **Calculated variables with a division or a product by a large number work**: the value of a formula such as `P/1000` is computed
  instead of failing. A power too large to compute gives "not a number", like a division by zero.

## 0.16.30

- **Lines at the ports of a typical keep the route you drew**: a line from a port of an instance to an object outside its block no longer
  loses its bends at every Generate. Arranging the waypoints last is no longer needed.

## 0.16.29

- **The streams of a new PFD do not cross on the way out**: the first time the PFD is drawn, each battery limit is placed at the
  height of the equipment its streams join, top to bottom as the blocks are. A battery limit you have already moved stays where it is.

## 0.16.28

- **"Every stage has its level transmitter on the evaporator", "a drain valve on the outlet line of each stage"**: the assistant can now
  mount an object of a typical once, in the typical, and every instance follows — on a nozzle of another object of the typical, or on a tap
  of a line of the typical. The preview lists the tags of the instances. The same rules as for a plain object: one object per nozzle, a
  nozzle with a line carries nothing, only drain, vent and sampling valves on a tap, an object in a line is not mounted.
- Named by the tag of one instance, the object is still refused, but the message now writes the call to make.

## 0.16.27

- **The DEXPI 2.0.1 files are complete for the strictest readers**: each file now carries the time of the export, the program
  (OpenPnID), its vendor and its version, as the DEXPI 2.0.1 model requires. Nothing to do: export again to have them.

## 0.16.26

- **The P&ID of the example reads better**: on sheet 2 (condensation and vacuum) the cooling water runs straight through the
  condenser, supply on the left and return on the right; before, the return passed over the air bleed valve, the vacuum pump and
  the vent line, and the supply met the vapour line.

## 0.16.25

- **One more of the same** ("a second evaporation train", "a third filling line"): the assistant can add an instance of a typical. Its objects,
  their tags, its lines, setpoints and alarms are there at once; the preview lists the tags. It numbers the instance by itself, or takes the
  number you say.
- When a port of the typical has a rule that puts a nozzle or a tee for every instance, the answer says that it is still to be applied.

## 0.16.24

- **An object more in a typical** ("every stage needs a drain valve"): the assistant can add it now, and every instance gets one with a tag
  of its own. The preview says the tags before anything is written. Same approvals as an object of a plain equipment.
- **A loop is born wired**: a new loop can be given with its measurement and what it moves in one go, in an equipment or in a typical, so its
  tag has the right letters from the start (`TIC`, not `LOOP`).

## 0.16.23

- **DEXPI 2.0.1 export**: the files now follow the form the standard asks for, so another DEXPI tool reads every object: ids and model
  names of letters, digits and `_`, descriptions with their language (the language of the documents of the project), only classes that DEXPI
  2.0 has. A flow transmitter in the pipe is a flow element of the line, no longer a machine.
- **Read back**: a file of ours comes back with the same classes (a reactor, a separator, a sample point, a flow transmitter), each object
  once. The files written before are still read.

## 0.16.22

- **Delete a plant state** in the page *Control*: a page lists what goes with it — setpoints, alarms, thresholds, its place in the states of
  the equipment — then everything goes into the trash together, and Restore puts it back. Refused while the logic of an interlock
  reads the state.

## 0.16.21

- **Correct the name or the service** of a tagged item with the operation `item_set` (your assistant can do it now). The tag never changes.
  An object of a typical is written in the typical, for every instance; the objects of the same equipment that named it by its old name
  follow.

## 0.16.20

- **Delete a plant state** with the operation `states_delete`: the state goes with its setpoints, alarms and thresholds, and out of the
  states of the equipment. The preview lists every row; asked by an AI it waits for your approval; *Deleted objects* › Restore puts
  everything back. Refused while the logic of an interlock reads the state.

## 0.16.19

- **Set up the piping**: `piping_setup` also takes `master_case`, the operating case the line list and the sizing refer to. A case the
  balance does not have is refused, with the list of the cases.

## 0.16.18

- **Connecting an instrument** (or a cap) and a nozzle mounts it, whichever of the two is written first; it never makes a line. What
  cannot be a mount — towards a battery limit, a port, another instrument, a nozzle of a typical — is refused, and the message says what to
  write. The same on the page *Connections*.
- For an AI: `connect`, `mount` and `mount_by_role` refuse an object that is already mounted elsewhere and name `mount_move`; an object
  of a typical is refused with its name in the typical.

## 0.16.17

- **Check**: the values *proposed* by an AI, a blueprint or an import are counted on the objects of the plant only; those of a
  deleted object are no longer in the list of what is to confirm.

## 0.16.16

- **A complete example plant**: `python3 examples/evaporator/build_evaporator.py <folder>` builds a whole project — a sugar
  evaporator under vacuum: two units, 34 tagged objects, four loops, two interlocks, the balance, 18 lines with their data, the
  signals to the PLC and the MCC — then the P&ID on two sheets, the lists, the datasheets, the requests for quotation and two
  decisions of the review. Its README walks through it; the *Worked example* of the help points to it.

## 0.16.15

- **Import from a file**: a new page (linked from the page DEXPI) where an importer of a plugin reads a drawing — a PDF, an image,
  the file of another tool — written as DEXPI 2.0.1: **Read** shows what it would add, **Import** writes it into a unit and loads
  it. Every value of a reading is **proposed**, whoever imports it.
- For an AI: the operations `dexpi_import` (a DEXPI file of the project folder), `importers` and `file_import` (an importer of a
  plugin), preview first; an AI reads only files inside the project folder.
- For developers: plugins can offer `importers` (rights `extend` and `data`) — `docs/PLUGINS.md` §8; the example plugin has one.

## 0.16.14

- **Writing a plugin**: a guide step by step, `docs/PLUGINS.md` — the package and its entry point, the manifest, the rights, the
  context (`read` and `run`, as `plugin:<name>`, every value proposed), each thing a plugin can offer with its code, how to try it
  without installing, how to give it to others. Linked from the help (*Plugins*), the README and CONTRIBUTING.
- **An example plugin to copy**, `examples/plugin_example` (`pip install -e examples/plugin_example`): it counts the tagged items
  per class, with an operation (`example_summary.class_count`), a check, a draft review rule, a chapter of the help, a page and an
  export to CSV.

## 0.16.13

- For maintainers: the kit of a release (workflow *release-post*) has the notes, the draft of the post in English and the image;
  no Italian draft any more.

## 0.16.12

- For maintainers: when a release is published on GitHub, the public repository prepares its kit — the notes, a draft of the post
  in English and in Italian, the image — as an artifact of the workflow *release-post*. Nothing is posted by itself.

## 0.16.11

- A finding of the Check finds its **Fix…** by its code and by the tags it names, not by its words. The roles outside the catalog
  now show **Fix…** also beside the Check's findings *not expected on class* and *not in the component catalog*.
- For an AI: the operation `check` gives each finding the ids of its corrections (`fixes`); the operation `fixes` says which codes each
  correction answers (`codes`).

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
