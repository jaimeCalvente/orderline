"""A text-to-speech service that talks to Piper's own HTTP server.

Pipecat ships one, but its module imports the GPL `piper` package even for the HTTP client. This one only speaks
HTTP, so Piper stays a separate program (started with uvx, see orderline.voice.models) and never becomes a
dependency of this MIT project. The server answers POST /synthesize with a WAV file; the sample rate is read from
its header and Pipecat resamples to the call's rate.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

import aiohttp
from pipecat.frames.frames import ErrorFrame, Frame, TTSStoppedFrame
from pipecat.services.settings import TTSSettings
from pipecat.services.tts_service import TTSService


class PiperHttpVoice(TTSService):
    Settings = TTSSettings

    def __init__(self, *, url: str, voice: str, session: aiohttp.ClientSession, length_scale: float = 0.95,
                 **kwargs):
        super().__init__(push_start_frame=True, push_stop_frames=True,
                         settings=TTSSettings(model=None, voice=voice, language=None), **kwargs)
        self._url = url.rstrip("/")
        self._session = session
        self._length_scale = length_scale

    def can_generate_metrics(self) -> bool:
        return True

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame]:
        payload = {"text": text, "voice": self._settings.voice, "length_scale": self._length_scale}
        try:
            async with self._session.post(self._url, json=payload) as response:
                if response.status != 200:
                    yield ErrorFrame(error=f"Piper answered {response.status}: {await response.text()}")
                    yield TTSStoppedFrame(context_id=context_id)
                    return
                await self.start_tts_usage_metrics(text)
                async for frame in self._stream_audio_frames_from_iterator(
                        response.content.iter_chunked(self.chunk_size), strip_wav_header=True, context_id=context_id):
                    await self.stop_ttfb_metrics()
                    yield frame
        except aiohttp.ClientError as error:
            yield ErrorFrame(error=f"Piper server unreachable at {self._url}: {error}")
        finally:
            await self.stop_ttfb_metrics()
