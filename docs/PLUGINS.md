# Writing a plugin for OpenPnID

A step-by-step guide for developers. A **plugin** is a Python package that adds something to OpenPnID — an operation an AI or a
script can call, a check, rules of good practice, a chapter of the help, a page of the dashboard, an export — without changing the
program. The help chapter *Plugins* says how a person installs, activates and switches one off; this guide says how to write one.

**The core keeps the data, the plugins do things.** A plugin is a guest: it reads the project, and when it changes something it does
it through the same door as an AI — the operations — under its own name, with every value *proposed* until a person confirms it.

A complete, working plugin to copy is in [`examples/plugin_example`](../examples/plugin_example): it counts the tagged items per
class, and offers one of each thing described below. Its test (`tests/test_plugin_example.py`) runs with the tests of OpenPnID, so
the example keeps working with every version.

## 1. The package

A plugin is an ordinary Python package with an **entry point** of the group `openpnid.plugins`:

```toml
[project]
name = "openpnid-example-summary"
version = "1.0.0"
license = {text = "AGPL-3.0-or-later"}

[project.entry-points."openpnid.plugins"]
example_summary = "openpnid_example_summary:plugin"
```

The object the entry point names (here the class `plugin` of the module `openpnid_example_summary`) carries the **manifest** and one
factory for each thing the plugin offers. OpenPnID never imports a plugin by name: it finds it through the entry point.

Start from the example:

```
cp -r examples/plugin_example ~/dev/my-plugin
cd ~/dev/my-plugin
# rename the folder openpnid_example_summary, the name in MANIFEST and the entry point
pip install -e .              # in the same environment as OpenPnID
openpnid plugins              # it is listed: installed, not active
```

## 2. The manifest

```python
MANIFEST = {
    "name": "example_summary",          # lower case letters, digits and _, starting with a letter; unique
    "version": "1.0.0",
    "plugin_api": 1,                    # the interface of OpenPnID it speaks (this guide: 1)
    "core_min": "0.16.0",               # the oldest OpenPnID it works with; "core_max" when it must stop at a version
    "rights": ["read", "extend", "data"],
    "offers": ["operations", "checks", "review_rules", "help", "pages", "exports", "importers"],
    "licence": "AGPL-3.0-or-later",
    "author": "…",
    "requires": [],                     # other plugins it needs
}
```

A plugin whose manifest does not fit — a `plugin_api` newer than the program's, a `core_min` newer than the program, a right that
does not exist or is reserved, an offer of new classes — is listed with the reason and **not used**; the program goes on.

## 3. The rights

A right that is not asked for is not given. The person sees them before activating the plugin (the internet and other programs in
red).

| Right | What it allows |
|---|---|
| `read` | read the project, through the operations that read (`context.read`) |
| `propose` | change the project through the operations (`context.run`), as the actor `plugin:<name>`, with the limits of an AI |
| `extend` | add operations, checks, review rules, chapters of the help, pages, exports — always named after the plugin |
| `data` | write files of its own in the folder `plugins/<name>/` of the project, and only there (needed by `exports`) |
| `network` | use the internet (OpenPnID itself reaches nothing, apart from the update check a person says yes to) |
| `run_programs` | start other programs of the computer (a simulator, a 3D program) |
| `drawing_engine` | draw the drawings in place of draw.io |
| `policy` | decide what a person may do with phases and documents — reserved to the corporate package of OpenPnID |

**What a plugin never does, whatever rights it has:** change the hierarchy cell → unit → equipment → item or the format of the tags;
give, change, renumber or reuse a tag; add or change a class (a class comes with its drawing, nozzles and datasheet: it enters only
the standard catalog — the page *Propose a new class* is the way); write `confirmed`, or change a value a person confirmed or a safety
value; delete without the trash and a person's approval; open the database or the model files; switch off or hide an operation, a
check, a rule or a limit of OpenPnID; sign with the name of a person.

## 4. The context

Everything a plugin does with the project goes through the **context** the program gives it — never a database object, never a file
of the project:

```python
r = context.read("equipment", {})                    # an operation that reads (right read)
if r["ok"]:
    for eq in r["data"]["equipment"]:
        ...
r = context.run("attrs_set", {"tag": "30010PU001", "attrs": {"head": [30, "m"]}, "source": "vendor"},
                preview=True)                        # any other operation (right propose), first as a preview
```

`context.run` works as `plugin:<name>` with the limits of an AI: what it writes is **proposed**; a removal becomes a request a person
approves; it never touches tags, classes, the hierarchy or a safety value; every save goes to the audit trail with the name of the
plugin. `context.folder` is `plugins/<name>/` of the project (right `data`).

The operations are listed by `openpnid ops` and explained by `openpnid ai-guide` (the guide written for an AI is also the best
reference for a plugin: same operations, same answers). Every answer is `{"ok": …, "data": …, "changes": …, "warnings": …}`, or
`{"ok": false, "error": {"code": …, "message": …}}`.

## 5. What a plugin can offer

Each offer is a factory on the plugin object, named as in `offers`. All of them need the right `extend`, except where said.

### `operations`

```python
def _class_count(context, params):
    ...
    return {"data": {"classes": rows, "total": n}}

def operations():
    return [{"name": "class_count", "summary": "how many tagged items of each class",
             "params": {"unit": {"type": "string", "description": "cell + unit, e.g. 30010"}}, "required": [],
             "fn": _class_count}]
```

