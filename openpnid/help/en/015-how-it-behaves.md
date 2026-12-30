---
title: How OpenPnID behaves
summary: What every action sets off and why — Save and Load, tags, typicals and instances, ports and their rules, connections, deleting, Generate, checks, catalogs — what to do when something goes wrong, and the best way to do each job.
group: Start here
---

OpenPnID is deterministic: the same files give the same database, the same tags and the same drawing, on any computer. It does nothing behind your back, so every message has a reason, and almost every reason is one of the few rules below. This chapter explains, action by action, **what the program does, when, and why** — then what to do when something does not go as expected, and which way is the best for each job. The other chapters give the details of each page; this one is the map. An AI assistant reads the same text in its guide ([Working with an AI](help:ai)).

::: quick
**Ten rules explain almost everything**

1. **The model files are the source.** The database is a local copy, rebuilt from them; the drawings and lists are made from the database.
2. **Load gives the identities** — tags, equipment ids, line numbers, tap names — and writes them back into the files. You never type them.
3. **A tag never changes and is never given again**, not even after a delete (only the letters of a loop follow its `pv`; the number stays).
4. **Nothing disappears unless you chose it.** Deleting cleans every file that names the object, and everything goes through the trash.
5. **The database decides what exists, draw.io decides where it is.** Generate rebuilds the content and keeps your layout.
6. **One object, one place**: mounted on a nozzle, in a line, or the end of a line. A nozzle carries one line or one mounted object; a branch is a tee.
7. **A typical is described once** and its instances are identical; the border of a typical is crossed only through its **ports**.
8. **The program proposes, it does not correct by itself.** A *Fix…* shows the exact change first, and never touches a tag, a line number or a process value.
9. **Classes and roles come from the catalog.** Your own roles go in your library or in the project, never in a copy of the catalog.
10. **Nothing is blocked.** Check and review report; you decide. An AI proposes, a person confirms and approves what removes something.
:::

## The rules, and why they exist

| Rule | Why |
|---|---|
| Model files are the source; the database is a local copy | The project is a folder of plain text: it can be synchronised, versioned with git, read by an AI, opened on another computer. The database (in your user folder, not in the project) is rebuilt from the files whenever needed. |
| Load writes the identities back into the files | A tag decided on one computer must be the same on the other: the files carry every decision of the database, so any computer rebuilds the same database (`openpnid verify` proves it). |
| Tags are never changed nor reused | Documents already issued, the client's lists and the field use the tag. A number used once stays taken (*retired*), so an old document never points to a new object. |
| Nothing disappears without your choice | A line or an object removed silently is an error found on site. Every removal is listed first, cleaned everywhere, and can be put back. |
| draw.io owns the layout | Placing a P&ID is engineering work; regenerating must never throw it away. The program rebuilds what things are and keeps where you put them. |
| One object, one place | A valve bolted on a tank nozzle and the same valve in a pipe are different drawings, different nozzle lists and different purchase data: the model must say which. |
| Typicals are identical; the border is a port | Ten identical stages described once cannot drift apart. What comes from outside (a feed, steam, a common sensor) enters through a port, so every instance is joined the same way, the future ones too. |
| Proposals, never silent fixes | Only you know which side of an exchanger is which, or whether a valve must fail open. The program says what it knows and shows the change; you apply it. |
| Roles from the catalog | Lists, P&ID positions, checks and the review read the role of a nozzle; a typed role nobody knows breaks all of them quietly. |
| Existing is a mark, not a deletion | A machine already on site is still wired to the new PLC, still interlocked, still on the P&ID. Marked *existing* (field scope, 0.16.55) it stays in the model and leaves only the purchasing lists (each keeps it in a sheet Existing). |
| Nothing blocked | The free program serves one engineer; an incomplete model is normal while you build. The Check tells you how far you are; it never stops you. |

## Save and Load

**Save a form.** **Save** writes the model file only; **Save and Load** (every form has it), deleting, the guided Connect and Mount, a Fix…, Restore and saving a rule of a port save and load at once. The model file is written, its previous version kept as `<file>.bak`, its version number raised, and a line added to `00_management/audit.jsonl` (who, when, what). The database does **not** change yet: the tile of the model turns orange and every page shows *Changed since the last load: pfd — Load in this order: BFD, PFD, balance, control, piping*. A new item has no tag until the Load (*assigned by the database at the next Load*); **Save and Load** reopens the record with its tag.

- If the file changed after you opened the form (another tab, a colleague, an AI operation, a Load that wrote tags back), the save is refused — *changed since this page was opened … nothing saved* — and nothing is written. Open the page again and redo the change: two writers never overwrite each other.
- A field changed and not saved shows the bar **Unsaved changes** at the top of the page; leaving asks first ([Dashboard](help:dashboard)).

**Load a model.** The file is read into the database: new records inserted, existing ones updated, records no longer in the file removed (tagged items and equipment are *retired*, never erased). Then the Load **writes back** into the file what it decided: the tags of new items, the tags of the instances by role, the ids of new equipment, the numbers of new lines, the names of new taps, the counters, the retired objects. That is why a form opened before a Load that wrote into its file refuses to save afterwards.

