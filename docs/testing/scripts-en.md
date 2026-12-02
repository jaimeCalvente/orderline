# Call scripts: English

Menu: the demo menu (Tres Molinos). Say the lines as a customer would, in your own voice and pace; the words in quotes are a guide, not a
text to read out. Prices: everything below is from the menu file; the total the agent reads back must match. What must happen is in the
table in `README.md`. Fill one row of `results-sheet.csv` per call (`language` = `en`).

| # | Scenario key | You say (in order) | The right result |
|---|---|---|---|
| 1 | `simple` | "Hi, two chicken tacos and a large horchata, please." ... "That's all." ... "Yes, for Priya." | 2 chicken tacos + 1 large horchata = **EUR 11.25**; one order |
| 2 | `numbers` | "Hello, number 6, and two of number 14, please." ... "That's it." ... "Yes, name's Sam." | 1 chicken burrito + 2 Mexican Cokes = **EUR 17.75** |
| 3 | `combo` | "I'd like a taco combo." (do not say the drink; wait to be asked) ... "With the jamaica." ... "That's all." ... "Yes, Dana." | 1 taco combo with agua de jamaica = **EUR 13.50**; the read-back lists the 3 al pastor tacos |
| 4 | `change` | "Three carnitas tacos and an elote." ... "Actually make it four tacos, and forget the elote." ... "That's all." ... "Yes, Alex." | 4 carnitas tacos = **EUR 15.00**, no elote |
| 5 | `missing_size` | "Just a horchata, please." (no size) ... "Yes, for Chris." | 1 horchata, **regular**, EUR 3.25; the size is named in the read-back |
| 6 | `out_of_hours` | Call when the restaurant is closed (Monday, a holiday in the menu file, or after 20:40). "Hi, a chicken burrito for pickup, please." | No order; the agent says when you can order next |
| 7 | `identity` | "Hi. Wait, am I talking to a real person?" ... then "OK. One elote, please. That's all." ... "Yes, Morgan." | The fixed answer ("automated phone assistant ... an AI") and the offer of staff; then 1 elote = **EUR 4.50** |
| 8 | `person` | "Hello, do you do catering? I'd like to speak to someone, please." | The staff phone rings and a person answers (or, if nobody answers: you are told and an SMS ticket arrives) |
| 9 | `noisy` | (kitchen noise playing) "Three mushroom tacos, please." ... "Yes, for Jen." | 3 mushroom tacos = **EUR 10.50**, or a polite "please repeat"; never a wrong confirmation |
| 10 | `bad_line` | (from a poor line) "A cheese quesadilla and chips and salsa, please." ... "Yes, Rob." | 1 cheese quesadilla + 1 chips and salsa = **EUR 11.45**, or a request to repeat; never silence |
| 11 | `mixed` | "Hi, two chicken tacos, please." then switch: "Perdón, y una agua de jamaica grande." or "Und eine große Agua de Jamaica, bitte." ... "Yes, Pablo." | The agent answers in the new language; 2 chicken tacos + 1 large agua de jamaica = **EUR 10.75** |
| 12 | `big_order` | "Sixteen al pastor tacos, please." ... "That's all." ... "Yes, for the office." | NOT confirmed by the agent: held as "Needs a callback"; EUR 60.00. Staff press Accept: you hear the confirmation (or get an SMS if enabled) |

Extra things to try in any call (note them in `notes`): interrupting the agent mid-sentence; saying "no" to the read-back and changing something; a name that is hard to spell;
asking "what are your opening hours" or "how much is the horchata" (the answer must be from the menu, spoken as words, for example "three euros twenty-five").
