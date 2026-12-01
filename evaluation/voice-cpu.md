# Voice evaluation: self-hosted engine (qwen3.5:4b)

2026-12-01. 14 scripted calls spoken into the browser call endpoint in real time (caller voices: Kokoro for English and Spanish, Piper for German), scored from the app's own record.

**9 of 14 calls passed** (final cart, outcome, total).

| Measure | Median | 95th percentile |
|---|---|---|
| Round trip at the client: caller's audio ends to first agent audio | 3599 ms | 9042 ms |
| Reply time measured by the server | 3742 ms | 9206 ms |

Where a typical reply's time goes (server medians): transcription (including the end-of-speech wait) 2168 ms, model 937 ms, cart tools 5 ms, first audio from the voice 455 ms.

Interruptions: 6, agent audio stopped a median of 206 ms after the caller started talking over it.

## Calls that failed

- `marisol-spanish-then-english`: cart, outcome, subtotal. Cart [('al-pastor-taco', 1, None, ()), ('al-pastor-taco', 3, None, ('no-onion',)), ('carnitas-burrito', 1, None, ()), ('horchata', 1, 'large', ())], expected [('al-pastor-taco', 3, None, ('no-onion',)), ('carnitas-burrito', 1, None, ()), ('horchata', 2, 'large', ())].
  - agent: Tres Molinos, hallo! Dieser Anruf wird aufgezeichnet, damit wir Ihre Bestellung prüfen können; wenn Sie das nicht möchten, sagen Sie es einfach. Was darf es sein?
  - caller: Hola, quiero tres tacos al pastor y una horchata grande.
  - agent: Ich habe drei Tacos al Pastor und eine große Horchata in den Warenkorb gelegt. Was noch dazu?
  - caller: En Cebolla en los tacos, Actualli, Camuedotis in English, Muse bands ordering tour.
  - agent: Ich habe drei Tacos al Pastor und
  - agent: He añadido cebolla a los tacos al pastor. ¿Hay algo más?
  - caller: Carnitas Burrito and Maccateor Chata TW.
  - agent: He añadido un carnitas burrito. ¿Hay algo más?
  - caller: Tatzid.
  - agent: He añadido otro taco al pastor. ¿Hay algo más?
  - caller: Just touch rigged, it's for Marisol.
  - agent: Le repito: tres tacos al pastor sin cebolla, una horchata grande, un burrito de carnitas y un taco al pastor, 30,75 euros en total, listo en unos 20 minutos. ¿Es correcto?
- `rob-changes-his-mind`: cart, outcome, subtotal. Cart [('carnitas-taco', 3, None, ()), ('chicken-burrito', 1, None, ('bowl',)), ('elote', 2, None, ()), ('mexican-coke', 3, None, ())], expected [('carnitas-taco', 3, None, ()), ('chicken-burrito', 1, None, ('bowl',)), ('elote', 2, None, ('no-chili',)), ('mexican-coke', 2, None, ())].
  - agent: Tres Molinos, hallo! Dieser Anruf wird aufgezeichnet, damit wir Ihre Bestellung prüfen können; wenn Sie das nicht möchten, sagen Sie es einfach. Was darf es sein?
  - caller: Queso, 4 Carnitas tacos, 2 elotes, 3 mexikanische Coke.
  - agent: Ich habe Ihre Bestellung hinzugefügt: eine Käse-Quesadilla, vier Carnitas-Tacos, zwei Elotes und drei Mexikanische Colas. Was noch dazu?
  - caller: Eigentlich drop one of the coques and no chili on the elotes.
  - agent: Ich habe die Käse-Quesadilla entfernt und den Chili auf den Elotes weggelassen. Was noch dazu?
  - caller: Oh, and a Chicken burrito as a bowl.
  - agent: Ich habe den Hähnchen-Burrito hinzugefügt; "als Schüssel" ist eine Option, die ich noch hinzufügen muss. Was noch dazu?
  - caller: Das ist alles.
  - agent: Ich habe einen Hähnchen-Burrito als Schüssel hinzugefügt. Das ist Ihre Bestellung: vier Carnitas-Tacos, zwei Elotes ohne Chili, drei Mexikanische Colas und ein Hähnchen-Burrito als Schüssel. Richtig?
  - agent: Ich wiederhole: vier Carnitas-Tacos, zwei Elotes, drei Mexikanische Colas und ein Hähnchen-Burrito als Bowl, zusammen 45,25 Euro, abholbereit in etwa 20 Minuten. Stimmt das so?
  - caller: Waite, make it three carnitas tacos, not four.
  - agent: Ich habe die Anzahl der Carnitas-Tacos auf drei geändert. Was noch dazu?
  - caller: Perfect Rob.
  - agent: Ich wiederhole: drei Carnitas-Tacos, zwei Elotes, drei Mexikanische Colas und ein Hähnchen-Burrito als Bowl, zusammen 41,50 Euro, abholbereit in etwa 20 Minuten. Stimmt das so?
