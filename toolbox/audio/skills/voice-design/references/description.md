# Description — one sentence, 25–50 words

The description is the VoiceDesign instruction: a single prose sentence
that says who the speaker is, how the voice sounds, how it is delivered,
what the person is feeling, and (when the type requires) the role or
setting. It is not a script, not a form, and not a list of labels.

## Type gates

| Type | Input requirement | Allowed description keys | Focus |
|---|---|---|---|
| `quality` | at least one constraint; no emotion instruction | `voice`, `text` | Who + sound + delivery; neutral reference voice |
| `with_context` | at least one constraint; context optional (compose it) | `voice`, `context`, `text` | Who + sound + delivery + a role/setting the script can embody |
| `with_emotion` | at least one constraint + `emotion_instruction` naming 1–3 single-word emotions | `voice`, `emotion`, `text` | Who + sound + delivery + ordered single-word emotions; text may express progression |
| `both` | at least one constraint + `emotion_instruction`; context optional (compose it) | `voice`, `context`, `emotion`, `text` | All five; context motivates the emotional progression |

`with_context` and `with_emotion` are independent; `both` is their union.
The type is locked: it determines the schema, required keys, and which
dimensions the description may include. Do not reinterpret it as a style
preference.

Random variants: `random_quality` (voice only), `random_with_context`
(voice + context), `random_with_emotion` (voice + one static emotion),
`random_both` (voice + context + one static emotion). Every random mode
needs an explicit `use_case`; pins (`name`, `gender`, `age`,
`ethnicity`) may be supplied and must stay coherent with the rest.

## Formula and order

Assemble in this order, omitting what the type does not include:

**Who** (name if any, gender, age, ethnicity if any) →
**Sound** (pitch, timbre, resonance, texture) →
**Delivery** (pace, rhythm, intonation, articulation) →
**Feeling** (emotion; ordered 1–3 single words; text may express progression) →
**Context** (role/setting).

One sentence, 25–50 whitespace-separated words. No field labels, bullets,
line breaks, or `Voice: ... / Pace: ...` formatting. Avoid internal periods
(including abbreviations like `St.` or `e.g.`) so the sentence check is
reliable. Contractions and hyphenated words count as one token.

## Field guide

| Dimension | What it controls | Concrete examples | Avoid |
|---|---|---|---|
| gender / age / ethnicity | Who the speaker is; correlates with pitch/timbre/texture | "woman in her early thirties", "man in his fifties", "American" | Invented or conflicting attributes |
| pitch | Register and perceived height | "low-registered", "mid-low", "bright high" | "nice voice", "good pitch" |
| timbre | Overall colour | "warm", "bright", "dark", "breathy", "raspy", "gravelly", "smooth", "nasal" | "pleasant", "nice-sounding" |
| resonance | Where the sound sits | "chest-forward", "head-resonating", "masky" | "deep" alone (ambiguous) |
| texture | Surface/fineness | "soft", "grainy", "silky", "rough", "strained" | "smooth" as the only adjective |
| pace | Speed | "slow", "measured", "brisk", "rapid", "hesitant" | "fast/slow" without character |
| rhythm | Stress/beat pattern | "even", "variable", "elongated", "clipped", "syncopated" | "natural rhythm" (vacuous) |
| intonation | Pitch movement | "flat", "gentle rise-fall", "emphatic", "falling", "questioning" | "expressive" alone |
| articulation | Consonant/verb consonant clarity | "crisp", "relaxed", "soft", "precise", "mumbly" | "clear" alone (anchor it) |
| context | Role/setting the script can embody | "a dockworker unwinding after a long shift" | A script or a first-person line |
| emotion | Static feeling or ordered progression | "wry amusement"; "weary resignation → cautious hope" | A list with no order; more than three unless the caller insists (cap 3) |

Use concrete acoustic words. "Deep", "raspy", "measured" are good. "Nice",
"good", "pleasant" as standalone evaluations are not. Every evaluative
adjective should be anchored to a dimension or mechanism.

## Filling gaps

- If a field is missing, fill it consistently with the provided
  constraints, the type, and the use case. Do not leave a required field
  empty.
- `female` + `early 30s` → not sub-low, not childlike; a mature-but-young
  adult register. `male` + `50s` → often lower/warmer, possibly grainier,
  but do not contradict the pinned age/gender.
- `conversational` → delivery that suits an interlocutor, not oratorical
  declamation. `monologue` → more rhetorical/internal phrasing potential;
  the voice can still be conversational in timbre. `reading` →
  narrator-leaning delivery, but the description remains a voice
  description.
- If the caller gives only one or two traits, choose the rest coherently.
  In CASE 1 (this skill) you may ask **one** clarifying question only if a
  missing dimension fundamentally changes the voice (e.g. gender/age
  unknown and the user has not chosen random); otherwise fill and state
  the assumption.
- `ethnicity` is optional: if not provided, omit it; do not guess a
  sensitive attribute. `name` is a label; if not provided, omit it.
- If `context` is provided, use it (paraphrase lightly if needed) and do
  not contradict it. If omitted, compose a short role/setting consistent
  with Who and the use case.

## Consistency

Check:

- gender/age vs pitch/timbre/texture: no childlike deep male, no childlike
  elderly bass; be plausible, not stereotypical beyond the pinned traits.
- ethnicity/accent notes vs pronunciation/articulation if mentioned.
- pace vs rhythm/intonation: "rapid" plus "slow, drawn-out cadence"
  contradicts.
