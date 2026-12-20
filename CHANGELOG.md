# Changelog

The changes of OpenPnID that a user sees, newest first. The program is a preview: until 1.0 the format of the files can still
change, and every change of a file comes with its own migration (the chapter *Older projects* of the help).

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