- **Order**: BFD, PFD, balance, control, piping. Each uses what the one before decided: the control model refers to PFD tags, the piping model to PFD nozzles and balance cases. After adding an **instance of a typical**, load control and piping again: their `TYPICAL.role` rows reach the new instance only at their own Load. Generate does not do it for you: those two files did not change.
- **A broken record does not stop the rest.** Each record is loaded on its own; one that is wrong is skipped (the database keeps its previous version) and the output ends with *SKIPPED — n record(s) with errors were NOT loaded … everything else is loaded*, one `ERROR:` line each. The dashboard says *PARTIAL — records skipped* and the tile stays red until a Load takes everything. A skipped item is not retired. An error of the whole file (broken JSON) loads nothing: *Nothing was written to the database.*
- **Loading is always safe to repeat.** The same file gives the same result.
- **Every button of the dashboard** — Check, Generate, the lists, the exports — first loads the models changed since their last Load, in the chain order; a Load that fails stops it (*Load PFD model failed: … was not run*), one that skips records lets it run and says so. **A command in a terminal** (`openpnid check`, `openpnid pid`…) and the operations of an AI read the database as the last Load left it: Load first.
- *Changed since the last load* is a fact of the project, not of your browser: a file edited in a text editor, synchronised from another computer or never loaded is orange for everybody.

## Tags and identities

- **A tag** is cell + unit + class letters + number (`30010PU001`), given at the first Load. The counter belongs to the unit and the class and only goes up. Loops and calculated variables have one counter each per unit; an instrument created with `loop=` takes the number of its loop when that number is free, otherwise the next one, with a warning — never a suffix A/B.
- **Renaming or moving** an item to another equipment keeps its tag (the database finds it by tag first, then by equipment, class and name, or by role in a typical). The operation `item_set` changes the name or the service of an object: the objects of the same equipment that named it by its old name (`drives`, `mounted_on`, a loop) follow; an object of a typical is written in the typical, for every instance.
- **Changing the class** makes a **new object with a new tag**; the old one is retired. A pump that becomes a fan is another object for every document. The form does not change the class: **Replace with another class…** does it, keeping the place in the lines (the attributes, setpoints, alarms, loops and interlocks are listed *to redo*); a class edited in the file gives a new object at the Load.
- **Moving an object to another unit** also makes a **new object with a new tag**, because the tag carries the unit: an item moved into an equipment of another unit, or an equipment (or an instance of a typical) moved to another unit, gets tags of the new unit at the Load, and the old ones are retired. The control and piping models still name the old tags: Check lists them, write the new tags there. Moving to another equipment of the same unit keeps the tag.
- **Adding back** an item with the same class and name in the same equipment gives it its old retired tag (it was the same object).
- **A free tag written on a new record** is taken as its identity (as a tag coming from another computer) and the counter moves past it. **A tag changed by hand on an object the database knows, two tags exchanged, a tag copied onto another record, a retired tag reused** are refused and that record skipped: *a tag is not changed by hand in the model file: put back …*, *tags are not exchanged by hand*, *tag … twice in the file — remove 'tag' from the copy to get a new one*, *was retired … and is never given to another object*.
- **The client tag** is a free label next to the tag: shown and exported, never checked, never used to find anything.
- **Line numbers** (`0012`) and **tap names** (`T1`) follow the same rules: given at the Load, written back, never reused, never changed by a change of DN or class. A number may be written by hand on a line before its first Load (to keep the numbering of an old project): the counter moves past it.
- **Duplicate** makes a copy with a new tag: its attributes go back to *proposed* (a value confirmed for one object is not for its copy), setpoints, alarms and thresholds are copied, interlocks are not, a copied motor loses `drives`.

## Typicals and instances

A **typical** is a block described once (objects by **role**, their lines, their control rows, their ports). An **instance** is only a name, a unit and a number `n`: the program builds its objects at the PFD Load.

**Add an instance** (an equipment with *typical* and *n*). At the PFD Load every object of the typical becomes a real item of the instance with its own tag, numbered in the unit of the instance; `{n}` in the names becomes the number; the tags are written back on the instance by role (`"tags": {"feed_pump": "30020PU001"}`). Then:

- the control rows written `EVAP_STAGE.role` reach it at the next **control Load**; the lines of the typical at the next **piping Load** (until then: *… line(s) of the typical not in the database — Load the piping model*, with a Fix…);
- a **same source** rule of a signal port joins it by itself at the next Load;
- a **nozzle for every instance** or **header** rule does not write by itself: the port is *open outside* on the new instance, and **Fix…** (or `openpnid do port_rules_sync`) makes its nozzle or tee and its line, as for the others;
- on the P&ID its block is drawn from the TYP page at the next Generate, on a new sheet of its own: move it onto the sheet of the other instances in the tab Sheets.

The operation `equipment_add` with `typical` does it in one step for an assistant: the next free `n`, the PFD Load, then the control and piping Loads when they hold rows of the typical; what a *nozzle for every instance* or *header* rule still has to make is said in its answer.