- emotion list order = temporal order; single = static.
- context compatible with Who and use case; in `both`, the progression
  should be motivated by the context.
- the description does not add a conflicting age/gender/context/emotion.

These are prompt/enforced and reviewed by the checklist; a full semantic
contradiction check belongs to verification or human review, not a brittle
regex.

## Emotion

`emotion_instruction` is the input. The `emotion` output is:

- a **string** for one static emotion (`[happy]` → only happy);
- an **array** for a progression, in temporal order
  (`[happy, confused, sad]` → happy, then confused, then sad).

The description must convey the same: a single emotion is presented as
static delivery; a list as a progression ("moving from X to Y to Z" or
equivalent). Labels should match the `emotion` field closely enough for
verification to map them.

Max 3 emotions. If the instruction names more, consolidate/flag; do not
silently drop a stated emotion. A single emotion must not be expanded into
a list just to add variety; the script step can explore range within one
emotion. For random `with_emotion`/`both`, use one random static emotion;
a progression requires a caller-provided `emotion_instruction`.

## Language, register, meta, vague terms

- English for this iteration. The description may mention
  ethnicity/accent, but the script step handles actual language. No other
  languages yet.
- No meta language: no "AI-generated", "voice actor", "TTS",
  "description", field names, or instructions to the model.
- No script: no first-person narration ("I am...", "I feel..."), no quoted
  speech, no stage directions, no emotional labels read aloud ("she is
  sad"). The description describes the speaker; the script embodies the
  traits.
- Vague blocklist: `nice`, `good`, `bad`, `great`, `lovely`, `beautiful`,
  `pleasant`, `gorgeous`, `amazing`, `fantastic`, `excellent`, `fine`,
  `okay`, `nice-sounding`, `good-sounding`, `pleasant-sounding`. A bare
  evaluator is not allowed; anchor it. "Warm" is acceptable as a timbre
  cue; "clear" is acceptable when tied to articulation; "nice" is not.
  Repair once; if it persists, report the issue.

## Output shape

The description fragment must match the schema for its type:
`../schema/description.quality.schema.json`,
`../schema/description.with_context.schema.json`,
`../schema/description.with_emotion.schema.json`, or
`../schema/description.both.schema.json`. Each file is a complete JSON Schema
(draft 2020-12) and describes every property, including the optional
`name`/`ethnicity` labels and the emotion form.

`voice` requires the ten acoustic/identity fields above; `name` and
`ethnicity` are optional. `context` is required only for `with_context`
and `both`; `emotion` is required only for `with_emotion` and `both`.
Do not put `request`, `identity`, `script`, or `meta` inside the description
fragment; those belong to the workflow contract
(`../schema/workflow.schema.json`).

Examples:

- `quality`: "A warm, low-registered American woman in her early thirties
  with a soft, faint rasp, a measured pace, gentle rise-fall intonation
  and relaxed but crisp articulation."
- `with_context`: "A measured, mid-low-pitched woman in her late forties
  with a dry, grainy texture and a brisk, deliberate delivery, a veteran
  trial attorney thinking aloud after a tough ruling."
- `with_emotion`: "A young, slightly nasal voice with a light breathy
  texture, a quick conversational pace and animated intonation, holding
  a single note of wry amusement that tightens at the ends of sentences."
- `both`: "A warm, gravel-throated man in his fifties with a slow, heavy
  cadence and restrained intonation, a dockworker unwinding after a long
  shift, moving from weary resignation to cautious hope as he talks."

BAD: "A nice voice, good pace, pleasant tone." (vague, no anchors, and
not one concrete sentence)
GOOD: "A dry, mid-low female voice in her late thirties with a slight
grain, a brisk conversational pace and a questioning rise at phrase
ends."

## Revision contract

A revision targets `description` (or `both`), carries the character card
(request/description/identity, plus the current target when relevant), and
the failed-check issues.

- **Description-only:** preserve the request, locked fields, and all voice
  fields except those needed to fix the description; re-assemble one
  sentence; return the full fragment. Do not change unrelated fields or
  add new emotions/contexts.
- **Both:** re-run description and script with the issues; the linguistic
  identity stays unless the issues touch it.
- **Minimal edits:** fix the flagged issue, not the whole creative
  direction. Change one adjective/one emotion/one context element at a
  time where possible.
- The description step must accept an already-valid output that needs one
  specific tweak (e.g. change one adjective) without regenerating
  everything.

## Shared checklist

1. JSON/schema parses; matches the type; no extra type-gated keys.
2. Locked fields — type, use_case, length, pins — unchanged.
3. One sentence — one terminal mark at the end; no internal periods.
4. 25–50 whitespace-separated words.
5. Concrete language — no vague blocklist; evaluative terms anchored.
6. No script/meta — no first-person narration, quoted speech, stage
   directions, field labels, or AI/TTS/description meta.
7. Emotion form — string (static) or 1–3 list (progression); order
   preserved; single not expanded unless instructed.
8. Context — present/non-empty for `with_context`/`both`; absent
   otherwise; consistent with a provided context.
9. Random — `use_case` explicit; pins respected; no locked changes.
10. Constraints — at least one input constraint (or random).
11. Consistency — fields agree with each other and with the description;
    emotion progression motivated by context in `both`; use case reflected
    where relevant.
12. Description–instruction match — every required instructed element is
    present; no conflicting element was added.

Report the fragment and any assumptions/gaps filled; wait for the
go-ahead to linguistic identity.