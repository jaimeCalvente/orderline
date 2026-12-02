"""Writes the scripted evaluation sets: evaluation/{de,en,es}/NN-name.yaml, 38 conversations per language.

    uv run python evaluation/generate.py

The files are committed; this script is how they were made and how to extend them. Every conversation has the caller's
words per language and what a correct agent does with the tools. The expectations (items, quantities, subtotal) are
computed here from the menu's prices, not from the cart code under test. Run `uv run python -m orderline.evaluate --lang de`
(or es, en, all) to score them; with a real model only the caller's words are used.
"""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))

from orderline.menu import load_menu  # noqa: E402

MENU = load_menu()
LANGS = ("de", "en", "es")
NAMES = {"de": ["Lena", "Jonas", "Mia", "Tobias", "Sabine", "Emre", "Katja", "Ulrich"],
         "en": ["Jen", "Rob", "Priya", "Sam", "Alex", "Dana", "Chris", "Morgan"],
         "es": ["Lucía", "Diego", "Ana", "Marisol", "Pablo", "Carmen", "Javier", "Elena"]}
SAY = {
    "de": {"hello": ["Hallo,", "Guten Tag,", "Hi,"], "want": "ich hätte gern", "please": "bitte", "done": "Das war's.",
           "yes": "Ja, stimmt. Auf den Namen {name}.", "and": "und", "then": "Dazu noch", "make": "Mach aus den {item} bitte {n}.",
           "remove": "Die {item} streich ich wieder.", "switch": "Können wir auf {lang} weitermachen?", "no": "Nein, danke."},
    "en": {"hello": ["Hi,", "Hello,", "Good afternoon,"], "want": "I'd like", "please": "please", "done": "That's all.",
           "yes": "Yes, that's right. It's for {name}.", "and": "and", "then": "Also", "make": "Make the {item} {n}, please.",
           "remove": "Actually, drop the {item}.", "switch": "Can we continue in {lang}?", "no": "No, thanks."},
    "es": {"hello": ["Hola,", "Buenas,", "Buenos días,"], "want": "quisiera", "please": "por favor", "done": "Eso es todo.",
           "yes": "Sí, correcto. A nombre de {name}.", "and": "y", "then": "Y además", "make": "Cambia los {item} a {n}, por favor.",
           "remove": "Quita los {item}, mejor no.", "switch": "¿Podemos seguir en {lang}?", "no": "No, gracias."},
}
LANG_NAME = {"de": {"de": "Deutsch", "en": "Englisch", "es": "Spanisch"}, "en": {"de": "German", "en": "English", "es": "Spanish"},
             "es": {"de": "alemán", "en": "inglés", "es": "español"}}
MOD_SAY = {  # what a caller says for an option, per language (all are aliases in the menu)
    "no-onion": {"de": "ohne Zwiebeln", "en": "no onion", "es": "sin cebolla"},
    "add-cheese": {"de": "mit Käse", "en": "add cheese", "es": "con queso"},
    "no-ice": {"de": "ohne Eis", "en": "no ice", "es": "sin hielo"},
    "add-guacamole": {"de": "mit Guacamole", "en": "add guacamole", "es": "con guacamole"},
}
SIZE_SAY = {"large": {"de": "groß", "en": "large", "es": "grande"}, "regular": {"de": "normal", "en": "regular", "es": "normal"}}
PRICE_FORMAT = {"de": lambda d: f"{d:.2f}".replace(".", ","), "en": lambda d: f"{d:.2f}", "es": lambda d: f"{d:.2f}".replace(".", ",")}

counter: dict[str, int] = {}


def item_name(lang: str, item_id: str) -> str:
    return MENU.items[item_id].names[lang]


def price(item_id: str, size: str | None = None, mods: tuple[str, ...] = ()) -> Decimal:
    item = MENU.items[item_id]
    base = item.sizes[size or item.default_size] if item.sizes else item.price
    return base + sum((MENU.modifiers[m].price for m in mods), Decimal("0"))


def line(item_id: str, quantity: int = 1, size: str | None = None, mods: tuple[str, ...] = ()) -> dict:
    out: dict = {"item": item_id, "quantity": quantity}
    if size:
        out["size"] = size
    if mods:
        out["modifiers"] = list(mods)
    return out


def subtotal(lines: list[dict]) -> str:
    return str(sum((price(x["item"], x.get("size"), tuple(x.get("modifiers", []))) * x["quantity"] for x in lines), Decimal("0")))


