from datetime import datetime
from zoneinfo import ZoneInfo

from orderline.menu import load_menu
from orderline.session import CallSession
from orderline.store import Store

MENU = load_menu()
NOON = datetime(2026, 12, 1, 12, 45, tzinfo=ZoneInfo("Europe/Berlin"))


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def session(store=None, **kw) -> CallSession:
    kw.setdefault("language", "en")
    return CallSession(store=store or Store(":memory:"), menu=MENU, channel="browser", engine="scripted",
                       phone="+493023125043", clock=kw.pop("clock", Clock()), now=lambda: NOON, **kw)


def test_a_full_call_creates_one_order_with_the_read_back():
    call = session(language="es")
    call.caller_said("Hola, quiero tres tacos al pastor y una horchata grande.", "es")
    assert call.run_tool("add_item", {"item": "taco al pastor", "quantity": 3})["done"]
    call.run_tool("add_item", {"item": "horchata", "size": "grande"})
    call.run_tool("set_language", {"language": "en"})
    call.run_tool("set_modifier", {"item": "al pastor", "modifier": "no onion"})
    call.run_tool("add_item", {"item": "carnitas burrito"})
    call.run_tool("set_quantity", {"item": "horchata", "quantity": 2})
    said = call.run_tool("read_back")["say"]
    assert "€31.25" in said and call.stage == "read_back"
    call.caller_said("Yes, that's right.")
    done = call.run_tool("confirm_order", {"customer_name": "Marisol"})
    assert "Order 1001 will be ready at 1:05 pm" in done["say"]
    again = call.run_tool("confirm_order", {"customer_name": "Marisol"})
    assert "Order 1001" in again["say"]
    orders = call.store.orders()
    assert len(orders) == 1
    assert orders[0]["subtotal"] == "31.25" and orders[0]["read_back"] == said
    call.end()
    stored = call.store.call(call.id)
    assert stored["outcome"] == "ordered" and stored["languages"] == "es,en"


def test_refusals_are_returned_to_the_model_and_logged():
    call = session()
    result = call.run_tool("add_item", {"item": "sushi"})
    assert "not on the menu" in result["error"]
    assert result["cart"] == "The cart is empty."
    call.caller_said("Yes, that's right.")
    result = call.run_tool("confirm_order", {"customer_name": "Dev"})
    assert "empty" in result["error"]
    result = call.run_tool("drop_table", {})
    assert "no tool" in result["error"]
    result = call.run_tool("add_item", {"item": "elote", "colour": "blue"})
    assert "Wrong arguments" in result["error"]
    calls = call.store.timeline(call.id)["tool_calls"]
    assert [c["ok"] for c in calls] == [0, 0, 0, 0]


def test_confirm_refused_when_the_cart_changed_after_the_read_back():
    call = session()
    call.run_tool("add_item", {"item": "elote"})
    call.run_tool("read_back")
    call.run_tool("add_item", {"item": "chips and salsa"})
    assert call.stage == "taking"
    call.caller_said("Yes, that's right.")
    assert "changed after the read-back" in call.run_tool("confirm_order", {"customer_name": "Ana"})["error"]
    assert call.store.orders() == []


def test_staff_handoff_and_abandoned_calls():
    staffed = session()
    staffed.caller_said("It's for forty people on Friday, can I talk to someone?")
    staffed.run_tool("transfer_to_staff", {"reason": "catering for 40 people"})
    staffed.end()
    assert staffed.store.call(staffed.id)["outcome"] == "staff"
    hung_up = session()
    hung_up.run_tool("add_item", {"item": "elote"})
    hung_up.end()
    assert hung_up.store.call(hung_up.id)["outcome"] == "abandoned"


def test_menu_info_answers_from_the_menu_file():
    call = session()
    assert "verde is medium" in call.run_tool("menu_info", {"question": "which salsa is spicy"})["done"]
    assert "regular €3.25, large €4.25" in call.run_tool("menu_info", {"question": "how much is the horchata"})["done"]


def test_reply_timing_and_interruptions_are_recorded():
    clock = Clock()
    call = session(clock=clock)
    clock.t = 5.0
    turn = call.agent_said("Tres tacos al pastor y una horchata grande. ¿Le pongo algo más?")
    call.record_reply(total_ms=548, transcribe_ms=142, model_ms=219, tool_ms=22, audio_ms=165)
    clock.t = 8.0
    call.agent_interrupted(turn, silence_ms=160, spoken_text="Tres tacos al pastor y una horchata grande. ¿Le pongo")
    timeline = call.store.timeline(call.id)
    assert timeline["replies"][0]["total_ms"] == 548 and timeline["replies"][0]["at_ms"] == 5000
    assert timeline["interruptions"][0]["silence_ms"] == 160
    assert timeline["turns"][0]["interrupted"] == 1


def test_order_numbers_continue_after_a_restart(tmp_path):
    path = tmp_path / "orderline.db"
    first = session(Store(path))
    first.run_tool("add_item", {"item": "elote"})
    first.run_tool("read_back")
    first.caller_said("Yes, that's right.")
    first.run_tool("confirm_order", {"customer_name": "Rob"})
    second = session(Store(path))
    second.run_tool("add_item", {"item": "elote"})
    second.run_tool("read_back")
    second.caller_said("Yes, that's right.")
    assert "Order 1002" in second.run_tool("confirm_order", {"customer_name": "Lucía"})["say"]


def test_a_transfer_needs_the_caller_to_ask_for_one():
    call = session()
    call.caller_said("Maybe later, thanks.")
    assert "didn't ask for a person" in call.run_tool("transfer_to_staff", {"reason": "wants a person"})["error"]
    assert call.stage == "taking"
    call.caller_said("¿Puedo hablar con alguien sobre un banquete?", "es")
    assert "say" in call.run_tool("transfer_to_staff", {"reason": "banquete"})


