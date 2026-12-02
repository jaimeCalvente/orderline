import asyncio
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from orderline import texts
from orderline.cart import Cart
from orderline.hours import clock_text
from orderline.spoken import de_words, en_words, es_words, spoken, tts_transform
from orderline.transfer import say

from .test_session import MENU

TZ = ZoneInfo("Europe/Berlin")


def at(hour, minute):
    return datetime(2026, 12, 1, hour, minute, tzinfo=TZ)


@pytest.mark.parametrize(("text", "expected"), [
    ("Um 12:30 Uhr", "Um zwölf Uhr dreißig"),
    ("um 13:05 Uhr abholbereit", "um dreizehn Uhr fünf abholbereit"),
    ("um 12:00 Uhr", "um zwölf Uhr"),
    ("ab 11:00 bis 21:00", "ab elf Uhr bis einundzwanzig Uhr"),
    ("12,50 Euro", "zwölf Euro fünfzig"),
    ("zusammen 31,25 Euro", "zusammen einunddreißig Euro fünfundzwanzig"),
    ("1,50 €", "ein Euro fünfzig"),
    ("€3.75", "drei Euro fünfundsiebzig"),
    ("21,00 Euro", "einundzwanzig Euro"),
    ("0,75 Euro", "fünfundsiebzig Cent"),
    ("1 Euro", "ein Euro"),
    ("Ihre Bestellung 1001 ist fertig", "Ihre Bestellung eintausendeins ist fertig"),
    ("Nummer 12 und Nummer 100", "Nummer zwölf und Nummer einhundert"),
    ("3 Tacos und 1 Taco", "drei Tacos und ein Taco"),
    ("Bestellung 1234", "Bestellung eintausendzweihundertvierunddreißig"),
    ("Bestellung 2021", "Bestellung zweitausendeinundzwanzig"),
    ("In 20 Minuten", "In zwanzig Minuten"),
    ("Hallo, ohne Zahlen.", "Hallo, ohne Zahlen."),
])
def test_german_times_prices_quantities_and_order_numbers(text, expected):
    assert spoken(text, "de") == expected


@pytest.mark.parametrize(("text", "expected"), [
    ("a las 13:30", "a las trece treinta"),
    ("a las 13:00", "a las trece"),
    ("a las 13:05", "a las trece cero cinco"),
    ("a la 1:00", "a la una"),
    ("a las 1:30", "a la una treinta"),
    ("de 11:00 a 21:00", "de las once a las veintiuna"),
    ("12,50 euros", "doce euros con cincuenta"),
    ("1,00 euros", "un euro"),
    ("1,50 euros", "un euro con cincuenta"),
    ("21,00 euros", "veintiún euros"),
    ("31,25 euros", "treinta y un euros con veinticinco"),
    ("0,75 euros", "setenta y cinco céntimos"),
    ("0,01 euros", "un céntimo"),
    ("Su pedido 1001", "Su pedido mil uno"),
    ("Su pedido 2125", "Su pedido dos mil ciento veinticinco"),
    ("3 tacos y 21 horchatas", "tres tacos y veintiún horchatas"),
    ("100 gramos y 101 gramos", "cien gramos y ciento un gramos"),
    ("En 20 minutos", "En veinte minutos"),
])
def test_spanish_times_prices_quantities_and_order_numbers(text, expected):
    assert spoken(text, "es") == expected


@pytest.mark.parametrize(("text", "expected"), [
    ("at 12:30 pm", "at twelve thirty p m"),
    ("at 1:05 pm", "at one oh five p m"),
    ("at 12:00 pm", "at twelve o'clock p m"),
    ("at 9:45 am", "at nine forty-five a m"),
    ("at 13:05", "at thirteen oh five"),
    ("€12.50", "twelve euros fifty"),
    ("12.50 euros", "twelve euros fifty"),
    ("€31.25 in total", "thirty-one euros twenty-five in total"),
    ("€1.00", "one euro"),
    ("€0.75", "seventy-five cents"),
    ("Order 1001", "Order one thousand one"),
    ("Order 1234", "Order one thousand two hundred thirty-four"),
    ("3 tacos and 1 horchata", "three tacos and one horchata"),
    ("in about 20 minutes", "in about twenty minutes"),
])
def test_english_times_prices_quantities_and_order_numbers(text, expected):
    assert spoken(text, "en") == expected