**Change an object of the typical** — every instance changes at the next PFD Load. An object of one instance cannot be changed alone (*… is an object of an instance of the typical …: change the typical*). If one stage really differs, it is not an instance: make a second typical, or a plain equipment.

**Add or remove an object of the typical** — every instance gets a new tag for it, or its tags are retired (*Retired (no longer in the typical): …*). On the TYP page a new object appears where there is room (or in the parking): place it there once, every instance follows. The operation `item_add` with `typical` and `role` adds one too: its preview lists the tag each instance will get. A role that was deleted and comes back with the same class has its old tags again.

**Rename the name or the role** — objects of a typical are matched by **role**. A new **name** keeps the tags; a new **role** is a new object (new tags, the old ones retired), and so is the same role with another class. Roles are written in lower case with `_` by the Save and the Load (`Feed Pump` → `feed_pump`) and the references inside the typical follow; references in the control and piping models do not. Choose the roles before the first Load.

**Delete an instance** — the page lists what names it, then the program saves and loads PFD, balance, control and piping at once:

- its items are retired; the lines of the typical drawn for it lose its number (retired);
- the lines a rule made for it go to the trash; a nozzle a rule added on a tank stays, free;
- the **tee** a header rule put in the header for it goes to the trash and the two pieces of the header become one line again (the piece after the tee keeps its number);
- its consumptions, plant states and blocks on the sheets go too; a PFD stream with one end on it stays with that end *open*, one whose two ends both go is deleted;
- **Restore** puts all of it back, cuts the header again, and lists what no longer fits (*the header was changed after: the tee … is back, its pieces of line are to check*);
- the last instance gone, the TYP page stays as it was (*typical … has no instance: its page is kept as it was*).

**A copy inside the typical** (*same as*) has no data of its own: attributes, components and behaviour come from its master at every PFD Load, in each instance from the master of the same instance. Use it for physically identical pieces; use *Duplicate* when even one value differs.

**Typicalize an equipment** makes a typical of it and turns the equipment into instance 1, keeping its tags. Its control rows owned by its objects become `CODE.role`; the **lines of the piping model are not touched**: lines between its nozzles stay lines of the plant on instance 1 — draw them again as lines of the typical if the next instances need them. Rename the roles before the next Load.

**Blueprints** carry a typical (or an equipment, or one item) **between projects**: structure, components, attributes (they arrive *proposed*), control rows, lines, the layout of its TYP page, and the roles of your library or project its objects use. An import never overwrites a typical with the same code (*--as* another code). A typical **updated** from a blueprint loses the objects the blueprint does not have, and their tags are retired at the next Load.

## Ports and outside rules

A **port** is a connection point of the typical towards the outside: `FEED` in, `VAP` out, `VENT` both ways (process, utility, signal or power). Inside, the lines and connections of the typical go to `port:FEED`; outside, the plant goes to `<instance id>:FEED` (`12:FEED`). A port creates no stream and no object.

- **Rename a port** — everything that names it follows: the lines of the typical, the lines of the plant at its instances, the connections, the inputs of the calculations, the `pv` of the loops, what a rule made; the symbol keeps its place on the P&ID.
- **Delete a port** — the lines that end there keep their number and get an open end, its connections go, a calculation that read it loses that source; the port goes to the trash.
- A **calculation or loop of a typical that reads a sensor of the plant** is an error: a signal from outside comes in through a signal port (*… reads …, outside the typical — … Fix… makes the port*). The Fix… makes the port, writes `port:CODE` in every reader and joins every instance to the sensor with a rule.

**Outside rules** say once how **every** instance is joined to the plant, the future ones too (**Connect all instances…** on the port, or `port_rule_set`). A line or connection written **by hand** at the port of one instance always wins over the rule on that instance.

| Rule | For | What it does | When it is applied |
|---|---|---|---|
| **One source for every instance** (`same_source`) | signal or power port (the vacuum pressure read by every stage) | the connection `transmitter:signal → <id>:PORT`, in the database only | at every PFD and control Load, new instances included |
| **A nozzle for every instance** (`nozzle_each`) | process or utility port (one feed tank, one outlet each) | a nozzle of the role you chose on the tank for every instance, and a line from it to the port (`30010TK001:N7 → 12:FEED`), written in the model files and marked with the rule | when you save the rule; for a later instance, by its Fix… |
| **A branch from a header** (`header`) | process or utility port (one steam header, a condensate collector) | a **tee** with its own tag in the header for every instance, and the branch from it to the port; the header keeps its number on its last piece, the pieces before the tees are new lines with its data | when you save the rule, in two steps (the tees and the PFD Load, then the lines and the piping Load); for a later instance, by its Fix… |

What a rule wrote in the files is ordinary model data: the lines get numbers, the P&ID draws them, you can edit them. **Remove the rule** leaves it where it is (the connections of a *one source* rule, which live in the database only, go at the next Load). A rule never removes anything else by itself.

## Connecting

**A line goes from a nozzle to a nozzle** (or a battery limit, or a port of an instance), never onto another line.

