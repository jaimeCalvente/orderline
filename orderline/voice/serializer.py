"""The browser test page's wire format: raw 16-bit PCM over a WebSocket, plus small JSON control messages.

Binary messages from the browser are 16 kHz mono PCM. Binary messages to the browser are 24 kHz mono PCM. Text
messages to the browser are JSON: {"type": "clear"} when the caller interrupts (the page drops the audio it has queued,
the same thing Twilio's "clear" event does), and transcript or cart updates for the page.
"""

from __future__ import annotations

import json

from pipecat.frames.frames import (
    AudioRawFrame,
    Frame,
    InputAudioRawFrame,
    InterruptionFrame,
    OutputTransportMessageFrame,
    OutputTransportMessageUrgentFrame,
)
from pipecat.serializers.base_serializer import FrameSerializer

BROWSER_IN_RATE = 16000
BROWSER_OUT_RATE = 24000


class BrowserPCMSerializer(FrameSerializer):
    def __init__(self):
        super().__init__(FrameSerializer.InputParams(audio_in_sample_rate=BROWSER_IN_RATE,
                                                     audio_out_sample_rate=BROWSER_OUT_RATE))

    async def serialize(self, frame: Frame) -> str | bytes | None:
        if isinstance(frame, InterruptionFrame):
            await self._reset_audio_out()
            return json.dumps({"type": "clear"})
        if isinstance(frame, AudioRawFrame):
            data = await self._resample_audio_out(frame)
            return data or None
        if isinstance(frame, (OutputTransportMessageFrame, OutputTransportMessageUrgentFrame)):
            if self.should_ignore_frame(frame):
                return None
            return json.dumps(frame.message)
        return None

    async def deserialize(self, data: str | bytes) -> Frame | None:
        if isinstance(data, str) or not data:
            return None
        if len(data) % 2:
            data = data[:-1]
        audio = await self._resample_audio_in(data)
        return InputAudioRawFrame(audio=audio, num_channels=1, sample_rate=self._sample_rate)
