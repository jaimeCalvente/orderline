"""Text for the voice: times, prices and numbers written out in words, per language.

Piper (espeak) and Kokoro can read "12:30 Uhr", "las 13:00" or "12,50 €" digit by digit, or get them wrong. Everything on
its way to a voice goes through `spoken(text, language)` first: the voices are given a text transform
(`voice/pipeline.py`), and Twilio's `<Say>` lines are converted here too. The board, the stored transcript and SMS texts
keep their digits; only what is spoken changes.

    spoken("Um 12:30 Uhr, zusammen 12,50 Euro.", "de")  ->  "Um zwölf Uhr dreißig, zusammen zwölf Euro fünfzig."
    spoken("a las 13:30, 12,50 euros", "es")            ->  "a las trece treinta, doce euros con cincuenta"
    spoken("at 12:30 pm, 12.50 euros", "en")            ->  "at twelve thirty p m, twelve euros fifty"
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable

# ---- numbers in words ---------------------------------------------------------------------------------------------------

EN_UNITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
            "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
EN_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
DE_UNITS = ["null", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf", "zwölf",
            "dreizehn", "vierzehn", "fünfzehn", "sechzehn", "siebzehn", "achtzehn", "neunzehn"]
DE_TENS = ["", "", "zwanzig", "dreißig", "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig", "neunzig"]
ES_UNITS = ["cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez", "once", "doce",
            "trece", "catorce", "quince", "dieciséis", "diecisiete", "dieciocho", "diecinueve", "veinte", "veintiuno",
            "veintidós", "veintitrés", "veinticuatro", "veinticinco", "veintiséis", "veintisiete", "veintiocho",
            "veintinueve"]
ES_TENS = ["", "", "", "treinta", "cuarenta", "cincuenta", "sesenta", "setenta", "ochenta", "noventa"]
ES_HUNDREDS = ["", "ciento", "doscientos", "trescientos", "cuatrocientos", "quinientos", "seiscientos", "setecientos",
               "ochocientos", "novecientos"]


def en_words(n: int) -> str:
    if n < 20:
        return EN_UNITS[n]
    if n < 100:
        return EN_TENS[n // 10] + (f"-{EN_UNITS[n % 10]}" if n % 10 else "")
    if n < 1000:
        return f"{EN_UNITS[n // 100]} hundred" + (f" {en_words(n % 100)}" if n % 100 else "")
    if n < 1_000_000:
        return f"{en_words(n // 1000)} thousand" + (f" {en_words(n % 1000)}" if n % 1000 else "")
    return str(n)


def de_words(n: int, *, final_eins: bool = True) -> str:
    """German: 21 einundzwanzig, 101 einhunderteins, 1001 eintausendeins."""
    if n < 20:
        return DE_UNITS[n] if n != 1 or final_eins else "ein"
    if n < 100:
        unit = n % 10
        return (f"{'ein' if unit == 1 else DE_UNITS[unit]}und" if unit else "") + DE_TENS[n // 10]
    if n < 1000:
        return ("ein" if n // 100 == 1 else DE_UNITS[n // 100]) + "hundert" + (de_words(n % 100) if n % 100 else "")
    if n < 1_000_000:
        return de_words(n // 1000, final_eins=False) + "tausend" + (de_words(n % 1000) if n % 1000 else "")
    return str(n)


def es_words(n: int, *, masculine_noun: bool = False) -> str:
    """Spanish: 21 veintiuno (veintiún before a masculine noun: "veintiún euros"), 31 treinta y uno (treinta y un euros)."""
    if n < 30:
        word = ES_UNITS[n]
    elif n < 100:
        word = ES_TENS[n // 10] + (f" y {ES_UNITS[n % 10]}" if n % 10 else "")
    elif n == 100:
        word = "cien"
    elif n < 1000:
        word = ES_HUNDREDS[n // 100] + (f" {es_words(n % 100)}" if n % 100 else "")
    elif n < 1_000_000:
        head = "mil" if n // 1000 == 1 else f"{es_words(n // 1000, masculine_noun=True)} mil"
        word = head + (f" {es_words(n % 1000)}" if n % 1000 else "")
    else:
        return str(n)
    if masculine_noun:
        word = re.sub(r"veintiuno$", "veintiún", word)
        word = re.sub(r"\buno$", "un", word)
    return word


def number_words(n: int, language: str, *, before_noun: bool = False) -> str:
    """`n` in words. `before_noun` picks "ein"/"un" for 1 where a noun follows ("ein Taco", "un euro")."""
    if language == "de":
        return de_words(n, final_eins=not before_noun)
    if language == "es":
        return es_words(n, masculine_noun=before_noun and n < 1000)   # "un taco", "ciento un gramos"
    return en_words(n)


# ---- times --------------------------------------------------------------------------------------------------------------

CLOCK = re.compile(r"(?:(?P<article>\b(?:las|la)\s+))?(?<![\d:.,])(?P<h>\d{1,2}):(?P<m>\d{2})(?![\d:])"
                   r"(?:\s?(?P<suffix>Uhr|a\.?\s?m\.?|p\.?\s?m\.?)(?![A-Za-z]))?", re.IGNORECASE)


def clock_words(hour: int, minute: int, language: str, *, suffix: str = "", article: str = "") -> str:
    suffix_key = re.sub(r"[.\s]", "", suffix).lower()
    if language == "de":
        text = f"{de_words(hour)} Uhr" + (f" {de_words(minute)}" if minute else "")
        return text
    if language == "es":
        spoken_hour = "la una" if hour == 1 else f"las {es_words(hour)}".replace("veintiuno", "veintiuna")
        if minute == 0:
            return spoken_hour
        return f"{spoken_hour} " + (f"cero {es_words(minute)}" if minute < 10 else es_words(minute))
    # English: "twelve thirty p m", "one oh five p m", "twelve o'clock"
    hour_text = en_words(hour)
    if minute == 0:
        text = f"{hour_text} o'clock"
    elif minute < 10:
        text = f"{hour_text} oh {en_words(minute)}"
    else:
        text = f"{hour_text} {en_words(minute)}"
    return text + (f" {suffix_key[0]} m" if suffix_key in ("am", "pm") else "")


def _clock(match: re.Match, language: str) -> str:
    hour, minute = int(match["h"]), int(match["m"])
    if hour > 23 or minute > 59:
        return match.group(0)
    return clock_words(hour, minute, language, suffix=match["suffix"] or "", article=match["article"] or "")


# ---- money --------------------------------------------------------------------------------------------------------------

AMOUNT = r"(?P<euros>\d{1,6})(?:[.,](?P<cents>\d{2}))?"
MONEY_PREFIX = re.compile(rf"€\s?{AMOUNT}(?![\d])")
MONEY_SUFFIX = re.compile(rf"(?<![\d.,]){AMOUNT}\s?(?:€|EUR\b|Euro\b|euros?\b)", re.IGNORECASE)


def money_words(euros: int, cents: int, language: str) -> str:
    if language == "de":
        if euros == 0:
            return f"{de_words(cents, final_eins=False) if cents == 1 else de_words(cents)} Cent"
        text = f"{number_words(euros, 'de', before_noun=True)} Euro"
        return text + (f" {de_words(cents)}" if cents else "")
    if language == "es":
        if euros == 0:
            return f"{es_words(cents, masculine_noun=True)} céntimo{'s' if cents != 1 else ''}"
        text = f"{es_words(euros, masculine_noun=True)} euro{'s' if euros != 1 else ''}"
        return text + (f" con {es_words(cents)}" if cents else "")
    if euros == 0:
        return f"{en_words(cents)} cent{'s' if cents != 1 else ''}"
    text = f"{en_words(euros)} euro{'s' if euros != 1 else ''}"
    return text + (f" {en_words(cents)}" if cents else "")


def _money(match: re.Match, language: str) -> str:
    return money_words(int(match["euros"]), int(match["cents"] or 0), language)


# ---- plain numbers ------------------------------------------------------------------------------------------------------

INTEGER = re.compile(r"(?<![\w.,:#/-])(\d{1,6})(?![\w:/-]|[.,]\d)(?P<after>\s+(?=[^\W\d_]))?")


def _integer(match: re.Match, language: str) -> str:
    n = int(match.group(1))
    word = number_words(n, language, before_noun=match["after"] is not None)
    return word + (match["after"] or "")


def spoken(text: str, language: str = "en") -> str:
    """`text` with every time, price and number written out in words for `language` (English for any other)."""
    if not text or not re.search(r"\d", text):
        return text
    language = language if language in ("de", "es") else "en"
    text = CLOCK.sub(lambda m: _clock(m, language), text)
    text = MONEY_PREFIX.sub(lambda m: _money(m, language), text)
    text = MONEY_SUFFIX.sub(lambda m: _money(m, language), text)
    return INTEGER.sub(lambda m: _integer(m, language), text)


def tts_transform(language_of: Callable[[], str]) -> Callable[[str, str], Awaitable[str]]:
    """A Pipecat text transform for a TTS service: it asks which language the call is in at the moment of speaking."""
    async def transform(text: str, text_type: str) -> str:
        return spoken(text, language_of())

    return transform
