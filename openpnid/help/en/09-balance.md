---
title: Balance
summary: The recorded mass and energy balance: operating cases, properties, substances, stream values and compositions, utility consumptions, sources and checks.
group: Building the project
---

OpenPnID **records** the balance; it never computes it. You make the balance in your spreadsheet, by hand or in a simulator, and you type the results into the **Balance** page. They are stored in `balance_model.json`, loaded into the database and used by the stream list, the utility list and the checks. The balance lives on the **PFD streams** only: the BFD streams are structure and carry no values.

::: quick
**Do this**

1. Have the PFD loaded: the page takes its streams and equipment from the database, and the utilities from the PFD model (section *Utilities*).
2. **Balance** page › **Cases**: add the operating cases (`DES` "Design", `MIN` "Minimum"). Add the **Substances** (`WATER`, `SOLIDS`) if you want compositions.
3. Back on the Balance page choose a case and fill the three tables: *Stream values*, *Composition*, *Utility consumptions*. An empty cell is "not recorded". For each row choose the **source**: `calc`, `BOD` or `assumption` (utilities also `vendor`).
4. **Save**, then press **Load** on the Balance tile of the dashboard.
5. **Check**. Read the warnings about mass fractions, mass closure and assumptions.
6. Generate the lists: **Stream list + ODS** and **Utilities + ODS** (`openpnid streams --ods`, `utilities --detail --ods`).
:::

## What is recorded

| What | Where it is defined | Notes |
|---|---|---|
| Operating cases | `cases` of the balance model | the cases exist **only** here; code, name, description, sort |
| Properties | base catalog + `properties` of the balance model | one unit of measure per property |
| Substances | `substances` of the balance model | the components of the compositions |
| Stream values | `streams` of the balance model | per PFD stream, case and property |
| Compositions | `streams`, key `composition` | mass fractions per stream, case and substance |
| Utilities | PFD model, section *Utilities* | code, name, uom, basis; one fixed uom per utility |
| Utility consumptions | `consumptions` of the balance model | per equipment, case and utility |

The load order matters: the balance is loaded **after** the PFD, because it refers to the PFD streams by number and to the equipment by id. The plant states of the control model are another thing: a *state* is a mode of the automation, a *case* is a scenario of the balance.

## Properties

The base catalog gives the properties and their unit; the unit belongs to the property, never to a single value.

| Code | Name | Unit |
|---|---|---|
| `mass_flow` | Mass flow | kg/h |
| `vol_flow` | Volume flow | m3/h |
| `temperature` | Temperature | °C |
| `pressure` | Pressure | bar(a) |
| `phase` | Phase | (text) |
| `vapour_fraction` | Vapour fraction (mass) | - |
| `density` | Density | kg/m3 |
| `viscosity` | Viscosity | mPa·s |
| `moisture` | Moisture | % |
| `dry_matter` | Dry matter | % |
| `enthalpy_flow` | Enthalpy flow | kW |
| `duty` | Heat duty | kW |

To add a property, or to change the unit of one, open **Project properties** (link on the Balance page): code (lowercase letters, digits and `_`), name, uom. A property with the code of a base property overrides its unit. A project property that you delete goes back to the catalog definition (or disappears if it was new).

A value is a number or a text (`liquid`, `35-80`). Only numbers take part in the checks.

## Sources

Every value carries a **source**:

| Source | Meaning |
|---|---|
| `BOD` | taken from the basis of design |
| `calc` | calculated outside OpenPnID (the default) |
| `assumption` | a guess to be confirmed |
| `vendor` | consumptions only: from the supplier's data |

The lists mark assumptions with `*` (in orange in the workbooks). `check` counts the assumptions among the stream values and the utility consumptions: `warn: {n} balance value(s) are assumptions`. In the JSON a value is either the bare value (source `calc`) or `[value, source]`.

## The Balance page

The page edits one case at a time. The row of buttons **Case:** switches case. Three tables follow, each with the values of the chosen case:

- **Stream values — case DES.** One row per PFD stream (number, name, from → to), one column per property, with the unit under the name. The properties already used come first. The column **source** at the end of the row is the source of the cells you fill or change.
- **Composition — case DES.** One column per substance (`x WATER`, kg/kg), then **Σ**, the sum of the row, which turns red when it is not 1, and the source.
- **Utility consumptions — case DES.** One row per equipment (`#id`, name, unit), one column per utility with its unit. A negative value is a production (heat recovery).

Above the tables: **Cases (n)**, **Project properties (n)**, **Substances (n)** open the ordinary forms of those sections; **raw JSON** opens the file.

**Save** writes the case into `balance_model.json` (the previous version stays as `.bak`) and keeps the other cases as they are. Next to the button the page says *then Load balance on the dashboard*. An unchanged cell keeps the source it already has in the file: the row source applies to new or changed cells only. A cell can carry **its own source**: type a marker after the value — `120*` assumption, `120!` BOD, `120=` calc, `120~` vendor (consumptions) — and that cell keeps it whatever the row says; the page shows the marker (and the source as a tooltip) on the cells whose source differs from the row's. Streams that are in the file but not in the database (for instance after a stream was removed from the PFD) are listed and kept as they are.

If there are no cases, the page says `No operating cases yet: add them in Cases (they live only in the balance model since 0.9), then come back.`; if there are no streams, `No PFD streams in the database: load the PFD model first.`