def test_the_number_words_are_right_across_the_range():
    assert [en_words(n) for n in (0, 13, 20, 21, 99, 100, 101, 999, 1000, 12345)] == [
        "zero", "thirteen", "twenty", "twenty-one", "ninety-nine", "one hundred", "one hundred one", "nine hundred ninety-nine",
        "one thousand", "twelve thousand three hundred forty-five"]
    assert [de_words(n) for n in (0, 1, 13, 20, 21, 99, 100, 101, 999, 1000, 1001, 12345)] == [
        "null", "eins", "dreizehn", "zwanzig", "einundzwanzig", "neunundneunzig", "einhundert", "einhunderteins",
        "neunhundertneunundneunzig", "eintausend", "eintausendeins", "zwölftausenddreihundertfünfundvierzig"]
    assert [es_words(n) for n in (0, 16, 21, 30, 31, 99, 100, 101, 500, 999, 1000, 2000, 12345)] == [
        "cero", "dieciséis", "veintiuno", "treinta", "treinta y uno", "noventa y nueve", "cien", "ciento uno", "quinientos",
        "novecientos noventa y nueve", "mil", "dos mil", "doce mil trescientos cuarenta y cinco"]


def test_text_without_digits_and_other_languages_are_left_alone():
    assert spoken("Guten Tag!", "de") == "Guten Tag!" and spoken("", "de") == ""
    assert spoken("Order 5", "fr") == "Order five"            # unknown languages are read as English
    assert spoken("Call 030 23125 562", "en").count("0") == 0   # a phone number is turned into words too, never digits
    assert spoken(spoken("um 12:30 Uhr, 12,50 Euro", "de"), "de") == spoken("um 12:30 Uhr, 12,50 Euro", "de")


@pytest.mark.parametrize("language", ["de", "en", "es"])
def test_no_digit_survives_in_the_fixed_texts_the_cart_or_the_clock_words(language):
    samples = {"name": "Lena", "number": 1001, "clock": clock_text(at(13, 5), language), "holiday": "Navidad",
               "when": "mañana " + clock_text(at(11, 0), language), "pickup": clock_text(at(11, 20), language),
               "hour": 13, "minute": "05", "ampm": "", "day": "x"}
    for key in texts.keys(language):
        if key.startswith(("clock.", "weekday.")):
            continue
        fields = set(re.findall(r"{(\w+)}", texts.text(language, key)))
        said = spoken(texts.text(language, key, **{name: samples[name] for name in fields}), language)
        assert not re.search(r"\d", said), (language, key, said)
    cart = Cart(MENU)
    cart.add_item("horchata", 2, "large")
    cart.add_item("carnitas burrito", 1)
    cart.add_item("taco combo", 2, modifiers=["horchata"])
    for text in (cart.read_back(language), clock_text(at(12, 30), language), MENU.money(cart.subtotal, language)):
        assert not re.search(r"\d", spoken(text, language)), (language, text)


def test_the_read_back_says_its_total_in_words():
    cart = Cart(MENU)
    cart.add_item("carnitas burrito", 1)
    cart.add_item("horchata", 1, "large")
    assert "fifteen euros seventy-five" in spoken(cart.read_back("en"), "en")
    assert "fünfzehn Euro fünfundsiebzig" in spoken(cart.read_back("de"), "de")
    assert "quince euros con setenta y cinco" in spoken(cart.read_back("es"), "es")


def test_the_confirmation_sentence_in_words():
    from .test_session import session

    for language, expected in (("de", "um dreizehn Uhr fünf abholbereit"), ("es", "estará listo a las trece cero cinco"),
                               ("en", "ready at one oh five p m")):
        call = session(language=language)
        call.caller_said("One elote, that's all.", language)
        call.run_tool("add_item", {"item": "elote"})
        call.run_tool("read_back")
        call.caller_said("Yes, for Tom.", language)
        said = call.run_tool("confirm_order", {"customer_name": "Tom"})["say"]
        assert re.search(r"\d", said)                       # the stored and board text keeps its digits
        assert expected in spoken(said, language) and not re.search(r"\d", spoken(said, language))


def test_twilios_say_lines_are_written_out_too():
    assert "zwölf Uhr dreißig" in say("Wir öffnen um 12:30 Uhr.", "de")
    assert "las trece" in say("Abrimos a las 13:00.", "es")


def test_the_voices_get_the_normaliser_for_the_language_of_the_moment():
    language = {"now": "de"}
    transform = tts_transform(lambda: language["now"])
    assert asyncio.run(transform("12,50 Euro", "sentence")) == "zwölf Euro fünfzig"
    language["now"] = "es"
    assert asyncio.run(transform("12,50 euros", "sentence")) == "doce euros con cincuenta"
    source = (Path(__file__).resolve().parent.parent / "orderline" / "voice" / "pipeline.py").read_text(encoding="utf-8")
    assert source.count("text_transforms=words") == 2 and "tts_transform(lambda: session.language)" in source
