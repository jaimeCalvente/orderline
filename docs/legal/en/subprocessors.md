# Sub-processors and data flows

**DRAFT for review by a lawyer. Not legal advice. [OPEN] marks questions for the lawyer.**

| Sub-processor | What it does | Personal data it sees | When | Location |
|---|---|---|---|---|
| Twilio | Telephony: receives the call, carries the call audio to the server, moves the call to the restaurant's phone, sends SMS | caller's phone number, the call audio, SMS texts (staff tickets; optionally the decision for the caller) | always | [OPEN: processing regions, safeguards] |
| Server hosting provider: [to be named] | Runs the application, the database and the local models | everything the application stores (see the DPA) | always | [OPEN] |
| Backup storage: [to be named] | Holds the nightly backup of the databases, encrypted before upload (restic) | the databases, encrypted; the provider cannot read them | always, if backups are switched on | [OPEN: EU region] |
| OpenAI | Speech-to-speech model | the live call audio and its transcript | **only** if `ORDERLINE_ENGINE=realtime` is set; **not** in the default configuration | [OPEN] |

Components that run on the server itself and are therefore **not** sub-processors: speech recognition (faster-whisper),
the language model (Ollama with the configured model), the voices (Kokoro, Piper) and Silero voice detection.

With the default (local) configuration no call audio or text is sent to a model provider.
[OPEN: how changes to this list are announced to the restaurant.]
