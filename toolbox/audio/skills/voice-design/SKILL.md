---
name: voice-design
description: Compose a Qwen3 TTS voice design by hand — a one-sentence description, a ten-trait linguistic identity, a single-speaker script, and verification — or plan delivery of the finished card with voice_design_deliver.
metadata:
  hermes:
    tags:
      - voice design
      - character card
      - TTS
      - script
      - verification
      - audiobook
    category: audio
---

# Voice design

Use this when the user wants a character or narrator voice designed from
scratch, when they want the description/identity/script split and its gates,
or when they want to verify/refine an existing card. It is the agent-side
path: you fill and check the pieces. The `voice_design` tool is the
LLM-driven shortcut for the same fragments; `voice_design_deliver`
synthesizes and writes the finished card.

Do not use this for:

- narrating existing text with an existing voice — use `tts_audiobook`
  (GPU clone, long-form) or `tts_read` (pocket_tts, fast), with a voice id;
  no instruction is sent.
- installing a new clone — use `clone_voice`.
- guaranteeing acoustic quality or listener preference — verification
  checks text/card coherence, not the rendered voice.

## Flow

| Step | Output | Gate | Reference |
|---|---|---|---|
| 1 Description | one sentence, 25–50 words, type-gated voice/context/emotion | report, get acceptance | [references/description.md](references/description.md) |
| 2 Linguistic identity | ten traits + optional summary | report, get acceptance; skip for `reading` by default | [references/linguistic-identity.md](references/linguistic-identity.md) |
| 3 Script | plain single-speaker text, length/emotion depth matched | report, get acceptance; `reading` uses bundled text | [references/script.md](references/script.md) |
| 4 Verification | Q/decider/issues, pass/fail | independent; can run anytime; fix/loop | [references/verification.md](references/verification.md) |

Gates: do not start the next step until the previous fragment is reported
and accepted, or the user explicitly says continue. Verification is not a
gate that blocks the script step, but run it before the user tests or
accepts; it can also be run independently at any point. If a step is
skipped (`reading`), say why.

## Inputs

- `type`: `quality` (voice only), `with_context` (voice + role/setting),
  `with_emotion` (voice + ordered single-word emotion list), `both` (all).
- `use_case`: `conversational`, `monologue`, or `reading`.
- `length`: `short` (~30–50 words), `medium` (~190–270), `long`
  (~390–540); English for this iteration.
- constraints: name/gender/age/ethnicity, context, and
  `emotion_instruction` (needed for emotion types; 1-3 single-word entries
  in temporal order, max 3). The description JSON carries the same ordered
  list; transitions are expressed in the description text and script, not
  in the list.
- pins/random: if random, `use_case` is required; pins are optional.
- `reading`: no script generation; use the bundled 216-word passage.
  Description/identity are voice-spec parts and may be supplied; identity
  is skipped by default, or generated and marked `used_by_script: false`.

Type recognition: voice quality/timbre/pace only → `quality`; a role or
setting matters and should be embodied → `with_context`; a named emotion
or emotional progression is the point → `with_emotion`; both →
`both`. If ambiguous, ask one short question (persona/context, emotion, or
both); do not guess and do not default to `both`. The type is locked once
chosen.

## Output shape

Build one workflow object compatible with the tool. The complete contract is
`schema/workflow.schema.json`: request, description, identity, script, and
optional prompt/meta. Use the type-specific description file that matches
`request.type`: `schema/description.quality.schema.json`,
`schema/description.with_context.schema.json`,
`schema/description.with_emotion.schema.json`, or
`schema/description.both.schema.json`. The identity contract is
`schema/identity.schema.json`; the script envelope is
`schema/script.schema.json`; verification reports use
`schema/verification.schema.json`; delivered cards use
`schema/character-card.schema.json`.

Do not add keys the type/schema does not allow. Keep description/identity/script
immutable during later revisions except the target. Record a reading-only
identity's `used_by_script: false` in your workflow meta, not inside the
identity object.

## Schemas

All schema files are complete JSON Schema (draft 2020-12) documents with
descriptions for every property. The `schema/README.md` index explains which
file matches which artifact. Treat the schema as the contract, not as a
shortcut: if a candidate fails its schema, fix the fragment before reporting
it.

## Delivery and existing voices

After the card is accepted, `voice_design_deliver` takes `name`,
`description`, `identity`, and `script`, and writes `<slug>.wav` plus
`<slug>.json` under the plugin `output_dir` (default `~/Music`; override
per call). The JSON contains name/description/identity/script/meta, no
request. It uses `qwen3_tts_vd` with the description as `instruct` and no
`voice`. Delivery requires a `qwen3_tts_vd` swap entry; if it is missing,
the tool errors, it does not fall back to a clone.

If the user wants an existing voice instead, do not use the delivery tool:
use `tts_audiobook` (or `tts_read`) with the script and a voice id. It
sends `voice` only, never `instruct`; the card describes the designed
voice, not that voice. Keep the voice/instruct split: never pass both to
the helpers.

## Iteration

After a user test, change one dimension per generation: one trait, one
emotion beat, one section, or one description adjective. Preserve locked
fields, description/identity, and unrelated script content. Fix only
flagged verification issues, re-check, and re-verify. If a fix requires a
locked field or unrelated content, report the conflict instead of
silently changing it.

## Limits

English only. One description sentence, 25–50 words. Max 3 emotions; a
list is an ordered progression. One script speaker; no labels, stage
directions, markdown, or JSON. No script/first-person in description or
identity; no acoustic terms in identity. Verification is text/card
coherence, not acoustic quality or listener preference. Content
responsibility stays with the caller.

## References

- [description](references/description.md) — type gates, field table, one
  sentence/word count, vague ban, schema contract, revision contract.
- [linguistic identity](references/linguistic-identity.md) — ten traits,
  fill-in template, consistency/contradiction rules, no script/acoustics,
  identity schema.
- [script](references/script.md) — length/emotion matrix, type/use-case
  rules, craft rules, BAD/GOOD, composition template, checklist, script schema.
- [verification](references/verification.md) — auto checks, D1–D7/N1–N9,
  thresholds/decider format, set phrases, loop, reading path, verification schema.