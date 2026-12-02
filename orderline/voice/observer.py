"""Watches the frames of a live call and turns them into the transcript and the reply timings.

Reply time runs from the moment the caller went quiet (when the voice detector stopped hearing speech, minus the
silence it waits for) to the first audio frame of the agent's answer. It is split into:

- transcribe: caller quiet -> transcript ready (includes the voice detector's end-of-speech wait),
- model: transcript -> first words of the answer, minus the time spent in cart tools,
- tool: time inside the cart tools,
- audio: first words -> first audio frame from the voice.

An interruption is timed from the caller starting to speak over the agent to the agent's audio stopping.
"""

from __future__ import annotations

from collections.abc import Callable

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    FunctionCallInProgressFrame,
    FunctionCallResultFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    TTSSpeakFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed

from ..session import CallSession

NS = 1_000_000


class CallObserver(BaseObserver):
    def __init__(self, session: CallSession, *, vad_stop_secs: float, vad_start_secs: float,
                 on_message: Callable[[dict], None] | None = None,
                 on_turn_end: Callable[[], None] | None = None,
                 on_identity: Callable[[str], None] | None = None, watch_stages: bool = True):
        super().__init__()
        self.session = session
        self.stop_ns = int(vad_stop_secs * 1e9)
        self.start_ns = int(vad_start_secs * 1e9)
        self.on_message = on_message
        self.on_turn_end = on_turn_end
        self.on_identity = on_identity   # speaks the fixed answer to "are you a person or an AI?"
        self.watch_stages = watch_stages  # time each reply stage (speech recognition, model, voice) for the watchdog
        self._seen: set[int] = set()
        self._reset_turn()
        self.bot_speaking = False
        self.agent_turn: int | None = None
        self.agent_text: list[str] = []
        self.barge_at: int | None = None

    def _watch(self, frame) -> None:
        session = self.session
        if isinstance(frame, VADUserStartedSpeakingFrame):
            session.end_wait()   # the caller is talking again: nothing is owed to them yet
        elif isinstance(frame, VADUserStoppedSpeakingFrame):
            session.begin_wait("stt")
        elif isinstance(frame, TranscriptionFrame):
            session.begin_wait("llm")
        elif isinstance(frame, (LLMTextFrame, TTSSpeakFrame)):
            if session.waiting_for == "llm":
                session.begin_wait("tts")
        elif isinstance(frame, (TTSAudioRawFrame, BotStartedSpeakingFrame)):
            session.end_wait()

    def _reset_turn(self) -> None:
        self.quiet_at: int | None = None
        self.transcribed_at: int | None = None
        self.text_at: int | None = None
        self.tool_started: dict[str, int] = {}
        self.tool_ns = 0

    def _once(self, data: FramePushed) -> bool:
        frame_id = data.frame.id
        if frame_id in self._seen:
            return False
        self._seen.add(frame_id)
        if len(self._seen) > 20000:
            self._seen.clear()
        return True

    async def on_push_frame(self, data: FramePushed) -> None:
        frame, now = data.frame, data.timestamp
        if not isinstance(frame, (VADUserStoppedSpeakingFrame, VADUserStartedSpeakingFrame, TranscriptionFrame,
                                  FunctionCallInProgressFrame, FunctionCallResultFrame, LLMTextFrame,
                                  LLMFullResponseStartFrame, LLMFullResponseEndFrame, TTSAudioRawFrame, TTSSpeakFrame,
                                  BotStartedSpeakingFrame, BotStoppedSpeakingFrame)):
            return
        if not self._once(data):
            return

        if isinstance(frame, (VADUserStartedSpeakingFrame, VADUserStoppedSpeakingFrame)):
            self.session.mark_activity()   # the idle timer: somebody is talking
        if self.watch_stages:   # the watchdog times each stage from here, see CallSession.tick
            self._watch(frame)
        if isinstance(frame, VADUserStartedSpeakingFrame):
            if self.bot_speaking:
                self.barge_at = now - self.start_ns
        elif isinstance(frame, VADUserStoppedSpeakingFrame):
            self._reset_turn()
            self.quiet_at = now - self.stop_ns
        elif isinstance(frame, TranscriptionFrame):
            self.transcribed_at = self.transcribed_at or now
            language = str(frame.language.value)[:2] if frame.language else None
            self.session.caller_said(frame.text, language)  # a new language switches the voice via the session
            self._send({"type": "caller", "text": frame.text, "language": language})
            answer = self.on_identity and self.session.identity_answer()
            if answer:   # the pipeline's gate keeps this question from the model; code answers it
                self.agent_turn = self.session.agent_said(answer)
                self._send({"type": "agent", "text": answer})
                self.on_identity(answer)
        elif isinstance(frame, FunctionCallInProgressFrame):
            self.tool_started[frame.tool_call_id] = now
        elif isinstance(frame, FunctionCallResultFrame):
            started = self.tool_started.pop(frame.tool_call_id, None)
            if started:
                self.tool_ns += now - started
            self._send({"type": "cart", "cart": self.session.cart.as_dict(self.session.language)})
        elif isinstance(frame, LLMFullResponseStartFrame):
            self.agent_text = []
        elif isinstance(frame, TTSSpeakFrame):
            # A reply written by code (cart confirmation, read-back): its words are ready now.
            if self.text_at is None and self.quiet_at is not None:
                self.text_at = now
        elif isinstance(frame, LLMTextFrame):
            if self.text_at is None and self.quiet_at is not None:
                self.text_at = now
            self.agent_text.append(frame.text)
        elif isinstance(frame, LLMFullResponseEndFrame):
            text = "".join(self.agent_text).strip()
            if text:
                self.agent_turn = self.session.agent_said(text)
                self._send({"type": "agent", "text": text})
            self.agent_text = []
            # Only after a reply with words: a response that only called tools is followed by another one.
            if text and self.on_turn_end:
                self.on_turn_end()
        elif isinstance(frame, TTSAudioRawFrame):
            if self.quiet_at is not None and self.text_at is not None:
                self._record_reply(now)
        elif isinstance(frame, BotStartedSpeakingFrame):
            self.bot_speaking = self.session.busy = True
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self.bot_speaking = self.session.busy = False
            self.session.mark_activity()
            if self.barge_at is not None:
                self.session.agent_interrupted(self.agent_turn, silence_ms=(now - self.barge_at) / NS)
                self._send({"type": "interrupted"})
                self.barge_at = None

    def _record_reply(self, audio_at: int) -> None:
        quiet, transcribed, text = self.quiet_at, self.transcribed_at or self.quiet_at, self.text_at
        self.session.record_reply(
            total_ms=(audio_at - quiet) / NS,
            transcribe_ms=(transcribed - quiet) / NS,
            model_ms=max(0, (text - transcribed - self.tool_ns)) / NS,
            tool_ms=self.tool_ns / NS,
            audio_ms=(audio_at - text) / NS,
        )
        self._send({"type": "reply", "total_ms": round((audio_at - quiet) / NS)})
        self._reset_turn()

    def _send(self, message: dict) -> None:
        if self.on_message:
            self.on_message(message)
