"""One phone call: its cart, what was said, every tool call and the timing of every reply.

Every engine (the self-hosted pipeline, OpenAI Realtime, the scripted demo) drives a call through this class, so the
rules and the measurements are the same whichever engine is answering.
"""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from .cart import Cart, CartError, spoken_confirmation
from .events import EventBus
from .hours import Quote, closed_message
from .identity import answer as identity_answer
from .identity import asks_who_it_is, without_identity_question
from .menu import Menu, normalise
from .prompt import LANGUAGE_NAMES
from .store import Store
from .tools import TOOL_NAMES
from .transfer import CONNECTING

# menu_info matches facts on the first four letters of each word ("opening" finds "Open"), plus a few synonyms.
STOPWORDS = {"what", "your", "with", "have", "does", "that", "this", "which", "when", "much", "many", "they", "there",
             "el", "los", "las", "que", "como", "para", "una", "uno", "the", "and", "you", "are", "how", "can", "del",
             "wie", "was", "ist", "sie", "der", "die", "das", "ihr", "habe", "gibt", "eine", "ein", "und", "auch"}
SYNONYMS = {"hour": "open", "late": "open", "clos": "open", "hora": "abri", "spic": "hot", "addr": "pick",
            "wher": "pick", "deli": "pick", "part": "cate", "peop": "cate", "offe": "geof", "lang": "geof",
            "wann": "geof", "schl": "geof", "adre": "abho", "lief": "abho", "pers": "cate", "leut": "cate"}

# A transfer to staff needs the caller's own words to ask for one (small models otherwise transfer callers who are
# only saying goodbye). Phrases are matched on normalised text, with spaces around each word.
STAFF_PHRASES = (" person ", " someone ", " somebody ", " human ", " staff ", " manager ", " owner ", " talk to ",
                 " speak to ", " catering ", " cater ", " complaint ", " complain ", " allerg", " persona ",
                 " alguien ", " encargad", " gerente ", " hablar con ", " queja ", " alergi", " banquete ",
                 " jemand", " mitarbeiter", " chef ", " sprechen", " beschwerde", " reklamation",
                 " allergi", " personal ", " inhaber")

# The caller saying they have finished ordering, in each language (matched on normalised text). Code, not the
# model, notices this, so the read-back always comes from the cart.
DONE_PHRASES = (" that all ", " that it ", " that everything ", " i m done ", " nothing else ", " that s all ",
                " that s it ", " that s everything ", " das war ", " das ist alle", " das wars ", " mehr nicht ",
                " sonst nicht", " nichts mehr ", " eso es todo ", " es todo ", " nada mas ", " eso seria todo ",
                " ya esta ")

# A bare "no" after "anything else?" also means done.
JUST_NO = {"no", "nope", "nein", "no thank", "no thank you", "nein danke", "no gracia", "no grax", "nah"}

# Words a small model sometimes passes as the pickup name ("Ja, genau" -> customer_name="Ja, genau").
NOT_A_NAME = {"ja", "genau", "yes", "yeah", "yep", "si", "correct", "correcto", "right", "ok", "okay", "passt",
              "stimmt", "bitte", "das", "ist", "richtig", "perfect", "perfecto", "sure", "claro", "it", "that", "s",
              "the", "name", "nombre", "auf", "den", "namen", "for", "para", "de", "a", "gast", "guest", "kunde",
              "customer", "cliente", "sie", "du", "usted", "you", "unknown"}

# Tool batches made only of these are answered by code: no second model pass, so the reply starts sooner and the
# read-back and confirmation are always word for word.
SPEAKABLE_TOOLS = {"add_item", "remove_item", "set_quantity", "set_size", "set_modifier", "read_back",
                   "confirm_order", "transfer_to_staff", "decline_recording", "set_language"}

STAGES = ("greeting", "taking", "read_back", "confirmed", "staff", "abandoned")

