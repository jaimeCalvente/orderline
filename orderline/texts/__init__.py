"""The fixed sentences the caller hears, one reviewed JSON file per language (de.json, en.json, es.json).

Everything here is written by people, not generated: the identity answer, out-of-hours and busy messages, the transfer
and apology lines, the idle prompt and goodbyes, the held-order and decided-order messages. The restaurant's greeting
and facts stay in its menu YAML. A key missing in any language is a bug, and `missing()` (and a test) finds it.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

LANGUAGES = ("de", "en", "es")
FOLDER = Path(__file__).resolve().parent


@cache
def _load(language: str) -> dict[str, str]:
    data = json.loads((FOLDER / f"{language}.json").read_text(encoding="utf-8"))
    return {key: value for key, value in data.items() if not key.startswith("_")}


def text(language: str, key: str, **values) -> str:
    """The sentence for `key` in `language` (English for a language without a file), with {placeholders} filled."""
    table = _load(language if language in LANGUAGES else "en")
    return table[key].format(**values) if values else table[key]


def table(key: str, **values) -> dict[str, str]:
    """The same sentence in every language, e.g. for a module-level lookup of fixed lines."""
    return {language: text(language, key, **values) for language in LANGUAGES}


def keys(language: str) -> set[str]:
    return set(_load(language))


def missing(languages=LANGUAGES) -> dict[str, list[str]]:
    """Keys that exist in some language but not in `language`, per language; empty when the files agree."""
    everything = set().union(*(keys(language) for language in languages))
    return {language: sorted(everything - keys(language)) for language in languages if everything - keys(language)}
