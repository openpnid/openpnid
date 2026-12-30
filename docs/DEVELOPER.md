# OpenPnID — developer reference (formerly p15chain)

The architecture and module map; the history of the versions is in [CHANGELOG.md](../CHANGELOG.md), the user documentation is the help (`openpnid/help/en`, also inside the dashboard).

BOD → **BFD** → **PFD** → P&ID → lists → datasheets → 3D, all generated from one SQLite project
database. Covered so far: BFD, PFD (equipment blocks, process streams, typicals and instances), tagged items
with behaviour and attributes, recorded balance (operating cases, stream values and compositions, utility
consumptions per case), control model (plant states, equipment × states, setpoints on loops/active devices,
alarms and thresholds on probes, control loops with split range, **interlocks** with cause & effect matrix and
bubble diagram), **piping** (pipe classes, lines from nozzle to nozzle with a pure number, values per case
suggested by the balance, networks, line list, lines on the P&ID), **blueprints** (typicals exported to /
imported from a library), several projects on one dashboard, team / RASCI, Gantt.

Who owns what:

- the **model files** (`bfd_model.json`, `pfd_model.json`, `balance_model.json`, `ctrl_model.json`, `piping_model.json`, `team_model.json`) own the data —
  edit them (by hand or with the web dashboard) and reload; never edit the database;
- the **database** is rebuilt from the model files (`init` + `load`); lists, drawings and exports are generated from it;
- the **.drawio files** own the layout: `bfd`/`pfd` update them keeping positions, waypoints and labels.
- the toolchain **records** the mass & energy balance (made elsewhere: spreadsheet, by hand, simulator), it never
  computes it; balances live on the PFD streams only.

## Layout

