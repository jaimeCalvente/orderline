"""Which language is a caller speaking? A small word-list guess for the text engines and the evaluation.

The voice pipeline gets the language from Whisper (`voice/stt.py`: the first utterance is always detected, later ones are
only re-checked when Whisper is unsure). This is the same policy for text: the first words decide the call's language,
it stays that way, and it only switches when the caller clearly speaks another language (two or more telltale words and
more of them than the current language). Short answers ("ja", "ok", "no") never switch it.
"""

from __future__ import annotations

from .menu import normalise

WORDS = {
    "de": {"ich", "ein", "eine", "einen", "bitte", "und", "mit", "ohne", "gern", "gerne", "hallo", "danke", "nein", "das",
           "ist", "war", "noch", "etwas", "zwei", "drei", "vier", "einmal", "zweimal", "nummer", "auch", "mochte", "hatte",
           "nehme", "nehmen", "mein", "meine", "sie", "wir", "bist", "kann", "habe", "jetzt", "zum", "abholen", "stimmt",
           "richtig", "genau", "gross", "klein", "oder", "dann", "wie", "viel", "kostet", "heute", "offen"},
    "en": {"i", "the", "a", "an", "and", "with", "without", "please", "hello", "thanks", "thank", "you", "no", "yes",
           "that", "is", "was", "would", "like", "want", "two", "three", "four", "number", "also", "my", "me", "can", "have",
           "get", "just", "for", "pickup", "it", "s", "right", "large", "small", "or", "then", "how", "much", "does", "cost",
           "today", "open", "what", "are", "your", "all"},
    "es": {"yo", "un", "una", "el", "la", "los", "las", "quiero", "quisiera", "por", "favor", "y", "con", "sin", "hola",
           "gracias", "no", "si", "es", "era", "dos", "tres", "cuatro", "numero", "tambien", "mi", "puedo", "tengo",
           "para", "recoger", "correcto", "grande", "chica", "o", "entonces", "como", "cuanto", "cuesta", "hoy", "abierto",
           "de", "que", "esta", "nada", "mas", "pedido", "llevar", "pongame", "ponme", "nombre"},
}
# Words that exist in several languages and prove nothing.
SHARED = {"no", "a", "o", "s", "it", "taco", "tacos", "burrito", "horchata", "ok", "okay", "pm"}


def scores(text: str, allowed: tuple[str, ...] | list[str]) -> dict[str, int]:
    words = set(normalise(text).split()) - SHARED
    return {language: len(words & (WORDS[language] - SHARED)) for language in allowed if language in WORDS}


def guess_language(text: str, allowed: tuple[str, ...] | list[str], current: str | None = None) -> str:
    """The language of `text` among `allowed`. With no `current` language (the first words of a call) the best-scoring
    one wins; later it only changes when another language has two or more telltale words and beats the current one."""
    found = scores(text, allowed)
    if not found:
        return current or allowed[0]
    best = max(found, key=lambda language: (found[language], language == current))
    if current is None:
        return best if found[best] else allowed[0]
    if best != current and found[best] >= 2 and found[best] > found.get(current, 0):
        return best
    return current
