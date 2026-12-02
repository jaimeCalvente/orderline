"""Opening hours, holidays and pickup times: all computed by code from the restaurant's YAML.

The model never works out or invents a time. `Hours.quote(now, prep_minutes)` says whether an order can be taken right
now and, if so, the earliest pickup slot (now + preparation time, rounded up to the slot size, and not after closing).
If not, it gives the next opening and the earliest pickup then. The words to say are written here, in each language.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAY_NAMES = {
    "de": ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"),
    "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
    "es": ("el lunes", "el martes", "el miércoles", "el jueves", "el viernes", "el sábado", "el domingo"),
}

Interval = tuple[time, time]


@dataclass(frozen=True)
class DayException:
    """A date that differs from the weekly pattern: closed (no intervals) or short hours."""
    intervals: tuple[Interval, ...]
    names: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Quote:
    orderable: bool
    pickup: datetime | None = None          # the earliest pickup slot, when orderable
    reason: str | None = None               # "closed", "too_late" or "holiday" when not
    closes_at: datetime | None = None       # the end of the opening period the call is in, if any
    next_open: datetime | None = None
    next_pickup: datetime | None = None     # the earliest pickup after that opening
    holiday: dict[str, str] = field(default_factory=dict)   # today's closure name per language


def round_up(moment: datetime, slot_minutes: int) -> datetime:
    """The next slot boundary at or after `moment` (slots are on the clock: 12:00, 12:05, ...)."""
    moment = moment.replace(second=0, microsecond=0) + (timedelta(minutes=1) if moment.second or moment.microsecond else
                                                          timedelta())
    return moment + timedelta(minutes=(-moment.minute) % slot_minutes)


def parse_intervals(values) -> tuple[Interval, ...]:
    out = []
    for value in values or []:
        start, end = (time.fromisoformat(part.strip()) for part in str(value).split("-"))
        if end <= start:
            raise ValueError(f"opening hours {value!r}: closing must be after opening")
        out.append((start, end))
    return tuple(sorted(out))


@dataclass
class Hours:
    weekly: dict[int, tuple[Interval, ...]]
    exceptions: dict[date, DayException] = field(default_factory=dict)
    slot_minutes: int = 5

    @classmethod
    def from_yaml(cls, raw: dict) -> Hours:
        weekly = {i: parse_intervals((raw.get("weekly") or {}).get(name)) for i, name in enumerate(WEEKDAYS)}
        exceptions = {}
        for entry in raw.get("exceptions", []):
            day = entry["date"] if isinstance(entry["date"], date) else date.fromisoformat(str(entry["date"]))
            intervals = () if entry.get("closed") else parse_intervals(entry.get("hours"))
            exceptions[day] = DayException(intervals, dict(entry.get("name") or {}))
        return cls(weekly, exceptions, int(raw.get("slot_minutes", 5)))

    def intervals(self, day: date) -> tuple[Interval, ...]:
        if day in self.exceptions:
            return self.exceptions[day].intervals
        return self.weekly[day.weekday()]

    def _at(self, day: date, clock: time, tz) -> datetime:
        return datetime.combine(day, clock, tzinfo=tz)

    def is_open(self, moment: datetime) -> bool:
        return any(self._at(moment.date(), a, moment.tzinfo) <= moment < self._at(moment.date(), b, moment.tzinfo)
                   for a, b in self.intervals(moment.date()))

    def next_opening(self, moment: datetime) -> datetime | None:
        for offset in range(0, 15):
            day = moment.date() + timedelta(days=offset)
            for start, _ in self.intervals(day):
                opens = self._at(day, start, moment.tzinfo)
                if opens > moment:
                    return opens
        return None

    def quote(self, now: datetime, prep_minutes: int) -> Quote:
        earliest = round_up(now + timedelta(minutes=prep_minutes), self.slot_minutes)
        today = now.date()
        for start, end in self.intervals(today):
            opens, closes = self._at(today, start, now.tzinfo), self._at(today, end, now.tzinfo)
            if opens <= now < closes:
                if earliest <= closes:
                    return Quote(True, pickup=earliest, closes_at=closes)
                return self._closed("too_late", now, prep_minutes, closes_at=closes)
        exception = self.exceptions.get(today)
        reason = "holiday" if exception and not exception.intervals else "closed"
        return self._closed(reason, now, prep_minutes, holiday=exception.names if exception else {})

    def _closed(self, reason: str, now: datetime, prep_minutes: int, **extra) -> Quote:
        opens = self.next_opening(now)
        pickup = round_up(opens + timedelta(minutes=prep_minutes), self.slot_minutes) if opens else None
        return Quote(False, reason=reason, next_open=opens, next_pickup=pickup, **extra)


# ---- the words ------------------------------------------------------------------------------------------------------


def clock_text(moment: datetime, language: str) -> str:
    if language == "de":
        return f"{moment.hour}:{moment.minute:02d} Uhr"
    if language == "es":
        return f"las {moment.hour}:{moment.minute:02d}"
    return f"{moment.hour % 12 or 12}:{moment.minute:02d} {'pm' if moment.hour >= 12 else 'am'}"


def day_text(moment: datetime, now: datetime, language: str) -> str:
    gap = (moment.date() - now.date()).days
    if gap == 0:
        return {"de": "heute", "en": "today", "es": "hoy"}.get(language, "today")
    if gap == 1:
        return {"de": "morgen", "en": "tomorrow", "es": "mañana"}.get(language, "tomorrow")
    names = DAY_NAMES.get(language, DAY_NAMES["en"])
    name = names[moment.weekday()]
    return {"de": f"am {name}", "en": f"on {name}", "es": name}.get(language, f"on {name}")


def closed_message(quote: Quote, now: datetime, language: str) -> str:
    """What the agent says when it can't take the order now, written from the quote: never improvised."""
    language = language if language in DAY_NAMES else "en"
    if quote.next_open:
        when = f"{day_text(quote.next_open, now, language)} {clock_text(quote.next_open, language)}"
        pickup = clock_text(quote.next_pickup, language)
    else:
        when = pickup = ""
    holiday = quote.holiday.get(language) or quote.holiday.get("en")
    if language == "de":
        head = (f"Heute ist wegen {holiday} geschlossen." if quote.reason == "holiday" and holiday else
                "Für eine Abholung vor Ladenschluss ist es zu spät." if quote.reason == "too_late" else
                "Wir haben gerade geschlossen.")
        tail = (f" Wir öffnen wieder {when}; die früheste Abholung ist dann um {pickup}. Bitte rufen Sie dann noch einmal an."
                if when else " Bitte rufen Sie später noch einmal an.")
    elif language == "es":
        head = (f"Hoy estamos cerrados por {holiday}." if quote.reason == "holiday" and holiday else
                "Ya es demasiado tarde para un pedido para recoger antes del cierre." if quote.reason == "too_late" else
                "Ahora mismo estamos cerrados.")
        tail = (f" Abrimos de nuevo {when}; la primera recogida sería a {pickup}. Por favor, llame entonces."
                if when else " Por favor, llame más tarde.")
    else:
        head = (f"We're closed today for {holiday}." if quote.reason == "holiday" and holiday else
                "It's too late to order for pickup before we close." if quote.reason == "too_late" else
                "We're closed right now.")
        tail = (f" We open again {when}, and the earliest pickup then is {pickup}. Please call us then."
                if when else " Please call again later.")
    return head + tail
