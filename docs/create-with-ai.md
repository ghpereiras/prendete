# Create with AI: design notes

How the "Create with AI" feature works, why the work is split between a language model and plain code the way it is, and what building it taught. For setup and costs see [DEPLOY.md](../DEPLOY.md#ai-feature-aws-bedrock); for the quick overview see the [README](../README.md#create-with-ai).

## What it does

The user types a plan the way they would in a chat: *"cena el viernes a las 21 o el sábado a las 20"*. The app opens the right form already filled in: several dates open the date-poll form, one date opens the event form. The user reviews it and saves, or edits it. Nothing is saved by the AI.

## The request, step by step

1. `frontend/src/pages/CreateWithAi.tsx` sends `POST /ai/plan-draft` with the text and the browser's time zone.
2. `app/routers/ai.py` checks that the feature is on (`BEDROCK_MODEL_ID` set), then the per-user and global limits, counted from the `ai_requests` table over the last 24 hours. This happens **before** any model call, because the limits are the spending ceiling.
3. `app/plan_draft.py` builds the system prompt: the rules, the current date and time, and a 21-day calendar with every weekday already resolved (each day is tagged `[esta semana]` or `[la semana que viene]`).
4. `app/llm.py` calls AWS Bedrock (Converse API) with `temperature` 0, **forcing a single tool** (`draft_plan`). The answer is a JSON object that follows a schema, not text to parse. Timeouts are short and retries limited, because a hung request holds one of the few workers of a free instance.
5. `build_draft` in `app/plan_draft.py` validates and normalises that object. All the rules with a right answer live here (see below).
6. The router logs the call in `ai_requests` (tokens, latency, success; **never the text**) and returns the draft. Failed calls are logged too and count against the limit, so a retry loop cannot run up the bill.
7. The form shows a notice: it is a draft, why it became an event or a poll, and a warning for anything uncertain (for instance "I estimated the time").

## How it decides between model and code

The rule of thumb: **the model reads, the code decides.**

- If the task is *understanding informal language* (what is the title, which days did they mention, did they say the part of the day), it goes to the model.
- If there is *one right answer that can be written as a rule and tested*, it goes to code.
- If the model keeps getting a rule wrong, don't argue with it in the prompt: change its job to **reporting a fact** and let the code apply the rule.

| Decision | Who | How |
| --- | --- | --- |
| Title, description, location | Model | Extracted as written; omitted if absent (never invented) |
| Which days and times the user named | Model | A list of dates, plus recurring days as `weekly` |
| Event or poll | Code | Two or more dates is a poll, otherwise an event |
| A bare hour from 1 to 11 ("a las 9") | Both | The model reports `period_stated` (did the user say morning/evening?); the code adds 12 hours when not, unless the text names a morning plan (desayuno, brunch) |
| "El sábado que viene" | Both | The model reports `relative_weekday`; the code moves the date to the nearest such weekday after today. Only "de la semana que viene" means next week |
| "Los próximos 5 martes" | Both | The model says weekday + count; the code works the dates out (today excluded, 4 if no number, capped) |
| Time when none was given | Both | The model names the part of the day the plan belongs to (`typical_period`: morning, midday, afternoon, late night); the code maps it to 10:00, 13:00, 16:00 or 22:00. No clue means 20:00. Both cases raise a warning |
| Past or duplicate dates, cap of 10 options, sorting | Code | Dropped, deduplicated, truncated, with a warning |
| Time zone and UTC conversion | Code | The browser's zone, Buenos Aires if unknown |
| Duration and capacity | Both | The model extracts them only if stated; the code bounds them, and a poll has no capacity |
| Spending limits, logging, security | Code | Per-user and global daily limits, and nothing reaches the model before they are checked |

Why not put it all in the prompt? Because a rule in a prompt is a request, and the model sometimes ignores it. Code is the same every time and has unit tests.

## Four cases that shaped the design

The eval set (`evals/cases.jsonl`, 48 cases of Argentine Spanish) found real problems:

1. **Bare hours.** The prompt said "a las 10 is evening" and the model returned 10:00 anyway. Fix: it only reports whether the user said the part of the day, and the code adds the 12 hours. The first version of that flag asked the model to judge "the kind of plan" as well and failed again on "previa a las 11"; the flag now judges **only the user's words**, and the morning-plan exception is a keyword rule in code.
2. **"El sábado que viene".** The model returned next week's Saturday twice, even after the prompt said otherwise (its prior for the phrase is stronger than the instruction). Fix: a reported flag, and the code resolves the date.
3. **Recurring days.** The calendar only covers 21 days, so "the next 5 Tuesdays" would have forced the model to do date arithmetic past it, which is exactly what the calendar avoids. Fix: the model says "Tuesday, 5 times" and the code expands it.
4. **Contaminated examples.** Several examples written into the prompt were identical to eval inputs ("Somos 10", "máximo 30", "de 16 a 20"). That inflated the score. They were replaced, and `CLAUDE.md` now forbids it. An eval only measures something while the model has not seen its answers.

## Results

Model: Claude Haiku 4.5 on Bedrock (`global.anthropic.claude-haiku-4-5-20251001-v1:0`).

| Run | Result | What it showed |
| --- | --- | --- |
| First full run (37 cases) | 30 pass; 3 were IAM permission errors, so 30 of the 34 answered | Four real misses: bare hours, "que viene", the start of a time range. It also exposed the contaminated examples |
| Second full run (41 cases) | 39 pass, no errors | Two misses left (a bare "a las 11" and "que viene"); both traced to a rule the model would not follow |
| Final full run (48 cases, 2026-11-06) | **48/48 pass, 0 errors** | Every field at 100%: event or poll, dates (48 cases), capacity (48), title (24), location (7), warnings (11) |
| Spanish set after the English work (2026-11-28) | **47/48 pass**, 0 errors | The prompt changed and one case regressed: "Salir a bailar" lost its estimated hour. The model stopped marking it as a late plan, even though the schema names dancing as the example. Fixed in code, see below |
| Spanish set, third run (2026-11-28) | **48/48 pass**, 0 errors | After the digit-date and late-plan fixes. The same score as the first tuning, but it is not the same measurement: the prompt changed, one example that was an eval input was replaced, and the two late-plan cases now also depend on code |
| Fourth run (2026-11-28): Spanish 47/48, English 53/54 | One failure in each, both an optional field left out | `lunes-o-martes` put "la plaza" in the title and no location (it had passed every time before); `es-night-out-slang` ("de joda") got no part of the day. Neither touches anything that changed, and both leave a draft the user edits before saving |

Between the runs, only the cases touched by each change were re-run, and a full run closed the series.

Cost and speed of the final run: 146,194 input and 4,567 output tokens for 48 requests, so about **3,050 input and 95 output tokens per request**, **1.4 s on average**, and an estimated **US$0.17 per full run (about US$0.0035 per request)**. That estimate uses an assumed price of US$1 / US$5 per million tokens and has not been checked against the AWS bill. The prompt grew by about half over the work (roughly 2,050 to 3,050 input tokens) as rules and schema fields were added; caching its fixed part is the obvious saving if cost ever matters.

How to read the score: it is a **regression check**, not a promise. The prompt and the rules were tuned against these same 48 cases, so the number overstates how the feature handles phrases nobody has tried, and 48 cases is a small sample. The real test is what people type in production.

## English and the language of the app

The rules were first written for Argentine Spanish, so a second set, `evals/cases_en.jsonl` (54 cases), covers English text and the cases where the typed language and the app's language differ. It is run separately so the Spanish result stays comparable: `python -m evals.run_eval --cases evals/cases_en.jsonl`.

What is language-independent: the draft follows the typed language, not the app's. The endpoint receives the text, the time zone and the app's language, which is used for one thing only (the tie-break of a digit date below). The draft follows the language the user typed (a title written in Spanish stays Spanish in an English app), and the notices are codes that the frontend translates into the app's language.

Product decisions the English set encodes, which the Spanish rules did not cover:

- **"Next Friday"** is the Friday of next week; "this Friday" or plain "Friday" is the nearest one. (In Spanish, "el viernes que viene" is the nearest one, by the product's earlier choice.)
- **A numeric date like 12/11** follows the language the user **typed** in: day/month in Spanish, month/day in English. The app's language (sent as `language` in the request, and carried by the case) only breaks the tie when the text gives no clue ("12/11 21:00"). A number above 12 settles it either way.
- **Morning plans** ("breakfast at 9") keep the hour as written; the keyword rule in code had only Spanish words, and now has the English ones. An explicit "am" counts as a stated part of the day.
- **The draft is never translated.** An English message gets an English title and description, whatever the app's language.

**First run (before any change): 40 of 48 cases, 0 errors**, 1.2 s and about US$0.17. What it found, and what was done:

| Finding | Cases | Fix |
| --- | --- | --- |
| The model **translated into Spanish** ("Mia's birthday" came back as "Cumpleaños de Mia", "Lunch" as "Almuerzo", "bring something to drink" as "Traer algo para beber"). The prompt called the input "usually Argentine Spanish" and its only title example was Spanish | 4 | Prompt: titles and descriptions follow the language of the message and are never translated, with an English example. Prompt only, since a language cannot be checked in code |
| "9am" was read as a bare hour: the model returned `09:00` with `period_stated` false and the code added 12 hours (21:00) | 1 | Code: an hour the user wrote with "am" is a stated part of the day (`_AM_HOURS`), plus a line in the prompt |
| "breakfast" and "morning run" at a bare hour went to the evening: the morning-plan keywords were Spanish only | 2 | Code: English keywords in `_MORNING_PLAN` |
| "12/11" was read as 12 November: the model assumes day/month | 1 | First a prompt rule (see the second run: it did not work). Now in code |
| "Tech talk on Zoom" had no location: the case was ambiguous ("Zoom talk" put Zoom in the title) | 1 | The case was rewritten, which is a fix to the label, not to the model; the score of that case is not comparable with the first run |

Two things the first run did **not** show as predicted: the three "next Friday / next Saturday / Friday of next week" cases passed on their own, because the model's own reading of "next" is the one chosen. That is a leaning of the model, not a rule, so the prompt now states it. And the shortcut to read from the 40/48: 6 of the 8 failures were the same cause, the language of the output.

**Second run (after the prompt and code fixes): Spanish 47/48, English 48/52.** The translation, "9am" and morning-plan failures were gone. What was left:

| Finding | Cases | What was done |
| --- | --- | --- |
| The prompt rule for the order of digit dates was **ignored**: "Dinner on 12/11" was still read as 12 November, with the text in English and the app in Spanish or English | 3 | The project's rule applied: stop asking in the prompt, make the model report a fact and decide in code. The model now copies the two numbers (`numeric_date`) and says the language of the message (`message_language`); `_digit_date` decides the order: a number above 12 is the day, otherwise the typed language, then the app's language, then day/month |
| "Salir a bailar" and "We're going dancing" got no estimated hour (22:00) in both languages, after passing in every earlier run, with the only change being unrelated prompt text. A model that omits an optional field when a prompt grows is fragile | 2 | A fallback in code (`_LATE_PLAN`) for the words that are unambiguously late plans, used only when the model gave neither a time nor a part of the day. "Club" alone and "baile" are left out on purpose (a book club, a dance class). The model still decides every other kind of plan |

Two consequences for how to read the numbers. The two late-plan cases now measure the code and the model together, so they no longer say how well the model alone recognises a late plan; two probes phrased without those words (`es-night-out-slang`, `en-night-out`) were added to measure that. And the schema's own description of `late_night` names "dancing", so even the earlier passes on those cases were helped by an example that is an eval input. That is vocabulary the schema has to name, and the guard test only reads the prompt's rules, so it is a known gap rather than a fixed one.

**Third run: Spanish 48/48, English 50/54.** The digit dates now pass in every case where the model copied the numbers (`en-numeric-month-first`, `x-english-numeric-spanish-app`, and the Spanish and mixed ones). Four cases failed, and all four are the same kind of failure: **an optional field the model left out**.

| Finding | Cases | What was done |
| --- | --- | --- |
| For a message that was only "12/11 21:00" the model reported the right language (`other`) but left `numeric_date` out, so the code had nothing to decide on and kept the model's guess (12 November) | 1 | `_digit_pair`: when the field is missing, the code searches the text for digits that fit the date the model guessed ("12/11" fits 12 November and 11 December; "4-8pm" fits no date and is ignored; ISO dates, dates with a year and clock times are never read as digit dates) |
| `typical_period` was left out for "Let's go to the pool on Sunday" (a case that had passed in every earlier run) and for the two late-plan probes phrased without the known words | 3 | Omitting it is indistinguishable from "I don't know", and the model skips it erratically. It is now a **forced choice**: the model must always set it when there is no time, with an explicit `any` for evening plans and for "cannot tell" (the code treats `any` as the default hour, like before) |

How much to trust one run: the pool case flipped from pass to fail with no change that touches it, and "dancing" flipped the same way a run earlier, so a single run has a noise of about one or two cases even at temperature 0. A difference of one case between two runs is not evidence of anything; a pattern across runs is. The two fixes above are covered by unit tests but **have not been measured by the eval yet**.

The English cases were written together with the rules, so a held-out set of the user's own English phrases is still needed for an honest score.

**Fourth run: Spanish 47/48, English 53/54, and the point to stop tuning.** The forced choice for the part of the day fixed the pool case and one of the two late-plan probes. The two failures left are single cases that flip between runs, they are soft (the draft is editable, and a missing hour is flagged with the default-time notice), and chasing them would mean adding more keywords to the code, which raises the score without improving the model. They are kept as measured limits: Argentine slang for going out ("de joda") is not reliably recognised as a late plan when the code does not know the word, and a place written inside the activity ("Mate en la plaza") is sometimes left in the title only. The landing page now says the AI takes English or Spanish.

A guard test (`test_prompt_examples_do_not_repeat_eval_inputs`) now fails if the prompt quotes an example that is an eval input. Writing it found one old contamination: the prompt's example "a las 8 de la noche" was the whole point of the case `cumple-cupo`, so the Spanish 48/48 had been slightly flattered. The example was changed; the Spanish score may move, and that would be the honest one.

## Testing

- **Unit tests** (`tests/test_ai.py`) mock `app.llm.call_tool` and never reach AWS: limits, errors, every normalisation rule, the Bedrock client against fake responses.
- **The eval set** (`python -m evals.run_eval`) runs the real model and scores it field by field (event or poll, dates, capacity, title, location, warnings), printing tokens, latency, estimated cost and, for a failure, **what the model actually answered**, to tell a model mistake from a rule mistake.
- `tests/test_eval_cases.py` checks the eval set itself (for example that "viernes 20" really is a Friday, and that a perfect model answer scores full marks through the code), so a mislabelled case cannot silently distort the measurement.

## Security and privacy

- **Prompt injection.** The user's text is wrapped in tags and declared data; the tool call is forced and schema-constrained, so there is no free text that could trigger an action; the output only prefills a form that the user reviews; and everything is validated in code. An eval case sends an injection attempt.
- **Least privilege.** The IAM user can only call `bedrock:InvokeModel` on one model. Its key lives in Render's environment, never in the repository (it is public). The policy matches the inference profile in any region, because the profile's ARN contains the region the call is made from, and pinning one failed with `AccessDenied` on the first real call.
- **Privacy.** The text is sent to AWS to draft the plan and is not stored; only counts and latency are. The privacy policy names AWS Bedrock as a provider.

## Known limits

- The eval sets are small (48 Spanish and 54 English cases) and the prompt was tuned against them, so their scores overstate how it handles phrases nobody has tried. The real test is what people type in production.
- The model sometimes leaves an optional field out (a place written inside the activity, the part of the day for slang the code does not know). The draft is editable and a missing hour is flagged, so these are soft failures, but they are real and flip from run to run.
- The hours chosen for each part of the day, and the decision that "que viene" means the nearest day, are product choices, not facts.
- There are no recurring events: recurring days become the options of a poll.
- It depends on one model in one provider. The model id is configuration, and the eval is how to compare another.

## Extending it

A new AI feature should reuse the pieces: call the model only through `app.llm.call_tool`, put it behind the same limits and logging in `app/routers/ai.py`, keep the rules in code, add cases to the eval set with **examples that do not repeat its inputs**, and mock the model in tests.
