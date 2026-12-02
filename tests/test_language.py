import pytest

from orderline.language import guess_language
from orderline.menu import translation_problems, whisper_prompt

from .test_session import MENU, session

ALLOWED = ("de", "en", "es")


@pytest.mark.parametrize(("text", "language"), [
    ("Hallo, ich hätte gern zwei Hähnchen-Tacos, bitte.", "de"),
    ("Guten Tag, ich möchte etwas zum Abholen bestellen.", "de"),
    ("Hi, I'd like two chicken tacos please.", "en"),
    ("Can I get a large horchata and the number 12?", "en"),
    ("Hola, quiero tres tacos al pastor, por favor.", "es"),
    ("Buenas, me pone una horchata grande y nada más.", "es"),
])
def test_the_first_words_decide_the_language(text, language):
    assert guess_language(text, ALLOWED) == language


def test_short_answers_never_switch_the_language_but_a_clear_switch_does():
    assert guess_language("ja", ALLOWED, "de") == "de" and guess_language("ok", ALLOWED, "es") == "es"
    assert guess_language("no", ALLOWED, "en") == "en" and guess_language("Tacos", ALLOWED, "de") == "de"
    assert guess_language("Sin cebolla en los tacos, por favor", ALLOWED, "en") == "es"
    assert guess_language("Actually, can we do this in English? I would like the large one", ALLOWED, "de") == "en"
    assert guess_language("Dann nehme ich noch eine Horchata, bitte", ALLOWED, "en") == "de"
    assert guess_language("I would like the chicken burrito", ALLOWED, "en") == "en"       # stays


def test_a_mixed_utterance_keeps_the_current_language_unless_the_other_one_clearly_wins():
    assert guess_language("Dos tacos, please", ALLOWED, "en") == "en"
    assert guess_language("Zwei tacos and a coke", ALLOWED, "de") == "de"


def test_the_call_follows_the_caller_between_languages():
    call = session(language="de")
    for text, expected in [("Hallo, ich möchte zwei Tacos, bitte.", "de"), ("Mit Käse bitte.", "de"),
                           ("Sorry, can we switch to English? My friend would like a large horchata.", "en"),
                           ("No onion on the tacos please", "en"), ("Und eine Cola, bitte, das ist alles.", "de")]:
        call.caller_said(text, guess_language(text, ALLOWED, call.language if call.caller_words else None))
        assert call.language == expected, text
    assert call.languages == ["de", "en"] or call.languages == ["de", "en", "de"]
    notes = [t["text"] for t in call.store.timeline(call.id)["turns"] if t["role"] == "system"]
    assert any("switched to English" in n for n in notes)


def test_the_whisper_prompt_comes_from_the_active_menu_not_a_fixed_restaurant():
    prompt = whisper_prompt(MENU)
    assert prompt.startswith("Tres Molinos Taquería:") and "Hähnchen-Taco" in prompt and "Taco de pollo" in prompt
    assert len(prompt) <= 700


def test_the_stt_module_has_no_hard_coded_restaurant():
    from pathlib import Path

    source = (Path(__file__).resolve().parent.parent / "orderline" / "voice" / "stt.py").read_text(encoding="utf-8")
    assert "Tres Molinos" not in source and "prompt" in source


def test_the_demo_menu_is_complete_in_every_language():
    assert translation_problems(MENU) == []
