"""End-to-end voice evaluation: the scripted callers, spoken, against the running voice pipeline.

Each fixture's caller lines are synthesized (Kokoro for English and Spanish, Piper for German, in voices the agent
doesn't use) and streamed in real time, 20 ms at a time with silence in between, into the same WebSocket the browser
test page uses. The script waits for the agent to finish each reply, or talks over it where the fixture marks an
interruption. Afterwards the call is scored from the app's own record, like the text evaluation, and timed:

- round trip: from the end of the caller's audio to the first audio frame back, measured here at the client,
- the server's own split of each reply (transcription, model, tools, voice) and interruption times.

    uv run python -m orderline.voice.call_eval --url ws://127.0.0.1:8170 --report evaluation/voice-local.md

Needs the app running with the voice extra, Ollama, the speech models and the Piper server.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import statistics
import sys
import time
import wave
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import httpx
import numpy as np
import websockets

from ..board import percentile
from ..fixtures import Fixture, expected_signature, load_fixtures
from ..menu import load_menu
from .models import KOKORO_DIR

RATE_IN = 16000          # what the browser page sends
CHUNK = 320              # 20 ms at 16 kHz
CALLER_VOICES = {"en": ("am_michael", "en-us"), "es": ("em_alex", "es")}
QUIET_AFTER_REPLY = 1.2  # seconds of no agent audio that count as the end of its reply
REPLY_TIMEOUT = 25.0


class CallerVoice:
    def __init__(self, piper_url: str, piper_voice: str):
        from kokoro_onnx import Kokoro

        self.kokoro = Kokoro(str(KOKORO_DIR / "kokoro-v1.0.onnx"), str(KOKORO_DIR / "voices-v1.0.bin"))
        self.piper_url, self.piper_voice = piper_url, piper_voice
        self.cache: dict[tuple[str, str], bytes] = {}

    def pcm16k(self, text: str, language: str) -> bytes:
        key = (text, language)
        if key not in self.cache:
            if language == "de":
                samples, rate = self._piper(text)
            else:
                voice, lang = CALLER_VOICES.get(language, CALLER_VOICES["en"])
                samples, rate = self.kokoro.create(text, voice=voice, lang=lang, speed=1.05)
            self.cache[key] = _to_pcm16k(np.asarray(samples, dtype=np.float32), rate)
        return self.cache[key]

    def _piper(self, text: str) -> tuple[np.ndarray, int]:
        response = httpx.post(self.piper_url, json={"text": text, "voice": self.piper_voice, "length_scale": 0.95},
                              timeout=30)
        response.raise_for_status()
        with wave.open(io.BytesIO(response.content)) as wav:
            rate = wav.getframerate()
            data = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        return data, rate


def _to_pcm16k(samples: np.ndarray, rate: int) -> bytes:
    if rate != RATE_IN:
        positions = np.arange(0, len(samples), rate / RATE_IN)
        samples = np.interp(positions, np.arange(len(samples)), samples)
    return (np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes()


class Line:
    """The WebSocket, with a background reader and a sender that keeps streaming silence between utterances."""

    def __init__(self, ws):
        self.ws = ws
        self.queue: list[bytes] = []
        self.last_audio_at = 0.0
        self.first_audio_after: float | None = None
        self.speech_ended_at: float | None = None
        self.call_id: str | None = None
        self.messages: list[dict] = []
        self.closed = False

    async def reader(self) -> None:
        try:
            async for message in self.ws:
                now = time.perf_counter()
                if isinstance(message, bytes):
                    self.last_audio_at = now
                    if self.speech_ended_at and self.first_audio_after is None:
                        self.first_audio_after = now - self.speech_ended_at
                else:
                    data = json.loads(message)
                    self.messages.append(data)
                    if data.get("type") == "call":
                        self.call_id = data["id"]
        except websockets.ConnectionClosed:
            pass
        self.closed = True

    async def sender(self) -> None:
        silence = bytes(CHUNK * 2)
        start = time.perf_counter()
        sent = 0
        while not self.closed:
            chunk = self.queue.pop(0) if self.queue else silence
            await self.ws.send(chunk)
            if chunk is not silence and not self.queue:
                self.speech_ended_at = time.perf_counter() + 0.02
            sent += 1
            delay = start + sent * 0.02 - time.perf_counter()
            if delay > 0:
                await asyncio.sleep(delay)

    def say(self, pcm: bytes) -> None:
        self.first_audio_after = None
        self.speech_ended_at = None
        self.queue.extend(pcm[i:i + CHUNK * 2].ljust(CHUNK * 2, b"\0") for i in range(0, len(pcm), CHUNK * 2))

    async def wait_until_spoken(self) -> None:
        while self.queue and not self.closed:
            await asyncio.sleep(0.02)

    async def wait_for_reply(self) -> None:
        """Until the agent has started answering and then been quiet for a moment."""
        deadline = time.perf_counter() + REPLY_TIMEOUT
        while time.perf_counter() < deadline and not self.closed:
            await asyncio.sleep(0.05)
            started = self.first_audio_after is not None
            if started and time.perf_counter() - self.last_audio_at > QUIET_AFTER_REPLY:
                return

    async def wait_for_agent_audio(self) -> None:
        deadline = time.perf_counter() + REPLY_TIMEOUT
        while self.first_audio_after is None and time.perf_counter() < deadline and not self.closed:
            await asyncio.sleep(0.02)


async def run_fixture(fixture: Fixture, base_ws: str, voice: CallerVoice, cookies: dict | None = None) -> dict:
    headers = {"Cookie": "; ".join(f"{k}={v}" for k, v in cookies.items())} if cookies else None
    async with websockets.connect(f"{base_ws}/ws/test-call", max_size=None, additional_headers=headers) as ws:
        line = Line(ws)
        reader, sender = asyncio.create_task(line.reader()), asyncio.create_task(line.sender())
        # The greeting: wait for it to start and finish.
        line.speech_ended_at = time.perf_counter()
        await line.wait_for_reply()
        trips = []
        language = fixture.language
        for turn in fixture.turns:
            language = turn.get("language") or language
            text = turn["caller"]
            line.say(voice.pcm16k(text, language))
            await line.wait_until_spoken()
            if (turn.get("agent") or {}).get("cut_after"):
                await line.wait_for_agent_audio()
                await asyncio.sleep(1.0)  # let it talk for a second, then the next line interrupts
            else:
                await line.wait_for_reply()
            if line.first_audio_after is not None:
                trips.append(round(line.first_audio_after * 1000))
            if line.closed:
                break
        await asyncio.sleep(1.0)
        await ws.close()
        sender.cancel()
        await asyncio.gather(reader, return_exceptions=True)
    return {"call_id": line.call_id, "round_trips": trips}


def score_call(fixture: Fixture, call: dict, menu) -> dict:
    by_name = {m.names["en"]: m.id for m in menu.modifiers.values()}
    lines = sorted((line["item_id"], line["quantity"], line["size"],
                    tuple(sorted(by_name.get(m, m) for m in line["modifiers"])))
                   for line in call["call"]["cart"].get("lines", []))
    expected = expected_signature(fixture, SimpleNamespace(menu=menu))
    outcome = call["call"]["outcome"]
    checks = {"cart": lines == expected, "outcome": outcome == fixture.expect.get("outcome", "ordered")}
    if "subtotal" in fixture.expect:
        checks["subtotal"] = Decimal(call["call"]["cart"].get("subtotal", "0")) == Decimal(fixture.expect["subtotal"])
    timeline = call["timeline"]
    return {"fixture": fixture.id, "passed": all(checks.values()), "checks": checks, "cart": lines,
            "expected": expected, "replies": timeline["replies"], "interruptions": timeline["interruptions"],
            "turns": [(t["role"], t["text"]) for t in timeline["turns"]]}


def report(results: list[dict], model: str) -> str:
    passed = sum(r["passed"] for r in results)
    trips = [ms for r in results for ms in r["round_trips"]]
    replies = [x for r in results for x in r["replies"]]
    barges = [x["silence_ms"] for r in results for x in r["interruptions"]]

    def med(key):
        values = [x[key] for x in replies if x[key] is not None]
        return round(statistics.median(values)) if values else "–"

    lines = [
        f"# Voice evaluation: self-hosted engine ({model})", "",
        f"{date.today().isoformat()}. {len(results)} scripted calls spoken into the browser call endpoint in real time "
        "(caller voices: Kokoro for English and Spanish, Piper for German), scored from the app's own record.", "",
        f"**{passed} of {len(results)} calls passed** (final cart, outcome, total).", "",
        "| Measure | Median | 95th percentile |", "|---|---|---|",
    ]
    if trips:
        lines.append("| Round trip at the client: caller's audio ends to first agent audio "
                     f"| {round(statistics.median(trips))} ms | {round(percentile(trips, 95))} ms |")
    if replies:
        totals = [x["total_ms"] for x in replies]
        lines.append(f"| Reply time measured by the server | {round(statistics.median(totals))} ms "
                     f"| {round(percentile(totals, 95))} ms |")
    lines += ["", f"Where a typical reply's time goes (server medians): transcription (including the end-of-speech "
                  f"wait) {med('transcribe_ms')} ms, model {med('model_ms')} ms, cart tools {med('tool_ms')} ms, "
                  f"first audio from the voice {med('audio_ms')} ms."]
    if barges:
        lines.append(f"\nInterruptions: {len(barges)}, agent audio stopped a median of {round(statistics.median(barges))} ms "
                     "after the caller started talking over it.")
    failures = [r for r in results if not r["passed"]]
    if failures:
        lines += ["", "## Calls that failed", ""]
        for r in failures:
            lines.append(f"- `{r['fixture']}`: {', '.join(k for k, v in r['checks'].items() if not v)}. "
                         f"Cart {r['cart']}, expected {r['expected']}.")
            lines += [f"  - {role}: {text}" for role, text in r["turns"] if role != "system"]
    return "\n".join(lines) + "\n"


async def main_async(args) -> int:
    menu = load_menu()
    fixtures = [f for f in load_fixtures() if not args.only or args.only in f.id]
    voice = CallerVoice(args.piper_url, args.piper_voice)
    http_base = args.url.replace("ws://", "http://").replace("wss://", "https://")
    cookies = None
    if args.user:  # a demo server on 127.0.0.1 needs no login; any other server does
        password = os.environ.get(args.password_env, "")
        login = httpx.post(f"{http_base}/api/login", json={"username": args.user, "password": password}, timeout=10)
        login.raise_for_status()
        cookies = dict(login.cookies)
    results = []
    for fixture in fixtures:
        played = await run_fixture(fixture, args.url, voice, cookies)
        await asyncio.sleep(1.5)
        call = httpx.get(f"{http_base}/api/calls/{played['call_id']}", cookies=cookies, timeout=10).json()
        result = score_call(fixture, call, menu) | {"round_trips": played["round_trips"]}
        results.append(result)
        mark = "pass" if result["passed"] else "FAIL " + ", ".join(k for k, v in result["checks"].items() if not v)
        print(f"{fixture.id:34} {mark}  round trips {played['round_trips']}", flush=True)
    text = report(results, args.model)
    print(text)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text, encoding="utf-8")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="ws://127.0.0.1:8170")
    parser.add_argument("--user", help="staff login for a server that isn't a local demo")
    parser.add_argument("--password-env", default="ORDERLINE_PASSWORD", help="environment variable holding the password")
    parser.add_argument("--only")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--model", default="qwen3.5:4b", help="for the report title")
    parser.add_argument("--piper-url", default="http://127.0.0.1:5000/synthesize")
    parser.add_argument("--piper-voice", default="de_DE-thorsten-medium")
    return asyncio.run(main_async(parser.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
