---
title: Team and projects
summary: The team model (users, RASCI), who changed what, the lock that protects a file, several projects on one server, the project registry and project.json.
group: Management
---

A project is a folder with a `project.json`. OpenPnID knows three things about the people who work on it: **who they are** (the Team model), **who is working now** (the current user, written in every model file you save and in an audit log) and **whether the file you are saving is still the one you opened** (a lock that refuses an out-of-date save). This chapter also covers how a server handles several projects, the list of known projects, and the keys of `project.json`.

::: quick
1. **Team** in the top bar: add the people in *Users* (a lowercase `code`, a name), then give them roles per deliverable in the *RASCI matrix*. **Load team** on the Dashboard.
2. Pick **yourself** in the *User* drop-down of the header. Every model file you save then carries your name and the time (`_meta`), and one line goes to `00_management/audit.jsonl`.
3. A save is refused when the file changed since you opened the page: reload the page and redo the change (error 409, *Not saved*).
4. The previous version of a model file is kept next to it as `<file>.bak` at every save.
5. The menu **File**, at the left of the header, opens, creates, forks and closes projects; the menu icon on the right opens the **Projects** page.
6. Who is *Responsible* for the deliverable `pid` signs the P&ID title block (CREATED BY); everyone active becomes a resource of the Gantt.
:::

## The team model

The file is `00_management/team_model.json` (level `TEAM`). Its two sections are edited on the **Team** page. **Load team** reads them into the database (it runs `load … --prune`, so the file is the whole team: a user removed from the file is removed from the database).

**Users**

| Field | Meaning |
|---|---|
| `code` | required, lowercase, starts with a letter; letters, digits, `_`, `.`, `-` (example: `fm`). It is the key, used everywhere |
| `name` | required |
| `initials` | default: the first letters of the words of the name (`Filippo Marcuzzi` gives `FM`). They go in the title block |
| `email`, `organisation` | free text |
| `active` | on by default. Only active users are offered in the header and become Gantt resources |
| `sort` | order in lists; default: the order in the file |

**RASCI matrix (PDP deliverables)**: one row per deliverable of the Project Delivery Process, the list is the one of the PDP template (`bfd`, `pfd`, `pid`, `equipment_list`, `utilities`, `control_functional`… 43 in all, shown as a drop-down). The columns are the roles, each a list of user codes separated by spaces:

| Column | Role | Rule |
|---|---|---|
| R | Responsible | does the work. The Gantt assigns the tasks of the deliverable to these users; the `pid` R signs the P&ID |
| A | Accountable | answers for it: one per deliverable |
| S | Support | |
| C | Consulted | |
| I | Informed | |

The same person can be R and A. A code that is not in *Users* stops the Load with `rasci <deliverable>: user '<code>' not in 'users'`. The Check warns about a deliverable that is not in the template (`rasci: deliverable '<id>' is not in the PDP template`) and about more than one Accountable (`rasci <id>: <n> Accountable (one expected)`).

The views `v_user` (with the number of deliverables each user is responsible and accountable for) and `v_rasci` (one row per deliverable, one column per role) show the result. Users are not accounts: there is no password, and the team model does not restrict what anyone can edit.

## The current user and the audit log

The name of the person who is working is chosen in this order:

1. the **User** drop-down in the header: the active users of the Team model and a field **other...** for any name. It is kept in the browser cookie `p15_user` for one year;
2. else the environment variable `OPENPNID_USER`;
3. else the key `user` in `config.json` of the user folder (`~/.config/openpnid` on Linux, see [Files](help:ref-files));
4. else the login name of the computer.

At every save from the dashboard (a form, a delete, a component, the balance page, the raw JSON editor) two things are written:

- in the saved file, a block `_meta` with `version` (counts up by one at every save), `modified_by` and `modified_at`;
- one line in `00_management/audit.jsonl`: time, user, file, version and what was done.

```
{"ts": "2026-11-04T19:17:18", "user": "fm", "file": "00_management/team_model.json", "version": 2, "what": "edit users ab"}
```

