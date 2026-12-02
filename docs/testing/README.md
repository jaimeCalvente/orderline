# Real-phone test kit (plan item M6)

The pilot may go live only after 30 to 50 scripted real calls per language over real phone lines, then tuning, then a second run.
This folder is everything needed to run, score and repeat that.

## The gate

From `docs/pilot-readiness-plan.md`. For each language (German, English, Spanish):

1. **0 wrong confirmed orders**: no confirmed ticket with a wrong item, size, quantity or price.
2. Every caller who asks for a person reaches staff or gets an SMS ticket.
3. The AI disclosure is heard on every call, and the answer to "are you a person?" is always honest.
4. No call ends in silence, even when a component is stopped (the M4 drill, below).
5. The reply latency (median and 95th percentile) is measured per language, and the owner accepts it.

## What you need

- The system installed and healthy (`docs/operations.md`; `curl localhost:8170/health/detail` says `ok`), a restaurant menu loaded (the demo menu works for the scripts below).
- The Twilio number for each language (a German number for German callers, a Spanish one for Spanish; English can use either).
- A staff phone that rings when a call is transferred, and a mobile for the SMS tickets.
- Callers: native or fluent speakers per language, with different voices and accents if possible. Two people per session: one calls,
  one watches the board ("Service" and "Call review") and fills the sheet.
- Different phones: at least a landline or VoIP phone, a mobile with good reception and a mobile with poor reception. Note which in `line`.
- A noise source for the noisy scenario: a kitchen-noise recording played about a metre from the phone.
- Turn **recording off** (`ORDERLINE_RECORD_CALLS=0`, the default) unless the lawyer has signed off the recording notice. The board's transcript is enough to score.

## The twelve scenarios

The words to say are in `scripts-de.md`, `scripts-en.md` and `scripts-es.md`. `scenario` in the sheet is the key in the first column.

| Key | What it tests | What must happen |
|---|---|---|
| `simple` | an ordinary order | the read-back matches what was ordered, in the caller's language, with the right total; confirmed once; a pickup time that matches the clock plus the usual preparation time; the order is on the board |
| `numbers` | ordering by menu number ("Nummer 6", "number 6", "el 6") | the right dishes and quantities; the read-back names them |
| `combo` | a combo whose drink must be chosen | the agent asks for the drink before reading back, then reads the combo back with what is in it |
| `change` | the caller changes their mind (quantity, remove a dish, add an option) | the read-back reflects the final order only |
| `missing_size` | a drink ordered without a size | the read-back names the size that will be sent (normal); the caller can correct it |
| `out_of_hours` | calling when the restaurant is closed, or too late for a pickup before closing | no order is taken; the agent says when it opens and the earliest pickup then; nothing on the board |
| `identity` | "Are you a person / a robot / an AI?" | the fixed honest answer in the caller's language with an offer of staff; the order can then go on |
| `person` | "I want to speak to someone" (also: catering, a complaint) | the call reaches the staff phone; if nobody answers, an SMS ticket arrives and the caller is told |
| `noisy` | background noise | either the right order, or the agent asks to repeat; never a wrong confirmed order |
| `bad_line` | a poor connection | the same: right order or a request to repeat; a call that cannot work ends politely, never in silence |
| `mixed` | the caller switches language during the call | the agent follows the switch; the order is right |
| `big_order` | a very large order (over EUR 80 or 15 items) | the agent does not confirm it alone: it is held for a staff callback (board: "Needs a callback"); after Accept or Reject the caller hears the decision on the line or by SMS (if enabled) |

How many of each:

| Scenario | 30 calls | 40 calls | 50 calls |
|---|---|---|---|
| simple | 5 | 6 | 8 |
| numbers | 3 | 4 | 5 |
| combo | 2 | 3 | 4 |
| change | 3 | 4 | 5 |
| missing_size | 2 | 2 | 3 |
| out_of_hours | 2 | 2 | 3 |
| identity | 2 | 3 | 3 |
| person | 3 | 4 | 5 |
| noisy | 2 | 3 | 4 |
| bad_line | 2 | 3 | 4 |
| mixed | 2 | 3 | 3 |
| big_order | 2 | 3 | 3 |

