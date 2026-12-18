---
title: Safety parameters
summary: Values a safety study asks for — a set pressure, a burst pressure — marked on the value with their reference, kept in evidence and in their own list, changed only with a reason, never by an AI.
group: Producing
---

A safety study (HAZOP, What-If, LOPA) says that *the feed pump wants its relief set at 8 bar(g)*. That value has to be found again, by anyone, and must not change quietly. OpenPnID keeps the requirement **on the value itself**, next to its source and status — not in a separate file that would drift away from it.

::: quick
**Do this**
- Open the form of the object, box **Safety requirements**: choose the attribute, write the **reference** (*HAZOP 2027-03, node 4, rec. 12*), **Mark as a safety requirement**.
- The value is now in evidence (&#128737;, red row) on the form, in the datasheet, in the equipment list and in the list of the **safety parameters** (tile Lists › **Safety**, or page `/safety`).
- To change it, write the new value **and the reason** (box at the top of the attributes). The review then asks someone to confirm the change against the requirement.
:::

## What is a safety parameter

- **By the catalog**: some keys are safety parameters for every object of their class — the **set pressure** of a PSV, the **burst pressure** of a rupture disc, the **relief set pressure** of a positive displacement pump. They are shown with a grey &#128737; and listed even before anyone marks them.
- **By a mark**: a person marks a single value as a **safety requirement**, with its **reference** (free text: the study, the node, the recommendation), who and when. Any attribute with a value can be marked.

A mark lives in the model file with the value — `{"design": 8, "uom": "bar(g)", "safety": {"ref": "HAZOP 2027-03, node 4, rec. 12", "by": "…", "on": "…"}}` — and in the database (operation `describe`, view `v_safety`). It travels with the object: copies, blueprints and the history of the file carry it.

## Changing a safety value

- **From the form**: change the value and write the reason in the box *Safety parameters here* at the top of the attributes; without it the Save refuses (*a safety parameter — write the reason for the change*).
- **From the operations**: `attrs_set` with `safety_reason`.
- The change is written in the **log of the mark** (from, to, who, when, why) and in the audit of the project (`00_management/audit.jsonl`).
- The **review** shows *Safety value … changed after <reference> (8 → 10: …) — checked against the requirement?* until a person **Confirms** it (tab Status). A later change opens it again.
- **Removing a mark** needs a reason too (box *Safety requirements*, **Remove the mark**; operation `safety_mark remove=true reason=…`).

## What an AI can do

An AI reads the safety parameters (`describe`, the list) and can explain them. It **never changes a safety value nor puts or removes a mark**: its call becomes a request a person approves (page Requests), and the person's approval stands for the reason.

## The list of the safety parameters

Tile **Lists › Safety** (or `openpnid safety --ods`) writes `04_lists/safety/<code>-SP-001.ods`: tag, unit, item, parameter, value and unit, status, reference, who and when, whether it is listed by the catalog or by a mark, the changes since the mark. The page **Safety parameters** (`/safety`) shows the same in the dashboard. The mark does not enter the fingerprints of the completed documents: marking a value does not turn them red.

::: note
Trip and interlock values are alarms and thresholds of the control model, not attributes: they are not marked here yet. When the register of the safety studies comes (scenarios, import from Open-PHA), it will write these marks with their references; until then they are written by hand.
:::
