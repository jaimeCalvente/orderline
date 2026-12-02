import pytest
import yaml

from orderline.cart import Cart, CartError
from orderline.menu import MENUS_DIR, load_menu

from .test_session import MENU, session


def variant(tmp_path, change) -> object:
    """The demo menu with a change applied to its raw YAML."""
    raw = yaml.safe_load((MENUS_DIR / "tres-molinos.yaml").read_text(encoding="utf-8"))
    change(raw)
    path = tmp_path / "variant.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    return load_menu(path)


def cart(menu=MENU) -> Cart:
    return Cart(menu)


# ---- item numbers -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("said", ["6", "number 6", "Number 6", "Nummer 6", "nummer 6", "die 6", "la 6", "el 6",
                                  "el número 6", "número 6", "numero 6", "nr. 6", "Nr 6", "#6", "no. 6",
                                  "I'd like number 6 please"])
def test_a_menu_number_finds_the_item_in_any_language(said):
    assert MENU.find_item(said).id == "chicken-burrito"


def test_menu_numbers_do_not_catch_ordinary_words_or_unknown_numbers():
    assert MENU.find_item("number 99") is None and MENU.find_item("42") is None
    assert MENU.find_item("what s on the menu") is None
    assert MENU.find_item("chicken burrito").id == "chicken-burrito"


def test_ordering_by_number_and_the_numbers_are_unique(tmp_path):
    c = cart()
    c.add_item("Nummer 3", 2)                       # two carnitas tacos
    c.add_item("number 3")
    assert [(line.item_id, line.quantity) for line in c.lines] == [("carnitas-taco", 3)]
    with pytest.raises(CartError, match="not on the menu"):
        c.add_item("number 77")
    with pytest.raises(ValueError, match="item number 1 is used by both"):
        variant(tmp_path, lambda raw: raw["items"][1].update(number=1))


def test_the_prompts_price_list_shows_the_numbers():
    assert "- 1. Al pastor taco" in MENU.describe("en") and "- 20. Taco combo" in MENU.describe("en")


# ---- sizes --------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("said", "size"), [("large", "large"), ("grande", "large"), ("groß", "large"), ("große", "large"),
                                            ("regular", "regular"), ("normal", "regular"), ("klein", "regular")])
def test_sizes_are_understood_in_all_three_languages(said, size):
    c = cart()
    c.add_item("horchata", 1, said)
    assert c.lines[0].size == size


def test_a_drink_without_a_size_gets_the_default_and_size_changes_the_price():
    c = cart()
    c.add_item("horchata")
    assert c.lines[0].size == "regular" and c.subtotal == MENU.items["horchata"].sizes["regular"]
    c.set_size("grande", "horchata")
    assert c.subtotal == MENU.items["horchata"].sizes["large"]
    c.add_item("horchata", 1, "regular")              # now a second line, not a merge
    assert [line.size for line in c.lines] == ["large", "regular"]


def test_wrong_sizes_are_refused_not_ignored():
    c = cart()
    with pytest.raises(CartError, match="one size only"):
        c.add_item("elote", 1, "large")
    with pytest.raises(CartError, match="is not a size"):
        c.add_item("horchata", 1, "no ice")


# ---- combos and required choices ------------------------------------------------------------------------------------------


def test_a_combo_has_a_fixed_price_and_contents():
    c = cart()
    c.add_item("number 20", 2, modifiers=["horchata"])
    assert c.subtotal == 2 * MENU.items["taco-menu"].price
    data = c.as_dict("de")["lines"][0]
    assert data["number"] == 20 and data["includes"] == [{"quantity": 6, "name": "Taco al Pastor"}]


def test_the_order_cant_be_read_back_until_the_required_choice_is_made():
    c = cart()
    said = c.add_item("taco combo")
    assert "still needs the caller to choose the drink" in said and "with horchata or with agua de jamaica" in said
    with pytest.raises(CartError, match="isn't complete"):
        c.read_back("en")
    c.set_modifier("jamaica", item="taco combo")
    text = c.read_back("en")
    assert "taco combo with an agua de jamaica, with 3 Al pastor taco" in text


def test_choosing_again_replaces_and_two_options_at_once_are_refused():
    c = cart()
    c.add_item("taco combo", modifiers=["horchata"])
    c.set_modifier("cola", item="taco combo")
    assert c.lines[0].modifiers == ("drink-coke",)
    with pytest.raises(CartError, match="Only one drink"):
        cart().add_item("taco combo", modifiers=["horchata", "jamaica"])
    with pytest.raises(CartError, match="can't do"):
        cart().add_item("al pastor taco", modifiers=["horchata"])      # a combo's drink is not a taco option


def test_combos_read_back_in_german_and_spanish_and_two_combos_with_different_drinks_stay_apart():
    c = cart()
    c.add_item("Taco-Menü", modifiers=["horchata"])
    c.add_item("Taco-Menü", modifiers=["cola"])
    assert len(c.lines) == 2
    assert "bestehend aus 3 Taco al Pastor" in c.read_back("de")
    assert ", con 3 Taco al pastor" in c.read_back("es")


def test_a_combo_goes_through_a_whole_call():
    call = session()
    call.caller_said("Number 20 please, with a horchata. That's all.")
    call.run_tool("add_item", {"item": "number 20"})
    assert "error" in call.run_tool("read_back")
    call.run_tool("set_modifier", {"item": "number 20", "modifier": "horchata"})
    assert "say" in call.run_tool("read_back")
    call.caller_said("Yes, for Mia.")
    assert "Order 1001" in call.run_tool("confirm_order", {"customer_name": "Mia"})["say"]
    assert call.order["lines"][0]["includes"][0]["quantity"] == 3


# ---- sold out -----------------------------------------------------------------------------------------------------------


def test_a_sold_out_dish_is_refused_and_not_in_the_prompt(tmp_path):
    menu = variant(tmp_path, lambda raw: raw["items"][8].update(sold_out=True))
    assert menu.items["elote"].sold_out
    c = Cart(menu)
    with pytest.raises(CartError, match="sold out today"):
        c.add_item("elote")
    with pytest.raises(CartError, match="sold out today"):
        c.add_item("number 9")
    assert "Elote" not in menu.describe("en") and "Elote" in MENU.describe("en")
    c.add_item("chicken taco")                      # everything else still works


def test_a_choice_needs_known_options(tmp_path):
    with pytest.raises(ValueError, match="needs at least two known options"):
        variant(tmp_path, lambda raw: raw["items"][-1]["choices"][0].update(options=["drink-horchata", "nope"]))
