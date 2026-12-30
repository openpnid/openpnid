# Proposal: a suffix for the parts of one line (0003A, 0003B)

Status: **a study, nothing implemented**. The decision is the owner's.

## The question

One line has one DN. Where the size changes the line ends on a reducer (`RED`) and another line starts, with its own number. A real
skid drawn this way went from 69 to 93 lines: 22 reducers, almost all round a flowmeter or a control valve. In the line list the
pipe from the pump to the vessel is then four or five rows with unrelated numbers. Many offices write the parts of such a line with one
number and a letter: `0003A`, `0003B`, `0003C`.

`reducer_add` already makes the split in one step; this proposal is only about the **name** of the parts.

## How it could work

- The key stays the integer `number`, unique, given once and never reused. Nothing in the files, in the drawing or in the database
  is renamed.
- A line may carry two new fields: `part_of` (the number of the line it was cut from) and `part` (`A`, `B`, `C`… along the flow). A line
  without them is written as today.
- Where a line is *shown* (label of the P&ID, line list, datasheets, DEXPI, CFIHOS) the name uses `{part_of}{part}` when they are
  there; where it is *addressed* (L0004, `l:0004:0`, taps `L0004:T1`) the number stays.
- Parts are made by `reducer_add` when the project turns the option on (Settings › line numbers), never by themselves on a line that exists.

## For

- The list reads as people speak of the plant: one line, its parts together, sorted together.
- A reducer round a meter no longer eats three numbers; numbers follow the flow better.
- It is what many clients ask for in their line numbering procedure.
- With the key unchanged, old projects, drawings and routes are untouched, and the option can be turned off again.

## Against

- **Two names for one thing.** A person reads `0003B` on the drawing and must write `L0004` to an operation, or the program must accept both
  everywhere: `number4` or a formatted number is used in 123 places of 27 files today.
- **The parts change.** A tee put later in `0003B` gives `0003B` and… `0003D` after `C`, or everything is lettered again. The first
  breaks the order along the flow; the second renames what is already in a purchase order or an isometric. The integer has neither
  problem.
- **What is a part?** Only across a reducer, or also across a change of pipe class or insulation? Procedures differ: it would have to be a
  setting, and the cut at a tee (another flow) must stay a new number.
- **Exports.** DEXPI and CFIHOS carry a line number and segments: the parts should then become segments of one piping network system, which is
  a change of the export and of the import, not of a label.
- `part_of` points to a line that can be deleted, disconnected or reconnected elsewhere: the Check needs rules for orphans.

## What it would cost

The fields and their checks, the name in the lists and on the drawing, both spellings accepted by the operations, the exports, the help:
about the size of the client tags (a second name beside the key), which is also the closest thing already in the program.

## Alternatives that need less

1. **Nothing**: `reducer_add` makes the split quick, and the network of the line (its smallest number) already groups the parts.
2. **A column in the line list**, *continues from*, with the number of the line on the other side of the reducer, and the rows sorted by
   network and flow. No new name, no new field; most of the readability.
3. **The client's number**: a project whose client wants `0003B` writes it as the client's own line number, beside ours.

**Suggestion:** alternative 2 first; the suffix only if a client's procedure asks for it, as a shown name and never as the key.