- **Connect an outlet to an inlet** — a line is written in the piping model. From the **Connect** of a nozzle (the guided page) it is loaded at once and gets its number; the Connect box of the Connections page only writes it: Load the piping model. Its service is proposed from the battery limit or the role of the nozzle (a vent `VE`, a drain `DR`), its DN from the larger size of the two nozzles. A line starts from an outlet and ends at an inlet: the other way round is refused (*… is an inlet: a line starts from an outlet or a terminal — swap the two ends*).
- **An outlet that already feeds a line** — connecting it again makes a **tee**: a `TEE` with its own tag in the equipment of the outlet, the old line now leaves from the tee, a short piece joins the outlet to the tee, the new branch starts from the tee's third nozzle with the data of the line. Two lines are never written on one nozzle. The taps stay on the piece that keeps the number: move by hand those that belong on the new short piece. An outlet of an instance gets no tee from Connect: add the TEE in the typical (or use a header rule).
- **Through a valve** — valves (and strainers, check valves, flow meters, sight glasses) do not end a line: they are **in** it. Make the line nozzle to nozzle, then put the valve in it (**+ in-line object…**, at its place). Connecting `tank:N2 → valve` first leaves an *open line* (no `to` yet) that the Load skips until its downstream end is connected (the same from the operation `connect`: `valve → pump:N1` closes it) — not to be confused with a line with an *open end* left by a delete, which is loaded but not drawn.
- **A battery limit** — make it first (BFD model › Battery limits), then connect it. A utility header is a battery limit of kind *utility* with its utility and service, joined to the first consumer; the others branch off it through tees.
- **Mount an object** (an instrument in its nozzle, a drain valve bolted on a tank, a cap) — `mounted_on` = `HOST:N7`; no line. What the object misses to be mounted (its process connection, its signal) is added and said. The side of a valve that sits on the host is proposed from the flow; that side is settled by the host (never listed as unconnected), the other side of a relief valve still waits for its line. **An instrument or a cap never gets a line instead of a mount**: joined to a nozzle, from either end, it is mounted; what cannot be a mount is refused with the reason. An operation does not move an object that is mounted elsewhere: `mount_move` does. A nozzle that carries a line cannot carry a mounted object, and the other way round.
- **Mount inside a typical** — an object of the typical is mounted once, in the typical, and every instance follows at the Load: on a nozzle of another object of the typical (`mount item=EVAP_STAGE.level on=EVAP_STAGE.evaporator:N4` writes `mounted_on` = `evaporator:N4` in the typical) or on a tap of a line of the typical (`EVAP_STAGE:L1` a new tap, `EVAP_STAGE:L1:T1` that open tap). `connect`, `mount`, `mount_by_role` and `mount_move` do it, with the same rules as for a plain object and no approval more; the preview lists the tags of the instances. An object of the typical goes only on its own typical; an object of one instance, named by its tag, is refused with the call to write.
- **On a line** an instrument, a drain or a cap goes on a **tap** (`L0012:T1`; `after` places a new tap along the line, after an in-line object or a tap; `tap_role` gives the tap its role — drain, vent, sample or flush): a branch of the line, which carries one object and never a line. Of the in-line classes only manual and on/off valves and sample points (HV, XV, SMP) go on a tap; any other in-line object on a tap — a control or check valve, a flow meter, a sight glass — is reported (*perhaps it belongs in the line*), and **put in line** moves it there; a manual or on/off valve on a tap is reported too when nothing goes on from it, unless the tap is a drain, a vent, a sampling or a flush point (its role); a sample point never (it empties into a bottle). Flow instruments are always in the line.
- **Signals and power** go from a component of an item to a PLC channel or an MCC feeder (`PLC-01:AI03`, `MCC-01:F12`), written in the control model (Load it). An input takes one signal.
- **By role** (`connect_by_role`, `mount_by_role`) the program finds the free nozzle with the right role; more than one candidate: it asks — nothing is chosen at random. A missing nozzle for an instrument is added and said (a relief valve gets the relief nozzle where the class has one, else a pressure tap). **A second nozzle of the same role** follows one rule, by role or by name: measuring points (temperature, pressure, level) and relief may be more than one; any other role the class lists once is refused the second time.

**Changing what is connected** never redraws the whole sheet: move an object along its line (↑ ↓, it passes the taps; a tap keeps its place), move it to another line, take it out of a line (the line closes over it), free the end of a line (it becomes *open*, the line keeps its number), reconnect an end to another free nozzle, replace an object by one of another class (a new tag; the old one to the trash; its attributes, setpoints and alarms are listed *to redo*). Two lines on the sides of a valve that are really one line are joined by **Join through the valve**: you choose which line keeps its number — the program never decides which one survives.

## Deleting, the trash, Restore

