---
title: Projects of older versions
summary: What happens when a project made with an older version is opened: the name p15chain, old switch classes and their tags, files without tags, old unit codes, old blueprints.
group: Reference
---

A project started with the current version needs nothing of this chapter. It collects, in one place, what the program does with the files of **older versions** — each change is made once, by itself or by one command, and never touches an identity without saying so. The history of the versions is in `CHANGELOG.md`, in the folder of the program.

::: quick
**Opening an old project**

1. Update the program ([Installation](help:installation#update)) and open the project: the database is brought up to date by itself (`Database upgraded from schema … to … (nothing is renumbered)`).
2. **Load** the models in order. Read the output: an old form that is still understood is loaded with a warning that names the command to run.
3. If it says so, run `openpnid renames --apply` (old switch tags) before generating the P&ID or the interlock drawing.
4. `openpnid verify` at the end: the files and the database agree.
:::

## The name and the folders

OpenPnID was called **p15chain** up to version 0.11.13. The old command `python3 -m p15chain …` no longer answers: write `openpnid …` (or `python3 -m openpnid …`) in your scripts. The environment variables `P15_PROJECT`, `P15_USER`, `P15_LANG` and `P15_BLUEPRINTS` are read when the new ones (`OPENPNID_…`) are not set, and at its first start the program copies the user folders of p15chain (known projects, configuration, blueprint and pipe-class libraries) into its own. Some names inside the files keep the old prefix and always will, because drawings and libraries made before must still open: the attributes `p15_type` and `p15_ref` of the cells of a drawing, the extension `.p15bp` of a blueprint, the cookies `p15_sid` and `p15_user` of the dashboard.

## The database and the history moved out of the project folder

Up to 0.12.4 the database was a file in the project folder, and up to 0.12.5 the history of the snapshots was a `.git` folder inside it. Both are now in the data folder of each computer ([Installation](help:installation#where-things-are-kept)), because a tool that synchronises a project between two computers breaks them. Nothing has to be done: a database found next to `project.json` is copied to the data folder at the first opening (the original stays there, renamed `….from-project-folder.db`) and its tags are written into the model files at once; a `.git` of an older version found in the project folder is moved to the new place at the first snapshot (if it is damaged it is set aside as `….broken-<date>.git` and a new history starts).

## Files that do not record the tags

Since 0.12.5 the Load writes every identity into the model files — the tag of each item, the id of each equipment, the number of each line, what was retired and the counters — so that any computer rebuilds the same database from them ([Concepts](help:concepts#model-files-database-drawings)). A PFD model of before has none of this:

- on the computer that **has the old database**, the tags are written into the file at the first opening or at the first Load;
- on a computer **without that database** nothing is built, because the tags would be numbered again in the order of the file: the dashboard says so, and `openpnid load` refuses the PFD model the same way. Open the project first on the computer that has its database, let the synchronisation finish, then open it here. Only for a project that has no database anywhere any more, `openpnid load <pfd model> --force` accepts a new numbering.

Until the first Load, Check says `the PFD model does not record the tags yet (a file of before 0.12.5): Load the PFD model once, on this computer`.

## Units written without the cell

A model made before 0.11.3 names the unit of an equipment by its three digits alone (`010`). The next **Load** rewrites it as cell + unit (`30010`) when only one cell has that unit, and stops with `unit '010' exists in more than one cell — write it as cell + unit (e.g. 30010)` when two cells have it. The cells of a BFD or PFD drawing made before have the ids `u-010`: the first update renames them to `u-30010` and keeps their position.

## Loops in the control model

Before 0.10.5 the loops were a section `loops` of the control model. It is not loaded any more — `'loops' in the control model are no longer loaded: pv and outputs are fields of the LOOP object in the PFD model` — : write `pv` and `outputs` on the `LOOP` item ([PFD model](help:pfd-model#loops-and-calculated-variables)). The old classes `TIC`, `LIC`… are read as `LOOP`, with the warning `{name}: class {cls} is now LOOP (the tag letters come from the pv sensor)…`.

## Old switch classes and their tags

Version 0.10.8 replaced the old switch classes (`LSH`, `LSL`, `LSHH`, `LSLL`, `PSH`, `ZSO`…) with one class per variable (`LS`, `PS`, `TS`, `FS`, `PDS`, `ZS`), the function being the attribute `switch_function`; see [Switches](help:switches). The letters of the tags changed, so tags that were printed, written in manuals and used in the model files are now different. When you open an older project, `openpnid init` does the migration in the database and prints one line per switch (`Switch 30010LSL001 -> 30010LS002  (number changed: already taken)`) and:

`Tags changed: now run  openpnid renames --apply  (model files and drawings still carry the old tags; do not run pid / interlocks --drawio before)`

Every change is recorded in the database table `tag_rename` (old tag, new tag, why, status). You see it with:

```
openpnid renames            # list: old tag -> new tag (+ number changed / retired tag)
openpnid renames --apply    # carry the new tags into the project files
openpnid renames --json FILE   # also write the list to FILE
```

`renames --apply` rewrites, in **one pass**, every old tag it finds in the five model files and in all the `.drawio` files of `03_schematics` (cell ids included, so the layout of the drawings is kept). It also converts the old classes of the PFD model to the new class plus the attribute `switch_function`. Before it changes a file it keeps a copy `<file>.pre-renames` (once: the copy of the first run is never overwritten). It writes `00_management/tag_renames.json` with the full list for the documents made outside the toolchain (manuals, I/O lists, vendor files: they still carry the old tags). Running it again is harmless: the old tags are no longer there and it reports `Applied: … tags, 0 objects converted, files changed: —`.

| Old class | New class and function | | Old class | New class and function |
|---|---|---|---|---|
| `LSH`, `LSHH` | `LS` `high`, `high-high` | | `TSH`, `TSHH` | `TS` `high`, `high-high` |
| `LSL`, `LSLL` | `LS` `low`, `low-low` | | `TSL`, `TSLL` | `TS` `low`, `low-low` |
| `PSH`, `PSHH` | `PS` `high`, `high-high` | | `FSH`, `FSHH` | `FS` `high`, `high-high` |
| `PSL`, `PSLL` | `PS` `low`, `low-low` | | `FSL`, `FSLL` | `FS` `low`, `low-low` |
| `PDSH`, `PDSL` | `PDS` `high`, `low` | | `ZSO`, `ZSH` | `ZS` `open` |
| | | | `ZSC`, `ZSL` | `ZS` `closed` |

In the PFD model form an old class that is still in the file stays visible, in a group *obsolete*, as `{code} — obsolete, use {new}`, so that saving the item does not blank it.

::: detail
**What happens before you apply**

- A PFD model with an old class is still read: the class is converted at load, with a warning such as `Very high level: class LSHH is now LS with switch_function 'high-high' — run: openpnid renames --apply (tags and model files)`. A new object of an old class gets a new tag.
- A control model that still has old tags is still read, because the load resolves the old tags through `tag_rename`; it warns `{n} tag(s) of the file are from before the 0.10.8 migration ({sample}) — run: openpnid renames --apply`.
- **`pid` and `interlocks --drawio` refuse to update an existing drawing** while a model file or a drawing still carries an old tag, because the hand layout would be lost. The message is `tags were changed by the migration and these files still carry the old ones: {files} — run  openpnid renames --apply  first (otherwise the hand layout of the drawing is lost)`. The BFD and PFD drawings are not blocked.
- When two old classes want the same number (`LSH001` and `LSL001` both become `LS001`), the active object with the lowest old number, and then the oldest, keeps it; the others get the next free number of the new class. A retired tag is moved too (and marked *retired tag* in the list). Numbers are never reused, so this is also how the new counter is set.
:::

::: example
**A feed tank migrated from the old switch classes**

The project had, in unit 30010 "Feed", a high-level switch `30010LSH001`, a low-level switch `30010LSL001` and a very-low switch `30010LSLL001` that was already retired.

1. Install the new toolchain and run `openpnid init`. It prints `Switch 30010LSH001 -> 30010LS001`, `Switch 30010LSL001 -> 30010LS002  (number changed: already taken)` and the line asking you to run `renames --apply`.
2. Run `openpnid renames`. You read the list; the retired switch is `30010LSLL001 -> 30010LS003  (number changed: already taken)  [retired tag]`.
3. In the dashboard press **Load** on PFD and on Control: they still load (old classes and old tags are resolved) but the output carries the warnings of the previous box.
4. Run `openpnid renames --apply`: the PFD model gets `class: LS` and `switch_function` (`high`, `low`) on the two switches; the control model, the interlock logic and the drawings get the new tags; `.pre-renames` copies are kept next to the files; `00_management/tag_renames.json` is written.
5. Press **Load** on PFD and Control again, then **Check**. The warnings about old tags are gone. Update by hand the documents made outside OpenPnID, with `tag_renames.json` as the list.
6. Now `openpnid pid` and the **Interlocks** tile can update the drawings.
:::

## A P&ID with one page per unit

Before the sheets ([P&ID](help:pid#sheets)) the P&ID had one page per unit, one per typical and one per instance. The first Load of the piping model with this version gives every equipment a sheet of its own and writes them into the piping model (`sheets: … sheet(s) of the P&ID made`):

- the **first equipment of a unit keeps the page of the unit** — its id (`pid-30010`), its drawing number (`<code>-30010-PID-001`), the title-block data typed in draw.io and what was drawn by hand on it;
- every **instance keeps its page** (`inst-5`) and its drawing number;
- the **other equipment of a unit get new sheets** (`<code>-PID-001`, `-002`…) and keep their layout. A line drawn by hand on the page of the unit between two equipment that are now on different sheets stays on the first one, unconnected at the other end (the run says so): draw it again, or put the two equipment back on one sheet in the tab Sheets.

Nothing moves on the pages that stay. To have the unit drawn as before, move its other equipment onto the sheet of the first one in the tab Sheets.

## Virgil on a project of before

A project made before Virgil does not open on it. The box of the next step is on its dashboard all the same, and **Setup** opens the steps: goal, project and title block, with what the project already has.

## Settings by hand in project.json

What an older project has in `project.json` keeps working and shows in the tab Settings: `project.*`, `toolchain.auto_snapshot`, `toolchain.blueprints`, `toolchain.pipe_class_library`. `toolchain.drawio` is still read, after the path of this computer. A P&ID drawn before the title block remembered what the program wrote: at its first Generate the fields TITLE, REV, DOC. STATUS and LEGAL OWNER that still have the values of the program (the title, `0`, `PRELIMINARY`, `15P solutions`) follow the Settings; any other value there was typed in draw.io and is kept.

## Old blueprints

A blueprint made with an older version is converted while it is read: the loops of a file made before 0.10.5 become fields of the `LOOP` object, and a file with `LSH`, `ZSO`… becomes `LS`, `ZS` with `switch_function`. Imported with the `structure` layer only, a switch comes without `switch_function`, because it is an attribute ([Blueprints](help:blueprints)).
