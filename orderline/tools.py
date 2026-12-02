"""The tools the voice model may call, as JSON schemas shared by every engine (Ollama, OpenAI Realtime, Pipecat)."""

from __future__ import annotations

ITEM = {"type": "string", "description": "The menu item as the caller said it, e.g. 'al pastor taco' or 'horchata'."}
LINE = {"type": "integer", "description": "Cart line number, only when two lines have the same item."}

TOOLS: list[dict] = [
    {
        "name": "add_item",
        "description": "Add an item to the cart. Call once per distinct item the caller orders.",
        "parameters": {
            "type": "object",
            "properties": {
                "item": ITEM,
                "quantity": {"type": "integer", "minimum": 1, "maximum": 20, "default": 1},
                "size": {"type": "string", "description": "Drinks only: regular or large."},
                "modifiers": {"type": "array", "items": {"type": "string"},
                              "description": "Changes the caller asked for, e.g. ['no onion', 'add guacamole']."},
            },
            "required": ["item"],
        },
    },
    {
        "name": "remove_item",
        "description": "Remove a whole line from the cart.",
        "parameters": {"type": "object", "properties": {"item": ITEM, "line": LINE}},
    },
    {
        "name": "set_quantity",
        "description": "Change how many of a cart line the caller wants (the new total, not the difference).",
        "parameters": {
            "type": "object",
            "properties": {"quantity": {"type": "integer", "minimum": 1, "maximum": 20}, "item": ITEM, "line": LINE},
            "required": ["quantity"],
        },
    },
    {
        "name": "set_size",
        "description": "Change the size of a drink already in the cart.",
        "parameters": {
            "type": "object",
            "properties": {"size": {"type": "string", "description": "regular or large"}, "item": ITEM, "line": LINE},
            "required": ["size"],
        },
    },
    {
        "name": "set_modifier",
        "description": "Add or remove one change on a cart line, e.g. 'no onion' or 'add cheese'.",
        "parameters": {
            "type": "object",
            "properties": {
                "modifier": {"type": "string"},
                "on": {"type": "boolean", "default": True, "description": "false to take the change off again."},
                "item": ITEM,
                "line": LINE,
            },
            "required": ["modifier"],
        },
    },
    {
        "name": "read_back",
        "description": "When the caller has finished ordering: returns the exact sentence to read back. Say it word "
                       "for word, then wait for a yes.",
        "parameters": {"type": "object", "properties": {
            "again": {"type": "boolean", "description": "Only if the caller asked to hear the same order again."}}},
    },
    {
        "name": "confirm_order",
        "description": "Only after the caller said yes to the read-back, in a later turn than read_back (never in the "
                       "same turn). Sends the order to the kitchen once. Very "
                       "large orders are refused: staff must call the caller back; say so, then say goodbye.",
        "parameters": {
            "type": "object",
            "properties": {"customer_name": {"type": "string", "description": "Name for the pickup."}},
            "required": ["customer_name"],
        },
    },
    {
        "name": "menu_info",
        "description": "Look up prices, options, salsas, opening hours or pickup details before answering a question.",
        "parameters": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]},
    },
    {
        "name": "set_language",
        "description": "The caller switched language. Reply in that language from now on.",
        "parameters": {"type": "object", "properties": {"language": {"type": "string", "enum": ["de", "en", "es"]}},
                       "required": ["language"]},
    },
    {
        "name": "decline_recording",
        "description": "The caller doesn't want the call recorded. Stops the recording; then carry on with the order.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "transfer_to_staff",
        "description": "Only when the caller explicitly asks to talk to a person, or wants catering, has a "
                       "complaint or an allergy question menu_info can't answer. Never when the caller is just "
                       "leaving or undecided: then say goodbye instead.",
        "parameters": {"type": "object", "properties": {"reason": {"type": "string"}}, "required": ["reason"]},
    },
]

TOOL_NAMES = {tool["name"] for tool in TOOLS}


def openai_tools() -> list[dict]:
    """Chat Completions / Ollama format."""
    return [{"type": "function", "function": tool} for tool in TOOLS]


def realtime_tools() -> list[dict]:
    """OpenAI Realtime session format."""
    return [{"type": "function", **tool} for tool in TOOLS]
