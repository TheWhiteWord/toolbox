---
name: qwen3-tts-voice-designer
description: Turn a chat prompt (zero to full character details) into a consistent, ready-to-use voice card, 25-50 word instruct, and spoken script, with optional toolbox:voice_design audio on explicit user request.
version: 0.1.0
---

# Qwen3 TTS Voice Designer

Convert a chat prompt into a consistent `{name}_card.md` voice profile, a single-sentence 25-50 word `instruct`, and a spoken `script`, with optional `toolbox:voice_design` audio synthesis only when the user explicitly requests it.

## Core Invariants

- Never skip a stage or draft downstream artifacts early.
- Read only files permitted in the current stage's `reads_allowed` list in `skill.json`.
- Enforce strict vocabulary isolation: each stage speaks only its own artifact terms.
- Never synthesize audio via `toolbox:voice_design` unless the user explicitly asks for audio.
- Store run artifacts under `HERMES_DESK_ROOT` (default `./DESK`) and deliver the final card to the configured output directory without hardcoded machine paths.

## Control Loop

For each stage `1..5`:
1. Check stage status via `scripts/stage.py`.
2. Load only the stage's `refs` and input artifact using `skill_view(name='qwen3-tts-voice-designer', file_path='{ref}')` (or direct file read fallback).
3. Produce the stage output using its matching template under `templates/`.
4. Fill out `gate-checklist-{stage}.md` from `templates/checklist-{stage}.md` with verified observations.
5. For Stage 2 (`lock: true`), lock each numbered section (`## 1.`, `## 2.`, ...) sequentially before moving to `## VERIFY` and `## COMPLETE`.
6. Advance only when the gate checklist passes.

## Stages

1. **Intake & Mode Lock** (`00-brief.md` -> `01-intake-locked.md`) — Lock `length`, `use_case`, `with_context`, `with_emotion`, and optional `name`.
2. **Character & Voice Spec** (`01-intake-locked.md` -> `02-character-spec.md`, **section-locked**) — Define coherent `CORE` traits, 8 voice qualities, 10-trait `IDENTITY` + summary, and optional `CONTEXT`/`EMOTION` (max 3).
3. **Instruct Composition** (`02-character-spec.md` -> `03-instruct.md`) — Write one 25-50 word plain-text `instruct` sentence.
4. **Script Drafting** (`03-instruct.md` -> `04-draft-script.md`) — Draft the spoken script using general craft plus only the active use-case guide.
5. **Audit & Card Assembly** (`04-draft-script.md` -> `05-voice-card.md`) — Audit counts and formatting, assemble `{name}_card.md`, handle cleanup, and gate optional audio.

## Common Pitfalls

- Drafting character traits or script lines during Stage 1 intake.
- Loading all three use-case guides in Stage 4 instead of only the active one.
- Putting stage directions, markdown formatting, or multiple speakers inside the spoken script.
- Exceeding 3 emotions in Stage 2 or drifting outside 25-50 words in Stage 3.
- Running `toolbox:voice_design` automatically without explicit user request.

## Verification Checklist

- [ ] `skill.json` and `SKILL.md` frontmatter match (`qwen3-tts-voice-designer`, `0.1.0`).
- [ ] Every stage's `refs` and `templates` exist and pass `scripts/validate_skill.py`.
- [ ] Stage 2 uses `## 1.`..`## 4.` headings matching `lock_heading_pattern` (`^##\s+{num}\.`).
- [ ] No hardcoded machine paths appear in any skill file.

## Harness Configuration

Primary harness settings live in `skill.json` (`harness.primary: hermes`, `ref_loader_tool: skill_view`, `runs_root_env: HERMES_DESK_ROOT`, `default_runs_root: ./DESK`).
