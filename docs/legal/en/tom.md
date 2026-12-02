# Technical and organisational measures (Art. 32 GDPR) for Orderline

**DRAFT for review by a lawyer. Not legal advice. [OPEN] marks questions for the lawyer.**

Generated from Orderline's configuration (`python -m orderline.tom`). The values come from the program; regenerate after changing the configuration.

## 1. Access control

- The service board, the API, recordings and the test-call pages require a login; only `/twilio/*` (protected by Twilio's signature and a short-lived token), the sign-in page, static files and a minimal `/health` are public.
- Passwords are stored as scrypt hashes (N=32768, r=8, p=1, random salt); at least 10 characters.
- Sessions: a random token in an HttpOnly cookie (SameSite=Strict, Secure on https); only its SHA-256 is stored; lifetime 12 h; disabling an account or changing its password ends all its sessions.
- Sign-in attempts are throttled (5 failures per client and username in 5 minutes, then 429).
- Deleting a caller's data is limited to admin accounts; accounts are managed with `python -m orderline.users`.
- Requests from other web sites (Origin check) are refused.

## 2. Transfer and input control

- Telephony runs through Twilio. The media stream only opens with a valid Twilio signature and a single-use token (valid 120 s) for that very call.
- TLS is terminated by the web server in front (example configuration `deploy/Caddyfile`); the application itself only listens locally.
- Speech recognition, language model and voice run locally on the server (faster-whisper, Ollama, Kokoro/Piper): audio and text do not go to a model provider.
- Orders are stored exactly once (idempotency key) and only after the read-back and the caller's explicit confirmation.
- Staff decisions on held orders are noted in the call's timeline.

## 3. Data minimisation, retention and deletion

- What is stored: the phone number (if sent), the name for pickup, the order, the conversation as text, tool calls and reply timings.
- Call recording: **off** (`ORDERLINE_RECORD_CALLS`).
- Retention (configurable, purged automatically every day): recordings 7 days, conversation text and call records 30 days, orders 90 days.
- Deletion for one phone number: `python -m orderline.privacy delete-phone` or the Privacy page (admins); it removes calls, conversation, recordings and orders.
- Logs: level INFO; phone numbers and names are redacted before they are written.

## 4. Availability and resilience

- Before connecting, a health check tests that the model and speech services are ready; otherwise the caller is put through to the restaurant (no transfer number configured: a message and a hang-up). Twilio fallback URL: `/twilio/fallback`.
- Per-stage time limits (recognition 8 s, model 10 s, voice 6 s) send the call to staff; a call lasts at most 480 s, idle limit 20 s, at most 4 calls at once.
- Daily backup of the SQLite databases, encrypted (restic) to EU storage, with a restore drill (`deploy/backup/`).

## 5. Sub-processors and data flows

- Twilio (telephony, call media, optional SMS) - always.
- Model provider: none (local models).
- Server hosting: [OPEN] Provider and location are still to be decided.
- See `subprocessors.md`.

## 6. Not implemented (open for the lawyer)

- [OPEN] Encryption of the SQLite files at rest: not done by the application; possible through disk encryption of the server.
- [OPEN] A general audit log of staff actions: none (only decisions on held orders, in the call timeline).
- [OPEN] Multi-factor sign-in: none.
- [OPEN] Roles: only 'staff' and 'admin'.