::: note
**AI:** the operations `balance_set` (the values and the composition of a PFD stream in a case), `consumption_set`, `substances_add`. What an assistant writes without a document has the source `assumption`, and Check counts the assumptions ([Checks](#checks)).
:::

## Checks

Loading refuses what cannot be right (nothing is written then); `check` warns about what is doubtful.

| Message | Meaning | What to do |
|---|---|---|
| `ERROR: stream P3/DES: property 'foo' not in stream_property (base catalog or the model's 'properties')` | a property that nobody defined | add it in *Project properties* or fix the name |
| `ERROR: substance 'OIL' not found` | composition with an unknown substance | add it in *Substances* |
| `ERROR: PFD stream 'S1' not found` | the number is not a PFD stream (a BFD stream, a typo, or the PFD was not loaded) | load the PFD; use the PFD stream number |
| `ERROR: operating_case 'XXX' not found` | a case not in `cases` | add the case |
| `ERROR: equipment id 99 not found` / `ERROR: equipment id 99 is deleted` | a consumption on an unknown or deleted equipment | use the id of the PFD block; for a deleted one, tab *Status* › **Clean orphans…** takes it out |
| `ERROR: utility 'NOPE' not found` | a utility that the PFD model does not define | add it in the PFD model, *Utilities* |
| `ERROR: stream P3/DES mass_flow: source 'vendor' not in ('BOD', 'calc', 'assumption')` | `vendor` is for consumptions only | change the source |
| `{n} value(s) of the balance are in the database and not in the file (…) — Load with prune to remove them` | values removed from the file, loaded from the command line without `--prune`: the lists still count them | Load from the Dashboard (it prunes) or with `--prune`; the report lists what went (`Pruned: equipment 19 (Dryer) consumption: N/EL`) |
| `ERROR: property 'Bad Code': lowercase letters, digits and _ only` | a bad property code | rename it |
| `warn: stream P3 case DES: mass fractions sum to 1.080, not 1` | the row of a composition does not add up | correct the fractions |
| `warn: Evaporator (#2) case DES: mass in 1000 vs out 930 kg/h (+7.0 %) — check the recorded flows` | the recorded flows of an equipment do not close | check the flows in your calculation |
| `warn: 1 balance value(s) are assumptions` | there are `assumption` sources | confirm them and change the source |
| `warn: {n} orphan reference(s) in the model files, of what is gone: balance: consumptions of #{id} …` | consumptions or stream values of an equipment or stream that is no longer in the PFD model (deleted with an older program, or a file changed by hand) | tab *Status* › **Clean orphans…** ([Deleting](help:pfd-model#deleting-renaming-and-retiring)) |

::: detail
**How the mass closure is judged**

The check looks at each equipment (PFD block) and each case, from the recorded `mass_flow` of the PFD streams that enter and leave it (streams to and from a battery limit count). It is made only when **every** stream of the equipment has a numeric `mass_flow` in that case, the equipment has at least one stream in and one out, and the mass in is positive. It warns when the difference is more than **2 %** of the mass in. A value that is a range or a text (`480-500`) is not numeric: the equipment is then not checked. The numbers are visible in the view `v_mass_closure` and in the sheet *Closure* of the stream list.

Mass fractions are checked per stream and case with a tolerance of 0.005 on the sum.
:::

::: detail
**The file**

```
{"level": "BAL",
 "cases":      [{"code": "DES", "name": "Design"}],
 "properties": [{"code": "acid_value", "name": "Acid value", "uom": "mg KOH/g"}],
 "substances": [{"code": "WATER"}, {"code": "SOLIDS"}],
 "streams":    {"P1": {"DES": {"mass_flow": 1000, "temperature": [40, "BOD"],
                               "composition": {"WATER": 0.5, "SOLIDS": 0.5}}}},
 "consumptions": {"2": {"DES": {"STEAM": [600, "vendor"]}}}}
```

`streams` is `{stream number: {case: {property: value or [value, source], composition: {substance: fraction or [fraction, source]}}}}`; `consumptions` is `{equipment id: {case: {utility: value or [value, source]}}}`. The dashboard loads with prune: the file is the whole balance, and cases, substances, project properties, values, compositions and consumptions that are no longer in it are removed from the database. The load is all or nothing.
:::

## What comes out

- `openpnid streams [--case DES]` prints the recorded values and compositions per case (`*` = assumption); with `--ods` it writes `04_lists/stream_list/<code>-STR-001.ods`: one sheet per case and a sheet *Closure*.
- `openpnid utilities --detail` prints, per utility, the total of each case and the **sizing load**, the maximum over the cases, with the consumers; `--ods` writes `04_lists/utility_list/<code>-UTL-001.ods` (one sheet per case and *Sizing*).
- The views `v_stream_value`, `v_stream_composition`, `v_composition_sum`, `v_mass_closure`, `v_utility_consumption` ([Views](help:ref-views)).
- On the form of a tagged item in the PFD model, the fold-out *Process reference: n PFD streams of this equipment (recorded balance — not copied into the attributes)* shows the recorded values next to the item, so that you size from the balance and do not copy numbers into the attributes.

::: example
**Balance of the Feed tank and the Evaporator, design case**

1. In the PFD model: equipment #1 "Feed tank" (unit 010), #2 "Evaporator" (unit 020), the *PFD streams* `P1` (battery limit `BL-IN` → #1), `P2` (#1 → #2), `P3` product (#2 → `BL-OUT`) and `P4` vapour (#2 → `BL-OUT`), and a utility `STEAM`, `kg/h`. Press **Load** on the PFD tile.
2. **Balance** › **Cases** › **+ New**: `DES` "Design". **Substances**: `WATER`, `SOLIDS`.
3. On the Balance page, case `DES`, table *Stream values*: `P1` mass_flow `1000`, temperature `40`; `P2` `1000`, `60`, phase `liquid`; `P3` `480`; `P4` `450`, source `assumption`. **Composition**: `P1` and `P2` `0.5` / `0.5`; `P3` `0.02` water (source `assumption`) and `0.98`. **Utility consumptions**: row `#2 Evaporator`, `STEAM` `600`, source `vendor`. **Save**.
4. **Load** on the Balance tile, then **Check**:

   ```
   ! warn: Evaporator (#2) case DES: mass in 1000 vs out 930 kg/h (+7.0 %) — check the recorded flows
   ! warn: 1 balance value(s) are assumptions
   ```

   The evaporator receives 1000 kg/h and the recorded outlets add up to 930: feed minus product is 1000 − 480 = 520, not 450. Go back to your calculation, correct `P4` to `520`, save and load again: the closure warning is gone. The assumption stays until you change its source.
5. **Stream list + ODS** and **Utilities + ODS**. In the stream list the assumed cells are marked; the utility list shows `STEAM` 600 kg/h as the sizing load of case `DES`.
:::