```
openpnid/
├── schema.sql              # tables (see migrations/ for upgrades)
├── views.sql               # readable views (JOINs done), re-created at every init
├── equipment_catalog.json  # class codes (equipment + ISA instruments), default behaviour by class, attribute keys
├── attr_catalog.json       # attribute keys per class for the guided forms (PROVISIONAL until validated); `extra` = keys added to aliased classes
├── renames.py              # tag renames made by a migration: list / apply to model files and drawings
├── piping.py               # 0.11: piping level — pipe classes, lines, values suggested by the balance, networks, checks, line names
├── pipe_classes.json       # 0.11: 15P library of pipe classes (provisional), copied into a project with `pipeclass import`
├── line_styles.json        # 0.11: line services and style groups (colour, width, dash) of the P&ID lines
├── behaviours.json         # default behaviours (passive, active, probe, loop, calc) and their flags
├── stream_properties.json  # base catalog of the stream properties of the balance (uom per property)
├── uom_catalog.csv         # 0.15.25: the standard table of the units of measure (id, symbol, quantity, description); units.py: the table of the project (project.json › units), the table uom, the menus, the Check
├── piping_order.py         # 0.15.23: the order along a line (inline + taps as one sequence, ↑ ↓)
├── port_rules.py           # 0.15.79: the process rules of the ports of a typical (nozzle_each, 0.15.86 header with a tee per instance): plan, sync, run_sync
├── role_catalog.py         # 0.15.89: the component catalog on three levels (standard, the user's library, the project): load, origins, write_level
├── balance_values.py       # 0.15.134: the values of the recorded balance written into balance_model.json (one case of a stream / an equipment) — the page Balance and the operations to come
├── reliability.py          # 0.15.142: reliability data PREPARED, not used (reliability.json: failure modes, defaults by class with their source — empty; overrides with source and reason; basic events of a structured logic)
├── check_codes.json        # 0.16.5 (D11): the stable codes of the findings of the Check, area.what → template (gen/make_check_codes.py; ops.read.code_of)
├── model_schemas.py        # 0.15.134: JSON Schema of the model files from webui/forms.json (docs/schemas, gen/make_model_schemas.py; not applied at the Load) and a small checker
├── design_rules.py         # point 71: the design rules of the review (design_rules.json, indexed by class) on three levels like the roles: load, fields by level, write_level
├── calc_formula.py         # 0.15.26: the formula of a CALC, spreadsheet notation: parser (no eval), evaluate, check
├── i18n.py                 # translations: _() program texts (UI language), for_lang() document language, ct() catalog texts
├── i18n/                   # openpnid.pot, en/catalog.json (English sources); <lang>/ folders when translations exist; README.md
├── db.py                   # ProjectDB: create/migrate, load models, checks, queries
├── bfd_drawio.py           # BFD drawing (draw.io), updates in place
├── pfd_drawio.py           # PFD drawing (blocks = equipment), updates in place
├── sync.py                 # data-only comparison drawing <-> database
├── interlock_logic.py      # interlock logic text <-> structure (AND of groups, OR in parentheses, NOT)
├── interlock_drawio.py     # interlock bubble diagram (one page per unit), data for the cause & effect workbook
├── blueprint.py            # typicals <-> library blueprints (.p15bp), typicalize
├── dexpi.py                # 0.12.1: DEXPI export (Proteus XML 4.1.1, DEXPI 1.3), check(); dexpi_map.json = class mapping
├── dexpi_import.py         # 0.12.2: DEXPI import — read() proposal, apply() to the model files, connect_lines()
├── dexpi2_export.py        # 0.15.135: DEXPI 2.0.1 export (Dexpi2Exporter on the items of dexpi.py), check(); dexpi2_import.py reads 2.0.1
├── odt_export.py           # 0.11.12: .odt writer (datasheets with letterhead), to_pdf() with LibreOffice
├── rfq.py                  # 0.11.12: RFQ package per group
├── pid/                    # P&ID: pid_drawio.py renderer, sheets.py sheets of the P&ID (formats, blocks, parts of the typicals), sheet.py frame and title block, extras.py legend / line list / layouts, drawn.py lines drawn by hand; autolayout.py (0.15.83) the layered layout from the topology, reposition.py Reposition of a sheet;
│                           # preview.py (0.15.16) the drawing of one item for the preview of its form (symbol_spec, symbol_style, place_nozzles of the renderer); previews.py the pictures of the box Symbol made by draw.io (fallback)
│                           # own_symbols.py + stencils/ (0.15.17): our symbols, mxGraph stencils drawn from the norms (ISO 10628-2, ISO 14617, ISA 5.1), one <name>.xml each, index.json = which symbol each draws; compiled into 'style' of symbols.json (0.15.18; 'drawio' = the draw.io shape it replaced, never drawn); stencils_js() = what the dashboard registers in mxGraph
├── project.py              # current project resolution, registry of known projects, current user, `new`
├── settings.py             # 0.14.3: the settings of the project (project.json › project, drawings, toolchain; line settings of the piping model; draw.io of this computer)
├── status.py               # 0.14.4: where the project stands — counters, progress, what is missing, alerts (the tab Status, operation status)
├── virgil.py               # 0.14.5: Virgil — the steps of the setup (0.15.2: goal, project, title block only), its state in project.json › virgil, the next step of the work (0.14.6: from the workflow)
├── workflow.json           # 0.14.6: the workflow as data — phases, steps, how each is measured, the order of the next step
├── workflow.py             # 0.14.6: the engine — states of steps and phases (project or unit), project catalog, workflow_state.json
├── workflow_measures.py    # 0.14.6: the measures named by the catalog (done / total / examples, per unit), what the next step proposes
├── project_tree.json       # standard 15P project tree for `new`
├── drawio_export.py        # SVG/PDF export through draw.io desktop (bfd/pfd commands, dashboard)
├── ods_export.py           # .ods writers: utility list, stream list, database views
├── gantt_export.py         # PDP Gantt for ProjectLibre (MS Project XML)
├── pdp/                    # PDP template and durations for the Gantt
├── help/                   # the help: en/*.md chapters, help_map.json (page -> chapter), README.md (authoring, translating)
├── webui/                  # local web dashboard (standard library, no Flask); balance.py = Balance page; sheets.py, settings_tab.py, status_tab.py, virgil_tab.py = the tabs Sheets, Settings, Status and Virgil; static/tables.js = data tables; static/schema_er.{mmd,svg} = ER diagram; static/mxgraph/ = the drawing library, mxGraph 4.2.2 (0.15.18, gen/vendor_mxgraph.py, PROVENANCE.md; the viewer of draw.io in 0.15.16–0.15.17), static/symprev.js = the preview of an item and the pictures of the box Symbol drawn by the browser with it and with our stencils (/static/symbol-stencils.js, made from pid/symbols.json); chooser.py + static/chooser.js = the chooser (0.15.21): the candidates of a field in a table in a dialog, a click on a row chooses; static/dirty.js = unsaved changes, bar at the top and question before leaving (0.15.88); roles_page.py = the page Roles (0.15.89)
└── __main__.py             # CLI
gen/                        # generators and recovery tools (run from the toolchain root)
├── attr_proposal.py        # attr_catalog.json -> review .ods (one sheet per class, keep S/N/M)
├── make_attr_catalog.py    # reviewed .ods -> attr_catalog.json (validation, status validated)
├── dump_models.py          # project database -> model files (recovery / tests; never over the real files)
├── extract_strings.py      # program texts -> i18n/openpnid.pot; --lint reports texts that escaped the i18n rules
├── extract_catalog_texts.py # catalog texts -> i18n/en/catalog.json (translation skeleton); --check a translation
├── compile_po.py           # .po -> .mo without the gettext tools
├── make_help_reference.py  # the generated chapters of the help (8x-ref-*.md) from the code and the catalogs; --check
├── make_ai_guide.py        # docs/AI_GUIDE.md from the registry of the operations (text in openpnid/ops/guide.py); --check
├── help_status.py          # help chapters and translations; --check: stale translations, broken links and anchors, help_map.json
├── vendor_mxgraph.py       # 0.15.18: copies mxGraph 4.2.2 (mxClient.min.js of the npm package) into webui/static/mxgraph; --check: the hashes of PROVENANCE.md
├── fulltest.sh            # the whole check before a delivery: unit tests on Python 3.13 and 3.11 (TMPDIR behind a link) and every --check (bash gen/fulltest.sh [313|311|checks])
├── release_post.py         # 0.16.11: the kit of a release from the public CHANGELOG.md — notes.md, post_en.md, image.png
│                           # (python3 gen/release_post.py V --out DIR); run by the workflow release-post when a release is published
│                           # (an artifact of the run, nothing posted)
├── make_stencils.py        # 0.15.17: compiles pid/stencils/*.xml into the styles of pid/symbols.json; --check: up to date, no style draws a draw.io shape
├── compare_own_engines.py  # 0.15.17: our symbols and the previews of every class drawn by the draw.io exporter and by the dashboard (mxGraph 4.2.2 + symprev.js) — the same drawing? (needs a clone of jgraph/drawio, Playwright)
├── drawio_png.py           # 0.15.17: a .drawio file (the review sheets) as one PNG, drawn as the dashboard draws (mxGraph), or by draw.io with --drawio <clone> (Playwright)
└── symbol_review.py        # make / read / apply: a draw.io sheet with every symbol and ALL the nozzles of its class (R/D/O, level in the label), dragged by the
                            # engineer and written back as 'roles' {role: [fx, fy]} of the symbol in pid/symbols.json
                            # own (0.15.17): our symbols beside the draw.io ones, same scale, with the nozzles of the roles; read prints its notes
tools/                      # scripts around the program, not commands of it (0.15.107): demo_drying.py (the 15P-DRY demo on two sheets),
                            # pid_pdf.py (the sheets of a P&ID as a PDF drawn with mxGraph, when draw.io desktop is not there),
                            # export_reading_key.py + reading_key_map.json (the answer key of a P&ID in the reading format of the
                            # reader of claude-pid-generator, A. Banisharif, MIT)
tests/                      # regression suite: python3 -m unittest discover tests (copies of the reference project in tests/fixtures/, which
                            # stays in the development repository: the public one has the tests that do not need it;
                            # test_worked_example.py builds the tutorial of the help through the dashboard on an empty project and
                            # asserts the outputs the chapter quotes: change the chapter and the test together;
                            # seeded_errors/ + test_seeded_errors.py: a 15P-DRY demo with errors put in on purpose and the findings each must give;
                            # P15_SKID=/path/to/project runs the same tests on a copy of a real project; the user's ~/.config is never touched;
                            # the draw.io of the computer is never started (OPENPNID_DRAWIO_FIND=0 from support.py): OPENPNID_TEST_DRAWIO=1 to use it)
```