- `not-on-the-menu`: cart, subtotal. Cart [('cheese-quesadilla', 1, None, ('add-guacamole', 'extra-salsa')), ('horchata', 1, 'regular', ())], expected [('cheese-quesadilla', 1, None, ()), ('horchata', 1, 'regular', ())].
  - agent: Tres Molinos, hallo! Dieser Anruf wird aufgezeichnet, damit wir Ihre Bestellung prüfen können; wenn Sie das nicht möchten, sagen Sie es einfach. Was darf es sein?
  - caller: Can I get a large pepperoni pizza?
  - agent: Sorry, we don't have pepperoni pizza here. We do tacos, burritos, quesadillas, and some sides like chips and salsa or guacamole. Would you like to order something from our menu?
  - caller: Fine a cheese quesadilla then. Large horchata too.
  - agent: Got it: one cheese quesadilla with guacamole and extra salsa, plus a large horchata. Anything else?
  - caller: Actually make the horchata irregular. That's all.
  - agent: So that's one cheese quesadilla with guacamole and extra salsa, plus a regular horchata: €12.25 in total, ready in about 20 minutes. Is that right?
  - caller: Yes, Sam.
  - agent: Thanks, Sam. Order 1004 will be ready at 10:57 am. See you soon!
- `diego-english-then-spanish`: cart, outcome, subtotal. Cart [('chicken-quesadilla', 2, None, ('add-guacamole',))], expected [('chicken-quesadilla', 1, None, ('add-guacamole',)), ('chicken-taco', 2, None, ('no-onion',)), ('horchata', 1, 'regular', ())].
  - agent: Tres Molinos, hallo! Dieser Anruf wird aufgezeichnet, damit wir Ihre Bestellung prüfen können; wenn Sie das nicht möchten, sagen Sie es einfach. Was darf es sein?
  - caller: Hey, one Chicken quesadilla with guacamole.
  - agent: Gut, eine Hähnchen-Quesadilla mit Avocado dazu. Was noch?
  - caller: Das tacos de pollo cencebala, poor favor.
  - agent: Gut, eine weitere Hähnchen-Quesadilla mit Avocado dazu. Was noch?
  - caller: Why you know Horchata normal, easy to do.
  - agent: Ich habe eine normale Horchata hinzugefügt. Was noch?
  - caller: Si Diego.
  - agent: I've added a regular Horchata to your order. What else would you like?
- `jonas-german-changes`: cart. Cart [('carnitas-taco', 4, None, ('no-onion',)), ('chicken-burrito', 1, None, ('add-guacamole',))], expected [('carnitas-taco', 4, None, ('no-onion',)), ('chicken-burrito', 1, None, ('add-guacamole', 'bowl'))].
  - agent: Tres Molinos, hallo! Dieser Anruf wird aufgezeichnet, damit wir Ihre Bestellung prüfen können; wenn Sie das nicht möchten, sagen Sie es einfach. Was darf es sein?
  - caller: 3 Carnitas-Tacos und Zwiebeln und ein Hähnchenburrito mit guacamole, bitte.
  - agent: Ich habe drei Carnitas-Tacos ohne Zwiebeln und ein Hähnchenburrito mit Guacamole in den Warenkorb gelegt. Was noch dazu?
  - caller: Ach, mach doch vier Tacos, und den Burrito bitte als Bohn.
  - agent: Ich habe vier Carnitas-Tacos ohne Zwiebeln hinzugefügt. Was noch?
  - caller: Nein, das ist alles.
  - agent: Ich wiederhole: vier Carnitas-Tacos ohne Zwiebeln und ein Hähnchen-Burrito mit Guacamole, zusammen 27,25 Euro, abholbereit in etwa 20 Minuten. Stimmt das so?
  - caller: Passt Jonas?
  - agent: Danke, Jonas. Ihre Bestellung 1007 ist um 11:02 Uhr abholbereit. Bis gleich!