# What the phone network shows when the caller hides the number: no digits at all ("anonymous"), or the digits Twilio
# substitutes for the words ANONYMOUS, UNAVAILABLE, RESTRICTED, BLOCKED and PRIVATE on a phone keypad.
WITHHELD_NUMBERS = {"266696687", "86282452253", "7378742833", "2562533", "774283"}


def is_withheld(phone: str | None) -> bool:
    """True when a phone call came without a usable caller number (so staff can't call the caller back)."""
    if phone is None:
        return False
    digits = re.sub(r"\D", "", phone)
    return not digits or digits in WITHHELD_NUMBERS


@dataclass(frozen=True)
class CallLimits:
    """Abuse limits for one call (see Settings): how long it may last, how long it may be silent, how big an order the
    agent may confirm on its own."""
    max_call_seconds: int = 480
    idle_seconds: int = 20
    order_max_total: Decimal = Decimal("80")
    order_max_items: int = 15
    stage_timeouts: tuple[tuple[str, float], ...] = (("stt", 8.0), ("llm", 10.0), ("tts", 6.0))

    @classmethod
    def from_settings(cls, settings) -> CallLimits:
        return cls(settings.max_call_seconds, settings.idle_seconds, settings.order_max_total,
                   settings.order_max_items, (("stt", settings.stage_timeout_stt), ("llm", settings.stage_timeout_llm),
                                              ("tts", settings.stage_timeout_tts)))


# Said by Twilio's own voice when a call is moved to staff because the agent itself broke down.
APOLOGY = {"de": "Entschuldigung, bei uns ist gerade ein technisches Problem aufgetreten. Ich verbinde Sie mit einem "
                 "Mitarbeiter.",
           "en": "Sorry, we're having a technical problem. I'm connecting you with a member of staff.",
           "es": "Lo sentimos, tenemos un problema técnico. Le paso con una persona del equipo."}

TRANSFER_WAIT = 8.0   # seconds a transfer waits for the agent to finish speaking

# What the caller hears when staff can't be reached by phone right now (or no transfer is set up): a callback.
CALLBACK_SAY = {"de": "Gern. Jemand aus dem Team ruft Sie in ein paar Minuten unter dieser Nummer zurück.",
                "es": "De acuerdo. Una persona del equipo le llamará a este número en unos minutos.",
                "en": "Sure. A member of the team will call you back on this number in a few minutes."}

# The agent's fixed lines when a limit ends or interrupts a call.
IDLE_PROMPT = {"de": "Sind Sie noch da?", "en": "Are you still there?", "es": "¿Sigue ahí?"}
IDLE_GOODBYE = {"de": "Ich höre nichts mehr. Bitte rufen Sie gern noch einmal an. Auf Wiederhören!",
                "en": "I can't hear you any more. Please call again any time. Goodbye!",
                "es": "Ya no le oigo. Llámenos de nuevo cuando quiera. ¡Hasta luego!"}
MAX_LENGTH_GOODBYE = {"de": "Wir haben die maximale Gesprächsdauer erreicht. Bitte rufen Sie noch einmal an. Auf Wiederhören!",
                      "en": "We've reached the maximum length for one call. Please call again. Goodbye!",
                      "es": "Hemos llegado a la duración máxima de una llamada. Llame de nuevo, por favor. ¡Hasta luego!"}


def new_call_id() -> str:
    return "call_" + uuid.uuid4().hex[:12]


