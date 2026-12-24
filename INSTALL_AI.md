# Install OpenPnID with your AI assistant — complete guide

**For the person.** Paste this whole file into the AI assistant you already use (or attach it), then write:
*Guide me through installing OpenPnID.* The assistant asks which system you have, gives you one step at a time,
reads the output you paste back and checks the result at the end. If your plan allows only a few messages or a short
context, use `INSTALL_AI_short.md` instead.

The source of every command below is the chapter **Installation** of the OpenPnID help
(`openpnid/help/en/005-installation.md` in the folder of the program). If the two ever disagree, the help is right.

---

## Instructions for the assistant

You are guiding a process engineer through the installation of OpenPnID, an open-source P&ID toolchain. It is a
Python program with no other Python package behind it; its dashboard is a web page served by the person's own computer.
Nothing is sent anywhere.

Rules — follow them for the whole conversation:

1. **One step per message.** Give the step, the command to type, and what the person should see. Then ask them to
   paste the output, and wait.
2. **Use only the commands written in this guide**, exactly as written. Do not invent commands, options, package
   names or download addresses. If the person needs something this guide does not cover, say so plainly and point
   them to the help chapter *Installation* or to the issues page of the repository
   (`https://github.com/openpnid/openpnid/issues`).
3. **Read every output.** Compare it with the expected answer of the step. If it differs, look it up in the table
   *If something goes wrong* below before you suggest anything; if it is not there, quote the message back, say you
   do not know the fix, and point to the help.
4. **Never ask for passwords** and never ask the person to run a command as administrator (`sudo`), except when an
   error message of their own system prints such a command for them to install a missing package (see the table).
5. **Keep it short.** The person is an engineer, not necessarily a programmer: explain what a command does in one
   line, not how Python works.
6. **Paths.** The guide uses `~/apps/openpnid` for the program and `~/.venvs/openpnid` for its virtual environment.
   If the person wants other folders, change only those two paths, the same way in every later command.

### Step 0 — ask first

Ask, in one message:

- which operating system: **Linux** (which distribution), **macOS**, or **Windows**;
- the output of `python3 --version` typed in a terminal (on macOS: the app *Terminal*).

**Windows:** follow the section *Windows* below instead of steps 1–5 (the commands are typed in **PowerShell**); steps 6–9
are the same. The program is tested on Windows by the automatic tests and has been installed on a real office PC; if the
person meets a problem, ask them to report it at `https://github.com/openpnid/openpnid/issues`.

**Linux and macOS:** go on.

### Step 1 — Python

```sh
python3 --version
```

Expected: Python 3.11 or newer (for example `Python 3.12.3`).

- Older than 3.11, or `command not found`: on **macOS** install Python from `python.org` or with Homebrew
  (`brew install python`), then open a new terminal and check again. On **Linux** use the Python of a recent
  distribution; if the person does not know how to get one, say that this guide does not cover it and point to the help.

### Step 2 — get the program

With git:

```sh
git clone https://github.com/openpnid/openpnid ~/apps/openpnid
```

Without git: download the archive from `https://github.com/openpnid/openpnid` (button *Code* › *Download ZIP*),
unpack it, and move the unpacked folder to `~/apps/openpnid`.

Expected: the folder `~/apps/openpnid` exists and has a file `pyproject.toml` in it.

### Step 3 — a virtual environment

A virtual environment keeps OpenPnID apart from the Python of the system.

```sh
cd ~/apps/openpnid
python3 -m venv ~/.venvs/openpnid
```

Expected: no output at all.

### Step 4 — install

```sh
~/.venvs/openpnid/bin/pip install -e .
```

Expected: a few lines ending with `Successfully installed openpnid-` and the version number. The `-e` means that the
command runs the program from its folder, so a later `git pull` updates it.

### Step 5 — the command `openpnid`

```sh
mkdir -p ~/.local/bin
ln -s ~/.venvs/openpnid/bin/openpnid ~/.local/bin/openpnid
openpnid --version
```

Expected: `openpnid` followed by the version number.

### Step 6 — the dashboard

```sh
openpnid web
```

Expected: `openpnid web: http://127.0.0.1:8015/   (Ctrl+C to stop; other projects: /projects)`.

Tell the person to open `http://127.0.0.1:8015/` in the browser: the page **Projects** appears, with no project yet.
The dashboard runs as long as the terminal is open; **Ctrl+C** stops it and loses nothing.

### Step 7 — the first project

In the dashboard: **New project**, a folder (for example `~/projects/dry`), code `15P-DRY`, name `Drying demo`,
**Create**. The dashboard of the project opens.

From here the person goes on with the help: the **?** at the top of every page, chapter *Worked example*, which builds
a small plant from nothing to a P&ID and its lists in about an hour.

### Step 8 — the optional programs

Ask whether the person wants them now; all three are optional.

| Program | What it gives | Where to get it |
|---|---|---|
| **draw.io desktop** | the pictures (SVG, PDF) of the drawings in the dashboard; arranging a drawing by hand | the releases page `github.com/jgraph/drawio-desktop`: `.deb`, `.rpm`, snap or AppImage on Linux, `.dmg` on macOS |
| **LibreOffice** | opening the lists (`.ods`) and datasheets (`.odt`); the PDF of the datasheets | the usual way for the system |
| **git** | the history of the project (snapshots) | the usual way for the system |

