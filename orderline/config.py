"""Settings from environment variables (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass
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
    public_url: str | None = None         # https URL Twilio can reach, for its webhook and media stream
    record_calls: bool = True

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
            public_url=(env("ORDERLINE_PUBLIC_URL") or "").rstrip("/") or None,
            record_calls=_flag("ORDERLINE_RECORD_CALLS", True),
        )
