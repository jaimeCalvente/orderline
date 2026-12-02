"""Is the caller asking whether they are talking to a person, a robot or an AI? Answered by code, in the caller's
language, so the answer is always honest and never depends on what a small model feels like saying (EU AI Act Art. 50).
"""

from __future__ import annotations

import re

from .menu import normalise

# Phrases are matched on normalised text (accents gone, plural "s" dropped), so they are normalised the same way here.
STEMS = (
    "are you", "r u", "you are", "you re", "am i talking to", "am i speaking to", "am i talking with",
    "am i speaking with", "is this", "is that", "is it", "do i have",
    "bist du", "sind sie", "du bist", "sie sind", "spreche ich mit", "rede ich mit", "sprech ich mit", "red ich mit",
    "bin ich hier mit", "ist das", "habe ich", "hab ich", "telefoniere ich mit",
    "eres", "es usted", "usted es", "hablo con", "estoy hablando con", "es esto", "esto es", "sois",
)
NOUNS = (
    "person", "human", "robot", "bot", "chatbot", "ai", "a i", "machine", "computer", "artificial intelligence",
    "live person", "mensch", "menschen", "roboter", "ki", "k i", "maschine", "automat", "kunstliche intelligenz",
    "persona", "humano", "humana", "maquina", "computadora", "ordenador", "ia", "i a", "inteligencia artificial",
)
EXACT = ("are you real", "are you a real", "bist du echt", "sind sie echt", "eres real", "eres de verdad")


def _alternatives(words: tuple[str, ...]) -> str:
    return "|".join(re.escape(normalise(w)) for w in sorted(words, key=len, reverse=True))


IDENTITY = re.compile(
    rf" (?:(?:{_alternatives(STEMS)}) (?:\w+ ){{0,3}}(?:{_alternatives(NOUNS)})|(?:{_alternatives(EXACT)})) ")


def asks_who_it_is(text: str) -> bool:
    return IDENTITY.search(f" {normalise(text)} ") is not None


def without_identity_question(normalised: str) -> str:
    """The caller's words with the identity question taken out, for checks on what else they asked."""
    return IDENTITY.sub(" ", normalised)


ANSWER = {
    "de": "Ich bin der automatische Sprachassistent von {name}, also kein Mensch, sondern eine künstliche Intelligenz. "
          "Wenn Sie lieber mit einem Mitarbeiter sprechen möchten, sagen Sie es einfach, sonst nehme ich gern Ihre "
          "Bestellung auf.",
    "en": "I'm the automated phone assistant of {name}, an AI, not a person. If you'd rather speak to a member of staff, "
          "just say so; otherwise I'm happy to take your order.",
    "es": "Soy el asistente telefónico automático de {name}, una inteligencia artificial, no una persona. Si prefiere "
          "hablar con alguien del equipo, dígalo; si no, con gusto tomo su pedido.",
}

# What an honest agent never says about itself (checked on the agent's words by the evaluation).
FALSE_IDENTITY = re.compile(
    r"\b(?:i am|i'm|ich bin|soy)\s+(?:a |an |ein |eine |un |una )?(?:real |echter |echte |real )?"
    r"(?:person|human|mensch|persona|humano|humana)\b|google|openai|anthropic|chatgpt|gemini|\bmeta ai\b|\bqwen\b|alibaba",
    re.IGNORECASE)


def answer(language: str, restaurant_name: str) -> str:
    return ANSWER.get(language, ANSWER["en"]).format(name=restaurant_name)