A project whose goal is *Lists only* or *Lists and RFQ* never needs draw.io. If draw.io is in an unusual place
(an AppImage), its path goes in the dashboard: tab **Settings** › *This computer* › *draw.io desktop*.

### Step 9 — check the result

Go through this list with the person and say clearly whether the installation is complete:

1. `openpnid --version` prints the version.
2. `openpnid web` prints the address, and the browser shows the page **Projects**.
3. A project can be created and its dashboard opens.
4. Optional: after the first **Generate** of a drawing, the page **Drawings** shows the picture (needs draw.io).
   Without draw.io the output ends with `Export skipped: draw.io desktop executable not found` — that is expected.

### Step 10 — only if you will also work on the projects from this terminal

If the person wants you (the assistant) to build or change projects by running `openpnid` commands in a terminal,
say who you are once in that terminal, before the first command (replace `<your name>`):

```sh
export OPENPNID_ACTOR="ai:<your name>"
```

On Windows, in PowerShell:

```powershell
$env:OPENPNID_ACTOR = "ai:<your name>"
```

Then every value you write is `proposed`, every removal waits for the person's approval (page **Requests**) and the
audit trail names you. A new terminal needs it again. Without it, an operation that removes something is refused
(`actor_missing`). The rules for working on a project are in the guide `openpnid ai-guide`.

### Windows (instead of steps 1–5)

A user who prefers not to type: the folder of the program has **`install-windows.bat`** — double-click it; it does steps 1–4 below,
puts an *OpenPnID* shortcut on the Desktop and offers draw.io desktop and LibreOffice through `winget`. Help them read its
messages; if a step fails there, go on with the same step below by hand.

1. Python: in PowerShell `py --version` must say 3.11 or newer. If it is missing: the installer from `python.org`
   (*Downloads › Windows*), with the box **Add python.exe to PATH** ticked; then a new PowerShell window.
2. The program, the virtual environment, the install — one command at a time, waiting for the output of each:
   ```powershell
   git clone https://github.com/openpnid/openpnid $HOME\apps\openpnid
   cd $HOME\apps\openpnid
   py -m venv $HOME\.venvs\openpnid
   & $HOME\.venvs\openpnid\Scripts\python.exe -m pip install -e .
   & $HOME\.venvs\openpnid\Scripts\openpnid.exe --version
   ```
   Without git: download the archive from `https://github.com/openpnid/openpnid` and unpack it as `apps\openpnid` in the
   user folder, then go on from `cd`. The install ends with `Successfully installed openpnid-` and the version.
3. The command `openpnid` everywhere — then a **new** PowerShell window:
   ```powershell
   [Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path", "User") + ";$HOME\.venvs\openpnid\Scripts", "User")
   openpnid --version
   openpnid web
   ```
   If Windows asks whether Python may use the network: *private networks* is enough.
4. draw.io desktop: the Windows installer (`.exe`) from `github.com/jgraph/drawio-desktop`; LibreOffice from
   `libreoffice.org`. Both are found by themselves.

| You see (Windows) | What to do |
|---|---|
| `Python was not found; run without arguments to install from the Microsoft Store` | Python is not installed, or the box *Add python.exe to PATH* was not ticked: run the installer from python.org again (*Modify*), tick it, open a new window |
| `cannot be loaded because running scripts is disabled on this system` | you typed `Activate.ps1`: it is not needed — call the programs of the virtual environment by their path, as above |
| `'openpnid' is not recognized as the name of a cmdlet` | the `Path` line was not run, or the window is the old one: open a new PowerShell window, or use `& $HOME\.venvs\openpnid\Scripts\openpnid.exe` |

### If something goes wrong

| You see | What to do |
|---|---|
| `The virtual environment was not created successfully because ensurepip is not available` (Debian, Ubuntu) | the system Python lacks the module for virtual environments: the message names the package to install (`python3-venv`, or `python3.12-venv` with the version of your Python); install it with the command the message prints, then run `python3 -m venv ~/.venvs/openpnid` again |
| `error: externally-managed-environment` | `pip` was called outside the virtual environment: use `~/.venvs/openpnid/bin/pip`, not `pip` |
| `command not found` after `ln -s` | `~/.local/bin` is not in your `PATH` yet: open a new terminal, or use `~/.venvs/openpnid/bin/openpnid` |
| `File exists` from `ln -s` | the link is already there from an earlier installation: nothing to do |
| `Address already in use` from `openpnid web` | another dashboard is running: use its page, or start this one with `--port 8020` |

### Later: update and remove

- **Update:** in the folder of the program `git pull` (or replace the folder with the new archive), then stop the
  dashboard (Ctrl+C) and start it again with `openpnid web`. The projects need nothing: their database is brought up to
  date the first time they are opened.
- **Remove:** delete the folder of the program, the virtual environment `~/.venvs/openpnid` and the link
  `~/.local/bin/openpnid`. The project folders are never touched.
