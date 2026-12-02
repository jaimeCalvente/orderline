# Legal pack (drafts for a lawyer)

**DRAFT for review by a lawyer. Not legal advice.** Everything here states facts about this program or marks a question for
the lawyer with **[OPEN]** (German **[OFFEN]**, Spanish **[ABIERTO]**). Nothing here has been reviewed. No live pilot before sign-off.

| File | What it is |
|---|---|
| `avv.md` | Data processing agreement template (Art. 28 GDPR) |
| `subprocessors.md` | Sub-processors and data flows (Twilio, hosting, backup storage, a model provider only if `realtime`) |
| `tom.md` | Technical and organisational measures, **generated** from the code and settings: `uv run python -m orderline.tom --write` |
| `caller-notices.md` | What the caller hears: AI disclosure (AI Act Art. 50), recording notice with the § 201 StGB (DE) and AEPD (ES) questions |
| `website-privacy.md` | Privacy information for the restaurant's website |

Each file exists in `de/`, `en/` and `es/`. The texts the caller hears are in the restaurant's menu file and in
`orderline/texts/{de,en,es}.json`; change them there and update `caller-notices.md`.

Questions the lawyer has to answer are collected by searching for `[OPEN]` / `[OFFEN]` / `[ABIERTO]`.
