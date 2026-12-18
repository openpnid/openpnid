# i18n — how OpenPnID is translated (no translation shipped yet)

English is the source language of everything the program says and of every text in the JSON catalogs.
Codes never change: `MO` is `MO` in every language, `mass_flow` is `mass_flow`, `RUN` is `RUN`.

## Two languages

| | Where it is set | What it drives |
|---|---|---|
| **UI language** (the user's) | environment `P15_LANG=it` (else `en`) | dashboard, CLI output, messages of `check` / `load` |
| **Document language** (the project's) | `project.language` in `project.json` (else `en`) | generated files: .ods lists, drawings' title blocks, Gantt task names |

A project in English with an Italian user gets an Italian dashboard and English documents.

## Files of a language `<lang>` (e.g. `it`, `de`, `fr`)

```
openpnid/i18n/
├── openpnid.pot                       template of the program texts — regenerate: python3 gen/extract_strings.py
├── en/catalog.json                    English skeleton of the catalog texts — regenerate: python3 gen/extract_catalog_texts.py
└── <lang>/
    ├── LC_MESSAGES/openpnid.mo        program texts (compiled gettext catalog)
    └── catalog.json                   catalog texts, same sections and keys as en/catalog.json
```

Missing language, missing text or missing key → the English source. A partial translation is fine.

### Program texts (gettext)

```
msginit -l it -i openpnid/i18n/openpnid.pot -o openpnid/i18n/it/LC_MESSAGES/openpnid.po   # first time
msgmerge -U openpnid/i18n/it/LC_MESSAGES/openpnid.po openpnid/i18n/openpnid.pot           # after code changes
msgfmt openpnid/i18n/it/LC_MESSAGES/openpnid.po -o openpnid/i18n/it/LC_MESSAGES/openpnid.mo
```
(`gettext` package on Debian/Ubuntu, or Poedit — both open source). Without them: `python3 gen/compile_po.py <file>.po`
(standard library) compiles the .mo. Texts carry `{placeholders}` that must stay exactly as they are
(`python-brace-format`). Proof of the plumbing: a 4-text Italian .po + a 2-key catalog.json were tried on 2026-10-26
(dashboard, CLI, ODS in the project language) and removed again — no translation ships.

### Catalog texts (JSON)

Copy `en/catalog.json` to `<lang>/catalog.json` and translate the values; never the keys. Sections: `class`
(class descriptions), `attr_group`, `attr_help` (`CLASS.key`), `attr_option` (labels of the drop-down values —
the stored value stays English), `family`, `property`, `behaviour`, `behaviour_help`, `view`, `form_title`,
`category` (class picker categories), `form_help`, `form_label` (labels of the form fields, also the column headers of the lists), `pdp` (Gantt phases / deliverables), `label` (levels R/D/V, component kinds, sources, statuses).
`python3 gen/extract_catalog_texts.py --check` lists the keys a translation is missing or no longer uses.

## The discipline for the code (why the program stays translatable)

1. **Codes are identifiers, never words**: a code is never shown as if it were a label to translate, and a text is
   never used as a key.
2. **Program texts** are complete sentences: `_("Loaded {level}: {summary}").format(...)` — a plain literal inside
   `_()`, never an f-string, never fragments glued together (`"loaded " + n + " items"` cannot be reordered in
   German). Documents use `_d = for_lang(doc_lang(config))` instead of `_`.
3. **Catalog texts** stay in the JSON catalogs (English) and reach the user through `ct(section, key, default)`:
   no catalog text is typed into the Python code.
4. **Project data** (names of equipment and streams, services, notes, alarm reactions) is the engineer's content
   in the language of the project: the toolchain never translates it.
5. **Machine markers** stay outside the translation: the `warn: ` prefix of `check`, the `ERROR:` classification,
   the cell ids of the drawings, the sheet references of the ODS formulas.
6. `python3 gen/extract_strings.py --lint` reports texts that escaped the rules (heuristic); `gen/extract_strings.py`
   refuses an f-string inside `_()`.
