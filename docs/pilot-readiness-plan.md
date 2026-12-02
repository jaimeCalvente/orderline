# Orderline: pilot-readiness development plan

Branch: `feature/pilot-readiness` (from `main` @ 319b6ed)
Goal: bring Orderline from "demo-ready" to **ready for real-phone testing** with pilot restaurants in Germany and Spain, taking orders in **German, English and Spanish**.
Status: plan only. Development starts when the owner gives the go.

"Ready for testing" means: every Must item below is merged with passing tests, the agent and the staff board work in all three languages, the legal pack is drafted for a lawyer's review, and the server deployment and test kit are in place. Tuning on real 8 kHz phone audio (M6) is the testing phase that follows; its pass gate is at the end of this document.

## Summary

| Phase | Content | Effort |
|---|---|---|
| 0 | Owner prerequisites (number, restaurants, lawyer, server) | owner, in parallel |
| 1 | Lock it down (M1, M2, M9) | 2–3 d |
| 2 | Honest and safe calls (M3, M11, M7, M4, M5) | 4.5–6.5 d |
| 3 | Real menus and trilingual (M10 + DE/EN/ES) | 3–5 d |
| 4 | GDPR and legal pack (M8) | 2 d + lawyer |
| 5 | Deployment and test kit (M12) | 1.5–2 d |
| **Total before testing** | | **≈ 2.5–4 weeks** |
| Next | Real-phone tuning and test run (M6), 30–50 scripted calls per language | 1–2 d tuning + test days |

Each phase lands as its own pull request into `feature/pilot-readiness` (or a series of commits on it), with tests, so the branch stays green.

## Phase 0: what the owner must provide

- **Twilio account upgraded** with a German local number (German address and business documents, regulatory bundle) and, for Spain, a Spanish number. Media Streams enabled.
- **One or two pilot restaurants** with a real menu (PDF or photo), opening hours, pickup times, and a staff phone that can take transferred calls.
- **A data-protection lawyer** for the AVV, the AI and recording notices, and the TOM.
- **Server**: an EU box that runs Ollama `qwen3.5:4b` (or 9b, S7), Whisper and the TTS with acceptable latency. CPU-only is likely too slow for p95 targets; decide between a GPU server (e.g. Hetzner GEX45) or a hybrid with an EU-hosted model API.
- **Voice choice** per language, approved by listening (Kokoro EN/ES, Piper `de_DE-thorsten-medium` or a better German voice, S9).

## Phase 1: lock it down

| # | Work | Files | Acceptance |
|---|---|---|---|
| M1 | Only `/twilio/*` is public. Board, REST API, recordings and the demo page require login (session cookie, hashed passwords, user CLI). Bind the board to a separate path or port that Caddy protects as well. | `orderline/app.py:118-210`, `orderline/board.py` | Tests: every non-Twilio route returns 401/redirect without a session; recordings are not reachable by URL guessing. |
| M2 | Authenticate the media-stream WebSocket: validate the Twilio signature on the HTTP upgrade and require a short-lived HMAC token passed as a `<Parameter>` from the TwiML that started the stream. | `orderline/voice/routes.py:107-126`, `orderline/app.py` | Tests: upgrade without a valid token or signature is closed before any audio is processed. |
| M9 | Abuse limits: max call length 8 min, idle timeout 20 s with one prompt before hang-up, a cap on concurrent calls (extra callers hear a short message and are transferred), orders over €80 or over 15 items need a staff callback before confirmation, withheld numbers allowed but flagged on the board. | `orderline/session.py`, `orderline/cart.py`, `orderline/config.py` | Tests for each limit with simulated sessions. |

## Phase 2: honest and safe calls

| # | Work | Files | Acceptance |
|---|---|---|---|
| M3 | AI disclosure (EU AI Act Art. 50) in the greeting in the call's language. A code-written, honest answer when the caller asks "Bist du ein Mensch / Roboter / KI?", "are you a person?", "¿eres una persona?": the agent says it is an automated assistant of the restaurant and offers staff. Remove " mensch" from `STAFF_PHRASES`, so that question does not trigger a transfer by mistake. Forbid in the prompt any claim of being made by a named company or being a person (the demo once said "Ich bin ein Assistent von Google"). | `orderline/prompt.py`, `orderline/session.py` | Tests: greeting contains the disclosure in each language; the identity question gets the fixed answer; an eval case checks the model never claims to be human or from Google/OpenAI. |
| M11 | Confirm an order only after a caller utterance that follows the read-back (`_tool_confirm_order` checks a "read-back done, then caller said yes" state). | `orderline/tools.py` | Test: a `confirm_order` call in the same turn as `read_back` is refused. |
| M7 | Structured opening hours and pickup slots in the restaurant YAML (incl. holidays). The agent refuses orders out of hours and offers the next possible pickup time; promised times come from code, not the model. | `menus/*.yaml`, `orderline/menu.py`, `orderline/cart.py` | Tests: order at closing time −5 min and on a holiday; quoted pickup time always comes from the slot calculator. |
| M4 | Never leave a caller in silence. Twilio fallback URL that dials the restaurant; a health check before `<Connect>` (model, STT, TTS warm); per-stage timeouts; an in-call watchdog that, after N seconds without agent audio, says a short apology (pre-rendered audio per language) and transfers. | `orderline/app.py`, `orderline/session.py` | Tests: stop Ollama / Whisper / TTS in turn during a simulated call; the caller always hears the apology and gets transferred within the limit. |
| M5 | A real transfer: TwiML `<Dial>` to the restaurant's number (via the Twilio REST API updating the live call), or, when nobody picks up, an SMS ticket. On the board: audible alert plus Accept / Reject for orders that need staff. | `orderline/session.py`, `orderline/board.py`, `orderline/events.py` | Tests with mocked Twilio REST client; manual check that the board alert plays. |

