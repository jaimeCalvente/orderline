# Voices: what is in use and what a person still has to listen to

No voice has been chosen by listening yet. This page records what the code uses today, so a listening test can start
from it. Nothing here was heard by the person who wrote it: models cannot be downloaded in the development
environment, so every judgement below is still to be made.

## In use today

| Language | Voice | Where it runs | Set in |
|---|---|---|---|
| German | Piper `de_DE-thorsten-medium` | its own local HTTP server (`ORDERLINE_PIPER_URL`), GPL licence kept out of this project | `ORDERLINE_PIPER_VOICE` |
| English | Kokoro `af_heart` | in the app process (`kokoro-onnx`) | `KOKORO_VOICES` in `orderline/voice/pipeline.py` |
| Spanish | Kokoro `ef_dora` | in the app process | `KOKORO_VOICES` in `orderline/voice/pipeline.py` |
| Any, when the agent itself has failed or no stream was started | Twilio's own text-to-speech for `de-DE`, `en-US`, `es-ES` (the default voice of each) | Twilio, from a `<Say>` in the TwiML | `SAY_LANGUAGES` in `orderline/transfer.py` and `orderline/voice/routes.py` |

The Twilio voice speaks the busy, "assistant not available", transfer, apology and "nobody answered" lines
(`orderline/texts/*.json`), because those lines must work when our own voice is the thing that broke. The plan's idea of
pre-rendered audio files was not built; Twilio's voice replaces it.

Speech recognition is faster-whisper `small` (`ORDERLINE_WHISPER_MODEL`), with the active menu's dish names as its prompt.

## What needs a human listening test

Run these with a native speaker of each language, on a real phone line (8 kHz, mu-law), not through speakers:

1. **German voice.** Is `thorsten-medium` acceptable for a restaurant? Does it say the fixed sentences naturally
   (`orderline/texts/de.json`, the read-back in `orderline/cart.py`), numbers and prices ("zusammen 31,25 Euro", "um 13:05
   Uhr"), and dish names such as "Hähnchen-Taco" and "Nachos mit Guacamole"? Try a better German voice (plan item S9) if not.
2. **English voice.** Is `af_heart` (an American voice) right for callers in Germany and Spain? Check "Order 1001 will be
   ready at 1:05 pm" and the identity answer. Consider a British voice.
3. **Spanish voice.** Is `ef_dora` (Latin-American or Castilian?) acceptable for a Spanish pilot? Check
   "estará listo a las 13:05" and the dish names ("Taco al pastor", "Totopos con salsa").
4. **Twilio's voices.** Are the default `de-DE`, `en-US` and `es-ES` voices good enough for the apology and transfer lines,
   or should a named Polly/Neural voice be set on the `<Say>`? Is the speed right?
5. **Switching.** When the caller changes language the voice changes too (Piper for German, Kokoro otherwise): is the
   change audible and acceptable? Does the first sentence after the switch come in the right voice?
6. **Sentence by sentence.** Code-written replies are sent to the voice one sentence at a time so the first sentence starts
   early. Does that sound natural, or choppy, on each voice?
7. **Barge-in.** Does the voice stop quickly when the caller talks over it, and does the Twilio line clear its buffer?
8. **Reviewed texts.** `orderline/texts/{de,en,es}.json` say "reviewed by: pending a native speaker". Each language's
   sentences need a native reader's approval (wording, politeness, gender-neutral Spanish) before a pilot.

9. **Numbers, times and prices are said as words.** Every string on its way to a voice goes through `orderline/spoken.py`
   first ("13:05 Uhr" becomes "dreizehn Uhr fünf", "12,50 Euro" becomes "zwölf Euro fünfzig", "las 13:00" becomes
   "las trece", "a la una" for one o'clock, "twelve thirty p m"). The listening test must confirm, per voice, that times,
   prices, quantities and order numbers ("Bestellung eintausendeins") are spoken correctly and sound natural, including
   the Twilio `<Say>` lines, and that no digit is ever read out one by one. Spanish quantities in the model's own
   words ("1 horchata") can come out as "un horchata" (gender); the code-written read-back uses words already.

Write the outcome here (voice chosen, speed, anything to change) and change the setting above to match.
