"""The restaurant's menu, loaded from YAML, and the matching of what a caller says to real menu entries.

Everything the agent can sell comes from here. Names are matched in every language the line takes (German, English and
Spanish for the demo), with or without accents, umlauts and plurals; anything that does not match is refused, never
guessed, so the model can ask the caller instead. Prices, currency and how money is spoken also live here.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

import yaml

from .hours import Hours

MENUS_DIR = Path(__file__).resolve().parent.parent / "menus"


# "number 23", "Nummer 23", "nr 23", "numero 23", "no 23" anywhere in the words; or just "23" / "la 23" / "el 23".
NUMBER_PHRASE = re.compile(r"\b(?:number|nummer|nr|nro|num|numero|no)\s+(\d{1,3})\b")
BARE_NUMBER = re.compile(r"^(?:(?:la|el|die|das|der|the|a|ein|eine|un|una)\s+)?(\d{1,3})$")


def normalise(text: str) -> str:
    """Lowercase, strip accents and punctuation, and drop a plural 's' per word: 'Tacos al Pastor!' -> 'taco al pastor'.
    German ß becomes ss and umlauts lose their dots, so 'Große Hähnchen-Tacos' -> 'grosse hahnchen taco'."""
    text = text.replace("ß", "ss").replace("ẞ", "SS")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    words = re.findall(r"[a-z0-9]+", text.replace("&", " and "))
    singular = [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words]
    return " ".join(singular)


@dataclass(frozen=True)
class Modifier:
    id: str
    names: dict[str, str]
    price: Decimal = Decimal("0")
    aliases: tuple[str, ...] = ()
    say: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Choice:
    """A required choice on an item (a combo's drink, a burrito's salsa): the caller picks exactly one option, and the
    order can't be read back until they have. Options are modifiers; they are the choice's only allowed values."""
    id: str
    names: dict[str, str]
    options: tuple[str, ...]


@dataclass(frozen=True)
class Item:
    id: str
    category: str
    names: dict[str, str]
    aliases: tuple[str, ...]
    price: Decimal | None
    sizes: dict[str, Decimal]
    modifiers: tuple[str, ...]
    plural: dict[str, str] = field(default_factory=dict)
    gender: dict[str, str] = field(default_factory=dict)   # es: m/f, de: m/f/n/p
    proper_name: bool = False  # brand names keep their capitals when spoken in a sentence
    number: int | None = None  # the number on the printed menu: "number 23", "Nummer 23", "la 23"
    sold_out: bool = False     # on the menu but not available today
    choices: tuple[Choice, ...] = ()   # required choices, one option each
    includes: tuple[tuple[str, int], ...] = ()   # a combo's fixed contents: (item id, quantity)

    @property
    def choice_options(self) -> tuple[str, ...]:
        return tuple(option for choice in self.choices for option in choice.options)

    def unit_price(self, size: str | None) -> Decimal:
        if self.sizes:
            return self.sizes[size or self.default_size]
        assert self.price is not None
        return self.price

    @property
    def default_size(self) -> str | None:
        return next(iter(self.sizes)) if self.sizes else None


@dataclass
class Restaurant:
    name: str
    city: str
    address: str
    timezone: str
    pickup_minutes: int
    languages: list[str]
    greeting: dict[str, str]
    facts: dict[str, list[str]]
    hours: Hours | None = None   # None: always open
    recording_notice: dict[str, str] = field(default_factory=dict)   # said only when calls are recorded


@dataclass
class Locale:
    currency: str
    prices_include_tax: bool
    phone_country: str
    money: dict[str, str]
    decimal: dict[str, str]


@dataclass
class Menu:
    restaurant: Restaurant
    locale: Locale
    items: dict[str, Item]
    modifiers: dict[str, Modifier]
    sizes: dict[str, dict]
    _item_index: dict[str, str] = field(default_factory=dict, repr=False)
    _modifier_index: dict[str, str] = field(default_factory=dict, repr=False)
    _size_index: dict[str, str] = field(default_factory=dict, repr=False)
    _numbers: dict[int, str] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        for item in self.items.values():
            if item.number is not None:
                if item.number in self._numbers:
                    raise ValueError(f"item number {item.number} is used by both {self._numbers[item.number]} and {item.id}")
                self._numbers[item.number] = item.id
            for name in (item.id.replace("-", " "), *item.names.values(), *item.plural.values(), *item.aliases):
                self._item_index.setdefault(normalise(name), item.id)
        for mod in self.modifiers.values():
            for name in (mod.id.replace("-", " "), *mod.names.values(), *mod.say.values(), *mod.aliases):
                self._modifier_index.setdefault(normalise(name), mod.id)
        for size_id, size in self.sizes.items():
            for name in (size_id, *size["names"].values(), *size.get("aliases", [])):
                self._size_index.setdefault(normalise(name), size_id)

    @property
    def languages(self) -> list[str]:
        return self.restaurant.languages

    def find_by_number(self, said: str) -> Item | None:
        """"23", "number 23", "Nummer 23", "la 23", "el número 23", "#23": the item with that number on the menu."""
        key = normalise(said)
        match = NUMBER_PHRASE.search(key) or BARE_NUMBER.match(key)
        return self.items[self._numbers[int(match.group(1))]] if match and int(match.group(1)) in self._numbers else None

    def find_item(self, said: str) -> Item | None:
        """A menu number first, then an exact match on a known name or alias, then the longest known name contained
        in what was said."""
        if (numbered := self.find_by_number(said)) is not None:
            return numbered
        key = normalise(said)
        if key in self._item_index:
            return self.items[self._item_index[key]]
        contained = [name for name in self._item_index if f" {name} " in f" {key} "]
        if not contained:
            return None
        best = max(contained, key=len)
        return self.items[self._item_index[best]]

    def find_modifier(self, said: str) -> Modifier | None:
        key = normalise(said)
        mod_id = self._modifier_index.get(key)
        return self.modifiers[mod_id] if mod_id else None

    def find_size(self, said: str) -> str | None:
        return self._size_index.get(normalise(said))

    def item_name(self, item_id: str, language: str) -> str:
        names = self.items[item_id].names
        return names.get(language) or names["en"]

    def size_name(self, size_id: str, language: str) -> str:
        names = self.sizes[size_id]["names"]
        return names.get(language) or names["en"]

    def money(self, amount: Decimal, language: str) -> str:
        """How an amount is written for the model and the voice: '€31.25', '31,25 Euro', '31,25 euros'."""
        text = f"{amount:.2f}".replace(".", self.locale.decimal.get(language, "."))
        return self.locale.money.get(language, self.locale.money["en"]).format(amount=text)

    def describe(self, language: str = "en") -> str:
        """A compact price list for the agent's instructions, with the other languages' names in brackets."""
        lines = []
        for item in self.items.values():
            if item.sold_out:
                continue   # the model is never told about a dish it can't sell today
            if item.sizes:
                prices = ", ".join(f"{self.size_name(s, language)} {self.money(p, language)}" for s, p in item.sizes.items())
            else:
                prices = self.money(item.price, language)
            others = " / ".join(n for lang, n in item.names.items() if lang != language and n != item.names[language])
            mods = ", ".join(self.modifiers[m].names[language] for m in item.modifiers)
            extra = ""
            if item.includes:
                extra += "; includes " + ", ".join(f"{n} x {self.item_name(i, language)}" for i, n in item.includes)
            for choice in item.choices:
                extra += f"; the caller must choose one {choice.names[language]}: " + " / ".join(
                    self.modifiers[o].names[language] for o in choice.options)
            number = f"{item.number}. " if item.number is not None else ""
            lines.append(f"- {number}{item.names[language]}" + (f" [{others}]" if others else "") + f" ({prices})"
                         + (f"; options: {mods}" if mods else "") + extra)
        return "\n".join(lines)


def translation_problems(menu: Menu) -> list[str]:
    """Everything a language the line takes is missing: a name or a synonym for an item, option, size or choice, the
    greeting, the facts, a holiday name, the fixed texts; and anything still marked TODO (a draft from the importer).
    The app refuses to start outside demo mode while this list is not empty."""
    from .texts import LANGUAGES, missing

    problems: list[str] = []
    restaurant = menu.restaurant

    def names(what: str, values: dict[str, str] | None) -> None:
        for language in menu.languages:
            value = (values or {}).get(language)
            if not value or not str(value).strip():
                problems.append(f"{what}: no {language} name")
            elif "TODO" in str(value):
                problems.append(f"{what}: the {language} text is still a TODO")

    for item in menu.items.values():
        names(f"item {item.id}", item.names)
        if not item.aliases:
            problems.append(f"item {item.id}: no synonyms (aliases)")
        for choice in item.choices:
            names(f"item {item.id}, choice {choice.id}", choice.names)
    for modifier in menu.modifiers.values():
        names(f"option {modifier.id}", modifier.names)
        names(f"option {modifier.id} (spoken form)", modifier.say or modifier.names)
        if not modifier.aliases:
            problems.append(f"option {modifier.id}: no synonyms (aliases)")
    for size_id, size in menu.sizes.items():
        names(f"size {size_id}", size["names"])
        if not size.get("aliases"):
            problems.append(f"size {size_id}: no synonyms (aliases)")
    names("greeting", restaurant.greeting)
    if menu.restaurant.recording_notice:
        names("recording notice", restaurant.recording_notice)
    for language in menu.languages:
        facts = restaurant.facts.get(language)
        if not facts or any("TODO" in fact for fact in facts):
            problems.append(f"facts: nothing (or a TODO) in {language}")
        if language not in LANGUAGES:
            problems.append(f"fixed texts: no file for {language} in orderline/texts")
    if restaurant.hours:
        for day, exception in restaurant.hours.exceptions.items():
            if exception.names:
                names(f"holiday {day}", exception.names)
    for language, keys in missing(tuple(language for language in menu.languages if language in LANGUAGES)).items():
        problems.append(f"fixed texts: {language} lacks {', '.join(keys)}")
    return problems


def whisper_prompt(menu: Menu, limit: int = 700) -> str:
    """What speech recognition is told to expect: the restaurant's name and its dishes in every language the line takes
    (so "Hähnchen-Tacos" isn't heard as nonsense). Built from the active menu, never from a fixed restaurant."""
    words = [menu.restaurant.name]
    for item in menu.items.values():
        if not item.sold_out:
            words += [item.names[language] for language in menu.languages if language in item.names]
    unique = list(dict.fromkeys(words))
    text = f"{unique[0]}: " + ", ".join(unique[1:]) + "."
    return text if len(text) <= limit else text[:limit].rsplit(",", 1)[0] + "."


def _with_choice_options(item: Item) -> Item:
    """A choice's options are modifiers the item allows, so the cart accepts them like any other change."""
    from dataclasses import replace

    return replace(item, modifiers=tuple(dict.fromkeys((*item.modifiers, *item.choice_options))))


def load_menu(path: str | Path | None = None) -> Menu:
    path = Path(path) if path else MENUS_DIR / "tres-molinos.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    r = raw["restaurant"]
    languages = list(r["languages"])
    restaurant = Restaurant(
        name=r["name"], city=r["city"], address=r.get("address", ""), timezone=r["timezone"],
        pickup_minutes=int(r["pickup_minutes"]), languages=languages, greeting=dict(r["greeting"]),
        facts={k: list(v) for k, v in r["facts"].items()},
        hours=Hours.from_yaml(r["hours"]) if r.get("hours") else None,
        recording_notice=dict(r.get("recording_notice") or {}),
    )
    loc = raw["locale"]
    locale = Locale(currency=loc["currency"], prices_include_tax=bool(loc.get("prices_include_tax", False)),
                    phone_country=str(loc.get("phone_country", "")), money=dict(loc["money"]),
                    decimal=dict(loc.get("decimal", {})))
    modifiers = {
        mod_id: Modifier(mod_id, dict(m["names"]), Decimal(m.get("price", "0")), tuple(m.get("aliases", [])),
                         dict(m.get("say", {})))
        for mod_id, m in raw["modifiers"].items()
    }
    items = {}
    for i in raw["items"]:
        unknown = set(i.get("modifiers", [])) - modifiers.keys()
        if unknown:
            raise ValueError(f"{i['id']}: unknown modifiers {sorted(unknown)}")
        missing = [lang for lang in languages if lang not in i["names"]]
        if missing:
            raise ValueError(f"{i['id']}: no name in {missing}")
        items[i["id"]] = Item(
            id=i["id"], category=i["category"], names=dict(i["names"]), aliases=tuple(i.get("aliases", [])),
            price=Decimal(i["price"]) if "price" in i else None,
            sizes={k: Decimal(v) for k, v in i.get("sizes", {}).items()}, modifiers=tuple(i.get("modifiers", [])),
            plural=dict(i.get("plural", {})), gender=dict(i.get("gender", {})),
            proper_name=bool(i.get("proper_name", False)),
            number=int(i["number"]) if i.get("number") is not None else None, sold_out=bool(i.get("sold_out", False)),
            choices=tuple(Choice(c["id"], dict(c["names"]), tuple(c["options"])) for c in i.get("choices", [])),
            includes=tuple((c["item"], int(c.get("quantity", 1))) for c in i.get("includes", [])),
        )
        for choice in items[i["id"]].choices:
            unknown = set(choice.options) - modifiers.keys()
            if unknown or len(choice.options) < 2:
                raise ValueError(f"{i['id']}: choice {choice.id} needs at least two known options (unknown: {sorted(unknown)})")
        items[i["id"]] = _with_choice_options(items[i["id"]])
    for item in items.values():
        for included, _ in item.includes:
            if included not in items:
                raise ValueError(f"{item.id}: combo includes unknown item {included}")
    return Menu(restaurant=restaurant, locale=locale, items=items, modifiers=modifiers, sizes=raw["sizes"])
