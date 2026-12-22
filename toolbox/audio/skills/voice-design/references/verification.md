# Verification — independent text/card checks

Verification checks whether the description, identity, and script match the
request and each other. It does not judge the rendered voice, acoustic
quality, or whether the user likes the character. It is independent: run
it at any point, not only after the script. If you cannot run it, say so;
do not claim a pass.

## Inputs and scope

Current full JSON (request, description, identity, script, prompt/reference),
scope (`description`, `script`, or `all`), and settings. For `reading`, the
script is the bundled 216-word passage; apply the reading path below. The
agent is the decider: answer each overall question yes/no and, when no,
name the specific issue elements. Do not call kev. If something is genuinely
undetermined, flag `uncertain`; do not invent a pass.

## What is verified — and what is not

Verified (semantic):

- D1 — the description includes every instructed element and adds no
  conflicting one; emotion static vs progression/order.
- D2 — the script is coherent with the character traits, varies sound/
  delivery naturally, and expresses traits through content rather than
  declaration.
- D3/D4/D5 — with context/emotion/both: the context is embodied, the
  emotions are present/ordered/deep, transitions are smooth, and `both`
  ties context and emotion together.
- D6 — the script matches conversational/monologue/reading use case.
- D7/N1–N9 — naturalness: personhood, vocabulary/sentence consistency,
  variation, purposeful imperfections, spoken not written, no
  over-polishing, emotional evolution, organic openings/endings,
  plausibility.

Not verified as such:

- "Are all fields filled?" — schema/required-key completeness is an auto
  prerequisite, not the semantic verification.
- Exact word count/duration — length is a range, not a strict value.
- Acoustic quality of the rendered WAV — synthesis/listening, not text
  verification.
- Whether the user likes the voice — the human test loop, not the decider.

## Auto checks (always; deterministic)

| ID | Check | Notes |
|---|---|---|
| A1 | Input/schema/locked fields | JSON parses; type gates; type/use_case/length/pins unchanged; required keys per type; no extra gated keys |
| A2 | Description structure | one sentence; 25–50 words; vague blocklist; no script/first-person/meta; type gates; emotion form (string vs 1–3 list); context presence |
| A3 | Script length range | word count within short/medium/long range; estimate informational |
| A4 | Script structure | non-empty plain text; no labels/stage directions/markdown/JSON; single-speaker heuristic; conservative BAD patterns |
| A5 | Input/state integrity | non-reading has description/identity/script; reading uses the bundled text; state consistency |

Failures are hard/soft per check. A hard auto failure can short-circuit the
decision pass; report it and do not pretend the decision checks passed.

## Decision checks

Each check has one overall question and, when it fails, element-level
questions. The report renders:

```text
Q: <overall question>
DECIDER: yes|no
DECIDER: <issue elements, comma-separated>
```

If the overall passes, the decider line is `yes` and no issue elements are
selected. If it fails, name the specific elements. The set phrase is built
from the check and those elements.

Use the 0.70 pass / 0.50 element thresholds as the quality bar when you
assign confidence: a check you would not bet on is a no; an element you
would not bet on is an issue. If the overall passes but an element is
advisory/high, keep the overall authoritative and note the inconsistency;
do not fail a passing check on an advisory element. There is no
`degraded`/`auto_only` mode: when verification is off, report skipped, not a
semantic pass.

### D1 — Description matches the instructions sent

Applies to all types/use cases (reading still has a description).

| ID | Question | Issue elements |
|---|---|---|
| D1a | Does the description include every element instructed by the request (name/gender/age/ethnicity, context, emotion(s), and use_case/length implications) without omitting a required one? | missing: name, gender, age, ethnicity, context, emotion(s), use_case/length implications |
| D1b | Does the description avoid adding a conflicting element (different age/gender, contradicting context, contradictory emotion progression)? | conflicting: age, gender, ethnicity, context, emotion(s), use_case/length |
| D1c | For emotion types, does the description present a single emotion as static and a list as a progression in the stated order? | emotion order, static vs progression |

Set phrases:

- Missing: "The description does not include the instructed <element>."
- Conflict: "The description adds a conflicting <element> that does not
  match the instructions."
- Order: "The description does not present the emotion(s) as a progression
  in the stated order."

Type gates and locked fields are auto A1/A2; D1a/D1b cover semantic
coverage/conflicts. If a required field is structurally missing, A2 fails
hard and D1 may be skipped to avoid a redundant decision.

### D2 — Script matches description: shared A

Applies to all non-reading, including `quality` (traits = voice/identity;
D3/D4/D5 are the type-specific additions).

