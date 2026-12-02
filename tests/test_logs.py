import io
import logging

import pytest

from orderline import logs
from orderline.config import Settings
from orderline.logs import Redactor

from .test_session import session


@pytest.mark.parametrize("text", [
    "call from +4915112345678 started", "call from 0151 1234 5678 started", "call from +49 (30) 23125-562 started",
    "call from 004915112345678 started", "From=%2B4915112345678", "number: 030/23125562.", "+1 512 555 0143 rang",
])
def test_phone_numbers_in_any_format_are_hidden(text):
    redacted = Redactor().redact(text)
    assert "[phone]" in redacted and not any(c.isdigit() for c in redacted.replace("%2B", "")), redacted


def test_ordinary_numbers_dates_and_ids_are_not_mistaken_for_phone_numbers():
    text = "order 1001 total 31.25 at 2026-12-01T12:30:05 call_76e0b946af96 took 1465 ms 3 items"
    assert Redactor().redact(text) == text


def test_names_and_numbers_the_call_told_us_are_hidden_everywhere_after():
    redactor = Redactor()
    redactor.add_name("Marisol García")
    redactor.add_number("anonymous")
    said = redactor.redact("Order for Marisol García (garcía) from anonymous; MARISOL again, Marisolina is different")
    assert said == "Order for [name] ([name]) from [phone]; [name] again, Marisolina is different"
    assert redactor.redact("nothing personal here") == "nothing personal here"
    redactor.add_name("Al")                       # too short to hide: it would eat ordinary words
    assert redactor.redact("Al dente") == "Al dente"


def production(**overrides):
    return Settings(demo=False, log_level="INFO", **overrides)


def test_standard_logging_in_production_is_info_and_redacted(monkeypatch):
    monkeypatch.setattr(logs, "REDACTOR", Redactor())
    logs.REDACTOR.add_name("Lena")
    stream = io.StringIO()
    root = logging.getLogger()
    saved = list(root.handlers), root.level
    try:
        logs.configure(production(), stream=stream)
        log = logging.getLogger("orderline.test")
        log.info("order for Lena from +4915112345678 ready")
        log.info("%s called from %s", "Lena", "0151 12345678")
        log.debug("debug lines never appear: +4915112345678")
        log.warning("see %d", 42)
    finally:
        root.handlers[:] = saved[0]
        root.setLevel(saved[1])
    out = stream.getvalue()
    assert "order for [name] from [phone] ready" in out and "[name] called from [phone]" in out and "see 42" in out
    assert "Lena" not in out and "4915112345678" not in out and "debug lines" not in out


def test_loguru_in_production_is_info_and_redacted(monkeypatch):
    loguru = pytest.importorskip("loguru")
    monkeypatch.setattr(logs, "REDACTOR", Redactor())
    logs.REDACTOR.add_name("Lena")
    stream = io.StringIO()
    root_saved = list(logging.getLogger().handlers)
    try:
        logs.configure(production(), stream=stream)
        loguru.logger.info("Transcription from +4915112345678: Lena wants tacos")
        loguru.logger.debug("debug is not written")
        loguru.logger.warning("two numbers 030 23125 562 and 0049 151 1234567")
    finally:
        loguru.logger.remove()
        logging.getLogger().handlers[:] = root_saved
    out = stream.getvalue()
    assert "Transcription from [phone]: [name] wants tacos" in out and "two numbers [phone] and [phone]" in out
    assert "debug is not written" not in out and "4915112345678" not in out and "Lena" not in out


def test_demo_mode_keeps_its_default_logging():
    before = list(logging.getLogger().handlers)
    logs.configure(Settings(demo=True), stream=io.StringIO())
    assert list(logging.getLogger().handlers) == before


def test_a_call_registers_its_number_and_the_name_it_confirms(monkeypatch):
    monkeypatch.setattr("orderline.session.REDACTOR", logs.REDACTOR.__class__())
    from orderline import session as session_module

    call = session()
    assert "+493023125043" in session_module.REDACTOR._numbers
    call.caller_said("One elote, that's all.")
    call.run_tool("add_item", {"item": "elote"})
    call.run_tool("read_back")
    call.caller_said("Yes, for Tomasz.")
    call.run_tool("confirm_order", {"customer_name": "Tomasz"})
    assert session_module.REDACTOR.redact("Tomasz picked up, +493023125043") == "[name] picked up, [phone]"


def test_the_production_entry_point_configures_the_logging():
    from pathlib import Path

    source = (Path(__file__).resolve().parent.parent / "orderline" / "app.py").read_text(encoding="utf-8")
    assert "logs.configure(settings)" in source
    assert Settings().log_level == "INFO"