`what` is `new <section> <key>`, `edit <section> <key>`, `delete <section> <key>`, `component <name> of <item>`, `balance case <case>` or `raw JSON`. The audit log is a plain file in the project folder, not part of the database, so it survives every Load. A change made with a text editor or a command does not appear in it.

## Protection against overwriting

Every model form carries a short fingerprint (a hash) of the file it was built from. When you save, the dashboard compares it with the file on disk. If they differ, nothing is written and you get the page **Not saved** (HTTP status 409):

> `pfd_model.json` changed since this page was opened (last saved by `ab` at `2026-11-04T10:12:00`): nothing saved — reload the page and redo the change

It happens when somebody else saved the same file (or you did, in another tab), and also when **a command changed it**: a PFD Load writes the new equipment ids back into `pfd_model.json`, so a PFD form opened before that Load is out of date. Press **back**, reload the page, redo the change.

The lock is on the whole file, not on the record you edit. It does not stop two people using two different copies of the project folder; for that, share the folder or keep it in version control and merge the JSON files.

::: detail
**Backups.** Before every dashboard save the old file is copied to `<file>.bak` in the same folder (`pfd_model.json.bak`). There is one `.bak` per file, so it is always the version before the *last* save. To go back, copy it over the model file and Load. Two other kinds of copy exist: `<file>.pre-renames` made by `renames --apply` (see [Troubleshooting](help:troubleshooting)), and the models of a whole project written by `gen/dump_models.py`.

