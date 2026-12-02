"""Call endpoints: the browser test call, and Twilio's webhook and media stream.

Always installed. Without the voice extra, /api/voice says so and the call endpoints refuse; nothing here imports
Pipecat until a call starts.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import hmac
import importlib.util
import inspect
import json
import time
from xml.sax.saxutils import quoteattr

import httpx
from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import Response

from ..session import CallLimits, CallSession
from ..transfer import Transfers


def voice_available(settings, languages: list[str] | tuple[str, ...] = ("en",)) -> dict:
    missing = [name for name in ("pipecat", "faster_whisper", "kokoro_onnx") if importlib.util.find_spec(name) is None]
    if missing:
        return {"available": False, "reason": f"Missing packages: {', '.join(missing)}. Run uv sync --extra voice."}
    if settings.engine == "realtime":
        if not settings.openai_api_key:
            return {"available": False, "reason": "ORDERLINE_ENGINE=realtime needs OPENAI_API_KEY."}
        return {"available": True, "engine": "realtime", "paid": True}
    from .models import missing, piper_server_command

    german = "de" in languages
    gaps = missing(settings.whisper_model, settings.piper_voice if german else None)
    if gaps:
        return {"available": False, "reason": "Speech models not downloaded yet: " + "; ".join(gaps)
                + ". Fetch them with: uv run python -m orderline.voice.models --download"}
    if german:
        origin = settings.piper_url.split("/", 3)
        try:
            httpx.get("/".join(origin[:3]) + "/", timeout=2)
        except httpx.HTTPError:
            return {"available": False, "reason": "The German voice server (Piper) isn't running. Start it with: "
                                                  + " ".join(piper_server_command(settings.piper_voice))}
    try:
        tags = httpx.get(f"{settings.ollama_url.rstrip('/')}/api/tags", timeout=2).json()
    except (httpx.HTTPError, ValueError):
        return {"available": False, "reason": f"Ollama isn't answering at {settings.ollama_url}."}
    models = {m.get("name") for m in tags.get("models", [])}
    if settings.ollama_model not in models:
        return {"available": False, "reason": f"Ollama has no model {settings.ollama_model}. Run: ollama pull "
                                              f"{settings.ollama_model}"}
    return {"available": True, "engine": "local", "paid": False, "model": settings.ollama_model,
            "whisper": settings.whisper_model}


def twilio_signature(auth_token: str, url: str, params: dict[str, str]) -> str:
    """Twilio's request signature: HMAC-SHA1 over the URL followed by the sorted POST parameters, base64-encoded."""
    payload = url + "".join(f"{key}{params[key]}" for key in sorted(params))
    digest = hmac.new(auth_token.encode(), payload.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


# ---- who may open the media stream (M2) ------------------------------------------------------------------------------
# The TwiML that answers a call hands Twilio a short-lived token as a <Parameter>; Twilio returns it in the stream's
# "start" message. The token is an HMAC over the call's SID and an expiry, so it can't be made without the server's
# secret, can't be used for another call, and runs out after stream_token_ttl seconds. It is also single-use.


def _stream_key(settings) -> bytes | None:
    secret = settings.stream_secret or settings.twilio_auth_token
    return hmac.new(secret.encode(), b"orderline-stream-v1", hashlib.sha256).digest() if secret else None


def stream_token(settings, call_sid: str, *, now: float | None = None) -> str:
    expires = int((time.time() if now is None else now) + settings.stream_token_ttl)
    key = _stream_key(settings)
    mac = hmac.new(key, f"{call_sid}.{expires}".encode(), hashlib.sha256).hexdigest()
    return f"{expires}.{mac}"


def valid_stream_token(settings, token: object, call_sid: object, *, now: float | None = None) -> bool:
    key = _stream_key(settings)
    if key is None or not isinstance(token, str) or not isinstance(call_sid, str) or not call_sid:
        return False
    expires, _, mac = token.partition(".")
    if not expires.isdigit() or int(expires) < (time.time() if now is None else now):
        return False
    expected = hmac.new(key, f"{call_sid}.{expires}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, mac)


def valid_upgrade_signature(settings, header: str | None) -> bool:
    """Twilio signs the WebSocket upgrade like a webhook: its signature over the stream URL (no POST parameters)."""
    if not settings.twilio_auth_token or not settings.public_url or not header:
        return False
    wss = settings.public_url.replace("https://", "wss://", 1) + "/twilio/stream"
    return any(hmac.compare_digest(twilio_signature(settings.twilio_auth_token, url, {}), header)
               for url in (wss, settings.public_url + "/twilio/stream"))


START_TIMEOUT = 10.0   # seconds Twilio has to send its 'start' message


async def read_start(websocket: WebSocket, *, timeout: float | None = None) -> dict | None:
    """Twilio's first messages are 'connected' and 'start'; the start message carries the call and our parameters."""
    try:
        async with asyncio.timeout(timeout or START_TIMEOUT):
            for _ in range(4):
                message = json.loads(await websocket.receive_text())
                if isinstance(message, dict) and message.get("event") == "start":
                    return message.get("start") or {}
    except (TimeoutError, ValueError, KeyError):
        pass
    return None


def make_twilio_serializer(stream_sid: str, call_sid: str):
    from pipecat.serializers.twilio import TwilioFrameSerializer

    return TwilioFrameSerializer(stream_sid=stream_sid, call_sid=call_sid,
                                 params=TwilioFrameSerializer.InputParams(auto_hang_up=False))


# Twilio's language codes for the one <Say> an overflow caller hears.
SAY_LANGUAGES = {"de": "de-DE", "en": "en-US", "es": "es-ES"}
BUSY_MESSAGE = {
    "de": "Entschuldigung, wir haben gerade sehr viele Anrufe. Bitte rufen Sie in ein paar Minuten noch einmal an.",
    "en": "Sorry, all our lines are busy right now. Please call again in a few minutes.",
    "es": "Lo sentimos, todas nuestras líneas están ocupadas. Por favor, llame de nuevo en unos minutos.",
}


BUSY_TRANSFER = {
    "de": "Entschuldigung, gerade sind alle unsere Leitungen belegt. Ich verbinde Sie mit einem Mitarbeiter.",
    "en": "Sorry, all our assistants are busy right now. I'm connecting you with a member of staff.",
    "es": "Lo sentimos, todas nuestras líneas están ocupadas. Le paso con una persona del equipo.",
}


def busy_twiml(language: str) -> str:
    """Without a staff phone to dial: a short message and a clean hang-up."""
    text = BUSY_MESSAGE.get(language, BUSY_MESSAGE["en"])
    return ('<?xml version="1.0" encoding="UTF-8"?><Response>'
            f"<Say language={quoteattr(SAY_LANGUAGES.get(language, 'en-US'))}>{text}</Say><Hangup/></Response>")


UNAVAILABLE = {
    "de": "Entschuldigung, unser Bestellassistent ist gerade nicht erreichbar. Bitte rufen Sie in ein paar Minuten noch "
          "einmal an.",
    "en": "Sorry, our ordering assistant isn't available right now. Please call again in a few minutes.",
    "es": "Lo sentimos, nuestro asistente de pedidos no está disponible ahora mismo. Por favor, llame de nuevo en unos "
          "minutos.",
}
UNAVAILABLE_TRANSFER = {
    "de": "Entschuldigung, unser Bestellassistent ist gerade nicht erreichbar. Ich verbinde Sie mit einem Mitarbeiter.",
    "en": "Sorry, our ordering assistant isn't available right now. I'm connecting you with a member of staff.",
    "es": "Lo sentimos, nuestro asistente de pedidos no está disponible. Le paso con una persona del equipo.",
}


def install_voice_routes(app: FastAPI) -> None:
    settings = app.state.settings
    pending: dict[str, float] = {}   # call SIDs answered with a stream but not yet connected, with their deadline
    used_tokens: dict[str, float] = {}
    transfers = app.state.transfers = Transfers(settings, app.state.store, app.state.events)
    health = {"ok_until": 0.0}

    async def default_health_check() -> bool:
        """Is the agent able to answer this call? The voice stack as voice_available sees it (models, Ollama, Piper),
        within health_timeout; a healthy answer is reused for health_cache_seconds."""
        if time.monotonic() < health["ok_until"]:
            return True
        try:
            status = await asyncio.wait_for(asyncio.to_thread(voice_available, settings, app.state.menu.languages),
                                            settings.health_timeout)
        except (TimeoutError, Exception):
            return False
        if status["available"]:
            health["ok_until"] = time.monotonic() + settings.health_cache_seconds
        return bool(status["available"])

    app.state.health_check = default_health_check

    async def agent_is_healthy() -> bool:
        try:
            result = app.state.health_check()
            return bool(await result if inspect.isawaitable(result) else result)
        except Exception:
            return False

    def unavailable_twiml(caller: str | None, why: str) -> str:
        """The agent can't take this call: ring the restaurant instead, or say sorry and hang up. Never silence."""
        language = app.state.menu.languages[0]
        if transfers.available:
            return transfers.dial_twiml(language, caller=caller, why=why,
                                        intro=UNAVAILABLE_TRANSFER.get(language, UNAVAILABLE_TRANSFER["en"]))
        text = UNAVAILABLE.get(language, UNAVAILABLE["en"])
        return ('<?xml version="1.0" encoding="UTF-8"?><Response>'
                f"<Say language={quoteattr(SAY_LANGUAGES.get(language, 'en-US'))}>{text}</Say><Hangup/></Response>")

    def calls_in_progress() -> int:
        now = time.monotonic()
        for sid in [sid for sid, deadline in pending.items() if deadline < now]:
            del pending[sid]
        return len(app.state.live) + len(pending)

    def new_session(channel: str, phone: str | None, call_sid: str | None = None) -> CallSession:
        session = CallSession(store=app.state.store, menu=app.state.menu, events=app.state.events, channel=channel,
                              engine=settings.engine, phone=phone, now=app.state.now,
                              limits=CallLimits.from_settings(settings))
        session.call_sid = call_sid
        session.transfer_available = channel == "twilio" and transfers.available
        return session

    @app.get("/api/voice")
    def api_voice():
        return voice_available(settings, app.state.menu.languages)

    @app.websocket("/ws/test-call")
    async def test_call(websocket: WebSocket):
        status = voice_available(settings, app.state.menu.languages)
        await websocket.accept()
        if len(app.state.live) >= settings.max_concurrent_calls:
            await websocket.close(code=1013, reason="All call lines are busy")
            return
        if not status["available"]:
            await websocket.close(code=1011, reason=status["reason"][:120])
            return
        from .pipeline import run_call
        from .serializer import BROWSER_IN_RATE, BROWSER_OUT_RATE, BrowserPCMSerializer

        session = new_session("browser", None)
        await websocket.send_json({"type": "call", "id": session.id})
        await run_call(websocket, session=session, settings=settings, serializer=BrowserPCMSerializer(),
                       in_rate=BROWSER_IN_RATE, out_rate=BROWSER_OUT_RATE, live=app.state.live)

    @app.post("/twilio/voice")
    async def twilio_voice(request: Request):
        """Twilio calls this when the restaurant's number rings; the answer connects the call to the media stream."""
        if not settings.twilio_auth_token or not settings.public_url:
            raise HTTPException(503, "Set TWILIO_AUTH_TOKEN and ORDERLINE_PUBLIC_URL to take phone calls.")
        form = {k: str(v) for k, v in (await request.form()).items()}
        expected = twilio_signature(settings.twilio_auth_token, f"{settings.public_url}/twilio/voice", form)
        if not hmac.compare_digest(expected, request.headers.get("X-Twilio-Signature", "")):
            raise HTTPException(403, "Bad Twilio signature")
        call_sid = form.get("CallSid", "")
        if calls_in_progress() >= settings.max_concurrent_calls:
            language = app.state.menu.languages[0]
            if transfers.available:   # extra callers are put through to the restaurant's own phone
                twiml = transfers.dial_twiml(language, caller=form.get("From"), why="all lines busy",
                                             intro=BUSY_TRANSFER.get(language, BUSY_TRANSFER["en"]))
            else:
                twiml = busy_twiml(language)
            return Response(twiml, media_type="application/xml")
        if not await agent_is_healthy():
            return Response(unavailable_twiml(form.get("From"), "agent unavailable"), media_type="application/xml")
        pending[call_sid] = time.monotonic() + settings.stream_token_ttl
        stream = settings.public_url.replace("https://", "wss://", 1) + "/twilio/stream"
        caller = form.get("From", "")
        twiml = (
            '<?xml version="1.0" encoding="UTF-8"?><Response><Connect>'
            f"<Stream url={quoteattr(stream)}><Parameter name=\"from\" value={quoteattr(caller)}/>"
            f"<Parameter name=\"token\" value={quoteattr(stream_token(settings, call_sid))}/></Stream>"
            "</Connect></Response>"
        )
        return Response(twiml, media_type="application/xml")

    @app.post("/twilio/fallback")
    async def twilio_fallback(request: Request):
        """Twilio's fallback URL: it asks here when /twilio/voice failed or timed out. The caller gets the restaurant."""
        if not settings.twilio_auth_token or not settings.public_url:
            raise HTTPException(503, "Set TWILIO_AUTH_TOKEN and ORDERLINE_PUBLIC_URL to take phone calls.")
        form = {k: str(v) for k, v in (await request.form()).items()}
        expected = twilio_signature(settings.twilio_auth_token, f"{settings.public_url}/twilio/fallback", form)
        if not hmac.compare_digest(expected, request.headers.get("X-Twilio-Signature", "")):
            raise HTTPException(403, "Bad Twilio signature")
        return Response(unavailable_twiml(form.get("From"), "voice webhook failed"), media_type="application/xml")

    @app.post("/twilio/transfer-result")
    async def twilio_transfer_result(request: Request):
        """Twilio calls this when the dial to the staff phone ends: hang up if staff answered, else SMS ticket."""
        if not settings.twilio_auth_token or not settings.public_url:
            raise HTTPException(503, "Set TWILIO_AUTH_TOKEN and ORDERLINE_PUBLIC_URL to take phone calls.")
        form = {k: str(v) for k, v in (await request.form()).items()}
        url = f"{settings.public_url}{request.url.path}" + (f"?{request.url.query}" if request.url.query else "")
        expected = twilio_signature(settings.twilio_auth_token, url, form)
        if not hmac.compare_digest(expected, request.headers.get("X-Twilio-Signature", "")):
            raise HTTPException(403, "Bad Twilio signature")
        query = request.query_params
        twiml = await transfers.result(form.get("DialCallStatus", ""), call_id=query.get("call"),
                                       caller=query.get("from"), why=query.get("why"),
                                       language=query.get("lang") or app.state.menu.languages[0])
        return Response(twiml, media_type="application/xml")

    @app.websocket("/twilio/stream")
    async def twilio_stream(websocket: WebSocket):
        """Twilio's bidirectional media stream: 8 kHz mu-law audio both ways, 'clear' on interruptions."""
        # 1. Before the upgrade is accepted: only Twilio can sign this request.
        if not settings.twilio_auth_token or not settings.public_url or (
                settings.stream_require_signature
                and not valid_upgrade_signature(settings, websocket.headers.get("x-twilio-signature"))):
            await websocket.close(code=1008)
            return
        await websocket.accept()
        # 2. Before any audio is read: the token our own TwiML put in the stream's parameters, for this very call.
        start = await read_start(websocket)
        parameters = (start or {}).get("customParameters") or {}
        token = parameters.get("token")
        call_sid = (start or {}).get("callSid")
        now = time.time()
        for old in [t for t, expires in used_tokens.items() if expires < now]:
            del used_tokens[old]
        if not start or not valid_stream_token(settings, token, call_sid) or token in used_tokens:
            await websocket.close(code=1008)
            return
        used_tokens[token] = now + settings.stream_token_ttl
        pending.pop(call_sid, None)
        status = voice_available(settings, app.state.menu.languages)
        if not status["available"]:
            await websocket.close(code=1011)
            return
        from .pipeline import run_call

        serializer = make_twilio_serializer(start.get("streamSid", ""), call_sid)
        session = new_session("twilio", parameters.get("from") or None, call_sid)
        await run_call(websocket, session=session, settings=settings, serializer=serializer, in_rate=8000,
                       out_rate=8000, live=app.state.live, transfer=transfers.start)
        with contextlib.suppress(RuntimeError):   # normally the pipeline's transport has closed it already
            await websocket.close()
