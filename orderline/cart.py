"""The cart, and the only operations that may change it.

The voice model never holds the order. It calls these tools; each one validates against the menu, changes the cart or
refuses with a reason the model can say back, and returns the cart as it now is. The read-back is written from the cart,
and an order can only be confirmed for exactly the cart that was read back.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .menu import Choice, Item, Menu

MAX_QUANTITY = 20

NUMBERS_EN = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
              "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"]
NUMBERS_ES = ["cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez", "once", "doce",
              "trece", "catorce", "quince", "dieciséis", "diecisiete", "dieciocho", "diecinueve", "veinte"]


class CartError(Exception):
    """A request the cart refuses; the message is written for the model to relay to the caller."""


@dataclass
class Line:
    item_id: str
    quantity: int
    size: str | None
    modifiers: tuple[str, ...]

    def key(self) -> tuple:
        return (self.item_id, self.size, self.modifiers)


@dataclass
class Cart:
    menu: Menu
    lines: list[Line] = field(default_factory=list)
    version: int = 0
    read_back_version: int | None = None
    confirmed: bool = False
    last_read_back: str = ""
    last_change: tuple[str, Line] | None = None   # ("added" | "changed" | "removed", the line as it now is)

    # ---- reading -------------------------------------------------------------------------------------------------

    def unit_price(self, line: Line) -> Decimal:
        item = self.menu.items[line.item_id]
        extras = sum((self.menu.modifiers[m].price for m in line.modifiers), Decimal("0"))
        return item.unit_price(line.size) + extras

    def line_total(self, line: Line) -> Decimal:
        return self.unit_price(line) * line.quantity

    @property
    def subtotal(self) -> Decimal:
        return sum((self.line_total(line) for line in self.lines), Decimal("0"))

    @property
    def item_count(self) -> int:
        return sum(line.quantity for line in self.lines)

    @property
    def stage(self) -> str:
        if self.confirmed:
            return "confirmed"
        if self.read_back_version is not None and self.read_back_version == self.version:
            return "read_back"
        return "taking" if self.lines else "empty"

    def label(self, line: Line, language: str = "en") -> str:
        name = self.menu.item_name(line.item_id, language)
        parts = [name]
        if line.size:
            parts.append(self.menu.size_name(line.size, language))
        parts += [self.menu.modifiers[m].names[language] for m in line.modifiers]
        return ", ".join(parts)

    def summary(self) -> str:
        """The cart as the model sees it after every tool call: numbered lines with prices, then the subtotal."""
        if not self.lines:
            return "The cart is empty."
        money = self.menu.money
        rows = [f"{n}. {line.quantity} x {self.label(line)} = {money(self.line_total(line), 'en')}"
                for n, line in enumerate(self.lines, 1)]
        tax = "including VAT" if self.menu.locale.prices_include_tax else "before tax"
        return "\n".join([*rows, f"Subtotal {money(self.subtotal, 'en')} {tax}, {self.item_count} items."])

    def as_dict(self, language: str = "en") -> dict:
        return {
            "lines": [
                {"line": n, "item_id": line.item_id, "name": self.menu.item_name(line.item_id, language),
                 "quantity": line.quantity, "size": line.size,
                 "size_name": self.menu.size_name(line.size, language) if line.size else None,
                 "modifiers": [self.menu.modifiers[m].names[language] for m in line.modifiers],
                 "modifier_ids": list(line.modifiers),
                 "number": self.menu.items[line.item_id].number,
                 "includes": [{"quantity": n * line.quantity, "name": self.menu.item_name(i, language)}
                              for i, n in self.menu.items[line.item_id].includes],
                 "unit_price": str(self.unit_price(line)), "total": str(self.line_total(line))}
                for n, line in enumerate(self.lines, 1)
            ],
            "subtotal": str(self.subtotal),
            "items": self.item_count,
            "version": self.version,
            "stage": self.stage,
        }

    # ---- resolving what the model asked for ----------------------------------------------------------------------

    def _item(self, said: str) -> Item:
        item = self.menu.find_item(said or "")
        if item is None:
            raise CartError(f"'{said}' is not on the menu. Ask the caller to choose something from the menu.")
        return item

    def _sellable(self, said: str) -> Item:
        item = self._item(said)
        if item.sold_out:
            raise CartError(f"{item.names['en']} is sold out today. Tell the caller and offer something else.")
        return item

    def _size(self, item: Item, said: str | None) -> str | None:
        if said and self.menu.find_size(said) is None:
            # Never ignore what the model asked for: "bowl" or "no onion" sent as a size is refused, with a pointer.
            hint = " Use set_modifier for options." if self.menu.find_modifier(said) else ""
            raise CartError(f"'{said}' is not a size.{hint}")
        if not item.sizes:
            if said and self.menu.find_size(said) != "regular":
                raise CartError(f"{item.names['en']} comes in one size only.")
            return None
        if not said:
            return item.default_size
        size = self.menu.find_size(said)
        if size not in item.sizes:
            options = " or ".join(item.sizes)
            raise CartError(f"{item.names['en']} comes in {options}, not '{said}'.")
        return size

    def _modifiers(self, item: Item, said: list[str] | None) -> tuple[str, ...]:
        found = []
        for text in said or []:
            mod = self.menu.find_modifier(text)
            if mod is None or mod.id not in item.modifiers:
                allowed = ", ".join(self.menu.modifiers[m].names["en"] for m in item.modifiers) or "no changes"
                raise CartError(f"The kitchen can't do '{text}' on {item.names['en']}. Options: {allowed}.")
            found.append(mod.id)
        for choice in item.choices:   # a choice takes one option, not two
            picked = [m for m in set(found) if m in choice.options]
            if len(picked) > 1:
                names = " or ".join(self.menu.modifiers[o].names["en"] for o in choice.options)
                raise CartError(f"Only one {choice.names['en']} can be chosen: {names}.")
        return tuple(sorted(set(found)))

    def _line_index(self, item: str | None, line: int | None) -> int:
        if line is not None:
            if not 1 <= line <= len(self.lines):
                raise CartError(f"There is no line {line}. {self.summary()}")
            return line - 1
        target = self._item(item or "")
        matches = [i for i, existing in enumerate(self.lines) if existing.item_id == target.id]
        if not matches:
            raise CartError(f"There is no {target.names['en']} in the cart. {self.summary()}")
        if len(matches) > 1:
            numbers = " and ".join(str(i + 1) for i in matches)
            raise CartError(f"Lines {numbers} are both {target.names['en']}. Ask the caller which one, then use the line number.")
        return matches[0]

    @staticmethod
    def _quantity(value) -> int:
        try:
            quantity = int(value)
        except (TypeError, ValueError):
            raise CartError(f"'{value}' is not a quantity.") from None
        if not 1 <= quantity <= MAX_QUANTITY:
            raise CartError(f"Quantities go from 1 to {MAX_QUANTITY}; for more, offer a staff member.")
        return quantity

    def _changed(self) -> None:
        if self.confirmed:
            raise CartError("This order is already confirmed and sent to the kitchen; it can't be changed on this call.")
        self.version += 1

    def _merge(self) -> None:
        merged: dict[tuple, Line] = {}
        for line in self.lines:
            if line.key() in merged:
                merged[line.key()].quantity = min(MAX_QUANTITY, merged[line.key()].quantity + line.quantity)
            else:
                merged[line.key()] = line
        self.lines = list(merged.values())

    # ---- the tools -----------------------------------------------------------------------------------------------

    def add_item(self, item: str, quantity: int = 1, size: str | None = None, modifiers: list[str] | None = None) -> str:
        found = self._sellable(item)
        line = Line(found.id, self._quantity(quantity), self._size(found, size), self._modifiers(found, modifiers))
        self._changed()
        self.lines.append(line)
        self._merge()
        self.last_change = ("added", Line(line.item_id, line.quantity, line.size, line.modifiers))
        return f"Added {line.quantity} x {self.label(line)}.{self.choice_hint()}"

    def remove_item(self, item: str | None = None, line: int | None = None) -> str:
        index = self._line_index(item, line)
        self._changed()
        removed = self.lines.pop(index)
        self.last_change = ("removed", removed)
        return f"Removed {removed.quantity} x {self.label(removed)}."

    def set_quantity(self, quantity: int, item: str | None = None, line: int | None = None) -> str:
        index = self._line_index(item, line)
        new = self._quantity(quantity)
        self._changed()
        old = self.lines[index].quantity
        key = self.lines[index].key()
        self.lines[index].quantity = new
        self._merge()
        self.last_change = ("changed", self._line_for(key))
        return f"{self.label(self.lines[min(index, len(self.lines) - 1)])}: {old} to {new}."

    def set_size(self, size: str, item: str | None = None, line: int | None = None) -> str:
        index = self._line_index(item, line)
        target = self.lines[index]
        new = self._size(self.menu.items[target.item_id], size)
        self._changed()
        target.size = new
        self._merge()
        self.last_change = ("changed", self._line_for(target.key()))
        return f"Now {self.label(target)}."

    def set_modifier(self, modifier: str, on: bool = True, item: str | None = None, line: int | None = None) -> str:
        index = self._line_index(item, line)
        target = self.lines[index]
        item = self.menu.items[target.item_id]
        (mod_id,) = self._modifiers(item, [modifier])
        current = set(target.modifiers)
        if on:
            for choice in item.choices:   # choosing another option replaces the earlier one
                if mod_id in choice.options:
                    current -= set(choice.options)
            current.add(mod_id)
        else:
            current.discard(mod_id)
        self._changed()
        target.modifiers = tuple(sorted(current))
        self._merge()
        self.last_change = ("changed", self._line_for(target.key()))
        return f"Now {self.label(target)}.{self.choice_hint()}"

    def _line_for(self, key: tuple) -> Line:
        line = next(line for line in self.lines if line.key() == key)
        return Line(line.item_id, line.quantity, line.size, line.modifiers)

    def change_record(self) -> dict | None:
        """The last change, in a form that survives being sent to the model as JSON."""
        if not self.last_change:
            return None
        kind, line = self.last_change
        return {"kind": kind, "line": [line.item_id, line.quantity, line.size, list(line.modifiers)]}

    def spoken_changes(self, records: list[dict], language: str) -> list[str]:
        """A batch of changes as the agent says them, one phrase per dish as it ends up: "two chicken tacos",
        "now three horchatas", "removed one elote". A dish added and then adjusted in the same batch is "added"."""
        final: dict[tuple, tuple[str, Line]] = {}
        for record in records:
            item_id, quantity, size, modifiers = record["line"]
            line = Line(item_id, quantity, size, tuple(modifiers))
            kind = record["kind"]
            if kind == "changed":
                # A change replaces the latest phrase about the same dish ("two tacos" + "no onion" -> one phrase).
                earlier = [key for key in final if key[0] == item_id]
                if earlier:
                    previous_kind, _ = final.pop(earlier[-1])
                    kind = "added" if previous_kind == "added" else kind
            final[(item_id, size, tuple(modifiers), len(final))] = (kind, line)
        phrases = []
        for kind, line in final.values():
            prefix = CHANGE_WORDS[kind].get(language, CHANGE_WORDS[kind]["en"])
            phrases.append(f"{prefix} {_phrase(self, line, language)}".strip())
        return phrases

    def pending_choices(self) -> list[tuple[int, Line, Choice]]:
        """Required choices the caller hasn't made yet: (line number, line, choice)."""
        missing = []
        for n, line in enumerate(self.lines, 1):
            for choice in self.menu.items[line.item_id].choices:
                if not set(choice.options) & set(line.modifiers):
                    missing.append((n, line, choice))
        return missing

    def choice_hint(self) -> str:
        """A pointer for the model when a line still needs the caller to choose (empty when nothing is missing)."""
        parts = []
        for n, line, choice in self.pending_choices():
            options = " or ".join(self.menu.modifiers[o].names["en"] for o in choice.options)
            parts.append(f"line {n} ({self.menu.item_name(line.item_id, 'en')}) still needs the caller to choose the "
                         f"{choice.names['en']}: {options}")
        return (" Ask the caller: " + "; ".join(parts) + ". Then call set_modifier.") if parts else ""

    def read_back(self, language: str = "en") -> str:
        """The words the agent must say, written from the cart. Marks this version of the cart as read back."""
        if not self.lines:
            raise CartError("The cart is empty; there is nothing to read back.")
        if self.pending_choices():
            raise CartError("The order isn't complete." + self.choice_hint())
        if self.confirmed:
            raise CartError("This order is already confirmed.")
        self.read_back_version = self.version
        self.last_read_back = read_back_text(self, language)
        return self.last_read_back

    def needs_staff(self, max_total: Decimal, max_items: int, money=None) -> str | None:
        """Why this order is too big for the agent to confirm alone (a staff callback is needed), or None."""
        reasons = []
        if self.subtotal > max_total:
            reasons.append(f"total {money(self.subtotal, 'en') if money else self.subtotal} is over "
                           f"{money(max_total, 'en') if money else max_total}")
        if self.item_count > max_items:
            reasons.append(f"{self.item_count} items is more than {max_items}")
        return " and ".join(reasons) or None

    def confirm(self) -> None:
        """Called when the caller says yes to the read-back. Refuses if anything changed since."""
        if self.confirmed:
            return
        self.check_read_back()
        self.confirmed = True

    def check_read_back(self) -> None:
        """Raises unless this exact cart was read back (the caller's yes can only be to what they heard)."""
        if not self.lines:
            raise CartError("The cart is empty.")
        if self.read_back_version != self.version:
            raise CartError("The cart changed after the read-back. Call read_back again and wait for the caller's yes.")


