from decimal import Decimal

import pytest

from orderline.cart import Cart, CartError
from orderline.menu import load_menu, normalise

MENU = load_menu()


def cart() -> Cart:
    return Cart(MENU)


def test_names_match_in_english_and_spanish_with_plurals_and_accents():
    assert normalise("Tacos al Pastor!") == "taco al pastor"
    assert MENU.find_item("tacos al pastor").id == "al-pastor-taco"
    assert MENU.find_item("two chicken tacos please").id == "chicken-taco"
    assert MENU.find_item("una horchata grande").id == "horchata"
    assert MENU.find_item("Coca-Cola mexicana").id == "mexican-coke"
    assert MENU.find_item("pizza") is None
    assert MENU.find_modifier("sin cebolla").id == "no-onion"
    assert MENU.find_size("grande") == "large"


def test_the_mockup_order_adds_up():
    c = cart()
    c.add_item("al pastor taco", 3)
    c.add_item("horchata", 1, "large")
    c.set_modifier("no onion", item="al pastor")
    c.add_item("carnitas burrito")
    c.set_quantity(2, item="horchata")
    assert c.subtotal == Decimal("31.25")
    assert c.item_count == 6
    assert [line.item_id for line in c.lines] == ["al-pastor-taco", "horchata", "carnitas-burrito"]


def test_modifier_prices_are_added_per_unit():
    c = cart()
    c.add_item("chicken quesadilla", 2, modifiers=["add guacamole"])
    assert c.subtotal == Decimal("21.00")


def test_drinks_default_to_regular_and_food_has_no_size():
    c = cart()
    c.add_item("jamaica")
    assert c.lines[0].size == "regular"
    assert c.subtotal == Decimal("3.00")
    with pytest.raises(CartError, match="one size"):
        c.add_item("elote", size="large")


def test_the_same_item_twice_merges_into_one_line():
    c = cart()
    c.add_item("chicken taco", 2)
    c.add_item("tacos de pollo", 1)
    assert len(c.lines) == 1 and c.lines[0].quantity == 3


def test_unknown_items_and_modifiers_are_refused_with_the_options():
    c = cart()
    with pytest.raises(CartError, match="not on the menu"):
        c.add_item("pepperoni pizza")
    with pytest.raises(CartError, match="Options: No onion"):
        c.add_item("al pastor taco", modifiers=["add bacon"])
    with pytest.raises(CartError, match="1 to 20"):
        c.add_item("chicken taco", 40)
    assert c.lines == [] and c.version == 0


def test_ambiguous_changes_ask_for_the_line_number():
    c = cart()
    c.add_item("al pastor taco", 2)
    c.add_item("al pastor taco", 1, modifiers=["no onion"])
    with pytest.raises(CartError, match="Lines 1 and 2"):
        c.set_quantity(3, item="al pastor taco")
    c.set_quantity(3, line=2)
    assert c.lines[1].quantity == 3


def test_changing_a_line_to_match_another_merges_them():
    c = cart()
    c.add_item("al pastor taco", 2)
    c.add_item("al pastor taco", 1, modifiers=["no onion"])
    c.set_modifier("no onion", on=False, line=2)
    assert len(c.lines) == 1 and c.lines[0].quantity == 3


def test_read_back_is_written_from_the_cart_in_english():
    c = cart()
    c.add_item("al pastor taco", 3, modifiers=["no onion"])
    c.add_item("carnitas burrito")
    c.add_item("horchata", 2, "large")
    assert c.read_back("en") == (
        "So that's three al pastor tacos with no onion, one carnitas burrito and two large horchatas: "
        "€31.25 in total, ready in about 20 minutes. Is that right?"
    )


def test_read_back_in_spanish_uses_gender_and_plural():
    c = cart()
    c.add_item("taco al pastor", 3, modifiers=["sin cebolla"])
    c.add_item("quesadilla de pollo")
    c.add_item("horchata", 2, "grande")
    assert c.read_back("es") == (
        "Le repito: tres tacos al pastor sin cebolla, una quesadilla de pollo y dos horchatas grandes, "
        "28,75 euros en total, listo en unos 20 minutos. ¿Es correcto?"
    )


def test_confirm_needs_a_read_back_of_this_exact_cart():
    c = cart()
    c.add_item("elote")
    with pytest.raises(CartError, match="changed after the read-back"):
        c.confirm()
    c.read_back()
    c.add_item("mexican coke")
    with pytest.raises(CartError, match="changed after the read-back"):
        c.confirm()
    c.read_back()
    c.confirm()
    assert c.stage == "confirmed"
    with pytest.raises(CartError, match="already confirmed"):
        c.add_item("elote")


def test_empty_cart_cannot_be_read_back():
    with pytest.raises(CartError, match="empty"):
        cart().read_back()


def test_german_names_umlauts_and_sizes_are_understood():
    assert MENU.find_item("zwei große Hähnchen-Tacos").id == "chicken-taco"
    assert MENU.find_item("Nachos").id == "chips-and-salsa"
    assert MENU.find_modifier("keine Zwiebeln").id == "no-onion"
    assert MENU.find_size("groß") == MENU.find_size("große") == "large"


def test_read_back_in_german_declines_the_size_and_counts_plural_dishes():
    c = cart()
    c.add_item("Taco al Pastor", 3, modifiers=["ohne Zwiebeln"])
    c.add_item("Carnitas-Burrito")
    c.add_item("Horchata", 2, "groß")
    c.add_item("Agua de Jamaica", 1, "groß")
    c.add_item("Nachos mit Salsa")
    assert c.read_back("de") == (
        "Ich wiederhole: drei Tacos al Pastor ohne Zwiebeln, ein Carnitas-Burrito, zwei große Horchatas, "
        "ein großes Agua de Jamaica und einmal Nachos mit Salsa, zusammen 38,95 Euro, abholbereit in etwa "
        "20 Minuten. Stimmt das so?"
    )


def test_plural_only_dishes_read_back_naturally_in_english_and_spanish():
    c = cart()
    c.add_item("chips and salsa", 2)
    assert "two orders of chips and salsa" in c.read_back("en")
    assert "dos órdenes de totopos con salsa" in c.read_back("es")


def test_an_option_sent_as_a_size_is_refused_not_silently_ignored():
    c = cart()
    c.add_item("chicken burrito")
    with pytest.raises(CartError, match=r"not a size. Use set_modifier"):
        c.set_size("bowl", item="chicken burrito")
    with pytest.raises(CartError, match="not a size"):
        c.add_item("horchata", size="huge")
    assert c.lines[0].modifiers == () and c.version == 1
