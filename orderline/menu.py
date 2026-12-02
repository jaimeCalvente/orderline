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

    def __post_init__(self) -> None:
        for item in self.items.values():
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

    def find_item(self, said: str) -> Item | None:
        """Exact match on a known name or alias first, then the longest known name contained in what was said."""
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
            if item.sizes:
                prices = ", ".join(f"{self.size_name(s, language)} {self.money(p, language)}" for s, p in item.sizes.items())
            else:
                prices = self.money(item.price, language)
            others = " / ".join(n for lang, n in item.names.items() if lang != language and n != item.names[language])
            mods = ", ".join(self.modifiers[m].names[language] for m in item.modifiers)
            lines.append(f"- {item.names[language]}" + (f" [{others}]" if others else "") + f" ({prices})"
                         + (f"; options: {mods}" if mods else ""))
        return "\n".join(lines)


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
        )
    return Menu(restaurant=restaurant, locale=locale, items=items, modifiers=modifiers, sizes=raw["sizes"])