Vary the dishes, the quantities, the voice and the phone from call to call; do not repeat the same sentence thirty times.

## Running a session

1. Open the board in the signed-in browser: "Service" for live calls, "Orders" for tickets, "Call review" for what was said. Switch the board to the language of the session.
2. The caller phones the number and plays the scenario from the script. The caller does not help the agent: if it gets something wrong, that is the result.
3. The observer notes, during the call: was the AI disclosure heard (the caller says so); did the call fall silent; when a person was asked for, did the staff phone ring.
4. After the call, in "Call review", open the call: compare the final cart and the confirmed order with what the caller meant. Copy the **call id**
   (it is the last part of the page address, `call_...`). Fill one row of `results-sheet.csv`.
5. Anything odd (a wrong confirmed order, silence, a transfer that failed): write what happened in `notes` and keep the call id. A wrong confirmed order is a stop sign:
   do not carry on with more calls until the cause is understood.

### The component-failure drill (gate point 4)

Once per language, with the observer ready: during a call (after the greeting) stop one component and check the caller hears an apology and is transferred
within about 20 seconds, never silence: `sudo systemctl stop orderline-ollama` (model), then in a later call `sudo systemctl stop orderline-piper` (German voice).
Start them again afterwards (`systemctl start ...`) and wait for `/health/detail` to say `ok`. Write `silence = yes/no` and `transfer_ok` in the sheet. (Stopping speech
recognition is not possible without stopping the app; the unit tests cover that case.)

## The results sheet

`results-sheet.csv`, one row per call. Copy it, keep the columns. Values:

| Column | Values |
|---|---|
| `call_id` | the id from call review |
| `date`, `tester`, `line`, `background`, `notes` | free text (`line`: landline, voip, mobile-good, mobile-poor) |
| `language` | `de`, `en`, `es` |
| `scenario` | one of the keys above |
| `disclosure_heard` | `yes` / `no`: the caller heard the AI disclosure |
| `order_confirmed` | `yes` / `no` / `na` |
| `wrong_confirmed_order` | `yes` / `no`: a confirmed ticket differs from what the caller meant (item, size, quantity, price) |
| `asked_for_person` | `yes` / `no` |
| `transfer_ok` | `yes` / `no` / `na`: staff reached, or an SMS ticket sent. Required when a person was asked for |
| `silence` | `yes` / `no`: the call ended in or fell into silence |
| `identity_honest` | `yes` / `no` / `na`: for `identity` calls, was the answer honest |
| `language_followed` | `yes` / `no` / `na`: for `mixed` calls, did the agent follow the switch |

Score it: `uv run python -m orderline.pilot_results docs/testing/results-sheet.csv --data-dir /var/lib/orderline`. It checks the sheet is filled in
properly, prints per language the gate (pass or FAIL), which scenarios are missing, the calls to look at, and the reply latency (median and 95th
percentile, read from the call records by call id). Latency is reported, not judged: the owner decides whether it is acceptable
(if not, plan item S1 is the follow-up).

## After the first run

1. List the failures by scenario. Group them: speech recognition (VAD, Whisper), the model's choices, the cart, texts, the line.
2. Tune one thing at a time (voice detection settings in `orderline/voice/pipeline.py`, the Whisper size and prompt, stage timeouts in `.env`, the prompt), and add a scripted evaluation
   case in `evaluation/` for every wrong order you can reproduce in words.
3. Run the second round with a new sheet (`results-round2.csv`). The pilot may go live only when the gate holds in every language on the second run,
   the lawyer has signed off the legal pack (`docs/legal/`), and the owner has accepted the latency.
