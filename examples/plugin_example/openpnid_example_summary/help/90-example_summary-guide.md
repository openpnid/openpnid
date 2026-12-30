---
title: Example plugin — items per class
summary: The chapter the example plugin of OpenPnID brings to the help: what it adds and where to find it.
group: Help
---

# Example plugin — items per class

The plugin `example_summary` counts the tagged items of the project per class. It is the example of `docs/PLUGINS.md`: it reads the project and writes nothing in it.

| Where | What |
|---|---|
| the menu of every page, *example_summary* | the table of the classes and the number of their items |
| the same page, **Export** | `plugins/example_summary/class_count.csv` in the project |
| `openpnid do example_summary.class_count` | the same table, as JSON (`unit=30010` for one unit) |
| the Check | a warning for every equipment without a description |
| the page Design rules | the draft rule *Is a spare pump needed?* on the pumps |
| the page *Import from a file* | the importer *A DEXPI file, as it is* — the door a reader of PDF P&IDs uses |
