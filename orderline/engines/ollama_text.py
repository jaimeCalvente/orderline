"""The ordering agent over text, with a model in Ollama: the same instructions and tools as the voice pipeline.

Used by the evaluation to test the hardest part of the job, the model's tool calls and the resulting cart, quickly and
for free, without audio. Model time is measured per reply.
"""

from __future__ import annotations

import json
import time

import httpx

from ..language import guess_language
from ..prompt import instructions, state_note
from ..session import CallSession
from ..tools import openai_tools

MAX_TOOL_ROUNDS = 6


class OllamaTextAgent:
    def __init__(self, session: CallSession, *, model: str, url: str = "http://127.0.0.1:11434",
                 client: httpx.Client | None = None, temperature: float = 0.2):
        self.session = session
        self.model = model
        self.url = url.rstrip("/")
        self.client = client or httpx.Client(timeout=120)
        self.temperature = temperature
        self.messages: list[dict] = [{"role": "system", "content": instructions(session.menu)}]

    def greet(self) -> str:
        greeting = self.session.greeting()
        self.messages.append({"role": "assistant", "content": greeting})
        self.session.agent_said(greeting)
        return greeting

    def _chat(self) -> dict:
        response = self.client.post(f"{self.url}/api/chat", json={
            "model": self.model, "messages": self.messages, "tools": openai_tools(), "stream": False,
            "think": False, "options": {"temperature": self.temperature},
        })
        response.raise_for_status()
        return response.json()["message"]

    def reply(self, caller_text: str, language: str | None = None) -> tuple[str, dict]:
        """One caller turn: returns what the agent says and the timing (model and tool time, in ms). `language` is
        what speech recognition would report; the session switches to it."""
        if language is None:   # no speech recognition here: guess like it would (first words decide, then it sticks)
            language = guess_language(caller_text, self.session.menu.languages,
                                      self.session.language if self.session.caller_words else None)
        self.session.caller_said(caller_text, language)
        fixed = self.session.identity_answer()
        if fixed:   # "are you a person?" is answered by code, never by the model
            self.messages.append({"role": "user", "content": caller_text})
            self.messages.append({"role": "assistant", "content": fixed})
            self.session.agent_said(fixed)
            return fixed, {"model_ms": 0, "tool_ms": 0.0}
        self.messages.append({"role": "user", "content": f"{state_note(self.session)}\n{caller_text}"})
        model_ms = tool_ms = 0.0
        text = ""
        for _ in range(MAX_TOOL_ROUNDS):
            started = time.perf_counter()
            message = self._chat()
            model_ms += (time.perf_counter() - started) * 1000
            calls = message.get("tool_calls") or []
            self.messages.append({"role": "assistant", "content": message.get("content") or "",
                                  **({"tool_calls": calls} if calls else {})})
            if not calls:
                text = (message.get("content") or "").strip()
                break
            batch = []
            for call in calls:
                function = call.get("function", {})
                arguments = function.get("arguments") or {}
                if isinstance(arguments, str):
                    try:
                        arguments = json.loads(arguments)
                    except json.JSONDecodeError:
                        arguments = {}
                started = time.perf_counter()
                result = self.session.run_tool(function.get("name", ""), arguments)
                tool_ms += (time.perf_counter() - started) * 1000
                self.messages.append({"role": "tool", "tool_name": function.get("name", ""),
                                      "content": json.dumps(result, ensure_ascii=False)})
                batch.append((function.get("name", ""), result))
            # Cart changes, read-backs and confirmations are answered by code, without a second model pass.
            spoken = self.session.spoken_for(batch)
            if spoken:
                text = spoken
                self.messages.append({"role": "assistant", "content": spoken})
                break
        read_back = self.session.read_back_if_done()
        if read_back:
            # Code read the order back from the cart; that sentence replaces whatever the model wrote.
            text = read_back
            self.messages.append({"role": "assistant", "content": read_back})
        if text:
            self.session.agent_said(text)
        self.session.record_reply(total_ms=model_ms + tool_ms, model_ms=model_ms, tool_ms=tool_ms)
        return text, {"model_ms": round(model_ms), "tool_ms": round(tool_ms, 1)}
