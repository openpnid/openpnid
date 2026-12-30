---
title: Plugins
summary: Python packages that add to OpenPnID — how they are found, why installed is not active, the rights a plugin asks for and what it can never do, for those who use plugins and those who write them.
group: Building the project
---

# Plugins

**The core keeps the data, the plugins do things.** A plugin is a Python package that adds something to OpenPnID: a rule for the phases of a project, the corporate functions of the parts catalog, operations that read the project and produce something (a report, an export), checks and design rules of its own and chapters of the help — and, later, pages of the dashboard. It is a **guest**: it reads, proposes and adds; it never decides for you and never touches what keeps the data right.

## Using a plugin

1. **Install** it as any Python package, in the same environment as OpenPnID (`pip install` the package its author gives you).
2. **See it**: `openpnid plugins` lists every plugin installed, its version, the rights it asks for and its state; the tab **Settings › Plugins** shows the same.
3. **Activate it** on this computer: **Activate…** in Settings shows the rights it asks for — the internet and the programs of your computer in red — and activates it when you confirm; on a terminal `openpnid plugins enable NAME` prints the rights and asks you to type `yes`. **Installed is not active**: a plugin you did not activate does nothing.
4. **Restart the dashboard** to use all it offers. **Switch off** (Settings) or `openpnid plugins disable NAME` stops it at once; nothing of the project is lost.

What an active plugin offers appears where it belongs, always with its name: its **pages** under a link with the name of the plugin in the menu of every page of a project (they read the project and show what the plugin computes), its **exports** on the first of those pages — **Export** writes the files in the folder `plugins/<name>/` of the project, and only there; the message names the files (`Export {export} of the plugin {name}: {n} file(s) in plugins/{name}`), a line goes to the audit trail; on a terminal `openpnid plugins export NAME` lists them and `openpnid plugins export NAME EXPORT` runs one in the project of the folder — its operations in `openpnid ops`, its warnings in the Check, its rules on the page Design rules, its chapters in the help, its importers on the page [Import from a file](page:/import-file). The corporate package of OpenPnID is listed among the plugins too.

The list of the active plugins belongs to the computer (your `config.json`), not to the project. A project that says it uses a plugin (`plugins` in `project.json`) and is opened where that plugin is not active opens all the same: the Check says *the project uses the plugin …, not active on this computer*; the data are kept.

**Installing a plugin means trusting who wrote it**, as for every program: it runs in the same process as OpenPnID. The rights are a contract, the doors it is given and the audit trail that shows what it did — not a cage.

## The rights

