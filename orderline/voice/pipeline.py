"""One live call through Pipecat: audio in, voice detection, transcription, the model with the cart tools, the voice,
audio out. The same pipeline serves the browser test page and Twilio; only the serializer and sample rates differ.

Engines:
- local (default, free): faster-whisper + a model in Ollama + a voice, all on this machine. The voice is Kokoro for
  English and Spanish and Piper for German (Kokoro has no German voice); a switcher follows the caller's language.
  Piper runs as its own local HTTP server (see the README), so its GPL package never enters this project.
- realtime (paid, off until a budget is approved): OpenAI Realtime speech-to-speech, with the same tools.
"""

from __future__ import annotations

import asyncio
import re
import wave

import aiohttp
from fastapi import WebSocket
from loguru import logger
from pipecat.adapters.llm.schemas.function_schema import FunctionSchema
from pipecat.adapters.llm.schemas.tools_schema import ToolsSchema
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import (
    EndFrame,
    Frame,
    FunctionCallResultProperties,
    LLMContextFrame,
    ManuallySwitchServiceFrame,
    OutputTransportMessageUrgentFrame,
    TranscriptionFrame,
    TTSSpeakFrame,
    TTSUpdateSettingsFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.service_switcher import ServiceSwitcher, ServiceSwitcherStrategyManual
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair, LLMUserAggregatorParams
from pipecat.processors.audio.audio_buffer_processor import AudioBufferProcessor
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.serializers.base_serializer import FrameSerializer
from pipecat.services.llm_service import FunctionCallParams
from pipecat.transcriptions.language import Language
from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport
from pipecat.workers.runner import WorkerRunner

from ..config import Settings
from ..identity import asks_who_it_is
from ..menu import whisper_prompt
from ..prompt import instructions, state_note
from ..session import SPEAKABLE_TOOLS, CallSession
from ..spoken import tts_transform
from ..tools import TOOLS
from .limits import watch
from .observer import CallObserver

VAD_START_SECS = 0.2
VAD_STOP_SECS = 0.2   # what Pipecat's end-of-turn model expects; it decides whether the caller has finished
KOKORO_VOICES = {"en": ("af_heart", Language.EN), "es": ("ef_dora", Language.ES)}


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜÁÉÍÓÚÑ¿¡0-9])", text.strip())
    return [part for part in parts if part]


def tools_schema() -> ToolsSchema:
    return ToolsSchema(standard_tools=[
        FunctionSchema(name=t["name"], description=t["description"], properties=t["parameters"].get("properties", {}),
                       required=t["parameters"].get("required", []))
        for t in TOOLS
    ])


class StateNotes(FrameProcessor):
    """Puts the ordering system's note on the order's state in front of each new caller message, as the text agent
    does, so the model is told the next step (read back now, confirm now) by code."""

    def __init__(self, session: CallSession):
        super().__init__()
        self.session = session

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMContextFrame):
            messages = frame.context.messages
            last = messages[-1] if messages else None
            if isinstance(last, dict) and last.get("role") == "user" and isinstance(last.get("content"), str) \
                    and not last["content"].startswith("["):
                last["content"] = f"{state_note(self.session)}\n{last['content']}"
        await self.push_frame(frame, direction)


class IdentityGate(FrameProcessor):
    """Keeps "are you a person, a robot, an AI?" away from the model: the observer has the answer spoken by code."""

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, TranscriptionFrame) and asks_who_it_is(frame.text):
            return
        await self.push_frame(frame, direction)


class Voices:
    """The agent's voice per language: Kokoro for English and Spanish, Piper (HTTP) for German."""

    def __init__(self, settings: Settings, session: CallSession, http: aiohttp.ClientSession):
        from pipecat.services.kokoro.tts import KokoroTTSService

        voice, language = KOKORO_VOICES.get(session.language, KOKORO_VOICES["en"])
        # Everything either voice speaks (fixed texts, read-backs, the model's words) has its times, prices and numbers
        # written out in the call's language first; see orderline/spoken.py. The board keeps its digits.
        words = [("*", tts_transform(lambda: session.language))]
        self.kokoro = KokoroTTSService(settings=KokoroTTSService.Settings(voice=voice, language=language),
                                       text_transforms=words)
        self.piper = None
        services = [self.kokoro]
        if "de" in session.menu.languages:
            from .piper_http import PiperHttpVoice

            self.piper = PiperHttpVoice(url=settings.piper_url, voice=settings.piper_voice, session=http,
                                        text_transforms=words)
            services = [self.piper, self.kokoro] if session.language == "de" else [self.kokoro, self.piper]
        self.processor = ServiceSwitcher(services=services, strategy_type=ServiceSwitcherStrategyManual) \
            if len(services) > 1 else self.kokoro

    def frames_for(self, language: str) -> list[Frame]:
        if language == "de" and self.piper is not None:
            return [ManuallySwitchServiceFrame(service=self.piper)]
        if language not in KOKORO_VOICES:
            return []
        voice, lang = KOKORO_VOICES[language]
        frames: list[Frame] = []
        if self.piper is not None:
            frames.append(ManuallySwitchServiceFrame(service=self.kokoro))
        frames.append(TTSUpdateSettingsFrame(delta=type(self.kokoro._settings)(voice=voice, language=lang),
                                             service=self.kokoro))
        return frames


