# Voice design

Overview of the `voice_design` / `voice_design_deliver` features and the
bundled `toolbox-audio:voice-design` skill. This is the repo-level map:
what the features do, what artifacts they produce, where the contracts
live, and where to look in the code. It intentionally stays at overview
level; craft rules live in the skill references and the exact machine
contracts live in the JSON Schemas.

For voice registration/cloning standards (WAV references, `prompt_text`,
`capabilities.voices`, swap reload, idempotency), see
[voice-registration.md](voice-registration.md). That document covers
`clone_voice`, not the design flow.

## What it is

Voice design turns a request — a character/narrator persona plus a use case
and target length — into three text artifacts:

1. a one-sentence **description** used as the Qwen3 TTS VoiceDesign
   instruction;
2. a ten-trait **linguistic identity** describing how the speaker uses
   language;
3. a single-speaker **script** the TTS can read.

It can optionally run semantic verification, and a separate tool can
synthesize the final script and write a character card. The design path
does not render audio; delivery does.

There are two compatible ways to produce the same fragments:

| Path | Entry point | Who fills/checks | Audio? |
|---|---|---|---|
| Tool | `voice_design` | LLM (qwen-35B-A3B), optional kev verification | No |
| Skill | `toolbox-audio:voice-design` | The agent, step by step | No |
| Delivery | `voice_design_deliver` | Tool synthesizes from a finished card | Yes: WAV + JSON card |

The tool and skill produce compatible fragments and can be mixed. Only
`voice_design_deliver` writes audio/card files. The skill is read-only and
does not synthesize.

### When to use it

Use voice design when the user wants a character/narrator voice composed
from scratch, wants the description/identity/script split and its gates,
or wants to verify/refine an existing card.

Do not use it for:

- narrating existing text with an existing voice — use `tts_audiobook`
  (GPU clone, long narration) or `tts_read` (pocket_tts, fast) with a
  voice id; they send `voice` only, never `instruct`;
- installing a new clone — use `clone_voice`;
- guaranteeing acoustic quality or listener preference — verification
  checks text/card coherence, not the rendered voice.

## Feature map

### Inputs

The tool accepts a request object (see `tool.py:SCHEMA_VOICE_DESIGN`):

- `type`: `quality`, `with_context`, `with_emotion`, or `both` (default
  `quality`).
- `use_case`: `conversational`, `monologue`, or `reading` (default
  `conversational` for non-random; required for every random mode).
- `length`: `short`, `medium`, or `long` (default `medium`). This selects
  the script length target/range; the description stays 25–50 words.
- constraints: `name`, `gender`, `age`, `ethnicity`, `context`,
  `emotion_instruction`, `linguistic_instruction`.
- `random`: one of `random_full`, `random_quality`, `random_with_context`,
  `random_with_emotion`, `random_both`. Random modes pin a type and leave
  creative attributes to the generator; `use_case` is required.
- `model`: optional per-call LLM override.
- `seed`: optional integer seed.
- `verify`: optional per-call override of `verify_by_default`.

`normalize_request` validates enums and gates before any LLM call:

- non-random `with_emotion`/`both` require `emotion_instruction`;
- random emotion modes do not; they generate one static emotion;
- non-random non-reading requests need at least one constraint
  (name/gender/age/ethnicity/context/emotion instruction);
- `reading` does not need a character constraint and bypasses script
  generation;
- English only for this iteration.

Type gates:

| Type | Voice | Context | Emotion | Random mode(s) |
|---|---|---|---|---|
| `quality` | yes | no | no | `random_quality` |
| `with_context` | yes | yes | no | `random_with_context` |
| `with_emotion` | yes | no | yes | `random_with_emotion` |
| `both` | yes | yes | yes | `random_full`, `random_both` |

`random_full` is the unconstrained whole-character mode; `random_both` is
the explicit context+emotion mode. Both map to the `both` schema. Random
output must still pass the same schema/validation as non-random output.

### Description

The description is a single prose sentence, 25–50 words, saying who the
speaker is, how the voice sounds, how it is delivered, and — when the type
requires — the role/setting and/or ordered single-word emotion (the text
may express progression). It is a voice instruction, not a script.

- Formula/order: who → sound → delivery → feeling → context, omitting
  what the type does not include.
