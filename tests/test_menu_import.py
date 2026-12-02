from decimal import Decimal
from pathlib import Path

import yaml

from orderline.menu import load_menu
from orderline.menu_import import draft_yaml, main, parse_dump, slug

DUMP = Path(__file__).resolve().parent.parent / "fixtures" / "menu-dumps" / "sample-pizzeria.txt"


def test_the_dump_is_read_into_dishes():
    items = {item["name"]: item for item in parse_dump(DUMP.read_text(encoding="utf-8"))}
    assert items["Margherita"]["number"] == 1 and items["Margherita"]["prices"] == [Decimal("8.50")]
    assert items["Margherita"]["category"] == "pizza" and "Mozzarella" in items["Margherita"]["note"]
    assert items["Quattro Formaggi"]["number"] == 12 and items["Quattro Formaggi"]["prices"] == [Decimal("11.50")]
    assert items["Caprese"]["category"] == "salate" and items["Caprese"]["prices"] == [Decimal("8.90")]
    salad = items["Gemischter Salat"]
    assert salad["prices"] == [Decimal("4.50"), Decimal("7.00")] and salad["number"] == 20
    assert items["Cola 0,33l"]["number"] is None
    assert "Tagessuppe" not in items                       # no price: not a dish
    assert items["Funghi"]["prices"] == [Decimal("9.00")]


def test_the_draft_is_valid_yaml_and_loads_as_a_menu(tmp_path):
    items = parse_dump(DUMP.read_text(encoding="utf-8"))
    text = draft_yaml(items, name="Pizzeria Beispiel", city="Berlin", language="de")
    raw = yaml.safe_load(text)
    assert raw["restaurant"]["languages"] == ["de", "en", "es"]
    path = tmp_path / "draft.yaml"
    path.write_text(text, encoding="utf-8")
    menu = load_menu(path)
    assert menu.items["margherita"].number == 1 and menu.items["margherita"].price == Decimal("8.50")
    assert menu.items["gemischter-salat"].sizes == {"regular": Decimal("4.50"), "large": Decimal("7.00")}
    assert menu.find_item("Nummer 12").id == "quattro-formaggi"


def test_everything_a_person_has_to_check_is_marked_todo():
    text = draft_yaml(parse_dump(DUMP.read_text(encoding="utf-8")), name="Pizzeria Beispiel", city="Berlin", language="de")
    raw = yaml.safe_load(text)
    margherita = next(i for i in raw["items"] if i["id"] == "margherita")
    assert margherita["names"]["de"] == "Margherita" and margherita["names"]["en"].startswith("TODO")
    assert "TODO" in raw["restaurant"]["greeting"]["de"] and "TODO" in text.split("hours:")[1].split("\n")[0]
    assert "# TODO: check which size is which" in text and "# description in the dump" in text
    assert all(not any(day) for day in raw["restaurant"]["hours"]["weekly"].values())     # closed until filled in


def test_duplicate_names_get_unique_ids_and_the_command_line_works(tmp_path, capsys):
    path = tmp_path / "dump.txt"
    path.write_text("PIZZA\nSalami 9,00\nSalami 9,50\n", encoding="utf-8")
    out = tmp_path / "draft.yaml"
    assert main([str(path), "--name", "X", "--city", "Y", "--language", "es", "-o", str(out)]) == 0
    raw = yaml.safe_load(out.read_text(encoding="utf-8"))
    assert [i["id"] for i in raw["items"]] == ["salami", "salami-2"] and raw["restaurant"]["languages"][0] == "es"
    (tmp_path / "empty.txt").write_text("hello", encoding="utf-8")
    (tmp_path / "empty.txt").write_text("hello", encoding="utf-8")
    assert main([str(tmp_path / "empty.txt"), "--name", "X", "--city", "Y"]) == 1
    assert slug("Käse-Quesadilla") == "kase-quesadilla"


def test_the_menu_check_passes_the_demo_menu_and_fails_a_draft(tmp_path, capsys):
    from orderline.menu import MENUS_DIR
    from orderline.menu_check import main as check

    assert check([str(MENUS_DIR / "tres-molinos.yaml")]) == 0 and "OK" in capsys.readouterr().out
    draft = tmp_path / "draft.yaml"
    items = parse_dump(DUMP.read_text(encoding="utf-8"))
    draft.write_text(draft_yaml(items, name="X", city="Y", language="de"), encoding="utf-8")
    assert check([str(draft)]) == 1
    out = capsys.readouterr().out
    assert "still a TODO" in out and "every weekday in 'hours:' is closed" in out and "problem(s)" in out
    assert check([str(tmp_path / "missing.yaml")]) == 1 and "does not load" in capsys.readouterr().out
