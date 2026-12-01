# Voice evaluation: self-hosted engine (qwen3.5:4b)

2026-12-01. 14 scripted calls spoken into the browser call endpoint in real time (caller voices: Kokoro for English and Spanish, Piper for German), scored from the app's own record.

**7 of 14 calls passed** (final cart, outcome, total).

| Measure | Median | 95th percentile |
|---|---|---|
| Round trip at the client: caller's audio ends to first agent audio | 1680 ms | 5800 ms |
| Reply time measured by the server | 1810 ms | 5934 ms |

Where a typical reply's time goes (server medians): transcription (including the end-of-speech wait) 427 ms, model 650 ms, cart tools 5 ms, first audio from the voice 483 ms.

Interruptions: 2, agent audio stopped a median of 203 ms after the caller started talking over it.

## Calls that failed

- `marisol-spanish-then-english`: cart, subtotal. Cart [('al-pastor-taco', 3, None, ()), ('carnitas-burrito', 1, None, ()), ('horchata', 1, 'large', ())], expected [('al-pastor-taco', 3, None, ('no-onion',)), ('carnitas-burrito', 1, None, ()), ('horchata', 2, 'large', ())].
  - agent: Tres Molinos, hallo! Dieser Anruf wird aufgezeichnet, damit wir Ihre Bestellung prüfen können; wenn Sie das nicht möchten, sagen Sie es einfach. Was darf es sein?
  - caller: Hola, quiero tres tacos al pastor y una horchata grande.
  - agent: Tres tacos al pastor y una horchata grande. ¿Algo más?
  - caller: La voy a en los tacos, Actualli, Camuedotis in English, Muse bands ordering tour.
  - agent: No puedo añadir guacamole a los tacos al pastor. ¿Le gustaría agregar queso o salsa extra?
  - caller: Carnitas burrito and Maccate or Chata TW.
  - agent: Un burrito de carnitas. ¿Algo más?
  - caller: Tazid.
  - agent: Le repito: tres tacos al pastor, una horchata grande y un burrito de carnitas, 27,00 euros en total, listo en unos 20 minutos. ¿Es correcto?
  - caller: Just touch rigged, it's for Marisol.
  - agent: Thanks, Marisol. Order 1001 will be ready at 12:08 pm. See you soon!
- `jen-simple-english`: outcome. Cart [('agua-de-jamaica', 1, 'regular', ()), ('chicken-quesadilla', 1, None, ('add-guacamole',)), ('chicken-taco', 2, None, ())], expected [('agua-de-jamaica', 1, 'regular', ()), ('chicken-quesadilla', 1, None, ('add-guacamole',)), ('chicken-taco', 2, None, ())].
  - agent: Tres Molinos, hallo! Dieser Anruf wird aufgezeichnet, damit wir Ihre Bestellung prüfen können; wenn Sie das nicht möchten, sagen Sie es einfach. Was darf es sein?
  - caller: Why can I get two chicken tacos?
  - caller: And a Chicken quesadilla with guac.
  - agent: Two chicken tacos and one chicken quesadilla with guacamole. Anything else?
  - caller: A regular Jamaica, please. That's all.
  - agent: So that's two chicken tacos, one chicken quesadilla with guacamole and one regular agua de jamaica: €20.50 in total, ready in about 20 minutes. Is that right?
  - caller: Yep, names Jen.
  - agent: So that's two chicken tacos, one chicken quesadilla with guacamole and one regular agua de jamaica: €20.50 in total, ready in about 20 minutes. Is that right?
- `rob-changes-his-mind`: cart, outcome. Cart [('carnitas-taco', 3, None, ()), ('chicken-burrito', 1, None, ()), ('elote', 2, None, ()), ('mexican-coke', 2, None, ())], expected [('carnitas-taco', 3, None, ()), ('chicken-burrito', 1, None, ('bowl',)), ('elote', 2, None, ('no-chili',)), ('mexican-coke', 2, None, ())].
  - agent: Tres Molinos, hallo! Dieser Anruf wird aufgezeichnet, damit wir Ihre Bestellung prüfen können; wenn Sie das nicht möchten, sagen Sie es einfach. Was darf es sein?
  - caller: Okay so.
  - caller: Four Carnitas tacos, two elotes and three Mexican coques.
  - agent: Four carnitas tacos, two elotes and three Mexican Cokes. Anything else?
  - caller: Actually drop one of the coques.
  - caller: And no chili on the elotes.
  - agent: Now two Mexican Cokes. Anything else?
  - caller: Oh, and a chicken burrito as a bowl.
  - caller: That's everything.
  - agent: So that's four carnitas tacos, two elotes, two Mexican Cokes and one chicken burrito: €41.75 in total, ready in about 20 minutes. Is that right?
  - caller: Wait, make it three Carnitas tacos, not four.
  - agent: Now three carnitas tacos. Anything else?
  - caller: Perfect Rob.
  - agent: So that's three carnitas tacos, two elotes, two Mexican Cokes and one chicken burrito: €38.00 in total, ready in about 20 minutes. Is that right?
