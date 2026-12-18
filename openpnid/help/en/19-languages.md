---
title: Languages
summary: The user's language and the project's document language, what is translated and what never is, and how to add a language.
group: Help
---

OpenPnID has two languages, and they are independent. The **UI language** is the language of the person using the program: the dashboard, the messages of the commands, the help. The **document language** is the language of the project: the files the toolchain generates. A project written in English can be used by an Italian engineer who reads an Italian dashboard and still produces English lists and drawings. Only English ships today: the machinery is in place and a language is added by adding files, with no change to the program.

::: quick
1. **UI language**: set the environment variable `OPENPNID_LANG` (`it`, or `it_IT.UTF-8`; only the first two letters count) **before** you start the dashboard or a command. Default: `en`.
2. **Document language**: the key `language` under `project` in `project.json`, or the field *document language* when you create the project (`new --language`). Default: `en`.
3. A language that is missing, or a text that is missing in it, shows in **English**. A partial translation is fine.
4. **Codes never change**: `MO`, `mass_flow`, `RUN`, the tags and your own names are the same in every language.
5. To add a language: translate three sets of files under `openpnid/i18n/<lang>/` and `openpnid/help/<lang>/`, compile, set `OPENPNID_LANG`. The steps are in [Adding a language](#adding-a-language).
:::

## The two languages

| | UI language | Document language |
|---|---|---|
| Whose | the user | the project |
| Set by | the environment variable `OPENPNID_LANG` | `project.language` in `project.json` |
| Default | `en` | `en` |
| Drives | the dashboard, the output of the commands, the messages of Check and Load, the help | the `.ods` lists (sheet names, headers, notes), the texts drawn on the BFD, PFD, P&ID and interlock drawings (labels, title block, `(optional)`), the names of the Gantt tasks and phases |

`OPENPNID_LANG` is read when the program starts, so for the dashboard set it in the shell that starts the server:

```
OPENPNID_LANG=it openpnid web
```

The language is a property of the server process, not of the browser: every page of every project on that server is shown in it. There is no language menu in the header.

The document language belongs to the project because the documents are issued to the client: two engineers with different UI languages produce the same files. Change it by editing `project.json` (a text editor) and generate again; the existing files keep their old language until you do.

## What is translated

| Layer | What it holds | Where it lives |
|---|---|---|
| **Program texts** | every sentence the program prints or shows: buttons, headings, messages of Check and Load, headers of the `.ods`, labels of the drawings | `openpnid/i18n/<lang>/LC_MESSAGES/openpnid.mo`, compiled from a gettext `.po`; the template is `openpnid/i18n/openpnid.pot` |
| **Catalog texts** | the descriptions of the classes, the attribute groups and help, the labels of drop-down values, the families of the class picker, the property and behaviour names, the titles and help of the forms, the view descriptions, the phases and deliverables of the Gantt, the fixed labels of tables | `openpnid/i18n/<lang>/catalog.json`; the skeleton is `openpnid/i18n/en/catalog.json` |
| **Help chapters** | this help | `openpnid/help/<lang>/NN-slug.md`, one file per chapter |

The English texts are the source of all three. A text is never used as a key: the catalogs are looked up by section and key (`attr_help` / `PU.flow_design`), so an English text can be corrected without breaking a translation.

## What is never translated

- **Codes**: class codes (`TK`, `PU`, `LS`), attribute keys, behaviour names, states (`RUN`), alarm types (`H`, `HH`), property codes (`mass_flow`), roles of typicals, unit and cell codes. They are identifiers, written in the model files and used in formulas.
- **Tags**: `30010TK001` is the same in every language.
- **Project data**: names of equipment and streams, services, notes, alarm reactions. They are the engineer's content, in the language of the project. The toolchain never translates them.
- **Machine markers**: the `warn:` prefix of the lines of Check, the word `ERROR:` as a classification, the cell ids of the drawings (`o:30010TK001`), the references inside spreadsheet formulas.
- **Values stored in the model**: a drop-down shows a translated label, but the value saved in the file stays English (`centrifugal`).
- **The generated reference chapters** (`ref-*`): they are written from the code and the catalogs by `gen/make_help_reference.py`. A language may leave them in English; the dashboard then shows the English chapter.

When a text you see is still English in a translated dashboard, one of two things happened: the text has no translation yet, or it is project data.

## How the help chooses its language

The help shows the chapters in the UI language. For each chapter:

- if `help/<lang>/NN-slug.md` exists, it is shown;
- otherwise the English chapter is shown, with the note *Not translated yet: shown in English.*;
- if the translation exists but the English text changed after it was made, the translation is shown with the note *The English text changed after this translation was made.*

The English folder defines the list of chapters, so a new English chapter appears in every language at once. Search and the contents page use the same rules.

## Adding a language

The example is Italian (`it`). Everything below is done in the package folder of the program.

### 1. The program texts

Make the template and the first `.po`:

```
python3 gen/extract_strings.py
msginit -l it -i openpnid/i18n/openpnid.pot -o openpnid/i18n/it/LC_MESSAGES/openpnid.po
```

`msginit`, `msgmerge` and `msgfmt` come from the `gettext` package (`apt install gettext` on Debian and Ubuntu); Poedit is a graphical editor for the same files. Both are open source. Without them you can write the `.po` by hand: a header (`msgid ""` / `msgstr ""` with `Content-Type: text/plain; charset=UTF-8`) and pairs of `msgid` / `msgstr`.

Translate the `msgstr` lines. Keep every `{placeholder}` exactly as it is, and do not translate `msgid`. A text with several placeholders may be reordered (`"Caricato {level}: {summary}"`) but not changed. Leave `msgstr ""` for what you do not translate yet.

Compile:

```
msgfmt openpnid/i18n/it/LC_MESSAGES/openpnid.po -o openpnid/i18n/it/LC_MESSAGES/openpnid.mo
```

or, with the standard library only:

```
python3 gen/compile_po.py openpnid/i18n/it/LC_MESSAGES/openpnid.po
```

`compile_po.py` skips untranslated and `fuzzy` entries and prints how many texts it compiled (`Written: …/openpnid.mo — 2 translated texts`). After a change of the program, update an existing translation with `python3 gen/extract_strings.py` and `msgmerge -U openpnid/i18n/it/LC_MESSAGES/openpnid.po openpnid/i18n/openpnid.pot`.

### 2. The catalog texts

```
python3 gen/extract_catalog_texts.py
cp openpnid/i18n/en/catalog.json openpnid/i18n/it/catalog.json
```

Translate the **values**, never the keys. The sections are `class`, `attr_group`, `attr_help`, `attr_option`, `family`, `property`, `behaviour`, `behaviour_help`, `view`, `form_title`, `form_help`, `form_label` (the labels of the form fields and column headers: unit name, equipment name…), `category`, `pdp`, `label`, and the component sections. A key you delete is shown in English.

### 3. The help chapters

Copy each English chapter you want to translate to `openpnid/help/it/` with **the same file name**. Translate the title, the summary, the text and the headings. Do not translate codes, commands, tags, file names. Keep the containers (`::: quick`, `::: detail`, `::: example`…). In the front matter add `source:` with the hash that `python3 gen/help_status.py` prints for that chapter: it is how the dashboard knows which English text you translated. Links `help:slug#anchor` point to anchors made from the English headings, so keep the anchors valid or use the anchor of the translated heading; `help_status.py --check` reports the broken ones.

### 4. Use it

```
OPENPNID_LANG=it openpnid web
```

and for a document language, `"language": "it"` in `project.json`. The documents use the same `.mo` and `catalog.json` as the dashboard, read in the project's language.

## Checking a translation

| Command | Tells you |
|---|---|
| `python3 gen/extract_strings.py` | rewrites the `.pot`; refuses an f-string inside `_()`, because a translatable text must be a plain sentence |
| `python3 gen/extract_strings.py --lint` | user-facing texts that escaped the rules: not wrapped in `_()`, so they will stay English |
| `python3 gen/extract_catalog_texts.py --check` | for every `catalog.json` of a language, the keys it is missing and the keys the skeleton no longer has |
| `python3 gen/help_status.py` | a table: each chapter, its English hash, and for each language `ok`, `STALE` or `missing` |
| `python3 gen/help_status.py --check` | the same, and exit code 1 if a translation is stale or a `help:` link or anchor is broken |

::: detail
**How a text reaches the screen.** In the code, program texts are complete sentences passed to `_()` with `{placeholders}` filled by `.format()`, never glued from fragments; this is why a German or Italian sentence can reorder the words. Texts of generated files use the translator of the document language (`for_lang`); catalog texts go through `ct(section, key, default)`, which returns the default (English) when the language, the section or the key is missing.

**Stale and missing.** `help_status.py` compares `source:` with the hash of the English text, so any edit of an English chapter (even a comma) makes the translations stale. The table lists them; update the translation, then put the new hash in `source:`.

**Plural forms.** `compile_po.py` does not handle plural forms or contexts; OpenPnID does not use them. For a language that needs them, compile with `msgfmt`.
:::

::: example
**A first Italian word, end to end**

This is the test that was used to prove the machinery. It changes three texts and shows the two languages at work.

The file `openpnid/i18n/it/LC_MESSAGES/openpnid.po`, in a copy of the program, holds the header and three entries:

```
msgid "OK — warnings only"
msgstr "OK — solo avvisi"

#, python-brace-format
msgid "Loaded {level}: {summary}"
msgstr "Caricato {level}: {summary}"

msgid "Sizing"
msgstr "Dimensionamento"
```

1. Create that file.
2. Compile it: `python3 gen/compile_po.py openpnid/i18n/it/LC_MESSAGES/openpnid.po` prints `Written: openpnid/i18n/it/LC_MESSAGES/openpnid.mo — 3 translated texts`.
3. In the project folder run `OPENPNID_LANG=it openpnid check`: the last line is `OK — solo avvisi`, and `OPENPNID_LANG=it openpnid load 03_schematics/ctrl/ctrl_model.json --prune` prints `Caricato CTRL: 1 states, …` (the words `states` and the others are part of the summary, built from codes, and stay as they are). Without `P15_LANG` the same commands print the English.
4. Now the document language. In `project.json` set `"language": "it"` under `project`, and run `openpnid utilities --ods` **without** `OPENPNID_LANG`. The command still prints in English, but the sheet of the file `04_lists/utility_list/15P-DRY-UTL-001.ods` is named `Dimensionamento` instead of `Sizing`.
5. Put the language back to `en`, generate again, and the file is English: nothing in the model changed, because the language is only a way of writing the same data.
:::