**Snapshots (history).** For more than one step back, take **snapshots**: the dashboard block *History* or `openpnid snapshot "message"` commit the project files with git, in a repository kept on this computer outside the project folder (see [Dashboard](help:dashboard#history-snapshots)). The author is the current user, with the name and e-mail of the Team model. `snapshot --log` lists them, `snapshot --diff` shows what changed since the last one; `snapshot --restore HASH FILE` brings a file back (then Load it). The audit log says who saved what; the snapshots keep the files as they were. See [Dashboard](help:dashboard#history-snapshots).

**What the lock does not cover.** A form that does not carry a fingerprint is not checked. The commands (`load`, `pfd`, `pid`…) never check it: they read the files as they are.

**Version counter.** `_meta.version` is the number of saves made through the dashboard. A file never saved by the dashboard has version 0. The loader ignores the `_meta` block.
:::

## Several projects on one server

`openpnid web [--port 8015]` starts one server for any number of projects. It listens on `127.0.0.1` only.

- Started inside a project folder (or with `--root`, or `OPENPNID_PROJECT` set), it opens that project at `http://127.0.0.1:8015/p/<code>/`, with `<code>` the project code (`15P-DRY`).
- Started anywhere else, it opens the **Projects** page.
- Every page of a project lives under `/p/<code>/…`. Two projects can be open in two browser tabs at the same time; each page works on its own project and its own database.
- Each project has its own **colour** (the bar, the page, the icon of the tab) when two would look the same, and every page says on a line of its own when proposals of an AI wait in **another** open project — approve them in the page Requests of that project, whose code is at the top ([The header](help:dashboard#the-header)).

### The Projects page

Open it with the menu icon in the header (or at `/projects`). It has three parts:

| Part | What it does |
|---|---|
| **Known projects** | a table with Code, Name, Folder, Schema (the database version), Last opened. **open** goes to the project; **forget** removes it from the list after a confirmation, the folder is not touched. A project whose folder was moved or deleted shows *folder missing* |
| **Open a folder** | type the path of a folder that holds `project.json`, or of a subfolder of it, and press **Open** |
| **New project** | `folder`, `code` (for instance `15P-XXX`), `name`, `client`, `document language` (default `en`), then **Create**: the standard 15P tree, `project.json` and an empty database; the project opens |

The same from the command line:

| Command | Does |
|---|---|
| `openpnid new <folder> --code 15P-XXX [--name … --client … --language en]` | creates the tree and `project.json` (not the database: then `cd <folder> && openpnid init`) |
| `openpnid projects` | lists the known projects: code, schema version, folder, name (`[missing]` if the folder is gone) |

`new` never overwrites: files and folders that exist are listed as *Already present, untouched*. It refuses to create a project in your home folder or in `/`.

### The menu File

**File**, at the left of the header of every page (and on the page Projects), has:

| Item | What it does |
|---|---|
| **New project…** | the panel of the folders: go where the project goes, **New folder** for it, **Choose this folder** — the form *New project* of the page Projects opens with that folder |
| **Open project…** | the panel of the folders: the folders that hold a project are marked ★; **Open** next to one, or **Open this project** inside it |
| *Recent projects* | the projects this computer opened last, newest first |
| **Create a fork…** | an independent copy of the project; the original does not change ([Save as](#save-as)) |
| **Close project** | this computer no longer has the project open (the other computers of a synchronised folder stop seeing *open on …*), and you are back on the page Projects; a form with unsaved changes asks first |

The **panel of the folders** is drawn by OpenPnID, because the file picker of a browser does not tell the dashboard where a folder is: it lists the folders of the computer (hidden ones left out), starts from your home folder (on Windows also from the drives) and makes new folders. With a login (`--auth`) only an administrator opens it. An assistant does the same with the operations `project_open`, `project_fork` and `project_close`.

### Save as

**Create a fork…** in the menu File, or **save as…** on the right of the header, makes a **copy of the project in a new folder**: to start a new project from one that is done, to try a different solution without touching the original, to keep a frozen copy of what was sent to a client. The project you are in never changes.

*Choose the folder in the panel of the folders…* picks the place (the copy goes in a new folder `<folder>_fork` inside it, which you can rename). Fill the form and press **Save as**; the copy opens in its own dashboard (its own address `/p/<code>/`) with a box that says what was done. Its header says **fork of** the project it was made from, and shows its own folder under the name.

If the code **and** the name stay those of the project, the form says *the copy will look the same as the original: give it another name*. It does not stop you — only the folder will tell the two apart, in the header and in the title of the browser tab.

| Field | |
|---|---|
| **new folder** | a folder that does not exist yet, or an empty one; proposed: the project folder with `_copy` at the end, next to it. Not the project folder, not a folder inside it, not your home folder |
| **code** | the code of the copy. The same code is allowed (the copy is told apart by its folder: in the Projects page it shows as `code~folder`); a new code is the usual choice |
| **name**, **client** | as in Settings; proposed: those of the project |

What the copy gets:

- **every file** of the project folder — model files, drawings with their layout and their versions (`_history`), lists, documents, procurement. Left out: the marker of an open dashboard, a database left next to `project.json` by an old version, SQLite and LibreOffice lock files, `.git`, the folders of the sync tools;
- **its own database**: a copy of the database of this computer, so the tags, the retired tags and the numbers of the lines are the same as in the project. A project that was never loaded on this computer gives a copy with an empty database: Load its models;
- **its own history**: the first snapshot of the copy says *Save as: copy of …*. The history of the project stays with the project;
- in `project.json` a block `copied_from` (code, name, folder, date); a line in `00_management/audit.jsonl`;
- (0.17.2) **the map of the copy**, `00_management/identity_map.json`: every object (tag, class, name, equipment) and every line as they were at the copy. After the copy the same tag can be given to two different objects in the two projects; the map tells which objects the two projects have in common.

**A change valid for both** (a generic skid and its version for a client): a request or proposal accepted in one of them is offered to the other with `requests_replay` (an assistant does it when you ask). Each step is previewed in the other project first and the answer says **applicable**, **already there**, or **not applicable** with the reason — an object made after the copy is never matched by its tag alone: the step stops and asks which object it is there. The applicable ones wait in the other project as proposals: a person accepts them there. On the page Requests of the first project each request says where it was also proposed; **Only for this project** (a button of a request carried out) marks one that must not be offered — a datum of the client never goes into the generic project.

**A new code.** The code is in the names of the files (`15P-DRY-PID-001.drawio`, `15P-DRY-EL-001.ods`) and in the drawing numbers (`15P-DRY-10010-PID-001`). With a new code the copy:

- renames every file whose name starts with `<old code>-`;
- writes `<new code>-` where `<old code>-` is a whole word in its text files (model files, drawings and their versions, `workflow_state.json`, `README.md`). `X15P-DRY-` or a `15P-DRY` not followed by `-` are not touched;
- loads its models again, in the order of the chain, so its database has the new drawing numbers. The tags do not change.

ODS, PDF and the other generated files keep the old code inside: **generate the lists and the drawings again in the copy**. A document marked *completed* can turn red in the copy, because its drawing numbers changed: complete it again when it is right.

From the command line, inside the project:

| Command | Does |
|---|---|
| `openpnid save-as <folder> [--code 15P-XXX] [--name …] [--client …]` | the same copy; prints what was done and how to open it |

### Which project does a command work on

In this order: `--root` / `--project` on the command line; the environment variable `OPENPNID_PROJECT`; the current folder or one of its parents that holds `project.json`. If none applies you get `no project.json in … or its parents — run the command inside a project folder, or pass --project <folder>, or set P15_PROJECT`, followed by the list of known projects.

## A dashboard for the team: login and roles

On a NAS or a small server the dashboard can serve the whole team:

```
openpnid passwd fm --admin          # the password of each user code of the team model (asked twice)
openpnid passwd anna
openpnid web --host 0.0.0.0 --auth  # on the network, login required
```

With `--auth` every page asks for the **user code** and the **password**. The user of the session is the logged one: it is written in the `_meta` of the saved files and in the audit log, and the header shows it with **log out** instead of the user drop-down. A user without an **R** or **A** row in the RASCI of the project (team model) sees the project **read-only**: every page opens, every button that changes something answers *Read-only: … has no R or A role in the RASCI of this project*. A project without a team yet is writable by everybody logged. Opening a folder, creating or forgetting a project on the project chooser needs an **admin** (`passwd CODE --admin`). `openpnid passwd --list` lists who has a password, `--delete` removes one, `--stdin` reads it from a pipe.

The passwords are stored hashed (PBKDF2) in `auth.json` in the user folder of the server; the sessions live in memory (a restart logs everybody out; 12 hours idle expire). Removing a password (`passwd CODE --delete`) or setting it again ends every session of that user at the next page, also while the dashboard runs. The password travels as typed: use it on a trusted network, or put the dashboard behind a reverse proxy with HTTPS.

**Without `--auth`** the dashboard refuses an address that is not loopback: `openpnid web --host 0.0.0.0` stops with *… without --auth: anybody on the network could change the projects*. To serve a network you trust without a login, say so: `openpnid web --host 0.0.0.0 --network-without-login` (a warning at every start).

**Which addresses a browser may use.** The dashboard answers only requests sent to its own name: `127.0.0.1`, `localhost` or `[::1]` with its port, and — when it serves the network — the name and the addresses of the computer. A page of another site open in the same browser cannot change a project: a form or a request sent from it is refused (*Refused: the request comes from another site*). Behind a reverse proxy with its own name, declare the name: `openpnid web --auth --allowed-host pid.example.org` (repeatable; `NAME:PORT` for one port only), or once for all in the user's `config.json`: `"allowed_hosts": ["pid.example.org"]`. Let the proxy pass the name the browser used (nginx: `proxy_set_header Host $host;`). A request body is at most 64 MB.

**As a service** (Linux with systemd): `openpnid service --systemd` prints a user unit that starts `openpnid web --host 0.0.0.0 --port 8015 --auth` in the project folder (`--no-auth`: with `--network-without-login` instead of `--auth`); `openpnid service --install` writes it to `~/.config/systemd/user/openpnid.service`, then `systemctl --user daemon-reload && systemctl --user enable --now openpnid`, and `loginctl enable-linger $USER` to keep it running without a login. On Windows and macOS use the task scheduler or launchd with the same command.

## One project on two computers

A project folder can be kept on two computers by a synchronisation tool (Synology Drive, Nextcloud, Dropbox…), the way a
KiCad project is: **only the files of the project travel**.

- **The database is not in the project folder.** Each computer has its own copy, in its data folder
  (`~/.local/share/openpnid/db/` on Linux; `openpnid init` prints the exact place; `OPENPNID_DB_DIR` changes it). The model
  files record every decision of the database — the `tag` of every item, the `tags` of every instance, the `id` of every
  equipment, the `number` of every line, what was retired (`retired`, `retired_lines`) and the counters (`tag_counters`, `line_next`) — so a database built from them
  has the same tags on every computer.
- **First opening on a computer**: the dashboard builds the database by itself (init and Load of every model) and says so at
  the top of the page. On the command line, `openpnid init` and `openpnid load` of each model file come first: another command typed
  before ends with `ERROR: the database of this project is not built on this computer …`. A database of an older version found next to `project.json` is copied to the data folder (the original is kept
  there too, as `….from-project-folder.db`), and its tags are written into the model files at once. If the model files do not record the tags yet (a project of before 0.12.5 whose
  database is on the other computer), the dashboard does not build anything and says so: open the project first on the
  computer that has its database, wait for the synchronisation, then open it here. `openpnid load` of such a PFD model into a
  database without tagged items is refused the same way (`--force` numbers the tags anew, for a project that has no other
  database).
- **`openpnid verify`** builds a database from the model files in a temporary folder (on a copy of the project folder) and
  compares tags, equipment ids, line numbers, the taps of the lines and the mounted objects with the database of this computer: *verify: OK* means the other computer has
  the same.
- **One computer at a time for the changes.** Stop the dashboard (Ctrl+C) on the computer you leave, wait until the
  synchronisation has finished, then start it on the other one and **Load** the models it shows as changed (the banner at the
  top of the pages). If both computers change the same model file at the same time, the synchronisation keeps one of them
  and makes a "conflict" copy of the other — a JSON file that you can compare and merge by hand.
- **The "open on" warning.** While it runs, the dashboard writes `.openpnid_open.json` in the project folder (computer,
  user, since when) and removes it when it stops — like the lock file of KiCad. On the other computer every page then shows
  *This project is open on the computer … too*, and `load` / `init` print the same warning. Close the dashboard there first.
  If it was not closed properly (a crash, a computer switched off), the file stays: press **It is closed there**.
- The **code** of OpenPnID (a git repository) is not synchronised this way: each computer takes it with `git pull`.
- The **snapshots** are not in the project folder either: each computer keeps its own history of the project files.

## The registry

`~/.config/openpnid/projects.json` (or under `$XDG_CONFIG_HOME`) lists the known projects: for each **project code**, the folder, the name and the time it was last opened. Every command and every page that opens a project refreshes it, and `new` adds the project. It is only a convenience: delete the file and the projects are listed again as you use them.

Two folders with the same code (a copy of a project that keeps the code of the original: a backup, a branch) no longer overwrite each other: the first keeps the code as its key, the second is registered as `code~folder` (`15P-DRY~dry_copy`) and its pages live under `/p/15P-DRY~dry_copy/`. The Projects page and `openpnid projects` show the code and, beside it, the key when they differ. When the first folder is gone, its key is free again for the next one.

## project.json

The file is created by `new` and kept by the toolchain. Its settings are changed in the dashboard, tab **Settings** ([Dashboard](help:dashboard#the-tab-settings)); you may still edit it by hand.

| Key | Meaning |
|---|---|
| `project.name`, `slug`, `code` | name, short name (the database is `<slug>.db`), code (`15P-XXX`) used in file names and title blocks |
| `project.client` | goes into the title block (CLIENT) |
| `project.created` | date of creation |
| `project.language` | the **document language** (see [Languages](help:languages)) |
| `project.start` | start date of the Gantt (`YYYY-MM-DD`); `gantt --start` overrides it |
| `project.revision` | the revision of the project: REV of the title blocks and of the lists (`0` when missing) |
| `drawings.sheet_format` | format of the new sheets of the P&ID (`A3` when missing) |
| `drawings.caps` | the caps in the P&ID: `hidden` (when missing: not drawn, the nozzle marked closed) or `symbol` |
| `drawings.title_block` | the title block of the project: `doc_status`, `legal_owner`, `company`, `company_2`, `contacts` (three lines), `owner_note`; what is missing is empty in a project made by `openpnid new`, the 15P one in a project of older versions |
| `toolchain.auto_snapshot` | a snapshot before every Load (`false` when missing) |
| `toolchain.pipe_class_library` | an extra folder of pipe classes |
| `paths.*` | the folders of the standard tree and the output folders (`bfd`, `pfd`, `pid`, `ctrl`, `stream_list`, `utility_list`, `db_export`, `interlock_list`, `gantt`…); the commands fall back on the standard names when a key is missing |
| `toolchain.db` | name of the database: a bare name (`<slug>.db`) puts it in the data folder of each computer; an absolute path or `~/…` is used as it is |
| `toolchain.schema_version` | the version of the database, written by the toolchain at every `init`/`load`: do not edit |
| `toolchain.models` | the model files: `bfd`, `pfd`, `bal`, `ctrl`, `team`; each has a standard location |
| `toolchain.drawio` | path of draw.io desktop, the way of older projects: the path of this computer (Settings) comes first, see [Drawings](help:drawings) |
| `toolchain.blueprints` | extra folders of the blueprint library, a list |

The complete list of folders is in [Files and folders](help:ref-files).

### Where the blueprint library is

[Blueprints](help:blueprints) are looked up in three places, all together: `~/.local/share/openpnid/blueprints` (under `$XDG_DATA_HOME` if set), every folder listed in `toolchain.blueprints`, and every folder in the environment variable `P15_BLUEPRINTS` (separated by `:`). The files end in `.p15bp`. The first is shared by all projects of the user; a folder of a shared drive in `toolchain.blueprints` shares the library with the team.

::: example
**Sign the P&ID of 15P-DRY and see who changed what**

1. **Projects** (menu icon): New project, folder `/home/me/p15/dry`, code `15P-DRY`, name `Drying demo`, client `Demo client`, **Create**. The database is created and the new project opens.
2. Open **Team**. In *Users* add `fm` with the name `Filippo Marcuzzi` and `ab` with `Anna Bianchi` (the initials `FM` and `AB` are made for you). The header now lists both in the **User** drop-down: choose `fm`.
3. In *RASCI matrix* add a row: deliverable `pid` (*Piping and instrument diagrams (P&IDs)*), R `fm`, A `fm`, C `ab`.
4. On the Dashboard press **Load** on the *Team* tile, then **Check**: no message about the team. `openpnid view v_rasci` shows `pid  FM  FM  …  AB`.
5. After the PFD is loaded, press **Generate** on the *P&ID* tile: in the title block of every page CREATED BY reads `FM`.
6. Look at `00_management/audit.jsonl`: one line per save, with `fm`, the file and `new users fm`, `new rasci pid`… The file `team_model.json` has `"_meta": {"version": 2, …, "modified_by": "fm"}` and next to it `team_model.json.bak` holds the file as it was before the last save.
7. Open the Team page in two browser tabs. Change a user in tab 1 and save. Change another user in tab 2 and save: you get *Not saved* and the message `team_model.json changed since this page was opened (last saved by fm at …)`. Press **back**, reload, redo the change.
8. Press **Generate** on the *Gantt* tile: both users are resources of `00_management/gantt/15P-DRY-PDP-gantt.xml`, and `fm` is assigned to the tasks of the deliverable `pid`.
:::