NUMBERS_DE = ["null", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf", "zwölf",
              "dreizehn", "vierzehn", "fünfzehn", "sechzehn", "siebzehn", "achtzehn", "neunzehn", "zwanzig"]
AND = {"de": " und ", "en": " and ", "es": " y "}
CHANGE_WORDS = {
    "added": {"de": "", "en": "", "es": ""},
    "changed": {"de": "jetzt", "en": "now", "es": "ahora"},
    "removed": {"de": "gestrichen:", "en": "removed", "es": "quitamos"},
}
ANYTHING_ELSE = {"de": "Noch etwas?", "en": "Anything else?", "es": "¿Algo más?"}


def spoken_confirmation(changes: list[str], says: list[str], language: str) -> str:
    """What the agent says after a batch of tool calls, written by code: the cart changes in one sentence, then any
    fixed sentences (read-back, confirmation, transfer) word for word, or "anything else?" if there are none."""
    parts = []
    if changes:
        sentence = _join([c for c in changes if c], language)
        parts.append(sentence[:1].upper() + sentence[1:] + ".")
    parts += says
    if changes and not says:
        parts.append(ANYTHING_ELSE.get(language, ANYTHING_ELSE["en"]))
    return " ".join(parts)
# German adjective endings after ein/eine/ein (nominative singular) and with a number (plural).
DE_ENDINGS = {"m": "er", "f": "e", "n": "es", "plural": "e"}


