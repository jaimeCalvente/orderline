"""Call endpoints: the browser test call, and Twilio's webhook and media stream.

Always installed. Without the voice extra, /api/voice says so and the call endpoints refuse; nothing here imports
Pipecat until a call starts.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import importlib.util
from xml.sax.saxutils import quoteattr

import httpx
from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import Response

from ..session import CallSession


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


def install_voice_routes(app: FastAPI) -> None:
    settings = app.state.settings

    def new_session(channel: str, phone: str | None) -> CallSession:
        return CallSession(store=app.state.store, menu=app.state.menu, events=app.state.events, channel=channel,
                           engine=settings.engine, phone=phone, now=app.state.now)

    @app.get("/api/voice")
    def api_voice():
        return voice_available(settings, app.state.menu.languages)

    @app.websocket("/ws/test-call")
    async def test_call(websocket: WebSocket):
        status = voice_available(settings, app.state.menu.languages)
        await websocket.accept()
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
        stream = settings.public_url.replace("https://", "wss://", 1) + "/twilio/stream"
        caller = form.get("From", "")
        twiml = (
            '<?xml version="1.0" encoding="UTF-8"?><Response><Connect>'
            f"<Stream url={quoteattr(stream)}><Parameter name=\"from\" value={quoteattr(caller)}/></Stream>"
            "</Connect></Response>"
        )
        return Response(twiml, media_type="application/xml")

    @app.websocket("/twilio/stream")
    async def twilio_stream(websocket: WebSocket):
        """Twilio's bidirectional media stream: 8 kHz mu-law audio both ways, 'clear' on interruptions."""
        status = voice_available(settings, app.state.menu.languages)
        await websocket.accept()
        if not status["available"] or not settings.twilio_auth_token:
            await websocket.close(code=1011)
            return
        from pipecat.runner.utils import parse_telephony_websocket
        from pipecat.serializers.twilio import TwilioFrameSerializer

        from .pipeline import run_call

        _, call = await parse_telephony_websocket(websocket)
        serializer = TwilioFrameSerializer(stream_sid=call.stream_id, call_sid=call.call_id,
                                           params=TwilioFrameSerializer.InputParams(auto_hang_up=False))
        phone = call.body.get("from") or call.from_number
        session = new_session("twilio", phone)
        await run_call(websocket, session=session, settings=settings, serializer=serializer, in_rate=8000,
                       out_rate=8000, live=app.state.live)