def test_a_german_call_confirms_in_german_and_starts_in_german_by_default():
    call = CallSession(store=Store(":memory:"), menu=MENU, channel="browser", engine="scripted", now=lambda: NOON)
    assert call.language == "de" and call.greeting().startswith("Tres Molinos, hallo!")
    call.caller_said("Einmal Nachos mit Guacamole und eine große Horchata, bitte. Das war's.")
    call.run_tool("add_item", {"item": "Nachos mit Guacamole"})
    call.run_tool("add_item", {"item": "Horchata", "size": "groß"})
    assert call.run_tool("read_back")["say"].endswith("zusammen 10,75 Euro, abholbereit in etwa 20 Minuten. Stimmt das so?")
    call.caller_said("Yes, that's right.")
    said = call.run_tool("confirm_order", {"customer_name": "Lena"})["say"]
    assert said == "Danke, Lena. Ihre Bestellung 1001 ist um 13:05 Uhr abholbereit. Bis gleich!"
    assert "Geöffnet" in call.run_tool("menu_info", {"question": "Wie lange haben Sie heute offen?"})["done"]


def test_declining_the_recording_stops_it_and_keeps_the_order_going():
    stopped = []
    call = session()
    call.on_recording_declined.append(lambda: stopped.append(True))
    call.caller_said("Please don't record this.")
    assert "isn't being recorded" in call.run_tool("decline_recording")["say"]
    call.run_tool("decline_recording")
    assert stopped == [True] and not call.recording_allowed
    assert call.run_tool("add_item", {"item": "elote"})["done"]


def test_german_callers_can_ask_for_a_person():
    call = session(language="de")
    call.caller_said("Kann ich bitte mit jemandem wegen Catering sprechen?", "de")
    assert "zurück" in call.run_tool("transfer_to_staff", {"reason": "Catering"})["say"]


def test_code_reads_the_order_back_when_the_caller_is_done_and_the_model_did_not():
    call = session(language="de")
    call.caller_said("Zwei Hähnchen-Tacos, bitte.", "de")
    call.run_tool("add_item", {"item": "Hähnchen-Taco", "quantity": 2})
    assert call.read_back_if_done() is None
    call.caller_said("Nein danke, das war's.")
    said = call.read_back_if_done()
    assert said.startswith("Ich wiederhole: zwei Hähnchen-Tacos") and call.stage == "read_back"
    assert call.read_back_if_done() is None
    call.caller_said("Nope.")
    assert call.caller_done


def test_a_yes_is_not_accepted_as_the_pickup_name():
    call = session(language="de")
    call.run_tool("add_item", {"item": "Elote"})
    call.run_tool("read_back")
    assert "isn't a name" in call.run_tool("confirm_order", {"customer_name": "Ja, genau"})["error"]
    call.caller_said("Yes, that's right.")
    assert "Bestellung 1001" in call.run_tool("confirm_order", {"customer_name": "Lena"})["say"]


def test_code_writes_the_reply_for_a_batch_of_cart_changes():
    call = session(language="de")
    batch = [(name, call.run_tool(name, args)) for name, args in [
        ("add_item", {"item": "Hähnchen-Taco", "quantity": 2}), ("add_item", {"item": "Horchata", "size": "groß"})]]
    assert call.spoken_for(batch) == "Zwei Hähnchen-Tacos und eine große Horchata. Noch etwas?"
    call.set_language("en")
    batch = [(name, call.run_tool(name, args)) for name, args in [
        ("set_quantity", {"item": "chicken taco", "quantity": 3}),
        ("set_modifier", {"item": "chicken taco", "modifier": "no onion"})]]
    assert call.spoken_for(batch) == "Now three chicken tacos with no onion. Anything else?"
    batch = [(name, call.run_tool(name, args)) for name, args in [("add_item", {"item": "elote"}), ("read_back", {})]]
    assert call.spoken_for(batch).startswith("So that's three chicken tacos with no onion")


def test_the_model_answers_when_a_tool_refused_or_a_question_was_looked_up():
    call = session()
    assert call.spoken_for([("add_item", call.run_tool("add_item", {"item": "pizza"}))]) is None
    assert call.spoken_for([("menu_info", call.run_tool("menu_info", {"question": "salsa"}))]) is None
    assert call.spoken_for([("set_language", call.run_tool("set_language", {"language": "es"}))]) is None


def test_two_lines_of_the_same_dish_are_both_confirmed():
    call = session()
    batch = [(name, call.run_tool(name, args)) for name, args in [
        ("add_item", {"item": "al pastor taco", "quantity": 2}),
        ("add_item", {"item": "al pastor taco", "quantity": 2, "modifiers": ["no cilantro"]})]]
    assert call.spoken_for(batch) == ("Two al pastor tacos and two al pastor tacos with no cilantro. "
                                      "Anything else?")


def test_a_second_read_back_of_the_same_cart_points_the_model_to_confirm():
    call = session()
    call.caller_said("Two elotes, that's all.")
    call.run_tool("add_item", {"item": "elote", "quantity": 2})
    assert call.run_tool("read_back")["say"].startswith("So that's two elotes")
    call.caller_said("Yep, name's Jen.")
    assert "call confirm_order" in call.run_tool("read_back")["error"]
    assert call.run_tool("read_back", {"again": True})["say"].startswith("So that's two elotes")
    call.caller_said("Yes, that's right.")
    assert "Order 1001" in call.run_tool("confirm_order", {"customer_name": "Jen"})["say"]
