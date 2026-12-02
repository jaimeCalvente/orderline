"""faster-whisper transcription that reports which of the restaurant's languages the caller spoke.

Pipecat's Whisper service discards the detected language. This subclass keeps it, restricted to the restaurant's
languages, so a caller can switch mid-call and the agent (and its voice) follows.

Two things keep it fast and accurate on a CPU:
- The caller's first words always go through language detection, which sets the call's language. After that it
  transcribes in the call's language and only detects again (a second pass over the audio) when Whisper is unsure
  of the transcript, which is what speech in another language looks like.
- The active restaurant's name and dishes go in as a prompt (menu.whisper_prompt), so "Hähnchen-Tacos" isn't
  heard as "Hinch hinter CoS".
"""

from __future__ import annotations

import asyncio
import glob
import os
import sys
from collections.abc import AsyncGenerator, Callable

import numpy as np
from pipecat.frames.frames import ErrorFrame, Frame, TranscriptionFrame
from pipecat.services.whisper.stt import WhisperSTTService
from pipecat.transcriptions.language import Language
from pipecat.utils.time import time_now_iso8601

LANGUAGES = {"de": Language.DE, "en": Language.EN, "es": Language.ES}
# Whisper's mean log-probability per token. Right-language transcripts of short orders score about -0.2 to -0.45;
# speech forced into the wrong language scores about -0.75 or lower.
UNSURE_BELOW = -0.6

_MODELS: dict[tuple, object] = {}


def whisper_device(setting: str) -> tuple[str, str]:
    """(device, compute type). "auto" uses the GPU when the gpu extra's CUDA libraries are installed and a CUDA device
    is present; on Windows their DLL folders have to be put on the search path first."""
    if setting in ("auto", "cuda"):
        folders = glob.glob(os.path.join(sys.prefix, "Lib", "site-packages", "nvidia", "*", "bin"))
        folders += glob.glob(os.path.join(sys.prefix, "lib", "python*", "site-packages", "nvidia", "*", "lib"))
        for folder in folders:
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(folder)
            os.environ["PATH"] = folder + os.pathsep + os.environ.get("PATH", "")
        import ctranslate2

        if (folders or setting == "cuda") and ctranslate2.get_cuda_device_count() > 0:
            return "cuda", "float16"
    return "cpu", "int8"


class BilingualWhisperSTT(WhisperSTTService):
    def __init__(self, *, languages: tuple[str, ...] = ("en", "es"), current: Callable[[], str] | None = None,
                 prompt: str | None = None, on_language: Callable[[str], None] | None = None, **kwargs):
        self._languages = languages
        self._current = current or (lambda: languages[0])
        self._prompt = prompt   # the active restaurant's name and dishes (menu.whisper_prompt), never a fixed one
        self._on_language = on_language
        self.last_language: str = languages[0]
        self._heard_caller = False
        super().__init__(**kwargs)

    def _load(self):
        """Load the model once per process; every call shares it (loading takes seconds)."""
        key = (str(self._settings.model), self._device, self._compute_type)
        if key in _MODELS:
            self._model = _MODELS[key]
            return
        super()._load()
        if self._model is not None:
            _MODELS[key] = self._model

    async def run_stt(self, audio: bytes) -> AsyncGenerator[Frame]:
        if not self._model:
            yield ErrorFrame("Whisper model not available")
            return
        await self.start_processing_metrics()
        samples = np.frombuffer(audio, dtype=np.int16).astype(np.float32) / 32768.0
        model, allowed, prompt = self._model, self._languages, self._prompt
        current = self._current()
        # Detection runs on the first sentence and on unsure ones only. Running it on every sentence (cheap on a GPU)
        # misreads short answers: "Ja, genau" came back as English "Yeah, good now".
        first = not self._heard_caller

        def run(language: str | None):
            segments = list(model.transcribe(samples, language=language, beam_size=1, vad_filter=False,
                                             condition_on_previous_text=False, initial_prompt=prompt)[0])
            kept = [s for s in segments if s.no_speech_prob < 0.6]
            text = " ".join(s.text.strip() for s in kept).strip()
            confidence = float(np.mean([s.avg_logprob for s in kept])) if kept else -9.0
            return text, confidence

        def detect() -> str:
            _, _, probabilities = model.detect_language(samples)
            scores = dict(probabilities or [])
            return max(allowed, key=lambda code: scores.get(code, 0.0))

        def transcribe() -> tuple[str, str]:
            if first:
                # The caller's first words decide the call's language: always detect them (once per call).
                language = detect()
                return run(language)[0], language
            text, confidence = run(current)
            if confidence >= UNSURE_BELOW:
                return text, current
            # Unsure: probably another language. Detect it among the allowed ones and transcribe again.
            language = detect()
            if language == current:
                return text, current
            other, other_confidence = run(language)
            return (other, language) if other_confidence > confidence else (text, current)

        text, language = await asyncio.to_thread(transcribe)
        await self.stop_processing_metrics()
        if text:
            self._heard_caller = True
            self.last_language = language
            if self._on_language and language != current:
                # Switch the call's language before the transcript reaches the model, so its note says the right one.
                self._on_language(language)
            yield TranscriptionFrame(text, self._user_id, time_now_iso8601(), LANGUAGES.get(language))
