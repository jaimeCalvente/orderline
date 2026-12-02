# Orderline

[![CI](https://github.com/jaimeCalvente/orderline/actions/workflows/ci.yml/badge.svg)](https://github.com/jaimeCalvente/orderline/actions/workflows/ci.yml)

A phone line for restaurant takeaway orders that a voice agent answers. It answers straight away, takes the order in German, English or Spanish (and follows the caller when they switch mid-call), copes with changes and interruptions, reads the order back and sends it to the kitchen once. The staff screen is a service board: every reply of the day against a reply-time target, the calls on the line as kitchen tickets, and the kitchen queue.

The demo restaurant, Tres Molinos Taquería in Berlin-Kreuzberg, is invented, as are its menu, prices and callers. Phone numbers come from the Berlin range reserved for film and fiction (030 23125 xxx).

![The service board during a simulated lunch service: the median reply time and where the time goes, every reply of the day plotted against a 2-second target, the calls on the line as kitchen tickets with their carts, and the kitchen queue](docs/screenshots/service-board.png)

## What it does

- **Calls in.** A Twilio number streams the call's audio both ways over a WebSocket (Twilio Media Streams). The webhook checks Twilio's request signature. A browser test page uses the same pipeline through the microphone, so it costs nothing to try.
- **The cart lives in code, never in the model.** The model changes the order only through tools: `add_item`, `remove_item`, `set_quantity`, `set_size` and `set_modifier`. Each one is checked against the menu file, and anything that isn't on the menu is refused with a reason the agent can say. The read-back is generated from the cart, not written by the model, and `confirm_order` only accepts exactly the cart that was read back. The order is created once, with an idempotency key.
- **Code decides the next step.** Before each caller message, the ordering system adds a note with the order's state and what to do next, for example "read back now" or "confirm now". A staff transfer is refused unless the caller actually asked for a person, catering, a complaint or an allergy question.
- **Three languages, one voice per language.** Whisper detects German, English or Spanish on every utterance, and the agent's language and voice follow. The read-back handles each language's grammar: "drei Tacos al Pastor ohne Zwiebeln, ein Carnitas-Burrito und zwei große Horchatas, zusammen 31,25 Euro".
- **Measured, not claimed.** Every reply is timed from the moment the caller went quiet to the agent's first audio, split into transcription, model, cart tools and voice. Every interruption is timed from the caller starting to talk over the agent to the agent going quiet. The board plots every reply of the day against the target.
- **Recordings with consent.** Calls are recorded as stereo WAV files on this machine (caller left, agent right). The greeting says so and offers an opt-out, because in Germany recording needs the caller's consent (§201 StGB). If the caller declines, `decline_recording` stops the recording and discards it, and the call carries on.

| A real German call: each reply's time split into transcription, model, cart tools and voice | The caller switches language mid-call; the agent's language and voice follow |
| --- | --- |
| ![A real German call made by voice through the self-hosted pipeline: the measured time of each reply, the conversation with the cart tool calls, the cart and the order sent to the kitchen](docs/screenshots/real-german-call.png) | ![A call that switches language mid-call, with each reply's timing and the cart tools it used](docs/screenshots/language-switch.png) |

| The kitchen gets each order once, for exactly the cart that was read back | Real voice calls only: every reply measured on one PC with local models |
| --- | --- |
| ![The kitchen queue: orders preparing, ready and picked up, each with its items, options, pickup time and the call it came from](docs/screenshots/kitchen-orders.png) | ![The board after the voice evaluation: only calls spoken through the pipeline, every reply measured](docs/screenshots/measured-voice-calls.png) |

<img src="docs/screenshots/phone-board.png" width="280" align="right" alt="The service board on a phone: the median reply time, every reply of the day against the target, and the calls on the line">

The board works on a phone too, so whoever is at the counter can keep an eye on the line.

The board, orders and language-switch screens come from the demo, which replays scripted calls through the real cart, tools and database with reply times generated around the measured ones. The German call and the measured board come from a real voice evaluation run: the callers are synthesized voices, but everything the agent heard, did and said went through the live pipeline.

<br clear="right">

## How it fits together

```mermaid
flowchart TD
    caller([Caller])
    twilio[Twilio<br/>Media Streams]
    stt[Pipecat pipeline<br/>VAD, Whisper]
    llm[Ollama<br/>qwen3.5:4b]
    session{Call session<br/>cart in code}
    db[("SQLite<br/>orders, timings")]
    board[Service board]
    staff([Kitchen staff])
    tts[Voices<br/>Kokoro, Piper]
    hears([Caller hears<br/>the reply])

    caller -->|phone call| twilio
    twilio -->|audio| stt
    stt -->|transcript, state note| llm
    llm -->|tool calls| session
    session -->|order, once| db
    db --> board
    board --> staff
    session -. reply written by code .-> tts
    llm -. reply .-> tts
    tts -. audio via Twilio .-> hears

    classDef actor fill:#e3ecf7,stroke:#3d6599,color:#1d2a3a
    classDef step  fill:#eef1f4,stroke:#6b7a8c,color:#1d2a3a
    classDef store fill:#e6f1ea,stroke:#4f7a5c,color:#1d2a3a
    classDef gate  fill:#fbefd9,stroke:#b07a2a,color:#3a2a10
    classDef ext   fill:#efe7f5,stroke:#7a5a92,color:#2b1f33
    class caller,staff,hears actor
    class stt,llm,tts,board step
    class db store
    class session gate
    class twilio ext
```

Solid arrows are the order's path; dotted arrows are the agent's spoken reply. When a batch of tool calls only changed the cart, code writes the reply itself ("Zwei Hähnchen-Tacos und eine große Horchata. Noch etwas?") and the model isn't called a second time, which saves a model round trip. The browser test page takes the place of Twilio when you try it locally.

How an order is read back and confirmed, from a real German call:

```mermaid
sequenceDiagram
    autonumber
    actor C as Caller
    participant M as Model
    participant S as Call session
    participant K as Kitchen

    C->>M: "Das war's."
    Note over M,S: State note from code: the caller has finished, call read_back
    M->>S: read_back()
    S-->>C: "Ich wiederhole: zwei Hähnchen-Tacos, ... zusammen 17,75 Euro. Stimmt das so?"
    Note over S,C: Written from the cart by code, never by the model
    alt the caller changes something
        C->>M: "Ohne Zwiebeln, bitte."
        M->>S: set_modifier(no onions)
        Note over S: The cart version moves on, so confirm_order is refused until the new cart is read back
    else the caller says yes
        C->>M: "Ja, genau. Auf den Namen Lina."
        M->>S: confirm_order("Lina")
        rect rgba(176,122,42,0.10)
            S->>S: cart unchanged since the read-back?
            S->>K: order 1006, once (key = call + cart version)
        end
        S-->>C: "Danke, Lina. Ihre Bestellung 1006 ist um 12:17 Uhr abholbereit."
    end
```

## Engines

| Engine | What runs | Cost | Data |
| --- | --- | --- | --- |
| **Self-hosted** (default) | Silero voice detection, faster-whisper (small, multilingual), a model in Ollama (`qwen3.5:4b`), Kokoro for English and Spanish, Piper for German | Free | Audio and text never leave the machine |
| **OpenAI Realtime** | Speech to speech with the same tools and instructions | Paid per minute | Audio goes to OpenAI |

Both are built with [Pipecat](https://github.com/pipecat-ai/pipecat) and drive the same call session, so the cart rules and the measurements are identical. The Realtime engine is coded and import-checked in CI, but this repository hasn't run it against the paid API.

Piper is GPL-licensed, so it runs as its own small HTTP server, started with `uvx`, and never becomes a dependency of this project. Kokoro has no German voice, which is why German uses Piper; a Pipecat service switcher moves between the two voices.

## Run it

The board, with a simulated lunch service (Docker or [uv](https://docs.astral.sh/uv/)):

```bash
docker compose up --build
# or
uv run uvicorn orderline.app:app_from_env --factory --host 127.0.0.1 --port 8170
```

Open <http://127.0.0.1:8170/>. Demo mode replays scripted calls through the real cart, tools and database, with generated reply times, and the page says so. `ORDERLINE_DEMO=0` starts with an empty board for real calls.

### Logging in

Only `/twilio/*` (Twilio's webhook and media stream, protected by Twilio's signature and a short-lived token), the sign-in page, its static files and a bare `/health` are public. Everything else, the board, the REST API, recordings, the live event stream and the test-call pages and WebSocket, needs a login (an HttpOnly, SameSite=Strict session cookie).

- **Demo mode** (`ORDERLINE_DEMO=1`, the default) needs no login from `127.0.0.1`, and only there: not through a reverse proxy (any `X-Forwarded-*` header turns it off), not under other host names. `ORDERLINE_DEMO_OPEN=off` makes the demo ask for a login too; the compose file sets `any` because its port is bound to `127.0.0.1`.
- **Production** (`ORDERLINE_DEMO=0`) always requires a login. Create staff accounts first (passwords are stored as scrypt hashes in `<data dir>/users.db`):

```bash
uv run python -m orderline.users add maria        # asks for the password (min. 10 characters)
uv run python -m orderline.users set-password maria
uv run python -m orderline.users disable maria    # also ends her sessions; `enable` undoes it
uv run python -m orderline.users list
```

### Limits

The phone line protects itself: the media stream only opens with Twilio's signature and a single-use token that expires after two minutes; a call ends after 8 minutes (`ORDERLINE_MAX_CALL_SECONDS`) or after 20 s of silence following one prompt (`ORDERLINE_IDLE_SECONDS`); beyond `ORDERLINE_MAX_CONCURRENT_CALLS` (4) callers are put through to the staff phone (or hear a short message and are hung up when none is set); orders over EUR 80 or 15 items are not confirmed by the agent but held as an order in state "callback" on the board's Orders page until staff have phoned the caller; calls with a withheld number work but are shown as "Withheld number". See `.env.example` for all settings.

### Honest and safe calls

- The greeting says in German, English or Spanish that the caller is talking to an automated assistant, and "are you a person, a robot, an AI?" is answered by code (`orderline/identity.py`), never by the model.
- `confirm_order` only works after the caller has answered the read-back; a confirm in the same turn is refused.
- Opening hours, holidays and the pickup slot come from the `hours:` block in the menu YAML (`orderline/hours.py`). Out of hours the agent takes no order and says when the restaurant opens and the earliest pickup then; the model never states a time itself.
- Staff phone (`ORDERLINE_STAFF_PHONE`, `TWILIO_ACCOUNT_SID`, `ORDERLINE_TWILIO_NUMBER`): callers who ask for a person, callers over the concurrency cap and callers whose agent failed are moved to it through Twilio's REST API. If nobody answers, staff get an SMS ticket. Point the Twilio number's fallback URL at `/twilio/fallback`.
- A health check runs before the stream is connected; if the model, speech models or voice are down, the caller is dialled through to the restaurant instead. During a call each stage (transcription 8 s, model 10 s, voice 6 s) is timed; a stalled stage plays an apology in Twilio's own voice and transfers the call.
- Orders held for a callback appear in an "Needs a callback" column on the Orders page with Accept and Reject; the "Alerts off" button in the top bar turns on a beep for new ones (browsers allow sound only after a click).

### Going live

- `deploy/` has the systemd units, the Caddyfile (only `/twilio/*` and the login are public), the production settings example and the nightly restic backup with restore and drill scripts.
- `docs/operations.md` is the runbook: install, onboarding a restaurant (menu import, hours, `python -m orderline.menu_check`, the Twilio number with its voice and fallback URLs, staff users), drain-mode restarts (`python -m orderline.drain`), deploy and rollback, restore, key rotation. `GET /health/detail` (local or signed in) says whether the agent can take a call.
- `docs/legal/` is the draft legal pack in German, Spanish and English for a lawyer (DPA template, sub-processors, the TOM generated by `python -m orderline.tom`, caller notices, website privacy). Personal data is purged on a schedule and per phone number (`python -m orderline.privacy`); recording is off by default.
- `docs/testing/` is the real-phone test kit: call scripts per language, the results sheet, and `python -m orderline.pilot_results` to score the pilot gate.

### Menus, languages and the staff board

- A restaurant is one YAML file in `menus/`: dishes with numbers ("Nummer 23", "la 23"), sizes, combos with fixed contents, required choices (the combo's drink), options, a sold-out flag, opening hours and holidays. `python -m orderline.menu_import dump.txt --name .. --city .. -o draft.yaml` turns a plain-text dump into a draft that marks everything a person must check as TODO.
- Outside demo mode the app refuses to start if the menu lacks opening hours or a name, synonym or text in any active language (de, en, es), or still has a TODO.
- Every fixed sentence the caller hears (identity answer, closed, busy, transfer, apology, idle, goodbyes, held and decided orders) is in `orderline/texts/{de,en,es}.json`; a test fails on a missing key.
- The staff board speaks German, English and Spanish (`orderline/static/locales/`); each user picks a language in the top bar, and tickets show item names in it. Staff's Accept or Reject of a held order reaches the caller on the line, or by SMS with `ORDERLINE_SMS_TO_CALLERS=1`.
- `uv run python -m orderline.evaluate --engine scripted --lang de|en|es|all` scores 38 scripted conversations per language (menu numbers, combos, sizes, changes of mind, the identity question, out of hours, staff requests, code-switching, price questions) and must report 0 wrong confirmed orders. `docs/voices.md` lists what a person still has to listen to.

`python -m orderline.voice.call_eval` takes `--user` and reads the password from `ORDERLINE_PASSWORD` when the server isn't a local demo.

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

All rights reserved. The code is public so you can read it and run it locally to evaluate it; using it in another project or product needs written permission (see [`LICENSE`](LICENSE)). To use it in a project, get in touch on [Upwork](https://www.upwork.com/freelancers/~01d72a97dbfe68c2f6). Archivo is under the SIL Open Font License (`orderline/static/fonts/OFL.txt`).