Each becomes the operation `<plugin>.<name>` — here `example_summary.class_count` — listed by `openpnid ops`, run by
`openpnid do example_summary.class_count`, and given to an AI through the MCP server. An operation of a plugin **reads**: one that
says it changes the project is left out. To change the project, a plugin calls `context.run` (right `propose`) from its own code.

### `checks`

```python
def checks():
    return lambda context: ["equipment 30010 Feed tank: no description"]
```

Each message becomes a warning of the Check, shown as `[<plugin>] …`. A check never removes or hides one of OpenPnID.

### `review_rules`

```python
def review_rules():
    return {"classes": {"PU": {"example_summary.pump-spare": {
        "type": "text_only", "severity": "info", "draft": True,
        "title": "Is a spare pump needed?", "why": "…"}}}}
```

Rules of good practice in the format of a level of `design_rules.json` (help chapter *Design rules*). Each id starts with the name of
the plugin; they come between the standard rules and the company library, which can switch them off. A rule of OpenPnID is never
changed or replaced by a plugin.

### `help`

```python
def help():
    return Path(__file__).resolve().parent / "help"
```

A folder of chapters `90-<plugin>-<topic>.md` with the front matter of the help (`title`, `summary`, `group`), shown in the help while
the plugin is active.

### `pages`

```python
def pages():
    return [{"path": "", "title": "Items per class", "fn": lambda context, query: "<p>…</p>"}]
```

Each is the page `/plugin/<name>/<path>` of the dashboard (the first one under a link with the plugin's name in the menu). `fn` returns
the HTML of the body. A page reads: it does not take forms. A page that fails shows its error in its place; the rest of the dashboard
is not touched.

### `exports` (rights `extend` and `data`)

```python
def exports():
    return [{"name": "class_count", "title": "Items per class (CSV)", "fn": _export}]

def _export(context, folder):
    (folder / "class_count.csv").write_text("…", encoding="utf-8")
    return ["class_count.csv"]
```

**Export** on the first page of the plugin, or `openpnid plugins export <plugin> <export>`, runs it: `folder` is `plugins/<name>/` of
the project; a name given back outside that folder makes the export fail. A line goes to the audit trail.

### `phase_policy` and `parts_costing`

The two extension points used by the corporate package of OpenPnID (`phase_policy` needs the right `policy`, reserved to it). They
are described in `docs/DEVELOPER.md`.

## 6. Try it without installing

```
export OPENPNID_PLUGINS=openpnid_example_summary:plugin      # module:attribute, comma-separated for several
export PYTHONPATH=~/dev/my-plugin
openpnid plugins                                             # listed, with its rights and state
openpnid plugins enable example_summary                     # shows the rights, asks for yes
openpnid do example_summary.class_count                      # in a project folder
openpnid web                                                 # restart the dashboard: the page, the Check, the help
```

`OPENPNID_PLUGINS` gives a plugin to the program for development and tests. Write your tests as `tests/test_plugin_example.py` of
OpenPnID does: a project made with `openpnid new` in a temporary folder, the plugin activated, each offer called.

## 7. Give it to others

- A package on PyPI or a git repository: the user runs `pip install …` in the environment of OpenPnID, then activates it.
- A **licence compatible with the AGPL** of OpenPnID (the plugin runs in its process); say it in `licence`.
- **Compatibility**: `plugin_api 1` does not change in a way that breaks a plugin; what goes away stays *deprecated* for at least two
  minor versions of OpenPnID. Set `core_min` to the version you tested with.
- Say in your README which rights the plugin asks for, and why.

## 8. A plugin that reads drawings: `importers` (rights `extend` and `data`)

A reader of P&IDs — from a PDF, an image, the file of another tool — is an **importer**. It writes what it finds as **DEXPI 2.0.1**,
the open exchange standard, in the folder of the plugin; OpenPnID reads that file as a **proposal**. A reading in DEXPI works with
every DEXPI tool, not only with OpenPnID: nobody is locked in.

```python
def importers():
    return [{"name": "pdf_reader", "title": "P&ID from a PDF", "extensions": [".pdf"], "fn": _read}]

def _read(context, source, folder):
    # read the drawing `source`; write the plant found as DEXPI 2.0.1 in `folder` (plugins/<name>/)
    out = folder / (source.stem + ".dexpi.xml")
    out.write_text(dexpi_xml, encoding="utf-8")
    return out.name                     # the file it wrote, inside its folder
```

The person picks the importer and the file on the page **Import from a file** (also linked from the page DEXPI): **Read** runs it and
shows what would be added — equipment with their nozzles, valves, instruments, lines, and the notes of the reading — and changes
nothing; **Import** writes it into the model files of a unit and loads them. An AI does the same with the operations `importers`,
`file_import` (preview first) and, for a DEXPI file already in the project folder, `dexpi_import`.

What comes in is never a decision: every attribute value of a reading is written **proposed**, with the source `assumption`,
whoever presses Import — a person confirms it on the form of the object. The client tags of the drawing are kept as `tag_client`;
the tags are given by OpenPnID. What DEXPI 2.0.1 carries and what the import reads is in the help, chapter *DEXPI*. The example
plugin has an importer that takes a DEXPI file as it is: copy it and put your reader in `_import`.