| ID | Question | Issue elements |
|---|---|---|
| D2a | Is the script coherent with the character traits in the description/identity (age, sex, voice/identity, communication style)? | traits/coherence, age/sex, voice/identity, communication style |
| D2b | Do quality variations (sound and delivery) happen naturally, rather than uniformly or mechanically? | quality variation, monotony, mechanical delivery, pacing |
| D2c | Are character traits expressed in content naturally rather than exposed/declared directly? | exposure, declaration, telling vs showing |

Set phrases:

- D2a: "The script is not coherent with the character traits in the
  description/identity."
- D2b: "The script does not vary sound and delivery naturally; it reads too
  uniformly or mechanically."
- D2c: "The script states character traits directly instead of expressing
  them in the content."

### D3 — `with_context`: context is embodied

Applies to `with_context` and `both`.

| ID | Question | Issue elements |
|---|---|---|
| D3a | Is the context embodied in content (inferable from details, action, imagery) rather than stated or explained? | context, exposition, telling |
| D3b | Does the script avoid direct statements that identify the character's role/context (e.g., "I am a ballet dancer")? | direct statement, context name, exposition |

Set phrases:

- D3a: "The context is not embodied in the content; it is stated or
  explained rather than inferred."
- D3b: "The script directly identifies the character's context/role
  (e.g., 'I am a ...') instead of showing it."

### D4 — `with_emotion`: emotion is present/deep

Applies to `with_emotion` and `both`.

| ID | Question | Issue elements |
|---|---|---|
| D4a | Is each requested emotion present/expressible in content, in the stated order/progression? (single: present/expressible) | each emotion, order, static vs progression |
| D4b | Are the emotions expressed in content naturally rather than stated/declared (e.g., "I am sad")? | exposure, declaration, telling vs showing |
| D4c | Does the script provide the range/depth required by the length × emotion-count cell? | per-emotion depth, overall depth, length/depth balance |
| D4d | For multiple emotions, are transitions smooth, motivated, and non-abrupt? | transitions, abrupt shifts, motivation |

Depth cell: short/single some range; medium/single good range; long/single
extensive range; short/multiple minimal range per emotion;
medium/multiple some range per emotion + good transitions;
long/multiple good range/depth per emotion + good transitions.

Set phrases:

- D4a: "The script does not express the requested emotion(s) in the stated
  order/progression."
- D4b: "The script states the emotion directly instead of expressing it in
  the content."
- D4c: "The script does not provide enough range/depth for <emotion(s)> at
  <length>; the depth is too shallow or too uneven for this length."
- D4d: "The transitions between emotions are abrupt, unclear, or not
  motivated by the content."

### D5 — `both`: context/emotion integration

Applies to `both`, in addition to D2–D4.

| ID | Question | Issue elements |
|---|---|---|
| D5a | Does the context motivate/illuminate the emotions and their transitions, making them highly relevant to the context? | context-emotion relevance, motivation, transitions |
| D5b | Does the script portray the emotions through content tied to the context, rather than generic emotion statements? | portrayal, generic emotion, context relevance |

Set phrases:

- D5a: "The emotions and transitions are not sufficiently motivated by or
  relevant to the context."
- D5b: "The script uses generic emotion statements instead of portraying
  the emotions through context-relevant content."

### D6 — Script matches the use case

| Use case | ID | Question | Issue elements |
|---|---|---|---|
| conversational | D6a | Does the script read as natural conversational speech addressed to an implied listener, not a two-person dialogue or an essay? | use_case, address, dialogue, structure |
| monologue | D6b | Does the script read as a monologue with organic thought progression, not an essay or scripted speech? | use_case, thought progression, structure |
| reading | — | n/a: the script is the bundled Hemingway passage, not generated. A lightweight auto check confirms presence/non-empty and reports the word count; a length mismatch is reported, not failed. | — |

Set phrases:

- D6a: "The script does not match the conversational use case; it reads as
  a dialogue, essay, or formal speech."
- D6b: "The script does not match the monologue use case; it reads as an
  essay, scripted speech, or lacks organic thought progression."

### D7 — Naturalness (conversational/monologue only)

From `docs/naturalness_verification.md`. Each criterion is one overall
question; issue elements are the aspects named in the criterion. For
`reading`, N1–N9 are n/a.

