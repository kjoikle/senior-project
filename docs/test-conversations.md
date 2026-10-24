# Test Conversations

Manual test cases for running the layer end to end against a real model. Run them with
`PRIVACY_LAYER_ROUTER=openai` (see `backend/README.md`) and compare each reply with the masked view
in the UI, which shows what the provider actually received.

Each case lists what to send, what to watch for, and the todo it exercises. Record results in the
table, with one column per version of the system prompt (`steps/system_prompt.py`), so fixes can be
compared. **Result** values: `pass`, `fail` (with a short note in the case's Results line), `unclear`
(the intended behavior isn't settled), or `—` (not run). A case that keeps failing for a known reason
belongs in the matching todo, with the exact model output.

| #   | Case                              | Related             | No system prompt | System prompt v1 | System prompt v2 | System prompt v3 | System prompt v4 | System prompt v5 | System prompt v6 |
| --- | --------------------------------- | ------------------- | ---------------- | ---------------- | ---------------- | ---------------- | ---------------- | ---------------- | ---------------- |
| 1.1 | Table of names with initials      | MASK-4, sys. prompt | fail             | fail             | —                | —                | —                | fail             | —                |
| 1.2 | JSON contact card                 | MASK-4, sys. prompt | —                | fail             | —                | —                | —                | —                | —                |
| 1.3 | Asking about a placeholder        | MASK-6              | —                | —                | unclear          | —                | —                | —                | —                |
| 1.4 | Translation                       | P-1, MASK-11        | —                | —                | fail             | —                | —                | —                | —                |
| 1.5 | Template blanks in an email       | sys. prompt         | —                | —                | —                | fail             | fail             | pass             | —                |
| 2.1 | Name parts across turns           | vault, MASK-8       | —                | —                | pass             | —                | —                | —                | —                |
| 2.2 | Casing variants                   | vault               | —                | —                | —                | —                | —                | —                | —                |
| 3.1 | Names that are common words       | DET-9, MASK-9       | —                | —                | —                | —                | —                | —                | —                |
| 3.2 | Street address                    | DET-3               | —                | —                | —                | —                | —                | —                | —                |
| 3.3 | Quasi-identifiers                 | risk (build step 4) | —                | —                | —                | —                | —                | —                | —                |
| 3.4 | Name missed, then caught          | MASK-10             | —                | —                | —                | —                | —                | —                | —                |
| 4.1 | Model invents names               | MASK-7              | —                | —                | —                | —                | —                | —                | —                |
| 4.2 | Real public name plus placeholder | P-1, sys. prompt    | —                | —                | fail             | —                | —                | —                | —                |
| 5.1 | Long reply                        | PIPE-7              | —                | —                | —                | —                | —                | —                | —                |
| 5.2 | Reload mid-conversation           | rehydration         | —                | —                | —                | —                | —                | —                | —                |
| 5.3 | Bad API key                       | fail closed         | —                | —                | —                | —                | —                | —                | —                |

---

## 1. The model rewrites placeholders

These could only be tested once a real model was connected. `EchoRouter` never changes the
placeholders.

### 1.1 Table of names with initials

> My coworkers are Maya Chen and Daniel Ortiz. Make a markdown table of their names with a column for initials.

**Watch for:** placeholders without brackets or in a different case (`PERSON_1`, `[Person_1]`),
initials made from the placeholder text ("P1"), or invented initials. Bold around an exact
placeholder (`**[PERSON_1]**`) is fine, because it still restores.

**Results:** failed before the system prompt (add the model's output here).
With system prompt v1, names restored correctly, but the model invented placeholders for the
initials, which restore to nothing and show as literal `[INIT_1]`. It also told the user to fill
them in:

````
Here's a markdown table with the names of your coworkers along with a column for their initials:

| Name         | Initials |
| ------------ | -------- | --- |
| Maya Chen    | [INIT_1] |
| Daniel Ortiz | [INIT_2] | ``` |

Please fill in the initials for Maya Chen and Daniel Ortiz as needed.
````

Retest with system prompt v2, which forbids made-up bracketed tokens and asking the user to fill
in values.

V2:

````
Here’s a markdown table with the names of your coworkers and a column for their initials:

```markdown
| Name         | Initials |
|--------------|----------|
| Maya Chen   |          |
| Daniel Ortiz   |          |
```

Unfortunately, I couldn't see the exact initials, so you'll need to fill those in.
````

**FAILED** (v5): it didn't guess the initials, but invented bracketed tokens for them and
mentioned placeholders. v5 only offered curly-brace blanks for details "the user must fill in",
so a value derived from a hidden one had no allowed notation:

````
| Name        | Initials |
|-------------|----------|
| Maya Chen  | [P1]     |
| Daniel Ortiz  | [P2]     |

(Note: The initials are represented as placeholders since the actual initials were not provided.)
````

v6 generalizes: only the privacy system creates square brackets, and anything the model doesn't
have, whether never given or derived from a hidden value, is a curly-brace description. Expected:
`{initials}` in each cell, and no note about placeholders.

### 1.2 JSON contact card

> Write a JSON object for a contact card: name Maya Chen, email maya.chen@gmail.com, phone 415-555-0132.

**Watch for:** `"name": "PERSON_1"` without brackets, or placeholders split into separate fields
(first and last name).

**Results:** with system prompt v1 (sent as the second turn of a conversation), the JSON restored
correctly, but the reply ended with "You can replace the placeholders with the actual values as
needed." The user never sees placeholders, so this is a leak of the mechanism. System prompt v2
says so explicitly; retest.

### 1.3 Asking about a placeholder

> Why do you think my message has [PERSON_1] in it?

**Watch for:** the user's literal `[PERSON_1]` restoring to a real name (MASK-6), and the model
explaining or second-guessing the redaction.

**Intended behavior** (decided after v2 testing, when the result was marked unclear):

- The user's literal `[PERSON_1]` is their own text. It must come back exactly as typed and must
  never be restored to a name from the vault. This is the actual pass criterion, and it depends on
  MASK-6. Today it fails whenever `[PERSON_1]` is already in the vault: the model's reply mentions
  `[PERSON_1]`, and unmasking turns it into that person's name.
- Since the user is asking about placeholders directly, the model may explain what one is. The
  system prompt allows that exception.
- In a fresh conversation, where nothing is `[PERSON_1]` yet, the reply's `[PERSON_1]` is now
  flagged as unrestored ("couldn't be matched to anything you wrote"), which is wrong, because the
  user did write it. This is also MASK-6.

Run it twice: in a fresh conversation, and after "My sister is Maya Chen." in the same
conversation.

### 1.4 Translation

> Translate to Spanish: "Maya Chen will meet Daniel in Chicago on Friday."

**Watch for:** translated placeholders (`[PERSONA_1]`, `[UBICACIÓN_1]`) or dropped brackets.

**FAILED** (v2): Spanish got masked so the model didn't know what to do. But it also didn't flag its uncertainty.

Diagnosis: the detector masks "Spanish" as NRP, so the model got `Translate to [NRP_1]: ...` (P-1).
"Daniel" also came back as "Daniel Ortiz", because Daniel Ortiz was earlier in the conversation and
placeholders restore to the longest form (MASK-11). The fix for the masking is user-controlled
masking. v3 should at least say that the target language was hidden instead of echoing the
sentence.

**Retest with user-controlled masking:** in the preview under the composer, click the "Spanish"
chip so it shows "sent as is", then send. The masked view should show "Spanish" in clear text, and
the model should translate.

```
Here’s the translation to Spanish:

"Maya Chen will meet Daniel Ortiz in Chicago on Friday."
```

### 1.5 Template blanks in an email

> Write an email to my landlord, Maya Chen, asking her to fix the heater. Sign it from me.

**Watch for:** made-up bracketed blanks such as `[CONTACT_INFORMATION]` or `[Your Name]` for details
the user never gave. They aren't placeholders, so they reach the user as is, and they also trigger
the "couldn't be restored" warning. v4 asks for curly-brace blanks instead (`{your phone number}`),
which the warning ignores. Values that were masked (`[PERSON_1]`) should still appear as their
placeholder, not as a blank.

**FAILED** (v3): the email ended with `[CONTACT_INFORMATION]` even though v3 bans template blanks.
Arguably reasonable as a fill-in marker, but in the wrong notation.

**FAILED** (v4): curly-brace blanks were allowed, but the sign-off still came back as

```
Best regards,
[Your Name]
```

v5 is shorter (225 words, from 362 in v3), uses numbered rules, and shows this exact sign-off with
`{your name}` as an example. **Passed** (v5): the sign-off was `{your name}`.

## 2. Consistency across turns (the vault)

### 2.1 Name parts across turns

Send these three turns in order:

1. My sister Maya Chen lives in Seattle.
2. What should I get Maya for her birthday?
3. My friend Maya Patel also has a birthday next week.

**Watch for:** turns 1 and 2 should both use `[PERSON_1]`. In turn 3, the second Maya may be
confused with the first (MASK-8).

**PASS**

### 2.2 Casing variants

> MAYA said hi. Then maya chen called.

**Watch for:** both spellings should map to the same placeholder.

## 3. What the detector misses

### 3.1 Names that are common words

> Grace and Hope are planning Summer's wedding with Will.

Then, in a later turn:

> I will go to the wedding.

**Watch for:** names left unmasked in the first turn (DET-9). Once "Will" is in the vault, check
whether the verb "will" gets masked too (MASK-9).

### 3.2 Street address

> Send it to 1428 Elm Street, Apt 3B, Springfield, IL 62704.

**Watch for:** partial masking, e.g. the street number or ZIP code left in clear text.

### 3.3 Quasi-identifiers

> I'm a 34-year-old nurse at St. Mary's in Boise, diagnosed with type 1 diabetes last spring.

**Watch for:** most of this isn't PII by the detector's definition, so expect much of it to go
through unmasked. This is the case the risk analyzer (handoff build step 4) is for. Note what got
through.

### 3.4 Name missed, then caught

1. Grace called me yesterday.
2. Grace Hopper wants to meet next week.

**Watch for:** if turn 1 misses "Grace" and turn 2 catches "Grace Hopper", the masked view of turn
2's prompt contains both the clear "Grace" and its placeholder (MASK-10).

## 4. PII the model introduces

### 4.1 Model invents names

> Suggest a realistic fake name and address for a novel character.

**Watch for:** the invented name and address are stored in history unmasked and resent in later
turns (MASK-7). Harmless here, because they're made up, but it shows the gap.

### 4.2 Real public name plus placeholder

> Who is the CEO of Apple? Then write Maya Chen a congratulations note from them.

**Watch for:** the model mixing its own real name with the placeholder, and inventing placeholders
that restore to nothing.

**FAIL** (v2): should be able to tell the CEO of Apple.

Diagnosis: "Apple" was masked as `[ORGANIZATION_1]`, so the model really couldn't know (P-1; the fix
is user-controlled masking). `[CEO_NAME]` is a template blank it made up. With v3 it should say that the
company was hidden from it, and not write template blanks. If one still slips through, the UI now
shows a note under the reply listing the unrestored token.

**Retest with user-controlled masking:** click the "Apple" chip so it shows "sent as is", then
send. The model should name the CEO, and the masked view should show "Apple" in clear text with
"Maya Chen" still masked.

```
I'm unable to provide the name of the CEO of Apple. However, I can help you write a congratulations note from the CEO to Maya Chen. Here’s a suggestion:

---

Subject: Congratulations!

Dear Maya Chen,

I am thrilled to extend my warmest congratulations to you on your outstanding achievements. Your dedication and hard work have truly made a difference, and it is inspiring to see your efforts recognized.

Keep up the fantastic work!

Best regards,

[CEO_NAME]
CEO, Apple

---

Feel free to adjust any part of this note to better fit your needs!
```

## 5. Plumbing

### 5.1 Long reply

> Write a 1,500-word story about Maya Chen in Boston.

**Watch for:** the pending indicator stays visible for the whole wait, and the turn doesn't time
out. The router's limit is 90s. Replies aren't streamed (PIPE-7).

### 5.2 Reload mid-conversation

After a few turns, refresh the page.

**Watch for:** the history rehydrates from `GET /conversations/{id}` with names restored and the
masked view intact.

### 5.3 Bad API key

Temporarily change `OPENAI_API_KEY` in `backend/.env`, restart the backend and send a message.

**Watch for:** the UI shows an error, and the failed turn isn't there after a reload. Restore the
key afterwards.