- No field labels, bullets, line breaks, first-person narration, quoted
  speech, stage directions, or meta-language.
- Vague standalone evaluations (`nice`, `good`, `pleasant`, etc.) are
  blocked; evaluative terms must be anchored to a dimension/mechanism.
- Emotion is a 1–3 item list of single words in temporal order. Do not
  put transition prose or multi-word phrases in the list; the description
  text and script may express progression. A one-item list is static; a
  2–3 item list is ordered.
- Character fields are explicit: `name`, `gender`, and `age` are required;
  `ethnicity` is optional in the request but is filled when missing. Random
  and partial requests fill missing character fields; provided values win,
  and conflicts are errors. Context/emotion are required by the type and
  added to the canonical `character` block when applicable.
- Type-gated keys: `quality` = voice + text; `with_context` = voice +
  context + text; `with_emotion` = voice + emotion + text; `both` =
  voice + context + emotion + text. Extra keys are rejected.

### Identity

The identity is a behavioral language profile, not acoustics and not the
description. It contains ten required traits plus an optional one-sentence
`summary`:

`vocabulary`, `formality`, `directness`, `expressiveness`, `fluency`,
`sentence_habits`, `verbal_habits`, `humour`, `communication_style`,
`social_adaptation`.

Each value is a short behavioral phrase (roughly 8–30 words), not a bare
label. Placeholders (`unknown`, `n/a`, empty strings) are invalid. The
identity must not contain script lines, first-person narration, stage
directions, or acoustic terms.

- `reading` skips identity by default; set
  `include_identity_for_reading: true` to generate it, and the workflow
  marks it `used_by_script: false`.
- Length does not shape the identity; traits stay length-independent.
- The schema examples are illustrative, not exhaustive. Blends/mixes are
  allowed when coherent; a clear dominant impression is useful but a
  50/50 mix is a prompt to check coherence, not an automatic rejection.
- A caller `linguistic_instruction` is a constraint, not a script. If it
  conflicts with the description, the instruction wins for that trait and
  a conflict is reported; the description is not silently rewritten.

### Script

The script is plain, single-speaker text written for the ear. Generated
scripts are first-person by default; `conversational` addresses an implied
listener, not a second speaker. `reading` does not generate: it uses the
bundled 216-word Hemingway passage (`toolbox/audio/data/reading/hills_ebro.txt`),
which may be third-person narration.

- Length targets/ranges (English, ~150 wpm): `short` ~38 words
  (30–50), `medium` ~225 (190–270), `long` ~450 (390–540). The auto-check
  uses the range, not a strict duration.
- Emotion-depth matrix: single emotion explores range within that feeling;
  multiple emotions cover each in order with motivated transitions. The
  depth scales with length.
- Type rules: `quality` has no mandated context/emotion;
  `with_context` embodies the context; `with_emotion` expresses/progresses
  the emotion; `both` does both and ties context to emotion.
- No labels, stage directions, markdown, JSON, dialogue turns, or direct
  "I am a ..." / "I am ..." declarations. Show context/emotion through
  content, imagery, action, word choice, rhythm, and emphasis.
- Self-contained: the TTS reads only the script.
- The script step must not rewrite the description/identity; conflicts are
  reported.

### Script length

The script step enforces length immediately after each generation attempt.
If the script is outside the requested range, it retries generation with a
length-specific repair prompt. It allows the initial attempt plus up to
`SCRIPT_MAX_RETRIES` (3) retries, for four total attempts. If every attempt
is still out of range, `ValidationFailed` reports the target, the received
count, and the required direction, for example:

`50 words max required, provided 204. The script needs to be shorter.`

This happens before verification/fixing, so a length problem is repaired at
its origin.

### Verification

Verification is semantic, separate from structural completeness. When
enabled, it runs auto checks and (with kev) decision checks, optionally
refines flagged issues, and re-verifies.

| Tier | Checks | What they cover |
|---|---|---|
| Auto (always, when verification runs) | `A1` input/schema/locked fields; `A2` description structure; `A3` script length range; `A4` script structure; `A5` input/state integrity; `R1` reading passage presence/word count | Deterministic, stdlib-only checks. Hard auto failures can short-circuit the decision pass. |
| Decision (optional, kev_4b) | `D1a`–`D1c` description vs instructions; `D2a`–`D2c` script vs description; `D3a`–`D3b` context; `D4a`–`D4d` emotion/depth/transitions; `D5a`–`D5b` both integration; `D6a`–`D6b` use case; `N1`–`N9` naturalness | Yes/no questions with probabilities and issue elements; `kev_4b` via `/v1/systemone` (`noul`, `choice`, `score`), batched where possible. |