## Phase 3: real menus and trilingual (DE / EN / ES)

| Work | Detail | Acceptance |
|---|---|---|
| M10 Real menus | Menu schema with item numbers ("Nummer 23", "la 23"), sizes, combos/menus, required and optional modifiers, sold-out flag. A menu import helper (from a text/PDF dump into YAML, then human-checked). | Import of one real pilot menu; cart tests for numbers, combos and sizes. |
| Menu translations | Every item, size and modifier has DE/EN/ES names and synonyms; prices only from the YAML. The agent never improvises dish names or prices. | Startup fails if an active language is missing a translation; eval case: a price question is answered from data only. |
| Caller language | Detect the language from the first utterances (Whisper language ID), keep it for the call, allow a switch when the caller switches. The S3 fix belongs here: the Whisper prompt is built from the active restaurant's menu, not the hard-coded "Tres Molinos" text (`orderline/voice/stt.py:57`). | Tests with DE, EN, ES and mixed fixtures. |
| Fixed texts per language | Greeting with AI disclosure, "are you a person?" answer, out-of-hours message, transfer and apology messages, order confirmation SMS (S6 if enabled): reviewed texts per language, pre-rendered where they are fixed. | One reviewed text file per language; no missing keys. |
| Voices | One tested voice per language; German may move from Piper thorsten to a better voice (S9) after a listening test. | Listening test notes in `docs/voices.md`. |
| Staff board i18n | Board strings into `locales/{de,en,es}.json`, per-user language switch; order tickets show item names in the staff language whatever language the caller used. | No hard-coded strings left; screenshots in all three languages. |
| Evaluation sets | `evaluation/` scripted conversations per language (≥ 30 each), incl. numbers, combos, changes of mind, identity question, out of hours. | `orderline evaluate --lang de|en|es`: 0 wrong confirmed orders on the synthetic sets. |

## Phase 4: GDPR and legal pack (M8)

Code:
- Retention purge (orders, transcripts, recordings) with configurable days; deletion of all data for a phone number (DSAR).
- loguru at INFO in production with phone numbers and names redacted.
- Recording **off** by default for the pilot; transcripts kept only as long as needed to resolve complaints.

Docs in `docs/legal/` (DE, ES, EN), drafts for the lawyer:
- AVV / DPA (Art. 28 GDPR) and sub-processor list (Twilio, hosting, any model API).
- TOM, generated from the actual configuration.
- Caller notice text: AI disclosure (AI Act Art. 50) and, if recording is ever turned on, §201 StGB (DE) / AEPD (ES) wording.
- Privacy text for the restaurant's website.

Acceptance: purge and DSAR deletion tested; pack sent to the lawyer; no live pilot before sign-off.

## Phase 5: deployment and test kit (M12)

- systemd units (or compose) for the app, Ollama and Piper/Kokoro; model warm-up at boot; health endpoint used by the Twilio pre-check (M4) and an uptime monitor.
- Nightly SQLite backup to EU storage, with a restore drill.
- Caddy with TLS in front; only `/twilio/*` public.
- Pilot runbook `docs/operations.md`: onboarding a restaurant (menu import, hours, numbers, staff users), drain-mode restarts (S10 minimal), rollback.
- Real-phone test kit for M6: call scripts per language (simple order, numbers, combo, change of mind, size missing, out of hours, identity question, "talk to a person", noisy kitchen background, bad line, mixed language), and a results sheet.

## Pilot gate (the testing phase that follows this branch)

M6: 30–50 scripted real calls per language over real 8 kHz phone lines, then VAD and Whisper tuning, then a second run. The pilot may go live only if:

- **0 wrong confirmed orders** (wrong item, size, quantity or price on a confirmed ticket);
- every caller who asks for a person reaches staff or gets an SMS ticket;
- the AI disclosure is heard on every call and the identity answer is always honest;
- no call ends in silence when a component is stopped (M4 drill);
- p95 response latency is measured per language and accepted by the owner (S1 is the follow-up if it is not).

## After the pilot starts (Shoulds, not in this branch)

S1 latency (chunked read-back, code-confirm); S2 concurrency (shared Kokoro, Whisper workers, `OLLAMA_NUM_PARALLEL`); S3 full multi-tenant; S4 monitoring; S5 kitchen printer (Star CloudPRNT / Epson); S6 SMS confirmation; S7 accuracy (qwen3.5:9b, ask instead of guess); S8 staff admin (sold out, delay, cancel/no-show); S9 better German voice if not done in phase 3; S10 drain-mode deploys.