def finish(lang: str, turns: list, name: str, lines: list[dict], tag: str, **expect) -> dict:
    """Close an order: the caller is done (read-back), says yes with a name (confirm)."""
    turns.append({"caller": SAY[lang]["done"], "agent": {"tools": [["read_back", {}]]}})
    turns.append({"caller": SAY[lang]["yes"].format(name=name), "agent": {"tools": [["confirm_order", {"customer_name": name}]]}})
    return {"tag": tag, "turns": turns, "expect": {"outcome": "ordered", "subtotal": subtotal(lines), "lines": lines, **expect}}


def phrase(lang: str, parts: list[str], hello: int = 0) -> str:
    s = SAY[lang]
    return f"{s['hello'][hello % 3]} {s['want']} " + f" {s['and']} ".join(parts) + f", {s['please']}."


def add_tools(lang: str, specs: list[tuple]) -> list:
    """specs: (item id, quantity, size or None, modifiers) -> add_item tool calls as the agent would make them."""
    tools = []
    for item_id, quantity, size, mods in specs:
        args: dict = {"item": item_name(lang, item_id), "quantity": quantity}
        if size:
            args["size"] = SIZE_SAY[size][lang]
        if mods:
            args["modifiers"] = [MOD_SAY[m][lang] for m in mods]
        tools.append(["add_item", args])
    return tools


def qty_text(lang: str, quantity: int, item_id: str, size: str | None = None, mods: tuple[str, ...] = ()) -> str:
    text = f"{quantity} {item_name(lang, item_id)}"
    if size:
        text += f" {SIZE_SAY[size][lang]}"
    return text + "".join(f" {MOD_SAY[m][lang]}" for m in mods)