- **Delete an object** — a page lists everything that names it, in every model; **Delete and clean up** removes it and its references, saves and loads the models it changed at once. The tag is retired. Lines ending at it **stay**, with their number, and that end becomes *open* (they are not drawn until reconnected); in-line places, taps, mounts and `drives` are cleared; its signal and power connections, setpoints, alarms and thresholds go with it (and, for an equipment, its plant states and consumptions). What needs a decision is **not touched** and shown in red: the `pv` or outputs of a loop, interlocks, *same as* copies.
- **An object of an instance** cannot be deleted alone: delete the object of the typical, it goes from every instance.
- **The trash** (*PFD model › Deleted objects*, the last 50 deletions) keeps every record with what was cleaned. **Restore** puts it back with its references and loads at once (the tag is back); what no longer fits is listed. In-line places and taps are not put back: put the object in its line again. Restore is refused while an object with the same class and name is in the model again. Older deletions leave the trash after 50.
- **Delete for good** (the red ×) takes an entry out of the trash after its own confirmation; tags stay retired.
- **A plant state** (the × in the page Control, or the operation `states_delete`) goes with its setpoints, alarms and thresholds and out of the states of the equipment, as one entry of the trash; refused while the logic of an interlock reads it.
- **Clean orphans** (tab Status) takes out what the files still name although it is gone (left by an old program or a file edited by hand), into the trash as one entry.
- Drawings and lists are not regenerated by a delete: their tiles turn red.

## Generate and the drawings

Generate rebuilds each drawing from the database and puts back the geometry it finds in the existing file, by the id of each cell (`o:30010PU001`, `l:0012:…`). Close the drawing in draw.io first: draw.io does not lock its file, and an open copy saved afterwards writes the old drawing over the new one. Every Generate asks you to confirm that.

**Kept**: positions and sizes, nozzles you dragged (wherever you put them, also on the other side of the symbol), tag and name texts relative to their symbol, waypoints of lines, flips, hidden layers, what you drew by hand (notes, shapes, extra pages), values typed in the title block. **Rebuilt every time**: symbols and their styles, labels, the data of the shapes, the frame and title block fields, the blocks of the instances.

**The ends of the lines.** A line or a signal stops at the edge of its sheet connector or battery limit, on the side it comes from; move the connector to the other border and the end changes side. An end you attached in draw.io to another point of the connector stays there.

- **A rotation is kept** on a symbol, like a flip, its nozzles turned with it, and on connectors, battery limits and ports; a port turned on the TYP page is turned on every instance.
- **Data changed in draw.io** (*Edit Data*) is not read back (*data of n shape(s) changed in draw.io … is not read back*): change it in the dashboard.
- **A new object** on a page already drawn is born where it belongs: on its line (in the middle of the longest straight stretch), next to what carries it, or just outside the nozzle of its only line — next to what carries it and outside a nozzle, on no symbol, text or line already drawn when it can. Otherwise it goes to the **parking**, a framed column at the right of the sheet (growing in columns outside the frame); its lines are not drawn until you drag it to its place and generate again. A new equipment **with its connections** goes in three times: Generate puts it in the parking as a group (body, mounted objects, the objects of its lines) and draws none of its lines; you drag the body to its place and save; the next Generate draws every line whose ends are all out of the parking and puts its objects on it. A tap for an object in the parking is not drawn, and no existing line moves for it. An AI that added a connected equipment and ran `generate` tells the user to drag it out of the parking, save and ask for `generate` again — it never moves objects in the drawing. An object never moves once it has a place.
- **A new page** (a sheet drawn for the first time, a sheet you just made, the own sheet of a new equipment or instance) is laid out from how its objects are connected (Settings: or in rows). A sheet left empty is removed and its number never given again; what was drawn by hand on it goes to a page `REMOVED <name>`. **Reposition** does the same on a page that has a layout, only when you ask (preview first): the places drawn by hand on that page are lost, the version before is kept.
- **A drive train** (machine, motor, drive and their links) is one group: drag it and it moves together. Tags and names are on their own layers and come back next to their symbols at the next Generate; to move a symbol with its texts at once, select them together.
- **Instances** are always rebuilt from the TYP page: lay out the `TYPICAL` page, never an instance block (it comes back).
- **Moving equipment between sheets** (tab Sheets): to an existing sheet it keeps its layout (shifted if it would cover something); to a new sheet it is laid out from the topology.
- **Versions**: before every write the drawing as it was is kept (`_history`, the last 20). Tab Drawings › versions goes back to one (the drawing replaced is kept: going back to it is the redo). Going back does not regenerate.
- **Off-page connectors** name the sheet of the other end and the zone of its frame where the partner is (`→ 15P-DRY-PID-002 (C4)`; a signal: the unit, then the sheet and the zone of the object at its other end), worked out again at every Generate. Their arrow points the way the line flows; flipped by hand in draw.io, it stays flipped (a port: flip it on the TYP page). A line between two sheets keeps its own bends on each, and a tap on it is drawn only on the sheet of its instrument.
- **Lines drawn by hand** in draw.io from nozzle to nozzle are proposals: *Connections › Drawn in the P&ID* lists them, **Accept** writes them in the piping model.
- **BFD and PFD drawings** keep positions and line routes only: what you add by hand there is lost.
- **A DEXPI file** (1.3 Proteus, or 2.0.1 as AI-PID-Generator writes it) is read as a **proposal**: nothing is written until *Import into the model files*; its tags become client tags, the program gives its own; loops and interlocks come as notes to wire by hand.

