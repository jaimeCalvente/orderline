# Texts the caller hears: AI disclosure and recording notice

**DRAFT for review by a lawyer. Not legal advice. [OPEN] marks questions for the lawyer.**

The wording below is what the demo restaurant's files say today. Each restaurant sets its own greeting in its menu file
(`menus/<restaurant>.yaml`: `greeting` and `recording_notice`), and the fixed answers live in `orderline/texts/en.json`
(also `de.json`, `es.json`). Changing a text here means changing it there.

## 1. AI disclosure (Regulation (EU) 2024/1689, Art. 50)

Art. 50 of the AI Act concerns informing people that they are interacting with an AI system. The assistant says so at the
start of every call, in the call's language:

- German: "Tres Molinos, hallo! Hier spricht der KI-Assistent des Restaurants. Was darf ich Ihnen bringen?"
- English: "Thanks for calling Tres Molinos. This is the restaurant's AI assistant. What can I get you?"
- Spanish: "Gracias por llamar a Tres Molinos. Soy el asistente de inteligencia artificial del restaurante. ¿Qué le preparo?"

If the caller asks whether they are talking to a person, a robot or an AI, a fixed text (written by code, not by the model) answers:

- English: "I'm the automated phone assistant of Tres Molinos Taquería, an AI, not a person. If you'd rather speak to a member of staff, just say so; otherwise I'm happy to take your order."
- German: "Ich bin der automatische Sprachassistent von Tres Molinos Taquería, also kein Mensch, sondern eine künstliche Intelligenz. Wenn Sie lieber mit einem Mitarbeiter sprechen möchten, sagen Sie es einfach, sonst nehme ich gern Ihre Bestellung auf."
- Spanish: "Soy el asistente telefónico automático de Tres Molinos Taquería, una inteligencia artificial, no una persona. Si prefiere hablar con alguien del equipo, dígalo; si no, con gusto tomo su pedido."

[OPEN: does this wording satisfy Art. 50 for a phone call? From which date does the obligation apply to this use?]

## 2. Recording notice (only when recording is switched on)

Recording is **off by default** (`ORDERLINE_RECORD_CALLS=0`). When it is on, the greeting adds this sentence before the question:

- English: "This call is recorded so we can check your order; if you'd rather it wasn't, just say so."
- German: "Dieser Anruf wird aufgezeichnet, damit wir Ihre Bestellung prüfen können; wenn Sie das nicht möchten, sagen Sie es einfach."
- Spanish: "Esta llamada se graba para revisar su pedido; si prefiere que no, dígalo."

How the program behaves (from the code; not yet verified with real calls): recording starts when the call connects and the audio is kept in memory; the file is written when
the call ends. If the caller says they do not want it, the recording is stopped and nothing is written. Recordings are
deleted after `ORDERLINE_RETENTION_RECORDINGS_DAYS` (default 7).

### Germany: § 201 StGB

§ 201 of the German Criminal Code concerns the unauthorised recording of the non-publicly spoken word. It is named here as a
provision the lawyer must assess before recording is switched on in Germany.
[OPEN: Is the notice with an opt-out ("just say so") enough, or is an explicit consent needed before recording starts?
Recording starts at the connection, so the first seconds, including the notice, are in the audio buffer until the caller objects.
Should recording only start after the caller agrees?]

### Spain: AEPD

The Spanish data protection authority (AEPD) publishes guidance on information to data subjects and on recording calls.
It is named here as the source the lawyer should apply for a Spanish pilot.
[OPEN: required content and form of the information (Art. 13 GDPR, layered information), legal basis for recording, retention.]

## 3. Information under Art. 13 GDPR

The calls do not currently play the full data-protection information; `website-privacy.md` is the text for the restaurant's website.
[OPEN: is a spoken sentence pointing to the website, or an SMS with a link, needed? A proposal for a sentence: "Information on data protection is on our website."]
