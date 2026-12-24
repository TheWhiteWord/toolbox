# Stage 1: Intake & Mode Lock

## Hard Bans

- Do NOT invent character traits, voice qualities, or identity summaries.
- Do NOT draft an `instruct` sentence or any spoken script lines.
- Do NOT read Stage 2-5 references or templates.

## Ordered Moves

1. Read `00-brief.md` and extract any user-provided parameters.
2. Verify the four required mode parameters:
   - `length`: `short` (30-50 words), `medium` (190-270 words), or `long` (390-540 words)
   - `use_case`: `conversational`, `monologue`, or `reading`
   - `with_context`: `yes` or `no`
   - `with_emotion`: `yes` or `no`
3. Extract optional `name` (default to `unnamed_voice` if omitted).
4. Record any explicit character seed details verbatim under `Seed Details`.
5. If any required parameter is missing, ask the user only for the missing items and pause before locking.
6. Write `01-intake-locked.md` using `templates/intake-locked.md`.

## Exit Test

All four required parameters (`length`, `use_case`, `with_context`, `with_emotion`) are explicitly locked, optional `name` is recorded, and zero creative drafting has occurred.