def _word(numbers: list[str], n: int) -> str:
    return numbers[n] if n < len(numbers) else str(n)


def _count(n: int, item: Item, language: str) -> str:
    gender = item.gender.get(language, "m")
    if gender == "p" and language == "en":  # "one order of chips and salsa"
        return "one order of" if n == 1 else f"{_word(NUMBERS_EN, n)} orders of"
    if gender == "p" and language == "es":
        return "una orden de" if n == 1 else f"{_word(NUMBERS_ES, n)} órdenes de"
    if language == "es":
        return ("una" if gender == "f" else "un") if n == 1 else _word(NUMBERS_ES, n)
    if language == "de":
        if gender == "p":  # "einmal Nachos mit Salsa", "zweimal Nachos mit Salsa"
            return "einmal" if n == 1 else f"{_word(NUMBERS_DE, n)}mal"
        return ("eine" if gender == "f" else "ein") if n == 1 else _word(NUMBERS_DE, n)
    return _word(NUMBERS_EN, n)


def _plural(item: Item, language: str) -> str:
    if language in item.plural:
        return item.plural[language]
    name = item.names[language]
    if language in ("es", "de"):
        first, _, rest = name.partition(" ")
        if language == "es":
            first = first + ("s" if first[-1] in "aeiou" else "es")
        else:
            first = first + ("" if first.endswith("s") else "s")
        return f"{first} {rest}".strip()
    return name if name.endswith("s") else name + "s"


