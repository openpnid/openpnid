---
title: BFD and PFD drawings
summary: Generate the BFD and PFD in draw.io, what is kept at every update, the Drawings page, the SVG/PDF export, sync.
group: Producing
---

The BFD and the PFD are drawn from the database into plain draw.io files. The split of work is fixed: **the database owns what exists** (which blocks, which lines, their names and connections), **the drawing owns where it is** (positions, sizes, waypoints, label positions). You arrange the drawing once in draw.io; every later update keeps your arrangement and only adds, removes or renames what the data says. The P&ID works on the same principle and has its own chapter: [P&ID](help:pid).

::: quick
**First drawing, in five steps**

1. In the model file add one entry to `diagrams`: for a PFD `{"code": "15P-DRY-PFD-001", "type": "PFD", "title": "Process flow diagram"}`. There is no form for it: use the **raw JSON** link on the PFD (or BFD) tile of the Dashboard, then **Load**.
2. Dashboard, second row: **Generate** on the *PFD drawing* tile (it runs `pfd`). Then **Open**.
3. On the Dashboard press **Open** on the drawing tile to see it; open the `.drawio` file itself in draw.io desktop to arrange it.
4. Move blocks, resize them, drag waypoints on the lines, save in draw.io.
5. Change the model → **Load** → **Generate** again: your layout stays.

A diagram whose code is changed in the model (a copy of a project for another client: `ABC-BFD-001` → `ABC_T-BFD-001`) leaves the database at the next Load, so *Generate* draws only the new code; the old drawing stays in the folder and the Load names it. When only the code changed, the old drawing is copied to the new name, so the layout is kept. A model that lists no diagram of a type removes nothing of that type.

In draw.io move and resize, but do not rename, delete or add blocks and lines: the database wins and puts things back.
:::

## What the two commands draw

| | BFD (`bfd`) | PFD (`pfd`) |
|---|---|---|
| Blocks | one per unit with *in_bfd* on (cell + unit code, name, `(optional)`) | one container per unit that has equipment, with one block per active equipment inside (`#id`, name) |
| Battery limits | hexagons for the terminals used by BFD streams | hexagons for the terminals used by PFD streams |
| Lines | BFD streams, label = stream number | PFD streams between equipment and terminals, label = stream number, tooltip = name and fluid |
| Colours | process stream green, utility stream grey, optional items dashed orange | same |
| Not drawn | any symbol, any value table | same: symbols belong to the P&ID, values to the [stream list](help:lists) |

Both add a small title block with the company of the project's title block (tab Settings › *Sheets and title block*; none yet in a project made with `openpnid new`), project, drawing title, document number and revision. Every cell carries the attributes `p15_type` and `p15_ref` (draw.io: select it, *Edit > Edit Data*) that link it to the database record. The cell ids are `u-<cell><unit>` (`u-30010`: cell and unit, like the tags): 30010, …`), `e-<equipment id>`, `t-<terminal code>`, `s-<stream number>` and `title-block`; they are how the next update finds your layout, so never change them.

## Making the first drawing

Both commands need a `diagrams` entry in the model: when there is none they add `<project code>-BFD-001` (or `-PFD-001`), say so (`BFD diagram … added to the BFD model (a new project has none yet)`) and draw it. With nothing to draw yet the answer is `No BFD diagram: there is nothing to draw yet, or the model changed since its last Load…`, and the step is not counted as done in *Update all* (`nothing to draw: …`). The entry has `code` (the name of the file), `type` (`BFD` or `PFD`) and `title`. `openpnid bfd` or `openpnid pfd` with no argument draws every diagram of that type; with a code it draws just that one. The operation `generate` (what an AI assistant uses, [Working with an AI](help:ai)) does the same, with `what` = `pfd`, `pid`, `both` (the two, the default), `bfd` or `all`.

**The page.** The page of the drawing is as large as its content needs, from A3 to A0, landscape, so that it prints on one sheet; the title block stays in its corner, unless you moved it: then it stays where you put it.

The files go to the folders named `bfd` and `pfd` in `project.json` (standard: `03_schematics/bfd` and `03_schematics/pfd`), as `<code>.drawio`.