Thresholds: overall `pass_threshold` 0.70; element `element_threshold`
0.50. The overall result is authoritative; element selection is used when
the overall fails. The fixer loop is bounded by
`max_fix_iterations` (default 2); on reaching the limit it returns the
last draft with `converged: false` and remaining failures rather than
silently passing.

- Verification is **off by default** (`verify_by_default: false`). When
  off, the tool returns a skipped stub (`status: "skipped"`,
  `mode: "skipped"`, `reason: "off_by_default"`); it is not a semantic
  pass.
- If verification is enabled and kev is unavailable, the tool returns a
  structured error (`verification_unavailable`); there is no auto-only or
  degraded fallback. Malformed kev answers or oversized state are errors
  (`verification_decision_malformed`, `verification_state_too_large`).
- Reading with verification on: `A1/A2/A5`, `D1`, and `R1` apply;
  `A3/A4` and `D2–D7/N` are skipped/n/a because the passage is fixed. A
  length mismatch is reported, not failed.
- The skill can run verification independently even when the tool default
  is off; the setting governs the tool's default, not the agent's ability
  to verify.
- Verification does not judge acoustic quality, exact duration, or user
  preference. Those are synthesis/listening/human-test concerns.

The report shape is `status` (`pass`/`fail`/`error`/`skipped`),
`step`, `scope`, `mode`, `checks`, `failed`, `feedback`, `summary`,
`meta`; skipped reports may include `reason` and the `payload`. See
`schema/verification.schema.json`.

### Delivery

`voice_design_deliver` takes a finished `name`, `description`,
`identity`, and `script` (plus optional `model`, `output_dir`) and:

1. synthesizes the final script with `qwen3_tts_vd`, using
   `description.text` as the VoiceDesign `instruct` and no `voice`;
2. writes `<slug>.wav` and `<slug>.json` under the output directory
   (default `~/Music`, or plugin `output_dir`; `output_dir` overrides);
3. returns both paths, the model, character count, and WAV byte count.

The card JSON contains `name`, `description`, `identity`, `script`, and
`meta` (`format: "voice-design-character-card"`, `version`, `created_at`,
`audio` filename, `model`, `chars`, `bytes`). It does **not** contain
`request`.

Delivery has one VoiceDesign model by default (`qwen3_tts_vd`). It does
not fall back to a clone; if the swap model is missing, the handler
returns the swap's error. The runtime swap must map
`qwen3_tts_vd` to the VoiceDesign checkpoint. Existing voices are a
different path: use `tts_audiobook`/`tts_read` with a voice id and no
instruct; never pass both `voice` and `instruct` to the helpers.

## Configuration and runtime

Set via `hermes plugins config toolbox-audio` (stored under
`plugins.entries.toolbox-audio.settings.*`):

| Key | Default | Meaning |
|---|---|---|
| `base_url` | `http://127.0.0.1:8080` | llama-swap base; env fallback `SWAP_BASE_URL` |
| `output_dir` | `""` | empty → `~/Music`, resolved per call; `~` expanded |
| `llm_model` | `qwen-35B-A3B` | description/identity/script/fixer generator |
| `decision_model` | `kev_4b` | kev decision model for verification |
| `fix_model` | `qwen-35B-A3B` | verification fixer |
| `llm_timeout_s` | `180` | per-call LLM timeout |
| `verify_by_default` | `false` | run kev verification/fixes by default |
| `pass_threshold` | `0.70` | kev per-check probability threshold |
| `element_threshold` | `0.50` | kev per-element issue probability threshold |
| `max_fix_iterations` | `2` | max verification-fix rounds per call |
| `include_identity_for_reading` | `false` | generate identity for reading (marked unused) |
| `delivery_model` | `qwen3_tts_vd` | VoiceDesign model for delivery |

Runtime notes:

- llama-swap must be running. No API key and no separate server.
- `qwen-35B-A3B` is a chat model and thinks by default; the tool strips
  `reasoning_content`/`reasoning_details` and budgets tokens for reasoning
  plus the answer. Thinking is left on for generation. The verification
  fixer explicitly sends `reasoning_effort: "none"` instead: it only
  rewrites a bounded card/script, and leaving thinking on there can
  consume the full 8000-token budget before any JSON is emitted, which
  produced `output_truncated` on fixes.
- The 35B is large/exclusive relative to `qwen3_tts` on this machine; a
  generation can evict the TTS model, and the first call after a load can
  take ~20 s. That is acceptable for text generation, not latency-critical
  TTS.
- `kev_4b` is a decision model, not chat (`/v1/chat/completions` returns
  501). Verification uses `/v1/systemone`; kev has a compact 16k context,
  while the fixer receives a compact character card (request/description/
  identity/current target) plus feedback and a higher 8000-token output
  budget.
- `qwen3_tts_vd` must exist in the swap config for delivery. Missing it
  is an error, not a fallback to `qwen3_tts`.
- Code limits: input capped at 20,000 characters; audiobook chunks at
  333 characters with 150 ms silence; per-chunk timeout 600 s; tool call
  under the 420 s sequential ceiling; clone_voice has its own 300 s
  budget/reference cap (see voice-registration.md).

## Code map

For implementation detail, inspect these directly:

| File | What it contains |
|---|---|
| `tool.py` | `SCHEMA_VOICE_DESIGN`, `SCHEMA_VOICE_DESIGN_DELIVER`, `_voice_design_config`, `handle_voice_design`, `handle_voice_design_deliver`; input validation, config resolution, error shaping |
| `voice_design.py` | `normalize_request`, `description_llm_schema`, `description_fragment_schema`, `identity_llm_schema`, `script_llm_schema`, `compose_description`, `compose_identity`, `compose_script`, `build_auto_checks`, `build_decision_questions`, `run_verification`, `run_voice_design`, `default_reading_text`; HTTP helpers `chat_completion`/`systemone` |
| `audiobook.py` | `synthesize_voice_design` / `_speech_payload`: VoiceDesign `instruct` synthesis; shared TTS/audio logic for the other tools |
| `prompts/voice_design_llm_prompts.md` | readable description/identity/script/fixer system+user templates |
| `prompts/voice_design_ver_prompts` | verification question specs, thresholds, and set phrases (JSON) |
| `skills/voice-design/SKILL.md` | agent-side orchestrator: four steps/gates, inputs, delivery, iteration, limits |
| `skills/voice-design/references/*.md` | description, linguistic-identity, script, and verification craft/rules |
| `skills/voice-design/schema/*.json` | workflow, four description types, identity, script envelope, verification report, character card |
| `tests/` | unit tests for normalization/schemas/composition/auto checks/verification loop and the skill/registration contracts |

Logic modules (`voice_design.py`, `audiobook.py`, `voice_common.py`,
`clone_voice.py`) are Hermes-free and stdlib-only; the plugin layer in
`tool.py`/`__init__.py` supplies config/HTTP/registration. The skill is
registered explicitly via `ctx.register_skill` because plugin `skills/`
directories are not auto-scanned.

## Standards and related docs

- [voice-registration.md](voice-registration.md) — `clone_voice` pipeline,
  WAV/alignment/prompt_text/swap-config standards, reload behavior,
  idempotency, and limits. Not the design flow.
- `skills/voice-design/references/description.md` — type gates, field
  table, formula, vague ban, emotion/context rules, revision contract.
- `skills/voice-design/references/linguistic-identity.md` — ten traits,
  consistency/conflict rules, reading policy, revision contract.
- `skills/voice-design/references/script.md` — length/emotion matrix,
  type/use-case rules, craft rules, BAD/GOOD, composition, checklist.
- `skills/voice-design/references/verification.md` — auto/decision checks,
  thresholds/decider format, set phrases, loop, reading path, schema.
- `skills/voice-design/schema/README.md` — schema index.
- [human speech rules](<human_speech_rules.md>),
  [monologue rules](<monologue_rules.md>),
  [naturalness verification](<naturalness_verification.md>),
  [techniques](<tecnhiques.md>) — script/naturalness rules used
  by the script/verification steps.
- [plugin conventions](../../../docs/hermes-plugin-conventions.md) (repo
  root) — plugin conventions: stdlib logic, no Hermes imports in logic
  modules, explicit skill registration, no absolute user paths as defaults.