def _size_word(cart: Cart, line: Line, item: Item, language: str) -> str:
    if not line.size or len(item.sizes) < 2:
        return ""
    word = cart.menu.size_name(line.size, language)
    if language == "es":
        return word + ("s" if line.quantity > 1 and word.endswith("e") else "")
    if language == "de":
        ending = DE_ENDINGS["plural"] if line.quantity > 1 else DE_ENDINGS.get(item.gender.get("de", "m"), "er")
        return word + ending
    return word


def _phrase(cart: Cart, line: Line, language: str) -> str:
    item = cart.menu.items[line.item_id]
    noun = item.names[language] if line.quantity == 1 else _plural(item, language)
    if not item.proper_name and language != "de":  # German nouns keep their capital letter
        noun = noun[0].lower() + noun[1:]
    size = _size_word(cart, line, item, language)
    count = _count(line.quantity, item, language)
    if language == "es":
        text = f"{count} {noun}" + (f" {size}" if size else "")
    else:
        text = f"{count} {size} {noun}" if size else f"{count} {noun}"
    mods = [cart.menu.modifiers[m].say.get(language) or cart.menu.modifiers[m].names[language].lower()
            for m in line.modifiers]
    if mods:
        text += " " + AND.get(language, " and ").join(mods)
    if item.includes:   # a combo is read back with what is in it
        contents = AND.get(language, " and ").join(f"{n * line.quantity} {cart.menu.item_name(i, language)}"
                                                    for i, n in item.includes)
        text += {"de": f", bestehend aus {contents}", "es": f", con {contents}", "en": f", with {contents}"}.get(
            language, f", with {contents}")
    return text


def _join(parts: list[str], language: str) -> str:
    last = AND.get(language, " and ")
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + last + parts[-1]


def read_back_text(cart: Cart, language: str = "en") -> str:
    phrases = _join([_phrase(cart, line, language) for line in cart.lines], language)
    minutes = cart.menu.restaurant.pickup_minutes
    total = cart.menu.money(cart.subtotal, language)
    included = cart.menu.locale.prices_include_tax
    if language == "de":
        return (f"Ich wiederhole: {phrases}, zusammen {total}, abholbereit in etwa {minutes} Minuten. "
                "Stimmt das so?")
    if language == "es":
        return (f"Le repito: {phrases}, {total} {'en total' if included else 'más impuestos'}, listo en unos "
                f"{minutes} minutos. ¿Es correcto?")
    return (f"So that's {phrases}: {total} {'in total' if included else 'before tax'}, ready in about {minutes} "
            "minutes. Is that right?")