| ID | Question | Issue elements |
|---|---|---|
| N1 | Does this sound like a particular person speaking, rather than generic AI-generated dialogue? | personhood, generic AI register |
| N2 | Is vocabulary and sentence construction consistent with the character's personality? | vocabulary, sentence construction, personality consistency |
| N3 | Does the speech have natural variation in sentence length, rhythm, structure, and expressiveness? | sentence length, rhythm, structure, expressiveness |
| N4 | Are hesitations, fillers, repetitions, and digressions natural and purposeful rather than mechanically inserted? | hesitations, fillers, repetitions, digressions, mechanical insertion |
| N5 | Does the speech feel spoken rather than written? | spoken vs written, polish, eloquence |
| N6 | Are there passages that sound unnecessarily polished, theatrical, explanatory, or artificially eloquent? | polish, theatricality, explanation, eloquence |
| N7 | Does the emotional delivery evolve naturally instead of remaining uniform? | emotional evolution, uniformity |
| N8 | Are the opening and ending organic rather than formulaic? | opening, closing, formulaic framing |
| N9 | Would a real person with this particular personality plausibly express themselves this way? | plausibility, personality fit |

Representative set phrases:

- N1: "The script sounds like generic AI-generated dialogue rather than a
  particular person."
- N2: "The vocabulary and sentence construction are not consistent with the
  character's personality."
- N3: "The script lacks natural variation in sentence length, rhythm,
  structure, and expressiveness."
- N4: "Hesitations, fillers, repetitions, or digressions feel mechanically
  inserted rather than natural."
- N5: "The script feels written rather than spoken."
- N6: "The script contains unnecessarily polished, theatrical, explanatory,
  or artificially eloquent passages."
- N7: "The emotional delivery is uniform instead of evolving naturally."
- N8: "The opening or ending is formulaic rather than organic."
- N9: "A real person with this personality would not plausibly express
  themselves this way."

## Report shape

Use the same shape as the tool's report, reported in conversation:

```json
{
  "status": "pass | fail | error",
  "step": "verification",
  "scope": "description | script | all",
  "mode": "decision | skipped",
  "checks": [
    {
      "id": "D2b",
      "category": "script_description_shared",
      "applies": true,
      "method": "decision | auto",
      "question": "Do quality variations happen naturally?",
      "decider": "no",
      "issue_elements": ["quality variation", "monotony"],
      "set_phrase": "The script does not vary sound and delivery naturally; it reads too uniformly or mechanically.",
      "passed": false
    },
    {
      "id": "A3",
      "category": "script_length",
      "applies": true,
      "method": "auto",
      "observed": {"word_count": 310, "range": [190, 270]},
      "passed": false,
      "set_phrase": "The script length is outside the target range for medium; adjust the content, not by padding."
    }
  ],
  "failed": ["D2b", "A3"],
  "feedback": ["...set phrase...", "...set phrase..."],
  "summary": "2 checks failed: script delivery variation and length.",
  "meta": {"pass_threshold": 0.70, "element_threshold": 0.50,
           "iterations": 0, "converged": true}
}
```

`status` is `pass` only if all applicable checks pass; `fail` if any hard
auto or decision check fails (including loop max reached, with
`converged: false` and the last draft); `error` for invalid input,
unavailable verification when requested, malformed answers, state too
large, scope violation, or an unexpected failure. `checks` includes auto
and decision checks, with `applies: false` for n/a items (reading); include
them for a clear audit. `failed` lists IDs; `feedback` lists set phrases
in the same order. When verification is off, report
`mode: "skipped"`, `reason: "off_by_default"`, and no full checks; that is
"not verified by this step", not a semantic pass.

## Set phrases and the loop

Every failed check/element maps to a set phrase; the agent receives the
phrases verbatim so the loop is targeted and stable. Phrases are concrete,
actionable feedback, not "check failed".

The loop: fix only the flagged issues; preserve the full JSON, locked
request, description/identity, and unrelated content; re-run auto checks;
re-run decision checks; report the new status. Change one dimension per
generation when iterating after a user test (one trait, one emotion beat,
one section, one description adjective). Stop at pass or the agreed
iteration limit; if the limit is reached, keep `converged: false` and the
last draft. If a fix would require changing a locked field or unrelated
content, report the conflict/blocker instead of silently changing it.

Reading path: A1/A2/A5 still apply; A3/A4 and D2–D7/N are skipped/n/a for
the generated script. A lightweight auto check confirms the bundled passage
is present/non-empty, reports 216 words (medium), and reports a requested
length mismatch as informational, not failed. D1 still applies to the
description. If the passage is missing/empty, that is a hard error.

Independent verification: you may run this step at any time on the current
description/identity/script; you are not blocked by the script step. The
`verify_by_default` setting governs the tool's default, not whether the
agent may offer/run verification. If the user has verification off by
default, the agent can still run it when asked or offer it before the user
tests the voice.