---
title: Installation
summary: What you need, how to install and start OpenPnID on Linux, macOS and Windows, the three optional programs, how to update and where your data is kept.
group: Start here
---

OpenPnID is a Python program with no other Python package behind it: it installs in a minute and leaves nothing in the system outside its own folder and a data folder of yours. The dashboard is a web page served by your own computer; nothing is sent anywhere.

::: quick
**From nothing to the dashboard**

1. Check Python: `python3 --version` must say 3.11 or newer.
2. Get the folder of the program and put it where you want to keep it, for instance `~/apps/openpnid`: `git clone https://github.com/openpnid/openpnid ~/apps/openpnid`, or download the archive from that page and unpack it there.
3. In that folder: `python3 -m venv ~/.venvs/openpnid` and `~/.venvs/openpnid/bin/pip install -e .`
4. Make the command reachable: `ln -s ~/.venvs/openpnid/bin/openpnid ~/.local/bin/openpnid`
5. `openpnid --version` prints the version; `openpnid web` starts the dashboard — open the address it prints, `http://127.0.0.1:8015/`.
6. For the pictures of the drawings install **draw.io desktop**; for the PDF of the datasheets, **LibreOffice**; for the history, **git**. All three are optional — a project whose [goal](help:dashboard#the-goal-of-the-project) has no drawing (*Lists only*, *Lists and RFQ*) never needs draw.io.
:::

::: note
**Let your AI guide you.** The folder of the program has two guides written for an AI assistant: `INSTALL_AI.md` (complete) and `INSTALL_AI_short.md` (for a free plan with few messages). They are also on the page of the repository, `https://github.com/openpnid/openpnid`. Paste one of them into the assistant you already use, or attach it, and write *Guide me through installing OpenPnID*: it asks which system you have, gives one step at a time, reads the output you paste back and checks the result at the end. The guides use only the commands of this chapter.
:::

## What you need

| | Needed for | Without it |
|---|---|---|
| **Python 3.11 or newer** | everything | nothing works |
| A web browser | the dashboard | the command line still does everything ([Commands](help:ref-commands)) |
| **draw.io desktop** | the SVG and PDF of the drawings that the dashboard shows; arranging a drawing by hand | the `.drawio` files are written complete, but the dashboard has no picture to show |
| **LibreOffice** | opening the lists and the datasheets (`.ods`, `.odt`); the PDF of the datasheets and of the RFQ package | the files are written; no PDF |
| **git** | the history of the project (snapshots) | no snapshots; the `.bak` copy of every save is still there |

This chapter covers **Linux** and **macOS** first; **Windows** has its own section below ([Install on Windows](#install-on-windows)).

## Install

The program is a folder: a clone of the repository, or the archive you downloaded unpacked. Installing means telling Python where it is and getting the command `openpnid`.

```
git clone https://github.com/openpnid/openpnid ~/apps/openpnid    # or: download the archive and unpack it there
```

**With a virtual environment (recommended).** It keeps OpenPnID apart from the Python of the system, which recent Linux distributions do not let `pip` touch (`error: externally-managed-environment`).

```
cd ~/apps/openpnid                              # the folder of the program
python3 -m venv ~/.venvs/openpnid               # once
~/.venvs/openpnid/bin/pip install -e .          # -e: the command uses this folder
mkdir -p ~/.local/bin
ln -s ~/.venvs/openpnid/bin/openpnid ~/.local/bin/openpnid
openpnid --version                              # openpnid and the version number
openpnid --help                                 # the list of the commands
```

If the last line answers `command not found`, `~/.local/bin` is not in your `PATH`: open a new terminal, or call the program by its full path `~/.venvs/openpnid/bin/openpnid`. On macOS the same commands work in the Terminal; install Python from python.org or with Homebrew (`brew install python`) if `python3 --version` is older than 3.11.

The `-e` matters: the command then runs the program **from its folder**, so replacing the folder (or `git pull`) updates it. Without `-e` the program is copied into the virtual environment and every update needs `pip install .` again.

**Without installing.** Nothing has to be installed at all: `python3 -m openpnid …` works from the folder of the program, and from any other folder with the folder of the program on `PYTHONPATH`. An alias gives the same comfort as the command:

```
alias openpnid='PYTHONPATH=~/apps/openpnid python3 -m openpnid'
```

Everywhere in this help `openpnid <command>` means the command however you start it.

| You see | What to do |
|---|---|
| `The virtual environment was not created successfully because ensurepip is not available` (Debian, Ubuntu) | the system Python lacks the module for virtual environments: the message names the package to install (`python3-venv`, or `python3.12-venv` with the version of your Python); install it with the command the message prints, then run `python3 -m venv ~/.venvs/openpnid` again |
| `error: externally-managed-environment` | `pip` was called outside the virtual environment: use `~/.venvs/openpnid/bin/pip`, not `pip` |
| `command not found` after `ln -s` | `~/.local/bin` is not in your `PATH` yet: open a new terminal, or use `~/.venvs/openpnid/bin/openpnid` |
| `File exists` from `ln -s` | the link is already there from an earlier installation: nothing to do |
| `Address already in use` from `openpnid web` | another dashboard is running: use its page, or start this one with `--port 8020` |

## Install on Windows

The same steps, in **PowerShell** (Start menu › *Windows PowerShell*). The program runs on Windows, is tested there by the automatic tests at every release and has been installed on a real office PC; tell us what you meet (`https://github.com/openpnid/openpnid/issues`).

### The easy way: install-windows.bat

1. Download the archive from `https://github.com/openpnid/openpnid` (*Code › Download ZIP*, or the zip of a release) and unpack it as `apps\openpnid` in your user folder. Keep that folder: the program runs from it.
2. Double-click **`install-windows.bat`** in it. It finds Python 3.11 or newer (if it is missing it offers to install it with `winget`, then asks you to start it again), makes the virtual environment `%USERPROFILE%\.venvs\openpnid`, installs OpenPnID there (the first time it needs the internet), adds the command `openpnid` to your `Path`, puts an **OpenPnID** shortcut on the Desktop and in the Start menu, and offers to install **draw.io desktop** and **LibreOffice** with `winget` when it does not find them. Nothing needs administrator rights.
3. Start OpenPnID with the shortcut: it runs **`start-windows.bat`**, which starts the dashboard and opens `http://127.0.0.1:8015/` in the browser. Keep its window open while you work; closing it stops the dashboard.

To remove OpenPnID: **Settings › Apps › OpenPnID › Uninstall** (the installer lists it there for your user), or double-click **`uninstall-windows.bat`** — the same thing. It removes the virtual environment, the `Path` entry, the shortcuts and the entry in *Apps*; your projects, the data of the program (`%LOCALAPPDATA%\openpnid`) and your settings (`%APPDATA%\openpnid`) stay, and so does the folder of the program (delete it by hand). Windows may warn the first time you run a `.bat` downloaded from the internet (*Windows protected your PC* › *More info* › *Run anyway*).

### Step by step

The same, typed in **PowerShell** — what the easy way does, and where to look when one of its steps fails.

1. **Python 3.11 or newer** from `python.org` (*Downloads › Windows*). In the installer tick **Add python.exe to PATH**. Check it in a new PowerShell window: `py --version`.
2. **The folder of the program**: with git (`git-scm.com`), or download the archive from `https://github.com/openpnid/openpnid` and unpack it as `apps\openpnid` in your user folder.

```
git clone https://github.com/openpnid/openpnid $HOME\apps\openpnid
cd $HOME\apps\openpnid
py -m venv $HOME\.venvs\openpnid
& $HOME\.venvs\openpnid\Scripts\python.exe -m pip install -e .
& $HOME\.venvs\openpnid\Scripts\openpnid.exe --version
```

3. **Make the command reachable**: add the folder of the virtual environment to your `Path` (once), then open a **new** PowerShell window:

```
[Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path", "User") + ";$HOME\.venvs\openpnid\Scripts", "User")
openpnid --version
openpnid web
```

4. Open the address `openpnid web` prints, `http://127.0.0.1:8015/`. Windows may ask whether Python may use the network: **private networks** is enough (the dashboard is served to this computer only).
5. **draw.io desktop**: the Windows installer (`.exe`) from `github.com/jgraph/drawio-desktop`; it is found in `Program Files` or in your user programs by itself. **LibreOffice** from `libreoffice.org`, found in `Program Files` too.

| You see (Windows) | What to do |
|---|---|
| `Python was not found; run without arguments to install from the Microsoft Store` | Python is not installed, or the box *Add python.exe to PATH* was not ticked: run the installer from python.org again (*Modify*), tick it, open a new window |
| `cannot be loaded because running scripts is disabled on this system` | you typed `Activate.ps1`: it is not needed — call the programs of the virtual environment by their path, as above |
| `'openpnid' is not recognized as the name of a cmdlet` | the `Path` line was not run, or the window is the old one: open a new PowerShell window, or use `& $HOME\.venvs\openpnid\Scripts\openpnid.exe` |

On Windows the database and the libraries are kept in `%LOCALAPPDATA%\openpnid`, the list of the projects and your settings in `%APPDATA%\openpnid`; to update, answer *Yes* to the question of the dashboard and press **Update** ([Update](#update)), or `git pull` in the folder of the program (or replace it with the new archive and double-click `install-windows.bat` again) and start the dashboard again.

## Start the dashboard

```
openpnid web
```

prints `openpnid web: http://127.0.0.1:8015/   (Ctrl+C to stop; other projects: /projects)`: open that address in the browser. Started inside a project folder it opens that project; anywhere else it opens the **Projects** page, where you create your first project ([Quick start](help:quick-start), [Worked example](help:worked-example)). The dashboard runs as long as the terminal is open; **Ctrl+C** stops it. Your work is in the files of the project, not in the dashboard: stopping it loses nothing.

| Option | What it does |
|---|---|
| `--port 8020` | another port, when 8015 is taken (`Address already in use`) or to run a second dashboard |
| `--host 0.0.0.0 --auth` | serve the dashboard to the other computers of the network, with a login: [Team and projects](help:team-projects#a-dashboard-for-the-team-login-and-roles) |

To have it always running on Linux without a terminal, `openpnid service --install` writes a systemd user unit; the commands to enable it are in [Team and projects](help:team-projects#a-dashboard-for-the-team-login-and-roles).

## An AI that works on a terminal

An assistant that runs `openpnid` commands in a terminal (instead of the MCP server of [Working with an AI](help:ai)) says who it is once, in that terminal, before its first command — so that its values are `proposed`, its removals wait for your approval and the audit trail names it:

```
export OPENPNID_ACTOR="ai:<your name>"
```

On Windows, in PowerShell:

```
$env:OPENPNID_ACTOR = "ai:<your name>"
```

It holds for that terminal: a new terminal needs it again. An operation that removes something, asked by a program that did not say who it is (no `--actor`, no `OPENPNID_ACTOR`, and no terminal of a person), is refused with `error.code` `actor_missing`; you, typing on your own terminal, are not asked anything.

## draw.io desktop

OpenPnID writes its drawings as plain `.drawio` files and asks **draw.io desktop** to export the pictures (SVG, and PDF on request) that the dashboard shows. It is also the editor in which you arrange a drawing. Install it from the releases page of the project (`github.com/jgraph/drawio-desktop`): the `.deb` or `.rpm` package, the snap, or the AppImage on Linux; the `.dmg` on macOS.

The program looks for it in this order:

1. the path of this computer: Dashboard › tab **Settings** › *This computer* › *draw.io desktop* — use this for an AppImage or an unusual place (it is kept in the user folder, `config.json`, so a project shared between two computers can find draw.io in a different place on each); `toolchain.drawio` in `project.json`, the way of older projects, still counts after it;
2. a command `drawio`, `draw.io` or `drawio-desktop` in the `PATH`;
3. the usual places: `/opt/drawio/drawio`, `/usr/bin/drawio`, `/snap/bin/drawio`, `/Applications/draw.io.app` on macOS.

**Export of the drawings: off** (Settings › This computer) never starts it: the drawings are written, without SVG and PDF, and the messages say *switched off* — for a draw.io that cannot work on this computer (a snap that cannot read the temporary folder) or a slow computer.

When it is not found, every command that makes a drawing ends with `Export skipped: draw.io desktop executable not found: …` and the page **Drawings** says `Executable: NOT FOUND`. The drawing itself is complete: install the program and press **Export SVG + PDF** on the Drawings page, nothing has to be generated again. More in [Drawings](help:drawings#export-through-draw-io-desktop).

::: warning
**Close a drawing in draw.io before you Generate it.** draw.io does not lock its file: left open, it keeps the old drawing in memory and writes it over the new one at the next save. The dashboard reminds you every time ([Dashboard](help:dashboard#generate-what-it-does-before-and-what-it-asks)).
:::

## LibreOffice and git

**LibreOffice** opens every list OpenPnID writes (`.ods`) and the datasheets (`.odt`); the program calls it by itself only for the PDF (`datasheets --pdf`, the RFQ package). It is found as the command `soffice` or `libreoffice`, or in `/Applications/LibreOffice.app` on macOS. A list that is **open in LibreOffice** cannot be written again: the dashboard names the files to close.

**git** is used for the snapshots of the project ([Dashboard](help:dashboard#history-snapshots)). Nothing has to be configured: the first snapshot creates the history, on this computer, outside the project folder. You need not know git.

## Update

At every start the dashboard asks, on top of the first page: **Check for updates? Yes / No**. *Yes* reads the list of the releases of OpenPnID on GitHub, once — that is the only address the program ever reaches, and the request carries nothing of your projects (only the name and the version of the program). *No*, or closing the question with **×**, means no for this time. Nothing is checked by itself: no check in the background, no daily check.

*Tired of answering? Choose once in Settings › This computer* — the line under the question. There, **updates** has three choices for this computer: *ask at every start* (the default), *check at start without asking*, *never check*. The button **Check for updates** next to it works whatever the choice; so does the page [Updates](page:/updates) and, from a terminal, `openpnid update` (`openpnid update --choice never` sets the choice).

After an update — by the dashboard or by hand — the first start with the new version says *OpenPnID was updated from … to …: what is new*: the link opens the notes of every version since the one this computer ran before (page Updates, *What is new since …*); **×** closes the line. The notes are written for the user: what you see and what to do, version by version.

When a newer version is out, a strip says *Version … is out: what is new · Update*. **What is new** opens the page Updates with the notes of the release. **Update** runs only when you press it:

- **a clone of the repository** (the folder of the program has `.git`): `git pull` in the folder — git refuses the update if you changed files of the program, and says which;
- **a folder unpacked from the archive**: the archive of the release is downloaded and checked against its SHA-256 checksum published with the release, unpacked, its version checked, then copied over the folder of the program (your own files next to it are left alone). If anything does not match, nothing is changed.

Then, when the installation itself changed, the program is installed again in the same environment (`pip install -e .`), and the dashboard starts again by itself: the page reloads when it is back. The version of before is kept — the commit for a clone, a copy of the folder for an archive, in `<user data>/updates/` — and the page Updates offers **Back to …** (`openpnid update --back`). On Windows, **`start-windows.bat`** starts the dashboard again after an update; `start-windows.bat --update` updates before starting.

By hand it works as before: replace the folder of the program with the new one (with a clone: `git pull` in it), then **stop the dashboard and start it again**. A dashboard left running after an update by hand says so in a red box on top of every page — *OpenPnID was updated to …, but this dashboard is still running …* — because it still shows its old pages while the commands it runs are already the new ones. If you installed without `-e`, the program is a copy inside the virtual environment: Update cannot change it (the page says so) — run `pip install .` again after updating the folder, or install once with `pip install -e .`.

Nothing has to be done to the projects. When a new version needs a new table or view, the database of each project is brought up to date by itself the first time it is opened (`Database upgraded from schema … to … (nothing is renumbered)`): tags, ids and line numbers do not change. Before that upgrade a **safety copy** of the project as it was — its database, `project.json` and the model files — is put in `<user data>/backups/<code>/<date>_schema_<old>/` (`Safety copy of the project before the upgrade of the database: …`); the program never deletes these copies, delete old ones by hand when you no longer need them. `openpnid verify`, run in a project folder, proves that nothing was renumbered.

## Where things are kept

| What | Linux | macOS |
|---|---|---|
| **Your projects** | where you create them: each is a folder with `project.json`, the model files, the drawings and the lists | the same |
| The database of each project, the history of the snapshots, your blueprint and pipe-class libraries; the safety copies made before an upgrade (`backups/`) and the version kept by Update (`updates/`) — the *user data* | `~/.local/share/openpnid/` | `~/Library/Application Support/openpnid/` |
| The list of known projects, your user name, the passwords of a team dashboard, the settings of this computer (`config.json`: draw.io, updates, plugins) | `~/.config/openpnid/` | `~/Library/Application Support/openpnid/` |

The **project folder is the project**: copy it, synchronise it or back it up as any folder. The database is a local copy that every computer rebuilds from the model files with the same tags, so it is not in the project folder and need not be backed up ([Team and projects](help:team-projects#one-project-on-two-computers)). The environment variables that move these folders are in [Files](help:ref-files).

To remove OpenPnID: delete the folder of the program, the virtual environment (`~/.venvs/openpnid`), the link in `~/.local/bin` and, if you want no trace, the two folders of the table. Your project folders are never touched.

::: example
**First start on a new computer**

1. `python3 --version` answers `Python 3.12.3`: fine.
2. The archive is unpacked in `~/apps/openpnid`. In a terminal: `cd ~/apps/openpnid`, `python3 -m venv ~/.venvs/openpnid`, `~/.venvs/openpnid/bin/pip install -e .`, `ln -s ~/.venvs/openpnid/bin/openpnid ~/.local/bin/openpnid`.
3. `openpnid web` prints the address; the browser shows the **Projects** page with no project yet.
4. **New project**: folder `~/projects/dry`, code `15P-DRY`, name `Drying demo`, **Create**. The dashboard of the project opens: six tiles, all `loaded`, zero counts.
5. draw.io is not installed yet: after the first **Generate** of a drawing the output ends with `Export skipped: draw.io desktop executable not found`. Install the `.deb`, open **Drawings**, press **Export SVG + PDF**: the picture is there.
6. Go on with the [Worked example](help:worked-example).
:::
