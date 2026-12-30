---
title: Design rules
summary: The rules of good design the review of the P&ID applies — what the program checks by itself and what it only asks you to check, the three levels (standard, your library, the project), "not verifiable" when a datum is missing.
group: Producing
---

The **Check** says whether the model holds together. The **review** says whether the plant is designed as a careful engineer expects: a check valve after a centrifugal pump, a relief valve before the first valve that can close on a positive displacement pump, a vessel that can be vented and drained. The rules it applies are the **design rules**: data in a file, indexed by class, not code.

::: quick
**Do this**
- Tab **Status › Review of the P&ID**, or `openpnid review` (`--unit 30010` for one unit, `--rules` for the rules in use).
- Read each observation with its reason. It changes nothing: you decide — correct the plant, **Accept…** it with a reason, or **Confirm…** a *checked?*.
- A rule that does not fit your company: switch it off or change it in your library or in the project (below).
:::

## What the program checks and what it does not

- **The program checks what it can read from the model** — the lines and what is on them, the nozzles, the mounted instruments, the alarms, the attributes — always with the same result, with or without an AI.
- **Thresholds that depend on the model of a machine are not in the standard.** The viscosity a falling film evaporator accepts, the minimum flow of a pump: the program does not guess a number, it asks *"checked?"* (a rule of type `confirm`) and the observation stays open until a person confirms it. When you give the limit (an attribute of the object, or a number in your library) the rule compares by itself.
- **A datum that is missing never passes.** The observation says *not verifiable* and what is missing (*a line from the outlet*, *10010PSV01.set_pressure*).
- **An AI reviews too**, but its observations are its own, never presented as a check of the program; the rules of type `text_only` are written for it.

## Accept, confirm, open again

Each observation has a **state**: *open*, *to confirm* (a *checked?* question), *not verifiable*, *decided*, *reopened*. The links above the table show the open ones (the default), the decided ones, the not verifiable ones, or all.

- **Accept…** with a reason (*relief integral, see datasheet*): the observation turns grey, it does not disappear, and no longer counts as open in the progress of the project.
- **Confirm…** answers a *checked?* (with a note if you want). A confirmation covers the values it was given on — the attributes the rule names (`covers`), the class and the variant of the object: when one of them changes the observation is **reopened** and says what changed (*then changed: viscosity_out*).
- **Remove the decision** puts it in the trash of the decisions; `openpnid do review_decisions` lists them with their number, `openpnid do review_decide what=restore index=<n>` brings one back.
- The decisions are kept in the project, in `00_management/review_decisions.json`: the rule, the object, who, when, the text.
- **An AI never accepts or confirms.** It can propose it: the proposal waits in the assistant strip (Accept / Reject), with what it proposes and why.

The operations are `review_decide` (`key` from `review`, `what` = `accept` with `text`, `confirm`, `remove`, `restore` with `index`) and `review_decisions`.

## The first rules

Besides the rules that were always there (check valve, isolation valves, vents and drains, alarms, fail positions, objects as their line), the standard has a first group marked **draft** — written by us, to be reviewed by an engineer before they lose the mark:

| Object | Rule | Kind |
|---|---|---|
| positive displacement pump (`pump_type` lobe, gear, progressive cavity, peristaltic, piston) | a relief device before the first valve that can close, unless `relief_valve` is *integrated* | `relief_before_closing` |
| the same | the set pressure of that PSV equal to the pump's **relief set pressure** (`relief_set_pressure`) | `relief_setting` |
| the same | no flow control valve on the discharge: the flow is set by the speed | `forbids` |
| centrifugal pump | a low level (or a flow or pressure switch) on what feeds it | `needs_instrument` |
| the same | minimum flow checked | `confirm` |
| liquid ring pump | a line to the ring liquid nozzle | `role_on_line` |
| falling film evaporator | viscosity at operating temperature against the supplier's limit (compared when the object has `viscosity_max`); minimum wetting rate | `attr_limit`, `confirm` |
| heated with steam (evaporator, jacket, exchanger) | a steam trap on the condensate | `along_line` |
| separator | designed for full vacuum or protected by a vacuum breaker | `confirm` |
| heat exchanger | thermal relief on the side that can be closed in full of liquid | `confirm` |
| agitator | stop on low level | `confirm` |

