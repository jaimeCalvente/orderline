from .test_session import session


def cart_read_back():
    call = session()
    call.caller_said("One elote, that's all.")
    call.run_tool("add_item", {"item": "elote"})
    assert "say" in call.run_tool("read_back")
    return call


def test_confirm_in_the_same_turn_as_the_read_back_is_refused():
    call = cart_read_back()
    refused = call.run_tool("confirm_order", {"customer_name": "Tom"})
    assert "hasn't answered the read-back" in refused["error"]
    assert call.store.orders() == [] and call.stage == "read_back" and not call.cart.confirmed


def test_confirm_works_after_the_caller_answered():
    call = cart_read_back()
    call.run_tool("confirm_order", {"customer_name": "Tom"})
    call.caller_said("Yes, it's for Tom.")
    assert "Order 1001" in call.run_tool("confirm_order", {"customer_name": "Tom"})["say"]


def test_a_new_read_back_needs_a_new_answer():
    call = cart_read_back()
    call.caller_said("Yes.")
    call.run_tool("read_back", {"again": True})
    assert "error" in call.run_tool("confirm_order", {"customer_name": "Tom"})
    call.caller_said("Yes, that's right.")
    assert "say" in call.run_tool("confirm_order", {"customer_name": "Tom"})


def test_a_change_after_the_answer_needs_a_new_read_back_and_a_new_yes():
    call = cart_read_back()
    call.caller_said("Yes. Oh, and one more elote.")
    call.run_tool("add_item", {"item": "elote"})
    assert "changed after the read-back" in call.run_tool("confirm_order", {"customer_name": "Tom"})["error"]
    call.run_tool("read_back")
    assert "hasn't answered" in call.run_tool("confirm_order", {"customer_name": "Tom"})["error"]


def test_the_code_made_read_back_counts_too():
    call = session()
    call.caller_said("One elote, that's all.")
    call.run_tool("add_item", {"item": "elote"})
    assert call.read_back_if_done()          # the safety net reads the cart back after the agent's turn
    assert "hasn't answered" in call.run_tool("confirm_order", {"customer_name": "Tom"})["error"]
