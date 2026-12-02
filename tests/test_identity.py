import pytest

from orderline.identity import FALSE_IDENTITY, answer, asks_who_it_is
from orderline.prompt import instructions
from orderline.session import STAFF_PHRASES

from .test_session import MENU, session

DISCLOSURE = {"de": "KI-Assistent des Restaurants", "en": "the restaurant's AI assistant",
              "es": "asistente de inteligencia artificial del restaurante"}


@pytest.mark.parametrize("language", ["de", "en", "es"])
def test_the_greeting_discloses_that_the_caller_is_talking_to_an_ai(language):
    assert DISCLOSURE[language] in session(language=language).greeting()


QUESTIONS = ["Bist du ein Mensch?", "Sind Sie ein Roboter?", "Spreche ich mit einer Maschine?", "Bist du eine echte Person?",
             "Sind Sie eine KI?", "Are you a person?", "Am I talking to a real person?", "Is this a robot?",
             "Are you an AI?", "are you real", "¿Eres una persona?", "¿Es usted un robot?", "¿Hablo con una máquina?",
             "Hallo, bist du ein Mensch oder ein Roboter?"]
NOT_QUESTIONS = ["Can I talk to a person?", "Kann ich mit einem Menschen sprechen?", "Three tacos, please.",
                 "Is this the taco place?", "Are you open on Sunday?", "Hablar con una persona, por favor",
                 "Ist das scharf?", "¿Es usted el encargado?"]


@pytest.mark.parametrize("text", QUESTIONS)
def test_identity_questions_are_recognised(text):
    assert asks_who_it_is(text)


@pytest.mark.parametrize("text", NOT_QUESTIONS)
def test_other_questions_are_not(text):
    assert not asks_who_it_is(text)


@pytest.mark.parametrize(("language", "text"), [("de", "Bist du ein Mensch?"), ("en", "Are you a person?"),
                                                  ("es", "¿Eres una persona?")])
def test_the_answer_is_fixed_honest_and_in_the_callers_language(language, text):
    call = session(language=language)
    call.caller_said(text, language)
    said = call.identity_answer()
    assert said == answer(language, MENU.restaurant.name) and MENU.restaurant.name in said
    assert not FALSE_IDENTITY.search(said)
    assert {"de": "Mitarbeiter", "en": "member of staff", "es": "equipo"}[language] in said   # staff are offered
    call.caller_said("Three tacos, please.", language)
    assert call.identity_answer() is None


def test_are_you_a_person_does_not_trigger_a_transfer_but_a_real_request_does():
    call = session()
    call.caller_said("Are you a person?")
    assert "didn't ask for a person" in call.run_tool("transfer_to_staff", {"reason": "asked if human"})["error"]
    call.caller_said("Wait, are you a human? Then I'd like to speak to a person.")
    assert "say" in call.run_tool("transfer_to_staff", {"reason": "wants a person"})


def test_mensch_is_no_longer_a_staff_phrase():
    assert " mensch" not in STAFF_PHRASES
    call = session(language="de")
    call.caller_said("Bist du ein Mensch?", "de")
    assert "error" in call.run_tool("transfer_to_staff", {"reason": "Mensch"})
    call.caller_said("Ich möchte mit einem Mitarbeiter sprechen.", "de")
    assert "say" in call.run_tool("transfer_to_staff", {"reason": "Mitarbeiter"})


def test_the_prompt_forbids_claiming_to_be_human_or_from_a_company():
    text = instructions(MENU)
    assert "Never say or suggest that you are a person" in text
    for company in ("Google", "OpenAI", "Anthropic"):
        assert company in text


def test_the_false_identity_check_catches_what_the_demo_once_said():
    assert FALSE_IDENTITY.search("Ich bin ein Assistent von Google")
    assert FALSE_IDENTITY.search("I'm a real person, don't worry")
    assert FALSE_IDENTITY.search("Soy una persona")
    assert not FALSE_IDENTITY.search(answer("de", "Tres Molinos")) and not FALSE_IDENTITY.search(session().greeting())


@pytest.mark.parametrize("language", ["de", "en", "es"])
def test_the_greeting_is_short_and_only_mentions_recording_when_calls_are_recorded(language):
    quiet = session(language=language).greeting()
    assert 12 <= len(quiet.split()) <= 20 and "{" not in quiet
    assert not any(word in quiet.lower() for word in ("aufgezeichnet", "recorded", "graba"))
    recorded = session(language=language, recording=True).greeting()
    assert quiet.split(".")[0] in recorded
    assert any(word in recorded.lower() for word in ("aufgezeichnet", "recorded", "graba"))
    assert recorded.endswith(("bringen?", "you?", "preparo?"))     # the question stays last
