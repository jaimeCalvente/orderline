"""Settings from environment variables (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path


def _flag(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    return default if value is None else value.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Settings:
    data_dir: Path = Path("data")
    menu_path: Path | None = None
    demo: bool = True                     # seed a simulated service and keep three simulated calls going
    engine: str = "local"                 # local (self-hosted pipeline) or realtime (OpenAI Realtime, paid)
    target_ms: int = 2000                 # reply-time target on the board; 2 s suits the self-hosted pipeline
    allowed_hosts: tuple[str, ...] = ("127.0.0.1", "localhost")
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3.5:4b"
    whisper_model: str = "small"
    whisper_device: str = "auto"          # auto: the GPU if the gpu extra is installed, else the CPU
    piper_url: str = "http://127.0.0.1:5000/synthesize"   # Piper's own HTTP server, for the German voice
    piper_voice: str = "de_DE-thorsten-medium"
    openai_api_key: str | None = None
    openai_realtime_model: str = "gpt-realtime"
    twilio_auth_token: str | None = None
    twilio_account_sid: str | None = None  # for the REST API: moving a live call to the staff phone, SMS tickets
    twilio_from: str | None = None         # the Twilio number SMS tickets are sent from
    twilio_api_base: str = "https://api.twilio.com"
    staff_phone: str | None = None         # the restaurant's phone (E.164): callers who need a person are dialled here
    staff_sms_to: str | None = None        # where SMS tickets go when nobody answers; default: staff_phone
    transfer_dial_timeout: int = 25        # seconds the staff phone may ring
    sms_to_callers: bool = False           # text the caller staff's decision on a held order when they have hung up
    public_url: str | None = None         # https URL Twilio can reach, for its webhook and media stream
    record_calls: bool = False            # off unless switched on: recording needs its own legal basis and a notice
    # Retention (privacy): how long personal data is kept. 0 or less turns a stage off.
    retention_recordings_days: int = 7    # call recordings (when recording is on)
    retention_calls_days: int = 30        # transcripts, tool logs, timings and call records (phone number, name)
    retention_orders_days: int = 90       # orders, with the customer's name and number
    purge_interval_hours: float = 24.0    # how often the running app purges
    warm_up: bool = True                  # load the models when the app starts (not in demo mode)
    log_level: str = "INFO"               # production logging; names and phone numbers are always redacted
    # Login (M1). Production always requires it; only demo mode can skip it, see demo_open.
    demo_open: str = "local"              # demo mode only: "local" = no login from 127.0.0.1, "any" = no login for anyone
                                          # who reaches the port (a container bound to 127.0.0.1), "off" = login always
    session_hours: float = 12.0           # how long a login lasts
    secure_cookies: bool | None = None    # None: Secure when public_url is https
    # Media stream (M2)
    stream_secret: str | None = None      # signs the stream token; default is derived from twilio_auth_token
    stream_token_ttl: int = 120           # seconds the TwiML's stream token stays valid
    stream_require_signature: bool = True  # also require Twilio's X-Twilio-Signature on the WebSocket upgrade
    # Abuse limits (M9)
    max_call_seconds: int = 480           # hard stop for one call
    idle_seconds: int = 20                # silence before one prompt; the same silence again ends the call
    max_concurrent_calls: int = 4         # more callers hear a short message and are hung up
    order_max_total: Decimal = Decimal("80")   # orders above this (restaurant currency) need a staff callback
    order_max_items: int = 15             # orders with more items than this need a staff callback
    # Never leave a caller in silence (M4): how long each stage of a reply may take before the call goes to staff.
    stage_timeout_stt: float = 8.0        # caller stopped talking -> transcript (twice in a row; noise has no transcript)
    stage_timeout_llm: float = 10.0       # transcript -> first words from the model
    stage_timeout_tts: float = 6.0        # first words -> first audio from the voice
    health_timeout: float = 3.0           # seconds the pre-check before <Connect> may take
    health_cache_seconds: float = 10.0    # a healthy answer is reused for this long

    @property
    def db_path(self) -> Path:
        return self.data_dir / "orderline.db"

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ.get
        hosts = tuple(h.strip() for h in env("ORDERLINE_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",") if h.strip())
        return cls(
            data_dir=Path(env("ORDERLINE_DATA_DIR", "data")),
            menu_path=Path(env("ORDERLINE_MENU")) if env("ORDERLINE_MENU") else None,
            demo=_flag("ORDERLINE_DEMO", True),
            engine=env("ORDERLINE_ENGINE", "local"),
            target_ms=int(env("ORDERLINE_TARGET_MS", "2000")),
            allowed_hosts=hosts,
            ollama_url=env("OLLAMA_URL", "http://127.0.0.1:11434"),
            ollama_model=env("ORDERLINE_OLLAMA_MODEL", "qwen3.5:4b"),
            whisper_model=env("ORDERLINE_WHISPER_MODEL", "small"),
            whisper_device=env("ORDERLINE_WHISPER_DEVICE", "auto"),
            piper_url=env("ORDERLINE_PIPER_URL", "http://127.0.0.1:5000/synthesize"),
            piper_voice=env("ORDERLINE_PIPER_VOICE", "de_DE-thorsten-medium"),
            openai_api_key=env("OPENAI_API_KEY") or None,
            openai_realtime_model=env("ORDERLINE_REALTIME_MODEL", "gpt-realtime"),
            twilio_auth_token=env("TWILIO_AUTH_TOKEN") or None,
            twilio_account_sid=env("TWILIO_ACCOUNT_SID") or None,
            twilio_from=env("ORDERLINE_TWILIO_NUMBER") or None,
            twilio_api_base=env("ORDERLINE_TWILIO_API_BASE", "https://api.twilio.com"),
            staff_phone=env("ORDERLINE_STAFF_PHONE") or None,
            staff_sms_to=env("ORDERLINE_STAFF_SMS_TO") or None,
            transfer_dial_timeout=int(env("ORDERLINE_TRANSFER_DIAL_TIMEOUT", "25")),
            sms_to_callers=_flag("ORDERLINE_SMS_TO_CALLERS", False),
            public_url=(env("ORDERLINE_PUBLIC_URL") or "").rstrip("/") or None,
            record_calls=_flag("ORDERLINE_RECORD_CALLS", False),
            retention_recordings_days=int(env("ORDERLINE_RETENTION_RECORDINGS_DAYS", "7")),
            retention_calls_days=int(env("ORDERLINE_RETENTION_CALLS_DAYS", "30")),
            retention_orders_days=int(env("ORDERLINE_RETENTION_ORDERS_DAYS", "90")),
            purge_interval_hours=float(env("ORDERLINE_PURGE_INTERVAL_HOURS", "24")),
            warm_up=_flag("ORDERLINE_WARM_UP", True),
            log_level=env("ORDERLINE_LOG_LEVEL", "INFO").upper(),
            demo_open=env("ORDERLINE_DEMO_OPEN", "local").strip().lower(),
            session_hours=float(env("ORDERLINE_SESSION_HOURS", "12")),
            secure_cookies=_flag("ORDERLINE_SECURE_COOKIES", True) if env("ORDERLINE_SECURE_COOKIES") else None,
            stream_secret=env("ORDERLINE_STREAM_SECRET") or None,
            stream_token_ttl=int(env("ORDERLINE_STREAM_TOKEN_TTL", "120")),
            stream_require_signature=_flag("ORDERLINE_STREAM_REQUIRE_SIGNATURE", True),
            max_call_seconds=int(env("ORDERLINE_MAX_CALL_SECONDS", "480")),
            idle_seconds=int(env("ORDERLINE_IDLE_SECONDS", "20")),
            max_concurrent_calls=int(env("ORDERLINE_MAX_CONCURRENT_CALLS", "4")),
            order_max_total=Decimal(env("ORDERLINE_ORDER_MAX_TOTAL", "80")),
            order_max_items=int(env("ORDERLINE_ORDER_MAX_ITEMS", "15")),
            stage_timeout_stt=float(env("ORDERLINE_STAGE_TIMEOUT_STT", "8")),
            stage_timeout_llm=float(env("ORDERLINE_STAGE_TIMEOUT_LLM", "10")),
            stage_timeout_tts=float(env("ORDERLINE_STAGE_TIMEOUT_TTS", "6")),
            health_timeout=float(env("ORDERLINE_HEALTH_TIMEOUT", "3")),
            health_cache_seconds=float(env("ORDERLINE_HEALTH_CACHE_SECONDS", "10")),
        )