def build_llm(settings: Settings, session: CallSession):
    from pipecat.services.ollama.llm import OLLamaLLMService

    return OLLamaLLMService(
        base_url=f"{settings.ollama_url.rstrip('/')}/v1",
        settings=OLLamaLLMService.Settings(model=settings.ollama_model, system_instruction=instructions(session.menu),
                                           temperature=0.2, extra={"reasoning_effort": "none"}),
    )


def build_stt(settings: Settings, session: CallSession):
    from .stt import BilingualWhisperSTT, whisper_device

    device, compute = whisper_device(settings.whisper_device)
    return BilingualWhisperSTT(languages=tuple(session.menu.languages), current=lambda: session.language,
                               on_language=session.set_language,
                               prompt=whisper_prompt(session.menu),
                               settings=BilingualWhisperSTT.Settings(model=settings.whisper_model),
                               device=device, compute_type=compute)


def build_realtime_service(settings: Settings, session: CallSession):
    """OpenAI Realtime, speech to speech. Paid: only built when ORDERLINE_ENGINE=realtime and a key is set."""
    from pipecat.services.openai.realtime.events import (
        AudioConfiguration,
        AudioInput,
        InputAudioTranscription,
        SemanticTurnDetection,
        SessionProperties,
    )
    from pipecat.services.openai.realtime.llm import OpenAIRealtimeLLMService

    if not settings.openai_api_key:
        raise RuntimeError("ORDERLINE_ENGINE=realtime needs OPENAI_API_KEY")
    properties = SessionProperties(audio=AudioConfiguration(input=AudioInput(
        transcription=InputAudioTranscription(), turn_detection=SemanticTurnDetection())))
    return OpenAIRealtimeLLMService(
        api_key=settings.openai_api_key,
        settings=OpenAIRealtimeLLMService.Settings(model=settings.openai_realtime_model, session_properties=properties,
                                                   system_instruction=instructions(session.menu)),
    )


async def run_call(websocket: WebSocket, *, session: CallSession, settings: Settings, serializer: FrameSerializer,
                   in_rate: int, out_rate: int, live: dict, transfer=None) -> None:
    """Run the call until the caller hangs up. The session is registered as live for the board while it runs.
    `transfer(session, apology)` moves the live call to the restaurant's phone (None: no transfer in this setup)."""
    async with aiohttp.ClientSession() as http:
        await _run(websocket, session=session, settings=settings, serializer=serializer, in_rate=in_rate,
                   out_rate=out_rate, live=live, http=http, transfer=transfer)


