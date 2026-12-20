---
title: Known limits
summary: What OpenPnID does not do yet, or does only in part — the dashboard on a network, what an assistant cannot do through the operations, drawings without draw.io — and what to do instead.
group: Help
---

OpenPnID is a preview: it is used on real projects, and some things are still missing or simple on purpose. This page says which, so that nobody is surprised — and what to do in the meantime.

::: quick
- The dashboard is made for **one person on this computer** (`127.0.0.1`). On a network use `--auth`, behind HTTPS, on a network you trust.
- An assistant cannot yet change **control** (states of the equipment, setpoints, alarms, thresholds, loops, interlocks), **line data** (DN, pipe class, conditions), **streams, utilities and the balance**, nor **move an item to another equipment**: it asks you to do it in the dashboard.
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

## What the assistant cannot do yet

An assistant works through the operations of the program (`openpnid ops` lists them, [Working with an AI](help:ai)). Some steps have no operation yet; the assistant then tells you what to do and where, and you do it in the dashboard:

| Step | In the dashboard |
|---|---|
| The states each equipment goes through | Control model › Equipment × states ([Control](help:control#equipment-states)) |
| Setpoints, alarms, thresholds | Control model › Setpoints, Alarms, Thresholds ([Control](help:control#setpoints)) |
| The process variable and the outputs of a loop | the form of the `LOOP` item ([Control](help:control#control-loops)) |
| Interlocks (cause, effect, logic) | Control model › Interlocks ([Interlocks](help:interlocks#writing-the-logic)) |
| DN, pipe class, design and operating conditions of a line | the form of the line ([Piping](help:piping#where-the-values-come-from)) |
| BFD and PFD streams, the values of the balance, utility consumption | BFD model › BFD streams, PFD model › Streams, page Balance ([Balance](help:balance#the-balance-page)) |
| Moving a tagged item to another equipment | PFD model ([Tags](help:tags-and-classes)) |

The plant states themselves (`OFF`, `RUN`…) are an operation (`states_add`). Each chapter of the help says *AI: not available as an operation* where it describes one of these steps.

The limits of an assistant (it proposes and never confirms, it never chooses a tag, it asks before removing anything) are **rules of the program**, not a sandbox: an assistant that can also run commands in a terminal of your computer can change the files directly, outside those rules. Give it the operations ([Working with an AI](help:ai#connecting-the-assistant)), not a terminal, when you want the rules to hold.

## Drawings, systems, the rest

- **draw.io desktop** draws the PDF and the SVG of every drawing. Without it the `.drawio` files are written and open in draw.io (desktop or web), but the dashboard has no pictures of the sheets and no PDF ([Installation](help:installation)).
- **Windows** is covered by the automatic tests and installed with `install-windows.bat`; the export of the drawings through draw.io desktop is tested automatically on Linux only ([Installation](help:installation)).
- **DEXPI**: DEXPI 1.3 (Proteus) is written and read; DEXPI 2.0.1 is read only, and from it the loops and interlocks come as notes (the wiring is done by hand), a safety valve in the pipe or a valve closed by a cap is not connected ([DEXPI](help:dexpi)).
- Without draw.io desktop the tab Drawings has no picture of a drawing: it offers the `.drawio` file to open in draw.io. The program reaches nothing on the internet.
- Some things of the P&ID are still simple: rotations are not kept (use Flip), a new object with no place found goes to the parking ([How OpenPnID behaves](help:how-it-behaves#when-something-goes-wrong)).
