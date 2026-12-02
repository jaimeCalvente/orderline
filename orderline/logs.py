"""Production logging: INFO level, and no phone numbers or caller names in a log line.

Logs live longer than the database's retention and are read by whoever runs the server, so they must not carry personal
data. Every line passes through `Redactor` before it is written: anything that looks like a phone number becomes
[phone], and the numbers and names the calls in progress have told us about become [phone] and [name]. Pipecat logs
through loguru and the rest of the app through the standard library; both are covered. Demo mode keeps the default
logging (its callers are fictional).
"""

from __future__ import annotations

import logging
import re
import sys
from collections import deque

PHONE = re.compile(r"(?<![\w.])(?:\+|%2[Bb])?\d[\d ()./-]{6,}\d")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
FORMAT = "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <7} | {name}:{function}:{line} - {message}"


class Redactor:
    def __init__(self, remembered: int = 500):
        self._names: deque[str] = deque(maxlen=remembered)
        self._numbers: deque[str] = deque(maxlen=remembered)

    def add_name(self, name: str | None) -> None:
        """A caller's name, once known: it is hidden wherever it shows up from now on."""
        for part in [name or "", *(name or "").split()]:
            if len(part.strip()) >= 3 and part.strip().lower() not in {n.lower() for n in self._names}:
                self._names.append(part.strip())

    def add_number(self, phone: str | None) -> None:
        if phone and len(phone) >= 5 and phone not in self._numbers:
            self._numbers.append(phone)

    def redact(self, text: str) -> str:
        for number in self._numbers:
            text = text.replace(number, "[phone]")
        text = PHONE.sub(lambda m: m.group(0) if DATE.fullmatch(m.group(0)) or sum(c.isdigit() for c in m.group(0)) < 8
                         else "[phone]", text)
        for name in self._names:
            text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "[name]", text, flags=re.IGNORECASE)
        return text


REDACTOR = Redactor()


def loguru_filter(record: dict) -> bool:
    """A loguru filter: rewrites the message (and any exception text is left to the formatter) and lets it through."""
    record["message"] = REDACTOR.redact(record["message"])
    return True


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = REDACTOR.redact(record.getMessage())
        record.args = None
        return True


def configure(settings, *, stream=None) -> None:
    """Switch the process to production logging; does nothing in demo mode."""
    if settings.demo:
        return
    stream = stream or sys.stderr
    level = getattr(logging, settings.log_level, logging.INFO)
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s - %(message)s"))
    handler.addFilter(RedactingFilter())
    root.addHandler(handler)
    root.setLevel(level)
    try:
        from loguru import logger
    except ImportError:   # the voice extra (Pipecat, loguru) isn't installed: nothing logs through loguru
        return
    logger.remove()
    logger.add(stream, level=settings.log_level, filter=loguru_filter, format=FORMAT, backtrace=False, diagnose=False)