A pump whose `pump_type` is not filled in is left out of the pump rules that depend on it.

**Rules adapted from AI-PID-Generator.** Several design rules are adapted from *AI-PID-Generator* by Scott Duncan, MIT licence (see `THIRD_PARTY.md`). Each of them carries its `source` (the name, the author, the licence, the id of the original rule and the version), and all are **draft** until an engineer reviews them. Their texts are rewritten for skids and for the classes of OpenPnID; none carries a number (a limit comes only from you). What the model can check is checked (a strainer on the suction of a pump, the thermowell of a temperature element, the data of both sides of an exchanger, where a relief valve discharges); what needs an answer is a `confirm` on the objects it concerns — those about a flammable fluid only where the object says `flammable` yes, the dust explosion only in ATEX zones 21 and 22; what the model cannot know (heights, columns, burners, the choice of a valve body) is `text_only`, for an AI's review. Where one of our rules said the same, the two were joined: ours kept its id and got the reasons, the standards and the source of the other.

**Ids and withdrawn rules.** The id of a rule never changes meaning. A rule that is no longer wanted is not deleted: it keeps its id and is marked `withdrawn` (it never runs again), so an old decision on one of its observations still says what it was about.

## The page Design rules

**Settings › Program › roles library › Design rules…** (address `/design-rules`) lists every rule — id, classes, type, severity, the observation, where it comes from (standard, library, project, and which fields a level changed), *draft*, *off* — and lets you, without writing JSON:

- switch a rule **off in the project** or **in the library** (and back on);
- **back to the level below**: take back what the project or the library wrote for a rule;
- **Add a rule** to the project or the library: id, class, type, severity, title, why, and the other fields of its type as JSON (`{"expect": ["PDT", "PDS"]}`); **Preview** first.

Under each observation the page shows its reason, its exceptions (*not when:*) and, in small, the standards and where the rule comes from — and so do the tab Status › Review and *Design rules that apply here*. Choose a class at the top to see only its rules. The form of an object (tab PFD, an item) has **Design rules that apply here**: the rules of its class with the state of each one for that object — met, open, to confirm, not verifiable, decided. A rule met has no finding to fill its text, so the box writes it with the rule's own words (`no vent / drain nozzle`, `no fail_position`), and `…` where only a finding could say it (a value, a tag).

The operation is `design_rule_set` (`level`, `id`, `class`, `fields`, `enabled`, `reset`; preview first). What an AI writes in the **library** — shared by your projects — waits for a person (page Requests); in the project it is an ordinary change.

## Reviewing the standard rules

The rules marked *draft* are reviewed on a spreadsheet, like the catalog of the components:

```
python3 gen/design_rules_sheet.py export 20261214_0900_design_rules_review.ods
python3 gen/design_rules_sheet.py import 20261214_0900_design_rules_review.ods            what would change
python3 gen/design_rules_sheet.py import 20261214_0900_design_rules_review.ods --write    writes design_rules.json
```

One row per rule, with the columns of the reason, the exceptions, the standards (`see`, separated by `;`), the confidence and the source; the column `keep` says **S** (approved as it is), **M** (approved with the changes written in the row), **N** (take it out) or nothing (not reviewed yet). An approved rule loses its mark *draft*. Rows added at the bottom are new rules. It is a tool of the source tree (`gen/`), for whoever maintains the standard.

## Where the rules live — three levels

| Level | File | What it is for |
|---|---|---|
| standard | `design_rules.json` of the program | the rules we ship |
| library | `catalog/design_rules.json` in the folder of the **roles library** (Settings › Program) | your own standard, or your company's, for every project |
| project | `00_management/design_rules.json` | the exceptions of this project |