## Use (from the project root, the folder with project.json)

```
export PYTHONPATH=/path/to/toolchain
python3 -m openpnid init                                   # create/upgrade the database (+ views)
python3 -m openpnid load 03_schematics/bfd/bfd_model.json --prune
python3 -m openpnid load 03_schematics/pfd/pfd_model.json --prune   # new equipment ids written back; typicals expanded
python3 -m openpnid load 02_calculations/balances/balance_model.json --prune   # recorded balance (after the PFD)
python3 -m openpnid load 03_schematics/ctrl/ctrl_model.json --prune  # control model (references tags / TYPICAL.role: after the PFD)
python3 -m openpnid load 03_schematics/pid/piping_model.json --prune # piping (after PFD, balance, control): numbers and suggested values written back
python3 -m openpnid load 00_management/team_model.json --prune       # team: users and RASCI matrix
python3 -m openpnid check                                  # consistency (warn: lines don't fail)
python3 -m openpnid tags [--attrs]                         # equipment list (roles of the typicals shown)
python3 -m openpnid streams [--case CODE] [--ods]          # recorded stream values and compositions per case, .ods
python3 -m openpnid utilities [--detail] [--ods]           # utility demand per case, sizing, .ods
python3 -m openpnid views / view <name>                    # readable views (v_tree, v_alarm_matrix, v_loop, v_*_missing, ...)
python3 -m openpnid export                                 # read-only .ods with every view
python3 -m openpnid bfd / pfd                              # update the drawings (layout kept)
python3 -m openpnid sync <file.drawio>                     # data differences drawing <-> database
python3 -m openpnid gantt [--start YYYY-MM-DD]             # PDP Gantt → 00_management/gantt (ProjectLibre: File > Open)
python3 -m openpnid interlocks [--ods] [--drawio]         # interlock list; cause & effect .ods; bubble diagram (one page per unit)
python3 -m openpnid lines [--ods] [--network N]           # line list (0.11): values of the master case; .ods with Lines, Cases, Networks
python3 -m openpnid pipeclass list | import A1 B1         # pipe classes: library and project; copy library classes into the piping model
python3 -m openpnid pid [--no-export]                     # P&ID: one page per unit / typical / instance, symbols, signal and process lines
python3 -m openpnid blueprint export CODE | import FILE [--as CODE] [--layers ...] | list
python3 -m openpnid typicalize ID --code CODE              # plain equipment -> typical (instance n = 1), tags kept
python3 -m openpnid web [--port 8015]                      # dashboard: http://127.0.0.1:8015/p/<code>/ (chooser at /projects)
python3 -m openpnid new FOLDER --code CODE [--name --client]   # standard project tree + project.json
python3 -m openpnid projects                               # known projects
```