The PFD places everything itself the first time: unit containers side by side from the left, equipment blocks one below the other inside their container, input terminals on the left and output terminals on the right, each at the height of the equipment its streams join (top to bottom as the blocks are), so the streams do not cross on the way. The BFD takes the first positions from `nodes` of its diagram entry (`"nodes": {"BL-RAW": [x, y, w, h]}`), when there are any. A unit or a battery limit that has no position there and is not in the drawing yet — a unit added later, typically — is placed by the program: in a row below everything else, from the left, with the size of the blocks that are already there. The run says `1 new block(s) had no position: placed in a row below the drawing`; move it in draw.io and its place is kept.

::: warning
In the `nodes` of a **BFD** diagram a key made only of digits is a **unit** (`"010"`, or `"30010"` with the cell when two cells use the same unit code: `unit '010' exists in more than one cell — write the node as cell + unit`). In a PFD diagram a digits-only key is an equipment id.
:::

## What is kept at every update

Updating reads the existing `.drawio`, rebuilds the whole file from the database and puts the geometry back.

| Kept from your drawing | Taken from the database |
|---|---|
| Position and size of every block, container, terminal and the title block | Which blocks and lines exist: new ones appear, deleted ones disappear |
| Of a line: the anchor points on its two ends, the waypoints, the position of its label (only while the line still joins the same two objects) | Names, labels, tooltips, the end points of every line |
| In the PFD: the absolute position of an equipment block | The container: an equipment always sits in the container of its database unit |
| | All styles (colours, fonts, dashes): reset to the standard |

New objects get an automatic position (PFD: below the lowest block of their container, which grows to fit; new containers to the right of everything. BFD: a row below the drawing). The run prints how many objects it kept and how many it placed: `Updated: <file> — layout kept for 8 objects, 0 placed automatically`. A first run says `Written:` instead of `Updated:`.

What you add by hand is **not** carried over. A note, a shape or a line drawn in draw.io is gone after the next update (the file is rebuilt, and only the cells OpenPnID knows are put back).

::: detail
**New objects.** Equipment block: below the lowest existing block of its unit container, which is made taller if needed. Unit container: to the right of the right-most container already drawn. Input terminal: left of the first container; output terminal: right of the last one. The positions come from `pfd_layout` in `openpnid/drawio_styles.json`.

**Lines.** The routing of a line (`exit…` and `entry…` anchors, waypoints, label offset) is kept only if its source and target are still the same cells. If you reconnect a line in draw.io, the update connects it as the database says and drops your routing.

**Compressed files.** OpenPnID reads the draw.io file as plain XML. In draw.io desktop, *File > Properties* has a *Compressed* option: keep it off. A compressed file is not understood and the layout would not be kept.
:::

## When the drawing and the data disagree: sync

Before every update of an existing file, `bfd` and `pfd` compare its data with the database and print what the update is about to overwrite:

```
15P-DRY-PFD-001.drawio: drawing data replaced by the database data:
  RENAMED   equipment 1: database 'Feed tank', drawing 'Feed vessel'
```

You can run the same comparison alone, without writing anything: `openpnid sync <file.drawio> [--diagram CODE]` (the code defaults to the file name). It ignores geometry and reports only data:

| Keyword | Meaning |
|---|---|
| `RENAMED` | a block, terminal or line label has other text than the database |
| `UNIT` | an equipment block was dragged into another unit container |
| `CONNECT` | a line joins other objects than the database says |
| `MISSING` | in the database, not in the drawing |
| `NEW` | in the drawing, not in the database (typically a copied cell, which gets a random id) |

When all is well: `Drawing data and database are in sync`. If the drawing was right and the data wrong, fix the **model file** and Load; never keep a correction only in the drawing.

## The Drawings page

The list of drawings (breadcrumb *Dashboard › Drawings* of any drawing, or `/drawings`) shows every `.drawio` in the `bfd`, `pfd`, `pid` and `ctrl` folders: the level (BFD, PFD, PID, CTRL), the drawing, its file, links to the `svg` and `pdf`, and an **Export SVG + PDF** button. The page is read-only: it shows the drawing, it does not edit it. If the SVG is older than the drawing the list says `(older than the drawing)`.