A level writes **only its differences**: a new rule, the fields it changes in a rule that exists, the rules it switches off (`disable`) or back on (`enable`). The higher level wins, field by field; `openpnid review --rules` (operation `review_rules`) shows where each rule and each changed field comes from.

```json
{
  "classes": {
    "PU": {
      "pump-check-valve": {"severity": "info"},
      "pump-pressure-gauge": {"type": "needs_mounted", "severity": "warning", "expect": ["PI", "PT"],
                              "title": "no pressure gauge on the pump", "why": "nobody sees it running against a closed valve"}
    }
  },
  "disable": ["exchanger-vent-drain"]
}
```

The key under `classes` is a class code, or several separated by spaces (`"XV TV PV LV FV"`). The id of a rule is the code of its observations and never changes. The old project file `00_management/review_rules.json` (`{"disable": [...], "rules": [...]}`, a rule replacing the standard one whole) is still read.

::: detail
| Field | Meaning |
|---|---|
| `type` | the kind of check (table below) |
| `severity` | `info`, `warning`, `error` |
| `title`, `why` | the observation and its reason, in your words (`{role}`, `{attr}`, `{closing}`, `{device}`, `{value}`, `{mine}`, `{where}`, `{found}`, `{max}` are filled in) |
| `variant` | words of the variant (symbol, type, valve_type…): the rule applies only to it |
| `where` | `{attribute: [words]}`: the rule applies to the objects whose attribute holds one of the words; an object without the attribute is checked too, with a note — unless `where_filled: true` |
| `unless` | `{attribute: [words]}`: the object says itself that the rule is met (`{"relief_valve": ["integrated"]}`) |
| `unless_line` | for `needs_attr`: roles of nozzles — when one of them has a line, the line says it and the attribute is not asked (`relief-discharge-safe` asks `discharge_to` of a PSV only while its outlet has no line) |
| `fix` | how to act on it through the operations (shown to an AI) |
| `asks`, `covers` | for `confirm`: the question, and the attributes the confirmation covers |
| `draft` | written by us, not yet reviewed by an engineer |
| `exceptions` | when the rule does not apply — a person who meets one **accepts** the observation with that reason |
| `see` | the standards it points to, by number only (`["API 610", "IEC 61511"]`), never their text |
| `confidence` | `medium` where the practice changes from company to company (`low`: to be confirmed against your own standard) |
| `source` | where the rule comes from: `{"name", "author", "license", "rule", "commit"}` |
| `withdrawn` | `true`: the id stays, the rule no longer runs |

| Type | It asks that |
|---|---|
| `along_line` | following the lines `downstream` or `upstream` through the classes of `through`, an item of `expect` is met before another equipment item |
| `component_role` (or `needs_role`) | the object has a component with each role of `roles` |
| `role_on_line` | the nozzle of each role of `roles` has its line |
| `needs_alarm` | the object has an alarm of one of `types` |
| `needs_attr` | the object has a value for each attribute of `attrs` |
| `needs_mounted` | the object carries, on one of its nozzles, an item of `expect` |
| `line_spec` | an in-line object is as its line and pipe class (DN, rating, connection, material) |
| `relief_before_closing` | downstream, a relief device (`relief`: PSV, PSE) on the stretch before the first valve that can close (`closing`: HV, XV, TV, PV, LV, FV) |
| `relief_setting` | the set pressure of that relief device (`set_pressure`, `burst_pressure`) equals the attribute `attr` of the object |
| `needs_instrument` | on the equipment the lines reach (`side`: upstream or downstream), or on the object, an item of `expect` (with an alarm of `alarm_types` for a transmitter) |
| `forbids` | no item of `classes` on the stretch before the next equipment |
| `attr_limit` | the attribute `attr` within `max` / `min`, or within the attribute `limit_attr` of the same object; with no limit given it asks to confirm |
| `confirm` | *checked?* — open until a person confirms |
| `text_only` | nothing for the program: a rule of judgement for an AI's review |
:::
