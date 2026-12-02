# Data processing agreement (Art. 28 GDPR): template

**DRAFT for review by a lawyer. Not legal advice. [OPEN] marks questions for the lawyer.**

Between **[Restaurant, address]** (the controller) and **[Operator of Orderline, address]** (the processor).

## 1. Subject and duration

The processor operates the phone-ordering assistant "Orderline" for the controller: it answers the restaurant's calls, takes
pickup orders with an automated (AI) assistant, shows them to the restaurant's staff and hands calls to staff.
Duration: as long as the main contract runs. [OPEN: reference to the main contract; notice periods.]

## 2. Nature and purpose of the processing

Answering calls; speech recognition and speech output during the call; recording the order in the restaurant's order list;
transferring a call to the restaurant's phone; sending an SMS ticket to staff when nobody answers; optionally an SMS to the
caller with staff's decision on an order (off by default); deleting data when its retention has passed or on request.

## 3. Types of personal data

- the caller's phone number (if the network sends it);
- the name the caller gives for pickup;
- the content of the order;
- the conversation as text (what the caller and the assistant said), tool calls and reply timings;
- call recordings: **only if the controller switches recording on** (off by default);
- staff accounts: user name, password hash, chosen language.

## 4. Categories of data subjects

Callers (customers of the restaurant); staff members with an account.

## 5. Obligations of the processor (Art. 28(3))

1. Processes the data only on the controller's documented instructions (this agreement and the configuration the controller chooses).
2. Persons who handle the data are bound to confidentiality. [OPEN: how this is documented.]
3. Takes the security measures in Annex B (technical and organisational measures, `tom.md`, generated from the actual configuration).
4. Uses sub-processors only with the controller's authorisation, as listed in Annex C. [OPEN: general or specific authorisation; notice period for changes.]
5. Helps the controller with data-subject requests: deletion of everything for one phone number (command and board page), retention periods that purge data automatically (defaults: recordings 7 days, conversation text and call records 30 days, orders 90 days; configurable).
6. Helps with the controller's duties under Art. 32 to 36 (security, breach notification, impact assessment). [OPEN: time limit for telling the controller about a breach.]
7. After the end of the contract deletes or returns the data. Encrypted backups expire after [OPEN: backup retention].
8. Provides the information needed to show compliance and allows audits. [OPEN: scope and frequency.]

## 6. Obligations of the controller

The controller decides the legal basis and the purposes, informs callers (see `caller-notices.md` and `website-privacy.md`)
and decides whether calls are recorded. [OPEN: legal basis for the order data; whether recording is used at all.]

## 7. Transfers to third countries

[OPEN: where Twilio processes call data and which safeguards apply; the default configuration uses no model provider outside the server.]

## 8. Liability and other terms

[OPEN: as in the main contract.]

## Annexes

- Annex A: details in sections 2 to 4 above.
- Annex B: technical and organisational measures: `tom.md`.
- Annex C: sub-processors: `subprocessors.md`.

Place, date, signatures: ______________________