The column **versions** opens the dated copies of the drawing kept before every Generate: go back to one (undo), and back again (redo) — [Versions of the drawing](help:pid#versions-of-the-drawing-undo-and-redo). A drawing deleted by hand that has versions is listed as *(missing)*.

Click a drawing's name to see it: zoom with **−**, **+**, **100%**, **fit** or Ctrl + wheel (centred on the cursor), move by dragging. A drawing with several pages (P&ID, interlocks) shows page 1 and then `page 2`, `page 3`… below. When you open the page and the SVG is missing or older than the drawing, the page exports it first and prints `Automatic export (done)` or `Automatic export (FAILED)` with the output.

## The page of a drawing

A drawing opens in **its own tab of the browser**, next to the tab of the dashboard (see [The header](help:dashboard#the-header)): change a model in the dashboard, Generate, then look at the drawing in its tab — or keep the P&ID open in a tab to look up a tag while you work in the other. At the top of the page:

- **Refresh** reloads the page: the export is done only if the drawing changed (as when you open it); the zoom, the scroll of every page and the place on the page stay.
- **Generate BFD / PFD / P&ID** (the kind of the drawing): the same command as the dashboard — the models changed and not loaded are loaded first, the status bar shows it running — and when it ends the page refreshes once, by itself.
- **The drawing changed**: when you come back to the tab, the page asks the dates of the files once (nothing is exported, nothing computed); if the drawing was generated or saved in the meantime it says *The drawing changed (saved at 13:42) — Refresh*. It never reloads by itself, and nothing runs while the tab is open.
- **Find**: type a tag, a name or a line number and press Enter — every place in the pictures where it is written gets an orange frame, the first one is brought into view, **↑ ↓** (or Enter again) go to the others; on a drawing with several pages it says on which page. For a tag, **open** opens the object in the tab of the dashboard. Find looks in three places of the exported pictures: the **identity** of every drawn object (its tag, also when the bubble writes it on two lines, `TT` over `001`), the **labels** (draw.io writes them as HTML) and the plain **texts** (nozzle numbers, the title block). Spaces and upper/lower case do not count: `30020 ev001` finds `30020EV001`. An object is **one result**, framed with its tag and its name; its nozzles are results of their own only when you name them (`30010TK001:N1`, or `N1`). When nothing is found, it says why: *not drawn (yet), or the picture is older than the drawing* for a tag of the project — Generate, or export the drawing again — and *no such tag* for the rest. What the picture does not show (an OLD picture, a drawing never exported) is not found.

## Export through draw.io desktop

The picture you see is an SVG made by **draw.io desktop** itself (command `drawio --export`), so it looks exactly as in the editor and works offline. `bfd`, `pfd`, `pid` and `interlocks --drawio` export the **SVG** after every update (`pid --no-export` skips it); the page does it on demand. The **PDF** is made only when you ask for it: the button **Export SVG + PDF** of the Drawings page (which exports every page again), or `--pdf` on the four commands.

**Only what changed, in one start.** Starting draw.io takes seconds, so it is started as little as possible. Every SVG carries the fingerprint of its page, and a page that did not change is not exported again (`… 9 page(s) unchanged, not exported again`); the pages that did change are handed to draw.io together, in **one** start (`… 3 page(s) -> svg in one start of draw.io: ok (6.2 s)`). The one-page drawings are written in a temporary folder **next to the drawing** (`_openpnid-export-…`, removed at once): a draw.io installed as a snap or a flatpak has a `/tmp` of its own and does not see the system one. If your draw.io does not give them back that way the output says `export of the pages in one start not available (…): page by page` and each page is exported alone, which takes longer.

The program is found in this order: the path of **this computer** (Dashboard › tab *Settings* › *This computer*, kept in the user folder, not in the project); then `toolchain.drawio` of `project.json`, as older projects have it (an installed program or an AppImage; if that path does not exist the program counts as not found, there is no fallback to the PATH); otherwise `drawio`, `draw.io` or `drawio-desktop` on the PATH; otherwise `/opt/drawio/drawio`, `/usr/bin/drawio`, `/snap/bin/drawio`, on macOS `/Applications/draw.io.app` ([Installation](help:installation#draw-io-desktop)). The Drawings page shows what it found, or `NOT FOUND — install the drawio .deb or set toolchain.drawio in project.json`.

Without the program the update still works and prints `Export skipped: draw.io desktop executable not found: install draw.io desktop (Linux .deb / snap / AppImage, Windows installer, macOS app) or set toolchain.drawio in project.json to its path`. The drawing page then says that there is no exported SVG and offers the `.drawio` file to download, to open in draw.io. Nothing is fetched from the internet: there is no online viewer.

::: detail
**Files written** next to the `.drawio`: `<stem>.svg` and, on request, `<stem>.pdf`. A drawing with several pages gives `<stem>.svg` (page 1), `<stem>.p2.svg`, `<stem>.p3.svg`… and one `<stem>.pdf` with all pages; the SVG of a page the drawing no longer has is removed. Each page is given to draw.io as a one-page drawing, so no page number is passed and any version of the desktop application works. A PDF older than its drawing is marked `(older than the drawing)` in the list.

**An old picture.** Above the picture of a page a red box says **This picture is OLD** when the SVG was not exported from the page as it is in the drawing now (the export failed, or was not done after the last Generate): what you see may still show objects that were deleted. Press **Export SVG + PDF** and read its output, or open the `.drawio` in draw.io.

**Stale SVG.** An SVG is stale when its modification time is older than the drawing's (an export that finds a page unchanged only renews that time). Save in draw.io and the SVG is stale until the next export; the page notices and exports when you open it.

**Run as root.** When the process runs as root the export adds `--no-sandbox` (Electron refuses to start otherwise). One export has a limit of 120 seconds.

**Failures.** The export prints for each file `<drawing> -> <file>: ok (1.2 s)` or `FAILED`, followed by what the program said. Messages from GTK and Fontconfig are filtered out.
:::

## Folders

| What | Folder (name in `project.json`) | File |
|---|---|---|
| BFD | `03_schematics/bfd` (`bfd`) | `<diagram code>.drawio`, `.svg`, `.pdf` |
| PFD | `03_schematics/pfd` (`pfd`) | `<diagram code>.drawio`, `.svg`, `.pdf` |
| P&ID | `03_schematics/pid` (`pid`) | `<project code>-PID-001.drawio` and exports |
| Interlock bubble diagram | `03_schematics/ctrl` (`ctrl`) | `<project code>-IL-001.drawio` and exports |

## In draw.io: do and don't

Do: move and resize blocks and containers; drag a line's waypoints and its label; change the anchor points of a line; open the file again after every update, so you do not save an old copy over the new one.

Don't: rename a block (it will be set back to the database name); delete a block or a line (it comes back at an automatic position); draw new blocks or lines (they are removed); copy and paste cells (the copy has a random id and `sync` reports it as `NEW`); change a cell id or the `p15_type` / `p15_ref` data.

::: example
**Rename and move on the Feed skid (PFD 15P-DRY-PFD-001)**

1. The model has cell 30 "Drying" with unit 30010 "Feed" holding the equipment "Feed tank" (`#1`) and unit 30020 "Evaporation" holding "Evaporator" (`#2`). Load the PFD model.
2. Add the diagram entry in the PFD model (raw JSON), Load, then press **Generate** on the *PFD drawing* tile. The last action shows `Written: 03_schematics/pfd/15P-DRY-PFD-001.drawio — layout kept for 0 objects, 8 placed automatically`.
3. Open the file in draw.io desktop. Move the 30020 container below the 30010 one, drag the line `12` so it bends around the title block, save.
4. In the PFD model add a second equipment "Condensate tank" to unit 30020 and **Load** the PFD model, then **Generate**. The output first lists `MISSING   equipment #3 (Condensate tank) — in the database, not in the drawing` (normal for a new block) and then `Updated: … — layout kept for 8 objects, 1 placed automatically`. Your two moves are still there; the new block sits under "Evaporator" in its container.
5. In draw.io you retype the title of block `#1` as "Feed vessel". Run `openpnid sync 03_schematics/pfd/15P-DRY-PFD-001.drawio`: it prints `RENAMED   equipment 1: database 'Feed tank', drawing 'Feed vessel'`. If "Feed vessel" is right, change the name in the PFD model and Load; the next **Generate** keeps the new name. If you do nothing, the next **Generate** sets "Feed tank" back.
6. On the Dashboard press **Open** on the PFD drawing tile (`15P-DRY-PFD-001`): with draw.io desktop installed you see the SVG; without it, press **Export SVG + PDF** after installing it, or use the online viewer.
:::
