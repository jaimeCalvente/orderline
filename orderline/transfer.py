"""Handing a call to the restaurant's own phone, and the SMS ticket when nobody picks up.

Twilio's REST API replaces the TwiML of the live call: the media stream ends and the caller is dialled through to the
staff phone. If nobody answers (or the dial fails), the dial's action URL comes back to us and we send the staff an
SMS ticket with who called and what they wanted. Plain httpx against the REST API, so tests can mock the transport.
"""

from __future__ import annotations

import logging
import secrets
import time
from urllib.parse import urlencode
from xml.sax.saxutils import escape, quoteattr

import httpx

log = logging.getLogger("orderline.transfer")

SAY_LANGUAGES = {"de": "de-DE", "en": "en-US", "es": "es-ES"}
CONNECTING = {"de": "Einen Moment, ich verbinde Sie mit einem Mitarbeiter.",
              "en": "One moment, I'm connecting you with a member of staff.",
              "es": "Un momento, le paso con una persona del equipo."}
NOBODY = {"de": "Leider ist gerade niemand erreichbar. Wir haben Ihre Nachricht notiert und rufen Sie so schnell wie "
                "möglich zurück. Auf Wiederhören!",
          "en": "Sorry, nobody is available right now. We've noted your call and will call you back as soon as we can. "
                "Goodbye!",
          "es": "Lo sentimos, ahora mismo no hay nadie disponible. Hemos anotado su llamada y le devolveremos la "
                "llamada lo antes posible. ¡Hasta luego!"}
ANSWERED = {"completed", "answered"}
TICKET_TTL = 3600.0   # seconds a transfer ticket lives


def say(text: str, language: str) -> str:
    return f"<Say language={quoteattr(SAY_LANGUAGES.get(language, 'en-US'))}>{escape(text)}</Say>"


def response(*parts: str) -> str:
    return '<?xml version="1.0" encoding="UTF-8"?><Response>' + "".join(parts) + "</Response>"


class TwilioRest:
    """The two Twilio REST calls we need: update a live call's TwiML, and send an SMS."""

    def __init__(self, settings, http: httpx.AsyncClient | None = None):
        self.settings = settings
        self.http = http or httpx.AsyncClient(timeout=10)

    @property
    def configured(self) -> bool:
        return bool(self.settings.twilio_account_sid and self.settings.twilio_auth_token)

    async def _post(self, path: str, data: dict) -> None:
        s = self.settings
        url = f"{s.twilio_api_base.rstrip('/')}/2010-04-01/Accounts/{s.twilio_account_sid}/{path}"
        reply = await self.http.post(url, data=data, auth=(s.twilio_account_sid, s.twilio_auth_token))
        reply.raise_for_status()

    async def update_call(self, call_sid: str, twiml: str) -> None:
        await self._post(f"Calls/{call_sid}.json", {"Twiml": twiml})

    async def send_sms(self, to: str, body: str) -> None:
        await self._post("Messages.json", {"To": to, "From": self.settings.twilio_from, "Body": body})


