"""Turn a plain-text menu dump (typed in, or pasted from a PDF or a photo's OCR) into a DRAFT menu YAML.

    uv run python -m orderline.menu_import dump.txt --name "Pizzeria Beispiel" --city Berlin --language de -o draft.yaml

The result is a starting point for a person to check, never something to go live with: every guess is marked TODO,
names in the languages the dump isn't written in are placeholders ("TODO: ..."), and the startup check of the
translations refuses a menu that still has one. What it understands, one dish per line:

    TACOS                          a line without a price, in capitals or ending in ":", starts a category
    23. Chicken burrito .... 9,50  an optional menu number, the name, dot leaders, the price
    Horchata   3.25 / 4.25         two prices are taken as regular and large (check which size is which)
    A line without a price under a dish is its description and becomes a comment.
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from decimal import Decimal
from pathlib import Path

PRICE = re.compile(r"(?<![\d.,])(\d{1,3}[.,]\d{2})(?!\d|\s?(?:l|cl|ml)\b)")   # "0,33l" is a size, not a price
LEADING_NUMBER = re.compile(r"^\s*(?:nr\.?\s*|no\.?\s*|#)?(\d{1,3})\s*[.)\-:]?\s+(?=\D)", re.IGNORECASE)
SIZE_LABEL = re.compile(r"\b(?:small|large|klein|gro(?:ss|ß)|gross|regular|normal|grande|chica|[sml]|kl|gr)\b\.?", re.IGNORECASE)
LANGUAGES = ("de", "en", "es")


def slug(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text.replace("ß", "ss")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-") or "item"


def is_category(line: str) -> bool:
    text = line.strip()
    if PRICE.search(text) or len(text) > 40:
        return False
    return text.endswith(":") or text.startswith(("#", "==")) or (text.isupper() and any(c.isalpha() for c in text))


def parse_dump(text: str) -> list[dict]:
    """The dishes in a dump: {category, number, name, prices, note}. Unclear lines are kept with a note."""
    items: list[dict] = []
    category = "menu"
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if is_category(line):
            category = slug(line.strip(":#= "))
            continue
        prices = [Decimal(p.replace(",", ".")) for p in PRICE.findall(line)]
        if not prices:
            if items:   # a description under a dish
                items[-1]["note"] = (items[-1].get("note", "") + " " + line).strip()
            continue
        number = None
        if match := LEADING_NUMBER.match(line):
            number, line = int(match.group(1)), line[match.end():]
        name = PRICE.sub(" ", line)
        name = re.sub(r"[€]|\bEUR\b|\bEuro\b", " ", name, flags=re.IGNORECASE)
        name = SIZE_LABEL.sub(" ", name) if len(prices) > 1 else name
        name = re.sub(r"[.·_…\-–/|]{2,}|\s[./|\-–]\s", " ", name)
        name = re.sub(r"\s+", " ", name).strip(" .:-–/|")
        if name:
            items.append({"category": category, "number": number, "name": name, "prices": prices, "note": ""})
    return items


def _quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def draft_yaml(items: list[dict], *, name: str, city: str, language: str, timezone: str = "Europe/Berlin") -> str:
    """The draft menu as YAML text, with a TODO on everything a person has to decide or translate."""
    others = [code for code in LANGUAGES if code != language]
    todo_names = lambda text: ", ".join(  # noqa: E731
        f"{code}: {_quote(text if code == language else 'TODO: ' + text)}" for code in LANGUAGES)
    greeting_todo = f"TODO: greeting for {name}: the AI assistant of the restaurant, what can I get you?{{recording}}"
    lines = [
        "# DRAFT imported from a text dump. Check every line marked TODO before use; see orderline/menu_import.py.",
        "restaurant:",
        f"  name: {_quote(name)}",
        f"  city: {_quote(city)}",
        '  address: "TODO: street and number"',
        f"  timezone: {timezone}",
        "  pickup_minutes: 20   # TODO: real preparation time",
        f"  languages: [{language}, {', '.join(others)}]   # the first is the greeting language",
        "  greeting:",
        *[f"    {code}: {_quote(greeting_todo)}" for code in (language, *others)],
        "  recording_notice:",
        *[f'    {code}: "TODO: recording notice"' for code in (language, *others)],
        "  hours:   # TODO: the real opening hours; with no interval a day is closed",
        "    slot_minutes: 5",
        "    weekly:",
        *[f"      {day}: []" for day in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")],
        "    exceptions: []",
        "  facts:",
        *[f'    {code}: ["TODO: opening hours, pickup address, allergens"]' for code in (language, *others)],
        "",
        "locale:",
        "  currency: EUR",
        "  prices_include_tax: true",
        '  phone_country: "+49"',
        '  money: {de: "{amount} Euro", en: "€{amount}", es: "{amount} euros"}',
        '  decimal: {de: ",", en: ".", es: ","}',
        "",
        "modifiers: {}   # TODO: add what the kitchen can change (no onion, extra cheese) and list it on each item",
        "",
        "items:",
    ]
    used: set[str] = set()
    for item in items:
        base = slug(item["name"])
        item_id, n = base, 2
        while item_id in used:
            item_id, n = f"{base}-{n}", n + 1
        used.add(item_id)
        lines.append(f"  - id: {item_id}")
        if item["number"] is not None:
            lines.append(f"    number: {item['number']}")
        lines.append(f"    category: {item['category']}")
        lines.append(f"    names: {{{todo_names(item['name'])}}}")
        if item["note"]:
            lines.append(f"    # description in the dump: {item['note']}")
        prices = item["prices"]
        if len(prices) == 1:
            lines.append(f'    price: "{prices[0]}"')
        else:
            lines.append(f'    sizes: {{regular: "{prices[0]}", large: "{prices[-1]}"}}   # TODO: check which size is which')
            if len(prices) > 2:
                lines.append(f"    # TODO: the dump had {len(prices)} prices: {', '.join(str(p) for p in prices)}")
        lines.append("    modifiers: []")
    lines += [
        "",
        "sizes:",
        '  regular: {names: {de: "normal", en: "regular", es: "normal"}, aliases: ["small", "klein", "normal", "chica"]}',
        '  large: {names: {de: "groß", en: "large", es: "grande"}, aliases: ["big", "grande", "groß", "gross", "große"]}',
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dump", type=Path, help="the menu as plain text")
    parser.add_argument("--name", required=True)
    parser.add_argument("--city", required=True)
    parser.add_argument("--language", choices=LANGUAGES, default="de", help="the language the dump is written in")
    parser.add_argument("--timezone", default="Europe/Berlin")
    parser.add_argument("-o", "--output", type=Path, help="write the draft here (default: print it)")
    args = parser.parse_args(argv)
    items = parse_dump(args.dump.read_text(encoding="utf-8"))
    if not items:
        print("No dishes found: every dish needs a line with a price.", file=sys.stderr)
        return 1
    text = draft_yaml(items, name=args.name, city=args.city, language=args.language, timezone=args.timezone)
    if args.output:
        args.output.write_text(text, encoding="utf-8")
        print(f"{len(items)} dishes written to {args.output}. Now check every TODO.", file=sys.stderr)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