class CallSession:
    def __init__(self, *, store: Store, menu: Menu, events: EventBus | None = None, channel: str, engine: str,
                 phone: str | None = None, language: str | None = None, call_id: str | None = None, demo: bool = False,
                 clock: Callable[[], float] = time.monotonic, now: Callable[[], datetime] | None = None,
                 limits: CallLimits | None = None, enforce_hours: bool | None = None,
                 recording: bool = False):
        self.store, self.menu, self.events = store, menu, events or EventBus()
        self.limits = limits or CallLimits()
        # Simulated demo calls replay a lunch service on any day; real and test calls respect the opening hours.
        self.enforce_hours = (not demo) if enforce_hours is None else enforce_hours
        self.id = call_id or new_call_id()
        self.channel, self.engine, self.phone, self.demo = channel, engine, phone, demo
        language = language or menu.languages[0]
        self.language = language            # the language the agent speaks now
        self.languages: list[str] = []      # the languages the caller has spoken, in order
        self.recording_allowed = True
        self.recording = recording   # calls are recorded, so the greeting says so
        self.on_recording_declined: list[Callable[[], None]] = []
        self.on_language: list[Callable[[str], None]] = []   # e.g. switch the voice
        self.cart = Cart(menu)
        self.stage = "greeting"
        self.customer_name: str | None = None
        self.order: dict | None = None
        self.caller_words: list[str] = []
        self.caller_done = False   # the caller's last words said they have finished ordering
        self._utterances_at_read_back = -1   # how many caller utterances there were when the cart was last read back
        self.ended = False
        self._clock = clock
        self._started = clock()
        self._last_activity = self._started
        self._idle_prompted = False
        self.busy = False          # the agent is speaking (or the pipeline says it is working): not "idle"
        self.limit_hit: str | None = None   # "max_duration" or "idle" once a limit ended the call
        self.call_sid: str | None = None     # Twilio's id for the live call, needed to move it to the staff phone
        self.transfer_available = False      # a real transfer is configured (staff phone and Twilio credentials)
        self.transfer_pending: str | None = None   # why the call is to be handed to staff, until the pipeline does it
        self.transfer_apology: str | None = None   # said first when the agent itself failed
        self._transfer_asked = 0.0
        self._transfer_sent = False
        self._wait_stage: str | None = None   # the reply stage in progress: "stt", "llm" or "tts"
        self._wait_since = 0.0
        self._stt_stalls = 0                  # transcripts that never came, in a row
        self.failed_stage: str | None = None
        self._tz = ZoneInfo(menu.restaurant.timezone)
        self._now = now or (lambda: datetime.now(self._tz))
        self.store.create_call(self.id, channel=channel, engine=engine, phone=phone, language=language,
                               started_at=self._now().isoformat(timespec="milliseconds"), demo=demo)
        self._publish("call_started")

    # ---- clock and publishing ------------------------------------------------------------------------------------

    def ms(self) -> int:
        return round((self._clock() - self._started) * 1000)

    def snapshot(self) -> dict:
        return {
            "id": self.id, "phone": self.phone, "caller_name": self.customer_name, "channel": self.channel,
            "phone_withheld": self.channel == "twilio" and is_withheld(self.phone),
            "engine": self.engine, "language": self.language, "languages": self.languages, "stage": self.stage,
            "cart": self.cart.as_dict(), "elapsed_ms": self.ms(), "ended": self.ended,
            "order": self.order["number"] if self.order else None,
        }

    @property
    def spoken(self) -> list[str]:
        return self.languages or [self.language]

    def _publish(self, kind: str, **data) -> None:
        self.events.publish(kind, call=self.snapshot(), **data)

    def _save(self) -> None:
        self.store.update_call(self.id, stage=self.stage, language=self.language, languages=",".join(self.spoken),
                               cart=self.cart.as_dict(), caller_name=self.customer_name)

    # ---- what was said -------------------------------------------------------------------------------------------

    def greeting(self) -> str:
        """The restaurant's greeting; the recording notice is only spoken when this call is being recorded."""
        restaurant = self.menu.restaurant
        text = restaurant.greeting[self.language]
        notice = restaurant.recording_notice.get(self.language, "") if self.recording else ""
        if "{recording}" in text:
            return text.replace("{recording}", f" {notice}" if notice else "")
        return f"{text} {notice}".strip()

    def mark_activity(self) -> None:
        """Somebody spoke (or the caller started to): the call isn't idle."""
        self._last_activity = self._clock()

    def begin_wait(self, stage: str) -> None:
        """A reply stage started: speech recognition ("stt"), the model ("llm") or the voice ("tts")."""
        self._wait_stage, self._wait_since = stage, self._clock()

    @property
    def waiting_for(self) -> str | None:
        return self._wait_stage

    def end_wait(self, stage: str | None = None) -> None:
        """The stage delivered (a transcript, words, audio) or the caller spoke again."""
        if stage is None or stage == self._wait_stage:
            self._wait_stage = None

    def _stage_failed(self, stage: str) -> None:
        self.failed_stage = stage
        reason = f"Agent failure: {stage} gave no result in time"
        self.store.add_turn(self.id, self.ms(), "system", reason, self.language)
        self.store.update_call(self.id, staff_reason=reason)
        if self.stage != "confirmed":   # an order that was already confirmed stays an order
            self.stage = "staff"
        self._publish("staff", reason=reason)
        self.request_transfer(reason, APOLOGY.get(self.language, APOLOGY["en"]), immediately=True)

    def tick(self) -> tuple[str, str] | None:
        """Called about once a second while the call runs. Returns None, ("say", words) for the one idle prompt, or
        ("hangup", words) when the call has to end: the hard length limit, or silence that went on after the prompt."""
        if self.ended or self.limit_hit:
            return None
        now = self._clock()
        if now - self._started >= self.limits.max_call_seconds:
            return self._limit("max_duration", MAX_LENGTH_GOODBYE)
        if self._wait_stage and self.transfer_pending is None:
            limit = dict(self.limits.stage_timeouts)[self._wait_stage]
            if now - self._wait_since >= limit:
                stage, self._wait_stage = self._wait_stage, None
                if stage == "stt":
                    # Noise has no transcript, so one silent stall is nothing; two in a row means recognition is down.
                    self._stt_stalls += 1
                    if self._stt_stalls < 2:
                        return None
                self._stage_failed(stage)
        if self.transfer_pending is not None:
            # Hand over once the agent has finished its sentence (but never wait long for that).
            if not self._transfer_sent and (not self.busy or now - self._transfer_asked >= TRANSFER_WAIT):
                self._transfer_sent = True
                return "transfer", self.transfer_apology or ""
            return None
        if self.busy or self._wait_stage or now - self._last_activity < self.limits.idle_seconds:
            return None
        if self._idle_prompted:
            return self._limit("idle", IDLE_GOODBYE)
        self._idle_prompted = True
        self._last_activity = now
        return "say", IDLE_PROMPT.get(self.language, IDLE_PROMPT["en"])

    def request_transfer(self, reason: str, apology: str | None = None, *, immediately: bool = False) -> None:
        """The call is to go to the restaurant's phone; the pipeline's watchdog does it when the agent has stopped
        talking (at once when `immediately`: a broken agent has nothing left to finish saying)."""
        if self.transfer_pending is None:
            self.transfer_pending, self.transfer_apology = reason, apology
            self._transfer_asked = self._clock() - (TRANSFER_WAIT if immediately else 0)

    def callback_words(self) -> str:
        return CALLBACK_SAY.get(self.language, CALLBACK_SAY["en"])

    def _limit(self, reason: str, goodbye: dict[str, str]) -> tuple[str, str]:
        self.limit_hit = reason
        why = "maximum call length reached" if reason == "max_duration" else "no answer after the idle prompt"
        self.store.add_turn(self.id, self.ms(), "system", f"Call ended by the agent: {why}", self.language)
        return "hangup", goodbye.get(self.language, goodbye["en"])

    def caller_said(self, text: str, language: str | None = None) -> int:
        self.mark_activity()
        self._idle_prompted = False
        self._stt_stalls = 0   # recognition works: it delivered a transcript
        self.end_wait("stt")
        if language and language != self.language:
            self.set_language(language)
        if (language or self.language) not in self.languages:
            self.languages.append(language or self.language)
        if self.stage == "greeting":
            self.stage = "taking"
        self.caller_words.append(f" {normalise(text)} ")
        heard = self.caller_words[-1]
        self.caller_done = heard.strip() in JUST_NO or any(phrase in heard for phrase in DONE_PHRASES)
        turn = self.store.add_turn(self.id, self.ms(), "caller", text, language or self.language)
        self._publish("turn", role="caller", text=text)
        return turn

    def identity_answer(self) -> str | None:
        """The fixed, honest answer when the caller's last words ask whether they are talking to a person, a robot or
        an AI (written by code, in the call's language); None otherwise."""
        if self.caller_words and asks_who_it_is(self.caller_words[-1]):
            return identity_answer(self.language, self.menu.restaurant.name)
        return None

    def agent_said(self, text: str) -> int:
        turn = self.store.add_turn(self.id, self.ms(), "agent", text, self.language)
        self._publish("turn", role="agent", text=text)
        return turn

    def agent_interrupted(self, turn_id: int | None, silence_ms: float, spoken_text: str | None = None) -> None:
        """The caller talked over the agent; silence_ms is how long the agent's audio took to stop."""
        if turn_id is not None:
            self.store.mark_interrupted(turn_id, spoken_text)
        self.store.add_interruption(self.id, self.ms(), silence_ms)
        self._publish("interruption", silence_ms=silence_ms)

    def record_reply(self, *, total_ms: float, transcribe_ms: float | None = None, model_ms: float | None = None,
                     tool_ms: float | None = None, audio_ms: float | None = None) -> None:
        """One reply's timing: from the caller going quiet to the agent's first audio, and where the time went."""
        self.store.add_reply(self.id, self.ms(), total_ms=total_ms, transcribe_ms=transcribe_ms, model_ms=model_ms,
                             tool_ms=tool_ms, audio_ms=audio_ms, engine=self.engine,
                             at=self._now().isoformat(timespec="milliseconds"), demo=self.demo)
        self._publish("reply", total_ms=total_ms, transcribe_ms=transcribe_ms, model_ms=model_ms, tool_ms=tool_ms,
                      audio_ms=audio_ms)

    # ---- tools ---------------------------------------------------------------------------------------------------

    def run_tool(self, name: str, arguments: dict | None = None) -> dict:
        """Run one tool call from the model. Always returns a result the model can act on; never raises."""
        arguments = {k: v for k, v in (arguments or {}).items() if v is not None}
        started = time.perf_counter()
        at = self.ms()
        try:
            if name not in TOOL_NAMES:
                raise CartError(f"There is no tool called {name}.")
            result = getattr(self, f"_tool_{name}")(**arguments)
            ok = True
        except CartError as refused:
            result, ok = {"error": str(refused)}, False
        except TypeError as bad_arguments:
            result, ok = {"error": f"Wrong arguments for {name}: {bad_arguments}"}, False
        result["cart"] = self.cart.summary()
        duration = (time.perf_counter() - started) * 1000
        message = result.get("done") or result.get("say") or result.get("error") or ""
        self.store.add_tool_call(self.id, at, name, arguments, ok, message, duration)
        self._save()
        self._publish("tool", name=name, arguments=arguments, ok=ok, result=message)
        return result

    def read_back_if_done(self) -> str | None:
        """After the agent's turn: if the caller said they were done and the cart hasn't been read back, read it back
        here, from the cart, and return the sentence the agent must say. A safety net for small models that read the
        order back in their own words instead of calling read_back."""
        if self.caller_done and self.cart.lines and self.cart.stage == "taking" and self.stage == "taking":
            result = self.run_tool("read_back")
            return result.get("say")
        return None

    def _after_change(self, done: str) -> dict:
        if self.stage in ("greeting", "read_back"):
            self.stage = "taking"
        self._sync_held()
        return {"done": done, "change": self.cart.change_record()}

    def spoken_for(self, results: list[tuple[str, dict]]) -> str | None:
        """The reply for one batch of tool calls, written by code, or None when the model has to answer (a tool
        refused, a question was looked up, or nothing in the batch is speakable on its own)."""
        if not results or any(name not in SPEAKABLE_TOOLS or "error" in result for name, result in results):
            return None
        records = [result["change"] for _, result in results if result.get("change")]
        says = [result["say"] for _, result in results if result.get("say")]
        # A read-back already names every dish, so the changes before it aren't said twice.
        read_back = any(name == "read_back" for name, _ in results)
        changes = [] if read_back else self.cart.spoken_changes(records, self.language)
        if not changes and not says:
            return None
        return spoken_confirmation(changes, says, self.language)

    def pickup_quote(self) -> Quote | None:
        """Whether an order can be taken now and when it can be picked up; None when the menu has no opening hours."""
        hours = self.menu.restaurant.hours
        return hours.quote(self._now(), self.menu.restaurant.pickup_minutes) if hours else None

    def _closed_notice(self) -> str | None:
        """The refusal for an order out of hours, with the sentence the agent must say, written by code."""
        quote = self.pickup_quote() if self.enforce_hours else None
        if quote is None or quote.orderable:
            return None
        said = closed_message(quote, self._now(), self.language)
        return (f"The restaurant can't take an order now. Tell the caller exactly this, in their language: \"{said}\" "
                "Then say goodbye. Do not take the order and do not make up any time.")

    def _tool_add_item(self, item: str, quantity: int = 1, size: str | None = None,
                       modifiers: list[str] | None = None) -> dict:
        if notice := self._closed_notice():
            raise CartError(notice)
        self._guard_held()
        return self._after_change(self.cart.add_item(item, quantity, size, modifiers))

    def _tool_remove_item(self, item: str | None = None, line: int | None = None) -> dict:
        self._guard_held()
        return self._after_change(self.cart.remove_item(item, line))

    def _tool_set_quantity(self, quantity: int, item: str | None = None, line: int | None = None) -> dict:
        self._guard_held()
        return self._after_change(self.cart.set_quantity(quantity, item, line))

    def _tool_set_size(self, size: str, item: str | None = None, line: int | None = None) -> dict:
        self._guard_held()
        return self._after_change(self.cart.set_size(size, item, line))

    def _tool_set_modifier(self, modifier: str, on: bool = True, item: str | None = None,
                           line: int | None = None) -> dict:
        self._guard_held()
        return self._after_change(self.cart.set_modifier(modifier, on, item, line))

    def _tool_read_back(self, again: bool = False) -> dict:
        if self.cart.stage == "read_back" and self.caller_words and not again:
            # Small models sometimes answer "yes, it's for Jen" with a second read-back of the same cart.
            raise CartError("This exact cart was already read back. If the caller agreed, call confirm_order with "
                            "their name now; if they asked to hear it again, call read_back with again=true.")
        self._guard_held()
        say = self.cart.read_back(self.language)
        self._sync_held()
        self._utterances_at_read_back = len(self.caller_words)
        if self.stage != "staff":
            self.stage = "read_back"
        return {"say": say, "subtotal": str(self.cart.subtotal)}

    def _tool_confirm_order(self, customer_name: str) -> dict:
        name = " ".join(customer_name.split())[:60]
        if not name or set(normalise(name).split()) <= NOT_A_NAME or len(name.split()) > 4:
            raise CartError(f"'{name}' isn't a name. Ask the caller which name the order is for.")
        if self.stage == "staff" and self.order:   # already handed to staff for a callback
            raise CartError(self._callback_notice(self.order["number"]))
        if notice := self._closed_notice():   # the call ran past closing time
            raise CartError(notice)
        self.cart.check_read_back()
        if len(self.caller_words) <= self._utterances_at_read_back:
            # A yes can only be the caller's answer to the read-back: it has to come after it, in a new utterance.
            raise CartError("The caller hasn't answered the read-back yet. Say the read-back sentence, wait for the "
                            "caller's reply, and only then call confirm_order.")
        reason = self.cart.needs_staff(self.limits.order_max_total, self.limits.order_max_items, self.menu.money)
        if reason:
            self.cart.check_read_back()   # a held order is still an order the caller heard read back
            return self._hold_for_callback(name, reason)
        self.cart.confirm()
        self.customer_name = name
        quote = self.pickup_quote()   # the promised time always comes from the slot calculator, never from the model
        pickup = quote.pickup if quote and quote.pickup else self._now() + timedelta(
            minutes=self.menu.restaurant.pickup_minutes)
        order, created = self.store.create_order(
            call_id=self.id, idempotency_key=f"{self.id}:v{self.cart.version}", customer_name=name,
            phone=self.phone, language=self.language, cart=self.cart.as_dict(),
            read_back=self.cart.last_read_back, pickup_at=pickup.isoformat(timespec="minutes"),
            created_at=self._now().isoformat(timespec="milliseconds"), demo=self.demo,
        )
        self.order = order
        self.stage = "confirmed"
        if created:
            self.events.publish("order", order=order)
        clock = f"{pickup.hour}:{pickup.minute:02d}"
        number = order["number"]
        if self.language == "de":
            return {"say": f"Danke, {name}. Ihre Bestellung {number} ist um {clock} Uhr abholbereit. Bis gleich!"}
        if self.language == "es":
            return {"say": f"Listo, {name}. Su pedido {number} estará listo a las {clock}. ¡Gracias!"}
        hour = pickup.hour % 12 or 12
        when = f"{hour}:{pickup.minute:02d} {'pm' if pickup.hour >= 12 else 'am'}"
        return {"say": f"Thanks, {name}. Order {number} will be ready at {when}. See you soon!"}

    def _held_order(self) -> dict | None:
        return self.store.order(self.order["number"]) if self.stage == "staff" and self.order else None

    def _guard_held(self) -> None:
        held = self._held_order()
        if held and held["state"] != "callback":
            raise CartError("Staff already decided on this order, so it can't be changed here. Tell the caller a member "
                            "of the team will phone them.")

    def _sync_held(self) -> None:
        """The caller changed the cart after the order was held for a callback: the held order follows the cart, so
        staff always see what the caller wants now, not what they asked for first."""
        held = self._held_order()
        if held and held["state"] == "callback":
            self.order = self.store.update_held_order(held["number"], self.cart.as_dict(), self.cart.last_read_back)
            self.events.publish("order", order=self.order)

    def _callback_notice(self, number: int) -> str:
        if is_withheld(self.phone) and self.channel == "twilio":
            how = ("The caller's number is withheld, so staff cannot call back: tell the caller a member of the team "
                   "has to confirm this order, ask them to call again and ask for staff")
        else:
            how = "Staff will call the caller back on this number to confirm it: tell the caller that"
        return (f"Order not confirmed. It is over the automatic limit and was passed to staff as order {number} "
                f"(held, not in the kitchen). {how}, politely, then say goodbye. Do not say the order is confirmed "
                "and do not give a pickup time.")

    def _hold_for_callback(self, name: str, reason: str) -> dict:
        """An order over the limits is stored as a held order (state 'callback') for staff to phone about; it never
        reaches the kitchen on its own. The tool refuses, so the model can't announce a confirmation."""
        self.customer_name = name
        order, created = self.store.create_order(
            call_id=self.id, idempotency_key=f"{self.id}:v{self.cart.version}:callback", customer_name=name,
            phone=self.phone, language=self.language, cart=self.cart.as_dict(), read_back=self.cart.last_read_back,
            pickup_at=self._now().isoformat(timespec="minutes"), state="callback",
            created_at=self._now().isoformat(timespec="milliseconds"), demo=self.demo)
        self.order = order
        self.stage = "staff"
        self.store.update_call(self.id, staff_reason=f"Order needs a staff callback: {reason}"[:200])
        if created:
            self.events.publish("order", order=order)
        self._publish("staff", reason=reason)
        raise CartError(self._callback_notice(order["number"]))

    def _tool_menu_info(self, question: str) -> dict:
        words = {w[:4] for w in normalise(question).split() if len(w) > 2} - STOPWORDS
        words |= {SYNONYMS[w] for w in words if w in SYNONYMS}
        facts = [f for f in self.menu.restaurant.facts[self.language]
                 if words & {w[:4] for w in normalise(f).split() if len(w) > 2}]
        item = self.menu.find_item(question)
        if item:
            money = self.menu.money
            if item.sizes:
                price = ", ".join(f"{self.menu.size_name(s, self.language)} {money(p, self.language)}"
                                  for s, p in item.sizes.items())
            else:
                price = money(item.price, self.language)
            options = ", ".join(self.menu.modifiers[m].names[self.language] for m in item.modifiers) or "none"
            facts.insert(0, f"{item.names[self.language]}: {price}. Options: {options}.")
        quote = self.pickup_quote()
        if quote and {"open", "pick", "abri", "abho", "geof"} & words:
            facts.insert(0, self._hours_line(quote))
        if not facts:
            facts = [f"Menu: {self.menu.describe(self.language)}", *self.menu.restaurant.facts[self.language]]
        return {"done": "\n".join(facts)}

    def _hours_line(self, quote: Quote) -> str:
        """Right now: open or closed, and the pickup time we can promise (from the opening hours and the slot rules)."""
        if quote.orderable:
            from .hours import clock_text
            return (f"Right now we are open and an order placed now can be picked up at "
                    f"{clock_text(quote.pickup, self.language)}. Say exactly that time and no other.")
        return f"Right now: {closed_message(quote, self._now(), self.language)}"

    def _tool_set_language(self, language: str) -> dict:
        if language not in self.menu.restaurant.languages:
            raise CartError(f"This line takes orders in {', '.join(self.menu.restaurant.languages)} only.")
        self.set_language(language)
        return {"done": f"Language is now {language}. Reply in it."}

    def _tool_transfer_to_staff(self, reason: str) -> dict:
        # "Are you a person?" contains " person ": it is a question about the agent, not a request for staff.
        heard = without_identity_question(" ".join(self.caller_words[-2:]))
        if not any(phrase in heard for phrase in STAFF_PHRASES):
            raise CartError("The caller didn't ask for a person, catering, a complaint or an allergy question. If "
                            "they are leaving, say goodbye; otherwise carry on with the order.")
        self.stage = "staff"
        self.store.update_call(self.id, staff_reason=reason[:200])
        self._publish("staff", reason=reason)
        if self.transfer_available:   # the pipeline's watchdog dials the restaurant once this sentence is spoken
            self.request_transfer(reason)
            return {"say": CONNECTING.get(self.language, CONNECTING["en"])}
        return {"say": self.callback_words()}

    def _tool_decline_recording(self) -> dict:
        """The caller doesn't want the call recorded: stop and discard the recording, keep taking the order."""
        if self.recording_allowed:
            self.recording_allowed = False
            for stop in self.on_recording_declined:
                stop()
            self.store.update_call(self.id, recording=None)
            self.store.add_turn(self.id, self.ms(), "system", "Caller declined the recording", self.language)
        say = {"de": "In Ordnung, der Anruf wird nicht aufgezeichnet.", "es": "De acuerdo, la llamada no se graba.",
               "en": "Of course, this call isn't being recorded."}
        return {"say": say.get(self.language, say["en"])}

    # ---- language and the end of the call ------------------------------------------------------------------------

    def set_language(self, language: str) -> None:
        if language == self.language:
            return
        first = not self.caller_words
        self.language = language
        if self.caller_words and language not in self.languages:
            self.languages.append(language)
        name = LANGUAGE_NAMES.get(language, language)
        note = f"Caller answered in {name}" if first else f"Caller switched to {name}"
        self.store.add_turn(self.id, self.ms(), "system", note, language)
        for listener in self.on_language:
            listener(language)
        self._save()
        self._publish("language", language=language)

    def end(self) -> None:
        if self.ended:
            return
        self.ended = True
        if self.stage == "confirmed":
            outcome = "ordered"
        elif self.stage == "staff":
            outcome = "staff"
        else:
            outcome = self.stage = "abandoned"
        self.store.update_call(self.id, ended_at=self._now().isoformat(timespec="milliseconds"), outcome=outcome)
        self._save()
        self._publish("call_ended", outcome=outcome)
