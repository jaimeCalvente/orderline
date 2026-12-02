from pathlib import Path

import pytest

from orderline import auth, texts, tom
from orderline.config import Settings
from orderline.menu import load_menu

LEGAL = Path(__file__).resolve().parent.parent / "docs" / "legal"
FILES = ("avv.md", "subprocessors.md", "tom.md", "caller-notices.md", "website-privacy.md")
BANNER = {"de": "ENTWURF zur Prüfung durch eine Rechtsanwältin", "en": "DRAFT for review by a lawyer",
          "es": "BORRADOR para su revisión por un abogado"}
OPEN = {"de": "[OFFEN", "en": "[OPEN", "es": "[ABIERTO"}


@pytest.mark.parametrize("language", ["de", "en", "es"])
@pytest.mark.parametrize("name", FILES)
def test_every_document_exists_in_every_language_and_is_marked_as_a_draft(language, name):
    text = (LEGAL / language / name).read_text(encoding="utf-8")
    assert BANNER[language] in text.splitlines()[2], (language, name)
    assert OPEN[language] in text or name == "tom.md" or "[OPEN" in text


@pytest.mark.parametrize("language", ["de", "en", "es"])
def test_the_tom_is_the_generated_one_and_has_not_drifted_from_the_code(language):
    assert (LEGAL / language / "tom.md").read_text(encoding="utf-8") == tom.render(language, Settings())


@pytest.mark.parametrize("language", ["de", "en", "es"])
def test_the_tom_states_the_facts_of_the_configuration(language):
    plain = tom.render(language, Settings())
    assert f"N={auth.PRODUCTION_SCRYPT_N}" in plain and "7" in plain and "30" in plain and "90" in plain
    changed = tom.render(language, Settings(record_calls=True, retention_calls_days=14, engine="realtime", staff_phone="+4930123",
                                            max_concurrent_calls=2, stream_token_ttl=60))
    assert "OpenAI" in changed and "14" in changed and "valid 60 s" in changed.replace("gültig 60 s", "valid 60 s").replace(
        "válido 60 s", "valid 60 s")
    assert changed != plain
    assert {"de": "ein", "en": "on", "es": "activada"}[language] in changed and "OpenAI" not in plain.split("Twilio")[0]


def test_what_the_tom_says_is_not_implemented_is_listed():
    for language in ("de", "en", "es"):
        plain = tom.render(language)
        assert plain.count(tom.OPEN[language]) >= 4


def test_the_caller_notices_quote_the_real_texts():
    menu = load_menu()
    for language in ("de", "en", "es"):
        notices = (LEGAL / language / "caller-notices.md").read_text(encoding="utf-8").replace("„", '"').replace("“", '"')
        notices = notices.replace("«", '"').replace("»", '"')
        for code in ("de", "en", "es"):
            greeting = menu.restaurant.greeting[code].replace("{recording}", "").replace("  ", " ")
            assert greeting in notices, (language, code)
            assert menu.restaurant.recording_notice[code] in notices, (language, code)
            assert texts.text(code, "identity.answer", name=menu.restaurant.name) in notices, (language, code)