- `not-on-the-menu`: cart, subtotal. Cart [('cheese-quesadilla', 1, None, ()), ('horchata', 1, 'large', ())], expected [('cheese-quesadilla', 1, None, ()), ('horchata', 1, 'regular', ())].
  - agent: Tres Molinos, hallo! Dieser Anruf wird aufgezeichnet, damit wir Ihre Bestellung prüfen können; wenn Sie das nicht möchten, sagen Sie es einfach. Was darf es sein?
  - caller: Can I get a large pepperoni pizza?
  - agent: Sorry, we don't have pepperoni pizza here. We do tacos, burritos, quesadillas, and drinks. What would you like?
  - caller: Find a cheese quesadilla then.
  - caller: Large horchata too.
  - agent: One cheese quesadilla and one large horchata. Anything else?
  - caller: Actually make the horchata irregular.
  - caller: That's all.
  - agent: So that's one cheese quesadilla and one large horchata: €11.75 in total, ready in about 20 minutes. Is that right?
  - caller: Yes, Sam.
  - agent: Thanks, Sam. Order 1004 will be ready at 12:14 pm. See you soon!
- `two-kinds-of-the-same-taco`: cart, subtotal. Cart [('al-pastor-taco', 3, None, ('add-cheese', 'no-cilantro'))], expected [('al-pastor-taco', 2, None, ()), ('al-pastor-taco', 2, None, ('add-cheese', 'no-cilantro'))].
  - agent: Tres Molinos, hallo! Dieser Anruf wird aufgezeichnet, damit wir Ihre Bestellung prüfen können; wenn Sie das nicht möchten, sagen Sie es einfach. Was darf es sein?
  - caller: To Al Pastor Tacos.
  - caller: And two more Al pastor with no cilantro.
  - agent: One al pastor taco with no cilantro and two al pastor tacos with no cilantro. Anything else?
  - caller: Add cheese to the ones without cilantro.
  - agent: Now three al pastor tacos with cheese and with no cilantro. Anything else?
  - caller: Nope.
  - agent: So that's three al pastor tacos with cheese and with no cilantro: €13.50 in total, ready in about 20 minutes. Is that right?
  - caller: Correct, Priya.
  - agent: Thanks, Priya. Order 1005 will be ready at 12:15 pm. See you soon!
- `diego-english-then-spanish`: cart, outcome, subtotal. Cart [('chicken-quesadilla', 1, None, ('add-guacamole',)), ('horchata', 1, 'regular', ())], expected [('chicken-quesadilla', 1, None, ('add-guacamole',)), ('chicken-taco', 2, None, ('no-onion',)), ('horchata', 1, 'regular', ())].
  - agent: Tres Molinos, hallo! Dieser Anruf wird aufgezeichnet, damit wir Ihre Bestellung prüfen können; wenn Sie das nicht möchten, sagen Sie es einfach. Was darf es sein?
  - caller: Hey, one chicken quesadilla with guacamole.
  - agent: One chicken quesadilla with guacamole. Anything else?
  - caller: Das tacos de pollo since sebala.
  - agent: Could you please repeat that? I didn't catch "tacos de pollo" or anything else. What would you like to order?
  - caller: Why you know horchata normal?
  - agent: Could you please repeat that? I didn't catch "horchata normal" or anything else. What would you like to order?
  - caller: Si Diego.
  - agent: One regular horchata. Anything else?
- `jonas-german-changes`: cart, subtotal. Cart [('carnitas-taco', 3, None, ('no-onion',)), ('chicken-burrito', 1, None, ('add-guacamole',)), ('chicken-burrito', 1, None, ('no-beans',))], expected [('carnitas-taco', 4, None, ('no-onion',)), ('chicken-burrito', 1, None, ('add-guacamole', 'bowl'))].
  - agent: Tres Molinos, hallo! Dieser Anruf wird aufgezeichnet, damit wir Ihre Bestellung prüfen können; wenn Sie das nicht möchten, sagen Sie es einfach. Was darf es sein?
  - caller: 3 Carnitas-Tacos ohne Zwiebeln und einen Hähnchenburrito mit guacamole, bitte.
  - agent: Drei Carnitas-Tacos ohne Zwiebeln und ein Hähnchen-Burrito mit Guacamole. Noch etwas?
  - caller: Ach, macht doch viel Tacos.
  - caller: Und den Burrito bitte als Bohnen.
  - agent: Ein Hähnchen-Burrito ohne Bohnen. Noch etwas?
  - caller: 9.
  - caller: Das ist alles.
  - agent: Ich wiederhole: drei Carnitas-Tacos ohne Zwiebeln, ein Hähnchen-Burrito mit Guacamole und ein Hähnchen-Burrito ohne Bohnen, zusammen 34,25 Euro, abholbereit in etwa 20 Minuten. Stimmt das so?
  - caller: Passt!
  - caller: Jonas.
  - agent: Danke, Jonas. Ihre Bestellung 1007 ist um 12:18 Uhr abholbereit. Bis gleich!