## Testing and verification

Unit tests are offline (no network/swap):

- `tests/test_voice_design.py` — request normalization/random gates, LLM
  schemas, description/identity/script composition, auto checks, decision
  questions, report/loop behavior with injectable fakes.
- `tests/test_voice_design_skill.py` — skill files, registration, schema
  folder/required keys/cross-references, and reference content.
- `tests/test_voice_design_deliver.py` — WAV/card write, slugs, JSON-string
  inputs, argument validation, `instruct` payload.
- `tests/test_audiobook.py`, `tests/test_voice_common.py`,
  `tests/test_clone_voice.py` — shared TTS/audio, voice primitives, and
  clone pipeline coverage.

Current suite: **292 passed** with
`uv run --with pytest --with pyyaml python -m pytest tests -q`.

Live/artifact checks performed during development:

- A real `voice_design_deliver` call produced a WAV + card; the card
  validated against `character-card.schema.json` with 0 errors.
- A real `random_full` request produced a `both` description with a
  generated context and a one-word emotion list, confirming the random path.
- Earlier delivery smoke tests synthesized short/long scripts and ASR
  round-tripped the script back.

Install/verify:

```bash
hermes plugins install "file:///mnt/AI/Projects/toolbox#toolbox/audio" --force --enable
hermes plugins validate toolbox/audio
hermes plugins doctor toolbox-audio
diff -r --exclude=__pycache__ ~/.hermes/profiles/dev/plugins/toolbox-audio toolbox/audio
```

The install clones from git HEAD, so commit before installing. `--force`
keeps files the source no longer has; remove deleted files from the
installed copy by hand (the `diff` reports `Only in …`). `hermes plugins
validate` audits declared tools/registrations; it does not audit skills,
so check the skill registration after a live reinstall/load.

## Deliberate choices and limits

- **Two compatible paths.** Tool = LLM shortcut; skill = agent-side
  step/gates. Both produce the same fragments; only delivery synthesizes.
- **Verification is off by default** and never silently degrades. Enabling
  it without kev is an error, not an auto-only pass.
- **One delivery model, no fallback.** `voice_design_deliver` defaults to
  `qwen3_tts_vd`; missing model is an error. The card's point is the
  designed voice, not a clone fallback.
- **Voice and instruction are exclusive.** `tts_audiobook` sends `voice`
  only; delivery sends `instruct` only. The helpers raise if both are
  supplied, so an instruction cannot silently override a selected voice.
- **No post-processing.** WAV bytes from swap are written as they arrive;
  no normalization/fade/resampling/MP3.
- **Bundled skill registered explicitly.** Plugin `skills/` is not
  auto-scanned; `register(ctx)` registers `voice-design`, read-only, and
  it disappears with the plugin.
- **Schemas are contracts, not the only logic.** The JSON files are
  complete, described contracts used by the skill/reference layer and for
  validation; the tool's runtime construction remains in `voice_design.py`.
- **English only.** One description sentence (25–50 words); max 3
  single-word emotions in an ordered list (transitions live in the
  description text/script, not the list); one script speaker; no
  labels/stage directions/markdown; no script/first-person in
  description/identity; no acoustic terms in identity.
- **Verification is text/card coherence**, not acoustic quality or listener
  preference. Content responsibility stays with the caller.

## Troubleshooting

- **`verification_unavailable`** — verification is enabled but kev_4b is
  not reachable. Fix kev/swap, or set `verify: false` / turn verification
  off. There is no auto-only fallback.
- **`verification_decision_malformed` / `verification_state_too_large`**
  — kev answers/state are invalid or too large. Fix the question/state
  construction or kev; do not weaken the thresholds to force a pass.
- **Delivery unknown model / VoiceDesign missing** — add/repair the
  `qwen3_tts_vd` swap entry and reload/restart; delivery will not fall
  back to a clone.
- **Wrong voice id** — `tts_audiobook`/`tts_read` validate against
  `/v1/audio/voices` and list valid ids before synthesis.
- **Random mode input error** — random modes need an explicit `use_case`;
  non-random `with_emotion`/`both` need `emotion_instruction`.
- **Reading error** — the bundled passage must exist/non-empty; for
  `reading`, no script is generated and a length mismatch is reported,
  not failed.