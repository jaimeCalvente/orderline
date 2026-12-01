# Orderline

[![CI](https://github.com/jaimeCalvente/orderline/actions/workflows/ci.yml/badge.svg)](https://github.com/jaimeCalvente/orderline/actions/workflows/ci.yml)

A phone line for restaurant takeaway orders that a voice agent answers. It answers straight away, takes the order in German, English or Spanish (and follows the caller when they switch mid-call), copes with changes and interruptions, reads the order back and sends it to the kitchen once. The staff screen is a service board: every reply of the day against a reply-time target, the calls on the line as kitchen tickets, and the kitchen queue.

The demo restaurant, Tres Molinos Taquería in Berlin-Kreuzberg, is invented, as are its menu, prices and callers. Phone numbers come from the Berlin range reserved for film and fiction (030 23125 xxx).

## What it does

- **Calls in.** A Twilio number streams the call's audio both ways over a WebSocket (Twilio Media Streams). The webhook checks Twilio's request signature. A browser test page uses the same pipeline through the microphone, so it costs nothing to try.
- **The cart lives in code, never in the model.** The model changes the order only through tools: `add_item`, `remove_item`, `set_quantity`, `set_size` and `set_modifier`. Each one is checked against the menu file, and anything that isn't on the menu is refused with a reason the agent can say. The read-back is generated from the cart, not written by the model, and `confirm_order` only accepts exactly the cart that was read back. The order is created once, with an idempotency key.
- **Code decides the next step.** Before each caller message, the ordering system adds a note with the order's state and what to do next, for example "read back now" or "confirm now". A staff transfer is refused unless the caller actually asked for a person, catering, a complaint or an allergy question.
- **Three languages, one voice per language.** Whisper detects German, English or Spanish on every utterance, and the agent's language and voice follow. The read-back handles each language's grammar: "drei Tacos al Pastor ohne Zwiebeln, ein Carnitas-Burrito und zwei große Horchatas, zusammen 31,25 Euro".
- **Measured, not claimed.** Every reply is timed from the moment the caller went quiet to the agent's first audio, split into transcription, model, cart tools and voice. Every interruption is timed from the caller starting to talk over the agent to the agent going quiet. The board plots every reply of the day against the target.
- **Recordings with consent.** Calls are recorded as stereo WAV files on this machine (caller left, agent right). The greeting says so and offers an opt-out, because in Germany recording needs the caller's consent (§201 StGB). If the caller declines, `decline_recording` stops the recording and discards it, and the call carries on.

## Engines

| Engine | What runs | Cost | Data |
| --- | --- | --- | --- |
| **Self-hosted** (default) | Silero voice detection, faster-whisper (small, multilingual), a model in Ollama (`qwen3.5:4b`), Kokoro for English and Spanish, Piper for German | Free | Audio and text never leave the machine |
| **OpenAI Realtime** | Speech to speech with the same tools and instructions | Paid per minute | Audio goes to OpenAI |

Both are built with [Pipecat](https://github.com/pipecat-ai/pipecat) and drive the same call session, so the cart rules and the measurements are identical. The Realtime engine is coded and import-checked in CI, but this repository hasn't run it against the paid API.

Piper is GPL-licensed, so it runs as its own small HTTP server, started with `uvx`, and never becomes a dependency of this MIT project. Kokoro has no German voice, which is why German uses Piper; a Pipecat service switcher moves between the two voices.

## Run it

The board, with a simulated lunch service (Docker or [uv](https://docs.astral.sh/uv/)):

```bash
docker compose up --build
# or
uv run uvicorn orderline.app:app_from_env --factory --host 127.0.0.1 --port 8170
```

Open <http://127.0.0.1:8170/>. Demo mode replays scripted calls through the real cart, tools and database, with generated reply times, and the page says so. `ORDERLINE_DEMO=0` starts with an empty board for real calls.

Live calls from the browser, on your own machine:

```bash
uv sync --extra voice
uv run python -m orderline.voice.models --download   # Whisper small, Kokoro, the Piper German voice (about 890 MB)
uv run python -m orderline.voice.models --piper-server  # prints the command that starts the German voice; run it in another terminal
ollama pull qwen3.5:4b
```

Then open <http://127.0.0.1:8170/test-call>. Every setting is listed in [`.env.example`](.env.example).

## Evaluation

`fixtures/calls` holds 14 scripted calls, in German, English and Spanish:
- mid-call language switches and an interruption;
- changes after the read-back, and two lines of the same item;
- an item that isn't on the menu and a question about the salsas;
- a catering request that needs staff, a caller who hangs up, and a caller who declines the recording.

The same files drive the unit tests, the demo and the evaluation.

```bash
uv run python -m orderline.evaluate --engine scripted              # CI: the cart rules on every call
uv run python -m orderline.evaluate --engine ollama --runs 2 --report evaluation/qwen3.5-4b.md
```

The model run gives the real model only the caller's words, then checks:
- the final cart;
- how the call ended;
- the total;
- that exactly one order was sent, for exactly the cart that was read back.

Latest result with `qwen3.5:4b` on an RTX 5060 ([evaluation/qwen3.5-4b.md](evaluation/qwen3.5-4b.md)):
- **22 of 28 calls** passed every check.
- **Model time per reply:** median 582 ms, 95th percentile 1.3 s, text only, before transcription and voice.

The failures are the model adding an option nobody asked for, or mishearing a quantity. In each of them the read-back, written from the cart, said exactly what was in the cart, so the caller would have heard the mistake before saying yes.

Rules in code, not in the prompt, raised the pass rate from 10 of 20 at the start and cut the model's time by 40%:
- **The state note.** Before each caller message, the code tells the model the order's state, the reply language and the next step.
- **The read-back safety net.** When the caller says they're done ("Das war's", "that's all", "es todo") and the model hasn't called `read_back`, the code reads the cart back itself. A second read-back of an unchanged cart is refused with "confirm now if they agreed".
- **Code writes the routine replies.** When the model's tool calls are only cart changes, a read-back or a confirmation, the code writes what the agent says ("Zwei Hähnchen-Tacos und eine große Horchata. Noch etwas?") instead of asking the model a second time. The model still answers questions, refusals and anything unclear.

### By voice

`python -m orderline.voice.call_eval` puts the same 14 callers through the running pipeline in real time:
- The callers' lines are synthesized by Kokoro (English, Spanish) and Piper (German), in voices the agent doesn't use, and streamed into the browser call endpoint 20 ms at a time.
- The script waits for each reply, or talks over it where a call has an interruption.
- Each call is scored from the app's own record.

Everything runs on one PC (Ryzen 7 5700X, RTX 5060 8 GB, `qwen3.5:4b` in Ollama on the GPU):

| | Whisper on the CPU ([report](evaluation/voice-cpu.md)) | Whisper on the GPU, code-written replies ([report](evaluation/voice-gpu.md)) |
| --- | --- | --- |
| Round trip, caller stops talking to first agent audio | median 3.6 s, 95th percentile 9.0 s | median 1.7 s, 95th percentile 5.8 s |
| Where it goes (server medians) | transcription 2.2 s, model 0.9 s, voice 0.5 s | transcription 0.4 s, model 0.65 s, voice 0.5 s |
| Calls passed (cart, outcome, total) | 9 of 14 | 7 of 14 |
| Interruptions: agent audio stops after the caller starts talking | about 0.2 s | about 0.2 s |

Transcription includes the end-of-speech wait: the voice detector waits for 0.2 s of silence, then Pipecat's end-of-turn model decides whether the caller has finished. For Whisper on an NVIDIA GPU, install with `uv sync --extra voice --extra gpu`. That adds NVIDIA's cuBLAS and cuDNN libraries, and `ORDERLINE_WHISPER_DEVICE=auto` then uses the card.

The pass rate varies between 7 and 9 of 14 from run to run, because the synthesized callers are misheard in different places. Most failures are mishearings rather than logic errors, for example "two" heard as "to", "als Bowl" as "als Bohnen", or a mixed-language line garbled. The read-back, written from the cart, says what was actually understood, so a real caller can correct it.

## Layout

| Path | What |
| --- | --- |
| `menus/tres-molinos.yaml` | Menu, prices, options, sizes, names in each language, grammar hints, locale, greeting, facts |
| `orderline/cart.py` | The cart and its tools; the read-back in German, English and Spanish |
| `orderline/session.py` | One call: tools, transcript, timings, staff transfer, recording opt-out |
| `orderline/prompt.py` | The agent's instructions and the per-turn state note |
| `orderline/voice/` | The Pipecat pipeline, Whisper with language detection, the timing observer, the browser and Twilio endpoints |
| `orderline/engines/` | The scripted demo engine and the text agent used by the evaluation |
| `orderline/static/` | The board, orders, call review and test-call pages: plain JavaScript modules, a strict CSP, self-hosted Archivo |

## Licence

MIT. Archivo is under the SIL Open Font License (`orderline/static/fonts/OFL.txt`).
