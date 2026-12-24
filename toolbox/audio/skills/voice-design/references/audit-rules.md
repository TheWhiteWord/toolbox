# Stage 5: Audit & Card Assembly Rules

## Hard Bans

- Do NOT run `toolbox:voice_design` unless the user explicitly requests audio generation.
- Do NOT modify locked `CORE` or `IDENTITY` facts while assembling the card.
- Do NOT leave extra commentary inside the `INSTRUCT` or `SCRIPT` blocks of the final card.

## Ordered Moves

1. Verify `03-instruct.md` is exactly 1 sentence and 25-50 words inclusive.
2. Verify `04-draft-script.md` matches the target word-count band:
   - `short`: 30-50 words
   - `medium`: 190-270 words
   - `long`: 390-540 words
3. Verify zero stage directions, speaker labels, or contradictions remain.
4. Assemble `05-voice-card.md` using `templates/voice-card.md`, omitting `CONTEXT` or `EMOTION` sections only if set to `none`.
5. Verify that the script is natural and human-like by following the steps in `theory/naturalness_verification.md`.
5. Present the card summary and deliver `{name}_card.md` to the user's configured output directory.
6. Note that working files in the desk directory (`HERMES_DESK_ROOT` / `./DESK`) can be moved to trash after user approval.
7. Only if the user explicitly asked for audio, invoke `toolbox:voice_design` with the audited `INSTRUCT` and `SCRIPT`.

## Exit Test

All word-count checks pass, `05-voice-card.md` matches `templates/voice-card.md`, cleanup guidance is noted, and audio synthesis was gated properly.