async def _run(websocket: WebSocket, *, session: CallSession, settings: Settings, serializer: FrameSerializer,
               in_rate: int, out_rate: int, live: dict, http: aiohttp.ClientSession, transfer=None) -> None:
    transport = FastAPIWebsocketTransport(websocket=websocket, params=FastAPIWebsocketParams(
        audio_in_enabled=True, audio_out_enabled=True, add_wav_header=False, serializer=serializer))
    context = LLMContext(messages=[{"role": "assistant", "content": session.greeting()}], tools=tools_schema())
    vad = SileroVADAnalyzer(params=VADParams(start_secs=VAD_START_SECS, stop_secs=VAD_STOP_SECS))
    user, assistant = LLMContextAggregatorPair(context, user_params=LLMUserAggregatorParams(vad_analyzer=vad))

    # Stereo recording, caller on the left and agent on the right. The greeting announces it and offers an opt-out.
    recorder = AudioBufferProcessor(num_channels=2) if settings.record_calls else None
    voices = None
    if settings.engine == "realtime":
        llm = build_realtime_service(settings, session)
        stages = [transport.input(), user, llm, transport.output(), recorder, assistant]
    else:
        voices = Voices(settings, session, http)
        llm = build_llm(settings, session)
        stages = [transport.input(), build_stt(settings, session), IdentityGate(), user, StateNotes(session), llm,
                  voices.processor, transport.output(), recorder, assistant]
    stages = [stage for stage in stages if stage is not None]

    if recorder is not None:
        @recorder.event_handler("on_audio_data")
        async def save_recording(_recorder, audio: bytes, sample_rate: int, channels: int):
            if not audio or not session.recording_allowed:
                return
            folder = settings.data_dir / "recordings"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"{session.id}.wav"
            with wave.open(str(path), "wb") as wav:
                wav.setnchannels(channels)
                wav.setsampwidth(2)
                wav.setframerate(sample_rate)
                wav.writeframes(audio)
            session.store.update_call(session.id, recording=path.name)

    # Which tool calls came in the model's current response; a batch made only of cart changes, read-backs and
    # confirmations is answered by code (no second model pass), any other batch goes back to the model.
    batch: dict = {"names": [], "results": [], "left": 0}
    code_answers = settings.engine != "realtime"

    @llm.event_handler("on_function_calls_started")
    async def calls_started(_llm, calls):
        batch.update(names=[call.function_name for call in calls], results=[], left=len(calls))

    async def handle_tool(params: FunctionCallParams) -> None:
        result = session.run_tool(params.function_name, dict(params.arguments or {}))
        batch["results"].append((params.function_name, result))
        batch["left"] -= 1
        if not code_answers or not batch["names"] or not all(name in SPEAKABLE_TOOLS for name in batch["names"]):
            await params.result_callback(result)
            return
        if batch["left"] > 0:
            await params.result_callback(result, properties=FunctionCallResultProperties(run_llm=False))
            return
        said = session.spoken_for(batch["results"])
        if said is None:  # a tool refused: the model explains
            await params.result_callback(result, properties=FunctionCallResultProperties(run_llm=True))
            return
        said = session.read_back_if_done() or said
        await params.result_callback(result, properties=FunctionCallResultProperties(run_llm=False))
        observer.agent_turn = session.agent_said(said)
        send({"type": "agent", "text": said})
        # One frame per sentence, so the voice starts on the first sentence instead of synthesizing the whole reply.
        await worker.queue_frames([TTSSpeakFrame(sentence) for sentence in sentences(said)])

    for tool in TOOLS:
        llm.register_function(tool["name"], handle_tool)

    # The Realtime engine has no separate transcript or voice stages to time; only the local pipeline is watched.
    observer = CallObserver(session, vad_stop_secs=VAD_STOP_SECS, vad_start_secs=VAD_START_SECS,
                            watch_stages=settings.engine != "realtime")
    worker = PipelineWorker(Pipeline(stages), params=PipelineParams(
        audio_in_sample_rate=in_rate, audio_out_sample_rate=out_rate, enable_metrics=True), observers=[observer])

    def queue(*frames: Frame) -> None:
        if frames:
            asyncio.get_running_loop().create_task(worker.queue_frames(list(frames)))

    def send(message: dict) -> None:
        queue(OutputTransportMessageUrgentFrame(message=message))

    # The voice follows the caller's language, whether Whisper heard the switch or the model called set_language.
    if voices is not None:
        session.on_language.append(lambda language: queue(*voices.frames_for(language)))
    if recorder is not None:
        session.on_recording_declined.append(lambda: asyncio.get_running_loop().create_task(recorder.stop_recording()))
    observer.on_message = send

    def read_back_safety_net() -> None:
        # The caller said they were done but the model didn't call read_back: code reads the cart back itself.
        said = session.read_back_if_done()
        if said:
            session.agent_said(said)
            send({"type": "agent", "text": said})
            queue(TTSSpeakFrame(said))

    if voices is not None:
        observer.on_turn_end = read_back_safety_net
        observer.on_identity = lambda said: queue(*[TTSSpeakFrame(sentence) for sentence in sentences(said)])

    async def say_limit_message(words: str) -> None:
        session.agent_said(words)
        send({"type": "agent", "text": words})
        if voices is not None:   # the Realtime engine speaks only through the model; there the call just ends
            await worker.queue_frame(TTSSpeakFrame(words))

    async def hang_up() -> None:
        await worker.queue_frame(EndFrame())   # queued behind the goodbye, so the caller hears it first

    async def to_staff(apology: str | None) -> bool:
        return bool(transfer and await transfer(session, apology))

    watchdog: list[asyncio.Task] = []

    @transport.event_handler("on_client_connected")
    async def connected(_transport, _client):
        live[session.id] = session
        session.mark_activity()
        watchdog.append(asyncio.get_running_loop().create_task(
            watch(session, say=say_limit_message, hang_up=hang_up, transfer=to_staff)))
        if recorder is not None:
            await recorder.start_recording()
        session.agent_said(session.greeting())
        send({"type": "agent", "text": session.greeting()})
        if voices is not None:
            await worker.queue_frame(TTSSpeakFrame(session.greeting()))

    @transport.event_handler("on_client_disconnected")
    async def disconnected(_transport, _client):
        await worker.queue_frame(EndFrame())

    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    try:
        await runner.run()
    except Exception:
        logger.exception("call pipeline failed")
    finally:
        for task in watchdog:
            task.cancel()
        live.pop(session.id, None)
        session.end()
