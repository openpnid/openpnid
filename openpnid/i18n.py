"""Internationalisation of OpenPnID — standard library only (gettext + JSON). No translation ships yet:
everything falls back to the English source text, so the program behaves exactly as before until a
language file exists. The point of this module is the DISCIPLINE it imposes on the code:

  codes never change      MO, PU, TT, mass_flow, passive, RUN, feed_pump, BOD … are identifiers, not words.
  program texts           every text the user reads (CLI, dashboard, messages of check/load, headers of the
                          ODS, labels of the drawings) is a complete sentence wrapped in _("...") and filled with
                          .format(): never built from fragments ("loaded " + n + " items"), never an f-string.
  catalog texts           the names/help of classes, attribute keys, groups, properties, behaviours, forms, views
                          and PDP tasks live in the JSON catalogs (English = source) and are shown through ct().
  project data            names of equipment, streams, services, notes are the engineer's content, in the
                          language of the project: never translated by the toolchain.
  two languages           the UI language (the user's: P15_LANG, else en) and the DOCUMENT language (the
                          project's: project.language in project.json, else en) are two different things.

Translation files, when they come:
  i18n/<lang>/LC_MESSAGES/openpnid.mo    program texts (gettext; source .pot from gen/extract_strings.py)
  i18n/<lang>/catalog.json               catalog texts, same keys as i18n/en/catalog.json (gen/extract_catalog_texts.py)
Missing language or missing key -> English.
"""

import gettext
import json
import os
from pathlib import Path

I18N_DIR = Path(__file__).resolve().parent / "i18n"
DOMAIN = "openpnid"
DEFAULT_LANG = "en"

_translators: dict[str, gettext.NullTranslations] = {}
_catalogs: dict[str, dict] = {}
_ui_lang = (os.environ.get("OPENPNID_LANG") or os.environ.get("P15_LANG", "")).split(".")[0].split("_")[0].strip() or DEFAULT_LANG


def _translator(lang: str) -> gettext.NullTranslations:
    lang = (lang or DEFAULT_LANG).lower()
    if lang not in _translators:
        _translators[lang] = gettext.translation(DOMAIN, localedir=str(I18N_DIR), languages=[lang], fallback=True)
    return _translators[lang]


def set_ui_lang(lang: str | None) -> None:
    """Language of the user interface (dashboard, CLI). Default: environment P15_LANG, else en."""
    global _ui_lang
    _ui_lang = (lang or DEFAULT_LANG).split(".")[0].split("_")[0].lower()


def ui_lang() -> str:
    return _ui_lang


def _(text: str) -> str:
    """Program text in the UI language. Use with .format() for the variable parts:
    _("Loaded {level}: {summary}").format(level=level, summary=...)"""
    return _translator(_ui_lang).gettext(text)


def N_(text: str) -> str:
    """Mark a text for extraction without translating it now (module-level constants, translated at use with _())."""
    return text


def for_lang(lang: str | None):
    """Translator for a given language — the DOCUMENT language for generated files:
        _d = for_lang(db.config["project"].get("language"))
        sheet.add((_d("Utility consumptions"), "head"))"""
    return _translator(lang or DEFAULT_LANG).gettext


def doc_lang(config: dict) -> str:
    """Language of the generated documents = project.language in project.json (else en)."""
    return (config.get("project", {}).get("language") or DEFAULT_LANG).lower()


# ------------------------------------------------------------------ catalog texts
def _catalog(lang: str) -> dict:
    lang = (lang or DEFAULT_LANG).lower()
    if lang not in _catalogs:
        p = I18N_DIR / lang / "catalog.json"
        _catalogs[lang] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    return _catalogs[lang]


def ct(section: str, key: str, default: str, lang: str | None = None) -> str:
    """Catalog text: the translation of `default` (the English text of the JSON catalogs) for the item
    `section`/`key`, in the UI language unless `lang` is given. Sections (see gen/extract_catalog_texts.py):
    class, instrument, attr_group, attr_help, attr_option, category, family, property, behaviour, behaviour_help, view,
    form_title, form_help, form_label, pdp, state_kind, workflow. Missing -> default."""
    cat = _catalog(lang or _ui_lang)
    if lang is None and _ui_lang == DEFAULT_LANG:
        return default
    return cat.get(section, {}).get(key) or default