The project is the folder with `project.json`: `--project PATH`, else `OPENPNID_PROJECT`, else the current folder or a
parent. Every command records the project in `~/.config/openpnid/projects.json` (the dashboard's chooser).

project.json keys used: `toolchain.db`, `toolchain.models.{bfd,pfd,bal,ctrl}` (defaults
`03_schematics/<level>/<level>_model.json`, `02_calculations/balances/balance_model.json`), `paths.*`, `project.start` (Gantt),
`project.language` (language of the generated documents, default `en`).

Standard library only (sqlite3, xml, zipfile, http.server). Re-running any step updates in place.

## Control model (0.8)

Every tagged item has a **behaviour** (`behaviours.json`, default by class in the catalog, overridable per item
with `"behaviour"` in the PFD model). Its flags say what the automation expects and what the lists will need:
`has_setpoint`, `has_alarm`, `has_threshold`, `has_uom`, `has_state`, `is_controller`, `can_be_pv`, `can_be_output`,
`in_pid`, `has_io`, `has_datasheet`, `is_physical`.

| behaviour | typical classes | gets |
|---|---|---|
| passive | TK, EV, HE, MO, manual valves | nothing (P&ID, datasheet, 3D) |
| active  | PU, AG, XV, TV, PV, ... | ON/OFF (or command) setpoint per state |
| probe   | TT, PT, LT, FT, ... | alarms LL/L/H/HH and thresholds per state |
| switch  | LS, PS, TS, FS, PDS, ZS | digital sensor, a term of the interlocks; `switch_function` says what it detects; its trip value is an alarm or a threshold |
| loop    | LOOP (tag LIC, TIC, MOIC…) | setpoint + mode per state, one control loop |
| calc    | CALC (tag MOCALC…) | like a probe, no hardware (drawn as a PLC function) |

`ctrl_model.json` sections: `states`, `equipment_states` (which states each equipment goes through), `setpoints`,
`alarms` (`used: 0` keeps the row but disables the alarm in that state), `thresholds` (condition → action /
`next_state`), optional `behaviours`. The loops are no longer here (0.10.5): see *Control loops*. `check` validates against the flags (error) and reports completeness (warning): see views
`v_setpoint_missing`, `v_alarm_missing`, `v_loop_missing`.

Attribute values carry a **status**: `proposed` (catalog default or suggested — not validated), `wip` (entered by the
engineer, not final; the default), `confirmed` (final — set by hand only). In the model: `"key": [value, uom, source, status]`;
`check` warns on proposed values; `tags --attrs` marks them `?` (proposed) and `~` (wip).

## Interlocks (0.10)

An interlock is a **healthy condition** on a **target** (behaviour `can_be_interlocked`: active devices, loops): while
the logic is true the target may be in its active state; when it is false the target goes to its `safe_state` (`off`,
or `on` for a fail-open valve). Interlocks hold in **every plant state** (no state scope — that would be plain
automation); several interlocks on one target are ANDed. Kinds: `permission` (checked at the command, refused while
false), `interlock` (continuous, automatic return), `trip` (continuous, latched, manual reset), `absolute` (continuous
and **not bypassable with the PLC in manual** — two chemicals that must never mix). `reset: auto | manual` overrides the
default (manual for trip). The logic is text in the bubble notation — AND of terms, OR inside parentheses, NOT before a
term — and every term is a **reference**, never a value: `TAG.HH` (an alarm that must exist), `TAG.CODE` (a threshold),
`TAG` (a switch: behaviour `switch`, flag `is_digital`), `TAG.on` / `TAG.off` (running state, flag `has_onoff`; aliases
`open/closed`, `running/stopped`), `state:RUN`, `IL-code` (another interlock as a term — the way out of deeper nesting);
`TYPICAL.role` instead of the tag (an interlock on a typical target is expanded on every instance, code + `-n`; real
tags of instance objects are accepted as terms for cross-instance logic). Alarms and thresholds accept the state `*`
(every state). `check`: wrong behaviour of target or term, missing alarm / threshold = errors; alarm not defined in
every state, cycles between interlocks, interlockable objects without interlocks = warnings. Views `v_interlock`,
`v_interlock_term`, `v_cause_effect`, `v_interlock_missing`. `interlocks --ods` → `04_lists/interlock_list/<code>-CE-001.ods`
(list, cause & effect matrix, truth tables ≤ 8 terms); `interlocks --drawio` → `03_schematics/ctrl/<code>-IL-001.drawio`,
one page per unit of the targets (cause bubbles with the condition, target bubbles, `NEG` on negated arrows, a blue
`OR` arc tying the arrows of an OR group, arrow style per kind), layout kept at every update, SVG per page + PDF.

## Control loops (0.10.5)

One class **LOOP** for every controller, with **one loop counter per unit** (two loops on the same sensor are
allowed). The tag letters come from the **pv**: LT → LIC, TT → TIC, PDT → PDIC, FT → FIC, WT → WIC, AT → AIC (map
`loop_letters` in `equipment_catalog.json`); for a calculated pv (CALC) they are written by hand in the field
`letters` (`MOCALC` → `MOIC`). A CALC may have its own letters too (`MOCALC`; default `CALC`). Fields of the LOOP
object in the PFD model (dashboard form of the tagged item):

    {"class": "LOOP", "name": "Buffer temperature controller", "pv": "30010TT001",
     "outputs": [{"tag": "30010TV002", "range_low": 0, "range_high": 50, "action": "reverse"},
                 {"tag": "30010TV001", "range_low": 50, "range_high": 100}]}

References: role / name / tag of an object of the same equipment, or the 15P tag of any object; in a typical the role.
Split range = 2+ outputs with their range of the controller output and the action; cascade = another LOOP as output
(its setpoint); speed control = the pump as output. The load writes `control_loop` / `loop_output` (view `v_loop`), the
P&ID draws the signal lines from them. `check`: loop without pv or outputs, unknown letters, PV / output of the wrong
behaviour = errors; split range not covering 0-100 % = warning. The old classes TIC / PIC / LIC… are converted to LOOP
by `init` (tags kept) and by the 0.10.5 patch in the model files (the `loops` section of the control model moves onto
the objects).

## Dashboard and Tree (0.10.9 – 0.10.10)

The **Dashboard** shows the model files as a chain of tiles in loading order (BFD › PFD › Balance › Control, Team apart): each tile
says what the file is for, its state (loaded / changed, to be loaded) and has **Edit** and **Load** (runs the load at once; the file is
only read, the database is rebuilt). Below: one row of production actions, then the project counters, each a link to its table; the
workflow text is folded. 0.10.10: a second row of dashed tiles for what is produced (BFD / PFD drawing, P&ID, Interlocks, Lists, Gantt): each shows its files, the time of the last one and turns orange when it is older than the models it depends on; **Generate** runs the command, **Open** goes to the drawings. In the **Tree** every tag and every equipment is a link: its card opens at the side (tabs Card, Control,
Interlocks, Drawing; tag colour by kind: instrument, switch, loop) and `/tree#tag=<TAG>` opens it directly. Code: `webui/cards.py`. 0.10.11: the Projects page has a "← Dashboard" link back to the project you came from.

## Help (0.10.12)

The dashboard has a **Help** page (`/help`, the **?** of every page opens the chapter of that page): Markdown chapters in
`openpnid/help/<lang>/NN-slug.md`, one help in layers (every chapter starts with an *In 60 seconds* box; *Quick* hides details and
examples; search). English is the source; a missing translation shows the English. The `ref-*` chapters (commands, classes,
attributes, behaviours, views, files) are generated: `python3 gen/make_help_reference.py` (`--check` for CI). Translations:
`python3 gen/help_status.py [--check]` (stale translations, broken `help:` links). Authoring and translation rules:
`openpnid/help/README.md`; context links: `openpnid/help/help_map.json`; code: `webui/help.py`. 0.10.12: the Projects page header no longer has the `p15chain` link.

## Navigation (0.10.13)

Model pages show a **breadcrumb** (Dashboard › PFD model › Cell › Unit › Equipment › tagged item › component), each part a link.
The **class of a saved tagged item is read-only** (form: text + hidden field; the server ignores a posted change): a tank does not
become a pump — delete and add; only a class no longer in the catalog (`LSH`…) stays editable so it can be migrated. The
**Drawings** menu entry is gone: the drawing tiles of the Dashboard open the first drawing of their kind, the viewer has a tab
for the others and a breadcrumb back (`/drawings` still lists them all).

## Switches and the class tree (0.10.8)

**One class per switch variable**: `LS` (level), `PS` (pressure), `PDS` (differential pressure), `TS` (temperature), `FS` (flow),
`ZS` (position). What the switch detects is the attribute **`switch_function`** (required; first in the form):
`high`, `high-high`, `low`, `low-low` (process switches) or `open`, `closed` (`ZS`). Not an attribute: the trip value — it is
an **alarm** (type H / HH / L / LL, consistent with the function: `check` warns otherwise) or a **threshold** of the control
model, so the behaviour `switch` now has `has_alarm`, `has_threshold`, `has_uom`, `has_state`. A limit switch with two
contacts (open and closed) is two `ZS` objects. The transmitter attribute `switch_point` is not shown on the switch classes (`extra_exclude`). Completeness (`v_alarm_missing`): a switch needs an alarm or a threshold in each state of its equipment; `ZS` needs none. The P&ID shows only the letters (`LS 001`); the interlock bubbles add the
function (`30010LS003` / `high-high`).

**Migration of the old classes** (`LSH`, `LSL`, `LSHH`, `LSLL`, `PSH`, `PSL`, `TSH`, `TSL`, `ZSO`, `ZSC`…): `init` changes the
LETTERS of the tags and keeps the number; where the number is already taken in the unit (LSH001 and LSL001 both want LS001)
the oldest active object keeps it and the others get the next free number (retired tags are moved too: numbers are never
reused). Every change is recorded in the table `tag_rename`. Then:

```
openpnid renames            # list old -> new
openpnid renames --apply    # rewrite the model files (class, switch_function, tags in alarms / setpoints / interlocks / loops) and the .drawio files
                            # (cell ids, layout kept); a <file>.pre-renames copy is kept; writes 00_management/tag_renames.json
```

Until `renames --apply` has been run, a model file with an old class or an old tag is still read (class converted at load, old tags resolved through `tag_rename`, warning); `pid` and `interlocks --drawio` **refuse to run** while a file still carries old tags (the hand layout of the drawing would be lost). Blueprints made with 0.10.7 are converted at import.
Manuals, I/O lists and documents made outside the toolchain still carry the old tags: `tag_renames.json` is the list.

**Class tree**: the class picker of the dashboard (new tagged item) is a tree category > family > class, each level a
`<details>` that opens into the next, with a search box; the class select of the form uses the same categories as option groups.
The tree is `class_tree` in `equipment_catalog.json` (categories: machines, vessels, separation, heat transfer, valves,
instruments, control, electrical, packages and filling); texts in the catalog sections `category` / `family`.
`LOOP` and `CALC` are under *control*, `MO` and `VSD` under *electrical*.

## P&ID (0.10.4; lines 0.11)

`openpnid pid` → `03_schematics/pid/<code>-PID-001.drawio`, sheets A4…A0 with ISO frame, zones and the title block of the
project (`project.json` › `drawings.title_block`; without it the 15P one of `openpnid/pid/a3_titleblock.json`; placeholders
filled from the database: client, project, cell, unit, title, drawing number, rev, created by = the user responsible (R) for
`pid` in the RASCI, date, sheet n / N). Pages (0.14.2, see *Sheets, settings, status and Virgil* below): the sheets of the
piping model (by default one per equipment), one or more `TYP <CODE>` pages per typical (**the pages to lay out**: labels
are the roles; framed in orange, `TYPICAL` on top), the instances drawn on the sheets as blocks **regenerated from the
typical pages** with the real tags (never edit them).
Objects: one symbol per tagged item with behaviour `in_pid` — class symbols from `openpnid/pid/symbols.json` (variants
chosen by the attribute `symbol` or `type`: `gear`, `plate`, `agitated`…), ISA bubbles for instruments (CALC = PLC
bubble, loop = shared display circle in a square), nozzles = the DB components of kind `nozzle` as small connectable circles on the symbol perimeter (absolute position inside the symbol: drag them where they are, they follow the symbol and are kept at every update — 0.10.6) (placed on
the symbol's own services when the role matches, else spread on the in / out side), typical ports as chevrons on the
left (in) and right (out). Layers: Equipment, Lines, Instrumentation, Notes, Sheet frame (locked). Layout kept at every
update (ids `o:<tag>`, `t:<CODE>:<role>`); new objects are placed in a grid, one row per equipment. **Process lines (0.11)**:
every active line of the piping model, from nozzle to nozzle through its in-line objects (ids `l:<number>:<segment>`), style
of the service (`line_styles.json`: colour, width by rank, dash), label = number or speaking name; an end on another page is an
off-page connector (`x:<number>:<side>`), a battery limit a terminal (`b:<page>:<code>`), both on the margins with their position
kept; TEE / RED as fitting symbols on the Lines layer; TYP pages draw the first instance's lines by role (`l:t:…`), instance
pages copy their waypoints. What is drawn by hand (cells, own layers, extra pages) and the title-block data typed in draw.io
are kept (0.10.15). **Signal lines (0.10.5)**: pv → loop → outputs from the database, dashed, split range ranges as labels,
waypoints kept; bubbles placed sensor-then-loop above the equipment. Export (PDF of all pages + SVG per page) through
draw.io desktop as for the other drawings. Not yet: legend page, line table on the sheet, blueprint layout layer, lines
registered from the drawing.

## Parts catalog (0.15.66)

`openpnid/parts.py`: catalogs as folders outside the project (`catalog_roots`, `catalogs`, `active_catalogs`, `get_catalog`),
`Catalog` (`nodes`, `resolve` with `origin` and `hash`, `tree`, `search`, `write` + `validate`, `duplicate`, `delete`/`restore`,
suppliers, fields, matching keys, `start_from_class`). Operations in `ops/parts.py` (group `parts`; an AI's writes become requests).
Dashboard: `webui/parts_page.py` (`get`, `post`). Corporate hook: `openpnid/parts_costing.py` (`get()`, `grey_box()`).

## Blueprints (0.10)

A blueprint is a typical detached from its project: `<CODE>.p15bp` (zip: `blueprint.json` = structure, components,
attributes, ports, metadata; `ctrl.json` = control rows per role; `README.md`). Library: `~/.local/share/openpnid/blueprints`
+ `toolchain.blueprints` in project.json + `P15_BLUEPRINTS`. `blueprint export CODE` writes it; `blueprint import FILE|CODE
[--as NEW] [--layers structure,components,attrs,ctrl]` writes the typical into `pfd_model.json` and the control rows into
`ctrl_model.json` (lower layers always included; imported attribute values are all `proposed` with source `blueprint`;
attribute keys and component roles unknown to the catalogs, states that do not exist, control rows that refer to objects
outside the typical are dropped with a list). `typicalize ID --code CODE` turns a plain equipment into a typical
(roles proposed from the class, tags kept, control references rewritten as `CODE.role`). The typical remembers its
origin (`origin` in the model, `typical.origin_*` in the database). Dashboard page **Blueprints**.

## Team and users (0.10, groundwork)

`team_model.json` (level TEAM): `users` and the `rasci` matrix on the PDP deliverables (R / A / S / C / I; the same
person may be R and A). Tables `project_user`, `rasci`; views `v_user`, `v_rasci`; the Responsible users become
resources of the Gantt. The **current user** (`P15_USER`, `~/.config/openpnid/config.json`, or the login name; chosen
in the dashboard header) is written in the `_meta` of every model file saved from the dashboard and in
`00_management/audit.jsonl`. Every model form carries the fingerprint of its file: a save on a file that changed
meanwhile (another tab, another user, a CLI write) is refused — reload and redo. No login, no permissions yet.

## Recorded balance (0.9, level BAL)

`balance_model.json`: `cases` (the operating cases live only here), `properties` (project additions or uom overrides of
`stream_properties.json` — **one uom per property**), `substances`, `streams` (`{NUMBER: {CASE: {property: value |
[value, source], composition: {SUBSTANCE: fraction}}}}`, PFD streams only), `consumptions` (`{EQUIPMENT_ID: {CASE:
{UTILITY: value | [value, source]}}}`). Sources `BOD | calc | assumption` (consumptions also `vendor`), default `calc`.
`check`: unknown property / substance and values on BFD streams are errors; mass fractions not summing to 1 and a mass
imbalance per equipment above 2 % (view `v_mass_closure`, from the recorded `mass_flow`) are warnings.
`streams --ods` → `04_lists/stream_list/<code>-STR-001.ods` (one sheet per case + Closure).

## Typicals and instances (0.9)

A **typical** is a block defined once in the PFD model (`typicals: [{code, name, sub: [{class, role, name with {n}, …}],
ports}]`) and instantiated by equipment rows `{"typical": "EVAP_STAGE", "n": 1}` with no `sub` of their own. At `load`
the master objects are expanded into every instance (names with `{n}` replaced; matching by (equipment, class, role) —
by name on the first load, so existing tags are kept), tags come from the unit counters as usual and are never reused.
Instances are always identical to the master: no per-instance deviation (make another typical). The control model
refers to the objects as `TYPICAL.role` (expanded on every instance, rows marked `from_typical`); a real tag on an
object of an instance is refused. Views `v_typical`, `v_typical_instance`, `v_typical_port`.

## Components of a tagged item and standard sets (0.9.3)

Every tagged item (vessel, pump, exchanger…) has **components**: nozzles, shaft, electrical and signal connections,
internals, spare parts, other. In the model: `components: [{"kind": "nozzle", "name": "N1", "role": "inlet",
"attrs": {...}}]`; the **role** comes from `component_catalog.json` (93 roles: `inlet`, `outlet`, `vent`, `overflow`,
`level_probe`, `drain`, `manway`, `shaft`, `power`, `sensor_signal`…, each with a kind and a direction). Names are
`N1, N2…` for nozzles (`SH#`, `EL#`, `SG#`, `IN#`, `SP#`, `OT#` for the other kinds): the role carries the meaning,
the name is only a label. The catalog says, per class, which components an object is expected to have: level **R**
(required — `check` warns, aggregated per class, when it is missing), **D** (default — created with the object in the
dashboard, removable), **O** (optional — offered by the "+ standard components of the class" button). Each kind has its
attribute keys (nozzle: `size`, `rating`, `connection`, `facing`, `blind`, `position`, `elevation`, `orientation`,
`projection`, `material`, `reinforcement`, `internal`, `line_number`, `note`), edited in the component form of the
dashboard; no coordinates for now (they will come with the 3D). Views `v_component`, `v_nozzle` (one row per nozzle
with its attributes as columns). The catalog is **provisional** (`gen/build_component_catalog.py`) until validated
through the review spreadsheet `gen/component_proposal.py` → `.ods` → `gen/make_component_catalog.py`.

## Ranged attributes (0.9.3)

Process attributes (flow, temperature, pressure, viscosity, power…) carry **design / target / min / max** instead of
one value: catalog keys flagged `range: true` (182 of 959 keys; the `x_design`/`x_min`/`x_max` keys of the proposal
were merged). JSON: `"flow": {"design": 400, "target": 350, "min": 20, "max": 400, "uom": "kg/h", "source":
"assumption", "status": "wip"}`; a plain `[value, uom, source, status]` is still accepted (= design). Line format in
the raw editor: `flow = 400 kg/h [assumption] (wip) target=350 min=20 max=400`. Columns `target`, `min`, `max` in
`attr` and `v_attr`; `tags --attrs` prints them in brackets; the web table shows four cells for a ranged key.

## Languages (0.9.1)

No translation ships yet, but the code is translatable: codes never change (`MO`, `mass_flow`, `RUN`), every program
text is a complete sentence through `_()` (UI language: `P15_LANG`, default `en`) or `for_lang()` (document language:
`project.language`), every catalog text (class descriptions, attribute help, options, properties, views, forms, PDP)
stays in the JSON catalogs and is shown through `ct()`, project data is never translated. How to add a language and
the rules for new code: `openpnid/i18n/README.md`.

## The operations (0.14)

`openpnid/ops/` is the one door for whatever changes a project from outside a form of the dashboard: the command line
(`openpnid do`), the MCP server (`openpnid mcp`), the approval of a request. `core.py` has the registry (`@op(name, kind,
summary, params, required)`), the `Workspace` (database + model files + actor; `save` goes through `ModelFile.save`, `load`
runs the same Load commands as the dashboard and takes the operation back when one fails) and `run()`, which never raises
for something the caller got wrong: it returns `{ok, changes, data, …}` or `{ok: false, error: {code, message}}`.

- `read.py`, `write.py`, `session.py`, `review.py`, `sheets.py`, `settings.py`, `setup.py`: the operations. A new one is a function `fn(ws, params, preview)` with the
  decorator; it appears by itself in `openpnid ops`, in the MCP tools and in `docs/AI_GUIDE.md` (`gen/make_ai_guide.py`,
  `--check` in the delivery checks).
- `removal.py`, `connections.py`, `guided.py`, `duplicate.py`, `join.py` (0.15.15: a valve between two lines): what the operations do to the model dicts — the same modules
  the dashboard uses (they lived in `webui/` up to 0.13; `webui/<name>.py` still imports them).
- `control.py` (0.15.134): `ctrl_upsert` — one row of the control model written by its key (keys and fields from `webui/forms.json`), the
  way the operations of the control model will write; `duplicate.py` also has `same_as_ctrl_rows` and `move_item` (an object to
  another equipment with its drivers and mounted objects; in another unit the Load gives them new tags, 0.15.140) — operations in `structure.py`
  (0.16.2: `item_move`, `equipment_split`, `drives_set`); `piping_ops.py` (0.16.1: `line_set`, `line_values_set`, `nozzle_attrs_set`);
  `balance_ops.py` (0.16.3: `stream_set`, `utility_add`, `substances_add`, `balance_set`, `consumption_set`); `blueprint_ops.py` (0.16.4:
  `blueprints`, `blueprint_show`, `blueprint_import`, `blueprint_export`, `typical_from_equipment` — over blueprint.py, files copied first).
- `requests.py`: what an AI asked and a person approves. `Actor.restricted` (an AI not yet approved) is what the limits test.
- Rules: an operation is a whole action of the user, not a field; kind `destructive` for whatever removes; error codes are
  stable, sentences go through `_()`; nothing in `ops/` imports the HTTP server.
- Still to move: the sequence save → Load of the dashboard's own handlers (`webui/server.py`) onto `ops/`.

## Sheets, settings, status and Virgil (0.14.2 – 0.14.5)

- **Sheets of the P&ID** — `pid/sheets.py`. The piping model keeps `sheets` (id `pid-S<nnn>` or the old `pid-<cellunit>`,
  `drawing_no`, `format`, `title`, `blocks` = `{equipment, part}`), `sheet_next` and `typical_sheets` (parts of a typical:
  `format`, `drawing_no`, `roles`). `complete()` runs at every Load of the piping model: migration (one sheet per equipment, the
  first of a unit keeps the page of the unit), validation, new equipment placed after their unit; the result is written back to
  the file. `apply_edits()` is what the tab Sheets and the operation `sheets_edit` change; `Plan` answers "which page is this
  object, port, part on" for the renderer, DEXPI and the off-page connectors; `report()` adds the fit check. Tables
  `pid_sheet`, `pid_sheet_block`, `typical_sheet`, `typical_sheet_role`, view `v_pid_sheet` (schema 0.14.2).
  `pid_drawio.py` draws the TYP pages first (they give the geometry of the instance blocks), then the sheets, then puts the
  pages in order; hand-drawn cells of a sheet that is gone go to a page `REMOVED <name>`.
- **Settings** — `settings.py`: `read()` (everything the tab shows), `apply(root, values, piping, user, ai, preview)` (checks,
  writes `project.json` with a `.bak` and an audit line, changes the piping model in memory), `title_block()` and
  `sheet_format()` for the renderer, `sync_project_row()` (the `project` row of the database follows `project.json`). The fields
  of the title block that follow the settings are `AUTO_FIELDS` in `pid_drawio.py`; `p15_auto` on each page records the value
  last written, so a value typed by hand in draw.io wins. An AI cannot change the section `computer`.
- **Status** — `status.py`: `stats()`, `progress()`, `missing()` (each with a link to the page where it is done), `alerts()`
  (Check, AI requests, models changed or with skipped records, outputs to regenerate from `webui/cards.output_states()`, sheets
  that do not fit), `report()`. The operation `status` returns progress, missing, alerts and `next`.
- **Virgil** — `virgil.py`: `STEPS`, `state()` / `set_state()` (`project.json` › `virgil`: `open`, `done`, `hide_next`),
  `next_step()` (the order of the work, from the database and the freshness of the outputs). The pages are
  `webui/virgil_tab.py`; every step saves through `settings_set`. Since 0.15.2 Virgil sets up the project only (goal, project,
  title block); the pieces of the plant are made on their own pages (`virgil.PAGES`, also the links of the workflow steps).
  The operations `ops/setup.py` (`units_add`, `cases_add`, `states_add`, `states_delete`, `piping_setup`, `users_add`) stay for the command
  line and an AI.
  `create_project()` writes `virgil.open = true`; `GET /` redirects to `/virgil` once.

## Plugins (0.15.124)

The guide for those who write a plugin is [PLUGINS.md](PLUGINS.md) (0.16.14), with the example `examples/plugin_example` and its test
`tests/test_plugin_example.py`. What follows is the map of the code.

`openpnid/plugins.py` — the one door: entry point group `openpnid.plugins` (and `OPENPNID_PLUGINS=module:attr,…` for development and
the tests). `discover()` loads each, checks its `MANIFEST` (`check_manifest`: name, `plugin_api` ≤ `PLUGIN_API` = 1, `core_min` /
`core_max`, `rights` among `RIGHTS`, `policy` reserved, never `classes`, an offer needs its right) and keeps the reason of a refusal;
nothing raises. Installed ≠ active: `config.json › plugins` of the user (`set_active`, Settings › Plugins, `openpnid plugins
enable|disable`). `offered(what)` gives the object an active plugin offers for an extension point — `phase_policy.get()` and
`parts_costing.get()` ask it after their own entry point groups. `Context(root, plugin)` = `read()` (read operations, right `read`) and
`run()` (operations, right `propose`) as `plugin:<name>`; `ops.core.Actor.is_ai` is true for `plugin:` too, so every limit of an AI
applies (the same checks). The Check: `ops.read.plugin_warnings`. Tests: `tests/test_plugins.py` with the fake ones of
`tests/fake_plugins.py`. Step 2 (0.15.125): offers `operations` (`plugins.operations()` → `Op` named `<plugin>.<name>`, kind
read only, the function gets the `Context`; `core.run` finds them by the dot, `describe_ops(with_plugins=True)` for `openpnid ops` and
MCP, the guide stays the core's), `checks` (`check_findings` → warnings `[<plugin>] …` in `plugin_warnings`), `help` (`help_dirs`
→ `webui.help.chapters`); 0.15.126: `review_rules` (`design_rules._plugin_rules`: ids `<plugin>.…`, level `plugin:<name>` between the
standard and the library, never a core id); 0.15.129: `pages` (`plugins.pages()` / `render_page()`, routes `/plugin/<name>/<path>` in
`webui/plugin_pages.py`, a link per plugin in `App.page`'s menu; a page reads, its failure shown in its place) and `exports` (rights
`extend` + `data`: `run_export()` gives `fn(context, folder)` the folder `plugins/<name>/` of the project — `Context.folder` — refuses a
name outside it, lists the files written or changed and writes an audit line; `POST /plugin/<name>/export`, `openpnid plugins export`).
The corporate package is also found through `openpnid.plugins` (its own groups are still read first).
The core never imports a plugin by name.

## The menu File (0.15.131)

`webui/file_menu.py`: `menu(code)` (a `<details>` at the left of the header of `App.page` and of the chooser: New project…, Open
project…, Recent projects from the registry, Create a fork… → `/save-as`, Close project → `POST /close-project`), `panel()` and
`listing()` (the folders drawn by OpenPnID — the browser's picker gives no path — hidden ones left out, `project.json` marked, roots =
home and the drives of Windows), `new_folder()`. Global routes `/folders` (an administrator with `--auth`), `/folders/new`,
`/close-project` (`prj.unmark_open`, the App forgotten). `save_as_form(..., parent=)` proposes `<parent>/<folder>_fork`. Operations
`ops/projects.py`: `project_fork` (the engine of `project_copy.save_as`), `project_open` (read), `project_close`. Tests:
`tests/test_file_menu.py`.

## Proposal of a new class (0.15.130)

`openpnid/class_proposal.py`: `SECTIONS` (the eight boxes and what each asks), `catalog()` (codes, instruments, family from
`class_tree`, DEXPI class, the values of the attributes `…type`), `closest()` (same words / a type / family / DEXPI), `build()` (flat
values → the file, `openpnid_class_proposal: 1`; attribute lines `key; unit; a/b; required; default=…; safety`, nozzle lines
`role; dir; count; description`), `problems()` (errors stop, warnings go into the file), `write()` (`00_management/class_proposals/`,
never over a file). Page `webui/class_proposal_page.py` (`/propose-class`, `/propose-class/file`), operations `ops/classes.py`
(`class_closest` read, `class_propose` write — in `assistant.NOT_PROPOSED`: it touches nothing of the project). The draft for the
maintainers: `gen/class_proposal.py FILE --code XXX` (the code is theirs). Issue template `.github/ISSUE_TEMPLATE/new_class.yml`.
Tests: `tests/test_class_proposal.py`.

## Updates (0.15.127)

`openpnid/updates.py` — asked, never automatic. `choice()` / `set_choice()`: `config.json › update_check` = `ask` (default) |
`at_start` | `never`. `State` (one per process, `STATE`): `start()` is called by `webui.server.serve()` — the question (`asking`),
one check in a thread (`at_start`) or nothing. `check(fetch)` reads `RELEASES_API` (the latest release of `openpnid/openpnid`;
`OPENPNID_UPDATE_URL` changes it) with `fetch_json` (User-Agent only). `install_kind()`: `clone` (git pull --ff-only), `folder`
(the `.zip` asset of the release, SHA-256 from the asset `digest` or a `SHA256SUMS` asset, unpacked, version checked, copied over
with `_copy_over`), `package` (refused with what to do). `apply()` / `go_back()` keep `<user data>/updates/previous.json` and the copy
`previous-<version>/`; `pip install -e` only when `pyproject.toml` changed. `restart_process()`: `os.execv` of the same command, or
exit code 3 when `OPENPNID_LAUNCHER=bat` (`start-windows.bat` loops on it). Dashboard: `webui/updates_page.py` (`banner()` on every
page and on the chooser, page `/updates`, `restarting_page`), routes `/updates/answer|check|apply|back` in
`Handler._post_updates` (Update and Back: an administrator with `--auth`), `Handler.restarter` replaceable in the tests. Projects:
`backup_before_upgrade()` called by `ProjectDB.create()` before a migration of an existing database — SQLite backup + `project.json`
+ model files in `<user data>/backups/<code>/<date>_schema_<old>/`. Command `openpnid update [--apply | --back | --choice C]`.
Tests: `tests/test_updates.py` (a GitHub of their own: no network).
0.15.128: `note_version_seen()` (`config.json › seen_version`) → `State.updated_from`, the line *OpenPnID was updated from … to …*
and *What is new since …* on `/updates` (`updates_page.notes_between`, from the changelog for the user: `CHANGELOG.md` of the public
repository). In the development repository every entry of the technical changelog carries a block `User:` from which that file is
written.
