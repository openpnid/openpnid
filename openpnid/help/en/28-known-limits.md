---
title: Known limits
summary: What OpenPnID does not do yet, or does only in part — the dashboard on a network, what stays with a person when an assistant works, drawings without draw.io — and what to do instead.
group: Help
---

OpenPnID is a preview: it is used on real projects, and some things are still missing or simple on purpose. This page says which, so that nobody is surprised — and what to do in the meantime.

::: quick
- The dashboard is made for **one person on this computer** (`127.0.0.1`). On a network use `--auth`, behind HTTPS, on a network you trust.
- An assistant works on every step of the model through the operations, but what it writes stays **proposed**: confirming, approving a removal, the decisions of the review and the safety parameters stay with a person.
- Without **draw.io desktop** the drawings are written as `.drawio`, but no PDF or SVG is exported.
:::

## The dashboard on a network

The dashboard listens on `127.0.0.1` and has no login by default: it is meant for the person sitting at this computer. It answers only requests sent to its own address, and refuses a form or a script of another site open in the same browser ([Team and projects](help:team-projects#a-dashboard-for-the-team-login-and-roles)).

With `openpnid web --host 0.0.0.0 --auth` it serves a small team, with these limits:

- use it on a **network you trust**, and behind a **reverse proxy with HTTPS**: the password crosses the network as typed in the form;
- **every user who can log in sees every project** opened on that dashboard, and their folders: the permissions are about writing, not reading;
- a project **without a team** (no RASCI yet) can be changed by every logged user;
- the permissions are **per project**, not per document: an R or an A anywhere in the RASCI writes everything;
- there is **no limit to the attempts** at a password: choose long passwords;
- the sessions live in memory: a restart of the dashboard logs everybody out.

For confidential projects of different clients, run **separate dashboards** (separate users of the computer, or separate machines), one per client.

## What stays with a person

An assistant works through the operations of the program (`openpnid ops` lists them, [Working with an AI](help:ai)). Every step of the model has one now: the project and the plant, items and nozzles, connections, the control model (`equipment_states_set`, `setpoint_set`, `alarm_set`, `threshold_set`, `interlock_set`, `loop_set`: what it writes stays proposed until you confirm it, [Control](help:control#rows-written-by-an-ai)), the data of the lines and of the nozzles (`line_set`, `line_values_set`, `nozzle_attrs_set`, [Piping](help:piping)), moving objects between equipment (`item_move`, `equipment_split`, `drives_set`), streams, utilities and the balance (`stream_set`, `utility_add`, `substances_add`, `balance_set`, `consumption_set`, [Balance](help:balance)). What is still done only by a person, by choice: confirming values and rows, approving what removes something, the decisions of the review and the safety parameters.

The limits of an assistant (it proposes and never confirms, it never chooses a tag, it asks before removing anything) are **rules of the program**, not a sandbox: an assistant that can also run commands in a terminal of your computer can change the files directly, outside those rules. Give it the operations ([Working with an AI](help:ai#connecting-the-assistant)), not a terminal, when you want the rules to hold.

## Drawings, systems, the rest

- **draw.io desktop** draws the PDF and the SVG of every drawing. Without it the `.drawio` files are written and open in draw.io (desktop or web), but the dashboard has no pictures of the sheets and no PDF ([Installation](help:installation)).
- **Windows** is covered by the automatic tests and installed with `install-windows.bat`; the export of the drawings through draw.io desktop is tested automatically on Linux only ([Installation](help:installation)).
- **DEXPI**: DEXPI 1.3 (Proteus) and DEXPI 2.0.1 are written and read; a DEXPI 2.0.1 file is written without positions, signal lines, interlocks and taps, and from one read the loops and interlocks come as notes (the wiring is done by hand), a safety valve in the pipe or a valve closed by a cap is not connected ([DEXPI](help:dexpi)).
- **CFIHOS 2.0**: the tables are written by name only (no code of the CFIHOS library), with a short map of classes and properties — many classes have no tag class name yet; read back by the same map (lines updated, not made); not yet checked against files of other systems ([DEXPI](help:dexpi#cfihos-2-0-tables)).
- Without draw.io desktop the tab Drawings has no picture of a drawing: it offers the `.drawio` file to open in draw.io. The program reaches nothing on the internet, unless you say yes to the update check (it reads the list of releases on GitHub and sends nothing of your projects: [Update](help:installation#update)).
- **Update** works on a folder of the program run with `pip install -e .` (a clone, or an unpacked archive); it needs a release that publishes its archive with a SHA-256 checksum. A program installed with `pip install .` is updated by hand. A version kept to go back is one step back only.
- Some things of the P&ID are still simple: a new object with no place found goes to the parking ([How OpenPnID behaves](help:how-it-behaves#when-something-goes-wrong)).
