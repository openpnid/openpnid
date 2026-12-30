---
title: BFD model
summary: Cells, units, battery limits and the streams between them: every field of the BFD forms.
group: Building the project
---

The BFD (block flow diagram) is the first level of the plant description: the **cells** and **units** of the plant, the **battery limits** where material and utilities enter or leave, and the main **streams** between them. The units you define here are the ones the PFD equipment is placed in, and their codes become part of every tag. The BFD model page edits the file `03_schematics/bfd/bfd_model.json`.

::: quick
**Build the BFD in five steps**

1. **Dashboard** → BFD tile → **Edit**. The page lists four sections: *Cells*, *Units*, *Battery limits*, *BFD streams*.
2. **Cells**: **+ New**, a 2-digit `code` (`30`) and a `name` (`Drying`). **Save**.
3. **Units**: **+ New**, choose the `cell`, give a 3-digit `code` (`010`) and a `name` (`Feed`). Repeat for every unit.
4. **Battery limits** and **BFD streams** (optional at this stage): where the plant starts and ends, and what flows between units.
5. Back on the Dashboard press **Load** on the BFD tile, then **Check**.

You can start with cells and units only. The streams are needed for the BFD drawing and for the check "unit has no streams".
:::

## How the pages work

The model page (`/model/bfd`) shows the name of the file, a link **raw JSON**, and the four sections, each with the number of records. Click a section to open its list.

- A **list** is a table of the records with a filter box above it. **+ New** adds a record. To **change a record** open its form: click the blue pencil **✎** at the end of its row, or its **tag**, its name or its key (number, code) — the texts in orange. The red **×** at the end of the row removes it after a confirmation ("Delete?"). Hover a button to read what it does.
- A **form** has one input for each field. A star after the name (`unit code *`) marks a required field. The fields `name` and `code` are labelled with what they belong to — **unit name**, **unit code**, **equipment name**, **item name**… — in the form and in the column headers of the lists; in the model file, and in this help, they are simply `name` and `code`.
- The form of a **new** record whose key you type yourself (a cell, a unit, a battery limit, a stream, a typical, an operating case…) starts with the box **Already in the file**: the records that exist with their key and name, sorted by key — the units with their cell and code — so that you can see which code is free without going back to the list. Each row of the box is also a link to the form of that record: if the record you wanted is already there, click it and change it — what you typed in the new form is not saved. An equipment has no such box: its id is given by the database. **Save** writes the file and brings you back to the list. If something is wrong the form is shown again with the message on top, and nothing is saved.
- An edit form also ends with a **Delete** button for the record.
- Saving writes the model file only. The database changes at the next **Load**; until then a banner on every page reminds you ("Changed since the last load: bfd"). See [Dashboard](help:dashboard).

Messages you can meet when saving:

| Message | Cause |
|---|---|
| `code: required` | A required field is empty |
| `duplicate code: 30`, `duplicate cell/code: 30/010`, `duplicate number: B01` | The key of the section is already used. The key is shown in the *Key* column of the tables below |
| `... changed since this page was opened ...` | The file changed on disk after you opened the page; see [the safety net](help:concepts#the-safety-net) |

::: detail
**Lists and the raw editor**

- Every table of the dashboard can be sorted (click a header; Shift+click adds a second key), filtered per column and globally (`text` contains, `!text` excludes, `=text` exact, `>5`, `<=5`, `10..20`), resized (drag the edge of a header; double-click resets) and downloaded as CSV. Widths, sort and filters are remembered in the browser for each table.
- **raw JSON** opens the whole file in a text box. **Save** parses it first: invalid JSON is refused with "Invalid JSON: ..." and the text you typed stays on the page. The previous version is kept as `bfd_model.json.bak`. Use it for what the forms do not cover (see the note below), or for a bulk edit.
- Empty optional fields are not written to the file, and a checkbox that has its default value is not written either; the file stays short.
:::

## Cells

A cell is the highest grouping of the plant (an area, a process line). Its code is the first two digits of every tag below it.

| Field | What it is | Notes |
|---|---|---|
| `code` | The cell code | Required. Key. 2 digits, for example `30`. Unique in the project |
| `name` | The cell name | Required. For example `Drying` |

## Units

A unit is a process block inside a cell: "Feed", "Evaporation". The unit code is the middle part of the tag, and it is the **unit** that you choose when you create equipment in the PFD.

| Field | What it is | Notes |
|---|---|---|
| `cell` | The cell the unit belongs to | Required. Chosen from the list of cells (`30 — Drying`). Part of the key |
| `code` | The unit code | Required. Part of the key. 3 digits, for example `020`. Together with the cell it makes the unit number shown everywhere (`30020`) |
| `name` | The unit name | Required |
| `description` | A free description | Shown as the tooltip of the unit in the BFD drawing |
| `optional` | The unit is an optional module | Off by default. The BFD drawing shows it dashed and marks it "(optional)" |
| `in_bfd` | The unit is a process block shown in the BFD | On by default. Switch it off for something that is not a process block, for example a control panel: the unit is not drawn and is not required to have streams |

::: detail
**Rules for codes**

- Keep the cell at 2 digits and the unit at 3. The tag parser expects exactly `2 + 3` digits, so a different length breaks the references in the Control model.
- Make the unit code **unique in the whole project**, not only inside its cell. Streams and PFD equipment point to a unit by its 3-digit code alone, and the BFD drawing identifies the block by it. Two cells that both have a unit `010` are ambiguous.
- Do not delete a unit that still has equipment or streams. The unit stays in the database even when it is gone from the file; remove its equipment and streams first.
:::

## Battery limits

A battery limit (BL) is a point where a stream crosses the border of the plant: the raw material arriving from storage, the steam coming from the boiler, the product leaving. Streams use them as start or end instead of a unit.

| Field | What it is | Notes |
|---|---|---|
| `code` | The code of the battery limit | Required. Key. Must start with `BL-`, for example `BL-FEED`: the prefix is how a stream tells a battery limit from a unit |
| `name` | The name | Required. For example `Raw material from storage` |
| `kind` | `process`, `utility`, `control` or `electrical` | Required. `control` is a PLC, DCS or local panel, `electrical` an MCC or board: the **systems** that signals and power connect to in [Connections](help:connections) — `PLC-01:AI03`, `MCC-01:F12`, the channel is free text |
| `direction` | `in` (into the plant), `out` (out of the plant) or `bidir` | Required. `bidir` for a PLC that reads and writes |
| `utility` | For a `utility` terminal: the utility it carries | One of the PFD model's `utilities` (`STEAM`, `CW`…). The terminal is the **header** of that utility: Check follows the utility lines of the piping model back to it |
| `service` | The piping service of its lines | `LS` steam, `SC` condensate, `CWS` / `CWR` cooling water… proposed when you connect something to the terminal in [Connections](help:connections) |

A battery limit that no stream uses is reported by Check as a warning ("terminal BL-FEED is not connected") — the check looks at the streams only, so a utility header that has its lines but is on no BFD stream gets it too: add a BFD stream of kind `utility` from the header to the units it serves, or accept the warning; a `control` / `electrical` one is checked against the connections of the control model instead ("control terminal PLC-01 has no connection yet"). Systems do not need the `BL-` prefix in practice (`PLC-01`, `MCC-01`): no stream ends on them. The same battery limits are the ends of PFD streams and of the **lines** of the piping model: the steam arrives through `BL-STEAM` (`kind` utility, `utility` STEAM, `service` LS), the condensate leaves through `BL-COND` (`utility` STEAM, `direction` out, `service` SC), the cooling water through `BL-CWS` and `BL-CWR`. A utility terminal without its utility, or without any line, is a warning of Check; a utility line whose network has no utility terminal is reported too (`utility line(s) 0012 (LS, network 0003) do not lead back to a utility terminal`).

Battery limits that nothing uses any more are removed with the × of their row, or by an assistant with the operation `battery_limit_delete` (several codes in one request, approved by a person): it is refused while a BFD stream, a PFD stream, a line or a connection of the control model still names one of them, and the answer lists what. BFD streams go the same way, with the × or the operation `bfd_stream_delete`.

## BFD streams

The BFD streams show the main flows between units and battery limits. They are a map of the plant, not a balance: no values are recorded on them.

| Field | What it is | Notes |
|---|---|---|
| `number` | The stream number | Required. Key. Unique among the BFD streams. For example `B01` |
| `name` | The stream name | Required. For example `Raw material to feed tank` |
| `kind` | `process` or `utility` | Required |
| `fluid` | The fluid, as free text | For example `Raw material` |
| `from` | The start | Required. A unit (`30010 — Feed`) or a battery limit (`BL-FEED — Raw material from storage`). In the file it is the 3-digit unit code or the `BL-` code |
| `to` | The end | Required. The same choice as `from` |
| `optional` | The stream is optional | Off by default. The drawing shows it dashed |

The two lists offer only what already exists in the file: create cells, units and battery limits first.

::: detail
**What Check says about the BFD**

| Message | Meaning |
|---|---|
| `BFD: unit 030 Storage has no streams` (error) | At least one BFD stream exists, and this unit is shown in the BFD (`in_bfd` on) but is the start or end of no stream. Connect it, or switch `in_bfd` off |
| `warn: terminal BL-FEED is not connected` | A battery limit no stream uses |
| `BFD stream B01: endpoint on an equipment (BFD uses units)` (error) | A BFD stream was written with an equipment id instead of a unit |
| `BFD stream B01: has values — balances are recorded on PFD streams only` (error) | Values were recorded on a BFD stream |

If you delete a unit or a battery limit from the file and load, it is removed from the database only when nothing uses it any more. Streams of the BFD level that are not in the file are removed at Load.
:::

::: note
**The BFD drawing.** The BFD drawing is generated from the database (**Generate** on the *BFD drawing* tile). It needs a `diagrams` entry in `bfd_model.json`; without it Generate says "No BFD diagram in the database — add a 'diagrams' entry to the BFD model". There is no form for `diagrams` yet: add it with the raw JSON editor, for example `"diagrams": [{"code": "15P-DRY-BFD-001", "type": "BFD", "title": "Block flow diagram"}]`, then Load. The code becomes the name of the `.drawio` file. See [Drawings](help:drawings).
:::

::: example
**The Drying cell**

Build the BFD of a small plant: the raw material arrives from storage into the feed unit, and go on to evaporation.

1. **BFD model** → **Cells** → **+ New**: `code` = `30`, `name` = `Drying` → **Save**.
2. **Units** → **+ New**: `cell` = `30 — Drying`, `code` = `010`, `name` = `Feed` → **Save**. Again: `code` = `020`, `name` = `Evaporation`. Leave `optional` off and `in_bfd` on.
3. **Battery limits** → **+ New**: `code` = `BL-FEED`, `name` = `Raw material from storage`, `kind` = `process`, `direction` = `in` → **Save**.
4. **BFD streams** → **+ New**: `number` = `B01`, `name` = `Raw material to feed tank`, `kind` = `process`, `fluid` = `Raw material`, `from` = `BL-FEED — Raw material from storage`, `to` = `30010 — Feed` → **Save**.
5. **+ New** again: `number` = `B02`, `name` = `Feed to evaporation`, `kind` = `process`, `fluid` = `Raw material`, `from` = `30010 — Feed`, `to` = `30020 — Evaporation` → **Save**.
6. Dashboard → BFD tile → **Load**. The Last action box says "Loaded BFD: 1 cells, 2 units, 1 terminals, 2 streams". The BFD tile counts "2 units · 2 streams".
7. **Check**. There is no BFD message: every unit has a stream and the battery limit is connected.

The file now contains:

```
"cells":     [{"code": "30", "name": "Drying"}],
"units":     [{"cell": "30", "code": "010", "name": "Feed"},
              {"cell": "30", "code": "020", "name": "Evaporation"}],
"terminals": [{"code": "BL-FEED", "name": "Raw material from storage", "kind": "process", "direction": "in"}],
"streams":   [{"number": "B01", "name": "Raw material to feed tank", "kind": "process", "fluid": "Raw material", "from": "BL-FEED", "to": "010"},
              {"number": "B02", "name": "Feed to evaporation", "kind": "process", "fluid": "Raw material", "from": "010", "to": "020"}]
```

Next: put equipment in unit `010` and `020` in the [PFD model](help:pfd-model).
:::

::: note
**AI:** the operation `stream_set` with `level` BFD (added, or changed where its number is there).
:::
