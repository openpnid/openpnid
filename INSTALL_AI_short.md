# Install OpenPnID with your AI assistant — short guide

Paste this file into your AI assistant and write: *Guide me through installing OpenPnID.* (Complete guide:
`INSTALL_AI.md`. Source of the commands: help chapter *Installation*; if they disagree, the help is right.)

## For the assistant

- **One step per message**: the command, what the person should see; then ask for the output and wait.
- **Only the commands below**, exactly as written. Do not invent commands or download addresses; if something is not
  covered, say so and point to `https://github.com/openpnid/openpnid/issues`.
- Never ask for passwords. Paths: `~/apps/openpnid` (program), `~/.venvs/openpnid` (virtual environment).
- First ask: the operating system, and the output of `python3 --version`.
- **Windows**: the section *Windows* at the end instead of steps 1–5 (PowerShell). **Linux** and **macOS**: go on.

## Steps

1. Python 3.11 or newer — `python3 --version`. Older on macOS: install from `python.org` or `brew install python`.
2. Get the program:
   ```sh
   git clone https://github.com/openpnid/openpnid ~/apps/openpnid
   ```
   or download the archive from `https://github.com/openpnid/openpnid` and unpack it as `~/apps/openpnid`.
3. Virtual environment (no output expected):
   ```sh
   cd ~/apps/openpnid
   python3 -m venv ~/.venvs/openpnid
   ```
4. Install — ends with `Successfully installed openpnid-` and the version:
   ```sh
   ~/.venvs/openpnid/bin/pip install -e .
   ```
5. The command — prints `openpnid` and the version:
   ```sh
   mkdir -p ~/.local/bin
   ln -s ~/.venvs/openpnid/bin/openpnid ~/.local/bin/openpnid
   openpnid --version
   ```
6. Dashboard — prints `openpnid web: http://127.0.0.1:8015/ …`; open that address: the page **Projects**.
   ```sh
   openpnid web
   ```
7. **New project** (code `15P-DRY`, name `Drying demo`), then the help: **?** › *Worked example*.
8. Optional: **draw.io desktop** (pictures of the drawings, `github.com/jgraph/drawio-desktop`), **LibreOffice**,
   **git**.

9. Only if you (the assistant) will also work on projects from a terminal: once per terminal, before the first
   `openpnid` command (PowerShell: `$env:OPENPNID_ACTOR = "ai:<your name>"`), then read `openpnid ai-guide`:
   ```sh
   export OPENPNID_ACTOR="ai:<your name>"
   ```

## Windows (PowerShell, instead of steps 1–5)

Easiest: double-click **`install-windows.bat`** in the folder of the program (does all of this, plus a Desktop shortcut). By hand:

Python 3.11 or newer from `python.org` with **Add python.exe to PATH** ticked; check with `py --version`. Then, one at a time:
```powershell
git clone https://github.com/openpnid/openpnid $HOME\apps\openpnid
cd $HOME\apps\openpnid
py -m venv $HOME\.venvs\openpnid
& $HOME\.venvs\openpnid\Scripts\python.exe -m pip install -e .
[Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path", "User") + ";$HOME\.venvs\openpnid\Scripts", "User")
```
Then a **new** PowerShell window and steps 6–8. Tested by the automatic tests and on a real PC: report problems
at `https://github.com/openpnid/openpnid/issues`.

## If something goes wrong

| You see | What to do |
|---|---|
| `ensurepip is not available` | install the package the message names (`python3-venv`) with the command it prints, then step 3 again |
| `externally-managed-environment` | use `~/.venvs/openpnid/bin/pip`, not `pip` |
| `command not found` | open a new terminal, or use `~/.venvs/openpnid/bin/openpnid` |
| `Address already in use` | another dashboard is running: use it, or `openpnid web --port 8020` |

Done when: `openpnid --version` answers, the browser shows **Projects**, and a project opens.