| Right | What it allows |
|---|---|
| `read` | read the project, through the operations that read |
| `propose` | change the project, only through the operations, as `plugin:<name>` with the **limits of an AI** ([Working with an AI](help:ai#what-it-can-never-do-on-its-own)): its values are `proposed`, never `confirmed`; a removal becomes a request a person approves; never tags, classes, the hierarchy or a safety value; every save in the audit trail with its name |
| `extend` | add operations, checks, review rules, chapters of the help, exports, pages — named after the plugin, never in place of those of OpenPnID |
| `data` | keep data of its own in its folder `plugins/<name>/` of the project — never in the database or in the model files |
| `network` | use the internet (OpenPnID itself loads nothing from the internet, apart from the update check you say yes to: a plugin that does says so) |
| `run_programs` | start other programs of the computer (bridges to a simulator, to a 3D program) |
| `drawing_engine` | draw the drawings in place of draw.io (one per project) |
| `policy` | decide what a person may do with phases and documents — reserved to the corporate package of OpenPnID |

A right that is not asked for is not given. **What a plugin never does, whatever it asks for:** change the hierarchy cell → unit → equipment → item or the format of the tags; give, change, renumber or reuse a tag; **add or change a class** (a class comes with its drawing, its nozzles and its datasheet: it enters only the standard catalog — for a name of your own use the client tag, for an apparatus the catalog lacks [propose a new class](help:tags-and-classes#propose-a-new-class)); write `confirmed` or change a value a person confirmed or a safety value; delete without the trash and a person's approval; change the database or the model files outside its own space; switch off or hide an operation, a check, a rule or a limit of OpenPnID; sign with the name of a person.

## When a plugin cannot be used

A plugin that cannot be loaded, that needs a newer OpenPnID (or a newer `plugin_api`), that is made only for older ones, that asks for a right that does not exist or is reserved, or that offers classes, is **listed with the reason and not used**: the program goes on. A plugin you activated that cannot be used any more is a warning of the Check.

| You see | What to do |
|---|---|
| `it needs plugin_api {need}, this OpenPnID speaks {api}: update OpenPnID` | update OpenPnID, or install an older version of the plugin |
| `it needs OpenPnID {need} or newer, this is {have}: update OpenPnID` | update OpenPnID |
| `it is made for OpenPnID up to {max}, this is {have}: update the plugin` | ask its author for a new version |
| `it could not be loaded: …` | the plugin itself is broken: the message is its error; tell its author |
| `it offers new classes: a plugin never adds classes …` | nothing to do on your side: such a plugin is never used |
| `it asks for the right {right}, reserved to the corporate package of OpenPnID` | nothing to do on your side: such a plugin is never used |
| `plugin {name}: rule {id} left out — the rules of a plugin are named '{name}.…' and only add` (page Design rules) | a rule of the plugin has a name of OpenPnID or of another level: tell its author |
| `operation '…' left out: …` (in `openpnid plugins --json`, `notes`) | an operation the plugin offers does not fit (a name with capitals or spaces, or one that would change the project): tell its author |
| `page '…' left out: …` / `export '…' left out: …` (in `notes`) | a page or an export the plugin offers has a name that does not fit, or comes twice: tell its author |
| `the page of the plugin {name} failed: …` (in place of the page) | the plugin broke while making the page: the message is its error; tell its author — the rest of the dashboard is not touched |
| `the export {export} of the plugin {name} failed: …` | the plugin broke during the export: what it wrote so far is in `plugins/{name}/`; tell its author |
| `the export {export} of the plugin {name} names files outside its folder plugins/{name}/: … — a plugin writes only there` | the plugin wanted to write somewhere else: refused; tell its author |
| `the plugin {name} offers no export {export} (or it is not active on this computer)` | check the name with `openpnid plugins export NAME`, or activate the plugin |
| `No page {path} of an active plugin {name}.` | the address names a page the plugin does not offer, or the plugin is not active |
| `it offers exports without asking for the right data` | nothing to do on your side: an export writes files, so it needs the right `data`; tell its author |
| `another plugin has the same name` | two packages give the same plugin name: uninstall one |
| `plugin {name}: activated on this computer but not used — …` (Check) | read the reason; switch it off in Settings, or install a version that fits |
| `the project uses the plugin {name}, not active on this computer: …` (Check) | install and activate it here, or go on without what it does |
| `enabling a plugin asks a person for confirmation: run it on a terminal, or add --yes` | `openpnid plugins enable NAME` on a terminal, or in Settings |

## Writing a plugin

A plugin is a package with an entry point of the group `openpnid.plugins`:

```
[project.entry-points."openpnid.plugins"]
acme = "acme_openpnid:plugin"
```

The object named there carries a `MANIFEST` — `name` (lower case letters, digits, `_`), `version`, `plugin_api` (`1`), `core_min` (and `core_max` if needed: versions of OpenPnID), `rights`, `offers`, `licence`, `author`, `requires` — and a factory for each thing it offers: `phase_policy` (with the right `policy`) and `parts_costing` (with the right `extend`), the same objects the two extension points of before took (they are still read from their own entry point groups); with the right `extend`, also `operations` — a list of `{name, summary, params, required, fn}`: each becomes the operation `<plugin>.<name>`, listed by `openpnid ops` and given to an AI through the MCP server (not in the guide for an AI, which is OpenPnID's), and it **reads**: `fn(context, params)` returns `{data: …}`; an operation of a plugin that would change the project is left out, the plugin changes it with `run` as `plugin:<name>` — `checks` — a function `(context) -> [messages]`: each message is a warning of the Check that starts with `[<plugin>]` — `review_rules` — design rules in the format of a level of `design_rules.json` (`{"classes": {"TK": {"<plugin>.<id>": {…}}}}`): each id starts with the name of the plugin, they come between the standard rules and your library (which can switch them off), and a rule of OpenPnID is never changed, switched off or replaced by a plugin — and `help` — a folder of chapters with the front matter of the help, named `90-<plugin>-<topic>.md`, shown in the help while the plugin is active — `pages` — a list of `{path, title, fn}`: each is the page `/plugin/<name>/<path>` of the dashboard (the first one, or `path` empty, under the link in the menu), `fn(context, query)` returns the HTML of its body, and a page reads: it does not take forms — and `exports` (with the rights `extend` **and** `data`) — a list of `{name, title, fn}`: `fn(context, folder)` writes its files in `folder` = `plugins/<name>/` of the project (also `context.folder`) and returns their names; a name outside that folder makes the export fail. — and `importers` (with the rights `extend` **and** `data`) — a list of `{name, title, extensions, fn}`: `fn(context, source, folder)` reads the file `source` (a PDF, an image…) and writes what it finds as DEXPI 2.0.1 in `folder` = `plugins/<name>/`, returning that file's name; OpenPnID reads it as a proposal ([Import from a file](help:dexpi#import-from-a-file-a-pdf-an-image)), every value proposed. For development, `OPENPNID_PLUGINS=module:attribute` gives a plugin to the program without installing it. What a plugin is given is a **context**: `read(operation, params)` for the operations that read and `run(operation, params, preview)` for the others, as the actor `plugin:<name>` — no database object, no files. `plugin_api 1` does not change in a way that breaks a plugin; what goes away stays *deprecated* for at least two minor versions. A plugin given to others carries a licence compatible with the AGPL of OpenPnID. **A guide step by step for developers is `docs/PLUGINS.md`**, with a complete plugin to copy in `examples/plugin_example` (an operation, a check, a review rule, a chapter of the help, a page and an export); the map of the code is in `docs/DEVELOPER.md`.
