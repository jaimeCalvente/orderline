"""Model warm-up at boot, and a command that waits until the app reports itself ready.

The first call after a restart must not pay for loading Whisper, Kokoro and the language model. The app warms them
itself when it starts (outside demo mode, with the local engine); `python -m orderline.warmup --wait` is what the
systemd unit runs afterwards, so the service only counts as started once it is really ready:

    uv run python -m orderline.warmup --wait --timeout 600 [--url http://127.0.0.1:8170]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable

import httpx

from .config import Settings
from .menu import Menu, whisper_prompt

OLLAMA_KEEP_ALIVE = "24h"


def load_speech_models(settings: Settings, menu: Menu) -> dict[str, Callable[[], None]]:
    """Loaders for the models that live inside this process (loading takes seconds and the result is cached per process)."""

    def whisper() -> None:
        from .voice.models import missing
        from .voice.stt import BilingualWhisperSTT, whisper_device

        if gaps := missing(settings.whisper_model):   # never download anything here: that is a deliberate step
            raise RuntimeError("speech models not downloaded: " + "; ".join(gaps))

        device, compute = whisper_device(settings.whisper_device)
        stt = BilingualWhisperSTT(languages=tuple(menu.languages), current=lambda: menu.languages[0],
                                  prompt=whisper_prompt(menu),
                                  settings=BilingualWhisperSTT.Settings(model=settings.whisper_model),
                                  device=device, compute_type=compute)
        if getattr(stt, "_model", None) is None:
            stt._load()

    def kokoro() -> None:
        from pipecat.services.kokoro.tts import KokoroTTSService

        KokoroTTSService(settings=KokoroTTSService.Settings(voice="af_heart"))

    return {"whisper": whisper, "kokoro": kokoro}


async def warm_up(settings: Settings, menu: Menu, state: dict, *, http: httpx.AsyncClient | None = None,
                  loaders: dict[str, Callable[[], None]] | None = None) -> dict:
    """Warm everything the first call needs and record how each step went in `state` (read by /health/detail)."""
    own = http is None
    http = http or httpx.AsyncClient(timeout=180)
    state.update(done=False, started=time.time(), steps={})

    async def step(name: str, work) -> None:
        began = time.perf_counter()
        try:
            await work()
            state["steps"][name] = {"ok": True, "seconds": round(time.perf_counter() - began, 1)}
        except Exception as problem:
            state["steps"][name] = {"ok": False, "error": f"{type(problem).__name__}: {str(problem)[:120]}"}

    async def ollama() -> None:
        reply = await http.post(f"{settings.ollama_url.rstrip('/')}/api/generate", json={
            "model": settings.ollama_model, "prompt": "ok", "stream": False, "keep_alive": OLLAMA_KEEP_ALIVE,
            "options": {"num_predict": 1}})
        reply.raise_for_status()

    async def piper() -> None:
        reply = await http.post(settings.piper_url, json={"text": "Hallo.", "voice": settings.piper_voice})
        reply.raise_for_status()

    try:
        await step("ollama", ollama)
        if "de" in menu.languages:
            await step("piper", piper)
        for name, load in (loaders if loaders is not None else load_speech_models(settings, menu)).items():
            await step(name, lambda load=load: asyncio.to_thread(load))
    finally:
        state["done"] = True
        state["finished"] = time.time()
        if own:
            await http.aclose()
    return state


def ready(state: dict) -> bool:
    return bool(state.get("done")) and all(step["ok"] for step in state.get("steps", {}).values())


def wait_until_ready(url: str, timeout: float, *, interval: float = 3.0, sleep=time.sleep, now=time.monotonic) -> bool:
    """Poll the local detailed health check until it says ok (True) or the time is up (False)."""
    deadline = now() + timeout
    while True:
        try:
            with urllib.request.urlopen(f"{url.rstrip('/')}/health/detail", timeout=5) as reply:
                if json.load(reply).get("ok"):
                    return True
        except urllib.error.HTTPError as problem:
            if problem.code != 503:
                return False
        except (urllib.error.URLError, OSError, ValueError):
            pass
        if now() >= deadline:
            return False
        sleep(interval)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--wait", action="store_true", required=True, help="wait until /health/detail says ok")
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--url", default="http://127.0.0.1:8170")
    args = parser.parse_args(argv)
    if wait_until_ready(args.url, args.timeout):
        print("ready")
        return 0
    print(f"not ready after {args.timeout:g} s: see {args.url}/health/detail", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