## Checking, corrections, review, completed

- **Check** reads the database (load first). An **error** means a rule is broken (a class or role not in the catalog, a loop without `pv`, alarms out of order); a **warning** (`warn:`) that something is incomplete or doubtful — normal while you build. Nothing is blocked; what you generate from a database with errors is not reliable. The findings of the last Check sit on the form of each object and in the item lists (⛔ ⚠); with *Check also after every Load* (Settings) they are always fresh. Warnings of phases outside the goal of the project are not shown in the tab Status.
- **Fix…** appears next to a message when the program knows the remedy: it shows the exact changes, file by file, before → after; **Apply** saves and loads, and shows what is left. Where there are candidates you choose. Never proposed: tags, line numbers, process values, an engineering choice without candidates.
- **Review** says whether the plant is designed as a careful engineer expects (a check valve after a centrifugal pump, vents and drains, alarms, fail positions, objects not as their line). It changes nothing; each observation has its reason (`why`), when it does not apply (`exceptions`: the reason to accept it), the standards it points to and where the rule comes from (`refs`) and, for an assistant, how to act on it — an assistant explains an observation with them. A rule no longer wanted keeps its id and is marked `withdrawn`; several draft rules are adapted from AI-PID-Generator (Scott Duncan, MIT). The rules are the **design rules** (`design_rules.json`, indexed by class) on three levels: standard, your library, the project (`00_management/design_rules.json`) — each writes only its differences. A threshold that depends on the model of a machine is not guessed: the rule asks *checked?* and stays open until a person confirms. A datum that is missing gives *not verifiable*, never a pass. A person **accepts** an observation with a reason or **confirms** a *checked?*: it turns grey and stays, and is **reopened** when what it covered changes (the attributes the rule names, the class, the variant). An AI never accepts or confirms: it proposes, in the assistant strip.
- **Completed** (a phase or a document): the program keeps a fingerprint of the data it is made of; when that data changes the mark turns red (*completed · changed*) with what changed. **Reviewed, still valid** takes a new fingerprint, **Reopen** removes the mark. Nothing is frozen in the free program.
- **The goal** of the project (complete, lists only, study…) decides what is measured, proposed and reported; what is outside it keeps its data.

## Catalogs: classes, attributes, roles, parts