class Transfers:
    def __init__(self, settings, store, events, rest: TwilioRest | None = None):
        self.settings, self.store, self.events = settings, store, events
        self.rest = rest or TwilioRest(settings)
        # Short-lived transfer tickets: what a dial's callback needs to know about a call that has no session. Only the
        # ticket's random id goes into the callback URL, so phone numbers never end up in Twilio or proxy logs.
        self._tickets: dict[str, dict] = {}

    def new_ticket(self, caller: str | None, why: str, language: str) -> str:
        now = time.monotonic()
        for old in [t for t, v in self._tickets.items() if v["expires"] < now]:
            del self._tickets[old]
        ticket_id = secrets.token_urlsafe(12)
        self._tickets[ticket_id] = {"caller": caller, "why": why, "language": language, "expires": now + TICKET_TTL}
        return ticket_id

    def ticket(self, ticket_id: str | None) -> dict | None:
        found = self._tickets.get(ticket_id or "")
        return found if found and found["expires"] >= time.monotonic() else None

    @property
    def available(self) -> bool:
        """A real transfer needs the staff phone, Twilio's credentials and the public URL for the dial's callback."""
        s = self.settings
        return bool(s.staff_phone and self.rest.configured and s.public_url)

    def dial_twiml(self, language: str, *, call_id: str | None = None, caller: str | None = None,
                   why: str | None = None, intro: str | None = None) -> str:
        """TwiML that says `intro` and dials the staff phone; the result comes back to /twilio/transfer-result, with
        the call (when there is a session for it) or a server-side ticket id (when there isn't one yet)."""
        s = self.settings
        query = urlencode({"call": call_id} if call_id else {"t": self.new_ticket(caller, why or "", language)})
        action = f"{s.public_url}/twilio/transfer-result?{query}"
        return response(
            say(intro, language) if intro else "",
            f'<Dial timeout={quoteattr(str(s.transfer_dial_timeout))} answerOnBridge="true" action={quoteattr(action)} '
            f'method="POST"><Number>{escape(s.staff_phone)}</Number></Dial>')

    async def start(self, session, apology: str | None = None) -> bool:
        """Move the live call to the staff phone. `apology` (when the agent failed) is said first by Twilio's own
        voice, so it works even if our speech stack is the thing that broke. False if the call could not be moved."""
        if not session.call_sid or not self.rest.configured:
            return False
        if not self.available:
            # No staff phone to dial: Twilio's voice still says the apology, then the call ends (never silence).
            if not apology:
                return False
            try:
                await self.rest.update_call(session.call_sid, response(say(apology, session.language), "<Hangup/>"))
            except httpx.HTTPError as problem:
                log.error("apology failed for %s: %s", session.id, type(problem).__name__)
                return False
            return True
        intro = apology or CONNECTING.get(session.language, CONNECTING["en"])
        try:
            await self.rest.update_call(session.call_sid, self.dial_twiml(session.language, call_id=session.id, intro=intro))
        except httpx.HTTPError as problem:
            log.error("transfer failed for %s: %s", session.id, type(problem).__name__)
            await self.sms_ticket(session.id, "transfer failed")
            return False
        self.store.add_turn(session.id, session.ms(), "system", "Call transferred to the restaurant's phone",
                            session.language)
        return True

    async def result(self, dial_status: str, *, call_id: str | None = None, ticket: str | None = None,
                     language: str = "en") -> str:
        """The dial's outcome: hang up if staff talked to the caller; otherwise tell the caller and send an SMS ticket."""
        row = self.store.call(call_id) if call_id else None
        known = self.ticket(ticket)
        caller, why = (known["caller"], known["why"]) if known else (None, None)
        language = row["language"] if row else (known["language"] if known else language)
        if dial_status in ANSWERED:
            return response("<Hangup/>")
        reason = f"{why + ': ' if why else ''}nobody answered ({dial_status or 'unknown'})"
        await self.sms_ticket(call_id, reason, caller=caller)
        return response(say(NOBODY.get(language, NOBODY["en"]), language), "<Hangup/>")

    def ticket_text(self, call_id: str | None, why: str, caller: str | None = None) -> str:
        row = (self.store.call(call_id) if call_id else None) or {}
        cart = row.get("cart") or {}
        lines = ", ".join(f"{line['quantity']}x {line['name']}" for line in cart.get("lines", []))
        parts = [f"Orderline: call needs a callback ({why}).",
                 f"Caller: {row.get('caller_name') or 'unknown'}, {row.get('phone') or caller or 'number withheld'}.",
                 f"Wanted: {row.get('staff_reason') or 'a person'}."]
        if lines:
            parts.append(f"Cart: {lines}.")
        return " ".join(parts)[:600]

    async def sms_ticket(self, call_id: str | None, why: str, caller: str | None = None) -> bool:
        s = self.settings
        target = s.staff_sms_to or s.staff_phone
        if not (target and s.twilio_from and self.rest.configured):
            log.warning("no SMS ticket for %s: %s", call_id, why)
            return False
        try:
            await self.rest.send_sms(target, self.ticket_text(call_id, why, caller))
        except httpx.HTTPError as problem:
            log.error("SMS ticket failed for %s: %s", call_id, type(problem).__name__)
            return False
        self.events.publish("sms_ticket", call_id=call_id, why=why)
        return True