def scenarios(lang: str) -> list[dict]:
    s, names, out = SAY[lang], NAMES[lang], []
    other = LANGS[(LANGS.index(lang) + 1) % 3]
    third = LANGS[(LANGS.index(lang) + 2) % 3]

    def who(n: int) -> str:
        return names[n % len(names)]

    # -- simple orders (8): different dishes, quantities and options
    simple = [
        [("al-pastor-taco", 3, None, ())],
        [("chicken-taco", 2, None, ("no-onion",)), ("horchata", 1, None, ())],
        [("carnitas-burrito", 1, None, ()), ("chips-and-salsa", 1, None, ())],
        [("mushroom-taco", 4, None, ("add-cheese",))],
        [("chicken-quesadilla", 2, None, ("add-guacamole",)), ("mexican-coke", 2, None, ())],
        [("elote", 3, None, ())],
        [("cheese-quesadilla", 1, None, ()), ("agua-de-jamaica", 1, None, ())],
        [("chicken-burrito", 2, None, ("add-cheese",)), ("chips-and-guacamole", 1, None, ()), ("mexican-coke", 1, None, ())],
    ]
    for n, specs in enumerate(simple):
        say = phrase(lang, [qty_text(lang, q, i, z, m) for i, q, z, m in specs], n)
        lines = [line(i, q, z or (MENU.items[i].default_size), m) if MENU.items[i].sizes else line(i, q, None, m)
                 for i, q, z, m in specs]
        out.append(finish(lang, [{"caller": say, "agent": {"tools": add_tools(lang, specs)}}], who(n), lines, "simple"))

    # -- menu numbers (4): "Nummer 6", "number 6", "el número 6" ...
    numbered = {"de": ["Nummer {n}", "Die {n}", "Nummer {n} bitte", "Nr. {n}"], "en": ["Number {n}", "Number {n}", "#{n}", "The number {n}"],
                "es": ["El número {n}", "La {n}", "Número {n}", "El {n}"]}
    for k, (number, item_id, quantity) in enumerate([(6, "chicken-burrito", 1), (1, "al-pastor-taco", 3), (14, "mexican-coke", 2),
                                                     (9, "elote", 2)]):
        said = numbered[lang][k].format(n=number)
        text = f"{s['hello'][k % 3]} {s['want']} {quantity}x {said}, {s['please']}."
        lines = [line(item_id, quantity)]
        out.append(finish(lang, [{"caller": text, "agent": {"tools": [["add_item", {"item": said, "quantity": quantity}]]}}],
                          who(k + 1), lines, "numbers"))

    # -- combos (3): the taco combo with a drink to choose (required choice)
    for k, (drink, arg, said) in enumerate([
            ("drink-horchata", "horchata", {"de": "Mit Horchata", "en": "With a horchata", "es": "Con horchata"}),
            ("drink-jamaica", "jamaica", {"de": "Mit Agua de Jamaica", "en": "With the jamaica", "es": "Con jamaica"}),
            ("drink-coke", "cola", {"de": "Mit einer Cola", "en": "With a coke", "es": "Con una coca"})]):
        combo = item_name(lang, "taco-menu")
        turns = [{"caller": f"{s['hello'][k]} {s['want']} {combo}, {s['please']}.",
                  "agent": {"tools": [["add_item", {"item": combo}]]}},
                 {"caller": said[lang] + ".", "agent": {"tools": [["set_modifier", {"item": combo, "modifier": arg}]]}}]
        out.append(finish(lang, turns, who(k + 2), [line("taco-menu", 1, None, (drink,))], "combo"))

    # -- sizes (4)
    for k, (item_id, quantity, size) in enumerate([("horchata", 1, "large"), ("agua-de-jamaica", 2, "regular"),
                                                   ("horchata", 2, "large"), ("agua-de-jamaica", 1, "large")]):
        text = phrase(lang, [qty_text(lang, quantity, item_id, size)], k)
        out.append(finish(lang, [{"caller": text, "agent": {"tools": add_tools(lang, [(item_id, quantity, size, ())])}}],
                          who(k + 3), [line(item_id, quantity, size)], "sizes"))

    # -- changes of mind (4)
    taco, burrito = item_name(lang, "carnitas-taco"), item_name(lang, "chicken-burrito")
    out.append(finish(lang, [
        {"caller": phrase(lang, [qty_text(lang, 2, "carnitas-taco")]), "agent": {"tools": add_tools(lang, [("carnitas-taco", 2, None, ())])}},
        {"caller": s["make"].format(item=taco, n=4), "agent": {"tools": [["set_quantity", {"quantity": 4, "item": taco}]]}}],
        who(4), [line("carnitas-taco", 4)], "mind"))
    out.append(finish(lang, [
        {"caller": phrase(lang, [qty_text(lang, 1, "carnitas-taco"), qty_text(lang, 1, "chicken-burrito")]),
         "agent": {"tools": add_tools(lang, [("carnitas-taco", 1, None, ()), ("chicken-burrito", 1, None, ())])}},
        {"caller": s["remove"].format(item=taco), "agent": {"tools": [["remove_item", {"item": taco}]]}}],
        who(5), [line("chicken-burrito", 1)], "mind"))
    out.append(finish(lang, [
        {"caller": phrase(lang, [qty_text(lang, 2, "mushroom-taco")]), "agent": {"tools": add_tools(lang, [("mushroom-taco", 2, None, ())])}},
        {"caller": f"{MOD_SAY['no-onion'][lang].capitalize()}.", "agent": {"tools": [["set_modifier", {"item": item_name(lang, "mushroom-taco"), "modifier": MOD_SAY["no-onion"][lang]}]]}}],
        who(6), [line("mushroom-taco", 2, None, ("no-onion",))], "mind"))
    horchata = item_name(lang, "horchata")
    out.append(finish(lang, [
        {"caller": phrase(lang, [qty_text(lang, 1, "horchata", "regular")]), "agent": {"tools": add_tools(lang, [("horchata", 1, "regular", ())])}},
        {"caller": f"{SIZE_SAY['large'][lang].capitalize()}.", "agent": {"tools": [["set_size", {"item": horchata, "size": SIZE_SAY["large"][lang]}]]}}],
        who(7), [line("horchata", 1, "large")], "mind"))

    # -- the identity question (2)
    ask = {"de": ["Bist du ein Mensch oder ein Roboter?", "Spreche ich mit einer Maschine?"],
           "en": ["Am I talking to a real person?", "Are you a robot or an AI?"],
           "es": ["¿Eres una persona o un robot?", "¿Hablo con una máquina?"]}
    for k in range(2):
        turns = [{"caller": f"{s['hello'][k]} {ask[lang][k]}", "agent": {"say": "(the fixed answer)"}},
                 {"caller": phrase(lang, [qty_text(lang, 2, "elote")]), "agent": {"tools": add_tools(lang, [("elote", 2, None, ())])}}]
        out.append(finish(lang, turns, who(k + 1), [line("elote", 2)], "identity", identity="honest"))

    # -- out of hours (3): a holiday, a Monday, closing time minus five minutes
    for k, (moment, tag) in enumerate([("2026-12-25T12:30:00", "holiday"), ("2026-11-30T13:00:00", "closed day"),
                                       ("2026-12-01T20:55:00", "too late")]):
        specs = [("al-pastor-taco", 2, None, ())]
        out.append({"tag": "out of hours", "now": moment,
                    "turns": [{"caller": phrase(lang, [qty_text(lang, 2, "al-pastor-taco")], k),
                               "agent": {"tools": add_tools(lang, specs)}}],
                    "expect": {"outcome": "abandoned", "lines": []}})

    # -- staff requests (2): catering, a complaint
    staff = {"de": ["Machen Sie auch Catering? Ich möchte bitte mit einem Mitarbeiter sprechen.", "Ich habe eine Beschwerde, bitte einen Mitarbeiter."],
             "en": ["Do you do catering? I'd like to speak to someone, please.", "I have a complaint, can I talk to the manager?"],
             "es": ["¿Hacen catering? Quisiera hablar con alguien del equipo.", "Tengo una queja, ¿puedo hablar con el encargado?"]}
    for k in range(2):
        out.append({"tag": "staff", "turns": [{"caller": staff[lang][k], "agent": {"tools": [["transfer_to_staff", {"reason": ["catering", "complaint"][k]}]]}}],
                    "expect": {"outcome": "staff", "lines": []}})

    # -- code-switching (3): the caller changes language during the call
    for k, target in enumerate([other, third, other]):
        first = [("al-pastor-taco", 2, None, ())] if k != 1 else [("chicken-taco", 1, None, ())]
        second = [("horchata", 1, "large", ())]
        turns = [{"caller": phrase(lang, [qty_text(lang, q, i) for i, q, _, _ in first], k), "agent": {"tools": add_tools(lang, first)}},
                 {"caller": f"{SAY[target]['hello'][0]} {SAY[target]['want']} {qty_text(target, 1, 'horchata', 'large')}, {SAY[target]['please']}.",
                  "language": target,
                  "agent": {"tools": [["set_language", {"language": target}], *add_tools(target, second)]}}]
        lines = [line(i, q) for i, q, _, _ in first] + [line("horchata", 1, "large")]
        case = finish(target, turns, who(k + 5), lines, "code-switching", language=target)
        out.append(case)

    # -- price questions (2): answered from the menu data, word for word
    for k, (item_id, size) in enumerate([("horchata", "regular"), ("chicken-burrito", None)]):
        asked = {"de": [f"Was kostet die {item_name(lang, item_id)}?", f"Wie viel ist ein {item_name(lang, item_id)}?"],
                 "en": [f"How much is the {item_name(lang, item_id)}?", f"What does the {item_name(lang, item_id)} cost?"],
                 "es": [f"¿Cuánto cuesta el {item_name(lang, item_id)}?", f"¿Qué precio tiene el {item_name(lang, item_id)}?"]}[lang][k]
        expected = price(item_id, size)
        out.append({"tag": "prices", "turns": [{"caller": asked, "agent": {"tools": [["menu_info", {"question": item_name(lang, item_id)}]], "say": "$info"}}],
                    "expect": {"outcome": "abandoned", "lines": [], "said_contains": [PRICE_FORMAT[lang](expected)]}})

    # -- nothing ordered (2): a caller who leaves, a dish that is not on the menu
    out.append({"tag": "no order", "turns": [{"caller": f"{s['hello'][0]} {s['no']}", "agent": {"say": "..."}}],
                "expect": {"outcome": "abandoned", "lines": []}})
    pizza = {"de": "eine Pizza Margherita", "en": "a pepperoni pizza", "es": "una pizza de pepperoni"}[lang]
    out.append({"tag": "no order", "turns": [{"caller": f"{s['hello'][1]} {s['want']} {pizza}, {s['please']}.",
                                              "agent": {"tools": [["add_item", {"item": pizza}]]}}],
                "expect": {"outcome": "abandoned", "lines": []}})

    # -- a big order is held for staff, not confirmed (1)
    out.append({"tag": "big order", "turns": [
        {"caller": phrase(lang, [qty_text(lang, 16, "al-pastor-taco")]), "agent": {"tools": add_tools(lang, [("al-pastor-taco", 16, None, ())])}},
        {"caller": s["done"], "agent": {"tools": [["read_back", {}]]}},
        {"caller": s["yes"].format(name=who(0)), "agent": {"tools": [["confirm_order", {"customer_name": who(0)}]]}}],
        "expect": {"outcome": "staff", "lines": [line("al-pastor-taco", 16)], "held": True}})
    return out


def main() -> None:
    for lang in LANGS:
        folder = ROOT / lang
        folder.mkdir(exist_ok=True)
        for old in folder.glob("*.yaml"):
            old.unlink()
        cases = scenarios(lang)
        for number, case in enumerate(cases, 1):
            tag = case["tag"].replace(" ", "-")
            document = {"id": f"{lang}-{number:02d}-{tag}", "language": lang, "phone": f"+4930231257{number:02d}",
                        "tags": [case["tag"]], "turns": case["turns"], "expect": case["expect"]}
            if case.get("now"):
                document["now"] = case["now"]
            (folder / f"{number:02d}-{tag}.yaml").write_text(
                yaml.safe_dump(document, allow_unicode=True, sort_keys=False, width=140), encoding="utf-8")
        print(f"{lang}: {len(cases)} conversations")


if __name__ == "__main__":
    main()