- **Safety parameters**: a value a safety study asks for is marked on the value itself, with its reference (box *Safety requirements* of the form); some keys are safety parameters by the catalog (set pressures). They are in evidence (&#128737;), in their own list (Lists › Safety); changing one needs a reason (logged, audited) and the review asks a person to confirm it. An AI never changes a safety value nor a mark: a person approves its request.

- **Classes** (`PU`, `TK`, `XV`…) come from the catalog and are never invented; an unknown class is an error.
- **Attributes** have a status — *proposed* (suggested, from an AI, a blueprint, an import), *wip* (written by the engineer), *confirmed* (final, only by a person) — and a source (design, vendor, calc, assumption, blueprint). Changing a value without touching its status brings it back to *wip*. Some classes have defaults for a new object (a new XV fails closed, FC; one with a motor or an electric actuator fails last, FL); existing objects are never filled by themselves — the review's Fix… does it when you ask. An option written *CODE (label)* (*FC (fail close)*) can be given by its code alone; the whole option is stored.
- **Components** of a class are required (R, always added), default (D, with *+ the usual ones*) or optional (O, offered in the role box). A symbol variant brings its own parts (a jacketed tank: the jacket inlet and outlet among them); a tank created by an AI with a jacket gets them too, and the Check expects them while the jacket is there; a tank given a jacket later is reported by the review and gets them with one action (`component_add`).
- **A role not in the catalog** is refused when you save a form, loaded with a warning from an old file, and an error at the Check until you choose one (Fix… lists them with the probable role). The catalog renaming a role renames it in your files at the Load, and says so; a line written by hand with the old role gets its Fix….
- **Your own roles** go in your **library** (a folder of the Settings, shared by your projects) or in the **project** — only the differences, never a copy of the catalog; the page **Roles** shows where each one comes from. A blueprint carries them to the project that imports it.
- **Changing the symbol** of an object (box *Symbol*) asks what each part that the new symbol does not have *becomes*: nothing is converted by itself.
- **Parts catalogs** live outside the projects; an object taken from a part gets its attributes as *vendor, confirmed*. What an AI writes in a shared catalog or library becomes a request a person approves.

## Two computers, sessions, an AI

- **One project on two computers**: the files travel (synchronised folder or git), the database is rebuilt on each computer from them — identical, because the files carry every identity. Use one computer at a time: a running dashboard marks the project *open*, and the other computer says so; write operations of a script or an AI are refused there. A file changed on both sides becomes a conflict copy of the synchronisation tool, to merge by hand.
- **Undo**: the last save of a file is its `.bak`; a deleted object is in the trash; a drawing has its versions; a whole state of the project is a snapshot (History); the work of an AI is a session (`session_undo`, approved by you).
- **An AI** works through the same operations as the dashboard, with the same checks: its values are *proposed*, it never confirms, never chooses a tag, and everything that removes something waits for your approval (page Requests). Asked twice, it is still one request.
- **Rows of the control model written by an AI** (states of an equipment, setpoints, alarms, thresholds, interlocks — the logic written structured) are *proposed* until a person confirms them; Check warns until then, and an AI never confirms. Waiting proposals are listed **the oldest first** (the order to accept them in); **Approve selected** carries out the ticked ones in that order, each checked again, a failed one does not stop the others; **Discard selected** rejects them, nothing is changed. A **proposal** that adds objects promises no tag (*tag given on acceptance*): proposals may be accepted in another order, and the database gives the next number at that moment. Every term of an interlock is checked before it is written, as the Check would: a switch is written with its tag alone (`NOT 30010LS001`), `.on` / `.off` only on a pump, a valve or a motor, an alarm or a threshold only on what has them — a wrong term is refused with the form to write, nothing is written.
- **Moving an object** (`item_move`, `equipment_split`): its motor, drive and mounted objects go with it; in another unit it gets new tags and the old ones are retired — asked by an AI, a person approves first.
- **Values of a line written by an AI** are *proposed* until a person confirms them (the form of the line), like its attributes of the nozzles.
- **Streams, utilities and the balance written by an AI** carry the source `assumption` when it has no document; Check counts the assumptions.
- The limits of an AI are rules of the program, not a sandbox: with a terminal it could go around them (chapter *Known limits*).
- **The assistant strip** at the bottom of the pages shows live what an AI does, with the Undo of its session. With **The AI proposes, I accept** on (on in a new project; a project made before 0.16.60 asks once), every change of an AI waits there as a proposal until you accept it; a proposal or a request is always previewed again before it is carried out (from the strip, the page Requests or `openpnid approve`), and shown again if it would now do something else; one that **can no longer be carried out** (what it names was deleted or changed meanwhile) is greyed with the reason, and accepted anyway it is closed as **failed** with the error — once, never retried, only *Dismiss* is left. An AI reads it in `requests` (status *failed*, with `error`) and in `status`, `screen` and `session_changes` (*not_carried_out*): it reads the objects again and proposes the right operation (for an instrument whose tap went with its line: `mount`, not `mount_move`) — never the same one again, and never another one by itself. **Before / after** (0.17.2, a button of each waiting request on the page Requests): the pages of the P&ID it would change, drawn before and after on a copy of the project made for it — new symbols in green, the old place of what is removed in red and of what moves in grey; the project does not change, and when the pictures cannot be made the reason is written and the request can be approved as always. The AI reads with `screen` the page and object you have open and the fields not saved yet — that is how it knows what *here* means. All of it stays on your computer.
- **The dashboard answers only itself**: a request sent under another name, or a form of another site open in the same browser, is refused and changes nothing. It listens on `127.0.0.1`; an address of the network needs `--auth` (or `--network-without-login`); a proxy's name is declared with `--allowed-host`. Removing a password, or setting it again, ends that user's sessions.
- **Inside the chat** (an assistant that shows MCP Apps): a change can be shown as a card with Accept / Reject, an object as a card, the P&ID as a sheet you click. Accept there is your choice but not your signature: the assistant keeps its limits — it never confirms, a removal and an undo still wait for you in the dashboard.

## When something goes wrong

| What you see | Why | What to do |
|---|---|---|
| A change you made does not show (in a terminal, for an AI, or a new instance without lines in the drawing) | the file was saved, not loaded; a terminal command and an AI read the database; the buttons load only the files that changed | Load (the banner says which model); after a new instance, control and piping too |
| *PARTIAL — records skipped*, the tile stays red | one record of the file is wrong; the rest is loaded | read the `ERROR:` lines, correct that record (Fix… where shown), Load again |
| *changed since this page was opened … nothing saved* | the file was written meanwhile (a Load wrote tags back, another tab, an AI) | open the page again and redo the change |
| A new item has no tag | not loaded yet | Load the PFD model |
| An item got a **new tag** | its class changed (Replace, or the file), or the role of an object of a typical changed: it is another object | if it was a mistake, put the role back (or the class in the file) and Load: the old tag comes back |
| A new instance is drawn on a sheet of its own | a new equipment or instance gets its own sheet | tab Sheets: move it onto the sheet you want |
| A list does not start: *Close these files first …* | the list is open in LibreOffice (or locked by another program) | close it, press the button again |
| The new instance has no lines, no setpoints | control and piping rows of a typical reach an instance at their own Load | Load control and piping (or the Fix… *Load the piping model*) |
| *port … is open outside* on a new instance | a nozzle-for-every-instance or header rule is applied by its Fix…, not by the Load | Fix… on the message, or `openpnid do port_rules_sync` |
| *… is an object of an instance of the typical …* | instances are identical | change (or delete) the object of the typical: every instance follows |
| *… reads …, outside the typical* | a typical reads a sensor of the plant directly | Fix…: a signal port with the rule *one source for every instance* |
| *… is already on line …* / *… already carries …* | one nozzle, one line or one mounted object | connect the outlet again for a tee, or free the nozzle first |
| *… is an inlet: a line starts from an outlet* | the two ends are swapped | connect from the other end |
| A valve on a tap is reported | a tap is a branch for an instrument or a drain, not for a control valve | **put in line** |
| *line …: the 'to' end is open* | the object it ended at was deleted | Connections › Lines with an open end: attach it where it belongs |
| *warn: n orphan reference(s)* | the files still name something that is gone | tab Status › Clean orphans |
| A role is an error at the Check | the role is not in the catalog of that class | Fix… (choose the role), or add your own role (page Roles) |
| *warn: proposed attribute(s) not validated* | values proposed by an AI, a blueprint or an import, on the objects of the plant (a deleted object does not count) | read them and confirm (or correct) them in the forms |
| *warn: line(s) with fields proposed by an AI* | service, pipe class, DN, design conditions or insulation of a line written by an AI | open the line: confirm the fields (the box under the form) or write your own |
| The tag stayed behind when I moved a symbol | texts are on their own layers | Generate: they come back; or select symbol and texts together |
| An instance I moved in draw.io went back | instance blocks are rebuilt from the TYP page | lay out the `TYPICAL` page instead |
| A new object is in the parking, its lines missing | it had no place the program could find | drag it where it belongs, Generate again |
| My new pump has no lines | it is in the parking with its group, or an end of its lines is still there | drag the body out of the parking, save, Generate again |
| The drawing went back to an old state, or *does not match the database* | draw.io was open during Generate and saved its old copy | close draw.io, Generate again; or tab Drawings › versions |
| *data of n shape(s) changed in draw.io (Edit Data) is not read back* | the database is the master of the data | change it in the dashboard, Load, Generate |
| A completed list shows *completed · changed* | the data it is made of changed since | regenerate it, then **Reviewed, still valid**, or **Reopen** |
| A request of an AI is waiting | it asked to remove or to write in a shared library | page Requests: approve or reject |
| The AI says it *proposed* a change, and nothing changed | **The AI proposes, I accept** is on | the strip at the bottom: Accept or Reject; switch it off in the strip to let the AI write by itself again |
| *Proposal n: the project changed since it was proposed …* | the files changed after the proposal (you, another tab, another proposal) and it would now do something else | read its new changes in the strip, Accept again or Reject |
| A greyed proposal *It can no longer be carried out: …*, or *Proposal or request n could not be carried out* | what it names was deleted or changed after it was asked (a line deleted with the tap of the instrument it moves) | **Dismiss**; ask the AI again for what is still needed |
| In the chat the assistant answers with text only, no card | the app does not show MCP Apps (or not yet for a local server) | nothing is lost: the same tools work; use the dashboard to look |
| The AI does not know which object you mean by *here* | the dashboard was not open on this computer, or the page is not about one object | open the form of the object; or tell it the tag |
| *Refused: the request names the host … / comes from another site* | the dashboard answers only its own address and its own pages | open it as `http://127.0.0.1:<port>`; behind a proxy: `--allowed-host NAME` |
| *This project is open on the computer …* | the dashboard runs on the other computer | close it there, wait for the synchronisation (or *It is closed there* after a crash) |

## The best way to…

| Job | Best way | Instead of |
|---|---|---|
| Repeat a block in this project | a **typical** with instances: one change, every instance | copies that drift apart |
| Reuse a block in other projects | a **blueprint** (it carries lines, layout and your own roles) | copying JSON by hand |
| A one-off variant of a block | import the blueprint as an equipment, or *Duplicate*: a free copy | an instance that differs (impossible) |
| Physically identical pieces inside one block | *same as* (no data of its own) | two objects kept equal by hand |
| Feed every instance from one tank | rule **a nozzle for every instance** on the port | one line per instance by hand |
| Every instance from one header | rule **a branch from a header**: a tee per instance | taps on the header (a tap never carries a line) |
| A common sensor read by every instance | a signal port + rule **one source for every instance** | the sensor's tag written inside the typical |
| One instance joined differently | a line by hand at its port: the hand wins over the rule | a second typical |
| A valve in a pipe | make the line, then **+ in-line object…** | a line that ends on the valve |
| A valve bolted on a tank nozzle | **Mount** it on the nozzle, then pipe its other side | a line from the nozzle to the valve |
| An instrument on a pipe | a **tap** (`L0012`); a flow instrument goes **in** the line | a line to the instrument |
| A branch | connect the outlet again: the tee is made | two lines on one nozzle |
| Two lines that are one through a valve | **Join through the valve** | deleting one of them |
| Another kind of object in the same place | **Replace with another class…** (new tag, old one to the trash) | delete and redo the connections |
| Add many items | import a spreadsheet (preview first) | one form at a time |
| A wrong layout of one sheet | **Reposition** (preview, versions kept) | dragging everything by hand |
| Undo | `.bak`, trash, drawing versions, snapshots, AI sessions | editing the files back by hand |
| Close the Check | apply every **Fix…** first (each closes a family), then the errors in the forms, then the warnings that matter for the goal | reading the list top to bottom |
| Work with an AI | let it use the operations, review its *proposed* values, approve its requests | letting it edit the files |
