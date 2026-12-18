# Help of OpenPnID — how it is written and translated

The help is Markdown, one file per chapter, in `help/<lang>/NN-slug.md` (`NN` = order, `slug` = the address:
`/help/<slug>`). The English folder is the source and defines the list of chapters; the dashboard shows the chapters in the
UI language (`OPENPNID_LANG`) and falls back to English for any chapter that is missing.

## Chapter format

```
---
title: Chapter title
summary: One line for the contents page
group: Start here | Building the project | Producing | Management | Help | Reference
---

Intro paragraph (no `# title`: the page shows the title).

::: quick
**Do this**, in a short list or two paragraphs: enough to start without reading anything else.
:::

## Section
Text. Tables, lists, `code`, fenced blocks.

::: detail
Rules, options, exceptions.
:::

::: example
A step-by-step case on the project of the worked example (15P-DRY) or a generic plant.
:::
```

Containers: `quick` (In 60 seconds), `detail`, `example`, `note`, `warning`. The **Quick** switch of the help page hides
`detail` and `example`. Links: `[text](help:slug#section)` to another chapter, `[text](page:/tree)` to a dashboard page,
`https://…` external. Section anchors are the heading text in lower case with `-` (`## Alarm types` → `#alarm-types`).

## Rules of writing

- **The help describes the program as it is.** No version numbers in the text or in the headings ("since 0.13.5", "(0.11.9)"):
  a reader of today does not need them, and a heading with a version changes its anchor at every edit. The history of the
  versions is `CHANGELOG.md`; what the program does with the files of older versions is the chapter `older-projects`.
- **One way to write a command**: `openpnid <command>` (the chapter `installation` says how the command is obtained).
- **Quote what the program prints.** A message is copied from the program, not remembered; `{…}` stands for a value.
- **The worked example is tested.** `tests/test_worked_example.py` builds the tutorial through the dashboard on an empty
  project and asserts the outputs the chapter quotes: change the chapter and the test together.
- **Every visible behaviour has its place in the help**, and a message a user can meet has a row in `troubleshooting`.
- `python3 gen/help_status.py --check` must pass: links to chapters and sections, links inside a chapter, `help_map.json`.

## Reference chapters are generated

Chapters `ref-*` (commands, classes, behaviours, views) are written by `gen/make_help_reference.py` from the code and the
catalogs: do not edit them by hand, run the generator.

## Translating

Copy the English file to `help/<lang>/` with the same name, translate text and headings (not codes, commands, tags, file
names), keep the containers, and put in the front matter `source:` = the hash printed by `python3 gen/help_status.py`
for that chapter. When the English changes, `gen/help_status.py` lists the translations to update and the dashboard flags them.
Anchors stay valid if the English headings keep their text: when you rename an English heading, search the help for links to it.

## Context links (the ? of every page)

`help/help_map.json`: a list of `[regex of the dashboard path, "slug#anchor"]`, first match wins (the whole path must match:
put the particular rule before the general one). Point to the section when the page has one: the chapters are long.
